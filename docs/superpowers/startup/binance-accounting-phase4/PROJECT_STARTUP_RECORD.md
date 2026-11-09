# Project Startup Record

## Project

- Name: Binance accounting Phase 4 — atomic fixed-capital reservations and fail-closed entry enforcement
- Resumed: 2026-11-09
- Requested by: operator
- Operator timezone: Asia/Dubai
- Exchange environment: live demo account; production-grade correctness remains mandatory

## Startup Decision

- Gate mode: `hard-gate`
- Project type: critical feature, compiled-core change, schema/deployment migration and financial-control rollout
- Risk level: `critical`
- NT-V3 reviewed integration head: `c4b6250c5f0e901cd2a6e5869c0b688ac5591ad3`
- Strategies reviewed integration head: `3a034436884db407f62af83e54dc001cbe8908cd`
- Repo state: tracked-clean isolated integration worktrees; protected untracked verification/forensic evidence retained
- Selected workflow: authoritative Phase 4 plan -> TDD task execution -> sequential specification review -> sequential quality/security review -> full release verification -> separately gated runtime rollout
- Implementation allowed: `yes` for Task 4.3+ in isolated/default-off development
- Runtime mutation allowed only after its individual evidence gate passes; operator pre-approval is recorded but is not an evidence waiver

## Operator Pre-Approvals Recorded

- One fresh signed Binance read, a pre-migration database backup, migration 015->016, manager/NUI deployment, coordinator deployment, Futures and Spot coordinator restarts, observe mode, and an S3 enforce canary were pre-approved on 2026-11-09.
- A flat/orderless accounting reset is pre-approved only after fresh proof that the selected pool is flat and orderless.
- Canary entry orders and rollback-only cancellation/closure are pre-approved only within an approved exposure and rollback policy.
- No runtime action above is executable merely because it is pre-approved; source, backup, allocation, epoch, reconciliation, soak, ownership, exposure and rollback gates remain mandatory.

## Data-System Boundary

- Current supported coordinator cadence: 5 seconds, with a 30-second staleness threshold.
- Required enforcement cadence: a fresh, reconciled, allocation-bound capital snapshot for every new or increasing reservation decision.
- Canonical runtime source: signed Binance account, income, order, position and symbol-configuration evidence persisted into the active accounting epoch in PostgreSQL.
- Exact pool selection is still unconfirmed (`binance-futures-usdt`, `binance-spot-usdt`, or both).
- Exact fixed USDT targets for S3/S4/S5/S6/S8/S11 are still absent. The stated 10% HOUSE/RESERVE remainder is recorded but cannot be activated without exact targets and a signed pool baseline.

## Runtime Evidence Classification

- Development classification: `PROCEED` in isolated/default-off mode.
- Deployment classification: `STOP`.
- The accounting coordinator is exited; Futures accounting is `STALE` with reason `income observation unavailable`.
- The only epoch is `RECONSTRUCTING`, with null baseline/allocation hash and zero reconciliation runs.
- Historical funding evidence exists, but the recorded shadow interval is under 19 hours and ended degraded; 24 hours of healthy shadow evidence is not proven.
- Current evidence contains 11 protected broker open orders and 44 local open trades, so flat/orderless is false and reset is prohibited.
- A healthy rolling custom-format PostgreSQL dump exists, but pgBackRest/PITR is not initialized. A fresh manual, TOC-verified pre-migration dump is still required.

## Scope and Stop Conditions

- Immediate scope: authoritative Task 4.3 SDK lifecycle and compiled Binance boundary, followed by Tasks 4.4-4.7 only after each sequential review passes.
- No signed read is consumed during development; preserve the single authorized fresh signed read for the final flat/orderless reset/baseline gate.
- Stop on unexplained source, fixture, dependency, runtime, database, image, mode or container drift.
- Stop before migration/deployment until exact pools/targets, a reviewed maintenance window, backup evidence and all prerequisite verification are present.
- Stop before reset or enforce while any position/order remains, reconciliation is not healthy, the epoch is not ACTIVE, the healthy soak is incomplete, or the canary exposure/rollback contract is undefined.

## Immediate Next Step

- Execute the reviewed Task 4.3 TDD plan in this worktree, default off, without runtime mutation.
- Owner: primary implementation session using one implementer at a time and sequential independent reviews.
