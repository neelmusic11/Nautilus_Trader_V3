# Project Startup Record

## Project

- Name: NT-V3 per-strategy Binance sub-account migration
- Date: 2026-11-22
- Requested by: workspace owner

## Startup Decision

- Gate mode: hard-gate
- Project type: migration
- Risk level: critical
- Repo state: known-repo; clean audit worktree at the start of correction work
- Selected workflow: adversarial design correction → reviewed specification → reviewed implementation plan → separately authorized implementation
- Implementation allowed: documentation correction only; no runtime, schema, build, deployment, account, credential, treasury, order, or live-system action

## Scope Snapshot

- Requested outcome: correct the authoritative architecture specification and master implementation plan after a second adversarial code-level audit.
- In scope: identity and binding constraints, runtime/core compatibility, settlement finality, capital/correction authority, lifecycle and recovery, reconciliation coverage, risk guards, observer operations, task ordering, tests, and release gates.
- Out of scope: product-code implementation, migration execution, image build/publication, account/key creation, funding, deployment, restart, mode change, order action, or production mutation.

## Data-System Boundary

- Current supported cadence: the existing coordinator polls at approximately 5 seconds with overlap ingestion and a 30-second freshness threshold.
- Consumer required cadence: entry admission and lifecycle reactivation require a fresh, generation-fenced account/execution view; positive compounding additionally requires an approved publication-finality horizon.
- Canonical data source: signed Binance identity/account/order/position/income/transfer APIs plus the append-only PostgreSQL snapshot/event/journal/reconciliation spine.
- Known boundary gaps: Binance exposes no authoritative income-publication-complete watermark; sequential venue reads are not atomic; per-account polling requires a fleet request-weight proof.

## Startup Assumptions

- The current pinned Strategies behavior remains `1f40e1b779cff9789bec382081040adf329f483e` unless a later implementation gate explicitly changes it.
- The proposed official-core comparison remains pinned to `056f31ebd43d84df9a3afde2e58ef2167759d061`.
- The first canary starts with automatic positive compounding disabled.
- The temporary v1.224 exact-leg REDUCING backport is removed during the later upstream-core upgrade after parity proof.

## Immediate Next Step

- Next action: independently review the corrected specification, then rewrite the master implementation plan in dependency-safe chunks.
- Owner: Codex for document correction; user approval is required before implementation and every external/live gate.

## Architecture-Authority Reconciliation — 2026-11-25

The approved document set was preserved at commit
`964fa955bed25995c0f820ac4dfae73fdf0ad632` and has now been restored, without its
runtime history, onto a clean lineage from deployed GitHub `main`
`3af26a9536547dbe7df61ae0c9224a2eb4007546`. The earlier “Immediate Next Step” above
is historical; the current next gate is the
[non-authorizing PLAN-T00 handoff](PLAN_T00_HANDOFF.md).

Canonical `main` ends at migration 018. The unmerged historical migration-019
source-settlement identity is reserved forensic evidence and is not imported,
executable, or a dependency of planned migration 020.

Merge of the authority PR is necessary but insufficient. PLAN-T00 requires a separate
explicit post-merge authorization after the exact merged `main` is revalidated.
