# NT-V3 Docker Commands Reference

> Quick reference for Docker and Docker Compose commands used with NT-V3.
> Most common operations have `make` shortcuts — prefer those over raw Docker
> commands to avoid typos.

---

## Make shortcuts (preferred)

```bash
make start          # start the full stack (manager + postgres)
make stop           # stop all containers (data preserved)
make restart        # stop + start
make status         # show running containers + health
make logs           # tail logs from all containers (Ctrl+C to exit)
make logs-manager   # tail manager logs only
make logs-postgres  # tail postgres logs only
make build          # rebuild all images
make health         # GET /api/v1/admin/health (requires stack to be up)
make smoke          # run smoke test suite
make pg-backup      # dump postgres to backups/
make pg-vacuum      # run VACUUM ANALYZE
make pg-migrate     # run pending SQL migrations
make shell-manager  # open bash shell in manager container
make shell-postgres # open psql shell in postgres container
make clean          # stop + remove containers (volumes preserved)
make destroy        # stop + remove containers + volumes (DESTRUCTIVE)
```

---

## Stack lifecycle

### Start (first time or after stop)

```bash
# Full stack:
docker compose up -d

# Rebuild images then start:
docker compose up -d --build

# Start specific service:
docker compose up -d manager
docker compose up -d postgres
```

### Stop (preserves data)

```bash
docker compose stop           # graceful stop, data preserved
docker compose stop manager   # stop only manager
```

### Restart

```bash
docker compose restart           # restart all
docker compose restart manager   # restart manager only (no downtime for PG)
```

### Remove containers (data preserved in volumes)

```bash
docker compose down
```

### Remove containers AND volumes (DESTRUCTIVE — data lost)

```bash
docker compose down -v     # WARNING: deletes postgres_data volume
```

---

## Container status and inspection

### Check running containers

```bash
docker compose ps           # NT-V3 containers
docker ps                   # all containers on host
docker ps -a                # including stopped containers
```

### Resource usage

```bash
docker stats                          # live CPU/memory for all containers
docker stats nt-v3-manager-1          # single container
docker stats --no-stream              # one-shot (non-interactive)
```

### Inspect container details

```bash
docker inspect nt-v3-manager-1
docker inspect nt-v3-manager-1 | grep -A5 '"Env"'   # env vars
docker inspect nt-v3-manager-1 | grep '"IPAddress"'  # IP on Docker network
```

---

## Logs

### View logs

```bash
# Live tail:
docker compose logs -f
docker compose logs -f manager
docker logs -f nt-v3-manager-1

# Last N lines:
docker logs --tail 200 nt-v3-manager-1

# Since a time:
docker logs --since 1h nt-v3-manager-1
docker logs --since "2026-04-24T18:00:00" nt-v3-manager-1

# Filter for errors:
docker logs nt-v3-manager-1 2>&1 | grep -E "ERROR|CRITICAL|WARN"
```

### Save logs to file

```bash
docker logs nt-v3-manager-1 > /tmp/manager.log 2>&1
docker logs nt-v3-manager-1 | gzip > logs/archive/manager_$(date +%Y%m%d).log.gz
```

---

## Exec / shell access

### Open a shell in a running container

```bash
docker exec -it nt-v3-manager-1 bash        # manager (bash)
docker exec -it nt-v3-manager-1 sh          # manager (sh, if no bash)
docker exec -it nt-v3-postgres-1 bash       # postgres
```

### Run a one-off command

```bash
# Check Python version in manager:
docker exec nt-v3-manager-1 python3 --version

# Check pip packages:
docker exec nt-v3-manager-1 pip list

# Check disk usage inside container:
docker exec nt-v3-manager-1 df -h
```

---

## Postgres operations

### psql shell

```bash
docker exec -it nt-v3-postgres-1 psql -U nautilus -d nautilus
```

### Common psql queries

```sql
-- List all tables
\dt

-- Count open trades
SELECT COUNT(*) FROM nautilus_trades WHERE status = 'open';

-- Check strategy registrations
SELECT * FROM strategies;

-- Database size
SELECT pg_size_pretty(pg_database_size('nautilus'));

-- Largest tables
SELECT relname, pg_size_pretty(pg_total_relation_size(relid))
FROM pg_stat_user_tables
ORDER BY pg_total_relation_size(relid) DESC LIMIT 10;

-- Active connections
SELECT pid, usename, application_name, state, query_start
FROM pg_stat_activity WHERE state != 'idle';

-- Listen for NOTIFY events (debug):
LISTEN upnl_update;
LISTEN heartbeat;
LISTEN manager_command;
-- Then wait and watch for notifications.
```

### Backup and restore

```bash
# Backup (via make):
make pg-backup
# Output: backups/postgres_YYYYMMDD_HHMMSS.sql.gz

# Backup (manual):
docker exec nt-v3-postgres-1 pg_dump -U nautilus nautilus | \
    gzip > backups/manual_backup.sql.gz

# Restore:
gunzip -c backups/manual_backup.sql.gz | \
    docker exec -i nt-v3-postgres-1 psql -U nautilus -d nautilus
```

### VACUUM

```bash
# Via make:
make pg-vacuum

# Manual:
docker exec nt-v3-postgres-1 psql -U nautilus -d nautilus \
    -c "VACUUM ANALYZE;"

# VACUUM FULL (locks tables, takes longer):
docker exec nt-v3-postgres-1 psql -U nautilus -d nautilus \
    -c "VACUUM FULL ANALYZE;"
```

---

## Images

### Build images

```bash
# Build all images defined in docker-compose.yml:
docker compose build

# Build only manager (faster):
docker compose build manager

# Build with no cache (full rebuild):
docker compose build --no-cache manager

# Build and start:
docker compose up -d --build
```

### List and clean images

```bash
# List all images:
docker images

# Remove dangling images (safe):
docker image prune -f

# Remove unused images (careful — removes images not used by any container):
docker image prune -a -f

# Remove a specific image:
docker rmi nt-v3-manager:latest
```

---

## Volumes

### List volumes

```bash
docker volume ls                     # all volumes
docker volume ls | grep nt-v3        # NT-V3 volumes only
```

### Inspect a volume

```bash
docker volume inspect nt-v3_postgres_data
# Shows Mountpoint on host — you can browse this path as root
```

### Backup a volume manually

```bash
# Create a tar archive of the postgres data volume:
docker run --rm \
    -v nt-v3_postgres_data:/data \
    -v $(pwd)/backups:/backup \
    alpine tar czf /backup/postgres_volume_$(date +%Y%m%d).tar.gz /data
```

---

## Networks

### List networks

```bash
docker network ls | grep nautilus
```

### Inspect network (see which containers are connected)

```bash
docker network inspect nautilus_net
```

### Connect a strategy container to NT-V3 network

```bash
docker network connect nautilus_net <strategy-container-name>
```

### Verify connectivity between containers

```bash
# From manager, ping postgres:
docker exec nt-v3-manager-1 ping -c 3 postgres

# From manager, test postgres port:
docker exec nt-v3-manager-1 nc -zv postgres 5432
```

---

## Troubleshooting with Docker

### Check container exit code

```bash
docker inspect --format='{{.State.ExitCode}}' nt-v3-manager-1
# 0 = clean exit, 1 = error, 137 = OOM killed
```

### Check OOM kills

```bash
docker inspect --format='{{.State.OOMKilled}}' nt-v3-manager-1
# true = container was killed by out-of-memory
```

### View all Docker events

```bash
docker events --since 1h
```

### Clean up everything (nuclear option)

```bash
# Remove all stopped containers, unused images, networks, build cache:
docker system prune -f

# DANGEROUS: also removes all volumes (all data):
docker system prune --volumes -f
```

---

## Docker Compose file locations

| File | Use |
|------|-----|
| `docker-compose.yml` | Production stack (manager + postgres) |
| `docker-compose.dev.yml` | Dev-only (manager, mounts source live) |

```bash
# Use dev override:
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d

# Or the shortcut:
make dev
```
