# NT-V3 Operations Guide

> **Audience:** operators running NT-V3 day-to-day. Covers scheduled tasks,
> runbooks for common incidents, upgrade procedures, and monitoring setup.

> **Recent updates (3.1.0, 2026-04-27):** Tier-A durability is on by default
> — host bind-mount, WAL archiving, rolling pg_dump via cron. The PG recovery
> runbook (§4) now has three named paths (A/B/C). The backups section (§8) is
> rewritten around `scripts/pg-backup.sh` and `scripts/install-backup-cron.sh`.
> Telegram staleness thresholds were bumped +15 min. Full delta in
> [CHANGELOG.md §3.1.0](../CHANGELOG.md).

Cross-references:

| Doc | When to read |
|-----|--------------|
| [QUICKSTART.md](../QUICKSTART.md) | First-time setup |
| [DEPLOYMENT.md](../DEPLOYMENT.md) | Initial production deploy |
| [TROUBLESHOOTING.md](../TROUBLESHOOTING.md) | Specific error signatures |
| [DOCKER_COMMANDS.md](DOCKER_COMMANDS.md) | Quick Docker reference |

---

## Table of Contents

1. [Scheduled Maintenance](#1-scheduled-maintenance)
2. [Health Monitoring](#2-health-monitoring)
3. [Runbook: Manager Restart](#3-runbook-manager-restart)
4. [Runbook: Postgres Recovery](#4-runbook-postgres-recovery)
5. [Runbook: Strategy Not Connecting](#5-runbook-strategy-not-connecting)
6. [Runbook: Disk Space Alert](#6-runbook-disk-space-alert)
7. [Runbook: JWT Secret Rotation](#7-runbook-jwt-secret-rotation)
8. [Backups](#8-backups)
9. [Upgrades](#9-upgrades)
10. [Log Management](#10-log-management)
11. [Telegram-relay Alerting](#11-telegram-relay-alerting)

---

## 1. Scheduled Maintenance

### Weekly checklist

| Task | Command | Notes |
|------|---------|-------|
| Postgres VACUUM | `make pg-vacuum` | Reclaims bloat from deleted trades |
| Check disk | `df -h /var/lib/docker/volumes` | Alert if > 70% |
| Review logs | `make logs-manager \| tail -500` | Look for WARN / ERROR |
| Rotate backups | See [§8 Backups](#8-backups) | Keep 4 weekly snapshots |
| Check upstream NT version | `./scripts/check-upstream.sh` | See [NAUTILUS_CORE.md](NAUTILUS_CORE.md) |

### Monthly checklist

| Task | Notes |
|------|-------|
| Rotate JWT secret | See [§7](#7-runbook-jwt-secret-rotation) |
| Review Postgres index bloat | `SELECT * FROM pg_stat_user_tables ORDER BY n_dead_tup DESC LIMIT 10;` |
| Test restore from backup | Restore to a scratch volume and run `scripts/smoke-test.sh` |
| Review container resource usage | `docker stats --no-stream` |

### binance-data-updater schedule

The `nt-v3-binance-data-updater` container runs an internal cron loop (no
host-side cron needed). Reference implementation: `binance_data_refresh_loop.sh`.

| Data type | Cadence | Notes |
| --- | --- | --- |
| 5m candles (spot) | Every hour at HH:15 UTC | `fetch_data.py --timeframe 5m` |
| 1h candles (futures) | Every hour at HH:10 UTC | `fetch_data.py --timeframe 1h` |
| 6h candles (futures) | 4× per day | `fetch_data.py --timeframe 6h` |
| Funding rates | Daily 01:00 UTC | `fetch_data.py --type funding` |
| Market caps (CMC) | Daily (container loop) | `fetch_daily_mcap.py` — requires `CMC_API_KEY` secret |
| Market caps (CG) | Daily (container loop) | `fetch_daily_mcap_cg.py` — requires `CG_API_KEY` secret |

**Staleness check:** `scan_marketdata_gaps.py --report` logs freshness for all
candle targets and the `market_caps` table. A warning fires if `market_caps` is
`> 1d` stale. If CMC/CG keys expire the script exits 1 (as of 2026-05-17 fix).

```bash
# Run gap scan manually:
docker exec nt-v3-binance-data-updater python3 /app/scripts/scan_marketdata_gaps.py --report
```

---

## 2. Health Monitoring

### Quick status check

```bash
make status                    # running containers + health
make health                    # GET /api/v1/admin/health (JSON)
```

### Endpoint-level health

```bash
# All components in one call:
curl -s -H "Authorization: Bearer $TOKEN" \
     http://localhost:8095/api/v1/admin/health | python3 -m json.tool
```

Response shape:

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

### Recommended monitoring stack

```
Prometheus scrape → Grafana dashboard
```

The manager does not currently expose a `/metrics` endpoint. Recommended
approach:

1. Use Prometheus `blackbox_exporter` to probe `/api/v1/ping` every 30 s.
2. Use `node_exporter` for host CPU/memory/disk metrics.
3. Alert on: probe failure, disk > 80%, container restarts > 0 in 5 min.

### Heartbeat monitoring

The bridge actor sends a PostgreSQL NOTIFY on the `heartbeat` channel every
`heartbeat_interval_secs` (default 30 s). The manager:

1. Records the timestamp in `nui_heartbeats`.
2. Broadcasts an SSE `heartbeat` event to all connected browsers.
3. After `heartbeat_timeout_secs` (default 60 s) of silence, marks the
   strategy as `stale` in the health response.

A 300-second grace window suppresses false alerts during strategy startup.

---

## 3. Runbook: Manager Restart

**Trigger:** Dashboard unresponsive, manager returning 5xx, or after a config
change.

### Symptoms

- Browser shows "Cannot connect" or blank page.
- `curl http://localhost:8095/api/v1/ping` returns connection refused.
- `docker ps` shows the manager container as `Exited` or `Restarting`.

### Diagnosis

```bash
# Check container state
docker ps -a | grep manager

# Check exit logs
docker logs --tail 50 nt-v3-manager-1

# Check recent errors
docker logs --since 5m nt-v3-manager-1 | grep -E "ERROR|CRITICAL"
```

### Resolution

```bash
# Graceful restart (keeps Postgres running):
docker compose restart manager

# Wait for health:
sleep 5 && curl -s http://localhost:8095/api/v1/ping
# Expected: {"status":"ok","version":"3.0.0"}

# If still failing — full recreate:
docker compose up -d --force-recreate manager
```

### Escalation

If the manager repeatedly exits within 60 s of start:

1. `docker logs nt-v3-manager-1 --tail 100` — look for ImportError,
   FileNotFoundError (missing secrets), or port-already-in-use.
2. Check secrets: `ls secrets/*.secret` — all four files must exist.
3. Check port: `ss -tlnp | grep 8095`.

---

## 4. Runbook: Postgres Recovery

**Trigger:** Manager logs show `psycopg2.OperationalError`, dashboard shows
stale data, or Postgres container is stopped.

### Symptoms

- Manager health endpoint returns `"postgres": "unavailable"`.
- All REST endpoints return 503.
- SSE stream stops delivering events.

### Diagnosis

```bash
# Container state
docker ps -a | grep postgres

# Postgres logs
docker logs nt-v3-postgres-1 --tail 100

# Manual connection test
docker exec -it nt-v3-postgres-1 psql -U nautilus -d nautilus \
    -c "SELECT now();"
```

### Resolution — container stopped

```bash
docker compose start postgres
# Wait 10 s for Postgres to accept connections
sleep 10
docker compose restart manager   # manager reconnects LISTEN thread
```

### Three recovery paths (3.1.0+)

The Tier-A layer gives three named paths. Pick the one matching the failure:

| Path | Data loss | Time | When to use |
|------|-----------|------|-------------|
| A | 0 | ~30 s | Container died, `./data/postgres/` intact |
| B | ≤ 1 h | ~2-5 min | Data dir corrupted; restore newest hourly dump |
| C | ≤ 5 min | ~5 min | Specific point-in-time required (replay WAL to target) |

#### Path A — container died, data intact (most common)

```bash
docker compose up -d postgres
# PG replays its own WAL on boot. Wait ~30 s.
docker compose restart manager
```

#### Path B — data dir lost or corrupted

Uses `scripts/pgbackrest-restore.sh` — the hardened pgBackRest wrapper. Requires the
explicit confirmation phrase `overwrite-live-cluster` when targeting the live data dir.

**Note:** If the pgBackRest repo (`data/pgbackrest-repo/`) is absent (WS-1 Stage 3 not yet
completed), fall back to: `LATEST=$(ls -1t backups/hourly/*.dump | head -1)` and restore
with `pg_restore --clean --if-exists` directly into the postgres container.

```bash
# 1. Stop Postgres (script refuses to touch a running cluster)
docker compose stop postgres

# 2. Restore latest pgBackRest backup onto the live data dir
#    Script requires explicit confirmation phrase "overwrite-live-cluster"
bash scripts/pgbackrest-restore.sh \
    --target data/postgres/pgdata --force

# 3. Start Postgres (pgbackrest writes recovery.signal; PG replays to latest diff)
docker compose up -d postgres
sleep 15   # allow PG to finish WAL replay

# 4. Smoke test + restart manager
bash scripts/smoke-test.sh
docker compose restart manager
```

You lose at most 1 hour of data (RPO = latest diff backup age, typically ≤ 1 h).

#### Path C — point-in-time recovery

Restore to a specific UTC timestamp using pgBackRest PITR and archived WAL segments.
RPO = archive_timeout=300 → ≤ 5 min granularity.

```bash
# 1. Stop Postgres
docker compose stop postgres

# 2. Set the target timestamp (UTC, ISO-8601 with offset)
TARGET_TIME="2026-05-01 12:00:00+00"

# 3. Restore to that point in time
bash scripts/pgbackrest-restore.sh \
    --target data/postgres/pgdata --force \
    --type=time \
    "--target-time=$TARGET_TIME"

# 4. Start Postgres — PG replays WAL up to TARGET_TIME, then pauses
docker compose up -d postgres
sleep 20

# 5. Promote out of recovery (PG 14+: pg_wal_replay_resume or target_action=promote)
docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
    -c "SELECT pg_wal_replay_resume();"

# 6. Smoke test + restart manager
bash scripts/smoke-test.sh
docker compose restart manager
```

### Prevention

- Cron entries from `scripts/install-backup-cron.sh` keep hourly/daily/weekly
  pg_dumps rolling automatically (24/7/4 retention).
- Postgres data is on a host bind-mount (`./data/postgres/`) — surviving
  `docker volume rm` and accidental compose teardowns.
- `archive_timeout=300` forces a WAL segment switch every 5 min so PITR RPO
  is at worst 5 min even at low write volume.
- Run `make pg-vacuum` weekly.

---

## 5. Runbook: Strategy Not Connecting

**Trigger:** Dashboard shows a strategy as registered but `heartbeat: never`
or `stale`.

### Symptoms

- Health page shows red heartbeat indicator for a strategy.
- SSE `heartbeat` events stop arriving for that `sid`.
- Manager logs show: `heartbeat never received for sid=<X>` (after grace period).

### Diagnosis

```bash
# Is the strategy container running?
docker ps | grep <strategy-name>

# Strategy logs
docker logs <strategy-container> --tail 100

# Can strategy reach Postgres?
docker exec <strategy-container> psql \
    -h postgres -U nautilus -d nautilus -c "SELECT 1;"

# Check NOTIFY is flowing
docker exec -it nt-v3-postgres-1 psql -U nautilus -d nautilus \
    -c "LISTEN heartbeat;" &
# Wait 60 s — you should see NOTIFY events arrive
```

### Resolution

1. **Strategy container not started:** `docker compose -f <strategy-compose.yml> up -d`
2. **Can't reach Postgres:** verify the strategy is on the `nautilus_net`
   Docker network.  
   ```bash
   docker network connect nautilus_net <strategy-container>
   ```
3. **Bridge actor not loaded:** confirm `nui_bridge_actor.py` is in the
   strategy's `shared/` path and listed in `config.actors`.
4. **Grace period:** wait 300 s from strategy start before concluding
   the heartbeat is genuinely missing.

---

## 6. Runbook: Disk Space Alert

**Trigger:** `df -h` shows > 80% on the partition hosting Docker volumes,
or Postgres write errors appear in logs.

### Immediate triage

```bash
# Find largest Docker volumes
docker system df -v | head -30

# Find largest files under Docker data root
du -sh /var/lib/docker/volumes/*/* | sort -rh | head -20

# Postgres data size
docker exec nt-v3-postgres-1 psql -U nautilus -d nautilus \
    -c "SELECT pg_size_pretty(pg_database_size('nautilus'));"
```

### Free space — safe actions

```bash
# Remove unused images (safe if not building frequently)
docker image prune -f

# Remove stopped containers
docker container prune -f

# Remove dangling volumes (only run if confirmed unused)
docker volume prune -f

# Compress old log archives
gzip logs/archive/*.log
```

### Free space — Postgres

```bash
# Identify large tables
docker exec nt-v3-postgres-1 psql -U nautilus -d nautilus -c "
  SELECT relname, pg_size_pretty(pg_total_relation_size(relid))
  FROM pg_stat_user_tables
  ORDER BY pg_total_relation_size(relid) DESC LIMIT 10;"

# VACUUM FULL (reclaims disk, locks table — do during low-activity window)
make pg-vacuum
```

### Escalation

If disk is > 95%:

1. Immediately stop non-critical containers.
2. Archive + compress old trade data to external storage.
3. Move Docker data root to a larger volume before restarting.

---

## 7. Runbook: JWT Secret Rotation

**Trigger:** Monthly rotation schedule, suspected secret compromise, or
after a team member with dashboard access leaves.

> See also: [`docs/SESSION_AND_PASSWORD.md`](../SESSION_AND_PASSWORD.md) for
> full session lifecycle, password setup, and cookie/token reference.
>
> **Effect:** all existing sessions are immediately invalidated. All logged-in
> browsers will see "session expired" and must log in again.

### Procedure

```bash
# 1. Generate new secret
openssl rand -base64 48 > secrets/nautilus_ui_secret.secret

# 2. Restart manager only (Postgres keeps running)
docker compose restart manager

# 3. Verify new secret is loaded
curl -s http://localhost:8095/api/v1/ping
# Must return {"status":"ok"}

# 4. Test login
curl -s -X POST http://localhost:8095/api/v1/token/login \
     -H "Content-Type: application/json" \
     -d '{"password":"<your_dashboard_password>"}' | python3 -m json.tool
# Must return access_token and refresh_token
```

Notify all dashboard users to log in again.

---

## 8. Backups

The backup pipeline is the A3 pillar of the Tier-A durability layer. See
[ARCHITECTURE.md §9](ARCHITECTURE.md#9-durability-layer-tier-a) for the
overall design.

### Tiered rolling backups

`scripts/pg-backup.sh` is a single driver invoked by host cron with a tier
arg. It authenticates against the manager via the dashboard password file
→ CSRF cookie → `POST /api/v1/admin/pg/backup`, then moves the resulting
`pg_dump --format=custom --compress=6` output into the appropriate tier dir
and rotates.

| Tier | Schedule (UTC) | Retention | Path |
|------|----------------|-----------|------|
| hourly | `0 * * * *` | newest 24 | `./backups/hourly/` |
| daily  | `30 0 * * *` | newest 7 | `./backups/daily/` |
| weekly | `0 2 * * 0` | newest 4 | `./backups/weekly/` |

Daily run also prunes WAL archive segments older than the oldest daily dump.

### Install the cron entries

```bash
bash scripts/install-backup-cron.sh
```

Idempotent — re-running replaces the three tagged lines (`# nt-v3-pg-backup`),
never duplicates. Logs at `./logs/backups/{pg-backup.log, cron.log}`.

### Manual on-demand backup

```bash
bash scripts/pg-backup.sh hourly        # writes to ./backups/hourly/, rotates 24
bash scripts/pg-backup.sh daily         # writes to ./backups/daily/, rotates 7
bash scripts/pg-backup.sh weekly        # writes to ./backups/weekly/, rotates 4
bash scripts/pg-backup.sh test          # writes to ./backups/test/, no rotation
```

The script logs to `./logs/backups/pg-backup.log` and mirrors to stdout.

### Verify backups are healthy

```bash
# Cron entries registered?
crontab -l | grep nt-v3-pg-backup

# Most recent run output:
tail -50 logs/backups/cron.log

# Tier dirs:
ls -lh backups/hourly/ | tail -5
ls -lh backups/daily/ | tail -5
ls -lh backups/weekly/

# Aggregate disk used:
du -sh data/postgres data/postgres-wal backups/
```

Expected steady-state sizes:
- `data/postgres/` — grows with write volume (~50 MB/day under typical load)
- `data/postgres-wal/` — under ~2 GB (daily prune trims old segments)
- `backups/` — under ~10 GB (24×~450 MB hourly + 7 daily + 4 weekly)

### Restore procedure

See [§4 Path B](#path-b--data-dir-lost-or-corrupted) above.

### Off-site backup (Tier B — deferred)

Copy `backups/` to S3 or a remote host:

```bash
# Example: rclone to B2/S3
rclone sync backups/ backup:my-bucket/nt-v3-backups/
```

Tier B (off-site backup, trade-shadow JSON, warm-standby replica) and
Tier C (filesystem snapshots, off-site PG replica, pgBackRest) are
designed but not yet built — see CUTOVER_PORT_LOG.md "Durability layer"
for the design notes.

---

## 9. Upgrades

### NT-V3 manager upgrade

```bash
# 1. Pull new code
git pull origin main

# 2. Rebuild image
docker compose build manager

# 3. Rolling restart (zero-downtime if behind reverse proxy)
docker compose up -d manager

# 4. Verify
./scripts/smoke-test.sh
```

### NautilusTrader core upgrade

See [NAUTILUS_CORE.md](NAUTILUS_CORE.md) for the full upgrade procedure with
auto-rollback safety.

Quick summary:

```bash
./scripts/upgrade-nautilus-core.sh 1.225.0
# Backs up current core, fetches new version, rebuilds, smoke-tests.
# Rolls back automatically if smoke test fails.
```

### Postgres upgrade

Postgres major version upgrades (e.g., 16 → 17) require a dump/restore cycle.
**Do not just bump the image tag and restart — that fails with "incompatible
data directory version".**

```bash
# 1. Take a fresh dump
bash scripts/pg-backup.sh weekly

# 2. Update docker-compose.yml: image: postgres:17-alpine.
#    Also update postgresql-client-16 → postgresql-client-17 in
#    nui/manager/Dockerfile.

# 3. Stop postgres + clear data dir (dump is safe)
docker compose stop postgres
sudo rm -rf data/postgres/*

# 4. Re-create the bind-mount perms for the new PG image
bash scripts/setup-host-dirs.sh

# 5. Start new PG version
docker compose up -d postgres

# 6. Restore the latest dump
LATEST=$(ls -1t backups/weekly/*.dump | head -1)
docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading \
    --clean --if-exists < "$LATEST"

# 7. Rebuild manager (new pg client) and verify
docker compose build manager && docker compose up -d
./scripts/smoke-test.sh
```

---

## 10. Log Management

### View logs

```bash
# Manager (live):
make logs-manager

# Postgres (live):
make logs-postgres

# All containers (live):
make logs

# Last N lines:
docker logs --tail 200 nt-v3-manager-1
```

### Safety-Lane Risk Logs

When investigating protective-order throttling or safety backlog alerts, scan
strategy logs for both standard and safety-lane signals:

```bash
rg -n "ORDER_SUBMIT_SAFETY_THROTTLER|MAX_ORDER_SUBMIT_SAFETY_RATE|Safety order-submit lane backlog|MAX_ORDER_SUBMIT_RATE" logs/
```

Use this to distinguish normal entry throttle drops from safety-order queueing
or backlog escalation. A `MAX_ORDER_SUBMIT_RATE` denial on an order with the
`safety` tag is a rollout stop condition.

### Safety-Lane Rollback

If the rebuilt risk-engine image causes safety-denial, backlog, or venue-rate
symptoms:

```bash
# 1. Identify the previous known-good image from the rollout evidence.
rg -n "before_image|after_image|image=" \
  docs/sys_docs/_forensics/2026-08-04/risk-engine-core-integration/

# 2. Re-point NT_V3_RUNNER_IMAGE to the previous tag and restart affected
#    strategies one at a time.
NT_V3_RUNNER_IMAGE=<previous-runner-image> \
  ./scripts/fleet-restart.sh --rate-aware --recreate <container-name>

# 3. If needed, revert the strategy YAML risk_engine stanza to the prior
#    recorded config inventory, then restart only affected strategies.

# 4. Confirm rollback removed safety-denial symptoms.
docker logs --since 30m <container-name> 2>&1 | \
  rg -n "ORDER_SUBMIT_SAFETY_THROTTLER|MAX_ORDER_SUBMIT_SAFETY_RATE|Safety order-submit lane backlog|MAX_ORDER_SUBMIT_RATE|-1003"
```

After rollback, query `order_events` for denied/rejected rows with
`tags` containing `safety` before resuming rollout.

### Log levels

Set in `docker-compose.yml` environment:

```yaml
environment:
  LOG_LEVEL: INFO    # DEBUG | INFO | WARNING | ERROR
```

`DEBUG` is verbose (every SQL query, every SSE broadcast). Use only for
troubleshooting; it fills disk quickly.

### Archive logs

```bash
# Archive and compress manager logs from last 24h
docker logs --since 24h nt-v3-manager-1 | gzip > \
    logs/archive/manager_$(date +%Y%m%d).log.gz
```

### Log rotation (recommended)

Add to `/etc/logrotate.d/docker-nt-v3`:

```
/var/lib/docker/containers/*/*-json.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    notifempty
}
```

---

## 11. Telegram-relay Alerting

The telegram-relay container subscribes to PG NOTIFY channels and forwards
operator-relevant events to a Telegram chat.

### Event types broadcast

| Event | Source | Trigger |
|-------|--------|---------|
| `STALE_DATA` | `data_staleness_poller.py` | candles/funding rows older than threshold |
| `OPERATOR_COMMAND` | `nui_audit_log` NOTIFY trigger (3.1.0+) | `cmd_executed:*` audit row |
| `RISK_STATE_CHANGE` | bridge actor | strategy circuit changes ACTIVE↔HALTED↔REDUCING |
| `HEARTBEAT_MISSING` | manager | strategy stops heartbeating past grace |

### Staleness thresholds (3.1.0+)

`ops/telegram-relay/data_staleness_poller.py` watches max age of newest row in
each `candles_*` and `funding_rates` partition:

| Data | Max age before alert | Notes |
|------|----------------------|-------|
| 1h candles | 4 h 15 min | Fetched hourly + 15 min buffer |
| 6h candles | 12 h 15 min | |
| 1d candles | 25 h 15 min | Fetched at 01:45 UTC daily (3.1.0+) |
| funding rates | 1 h 15 min | |

The +15 min buffer = 5 min operator-perception-grace + 10 min realistic
fetch latency. Reduces flap (alert fires → 3 min later "OK" follow-up) that
the original tight thresholds caused.

### Container troubleshooting

```bash
# Is the relay container up?
docker ps | grep telegram-relay

# Recent activity
docker logs --tail 100 nt-v3-telegram-relay

# Verify PG NOTIFY connectivity (should print events)
docker exec -it nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
    -c "LISTEN nautilus_events;"
```

### Common alerting issues

| Symptom | Cause | Fix |
|---------|-------|-----|
| "STALE_DATA age_hours=999" | `PG_MARKETDATA_DSN_FILE` env not set in compose | Verify compose has the env (3.1.0+ default) |
| Alert + 3 min later "OK" | Threshold too tight | Already +15 min in 3.1.0; bump further if your fetch infra is slower |
| No alerts at all | `chat_id_store` empty + secret bootstrap missing | `secrets/telegram_chat_id.secret` should be populated; relay falls back to it on empty writable store (3.1.0+) |
| 3× message per command | Old NOTIFY trigger firing on every audit row | `29_nui_audit_log_notify.sql` filters to `cmd_executed:*` only (3.1.0+) |
