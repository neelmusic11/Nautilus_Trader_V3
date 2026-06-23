# Phase G — Execution Plan (Plan of Action)

**Status:** PLAN — authored 2026-06-23. The actionable, ordered implementation plan for the target architecture in [`10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md`](10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md) (design) under the signed [`10_PHASE_G.md`](10_PHASE_G.md) (§G, G-LD-1 LOCKED). **Implementation is hard-gated: nothing here starts without operator go; every deploy is operator-gated; forensic-capture before any destructive runtime change.**

**Predecessors (all met):** Phase B complete · Phase B+ complete (`v0.B+` = `278cf78`) · G-LD-1 LOCKED (10a §6).

> ⚠ **AUDITED 2026-06-23 — [`10c_PHASE_G_AUDIT.md`](10c_PHASE_G_AUDIT.md) revises this plan.** Key changes from the 4-lens audit:
> - 🔴 **NEW G0 (Stage-1 prerequisite, G3 blocker): margin safety.** Co-hosted strategies share one Binance cross-margin liquidation surface — "per-strategy capital isolation" is currently a fiction (10c §1). G3 cannot deploy until G0 lands.
> - 🟠 **G1 is NOT a "config change."** NT 1.224 discards WS position truth (positions still need REST); the `-1003` root cause is unverified. G1 is re-scoped to a correctness workstream gated on an endpoint-decomposition step (G1a below).
> - 🟠 **G3 has hidden prerequisites:** a multi-strategy bridge refactor, per-strategy prefix-token scoping, mandatory unique `strategy_id`/`order_id_tag`, and a `cache.*`-call audit (10c H-1..H-4) — plus a golden-baseline capture (rule 6).
> - 🟠 **Stage 2 ~doubles** (G6 ~10–15d; Stage 2 ~4–6 wks) and "no rework" is false (hardcoded `'BINANCE'` writers + `-PERP`/`.BINANCE` checks; full `venue_binance` rewrite).
> - 🟠 **demo→live is a gated event** (VIP-0, ISOLATED margin, IP-whitelist + 30-day key expiry, re-soak on live), not a footnote.
> See 10c §5 for the FB-1..FB-18 future-branch list and §7 for the recommended re-scoping.

**Discipline per item (NT-V3 CLAUDE.md §1 + §5):** the 8-step loop — (1) pre-fix audit → (2) NT-core cross-check → (3) adversarial pre-fix audit → (4) implementation → (5) tests → (6) post-fix audit → (7) adversarial post-fix audit → (8) doc/tracker update — wrapping the §1 2×2 (2 review + 2 adversarial + human checkpoint; CRIT/HIGH block merge). Worktrees off `origin/main`. Cross-repo changes atomic. Done = runtime-evidence artifact, not the merge.

---

## 0. How to read this plan

Two stages. **Stage 1 (Binance, now)** removes today's streaming limits on the current single-broker fleet. **Stage 2 (multi-broker)** generalizes to Bybit + other broker-accounts. Stage 2 is gated on Stage 1 proving out. Each work item below lists: **goal · files · acceptance (runtime artifact) · risk · rollback**. Items within a stage are ordered by dependency; the recommended first item is flagged.

Legend: 🟢 small · 🟡 moderate · 🔴 large/critical-path.

---

## STAGE 1 — Binance: WS-primary + node-per-account co-hosting

### G0 — 🔴 Margin-safety prerequisite (added by 10c §1 — BLOCKS G3)
**Goal:** make per-strategy capital isolation REAL before any co-hosting. Today S4/S5/S8/S11 set no margin type → inherit Binance **CROSS** margin → co-hosting puts 4 strategies on one shared liquidation surface (one strategy's drawdown can liquidate a sibling). **Steps:** (1) force **ISOLATED** margin for every co-hosted strategy (plumbing exists: `run.py:1487` `futures_margin_types`, `nui_bridge_actor.py:461`); (2) add a **real account-margin-ratio gate** fed by actual free margin (resurrect/extend the dead `futures_risk.py:490 margin_ratio_ok`, evaluated across the SUM of co-hosted exposure); (3) verify ISOLATED still doesn't auto-top-up from the shared wallet. **Acceptance:** a simulated hard drawdown in one co-hosted strategy does NOT move siblings' liquidation prices or trigger sibling liquidations. **Note:** the CROSS-margin exposure is a live-risk fact *today* (S4/S5/S8/S11), independent of co-hosting — worth fixing regardless. (10c §1, §6; FB-1..4/FB-11.) **Risk:** 🔴 live-money safety. **Rollback:** margin-mode/gate are additive safety.

### G1 — 🔴 WS-primary reconciliation (the `-1003` fix) — the correctness core
> **10c re-scope (H-5/H-6):** this is NOT a "config change." (a) **G1a prerequisite — `-1003` endpoint decomposition:** measure per-IP weight by endpoint across ALL containers (klines vs openOrders vs positionRisk vs startup `allOrders` bursts) to PROVE reconciliation is the source — live reconciliation may already be off/scoped (`run.py:455-509`), so the storm may be kline/startup-burst dominated (FB-6). (b) **Position truth:** NT 1.224 DISCARDS the WS `ACCOUNT_UPDATE.P[]` position payload (`futures/schemas/user.py:159-168`) → positions still depend on REST `positionRisk`; honestly demoting position REST needs a WS-position-truth core patch (FB-5), not a `run.py` edit. The "config revert" rollback is valid for orders, NOT positions. Also: the G1 soak must run on **live VIP-0**, not demo (demo order-weight ≈0, RAW≈300k/5min — proves nothing about `-1003`, H-8).

**Goal:** make the Binance user-data WebSocket the *primary* source of execution truth (order/position/account updates pushed, not polled). Reduce NT-core REST reconciliation to a low-frequency safety backstop so steady-state per-IP REQUEST_WEIGHT stays < 2,400/min and RAW_REQUESTS < 6,000/min.

**NT-core cross-check first (step 2):** verify against installed nautilus 1.224.0 — `LiveExecEngineConfig` / `LiveDataEngineConfig` reconciliation knobs (`reconciliation`, `reconciliation_lookback_mins`, `open_check_interval_secs`, `inflight_check_interval_ms`), how the Binance adapter's user-data stream feeds order/position events, and whether the WS path already carries full execution truth (so REST can be demoted, not removed — §G.7 kill criterion: do NOT ship a half-WS/half-REST path that still storms).

**Files (expected):** `Nautilus_Strategies/strategies/run.py` (reconciliation/exec-engine config, currently `open_check_interval_secs=10`, `position_check=30` at run.py:478-480) · Binance data/exec client config (run.py:1802-1836) · possibly the bridge's REST reconciliation cadence (`nui_bridge_actor.py`).

**Acceptance (runtime artifact):** steady-state Binance REST weight per IP measured **< 6,000/min** (and the documented weight < 2,400/min) under full-fleet load for ≥24h with **zero `-1003`**, captured vs the `_forensics/2026-06-11/rate1003/` baseline. WS proven to carry execution truth without REST (order/position lifecycle complete from WS events alone in a soak).

**Risk:** highest-correctness. If WS misses an event class, reconciliation silently diverges. **Rollback:** restore the REST reconciliation cadence (config revert, LD-31).

---

### G2 — 🟢 `run.py` multi-strategy support (co-hosting enabler) — RECOMMENDED FIRST
**Goal:** let one `run.py` invocation / one NT node host **N strategies** (currently hardcoded to exactly one — `TradingNodeConfig.strategies` list has one element, run.py:1881-1887; CLI takes one `--config`). Add: accept multiple `--config` args (or a single account-overlay YAML listing strategies) → build the node with N `ImportableStrategyConfig`. **Flag-guarded; default = 1-strategy** so the current per-strategy deployment is the rollback path.

**NT-core cross-check:** confirm one node with `strategies=[cfg1..cfgN]` + one `BinanceLive{Data,Exec}ClientFactory` serves all N (node-shared clock/cache/msgbus; one exec client / one user-data stream). Confirm the bridge actor (one per node) + per-strategy NUI clients still wire correctly when N>1.

**Files:** `Nautilus_Strategies/strategies/run.py` (CLI arg parsing ~2268-2307; strategies-list construction 1881-1887) · the venue/account-key mapping (run.py:252-254, 1367-1430) stays Binance for Stage 1.

**Acceptance (runtime artifact):** `run.py` starts a node with 2+ strategies offline (e.g. via `ntv3 dev` or a local node), each strategy's `on_start` completes, one user-data stream/exec client observed. Unit/behavioural tests for N=1 (unchanged) and N=2.

**Risk:** low (additive, flag-guarded). **Rollback:** flag off → 1-strategy/node (today).

---

### G3 — 🟡 Co-host the ≤4 Binance strategies in one node (the `-1109` fix)
**Goal:** deploy the live Binance account's ≤4 strategies as ONE node/container → ONE user-data stream → `-1109` structurally eliminated. Replace the 4 per-strategy overlays with one account-level overlay (broker + key + strategy-list + capital contract).

**Depends on:** G2 (multi-strategy node), G1 (WS-primary), **G0 (margin safety — hard blocker)**, and these 10c-surfaced prerequisites (H-1..H-4, M-6): (i) a **per-node multi-strategy bridge** (the bridge is single-strategy as-built — `WHERE strategy_id=%s`); (ii) **per-strategy `STRATEGY_PREFIX_TOKENS` subset** enforcement (the union default is unsafe on shared accounts — the 2026-06-21 incident class); (iii) **mandatory unique `strategy_id`+`order_id_tag`** per co-hosted config + boot uniqueness assert (same-class co-hosting otherwise crashes); (iv) **audit every `cache.*` call** to pass `strategy_id` (defaults are cross-strategy-visible); (v) **capture a golden solo-run baseline per strategy BEFORE co-hosting** (rule 6 — the LD-22 gate needs something to compare against); (vi) **scope the kill-switch flatten** to the triggering strategy (`nui_bridge_actor.py:1268-1276` flattens the whole account today — H-9).

**Files:** new account-level overlay under `strategies.d/` (or a new account-overlay convention) · `docker-compose.yml` strategy-service template · deployment scripts (`scripts/start.sh`, `scripts/fleet-restart.sh`).

**Acceptance (runtime artifact):**
- **LD-22 co-hosting parity gate:** each co-hosted strategy's entries/exits/PnL **byte-identical** to its solo run over the same data (the non-negotiable gate — co-hosting must not change behaviour).
- Live: **stream count = #accounts, not #strategies** (one user-data stream for the account); zero `-1109` across a sequential restart; all co-hosted strategies RUNNING, healthy, `[cmd-lifecycle] installed`, no deadlock (B.0.2.S6 ~90s window clean).

**Risk:** shared-clock fault coupling (one strategy's hung `on_bar` blocks siblings — mitigated: ms-scale handlers, async PG/NUI off-thread; blast radius = one account by design). **Rollback:** redeploy the per-strategy overlays (G2 flag off).

---

### G4 — 🟡 WS-reconnect hardening (#3 S3 race) + capital-sum boot contract
> **10c correction (M-3):** the previously-cited `nui_bridge_actor.py:5335/5340` are WRONG — the subscribe calls are at **`:5439/:5444`**, and there is **NO `RuntimeError(Cannot send text…)` retry handler anywhere in the file** (grep = 0). G4(a) must be **authored**, not "hardened." Also (M-2): this covers upnl-quote subscription *replay* — it does **NOT** cover **execution-fill catch-up after a WS gap** (NT 1.224 runs no REST catch-up on reconnect → fills during a disconnect are silently lost once REST is demoted; recovery-failure leaves the node with no user-data stream + no alarm). The fill-catch-up + recovery-alerting is a separate branch (FB-13) and is a **risk-predecessor of G3**, so move it before/with G3.

**Goal (a):** make per-position upnl subscriptions reconnect-safe — gate the bridge's `subscribe_quote_ticks`/`subscribe_trade_ticks` (`nui_bridge_actor.py:5439/5444`) on WS-active, write a retry on the "connection not active" failure (no such handler exists today), and/or rely on NT-core subscription-replay-on-reconnect (verify). Load-bearing now that more strategies depend on one shared stream. (Folds in follow-up #3 from the 2026-06-21 handover.)
**Goal (b):** fail-loud boot contract — abort node start if `SUM(co-hosted initial_equity) > account balance`; per-strategy equity isolation via `equity_snapshots` (already `strategy_id`-keyed); account balance growth does NOT rescale siblings.

**Files:** `nui_bridge_actor.py` (subscribe gating/retry) · `run.py` or `nui_pg_wiring.py` (boot capital check) · `futures_risk.py` (confirm `get_strategy_equity` reads per-strategy `initial_equity`, unchanged).

**Acceptance (runtime artifact):** an induced WS reconnect during reconciliation produces **no dropped subscriptions / no fatal** (the #3 cluster no longer fires); boot aborts with a clear operator message when the capital sum exceeds balance; per-strategy `equity_snapshots` isolation verified under a co-hosted run.

**Risk:** low-moderate. **Rollback:** revert the subscribe-gating; the capital check is fail-safe (only blocks misconfig).

---

### Stage 1 exit
WS-primary live (zero `-1003`, 24h soak) · ≤4 strategies co-hosted on one Binance account node (one user-data stream, zero `-1109`, LD-22 parity green) · reconnect-hardened · capital contract enforced. Then proceed to Stage 2.

---

## STAGE 2 — Multi-broker (Binance + Bybit + …)

> Gated on Stage 1. **~4–6 weeks (10c H-7 re-size; was optimistically "~2–3 wks").** Critical path = the VenueAdapter abstraction. NOTE: the "already parametric / no rework" claims for PG schema + symbol format are **FALSE** — the bridge SQL writers hardcode the literal `'BINANCE'` (`nui_bridge_actor.py:2979/3314/4008/2675`) and there are hardcoded `-PERP`/`.BINANCE` string checks (`:1082-1088/4727/5320`); per-venue symbol normalization is also required. **Bybit has no listenKey-per-account constraint (~100 private WS/key) → node-per-account is Binance-specific, optional for Bybit.** Bybit spot has no reduce-only; Bybit demo has no WS Trade API (testnet does). (FB-7/8/9/14.)

### G5 — 🟢 `run.py` adapter wiring → venue→factory map
**Goal:** replace the hardcoded Binance factory imports (run.py:1996-2006) with a `venue→(LiveDataClientFactory, LiveExecClientFactory)` map covering Binance + Bybit (+OKX). The registration loop is already parametric over `venue_key`.
**Files:** `run.py` (~30 lines). **Acceptance:** a node configured for `venue=BYBIT` registers the Bybit factories; Binance path unchanged. **Rollback:** additive — Binance untouched until a Bybit account deploys.

### G6 — 🔴 Extract `VenueAdapter` abstraction; add `BybitVenueAdapter` (critical path)
**Goal:** generalize the Binance-only `nui/sdk/venue_binance.py` (account summary, open positions, position details, recent order activity, credential load) into a `VenueAdapter` protocol with `BinanceVenueAdapter` (refactor existing) + `BybitVenueAdapter` (new). Replace `if venue == "BINANCE"` dispatch in `nui/sdk/client.py` (~lines 259/313/346) and `nui_bridge_actor.py` (~166-178/2611-2620/2673) with adapter-instance dispatch.
> **10c re-size (H-7):** `venue_binance.py` (751 lines) is ~100% Binance-API-shaped — `BybitVenueAdapter` is a **from-scratch Bybit V5 client** (header signing `X-BAPI-*` not query-string HMAC; `/v5/*` endpoints with `category=linear`; `result.list[]`/`positionIdx` schemas) + the de-hardcoding of the `'BINANCE'` SQL writers and `-PERP`/`.BINANCE` checks. **Realistic ~10–15 working days** (was "~5–7d"), behind the full §1 2×2 + demo-before-live gate.
**Files:** `nui/sdk/venue_binance.py` → `nui/sdk/venue_adapters/` (binance + bybit) · `client.py` (~100 lines) · `nui_bridge_actor.py` (~50 lines). **Acceptance (runtime artifact):** a Bybit account-node reconciles + reports account state via `BybitVenueAdapter`; a Binance account-node still reconciles via `BinanceVenueAdapter` — both in parallel, no cross-contamination; force_exit/kill-switch paths proven on both (full §1 2×2; demo-before-live). **Risk:** highest in Stage 2 (touches the live-safety paths). **Rollback:** Bybit adapter is additive; Binance path preserved.

### G7 — 🟡 Per-broker secrets/keys + generic credential loader
**Goal:** expand `docker-compose.yml` secrets to per-broker (`bybit_*_api_key/secret`, …); parameterize overlay secret-binding by venue; generic credential loader (`load_credentials(venue, mode)`) replacing the Binance-only path (`venue_binance.load_credentials`).
**Files:** `docker-compose.yml` · `strategies.d/*` overlays · `run.py` / loader (~20 lines). **Acceptance:** a Bybit account-node loads Bybit keys; a Binance node loads Binance keys; mode (demo/live) respected. **Risk:** credential misconfig → wrong venue (mitigate: dry-run + demo before live). **Rollback:** additive secrets.

### G8 — deploy multi-broker
One NT node per broker-account, ≤5 strategies/broker. **Acceptance:** Bybit account-node trades alongside a Binance account-node, each within its own independent limit domain; fleet-wide zero `-1003`/`-1109`.

---

## Cross-cutting / already-parametric (no rework)
PG schema (`venue` columns on `strategies`/`live_trades`) · kill-switch `STRATEGY_PREFIX_TOKENS` (strategy-scoped, not venue) · symbol/instrument `.VENUE` format · manager/PG/dashboard/health model (keyed by `strategy_id`, process-agnostic). Optional: a `(strategy_id, venue)` uniqueness constraint to prevent misconfig.

## Sequencing summary
`v0.B+` ✅ → **G2** (run.py multi-strategy, recommended first) → **G1** (WS-primary, the `-1003` core) → **G3** (co-host ≤4/node, LD-22 parity, the `-1109` fix) → **G4** (reconnect hardening + capital contract) → **Stage-1 exit (24h soak)** → **G5 → G6 → G7 → G8** (multi-broker). Pairs with E-003 (IP partitioning) + §E3 (`-1109`).

## Kill criteria (per 10a §9 + §G.7)
- Co-hosting not provably parity-clean within soak budget → STOP (don't ship drifting co-hosted strategies).
- WS-primary can't carry execution truth without REST → STOP (don't ship a half-WS path that still storms `-1003`).

## Carry / coupled (not Phase G blockers)
Pre-existing red CI: init **48/49** missing rollback SQL (`test_every_init_has_a_rollback`). DB ledger 44/45/46 apply (writers-quiesced). Live fleet on Binance **demo** — switch-to-live = live keys + `BINANCE_MODE=live` (fresh live account = VIP 0, tightest limits). Phase 15 step 3g live e2e force_exit owed.

---

*Plan of action for Phase G. Companion: 10a (design) under 10_PHASE_G.md (§G signed, G-LD-1 locked). Next-session memory: `handover_2026_06_23_phasebplus_done_phaseG_design.md`.*
