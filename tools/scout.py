"""Which countries the weekly review looks at beyond the watched pages.

    python -m tools.scout              # this week's countries and their official domains
    python -m tools.scout --week 12

Four member states per ISO week, in rotation, so that each one is looked at
about every seven weeks.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from . import common

PER_WEEK = 4


def countries_for(week: int) -> list[str]:
    codes = sorted((c for c in common.COUNTRIES if c != "EU"), key=common.COUNTRIES.get)
    start = (week * PER_WEEK) % len(codes)
    return [codes[(start + i) % len(codes)] for i in range(PER_WEEK)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--week", type=int, default=date.today().isocalendar().week)
    args = parser.parse_args(argv)
    domains = common.load_yaml(common.DATA / "domains.yaml")
    for code in countries_for(args.week):
        print(f"{code}  {common.COUNTRIES[code]}: {', '.join(domains.get(code, [])) or 'no national domain listed'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
