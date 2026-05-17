---
title: Ingest — markdown document
category: process
date: 2026-05-17
purpose: Template for ingesting any .md document from NT-V3/ into the vault wiki
---

# Markdown document ingestion process

**Adapted paths**: `obsidian/wiki/` → `Obsidian_Knowledgebase/wiki/`

## Trigger
When a new or updated .md file in `NT-V3/docs/`, `NT-V3/MIGRATION/`, or anywhere in the project needs wiki coverage.

## STEP 1 — Classify
Determine type: `readme` | `api-spec` | `design-spec` | `planning` | `how-to` | `memory` | `session-log` | `changelog` | `other`

## STEP 2 — Extract by type

### README
- Component or project described
- Setup instructions (exact commands — do not paraphrase)
- Dependencies and versions
- Configuration requirements
- Known limitations
- Links to other resources

### DESIGN-SPEC / PLANNING
- What is being designed/planned?
- Problem it solves
- **Alternatives considered and rejected** (capture precisely — they encode critical decisions)
- Constraints and assumptions
- Success criteria
- Dependencies on other components
- **Open questions** → each becomes an entry in `[[moc/risk-register]]`

### HOW-TO / RUNBOOK
- What procedure this documents
- Pre-conditions
- Step-by-step (extract commands exactly)
- Expected outcome at each step
- Failure modes and recovery
- Who operates this

### SESSION-LOG / MEMORY
- Decisions recorded
- Assumptions established
- System state at time of log
- Contradictions with current wiki pages → flag with `> [!contradiction]`

## STEP 3 — Staleness check
Does this doc reference specific versions, dates, configs, or module names?
Cross-check against `Obsidian_Knowledgebase/wiki/architecture/` and `wiki/code/`.
Outdated claims → `> [!stale — verify against current state]`

## STEP 4 — Output path
| Doc type | Output path |
|---|---|
| README | `wiki/architecture/` or `wiki/processes/` |
| Design/planning | `wiki/architecture/[slug].md` or `wiki/processes/[slug].md` |
| How-to / runbook | `wiki/troubleshooting/[symptom-slug].md` or `wiki/processes/[slug].md` |
| Memory/session | `wiki/memory/[slug].md` |

Include `source-file:` frontmatter with relative path to original .md file.
Include `[[relative wikilink]]` to the original file at top of page.

## STEP 5 — Update
- `wiki/_index.md` — add page to correct section
- `wiki/_log.md` — append: `[DATE] DOC-INGEST: [source] → [wiki-page] | type: [type]`
