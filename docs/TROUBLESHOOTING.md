# NT-V3 Troubleshooting Guide

> **How to use this guide:** find your symptom in the left column, follow the
> diagnosis steps, apply the fix. If nothing here matches, check the logs
> (`make logs-manager`) and search for the error string.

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

---

## 5. Data and display issues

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
