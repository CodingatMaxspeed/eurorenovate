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

from . import common, gates, plans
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
        "plans": plans.load(data / "snapshots"),
        "failing": failing_since(data / "snapshots" / "index.json"),
        "milestones": sorted(
            (dict(m, date=_date(m["date"])) for m in common.load_yaml(data / "milestones.yaml")["milestones"]),
            key=lambda m: (m["date"], m["id"])) if (data / "milestones.yaml").exists() else [],
    }


def failing_since(index: Path) -> dict[str, date]:
    """Sources the watcher could not read at its last attempt, with the day that began."""
    if not index.exists():
        return {}
    states = json.loads(index.read_text(encoding="utf-8"))
    return {sid: _date(s["first_failed_at"][:10]) for sid, s in states.items() if s.get("first_failed_at")}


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
    nav = [("changes", "Changes", f"{up}changes/"), ("countries", "Countries", f"{up}#countries"),
           ("deadlines", "Deadlines", f"{up}deadlines/"), ("follow", "Follow", f"{up}follow/"),
           ("about", "About", f"{up}about/")]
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
<a href="{up}changes/">All changes</a><a href="{up}#countries">Countries</a>
<a href="{up}deadlines/">Deadlines</a><a href="{up}follow/">Follow</a>
<a href="{up}about/">How this works</a><a href="{up}imprint/">Legal notice</a>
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


def plan_state(ctx: dict, code: str) -> str:
    """final, draft or none: what the Commission's page lists for a member state."""
    plan = ctx["plans"]["states"].get(code)
    if not plan:
        return "none"
    return "final" if plan["final"] else "draft"


PLAN_LABEL = {"final": "final plan listed", "draft": "draft plan listed", "none": "no plan listed"}


def map_svg(ctx: dict, up: str) -> str:
    """Outline map of the member states, shaded by renovation plan; every state links to its page."""
    data, entries = ctx["map"], ctx["entries"]
    shapes = []
    for code in sorted(data["eu"], key=COUNTRIES.get):
        state = plan_state(ctx, code)
        shapes.append(f'<a href="{up}country/{code.lower()}/"><title>{escape(COUNTRIES[code])}, {PLAN_LABEL[state]}</title>'
                      f'<path class="state is-{state}" d="{data["eu"][code]}"/></a>')
    marker = ""
    # Only mark the map when the most recent entry belongs to a member state.
    latest = entries[0] if entries and entries[0]["country"] in data["label"] else None
    if latest:
        x, y = data["label"][latest["country"]]
        marker = (f'<circle class="pulse" cx="{x}" cy="{y}" r="16"/>'
                  f'<circle class="latest-ring" cx="{x}" cy="{y}" r="16"/>'
                  f'<circle class="latest-dot" cx="{x}" cy="{y}" r="5.5"/>')
    label = "Map of the 27 EU member states, shaded by whether the Commission lists a building renovation plan. The same information is in the table below."
    return (f'<svg viewBox="{data["viewBox"]}" role="group" aria-label="{escape(label, quote=True)}">'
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


STATES = sorted((c for c in COUNTRIES if c != "EU"), key=COUNTRIES.get)
HOME_ENTRIES = 6


def plan_cells(ctx: dict, code: str) -> tuple[str, str, str]:
    """Draft, feedback and final plan as the Commission's page shows them."""
    plan = ctx["plans"]["states"].get(code)
    if not plan:
        return "Not listed", "", "Not listed"
    draft = human(plan["draft"]) if plan["draft"] else "Listed, no date"
    if plan["region"]:
        draft += f" ({plan['region']} only)"
    feedback = human(plan["feedback"]) if plan["feedback"] else plan["feedback_note"]
    return draft, feedback, human(plan["final"]) if plan["final"] else "Not listed"


def status_section(ctx: dict) -> str:
    as_of = ctx["plans"]["as_of"]
    if not as_of:
        return ""
    tally = {k: sum(plan_state(ctx, c) == k for c in STATES) for k in ("final", "draft", "none")}
    counts = counts_by_country(ctx["entries"])
    rows = []
    for code in STATES:
        draft, feedback, final = plan_cells(ctx, code)
        n = counts.get(code, 0)
        off = ' class="off"'
        rows.append(
            f'<tr class="is-{plan_state(ctx, code)}"><th scope="row"><a href="country/{code.lower()}/">{escape(COUNTRIES[code])}</a></th>'
            f'<td data-label="Draft plan"{off if draft == "Not listed" else ""}>{escape(draft)}</td>'
            f'<td data-label="Commission feedback"{"" if feedback else off}>{escape(feedback) or "None"}</td>'
            f'<td data-label="Final plan"{off if final == "Not listed" else ""}>{escape(final)}</td>'
            f'<td data-label="Changes logged"{"" if n else off}>{n}</td></tr>')
    missing = [COUNTRIES[c] for c in STATES if plan_state(ctx, c) == "none"]
    names = ", ".join(missing[:-1]) + (" and " if len(missing) > 1 else "") + missing[-1] if missing else ""
    gap = f" No plan is listed for {escape(names)}." if missing else ""
    return f"""<section class="band tint" aria-labelledby="countries">
<div class="inner">
<div class="band-head">
<h2 id="countries">Who has delivered a renovation plan?</h2>
<p>Every member state owed the Commission its final building renovation plan by 31 December 2026. On {human(as_of)} the Commission's page listed <strong>{tally['final']} final plan{'' if tally['final'] == 1 else 's'}</strong> and drafts from <strong>{tally['final'] + tally['draft']} states</strong>.{gap}</p>
</div>
<div class="table-wrap"><table class="plans">
<thead><tr><th scope="col">Country</th><th scope="col">Draft plan</th><th scope="col">Commission feedback</th><th scope="col">Final plan</th><th scope="col">Changes logged</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table></div>
<p class="table-note">Read automatically every day from the <a href="{plans.SOURCE_URL}" rel="external noopener">Commission's list of plans</a>. Dates are those printed on the list. A plan can be submitted before it is listed.</p>
</div>
</section>"""


def milestone_html(m: dict, as_of: date | None) -> str:
    past = as_of is not None and m["date"] < as_of
    when = m.get("label") or human(m["date"])
    return (f'<li class="{"past" if past else ""}"><p class="when"><time datetime="{m["date"].isoformat()}">{escape(str(when))}</time></p>'
            f'<div><h3>{escape(m["title"])}</h3><p>{escape(m["who"])}. <a href="{escape(m["url"], quote=True)}" rel="external noopener">Source: European Commission</a></p></div></li>')


def today_of(ctx: dict) -> date | None:
    """The day of the last source check. The build has no clock of its own."""
    return ctx["plans"]["as_of"]


def index_page(ctx: dict) -> str:
    entries, watched = ctx["entries"], ctx["watched"]
    as_of = today_of(ctx)
    latest = ""
    if entries:
        first = entries[0]
        latest = f"""<div class="latest">
<div class="inner">
<p class="label">Latest change<b>{human(first['date'])}</b></p>
<p class="headline"><a href="changes/#{escape(first['id'], quote=True)}"><span>{escape(COUNTRIES[first['country']])}.</span> {escape(first['title'])}</a></p>
</div>
</div>"""
    ring_legend = '<li class="is-latest">Latest change</li>' if entries and entries[0]["country"] in ctx["map"]["label"] else ""
    final_legend = '<li class="is-final">Final plan listed</li>' if any(plan_state(ctx, c) == "final" for c in STATES) else ""
    if entries:
        log = log_html(entries[:HOME_ENTRIES], "")
        if len(entries) > HOME_ENTRIES:
            log += f'\n<p class="more"><a href="changes/">See all {len(entries)} changes</a></p>'
    else:
        log = '<p class="empty">No changes logged yet. The first entries appear after the first weekly review.</p>'
    watched_states = [c for c in watched if c != "EU"]
    upcoming = [m for m in ctx["milestones"] if as_of is None or m["date"] >= as_of][:4]
    deadlines = ""
    if upcoming:
        deadlines = f"""<section class="band pine" aria-labelledby="next">
<div class="inner">
<div class="band-head">
<h2 id="next">What the directive asks for next</h2>
<p>The dates are set by the directive. National law can be stricter or earlier, so check the country you build in.</p>
</div>
<ol class="dates">
{chr(10).join(milestone_html(m, as_of) for m in upcoming)}
</ol>
<p class="more"><a href="deadlines/">All dates to 2035, and a calendar to subscribe to</a></p>
</div>
</section>"""
    checked = f'<p class="checked">Sources last checked on {human(as_of)}.</p>' if as_of else ""
    body = f"""<section class="hero pine">
<div class="inner">
<div>
<h1>Europe is rewriting its building law. Follow it at the source.</h1>
<p class="lede">The 27 member states are putting the Energy Performance of Buildings Directive into national law. See who has delivered, what changed and what comes next, each with its official source.</p>
<p class="actions"><a class="button" href="#countries">Find your country</a><a class="plain" href="follow/">Get new changes</a></p>
{checked}
</div>
<figure class="map">
{map_svg(ctx, "")}
<ul class="legend">{final_legend}<li class="is-draft">Draft plan listed</li><li>No plan listed</li>{ring_legend}</ul>
</figure>
</div>
{latest}
</section>
{status_section(ctx)}
<section class="band paper" aria-labelledby="changes">
<div class="inner">
<div class="band-head">
<h2 id="changes">What changed</h2>
<p>Each entry is a date, an official page and a few of its own words. Newest first. The date is the date of the event, not the day it was noticed.</p>
</div>
{log}
</div>
</section>
{deadlines}
<section class="band paper" aria-labelledby="method">
<div class="inner">
<div class="band-head">
<h2 id="method">Nothing appears without its source</h2>
<p>An AI system picks and writes the entries. Automatic checks decide whether a quote is genuine. {len(watched_states)} member states and the EU level are watched daily; the others are looked at in turn.</p>
</div>
<ol class="steps">
<li><h3>Watched daily</h3><p>{len(ctx['sources'])} official pages are requested every day and compared with the last version read.</p></li>
<li><h3>Reviewed weekly</h3><p>An AI system reads what changed and writes the entries. No person checks them before they appear.</p></li>
<li><h3>Checked at the source</h3><p>Every quote must be found, word for word, on the official page it cites. A paraphrase fails.</p></li>
</ol>
<p class="more"><a href="about/">How this works in detail</a></p>
</div>
</section>"""
    return shell(ctx, title="EuroRenovate: EPBD transposition in all 27 EU member states", body=body, depth=0, current="",
                 description="Who has submitted a building renovation plan, what changed in national building law and which EPBD deadlines come next. Every entry quotes its official source.")


def changes_page(ctx: dict) -> str:
    entries = ctx["entries"]
    counts = counts_by_country(entries)
    links = "".join(f'<li><a href="../country/{c.lower()}/">{escape(COUNTRIES[c])} <span>{counts[c]}</span></a></li>'
                    for c in ["EU"] + STATES if c in counts)
    body = f"""{pagehead("All changes", f"{plural(len(entries)).capitalize()} since the directive was published in May 2024, newest first.")}
<section class="band paper">
<div class="inner">
<ul class="jump" aria-label="Changes by country">{links}</ul>
{log_html(entries, "../")}
</div>
</section>"""
    return shell(ctx, title="All changes | EuroRenovate", body=body, depth=1, current="changes",
                 description="Every logged step in transposing the Energy Performance of Buildings Directive, with date, quote and official source.")


def deadlines_page(ctx: dict) -> str:
    as_of = today_of(ctx)
    items = "\n".join(milestone_html(m, as_of) for m in ctx["milestones"])
    body = f"""{pagehead("Deadlines to 2035", "Dates the directive sets for member states and buildings, as the Commission states them.")}
<section class="band paper">
<div class="inner">
<p class="actions on-paper"><a class="button dark" href="{webcal(ctx)}">Subscribe in your calendar</a><a class="plain" href="../deadlines.ics" download>Download as a file</a></p>
<ol class="dates">
{items}
</ol>
<div class="prose"><h2>Read this before you rely on a date</h2>
<p>These are the directive's own dates. What applies to a building is national law, which can come earlier, go further or use permitted exemptions. Each entry links to the Commission page that states it. This is not legal advice.</p></div>
</div>
</section>"""
    return shell(ctx, title="EPBD deadlines to 2035 | EuroRenovate", body=body, depth=1, current="deadlines",
                 description="Every date the Energy Performance of Buildings Directive sets until 2035, with its source and a calendar to subscribe to.")


def webcal(ctx: dict) -> str:
    return "webcal://" + ctx["site"]["base_url"].split("://", 1)[1].rstrip("/") + "/deadlines.ics"


def follow_page(ctx: dict) -> str:
    base = ctx["site"]["base_url"].rstrip("/")
    per = "".join(f'<li><a href="../country/{c.lower()}/#follow">{escape(COUNTRIES[c])}</a></li>' for c in ["EU"] + STATES)
    body = f"""{pagehead("Follow the changes", "Free, without an account and without leaving an email address.")}
<section class="band paper">
<div class="inner">
<div class="prose">
<h2>New changes in a feed reader</h2>
<p>A feed reader collects updates from websites you choose. Outlook, Feedly and Inoreader can do it. Copy this address and add it there as a new feed:</p>
<p><code class="address">{base}/feed.xml</code></p>
<p>Opened in a browser, the address only shows code. That is normal: it is written for feed readers.</p>
<h2>Only one country</h2>
<p>Each country has its own feed. Its address is at the bottom of the country page.</p>
<ul class="columns">{per}</ul>
<h2>Deadlines in your calendar</h2>
<p><a href="{webcal(ctx)}">Subscribe to the directive's dates</a> and your calendar keeps them up to date, or <a href="../deadlines.ics" download>download them once as a file</a>.</p>
<h2>Use the data</h2>
<p>Everything on this site is also available as <a href="../entries.json">changes in JSON</a> and <a href="../plans.json">renovation plan status in JSON</a>. The quotes remain the work of the cited authorities.</p>
</div>
</div>
</section>"""
    return shell(ctx, title="Follow | EuroRenovate", body=body, depth=1, current="follow",
                 description="Get new EPBD transposition changes in a feed reader, deadlines in your calendar, or the data as JSON.")


def unreachable(ctx: dict, sid: str) -> str:
    since = ctx["failing"].get(sid)
    return f", not reachable since {human(since)}" if since else ""


def country_page(ctx: dict, code: str) -> str:
    name = COUNTRIES[code]
    base = ctx["site"]["base_url"].rstrip("/")
    entries = [e for e in ctx["entries"] if e["country"] == code]
    sources = [s for s in ctx["sources"] if s["country"] == code]
    if sources:
        sub = f"{plural(len(entries)).capitalize()} logged. {len(sources)} official page{'' if len(sources) == 1 else 's'} checked daily."
    else:
        sub = f"{plural(len(entries)).capitalize()} logged. No page is checked daily for this country; it is looked at about every seven weeks."
    status = ""
    if code != "EU" and ctx["plans"]["as_of"]:
        draft, feedback, final = plan_cells(ctx, code)
        status = f"""<section class="band tint">
<div class="inner">
<h2 class="small-head">National building renovation plan</h2>
<dl class="facts"><div><dt>Draft plan</dt><dd>{escape(draft)}</dd></div><div><dt>Commission feedback</dt><dd>{escape(feedback) or "None listed"}</dd></div><div><dt>Final plan, due 31 December 2026</dt><dd>{escape(final)}</dd></div></dl>
<p class="table-note">As listed on the <a href="{plans.SOURCE_URL}" rel="external noopener">Commission's page</a> on {human(ctx['plans']['as_of'])}. A plan can be submitted before it is listed.</p>
</div>
</section>"""
    if entries:
        log = log_html(entries, "../../")
    else:
        log = (f'<p class="empty">No change logged for {escape(name)} yet. That does not mean nothing has changed. '
               f'If you know of an official page that shows a step, please <a href="../../about/#corrections">send it</a>.</p>')
    watched = ""
    if sources:
        items = "\n".join(
            f'<li><a href="{escape(s["url"], quote=True)}" rel="external noopener">{escape(s["publisher"])}</a>'
            f' ({escape(urlparse(s["url"]).hostname or "")}){unreachable(ctx, s["id"])}</li>' for s in sources)
        watched = f"""<h2>Pages checked daily</h2>
<p>A change on one of these pages is reviewed within a week. Changes published elsewhere can be missed.</p>
<ul>{items}</ul>
"""
    eu_note = "" if code == "EU" else (
        '<p>Steps the Commission takes against several states at once are logged under '
        '<a href="../eu/">European Union</a>.</p>')
    body = f"""{pagehead(name, sub)}
{status}
<section class="band paper">
<div class="inner">
<h2 class="small-head">What changed</h2>
{log}
</div>
</section>
<section class="band tint">
<div class="inner">
<div class="prose">
{watched}<h2 id="follow">Follow {escape(name)}</h2>
<p>Add this address to a feed reader to get new changes for {escape(name)} only:</p>
<p><code class="address">{base}/country/{code.lower()}/feed.xml</code></p>
{eu_note}</div>
</div>
</section>"""
    return shell(ctx, title=f"{name}: EPBD transposition and renovation plan | EuroRenovate", body=body, depth=2, current="countries",
                 description=f"How {name} transposes the Energy Performance of Buildings Directive: renovation plan status and sourced changes.")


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
<p>A fixed list of official pages is requested twice a day and compared with the last version read. At present the list covers the EU level and {escape(names)}. Each country page names the pages checked for it. The remaining member states are looked at in rotation, four a week. Some authorities block automated requests; their pages cannot be watched.</p>
<h2>Where the renovation plan table comes from</h2>
<p>A program reads the Commission's list of plans every day and copies the dates. No AI system is involved. If the Commission lists a plan late, the table is late too.</p>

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
<li>It is not complete. A change published on a page that is not watched can be missed.</li>
<li>Translations are unofficial machine translations, given only to help you decide whether to open the source.</li>
</ul>

<h2 id="corrections">Corrections</h2>
<p>If an entry is wrong, misdated or points to the wrong page, please say so. {contact}</p>

<h2>Feeds</h2>
<p>See <a href="../follow/">how to follow the changes</a> in a feed reader, in your calendar or as data.</p>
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


def atom_feed(ctx: dict, code: str | None = None) -> str:
    """The feed of all changes, or of one country. Entry ids never change, also when pages move."""
    base = ctx["site"]["base_url"].rstrip("/")
    entries = [e for e in ctx["entries"] if code in (None, e["country"])]
    here = f"{base}/country/{code.lower()}/" if code else f"{base}/"
    name = f"EuroRenovate: {COUNTRIES[code]}" if code else "EuroRenovate: changes in EU building renovation law"
    items = []
    for e in entries:
        s = e["source"]
        text = f'"{e["quote"]}"' + (f' (unofficial machine translation: {e["quote_translation"]})' if e.get("quote_translation") else "")
        items.append(f"""<entry>
<id>{base}/#{escape(e['id'])}</id>
<title>{escape(COUNTRIES[e['country']])}: {escape(e['title'])}</title>
<updated>{e['date'].isoformat()}T00:00:00Z</updated>
<link rel="alternate" href="{base}/changes/#{escape(e['id'], quote=True)}"/>
<link rel="via" href="{escape(s['url'], quote=True)}"/>
<category term="{escape(e['country'], quote=True)}"/>
<category term="{escape(e['type'], quote=True)}"/>
<summary>{escape(text)} Source: {escape(s['publisher'])}.</summary>
</entry>""")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<id>{here}</id>
<title>{escape(name)}</title>
<subtitle>Dated, sourced changes in the transposition of Directive (EU) 2024/1275.</subtitle>
<updated>{latest_stamp(entries)}</updated>
<link rel="self" href="{here}feed.xml"/>
<link rel="alternate" href="{here}"/>
<author><name>EuroRenovate</name></author>
{chr(10).join(items)}
</feed>
"""


def plans_json(ctx: dict) -> str:
    def iso(value):
        return value.isoformat() if value else None
    states = {}
    for code in STATES:
        plan = ctx["plans"]["states"].get(code) or {}
        states[code] = {"country": COUNTRIES[code], "draft": iso(plan.get("draft")), "feedback": iso(plan.get("feedback")),
                        "final": iso(plan.get("final")), "region": plan.get("region") or None}
    return json.dumps({
        "about": "National building renovation plans as listed by the European Commission. null means not listed, not necessarily not submitted.",
        "source": plans.SOURCE_URL, "as_of": iso(ctx["plans"]["as_of"]), "states": states,
    }, indent=2, ensure_ascii=False) + "\n"


def _ics_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ics_fold(line: str) -> str:
    """RFC 5545: no line longer than 75 octets; continuations start with a space."""
    out, current = [], ""
    for char in line:
        if len((current + char).encode("utf-8")) > 74:
            out.append(current)
            current = " "
        current += char
    return "\r\n".join(out + [current])


def calendar(ctx: dict) -> str:
    stamp = (today_of(ctx) or date(2024, 5, 8)).strftime("%Y%m%dT000000Z")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//EuroRenovate//Deadlines//EN", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:EPBD deadlines"]
    for m in ctx["milestones"]:
        end = date.fromordinal(m["date"].toordinal() + 1)
        period = f" The source names only {m['label']}." if m.get("label") else ""
        lines += ["BEGIN:VEVENT", f"UID:{m['id']}@eurorenovate.com", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{m['date']:%Y%m%d}", f"DTEND;VALUE=DATE:{end:%Y%m%d}",
                  "SUMMARY:" + _ics_text("EPBD: " + m["title"]),
                  "DESCRIPTION:" + _ics_text(f"Date set by Directive (EU) 2024/1275. National law can differ.{period} Source: {m['url']}"),
                  f"URL:{m['url']}", "TRANSP:TRANSPARENT", "END:VEVENT"]
    return "\r\n".join(_ics_fold(line) for line in lines + ["END:VCALENDAR"]) + "\r\n"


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
        path.write_text(text, encoding="utf-8", newline="")
        written.append(path)

    write("index.html", index_page(ctx))
    write("about/index.html", about_page(ctx))
    write("imprint/index.html", imprint_page(ctx))
    write("404.html", not_found_page(ctx))
    write("changes/index.html", changes_page(ctx))
    write("deadlines/index.html", deadlines_page(ctx))
    write("follow/index.html", follow_page(ctx))
    pages = ["", "changes/", "deadlines/", "follow/", "about/", "imprint/"]
    for code in ["EU"] + STATES:
        write(f"country/{code.lower()}/index.html", country_page(ctx, code))
        write(f"country/{code.lower()}/feed.xml", atom_feed(ctx, code))
        pages.append(f"country/{code.lower()}/")
    write("plans.json", plans_json(ctx))
    write("deadlines.ics", calendar(ctx))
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
