# Project Startup Record

## Project

- Name: NT-V3 Binance accounting Phase 3 — strategy attribution and rolling wallets
- Date: 2026-10-28
- NT-V3 worktree/branch: `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase3`, `codex/binance-accounting-phase3`
- Strategies worktree/branch: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase3`, `codex/binance-accounting-phase3`

## Startup Decision

- Gate mode: hard-gate
- Project type: critical feature plus migration
- Risk level: critical; attribution and wallet logic sits on a live-trading financial path
- Repo state: isolated NT-V3 worktree at the approved Phase 2 base, with protected untracked Phase 2 evidence and `test-results/`
- Selected workflow: Task 0, release-lane/default-off/reuse contracts, Tasks 3.1–3.5 in order, then final review and verification
- Implementation allowed: local code, tests, documentation, and review only. Display activation, signed Binance reads, reset, deployment, and every Phase 4 behavior are forbidden in this phase.

## Lineage

- NT-V3 base: `9d123768111c7e866d8ceaece5cafc9eb0d3b51a`.
- Strategies approved base: `b3a17e754454557e6ffde727eb707569f4c59927`.
- Strategies reviewed fixture-only baseline repair: `5cdb4bcbcc3a45ef9985df44a19b9701893f2aa0`.
- The generated Phase 2 evidence remains untracked and protected at `docs/sys_docs/_forensics/accounting/phase2/2026-10-28T14-19-56Z-9d123768111c.md`; neither it nor `test-results/` belongs in Phase 3 commits.

## Scope and Boundaries

- Feature mode: `STRATEGY_ACCOUNTING_MODE=off|shadow|display`, default `off`.
- Shadow mode is diagnostic: it never blocks an entry, changes quantity, acquires an authoritative claim, or mutates Binance.
- Phase 3 may accept nullable allocations. Display activation requires approved pool allocations totaling `<=100%`; missing allocations remain a release blocker, not an excuse to infer capital.
- Create Alembic migration 014 with `down_revision = "013_accounting_transfer_type"`. Never rewrite `013_accounting_transfer_event_type.py`.
- Extend existing order, claim, reporting, UI, transport, and configuration seams. Do not create parallel truth stores, ownership registries, order state machines, or wallet endpoints.
- The core-wheel baseline belongs in Task 3.1 and the final release verification, not Task 0.

## Data-System Boundary

- Current supported cadence: Phase 2 account-level journal, reconciliation, reset controls, calendar, and rebuild are implemented; Phase 3 per-strategy attribution and wallets are not.
- Consumer-required cadence: shadow every relevant entry/fill, attribute direct fees and signed-leg funding, and rebuild the same per-strategy wallet/contribution result from durable evidence.
- Canonical data source: Binance observations and immutable Phase 2 journal economics, correlated to exact strategy/order/fill/position-side identity. Unprovable economics remain `HOUSE/UNATTRIBUTED`.
- Known boundary gaps: the Phase 3 release lane is currently RED/unsupported; migration 014, intent/claim extensions, attribution, wallet surfaces, and atomic allocation-reset support remain unimplemented.

## Baselines

- `bash ./scripts/test-accounting-release.sh phase3` exits `2` with `unknown accounting release phase: phase3`; this is the required RED start.
- Phase 2 is green: schema `37`, ledger `56`, reset `22`, calendar `21`, rebuild/reconciliation `73`, reuse `2` (`48 deselected`), and UI `20` passed.
- The full identity/terminal command is intentionally RED at `309 passed, 1 failed`: the stale source assertion expects `EXPECTED_COUNT = 56`. Preserve the failure until its scoped update; do not skip or deselect it.
- Strategies began at `83 passed, 1 failed` from the stale S8 pause-guard fixture. The fixture-only repair is independently verified at `84 passed`, with spec and quality review clean.
- The prescribed UI protocol file path was absent at startup. The supplied mandatory screenshot rules and existing repository Playwright patterns remain authoritative for later UI work.

## Separate Release Gate

Release is not authorized by local completion. It additionally requires at least 24 hours plus one funding event in shadow, approved `<=100%` allocations, a flat/orderless final signed reset that atomically activates a reconciled epoch, exact conservation and rebuild, and no same-side claim collision or material unattributed economics.

## Immediate Next Step

Commit Task 0 startup records, then add the Phase 3 release-lane/default-off/reuse RED contracts before Task 3.1.

## Task 4.7 startup reconciliation — 2026-11-19

- Gate mode: `hard-gate`.
- Project type: critical deployment/migration preparation for a Binance demo account.
- Risk level: critical because reset, schema, service and capital actions can affect money and execution behavior even though the selected account is demo.
- Repo state: isolated reviewed NT-V3 worktree at `13bc70981a3c213c590fbed4f9ae8df10f02b9a1`; reviewed Strategies worktree at `ce0fbe1493e8d48c902c8fb8a63047376f696900`; protected generated evidence remains untracked.
- Selected workflow: read-only audit, written Task 4.7 preparation plan, TDD release-contract extension, offline verification, then stop for the operator's external Binance demo reset.
- Implementation allowed: offline source/tests/docs, isolated image construction, overlay patch generation and non-secret Compose rendering. Signed reads, account reset, database migration/reset, operational overlay mutation, container recreation, mode changes and canaries remain blocked until the post-preparation operator checkpoint.
- Operator decision: current Binance demo positions/orders/history are disposable and do not block offline development. The operator, not automation, will reset the Binance demo account after preparation.
- Capital decision: S3/S4/S5/S6/S8/S11 each receive `400 USDT` fixed opening capital. The five Futures strategies are capped at `3x` (`1200 USDT` gross each); S11 is Spot and unleveraged (`400 USDT`). Signed residual belongs to HOUSE.
- Identity cross-check: historical fleet documentation, canonical config metadata and the active Strategies source tree agree that S6 is AdaptiveTrend V11 HO, `at_v11_ho_binance_nt`, overlay `at-v11-ho.yml`.

### Task 4.7 data-system boundary

- Current supported cadence: none healthy. The live database remains at revision `014`; the Futures pool is `STALE`; the only ingestion watermark last succeeded on 2026-10-29; the accounting coordinator is stopped.
- Consumer-required cadence: fresh signed coordinator observations within the existing bounded-freshness contract, followed by at least 24 hours plus one funding event in shadow/observe before enforcement.
- Canonical data source: signed Binance demo observations persisted through the single accounting coordinator into PostgreSQL; runner arithmetic is never capital/PnL authority.
- Known boundary gaps: exact-head coordinator artifact absent from Task 4.6, five ignored operator overlays lack the reservation-mode seam, runtime source/images are older than reviewed artifacts, revision 015/016 are undeployed, and the external demo reset has not occurred.

## Phase 4 and Phase 5 standing authorization — 2026-11-19

- Gate mode remains `hard-gate`; project type and risk remain critical
  trading/accounting migration and demo rollout.
- Repo state at authorization: NT evidence head `0ec9282faf816d6e066f77adbd7d7395af4e0505`,
  product/artifact head `0d8fa973a3206b9c9375a2a44dcd64b56eee816c`,
  Strategies head `ce0fbe1493e8d48c902c8fb8a63047376f696900`,
  with tracked/index state clean and protected evidence retained.
- The operator has given standing pre-approval for all reviewed remaining
  Phase 4 and Phase 5 development, migration, deployment, demo-canary,
  rollback and evidence steps. Repeated approval prompts are not required.
- Implementation/runtime action is allowed only in the Binance demo
  environment and only after the immediately applicable evidence gates pass.
  A failed gate remains a mandatory stop.
- Current supported cadence before activation remains offline verified exact
  artifacts plus fresh post-reset signed proof. Consumer-required cadence is
  bounded fresh signed observations, healthy reconciliation, Phase 4
  reservation decisions for every increasing order, and Phase 5 realized-only
  wallet/risk/reporting decisions after their per-strategy activation gates.
- Canonical data source remains signed Binance demo evidence persisted through
  the single accounting coordinator into PostgreSQL; runner arithmetic and the
  default USDC balance are not capital authority.
- Known boundary gaps are now execution gates rather than missing approvals:
  backup/migration/deployment, epoch activation, healthy soak, six-strategy
  Phase 4 canaries, then Phase 5 implementation and per-strategy rollout.
- Production/non-demo trading, withdrawals, unreviewed markets, automatic
  USDC use, capital-vector changes and Phase 6 remain unauthorized.
- Full terms are recorded in
  `docs/superpowers/plans/2026-11-19-binance-accounting-phase4-phase5-standing-authorization.md`.
