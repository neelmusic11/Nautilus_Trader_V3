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

## 2026-10-21 Stopped-Stack Status

- Pre-reset PostgreSQL, Redis, and deployment-config recovery artifacts are verified and retained.
- Binance demo Futures is flat with no open orders; Spot has no open orders or material non-cash
  inventory, with only recorded sub-minimum dust remaining.
- Fresh PostgreSQL is at migration 58 and Alembic head; Redis AOF is healthy; scoped manager and
  executor credentials are active; journal, command, candidate, and audit state are empty.
- Manager/API/UI and the paired Core/Strategies test gates pass with automatic enqueue disabled.
- No strategy runner has started. The next authorized boundary is commit/push followed by one-at-a-
  time canary startup.
