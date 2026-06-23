# Phase G — Execution Plan (Plan of Action)

**Status:** PLAN — authored 2026-06-23. The actionable, ordered implementation plan for the target architecture in [`10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md`](10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md) (design) under the signed [`10_PHASE_G.md`](10_PHASE_G.md) (§G, G-LD-1 LOCKED). **Implementation is hard-gated: nothing here starts without operator go; every deploy is operator-gated; forensic-capture before any destructive runtime change.**

**Predecessors (all met):** Phase B complete · Phase B+ complete (`v0.B+` = `278cf78`) · G-LD-1 LOCKED (10a §6).

**Discipline per item (NT-V3 CLAUDE.md §1 + §5):** the 8-step loop — (1) pre-fix audit → (2) NT-core cross-check → (3) adversarial pre-fix audit → (4) implementation → (5) tests → (6) post-fix audit → (7) adversarial post-fix audit → (8) doc/tracker update — wrapping the §1 2×2 (2 review + 2 adversarial + human checkpoint; CRIT/HIGH block merge). Worktrees off `origin/main`. Cross-repo changes atomic. Done = runtime-evidence artifact, not the merge.

---

## 0. How to read this plan

Two stages. **Stage 1 (Binance, now)** removes today's streaming limits on the current single-broker fleet. **Stage 2 (multi-broker)** generalizes to Bybit + other broker-accounts. Stage 2 is gated on Stage 1 proving out. Each work item below lists: **goal · files · acceptance (runtime artifact) · risk · rollback**. Items within a stage are ordered by dependency; the recommended first item is flagged.

Legend: 🟢 small · 🟡 moderate · 🔴 large/critical-path.

---

## STAGE 1 — Binance: WS-primary + node-per-account co-hosting

### G1 — 🔴 WS-primary reconciliation (the `-1003` fix) — the correctness core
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

**Depends on:** G2 (multi-strategy node), and rides alongside G1 (WS-primary).

**Files:** new account-level overlay under `strategies.d/` (or a new account-overlay convention) · `docker-compose.yml` strategy-service template · deployment scripts (`scripts/start.sh`, `scripts/fleet-restart.sh`).

**Acceptance (runtime artifact):**
- **LD-22 co-hosting parity gate:** each co-hosted strategy's entries/exits/PnL **byte-identical** to its solo run over the same data (the non-negotiable gate — co-hosting must not change behaviour).
- Live: **stream count = #accounts, not #strategies** (one user-data stream for the account); zero `-1109` across a sequential restart; all co-hosted strategies RUNNING, healthy, `[cmd-lifecycle] installed`, no deadlock (B.0.2.S6 ~90s window clean).

**Risk:** shared-clock fault coupling (one strategy's hung `on_bar` blocks siblings — mitigated: ms-scale handlers, async PG/NUI off-thread; blast radius = one account by design). **Rollback:** redeploy the per-strategy overlays (G2 flag off).

---

### G4 — 🟢 WS-reconnect hardening (#3 S3 race) + capital-sum boot contract
**Goal (a):** make per-position upnl subscriptions reconnect-safe — gate the bridge's `subscribe_quote_ticks`/`subscribe_trade_ticks` (`nui_bridge_actor.py:5335/5340`) on WS-active, retry on `RuntimeError(Cannot send text: connection not active)`, and/or rely on NT-core subscription-replay-on-reconnect (verify). Load-bearing now that more strategies depend on one shared stream. (Folds in follow-up #3 from the 2026-06-21 handover.)
**Goal (b):** fail-loud boot contract — abort node start if `SUM(co-hosted initial_equity) > account balance`; per-strategy equity isolation via `equity_snapshots` (already `strategy_id`-keyed); account balance growth does NOT rescale siblings.

**Files:** `nui_bridge_actor.py` (subscribe gating/retry) · `run.py` or `nui_pg_wiring.py` (boot capital check) · `futures_risk.py` (confirm `get_strategy_equity` reads per-strategy `initial_equity`, unchanged).

**Acceptance (runtime artifact):** an induced WS reconnect during reconciliation produces **no dropped subscriptions / no fatal** (the #3 cluster no longer fires); boot aborts with a clear operator message when the capital sum exceeds balance; per-strategy `equity_snapshots` isolation verified under a co-hosted run.

**Risk:** low-moderate. **Rollback:** revert the subscribe-gating; the capital check is fail-safe (only blocks misconfig).

---

### Stage 1 exit
WS-primary live (zero `-1003`, 24h soak) · ≤4 strategies co-hosted on one Binance account node (one user-data stream, zero `-1109`, LD-22 parity green) · reconnect-hardened · capital contract enforced. Then proceed to Stage 2.

---

## STAGE 2 — Multi-broker (Binance + Bybit + …)

> Gated on Stage 1. ~2–3 weeks. Critical path = the VenueAdapter abstraction (reconciliation/account-state/force-exit live there).

### G5 — 🟢 `run.py` adapter wiring → venue→factory map
**Goal:** replace the hardcoded Binance factory imports (run.py:1996-2006) with a `venue→(LiveDataClientFactory, LiveExecClientFactory)` map covering Binance + Bybit (+OKX). The registration loop is already parametric over `venue_key`.
**Files:** `run.py` (~30 lines). **Acceptance:** a node configured for `venue=BYBIT` registers the Bybit factories; Binance path unchanged. **Rollback:** additive — Binance untouched until a Bybit account deploys.

### G6 — 🔴 Extract `VenueAdapter` abstraction; add `BybitVenueAdapter` (critical path)
**Goal:** generalize the Binance-only `nui/sdk/venue_binance.py` (account summary, open positions, position details, recent order activity, credential load) into a `VenueAdapter` protocol with `BinanceVenueAdapter` (refactor existing) + `BybitVenueAdapter` (new). Replace `if venue == "BINANCE"` dispatch in `nui/sdk/client.py` (~lines 259/313/346) and `nui_bridge_actor.py` (~166-178/2611-2620/2673) with adapter-instance dispatch.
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
