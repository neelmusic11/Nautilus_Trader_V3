# NT-V3 Architecture

> **Audience:** engineers who need to understand how the pieces fit together —
> before adding features, debugging production incidents, or evaluating the
> system for integration.

---

## Table of Contents

1. [System Context](#1-system-context)
2. [Component Map](#2-component-map)
3. [Data Flows](#3-data-flows)
4. [Persistence Model](#4-persistence-model)
5. [Frontend Architecture](#5-frontend-architecture)
6. [Build Pipeline](#6-build-pipeline)
7. [Trust Zones and Security Boundary](#7-trust-zones-and-security-boundary)
8. [Failure Modes and Resilience](#8-failure-modes-and-resilience)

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
┌────────────────────────────────┐   ┌──────────────────────────────┐
│  PostgreSQL 16                 │   │  NautilusTrader Strategy(ies) │
│                                │   │                               │
│  21 init migrations            │   │  nui_bridge_actor.py          │
│  NOTIFY channels:              │◄──│   ↑ subscribes to NT msgbus   │
│   upnl_update                  │   │   ↓ pg_notify() on events     │
│   risk_state_change            │   │                               │
│   heartbeat                    │   │  Runs in same Docker network  │
│   command_result               │   │  OR on host network           │
│   …12 more channels            │   │                               │
└────────────────────────────────┘   └──────────────────────────────┘
```

The strategy process **owns** NautilusTrader. The manager is a read-heavy
observer that issues commands only when the operator clicks a button.

---

## 2. Component Map

### Repository layout

```
NT-V3/
├── nui/
│   ├── manager/              ← FastAPI application (Python 3.12)
│   │   ├── manager.py        ← 4 000-line monolith: routes, auth, SSE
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
├── strategy_actor/
│   └── shared/               ← 22 shared Python modules
│       ├── nui_bridge_actor.py  ← THE integration point
│       └── …
│
├── nautilus_core/            ← Vendored NautilusTrader 1.224.0
│   ├── nautilus_trader/
│   ├── pyproject.toml
│   └── VERSION
│
├── postgres/
│   └── init/                 ← 21 numbered SQL migration scripts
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
| `<strategy>` | User-supplied | NautilusTrader + bridge actor |

Strategy containers are **not** defined in NT-V3's `docker-compose.yml`. They
run independently (or in their own compose file) and connect to the same
`postgres` instance via the `nautilus_net` Docker network.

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

```
Operator clicks "Force Exit" in browser
  │
NTBus.forceExit(sid, tradeId)
  │  POST /api/v1/strategies/{sid}/forceexit
  ▼
manager.py  route handler
  │  auth check (JWT Bearer)
  │  validate body
  ▼
commands.dispatch("force_exit", sid, payload)
  │  pg_notify("manager_command", {action:"force_exit", …})
  ▼
PostgreSQL NOTIFY
  │
nui_bridge_actor._on_manager_command()
  │  routes by action → actor.submit_order_list() / cancel_order()
  ▼
NautilusTrader OMS
  │
command_result NOTIFY  (success | reject | error)
  ▼
upnl_stream → SSE "command_result" event
  ▼
Browser toast notification
```

Round-trip latency on localhost: typically **< 50 ms**. The manager does
**not** block on the command result — it returns `{"status":"queued"}` and the
result arrives asynchronously via SSE.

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

### 4.1 PostgreSQL (operational data — NautilusTrader owns this)

The strategy process writes to Postgres via the standard NautilusTrader cache
backend. NT-V3's manager only **reads** from Postgres (plus issuing NOTIFY
commands). The manager never writes to strategy tables.

Key tables (owned by NautilusTrader schema):

| Table | Owner | Description |
|-------|-------|-------------|
| `nautilus_orders` | NT core | All orders, all states |
| `nautilus_trades` | NT core | Executed fills |
| `nautilus_positions` | NT core | Current positions |
| `nautilus_instruments` | NT core | Instrument definitions |
| `strategies` | NT-V3 init | Strategy registry |
| `nui_strategy_metadata` | NT-V3 | UI-level key/value metadata |
| `nui_heartbeats` | NT-V3 | Actor heartbeat log |
| `nui_command_log` | NT-V3 | Command audit trail |
| `nui_risk_state` | NT-V3 | Per-strategy risk circuit state |

The 21 init scripts in `postgres/init/` create the NT-V3 tables and set up
NOTIFY triggers. They are idempotent (`CREATE TABLE IF NOT EXISTS`).

### 4.2 SQLite WAL (manager-local state)

The manager maintains a local SQLite database (`nui_manager.db`, WAL mode) for
state that is not stored in Postgres:

| Table | Description |
|-------|-------------|
| `sessions` | Active JWT refresh tokens |
| `ui_state` | Per-user dashboard preferences |
| `command_results` | Short-term command result cache |

SQLite is single-writer; WAL mode allows concurrent reads without blocking.

### 4.3 Secrets (file-based)

All secrets live in `secrets/*.secret` files, mounted into the manager
container as Docker secrets (or plain volume mounts in dev):

```
secrets/
  nautilus_ui_password.secret   ← bcrypt hash of dashboard password
  jwt_secret.secret             ← 256-bit random JWT signing key
  postgres_password.secret      ← PG superuser password
  telegram_token.secret         ← optional Telegram bot token
```

Secrets are never baked into images. The manager reads them at startup from
`/run/secrets/` (Docker) or `secrets/` (bare-metal fallback).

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
                    ↓ Docker network (nautilus_net)
┌─────────────────────────────────────────────────────────────────┐
│  TRUSTED ZONE  (internal Docker network — not exposed)          │
│                                                                 │
│   PostgreSQL :5432  (no external port binding in prod)          │
│   Strategy containers  (inbound: none; outbound: exchange APIs) │
└─────────────────────────────────────────────────────────────────┘
```

**Critical rules:**
- Postgres port `5432` must **not** be bound to `0.0.0.0` in production.
  It should only be reachable on `nautilus_net`.
- The manager's `8095` port should be firewalled and accessed only through
  the reverse proxy.
- JWT secrets rotate by replacing `secrets/jwt_secret.secret` and
  restarting the manager (all sessions invalidated).

---

## 8. Failure Modes and Resilience

### 8.1 Postgres goes down

| Component | Behavior |
|-----------|----------|
| Manager REST endpoints | 503 with `{"error":"db_unavailable"}` |
| SSE stream | keeps open; no new events until PG recovers |
| PG LISTEN thread | reconnects with exponential backoff (max 30 s) |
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

---

## Cross-references

| Topic | Document |
|-------|----------|
| First-time setup | [QUICKSTART.md](QUICKSTART.md) |
| Production deploy + TLS | [DEPLOYMENT.md](DEPLOYMENT.md) |
| Day-2 ops + runbooks | [OPERATIONS.md](OPERATIONS.md) |
| REST + SSE reference | [API.md](API.md) |
| Python SDK usage | [SDK_INTEGRATION.md](SDK_INTEGRATION.md) |
| Debugging | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| Nautilus core internals | [NAUTILUS_CORE.md](NAUTILUS_CORE.md) |
