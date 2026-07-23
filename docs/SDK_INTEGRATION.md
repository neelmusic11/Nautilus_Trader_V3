# NT-V3 SDK Integration Guide

> **Audience:** strategy developers integrating with NT-V3 — either using the
> Python SDK (`nui/sdk/client.py`) from external processes, or embedding
> `nui_bridge_actor.py` inside a NautilusTrader strategy.

> **Recent updates (3.1.2, 2026-04-27):** SDK now compounds across restarts —
> `register()` queries already-realized PnL from `live_trades` and adds it to
> every subsequent `report_equity` call. `report_status_full` now honours the
> strategy's `_paused` flag instead of hard-coding `online`, so the
> dashboard PAUSE → RESUME toggle works. Strategies should publish capability
> flags (`cap_force_exit_all`, `cap_pause_entries`, `cap_reset_halt`,
> `cap_modify_stop`) so the dashboard hides UI buttons that aren't backed by
> a handler. `forceexit` body uses `tradeid` / `ordertype` (Freqtrade
> convention) — `trade_id` / `order_type` will return 400. Operator retry
> entries and PG-routed exits/reductions now share the same NT `position_id`
> / PG `live_trades.nt_position_id` ownership key. Full delta in
> [CHANGELOG.md §3.1.2](../CHANGELOG.md).

---

## Table of Contents

1. [Two Integration Paths](#1-two-integration-paths)
2. [Path A: Python SDK (external processes)](#2-path-a-python-sdk-external-processes)
3. [Path B: Bridge Actor (NautilusTrader native)](#3-path-b-bridge-actor-nautilustrader-native)
4. [Command Reference](#4-command-reference)
5. [SSE Event Reference](#5-sse-event-reference)
6. [Configuration Reference](#6-configuration-reference)
7. [Error Handling](#7-error-handling)
8. [Complete Working Example](#8-complete-working-example)

---

## 1. Two Integration Paths

```
Path A: External process (SDK)
─────────────────────────────
  Your Python script
       │  HTTP REST + JWT
       ▼
  NT-V3 Manager :8095
       │  psycopg2 / pg_notify
       ▼
  PostgreSQL  ←──  NautilusTrader

  Use when: dashboards, automation scripts, CI health checks,
            any process outside the NT container.

Path B: Bridge Actor (native NT)
────────────────────────────────
  NautilusTrader process
       │  NT actor message bus
       ▼
  nui_bridge_actor.py
       │  pg_notify()
       ▼
  PostgreSQL → Manager → Dashboard SSE

  Use when: you ARE the NautilusTrader strategy and want
            live P&L / heartbeat / risk events on the dashboard.
```

Most setups use **both**: the bridge actor runs inside NT for real-time events,
and the SDK is used from external automation scripts.

---

## 2. Path A: Python SDK (external processes)

### Installation

The SDK has no package of its own — copy `nui/sdk/client.py` into your
project, or `pip install` the NT-V3 requirements if running in the same
environment:

```bash
pip install fastapi requests python-jose
```

### Authentication

```python
from nui.sdk.client import NTClient

client = NTClient(
    base_url="http://localhost:8095",
    password="my_dashboard_password",
)
# client.login() is called automatically on first request.
# Tokens are cached and refreshed transparently.
```

For production, load the password from a secret file:

```python
with open("secrets/nautilus_ui_password.secret") as f:
    password = f.read().strip()

client = NTClient(base_url="https://dashboard.example.com", password=password)
```

### Reading strategy state

```python
# List all registered strategies
strategies = client.list_strategies()
for s in strategies:
    print(s["sid"], s["state"], s["open_trade_count"])

# Full strategy detail (positions, config, metadata)
detail = client.get_strategy("my_strategy_id")
print(detail["positions"])

# Open trades for a strategy
trades = client.get_trades("my_strategy_id")
for t in trades:
    print(t["trade_id"], t["pair"], t["profit"])

# Portfolio summary
portfolio = client.get_portfolio()
print(portfolio["total_profit_usdt"], portfolio["win_rate"])
```

### Reading health and admin state

```python
# System health
health = client.get_health()
print(health["postgres"], health["strategies_heartbeat_ok"])

# All strategies' heartbeat state
heartbeats = client.get_heartbeats()

# SSE client count (how many browsers connected)
sse_clients = client.get_sse_clients()

# System stats (CPU, memory, disk)
stats = client.get_system_stats()
print(stats["cpu_pct"], stats["mem_pct"])
```

### Performance and analytics

```python
# Daily PnL series
daily = client.get_daily_pnl("my_strategy_id")
# Returns list of {"date": "2026-04-24", "profit_usdt": 312.4, ...}

# Strategy performance metrics
perf = client.get_performance("my_strategy_id")
print(perf["sharpe_ratio"], perf["max_drawdown_pct"])

# Comparison across strategies
comparison = client.get_comparison()
```

### Compounding capital + restart semantics (3.1.0+)

Live strategies often run for weeks and accumulate realized PnL across many
process restarts. The SDK now preserves that history transparently.

**Contract:**

1. At `register()`, the SDK queries
   `SELECT COALESCE(SUM(pnl_usdt), 0) FROM live_trades
    WHERE strategy_id=? AND status IN ('closed','reconciled_closed')`
   and stores the result as `_pre_session_realized_pnl`.

2. Every subsequent `report_equity(equity)` call sends:

   ```
   reported_equity = float(equity) + _pre_session_realized_pnl
   ```

3. Intra-session closes flow through the NT cache as before — no
   double-count, because the carryover is queried *once* at register and
   only contains rows from prior sessions.

This makes the dashboard's "current equity" a true compounding measure:
`initial_equity + closed_pnl_across_all_sessions + uPnL`.

**No code change required in your strategy** — the bridge actor / SDK does
this automatically. If your strategy was pre-3.1.0 you may see equity jump
on first restart as the carryover is picked up; that's expected.

### Paused-state contract (3.1.0+)

The bridge actor exposes a `_paused` flag toggled by the dashboard's
PAUSE / RESUME button. `report_status_full` now propagates this:

```python
self.heartbeat(status="paused" if self._paused else "online")
```

Pre-3.1.0 every 3-min status cycle hard-coded `online`, overwriting the
paused state set by a PAUSE click and breaking the toggle.

If you've custom-extended the bridge actor, mirror this pattern in your
own status emitters.

### Issuing commands

All commands are **async** from the caller's perspective. They return
`{"status": "queued"}` immediately; the result arrives via SSE (or can be
polled from the command log).

```python
# Start a strategy (if stopped)
client.start_strategy("my_strategy_id")

# Stop a strategy gracefully
client.stop_strategy("my_strategy_id")

# Force-exit a specific trade
# (body uses Freqtrade convention: `tradeid` / `ordertype`, no underscores)
client.force_exit("my_strategy_id", "trade_abc123")

# Force-exit all open trades on a strategy
# (sends tradeid:"all" — same /forceexit endpoint)
client.force_exit_all("my_strategy_id")

# Modify stop loss on an open trade
client.modify_stop(
    sid="my_strategy_id",
    trade_id="trade_abc123",
    new_sl=42500.0,    # new stop price in quote currency
)

# Reduce position size
client.reduce_position(
    sid="my_strategy_id",
    trade_id="trade_abc123",
    reduce_pct=0.5,    # close 50% of position
)

# Kill switch reset (re-arms a tripped circuit breaker)
client.reset_kill_switch("my_strategy_id")

# Reconcile orphan trades
client.reconcile("my_strategy_id")
```

### Admin operations

```python
# Restart a Docker container by name
client.restart_container("nt-strategy-s11-1")

# Trigger Postgres VACUUM
client.pg_vacuum()

# Trigger Postgres backup
client.pg_backup()

# Run pending DB migrations
client.pg_migrate()

# Clear all heartbeat records (useful after maintenance)
client.clear_heartbeats()

# Restart manager itself
client.restart_manager()
```

### Trade reconciliation

```python
# List orphan trades (no matching NT position)
orphans = client.list_orphans()

# Mark as closed (soft close — reversible)
client.mark_orphan_closed("trade_abc123")

# Permanently purge from database (requires confirm=True)
client.purge_orphan("trade_abc123", confirm=True)

# Adopt an orphan into a strategy
client.adopt_trade(sid="my_strategy_id", trade_id="trade_abc123")
```

### Subscribing to SSE events

The SDK provides a simple generator for the SSE stream:

```python
for event_type, payload in client.stream_events():
    if event_type == "upnl_tick":
        sid = payload["sid"]
        upnl = payload["upnl_usdt"]
        print(f"[{sid}] unrealised PnL: {upnl:+.2f} USDT")

    elif event_type == "heartbeat":
        print(f"Heartbeat from {payload['sid']} at {payload['ts']}")

    elif event_type == "command_result":
        print(f"Command result: {payload['status']} — {payload.get('msg')}")

    elif event_type == "risk_state_change":
        print(f"Risk circuit: {payload['sid']} → {payload['circuit']}")
```

The generator blocks indefinitely and yields `(event_type, dict)` tuples. It
reconnects automatically on disconnect.

---

## 3. Path B: Bridge Actor (NautilusTrader native)

### What the bridge actor does

`nui_bridge_actor.py` is a NautilusTrader `Actor` that:

1. Subscribes to NT message bus events (positions, orders, risk, regime).
2. Translates them to PostgreSQL NOTIFY payloads.
3. Listens for `manager_command` NOTIFY events and routes them back into NT.
4. Sends periodic heartbeat NOTIFYs.

The dashboard does **not** communicate with the strategy directly — everything
goes through Postgres NOTIFY channels.

### Adding the bridge actor to a strategy

```python
# In your strategy config (e.g., config.py):
from nautilus_trader.config import ActorConfig

from shared.nui_bridge_actor import NuiBridgeActor, NuiBridgeActorConfig

bridge_config = NuiBridgeActorConfig(
    # Postgres connection (must match NT core PostgreSQL config)
    pg_dsn="postgresql://nautilus:password@localhost:5432/nautilus",

    # Strategy identity (shown in dashboard sidebar)
    strategy_id="my_strategy",
    strategy_name="My Strategy v1",

    # Heartbeat settings
    heartbeat_interval_secs=30,
    heartbeat_timeout_secs=60,
    heartbeat_startup_grace_secs=300,  # suppress alerts for 5 min after start

    # Optional: Telegram alerts
    telegram_token="",
    telegram_chat_id="",
)
```

In your NautilusTrader `TradingNode` config:

```python
node_config = TradingNodeConfig(
    trader_id="TRADER-001",
    ...
    actors=[bridge_config],
)
```

### What events the bridge actor fires

| NT event | NOTIFY channel | Dashboard update |
|----------|---------------|-----------------|
| `PositionChanged` | `upnl_update` | Live P&L on positions table |
| `OrderFilled` | `order_fill` | Trade fill history |
| `OrderRejected` | `order_event` | Alert banner |
| `RiskStateChanged` | `risk_state_change` | Circuit chip |
| `StrategyStateChanged` | `strategy_state` | Status badge |
| Periodic | `heartbeat` | Heartbeat indicator |
| `RegimeUpdate` | `regime_update` | Regime timeline |
| On command | `command_result` | Toast notification |

### Receiving commands from the dashboard

The bridge actor listens on the `manager_command` channel and dispatches by
`action` field:

| Dashboard action | `action` value | NT call |
|-----------------|----------------|---------|
| Force exit trade | `force_exit` | `cancel_order` + `submit_market_sell` |
| Force exit all | `force_exit_all` | loop over open positions |
| Start strategy | `start` | `trader.start()` |
| Stop strategy | `stop` | `trader.stop()` |
| Modify stop | `modify_stop` | `submit_order(StopLimit)` |
| Reset kill switch | `kill_switch_reset` | risk engine reset |
| Reconcile | `reconcile` | position reconciliation |

You can extend command handling in `_on_manager_command()` for custom actions.

### Capability flags (3.1.0+)

Strategies advertise which dashboard actions they actually implement so the
UI can hide buttons that would 409. `cap_pause_entries=true` is now advertised
by `NautilusUIClient.set_actor_ref()` for every SDK-managed strategy because
pause/resume are standard commands. Set optional capability flags in metadata
at strategy startup:

```python
self.set_metadata("cap_force_exit_all", "true")
self.set_metadata("cap_reset_halt", "true")
self.set_metadata("cap_modify_stop", "false")  # if you don't ship a handler
```

These surface on `GET /api/v1/strategies` as the `caps` object. The
dashboard hides buttons whose corresponding cap is `false`. As of 3.1.0 the
modify-stop UI is removed entirely (no V3 strategy implements it; deferred
to future feature item 52). The cap-gate logic is preserved in the
frontend so re-enabling once handlers exist is a one-line change.

### Central position-management API (3.1.x+) — **call these, don't reinvent**

The SDK exposes three public helpers for closing/reducing positions.
**Strategies that need to flatten or partial-close should call these
directly — never roll your own "submit market order in opposite direction"
logic.** Direction is resolved from PG `live_trades.pos_dir`, which is
the truth source. NT cache is intentionally not consulted because it
mis-models spot positions as SHORT when the entry order side was SELL,
which inverts the close direction (confirmed Apr 27 2026 ns4dca incident
where a force_exit on API3 spot LONG submitted a BUY instead of a SELL).
PG-routed closes/reductions also submit with the row's
`live_trades.nt_position_id` as the NT `position_id`; otherwise NT can
record a spot SELL reduction as a new cache-side SHORT position.

> **`live_trades.pos_dir` ownership matrix**:
>
> | Phase | Writers (current code) | Authority on conflict |
> |---|---|---|
> | **WS-2 interim** (3.1.10, today) | (a) `nui/sdk/pg_trade_writer.py` writes `pos_dir` on every order insert (~`open_trade`/`upsert_trade` paths, lines 188–212 + 463 + 510) — this is the *fill-time* writer. (b) bridge `_project_cache_to_pg` rewrites `pos_dir` on every reconciliation cycle from NT-Cache + venue truth ([_archive/RECONCILIATION_ARCHITECTURE.md](_archive/RECONCILIATION_ARCHITECTURE.md) (archived)) — this is the *steady-state* writer. | The bridge wins. SDK-side `pos_dir` is best-effort at insert; the next reconciliation cycle (≤ 60 s) reconciles the value against NT-Cache, so any SDK-side miscoding is self-healing. |
> | **WS-3 end-state** (post-Phase 6) | `live_trades` becomes a VIEW over `nautilus_positions LEFT JOIN live_trades_metadata`; `pos_dir` is a derived expression off `nautilus_positions.side` written by NT-core's `CachePostgresDatabase`. | Single writer (NT-core). pg_trade_writer no longer writes `pos_dir` — the column ceases to exist as a base-table column. The pg_trade_writer pos_dir code paths get retired in WS-3 Phase 5 (writer cutoff, see [WS3_PHASE1_RUNBOOK.md](WS3_PHASE1_RUNBOOK.md) Phase plan). |
>
> Read contract for SDK callers is unchanged across WS-2 → WS-3:
> `pos_dir = 1` for long, `pos_dir = -1` for short. Don't *depend* on
> SDK-side writes ever winning over the bridge — that's the bug class
> the WS-2 reconciliation refactor (3.1.8) closed. See
> [BUILD_PROCESS.md](sys_docs/BUILD_PROCESS.md) for full migration sequencing.
The helper does not require that `nt_position_id` itself start with an
`InstrumentId` prefix: when strategies use custom ownership keys
(`ATV11-BNB-1-LONG`, etc.), the SDK resolves the instrument from the row's
logical `symbol` against the actor cache before falling back to any string
prefix parsing.

```python
# All three methods require ``register(actor=self)`` (or ``set_actor_ref(self)``).

# Full close, market order
ok = client.close_position(400)  # preferred: live_trades.id

# Partial close (50%), reduce_only on futures
ok = client.close_position(trade_id, fraction=0.5)

# Limit-priced full close (post-only at your price)
ok = client.close_position(trade_id, order_type="limit", limit_price=42_500.0)

# Convenience wrapper for partial close
ok = client.reduce_position(trade_id, fraction=0.25)

# Flatten everything for this strategy (returns count submitted)
n = client.close_all_positions(order_type="market")

# Flatten one symbol across legs
n = client.close_all_positions(symbol="BTCUSDT")
```

These are also available to operators via custom command callbacks:
register a callback for `force_exit`, `reduce_position` etc. and call
the helper from inside it — the SDK default handlers are themselves
just thin shims that translate the dashboard payload into one of these
calls.

The mock strategy at [`examples/minimal_strategy.py`](../examples/minimal_strategy.py)
demonstrates the pattern: a custom `_on_operator_force_exit` callback
that logs + audits the request and then delegates to `close_position`
or `close_all_positions` for the actual execution.

### Default V3 command handlers (3.1.x+)

Open-positions row actions (`Reduce`, `Exit`) and the failed-entries
`Retry` action ship default implementations in the SDK. **New strategies
get them automatically by passing `actor=self` to `register()`** — no
other wiring needed:

```python
self._nui_client.register(actor=self)   # one call: registration + defaults

# Optional: register a custom handler that overrides a default
self._nui_client.set_command_callback("force_exit", self._handle_force_exit_command)
```

Internally, `register(actor=...)` calls `set_actor_ref(actor)` which
registers defaults via `setdefault` — so any callback registered
before `register()` is preserved, and `set_command_callback()` after
`register()` overwrites the default in the normal way.
`register(actor=...)` also advertises `cap_force_exit_all`,
`cap_reduce_position`, and `cap_resubmit_order` so the dashboard enables
the corresponding row actions.

> **Build checkpoint:** `cap_reduce_position` is advertised only when the
> runtime was built from a trusted NT core runtime
> (`NTV3_NT_CORE_BUILD_MODE=local` or `release-wheel`). Vendor NT runtime
> fallback disables managed reduce/reconciliation by design.

Legacy strategies that omit `actor=` keep working with the old
no-default behaviour and can opt in later by adding `set_actor_ref(self)`
manually after `register()`.

| Default | NT primitives used | Payload (from manager.py route) |
|---------|--------------------|----------------------------------|
| `force_exit` | resolves open `live_trades` by `live_trades.id` (preferred) or `nt_position_id`; submits the PG `pos_dir` inverse via `actor.submit_order(..., position_id=...)`; NT-cache fallback only if PG has no row | `{tradeid: "all"\|<row_id or nt_position_id>, trade_row_id?: <int>, symbol?: <str>}` |
| `reduce_position` | resolves open `live_trades` by `live_trades.id` (preferred) or `nt_position_id`; submits the PG `pos_dir` inverse with `position_id=...`; keeps `reduce_only=True` on futures and drops it on spot; NT-cache fallback only if PG has no row | `{trade_id: <row_id or nt_position_id>, trade_row_id?: <int>, reduce_pct: 1..100}` or `{reduce_qty: <float>}` |
| `resubmit_order` | resolves instrument from `cache.instruments()`; mints an operator retry `PositionId`; writes `live_trades` with `entry_tag='operator_retry'`; market or limit via `actor.order_factory` → `actor.submit_order(..., position_id=...)` | `{symbol, side: buy\|sell, qty, order_type?, limit_price?}` |

The defaults are deliberately minimal. Strategies that need limit-priced
exits, PG nt_position_id correlation hints, leg-aware fills, or
`order_event_id` resolution should register their own callbacks — those
will overwrite the defaults. The four currently deployed strategies
(S1 V1.2, S1 V1C, S6 V11_HO, S11 ns4dca) keep their custom
`_handle_force_exit_command` for richer behaviour and inherit the
defaults for `reduce_position` + `resubmit_order`.

`resubmit_order` is now reconciliation-managed by default. The SDK mints a
strategy-owned `PositionId` with an `OPERATOR_RETRY` marker and the required
`LONG`/`SHORT` suffix, writes an open `live_trades` row tagged `entry_tag='operator_retry'` /
`reason='operator_retry'`. This fixes the Apr 27 2026 ns4dca incident where
operator BUYs of LDOUSDT/SNXUSDT at 11:26-11:27 were not represented in PG
and were closed by the reconciliation/orphan path at 11:31. Futures rows are
later enriched by NT position events; spot rows remain safely managed through
PG `symbol + pos_dir` ownership even when NT has no durable spot position
object.

If the `live_trades` write fails, the default handler fails closed and does
not submit the order. A retry without a managed row is explicitly unsafe
because it recreates the orphan-close failure mode.

`force_exit` and `reduce_position` preserve that same ownership key in the
opposite direction: once the PG row is found, the SDK submits the close order
with `position_id=live_trades.nt_position_id`. This prevents spot reductions
from being correctly filled at the venue but misrepresented in NT cache as a
new SHORT position.

The command key and the execution ownership key are intentionally different:

- Operator-facing per-position commands should use `live_trades.id`.
- Strategy execution must submit with `position_id=live_trades.nt_position_id`.

That split keeps custom strategy ownership keys such as `ATV11-BNB-1-LONG`
out of UI routing and symbol resolution, while preserving the exact NT
position owner for close/reduce execution.

Spot is the one place where `position_id` and `reduce_only` must be
handled differently. The correct contract is:

- Spot: keep `position_id`, drop `reduce_only`.
- Futures: keep `position_id`, keep `reduce_only=True`.

Using `reduce_only=True` on spot causes NT's RiskEngine to validate the
order against cache-side spot direction modelling and can deny a correct
SELL reduce. Dropping `position_id` is worse: the venue balance reduces,
but NT may open a phantom SHORT which the core `MARKET_EXIT_CHECK` timer
later buys back.

The shared runtime bridge now enforces the same contract after the fact:

- `CACHE_MISSING`: PG + Binance agree a managed futures position exists,
  but NT cache is flat. Reconciliation auto-adopts that position back into
  cache using `live_trades.nt_position_id`.
- `NT_ONLY_PHANTOM`: NT cache contains a position absent from both PG and
  Binance. Reconciliation purges that cache-only position.
- Spot `PositionChanged(... side=SHORT ...)` events do not mutate PG.
  Phantom spot shorts are treated as cache corruption, not as legitimate
  ownership updates.

That shared guard is no longer the only safety net on Binance SPOT. NT
core now supplies venue truth for spot reconciliation by generating
wallet-backed `PositionStatusReport`s in the Binance spot execution
client. Once those reports exist, the live execution engine's existing
cross-zero reconciliation path can repair a cached phantom SHORT back to
the venue-reported LONG. In other words, the durable fix is now native
to NT's own reconciliation loop, not just PG-side suppression.

The database contract is hardened the same way: PG mark/uPnL refresh is
not allowed to mutate `live_trades.qty`. Quantity is venue/reconciliation
owned. This prevents strategy heartbeat code from reintroducing stale
cache sizing after NT core and reconciliation have already corrected the
position.

The same rule applies to bridge-side mark-price persistence. Bridge
refresh paths may update price/uPnL timestamps, but they must not
backfill `qty` from NT cache snapshots.

Apr 29 2026 extends that contract to `PositionChanged` itself:

- `PositionChanged` is treated as local cache state.
- `live_trades.qty`, `direction`, `side`, `pos_dir`, and `entry_price`
  are projected from NT-native `PositionStatusReport` /
  `ExecutionMassStatus` messages on `reports.execution.*`.
- The bridge now requests native execution reconciliation first and waits
  for a fresh native mass-status snapshot before applying PG-side
  reconciliation actions.

Apr 29 2026 also hardens the native snapshot / repair contract:

- A native `ExecutionMassStatus` with zero position reports is treated as a
  valid flat snapshot, not as "no snapshot."
- The bridge clears its cached native position map on each mass-status
  event, so stale positions cannot survive a flat venue response.
- `VENUE_POSITIONS_SNAPSHOT.available=True` therefore means "native venue
  snapshot received," even when `positions_total=0`.

The live execution engine now applies the same native-first rule during
periodic position consistency checks:

1. Detect discrepancy between cache and venue truth.
2. Query a fresh instrument-specific native `PositionStatusReport`.
3. Reconcile that report immediately through NT netting reconciliation.
4. Only then fall back to missing-fill history search if the discrepancy
   still remains.

This is the universal repair order for:

- same-side qty mismatch
- `CACHE_MISSING` / venue open, cache flat
- `NT_ONLY_PHANTOM` / cache open, venue flat

The adapter contract underneath this is now explicit:

- Spot adapters without native venue positions must synthesize
  `PositionStatusReport`s from wallet truth.
- Instrument-specific position queries must return an explicit `FLAT`
  report when the venue has no open position for that instrument.

Custom strategy exit helpers must preserve that same contract. The Apr 28
2026 S11 ns4dca fix corrected the last remaining local bypass: its
strategy-native `_close_position()` now binds the managed `PositionId` on
spot instead of suppressing it for non-`-PERP` instruments.

Strategies may still register a custom `resubmit_order` callback when they
need richer order reconstruction from `order_event_id`, leg-aware sizing, or
strategy-specific state updates. Custom callbacks should preserve the same
ownership contract: submit with a deterministic `PositionId` and create or
update the `live_trades` row before submitting the operator order.

If your strategy has no `order_factory` / `cache` / `submit_order` APIs
(non-Strategy actors), do not call `set_actor_ref()` — the defaults will
fail at first command with a clear error.

### NT actor name → manager sid mapping (3.1.0+)

The bridge actor's `_capture_nt_strategy_id` upserts the actor name into
`metadata.nt_strategy_id` once per session. The manager uses this reverse
lookup to translate NT actor names back to manager `sid` when serving
`/risk/rejections` and `/reports/failed-entries`. Without this, RETRY /
MODIFY actions on those rows would 404.

If you fork the bridge actor and remove this code path, surface those
features will break — re-add the upsert.

### Shared modules

The `Nautilus_Strategies/strategies/shared/` directory (canonical after
the 2026-05-24 A2.T1 orphan-tree deletion) contains the shared mixins
and the bridge actor used by every strategy. Key modules:

| Module | Role |
|--------|------|
| `nui_bridge_actor.py` | Main integration point |
| `position_reconciler.py` | Orphan detection + adoption |
| `custom_statistics.py` | Extended performance metrics |
| `symbol_normalization.py` | Instrument ID → readable ticker |
| `risk_manager.py` | Portfolio-level risk circuit |

---

## 4. Command Reference

All commands go through `POST /api/v1/strategies/{sid}/<action>` (see
[API.md](API.md) for full request/response shapes).

| Command | Endpoint | Key body fields |
|---------|----------|-----------------|
| Start | `POST .../start` | — |
| Stop | `POST .../stop` | — |
| Force exit trade | `POST .../trades/{tid}/forceexit` | — |
| Force exit all | `POST .../forceexit` | — |
| Modify stop | `POST .../trades/{tid}/modify_stop` | `new_sl: float` |
| Reduce position | `POST .../trades/{tid}/reduce` | `reduce_pct: float` |
| Reconcile | `POST .../reconcile` | — |
| Adopt orphan | `POST .../recon/adopt` | `trade_id: str` |
| Accept recon | `POST .../recon/accept` | `trade_id: str` |
| Resubmit order | `POST .../orders/resubmit` | `symbol, side: buy\|sell, qty, order_type?, limit_price?` |
| Reconcile trade | `POST .../trades/{tid}/reconcile_closed` | — |
| Reload trade | `POST .../trades/{tid}/reload` | — |

---

## 5. SSE Event Reference

Connect to `GET /api/v1/events` with a valid JWT. The stream emits
`text/event-stream` events with `data:` JSON payloads.

| Event type | Frequency | Key fields |
|-----------|-----------|------------|
| `upnl_tick` | ~250 ms (coalesced) | `sid`, `upnl_usdt`, `positions[]` |
| `heartbeat` | 30 s per strategy | `sid`, `ts`, `state`, `never_received` |
| `risk_state_change` | On change | `sid`, `circuit`, `reason` |
| `strategy_state` | On change | `sid`, `state` |
| `order_fill` | On fill | `sid`, `trade_id`, `fill_price`, `fill_qty` |
| `command_result` | After command | `action`, `status`, `msg`, `trade_id` |
| `stats_calculated` | Post-session | `sid` |
| `venue_positions_snapshot` | On demand | `sid`, `positions[]` |
| `regime_update` | On change | `sid`, `regime`, `confidence` |
| `alert` | On alert | `sid`, `level`, `msg` |

**Reconnect:** The browser EventSource reconnects automatically if the stream
drops. The manager resends a snapshot of current state on new connection.

---

## 6. Configuration Reference

### Bridge actor config fields

| Field | Default | Description |
|-------|---------|-------------|
| `pg_dsn` | required | PostgreSQL DSN string |
| `strategy_id` | required | Unique ID shown in dashboard |
| `strategy_name` | `strategy_id` | Display name |
| `heartbeat_interval_secs` | 30 | How often to NOTIFY heartbeat |
| `heartbeat_timeout_secs` | 60 | Seconds before manager marks stale |
| `heartbeat_startup_grace_secs` | 300 | Suppress stale alert during boot |
| `telegram_token` | `""` | Bot token; empty = disabled |
| `telegram_chat_id` | `""` | Chat ID for Telegram alerts |
| `log_level` | `"INFO"` | Python logging level |
| `risk_daily_loss_limit_pct` | 0.08 | Portfolio stop: -8% daily → halt |

### Manager environment variables (docker-compose.yml)

| Variable | Default | Description |
|----------|---------|-------------|
| `NT_V3_MANAGER_PORT` | 8095 | Listening port |
| `NT_V3_DB_PATH` | `nui_manager.db` | SQLite file path |
| `NT_V3_PG_DSN` | from secret | Postgres connection string |
| `LOG_LEVEL` | `INFO` | Manager log verbosity |
| `JWT_ACCESS_EXPIRE_MIN` | 15 | Access token TTL (minutes) |
| `JWT_REFRESH_EXPIRE_DAYS` | 7 | Refresh token TTL (days) |

---

## 7. Error Handling

### SDK errors

```python
from nui.sdk.client import NTClient, NTClientError, NTAuthError

try:
    client.force_exit(sid, trade_id)
except NTAuthError:
    # Token expired and refresh also failed — re-login
    client.login()
    client.force_exit(sid, trade_id)
except NTClientError as e:
    print(f"Command failed: {e.status_code} — {e.detail}")
```

### Common error codes

| HTTP status | Meaning | Fix |
|-------------|---------|-----|
| 401 | Token missing or expired | Re-login |
| 403 | Password incorrect | Check `secrets/nautilus_ui_password.secret` |
| 404 | Strategy ID not found | Check `sid` spelling; strategy must be registered |
| 422 | Validation error | Check request body field names |
| 503 | Postgres unavailable | Wait and retry; check Postgres container |

### Command result states

```python
# Check result via SSE:
for event_type, payload in client.stream_events(timeout=30):
    if event_type == "command_result":
        if payload["status"] == "success":
            break
        elif payload["status"] == "rejected":
            print("Order rejected:", payload["msg"])
            break
        elif payload["status"] == "error":
            print("Error:", payload["msg"])
            break
```

---

## 8. Complete Working Example

The full example is in [examples/integration_example.py](../examples/integration_example.py).
Below is a condensed version showing the most common pattern:

```python
#!/usr/bin/env python3
"""Minimal SDK usage: connect, read, command, stream."""

from nui.sdk.client import NTClient

def main():
    client = NTClient(
        base_url="http://localhost:8095",
        password="my_dashboard_password",
    )

    # ── Read current state ───────────────────────────────────────────
    strategies = client.list_strategies()
    if not strategies:
        print("No strategies registered.")
        return

    sid = strategies[0]["sid"]
    print(f"First strategy: {sid}")

    trades = client.get_trades(sid)
    print(f"Open trades: {len(trades)}")

    # ── Issue a command ──────────────────────────────────────────────
    if trades:
        trade_id = trades[0]["trade_id"]
        result = client.modify_stop(sid, trade_id, new_sl=42000.0)
        print(f"Modify stop queued: {result}")

    # ── Stream events for 60 seconds ─────────────────────────────────
    import time
    deadline = time.time() + 60
    for event_type, payload in client.stream_events():
        print(f"[{event_type}] {payload}")
        if time.time() > deadline:
            break

if __name__ == "__main__":
    main()
```

For the bridge actor, see [examples/minimal_strategy.py](../examples/minimal_strategy.py).
