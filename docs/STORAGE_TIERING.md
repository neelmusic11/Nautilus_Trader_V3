# NT-V3 Storage Tiering Architecture

_Status: design approved 2026-04-30 — implementation in progress (see [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md))_

## Three requirements this design satisfies

1. **Long-term backup of all historical data** — must be readable forever, by any tool, with no dependency on a specific database engine.
2. **Live data redundancy** for crashes / Docker shutdown — recovery point objective measured in seconds (bounded by `archive_timeout`), not minutes.
3. **Local disk-based storage separate from Docker** — if `docker compose down -v` runs, or Docker is uninstalled entirely, the backup must still be readable on the host.

## Why other options were rejected

| Option | Long-term | Live redundancy | Outside Docker | Verdict |
| --- | --- | --- | --- | --- |
| pg_dump only (current) | hourly granularity | ~1 h RPO | ✅ files on host | redundant copies, ~16 GB waste, no live mirror |
| pgBackRest only | PG-format (locked) | ✅ seconds RPO (bounded by `archive_timeout`) | ✅ host process | strong but archive only readable with PG installed |
| TimescaleDB compression only | inside PG only | ❌ same DB | ❌ Docker only | data trapped in PG binary format |
| ZFS snapshots only | needs ZFS to read | snapshot interval | ⚠️ ZFS dependency | strong but requires re-formatting host filesystem |
| Custom Parquet + Docker replica | ✅ open format | ⚠️ if replica in Docker dies with daemon | ⚠️ replica is in Docker | ~600 lines custom code, fragile |

The chosen design is three layers, each running as a host process, each best-in-class for its specific job.

## Architecture (v2.6 — dual-proxy compartmentalization)

All scheduled work — both pgBackRest backups and the existing pg_dump/disk-watch
crons — runs in a dedicated Docker container (`nt-v3-backup-scheduler`),
not on the host. The host has zero scheduled jobs related to NT-V3 storage.

The scheduler is deliberately compartmentalized: it talks to PG only via
a **dedicated** `nt-v3-backup-socket-proxy` (`EXEC: 1`) on a private
`backup-net` network. The existing `nt-v3-docker-socket-proxy` keeps
`EXEC: 0` for everything else in the stack — no other container can
exec into another. Two networks meet only inside the scheduler.

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│  HOST MACHINE                                                                        │
│  (zero NT-V3 host crontab entries; zero systemd units; zero sudo for backup ops)     │
│                                                                                      │
│  ┌────────────────────────────────────────────────────────────────────────────────┐  │
│  │   DOCKER STACK                                                                 │  │
│  │                                                                                │  │
│  │   nautilus-net (existing)                       backup-net (NEW, internal)     │  │
│  │   ════════════════════════                       ════════════════════════      │  │
│  │   ┌──────────────────┐    ┌──────────────────┐   ┌──────────────────────────┐  │  │
│  │   │ nt-v3-postgres   │    │ nt-v3-docker-    │   │ nt-v3-backup-socket-     │  │  │
│  │   │ (PG 16 alpine    │    │ socket-proxy     │   │ proxy (NEW v2.6)         │  │  │
│  │   │ + pgbackrest)    │    │ EXEC=0  ⛔        │   │ EXEC=1 ✓ POST=1 ✓       │  │  │
│  │   └──┬───────────┬───┘    │ (other tooling)  │   │ CONTAINERS=1 — rest off  │  │  │
│  │      │           │        └──────────────────┘   └──────────────────────────┘  │  │
│  │      │ archive   │                                       ▲                     │  │
│  │      │ _command  │                                       │ docker-cli over     │  │
│  │      │ inside    │                                       │ tcp://...:2375      │  │
│  │      │ container │                                       │                     │  │
│  │      ▼           │            ┌─────────────────────────┴──────────────────┐  │  │
│  │   ┌──────────────────────────┐│   nt-v3-backup-scheduler (NEW v2.6)         │  │  │
│  │   │ pgBackRest repo          ││   image: alpine + busybox crond +           │  │  │
│  │   │ (host bind-mount):       ││          docker-cli + util-linux +          │  │  │
│  │   │ data/pgbackrest-repo/    ││          su-exec + logrotate                │  │  │
│  │   │   ├ archive/             ││                                             │  │  │
│  │   │   ├ backup/              ││   networks: nautilus-net + backup-net        │  │  │
│  │   │   └ wal/                 ││   user-of-jobs: 1000:1000 (via su-exec)     │  │  │
│  │   └──────────────────────────┘│                                             │  │  │
│  │      ▲                        │   crontab (one declarative file):           │  │  │
│  │      │                        │     */5    heartbeat → /tmp/crond.alive     │  │  │
│  │      │                        │     0 3 *  pgbackrest full       (Sun 03 Z) │  │  │
│  │      │  scheduler-run.sh      │     0 3 *  pgbackrest diff       (M-Sat)   │  │  │
│  │      │  (flock + su-exec      │     0 *    pg_dump hourly                   │  │  │
│  │      │   + log redirect)      │     30 0   pg_dump daily                    │  │  │
│  │      │                        │     0 2 *  pg_dump weekly       (Sun 02 Z) │  │  │
│  │      └────────────────────────┤     */30   disk-watch                      │  │  │
│  │                               │     0 4    backup-freshness-check          │  │  │
│  │                               │     30 4   logrotate          (Sun 04:30 Z)│  │  │
│  │                               └─────────────────────────────────────────────┘  │  │
│  │                                            │                                    │  │
│  │                                            │ pg_dump output + script logs       │  │
│  │                                            ▼                                    │  │
│  │   ┌─────────────────────────────────────────────────────────────────────┐      │  │
│  │   │ bind-mounted host dirs (UID 1000:1000)                              │      │  │
│  │   │   • backups/{hourly,daily,weekly}/    (pg_dump tiers)               │      │  │
│  │   │   • logs/backups/                     (per-job logs, rotated weekly)│      │  │
│  │   │   • postgres/scheduler/{Dockerfile,crontab,scheduler-run.sh,        │      │  │
│  │   │                         logrotate.conf}  (declarative config)       │      │  │
│  │   └─────────────────────────────────────────────────────────────────────┘      │  │
│  └────────────────────────────────────────────────────────────────────────────────┘  │
│                                                                                      │
│           ┌── nightly Parquet writer (Layer 3 — Docker-native when ──┐               │
│           │   implemented; either runs in the same scheduler         │               │
│           │   container or its own dedicated cold-archive container) │               │
│           ▼                                                          ▼               │
│   ┌──────────────────────────────┐                                                   │
│   │ Cold archive                 │                                                   │
│   │ ${COLD_PATH}/                │                                                   │
│   │ • monthly Parquet            │                                                   │
│   │ • ZSTD compressed            │                                                   │
│   │ • append-only                │                                                   │
│   │ • readable by any tool       │                                                   │
│   │ • survives Docker uninstall  │                                                   │
│   └──────────────────────────────┘                                                   │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Trust boundary (v2.6)**: `EXEC: 1` is granted ONLY to `nt-v3-backup-socket-proxy`,
which lives on the `backup-net` network — and `backup-net` contains ONLY the
proxy and the scheduler. No other container in the stack (manager,
strategies, postgres, telegram-relay, etc.) is on `backup-net`, so none
of them can reach the EXEC-allowing proxy. The original
`nt-v3-docker-socket-proxy` retains its `EXEC: 0` posture for the rest
of the stack — its security comment ("EXEC stays off — no shell access
inside containers") still holds for everything except the scheduler.

Three properties this preserves from the original design:

- The pgBackRest archive repo (`data/pgbackrest-repo/`) is a host bind-mount,
  so it survives `docker compose down -v`. If Docker is uninstalled,
  re-mount the dir on a fresh PG install and `pgbackrest restore` recovers.
- The Parquet cold archive (Layer 3) is on host disk, no DB engine
  required to read it.
- Continuous WAL archiving via `archive_command` runs from inside the
  postgres container itself — independent of the scheduler container.

What changes: the **scheduler** is now a Docker container, not host
systemd. This eliminates host-side state, sudo requirements, and
3rd-party-systemd dependencies. The scheduler's only privilege is
docker exec into postgres (mediated through the existing
docker-socket-proxy with allowlisted operations).

## Layers

### Layer 1 — Hot tier (Docker PG)

Live read/write database. Same as today, but with an enforced retention window.

| Table | Retention | Reason |
| --- | --- | --- |
| `candles` | 180 days | S1 Donchian needs ~80 d warmup; 180 d = 2× headroom |
| `candles_5m` | 180 days | ns4dca uses 5 m candles, same window |
| `funding_rates` | 180 days | paired with candles for backtest joins |
| `order_events` | 180 days | recent audit trail |
| `live_trades` | all open + 365 d closed | open positions are working state |
| `portfolio_stats` | persistent | user override — never trimmed |
| `nui_*` / system | persistent | small, no benefit to tier |

**WS-3 Phase 1 forward-dep**: when `CachePostgresDatabase` is enabled, NT-core creates `nautilus_orders`, `nautilus_trades`, `nautilus_positions`, `nautilus_accounts`, `nautilus_instruments`. These must be added to the retention table at WS-3 Phase 1 with their own windows (TBD; likely 180 d for transactional tables, persistent for instruments). The Stage 4 Parquet writer must also include them.

Trim job runs nightly at 03:30 host-local, after the cold-archive write has verified its Parquet output.

### Layer 2 — pgBackRest (live redundancy, fully Docker-managed)

pgBackRest is split into two halves that share one on-disk archive via a
host bind-mount. **Both halves run in Docker; nothing lives on the host
beyond the bind-mounted directories.**

**Half 1 — Continuous WAL archiving (in postgres container):**

- The pgBackRest binary lives **inside the postgres container** (derived
  image `nt-v3-postgres:16-pgbr` = `postgres:16-alpine` + `apk add pgbackrest`).
- PG's `archive_command='pgbackrest --stanza=nt-v3 archive-push %p'` runs
  this binary on every WAL switch — RPO ≈ seconds, bounded by
  `archive_timeout`.
- Runs as the `postgres` OS/PG user via local Unix-socket peer auth.
- The archive repo is at `data/pgbackrest-repo/` on the host, bind-mounted
  to `/var/lib/pgbackrest` inside the container.

**Half 2 — Scheduled base backups (in `nt-v3-backup-scheduler` container):**

- Dedicated tiny container: `alpine + busybox crond + docker-cli` (~30 MB
  image, single process).
- Weekly full backup (Sunday 03:00 UTC) and daily differential (Mon-Sat
  03:00 UTC) are invoked via `docker exec -u postgres nt-v3-postgres
  pgbackrest --stanza=nt-v3 backup --type=…`.
- Diff backup auto-escalates to full if the most recent full is >8 days
  old (via `scripts/pgbackrest-diff-with-escalation.sh`).
- Docker exec privilege is mediated through the existing
  `nt-v3-docker-socket-proxy` service — the scheduler does NOT have direct
  access to `/var/run/docker.sock`.
- Same crontab also owns the existing pg_dump and disk-watch schedules
  (consolidates all scheduled work into one container — see Layer 1
  trim job + disk-pressure circuit-breaker section below).
- Schedule changes are version-controlled in `postgres/scheduler/crontab`
  and applied via `docker compose restart nt-v3-backup-scheduler` (10 s).

**Restore**: `pgbackrest restore` runs in either the postgres container
(`docker exec`) or a one-shot fresh container against the bind-mounted
repo. Wrapper at `scripts/pgbackrest-restore.sh` with safety guards
against overwriting the live cluster.

**Disaster scenarios**:

| Scenario | Recovery |
| --- | --- |
| postgres container dies | scheduler keeps logging "exec failed"; archive_command stops; `compose up -d postgres` recovers; pgBackRest resumes |
| backup-scheduler dies | `restart: unless-stopped` recovers; missed runs catch up at next schedule (busybox crond) |
| Both dies (compose down) | `compose up -d` recovers everything; archive bind-mount survives |
| Whole host dies | `data/pgbackrest-repo/` is on host disk; restore via fresh PG anywhere by re-mounting that dir |
| Docker uninstalled | install PG natively or in a fresh Docker; mount `data/pgbackrest-repo/` and `pgbackrest restore` |

### Layer 3 — Parquet cold archive on host (long-term)

- Nightly host cron, no Docker dependency.
- Connects to PG over TCP, writes monthly Parquet partitions to host disk.
- ZSTD-compressed; ~5 GB for full history, grows ~500 MB/year.
- **Tool-independent format** — readable by pandas, duckdb, R, Java, Rust, Excel-with-plugin… forever, with no DB engine required.
- Append-only, immutable.
- Path is **user-configurable** via `.env` (`NT_V3_COLD_ARCHIVE_PATH`).
- `scripts/start.sh` prompts on first run if the path is unset; default `${REPO_ROOT}/data/cold-archive`.

Layout:

```text
${NT_V3_COLD_ARCHIVE_PATH}/
├── candles/year=2025/month=06/data.parquet
├── candles_5m/year=2025/month=06/data.parquet
├── funding_rates/year=2025/month=06/data.parquet
├── order_events/year=2025/month=06/data.parquet
└── _archive_manifest.json
```

User access: `pd.read_parquet(...)` or `duckdb> SELECT * FROM '...'`. PG access on demand: `scripts/cold-restore.sh --table candles --from 2025-08-01 --to 2025-08-31`.

## Why two independent streams (pgBackRest vs Parquet)

The pgBackRest WAL stream and the nightly Parquet writer both originate at the PG hot tier but they do **not** chain through each other. This is deliberate.

```text
                            ┌──────────────────────────┐
                            │   PG HOT TIER (primary)  │
                            └──────┬──────────────┬────┘
                                   │              │
                  WAL stream       │              │   nightly SQL query
                  (continuous,     │              │   (read-only,
                   ms RPO)         │              │    repeatable-read,
                                   ▼              ▼    03:00 host time)
                       ┌──────────────────┐  ┌──────────────────┐
                       │ pgBackRest       │  │ Parquet writer   │
                       │ (host process)   │  │ (host cron)      │
                       │                  │  │                  │
                       │ binary PG-format │  │ open columnar    │
                       │ for FAST restore │  │ for FOREVER read │
                       └──────────────────┘  └──────────────────┘

  Two streams, two purposes, two failure domains. They are
  redundant fallbacks for each other, not a chain.
```

**Why not chain (PG → pgBackRest → Parquet)?**

| Property | Independent (chosen) | Chained (rejected) |
| --- | --- | --- |
| Cold tier survives PG outage? | ✗ No (cron just re-runs next night) | ✓ Yes (reads from archive) |
| Cold tier survives pgBackRest corruption? | ✓ Yes — Parquet writes from primary | ✗ No — chained dependency |
| Implementation complexity | Simple: SQL → pandas → Parquet | Heavy: install PG on host, restore base + WAL replay to PITR, query temp cluster, drop |
| Operational disk I/O | Two parallel writers | ~5× more I/O (re-reads pgBackRest archive every night) |
| Recovery if BOTH fail | Two independent paths — either can save data | Single dependency chain — both fail together |
| Read load on primary | Small (~1.5 GB scan once per night, MVCC-safe) | Zero on primary |

The architectural reasoning in one line: **pgBackRest's job is operational recovery (fast, binary, PG-bound). Parquet's job is forever-readable analytics (slow-write, open-format, tool-independent). They serve different failure modes — chaining them collapses two failure domains into one.**

This property is what makes the [Tradeoffs](#tradeoffs-and-open-considerations) statement true:

> Worst case: lose pgBackRest archive, you still have Parquet snapshots and can rebuild with up to ~24 h of recent data missing.

That sentence only holds if Parquet does **not** depend on pgBackRest.

**When chaining would be the right call** (none currently apply to NT-V3):

- Primary too busy to accept a nightly SELECT scan (our DB is ~1.5 GB after retention)
- Need PITR-consistent Parquet snapshots at arbitrary times (monthly partitions at 03:00 is sufficient)
- Need Parquet to keep producing while primary is down for hours (primary outage > 24 h is a much bigger problem than a missed nightly Parquet)
- Compliance requires Parquet to come from an immutable archive (not applicable)

If any of these change, the middle-ground option is a streaming read-replica that the Parquet writer queries instead of the primary — avoids primary read load without chaining through the binary archive. Out of scope today.

_Decision locked in 2026-04-30 after operator review._

## Recovery scenarios

| Scenario | Recovery action | Data loss |
| --- | --- | --- |
| Container restart | PG comes back, no action | none |
| Docker daemon crash | restart Docker, no action | none |
| Primary data dir corruption | `pgbackrest restore` (1 cmd) | ~ms |
| `docker compose down -v` | `pgbackrest restore` + start | ~ms |
| Docker uninstalled | install PG (native or fresh Docker), `pgbackrest restore` | ~ms |
| Source disk failure | restore from off-disk pgBackRest mirror (if shipped to 2nd disk) | up to last sync |
| Time-travel ("undo last hour") | `pgbackrest restore --target-time` | none for target |
| Year-old data needed | read directly from `cold-archive/year=...` (no PG required) | none |

## Disk budget

| Component | Size |
| --- | --- |
| Hot PG (after retention) | ~1.5 GB |
| pgBackRest archive (rolling) | ~3 GB |
| Cold Parquet (forever-grow) | ~5 GB |
| **Total** | **~9.5 GB** |

vs current footprint of ~36 GB → 78% reduction.

## What goes away

- `data/postgres-backups/` directory (rolled into `backups/` tiers; pg_dump
  output now goes there)
- `data/postgres-wal/` directory (WAL archive — disabled per Option A,
  removed in Stage 1b)
- Any `-c archive_mode` flags in `docker-compose.yml` (Stage 3f's
  `ALTER SYSTEM` is the sole authoritative source for `archive_mode` and
  `archive_command`; any compose `-c archive_mode=...` would shadow
  `postgresql.auto.conf` and silently break Stage 3f after restart)
- **All host crontab entries for NT-V3** — pg-backup hourly/daily/weekly
  plus disk-watch every 30 min. Replaced by the scheduler container.
- **All systemd unit files for pgbackrest backups** — never installed in
  the final design (the `postgres/systemd/` dir from a transitional
  iteration is removed).
- `scripts/install-pgbackrest-timers.sh` — no longer needed (no host
  systemd state to install).

## What is added

- `postgres/Dockerfile` (derived postgres image: `FROM postgres:16-alpine`
  with `apk add pgbackrest`)
- `postgres/pgbackrest.conf` (bind-mounted into postgres container at
  `/etc/pgbackrest/pgbackrest.conf:ro`)
- `data/pgbackrest-repo/` + `data/pgbackrest-spool/` (host dirs bind-mounted
  into postgres container)
- **`postgres/scheduler/Dockerfile`** (alpine + busybox crond +
  docker-cli + bash + curl + python3 + util-linux + su-exec + tzdata +
  logrotate; ~45 MB image)
- **`postgres/scheduler/scheduler-run.sh`** (job wrapper: handles
  `flock` non-blocking, drops privilege via `su-exec` to UID 1000:1000
  before invoking the actual job, redirects per-job stdout/stderr to
  `/opt/nt-v3/logs/backups/<job>.log`)
- **`postgres/scheduler/crontab`** (single declarative source of truth for
  9 schedules — pgBackRest full/diff, pg_dump tiers, disk-watch,
  heartbeat, freshness-check, logrotate)
- **`postgres/scheduler/logrotate.conf`** (weekly rotation of
  `/opt/nt-v3/logs/backups/*.log`, 4 generations, `su 1000 1000`)
- **`nt-v3-backup-socket-proxy` service in `docker-compose.yml`** —
  dedicated tecnativa/docker-socket-proxy with `EXEC: 1`, isolated on
  the new `backup-net` (internal) network — only the scheduler can
  reach it
- **`nt-v3-backup-scheduler` service in `docker-compose.yml`** — single
  container running busybox crond in foreground (PID 1), connected to
  both `nautilus-net` (for pg-backup.sh → manager API) and `backup-net`
  (for `docker exec` via the dedicated proxy); healthcheck via
  `*/5 touch /tmp/crond.alive` heartbeat
- **`scripts/backup-freshness-check.sh`** (daily probe of `pgbackrest
  info`; alerts via Telegram relay if last full > 14d or last diff > 2d
  — defends against silent backup-not-firing)
- **`scripts/validate-scheduler-crontab.sh`** (pre-commit lint;
  catches crontab parse errors before they ship)
- `scripts/pgbackrest-restore.sh` (host-runnable wrapper for safe restore;
  uses `docker run` + bind-mounts, not `docker exec`)
- `scripts/pgbackrest-diff-with-escalation.sh` (auto-escalate diff → full
  if last full > 8 days old; called from the scheduler crontab)
- `scripts/disk-watch.sh` (disk-pressure circuit-breaker — alerts on
  `df < 10 GB` and can auto-`pgbackrest expire`; called from the
  scheduler crontab, not host cron)
- (Layer 3, future) `scripts/cold-archive.sh` (Parquet writer; will be
  invoked from the same scheduler container or a dedicated cold-archive
  container)
- (Layer 3, future) `scripts/cold-restore.sh` (on-demand PG ← Parquet)
- (Layer 3, future) `postgres/init/31_cold_archive_log.sql`
- `.env` key `NT_V3_COLD_ARCHIVE_PATH` (Layer 3 path)

**Note on auth model**: pgBackRest connects to PG via local Unix socket
inside the postgres container using peer auth (no password file, no
`pg_hba.conf` change). Inside the scheduler container, `docker exec
-u postgres` runs as the postgres OS user, which maps via peer auth
to the equivalent PG role.

**Note on the scheduler's privilege (v2.6 dual-proxy)**: the backup-scheduler
container does NOT have `/var/run/docker.sock` mounted directly. It talks
to a **dedicated** `nt-v3-backup-socket-proxy` (`EXEC: 1`, `POST: 1`,
`CONTAINERS: 1` — everything else explicitly off) on a private,
internal-only `backup-net` network. The existing
`nt-v3-docker-socket-proxy` keeps its current `EXEC: 0` security posture
for the rest of the stack; it lives on `nautilus-net` and is unchanged.

This compartmentalization is deliberate: only the scheduler can reach
the EXEC-allowing proxy because `backup-net` contains only the
scheduler + the dedicated proxy. The cost is one extra (~10 MB) container;
the benefit is that the trust expansion needed for backups doesn't bleed
into the rest of the stack.

## Tradeoffs and open considerations

1. **pgBackRest learning curve** (~1–2 days first time). Counter-balanced by eliminating ~600 lines of bespoke scripts.
2. **pgBackRest archive is binary (PG-format).** Counter-balanced by Parquet cold tier in open format. Worst case: lose pgBackRest archive, you still have Parquet snapshots and can rebuild with up to ~24 h of recent data missing.
3. **Two systems to monitor.** Both have built-in introspection (`pgbackrest info`, manifest log).
4. **Same-disk protection only by default.** For physical disk failure, `pgbackrest` archive should be rsynced to a second disk. Optional, configurable.
5. **Schema lives in `postgres/init/*.sql`** — must stay accurate. Weekly automated `pg_dump --schema-only > schema-snapshot.sql` with diff against `init/` catches drift.

## References

- pgBackRest documentation: <https://pgbackrest.org/user-guide.html>
- Parquet format spec: <https://parquet.apache.org/>
- Earlier session notes: see [SESSION_STATE.md](SESSION_STATE.md)
