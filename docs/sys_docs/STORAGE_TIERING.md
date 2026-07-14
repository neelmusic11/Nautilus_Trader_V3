# NT-V3 Storage Tiering Architecture

_Status: design approved 2026-04-30 — implementation in progress (see [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md))_

## Three requirements this design satisfies

1. **Long-term archive in an open, non-proprietary format** — readable by any standard text/data tool (pandas, polars, R, awk, csvkit, Excel, sqlite `.import`) without requiring our specific database engine or a query engine to be installed. A native PostgreSQL install is acceptable as one possible reader (consistent with Layer 2's pgBackRest archive), but the file format itself MUST NOT be a vendor-locked binary. (v3 amendment: this honestly acknowledges that Layer 1 is binary PG and Layer 2 is binary PG; the open-format property is reserved for Layer 3, where CSV + zstd satisfies it without dragging a query engine into the writer.)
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
| Parquet via pandas+pyarrow (v1) | ✅ open format | n/a | ✅ host disk | rejected v3: ~200 MB image bloat in scheduler, pyarrow OOM risk on 11M-row month partitions, recurring numpy ABI / pyarrow CVE patching surface |
| Parquet via DuckDB postgres_scanner (v2) | ✅ open format | n/a | ✅ host disk | rejected v3: introduces a new query engine that conflicts with the operator's PG-native architecture (rest of the stack uses Postgres + pgBackRest as canonical tooling) |
| pg_dump custom format `-Fc` per partition | PG-format binary | n/a | ✅ host disk | rejected v3: violates req 1 — file is vendor-locked PG-format with no streaming non-PG reader |
| **CSV + zstd via psql COPY (v3 chosen)** | ✅ open format | n/a | ✅ host disk | **selected**: streams from psql alone, +15 MB scheduler image (postgresql16-client + zstd + jq), every analytics tool reads CSV. Type-fidelity loss vs Parquet bounded and recovered via `_schema.json` sidecar. |

The chosen design is three layers, each running as a host process, each best-in-class for its specific job.

## Architecture (v3 — dual-proxy compartmentalization + 3-layer storage)

All scheduled work — pgBackRest backups, pg_dump tiers, disk-watch, the new
v3 cold-archive writer, freshness checks, log rotation — runs in a single
dedicated Docker container (`nt-v3-backup-scheduler`). The host has zero
NT-V3 scheduling state. The scheduler talks to nt-v3-postgres in two
distinct ways: a `psql` TCP connection over `nautilus-net` (for direct SQL
operations like the cold-archive `\COPY` and `pg-backup.sh`'s manager-API
auth), and a `docker exec` channel through a dedicated
`nt-v3-backup-socket-proxy` (`EXEC: 1`) on a private `backup-net` (for
in-container `pgbackrest backup`). The existing `nt-v3-docker-socket-proxy`
keeps `EXEC: 0` for the rest of the stack.

### Diagram 1 — Complete storage system (master)

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ HOST MACHINE                                                                         │
│ (zero NT-V3 host crontab; zero systemd units; zero sudo for backup ops)              │
│                                                                                      │
│  ┌────────────────────────────────────────────────────────────────────────────────┐  │
│  │ DOCKER STACK  (compose project: nt-v3)                                         │  │
│  │                                                                                │  │
│  │  ┌─── INFRA (nautilus-net) ────────────────────────────────────────────────┐   │  │
│  │  │  manager  telegram-relay  health-monitor  binance-data-updater          │   │  │
│  │  │     │           │               │                                       │   │  │
│  │  │     └───────────┴───────────────┴───────► docker-socket-proxy           │   │  │
│  │  │                                            EXEC=0  POST=1  (read-ish)   │   │  │
│  │  └─────────────────────────────────────────────────────────────────────────┘   │  │
│  │                                                                                │  │
│  │                         ┌──────────────────────────┐                           │  │
│  │   ┌────────────┐        │ nt-v3-postgres           │                           │  │
│  │   │ strategies │ ──SQL─►│ image: nt-v3-postgres:   │                           │  │
│  │   │ (4 ctnrs)  │        │        16-pgbr           │ ◄── psql COPY (TCP)       │  │
│  │   └────────────┘        │ • PG 16 + pgbackrest bin │     nautilus-net           │  │
│  │      strategy-net       │ • archive_command =      │             ▲             │  │
│  │                         │   pgbackrest archive-push│             │             │  │
│  │                         └─┬──────────────────────┬─┘             │             │  │
│  │                           │ continuous           │ scheduled     │             │  │
│  │                           │ (every WAL switch,   │ (full Sun03Z, │             │  │
│  │                           │  RPO ≈ secs)         │  diff M-Sat)  │             │  │
│  │                           ▼                      ▼               │             │  │
│  │  ╔═══════════ LAYER 2 ═══════════╗   ┌──── docker exec ───┐      │             │  │
│  │  ║ pgBackRest repo (bind-mount)  ║   │ via TCP:2375 to    │      │             │  │
│  │  ║   data/pgbackrest-repo/       ║   │ backup-socket-proxy│      │             │  │
│  │  ║     ├─ archive/  (WAL stream) ║   │ EXEC=1  on         │      │             │  │
│  │  ║     ├─ backup/   (full+diff)  ║   │ backup-net only    │      │             │  │
│  │  ║     └─ wal/                   ║   └─────────┬──────────┘      │             │  │
│  │  ║ ~3 GB rolling                 ║             │                 │             │  │
│  │  ╚═══════════════════════════════╝             ▼                 │             │  │
│  │                                  ┌──────────────────────────────────────────┐  │  │
│  │                                  │ nt-v3-backup-scheduler                   │  │  │
│  │                                  │ alpine + busybox crond + docker-cli +    │  │  │
│  │                                  │ postgresql16-client + zstd + jq +        │  │  │
│  │                                  │ util-linux + su-exec + logrotate         │  │  │
│  │                                  │ networks: nautilus-net + backup-net      │  │  │
│  │                                  │ jobs (UID 1000 via su-exec):             │  │  │
│  │                                  │   */5    heartbeat                       │  │  │
│  │                                  │   0 3 0  pgbackrest full      (Sun)      │  │  │
│  │                                  │   0 3 *  pgbackrest diff      (M-Sat)    │  │  │
│  │                                  │   0 2 *  cold-archive.sh   ◄── L3 writer │  │  │
│  │                                  │   0 *    pg_dump hourly  (legacy → Stg5) │  │  │
│  │                                  │   30 0   pg_dump daily                   │  │  │
│  │                                  │   0 2 0  pg_dump weekly                  │  │  │
│  │                                  │   */30   disk-watch                      │  │  │
│  │                                  │   0 4    backup-freshness-check          │  │  │
│  │                                  │   30 4 0 logrotate                       │  │  │
│  │                                  └──────┬─────────────────────┬─────────────┘  │  │
│  │                                         │                     │                │  │
│  │                                         │ pg_dump tiers       │ CSV+zstd       │  │
│  │                                         │ + script logs       │ stream         │  │
│  │                                         ▼                     ▼                │  │
│  └────────────────────────────────────────────────────────────────────────────────┘  │
│                                            │                     │                   │
│                                            │ HOST BIND-MOUNTS    │                   │
│                                            ▼                     ▼                   │
│   ┌─────────── LAYER 1 ──────────┐  ┌─────────────────┐  ╔════ LAYER 3 ════════════╗ │
│   │ data/postgres/  (PG pgdata)  │  │ backups/        │  ║ ${NT_V3_COLD_ARCHIVE_   ║ │
│   │ • hot tier, 180-d retention  │  │ • hourly/       │  ║   PATH}/                ║ │
│   │ • ~1.5 GB after trim         │  │ • daily/        │  ║ candles/year=YYYY/      ║ │
│   │ • PG 16 binary format        │  │ • weekly/       │  ║   month=MM/             ║ │
│   └──────────────────────────────┘  │ logs/backups/   │  ║   ├─ data.csv.zst       ║ │
│                                     └─────────────────┘  ║   └─ _schema.json       ║ │
│                                                          ║ candles_5m/...          ║ │
│   restore (inverse): cold-restore.sh COPY FROM ─────────►║ funding_rates/...       ║ │
│                       pgbackrest restore  ──────────────►║ order_events/...        ║ │
│                                                          ║ live_trades/...         ║ │
│                                                          ║ portfolio_stats/...     ║ │
│                                                          ║ _archive_manifest.json  ║ │
│                                                          ║ _last_run.json          ║ │
│                                                          ║ ~5 GB forever-grow      ║ │
│                                                          ║ open format (CSV+zstd)  ║ │
│                                                          ║ survives Docker remove  ║ │
│                                                          ╚═════════════════════════╝ │
│                                                                                      │
│   Disk budget — Hot 1.5 GB  +  pgBackRest 3 GB  +  Cold 5 GB  =  ~9.5 GB total       │
│   (vs. 36 GB pre-Stage 1 — 78% reduction)                                            │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Caption.** This is the canonical end-to-end picture of the v3 storage stack: three storage layers (hot PG, pgBackRest archive, CSV+zstd cold) all materializing on host bind-mounts, fed by exactly one scheduler container that owns every NT-V3 cron line. The two write-paths from PG are deliberately independent — `archive_command` pushes WAL continuously from inside the postgres container itself, while `nt-v3-backup-scheduler` triggers full/diff base backups (via the EXEC=1 backup proxy) and the nightly `cold-archive.sh` (via direct psql COPY over `nautilus-net`). The dual-proxy split (EXEC=0 on `nautilus-net` for the rest of the stack, EXEC=1 only on internal `backup-net`) is the v2.6 compartmentalization fix — the trust expansion needed for `docker exec -u postgres pgbackrest backup` is sealed inside one network that only the scheduler can reach. Total disk budget stays at ~9.5 GB (Hot 1.5 + pgBackRest 3 + Cold 5), a 78% reduction from the pre-Stage-1 36 GB footprint, while every layer survives `docker compose down -v` because all three storage roots are host bind-mounts.

### Diagram 2 — Trust boundary + network topology

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ DOCKER NETWORK TOPOLOGY — three networks, one privileged hop, internal-only seam     │
│                                                                                      │
│  ┌────── nautilus-net (bridge) ──────┐  ┌── backup-net ──┐  ┌─ strategy-net ─┐       │
│  │                                   │  │ internal: true │  │   external     │       │
│  │  ┌────────────────────────────┐   │  │                │  │                │       │
│  │  │ manager                    │   │  │                │  │   ┌──────────┐ │       │
│  │  │ telegram-relay             │   │  │                │  │   │ S1 V1.2  │ │       │
│  │  │ health-monitor             │   │  │                │  │   │ S11 dca  │ │       │
│  │  │ binance-data-updater       │   │  │                │  │   │ AT V11   │ │       │
│  │  │ postgres                   │   │  │                │  │   │ S11B     │ │       │
│  │  └─────────────┬──────────────┘   │  │                │  │   └────┬─────┘ │       │
│  │                │                  │  │                │  │        │       │       │
│  │                ▼                  │  │                │  │        ▼       │       │
│  │  ┌────────────────────────────┐   │  │                │  │  ┌──────────┐  │       │
│  │  │ nt-v3-docker-socket-proxy  │   │  │                │  │  │ manager  │  │       │
│  │  │  ┌──────────────────────┐  │   │  │                │  │  │ (also on │  │       │
│  │  │  │ EXEC      = 0  ⛔    │  │   │  │                │  │  │ nautilus │  │       │
│  │  │  │ POST      = 1        │  │   │  │                │  │  │ -net)    │  │       │
│  │  │  │ CONTAINERS= 1        │  │   │  │                │  │  └──────────┘  │       │
│  │  │  │ start/stop/restart=1 │  │   │  │                │  │                │       │
│  │  │  │ NETWORKS/VOLUMES/    │  │   │  │                │  │ strategy ↔     │       │
│  │  │  │  IMAGES/BUILD = 0    │  │   │  │                │  │ manager IPC    │       │
│  │  │  └──────────────────────┘  │   │  │                │  │ only           │       │
│  │  │ "no shell into containers" │   │  │                │  │                │       │
│  │  └────────────────────────────┘   │  │                │  └────────────────┘       │
│  │                                   │  │                │                            │
│  │  ┌────────────────────────────┐   │  │                │                            │
│  │  │ nt-v3-backup-scheduler     │◄──┼──┼─ joined here ─┐│                            │
│  │  │ (BRIDGE — on BOTH nets)    │   │  │               ││                            │
│  │  └─────────────┬──────────────┘   │  │               ││                            │
│  │                │ pg-backup.sh     │  │               ▼│                            │
│  │                │ → manager API    │  │  ┌───────────────────────────┐              │
│  │                │ (port 8095)      │  │  │ nt-v3-backup-socket-proxy │              │
│  │                │                  │  │  │  ┌─────────────────────┐  │              │
│  │                │ psql COPY ─────► │  │  │  │ EXEC      = 1  ✓    │  │              │
│  │                │ to nt-v3-postgres│  │  │  │ POST      = 1       │  │              │
│  │                │ (port 5432)      │  │  │  │ CONTAINERS= 1       │  │              │
│  │                │                  │  │  │  │ EVENTS/PING = 1     │  │              │
│  │                │                  │  │  │  │ everything else = 0 │  │              │
│  │                │                  │  │  │  └─────────────────────┘  │              │
│  │                │                  │  │  │ DOCKER_HOST target for    │              │
│  │                │                  │  │  │ scheduler:                │              │
│  │                │                  │  │  │   tcp://...:2375          │              │
│  │                │                  │  │  └─────────────┬─────────────┘              │
│  │                │                  │  │                │                             │
│  └────────────────┼──────────────────┘  └────────────────┼─────────────┘               │
│                   │                                      │                             │
│                   │                                      │ docker exec -u postgres     │
│                   │                                      │ nt-v3-postgres pgbackrest   │
│                   │                                      ▼ --stanza=nt-v3 backup       │
│                   │                          (mediated through /var/run/docker.sock,   │
│                   │                          which ONLY the proxy can see — read-only) │
│                   ▼                                                                    │
│        (no other container in the stack is on backup-net,                              │
│         so no other container can reach the EXEC=1 proxy)                              │
│                                                                                      │
│  Why backup-net is `internal: true`:                                                 │
│   • no default gateway → no outbound internet from this network                      │
│   • the EXEC=1 proxy cannot be reached from any external host or any other service   │
│   • only the scheduler (which is also on nautilus-net) bridges in                    │
│   • compromise of any non-scheduler container yields zero `docker exec` reach        │
└──────────────────────────────────────────────────────────────────────────────────────┘

  Trust boundary summary
  ───────────────────────
  EXEC=0 proxy  (nautilus-net)  —  reachable by every infra service          (broad)
  EXEC=1 proxy  (backup-net)    —  reachable ONLY by nt-v3-backup-scheduler  (narrow)
  Bridge container (scheduler)  —  the SOLE bidirectional path between them
```

**Caption.** This zooms in on the v2.6 dual-proxy decision: the stack runs two `tecnativa/docker-socket-proxy` instances with deliberately different EXEC postures, isolated on different Docker networks. The original `nt-v3-docker-socket-proxy` keeps `EXEC=0` and stays on `nautilus-net` where every infra container needs lifecycle / inspect / events access — its security comment ("no shell access inside containers") still holds for manager, telegram-relay, health-monitor, and binance-data-updater. The new `nt-v3-backup-socket-proxy` carries the `EXEC=1` privilege required for `docker exec -u postgres pgbackrest backup`, but it lives on `backup-net` which is declared `internal: true` (no default gateway, no outbound internet) and contains only itself plus the scheduler. The scheduler is the single bridge container — joined to `nautilus-net` so `pg-backup.sh` can hit the manager API and so `cold-archive.sh` can `psql COPY` from postgres, AND joined to `backup-net` so it (and only it) can reach the EXEC-allowing proxy. The invariant this preserves: the trust expansion required for backups never bleeds into the rest of the stack — compromise of any non-scheduler container yields zero `docker exec` reach, because the only proxy that grants exec is unreachable from `nautilus-net`.

### Three properties this preserves end-to-end

- **Layer 2 archive survives Docker uninstall**: `data/pgbackrest-repo/` is a host bind-mount; recover by re-mounting on a fresh PG install + `pgbackrest restore`.
- **Layer 3 archive is open-format**: CSV + zstd readable by every analytics tool without our specific DB engine; `_schema.json` sidecar enables lossless type recovery on PG round-trip.
- **Continuous WAL archiving runs from inside postgres itself**, so the scheduler going down does not interrupt the second-RPO live mirror — only scheduled base backups pause until the scheduler recovers.

What changes vs the original 2026-04-30 design: the **scheduler** is a Docker container with full lifecycle managed by compose (no host systemd, no sudo). The Layer 3 writer is `psql COPY ... TO STDOUT (FORMAT csv, HEADER) | zstd` (no pandas, no DuckDB) — see Layer 3 § for the v3 design rationale and §"Why other options were rejected" for the rejection table.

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

**WS-3 Phase 1 forward-dep**: when NT-core's `CachePostgresAdapter` is enabled, NT-core creates singular-named tables `"order"`, `"order_event"`, `"position"`, `"trade"`, `"account_event"`, `instrument` (timestamped — eligible for cold-archive on `created_at TIMESTAMPTZ`) plus `general`, `trader`, `account`, `client`, `strategy`, `currency`, `chain` (NO timestamp — NOT cold-archived; pgBackRest covers them). See [WS3_PHASE1_RUNBOOK.md](WS3_PHASE1_RUNBOOK.md) §"Critical fact corrections" for the verified schema. Predicates locked into [STORAGE_TIERING_PLAN.md §4d](STORAGE_TIERING_PLAN.md#4d-per-table-archive-predicate-table). The fail-closed pre-flight (`RETENTION_TABLES ⊆ ARCHIVE_TABLES`) catches any miss.

Trim job runs nightly at 05:30 UTC, gated by Stage 4 §4f verify-before-destroy CTE (it joins `cold_archive_log` and aborts if any eligible partition lacks coverage). The 3.5 h gap from 02:00 UTC cold-archive lets the 04:00 UTC freshness-check Telegram-alert any silent writer failure before trim attempts a DELETE.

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

### Layer 3 — CSV + zstd cold archive (long-term, v3 PG-native)

**v3 (2026-05-02)**: writer engine is `psql COPY ... TO STDOUT (FORMAT csv, HEADER)` piped through `zstd`. Earlier drafts proposed pandas+pyarrow (rejected: ~200 MB image bloat, OOM risk on 11M-row partitions, recurring CVE/dtype-drift surface) and DuckDB (rejected: introduces a new query engine that's outside the operator's PG-native architecture). CSV+zstd writes from psql alone, streams in bounded RAM, and produces files every analytics tool on Earth reads — at the cost of CSV's lower type fidelity, mitigated by per-partition `_schema.json` sidecars.

Properties:

- Runs nightly inside `nt-v3-backup-scheduler` container via the v2.6 crontab. No host cron, no host systemd.
- One bash loop iterates (table, month) tuples; `psql --single-transaction -v ON_ERROR_STOP=1` produces CSV, `zstd -19 --long` compresses, `mv` atomically renames into place.
- Output: `data.csv.zst` per partition + `_schema.json` sidecar (column names, PG types, NOT NULL flags, exact archive predicate text, post-write SHA256).
- ZSTD-19 long-mode compression: ~1.5x larger than Parquet+zstd uncompressed; final disk budget ~7-8 GB for full history (within the 9.5 GB total budget).
- **Tool-independent format** — `zstd -dc data.csv.zst | head` works in any shell since 2016; CSV is parseable by pandas, polars, awk, R, Excel, sqlite `.import`, csvkit, jq-piped, and (via `COPY FROM`) PostgreSQL itself.
- Append-only. Re-archive is supported via `archive_version` column on a `(table, partition)` ON CONFLICT UPDATE — handles late inserts (schema change detection + row-count drift triggers re-emission, preserving old SHA in audit trail).
- Path is **user-configurable** via `.env` (`NT_V3_COLD_ARCHIVE_PATH`).
- Bind-mounted into the scheduler container at runtime (`./data/cold-archive:/opt/nt-v3/cold-archive`).

Layout:

```text
${NT_V3_COLD_ARCHIVE_PATH}/
├── candles/year=2025/month=06/
│   ├── data.csv.zst        # CSV with header row, zstd -19 --long
│   └── _schema.json        # column types + predicate + sha256 + archive_version
├── candles_5m/year=YYYY/month=MM/{data.csv.zst,_schema.json}
├── funding_rates/year=YYYY/month=MM/...
├── order_events/year=YYYY/month=MM/...
├── live_trades/year=YYYY/month=MM/...
├── portfolio_stats/year=YYYY/month=MM/...   # ARCHIVE-ONLY (snapshot for analytics; never trimmed)
├── _archive_manifest.json   # rolling top-level summary, jq-updated atomically
└── _last_run.json           # most recent run summary for monitoring scrape
```

User access:

- `zstd -dc data.csv.zst | python -c 'import csv, sys; r = list(csv.DictReader(sys.stdin)); print(len(r))'`
- `pd.read_csv("data.csv.zst", compression="zstd")`
- `polars.read_csv("data.csv.zst")`
- `awk -F, '...' <(zstd -dc data.csv.zst)`
- PG round-trip: `scripts/cold-restore.sh --table candles --from 2025-08-01 --to 2025-08-31` (uses `psql COPY FROM` — preserves PG types via the `_schema.json` sidecar).

#### Diagram A — Cold-archive write path (nightly 02:00 UTC)

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│  TRIGGER (inside nt-v3-backup-scheduler container)                                   │
│  busybox crond: `0 2 * * * /opt/scheduler-run.sh cold-archive \                      │
│                            /opt/nt-v3/scripts/cold-archive.sh`                       │
└──────────────────────────────┬───────────────────────────────────────────────────────┘
                               │ scheduler-run.sh: flock + su-exec 1000:1000 + log redirect
                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────┐
│  PRE-FLIGHT (cold-archive.sh)                                                        │
│  ⓪ R-1 first-run guard: SELECT count(*) FROM cold_archive_log;                       │
│     if 0 AND --backfill not in $@                              → exit  9 (audit-log  │
│                                                                  empty; --backfill   │
│                                                                  mandatory on first) │
│  ① flock -n --conflict-exit-code 99 /var/lock/nt-v3-cold-archive.lock  → exit 99 if  │
│                                                                          held (P-10) │
│  ② df /opt/nt-v3/cold-archive  ≥ 2× expected output            → exit  4 if low      │
│  ③ for t in $RETENTION_TABLES: assert t in $ARCHIVE_TABLES     → exit  3 if miss     │
│     (F4-4 fail-closed: defends WS-3 Phase 1 silent miss on nautilus_* tables)        │
└──────────────────────────────┬───────────────────────────────────────────────────────┘
                               │ pre-flight OK
                               ▼
   ┌──────────────────────────────────────────────────────────────────────────────┐
   │  PER-(table, month) LOOP   (isolated try/except — F4-5)                      │
   │  for (T, P) in eligible_partitions(mode=forward|backfill):                   │
   │  ┌────────────────────────────────────────────────────────────────────────┐  │
   │  │ STEP 1 — count drift                                                   │  │
   │  │   psql ... BEGIN ISOLATION LEVEL REPEATABLE READ;                      │  │
   │  │   SELECT count(*) FROM T WHERE $predicate;        → live_count         │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 2 — compare to log (TWO branches, BOTH must match to SKIP)         │  │
   │  │   ① row-count branch:                                                  │  │
   │  │     SELECT rows_archived, predicate_canonical_v, predicate_used        │  │
   │  │       FROM cold_archive_log                                            │  │
   │  │       WHERE table_name=T AND partition_key=P;                          │  │
   │  │   ② schema branch (audit-3 F-AUDIT3-10):                               │  │
   │  │     read prior _schema.json sidecar for THIS partition (P-3            │  │
   │  │       per-partition target — NOT cross-partition latest);              │  │
   │  │     compare info_schema.columns(T) to prior columns array              │  │
   │  │   ③ predicate branch (R-2):                                            │  │
   │  │     compare predicate_canonical_v vs PREDICATE_CANONICAL_VERSIONS[T]   │  │
   │  │     AND predicate_used vs $current_predicate_text                      │  │
   │  │                                                                        │  │
   │  │   If ALL THREE branches match (rows == live AND file exists            │  │
   │  │     AND sha matches AND schema matches AND predicate matches):         │  │
   │  │       ─→ SKIP (continue next partition)                                │  │
   │  │   ELSE: re-archive ─→ STEP 3 (bump archive_version on any mismatch)    │  │
   │  │   (F4-2 drift + P-3 schema + R-2 predicate, all unified)               │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 3 — stream COPY → zstd → /tmp/.data.csv.zst.tmp                   │  │
   │  │   export PGPASSFILE=/opt/nt-v3/secrets/.pgpass.cold-archive   (P-8)    │  │
   │  │   $predicate_text="${PREDICATE_CANONICAL_VERSIONS[$T]}"                │  │
   │  │     # source of truth = bash array seeded from §4d; the text used      │  │
   │  │     # below in the COPY query is the SAME text persisted to            │  │
   │  │     # cold_archive_log.predicate_used in STEP 6 — single source        │  │
   │  │     # (audit-3 F-AUDIT3-9 disambiguation)                              │  │
   │  │   psql -h nt-v3-postgres -U nt_trading_ops -d nt_trading \             │  │
   │  │     --single-transaction -v ON_ERROR_STOP=1 \                          │  │
   │  │     -c "\\COPY (SELECT * FROM $T                                       │  │
   │  │              WHERE date_trunc('month', col)::date='$P'                 │  │
   │  │                AND $predicate_text                                     │  │
   │  │              ORDER BY col)                                             │  │
   │  │           TO STDOUT WITH (FORMAT csv, HEADER true, FORCE_QUOTE *)" \   │  │
   │  │   | zstd -19 --long=24 -T2 -o $FINAL_DIR/.data.csv.zst.tmp  (F-OPS-1)  │  │
   │  │   (audit-4 F-AUDIT4-1: tmpfile in SAME dir as final path so the        │  │
   │  │    later mv is rename(2) — atomic. /tmp is tmpfs; bind-mount is        │  │
   │  │    ext4; cross-FS mv would be copy+unlink — NOT atomic.)               │  │
   │  │   (TCP via nautilus-net, scheduler ↔ nt-v3-postgres:5432)              │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 4 — atomic publish                                                │  │
   │  │   FINAL_DIR=/opt/nt-v3/cold-archive/$T/year=YYYY/month=MM               │  │
   │  │   sync $FINAL_DIR/.data.csv.zst.tmp                                    │  │
   │  │   mv -f $FINAL_DIR/.data.csv.zst.tmp $FINAL_DIR/data.csv.zst           │  │
   │  │   (mv on SAME-DIR (= same fs) = rename(2) atomic — F4-5 +              │  │
   │  │    audit-4 F-AUDIT4-1 cross-FS gotcha closed)                          │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 5 — emit _schema.json sidecar (F4-9)                              │  │
   │  │   {columns:[{name,pg_type,not_null}], predicate, sha256,               │  │
   │  │    archive_version, archived_at, rows_archived}                        │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 6 — SHA256 + audit UPSERT (single PG tx) — F-CONTRA-1 fix         │  │
   │  │   sha=$(sha256sum data.csv.zst | cut -d' ' -f1)                        │  │
   │  │   bytes=$(stat -c%s data.csv.zst)                                      │  │
   │  │   pcv=${PREDICATE_CANONICAL_VERSIONS[$T]}                              │  │
   │  │   psql -c "INSERT INTO cold_archive_log                                │  │
   │  │             (table_name, partition_key, rows_archived,                 │  │
   │  │              csv_zst_bytes, csv_zst_sha256, predicate_used,            │  │
   │  │              predicate_canonical_v)                                    │  │
   │  │           VALUES ($T,$P,$rows,$bytes,$sha,$predicate_text,$pcv)        │  │
   │  │           ON CONFLICT (table_name, partition_key) DO UPDATE             │  │
   │  │             SET rows_archived=EXCLUDED.rows_archived,                  │  │
   │  │                 csv_zst_bytes=EXCLUDED.csv_zst_bytes,                  │  │
   │  │                 csv_zst_sha256=EXCLUDED.csv_zst_sha256,                │  │
   │  │                 predicate_used=EXCLUDED.predicate_used,                │  │
   │  │                 predicate_canonical_v=EXCLUDED.predicate_canonical_v,  │  │
   │  │                 archive_version=cold_archive_log.archive_version+1,    │  │
   │  │                 archived_at=now();"  (F4-2 + R-2 predicate-drift)      │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 7 — _archive_manifest.json jq-atomic update                       │  │
   │  │   jq '.tables[$T].partitions[$P]={rows,sha,ver,archived_at}' \        │  │
   │  │      manifest.json > manifest.json.tmp && mv manifest.json.tmp ...     │  │
   │  └────────────────────────────────────────────────────────────────────────┘  │
   │                                                                              │
   │  ON ERROR (any step):                                                        │
   │    log "FAIL T=$T P=$P step=$N reason=…" → /opt/nt-v3/logs/backups/...      │
   │    rm -f /tmp/.data.csv.zst.tmp                  (F4-5 .tmp cleanup)         │
   │    continue              (F4-5: other partitions still attempted)            │
   └──────────────────────────────────────────────────────────────────────────────┘
                               │ all partitions processed
                               ▼
                       _last_run.json updated
                       (rc=0 only if ALL partitions succeeded;
                        rc=2 if any partition failed — audit rows still
                        written for the successes; trim CTE at 05:30 will
                        detect the gap and abort) — P-4 single-source rule
```

**Caption.** Diagram A shows the nightly 02:00 UTC cold-archive write path executed inside `nt-v3-backup-scheduler` via the same `scheduler-run.sh` wrapper that runs every other backup job (uniform `flock` + privilege-drop + log redirect). The pre-flight stage closes three classes of latent failure: `flock` defends against manual + cron concurrent invocations (F4-9), the `df` check refuses to start on a near-full archive disk so we never produce truncated files (F4-9), and the fail-closed `RETENTION_TABLES ⊆ ARCHIVE_TABLES` assertion guarantees a WS-3 Phase 1 table addition (e.g. NT-core's `"order"` / `"position"`) cannot silently skip the cold tier and then be trimmed by Stage 2 (F4-4). Inside the per-partition loop, the live-vs-`cold_archive_log` row-count comparison (F4-2) means re-runs are idempotent for unchanged months and surface drift via `archive_version` increments, addressing the late-insert audit gap. The `psql --single-transaction` REPEATABLE READ snapshot, paired with stdout-piped `zstd -19 --long -T2`, keeps memory bounded on 11M-row month partitions (the OOM mode that retired the v1 pyarrow design) and the `.tmp → fsync → mv` sequence makes any kill-9 mid-write recoverable on the next run with zero corruption (F4-5, T6). Errors in one partition log + clean their `.tmp` and `continue` the loop, so a single corrupt month never blocks coverage of the other eleven (F4-5).

#### Diagram B — Cold-restore read path (operator-triggered)

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│  OPERATOR INVOCATION                                                                 │
│  bash scripts/cold-restore.sh \                                                      │
│       --table candles --from 2025-08-01 --to 2025-08-31 \                            │
│       [ --temp-only            (default — session-scoped TEMP table)              ]  │
│       [ --insert-into TARGET   (append to real table; refuses non-empty +force)   ]  │
│       [ --allow-schema-drift   (compare to _schema.json, not live target)         ]  │
│       [ --force ]                                                                    │
└──────────────────────────────┬───────────────────────────────────────────────────────┘
                               │ (host shell or docker exec into scheduler)
                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────┐
│  PRE-FLIGHT  (refuses anything that would corrupt live data)                         │
│  ① resolve partitions: enumerate $T/year=YYYY/month=MM/ between --from / --to        │
│  ② for each partition:                                                               │
│       expected=$(psql -tA -c "SELECT csv_zst_sha256 FROM cold_archive_log            │
│                                  WHERE table_name='$T'                               │
│                                    AND partition_key='$P';")                         │
│       actual=$(sha256sum data.csv.zst | cut -d' ' -f1)                               │
│       [[ "$expected" = "$actual" ]] || abort "SHA256 MISMATCH $T/$P"                 │
│       (audit-log row missing → abort unless --force)                                 │
│  ③ refuse if --insert-into TARGET would write to a path on live cluster volume       │
└──────────────────────────────┬───────────────────────────────────────────────────────┘
                               │ all partitions verified
                               ▼
   ┌──────────────────────────────────────────────────────────────────────────────┐
   │  PER-PARTITION RESTORE LOOP                                                  │
   │  for (T, P) in resolved_partitions:                                          │
   │  ┌────────────────────────────────────────────────────────────────────────┐  │
   │  │ STEP 1 — read _schema.json sidecar                                     │  │
   │  │   jq -r '.columns[] | "\(.name) \(.pg_type)"' _schema.json             │  │
   │  │ → derive CREATE TEMP TABLE DDL with ORIGINAL PG types                  │  │
   │  │   (TIMESTAMPTZ, NUMERIC(20,8), JSONB — recovers CSV type loss)         │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 2 — CREATE TEMP TABLE (only first iteration; subsequent APPEND)   │  │
   │  │   psql -c "CREATE TEMP TABLE ${T}_restored (                           │  │
   │  │              ts          TIMESTAMPTZ NOT NULL,                         │  │
   │  │              symbol      TEXT        NOT NULL,                         │  │
   │  │              open        NUMERIC(20,8),  ...                           │  │
   │  │            ) ON COMMIT PRESERVE ROWS;"                                 │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 3 — stream zstd → \COPY FROM PROGRAM                              │  │
   │  │   psql -c "\\COPY ${T}_restored FROM PROGRAM                           │  │
   │  │            'zstd -dc /opt/nt-v3/cold-archive/$T/year=Y/month=M/        │  │
   │  │             data.csv.zst'                                              │  │
   │  │            WITH (FORMAT csv, HEADER true);"                            │  │
   │  │   → typed rows in TEMP table; bounded RAM (PG handles streaming)       │  │
   │  ├────────────────────────────────────────────────────────────────────────┤  │
   │  │ STEP 4 (only if --insert-into TARGET):                                 │  │
   │  │   ① schema match check (live target vs _schema.json) → abort/allow     │  │
   │  │      drift unless --allow-schema-drift                                 │  │
   │  │   ② non-empty TARGET refusal → abort unless --force                    │  │
   │  │   ③ INSERT INTO TARGET SELECT * FROM ${T}_restored;                    │  │
   │  └────────────────────────────────────────────────────────────────────────┘  │
   └──────────────────────────────────────────────────────────────────────────────┘
                               │
                               ▼
   ┌──────────────────────────────────────────────────────────────────────────────┐
   │  RESULT                                                                      │
   │  • --temp-only (default):  ${T}_restored exists for the psql session only;   │
   │                            disconnect → table gone → safe sandbox.           │
   │  • --insert-into TARGET:   typed rows merged into TARGET (e.g. an empty      │
   │                            scratch table or a backtest staging table).      │
   │                                                                              │
   │  Exit codes: 0=full success; 3=SHA mismatch; 4=schema drift;                 │
   │              5=TARGET non-empty without --force; 6=audit-log missing.        │
   └──────────────────────────────────────────────────────────────────────────────┘
```

**Caption.** Diagram B shows the read path operators take when they need year-old data back into PG — either as a session-scoped sandbox (`--temp-only`, the default) or appended into a named target table (`--insert-into`). The SHA256 verify-before-read step (F4-1, F4-9) is non-negotiable: every byte read out of the cold archive is checked against the hash recorded in `cold_archive_log` at write time, so a silently corrupted `data.csv.zst` (bit-rot, partial fs-cache flush, hand-edit) is detected before it reaches the live cluster, and a missing audit row aborts unless the operator explicitly `--force`s. Type fidelity — the single concession CSV makes vs Parquet — is recovered by reading `_schema.json` first and synthesising the `CREATE TEMP TABLE` DDL with the original PG types (`TIMESTAMPTZ`, `NUMERIC(20,8)`, `JSONB`), so a `\COPY FROM PROGRAM 'zstd -dc …'` round-trip yields rows indistinguishable from the originals (T2 round-trip + T9 schema drift). The default `--temp-only` posture is the verify-before-destroy principle applied to read-side: nothing the operator does at the prompt can mutate a real table; promotion to `--insert-into TARGET` requires schema-equality (or explicit `--allow-schema-drift`) and an empty target (or explicit `--force`), addressing F4-6 (predicate/schema alignment) and F4-1 (audit-log as the one source of truth). The streaming `zstd -dc | \COPY FROM PROGRAM` keeps memory bounded by PG's COPY engine, mirroring the writer's bounded-RAM property.

#### Diagram C — Verify-before-destroy interlock (Stage 4 ↔ Stage 2)

```text
                         UTC TIME AXIS  (one calendar day, scheduler container)
   ──────────────────────────────────────────────────────────────────────────────────
    02:00              04:00                  04:30                       05:30
      │                  │                      │                           │
      ▼                  ▼                      ▼                           ▼
  ┌───────────┐   ┌──────────────────┐   ┌─────────────┐         ┌─────────────────┐
  │ Stage 4   │   │ backup-          │   │ logrotate   │         │ Stage 2         │
  │ cold-     │   │ freshness-check  │   │ (Sun 04:30) │         │ hot-tier-trim   │
  │ archive   │   │                  │   │             │         │                 │
  │ .sh       │   │ probes pgbackrest│   │ rotates     │         │ DELETE rows     │
  │           │   │ info; alerts on  │   │ /opt/nt-v3/ │         │ older than      │
  │ writes:   │   │ stale full/diff  │   │ logs/...    │         │ retention       │
  │  data.csv │   │                  │   │             │         │                 │
  │  .zst     │   │ (independent —   │   │ (independent│         │ ★ pre-flight ★  │
  │  +sidecar │   │  not a gate for  │   │  cleanup)   │         │   gate runs     │
  │  +log row │   │  trim, but runs  │   │             │         │   FIRST         │
  │           │   │  in same window) │   │             │         │                 │
  └─────┬─────┘   └──────────────────┘   └─────────────┘         └────────┬────────┘
        │                                                                 │
        │ writes to TWO surfaces:                                         │
        │   ① /opt/nt-v3/cold-archive/<T>/year=Y/month=M/data.csv.zst     │
        │   ② cold_archive_log row (table_name, partition_key,            │
        │       rows_archived, csv_zst_sha256, archive_version, ...)      │
        │                                                                 │
        └────────────────────────────────────┐                            │
                                             │ READ-DEPENDENCY            │
                                             ▼                            │
                                  ┌──────────────────────┐                │
                                  │ cold_archive_log     │◀───────────────┘
                                  │ (PG audit table)     │   pre-flight SQL JOIN
                                  └──────────────────────┘

     ┌────────────────────────────────────────────────────────────────────────────┐
     │  STAGE 2 PRE-FLIGHT (scripts/hot-tier-trim.sh, runs at 05:30 UTC)          │
     │                                                                            │
     │  WITH eligible_months AS (                                                 │
     │      SELECT 'candles' AS t,                                                │
     │             date_trunc('month', ts)::date AS m,                            │
     │             count(*) AS live_count                                         │
     │        FROM candles                                                        │
     │        WHERE ts < now() - INTERVAL '180 days'                              │
     │        GROUP BY date_trunc('month', ts)                                    │
     │      UNION ALL                                                             │
     │      -- (one block per retention-listed table; predicates match in         │
     │      --  COVERAGE — union equivalent per §4d lemma — F4-3, F4-6;           │
     │      --  audit-4 F-CONTRA-3 wording fix)                                   │
     │      ...                                                                   │
     │  )                                                                         │
     │  SELECT e.t, e.m, e.live_count, c.rows_archived                            │
     │    FROM eligible_months e                                                  │
     │    LEFT JOIN cold_archive_log c                                            │
     │      ON c.table_name = e.t AND c.partition_key = e.m                       │
     │   WHERE c.rows_archived IS NULL          -- never archived                 │
     │      OR c.rows_archived <  e.live_count; -- coverage drift                 │
     │                                                                            │
     │  ROW COUNT = 0  ──→  proceed to DELETE + VACUUM ANALYZE                    │
     │  ROW COUNT > 0  ──→  ABORT (rc=10) + Telegram alert via existing relay:    │
     │                       "TRIM ABORTED: <N> partitions un/under-archived;     │
     │                        see cold_archive_log; cold-archive failed at 02 Z"  │
     └────────────────────────────────────────────────────────────────────────────┘

     DEPENDENCY ARROWS  (read top→bottom):
       Stage 4 (02 Z)  ──writes──▶  cold_archive_log
                                       │
                                       │ ──read by──▶  Stage 2 pre-flight (05:30 Z)
                                       │
       Stage 2 DELETE  ◀──gated by─────┘   (only fires if pre-flight returns 0 rows)

     The 3 h 30 m gap (02 → 05:30) is deliberate: long enough for an 02 Z
     failure to surface in /opt/nt-v3/logs/backups/cold-archive.log AND in
     04 Z freshness-check Telegram alerts, yet still inside the same UTC day so
     trim never runs against yesterday's archive when today's failed silently.
```

> **Note (2026-07-14, hot-tier-trim VACUUM).** The "DELETE + VACUUM ANALYZE" step above issues `VACUUM (PARALLEL 0, ANALYZE)`, not a bare `VACUUM ANALYZE`. The postgres container's `/dev/shm` is the Docker default 64 MB; a parallel index-vacuum worker mmaps a ~64 MB dynamic-shared-memory segment there and fails with `could not resize shared memory segment ... No space left on device` on the large multi-index tables (`candles` first) — which under `set -e` aborted the whole nightly VACUUM block from ~2026-07-11. `PARALLEL 0` removes the parallel workers (serial vacuum needs no `/dev/shm` segment) and is the container-size-independent fix; `docker-compose.yml` also raises `shm_size` to 256 MB as defence-in-depth. See `scripts/hot-tier-trim.sh` and FIX_LOG_P2 `[OPS-VACUUM-SHM]`.

**Caption.** Diagram C shows the Stage 4 ↔ Stage 2 interlock that operationalises the project's "verify before destroy — row counts are NOT migration proofs" rule: the cold-archive at 02:00 UTC writes both a file (`data.csv.zst`) and an audit row (`cold_archive_log`), and the trim job at 05:30 UTC refuses to delete anything that isn't accounted for in that audit table (F4-1, F4-3, F4-6). The pre-flight SQL pattern — a `WITH eligible_months` CTE per retention-listed table joined `LEFT JOIN cold_archive_log ON (table_name, partition_key)` — turns coverage into a single "are there any rows?" check; any partition with no audit row, or with `rows_archived < live_count`, blocks the entire DELETE and pages the operator via the existing Telegram relay (rc=10). Crucially, the predicates inside `eligible_months` are byte-identical to the per-table archive predicates documented in Stage 4 §4d, so a partition that the writer chose to archive is exactly the partition the trimmer requires coverage for — closing F4-3 (predicate divergence) and F4-6 (schema-time mismatch). The 3 h 30 m gap between 02:00 and 05:30 is intentional headroom: a silent 02 Z writer failure surfaces in `/opt/nt-v3/logs/backups/cold-archive.log` and is independently alerted by the 04:00 backup-freshness-check, so by the time trim's pre-flight queries the audit table, any drift is already on a human's screen — and the trim still fail-closes regardless.

## Why two independent streams (pgBackRest vs CSV+zstd cold-archive)

The pgBackRest WAL stream and the nightly cold-archive writer both originate at the PG hot tier but they do **not** chain through each other. This is deliberate.

```text
                            ┌──────────────────────────┐
                            │   PG HOT TIER (primary)  │
                            └──────┬──────────────┬────┘
                                   │              │
                  WAL stream       │              │   nightly psql COPY
                  (continuous,     │              │   (read-only,
                   ms RPO)         │              │    repeatable-read,
                                   ▼              ▼    02:00 UTC)
                       ┌──────────────────┐  ┌──────────────────┐
                       │ pgBackRest       │  │ cold-archive.sh  │
                       │ (in postgres     │  │ (in scheduler    │
                       │  container)      │  │  container)      │
                       │                  │  │                  │
                       │ binary PG-format │  │ CSV + zstd       │
                       │ for FAST restore │  │ for FOREVER read │
                       └──────────────────┘  └──────────────────┘

  Two streams, two purposes, two failure domains. They are
  redundant fallbacks for each other, not a chain.
```

**Why not chain (PG → pgBackRest → CSV+zstd)?**

| Property | Independent (chosen) | Chained (rejected) |
| --- | --- | --- |
| Cold tier survives PG outage? | ✗ No (cron just re-runs next night) | ✓ Yes (reads from archive) |
| Cold tier survives pgBackRest corruption? | ✓ Yes — cold-archive writes from primary | ✗ No — chained dependency |
| Implementation complexity | Simple: psql COPY → zstd | Heavy: restore PG cluster from pgBackRest, replay WAL to PITR, query, drop cluster |
| Operational disk I/O | Two parallel writers | ~5× more I/O (re-reads pgBackRest archive every night) |
| Recovery if BOTH fail | Two independent paths — either can save data | Single dependency chain — both fail together |
| Read load on primary | Small (~1.5 GB scan once per night, MVCC-safe) | Zero on primary |

The architectural reasoning in one line: **pgBackRest's job is operational recovery (fast, binary, PG-bound). The CSV+zstd cold-archive's job is forever-readable analytics (open-format, tool-independent). They serve different failure modes — chaining them collapses two failure domains into one.**

This property is what makes the [Tradeoffs](#tradeoffs-and-open-considerations) statement true:

> Worst case: lose pgBackRest archive, you still have CSV+zstd snapshots and can rebuild with up to ~24 h of recent data missing.

That sentence only holds if the cold-archive does **not** depend on pgBackRest.

**When chaining would be the right call** (none currently apply to NT-V3):

- Primary too busy to accept a nightly SELECT scan (our DB is ~1.5 GB after retention)
- Need PITR-consistent snapshots at arbitrary times (monthly partitions at 02:00 UTC is sufficient)
- Need cold-archive to keep producing while primary is down for hours (primary outage > 24 h is a much bigger problem than a missed nightly cold-archive)
- Compliance requires the cold tier to come from an immutable archive (not applicable)

If any of these change, the middle-ground option is a streaming read-replica that `cold-archive.sh` queries instead of the primary — avoids primary read load without chaining through the binary archive. Out of scope today.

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

### Stage 6 drill results — first run 2026-05-02

All 5 drills exercised end-to-end against the live `nt-v3-postgres` cluster + cold-archive (no production downtime). Drills 1+2 used scratch path `/tmp/drill[12]-$(date +%s)` so the live cluster was never touched.

| Drill | Date (UTC) | Time | Pass/Fail | Result |
| --- | --- | --- | --- | --- |
| 1 — primary corruption → pgBackRest restore (scratch cluster) | 2026-05-02 12:58 | **58 s** | ✅ PASS | 15,369,020 candles restored from latest full backup; live count 15,373,220 (delta 4,200 = fresh inserts during restore window — expected) |
| 2 — `docker compose down -v` recovery (scratch project) | 2026-05-02 13:00 | **57 s** | ✅ PASS | Same restore flow on simulated post-`down -v` empty pgdata; same 15,369,020 candle count |
| 3 — read 6-month-old candles directly from cold archive (no PG) | 2026-05-02 12:25 | **0.50 s** | ✅ PASS | candles 2025-01 partition (286,194 rows) decompressed via `zstd -dc \| python csv.DictReader`; row count + bytes match `cold_archive_log` exactly |
| 4 — load 1 month from cold archive into staging table | 2026-05-02 12:31 | **2.3 s** | ✅ PASS | candles 2025-08 (403,722 rows) restored via `cold-restore.sh --insert-into candles_drill_staging --force`; SHA verified; restored count = audit-log expected exactly |
| 5 — schema-drift detection (ALTER TABLE → re-archive → revert) | 2026-05-02 12:31 | **2 s** | ✅ PASS | `ALTER TABLE funding_rates ADD COLUMN drill_test_col_*` → P-7 force re-archive → `archive_version` 1→2, sidecar captured new column → `DROP COLUMN` → next-partition sidecar excludes column → live PG schema unmodified |

All 5 drills well within their SLAs (drill 1 SLA < 5 min; drill 2 < 10 min; drill 3 < 30 s; drill 4 < 2 min; drill 5 < 1 min).

**Drill 1+2 spec-gap fix** (caught at execute-time, will land in next PLAN edit): pgBackRest's auto-generated `postgresql.auto.conf` carries `restore_command = 'pgbackrest --pg1-path=/restore-target ...'` — but `/restore-target` is the PATH USED INSIDE the pgbackrest-restore container, not the runtime path. PG's startup recovery then calls that command, pgbackrest-archive-get tries to `chdir /restore-target`, fails. Fix: post-restore, sed `postgresql.auto.conf` to set `restore_command = 'pgbackrest --pg1-path=/var/lib/postgresql/data/pgdata --stanza=nt-v3 archive-get %f "%p"'` AND clear `archive_command = ''`. Bind-mount the live pgBackRest repo + config into the scratch container so the corrected restore_command can fetch WAL during recovery. Also: use `--type=immediate` so pgbackrest only restores up to the consistency point of the latest full backup (no need for diff/WAL replay through the entire chain).

**Deployment-specific observation (Drill 2)**: the live `nt-v3-postgres` service uses ONLY host bind-mounts (no Docker volumes), so `docker compose down -v` is effectively a no-op for data persistence on this deployment. The drill confirms the recovery flow works on a **simulated** post-`down -v` empty pgdata. If a future architecture change introduces named Docker volumes, the drill becomes more meaningful.

## Disk budget

| Component | Size |
| --- | --- |
| Hot PG (after retention) | ~1.5 GB |
| pgBackRest archive (rolling) | ~3 GB |
| Cold CSV+zstd archive (forever-grow) | ~5 GB |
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
- (Layer 3, v3) `scripts/cold-archive.sh` (CSV+zstd writer using psql `COPY`;
  invoked from the existing `nt-v3-backup-scheduler` container at 02:00 UTC daily;
  supports `--backfill` mode for first-run + on-demand backfill)
- (Layer 3, v3) `scripts/cold-restore.sh` (on-demand PG ← CSV+zstd; uses
  psql `COPY FROM` + `_schema.json` sidecar for lossless type recovery)
- (Layer 3, v3) `postgres/init/31_cold_archive_log.sql` — audit table with
  `(table_name, partition_key)` UNIQUE, plus `rows_archived` /
  `csv_zst_bytes` / `csv_zst_sha256` / `predicate_used` /
  `archived_at` / `archive_version` columns for verify-before-destroy
  alignment + capacity tracking + drift detection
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
2. **pgBackRest archive is binary (PG-format).** Counter-balanced by CSV+zstd cold tier in open format. Worst case: lose pgBackRest archive, you still have CSV+zstd snapshots and can rebuild with up to ~24 h of recent data missing.
3. **Two systems to monitor.** Both have built-in introspection (`pgbackrest info`, manifest log).
4. **Same-disk protection only by default.** For physical disk failure, `pgbackrest` archive should be rsynced to a second disk. Optional, configurable.
5. **Schema lives in `postgres/init/*.sql`** — must stay accurate. Weekly automated `pg_dump --schema-only > schema-snapshot.sql` with diff against `init/` catches drift.

## References

- pgBackRest documentation: <https://pgbackrest.org/user-guide.html>
- PostgreSQL `COPY ... TO STDOUT` reference: <https://www.postgresql.org/docs/16/sql-copy.html>
- zstd reference: <https://github.com/facebook/zstd>
- Earlier session notes: see [SESSION_STATE.md](SESSION_STATE.md)
