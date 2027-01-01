"""Status of the national building renovation plans, read from the Commission's list.

Deterministic: the daily snapshot of the page is parsed, no language model is
involved. A country that is not on the list gets empty fields, which means
"not listed by the Commission", not "not submitted".
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .common import COUNTRIES, load_yaml  # noqa: F401  (COUNTRIES is part of the contract)

SOURCE_ID = "eu-nbrp"
SOURCE_URL = ("https://energy.ec.europa.eu/topics/energy-efficiency/energy-performance-buildings/"
              "national-building-renovation-plans_en")
_START = re.compile(r"plans for each country are listed below", re.I)
_END = re.compile(r"^What do the plans contain\?$", re.I)
_DATE = re.compile(r"\((\d{1,2}) ([A-Z][a-z]+) (\d{4})\)")
_MONTHS = {m: i + 1 for i, m in enumerate(
    "January February March April May June July August September October November December".split())}


def _last_date(line: str) -> date | None:
    found = _DATE.findall(line)
    if not found or found[-1][1] not in _MONTHS:
        return None
    day, month, year = found[-1]
    return date(int(year), _MONTHS[month], int(day))


def parse(text: str) -> dict[str, dict]:
    """Country code -> {draft, feedback, final: date | None; region, feedback_note: str}."""
    names = {name: code for code, name in COUNTRIES.items() if code != "EU"}
    out: dict[str, dict] = {}
    current, active = None, False
    for line in text.splitlines():
        if _START.search(line):
            active = True
            continue
        if not active:
            continue
        if _END.match(line):
            break
        heading = re.fullmatch(r"([A-Z][a-z]+)(?: \((.+)\))?", line)
        if heading and heading.group(1) in names:
            current = out.setdefault(names[heading.group(1)], {
                "draft": None, "feedback": None, "final": None, "region": "", "feedback_note": ""})
            current["region"] = heading.group(2) or ""
            continue
        if current is None:
            continue
        when, low = _last_date(line), line.lower()
        if low.startswith("final national building renovation plan"):
            current["final"] = when
        elif low.startswith("draft national building renovation plan"):
            current["draft"] = when
        elif low.startswith("commission feedback"):
            current["feedback"] = when
        elif "ongoing" in low:
            current["feedback_note"] = "Under assessment"
    return out


def load(snapshots: Path) -> dict:
    """Parsed list plus the day it was last read. Empty if there is no snapshot."""
    page = snapshots / f"{SOURCE_ID}.txt"
    if not page.exists():
        return {"states": {}, "as_of": None}
    last = json.loads((snapshots / "last_run.json").read_text(encoding="utf-8"))
    as_of = date.fromisoformat(last["ran_at"][:10])
    if SOURCE_ID in last.get("errors", []):
        index = json.loads((snapshots / "index.json").read_text(encoding="utf-8"))
        as_of = date.fromisoformat(index[SOURCE_ID]["changed_at"][:10])
    return {"states": parse(page.read_text(encoding="utf-8")), "as_of": as_of}
