# NT-V3 Storage Tiering — Implementation Plan

_Architecture: see [STORAGE_TIERING.md](STORAGE_TIERING.md)_
_Started: 2026-04-30_
_Workstream: WS-1 (parallel to WS-2 Reconciliation Refactor — see [BUILD_PROCESS.md](BUILD_PROCESS.md))_
_Branch: `Test`_

## Handover state (as of 2026-05-01)

**Stage 1 complete and committed.** Resume work at **Stage 2**.

| Item | State |
| --- | --- |
| Active branch | `Test` |
| Last commit | `a2eceba` — `chore(storage): disable broken WAL archive and reclaim 15 GB` |
| Stages done | Stage 1 (WAL kill) ✅ |
| Next stage | Stage 2 — Hot-tier retention policy |
| Hard sync gate before Stage 2 | **WS-2 Stage 5 (drop dead PG tables) gate REMOVED 2026-05-01.** Gate was aborted after verification revealed all four tables are still live; see [RECONCILIATION_PLAN.md](RECONCILIATION_PLAN.md#stage-5--drop-dead-pg-tables--re-scoped-2026-05-01-not-executed-in-ws-2) for details. WS-1 Stage 2 is no longer gated by Stage 5; retention plan treats these as zero-row audit tables (no-op). |
| WS-3 forward dep (Stage 2 + 4) | When WS-3 Phase 1 enables NT-core's `CachePostgresDatabase`, new tables `nautilus_orders` / `nautilus_trades` / `nautilus_positions` / `nautilus_accounts` / `nautilus_instruments` will appear in this PG cluster. **Stage 2 retention rules and Stage 4 Parquet writer table list MUST include them.** Coordinate ordering: WS-1 Stage 3 (pgBackRest) lands before WS-3 Phase 1 so coverage is automatic from day 1; Stage 2 retention and Stage 4 Parquet are extended in WS-3 Phase 1 (5-line config additions). |
| Resume command | `git checkout Test && git log -1 --oneline a2eceba` to confirm baseline |

Each stage is one focused commit. Mark items as done by replacing `[ ]` with `[x]`.
Per project rule "verify before destroy": every destructive step must follow a verification step.

---

## Stage 1 — Kill the broken WAL archive (Option A) ✅ DONE 2026-04-30

Reclaims 15 GB. Removes the unused `archive_mode=on` setup that has no base backup to anchor against.

- [x] Verify current archive size and segment count before changes (962 segments, 15.0 GB)
- [x] Edit `docker-compose.yml`: remove `archive_mode`, `archive_command`, `archive_timeout`
- [x] Edit `docker-compose.yml`: remove `postgres-wal` bind-mount from postgres service
- [x] Edit `scripts/setup-host-dirs.sh`: drop `data/postgres-wal` creation
- [x] `docker compose up -d postgres` to apply config (will restart PG)
- [x] Verify PG healthy: `docker exec nt-v3-postgres pg_isready`
- [x] Verify `archive_mode = off` via `SHOW archive_mode`
- [x] `rm -rf /home/neelesh/NT-V3/data/postgres-wal` (via alpine container — UID 70 owned)
- [x] Verify reclaim: `df -h /home/neelesh` shows 44 → 59 GB free (15 GB reclaimed)
- [x] Commit: `a2eceba` `chore(storage): disable broken WAL archive and reclaim 15 GB`

**Acceptance:** PG healthy, no `archive_command` in `pg_settings`, `data/postgres-wal/` absent, manager API responding at port 8096. ✅ All confirmed.

---

## Stage 2 — Hot-tier retention policy

Trim time-series tables to 180 days, keep operational tables, leave `portfolio_stats` persistent (user override).

- [ ] Document target retention windows in `postgres/init/32_retention_policy.sql` (as comments — actual deletes done by script)
- [ ] Inspect current row counts and date ranges per table
- [ ] Write `scripts/hot-tier-trim.sh`:
  - [ ] DELETE from `candles` WHERE ts_event < now() - 180d
  - [ ] DELETE from `candles_5m` WHERE ts_event < now() - 180d
  - [ ] DELETE from `funding_rates` WHERE ts_event < now() - 180d
  - [ ] DELETE from `order_events` WHERE ts < now() - 180d
  - [ ] DELETE from `live_trades` WHERE status='closed' AND closed_at < now() - 365d
  - [ ] Skip `portfolio_stats` (persistent per user)
  - [ ] VACUUM ANALYZE the trimmed tables
  - [ ] Log row counts before+after to PG audit table
- [ ] **Verification gate**: Stage 4 cold-archive must successfully tier rows to Parquet **before** trim runs (verify-before-destroy)
- [ ] Add cron line to `scripts/install-backup-cron.sh`: `30 3 * * * scripts/hot-tier-trim.sh` (after cold-archive at 03:00)
- [ ] Dry-run the trim with `--dry-run` flag — print row counts, no DELETE
- [ ] First real run: trim only after Stage 4 verifies Parquet writes
- [ ] Commit: `feat(storage): hot-tier retention policy (180d for time-series)`

**Acceptance:** dry-run prints expected row counts; nightly cron entry present; trim only runs after cold-archive succeeds.

---

## Stage 3 — pgBackRest live mirror (in-container archive + Docker scheduler container, dual-proxy)

Replaces pg_dump with continuous WAL archiving + scheduled base backups.
**Architecture (final, v2.6)**: pgBackRest binary lives **inside the postgres
container** (so PG's `archive_command` can call it), with the on-disk archive
bind-mounted from host (so it survives `docker compose down -v`). Scheduled
backups (full + diff) are invoked from a **dedicated container**,
`nt-v3-backup-scheduler` (alpine + busybox crond + docker-cli + util-linux +
su-exec + logrotate), which talks to PG via a **dedicated**
`nt-v3-backup-socket-proxy` (`EXEC: 1`, `POST: 1`) on a private, internal-only
`backup-net` network. The existing `nt-v3-docker-socket-proxy` keeps its
`EXEC: 0` posture for everything else in the stack — the trust expansion is
compartmentalized to `backup-net` only. The same scheduler also owns
pg_dump and disk-watch schedules — eliminating ALL host crontab entries and
ALL host systemd units. See [STORAGE_TIERING.md §Layer 2](STORAGE_TIERING.md)
for the full architecture diagram and trust-boundary rationale.

### 3a. Image + host bind-mount dirs

- [ ] Write `postgres/Dockerfile`: `FROM postgres:16-alpine` + `RUN apk add --no-cache pgbackrest`
- [ ] Create host dirs: `data/pgbackrest-repo/`, `data/pgbackrest-spool/`, `logs/pgbackrest/` (UID 70:70 to match container postgres user)
- [ ] (Optional, for restore-from-host convenience) `apt install pgbackrest` on host — defer

### 3b. PG-side: auth model

Local Unix-socket peer auth inside the container — no new PG role, no password file, no `pg_hba.conf` edit beyond mapping. **Important caveat**: peer auth is identity-based — by default it maps an OS user to a PG role of the **same name** (e.g. the `postgres` OS user maps to the `postgres` PG role, NOT to `nt_trading_ops`). The current `postgres/pgbackrest.conf` pins `pg1-user=nt_trading_ops` and `pg1-database=postgres` (the always-present system DB used as control-channel target — verified in `postgres/pgbackrest.conf`), and Stage 3 invokes pgBackRest via `docker exec -u postgres`, so the OS user is `postgres` while `pg1-user=nt_trading_ops` — a name mismatch. Three options to bridge this:

- **(a)** Run pgBackRest as the matching DB role: set `pg1-user=postgres` in `pgbackrest.conf`. Simplest; the `postgres` superuser already has all required backup privileges.
- **(b)** Keep `pg1-user=nt_trading_ops` and add a `pg_ident.conf` map (`postgres` OS → `nt_trading_ops` PG role) plus a matching `pg_hba.conf` `map=` entry for local connections. Preserves ownership/audit semantics at the cost of two extra config files bind-mounted into the container.
- **(c)** Switch to password auth via `~postgres/.pgpass` or `PGPASSWORD`. Reintroduces a secret to manage; rejected for that reason.

See [WS1_STAGE_2_3_PLAN.md §3c peer-auth caveat](WS1_STAGE_2_3_PLAN.md) — the v2.3 guidance recommends option (a) and is the resolved approach for Stage 3.

- [ ] Decide between option (a) (recommended) or option (b); update `pgbackrest.conf` and bind-mount `pg_ident.conf`/`pg_hba.conf` if (b) chosen
- [ ] Confirm `wal_level=replica` (already set in compose since 2026-04-30)

### 3c. docker-compose.yml mutation

- [ ] Backup compose first: `cp docker-compose.yml docker-compose.yml.pre-stage3.bak`
- [ ] Replace `image: postgres:16-alpine` with `build: ./postgres` (so derived image gets built)
- [ ] Add bind-mounts under postgres service `volumes:`:
  - `./data/pgbackrest-repo:/var/lib/pgbackrest`
  - `./data/pgbackrest-spool:/var/spool/pgbackrest`
  - `./logs/pgbackrest:/var/log/pgbackrest`
  - `./postgres/pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro`
- [ ] Add `command:` flags (per WS1_STAGE_2_3_PLAN.md v2.4 — only the one setting that must precede stanza-create):
  - `-c max_wal_senders=3`
  - **NOT `archive_mode`** — deliberately omitted. PG GUC precedence (command-line `-c` > postgresql.conf > postgresql.auto.conf) means any `-c archive_mode=...` flag here would shadow `postgresql.auto.conf` and block Stage 3e/3f's `ALTER SYSTEM SET archive_mode = on` flip. With the flag absent, archive_mode falls back to PG's default of `off` during the bootstrap window — no archiver runs, no WAL archiving is attempted, no warnings. Stage 3e/3f's `ALTER SYSTEM SET archive_mode = on` + `SET archive_command = ...` + restart enables both atomically from auto.conf. See [WS1_STAGE_2_3_PLAN.md §3d v2.4](WS1_STAGE_2_3_PLAN.md) for the precedence rationale.
  - **NOT `archive_command`** — same reason; set via `ALTER SYSTEM` in 3e after stanza-create.
  - **NOT `archive_timeout`** — same reason; set via `ALTER SYSTEM` in 3e.
- [ ] `docker compose config` — validate YAML before bringing up

### 3d. pgbackrest.conf (host-bind-mounted into container)

Write `postgres/pgbackrest.conf`:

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
pg1-user=postgres
pg1-database=postgres
```

Note: `pg1-host` is omitted — pgBackRest connects via local Unix socket inside the container.

Note on `pg1-user=postgres` / `pg1-database=postgres` (option (a) per [§3b in WS1_STAGE_2_3_PLAN.md](WS1_STAGE_2_3_PLAN.md)): peer auth maps the OS user `postgres` (UID 70) to a PG role of the same name. Stage 3 invokes pgBackRest via `docker exec -u postgres ...`, so aligning `pg1-user` with the OS user keeps peer auth working without a `pg_ident.conf` map. The built-in `postgres` superuser has all required backup privileges. The control-channel database is also pinned to `postgres` (always-present system DB) so recovery drills that drop/recreate `nt_trading` don't break info/stanza-create.

### 3e. Bring up + initialize stanza

Order is critical to avoid WAL accumulation between PG-up and stanza-create:

- [ ] `docker compose up -d --build postgres` (rebuilds image, restarts container — `archive_command` is empty/unset; PG retains WAL on disk during the bounded gap until 3e flip)
- [ ] Wait healthcheck: `docker exec nt-v3-postgres pg_isready`
- [ ] `docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 stanza-create`
- [ ] Flip archive_command + set archive_timeout via `ALTER SYSTEM` (writes to `postgresql.auto.conf`):

  ```sql
  ALTER SYSTEM SET archive_command = 'pgbackrest --stanza=nt-v3 archive-push %p';
  ALTER SYSTEM SET archive_timeout = 60;
  ```

- [ ] **Restart the postgres container** so the auto.conf settings take effect (per WS1_STAGE_2_3_PLAN.md v2.3 — `pg_reload_conf()` is NOT sufficient because compose `-c` flag precedence has historically masked auto.conf writes; an explicit restart re-reads auto.conf cleanly):

  ```bash
  docker compose up -d postgres
  until docker exec nt-v3-postgres pg_isready -U nt_trading_ops 2>/dev/null; do sleep 1; done
  ```

- [ ] `docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 check` (run AFTER the flip — pgbackrest check fails if `archive_command` does not contain `pgbackrest`)
- [ ] First full backup: `docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=full`
- [ ] Verify: `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 info` shows full
- [ ] Verify WAL archiving: `ls data/pgbackrest-repo/archive/nt-v3/16-1/` shows recent segments

### 3f. Backup scheduler container (`nt-v3-backup-scheduler`, v2.6 dual-proxy)

**v2.6** ships a hardened scheduler design that addresses 9 HIGH-severity
issues found by the v2.5 design audit. The full per-task runbook lives in
[`WS1_STAGE_2_3_PLAN.md` Stage 3g](WS1_STAGE_2_3_PLAN.md). The summary below
captures the strategic shape; **implementers should follow the WS1 runbook
verbatim, not this summary**.

**v2.6 architecture** (compartmentalized trust):

- Scheduler container `nt-v3-backup-scheduler`: alpine + busybox crond +
  docker-cli + util-linux + su-exec + logrotate.
- Crond runs as root (PID 1); each cron-spawned job drops to UID 1000:1000
  via a shared wrapper `scheduler-run.sh` which also handles non-blocking
  `flock` + per-job log redirect → files on host owned by operator UID.
- Dedicated `nt-v3-backup-socket-proxy` (NEW, EXEC=1, POST=1, CONTAINERS=1
  — everything else off) on a private internal-only `backup-net` network.
  The existing `nt-v3-docker-socket-proxy` keeps `EXEC=0` for the rest of
  the stack.
- The scheduler is the only container on `backup-net` besides the dedicated
  proxy — trust boundary holds.

**v2.6 schedules** (9 cron lines):

- `*/5` — heartbeat `touch /tmp/crond.alive` (drives container healthcheck)
- `0 3 * * 0` — pgbackrest full (Sunday 03:00 UTC) via `docker exec`
- `0 3 * * 1-6` — pgbackrest diff with auto-escalate (Mon-Sat 03:00 UTC)
- `0 * * * *` — pg-backup hourly
- `30 0 * * *` — pg-backup daily
- `0 2 * * 0` — pg-backup weekly
- `*/30 * * * *` — disk-watch (every 30 min)
- `0 4 * * *` — backup-freshness-check (daily; alerts via Telegram if
  full > 14 d or diff > 2 d — defends against silent backup-not-firing)
- `30 4 * * 0` — logrotate (weekly Sunday 04:30 UTC)

**v2.6 preflight gate** (mandatory; runs before bringing scheduler up):

- `crontab -l | grep -E 'nt-v3-(pg-backup|disk-watch)'` returns 0 lines
- `systemctl list-timers pgbackrest-backup-* --all` returns 0 timers
- `ls /etc/systemd/system/pgbackrest-backup-*.timer` returns 0 files
- Same Stage 3 commit `git rm`s `postgres/systemd/` and
  `scripts/install-pgbackrest-timers.sh`

See [`WS1_STAGE_2_3_PLAN.md` Stage 3g.0–3g.9](WS1_STAGE_2_3_PLAN.md) for the
full 50-line runbook including Dockerfile, scheduler-run.sh, crontab,
logrotate.conf, the dedicated proxy compose block, and the bring-up
verification checklist.

### 3g. Helper script + restore drill

- [ ] Write `scripts/pgbackrest-restore.sh` (wrapper for ops use; safety prompts; uses `docker run` with bind-mounts to a host scratch dir, NOT `docker exec` into the live postgres container)
- [ ] Restore drill: `bash scripts/pgbackrest-restore.sh --target data/pg-restore-drill` followed by inspection + cleanup
- [ ] Commit: `feat(storage): pgBackRest in-container archive + Docker-managed backup scheduler`

**Acceptance:** `pgbackrest info` shows full backup; WAL segments accumulating in `data/pgbackrest-repo/archive/`; restore drill to host scratch dir succeeded; scheduler container up and crond logs show schedules parsed; one scheduled job has fired (e.g. `disk-watch`).

---

## Stage 4 — Cold-tier Parquet writer

Append-only tool-independent archive. Runs nightly on host, writes to user-configurable path.

### 4a. Config plumbing

- [ ] Add `NT_V3_COLD_ARCHIVE_PATH` to `.env.example` with default `${REPO_ROOT}/data/cold-archive`
- [ ] Edit `scripts/start.sh`: prompt for path on first run if unset
- [ ] Edit `scripts/start.sh`: write chosen path back to `.env`
- [ ] Edit `scripts/setup-host-dirs.sh`: `mkdir -p` the cold-archive path
- [ ] Edit `docker-compose.yml`: bind-mount cold-archive path into manager (read-only enough for restore)

### 4b. Audit table

- [ ] Add `postgres/init/31_cold_archive_log.sql`:

  ```sql
  CREATE TABLE IF NOT EXISTS cold_archive_log (
    id BIGSERIAL PRIMARY KEY,
    table_name TEXT NOT NULL,
    partition_key TEXT NOT NULL,
    rows_archived BIGINT NOT NULL,
    bytes_written BIGINT NOT NULL,
    parquet_sha256 TEXT NOT NULL,
    archived_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (table_name, partition_key)
  );
  ```

### 4c. Writer

- [ ] Write `scripts/cold-archive.sh` (or `.py` — Python is cleaner for Parquet):
  - [ ] for each tiered table:
    - [ ] determine months not yet in `cold_archive_log`
    - [ ] for each missing month: `COPY ... TO STDOUT FORMAT csv` → pandas → `to_parquet` (zstd)
    - [ ] verify written file: row count match, SHA256
    - [ ] insert row into `cold_archive_log`
  - [ ] update `_archive_manifest.json` (top-level summary)
- [ ] Dry-run flag: `--dry-run` lists what would be written without touching disk
- [ ] Cron line: `0 3 * * *` (before hot-tier trim at 03:30)

### 4d. Restore

- [ ] Write `scripts/cold-restore.sh`:
  - [ ] args: `--table NAME --from YYYY-MM-DD --to YYYY-MM-DD [--into TARGET_TABLE]`
  - [ ] enumerate matching Parquet partitions
  - [ ] CREATE TEMP TABLE → COPY FROM Parquet → optional INSERT INTO real table
  - [ ] safety: never overwrite hot tier without `--force`

### 4e. Verify

- [ ] Run cold-archive once manually
- [ ] Confirm Parquet files exist with expected row counts
- [ ] Read one back with `python -c "import pandas; print(pandas.read_parquet(...).shape)"`
- [ ] Run cold-restore for a small range, confirm rows arrive in temp table
- [ ] Commit: `feat(storage): cold-tier Parquet archive + user-configurable path`

**Acceptance:** nightly run produces Parquet files; manifest updates; restore round-trip works; start.sh prompts on first run.

---

## Stage 5 — Decommission pg_dump

Only after Stages 3 and 4 are running healthily for at least 24 h.

- [ ] Confirm pgBackRest has at least one successful full backup + 24 h of WAL
- [ ] Confirm cold-archive has produced at least one nightly Parquet
- [ ] Run a restore drill from pgBackRest to scratch dir
- [ ] Run a restore drill from cold-archive Parquet
- [ ] Snapshot existing `data/postgres-backups/` to a `.tar.zst` for the historical record
- [ ] Remove pg_dump cron lines from `scripts/install-backup-cron.sh`
- [ ] Delete `scripts/pg-backup.sh` (or move to `scripts/_attic/`)
- [ ] Update `scripts/restore.sh` to call `pgbackrest restore` instead of `pg_restore`
- [ ] Update `docs/OPERATIONS.md` and `docs/QUICKSTART.md` recovery sections
- [ ] After 7 days of clean operation: `rm -rf data/postgres-backups`
- [ ] Commit: `chore(storage): decommission pg_dump (replaced by pgBackRest + Parquet cold tier)`

**Acceptance:** all recovery flows go through pgBackRest or cold-restore; no remaining cron jobs invoking pg_dump.

---

## Stage 6 — Restore drill

Practice the recovery procedures so they're known to work.

- [ ] Drill 1: simulate primary corruption → restore from pgBackRest. Time it.
- [ ] Drill 2: simulate `docker compose down -v` → restore from pgBackRest. Time it.
- [ ] Drill 3: read 6-month-old candles directly from cold archive without PG. Time it.
- [ ] Drill 4: load one month from cold archive back into a temp table for backtest.
- [ ] Drill 5: schema-drift detection — manually `ALTER TABLE` something, run drift check, confirm it fires.
- [ ] Document drill results in `docs/STORAGE_TIERING.md` "Recovery scenarios" section with measured times
- [ ] Commit: `docs(storage): restore drill results and recovery timings`

**Acceptance:** every recovery scenario has been performed at least once and documented.

---

## Rollback plan

Each stage is independently revertible:

- **Stage 1**: re-add WAL archive lines to `docker-compose.yml`. (Don't recommend — there's no anchor for it.)
- **Stage 2**: stop the trim cron. Old data already gone is in cold archive (Stage 4) and pgBackRest (Stage 3).
- **Stage 3 (v2.6)**: `docker compose stop nt-v3-backup-scheduler nt-v3-backup-socket-proxy` (stops scheduler container + dedicated proxy); restore `docker-compose.yml.pre-stage3.bak`; `docker compose up -d postgres` reverts to plain `postgres:16-alpine` with `archive_mode=off`. pg_dump still present until Stage 5. (No host systemd timers ever shipped in v2.6, so nothing to disable on the host.)
- **Stage 4**: stop cold-archive cron. Existing Parquet files remain readable.
- **Stage 5**: restore `scripts/pg-backup.sh` from git history; re-enable cron.

## Open questions

- [ ] Optional: encryption-at-rest for pgBackRest archive (`repo1-cipher-type=aes-256-cbc` + passphrase)? Default off until user opts in.
- [ ] Optional: ship pgBackRest archive to a second disk via rsync? Same answer — opt-in.
- [ ] Cold-archive lookback for first run: backfill last 12 months or just go forward from today? Default: forward only; user can manually backfill via `--from-date`.
