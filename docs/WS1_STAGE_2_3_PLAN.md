# WS-1 Stage 2 + Stage 3 — Execution Plan

_Status: **PLAN ONLY — awaits explicit operator GO before any execution.**_
_Drafted: 2026-05-01 evening, post-WS-2.1 ship_
_Branch: `Test`_
_Companion to: [`STORAGE_TIERING_PLAN.md`](STORAGE_TIERING_PLAN.md) (strategic plan), [`STORAGE_TIERING.md`](STORAGE_TIERING.md) (architecture)_

This document is the operational execution runbook for WS-1 Stages 2 + 3. The strategic plan in `STORAGE_TIERING_PLAN.md` lists the tasks; this plan adds:

1. Verified pre-flight state (table inventory, disk pressure, cron state)
2. Resolved sequencing for the verify-before-destroy interlock
3. Pre-stage disk-hygiene (mandatory — 23 GB free is a hard constraint)
4. Stage-by-stage validation gates and rollback handles
5. Two new follow-ups discovered during pre-flight (F-9, F-10)

---

## Pre-flight — current state (verified 2026-05-01 evening)

### Database

| Metric | Value |
| --- | ---: |
| Total DB size | 5.1 GB |
| `candles` | 2.6 GB / 32,544 rows |
| `candles_5m` | 1.5 GB / 263,463 rows |
| `portfolio_stats` | 685 MB / 3.3M rows (**persistent — never trim, user override**) |
| `funding_rates` | 272 MB / 5,625 rows |
| `reconciliation_log` | 14 MB / ~19 live (bloat — VACUUM FULL candidate) |
| `live_trades` | 280 KB / 122 rows |
| `order_events` | 512 KB / 21 rows |

### Host disk

| Metric | Value | Notes |
| --- | ---: | --- |
| Filesystem | `/dev/nvme0n1p6` | 322 GB total, **23 GB free (93% used)** — hard constraint for Stage 3 |
| `data/postgres/` | (root-owned UID 70) | live PG data |
| `data/postgres-wal/` | empty, root-owned | **orphan — Stage 1 should have deleted, reappeared on next compose up. F-9.** |
| `backups/hourly/` | **12 GB** (24 dumps × 500 MB) | pg_dump tier |
| `backups/daily/` | 1.9 GB | pg_dump tier |
| `backups/weekly/` | empty | pg_dump tier (no weekly cycle yet) |
| `backups/nautilus_pg_1777228334.dump` | 447 MB (Apr 26) | **orphan — pre-WS-2.1, manual dump, candidate for cleanup. F-9.** |

### Backup cron (host crontab)

```
0 * * * *    pg-backup.sh hourly      → backups/hourly/   keep 24
30 0 * * *   pg-backup.sh daily       → backups/daily/    keep 7
0 2 * * 0    pg-backup.sh weekly      → backups/weekly/   keep 4
```

Plus stale V2 cron entries (still active, pointing at the deprecated `Nautilus_Trader_V2_Dev_nt_core_integration` tree):

```
0 3 * * *    .../V2_Dev/ops/postgresql/backup.sh
*/5 * * * *  .../V2_Dev/ops/scripts/watchdog.sh
0 9 * * *    .../V2_Dev/ops/scripts/c4_daily_health.sh
```

**F-10 — review and likely remove these V2 cron entries; deprecated stack but cron still firing.**

### pgBackRest

Not installed on host. `apt list --installed | grep pgbackrest` returns empty.

### Disk-pressure math for Stage 3

| Item | Estimated size |
| --- | ---: |
| pgBackRest full backup (zst-compressed 5.1 GB DB) | ~1.5–2 GB |
| WAL accumulation (1 week) | ~3–5 GB (busy DB; budget high) |
| pgBackRest archive total at retention `full=2 diff=7` | ~6–10 GB peak |
| Headroom needed during transition (both pg_dump + pgBackRest) | **~10 GB minimum** |
| Available headroom (raw) | 23 GB |
| Available after pre-stage hygiene (see below) | ~33 GB |

Stage 3 is feasible **only after pre-stage disk hygiene**. No shortcut.

---

## Resolved sequencing

The strategic plan has an implicit interlock: **Stage 2 trim cannot run for real until Stage 4 (Parquet writer) verifies cold-tier writes.** This means:

- **In scope for this plan**: Stage 0 pre-flight, Stage 1 disk hygiene, Stage 3 pgBackRest, Stage 2 **dry-run only**.
- **Out of scope** (deferred to a follow-up plan after Stage 4 lands): Stage 2 first real trim, Stage 5 (decommission pg_dump), Stage 6 (restore drill).

Linear order:

```
Stage 0: Pre-flight verification              (read-only)
Stage 1: Pre-stage disk hygiene               (pg_dump retention reduction + orphan cleanup)
Stage 3: pgBackRest install + configure       (mutates PG config, restarts container)
Stage 2: Hot-tier retention dry-run           (read-only WHERE clause inspection)
Stage 7: Soak + finalize                      (24h watch, then commit)
```

(The "Stage 1" inside this plan is a **disk-hygiene pre-stage**, not the original WS-1 Stage 1 which was the WAL-archive kill in commit `a2eceba`.)

---

## Stage 0 — Pre-flight verification (read-only)

**Goal**: confirm starting state matches assumptions; fail fast if drift.

- [ ] Confirm git state: `Test` branch, last commit on storage scaffolding is `a2eceba`
- [ ] Confirm DB size unchanged (~5.1 GB)
- [ ] Confirm pg_dump cron healthy (last hourly within 65 min)
- [ ] Confirm postgres container healthy + `archive_mode = off`
- [ ] Confirm pgBackRest **NOT** installed (otherwise re-plan)
- [ ] Confirm 4 strategy containers still on `7f18f7ac6998`
- [ ] Audit V2 cron entries — is the V2 stack still in use? (likely no — confirm with operator before removal)

**Validation gate**: all confirmations green. Operator GO required to proceed.

**Rollback**: nothing to roll back; this stage mutates nothing.

---

## Stage 1 — Pre-stage disk hygiene

**Goal**: free ~10 GB of disk to make Stage 3 feasible without external storage.

### 1a. Reduce pg_dump hourly retention 24 → 6

Reduces hourly tier from 12 GB to ~3 GB. 6 hours of pg_dump granularity is sufficient given pgBackRest will land in Stage 3 with continuous WAL.

- [ ] Edit `scripts/pg-backup.sh` — change `KEEP=24` to `KEEP=6` for `hourly` tier
- [ ] Manually trigger one cycle: `bash scripts/pg-backup.sh hourly` (or wait for next 0:00:55 cycle)
- [ ] Verify: `ls backups/hourly | wc -l` returns 6
- [ ] Verify: `du -sh backups/hourly` returns ~3 GB
- [ ] Confirm available disk: `df -h /home/neelesh` — expect ~32 GB free

### 1b. Remove orphan dump

- [ ] Verify orphan: `ls -la backups/nautilus_pg_1777228334.dump` is from Apr 26 (pre-WS-2.1)
- [ ] Confirm with operator before deletion (it's 447 MB, harmless to keep but useless)
- [ ] `rm backups/nautilus_pg_1777228334.dump`

### 1c. Remove orphan postgres-wal dir (F-9 part 1)

- [ ] Verify: `ls -la data/postgres-wal` shows empty + root-owned
- [ ] `sudo rmdir data/postgres-wal` (or via alpine container; needs root)
- [ ] Edit `scripts/setup-host-dirs.sh` — confirm postgres-wal creation already removed (it should be per Stage 1's commit `a2eceba`); if it's been re-added by someone, remove it again
- [ ] Verify next compose up doesn't recreate the dir

### 1d. Audit + remove stale V2 cron entries (F-10)

**Conditional on operator confirming V2 stack is fully deprecated.**

- [ ] Operator confirms V2 stack is no longer used
- [ ] Edit crontab: remove the 3 V2 entries
- [ ] Verify: `crontab -l | grep -v '^#'` returns only NT-V3 entries

### 1e. Commit

- [ ] One commit: `chore(storage): pre-pgbackrest disk hygiene — reduce hourly retention 24→6 + remove orphans`

**Validation gate**: `df -h /home/neelesh` shows ≥30 GB free. pg-backup.log continues to log successful hourly dumps. No errors in cron.log since the change.

**Rollback**:
- 1a: revert `KEEP=24` in pg-backup.sh; next 6 cycles will rebuild the 12 GB tier.
- 1b: orphan dump is gone but harmless; not recoverable.
- 1c: `mkdir data/postgres-wal` (still empty; reversible).
- 1d: re-add V2 cron entries from CUTOVER_PORT_LOG.md history.

---

## Stage 3 — pgBackRest live mirror

**Goal**: pgBackRest installed, configured, first full backup taken, WAL streaming, all on host. **NO change to PG container yet** beyond the new `archive_command` and the `pgbackrest` user.

### 3a. Host install

- [ ] `sudo apt update && sudo apt install pgbackrest postgresql-client-16` (host)
- [ ] Verify version: `pgbackrest version` returns ≥2.45 (16-compatible)
- [ ] `sudo mkdir -p /var/backup/pg /var/log/pgbackrest /etc/pgbackrest`
- [ ] `sudo chown -R postgres:postgres /var/backup/pg /var/log/pgbackrest`

### 3b. PG-side init (idempotent SQL bootstrap)

- [ ] Add `postgres/init/30_pgbackrest.sql` (PG runs `*.sql` in init dir on first start; idempotent guards required since DB exists):

  ```sql
  -- Idempotent: only creates if missing
  DO $$
  BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='pgbackrest') THEN
      CREATE USER pgbackrest WITH REPLICATION;
    END IF;
  END $$;
  GRANT pg_read_all_data TO pgbackrest;
  ```

- [ ] Since PG is already initialized, run the same SQL manually on the live container instead of relying on init script:

  ```bash
  docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -f /docker-entrypoint-initdb.d/30_pgbackrest.sql
  ```

- [ ] Set `pgbackrest` user password via `\password pgbackrest` interactively, write to `secrets/pgbackrest_password.secret` (mode 600)

### 3c. Compose-side: enable archive_command

- [ ] Edit `docker-compose.yml` postgres service `command:` — uncomment `archive_mode=on` line + add `archive_command='pgbackrest --stanza=nt-v3 archive-push %p'`
- [ ] Confirm `wal_level=replica` (already set per `a2eceba` rationale)
- [ ] Add `max_wal_senders=3` and `max_replication_slots=3` to `command:` line
- [ ] Add pg_hba.conf entry via init script: `host replication pgbackrest 127.0.0.1/32 scram-sha-256`
- [ ] **DO NOT restart yet** — finish 3d first so archive_command points to a valid stanza

### 3d. pgBackRest config

- [ ] Write `/etc/pgbackrest/pgbackrest.conf` (root-owned, 644):

  ```ini
  [global]
  repo1-path=/var/backup/pg
  repo1-retention-full=2
  repo1-retention-diff=7
  compress-type=zst
  compress-level=3
  log-level-file=info
  log-path=/var/log/pgbackrest

  [nt-v3]
  pg1-host=localhost
  pg1-port=5432
  pg1-user=pgbackrest
  pg1-database=nt_trading
  ```

- [ ] Optional: encryption at rest. Defer to operator decision (`repo1-cipher-type=aes-256-cbc` + passphrase secret). **Default off — opt-in only.**

### 3e. Restart PG to pick up new archive_command

- [ ] `docker compose up -d postgres` (will restart container)
- [ ] Wait healthcheck: `docker exec nt-v3-postgres pg_isready` returns ready
- [ ] Verify `archive_mode = on` and `archive_command` includes `pgbackrest`
- [ ] Watch postgres logs for archive errors: `docker logs -f nt-v3-postgres | grep -i archive` (expect either success or "stanza not found" until 3f)

### 3f. Initialize stanza + first full backup

- [ ] `sudo -u postgres pgbackrest --stanza=nt-v3 stanza-create`
- [ ] `sudo -u postgres pgbackrest --stanza=nt-v3 check`
- [ ] `sudo -u postgres pgbackrest --stanza=nt-v3 backup --type=full`
- [ ] Verify: `pgbackrest --stanza=nt-v3 info` shows full backup, ~1.5–2 GB compressed
- [ ] Verify WAL archiving: `ls /var/backup/pg/archive/nt-v3/16-1/` shows recent segments

### 3g. Systemd timers for scheduled backups

- [ ] Write `/etc/systemd/system/pgbackrest-backup-full.timer` — weekly Sundays 03:00
- [ ] Write `/etc/systemd/system/pgbackrest-backup-diff.timer` — daily 03:00 (except Sunday)
- [ ] Write matching `.service` units that exec `pgbackrest --stanza=nt-v3 backup --type=full|diff`
- [ ] `sudo systemctl daemon-reload`
- [ ] `sudo systemctl enable --now pgbackrest-backup-full.timer pgbackrest-backup-diff.timer`
- [ ] `systemctl list-timers | grep pgbackrest` confirms next-run

### 3h. Restore drill to scratch dir (verify-before-trust)

- [ ] `sudo mkdir -p /var/tmp/pg-restore-test`
- [ ] `sudo -u postgres pgbackrest --stanza=nt-v3 --pg1-path=/var/tmp/pg-restore-test restore`
- [ ] Verify restored cluster directory is populated and looks valid (don't try to start it)
- [ ] `sudo rm -rf /var/tmp/pg-restore-test`

### 3i. Helper script

- [ ] Write `scripts/pgbackrest-restore.sh` — wrapper around `pgbackrest restore` with safety prompts (don't ever overwrite live `data/postgres/` without `--force`)
- [ ] Make executable

### 3j. Commit

- [ ] One commit: `feat(storage): pgBackRest live mirror + base backups on host (WS-1 Stage 3)`
- [ ] Files touched: `docker-compose.yml`, `postgres/init/30_pgbackrest.sql`, `scripts/pgbackrest-restore.sh`, `secrets/.gitignore` entry for `pgbackrest_password.secret`

**Validation gate**:
- `pgbackrest --stanza=nt-v3 info` shows 1 full backup
- WAL segments appearing in `/var/backup/pg/archive/`
- Restore-to-scratch succeeded
- Both systemd timers enabled and `list-timers` shows next-run

**Rollback**:
- Comment out `archive_mode` and `archive_command` in compose, restart PG → pgBackRest archive flow stops, no impact to running DB
- `systemctl disable --now pgbackrest-backup-*.timer`
- `apt remove pgbackrest` (optional)
- `/var/backup/pg/` artifacts can stay or be removed

---

## Stage 2 — Hot-tier retention DRY-RUN ONLY

**Goal**: produce the would-trim row counts and validate retention semantics, **without** any DELETE. Real trim is deferred until Stage 4 Parquet writer is in place.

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
- [ ] Confirm counts make sense (e.g., candles older than 180d should be ~half the table given current span)

### 2d. Commit

- [ ] One commit: `feat(storage): hot-tier retention dry-run script + retention SQL stub (WS-1 Stage 2 dry-run)`

**Validation gate**: dry-run output captured. No data deleted. Operator reviews counts and approves the eventual real trim (deferred).

**Rollback**: trivial — script is read-only; remove if not wanted.

---

## Stage 7 — Soak + finalize

**Goal**: 24-hour observation that pgBackRest archive flow is stable and PG performance is unaffected.

- [ ] T+0: complete Stage 3 commit
- [ ] T+1h: confirm WAL segments accumulating in archive (`ls -lt /var/backup/pg/archive/nt-v3/16-1/ | head`)
- [ ] T+1h: confirm strategy containers still healthy + log_truth recon cycles still firing
- [ ] T+24h: confirm at least 1 successful diff backup ran via systemd timer
- [ ] T+24h: confirm `pgbackrest info` shows full + at least 1 diff
- [ ] T+24h: review host disk — pgBackRest archive should be ~6–8 GB total
- [ ] Update `STORAGE_TIERING_PLAN.md` Stages 2-3 task lists with `[x]` marks
- [ ] Update `HANDOVER_2026-05-01.md` workstream status: WS-1 Stage 2 + 3 ✅ DONE
- [ ] Update memory `project_nt_v3_storage_tiering.md` with shipped state + remaining stages
- [ ] CHANGELOG entry `[3.1.11] - WS-1 Stages 2 + 3` summarizing what shipped

---

## Open follow-ups discovered in pre-flight

| ID | Description | Severity | Notes |
| --- | --- | --- | --- |
| **F-9** | Orphan `data/postgres-wal/` dir + orphan `backups/nautilus_pg_1777228334.dump` (447 MB) | Low | Cleaned up in Stage 1 of this plan |
| **F-10** | Stale V2 backup cron entries (`Nautilus_Trader_V2_Dev_*`) still firing daily | Low | Removed in Stage 1d after operator confirms V2 deprecation |
| **F-11** | `reconciliation_log` 14 MB / 19 live tuples — bloat | Low | VACUUM FULL candidate; defer or bundle with F-8 investigation |

---

## Blockers and open questions for operator

Resolve before Stage 0 GO:

1. **V2 stack deprecation**: are the V2 cron entries (`Nautilus_Trader_V2_Dev_nt_core_integration/...`) safe to remove, or is anything still consuming their output?
2. **pgBackRest encryption**: opt in or default off? (recommendation: default off — adds complexity; can be retrofit later)
3. **External-disk option for `/var/backup/pg/`**: keep on `/dev/nvme0n1p6` (default) or mount a separate disk? With Stage 1 hygiene we have ~33 GB free, so default is feasible. Confirm.
4. **Stage 3 timing**: pgBackRest setup involves a postgres container restart. Acceptable window? (4 strategy containers will reconnect cleanly per WS-2.1 reconciliation; ~10 sec downtime.)

---

## Out of scope (deferred to follow-up plan)

- Stage 4 (Parquet cold-tier writer) — depends on path config + Python tooling decisions
- Stage 2 first real trim — gated by Stage 4 verify-before-destroy
- Stage 5 (decommission pg_dump) — gated by Stage 3 + Stage 4 + 24 h soak
- Stage 6 (restore drill) — full-disaster simulations; needs separate scheduled window

---

## File artifacts produced by this plan

After full execution, the following will exist on disk:

| Path | Purpose |
| --- | --- |
| `/etc/pgbackrest/pgbackrest.conf` | pgBackRest config (host) |
| `/etc/systemd/system/pgbackrest-backup-{full,diff}.{timer,service}` | scheduled backups |
| `/var/backup/pg/` | pgBackRest repo (≥1 full backup + WAL) |
| `secrets/pgbackrest_password.secret` | pgbackrest user password (gitignored) |
| `postgres/init/30_pgbackrest.sql` | replication user bootstrap |
| `postgres/init/32_retention_policy.sql` | retention windows (comments) |
| `scripts/pgbackrest-restore.sh` | restore wrapper |
| `scripts/hot-tier-trim.sh` | retention script (dry-run mode only) |
| Updated: `docker-compose.yml`, `scripts/pg-backup.sh` |  |

3 commits total expected on `Test`:

1. `chore(storage): pre-pgbackrest disk hygiene — reduce hourly retention 24→6 + remove orphans`
2. `feat(storage): pgBackRest live mirror + base backups on host (WS-1 Stage 3)`
3. `feat(storage): hot-tier retention dry-run script + retention SQL stub (WS-1 Stage 2 dry-run)`
