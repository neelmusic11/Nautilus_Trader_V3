# NT-V3 REST API and SSE Reference

> **Base URL:** `http://localhost:8095` (or your reverse-proxy URL)  
> **Auth:** All `/api/v1/*` endpoints require `Authorization: Bearer <token>`  
> **Exceptions:** `/api/v1/ping`, `/api/v1/token/login`

> **Recent updates (3.1.0, 2026-04-27):** new endpoints —
> `POST /api/v1/reports/failed-entries/dismiss`,
> `GET /api/v1/logs?limit=N`. Updated shapes —
> `/api/v1/regime` is now live (state + multipliers + 12-cycle history),
> `/api/v1/strategies` and `/api/v1/portfolio` now include `caps` and
> `logic_summary`, `/api/v1/reports/failed-entries` adds `row_id` and only
> returns rows where `dismissed_at IS NULL`, `/api/v1/strategies/{sid}/profit`
> always returns `profit_today/7d/mtd` even with `trade_count=0`, and
> `/api/v1/admin/pg/backup` is wired end-to-end. `/forceexit` body uses
> Freqtrade-convention field names `tradeid` / `ordertype`. Full delta in
> [CHANGELOG.md §3.1.0](../CHANGELOG.md).

---

## Table of Contents

1. [Authentication](#1-authentication)
2. [System Endpoints](#2-system-endpoints)
3. [Strategy Endpoints](#3-strategy-endpoints)
4. [Trade Endpoints](#4-trade-endpoints)
5. [Portfolio Endpoints](#5-portfolio-endpoints)
6. [Admin Endpoints](#6-admin-endpoints)
7. [SSE Stream](#7-sse-stream)
8. [Common Response Shapes](#8-common-response-shapes)
9. [Aggregate Endpoints](#9-aggregate-endpoints)
10. [Regime Endpoint](#10-regime-endpoint)

---

## 1. Authentication

### Login

```
POST /api/v1/token/login
Content-Type: application/json
```

**Request:**
```json
{ "password": "your_dashboard_password" }
```

**Response 200:**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 900
}
```

**Response 403:**
```json
{ "detail": "Incorrect password" }
```

---

### Refresh token

```
POST /api/v1/token/refresh
Content-Type: application/json
```

**Request:**
```json
{ "refresh_token": "<refresh_token>" }
```

**Response 200:** Same shape as login.

---

## 2. System Endpoints

### Ping

```
GET /api/v1/ping
```

**Response 200:**
```json
{ "status": "ok", "version": "3.0.0" }
```

---

### Version

```
GET /api/v1/version
Authorization: Bearer <token>
```

**Response 200:**
```json
{
  "manager_version": "3.0.0",
  "nautilus_core_version": "1.224.0",
  "python": "3.12.3",
  "fastapi": "0.115.0"
}
```

---

### Debug: MessageBus diagnostics

```
GET /api/v1/debug/msgbus
Authorization: Bearer <token>
```

Returns internal message bus subscription counts and handler stats. Used for
debugging broker connectivity.

---

## 3. Strategy Endpoints

### List all strategies

```
GET /api/v1/strategies
Authorization: Bearer <token>
```

**Response 200:**
```json
[
  {
    "sid": "my_strategy-001",
    "name": "My Strategy",
    "state": "running",
    "open_trade_count": 3,
    "total_profit_usdt": 1204.55,
    "win_rate": 0.61,
    "last_heartbeat": "2026-04-24T18:00:00Z",
    "caps": {
      "cap_force_exit_all": true,
      "cap_pause_entries": true,
      "cap_reset_halt": true,
      "cap_modify_stop": false
    },
    "logic_summary": "Bidirectional NS4 with regime-aware sizing; …"
  }
]
```

`caps` (3.1.0+) — per-strategy capability flags. `cap_pause_entries` is
universal for runnable SDK-managed strategies and should be `true`; the
dashboard hides other optional action buttons whose corresponding flag is
`false`.

`logic_summary` (3.1.0+) — short algorithmic blurb sourced from
`metadata.logic_summary` or, if absent, the `db._STRATEGY_LOGIC_DEFAULTS`
catalogue.

---

### Get strategy detail

```
GET /api/v1/strategies/{sid}
Authorization: Bearer <token>
```

**Response 200:**
```json
{
  "sid": "my_strategy-001",
  "name": "My Strategy",
  "state": "running",
  "positions": [...],
  "config": { "stake_amount": 100, "max_open_trades": 5 },
  "metadata": { "regime": "bull_trend", "version": "1.2.0" }
}
```

---

### Strategy status

```
GET /api/v1/strategies/{sid}/status
Authorization: Bearer <token>
```

**Response 200:**
```json
{
  "state": "running",
  "circuit": "normal",
  "last_heartbeat": "2026-04-24T18:00:00Z",
  "heartbeat_stale": false
}
```

`circuit` values: `normal` | `armed` | `tripped`

---

### Strategy health

```
GET /api/v1/strategies/{sid}/health
Authorization: Bearer <token>
```

**Response 200:**
```json
{
  "heartbeat": "ok",
  "last_seen": "2026-04-24T18:00:00Z",
  "stale_seconds": 0,
  "open_orders": 2,
  "open_positions": 3,
  "pending_reconcile": 0
}
```

---

### Strategy configuration

```
GET /api/v1/strategies/{sid}/show_config
Authorization: Bearer <token>
```

Returns the full strategy config dict as stored by NautilusTrader.

---

### Strategy metadata

```
GET /api/v1/strategies/{sid}/metadata
Authorization: Bearer <token>

GET /api/v1/strategies/{sid}/metadata_schema
Authorization: Bearer <token>
```

---

### Strategy logs

```
GET /api/v1/strategies/{sid}/logs?lines=200
Authorization: Bearer <token>
```

---

### Start strategy

```
POST /api/v1/strategies/{sid}/start
Authorization: Bearer <token>
```

**Response 200:**
```json
{ "status": "queued", "action": "start" }
```

---

### Stop strategy

```
POST /api/v1/strategies/{sid}/stop
Authorization: Bearer <token>
```

---

### Force exit (all open trades)

```
POST /api/v1/strategies/{sid}/forceexit
Authorization: Bearer <token>
```

**Request (optional):**
```json
{ "tradeid": "all", "ordertype": "market", "reason": "manual_exit" }
```

> **Field naming (3.1.0):** the body uses Freqtrade-convention field names
> `tradeid` and `ordertype` (no underscores). Sending `trade_id` or
> `order_type` returns 400. Use `tradeid:"all"` to exit every open trade for
> the strategy, or `tradeid:"<trade_id>"` for a single trade.

---

### Reconcile

```
POST /api/v1/strategies/{sid}/reconcile
Authorization: Bearer <token>

POST /api/v1/strategies/{sid}/recon/adopt
Content-Type: application/json
{ "trade_id": "trade_abc123" }

POST /api/v1/strategies/{sid}/recon/accept
Content-Type: application/json
{ "trade_id": "trade_abc123" }
```

---

### Performance and analytics

| Endpoint | Description |
|----------|-------------|
| `GET /api/v1/strategies/{sid}/profit` | Overall profit summary |
| `GET /api/v1/strategies/{sid}/profit_all` | Profit including closed trades |
| `GET /api/v1/strategies/{sid}/stats` | Statistics (Sharpe, drawdown, …) |
| `GET /api/v1/strategies/{sid}/performance` | Extended performance metrics |
| `GET /api/v1/strategies/{sid}/daily` | Daily PnL series |
| `GET /api/v1/strategies/{sid}/weekly` | Weekly PnL series |
| `GET /api/v1/strategies/{sid}/monthly` | Monthly PnL series |
| `GET /api/v1/strategies/{sid}/equity` | Equity curve series |
| `GET /api/v1/strategies/{sid}/entries` | Entry signal breakdown |
| `GET /api/v1/strategies/{sid}/exits` | Exit reason breakdown |
| `GET /api/v1/strategies/{sid}/mix_tags` | Mix tag distribution |
| `GET /api/v1/strategies/{sid}/count` | Trade count stats |
| `GET /api/v1/strategies/{sid}/balance` | Account balance history |

---

## 4. Trade Endpoints

### List open trades

```
GET /api/v1/strategies/{sid}/trades
Authorization: Bearer <token>
```

**Response 200:**
```json
[
  {
    "trade_id": "trade_abc123",
    "pair": "BTC/USDT:USDT",
    "side": "long",
    "entry_price": 43200.0,
    "current_price": 44100.0,
    "amount": 0.023,
    "profit_usdt": 20.7,
    "profit_pct": 0.0208,
    "stop_price": 42000.0,
    "atr": 850.0,
    "liq_price": 38000.0,
    "notional_usd": 1014.3,
    "slice_pct": 0.247,
    "open_date": "2026-04-24T12:00:00Z",
    "strategy_id": "my_strategy-001"
  }
]
```

`stop_price` and `atr` (3.1.0+) — populated from `metadata.{SYM}_{dir}_sl/atr`
that strategies publish; the backend now merges these into the open-trades
response so per-leg SL · dist + ATR(14) columns render in the dashboard.

`notional_usd` and `slice_pct` (3.1.0+) — `|qty × LTP|` notional in USD and
its share of the strategy's `initial_equity`. Drives the Capital · slice
column (warns yellow > 50%).

---

### Get trade by ID

```
GET /api/v1/strategies/{sid}/trades/{trade_id}
Authorization: Bearer <token>
```

---

### Delete trade record

```
DELETE /api/v1/strategies/{sid}/trades/{trade_id}
Authorization: Bearer <token>
```

Removes the trade from the manager's local database. Does not affect NT OMS.

---

### Force exit single trade

```
POST /api/v1/strategies/{sid}/trades/{trade_id}/forceexit
Authorization: Bearer <token>
```

**Response 200:**
```json
{ "status": "queued", "action": "force_exit", "trade_id": "trade_abc123" }
```

---

### Modify stop loss

```
POST /api/v1/strategies/{sid}/trades/{trade_id}/modify_stop
Authorization: Bearer <token>
Content-Type: application/json
```

**Request:**
```json
{ "new_sl": 42500.0 }
```

**Response 200:**
```json
{ "status": "queued", "action": "modify_stop", "new_sl": 42500.0 }
```

---

### Reduce position

```
POST /api/v1/strategies/{sid}/trades/{trade_id}/reduce
Authorization: Bearer <token>
Content-Type: application/json
```

**Request:**
```json
{ "reduce_pct": 0.5 }
```

---

### Cancel open order on trade

```
DELETE /api/v1/strategies/{sid}/trades/{trade_id}/open-order
Authorization: Bearer <token>
```

---

### Reconcile closed trade

```
POST /api/v1/strategies/{sid}/trades/{trade_id}/reconcile_closed
Authorization: Bearer <token>
```

---

### Reload trade from database

```
POST /api/v1/strategies/{sid}/trades/{trade_id}/reload
Authorization: Bearer <token>
```

---

### Resubmit pending order

```
POST /api/v1/strategies/{sid}/orders/resubmit
Authorization: Bearer <token>
Content-Type: application/json
{ "trade_id": "trade_abc123" }
```

---

## 5. Portfolio Endpoints

### Portfolio summary

```
GET /api/v1/portfolio
Authorization: Bearer <token>
```

**Response 200:**
```json
{
  "total_value_usdt": 125400.0,
  "total_profit_usdt": 4200.0,
  "total_profit_pct": 0.0346,
  "win_rate": 0.62,
  "open_trades": 8,
  "strategies": 3
}
```

---

### Strategy comparison

```
GET /api/v1/comparison
Authorization: Bearer <token>
```

Returns side-by-side metrics for all registered strategies.

---

### Account report

```
GET /api/v1/reports/account
Authorization: Bearer <token>
```

---

### Failed entries report

```
GET /api/v1/reports/failed-entries
Authorization: Bearer <token>
```

**Response 200 (3.1.0+):**
```json
[
  {
    "row_id": 8421,
    "strategy": "my_strategy-001",
    "symbol": "BTC/USDT:USDT",
    "reason": "insufficient_margin",
    "ts": "2026-04-26T14:23:00Z",
    "qty": 0.023,
    "price": 43200.0
  }
]
```

`row_id` (3.1.0+) — primary key into `order_events`; required for the
dismiss endpoint below.

The response **only includes rows where `dismissed_at IS NULL`** so once a
row is dismissed it stops being returned.

The backend translates NT actor names → manager `strategy` sid via
`metadata.nt_strategy_id` so RETRY/MODIFY actions hit the correct
`/forceexit` / `/strategies/{sid}/...` routes. Pre-3.1.0 these would 404.

---

### Dismiss failed entries (3.1.0+)

```
POST /api/v1/reports/failed-entries/dismiss
Authorization: Bearer <token>
Content-Type: application/json
```

Server-side durable dismissal — replaces the per-browser localStorage
dismissal that didn't survive page reloads or cross-browser sessions.
Sets `order_events.dismissed_at = now()` for matching rows.

Three body shapes accepted (mutually exclusive):

```json
{ "row_ids": [8421, 8422, 8423] }
```
```json
{ "strategy": "my_strategy-001", "symbol": "BTC/USDT:USDT" }
```
```json
{ "all": true }
```

**Response 200:**
```json
{ "dismissed": 3 }
```

The dashboard "Skip" buttons send `{"row_ids":[...]}`; the "Clear queue"
button sends `{"all":true}`.

---

## 6. Admin Endpoints

### Admin health

```
GET /api/v1/admin/health
Authorization: Bearer <token>
```

**Response 200:**
```json
{
  "manager": "healthy",
  "postgres": "healthy",
  "postgres_latency_ms": 1.4,
  "sse_clients": 2,
  "strategies_registered": 3,
  "strategies_heartbeat_ok": 3,
  "uptime_s": 86412
}
```

---

### Command metrics

```
GET /api/v1/admin/command_metrics
Authorization: Bearer <token>
```

Returns per-action command counts, success rates, and latency percentiles.

---

### SSE stream metrics

```
GET /api/v1/admin/upnl_stream_metrics
Authorization: Bearer <token>
```

Returns upnl_tick count, flush interval, buffer depth.

---

### Container list and management

```
GET  /api/v1/admin/containers
POST /api/v1/admin/container/{name}/restart
POST /api/v1/admin/container/{name}/stop
Authorization: Bearer <token>
```

---

### Container logs

```
GET /api/v1/admin/container-logs?name={container}&lines=200
Authorization: Bearer <token>
```

---

### Session info

```
GET /api/v1/admin/session
Authorization: Bearer <token>
```

---

### NUI metadata

```
GET  /api/v1/admin/nui_metadata
POST /api/v1/admin/nui_metadata/{key}
Authorization: Bearer <token>
```

---

### Data feeds status

```
GET /api/v1/admin/datafeeds
Authorization: Bearer <token>
```

---

### SSE clients

```
GET /api/v1/admin/sse_clients
Authorization: Bearer <token>
```

---

### Postgres subscribers

```
GET /api/v1/admin/pg_subscribers
Authorization: Bearer <token>
```

---

### System stats

```
GET /api/v1/admin/system-stats
Authorization: Bearer <token>
```

**Response 200:**
```json
{
  "cpu_pct": 12.4,
  "mem_pct": 48.2,
  "mem_used_gb": 7.7,
  "disk_pct": 34.1,
  "disk_free_gb": 198.3,
  "load_1m": 0.42,
  "load_5m": 0.38,
  "uptime_s": 86412
}
```

---

### Database stats

```
GET /api/v1/admin/db-stats
Authorization: Bearer <token>
```

---

### Postgres operations

```
POST /api/v1/admin/pg/vacuum
POST /api/v1/admin/pg/backup
POST /api/v1/admin/pg/migrate
Authorization: Bearer <token>
```

**`POST /api/v1/admin/pg/backup` (3.1.0 — wired end-to-end):**

```json
{ "ok": true, "path": "/backups/manual_20260427_034512.dump", "size": 482931620 }
```

Uses `pg_dump --format=custom --compress=6` against the live DB. Writes
into the manager container's `/backups/` (host bind-mount
`./backups/` → manager `:/backups:rw`). The host-side
`scripts/pg-backup.sh` driver consumes this endpoint and rotates the
result into `./backups/{hourly,daily,weekly}/`. The manager image now
ships `postgresql-client-16` matching the PG server major version.

---

### Heartbeat management

```
POST /api/v1/admin/heartbeats/clear
Authorization: Bearer <token>
```

---

### Global reconcile

```
POST /api/v1/admin/reconcile
Authorization: Bearer <token>
```

---

### Kill switch reset

```
POST /api/v1/admin/kill_switch/reset
Authorization: Bearer <token>
Content-Type: application/json
{ "sid": "my_strategy-001" }
```

---

### Manager restart

```
POST /api/v1/admin/manager/restart
Authorization: Bearer <token>
```

---

### Archived logs

```
GET /api/v1/admin/logs/archive
Authorization: Bearer <token>
```

---

### Orphan trades

```
GET /api/v1/admin/orphans
Authorization: Bearer <token>
```

**Response 200:**
```json
[
  {
    "trade_id": "trade_xyz789",
    "pair": "ETH/USDT:USDT",
    "side": "long",
    "amount": 0.5,
    "entry_price": 2800.0,
    "open_date": "2026-04-20T09:00:00Z",
    "status": "open",
    "marked_closed": false
  }
]
```

---

```
POST /api/v1/admin/orphans/mark-closed
Authorization: Bearer <token>
Content-Type: application/json
{ "trade_id": "trade_xyz789" }
```

---

```
POST /api/v1/admin/orphans/purge
Authorization: Bearer <token>
Content-Type: application/json
{ "trade_id": "trade_xyz789", "confirm": true }
```

`confirm: true` is required; omitting it returns 422.

---

## 7. SSE Stream

```
GET /api/v1/events
Authorization: Bearer <token>
```

Returns `text/event-stream`. Connect with `EventSource` or any SSE client.

### Wire format

```
data: {"type":"upnl_tick","sid":"my_strategy-001","upnl_usdt":120.4,...}

data: {"type":"heartbeat","sid":"my_strategy-001","ts":"2026-04-24T18:00:00Z"}

data: {"type":"command_result","action":"force_exit","status":"success","trade_id":"trade_abc123"}
```

### Event types and payloads

| `type` | Key fields | Notes |
|--------|-----------|-------|
| `upnl_tick` | `sid`, `upnl_usdt`, `positions[]` | Coalesced to 250 ms |
| `heartbeat` | `sid`, `ts`, `state`, `never_received` | 30 s per strategy |
| `risk_state_change` | `sid`, `circuit`, `reason` | `circuit`: `normal`/`armed`/`tripped` |
| `strategy_state` | `sid`, `state` | NT state string |
| `order_fill` | `sid`, `trade_id`, `fill_price`, `fill_qty`, `side` | |
| `command_result` | `action`, `status`, `msg`, `trade_id` | `status`: `success`/`rejected`/`error` |
| `stats_calculated` | `sid` | Triggers REST refetch |
| `venue_positions_snapshot` | `sid`, `positions[]` | Triggers full reload |
| `regime_update` | `sid`, `regime`, `confidence` | |
| `alert` | `sid`, `level`, `msg` | `level`: `info`/`warn`/`critical` |
| `OPERATOR_COMMAND` | `command`, `actor`, `outcome`, `ts` | 3.1.0+; emitted by `nui_audit_log` NOTIFY trigger on `cmd_executed:*` rows. Picked up by telegram-relay; broadcast to operator chat. |

### Python example

```python
import requests
import json

headers = {"Authorization": "Bearer " + token}
with requests.get("http://localhost:8095/api/v1/events",
                  headers=headers, stream=True) as r:
    for line in r.iter_lines():
        if line and line.startswith(b"data:"):
            event = json.loads(line[5:])
            print(event["type"], event.get("sid"))
```

---

## 8. Common Response Shapes

### Error response

All error responses follow:

```json
{
  "detail": "Human-readable error message"
}
```

| Status | When |
|--------|------|
| 400 | Bad request body |
| 401 | Missing or expired token |
| 403 | Wrong password |
| 404 | Resource not found (strategy, trade) |
| 409 | Conflict (e.g., strategy already running) |
| 422 | Validation error (missing required field) |
| 503 | Postgres unavailable |

### Queued command response

All command endpoints return:

```json
{ "status": "queued", "action": "<action_name>", "trade_id": "<optional>" }
```

The actual result arrives asynchronously on the SSE stream as a
`command_result` event.

### Datetime format

All timestamps are **ISO 8601 UTC**: `"2026-04-24T18:00:00Z"`

### Monetary values

All monetary values are in **USDT** (or the configured quote currency) unless
the field name specifies otherwise (e.g., `profit_btc`).

---

## 9. Aggregate Endpoints

### Live logs aggregate (3.1.0+)

```
GET /api/v1/logs?limit=200
Authorization: Bearer <token>
```

Aggregate seed for the dashboard's Live Logs panel — returns the most
recent N rows from the strategy/manager log unionized so the panel has
historical context on first paint and after page navigation.

**Response 200:**
```json
[
  {
    "id": 41203,
    "strategy_id": "my_strategy-001",
    "ts": "2026-04-27T03:14:22Z",
    "level": "INFO",
    "message": "Order placed: BTC/USDT:USDT long 0.023 @ 43200"
  }
]
```

`limit` defaults to 200 if omitted; capped at 1000.

The dashboard's `_normalizeLogRow` helper translates this PG row shape
into the renderer's `{t, lv, strat, msg}` shape used by the live SSE
feed — same payload for the seed and the stream so the panel never sees
shape drift.

---

## 10. Regime Endpoint

### Live BTC regime (3.1.0+)

```
GET /api/v1/regime
Authorization: Bearer <token>
```

Replaces hardcoded zeros that previously rendered an empty BTC Regime
panel. Reads live state from `regime_log` and computes ATR-rank percentile
from `candles_1d` (Wilder-14 over the trailing 100 days).

**Response 200:**
```json
{
  "state": "bull_trend",
  "longMult": 1.0,
  "shortMult": 0.0,
  "atr_rank_pct": 0.42,
  "history": [
    { "cycle": 1,  "state": "bull_trend",     "longMult": 1.0, "shortMult": 0.0 },
    { "cycle": 2,  "state": "neutral",        "longMult": 0.5, "shortMult": 0.5 },
    { "cycle": 3,  "state": "bear_trend",     "longMult": 0.0, "shortMult": 1.0 },
    "..."
  ]
}
```

`history[]` is the last 12 regime cycles in oldest→newest order.

`atr_rank_pct` is the percentile rank of today's Wilder-14 ATR within
the trailing 100-day distribution — feeds the regime panel's volatility
indicator.
