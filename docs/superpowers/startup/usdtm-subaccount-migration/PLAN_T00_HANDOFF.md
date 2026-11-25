# PLAN-T00 Handoff — Stopped Pending Separate Authorization

**Status:** non-authorizing handoff

## Controlling authority

- The only executable product plan is the
  [USDT-M subaccount master implementation plan](../../plans/2026-11-21-usdtm-subaccount-master-implementation-plan.md).
- Its reciprocal companion is the
  [whole-system validity audit](WHOLE_SYSTEM_VALIDITY_AUDIT.md).
- The governing architecture, development-governance, and context-authority
  specifications linked by those documents remain controlling.
- The clean-lineage recovery is recorded in the
  [architecture-authority reconciliation startup record](../subaccount-authority-reconciliation/PROJECT_STARTUP_RECORD.md).

## Required post-merge start gate

Merging the architecture-authority PR is necessary but insufficient. PLAN-T00 remains
stopped until the user grants a separate, explicit post-merge authorization. Only then
may a new task:

1. fetch and verify the exact merged GitHub `main` commit and tree;
2. create a fresh `codex/` PLAN-T00 branch and isolated worktree from that exact commit;
3. re-run the hard-gate repository, authority, storage, and source-baseline checks;
4. confirm that the master plan and reciprocal audit still match exactly; and
5. begin PLAN-T00 with test-driven development and its documented GENESIS controls.

No branch, worktree, receipt, lock, schema, tool, test, or implementation artifact for
PLAN-T00 is created by this reconciliation.

## Explicit prohibition

This handoff grants no authority to mark the draft PR ready, merge it, start PLAN-T00,
run GENESIS, change product/runtime code, create or execute a migration, mutate a
database, build a wheel/image/container, start or restart a service, deploy, create an
account or key, fund or transfer assets, run a canary, contact a venue, place/modify/
cancel an order, or trade. A later merge does not lift any of these prohibitions without
the separate explicit authorization above.
