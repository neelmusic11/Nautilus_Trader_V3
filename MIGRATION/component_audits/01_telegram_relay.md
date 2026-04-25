# V2 Telegram Relay — Audit for V3 Port

## 1. Purpose & Architecture

The telegram-relay is a stateless alerting microservice that monitors all trading strategies in the system and sends real-time operational alerts to a single Telegram chat. It serves as the control-plane dashboard and acts as an operator's command interface to pause/resume/kill strategies, adjust parameters, and examine logs.

The relay is a multi-task asyncio event loop (8-12 concurrent tasks) that aggregates events from four sources: (1) PostgreSQL NOTIFY on the `nautilus_events` channel (strategy lifecycle + trade events), (2) Docker daemon event stream (container lifecycle), (3) periodic polling (Docker stats for CPU/memory, PG freshness checks, margin status, kill-switch thresholds), and (4) Telegram getUpdates for operator commands. Each task calls a central `relay.on_event()` handler which normalizes the event, applies rate-limiting and mute logic, formats an HTML message via the formatter module, and sends to Telegram via urllib (blocking I/O delegated to a thread pool).

**Deployment shape**: Single Docker container running continuously, bind-mounted to a `relay_state/` directory (chat_id persistence), accessing secrets via Docker Compose secret mounts. Communicates with Docker daemon via socket-proxy TCP, PG via psycopg2 LISTEN, and Telegram via HTTP. Runs as non-root uid 1000 with no privileged capabilities.

---

## 2. File-by-File Inventory

| File | LOC | Purpose | Key Functions/Classes | Dependencies |
|------|-----|---------|----------------------|---|
| **relay.py** | 406 | Central event hub; asyncio event loop orchestration; Telegram token validation | `Relay.__init__()`, `Relay.on_event()`, `Relay._run_bot_poller()`, `Relay.run()`, `_read_secret()` | asyncio, urllib, logging, psycopg2, aiohttp, sender, formatter, pg_subscriber, docker_listener, rate_limiter, mute_state, chat_id_store, commands_writer, kill_switch_daemon |
| **bot_handler.py** | 700+ | Telegram bot command parsing and execution; inline button confirmations | `BotHandler.__init__()`, `handle_update()`, `_handle_message()`, `_handle_callback()`, ~35 cmd_* methods | asyncio, sender, queries, formatter, commands_writer, kill_switch_daemon |
| **pg_subscriber.py** | 160 | PostgreSQL LISTEN/NOTIFY consumer for strategy events | `run_pg_subscriber()`, `_handle_raw()` | psycopg2, asyncio, json, select |
| **pg_live_trades.py** | 279 | PG-backed abstraction layer for live trade queries (C9.3 DBV3 dual-write) | `_get_conn()`, `get_open_positions_all()`, `get_pnl_today_all()`, `get_recent_closed_for()` | psycopg2, psycopg2.extras, Path |
| **formatter.py** | 767 | HTML message templates for all 40+ alert types | `format_event()`, ~40 _fmt_* formatters | html, queries, json |
| **sender.py** | 187 | Telegram Bot API HTTP wrapper (synchronous, no exceptions raised) | `send_message()`, `send_message_with_inline_buttons()`, `edit_message_reply_markup()`, `answer_callback_query()`, `get_updates()` | json, urllib, logging |
| **rate_limiter.py** | 131 | Per-key cooldown enforcement for alert suppression | `RateLimiter.is_allowed()`, `RateLimiter.reset()` | threading, time |
| **mute_state.py** | 131 | In-memory mute levels (all/info/warn); not persisted | `MuteState.set_mute()`, `MuteState.is_muted()`, `MuteState.describe()` | threading, time |
| **chat_id_store.py** | 85 | Persistent Telegram chat_id file storage (secret-backed) | `ChatIdStore.load()`, `ChatIdStore.save()` | Path, logging |
| **daily_summary.py** | 226 | 09:00 UTC daily portfolio summary task | `run_daily_summary_task()`, `_build_daily_summary()`, `_seconds_until_next_summary()` | asyncio, datetime, queries, formatter, kill_switch_daemon |
| **data_staleness_poller.py** | 298 | Periodic PG freshness check (candles, market_caps); fires STALE_DATA events | `run_data_staleness_poller()`, `_pg_snapshot()`, `_is_6h_fresh()`, `_set_stale()` | asyncio, psycopg2, datetime |
| **docker_listener.py** | 209 | Docker daemon event stream consumer (ONLINE/OFFLINE/UNHEALTHY/RESTART) | `run_docker_listener()`, `run_restart_poller()`, `_docker_session_params()`, `_dispatch_docker_event()` | asyncio, aiohttp, json, logging |
| **event_schema.py** | 272 | TypedDict contracts for all event types; advisory schema checking | `check_required_keys()`, type definitions for 25+ event types | typing |
| **queries.py** | 1543 | Synchronous data-access layer: Docker API, SQLite/NUI DB, strategy configs, container names | `StrategyNameResolver`, Docker stats/logs helpers, NUI metadata readers | sqlite3, docker socket, http.client, re, ast, yaml |
| **stats_poller.py** | 248 | Docker CPU/memory % alerting; hysteresis-based recovery | `run_stats_poller()`, `_compute_cpu_pct()`, `_compute_mem()`, `_handle_cpu()`, `_handle_mem()` | asyncio, aiohttp, json |
| **margin_poller.py** | 142 | NUI metadata polling for account margin utilization alerts | `run_margin_poller()`, `_read_margin_data()` | asyncio, sqlite3, json |
| **auto_remediation.py** | 250+ | Rule-based auto-repair engine (R1-R8 rules: auto-restart containers on health failures) | `evaluate_event()`, `check_prolonged_offline()`, `RemediationState` | threading, time, logging |
| **commands_writer.py** | 424 | Write operator commands to NautilusUI SQLite (PAUSE_ENTRIES, FORCE_EXIT, etc.) | `write_command()`, `write_audit()`, `write_notification_log()`, `write_update_offset()`, `read_update_offset()` | sqlite3, json, time, Path |
| **kill_switch_daemon.py** | 263 | Threshold-based automated kill-switch (daily loss ≤-5%, max drawdown ≤-15%, 5+ consecutive losses) | `run_kill_switch_daemon()`, `KillSwitchState`, `_check_thresholds()` | asyncio, sqlite3, queries, commands_writer, json |
| **Dockerfile** | 32 | Python 3.12-slim; pip install; non-root user; healthcheck | Multi-stage build, userland UID 1000, HEALTHCHECK | pip requirements |
| **telegram_relay.docker-compose.yml** | 102 | Service definition with secrets, volume mounts, resource limits, healthcheck | Volume binds, environment vars, secret definitions, networks | docker-compose |
| **setup_relay.sh** | 165 | One-time host setup: permissions, token validation, Telegram API test | chmod, token format check, curl getMe test | bash, curl, python3 |
| **test_bot_commands.py** | 231 | Integration test: sends real Telegram commands, verifies relay processing | Manual + automated modes; sends real messages | urllib, subprocess |
| **test_relay_events.py** | 292 | Integration test: injects 32 synthetic events to Redis, verifies relay logs | Redis publisher, docker logs parser | redis, subprocess |
| **test_docker_ops.py** | 368 | Unit tests for Docker ops, name regex, auto-remediation rules (offline) | Pytest-style assertions, no Docker required | sys, os |

---

## 3. External Integrations

### PostgreSQL (READ)
- **Tables**:
  - `candles(venue, timeframe, ts)` — staleness poller checks MAX(ts) for "6h", "1h"
  - `candles_5m(venue, ts)` — staleness poller checks MAX(ts)
  - `market_caps(date)` — staleness poller checks MAX(date)
  - `live_trades(strategy_id, status, entry_price, qty, pnl_usdt, exit_ts)` — pg_live_trades.py queries for position/PnL
  - `strategies` (NUI DB) — queries.py reads for names, mode, equity snapshots
  - `metadata` (NUI DB) — margin_poller reads `account_margin_used`, `account_balance_total`
  - `commands` (NUI DB) — commands_writer.py INSERTs operator commands
  - `audit_log`, `command_log` (NUI DB) — commands_writer.py INSERTs audit records
  - `equity_snapshots` (NUI DB) — daily_summary.py reads for portfolio equity

### PostgreSQL (LISTEN)
- **Channel**: `nautilus_events` — subscribed by pg_subscriber.py for all strategy events (TRADE_ENTRY, TRADE_EXIT, CIRCUIT_BREAKER, MONTH_PLAN, ERROR, margin events, order rejections)

### PostgreSQL (WRITE)
- **Tables**:
  - `commands(strategy_id, command, payload, issued_at, status)` — writes PAUSE_ENTRIES, FORCE_EXIT, RELOAD_CONFIG, SET_PARAM, BLACKLIST
  - `audit_log(...)` — writes command audit trail
  - `command_log(strategy_id, command, params, source, actor, state, created_ts, sent_ts)` — writes durable command lifecycle (NTI-062)
  - `notification_log(event_type, strategy_id, payload, state)` — writes sent/rate_limited/muted state

### SQLite (READ)
- **Files**:
  - `/app/db/nautilus_ui.sqlite` — NUI DB: strategies, metadata, commands tables
  - `/app/trades/{strategy_id}_trades.sqlite` — per-strategy trade database (legacy, dual-write with PG)
  - Resolved via `NUI_DB_PATH` environment variable

### SQLite (WRITE)
- `/app/db/nautilus_ui.sqlite` — writes commands, audit_log, command_log, notification_log

### Docker Socket
- **Via**: Direct Unix socket (`/var/run/docker.sock`) OR tcp://docker-socket-proxy:2375 (configurable via DOCKER_HOST env)
- **Operations**:
  - `GET /containers/json` (with `nautilus.monitor=true` label filter) — list monitored containers
  - `GET /containers/{id}/json` — inspect RestartCount, labels (nautilus.strategy_id, nautilus.venue)
  - `GET /containers/{id}/stats` (stream=false) — CPU%, memory% computation
  - `GET /containers/{id}/logs` — fetch last N lines for /logs command
  - `GET /events` (stream=true, type=container) — subscribe to start, die, health_status events

### Telegram Bot API
- **Methods**:
  - `getMe` — bot validation (startup + healthcheck)
  - `sendMessage` — push alerts (parse_mode=HTML, disable_web_page_preview=true)
  - `sendMessage` with `reply_markup.inline_keyboard` — confirmation prompts
  - `getUpdates` (offset, allowed_updates=[message, callback_query], timeout=10) — poll for commands
  - `editMessageReplyMarkup` — remove buttons after confirm timeout (60s)
  - `answerCallbackQuery` — acknowledge button clicks (remove loading spinner)

### Other HTTP
- None; all integrations are local (Docker, PG, SQLite, Telegram over HTTPS)

---

## 4. Configuration Surface

### Environment Variables (All Read at Startup)

| Var | Default | Source | Purpose |
|-----|---------|--------|---------|
| `TELEGRAM_BOT_TOKEN` | (none) | Secret file OR env | Telegram bot API token (fallback if TELEGRAM_BOT_TOKEN_FILE fails) |
| `TELEGRAM_BOT_TOKEN_FILE` | (none) | Compose secret | Path to Docker secret containing token |
| `TELEGRAM_CHAT_ID_WRITE_PATH` | `/run/secrets/telegram_chat_id` | Env (Dockerfile) | Writable path for persisted chat_id (typically `/relay_state/telegram_chat_id.secret`) |
| `TRADING_OPS_DSN` | (none) | Secret file OR env | PG DSN for pg_subscriber (fallback) |
| `TRADING_OPS_DSN_FILE` | (none) | Compose secret | Path to Docker secret for PG DSN |
| `PG_MARKETDATA_DSN_FILE` | `/run/secrets/pg_marketdata_dsn` | Compose secret | Path to Docker secret for market-data PG DSN (staleness poller) |
| `PG_MARKETDATA_DSN` | (none) | Env | Market-data PG DSN (fallback if file not found) |
| `DOCKER_SOCK` | `/var/run/docker.sock` | Env | Docker socket path (overridden by DOCKER_HOST if set) |
| `DOCKER_HOST` | (none) | Env | TCP proxy URL (e.g. `tcp://docker-socket-proxy:2375`) — overrides DOCKER_SOCK |
| `NUI_DB_PATH` | `/app/db/nautilus_ui.sqlite` | Env | NautilusUI DB path |
| `CANDLES_DB_PATH` | `/app/db/binance_master_data.sqlite` | Env | Market data DB path (legacy, not used by modern relay) |
| `TRADES_DIR` | `/app/trades` | Env | Directory containing per-strategy SQLite trade files |
| `CONFIG_DIR` | `/app/configs` | Env | Directory containing strategy config YAMLs |
| `TG_TRADES_SOURCE` | `"pg"` | Env | Trade source override (set to `"sqlite"` to use legacy SQLite) |
| `DAILY_SUMMARY_HOUR_UTC` | `"9"` | Env | Hour (0-23 UTC) when daily summary fires |
| `KILL_SWITCH_POLL_S` | `"60"` | Env | Kill-switch daemon poll interval (seconds) |
| `KILL_DAILY_LOSS` | `"-0.05"` | Env | Daily loss threshold for kill-switch (-5%) |
| `KILL_MAX_DRAWDOWN` | `"-0.15"` | Env | Max drawdown threshold (-15%) |
| `KILL_CONSEC_LOSSES` | `"5"` | Env | Consecutive closed losses before kill-switch |
| `KILL_SEED_GRACE_S` | `"600"` | Env | Grace window (10 min) after peak is first seeded by report_equity() |
| `KILL_INITIAL_SANITY_PCT` | `"0.10"` | Env | Skip drawdown check if current equity within 10% of initial_equity |
| `KILL_SWITCH_COOLDOWN_S` | `"3600"` | Env | Kill-switch cooldown duration (1 hour) |
| `MARGIN_WARN_PCT` | `"70"` | Env | Margin warning threshold (70%) |
| `MARGIN_CRITICAL_PCT` | `"85"` | Env | Margin critical threshold (85%) |
| `MARGIN_RECOVER_PCT` | `"60"` | Env | Margin recovery threshold (60%) |
| `MARGIN_POLL_S` | `"300"` | Env | Margin poller interval (5 min) |
| `PYTHONDONTWRITEBYTECODE` | `"1"` | Env (Dockerfile) | Don't write .pyc files |
| `PYTHONUNBUFFERED` | `"1"` | Env (Dockerfile) | Unbuffered stdout |

### Docker Secrets (All Read at Startup)

- `telegram_bot_token` → /run/secrets/telegram_bot_token
- `trading_ops_dsn` → /run/secrets/trading_ops_dsn
- `pg_marketdata_dsn` → /run/secrets/pg_marketdata_dsn

### Configuration Files

- `/relay_state/telegram_chat_id.secret` — Telegram chat ID (writable by relay, read-only by strategies)
- Strategy config YAMLs in `/app/configs/` — read by /show_config command via queries.py

---

## 5. Background Workers / Threads / Async Tasks

All tasks run in a single asyncio event loop spawned at startup. Each task is created with `asyncio.create_task()` and runs concurrently.

| Task | Purpose | Interval/Trigger | Queries | Sends |
|------|---------|-----------------|---------|-------|
| **startup-announce** | Sends "[relay online]" on startup | One-time, 5s delay | chat_id_store | ONLINE confirmation message |
| **pg-subscriber** | Consume PG LISTEN/NOTIFY | Event-driven | PG nautilus_events channel | relay.on_event() for each envelope |
| **docker-events** | Stream Docker container lifecycle | Event-driven | Docker /events stream | on_event(ONLINE/OFFLINE/UNHEALTHY/UNHEALTHY_RECOVERED) |
| **restart-poller** | Poll Docker RestartCount | Every 300s | Docker /containers/json + /inspect | on_event(RESTART) when count increases |
| **staleness-poller** | Check PG data freshness | Every 1800s (30 min) | PG MAX(ts) from candles, market_caps | on_event(STALE_DATA/RECOVERED) |
| **stats-poller** | Poll Docker CPU/memory % | Every 300s (5 min) | Docker /containers/json + /stats | on_event(CONTAINER_CPU/MEM or _RECOVERED) |
| **daily-summary** | Daily portfolio digest | Once per day at 09:00 UTC | NUI DB strategies, equity_snapshots, trades | Sends formatted summary text |
| **kill-switch** | Monitor drawdown, daily loss, loss streaks | Every 60s | NUI DB strategies.equity_peak, pnl today | on_event(KILL_SWITCH_TRIGGERED) + write PAUSE_ENTRIES/FORCE_EXIT commands |
| **margin-poller** | Monitor account margin % | Every 300s (5 min) | NUI DB metadata (account_margin_used, balance) | on_event(MARGIN_WARNING/CRITICAL/RECOVERED) |
| **auto-remediation-poller** | Apply auto-fix rules (restart on unhealthy) | Every 60s | Docker /containers/json | Execute restart commands + send notifications |
| **bot-poller** | Long-poll Telegram getUpdates | Continuous (10s timeout) | Telegram getUpdates API | handle_update() for each message/callback_query |

---

## 6. Telegram Bot Commands

**Note**: All commands except `/start` and `/recover` require prior `/start` registration.

### Registration & Navigation
- **`/start`** — Register operator's Telegram chat_id (idempotent); send to bot to start receiving alerts
- **`/help`** — Show command list and brief descriptions
- **`/menu`** — Display inline button grid for common operations
- **`/recover <token>`** — Restore chat_id binding using a time-limited token (if lost)

### Business-Level Read-Only (Portfolio View)
- **`/status [table]`** — Overview of all strategies: display name, mode [DRY]/[LIVE], open positions, today's PnL, equity. `table` variant shows tabular format.
- **`/details [alias]`** — Per-strategy drill-down: display name, venue, positions, closed trades (last 3), PnL breakdown
- **`/positions`** — All open positions across portfolio: symbol, direction, entry price, hold time, stop level
- **`/pnl [Nd]`** — Today's realized PnL per strategy; `N` = number of days (default 1)
- **`/count`** — Quick count: total open positions, total closed today

### Expert View (Technical / Container-Level)
- **`/expert`** — Container status, CPU%, memory%, restart counts, uptime per container
- **`/health`** — Docker health check status (healthy/unhealthy) + liveness for each monitored container
- **`/logs [N]`** — Last N lines of relay logs (default 20, max 50)
- **`/version`** — Relay version, Python version, key module versions
- **`/locks`** — Database lock status (Redis/PG connection health)
- **`/show_config [alias]`** — Display parsed strategy config YAML for one strategy

### Analytics
- **`/profit [N]`** — Cumulative PnL over last N days; shows per-strategy breakdown
- **`/performance`** — Win rate, profit factor, average trade size, drawdown metrics
- **`/daily [N]`** — Per-strategy PnL breakdown by day for last N days (default 7)
- **`/weekly [N]`** — Per-strategy PnL breakdown by week for last N weeks (default 4)
- **`/monthly [N]`** — Per-strategy PnL breakdown by month for last N months (default 3)
- **`/stats`** — Overall portfolio metrics: total trades, win %, profit factor, Sharpe
- **`/balance`** — Current account balance per strategy/venue

### Action Commands (All Require Inline Confirmation: 60s Expiry)

#### Strategy Control
- **`/kill_all`** — Pause all entries + force-exit all positions across ALL strategies
- **`/kill <alias>`** — Kill one specific strategy (pause entries + exit all positions)
- **`/stop_entries [alias]`** — Pause new entries (reduce-only mode) for strategy(ies)
- **`/resume`** — Clear kill-switch cooldown and resume entries (after kill was triggered; checks: kill-switch not already in cooldown, then issues RESUME_ENTRIES to each strategy)
- **`/force_exit <sym|all>`** — Close position on symbol (or all positions) via FORCE_EXIT command
- **`/cancel_open_order <sym>`** — Cancel all open orders on a symbol

#### Configuration (Runtime)
- **`/reload_config [alias]`** — Re-read strategy config YAML from disk and apply
- **`/set <param> <value>`** — Change one runtime parameter (e.g., `/set stops_enabled false`)
- **`/blacklist <sym>`** — Add symbol to trading exclusion list
- **`/blacklist_delete <sym>`** — Remove symbol from exclusion list
- **`/marketdir <dir>`** — Switch market data directory (for multi-feed testing)

#### Muting (Alert Suppression)
- **`/mute [minutes]`** — Mute all non-critical alerts for N minutes (default 60)
- **`/mute_warn`** — Mute INFO + MEDIUM (warnings, staleness, metrics)
- **`/mute_info`** — Mute INFO only (trades, summaries)
- **`/unmute`** — Clear all mutes immediately
- **Mute state display**: Next summary shows "Muting [all/warn/info] for X more minutes"

#### Legacy Per-Strategy Shortcuts
- **`/status_s6`**, **`/status_s7`** — Query one specific strategy (container name shorthand)

---

## 7. Alert / Notification Types

All messages are formatted as HTML (no Markdown) with mode badges ([LIVE]/[DRY]), emoji-style status icons ([OK]/[WARN]/[OFF]/[ALERT]), and progressive disclosure (link to /expert for details).

### Lifecycle (Container-Level, No Rate Limit)
- **ONLINE**: Strategy container started → "[ON] **Name** is online" + equity + open positions + regime
- **OFFLINE**: Container exited (any reason) → "[OFF] **Name** went offline" + exit code + reason
- **RESTART**: RestartCount increased → "**Name** restarted (attempt #N)" + suggest /logs
- **UNHEALTHY**: Docker HEALTHCHECK failed → "[DEGR] **Name** may have stalled" + suggest /logs then /restart

### Recovery (Zero Cooldown, Always Sent)
- **UNHEALTHY_RECOVERED**: Docker health check passed
- **CONTAINER_CPU_RECOVERED**: CPU < 70% after alert
- **CONTAINER_MEM_RECOVERED**: Memory < 80% after alert
- **STALE_DATA_RECOVERED**: Fresh data received after staleness alert

### Trades (No Rate Limit)
- **TRADE_ENTRY**: Position opened → "LONG/SHORT **Name** `SYMBOL`" + entry price + stop + weight + regime
- **TRADE_EXIT**: Position closed → "[OK]/[FAIL] **Name** `SYMBOL`" + PnL% + entry→exit prices + hold bars + reason

### Risk / Margin
- **CIRCUIT_BREAKER**: Entries halted (drawdown threshold breached) → "[ALERT] **Name: ENTRIES HALTED**" + drawdown% + equity + suggest /positions
- **CIRCUIT_BREAKER_RECOVERED**: Drawdown recovered
- **MARGIN_WARNING**: Margin > 70% → "[WARN] **Name: MARGIN 80%**" + used/total + "Monitor closely"
- **MARGIN_CRITICAL**: Margin > 85% → "[ALERT] **Name: MARGIN 92% — CRITICAL**" + used/total + "Immediate action required"
- **MARGIN_RECOVERED**: Margin < 60%

### Operational Alerts (Rate-Limited)
- **MONTH_PLAN**: New trading regime loaded → "NEW MONTH `2024-02` **Name**" + regime state + long/short universe + multipliers
- **ERROR**: Exception in strategy → "[WARN] **Name**" + translated human-readable message (e.g., "Exchange connection lost") + suggest /logs
- **WARNING**: Non-fatal issue → "[WARN] **Name**" + detail
- **CALIBRATION_FAILED**: Monthly calibration failed → "[WARN] **Name: Calibration failed** (retry count)" + "Using previous plan"
- **STALE_DATA**: Market data not updated → "Data pipeline delayed — **OHLCV/funding rates**" + age + threshold + suggest /restart data-updater (cooldown 30 min)

### Container Resource Alerts (Cooldown 5 min)
- **CONTAINER_CPU**: CPU > 80% for 2 consecutive polls → "[WARN] **Name: High resource usage**" + CPU% + suggest /restart or "wait for calibration"
- **CONTAINER_MEM**: Memory > 85% → "[WARN] **Name: Memory pressure**" + usage/limit + % + "Risk of automatic restart" + suggest /restart

### Order Rejection (Tier 1 = Blocks Trading, Zero Cooldown; Tier 2 = Degraded, 5-60 min Cooldown)

#### Tier 1: Blocks Trading
- **MARGIN_INSUFFICIENT** → "Order rejected — not enough margin. Symbol: `SYMBOL` Binance code -2019. **No new trades can open until margin is available.**"
- **REDUCE_ONLY_REJECTED** → "Order rejected — reduce-only constraint. **The exchange only allows orders that reduce your position.**"
- **RISK_LIMIT_EXCEEDED** → "Order rejected — risk limit exceeded. **Position size is at exchange maximum for this symbol.**"
- **MAX_OPEN_ORDERS** (60s cooldown) → "Order rejected — too many open orders. **Cancel existing orders or wait for fills.**"

#### Tier 2: Operator-Actionable
- **RATE_LIMIT_HIT** (5 min cooldown) → "Binance rate limit reached (code 429). **Request speed will slow down automatically.**"
- **CLOCK_DRIFT** (5 min) → "System clock is out of sync. **Check NTP sync: timedatectl status**"
- **INSTRUMENT_FILTER** (5 min) → "Order rejected — exchange filter violation. Symbol: `ETHUSDT` `Summary`. **Verify open orders and position exposure.**"
- **SYMBOL_DELISTED** (1 h) → "Symbol `ETHUSDT` is no longer available for trading. **Remove this symbol from the universe.**"
- **STOP_WOULD_TRIGGER** (1 min) → "Stop order on `ETHUSDT` would trigger immediately. **The strategy will re-evaluate on the next bar.**"
- **UNABLE_TO_FILL** (2 min) → "Order on `ETHUSDT` couldn't be filled. **Not enough liquidity at this price.**"

### Other Events
- **KILL_SWITCH_TRIGGERED** (zero cooldown) → "[OFF] **AUTO KILL SWITCH — Name**" + reason + "All positions closed. New entries halted." + cooldown duration + suggest /diagnose
- **REGIME_CHANGE** → "`[A/B/C/D]` **Name: Regime Change**" + old state → new state + trigger reason
- **SOFTWARE_SL_ARMED** (zero cooldown, SL fired) → "[WARN] **Name: Software SL armed**. Exchange SL rejected — fallback active. `SYMBOL` `BUY/SELL` SL at $X.XXX"
- **SOFTWARE_SL_TRIGGER** (zero cooldown) → "[ALERT] **Name: Software SL triggered**. `SYMBOL` Close ≤ SL. Market exit submitted"
- **DAILY_SUMMARY** → Sent at 09:00 UTC; includes all open positions, today's PnL, data freshness, risk guards status
- **RISK_STATE_CHANGE** → Risk state transitioned (e.g., ACTIVE → REDUCING) with reason
- **INSTRUMENT_ALERT** → Exchange instrument trading/quoting status changed
- **RECONCILIATION_ALERT** → Position mismatch between NT cache and exchange detected
- **WS_HEALTH** → WebSocket reconnection or stability issue

### Throttling / Rate Limits

- **Zero Cooldown (CRITICAL + Recovery)**: Always sent immediately (no suppression)
  - OFFLINE, ONLINE, RESTART, CIRCUIT_BREAKER, SOFTWARE_SL_TRIGGER, *_RECOVERED, Tier 1 order rejections
- **Per-Strategy Cooldowns** (scoped as `"{strategy_id}:{event_type}"`):
  - ERROR: 60s (max 1 per minute)
  - WARNING: 120s (max 1 per 2 min)
  - CALIBRATION_FAILED: 300s (5 min)
  - STALE_DATA: 1800s (30 min)
  - CONTAINER_CPU, CONTAINER_MEM, UNHEALTHY: 300s
- **Global Cooldowns**:
  - RATE_LIMIT_HIT: 300s
  - CLOCK_DRIFT: 300s
  - INSTRUMENT_FILTER: 300s
  - SYMBOL_DELISTED: 3600s (1 hour)
  - STOP_WOULD_TRIGGER: 60s
  - UNABLE_TO_FILL: 120s
  - MAX_OPEN_ORDERS: 60s

---

## 8. Kill Switch

The kill-switch daemon runs as an independent asyncio task, polling every 60 seconds. It monitors three thresholds (all configurable via environment variables):

1. **Daily Loss**: Today's realized PnL ≤ -5% (KILL_DAILY_LOSS = -0.05)
2. **Max Drawdown**: Peak-to-current equity drop ≤ -15% (KILL_MAX_DRAWDOWN = -0.15)
3. **Consecutive Losses**: 5+ closed trades in a row with losses (KILL_CONSEC_LOSSES = 5)

### Trigger Flow

When ANY threshold is breached:
1. Query NUI DB for all strategy IDs and their current equity, peak equity, and closed trade PnL history
2. Compute metrics per strategy:
   - `daily_loss_pct = today's realized PnL / initial_equity`
   - `max_drawdown = (current_equity - peak_equity) / peak_equity`
   - `consecutive_losses = count of last N closed trades with pnl < 0`
3. For each strategy that triggers:
   - Write `PAUSE_ENTRIES` command to NUI DB commands table (relayed to strategy via polling)
   - Write `FORCE_EXIT all` command
   - Fire `KILL_SWITCH_TRIGGERED` event → relay → Telegram notification
4. Set `state.cooldown_until = time.time() + COOLDOWN_SECONDS` (default 3600s = 1 hour)
5. Log to `log.warning()`: "TRIGGERED: <reason>. Cooldown until <ts>"

### Cooldown Mechanism

During cooldown:
- Daemon skips re-checks; loop continues but `if state.in_cooldown: continue`
- Operator sees message: "Kill switch ACTIVE — X minutes remaining. Use /resume to restart."
- Any new threshold breaches are ignored until cooldown expires

### Recovery

User sends `/resume` command:
1. BotHandler checks: `if kill_switch_state.in_cooldown: reject with reason`
2. If not in cooldown: prompt inline confirm ("Clear kill switch and resume entries? Yes/No")
3. On Yes:
   - Write `RESUME_ENTRIES` command to each strategy's commands table
   - Relay fires "Kill switch cleared" notification
   - User sees "[OK] **All strategies: ENTRIES RESUMED**. Cooldown cleared."

### Equity Peak Seeding & Sanity Checks

- Peak equity is stored in NUI DB `strategies.equity_peak` and seeded atomically when strategy calls `report_equity()` (SDK responsibility)
- Grace window: `SEED_GRACE_S` (default 600s = 10 min) after peak is first seeded; drawdown check is skipped during grace so baseline can settle after config change
- Sanity check: If `current_equity` is within `INITIAL_SANITY_PCT` (default 10%) of strategy's declared `initial_equity`, skip drawdown check entirely (prevents false fires during race between config load and first report_equity)

---

## 9. Auto-Remediation

The auto-remediation engine evaluates events against eight rules. It is global-enable/disable-able via `/auto_off` command and is disabled by default (must be enabled via /auto_on).

### Rules

| Rule | Trigger | Action | Cooldown | Safety |
|------|---------|--------|----------|--------|
| **R1** | UNHEALTHY for 2+ consecutive checks | Restart container | 30 min per-container | Max 3 per hour global; skip if crash loop (restart_count ≥ 3); skip infra containers |
| **R2** | STALE_DATA > 30 min + updater healthy | Restart data-updater container | 60 min | Skip if already in cooldown for updater |
| **R3** | CONTAINER_MEM > 95% + no restarts in last hour | Restart container | 60 min | Skip crash-loop and infra containers |
| **R4** | Restart count ≥ 3 in 10 min | Log crash-loop alert (notify-only) | — | No action taken |
| **R5** | KILL_SWITCH_TRIGGERED event received | Notify operator (don't auto-recover) | — | Requires manual /resume confirmation |
| **R6** | CONTAINER_CPU > 90% for 3+ consecutive checks | Notify (sustained high CPU) | — | Suggests investigation; no auto-action |
| **R7** | All monitored strategy containers UNHEALTHY simultaneously | Notify (infrastructure issue suspected) | — | Suggests checking Docker/network |
| **R8** | OFFLINE > 5 min without ONLINE | Notify (container not recovering) | — | Suggests manual /restart command |

### State Tracking (Global)

```python
class RemediationState:
    last_action[container] → timestamp of last auto-action (per-container 30-60min cooldown)
    consecutive_unhealthy[container] → count of UNHEALTHY events in a row
    consecutive_high_cpu[container] → count of CONTAINER_CPU in a row
    offline_since[container] → timestamp of last OFFLINE event (cleared on ONLINE)
    global_actions → list of all auto-action timestamps in last hour (max 3 cap)
```

### Infra Blacklist

These containers are never auto-restarted:
- `nautilus-postgres`
- `nautilus-redis`
- `docker-socket-proxy`

### Enable/Disable

- Global state: `_enabled` flag (boolean, thread-protected)
- `/auto_off` → `set_enabled(False)` → all rules skipped
- `/auto_on` → `set_enabled(True)` → rules re-enabled
- Relay logs: "[auto_remediation] ENABLED" / "DISABLED"

---

## 10. Tests

### Coverage

- **test_bot_commands.py** (231 LOC, integration)
  - Manual mode: sends real Telegram commands, prints results
  - Automated mode (--auto): sends real messages to your chat, checks relay logs for processing evidence
  - Tests: /help, /status, /details, /positions, /pnl, /logs, /version, /health, /locks, /show_config, /profit, /performance, /daily, /weekly, /monthly, /stats, /balance, /kill_all (with confirm), /force_exit (with confirm), /mute, /unmute
  - Prerequisites: relay container running, relay-test-strategy container, token + chat ID configured
  - **Note**: Sends real messages to your Telegram chat during test window; skips destructive commands by default

- **test_relay_events.py** (292 LOC, integration)
  - Publishes 32 synthetic events to Redis channel `nautilus:events`
  - Waits 10s for relay to process each event via pg_subscriber
  - Parses relay container logs for "Sent <event_type>" evidence
  - Checks: ONLINE, OFFLINE, RESTART, TRADE_ENTRY, TRADE_EXIT, CIRCUIT_BREAKER, ERROR, WARNING, MARGIN_WARNING, KILL_SWITCH_TRIGGERED, STALE_DATA, CONTAINER_CPU, etc.
  - Prerequisites: relay + redis + relay-test-strategy containers, token configured
  - Report: PASS/FAIL per event type + summary

- **test_docker_ops.py** (368 LOC, unit)
  - Offline unit tests (no Docker, Telegram, DB required)
  - Tests: Container name regex validation (_SAFE_CONTAINER_NAME_RE), injection prevention, Docker socket wrapper, auto-remediation rule evaluation, rate-limiter cooldown logic, mute state transitions
  - Uses pytest-style assertions
  - Can run standalone: `python3 test_docker_ops.py [--auto]`

### Coverage Gaps

1. **No test for PG LISTEN/NOTIFY** — integration only; tested via relay + db in integration suite
2. **No test for Telegram button confirmations** — integration only
3. **No test for kill-switch threshold logic** — integration only
4. **No test for mute state persistence** — mute is in-memory only; no persistence to test
5. **No test for chat_id_store file I/O** — tested indirectly via /start command in bot_commands test
6. **No test for daily_summary** — tested manually; no automated test
7. **No test for emoji/HTML escaping edge cases** — formatter tested via integration events only

### How to Run

```bash
# Unit tests (offline, no Docker/Telegram required)
python3 ops/telegram-relay/tests/test_docker_ops.py

# Integration tests (require running containers)
python3 ops/telegram-relay/tests/test_bot_commands.py --auto
python3 ops/telegram-relay/tests/test_relay_events.py --auto
```

---

## 11. Hardcoded Paths / Personal References

**Critical for V3 port**: These paths are baked into V2 and will fail in V3 unless reconfigured.

### Paths (Relative to /home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/)

- `secrets/telegram_bot_token.secret` — Bot token file (line 17, compose file)
- `secrets/trading_ops_dsn.secret` — PG DSN file (line 19, compose)
- `secrets/pg_marketdata_dsn.secret` — Market data PG DSN (line 21, compose)
- `relay_state/` — Directory for chat_id persistence (line 39, compose + line 55, setup script)
- `relay_state/telegram_chat_id.secret` — Chat ID file (line 40 compose, line 61 setup script)
- `user_data/trades/` — Strategy trade DB directory (line 48, compose)
- `user_data/configs/` — Strategy config YAML directory (line 51, compose)
- `/app/db/nautilus_ui.sqlite` — NUI DB path (line 63 compose env, line 30 queries.py)
- `/app/db/binance_master_data.sqlite` — Legacy candles DB (line 32 queries.py, not used in modern relay)
- `/app/nui_data/nautilus_ui.sqlite` — NUI DB mounted from Docker volume (line 45 compose, line 63 env)
- `/app/trades/` — Strategy trades mount (line 48, compose)
- `/app/configs/` — Configs mount (line 51, compose)
- `/var/run/docker.sock` — Docker socket default (line 33 docker_listener.py)
- `/run/secrets/` — Docker Compose secret mount (standard, line 54-62 compose env)

### Personal/Test References (Must Become Configuration)

- **Chat ID**: Hard-coded assumption that ONE operator chat ID is used (stored in `/relay_state/telegram_chat_id.secret`)
  - V3 must support multi-user or enterprise scenarios (likely needs redesign to support multiple chat IDs or webhook)
- **Strategy aliases** (s6, s7): test strategy shorthand in bot_handler.py (lines 175-178)
  - V3 should use display names instead
- **Test secret paths** in test files:
  - `_TOKEN_PATH = "/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/secrets/telegram_bot_token.secret"` (test_bot_commands.py:40)
  - `_CHAT_ID_PATH = "/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/relay_state/telegram_chat_id.secret"` (test_bot_commands.py:41)
  - `_SECRET_PATH = "/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/secrets/redis_url.secret"` (test_relay_events.py:39)
  - These must become env vars or config-driven

### Default Values That Will Break in V3

- `NUI_DB_PATH` default `/app/db/nautilus_ui.sqlite` — V3 may use different path or PG-only
- `TRADES_DIR` default `/app/trades` — Trade table now lives in PG; this directory is legacy
- `DOCKER_SOCK` default `/var/run/docker.sock` — Assumes Docker socket is available; V3 may use different socket or API endpoint

---

## 12. V3 Port Implications

### New V3 Files That Must Be Created

1. **`telegram_relay.py`** — Rewrite of relay.py with V3 async/await patterns, if any differ
2. **`v3_adapter.py`** — Abstraction layer to map V2 event schema to V3 (if event types change)
3. **`config.py`** or **`settings.py`** — Centralized configuration management (replacing ad-hoc env vars)
4. **`v3_queries.py`** — Rewrite of queries.py to use V3 NUI DB schema (may be PG-only)
5. **`docker_proxy.py`** (optional) — Wrapper around docker socket-proxy to simplify Docker API calls
6. **`requirements.txt`** — Update to lock versions (currently: aiohttp, psycopg2-binary, PyYAML)

### New V3 Config / Secrets That Must Exist

- **Docker secrets**:
  - `telegram_bot_token` — unchanged
  - `trading_ops_dsn` — unchanged (PG for live events)
  - `pg_marketdata_dsn` — unchanged (PG for staleness check)
  - `pg_nui_dsn` (NEW) — if V3 NUI moves to dedicated PG instance

- **Environment variables** (consider consolidating into a single config file):
  - All current env vars (see Section 4)
  - NEW: `TELEGRAM_RELAY_ENABLED` (boolean) — allow relay to be disabled globally
  - NEW: `RELAY_METRICS_ENABLED` (boolean) — enable Prometheus metrics export
  - NEW: `RELAY_LOG_LEVEL` (string) — DEBUG, INFO, WARNING, ERROR (replace hardcoded logging.INFO)
  - REMOVE: `CANDLES_DB_PATH` (legacy, no longer used)

- **Persistent files**:
  - `relay_state/telegram_chat_id.secret` — unchanged (single operator assumption OK for V3 beta)
  - NEW: `relay_state/metrics.json` (optional) — for Prometheus scraper integration

### New V3 Docker-Compose Service

```yaml
services:
  telegram-relay:
    build:
      context: ./ops/telegram-relay
      dockerfile: Dockerfile.v3  # or just Dockerfile if rewritten
    image: nautilus/telegram-relay:v3
    container_name: telegram-relay
    restart: unless-stopped
    
    volumes:
      - ./relay_state:/relay_state:rw
      - ./user_data/configs:/app/configs:ro
      # NO more /app/trades mount — all data from PG
      # NO more /app/nui_data mount — NUI is PG
      - /var/run/docker.sock:/var/run/docker.sock:ro  # if using docker-socket-proxy; otherwise skip
    
    environment:
      # Existing vars (unchanged)
      TELEGRAM_BOT_TOKEN_FILE: /run/secrets/telegram_bot_token
      TRADING_OPS_DSN_FILE: /run/secrets/trading_ops_dsn
      PG_MARKETDATA_DSN_FILE: /run/secrets/pg_marketdata_dsn
      TELEGRAM_CHAT_ID_WRITE_PATH: /relay_state/telegram_chat_id.secret
      
      # NEW vars (V3-specific)
      PG_NUI_DSN_FILE: /run/secrets/pg_nui_dsn
      RELAY_LOG_LEVEL: INFO
      RELAY_METRICS_ENABLED: "true"
      RELAY_METRICS_PORT: "9090"  # Prometheus scrape endpoint (optional)
      
      # Optional: override defaults
      DOCKER_HOST: tcp://docker-socket-proxy:2375
      KILL_SWITCH_POLL_S: "60"
      DAILY_SUMMARY_HOUR_UTC: "9"
    
    secrets:
      - telegram_bot_token
      - trading_ops_dsn
      - pg_marketdata_dsn
      - pg_nui_dsn
    
    healthcheck:
      test: ["CMD", "python3", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:9090/health', timeout=5)"]
      interval: 5m
      start_period: 45s
      timeout: 10s
      retries: 3
    
    ports:
      - "9090:9090"  # Prometheus metrics (if enabled)
    
    networks:
      - nautilus-net
      - control-net
    
    deploy:
      resources:
        limits:
          cpus: "0.25"
          memory: 256M  # slightly increased for V3 features
    
    security_opt:
      - no-new-privileges:true
    
    cap_drop:
      - ALL
    
    logging:
      driver: json-file
      options:
        max-size: 10m
        max-file: 3
```

### DB Tables That Must Exist in V3 Schema (Before Relay Can Start)

#### PostgreSQL (trading_ops_dsn)

**Read**:
- `strategy_events(id, strategy_id, event_type, data, ts)` — subscribed via NOTIFY on `nautilus_events`

**Write**:
- `notification_log(strategy_id, event_type, payload, state, created_ts)` — relay writes delivery state
- `relay_metrics(event_type, count, last_sent_ts, ts)` (optional) — for metrics tracking

#### PostgreSQL (pg_marketdata_dsn)

**Read**:
- `candles(venue, timeframe, ts, ...)` — staleness poller queries MAX(ts) for 6h, 1h
- `candles_5m(venue, ts, ...)` — staleness poller queries MAX(ts)
- `market_caps(date, ...)` — staleness poller queries MAX(date)

#### PostgreSQL (pg_nui_dsn) — V3 NEW

**Read**:
- `strategies(id, display_name, mode, equity_peak, peak_seeded_at, initial_equity)` — for display names, equity
- `metadata(strategy_id, key, value)` — for margin data (account_margin_used, account_balance_total)
- `equity_snapshots(strategy_id, equity, ts)` — for daily summary
- `command_log(strategy_id, command, state, created_ts, ts)` — for audit trail

**Write**:
- `commands(strategy_id, command, payload, issued_at, status)` — relay writes operator commands
- `audit_log(source, actor, action, payload, result, ts)` — relay writes audit trail
- `command_log(...)` — relay writes durable command lifecycle

**Legacy (may still exist, but relay no longer reads)**:
- SQLite per-strategy trade files in `/app/trades/` — replaced by PG live_trades table

#### SQLite (NUI DB — Local, Not Recommended in V3)

If V3 keeps NUI as SQLite (not recommended):
- `strategies(id, display_name, mode, equity_peak, peak_seeded_at, initial_equity)`
- `metadata(strategy_id, key, value)` — margin data
- `commands(strategy_id, command, payload, issued_at, status)` — operator commands
- `audit_log(source, actor, action, payload, result, ts)`
- `command_log(strategy_id, command, params, source, actor, state, created_ts, sent_ts)`

---

### Inter-Service Dependencies

- **docker-socket-proxy** — V3 relay requires either direct Docker socket (`/var/run/docker.sock`) OR tcp://docker-socket-proxy:2375
  - If using proxy: add `DOCKER_HOST=tcp://docker-socket-proxy:2375` to environment
  - Proxy must allow-list: CONTAINERS, EVENTS, STATS, INSPECT, LOGS

- **PostgreSQL (trading_ops_dsn)** — LISTEN on `nautilus_events` channel
  - Must be running and reachable at startup or relay will log warning and skip pg_subscriber task
  - Connection string format: `postgresql://user:pass@host:port/dbname`

- **PostgreSQL (pg_marketdata_dsn)** — Staleness poller
  - Separate PG instance (may be same as above, but separate DSN var allows split architecture)
  - Must have `candles`, `candles_5m`, `market_caps` tables

- **PostgreSQL (pg_nui_dsn)** — V3 NEW: NUI data (strategies, metadata, commands)
  - May be same as trading_ops, but separate var allows flexibility
  - Must have `strategies`, `metadata`, `commands`, `audit_log`, `command_log` tables

- **Telegram Bot API** — Outbound HTTPS to api.telegram.org
  - Relay validates bot token on startup
  - Requires internet connectivity

---

### Estimated Effort

**Medium (M)**

**Rationale**:
- **No breaking architectural changes** — relay is fundamentally an event aggregator + alert dispatcher; core logic remains the same
- **PG-only simplification** — remove SQLite dual-read paths (queries.py `_trades_from_pg()` branch, legacy candles DB)
- **Config consolidation** — migrate 25+ env vars to a single config file (effort: 1-2 days)
- **Schema updates** — V3 NUI DB schema may differ; need to map V2 queries to V3 tables (effort: 2-3 days)
- **Async/await patterns** — relay already uses asyncio; minimal changes needed
- **Testing** — integration tests can be reused with updated mock fixtures (effort: 1-2 days)
- **Docker image** — minor Dockerfile updates for Python version, dependency versions (effort: 0.5 day)

**Effort breakdown**:
- Config system refactor: 2 days
- PG schema mapping + queries rewrite: 3 days
- Integration test update: 2 days
- Docker/deployment updates: 1 day
- Buffer for edge cases: 2 days
- **Total: ~10 days (1 sprint + 2 days)**

---

## Appendix: Event Schema (All 40+ Types)

See `event_schema.py` for TypedDict definitions. Summary:

| Event Type | Source | Producer | Format |
|------------|--------|----------|--------|
| ONLINE | Docker | docker_listener | {strategy_id, container, venue, [equity, open_positions, regime]} |
| OFFLINE | Docker | docker_listener | {strategy_id, container, venue, reason, exit_code} |
| RESTART | Docker | restart_poller | {strategy_id, container, restart_count} |
| UNHEALTHY | Docker | docker_listener | {strategy_id, container, health_status} |
| UNHEALTHY_RECOVERED | Docker | docker_listener | {strategy_id, container} |
| TRADE_ENTRY | PG | pg_subscriber | {strategy_id, sym, direction, price, stop, weight, regime} |
| TRADE_EXIT | PG | pg_subscriber | {strategy_id, sym, direction, entry_price, exit_price, pnl_pct, reason, hold_bars} |
| CIRCUIT_BREAKER | PG | pg_subscriber | {strategy_id, drawdown_pct, equity} |
| CIRCUIT_BREAKER_RECOVERED | PG | pg_subscriber | {strategy_id, equity} |
| MONTH_PLAN | PG | pg_subscriber | {strategy_id, month_key, regime, n_long, n_short, long_mult, short_mult} |
| MARGIN_WARNING | margin_poller | margin_poller | {strategy_id, margin_pct, margin_used, balance_total} |
| MARGIN_CRITICAL | margin_poller | margin_poller | {strategy_id, margin_pct, margin_used, balance_total} |
| MARGIN_RECOVERED | margin_poller | margin_poller | {strategy_id, margin_pct, margin_used, balance_total} |
| CONTAINER_CPU | stats_poller | stats_poller | {strategy_id, container, cpu_pct} |
| CONTAINER_CPU_RECOVERED | stats_poller | stats_poller | {strategy_id, container, cpu_pct} |
| CONTAINER_MEM | stats_poller | stats_poller | {strategy_id, container, mem_mb, mem_limit_mb, mem_pct} |
| CONTAINER_MEM_RECOVERED | stats_poller | stats_poller | {strategy_id, container, mem_mb, mem_limit_mb, mem_pct} |
| STALE_DATA | data_staleness_poller | data_staleness_poller | {strategy_id, db_type, age_hours, threshold_hours} |
| STALE_DATA_RECOVERED | data_staleness_poller | data_staleness_poller | {strategy_id, db_type} |
| KILL_SWITCH_TRIGGERED | kill_switch_daemon | kill_switch_daemon | {strategy_id, reason, cooldown_s} |
| DAILY_SUMMARY | daily_summary_task | daily_summary_task | {body (HTML formatted summary)} |
| ERROR | PG | pg_subscriber | {strategy_id, exc_type, detail} |
| WARNING | PG | pg_subscriber | {strategy_id, detail} |
| CALIBRATION_FAILED | PG | pg_subscriber | {strategy_id, month_key, n_retries} |
| RISK_STATE_CHANGE | PG | pg_subscriber | {strategy_id, old_state, new_state, reason} |
| REGIME_CHANGE | PG | pg_subscriber | {strategy_id, old_state, new_state, trigger} |
| SOFTWARE_SL_ARMED | PG | pg_subscriber | {strategy_id, sym, sl_price, side} |
| SOFTWARE_SL_TRIGGER | PG | pg_subscriber | {strategy_id, sym, trigger_price, sl_price} |
| MARGIN_INSUFFICIENT | PG | pg_subscriber | {strategy_id, sym, code} — Tier 1 |
| REDUCE_ONLY_REJECTED | PG | pg_subscriber | {strategy_id, sym, code} — Tier 1 |
| RISK_LIMIT_EXCEEDED | PG | pg_subscriber | {strategy_id, sym, code} — Tier 1 |
| MAX_OPEN_ORDERS | PG | pg_subscriber | {strategy_id, code} — Tier 1 |
| RATE_LIMIT_HIT | PG | pg_subscriber | {strategy_id, code} — Tier 2 |
| CLOCK_DRIFT | PG | pg_subscriber | {strategy_id, code} — Tier 2 |
| INSTRUMENT_FILTER | PG | pg_subscriber | {strategy_id, sym, code, summary} — Tier 2 |
| SYMBOL_DELISTED | PG | pg_subscriber | {strategy_id, sym, code} — Tier 2 |
| STOP_WOULD_TRIGGER | PG | pg_subscriber | {strategy_id, sym, code} — Tier 2 |
| UNABLE_TO_FILL | PG | pg_subscriber | {strategy_id, sym, code} — Tier 2 |
| INSTRUMENT_ALERT | PG | pg_subscriber | {strategy_id, instrument_id, action, is_trading, is_quoting, reason} |
| RECONCILIATION_ALERT | PG | pg_subscriber | {strategy_id, symbol, action_type, severity, direction, reason} |
| WS_HEALTH | PG | pg_subscriber | {strategy_id, component_id, component_type, status, severity, reconnecting_for_secs, reconnect_count_window} |

---

**End of Audit**

Total V2 relay codebase: 8993 LOC (main + tests)
Total event types: 40+
Total Telegram commands: 35+
Main task count: 10-12 concurrent asyncio tasks
External service dependencies: 4 (PG, Docker, Telegram, Redis for tests only)

V3 effort estimate: **Medium (10 days)**
