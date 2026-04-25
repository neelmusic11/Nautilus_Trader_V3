# V2 Health Monitor + Binance Data Updater + Redis — Audit for V3 Port

## Section A — Health Monitor

### A.1 Purpose & Architecture

The health-monitor is a standalone watchdog service that:
- Monitors 8 production containers every 30 seconds (via Docker socket)
- Detects: container crashes, unhealthy status, restart loops, and stale PG data
- Sends Telegram alerts on failures and recoveries
- Publishes PG data freshness checks (6h/1h/5m candles) with 1-hour cooldown per alert
- Runs as an unprivileged user (uid 1000) with read-only Docker socket access

**Key execution model**: Single-threaded loop with blocking `time.sleep()`. No async, no Redis. All alerting is Telegram-only (HTTP POST to Telegram API).

### A.2 File-by-File Inventory

| File | Purpose | Lines | Critical Content |
|------|---------|-------|------------------|
| `health_monitor.py` | Main watchdog process | 334 | Container state checks, PG freshness queries, Telegram sender, heartbeat file |
| `Dockerfile` | Python 3.12 slim image | 17 | Installs docker + requests, non-root user (uid 1000), no secrets mounting |
| `docker-compose.yml` | Service definition | 121 | Mounts `/var/run/docker.sock:ro`, 3 networks, secrets, healthcheck via heartbeat file |

### A.3 External Integrations

**Docker Socket (PRIVILEGED EXCEPTION)**
- Mount: `/var/run/docker.sock:ro` (read-only inspection only)
- What's queried: container.status, container.health, RestartCount, StartedAt
- Blast radius: If compromised, attacker can enumerate all container secrets from env vars (mitigated by strategy containers using Docker secrets, not env vars)

**PostgreSQL (Container exec)**
- Method: `docker exec nautilus-postgres sh -c 'psql -U $(cat /run/secrets/pg_user) -d nautilus ...'`
- Queries: `SELECT MAX(ts) FROM candles WHERE venue='BINANCE' AND timeframe IN ('6h','1h')`
- Queries: `SELECT MAX(ts) FROM candles_5m WHERE venue='BINANCE'`
- Network: via `nautilus-net`

**Telegram API (HTTP POST)**
- Endpoint: `https://api.telegram.org/bot{TOKEN}/sendMessage`
- Payload: JSON with HTML parse_mode
- Timeout: 10 seconds
- Rate limit: None (single message per alert, not high frequency)

### A.4 Configuration Surface

**Secrets (mounted from Docker secrets)**
- `TELEGRAM_BOT_TOKEN` → `/run/secrets/telegram_bot_token`
- `TELEGRAM_CHAT_ID` → `/run/secrets/telegram_chat_id`

**Environment variables**
- `CHECK_INTERVAL_SECS` (default: "30") — polling frequency
- `POSTGRES_CONTAINER_NAME` (default: "nautilus-postgres") — for exec commands
- `POSTGRES_DB_NAME` (default: "nautilus") — PG database name

**Hardcoded paths/constants**
- `/tmp/health_monitor_alive` — heartbeat file (Docker HEALTHCHECK reads it)
- Container list: `STRATEGY_CONTAINERS` (8 containers hardcoded: 3 strategy demos, nautilus-manager, telegram-relay, at-binance-data-updater, nautilus-postgres, nautilus-redis)
- `UNHEALTHY_THRESHOLD = 2` — allow 2 consecutive unhealthy checks before alert
- `_STALE_ALERT_COOLDOWN_SECS = 3600` — 1-hour between repeat stale-data alerts

### A.5 Health Checks Performed

**Container State Checks (every 30 seconds)**

1. **Not running** — if `status != "running"` → CRITICAL, alert after 2 consecutive failures, recovery message on next success
2. **Unhealthy healthcheck** — if `health == "unhealthy"` → CRITICAL, alert after 2 consecutive failures
3. **Restart loop detection** — if `RestartCount` increased → CRITICAL (3+ restarts) or HIGH (1-2). Includes `docker logs --tail 30` and Runbook RB-01 in alert
4. **Container not found** — `docker.errors.NotFound` → CRITICAL after 2 consecutive

**PG Data Freshness Checks (every 10 minutes = 20 × 30s cycles)**

5. **6h candles staleness** — boundary-based (2-hour grace window). CRITICAL, 1h cooldown
6. **1h candles staleness** — `now - max_ts > 4 hours` → HIGH, 1h cooldown
7. **5m candles staleness** — `now - max_ts > 4 hours` → HIGH, 1h cooldown

### A.6 Alerts Emitted

**Channel**: Telegram only (HTTP POST to bot API)

Alert types:
- Container restart: `🚨 CRITICAL [HH:MM UTC]\n<b>{container}</b> restarted (+1, total=5)...`
- Container down: `🚨 CRITICAL [HH:MM UTC]\n<b>{container}</b> is <b>exited</b>...`
- Container unhealthy: `🚨 CRITICAL [HH:MM UTC]\n<b>{container}</b> healthcheck UNHEALTHY × 3...`
- Container recovered: `✅ <b>{container}</b> recovered (now healthy).` (severity INFO)
- PG staleness: `⚠️ HIGH [HH:MM UTC]\nPG marketdata stale...`
- PG freshness check failure: `🚨 CRITICAL [HH:MM UTC]\nPG freshness query failed...`

**Format**: HTML with emoji severity prefixes; UTC timestamps.

### A.7 Hardcoded Paths / Personal References

| Path | Context | Impact |
|------|---------|--------|
| `/var/run/docker.sock` | Docker socket | Docker-only; works in any Docker environment |
| `/tmp/health_monitor_alive` | Heartbeat file | OK for ephemeral tmp; writeable by uid 1000 |
| `/run/secrets/telegram_bot_token` | Secret mount | Standard Docker Compose pattern |
| `/run/secrets/telegram_chat_id` | Secret mount | Standard Docker Compose pattern |
| `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/user_data/db` | SQLite mount (deprecated) | DEPRECATED — drop entirely in V3 port |

Container names in `STRATEGY_CONTAINERS` are **hardcoded V2 names** (`nautilus-postgres`, `nautilus-manager`, etc.). For V3 port these must be parameterized to V3 names (`nt-v3-postgres`, `nt-v3-manager`, …).

### A.8 V3 Port Implications

**Files to create**:
1. `NT-V3/ops/health-monitor/health_monitor.py` — copy verbatim with container name list updated
2. `NT-V3/ops/health-monitor/Dockerfile` — copy verbatim
3. `NT-V3/ops/health-monitor/docker-compose.yml` — update container names if V3 naming differs; reference V3 secrets

**Secrets needed**: `telegram_bot_token`, `telegram_chat_id`

**PG schema required**: `candles`, `candles_5m` tables with `venue`, `symbol`, `timeframe`, `ts` columns

**Effort**: **LOW** (~2-3 hours including parameterization for shippability)

---

## Section B — Binance Data Updater

### B.1 Purpose & Architecture

Scheduled data-refresh service:
- Fetches Binance spot + futures OHLCV candles (1h, 5m, 6h, 15m, 1d timeframes)
- Fetches Binance funding rates (8-hour intervals, USDT USDM perps)
- Fetches market cap snapshots from CoinMarketCap and CoinGecko (optional)
- Writes all data to PostgreSQL (DBV3 canonical; SQLite is non-authoritative)
- Runs on a strict UTC-based schedule via bash loop (no cron daemon)

**Key execution model**: Long-running bash loop that sleeps until scheduled times. Health signaling via `/tmp/data_updater_health` timestamp file. Critical steps `exit 1` to trigger Docker restart on failure.

### B.2 File-by-File Inventory

| File | Purpose | LOC | Critical Content |
|------|---------|-----|------------------|
| `Dockerfile` | Python 3.12 slim + gcc/g++ | 50 | Builds from project root; non-root user (uid 1000); HEALTHCHECK |
| `docker-compose.yml` | Service definition | 84 | tmpfs for CMC cache; depends_on postgres+redis |
| `scripts/binance_data_refresh_loop.sh` | Main orchestrator | 254 | Bash loop; UTC sleep calcs; `_run_critical()` for fail-fast |
| `scripts/fetch_data.py` | Unified CLI | ~100 | Wraps binance_fetcher.py + pg_sync.py; subcommands: candles, funding, mcap |
| `scripts/binance_fetcher.py` | Direct REST API client | ~200 | stdlib urllib only; rate-limited |
| `scripts/pg_sync.py` | PG insertion helper | ~80 | Reads PG DSN from secrets; psycopg2 |
| `requirements.txt` | Python deps | 14 | pandas, numpy, requests, redis (kept for Phase 8), psycopg2-binary |

### B.3 External Integrations

**Binance REST API (public, no auth)**
- Futures: `https://fapi.binance.com/fapi/v1/{klines,fundingRate,exchangeInfo}`
- Spot: `https://api.binance.com/api/v3/{klines,exchangeInfo}`
- Rate limit: 0.12s/candle, 0.15s/funding sleep
- Retry: 3 attempts with exponential backoff (3s, 6s, 12s)

**CoinMarketCap (optional)**: `https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest` — failure does not exit(1)

**CoinGecko (optional)**: `https://api.coingecko.com/api/v3/...` — failure does not exit(1)

**PostgreSQL (DBV3)**
- DSN: `/run/secrets/pg_strategy_dsn` and `/run/secrets/pg_marketdata_dsn`
- Tables written: `candles`, `candles_5m`, `funding_rates`, `market_caps`
- Upsert: DELETE stale rows in window, then INSERT (fail-fast if PG down)

**Redis** (currently unused; kept for future Phase 8)

### B.4 Configuration Surface

**Secrets**: `cmc_api_key` (opt), `cg_api_key` (opt), `redis_url` (unused), `pg_strategy_dsn` (req), `pg_marketdata_dsn` (req)

**Hardcoded UTC schedule**:
```
00:05  CMC market caps (optional)
00:30  CoinGecko market caps (optional)
01:00  Funding rates (critical)
01:10  1h futures candles (critical)
01:15  5m spot candles (critical)
01:30  6h futures candles (critical)
03:10/15, 06:10/15/30, 09:10/15, 12:10/15/30, 15:10/15, 18:10/15/30, 21:10/15
```

Max data staleness: 6.5h (health monitor threshold: 7h grace).

**Hardcoded paths**:
- `/app/logs/` — bind-mounted; `dbv3_binance_refresh_YYYY-MM-DD.log`
- `/tmp/data_updater_health` — Docker HEALTHCHECK timestamp
- `/app/data/marketcap/` — tmpfs CMC CSV cache
- `/app/db/` — unused mount point (remove in V3)

### B.5 Update Frequency & Schedule

- **Daily**: CMC (00:05), CoinGecko (00:30), funding rates (01:00)
- **4×/day**: 6h futures candles (01:30, 06:30, 12:30, 18:30 — aligned to 6h bar boundaries)
- **8×/day**: 1h futures (every 3h at :10), 5m spot (every 3h at :15)
- **Catchup logic**: First cycle catches up if scheduled time already passed

### B.6 Failure Handling

- Critical steps: exit(1) → Docker restart
- Optional steps: log warning, continue
- Health: `/tmp/data_updater_health` timestamp; Docker HEALTHCHECK file age < 6h
- Connection failures: retries 3× with exponential backoff

### B.7 Hardcoded Paths / Personal References

| Path | Context | V3 Impact |
|------|---------|-----------|
| `/app/logs/` | Bind mount | OK — standard container |
| `/app/db/` | (Unused) | Remove mount in V3 |
| `/app/data/marketcap/` | Ephemeral CMC cache | OK — tmpfs |
| `/tmp/data_updater_health` | Health timestamp | OK |
| `/run/secrets/{cmc_api_key,cg_api_key,pg_strategy_dsn,pg_marketdata_dsn}` | Secret mounts | OK |
| `/run/secrets/redis_url` | Unused | Drop in V3 |

### B.8 V3 Port Implications

**Files to create** (parameterized for shippability):
1. `NT-V3/ops/binance-data-updater/Dockerfile`
2. `NT-V3/ops/binance-data-updater/docker-compose.yml`
3. Scripts: `fetch_data.py`, `binance_fetcher.py`, `pg_sync.py`, `fetch_daily_mcap.py`, `fetch_daily_mcap_cg.py`, `fetch_live_mcap_cmc.py`, `pg_backfill.py`
4. Orchestrator: `NT-V3/ops/scripts/binance_data_refresh_loop.sh`
5. `NT-V3/ops/binance-data-updater/requirements.txt`

**Secrets required**: `pg_marketdata_dsn`, `pg_strategy_dsn` (req); `cmc_api_key`, `cg_api_key` (opt)

**PG schema required**: `candles`, `candles_5m`, `funding_rates`, `market_caps` (all in V3 schema already per `10_marketdata_schema.sql`)

**Effort**: **MEDIUM** (~4-5 hours including path parameterization)

---

## Section C — Redis Service

### C.1 Purpose in V2

**Redis serves NO ACTIVE PURPOSE in V2 as of 2026-04-25.**

**History**:
- Past: Event publishing channel (TRADE_ENTRY, TRADE_EXIT, lifecycle events)
- Current: Replaced by PostgreSQL NOTIFY in Q1 2026
  - `redis_subscriber.py` → replaced by `pg_subscriber.py` (LISTEN on `nautilus_events` channel)
  - `redis_events.py` → deprecated; not imported by active strategies

**Active Redis usage in codebase** (via grep):
1. Test mocks only (`_NoopRedis()` in 3 test files)
2. Archived/deprecated code (`redis_events.py` in `user_data/strategies/archived/`)
3. `_probe_redis()` health probe in manager — returns "not configured" unless Phase 8 enabled (currently disabled)
4. `requirements.txt` keeps `redis>=5.0.0` "for future Phase 8 data-freshness pub/sub"

**No active production code depends on Redis.**

### C.2 Configuration

```yaml
image: redis:7-alpine
requirepass: <secret>
maxmemory: 256mb
maxmemory-policy: allkeys-lru
save: ""           # RDB disabled
appendonly: no     # AOF disabled
port: 127.0.0.1:6379
```

### C.3 Is it actually needed in V3?

**Recommendation: DO NOT PORT REDIS TO V3 (at least not now)**

Justification:
1. Zero active dependencies (all NOTIFY-based)
2. Phase 8 feature is deferred
3. Extra operational burden (256MB, secret, monitoring) for unused service

**Action**: Remove Redis from V3 bootstrap; keep `redis>=5.0.0` in requirements.txt as commented-out future dep.

### C.4 V3 Port Implications

Do not port. Remove from:
- system docker-compose
- secrets setup scripts (no `redis_password`, `redis_url`)
- binance-data-updater `depends_on` (drop redis dependency line)
- archive `ops/redis/` directory (don't delete; mark for Phase 8 reactivation)

**Effort**: **TRIVIAL** (~30 minutes of cleanup)

---

## Section D — Cross-Service Dependencies

### Boot Order & Health Gating

```
1. PostgreSQL (nt-v3-postgres)
   └─ no deps; healthcheck pg_isready

2. Manager (nt-v3-manager)
   └─ depends_on postgres:service_healthy
   └─ healthcheck curl http://localhost:8095/api/v1/ping

3. Binance Data Updater
   └─ depends_on postgres:service_healthy
   └─ healthcheck /tmp/data_updater_health < 6h old

4. Health Monitor
   └─ depends_on manager:service_healthy + data-updater:service_started
   └─ healthcheck /tmp/health_monitor_alive < 90s old

5. Telegram Relay
   └─ depends_on postgres:service_healthy
   └─ healthcheck pg LISTEN connection alive

6. Strategies (per-deployment compose)
   └─ depends_on postgres:service_healthy
   └─ healthcheck strategy heartbeat in PG
```

### Dependency Graph

```
PostgreSQL (sole dependency)
  ↑
  ├─ Manager ────→ frontend SPA + SSE
  ├─ Data Updater → fills candles/funding tables
  ├─ Telegram Relay → consumes nautilus_events LISTEN
  ├─ Strategies ─→ read candles/funding, write trades
  └─ Health Monitor → observers all above
```

### Health Gating Summary

| Service | Critical | Failure impact |
|---------|---|----------------|
| PostgreSQL | YES | TOTAL FAILURE — all services blocked |
| Manager | YES | Dashboard down; commands not processed |
| Data Updater | YES | Strategies have stale data (4h+ → alerts) |
| Telegram Relay | NO | No alerts sent (operators blind) |
| Health Monitor | NO | No external observability |
| Redis | — | NOT PORTED |

---

## Summary of Changes for V3 Port

| Component | Action | Effort | Risk |
|-----------|--------|--------|------|
| Health Monitor | Copy + parameterize container names | LOW (2-3h) | LOW |
| Binance Data Updater | Copy + parameterize paths/DSNs | MEDIUM (4-5h) | LOW |
| Redis | DO NOT PORT | TRIVIAL (30m cleanup) | LOW |

**Total V3 migration effort for these 3 components: ~7-9 hours.**
