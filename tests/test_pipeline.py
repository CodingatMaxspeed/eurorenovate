"""Tests for the deterministic pipeline. Run with: python -m unittest -v

No test touches the internet; fetching is exercised against a local server.
"""
from __future__ import annotations

import copy
import gzip
import http.server
import json
import os
import tempfile
import threading
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from tools import common, gates, pending, verify_quotes, watch
from tools.common import Fetched, FetchError

TODAY = date(2026, 11, 30)
DOMAINS = {"EU": ["europa.eu"], "NL": ["iplo.nl", "overheid.nl"], "DE": ["bund.de"]}

GOOD = {
    "id": "2026-05-07-nl-first-tranche-published",
    "date": date(2026, 5, 7),
    "country": "NL",
    "type": "law-adopted",
    "title": "First tranche published",
    "source": {
        "url": "https://iplo.nl/thema/tijdlijn/",
        "publisher": "IPLO",
        "language": "nl",
        "retrieved": date(2026, 11, 30),
    },
    "quote": "wijzigingen van het Bbl en de Omgevingsregeling bekendgemaakt",
    "quote_translation": "amendments to the Bbl and the Omgevingsregeling published",
}


def entry_errors(entry, filename=None, year="2026"):
    path = Path("data/entries") / year / (filename or f"{entry.get('id', 'x')}.yaml")
    return gates.check_entry(path, entry, DOMAINS, TODAY)


def changed(**overrides):
    entry = copy.deepcopy(GOOD)
    for key, value in overrides.items():
        if key.startswith("source_"):
            entry["source"][key[7:]] = value
        elif value is None:
            entry.pop(key, None)
        else:
            entry[key] = value
    return entry


class EntryGates(unittest.TestCase):
    def test_good_entry_passes(self):
        self.assertEqual(entry_errors(GOOD), [])

    def assertRejected(self, entry, fragment, **kwargs):
        errors = entry_errors(entry, **kwargs)
        self.assertTrue(any(fragment in e for e in errors), f"expected '{fragment}' in {errors}")

    def test_unofficial_domain_rejected(self):
        self.assertRejected(changed(source_url="https://example-news.com/epbd"), "not an allowlisted official domain")

    def test_lookalike_domain_rejected(self):
        self.assertRejected(changed(source_url="https://iplo.nl.evil.example/x"), "not an allowlisted")
        self.assertRejected(changed(source_url="https://notiplo.nl/x"), "not an allowlisted")

    def test_subdomain_and_eu_domain_accepted(self):
        self.assertEqual(entry_errors(changed(source_url="https://zoek.overheid.nl/stb-2026-103.html")), [])
        self.assertEqual(entry_errors(changed(source_url="https://energy.ec.europa.eu/news/x_en")), [])

    def test_http_rejected(self):
        self.assertRejected(changed(source_url="http://iplo.nl/thema/"), "must be https")

    def test_long_quote_rejected(self):
        self.assertRejected(changed(quote=" ".join(["woord"] * 15)), "quote has 15 words")

    def test_short_quote_rejected(self):
        self.assertRejected(changed(quote="twee woorden"), "quote has 2 words")

    def test_translation_required_for_non_english(self):
        self.assertRejected(changed(quote_translation=None), "quote_translation is required")

    def test_future_date_rejected(self):
        entry = changed(id="2026-12-24-nl-first-tranche-published", date=date(2026, 12, 24))
        self.assertRejected(entry, "in the future")

    def test_date_before_directive_rejected(self):
        entry = changed(id="2023-01-01-nl-first-tranche-published", date=date(2023, 1, 1))
        self.assertRejected(entry, "before the directive", year="2023")

    def test_id_must_match_date_country_and_file(self):
        self.assertRejected(changed(date=date(2026, 5, 8)), "id date does not match")
        self.assertRejected(changed(country="DE"), "id country does not match")
        self.assertRejected(GOOD, "file name must be", filename="other.yaml")
        self.assertRejected(GOOD, "must be stored in data/entries/2026/", year="2025")

    def test_unknown_type_and_field_rejected(self):
        self.assertRejected(changed(type="opinion"), "unknown type")
        self.assertRejected(changed(summary="free text"), "unknown field 'summary'")

    def test_long_title_rejected(self):
        self.assertRejected(changed(title="x" * 141), "limit is 140")

    def test_article_numbers_checked(self):
        self.assertRejected(changed(epbd_articles=[7, 99]), "epbd_articles")
        self.assertEqual(entry_errors(changed(epbd_articles=[7, 11])), [])


class RepositoryData(unittest.TestCase):
    def test_committed_data_passes_all_gates(self):
        self.assertEqual(gates.check_all(common.DATA, today=date.today()), [])

    def test_duplicate_quote_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            (data / "entries" / "2026").mkdir(parents=True)
            (data / "domains.yaml").write_text(yaml.safe_dump(DOMAINS))
            (data / "sources.yaml").write_text(yaml.safe_dump({"sources": []}))
            for eid in (GOOD["id"], "2026-05-07-nl-same-again"):
                entry = changed(id=eid)
                (data / "entries" / "2026" / f"{eid}.yaml").write_text(yaml.safe_dump(entry, allow_unicode=True))
            errors = gates.check_all(data, today=TODAY)
            self.assertTrue(any("same source and quote" in e for e in errors), errors)

    def test_source_rules(self):
        sources = [
            {"id": "nl-ok", "country": "NL", "publisher": "IPLO", "url": "https://iplo.nl/a"},
            {"id": "de-wrong-prefix", "country": "NL", "publisher": "x", "url": "https://iplo.nl/b"},
            {"id": "nl-blog", "country": "NL", "publisher": "x", "url": "https://blog.example.org/"},
            {"id": "nl-ok", "country": "NL", "publisher": "x", "url": "https://iplo.nl/a"},
        ]
        errors = "\n".join(gates.check_sources(sources, DOMAINS))
        self.assertIn("id must start with 'nl-'", errors)
        self.assertIn("not an allowlisted official domain", errors)
        self.assertIn("duplicate id", errors)
        self.assertIn("duplicate url", errors)


class TextHandling(unittest.TestCase):
    PAGE = """<html><head><title>T</title><style>p{color:red}</style></head><body>
      <nav><a href="/">Home</a></nav>
      <script>var hidden = "must not appear";</script>
      <h1>Tijdlijn&nbsp;EPBD IV</h1>
      <p>Op 7 mei 2026 zijn de wijzigingen van het   Bbl en de
         Omgevingsregeling voor de 1e tranche bekend­gemaakt.</p>
      <ul><li>Eerste punt</li><li>Tweede “punt” – klaar</li></ul>
    </body></html>"""

    def test_extraction_drops_scripts_and_keeps_blocks_as_lines(self):
        text = common.html_to_text(self.PAGE)
        self.assertNotIn("must not appear", text)
        self.assertNotIn("color:red", text)
        self.assertIn("Tijdlijn EPBD IV\n", text)
        self.assertIn("Eerste punt\nTweede", text)

    def test_page_without_closing_head_tag_still_yields_text(self):
        page = "<html><head><title>T</title><meta charset=utf-8><body><p>Op 7 mei 2026 bekendgemaakt</p></body></html>"
        self.assertEqual(common.html_to_text(page), "Op 7 mei 2026 bekendgemaakt\n")

    def test_quote_matches_across_whitespace_and_typography(self):
        text = common.html_to_text(self.PAGE)
        self.assertTrue(common.quote_in_text("wijzigingen van het Bbl en de Omgevingsregeling voor de 1e tranche bekendgemaakt", text))
        self.assertTrue(common.quote_in_text('Tweede "punt" - klaar', text))

    def test_paraphrase_does_not_match(self):
        text = common.html_to_text(self.PAGE)
        self.assertFalse(common.quote_in_text("wijzigingen van het Bbl en de Omgevingsregeling zijn gepubliceerd", text))
        self.assertFalse(common.quote_in_text("Op 8 mei 2026 zijn de wijzigingen", text))


class FakeWeb:
    """Stand-in for common.fetch with scripted pages."""

    def __init__(self, pages):
        self.pages = pages

    def __call__(self, url):
        page = self.pages[url]
        if isinstance(page, Exception):
            raise page
        return Fetched(url=url, status=200, content_type="text/html", text=page)


LONG = "Vaste tekst van de pagina. " * 30


class Watcher(unittest.TestCase):
    SOURCES = [
        {"id": "nl-a", "country": "NL", "url": "https://iplo.nl/a"},
        {"id": "nl-b", "country": "NL", "url": "https://iplo.nl/b"},
    ]

    def run_watch(self, snapshots, pages, day):
        return watch.run(self.SOURCES, snapshots, fetch=FakeWeb(pages),
                         now=datetime(2026, 12, day, 5, 17, tzinfo=timezone.utc))

    def test_baseline_change_error_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp)
            a, b = "https://iplo.nl/a", "https://iplo.nl/b"

            first = self.run_watch(snap, {a: LONG + "\nRegel een\n", b: LONG}, 1)
            self.assertEqual([r["outcome"] for r in first["results"]], ["baseline", "baseline"])
            self.assertEqual(first["pending_review"], [], "a new source must not create a pending change")

            second = self.run_watch(snap, {a: LONG + "\nRegel een\n", b: LONG}, 2)
            self.assertEqual([r["outcome"] for r in second["results"]], ["unchanged", "unchanged"])
            index_before = (snap / "index.json").read_text()

            third = self.run_watch(snap, {a: LONG + "\nRegel een\nNieuw: bekendmaking december 2026\n", b: FetchError("HTTP 503")}, 3)
            self.assertEqual(third["changed"], ["nl-a"])
            self.assertEqual(third["errors"], ["nl-b"])
            self.assertEqual(third["pending_review"], ["nl-a"])
            self.assertNotEqual(index_before, (snap / "index.json").read_text())
            self.assertEqual((snap / "nl-b.txt").read_text(), LONG, "a failed fetch must not overwrite the snapshot")

            items = pending.pending(snap)
            self.assertEqual([i["id"] for i in items], ["nl-a"])
            self.assertEqual(items[0]["added"], ["Nieuw: bekendmaking december 2026"])
            self.assertEqual(items[0]["removed"], [])

            fourth = self.run_watch(snap, {a: LONG + "\nRegel een\nNieuw: bekendmaking december 2026\n", b: FetchError("HTTP 503")}, 4)
            self.assertEqual(fourth["pending_review"], ["nl-a"], "pending until triage marks it reviewed")
            state = json.loads((snap / "index.json").read_text())
            self.assertEqual(state["nl-b"]["consecutive_failures"], 2)

            pending.mark_reviewed(snap, ["nl-a"])
            self.assertEqual(pending.pending(snap), [])

            fifth = self.run_watch(snap, {a: LONG + "\nRegel een\nNieuw: bekendmaking december 2026\n", b: LONG}, 5)
            self.assertEqual(fifth["errors"], [])
            state = json.loads((snap / "index.json").read_text())
            self.assertNotIn("consecutive_failures", state["nl-b"])

    def test_unchanged_run_leaves_index_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp)
            pages = {"https://iplo.nl/a": LONG, "https://iplo.nl/b": LONG}
            self.run_watch(snap, pages, 1)
            before = (snap / "index.json").read_text()
            self.run_watch(snap, pages, 2)
            self.assertEqual(before, (snap / "index.json").read_text())
            self.assertIn("2026-12-02", (snap / "last_run.json").read_text())

    def test_removed_source_is_pruned(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp)
            pages = {"https://iplo.nl/a": LONG, "https://iplo.nl/b": LONG}
            self.run_watch(snap, pages, 1)
            watch.run(self.SOURCES[:1], snap, fetch=FakeWeb(pages), prune=True,
                      now=datetime(2026, 12, 2, 5, 17, tzinfo=timezone.utc))
            self.assertEqual(sorted(json.loads((snap / "index.json").read_text())), ["nl-a"])
            self.assertFalse((snap / "nl-b.txt").exists())
            self.assertFalse((snap / "reviewed" / "nl-b.txt").exists())

    def test_thin_page_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = self.run_watch(Path(tmp), {"https://iplo.nl/a": "Enable JavaScript", "https://iplo.nl/b": LONG}, 1)
            self.assertEqual(summary["thin"], ["nl-a"])
            self.assertIn("THIN", watch.markdown_report(summary))


class QuoteVerification(unittest.TestCase):
    URLS = {
        "found": "https://iplo.nl/a",
        "missing": "https://energy.ec.europa.eu/b",
        "thin": "https://www.rvo.nl/c",
        "unreachable": "https://www.rijksoverheid.nl/d",
        "unofficial": "https://example-news.com/e",
    }

    def test_found_missing_thin_unreachable_and_unofficial(self):
        quote = "wijzigingen van het Bbl en de Omgevingsregeling bekendgemaakt"
        pages = {
            self.URLS["found"]: LONG + "Op 7 mei 2026 zijn de wijzigingen van het Bbl\nen de Omgevingsregeling bekendgemaakt.",
            self.URLS["missing"]: LONG + "De wijzigingen van het Bbl zijn gepubliceerd.",
            self.URLS["thin"]: "Bitte JavaScript aktivieren " + quote,
            self.URLS["unreachable"]: FetchError("HTTP 403"),
            # no page for the unofficial host: fetching it would raise KeyError
        }
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for name, url in self.URLS.items():
                entry = changed(id=f"2026-05-07-nl-{name}", source_url=url, quote=quote)
                path = Path(tmp) / f"{entry['id']}.yaml"
                path.write_text(yaml.safe_dump(entry, allow_unicode=True))
                paths.append(path)
            results = {r["file"].split("-nl-")[1][:-5]: r for r in verify_quotes.verify(paths, fetch=FakeWeb(pages))}
        self.assertTrue(results["found"]["ok"])
        self.assertIn("NOT found", results["missing"]["detail"])
        self.assertIn("characters of text", results["thin"]["detail"])
        self.assertIn("could not fetch", results["unreachable"]["detail"])
        self.assertIn("not fetched", results["unofficial"]["detail"])
        self.assertEqual(sum(r["ok"] for r in results.values()), 1)


class RealFetch(unittest.TestCase):
    """common.fetch against a real local HTTP server."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        root = Path(cls.dir.name)
        (root / "page.html").write_bytes(
            '<html><head><meta charset="iso-8859-1"></head><body><p>Geb\xe4udeenergiegesetz ge\xe4ndert</p>'
            "<script>x()</script></body></html>".encode("iso-8859-1"))

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=str(root), **k)

            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/zipped":
                    body = gzip.compress(b"<html><body><p>Gezipte pagina</p></body></html>")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Encoding", "gzip")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    super().do_GET()

        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        # Reach the local test server directly even when a proxy is configured.
        cls._no_proxy = {k: os.environ.get(k) for k in ("no_proxy", "NO_PROXY")}
        os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.dir.cleanup()
        for key, value in cls._no_proxy.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_fetch_decodes_charset_and_extracts_text(self):
        fetched = common.fetch(f"{self.base}/page.html", allow_http=True)
        self.assertEqual(fetched.status, 200)
        self.assertEqual(fetched.text, "Gebäudeenergiegesetz geändert\n")

    def test_gzip_body_is_decoded(self):
        fetched = common.fetch(f"{self.base}/zipped", allow_http=True)
        self.assertEqual(fetched.text, "Gezipte pagina\n")
        self.assertGreater(fetched.raw_bytes, 0)

    def test_missing_page_raises(self):
        with self.assertRaises(FetchError) as ctx:
            common.fetch(f"{self.base}/nope.html", allow_http=True)
        self.assertIn("404", str(ctx.exception))

    def test_plain_http_refused_by_default(self):
        with self.assertRaises(FetchError):
            common.fetch(f"{self.base}/page.html")


if __name__ == "__main__":
    unittest.main()
