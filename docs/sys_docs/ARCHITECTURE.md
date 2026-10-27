# NT-V3 Architecture

> **Audience:** engineers who need to understand how the pieces fit together —
> before adding features, debugging production incidents, or evaluating the
> system for integration.
>
> **Current version:** `[3.1.16]` (production-hardened, shipped 2026-05-08).
> See [`CHANGELOG.md`](../CHANGELOG.md) for the full release history; this
> document describes only the current architecture.
>
> **Companion runbook for translator + Redis incidents:**
> [`CDC_TRANSLATOR_RUNBOOK.md`](CDC_TRANSLATOR_RUNBOOK.md).
>
> **Companion runbook for backup + restore:**
> [`DR_DRILL_RUNBOOK.md`](DR_DRILL_RUNBOOK.md), [`STORAGE_TIERING.md`](STORAGE_TIERING.md).

---

## Table of Contents

1. [System Context](#1-system-context)
2. [Component Map](#2-component-map)
3. [Data Flows](#3-data-flows)
4. [Persistence Model](#4-persistence-model)
   - 4.1 [PostgreSQL — two-writer dual schema](#41-postgresql--two-writer-dual-schema-3114) (3.1.14+)
   - 4.2 [SQLite WAL](#42-sqlite-wal-manager-local-state)
   - 4.3 [Redis — NT-core MessageBus stream broker](#43-redis-3114--nt-core-messagebus-stream-broker) (3.1.14+)
   - 4.4 [Secrets](#44-secrets-file-based)
5. [Frontend Architecture](#5-frontend-architecture)
6. [Build Pipeline](#6-build-pipeline)
7. [Trust Zones and Security Boundary](#7-trust-zones-and-security-boundary)
8. [Failure Modes and Resilience](#8-failure-modes-and-resilience)
9. [Durability Layer (Tier A)](#9-durability-layer-tier-a)
10. [Reconciliation Architecture (NT-core-native)](#10-reconciliation-architecture-nt-core-native)

---

## 1. System Context

NT-V3 is an **operations dashboard and command gateway** for one or more
NautilusTrader strategy processes running on the same host (or reachable via
Docker networking). It does **not** contain a trading engine — it wraps one.

```
┌─────────────────────────────────────────────────────────────────────┐
│  Operator browser                                                   │
│   http://localhost:8095  (or reverse-proxied HTTPS in prod)         │
└──────────────────────┬──────────────────────────────────────────────┘
                       │  HTTPS / JWT
                       ▼
┌─────────────────────────────────────────────────────────────────────┐
│  NT-V3  Manager  (FastAPI / Uvicorn)                                │
│                                                                     │
│   REST API  ─────── serves JSON to browser                         │
│   SSE stream ─────  pushes real-time events to browser             │
│   Command router ── translates REST calls → NT actor messages       │
│                                                                     │
│   SQLite WAL  ──────────── local audit log + session state          │
│   psycopg2 ────────────── reads NautilusTrader PostgreSQL DB        │
└──────┬─────────────────────────────────────────────────────────────┘
       │  LISTEN/NOTIFY + psycopg2 + SQL
       ▼
┌────────────────────────────────┐   ┌────────────────────────────────────┐
│  PostgreSQL 16                 │   │  NautilusTrader Strategy(ies)      │
│  ──────────────────────────────│   │                                    │
│  WS-2 schema (bridge writes)   │   │  nui_bridge_actor.py               │
│   live_trades, order_events,   │◄──│   ↑ subscribes to NT in-memory     │
│   reconciliation_log,          │   │     MessageBus                     │
│   equity_snapshots, …          │   │   ↓ pg_notify() on events          │
│                                │   │   ↓ writes WS-2 schema             │
│  WS-3 canonical (translator    │   │                                    │
│   writes — see below)          │   │  NT-core publishes EVERY event     │
│   "order", "order_event",      │   │  to BOTH the in-memory MsgBus      │
│   "position", "trade",         │   │  AND nt-v3-redis (3.1.14+)         │
│   "account", "account_event",  │   │                                    │
│   "instrument", "currency",    │   │  Runs in same Docker network       │
│   "trader", "strategy"         │   │                                    │
│                                │   └─────────────────┬──────────────────┘
│  28 init migrations            │                     │ XADD msgpack
│  NOTIFY channels:              │                     │ trader-<ID>:nautilus_msgbus
│   upnl_update,                 │                     ▼
│   risk_state_change,           │   ┌────────────────────────────────────┐
│   heartbeat,                   │   │  nt-v3-redis  (3.1.14+)            │
│   command_result, …            │   │   AOF persistence + noeviction     │
└────────────────────────────────┘   │   1 stream per running strategy    │
       ▲                             │   autotrim_mins: 60                │
       │                             └─────────────────┬──────────────────┘
       │ idempotent UPSERT                             │ XREADGROUP
       │                                               │ cdc-translator group
┌──────┴─────────────────────────────────────┐         │
│  nt-v3-cdc-translator  (3.1.14+)           │◄────────┘
│  ──────────────────────────────────────────│
│  Out-of-process Python service             │
│  Decodes msgpack → dict → handler dispatch │
│  by payload['type']                        │
│  Idempotent INSERT/UPSERT to canonical     │
│  NT-core schema (see PG box above)         │
└────────────────────────────────────────────┘
```

The strategy process **owns** NautilusTrader. The manager is a read-heavy
observer that issues commands only when the operator clicks a button.

The `instrument-provider` sidecar is the shared Binance `/exchangeInfo` cache
used by strategy runners at startup. Its futures endpoint is configured by
`BINANCE_FUTURES_API_BASE` and must match the fleet's `BINANCE_MODE`: demo
strategies use `https://demo-fapi.binance.com`, live strategies use
`https://fapi.binance.com`. This keeps instrument precision and lot-size rules
aligned with the venue that receives orders.

**Two-writer end-state** (decided permanent in `[3.1.14]`): the bridge actor (in-process, per strategy) writes the WS-2 schema; the CDC translator (out-of-process, single instance) writes the WS-3 canonical NT-core schema. Disjoint table sets, no contention, ~zero operational cost of running both. The bridge is the production trading data plane; the CDC translator is the observability + future-portability layer. Bridge retirement was originally Phase 7 of WS-3 — formally cancelled. Full rationale archived: [`_archive/WS3_OPTION_E_PLAN.md`](_archive/WS3_OPTION_E_PLAN.md) §0; release-note summary in [CHANGELOG.md](../CHANGELOG.md) `[3.1.13]`–`[3.1.16]`.

---

## 2. Component Map

### Repository layout

```
NT-V3/
├── nui/
│   ├── manager/              ← FastAPI application (Python 3.12)
│   │   ├── manager.py        ← app wiring / lifespan only (~764 lines; 0 route
│   │   │                       decorators — endpoints carved out, see routers/)
│   │   ├── routers/          ← endpoint modules carved from the old monolith
│   │   │                       (~5,014 lines / 13 files: admin, strategies,
│   │   │                       trades, diagnostics, reports, risk, auth, system,
│   │   │                       sse, dashboard, audit, strategies_2). [A3.T1 carve]
│   │   ├── auth.py           ← JWT issue/verify; bcrypt password hash
│   │   ├── commands.py       ← Command dispatcher → pg_notify / direct
│   │   ├── db.py             ← SQLite WAL helpers
│   │   ├── upnl_stream.py    ← PG LISTEN thread + SSE broadcast
│   │   ├── pg_endpoints.py   ← Trade/position SQL reads
│   │   ├── pg_trades.py      ← Trade reconciliation helpers
│   │   ├── pnl_decomposition.py
│   │   ├── regime_timeline.py
│   │   ├── notifications.py  ← Telegram alert gateway (optional)
│   │   ├── ui_assets.py      ← HTML shell + font/asset serving
│   │   └── static/v3/
│   │       ├── data/
│   │       │   ├── nt_data.js   ← NTData: raw SSE/API cache
│   │       │   ├── nt_store.js  ← NTStore: transformed global state
│   │       │   └── nt_bus.js    ← NTBus: REST command dispatcher
│   │       ├── components/
│   │       │   ├── v3_app.jsx   ← Root + all dashboard page components
│   │       │   └── v3_ext.jsx   ← Extended: positions, reports, panels
│   │       └── dist/            ← Pre-compiled JS (belt-and-suspenders)
│   ├── sdk/
│   │   └── client.py         ← Python SDK: wraps every REST endpoint
│   └── db/
│       └── init_db.sql       ← SQLite schema (WAL mode)
│
├── (Nautilus_Strategies — separate sibling repo)
│   strategies/shared/        ← Canonical shared Python modules
│       ├── nui_bridge_actor.py  ← THE integration point
│       └── …                 (bind-mounted into runner containers
│                              at /app/strategies, source of truth
│                              after 2026-05-24 A2.T1 orphan delete)
│
├── nautilus_core/            ← Vendored NautilusTrader 1.224.0
│   ├── nautilus_trader/
│   ├── pyproject.toml
│   └── VERSION
│
├── postgres/
│   └── init/                 ← Numbered SQL bootstrap scripts (37 as of A2.T3,
│                               2026-05-26). FROZEN post-baseline; new schema
│                               changes ship as alembic/versions/*.py instead.
│
├── scripts/                  ← Operational shell scripts
├── installer/                ← Cross-platform install wrappers
├── examples/                 ← integration_example.py, minimal_strategy.py
└── docs/                     ← This directory
```

### Runtime processes

| Container | Image | Role |
|-----------|-------|------|
| `manager` | Python 3.12-slim (custom) | FastAPI dashboard + SSE server |
| `postgres` | postgres:16-alpine | Primary operational database |
| `redis` (3.1.14+) | redis:7-alpine | NT-core MessageBus stream broker (AOF persistence, noeviction) |
| `cdc-translator` (3.1.14+) | nt-v3-cdc-translator:latest | XREADGROUP consumer; projects NT-core events to canonical PG schema |
| `health-monitor` | nt-v3-health-monitor:latest | Container health watch + translator-lag + translator handler-failure + Redis disk-growth + stablecoin canary alerts (3.1.15+) |
| `accounting-coordinator` | nt-v3-accounting-coordinator:latest | Phase 1 signed Binance account/income observer; advisory-lock single writer with passive followers |
| `telegram-relay` | nt-v3-telegram-relay:latest | Outbound Telegram alerts |
| `backup-scheduler` | nt-v3-backup-scheduler:latest | pgBackRest backups + cold archive + hot-tier-trim cron |
| `<strategy>` | User-supplied | NautilusTrader + bridge actor + Redis MsgBus publisher (3.1.14+) |

Strategy containers are **not** defined in NT-V3's `docker-compose.yml`. They
run independently (or in their own compose file) and connect to the same
`postgres` and `redis` instances via the `nautilus-net` Docker network.

### Strategy order identity

The runner injects a strategy-scoped `order_id_tag` into each strategy config so
NT-core generated client order IDs do not share a namespace across strategies.
The effective format is `O-YYYYMMDD-HHMMSS-NT-<TAG>-<SEQ>`, where `<TAG>` is
unique per strategy.

This has been verified for the six active deployed strategies: `AT`, `N4`,
`S3`, `S4`, `S5`, and `S8`. The runner also has derivation support for future
`sNN_...` strategy ids by using the leading slot token. New nonstandard
strategy ids still require a deployment-time check that their explicit or
derived `order_id_tag` is present and unique; a missing/duplicate tag or legacy
`000` namespace is a deploy blocker because it can cross-contaminate order,
entry, exit, and journal attribution.

---

## 3. Data Flows

### 3.1 Live P&L tick (highest frequency)

```
Strategy process
  │  NT msgbus UPNL_UPDATE subscription
  ▼
nui_bridge_actor.on_upnl_update()
  │  pg_notify("upnl_update", json_payload)
  ▼
PostgreSQL NOTIFY
  │  psycopg2 LISTEN in background thread
  ▼
upnl_stream._upnl_pg_subscriber()
  │  coalesces per-strategy into _upnl_buffer dict (latest-wins)
  ▼
upnl_stream._upnl_sse_flusher()   ← runs every 250 ms
  │  flushes buffer → _broadcast_sse("upnl_tick", payload)
  ▼
SSE queue (asyncio.Queue per connected client)
  │  GET /api/v1/events  (text/event-stream)
  ▼
Browser EventSource
  │  message handler
  ▼
NTData._handleSse("upnl_tick", data)
  │  stores raw tick in NTData._upnlByStrategy[sid]
  ▼
NTStore.applyUpnl(sid, tick)
  │  transforms → NTStore.strategies[sid].positions[*].upnl
  ▼
React re-render  (positions table, aggregate KPIs)
```

**Coalescing design:** The flusher collapses N ticks per strategy into 1
SSE event per 250 ms tick. At 10 active strategies × 1 Hz ticks, the browser
receives ≤10 SSE messages per second instead of 10+.

### 3.2 Command round-trip

Operator commands take one of two routes depending on the command type. Both
return `{"status":"queued"}` immediately; results arrive asynchronously via
SSE so the dashboard never blocks on a round-trip.

**Route A — durable queue** (`force_exit`, `kill_switch`, `recon_adopt`,
`modify_stop`, etc.). Persisted in the `nui_commands` table so commands
survive bridge / strategy / manager restarts.

```
Operator clicks "Force Exit" in browser
  │
NTBus.forceExit(sid, tradeId)
  │  POST /api/v1/strategies/{sid}/forceexit
  ▼
routers/trades.py  → enqueue_durable_command(...)
  │  auth check (JWT Bearer) + validation
  │  INSERT INTO nui_commands (PG durable) + SQLite mirror (manager-local)
  │  rollback on mirror failure (single-writer invariant)
  ▼
  │  + PG NOTIFY 'nui_cmd_pending' (payload=sid)
  ▼
PostgreSQL `nui_commands` table  (status='pending')
  │
  ├─► force_exit → BRIDGE-EXCLUSIVE (canonical 2026-06-16)
  │     NUIBridgeActor woken by LISTEN nui_cmd_pending (<100 ms) or its 30 s
  │     safety poll → atomically claims the row (UPDATE...RETURNING) →
  │     `_handle_pg_command('force_exit')` resolves the strategy via
  │     `cache.strategy(sid)` and calls `_handle_force_exit_command(payload)`
  │     SYNCHRONOUSLY on the node loop (order-safe) → marks the row
  │     done / FAILED from the result (loud on failure). The SDK poller
  │     EXCLUDES force_exit from its claim, so there is exactly one executor.
  │     (close routing: central PG-routed `close_position`, see §3.2.1)
  │
  └─► kill_switch → bridge `_handle_pg_command('kill_switch')` cancels open
        orders + emits KILL_SWITCH_ACK. (recon_adopt → bridge recon poll.)
  │
  ▼
Fill events → NT Core → PG projection → upnl_stream → SSE → browser toast
  │  (a stuck 'pending' row with no live consumer is failed by the manager
  │   reaper after 180 s — 'no_consumer_claimed_timeout' — never silent)
```

The Telegram relay also produces durable commands on this same queue for
operator and autonomous safety actions. Its scoped runtime role is `relay_rw`;
that role needs `INSERT` on `nui_commands` plus `SELECT` on the table because
`ops/telegram-relay/commands_writer.py` uses `INSERT ... RETURNING id` to bind
the queue row to `nui_audit_log`. Missing `SELECT` makes the autonomous
kill-switch alert succeed while `PAUSE_ENTRIES` / `FORCE_EXIT` command enqueue
fails with `permission denied for table nui_commands`.

Standard commands (`pause`, `resume`, etc.) are claimed by the strategy SDK
poller. The SDK commits the terminal `nui_commands` state before attempting any
best-effort audit receipt update. `nui_audit_log` is append-first and the
strategy role does not require `UPDATE` on it; a missing audit update privilege
must never roll back command completion.

force_exit is **bridge-exclusive**: the in-process, NT-event-loop,
lifecycle-coupled NUIBridgeActor is the single claimer AND executor. The prior
design — bridge ACK'd while the SDK daemon thread executed — created a silent
no-op race (forensics `_forensics/2026-06-16/FINDING_force_exit_bridge_silent_noop_drift.md`).
There is no `LISTEN force_exit` (no producer ever emitted that channel).

The bridge projects `cmd:<command_id>` fills from NT order/position events.
Current live runners pass the exact NT `StrategyId` into `NUIBridgeConfig`, so
the bridge subscribes to exact topics like
`events.order.MacheteV8b_NT-S3` / `events.position.MacheteV8b_NT-S3`. Wildcard
topics remain only a fallback for older configs. If `order_events` stops moving
while strategy logs show `OrderFilled` / `PositionClosed`, first check the
bridge startup log for `nt_strategy_id=<id>` and compare it with the
`event.strategy_id` printed in strategy order logs.

**Route B — in-process MessageBus** (`set_risk_state`, `modify_param`, and
other low-stakes commands that do not need durability). Routed via NT
MessageBus to `nui_bridge_actor._on_nui_command(msg)`, which dispatches
in-process and publishes the response on
`responses.nui_bridge.{strategy_id}`.

Round-trip latency on localhost: typically **< 100 ms** for both routes —
Route A force_exit/kill_switch are woken by `LISTEN nui_cmd_pending`; the 30 s
bridge poll is only the backstop when LISTEN has dropped.

### 3.2.1 Position close / reduce flow (3.1.x SDK central API)

`force_exit` and `reduce_position` commands flow through a single
PG-routed path so direction logic is centralized in the SDK and never
reimplemented per strategy. The strategy's local position view (NT
cache) is intentionally **not** consulted for direction — NT cache
mis-models spot LONG as SHORT when the entry order side was SELL,
which inverted operator close intents on Apr 27 2026 (ns4dca BUY 334
API3 instead of SELL). PG `live_trades.pos_dir` is the truth source.

```
Dashboard click
     │
     ▼
POST /api/v1/strategies/{sid}/forceexit
     │
     ▼
nui_commands queue
     │
     ▼
SDK command poller
     │
     ▼
_default_force_exit         ← thin shim, no direction logic
     │
     ▼
client.close_position /     ← CENTRAL, PG-routed
client.close_all_positions
     │
     ▼
_submit_close_via_pg        ← single place that knows pos_dir → side mapping
     │
     ▼
actor.order_factory.market(...) → actor.submit_order(..., position_id=live_trades.nt_position_id)
```

Strategies that need pre-/post-logic register a custom callback that
**delegates** to `client.close_position(...)` rather than rolling its
own close — the four deployed strategies' `_handle_force_exit_command`
were migrated to this pattern in `e4f0feb` (Apr 27 2026). The
`reduce_position` and `resubmit_order` commands flow through the
same shim → central-helper layering.

The `position_id` on PG-routed closes is part of the ownership contract,
not just metadata. For spot reductions, submitting an opposite-side SELL
without `position_id` lets NT model the fill as a new SHORT position even
though the venue account correctly reduced a LONG asset balance. Therefore
`_submit_close_via_pg` now fails closed unless the PG row has
`nt_position_id`, and every managed close/reduce submits with that same
`PositionId`. The invariant is:

> PG `live_trades.nt_position_id` must be the NT `position_id` on both
> operator entries and operator exits/reductions.

There is a separate routing invariant one layer above execution:

> Operator command routing uses `live_trades.id` as the stable per-position
> identifier. `nt_position_id` is an execution ownership key, not a UI
> command id.

This split matters because strategies may use custom ownership keys that are
not parseable NT `InstrumentId` prefixes (`ATV11-BNB-1-LONG`, etc.). The
Apr 28 2026 systemwide contract is:

- UI row actions send `live_trades.id`.
- Manager resolves that row to `{trade_row_id, symbol, nt_position_id}`.
- SDK resolves PG rows by `trade_row_id` first and falls back to
  `nt_position_id` only for backward compatibility.
- Actual close/reduce submission still binds
  `position_id=live_trades.nt_position_id`.

That invariant applies to strategy-native exits too. A spot strategy must
not special-case away `position_id` when it submits its own SELL close.
If it does, NT can open a phantom cache-side SHORT under the strategy,
and the core `MARKET_EXIT_CHECK` timer will later BUY it back with the
`MARKET_EXIT` tag. The permanent contract is:

> Every managed spot exit keeps the same `nt_position_id` ownership key,
> and only futures-style exits use `reduce_only=True`.

The Apr 28 2026 ns4dca fix closed this gap in both layers:

- SDK-managed operator closes/reduces keep `position_id` and drop
  `reduce_only` on spot.
- S11's local `_close_position()` now also binds the managed
  `PositionId` on spot, including the PG fallback path when NT cache is
  missing the position object.
- Shared reconciliation now also repairs NT cache drift instead of only
  correcting PG rows after the fact:
  - `CACHE_MISSING`: Binance + PG agree a managed futures position exists,
    but NT cache is flat. The bridge auto-adopts that position back into
    cache using the existing `live_trades.nt_position_id`.
  - `NT_ONLY_PHANTOM`: NT cache contains a position absent from both PG
    and Binance. The bridge purges that cache-only phantom in-memory.
  - Spot `PositionChanged(... side=SHORT ...)` events are ignored for PG
    mutation so a phantom cache-side short cannot rewrite a managed spot
    LONG row before reconciliation runs.

The same ownership rule applies to strategy-native futures exits. A
strategy that closes from its own signal path must select NT cache
positions with both `strategy_id=self.id` and the target `instrument_id`.
An instrument-only lookup is unsafe on the shared futures account: it can
return a foreign strategy's cached position for the same symbol, or a stale
reconciled position, and then submit a `reduce_only=True` close against a
position the venue cannot reduce in that strategy context. The expected
close shape is:

```python
positions = self.cache.positions_open(
    strategy_id=self.id,
    instrument_id=inst_id,
)
```

Every submitted close must still bind the selected NT `PositionId` via
`submit_order(..., position_id=pos.id)`. A Binance `-2022 ReduceOnly Order
is rejected` response means the local strategy/PG/NT-cache view and venue
truth disagree; do not mark the PG row closed until venue truth explicitly
confirms flat.

Operational cleanup (Path A) is intentionally simple because the bad
state lives in the in-memory NT cache inside the strategy container:
recreate the strategy container after deploying the ownership fix so any
pre-existing phantom spot SHORTs disappear before `MARKET_EXIT_CHECK`
can act on them again.

This keeps one execution path for retry / reduce / exit:

1. Operator orders still route through the SDK and NT order factory.
2. PG `live_trades` remains the ownership source of truth.
3. Reconciliation repairs NT cache when cache truth drifts from PG + venue
   truth.

Mark-price stream teardown has one adapter-specific exception: Binance
futures mark-price unsubscribe is intentionally suppressed in the bridge
until the adapter implements that coroutine. The bridge keeps the
instrument in its `_mark_subscribed` set so a later position open does not
submit duplicate subscribe requests. Container restart is the teardown
boundary for mark-price streams.

There is now also a core-native Binance SPOT repair underneath that
contract: NT's Binance spot execution client emits wallet-backed
`PositionStatusReport`s for cash spot symbols instead of reporting no
positions. That matters because the live execution engine already knows
how to reconcile a cached cross-zero mismatch once it receives a real
venue-side LONG quantity. The missing piece was venue truth for spot,
not another wrapper around reduce/exit commands.

So the permanent stack for Binance SPOT is now:

1. SDK/strategy submits the managed SELL reduce with the existing
   `PositionId`.
2. Binance wallet balances become the venue truth source for spot.
3. NT core generates spot `PositionStatusReport`s from those balances.
4. NT live reconciliation can repair a phantom cache-side SHORT back to
   the correct venue LONG without relying on PG-only after-the-fact fixes.

The same universal rule applies to the database boundary:

> `live_trades.qty` and `live_trades.entry_price` are venue/reconciliation
> owned aggregate-position fields.

Heartbeat and mark-to-market refresh may update `current_price`,
`upnl_usdt`, and `last_price_ts`, but they must not rewrite quantity.
That keeps one source of truth for sizing and prevents PG churn where a
later heartbeat overwrites a reconciled spot quantity from stale or
corrupt NT cache state.

This applies equally to bridge-level mark-price persistence. The bridge
may persist mark/uPnL for UI/API freshness, but it must not synthesize,
backfill, or "helpfully" preserve `qty` from cache snapshots.
When the native Binance venue snapshot provides `mark_price` and
`unrealized_pnl`, those exchange fields are persisted with the same
reconciliation write as `qty` and `entry_price`. This makes the NUI,
Telegram, and API open-PnL display prefer exchange-confirmed uPnL over
local mark-derived uPnL for rows that map cleanly to a venue position. The
periodic REST venue-PnL refresh is additionally guarded by matching DB
`qty` and `entry_price` against the Binance aggregate first, so a future
shared-symbol partial strategy row cannot be assigned full account uPnL.

NUI graphing preserves the same boundary. Strategy **PnL by period** charts use
server-side realized buckets from `live_trades` rows in `closed` or
`reconciled_closed` state, preferring NUMERIC companion columns such as
`pnl_usdt_num` before legacy float fields. Weekly and monthly graph modes read
the backend `/weekly` and `/monthly` buckets directly rather than client-side
daily chunks. Strategy equity curves remain historical realized
`equity_snapshots`; each heartbeat writes `equity_snapshots.open_pnl` from the
same `live_trades` open-row uPnL aggregate used by NUI open positions and
Telegram. The UI displays current live marked equity as a separate state
(`latest realized equity + filtered live open uPnL`) so current broker exposure
is visible without mutating historical realized samples.
On shared Binance futures accounts, the graph/open-uPnL filter also relies on
the bridge ownership invariant: one `(symbol, direction)` aggregate can have one
current strategy owner. If a newer sibling strategy row owns the same aggregate,
older peer rows are closed in PG as `cross_strategy_duplicate_owner` and are no
longer included in strategy-wise or net open uPnL. This is an accounting
projection only; it does not send a broker close order.

For admitted strategy-owned positions, the reconciliation projection may sync
aggregate `qty` and weighted `entry_price` from the current NT cache/native
position after add-on fills. This is a reconciliation write, not a mark-price
heartbeat write. The invariant is that uPnL uses the same aggregate size and
weighted entry that the live engine/venue position currently holds; a first-fill
entry must not survive after a later same-direction add-on changes the weighted
average.

Apr 29 2026 hardening extends that same rule to the event boundary:

> `PositionChanged` is local cache state, not venue truth.

The bridge therefore no longer projects open-position size from
`PositionChanged.quantity`. The authoritative path is:

1. NT execution clients emit `PositionStatusReport`s.
2. The live execution engine reconciles those reports and publishes native
   `reports.execution.*` / `reports.execution.*.*` messages.
3. `NUIBridgeActor` projects `live_trades.qty`, `direction`, `side`,
   `pos_dir`, `entry_price`, and venue-supplied `current_price`/`upnl_usdt`
   from native execution reports and from the admitted strategy-owned NT cache
   projection during reconciliation cycles.
4. `PositionChanged` may still refresh non-authoritative fields such as
   `upnl_usdt`, but it does not own size.

The periodic reconciliation timer follows the same rule. It requests
NT-native execution mass status first and waits for a fresh native
snapshot before applying PG reconciliation actions. Direct Binance
position fetch is no longer the primary open-position truth writer.

Apr 29 2026 tightens the native snapshot contract further:

- `ExecutionMassStatus` with zero position reports is a valid flat venue
  snapshot, not a missing snapshot.
- The bridge clears its cached native position rows on each mass-status
  event and timestamps the mass-status itself, so old positions cannot
  survive a flat response.
- `VENUE_POSITIONS_SNAPSHOT.available=True` now means "native snapshot was
  received," even when `positions_total=0`.

That distinction matters operationally because a flat venue snapshot
should close the reconciliation loop, while a missing snapshot should
leave the loop pending.

The live execution engine now also uses NT-native position truth more
aggressively during periodic consistency checks. For a netting-mode
discrepancy it now:

1. Requests a fresh instrument-specific `PositionStatusReport`.
2. Reconciles that report immediately through NT's native netting
   reconciliation path.
3. Falls back to missing-fill history search only if the native repair
   report is unavailable or the discrepancy remains unresolved.

This gives one native repair path for the three important drift classes:

- same-side qty mismatch
- cache missing / venue open
- NT-only phantom / venue flat

Build/deploy contract:

- The supported runtime is a runner image built from the local vendored
  `nautilus_core/` tree.
- GHCR images should be produced from that same local-core build path.
- Vendor NT runtime fallback is intentionally fail-soft: managed
  `reduce_position` and native execution reconciliation are disabled
  rather than running on a partially compatible core.

That is intentionally simpler than adding a second venue-native operator
execution stack.

### 3.2.2 Operator retry / resubmit ownership

Operator retries are entries, not exits, so they must establish ownership
before reconciliation sees the venue position. The default SDK
`resubmit_order` path now performs three actions as one architectural unit:

```text
Dashboard Retry / Modify
     │
     ▼
nui_commands: resubmit_order {symbol, side, qty, ...}
     │
     ▼
SDK _default_resubmit_order
     │
     ├─ resolve NT instrument from actor.cache.instruments()
     ├─ mint PositionId:
     │    <InstrumentId>-<StrategyId>-OPERATOR_RETRY-<uuid>-LONG|SHORT
     ├─ report_open_trade(...,
          entry_tag='operator_retry',
          reason='operator_retry',
          nt_position_id=<same PositionId>)
     └─ actor.submit_order(order, position_id=...)
```

This closes the Apr 27 2026 LDO/SNX failure mode: the previous default
submitted the BUY but did not create `live_trades` ownership, so the
strategy reconciliation/orphan path closed the position about five minutes
later with NT's `MARKET_EXIT` tag. The invariant is now:

> Every operator-injected entry must have the same owner key in NT
> (`position_id`) and PG (`live_trades.nt_position_id`) before the next
> reconciliation cycle.

If the PG row cannot be created, the SDK refuses to submit the retry order.
Failing closed is intentional: a successful order without `live_trades`
ownership is exactly the orphan-close class this path is designed to remove.

Public SDK surface (any strategy or operator-callback can invoke):

| Method | Use |
|--------|-----|
| `client.close_position(trade_id, *, order_type, limit_price, fraction, reduce_only)` | Close (or partial-close) one position |
| `client.reduce_position(trade_id, fraction)` | Convenience wrapper |
| `client.close_all_positions(*, order_type, symbol)` | Flatten every open `live_trades` row for the strategy |

See [SDK_INTEGRATION.md §3](../SDK_INTEGRATION.md) for the contract and
[`examples/minimal_strategy.py`](../examples/minimal_strategy.py) for
the canonical wiring pattern.

### 3.3 REST data load (page navigation)

```
Browser navigates to Strategy page
  │
v3_app.jsx  useEffect mount
  │  parallel fetch:
  │    GET /api/v1/strategies/{sid}
  │    GET /api/v1/strategies/{sid}/trades
  │    GET /api/v1/strategies/{sid}/health
  │    GET /api/v1/strategies/{sid}/stats
  │    GET /api/v1/strategies/{sid}/show_config
  │    GET /api/v1/strategies/{sid}/metadata
  ▼
NTData._rawStrategy, ._openTrades, ._health, …
  │
NTStore.buildStrategy(sid)
  │  transforms + merges all raw data
  ▼
React state update → full strategy page render
```

### 3.4 Authentication flow

```
Browser  →  POST /api/v1/token/login  {password}
Manager  →  bcrypt.verify(password, stored_hash)
         →  issue JWT (access_token: 15min, refresh_token: 7d)
Browser  →  stores tokens in localStorage

Every request:
  Browser  →  Authorization: Bearer <access_token>
  Manager  →  jose.verify(token, JWT_SECRET)

Token refresh:
  Browser  →  POST /api/v1/token/refresh  {refresh_token}
  Manager  →  verify refresh → new access_token
```

---

## 4. Persistence Model

### 4.1 PostgreSQL — two-writer dual schema (3.1.14+)

The strategy process is the only writer for the WS-2 schema (via the in-process bridge actor). The CDC translator is the only writer for the WS-3 canonical schema. The manager **reads** from both schemas (plus issuing NOTIFY commands); it never writes to either.

**Source of truth and ownership invariant** (carried forward from `[3.1.10]`, unchanged under Option E):

> NT Cache (in-memory, inside each strategy process) is the truth source for position state, fill history, and order linkage. PostgreSQL is downstream projection — never authoritative for strategy ownership decisions.

The reconciler reads from NT Cache. Two write-through paths project NT Cache events into PG, each with its own table set:

#### 4.1.A — WS-2 schema (bridge actor writes; production data plane)

In-process per strategy. Subscribes to NT-core's in-memory MessageBus, projects events into denormalized strategy-friendly tables. **Every UI consumer, alert, and dashboard reads from these tables today.**

| Table | Owner | Description |
|---|---|---|
| `live_trades` | bridge actor | Open + closed positions; `nt_position_id` is the NT ownership key, `id` is the operator-routing key |
| `order_events` (`dismissed_at`) | bridge actor + NT-V3 init | Failed-entry rows; `NULL` = visible to operator |
| `reconciliation_log` | bridge actor | Reconciliation cycle outcomes per strategy |
| `equity_snapshots` | bridge actor | Per-strategy equity timeseries |
| `portfolio_stats` | bridge actor | Aggregated portfolio KPIs |

#### 4.1.B — WS-3 canonical NT-core schema (CDC translator writes; observability)

Out-of-process, single instance. Subscribes to per-trader Redis streams (XREADGROUP consumer group `cdc-translator`), decodes msgpack, projects to NT-core's normalized canonical schema. Idempotent (`ON CONFLICT DO NOTHING`/`UPDATE`). **No production consumer reads from these tables today** — they exist for analytics, future portability, and as a forensic second copy.

| Table | Owner | Source events | Notes |
|---|---|---|---|
| `"instrument"` | translator | `CurrencyPair`, `CryptoPerpetual`, `CryptoFuture`, `Equity`, `Future`, `Option`, `Crypto`, `OptionsContract` | spot + perp + future definitions |
| `"currency"` | translator | FK stub upserts via base/quote/settlement | populated lazily before `"instrument"` insert |
| `"trader"` | translator | FK stub on first event referencing trader_id | one row per running strategy |
| `"strategy"` | translator | FK stub on first event referencing strategy_id | NT internal strategy_id (e.g. `Newstrategy4dcaCTL_NTStrategy-000`) — distinct from logical id used in `live_trades` |
| `"account"` | translator | `AccountState` initial | one row per Binance account |
| `"account_event"` | translator | `AccountState` updates | jsonb `balances` + `margins` |
| `"order"` | translator | `OrderInitialized`, `OrderAccepted`, `OrderFilled`, `OrderCanceled`, `OrderRejected`, `OrderExpired`, `OrderModified`, plus `OrderUpdated`/`OrderCancelRejected`/`OrderModifyRejected`/`OrderTriggered`/`OrderPendingUpdate`/`OrderPendingCancel`/`OrderSubmitted`/`OrderEmulated`/`OrderReleased`/`OrderDenied` | full lifecycle |
| `"order_event"` | translator | every order event above | one row per event for full audit trail |
| `"position"` | translator | `PositionOpened`, `PositionChanged`, `PositionClosed` | `PositionStatusReport` is intentionally in `SKIP_TYPES` (snapshot, not lifecycle); pre-existing positions backfill on next lifecycle event |
| `"trade"` | translator | `OrderFilled` (one row per fill) | links to `"order"` and `"instrument"` |

> **Quoted names**: NT-core's canonical schema uses reserved-word table names that require double-quoting in SQL (`"order"`, `"position"`, `"trade"`). Always quote them. Strategy-side scripts (`scripts/cold-archive.sh`, `scripts/hot-tier-trim.sh`, etc.) handle this — preserve the quoting if you fork them.

#### 4.1.C — Manager-owned + supporting tables

| Table | Owner | Description |
|---|---|---|
| `strategies` | NT-V3 init | Strategy registry (logical strategy_id, capabilities, account_type) |
| `nui_strategy_metadata` | NT-V3 | UI-level key/value metadata |
| `nui_heartbeats` | NT-V3 | Actor heartbeat log |
| `nui_command_log` | NT-V3 | Command audit trail |
| `nui_risk_state` | NT-V3 | Per-strategy risk circuit state |
| `nui_audit_log` | NT-V3 | Operator command outcomes (`cmd_executed:*`) |
| `cold_archive_log` | WS-1 | One row per (table, month) archived to CSV+zstd by `cold-archive.sh` |

#### 4.1.D — Marketdata (separate writer)

| Table | Writer |
|---|---|
| `candles`, `candles_5m`, `funding_rates`, `market_caps` | `nt-v3-binance-data-updater` container — independent of trading state |
| `initial_backfill_log` | `initial_historical_backfill.py` (one-shot at first deploy); operational sentinel only |

**Bootstrap on fresh deploy (3.1.18+).** The marketdata tables start empty
on a brand-new install but every strategy needs lookback windows of 30
days to 2+ years. Three pieces collaborate to seed and keep them fresh:

1. **`initial_historical_backfill.py`** — runs once at the data-updater
   container's first startup (gated on `initial_backfill_log` sentinel +
   empty-table check). Loads ~38M rows / 6-8 GB across 1d/6h/funding/1h/5m
   targets in cheapest-first order so a partial failure leaves the most
   important data (1d for BTC regime) in place. Sub-second no-op on every
   subsequent restart. Fully tunable per-target via `INITIAL_BACKFILL_DAYS_*`
   env vars; full design in the script's module docstring.
2. **`binance_data_refresh_loop.sh`** — hourly cron that fires 1h/5m
   candle fetches at HH:10/HH:15 and the 6h/1d/funding fetches at their
   respective boundary cadences. Idempotent (`ON CONFLICT DO NOTHING`).
   The container runs non-root with `read_only: true`; its host log
   bind-mount (`./logs/binance-data-updater`) must be provisioned by
   `scripts/setup-host-dirs.sh` as UID 1000. This is part of the
   LD-43/W1.T2/FM-14 hardening from the A→B→B+ plan: logging must not
   depend on Docker auto-created bind-mount ownership.
3. **`scan_marketdata_gaps.py`** — daily 04:30 UTC safety-net job that
   scans every marketdata table for missed time slots (LAG window-function
   detection, not the obvious cross-join generate_series, which would
   balloon to billions of expected slots) then re-runs each `fetch_data.py`
   call to fill any gap. Active-symbol filter excludes delisted symbols
   that fetch_data can't reach anyway.

#### 4.1.E — Dormant tables (Phase 7 was cancelled; no DROP planned)

The original WS-2 plan included a Stage 5 to drop these as "dead." Verification revealed they have live writers + live readers — the rename was misleading, not the schema.

| Table | Writer | Reader | Status |
|---|---|---|---|
| `fills` | translator (legacy projection) | manager analytics | live; keep |
| `position_snapshots` | bridge (legacy projection) | runner reconciliation | live; keep |
| `position_check_events` | bridge (NT msgbus subscription) | analytics | live; keep |
| `reconciliation_events` | bridge | analytics | live; keep |

**Drops were originally deferred to WS-3 Phase 6 (renumbered Phase 7). Phase 7 is formally CANCELLED 2026-05-03** — bridge stays permanently, so these tables stay too. The "dormant" classification is retained as a label only because they're low-volume; storage tiering treats them as zero-row audit tables.

#### 4.1.F — Idempotency + replay model (translator)

Translator writes are idempotent at every level:

- `"instrument"` / `"currency"` / `"trader"` / `"strategy"` / `"account"`: `INSERT ... ON CONFLICT (id) DO NOTHING` (FK stubs)
- `"order"`: `INSERT ... ON CONFLICT (client_order_id) DO UPDATE SET status = ...` (lifecycle progression)
- `"order_event"`: `INSERT` (append-only; event_id is unique)
- `"position"`: `INSERT ON CONFLICT (id) DO NOTHING` for opens; `UPDATE` for changes/closes
- `"trade"`: `INSERT ON CONFLICT (id) DO NOTHING` (trade_id from venue is the natural key)

Forensic replay procedure: stop translator → `XGROUP DESTROY` consumer group on the affected stream(s) → start translator. Stream entries replay from offset 0; idempotent inserts rebuild canonical state. Pre-existing rows are not overwritten (DO NOTHING) or are updated to the latest event (UPDATE) — both safe.

#### 4.1.G — Bridge↔canonical cross-writer reconciliation (3.1.15+)

The two writers have **independent failure domains**: the bridge actor is in-process per strategy and shares the strategy's lifecycle (stops on graceful shutdown, dies on crash); the CDC translator is out-of-process and continues consuming events from the Redis stream regardless of strategy state. The translator can therefore capture events the bridge missed, and the WS-3 canonical schema can be ahead of WS-2 `live_trades` in pathological cases.

The most common case is the **shutdown-race**: a strategy's `on_stop` calls `close_position()` for graceful flatten, NT-core stops the bridge actor first as part of its shutdown sequence, then the resulting `PositionClosed` event fires *after* the bridge has unsubscribed from the in-process MessageBus. The translator (subscribed via Redis, out-of-process) captures the same event and updates `"position".ts_closed` correctly. The bridge's `live_trades` row is left at `status='open'`. The cold-start guard added during WS-2.1 hardening (`[3.1.10]`) correctly refuses to close it (it can't distinguish "stale-from-shutdown-race" from "fresh-cold-start-cache-not-loaded-yet"), so the row stays stale until the next position event clears it — which may never happen.

The fix (NT-core-aligned, shipped 3.1.15+): the bridge's `_project_cache_to_pg` runs a one-shot idempotent `UPDATE ... FROM "position"` at the start of every projection cycle. For any `live_trades` row where `status='open'`, `nt_position_id` is non-empty and not `-EXTERNAL`, and the canonical row keyed by that exact `PositionId` says `signed_qty=0` with a populated `ts_closed`, the bridge projects the canonical close into WS-2: `status='reconciled_closed'`, `recon_status='reconciled_closed'`, `exit_ts` copied from canonical's `ts_closed` (NT-core's actual close timestamp).

A **freshness guard** prevents re-open races: only rows where `live_trades.created_ts < canonical.ts_closed` are touched, so a fresh open with a re-used `PositionId` can't be falsely closed by stale canonical state before the translator processes the new `PositionOpened`.

This is exactly NT-core's `_check_position_discrepancy` philosophy applied between the two writers rather than between cache and venue: explicit comparison with the authoritative source, then projection of the correct state. State is reconstructed from authoritative storage on bridge boot rather than retained-and-patched from the previous session. EXTERNAL rows are excluded; the cold-start guard remains as the second-line defense for the rarer case where canonical also has no record.

```
┌─────────────────┐  PositionClosed   ┌─────────────────┐
│ NT-core         │ ──── (event) ───▶ │ in-proc bridge  │  graceful shutdown:
│ MessageBus      │                   │ actor (per      │  bridge stops BEFORE
│ (in-process)    │                   │ strategy)       │  this event ⇒ MISSED
└────────┬────────┘                   └─────────────────┘  ⇒ live_trades stale
         │  same event also
         │  goes to Redis
         ▼
┌─────────────────┐                   ┌─────────────────┐
│ Redis stream    │ ──── (XREAD) ───▶ │ CDC translator  │  out-of-process,
│ (RedisMessage   │                   │ (single inst)   │  doesn't share
│ BusDatabase)    │                   │                 │  strategy lifecycle
└─────────────────┘                   └────────┬────────┘  ⇒ canonical CORRECT
                                               │
                                               ▼
                                      "position".signed_qty=0,
                                      ts_closed=<actual close ts>

On next bridge boot, _project_cache_to_pg's pre-fetch step
joins live_trades open rows to "position" by PositionId and
projects canonical's truth into WS-2. live_trades catches up.
```

Implementation: `nui_bridge_actor._reconcile_open_pg_against_canonical(strategy_id)` (see source for full SQL). Called from `_project_cache_to_pg` before `_fetch_pg_open_trades`, so the cold-start guard sees the post-reconciliation state. Failure is non-fatal (try/except with rollback). Idempotent — safe on every cycle, not just startup.

#### 4.1.H — Schema migration scripts

The 37 init scripts in `postgres/init/` (count as of A2.T3 closure
2026-05-26 — count is FROZEN, locked by `tests/test_init_file_count.py`)
create the NT-V3 tables and set up NOTIFY triggers. All are idempotent
(`CREATE TABLE IF NOT EXISTS` / `CREATE ROLE … IF NOT EXISTS` / DO-block
guards / `CREATE OR REPLACE TRIGGER` patterns) so the same files can be
re-applied against an existing volume via `./scripts/init-db.sh`
without aborting under `psql -v ON_ERROR_STOP=1`.

**Post-A2.T3 schema-change policy.** The `postgres/init/*.sql` set is
FROZEN at A2.T3 closure. Any new schema change must ship as an
`alembic/versions/00X_*.py` revision, NOT as a new init file. The
manager refuses to boot (`assert_alembic_at_head()` in
`nui/manager/db.py`) if the DB's `alembic_version.version_num` does not
match the head bundled in the manager image — see
[TROUBLESHOOTING.md §18](../TROUBLESHOOTING.md#18-alembic--schema_migrations-ledger-a2t3)
for the three operator-actionable boot-failure states + their recovery
commands.

**Applied-version ledger (AUD-023).** Every init file ends with a tail
`INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql',
'<md5>') ON CONFLICT DO NOTHING;`. The tail is auto-regenerated by
`scripts/sync_schema_migrations_checksums.sh` (pre-commit hook fires on
any `postgres/init/*.sql` edit; the
`tests/test_schema_migrations_drift.py` CI gate backs it up). Operators
can audit "which init file was applied at what time" via
`SELECT filename, applied_ts FROM schema_migrations ORDER BY applied_ts`.

**Alembic baseline.** `alembic/versions/001_baseline.py` is a no-op
upgrade (the pre-baseline schema is owned by `postgres/init/*.sql`, not
by Alembic). The first time a manager image with A2.T3 boots against a
DB, `postgres/init/02c_alembic_baseline_stamp.sql` seeds
`alembic_version='001_baseline'` directly via plain SQL (no `alembic stamp`
command needed — the manager image bundles `alembic.ini` + `versions/`
at `/app/alembic/` so `script.get_current_head()` resolves locally).

**Recently added scripts (verified `ls postgres/init/*.sql`, 2026-05-26):**

- `00a_schema_migrations.sql` — applied-version ledger table (A2.T3 Commit 1).
- `02a_pgbackrest_role.sql` — `CREATE ROLE postgres WITH LOGIN SUPERUSER REPLICATION` for pgBackRest peer-auth (`[3.1.16]`).
- `02b_schema_migrations_grants.sql` — grants on the ledger (A2.T3 Commit 1; runs after `02_permissions.sql` so `strategy_user` exists).
- `02c_alembic_baseline_stamp.sql` — pure-SQL stamp of `alembic_version='001_baseline'` (A2.T3 Commit 1; avoids the chicken-egg of running `alembic stamp` via `docker compose exec manager`).
- `29_nui_audit_log_notify.sql` — PG NOTIFY trigger that emits an `OPERATOR_COMMAND` envelope on every `cmd_executed:*` audit row, picked up by telegram-relay.
- `30_order_events_dismissal.sql` — `order_events.dismissed_at TIMESTAMPTZ` column + partial index `idx_order_events_undismissed_rejections` for server-side durable Failed-Entries dismissal.
- `31_cold_archive_log.sql` — Cold-tier audit log table (WS-1 Stage 4, 2026-05-02).
- `32_retention_policy.sql` — Hot-tier retention policy comments (WS-1 Stage 2, 2026-05-02).
- `35_audit_log_immutability.sql` / `37_aud009_*` — explicit `BEGIN`/`COMMIT` blocks removed (A2.T3 Commit 0; were incompatible with `ON_ERROR_STOP=1`).

**Storage layout (host bind-mount, 3.1.0+).** PG's data directory and the WAL
archive live on the host filesystem under the compose project root, not in a
Docker named volume:

```
./data/
  postgres/        ← PG cluster data (UID 70 inside container)
  postgres-wal/    ← archived WAL segments (UID 70)
./backups/
  hourly/   daily/   weekly/    ← rolling pg_dump output (UID 1000)
```

This survives `docker volume rm`, `docker compose down -v`, and the named
volume's accidental removal in general. See
[§9 Durability Layer](#9-durability-layer-tier-a) for the full recovery model.

#### 4.1.I — Adding a new schema migration (post-A2.T3)

Init files are FROZEN; new schema changes are Alembic-only.

```bash
# 1. Generate a new revision skeleton (run from repo root or inside manager).
cd <repo-root>
alembic -c alembic/alembic.ini revision \
    --rev-id 002_my_change \
    -m "add foo column to live_trades"

# 2. Edit alembic/versions/002_my_change.py.
#    - upgrade(): explicit DDL. Use op.add_column / op.create_index etc.
#    - downgrade(): MANDATORY non-stub body. The CI gate
#      tests/test_no_stub_downgrades.py rejects `pass`,
#      `raise NotImplementedError`, and `...` so prod can always be
#      rolled back if the migration ships incorrectly.

# 3. Update tests/test_pg_indexes_present.py EXPECTED_INDEXES if the
#    migration adds an index. Same PR.

# 4. Run locally against a dev PG to verify upgrade + downgrade both work:
alembic -c alembic/alembic.ini upgrade head
alembic -c alembic/alembic.ini downgrade -1
alembic -c alembic/alembic.ini upgrade head

# 5. Deploy ordering (CRITICAL — out-of-order causes Case-C manager boot
#    failure per TROUBLESHOOTING.md §18):
#    a) Apply the migration to prod PG FIRST:
docker compose exec manager alembic \
    -c /app/alembic/alembic.ini upgrade head
#    b) THEN roll the new manager image (which bundles the revision file).
docker compose up -d --force-recreate manager
```

If you ever need to ship a new file under `postgres/init/*.sql` (rare —
only cluster-level configuration that genuinely can't be expressed via
Alembic), bump `EXPECTED_COUNT` in `tests/test_init_file_count.py` in
the same commit. The pre-commit hook
`scripts/sync_schema_migrations_checksums.sh` will auto-append the tail
INSERT for the ledger.

#### 4.1.J — Phase 1 Binance accounting observations

Phase 1 adds an observation plane; it does not add a strategy wallet or a
trading control plane. Binance supplies signed evidence for the shared Futures
USDT account, but Phase 1 keeps its epoch and read model in `RECONSTRUCTING` and
therefore withholds the authoritative headline. Signed account observations
retain wallet, margin, available, and unrealized values. Exchange-signed
`REALIZED_PNL`, `FUNDING_FEE`, and `COMMISSION` income events retain their
original signs, but their aggregate is not exposed as realized headline PnL
without an active epoch. Per-runner NT account rows and `live_trades` remain
explicitly labelled diagnostics because multiple runners can repeat one
shared account value.

`accounting-coordinator` reuses the signed transport in
`nui/sdk/venue_binance.py`, the canonical DSN resolver, PostgreSQL, the existing
component-state event table, and the `nautilus_events` notification channel.
It targets a five-second poll and writes exact `NUMERIC(38,18)` observations to:

| Table | Phase 1 responsibility |
|---|---|
| `accounting_pools` | Stable venue/account/pool identity and eligibility |
| `accounting_epochs` | Approved fixed reconstruction cutoff and immutable provenance |
| `venue_account_snapshots` | Signed account values, source/fetch time, revision, mode, and freshness |
| `venue_account_events` | Idempotent raw Binance income events |
| `accounting_ingestion_watermarks` | Transactional covered-through cursor, overlap boundary, and last successful fetch |

A PostgreSQL session advisory lock derived from the pool key elects one writer.
A follower that cannot acquire the lock performs no signed read and no write.
For an eligible Binance Futures USDT pool without an epoch, the leader invokes
the `accounting_owner`-owned `SECURITY DEFINER` function
`ensure_approved_accounting_epoch`. It can only create or return the approved
`RECONSTRUCTING` / `VENUE_INCOME_REPLAY` epoch with fixed cutoff
`2026-10-22 19:11:53+00`; the coordinator has no direct epoch insert/update
grant. If the leader session disappears, PostgreSQL releases the lock and a
follower can take over; it resumes that same epoch and re-reads a five-minute
income overlap without crossing the cutoff. Stable venue identity deduplicates
overlap before the watermark moves, and events plus watermark commit in one
transaction. `cursor_event_time` means income covered through the successful
window end and advances even when the window contains no events.

The observation is eligible only when a USDT row and Futures Single-Asset Mode
are proven. A snapshot older than 30 seconds is stale. Missing evidence,
invalid mode, reconstruction, or failed account/income reads remain explicit
states; the read model never substitutes a legacy sum. A valid decimal zero is
preserved as evidence, but it is not an authoritative Phase 1 headline. The
existing `/api/v1/account-state` and `/api/v1/reports/capital-summary` routes,
NUI Account/Portfolio surfaces, and Telegram summary expose the same state.
Only `ACCOUNTING_MODE=display` plus a `fresh` active-epoch model could permit
the Binance values to occupy the headline, and the Phase 1 coordinator never
produces that combination.

The mode boundary is intentionally narrow:

| Mode | Coordinator | Account headline |
|---|---|---|
| `off` (default) | No signed reads; health heartbeat reports `off` | Authoritative values unavailable; legacy data stays diagnostic |
| `observe` | Persists signed observations and health state | No authoritative headline cutover |
| `display` | Same observation behavior as `observe` | Unavailable in Phase 1 because the model remains `reconstructing` |

Mode changes are deployment operations requiring operator approval. The
code-complete checkpoint authorizes neither `off → observe` nor
`observe → display`; the latter remains a post-canary operator gate and still
fails closed while the epoch is `RECONSTRUCTING`. Phase 1's only epoch creation
is the constrained automatic fixed-cutoff bootstrap above; it cannot activate, reset, or tie out
an epoch, seed a configured wallet, allocate capital, reserve orders, change
strategy sizing, or alter entry/exit execution. See the
[accounting coordinator runbook](runbooks/accounting-coordinator.md).

### 4.2 SQLite WAL (manager-local state)

The manager maintains a local SQLite database (`nui_manager.db`, WAL mode) for
state that is not stored in Postgres:

| Table | Description |
|-------|-------------|
| `sessions` | Active JWT refresh tokens |
| `ui_state` | Per-user dashboard preferences |
| `command_results` | Short-term command result cache |

SQLite is single-writer; WAL mode allows concurrent reads without blocking.

### 4.3 Redis (3.1.14+ — NT-core MessageBus stream broker)

Redis 7 backs NT-core's `RedisMessageBusDatabase`. Each strategy publishes every NT-core MessageBus event (every order lifecycle transition, every position event, every account state, etc.) to a per-trader stream. The CDC translator consumes these streams via XREADGROUP and projects events into the canonical NT-core PG schema (§4.1.B).

**Storage layout** (host bind-mount):

```text
./data/redis/
  appendonlydir/             ← AOF segments (everysec fsync)
```

**Configuration** (in `docker-compose.yml`):

| Setting | Value | Why |
|---|---|---|
| `--appendonly yes` | AOF persistence on | NT-core MessageBus events are not safe to lose; RDB snapshots alone leave a multi-second loss window |
| `--appendfsync everysec` | fsync once per second | At-most 1s of write loss on Redis crash; ~10× write throughput vs `always`. Producer is local (same host) so this is the right balance |
| `--maxmemory 1gb` | hard cap | Prevents unbounded growth |
| `--maxmemory-policy noeviction` | overflow ⇒ OOM error, not silent loss | Stream entries cannot be evicted — losing one means losing a trading event. NT-core's mpsc buffers on OOM until reconnect |
| `--save ""` | RDB snapshots disabled | AOF is the single source of persistence; RDB on top would compete for disk I/O during AOF rewrites |
| `autotrim_mins: 60` (per stream, set in strategy YAML) | NT-core trims old entries every 60 min | Caps stream length; prevents AOF growth |

**Stream naming**: `trader-<TRADER_ID>:nautilus_msgbus`. One stream per running strategy. Examples (3.1.14 production):

- `trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus`
- `trader-S1-VD-BINANCE-NT:nautilus_msgbus`
- `trader-S1-VD-V12-BIDIR-BINANCE-NT:nautilus_msgbus`
- `trader-AT-V11-HO-BINANCE-NT:nautilus_msgbus`

**Stream entry format** (per XADD):

```text
field "topic"   = bytes  e.g. b"events.fills.BNBUSDT-PERP.BINANCE"
field "payload" = bytes  msgpack-encoded NT-core domain event dict
                          (encoding governed by MessageBusConfig.encoding)
```

**Consumer group**: `cdc-translator` (single group, single consumer `translator-1`). Translator joins each stream on first discovery (XGROUP CREATE id=0 mkstream); replays from offset 0 if the group is destroyed. At-least-once delivery semantics; idempotent translator inserts handle replay safely.

**Backup policy**: `data/redis/appendonlydir/` is bind-mounted on the host filesystem. **Not** covered by pgBackRest. Add to host-level snapshot procedure (same tier as `data/postgres/` and `data/pgbackrest-repo/`). At ~10 events/sec aggregate with 60-min autotrim, steady-state AOF size is ~50-300 MB; growth is bounded by autotrim + AOF rewrite.

**Network**: `redis:6379` is published only on the internal `nautilus-net` Docker network. Not exposed to host or external. No password — the network boundary is the trust boundary. See [§7 Trust Zones](#7-trust-zones-and-security-boundary).

### 4.4 Secrets (file-based)

All secrets live in `secrets/*.secret` files, mounted into the manager
container as Docker secrets (or plain volume mounts in dev):

```
secrets/
  nautilus_ui_password.secret   ← bcrypt hash of dashboard password
  jwt_secret.secret             ← 256-bit random JWT signing key
  postgres_password.secret      ← PG superuser password
  telegram_token.secret         ← optional Telegram bot token
  accounting_dsn.secret         ← scoped accounting_coordinator login DSN
  accounting_manager_dsn.secret ← separately provisioned accounting_manager read-only DSN
  binance_*_api_{key,secret}.secret ← signed read credentials selected for the approved venue mode
```

Secrets are never baked into images. The manager reads them at startup from
`/run/secrets/` (Docker) or `secrets/` (bare-metal fallback).

Alembic revision 011 creates the no-login `accounting_owner`,
`accounting_ingest`, and `accounting_reader` capability roles plus the
service-facing `accounting_coordinator` and `accounting_manager` roles. The
credential provisioning workflow makes only the required service role a login;
the grant workflow gives the coordinator observation writes, manager/relay
named reads, and no accounting mutation rights to `strategy_user`. The
coordinator and manager credentials are provisioned separately. The manager
mounts `accounting_manager_dsn.secret` as `/run/secrets/accounting_dsn`, opens
a dedicated `accounting_manager` pool, and uses that pool for account-state and
accounting health reads. The accounting health probe queries only the five
accounting tables, not the general manager pool or the component-state event
table. All new objects are revoked from `PUBLIC` before narrow grants.

---

### 4.5 DORMANT path — `funding_adjustments` / `PositionAdjusted` (⚠ not wired in the vendored NT core)

> **Status (verified 2026-06-19): inert. Built on an NT-core contract that does not hold in the vendored `nautilus_core`. Documented here so a future implementer knows the gap and the path to make it real. See memory `project_funding_adjustments_dormant_path_2026_06_19.md`.**

**Intent (why it exists).** The Alignment sprint (`AL-P1-SCHEMA-002` table + `AL-P1-POSADJ-001` capture; commit `5b8bd49`) added the `funding_adjustments` table + the `NUIBridgeActor` `PositionAdjusted` handler to enable **per-position PnL decomposition** — splitting realized PnL into price-movement vs **funding fees** (perps, 8-hourly) vs commission, with an app-computed `cumulative_pnl`. Consumer: the manager report endpoint at `nui/manager/routers/risk.py` (`AL-P1-POSADJ-001: Funding payment history for PnL decomposition`).

**Why it is dormant.** The design assumed NT core *generates and publishes* `PositionAdjusted(FUNDING)` on `events.position.{strategy_id}`. In the vendored core it does neither:
- `PositionAdjusted` is **generated only** in `Position.apply()` ([model/position.pyx:598](../../nautilus_core/nautilus_trader/model/position.pyx#L598)), gated to **spot** `CurrencyPair` with **base-currency commission** (`is_spot_currency and commission.currency == base_currency`). There is **no FUNDING generator** anywhere (the `PositionAdjustmentType.FUNDING=2` enum and the Binance `FUNDING_FEE` enum exist but are never used to build an event).
- It is **never published to the message bus**: `apply_adjustment` ([position.pyx:635](../../nautilus_core/nautilus_trader/model/position.pyx#L635)) only *stores* it on the `Position` object's adjustment history; the execution engine publishes only `PositionOpened/Changed/Closed` and never imports `PositionAdjusted`. So the bridge's `isinstance(event, PositionAdjusted)` branch never fires → `funding_adjustments` receives zero rows.

**Consequences.**
- For the live **futures** fleet, `PositionAdjusted` is doubly inert (spot-only generation + never published). Funding-fee PnL is **not** decomposed into this ledger.
- The **spot** commission adjustment's *position-quantity correction* (decrement base-asset qty by the base-currency fee — the "phantom base-asset dust" accounting fix) DOES still work, because it runs in-process via `Position.apply()`, not via the bus. Only the **DB ledger row** is missing. This is NOT an exchange-side dust sweep; futures residual-flatten ("dust after close") is handled by the close-all / reduce-only / orphan-close + Phase 15 force-exit path, not by `PositionAdjusted`.

**To make it real (future implementation).** Pick a source that actually carries funding/commission and write it into `funding_adjustments`:
1. **Binance income stream (recommended for perps):** consume the futures `FUNDING_FEE` income events (REST `/fapi/v1/income` or the user-data stream) in the bridge/adapter and write funding rows directly — this is the authoritative venue source for perp funding, independent of NT's `PositionAdjusted`.
2. **Generate + publish `PositionAdjusted(FUNDING)` in NT core / the Binance adapter** (closer to the original design): emit the event from the adapter's funding handler and publish it on `events.position.*` so the existing bridge handler lights up. Larger, touches vendored core.
3. **Spot commission ledger:** if spot is traded and the ledger is wanted, publish the existing spot `PositionAdjusted(COMMISSION)` (already generated) so the bridge can persist it.

Whichever path: the writer + `init/44` idempotency key (`position_id, ts_event, adjustment_type, event_id`) are already hardened (SCH-010) and ready to receive rows. Also correct the stale bridge comment claiming the engine publishes `PositionAdjusted` ("verified in execution/engine.pyx:869" — that line is only the topic-name helper).

---

## 5. Frontend Architecture

### 5.1 Layer model

```
┌─────────────────────────────────────────────────────┐
│  React 18 (JSX, no bundler in browser)              │
│                                                     │
│  v3_app.jsx     — pages, layout, SSE wiring         │
│  v3_ext.jsx     — positions, reports, admin panels  │
└───────────────────────┬─────────────────────────────┘
                        │ reads / writes
┌───────────────────────▼─────────────────────────────┐
│  NTStore  (global state — single source of truth)   │
│                                                     │
│  strategies{}   positions{}   portfolio{}           │
│  riskEngine{}   heartbeats{}  adminHealth{}         │
└───────┬───────────────────────────────┬─────────────┘
        │ transforms from              │ commands via
┌───────▼──────────────┐   ┌───────────▼─────────────┐
│  NTData              │   │  NTBus                  │
│  raw SSE / REST cache │   │  REST call dispatcher   │
│  _rawStrategy{}       │   │  forceExit()            │
│  _upnlByStrategy{}    │   │  modifyStop()           │
│  _adapterConfig{}     │   │  startStrategy()        │
└──────────────────────┘   └─────────────────────────┘
```

**NTStore is the only object JSX reads from.** NTData is an intermediate
buffer. NTBus is write-only from JSX's perspective.

### 5.2 SSE event → store update mapping

| SSE event type | NTData handler | NTStore update |
|---------------|----------------|----------------|
| `upnl_tick` | `_handleUpnlTick` | `strategies[sid].positions[*].upnl` |
| `risk_state_change` | `_handleRiskState` | `riskEngine[sid].circuit` |
| `heartbeat` | `_handleHeartbeat` | `heartbeats[sid]` |
| `command_result` | `_handleCommandResult` | toast queue |
| `strategy_state` | `_handleStrategyState` | `strategies[sid].state` |
| `stats_calculated` | refetch `/api/v1/stats` | `portfolio.stats` |
| `venue_positions_snapshot` | `fetchAllData()` | full reload |

### 5.3 Key helpers

```
_circuitFromState(state) → "normal" | "armed" | "tripped"
  Maps NT trading state string to 3-value UI circuit chip contract.
  halted → tripped, armed → armed, everything else → normal.

_isFuturesStrategy(s) → bool
  Reads NTData._adapterConfig[sid].account_type.
  Gates funding/basis/index panels to futures accounts only.

_firstNum(...candidates) → number | null
  Returns first finite number from candidates list.
  Used for stop_price / sl_price / hard_floor_stop forward compat.
```

---

## 6. Build Pipeline

### 6.1 Docker multi-stage build

```
FROM node:20-alpine AS frontend-builder
  WORKDIR /src
  COPY manager/static/v3/package*.json ./
  RUN npm ci
  COPY manager/static/v3/ .
  RUN npm run build          ← Babel JSX → dist/v3_{app,ext}.js

FROM python:3.12-slim
  WORKDIR /app
  COPY manager/requirements.txt .
  RUN pip install --no-cache-dir -r requirements.txt
  COPY manager/ .
  COPY --from=frontend-builder /src/dist ./static/v3/dist
  CMD ["uvicorn", "manager:app", "--host", "0.0.0.0", "--port", "8095"]
```

The `COPY --from=frontend-builder` **overwrites** the committed `dist/`
fallback with a freshly compiled bundle on every `docker build`.

### 6.2 Belt-and-suspenders dist/

The `dist/` directory is committed to the repository. This serves two
purposes:

1. **Non-Docker deploys**: running `python manager.py` directly uses the
   committed bundle without needing Node.
2. **Build failure recovery**: if the Docker builder stage fails (e.g., npm
   registry down), the image still contains usable JS from the last commit.

The committed files are never stale in production because every `docker build`
overwrites them with a fresh compile.

### 6.3 Postgres initialization

```
postgres/init/
  01_extensions.sql
  02_schema.sql
  03_strategies.sql
  …
  21_triggers.sql
```

Postgres Docker image runs all `*.sql` files in `init/` in lexicographic
order on first start (volume empty). They are **not** re-run on subsequent
starts. Use `scripts/db-migrate.sh` for incremental migrations after first
deploy.

---

## 7. Trust Zones and Security Boundary

```
┌─────────────────────────────────────────────────────────────────┐
│  UNTRUSTED ZONE  (public internet / LAN)                        │
│                                                                 │
│   Browser operator                                              │
│     ↓ HTTPS (reverse proxy terminates TLS)                      │
└─────────────────────────────────────────────────────────────────┘
                    ↓ HTTP (internal)
┌─────────────────────────────────────────────────────────────────┐
│  DMZ  (reverse proxy + manager)                                 │
│                                                                 │
│   Caddy / Nginx / Traefik  → NT-V3 Manager :8095               │
│                                                                 │
│   Auth boundary: JWT Bearer required on all /api/v1/* routes   │
│   Exception: /api/v1/ping, /api/v1/token/login (public)        │
└─────────────────────────────────────────────────────────────────┘
                    ↓ Docker network (nautilus-net)
┌─────────────────────────────────────────────────────────────────┐
│  TRUSTED ZONE  (internal Docker network — not exposed)          │
│                                                                 │
│   PostgreSQL :5432       (no external port binding in prod)     │
│   Redis :6379  (3.1.14+) (no external port binding; no auth —   │
│                            network boundary IS the trust        │
│                            boundary; no password)               │
│   nt-v3-cdc-translator    (inbound: none; outbound: redis +     │
│                            postgres on internal net only)       │
│   nt-v3-health-monitor    (inbound: none; outbound: redis +     │
│                            postgres + docker-socket-proxy)      │
│   nt-v3-telegram-relay    (inbound: none; outbound: postgres +  │
│                            external Telegram API)               │
│   Strategy containers     (inbound: none; outbound: postgres +  │
│                            redis + exchange APIs)               │
│                                                                 │
│  Bridge sub-net (3.1.14+):                                      │
│   nt-v3-backup-net  (private, scheduler ↔ backup-socket-proxy   │
│                      only — see §6 + STORAGE_TIERING.md)        │
└─────────────────────────────────────────────────────────────────┘
```

**Critical rules:**
- Postgres port `5432` must **not** be bound to `0.0.0.0` in production.
  It should only be reachable on `nautilus-net`.
- Redis port `6379` must **not** be bound to `0.0.0.0` in production.
  It should only be reachable on `nautilus-net`. **Redis runs without a
  password** — the network boundary is the trust boundary. If Redis is
  ever exposed beyond `nautilus-net`, switch to `requirepass` + a
  Docker secret immediately.
- The manager's `8095` port should be firewalled and accessed only through
  the reverse proxy.
- JWT secrets rotate by replacing `secrets/jwt_secret.secret` and
  restarting the manager (all sessions invalidated).
- The CDC translator's PG password (`secrets/pg_password.secret`) is
  the same one used by the bridge — rotation procedure must restart
  both consumers.

---

## 8. Failure Modes and Resilience

### 8.1 Postgres goes down

| Component | Behavior |
|-----------|----------|
| Manager REST endpoints | 503 with `{"error":"db_unavailable"}` |
| SSE stream | keeps open; no new events until PG recovers |
| `upnl_stream.py` PG LISTEN thread | reconnects with exponential backoff (max 30 s) |
| Strategy bridge `_poll_pending_nui_commands` | skips the tick when `_pg_available=False`; resumes draining `nui_commands` on next 30 s tick after `_reconnect_pg()` succeeds |
| Strategy container | NautilusTrader has its own reconnect logic |

### 8.2 Manager restarts

- Browser EventSource reconnects automatically (SSE protocol).
- JWT tokens remain valid (secret is on disk, not in RAM).
- SQLite WAL is ACID; no data loss on clean or unclean shutdown.
- In-flight commands that had not received a `command_result` are lost.
  The operator should verify the action manually.

### 8.3 Strategy container goes down

- Heartbeat stops → manager detects stale heartbeat after
  `heartbeat_timeout_secs` (default 60 s).
- Grace period of 300 s applies on startup (prevents false alerts during
  boot).
- `never_received` flag in heartbeat NOTIFY distinguishes "never came up"
  from "was running, now silent".
- Positions remain visible in the dashboard (last-known state from PG).
- Commands issued while the strategy is offline are queued in the PG
  `manager_command` channel; the bridge actor will consume them on
  reconnect if still listening.

### 8.3.1 Redis goes down (3.1.14+)

- **Trading impact**: NONE. NT-core's `RedisMessageBusDatabase` is the
  publisher; it buffers events in an unbounded mpsc channel during
  disconnect and drains on reconnect. The strategy's in-process
  bridge actor is on the in-memory MessageBus and is unaffected — it
  keeps writing `live_trades` (WS-2 schema) regardless of Redis state.
- **Translator impact**: stops consuming new events; existing canonical
  PG state is durable and unaffected. Telegram alert fires via
  `nt-v3-health-monitor` if Redis container is unhealthy.
- **Recovery**: `docker compose start redis`. Strategies auto-reconnect
  within seconds; translator picks up where it left off via the
  `cdc-translator` consumer group.
- **Long outage risk**: NT-core's mpsc channel is unbounded. Sustained
  outages > 1 hour at high event volume could grow strategy container
  memory; sub-minute outages are imperceptible. See
  [`CDC_TRANSLATOR_RUNBOOK.md`](CDC_TRANSLATOR_RUNBOOK.md) §4.

### 8.3.2 CDC translator goes down (3.1.14+)

- **Trading impact**: NONE. Bridge actor keeps writing `live_trades`
  via the in-process MessageBus subscriber.
- **Canonical schema impact**: stops growing until restart.
  Already-written rows are durable. Health-monitor's container
  watchdog fires Telegram alert if heartbeat file goes stale > 120 s.
- **Recovery**: `docker compose restart cdc-translator`. Consumer-group
  state survives — restart resumes from last-ack offset (idempotent
  inserts via `ON CONFLICT DO NOTHING`/`UPDATE`).
- **Forensic recovery**: if canonical schema is corrupted, full
  XGROUP DESTROY + restart replays from offset 0; idempotent inserts
  rebuild canonical state. See [`CDC_TRANSLATOR_RUNBOOK.md`](CDC_TRANSLATOR_RUNBOOK.md) §6.

### 8.3.3 Accounting coordinator is unavailable

- **Trading impact:** none. The coordinator observes signed account state and
  has no strategy sizing, reservation, order, or exit authority.
- **Display impact:** its health becomes stale/unknown and authoritative account
  values are withheld; legacy rows remain diagnostic only.
- **Leader loss:** the advisory lock is session-scoped. A healthy follower can
  become leader and resumes the approved reconstruction epoch with overlap
  ingestion; a successful empty window still advances covered-through.
- **Recovery boundary:** the coordinator may idempotently bootstrap the one
  fixed-cutoff reconstruction epoch through its constrained database function.
  Operators must not create or activate a replacement epoch, record tie-out
  evidence, reset accounting, or promote `observe` to `display` as incident
  recovery. Diagnose credentials, role grants, account mode, and source
  freshness using the
  [runbook](runbooks/accounting-coordinator.md).

### 8.4 SSE client disconnect

- Manager SSE handler catches `asyncio.CancelledError` and removes the
  client queue from the broadcast set.
- No memory leak: the queue is garbage-collected after removal.
- Reconnect: the browser EventSource retries with the standard `retry:`
  interval (3 s default).

### 8.5 Disk full

- Manager fails to write SQLite WAL pages → Uvicorn returns 500 on any
  write-path request.
- Postgres write failures cause NT strategy to halt (NautilusTrader
  default behaviour on cache backend errors).
- Monitor: `scripts/preflight.sh` checks free disk; set up a cron or
  alerting rule on `df -h`.

### 8.6 PG named volume / data directory lost

Three recovery paths, ranked by data loss tolerance:

| Path | Loss | Time | When |
|------|------|------|------|
| A | 0 | ~30 s | Container died, `./data/postgres/` intact — `docker compose up -d postgres` and PG replays its own WAL on boot. |
| B | ≤ 1 h | ~2-5 min | Data dir corrupted — restore newest hourly `pg_dump` from `./backups/hourly/`. |
| C | ≤ 5 min | ~5 min | Point-in-time recovery — restore older dump + replay WAL archive up to target timestamp. |

See [§9 Durability Layer](#9-durability-layer-tier-a) and
[OPERATIONS.md](OPERATIONS.md) for the full procedures.

---

## 9. Durability Layer (Tier A)

Installed by default since 3.1.0. Three pillars; all paths relative to compose
project root so the layout is identical on every deployment host.

```
┌──────────────────────────────────────────────────────────────────────┐
│  Strategy / Manager writes                                           │
│         │                                                            │
│         ▼                                                            │
│  PostgreSQL 16  ─── archive_command ──►  ./data/postgres-wal/        │
│         │                                  (archived WAL segments,   │
│         │                                   archive_timeout=300)     │
│         ▼                                                            │
│  ./data/postgres/                                                    │
│  (host bind-mount, survives docker volume rm)                        │
│         ▲                                                            │
│         │ pg_dump --format=custom --compress=6                       │
│         │                                                            │
│  Host cron (every hour / day / week)                                 │
│   scripts/pg-backup.sh hourly|daily|weekly                           │
│         │                                                            │
│         ▼                                                            │
│  ./backups/hourly/  ./backups/daily/  ./backups/weekly/              │
│  (24-keep / 7-keep / 4-keep, daily run prunes WAL older than         │
│   the oldest daily dump)                                             │
└──────────────────────────────────────────────────────────────────────┘
```

**Pillar A1 — host bind-mount.** Postgres data directory mounted from the host:

```yaml
postgres:
  volumes:
    - ./data/postgres:/var/lib/postgresql/data
    - ./data/postgres-wal:/var/lib/postgresql/wal-archive
```

**Pillar A4 — WAL archiving.** Set in compose `command:` block:

```
postgres -c wal_level=replica -c archive_mode=on \
         -c archive_command='test ! -f /var/lib/postgresql/wal-archive/%f && cp %p /var/lib/postgresql/wal-archive/%f' \
         -c archive_timeout=300
```

`archive_timeout=300` forces a segment switch every 5 minutes so RPO is at
worst 5 minutes even at low write volume.

**Pillar A3 — rolling pg_dump.** Three host-side cron entries
(`scripts/install-backup-cron.sh` registers them, idempotent):

| Schedule (UTC) | Tier | Retention |
|----------------|------|-----------|
| `0 * * * *` | hourly | newest 24 |
| `30 0 * * *` | daily | newest 7 |
| `0 2 * * 0` | weekly | newest 4 |

`scripts/pg-backup.sh` authenticates against the manager via the dashboard
password file → CSRF cookie → POST `/api/v1/admin/pg/backup`, then moves the
written dump into the appropriate tier dir. Daily run also prunes WAL
segments older than the oldest daily dump (the archive only needs to cover
from the oldest kept dump to now).

**Why through the manager and not direct `pg_dump`?** The cron path shares
the same auth code path the operator uses interactively. No DB credentials in
crontab; one place to rotate the password.

**Tier B / Tier C are deferred design** (off-site backup, ZFS/Btrfs
snapshots, warm-standby replica, pgBackRest). When implemented they layer
on top of Tier A without replacing it.

> **Tier A successor in progress (2026-04-30):** the `pg_dump` + WAL-archive
> approach is being replaced by a tiered design (pgBackRest live mirror +
> Parquet cold archive on host). Stage 1 (WAL kill) shipped at `a2eceba` on
> branch `Test`. See [STORAGE_TIERING.md](STORAGE_TIERING.md) for the new
> design and [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md) for staged
> migration.

---

## 10. Reconciliation Architecture (NT-core-native)

Detailed in a dedicated document — this section is a pointer.

NT-V3's strategy reconciler honours the NT-core-native architecture mandate:
position state lives in **NT Cache**, not in PG. PG schemas are downstream
projections, not the source of truth.

```text
   NT Cache  ◄═════ TRUTH ═════►  NT ExecutionEngine  ◄────  Binance
       │                                                     (via venue
       │ events (msgbus)                                      adapter)
       ▼
   ┌────────────────────────────────────────────────────────────┐
   │  Two-writer projection (3.1.14+)                           │
   │                                                            │
   │  In-memory MsgBus  ─────►  NUIBridgeActor  ─►  WS-2 schema │
   │   (in-process, every            (per strategy)  live_trades │
   │   strategy)                                     order_events│
   │                                                 reconcil_log│
   │                                                 equity_snap │
   │  Redis MsgBus      ─────►  cdc-translator  ─►  WS-3 canon. │
   │   (out-of-process,             (single             "order" │
   │   one stream per                instance)        "position"│
   │   trader)                                          "trade" │
   │                                                  "account" │
   │                                                  …         │
   └────────────────────────────────────────────────────────────┘
                              ▲
                              │ read-only
                     NT-V3 Manager UI (reads WS-2)
                     Future: analytics / NT Cloud (read WS-3)
```

The custom DB-driven reconciler in `position_reconciler.py` was replaced
by NT's own `ExecutionEngine.reconcile_state()` plus a small Cache→PG
projection step in the bridge. This eliminated the re-latch bug
(2026-04-30 incident: ZRO cycled `adopt → close → re-adopt` 7 times) and
the stablecoin-as-position bug (USDC, USDTUSD adopted as `live_trades`
positions because the spot adapter emits PositionStatusReport per non-zero
asset balance).

### Broker Open-Order Reconciliation

Position reconciliation is not the same as broker open-order reconciliation.
NT core can initialize open orders into each strategy cache, but a shared
Binance account still needs one account-wide process to classify conditional
orders safely after restarts.

`nt-v3-manager` runs a broker open-order reconciler from
`nui.manager.background`. It fetches Binance broker-truth regular open orders
via `/fapi/v1/openOrders` and USD-M futures conditional/algo orders via
`/fapi/v1/openAlgoOrders`, compares them with broker positions, `live_trades`,
and `order_events`, then writes evidence to `reconciliation_log` using
`OPEN_ORDER_*` action types. The NUI/API report is
`GET /api/v1/reports/open-order-reconciliation`.

The live compose deployment enables deterministic cleanup:

- `ORDER_RECONCILE_CANCEL_ENABLED=true` cancels only
  `OWNED_ORPHAN_CONDITIONAL` rows: orders with no matching active position and
  older duplicate protective stops for the same owner/symbol/direction/type.
- `ORDER_RECONCILE_CANCEL_ENABLED=false` is the dry-run/report-only mode for
  future rollouts or incident review.
- Unknown-owner, conflicting-owner, and ordinary working orders remain
  manual-review rows.

The reconciler is manager/account-wide by design. Strategy containers must not
independently cancel all visible broker conditional orders because the futures
account is shared and a visible order may protect a sibling strategy position.

**End-state**: two writers permanent. Bridge owns the WS-2 schema (production data plane); CDC translator owns the WS-3 canonical schema (observability). The "Phase 7 bridge retirement" was formally cancelled. Full decision log + production-readiness gate moved to [CHANGELOG.md](../CHANGELOG.md) — see entries `[3.1.13]` (WS-3 Option E shipped), `[3.1.14]` (Phase 5 fleet rollout), `[3.1.15]` (24h soak passed), `[3.1.16]` (gate closure).

| Topic | See |
| --- | --- |
| Bridge architecture | [_archive/RECONCILIATION_ARCHITECTURE.md](_archive/RECONCILIATION_ARCHITECTURE.md) (deep-dive, archived) |
| CDC translator operator runbook | [CDC_TRANSLATOR_RUNBOOK.md](CDC_TRANSLATOR_RUNBOOK.md) |
| Release history + WS-3 design decisions | [../CHANGELOG.md](../CHANGELOG.md) |
| Archived plan/handover docs | [_archive/](_archive/) (frozen historical records — do not act on) |

---

## Cross-references

| Topic | Document |
|-------|----------|
| First-time setup | [QUICKSTART.md](../QUICKSTART.md) |
| Production deploy + TLS | [DEPLOYMENT.md](../DEPLOYMENT.md) |
| Day-2 ops + runbooks | [OPERATIONS.md](OPERATIONS.md) |
| REST + SSE reference | [API.md](../API.md) |
| Python SDK usage | [SDK_INTEGRATION.md](../SDK_INTEGRATION.md) |
| Debugging | [TROUBLESHOOTING.md](../TROUBLESHOOTING.md) |
| Nautilus core internals | [NAUTILUS_CORE.md](NAUTILUS_CORE.md) |
| Active workstreams | [BUILD_PROCESS.md](BUILD_PROCESS.md) |
| Storage tier (active) | [STORAGE_TIERING.md](STORAGE_TIERING.md) |
| Reconciliation architecture | [_archive/RECONCILIATION_ARCHITECTURE.md](_archive/RECONCILIATION_ARCHITECTURE.md) (deep-dive, archived) |
| CDC translator operator runbook | [CDC_TRANSLATOR_RUNBOOK.md](CDC_TRANSLATOR_RUNBOOK.md) |
| DR drill runbook | [DR_DRILL_RUNBOOK.md](DR_DRILL_RUNBOOK.md) |
| Redis-loss rehearsal runbook | [REDIS_LOSS_REHEARSAL.md](REDIS_LOSS_REHEARSAL.md) |
| NT-core out-of-tree patches | [../nautilus_core/PATCHES.md](../nautilus_core/PATCHES.md) |
| Release history + WS-3 design decisions | [../CHANGELOG.md](../CHANGELOG.md) |
| Archived plan + handover docs (frozen) | [_archive/](_archive/) |
