# NT-V3 Troubleshooting Guide

> **How to use this guide:** find your symptom in the left column, follow the
> diagnosis steps, apply the fix. If nothing here matches, check the logs
> (`make logs-manager`) and search for the error string.
>
> **Current version:** `[3.1.16]`. See
> [CHANGELOG.md](../CHANGELOG.md) for the full release history. This guide
> covers symptoms in the current architecture only — see
> [`_archive/`](_archive/) for historical incident notes from older
> workstreams.

---

## Table of Contents

1. [Installation issues](#1-installation-issues)
2. [Stack start-up failures](#2-stack-start-up-failures)
3. [Dashboard issues](#3-dashboard-issues)
4. [Strategy / heartbeat issues](#4-strategy--heartbeat-issues)
5. [Data and display issues](#5-data-and-display-issues)
6. [Performance issues](#6-performance-issues)
7. [Database issues](#7-database-issues)
8. [Command issues](#8-command-issues)
9. [SDK issues](#9-sdk-issues)
10. [Log reference](#10-log-reference)
11. [Durability + backup issues](#11-durability--backup-issues)
12. [Telegram-relay issues](#12-telegram-relay-issues)
13. [WS-3 CDC translator + Redis issues](#13-ws-3-cdc-translator--redis-issues)
14. [Bridge actor reconciliation issues](#14-bridge-actor-reconciliation-issues)
15. [Strategy boot-time issues (Binance demo API)](#15-strategy-boot-time-issues-binance-demo-api)
16. [Market-cap data updater issues](#16-market-cap-data-updater-issues)
17. [DSN resolution failures](#17-dsn-resolution-failures)
18. [Alembic / schema_migrations ledger (A2.T3)](#18-alembic--schema_migrations-ledger-a2t3)
19. [Accounting coordinator and account headline](#19-accounting-coordinator-and-account-headline)

---

## 1. Installation issues

### "docker: command not found"

```
Cause:  Docker was not installed or install failed partway through.
Fix:    Re-run the bootstrap script and watch for errors.

    ./scripts/bootstrap.sh

    Verify:  which docker   (must print a path)
             docker --version
```

### "permission denied while trying to connect to the Docker daemon socket"

```
Cause:  Your user is not in the docker group.
Fix:
    sudo usermod -aG docker $USER
    newgrp docker        # refresh group in current shell (no logout needed)

    Verify:  docker ps   (should print empty table, not permission error)
```

### "Got permission denied" on macOS when running `./scripts/bootstrap.sh`

```
Cause:  Script is not executable.
Fix:
    chmod +x scripts/bootstrap.sh
    ./scripts/bootstrap.sh
```

### npm not found during bootstrap

```
Cause:  Node.js was not installed or PATH not updated.
Fix:
    # Ubuntu / Debian:
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt-get install -y nodejs

    Verify:  node --version   (must be 20.x or later)
             npm --version
```

---

## 2. Stack start-up failures

### Manager container exits immediately

```
Symptom: docker ps shows manager as "Exited (1)"
         docker logs nt-v3-manager-1 shows one of:

         FileNotFoundError: secrets/jwt_secret.secret
         FileNotFoundError: secrets/nautilus_ui_password.secret

Cause:   Secrets not generated yet.
Fix:     ./scripts/init-secrets.sh
         ./scripts/start.sh
```

### Port 8095 already in use

```
Symptom: docker logs nt-v3-manager-1:
         [ERROR] address already in use :::8095

Cause:   Another process (or stale container) is on port 8095.
Fix:
    # Identify the process:
    ss -tlnp | grep 8095
    # or: lsof -i :8095

    # Option A: kill the conflicting process
    kill <pid>

    # Option B: change NT-V3 port
    echo 'NT_V3_MANAGER_PORT=9095' >> .env
    ./scripts/start.sh
```

### Postgres container fails to start

```
Symptom: docker logs nt-v3-postgres-1:
         FATAL: data directory "/var/lib/postgresql/data" has wrong ownership

Cause:   Volume permissions mismatch (common after OS upgrade or uid change).
Fix:
    docker compose down
    docker volume rm nt-v3_postgres_data   # WARNING: destroys all data
    # Restore from backup before next step if you have live data.
    docker compose up -d
```

### "no space left on device" during image build

```
Cause:   Docker build cache or pulled layers filled the disk.
Fix:
    docker system prune -f        # remove stopped containers, dangling images
    docker builder prune -f       # clear build cache
    df -h /var/lib/docker         # verify free space
    ./scripts/start.sh
```

### preflight.sh shows [FAIL] for disk space

```
Symptom: preflight.sh output:
         [FAIL] < 20 GB free on /home/<user>/NT-V3 (have X GB)

Fix:
    # Free space first (see §6 Disk space below)
    # Or move the repo to a partition with more space
    mv ~/NT-V3 /data/NT-V3
    ln -s /data/NT-V3 ~/NT-V3
```

---

## 3. Dashboard issues

### Blank page after navigating to http://localhost:8095

```
Cause A:  Frontend JS not compiled.
Fix A:
    ./scripts/build-frontend.sh
    docker compose restart manager

Cause B:  Browser cached a stale bundle.
Fix B:    Hard refresh: Ctrl+Shift+R (Linux/Windows), Cmd+Shift+R (macOS).

Cause C:  Manager serving wrong static path.
Fix C:    docker logs nt-v3-manager-1 | grep "static"
          Verify WORKDIR and COPY paths in nui/manager/Dockerfile.
```

### "Login failed" / wrong password

```
Cause:  Password in secrets/ doesn't match what you're typing.
Fix:
    # Print the stored password (only do this on a trusted terminal):
    cat secrets/nautilus_ui_password.secret

    # Re-generate if lost:
    ./scripts/init-secrets.sh    # will prompt for new password
    docker compose restart manager
```

### JWT token expired — "session expired" banner on every page

```
Cause:  Access token TTL (15 min) or refresh token TTL (7 days) elapsed,
        or JWT secret was rotated.
Fix:    Log in again. Browser handles this automatically on next API call
        (it calls /token/refresh). If auto-refresh fails, hard reload.
```

### SSE events stop arriving (live data frozen)

```
Symptom: Positions table not updating, heartbeat indicator stale.
         Browser DevTools → Network → events endpoint shows no new messages.

Step 1: Is the EventSource connection still open?
    DevTools → Network → filter "events" → check Status column
    If "canceled" or missing: the browser closed the connection.
    Fix: reload the page.

Step 2: Is Postgres LISTEN thread alive?
    GET /api/v1/admin/upnl_stream_metrics
    Check "pg_listen_active": true

Step 3: Is the strategy sending NOTIFYs?
    docker exec -it nt-v3-postgres-1 psql -U nautilus -d nautilus \
        -c "LISTEN upnl_update;" &
    # Wait 30 s. If no notifications: strategy's bridge actor is down.
    # See §4 Strategy / heartbeat issues.

Step 4: Restart manager (resets LISTEN thread):
    docker compose restart manager
```

### Dashboard shows 0 strategies despite strategies being registered

```
Cause:  Postgres connection failed, or strategies table is empty.
Step 1: GET /api/v1/admin/health  →  check "postgres" field
Step 2: docker exec -it nt-v3-postgres-1 psql -U nautilus -d nautilus \
            -c "SELECT * FROM strategies;"
Step 3: If table is empty, the strategy's bridge actor never called register.
        Check strategy container logs for "NuiBridgeActor registered".
```

### Fonts not loading (dashboard uses fallback system font)

```
Cause:  Font files not found at /static/fonts/*.woff2
Fix:
    ls nui/manager/static/fonts/
    # Must contain: InterTight-Variable.woff2, Fraunces-Variable.woff2,
    #               JetBrainsMono-Variable.woff2
    # If missing, the files were not committed. Run:
    ./scripts/build-frontend.sh
    docker compose restart manager
```

---

## 4. Strategy / heartbeat issues

### Heartbeat shows "never received" for a strategy

```
Cause A:  Strategy container not started yet.
Fix A:    Start the strategy container.

Cause B:  Strategy started but bridge actor not configured.
Fix B:    Verify nui_bridge_actor is in the strategy's actors list.
          Check strategy logs for "NuiBridgeActor.on_start" message.

Cause C:  Strategy container can't reach Postgres.
Fix C:
    docker exec <strategy-container> pg_isready \
        -h postgres -U nautilus -d nautilus
    # If fails: add strategy container to nautilus_net
    docker network connect nautilus_net <strategy-container>

Note:     The 300-second grace period suppresses this alert for 5 minutes
          after strategy start. Wait before investigating.
```

### Heartbeat shows "stale" (was OK, now silent)

```
Cause:  Strategy container crashed or lost Postgres connection.
Step 1: docker ps | grep <strategy>   (is it running?)
Step 2: docker logs <strategy> --tail 100
Step 3: If postgres lost:
            docker compose restart postgres
            docker restart <strategy-container>
```

### Strategy stuck in "stopping" state

```
Cause:  NT trader.stop() did not complete (open orders preventing clean stop).
Fix:
    # Force exit all open positions first via dashboard or SDK:
    from nui.sdk.client import NTClient
    client = NTClient(...)
    client.force_exit_all("my_strategy-001")

    # Then stop:
    client.stop_strategy("my_strategy-001")

    # If still stuck after 60 s: restart the strategy container.
```

### `-1109` / `-1125` "invalid listen key" — many strategies on ONE Binance account

```
Cause:  Binance issues ONE user-data listenKey per ACCOUNT. Multiple strategies
        sharing one account's API key contend for one stream (key churn →
        -1125 INVALID_LISTEN_KEY; -1109 = BAD_ACCOUNT / "Invalid account").
Now:    Bounded on the current fleet — one strategy per container, on demo.
Later:  For scale / real capital isolation, run ONE Binance sub-account per
        strategy (own key → own listenKey → isolated margin surface; ZERO NT
        code change). Full evidence-backed design (Binance/Bybit/Coinbase) is
        PARKED at:  docs/SUBACCOUNT_ISOLATION_REFERENCE.md
        NOTE: sub-accounts are LIVE-ONLY (demo lacks /sapi/*) → gated on demo→live.
```

---

## 5. Data and display issues

### Initial historical backfill failed or stuck (3.1.18+, fresh deploy)

```
Symptom: Strategies boot against an empty PG; gates fail open / closed;
         dashboard shows 0 candles; data-updater logs include
         `INFO initial_backfill: Initial historical backfill finished
         with errors after NNNs.` or no completion line at all.

Diagnose:
  # 1. Inspect the sentinel
  docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "SELECT * FROM initial_backfill_log;"
  # status='completed' → done (look elsewhere for the empty-PG cause)
  # status='in_progress' → still running OR crashed mid-load
  # status='failed' → notes column lists which target(s) failed
  # row absent → script never started (PG unreachable at boot?)

  # 2. Read the worker's full log
  docker logs nt-v3-binance-data-updater 2>&1 | grep -A2 initial_backfill

Fix paths:
  # A. In_progress that's not actually running anymore (post-crash)
  FORCE=1 ./scripts/initial-backfill.sh

  # B. Failed — read the notes, then retry the failed targets only by
  # passing days for everything (existing rows skip via ON CONFLICT)
  FORCE=1 ./scripts/initial-backfill.sh

  # C. 5m target failed because of disk / API rate-limit pressure
  FORCE=1 INITIAL_BACKFILL_SKIP_5M=1 ./scripts/initial-backfill.sh
  # then later, when disk is provisioned:
  FORCE=1 INITIAL_BACKFILL_SKIP_5M=0 INITIAL_BACKFILL_DAYS_5M=90 \
      ./scripts/initial-backfill.sh

  # D. Sentinel row missing entirely + marketdata empty + container is up
  # → the worker should have run at startup; check the data-updater logs
  # for a PG-connect error (PG_MARKETDATA_DSN_FILE wrong path?)
```

The worker is gated by both the sentinel state AND the empty-tables check
(refuses to touch a populated DB unless `FORCE=1`). Full design in
[USER_GUIDE.md → Initial historical marketdata seed](USER_GUIDE.md#initial-historical-marketdata-seed-3118).

### Positions table shows no stop price or ATR

```
Cause:  Strategy is not publishing stop_price / atr fields in UPNL payload.
Fix:    Ensure nui_bridge_actor version matches NT-V3 3.0.0.
        In strategy logs, check that PositionChanged payload includes
        "stop_price" and "atr" keys.
```

### P&L shows "—" instead of numbers

```
Cause A:  Trade not yet closed (unrealised PnL only).
Cause B:  Stats endpoint returned null for that field.
Diagnosis: GET /api/v1/strategies/{sid}/stats → inspect JSON.
Fix:      If null: strategy has 0 closed trades — no stats to compute yet.
```

### Wrong timezone on timestamps

```
Cause:  Manager serialises all timestamps as UTC. Browser renders in local
        timezone. Discrepancy is expected if your local timezone ≠ UTC.
Fix:    This is by design. Dashboard dates are UTC.
```

### Regime / index / basis panels not showing

```
Cause:  These panels are gated to futures accounts via _isFuturesStrategy().
        Spot accounts do not show them.
Check:  GET /api/v1/strategies/{sid}/show_config
        Look for "account_type": "MARGIN" or "CASH".
        "CASH" = spot = regime/basis panels hidden.
```

---

## 6. Performance issues

### Dashboard slow to load (> 5 s for first paint)

```
Cause A:  Manager image was not pre-built (building on first start).
Fix A:    docker compose build manager   (pre-build image)

Cause B:  Postgres running many slow queries (missing indexes).
Fix B:    docker exec nt-v3-postgres-1 psql -U nautilus -d nautilus \
              -c "SELECT * FROM pg_stat_statements ORDER BY total_time DESC LIMIT 10;"
          Run: make pg-vacuum

Cause C:  Many strategies × many trades → large payload.
Fix C:    Paginate trade requests; use sid-specific endpoints.
```

### High CPU on manager container

```
Step 1: docker stats nt-v3-manager-1
Step 2: If CPU > 80% sustained:
        GET /api/v1/admin/upnl_stream_metrics
        Check "flush_calls_per_sec" — if > 100, the strategy is sending
        too many UPDATEs. Add coalescing in nui_bridge_actor.
Step 3: GET /api/v1/admin/sse_clients
        If > 50 SSE clients, each broadcast is expensive. Consider a CDN.
```

### High memory on manager container

```
Cause:  SSE queue buildup (slow client consuming events).
Step 1: GET /api/v1/admin/sse_clients → check "queue_depth" per client
Step 2: Disconnect idle SSE clients (reload the browser tab).
Step 3: Set a max queue depth: SSE_MAX_QUEUE_DEPTH=500 in docker-compose.yml
```

---

## 7. Database issues

### "relation does not exist" errors in manager logs

```
Cause:  Init SQL scripts did not run, or ran only partially.
Fix:
    # Re-run migrations:
    make pg-migrate

    # If that fails, re-initialise (destroys all data):
    docker compose down
    docker volume rm nt-v3_postgres_data
    docker compose up -d
```

### Postgres "max_connections" error

```
Symptom: psycopg2.OperationalError: FATAL: remaining connection slots are
         reserved for non-replication superuser connections.

Fix:
    # Option A: increase max_connections in docker-compose.yml:
    command: postgres -c max_connections=200

    # Option B: add PgBouncer as a connection pooler in front of Postgres.
```

### SQLite "database is locked"

```
Cause:  Multiple manager processes writing to the same SQLite file.
Fix:    Ensure only ONE manager container is running:
        docker ps | grep manager   (must show exactly one)
        If duplicate: docker compose up -d (Docker re-creates correctly)
```

---

## 8. Command issues

### Command returns {"status":"queued"} but no result arrives on SSE

```
Cause A:  Strategy bridge actor is down (can't receive NOTIFY).
Fix A:    See §4 heartbeat section. Restart strategy container.

Cause B:  SSE stream disconnected between command and result.
Fix B:    Reconnect SSE (reload page), then re-issue the command.

Cause C:  Command was consumed but NT rejected it silently.
Fix C:    Check strategy container logs for "CommandFailed" or "OrderRejected".
```

### "modify_stop" has no effect

```
Cause A:  Wrong field name — must be "new_sl" not "stop_price".
Fix A:    POST body: { "new_sl": 42500.0 }

Cause B:  NT OMS rejected the stop order (e.g., below liquidation price).
Fix B:    Check command_result SSE event for "status":"rejected" + reason.
```

### "force_exit" returns 404

```
Cause:  Trade ID not found. May have been closed already.
Fix:    GET /api/v1/strategies/{sid}/trades to confirm the trade exists.
        Refresh the dashboard — it may already be closed.
```

---

## 9. SDK issues

### NTClient raises `NTAuthError` on first call

```
Cause:  Password incorrect or manager not running.
Fix:
    # Verify manager is up:
    curl http://localhost:8095/api/v1/ping

    # Verify password:
    cat secrets/nautilus_ui_password.secret
```

### `stream_events()` generator stops after a few minutes

```
Cause:  HTTP connection timeout or TCP keepalive timeout.
Fix:    The SDK re-connects automatically. If your network has aggressive
        firewalls, set a shorter timeout:
        client.stream_events(timeout=60)   # reconnect every 60 s
```

### Requests fail with `SSLError`

```
Cause:  Self-signed cert on the manager (if using TLS in dev mode).
Fix:
    # Disable cert verification for dev only:
    client = NTClient(base_url="https://...", password="...", verify=False)

    # For production: add your cert to the trust store:
    client = NTClient(..., verify="/path/to/ca-bundle.crt")
```

---

## 10. Log reference

### Where to find logs

| Component | Command |
|-----------|---------|
| Manager (live) | `make logs-manager` |
| Postgres (live) | `make logs-postgres` |
| All containers | `make logs` |
| Manager (last 200 lines) | `docker logs --tail 200 nt-v3-manager-1` |
| Manager (last 5 minutes) | `docker logs --since 5m nt-v3-manager-1` |
| Archive (if configured) | `ls logs/archive/` |

### Important log patterns

| Log string | Meaning |
|-----------|---------|
| `[STARTUP] Manager healthy` | Manager started successfully |
| `[LISTEN] PG subscriber started` | Postgres LISTEN thread running |
| `[LISTEN] reconnecting` | PG connection dropped, retrying |
| `[SSE] client connected` | New browser connected |
| `[SSE] client disconnected` | Browser tab closed / navigated away |
| `[CMD] dispatch: <action>` | Command received and dispatched |
| `[CMD] result: <status>` | Command result received from strategy |
| `[WARN] heartbeat stale` | Strategy heartbeat not received in timeout |
| `[ERROR] pg_notify failed` | Postgres NOTIFY failed (check Postgres) |
| `[ERROR] auth failed` | Bad JWT token presented |
| `[CRITICAL]` | Fatal error — manager will likely exit |

### Enable debug logging

```yaml
# docker-compose.yml:
environment:
  LOG_LEVEL: DEBUG
```

Then: `docker compose up -d manager && make logs-manager`

Debug mode logs every SQL query, every SSE broadcast, and every NOTIFY event.
Use only for troubleshooting — it is very verbose.

---

## 11. Durability + backup issues

### `setup-host-dirs.sh` fails: "permission denied"

The script chowns directories via a throwaway Docker container so it doesn't
need host root. If Docker isn't running yet:

```bash
sudo systemctl start docker
bash scripts/setup-host-dirs.sh
```

If you ran `docker compose up -d` *before* `setup-host-dirs.sh`, PG already
created `data/postgres/` owned by UID 70 inside the volume. Fix:

```bash
docker compose down
sudo chown -R 70:70 data/postgres data/postgres-wal
sudo chown -R 1000:1000 backups relay_state logs
docker compose up -d
```

### Postgres fails to start: "permission denied on data directory"

The `./data/postgres/` bind-mount has the wrong owner. PG inside the
container runs as UID 70.

```bash
docker compose down
sudo chown -R 70:70 data/postgres data/postgres-wal
docker compose up -d postgres
```

Re-running `bash scripts/setup-host-dirs.sh` does the same thing without
needing `sudo`.

### `pg_dump` fails with "server version mismatch"

Symptom in `logs/backups/pg-backup.log`:

```
pg_dump: server version: 16.x; pg_dump version: 15.x
pg_dump: aborting because of server version mismatch
```

The manager image must include `postgresql-client-16` matching the PG server.
3.1.0+ ships this by default. If you've customised the Dockerfile and dropped
it, restore the install block:

```dockerfile
RUN install -d -m 0755 /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
       -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" \
       > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-client-16
```

Then `docker compose build manager && docker compose up -d`.

### `pg-backup.sh` fails: "ERROR: login failed HTTP 401"

The script reads the dashboard password from
`secrets/nautilus_ui_password.secret`. Check it matches the value the
manager actually accepts:

```bash
# Test login by hand
PASS=$(cat secrets/nautilus_ui_password.secret)
curl -s -X POST http://localhost:8096/api/v1/token/login \
     -H 'Content-Type: application/json' \
     -d "{\"password\":\"$PASS\"}" | python3 -m json.tool
```

If 403: the secret file doesn't match what the manager has hashed. Either
regenerate via `./scripts/init-secrets.sh` (resets all secrets — only safe
during initial deploy) or update `nautilus_ui_password.secret` to match the
real password and `docker compose restart manager`.

### `pg-backup.sh` fails: "ERROR: backup endpoint returned no path"

The manager's `/api/v1/admin/pg/backup` endpoint failed. Most common cause is
the manager can't write to `/backups/` because the bind-mount isn't there.
Verify:

```bash
docker compose exec manager ls -la /backups
# Expected: drwxr-xr-x  hourly  daily  weekly  ...
```

If `/backups/` doesn't exist, your compose is missing
`./backups:/backups:rw` for the manager service. 3.1.0+ ships this by
default; check you haven't dropped it in a local override.

### Cron entries from `install-backup-cron.sh` not firing

```bash
crontab -l | grep nt-v3-pg-backup        # 3 entries expected
tail -50 logs/backups/cron.log           # last run output
ps aux | grep cron                       # is cron daemon running?
sudo systemctl status cron               # Linux — should be "active (running)"
```

On macOS use `sudo launchctl list | grep cron`.

If cron is running but the entries don't fire: the `crontab -l` output
shows the entries but cron silently swallows them when the user has no
`MAILTO` and stderr can't write. The 3.1.0 installer redirects to
`logs/backups/cron.log` so this should be visible.

### Disk filling up faster than expected

```bash
du -sh data/postgres data/postgres-wal backups/
```

Expected steady-state:
- `data/postgres-wal/` < ~2 GB (daily prune trims old segments)
- `backups/` < ~10 GB (24×~450 MB hourly + 7 daily + 4 weekly)
- `data/postgres/` grows with write volume (~50 MB/day typical)

If `data/postgres-wal/` is bloated: the daily pruner isn't running. Check
`logs/backups/pg-backup.log` for daily-tier output and re-run manually:

```bash
bash scripts/pg-backup.sh daily
```

### "docker volume rm" accidentally removed PG data

In 3.1.0+ this is harmless — PG data is on a host bind-mount
(`./data/postgres/`), not in a Docker named volume. `docker volume rm` only
affects unrelated tmpfs-style volumes.

If you're upgrading from 3.0.x and your data is still in the old
`nt-v3-postgres-data` named volume, see
[OPERATIONS.md §4 Path B](sys_docs/OPERATIONS.md#path-b--data-dir-lost-or-corrupted)
for the migration path.

---

## 12. Telegram-relay issues

### "STALE_DATA age_hours=999" alerts on every cycle

The poller can't reach PG to read the freshness timestamps and falls back
to a sentinel. Check the relay has the DSN:

```bash
docker compose exec telegram-relay env | grep PG_MARKETDATA_DSN
```

Should print `PG_MARKETDATA_DSN_FILE=/run/secrets/pg_dsn`. If empty, your
compose is missing the env (3.1.0+ default) — restore and
`docker compose up -d telegram-relay`.

### Staleness alert + "OK" follow-up 3 minutes later

Threshold flap. The 3.1.0 thresholds bump max-age by +15 min (5 min
operator-perception buffer + 10 min realistic fetch latency). If your fetch
infra is slower than that, raise further in
`ops/telegram-relay/data_staleness_poller.py`:

```python
_MAX_AGE_1H = timedelta(hours=4, minutes=15)   # bump as needed
_MAX_AGE_6H = timedelta(hours=12, minutes=15)
_MAX_AGE_1D = timedelta(hours=25, minutes=15)
_MAX_AGE_FUNDING = timedelta(hours=1, minutes=15)
```

Then `docker compose restart telegram-relay`.

### 1d candles always "stale"

In 3.0.x the data-updater loop never fetched 1d candles, so the staleness
poller would alert every cycle once the seed data aged past 25 h. 3.1.0
adds a 01:45 UTC step:

```bash
grep "1d futures candles" ops/binance-data-updater/scripts/binance_data_refresh_loop.sh
```

If missing, you're on a stale loop script — re-pull or apply the patch
from the 3.1.0 commit.

### No alerts at all (relay seems alive)

`chat_id_store` is empty. 3.1.0+ falls back to a deploy-time secret bootstrap:

```bash
echo "<your_telegram_chat_id>" > secrets/telegram_chat_id.secret
docker compose restart telegram-relay
```

Without the bootstrap fallback, the operator has to `/start` the bot from
their Telegram client to populate the writable store.

### Three Telegram messages per command

Old compose was emitting `OPERATOR_COMMAND` for every audit row, including
intermediate states. 3.1.0 narrows the trigger to `cmd_executed:*` rows
only via `postgres/init/29_nui_audit_log_notify.sql`. Verify:

```bash
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
    -c "\d+ trg_nui_audit_log_notify" | head -20
```

If the trigger isn't there, run `./scripts/db-migrate.sh` to apply
migrations 29 + 30.

### Container `nt-v3-binance-data-updater` not restarting via auto-remediation

Auto-remediation was looking for V2-era container name
`at-binance-data-updater`. Fixed in 3.1.0
(`ops/telegram-relay/auto_remediation.py`). If you've forked the file,
update the constant.

---

## 13. WS-3 CDC translator + Redis issues

### CDC translator stuck on `connection already closed` after Postgres restart

```
Symptom:  nt-v3-cdc-translator logs show repeating
          "psycopg2.InterfaceError: connection already closed"
          and Redis stream `pending` count grows.

Verify:   docker exec nt-v3-redis redis-cli XINFO GROUPS \
              "trader-<TRADER_ID>:nautilus_msgbus"
          # If `pending` > 0 sustained, translator is broken.

Cause:    Translator held one long-lived psycopg2 connection through a PG
          restart. Old loop reused the dead connection without reconnect
          and only read ">" new messages — pending entries from before
          restart never replayed.

Fixed:    NT-V3 commit fa87455 ([3.1.16]). Translator now:
            - reconnects closed PG connections
            - drains pending entries with stream id 0 before reading new
            - rolls back quietly when rollback hits a closed connection
            - debug-logs tombstoned pending entries without flooding

Recovery: docker compose restart nt-v3-cdc-translator
          # On boot, the patched translator drains pending entries first.
          # Verify all 4 streams: pending=0 / lag=0
```

See [`CDC_TRANSLATOR_RUNBOOK.md`](sys_docs/CDC_TRANSLATOR_RUNBOOK.md) for the full
operator playbook (translator-lag alert, Redis crash recovery, "I don't
trust canonical right now" rebuild from `XGROUP DESTROY`).

### Translator handler logs `acked` but `position` table not updated

```
Symptom:  Bridge live_trades shows status=closed for a position;
          canonical "position" still shows ts_closed empty + non-zero qty.

Verify:   docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
              'SELECT id, signed_qty, ts_closed FROM "position";'
          # Compare against live_trades for same nt_position_id.

Cause:    NT-core never fired PositionClosed because position has dust
          residual below LOT_SIZE step (e.g. 0.00129 TON after 38.67
          exit on 38.67129 holding). Canonical correctly reflects
          NT-core's view; bridge's heuristic marked it closed.

Action:   This is a *true* state divergence at the venue level — there
          really is dust holding. Operator decision: manually close on
          venue (small dust write-off) or wait for the holding to be
          step-aligned again. Bridge `live_trades` row is informational
          only; trading will not be inadvertently re-opened on it.
```

### `nt-v3-redis` healthy but no streams

```
Symptom:  docker exec nt-v3-redis redis-cli KEYS "trader-*:nautilus_msgbus"
          returns empty.

Cause:    No strategy is currently configured with
          nt.message_bus.database.type: redis
          OR strategies haven't started/connected yet.

Verify:   For each strategy YAML:
            grep -A 5 "message_bus:" \
              Nautilus_Strategies/strategies/*/<strategy>_nt_config.yaml
          Look for: database: { type: redis }

Fix:      All 4 production strategies should have this stanza per
          [3.1.14]. If a new strategy doesn't, add:

            nt:
              message_bus:
                database:
                  type: redis
                encoding: msgpack
                autotrim_mins: 60
                use_trader_prefix: true
                use_instance_id: false
                streams_prefix: nautilus_msgbus
```

---

## 14. Bridge actor reconciliation issues

### `[NUIBridge] cache.positions_open() failed: Argument 'strategy_id' has incorrect type`

```
Symptom:  Strategy log shows ~1 occurrence per minute on every
          reconciliation cycle when the strategy holds open positions.

Verify:   docker logs nt-v3-<strategy> --since 1h \
              | grep -c "cache.positions_open() failed"

Cause:    Strategies repo had str() cast on _last_seen_nt_strategy_id
          before passing to cache.positions_open(strategy_id=...).
          NT-core's Cache requires StrategyId object, not str.
          Silent reconciliation failure; bridge couldn't enumerate
          open positions; live_trades misclassification possible.

Fixed:    Strategies commit 2409884 ([3.1.16]).
            strategies/shared/nui_bridge_actor.py:2836

Recovery: After deploying the fix, restart all 4 strategy containers
          sequentially. Verify post-restart count is 0.
```

### Bridge marks `live_trades` row closed when canonical still shows open

See [§13 — Translator handler logs `acked` but position table not updated](#13-ws-3-cdc-translator--redis-issues). The bridge↔canonical cross-writer reconciliation (added in `[3.1.15]`, see [`ARCHITECTURE.md`](sys_docs/ARCHITECTURE.md) §4.1.G) handles the inverse case (translator captured a close that the bridge missed during shutdown race). The dust-residual case is intentional behavior, not a bug.

---

## 15. Strategy boot-time issues (Binance demo API)

### Strategy declares `TradingNode: RUNNING` but engines never connect

```
Symptom:  Strategy log shows
          "WARN TradingNode: Timed out (120.0s) waiting for engines to
           connect and initialize"
          followed by
          "INFO TradingNode: RUNNING"
          but no further activity. NUIBridge stays at READY (never
          reaches RUNNING). No HEARTBEAT lines.

Verify:   time docker exec nt-v3-<strategy> python3 -c "
            import urllib.request, time
            t=time.time()
            with urllib.request.urlopen(
              'https://demo-api.binance.com/api/v3/exchangeInfo',
              timeout=300) as r: r.read()
            print(f'{time.time()-t:.1f}s')"
          # If > 60s, Binance demo cluster is throttling.

Cause:    NT-core's Binance Spot adapter calls /api/v3/exchangeInfo
          once at boot. Demo cluster occasionally throttles this
          endpoint to 120-220s (vs production 1.8-2.5s). When
          response > 120s timeout_connection, TradingNode declares
          RUNNING in degraded state and skips the actor on_start()
          lifecycle. NUIBridge never starts.

Workaround for slow window:
            Wait until demo speeds up, then restart cleanly. Probe
            latency before each restart attempt.

Permanent fix (per-config):
            Add to strategy YAML:
              nt:
                timeout_connection: 300.0
            Runner already supports this knob (Strategies repo
            run.py — verified during [3.1.16] gate work).

Recovery: docker compose -f docker-compose.yml \
            -f strategies.d/<strategy>.yml restart <strategy>
          Watch for instrument-load completion in logs:
            "Loaded N instruments" → "DataClient: Connected" →
            "ExecClient: Connected" → "NUIBridgeActor: RUNNING" →
            "[HEARTBEAT] equity=…"
```

### `OPS-PGBACKREST-001` — pgBackRest fails with `role "postgres" does not exist`

```
Symptom:  /opt/nt-v3/logs/backups/pgbackrest-diff.log shows
          "FATAL: role 'postgres' does not exist
           ERROR: [056]: unable to find primary cluster"
          backup-freshness alert: "LAST DIFF is N days old"

Cause:    postgres/pgbackrest.conf sets pg1-user=postgres and relies
          on local peer-auth. The official postgres image only
          auto-creates POSTGRES_USER (nt_trading_ops in NT-V3); the
          'postgres' PG role must be created separately. Pre-3.1.16
          this was not in versioned init scripts; if the role was
          ever lost (cluster recovery, manual drop), pgBackRest
          silently broke.

Fixed:    NT-V3 commit fbe16bf ([3.1.16]) — new init file
          postgres/init/02a_pgbackrest_role.sql creates the role
          idempotently on every cluster init.

Recovery (existing cluster missing the role):
            docker exec nt-v3-postgres psql -U nt_trading_ops -d postgres \
              -c "CREATE ROLE postgres WITH LOGIN SUPERUSER REPLICATION;"
            docker exec nt-v3-backup-scheduler sh -c \
              'DOCKER_HOST=tcp://nt-v3-backup-socket-proxy:2375 \
               /opt/scheduler-run.sh pgbackrest-diff \
               /opt/nt-v3/scripts/pgbackrest-diff-with-escalation.sh'
            # Verify:
            docker exec -u postgres nt-v3-postgres pgbackrest \
              --stanza=nt-v3 info | tail -5
```

### `OPS-BACKUP-001` — Backup-scheduler healthy but cron jobs not firing

```
Symptom:  /tmp/crond.alive is fresh inside the container, but no log
          files in /opt/nt-v3/logs/backups/ are being updated. Backups
          stop without any container restart.

Cause:    BusyBox crond silently ignores a crontab that is not
          root-owned + mode 0600. NT-V3's bind-mounted crontab is
          host-owned (1000:1000, 0664), so the in-container symlink
          must be re-copied as root:root / 0600 at entrypoint.

Fixed:    NT-V3 commit 71dc463 ([3.1.16]). Scheduler entrypoint:
            - copies crontab into /var/spool/cron/crontabs/root as
              root:root / 0600
            - healthcheck exits PID 1 on stale heartbeat (so
              restart: unless-stopped recovers)
            - validate-scheduler-crontab.sh now proves heartbeat
              execution (not just crond startup)
            - cold-archive.sh fails fast if existing archive
              directories are not writable by UID/GID 1000:1000

Verify:   docker exec nt-v3-backup-scheduler ls -la \
              /var/spool/cron/crontabs/root
          # Must show: -rw------- 1 root root ... root
          docker exec nt-v3-backup-scheduler cat /tmp/crond.alive
          # Must be fresh (within last 5 min — touched every */5 min by cron)

Recovery (if cron stopped firing on an old image):
            docker compose pull nt-v3-backup-scheduler
            docker compose up -d --force-recreate nt-v3-backup-scheduler
            # Verify next /5 min heartbeat update.
            # If hot-tier-trim's daily 05:30 UTC window was missed,
            # run manually:
            docker exec nt-v3-backup-scheduler sh -c \
              'DOCKER_HOST=tcp://nt-v3-backup-socket-proxy:2375 \
               /opt/scheduler-run.sh hot-tier-trim \
               /opt/nt-v3/scripts/hot-tier-trim.sh --dry-run'
            # If dry-run looks right, repeat with --real.
```

---

## 16. Market-cap data updater issues

### `market_caps` table stale — mcap ranks degraded for AT-V11-HO

```
Symptom:  AT-V11-HO monthly calibration falls back to static CIRCULATING_SUPPLY
          dict instead of live market-cap ranks. Check:

    docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
      -c "SELECT source, MAX(date) latest, COUNT(DISTINCT symbol) syms \
          FROM market_caps GROUP BY source ORDER BY latest DESC;"

    If coingecko and cmc_live rows show a date older than 3 days, the
    daily refresh is broken.

Root cause (2026-05-17 incident):
    secrets/cg_api_key.secret and secrets/cmc_api_key.secret were
    0-byte placeholder files. The refresh loop's _load_secret_to_env()
    checks -s (non-empty) before exporting the env var, so CG_API_KEY
    and CMC_API_KEY were never set. The CoinGecko script exits 1 on
    missing key; _run_optional() swallowed the failure with a single
    WARN log line — no Telegram alert, no health-event escalation.
    The CMC script returned exit 0 silently, producing no log at all.

Diagnose:
    # Check whether the secret files are populated:
    wc -c secrets/cg_api_key.secret secrets/cmc_api_key.secret
    # Both must show > 0 bytes.

    # Check container logs for the pattern:
    docker logs nt-v3-binance-data-updater 2>&1 \
      | grep -E "(CG_API_KEY|CMC_API_KEY|market caps|WARN|ERROR)"
```

**Fix — step by step:**

```bash
# 1. Write keys (CoinGecko Demo key: coingecko.com/en/developers/dashboard
#                CMC Basic key:      coinmarketcap.com/api)
echo -n "CG-xxxxxxxxxxxxxxxxxxxx" > secrets/cg_api_key.secret
echo -n "your-cmc-key-here"       > secrets/cmc_api_key.secret
chmod 600 secrets/cg_api_key.secret secrets/cmc_api_key.secret

# 2. Restart the updater so the loop re-reads the now-populated files.
#    Note: the Docker *service* name is binance-data-updater (no nt-v3- prefix).
#    The *container* name is nt-v3-binance-data-updater.
cd /home/neelesh/NT-V3
docker compose restart binance-data-updater

# 3. Verify keys are readable inside the container:
docker exec nt-v3-binance-data-updater \
  sh -c 'test -s /run/secrets/cg_api_key && echo "CG: OK" || echo "CG: EMPTY"'
docker exec nt-v3-binance-data-updater \
  sh -c 'test -s /run/secrets/cmc_api_key && echo "CMC: OK" || echo "CMC: EMPTY"'

# 4. Trigger CoinGecko fetch immediately (don't wait for 01:30 UTC).
#    docker exec spawns a new process that does NOT inherit the loop's env vars,
#    so the key must be passed explicitly with -e:
docker exec \
  -e CG_API_KEY="$(cat secrets/cg_api_key.secret)" \
  nt-v3-binance-data-updater \
  python3 /app/scripts/fetch_daily_mcap_cg.py

# 5. Verify CoinGecko write:
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
  -c "SELECT source, MAX(date) latest, COUNT(DISTINCT symbol) syms \
      FROM market_caps GROUP BY source ORDER BY latest DESC;"
# coingecko row should show today's date with ~900 symbols.

# 6. Restart AT-V11-HO to re-calibrate with fresh mcap data:
docker restart nt-v3-at-v11-ho
docker logs nt-v3-at-v11-ho -f 2>&1 \
  | grep -E "(mcap|Mcap|market_cap|calibrat|long_cands|short_cands)"
```

---

### CMC fetch crashes: `PermissionError: /app/data/marketcap`

```
Symptom:  fetch_daily_mcap.py traceback ends with:
          PermissionError: [Errno 13] Permission denied: '/app/data/marketcap'

Cause:    fetch_live_mcap_cmc.py writes an intermediate CSV to
          /app/data/marketcap/ before returning its DataFrame.
          The updater container has a read-only root filesystem;
          /app/data/ does not exist as a writable bind-mount.
          mkdir /app/data/marketcap inside the container fails.

Permanent fix (next image rebuild):
    Add to ops/binance-data-updater/Dockerfile:
        RUN mkdir -p /app/data/marketcap

Immediate workaround — monkey-patch DATA_DIR to /tmp before calling the script:
```

```bash
docker exec -i \
  -e CMC_API_KEY="$(cat secrets/cmc_api_key.secret)" \
  nt-v3-binance-data-updater \
  python3 - <<'PYEOF'
import sys, pathlib
sys.path.insert(0, '/app/scripts')
import fetch_live_mcap_cmc as m
m.DATA_DIR = pathlib.Path('/tmp/marketcap')
m.LIVE_CSV = m.DATA_DIR / 'live_mcap_cmc.csv'
m.HIST_CSV = m.DATA_DIR / 'cmc_mcap.csv'
m.DATA_DIR.mkdir(parents=True, exist_ok=True)
from fetch_daily_mcap import fetch_and_persist
fetch_and_persist()
PYEOF
```

```
The CSV is written to the container's ephemeral /tmp (tmpfs, writable).
The important write — INSERT INTO market_caps — still goes to PostgreSQL.
```

---

### `docker compose restart nt-v3-binance-data-updater` — "no such service"

```
Cause:  docker compose service names do not carry the nt-v3- container prefix.

Correct commands:
    docker compose restart binance-data-updater   # restart via compose
    docker restart nt-v3-binance-data-updater     # restart by container name

Service name reference (from docker-compose.yml top-level keys):
    binance-data-updater   → container: nt-v3-binance-data-updater
    postgres               → container: nt-v3-postgres
    manager                → container: nt-v3-manager
    redis                  → container: nt-v3-redis
    telegram-relay         → container: nt-v3-telegram-relay
    cdc-translator         → container: nt-v3-cdc-translator
    backup-scheduler       → container: nt-v3-backup-scheduler
```

---

### `docker exec ... python3 script.py` — "CG_API_KEY not set" after restart

```
Symptom:  Container was restarted with correct secrets, but running a script
          via docker exec still prints "CG_API_KEY not set".

Cause:    The refresh loop (binance_data_refresh_loop.sh) loads secrets into
          env vars via _load_secret_to_env() at loop startup and exports them
          into the shell process running as PID 1. docker exec spawns a new
          process that does NOT inherit those exports.

Fix:      Always pass the key explicitly when using docker exec:

    docker exec \
      -e CG_API_KEY="$(cat secrets/cg_api_key.secret)" \
      nt-v3-binance-data-updater \
      python3 /app/scripts/fetch_daily_mcap_cg.py

    docker exec -i \
      -e CMC_API_KEY="$(cat secrets/cmc_api_key.secret)" \
      nt-v3-binance-data-updater \
      python3 - < my_wrapper.py
```

---

### Known gaps to fix (tracked)

```text
1. [FIXED 2026-05-17 commit 9c0b9f9] fetch_daily_mcap.py:71 returned exit 0
   on missing CMC_API_KEY. Changed `return 0` to `sys.exit(1)`.

2. ops/binance-data-updater/Dockerfile is missing:
       RUN mkdir -p /app/data/marketcap
   Without it, the CMC script requires the monkey-patch workaround above
   on every fresh container. Fix on next image rebuild.

3. [FIXED 2026-05-17 commit 52947d3] scan_marketdata_gaps.py now checks
   market_caps freshness: warns if MAX(date) < today - 1d.

4. _run_optional() in binance_data_refresh_loop.sh has no escalation
   for repeated failures. A job can fail for weeks with only a single
   WARN per day. Fix: count consecutive failures per job tag and emit
   a health_events INSERT or Telegram alert after N failures.
```

---

## 17. DSN resolution failures

NT-V3 platform code (manager + ops/* containers) and strategies (after
A2.T2 NS-side migration lands) resolve PostgreSQL DSNs via a canonical
resolver at [`nui/sdk/dsn.py`](../nui/sdk/dsn.py). When a container can't
connect to PG, the cause is almost always one of the following.

For background on the resolver design + the ε pattern (canonical source +
sync + drift gate) see
[DEPLOYMENT.md §15](DEPLOYMENT.md#15-adding-a-new-ops-service-that-needs-pg-access) and
[STRATEGY_DEPLOYMENT.md §15](STRATEGY_DEPLOYMENT.md#15-pg-dsn-access-from-strategy-code-aud-025-closure-2026-05-25).

### "DSNUnresolvedError: PostgreSQL DSN not configured for kind='trading_ops'"

The container couldn't find any DSN. The error message lists exactly what
was tried (env files, secret paths, env vars) — read it.

```
Cause:   The secret isn't mounted, OR the env var pointing at the secret
         isn't set, OR the secret file is empty / unreadable.
Fix:     1. Identify the container from the [hostname] prefix in the error.
         2. Inspect what's mounted + what's set:

    docker exec <container> ls -la /run/secrets/
    docker exec <container> env | grep -E "_DSN(_FILE)?="

         3. Verify against docker-compose.yml — the service block must
            declare both the env var AND the secret mount. The
            tests/test_dsn_provisioning.py CI gate enforces this for the
            known 4 ops services; for a 5th service see DEPLOYMENT.md §15.

         4. If everything looks correct, manually read the secret file:

    docker exec <container> sh -c 'cat $POSTGRES_DSN_FILE'

            Empty output → re-generate the secret via
            ./scripts/init-secrets.sh, then `docker compose up -d` to
            re-mount.
```

### Container crash-loops with "ModuleNotFoundError: No module named 'dsn'"

A code-side import of `from dsn import resolve_dsn` is failing because
`dsn.py` isn't in the container's image FS.

```
Cause:   You added a new ops service that imports the canonical resolver
         but skipped Step 2 / Step 3 of DEPLOYMENT.md §15. The build
         context doesn't include dsn.py.
Fix:     1. Confirm dsn.py exists in the build context on the host:

    ls ops/my-new-service/dsn.py
    # If missing:
    bash scripts/sync_dsn_resolver.sh

         2. Confirm the Dockerfile COPYs it:

    grep "dsn.py" ops/my-new-service/Dockerfile

            If missing, add: `COPY dsn.py /app/dsn.py`

         3. Rebuild + restart:

    docker compose build my-new-service
    docker compose up -d --no-deps my-new-service

         4. Confirm dsn.py is now in the image:

    docker exec nt-v3-my-new-service ls -la /app/dsn.py
```

### CI fails: "DSN resolver drift detected: ops/.../dsn.py diverged from canonical"

The drift gate is doing its job — one of the 4 deployment copies of
`dsn.py` no longer matches `nui/sdk/dsn.py`.

```
Cause:   Someone edited a deployment copy directly instead of editing
         the canonical, OR a merge conflict resolved by picking the wrong
         side, OR a commit landed without running the pre-commit hook
         (e.g. from a machine without pre-commit installed).
Fix:     Regenerate all deployment copies from the canonical:

    bash scripts/sync_dsn_resolver.sh
    git add nui/manager/dsn.py \
            ops/telegram-relay/dsn.py \
            ops/health-monitor/dsn.py \
            ops/binance-data-updater/scripts/dsn.py
    git commit --amend --no-edit
    git push --force-with-lease  # only if you own the branch

         Prevent recurrence: install the pre-commit hook locally so the
         sync runs automatically on every commit touching
         nui/sdk/dsn.py:

    pip install pre-commit
    pre-commit install
```

### Manager logs "PostgreSQL connectivity verified" but a specific endpoint 503s with "no DSN configured"

The `/admin/pg/backup` endpoint uses `resolve_dsn("trading_ops")` which
raises on miss; an HTTPException 503 means the resolver couldn't find a
DSN even though the manager itself has one.

```
Cause:   The resolver runs in the manager's request handler thread, not
         at startup. If the secret file was deleted or unmounted AFTER
         manager startup, the runtime read fails.
Fix:     docker exec nt-v3-manager ls -la /run/secrets/pg_dsn

         If missing, restart manager to re-mount the secret:

    docker compose up -d --no-deps manager
```

### Health-monitor: "POSTGRES_DSN not configured — skipping freshness check"

Logged at WARNING level — the health-monitor container booted without a
DSN. PG freshness checks + stablecoin canary monitoring are disabled but
the container itself runs.

```
Cause:   Same as the DSNUnresolvedError case above but the health-monitor
         uses resolve_dsn_or_none (returns None on miss → guarded fallback),
         so it logs a warning + continues rather than crashing.
Fix:     1. docker exec nt-v3-health-monitor env | grep POSTGRES_DSN_FILE
         2. docker exec nt-v3-health-monitor ls -la /run/secrets/pg_dsn
         3. If either is missing/empty, fix docker-compose.yml (env or
            secrets: block for the health-monitor service) and restart:

    docker compose up -d --no-deps health-monitor
```

### Strategy container: "Universe discovery returned 0 symbols"

Pre-existing pattern (long predates A2.T2 closure) — strategy's
`discover_symbols_from_pg("")` failed because the DSN was empty.

```
Cause:   Strategy passed an empty DSN to discover_symbols_from_pg() — e.g.
         using `self.cfg.pg_dsn or ""` instead of letting the function
         auto-resolve.
Fix:     Strategy code should call discover_symbols_from_pg() with NO args
         (or pass the result of read_pg_dsn() / resolve_dsn_or_none("strategy")).
         See ~/.claude/projects/-home-neelesh/memory/feedback_pg_dsn_resolution.md
         for the canonical pattern.

         For new strategies, prefer the canonical resolver:

    from sdk.dsn import resolve_dsn_or_none
    dsn = resolve_dsn_or_none("strategy") or ""

         The legacy read_pg_dsn() from strategies.shared.universe_discovery
         still works — it's a thin wrapper.
```

### "DSNUnresolvedError" appears in logs of one container but not another

Each container resolves its own DSN — different containers can be in
different states. The error prefix `[hostname]` identifies the failing
one.

```
Cause:   Per-container DSN provisioning is independent (different secrets,
         different env vars per service in docker-compose.yml). One
         container's secret can be misconfigured without affecting others.
Fix:     Use the [hostname] prefix in the error to identify the failing
         container, then run the docker-compose.yml inspection above just
         for that service. The tests/test_dsn_provisioning.py CI gate is
         the canonical reference for which env var + secret each service
         is supposed to have.
```

## 18. Alembic / schema_migrations ledger (A2.T3)

Failures introduced by AUD-021 + AUD-023 closure (commits c350344, 227ef26,
fb5694a, a8a67b7). The manager refuses to serve traffic if the DB's
`alembic_version.version_num` differs from the head bundled in the manager
image; this section covers the three operator-facing states and their
recovery commands.

### Manager exits with `[alembic] alembic_version table empty`

```
RuntimeError: [alembic] alembic_version table empty — first-run state
after A2.T3 deploy. Run `./scripts/init-db.sh` from the repo root so
postgres/init/02c_alembic_baseline_stamp.sql applies; the 'stamp
001_baseline' row will then exist and the manager will boot.
(expected_head='001_baseline')
```

Case A of `assert_alembic_at_head()`. The DB pre-dates A2.T3 — the
`alembic_version` table is either missing entirely or empty. Happens
exactly once per cluster, the first time a manager image with
A2.T3 boots against a previously-bootstrapped PG volume.

```
Cause:   postgres/init/02c_alembic_baseline_stamp.sql wasn't applied yet.
         The postgres docker entrypoint only runs init/*.sql on FIRST
         volume boot; existing clusters keep the old init state until
         init-db.sh re-applies the new files.
Fix:     1. cd <repo-root>
         2. ./scripts/init-db.sh
            (re-applies all 37 init files; only 00a_/02b_/02c_ have any
            real effect against an existing-schema cluster — the rest
            are idempotent no-ops under their IF NOT EXISTS guards.)
         3. docker compose up -d --force-recreate manager
            Boot now finds alembic_version='001_baseline' and proceeds.
```

### Manager exits with `[alembic] DB head '<X>' is unknown to this manager image`

```
RuntimeError: [alembic] DB head '002_foo' is unknown to this manager
image (expected_head='001_baseline'). The manager image appears to have
rolled back past the DB's current migration. Either roll the image
FORWARD again, or run `alembic -c /app/alembic/alembic.ini downgrade
001_baseline` to intentionally regress the DB.
```

Case B. The manager image was rolled back to a version that doesn't
include the migration the DB has already applied. Common causes: pinned
manager tag rolled back without an `alembic downgrade`; deploy of an
older image during incident response.

```
Cause:   Manager image is behind DB's current alembic_version. Image
         knows revisions {001_baseline}; DB head is e.g. 002_foo.
         The manager refuses to serve because schema may have a NOT
         NULL column / new index / new constraint that the older code
         doesn't understand.
Fix:     Two paths — DO NOT mix them:

         A) Roll the image forward (preferred — preserves DB state):
            docker compose pull manager     # or rebuild from newer source
            docker compose up -d --force-recreate manager

         B) Intentionally regress the DB (rare — destroys schema work):
            docker compose exec manager alembic \
              -c /app/alembic/alembic.ini downgrade 001_baseline
            # then restart manager.
            WARNING: B drops any data added BY the rolled-back schema
            (e.g. a new NOT NULL column gets dropped, taking its values).
            Use only if you're SURE no prod data depends on the new schema.
```

### Manager exits with `[alembic] DB head '001_baseline' != expected '002_foo'`

```
RuntimeError: [alembic] DB head '001_baseline' != expected '002_foo'.
Run `alembic -c /app/alembic/alembic.ini upgrade head` before starting
the manager (or run `./scripts/init-db.sh` if you're on a fresh-volume
bootstrap).
```

Case C. Manager image is AHEAD of the DB — typical of a deploy where the
operator pushed a new manager image with a `002_*.py` migration but forgot
to apply the migration to prod.

```
Cause:   Manager image bundles a newer Alembic head than the DB has.
         Deploy ordering inverted (image first, migration second).
Fix:     1. docker compose exec manager alembic \
              -c /app/alembic/alembic.ini upgrade head
         2. docker compose restart manager
            (Or, on a fresh-volume bootstrap: ./scripts/init-db.sh.)
         3. Update the deploy runbook so future PRs apply migrations
            BEFORE rolling the manager image.
```

### `./scripts/init-db.sh` exits non-zero with a psql error

The `ON_ERROR_STOP=1` hardening (AUD-021 closure) means any failing
init file now halts the script loudly. The pre-A2.T3 behaviour was to
swallow these errors silently.

```
Symptom:   ERROR:  syntax error at or near "TABL"
           FAILED: 38_my_new_feature.sql (exit non-zero — see psql output above)
           Fix the file and re-run init-db.sh, OR pass
           --skip-file 38_my_new_feature.sql to bypass.

Cause:    A new init file has a syntax error, or an old init file has
          a non-idempotent statement that re-fires under ON_ERROR_STOP=1
          (Commit 0 of A2.T3 fixed 6 of these — if you see a new one,
          report it).
Fix:      Option A (preferred — fix the file):
          1. Read the psql error and fix postgres/init/<NN_name.sql>
          2. ./scripts/init-db.sh

          Option B (emergency — skip the broken file):
          1. ./scripts/init-db.sh --skip-file <NN_name.sql>
             (Use only if the file is non-critical for service boot;
             schema_migrations will be missing that file's row.)
          2. File a follow-up ticket to fix the underlying bug.
```

### `pytest tests/test_schema_migrations_drift.py` fails locally

```
Symptom:  tail INSERT's checksum is 'abc123', but md5(body) is 'def456'.
          Run scripts/sync_schema_migrations_checksums.sh to refresh.

Cause:    Someone edited an init file without running the sync script
          (the pre-commit hook should auto-run; missing hook means
          either pre-commit isn't installed or the operator bypassed
          --no-verify).
Fix:      bash scripts/sync_schema_migrations_checksums.sh
          git add postgres/init/*.sql
          # commit; CI will pass.
```

### `alembic` cmd: `ModuleNotFoundError: No module named 'sdk'`

The bundled `alembic/env.py` imports `sdk.dsn.resolve_dsn` to set the
sqlalchemy.url. If you run `alembic` from outside the manager container
or repo root, the path bootstrap can't find `sdk/`.

```
Cause:    sys.path doesn't include /app/sdk (inside container) or
          <repo>/nui/sdk (host).
Fix:      Run from one of the two known-good contexts:
          A) Inside the manager container:
             docker compose exec manager alembic -c /app/alembic/alembic.ini current
          B) From the repo root on host (less common):
             cd <repo-root>
             alembic -c alembic/alembic.ini current
             (Requires alembic + sqlalchemy + canonical sdk.dsn deps
             installed in your host venv.)
```

### PG volume restored from pre-A2.T3 pgBackRest backup

The restored cluster has neither `alembic_version` nor `schema_migrations`.
Manager boot fails with Case A.

```
Cause:    Backup pre-dates A2.T3.
Fix:      1. Verify postgres container is up + healthy.
          2. ./scripts/init-db.sh
             (re-applies all 37 init files; the IF NOT EXISTS guards
             across 32/37 idempotent files no-op against existing data,
             the new ledger files populate fresh.)
          3. docker compose restart manager.
```


### Stale orphan-open rows in `live_trades` (NUIBridge cold-start-guard blocked)

**Symptom**: dashboard shows positions marked "unmanaged" (or similar
not-attributable label) for a strategy whose Binance account actually
has zero open positions. The strategy's `[HEARTBEAT]` log line shows
`open=0/N` but `SELECT count(*) FROM live_trades WHERE strategy_id=...
AND status='open'` returns > 0.

The NUIBridge actor's reconciliation log gives the explicit reason:

```
[NUIBridge] orphan-close skipped (cold-start guard): no admitted cache
rows but N PG rows open for <strategy_id> (raw cache had 0 entries,
all filtered out by stablecoin/log-truth gates) -- no admitted-cache
observation yet; will retry next cycle
```

This means PG has stale "open" rows from a prior crash-loop cycle, the
strategy's NT cache has zero entries the bridge considers admitted (e.g.
all entries were stablecoin pairs filtered by the bridge's safety
gates), and the bridge's cold-start guard correctly refuses to mass-
close PG rows without an admitted-cache observation to corroborate.
The guard exists to prevent closing real live positions during a
partial cache rehydration; with a chronic empty admitted cache (S11
SPOT stablecoin-heavy universe is the canonical hit), the guard
self-blocks indefinitely.

#### Recovery (requires human verification of Binance state)

The fix is to manually mark the PG rows `closed_orphan` AFTER the
operator verifies the venue is truly empty. Do NOT skip the verification
step — if Binance actually has open positions and we mark them
`closed_orphan`, the strategy will re-enter them on its next signal
and the PnL accounting drifts.

```bash
# Step 1: enumerate the stale rows.
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT id, symbol, entry_ts, entry_price, qty, recon_status
   FROM live_trades
   WHERE strategy_id='ns4dca_ctl_binance_nt' AND status='open'
   ORDER BY entry_ts"
```
Expected output: rows like
```
 id | symbol |           entry_ts            | entry_price |   qty    |   recon_status   
----+--------+-------------------------------+-------------+----------+------------------
  9 | SPK    | 2026-05-17 07:05:46.307546+00 |    0.033286 |    0.004 | cache_projected
  8 | SAHARA | 2026-05-17 07:05:46.307546+00 |     0.04194 |    0.616 | confirmed
  7 | RIF    | 2026-05-17 07:05:46.307546+00 |      0.0741 |    0.653 | confirmed
 10 | BABY   | 2026-05-18 01:15:11.155+00    |   0.0197590 |     0.09 | confirmed
 11 | STG    | 2026-05-20 02:18:08.646628+00 |   0.1666017 | 602.0973 | cache_qty_synced
(5 rows)
```

```bash
# Step 2: cross-check strategy heartbeat — it should report `open=0/N`,
# meaning the strategy itself sees zero open positions in its own cache.
docker logs nt-v3-ns4dca-ctl --tail 5 2>&1 | grep HEARTBEAT | tail -2
```
Expected output: every HEARTBEAT line ends with `open=0/15` (the second
number = max_open_trades from the strategy's YAML).
```
2026-05-26T17:42:55  INFO  [HEARTBEAT] equity=$400.00 open=0/15 bars=12045 btc_bull=False
```

```bash
# Step 3 (MANDATORY): verify Binance venue is genuinely empty.
# For SPOT strategies (e.g. ns4dca-ctl):
docker exec nt-v3-ns4dca-ctl python3 -c "
import os, json, urllib.request, urllib.parse, hmac, hashlib, time
ts = int(time.time() * 1000)
qs = urllib.parse.urlencode({'timestamp': ts, 'recvWindow': 5000})
secret = open('/run/secrets/binance_api_secret').read().strip().encode()
sig = hmac.new(secret, qs.encode(), hashlib.sha256).hexdigest()
url = 'https://demo-api.binance.com/api/v3/account?' + qs + '&signature=' + sig
req = urllib.request.Request(url, headers={
    'X-MBX-APIKEY': open('/run/secrets/binance_api_key').read().strip(),
})
acct = json.loads(urllib.request.urlopen(req, timeout=10).read())
nonzero = [b for b in acct['balances'] if float(b['free']) > 0 or float(b['locked']) > 0]
print(json.dumps(nonzero, indent=2))
"
```
Expected output: only `USDT` (and possibly `BNB` for fees) with non-
zero balances. If any of the symbols from Step 1 (`SPK`, `SAHARA`,
`RIF`, `BABY`, `STG` in this example) appear with non-zero quantity,
the venue still has those positions — DO NOT proceed with Step 4.
Instead, root-cause why the cache isn't reflecting them.

For futures strategies, swap `/api/v3/account` for
`/fapi/v2/positionRisk` against `https://demo-fapi.binance.com`.

```bash
# Step 4: ONLY AFTER Step 3 confirms venue is empty — flip the rows to
# closed_orphan with an explicit recon_status that names the cleanup
# event date so future audits can trace why.
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "UPDATE live_trades
   SET status='closed_orphan',
       exit_ts=NOW(),
       exit_ts_ns=(EXTRACT(EPOCH FROM NOW())*1e9)::BIGINT,
       recon_status='cold_start_drained_YYYY_MM_DD',
       recon_ts=NOW(),
       reason='manual cleanup: NUIBridge cold-start guard blocked auto-close; operator verified Binance has 0 open positions'
   WHERE strategy_id='<strategy_id>' AND status='open'
   RETURNING id, symbol, status, recon_status"
```
Expected output: one `RETURNING` row per orphan, ending with
`UPDATE <count>`. Substitute `YYYY_MM_DD` with the cleanup date (this
becomes the audit-trail tag operators search on later).

```bash
# Step 5: verify zero `open` rows remain.
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT status, recon_status, count(*)
   FROM live_trades
   WHERE strategy_id='<strategy_id>'
   GROUP BY status, recon_status
   ORDER BY status"
```
Expected output: no rows with `status='open'`. The 5 newly-closed rows
should show as `status='closed_orphan'` with the cleanup
`recon_status` tag.

#### Why this happens (and the long-term fix)

The NUIBridge cold-start guard is correct — it refuses to risk closing
live positions on partial cache state. The guard self-blocks for
stablecoin-heavy SPOT strategies because the bridge's stablecoin
filter strips every cache entry, leaving zero admitted observations.

The long-term fix (per `feedback_long_term_fixes.md`) is to relax the
guard so it admits at least one cache observation per heartbeat cycle
even when all entries are stablecoins (just enough signal to permit
orphan-close; not enough to permit trading). Track in
`strategies/shared/nui_bridge_actor.py` orphan-close logic. Until that
ships, this Step 1–5 manual cleanup is the recovery.

#### Audit trail

The `recon_status='cold_start_drained_YYYY_MM_DD'` tag makes these
manual cleanups greppable later. Operators investigating
"what happened to position X" can run:
```bash
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT * FROM live_trades WHERE recon_status LIKE 'cold_start_drained%' ORDER BY exit_ts DESC LIMIT 20"
```
and see every orphan ever drained by hand, with the timestamp band of
when each cleanup happened.

---

## 19. Accounting coordinator and account headline

### Account headline is `STALE`, `MISSING`, or `RECONSTRUCTING`

These states are fail-closed display states, not zero balances. Phase 1 never
falls back to a per-strategy sum as account authority.

```bash
docker compose ps accounting-coordinator
docker compose logs --tail=200 accounting-coordinator
curl -sS -H "Authorization: Bearer <token>" \
  http://localhost:8095/api/v1/account-state
```

Check `status`, `pool.eligibility_state`, `pool.ineligibility_reason`,
`epoch.state`, `freshness.age_s`, `source_event_time`, and `fetched_at`.

| State | Likely cause | Safe action |
|---|---|---|
| `MISSING` | Mode is `off`, namespace/DSN/credential is absent, or no complete snapshot exists | Verify injected configuration and secret files; do not enter a manual balance |
| `STALE` | Account/income read failed, latest fetch is over 30 seconds old, or epoch is blocked | Inspect the first coordinator error and Binance reachability; retain the existing epoch |
| `RECONSTRUCTING` | Expected Phase 1 state: the approved fixed-cutoff replay epoch exists but is deliberately not active | Check that income coverage advances; do not manually create, activate, reset, or tie out an epoch |
| `INVALID MODE` | USDT asset row or Futures Single-Asset Mode was not proven | Correct the Binance account mode through the approved venue procedure; never override the database state |

The coordinator polls about every five seconds. Repeated restarts are not a
repair for invalid evidence and are not authorized by this guide. If a database
session fails, the runtime discards it and reconnects; the next leader resumes
the same epoch with an overlap window.

### Coordinator is healthy but reports `follower`

This is expected when another instance owns the pool's PostgreSQL advisory
lock. A follower performs no signed Binance read and no accounting write.
Identify the active leader before treating this as an incident. Never terminate
a healthy leader merely to make a particular instance lead. Session loss
releases the lock automatically and permits failover.

### `RECONSTRUCTING` persists after a successful or empty income fetch

This is expected in Phase 1. For an eligible Binance Futures USDT pool, the
coordinator calls the database-owned
`public.ensure_approved_accounting_epoch(pool_id)` function. That
`SECURITY DEFINER` function can only create or return the approved
`VENUE_INCOME_REPLAY` epoch in `RECONSTRUCTING` state with cutoff
`2026-10-22 19:11:53+00`. It does not seed a wallet and exposes no activation,
reset, or tie-out operation.

Check `accounting_ingestion_watermarks.cursor_event_time` as the
income-covered-through cursor. A successful empty window advances it to the
window end; the next cycle re-reads only the five-minute overlap and never
crosses the fixed cutoff. A cursor that advances with no new event rows is
therefore healthy evidence coverage, not data loss. Investigate only when the
cursor or snapshots become stale, the approved epoch fields differ, or the
coordinator reports an error.

### Coordinator cannot authenticate to PostgreSQL

The coordinator requires `secrets/accounting_dsn.secret`, containing the
`accounting_coordinator` login. The manager separately requires
`secrets/accounting_manager_dsn.secret`, containing the read-only
`accounting_manager` login; Compose mounts it into the manager as
`/run/secrets/accounting_dsn`. Revision 011 must exist before the normal
credential/grant workflow:

```bash
./scripts/provision-db-credentials.sh --verify
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT version_num FROM alembic_version"
```

Expected schema head includes `011_accounting_observation`. The no-login
capabilities are `accounting_ingest` and `accounting_reader`; the coordinator
receives both. `accounting_manager` and `relay_rw` receive named reads only,
while `strategy_user` and `PUBLIC` have no access to the observation objects.
Provision the coordinator and manager credentials separately. The manager
opens a dedicated accounting pool, and its `admin/health` accounting probe
reads only the five accounting tables; it does not use the manager's general
admin pool or require component-state/event-table access. Use the existing
credential and role-separation workflows; do not share the coordinator DSN or
grant broad table rights by hand.

### Roll back the account headline safely

The safe rollback is an operator-approved configuration rollout to
`ACCOUNTING_MODE=off`. This disables signed observation and authoritative
display without changing strategies or deleting evidence. Keep the accounting
tables. Alembic revision 011 intentionally refuses to downgrade when any pool,
epoch, snapshot, event, or watermark exists.

Do not truncate tables, reset accounting, edit a baseline, manually create or
activate an epoch, record tie-out evidence, switch venue mode, or change
strategy allocation/sizing as a troubleshooting step. Phase 1 has no
authorization or implementation for those operator actions; its constrained
automatic fixed-cutoff epoch bootstrap is the sole creation path. Full
procedure and rollout gates: [accounting coordinator
runbook](sys_docs/runbooks/accounting-coordinator.md).
