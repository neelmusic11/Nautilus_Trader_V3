# Binance Accounting Phase 4 and Phase 5 Standing Operator Authorization

**Recorded:** 2026-11-19

**Environment:** Binance demo only

**NT evidence head before this authorization record:** `0ec9282faf816d6e066f77adbd7d7395af4e0505`

**NT product/artifact head:** `0d8fa973a3206b9c9375a2a44dcd64b56eee816c`

**Strategies head:** `ce0fbe1493e8d48c902c8fb8a63047376f696900`

## Standing authorization

The operator pre-approves every reviewed development, verification, migration,
deployment, demo-canary, rollback and evidence step in Phase 4 and Phase 5 of
the authoritative Binance accounting plans. The implementation session does
not need to request the same approval again at each reviewed checkpoint.

This standing authorization includes:

- PostgreSQL and operator-overlay backups, rollback-path verification, and
  revisions 015 then 016 through the reviewed manager artifact;
- the reviewed overlay updates, exact-image service recreation, coordinator
  and strategy restarts, epoch/reset activation, fixed allocations, HOUSE
  residual, `shadow`, `observe`, `display` where required by the reviewed
  plan, and one-strategy-at-a-time `enforce` progression;
- the Phase 4 soak, restart, concurrency, partial-fill, rejection, recovery,
  capital-adjustment, rollback and six-strategy canary matrix;
- demo-only entry orders and the cancellation or closure actions explicitly
  required by a reviewed canary or rollback procedure, within the approved
  exposure limits;
- Phase 5 Tasks 5.1-5.3: realized-only wallet compounding, persisted local-IANA
  daily-risk cutover, reporting cutover, tests, exact artifacts, deployments,
  per-strategy compounding canaries, restart scenarios, demo smoke tests and
  rollback to the Phase 4 frozen-allocation basis;
- creation and commit of the reviewed source, tests, runbooks, evidence and
  handoffs required to complete those phases.

## Fixed capital and market scope

- S3, S4, S5, S6, S8 and S11 each start with exactly `400 USDT`.
- S3, S4, S5, S6 and S8 may use no more than `3x`, for a maximum gross
  exposure of `1200 USDT` per Futures strategy. A strategy may select lower
  leverage under its existing reviewed regime logic.
- S11 is unleveraged Spot and is limited to `400 USDT`.
- Signed USDT left after the fixed targets belongs to HOUSE.
- The default `5000 USDC` balance is `HOUSE/UNALLOCATED_ASSETS`. It is not
  strategy capital, deployable capital, an allocation source or an implicit
  trading market. USDC may be used only after a later explicit operator choice
  selects a USDC market and its plan is reviewed.

## Conditions that pre-approval does not waive

Standing authorization is not an instruction to continue through a failed
gate. Each action still requires the evidence and ordering defined by the
reviewed plans. Stop before the affected action on any of the following:

- source, image, migration, configuration, served-asset or strategy identity
  drift;
- failed tests, missing backup/rollback proof, stale or contradictory signed
  evidence, or loss of exact conservation/rebuild parity;
- non-flat or open-order state at a gate that explicitly requires a clean
  reset, unhealthy reconciliation, wrong epoch, wrong allocation vector, or a
  reservation/ownership conflict;
- quantity, leverage or gross exposure outside the approved limits;
- a mutation whose audit, compare-and-swap, freshness, authorization or
  fail-closed prerequisites are not proven;
- any action involving a production/non-demo account, a withdrawal, an
  unreviewed market (including USDC), or scope beyond the reviewed Phase 4 and
  Phase 5 plans.

When a stop condition occurs, retain evidence and ask the operator only for
the missing external input or new business decision. Do not ask again for an
approval already granted here.

## Explicit exclusions

- No production or non-demo trading is authorized.
- No withdrawal is authorized, including a withdrawal used as a test.
- No automatic USDC allocation or USDC strategy trading is authorized.
- No Phase 6 objective or work is authorized.
- No unreviewed change to the six-strategy capital vector, leverage ceilings,
  slicing policies or strategy roster is authorized.

The Phase 5 plan's separate live-rollout authorization remains applicable to
production/non-demo accounts. This record satisfies the operator-authorization
requirement for the Binance demo Phase 4 and Phase 5 rollout only.
