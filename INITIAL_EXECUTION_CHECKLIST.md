# Initial Execution Checklist

## Startup Gate

- [x] Hard-gate, critical feature-plus-migration classification recorded.
- [x] Local implementation/review-only authorization recorded.
- [x] NT-V3 worktree, branch, and base `9d123768111c7e866d8ceaece5cafc9eb0d3b51a` verified.
- [x] Strategies counterpart, approved base `b3a17e754454557e6ffde727eb707569f4c59927`, and reviewed repair `5cdb4bcbcc3a45ef9985df44a19b9701893f2aa0` verified.
- [x] Protected untracked Phase 2 evidence and `test-results/` excluded from Phase 3 staging.

## Contracts and Scope

- [x] `STRATEGY_ACCOUNTING_MODE=off|shadow|display`, default `off`, recorded.
- [x] Shadow non-blocking/non-sizing/non-authoritative/non-mutating behavior recorded.
- [x] Nullable-allocation boundary and display/reset/deploy/signed-read/Phase 4 prohibitions recorded.
- [x] Migration 014 predecessor `013_accounting_transfer_type` and no-rewrite-013 rule recorded.
- [x] Execution order recorded: Task 0; release lane/default-off/reuse; 3.1–3.5; final review.
- [x] Core-wheel verification assigned to Task 3.1 and final verification.

## Startup Evidence

- [x] Phase 3 lane reproduced RED: exit `2`, `unknown accounting release phase: phase3`.
- [x] Phase 2 green counts recorded: `37`, `56`, `22`, `21`, `73`, reuse `2` (`48 deselected`), UI `20`.
- [x] Identity/terminal baseline recorded as `309 passed, 1 failed` with the stale `EXPECTED_COUNT = 56` source assertion preserved; no skip authorized.
- [x] Strategies fixture-only baseline repair recorded: `83/1` before, independent `84 passed` after, spec and quality clean.
- [x] Missing UI protocol path and the supplied mandatory screenshot/existing-test authority recorded.

## Ordered Execution

- [ ] Add and prove the Phase 3 release-lane/default-off/reuse contracts.
- [ ] Task 3.1 adds migration 014, allocations/lots, exact claim/order identity, fleet configuration, and the core-wheel baseline.
- [ ] Task 3.2 records entry intents before submit while shadow remains non-blocking and non-authoritative.
- [ ] Task 3.3 attributes fills, fees, realized PnL, and signed-leg funding with exact conservation.
- [ ] Task 3.4 publishes rebuildable wallets/contribution through existing read surfaces and completes screenshot-chain verification.
- [ ] Task 3.5 adds atomic allocation creation to future authorized clean resets without executing a reset.
- [ ] Final cross-repository spec review, quality review, release lane, exact rebuild, and core-wheel verification pass.

## Historical Phase 3 Separate Release Gate

The later 2026-11-19 standing authorization satisfies the operator-approval
items for the reviewed Binance-demo Phase 4 and Phase 5 scope. The technical
conditions in this historical gate remain mandatory.

- [ ] Shadow runs for at least 24 hours and one funding event.
- [ ] Operator approves per-pool allocations totaling `<=100%`.
- [ ] Separately authorized final signed reset proves flat/orderless state and atomically activates a reconciled epoch.
- [ ] Exact conservation/rebuild passes with no same-side collision or material unattributed economics.
- [ ] Operator separately authorizes display activation and deployment.

## Immediate Next Step

- [ ] Commit Task 0, then begin the Phase 3 release-lane/default-off/reuse RED contracts.

## Task 4.7 preparation gate — 2026-11-19

- [x] Hard-gate critical deployment/migration classification reconciled.
- [x] Exact reviewed NT/Strategies heads and protected untracked evidence confirmed.
- [x] S6 mapping independently confirmed as AdaptiveTrend V11 HO / `at_v11_ho_binance_nt`.
- [x] Operator recorded current Binance environment as disposable demo state and retained ownership of the external reset.
- [x] Fixed targets recorded: six times `400 USDT`; Futures maximum `3x`/`1200 USDT`; S11 Spot unleveraged; remainder HOUSE.
- [x] Local live audit recorded database `014`, `STALE` pool, `RECONSTRUCTING` epoch, zero active allocations, stopped coordinator, old images/source and missing operator-overlay reservation seams.
- [x] Add exact-head Task 4.7 coordinator artifact/runtime/closure proof through RED/GREEN release contracts.
- [x] Generate and validate, but do not apply, five ignored-overlay reservation-mode patches.
- [x] Freeze the exact allocation/leverage/reset packet and fail-closed post-reset preflight.
- [x] Run full offline verification and sequential specification/quality reviews.
- [x] Stop and request operator confirmation that the Binance demo reset is complete.
- [x] Do not run signed reads, reset/migrate PostgreSQL, mutate operational overlays, recreate services, or change modes before that confirmation.

## Phase 4 and Phase 5 standing approval — 2026-11-19

- [x] Record standing operator pre-approval for every reviewed remaining Phase
  4 and Phase 5 step in the Binance demo environment.
- [x] Record that repeat approval prompts are unnecessary when the exact
  reviewed action and all immediately applicable evidence gates pass.
- [x] Preserve mandatory stops for drift, failed tests, missing backup or
  rollback proof, stale/contradictory signed truth, reconciliation or
  conservation failures, and exposure/allocation mismatch.
- [x] Preserve the fixed vector: six times `400 USDT`; five Futures strategies
  at no more than `3x`/`1200 USDT`; S11 unleveraged Spot; residual USDT HOUSE.
- [x] Exclude the default `5000 USDC` from strategy capital and deployability
  unless a later explicit user-selected USDC market is separately reviewed.
- [x] Exclude production/non-demo trading, withdrawals, unreviewed scope,
  capital-vector changes and Phase 6.
- [ ] Execute remaining Phase 4 steps in reviewed order and retain each gate's
  evidence; ask only for missing external inputs or new business decisions.
- [ ] Begin Phase 5 only after the Phase 4 hard prerequisite is proven; keep
  compounding default-off and activate one demo strategy at a time.
