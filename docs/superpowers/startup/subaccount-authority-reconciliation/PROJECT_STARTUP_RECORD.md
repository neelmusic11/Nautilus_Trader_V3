# Subaccount Architecture-Authority Reconciliation — Project Startup Record

**Date:** 2026-11-25

## Startup classification

- Gate mode: hard-gate.
- Project type: critical trading-system architecture migration.
- Risk level: critical.
- Repository state: inspect-first.
- Selected workflow: controlled abandonment → architecture-authority reconciliation →
  reviewed draft PR → stopped PLAN-T00 handoff.
- Implementation allowed: documentation and governance only after Phase 0 validates
  every fact below.

## Exact lineage

- GitHub `main`: `3af26a9536547dbe7df61ae0c9224a2eb4007546`.
- Git tree: `eb0387ac84b78b47710312c60dbd5a2a4be037ce`.
- Source PR: [#150](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/150),
  merged as the exact `main` commit above.
- Reconciliation branch: `codex/subaccount-authority-reconciliation`.
- Required merge-base: the exact GitHub `main` commit above.
- Preserved reviewed authority commit:
  `964fa955bed25995c0f820ac4dfae73fdf0ad632`, tree
  `b9a3bafc1aa16366ebd92eb94c277a83984343b2`, parent
  `b2c79e457745ed876de48bdaf146c36ae6a3bb19`.
- Preserved authority review: closed draft
  [PR #149](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/149). Its runtime
  history is evidence only and is not imported.

## Recovery-path disposition

- Draft [PR #151](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/151)
  (`revert-150-codex/subaccount-baseline-v2`) is the abandoned raw-revert attempt.
- Its published head is `ab257673ce8a1e9d59b5617430ba4cd96fd82145`.
- The preserved local continuation is the worktree leaf
  `subaccount-baseline-v2-controlled-revert` at
  `c165e9f0b560e8632c87a5fefccb5a44340a80fc`, fifteen commits ahead of the
  published revert head, with an additional uncommitted test edit. Its machine-local
  absolute path is deliberately not repository authority.
- Neither the published revert nor the local continuation is copied, rebased,
  rewritten, merged, or treated as authority.
- The complete disposition is recorded in
  [PR_151_ABANDONMENT.md](PR_151_ABANDONMENT.md).

## Phase-0 verdict

Phase 0 passed: live GitHub `main`, PR #150, PR #151, the preserved authority
commit/tree, the abandoned worktree, branch absence, fixed merge-base, clean new
worktree, and available storage were inspected before restoration. The new worktree
started at the exact deployed commit with zero inherited commits. No dependency was
installed and no product/runtime action was performed.

The reviewed execution plan is
[2026-11-25-subaccount-authority-reconciliation.md](../../plans/2026-11-25-subaccount-authority-reconciliation.md).

## Absolute prohibition

This record authorizes no product code, test, workflow, migration, database, build,
wheel, image, container, restart, deployment, account, key, funding, transfer, venue,
canary, order, or trading action. It does not authorize merging the reconciliation PR
or starting PLAN-T00.
