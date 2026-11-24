# Project Startup Record

## Project

- Name: Reconciliation identity-repair workflow
- Date: 2026-10-06; deployment reset amendment 2026-10-21
- Requested by: Operator

## Startup Decision

- Gate mode: hard-gate
- Project type: feature plus incident-prevention repair, followed by a greenfield demo redeployment
- Risk level: critical
- Repo state: known paired repositories in isolated integration worktrees; canonical roots,
  recovery snapshots, protected branches, stashes, and unrelated work remain immutable
- Selected workflow: executing-plans -> test-driven-development -> recoverable demo reset ->
  verification-before-completion
- Implementation allowed: yes, within the operator-authorized demo reset and paired integration
  branches; merging to main remains outside scope

## Scope Snapshot

- Requested outcome: give operators a queue-driven way to diagnose and repair proven
  open-position identity mismatches without mutating unrelated live positions.
- In scope: detection, evidence display, per-position review, guarded repair command,
  audit trail, alert deduplication, and front-page/health-page presentation.
- In-scope deployment amendment: snapshot and reset the demo PostgreSQL/Redis state, cancel
  demo venue orders, flatten demo futures positions, clear disposable demo spot inventory where
  safely supported, deploy the paired feature branches, and restart strategies from an empty
  state after stopped-stack verification.
- Out of scope: mainnet/live Binance, automatic identity-repair enqueue, an automatic repair,
  merging either branch to main, and any mutation of protected recovery material.

## Deployment Boundary

- Treat Binance demo endpoints, the `nt_trading` PostgreSQL database, and the Redis bind mount
  as one reset boundary. Preserve a named pre-reset recovery snapshot before mutation.
- Correct and verify executor credential wiring and the stale Redis service definition before
  resetting state.
- Keep all strategies stopped until schema 58, restricted roles, manager/API/UI, empty-state,
  and `auto_enqueue_enabled = FALSE` have been verified.
- Restart one strategy at a time; a failed canary stops the fleet rollout.

## 2026-10-22 Canary checkpoint

- The first Futures canary correctly failed closed on empty market data and was stopped before
  engine startup. The updater readiness placeholder bug and the omitted scoped-role grant step
  were corrected and verified before retry.
- Only canonical market-data tables were restored from the verified pre-reset PostgreSQL archive;
  no trading, command, repair, audit, Redis, or strategy state was restored.
- The DBV3 data gate is account-scoped so Futures cannot be blocked by unrelated Spot history;
  dual-account routes still require both histories.
- All five Futures overlays passed sequential startup reconciliation and are online with readiness
  v1 enabled. Their immediate post-canary signed checks remained flat.
- The dedicated Spot seed completed with 4,330,290 rows across 514 symbols. The Spot overlay then
  passed its account-scoped 5m gate, completed Core reconciliation, registered exact NT StrategyId
  `Newstrategy4dcaCTL_NTStrategy-N4`, and reached a healthy running state with readiness disabled
  non-blockingly for the unsupported adapter capability and no executor secret mounted.
- A later signed check found ordinary post-restart S8 LONG positions in `LAUSDT` and `CHZUSDT`,
  each exactly matched by one complete journal identity row and protected by an algo order. They
  are new demo trading activity, not reset residue or a repair. Spot and Futures regular open
  orders remain zero; Spot has no material non-cash asset at or above 1 USDT. Repair commands,
  candidates, and audit rows remain empty, and automatic repair/enqueue remains disabled.

## 2026-10-21 Stopped-Stack Status

- Pre-reset PostgreSQL, Redis, and deployment-config recovery artifacts are verified and retained.
- Binance demo Futures is flat with no open orders; Spot has no open orders or material non-cash
  inventory, with only recorded sub-minimum dust remaining.
- Fresh PostgreSQL is at migration 58 and Alembic head; Redis AOF is healthy; scoped manager and
  executor credentials are active; journal, command, candidate, and audit state are empty.
- Manager/API/UI and the paired Core/Strategies test gates pass with automatic enqueue disabled.
- No strategy runner has started. The next authorized boundary is commit/push followed by one-at-a-
  time canary startup.
