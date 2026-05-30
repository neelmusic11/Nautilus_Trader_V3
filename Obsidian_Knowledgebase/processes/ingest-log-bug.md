---
title: Ingest — log and bug report
category: process
date: 2026-05-17
purpose: Template for ingesting dev logs, audit logs, error logs, and bug reports
---

# Log / bug report ingestion process

## STEP 1 — Classify
Type: `dev-log` | `audit-log` | `error-log` | `bug-report`

## STEP 2 — Extract by type

### DEV LOG → `wiki/memory/dev-log-[date].md`
- Date range covered
- Components worked on → `[[engine component pages]]`
- Changes made (specific)
- Decisions made → each becomes a changelogs entry stub
- Issues encountered → each becomes a bug or error page stub
- Open items → add to `[[moc/risk-register]]`

### AUDIT LOG → `wiki/audits/audit-[date].md`
- What was audited (component, scope, version)
- Every finding:
  `| Finding | Severity | Component | Resolution status |`
- Recommendations
- For each finding: does a bug page already exist? If not, create one.
- Unresolved findings → add to `[[moc/risk-register]]`

### ERROR LOG → `wiki/errors/[error-slug].md`
- Error type and **exact message** (do not paraphrase)
- Component that threw it → `[[code module page]]`
- Trigger conditions
- Frequency and reproducibility
- Stack trace: key frames only
- Resolution → `[[changelog page]]`
- Same error in multiple logs → also create `wiki/bugs/cluster-[name].md`

### BUG REPORT → `wiki/bugs/[bug-slug].md`
Frontmatter:
```yaml
severity: [critical|high|medium|low]
status: [open|in-progress|resolved]
engine-component: [component]
linked-code: [[module page]]
linked-deploy: [[deployment page if env-related]]
```
Content: description, reproduction steps, expected vs actual, root cause, fix applied, regression risk.

**FINANCIAL BUG RULE**: any bug involving incorrect order sizing, wrong price, float precision on financial values, or unintended order → `severity: critical` regardless of presentation.

## STEP 3 — Update
- `wiki/moc/risk-register.md` — add any critical/high open issues
- `wiki/_index.md` and `wiki/_log.md`
