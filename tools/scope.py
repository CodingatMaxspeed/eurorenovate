"""Limit what an unattended review pull request may change.

    python -m tools.scope --since origin/main

Review pull requests are merged without a human reading them, so this check
allows only what a review needs: new entries, the reviewed baseline, and
lines added to the journal. Everything else needs a normal pull request.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

from . import common

MAX_ENTRIES = 10
NEW_ENTRY = re.compile(r"^data/entries/\d{4}/[a-z0-9-]+\.yaml$")
BASELINE = re.compile(r"^data/snapshots/reviewed/[a-z0-9-]+\.txt$")


def problems(changes: list[tuple[str, str]], journal_removed: int) -> list[str]:
    """changes: (git status letter, path) pairs; journal_removed: deleted lines."""
    out, entries = [], 0
    for status, path in changes:
        if NEW_ENTRY.match(path):
            if status == "A":
                entries += 1
            else:
                out.append(f"{path}: published entries may not be changed or removed")
        elif BASELINE.match(path) and status in ("A", "M"):
            continue
        elif path == "JOURNAL.md" and status == "M":
            if journal_removed:
                out.append("JOURNAL.md: append only, lines were removed or changed")
        else:
            out.append(f"{path}: outside the scope of a review")
    if entries > MAX_ENTRIES:
        out.append(f"{entries} new entries, at most {MAX_ENTRIES} per review")
    return out


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=common.ROOT, capture_output=True, text=True, check=True).stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", required=True, help="git ref the pull request is based on")
    args = parser.parse_args(argv)
    span = f"{args.since}...HEAD"
    changes = [tuple(line.split("\t", 1)) for line in _git("diff", "--no-renames", "--name-status", span).splitlines()]
    numstat = _git("diff", "--numstat", span, "--", "JOURNAL.md").split()
    found = problems(changes, int(numstat[1]) if numstat else 0)
    for item in found:
        print(f"FAIL  {item}")
    if not found:
        print(f"OK  {len(changes)} changed file(s), all within the scope of a review.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
