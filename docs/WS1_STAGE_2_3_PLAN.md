# WS-1 Stage 2 + Stage 3 — Execution Plan (v2.2 — READY-FOR-GO)

_Status: **PLAN READY — awaits operator GO for Stage 0 read-only pre-flight.**_
_Drafted: 2026-05-01 evening, post-WS-2.1 ship_
_Revised: 2026-05-01 late evening, post-RuFlo-swarm-audit (4 passes total)_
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
| v2 | RuFlo 3-agent swarm audit caught 1 architectural blocker + 2 H-severity ordering issues + several config corrections. Architecture flipped to **in-container pgBackRest** (derived image `nt-v3-postgres:16-pgbr`); Stage 1a hourly retention cut moved to post-soak; archive_command stub-then-flip ordering; local socket peer auth (no password file, no pg_hba.conf edit); revised pgbackrest.conf with process-max=4 + retention-archive=2 + start-fast + archive-async; 5th operator decision added; disk-pressure circuit breaker added. |
| v2.1 | RuFlo revalidator pass: M-severity FAIL on (a) `pgbackrest stop` future-restart playbook missing, (b) systemd timer `Timezone=` directive missing. Plus PARTIALs: vestigial secrets/.gitignore reference, Dockerfile pin recipe. All folded in. |
| v2.2 | RuFlo 3-agent third pass (execution-simulator + failure-mode-analyst + cross-doc-consistency-checker) found: (H1) silent-WAL-loss window from `archive_timeout=60` set before flip — moved to post-flip via ALTER SYSTEM; (H2) BUILD_PROCESS.md stale sync gate; (H3) restore drill targeting container `/tmp` instead of host bind-mount; (H4) build-wait race — added `until pg_isready` poll loop; (H5) WS-2.1 reconnect citation missing; (M1-M7) operational hygiene. All 5 operator decisions (Q1-Q5) resolved. Final v2.2 validator pass: READY-FOR-GO. |
| **v2.3 (current — execution-discovered fixes)** | Three issues caught during live Stage 3 execution and folded back into the plan: (a) compose `-c archive_command` flag has higher precedence than `postgresql.auto.conf` so ALTER SYSTEM cannot flip it — removed from compose entirely (3d); auto.conf settings now take effect via PG restart in 3f. (b) `pgbackrest check` errors with `archive_command '/bin/true' must contain pgbackrest` when run before the flip — reordered 3f to run check AFTER flip, not before. (c) `docker exec` defaults to root on `postgres:16-alpine`; first stanza-create created root-owned `archive.info` that the postgres-uid archive_command couldn't read — added defensive chown step in 3f and `-u postgres` flag to all docker exec calls in Stage 3. |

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

## Working directory convention

**All commands in this runbook assume `cd /home/neelesh/NT-V3` unless otherwise noted.** The plan uses repo-relative paths (e.g., `data/pgbackrest-repo/`, `scripts/pg-backup.sh`). Set this anchor at the start of every session before running any step.

---

## Stage 0 — Pre-flight verification (read-only)

**Goal**: confirm starting state matches assumptions; fail fast if drift.

- [ ] **Git state** — `Test` branch, last commit `11cb589` (or later):

  ```bash
  git -C /home/neelesh/NT-V3 status --short
  git -C /home/neelesh/NT-V3 log --oneline -3
  ```

- [ ] **DB size** unchanged (~5 GB):

  ```bash
  docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT pg_size_pretty(pg_database_size('nt_trading'));"
  ```

- [ ] **pg_dump cron healthy** (last hourly within 65 min):

  ```bash
  tail -1 /home/neelesh/NT-V3/logs/backups/cron.log
  # expect: timestamp within last 65 min, "ok: ... bytes →"
  ```

- [ ] **postgres healthy** + `archive_mode = off` + `wal_level = replica`:

  ```bash
  docker exec nt-v3-postgres pg_isready -U nt_trading_ops
  docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SHOW archive_mode; SHOW wal_level;"
  ```

- [ ] **pgBackRest NOT installed** in container or on host:

  ```bash
  docker exec nt-v3-postgres which pgbackrest 2>&1   # expect: not found
  which pgbackrest 2>&1                              # expect: not found
  ```

- [ ] **4 strategy containers on log-truth image**:

  ```bash
  docker ps --format '{{.Names}} {{.Image}}' | grep -E 'nt-v3-(ns4dca-ctl|s1-vd|s1-vd-v12-bidir|at-v11-ho)'
  # all should show: nt-v3-nautilus-runner:latest (resolves to 7f18f7ac6998)
  ```

- [ ] **V2 cron audit confirmed by Q1 swarm pass**: 3 stale V2 cron entries are firing into the void (containers `nautilus-postgres`/`nautilus-redis`/etc. don't exist). V3 successors (`nt-v3-pg-backup` cron + `nt-v3-health-monitor` container) fully cover (or obsolete) each function. Stage 1d safe to proceed.
- [ ] **Compose YAML validates**: `docker compose -f /home/neelesh/NT-V3/docker-compose.yml config >/dev/null && echo OK`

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
  - **Peer-auth caveat**: peer auth maps the OS user (`postgres`, UID 70) to a same-named PG role. The pgBackRest commands in 3f/3g run as `docker exec -u postgres ...`, so the OS user is `postgres`. With `pg1-user=nt_trading_ops`, peer auth would reject the connection because the OS user `postgres` does not match the PG role `nt_trading_ops`. **Resolution chosen: option (a)** — leave `pg1-user=nt_trading_ops` only if a `pg_ident.conf` mapping (`postgres` OS → `nt_trading_ops` PG role) is added AND that role has the required pgBackRest privileges; otherwise change `pg1-user=postgres` to align with peer auth (the `postgres` superuser role exists by default and has full backup privileges). **Recommended**: set `pg1-user=postgres` for simplicity. If you need to keep `nt_trading_ops` for ownership/audit reasons, add a `postgres/pg_ident.conf` map and bind-mount it, plus a matching `pg_hba.conf` `map=` entry for local connections.
  - Encryption optional (deferred per Q2).

### 3d. docker-compose.yml mutation

- [ ] Edit postgres service:
  - [ ] Replace `image: postgres:16-alpine` with `build: ./postgres`
  - [ ] Add `image: nt-v3-postgres:16-pgbr` alongside `build: ./postgres` so the build produces the expected tag (this tag is referenced by the 3i restore drill at lines ~457-463 and by the 3k validation gate). Confirmed in current `docker-compose.yml` lines 85-86.
  - [ ] Add bind-mounts under `volumes:`:
    - `./data/pgbackrest-repo:/var/lib/pgbackrest`
    - `./data/pgbackrest-spool:/var/spool/pgbackrest`
    - `./logs/pgbackrest:/var/log/pgbackrest`
    - `./postgres/pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro`
  - [ ] Add `command:` flags (PRESERVE existing `wal_level=replica`):
    - `-c max_wal_senders=3`
    - **NOT `archive_mode`** — deliberately omitted. **Do NOT add `-c archive_mode=...` to compose at all (any value: `on`, `off`, or `always`).** PG GUC precedence (command-line `-c` > postgresql.conf > postgresql.auto.conf) means any `-c archive_mode=...` flag here would shadow `postgresql.auto.conf` and block Stage 3f's `ALTER SYSTEM SET archive_mode = on` flip. With the flag absent, archive_mode falls back to PG's default of `off` during the bootstrap window — no archiver runs, no WAL archiving is attempted, no "archive_command is not set" warnings fire. Stage 3f's `ALTER SYSTEM SET archive_mode = on` + `SET archive_command = ...` + restart enables both atomically from auto.conf.
    - **NOT `archive_command`** — same reason; set via `ALTER SYSTEM` in 3f after stanza-create.
    - **NOT `archive_timeout`** — same reason; set via `ALTER SYSTEM` in 3f.
    - _Discovered during execution 2026-05-01 v2.2 → v2.3:_ original v2.2 plan put `-c archive_command=/bin/true` in compose as a "safe stub", expecting `ALTER SYSTEM` to override it. PG's command-line precedence makes that impossible. Removed.
    - _Refined 2026-05-01 (post-CodeRabbit, v2.3):_ also flipped `-c archive_mode=on` to `-c archive_mode=off` to avoid the "archive_mode=on without archive_command" warning state during bootstrap.
    - _Refined 2026-05-01 (post-CodeRabbit batch 4, v2.3 → v2.4):_ removed `-c archive_mode=off` entirely. The same precedence rule that blocks command-line `archive_command` also blocks command-line `archive_mode` from being overridden by `ALTER SYSTEM`. With `-c archive_mode=off` set, Stage 3f's flip to `on` would silently no-op even after restart because the `-c` flag wins. Solution: omit archive_mode from compose so PG defaults it to `off` (same end state as the v2.3 explicit `off`), but leaves auto.conf able to flip it ON in Stage 3f.
- [ ] `docker compose config` — validate YAML
- [ ] `test -f postgres/Dockerfile` — confirm derived image build context exists before Stage 3e attempts the build

### 3e. Bring up + healthcheck

- [ ] Pre-restart sanity: confirm no in-flight strategy orders or active reconciliation cycles (`docker logs nt-v3-at-v11-ho --since 60s | grep -i reconciliation`)
- [ ] **NB**: this restart is _pre-stanza_ — `archive_mode=off` (per 3d) and `archive_command` is empty/unset (PG default; deliberately not set in compose per 3d), so there is no archive flow to pause. **For all FUTURE postgres restarts** (after Stage 3 completes), invoke `docker exec nt-v3-postgres pgbackrest stop` BEFORE the restart to cleanly pause archive-async, then `pgbackrest start` after PG is back up. This avoids partial spool state. Document this in the eventual `pg-maintenance.sh` playbook.
- [ ] **Strategy reconnect note**: 4 strategy containers will briefly disconnect (~15-30s) and reconnect. WS-2.1 log-truth bridge handles this cleanly — see [`RECONCILIATION_ARCHITECTURE.md §13`](RECONCILIATION_ARCHITECTURE.md#13-log-truth-principle-post-2026-05-01-incident-learning) for the reconnect contract (admitted-cache cold-start guard prevents wrongful orphan-close on the post-restart cycle).
- [ ] `docker compose up -d --build postgres` (rebuilds image, restarts container; first build of `apk add pgbackrest` adds ~2-5 min)
- [ ] **Build-wait loop** (compose `up -d --build` returns when container starts, NOT when PG accepts connections):

  ```bash
  until docker exec nt-v3-postgres pg_isready -U nt_trading_ops; do
    echo "waiting for postgres..."
    sleep 2
  done
  ```

- [ ] Note: `archive_mode=off` per 3d, so PG performs no WAL archiving and emits no "archive_command is not set" warnings. Both `archive_mode` and `archive_command` are flipped together via `ALTER SYSTEM` + restart in 3f. WAL accumulation pressure is zero in this window because archiving is genuinely disabled, not paused.
- [ ] Verify `archive_mode = off` and `archive_command` is empty/unset (PG default): `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SHOW archive_mode; SHOW archive_command;"` — expected `archive_mode=off`, `archive_command=` (empty string). Both move to `on`/the real command after the 3f flip + restart.
- [ ] Verify pgbackrest available in container: `docker exec nt-v3-postgres pgbackrest version` (target ≥2.45)
- [ ] Watch postgres logs for errors: `docker logs --tail 100 nt-v3-postgres`

### 3f. Stanza-create + flip archive_command + first full backup

Order is critical:

- [ ] `docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 stanza-create`
- [ ] **Chown stanza files to postgres** (`docker exec` defaults to `root` on `postgres:16-alpine`; even though we passed `-u postgres` above, run this idempotent chown to be safe):

  ```bash
  docker exec -u root nt-v3-postgres chown -R postgres:postgres /var/lib/pgbackrest /var/spool/pgbackrest /var/log/pgbackrest
  ```

  _Discovered during execution v2.2 → v2.3:_ first `stanza-create` was inadvertently run without `-u postgres` and created root-owned `archive.info` files (mode 640). PG's `archive_command` runs as the postgres user inside the container and could not read them — every WAL switch failed with `[FileOpenError] Permission denied`. The fix is to ensure all pgbackrest commands run as postgres AND to apply this defensive chown. **All commands in this stage now use `docker exec -u postgres ...`.**

- [ ] Flip archive_mode + archive_command + set archive_timeout via `ALTER SYSTEM` (writes to `postgresql.auto.conf`):

  ```bash
  docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
    -c "ALTER SYSTEM SET archive_mode = 'on';" \
    -c "ALTER SYSTEM SET archive_command = 'pgbackrest --stanza=nt-v3 archive-push %p';" \
    -c "ALTER SYSTEM SET archive_timeout = 60;"
  ```

  Note: `archive_mode` requires a full restart to take effect (it cannot be reloaded with `pg_reload_conf`). Setting it via auto.conf here ensures the next restart picks it up atomically with `archive_command`, avoiding the "archive_mode=on without archive_command" intermediate state.

- [ ] **Restart postgres container so the auto.conf settings take effect** (per v2.4, compose carries NO `-c archive_mode` flag at all, so auto.conf is the only source for archive_mode at startup. Restart cleanly re-reads all three settings together):

  ```bash
  docker compose up -d postgres
  until docker exec nt-v3-postgres pg_isready -U nt_trading_ops 2>/dev/null; do sleep 1; done
  ```

  _Discovered during execution v2.2 → v2.3:_ original v2.2 plan said "no PG restart needed; `pg_reload_conf` is sufficient". This is wrong because of the precedence rules. With `-c archive_command=/bin/true` in compose, `ALTER SYSTEM` writes to auto.conf but `SHOW archive_command` still returns `/bin/true`. The fix in v2.3 is to NOT put archive_command in compose at all (3d) and to apply settings via auto.conf + restart.
  _Refined 2026-05-01 (post-CodeRabbit batch 4, v2.4):_ archive_mode is now omitted from compose entirely (PG defaults it to `off` at bootstrap) and flipped via auto.conf in this step, so the restart enables both archive_mode and archive_command in a single atomic transition. No "armed but no command" window, and no `-c` flag to shadow auto.conf on subsequent restarts.

- [ ] Verify settings: `docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SHOW archive_mode; SHOW archive_command; SHOW archive_timeout; SHOW max_wal_senders;"`

  Expected: `archive_mode=on`, `archive_command=pgbackrest --stanza=nt-v3 archive-push %p`, `archive_timeout=1min`, `max_wal_senders=3`.

- [ ] **NOW run `pgbackrest check`** (was originally listed before the flip in v2.2 — pgbackrest check fails with error `[068]: archive_command '/bin/true' must contain pgbackrest` if run before the real command is set; v2.3 moves it after the flip):

  ```bash
  docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 check
  ```

- [ ] Trigger a manual WAL switch to test archive flow: `docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT pg_switch_wal();"`
- [ ] Verify segment in archive (use glob — timeline directory is `<pg-version>-<timeline>`, in-container path):

  ```bash
  docker exec -u postgres nt-v3-postgres ls -lt /var/lib/pgbackrest/archive/nt-v3/*/ | head
  ```

  (Host-path access requires `sudo` because the bind-mounted dir is owned by UID 70 inside the container; in-container view is sufficient.)

- [ ] **pg_stat_archiver health check** (M1):

  ```bash
  docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT archived_count, failed_count, last_archived_wal, last_archived_time, last_failed_time FROM pg_stat_archiver;"
  ```

  Expect: `archived_count > 0`, `failed_count = 0`, `last_archived_time` recent. If `failed_count > 0`, stop and investigate before first full backup.

- [ ] First full backup: `docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=full`
  - If aborted mid-stream: pgBackRest natively resumes via `--resume` (default). Re-run the same command; verify partial state via `pgbackrest info`.
- [ ] Verify: `docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 info` shows full backup. Expected database size 5.1 GB, compressed repo size ~890 MB (zst level 3, process-max=4, ~12 sec wall-clock).

### 3g. Systemd timers (host)

- [ ] Write `/etc/systemd/system/pgbackrest-backup-full.service`:

  ```ini
  [Unit]
  Description=pgBackRest weekly full backup (in-container exec)
  After=docker.service

  [Service]
  Type=oneshot
  ExecStart=/usr/bin/docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=full
  ```

  **Note**: `-u postgres` is mandatory (per 3f) so the backup runs as the postgres OS user inside the container; otherwise it runs as root and creates root-owned files in `/var/lib/pgbackrest`, which `archive_command` (running as postgres) cannot read.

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
  - `ExecStart=/usr/bin/docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=diff` (mandatory `-u postgres`, see full-service note above)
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

### 3i. Restore drill (host bind-mounted scratch)

**Why host bind-mount, not container `/tmp`**: container `/tmp` is tmpfs (RAM) or container-fs (writable layer). Restoring 5 GB into either fails (RAM) or balloons the container's writable layer (disk). Host bind-mount keeps the 5 GB on the host filesystem where it belongs, and cleanup is a host `rm -rf`.

- [ ] Create host scratch dir + bind-mount it ad-hoc (one-time, not in compose):

  ```bash
  mkdir -p data/pg-restore-drill
  sudo chown -R 70:70 data/pg-restore-drill
  ```

- [ ] Run restore via a one-shot exec with the scratch dir bind-mounted:

  ```bash
  docker run --rm \
    -v $(pwd)/data/pgbackrest-repo:/var/lib/pgbackrest:ro \
    -v $(pwd)/postgres/pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro \
    -v $(pwd)/data/pg-restore-drill:/restore-target \
    nt-v3-postgres:16-pgbr \
    pgbackrest --stanza=nt-v3 --pg1-path=/restore-target restore
  ```

- [ ] Verify restored cluster directory populated and looks valid (don't try to start it):

  ```bash
  ls -la data/pg-restore-drill/
  # expect: postgresql.conf, pg_wal/, base/, global/, etc.
  ```

- [ ] **Gate severity**: restore drill failure is a follow-up ticket, NOT a Stage 3 commit blocker. Acceptance for Stage 3 requires `pgbackrest info` shows full + WAL archiving working. If drill fails, capture error in `data/pg-restore-drill/restore.log`, file a follow-up, proceed with Stage 3k commit.
- [ ] Cleanup: `sudo rm -rf data/pg-restore-drill`

### 3j. Helper script

- [ ] Write `scripts/pgbackrest-restore.sh` — host-side wrapper that calls `docker exec nt-v3-postgres pgbackrest restore` with safety prompts (confirm path, confirm overwrite intent)
- [ ] Make executable

### 3k. Commit

- [ ] One commit: `feat(storage): pgBackRest in-container archive + host systemd timers (WS-1 Stage 3)`
- [ ] Files touched: `postgres/Dockerfile` (NEW), `postgres/pgbackrest.conf` (NEW), `docker-compose.yml`, `scripts/pgbackrest-restore.sh` (NEW), `scripts/disk-watch.sh` (NEW), `scripts/install-backup-cron.sh` (add disk-watch line)

**Validation gate**:
- `pgbackrest info` shows 1 full backup
- WAL segments appearing in `data/pgbackrest-repo/archive/nt-v3/16-1/`
- Both systemd timers enabled and `list-timers` shows next-run
- Disk-watch cron line present
- 4 strategy containers reconnected after PG restart, log-truth recon cycles still firing every minute

**Rollback (if 3e/3f fail)**:
- Stop systemd timers if enabled
- `cp docker-compose.yml.pre-stage3.bak docker-compose.yml`
- `docker compose up -d postgres` (reverts to plain postgres:16-alpine, archive_mode=off)
- `rm -rf data/pgbackrest-repo data/pgbackrest-spool logs/pgbackrest` (or keep for forensics)
- Revert any pg-backup.sh / cron changes (if Stage 1 already committed, leave; reverting is optional)

### Session-Resume Audit (use if Stage 3 was interrupted)

If you stopped mid-Stage-3 and are returning later, run these checks to determine current state, then resume from the first incomplete sub-stage. Do NOT blindly re-run the whole stage — some sub-stages are not idempotent.

| Sub-stage | Check command | If output... | Then... |
| --- | --- | --- | --- |
| 3a backup | `ls docker-compose.yml.pre-stage3.bak` | exists | 3a started |
| 3a dirs | `ls -ld data/pgbackrest-repo` | exists, owned by 70:70 | 3a done |
| 3b image | `docker images nt-v3-postgres:16-pgbr` | listed | 3b done |
| 3c compose | `grep "build:" docker-compose.yml` | matches | 3c done |
| 3d config | `ls postgres/pgbackrest.conf` | exists | 3d done |
| 3e container | `docker inspect nt-v3-postgres --format '{{.Config.Image}}'` | shows `nt-v3-postgres:16-pgbr` | 3e done |
| 3f stanza | `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 info` | shows stanza, not "no stanza" | 3f stanza-create done |
| 3f flip | `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SHOW archive_command;"` | contains `pgbackrest archive-push` | 3f flip done |
| 3f full | `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 info \| grep "full backup"` | matches | 3f first full done |
| 3g timers | `systemctl list-timers pgbackrest-backup-* --all 2>/dev/null` | both timers listed | 3g done |
| 3h disk-watch | `crontab -l \| grep disk-watch.sh` | matches | 3h done |
| 3i drill | `ls data/pg-restore-drill/PG_VERSION 2>/dev/null` | not found | drill cleaned up; OK to skip if 3f full passed |
| 3j helper | `ls scripts/pgbackrest-restore.sh` | exists, executable | 3j done |
| 3k commit | `git -C /home/neelesh/NT-V3 log --oneline -1` | shows Stage 3 commit | Stage 3 fully shipped |

If Stage 1 commit `chore(storage): pre-pgbackrest hygiene` is in `git log`, Stage 1 is done. If `archive_mode=on` but `archive_command='/bin/true'`, you're between 3e and 3f — do NOT restart PG without running 3f flip first or the silent-WAL-loss window will reopen.

### Diagnostic flows (when soak / verification reveals a symptom)

| Symptom | Stage seen | Diagnostic flow |
| --- | --- | --- |
| `pgbackrest stanza-create` errors | 3f | Inspect `docker exec nt-v3-postgres cat /etc/pgbackrest/pgbackrest.conf` for typos; check repo dir perms `ls -ld data/pgbackrest-repo` (must be 70:70); check container can write: `docker exec nt-v3-postgres touch /var/lib/pgbackrest/.test && rm /var/lib/pgbackrest/.test` |
| Archive empty at T+1h | 7 | `pgbackrest info` (any backups recorded?); `docker exec nt-v3-postgres psql -c "SELECT * FROM pg_stat_archiver;"` (failed_count? last_failed_wal?); `ls data/pgbackrest-spool/` (in-flight async push?); `docker logs nt-v3-postgres 2>&1 \| grep -i archive \| tail -20` |
| Diff timer never fired at T+24h | 7 | `systemctl status pgbackrest-backup-diff.service`; `journalctl -u pgbackrest-backup-diff.service --since '24 hours ago'`; manual force: `sudo systemctl start pgbackrest-backup-diff.service`; check timer alignment: `systemctl list-timers pgbackrest-backup-* --all` |
| First full backup mid-stream abort | 3f | pgBackRest auto-resumes by default — re-run `docker exec nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=full`; verify partial state: `pgbackrest info \| grep -i partial` |
| `daemon-reload` errors | 3g | Validate unit syntax: `systemd-analyze verify /etc/systemd/system/pgbackrest-backup-*.{service,timer}`; check for typos in `OnCalendar=`, `ExecStart=` |
| Disk-watch false-positive | 3h | Edit `scripts/disk-watch.sh` to raise threshold; OR comment cron line to silence; OR add hostname/disk filter |
| Pre-commit hook trips | 3k | Per [`feedback_nt_v3_operating_standards.md`](../../.claude/projects/-home-neelesh/memory/feedback_nt_v3_operating_standards.md): NEVER `--no-verify`; fix root cause, re-stage, create NEW commit |
| 4 strategy containers fail-loop after PG restart | 3e | Confirm WS-2.1 reconnect path: `docker logs nt-v3-at-v11-ho --since 5m \| grep -iE 'reconnect\|reconciliation\|cache_qty_synced'`; if stuck, check log_truth admitted-cache cold-start guard fired (per `RECONCILIATION_ARCHITECTURE.md §13`) |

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

## Stage 8 — Post-soak retention cut + compose/runtime reconciliation + finalize (NEW v2 — was Stage 7's tail)

**Goal**: now that pgBackRest is verified operational, (8a) reduce pg_dump hourly retention 24→6 to reclaim ~9 GB; (8b) reconcile the compose-on-disk vs PG-runtime archive_mode drift introduced by post-Stage-3 review; (8c) finalize docs + memory + CHANGELOG.

### 8a. pg_dump retention cut

- [ ] Edit `scripts/pg-backup.sh` line 29 — change `hourly)  KEEP=24 ;;` to `hourly)  KEEP=6  ;;` (specify exact line because `KEEP=` appears 4 times in a case statement)
  - Note: `KEEP=6` only takes effect on the _next_ `pg-backup.sh hourly` invocation; existing 24 dumps remain on disk until trimmed by retention. Either wait for next 0:00:55 cycle (max 60 min) or trigger manually with `bash scripts/pg-backup.sh hourly`.
- [ ] Manually trigger one cycle or wait for next 0:00:55 cycle
- [ ] Verify: `ls backups/hourly | wc -l` returns 6
- [ ] Verify: `du -sh backups/hourly` returns ~3 GB
- [ ] Confirm available disk: `df -h /home/neelesh` — expect ~48 GB free

### 8b. Compose vs runtime reconciliation (NEW — added post-soak)

**Background**: post-Stage-3 review (CodeRabbit batches 1-3, commits `a6e796b`, `ba1c0f4`, `ee72d52`) changed `docker-compose.yml` postgres `command:` to `-c archive_mode=off` as a defensive bootstrap default. Rationale (from compose comments): a fresh container start with `archive_mode=off` cannot enter the dangerous "archive_mode=on without archive_command" state where WAL piles up unbounded.

**The drift**: Stage 3e ran with the OLD compose (`-c archive_mode=on`), so the live PG has `archive_mode=on` in memory. The new compose has `-c archive_mode=off` on disk. PG `-c` flags **always override** `postgresql.auto.conf`, so any future restart with the new compose would force `archive_mode=off`, breaking the archive flow that the soak just verified.

**Three reconciliation options**:

- **(a) Persist + remove `-c` flag (recommended)**: ALTER SYSTEM SET archive_mode=on (writes auto.conf), then edit compose to **remove** the `-c archive_mode=off` line entirely. After restart, archive_mode loads from auto.conf as `on`. Compose becomes minimal (no archive flags at all), and the bootstrap-safety comment from CodeRabbit becomes documentation-only.
- **(b) Keep `-c archive_mode=off` for safety, document the reconciliation as a manual Stage 3 step**: every future bootstrap requires editing compose to flip the line during Stage 3f. Adds operational friction; rejected.
- **(c) Use `archive_mode=always`**: alternative PG mode that archives even on standby; not relevant for our standalone primary.

**Recommended sequence** (option a):

- [ ] Verify current runtime: `docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SHOW archive_mode; SHOW archive_command; SHOW archive_timeout;"` — expect `on`, `pgbackrest archive-push %p`, `1min`
- [ ] Persist `archive_mode=on` to auto.conf:

  ```bash
  docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
    -c "ALTER SYSTEM SET archive_mode = on;"
  # Note: archive_mode requires a restart to take effect — the ALTER SYSTEM
  # write only persists the value to postgresql.auto.conf. The setting
  # becomes effective at the next PG restart.
  ```

- [ ] Edit `docker-compose.yml` postgres service `command:` — REMOVE the `-c archive_mode=off` line (and the now-irrelevant comment block above it). The final `command:` should contain only:
  - `-c wal_level=replica`
  - `-c max_wal_senders=3`
- [ ] `docker compose config | grep -A4 'command:'` — confirm no `archive_mode` flag remains
- [ ] **Pre-restart**: `docker exec -u postgres nt-v3-postgres pgbackrest stop` (per F-7 stop/start protocol — pause archive-async cleanly)
- [ ] Restart PG: `docker compose up -d postgres` and wait `until pg_isready`:

  ```bash
  until docker exec nt-v3-postgres pg_isready -U nt_trading_ops 2>/dev/null; do sleep 2; done
  ```

- [ ] **Post-restart**: `docker exec -u postgres nt-v3-postgres pgbackrest start`
- [ ] Verify archive flow resumed:
  - `docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SHOW archive_mode; SHOW archive_command;"` — expect `on`, `pgbackrest archive-push %p`
  - `docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT pg_switch_wal();"` — manual switch
  - Wait 5s, then `SELECT archived_count, failed_count, last_archived_wal, last_archived_time FROM pg_stat_archiver;` — expect `archived_count` incremented, `failed_count` unchanged
- [ ] Strategy reconnect check: `docker logs nt-v3-at-v11-ho --since 60s | grep -iE 'reconciliation|cache_qty_synced'` — confirm log-truth recon cycles still firing

**Validation gate**: after restart, archive_mode reads `on` from auto.conf (no compose `-c` shadow), 4 strategies still healthy, archive flow continues. If any fails, rollback path is `cp docker-compose.yml.pre-stage3.bak docker-compose.yml` (preserved from Stage 3a) and restart.

**Rollback (8b only)**: `ALTER SYSTEM RESET archive_mode` (drops auto.conf entry), restart. PG falls back to its default `archive_mode=off` (compose carries no `-c archive_mode` flag per v2.4) — archive flow stops cleanly. Recoverable by re-running 8b. Do NOT re-add a `-c archive_mode=...` flag to compose; per v2.4 the flag must never appear there.

### 8c. Finalize

- [ ] Update `STORAGE_TIERING_PLAN.md` Stages 2-3 task lists with `[x]` marks
- [ ] Update `HANDOVER_2026-05-01.md` workstream status: WS-1 Stage 2 + 3 ✅ DONE
- [ ] Update memory `project_nt_v3_storage_tiering.md` with shipped state + remaining stages
- [ ] CHANGELOG entry `[3.1.11] - WS-1 Stages 2 + 3` summarizing what shipped (including 8b reconciliation)
- [ ] Commit: `chore(storage): pg_dump retention 24→6 + compose archive_mode reconciliation + finalize (WS-1 Stage 8)`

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
