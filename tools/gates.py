"""Offline checks on sources and entries. No network, no language model.

    python -m tools.gates

Exit code 0 means every file passed. Every pull request must pass this
before it can be merged; the entry rules below are the editorial policy of
the site in executable form.

Entry rules
  * file is data/entries/<year>/<id>.yaml and <id> is <date>-<cc>-<slug>
  * date is a real date, not in the future, not before the directive (2024-05-08)
  * country is an EU member state code or EU; type is a known type
  * source.url is https and its host is on the official-domain allowlist
    (data/domains.yaml) for that country or for the EU
  * quote is 3 to 14 words in the source language; if the source is not in
    English a quote_translation of at most 25 words is required
  * title is at most 140 characters; no two entries share an id or a
    (url, quote) pair
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime
from pathlib import Path

from . import common
from .common import COUNTRIES, ENTRY_TYPES

DIRECTIVE_PUBLISHED = date(2024, 5, 8)
ID_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-([a-z]{2})-([a-z0-9]+(?:-[a-z0-9]+)*)$")
SOURCE_ID_RE = re.compile(r"^[a-z]{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")
QUOTE_MIN_WORDS, QUOTE_MAX_WORDS = 3, 14
TRANSLATION_MAX_WORDS = 25
TITLE_MAX_CHARS = 140

ENTRY_REQUIRED = {"id", "date", "country", "type", "title", "source", "quote"}
ENTRY_OPTIONAL = {"quote_translation", "epbd_articles"}
SOURCE_REQUIRED = {"url", "publisher", "language", "retrieved"}


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def allowed_domains(domains: dict, country: str) -> list[str]:
    return list(domains.get(country, [])) + list(domains.get("EU", []))


def check_domains(domains) -> list[str]:
    errors = []
    if not isinstance(domains, dict):
        return ["domains.yaml: must be a mapping of country code to list of domains"]
    for country, hosts in domains.items():
        if country not in COUNTRIES:
            errors.append(f"domains.yaml: unknown country '{country}'")
        if not isinstance(hosts, list) or not all(isinstance(h, str) for h in hosts):
            errors.append(f"domains.yaml: {country} must be a list of domain strings")
            continue
        for host in hosts:
            if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host):
                errors.append(f"domains.yaml: '{host}' is not a bare domain")
    return errors


def check_sources(sources, domains: dict) -> list[str]:
    errors, seen_ids, seen_urls = [], set(), set()
    if not isinstance(sources, list):
        return ["sources.yaml: 'sources' must be a list"]
    for i, source in enumerate(sources):
        label = f"sources.yaml[{i}]"
        if not isinstance(source, dict):
            errors.append(f"{label}: must be a mapping")
            continue
        sid = source.get("id")
        label = f"sources.yaml:{sid}"
        for key in ("id", "country", "url", "publisher"):
            if not source.get(key):
                errors.append(f"{label}: missing '{key}'")
        if not isinstance(sid, str) or not SOURCE_ID_RE.match(sid):
            errors.append(f"{label}: id must look like 'nl-some-name'")
        elif sid in seen_ids:
            errors.append(f"{label}: duplicate id")
        seen_ids.add(sid)
        country = source.get("country")
        if country not in COUNTRIES:
            errors.append(f"{label}: unknown country '{country}'")
        elif isinstance(sid, str) and not sid.startswith(country.lower() + "-"):
            errors.append(f"{label}: id must start with '{country.lower()}-'")
        url = source.get("url", "")
        if not isinstance(url, str) or not url.startswith("https://"):
            errors.append(f"{label}: url must be https")
        elif country in COUNTRIES and not common.host_allowed(common.host_of(url), allowed_domains(domains, country)):
            errors.append(f"{label}: host '{common.host_of(url)}' is not an allowlisted official domain for {country}")
        if url in seen_urls:
            errors.append(f"{label}: duplicate url")
        seen_urls.add(url)
    return errors


def check_entry(path: Path, entry, domains: dict, today: date) -> list[str]:
    name = path.name
    if not isinstance(entry, dict):
        return [f"{name}: must be a mapping"]
    errors = []
    keys = set(entry)
    for key in sorted(ENTRY_REQUIRED - keys):
        errors.append(f"{name}: missing '{key}'")
    for key in sorted(keys - ENTRY_REQUIRED - ENTRY_OPTIONAL):
        errors.append(f"{name}: unknown field '{key}'")
    if errors:
        return errors

    eid = entry["id"]
    match = ID_RE.match(eid) if isinstance(eid, str) else None
    if not match:
        errors.append(f"{name}: id must be <yyyy-mm-dd>-<cc>-<slug>")
    if path.stem != eid:
        errors.append(f"{name}: file name must be '{eid}.yaml'")

    when = _as_date(entry["date"])
    if when is None:
        errors.append(f"{name}: date is not a valid ISO date")
    else:
        if when > today:
            errors.append(f"{name}: date {when} is in the future")
        if when < DIRECTIVE_PUBLISHED:
            errors.append(f"{name}: date {when} is before the directive was published")
        if match and match.group(1) != when.isoformat():
            errors.append(f"{name}: id date does not match date field")
        if path.parent.name != str(when.year):
            errors.append(f"{name}: must be stored in data/entries/{when.year}/")

    country = entry["country"]
    if country not in COUNTRIES:
        errors.append(f"{name}: unknown country '{country}'")
    elif match and match.group(2) != country.lower():
        errors.append(f"{name}: id country does not match country field")

    if entry["type"] not in ENTRY_TYPES:
        errors.append(f"{name}: unknown type '{entry['type']}' (known: {', '.join(sorted(ENTRY_TYPES))})")

    title = entry["title"]
    if not isinstance(title, str) or not title.strip():
        errors.append(f"{name}: title is empty")
    elif len(title) > TITLE_MAX_CHARS:
        errors.append(f"{name}: title has {len(title)} characters, limit is {TITLE_MAX_CHARS}")

    source = entry["source"]
    if not isinstance(source, dict):
        errors.append(f"{name}: source must be a mapping")
        source = {}
    else:
        for key in sorted(SOURCE_REQUIRED - set(source)):
            errors.append(f"{name}: source is missing '{key}'")
        for key in sorted(set(source) - SOURCE_REQUIRED):
            errors.append(f"{name}: unknown field 'source.{key}'")
    url = source.get("url", "")
    if not isinstance(url, str) or not url.startswith("https://"):
        errors.append(f"{name}: source.url must be https")
    elif country in COUNTRIES:
        host = common.host_of(url)
        if not common.host_allowed(host, allowed_domains(domains, country)):
            errors.append(f"{name}: host '{host}' is not an allowlisted official domain for {country}")
    language = source.get("language", "")
    if not isinstance(language, str) or not re.fullmatch(r"[a-z]{2}", language):
        errors.append(f"{name}: source.language must be a two-letter code")
    retrieved = _as_date(source.get("retrieved"))
    if retrieved is None:
        errors.append(f"{name}: source.retrieved is not a valid ISO date")
    elif retrieved > today:
        errors.append(f"{name}: source.retrieved is in the future")
    elif when and retrieved < when:
        errors.append(f"{name}: source.retrieved is before the event date")

    quote = entry["quote"]
    if not isinstance(quote, str) or not quote.strip():
        errors.append(f"{name}: quote is empty")
    else:
        words = common.word_count(quote)
        if not QUOTE_MIN_WORDS <= words <= QUOTE_MAX_WORDS:
            errors.append(f"{name}: quote has {words} words, allowed {QUOTE_MIN_WORDS} to {QUOTE_MAX_WORDS}")

    translation = entry.get("quote_translation")
    if language and language != "en":
        if not isinstance(translation, str) or not translation.strip():
            errors.append(f"{name}: quote_translation is required for a non-English source")
    if isinstance(translation, str) and common.word_count(translation) > TRANSLATION_MAX_WORDS:
        errors.append(f"{name}: quote_translation exceeds {TRANSLATION_MAX_WORDS} words")

    articles = entry.get("epbd_articles")
    if articles is not None:
        if not isinstance(articles, list) or not all(isinstance(a, int) and 1 <= a <= 38 for a in articles):
            errors.append(f"{name}: epbd_articles must be a list of article numbers between 1 and 38")
    return errors


MILESTONE_KEYS = {"id", "date", "title", "who", "quote", "url"}


def check_milestones(items, domains: dict) -> list[str]:
    if not isinstance(items, list):
        return ["milestones.yaml: 'milestones' must be a list"]
    errors, seen = [], set()
    for item in items:
        label = f"milestones.yaml:{item.get('id')}"
        for key in sorted(MILESTONE_KEYS - set(item)):
            errors.append(f"{label}: missing '{key}'")
        for key in sorted(set(item) - MILESTONE_KEYS - {"label"}):
            errors.append(f"{label}: unknown field '{key}'")
        if item.get("id") in seen:
            errors.append(f"{label}: duplicate id")
        seen.add(item.get("id"))
        if _as_date(item.get("date")) is None:
            errors.append(f"{label}: date is not a valid ISO date")
        if not QUOTE_MIN_WORDS <= common.word_count(str(item.get("quote", ""))) <= QUOTE_MAX_WORDS:
            errors.append(f"{label}: quote must have {QUOTE_MIN_WORDS} to {QUOTE_MAX_WORDS} words")
        url = str(item.get("url", ""))
        if not url.startswith("https://") or not common.host_allowed(common.host_of(url), domains.get("EU", [])):
            errors.append(f"{label}: url must be https on an EU domain")
    return errors


def load_entries(entries_dir: Path) -> list[tuple[Path, dict]]:
    return [(p, common.load_yaml(p)) for p in sorted(entries_dir.rglob("*.yaml"))]


def check_all(data: Path, today: date | None = None) -> list[str]:
    today = today or date.today()
    domains = common.load_yaml(data / "domains.yaml")
    errors = check_domains(domains)
    if errors:
        return errors
    errors += check_sources(common.load_yaml(data / "sources.yaml").get("sources"), domains)
    milestones = data / "milestones.yaml"
    if milestones.exists():
        errors += check_milestones(common.load_yaml(milestones).get("milestones"), domains)
    seen_ids, seen_pairs = {}, {}
    for path, entry in load_entries(data / "entries"):
        entry_errors = check_entry(path, entry, domains, today)
        errors += entry_errors
        if entry_errors or not isinstance(entry, dict):
            continue
        if entry["id"] in seen_ids:
            errors.append(f"{path.name}: duplicate id (also {seen_ids[entry['id']]})")
        seen_ids[entry["id"]] = path.name
        pair = (entry["source"]["url"], common.normalize_for_match(entry["quote"]))
        if pair in seen_pairs:
            errors.append(f"{path.name}: same source and quote as {seen_pairs[pair]}")
        seen_pairs[pair] = path.name
    return errors


def main() -> int:
    errors = check_all(common.DATA)
    for error in errors:
        print(f"FAIL  {error}")
    count = len(load_entries(common.ENTRIES))
    if errors:
        print(f"\n{len(errors)} problem(s).")
        return 1
    print(f"OK  sources, domains and {count} entr{'y' if count == 1 else 'ies'} passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
