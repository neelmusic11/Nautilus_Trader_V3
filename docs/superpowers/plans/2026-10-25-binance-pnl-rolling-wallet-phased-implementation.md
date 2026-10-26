# Binance PnL and Rolling Virtual Wallet Phased Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace duplicated/mislabelled NT-V3 PnL with Binance-authoritative, epoch-scoped account accounting and safely introduce reconciled, dynamically compounding strategy virtual wallets through five independently deployable releases.

**Architecture:** A single accounting coordinator ingests signed Binance account and economic events into an append-only PostgreSQL journal. Rebuildable account and strategy projections feed NUI/Telegram, while PostgreSQL functions atomically authorize capital for every new or increasing order. NautilusTrader remains the execution engine and a diagnostic evidence source; its account-wide Portfolio aggregates do not become strategy wallet authority.

**Tech Stack:** Python 3.12, FastAPI, PostgreSQL/Alembic, psycopg2, Docker Compose, NautilusTrader/Cython core, React JSX/Babel NUI, Telegram relay, pytest, Playwright.

**Approved design:** [`docs/superpowers/specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md`](../specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md)

---

## Chunk 1: Audited Five-Phase Delivery Plan

## 1. Scope, Safety and Release Rules

This plan implements the approved design without reopening its settled accounting decisions. In particular:

- Binance is account authority; the system never hard-codes a live/demo wallet such as 400 or 5000 USDT.
- Every explicit reset reads the current Binance wallet and creates a new accounting epoch. A container restart resumes the current epoch.
- Futures and Spot are different pools, epochs and reconciliation domains.
- Strategy deployable capital compounds realized economics only. Positive unrealized PnL cannot fund entries; negative unrealized PnL reduces headroom.
- All amounts use decimal arithmetic. Raw venue events retain full exchange precision, strategy postings are three-decimal values, and the exact sub-0.001 residual remains at full precision in `HOUSE/ROUNDING`.
- New/increasing exposure fails closed when accounting or reservations are unavailable. Exit/reduction paths remain available.
- The first release retains exclusive ownership per `(pool, symbol, position_side)`. Opposite LONG/SHORT legs may belong to different strategies.
- Live/demo sizing cannot switch to rolling wallets until account reconciliation, strategy attribution and the reservation gate are all active.

Each phase below is a complete releasable unit. A phase may add dormant schema used by later phases, but it must not depend on undeployed later code to remain safe. Rollback means disabling the new read/write path and restoring the preceding release behavior; append-only financial records must never be erased merely to roll code back.

No implementation phase authorizes a Binance reset, live-mode switch, allocation change or container restart without the phase-specific operator gate.

### Pre-implementation lineage gate

- [ ] Create the implementation worktrees from the PR #146 manager/core lineage (`codex/universal-reconciliation-identity-repair-integration`) and paired PR #95 strategies lineage (`codex/universal-reconciliation-identity-repair-routing-integration`), not from the documentation checkout alone.
- [ ] Rebase or cherry-pick the approved design and this plan into those worktrees without replacing newer deployed reconciliation changes.
- [ ] Select and push one reviewed commit set that includes the currently local-only NT-V3 `64fe936` terminal-latch fix and the Strategies worktree through `b087979`, or explicitly supersedes them with reviewed descendants; do not build from the older GitHub PR heads by accident.
- [ ] Record manager, runner/core and strategies source revisions before the first build, then prove the post-deploy image labels and bind mounts resolve to those exact reviewed revisions.
- [ ] Stop if the deployed revisions or mount paths have changed since this audit; update the correlation matrix before implementing code.

---

## 2. Audit Basis and Runtime Provenance

The plan is based on a fresh source, runtime, database and test-system audit on 2026-10-25, plus a latest-pull-request audit on 2026-10-26.

| Surface | Audited state | Consequence for implementation |
|---|---|---|
| Running NT-V3 manager | Image revision `f16dc3d`, branch `codex/universal-reconciliation-identity-repair-integration`; Compose source `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration` | Build releases from the deployed lineage, not merely from `/home/neelesh/NT-V3` current checkout. |
| Running strategy image | NT-V3 runner revision `7de5225`; `NTV3_NT_CORE_BUILD_MODE=local` | Core behavior comes from the runner image and must be verified there. |
| Mounted strategies | `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration`, revision `b087979` | Strategy/bridge edits must be integrated into this lineage before restart. |
| Trading environment | All six active runners have `STRATEGY_MODE=demo` and demo Binance secrets mounted | The deployed fleet is the demo/test deployment; no separate staging fleet was found. |
| Active fleet | Futures S3/S4/S5/S6/S8 and Spot S11; all containers healthy at audit time | Tests and rollout must cover both pool types and all six entry paths. |
| PostgreSQL | Schema ledger through `58_reconciliation_identity_repair.sql` | New schema uses post-baseline Alembic revisions, not more `postgres/init/*.sql` files. |
| Edit checkout | `/home/neelesh/NT-V3` revision `8945acc` contains the approved design but is not deployed | Documentation may live here; deployment evidence must continue to name the image/worktree revision. |

### Latest pull-request delta — 2026-10-26

| Source | Current state | Planning consequence |
|---|---|---|
| [NT-V3 PR #146](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/146), `Integrate guarded reconciliation identity repair` | Active tested line; draft and mergeable. GitHub head is `843d686`; lint/Compose and migration checks are green. The PR body still describes an earlier review-only/NO-GO boundary, while later commits and the demo worktree record the approved demo reset/canary. | Use the code and durable evidence, not the stale PR-body deployment statement. Keep merge/live authorization separate. |
| Local PR #146 worktree | Head `64fe936`, one commit ahead of GitHub, adds atomic seeding of a missing `NOT_KILLED` terminal latch during trusted reactivation. | Preserve this fix and its tests. Accounting may add an entry block but must never weaken or bypass the latch transaction. |
| Running PR #146-derived images | Manager image is `f16dc3d`; runner/core image is `7de5225`; source worktree is newer at `64fe936`. | The demo fleet is testing a mixed, traceable commit set, not the latest worktree as one image. Each phase must rebuild and prove component revisions before interpreting results. |
| [NT-V3 PR #147](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/147) | Numerically newest PR, but older, conflicting, recovery-only and explicitly requires integration/rebase. | Do not use PR number alone to select the implementation base. PR #146 is the current integrated line; PR #147 is diagnostic history unless separately rebased. |
| [Paired Strategies PR #95](https://github.com/neelmusic11/Nautilus_Strategies/pull/95) | GitHub head `1615e151`; the mounted/tested worktree is clean at `b087979` and 38 commits ahead, principally S8 independent BTC-regime leverage and venue confirmation. | Base strategy work on the tested mounted head or its reviewed descendant. Preserve S8's fail-closed leverage confirmation, then calculate desired capital and reserve it before order/pending-entry construction and submission. |

PR #146 adds an account-pinned, generation-bound `PositionReadinessEnvelope` with exact native position identity and verified Hedge Mode metadata. It is reusable evidence for non-flat ownership and repair. Its own contract explicitly says `COMPLETE_EMPTY` is not venue-flat proof, so accounting reset must still use fresh signed Binance position and open-order responses. PR #146 also adds durable identity-repair commands, roles, audit state, UI and Playwright infrastructure; these remain a separate repair domain and are not accounting events, PnL, allocation or reservation authority.

### Current live evidence

- `nt_core_portfolio_snapshots` remained fresh but represented one shared account aggregate relabelled by each runner. Latest rows at the follow-up audit ranged from about 35 to 259 seconds old.
- Latest core rows then totalled approximately `-189.731` realized and `-3.960` unrealized across six stamped strategy rows. This changing total is further evidence of asynchronous duplication, not a valid account statement.
- `nt_core_account_snapshots` had rows for only S3/S5/S8, were about 1121 seconds old, and reported zero total/free/equity; they are unusable as wallet authority.
- `funding_adjustments=0`, `strategy_restart_drawdown_events=0`, `strategy_instrument_claims=0`, `reconciliation_identity_repairs=0`, and one terminal kill latch existed.
- Every active strategy row still stored `initial_equity=400.00000000`.
- The signed Binance evidence and loss-contributor analysis remain those captured in the approved design: Binance Futures wallet `4946.112`, current uPnL `-1.875`, epoch realized `-53.888`, with S5 the supported largest loss contributor.

---

## 3. Existing Feature Correlation Matrix

The distinction between **reuse**, **diagnostic only**, **extend**, and **replace** is mandatory. “A similarly named object exists” is not proof that the approved behavior exists.

| Approved-design need | Nautilus/core capability | NT-V3/deployed capability | Correlation and decision | Phase |
|---|---|---|---|---|
| Current Futures wallet and uPnL | Futures execution client queries `/fapi/v2/account` and emits `AccountState` | `nui/sdk/venue_binance.py::fetch_account_summary` reads the same endpoint | Reuse credential/signing and raw fields. Add an exact Decimal snapshot model using `assets[].walletBalance` for USDT; do not use runner account snapshots as authority. | 1 |
| Futures realized economics since reset | No income-ledger ingestion | No `/fapi/v1/income` support | Add overlapping, idempotent income ingestion. Headline equals `REALIZED_PNL + FUNDING_FEE + COMMISSION` within the active epoch. | 1 |
| Spot cash/inventory | Spot adapter and signed account balances exist | Spot summary prices all held assets into a marked total | Reuse raw free/locked balances, but separate USDT cash from non-USDT inventory. Marked holdings are not deployable cash. | 1–2 |
| Stable exchange event identity | `OrderFilled` carries strategy, client order, venue order, trade, position, commission, event and timestamps | Bridge already persists rich order/fill identity | Reuse as primary attribution evidence and dedupe keys. | 3 |
| Direct commission attribution | `Position` deducts settlement-currency commission; Spot base-asset commission creates `PositionAdjusted(COMMISSION)` | Bridge persists `PositionAdjusted` into `funding_adjustments` | Reuse fill commission identity, but post to the new journal. Do not infer complete fees from closed-position PnL. | 3 |
| Funding attribution | Core has `PositionAdjusted(FUNDING)` and mark-price funding-rate data | Bridge has a funding writer and unique index, but live table has zero rows; Futures `ACCOUNT_UPDATE` only emits balances | Extend with signed Binance income plus leg exposure snapshots. Existing adjustment table remains diagnostic/backward-compatible. | 2–3 |
| Per-strategy position selection | Cache APIs accept `strategy_id` for open/closed positions | Strategies use scoped cache positions and external claims | Reuse for ownership/exposure evidence. | 3 |
| Per-strategy Portfolio PnL | Portfolio `realized_pnls()` and `unrealized_pnls()` explicitly query with `strategy_id=None` | Bridge stamps those account totals with its local strategy ID; manager sums latest rows | Replace as headline/strategy source. Preserve snapshots under diagnostics only. | 1 |
| Account state projection | Core emits balance/margin state | `nt_core_account_snapshots` exists but is incomplete/stale/zero in the live DB | Diagnostic liveness only. Never baseline an epoch or authorize capital from it. | 1 |
| External-order ownership recovery | Core execution engine supports one `external_order_claims` owner per instrument | Runner derives claims from PG and migration 50 adds durable claims | Reuse as restart evidence, not as money ownership proof. Strengthen to pool/symbol/position-side claims in the accounting book. | 3 |
| PR #146 position-readiness proof | Account-pinned request, generation, verified mode metadata, native report provenance and exact position identity | Identity-repair observation/executor persists and verifies exact manager/NT/account/instrument/side/order identities | Reuse its correlation vocabulary and non-flat native proof. Never treat `COMPLETE_EMPTY` as flat proof and never treat a repair candidate as financial ownership. | 2–4 |
| PR #146 identity-repair ledger/UI | Core/manager/SDK/PG workflow is durable, least-privilege, default-off and operator reviewed | Migration 58 and Playwright operator flows exist | Preserve as an independent safety system. New accounting roles/tables/functions are post-58 and cannot mutate or consume repair audit rows. | all |
| Same-side shared-symbol handling | Binance Hedge Mode distinguishes LONG/SHORT but aggregates same-side account positions | Bridge closes an older duplicate owner and only applies venue uPnL when one row exactly matches the aggregate | Replace “newest owner wins” with a pre-entry exclusive claim. Existing behavior demonstrates why shared same-side lots cannot be enabled initially. | 3–4 |
| Exit-only fail-safe | Risk engine has `ACTIVE`, `REDUCING`, `HALTED`; shared circuit breaker can request `REDUCING` | Existing safety-tag/reduce-only lanes preserve protective exits | Reuse as a secondary containment state. It is not the primary capital gate because net-position logic is insufficient by itself for all Hedge Mode cases. | 4 |
| Local notional/rate controls | Risk engine has max notional and throttles | Live/demo configs vary; these are local to each process | Preserve as independent upper bounds after central authorization. They do not prevent cross-runner over-allocation. | 4–5 |
| Durable reset epoch | None | None; restart drawdown baseline records first post-restart equity only | Add accounting epochs. Keep restart drawdown events as a separate risk control. | 1–2 |
| Immutable economic ledger | Position events are replayable locally | `live_trades`, closed-position ledger, equity snapshots and order events exist but are projections/journals with different semantics | Add raw venue events and balanced postings. Use existing tables as evidence and migration inputs, not as the new ledger. | 2 |
| Rolling strategy wallet | No cross-process capital allocator | No common wallet. Strategies use fixed config, local tallies, current marks or daily PG PnL depending on strategy | Add rebuildable strategy capital accounts from attributed postings. | 3 |
| Atomic capital reservation | No account-wide cross-process reservation | Absent | Add PostgreSQL row-lock functions and idempotent reservation lifecycle. | 4 |
| Reconciliation block | Execution reconciliation exists | Open-order reconciliation every 300 seconds, identity repair, and warning-only accounting drift exist | Reuse operational/audit patterns. Add account-to-ledger reconciliation with a 0.001 USDT hard entry gate. | 2–4 |
| Explicit reset safety | Execution reports can prove positions/orders | No accounting reset workflow | Reuse signed venue state and open-order/position reports for a flat/no-pending precondition. Baseline always comes from Binance at reset time. | 2 |
| Local risk day | Core timestamps are UTC | Runner daily services and Telegram use UTC; SQL/report paths include hard-coded `Asia/Dubai` | Add one persisted IANA timezone and one shared UTC-boundary calculation. | 2 and 5 |
| Operator safety latches | Risk state, pause, terminal latch, audit log and command lifecycle exist | Terminal latch is active and restart flow is guarded | Preserve. Accounting health may add an entry block but must not rewrite or bypass these controls. | all |
| S8 independent regime leverage | Core supports account-symbol leverage; no capital coordinator | Tested mounted Strategies head confirms current S8 target leverage against Binance immediately before entry and blocks on stale/unconfirmed state | Binance leverage is account-symbol scoped, so authorize a provisional symbol-risk configuration lease before any venue mutation. Reject mutation while another strategy owns exposure/order on either side; reserve worst-case margin, confirm the venue setting, then atomically adjust/commit the entry reservation before order creation. | 4–5 |
| NUI/Telegram distribution | Message bus/SSE and standard APIs exist | Capital summary, PnL graph, strategy profit routes and Telegram each calculate independently | Replace with one account/strategy accounting read model; leave diagnostics clearly labelled. | 1, 3, 5 |
| Three-decimal accounting | Core Money has instrument/currency precision | PG operational columns are NUMERIC but current display/domain code frequently converts to float | New accounting code is Decimal-only; quantize strategy postings to 0.001 and retain the exact full-precision remainder in HOUSE/ROUNDING. | 2 |

### Features that look reusable but are not the approved solution

1. `strategy_capital_pnl_summary(...)` is installed but still starts from fixed `strategies.initial_equity`, reads all historical matching `live_trades`, and embeds `Asia/Dubai`. The active manager/relay does not consume it.
2. Commit `090ad67` on the separate NT-V3 PnL-integrity branch improves display verification but is not in the deployed manager lineage.
3. Commit `cb8b6be` on the separate strategies branch adds `strategy_capital.py`, but no live strategy calls it; it still starts from fixed `initial_equity` and lacks account epochs, HOUSE, funding/cash-flow completeness and atomic reservations.
4. `strategy_restart_drawdown_events` is a restart-risk baseline, not an accounting reset or wallet opening balance.
5. `funding_adjustments` has a writer but no live upstream Futures funding events. Schema presence is not data coverage.

---

## 4. Data Cadence and Freshness Contract

This feature is event/accounting driven, not candle-cadence driven.

| Data | Current cadence | Required consumer cadence | Phase contract |
|---|---|---|---|
| Order/fill events | User stream/event driven | Persist before/with strategy state transition | Phase 3 idempotent intent/fill ingestion. |
| Binance account wallet/uPnL | Connect-time AccountState plus on-demand signed helper; deployed core account rows can be stale | Display target ≤5 s; reservation freshness ceiling configurable, initially 15 s | Phase 1 coordinator polls and stores source/event/fetch timestamps. |
| Binance income | Not ingested | Overlap poll after fills and periodically; no missed settlement/funding event | Phase 1 uses cursor/watermark plus overlap and unique venue identity. |
| Open-order reconciliation | Manager every 300 s | Useful operational check, too slow for entry authorization | Keep 300 s loop; reservations use their own ≤15 s account snapshot and transactional state. |
| Strategy bridge portfolio snapshots | Roughly every few minutes and independently skewed | Diagnostics only | Never gate or size from these rows. |
| NUI full fetch | Approximately every 30 s; uPnL SSE can be 1 Hz | Account cards show source age and reject silent fallback | Phase 1 read model; SSE may refresh from stored snapshots without recomputing PnL in JS. |
| Daily boundary | Mixed UTC/hard-coded Dubai | One deployment-local IANA calendar | Phase 2 persists boundary/baseline; Phase 5 moves all decision consumers. |

If the coordinator misses its freshness SLA, the display must show stale/unknown and Phase 4 must reject new/increasing exposure. A stale value must never silently appear as a current zero.

---

## 5. Test-System Audit and Required Test Lane

The current test system is useful but cannot be treated as one clean release gate:

- NT-V3 contains 197 Python test files. Host collection found 2059 tests but stopped on two migration-suite import errors (`shared` not on the test path).
- The relevant NT-V3 accounting/reconciliation subset passed **100 tests**.
- Nautilus_Strategies contains 159 Python test files. Host collection found 1966 tests but stopped on seven errors: S8 package-name collisions, an archived `ab_test.py` collision, and the host-installed Nautilus package lacking the deployed identity-repair extension.
- The relevant strategies subset passed **99 tests** with one stale source-string assertion in `strategies/shared/tests/test_daily_kill.py`; the implementation uses the NUMERIC-primary expression while the assertion still expects the older literal.
- The vendored Nautilus core suite cannot collect directly on the host because compiled extension modules are absent. Core tests must run in the built runner/core environment.
- GitHub CI runs only a narrow static migration subset. It does not gate the full manager, strategy, core or accounting behavior.
- PR #146 comments record earlier focused gates of 337 paired Strategies/Core tests, 245 compiled Core tests, 260 feature/static tests and 14 Playwright flows, but those counts predate the current local heads. GitHub checks cover only the pushed `843d686` PR head; local NT-V3 `64fe936` and the 38 local Strategies commits through `b087979` require a fresh combined gate.
- The 2026-10-26 plan audit ran focused checks directly at those local heads: 131 terminal-latch/identity-repair observation/executor tests passed on NT-V3 `64fe936`, and 212 S8 regime tracker/leverage/integration plus shared futures-risk tests passed on Strategies `b087979`. These focused passes do not replace a full combined release gate.
- Current Playwright coverage and `tests/ui/playwright.config.js::testMatch` are specific to identity repair. There is no PnL/accounting UI flow, so the config must be extended without dropping the repair flows.
- The active Binance demo fleet is the available deployed test environment. There is no separately identified staging stack.

### Dedicated accounting release lane

Phase 1 must establish a focused lane instead of blocking on unrelated historical collection defects:

- NT-V3 accounting tests live under `tests/accounting/`.
- Strategy integration tests live under `tests/accounting/` plus per-strategy entry-path tests.
- Core contract tests run inside the runner build using the vendored core.
- UI accounting tests live under `tests/ui/accounting_*.spec.js` with a disposable PG-backed fixture.
- `.github/workflows/ci.yml` gains an `accounting-contract` job that runs on every phase branch.
- `scripts/test-accounting-release.sh` runs the same test list locally/containerized and writes a revision-labelled evidence file under `docs/sys_docs/_forensics/accounting/<phase>/`.
- Every phase reruns the PR #146 position-readiness/identity-repair/terminal-latch regression set and the current S8 regime-leverage entry tests. Accounting success cannot hide a regression in those pre-existing safety gates.
- Each phase records the pre-existing non-accounting suite failures separately. No new collection/test regression is accepted.

For all NUI work, follow `/home/neelesh/.codex/skills/ui-designer/assets/playwright-verification.md`: clicks require before/after screenshots, other actions require an after screenshot, and failures require an error frame.

---

## 6. Five-Phase Release Map

```mermaid
flowchart LR
    P1["1. Binance account truth\nobserve + display"] --> P2["2. Ledger, reset, timezone\nand exact account tie-out"]
    P2 --> P3["3. Strategy attribution\nand wallets in shadow"]
    P3 --> P4["4. Atomic reservations\nand entry enforcement"]
    P4 --> P5["5. Dynamic compounding\nand fleet cutover"]
```

| Phase | Production behavior changed | Explicitly unchanged | Deployable outcome |
|---|---|---|---|
| 1 | Account wallet/realized/uPnL display source | Strategy PnL, sizing and order authorization | Correct current Binance headline with freshness/source; legacy strategy figures clearly marked non-authoritative. |
| 2 | Account journal, reconciliation, explicit reset, persisted timezone | Strategy attribution/sizing | Exact account/House book and safe reset/restart lifecycle. |
| 3 | Strategy ownership, approved allocation and wallet reporting in shadow | Entry authorization and sizing | Reconciled per-strategy contribution/wallet view initialized from the Binance-derived pool baseline without changing trades. |
| 4 | New/increasing entries require atomic reservations; existing sizing formulas receive a frozen Binance-derived allocation basis | PnL does not yet compound into sizing | Cross-runner double allocation prevented without any live/demo read of `initial_equity`; exits remain available. |
| 5 | Live/demo sizing compounds the established rolling realized wallets | Backtest fixed-capital behavior | Dynamic compounding, common local risk day, one read model across NUI/Telegram. |

---

## Phase 1 — Binance Account Truth and Display Containment

**Release objective:** Correct the misleading account headline and establish a read-only accounting coordinator. This phase changes no strategy wallet, sizing or order path.

**Feature mode:** `ACCOUNTING_MODE=off|observe|display`; default `off` until the coordinator has backfilled and passed comparison gates.

### Task 1.1 — Establish the accounting test lane

**Files:**

- Create `tests/accounting/conftest.py`
- Create `tests/accounting/test_release_lane.py`
- Create `scripts/test-accounting-release.sh`
- Modify `.github/workflows/ci.yml`
- Modify `tests/ui/playwright.config.js`
- Create `docs/sys_docs/runbooks/accounting-release-evidence.md`

**Steps:**

- [ ] **Step 1:** Write a failing contract test that proves the lane can run manager, schema and SDK tests without collecting unrelated migration/vendor trees.
- [ ] **Step 2:** Add the containerized core-test command using the same local-core build mode as the demo runners.
- [ ] **Step 3:** Pin the current relevant baseline: NT-V3 100 passing; strategies 99 passing plus the known stale assertion; record full-suite collection failures as existing debt.
- [ ] **Step 4:** Fix only the stale NUMERIC-primary assertion when its owning strategies change is integrated; do not weaken the production SQL.
- [ ] **Step 5:** Add CI and local commands; verify failure propagation and evidence revision stamping.

### Task 1.2 — Add Decimal signed Binance sources

**Files:**

- Modify `nui/sdk/venue_binance.py`
- Create `nui/sdk/accounting_types.py`
- Create `tests/accounting/test_binance_account_source.py`
- Create `tests/accounting/test_binance_income_source.py`

**Steps:**

- [ ] **Step 1:** Test exact parsing of Futures `assets[].walletBalance`, `totalMarginBalance`, `totalUnrealizedProfit`, `availableBalance`, position mode and source timestamps without float conversion.
- [ ] **Step 2:** Add paginated `/fapi/v1/income` reads for all income types with start/end overlap and stable venue identity.
- [ ] **Step 3:** Add Spot USDT free/locked and raw non-USDT inventory reads; do not mark non-USDT assets as deployable cash.
- [ ] **Step 4:** Return typed Decimal/string values to callers. Keep the old telemetry helper backward-compatible during this phase.
- [ ] **Step 5:** Add rate-limit, timeout, partial-page and duplicate-page tests.

### Task 1.3 — Add observation schema through Alembic

**Files:**

- Create `alembic/versions/011_accounting_observation.py`
- Create `tests/accounting/test_011_accounting_observation.py`
- Modify `tests/test_initdb_bootstrap_invariants.py` only if its post-baseline assertions require the new Alembic head

**Schema responsibilities:**

- `accounting_pools`
- `accounting_epochs`
- `venue_account_snapshots`
- `venue_account_events`
- `accounting_ingestion_watermarks`

**Steps:**

- [ ] **Step 1:** Test pool separation, one active epoch per pool, immutable baseline/source fields and unique venue event identity.
- [ ] **Step 2:** Store exchange event time, fetch time, raw payload hash, account mode and reconstruction status.
- [ ] **Step 3:** Seed no fixed amount. The approved current Futures epoch begins at `2026-10-22 19:11:53 UTC` as `RECONSTRUCTING`; its account baseline remains evidence-derived.
- [ ] **Step 4:** Grant the coordinator only required DML and manager/relay read access. Strategy runners get no raw-event mutation rights.
- [ ] **Step 5:** Test upgrade, downgrade on an empty fixture, and forward rollback with populated append-only rows. Operational rollback must retain data.

### Task 1.4 — Add the single-writer observation coordinator

**Files:**

- Create `ops/accounting-coordinator/Dockerfile`
- Create `ops/accounting-coordinator/requirements.txt`
- Create `ops/accounting-coordinator/main.py`
- Create `ops/accounting-coordinator/repository.py`
- Create `ops/accounting-coordinator/binance_source.py`
- Create `tests/accounting/test_observation_coordinator.py`
- Modify `docker-compose.yml`
- Modify `.env.example`
- Modify `scripts/preflight.sh`
- Modify `scripts/setup-host-dirs.sh`
- Modify `scripts/init-secrets.sh`
- Modify `scripts/provision-db-credentials.sh`

**Steps:**

- [ ] **Step 1:** Test PostgreSQL advisory-lock leader election and a second coordinator remaining passive.
- [ ] **Step 2:** Poll account snapshots at a five-second target and income with an overlap window; deduplicate before advancing the watermark.
- [ ] **Step 3:** Persist source timestamp, fetch timestamp and coordinator revision on every observation.
- [ ] **Step 4:** Verify Futures Single-Asset Mode. Mark the pool ineligible for activation when the mode or USDT asset row is unprovable.
- [ ] **Step 5:** Expose health containing leader state, last successful account read, last income watermark, lag and current epoch.
- [ ] **Step 6:** Provision a dedicated coordinator DB login/DSN through the existing credential-provisioning and secret-generation scripts; do not reuse the manager superuser DSN.
- [ ] **Step 7:** Add Compose healthcheck and least-privilege DSN secret. A coordinator failure must not stop manager/exits; it must produce stale state for future reservation enforcement.

### Task 1.5 — Replace only the account headline read path

**Files:**

- Create `nui/manager/routers/accounting.py`
- Modify `nui/manager/manager.py`
- Modify `nui/manager/static/v3/data/nt_data.js`
- Modify `nui/manager/static/v3/components/v3_app.jsx`
- Rebuild `nui/manager/static/v3/dist/v3_app.js`
- Modify `ops/telegram-relay/queries.py`
- Modify `ops/telegram-relay/bot_handler.py`
- Create `tests/accounting/test_accounting_account_api.py`
- Create `tests/ui/accounting_headline_manager.spec.js`
- Create `tests/ui/accounting_fixture_server.py`

**API contract:**

- `GET /api/v1/accounting/pools`
- `GET /api/v1/accounting/pools/{pool_id}/account`
- Fields include source, epoch, status, wallet, margin, available, realized, unrealized, event time, fetch time, age and reconstruction flag.

**Steps:**

- [ ] **Step 1:** Write failing API tests for fresh, stale, reconstructing, missing and mode-invalid states.
- [ ] **Step 2:** Compute Futures headline realized strictly from epoch-filtered income event types; commission remains signed.
- [ ] **Step 3:** Change account headline cards and Telegram account summary to this API/read model. Never silently fall back to summed core strategy snapshots.
- [ ] **Step 4:** Label legacy strategy rows `legacy journal estimate — not account authority` until Phase 3.
- [ ] **Step 5:** Preserve `nt_core_*` endpoints under diagnostics/accounting drift.
- [ ] **Step 6:** Run Playwright with the mandated screenshot chain for fresh/stale/missing data.

### Phase 1 release gate

- [ ] Shadow-ingest at least one full funding interval or 24 hours, whichever is longer.
- [ ] Run `./scripts/test-accounting-release.sh phase1`; expect exit `0`, a revision-labelled evidence file and no collection outside the declared lane.
- [ ] Run `pytest -q tests/accounting -k 'account or income or observation'`; expect all selected tests to pass.
- [ ] Run `npx playwright test --config tests/ui/playwright.config.js tests/ui/accounting_headline_manager.spec.js`; expect fresh/stale/missing flows and the mandated screenshots to pass.
- [ ] Prove pagination is exhausted without gaps from `2026-10-22 19:11:53 UTC` through the displayed watermark for every required Futures income type; a 24-hour soak alone is not historical-completeness evidence.
- [ ] Direct signed Binance comparison matches wallet/uPnL exactly at the same event time and income dedupe remains stable across coordinator restarts.
- [ ] Confirm no strategy source file or YAML sizing field changed.
- [ ] Switch `observe → display`; verify NUI and Telegram show the same source/epoch/timestamps.
- [ ] Roll back by setting `ACCOUNTING_MODE=observe` or `off` and restoring legacy UI visibility with an explicit non-authoritative warning. Do not delete observations.

**Phase 1 documentation:** Update `docs/sys_docs/ARCHITECTURE.md`, `docs/USER_GUIDE.md`, `docs/TROUBLESHOOTING.md`, and create `docs/sys_docs/runbooks/accounting-coordinator.md`.

---

## Phase 2 — Append-Only Ledger, Exact Reconciliation and Reset Lifecycle

**Release objective:** Turn observations into a balanced account/House book, implement explicit Binance-derived resets, and persist the deployment-local risk calendar. Strategy attribution remains out of scope.

**Feature mode:** `ACCOUNTING_LEDGER_MODE=shadow|active`; begin `shadow`.

### Task 2.1 — Add journal and reconciliation schema

**Files:**

- Create `alembic/versions/012_accounting_journal.py`
- Create `tests/accounting/test_012_accounting_journal.py`

**Schema responsibilities:**

- `accounting_journal_events`
- `accounting_postings`
- `accounting_cash_movements`
- `account_reconciliation_runs`
- `accounting_daily_baselines`
- `accounting_settings`

**Steps:**

- [ ] **Step 1:** Test append-only triggers, balanced event postings, compensation rather than mutation, and idempotent source-event posting.
- [ ] **Step 2:** Store venue events and account postings at full source precision. Quantize only strategy-owned postings to 0.001 and post their exact, unquantized residual to `HOUSE/ROUNDING`; never quantize the residual away.
- [ ] **Step 3:** Enforce separate pool/currency/asset domains. Never net Spot inventory into Futures collateral.
- [ ] **Step 4:** Add reconciliation status vocabulary: `RECONSTRUCTING`, `HEALTHY`, `STALE`, `BROKEN`, `BLOCKED_EXTERNAL`.
- [ ] **Step 5:** Grant projection reads broadly but journal writes only through coordinator-owned functions/role.

### Task 2.2 — Implement account and HOUSE posting rules

**Files:**

- Create `ops/accounting-coordinator/ledger.py`
- Create `ops/accounting-coordinator/reconciliation.py`
- Create `ops/accounting-coordinator/calendar.py`
- Extend `nui/sdk/venue_binance.py`
- Create `tests/accounting/test_futures_ledger.py`
- Create `tests/accounting/test_spot_ledger.py`
- Create `tests/accounting/test_binance_cashflow_sources.py`
- Create `tests/accounting/test_rounding_and_compensation.py`

**Steps:**

- [ ] **Step 1:** Add signed, paginated source adapters and fixtures for Spot trade history plus Binance deposits, withdrawals and internal transfers. Overlap/deduplicate these sources exactly like Futures income.
- [ ] **Step 2:** Post each Futures realized, commission and funding source event exactly once with its original sign; until Phase 3 proves an owner, its internal ownership leg remains in `HOUSE/UNATTRIBUTED`.
- [ ] **Step 3:** Classify deposits, withdrawals, internal transfers and other income types as capital movement or explicit unattributed economics; never silently call them trading PnL.
- [ ] **Step 4:** Implement Spot weighted-average cost basis, USDT cash postings and asset-denominated inventory/fees from signed trade history. Core fills may corroborate but cannot conceal external/manual trades.
- [ ] **Step 5:** Rebuild projections from zero and compare byte-for-byte/Decimal-for-Decimal with incrementally maintained projections.
- [ ] **Step 6:** Implement the account conservation equations and block at any unexplained difference `>=0.001 USDT`.

### Task 2.3 — Implement explicit reset and restart semantics

**Files:**

- Extend `nui/manager/routers/accounting.py`
- Create `nui/manager/accounting_admin.py`
- Create `tests/accounting/test_accounting_reset_api.py`
- Create `tests/accounting/test_restart_same_epoch.py`
- Modify `nui/manager/static/v3/components/v3_app.jsx`
- Rebuild `nui/manager/static/v3/dist/v3_app.js`

**API contract:**

- `POST /api/v1/accounting/pools/{pool_id}/reset/preview`
- `POST /api/v1/accounting/pools/{pool_id}/reset`
- `GET /api/v1/accounting/pools/{pool_id}/reconciliation`

**Steps:**

- [ ] **Step 1:** Test rejection unless fresh signed Binance position and open-order responses prove flat/orderless for that pool. PR #146 native readiness may corroborate non-flat identity, but `COMPLETE_EMPTY` alone must never prove flat.
- [ ] **Step 2:** Preview returns the exact current Binance baseline, mode, inventory, proposed opening HOUSE amount and preconditions; it performs no mutation.
- [ ] **Step 3:** Reset requires a short-lived preview token, operator confirmation and audit identity. Re-fetch Binance before epoch creation; reject drift from the preview beyond tolerance. After creating the candidate epoch, take a final signed account/position/order snapshot and reconcile it before changing the epoch to active; abort/compensate and keep entries blocked on any mismatch.
- [ ] **Step 4:** Futures baseline is the current USDT `assets[].walletBalance`, never config. Spot baseline is current USDT free+locked with other assets booked to HOUSE inventory.
- [ ] **Step 5:** Normal process/container restart reacquires the advisory lock, resumes the same epoch and replays overlap windows. It never creates a new epoch.
- [ ] **Step 6:** Keep the current reconstructed epoch blocked from capital activation until the full tie-out passes.

### Task 2.4 — Persist the deployment-local risk timezone

**Files:**

- Modify `.env.example`
- Modify `installer/install.sh`, `installer/linux-debian.sh`, `installer/linux-fedora.sh`, `installer/macos.sh`, and `installer/windows.ps1`
- Modify `scripts/preflight.sh`
- Create `nui/sdk/risk_calendar.py`
- Create `tests/accounting/test_risk_calendar.py`
- Modify `ops/accounting-coordinator/calendar.py`

**Steps:**

- [ ] **Step 1:** Detect the server IANA timezone during setup and require confirmation/override as `RISK_TIMEZONE`.
- [ ] **Step 2:** Persist the confirmed setting in `accounting_settings`; environment mismatch becomes a warning, not an implicit day change.
- [ ] **Step 3:** Test UTC, Asia/Dubai and DST 23/25-hour days using `[local midnight, next local midnight)` converted to UTC.
- [ ] **Step 4:** Persist daily baselines from journal state. Do not yet switch every strategy kill decision; that happens in Phase 5.

### Phase 2 release gate

- [ ] Replay the approved cutoff into `RECONSTRUCTING` and prove repeatable/idempotent results.
- [ ] Run `./scripts/test-accounting-release.sh phase2`; expect exit `0` with schema, ledger, reset, calendar and rebuild evidence.
- [ ] Run `pytest -q tests/accounting -k 'journal or ledger or reset or restart or calendar or reconciliation'`; expect all selected tests to pass.
- [ ] Futures wallet and margin equations tie within `<0.001 USDT`; Spot USDT and each non-USDT asset quantity tie exactly at exchange precision.
- [ ] Force coordinator crash/restart during every page boundary and prove no new epoch, duplicate posting or lost event.
- [ ] Exercise reset preview on demo. Execute a real demo reset only with separate operator authorization and while flat/orderless.
- [ ] Roll back by setting ledger mode to `shadow`; retain journal and epoch rows. The Phase 1 Binance headline remains available.

**Phase 2 documentation:** Create `docs/sys_docs/runbooks/accounting-reset.md`, `docs/sys_docs/runbooks/accounting-reconciliation.md`, and document timezone setup/migration in Quickstart and User Guide.

---

## Phase 3 — Strategy Attribution and Rolling Wallets in Shadow Mode

**Release objective:** Produce rebuildable per-strategy wallets and contribution ranking, including direct fees and signed-leg funding, without changing whether or how much any strategy trades.

**Feature mode:** `STRATEGY_ACCOUNTING_MODE=off|shadow|display`; no entry blocking in this phase except existing safety controls.

**Activation prerequisite:** Before wallet display is declared complete, the operator supplies allocation percentages for every active strategy in each pool. Futures and Spot totals must each be `<=100%`; any remainder stays `HOUSE/RESERVE`. Phase 3 code may deploy in shadow with allocations missing, but Phase 4 enforcement may not start.

### Task 3.1 — Add allocation, ownership, intent, lot and wallet contracts

**Files:**

- Create `alembic/versions/013_strategy_accounting.py`
- Create `tests/accounting/test_013_strategy_accounting.py`
- Modify `.env.example`, `docs/QUICKSTART.md`, `docs/USER_GUIDE.md`
- Extend `scripts/preflight.sh`
- Create `tests/accounting/test_fleet_allocation_config.py`
- Modify the six active strategy YAMLs and corresponding config classes
- Modify `strategies/CANONICAL_CONFIG_SUPERSET.yaml`
- Modify `strategies/run.py`
- Extend YAML/dataclass validation tests

**Schema responsibilities:**

- `strategy_order_intents`
- `strategy_position_claims`
- `strategy_inventory_lots`
- `strategy_capital_allocations`
- `strategy_capital_accounts`
- strategy/House ownership fields on journal projections where needed

**Configuration:**

```yaml
capital:
  pool: binance_usdtm_futures
  allocation_pct: null
  compounding: realized_only
  safety_buffer_pct: 0.00
  sizing_basis: realized_wallet
```

**Steps:**

- [ ] **Step 1:** Test immutable intent identity from pool, strategy, client order ID and request ID.
- [ ] **Step 2:** Enforce one active same-side claim per `(pool, instrument, position_side)` while allowing the opposite side.
- [ ] **Step 3:** Add explicit `HOUSE/UNATTRIBUTED`, `HOUSE/RESERVE`, `HOUSE/ROUNDING`, and `HOUSE/UNALLOCATED_ASSETS` accounts.
- [ ] **Step 4:** Make wallet projections rebuildable from postings; projections are caches, not new accounting truth.
- [ ] **Step 5:** Accept nullable allocations while Phase 3 is shadow-only, but reject missing, negative or over-100 pool allocations before Phase 3 display activation and before any Phase 4 enforcement.
- [ ] **Step 6:** Create each opening allocation only through an audited, zero-sum transfer from `HOUSE/RESERVE`, calculated from `epoch.baseline_wallet * allocation_pct`; never use `initial_equity` as live/demo capital authority.
- [ ] **Step 7:** Treat a mid-epoch percentage change as a proposed capital transfer with operator identity and effective time; never rewrite opening allocation or past PnL. Retain `initial_equity` only for backtests/simulations.
- [ ] **Step 8:** Project `frozen_allocated_budget = opening_allocation + approved_capital_transfers` separately from the rolling realized wallet. It excludes PnL and uPnL and is the only live/demo non-compounding basis permitted during Phase 4 or a Phase 5 rollback.

### Task 3.2 — Register every strategy entry intent before submission

**NT-V3 files:**

- Create `nui/sdk/strategy_accounting.py`
- Create `tests/accounting/test_strategy_accounting_client.py`

**Nautilus_Strategies files:**

- Create `strategies/shared/strategy_accounting.py`
- Modify `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py::_open_position`
- Modify `strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py::_open_position`
- Modify `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py::_open_position`
- Modify `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py::_submit_entry`
- Modify `strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py::_open_position`
- Modify `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py::_open_position`
- Create/extend per-strategy tests proving intent registration precedes `submit_order`

**Steps:**

- [ ] **Step 1:** Record desired quantity/notional, leverage, margin mode, position side, price evidence and client order ID before submit.
- [ ] **Step 2:** Shadow mode never changes the quantity and never rejects an entry solely because accounting is unavailable; it logs a comparison failure for Phase 4 readiness.
- [ ] **Step 3:** Reuse existing pending-entry metadata and fill lifecycle; do not create a parallel order state machine.
- [ ] **Step 4:** Keep exits/reductions outside entry intent authorization while still recording their fills for PnL.
- [ ] **Step 5:** Preserve PR #146/paired-PR behavior. For S8 specifically, run current regime/leverage proof first, calculate desired budget, record the shadow intent before pending-entry registration/submit, and prove failed leverage confirmation creates neither intent nor pending entry.
- [ ] **Step 6:** Add a shadow-only capital-basis adapter that feeds `frozen_allocated_budget` into each existing strategy formula shape and compares it with the current result. It does not change submitted quantity in Phase 3, but it proves all six live/demo paths can stop reading `initial_equity` in Phase 4.

### Task 3.3 — Attribute fills, fees, realized PnL and funding

**Files:**

- Extend `strategies/shared/nui_bridge_actor.py`
- Extend `ops/accounting-coordinator/ledger.py`
- Create `ops/accounting-coordinator/attribution.py`
- Create `tests/accounting/test_fill_attribution.py`
- Create `tests/accounting/test_funding_attribution.py`
- Create `tests/accounting/test_external_activity.py`
- Extend `tests/test_p2_02a_funding_adjustments_idempotent.py`

**Steps:**

- [ ] **Step 1:** Correlate intent → client order → venue order → trade/fill → position/side using exact identities. Never assign on symbol/time proximity alone.
- [ ] **Step 2:** Reclassify Phase 2 economics from `HOUSE/UNATTRIBUTED` to the proven strategy owner using append-only, zero-net postings linked to the original venue event. Never create a second pool-level realized/fee/funding event.
- [ ] **Step 3:** Reclassify commission directly to the fill owner. Convert non-USDT fee assets using contemporaneous venue price evidence; otherwise leave them in HOUSE/UNATTRIBUTED and block exact activation.
- [ ] **Step 4:** Snapshot LONG/SHORT exposure at funding time and calculate signed expected funding. Reconcile its strategy postings to the one existing Binance income event; keep the exact sub-0.001 residual at full precision in HOUSE/ROUNDING.
- [ ] **Step 5:** Test that every venue event changes pool economics exactly once before and after attribution: HOUSE decreases by the same signed amount assigned to strategies, and the pool total remains byte-for-byte/Decimal-for-Decimal unchanged.
- [ ] **Step 6:** Put external/manual/unprovable activity in HOUSE/UNATTRIBUTED and mark the pool blocked for later Phase 4 entry authorization.
- [ ] **Step 7:** Replace after-the-fact `cross_strategy_duplicate_owner` as the normal ownership policy with pre-entry claim evidence. Keep the old reconciliation label only for historical/repair cases.

### Task 3.4 — Publish strategy wallets and loss contribution

**Files:**

- Extend `nui/manager/routers/accounting.py`
- Modify `nui/manager/static/v3/data/nt_data.js`
- Modify `nui/manager/static/v3/components/v3_app.jsx`
- Rebuild `nui/manager/static/v3/dist/v3_app.js`
- Modify `ops/telegram-relay/queries.py`
- Modify `ops/telegram-relay/bot_handler.py`
- Create `tests/accounting/test_strategy_wallet_api.py`
- Create `tests/ui/accounting_strategy_wallets_manager.spec.js`

**API contract:**

- `GET /api/v1/accounting/pools/{pool_id}/strategies`
- `GET /api/v1/accounting/strategies/{strategy_id}`
- Values include opening allocation, transfers, trade realized, fee, funding, correction, realized wallet, uPnL, marked equity, deployed capital, unattributed/rounding status and contribution rank.

**Steps:**

- [ ] **Step 1:** Display account truth separately from strategy allocation truth.
- [ ] **Step 2:** Rank “loss contribution” from the strategy ledger and show the selected epoch. Do not mix Spot and Futures rankings without an explicit consolidated label.
- [ ] **Step 3:** Continue to show the legacy live-trades/core comparison under diagnostics only.
- [ ] **Step 4:** Require NUI and Telegram to consume the same read model and coverage/status vocabulary.

### Task 3.5 — Upgrade future clean resets to create allocations atomically

**Files:**

- Extend `nui/manager/accounting_admin.py`
- Extend `nui/manager/routers/accounting.py`
- Extend `ops/accounting-coordinator/ledger.py`
- Extend `tests/accounting/test_accounting_reset_api.py`
- Create `tests/accounting/test_reset_allocations_atomic.py`

**Steps:**

- [ ] **Step 1:** Keep the current reconstructed epoch migration as an audited zero-sum allocation transfer after its baseline is proven; label that one-time path explicitly.
- [ ] **Step 2:** Once Phase 3 allocation support is active, include the versioned percentages and configuration hash in every reset preview/token and revalidate pool totals during execution.
- [ ] **Step 3:** In the same database activation transaction, create the new Binance-derived epoch, opening strategy allocations, `HOUSE/RESERVE` remainder and non-USDT HOUSE inventory after the final signed venue tie-out. Expose none of them as active before all rows and invariants succeed.
- [ ] **Step 4:** Abort the candidate epoch and keep entries blocked on missing/changed percentages, a total above 100%, final venue drift, posting imbalance or any allocation insert failure. Never leave an active epoch with uninitialized strategy wallets.
- [ ] **Step 5:** Test transaction rollback at every allocation insert boundary and prove a retry creates one epoch and one allocation set.

### Phase 3 release gate

- [ ] Shadow every entry and fill for at least 24 hours and one funding event.
- [ ] Run `./scripts/test-accounting-release.sh phase3`; expect exit `0` with attribution, wallet rebuild and cross-surface parity evidence.
- [ ] Run `pytest -q tests/accounting -k 'strategy or attribution or funding or external_activity or wallet'`; expect all selected tests to pass.
- [ ] Apply the operator-approved percentages through the audited allocation action; prove totals are `<=100%`, the remainder is `HOUSE/RESERVE`, and no fixed 400/5000-style baseline is read.
- [ ] Run the future-reset integration test and prove a fresh epoch plus all strategy/HOUSE openings become active atomically from the newly captured Binance wallet.
- [ ] Sum strategy three-decimal postings plus full-precision HOUSE/ROUNDING and all other HOUSE accounts exactly to the pool ledger.
- [ ] Prove each venue economic event affects the pool total once after strategy reclassification.
- [ ] Rebuild produces identical wallets/ranks; S5 remains or changes as the largest loss contributor only according to recorded attributed evidence.
- [ ] Detect any same-side collision before the next entry and make it visible, while Phase 3 still makes no reservation-safety claim.
- [ ] Roll back by setting strategy mode to `shadow` or `off`; retain intents/postings and keep Phase 2 account accounting active.

**Phase 3 documentation:** Create `docs/sys_docs/runbooks/strategy-attribution.md` and update each live strategy architecture document with its entry-intent hook.

---

## Phase 4 — Atomic Capital Reservations and Fail-Closed Entry Enforcement

**Release objective:** Prevent strategies from consuming each other’s wallets or the same physical Binance collateral. Preserve each strategy's sizing formula, but feed it the frozen audited allocation basis instead of live/demo `initial_equity`; realized PnL does not compound until Phase 5.

**Feature mode:** `CAPITAL_RESERVATION_MODE=observe|enforce`; enforcement is pool-wide only after all active entry paths are integrated.

**Hard prerequisite:** Every active strategy has an operator-approved allocation, an initialized Binance-derived capital account, healthy Phase 3 attribution and no unresolved `HOUSE/UNATTRIBUTED` block. Phase 4 never substitutes `initial_equity` for a missing wallet.

### Task 4.1 — Add reservation schema and transactional functions

**Files:**

- Create `alembic/versions/014_capital_reservations.py`
- Create `tests/accounting/test_014_capital_reservations.py`
- Create `tests/accounting/test_reservation_concurrency_pg.py`

**Schema/functions:**

- `capital_reservations`
- `symbol_risk_configuration_leases`
- `reservation_asset`, native `held_quantity`, native `committed_quantity`, and separately timestamped USDT risk valuation fields
- `reserve_strategy_capital(...)`
- `authorize_symbol_risk_configuration(...)`
- `commit_symbol_risk_configuration(...)`
- `release_symbol_risk_configuration(...)`
- `commit_strategy_reservation(...)`
- `consume_strategy_reservation(...)`
- `release_strategy_reservation(...)`
- `expire_strategy_reservations(...)`

**Steps:**

- [ ] **Step 1:** Row-lock strategy capital, pool physical headroom, claims and existing request ID in one transaction.
- [ ] **Step 2:** Keep `held_quantity` and `committed_quantity` mutually exclusive lifecycle buckets; never subtract the same collateral twice.
- [ ] **Step 3:** Make every operation idempotent by request/order identity and monotonic by lifecycle state.
- [ ] **Step 4:** Reject on stale snapshot, non-HEALTHY reconciliation, HOUSE deficit, wallet ≤0, insufficient strategy headroom, insufficient physical headroom or same-side ownership conflict.
- [ ] **Step 5:** Grant runners EXECUTE on functions only; no direct reservation/journal mutation.
- [ ] **Step 6:** Test simultaneous requests from multiple processes, deadlocks/retries, crash-after-hold, submit uncertainty, partial fill, reject/cancel/expire and replay.
- [ ] **Step 7:** Denominate Futures and Spot-buy reservations in USDT. Lock Spot sells in the owned native base asset, preserve a separately timestamped USDT risk valuation for display/risk only, and test native inventory conservation plus concurrent oversell rejection.
- [ ] **Step 8:** Before an account-symbol leverage or margin-mode mutation, row-lock all claims/orders/reservations for that symbol and hold worst-case physical margin under the current and proposed configurations. Reject the mutation if another strategy owns exposure or a pending order on either LONG or SHORT; opposite-side ownership remains allowed only while configuration is unchanged.

### Task 4.2 — Upgrade the runner client from shadow intent to reservation

**Files:**

- Extend `nui/sdk/strategy_accounting.py`
- Extend `strategies/shared/strategy_accounting.py`
- Extend the six Phase 3 entry-path tests
- Extend shared order rejected/canceled/expired/fill handler tests

**Steps:**

- [ ] **Step 1:** In observe mode, run the existing strategy formula against `frozen_allocated_budget` and compare it with the current result without changing submission. Record any live/demo access to `initial_equity` as a release-blocking defect.
- [ ] **Step 2:** In enforce mode, run the same existing formula shape only against `frozen_allocated_budget`, then submit only the centrally approved amount. A smaller approval must recalculate quantity from the approved budget; a rejection submits nothing.
- [ ] **Step 3:** Commit reservation immediately before/with submit intent; consume on fills; retain uncertain commitments until reconciliation; release on terminal no-fill outcomes.
- [ ] **Step 4:** Ensure protective stops, forced exits, reduce-only closes, terminal-latch exits and reconciliation cleanup never require an entry reservation.
- [ ] **Step 5:** On stale/unavailable accounting, block strategy entry paths and request the existing circuit breaker’s reducing-only state as defense in depth. Do not rely on core net exposure alone for Hedge Mode correctness.
- [ ] **Step 6:** For S8, calculate the desired regime/configuration and frozen-allocation budget, acquire the provisional symbol-risk configuration lease, mutate/confirm Binance leverage only when authorized, atomically convert the worst-case hold into the final capital reservation using confirmed leverage, then create the approved order/pending entry and submit. On failure, create no order/pending entry, release only proven-safe holds and never issue an unleased leverage mutation.
- [ ] **Step 7:** Add source/runtime tests for all six live/demo entry paths and rollback paths proving none reads `initial_equity`; backtests/simulations must continue to use it.

### Task 4.3 — Add reservation operations and health visibility

**Files:**

- Extend `nui/manager/routers/accounting.py`
- Extend NUI strategy/accounting panels and rebuild dist
- Extend Telegram status/PnL output
- Create `tests/accounting/test_reservation_api.py`
- Create `tests/ui/accounting_reservations_manager.spec.js`

**Steps:**

- [ ] **Step 1:** Show active/held/committed/expired reservations, physical headroom, strategy headroom and exact block reason.
- [ ] **Step 2:** Add an audited operator “release proven-orphan reservation” workflow. Never provide a generic force-release while venue outcome is unknown.
- [ ] **Step 3:** Alert on reservation age, reconciliation block and coordinator staleness without flooding existing health channels.

### Phase 4 release gate

- [ ] Deploy `observe` across all six active strategies and prove every increasing order emits one intent/reservation comparison.
- [ ] Run `./scripts/test-accounting-release.sh phase4`; expect exit `0` with PostgreSQL concurrency and six-strategy entry-path evidence.
- [ ] Run `pytest -q tests/accounting -k 'reservation or concurrency or intent'`; expect all selected tests to pass against disposable PostgreSQL.
- [ ] Pause new entries on the other strategies and enable enforcement for the simple long-only S3 entry path as the first canary.
- [ ] Run concurrent synthetic reservation attempts, rejected orders, partial fills and forced coordinator/runner/PG restarts on demo.
- [ ] Exercise concurrent S8 configuration/entry requests against an opposite-side owner and prove leverage mutation is blocked before the signed POST; exercise the no-other-owner path and prove worst-case margin is held through confirmation and final reservation commit.
- [ ] Keep every not-yet-enforced strategy paused for new entries, enable enforcement one strategy at a time, and unpause it only after its gate passes. Treat S11 as a separate Spot-pool canary after the Futures pool. Phase 4 is complete only when every active increasing entry path enforces; otherwise the pool-wide guarantee is not claimed.
- [ ] Prove exits work while the coordinator is stopped and reservations reject.
- [ ] Roll back all runners to `observe`, keep reconciled wallet/read models, and preserve reservation records. Never disable existing pause/terminal/exit controls.

**Phase 4 documentation:** Create `docs/sys_docs/runbooks/capital-reservations.md`, a failure-mode matrix, and per-strategy enforcement evidence.

---

## Phase 5 — Dynamic Compounding, Local Daily Risk and Fleet Cutover

**Release objective:** Replace live/demo fixed-capital sizing with the already initialized Binance-derived, realized-only rolling wallets, one strategy at a time.

**Hard prerequisite:** Phase 4 reservations enforce against the operator-approved Phase 3 allocations for every active strategy; reconciliation is healthy and no strategy is using `initial_equity` as live/demo authority.

**Feature mode:** Per-strategy `capital.compounding_enabled`; default `false` through migration.

### Task 5.1 — Replace each sizing basis with the wallet snapshot

**Files:**

- Extend `strategies/shared/strategy_accounting.py`
- Modify the same six strategy entry functions listed in Phase 3
- Modify `strategies/shared/futures_risk.py`
- Modify `strategies/shared/order_sizing.py` where shared helpers apply
- Add strategy-specific compounding tests beside each strategy

**Steps:**

- [ ] **Step 1:** Fetch `realized_wallet` and `max_deployable`; positive uPnL is absent from both deployable inputs and negative uPnL is already deducted from the bound.
- [ ] **Step 2:** Preserve each strategy’s policy:
    - slot-based strategies calculate from deployable capital and remaining slots;
    - percentage-risk strategies calculate the configured fraction of realized wallet;
    - Futures reserve required margin plus fee/slippage buffer, not gross notional;
    - Spot buys reserve quote cash and sells lock proven owned base quantity.
- [ ] **Step 3:** Apply existing max-open-trades, leverage, max-notional and strategy risk limits after/beside the wallet basis; none may enlarge the approved reservation.
- [ ] **Step 4:** Verify a realized gain increases the next allowed slice, a realized loss reduces it, positive uPnL does not increase it, negative uPnL reduces it, and restart does not reset it.
- [ ] **Step 5:** Keep a per-strategy kill switch to revert to a frozen, audited Binance-derived allocation budget under Phase 4 reservations. If no approved frozen budget exists, pause new entries. Never fall back to `initial_equity` or another hard-coded wallet.

### Task 5.2 — Move all daily-risk consumers to the persisted local calendar

**Files:**

- Modify `strategies/shared/daily_kill.py`
- Modify `strategies/shared/services/daily_pnl_kill_service.py`
- Modify S4/S5 daily-equity helpers and S3/S8 call sites
- Wire S6/S11 to the common persisted IANA boundary/baseline contract; they may retain separately approved stricter thresholds
- Modify `ops/telegram-relay/pg_live_trades.py`
- Modify `nui/manager/routers/reports.py`
- Modify relevant kill-switch queries/tests
- Create cross-component calendar contract tests

**Steps:**

- [ ] **Step 1:** Use the persisted baseline/window from `risk_timezone`; remove UTC-only and hard-coded-Dubai decision logic.
- [ ] **Step 2:** Daily risk is net economic PnL since local midnight: realized trade, fee, funding and current uPnL; exclude allocations, transfers, deposits and withdrawals.
- [ ] **Step 3:** Test midnight restart, DST transitions, timezone mismatch warning and delayed funding ingestion.
- [ ] **Step 4:** Keep this formula separate from entry deployability: positive uPnL may affect daily risk but still cannot fund an entry.
- [ ] **Step 5:** Require every S3/S4/S5/S6/S8/S11 daily-risk path to use the same persisted IANA window and baseline. Strategy-specific stricter thresholds may differ, but the calendar boundary may not.

### Task 5.3 — Complete reporting cutover and retire ambiguous paths

**Files:**

- Modify `nui/manager/routers/reports.py`
- Modify NUI data/components and rebuild dist
- Modify Telegram queries/messages
- Modify diagnostics to retain core/live-trades comparisons
- Add API/UI/Telegram parity tests

**Steps:**

- [ ] **Step 1:** Make the accounting read model the only source for account and strategy wallet/PnL cards.
- [ ] **Step 2:** Move `nt_core_portfolio_snapshots`, `live_trades` derived PnL and `strategy_capital_pnl_summary(...)` to explicit diagnostics/legacy comparison; do not silently delete them during canary.
- [ ] **Step 3:** Show epoch/reset time, Binance source age, reconstruction status, timezone, reconciliation state and allocation percentage.
- [ ] **Step 4:** Verify NUI, Telegram and API present identical three-decimal values and HOUSE/rounding status.

### Phase 5 rollout gate

- [ ] Verify the Phase 3 allocations and opening transfers remain current and exactly reconcile before enabling any compounding flag.
- [ ] Run `./scripts/test-accounting-release.sh phase5`; expect exit `0` with allocation, compounding, local-calendar and cross-surface evidence.
- [ ] Enable compounding for S3 first, then one strategy at a time. Observe at least one entry→fill→close→next-entry cycle per strategy.
- [ ] For each canary, compare desired capital, approved reservation, actual fill margin, fee/funding postings, wallet change and next slice.
- [ ] Complete forced restart tests at open position, pending order, partial fill, funding boundary and local midnight.
- [ ] Run the full accounting lane, relevant strategy suite, runner/core contracts, PostgreSQL integration, Playwright screenshot flows and demo smoke test.
- [ ] Live rollout requires a separate operator authorization, live-account flat/orderless reset, fresh signed wallet baseline and per-pool reconciliation `HEALTHY`. Demo success does not authorize live automatically.
- [ ] Roll back a single strategy by disabling its compounding flag while keeping Phase 4 reservations enforced. A fleet rollback disables compounding per strategy; it does not disable account truth or reservation safety.

**Phase 5 documentation:** Update all six strategy architecture docs, deployment/rollback runbooks, operator allocation procedure and final source-of-truth diagram.

---

## 7. Cross-Phase Acceptance Matrix

| Property | P1 | P2 | P3 | P4 | P5 |
|---|---:|---:|---:|---:|---:|
| Binance wallet/uPnL shown with freshness | Required | Required | Required | Required | Required |
| Epoch realized income complete/idempotent | Required | Required | Required | Required | Required |
| Exact account/House reconciliation | Observe | Required | Required | Required | Required |
| Strategy + HOUSE equals pool ledger | — | HOUSE only | Required | Required | Required |
| Operator-approved Binance-derived allocations | — | — | Required before display gate | Required | Required |
| Live/demo sizing capital basis | Existing behavior, unchanged | Existing behavior, unchanged | Frozen allocation shadow comparison | Frozen allocation enforced; no PnL compounding | Rolling realized wallet |
| Clean reset creates epoch + allocations atomically | Epoch observation only | HOUSE-only before allocation feature | Required after allocation feature activates | Required | Required |
| Strategy values affect entries | No | No | No | Yes, authorization only | Yes, authorization + sizing |
| Dynamic compounding | No | No | No | No | Per-strategy canary |
| Exit works when accounting is down | Unchanged | Unchanged | Unchanged | Required test | Required test |
| Restart retains epoch/wallet | Observation replay | Required | Required | Required | Required |
| Local IANA daily boundary | Config/baseline prep | Persisted | Reported | Available | All decisions migrated |

---

## 8. Commit and Review Strategy

Within each phase, use small commits in this order:

- [ ] Failing tests/contract.
- [ ] Alembic schema and grants.
- [ ] Domain/source/coordinator implementation.
- [ ] API/read model.
- [ ] Runner or UI integration.
- [ ] Documentation and deployment evidence.

Before merging each phase:

- independently review accounting signs, idempotency, roles/grants, fail-closed behavior and rollback;
- run upgrade/downgrade/fresh-install schema tests;
- run the dedicated accounting lane and compare deployed revisions/mounts after restart;
- retain raw evidence without secrets;
- do not combine the next phase’s behavior change into the current release.

---

## 9. Remaining Operator Input

Only one implementation-blocking business input remains after this audit: the allocation percentage for every active strategy in each pool.

Required before Phase 3 wallet-display activation and before Phase 4 enforcement; it does not block Phases 1–2 or Phase 3 shadow ingestion:

- Futures pool: S3, S4, S5, S6 and S8 percentages; total `<=100%`.
- Spot pool: S11 percentage; total `<=100%`.
- Any unallocated percentage automatically remains `HOUSE/RESERVE`.

The plan does not invent these values because they determine how real/demo wallet capital is distributed. The exclusive same-side ownership rule is already part of the approved first-release design and does not require another confirmation unless the operator wants to expand scope to virtual shared lots.
