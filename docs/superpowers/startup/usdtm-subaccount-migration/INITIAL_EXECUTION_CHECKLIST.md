# Initial Execution Checklist

- [x] Startup state reported explicitly
- [x] Gate mode confirmed: hard-gate
- [x] Project type confirmed: migration
- [x] Risk level confirmed: critical
- [x] Repo state confirmed: known-repo and inspected first
- [x] Correct downstream workflow selected: adversarial review, brainstorming/design approval, writing-plans, verification
- [x] Required startup artifacts created
- [x] Known assumptions stated
- [x] Immediate next step identified: specification review, then master-plan rewrite
- [x] Implementation permission status stated: document correction only; runtime implementation and all external/live actions prohibited

## Before Product Implementation

- [ ] Corrected architecture specification independently approved
- [ ] User reviews the written corrected specification
- [ ] Corrected master implementation plan independently approved
- [ ] User authorizes implementation phase
- [ ] No unresolved critical architecture choice remains
- [ ] Exact NT-V3, Strategies, core, schema, and venue documentation baselines are re-frozen

## Authority Reconciliation — 2026-11-25

- [x] Approved authority documents restored from commit
  `964fa955bed25995c0f820ac4dfae73fdf0ad632` without runtime history.
- [x] Active lineage rebound to deployed GitHub `main`
  `3af26a9536547dbe7df61ae0c9224a2eb4007546`.
- [x] Canonical migration head recorded as 018; unmerged historical 019 reserved as
  forensic evidence only.
- [x] [PLAN-T00 handoff](PLAN_T00_HANDOFF.md) created as non-authorizing.
- [ ] Architecture-authority PR merged.
- [ ] Separate explicit post-merge PLAN-T00 authorization granted.

Until both final items pass, PLAN-T00 and GENESIS remain stopped.
