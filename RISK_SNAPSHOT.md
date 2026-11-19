# Risk Snapshot

## Classification

- Level: critical
- Reason: Phase 3 assigns live-account economics and capital to strategies and extends order/position ownership contracts across NT-V3, Nautilus core, and Strategies. Incorrect identity, attribution, conservation, or activation could misstate wallets or prepare unsafe enforcement.

## Primary Risks

- Attribution: symbol/time proximity, missing native-side evidence, replay, or external/manual activity could assign economics to the wrong strategy.
- Conservation: fees, realized PnL, funding, transfers, or rounding could be duplicated or lost during HOUSE-to-strategy reclassification.
- Claims: wildcard, LONG, SHORT, and BOTH semantics could create a same-side collision or silently acquire authority in shadow.
- Capital: missing or stale allocations, legacy `initial_equity`, or mid-epoch rewrites could become false live wallet authority.
- Migration: rewriting revision 013, using the wrong predecessor, broad DML, or an unsafe downgrade could corrupt the schema chain or privilege model.
- Cross-repository drift: NT-V3 and Strategies may pass independently while disagreeing on intent, position-side, claim, or configuration contracts.
- Scope escape: display/reset/deploy/signed-read work or Phase 4 reservation/enforcement behavior could be introduced during local Phase 3 development.

## Required Controls

- Default `STRATEGY_ACCOUNTING_MODE` to `off`; keep `shadow` non-blocking, quantity-preserving, non-authoritative, and incapable of Binance mutation.
- Use exact strategy, request, client-order, venue-order, trade/fill, position, and position-side identity. Unprovable activity stays `HOUSE/UNATTRIBUTED`.
- Reclassify economics with append-only, zero-net postings; preserve exact pool totals and full-precision HOUSE/ROUNDING residuals; prove deterministic rebuild.
- Permit nullable allocations only in shadow. Display/reset/release require approved per-pool totals `<=100%` and explicit `HOUSE/RESERVE` remainder.
- Add migration 014 only, with `down_revision = "013_accounting_transfer_type"`; preserve revision 013 byte-for-byte and apply least-privilege function/grant patterns.
- Reuse existing claim, order-event, account-state, capital-summary, strategy-profit, NUI, Telegram, Settings, and transport seams.
- Execute Task 0, release-lane/default-off/reuse, Tasks 3.1–3.5, and final review sequentially. Build/test the exact core wheel in Task 3.1 and again at final verification.
- Apply the supplied mandatory screenshot chain and existing Playwright patterns to UI work; the expected standalone protocol path was absent at startup.

## Historical Phase 3 Authorization Boundary

This boundary governed the original Phase 3 session. It is superseded for the
reviewed Binance-demo Phase 4 and Phase 5 work by the 2026-11-19 standing
authorization below; its technical release preconditions remain mandatory.

- Authorized: local implementation, tests, documentation, and review.
- Forbidden: `display` activation, signed Binance reads, any reset, deployment, Binance mutation, and Phase 4 reservations/claims/enforcement.
- Positive local evidence does not authorize release.

## Release Preconditions

- Shadow evidence covers at least 24 hours and one funding event.
- Operator-approved allocations total `<=100%` in each pool.
- Final signed reset is separately authorized, flat/orderless, and atomically creates an ACTIVE reconciled epoch with allocations.
- Strategy plus HOUSE postings conserve the pool exactly and rebuild identically.
- No same-side ownership collision and no material `HOUSE/UNATTRIBUTED` balance remains.

## Stop Conditions

- Any unexplained drift from NT-V3 base `9d123768111c7e866d8ceaece5cafc9eb0d3b51a` or Strategies repair `5cdb4bcbcc3a45ef9985df44a19b9701893f2aa0`.
- Any attempt to hide the Phase 3 lane RED, skip the stale identity/terminal failure, or treat inherited Phase 2 green evidence as Phase 3 green.
- Any shadow path that blocks, resizes, acquires authority, mutates Binance, or changes existing safety decisions.
- Any rewrite of migration 013, wrong migration-014 predecessor, non-zero-sum attribution, duplicate economic event, inferred allocation, or parallel authority registry.
- Any need for a forbidden display/reset/deploy/signed-read/Phase 4 action.

## Task 4.7 demo-reset preparation — 2026-11-19

- Current exchange state is explicitly disposable demo state, but this does not waive artifact provenance, database backup, conservation, least privilege, fail-closed freshness, or rollback controls.
- Offline preparation may build an isolated exact-head coordinator image and generate overlay patches; it may not overwrite `latest`, touch operational containers, use signed credentials, migrate/reset PostgreSQL, or change any mode.
- The external Binance demo reset is operator-owned. Automation stops after preparation and resumes only after the operator confirms reset completion.
- Exact allocation vector: `400 USDT` each for S3/S4/S5/S6/S8/S11; Futures gross ceiling `1200 USDT` each at no more than `3x`; S11 Spot ceiling `400 USDT`; residual HOUSE.
- A signed post-reset balance below `2400 USDT`, any open position/order, stale evidence, wrong strategy roster, or vector mismatch blocks activation.
- The dirty runtime worktree and its protected changes must not be reset, checked out, overwritten or staged as part of deployment preparation.
- Task 4.7 stops again before signed reads, reset, backup/migration, operational overlay mutation, service recreation, `observe`, `display`, `enforce`, or canary actions.

## Phase 4 and Phase 5 standing authorization — 2026-11-19

- The operator has pre-approved all reviewed Phase 4 and Phase 5 steps for the
  Binance demo environment, including reviewed demo orders and rollback
  cancellation/closure. This changes the approval boundary, not the technical
  risk classification or stop conditions.
- Every backup, migration, artifact, asset, signed-state, conservation,
  reconciliation, exposure, reservation, canary and rollback gate remains
  mandatory. A discrepancy stops the affected action and is retained as
  evidence.
- Phase 5 compounding remains default-disabled and activates one strategy at a
  time only after Phase 4 enforcement and reconciliation prerequisites pass.
- The default `5000 USDC` remains `HOUSE/UNALLOCATED_ASSETS` and is excluded
  from all strategy capital and deployability unless the operator later makes
  an explicit, separately reviewed USDC-market choice.
- Production/non-demo trading, withdrawals, unreviewed market expansion,
  capital-vector changes and Phase 6 remain outside authorization.
