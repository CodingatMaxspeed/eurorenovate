"""Show what changed in the watched sources since the last triage.

    python -m tools.pending                     # unified diffs of all pending sources
    python -m tools.pending --json              # machine-readable
    python -m tools.pending --mark-reviewed ID  # accept the current text as the new baseline
    python -m tools.pending --mark-reviewed --all

Marking a source as reviewed is part of the triage pull request, so the
decision "this change produced these entries / was noise" is recorded in git.
"""
from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

from . import common


def pending(snapshots: Path) -> list[dict]:
    reviewed = snapshots / "reviewed"
    out = []
    for current in sorted(snapshots.glob("*.txt")):
        baseline = reviewed / current.name
        new = current.read_text(encoding="utf-8")
        old = baseline.read_text(encoding="utf-8") if baseline.exists() else ""
        if new == old:
            continue
        diff = list(difflib.unified_diff(
            old.splitlines(), new.splitlines(),
            fromfile=f"reviewed/{current.name}", tofile=current.name, lineterm="", n=2,
        ))
        out.append({
            "id": current.stem,
            "added": [l[1:] for l in diff if l.startswith("+") and not l.startswith("+++")],
            "removed": [l[1:] for l in diff if l.startswith("-") and not l.startswith("---")],
            "diff": "\n".join(diff),
        })
    return out


def mark_reviewed(snapshots: Path, ids: list[str]) -> list[str]:
    reviewed = snapshots / "reviewed"
    reviewed.mkdir(parents=True, exist_ok=True)
    done = []
    for sid in ids:
        current = snapshots / f"{sid}.txt"
        if not current.exists():
            raise SystemExit(f"no snapshot for source '{sid}'")
        (reviewed / current.name).write_text(current.read_text(encoding="utf-8"), encoding="utf-8")
        done.append(sid)
    return done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--max-lines", type=int, default=200, help="diff lines printed per source")
    parser.add_argument("--mark-reviewed", nargs="*", metavar="ID")
    parser.add_argument("--all", action="store_true", help="with --mark-reviewed: every pending source")
    args = parser.parse_args(argv)

    items = pending(common.SNAPSHOTS)
    if args.mark_reviewed is not None:
        ids = [i["id"] for i in items] if args.all else args.mark_reviewed
        if not ids:
            print("nothing to mark; pass source ids or --all")
            return 0
        for sid in mark_reviewed(common.SNAPSHOTS, ids):
            print(f"reviewed: {sid}")
        return 0
    if args.json:
        print(json.dumps(items, indent=2, ensure_ascii=False))
        return 0
    if not items:
        print("No pending changes.")
        return 0
    for item in items:
        lines = item["diff"].splitlines()
        print(f"\n===== {item['id']}  (+{len(item['added'])} / -{len(item['removed'])} lines) =====")
        print("\n".join(lines[: args.max_lines]))
        if len(lines) > args.max_lines:
            print(f"... {len(lines) - args.max_lines} more diff lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
