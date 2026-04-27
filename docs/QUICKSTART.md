# NT-V3 Quickstart — 0 to running in 10 minutes

> **Target:** you have a fresh Ubuntu/Debian/Fedora machine (or macOS 13+, or Windows 10/11 with WSL2), a password, and 10 minutes. At the end: a running NT-V3 dashboard on `http://localhost:8095` with **durability hardening installed by default** (host bind-mount, WAL archiving, hourly/daily/weekly rolling backups).

---

## Step 1 — Clone the repo (30 s)

```bash
git clone https://github.com/neelmusic11/NT-V3.git
cd NT-V3
```

## Step 2 — Install Docker + deps (3-5 min)

**Linux (Ubuntu / Debian / Fedora):**
```bash
./scripts/bootstrap.sh
```
Follow the prompts. If you were just added to the `docker` group, log out + back in (or run `newgrp docker`) before the next step.

**Other platforms:**
```bash
./installer/install.sh          # auto-detects OS and dispatches
```
| OS | Alternative direct install |
|----|---------------------------|
| macOS | `./installer/macos.sh` |
| Windows | PowerShell as Administrator → `.\installer\windows.ps1` |

## Step 3 — Verify your machine is ready (10 s)

```bash
./scripts/preflight.sh
```
Expected:
```
[ ok ] docker installed
[ ok ] docker compose plugin
[ ok ] docker daemon reachable as <you>
[ ok ] 152 GB free on /home/<you>/NT-V3
[ ok ] Port 8095 free (manager)
[FAIL] secrets/*.secret missing  ← expected before step 4
```

## Step 4 — Generate secrets (2 min, one-time)

```bash
./scripts/init-secrets.sh
```

You'll be prompted for a dashboard password; press Enter to accept random defaults for JWT + Postgres. Optional: Telegram token for alerts.

## Step 5 — Bootstrap host bind-mount dirs (10 s, one-time)

```bash
bash scripts/setup-host-dirs.sh
```

This creates the runtime directories that the stack mounts in:

| Dir | Purpose | Owner |
|-----|---------|-------|
| `./data/postgres/` | PG cluster data — survives `docker volume rm` | UID 70 (postgres image) |
| `./data/postgres-wal/` | WAL archive for point-in-time recovery | UID 70 |
| `./backups/{hourly,daily,weekly}/` | Rolling pg_dump output | UID 1000 (manager image) |
| `./relay_state/` | Telegram-relay's persisted chat-id | UID 1000 |
| `./logs/<strategy>/` | Per-strategy log files | UID 1000 |

The script is idempotent — safe to re-run if anything's missing or perms drifted.

## Step 6 — Start the stack (3-5 min first time, 10 s after)

```bash
./scripts/start.sh
```
This runs preflight again, then `docker compose up -d --build`. First time builds:
- `node:20-alpine` (~50 MB pull) — compiles V3 frontend JSX → JS
- `python:3.12-slim` (~120 MB pull) — installs manager deps
- `postgres:16-alpine` (~230 MB pull) — runs 21 init SQL migrations
- **Total**: ~400 MB pull + ~5 min of compile on a modern machine

When complete:
```
✓ Manager healthy after 8s

NT-V3 is up.
  Dashboard:  http://localhost:8095
  Login:      Use the password from secrets/nautilus_ui_password.secret
```

## Step 7 — Install the host backup cron (10 s, one-time)

```bash
bash scripts/install-backup-cron.sh
```

Registers three host-side cron entries (UTC):

| Schedule | Tier | Retention |
|---|---|---|
| `0 * * * *` (top of hour) | hourly | keep newest 24 |
| `30 0 * * *` (00:30 daily) | daily | keep newest 7 |
| `0 2 * * 0` (Sunday 02:00) | weekly | keep newest 4 |

Cron entries are tagged `# nt-v3-pg-backup` — re-running the installer replaces them, never duplicates. Daily run also prunes WAL archive segments older than the oldest daily dump.

## Step 8 — Smoke test (optional, 5 s)

```bash
./scripts/smoke-test.sh                    # full endpoint check
bash scripts/pg-backup.sh hourly           # verify pg_dump path works (writes 1 dump now)
```

`pg_dump` should report `ok: <bytes> → backups/hourly/hourly_<TS>.dump`. WAL archive: `ls data/postgres-wal/` should show one or more numbered segment files (e.g. `000000010000000000000003`).

## Step 9 — Open the dashboard (10 s)

Browse to **http://localhost:8095** → enter the password → you should see the V3 dashboard with no strategies registered yet.

---

## What next?

| Goal | Read this |
|------|-----------|
| Understand the architecture | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Deploy to production (TLS, reverse proxy, HA) | [DEPLOYMENT.md](DEPLOYMENT.md) |
| Day-2 operations (backups, upgrades, restarts) | [OPERATIONS.md](OPERATIONS.md) |
| Integrate a trading strategy | [SDK_INTEGRATION.md](SDK_INTEGRATION.md) |
| Look up a REST endpoint or SSE event | [API.md](API.md) |
| Debug a problem | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| Useful `docker` commands | [DOCKER_COMMANDS.md](DOCKER_COMMANDS.md) |
| Vendored NautilusTrader engine | [NAUTILUS_CORE.md](NAUTILUS_CORE.md) |

---

## Daily-driver cheatsheet

```bash
# Check overall stack health
docker compose ps
curl -fsS http://localhost:8095/api/v1/ping

# Tail logs (manager + all strategies)
docker compose logs -f --tail=20 manager
docker compose logs -f --tail=20 ns4dca-ctl

# Manual backup right now (lands in ./backups/hourly/)
bash scripts/pg-backup.sh hourly

# Restart one container (no data loss — bind-mount survives)
docker compose restart manager
docker compose --file docker-compose.yml --file strategies.d/ns4dca-ctl.yml restart ns4dca-ctl

# Restart the whole stack
./scripts/start.sh                # graceful
docker compose down && docker compose up -d   # full cycle

# Check disk + backup state
df -h .
du -sh data/postgres data/postgres-wal backups/
ls -lh backups/hourly/ | tail -5
```

---

## Recovery cheatsheet

The durability layer (host bind-mount + WAL archive + rolling pg_dump) gives three recovery paths:

### Path A: container died, data intact (most common)
```bash
docker compose up -d postgres
```
Up in ~30 s. PG replays its own WAL on boot.

### Path B: data dir lost or corrupted, restore from latest dump (~2-5 min)
```bash
docker compose down
sudo rm -rf data/postgres/*       # only if dir is corrupted
bash scripts/setup-host-dirs.sh   # re-creates with right perms
docker compose up -d postgres

# Restore newest hourly dump
LATEST=$(ls -1t backups/hourly/*.dump | head -1)
docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading --clean --if-exists < "$LATEST"
```
You lose at most 1 hour of data.

### Path C: point-in-time recovery (~5 min)
Restore from a dump older than your target time, then replay WAL up to the target timestamp:
```bash
# 1. Pick the most-recent backup BEFORE your target moment
TARGET="2026-04-26 14:00:00 UTC"
DUMP=$(ls -1 backups/{hourly,daily,weekly}/*.dump | xargs -I{} stat -c '%Y {}' {} \
       | awk -v t="$(date -u -d "$TARGET" +%s)" '$1<=t' | sort -n | tail -1 | cut -d' ' -f2-)
echo "Restoring from: $DUMP"

# 2. Restore + apply WAL archive
docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading --clean --if-exists < "$DUMP"
# (then point recovery_target_time at $TARGET in postgresql.conf and restart;
# full procedure in OPERATIONS.md → Point-in-time recovery section)
```

---

## Common first-run issues

### "docker: command not found"

Bootstrap didn't complete. Verify: `which docker`. If empty, re-run `./scripts/bootstrap.sh` and watch for errors.

### "permission denied" talking to docker

You're not in the `docker` group. Fix:
```bash
sudo usermod -aG docker $USER
newgrp docker          # refresh group in current shell
```
Verify: `docker ps` should now print the empty container list without sudo.

### Port 8095 already bound

Another service is using the port. Change it via `.env`:
```bash
echo 'NT_V3_MANAGER_PORT=9095' >> .env
./scripts/start.sh
```

### Frontend doesn't load (blank page)

The pre-compiled `dist/` is in the repo, and the Dockerfile re-builds it on every image build. If both paths fail somehow, build manually:
```bash
./scripts/build-frontend.sh
docker compose -f docker-compose.yml restart manager
```

### `setup-host-dirs.sh` fails: "permission denied"

The script chowns via Docker so it doesn't need root on the host. If Docker isn't running yet, start it first (`sudo systemctl start docker`) and retry.

### `pg-backup.sh` fails: "ERROR: login failed HTTP 401"

The script reads the dashboard password from `secrets/nautilus_ui_password.secret`. If that file doesn't match what you set: regenerate via `./scripts/init-secrets.sh` or edit the file in place. Re-run after.

### Cron entries from `install-backup-cron.sh` not firing

```bash
crontab -l | grep nt-v3-pg-backup        # confirm registered
tail -50 logs/backups/cron.log            # check most recent run output
ps aux | grep cron                        # is the cron daemon running?
sudo systemctl status cron                # Linux — should be active
```

### Can't connect to dashboard from another machine on the LAN

Default binding is `0.0.0.0:8095` → reachable from LAN. If blocked: check firewall (`sudo ufw status` on Ubuntu).

### Disk filling up faster than expected

Check what grew:
```bash
du -sh data/postgres data/postgres-wal backups/
```
- `data/postgres-wal/` should stay under ~2 GB (daily prune trims old segments)
- `backups/` should stay under ~10 GB (24×450MB hourly + 7 daily + 4 weekly)
- `data/postgres/` only grows with actual write volume (~50 MB/day under typical load)

If WAL archive is bloated, the daily pruner may not be running — check `tail logs/backups/pg-backup.log`.

### More issues

→ [TROUBLESHOOTING.md](TROUBLESHOOTING.md) has a full symptom → fix reference.

---

## Durability checklist (verify before walking away)

After step 7, run all four to confirm the durability layer is live:

```bash
# 1. Host bind-mount in use (not a Docker named volume)
docker inspect nt-v3-postgres --format='{{range .Mounts}}{{.Type}} {{.Source}}{{"\n"}}{{end}}' \
  | grep -E "bind .*data/postgres$" && echo "✓ A1 bind-mount" || echo "✗ A1"

# 2. WAL archiving on
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -tAc "SHOW archive_mode" \
  | grep -q "^on$" && echo "✓ A4 archive_mode=on" || echo "✗ A4"

# 3. Manual backup writes a real file
bash scripts/pg-backup.sh hourly && \
  ls -1t backups/hourly/*.dump | head -1 | xargs ls -lh \
  | grep -q "[0-9]M" && echo "✓ A3 backup script works" || echo "✗ A3"

# 4. Cron entries registered
crontab -l 2>/dev/null | grep -c "nt-v3-pg-backup" \
  | grep -q "^[34]$" && echo "✓ A3 cron installed" || echo "✗ cron missing"
```

All four `✓` = durability layer is live.

---

## Tier B / Tier C — to be developed

The Tier-A layer above protects against the most common failure modes (Docker volume accident, disk corruption, recovery to a recent point). Two further tiers exist as design but are not yet built:

- **Tier B** — off-site backup (rclone/restic to B2/S3), trade-shadow JSON files, local PG warm-standby replica
- **Tier C** — ZFS/Btrfs filesystem snapshots, off-site PG replica, pgBackRest

When you need them, see the "Durability layer" section in [CUTOVER_PORT_LOG.md](CUTOVER_PORT_LOG.md) for the design notes.
