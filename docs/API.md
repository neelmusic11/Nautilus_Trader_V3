# NT-V3 REST API and SSE Reference

> **Base URL:** `http://localhost:8095` (or your reverse-proxy URL)  
> **Auth:** All `/api/v1/*` endpoints require `Authorization: Bearer <token>`  
> **Exceptions:** `/api/v1/ping`, `/api/v1/token/login`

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
    "last_heartbeat": "2026-04-24T18:00:00Z"
  }
]
```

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
{ "reason": "manual_exit" }
```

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
    "open_date": "2026-04-24T12:00:00Z",
    "strategy_id": "my_strategy-001"
  }
]
```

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
