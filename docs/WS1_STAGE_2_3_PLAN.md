# WS-1 Stage 2 + Stage 3 — Execution Plan (revised v2)

_Status: **PLAN ONLY — awaits explicit operator GO before any execution.**_
_Drafted: 2026-05-01 evening, post-WS-2.1 ship_
_Revised: 2026-05-01 late evening, post-RuFlo-swarm-audit_
_Branch: `Test`_
_Companion to: [`STORAGE_TIERING_PLAN.md`](STORAGE_TIERING_PLAN.md) (strategic plan), [`STORAGE_TIERING.md`](STORAGE_TIERING.md) (architecture)_

This document is the operational execution runbook for WS-1 Stages 2 + 3. The strategic plan in `STORAGE_TIERING_PLAN.md` lists the tasks; this plan adds:

1. Verified pre-flight state (table inventory, disk pressure, cron state)
2. Resolved sequencing — including the critical **stanza-create-before-archive_command** ordering caught in the swarm audit
3. Pre-stage disk-hygiene (mandatory — disk pressure is real)
4. Stage-by-stage validation gates and rollback handles
5. Disk-pressure circuit breaker
6. Three new follow-ups discovered during pre-flight (F-9, F-10, F-11)

## Revision history

| When | What changed |
| --- | --- |
| v1 (initial draft) | Host-side `apt install pgbackrest` model with `pg1-host=localhost:5432` |
| **v2 (current)** | RuFlo 3-agent swarm audit caught 1 architectural blocker + 2 H-severity ordering issues + several config corrections. Architecture flipped to **in-container pgBackRest** (derived image `nt-v3-postgres:16-pgbr`); Stage 1a hourly retention cut moved to post-soak; archive_command stub-then-flip ordering; local socket peer auth (no password file, no pg_hba.conf edit); revised pgbackrest.conf with process-max=4 + retention-archive=2 + start-fast + archive-async; 5th operator decision added; disk-pressure circuit breaker added. |

---

## Pre-flight — current state (verified 2026-05-01 evening)

### Database

| Metric | Value |
| --- | ---: |
| Total DB size | 5.03 GB |
| `candles` | 2.6 GB / 32,544 rows |
| `candles_5m` | 1.5 GB / 263,463 rows |
| `portfolio_stats` | 696 MB / 3.3M rows (**persistent — never trim, user override**) |
| `funding_rates` | 272 MB / 5,625 rows |
| `reconciliation_log` | 14 MB / ~19 live (bloat — VACUUM FULL candidate, F-11) |
| `live_trades` | 280 KB / 122 rows |
| `order_events` | 512 KB / 21 rows |

### Host disk

| Metric | Value | Notes |
| --- | ---: | --- |
| Filesystem | `/dev/nvme0n1p6` | 322 GB total, **39 GB free (88% used)** — improved over v1's 23 GB after backup rotation |
| `data/postgres/` | (root-owned UID 70) | live PG data |
| `data/postgres-wal/` | empty, root-owned | **orphan — Stage 1c removes. F-9.** |
| `backups/hourly/` | **12 GB** (24 dumps × 500 MB) | pg_dump tier |
| `backups/daily/` | 1.9 GB | pg_dump tier |
| `backups/nautilus_pg_1777228334.dump` | 447 MB (Apr 26) | **orphan — pre-WS-2.1, candidate for cleanup. F-9.** |

### Backup cron

```cron
0 * * * *    pg-backup.sh hourly      → backups/hourly/   keep 24
30 0 * * *   pg-backup.sh daily       → backups/daily/    keep 7
0 2 * * 0    pg-backup.sh weekly      → backups/weekly/   keep 4
```

Plus stale V2 cron entries (still firing despite V2 stack having no running containers):

```cron
0 3 * * *    .../V2_Dev/ops/postgresql/backup.sh
*/5 * * * *  .../V2_Dev/ops/scripts/watchdog.sh
0 9 * * *    .../V2_Dev/ops/scripts/c4_daily_health.sh
```

**F-10 — review and remove these V2 cron entries; deprecated stack but cron still firing.**

### pgBackRest

Not installed on host. Will be installed **inside the postgres container** via derived image `nt-v3-postgres:16-pgbr` (see Stage 3a).

### Disk-pressure math

| Item | Estimated size |
| --- | ---: |
| pgBackRest full backup (zst-compressed 5 GB DB, process-max=4) | ~1.5–2 GB |
| Diff backups (7 daily × ~200–400 MB) | 1.4–2.8 GB |
| WAL archive (compressed by zst, async push) | ~3–6 GB/week peak |
| pgBackRest archive total at retention `full=2 diff=7 archive=2` | **~8–12 GB peak** (transient ~14 GB during fresh-full window) |
| Available headroom (raw) | 39 GB |
| Available after pre-stage hygiene | ~48 GB |

Stage 3 is feasible **after pre-stage disk hygiene**. Margin is fine.

**Note**: WAL generation is dominated by hourly candle inserts to `candles` (2.6 GB) + `candles_5m` (1.5 GB). Realistic raw WAL rate ≈ 1.5–3 GB/day; zst-compressed by archive-async ≈ ~3-6 GB/week archive growth. Confirm by sampling `pg_stat_wal` for 1 hour after Stage 3e.

---

## Resolved sequencing

The strategic plan has an implicit interlock: **Stage 2 trim cannot run for real until Stage 4 (Parquet writer) verifies cold-tier writes.** This means:

- **In scope for this plan**: Stage 0 pre-flight, Stage 1 disk hygiene (limited subset), Stage 3 pgBackRest, Stage 2 **dry-run only**, post-soak retention cut.
- **Out of scope** (deferred to a follow-up plan after Stage 4 lands): Stage 2 first real trim, Stage 5 (decommission pg_dump), Stage 6 (full restore drill).

Linear order:

```text
Stage 0:   Pre-flight verification               (read-only)
Stage 1:   Pre-stage disk hygiene                (orphan cleanup + V2 cron + WAL-prune block strip)
                                                 NB: hourly retention cut moved to POST-soak
Stage 3:   pgBackRest (in-container)             Build image → compose mutate → start →
                                                 stanza-create → flip archive_command →
                                                 first full → systemd timers → restore drill
Stage 2:   Hot-tier retention DRY-RUN ONLY       (read-only WHERE clause inspection)
Stage 7:   Soak + finalize                       (24h watch, then commit)
Stage 8:   Post-soak retention cut               (24→6, after pgBackRest verified)
```

---

## Operator decisions to resolve before Stage 0 GO

1. **V2 stack deprecation**: are the 3 V2 cron entries safe to remove? (No V2 docker containers running, but cron still firing daily.)
2. **pgBackRest encryption**: opt in or default off? **Recommendation: off** (adds complexity; can be retrofit later).
3. **Container restart timing**: pgBackRest provisioning involves a postgres container restart in Stage 3e (image rebuild). 4 strategy containers will reconnect cleanly per WS-2.1 reconciliation; expect ~15–30 sec PG downtime. Acceptable window?
4. **`apt install pgbackrest` on host (optional convenience)**: defer until needed, or install now for restore-from-host? **Recommendation: defer** — in-container pgbackrest is sufficient for Stage 3 acceptance; host install adds zero functional value until a Docker-broken restore scenario.
5. **Stage 3 abort criteria + decision-maker** (NEW v2): if Stage 3e (build+up) succeeds but 3f (stanza-create) fails, do we (a) immediately revert compose to pre-stage3 backup and rollback, or (b) hold compose state and troubleshoot in-place? Default rollback path = `cp docker-compose.yml.pre-stage3.bak docker-compose.yml && docker compose up -d postgres`. Decision-maker = operator.

---

## Stage 0 — Pre-flight verification (read-only)

**Goal**: confirm starting state matches assumptions; fail fast if drift.

- [ ] Confirm git state: `Test` branch, last commit `11cb589` (or later)
- [ ] Confirm DB size unchanged (~5 GB)
- [ ] Confirm pg_dump cron healthy (last hourly within 65 min)
- [ ] Confirm postgres container healthy + `archive_mode = off` + `wal_level = replica`
- [ ] Confirm pgBackRest **NOT** in postgres container (`docker exec nt-v3-postgres which pgbackrest` returns not-found) and **NOT** on host
- [ ] Confirm 4 strategy containers still on `7f18f7ac6998`
- [ ] Audit V2 cron entries — operator confirms V2 deprecation
- [ ] `docker compose config` validates current YAML

**Validation gate**: all confirmations green. Operator GO required to proceed.

**Rollback**: nothing to roll back; this stage mutates nothing.

---

## Stage 1 — Pre-stage disk hygiene

**Goal**: remove orphans + stale cron without touching pg_dump retention. The retention cut (24→6) is deferred to Stage 8 (post-soak) so we never have a window of degraded backup coverage during the Stage 3 transition.

### 1a. Remove orphan dump (F-9 part 1)

- [ ] Verify orphan: `ls -la backups/nautilus_pg_1777228334.dump` is from Apr 26 (pre-WS-2.1)
- [ ] `rm backups/nautilus_pg_1777228334.dump` (447 MB)

### 1b. Remove orphan postgres-wal dir (F-9 part 2)

- [ ] Verify: `ls -la data/postgres-wal` shows empty + root-owned
- [ ] `sudo rmdir data/postgres-wal` (or via alpine container; needs root)
- [ ] Verify next compose up doesn't recreate the dir (re-check `scripts/setup-host-dirs.sh` — Stage 1 commit `a2eceba` should have removed creation)

### 1c. Strip dead WAL-prune block from pg-backup.sh (F-9 part 3)

- [ ] Edit `scripts/pg-backup.sh` — delete lines 113–125 (the `if [[ "$TIER" == "daily" ]]; then ... find /v -type f ! -newer ...` block). It targets `data/postgres-wal/` which is being removed in 1b and was orphaned by Stage 1's `archive_mode=off`. Block silently swallows errors via `2>/dev/null` but spams logs.

### 1d. Remove stale V2 cron entries (F-10)

**Conditional on operator confirming V2 stack is fully deprecated (Q1).**

- [ ] Operator confirms V2 stack is no longer used
- [ ] Edit crontab: remove the 3 V2 entries
- [ ] Verify: `crontab -l | grep -v '^#'` returns only NT-V3 entries

### 1e. Commit

- [ ] One commit: `chore(storage): pre-pgbackrest hygiene — orphan cleanup + dead WAL-prune block + stale V2 cron`

**NOTE — what is NOT in Stage 1 (changed from v1)**:
Hourly pg_dump retention reduction (24→6) is deferred to **Stage 8** so we keep full pg_dump backup coverage during Stage 3 transition. Only after 24-hour soak verifies pgBackRest is operational do we cut hourly retention.

**Validation gate**: `df -h /home/neelesh` shows ≥40 GB free. pg-backup.log continues to log successful hourly dumps. No errors in cron.log since the change.

**Rollback**:
- 1a: orphan dump is gone but harmless; not recoverable.
- 1b: `mkdir data/postgres-wal` (still empty; reversible).
- 1c: `git restore scripts/pg-backup.sh`.
- 1d: re-add V2 cron entries.

---

## Stage 3 — pgBackRest live mirror (in-container)

**Goal**: pgBackRest installed in the postgres container via derived image, configured, first full backup taken, WAL streaming, all backups invoked from host systemd timers via `docker exec`. Local socket peer auth (no password, no pg_hba.conf change).

### 3a. Pre-Stage 3 setup

- [ ] Backup compose: `cp docker-compose.yml docker-compose.yml.pre-stage3.bak`
- [ ] Create host bind-mount dirs:
  - [ ] `mkdir -p data/pgbackrest-repo data/pgbackrest-spool logs/pgbackrest`
  - [ ] `sudo chown -R 70:70 data/pgbackrest-repo data/pgbackrest-spool logs/pgbackrest` (UID 70 = postgres user inside container)

### 3b. Derived image

- [ ] Write `postgres/Dockerfile`:

  ```dockerfile
  FROM postgres:16-alpine
  # pgbackrest version is intentionally not pinned — Alpine apk tracks recent
  # 2.x releases, all of which are PG 16 compatible. If reproducibility
  # becomes a concern, pin via `pgbackrest=2.X-rN` after running
  # `apk search pgbackrest` to confirm available versions.
  RUN apk add --no-cache pgbackrest
  ```

- [ ] After image build (Stage 3e), verify pgbackrest version: `docker exec nt-v3-postgres pgbackrest version` returns ≥2.45 for PG 16 compatibility

### 3c. pgbackrest.conf

- [ ] Write `postgres/pgbackrest.conf` (will be bind-mounted into container):

  ```ini
  [global]
  repo1-path=/var/lib/pgbackrest
  repo1-retention-full=2
  repo1-retention-diff=7
  repo1-retention-archive=2
  repo1-retention-archive-type=full
  repo1-bundle=y
  repo1-block=y
  compress-type=zst
  compress-level=3
  process-max=4
  start-fast=y
  archive-async=y
  spool-path=/var/spool/pgbackrest
  log-level-file=info
  log-level-console=warn
  log-path=/var/log/pgbackrest

  [global:archive-push]
  process-max=2

  [nt-v3]
  pg1-path=/var/lib/postgresql/data/pgdata
  pg1-port=5432
  pg1-user=nt_trading_ops
  pg1-database=nt_trading
  ```

  Notes:
  - `pg1-host` is omitted — pgBackRest connects via local Unix socket inside the container using peer auth.
  - No password file, no `pg_hba.conf` change required.
  - Encryption optional (deferred per Q2).

### 3d. docker-compose.yml mutation

- [ ] Edit postgres service:
  - [ ] Replace `image: postgres:16-alpine` with `build: ./postgres`
  - [ ] Add bind-mounts under `volumes:`:
    - `./data/pgbackrest-repo:/var/lib/pgbackrest`
    - `./data/pgbackrest-spool:/var/spool/pgbackrest`
    - `./logs/pgbackrest:/var/log/pgbackrest`
    - `./postgres/pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro`
  - [ ] Add `command:` flags (PRESERVE existing `wal_level=replica`):
    - `-c archive_mode=on`
    - `-c archive_timeout=60`
    - `-c max_wal_senders=3`
    - `-c archive_command=/bin/true` ← **safe stub, flipped to real command in 3f after stanza-create**
- [ ] `docker compose config` — validate YAML

### 3e. Bring up + healthcheck

- [ ] Pre-restart sanity: confirm no in-flight strategy orders or active reconciliation cycles (`docker logs nt-v3-at-v11-ho --since 60s | grep -i reconciliation`)
- [ ] **NB**: this restart is _pre-stanza_ — `archive_command='/bin/true'` is the placeholder, so there is no archive flow to pause. **For all FUTURE postgres restarts** (after Stage 3 completes), invoke `docker exec nt-v3-postgres pgbackrest stop` BEFORE the restart to cleanly pause archive-async, then `pgbackrest start` after PG is back up. This avoids partial spool state. Document this in the eventual `pg-maintenance.sh` playbook.
- [ ] `docker compose up -d --build postgres` (rebuilds image, restarts container; 4 strategy containers will briefly disconnect and reconnect — acceptable per WS-2.1)
- [ ] Wait healthcheck: `docker exec nt-v3-postgres pg_isready` returns ready
- [ ] Verify `archive_mode = on` and `archive_command = /bin/true` (placeholder)
- [ ] Verify pgbackrest available in container: `docker exec nt-v3-postgres pgbackrest version`
- [ ] Watch postgres logs for errors: `docker logs --tail 100 nt-v3-postgres`

### 3f. Stanza-create + flip archive_command + first full backup

Order is critical to avoid WAL accumulation between PG-up and archive_command going live:

- [ ] `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 stanza-create`
- [ ] `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 check`
- [ ] Flip archive_command (no PG restart needed; `pg_reload_conf` is sufficient):

  ```bash
  docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading <<'SQL'
  ALTER SYSTEM SET archive_command = 'pgbackrest --stanza=nt-v3 archive-push %p';
  SELECT pg_reload_conf();
  SQL
  ```

- [ ] Verify: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SHOW archive_command;"` returns the pgbackrest line
- [ ] Trigger a manual WAL switch to test archive flow: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT pg_switch_wal();"`
- [ ] Verify segment in archive: `ls data/pgbackrest-repo/archive/nt-v3/16-1/`
- [ ] First full backup: `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=full`
- [ ] Verify: `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 info` shows full backup, ~1.5–2 GB

### 3g. Systemd timers (host)

- [ ] Write `/etc/systemd/system/pgbackrest-backup-full.service`:

  ```ini
  [Unit]
  Description=pgBackRest weekly full backup (in-container exec)
  After=docker.service

  [Service]
  Type=oneshot
  ExecStart=/usr/bin/docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=full
  ```

- [ ] Confirm host timezone: `timedatectl | grep "Time zone"` — record the TZ that the timers will use. The default behavior is to follow system TZ, which means the diff/full split correctly skips Sunday wherever the host is. Both `.timer` files include explicit `Timezone=` for clarity and to survive host TZ changes.
- [ ] Write `/etc/systemd/system/pgbackrest-backup-full.timer`:

  ```ini
  [Unit]
  Description=Weekly full pgBackRest backup

  [Timer]
  OnCalendar=Sun *-*-* 03:00:00
  Timezone=UTC
  Persistent=true

  [Install]
  WantedBy=timers.target
  ```

- [ ] Write `/etc/systemd/system/pgbackrest-backup-diff.service` + `.timer`:
  - `OnCalendar=Mon..Sat *-*-* 03:00:00`
  - `Timezone=UTC` (must match the full timer to keep Sunday skip exact)
  - `Conflicts=pgbackrest-backup-full.service`
  - `ExecStart=/usr/bin/docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=diff`
  - Optional: pre-script that escalates to `--type=full` if last full > 8 days

- [ ] `sudo systemctl daemon-reload`
- [ ] `sudo systemctl enable --now pgbackrest-backup-full.timer pgbackrest-backup-diff.timer`
- [ ] `systemctl list-timers | grep pgbackrest` confirms next-run, and the resolved date is correct (not silently shifted by host TZ)

### 3h. Disk-pressure circuit breaker (NEW v2)

- [ ] Write `scripts/disk-watch.sh`:
  - if `df /home/neelesh | tail -1 | awk '{print $4}'` < 10 GB → log critical + send Telegram alert via existing relay
  - optional auto-action: `pgbackrest expire --stanza=nt-v3` to enforce retention if new backups are blocked
- [ ] Add cron line: `*/30 * * * * bash scripts/disk-watch.sh >> logs/backups/disk-watch.log 2>&1`
- [ ] Test by running `bash scripts/disk-watch.sh` once with verbose flag

### 3i. Restore drill

- [ ] `docker exec nt-v3-postgres mkdir -p /tmp/pg-restore-test` (in-container scratch)
- [ ] `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 --pg1-path=/tmp/pg-restore-test restore`
- [ ] Verify restored cluster directory populated and looks valid (don't try to start it)
- [ ] `docker exec nt-v3-postgres rm -rf /tmp/pg-restore-test`

### 3j. Helper script

- [ ] Write `scripts/pgbackrest-restore.sh` — host-side wrapper that calls `docker exec nt-v3-postgres pgbackrest restore` with safety prompts (confirm path, confirm overwrite intent)
- [ ] Make executable

### 3k. Commit

- [ ] One commit: `feat(storage): pgBackRest in-container archive + host systemd timers (WS-1 Stage 3)`
- [ ] Files touched: `postgres/Dockerfile` (NEW), `postgres/pgbackrest.conf` (NEW), `docker-compose.yml`, `scripts/pgbackrest-restore.sh` (NEW), `scripts/disk-watch.sh` (NEW), `scripts/install-backup-cron.sh` (add disk-watch line)

**Validation gate**:
- `pgbackrest info` shows 1 full backup
- WAL segments appearing in `data/pgbackrest-repo/archive/nt-v3/16-1/`
- Restore-to-scratch succeeded
- Both systemd timers enabled and `list-timers` shows next-run
- Disk-watch cron line present
- 4 strategy containers reconnected after PG restart, log-truth recon cycles still firing every minute

**Rollback (if 3e/3f fail)**:
- Stop systemd timers if enabled
- `cp docker-compose.yml.pre-stage3.bak docker-compose.yml`
- `docker compose up -d postgres` (reverts to plain postgres:16-alpine, archive_mode=off)
- `rm -rf data/pgbackrest-repo data/pgbackrest-spool logs/pgbackrest` (or keep for forensics)
- Revert any pg-backup.sh / cron changes (if Stage 1 already committed, leave; reverting is optional)

---

## Stage 2 — Hot-tier retention DRY-RUN ONLY

**Goal**: produce the would-trim row counts and validate retention semantics, **without** any DELETE. Real trim is deferred until Stage 4 (Parquet writer) is in place.

### 2a. Document target retention windows

- [ ] Add `postgres/init/32_retention_policy.sql` (comments only, no DDL):

  ```sql
  -- Hot-tier retention windows (executed by scripts/hot-tier-trim.sh):
  --   candles            ts_event  < now() - 180 days  (cold-tier first)
  --   candles_5m         ts_event  < now() - 180 days  (cold-tier first)
  --   funding_rates      ts_event  < now() - 180 days  (cold-tier first)
  --   order_events       ts        < now() - 180 days  (cold-tier first)
  --   live_trades        closed_at < now() - 365 days  (closed status only; cold-tier first)
  --   portfolio_stats    NEVER (persistent — user override)
  --   reconciliation_log <retain TBD; investigate F-8 first>
  --
  -- WS-3 Phase 1 forward-dep: when CachePostgresDatabase enables
  --   nautilus_orders, nautilus_trades, nautilus_positions tables,
  --   they must be added here with their own retention.
  ```

### 2b. Write hot-tier-trim.sh skeleton

- [ ] Write `scripts/hot-tier-trim.sh` with `--dry-run` as the **only** supported mode in this plan (real-trim mode flag exists but errors out with "Not yet enabled — gated by Stage 4")
- [ ] Each table query returns `SELECT COUNT(*) FROM <t> WHERE <retention predicate>` — no DELETE
- [ ] Output: human-readable table with would-delete counts
- [ ] Cron line: not yet added (defer to Stage 4 plan)

### 2c. Run dry-run + capture output

- [ ] `bash scripts/hot-tier-trim.sh --dry-run`
- [ ] Capture output to `docs/_artifacts/ws1-stage2-dryrun-<DATE>.txt`
- [ ] Confirm counts make sense

### 2d. Commit

- [ ] One commit: `feat(storage): hot-tier retention dry-run script + retention SQL stub (WS-1 Stage 2 dry-run)`

**Validation gate**: dry-run output captured. No data deleted. Operator reviews counts and approves the eventual real trim (deferred).

**Rollback**: trivial — script is read-only; remove if not wanted.

---

## Stage 7 — Soak

**Goal**: 24-hour observation that pgBackRest archive flow is stable and PG performance is unaffected.

- [ ] T+0: complete Stage 3k commit
- [ ] T+1h: confirm WAL segments accumulating in archive (`ls -lt data/pgbackrest-repo/archive/nt-v3/16-1/ | head`)
- [ ] T+1h: confirm strategy containers still healthy + log_truth recon cycles still firing
- [ ] T+1h: confirm pgbackrest spool dir not growing unbounded (`du -sh data/pgbackrest-spool/`)
- [ ] T+24h: confirm at least 1 successful diff backup ran via systemd timer
- [ ] T+24h: confirm `pgbackrest info` shows full + at least 1 diff
- [ ] T+24h: review host disk — pgBackRest archive should be ~6–12 GB total
- [ ] T+24h: confirm disk-watch cron has not fired any alerts

**No changes committed during this stage.**

---

## Stage 8 — Post-soak retention cut + finalize (NEW v2 — was Stage 7's tail)

**Goal**: now that pgBackRest is verified operational, reduce pg_dump hourly retention to 6 (from 24) to reclaim ~9 GB. This step was deferred from Stage 1a in v1 to avoid creating a backup gap during Stage 3 transition.

- [ ] Edit `scripts/pg-backup.sh` — change `KEEP=24` to `KEEP=6` for `hourly` tier
- [ ] Manually trigger one cycle or wait for next 0:00:55 cycle
- [ ] Verify: `ls backups/hourly | wc -l` returns 6
- [ ] Verify: `du -sh backups/hourly` returns ~3 GB
- [ ] Confirm available disk: `df -h /home/neelesh` — expect ~48 GB free
- [ ] Update `STORAGE_TIERING_PLAN.md` Stages 2-3 task lists with `[x]` marks
- [ ] Update `HANDOVER_2026-05-01.md` workstream status: WS-1 Stage 2 + 3 ✅ DONE
- [ ] Update memory `project_nt_v3_storage_tiering.md` with shipped state + remaining stages
- [ ] CHANGELOG entry `[3.1.11] - WS-1 Stages 2 + 3` summarizing what shipped
- [ ] Commit: `chore(storage): pg_dump hourly retention 24→6 + WS-1 Stage 2+3 docs finalize`

---

## Open follow-ups discovered in pre-flight

| ID | Description | Severity | Notes |
| --- | --- | --- | --- |
| **F-9** | Orphan `data/postgres-wal/` dir + orphan `backups/nautilus_pg_1777228334.dump` (447 MB) + dead WAL-prune block in `pg-backup.sh` lines 113-125 | Low | Cleaned up in Stage 1 of this plan |
| **F-10** | Stale V2 backup cron entries (`Nautilus_Trader_V2_Dev_*`) still firing daily | Low | Removed in Stage 1d after operator confirms V2 deprecation |
| **F-11** | `reconciliation_log` 14 MB / 19 live tuples — bloat | Low | VACUUM FULL candidate; defer or bundle with F-8 investigation |

---

## Out of scope (deferred to follow-up plans)

- Stage 4 (Parquet cold-tier writer) — depends on path config + Python tooling decisions
- Stage 2 first real trim — gated by Stage 4 verify-before-destroy
- Stage 5 (decommission pg_dump) — gated by Stage 3 + Stage 4 + 24 h soak
- Stage 6 (full-disaster restore drill) — needs separate scheduled window
- Host-side `apt install pgbackrest` — defer until Docker-broken restore scenario actually requires it

---

## File artifacts produced by this plan

After full execution, the following will exist on disk:

| Path | Purpose |
| --- | --- |
| `postgres/Dockerfile` (NEW) | Derived PG 16 image with pgbackrest |
| `postgres/pgbackrest.conf` (NEW) | pgBackRest config (bind-mounted into container) |
| `data/pgbackrest-repo/` (NEW dir) | pgBackRest archive (≥1 full + WAL) |
| `data/pgbackrest-spool/` (NEW dir) | archive-async spool |
| `logs/pgbackrest/` (NEW dir) | pgBackRest log files |
| `/etc/systemd/system/pgbackrest-backup-{full,diff}.{timer,service}` | scheduled backups |
| `scripts/pgbackrest-restore.sh` (NEW) | restore wrapper |
| `scripts/disk-watch.sh` (NEW) | disk-pressure circuit breaker |
| `scripts/hot-tier-trim.sh` (NEW) | retention script (dry-run mode only) |
| `postgres/init/32_retention_policy.sql` (NEW) | retention windows (comments) |
| Updated: `docker-compose.yml`, `scripts/pg-backup.sh`, `scripts/install-backup-cron.sh` |  |

3 commits expected on `Test`:

1. `chore(storage): pre-pgbackrest hygiene — orphan cleanup + dead WAL-prune block + stale V2 cron`
2. `feat(storage): pgBackRest in-container archive + host systemd timers (WS-1 Stage 3)`
3. `feat(storage): hot-tier retention dry-run script + retention SQL stub (WS-1 Stage 2 dry-run)`

Then post-soak:

4. `chore(storage): pg_dump hourly retention 24→6 + WS-1 Stage 2+3 docs finalize`

---

## Audit trail

This plan was reviewed by a 3-agent RuFlo hierarchical swarm on 2026-05-01:

- `stage0-verifier` (tester) — verified pre-flight assumptions; PASS with favorable disk-pressure drift
- `plan-auditor` (reviewer) — found 3 H-severity issues + 5 M-severity in v1
- `pgbackrest-architect` (devops) — caught the in-container architecture blocker

All findings are folded into v2 above. Audit memory: `arch::ws1-stage2-3-plan-audit-findings`.
