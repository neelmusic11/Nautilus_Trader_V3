> **⚠️ ARCHIVED — frozen historical record. Do not act on this document.**
> Current canonical sources: [`docs/sys_docs/ARCHITECTURE.md`](../ARCHITECTURE.md) +
> [`CHANGELOG.md`](../../CHANGELOG.md). See
> [`docs/_archive/README.md`](README.md) for the archive index.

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
| WS-3 forward dep (Stage 2 + 4) | **PIVOTED 2026-05-02.** Original plan (enable NT-core's `CachePostgresAdapter` → NT-core writes 17 canonical tables) was attempted on canary 2026-05-02 19:09 UTC and rolled back (pristine adapter is partial — 15 of 41 abstract methods overridden). New plan: **Option E** — NT-core publishes events to a Redis MessageBus stream; out-of-process **CDC translator service** consumes and projects to canonical PG tables. The same canonical tables are populated, but by our translator rather than by NT-core directly. Stage 2 retention rules and Stage 4 CSV+zstd cold-archive table list still target the 6 canonical timestamped tables (`"order"`, `"order_event"`, `"position"`, `"trade"`, `"account"`, `"account_event"`) — the predicates locked into §4d are unchanged because the table layout is identical. See [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) for the active plan. |
| **Redis backup (NEW under Option E)** | The Option E pivot adds a `nt-v3-redis` container as the MessageBus publish channel. AOF persistence (`appendfsync everysec`) keeps Redis's own state durable across container restarts. Stream entries are auto-trimmed by NT-core (`autotrim_mins: 60`) so disk growth is bounded. **Redis is NOT covered by pgBackRest** (pgBackRest is PG-only). Backup strategy: AOF file (`./data/redis/appendonlydir/`) is bind-mounted on the host filesystem and gets covered by host-level snapshot/backup procedures (same path as `./data/postgres/` and `./data/pgbackrest-repo/`). Loss of Redis state is recoverable: in-flight stream entries that haven't been consumed yet are lost, but the in-process bridge is unaffected and the canonical PG tables already-written by the translator are durable. On Redis restart, NT-core's `RedisMessageBusDatabase` resumes publishing; translator picks up from the stream's new offset. |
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
- [ ] **Verification gate**: Stage 4 cold-archive must successfully tier rows to CSV+zstd **before** trim runs (verify-before-destroy via §4f pre-flight CTE)
- [ ] Add cron line to `postgres/scheduler/crontab`: `30 5 * * * /opt/scheduler-run.sh hot-tier-trim /opt/nt-v3/scripts/hot-tier-trim.sh` (05:30 UTC — 3.5 h after cold-archive at 02:00 UTC; gives the 04:00 UTC freshness-check time to surface a silent 02:00 UTC failure before any DELETE runs)
- [ ] Dry-run the trim with `--dry-run` flag — print row counts, no DELETE
- [ ] First real run: trim only after Stage 4 verify-before-destroy CTE returns 0 rows (i.e. every eligible partition has a `cold_archive_log` row with matching `rows_archived`)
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

## Stage 4 — Cold-tier CSV+zstd writer (v3 PG-native)

**v3 (2026-05-02)**: writer is `psql COPY ... TO STDOUT (FORMAT csv, HEADER)` piped through `zstd -19 --long`. No pandas, no pyarrow, no DuckDB. Replaces the v1 (pandas+pyarrow, ~200 MB image bloat + OOM risk) and v2 (DuckDB, conflicts with PG-native architecture) drafts. See [`STORAGE_TIERING.md` Layer 3 v3](STORAGE_TIERING.md) for the full architecture and [`STORAGE_TIERING.md` rejection table](STORAGE_TIERING.md#why-other-options-were-rejected) for the v1/v2 decision rationale.

Twelve audit findings (F4-1 through F4-12) addressed in this design — see "Verify-before-destroy contract" (4f) + "Failure-mode coverage" (4g) below.

### 4a. Config plumbing

- [ ] Add `NT_V3_COLD_ARCHIVE_PATH` to `.env.example` with default `${REPO_ROOT}/data/cold-archive`
- [ ] Edit `scripts/start.sh`: prompt for path on first run if unset; write chosen path back to `.env`
- [ ] Edit `scripts/setup-host-dirs.sh`: `_create_owned ./data/cold-archive "$MGR_UID" "$MGR_GID" 750` (matches the existing dir-creation pattern in that file; ensures UID 1000:1000 ownership so cold-archive.sh can write without root — P-9 enforcement)
- [ ] Edit `docker-compose.yml` (`backup-scheduler` service): bind-mount `${NT_V3_COLD_ARCHIVE_PATH:-./data/cold-archive}:/opt/nt-v3/cold-archive` (read-write for the writer) — **DONE 2026-05-02** in audit-2 D-4 patch
- [ ] **Operator step (audit-2 F-AUDIT2-4 / Item 10)**: create `secrets/.pgpass.cold-archive` on the host with mode 0600, single line content `nt-v3-postgres:5432:nt_trading:nt_trading_ops:<password>` (replace `<password>` with the value of `NT_TRADING_OPS_PG_PASSWORD` from `.env`). The file is consumed read-only by cold-archive.sh via `PGPASSFILE` env-var (P-8); not auto-created — operator must materialize it before first scheduler bring-up. Add a check to `scripts/start.sh`: if `secrets/.pgpass.cold-archive` is absent or has wrong mode, prompt + create with 0600.

### 4b. Audit table

- [ ] Add `postgres/init/31_cold_archive_log.sql`:

  ```sql
  CREATE TABLE IF NOT EXISTS cold_archive_log (
      id                    BIGSERIAL   PRIMARY KEY,
      table_name            TEXT        NOT NULL,
      partition_key         DATE        NOT NULL,         -- first-of-month, e.g. '2025-08-01'
      rows_archived         BIGINT      NOT NULL,
      csv_zst_bytes         BIGINT      NOT NULL,
      csv_zst_sha256        TEXT        NOT NULL,         -- hex sha256 of data.csv.zst (P-2)
      predicate_used        TEXT        NOT NULL,         -- exact WHERE clause text (R-2 drift comparison)
      predicate_canonical_v INT         NOT NULL DEFAULT 1, -- §4d canonical predicate version writer used
      archived_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
      archive_version       INT         NOT NULL DEFAULT 1, -- bumped on row-count drift OR schema mismatch (P-3)
      UNIQUE (table_name, partition_key)
  );

  CREATE INDEX IF NOT EXISTS idx_cold_archive_log_archived_at
      ON cold_archive_log (archived_at DESC);
  ```

  - On row-count drift the writer uses `INSERT ... ON CONFLICT (table_name, partition_key) DO UPDATE` to bump `archive_version` and refresh `csv_zst_sha256` (F4-2 fix).
  - `predicate_canonical_v` (audit-2 F-IMPL2-4 fix): the writer records which version of the §4d canonical predicate text it used. R-2 drift detection compares this against the live `PREDICATE_CANONICAL_VERSIONS` table baked into `cold-archive.sh` (a bash associative array seeded from §4d). On mismatch, the writer bumps `archive_version` AND `predicate_canonical_v`, re-emits the partition under the new predicate, logs WARNING + Telegram alert.
  - **`reconciliation_log` is tracked the same way as every other table** — `(table_name='reconciliation_log', partition_key='YYYY-MM-01')` rows in this same audit table; no separate column or schema needed (D-5 decision).

### 4c. Writer (`scripts/cold-archive.sh`)

Bash, ~150 lines. Invoked from `nt-v3-backup-scheduler` crontab via `/opt/scheduler-run.sh` (uniform locking + privilege-drop + per-job log redirect).

#### 4c.0 Decisions pinned (audit-2, 2026-05-02)

These eleven decisions were locked in by the second adversarial audit and turn every "we'll figure it out at code-time" into a documented invariant. Implementers MUST follow these; deviations require a doc edit first.

| # | Decision | Rationale |
| - | --- | --- |
| **P-1** | `--backfill` is **unbounded** (scans ALL eligible months not in audit log) and idempotent on re-run | First-run safety; the audit-log filter naturally caps work to gaps |
| **P-2** | `csv_zst_sha256` is the SHA-256 of the **`.csv.zst` file bytes**, not the inner CSV | Matches what we actually store; cheap to compute via `sha256sum` |
| **P-3** | `archive_version` is bumped on **row-count drift OR schema mismatch** vs the **partition-specific** prior `_schema.json` (whichever fires first; if no prior `_schema.json` exists for that partition, treat as match — first archive of a partition never bumps version). audit-2 F-INVAR-5: comparison target is the same `(table, month)` partition's own prior sidecar — NOT the most-recent sidecar across all partitions of the table | Catches the "ALTER TABLE adds column" case T9 covers — column would silently disappear if only row-count drift triggered re-archive. Per-partition target lets a re-archived 2025-06 partition record schema-v1 while a 2026-04 partition records schema-v2 in the same table without false drift alarms. |
| **P-4** | Partial-failure exit code: **`rc=2`** if any partition fails. Audit rows written for the successes; failures logged. The 05:30 UTC trim CTE will detect the gap and abort. | Single source of truth — Diagram A line 399 contradiction is removed |
| **P-5** | Log path: `/opt/nt-v3/logs/backups/cold-archive.log` (`scheduler-run.sh` redirect; weekly logrotate) | Matches existing scheduler-run convention (one log per job-name) |
| **P-6** | `cold-restore.sh` default: **`--temp-only`** if neither `--temp-only` nor `--insert-into` passed. **Error** if both passed | Verify-before-destroy on the read side: nothing the operator does at the prompt can mutate live data without explicit `--insert-into` |
| **P-7** | Manual `--table T --partition P` mode **forces** re-archive (bumps `archive_version` regardless of drift) | Manual invocation is an explicit operator action; idempotency is for cron, not for fixes |
| **P-8** | psql connection: **direct TCP** `psql -h nt-v3-postgres -U nt_trading_ops -d nt_trading` over `nautilus-net`. Auth via **`PGPASSFILE=/opt/nt-v3/secrets/.pgpass.cold-archive`** env-var (NOT `~/.pgpass`, because `su-exec 1000:1000` does not set HOME in the alpine scheduler container — `~` would resolve to `/` or worse). Host file mode **0600**, format `nt-v3-postgres:5432:nt_trading:nt_trading_ops:<password>` | No `docker exec` for SQL; the EXEC=1 proxy is reserved for `pgbackrest backup` only. PGPASSFILE is the documented PostgreSQL pattern for non-interactive password supply (postgres.org/docs/16/libpq-pgpass.html). |
| **P-9** | UID/GID: writer runs entirely as **1000:1000** via `scheduler-run.sh`'s `su-exec`; **no root operations**. `setup-host-dirs.sh` pre-creates `/opt/nt-v3/cold-archive` chown 1000:1000 | Matches every other scheduler job; no privilege escalation surface |
| **P-10** | `flock` conflict exit code: **`99`** (matches existing `scheduler-run.sh --conflict-exit-code 99`). Diagram A's "exit 75 if held" is wrong and gets corrected | One number, one meaning, fleet-wide |
| **P-11** | Atomic write: `fsync(2)` of the `.tmp` file + parent dir (via `python3 -c 'os.fsync(...)'` or `sync /tmp/.data.csv.zst.tmp`'s file-arg form on alpine), **not** global `sync(2)` | File-level durability is enough; whole-fs flush penalises the rest of the host |

Pre-flight (F4-4 + F4-9, plus R-1 first-run guard):

- [ ] **R-1 first-run + coverage guard** (audit-2 F-INVAR-4 + audit-3 F-AUDIT3-15 fix): on every invocation, runs the same eligible-months CTE that §4f uses, **per retention-listed table**, and counts how many `(t, m)` pairs are missing from `cold_archive_log`. The "fresh enough for forward mode to heal" window is **`max(per-table retention)`** — currently **365 days** (live_trades; bumps if any retention window grows). Hardcoded constant `R1_FORWARD_HEAL_DAYS=$(get_max_retention_days)` derived at runtime from a bash array seeded by §4d, NOT a literal `18 months` (audit-3 F-AUDIT3-15: literal constants drift away from §4d Layer-1 retention).

  Cases:
  - **0 gaps + audit log non-empty** → proceed in forward mode (default).
  - **Gaps that all fall inside last `R1_FORWARD_HEAL_DAYS`** → proceed in forward mode (default mode picks them up on this or next run; per-table eligible months window is taller than this constant).
  - **Gaps older than `R1_FORWARD_HEAL_DAYS` OR audit log empty**, AND `--backfill` not in `$@` → **abort with `rc=9`** and log: `"audit log has <N> coverage gaps older than R1_FORWARD_HEAL_DAYS=<val> days for tables [t1, t2, ...]; --backfill required to plug them. (P-1; F-INVAR-4: forward-only mode silently skips deep history.)"`. This closes the foot-gun where `cold-archive.sh --backfill --table T --partition P` (single partition) populates the audit log with one row, then forward mode silently skips all other historical months.

- [ ] **R-1 audit-table-missing graceful handling** (audit-3 F-RECOV-4 fix): the very first SELECT in R-1 may hit `ERROR: relation "cold_archive_log" does not exist` after a pgBackRest PITR to a time before the table existed, OR on a cluster that pre-dates Stage 4 deployment. Detect the SQLSTATE 42P01 (`undefined_table`), log INFO `"cold_archive_log absent — applying postgres/init/31_cold_archive_log.sql idempotently"`, then `psql -f /opt/nt-v3/postgres/init/31_cold_archive_log.sql` (the DDL uses `CREATE TABLE IF NOT EXISTS`, so re-applying is safe). Re-run the SELECT. If that ALSO fails, abort with `rc=12` and the original error.

- [ ] **`.pgpass` startup validation** (audit-3 F-OPS-3 fix): before any psql call, `[[ -f /opt/nt-v3/secrets/.pgpass.cold-archive ]]` and `[[ "$(stat -c '%a' /opt/nt-v3/secrets/.pgpass.cold-archive)" == "600" ]]`; otherwise abort `rc=11` with: `"PGPASSFILE missing or wrong mode (want 0600). See PLAN §4a operator step."`. Telegram alert via existing relay so silent failure is impossible (the file's absence currently makes only the 04:00 freshness-check + 05:30 trim CTE fire-drill, with 8 h delay).

- [ ] **Auth-error Telegram alert** (audit-3 F-AUDIT3-5 fix): if any psql exits with stderr matching `password authentication failed|FATAL.*role.*does not exist`, escalate to Telegram via existing relay (`curl -X POST` to nt-v3-telegram-relay) with message `"cold-archive auth FAIL — rotate .pgpass.cold-archive per OPERATIONS.md"` BEFORE the script exit. Otherwise the failure surfaces only via the 05:30 trim abort whose message says nothing about auth.
- [ ] Fail-closed: every retention-listed table MUST be in `ARCHIVE_TABLES`; abort `rc=3` if not (defends WS-3 Phase 1 silent miss)
- [ ] Script-level `flock --conflict-exit-code 99 /var/lock/nt-v3-cold-archive.lock` (defends manual + cron concurrent invocations; P-10)
- [ ] Free-space check: refuse to start with `rc=4` if `df /opt/nt-v3/cold-archive` < 2× expected output
- [ ] **Write-probe** (audit-4 F-BOUND-7): `touch /opt/nt-v3/cold-archive/.write-probe && rm -f /opt/nt-v3/cold-archive/.write-probe` — abort with `rc=4` and log `"cold-archive root not writable as UID 1000:1000 — re-run scripts/setup-host-dirs.sh and verify chown 1000:1000"` if the probe fails. Defends against the case where `data/cold-archive` got `rm -rf`'d on the host and Docker auto-recreated it root-owned.
- [ ] **PG transaction-timeout pre-flight** (audit-4 F-AUDIT4-2): `psql -tA -c "SHOW idle_in_transaction_session_timeout"` — if non-zero AND < 1800000 (= 30 min in ms), log WARNING `"cluster idle_in_transaction_session_timeout=<val> is below recommended 30 min for slow zstd-19 streams; partition aborts may surface as transient rc=2"`. Doesn't block the run; informational.
- [ ] **PG connection-slot pre-flight** (audit-4 F-BOUND-5): on `--backfill` mode only, probe `(SHOW max_connections) - (SELECT count(*) FROM pg_stat_activity)` — if available slots < 15, abort `rc=4` with `"only <N> connection slots free; --backfill needs ~15. Retry off-peak or raise PG max_connections."`

Main loop (per (table, month), isolated try/except — F4-5):

- [ ] Determine partitions to archive — backfill mode (`--backfill`) returns ALL eligible months not in audit log (P-1 unbounded); forward mode (default) gap-fills the months covered by the last `R1_FORWARD_HEAL_DAYS` days (= 365 days at present → ≈ last 12-13 monthly partitions per table). Audit-4 F-AUDIT4-7 + F-CONTRA-2: replaces stale "18 months" wording. Idempotent on re-run.
- [ ] **Live row-count vs `cold_archive_log.rows_archived` comparison** → re-archive if drift (F4-2)
- [ ] **Schema comparison vs prior `_schema.json`** (P-3) → if column set differs from `information_schema.columns`, re-archive AND bump `archive_version` (covers T9 ADD COLUMN case)
- [ ] **R-2 predicate drift check** (audit-3 F-AUDIT3-6 disambiguation): TWO comparisons run in parallel: (1) `cold_archive_log.predicate_canonical_v < PREDICATE_CANONICAL_VERSIONS[$T]` (cheap integer, definitive — bumped by hand whenever §4d is edited); (2) `cold_archive_log.predicate_used != $current_predicate_text` (whitespace-insensitive after `tr -s ' \n\t' ' '`). EITHER triggers re-archive (bumps `archive_version` AND syncs `predicate_canonical_v`). The integer is the source of truth; the text comparison is a safety net catching the case where someone edits the bash array but forgets to bump the version. On mismatch, **log WARNING + Telegram alert** (`PREDICATE DRIFT: $T canonical_v=stored→current=...; archived with '$old' but §4d now says '$new'`); proceed with new predicate. Catches §4d edits that didn't propagate to the writer.
- [ ] Atomic write: `psql --single-transaction -v ON_ERROR_STOP=1` BEGIN ISOLATION LEVEL REPEATABLE READ → `\COPY (SELECT * FROM $T WHERE $predicate ORDER BY $partition_col) TO STDOUT WITH (FORMAT csv, HEADER true, FORCE_QUOTE *)` → pipe to **`zstd -19 --long=24 -T2 -o $FINAL_DIR/.data.csv.zst.tmp`** (audit-3 F-OPS-1: `--long=24` caps the decompression window at 16 MB so the writer fits comfortably under the scheduler container's `mem_limit: 128m`; default `--long` is `--long=27` = 128 MB which would OOM the container under load. Compression ratio loss vs `--long=27` is < 2 % on real candles data) → **fsync the .tmp file + parent dir (P-11)** → `mv -f $FINAL_DIR/.data.csv.zst.tmp $FINAL_DIR/data.csv.zst`. **audit-4 F-AUDIT4-1 fix**: tmpfile is in the SAME directory as the final path (i.e. inside the bind-mount, NOT in `/tmp` which is tmpfs). Cross-FS `mv` is NOT atomic (it degrades to copy + unlink, vulnerable to mid-write kill-9 leaving a half-written file at FINAL); same-dir `mv` is the rename(2) syscall which is atomic on ext4 / xfs / btrfs.
- [ ] **`_schema.json` sidecar** (D-7 schema below) emitted next to `data.csv.zst`
- [ ] `csv_zst_sha256` computed via `sha256sum data.csv.zst | cut -d' ' -f1` (P-2)
- [ ] `csv_zst_bytes` computed via `stat -c%s data.csv.zst`
- [ ] **Audit-log UPSERT** in single PG transaction (TIERING.md Diagram A STEP 6 shows the exact INSERT … ON CONFLICT)
- [ ] `_archive_manifest.json` jq-atomic update (D-6 schema below)
- [ ] On any per-partition error: log to `/opt/nt-v3/logs/backups/cold-archive.log` (P-5), `rm -f /tmp/.data.csv.zst.tmp`, `continue` to next partition. **Exit `rc=2`** at end of run if any partition failed (P-4).

**File-first durability (audit-3 F-AUDIT3-16 idempotency note)**: STEPS 4 (mv) and 6 (audit UPSERT) are NOT a single atomic transaction across the file system + PG. If the `mv` succeeds and the `INSERT … ON CONFLICT` then fails (PG bounce, network drop), the file exists on disk but the audit row is missing. This is **acceptable**: the next forward-mode run reads `cold_archive_log` and sees no row for that partition → re-archives → file is overwritten with new SHA → audit row inserted. `archive_version=1` (first audit-row UPSERT for that partition). Operator-visible side-effect: re-emitting the same data once is cheap and idempotent. **Truth-source rule (F-AUDIT3-16)**: `cold_archive_log` is the canonical truth; if the file exists on disk without an audit row, treat it as "not yet archived" and re-archive. Never the reverse — an audit row without a file is an integrity error and surfaces via `--verify` mode (rc=3).

**Empty-partition rule (audit-4 F-BOUND-2)**: When `live_count = 0` for an eligible partition (zero source rows match the predicate), the writer **DOES** emit the partition: a CSV file containing only the header row + sidecar + audit row with `rows_archived=0, csv_zst_bytes=<header-only-size>, csv_zst_sha256=<computed>`. This keeps the trim CTE clean (`c.rows_archived < e.live_count` is FALSE for `0 < 0`, so the CTE returns no row, and trim proceeds). Skipping empty partitions would create false-positive trim aborts. Storage cost is negligible (~50 bytes per empty partition).

**`_last_run.json` write order (audit-4 F-AUDIT4-4)**: `_last_run.json` is written **BEFORE** `_archive_manifest.json` (reverse of intuitive order). Reasoning: if both writes fail in sequence, `_last_run.json` is what `--retry-failures` consumes; we want it correct even if the manifest update later crashed. Manifest is regenerable from `cold_archive_log` truth on the next run; `_last_run.json` is the only durable record of "which partitions failed in the most recent attempt".

**Concurrent restore-during-rearchive race (audit-4 F-BOUND-4)**: Briefly (sub-second), an operator-triggered `cold-restore.sh` may read the new file content (post-STEP 4) but the OLD audit-row SHA (pre-STEP 6). Restore fails rc=3 (SHA mismatch). Workaround: wait 1 minute and retry. Documented in OPERATIONS.md so operators don't escalate the false-positive.

#### 4c.1 `_schema.json` sidecar — concrete schema (D-7)

One file per partition, written next to `data.csv.zst`. Concrete example for `candles/year=2025/month=08/_schema.json`:

```json
{
    "table_name": "candles",
    "partition_key": "2025-08-01",
    "archive_version": 1,
    "archived_at": "2026-05-03T02:00:34Z",
    "rows_archived": 11_184_532,
    "csv_zst_sha256": "9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a39281706f5e4d3c2b1a0",
    "csv_zst_bytes": 142_867_104,
    "predicate_used": "date_trunc('month', ts)::date = '2025-08-01' AND ts < now() - INTERVAL '180 days'",
    "predicate_canonical_v": 1,
    "columns": [
        { "name": "ts",        "pg_type": "timestamp with time zone", "not_null": true,  "ordinal": 1 },
        { "name": "symbol",    "pg_type": "text",                     "not_null": true,  "ordinal": 2 },
        { "name": "interval",  "pg_type": "text",                     "not_null": true,  "ordinal": 3 },
        { "name": "open",      "pg_type": "numeric(20,8)",            "not_null": false, "ordinal": 4 },
        { "name": "high",      "pg_type": "numeric(20,8)",            "not_null": false, "ordinal": 5 },
        { "name": "low",       "pg_type": "numeric(20,8)",            "not_null": false, "ordinal": 6 },
        { "name": "close",     "pg_type": "numeric(20,8)",            "not_null": false, "ordinal": 7 },
        { "name": "volume",    "pg_type": "numeric(20,8)",            "not_null": false, "ordinal": 8 }
    ]
}
```

Rules:

- `pg_type` values **MUST** be the literal `information_schema.columns.data_type` text (e.g. `timestamp with time zone`, NOT `TIMESTAMPTZ`) so `cold-restore.sh` can paste them straight into a `CREATE TEMP TABLE` DDL without translation.
- `not_null` is the **inverted** boolean of `information_schema.columns.is_nullable` (the latter returns `'YES'`/`'NO'` strings). Writer derivation: `not_null = (is_nullable == 'NO')`. Audit-3 F-SQL-6.
- All timestamps in `_schema.json` and `_last_run.json` are **UTC** (Z suffix). Partition columns must be **TIMESTAMPTZ** (audit-3 F-SQL-4): on `timestamp without time zone`, `date_trunc('month', ts)::date` would respect session timezone, partitioning rows into the wrong month if the cron-runner's TZ differs from PG's. All currently-listed §4d tables verified TIMESTAMPTZ via live `\d` probe (2026-05-02).
- `predicate_canonical_v` is the version of the §4d canonical predicate text the writer used. Bump in lockstep with §4d edits (the `validate-storage-predicates.sh` pre-commit hook in §4h enforces this). R-2 compares this to the live §4d table on the next run.
- `predicate_used` is **for audit only** (audit-3 F-SQL-7). Never `eval` or shell-expand it; treat the column as inert text in any future tooling.
- The whole file is a single JSON object — `jq -e .columns[].pg_type _schema.json` must parse cleanly.

#### 4c.2 `_archive_manifest.json` — concrete schema (D-6)

One file at the cold-archive root, atomically rewritten via `jq … > .tmp && mv`. Top-level structure:

```json
{
    "schema_version": 1,
    "last_run": "2026-05-03T02:01:47Z",
    "tables": {
        "candles": {
            "predicate_canonical_v": 1,
            "partitions": {
                "2025-08-01": { "rows": 11184532, "bytes": 142867104, "sha256": "9f8e…", "archive_version": 1, "archived_at": "2026-05-03T02:00:34Z" },
                "2025-09-01": { "rows": 10932118, "bytes": 138421095, "sha256": "ab12…", "archive_version": 2, "archived_at": "2026-05-03T02:00:51Z" }
            }
        },
        "candles_5m":     { "predicate_canonical_v": 1, "partitions": { … } },
        "funding_rates":  { "predicate_canonical_v": 1, "partitions": { … } },
        "order_events":   { "predicate_canonical_v": 1, "partitions": { … } },
        "live_trades":    { "predicate_canonical_v": 1, "partitions": { … } },
        "portfolio_stats":{ "predicate_canonical_v": 1, "partitions": { … } },
        "reconciliation_log": { "predicate_canonical_v": 1, "partitions": { … } }
    }
}
```

Rules:

- File is **rewritten** atomically each run via `jq … > .tmp && mv .tmp _archive_manifest.json` (no append-with-truncate races).
- `cold_archive_log` (PG audit table) is the canonical truth; the manifest is a **convenience read for operators** who want to `cat _archive_manifest.json | jq` without psql access. Any disagreement: trust PG.
- **Hand-edits to `_archive_manifest.json` are silently overwritten** on the next `cold-archive.sh` run (audit-2 F-INVAR-2 doc gap). Operators wanting durable changes must edit `cold_archive_log` directly via psql — the next run will re-emit the manifest from PG truth.
- A separate `_last_run.json` with `{ run_started, run_finished, rc, partitions_attempted, partitions_succeeded, partitions_failed }` is written for monitoring scrape (Telegram-relay can `cat` it on demand).
- **busybox crond does NOT catch up missed runs** (audit-2 Item 8). If `nt-v3-backup-scheduler` is stopped at 02:00 UTC for any reason (host reboot, `docker compose stop`, container restart > 60 s), that day's cold-archive simply does not run. The next run fires at the NEXT scheduled 02:00 UTC. The 04:00 UTC `backup-freshness-check` Telegram alert + the 05:30 UTC trim CTE coverage gate together ensure no silent data loss — trim aborts the day after a missed cold-archive until the next run heals. This is the same design as every other scheduler job (pgbackrest, pg-backup tiers, disk-watch).

Cron line:

- [ ] Add to `postgres/scheduler/crontab`:

  ```cron
  # Cold-tier archive — 02:00 UTC daily, before pgbackrest at 03:00.
  # audit-3 F-OPS-2: nominally collides with pg_dump weekly (`0 2 * * 0`) on
  # Sundays. Both run via separate scheduler-run.sh invocations with their own
  # flock files so they cannot block each other; combined I/O on Sunday 02:00
  # UTC is acceptable on a quiet host. If the Sunday peak ever becomes a
  # latency issue, stagger this line to `30 2 * * *` (cold-archive at 02:30)
  # — but the trim-CTE 3.5h gap math at 05:30 UTC must be revisited if so.
  0 2 * * * /opt/scheduler-run.sh cold-archive /opt/nt-v3/scripts/cold-archive.sh
  ```

Modes (audit-3 F-AUDIT3-18 modes-table refresh + F-RECOV-1 + F-RECOV-2):

- [ ] `--dry-run`: prints partitions that would be archived; no DB read of source tables, no disk write. Cheap; safe on any state.
- [ ] `--backfill`: scans ALL eligible historical months not yet in audit log (P-1 — unbounded). Required on first run AND any time R-1 detects a coverage gap older than `R1_FORWARD_HEAL_DAYS` (= max retention, 365 d at present).
- [ ] `--table T --partition YYYY-MM-01`: single-partition manual mode (P-7 — forces re-archive regardless of drift; bumps `archive_version`). For surgical fixes after operator-side data corrections.
- [ ] **`--retry-failures`** (audit-3 F-RECOV-1): reads `_last_run.json`, identifies partitions with `status=failed` from the most recent run, re-runs ONLY those (uses forward-mode logic, NOT P-7 force-bump). For healing a transient-error rc=2 run without manual reconstruction.
- [ ] **`--verify [--table T] [--partition P]`** (audit-3 F-RECOV-2): SHA-only mode — re-hashes `data.csv.zst` files, compares to `cold_archive_log.csv_zst_sha256`, never reads from source tables nor writes anything. Output one line per partition: `STATUS T P sha_match bytes`. Exits `rc=0` if all match, `rc=3` on any mismatch. Safe on any cluster state.
- [ ] (default) forward mode: gap-fills last `R1_FORWARD_HEAL_DAYS` months (idempotent — skips months already covered with matching row counts).

### 4d. Per-table archive predicate table

**The lemma being maintained (audit-2 F-INVAR-3 clarification)**: archive predicate is the trim predicate AND-d with a partition filter. The **union of archive predicates across all eligible $part values is logically equivalent to the trim predicate** — every row that the trim would delete is in exactly one archive partition, and every row in any archive partition would be deleted by trim. This is what F4-3 + F4-6 enforce, and it is what test T1 (§4g) verifies via _coverage equality_ (`sum_of_archive_counts = trim_count`), NOT via text equality of the WHERE clauses (which differ by the partition filter).

**`predicate_canonical_v` baseline = 1** for every row in the table below as of 2026-05-02. Any future edit to a predicate in this table MUST: (a) bump that row's `predicate_canonical_v` here, (b) update the matching `PREDICATE_CANONICAL_VERSIONS` entry in `cold-archive.sh`, (c) commit both in the same change. R-2 drift detection then auto-heals on the next cold-archive run by re-emitting affected partitions under the new predicate. **Operator-visible side-effect of any §4d edit**: the trim CTE at 05:30 UTC will return rows for the day immediately following the edit (audit log still reflects the OLD predicate; live counts reflect the NEW). This is the verify-before-destroy circuit-breaker working as intended — trim aborts, Telegram alerts, the next 02:00 UTC run heals the gap, trim resumes the day after. Plan a §4d edit accordingly (e.g., merge in the morning so the abort/heal cycle completes before the operator's review window).

| Table | Partition col | Archive predicate | Trim predicate (must match) |
| --- | --- | --- | --- |
| `candles` | `ts` | `date_trunc('month', ts)::date = $part AND ts < now() - INTERVAL '180 days'` | `ts < now() - INTERVAL '180 days'` |
| `candles_5m` | `ts` | same | same |
| `funding_rates` | `ts` | same | same |
| `order_events` | `created_at` | `date_trunc('month', created_at)::date = $part AND created_at < now() - INTERVAL '180 days'` | `created_at < now() - INTERVAL '180 days'` |
| `live_trades` | `exit_ts` | `date_trunc('month', exit_ts)::date = $part AND exit_ts IS NOT NULL AND exit_ts < now() - INTERVAL '365 days' AND status IN ('closed', 'reconciled_closed')` | `exit_ts IS NOT NULL AND exit_ts < now() - INTERVAL '365 days' AND status IN ('closed', 'reconciled_closed')` |
| `portfolio_stats` | `created_at` (per F4-7; live PG probe 2026-05-02 confirmed schema has `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, NOT `ts`) | `date_trunc('month', created_at)::date = $part` (no age filter — ARCHIVE-ONLY) | NEVER trim (user override) |
| `reconciliation_log` | `created_at` | `date_trunc('month', created_at)::date = $part AND created_at < now() - INTERVAL '180 days'` | `created_at < now() - INTERVAL '180 days'` |
| `"order"` (NT-core; WS-3 Phase 1) | `created_at` | `date_trunc('month', created_at)::date = $part AND created_at < now() - INTERVAL '180 days'` | `created_at < now() - INTERVAL '180 days'` |
| `"order_event"` (NT-core; WS-3 Phase 1) | `created_at` | same | same |
| `"position"` (NT-core; WS-3 Phase 1) | `created_at` | `date_trunc('month', created_at)::date = $part AND closing_order_id IS NOT NULL AND created_at < now() - INTERVAL '365 days'` | `closing_order_id IS NOT NULL AND created_at < now() - INTERVAL '365 days'` |
| `"trade"` (NT-core; WS-3 Phase 1) | `created_at` | `date_trunc('month', created_at)::date = $part AND created_at < now() - INTERVAL '180 days'` | `created_at < now() - INTERVAL '180 days'` |
| `"account_event"` (NT-core; WS-3 Phase 1) | `created_at` | same | same |
| `instrument` (NT-core; WS-3 Phase 1) | `created_at` | `date_trunc('month', created_at)::date = $part` (no age filter — ARCHIVE-ONLY snapshot) | NEVER trim (reference data) |
| `general` / `trader` / `account` / `client` / `strategy` / `currency` / `chain` (NT-core; reference) | n/a — NO timestamp column | NOT archived to cold tier (probed live PG 2026-05-02: these tables have only `id` + payload, no `created_at` / `ts_*`). They are pure reference data; pgBackRest covers them; total size < 1 KB each. | NEVER trim |
| `"bar"` / `"quote"` / `"signal"` / `"custom"` (NT-core; deferred) | DEFER to Phase 2 | not used by ns4dca-ctl in Phase 1 | not used in Phase 1 |

**`live_trades.status` enumeration drift watch (audit-4 F-AUDIT4-6)**: probed live PG 2026-05-02 — distinct values `{open, closed, reconciled_closed}`. The `IN ('closed', 'reconciled_closed')` archive predicate covers both terminal states. **If a future code change introduces a new terminal status** (e.g. `cancelled`), it will be silently excluded from BOTH archive AND trim — rows will accumulate forever in the hot tier. Pre-commit lint (§4h `validate-storage-predicates.sh`) MUST also probe `SELECT DISTINCT status FROM live_trades` against an allowlist baked into the lint script; mismatch fails the commit with `"new live_trades.status value <x> seen in PG; review §4d predicate before merging"`. T12 should also exercise this branch.

**`reconciliation_log` decision (audit-2 D-5, 2026-05-02)**: probed live PG — 18 586 rows, `created_at TIMESTAMPTZ NOT NULL` (already a clean partition column), date range 2026-04-19 → 2026-04-30. Table has gone silent post-WS-2.1 log-truth deploy (HANDOVER F-8 silence investigation pending). Stage 4 includes it on the same 180-day window as other audit/event tables: this guarantees the existing rows are tiered to cold storage even if F-8 ultimately decides to retire the table — the historical audit trail is preserved either way. If F-8 concludes the table should be dropped entirely, Stage 5/WS-3 cleanup can remove it from this list at that time; until then, the predicate above is the locked-in archive contract.

### 4e. Restore (`scripts/cold-restore.sh`)

```text
Usage: cold-restore.sh --table NAME --from YYYY-MM-DD --to YYYY-MM-DD
                       [--temp-only | --insert-into TARGET_TABLE]
                       [--force] [--allow-schema-drift]
```

- [ ] **Default `--temp-only`**: `CREATE TEMP TABLE ${TABLE}_restored ...; \COPY FROM PROGRAM 'zstd -dc ...' WITH (FORMAT csv, HEADER true);`. No insertion into real tables.
- [ ] `--insert-into TARGET`: appends to a real table; refuses non-empty target without `--force`
- [ ] `--allow-schema-drift`: relaxes column-set match (compares against `_schema.json` instead of live target schema)
- [ ] **SHA256 verify before read**: looks up `cold_archive_log.csv_zst_sha256` and re-hashes the file; abort on mismatch
- [ ] Refuses to overwrite live cluster path

### 4f. Verify-before-destroy contract (`scripts/hot-tier-trim.sh`)

When Stage 2 trim is promoted to real, the trim script's pre-flight MUST run this query at 05:30 UTC and abort if it returns any rows (F4-1 + F4-4 + F4-6). Each `UNION ALL` block uses the **identical** WHERE-clause text from §4d archive predicates — when §4d changes, this CTE changes in lockstep (and R-2 detects writer/§4d mismatches).

```sql
WITH eligible_months AS (
    -- candles
    SELECT 'candles' AS t,
           date_trunc('month', ts)::date AS m,
           count(*) AS live_count
      FROM candles
     WHERE ts < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', ts)

    UNION ALL
    -- candles_5m
    SELECT 'candles_5m' AS t,
           date_trunc('month', ts)::date AS m,
           count(*) AS live_count
      FROM candles_5m
     WHERE ts < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', ts)

    UNION ALL
    -- funding_rates
    SELECT 'funding_rates' AS t,
           date_trunc('month', ts)::date AS m,
           count(*) AS live_count
      FROM funding_rates
     WHERE ts < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', ts)

    UNION ALL
    -- order_events
    SELECT 'order_events' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM order_events
     WHERE created_at < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', created_at)

    UNION ALL
    -- live_trades (only terminal-closed and aged 365d+)
    -- audit-3 F-SQL-1 + F-SQL-3: status set is {'open','closed','reconciled_closed'}
    -- (probed live PG); both terminal statuses must be archived/trimmed.
    -- exit_ts IS NOT NULL guards against the data-bug case where status flips
    -- to a terminal value without exit_ts being populated.
    SELECT 'live_trades' AS t,
           date_trunc('month', exit_ts)::date AS m,
           count(*) AS live_count
      FROM live_trades
     WHERE exit_ts IS NOT NULL
       AND exit_ts < now() - INTERVAL '365 days'
       AND status IN ('closed', 'reconciled_closed')
     GROUP BY date_trunc('month', exit_ts)

    UNION ALL
    -- reconciliation_log (180-day window per §4d D-5 decision)
    SELECT 'reconciliation_log' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM reconciliation_log
     WHERE created_at < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', created_at)

    -- portfolio_stats: NEVER trim (user override) — deliberately omitted
    -- reconciliation_log: included above (180-day window per §4d D-5)
    -- NT-core canonical tables ("order"/"order_event"/"position"/"trade"/
    -- "account_event"): populated by CDC translator under WS-3 Option E
    -- (see WS3_OPTION_E_PLAN.md; the older WS3_PHASE1_RUNBOOK.md is superseded)
)
SELECT e.t, e.m, e.live_count, c.rows_archived, c.archive_version
  FROM eligible_months e
  LEFT JOIN cold_archive_log c
    ON c.table_name = e.t
   AND c.partition_key = e.m
 WHERE c.rows_archived IS NULL          -- never archived
    OR c.rows_archived < e.live_count;  -- coverage drift
```

Behavior:

- ROW COUNT = 0 → proceed to DELETE + VACUUM ANALYZE
- ROW COUNT > 0 → abort with `rc=10`, log all returned rows to `/opt/nt-v3/logs/backups/hot-tier-trim.log`, alert via Telegram relay: `"TRIM ABORTED: <N> partitions un/under-archived; see cold_archive_log; cold-archive may have failed at 02 Z"`
- Operator can override via `hot-tier-trim.sh --force-skip-verify` (logs a SECURITY-level event; intended for manual recovery, never automatic)

### 4g. Test plan

- [ ] T1 — predicate equivalence: archive predicate ≡ trim predicate per table (SQL comparison)
- [ ] T2 — round-trip: archive small partition → `cold-restore.sh --temp-only` → `count(*)` matches `rows_archived`; sample-row hash matches source
- [ ] T3 — backfill: clear audit log → `--backfill` → every eligible month covered for every retention-listed table
- [ ] T4 — concurrency: parallel cron + manual invocations → second exits LOCK_HELD; no torn writes
- [ ] T5 — drift re-archive: delete a row from PG → re-run → `archive_version` increments + new sha256
- [ ] T6 — failure injection: kill -9 mid-zstd → re-run → `.tmp` cleaned up, no `data.csv.zst` corruption
- [ ] T7 — tool independence: `zstd -dc data.csv.zst | python -c 'import csv,sys; print(len(list(csv.DictReader(sys.stdin))))'` matches audit count
- [ ] T8 — verify-before-destroy: delete one `cold_archive_log` row → `hot-tier-trim.sh --dry-run` aborts with expected error
- [ ] T9 — schema drift: `ALTER TABLE candles ADD COLUMN x int` → next archive run records new column in `_schema.json`; restore with `--allow-schema-drift` succeeds
- [ ] T10 — disk pressure: force `df` below threshold → writer exits cleanly rc=4, no partial files
- [ ] **T11 — R-1 first-run + coverage guard** (audit-3): `TRUNCATE cold_archive_log;` then run `cold-archive.sh` with no flags → exit `rc=9`, log message references "--backfill required". Re-run with `--backfill` → proceeds, all eligible months covered.
- [ ] **T12 — predicate_canonical_v drift re-archive** (audit-3): bump `live_trades` row in §4d (e.g. add a status to the IN list) AND bump that row's `predicate_canonical_v` from 1 to 2 AND update `cold-archive.sh`'s `PREDICATE_CANONICAL_VERSIONS[live_trades]` literal. Run pre-commit lint → passes. Run `cold-archive.sh` → R-2 fires WARNING for affected partitions; `archive_version` AND `predicate_canonical_v` increment in `cold_archive_log`. Verify Telegram alert fires.
- [ ] **T13 — `--verify` mode** (audit-3): run `cold-archive.sh --verify --table candles --partition 2025-08-01` → output line shows `OK candles 2025-08-01 sha_match bytes`. Tamper one byte in the file → re-run → `MISMATCH candles 2025-08-01` and rc=3.
- [ ] **T14 — `--retry-failures`** (audit-3): inject a network blip (e.g. `iptables` block scheduler→postgres mid-run) so cold-archive exits rc=2 with two failed partitions. Restore connectivity. Run `cold-archive.sh --retry-failures` → only the two failed partitions re-archive; successful partitions left untouched (no `archive_version` bump).
- [ ] **T15 — auth-failure Telegram alert** (audit-3): rotate `nt_trading_ops` password without updating `.pgpass.cold-archive`. Run `cold-archive.sh` → exits non-zero, Telegram message `"cold-archive auth FAIL — rotate .pgpass.cold-archive per OPERATIONS.md"` arrives.
- [ ] **T16 — busybox crond no-catchup** (audit-3 Item 8): `docker compose stop nt-v3-backup-scheduler` at 01:55 UTC; `docker compose start` at 02:30 UTC. Verify no cold-archive ran for that day; trim CTE at 05:30 UTC aborts; next 02:00 UTC heals normally.
- [ ] **T17 — post-PITR audit-table absent** (audit-3 F-RECOV-4): drop `cold_archive_log`. Run `cold-archive.sh` → R-1 detects 42P01, applies DDL idempotently, proceeds.
- [ ] **T18 — predicate divergence pre-commit lint** (audit-3 F-OPS-6): edit one §4d row's WHERE text without updating `cold-archive.sh` or `hot-tier-trim.sh`. `git commit` → pre-commit hook aborts with diff message identifying the three drifted locations.

### 4h. Image changes + lint

- [ ] `postgres/scheduler/Dockerfile`: add `postgresql16-client zstd jq` to `apk add` (~15 MB total)
- [ ] `postgres/scheduler/Dockerfile`: add `RUN adduser -D -u 1000 -g 1000 nt-runner` BEFORE the existing `chown -R 1000:1000 /opt/nt-v3/logs` line (audit-3 F-SEC-2: alpine doesn't auto-create UID 1000; without an `/etc/passwd` entry, `su-exec 1000:1000` works but `~` resolution and a few PG client edge-cases break — `nt-runner` is just a name for UID 1000, no shell login needed)
- [ ] **Pre-commit hook** (audit-3 F-OPS-6): create `scripts/validate-storage-predicates.sh` — extracts archive predicate text from `STORAGE_TIERING_PLAN.md §4d` rows + the `PREDICATE_CANONICAL_VERSIONS` array literal in `cold-archive.sh` + the WHERE clauses inside `hot-tier-trim.sh`'s pre-flight CTE, compares them whitespace-insensitively, exits non-zero on any mismatch. Wire into `.husky/pre-commit` (or `.git/hooks/pre-commit`) so a §4d edit cannot ship without lockstep updates to writer + trim. Defends the verify-before-destroy invariant from silent erosion across edits.

### 4h.1 Centralized exit-code table (audit-3 F-AUDIT3-11)

| Script | Code | Meaning |
| --- | --- | --- |
| `cold-archive.sh` | 0 | All partitions archived; audit log + manifest in sync |
| `cold-archive.sh` | 2 | At least one partition failed (per-partition try/except — P-4); successes audit-logged |
| `cold-archive.sh` | 3 | Pre-flight: retention table missing from `ARCHIVE_TABLES` (fail-closed F4-4) |
| `cold-archive.sh` | 4 | Pre-flight: `df` < 2× expected output (disk-full guard) |
| `cold-archive.sh` | 9 | R-1 first-run guard: audit log empty/short of `R1_FORWARD_HEAL_DAYS` AND no `--backfill` |
| `cold-archive.sh` | 11 | R-1 startup: PGPASSFILE missing or wrong mode (audit-3 F-OPS-3) |
| `cold-archive.sh` | 12 | R-1 audit-table missing AND DDL re-apply also failed (audit-3 F-RECOV-4) |
| `cold-archive.sh` | 99 | flock conflict (already running — P-10) |
| `cold-restore.sh` | 0 | Restore to TEMP table (or `--insert-into TARGET`) succeeded |
| `cold-restore.sh` | 3 | SHA-256 mismatch on a restore-target partition |
| `cold-restore.sh` | 4 | Schema drift between archive sidecar and live target (without `--allow-schema-drift`) |
| `cold-restore.sh` | 5 | `--insert-into TARGET` aimed at non-empty target without `--force` |
| `cold-restore.sh` | 6 | `cold_archive_log` row missing for one of the requested partitions (without `--force`) |
| `hot-tier-trim.sh` | 0 | Pre-flight CTE returned 0 rows; DELETE + VACUUM ANALYZE proceeded |
| `hot-tier-trim.sh` | 10 | Pre-flight CTE returned ≥ 1 row; trim aborted (verify-before-destroy fail-closed) |

### 4i. Commit

- [ ] One commit: `feat(storage): cold-tier CSV+zstd writer (WS-1 Stage 4 v3 PG-native)`

**Acceptance**: `cold-archive.sh --backfill` covers every eligible month for every retention-listed table; `cold_archive_log` populated; T1+T2+T7+T8 pass; cron line in scheduler crontab fires nightly; manual restore drill round-trip via `cold-restore.sh --temp-only` succeeds.

---

## Stage 5 — Decommission pg_dump

**Eligibility gate** (audit-1 F-S5-1): only after Stages 3 + 4 healthy for ≥24 h, then 7 additional days clean before the destructive `rm -rf`. Earliest deletion = Stage-4-ship-date + 8 days = **2026-05-09 at earliest** (if no failures intervene).

### 5a. Pre-flight verification (read-only)

- [ ] Confirm pgBackRest has at least one successful full backup + 24 h of WAL: `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 info` shows `db (current)` with `wal start/stop` ≥ 24 h apart
- [ ] Confirm cold-archive has produced at least one nightly run: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT max(archived_at) FROM cold_archive_log"` is within last 26 hours
- [ ] Stage 6 drills 1+2+3+4+5 ALL passed and documented in `STORAGE_TIERING.md` Recovery Scenarios section
- [ ] Run pre-shrink size probe: `du -sh /home/neelesh/NT-V3/data/postgres-backups/` — record output in commit message (audit-1 F-S5-6)

### 5b. `scripts/restore.sh` rewrite (audit-1 F-S5-3 — HIGH priority blocker)

The current `scripts/restore.sh` is hardcoded for `*.sql.gz` files in `./backups/`. After Stage 5, those files no longer exist; without rewrite, `restore.sh` becomes a silent no-op.

Rewrite contract:
- [ ] Detect `data/pgbackrest-repo/` presence; abort with clear error if missing
- [ ] Default behavior: `pgbackrest restore --stanza=nt-v3 --target-dir=/tmp/nt-v3-restore-$(date +%s)` (scratch path, NOT live cluster)
- [ ] Retain existing schema-drop safety checks but apply against the scratch clone, not live PG
- [ ] Add `--into-live` flag with HARD warning + confirmation prompt for the rare disaster recovery case
- [ ] Add `--from-cold-archive --table T --partition P` mode that proxies to `cold-restore.sh` (one operator entry point for both restores)

### 5c. Snapshot of `data/postgres-backups/` (audit-1 F-S5-4 — HIGH)

- [ ] **Destination**: `data/_attic/postgres-backups-pre-decommission-$(date -u +%Y%m%d).tar.zst` (kept inside repo data dir under `_attic` subfolder; gitignored)
- [ ] **Lifetime**: kept indefinitely — historical artifact for audit. Operator can manually delete after 1 year if disk pressure
- [ ] **Size expectation**: ~16 GB historically, but Stage 8 cut hourly retention 24→6, so current estimate is < 8 GB. Confirm via pre-flight probe above.
- [ ] Add `data/_attic/` to `.gitignore` if not already present
- [ ] Snapshot command: `tar --use-compress-program='zstd -19 --long=24 -T2' -cf data/_attic/postgres-backups-pre-decommission-$(date -u +%Y%m%d).tar.zst -C data postgres-backups/`

### 5d. Cron + script removal

- [ ] Remove pg_dump cron lines (3 lines: hourly/daily/weekly) from `postgres/scheduler/crontab` lines 31-33
- [ ] Move `scripts/pg-backup.sh` → `scripts/_attic/pg-backup.sh` (preserve git history; `git mv`)
- [ ] Verify no other component depends on pg_dump output (audit-1 F-S5-7 confirmed clean as of 2026-05-02; re-verify with `grep -rl "pg-backup\|backups/hourly\|backups/daily\|backups/weekly" --include='*.sh' --include='*.yml' --include='*.py'` before commit)
- [ ] `docker compose restart nt-v3-backup-scheduler` and confirm crond logs no errors

### 5e. Doc updates

- [ ] Update `docs/sys_docs/OPERATIONS.md` recovery section to point at `scripts/restore.sh` (rewritten) and `scripts/cold-restore.sh`
- [ ] Update `docs/QUICKSTART.md` if it mentions `backups/{hourly,daily,weekly}/`
- [ ] CHANGELOG `[3.1.12]` entry — pg_dump retired; disk reclamation + restore.sh rewrite (audit-1 F-S5-10)
- [ ] Commit: `chore(storage): decommission pg_dump (replaced by pgBackRest + CSV+zstd cold tier)`

### 5f. Final deletion (after 7-day soak)

- [ ] **Eligibility — define "clean"** (audit-2 F-G2-2): pgBackRest + cold-archive both clean for 7 consecutive days post-5d commit. Operational definition: `docker logs nt-v3-backup-scheduler --since 7d 2>&1 | grep -E "FAIL|FATAL|rc=2|rc=10|ERROR"` returns ZERO lines AND `cold_archive_log` has 7 daily rows for every retention-listed table (forward mode covers them) AND `pgbackrest --stanza=nt-v3 info` shows no missed full/diff. If any of these checks fails, restart the 7-day clock at the day the issue was resolved.
- [ ] **Two-phase rollback strategy** (audit-2 F-A2-4 clarification — supersedes earlier text):
  - **Days 1-7 (before `rm -rf`)**: rollback uses `pgbackrest restore` against the live pgBackRest archive. This handles any time-travel up to ~14 days back (limited by `repo1-retention-full=2 + diff=7` config). The `data/postgres-backups/` directory is still on disk during this window — if a problem demands recovery from > 14 days back, you can also `pg_restore` from there as the historical fallback.
  - **Day 8+ (after `rm -rf`)**: live pgBackRest archive is the ONLY recovery path for recent state (< 14 days back). For state OLDER than the pgBackRest retention window, the **`.tar.zst` snapshot from §5c is the only artifact left** — extract it back to a scratch dir and `pg_restore` the relevant tier (the same procedure that worked pre-Stage-5). The `.tar.zst` is therefore both an audit artifact AND a deep-history rollback target; that's why §5c keeps it indefinitely.
- [ ] `rm -rf data/postgres-backups`
- [ ] Final disk-budget check: `du -sh data/` — should now be ~9.5 GB total per `STORAGE_TIERING.md` budget table
- [ ] Commit: `chore(storage): rm pre-decommission pg_dump archive after 7-day soak`

**Acceptance**: all recovery flows go through pgBackRest or cold-restore; no remaining cron jobs invoking pg_dump; restore.sh tested end-to-end on a scratch path; .tar.zst archive of the pre-decommission state preserved indefinitely.

---

## Stage 6 — Restore drill

Practice the recovery procedures so they're known to work. Five drills; drills 3+4+5 are read-only and safe on the live cluster, drills 1+2 MUST use a scratch path (audit-1 F-S5-11). Stage 6 runs BEFORE WS-3 Phase 1 so the simpler ~10-table recovery contract is validated before the 17 NT-core canonical tables (`account`, `"order"`, `"position"`, `trade`, `instrument`, etc.) enter the picture.

### Stage 6 pre-flight (audit-2 F-A2-6)

Before any drill, verify the prerequisites the drills assume:

```bash
# 1. The derived postgres image used by drills 1+2 must exist
docker images --format '{{.Repository}}:{{.Tag}}' | grep -q '^nt-v3-postgres:16-pgbr$' \
    || { echo "FATAL: nt-v3-postgres:16-pgbr image missing — run docker compose build postgres"; exit 1; }

# 2. cold_archive_log must be populated (drill 3+4+5 need an archived partition to read)
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -tA -c \
    "SELECT count(*) FROM cold_archive_log" | { read N; [ "$N" -gt 0 ] || { echo "FATAL: cold_archive_log empty"; exit 1; } }

# 3. pgBackRest has at least one full backup (drills 1+2 restore from it)
docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 info --output=json \
    | jq -e '.[0].backup | length >= 1' >/dev/null \
    || { echo "FATAL: no pgBackRest full backup yet"; exit 1; }
```

### Drill 3 — read 6-month-old candles direct from cold archive (no PG)

```bash
# Pick a partition older than 6 months — backfill went back to 2019
PART=/home/neelesh/NT-V3/data/cold-archive/candles/year=2025/month=01
zstd -dc "$PART/data.csv.zst" | python3 -c "
import csv, sys, time
t0 = time.time()
rows = list(csv.DictReader(sys.stdin))
t1 = time.time()
print(f'rows={len(rows)} first_ts={rows[0][\"ts\"]} last_ts={rows[-1][\"ts\"]} elapsed={t1-t0:.2f}s')
"
# Pass: rows count matches cold_archive_log.rows_archived for that partition
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
    "SELECT rows_archived FROM cold_archive_log WHERE table_name='candles' AND partition_key='2025-01-01'"
```

**Acceptance**: row count from CSV matches `cold_archive_log.rows_archived` exactly; elapsed < 30 s.

### Drill 4 — load 1 month from cold archive into staging table

```bash
# Create empty staging table
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
    "CREATE TABLE IF NOT EXISTS candles_drill_staging (LIKE candles INCLUDING ALL);"
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
    "TRUNCATE candles_drill_staging;"

# Restore from cold archive into the staging table (NOT live candles)
time docker exec nt-v3-backup-scheduler /opt/nt-v3/scripts/cold-restore.sh \
    --table candles --from 2025-08-01 --to 2025-08-31 \
    --insert-into candles_drill_staging --force

# Verify count matches audit row
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
    "SELECT (SELECT count(*) FROM candles_drill_staging) AS restored,
            (SELECT rows_archived FROM cold_archive_log WHERE table_name='candles' AND partition_key='2025-08-01') AS expected;"

# Clean up
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
    "DROP TABLE candles_drill_staging;"
```

**Acceptance**: `restored = expected`; SHA verify passes (cold-restore would exit rc=3 otherwise); elapsed recorded.

### Drill 5 — schema drift detection

```bash
# Probe a non-critical column on a non-critical partition (use a fresh test column name)
COL=drill_test_col_$(date +%s)

# 1. Add column on live PG
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
    "ALTER TABLE funding_rates ADD COLUMN $COL INT;"

# 2. Force re-archive of an existing partition (P-7 manual mode bumps archive_version)
docker exec nt-v3-backup-scheduler /opt/nt-v3/scripts/cold-archive.sh \
    --table funding_rates --partition 2025-08-01

# 3. Verify archive_version bumped + new column appears in _schema.json sidecar
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
    "SELECT archive_version, predicate_canonical_v FROM cold_archive_log WHERE table_name='funding_rates' AND partition_key='2025-08-01';"
jq ".columns[] | select(.name==\"$COL\")" \
    /home/neelesh/NT-V3/data/cold-archive/funding_rates/year=2025/month=08/_schema.json

# 4. **MANDATORY revert** — leave PG schema in original state to avoid affecting strategies
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
    "ALTER TABLE funding_rates DROP COLUMN $COL;"

# 5. Verify the next ad-hoc cold-archive run produces a sidecar WITHOUT $COL
docker exec nt-v3-backup-scheduler /opt/nt-v3/scripts/cold-archive.sh \
    --table funding_rates --partition 2025-09-01
jq ".columns[] | select(.name==\"$COL\")" \
    /home/neelesh/NT-V3/data/cold-archive/funding_rates/year=2025/month=09/_schema.json
# Should print nothing (column has been dropped)
```

**Acceptance**: archive_version increments; `_schema.json` for 2025-08 includes `$COL`; after revert, 2025-09 sidecar excludes it. PG schema is back to original state at end of drill (audit-1 F-S6-10 — operator must NOT skip step 4).

### Drill 1 — primary corruption → pgbackrest restore (SCRATCH cluster, NOT live)

**audit-1 F-S5-11 + F-S6-1**: corruption is simulated by drop-restore on scratch path; live cluster is untouched.

**Spec gap discovered during 2026-05-02 first execution and now folded in**: pgBackRest's auto-generated `postgresql.auto.conf` carries `restore_command = 'pgbackrest --pg1-path=/restore-target ...'` — `/restore-target` is the path used INSIDE the pgbackrest-restore container, not the runtime path. PG startup recovery then calls that command, pgbackrest-archive-get tries to `chdir /restore-target`, fails, PG aborts with "invalid checkpoint record". Fix: post-restore, sed `postgresql.auto.conf` to point `restore_command` at the runtime mount path AND clear `archive_command`. Bind-mount the live pgBackRest repo + config into the scratch container at runtime so recovery can fetch WAL.

```bash
SCRATCH=/tmp/drill1-$(date +%s)
mkdir -p "$SCRATCH"

# 1. Restore (--type=immediate stops at consistency point of latest full backup)
time bash scripts/pgbackrest-restore.sh --target "$SCRATCH" --type=immediate

# 2. Patch postgresql.auto.conf — fix restore_command pg1-path + clear archive_command
docker run --rm --user 70:70 -v "$SCRATCH:/d" alpine sh -c \
    "sed -i \
        -e \"s|^archive_command = .*|archive_command = ''|\" \
        -e \"s|^restore_command = .*|restore_command = 'pgbackrest --pg1-path=/var/lib/postgresql/data/pgdata --stanza=nt-v3 archive-get %f \\\"%p\\\"'|\" \
        /d/postgresql.auto.conf"

# 3. Start scratch postgres with pgBackRest repo + config bind-mounted RO
#    (recovery needs them to fetch WAL via the corrected restore_command)
docker run -d --name nt-v3-drill1 \
    -v "$SCRATCH:/var/lib/postgresql/data/pgdata" \
    -v "$(pwd)/data/pgbackrest-repo:/var/lib/pgbackrest:ro" \
    -v "$(pwd)/postgres/pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro" \
    -e PGDATA=/var/lib/postgresql/data/pgdata \
    --user 70:70 \
    nt-v3-postgres:16-pgbr postgres

# 4. Wait for ready (typical: 2-3s after restore completes)
for i in $(seq 1 120); do
    docker exec nt-v3-drill1 pg_isready -U postgres 2>/dev/null | grep -q "accepting" && break
    sleep 1
done

# 5. Verify candles count (use nt_trading_ops — the role from the live cluster)
docker exec -u postgres nt-v3-drill1 psql -U nt_trading_ops -d nt_trading -tA -c \
    "SELECT count(*) FROM candles"

# 6. Tear down (use containerized chown since scratch dir is owned by UID 70)
docker stop nt-v3-drill1 && docker rm nt-v3-drill1
docker run --rm -v /tmp:/t alpine sh -c "rm -rf /t/$(basename $SCRATCH)"
```

**Acceptance**: restore completes < 5 min on the scratch path; row count from scratch ≈ live count (within ± rate of new inserts during the drill); live cluster never paused.

### Drill 2 — `docker compose down -v` recovery (SCRATCH path, NOT live)

**audit-1 F-S6-2 + audit-2 F-A2-5**: do NOT run `compose down -v` on the production project. The drill simulates the post-`down -v` state on a scratch path while the live cluster keeps running.

**Deployment-specific observation (2026-05-02)**: this NT-V3 deployment uses ONLY host bind-mounts (zero Docker volumes) — see `docker inspect nt-v3-postgres --format '{{range .Mounts}}{{if eq .Type "bind"}}{{.Source}} → {{.Destination}}{{"\n"}}{{end}}{{end}}'`. So `docker compose down -v` is effectively a no-op for data persistence. Drill 2 still runs through the recovery flow (which is the same code path as Drill 1) to prove operator muscle memory. If a future architecture change introduces named volumes, the drill becomes load-bearing.

The recovery flow is identical to Drill 1 — same restore + sed-fix + bind-mount + start sequence. We use a different scratch path (`/tmp/drill2-*`) and container name (`nt-v3-drill2`) so it can run independently of Drill 1, but the steps are bit-identical.

```bash
SCRATCH=/tmp/drill2-$(date +%s)
mkdir -p "$SCRATCH"

# Steps 1-6 identical to Drill 1 above; replace `nt-v3-drill1` with `nt-v3-drill2`.
# The conceptual difference: imagine the live pgdata bind-mount was wiped
# (i.e. `docker compose down -v`); recovery is the SAME: pgbackrest restore
# from the surviving pgbackrest-repo bind-mount, sed-fix auto.conf, start.

# 5. Tear down scratch
docker stop nt-v3-drill2
rm -rf "$SCRATCH"
```

**Acceptance**: end-to-end recovery on scratch project < 10 min; row count matches live within tolerance (live continues to receive new rows during the drill; expect a small positive delta).

### Common acceptance criteria (audit-1 F-S6-6, F-S6-7, F-S6-8)

| Drill | Pass condition | Time SLA |
|---|---|---|
| 1 | restore rc=0; row count matches live ± fresh-insert rate | < 5 min |
| 2 | bring-up + restore + start rc=0; row count matches | < 10 min |
| 3 | CSV row count = `cold_archive_log.rows_archived` | < 30 s |
| 4 | restored row count = audit row count; SHA OK | < 2 min |
| 5 | archive_version bumped; sidecar contains new column; PG reverted | < 1 min |

If ANY drill fails: STOP. Do NOT proceed with subsequent drills. Investigate root cause via `/opt/nt-v3/logs/backups/cold-archive.log` + `pgbackrest info` + container logs. Re-run only after fix lands.

### Documentation

- [x] All 5 drill results recorded as a table in `STORAGE_TIERING.md` "Recovery scenarios" section (run 2026-05-02; all PASS)
- [x] Commit: see `docs(storage): WS-1 Stage 6 restore drill results — 5/5 PASS`

**Acceptance**: every recovery scenario performed and documented; no live cluster downtime. **Met 2026-05-02.**

---

## Rollback plan

Each stage is independently revertible:

- **Stage 1**: re-add WAL archive lines to `docker-compose.yml`. (Don't recommend — there's no anchor for it.)
- **Stage 2**: stop the trim cron. Old data already gone is in cold archive (Stage 4) and pgBackRest (Stage 3).
- **Stage 3 (v2.6)**: `docker compose stop nt-v3-backup-scheduler nt-v3-backup-socket-proxy` (stops scheduler container + dedicated proxy); restore `docker-compose.yml.pre-stage3.bak`; `docker compose up -d postgres` reverts to plain `postgres:16-alpine` with `archive_mode=off`. pg_dump still present until Stage 5. (No host systemd timers ever shipped in v2.6, so nothing to disable on the host.)
- **Stage 4**: stop cold-archive cron. Existing CSV+zstd files remain readable by `zstd -dc | head` and any pandas / polars / awk / `psql \COPY FROM` consumer; `cold_archive_log` audit table preserves SHA + version history for every partition.
- **Stage 5**: restore `scripts/pg-backup.sh` from git history; re-enable cron.

## Open questions

- [ ] Optional: encryption-at-rest for pgBackRest archive (`repo1-cipher-type=aes-256-cbc` + passphrase)? Default off until user opts in.
- [ ] Optional: ship pgBackRest archive to a second disk via rsync? Same answer — opt-in.
- [x] **Resolved 2026-05-02 (audit-2 P-1)**: Cold-archive `--backfill` is **mandatory on first run** and **unbounded** (scans ALL eligible historical months not yet in `cold_archive_log`). Idempotent on re-run because the audit-log filter naturally caps work to gaps. R-1 enforces this: `cold-archive.sh` aborts with `rc=9` if invoked without `--backfill` while the audit log is empty (see §4c first-run guard).
