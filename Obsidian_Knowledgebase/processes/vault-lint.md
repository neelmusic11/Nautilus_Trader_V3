---
title: Vault lint pass
category: process
date: 2026-05-17
purpose: Structured health check for the wiki — run after synthesis or on demand
---

# Vault lint process

**Pre-read**: `wiki/context.md`, `wiki/moc/risk-register.md`, `wiki/_log.md` (last 20 lines).
**Output**: `wiki/audits/lint-[YYYY-MM-DD].md`

## Check 1 — Broken relative source-file paths
For every wiki page with `source-file:` frontmatter:
- Resolve the relative path from the page's location
- Verify the file exists
- List every broken path: `wiki page | broken path | likely correct path`
- **Fix all broken paths before proceeding**

## Check 2 — Float-on-finance violations
Scan all `wiki/code/` pages for `float` or `double` in financial contexts (Price, Quantity, Balance, PnL, commission, slippage, fill price).
For each: `wiki page | variable name | why it's a float | severity: critical`
If no bug page exists → create `wiki/bugs/float-[module]-[date].md` with `severity: critical`.

## Check 3 — Untracked critical issues
Find all `wiki/bugs/` and `wiki/errors/` pages with `severity: critical` or `high` AND `status: open` or `in-progress`.
For each: date first logged | days open | linked planning page (yes/no) | last _log.md mention.
Flag: `critical + open + no planning page + 7+ days old` → `[untracked critical: escalate]`

## Check 4 — Orphaned wiki pages
Find all wiki pages with zero inbound `[[wikilinks]]` from other wiki pages.
For each orphan: suggest 3 pages that should link to it → add those links.

## Check 5 — Stale status fields
Find pages where:
- `status: in-progress` but no `_log.md` mention in 14+ days
- `status: resolved` but no test or audit page linked (unverified resolution)
- Architecture page is older than its corresponding code module page (drift)

For each: `page | current status | last activity | recommended action`

## Check 6 — context.md freshness
Compare `wiki/context.md` against the last 20 `_log.md` entries.
List every significant event not reflected in `context.md`.
Rewrite only affected sections — surgical updates, not a full rewrite.

## Check 7 — Missing mandatory links
Sample 10 wiki pages (mix of code, strategy, bug, deployment).
For each: check all mandatory correlation rules are satisfied.
List every missing link: `source page → missing link type → suggested target page`

## Update
- `wiki/audits/lint-[YYYY-MM-DD].md` — full findings
- `wiki/moc/risk-register.md` — new critical items
- `wiki/context.md` — surgical updates only
- `wiki/_log.md` — `[DATE] lint | N broken paths | N float violations | N untracked critical | N orphans`
