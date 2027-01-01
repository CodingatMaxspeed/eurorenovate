"""Daily watcher: fetch every source, store its text, record whether it changed.

Run by .github/workflows/watch.yml. Fully deterministic, no language model.

    python -m tools.watch            # all sources
    python -m tools.watch --only nl-iplo-timeline

Files written under data/snapshots/:
    <id>.txt            latest extracted text of the source
    reviewed/<id>.txt   the text as of the last triage (baseline for diffs)
    index.json          per-source state; only changes when something happens
    last_run.json       timestamp and totals of the latest run (proof of life)

The first successful fetch of a source becomes its baseline, so a new source
never shows up as a pending change.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import common
from .common import Fetched, FetchError


def _read_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def _write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def drop_ignored(text: str, pattern: str | None) -> str:
    """Remove lines that change on every visit, such as a printed date of access."""
    if not pattern:
        return text
    return "".join(line for line in text.splitlines(keepends=True) if not re.search(pattern, line))


def in_any_order(text: str) -> str:
    """Sorted lines, for pages that list the same items in a different order on every visit."""
    return "\n".join(sorted({line.strip() for line in text.splitlines() if line.strip()})) + "\n"


def run(
    sources: list[dict],
    snapshots: Path,
    fetch: Callable[[str], Fetched] = common.fetch,
    now: datetime | None = None,
    pause: float = 0.0,
    prune: bool = False,
) -> dict:
    """Check all sources. Returns the run summary that is also written to last_run.json."""
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    reviewed = snapshots / "reviewed"
    reviewed.mkdir(parents=True, exist_ok=True)
    index = _read_json(snapshots / "index.json", {})
    results = []

    # A source that cannot be reached is tried once more after all the others.
    # An answer such as 404 is final and is not repeated.
    queue, again = list(sources), set()
    for source in queue:
        sid = source["id"]
        state = dict(index.get(sid, {}))
        result = {"id": sid, "country": source["country"]}
        try:
            fetched = fetch(source["url"])
        except FetchError as exc:
            if sid not in again and not str(exc).startswith("HTTP "):
                again.add(sid)
                queue.append(source)
                continue
            state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
            state["last_error"] = str(exc)
            state.setdefault("first_failed_at", stamp)
            result.update(outcome="error", detail=str(exc), failures=state["consecutive_failures"])
        else:
            text = drop_ignored(fetched.text, source.get("ignore"))
            if source.get("any_order"):
                text = in_any_order(text)
            digest = common.sha256_text(text)
            thin = len(text) < common.THIN_CHARS
            snapshot_file = snapshots / f"{sid}.txt"
            reviewed_file = reviewed / f"{sid}.txt"
            if state.get("sha256") is None:
                outcome = "baseline"
            elif state["sha256"] != digest:
                outcome = "changed"
            else:
                outcome = "unchanged"
            if outcome != "unchanged":
                snapshot_file.write_text(text, encoding="utf-8")
                state["changed_at"] = stamp
            if not reviewed_file.exists():
                reviewed_file.write_text(text, encoding="utf-8")
            for key in ("consecutive_failures", "last_error", "first_failed_at"):
                state.pop(key, None)
            state.update(sha256=digest, chars=len(text), thin=thin, http_status=fetched.status,
                         raw_bytes=fetched.raw_bytes, content_type=fetched.content_type)
            result.update(outcome=outcome, chars=len(text), thin=thin)
        index[sid] = state
        results.append(result)
        if pause and source is not queue[-1]:
            time.sleep(pause)

    known = {s["id"] for s in sources}
    if prune:
        # A source removed from sources.yaml takes its state and snapshots with it.
        for sid in sorted(set(index) - known):
            del index[sid]
        for folder in (snapshots, reviewed):
            for stale in folder.glob("*.txt"):
                if stale.stem not in known:
                    stale.unlink()
    pending = sorted(
        sid for sid in known
        if (snapshots / f"{sid}.txt").exists()
        and (reviewed / f"{sid}.txt").exists()
        and (snapshots / f"{sid}.txt").read_bytes() != (reviewed / f"{sid}.txt").read_bytes()
    )
    summary = {
        "ran_at": stamp,
        "sources": len(sources),
        "ok": sum(r["outcome"] != "error" for r in results),
        "changed": sorted(r["id"] for r in results if r["outcome"] == "changed"),
        "errors": sorted(r["id"] for r in results if r["outcome"] == "error"),
        "thin": sorted(r["id"] for r in results if r.get("thin")),
        "pending_review": pending,
    }
    _write_json(snapshots / "index.json", index)
    _write_json(snapshots / "last_run.json", summary)
    summary["results"] = results
    return summary


def markdown_report(summary: dict) -> str:
    lines = [
        f"### Watcher run {summary['ran_at']}",
        "",
        f"{summary['ok']} of {summary['sources']} sources fetched. "
        f"{len(summary['changed'])} changed, {len(summary['errors'])} failed, "
        f"{len(summary['pending_review'])} awaiting triage.",
        "",
        "| Source | Outcome | Detail |",
        "|---|---|---|",
    ]
    for r in summary["results"]:
        if r["outcome"] == "error":
            detail = f"{r['detail']} ({r['failures']} in a row)"
        else:
            detail = f"{r['chars']} chars" + (" - THIN, probably JS-rendered or blocked" if r["thin"] else "")
        lines.append(f"| `{r['id']}` | {r['outcome']} | {detail} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", action="append", help="check only this source id (repeatable)")
    parser.add_argument("--pause", type=float, default=2.0, help="seconds between requests")
    args = parser.parse_args(argv)

    sources = common.load_yaml(common.DATA / "sources.yaml")["sources"]
    if args.only:
        unknown = set(args.only) - {s["id"] for s in sources}
        if unknown:
            print(f"unknown source id(s): {', '.join(sorted(unknown))}", file=sys.stderr)
            return 2
        sources = [s for s in sources if s["id"] in args.only]

    summary = run(sources, common.SNAPSHOTS, pause=args.pause, prune=not args.only)
    report = markdown_report(summary)
    print(report)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(report)
    # A run in which nothing could be fetched is a failure: the workflow goes
    # red and GitHub notifies the repository owner.
    return 1 if summary["sources"] and summary["ok"] == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
