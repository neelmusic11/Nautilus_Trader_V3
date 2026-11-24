# Binance PnL and Rolling Virtual Wallet Phased Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace duplicated/mislabelled NT-V3 PnL with Binance-authoritative, epoch-scoped account accounting and safely introduce reconciled, dynamically compounding strategy virtual wallets through five independently deployable releases.

**Architecture:** A single accounting coordinator ingests signed Binance account and economic events into an append-only PostgreSQL journal. Rebuildable account and strategy projections feed NUI/Telegram, while PostgreSQL functions atomically authorize capital for every new or increasing order. NautilusTrader remains the execution engine and a diagnostic evidence source; its account-wide Portfolio aggregates do not become strategy wallet authority.

**Tech Stack:** Python 3.12, FastAPI, PostgreSQL/Alembic, psycopg2, Docker Compose, NautilusTrader/Cython core, React JSX/Babel NUI, Telegram relay, pytest, Playwright.

**Approved design:** [`docs/superpowers/specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md`](../specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md)

**Next-session execution handoff:** [`docs/superpowers/plans/2026-10-26-binance-pnl-rolling-wallet-development-handoff.md`](2026-10-26-binance-pnl-rolling-wallet-development-handoff.md)

**Copy-ready development prompt:** [`docs/superpowers/startup/binance-pnl-rolling-wallet/NEXT_SESSION_PROMPT.md`](../startup/binance-pnl-rolling-wallet/NEXT_SESSION_PROMPT.md)

---

## Chunk 1: Audited Five-Phase Delivery Plan

## 1. Scope, Safety and Release Rules

This plan preserves the approved design's settled accounting decisions while applying a reuse-first implementation audit. Where the design named a prospective table/module, this plan may extend an existing equivalent instead. The audit found that core's existing `external_order_claims` registry is instrument-wide, while the approved design requires independent LONG/SHORT Hedge Mode ownership. The implementation therefore extends that registry and the existing durable claim table in place with an exact native-position key; it does not create a parallel ownership subsystem. In particular:

- Binance is account authority; the system never hard-codes a live/demo wallet such as 400 or 5000 USDT.
- Every explicit reset reads the current Binance wallet and creates a new accounting epoch. A container restart resumes the current epoch.
- Futures and Spot are different pools, epochs and reconciliation domains.
- Strategy deployable capital compounds realized economics only. Positive unrealized PnL cannot fund entries; negative unrealized PnL reduces headroom.
- All amounts use decimal arithmetic. Raw venue events retain full exchange precision, strategy postings are three-decimal values, and the exact sub-0.001 residual remains at full precision in `HOUSE/ROUNDING`.
- New/increasing exposure fails closed when accounting or reservations are unavailable. Exit/reduction paths remain available.
- One strategy may own each `(pool, instrument, position_side)` claim. Same-side sharing remains prohibited, while opposite LONG and SHORT legs may have different owners as approved. Existing instrument-wide core claims remain supported as backward-compatible wildcards and conflict with every side-specific claim for that instrument.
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
| Edit checkout | `/home/neelesh/NT-V3` plan baseline `213b23c` contains the approved design/phase plan but is not deployed | Documentation may live here; deployment evidence must continue to name the image/worktree revision. |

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
| Stable exchange event identity | `OrderFilled` carries strategy, client order, venue order, trade, position, commission, event and timestamps | Bridge currently persists only part of that identity and converts several values to float | Reuse the native event as primary attribution evidence; extend `order_events` to retain the missing exact IDs/currency/evidence and idempotency without a second event model. | 3 |
| Direct commission attribution | `Position` deducts settlement-currency commission; Spot base-asset commission creates `PositionAdjusted(COMMISSION)` | Bridge persists `PositionAdjusted` into `funding_adjustments`, but the existing order row lacks complete commission asset/currency evidence | Reuse native fill/adjustment identity, extend existing persistence, and post authoritative Decimal values to the journal. Do not infer complete fees from closed-position PnL. | 3 |
| Funding attribution | Core has `PositionAdjusted(FUNDING)` and mark-price funding-rate data | Bridge has a funding writer and unique index, but live table has zero rows; Futures `ACCOUNT_UPDATE` only emits balances | Extend with signed Binance income plus leg exposure snapshots. Existing adjustment table remains diagnostic/backward-compatible. | 2–3 |
| Per-strategy position selection | Cache APIs accept `strategy_id` for open/closed positions | Strategies use scoped cache positions and external claims | Reuse for ownership/exposure evidence. | 3 |
| Per-strategy Portfolio PnL | Portfolio `realized_pnls()` and `unrealized_pnls()` explicitly query with `strategy_id=None` | Bridge stamps those account totals with its local strategy ID; manager sums latest rows | Replace as headline/strategy source. Preserve snapshots under diagnostics only. | 1 |
| Account state projection | Core emits balance/margin state | `nt_core_account_snapshots` exists but is incomplete/stale/zero in the live DB | Diagnostic liveness only. Never baseline an epoch or authorize capital from it. | 1 |
| External-order ownership recovery | Core execution engine already owns the `external_order_claims` registry and lookup; Binance position reports construct native IDs such as `<instrument>-LONG`, but three current order-report parsers carry `positionSide`/`ps` without assigning `venue_position_id` | Runner derives claims from PG and migration 50 adds durable `strategy_instrument_claims` | Extend the existing registry lookup to prefer `(instrument_id, venue_position_id)` and fall back to the instrument wildcard. Reuse one canonical adapter helper in all parsers and pre-submit intent construction, add runtime register/unregister, and extend the existing table. Do not add `strategy_position_claims` or another registry. | 3–4 |
| PR #146 position-readiness proof | Account-pinned request, generation, verified mode metadata, native report provenance and exact position identity | Identity-repair observation/executor persists and verifies exact manager/NT/account/instrument/side/order identities | Reuse its correlation vocabulary and non-flat native proof. Never treat `COMPLETE_EMPTY` as flat proof and never treat a repair candidate as financial ownership. | 2–4 |
| PR #146 identity-repair ledger/UI | Core/manager/SDK/PG workflow is durable, least-privilege, default-off and operator reviewed | Migration 58 and Playwright operator flows exist | Preserve as an independent safety system. New accounting roles/tables/functions are post-58 and cannot mutate or consume repair audit rows. | all |
| Shared-symbol handling | Binance Hedge Mode distinguishes LONG/SHORT through `venue_position_id`; core currently indexes only by instrument | Bridge closes an older duplicate same-side owner and only applies venue uPnL when one row exactly matches the aggregate | Reuse and minimally extend the core registry so exact side claims precede its legacy wildcard. Enforce one owner per `(pool, instrument, side)`, permit different opposite-side owners, and continue rejecting shared same-side lots. | 3–4 |
| Exit-only fail-safe | Risk engine has `ACTIVE`, `REDUCING`, `HALTED`, but current `REDUCING` checks aggregate net exposure before its safety-tag/reduce-only handling and does not inspect Binance Hedge `positionSide` | Existing safety tags preserve many protective exits; Binance Hedge Mode cannot send `reduceOnly` | Preserve the current local risk engine and safety tagging, but do **not** request `REDUCING` merely because accounting is unavailable: a BUY closing SHORT can be rejected when the account is net long, and the inverse for LONG. The authoritative accounting failure action is to block only new/increasing entries in the DB/strategy gate. Reuse `REDUCING` for this purpose only after a separate side-aware core change and contract tests prove both Hedge legs can always exit. | 4 |
| Local notional/rate controls | Risk engine has max notional and throttles | Live/demo configs vary; these are local to each process | Preserve as independent upper bounds after central authorization. They do not prevent cross-runner over-allocation. | 4–5 |
| Durable reset epoch | None | None; restart drawdown baseline records first post-restart equity only | Add accounting epochs. Keep restart drawdown events as a separate risk control. | 1–2 |
| Immutable economic ledger | Position events are replayable locally | `live_trades`, closed-position ledger, equity snapshots and order events exist but are projections/journals with different semantics | Add raw venue events and balanced postings. Use existing tables as evidence and migration inputs, not as the new ledger. | 2 |
| Rolling strategy wallet | No cross-process capital allocator | `strategy_capital_pnl_summary(...)`, `/reports/capital-summary`, and an unmerged `strategy_capital.py` helper exist, but all currently start from fixed `initial_equity`/`live_trades` | Keep those public interfaces, replace their internals with epoch-scoped journal/allocation projections, and refactor the existing helper from commit `cb8b6be`. Do not add a second wallet projection table or a parallel capital-summary endpoint. | 3 |
| Spot strategy inventory ownership/cost basis | Core positions expose current strategy-local state | `live_trades` is a mutable operational trade row with float quantity/price and no epoch, asset ledger, remaining-lot quantity or native-asset conservation | Add `strategy_inventory_lots` only for post-epoch Spot base-asset ownership, Decimal cost basis and deterministic sale consumption. Keep `live_trades` as operational compatibility evidence; do not duplicate Futures positions into inventory lots. | 3–4 |
| Atomic capital reservation | No account-wide cross-process reservation | Absent | Add PostgreSQL row-lock functions and idempotent reservation lifecycle. | 4 |
| Reconciliation block | Execution reconciliation exists | Open-order reconciliation every 300 seconds, identity repair, and warning-only accounting drift exist | Reuse operational/audit patterns. Add account-to-ledger reconciliation with a 0.001 USDT hard entry gate. | 2–4 |
| Explicit reset safety | Execution reports can prove positions/orders | No accounting reset workflow | Reuse signed venue state and open-order/position reports for a flat/no-pending precondition. Baseline always comes from Binance at reset time. | 2 |
| Local risk day | Core timestamps are UTC | Runner daily services and Telegram use UTC; SQL/report paths include hard-coded `Asia/Dubai` | Add one persisted IANA timezone and one shared UTC-boundary calculation. | 2 and 5 |
| Operator safety latches | Risk state, pause, terminal latch, audit log and command lifecycle exist | Terminal latch is active and restart flow is guarded | Preserve. Accounting health may add an entry block but must not rewrite or bypass these controls. | all |
| Account-symbol leverage/margin mutation (core and S3/S4/S5/S6/S8) | The Binance Futures execution client already issues signed leverage and margin-type POSTs during account refresh/connect and first-touch submit; its current default-margin enforcement is fail-open | S8 mutates in foreground/background; S6 mutates during startup/calibration; `strategies/run.py` also wires `futures_leverages`, `futures_margin_types` and `FUTURES_DEFAULT_MARGIN_TYPE` into the core client for every Futures runner | Reuse the existing core symbol-config reads/cache, runner config and shared strategy risk client. In enforcement mode every automatic/background core or strategy path is read/confirm-only. Every Futures entry declares desired leverage/margin, obtains the one DB-fenced lease only if a change is required, mutates through the existing shared foreground helper, and passes evidence through existing `SubmitOrder.params`; core then verifies and fails the increasing order closed on mismatch. Off/observe mode retains legacy behavior. No second Binance mutation client or risk-config registry is added. | 4–5 |
| NUI/Telegram distribution | Message bus/SSE and standard APIs exist | `/api/v1/account-state`, `/api/v1/reports/capital-summary`, per-strategy profit routes, event/SSE plumbing and Telegram query modules already exist, although they calculate independently | Preserve these read contracts and distribution plumbing, delegating them to one account/strategy accounting read model. Add only reset/reconciliation/allocation/reservation operations under `/api/v1/accounting`. Leave diagnostics clearly labelled. | 1, 3, 5 |
| UI risk/status controls | Core/manager expose risk state, limits, pause/kill and health | Existing `NTStore.account`, `capitalSummary`, `riskEngine`, common `apiFetch` CSRF handling, typed confirmation dialog, `StrategyRisk`, account cards and SSE listeners | Extend these stores/components and the current dialog/action bus with accounting freshness, block reasons and audited admin operations. Do not add a parallel risk dashboard, store, poller, confirmation system or client-side authorization rule. Existing pause/kill/terminal controls remain visually and behaviorally distinct from accounting entry eligibility. | 1–5 |
| Three-decimal accounting | Core Money has instrument/currency precision | PG operational columns are NUMERIC but current display/domain code frequently converts to float | New accounting code is Decimal-only; quantize strategy postings to 0.001 and retain the exact full-precision remainder in HOUSE/ROUNDING. | 2 |

### Reuse-first duplicate-development audit

This is the implementation inventory for the latest tested line: NT-V3 PR #146 (`843d686`, with local tested commit `64fe936`) and paired Strategies PR #95 (`1615e151`, with mounted tested head `b087979`). PR #147 is numerically newer but older by update time and is an isolated recovery branch, so it is not the accounting base. Every implementation task must re-run this inventory against its actual merge base before adding a module, table, route or client.

| Planned capability/artifact | Existing code or schema | Audit verdict | Required plan action |
|---|---|---|---|
| Binance credentials, signing and signed REST transport | `nui/sdk/venue_binance.py::{load_credentials,_make_signer,_signed_get,_signed_delete,_public_get}` | **Reuse unchanged** | All new account, income, cash-flow and trade-history methods live in `venue_binance.py`; the coordinator imports them. Delete the planned `ops/accounting-coordinator/binance_source.py`. |
| Signed account, position, order and trade reads | `fetch_account_summary`, `fetch_position_details`, `fetch_open_orders`, `fetch_symbol_trade_history` | **Extend in place** | Add typed Decimal account/income/cash-flow pagination while retaining old telemetry return shapes. Reset/reconciliation calls these functions; no second exchange adapter. |
| DSN resolution and rotation | `nui/sdk/dsn.py`, its generated mirrors, drift tests and identity-repair manager transport pattern | **Extend in place** | Add `accounting` for the coordinator and a narrower `accounting_admin` manager capability to the canonical resolver, run the existing sync script, and add resolver/role tests. Do not implement DSN parsing in either service or reuse ingestion credentials for admin mutations. |
| PostgreSQL connection/transaction conventions | `nui/sdk/db.py`, `nui/manager/db.py`, `NautilusUIClient._conn`, `PgTradeWriter` and its advisory-lock pattern | **Reuse patterns; no new framework** | Coordinator repository code contains domain queries only and uses psycopg transactions/advisory locks consistently. No generic database abstraction is added. |
| Periodic signed reconciliation loop | manager `background.py::_broker_open_order_reconciler` already polls positions/orders every 300 seconds | **Reuse venue methods, not the loop** | Keep this operational reconciler unchanged. It is too slow, manager-coupled and intentionally order/position-scoped, so it cannot own five-second financial ingestion or a durable income cursor. The new coordinator is justified but imports the same venue functions and publishes through existing health/events. |
| Runtime non-secret configuration | immutable `nui/sdk/settings.py::Settings` | **Extend in place** | Add every accounting feature mode and `risk_timezone` validation here, test it, and explicitly inject the variables into coordinator/manager/relay and all active runner services. Do not use scattered `os.environ` reads or create another config loader; `.env` presence alone is not container injection. |
| Persisted system settings and audit | `metadata(strategy_id='__system__', ...)`, generic admin metadata route and audit flow | **Reuse with guarded keys** | Persist confirmed `accounting.*` metadata only through typed accounting functions. Add DB guards and generic-route rejection so neither `strategy_user` nor the manager's broad metadata endpoint can bypass them. Remove the proposed `accounting_settings` table. |
| Account headline/report routes | `/api/v1/account-state`, `/api/v1/reports/capital-summary`, `routers/diagnostics.py`, `routers/reports.py` | **Keep compatibility routes; replace internals** | The current frontend/Telegram contracts delegate to the new read model. `/account-state` becomes pool/account truth; `/reports/capital-summary` remains strategy allocation/PnL. New `/api/v1/accounting` routes are write/administrative workflows and do not duplicate either read surface. |
| Strategy capital summary function | `strategy_capital_pnl_summary(...)` | **Upgrade in place** | Replace fixed-equity/live-trade internals with epoch/allocation/journal reads and a persisted local-day boundary. Remove the manager's duplicate inline `_capital_summary_sql` after parity. Do not retire the function or add `strategy_capital_accounts`. |
| Strategy capital helper | unmerged commit `cb8b6be::strategies/shared/strategy_capital.py` | **Integrate then refactor** | Reuse its `StrategyCapitalSnapshot`/call interface and tests, but replace float/fixed-equity/live-trades internals with the strict accounting API. Do not create parallel `strategies/shared/strategy_accounting.py`. |
| Existing strategy equity and pre-trade risk helpers | `strategies/shared/futures_risk.py::{get_strategy_equity,margin_ratio_ok}`, strategy-local daily-kill services and `shared/risk_state.py` | **Reuse/redirect in place** | Make `get_strategy_equity` a compatibility wrapper over the canonical `StrategyCapitalSnapshot` in live/demo, preserve fixed-equity behavior only for backtest/simulation, and keep `margin_ratio_ok` plus stricter strategy limits after central reservation. Remove duplicate local realized/uPnL formulas only after parity tests; do not leave two live wallet calculations. |
| Quantity normalization | `strategies/shared/order_sizing.py::quantize_qty_to_step` already floors and validates order quantity | **Reuse for every strategy** | Route all six approved-budget entry paths through this helper before final reservation/submission. Do not duplicate per-strategy rounding or rely on `instrument.make_qty` alone; the submitted requirement may never exceed the approved amount. |
| Fill/reject/cancel lifecycle | `strategies/shared/fill_handlers.py`, `PositionMetadataService`, bridge/recovery callbacks and current pending-entry restoration hooks | **Extend shared seam** | Bind reservation held→committed/release and idempotent recovery centrally here, with minimal per-strategy adapters. Do not implement six independent reservation state machines. |
| NUI strategy registration metadata | `strategies/shared/nui_pg_wiring.py` plus custom S6/S11 registration and `strategies/run.py` runtime metadata | **Consolidate publisher** | Make `run.py` the one live/demo capital-policy/snapshot metadata publisher and route shared/custom registration through it. Preserve `initial_equity` only as explicitly labelled simulation configuration; do not keep legacy 400 values looking authoritative. |
| Legacy PnL carryover | `NautilusUIClient.register()` loads all-history `live_trades` carryover into `_pre_session_realized_pnl`; `report_equity()` adds it unconditionally | **Disable as authority in accounting modes** | Extend this existing client so every non-off accounting mode (including shadow/observe comparisons) uses epoch journal values and never adds pre-reset carryover. Retain the old calculation only in off/legacy/backtest diagnostics; do not add another SDK client. |
| Strategy policy configuration | existing per-strategy YAML/dataclass hydration, `strategies/run.py`, canonical config superset and validation tests | **Extend in place** | Add one `capital` policy block through the current parser/validation path. The database allocation row is the immutable activated snapshot/hash of that config, not a second independently editable percentage source. |
| Strategy-side PG client and reconnect behavior | `nui/sdk/client.py::NautilusUIClient`, `nui/sdk/db.py` | **Extend in place** | Add strict intent/reservation/read methods to the existing client. Do not create a second `nui/sdk/strategy_accounting.py` connection client. |
| Order lifecycle and exact fill identity | `order_events`, `PgTradeWriter.log_order_event`, `NUIBridgeActor`, core `OrderFilled` | **Extend in place** | Add `ENTRY_INTENT` fields/event and exact fill/trade/position/commission identity to `order_events`, with idempotency constraints; continue using native lifecycle events. Do not add `strategy_order_intents` or another order state machine. Existing float bridge fields remain compatibility evidence, never the authoritative Decimal path. |
| Durable instrument/leg ownership | `strategy_instrument_claims`, runner `_pg_explicit_claim_instrument_ids_for_strategy`, and core `ExecutionEngine._external_order_claims` | **Extend in place** | Add pool, epoch, position side, native position ID and lifecycle to the existing table. Extend the existing core registry with exact native-position claims plus runtime register/unregister; retain instrument-only claims as wildcard compatibility. Do not add `strategy_position_claims`, another registry or another runner ownership lookup. |
| Funding/commission corroboration | `funding_adjustments`, order fill commissions and core `PositionAdjusted` | **Reuse as evidence** | Correlate these rows with signed Binance income and the new journal. Do not create another bridge adjustment table; signed venue events remain the pool-economic authority. |
| Operator pair locks | `pair_locks` and `/strategies/{sid}/locks` | **Do not overload** | Keep for operator strategy/pair controls. A short transactional account-symbol configuration lease is genuinely new because it locks cross-strategy venue mutation and physical margin. |
| Restart drawdown baseline | `strategy_restart_drawdown_events` | **Do not overload** | Keep as a risk control. It cannot represent a signed Binance epoch baseline or allocation opening. |
| Core account/portfolio projections | `nt_core_account_snapshots`, `nt_core_portfolio_snapshots`, `nt_core_closed_position_ledger` | **Diagnostics only** | Preserve for comparison/liveness. Their per-runner/account-wide semantics and current staleness prevent reuse as accounting authority. |
| Reconciliation logs and PR #146 identity repair | `reconciliation_log`, migration 58 workflow, readiness envelopes | **Reuse evidence/vocabulary; keep authority separate** | Reuse exact identity, freshness and audit patterns. A pool-level immutable reconciliation run remains new because existing rows are mutable strategy-scoped operational diagnostics. |
| Component health/event distribution | canonical `events` component-state categories, `nautilus_events` SSE broadcaster, `/admin/health`, `/component-health` and health-monitor container list | **Reuse precisely** | Persist the coordinator component-state row and separately publish the existing `COMPONENT_STATE` notification envelope because the current DB trigger does not notify that category. Extend both existing health responses and monitor list; do not add another notification bus, health route or panel. |
| Operator authorization, CSRF and audit | existing auth dependencies, `require_csrf_token`, recovery-admin allowlist and hash-chained `nui_audit_log`; `_audit_v3` is fail-soft and writes in a separate transaction | **Reuse controls and table, strengthen transaction** | Reset/allocation/orphan-release routes reuse auth/CSRF/allowlist. The domain `SECURITY DEFINER` function inserts the existing audit row in the same transaction and fails the financial mutation if audit persistence fails; `_audit_v3` may remain supplemental UI audit only. No new audit table. The durable preview stays domain-specific because the recovery registry is in-memory. |
| PG-backed manager UI fixture | `tests/ui/identity_repair_db_fixture_server.py` plus its Playwright launcher pattern | **Generalize and reuse** | Rename/generalize the fixture harness so identity-repair and accounting flows share one PG-backed manager server. Do not add an accounting-only fixture server with duplicate auth/startup/DB plumbing. |
| NUI account/risk stores and controls | `NTStore.account`, `capitalSummary`, `riskEngine`, common `apiFetch`, SSE listeners, typed confirmation/action dialog, account cards and `StrategyRisk` | **Extend in place** | Add accounting fields/actions to the existing data/store/component flow. Preserve risk pause/kill/terminal controls as independent controls; do not create a second risk page, account store, poller, CSRF wrapper or confirmation modal. |
| Manager privileged DB transport | Identity-repair manager capability/login/secret and its validated transport/error-mapping pattern | **Reuse pattern; add narrow accounting capability** | Add a distinct accounting-manager role/secret/resolver kind and use the same transport pattern for typed domain-function calls. Never give manager the coordinator ingestion role or broad trading-ops DML. |
| Daily risk behavior | `daily_kill.py`, `DailyPnLKillService`, relay kill-switch queries | **Extend in place** | All callers import one shared `nui/sdk/risk_calendar.py` boundary calculator from the bind-mounted SDK. Do not add a second coordinator calendar implementation. |
| Venue observations, epoch, balanced journal and allocations | No current object has signed-source, pool, epoch, append-only balanced-posting and rebuild semantics together | **New, justified** | Add the minimum new tables listed below. Existing telemetry/journals remain corroborating inputs, not parallel authorities. |
| Atomic capital reservation and symbol-configuration lease | No account-wide transactional equivalent exists | **New, justified** | Add stored functions/tables; existing `pair_locks`, `nui_commands` leases and local risk limits have different scopes and cannot authorize shared collateral. |
| Core Futures symbol configuration | `BinanceFuturesExecutionClient` account-refresh/first-touch logic, `query_futures_symbol_config`, local `MarginAccount` leverage state and runner-provided leverage/margin config | **Extend in place** | Add enforcement-mode read/confirm behavior and fail-closed increasing-order verification to the existing adapter. Do not add another execution adapter, configuration cache or command type; carry intent/reservation/lease evidence in existing `SubmitOrder.params`. Automatic signed POST behavior remains only in off/observe mode. |
| Database ownership and protected functions | Migration 58 no-login owner/capability/login roles, fixed-search-path `SECURITY DEFINER` functions, revoke/grant pattern; historical default privileges grant `strategy_user` rights on future tables | **Reuse security pattern; explicitly override defaults** | Every accounting migration explicitly revokes table/sequence rights inherited through default privileges, then grants only named reads and function execution. Accounting mutation functions use the migration-58 owner/capability pattern; do not invent a second privilege framework. |
| Reset preview authorization | No durable financial preview registry; existing recovery operation registry is in-memory | **Extend accounting reconciliation control record** | Represent reset preview/consume state in `account_reconciliation_runs` with operation kind, immutable payload hash, operator, expiry and consumed-at CAS. Preview persists authorization evidence but mutates no epoch, journal, allocation or wallet state. Do not create a generic operation registry or reuse the in-memory recovery token. |

The reduced new-schema set is therefore:

- Phase 1: `accounting_pools`, `accounting_epochs`, `venue_account_snapshots`, `venue_account_events`, `accounting_ingestion_watermarks`.
- Phase 2: `accounting_journal_events`, `accounting_postings`, `account_reconciliation_runs`, `accounting_daily_baselines`. `account_reconciliation_runs` also stores the narrow reset-preview authorization lifecycle; cash movements are journal event types sourced from `venue_account_events`; there is no separate token/operation registry or `accounting_cash_movements` table. Persisted settings reuse `metadata`.
- Phase 3: new `strategy_capital_allocations` and `strategy_inventory_lots`; extend `order_events` and `strategy_instrument_claims`; wallet output reuses `strategy_capital_pnl_summary(...)`, `/reports/capital-summary` and existing per-strategy profit routes.
- Phase 4: new `capital_reservations`, `symbol_risk_configuration_leases` and their transactional functions.

The following names are a hard **do-not-create registry** unless a new audit proves the referenced existing capability has been removed: `ops/accounting-coordinator/binance_source.py`, `ops/accounting-coordinator/calendar.py`, `accounting_settings`, `accounting_cash_movements`, `strategy_order_intents`, `strategy_position_claims`, `strategy_capital_accounts`, `accounting_reset_operations`, a second external-order claim registry, a second Binance Futures execution/mutation client, a new order command solely for accounting evidence, `nui/sdk/strategy_accounting.py`, `strategies/shared/strategy_accounting.py`, `tests/ui/accounting_fixture_server.py`, a second account-state/capital-summary/profit read endpoint, a second NUI account/risk store or dashboard/poller/confirmation framework, or a second notification/event bus. CI source/schema assertions should enforce this registry during all five phases.

### Mandatory database-security and migration reuse rules

- Reuse migration 58's no-login owner → no-login capability → login-role model for all accounting mutation functions. Every privileged function is `SECURITY DEFINER`, has an explicit fixed `search_path`, is owned by the accounting owner, is revoked from `PUBLIC`, and is granted only to the named capability/login roles.
- Historical `ALTER DEFAULT PRIVILEGES` currently gives `strategy_user` `SELECT, INSERT, UPDATE` on future tables. Every accounting migration through the future reservation revision 016 must therefore explicitly `REVOKE ALL` from `strategy_user` and `PUBLIC` on every new accounting table and sequence before applying its narrow grants. “Runners get EXECUTE only” is not considered tested until static and live-catalog grant assertions prove it.
- Extend both `scripts/provision-db-credentials.sh` and the existing `scripts/role-separation-grants.sql` workflow and baselines. Credentials create/rotate logins; migrations and the role-separation script own authorization. Do not hide authorization changes in secret provisioning.
- Append-only accounting migrations may downgrade destructively only on a proven-empty disposable fixture. A populated database downgrade must refuse with an actionable message or preserve the schema/data and use forward rollback; it must never drop financial evidence.
- Reuse the existing psycopg transaction/advisory-lock conventions, but replace single 32-bit `hashtext()` locking for accounting with one documented canonical 64-bit key derivation. A theoretical collision may conservatively serialize unrelated symbols but must never allow two conflicting operations through; test stable derivation across processes and versions.
- Authoritative accounting values remain `Decimal` from signed parsing through DB parameters and responses. Existing float-returning telemetry and bridge paths may corroborate only; they cannot sit in the authoritative journal, allocation, reservation or reconciliation path.

### Existing partial implementations that must be preserved but not treated as complete

1. `strategy_capital_pnl_summary(...)` already defines the compatibility output, but currently starts from fixed `strategies.initial_equity`, reads historical `live_trades`, and embeds `Asia/Dubai`. It is upgraded rather than replaced.
2. Commit `090ad67` on the separate NT-V3 PnL-integrity branch contains display-verification work worth mining, but it is not in the deployed manager lineage.
3. Commit `cb8b6be` contains a reusable strategy-capital interface and tests. Its current fixed-equity/float/live-trades implementation is not authoritative and must be refactored after integration.
4. `strategy_restart_drawdown_events` remains a restart-risk baseline, not an accounting reset or wallet opening balance.
5. `funding_adjustments` has a writer but no live upstream Futures funding events. Schema presence is not data coverage.
6. `strategies/shared/futures_risk.py::get_strategy_equity` is already widely called. It is not deleted or paralleled: in live/demo it delegates to the canonical snapshot; in backtest/simulation it retains the fixed-capital/local-cache behavior. `margin_ratio_ok` remains a local post-reservation safety check.

### Relevant core-engine capability disposition

“Use the core completely” means every relevant capability has an explicit disposition; it does not mean forcing an account-wide or unsafe primitive into a role it cannot satisfy.

| Existing core capability | Disposition in this plan | Why no duplicate is needed |
|---|---|---|
| Binance signed account/symbol reads and `AccountState` | Reuse for venue access, liveness and adapter state; exact coordinator types extend the existing SDK transport | No second signer/REST transport; runner-stamped account projections remain diagnostics because they duplicate a shared account and can be stale |
| Portfolio realized/unrealized aggregates | Retain under diagnostics only | They query account-wide state with `strategy_id=None`; relabelling them per runner cannot become strategy accounting authority |
| `OrderFilled`, native order/trade/position identity and commissions | Reuse as primary attribution evidence; extend existing `order_events` persistence | No second order/fill event model or state machine |
| `PositionAdjusted(COMMISSION/FUNDING)` and bridge `funding_adjustments` | Reuse as corroboration | Signed venue income is still required because the deployed funding path is incomplete |
| Strategy-scoped cache positions and position reports | Reuse for exposure/ownership evidence | No parallel strategy position cache; durable claims add only cross-process ownership |
| `external_order_claims` and reconciliation lookup | Extend exact native-position key and runtime registration in place | No second claim registry or reconciliation path |
| PR #146 readiness/native-position evidence | Reuse identity/freshness vocabulary and non-flat proof | It remains an identity-repair authority, not a wallet, allocation or flatness ledger |
| Risk-engine max-notional/rate limits and terminal/pause controls | Preserve as independent local upper bounds | Central reservations add only missing cross-process collateral serialization and never weaken local limits |
| Risk-engine `REDUCING` | Do not repurpose for accounting failure until side-aware | Current aggregate-net ordering is unsafe for Hedge-side exits; DB/strategy entry blocking supplies the required fail-closed behavior without duplicating the risk engine |
| Safety tags and exit routing | Reuse and contract-test for all exit paths | No new exit engine; accounting only authorizes increasing exposure |
| Core Binance leverage/margin config, symbol readback and cache | Extend the existing adapter to read/confirm in enforcement and verify increasing orders | No second config cache/client; automatic unleased POSTs are disabled only in enforcement mode |
| `SubmitOrder.params` | Reuse for accounting action, request/reservation and fenced config evidence | No new command/event type solely to carry accounting metadata |
| Futures income ledger ingestion and account-wide capital reservation | New because absent | These are the two material accounting/execution gaps; neither Portfolio nor local risk limits supply them |

This table is a release checklist: if the implementation merge base changes any listed contract, stop and update the plan rather than introducing a parallel substitute.

### Focused reuse/alignment re-audit conclusion — 2026-10-26

The patched plan passed separate closure reviews for database/schema/config/event/registry surfaces, Nautilus core behavior, manager/API/UI controls, active strategy helpers and internal phase consistency. GitHub was rechecked at review completion: NT-V3 PR #146 remains the active mergeable integration head `843d686`, Strategies PR #95 remains `1615e151`, and the newer-numbered NT-V3 PR #147 remains the older conflicting isolation branch. The implementation lineage gate still requires the newer tested local descendants `64fe936` and `b087979` or reviewed successors.

No unmitigated duplicate table, event bus, read API, wallet projection, DB client, claim registry, risk engine, Binance adapter, quantity helper, fill state machine, UI store/panel/modal or config loader remains in the plan. Existing capabilities are either reused unchanged or extended at their current seam. The genuinely new runtime/data capabilities are limited to:

- the single accounting coordinator, because no current process owns five-second signed account/income ingestion with a durable cursor;
- the reduced accounting observation/journal/allocation/inventory/reservation/lease schema listed above, because no current object provides those pool/epoch/balanced-posting/cross-process semantics;
- account-wide transactional reservation and fenced symbol-configuration functions, because current per-process risk limits and operator pair locks cannot serialize shared collateral or account-symbol mutation;
- exact Hedge-side support inside the existing durable/core claim registries, because the current instrument-wide key cannot represent independent LONG and SHORT ownership.

All other relevant core and NT-V3 capabilities have an explicit reuse, extension or diagnostic-only disposition. Capabilities that are unsafe for the requested role—most notably aggregate-net `RiskEngine.REDUCING` for Hedge-side accounting failures—are deliberately preserved but not repurposed; this is alignment with the real core contract, not unused duplication.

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
- [ ] **Step 6:** Add a source/schema reuse gate for the hard do-not-create registry in Section 3, plus assertions that new callers import the designated existing modules/functions.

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
- [ ] **Step 6:** Prove by import/source tests that the coordinator uses `nui.sdk.venue_binance` directly and that no second Binance signer, credential reader or REST transport exists.

### Task 1.3 — Add observation schema through Alembic

**Files:**

- Create `alembic/versions/011_accounting_observation.py`
- Create `tests/accounting/test_011_accounting_observation.py`
- Modify `scripts/role-separation-grants.sql` and its static/live grant-baseline tests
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
- [ ] **Step 4:** Reuse migration 58's protected owner/capability/function pattern. Explicitly revoke the historical future-table default grants from `strategy_user` and `PUBLIC` on every new table/sequence, then grant the coordinator only required DML and manager/relay named reads. Strategy runners get no raw-event mutation rights. Prove this in both static SQL and live `pg_catalog` tests.
- [ ] **Step 5:** Test upgrade and destructive downgrade on an empty fixture. On populated append-only rows, prove downgrade refuses or preserves schema/data and that forward operational rollback retains all evidence.

### Task 1.4 — Add the single-writer observation coordinator

**Files:**

- Create `ops/accounting-coordinator/Dockerfile`
- Create `ops/accounting-coordinator/requirements.txt`
- Create `ops/accounting-coordinator/main.py`
- Create `ops/accounting-coordinator/repository.py`
- Create `tests/accounting/test_observation_coordinator.py`
- Modify `nui/sdk/dsn.py`
- Modify `nui/sdk/settings.py` and `tests/test_sdk_settings.py`
- Run `scripts/sync_dsn_resolver.sh` and update its drift tests/mirrors
- Modify `docker-compose.yml`
- Modify `.env.example`
- Modify `scripts/preflight.sh`
- Modify `scripts/setup-host-dirs.sh`
- Modify `scripts/init-secrets.sh`
- Modify `scripts/provision-db-credentials.sh`
- Modify `scripts/role-separation-grants.sql`

**Steps:**

- [ ] **Step 1:** Test PostgreSQL advisory-lock leader election and a second coordinator remaining passive.
- [ ] **Step 2:** Import the extended `nui.sdk.venue_binance` methods, poll account snapshots at a five-second target and income with an overlap window, and deduplicate before advancing the watermark. The service owns no signer or endpoint wrapper.
- [ ] **Step 3:** Persist source timestamp, fetch timestamp and coordinator revision on every observation.
- [ ] **Step 4:** Verify Futures Single-Asset Mode. Mark the pool ineligible for activation when the mode or USDT asset row is unprovable.
- [ ] **Step 5:** Publish leader state, last successful account read, income watermark, lag and epoch by persisting the existing `events(category='component_state')` row **and** emitting the existing `nautilus_events` `COMPONENT_STATE` envelope; that category is not currently notified by the DB trigger. Extend `/api/v1/admin/health`, `/api/v1/component-health` and `HEALTH_MONITOR_CONTAINERS`. Test one persisted row and one SSE update without duplicate delivery; add no health/event transport or endpoint.
- [ ] **Step 6:** Extend the canonical `nui/sdk/dsn.py` resolver with an `accounting` kind, sync its existing mirrors and correct their stale resolver-location documentation. Provision the dedicated coordinator login/DSN through the existing credential scripts, but keep privileges in migrations plus `scripts/role-separation-grants.sql`. Do not reuse the manager DSN or add coordinator-local DSN resolution.
- [ ] **Step 7:** Add Compose healthcheck and least-privilege DSN secret. A coordinator failure must not stop manager/exits; it must produce stale state for future reservation enforcement.
- [ ] **Step 8:** Add `ACCOUNTING_MODE` to immutable `Settings` and its tests, then explicitly wire it into coordinator, manager and relay service environments. In later phases extend this same field set for ledger, strategy-accounting and reservation modes and inject the required values into every active runner service/overlay; forbid direct scattered environment reads for these modes.

### Task 1.5 — Replace only the account headline read path

**Files:**

- Modify `nui/manager/routers/diagnostics.py`
- Modify `nui/manager/routers/reports.py`
- Modify `nui/manager/static/v3/data/nt_data.js`
- Modify `nui/manager/static/v3/components/v3_app.jsx`
- Modify `nui/manager/static/v3/components/v3_ext.jsx` existing Portfolio/`AccountReport` surface
- Rebuild `nui/manager/static/v3/dist/v3_app.js`
- Modify `ops/telegram-relay/queries.py`
- Modify `ops/telegram-relay/bot_handler.py`
- Create `tests/accounting/test_accounting_account_api.py`
- Create `tests/ui/accounting_headline_manager.spec.js`
- Rename/generalize `tests/ui/identity_repair_db_fixture_server.py` to `tests/ui/manager_db_fixture_server.py` and update the existing identity-repair DB spec to use it

**API contract:**

- Existing `GET /api/v1/account-state` becomes the canonical pool/account headline and adds pool, source, epoch, status and freshness fields while preserving an explicitly diagnostic legacy strategy section during canary.
- Existing `GET /api/v1/reports/capital-summary` remains the strategy-capital compatibility response; in Phase 1 it clearly marks legacy strategy figures non-authoritative and carries the account status link/source metadata.
- Fields include source, epoch, status, wallet, margin, available, realized, unrealized, event time, fetch time, age and reconstruction flag.

**Steps:**

- [ ] **Step 1:** Write failing API tests for fresh, stale, reconstructing, missing and mode-invalid states.
- [ ] **Step 2:** Compute Futures headline realized strictly from epoch-filtered income event types; commission remains signed.
- [ ] **Step 3:** Change the existing account-state/capital-summary implementations, account headline cards and Telegram account summary to this read model. Never silently fall back to summed core strategy snapshots and do not add a competing read endpoint.
- [ ] **Step 4:** Label legacy strategy rows `legacy journal estimate — not account authority` until Phase 3.
- [ ] **Step 5:** Preserve `nt_core_*` endpoints under diagnostics/accounting drift.
- [ ] **Step 6:** Run Playwright with the mandated screenshot chain for fresh/stale/missing data.
- [ ] **Step 7:** Remove the frontend's truthiness fallbacks (`canonicalValue || legacySum`) for realized, unrealized and capital values. A legitimate Decimal zero must display as zero; only explicit missing/stale status may select a clearly labelled diagnostic value, never silently.
- [ ] **Step 8:** Parameterize and reuse the existing PG-backed manager fixture for identity repair and accounting. Unlike the current frozen-init-only fixture, the generalized harness must apply Alembic through the tested head and provision accounting roles/capabilities before serving accounting routes. Rerun the identity-repair UI flow to prove the harness generalization did not reduce its coverage.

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
- Extend `scripts/role-separation-grants.sql` and live grant assertions for journal/reset functions

**Schema responsibilities:**

- `accounting_journal_events`
- `accounting_postings`
- `account_reconciliation_runs`
- `accounting_daily_baselines`
- a narrow trigger/function guard on existing `metadata` rows where `strategy_id='__system__' AND key LIKE 'accounting.%'`

**Steps:**

- [ ] **Step 1:** Test append-only triggers, balanced event postings, compensation rather than mutation, and idempotent source-event posting.
- [ ] **Step 2:** Store venue events and account postings at full source precision. Quantize only strategy-owned postings to 0.001 and post their exact, unquantized residual to `HOUSE/ROUNDING`; never quantize the residual away.
- [ ] **Step 3:** Enforce separate pool/currency/asset domains. Never net Spot inventory into Futures collateral.
- [ ] **Step 4:** Add reconciliation status vocabulary: `RECONSTRUCTING`, `HEALTHY`, `STALE`, `BROKEN`, `BLOCKED_EXTERNAL`.
- [ ] **Step 5:** Reuse migration 58's fixed-search-path `SECURITY DEFINER` owner/capability pattern for journal, reset-preview and reconciliation mutations. Explicitly revoke inherited/default table and sequence grants first; grant projection reads by named role and mutation only through coordinator-owned functions. Test `PUBLIC`, `strategy_user`, manager, relay, coordinator and accounting capability roles against the live catalog.
- [ ] **Step 6:** Model deposits, withdrawals and transfers as typed `accounting_journal_events` sourced from immutable `venue_account_events`; do not add a parallel cash-movement ledger table.
- [ ] **Step 7:** Extend `account_reconciliation_runs` with a narrow `operation_kind='RESET_PREVIEW'` lifecycle, immutable preview payload/source hashes, operator identity, expiry, `consumed_at` and single-use compare-and-swap. It is accounting control evidence, not a second financial ledger or generic operation registry.

### Task 2.2 — Implement account and HOUSE posting rules

**Files:**

- Create `ops/accounting-coordinator/ledger.py`
- Create `ops/accounting-coordinator/reconciliation.py`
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

- Create `nui/manager/routers/accounting.py` for reset/reconciliation administrative operations
- Modify `nui/manager/manager.py` to register that router
- Create `nui/manager/accounting_admin.py`
- Extend `nui/sdk/dsn.py`, its synced mirrors, Compose secrets/environment, credential provisioning and `scripts/role-separation-grants.sql` with a distinct accounting-manager capability/login
- Create `tests/accounting/test_accounting_reset_api.py`
- Create `tests/accounting/test_restart_same_epoch.py`
- Modify `nui/manager/static/v3/components/v3_app.jsx`
- Modify `nui/manager/static/v3/data/nt_data.js` and existing `v3_ext.jsx::ReconPanel`
- Rebuild `nui/manager/static/v3/dist/v3_app.js`

**API contract:**

- `POST /api/v1/accounting/pools/{pool_id}/reset/preview`
- `POST /api/v1/accounting/pools/{pool_id}/reset`
- `GET /api/v1/accounting/pools/{pool_id}/reconciliation`

**Steps:**

- [ ] **Step 1:** Test rejection unless fresh signed Binance position and open-order responses prove flat/orderless for that pool. PR #146 native readiness may corroborate non-flat identity, but `COMPLETE_EMPTY` alone must never prove flat.
- [ ] **Step 2:** Preview returns the exact current Binance baseline, mode, inventory, proposed opening HOUSE amount and preconditions. One short DB transaction persists an expiring `PREVIEWED` control record with immutable payload/source hashes plus its existing hash-chained audit row; only lifecycle fields may transition. It performs no epoch, journal, allocation or wallet mutation.
- [ ] **Step 3:** Reset reuses existing authenticated-local, CSRF and recovery-admin allowlist controls. A first short protected transaction atomically changes the preview `PREVIEWED -> EXECUTING` by token/hash/operator CAS, sets `consumed_at`, and inserts the audit-attempt row; failure rolls back both. Then, outside a DB transaction, re-fetch final signed account/position/order state. On failure/drift, a protected transaction appends/marks the control run `FAILED` with an atomic audit result and creates **no epoch**. On success, one protected activation transaction revalidates the executing record and final source hash/freshness, creates the inactive candidate epoch plus balanced HOUSE opening (and, from Phase 3 onward, allocations/inventory), verifies all invariants, marks it active, marks the control run `SUCCEEDED`, and inserts the success audit. Any failure rolls back the entire candidate/activation transaction, leaving only immutable failed control/audit evidence and entries blocked. `_audit_v3` remains supplemental; do not use the in-memory registry or add token/audit tables.
- [ ] **Step 4:** Futures baseline is the current USDT `assets[].walletBalance`, never config. Spot baseline is current USDT free+locked with other assets booked to HOUSE inventory.
- [ ] **Step 5:** Normal process/container restart reacquires the advisory lock, resumes the same epoch and replays overlap windows. It never creates a new epoch.
- [ ] **Step 6:** Keep the current reconstructed epoch blocked from capital activation until the full tie-out passes.
- [ ] **Step 7:** Follow the existing identity-repair manager transport pattern to add a narrow accounting-manager resolver kind, capability/login, secret validation and typed error mapping. Manager may execute only approved accounting admin functions and read their results; it never receives coordinator ingestion credentials or broad table DML.
- [ ] **Step 8:** Define strict Pydantic preview/reset/reconciliation models with `extra='forbid'`, validated pool identifiers and bounded numeric/string fields. Do not copy permissive raw-dict body patterns into financial APIs.
- [ ] **Step 9:** Reuse `ConfirmDialog` and `NTBus.apiFetch`, but dispatch reset preview/execute with an explicit `_accountingAction` identifier rather than title-string matching. Carry the server token/hash and operator-visible baseline in the action object; refresh preview on expiry or `409`. Do not add a second modal/fetch/auth flow.
- [ ] **Step 10:** Keep existing `/reports/accounting-drift` as a labelled strategy-level core-vs-`live_trades` diagnostic. The new pool reconciliation route is a distinct signed-venue-to-journal authority and must not inherit the old route's warning-row write semantics.

### Task 2.4 — Persist the deployment-local risk timezone

**Files:**

- Modify `.env.example`
- Modify the existing setup questionnaire in `scripts/init-secrets.sh`; installer/bootstrap wrappers continue to call that one path
- Modify `scripts/preflight.sh`
- Modify `nui/sdk/settings.py`
- Modify `nui/manager/routers/admin.py` generic metadata guard
- Create `nui/sdk/risk_calendar.py`
- Modify `nui/manager/routers/accounting.py`
- Create `tests/accounting/test_risk_calendar.py`

**Steps:**

- [ ] **Step 1:** Detect the server IANA timezone and require confirmation/override as `RISK_TIMEZONE` inside the existing `scripts/init-secrets.sh` setup questionnaire. Put platform-specific detection branches there; Linux/macOS/Windows-WSL installer/bootstrap wrappers keep delegating to this single flow rather than implementing five questionnaires.
- [ ] **Step 2:** Add validated `risk_timezone` and `ACCOUNTING_LEDGER_MODE` loading to the existing immutable `Settings`, then persist the confirmed timezone as guarded system metadata key `accounting.risk_timezone` through the typed accounting API. Add DB-role/trigger tests and generic-admin-route 403 tests proving `strategy_user` and the manager's broad metadata writer cannot insert/update/delete protected `accounting.*` keys; direct manager table writes are denied. Environment mismatch becomes a warning, not an implicit day change; do not add `accounting_settings` or another config loader.
- [ ] **Step 3:** Test UTC, Asia/Dubai and DST 23/25-hour days using `[local midnight, next local midnight)` converted to UTC.
- [ ] **Step 4:** Make `nui/sdk/risk_calendar.py` the single boundary calculator imported by the coordinator, manager, relay and bind-mounted strategy SDK. Persist daily baselines from journal state. Do not yet switch every strategy kill decision; that happens in Phase 5.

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

**Implemented numbering adjustment (updated 2026-11-08):** production revision 013 was already occupied by `013_accounting_transfer_type` with `down_revision = "012_accounting_journal"`. Phase 3 therefore uses `014_extend_strategy_accounting` with `down_revision = "013_accounting_transfer_type"`. The NUI accounting bug fix uses `015_fix_nui_pnl_misattribution` without rewriting deployed revision 014. The future Phase 4 reservation revision therefore moves from the originally planned 014 to revision 016. This is a numbering-only deviation; deployed revisions 013 and 014 were not rewritten or renumbered.

### Task 3.1 — Extend existing order/ownership contracts and add only allocation/lot state

**Files:**

- Create `alembic/versions/014_extend_strategy_accounting.py`
- Create `tests/accounting/test_014_strategy_accounting.py`
- Extend `scripts/role-separation-grants.sql` and live grant assertions for strategy accounting
- Modify `nautilus_core/nautilus_trader/execution/engine.pxd`
- Modify `nautilus_core/nautilus_trader/execution/engine.pyx`
- Modify `nautilus_core/nautilus_trader/live/execution_engine.py`
- Modify `nautilus_core/nautilus_trader/trading/trader.py`
- Modify `nautilus_core/nautilus_trader/adapters/binance/common/schemas/account.py`
- Modify `nautilus_core/nautilus_trader/adapters/binance/futures/schemas/user.py`
- Modify `nautilus_core/nautilus_trader/adapters/binance/futures/schemas/account.py`
- Extend `nautilus_core/tests/unit_tests/execution/test_engine.py`
- Extend Binance common/REST/WebSocket/algo order-report parser tests
- Create core reconciliation tests for exact native-position claim precedence and wildcard compatibility
- Modify `.env.example`, `docs/QUICKSTART.md`, `docs/USER_GUIDE.md`
- Extend `scripts/preflight.sh`
- Extend `nui/sdk/settings.py`, `tests/test_sdk_settings.py`, Compose environments and every active runner service/overlay with `STRATEGY_ACCOUNTING_MODE`
- Create `tests/accounting/test_fleet_allocation_config.py`
- Modify the six active strategy YAMLs and parse their `capital` block through one shared typed policy/runner validator, not six copied dataclass schemas
- Modify `strategies/CANONICAL_CONFIG_SUPERSET.yaml`
- Modify `strategies/run.py`
- Modify `strategies/shared/nui_pg_wiring.py` and the custom S6/S11 SDK registration paths
- Extend YAML/dataclass validation tests

**Schema responsibilities:**

- extend `order_events` with immutable `ENTRY_INTENT` request, pool, side, desired-capital and risk-configuration fields, plus exact venue trade/event/position identity, commission asset/currency, fee-price evidence and idempotency constraints for fill replay
- re-key `strategy_instrument_claims` around stable `claim_id` plus request idempotency; add pool, epoch, `position_side`, exact `venue_position_id`, request/reservation identity and lifecycle. Replace the current `(strategy_id,instrument_id)` primary key/instrument-wide unique index because they cannot represent one strategy owning both exact legs or retain lifecycle history
- `strategy_inventory_lots`
- `strategy_capital_allocations`
- strategy/House ownership fields on journal projections where needed; strategy wallet output remains a rebuildable function/view over postings, not a second truth table

**Configuration:**

```yaml
capital:
  pool: binance_usdtm_futures
  allocation_pct: null
  compounding: realized_only
  compounding_enabled: false
  safety_buffer_pct: 0.00
  sizing_basis: realized_wallet
  slicing:
    mode: equal_max_open_trade_fraction  # or signal_weighted/fixed_fraction
    fraction: null                       # required only for fixed_fraction
```

**Steps:**

- [ ] **Step 1:** Test immutable `ENTRY_INTENT` identity in `order_events` from pool, strategy, client order ID and request ID. Add exact `trade_id`, event/fill identity, `position_id`, `venue_position_id`, commission asset/currency and fee-price evidence without routing authoritative values through the bridge's existing float conversions. Add narrow immutability/idempotency constraints while preserving existing lifecycle-event inserts and prove replayed fills post exactly once.
- [ ] **Step 2:** Re-key and test `strategy_instrument_claims` with a stable `claim_id` and request-id idempotency so lifecycle/history rows and the same strategy's opposite exact legs are representable. Replace the old primary/partial-unique indexes. Map existing active rows to a `BOTH` wildcard with `venue_position_id=NULL`, derive their pool from current account type/venue, and preserve notes/source/timestamps. Enforce exact-side non-terminal ownership with transactional conflict checks under the shared symbol lock so `BOTH` conflicts with LONG and SHORT; a simple side unique index is insufficient. Update the existing runner query and do not add another ownership lookup or table.
- [ ] **Step 3:** Add explicit `HOUSE/UNATTRIBUTED`, `HOUSE/RESERVE`, `HOUSE/ROUNDING`, and `HOUSE/UNALLOCATED_ASSETS` accounts.
- [ ] **Step 4:** Upgrade `strategy_capital_pnl_summary(...)` to rebuild wallets from postings; any materialization is a refreshable cache, not a new `strategy_capital_accounts` truth table.
- [ ] **Step 5:** Accept nullable allocations while Phase 3 is shadow-only, but reject missing, negative or over-100 pool allocations before Phase 3 display activation and before any Phase 4 enforcement.
- [ ] **Step 6:** Create each opening allocation only through an audited, zero-sum transfer from `HOUSE/RESERVE`, calculated from `epoch.baseline_wallet * allocation_pct`; never use `initial_equity` as live/demo capital authority.
- [ ] **Step 7:** Treat a mid-epoch percentage change as a proposed capital transfer with operator identity and effective time; never rewrite opening allocation or past PnL. Retain `initial_equity` only for backtests/simulations.
- [ ] **Step 8:** Project `frozen_allocated_budget = opening_allocation + approved_capital_transfers` separately from the rolling realized wallet. It excludes PnL and uPnL and is the only live/demo non-compounding basis permitted during Phase 4 or a Phase 5 rollback.
- [ ] **Step 9:** Reuse the existing YAML/run.py hydration and strict unknown-field validation, but define the `capital` block once as a shared typed policy and have every active YAML use that schema; do not copy it into six strategy dataclasses. Persist `strategy_capital_allocations` only as the activated, versioned configuration snapshot/hash; never allow it and YAML to become independently editable allocation sources.
- [ ] **Step 10:** Extend the existing core claim registry rather than replace it: resolve an exact `(instrument_id, venue_position_id)` claim first, then fall back to the current instrument-only wildcard. Add supported idempotent runtime register/unregister methods on the existing execution engine/trader facade. A wildcard conflicts with all exact claims for its instrument; LONG and SHORT exact claims may have different strategies; duplicate same-side claims fail closed.
- [ ] **Step 11:** Consolidate the adapter's existing `<instrument>-LONG|SHORT` construction into one reusable Binance hedge-position-ID helper in the existing adapter package. At pre-submit time build the claim key from the entry's explicit intended `PositionSide`, never from BUY/SELL. Update every Binance Futures REST, WebSocket `ORDER_TRADE_UPDATE` and algo-order parser listed above to populate `OrderStatusReport.venue_position_id` from its `positionSide`/`ps` field, then verify subsequent order/fill/position reports match the intended key. `BOTH`/one-way mode maps to the existing instrument wildcard rather than a fake side key. Missing or contradictory Hedge Mode side evidence is fail-closed/`RECOVERY_REQUIRED`, not guessed.
- [ ] **Step 12:** Preserve every existing `external_order_claims: list[InstrumentId]` configuration and unit test unchanged as wildcard behavior. Add parser/reconciliation tests for LONG, SHORT, BOTH/one-way compatibility, external orders and algo orders, and build/test the exact core wheel used by the runner image before Phase 3 release.
- [ ] **Step 13:** Explicitly revoke inherited/default DML on the new/extended financial tables, then grant only the named read/function capabilities. Preserve existing `order_events` lifecycle inserts while denying direct runner writes to immutable intent/financial fields, and verify the live grants through `pg_catalog`.
- [ ] **Step 14:** Make `strategies/run.py` the single live/demo capital-policy/snapshot metadata publisher. Route `shared/nui_pg_wiring.py` and custom S6/S11 registration through it; label `initial_equity` simulation-only so legacy 400 values cannot appear as current wallet authority. Load `STRATEGY_ACCOUNTING_MODE` only through `Settings` and explicitly inject it into every active runner service/overlay.
- [ ] **Step 15:** Validate the shared `capital.slicing` union once in the runner: S3/S4/S5/S8 use the existing `1/max_open_trades` rule, S6 keeps its existing signal weights, and S11's fixed fraction is derived once from its deployed stake/allocation configuration and then persisted/versioned. Do not hard-code `100`, `400`, `5000` or a replacement wallet amount in runtime sizing.

### Task 3.2 — Register every strategy entry intent before submission

**NT-V3 files:**

- Modify `nui/sdk/client.py`
- Modify `nui/sdk/db.py` only if the existing transaction wrapper needs a narrowly scoped capability
- Create `tests/accounting/test_strategy_accounting_client.py`

**Nautilus_Strategies files:**

- Integrate and refactor existing `strategies/shared/strategy_capital.py` from commit `cb8b6be`
- Modify `strategies/shared/futures_risk.py::get_strategy_equity` to delegate to the canonical snapshot in live/demo while preserving its public call surface
- Modify `strategies/run.py` to split/probe exact active/recovery claims through the existing query path in Phase 3; authoritative bootstrap/register-before-reconciliation activates in Phase 4
- Modify `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py::_open_position`
- Modify `strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py::_open_position`
- Modify `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py::_open_position`
- Modify `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py::_submit_entry`
- Modify `strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py::_open_position`
- Modify `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py::_open_position`
- Create/extend per-strategy tests proving intent registration precedes `submit_order`

**Steps:**

- [ ] **Step 1:** Add strict accounting methods to the existing `NautilusUIClient` and record desired quantity/notional, leverage, margin mode, position side, price evidence and client order ID as `order_events.event_type='ENTRY_INTENT'` before submit.
- [ ] **Step 2:** Shadow mode never changes the quantity and never rejects an entry solely because accounting is unavailable; it logs a comparison failure for Phase 4 readiness.
- [ ] **Step 3:** Reuse existing pending-entry metadata, `order_events`, `PgTradeWriter` and bridge fill lifecycle; do not create a parallel order state machine, DB client or intent table.
- [ ] **Step 4:** Keep exits/reductions outside entry intent authorization while still recording their fills for PnL.
- [ ] **Step 5:** Preserve PR #146/paired-PR behavior. For S8 specifically, run current regime/leverage proof first, calculate desired budget, record the shadow intent before pending-entry registration/submit, and prove failed leverage confirmation creates neither intent nor pending entry.
- [ ] **Step 6:** Add a shadow-only capital-basis adapter that feeds `frozen_allocated_budget` into each existing strategy formula shape and compares it with the current result. It does not change submitted quantity in Phase 3, but it proves all six live/demo paths can stop reading `initial_equity` in Phase 4.
- [ ] **Step 7:** Split the existing runner claim result into legacy wildcard rows and exact side rows. Preserve the existing legacy wildcard behavior unchanged. In Phase 3, probe exact-side registration/conflicts diagnostically and block authoritative wallet display for ambiguity, but do not fail fleet startup, reject an entry or install a new exact claim solely because shadow accounting is unavailable/conflicted. No Phase 3 path acquires a new claim.
- [ ] **Step 8:** Bind the existing `strategy_capital.py` helper to the supported runtime claim-registry facade after node build and exercise exact registration in isolated core/runner contract tests. Fleet-wide register-before-reconciliation, startup conflict failure and successful runtime registration as a submit prerequisite activate together with the atomic claim/reservation lifecycle in Phase 4.
- [ ] **Step 9:** Preserve the widely used `futures_risk.get_strategy_equity` API but route its live/demo value to the same `StrategyCapitalSnapshot`; keep the old local fixed-equity/cache calculation only for backtest/simulation. Parity-test every current caller and retain `margin_ratio_ok` as an independent stricter gate after central approval.
- [ ] **Step 10:** In every non-off accounting mode, including shadow/observe comparisons, disable the existing `NautilusUIClient.register()` all-history `live_trades` `pnl_carryover` contribution and stop `report_equity()` from adding `_pre_session_realized_pnl`. Epoch journal values are authoritative after reset. Preserve carryover only in explicit off/legacy/backtest diagnostics and regression-test that pre-reset rows cannot reappear in any compared, displayed or deployable wallet.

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
- [ ] **Step 7:** In shadow, prove intent/fill/native-side evidence can drive the future pre-entry claim policy and flag ambiguity without changing submission. Phase 4 replaces after-the-fact `cross_strategy_duplicate_owner` with enforced pre-entry claims; keep the old label only for historical/repair cases.

### Task 3.4 — Publish strategy wallets and loss contribution

**Files:**

- Extend migration `alembic/versions/014_extend_strategy_accounting.py` to transactionally replace the same-named `strategy_capital_pnl_summary(...)` function; PostgreSQL requires drop/recreate if its `RETURNS TABLE` shape changes. Preserve existing defaults/compatibility columns and keep frozen `postgres/init/55_strategy_capital_pnl_summary.sql` untouched.
- Modify `nui/manager/routers/reports.py`
- Modify `nui/manager/routers/strategies.py`
- Modify `nui/manager/static/v3/data/nt_data.js`
- Modify `nui/manager/static/v3/components/v3_app.jsx`
- Rebuild `nui/manager/static/v3/dist/v3_app.js`
- Modify `ops/telegram-relay/queries.py`
- Modify `ops/telegram-relay/bot_handler.py`
- Create `tests/accounting/test_strategy_wallet_api.py`
- Create `tests/ui/accounting_strategy_wallets_manager.spec.js`

**API contract:**

- Existing `GET /api/v1/reports/capital-summary` remains the primary response, adds an optional validated pool selector, and now reads the upgraded same-named `strategy_capital_pnl_summary(...)` projection.
- Existing `GET /api/v1/strategies/{sid}/profit` and `profit_all` delegate their overlapping wallet/PnL fields to the same projection while preserving compatible response fields.
- Values include opening allocation, transfers, trade realized, fee, funding, correction, realized wallet, uPnL, marked equity, deployed capital, unattributed/rounding status and contribution rank.

**Steps:**

- [ ] **Step 1:** Display account truth separately from strategy allocation truth.
- [ ] **Step 2:** Rank “loss contribution” from the strategy ledger and show the selected epoch. Do not mix Spot and Futures rankings without an explicit consolidated label.
- [ ] **Step 3:** Continue to show the legacy live-trades/core comparison under diagnostics only.
- [ ] **Step 4:** Remove the duplicate inline `_capital_summary_sql` after compatibility parity tests pass, and require the existing account-state, reports, strategy-profit, NUI and Telegram surfaces to consume the same function/read model and coverage/status vocabulary.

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
- [ ] **Step 3:** Follow the Phase 2 protocol unchanged: consume preview into `EXECUTING`, complete the final signed read before creating an epoch, then in the one activation transaction create the inactive Binance-derived epoch, opening allocations, `HOUSE/RESERVE` remainder and non-USDT HOUSE inventory, verify all invariants, and mark epoch/control run active/succeeded with the atomic audit. Expose none before commit; final-read failure creates no epoch.
- [ ] **Step 4:** Roll back the entire candidate/activation transaction and keep entries blocked on missing/changed percentages, a total above 100%, final venue drift, posting imbalance or any allocation insert failure. Never leave an inactive orphan epoch or an active epoch with uninitialized strategy wallets.
- [ ] **Step 5:** Test transaction rollback at every allocation insert boundary and prove a retry creates one epoch and one allocation set.
- [ ] **Step 6:** Insert the existing hash-chained audit row in the same protected transaction as reset/allocation activation and fail the operation if audit insertion fails; do not rely on supplemental `_audit_v3` or add an allocation audit table.
- [ ] **Step 7:** Validate allocation/reset bodies and pool IDs with the same strict `extra='forbid'` typed-model pattern as the reset API; reject unknown fields and stale configuration hashes.

### Phase 3 release gate

- [ ] Shadow every entry and fill for at least 24 hours and one funding event.
- [ ] Run `./scripts/test-accounting-release.sh phase3`; expect exit `0` with attribution, wallet rebuild and cross-surface parity evidence.
- [ ] Run `pytest -q tests/accounting -k 'strategy or attribution or funding or external_activity or wallet'`; expect all selected tests to pass.
- [ ] Apply the operator-approved percentages through the audited allocation action; prove totals are `<=100%`, the remainder is `HOUSE/RESERVE`, and no fixed 400/5000-style baseline is read.
- [ ] Run the future-reset integration test and prove a fresh epoch plus all strategy/HOUSE openings become active atomically from the newly captured Binance wallet.
- [ ] Sum strategy three-decimal postings plus full-precision HOUSE/ROUNDING and all other HOUSE accounts exactly to the pool ledger.
- [ ] Prove each venue economic event affects the pool total once after strategy reclassification.
- [ ] Rebuild produces identical wallets/ranks; S5 remains or changes as the largest loss contributor only according to recorded attributed evidence.
- [ ] Detect any cross-strategy same-side claim collision before the next entry and make it visible; prove opposite LONG/SHORT claims resolve independently, while Phase 3 still makes no reservation-safety claim.
- [ ] Roll back by setting strategy mode to `shadow` or `off`; retain intents/postings and keep Phase 2 account accounting active.

**Phase 3 documentation:** Create `docs/sys_docs/runbooks/strategy-attribution.md` and update each live strategy architecture document with its entry-intent hook.

---

## Phase 4 — Atomic Capital Reservations and Fail-Closed Entry Enforcement

**Release objective:** Prevent strategies from consuming each other’s wallets or the same physical Binance collateral. Preserve each strategy's sizing formula, but feed it the frozen audited allocation basis instead of live/demo `initial_equity`; realized PnL does not compound until Phase 5.

**Feature mode:** `CAPITAL_RESERVATION_MODE=off|observe|enforce`; default `off`. `off` preserves pre-Phase-4 reservation behavior (and core legacy symbol-configuration behavior), `observe` evaluates the exact central decision without persisting holds/claims or changing submission, and `enforce` authorizes new/increasing exposure. Enforcement is pool-wide only after all active entry paths are integrated.

**Hard prerequisite:** Every active strategy has an operator-approved allocation, an initialized Binance-derived capital account, healthy Phase 3 attribution and no unresolved `HOUSE/UNATTRIBUTED` block. Phase 4 never substitutes `initial_equity` for a missing wallet.

### Task 4.1 — Add reservation schema and transactional functions

**Files:**

- Create `alembic/versions/016_capital_reservations.py`
- Create `tests/accounting/test_016_capital_reservations.py`
- Create `tests/accounting/test_reservation_concurrency_pg.py`
- Extend `scripts/role-separation-grants.sql` and live grant assertions for reservation/claim/lease functions

**Schema/functions:**

- `capital_reservations`
- `symbol_risk_configuration_leases`
- `reservation_asset`, native `held_quantity`, native `committed_quantity`, and separately timestamped USDT risk valuation fields
- `reserve_strategy_capital(...)`
- `evaluate_strategy_capital_reservation(...)` (non-persisting observe wrapper over the same locked calculation)
- `acquire_strategy_instrument_claim(...)` (internal helper invoked by `reserve_strategy_capital(...)` in the same transaction)
- `activate_strategy_instrument_claim(...)`
- `begin_strategy_instrument_claim_release(...)`
- `finalize_strategy_instrument_claim_release(...)`
- `recover_strategy_instrument_claim(...)`
- `authorize_symbol_risk_configuration(...)`
- `commit_symbol_risk_configuration(...)`
- `release_symbol_risk_configuration(...)`
- `recover_symbol_risk_configuration(...)`
- `mark_strategy_reservation_submitting(...)`
- `mark_strategy_reservation_submitted(...)`
- `consume_strategy_reservation(...)`
- `release_strategy_reservation(...)`
- `expire_strategy_reservations(...)`

**Steps:**

- [ ] **Step 1:** Make both reservation and lease authorization take the same transaction-scoped advisory lock keyed by canonical `(pool, instrument)` before row locks, using the documented stable 64-bit derivation rather than the existing single 32-bit `hashtext()` example. Hash collisions must cause conservative extra serialization, never conflicting admission. Then use one row order: pool/epoch headroom → symbol lease → side/wildcard claims → orders/reservations in stable ID order → strategy capital. This serializes even an absent lease row and avoids inverse-lock deadlocks. `reserve_strategy_capital(...)` must create/reuse both the capital reservation and a `PROVISIONAL` side claim atomically; neither may exist alone after commit. It rejects a non-terminal lease for the same symbol held by another strategy/request, closing the reservation-to-lease race.
- [ ] **Step 2:** Keep `held_quantity` and `committed_quantity` mutually exclusive monetary buckets for each unit of capital; reservation approval, `SUBMITTING` and submitted-with-no-fill all retain the full approved requirement in held and zero in committed. Transfer only the confirmed filled requirement from held to committed atomically per fill; never subtract the same collateral twice.
- [ ] **Step 3:** Make every operation idempotent by request/order identity and monotonic by lifecycle state.
- [ ] **Step 4:** Reject on stale snapshot, non-HEALTHY reconciliation, HOUSE deficit, wallet ≤0, insufficient strategy headroom, insufficient physical headroom, another non-terminal owner of the requested side, or a conflicting legacy wildcard. An opposite-side exact owner alone is not a capital-reservation conflict; the separate symbol-risk lease may still block a symbol-wide configuration change.
- [ ] **Step 5:** Implement every reservation/claim/lease mutation function with migration 58's no-login owner/capability, fixed `search_path`, `SECURITY DEFINER`, `REVOKE ... FROM PUBLIC`, named `GRANT EXECUTE` pattern. Explicitly revoke inherited/default rights on the new tables/sequences. Prove runners can execute only the allowed functions and cannot directly mutate reservations, claims, leases or journal rows.
- [ ] **Step 6:** Test simultaneous requests from multiple processes, deadlocks/retries, crash-after-hold, submit uncertainty, partial fill, reject/cancel/expire and replay.
- [ ] **Step 7:** Denominate Futures and Spot-buy reservations in USDT. Lock Spot sells in the owned native base asset, preserve a separately timestamped USDT risk valuation for display/risk only, and test native inventory conservation plus concurrent oversell rejection.
- [ ] **Step 8:** Implement claim states `PROVISIONAL -> ACTIVE -> RELEASING -> RELEASED`, with `RECOVERY_REQUIRED` for uncertain venue outcomes. Acquisition is idempotent by request ID and rejects another non-terminal owner of the same `(pool, instrument, position_side)` or any conflicting legacy wildcard. Activation order is exactly: commit DB `PROVISIONAL` claim + `HELD` reservation; register the exact claim on the runtime engine thread; commit DB claim `ACTIVE` + reservation `SUBMITTING` while its full monetary requirement remains held; only then submit. If runtime registration fails, release the proven-unsubmitted provisional pair. If runtime registration succeeds but DB activation/status update fails, unregister runtime, submit nothing, retain the durable provisional/recovery record and block entries until recovery; if compensation unregister also fails, stop the runner before processing more entry/reconciliation work. Never silently delete the durable claim.
- [ ] **Step 9:** Begin release only after the journal/order projection has no pending/increasing order and no reservation for the claim. Release order is exactly: DB `RELEASING`; fresh signed Binance proof of no open order and a flat matching native LONG/SHORT leg; runtime unregister on the engine thread; DB `RELEASED`. If unregister or final DB update fails, keep the durable claim non-terminal and blocked; after a final-DB failure immediately attempt runtime re-registration and stop new entries if it cannot be restored. Unknown submit/venue state moves to `RECOVERY_REQUIRED`. A normal exit never waits for claim release.
- [ ] **Step 10:** On runner restart, load `PROVISIONAL`, `ACTIVE`, `RELEASING` and `RECOVERY_REQUIRED` rows, register their exact native-position keys in core before execution reconciliation starts, then run recovery against exact client/venue order identity plus fresh signed Binance orders/position. A crash at any activation/release boundary therefore leaves the key unavailable to another owner. Release only proven no-submit/flat cases; otherwise restore `ACTIVE` or retain `RECOVERY_REQUIRED`.
- [ ] **Step 11:** Before an account-symbol leverage or margin-mode mutation, row-lock all claims/orders/reservations and the lease row for that symbol. Lease authorization rejects another strategy's claim, exposure, order or reservation on either side, closing the race in the lease-to-reservation direction. Deduct worst-case current/proposed margin from both the requesting strategy's headroom and pool physical headroom. Because leverage is symbol-wide, opposite-side trading ownership remains supported only when no symbol-wide mutation is in flight.
- [ ] **Step 12:** Add process-crash/fault-injection tests after DB provisional commit, after runtime register, after DB active commit, after DB releasing, after runtime unregister and before DB released. Prove restart bootstrap restores every non-terminal claim before reconciliation and no failure window permits a second owner or an unclaimed external order.
- [ ] **Step 13:** Give each symbol-risk lease a monotonically increasing fencing generation and states `HELD`, `MUTATING`, `RECOVERY_REQUIRED`, `RELEASED`. The mutation client validates the opaque `(lease_id, generation, owner, symbol)` token through the DB immediately before each signed POST. Expiry, loss of DB confirmation, or a partial first POST transitions to `RECOVERY_REQUIRED`; it never makes the symbol immediately leasable. Only fresh signed symbol-config readback plus reservation/claim reconciliation may release/reissue the lease and its worst-case holds.
- [ ] **Step 14:** Concurrency tests must cover a competing reservation arriving after lease acquisition, lease acquisition racing a reservation, generation rollover/stale-token rejection, expiry before the first POST, expiry between margin-type and leverage POST, DB loss after either POST and signed recovery from a partial mutation.
- [ ] **Step 15:** Add reservation bucket fault tests for crash before submit, crash after venue submit but before acknowledgement, submit rejection/cancel with overlapping fill backfill, partial fill and full fill. Assert `held + committed` is conserved: pre-fill/submission uncertainty remains fully held; each confirmed fill moves only its requirement to committed; terminal proven no-fill releases held; unknown outcome retains held in recovery.
- [ ] **Step 16:** Implement `evaluate_strategy_capital_reservation(...)` and `reserve_strategy_capital(...)` over one internal locked eligibility/headroom calculator. Evaluation returns the exact would-approve amount/reason and persists no financial/control row; reservation alone creates the atomic hold/provisional claim. Add decision-parity and zero-side-effect concurrency tests so observe cannot consume capital or ownership.

### Task 4.2 — Upgrade the runner client from shadow intent to reservation

**Files:**

- Extend `nui/sdk/client.py`
- Extend `nui/sdk/settings.py` and `tests/test_sdk_settings.py` with `CAPITAL_RESERVATION_MODE`
- Extend the integrated/refactored `strategies/shared/strategy_capital.py`
- Extend `strategies/run.py` claim bootstrap/recovery binding
- Extend `strategies/shared/futures_risk.py` at the actual signed margin/leverage POST boundary
- Extend `strategies/S8/S8_ElliotV5HO_5m_Binance/core/regime_leverage.py` foreground and background controller paths
- Extend `strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py` heartbeat, pre-entry confirmation and release paths
- Extend `strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_leverage.py` with leased foreground and read-only background cases
- Extend `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py` startup, monthly calibration and `_submit_entry` leverage paths
- Extend `tests/test_s6_calibration_fail_closed_regressions.py`, `tests/test_s6_entry_after_regressions.py` and `tests/test_s6_capital_visibility.py`
- Extend `strategies/shared/order_sizing.py::quantize_qty_to_step`
- Extend `strategies/shared/fill_handlers.py`, `strategies/shared/services/position_metadata_service.py`, their tests, and existing bridge/recovery callbacks
- Extend `nautilus_core/nautilus_trader/adapters/binance/futures/execution.py` in place; do not create another Binance execution/mutation client
- Extend `nautilus_core/nautilus_trader/adapters/binance/config.py` with a typed enforcement mode
- Extend `nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py`
- Extend `nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py`
- Extend NT-V3 `strategies.d/s3-machete-v8b.yml`, `s4-ralli-v1.yml`, `s5-elliot-v5ho-30m.yml`, `at-v11-ho.yml`, and `s8-elliotv5ho-5m.yml` to pass the typed mode explicitly
- Extend NT-V3 `strategies.d/ns4dca-ctl.yml` so Spot S11 receives the fleet-wide reservation mode; only the core Binance Futures adapter field is Futures-specific
- Extend the six Phase 3 entry-path tests
- Extend shared order rejected/canceled/expired/fill handler tests

**Steps:**

- [ ] **Step 1:** In observe mode, run the migrated strategy formula against `frozen_allocated_budget`, call `evaluate_strategy_capital_reservation(...)`, and compare its decision with the current submission without changing quantity or eligibility. The evaluator takes the same canonical advisory/row locks and calls the same internal calculation as `reserve_strategy_capital(...)`, but writes no reservation, claim, lease or lifecycle row. Prove commit/rollback both leave zero holds/claims and record only normal diagnostic/health evidence. Any live/demo legacy capital-source access is release-blocking.
- [ ] **Step 2:** In enforce mode, run the same existing formula shape only against `frozen_allocated_budget`, then submit only the centrally approved amount. A smaller approval must recalculate quantity from the approved budget; a rejection submits nothing.
- [ ] **Step 3:** After atomic provisional reservation/claim acquisition, register the exact claim in the already-running core registry on the strategy/engine thread. Only then atomically activate the durable claim and mark the reservation `SUBMITTING` immediately before submit intent, leaving the full requirement in `held_quantity`. Mark it `SUBMITTED` after the submit call without moving money. Each confirmed fill atomically transfers only its filled requirement from held to committed; submit uncertainty retains held and enters recovery; terminal proven no-fill releases held only through the proven-safe lifecycle.
- [ ] **Step 4:** Ensure protective stops, forced exits, Hedge-side closes, terminal-latch exits and reconciliation cleanup never require an entry reservation. Reuse `SubmitOrder.params` to classify `ENTRY_INCREASE` versus `EXIT_REDUCE` and carry request/reservation/lease generation plus desired symbol configuration; do not add a new order command. All active strategy paths must set the classification, and missing/contradictory classification is fail-closed for an increasing live/demo order without making a proven exit depend on accounting.
- [ ] **Step 5:** On stale/unavailable accounting, block strategy new/increasing entry paths in the authoritative DB/strategy gate. Do not request core `REDUCING` as a generic accounting response: its current aggregate-net checks can reject a legitimate Hedge-side close before safety handling, and Binance Hedge Mode cannot use `reduceOnly`. Preserve existing circuit-breaker/risk behavior independently; reuse `REDUCING` here only after a separately tested side-aware core implementation proves LONG and SHORT exits.
- [ ] **Step 6:** For S8, calculate the desired regime/configuration and frozen-allocation budget, acquire the provisional symbol-risk configuration lease, mutate/confirm Binance leverage only when authorized, atomically convert the worst-case strategy/pool hold into the final capital reservation using confirmed leverage, then create the approved order/pending entry and submit. In enforce mode `S8LeverageController` background batches may only call `get_symbol_configs` and report/stage drift; they must not call `ensure_symbol_config` or either signed POST. Foreground confirmation passes the opaque fenced lease through `FuturesRiskClient.ensure_symbol_config`, which validates it immediately before both margin-type and leverage POSTs. Expiry/validation loss or partial mutation returns recovery-required and creates no order. Guard or disable legacy `set_symbol_leverage` in enforce mode; never immediately reuse its lease/holds without signed readback.
- [ ] **Step 7:** Add a source/runtime capital-basis matrix for all six entry paths and rollback paths. In live/demo forbid S3 account-wide `portfolio.net_liquidation_value` plus fixed-equity fallback, S4/S5/S8 fixed `initial_equity`, S6 local `_equity`/legacy `get_strategy_equity` including positive uPnL, and S11 fixed `STAKE_AMOUNT`; each must consume the canonical approved snapshot. Backtests/simulations may retain their explicit legacy sources.
- [ ] **Step 8:** Exercise claim acquire/register/activate, terminal release and restart recovery through the existing `NautilusUIClient`, `strategy_capital.py`, runner and core registry. Prove a newly acquired exact side claim affects external-order reconciliation immediately without a restart, a core conflict submits nothing, and a restart registers all uncertain/non-terminal claims before reconciliation.
- [ ] **Step 9:** Add a source assertion covering every venue mutation call in S8 `core/regime_leverage.py`, S6 `AdaptiveTrendV11_NT.py`, `shared/futures_risk.py`, `strategies/run.py` configuration wiring and core `adapters/binance/futures/execution.py`; enforcement fails CI if a signed margin/leverage POST is reachable without the lease guard. Test heartbeat/background, startup/calibration, core connect/account refresh, first-touch submit and pre-entry/foreground paths, including a competing reservation after lease acquisition and lease expiry between the first and second POST.
- [ ] **Step 10:** Migrate S6's current startup and monthly-calibration `set_symbol_leverage` calls to read-only desired-config/drift publication in enforce mode; their caught exceptions must never authorize continued entry. Immediately before `_submit_entry` constructs an order, use the same provisional symbol lease, fenced `ensure_symbol_config`, worst-case hold and authoritative readback flow as S8. Any unavailable/mismatched/recovery-required result blocks the S6 entry while exits remain available.
- [ ] **Step 11:** In core enforcement mode, keep existing `query_futures_symbol_config` and local `MarginAccount` leverage/cache updates, but make connect/account-refresh `futures_leverages`, per-symbol margin overrides and default-margin enforcement read/confirm-only. Core must never issue an automatic signed configuration POST in enforcement mode. Off/observe retains existing behavior for backward compatibility.
- [ ] **Step 12:** Make every Futures S3/S4/S5/S6/S8 increasing entry declare desired leverage and margin type. If signed readback differs, acquire the same provisional symbol lease and use the existing shared foreground `FuturesRiskClient.ensure_symbol_config`; S6/S8 may calculate dynamic targets, while S3/S4/S5 reuse runner-configured targets. Only after authoritative readback matches may the entry proceed.
- [ ] **Step 13:** At core first-touch submit in enforcement mode, verify the `ENTRY_INCREASE` evidence and desired configuration from existing `SubmitOrder.params` against fresh/cached signed symbol state and fail closed on absence, mismatch or recovery-required state. Remove the current fail-open mutation behavior for increasing orders. `EXIT_REDUCE`/safety orders perform no configuration mutation and remain submit-capable. Contract-test same-process params propagation and any serialization/reconciliation boundary used by the runner.
- [ ] **Step 14:** Add the validated `off|observe|enforce` `CAPITAL_RESERVATION_MODE` to immutable NT-V3 `Settings` and every active runner service, including S11. Add the corresponding typed field to existing `BinanceExecClientConfig` for the five Futures runners only; wire it through `strategies/run.py` and their `strategies.d` environments. Core never reads NT-V3 environment variables directly. Existing `FUTURES_DEFAULT_MARGIN_TYPE=ISOLATED` remains the configured margin target.
- [ ] **Step 15:** For S3/S4/S5 (and any symbol without an explicit leverage override), adopt fresh signed observed leverage as the desired read-only value and reserve against it; never invent a leverage default. Only an explicit symbol override or S6/S8 policy may request a leased leverage change.
- [ ] **Step 16:** Centralize quantity flooring through existing `quantize_qty_to_step` before the final exact requirement is reserved and again assert the submitted quantity/requirement cannot exceed approval. Replace direct `instrument.make_qty`-only entry rounding in S3/S4/S5/S8; reuse the current S6/S11 helper path.
- [ ] **Step 17:** Bind reservation consumption/release once in shared `fill_handlers.py` and `PositionMetadataService`. For every non-reconciliation partial fill, idempotently consume by venue trade/event ID **before** the handler's current `status == FILLED` early return; keep existing final-only stop/metadata/live-trade behavior. Reject/cancel/expire releases only proven unfilled remainder. Bridge/coordinator recovery backfills reconciliation/orphan fills skipped by the in-process handler.
- [ ] **Step 18:** For S4/S5, complete authorization before their current pre-submit shadow entry-state mutation; if an existing state is necessarily staged first, invoke the existing `_on_entry_rejected` restoration on every reservation/lease/core rejection. Test no ghost slot/pending state remains after a blocked submit.

### Task 4.3 — Add reservation operations and health visibility

**Files:**

- Extend `nui/manager/routers/accounting.py`
- Extend NUI strategy/accounting panels and rebuild dist
- Extend Telegram status/PnL output
- Create `tests/accounting/test_reservation_api.py`
- Create `tests/ui/accounting_reservations_manager.spec.js`

**Steps:**

- [ ] **Step 1:** Show active/held/committed/expired reservations, physical headroom, strategy headroom and exact block reason.
- [ ] **Step 2:** Add an operator “release proven-orphan reservation” workflow using existing authentication, CSRF and recovery-admin controls. The protected release function writes the existing hash-chained audit row atomically and fails closed if it cannot; `_audit_v3` is supplemental only. Never provide a generic force-release while venue outcome is unknown.
- [ ] **Step 3:** Alert on reservation age, reconciliation block and coordinator staleness without flooding existing health channels.
- [ ] **Step 4:** Extend existing `NTStore.account`/`capitalSummary`/`riskEngine`, common `apiFetch`+CSRF, `ConfirmDialog`, Portfolio/`AccountReport`, Health/`ReconPanel` and `StrategyRisk`. Use explicit accounting action markers, not title matching. Accounting eligibility is a clearly labelled additional entry gate, not a replacement for pause/kill/terminal state. Add no parallel store, panel, risk model, poller, modal or client-side authorization logic.
- [ ] **Step 5:** Use strict `extra='forbid'` request models, validated pool/reservation identifiers and compare-and-swap version fields for release/admin operations; never accept a generic arbitrary JSON body for a financial mutation.

### Phase 4 release gate

- [ ] Deploy `observe` across all six active strategies, including S11, and prove every increasing order emits one intent/evaluation comparison while creating zero reservation, claim or lease rows and submitting the unchanged pre-enforcement quantity.
- [ ] Run `./scripts/test-accounting-release.sh phase4`; expect exit `0` with PostgreSQL concurrency and six-strategy entry-path evidence.
- [ ] Run `pytest -q tests/accounting -k 'reservation or concurrency or intent'`; expect all selected tests to pass against disposable PostgreSQL.
- [ ] Pause new entries on the other strategies and enable enforcement for the simple long-only S3 entry path as the first canary.
- [ ] Run concurrent synthetic reservation attempts, rejected orders, partial fills and forced coordinator/runner/PG restarts on demo.
- [ ] Exercise concurrent S8 configuration/entry requests against another strategy owning either side and prove the entry plus leverage mutation are blocked before the signed POST; exercise the no-other-owner path and prove worst-case margin stays held through confirmation and submission, moving to committed only on confirmed fill.
- [ ] After an S8/S6 symbol lease is held, race a second strategy reservation for either side and prove it is rejected before its provisional acquisition transaction commits. Then expire the lease between its two POSTs and prove the symbol remains recovery-blocked until signed readback, with no order and no immediate generation reuse.
- [ ] Prove S6 startup/monthly calibration cannot mutate in enforce mode, failed drift/readback cannot be swallowed into an entry, and `_submit_entry` performs the same fenced lease/confirmation sequence as S8.
- [ ] In the built runner/core image, configure legacy `futures_leverages`, `futures_margin_types` and `FUTURES_DEFAULT_MARGIN_TYPE`, then prove enforcement-mode connect, reconnect, account refresh and first-touch submit issue zero signed configuration POSTs. Prove off/observe retains the current compatibility behavior.
- [ ] Exercise S3/S4/S5 as well as S6/S8 with matching and mismatching symbol configuration. Matching state uses readback with no lease mutation; mismatching state uses exactly one fenced foreground helper flow or rejects before submit. Core rejects an increasing order whose params are absent/stale/mismatched, while a tagged/classified Hedge LONG or SHORT exit still reaches the adapter when accounting is down.
- [ ] Acquire BTC LONG for one strategy and BTC SHORT for another and prove exact core reconciliation and PnL attribution remain independent; then attempt a second LONG owner and prove the database and runtime core both reject it before submission.
- [ ] Restart with each claim lifecycle state and prove claims are registered before reconciliation, uncertain ownership stays blocked, and only fresh signed flat/no-order proof releases a claim.
- [ ] Keep every not-yet-enforced strategy paused for new entries, enable enforcement one strategy at a time, and unpause it only after its gate passes. Treat S11 as a separate Spot-pool canary after the Futures pool. Phase 4 is complete only when every active increasing entry path enforces; otherwise the pool-wide guarantee is not claimed.
- [ ] Prove exits work while the coordinator is stopped and reservations reject.
- [ ] Roll back all runners to `observe`, keep reconciled wallet/read models, and preserve reservation records. Never disable existing pause/terminal/exit controls.

**Phase 4 documentation:** Create `docs/sys_docs/runbooks/capital-reservations.md`, a failure-mode matrix, and per-strategy enforcement evidence.

---

## Phase 5 — Dynamic Compounding, Local Daily Risk and Fleet Cutover

**Release objective:** Replace live/demo fixed-capital sizing with the already initialized Binance-derived, realized-only rolling wallets, one strategy at a time.

**Demo operator authorization (2026-11-19):** All reviewed Phase 5
development, verification, deployment, demo-canary and rollback steps are
standing-pre-approved under
`2026-11-19-binance-accounting-phase4-phase5-standing-authorization.md`.
This does not waive the Phase 4 prerequisite, per-strategy gates, default-off
controls or stop conditions. Production/non-demo rollout remains separately
authorized as required by the rollout gate below.

**Hard prerequisite:** Phase 4 reservations enforce against the operator-approved Phase 3 allocations for every active strategy; reconciliation is healthy and no strategy is using `initial_equity` as live/demo authority.

**Feature mode:** Per-strategy `capital.compounding_enabled`; default `false` through migration.

### Task 5.1 — Replace each sizing basis with the wallet snapshot

**Files:**

- Extend the integrated/refactored `strategies/shared/strategy_capital.py`
- Modify the same six strategy entry functions listed in Phase 3
- Modify `strategies/shared/futures_risk.py`
- Modify `strategies/shared/order_sizing.py` where shared helpers apply
- Modify the existing shared `capital` policy schema, six active YAMLs, canonical superset, `strategies/run.py` hydration and activated allocation config hash for `compounding_enabled`
- Add strategy-specific compounding tests beside each strategy

**Steps:**

- [ ] **Step 1:** Fetch `realized_wallet` and `max_deployable`; positive uPnL is absent from both deployable inputs and negative uPnL is already deducted from the bound.
- [ ] **Step 2:** Preserve, version and test each existing slicing policy rather than silently changing to “remaining slots”:

  | Strategy | Migrated live/demo slicing rule |
  |---|---|
  | S3/S4/S5/S8 | `realized_wallet / max_open_trades`, using the existing configured `max_open_trades`; later entries do not grow merely because fewer slots remain |
  | S6 | Existing signal/regime `base_weight * realized_wallet`, subject to the central bound |
  | S11 | `fixed_fraction * realized_wallet`; derive and audit the initial fraction once from the deployed `STAKE_AMOUNT / configured legacy allocation`, persist it in the shared `capital.slicing` policy, then remove fixed `STAKE_AMOUNT` as live authority |

  Futures reserve required margin plus fee/slippage buffer, not gross notional. Spot buys reserve quote cash and sells lock proven owned base quantity. Any later slicing-policy change is a versioned operator config change, not an implicit consequence of this migration.
- [ ] **Step 3:** Apply existing max-open-trades, leverage, max-notional and strategy risk limits after/beside the wallet basis; none may enlarge the approved reservation.
- [ ] **Step 4:** Verify a realized gain increases the next allowed slice, a realized loss reduces it, positive uPnL does not increase it, negative uPnL reduces it, and restart does not reset it.
- [ ] **Step 5:** Keep a per-strategy kill switch to revert to a frozen, audited Binance-derived allocation budget under Phase 4 reservations. If no approved frozen budget exists, pause new entries. Never fall back to `initial_equity` or another hard-coded wallet.
- [ ] **Step 6:** Prove `strategy_capital.py`, `futures_risk.get_strategy_equity`, every strategy entry formula and NUI registration/wiring all consume or display the same canonical live/demo snapshot. Remove the superseded local realized/uPnL arithmetic only after parity; retain `initial_equity` solely as explicit backtest/simulation configuration.
- [ ] **Step 7:** Use only shared `capital.compounding_enabled` as the activation switch, default `false`; validate it through the existing runner policy, include it in the activated version/hash and expose it read-only in existing config/status surfaces. Do not add a DB-editable flag, standalone environment switch or second control source.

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

- [ ] **Step 1:** Import the bind-mounted `nui/sdk/risk_calendar.py` calculator and use the persisted baseline/window from `risk_timezone`; remove UTC-only and hard-coded-Dubai decision logic without implementing a second boundary calculator in Strategies or the relay.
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
- [ ] **Step 2:** Keep the upgraded `strategy_capital_pnl_summary(...)` and existing `/reports/capital-summary` as the canonical compatibility projection. Move only the old inline/live-trades formula and `nt_core_portfolio_snapshots` values to explicit diagnostics/legacy comparison; do not silently delete them during canary.
- [ ] **Step 3:** Show epoch/reset time, Binance source age, reconstruction status, timezone, reconciliation state and allocation percentage.
- [ ] **Step 4:** Verify NUI, Telegram and API present identical three-decimal values and HOUSE/rounding status.
- [ ] **Step 5:** Repoint the existing `/reports/portfolio-realized-pnl`, per-strategy profit/daily/weekly/monthly and Telegram statement queries to the same journal projection; preserve URLs/response compatibility and delete their duplicate arithmetic only after parity tests.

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

The plan does not invent these values because they determine how real/demo wallet capital is distributed. The approved Hedge Mode behavior is retained by extending the existing core/durable claim capability in place: opposite LONG/SHORT owners are supported, while shared same-side virtual lots remain out of scope because Binance exposes one account-side aggregate basis.

---

## 10. Phase 3 Implementation and Limited Runtime Rollout Record — 2026-10-29

This section records the implementation result and the later, explicitly authorized limited rollout. It does not change the release gate above and does not claim Phase 3 display activation, soak completion, release approval, or Phase 4 readiness.

### Lineage and review checkpoint

| Repository/surface | Base | Phase 3 source head | Runtime state |
|---|---|---|---|
| NT-V3 implementation worktree | `9d123768111c7e866d8ceaece5cafc9eb0d3b51a` | `8888e595589339f49f5d7435b31ef87e0a489e59` on `codex/binance-accounting-phase3` | Source branch pushed. The active runtime integration commit is `679d66614dc5a5475cbefa29fcedd4f892f5f3a3`. |
| Nautilus_Strategies implementation worktree | `b3a17e754454557e6ffde727eb707569f4c59927` | `7de4d936a85420d04078cd6f6c29b3fb52da3048` on `codex/binance-accounting-phase3` | Source branch pushed and the runtime source checkout resolves to this commit; runner processes were intentionally not recreated. |

The implementation stopped at the Phase 3 review checkpoint. Spec and quality reviews were applied during the task sequence. Review fixes include exact Spot `BOTH` ownership, fail-closed wallet scope/epoch selection, projection parity, allocation-bound reset contracts, and packaging the attribution module in the coordinator image.

### Ordered task commits and files

| Task | NT-V3 commits and principal files | Strategies commits and principal files |
|---|---|---|
| Startup and release lane | `bd375059` (`INITIAL_EXECUTION_CHECKLIST.md`, `PROJECT_STARTUP_RECORD.md`, `RISK_SNAPSHOT.md`, startup evidence); `92e2c689` (`scripts/test-accounting-release.sh`, settings/Compose/preflight/default-off wiring and release-lane tests) | `5cdb4bcb` repaired only the stale S8 pause-guard test fixture before feature work. |
| 3.1 schema, grants and claims | `4a04caef` (`alembic/versions/014_extend_strategy_accounting.py`, role grants, settings, release assertions, core execution/trader claim registry and Binance parser/tests) | `07ac0309` (`capital_policy.py`, `run.py`, shared wiring, canonical and six active configs, config/runner tests). |
| 3.2 shadow entry intents and parity | `0d65c661` (`nui/sdk/client.py`, migration function contract, client/release/equity-carryover tests) | `94ad968d` (all six entry functions, `strategy_capital.py`, `futures_risk.py`, runner integration and entry-path tests). |
| 3.3 exact fill, fee, realized and funding attribution | `f15ed3ce` (`attribution.py`, coordinator ledger/repository/main, SDK accounting/venue/trade-writer types, revision 014, fill/funding/external/Spot tests, core funding parser) | `7de4d936` (`nui_bridge_actor.py`, exact fill/funding evidence tests and S11 Spot ownership tests). |
| 3.4 wallet projection and existing surfaces | `44501bc1`, `263bfd55`, `5f3bf1c9`, `e094cbff`, `0496a65d`, `9d7c20a0` (same-named SQL projection in revision 014; existing reports/profit/Telegram/NUI store/components; rebuilt `dist/v3_app.js`; fixture and Playwright flow; review fixes) | No additional strategy source change. |
| 3.5 allocation-bound future reset | `2cdab790` (existing accounting admin/router and ledger, revision 014 grants/functions, reset/risk-calendar/atomic rollback tests) | No additional strategy source change. |
| Packaging closeout | `8888e595` (`ops/accounting-coordinator/Dockerfile`) | No additional strategy source change. |

Revision 014 has `revision = "014_extend_strategy_accounting"` and `down_revision = "013_accounting_transfer_type"`. Disposable PostgreSQL tests covered upgrade, owner/capability/role grants, populated downgrade refusal, empty downgrade, allocation insertion rollback, and retry atomicity. The deployed database now reports head 014; revision 013 was never altered.

### TDD and verification evidence

The first release-lane RED was:

```text
bash ./scripts/test-accounting-release.sh phase3
exit 2: unknown accounting release phase: phase3
```

Focused REDs were also retained for missing attribution modules, exact Spot-side canonicalization, stale S11 fixtures, projection scope/epoch failures, and allocation insertion boundaries. Generated forensic output remains intentionally untracked under `docs/sys_docs/_forensics/accounting/phase3/` and was not staged with source or documentation.

The last complete Phase 3 lane ran at NT-V3 `2cdab790308e5152d6739e7a64c98254f05fee53` against Strategies `7de4d936a85420d04078cd6f6c29b3fb52da3048`:

| Lane section | Result |
|---|---:|
| settings/reuse/default-off | 21 passed |
| revision 014 schema and roles | 40 passed |
| client/SDK/carryover | 24 passed |
| fill/funding/external attribution | 39 passed |
| wallet/API/cross-surface projection | 71 passed |
| reset/allocation atomicity | 39 passed |
| frontend build/settings contract | 41 passed, 1 skipped |
| strategy-wallet Playwright | 7 passed |
| compiled core in release-wheel runner image | 356 passed |
| six-strategy policy/entry/fill evidence | 96 passed |
| **Total** | **734 passed, 1 skipped** |

The exact command was `bash ./scripts/test-accounting-release.sh phase3`. The release-wheel artifact is `runner/wheelhouse/amd64/nautilus_trader-1.224.0-cp312-cp312-manylinux_2_36_x86_64.whl`, SHA-256 `868d50c620dda3257f9f12829b8b94c9c57dbdb8b0d14d0dde583e0418323227`. The tested runner image manifest was `sha256:1acdcbf7d30b9f47b8256ac54a6a6267bfb0334a67a093ab1c908b65ae729879`. Commit `8888e595` was a packaging-only closeout after that lane; its focused release-lane/portability gate passed 69 tests, and the rebuilt coordinator image passed an offline `ACCOUNTING_MODE=off` import/health check. Deployment smoke separately proved the packaged manager/relay path.

The required UI chain is retained locally at:

- `tmp/screenshots/AccountingStrategyWallets/display_futures_strategy_wallets/`
- `tmp/screenshots/AccountingStrategyWallets/shadow_wallets_unavailable/`
- the additional mixed/missing scope and epoch failure flows under `tmp/screenshots/AccountingStrategyWallets/`
- `tmp/screenshots/IdentityRepairDB/restricted_role_operator_flow/` and the existing `tmp/screenshots/identity-repair/` flows.

No separate design reference image exists for this operational screen. Visual comparison against the existing Portfolio and identity-repair surfaces found no unexpected style or layout drift: display fixtures showed the three-decimal Futures ranking, while shadow/missing-scope fixtures showed an explicit unavailable state and no authoritative money. The identity-repair operator flow remained intact. One review-run screenshot-directory failure was captured as the required error frame and then rerun successfully.

### Reuse and do-not-create audit

The release assertions passed. Phase 3 extended the existing `order_events`, `strategy_instrument_claims`, core claim registry/trader facade, `PgTradeWriter`, bridge lifecycle, `strategy_capital_pnl_summary(...)`, capital-summary/profit routes, `NTStore`/`NTBus`, Portfolio/AccountReport, Telegram, auth, DSN, SSE/event bus, and migration-58 security model. It did not create `strategy_capital_accounts`, another wallet/account/profit endpoint, another order-intent or ownership table, another store/poller/modal/auth flow, another Binance signer/client, or a second ledger. No reservation or Phase 4 enforcement surface was enabled.

### Limited active-runtime deployment boundary

Before mutation, the database backup
`/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration/backups/nt_trading_2026-10-29T02-31-13Z.sql.gz`
was gzip-verified. It is 187 MiB with SHA-256 `2cd8128c60a0c627d3115e446dc0ec91ef6c8b6884058bf945ba14bc344acc3d`.

| Surface | Verified active state |
|---|---|
| Database | Alembic head 014. `strategy_capital_allocations`, `strategy_inventory_lots`, `ENTRY_INTENT`, and attribution reclassification row counts are all zero. The pool/epoch remains `RECONSTRUCTING` with `baseline_wallet IS NULL`. |
| Manager | Image `sha256:a0ab4e818341f21ccc22c877137eea0364bb5b87cda0ed3ea675f6a61920eda3`; healthy. |
| Telegram relay | Image `sha256:904caf1bae6e76aa4cc037359b83eecbe0f630f049317aaf195b30700f5f3504`; healthy. |
| Coordinator | Phase 3 image `sha256:06f0bf8f74ab6dd9fb4964713a695c98f3503f5d3830a69282930daff76d298f` was built/staged but **not deployed**. The older coordinator image remains active. |
| Strategy runners | Source checkout resolves to Strategies `7de4d936`, but runners were **not recreated**. Existing S8 remains unhealthy. No claim is made that runner-loaded Phase 3 code is active. |
| Smoke | Existing manager API smoke passed 8/8. |
| Modes | Binance environment `demo`; `ACCOUNTING_MODE=observe`; `ACCOUNTING_LEDGER_MODE=shadow`; `STRATEGY_ACCOUNTING_MODE=off`. No display or enforcement mode was enabled. |

Coordinator and runner recreation was deliberately withheld because it would cross the signed-read and order-lifecycle boundary. No signed Binance read, accounting reset, position/order action, allocation activation, display activation, reservation, submitted-size change, or Phase 4 enforcement occurred in this rollout.

### Remaining operator-only release gates

Phase 3 is not release-approved and Phase 4 remains prohibited. The remaining gates are:

1. operator-approved Futures and Spot allocation percentages, each pool totaling `<=100%`, with the remainder in `HOUSE/RESERVE`;
2. at least 24 hours plus one funding event of Phase 3 shadow evidence;
3. explicit authorization to restart the coordinator/runners and perform signed read-only comparison/backfill;
4. a separately authorized flat, orderless signed reset that creates an `ACTIVE`, reconciled epoch;
5. exact pool conservation and projection rebuild parity;
6. no unresolved same-side ownership collision and no material `HOUSE/UNATTRIBUTED` balance;
7. separate review and authorization before any Phase 4 reservation/enforcement work or deployment.
