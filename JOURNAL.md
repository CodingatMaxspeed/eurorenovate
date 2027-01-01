# Journal

Append-only. Every human intervention and every change to the rules, with the reason.

## 2026-11-30

- Project set up by Claude at the owner's request. Scope reduced from the
  September 2026 plan (full registry of regulations and funding programmes,
  run by cheap models on a laptop) to a change log of EPBD transposition, with
  Claude as the weekly reviewer and GitHub Actions for everything deterministic.
  Reason: the owner has no time to build or operate it; funding programmes
  change too often and carry more liability.
- Pilot scope: EU level, DE, NL, FR. Six of eight sources are unverified
  candidates; the first watcher runs decide which stay.
- Four seed entries proposed in the first pull request. Their quotes were read
  through a fetch tool that summarises pages, so the pull-request quote check
  is their first real verification.
- Publishing stays manual until the owner decides otherwise.
- First watcher run (GitHub Actions): 5 of 8 sources returned text. EUR-Lex
  answered with a bot challenge and is removed. The ministry timeline page of
  the Netherlands returned 404; replaced by its parent page. iplo.nl returned
  a page with no extractable text; cause unknown, so the reader now tolerates
  a missing closing head tag and compressed responses and records the raw
  size for diagnosis. The BBSR portal moved to gmodg.bund.de.
- First quote check: EU and FR entries verified. NL failed with the iplo.nl
  problem above; DE failed because recht.bund.de dropped the TLS connection.
- Second watcher run: all 7 remaining sources return text; iplo.nl works with
  the hardened reader. Second quote check: EU, FR and NL verified. The DE
  entry is withdrawn from the first pull request because recht.bund.de keeps
  dropping the connection from GitHub's runners, also on retry. It needs
  another official page that states the publication in the Federal Law Gazette.
- Pull request #1 (three seed entries) merged by Claude on the owner's
  explicit instruction in chat. The rule that the review run never merges on
  its own stays in force.

## 2026-12-01

- Owner approved the design (third draft) and the legal notice data. Legal
  notice extended for § 18 (2) MStV, privacy text names GitHub Pages as host.
- The scheduled watcher run of 1 December did not happen although the
  workflow is active. A second daily slot is added and a run started by hand.
- Publishing now runs automatically on merges that change what the site
  shows. The human merge stays the approval point.

## 2027-01-01

- First review since the launch, done by Claude in a chat with the owner. The
  weekly review task had been proposed on 4 December but never set up, so four
  sources had been waiting for up to a month.
- The French consultations page lists only its newest items. The snapshots of
  the whole month were searched as well, so that items that had already
  scrolled off were not missed. Nothing on EPBD transposition was found.
- Pull request #2 merged by Claude on the owner's explicit instruction in chat.
- The owner decided that the site runs without his input. The weekly review
  now merges its own pull request when every check has passed. In return:
  doubt means no entry, a new scope check limits such pull requests to adding
  entries, and the site says that no person reads entries before publication.

## 2027-01-01, evening

- The owner asked for more countries and for a site that is useful to readers.
  Added: eight watched countries (AT, BE, CZ, DK, ES, IE, SE, SK), official
  domains for all 27, a daily table of renovation plans read from the
  Commission's page by a program, the dates of the directive with a calendar,
  a page and a feed for every member state, and a rotation in which the review
  looks at four unwatched countries a week.
- 19 entries written from official pages fetched by the watcher on a test
  branch, so that every quote was copied from the text the checks will see.
- Not citable because the checks cannot fetch them: ym.fi, valtioneuvosto.fi
  (HTTP 403), eduskunta.fi and diariodarepublica.pt (need JavaScript), gov.pl
  (no connection), seai.ie and gov.ie (HTTP 403), energie.wallonie.be (timeout).
  Finland's parliament passed its act on the energy performance of buildings on
  12 November 2026 according to eduskunta.fi; the entry is missing for that reason.
- "Feed" in the navigation opened raw XML, which the owner took for a crash.
  It is replaced by a page that explains how to follow the changes.

Later the same evening: the German consolidated act (gesetze-im-internet.de) timed out in nine of the last twelve runs. The watcher now tries unreachable sources once more at the end of a run, and a country page says since when a source has not been reachable. If the site stays unreachable for two weeks, look for another official address of the act. The Irish page answers 404 until the first statutory instrument of 2027 exists.
