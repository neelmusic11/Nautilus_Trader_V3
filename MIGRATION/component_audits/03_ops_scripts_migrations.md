# V2 Ops Scripts + Backfill Migrations + System Compose — Audit for V3 Port

## Executive Summary

V2 has a mature, battle-tested operational layer built around:
- 15 shell/Python scripts managing container lifecycle, monitoring, and migrations
- 2 data backfill migrations (C2: market data, C3: trading state) with idempotent design
- 6 schema rollback SQL scripts for safe reversions
- A 7-service docker-compose system with TimescaleDB, Redis, NautilusUI, and monitoring
- Hard-wired paths and UIDs that must become configuration in V3

**Key risk:** Many scripts reference `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/` directly. These MUST be made configurable for real-world deployments.

---

## Section A — Operational Shell Scripts

### 1. system_start.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/system_start.sh`

**Purpose:** Thin wrapper around ops/system.docker-compose.yml. Creates Docker networks and bind-mount volumes before `docker compose up`. Enforces secret file permissions (600 on files, 700 on directory) on every invocation.

**Invoked when:** Manual startup; called by start_stack.sh

**What it does (step by step):**
1. Enforces permissions: .env (600), secrets/ (700), secrets/*.secret (600), relay_state/telegram_chat_id.secret (600)
2. Creates networks: nautilus-net, control-net, admin-net, strategy-net (idempotent; `docker network create ... || true`)
3. Creates bind-mount volume nautilus_pg_data → ops/postgresql/data (creates host dir first)
4. Creates bind-mount volume nautilus_ui_nautilus_data → nautilus_ui/db (creates host dir first)
5. Calls `docker compose -f $COMPOSE up -d` (or variant: --build, down, logs)

**Dependencies:**
- Docker socket (docker network create, docker volume create, docker compose)
- Writable directories: ops/postgresql/{data,backups/wal}, nautilus_ui/db

**Hardcoded paths:**
- `NT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"` → repo root
- `COMPOSE="$NT/ops/system.docker-compose.yml"`
- `$NT/.env`, `$NT/secrets`, `$NT/relay_state`, `$NT/ops/postgresql/data`, `$NT/nautilus_ui/db`

**Return code:** 0 on success; 1 if docker commands fail

---

### 2. start_stack.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/start_stack.sh`

**Purpose:** Legacy wrapper that orchestrates full stack startup: system_start.sh then strategy_start.sh.

**Invoked when:** User runs `bash ops/scripts/start_stack.sh [--build|--stop]`

**What it does:**
1. Calls `system_start.sh $@`
2. If mode != --stop and mode != --stop-all, calls `strategy_start.sh $@`

**Dependencies:** system_start.sh, strategy_start.sh

**Hardcoded paths:**
- `DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"` → scripts/ dir
- Derives strategy_start.sh from same directory

---

### 3. strategy_start.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/strategy_start.sh`

**Purpose:** Manages strategy container lifecycle (start/stop/rebuild). Uses a static STRATEGIES array to define which strategies are deployed.

**Invoked when:** Manual startup; called by start_stack.sh; can be invoked directly with filters like `bash strategy_start.sh S6 --build`

**What it does (step by step):**
1. Parses args: --build, --stop, SX (filter by strategy key)
2. If --build: `docker build -t nautilus-runner:latest -f Dockerfile.nautilus $NT`
3. If --stop: iterates STRATEGIES array, calls `docker compose -f {compose} down` for each
4. Otherwise (start): iterates STRATEGIES array, calls `docker compose -f {compose} up -d --force-recreate` for each
5. Prints status: `docker ps --filter name=...`

**STRATEGIES array (current active):**
```
S6|user_data/docker/deployments/at_v11_ho_binance_demo.docker-compose.yml|AdaptiveTrend V11 HO (futures demo)
S1|user_data/docker/deployments/s1_vd_binance_nt.docker-compose.yml|VisionDonchian V1 (futures demo)
S11|user_data/docker/deployments/ns4dca_ctl_binance_nt.docker-compose.yml|ns4dca CTL (spot demo)
```

(S7 FundingCarry P1 is standby/commented out)

**Dependencies:**
- Docker, docker compose
- user_data/docker/Dockerfile.nautilus
- compose files in user_data/docker/deployments/

**Hardcoded paths:**
- `NT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"`
- STRATEGIES array contains relative compose paths

---

### 4. start_dev_stack.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/start_dev_stack.sh`

**Purpose:** Start/stop/rebuild the DEVELOPMENT stack. All dev containers use :dev image tags and connect to NautilusUI at port 8095. Does NOT start a separate data-updater to avoid container-name conflicts (strategies read from the SAME user_data/db/ that prod at-binance-data-updater writes to).

**Invoked when:** Manual dev startup; not part of standard production flow

**What it does (step by step):**
1. Parses args: --stop, --build, --nui-only, --strategies-only
2. If --stop: stops all dev containers (all deploy compose files + dev NUI)
3. If --build: rebuilds strategy-runner:dev, fra-cnc-p1-runner:dev, dev NUI via docker build
4. If !strat-only: starts dev NautilusUI, waits 5s
5. If !nui-only: iterates deploy_dir/*.docker-compose.yml, calls `docker compose -f {f} up -d`
6. Prints status

**Dependencies:**
- nautilus_ui_dev/docker-compose.yml (dev NUI)
- user_data/docker/deployments/dev/*.docker-compose.yml (strategy composes)
- Dockerfiles for strategy images

**Hardcoded paths:**
- `REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"`
- `NUI_COMPOSE="$REPO/nautilus_ui_dev/docker-compose.yml"`
- `DEPLOY_DIR="$REPO/user_data/docker/deployments/dev"`

---

### 5. binance_data_refresh_loop.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/binance_data_refresh_loop.sh`

**Purpose:** 24-hour UTC scheduled loop that fetches market data from Binance via fetch_data.py and writes to PostgreSQL (PG-canonical, not SQLite). Runs inside the at-binance-data-updater container; writes /tmp/data_updater_health every step for liveness checks.

**Invoked when:** Containerized long-running daemon; Docker restart restarts if exit code != 0

**What it does (step by step):**
1. Loads optional CMC/CoinGecko API keys from Docker secrets
2. Enters infinite while loop
3. On FIRST_CYCLE: calculates sleep duration to next scheduled time (grace period: if time passed <10 min ago, run now)
4. On subsequent cycles: uses _sleep_until_next_utc() to wait exactly 24h until next occurrence
5. For each scheduled time (22 per day):
   - If CRITICAL: runs python3 script; exits non-zero if it fails (Docker will restart container)
   - If OPTIONAL: runs python3 script; logs warn if it fails but continues
6. After each step: writes timestamp to /tmp/data_updater_health
7. Logs to /app/logs/dbv3_binance_refresh_YYYY-MM-DD.log

**Schedule (UTC, all critical except CMC/CoinGecko):**
```
00:05  CMC market caps (optional)
00:30  CoinGecko market caps (optional)
01:00  Funding rates
01:10  1h futures candles
01:15  5m spot candles (last 30 days)
01:30  6h futures candles
03:10, 03:15, 03:30  (repeat 1h, 5m, 6h)
06:10, 06:15, 06:30  (repeat)
09:10, 09:15        (no 6h slot)
12:10, 12:15, 12:30 (repeat)
15:10, 15:15        (no 6h slot)
18:10, 18:15, 18:30 (repeat)
21:10, 21:15        (no 6h slot)
```

**Dependencies:**
- Docker secrets: cmc_api_key (optional), cg_api_key (optional)
- scripts/fetch_data.py, scripts/fetch_daily_mcap.py, scripts/fetch_daily_mcap_cg.py
- PostgreSQL connectivity (via PG_MARKETDATA_DSN or connection string in scripts)
- Writable /app/logs directory

**Hardcoded paths:**
- `LOG_DIR="/app/logs"`
- Secrets mounted at `/run/secrets/{cmc_api_key,cg_api_key}`

**Health mechanism:**
- Writes `/tmp/data_updater_health` as current unix timestamp
- If a CRITICAL step fails, script exits(1), Docker restarts container (self-healing)

---

### 6. setup_secrets.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/setup_secrets.sh`

**Purpose:** Interactive credential setup. Prompts for API keys, writes them as Docker secret files (chmod 600, owner-read only). Not environment variables — Docker secrets are more secure.

**Invoked when:** Manual one-time setup (before any container that uses API keys starts)

**What it does (step by step):**
1. Prints banner with secrets directory
2. For each secret (cmc_api_key, cg_api_key):
   - Prints label + hint
   - Reads value with read -r -s (silent input)
   - If empty: skips
   - If provided: writes to {SECRETS_DIR}/{name}.secret, chmod 600
3. Lists all files in $SECRETS_DIR
4. Prints next steps

**Dependencies:**
- Interactive stdin (must run on terminal)

**Hardcoded paths:**
- `DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"`
- `SECRETS_DIR="$DIR/secrets"` (relative to script, so maps to repo/secrets/)

**Return code:** 0 (ignores empty inputs)

---

### 7. verify_strategy_liveness.py
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/verify_strategy_liveness.py`

**Purpose:** Post-deploy liveness gate for NautilusUI strategies. Polls SQLite DB until heartbeat advances, health status is not 'offline', and optionally market-data freshness is acceptable.

**Invoked when:** In deployment pipeline after strategy container starts; waits for proof-of-life before proceeding

**What it does (step by step):**
1. Parses args: --db (NautilusUI SQLite path), --strategy-id, --timeout, --interval, --require-data
2. Opens SQLite connection to NautilusUI DB (timeout=30s)
3. Loop until deadline (timeout or auto-derived from cadence):
   - Queries `SELECT * FROM strategies WHERE id=?`
   - If row missing: sleeps, continues (strategy not registered yet)
   - If row exists: calls _derive_strategy_health(row) (from nautilus_ui/manager module)
   - Checks:
     * health['display_status'] != 'offline'
     * last_heartbeat > initial_heartbeat (heartbeat_advanced)
     * (if --require-data) health['data_stale'] is False AND data_timestamp advanced
   - If all pass: prints "[PASS] ..." and returns 0
   - If timeout: prints "[FAIL] ..." and returns 1
4. Logs "[WAIT]" status and timestamps every poll interval

**Dependencies:**
- SQLite3 (Python module)
- nautilus_ui/manager/_derive_strategy_health() function (imported at runtime)
- Readable NautilusUI SQLite DB file

**Hardcoded paths:**
- `ROOT = Path(__file__).resolve().parents[2]` (repo root)
- `MANAGER_DIR = ROOT / "nautilus_ui" / "manager"`

**Return code:** 0 on success, 1 on timeout or offline status

---

### 8. watchdog.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/watchdog.sh`

**Purpose:** Monitor all expected containers; log failures to watchdog_failures.log. Intended to run every 5 minutes via cron.

**Invoked when:** Cron job: `*/5 * * * * bash .../watchdog.sh >> .../watchdog.log 2>&1`

**What it does (step by step):**
1. Defines EXPECTED array (9 containers):
   - nautilus-manager, telegram-relay, at-binance-data-updater
   - at-v11-ho-binance-demo, s1-vd-binance-demo, ns4dca-ctl-binance-demo
   - health-monitor, nautilus-postgres, nautilus-redis
2. For each container:
   - Queries `docker inspect --format='{{.State.Status}}'` (running vs not_found vs exited)
   - Queries `docker inspect --format='{{.State.Health.Status}}'` (healthy, unhealthy, none)
   - If status != "running" OR health = "unhealthy": logs to watchdog_failures.log with timestamp
3. Prints heartbeat line (OK or count of failures)

**Dependencies:**
- Docker daemon
- Writable log directory

**Hardcoded paths:**
- `NAUTILUS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"`
- `FAIL_LOG="$NAUTILUS_ROOT/logs/watchdog_failures.log"` (NOTE: references /logs not /user_data/logs — potential inconsistency)

**Return code:** 0 always (no exit on failures; just logs)

---

### 9. c4_daily_health.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/c4_daily_health.sh`

**Purpose:** DBA monitoring report. Shows table inventory, row counts (live_trades by strategy), dual-write errors, marketdata table counts, container health.

**Invoked when:** Manual run; could be scheduled daily

**What it does (step by step):**
1. Hardcodes `REPO=/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration`
2. Reads PG_USER from secrets/pg_user.secret
3. Prints header with timestamp
4. Queries nautilus DB for table inventory (name, size)
5. Queries live_trades: GROUP BY strategy_id, status; shows counts and latest entry_time_ns
6. Checks strategy container logs (last 24h) for "[C4].*failed" error count
7. Compares SQLite vs PG row counts for at_v11_ho_binance, at_v11_binance
8. Queries marketdata tables: candles, candles_5m, funding_rates, market_caps (all in nautilus DB)
9. Queries `docker inspect --format=...` for all major containers (status + health)
10. Prints results

**Dependencies:**
- docker exec nautilus-postgres psql
- Readable SQLite files
- Python3 (for sqlite3 module)

**Hardcoded paths:**
- `REPO=/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration` (CRITICAL: non-parameterized)
- Assumes secrets/pg_user.secret readable

**Return code:** 0 (reports only; no failures)

---

### 10. check_network.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/check_network.sh`

**Purpose:** Verify all containers are on correct trust-zone networks (three-network model: strategy-net, control-net, admin-net). No container should remain on legacy nautilus-net or default bridge.

**Invoked when:** Manual audit; could run post-deployment

**What it does (step by step):**
1. Hardcoded container list
2. For each container: queries `docker inspect` JSON, extracts NetworkSettings.Networks keys
3. Prints container → networks list
4. Checks port bindings: should all be 127.0.0.1 (not 0.0.0.0)

**Dependencies:**
- Docker daemon

**Hardcoded paths:** Container names only

**Return code:** 0 (reports only)

---

### 11. security_audit.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/security_audit.sh`

**Purpose:** Comprehensive security posture check. Validates non-root user, read-only rootfs, cap_drop=ALL, no-new-privileges, no plaintext secrets in env, port bindings to 127.0.0.1 only, file permissions.

**Invoked when:** Manual pre/post-deployment audit

**What it does (step by step):**
1. For each container (hardcoded list):
   - Checks Config.User is non-root (strategy, monitor, nautilusui, relay, 1000, 1001)
   - Checks HostConfig.ReadonlyRootfs = True
   - Checks HostConfig.CapDrop contains ALL
   - Checks HostConfig.SecurityOpt contains no-new-privileges
   - Checks no plaintext API_KEY in Config.Env (keys must be /run/secrets/ references or empty)
2. Checks trust-zone networks exist (strategy-net, control-net, admin-net)
3. Warns if legacy nautilus-net still exists
4. Checks all port bindings are 127.0.0.1 (no 0.0.0.0)
5. Checks file permissions: .env=600, secrets/=700, secrets/*.secret=600
6. Prints PASS/FAIL summary; exits non-zero if failures found

**Dependencies:**
- docker inspect, docker ps, docker network inspect
- stat (for file perms)
- Python3 (for JSON parsing)

**Hardcoded paths:**
- `NT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"` (repo root)

**Return code:** 1 if failures found, 0 if all pass

---

### 12. emergency_restart.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/emergency_restart.sh`

**Purpose:** Graceful restart: sends SIGTERM to target container (30s grace for position flush) then full stack restart.

**Invoked when:** Manual intervention when a strategy needs restart

**What it does (step by step):**
1. Reads optional container name from arg (default: at-v11-ho-binance-demo)
2. Calls `docker stop --time=30 $TARGET` (30s for flush)
3. Sleeps 3s
4. Calls `bash start_stack.sh` (full stack restart)

**Dependencies:**
- docker stop
- start_stack.sh

**Hardcoded paths:**
- `NAUTILUS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"`

---

### 13. sync_base.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/sync_base.sh`

**Purpose:** Rebuild strategy-runner:latest image after any Deployment_Engine/ changes. Used in Freqtrade-style architecture where the shared image IS the framework.

**Invoked when:** Manual run after Deployment_Engine/ edits

**What it does (step by step):**
1. Parses args: --restart (optional)
2. Builds `docker build -t strategy-runner:latest -f $NT/user_data/docker/Dockerfile $NT`
3. If --restart: iterates all deploy compose files, calls `docker compose -f {f} up -d --force-recreate` for each
4. Prints confirmation

**Dependencies:**
- docker build, docker compose
- user_data/docker/Dockerfile

**Hardcoded paths:**
- `NT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"`

---

### 14. backup.sh (PostgreSQL)
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/postgresql/backup.sh`

**Purpose:** Daily full backup of nautilus PostgreSQL database via pg_dump → gzip. Keeps last 7 days only.

**Invoked when:** Cron job daily @ 03:00 UTC

**What it does (step by step):**
1. Sets BACKUP_DIR, DATE (YYYYMMDD_HHMMSS)
2. Reads PG_USER from secrets/pg_user.secret
3. Calls `docker exec nautilus-postgres pg_dump -U $PG_USER nautilus | gzip > $BACKUP_FILE`
4. Logs file size
5. Deletes all *.sql.gz files older than 7 days with `find ... -mtime +7 -delete`

**Dependencies:**
- docker exec, pg_dump, gzip
- Writable /backups directory

**Hardcoded paths:**
- `BACKUP_DIR="/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/postgresql/backups"` (CRITICAL: non-parameterized)
- `SECRETS_DIR="/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/secrets"`

**Return code:** 0 on success, 1 if pg_dump fails

---

### 15. cron_wrapper.sh
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/cron_wrapper.sh`

**Purpose:** Utility for capturing cron job failures. Runs a command, appends stdout+stderr to job log, and if non-zero exit, logs failure to FAIL_LOG.

**Invoked when:** Prefix for cron commands; e.g., `cron_wrapper.sh /path/to/output.log python3 script.py --arg value`

**What it does (step by step):**
1. Derives FAIL_LOG from script location: ops/scripts/../../user_data/logs/cron_failures.log
2. Validates args: requires >= 2 (log_file and command)
3. Ensures log directories exist with mkdir -p
4. Runs `"$@" >> "$OUT_LOG" 2>&1; RC=$?`
5. If RC != 0: appends `timestamp FAIL [exit=$RC]: $*` to FAIL_LOG and stdout
6. Exits with RC

**Dependencies:**
- Writable log directories

**Hardcoded paths:**
- `FAIL_LOG="${SCRIPT_DIR}/../../user_data/logs/cron_failures.log"`

---

## Cron / Scheduling Expectations

**Expected cron entries on host machine:**

```bash
# Every 5 minutes: container health monitoring
*/5 * * * * bash /home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/scripts/watchdog.sh >> /home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/user_data/logs/watchdog.log 2>&1

# Daily @ 03:00 UTC: PostgreSQL backup
0 3 * * * bash /home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/postgresql/backup.sh >> /home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/user_data/logs/pg_backup.log 2>&1
```

**Inside container (binance_data_refresh_loop.sh):**
- Runs 24-hour internal schedule (22 data fetch operations per UTC day)
- No cron needed; container restart restarts the loop

---

## Section B — Backfill / Migration Scripts

### C2_backfill_market_data.py
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/migrations/C2_backfill_market_data.py`

**Purpose:** DBA C2: Migrate all market data rows from binance_master_data.sqlite → PostgreSQL marketdata database. One-time operation after system initialization.

**When to run:** After PostgreSQL is initialized and all tables are created via init/*.sql scripts. Before any live strategies query marketdata.

**Source data:**
- user_data/db/binance_master_data.sqlite (SQLite3)
- Tables: candles (~1,958,911 rows), funding_rates (~2,052,056 rows), market_caps (~134,499 rows)

**Target tables:**
- PostgreSQL database: (assumes "marketdata" or "nautilus" — code connects to both)
- Tables: candles, funding_rates, market_caps

**Idempotency:** All inserts use `ON CONFLICT DO NOTHING`, making re-runs safe.

**Risk if rerun:**
- No data loss; duplicates are skipped
- May re-migrate already-inserted rows (safe but slow)
- Can be run with --dry-run flag to preview without committing

**How it works (step by step):**
1. Opens SQLite connection to binance_master_data.sqlite
2. Opens PG connection to marketdata database (reads creds from secrets/)
3. For each table (candles, funding_rates, market_caps):
   - SELECT COUNT(*) total rows
   - Chunks by 5000 rows (OFFSET/LIMIT on id)
   - Converts ts_ns (nanoseconds int) → TIMESTAMPTZ via `datetime.fromtimestamp(ts_ns / 1e9, tz=timezone.utc)`
   - INSERT multiple rows per batch
   - Logs progress every 50,000 rows (rate, ETA)
4. Updates dba_migration_log in nautilus database: checkpoint='C2', status='complete', rows_migrated=count
5. Closes connections

**Dependencies:**
- psycopg2 (Python PostgreSQL driver)
- sqlite3 (standard library)
- secrets/pg_user.secret, secrets/pg_password.secret
- PostgreSQL running, tables created

**Hardcoded paths:**
- `REPO_ROOT = Path(__file__).resolve().parent.parent.parent` (repo root)
- `SQLITE_DB = REPO_ROOT / "user_data" / "db" / "binance_master_data.sqlite"`
- `SECRETS_DIR = REPO_ROOT / "secrets"`
- Assumes localhost:5432 PostgreSQL

**Return code:** 0 on success, 1 if SQLite not found or errors

---

### C3_backfill_trading_state.py
**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/migrations/C3_backfill_trading_state.py`

**Purpose:** DBA C3: Migrate per-strategy trading state from individual trades/*.sqlite files → PostgreSQL trading_ops database.

**When to run:** After C2 completes and trading_ops tables are created. Preserves 6 historical Bybit trades for archival.

**Source data:**
- user_data/trades/{strategy}_trades.sqlite (per-strategy SQLite3 files)
- at_v11_binance_trades.sqlite (schema only, 0 rows)
- at_v11_ho_binance_trades.sqlite (schema only, 0 rows)
- at_v11_bybit_trades.sqlite (schema only, 0 rows)
- at_v11_ho_bybit_trades.sqlite (6 historical rows, venue=bybit)

**Target tables:**
- PostgreSQL database: trading_ops
- Tables: live_trades, order_attempts

**Idempotency:** All inserts use `ON CONFLICT DO NOTHING`, making re-runs safe.

**Risk if rerun:**
- No data loss; skips duplicates
- 6 Bybit rows are preserved (matched by ON CONFLICT)

**How it works (step by step):**
1. Opens PG connection to trading_ops database
2. Iterates STRATEGY_MAP (filename → strategy_id mapping)
3. For each strategy SQLite file:
   - Opens SQLite connection
   - Queries live_trades: reads 24 columns (strategy_version, month_key, symbol, ..., peak_price, last_bar_ts)
   - Queries order_attempts: reads 13 columns (symbol, side, state, ...)
   - Prepends strategy_id to each row
   - INSERT multiple rows with ON CONFLICT DO NOTHING
   - Commits transaction
4. Updates dba_migration_log in nautilus database: checkpoint='C3', status='complete'
5. Closes connections

**Dependencies:**
- psycopg2, sqlite3
- secrets/pg_user.secret, secrets/pg_password.secret
- PostgreSQL running, tables created
- user_data/trades/ directory (may be empty)

**Hardcoded paths:**
- `REPO_ROOT = Path(__file__).resolve().parent.parent.parent`
- `TRADES_DIR = REPO_ROOT / "user_data" / "trades"`
- `SECRETS_DIR = REPO_ROOT / "secrets"`

**Return code:** 0 on success, 1 if errors

---

## Section C — Schema Rollback Scripts

All rollback scripts are SQL-only (no Python) and drop tables/functions that were introduced by their corresponding forward migrations. All include warnings: "Run only after confirming no live strategy/manager process depends on it."

| Rollback File | Size | Forward Migration | Drops | Dependencies |
|---|---|---|---|---|
| 17_order_events.rollback.sql | 198 bytes | 17_order_events.sql | order_events table | DBA C4 |
| 18_funding_adjustments.rollback.sql | 226 bytes | 18_funding_adjustments.sql | funding_adjustments table | DBA C4 |
| 20_sprint6_component_state_and_quotes.rollback.sql | 376 bytes | 20_sprint6_component_state_and_quotes.sql | portfolio_stats, instrument_status_log, quote_snapshots, component_state_log | Sprint 6 monitoring |
| 21_sprint7_schema.rollback.sql | 917 bytes | 21_sprint7_schema.sql | 2 triggers, 2 functions, 12 event/monitoring/backtest tables | Sprint 7 event system |
| 22_reconciliation_log.rollback.sql | 472 bytes | 22_reconciliation_log.sql | reconciliation_log table, drop recon_ts & recon_status columns from live_trades | AL-P1-RECON-002 |
| 23_strategy_events_permissions.rollback.sql | 403 bytes | 23_strategy_events_permissions.sql | REVOKE strategy_user privileges (default + existing) | Permission hardening |

**Usage:** All are applied via `psql -f rollback/X.rollback.sql` or docker exec inside PostgreSQL container.

---

## Section D — V2 system.docker-compose.yml — Full Service Inventory

**File path:** `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/system.docker-compose.yml`

**Networks (all external: true, created by system_start.sh):**
- nautilus-net: shared network (legacy; migration in progress)
- control-net: NautilusUI + relay + monitoring
- admin-net: PostgreSQL, Redis, and admin tools
- strategy-net: strategy containers only (new trust-zone model)

**Volumes (all external: true, created by system_start.sh):**
- pg_data (name: nautilus_pg_data) → bind to ops/postgresql/data
- nautilus_ui_data (name: nautilus_ui_nautilus_data) → bind to nautilus_ui/db

**Secrets (11 total, all mounted at /run/secrets/ inside container, never as env vars):**

| Secret | Source File | Used By | Type |
|--------|-------------|---------|------|
| pg_user | secrets/pg_user.secret | postgres, NUI, health-monitor, backup script | username |
| pg_password | secrets/pg_password.secret | postgres, NUI, health-monitor | password |
| redis_password | secrets/redis_password.secret | redis, (relay) | password |
| redis_url | secrets/redis_url.secret | at-binance-data-updater, telegram-relay | URL with auth |
| pg_dsn | secrets/pg_dsn.secret | NUI | PostgreSQL connection string |
| pg_strategy_dsn | secrets/pg_strategy_dsn.secret | at-binance-data-updater | PostgreSQL connection string |
| pg_marketdata_dsn | secrets/pg_marketdata_dsn.secret | at-binance-data-updater, telegram-relay | PostgreSQL connection string |
| nautilus_ui_password | secrets/nautilus_ui_password.secret | NUI | password |
| nautilus_ui_secret | secrets/nautilus_ui_secret.secret | NUI | key material |
| telegram_bot_token | secrets/telegram_bot_token.secret | NUI, health-monitor, telegram-relay | API token |
| telegram_chat_id | secrets/telegram_chat_id.secret (or relay_state/) | NUI, health-monitor | user ID |
| cmc_api_key | ops/binance-data-updater/secrets/cmc_api_key.secret | at-binance-data-updater | API key |
| cg_api_key | ops/binance-data-updater/secrets/cg_api_key.secret | at-binance-data-updater | API key |

### Services Details

#### 1. nautilus-postgres
- **Image:** timescale/timescaledb:latest-pg16
- **Container name:** nautilus-postgres
- **Restart policy:** unless-stopped
- **Networks:** nautilus-net, admin-net
- **Volumes:**
  - pg_data:/var/lib/postgresql/data (persist DB)
  - ./postgresql/init:/docker-entrypoint-initdb.d:ro (init scripts)
  - /backups:/backups (WAL archive target)
- **Ports:** 127.0.0.1:5432:5432 (loopback only)
- **Environment:**
  - POSTGRES_DB=nautilus
  - POSTGRES_USER_FILE=/run/secrets/pg_user
  - POSTGRES_PASSWORD_FILE=/run/secrets/pg_password
- **Command:** Custom postgres config: wal_level=replica, archive_mode=on, max_connections=50, shared_buffers=256MB
- **Healthcheck:** pg_isready every 30s (timeout 10s, retries 3, start_period 30s)
- **Resource limits:** 1.0 CPU, 768M RAM
- **Security:** no-new-privileges, cap_drop=ALL, cap_add=[SETUID, SETGID, DAC_OVERRIDE], logging to json-file (50m max)

#### 2. nautilus-redis
- **Image:** redis:7-alpine
- **Container name:** nautilus-redis
- **Restart policy:** unless-stopped
- **Networks:** nautilus-net
- **Ports:** 127.0.0.1:6379:6379
- **Command:** redis-server with --requirepass (from secret), --maxmemory 256mb, --maxmemory-policy allkeys-lru, --save "" (no persistence), --appendonly no
- **Healthcheck:** redis-cli PING every 30s (timeout 5s, retries 3)
- **Depends on:** nautilus-postgres (service_healthy)
- **Resource limits:** 0.5 CPU, 320M RAM
- **Security:** no-new-privileges, json-file logging (10m max)

#### 3. nautilus-manager (NautilusUI)
- **Image:** nautilusui:latest (built from ../nautilus_ui/manager/Dockerfile)
- **Container name:** nautilus-manager
- **Restart policy:** unless-stopped
- **Networks:** nautilus-net, control-net
- **Volumes:**
  - nautilus_ui_data:/data (SQLite DB)
- **Ports:** 8095:8095 (accessible from host)
- **Environment:**
  - NAUTILUS_UI_DB=/data/nautilus_ui.sqlite
  - NAUTILUS_UI_PORT=8095
  - NAUTILUS_UI_HOST=0.0.0.0
  - DOCKER_HOST=tcp://docker-socket-proxy:2375 (proxy for container ops)
  - POSTGRES_DSN_FILE, TELEGRAM_TOKEN_FILE, TELEGRAM_CHAT_ID_FILE (all from secrets)
- **Healthcheck:** curl http://localhost:8095/api/v1/ping every 30s (timeout 5s, start_period 15s)
- **Depends on:** nautilus-postgres (service_healthy)
- **Resource limits:** 0.5 CPU, 512M RAM
- **Security:** no-new-privileges, cap_drop=ALL, read-only rootfs, tmpfs /tmp and /app/data
- **Logging:** json-file (10m max)

#### 4. at-binance-data-updater
- **Image:** at-binance-data-updater:latest (built from ops/binance-data-updater/Dockerfile)
- **Container name:** at-binance-data-updater
- **Restart policy:** unless-stopped
- **Networks:** nautilus-net
- **Volumes:**
  - /user_data/logs:/app/logs:rw (write logs)
  - /user_data/strategies/S11/...:ro (read strategy configs)
- **Environment:**
  - REDIS_URL_FILE=/run/secrets/redis_url (and derived in container)
- **Secrets:** cmc_api_key, cg_api_key, redis_url, pg_strategy_dsn, pg_marketdata_dsn
- **Depends on:** nautilus-postgres, nautilus-redis (both service_healthy)
- **Resource limits:** 0.5 CPU, 1024M RAM
- **Security:** no-new-privileges, cap_drop=ALL, read-only rootfs, tmpfs /tmp and /app/data (uid=1000, gid=1000)
- **Logging:** json-file (20m max, 5 files)
- **Health:** No explicit healthcheck (container may exit on data fetch errors; Docker restarts)

#### 5. health-monitor
- **Image:** health-monitor:latest (built from ops/health-monitor/Dockerfile)
- **Container name:** health-monitor
- **Restart policy:** unless-stopped
- **Networks:** nautilus-net, control-net
- **Volumes:**
  - /var/run/docker.sock:/var/run/docker.sock:ro (docker events)
- **Environment:**
  - TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (from secrets)
  - CHECK_INTERVAL_SECS=30
- **Depends on:** nautilus-manager (service_healthy), at-binance-data-updater (service_started)
- **Healthcheck:** Check /tmp/health_monitor_alive timestamp (<90s old) every 60s (timeout 10s, start_period 30s)
- **Resource limits:** 0.25 CPU, 128M RAM
- **Security:** group_add "984" (docker socket group), no-new-privileges, cap_drop=ALL, read-only rootfs, tmpfs /tmp
- **Logging:** json-file (10m max)

#### 6. docker-socket-proxy
- **Image:** tecnativa/docker-socket-proxy:0.3
- **Container name:** docker-socket-proxy
- **Restart policy:** unless-stopped
- **Networks:** nautilus-net
- **Volumes:**
  - /var/run/docker.sock:/var/run/docker.sock:ro
- **Environment:**
  - CONTAINERS=1, EVENTS=1, POST=1, ALLOW_RESTARTS=1, ALLOW_STOP=1, ALLOW_START=1
  - (Denies: EXEC, BUILD, COMMIT, IMAGES, NETWORKS, VOLUMES, SWARM)
- **Healthcheck:** wget http://localhost:2375/_ping every 30s (timeout 5s, start_period 10s)
- **Resource limits:** 0.1 CPU, 32M RAM
- **Security:** tmpfs /run
- **Logging:** json-file (5m max)

#### 7. telegram-relay
- **Image:** telegram-relay:latest (built from ops/telegram-relay/Dockerfile)
- **Container name:** telegram-relay
- **Restart policy:** unless-stopped
- **Networks:** nautilus-net, control-net
- **Volumes:**
  - /relay_state:/relay_state:rw (persistent Telegram chat ID)
  - nautilus_ui_data:/app/nui_data:ro (read NUI DB)
  - /user_data/trades:/app/trades:ro (read trades)
  - /user_data/configs:/app/configs:ro (read configs)
- **Environment:**
  - TELEGRAM_BOT_TOKEN_FILE, REDIS_URL_FILE, PG_MARKETDATA_DSN_FILE (from secrets)
  - TELEGRAM_CHAT_ID_WRITE_PATH=/relay_state/telegram_chat_id.secret (relay can write updates)
  - DOCKER_HOST=tcp://docker-socket-proxy:2375
  - KILL_SWITCH_POLL_S=60
  - PYTHONUNBUFFERED=1
  - NUI_DB_PATH, TRADES_DIR, CONFIG_DIR (mount targets)
- **Depends on:** nautilus-manager (service_healthy), nautilus-redis (service_healthy), docker-socket-proxy (service_healthy)
- **Healthcheck:** process alive check every 5m (timeout 10s, start_period 45s)
- **Resource limits:** 0.25 CPU, 192M RAM
- **Security:** no-new-privileges, cap_drop=ALL, read-only rootfs, tmpfs /tmp
- **Logging:** json-file (10m max)

---

## Section E — Hardcoded Paths Inventory

### V2 Repo Root Hardcodes

Most hardcodes use `$(cd ... && pwd)` pattern to derive dynamically, but the actual repo path is always:

```
/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/
```

### Critical Subdirectory Hardcodes

**Secrets (assumed by docker-compose.yml lines 52–76):**
```
/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/secrets/
  ├── pg_user.secret
  ├── pg_password.secret
  ├── redis_password.secret
  ├── redis_url.secret
  ├── pg_dsn.secret
  ├── pg_strategy_dsn.secret
  ├── pg_marketdata_dsn.secret
  ├── nautilus_ui_password.secret
  ├── nautilus_ui_secret.secret
  ├── telegram_bot_token.secret
  └── (telegram_chat_id in alternate location)
```

**PostgreSQL (system.docker-compose.yml lines 95–96, 106):**
```
/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/postgresql/
  ├── data/              → pg_data volume bind-mount target
  ├── backups/           → pg_dump output directory
  └── backups/wal/       → PostgreSQL WAL archive target
```

**User data (system.docker-compose.yml line 243–244, system_start.sh line 39):**
```
/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/user_data/
  ├── logs/              → all script output, cron_failures.log, watchdog_failures.log
  ├── db/binance_master_data.sqlite  → C2 migration source
  ├── trades/            → C3 migration sources (per-strategy .sqlite)
  ├── configs/           → strategy configs
  ├── docker/
  │   ├── Dockerfile
  │   ├── Dockerfile.nautilus
  │   └── deployments/   → strategy compose files
  └── strategies/S*/     → strategy code
```

**NautilusUI database (system.docker-compose.yml line 46, system_start.sh line 56):**
```
/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/nautilus_ui/
  └── db/               → nautilus_ui.sqlite (shared volume: nautilus_ui_nautilus_data)
```

**Relay state (system.docker-compose.yml line 381, system_start.sh line 23–25):**
```
/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/relay_state/
  └── telegram_chat_id.secret  → writable by relay container
```

### Script-Specific Hardcodes

**c4_daily_health.sh (line 8):**
```bash
REPO=/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration  # CRITICAL: non-parameterized
```

**backup.sh (lines 10–11):**
```bash
BACKUP_DIR="/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/postgresql/backups"  # CRITICAL
SECRETS_DIR="/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/secrets"
```

**watchdog.sh (line 5):**
```bash
FAIL_LOG="$NAUTILUS_ROOT/logs/watchdog_failures.log"  # NOTE: /logs not /user_data/logs
```

### UID/GID Hardcodes

**health-monitor container (system.docker-compose.yml line 315):**
```yaml
group_add:
  - "984"  # docker socket group (host-specific)
```

**at-binance-data-updater tmpfs (system.docker-compose.yml line 272):**
```yaml
tmpfs:
  - /app/data:size=32m,uid=1000,gid=1000,mode=0755  # hardcoded numeric UID/GID
```

### Port Bindings (all loopback-only)

```
127.0.0.1:5432   → PostgreSQL
127.0.0.1:6379   → Redis
0.0.0.0:8095     → NautilusUI (accessible from outside container, but should be 127.0.0.1)
127.0.0.1:2375   → docker-socket-proxy (internal to nautilus-net)
```

---

## Section F — V3 Port Implications

### Critical Issues for Real-World Deployment

1. **All absolute paths must become environment variables or config files:**
   - `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration` is hardcoded in 12+ places
   - Production users will have different repo locations
   - Solution: Use env vars `${NAUTILUS_ROOT}`, `${SECRETS_DIR}`, `${USER_DATA_DIR}` everywhere

2. **UID/GID hardcodes are Linux-specific:**
   - group_add "984" is host-dependent (docker gid varies)
   - uid=1000, gid=1000 may not match production user
   - Solution: Move to standard Linux users (e.g., app:app, 1000:1000) or read from environment

3. **Secret file paths are hardcoded in compose:**
   - `file: /home/neelesh/.../secrets/pg_user.secret` (line 52–76)
   - These must become templated or env-var-based
   - Solution: Use `.env` file or `docker-compose override` mechanism

4. **Database names are assumed:**
   - C2 backfill assumes `marketdata` DB exists
   - C3 backfill assumes `trading_ops` DB exists
   - Code references both connection strings without verification
   - Solution: Add pre-flight checks; parameterize DB names

### Scripts That MUST Be Ported

| Script | V3 Equivalent or Approach | Effort | Notes |
|--------|---------------------------|--------|-------|
| system_start.sh | `scripts/system.sh` (new) or Makefile | 1h | Port network/volume creation; parameterize paths |
| strategy_start.sh | `scripts/strategy.sh` (new) | 1h | Update STRATEGIES array for V3 deployment structure |
| binance_data_refresh_loop.sh | Container entrypoint or systemd timer | 2h | Verify fetch_data.py location; may need schedule redesign |
| watchdog.sh | `scripts/health.sh` (new) | 1h | Update container names, log paths, scheduling |
| verify_strategy_liveness.py | Keep as-is (if NUI compatible) or rewrite | 1h | Check if nautilus_ui/manager exists in V3 |
| backup.sh | `scripts/backup.sh` (new) or systemd timer | 1h | Parameterize paths; integrate with V3 backup strategy |
| security_audit.sh | `scripts/security_audit.sh` (new) | 1h | Port with V3 container/network names |
| setup_secrets.sh | `scripts/setup_secrets.sh` (new) or CLI tool | 1h | Interactive or V3-aware; generate from template |

**Total porting effort: 9–10 hours**

### Scripts That Can Be Replaced or Dropped

| Script | Action | Rationale |
|--------|--------|-----------|
| start_stack.sh | Drop (absorbed into Makefile/CLI) | Legacy wrapper; V3 should have direct docker-compose commands |
| start_dev_stack.sh | Rewrite as `scripts/dev.sh` or use docker-compose.dev.yml | V3 may already have dev patterns |
| check_network.sh | Drop if trust-zone is enforced in V3 | Audit script; not needed at runtime if compose is correct |
| sync_base.sh | Drop if V3 uses per-strategy images | Depends on V3 architecture (Freqtrade-style vs Docker Swarm vs K8s) |
| emergency_restart.sh | Port to `scripts/restart.sh` | Useful utility; update container names |
| cron_wrapper.sh | Port as-is to `scripts/cron_wrapper.sh` | Generic utility; no V3 dependencies |
| c4_daily_health.sh | Port to `scripts/health_report.sh` | DBA utility; update queries/container names |

### New V3 Scripts Needed

1. **setup_env.sh** — Initialize .env from .env.example template
   ```bash
   # Copy .env.example → .env
   # Validate required keys are set
   # Warn about production defaults
   ```

2. **validate_config.sh** — Pre-flight checks
   ```bash
   # Check NAUTILUS_ROOT is writable
   # Check secrets/ directory exists
   # Check Docker daemon is running
   # Verify image tags (pull if needed)
   # Validate compose syntax
   ```

3. **migrate_v2_data.sh** — Orchestrate C2 + C3 in sequence
   ```bash
   # Call C2_backfill_market_data.py
   # If success: call C3_backfill_trading_state.py
   # Log results to migration.log
   # Optionally run verify_strategy_liveness.py for each strategy
   ```

4. **restore_backup.sh** — Restore PostgreSQL from backup
   ```bash
   # Prompt for backup file
   # Validate .sql.gz format
   # Stop containers that use DB
   # pg_restore via docker exec
   # Restart containers
   ```

5. **health_check.sh** — Real-time health query
   ```bash
   # Wrapper around c4_daily_health.sh queries
   # Output: JSON or human-readable
   # Exit code: 0 if healthy, 1 if failures
   ```

### Estimated Total V3 Porting Effort

| Phase | Tasks | Hours |
|-------|-------|-------|
| Path/Config parameterization | Make all hardcoded paths configurable | 2–3 |
| Script rewrites | Port 9 scripts + write 5 new ones | 9–10 |
| docker-compose updates | Template paths, verify secrets mechanism | 1–2 |
| Testing (local) | Test each script in dev environment | 2–3 |
| Testing (staging) | Full stack test with real credentials | 2–3 |
| Migration procedure docs | Write step-by-step guide for V2→V3 | 2–3 |
| **TOTAL** | | **18–24 hours (2–3 developer days)** |

### Key Recommendations for V3

1. **Use environment variables for all paths:**
   ```bash
   export NAUTILUS_ROOT="${NAUTILUS_ROOT:-.}"
   export SECRETS_DIR="${SECRETS_DIR:-${NAUTILUS_ROOT}/secrets}"
   export USER_DATA_DIR="${USER_DATA_DIR:-${NAUTILUS_ROOT}/user_data}"
   ```

2. **Create .env.example with all required keys:**
   ```
   NAUTILUS_ROOT=/opt/nautilus  # or /home/user/projects/nautilus
   COMPOSE_PROJECT_NAME=nautilus-v3
   PG_USER=postgres
   PG_PASSWORD=changeme
   ...
   ```

3. **Use docker-compose override pattern for local development:**
   ```bash
   docker-compose -f docker-compose.yml -f docker-compose.override.yml up
   ```

4. **Parameterize all secret file paths in compose:**
   ```yaml
   secrets:
     pg_user:
       file: ${SECRETS_DIR}/pg_user.secret
   ```

5. **Create Makefile targets for common operations:**
   ```makefile
   setup:       # Initialize .env, create secrets, networks, volumes
   start:       # docker-compose up
   stop:        # docker-compose down
   health:      # Run health checks
   backup:      # Backup databases
   restore:     # Restore from backup
   migrate:     # Run C2 + C3 migrations
   ```

6. **Use systemd timers instead of cron (or keep both):**
   - More reliable logging
   - Integration with journalctl
   - Can depend on Docker socket

---

## Summary Table: V2→V3 Migration Checklist

| Component | V2 File | V3 Equivalent | Porting Status | Effort |
|-----------|---------|---------------|--|--|
| **System startup** | system_start.sh | scripts/system.sh | Todo | 1h |
| **Strategy lifecycle** | strategy_start.sh | scripts/strategy.sh | Todo | 1h |
| **Data refresh loop** | binance_data_refresh_loop.sh | ops/binance/loop.sh or container entrypoint | Todo | 2h |
| **Container health** | watchdog.sh | scripts/health.sh | Todo | 1h |
| **Liveness gate** | verify_strategy_liveness.py | Reuse if NUI compatible | Todo | 0.5h |
| **Database backup** | backup.sh | scripts/backup.sh | Todo | 1h |
| **Security audit** | security_audit.sh | scripts/security_audit.sh | Todo | 1h |
| **Secret setup** | setup_secrets.sh | scripts/setup_secrets.sh | Todo | 1h |
| **Cron wrapper** | cron_wrapper.sh | scripts/cron_wrapper.sh | Todo | 0.5h |
| **Pre-flight checks** | (none) | scripts/validate_config.sh | **New** | 1h |
| **Data migration** | C2 + C3 Python | scripts/migrate_v2_data.sh | **New** | 1h |
| **Restore from backup** | (none) | scripts/restore_backup.sh | **New** | 1h |
| **docker-compose** | ops/system.docker-compose.yml | docker-compose.yml | Reuse/update | 1–2h |
| **Init scripts** | ops/postgresql/init/*.sql | V3 schema | Reuse | — |
| **Schema rollback** | ops/postgresql/rollback/*.sql | V3 rollback/ | Reuse | — |

---

This completes the comprehensive audit. All findings are ready for the V3 migration team to use as the operational layer specification.
