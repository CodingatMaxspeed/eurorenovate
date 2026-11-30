"""Build the static site from data/entries into _site/.

    python -m tools.build_site             # preview build, marked as such, noindex
    python -m tools.build_site --release   # refuses to run without a complete legal notice

Output depends only on the repository contents (no clock, no network), so the
same commit always produces the same site.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date, datetime
from html import escape
from pathlib import Path
from urllib.parse import urlparse

from . import common, gates
from .common import COUNTRIES, ENTRY_TYPES

SITE_SRC = common.ROOT / "site"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
IMPRINT_FIELDS = ("name", "street", "postcode_city", "country", "email")


def _date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(value)


def human(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def load(data: Path) -> dict:
    entries = []
    for _path, raw in gates.load_entries(data / "entries"):
        entry = dict(raw)
        entry["date"] = _date(entry["date"])
        entry["source"] = dict(entry["source"], retrieved=_date(entry["source"]["retrieved"]))
        entries.append(entry)
    entries.sort(key=lambda e: (e["date"], e["id"]), reverse=True)
    sources = common.load_yaml(data / "sources.yaml")["sources"]
    return {
        "entries": entries,
        "sources": sources,
        "watched": sorted({s["country"] for s in sources}),
        "site": common.load_yaml(data / "site.yaml"),
    }


def missing_imprint(site: dict) -> list[str]:
    imprint = site.get("imprint") or {}
    return [f for f in IMPRINT_FIELDS if not str(imprint.get(f) or "").strip()]


# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------

def shell(ctx: dict, *, title: str, body: str, depth: int, current: str, description: str) -> str:
    up = "../" * depth
    nav = [("changes", "Changes", up or "./"), ("coverage", "Coverage", f"{up}#coverage"),
           ("about", "About", f"{up}about/"), ("feed", "Feed", f"{up}feed.xml")]
    here = ' aria-current="page"'
    links = "".join(
        f'<a href="{href}"{here if key == current else ""}>{label}</a>'
        for key, label, href in nav
    )
    preview = "" if ctx["release"] else (
        '<p class="preview">Preview build. Not published, not for citation.</p>')
    robots = "" if ctx["release"] else '<meta name="robots" content="noindex">'
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(description, quote=True)}">
{robots}
<link rel="stylesheet" href="{up}style.css">
<link rel="alternate" type="application/atom+xml" title="EuroRenovate changes" href="{up}feed.xml">
</head>
<body>
{preview}
<div class="page">
<header class="masthead">
<a class="wordmark" href="{up or './'}">Euro<span>Renovate</span></a>
<nav aria-label="Site">{links}</nav>
</header>
<main>
{body}
</main>
<footer class="colophon">
<p>Entries are selected and titled by an AI system and approved by a person before they appear. Each quote is checked against its source automatically. This is not legal advice.</p>
<nav aria-label="Footer"><a href="{up}about/">How this works</a><a href="{up}imprint/">Legal notice</a><a href="{up}entries.json">Data as JSON</a></nav>
</footer>
</div>
</body>
</html>
"""


def entry_html(entry: dict, up: str) -> str:
    source = entry["source"]
    lang = escape(source["language"], quote=True)
    translation = ""
    if entry.get("quote_translation"):
        translation = (f'<p class="translation">Unofficial machine translation: '
                       f'{escape(entry["quote_translation"])}</p>')
    articles = ""
    if entry.get("epbd_articles"):
        nums = ", ".join(str(a) for a in entry["epbd_articles"])
        articles = f" Directive article{'s' if len(entry['epbd_articles']) > 1 else ''} {nums}."
    country = entry["country"]
    return f"""<li class="entry" id="{escape(entry['id'], quote=True)}">
<div class="dateline">
<p class="date"><time datetime="{entry['date'].isoformat()}">{human(entry['date'])}</time></p>
<p class="place"><a href="{up}country/{country.lower()}/">{escape(COUNTRIES[country])}</a></p>
</div>
<div>
<h3><a href="{escape(source['url'], quote=True)}" rel="external noopener">{escape(entry['title'])}</a></h3>
<p class="quote" lang="{lang}"><q>{escape(entry['quote'])}</q></p>
{translation}
<p class="meta">{escape(ENTRY_TYPES[entry['type']])}.{articles} Source: {escape(source['publisher'])}, read on {human(source['retrieved'])}.</p>
</div>
</li>"""


def log_html(entries: list[dict], up: str) -> str:
    return '<ol class="log" reversed>\n' + "\n".join(entry_html(e, up) for e in entries) + "\n</ol>"


def index_page(ctx: dict) -> str:
    entries, watched = ctx["entries"], ctx["watched"]
    counts = {}
    for entry in entries:
        counts[entry["country"]] = counts.get(entry["country"], 0) + 1

    latest = ""
    if entries:
        first = entries[0]
        source = first["source"]
        latest = f"""<section class="latest" aria-label="Most recent change">
<p class="when">Most recent change, {human(first['date'])}, {escape(COUNTRIES[first['country']])}</p>
<blockquote lang="{escape(source['language'], quote=True)}"><q>{escape(first['quote'])}</q></blockquote>
<p class="what"><a href="{escape(source['url'], quote=True)}" rel="external noopener">{escape(first['title'])}</a></p>
<p class="meta">Source: {escape(source['publisher'])}</p>
</section>"""

    if entries:
        log = log_html(entries, "")
    else:
        log = '<p class="empty">No changes logged yet. The first entries appear after the first weekly review.</p>'

    rows = []
    for code in ["EU"] + sorted((c for c in COUNTRIES if c != "EU"), key=COUNTRIES.get):
        name = escape(COUNTRIES[code])
        if code in watched or code in counts:
            n = counts.get(code, 0)
            status = f"{n} entr{'y' if n == 1 else 'ies'}" if code in watched else f"{n} entr{'y' if n == 1 else 'ies'}, not watched"
            rows.append(f'<li><span class="code">{code}</span><a href="country/{code.lower()}/">{name}</a>'
                        f'<span class="count">{status}</span></li>')
        else:
            rows.append(f'<li class="off"><span class="code">{code}</span>{name}<span class="count">not yet</span></li>')
    watched_states = [c for c in watched if c != "EU"]
    eu_note = " and the EU level" if "EU" in watched else ""

    body = f"""<section class="opening">
<h1>What changed in EU building renovation law, and where it says so</h1>
<p class="lede">A dated log of how the member states are putting the Energy Performance of Buildings Directive into national law. Every entry links to an official page and quotes it.</p>
{latest}
</section>
<section aria-labelledby="changes">
<h2 id="changes">All changes</h2>
<p>Newest first. The date is the date of the event, not the day it was noticed.</p>
{log}
</section>
<section aria-labelledby="coverage">
<h2 id="coverage">Coverage</h2>
<p>{len(watched_states)} of 27 member states{eu_note} are watched so far. A country without entries may still have changed its law: it only means nobody is looking yet.</p>
<ul class="coverage">
{chr(10).join(rows)}
</ul>
</section>"""
    return shell(ctx, title="EuroRenovate: changes in EU building renovation law", body=body, depth=0,
                 current="changes",
                 description="Dated, sourced log of how EU member states transpose the Energy Performance of Buildings Directive.")


def country_page(ctx: dict, code: str) -> str:
    name = COUNTRIES[code]
    entries = [e for e in ctx["entries"] if e["country"] == code]
    sources = [s for s in ctx["sources"] if s["country"] == code]
    if entries:
        log = log_html(entries, "../../")
    elif sources:
        log = f'<p class="empty">No changes logged for {escape(name)} yet. Its sources are checked daily and reviewed once a week.</p>'
    else:
        log = f'<p class="empty">Nothing here yet. The official sources for {escape(name)} are not watched.</p>'
    if sources:
        items = "\n".join(
            f'<li><a href="{escape(s["url"], quote=True)}" rel="external noopener">{escape(s["publisher"])}</a>'
            f' ({escape(urlparse(s["url"]).hostname or "")})</li>' for s in sources)
        watched = f"""<h2>Pages checked daily</h2>
<p>A change on one of these pages is reviewed within a week. Changes published elsewhere can be missed.</p>
<ul>{items}</ul>"""
    else:
        watched = ""
    body = f"""<div class="prose">
<h1>{escape(name)}</h1>
</div>
{log}
<div class="prose">
{watched}
</div>"""
    return shell(ctx, title=f"{name}: EPBD transposition changes | EuroRenovate", body=body, depth=2, current="",
                 description=f"Sourced log of changes to how {name} transposes the Energy Performance of Buildings Directive.")


def about_page(ctx: dict) -> str:
    watched = ctx["watched"]
    names = ", ".join(COUNTRIES[c] for c in watched if c != "EU")
    repo = (ctx["site"].get("repository") or "").strip()
    repo_line = (f'<p>The source list, every entry and the checking code are public: '
                 f'<a href="{escape(repo, quote=True)}" rel="external noopener">{escape(repo)}</a>.</p>') if repo else ""
    imprint = ctx["site"].get("imprint") or {}
    email = str(imprint.get("email") or "").strip()
    contact = (f'Write to <a href="mailto:{escape(email, quote=True)}">{escape(email)}</a>.' if email
               else "A contact address will be listed in the legal notice.")
    body = f"""<div class="prose">
<h1>How this works</h1>
<p>EuroRenovate records dated changes in how EU member states transpose Directive (EU) 2024/1275, the Energy Performance of Buildings Directive. An entry says what happened, when, and quotes a few words from an official page so that you can check it yourself.</p>

<h2>What is watched</h2>
<p>A fixed list of official pages is fetched once a day and compared with the previous day. At present the list covers the EU level and {escape(names)}. Each country page names the pages checked for it.</p>

<h2>Who writes the entries</h2>
<p>An AI system (Claude, made by Anthropic) reviews the detected changes once a week, decides which ones concern the directive, and proposes entries. A person reads each proposal and approves it before it appears. The title of an entry and any translation of a quote are written by the AI system. The quote itself is copied from the source.</p>

<h2>What is checked automatically</h2>
<ul>
<li>The source must be on a list of official domains: EU institutions, national governments, parliaments and law gazettes.</li>
<li>The quoted words must be found on the cited page when it is fetched again. A paraphrase fails this check.</li>
<li>Quotes are limited to 14 words. Dates must be real and not in the future.</li>
</ul>

<h2>What this is not</h2>
<ul>
<li>It is not legal advice and not a summary of what a law requires. Read the source.</li>
<li>It is not complete. A change published on a page that is not watched will be missed, and most member states are not watched yet.</li>
<li>Translations are unofficial machine translations, given only to help you decide whether to open the source.</li>
</ul>

<h2>Corrections</h2>
<p>If an entry is wrong, misdated or points to the wrong page, please say so. {contact}</p>

<h2>Feeds</h2>
<p>All entries are available as an <a href="../feed.xml">Atom feed</a> and as <a href="../entries.json">JSON</a>.</p>
{repo_line}
</div>"""
    return shell(ctx, title="How this works | EuroRenovate", body=body, depth=1, current="about",
                 description="How EuroRenovate finds, checks and publishes changes, and what it does not cover.")


def imprint_page(ctx: dict) -> str:
    imprint = ctx["site"].get("imprint") or {}
    if missing_imprint(ctx["site"]):
        details = "<p>The legal notice has not been filled in yet. This site is not published.</p>"
    else:
        e = {k: escape(str(imprint[k])) for k in IMPRINT_FIELDS}
        details = f"""<p>Responsible for this site:</p>
<address>{e['name']}<br>{e['street']}<br>{e['postcode_city']}<br>{e['country']}</address>
<p>Email: <a href="mailto:{e['email']}">{e['email']}</a></p>"""
    body = f"""<div class="prose">
<h1>Legal notice</h1>
{details}
<h2>Content</h2>
<p>Entries are produced with the help of an AI system and reviewed by a person. They are provided without any guarantee of accuracy or completeness and are not legal advice. Quotes remain the work of the cited authorities.</p>
<h2>Privacy</h2>
<p>This site sets no cookies, loads nothing from third parties and runs no analytics. Fonts are served from this site. The hosting provider processes your IP address to deliver the pages.</p>
</div>"""
    return shell(ctx, title="Legal notice | EuroRenovate", body=body, depth=1, current="",
                 description="Legal notice and privacy information for EuroRenovate.")


def not_found_page(ctx: dict) -> str:
    base = ctx["site"]["base_url"].rstrip("/")
    body = f"""<div class="prose">
<h1>This page does not exist</h1>
<p>The address may be mistyped, or the entry was corrected and moved. <a href="{base}/">See all changes</a>.</p>
</div>"""
    html = shell(ctx, title="Page not found | EuroRenovate", body=body, depth=0, current="", description="Page not found.")
    # A 404 page is served from any path, so its assets need absolute addresses.
    return html.replace('href="style.css"', f'href="{base}/style.css"').replace('href="./"', f'href="{base}/"') \
        .replace('href="#coverage"', f'href="{base}/#coverage"').replace('href="about/"', f'href="{base}/about/"') \
        .replace('href="feed.xml"', f'href="{base}/feed.xml"').replace('href="imprint/"', f'href="{base}/imprint/"') \
        .replace('href="entries.json"', f'href="{base}/entries.json"')


# --------------------------------------------------------------------------
# Feeds
# --------------------------------------------------------------------------

def latest_stamp(entries: list[dict]) -> str:
    if not entries:
        return "2024-05-08T00:00:00Z"
    return max(max(e["date"], e["source"]["retrieved"]) for e in entries).isoformat() + "T00:00:00Z"


def atom_feed(ctx: dict) -> str:
    base = ctx["site"]["base_url"].rstrip("/")
    items = []
    for e in ctx["entries"]:
        s = e["source"]
        text = f'"{e["quote"]}"' + (f' (unofficial machine translation: {e["quote_translation"]})' if e.get("quote_translation") else "")
        items.append(f"""<entry>
<id>{base}/#{escape(e['id'])}</id>
<title>{escape(COUNTRIES[e['country']])}: {escape(e['title'])}</title>
<updated>{e['date'].isoformat()}T00:00:00Z</updated>
<link rel="alternate" href="{base}/#{escape(e['id'], quote=True)}"/>
<link rel="via" href="{escape(s['url'], quote=True)}"/>
<category term="{escape(e['country'], quote=True)}"/>
<category term="{escape(e['type'], quote=True)}"/>
<summary>{escape(text)} Source: {escape(s['publisher'])}.</summary>
</entry>""")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<id>{base}/</id>
<title>EuroRenovate: changes in EU building renovation law</title>
<subtitle>Dated, sourced changes in the transposition of Directive (EU) 2024/1275.</subtitle>
<updated>{latest_stamp(ctx['entries'])}</updated>
<link rel="self" href="{base}/feed.xml"/>
<link rel="alternate" href="{base}/"/>
<author><name>EuroRenovate</name></author>
{chr(10).join(items)}
</feed>
"""


def json_feed(ctx: dict) -> str:
    out = []
    for e in ctx["entries"]:
        item = {
            "id": e["id"], "date": e["date"].isoformat(), "country": e["country"], "type": e["type"],
            "title": e["title"], "quote": e["quote"],
            "source": dict(e["source"], retrieved=e["source"]["retrieved"].isoformat()),
        }
        for key in ("quote_translation", "epbd_articles"):
            if e.get(key):
                item[key] = e[key]
        out.append(item)
    return json.dumps({
        "about": "Changes in the national transposition of Directive (EU) 2024/1275. Titles and translations are machine-written; quotes are verbatim from the source.",
        "updated": latest_stamp(ctx["entries"]),
        "watched": ctx["watched"],
        "entries": out,
    }, indent=2, ensure_ascii=False) + "\n"


# --------------------------------------------------------------------------

def build(out: Path, data: Path = common.DATA, release: bool = False) -> list[Path]:
    ctx = load(data)
    ctx["release"] = release
    if release:
        missing = missing_imprint(ctx["site"])
        if missing:
            raise SystemExit(
                "release build refused: legal notice incomplete in data/site.yaml (missing: "
                + ", ".join(missing) + ")")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    written = []

    def write(rel: str, text: str):
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        written.append(path)

    write("index.html", index_page(ctx))
    write("about/index.html", about_page(ctx))
    write("imprint/index.html", imprint_page(ctx))
    write("404.html", not_found_page(ctx))
    pages = ["", "about/", "imprint/"]
    for code in sorted(set(ctx["watched"]) | {e["country"] for e in ctx["entries"]}):
        write(f"country/{code.lower()}/index.html", country_page(ctx, code))
        pages.append(f"country/{code.lower()}/")
    write("feed.xml", atom_feed(ctx))
    write("entries.json", json_feed(ctx))
    shutil.copy(SITE_SRC / "style.css", out / "style.css")
    shutil.copytree(SITE_SRC / "fonts", out / "fonts")
    write(".nojekyll", "")
    base = ctx["site"]["base_url"].rstrip("/")
    if release:
        write("CNAME", (urlparse(base).hostname or "") + "\n")
        write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")
        urls = "\n".join(f"<url><loc>{base}/{p}</loc></url>" for p in pages)
        write("sitemap.xml", f'<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n')
    else:
        write("robots.txt", "User-agent: *\nDisallow: /\n")
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=common.ROOT / "_site")
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args(argv)
    written = build(args.out, release=args.release)
    print(f"Built {len(written)} files into {args.out} ({'release' if args.release else 'preview'}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
