"""Tests for the plan table, the rotation, the milestones and the built site."""
from __future__ import annotations

import tempfile
import unittest
import xml.dom.minidom
from datetime import date
from pathlib import Path

from tools import build_site, common, gates, plans, scout, verify_quotes, watch
from tools.common import Fetched

PAGE = """Germany
Draft National Building Renovation Plan (1 January 2020)
The draft plans for each country are listed below in the original language
Belgium (Walloon Region)
Commission feedback and assessment on the draft National Building Renovation Plan (14 July 2026)
Draft National Building Renovation Plan for Wallonia \u2013 in French \u2013 English translation (23 December 2025)
Ireland
Assesment ongoing and to be published Q1 2027
Draft National Building Renovation Plan \u2013 in English (1 December 2026)
Spain
Final National Building Renovation Plan \u2013 in Spanish \u2013 English translation (05 January 2027)
Draft National Building Renovation Plan \u2013 in Spanish (29 December 2025)
NBRP spreadsheet \u2013 submitted by Spain
What do the plans contain?
Sweden
Draft National Building Renovation Plan (1 May 2026)
"""


class Plans(unittest.TestCase):
    def test_reads_only_the_list(self):
        self.assertEqual(sorted(plans.parse(PAGE)), ["BE", "ES", "IE"])

    def test_fields(self):
        got = plans.parse(PAGE)
        self.assertEqual(got["BE"]["draft"], date(2025, 12, 23))
        self.assertEqual(got["BE"]["feedback"], date(2026, 7, 14))
        self.assertEqual(got["BE"]["region"], "Walloon Region")
        self.assertIsNone(got["BE"]["final"])
        self.assertEqual(got["IE"]["feedback_note"], "Under assessment")
        self.assertEqual(got["ES"]["final"], date(2027, 1, 5))

    def test_real_snapshot_is_understood(self):
        # Fails when the Commission changes the page so that the table would silently empty.
        self.assertGreaterEqual(len(plans.load(common.SNAPSHOTS)["states"]), 21)


class Rotation(unittest.TestCase):
    def test_every_state_within_seven_weeks(self):
        for start in (1, 20, 40):
            seen = {c for week in range(start, start + 7) for c in scout.countries_for(week)}
            self.assertEqual(len(seen), 27)


class IgnoredLines(unittest.TestCase):
    def test_access_date_is_dropped(self):
        text = "Nya regler\nH\u00e4mtad 2027-01-01.\nSlut\n"
        self.assertEqual(watch.drop_ignored(text, r"H\u00e4mtad \d{4}-\d{2}-\d{2}"), "Nya regler\nSlut\n")
        self.assertEqual(watch.drop_ignored(text, None), text)


class Milestones(unittest.TestCase):
    item = {"id": "x", "date": date(2030, 1, 1), "title": "T", "who": "W", "quote": "all new buildings",
            "url": "https://energy.ec.europa.eu/x"}

    def test_gate(self):
        self.assertEqual(gates.check_milestones([self.item], {"EU": ["europa.eu"]}), [])
        bad = dict(self.item, url="https://example.com/x")
        self.assertTrue(gates.check_milestones([bad], {"EU": ["europa.eu"]}))

    def test_quote_is_checked(self):
        fetch = lambda url: Fetched(url, 200, "text/html", "as of 2030 all new buildings count\n")
        self.assertTrue(verify_quotes.verify_milestones([self.item], fetch)[0]["ok"])
        self.assertFalse(verify_quotes.verify_milestones([dict(self.item, quote="all old buildings")], fetch)[0]["ok"])


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "site"
        build_site.build(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_page_and_feed_for_every_state(self):
        for code in common.COUNTRIES:
            folder = self.out / "country" / code.lower()
            self.assertTrue((folder / "index.html").exists())
            xml.dom.minidom.parse(str(folder / "feed.xml"))

    def test_internal_links_resolve(self):
        import re
        for page in self.out.rglob("*.html"):
            if page.name == "404.html":
                continue
            html = page.read_text(encoding="utf-8")
            for href in re.findall(r'href="([^"]+)"', html):
                if re.match(r"(https?|mailto|webcal):", href):
                    continue
                path, _, anchor = href.partition("#")
                target = (page.parent / path).resolve() if path else page
                if target.is_dir():
                    target = target / "index.html"
                self.assertTrue(target.exists(), f"{page}: {href}")
                if anchor:
                    self.assertIn(f'id="{anchor}"', target.read_text(encoding="utf-8"), f"{page}: {href}")

    def test_navigation_never_opens_a_raw_feed(self):
        html = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('<a href="feed.xml"', html)

    def test_calendar_lines_are_short_and_crlf(self):
        raw = (self.out / "deadlines.ics").read_bytes()
        self.assertTrue(raw.endswith(b"END:VCALENDAR\r\n"))
        self.assertTrue(all(len(line) <= 75 for line in raw.split(b"\r\n")))
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))


if __name__ == "__main__":
    unittest.main()
