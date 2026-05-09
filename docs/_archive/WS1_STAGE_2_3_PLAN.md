> **⚠️ ARCHIVED — frozen historical record. Do not act on this document.**
> Current canonical sources: [`docs/sys_docs/ARCHITECTURE.md`](../ARCHITECTURE.md) +
> [`CHANGELOG.md`](../../CHANGELOG.md). See
> [`docs/_archive/README.md`](README.md) for the archive index.

# WS-1 Stage 2 + Stage 3 — Execution Plan (v2.6 — Docker-native scheduler, dual-proxy)

_Status: **DESIGN — Stages 0-3 + 7 already shipped (commits e098d7c → 39b8090 → 6cc2537); v2.6 redesigns Stage 3g+3h ahead of Stage 8.**_
_Drafted: 2026-05-01 evening, post-WS-2.1 ship_
_Last revised: 2026-05-02, post-design-audit (6 RuFlo passes total)_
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
| v2.3 | Three issues caught during live Stage 3 execution and folded back into the plan: (a) compose `-c archive_command` flag has higher precedence than `postgresql.auto.conf` so ALTER SYSTEM cannot flip it — removed from compose entirely (3d); auto.conf settings now take effect via PG restart in 3f. (b) `pgbackrest check` errors with `archive_command '/bin/true' must contain pgbackrest` when run before the flip — reordered 3f to run check AFTER flip, not before. (c) `docker exec` defaults to root on `postgres:16-alpine`; first stanza-create created root-owned `archive.info` that the postgres-uid archive_command couldn't read — added defensive chown step in 3f and `-u postgres` flag to all docker exec calls in Stage 3. |
| v2.4 | Bridge-side bugs discovered during Stage 7 soak diagnosis (after operator asked why no open positions on Donchian strategies post-PG-restart): F-7 (StrategyId type mismatch in `_project_cache_to_pg`), F-13 (bridge `_reconnect_pg` silent stall on prolonged PG outage — silently disabled cache→PG projection for ~12h after Stage 3 PG restart sequence), F-14 (log-truth rule (a) admitting cross-strategy `-EXTERNAL` phantoms via NT-core inferred-fill artifacts). All three fixed in `nui_bridge_actor.py` and shipped. F-12 (diff systemd unit broken Python escape) and F-16 (systemd `Timezone=` directive doesn't exist on systemd 255) shipped as a pair via extracted helper script. Stage 8 split into 8a/8b/8c (compose archive_mode reconciliation step added). |
| v2.5 | Operator architecture review concluded that host systemd timers contradict the rest of the stack (everything else in compose). Rewrote Stage 3f to ship a **`nt-v3-backup-scheduler` container** (alpine + busybox crond + docker-cli) instead of host systemd units. Scheduler routes `docker exec` through the existing `nt-v3-docker-socket-proxy` for least-privilege access. Crontab consolidates ALL six scheduled NT-V3 jobs into one declarative file. Eliminates: 4 systemd unit files, `scripts/install-pgbackrest-timers.sh`, all NT-V3 host crontab entries, sudo requirement. |
| **v2.6 (current — post-design-audit, dual-proxy)** | RuFlo 3-agent design audit found 9 HIGH-severity issues in v2.5: (B0) existing socket-proxy has `EXEC: 0` with explicit security comment — flipping it broadly is wrong; (B1) `pg-backup.sh` hardcoded `localhost`; (B2) crond as root creates root-owned host files; (B3) busybox crond strips `DOCKER_HOST` env from cron jobs; (B4) crontab path mismatches; (B5) no job locking → concurrent fires; (B6) silent backup-not-firing if scheduler fails to build; (B7) unbounded log growth; (B8) host crontab + systemd state not gated for cleanup; (B9) single-point fragility from one bad crontab line. v2.6 fixes all 9: dedicated `nt-v3-backup-socket-proxy` (`EXEC: 1`) on private `backup-net`; existing proxy keeps `EXEC: 0` for everyone else (compartmentalized); `pg-backup.sh` patched to take `NUI_HOST` env; `scheduler-run.sh` wrapper handles `su-exec` (UID 1000:1000) + `flock` + structured logging; crontab head exports `DOCKER_HOST` literally; logrotate Sunday 04:00 UTC inside the same scheduler image; healthcheck heartbeat `*/5 touch /tmp/crond.alive`; preflight gate verifies zero pre-existing host crons + zero loaded systemd timers BEFORE bringing scheduler up; same Stage 3 commit `git rm`s `postgres/systemd/` + `scripts/install-pgbackrest-timers.sh`; backup-freshness monitor probes `pgbackrest info` and alerts via Telegram if full > 14d or diff > 2d. |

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
Stage 3:   pgBackRest (in-container) +           Build derived PG image → compose mutate →
           backup-scheduler container             stanza-create → flip archive_command →
                                                 first full → restore drill →
                                                 backup-scheduler container (v2.6) →
                                                 backup-socket-proxy (EXEC=1, private net)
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

**Goal**: pgBackRest installed in the postgres container via derived image, configured, first full backup taken, WAL streaming, all backups invoked from a dedicated `nt-v3-backup-scheduler` container via `docker exec` routed through a private `nt-v3-backup-socket-proxy` (v2.6). Zero host crontab entries, zero host systemd units. Local socket peer auth (no password, no pg_hba.conf change).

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

### 3g. Backup scheduler container (Docker-managed, v2.6 dual-proxy + hardened)

**v2.6 design** addresses 9 HIGH-severity issues found by RuFlo design audit
(see revision history v2.6 row). Architecture: scheduler container runs busybox
crond as root but jobs drop to UID 1000 via `su-exec` to avoid root-owned
host files; routes `docker exec` through a NEW dedicated proxy
`nt-v3-backup-socket-proxy` (`EXEC: 1`, on private `backup-net`); existing
`nt-v3-docker-socket-proxy` keeps `EXEC: 0` unchanged.

#### 3g.0 — Preflight gate (mandatory before bringing scheduler up)

Verify NO pre-existing host scheduler state would race with the new container:

- [ ] `crontab -l 2>/dev/null | grep -E 'nt-v3-(pg-backup|disk-watch)' | wc -l` returns **0** (host cron entries removed)
- [ ] `systemctl list-timers --all 2>&1 | grep -c 'pgbackrest-backup-'` returns **0** (no host systemd timers loaded — `systemctl list-timers` formats unit names in the UNIT column rather than at line start, so the `grep` pattern is unanchored and matches the substring anywhere on the line)
- [ ] `ls /etc/systemd/system/pgbackrest-backup-*.timer 2>/dev/null | wc -l` returns **0** (no installed unit files)

If any check fails, run cleanup (operator action — sudo required only here):

```bash
# Remove old host cron entries (NT-V3 lines only)
crontab -l | grep -vE 'nt-v3-(pg-backup|disk-watch)' | crontab -

# If systemd timers were ever installed by an earlier iteration:
sudo systemctl disable --now pgbackrest-backup-{full,diff}.timer 2>/dev/null || true
sudo rm -f /etc/systemd/system/pgbackrest-backup-{full,diff}.{service,timer}
sudo systemctl daemon-reload
```

#### 3g.1 — Patch `scripts/pg-backup.sh` for `NUI_HOST`

Currently `pg-backup.sh` hardcodes `http://localhost:${NUI_PORT}`. Inside the
scheduler container, `localhost` is the scheduler itself, not the manager.
Patch to honor a `NUI_HOST` env (defaults to `localhost` for backward-compat):

```bash
# Add near the top of pg-backup.sh (after NUI_PORT definition):
NUI_HOST="${NUI_HOST:-localhost}"

# Replace `http://localhost:${NUI_PORT}` occurrences with `http://${NUI_HOST}:${NUI_PORT}`
```

Compose env then sets `NUI_HOST=nt-v3-manager` for the scheduler. Existing
host invocations (during the v2.6 transition window) keep working with the
default `localhost`.

#### 3g.2 — Write `postgres/scheduler/Dockerfile`

```dockerfile
FROM alpine:3.20

# Packages required by all 6 cron jobs:
#   docker-cli  → `docker exec` to nt-v3-postgres via backup-socket-proxy
#   bash        → pg-backup.sh + pgbackrest-diff-with-escalation.sh shebang
#   curl        → pg-backup.sh hits manager API
#   python3     → pgbackrest-diff-with-escalation.sh JSON parsing
#   coreutils   → GNU date (for the `date -d 'N days ago'` in disk/retention logic)
#   tzdata      → ENV TZ=UTC needs zone files
#   util-linux  → flock (job-locking; busybox flock lacks `-n` consistently)
#   su-exec     → drop privilege to UID 1000 inside cron jobs
#   logrotate   → weekly log rotation inside this same container
RUN apk add --no-cache \
    docker-cli bash curl python3 coreutils tzdata util-linux su-exec logrotate

ENV TZ=UTC

# scheduler-run.sh is the shared wrapper (job-locking + privilege-drop +
# structured logging); copied as part of the build.
COPY scheduler-run.sh /opt/scheduler-run.sh
RUN chmod +x /opt/scheduler-run.sh

# crond runs as root (default) so it can su-exec into UID 1000 per job.
# -l 5: log level (lower = more verbose; -l 8 silences "cron job started" lines)
# -L /dev/stdout: route logs to stdout for Docker capture
CMD ["crond", "-f", "-l", "5", "-L", "/dev/stdout"]
```

#### 3g.3 — Write `postgres/scheduler/scheduler-run.sh` (job wrapper)

Centralizes locking, privilege-drop, and per-job log redirect. Cron lines
become trivial.

```bash
#!/bin/sh
# scheduler-run.sh JOB_NAME COMMAND ARGS...
# Runs COMMAND under flock + su-exec UID 1000:1000, logs to per-job file.
#
# IMPORTANT: COMMAND + ARGS are forwarded via "$@" (single-quoted inner sh -c
# body, positional pass-through). Using $* here would word-split args that
# contain spaces or shell metacharacters before flock ever sees them.
set -eu
JOB_NAME="$1"; shift
LOG="/opt/nt-v3/logs/backups/${JOB_NAME}.log"
LOCK="/tmp/${JOB_NAME}.lock"

# All output (stdout + stderr) of su-exec'd command appended to LOG.
# `-n` on flock = non-blocking: if held, exit immediately rather than queue.
# Wrap in sh -c so the redirect happens INSIDE su-exec (file owned by 1000).
# Body is single-quoted so JOB_NAME/LOG/LOCK and the command argv reach the
# inner shell as positional args, preserving quoting end-to-end.
exec su-exec 1000:1000 sh -c '
    JOB_NAME=$1; LOG=$2; LOCK=$3
    shift 3
    echo "[$(date -u +%FT%TZ)] [scheduler-run/${JOB_NAME}] start" >> "$LOG"
    if flock -n "$LOCK" -- "$@" >> "$LOG" 2>&1; then
        echo "[$(date -u +%FT%TZ)] [scheduler-run/${JOB_NAME}] ok" >> "$LOG"
    else
        rc=$?
        echo "[$(date -u +%FT%TZ)] [scheduler-run/${JOB_NAME}] LOCK_HELD_OR_FAILED rc=${rc}" >> "$LOG"
        exit "$rc"
    fi
' sh "$JOB_NAME" "$LOG" "$LOCK" "$@"
```

#### 3g.4 — Write `postgres/scheduler/crontab`

```cron
# NT-V3 backup scheduler — all schedules in UTC (TZ=UTC env)
# Edits to this file require: docker compose restart backup-scheduler
# (busybox crond reads the file once at startup; no inotify watch.)

# busybox crond honors KEY=value lines at file head — pass DOCKER_HOST and
# NUI_HOST through to cron jobs (otherwise busybox strips most env).
DOCKER_HOST=tcp://nt-v3-backup-socket-proxy:2375
NUI_HOST=nt-v3-manager
NUI_PORT=8095

# Healthcheck heartbeat (touched every 5 min; stale-after-10min fails healthcheck)
*/5 * * * * touch /tmp/crond.alive

# pgBackRest weekly full (Sunday 03:00 UTC)
0 3 * * 0   /opt/scheduler-run.sh pgbackrest-full docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=full

# pgBackRest daily diff with auto-escalate (Mon-Sat 03:00 UTC)
0 3 * * 1-6 /opt/scheduler-run.sh pgbackrest-diff /opt/nt-v3/scripts/pgbackrest-diff-with-escalation.sh

# pg-backup tiers (existing logic via manager API)
0 * * * *   /opt/scheduler-run.sh pg-backup-hourly /opt/nt-v3/scripts/pg-backup.sh hourly
30 0 * * *  /opt/scheduler-run.sh pg-backup-daily  /opt/nt-v3/scripts/pg-backup.sh daily
0 2 * * 0   /opt/scheduler-run.sh pg-backup-weekly /opt/nt-v3/scripts/pg-backup.sh weekly

# Disk-pressure circuit breaker (every 30 min)
*/30 * * * * /opt/scheduler-run.sh disk-watch /opt/nt-v3/scripts/disk-watch.sh

# Backup-freshness self-check (daily 04:00 UTC; alerts via Telegram if full > 14d or diff > 2d)
0 4 * * *   /opt/scheduler-run.sh backup-freshness /opt/nt-v3/scripts/backup-freshness-check.sh

# Weekly logrotate (Sunday 04:30 UTC)
30 4 * * 0  logrotate -s /tmp/logrotate.state /etc/logrotate.conf
```

#### 3g.5 — Write `postgres/scheduler/logrotate.conf`

```text
/opt/nt-v3/logs/backups/*.log {
    weekly
    rotate 4
    compress
    delaycompress
    missingok
    notifempty
    copytruncate
    dateext
    su 1000 1000
}
```

#### 3g.6 — Write `scripts/backup-freshness-check.sh`

Probes `pgbackrest info` and alerts via the existing `nt-v3-telegram-relay` if
freshness thresholds are exceeded — the design's defense against silent
backup-not-firing (B6).

- [ ] Write the script: parse `pgbackrest info --output=json`, compute age of
      most recent full + most recent diff, compare against thresholds
      (`FRESHNESS_FULL_DAYS=14`, `FRESHNESS_DIFF_DAYS=2`)
- [ ] On threshold breach: POST to telegram-relay endpoint (consistent with
      `disk-watch.sh` Telegram pattern; opt-in via `BACKUP_FRESHNESS_TELEGRAM=1`
      env)

#### 3g.7 — Add dedicated `nt-v3-backup-socket-proxy` (EXEC=1, private network)

Existing `nt-v3-docker-socket-proxy` keeps its current `EXEC: 0` security
posture for the rest of the stack. The scheduler talks ONLY to the new
dedicated proxy.

```yaml
networks:
  # ... (existing nautilus-net, strategy-net unchanged)
  backup-net:
    driver: bridge
    name: nt-v3-backup-net
    internal: true   # no external internet from this net

services:
  # ... (existing services unchanged; in particular, nt-v3-docker-socket-proxy
  # keeps EXEC: 0 and stays on nautilus-net only)

  backup-socket-proxy:
    image: tecnativa/docker-socket-proxy:0.3
    container_name: nt-v3-backup-socket-proxy
    restart: unless-stopped
    networks:
      - backup-net   # ONLY backup-net — only the scheduler can reach this proxy
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    environment:
      LOG_LEVEL: warning
      CONTAINERS: "1"     # scheduler needs `docker ps` to verify reachability
      EXEC: "1"           # scheduler needs `docker exec` for pgbackrest
      POST: "1"           # required for exec endpoint
      # Everything else explicitly off:
      AUTH: "0"
      BUILD: "0"
      COMMIT: "0"
      CONFIGS: "0"
      DISTRIBUTION: "0"
      # EVENTS+PING enabled for Docker client compatibility — `docker exec` clients
      # (including docker-cli) issue ping/events probes during connection setup;
      # without these the scheduler sees connection errors before EXEC even runs.
      EVENTS: "1"
      IMAGES: "0"
      INFO: "0"
      NETWORKS: "0"
      NODES: "0"
      PING: "1"
      PLUGINS: "0"
      SECRETS: "0"
      SERVICES: "0"
      SESSION: "0"
      SWARM: "0"
      SYSTEM: "0"
      TASKS: "0"
      VERSION: "0"
      VOLUMES: "0"

  backup-scheduler:
    build: ./postgres/scheduler
    image: nt-v3-backup-scheduler:latest
    container_name: nt-v3-backup-scheduler
    restart: unless-stopped
    networks:
      - nautilus-net   # to reach nt-v3-manager for pg-backup.sh API call
      - backup-net     # to reach nt-v3-backup-socket-proxy for docker exec
    depends_on:
      postgres:
        condition: service_healthy
      backup-socket-proxy:
        condition: service_healthy
    environment:
      DOCKER_HOST: tcp://nt-v3-backup-socket-proxy:2375
      TZ: UTC
      DISK_WATCH_MOUNT: /opt/nt-v3
    volumes:
      - ./postgres/scheduler/crontab:/etc/crontabs/root:ro
      - ./postgres/scheduler/logrotate.conf:/etc/logrotate.conf:ro
      - ./scripts:/opt/nt-v3/scripts:ro
      - ./secrets:/opt/nt-v3/secrets:ro
      - ./backups:/opt/nt-v3/backups
      - ./logs/backups:/opt/nt-v3/logs/backups
      - ./postgres/init:/opt/nt-v3/postgres/init:ro
      - ${NT_V3_COLD_ARCHIVE_PATH:-./data/cold-archive}:/opt/nt-v3/cold-archive:rw
    working_dir: /opt/nt-v3
    healthcheck:
      # B6 (silent-backup) defense: the `*/5 touch /tmp/crond.alive` line
      # in the crontab keeps the heartbeat file's mtime fresh. The
      # `grep -q .` filter is required: `find -mmin -10` exits 0 even
      # when zero matches, so without the filter a stale heartbeat
      # silently passes the healthcheck.
      test: ["CMD-SHELL", "find /tmp/crond.alive -mmin -10 | grep -q . || exit 1"]
      interval: 60s
      timeout: 5s
      retries: 3
      start_period: 5m
```

#### 3g.8 — Pre-build CI parse-check on the crontab (B9 mitigation)

To prevent a single bad crontab line from silently disabling all schedules,
add a one-shot validation before commit. Optional but recommended for a
pre-commit hook:

```bash
# scripts/validate-scheduler-crontab.sh
docker run --rm \
  -v "$PWD/postgres/scheduler/crontab:/etc/crontabs/root:ro" \
  alpine:3.20 \
  sh -c 'apk add --no-cache busybox-extras >/dev/null 2>&1; crond -d 8 -f &
         sleep 3
         kill %1 2>/dev/null
         wait
        ' 2>&1 | grep -i 'parse\|error\|cannot' && exit 1 || exit 0
```

#### 3g.9 — Bring up + verify

- [ ] Build images: `docker compose build backup-scheduler` (service name; container_name remains `nt-v3-backup-scheduler`)
- [ ] Bring up: `docker compose up -d backup-socket-proxy backup-scheduler`
- [ ] Verify proxy reachable from scheduler:
      `docker exec nt-v3-backup-scheduler curl -s http://nt-v3-backup-socket-proxy:2375/_ping` returns `OK`
- [ ] Verify exec works through dedicated proxy:
      `docker exec nt-v3-backup-scheduler docker ps --format '{{.Names}}' | head -3` shows nt-v3-* containers
- [ ] Verify dropping privilege:
      `docker exec nt-v3-backup-scheduler /opt/scheduler-run.sh test-id sh -c 'id'` should show `uid=1000`
- [ ] Verify locking:
      run two `scheduler-run.sh test-lock sleep 30` concurrently; second exits LOCK_HELD_OR_FAILED
- [ ] Verify heartbeat:
      `docker exec nt-v3-backup-scheduler ls -la /tmp/crond.alive` shows recent mtime (<5 min)
- [ ] Verify healthcheck:
      `docker inspect --format '{{.State.Health.Status}}' nt-v3-backup-scheduler` returns `healthy`
- [ ] Verify isolation:
      from any other container on `nautilus-net`, `curl http://nt-v3-backup-socket-proxy:2375/_ping` MUST FAIL (unreachable across networks)
- [ ] Wait 30 minutes (or trigger manually):
      `docker exec nt-v3-backup-scheduler /opt/scheduler-run.sh disk-watch /opt/nt-v3/scripts/disk-watch.sh`
      log entry should appear in `logs/backups/disk-watch.log` owned by UID 1000

### 3h. (collapsed) Disk-pressure circuit breaker

The disk-watch script (Stage 3h in v2.x) is now a cron line within Stage 3g
above. Script content unchanged from v2.4. No host cron, no separate stage.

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

- [ ] One commit: `feat(storage): pgBackRest in-container archive + Docker-native backup scheduler (WS-1 Stage 3, v2.6)`
- [ ] Files added: `postgres/Dockerfile`, `postgres/pgbackrest.conf`, `postgres/scheduler/Dockerfile`, `postgres/scheduler/scheduler-run.sh`, `postgres/scheduler/crontab`, `postgres/scheduler/logrotate.conf`, `scripts/pgbackrest-restore.sh`, `scripts/pgbackrest-diff-with-escalation.sh`, `scripts/disk-watch.sh`, `scripts/backup-freshness-check.sh`, `scripts/validate-scheduler-crontab.sh`
- [ ] Files modified: `docker-compose.yml` (postgres service + new `nt-v3-backup-socket-proxy` service + new `nt-v3-backup-scheduler` service + new `backup-net` network), `scripts/pg-backup.sh` (add `NUI_HOST` env support)
- [ ] Files deleted (in same commit, per 3g.0 gate): `postgres/systemd/` (entire dir), `scripts/install-pgbackrest-timers.sh`

**Validation gate**:
- `pgbackrest info` shows 1 full backup
- WAL segments appearing in `data/pgbackrest-repo/archive/nt-v3/`
- `nt-v3-backup-scheduler` container healthy; `crond` running; `/tmp/crond.alive` mtime <5 min old
- `nt-v3-backup-socket-proxy` reachable from scheduler ONLY (any other container on `nautilus-net` cannot reach it across networks)
- One scheduled job has fired (e.g., the `*/5` heartbeat or `*/30` disk-watch); log file appears in `logs/backups/` owned by **UID 1000** (not root)
- `crontab -l 2>/dev/null | grep nt-v3 | wc -l` returns **0** (zero host crontab entries)
- `find /etc/systemd/system -name 'pgbackrest-backup-*' 2>/dev/null | wc -l` returns **0** (zero host systemd units)
- 4 strategy containers reconnected after PG restart, log-truth recon cycles still firing every minute

**Rollback (if 3e/3f/3g fail)**:
- `docker compose stop nt-v3-backup-scheduler nt-v3-backup-socket-proxy` (stop new services)
- `cp docker-compose.yml.pre-stage3.bak docker-compose.yml`
- `docker compose up -d postgres` (reverts to plain postgres:16-alpine, archive_mode=off)
- `rm -rf data/pgbackrest-repo data/pgbackrest-spool logs/pgbackrest` (or keep for forensics)
- If 3g.0 preflight cleanup of host crontab/systemd was already done, those are reversible from `git log`/snapshots; otherwise leave them removed (they were dead anyway)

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
| 3g scheduler container | `docker inspect --format '{{.State.Health.Status}}' nt-v3-backup-scheduler` | `healthy` | 3g done |
| 3g backup-socket-proxy | `docker exec nt-v3-backup-scheduler curl -s http://nt-v3-backup-socket-proxy:2375/_ping` | `OK` | 3g.7 wired correctly |
| 3g heartbeat alive | `docker exec nt-v3-backup-scheduler stat -c %Y /tmp/crond.alive 2>/dev/null` | epoch within 600s | crond firing |
| 3h (collapsed) disk-watch | covered by 3g — single crontab line `*/30 disk-watch` | n/a | 3h subsumed |
| 3i drill | `ls data/pg-restore-drill/PG_VERSION 2>/dev/null` | not found | drill cleaned up; OK to skip if 3f full passed |
| 3j helper | `ls scripts/pgbackrest-restore.sh` | exists, executable | 3j done |
| 3k commit | `git -C /home/neelesh/NT-V3 log --oneline -1` | shows Stage 3 commit | Stage 3 fully shipped |

If Stage 1 commit `chore(storage): pre-pgbackrest hygiene` is in `git log`, Stage 1 is done. If `archive_mode=on` but `archive_command='/bin/true'`, you're between 3e and 3f — do NOT restart PG without running 3f flip first or the silent-WAL-loss window will reopen.

### Diagnostic flows (when soak / verification reveals a symptom)

| Symptom | Stage seen | Diagnostic flow |
| --- | --- | --- |
| `pgbackrest stanza-create` errors | 3f | Inspect `docker exec nt-v3-postgres cat /etc/pgbackrest/pgbackrest.conf` for typos; check repo dir perms `ls -ld data/pgbackrest-repo` (must be 70:70); check container can write: `docker exec nt-v3-postgres touch /var/lib/pgbackrest/.test && rm /var/lib/pgbackrest/.test` |
| Archive empty at T+1h | 7 | `pgbackrest info` (any backups recorded?); `docker exec nt-v3-postgres psql -c "SELECT * FROM pg_stat_archiver;"` (failed_count? last_failed_wal?); `ls data/pgbackrest-spool/` (in-flight async push?); `docker logs nt-v3-postgres 2>&1 \| grep -i archive \| tail -20` |
| Diff scheduled job never fired at T+24h | 7 | `docker logs nt-v3-backup-scheduler 2>&1 \| grep -i pgbackrest-diff` (any cron-spawn lines?); `docker exec nt-v3-backup-scheduler stat -c %Y /tmp/crond.alive` (heartbeat fresh?); manual force: `docker exec nt-v3-backup-scheduler /opt/scheduler-run.sh pgbackrest-diff /opt/nt-v3/scripts/pgbackrest-diff-with-escalation.sh`; check `/opt/nt-v3/logs/backups/pgbackrest-diff.log` |
| First full backup mid-stream abort | 3f | pgBackRest auto-resumes by default — re-run `docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 backup --type=full`; verify partial state: `pgbackrest info \| grep -i partial` |
| Crontab parse error / no jobs firing | 3g | `docker logs nt-v3-backup-scheduler 2>&1 \| grep -iE 'crond\|parse'`; run validator `bash scripts/validate-scheduler-crontab.sh` against the on-disk file; `docker compose restart nt-v3-backup-scheduler` after fixing |
| Backup-socket-proxy returns 403 on `docker exec` | 3g | Check proxy env: `docker inspect nt-v3-backup-socket-proxy \| grep -E 'EXEC\|POST\|CONTAINERS'` should show `EXEC=1`, `POST=1`, `CONTAINERS=1`; if mis-set, edit compose + `docker compose up -d nt-v3-backup-socket-proxy` |
| Disk-watch false-positive | 3g | Edit `scripts/disk-watch.sh` to raise threshold (or use `DISK_WATCH_THRESHOLD_GB=N` env on scheduler service); `docker compose restart nt-v3-backup-scheduler` |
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
- [ ] T+24h: confirm at least 1 successful diff backup ran via the backup-scheduler container (`docker logs nt-v3-backup-scheduler --since 24h | grep pgbackrest-diff`)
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

## File artifacts produced by this plan (v2.6 final)

After full execution, the following will exist on disk:

| Path | Purpose |
| --- | --- |
| `postgres/Dockerfile` | Derived PG 16 image with pgbackrest |
| `postgres/pgbackrest.conf` | pgBackRest config (bind-mounted into postgres container) |
| `postgres/scheduler/Dockerfile` | Backup-scheduler image (alpine + busybox crond + docker-cli + util-linux + su-exec + logrotate) |
| `postgres/scheduler/scheduler-run.sh` | Job wrapper (flock + su-exec UID 1000 + per-job log redirect) |
| `postgres/scheduler/crontab` | Single source of truth for ALL 7+ schedules (incl. heartbeat, freshness check, logrotate) |
| `postgres/scheduler/logrotate.conf` | Weekly rotation of `/opt/nt-v3/logs/backups/*.log`, 4 generations, su 1000 |
| `data/pgbackrest-repo/` (dir) | pgBackRest archive (≥1 full + WAL) |
| `data/pgbackrest-spool/` (dir) | archive-async spool |
| `logs/pgbackrest/` (dir) | pgBackRest log files |
| `scripts/pgbackrest-restore.sh` | Restore wrapper (host-runnable; uses `docker run` + bind-mounts) |
| `scripts/pgbackrest-diff-with-escalation.sh` | Diff backup with auto-escalate to full if last-full > 8 days |
| `scripts/disk-watch.sh` | Disk-pressure circuit breaker (called from scheduler crontab) |
| `scripts/backup-freshness-check.sh` (v2.6 NEW) | Daily probe of `pgbackrest info`; alerts via Telegram if full > 14d or diff > 2d |
| `scripts/validate-scheduler-crontab.sh` (v2.6 NEW) | Pre-commit lint to detect crontab parse errors before they ship |
| `scripts/hot-tier-trim.sh` | Retention dry-run script (gated behind Stage 4) |
| `postgres/init/32_retention_policy.sql` | Retention windows (comments) |
| Modified: `docker-compose.yml` (postgres service + new `nt-v3-backup-socket-proxy` service + new `nt-v3-backup-scheduler` service + new `backup-net` network) |  |
| Modified: `scripts/pg-backup.sh` (add `NUI_HOST` env support per v2.6 B1 fix) |  |

**Deleted in same Stage 3 commit (v2.6 mandatory cleanup, B8/B10 mitigation)**:

| Path | Reason |
| --- | --- |
| `postgres/systemd/pgbackrest-backup-*.{service,timer}` (entire dir) | Replaced by Docker scheduler container |
| `scripts/install-pgbackrest-timers.sh` | No host systemd state to install |
| Host crontab entries `# nt-v3-pg-backup`, `# nt-v3-disk-watch` | Schedules now live in scheduler container's crontab. Operator must run `crontab -l \| grep -vE 'nt-v3-(pg-backup\|disk-watch)' \| crontab -` BEFORE bringing scheduler up (per Stage 3g.0 preflight gate). |

3 commits expected on `Test`:

1. `chore(storage): pre-pgbackrest hygiene — orphan cleanup + dead WAL-prune block + stale V2 cron` (Stage 1)
2. `feat(storage): pgBackRest in-container archive + Docker-managed backup scheduler (WS-1 Stage 3, v2.6)` (Stage 3)
3. `feat(storage): hot-tier retention dry-run script + retention SQL stub (WS-1 Stage 2 dry-run)` (Stage 2)

Then post-soak:

4. `chore(storage): pg_dump retention 24→6 + compose archive_mode reconciliation + finalize (WS-1 Stage 8)`

---

## Audit trail

This plan was reviewed by a 3-agent RuFlo hierarchical swarm on 2026-05-01:

- `stage0-verifier` (tester) — verified pre-flight assumptions; PASS with favorable disk-pressure drift
- `plan-auditor` (reviewer) — found 3 H-severity issues + 5 M-severity in v1
- `pgbackrest-architect` (devops) — caught the in-container architecture blocker

All findings are folded into v2 above. Audit memory: `arch::ws1-stage2-3-plan-audit-findings`.
