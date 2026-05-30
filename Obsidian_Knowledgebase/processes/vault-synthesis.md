---
title: Vault synthesis pass
category: process
date: 2026-05-17
purpose: Transforms individual wiki pages into a knowledge graph — run after all ingest passes complete
---

# Vault synthesis process

**When to run**: after all code module, DB, config, and doc ingestion passes are complete.
**Output files**: `context.md` (rewrite), `moc/risk-register.md` (rebuild), `moc/system-map.md` (rebuild), `audits/synthesis-[YYYY-MM-DD].md` (record).

## Pre-read
Read all MOC files, all architecture pages, all bug/error pages, and a representative sample of code and database pages.

## Pass 1 — Strategy-to-code closure
For every page in `wiki/strategies/`:
- Code modules that implement it → confirm `[[links]]` exist both ways
- NT callbacks used (on_bar, on_order_filled, etc.)
- DB tables read (signals) and written (positions, fills)
- Risk parameters → `[[config wiki page]]`
- Backtest results → `[[link or stub]]`
- Bugs attributed → `[[bug pages]]`
- Implementation status: fully implemented | partial | planned only

**Output**: updated strategy pages + `wiki/moc/strategy-map.md`

## Pass 2 — Code-to-data closure
For every DB table page: confirm all reading/writing modules are linked.
For every code module page: confirm DB table links are complete; verify `source-file` path is real.
Tables written by code with no wiki page → create stubs.
Float columns on financial data → create critical bug page.

**Output**: updated table + module pages + `wiki/database/relationships.md`

## Pass 3 — Bug-to-root-cause closure
For every bug page: linked to code module? To deployment version? To changelog fix?
Open + critical/high + no linked planning → `[untracked critical]`.
Cluster bugs by root cause: `wiki/bugs/cluster-[name].md` for groups of 3+.

**Output**: `wiki/moc/risk-register.md` (complete, sorted: critical → high → by age)

## Pass 4 — Architecture-to-reality gap
For every architecture page: count bugs, errors, failed deployments.
Does architecture match code pages? Flag mismatches as `[!drift]`.
Code components with no architecture page → stubs marked `[needs architecture doc]`.
Architecture pages for removed components → mark `[deprecated]`.

**Output**: `wiki/architecture/system-architecture-overview.md`
Tag each section: `[authoritative]` | `[inferred from code]` | `[undocumented — stub only]`

## Pass 5 — Verify all relative paths
For every wiki page with `source-file:` frontmatter: verify path resolves from page location.
List broken paths → fix them.

## Output files

### FILE 1: `wiki/context.md` (rewrite)
Sections: system identity | current version | stable | in progress | broken/known | top 3 risks | last 5 decisions | architectural conventions | NT integration notes.
**HARD LIMIT: 600 words. Dense, no padding.**

### FILE 2: `wiki/moc/risk-register.md` (full rebuild)
`| ID | Title | Severity | Component | Source file | Age | Status | Next action |`
Sorted: critical first, then high, then by age descending.

### FILE 3: `wiki/moc/system-map.md` (full rebuild)
Per component: status | code links | DB table links | config | architecture | deployment | open bugs count | last change.

### FILE 4: `wiki/audits/synthesis-[YYYY-MM-DD].md`
Full output of all 5 passes. Permanent record.

## Update
- `wiki/_index.md` — all new and updated pages
- `wiki/_log.md` — `[DATE] synthesis | N links added | N risks registered | N paths verified | N stubs created`
