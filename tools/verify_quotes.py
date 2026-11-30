"""Check that every entry's quote really appears on the page it cites.

    python -m tools.verify_quotes                      # all entries
    python -m tools.verify_quotes --since origin/main  # only entries changed since that ref
    python -m tools.verify_quotes data/entries/2026/x.yaml

Needs network access, so it runs in GitHub Actions rather than in the
writing session. This is the check that stops an invented or paraphrased
quote from being published: the page is fetched fresh and the quote must be
found in its text. An entry whose source cannot be fetched also fails,
because an unverifiable quote is treated the same as a wrong one.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from . import common, gates
from .common import Fetched, FetchError


def changed_entries(ref: str) -> list[Path]:
    out = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=AMR", f"{ref}...HEAD", "--", "data/entries"],
        cwd=common.ROOT, capture_output=True, text=True, check=True,
    ).stdout
    return [common.ROOT / line for line in out.splitlines() if line.endswith(".yaml")]


def verify(
    paths: list[Path],
    fetch: Callable[[str], Fetched] = common.fetch,
    pause: float = 0.0,
) -> list[dict]:
    domains = common.load_yaml(common.DATA / "domains.yaml")
    cache: dict[str, str | FetchError] = {}
    results = []
    for path in paths:
        entry = common.load_yaml(path)
        url = entry["source"]["url"]
        result = {"file": path.name, "url": url}
        # Never fetch a host that is not allowlisted, whatever the entry says.
        if not common.host_allowed(common.host_of(url), gates.allowed_domains(domains, entry["country"])):
            result.update(ok=False, detail="host not allowlisted; not fetched")
            results.append(result)
            continue
        if url not in cache:
            if cache and pause:
                time.sleep(pause)
            try:
                cache[url] = fetch(url).text
            except FetchError as exc:
                cache[url] = exc
        page = cache[url]
        if isinstance(page, FetchError):
            result.update(ok=False, detail=f"could not fetch source: {page}")
        elif len(page) < common.THIN_CHARS:
            result.update(ok=False, detail=f"source returned only {len(page)} characters of text (JS-rendered or blocked?)")
        elif common.quote_in_text(entry["quote"], page):
            result.update(ok=True, detail="quote found")
        else:
            result.update(ok=False, detail="quote NOT found in source text")
        results.append(result)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--since", help="git ref; verify only entries changed since then")
    parser.add_argument("--pause", type=float, default=2.0)
    args = parser.parse_args(argv)

    if args.files:
        paths = [p.resolve() for p in args.files]
    elif args.since:
        paths = changed_entries(args.since)
    else:
        paths = sorted(common.ENTRIES.rglob("*.yaml"))
    if not paths:
        print("No entries to verify.")
        return 0

    results = verify(paths, pause=args.pause)
    lines = ["### Quote verification", "", "| Entry | Result | Detail |", "|---|---|---|"]
    for r in results:
        lines.append(f"| `{r['file']}` | {'ok' if r['ok'] else 'FAIL'} | {r['detail']} |")
    report = "\n".join(lines) + "\n"
    print(report)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(report)
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
