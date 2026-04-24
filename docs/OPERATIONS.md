# NT-V3 Operations Guide

> **Audience:** operators running NT-V3 day-to-day. Covers scheduled tasks,
> runbooks for common incidents, upgrade procedures, and monitoring setup.

Cross-references:

| Doc | When to read |
|-----|--------------|
| [QUICKSTART.md](QUICKSTART.md) | First-time setup |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Initial production deploy |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Specific error signatures |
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

### Resolution — data corruption (worst case)

```bash
# 1. Stop manager
docker compose stop manager

# 2. Restore from backup (see §8)
./scripts/restore-backup.sh backups/postgres_20260424_020000.sql.gz

# 3. Restart everything
docker compose up -d

# 4. Smoke test
./scripts/smoke-test.sh
```

### Prevention

- Run `make pg-vacuum` weekly.
- Never `docker rm nt-v3-postgres-1` without first backing up the volume.
- Postgres data lives in the `postgres_data` named volume —
  `docker volume rm postgres_data` is irreversible.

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

> **Effect:** all existing sessions are immediately invalidated. All logged-in
> browsers will see "session expired" and must log in again.

### Procedure

```bash
# 1. Generate new secret
openssl rand -base64 48 > secrets/jwt_secret.secret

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

### Automated backup

```bash
# Manual on-demand backup:
make pg-backup

# Adds file: backups/postgres_YYYYMMDD_HHMMSS.sql.gz
```

**Recommended cron (on the host machine):**

```cron
0 2 * * *  /home/<user>/NT-V3/scripts/pg-backup.sh >> /var/log/nt-v3-backup.log 2>&1
```

### Retention policy

| Frequency | Keep |
|-----------|------|
| Daily | 7 backups |
| Weekly (Sunday) | 4 backups |
| Monthly (1st) | 12 backups |

Implement by adding a rotation command after the backup:

```bash
# Keep last 7 daily backups
ls -t backups/postgres_*.sql.gz | tail -n +8 | xargs rm -f
```

### Restore procedure

```bash
# 1. Stop manager (keeps Postgres running for drop/restore)
docker compose stop manager

# 2. Drop and recreate schema
docker exec -i nt-v3-postgres-1 psql -U nautilus -d postgres \
    -c "DROP DATABASE nautilus;" \
    -c "CREATE DATABASE nautilus OWNER nautilus;"

# 3. Restore
gunzip -c backups/postgres_20260424_020000.sql.gz | \
    docker exec -i nt-v3-postgres-1 psql -U nautilus -d nautilus

# 4. Restart manager
docker compose start manager

# 5. Smoke test
./scripts/smoke-test.sh
```

### Off-site backup

Copy `backups/` to S3 or a remote host:

```bash
# Example: rclone to S3 (install rclone, configure remote named "backup")
rclone sync backups/ backup:my-bucket/nt-v3-backups/
```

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
**Do not use `docker pull postgres:17` without a dump.**

```bash
# 1. Backup current data
make pg-backup

# 2. Update docker-compose.yml: image: postgres:17-alpine
# 3. Stop postgres
docker compose stop postgres

# 4. Remove old volume (data already backed up)
docker volume rm nt-v3_postgres_data

# 5. Start new Postgres version
docker compose up -d postgres

# 6. Restore backup
gunzip -c backups/latest.sql.gz | \
    docker exec -i nt-v3-postgres-1 psql -U nautilus -d nautilus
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
