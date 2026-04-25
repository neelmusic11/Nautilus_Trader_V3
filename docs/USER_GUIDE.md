# NT-V3 Operator Guide

Day-2 operations playbook. For first-time install see
[QUICKSTART.md](QUICKSTART.md). For production hardening see
[DEPLOYMENT.md](DEPLOYMENT.md).

---

## Common workflows

### Start / stop the stack

```bash
./scripts/start.sh         # builds, brings platform up, includes strategies.d/*.yml overlays
./scripts/stop.sh          # graceful stop (volumes preserved)
make restart               # stop + start
```

### Add a new strategy (BYOS)

1. Have your strategy code on the host (any path).
2. Set `STRATEGIES_DIR=/abs/path/to/your/strategies` in `.env`.
3. Copy the template overlay and customize:
   ```bash
   cp examples/strategies/strategy_compose_template.yml.example \
      strategies.d/my_strategy.yml
   $EDITOR strategies.d/my_strategy.yml
   # edit: container_name, command (config path), strategy_id, secrets
   ```
4. Bring it up:
   ```bash
   ./scripts/start.sh
   ```
5. Confirm registration:
   ```bash
   docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
     -c "SELECT id, status, last_heartbeat FROM strategies WHERE id='my_strategy';"
   ```
6. Visit the dashboard — your strategy appears once it sends its first heartbeat.

### Remove a strategy

```bash
# Stop it first (graceful — strategy flushes positions via PG commands queue)
docker compose -f docker-compose.yml -f strategies.d/my_strategy.yml stop my_strategy

# Then remove the overlay
rm strategies.d/my_strategy.yml
```

The strategy's row stays in the `strategies` table for audit history; manually
delete with `DELETE FROM strategies WHERE id='my_strategy'` if needed.

### Switch demo ↔ live

Set `BINANCE_MODE=live` in `.env`, ensure
`secrets/binance_live_api_{key,secret}.secret` are populated, and recreate
strategies:

```bash
docker compose -f docker-compose.yml -f strategies.d/*.yml \
  up -d --force-recreate $(ls strategies.d/*.yml | sed 's|strategies.d/||;s|\.yml||' | tr '\n' ' ')
```

**Default is `demo` so a misconfigured deploy can't accidentally place
live trades.**

---

## Backups

### Schedule daily backups (cron)

```cron
0 3 * * *  /home/operator/NT-V3/scripts/backup.sh >> /home/operator/NT-V3/logs/backup.log 2>&1
```

Defaults: writes to `./backups/nt_trading_<UTC-iso>.sql.gz`, keeps the last
7. Override via `NT_V3_BACKUP_DIR` and `NT_V3_BACKUP_RETAIN`.

### Restore from backup

```bash
./scripts/restore.sh                     # picks latest backup
./scripts/restore.sh path/to/backup.sql.gz
```

The script:
1. Stops manager + monitoring + every strategy
2. Drops + recreates `nt_trading` schema
3. Loads the backup
4. Calls `./scripts/start.sh` to bring everything back

You will be prompted to type `restore` to confirm — DESTROYS current DB
state.

---

## Monitoring

### In-stack: health-monitor

The `nt-v3-health-monitor` container watches every platform container plus
every container labeled `nautilus.monitor=true` (auto-discovers strategies).
Sends Telegram alerts on:

- Container down / unhealthy / crashloop
- PG candle freshness gaps (1h/5m/6h)

Telegram is **optional**. If `secrets/telegram_bot_token.secret` is empty,
alerts are logged but not sent.

### External: cron watchdog

For when the in-stack monitor itself dies (e.g., disk full → docker daemon
hung), use the cron-friendly external check:

```cron
*/5 * * * *  /home/operator/NT-V3/scripts/watchdog.sh >> /var/log/nt-v3-watchdog.log 2>&1
```

Exits non-zero if any expected container is missing or unhealthy. Pair
with cron's MAILTO or any monitoring tool that watches log lines / exit
codes (Nagios, Healthchecks.io, Uptime Kuma).

### Daily DBA report

```cron
0 9 * * *  /home/operator/NT-V3/scripts/daily-health.sh > /home/operator/NT-V3/logs/daily-health-$(date +\%Y-\%m-\%d).log 2>&1
```

Captures: container status, top-10 PG tables by size, last-24h activity
counts, postgres volume disk usage.

---

## Upgrades

### From source (development / small deploys)

```bash
git pull
./scripts/start.sh                         # rebuilds images on top of new source
```

### From GHCR (production)

```bash
git pull
# Optionally pin a specific version
NT_V3_VERSION=v3.1.0
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

The `pull` is staged: old containers keep running while new images
download. `up -d` then replaces containers one at a time, healthcheck-gated.

### Rollback

```bash
NT_V3_VERSION=v3.0.0 \
  docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

Image rollbacks are instant (image SHAs are immutable). For schema
rollbacks see [postgres/rollback/README.md](../postgres/rollback/README.md).

---

## Security

```bash
./scripts/security-audit.sh
```

Checks per-container hardening (non-root, read_only, cap_drop ALL,
no-new-privileges, only the proxy holds docker.sock) and host-level
secret/`.env` permissions (700 / 600).

After running `init-secrets.sh` for the first time, **always** run the
audit and resolve any warnings.

---

## Configuration knobs (.env)

| Variable | Default | Purpose |
|---|---|---|
| `NT_V3_MANAGER_HOST_BIND` | `0.0.0.0` | Manager bind interface |
| `NT_V3_MANAGER_PORT` | `8095` | Manager host port |
| `NT_V3_DEV_PORT` | `8096` | Dev-compose port (avoid prod conflict) |
| `NT_V3_POSTGRES_HOST_BIND` | `127.0.0.1` | Postgres bind interface (LAN if `0.0.0.0`) |
| `NT_V3_POSTGRES_PORT` | `5433` | Postgres host port |
| `BINANCE_MODE` | `demo` | `demo` or `live` — drives which keys strategy overlays mount |
| `STRATEGIES_DIR` | (unset) | Absolute host path to your strategies repo |
| `LOG_LEVEL` | `INFO` | Manager log verbosity |
| `NT_V3_BACKUP_DIR` | `./backups` | Where `backup.sh` writes |
| `NT_V3_BACKUP_RETAIN` | `7` | Number of backup files to keep |
| `EMERGENCY_GRACE_SEC` | `30` | Strategy SIGTERM grace in `emergency-restart.sh` |
| `GHCR_OWNER` | (unset) | Required to use `docker-compose.prod.yml` |
| `NT_V3_VERSION` | `stable` | Image tag pulled when using prod override |

---

## Troubleshooting quick reference

| Symptom | First check |
|---|---|
| Dashboard 401 on every request | Token expired — log out + back in. If persistent, [TROUBLESHOOTING.md#auth](TROUBLESHOOTING.md) |
| Strategies in restart loop | `docker logs <strategy>` — likely PG candle staleness gate (B3 down? run `docker logs nt-v3-binance-data-updater`) |
| Manager unhealthy | `curl http://localhost:8095/api/v1/health` (public, no auth needed); then `docker logs nt-v3-manager` |
| `compose config` errors | `./scripts/preflight.sh` checks ports, secret files, compose syntax |
| docker.sock 403 from manager | Expected — Strict mode docker-socket-proxy denies writes; lifecycle ops go through PG `commands` table |
| Telegram alerts missing | `cat secrets/telegram_bot_token.secret` — empty file is the operator opting out |

Full table: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

---

## Where everything lives

| Concern | Path |
|---|---|
| Platform code | `nui/`, `ops/`, `runner/` |
| Operator strategies | `${STRATEGIES_DIR}` (host), `strategies.d/*.yml` (mount config) |
| Secrets | `secrets/*.secret` (gitignored, mode 600) |
| PG data | docker volume `nt-v3-postgres-data` |
| Backups | `./backups/nt_trading_*.sql.gz` |
| Logs | `./logs/<service>/`, container logs via `docker logs` |
| Schema migrations | `postgres/init/`, `postgres/rollback/` |
| Test suite | `tests/` (pytest) |
