# NT-V3 Reconciliation & Position-Truth Architecture

_Status (2026-05-01): WS-2 implementation in progress — INTERIM design that is succeeded by WS-3 (NT-core canonical PG persistence). See §12 below for the end-state and [BUILD_PROCESS.md](BUILD_PROCESS.md) for sequencing._

_Cross-references:_

- [BUILD_PROCESS.md](BUILD_PROCESS.md) — single entry point for all active workstreams (WS-1 / WS-2 / WS-3)
- [ARCHITECTURE.md](ARCHITECTURE.md) — overall system context
- [STORAGE_TIERING.md](STORAGE_TIERING.md) — hot/warm/cold tiering of the PG tables this design relies on
- [RECONCILIATION_PLAN.md](RECONCILIATION_PLAN.md) — staged checkbox plan implementing this architecture (interim)
- the NT-core-native architecture mandate (V2 dev repo, internal audit doc) — the directive this design honors
- [SDK_INTEGRATION.md](SDK_INTEGRATION.md) — SDK-level position-close API that already routes through NT primitives

---

## 1. The mandate

Per the NT-core-native architecture mandate (V2 dev repo, internal audit doc), all exchange interaction must live inside NautilusTrader core. Position state, fill ledgers, and reconciliation must use NT-native primitives — never custom DB-driven reconciliation.

Operationally this means:

- **Strategy state of truth**: `NT Cache` (in-memory, populated by `ExecutionEngine` from venue execution-client events).
- **Venue state of truth**: `PositionStatusReport` events flowing through the `BinanceExecutionClient` adapter into `ExecutionEngine`, which already reconciles them into `Cache`.
- **PG tables**: downstream projections only. They are written-through from Cache events for UI/audit/analytics; they are never read back as the authoritative state.
- **Reconciliation**: delegated to NT's own `ExecutionEngine.reconcile_state()` flow. Our code triggers it (timer) and projects the resulting Cache state into PG.

---

## 2. The three-truth problem (current state)

The existing implementation treats PG `live_trades` as a parallel source of truth alongside the NT Cache and the venue. A custom reconciler in [`strategies/shared/position_reconciler.py`](../../Nautilus_Strategies/strategies/shared/position_reconciler.py) compares all three via JSONB blobs in `reconciliation_log`. When any disagree, it tries to mediate — and one of those code paths (`MISSED_INSERTED`) auto-adopts every Binance balance into PG with the running strategy's `strategy_id`, regardless of whether the strategy ever traded that asset.

```text
  ┌────────────── CURRENT (WRONG) ARCHITECTURE ───────────────┐

  ┌────────────────┐    ┌────────────────┐    ┌────────────────┐
  │   Binance      │    │    NT Cache    │    │ PG live_trades │
  │   (venue)      │    │  (in-memory)   │    │   (custom)     │
  │  TRUTH-A       │    │  TRUTH-B       │    │  TRUTH-C       │
  └────────┬───────┘    └────────┬───────┘    └────────┬───────┘
           │                     │                     │
           │   PositionStatus    │   reconcile_state() │
           │     Report          │    (NT-native,      │
           │                     │     UNUSED)         │
           │                     │                     │
           └──────────┬──────────┴─────────────────────┘
                      ▼
            ┌──────────────────────┐
            │  CUSTOM RECONCILER   │
            │  position_reconciler │
            │       .py            │
            │                      │
            │  • walks venue list  │
            │  • for each pos:     │
            │    if symbol in      │
            │      managed_set →   │
            │       AUTO-ADOPT  ◄─── THE BUG
            │  • managed_set =     │
            │      pg_open ∪       │
            │      nt_open ∪       │
            │      recent_closures │
            │   (sticky / ping-    │
            │    pongs forever)    │
            └──────────────────────┘
```

### Concrete failure observed (2026-04-30)

For `ns4dca_ctl_binance_nt` symbol `ZRO` we observed **7 `reconciled_closed` rows + 1 fresh `open` row** in `live_trades` over 11 days — a single symbol cycled adopt → flag → close → re-adopt seven times. Same pattern across AAVE, AXL, BLUR, FIL, STRK, USDC, USDTUSD. Worse: stablecoins (USDC, USDT-USD demo cash) were adopted as positions because the spot adapter emits one `PositionStatusReport` per non-zero asset balance, and the custom reconciler had no quote-currency exclusion.

### Why this happened

Three contributing causes:

1. **Wrong source-of-truth selection.** `live_trades` was treated as authoritative for "what the strategy owns," even though every `live_trades` row should derive from a Cache `Position` event. When the two diverged, we wrote logic to "fix" PG by walking the venue.
2. **No evidence requirement.** `MISSED_INSERTED` adopts based on universe membership, not fill history.
3. **No closed-state dominance.** A row in `live_trades` with `status='reconciled_closed'` should mean "the strategy is on record as flat for this (symbol, dir)" until a new BUY fill occurs. The reconciler ignored the closed history.

---

## 3. First principles (target state)

| Principle | Implication |
| --- | --- |
| **NT Cache is the single source of strategy-side truth.** | The bridge reads `cache.positions_open(strategy_id=...)`. Nothing else. |
| **PositionStatusReport is the venue feeder.** | Already in place. The bridge keeps the in-memory dict refreshed and triggers `GenerateExecutionMassStatus` every minute. NT's `ExecutionEngine` reconciles cache↔venue natively. |
| **PG tables are downstream projections.** | Bridge writes through on Cache events. Nothing reads PG to decide ownership. |
| **No custom reconciler.** | Delete `position_reconciler.py`'s OR-chain logic. Replace with: trigger NT's recon, then UPSERT Cache state into PG. |
| **Stablecoin guard at the bridge boundary.** | Skip stablecoin asset reports before they enter `_native_position_reports`. |
| **Recovery is NT-Cache-rebuild, not PG-restore.** | If PG dies, the bridge re-projects from Cache. If Cache dies, NT rebuilds it from venue on startup (the storage tier protects PG state for UI/audit, not for reconciliation truth). |

---

## 4. The whole system (target architecture)

```text
                          ┌──────────────────────────────────────┐
                          │           OPERATOR (browser)         │
                          │  http://localhost:8095               │
                          └─────────────────┬────────────────────┘
                                            │ HTTPS / JWT
                                            ▼
                          ┌──────────────────────────────────────┐
                          │       NT-V3 MANAGER (FastAPI)        │
                          │                                      │
                          │  • REST API (read-only on PG)        │
                          │  • SSE stream (live events)          │
                          │  • Command router (button → NT cmd)  │
                          │  • SQLite WAL (sessions, ui_state)   │
                          └────────┬─────────────────────────────┘
                                   │ LISTEN/NOTIFY  +  read-only SQL
                                   ▼
   ┌───────────────────────────────────────────────────────────────────┐
   │                       PostgreSQL 16  (HOT TIER)                   │
   │                                                                   │
   │   PROJECTION TABLES (write-through from bridge, read by manager): │
   │     live_trades         ← intent ledger (one row / lifecycle)     │
   │     order_events        ← NT order-event audit log                │
   │     reconciliation_log  ← sparse recon-action audit (JSONB)       │
   │     equity_snapshots    ← UI-displayed capital trail              │
   │     portfolio_stats     ← persistent (no retention)               │
   │     nui_*               ← manager-owned UI/audit tables           │
   │                                                                   │
   │   DEPRECATED / EMPTY (to be dropped — see RECONCILIATION_PLAN):   │
   │     fills                  (zero writes anywhere)                 │
   │     position_snapshots     (zero writes)                          │
   │     position_check_events  (zero writes)                          │
   │     reconciliation_events  (zero writes)                          │
   └────────┬───────────────────────────────────────┬──────────────────┘
            │                                       │
            │  pgBackRest WAL stream (host)         │  Parquet cold writer
            │  → /var/backup/pg/   (Stage 3)        │  → ${COLD_PATH}/  (Stage 4)
            ▼                                       ▼
   ┌────────────────────┐                  ┌────────────────────┐
   │ pgBackRest archive │                  │ Parquet cold tier  │
   │ host process       │                  │ host cron          │
   │ ms RPO             │                  │ tool-independent   │
   │ (live redundancy)  │                  │ (long-term)        │
   └────────────────────┘                  └────────────────────┘
                                       (see STORAGE_TIERING.md)

            ▲ writes              ▲ writes              ▲ writes
            │                     │                     │
   ╔════════╧═════════════════════╧═════════════════════╧═════════╗
   ║                  STRATEGY CONTAINER (per strategy)            ║
   ║                                                               ║
   ║   ┌──────────────────────────────────────────────────────┐   ║
   ║   │            NUI Bridge Actor (our code)               │   ║
   ║   │                                                      │   ║
   ║   │  Subscribes to NT MessageBus:                        │   ║
   ║   │    events.position.opened    →  INSERT live_trades   │   ║
   ║   │    events.position.changed   →  UPDATE live_trades   │   ║
   ║   │    events.position.closed    →  UPDATE live_trades   │   ║
   ║   │    events.order.*            →  INSERT order_events  │   ║
   ║   │                                                      │   ║
   ║   │  Reconcile timer (60 s):                             │   ║
   ║   │    1. publish GenerateExecutionMassStatus            │   ║
   ║   │    2. wait for Cache to settle                       │   ║
   ║   │    3. project cache.positions_open() → PG            │   ║
   ║   │       (close orphan PG rows, never auto-adopt)       │   ║
   ║   │                                                      │   ║
   ║   │  STABLECOIN GUARD:                                   │   ║
   ║   │    drop PositionStatusReport for                     │   ║
   ║   │      USDC / USDT / BUSD / FDUSD / DAI / TUSD         │   ║
   ║   └────────────────────────┬─────────────────────────────┘   ║
   ║                            │ NT MessageBus (event spine)     ║
   ║                            ▼                                  ║
   ║   ┌──────────────────────────────────────────────────────┐   ║
   ║   │                  NT MessageBus                       │   ║
   ║   │  Topics: events.position.* / events.order.* /        │   ║
   ║   │          commands.trading.{venue} / data.bars.* etc. │   ║
   ║   └──┬─────────────────────┬─────────────────────────┬───┘   ║
   ║      │                     │                         │       ║
   ║      ▼                     ▼                         ▼       ║
   ║  ┌─────────┐       ┌──────────────────┐    ┌─────────────────┐║
   ║  │Strategy │       │  ExecutionEngine │    │   NT Cache      │║
   ║  │code     │ ────▶ │                  │ ──▶│ ◄── TRUTH ──    │║
   ║  │(S1,S11) │ orders│ • routes orders  │    │                 │║
   ║  │         │       │ • applies fills  │    │ positions_open()│║
   ║  │ on_     │ ◄──── │ • reconcile_     │ ◄──│ position(id)    │║
   ║  │ position│ events│   state()        │    │ orders_for_pos()│║
   ║  │ on_bar  │       │   (NT-native     │    │ events history  │║
   ║  │         │       │    venue↔cache   │    │                 │║
   ║  │         │       │    reconciler)   │    │                 │║
   ║  └─────────┘       └────────┬─────────┘    └─────────────────┘║
   ║                             │ orders / mass-status            ║
   ║                             ▼                                  ║
   ║   ┌──────────────────────────────────────────────────────┐   ║
   ║   │      BinanceExecutionClient  (NT adapter)            │   ║
   ║   │                                                      │   ║
   ║   │  • REST + WebSocket to demo-api / api / fapi         │   ║
   ║   │  • emits PositionStatusReport per venue position     │   ║
   ║   │  • ExecutionMassStatus on demand                     │   ║
   ║   │  • OrderFilled / Rejected / etc.                     │   ║
   ║   └────────────────────────┬─────────────────────────────┘   ║
   ╚════════════════════════════╪══════════════════════════════════╝
                                │ HTTPS / WSS
                                ▼
                       ┌────────────────────┐
                       │   Binance venue    │
                       │ demo-api.binance   │
                       │ api.binance.com    │
                       │ fapi.binance.com   │
                       └────────────────────┘
```

### Key reading

- The **truth source** for "what does this strategy own?" is `NT Cache`. Everything below it (PG, manager, browser) is a downstream view.
- The **truth source** for "what does Binance show?" is the venue itself, surfaced into NT via `PositionStatusReport`. NT's `ExecutionEngine` already reconciles that into `Cache` natively — we don't need to do it ourselves.
- Our code (the bridge) **only writes**: it projects Cache events into PG. It does not read PG to make decisions.

---

## 5. Component breakdown

### 5.1 NT Cache (truth)

In-memory store inside the strategy process.

| Method | Returns |
| --- | --- |
| `cache.positions_open(strategy_id=...)` | All open `Position` objects for a strategy |
| `cache.position(position_id)` | One `Position` |
| `cache.orders_for_position(pid)` | All `Order` objects (incl. fills as events) |
| `cache.position_for_order(client_oid)` | Linked position |

Each `Position` carries: `.strategy_id`, `.signed_decimal_qty()`, `.avg_px_open`, `.avg_px_close`, `.realized_pnl`, `.events` (causal list of `OrderFilled` events).

This **replaces** the role we had been giving to `live_trades` for ownership decisions.

### 5.2 NT ExecutionEngine

Owns:
- Order routing to venue clients
- `reconcile_state()`: pulls `ExecutionMassStatus` from each venue, applies corrective `OrderFilled`s to bring `Cache` in line with venue truth — **only when it can verify the fill via venue order history**. This is NT's own evidence check.

We trigger it via `GenerateExecutionMassStatus` published on the message bus.

### 5.3 NT MessageBus

Event spine. Topics we subscribe to:

```text
events.position.opened           → INSERT live_trades row (new lifecycle)
events.position.changed          → UPDATE live_trades (qty, avg_px, peak_qty)
events.position.closed           → UPDATE live_trades (status='closed', exit_*)
events.order.initialized         → INSERT order_events row
events.order.submitted           → INSERT order_events row
events.order.accepted            → INSERT order_events row
events.order.filled              → INSERT order_events row
events.order.rejected/cancelled  → INSERT order_events row
```

Topics we publish to (for triggering reconciliation):

```text
commands.trading.{client_id}     → GenerateExecutionMassStatus
```

### 5.4 NUI Bridge Actor

Our code in [`strategies/shared/nui_bridge_actor.py`](../../Nautilus_Strategies/strategies/shared/nui_bridge_actor.py). Two responsibilities:

1. **Project Cache events into PG** (write-through). Pure event-handler logic.
2. **Run a 60 s reconciliation timer** that:
   - Triggers `GenerateExecutionMassStatus` (already happening)
   - Reads `cache.positions_open()` after NT settles
   - Projects to PG: insert any cache-open positions missing from PG; close any PG-open rows missing from cache
   - **Never reads venue directly**. Never auto-adopts based on venue snapshots.

And **stablecoin guard** at the bridge boundary, before reports reach `_native_position_reports`:

```python
def _capture_native_position_report(self, report):
    sym = str(report.instrument_id.symbol.value).upper()
    if any(sym.startswith(s) for s in
           ("USDC","USDT","BUSD","FDUSD","DAI","TUSD","USDTUSD")):
        return
    # … existing capture logic
```

### 5.5 BinanceExecutionClient (NT adapter)

NT-shipped, configured via the strategy's compose env. Currently failing on demo with HTTP 400 (account-summary fetch). **Stage 0 of the plan diagnoses and fixes this.**

### 5.6 PG tables — projection-only roles

| Table | Source-of-truth? | Role | Written by |
| --- | --- | --- | --- |
| `live_trades` | **No** | Intent ledger projection (one row per lifecycle) | Bridge on Cache events |
| `order_events` | **No** | NT event audit log | Bridge on order events |
| `reconciliation_log` | **No** | Sparse recon-action audit (JSONB) | Bridge on recon actions |
| `equity_snapshots` | **No** | UI capital trail | Bridge / strategy callback |
| `portfolio_stats` | **No** | Aggregated UI stats | Computed periodically |
| `nui_*` | Manager-owned | UI / audit / heartbeat | Manager |
| `fills` | **N/A** — drop | Empty | (none) |
| `position_snapshots` | **N/A** — drop | Empty | (none) |
| `position_check_events` | **N/A** — drop | Empty | (none) |
| `reconciliation_events` | **N/A** — drop | Empty | (none) |

### 5.7 Adjacent component: market data updater (out of scope for WS-2)

The `nt-v3-binance-data-updater` container is a **separate writer** to the marketdata side of PG. It does not touch reconciliation, the bridge, the Cache, or the trading-ops tables. This refactor (WS-2) is therefore explicitly scope-bounded to exclude it. It is documented here so future readers don't mistake it for part of the reconciliation path.

```text
                Binance public REST endpoints
                (klines, fundingRate, market caps — NO AUTH)
                                  │
                                  │  scheduled REST polls
                                  │  (fixed UTC slots)
                                  ▼
        ┌────────────────────────────────────────────────────────┐
        │     CONTAINER:  nt-v3-binance-data-updater             │
        │                                                        │
        │  • binance_data_refresh_loop.sh   (host-cron-style)    │
        │  • fetch_data.py  (REST puller, no ccxt)               │
        │  • Schedule per UTC slot:                              │
        │      *:10  → 1h futures candles  (8 slots/day)         │
        │      *:15  → 5m spot candles                           │
        │      01:30 / 06:30 / 12:30 / 18:30 → 6h candles        │
        │      01:00         → funding rates                     │
        │      00:05 / 00:30 → CMC + CoinGecko market caps       │
        └─────────────────────────┬──────────────────────────────┘
                                  │ PG INSERT/UPSERT
                                  ▼
        ┌────────────────────────────────────────────────────────┐
        │           PostgreSQL 16  (HOT TIER)                    │
        │                                                        │
        │   ┌──── MARKETDATA tables (data-updater writer) ─────┐ │
        │   │   candles · candles_5m · funding_rates ·         │ │
        │   │   market_caps                                    │ │
        │   └───────────────────┬──────────────────────────────┘ │
        │                       │ on_start() SQL warmup query    │
        │                       │ + DBV3 freshness safety check  │
        │                       ▼                                │
        │   ┌──── TRADING-OPS tables (Bridge writer) ──────────┐ │
        │   │   live_trades · order_events ·                   │ │
        │   │   reconciliation_log · equity_snapshots          │ │
        │   └──────────────────────────────────────────────────┘ │
        └────────────────────────────────────────────────────────┘
```

**Two parallel data paths feed the strategy** — the data-updater is the historical/warmup tier, NT's `BinanceDataClient` is the live tier:

| Property | data-updater container | NT `BinanceDataClient` (in strategy) |
| --- | --- | --- |
| Process | Separate Docker container | Embedded in strategy process |
| Auth | None (public endpoints) | None (public endpoints) |
| Cadence | Scheduled REST (every 1–6 h per slot) | Continuous (WS push) |
| Output | PG marketdata tables | NT Cache `Bar` / `Quote` / `Tick` objects on msgbus |
| Latency | Hours | Sub-second |
| Used for | Boot warmup, gap-fill, deep history, indicator init | Live signal evaluation, `on_bar()` |
| PG path | Writes directly | Doesn't touch PG (events flow to Cache, projected by Bridge) |
| Storage tiering | Subject to 180 d retention (Storage WS-1 Stage 2) | N/A (in-memory only) |

**Why two paths** — NT `DataEngine` is WebSocket-based with no built-in deep-history backfill. Strategies need ~80 days of 1h bars on boot (Donchian/MA warmup), which is a REST batch job, not a streaming job. Decoupling lets you redeploy strategies without re-pulling history. The `DBV3` safety check (which BLOCK_STARTed all four containers after the 2026-04-30 12:00 UTC reboot) refuses to start when candles are >4h stale — that guard is what enforces the contract between updater and strategy.

**Scope guard for WS-2:** the reconciliation refactor must not touch:

- The `nt-v3-binance-data-updater` container
- `candles` / `candles_5m` / `funding_rates` / `market_caps` tables
- `binance_data_refresh_loop.sh` or `fetch_data.py`
- The DBV3 startup safety check

A known-but-deferred issue: the updater's fixed-slot 1h schedule has 2h40m+ gaps (e.g. 09:10 → 12:10), cutting close to the 4h freshness threshold. Tightening this (continuous WS aggregation, or hourly polls) is **out of scope for both WS-1 and WS-2** — flag for a separate ticket.

---

## 6. Data flow diagrams

### 6.1 Order lifecycle (BUY entry)

```text
Strategy.on_bar() decides to enter
        │
        ▼
self.submit_order(market_buy_order)
        │
        ▼  msgbus: commands.trading.BINANCE
ExecutionEngine ──▶ BinanceExecutionClient ──▶ Binance REST
                                                      │
                                                      ▼
                                                Order accepted
                                                      │
                                                      ▼
                            BinanceExecutionClient receives fill (WS)
                                                      │
                                                      ▼  msgbus: events.order.filled
                              ┌──────────────────────┼──────────────────────┐
                              ▼                      ▼                      ▼
                         Cache.update      Strategy.on_order_filled    NUI Bridge
                         (position state)  (strategy logic)         (INSERT order_events,
                                                                     UPSERT live_trades)
                              │
                              ▼  msgbus: events.position.opened/changed
                              │                                            ▲
                              └────────────────────────────────────────────┘
                                                                 (Bridge listens here too)
```

### 6.2 Reconciliation cycle (NT-native delegation)

```text
Bridge timer fires (every 60 s)
        │
        ▼
publish GenerateExecutionMassStatus
        │
        ▼ msgbus: commands.trading.{client_id}
ExecutionEngine asks venue client for snapshot
        │
        ▼
BinanceExecutionClient → REST /api/v3/account (or /fapi/v2/account)
        │
        ▼
ExecutionMassStatus emitted, contains PositionStatusReport per asset
        │
        ▼  for each report → _capture_native_position_report
                    (STABLECOIN GUARD drops cash assets here)
        │
        ▼
ExecutionEngine.reconcile_state() — NATIVE NT logic
        │
        ▼  if cache disagrees with venue:
            • emit corrective OrderFilled with evidence from venue order history
            • update Cache  (Cache is now consistent with venue truth)
        │
        ▼  msgbus: events.position.* fire as Cache changes
        │
        ▼
Bridge's normal event handlers project to PG.
        │
        ▼
At end of timer cycle, bridge does a sweep:
        cache_open = list(cache.positions_open(strategy_id=self.id))
        pg_open    = SELECT * FROM live_trades WHERE strategy_id=? AND status='open'
        for pid in pg_open - cache_open:
            UPDATE live_trades SET status='closed', recon_status='cache_says_closed'
        # cache_open - pg_open should always be 0 because event handlers
        # already projected open events; if not, INSERT (Cache is right)
```

### 6.3 Recovery from container restart

```text
Strategy container restarts
        │
        ▼
NT TradingNode boot:
        • DataEngine connects, subscribes
        • ExecutionEngine connects to BinanceExecutionClient
        • BinanceExecutionClient logs in to demo-api / fapi
        • EmissionMass status pulled → Cache rebuilt from venue
        │
        ▼
Strategy.on_start() runs
        │
        ▼
Bridge.on_start() runs:
        • reads cache.positions_open(strategy_id=self.id) — already populated by NT
        • Run a one-shot project-to-PG sweep to align live_trades with Cache
        │
        ▼
Normal event-driven projection takes over
```

If PG is also down: manager UI is blank but the strategy is still trading correctly because Cache is fed from venue, not from PG.

### 6.4 Recovery from PG corruption (storage tier)

See [STORAGE_TIERING.md](STORAGE_TIERING.md) §"Recovery scenarios". Summary:

```text
PG data dir corrupted
        │
        ▼
pgbackrest --stanza=nt-v3 restore   (Stage 3 deliverable)
        │
        ▼ ms RPO
PG comes back populated up to last WAL ship
        │
        ▼
Bridge on next reconciliation cycle:
        • Cache is the source of truth (it never lost data — only PG did)
        • Bridge UPSERTs live_trades from Cache state
        • Any PG rows older than restore point are still there from pgBackRest
        │
        ▼
UI is consistent again within one cycle (~60 s)
```

If the cold-archive Parquet route is needed (older than pgBackRest retention), see [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md) Stage 4.

---

## 7. Comparison: custom vs native

```text
                    ┌──── CUSTOM (current) ────┬──── NATIVE NT (target) ────┐
Source of truth    │ PG + Cache + JSONB blobs  │ NT Cache only              │
                   │ (3 truths, mediated)      │                            │
Reconciler         │ 350+ lines, OR-chain      │ Delegates to NT.reconcile_ │
                   │ auto-adopts from venue    │ state() + Cache projection │
Evidence check     │ Custom 90d order_events   │ NT verifies via venue order│
                   │ query (workaround for     │ history during recon       │
                   │ empty fills table)        │                            │
PG live_trades     │ Source of truth (BUG)     │ Write-through projection   │
Stablecoin handling│ None (USDC/USDT-USD       │ Filtered at bridge bound-  │
                   │ become "positions")       │ ary before Cache update    │
Re-latch bug       │ Hand-rolled rules to fix  │ Cannot occur — Cache only  │
                   │ (closed-state, net fills, │ adopts via NT's own        │
                   │ causal ordering)          │ evidence-based recon       │
Empty PG tables    │ Architectural gap         │ Drop them — Cache models   │
(fills, etc.)      │                           │ everything natively        │
```

---

## 8. What goes away vs what stays

### Goes away

- `strategies/shared/position_reconciler.py` — the entire `MISSED_INSERTED` / OR-chain logic
- The `_should_defer_empty_native_snapshot` heuristic in [`nui_bridge_actor.py`](../../Nautilus_Strategies/strategies/shared/nui_bridge_actor.py)
- PG tables: `fills`, `position_snapshots`, `position_check_events`, `reconciliation_events` (all empty, all dead)
- The `managed_keyset` / `managed_symbols` / `recent_reconciled_closures` plumbing built up over months

### Stays

- `nui_bridge_actor.py` (heavily simplified) — keep event handlers, keep the 60 s timer, keep PG NOTIFY publishers, keep `reconciliation_log` as a sparse audit trail of what NT's recon emitted
- `live_trades`, `order_events`, `reconciliation_log`, `equity_snapshots`, `portfolio_stats`, `nui_*` — all repositioned as projections
- All UI code in NT-V3 manager — it already only reads PG; that's correct in the new model
- Storage tier scaffolding (pgBackRest, cold Parquet) — orthogonal to this refactor; protects the projection layer

### Added

- Stablecoin guard in `_capture_native_position_report`
- A small `project_cache_to_pg()` method on the bridge (the only "reconciler" we keep)
- A startup sweep in `Bridge.on_start()` to align PG with Cache after container restart

---

## 9. Migration path

Detailed staged plan in [RECONCILIATION_PLAN.md](RECONCILIATION_PLAN.md). High-level:

| Stage | What | Risk |
| --- | --- | --- |
| 0 | Diagnose & fix demo HTTP 400 (unblind reconciler) | Low |
| 1 | Capture fresh venue snapshot, classify wrongly-adopted PG rows | Read-only |
| 2 | Hard-delete wrongly-adopted PG rows (after Stage 3 in place) | Destructive — gated |
| 3 | Replace custom reconciler with NT-Cache-projection + add stablecoin guard | Code change, all 4 strategies |
| 4 | Rsync, rebuild containers, verify clean recon cycle | Production deploy |
| 5 | Drop dead PG tables (`fills`, `position_snapshots`, etc.) | Schema cleanup |
| 6 | Commit to both repos (`Nautilus_Strategies` + deployment) | Repo sync |

---

## 10. Open questions

- **Strategy ID mapping**: NT internal name (`Newstrategy4dcaCTL_NTStrategy-000`) vs logical (`ns4dca_ctl_binance_nt`). The bridge needs a deterministic mapping. Likely already exists in `_strategy_id` plumbing — confirm during Stage 3.
- **Demo Binance HTTP 400**: must be diagnosed before Stage 1 (otherwise the venue truth feeder is offline and any decisions made are on stale data).
- **Reconciliation cooldown after restart**: NT's `reconcile_state()` may take several seconds to settle on first call after boot. The bridge's startup sweep should wait for confirmation that Cache is hot before projecting to PG.
- **Manager-side cache**: the NT-V3 manager runs in a separate process and only reads PG. It does not have access to NT Cache directly. This is fine — its view is bounded by the projection's freshness, but the projection is event-driven so latency is sub-second.

---

## 11. Acceptance criteria

This refactor is complete when:

1. `position_reconciler.py` no longer exists (or contains only pure-helper functions, no auto-adopt logic).
2. Stablecoin balances never appear as `live_trades` rows.
3. A symbol that was `reconciled_closed` does not re-appear as `open` unless a new fill event has occurred (verified by checking `live_trades` for ZRO/AAVE/BLUR over a 24 h soak).
4. `cache.positions_open(strategy_id)` and `SELECT … FROM live_trades WHERE strategy_id=? AND status='open'` agree on every symbol within 60 s of any change.
5. Restarting a strategy container produces a clean PG state in the first reconciliation cycle, with no spurious MISSED_INSERTED batch.
6. PG tables `fills`, `position_snapshots`, `position_check_events`, `reconciliation_events` no longer exist (or are explicitly retained with documented purpose).

---

## 12. End-state succession — WS-3 Option E (Redis MessageBus + CDC translator)

_Confirmed 2026-05-01. Pivoted 2026-05-02 from "enable CachePostgresAdapter" to Option E. **Phase 5 (fleet rollout) SHIPPED 2026-05-03 in `[3.1.14]`. Phases 6-7 formally CANCELLED.** Full plan in [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) §0 (decision log + production-readiness gate); high-level sequencing in [BUILD_PROCESS.md](BUILD_PROCESS.md) WS-3 section._

### Final-state decision (2026-05-03): two writers permanent

WS-3 advances the NT-core-native journey by populating NT-core's canonical schema (`"order"`, `"position"`, `"trade"`, `"account"`, …) so analytics / UI / Telegram **could** read from it directly. The original migration plan called for eventually retiring the bridge once consumers migrate. **That plan is now cancelled.**

The end-state architecture is **two writers running permanently**, each writing to a disjoint table set:

| Writer | Process | Schema |
|---|---|---|
| **NUIBridgeActor** (this doc's subject) | in-process per strategy | WS-2: `live_trades`, `order_events` |
| **CDC translator** (out-of-process, single instance) | reads Redis MsgBus stream | WS-3 canonical: `"order"`, `"position"`, `"trade"`, `"account_event"`, `"instrument"`, `"currency"`, `"trader"`, `"strategy"` |

The two writers do not contend for the same rows. Both run indefinitely. **Bridge retirement is off the roadmap** — see [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) §0.1-0.2 for the rationale (independent failure domains, different update cadences, forensic redundancy, strategy-friendly schema columns, log-truth filter ownership, ~zero operational cost of running both).

### Why a succession was originally considered (preserved for context)

WS-2 eliminates the re-latch bug and the stablecoin-as-position bug, but leaves one architectural compromise: PG `live_trades` is a write-through projection of NT Cache. The bridge maintains it via `_project_cache_to_pg` (Stage 3b) and event handlers. That projection has properties:

- **Pro**: backwards-compatible with current schema, manager, dashboard
- **Pro**: NT Cache remains the truth source (read side is fully NT-core-native)
- **Con (original framing)**: "bridge must keep projection in sync forever" — re-evaluated 2026-05-03 as a _feature_, not a bug. The bridge is the production trading data plane; keeping it owned by strategy code (rather than depending on an out-of-process service) is exactly what we want for a live trading system.
- **Con (original framing)**: "`live_trades` columns duplicate NT-state (qty, side, prices) that NT-core could own directly" — re-evaluated as _strategy-friendly schema_ carrying columns NT-core's normalized model can't represent (`entry_tag`, `entry_carry_mult`, `regime_state`, `pnl_pct`).
- **Con (original framing)**: "schema drift risk between NT Position semantics and our projection" — log-truth filter (per `[3.1.10]`) bounds this risk; the filter ownership is itself a bridge-side concern.

The NT-core-native mandate said _"don't carry projections of state NT-core already owns"_, but the post-Phase-5 evaluation refines that: _populate the canonical schema as the observability layer, but keep the bridge-driven WS-2 schema as the production data plane_. New analytics / UI / Telegram consumers can read canonical schema for the NT-core-shaped view; existing consumers keep reading `live_trades`. Both stay valid forever.

### Why we pivoted from "enable CachePostgresAdapter" to Option E

The original WS-3 Phase 1 plan (enable NT-core's `CachePostgresDatabase` so NT-core itself writes its 17 canonical tables) was attempted on 2026-05-02 and rolled back. Pristine v1.224.0 NT-core `CachePostgresAdapter` overrides only 15 of 41 abstract methods on `CacheDatabaseFacade`; boot calls the unimplemented plural `load_instruments` and crashes with `NotImplementedError`. Upstream v1.225.0 and v1.226.0 ship a byte-identical adapter — the gap is not closing on upstream's roadmap visible to us. Our local "Patch 06" to complete the adapter would be ~500 LOC across Rust impl + pyo3 + Python, on the live-trading hot path.

Investigating what NT-core's Rust crate **does** support natively at v1.224.0 surfaced the alternative: `RedisMessageBusDatabase` is **complete, kernel-wired, and publishes every domain event** as it happens. We consume that stream out-of-process via a CDC translator and project to canonical PG. Same end-state visibility, zero NT-core patches, no hot-path code changes.

### CDC translator role (the Option E component)

The CDC translator is a single out-of-process service that:

- **Subscribes to** every running strategy's Redis MessageBus stream via XREAD consumer group (`cdc-translator`)
- **Decodes** each NT-core domain event (`OrderFilled`, `PositionOpened`, `PositionChanged`, `PositionClosed`, `AccountState`, …) using msgpack/json (matches NT-core's `MessageBusConfig.encoding`)
- **Writes** idempotent INSERT / ON CONFLICT UPDATE rows to the canonical NT-core schema in PG: `"order"`, `"order_event"`, `"position"`, `"trade"`, `"account"`, `"account_event"`
- **Acknowledges** stream entries only after PG commit succeeds (at-least-once delivery; replay on translator crash via XPENDING)
- **Coexists with the bridge** — bridge writes WS-2 schema (`live_trades`, `order_events`), translator writes WS-3 canonical schema. Disjoint table sets.

```text
   strategy A ──┐
   strategy B ──┤   in-memory MessageBus  ◄── bridge subscribes here
   strategy C ──┤   (every NT-core event)
   strategy D ──┘             │
                              │
                              ▼
                     RedisMessageBusDatabase
                     (NT-core Rust pyo3, kernel-wired)
                              │
                              ▼
                     Redis stream per trader
                     <trader>:msgbus:stream
                              │
                              ▼
                     CDC translator (XREAD consumer group)
                              │
                              ▼
                     PG canonical tables:
                     "order", "position", "trade", ...
```

The translator is documented in detail in [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) §5 "Translator implementation outline".

### WS-2 → WS-3 architectural evolution

```text
   ┌─── WS-2 INTERIM (this doc) ───┐    ┌─── WS-3 END-STATE ──────────────┐
                                                                        
        Binance venue                       Binance venue               
              │                                   │                     
              ▼                                   ▼                     
        NT BinanceExecutionClient           NT BinanceExecutionClient   
              │                                   │                     
              ▼                                   ▼                     
        NT ExecutionEngine                  NT ExecutionEngine          
              │                                   │                     
              ▼                                   ▼                     
        NT Cache  ◄── TRUTH ──►              NT Cache  ◄── TRUTH ──►    
              │                                   │   │                 
              ▼ msgbus                            ▼   ▼                 
        NUI Bridge                           ┌────────────┐  msgbus     
              │                              │ NT-core    │     │       
              ▼ writes                       │ CachePG-   │     ▼       
   ┌─────────────────────────┐               │ Database   │  NUI Bridge 
   │ live_trades  (full row, │               │ (built-in) │     │       
   │   incl NT-state +       │               └─────┬──────┘     ▼ writes
   │   business metadata)    │                     │       ┌─────────────┐
   │ order_events            │                     ▼       │ live_trades_│
   │ reconciliation_log      │      ┌────────────────┐    │ metadata    │
   │ equity_snapshots        │      │ nautilus_orders│    │ (entry_tag, │
   │ nui_*                   │      │ nautilus_trades│    │  regime,    │
   └────────────┬────────────┘      │ nautilus_      │    │  hold_bars) │
                │                   │   positions    │    │ order_events│
                ▼ read-only         │ nautilus_      │    │  (UI extras)│
        NUI Manager UI              │   accounts     │    │ recon_log,  │
                                    │ nautilus_      │    │  nui_*,     │
                                    │   instruments  │    │  equity_    │
                                    └────────┬───────┘    │  snapshots  │
                                             │            └──────┬──────┘
                                             │                   │       
                                             └─────────┬─────────┘       
                                                       │                 
                                                       ▼ read-only       
                                              NUI Manager UI             
                                              (JOIN via VIEW)            
```

```text
   What changes:                  What stays the same:
   ───────────────────────────    ─────────────────────────────
   • live_trades table → VIEW     • NT Cache as truth source
     joining nautilus_positions   • All 17 SSE event types
     + live_trades_metadata       • All 12 dashboard screens
                                  • Storage tiering (pgBackRest +
   • Bridge stops writing           Parquet) — same config
     live_trades projection       • All UI controls / commands
   • Bridge's _project_cache_to_pg • Same Telegram integrations
     deleted (NT-core handles it) • Same recovery scenarios
                                  • Same audit trail
   • ~30% bridge code shrink
                                  What gets BETTER:
   • Schema drift between NT      • Account display works (was broken)
     Cache + projection: gone     • Order audit more complete
                                  • Strategy restart ~12× faster
                                    (PG-load vs venue-rebuild)
```

### Acceptance criteria for WS-3 superseding this doc

WS-3 declares this architecture historical when:

1. NT-core's `CachePostgresDatabase` is enabled on all 4 strategies and writing `nautilus_*` tables atomically with Cache mutations.
2. PG `live_trades` is a VIEW (not a table) backed by `nautilus_positions LEFT JOIN live_trades_metadata`.
3. Bridge's `_project_cache_to_pg` is deleted; bridge no longer writes `live_trades` directly; only `live_trades_metadata` and `order_events` extras.
4. NUI manager queries are unchanged (still reference `live_trades` by name; the VIEW preserves column compat).
5. Storage tiering coverage extends to `nautilus_*` tables (Parquet writer table list + WS-1 Stage 2 retention rules).
6. 30 days of clean operation with `live_trades_legacy` table preserved as historical fallback before its eventual drop.

### Why ship WS-2 first instead of going straight to WS-3

```text
   ┌─── PRAGMATIC SEQUENCING ──────────────────────────────────────┐
                                                                    
   WS-2 ships in days        WS-3 ships in weeks                   
       │                          │                                
       ▼                          ▼                                
   Stops re-latch bug        Removes projection layer              
   immediately               permanently                           
                                                                    
   Stops stablecoin          Replaces Stage 3b                     
   adoption immediately      `_project_cache_to_pg`                
                             with native NT-core                   
   Cache-as-truth model      persistence                           
   established                                                      
       │                                                            
       └─────► WS-3 builds on this foundation ─────►               
                                                                    
   Stage 3b's _project_cache_to_pg becomes the                     
   parallel-write verifier in WS-3 Phase 2 — not                   
   wasted work, it's the bridge between the two                    
   architectures during migration.                                 
   └────────────────────────────────────────────────────────────────┘
```

### Cross-reference

The full WS-3 plan with 6 phases, no-regression scorecard, ownership zones, and NUI read source map lives in [BUILD_PROCESS.md](BUILD_PROCESS.md) under "WS-3 — 6-phase migration plan".

---

## 13. Log-truth principle (post-2026-05-01 incident learning)

_Status (2026-05-01): in design / pre-deploy. Supersedes the brief experiment with NT-core patch 02 (`filter_position_reports` end-to-end gate) which has been reverted after a regression. See [LOG_TRUTH_MIGRATION_PLAN.md](LOG_TRUTH_MIGRATION_PLAN.md) for the migration checklist._

> **Note**: §13 is the WS-2.1 INTERIM guardrail layered on top of WS-2's "Cache is truth" model. Precedence: NT Cache remains the source of truth for position state at the engine level; PG `live_trades` is the canonical record of what THIS strategy OWNS (a strategy-scoped subset of Cache). The bridge L3 filter projects only own-strategy Cache positions to PG, and the SDK L4 close API rejects closes whose `nt_position_id` isn't in PG. Under WS-3 end-state, NT-core's `nautilus_positions` replaces `live_trades` as the projection target and the precedence rule continues to hold.

### What 2026-05-01 taught us

Patch 02 attempted to close the cross-strategy cache pollution leak (AT_V11's DOGE-PERP appearing as a phantom in S1_VD's cache via shared Binance account) by gating `LiveExecutionEngine._check_positions_consistency` and `reconcile_execution_report` on `filter_position_reports=True`. Cross-strategy phantoms stopped landing in cache. **But the same gate prevented AT_V11 from rediscovering its own DOGE-PERP after a container restart** when `save_state` had not captured the recently-opened position. The bridge then closed PG row 477 as `cache_says_closed`. AT_V11's strategy lost knowledge of a real venue position — a regression introduced by an over-broad fix.

The lesson: **filter_position_reports is the wrong abstraction.** Whether to adopt a venue PositionStatusReport into cache is not a binary boolean — it depends on whether THIS strategy claims the position per its own audit log.

### The principle

> **PG `live_trades` (and `order_events`) is the canonical record of what THIS strategy owns. NT cache is volatile/derivative. Venue is reality. Reconciliation goes log → check → propagate, never venue → adopt → log.**

Concretely:

- The **log** is `live_trades` rows for `strategy_id=this`, `status='open'`. That set of `(symbol, direction)` tuples is "what we claim to own". `order_events` rows with `strategy_id=this` are the audit trail for every order this strategy submitted.
- **NT cache** is allowed to drift, contain phantoms, or lag. It is a runtime convenience, not a truth source.
- **Venue** state is the actual world. Reconciliation always reflects venue ground truth back into the log.
- **Strategy decisions** that result in venue orders MUST go through a log-aware accessor, never raw cache.

### Architecture diagram (target)

```text
                              VENUE (Binance) — reality
                       ┌──────────────────────────────────┐
                       │  PositionStatusReports           │
                       │  for ALL strategies on a shared  │
                       │  account                         │
                       └────────────────┬─────────────────┘
                                        │
                                        ▼
                       ┌──────────────────────────────────┐
                       │  L1: Spot/Futures adapter        │   ✅ stablecoin
                       │  (PATCHES.md patch 01)           │      filter
                       └────────────────┬─────────────────┘
                                        │
                                        ▼
                       ┌──────────────────────────────────┐
                       │  L2: NT-core LiveExecutionEngine │   ⚠️  permissive
                       │  Auto-adoption ON (no gate)      │      (patch 02
                       │  Cache may contain phantoms      │      reverted)
                       └────────────────┬─────────────────┘
                                        │
                                        ▼
                       ┌──────────────────────────────────┐
                       │  NT Cache (volatile, may drift)  │
                       └────────────────┬─────────────────┘
                                        │
              ┌─────────────────────────┴───────────────────────┐
              ▼                                                 ▼
   ┌────────────────────────┐                     ┌─────────────────────────┐
   │ STRATEGY               │                     │ BRIDGE                  │
   │ on_event handlers,     │                     │ _project_cache_to_pg    │
   │ exit signal logic      │                     │                         │
   │                        │                     │ L3: LOG-TRUTH FILTER    │
   │ ALL closes/reduces →   │                     │ For each cache pos,     │
   │ self._nui_client.      │                     │ include iff:            │
   │ close_position(        │                     │   (a) nt_position_id    │
   │   trade_id)            │                     │       carries strategy  │
   │                        │                     │       prefix, OR        │
   │ ✅ no bypass paths     │                     │   (b) (sym, direction)  │
   │ ✅ trade_id resolved   │                     │       key is present in │
   │    against PG          │                     │       PG-open log       │
   └─────────┬──────────────┘                     │ Otherwise: SKIP         │
             │                                    │ (foreign / cross-strat) │
             ▼                                    │                         │
   ┌────────────────────────┐                     │ Orphan cleanup pass:    │
   │ L4: CENTRAL SDK API    │                     │ PG rows whose key isn't │
   │ NautilusUIClient.      │  ────── reads ─────▶│ in cache_index AND      │
   │   close_position(      │                     │ nt_position_id matches  │
   │     trade_id)          │                     │ NETTING-default →       │
   │                        │                     │ recon_status=           │
   │ Looks up live_trades   │                     │ cross_strategy_orphan;  │
   │ by trade_id; no row →  │                     │ otherwise →             │
   │ return False (no order │                     │ recon_status=           │
   │ submitted)             │                     │ cache_says_closed       │
   │                        │                     │                         │
   │ Direction from         │                     └────────────┬────────────┘
   │ live_trades.pos_dir    │                                  │
   │ (NEVER cache.side)     │                                  ▼
   └─────────┬──────────────┘                       ┌────────────────────────┐
             │                                      │ PG live_trades         │
             ▼                                      │ + order_events         │  ◄── ENTRY
        VENUE order                                 │ + reconciliation_log   │      TRUTH
                                                    └────────────────────────┘
```

### Layer responsibilities and gap-coverage

| Layer | Filters | What gets through | Failure mode if absent |
| --- | --- | --- | --- |
| **L1 — Spot adapter** (patch 01) | Stablecoin base currencies (USDC, USDT, BUSD, FDUSD, DAI, TUSD, USDP, USD) | Real asset positions only | Cache pollution with cash-as-position; bridge L3 catches but cache stays dirty |
| **L2 — NT-core engine** | Nothing (auto-adoption permissive) | All venue PositionStatusReports → cache | Fresh-boot cannot rediscover own positions if `save_state` missed them (this is the AT_V11 regression that motivated reverting patch 02) |
| **L3 — Bridge projection** | Cache positions whose `nt_position_id` lacks a strategy prefix AND whose `(sym, dir)` key is not in PG-open log | Strategy-owned positions and EXTERNAL imports | Cross-strategy phantoms project to PG; UI shows phantom positions; downstream automation may act on them |
| **L4 — Central SDK close API** | Close calls for `trade_id` not in PG-open log for THIS strategy | Closes against trade_ids the strategy actually owns | Cache-driven SELL submitted against another strategy's real position (the venue-trade risk path) |

### Cross-strategy DOGE-PERP scenario walked through this architecture

1. AT_V11 opens a real DOGE-PERP position at `t=0` on the shared futures account. Order has strategy-prefix `nt_position_id` `ATV11-DOGE-1-LONG`. AT_V11 writes to `live_trades` (entry log).
2. S1_VD's container runs `_check_positions_consistency` at `t+30s`. NT-core queries venue, sees DOGE-PERP qty=842, has no order history matching → adopts into S1_VD's cache with NETTING-default `nt_position_id` `DOGEUSDT-PERP.BINANCE-LONG`. **Cache is contaminated** (this is L2 letting it through, intentionally).
3. S1_VD's bridge runs `_project_cache_to_pg`:
   - Reads PG-open log for `s1_vd_binance_nt`: log truth = whatever S1_VD legitimately owns (no DOGE-PERP).
   - Iterates cache positions. For DOGE-PERP cache entry: `nt_position_id` is NETTING-default (no strategy prefix), and `(DOGE, long)` is NOT in S1_VD's log truth → **L3 SKIPS**. PG stays clean.
4. S1_VD's exit logic for some other instrument fires unrelated to DOGE — no impact.
5. If S1_VD's exit logic ever did try to close DOGE-PERP via the central API: `_lookup_pg_open_trade('DOGEUSDT-PERP.BINANCE-LONG')` returns None → **L4 returns False, no venue order**.
6. AT_V11's container, on its own cycle, finds DOGE in venue+cache+log all aligned → projects normally.

Cross-strategy isolation achieved without breaking own-position recovery (which is what patch 02 broke).

### AT_V11 fresh-boot recovery walked through

1. AT_V11 restarts. NT cache empty (save_state missed recent DOGE).
2. NT-core's `_check_positions_consistency` (no gate, post-patch-02 revert) queries venue, sees DOGE-PERP qty=842.
3. `_process_venue_reported_positions` adopts → cache now has DOGE with NETTING-default `nt_position_id` (cache lacks order history to mint a strategy-prefix id).
4. Bridge runs `_project_cache_to_pg`:
   - PG-open log for AT_V11 includes row 477 with `(DOGE, long)`.
   - Cache iteration: DOGE position has NETTING-default id, BUT `(DOGE, long)` IS in log truth (rule b) → **L3 INCLUDES**.
   - Bridge updates row 477 with `recon_status='cache_qty_synced'`. `nt_position_id` preserved by COALESCE (PG keeps `ATV11-DOGE-1-LONG`; cache stays NETTING-default — they don't match by id but match by `(sym, dir)`, which is the bridge contract).
5. AT_V11 manages DOGE going forward via the central API and `live_trades` queries.

Recovery works.

### Why this approach is more robust than patch 02

- **Patch 02** assumed `filter_position_reports` could be a binary venue→cache gate. It can't, because the gate doesn't know whether a venue position is THIS strategy's or another's. Both look the same to NT-core's adoption logic.
- **Log-truth** uses the strategy's own audit log to make that distinction. The log inherently knows what THIS strategy opened, because THIS strategy wrote those rows.
- **Defense in depth** — three independent layers (L3 bridge filter, L4 central API gate, L1 adapter filter) each block specific contamination paths. Any one alone is insufficient; together they cover all known cases.

### Detailed 4-layer defense-in-depth walkthrough

This is the canonical end-state of WS-2.1. Every cycle of every container, in every account-type, traverses exactly these four layers. Authored 2026-05-01 alongside the patch-02 revert.

#### L1 — Adapter filter (`PATCHES.md` patch 01, plus 2026-05-01 stablecoin guard)

**Where**: `nautilus_core/nautilus_trader/adapters/binance/spot/execution.py`
**Function**: `_get_binance_position_status_reports` → `_generate_spot_position_reports_from_wallet`

For SPOT accounts, NT-core upstream returns `[]` (treats spot balances as cash, not positions). NT-V3 needs spot venue truth for ns4dca, so patch 01 synthesizes a `PositionStatusReport` per non-zero wallet balance. The 2026-05-01 stablecoin filter ([`_STABLECOIN_BASE_CURRENCIES`](../nautilus_core/nautilus_trader/adapters/binance/spot/execution.py#L71)) excludes USDC/USDT/BUSD/FDUSD/DAI/TUSD/USDP/USD before any report is emitted — these would otherwise become phantom `live_trades` rows for stablecoin "positions" (the 2026-04-30 incident).

**Catches**: stablecoin balances on SPOT, before they enter NT-core at all. Cannot catch cross-strategy contamination (a real BTC balance is a real BTC balance regardless of which strategy is running).

**Failure mode if absent**: USDC=5000, USDT=…, USDTUSD=3338 etc. show up as positions on ns4dca-ctl. Bridge L3 catches and orphan-closes them, but cache stays dirty and downstream telemetry is noisy.

#### L2 — NT-core auto-adoption (post-patch-02-revert: ungated)

**Where**: `nautilus_core/nautilus_trader/live/execution_engine.py`
**Functions**: `_check_positions_consistency`, `_process_venue_reported_positions`, `_process_cached_position_discrepancies`, `reconcile_execution_report`

Periodic timer (default 10s) polls the venue, builds `PositionStatusReports`, and compares against cache. When `_check_position_discrepancy` reports a difference, it calls `_query_position_status_report_for_instrument` to fetch a fresh report and `reconcile_execution_report(native_report)` to adopt it into cache. This is the **vendored 9301bb8 native-report adoption flow** (see PATCHES.md patch 03 for the audit) — it was added to handle cache/venue drift via the `native_report` repair path, and it is the actual mechanism that allowed cross-strategy phantoms to enter cache prior to log-truth.

After the patch-02 revert, this layer is **intentionally permissive**: it must let venue truth into cache so own positions can be rediscovered post-restart (the AT-V11 `save_state`-gap scenario). Cross-strategy contamination is accepted at this layer and filtered downstream.

**Catches**: nothing. Ungated by design.

**Failure mode if absent (i.e., gated like patch 02)**: own-position recovery breaks. AT-V11 cannot rediscover its DOGE-PERP after a restart. The 2026-05-01 regression that motivated this entire architecture.

#### L3 — Bridge log-truth filter (Stage 2 of WS-2.1)

**Where**: `strategies/shared/nui_bridge_actor.py`
**Function**: `_project_cache_to_pg`

Every cache position is checked against two rules before being projected to PG `live_trades`:

- **Rule (a)**: `nt_position_id` carries a known ownership marker substring (case-insensitive match against `_STRATEGY_PREFIX_TOKENS`: `ATV11-`, `S1-`, `S1V12-`, `NS4DCA-`, `NEWSTRATEGY`, `VISION`, `ADAPTIVE`, `-EXTERNAL`). Means "this strategy opened or imported the position" — admit even if log hasn't caught up (just-opened race window, or fresh wallet import via `position_recovery.py`).
- **Rule (b)**: `(logical_symbol, direction)` is in `pg_open_keys` for THIS strategy. Means "the log already knows this is ours" — admit even if cache id is NETTING-default (post-restart venue rediscovery, AT-V11 fresh-boot).

**Token-set audit basis (2026-05-01 production data)**: ns4dca-ctl had 7 open spot rows — 2 with embedded NT-internal id form (matching `NEWSTRATEGY`) and 5 with `-EXTERNAL` suffix (user-imported AXL/BLUR/FIL/STRK/ZRO). All 7 must pass rule (a) standalone so they remain managed even if their PG row is ever lost (e.g., from a stale orphan-close in a future bug). NETTING-default phantom ids — the cross-strategy attack surface — never contain any of these tokens, so the substring match is sound (no false-positives possible by construction).

If neither rule passes, the cache position is SKIPPED with a structured warning (`log-truth skip foreign cache position …`). The orphan-cleanup pass uses the same `_STRATEGY_PREFIX_TOKENS` set to classify PG rows whose cache counterpart is missing: NETTING-default + symbol-in-id + no strategy prefix → `cross_strategy_orphan`; else → `cache_says_closed`.

**Catches**: cross-strategy phantoms (NETTING-default cache id with no log entry). The 2026-05-01 DOGE-PERP leak.

**Failure mode if absent**: phantoms project to `live_trades` rows with `recon_status='cache_projected'` (the actual production rows 478, 479). UI shows them as positions. Downstream automation may key off them.

#### L4 — Central SDK close API (Stage 3a of WS-2.1)

**Where**: `nui/sdk/client.py` → `NautilusUIClient.close_position(trade_id)`
**Strategy code**: every close path routes through `self._nui_client.close_position(str(nt_position.id))` instead of `self.close_position(cache_position)`.

The SDK looks up the `trade_id` against `live_trades` for THIS strategy's `strategy_id`. If no open row matches → returns `False` and **submits no venue order**. If a row matches → builds the close order from `live_trades.pos_dir` (never from cache.side), submits, returns `True`.

**Catches**: any close attempt against a phantom that slipped past L1, L2, and L3 — including new bypass classes that haven't been thought of yet. This is the venue-trade firewall.

**Failure mode if absent**: a strategy with a contaminated cache could submit a venue SELL against another strategy's real position. This is the actual real-money risk the 2026-05-01 incident exposed.

### How reconciliation works each cycle (end-state)

1. **Venue ingest** — Binance pushes account/order/position events via WebSocket; NT-core also pulls periodic snapshots.
2. **L1 — adapter normalization** — for SPOT accounts, wallet balances synthesize PositionStatusReports (stablecoins filtered). For FUTURES accounts, native PositionStatusReports flow through.
3. **L2 — NT-core auto-adoption** — `_check_positions_consistency` finds drift between cache and venue, calls `_query_position_status_report_for_instrument` to fetch authoritative reports, calls `reconcile_execution_report(native_report)` to adopt them into cache. UNGATED. May leak cross-strategy phantoms on shared accounts.
4. **L3 — bridge projection** — `_project_cache_to_pg` runs on its timer. For each cache position: check rule (a) OR rule (b). Admitted positions INSERT (new) or UPDATE qty (drift). Orphan PG rows whose cache counterpart is gone are CLOSED with the appropriate `recon_status`. **Foreign cache positions are skipped silently with a warning — never reach PG.**
5. **L4 — strategy decisions** — strategy reads cache (filtered upstream by population-site log-truth check from Stage 3b), decides exit, calls `_nui_client.close_position(trade_id)`. SDK validates against PG, submits venue order or rejects. **Phantom-derived close attempts are blocked with no venue effect.**
6. **Audit** — every projection, orphan-close, and rejection is logged to `reconciliation_log`. WS-1 storage tiering covers retention.

The PG `live_trades` table is the canonical record of "what each strategy owns" at all times. NT cache is volatile working memory. Venue is reality. The four layers ensure these three views converge correctly even under shared-account contamination, restart races, and venue rounding drift.

### Cold-start race analysis (why Stage 2 is timing-safe)

A concern raised during adversarial review: with `filter_position_reports=true` still set in YAMLs (Stage 1 only reverts the L2 patch — it doesn't change config), NT-core's startup `_reconcile_execution_mass_status` HONORS the flag and SKIPS adopting `PositionStatusReport` at boot. Cache is therefore empty for several seconds post-restart. If the bridge runs `_project_cache_to_pg` against an empty cache while PG has open rows, the orphan-cleanup pass would close legitimate rows — the exact mechanism that closed AT-V11 row 477 today under patch 02.

**Mitigation (already in place, not new)**: the bridge defers its first projection cycle by 30 seconds via the `_seed_mark_price_subscriptions` timer (see [`nui_bridge_actor.py:825`](../strategies/shared/nui_bridge_actor.py#L825) — "Called 30s after on_start to allow reconciliation to populate the cache"). At T+30s, NT-core's periodic `_check_positions_consistency` (10-second default interval, ungated post-Stage-1) has fired ≥3 times and rediscovered all venue positions into cache. The bridge then sees a populated cache, rule (b) admits the rediscovered NETTING-default ids against open PG rows, no orphan close fires.

**Per-cycle reconciliation** (post-startup): every bridge tick first calls `_request_native_execution_reconciliation(force=True)` ([line 2249-2250](../strategies/shared/nui_bridge_actor.py#L2249)) which signals NT-core to refresh cache from venue, THEN projects cache to PG. The two operations are sequenced within the same tick, so the orphan pass never runs against a stale cache snapshot in steady state.

**What changed today (the patch-02 regression cause)**: patch 02 broke this guarantee by gating `_check_positions_consistency` on `filter_position_reports=True`. The 30s startup delay still elapsed, but L2 NEVER fired during the window — cache stayed empty indefinitely. Bridge's projection cycle then closed PG row 477. **Stage 1 reverted patch 02; Stage 2 adds rule (b) as belt-and-suspenders.** Even if the timing assumption were violated in some future scenario, an open PG row guarantees the cache rediscovery will be admitted on the next cycle (rule (b) PASS) — provided `position_recovery.py` or operator manual recovery has put the row in place (Stage 5a does this for row 477 explicitly).

### Spot reconciler under log-truth — explicit analysis

ns4dca-ctl is the only spot-account strategy in the live fleet. Confirm it remains correct after the patch-02 revert:

| Scenario | Pre-revert (patch-02 active) | Post-revert (log-truth) |
| --- | --- | --- |
| ns4dca opens AAVE spot position | NT-core periodic check gated → bridge writes via direct order events. Works. | NT-core periodic check runs, queries spot adapter, gets AAVE PositionStatusReport (patch-01 synthesized), adopts to cache. Bridge L3 admits via rule (a) — strategy-prefix id `…-Newstrategy4dcaCTL_NTStrategy-000`. Works. |
| External wallet deposit (USDC=5000) | Patch 02's gate hides it from NT-core anyway. Patch 01's stablecoin filter also blocks it at adapter. Belt-and-suspenders. | Patch 01's stablecoin filter at adapter excludes it before any PositionStatusReport is emitted. NT-core never sees it. Cache stays clean. ✅ |
| ns4dca own AAVE qty drifts (cache 2.95698300 vs venue 2.956) | Patch 02 suppressed `_process_cached_position_discrepancies` — no qty repair attempts, no `Order overfill rejected` noise. | `_process_cached_position_discrepancies` runs, attempts native repair, may emit `Cannot generate inferred fill ... rounded to zero` log lines. **Operational annoyance only — no real-money risk.** Documented as Open Question #2 in the migration plan. |
| Cross-strategy phantom on ns4dca | n/a (spot account is not shared with futures strategies — different account type entirely) | n/a (same — spot/futures are separate Binance accounts) |

**Net**: spot reconciliation works correctly under log-truth, with patch 01 doing the heavy lifting at the adapter layer. The only side-effect of removing patch 02 on ns4dca is the return of the canary noise from `_process_cached_position_discrepancies` — operational noise, not a correctness problem.

### Vendored NT-core modifications inventory (post-2026-05-01)

After the patch-02 revert, the vendored NT-core copy carries the following modifications relative to pristine `v1.224.0`:

| ID | Files | Purpose | Documented in |
| --- | --- | --- | --- |
| **patch 01** | `adapters/binance/spot/execution.py` (Python) + `crates/adapters/binance/src/spot/execution.rs` (Rust) | Wallet → `PositionStatusReport` synthesis + stablecoin filter. Required for ns4dca-ctl spot reconciliation. | [`PATCHES.md` §01](../nautilus_core/PATCHES.md) |
| **patch 03** (newly identified, will be documented post-revert commit) | `live/execution_engine.py` — `_query_position_status_report_for_instrument` helper + native-report adoption branches in `_process_cached_position_discrepancies` and `_process_venue_reported_positions` (~94 lines added) | General-purpose drift remediation. Lets NT-core re-fetch + re-adopt venue reports when cache and venue diverge. NOT spot-specific. **This is the actual vector for cross-strategy phantom adoption** — but reverting it would break legitimate post-restart own-position recovery. Log-truth (L3 + L4) is the correct mitigation, not patch removal. | This document; pending PATCHES.md entry |

Patch 03 was introduced as part of commit `9301bb8` "Canonicalize NT core release-wheel pipeline" on 2026-04-29, alongside the spot adapter changes. The commit message did not call out the execution_engine modifications as a discrete patch, which is why they were not surfaced in PATCHES.md until the 2026-05-01 incident audit traced the leak vector. Going forward, every vendored modification gets its own PATCHES.md entry.

### Adversarial audit findings (Stage 3, 2026-05-01)

A nautilus-audit-disciplined adversarial review of the Stage 3 strategy migrations surfaced the following findings beyond the originally-planned scope.

#### C1 — primary recovery path was unprotected (FIXED)

[`AdaptiveTrendV11_NT.py:_recover_open_positions_from_cache`](../strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py#L3700) reads `cache.positions_open(strategy_id=self.id)` at startup and assigns `cache_pos.id` directly to `recovered_pid` (line ~3800-3802). Original Stage 3b only filtered the FALLBACK path at `_resolve_position_id_from_cache` (line ~3622); the primary recovery loop was the actual unprotected vector. A cross-strategy phantom in cache during AT-V11 startup would seed `_open_positions[sym]` with the phantom id, which exit logic then routes via `submit_order(position_id=...)` — submitting against another strategy's real venue position.

**Fix**: log-truth filter on the cache_positions list before iteration. Same `_admit_cache_position` gate as L3 / Stage 3b. Rejected positions log a warning but do not abort recovery.

#### H2 — entry-gating helpers read cache unfiltered (FIXED)

[`VisionDonchianV1C_NT.py:_current_open_position_symbols`](../strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py#L2516) and `_current_open_position_count` (and the V1.2 equivalents) iterate `cache.positions_open` without filter. These feed entry-gating decisions (`if sym in open_symbols: skip_entry`, `if count >= max_open_trades: skip_entry`). Phantom presence causes missed legitimate entries — conservative outcome (no wrong trade) but degrades signal-to-decision telemetry.

**Fix**: same log-truth filter; `_count` now derives from `_symbols` so they cannot diverge.

#### H3 — PG-fail-closed is intentional, was undocumented (DOCUMENTED)

When PG is unavailable, `fetch_log_truth_keys` returns an empty set. Rule (b) then admits nothing. NETTING-default cache positions (own positions rediscovered post-restart) are rejected. The strategy cannot exit them via cache-derived position_ids during the PG outage.

**Decision**: keep the fail-closed behavior. Fail-open would re-introduce cross-strategy phantom risk during outages — exactly the failure mode this entire architecture exists to prevent. Operators must treat PG availability as a first-class signal; a sustained outage requires manual venue-UI flattening.

**Mitigation**: the fail-closed semantics are now documented in `log_truth.py:fetch_log_truth_keys` docstring with explicit operator guidance. Sustained PG outage detection should trigger the existing health-monitor alerting (out of scope for WS-2.1).

#### Cache reads with cosmetic-only consequences (NOT FIXED)

The following cache reads remain unfiltered. They feed UI metadata, equity computation, or non-decisional telemetry. Phantom inclusion produces incorrect display/log values but cannot drive a venue order:

- [`VisionDonchianV1C_NT.py:_current_equity`](../strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py) (V1.2 equivalent at ~2270) — equity calculation
- [`AdaptiveTrendV11_NT.py:_compute_open_upnl`](../strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py#L2417) — uPnL aggregation
- [`AdaptiveTrendV11_NT.py:_publish_nui_leg_overlays`](../strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py#L2442) — UI per-leg overlays
- [`Newstrategy4dcaCTL_NT.py:_publish_nui_leg_overlays`](../strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py#L1900) — same for ns4dca

**Decision**: leave as-is for [3.1.10]. Track as future hardening (LOW priority) — adding the filter is straightforward but each adds a per-call PG round-trip and these are called frequently (every bar / every UI tick). Performance-test before adding.

#### Equity-computation phantom-inflation note

Phantoms in `_compute_open_upnl` would inflate the strategy's perceived uPnL. If a strategy uses uPnL-driven sizing or drawdown gates, this is a bug surface. Currently no live strategy uses uPnL-driven sizing (verified via grep for `unrealized_pnl` in decision paths). If any future strategy adds such logic, the L3 filter MUST be added at the equity-compute call site at the same time.

### EXTERNAL row prune removal + cache-empty cold-start guard (2026-05-01, post-Stage-7)

A second-pass audit traced the row-id churn observed during Stage 6 ns4dca-ctl recreate to a buggy startup pruner.

#### Finding

[`nui_bridge_actor.py:_prune_unmanaged_external_pg_rows`](../strategies/shared/nui_bridge_actor.py) ran at every startup (T+30s, called from `_seed_mark_price_subscriptions`). Its check used `_fetch_recent_reconciled_closures` — symbols this strategy had recently _closed via reconciliation_ — as the "still-managed" allow-list. By construction, `-EXTERNAL` rows have no recent reconciled-close history (they're imported, not traded), so every `-EXTERNAL` PG row was pruned at every restart. The next bridge cycle then re-INSERTed each as a new row with a new id.

This violated:

- **Stable-id contract** — `live_trades.id` is documented as a stable trade identifier. EXTERNAL rows had churning ids (e.g., 485-489 → 490-494 → 491-, ...).
- **WS-2.1 single-writer rule** — `_project_cache_to_pg` is supposed to be the only writer of open/close transitions ([nui_bridge_actor.py:2625-2629](../strategies/shared/nui_bridge_actor.py#L2625)). The prune was a separate writer, missed during WS-2 refactoring.
- **Audit-trail accuracy** — every restart created 5 false `external_pruned` records (PG had been closed despite venue position being intact).

#### Fix (Option B + cache-empty cold-start guard)

1. **`_prune_unmanaged_external_pg_rows` removed entirely**. Function definition + call site deleted. EXTERNAL row reconciliation now flows through the bridge cycle's existing orphan-cleanup pass, which correctly handles every case: rule (a)/(b) admission for live positions, `cache_says_closed` orphan-close for genuinely-closed positions.

2. **Admitted-cache cold-start guard** added to `_project_cache_to_pg` orphan pass. New instance flag `_has_observed_populated_cache` (default False) flips True the first time the bridge sees an **admitted** cache row — i.e., a position that survives both the stablecoin filter and the log-truth rule (a)/(b) gate. While False AND `cache_index` is empty AND PG has open rows, the orphan-cleanup pass is skipped. After the first admitted-cache observation, subsequent empty-admitted observations are treated as genuine flat state and orphan-close proceeds normally (handles user-manual-close-everything case).

   **Critical: the gate uses `cache_index` (admitted set), not `cache_positions` (raw NT cache).** NT cache populates stablecoin Position objects independently of patch 01's adapter filter; it can also contain cross-strategy phantoms. Using the raw list would flip the flag prematurely on a cold-start where cache had only stablecoin chaff and a foreign phantom, allowing the orphan-close pass to wrongly close legitimate PG rows on the very next cycle. The fix uses the post-filter `cache_index` so the flag flip is gated on actual admitted ownership. Regression coverage: `test_project_cache_to_pg_cold_start_guard_uses_admitted_not_raw_cache` and `test_project_cache_to_pg_flag_flips_when_first_admitted_position_appears`.

#### Adversarial audit (9 failure modes)

Each verified before shipping. See `tests/test_shared_reconciliation_regressions.py` for regression coverage. Notably:

- **Cold-start race**: cache empty + PG open + never-observed-populated → guard fires, orphan-close skipped. Verified by `test_project_cache_to_pg_cache_empty_guard_skips_orphan_close`.
- **Genuine flat after observed-populated**: orphan-close fires correctly. Verified by `test_project_cache_to_pg_genuinely_flat_after_observed_populated_does_close`.
- **Runtime closure (user closes on venue)**: bridge cycle's orphan-pass handles it. Verified by `test_project_cache_to_pg_runtime_close_still_works_after_prune_removal`.
- **Stale EXTERNAL after strategy-off period**: cache populated by other positions, missing-the-stale → orphan-close fires for the stale row. Verified by `test_project_cache_to_pg_stale_external_after_strategy_off_period`.
- **Steady-state stability**: cache + PG match → no INSERT, no UPDATE, no churn. Verified by `test_project_cache_to_pg_no_external_row_churn_in_steady_state`.

#### Live verification (2026-05-01 12:12 UTC)

ns4dca-ctl recreated on the new code:

| Row | Before recreate | After recreate | Outcome |
| --- | --- | --- | --- |
| 438 AAVE | qty=2.95602102 | qty=2.95900004 | qty_synced (drift, **same id**) |
| 475 LA | qty=727.5717 | qty=727.5717 | unchanged (**same id**) |
| 490 AXL | qty=1844.8988 | qty=1844.8988 | unchanged (**same id**) |
| 491 BLUR | qty=3622.4121 | qty=3622.4851 | qty_synced (drift, **same id**) |
| 492 FIL | qty=58.35159 | qty=58.35159 | unchanged (**same id**) |
| 493 STRK | qty=4651.98336 | qty=4651.98336 | unchanged (**same id**) |
| 494 ZRO | qty=377.2507 | qty=377.2507 | unchanged (**same id**) |

Bridge log: `inserted=0 qty_synced=2 closed=0`. Pre-fix would have logged `inserted=5 qty_synced=0 closed=5` (the prune-then-rebuild churn). Stable-id contract restored.

### Migration sequencing

See [LOG_TRUTH_MIGRATION_PLAN.md](LOG_TRUTH_MIGRATION_PLAN.md) for the full step-by-step checklist with cross-checks. High-level:

1. Revert NT-core patch 02 (remove the two guards in `execution_engine.py`)
2. Replace bridge's `NETTING-default skip` (defense from earlier today) with the more general log-truth filter
3. Migrate the four `Strategy.close_position(pos)` bypass sites to `_nui_client.close_position(trade_id)`
4. Update tests across all three layers
5. Rebuild runner image; deploy to AT_V11 first to restore DOGE management
6. Roll fleet

---

## 14. References

- [ARCHITECTURE.md §3 Data Flows](ARCHITECTURE.md#3-data-flows) — current command/event flow that this refactor preserves
- [ARCHITECTURE.md §4 Persistence Model](ARCHITECTURE.md#4-persistence-model) — table inventory; this refactor reclassifies several
- [STORAGE_TIERING.md](STORAGE_TIERING.md) — protects the projection layer this refactor relies on
- [SDK_INTEGRATION.md §Position close / reduce flow](SDK_INTEGRATION.md) — already-correct example of NT-native delegation
- the NT-core-native architecture mandate (V2 dev repo, internal audit doc) — the mandate
- NautilusTrader source: `nautilus_trader/execution/engine.py` (reconcile_state), `nautilus_trader/cache/cache.py` (positions_open)
