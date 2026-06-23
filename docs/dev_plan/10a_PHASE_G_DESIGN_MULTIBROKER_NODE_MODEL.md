# Phase G v2 — Target Architecture: WS-Primary Reconciliation + Node-per-Account Co-Hosting + Multi-Broker

**Status:** DESIGN — authored 2026-06-23, NT-core-cross-checked + live-API-verified. Companion to the signed [`10_PHASE_G.md`](10_PHASE_G.md) (§G), which it **extends** (G-LD-1 is now LOCKED here; see §6). Operator-directed scope expansion: Phase G grows from "WS-exclusive reconciliation" to "WS-primary reconciliation **+ node-per-account co-hosting + multi-broker venue abstraction**."

> ⚠ **AUDITED 2026-06-23 — read [`10c_PHASE_G_AUDIT.md`](10c_PHASE_G_AUDIT.md) before implementing.** A 4-lens adversarial + NT-core audit found the engine assumptions sound but surfaced a **🔴 CRITICAL safety gap** and several understated claims. Headlines that modify this design:
> - 🔴 **The "per-strategy capital isolation" model (§8 / capital decision above) is an accounting fiction over a SHARED cross-margin liquidation surface.** The live co-hosting candidates (S4/S5/S8/S11) set no margin type → inherit Binance **CROSS** margin → one strategy's drawdown can liquidate a sibling's positions; `SUM(initial_equity) ≤ balance` constrains neither leverage nor the shared maintenance-margin threshold; `margin_ratio_ok` is dead code. **G3 is BLOCKED until margin mode is forced ISOLATED + a real account-margin gate exists** (10c §1, §6).
> - 🟠 The bridge is **single-strategy as-built** (co-hosting needs a multi-strategy bridge refactor — 10c H-1); the ownership-token filter is **unsafe on shared accounts** so co-hosting makes the 2026-06-21 mislabel class the *default*, not "reduced" (10c H-2, contra §3.3 below); same-class co-hosting **crashes** without explicit unique ids (H-3); `cache.*` calls default **cross-strategy-visible** (H-4).
> - 🟠 G1's "demote REST" is **mis-sized**: NT 1.224 **discards the WS position payload** so positions still need REST `positionRisk` (H-5); the `-1003` root cause is **unverified** (recon may already be off/scoped live — H-6).
> - 🟠 Multi-broker "no rework" claims are **false** (hardcoded `'BINANCE'` SQL writers + `-PERP`/`.BINANCE` checks; `venue_binance.py` is 100% Binance-shaped → G6 ~10–15d, Stage 2 ~4–6 wks; Bybit has **no listenKey constraint** so node-per-account is Binance-specific — 10c H-7).
> - ⚠ **Live runs the `local` vendored-patched core, not the pristine wheel**; the SDK build-mode default (`vendor`) silently disables reconciliation off the start.sh path (10c §0).

**Operator decisions locked (2026-06-23):**
- **G-LD-1:** NO Binance subaccounts. Partition by **broker-account**; **≤4 strategies/Binance-account** (≤5/broker generally); **one user-data stream per account** via node co-hosting; optional per-account dedicated egress IP for `-1003` headroom.
- **Node granularity:** **one NT node per broker-account**, co-hosting that account's ≤4 strategies.
- **Capital model:** **per-strategy isolation** — boot contract `SUM(initial_equity) ≤ account balance`; each strategy sizes off its own allocation + its own tracked P&L (`equity_snapshots`, keyed by `strategy_id`); account-level balance growth does NOT rescale siblings.

> **Why this exists.** The signed §G proposed dedicated-IP-vs-subaccount as the partitioning axis. Live-API research (2026-06-23) established the decisive constraint — Binance Futures issues **one `listenKey` per account** — which reframes the whole problem: the fix is not subaccounts but (a) collapsing each account's strategies into **one node with one user-data stream** (`-1109`), and (b) making the user-data WS the primary execution-truth source so REST falls below the per-IP cap (`-1003`). Partitioning at the **broker** layer (Binance + Bybit + …) then makes both caps non-binding by construction, because each exchange is an independent rate-limit domain.

---

## 1. Evidence base (verified)

**Binance USDⓈ-M Futures live limits** ([rate-limits FAQ](https://www.binance.com/en/support/faq/detail/281596e222414cdd9051664ea621cdc3) · [general-info](https://developers.binance.com/docs/derivatives/usds-margined-futures/general-info) · [user-data-streams](https://developers.binance.com/docs/derivatives/usds-margined-futures/user-data-streams) · [ws-market-streams](https://developers.binance.com/docs/derivatives/usds-margined-futures/websocket-market-streams)):
- **REQUEST_WEIGHT: 2,400/min per IP**; **RAW_REQUESTS** count limit (the fleet's `-1003` cited 6,000/min on its IP). Both per-IP.
- **Orders: 1,200/min + 300/10s per account** (VIP 0; scales with 30-day volume). A fresh live account = VIP 0 (tightest tier).
- **User-data stream: ONE `listenKey` per account** ("POST on an account with an active listenKey returns the currently active listenKey"), 60-min validity, keepalive via PUT. ← the decisive constraint.
- **Market-data WS: 1,024 streams/connection, 10 incoming msgs/s, 24h forced disconnect, ping every 3 min.**
- Demo and live share the same documented numbers; live is equal-or-tighter (VIP 0 + busier books). Streaming limits are identical demo↔live.

**Fleet today** (single Binance demo account, single egress IP `92.96.40.138`): 6 live strategies, each its own container → its own NT node → its own user-data stream → the observed `-1003` (per-IP REST storm, `_forensics/2026-06-11/rate1003/`) and `-1109` ("Invalid account", `_forensics/2026-06-11/uds_cap/`).

**NautilusTrader 1.224.0:** engine is multi-venue (native Binance, Bybit, OKX, Kraken, Deribit, IB adapters — [integrations](https://nautilustrader.io/docs/latest/integrations/)). `TradingNodeConfig.strategies` is a **list**; one data client + one exec client per venue serve all strategies in a node. `run.py:1881-1887` already builds the list — with exactly one element today.

---

## 2. Target architecture

**Unit of deployment = one NT node per broker-account**, co-hosting that account's ≤4 strategies in one container.

```
┌─ Binance account A (1 container = 1 NT node) ──────────────┐
│   1 venue data client + 1 exec client (BINANCE)            │
│   → 1 user-data WS stream  → 1 bridge actor (atomic recon) │
│   → market-data subs = union of instruments (≤1024/conn)   │
│   hosts: S6, S8, S4, S5   (each: own NUI client + PG ident  │
│                             + health file, keyed strategy_id)│
└────────────────────────────────────────────────────────────┘
┌─ Bybit account B (1 container = 1 NT node) ────────────────┐
│   BybitVenueAdapter · 1 user-data stream · ≤5 strategies   │
└────────────────────────────────────────────────────────────┘
        … additional broker-accounts, each independent …
```

**Per-node consolidation (vs today's per-strategy):**

| Component | Today (per strategy) | Target (per account-node) | Source |
|---|---|---|---|
| User-data WS stream | N | **1** | run.py exec-client per venue |
| Exec client / venue data client | N | **1/venue** | run.py:1802-1836 |
| Market-data subscriptions | N (dup) | **1/instrument** (union) | bridge/strategy on_start |
| Bridge actor | N | **1** | run.py:1902-1911 (ImportableActorConfig, per node) |
| NUI client / PG identity / health file | N | **N** (per `strategy_id`) | client.py on_start; `/tmp/{sid}_health` |

Bridge, manager, PG `strategies` table, dashboard, and health files are keyed by `strategy_id` (not process) — co-hosting is transparent to observability; health-file races are eliminated (one process per `strategy_id`).

---

## 3. Methodology — how the system functions

1. **Execution truth (the §G core):** each account-node opens **one user-data WS**; the venue pushes order/position/account updates; the single bridge **demuxes by `strategy_id`/position-prefix** to co-hosted strategies. REST → low-frequency backstop. Kills `-1003` (per-IP REQUEST_WEIGHT < 2,400/min). Partition-independent.
2. **Market data:** node subscribes once per instrument across the union of its strategies (≤1,024 streams/conn, ≤10 incoming msg/s). **Staged subscription** on connect/reconnect (see §5 — folds in the #3 S3 reconnect-race fix).
3. **Reconciliation & kill-switch:** the bridge does **one atomic per-account fetch** (`venue_*.fetch_open_positions`) and classifies all co-hosted positions in a single pass. Because the node owns every strategy on the account, the `cross_strategy_orphan` ambiguity that caused the 2026-06-21 NULL-pnl mislabel is **structurally reduced** — no foreign-sibling guesswork within a node, no duplicate/flip-flopping fetches. `STRATEGY_PREFIX_TOKENS` still attributes positions to strategies *within* the account; *across* accounts/brokers attribution is naturally partitioned.
4. **Capital (locked model):** boot contract `SUM(co-hosted initial_equity) ≤ account balance`, validated at startup (fail-loud). Each strategy sizes off its own `initial_equity` + its own P&L via `equity_snapshots` (already `strategy_id`-keyed); an account-level balance bump does NOT rescale siblings (prevents silent over-leverage; preserves current `futures_risk.get_strategy_equity` semantics).
5. **Brokers = independent limit domains:** Binance, Bybit, OKX each have separate listenKeys, IP budgets, order limits. Fleet = set of account-nodes across brokers (≤5 strategies/broker) → streaming limits non-binding by construction. No subaccounts.

---

## 4. Limits satisfied by construction

| Limit | Mechanism |
|---|---|
| `-1109` (1 listenKey/account) | one user-data stream per account-node → impossible to exceed |
| `-1003` (per-IP weight 2,400/min; raw 6,000/min) | WS-primary recon → REST backstop; optional per-account dedicated IP for headroom |
| Market-data WS (1,024 / 10 msg-s / 24h) | union of co-hosted instruments ≪ 1,024; staged subscribe ≤10 msg/s; 24h reconnect handled |
| Orders (1,200/min, 300/10s per account) | ≤4 signal-driven strategies/account ≪ budget |

---

## 5. Stability design

- **Fault granularity = the account-node.** NT's clock is node-shared, so a hung `on_bar` blocks co-hosted siblings — therefore the account-node is the *correct* boundary: blast radius = one account's ≤4 strategies, never the whole fleet (the one-giant-node extreme is rejected). Mitigations already present: ms-scale handlers; async PG/NUI off the strategy thread.
- **Process isolation:** one container per account → a crash/OOM takes down only that account; other accounts/brokers keep trading.
- **WS reconnect robustness (folds in #3 S3 race):** the bridge's per-position upnl subs must gate on WS-active and replay on reconnect (NT-core subscription-replay verified), because more strategies now depend on one shared stream. `RuntimeError(Cannot send text: connection not active)` (`nui_bridge_actor.py:5335/5340`) must be retried/queued, not dropped.
- **Atomic reconciliation** removes the duplicate-fetch/flip-flop races behind the orphan-mislabel incident class.

---

## 6. G-LD-1 — LOCKED (supersedes §G.4 proposal)

**Decision (2026-06-23):** Reject (A)/(B)/(C) as originally framed (they assumed IP-vs-subaccount within one Binance account). **Lock:** partition by **broker-account**, **≤4 strategies/Binance-account** (≤5/broker), **one node + one user-data stream per account**; per-account dedicated egress IP is an **optional** `-1003` headroom sub-option, not required. Binance subaccounts are NOT used (broker-level partitioning gives stronger isolation — separate listenKeys/IP-budgets/order-limits — without the parent-account aggregate-ceiling that subaccounts share).

---

## 7. Build scope (sized from the coupling map)

**Stage 1 — Binance, now (extends signed §G):**
1. **WS-primary reconciliation** (signed §G core) — kills `-1003`. *Heavy correctness work; full §1 2×2; no live deploy without operator gate.*
2. **`run.py` multi-strategy support** — accept a strategies list / multiple `--config` (today hardcodes one, `run.py:1881-1887`). Behind a flag; default stays 1-strategy for rollback (LD-31). *Small.*
3. **Co-host the ≤4 Binance strategies in one node** → 1 user-data stream → `-1109` eliminated. **LD-22-style parity gate: each strategy byte-identical co-hosted vs solo.** *Moderate + parity.*
4. **#3 WS-reconnect hardening** + **capital-sum boot contract** (fail-loud `SUM(initial_equity) ≤ balance`). *Small.*

**Stage 2 — multi-broker (~2–3 weeks; gated after Stage 1 proves out):**
5. `run.py` adapter wiring → `venue→(DataFactory,ExecFactory)` map (loop already parametric; ~30 lines). *Small.*
6. Extract `VenueAdapter` abstraction from `venue_binance.py`; add `BybitVenueAdapter`. **Critical path** (reconciliation/account-state/force-exit live here; full 2×2, demo-before-live). *~5–7d.*
7. Per-broker secrets/keys across overlays + generic credential loader. *~3–4d.*
8. Deploy: one node per broker-account, ≤5 strategies/broker.

**Already venue-parametric (no rework):** PG schema (`venue` columns), kill-switch tokens (`strategy_id`-scoped), symbol/instrument format (`.VENUE`), manager/PG/health model.

---

## 8. Acceptance (Done = runtime-evidence artifact, rule 1)

Inherits §G.5 (zero `-1003` per IP < 6,000/min for ≥24h; WS carries execution truth without REST; zero `-1109`) **plus**:
- **Co-hosting parity:** each co-hosted strategy's entries/exits/PnL byte-identical to its solo run over the same data (LD-22 gate).
- **One user-data stream per account** confirmed live (artifact: stream count = #accounts, not #strategies).
- **Capital contract** enforced: boot aborts fail-loud if `SUM(initial_equity) > balance`; per-strategy `equity_snapshots` isolation verified.
- **Multi-broker (Stage 2):** a Bybit account-node trades alongside a Binance account-node, each within its own limit domain, no cross-contamination.

## 9. Rollback & kill criterion

- **Rollback:** Stage-1 step 2 flag defaults to 1-strategy/node (today's model); revert = flip the flag + redeploy per-strategy overlays. Stage-2 venue adapter is additive (Binance path unchanged until a Bybit account is deployed).
- **Kill criterion:** if co-hosting cannot be proven parity-clean (§8) within the soak budget, STOP — do not ship a co-hosted node whose strategies drift from solo behaviour. If WS-primary can't carry execution truth without REST (§G.7), STOP — do not ship a half-WS/half-REST path that still storms `-1003`.

---

*Companion to `10_PHASE_G.md`. Implementation remains hard-gated: Stage 1 starts only on operator go; each deploy is operator-gated; forensic-capture before any destructive runtime change.*
