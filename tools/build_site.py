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
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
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

def shell(ctx: dict, *, title: str, body: str, depth: int, current: str, description: str,
          root: str | None = None) -> str:
    up = root if root is not None else "../" * depth
    home = up or "./"
    nav = [("changes", "Changes", home), ("coverage", "Coverage", f"{up}#coverage"),
           ("about", "About", f"{up}about/"), ("feed", "Feed", f"{up}feed.xml")]
    here = ' aria-current="page"'
    links = "".join(
        f'<a href="{href}"{here if key == current else ""}>{label}</a>'
        for key, label, href in nav
    )
    release = ctx["release"]
    notice = "" if release else '<p class="notice">Preview build. Not published.</p>'
    robots = "" if release else '<meta name="robots" content="noindex">'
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
{notice}
<header class="top pine">
<div class="inner">
<a class="wordmark" href="{home}">EuroRenovate</a>
<nav aria-label="Site">{links}</nav>
</div>
</header>
<main>
{body}
</main>
<footer class="foot pine">
<div class="inner">
<div>
<a class="wordmark" href="{home}">EuroRenovate</a>
<p class="about">A dated record of how the EU member states put the Energy Performance of Buildings Directive into national law, quoted from official sources.</p>
</div>
<nav aria-label="Footer">
<a href="{home}">All changes</a><a href="{up}#coverage">Coverage</a>
<a href="{up}about/">How this works</a><a href="{up}imprint/">Legal notice</a>
<a href="{up}feed.xml">Atom feed</a><a href="{up}entries.json">Data as JSON</a>
</nav>
<p class="small">An independent project, not affiliated with the European Union or any government. Entries are selected and written by an AI system and published without human review. Quotes are checked against the source automatically. Not legal advice.</p>
</div>
</footer>
</body>
</html>
"""


def pagehead(heading: str, sub: str = "") -> str:
    sub_html = f"\n<p>{escape(sub)}</p>" if sub else ""
    return f"""<section class="pagehead pine">
<div class="inner">
<h1>{escape(heading)}</h1>{sub_html}
</div>
</section>"""


def plural(n: int) -> str:
    return f"{n} change{'' if n == 1 else 's'}"


def counts_by_country(entries: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry["country"]] = counts.get(entry["country"], 0) + 1
    return counts


def map_svg(ctx: dict, up: str) -> str:
    """Outline map of the member states; watched ones are filled and link to their page."""
    data, watched, entries = ctx["map"], ctx["watched"], ctx["entries"]
    counts = counts_by_country(entries)
    shapes = []
    for code in sorted(data["eu"], key=COUNTRIES.get):
        name = escape(COUNTRIES[code])
        if code in watched:
            shapes.append(f'<a href="{up}country/{code.lower()}/"><title>{name}, {plural(counts.get(code, 0))}</title>'
                          f'<path class="state watched" d="{data["eu"][code]}"/></a>')
        else:
            shapes.append(f'<path class="state" d="{data["eu"][code]}"><title>{name}, not watched yet</title></path>')
    marker = ""
    # Only mark the map when the most recent entry belongs to a member state.
    latest = entries[0] if entries and entries[0]["country"] in data["label"] else None
    if latest:
        x, y = data["label"][latest["country"]]
        marker = (f'<circle class="pulse" cx="{x}" cy="{y}" r="16"/>'
                  f'<circle class="latest-ring" cx="{x}" cy="{y}" r="16"/>'
                  f'<circle class="latest-dot" cx="{x}" cy="{y}" r="5.5"/>')
    names = ", ".join(COUNTRIES[c] for c in sorted(watched, key=COUNTRIES.get) if c != "EU")
    label = f"Map of the 27 EU member states. Watched so far: {names or 'none'}."
    return (f'<svg viewBox="{data["viewBox"]}" role="img" aria-label="{escape(label, quote=True)}">'
            f'<path class="context" d="{data["context"]}"/>' + "".join(shapes) + marker + "</svg>")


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
<div class="when">
<time datetime="{entry['date'].isoformat()}">{human(entry['date'])}</time>
<a class="where" href="{up}country/{country.lower()}/">{escape(COUNTRIES[country])}</a>
</div>
<div class="what">
<h3>{escape(entry['title'])}</h3>
<blockquote class="quote" lang="{lang}"><q>{escape(entry['quote'])}</q></blockquote>
{translation}
<p class="meta">{escape(ENTRY_TYPES[entry['type']])}.{articles}</p>
<p class="source"><a href="{escape(source['url'], quote=True)}" rel="external noopener">Read the source: {escape(source['publisher'])}</a><span>Read on {human(source['retrieved'])}</span></p>
</div>
</li>"""


def log_html(entries: list[dict], up: str) -> str:
    return '<ol class="log" reversed>\n' + "\n".join(entry_html(e, up) for e in entries) + "\n</ol>"


def index_page(ctx: dict) -> str:
    entries, watched = ctx["entries"], ctx["watched"]
    counts = counts_by_country(entries)

    latest = ""
    if entries:
        first = entries[0]
        latest = f"""<div class="latest">
<div class="inner">
<p class="label">Latest change<b>{human(first['date'])}</b></p>
<p class="headline"><a href="#{escape(first['id'], quote=True)}"><span>{escape(COUNTRIES[first['country']])}.</span> {escape(first['title'])}</a></p>
</div>
</div>"""

    ring_legend = '<li class="is-latest">Latest change</li>' if entries and entries[0]["country"] in ctx["map"]["label"] else ""

    if entries:
        log = log_html(entries, "")
    else:
        log = '<p class="empty">No changes logged yet. The first entries appear after the first weekly review.</p>'

    rows = []
    for code in ["EU"] + sorted((c for c in COUNTRIES if c != "EU"), key=COUNTRIES.get):
        name = escape(COUNTRIES[code])
        if code in watched or code in counts:
            status = plural(counts.get(code, 0)) + ("" if code in watched else ", not watched")
            rows.append(f'<li><span class="name"><a href="country/{code.lower()}/">{name}</a></span>'
                        f'<span class="count">{status}</span></li>')
        else:
            rows.append(f'<li class="unwatched"><span class="name">{name}</span><span class="count">Not yet</span></li>')
    watched_states = [c for c in watched if c != "EU"]
    eu_note = " and the EU level" if "EU" in watched else ""

    body = f"""<section class="hero pine">
<div class="inner">
<div>
<h1>Europe is rewriting its building law. Follow it at the source.</h1>
<p class="lede">The 27 member states are putting the Energy Performance of Buildings Directive into national law. EuroRenovate logs each step with its date and the words of the official source.</p>
<p class="actions"><a class="button" href="#changes">Read the latest changes</a><a class="plain" href="feed.xml">Subscribe to the feed</a></p>
</div>
<figure class="map">
{map_svg(ctx, "")}
<ul class="legend"><li class="is-watched">Watched</li><li>Not watched yet</li>{ring_legend}</ul>
</figure>
</div>
{latest}
</section>
<section class="band paper" aria-labelledby="changes">
<div class="inner">
<div class="band-head">
<h2 id="changes">The record</h2>
<p>Each entry is a date, an official page and a few of its own words. Newest first. The date is the date of the event, not the day it was noticed.</p>
</div>
{log}
</div>
</section>
<section class="band tint" aria-labelledby="coverage">
<div class="inner">
<div class="band-head">
<h2 id="coverage">Twenty-seven states, one directive</h2>
<p>{len(watched_states)} of 27 member states{eu_note} are watched so far. A country without entries may still have changed its law: it only means nobody is looking yet.</p>
</div>
<ul class="coverage">
{chr(10).join(rows)}
</ul>
</div>
</section>
<section class="band paper" aria-labelledby="method">
<div class="inner">
<div class="band-head">
<h2 id="method">Nothing appears without its source</h2>
<p>The AI system picks and writes the entries. Strict automatic checks decide whether a quote is genuine.</p>
</div>
<ol class="steps">
<li><h3>Watched daily</h3><p>Official pages of the EU and the member states are fetched every day and compared with the day before.</p></li>
<li><h3>Reviewed weekly</h3><p>An AI system reads what changed and writes the entries. No person checks them before they appear.</p></li>
<li><h3>Checked at the source</h3><p>Every quote must be found, word for word, on the official page it cites. A paraphrase fails.</p></li>
</ol>
<p class="more"><a href="about/">How this works in detail</a></p>
</div>
</section>"""
    return shell(ctx, title="EuroRenovate: changes in EU building renovation law", body=body, depth=0,
                 current="changes",
                 description="Dated, sourced record of how EU member states transpose the Energy Performance of Buildings Directive.")


def country_page(ctx: dict, code: str) -> str:
    name = COUNTRIES[code]
    entries = [e for e in ctx["entries"] if e["country"] == code]
    sources = [s for s in ctx["sources"] if s["country"] == code]
    if sources:
        sub = f"{plural(len(entries)).capitalize()} logged. {len(sources)} official page{'' if len(sources) == 1 else 's'} checked daily."
    else:
        sub = f"{plural(len(entries)).capitalize()} logged. Its official sources are not watched yet."
    if entries:
        log = log_html(entries, "../../")
    elif sources:
        log = f'<p class="empty">No changes logged for {escape(name)} yet. Its sources are checked daily and reviewed once a week.</p>'
    else:
        log = f'<p class="empty">Nothing here yet. The official sources for {escape(name)} are not watched.</p>'
    watched = ""
    if sources:
        items = "\n".join(
            f'<li><a href="{escape(s["url"], quote=True)}" rel="external noopener">{escape(s["publisher"])}</a>'
            f' ({escape(urlparse(s["url"]).hostname or "")})</li>' for s in sources)
        watched = f"""<section class="band tint">
<div class="inner">
<div class="prose">
<h2>Pages checked daily</h2>
<p>A change on one of these pages is reviewed within a week. Changes published elsewhere can be missed.</p>
<ul>{items}</ul>
</div>
</div>
</section>"""
    body = f"""{pagehead(name, sub)}
<section class="band paper">
<div class="inner">
{log}
</div>
</section>
{watched}"""
    return shell(ctx, title=f"{name}: EPBD transposition changes | EuroRenovate", body=body, depth=2, current="",
                 description=f"Sourced record of changes to how {name} transposes the Energy Performance of Buildings Directive.")


def prose_page(heading: str, sub: str, inner: str) -> str:
    return f"""{pagehead(heading, sub)}
<section class="band paper">
<div class="inner">
<div class="prose">
{inner}
</div>
</div>
</section>"""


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
    inner = f"""<p>EuroRenovate records dated changes in how EU member states transpose Directive (EU) 2024/1275, the Energy Performance of Buildings Directive. An entry says what happened, when, and quotes a few words from an official page so that you can check it yourself.</p>

<h2>What is watched</h2>
<p>A fixed list of official pages is fetched once a day and compared with the previous day. At present the list covers the EU level and {escape(names)}. Each country page names the pages checked for it.</p>

<h2>Who writes the entries</h2>
<p>An AI system (Claude, made by Anthropic) reviews the detected changes once a week, decides which ones concern the directive, and writes the entries. They are published automatically once the checks pass. No person reads them first. The title of an entry and any translation of a quote are written by the AI system. The quote itself is copied from the source.</p>

<h2>What is checked automatically</h2>
<ul>
<li>The source must be on a list of official domains: EU institutions, national governments, parliaments and law gazettes.</li>
<li>The quoted words must be found on the cited page when it is fetched again. A paraphrase fails this check.</li>
<li>Quotes are limited to 14 words. Dates must be real and not in the future.</li>
</ul>

<h2>What this is not</h2>
<ul>
<li>It is not an official publication. EuroRenovate is independent and not affiliated with the European Union or any government.</li>
<li>It is not legal advice and not a summary of what a law requires. Read the source.</li>
<li>It is not complete. A change published on a page that is not watched will be missed, and most member states are not watched yet.</li>
<li>Translations are unofficial machine translations, given only to help you decide whether to open the source.</li>
</ul>

<h2>Corrections</h2>
<p>If an entry is wrong, misdated or points to the wrong page, please say so. {contact}</p>

<h2>Feeds</h2>
<p>All entries are available as an <a href="../feed.xml">Atom feed</a> and as <a href="../entries.json">JSON</a>.</p>
{repo_line}"""
    body = prose_page("How this works", "What is watched, who writes the entries, and what is checked before anything appears.", inner)
    return shell(ctx, title="How this works | EuroRenovate", body=body, depth=1, current="about",
                 description="How EuroRenovate finds, checks and publishes changes, and what it does not cover.")


def imprint_page(ctx: dict) -> str:
    imprint = ctx["site"].get("imprint") or {}
    if missing_imprint(ctx["site"]):
        details = "<p>The legal notice has not been filled in yet. This site is not published.</p>"
    else:
        e = {k: escape(str(imprint[k])) for k in IMPRINT_FIELDS}
        details = f"""<p>Information pursuant to § 5 DDG and § 18 MStV. Provider of this site, and responsible for its content within the meaning of § 18 (2) MStV:</p>
<address>{e['name']}<br>{e['street']}<br>{e['postcode_city']}<br>{e['country']}</address>
<p>Email: <a href="mailto:{e['email']}">{e['email']}</a></p>"""
    inner = f"""{details}
<h2>Content</h2>
<p>EuroRenovate is an independent project and not affiliated with the European Union or any government. Entries are produced by an AI system and published without human review. They are provided without any guarantee of accuracy or completeness and are not legal advice. Quotes remain the work of the cited authorities.</p>
<h2>Privacy</h2>
<p>This site sets no cookies, loads nothing from third parties and runs no analytics. Fonts are served from this site.</p>
<p>The site is hosted on GitHub Pages, a service of GitHub, Inc., USA. To deliver the pages and protect the service, GitHub processes the IP address of every visitor and may keep it in its server logs.</p>
<p>The person named above is responsible for this site under data protection law. For any request about your data, write to the email address above.</p>
<h2>Credits</h2>
<p>Map outlines: Natural Earth, public domain. Typefaces: Cormorant Garamond and Sofia Sans, SIL Open Font License.</p>"""
    body = prose_page("Legal notice", "", inner)
    return shell(ctx, title="Legal notice | EuroRenovate", body=body, depth=1, current="",
                 description="Legal notice and privacy information for EuroRenovate.")


def not_found_page(ctx: dict) -> str:
    base = ctx["site"]["base_url"].rstrip("/")
    inner = f'<p>The address may be mistyped, or the entry was corrected and moved. <a href="{base}/">See all changes</a>.</p>'
    # A 404 page is served from any path, so every address in it is absolute.
    return shell(ctx, title="Page not found | EuroRenovate",
                 body=prose_page("This page does not exist", "", inner), depth=0, current="",
                 description="Page not found.", root=base + "/")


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
    ctx["map"] = json.loads((SITE_SRC / "eu-map.json").read_text(encoding="utf-8"))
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
