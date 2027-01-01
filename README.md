# EuroRenovate

Who has delivered, what changed and what comes next as EU member states transpose Directive (EU) 2024/1275
(the Energy Performance of Buildings Directive, EPBD). Each entry is a date, a
link to an official page and a short verbatim quote from it. The table of
renovation plans is read from the Commission's page every day by a program.

Watched daily: EU level, Austria, Belgium (Flanders), Czechia, Denmark, France,
Germany, Ireland, the Netherlands, Slovakia, Spain and Sweden. The other member
states are looked at in rotation, four a week.
Published at eurorenovate.com.

## How it runs

    daily    .github/workflows/watch.yml   fetch the pages in data/sources.yaml,
             (no language model)           store their text, record what changed,
                                           publish the refreshed plan table

    weekly   Claude, as a scheduled task   read the diffs, discard noise, write
             following docs/RUNBOOK.md     entries in a pull request

    per PR   .github/workflows/checks.yml  offline gates, tests, and a fresh fetch of
             (no language model)           every cited page to find the quote on it

    merge    the same scheduled task       merges its own pull request, only when
                                           every check has passed

    publish  .github/workflows/publish.yml build the static site and deploy it

No person reads an entry before it is published. What limits the language model
is deterministic: a quote that is not literally on the cited official page
cannot pass the checks, and a review pull request that does anything other than
add entries fails (tools/scope.py). The checks prove the wording of a quote, not
that its title or date was understood correctly.

## Layout

    data/sources.yaml     pages that are watched
    data/domains.yaml     official domains an entry may cite
    data/milestones.yaml  dates set by the directive, each with a checked quote
    data/entries/<year>/  one YAML file per entry (rules: tools/gates.py)
    data/snapshots/       text of each watched page; reviewed/ is the triage baseline
    data/site.yaml        site settings and the legal notice
    tools/                watcher, diff, gates, scope and quote check, site builder
    tools/plans.py        reads the plan table from the Commission's page
    tools/scout.py        which countries the review looks at this week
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

## Publishing

The "Publish site" workflow builds the release version and deploys it to
GitHub Pages. It runs on every merge to `main` that changes entries, sources,
site settings, styles or the build code, and can be started by hand. The
release build refuses to run while the legal notice in `data/site.yaml` is
incomplete.

Domain: eurorenovate.com, registered at GoDaddy, pointed at GitHub Pages
(four A and four AAAA records for the apex, `www` as CNAME to
`codingatmaxspeed.github.io`). The custom domain is set in the repository's
Pages settings, not by the CNAME file.

## Limits

Only the listed pages are watched, so a change published elsewhere is missed.
Titles and translations are machine-written. This is not legal advice.

Typefaces: Cormorant Garamond and Sofia Sans, SIL Open Font License (see site/fonts/).
Map outlines: Natural Earth, public domain; drawn once by tools/make_map.mjs into site/eu-map.json.
