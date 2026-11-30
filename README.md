# EuroRenovate

A dated, sourced log of how EU member states transpose Directive (EU) 2024/1275
(the Energy Performance of Buildings Directive, EPBD). Each entry is a date, a
link to an official page and a short verbatim quote from it. Nothing else.

Status: pilot. Watched so far: EU level, Germany, the Netherlands, France.
The site is not published yet.

## How it runs

    daily    .github/workflows/watch.yml   fetch the pages in data/sources.yaml,
             (no language model)           store their text, record what changed

    weekly   Claude, as a scheduled task   read the diffs, discard noise, propose
             following docs/RUNBOOK.md     entries in a pull request

    per PR   .github/workflows/checks.yml  offline gates, tests, and a fresh fetch of
             (no language model)           every cited page to find the quote on it

    merge    a person                      reads the pull request and merges it

    publish  .github/workflows/publish.yml build the static site and deploy it

The parts that decide what is true are deterministic. The language model only
proposes; it cannot merge, and a quote that is not literally on the cited
official page cannot pass the checks.

## Layout

    data/sources.yaml     pages that are watched
    data/domains.yaml     official domains an entry may cite
    data/entries/<year>/  one YAML file per entry (rules: tools/gates.py)
    data/snapshots/       text of each watched page; reviewed/ is the triage baseline
    data/site.yaml        site settings and the legal notice
    tools/                watcher, diff, gates, quote check, site builder
    site/                 stylesheet, fonts and the outline map
    docs/RUNBOOK.md       what the weekly review does, step by step
    JOURNAL.md            every human intervention and why

## Commands

    pip install -r requirements.txt
    python -m tools.gates            # offline checks on sources and entries
    python -m unittest               # tests, no network needed
    python -m tools.watch            # fetch all sources (needs open network)
    python -m tools.pending          # what changed since the last triage
    python -m tools.verify_quotes    # find each quote on its source (needs network)
    python -m tools.build_site       # preview build into _site/

## Before going live

1. Fill in `imprint` in `data/site.yaml`. The release build refuses to run without it.
2. Make the repository public (GitHub Pages on the free plan needs that) and set
   `repository` in `data/site.yaml`.
3. Repository settings, Pages: set the source to "GitHub Actions".
4. Run the "Publish site" workflow once and check the result on the github.io address.
5. Point the domain at GitHub Pages (DNS records at the registrar), then set the
   custom domain in the Pages settings and enable "Enforce HTTPS".

## Limits

Only the listed pages are watched, so a change published elsewhere is missed.
Titles and translations are machine-written. This is not legal advice.

Typefaces: Cormorant Garamond and Sofia Sans, SIL Open Font License (see site/fonts/).
Map outlines: Natural Earth, public domain; drawn once by tools/make_map.mjs into site/eu-map.json.
