# Phase G — WebSocket-Primary Reconciliation + Node-per-Account Co-Hosting + Multi-Broker  [SIGNED 2026-06-12 · G-LD-1 LOCKED 2026-06-23 · target design in 10a]

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** DEFINED (operator-promoted scope exists) but UNSIGNED (no canonical plan section). **Corrects the 2026-06-10 audit's "phantom/stale" label** (Expanded Scope §E4). FIRST ACTION = author a signed Phase G plan section; do NOT start implementation before B + B+ complete.
- **Milestone:** post-B+.
- **Scope (from handover 2026-06-07):** replace fleet-wide REST polling (aggregate > 6000 req/min → `-1003` IP rate-limit storms) with the user-data WebSocket stream exclusively. Targets the **`-1003`** class; pairs with **Phase E.3** IP partitioning.
- **Must couple with:**
  - **`-1109` userDataStream concurrent-connection cap** (Expanded Scope §E3) — per-account ≈8 concurrent futures streams; Phase G leans HARDER on the user-data WS, so the design must include the dedicated-IP-vs-subaccount decision + `userDataStream.start` connect-retry/backoff hardening + endpoint topology in B.1 Settings.
    > ⚠ **SUPERSEDED (10a/10c, 2026-06-23):** the "≈8 concurrent streams/account" figure here (and at §G.3 / §G.5 below) was an undocumented inference. Binance publishes **ONE `listenKey` per account** (10a §1) — the real constraint. The locked fix is **one node + one user-data stream per account** (stream cap satisfied by construction regardless of strategy count); the **≤4-strategies/account** number is justified by the per-account **order rate-limit (1,200/min under live VIP-0)** + ops blast-radius, NOT the stream cap. Treat any "≤8 streams" acceptance artifact below as superseded by "stream count = #accounts." See [`10c_PHASE_G_AUDIT.md`](10c_PHASE_G_AUDIT.md) M-1.
  - The `+` preflight + userDataStream retry hardening (does NOT solve connect-time credential/funding failures by itself).
- **Open operator decision:** dedicated egress IP vs Binance subaccount partitioning (retiring V1 is a stopgap, not the architectural fix).
- **Definition of Done (author-plan step):** a signed §G canonical section with scope, NT-core cross-check (LiveExecConfig, user-data WS adapter), acceptance criteria, rollback, and the IP-vs-subaccount decision recorded as a locked decision.
- **Kill criterion:** do not schedule Phase G implementation without the signed plan (rule: no Phase G work without a signed source).

---

## §G — SIGNED CANONICAL PLAN (authored 2026-06-12)

> **Status of this section:** SIGNED (authored, NT-core-cross-checked). One embedded decision (G-LD-1, dedicated-IP vs subaccount) is **proposed pending operator ratification** — implementation MUST NOT start until G-LD-1 is locked AND B + B+ are green-with-artifacts. This section corrects the 2026-06-10 "phantom/stale" label (it now exists and is signed) and supersedes PART 3 G-001 + PART 4 §20.6.

### §G.0 — Problem statement (evidence)

The fleet reconciles open orders/positions by **REST polling**. With ~10 strategies each running NT-core's open-order/position reconciliation (`open_check_interval_secs`, `inflight_check_interval_ms`) plus per-strategy status polls, aggregate request weight crosses Binance's **6000 req/min per-IP** ceiling → **`-1003` "Way too many requests"** IP-wide rate-limit storms (forensic capture `_forensics/2026-06-11/rate1003/`). Because the cap is **per-IP**, one noisy strategy degrades execution recovery for the whole fleet on that IP. A retry loop with no reject cooldown (Track-2: S3 R6, S7 H4) feeds the storm.

**Goal:** make the **Binance user-data WebSocket** the *primary* source of execution truth (order/position/account updates pushed, not polled), and reduce REST reconciliation to a low-frequency *safety backstop* — cutting steady-state request weight below the `-1003` ceiling. This is distinct from, and complementary to, **E-003** (IP partitioning) and the **`-1109`** stream-count cap (§E3).

### §G.1 — Scope (in / out)

**In scope:**
1. Drive order/fill/position/account state from the user-data WS (`ORDER_TRADE_UPDATE`, `ACCOUNT_UPDATE`, `listenKeyExpired`) as the primary execution-truth path.
2. Tune NT-core live reconciliation to a **backstop** cadence (raise `open_check_interval_secs`, prefer `open_check_open_only=true`, bound `reconciliation_lookback_mins`) so REST is the audit, not the heartbeat.
3. **`userDataStream.start`/`keepalive` connect-retry + exponential backoff hardening** (does NOT itself fix connect-time credential/funding failures — pairs with the `+` preflight).
4. Endpoint topology + the dedicated-IP-vs-subaccount partitioning so the fleet stays under both the `-1003` (per-IP weight) and `-1109` (≈8 concurrent futures userDataStreams per account) caps simultaneously.
5. A per-symbol **reject cooldown** primitive (closes Track-2 S3 R6 / S7 H4 — a retry loop is what *converts* a transient reject into a storm). Small, shared, lands here because it is the same root cause.

**Out of scope (explicitly):** changing signal/sizing logic; the Track-3 ghost-claim manager (separate workstream); replacing NT-core reconciliation entirely (we *tune* it, we do not delete it — it remains the correctness backstop per rule "no abstraction/removal before the replacement is proven").

### §G.2 — NT-core cross-check (verified against installed nautilus 1.224.0, 2026-06-12)

`LiveExecEngineConfig` exposes exactly the reconciliation knobs this plan tunes (verified by introspection):
`reconciliation`, `reconciliation_lookback_mins`, `reconciliation_instrument_ids`, `reconciliation_startup_delay_secs`, `inflight_check_interval_ms`, `inflight_check_threshold_ms`, `inflight_check_retries`, `open_check_interval_secs`, `open_check_open_only`, `open_check_lookback_mins`, `open_check_threshold_ms`, `open_check_missing_retries`.
`BinanceExecClientConfig` exposes `base_url_ws_stream` (+ `recv_window_ms`, `use_trade_lite`) — the Binance adapter already consumes the user-data WS internally via its listen-key lifecycle; Phase G's lever is **configuration + backstop cadence + connection hardening on top of the existing adapter**, NOT a new WS client. **This confirms the fix is config/tuning + a thin hardening layer, not a rewrite — consistent with rule 5 (no new abstraction before deletion is proven).** The `open_check_open_only=true` + raised `open_check_interval_secs` path is the single highest-leverage REST-weight reduction.

### §G.3 — Design (high level)
- **Primary truth = user-data WS** (already wired in the Binance adapter); verify NT-core treats pushed `ORDER_TRADE_UPDATE`/`ACCOUNT_UPDATE` as authoritative and that our bridge does not *also* REST-poll the same state.
- **Backstop = NT-core reconciliation at low cadence** (e.g. `open_check_interval_secs` raised from default to a backstop value; `open_check_open_only=true`; startup reconciliation retained). Exact values set in B.1 Settings and tuned under soak.
- **Connection hardening:** listen-key keepalive + reconnect with capped exponential backoff + jitter; on `listenKeyExpired`, re-key and resubscribe without a full restart; surface WS-connected state into the RC-005 health contract (`bridge_connected`).
- **Cap arithmetic:** ≤8 concurrent futures userDataStreams per account (`-1109`); fleet REST weight per IP < 6000/min (`-1003`). The partitioning decision (G-LD-1) chooses how the ~10 strategies are distributed across accounts/IPs to satisfy both.
- **Reject cooldown:** per-(symbol,strategy) suppression window after a venue reject, so a LOT_SIZE/min-notional/`-2019` reject does not re-fire every bar.

### §G.4 — G-LD-1 — LOCKED 2026-06-23 (operator-ratified)

> **SUPERSEDED.** The original A/B/C framing below assumed partitioning *within* one Binance account (dedicated-IP vs subaccount). Live-API research (2026-06-23) established that Binance Futures issues **one `listenKey` per account**, which reframes the fix. **G-LD-1 is now LOCKED** and the full target architecture is in the companion design [`10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md`](10a_PHASE_G_DESIGN_MULTIBROKER_NODE_MODEL.md).

**LOCKED decision:** **No Binance subaccounts.** Partition by **broker-account**; **≤4 strategies/Binance-account** (≤5/broker); **one NT node + one user-data stream per account** (co-hosting that account's strategies); per-account dedicated egress IP is an **optional** `-1003` headroom sub-option. Capital: **per-strategy isolation** via `equity_snapshots` with a boot contract `SUM(initial_equity) ≤ account balance`. Rationale: `-1109` is fixed structurally by one-stream-per-account (node co-hosting), `-1003` by WS-primary reconciliation; broker-level partitioning gives stronger isolation than subaccounts (separate listenKeys/IP-budgets/order-limits, no shared parent-account ceiling). **Implementation remains hard-gated; Stage 1 starts only on operator go (see 10a §7).**

**Original options (frozen, superseded):**
- **(A) Dedicated egress IP(s)** — splits `-1003` per-IP weight; does NOT relieve the `-1109` per-*account* stream cap.
- **(B) Binance subaccount partitioning** — splits both caps; shares the parent-account aggregate order ceiling; higher ops complexity.
- **(C) Both** — subaccounts each on a dedicated IP (max headroom, max complexity).

### §G.5 — Acceptance criteria (Done = runtime-evidence artifact, rule 1)
1. Steady-state Binance REST request weight per IP measured **< 6000/min** under full-fleet load for ≥24h with **zero `-1003`** (artifact: rate-limit telemetry capture vs the `_forensics/2026-06-11/rate1003/` baseline).
2. Order/fill/position state transitions observed to arrive via the **WS push path** (not the REST backstop) for a representative trade lifecycle (artifact: bridge log trace showing WS-sourced `ORDER_TRADE_UPDATE` ahead of any reconciliation poll).
3. **Zero `-1109`** "Invalid account"/stream-cap errors across a full sequential fleet (re)start respecting the chosen partition (artifact: `_forensics/uds_cap/` follow-up showing ≤8 streams/account).
4. A forced `listenKeyExpired` + WS drop **recovers without a strategy restart** (artifact: fault-injection log).
5. Reject cooldown proven: an injected reject does **not** produce a same-symbol retry storm (artifact: test + log).
6. NT-core reconciliation backstop still catches a deliberately-introduced divergence (artifact: it flags an out-of-band position) — proves we tuned, not blinded, the safety net.

### §G.6 — Rollback
- All changes are config (`LiveExecEngineConfig`/`BinanceExecClientConfig` values in B.1 Settings) + a thin hardening/cooldown layer behind flags. Rollback = restore the prior reconciliation cadence values and disable the cooldown flag; no schema change, no data migration. The backstop reconciliation path is never removed, so reverting cadence fully restores pre-G behaviour.

### §G.7 — Sequencing & kill criterion
- **Predecessors (hard):** B complete (M5/M6) → B+ complete; G-LD-1 locked. Pairs with E-003 (IP partitioning) and §E3 (`-1109` cap).
- **Kill criterion:** if WS-primary cannot be proven to carry execution truth without REST (acceptance #2 fails) within the soak budget, STOP and escalate — do not ship a half-WS/half-REST path that still storms `-1003`.

---

## Carried verbatim from canonical master — Expanded Scope §E4 (Phase G reconciliation). Full original scope: memory `handover_2026_06_07_phase_b_first_next_session.md` §3 + `followup_queue_2026_06_08.md`.

### §E4 — Phase G reconciliation: "phantom" → "defined-but-unsigned"

The 2026-06-10 audit marked Phase G phantom because no *signed* Phase G doc existed in the repo. That is half-right: the operator **formally promoted "Binance WebSocket-exclusive reconciliation" to Phase G** (handover 2026-06-07, sequenced after B+) to address the **`-1003`** class (fleet REST polling > 6000/min → IP rate-limit storms) by using the user-data WebSocket exclusively. **Correct status: Phase G is DEFINED (scope exists) but UNSIGNED (no canonical plan section).** Action: **author a signed Phase G section** (pairs with E-003 IP-partitioning; couples with the §E3 `-1109` cap + a connect-retry/backoff hardening; includes the dedicated-IP-vs-subaccount decision) before scheduling any Phase G implementation. Do NOT start Phase G before B + B+ complete. This supersedes PART 3 G-001 and PART 4 §20.6.

---

> The two PARTS below are the source documents, carried **verbatim and unmodified** for full detail and forensic continuity. Per the PRECEDENCE RULE, where they conflict with the active layer above (especially on live-fleet restarts/soaks, the per-strategy "preserve behavior" default, and Phase G status), **the active layer wins.**


---
