---
title: nui_bridge_actor module
category: code-module
source-file: ../../../../strategy_actor/shared/nui_bridge_actor.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [circuit_breaker, log_truth, position_reconciler, symbol_normalization, custom_statistics]
linked-db: [live_trades, order_events, account_snapshots, metadata, reconciliation_log, component_states, portfolio_stats]
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["_persist_mark_price_to_pg:current_price:float — financial value", "_load_total_funding_pnl:float return", "multiple float(money.as_double()) calls at PG write boundaries"]
open-todos: 0
nt-hooks: [on_start, on_stop, on_signal, on_quote_tick, on_trade_tick, on_mark_price, on_funding_rate, on_data, on_order_book_deltas, on_degrade, on_fault]
---

## Source
[[../../../../strategy_actor/shared/nui_bridge_actor.py]]

## Purpose
Event-driven bridge between the NT MessageBus and the platform layer (PG persistence + PG NOTIFY for real-time NUI dashboard delivery). Replaces 2-second polling with direct MessageBus event subscriptions. Implements AL-P0-ARCH-001.

**5,521 lines — the largest module in the custom layer.**

## Responsibilities
**Primary**: Subscribe to all NT events (order, position, account, mark price, funding, signals, reconciliation), persist to PG tables, and issue `PG NOTIFY` for real-time NUI consumption.
**Secondary**: Run position reconciliation cycle (Binance/NT/PG three-way); inject NT positions from PG when reconciliation detects gaps; manage portfolio analytics; bridge NUI Manager commands via PG LISTEN.

## Dependencies
**stdlib**: `json`, `logging`, `os`, `time`, `uuid`, `datetime.timedelta`, `decimal.{Decimal, InvalidOperation}`, `typing.{Any, Mapping, Optional}`
**nautilus-core**: `Actor`, `ActorConfig`, `component_state_to_str`, `GenerateExecutionMassStatus`, `ExecutionMassStatus`, `PositionStatusReport`, all 16 `Order*` events, `Position*` events, `UUID4`, `LiquiditySide`, `OmsType`, `OrderSide`, `OrderType`, `AccountId/ClientId/ClientOrderId/PositionId/StrategyId/TradeId/TraderId/VenueOrderId`, `Money/Price/Quantity`, `Position`, `BinanceFuturesMarkPriceUpdate` (soft import)
**third-party**: `psycopg2` (via `_connect_pg`)
**local**: [[circuit_breaker]], [[log_truth]] (`STRATEGY_PREFIX_TOKENS`), [[position_reconciler]] (`reconcile`), [[symbol_normalization]], [[custom_statistics]] (`FundingAdjustedSharpe`, `RegimeConditionalSharpe`)

## Architecture
```
NT MessageBus                 NUIBridgeActor              Platform Layer
────────────────────          ──────────────────          ──────────────
events.order.*         ──►    _on_order_event         ──► order_events + NOTIFY
events.position.*      ──►    _on_position_event      ──► live_trades + NOTIFY
events.account.*       ──►    _on_account_event       ──► account_snapshots + NOTIFY
signals.kill_switch    ──►    on_signal               ──► flat-all + NOTIFY
mark price             ──►    on_mark_price           ──► live_trades (upnl) + NOTIFY
quote tick             ──►    on_quote_tick           ──► quote_snapshots + NOTIFY
funding rate           ──►    on_funding_rate         ──► live_trades + funding_adjustments
data.signals.*         ──►    _on_signal_data         ──► signal_events + NOTIFY
events.system.*        ──►    _on_component_state     ──► component_states + NOTIFY
PG LISTEN              ──►    _poll_pg_listen         ──► command dispatch
```

Runs in the same process as the strategy but as a separate NT Actor — never touches strategy logic.

## `NUIBridgeConfig` (frozen ActorConfig)
Key configuration fields:

| Field | Default | Purpose |
|---|---|---|
| `strategy_id` | `""` | PG identity for all writes |
| `pg_dsn` | `""` | PG DSN override; falls back to `PgTradeWriter` resolution |
| `notify_channel` | `"nautilus_events"` | PG NOTIFY channel |
| `order_event_batch_ms` | 0 | Batch order events before flushing (0 = immediate) |
| `quote_throttle_ms` | 500 | Max 1 quote NOTIFY per instrument per interval (AL-P2-DATA-001) |
| `trade_throttle_ms` | 1000 | Max 1 LTP NOTIFY per instrument per interval (AL-P2-DATA-002) |
| `stats_calc_interval_min` | 15 | Portfolio stats recalculation interval (AL-P2-STAT-001) |
| `recon_enabled` | True | Enable Binance/NT/PG reconciliation (AL-P1-RECON-002) |
| `recon_interval_secs` | 60 | Reconciliation timer interval |
| `account_type` | `"futures"` | `"futures"\|"spot"\|"dual"` — prevents drift |
| `oms_type` | `"HEDGING"` | `"HEDGING"\|"NETTING"` — published to adapter config stats |
| `recon_replay_on_start` | True | Replay recent fill history on startup |
| `enable_funding_subscriptions` | False | Subscribe to funding rate stream per instrument |
| `heartbeat_timeout_secs` | 90 | Alert if no NUI heartbeat for this many seconds |
| `heartbeat_startup_grace_secs` | 300 | Suppress stale alert for first N secs |
| `binance_base_url` | `""` | Optional Binance REST base URL override |

## Public interface (key lifecycle methods)

### `on_start()`
- Connects PG (`_connect_pg`)
- Writes `config_account` to metadata table
- Runs cache integrity check (skips for futures/external_claims by default)
- Subscribes to `events.order.*`, `events.position.*`, `events.account.*`, `signals.kill_switch`, `events.system.*`, `data.signals.*`, `events.reconciliation.*`
- Sets up PG LISTEN for cross-process commands
- Seeds mark price subscriptions from existing positions
- Initialises `PortfolioAnalyzer` with custom statistics
- Sets up periodic timers: stats recalc, account event purge, reconciliation cycle, heartbeat check

### `on_stop()`
Cancels timers, closes PG connections, unsubscribes mark/funding/quote/status subscriptions.

### `on_mark_price(mark_price)`
Updates `live_trades.current_price` and `upnl_usdt` for open positions. Throttled to avoid per-tick PG writes. Computes unrealized PnL via `pos.unrealized_pnl(mark).as_double()`. Issues PG NOTIFY with mark update.

### `on_signal(signal)`
Handles `kill_switch` signal: forces flat on all open positions, issues NOTIFY.

### `_on_position_event(event)`
Handles `PositionOpened`, `PositionChanged`, `PositionClosed`, `PositionAdjusted`. Updates `live_trades` table. Subscribes/unsubscribes mark price and funding on open/close.

### `_on_order_event(event)`
Handles all 16 NT order event types. Inserts `order_events` row and issues `PG NOTIFY`. Maps event class → `_ORDER_EVENT_TYPE_MAP` short string.

## Reconciliation subsystem (AL-P1-RECON-002)

The reconciliation cycle runs on a timer (`recon_interval_secs`) and on startup. It:
1. Requests a native NT execution mass status (`GenerateExecutionMassStatus`) to get Binance venue positions
2. Fetches PG `live_trades` open rows
3. Takes NT cache position snapshot
4. Calls [[position_reconciler]].`reconcile()` with all three data sources
5. Applies actions via `_apply_reconciliation_actions()`: auto-closes ghost trades, inserts missed trades, corrects qty/price, logs to `reconciliation_log`
6. For P0 actions: triggers `_heal_nt_cache_from_reconciliation` (injects positions into NT cache via `_adopt_reconciled_position`)

Key reconciliation methods:
- `_run_reconciliation_cycle()` — main cycle entry point
- `_project_cache_to_pg()` — L3 filter: projects NT cache → PG using WS-2.1 log-truth rules
- `_apply_reconciliation_actions()` — executes actions returned by `position_reconciler.reconcile()`
- `_adopt_reconciled_position()` — injects a recovered position into the NT cache from PG data

**Reconciliation gated by `NTV3_NT_CORE_BUILD_MODE`**: only runs on `local` or `release-wheel` NT builds (not `vendor`).

## PG LISTEN subsystem (AL-P1-SAFE-002/003)
- Uses a **separate** PG connection (`_pg_listen_conn`) for LISTEN
- Polls every 100ms via `clock.set_timer`
- Handles commands: `kill_switch`, `force_exit`, `set_risk_state`, `recon_adopt`
- `recon_adopt` commands inject positions from PG into NT cache (`_execute_recon_adopt`)

## WS-2.1 log-truth filter (_project_cache_to_pg)
Mirrors the admission rules from [[log_truth]]:
- Rule (a): position id contains a `STRATEGY_PREFIX_TOKENS` marker
- Rule (b): `(logical_symbol, direction)` in PG `live_trades` open set
- Import of `STRATEGY_PREFIX_TOKENS` from `log_truth.py` — single source of truth (eliminates manual sync)

## Notable constants and guards
- `_STABLECOIN_LOGICAL_SYMBOLS` — frozenset of stablecoin symbols excluded from position reports (fixes 2026-04-30 bug: fake `live_trades` rows for `USDC=5000`, `USDTUSD=3338`)
- `_QUOTE_PRIORITY` — preferred quote currency order for de-duplication of instruments that resolve to the same logical symbol
- `_COMPONENT_STATE_SEVERITY` — maps NT component states to display colors for NUI
- `_ORDER_EVENT_TYPE_MAP` — maps NT event subclasses to PG short strings

## Nautilus Trader integration
Extensive — this is the primary NT integration point in the custom layer.

| Hook | Role |
|---|---|
| `on_start` | MessageBus subscriptions, PG connect, timers |
| `on_stop` | Cleanup |
| `on_mark_price` | UPnL updates to live_trades |
| `on_quote_tick` | Quote snapshot persistence and NOTIFY |
| `on_trade_tick` | LTP NOTIFY (throttled) |
| `on_funding_rate` | Funding rate persistence |
| `on_data` | Index price and other custom data types |
| `on_order_book_deltas` | Order book snapshot persistence |
| `on_degrade` | Log + alert on component degradation |
| `on_fault` | Log + alert on component fault |
| MessageBus subscriptions | `events.order.*`, `events.position.*`, `events.account.*`, `events.system.*`, `data.signals.*`, `events.reconciliation.*`, `reports.execution.*` |

## State management (key attributes)
| Attribute | Purpose |
|---|---|
| `_pg_conn` | Main PG connection for all writes |
| `_pg_listen_conn` | Separate PG connection for LISTEN (non-autocommit) |
| `_mark_subscribed` | Set of instrument_ids with mark price subscriptions |
| `_funding_subscribed` | Set of instrument_ids with funding subscriptions |
| `_quote_last_notify_ns` | Per-instrument throttle state for quote NOTIFYs |
| `_native_position_reports` | Keyed by `(instrument_id, direction)` — hedge mode support |
| `_has_observed_populated_cache` | One-shot flag for cold-start/genuine-flat distinction |
| `_recon_running` | Prevents concurrent reconciliation cycles |
| `_last_seen_nt_strategy_id` | Fallback strategy ID when `cache.strategy_ids()` is empty |
| `_pending_commands` | MessageBus request/response tracking |
| `_analyzer` | NT `PortfolioAnalyzer` instance |

## Data access (PG tables written/read)
| Table | Operation | Purpose |
|---|---|---|
| `live_trades` | INSERT/UPDATE | Position open/change/close, mark price updates |
| `order_events` | INSERT | All 16 NT order event types |
| `account_snapshots` | INSERT | Account balance snapshots |
| `metadata` | UPSERT | Config, risk state, heartbeat, component info |
| `reconciliation_log` | INSERT | Per-action reconciliation audit trail |
| `component_states` | INSERT | NT component lifecycle state changes |
| `portfolio_stats` | INSERT | PortfolioAnalyzer stats per interval |
| `signal_events` | INSERT | Custom strategy signals |
| `cache_integrity` | INSERT | Startup cache check results |
| `quote_snapshots` | UPSERT | Latest bid/ask per instrument |

## ⚠️ Financial data types
- `_persist_mark_price_to_pg`: `current_price: float` — mark price is a financial value. WARNING-level: emission boundary (PG write).
- `pos.unrealized_pnl(mark).as_double()` → `float` conversion for PG writes. WARNING-level: `as_double()` is the standard NT float emission method.
- `_load_total_funding_pnl`: returns `float` — statistical aggregation from PG. WARNING-level.

## Error handling
- All PG write methods (`_insert_order_event`, `_pg_notify`, etc.): wrapped in `try/except Exception`; log WARNING; never raise.
- `_connect_pg`: retries with exponential backoff; sets `_pg_available = False` on failure.
- Reconciliation cycle: `_recon_running` guard prevents concurrent execution; all individual steps wrapped in try/except.
- Mark price / quote tick handlers: throttle guards prevent PG write storms.

## Known issues
- Reconciliation only runs on `local`/`release-wheel` NT builds — `vendor` mode silently disables it with a WARNING log.
- `_project_cache_to_pg` uses fleet-wide `STRATEGY_PREFIX_TOKENS` (rule a) — inherits the multi-strategy limitation from [[log_truth]] (explicitly documented in the method).

## Test coverage
Test file: MISSING (module is 5521 lines).
Untested: reconciliation cycle full path, `_adopt_reconciled_position` position injection, PG LISTEN command dispatch, kill-switch path, cache integrity check, stablecoin filter, all throttle paths.
