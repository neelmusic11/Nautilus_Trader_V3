# NT-V3 Storage Tiering Architecture

_Status: design approved 2026-04-30 — implementation in progress (see [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md))_

## Three requirements this design satisfies

1. **Long-term backup of all historical data** — must be readable forever, by any tool, with no dependency on a specific database engine.
2. **Live data redundancy** for crashes / Docker shutdown — recovery point objective measured in milliseconds, not minutes.
3. **Local disk-based storage separate from Docker** — if `docker compose down -v` runs, or Docker is uninstalled entirely, the backup must still be readable on the host.

## Why other options were rejected

| Option | Long-term | Live redundancy | Outside Docker | Verdict |
| --- | --- | --- | --- | --- |
| pg_dump only (current) | hourly granularity | ~1 h RPO | ✅ files on host | redundant copies, ~16 GB waste, no live mirror |
| pgBackRest only | PG-format (locked) | ✅ ms RPO | ✅ host process | strong but archive only readable with PG installed |
| TimescaleDB compression only | inside PG only | ❌ same DB | ❌ Docker only | data trapped in PG binary format |
| ZFS snapshots only | needs ZFS to read | snapshot interval | ⚠️ ZFS dependency | strong but requires re-formatting host filesystem |
| Custom Parquet + Docker replica | ✅ open format | ⚠️ if replica in Docker dies with daemon | ⚠️ replica is in Docker | ~600 lines custom code, fragile |

The chosen design is two layers, each running as a host process, each best-in-class for its specific job.

## Architecture

```text
┌────────────────────────────────────────────────────────────────────┐
│  HOST MACHINE                                                      │
│                                                                    │
│  ┌─────────────────┐                                               │
│  │   DOCKER        │                                               │
│  │  ┌───────────┐  │                                               │
│  │  │ Postgres  │──┼────► WAL stream ────►  ┌───────────────────┐  │
│  │  │ (primary) │  │      (real-time)       │  pgBackRest       │  │
│  │  │ port 5432 │  │                        │  (host process,   │  │
│  │  └───────────┘  │                        │   systemd unit)   │  │
│  └─────────────────┘                        │                   │  │
│           │                                 │  archive on host: │  │
│           │ pg_basebackup                   │  /var/backup/pg/  │  │
│           └─────► (weekly) ─────────────────┤   ├ base/         │  │
│                                             │   └ wal/          │  │
│                                             └───────────────────┘  │
│                                                                    │
│           │ nightly Parquet writer                                 │
│           │ (host cron, no Docker)                                 │
│           └─────────────────────────────────► ┌──────────────────┐ │
│                                               │ Cold archive     │ │
│                                               │ ${COLD_PATH}/    │ │
│                                               │ • monthly        │ │
│                                               │   Parquet        │ │
│                                               │ • ZSTD           │ │
│                                               │ • append-only    │ │
│                                               │ • readable by    │ │
│                                               │   any tool       │ │
│                                               └──────────────────┘ │
└────────────────────────────────────────────────────────────────────┘
```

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

Trim job runs nightly at 03:30 host-local, after the cold-archive write has verified its Parquet output.

### Layer 2 — pgBackRest on host (live redundancy)

- Installed as a host package: `apt install pgbackrest`.
- Streams WAL **continuously** from Docker'd PG via TCP — RPO ≈ milliseconds.
- Weekly full base backup, daily incrementals.
- Archive lives at `/var/backup/pg/` (host directory, **not** a Docker bind-mount).
- `systemd` unit keeps the WAL stream running independently of Docker.
- Restore = `pgbackrest restore` (one command rebuilds a PG data dir).

If Docker is uninstalled, pgBackRest archive is still on host and recoverable by installing PG natively or in a fresh container.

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

- `scripts/pg-backup.sh` (replaced by pgBackRest)
- `scripts/install-backup-cron.sh` pg_dump cron lines
- `data/postgres-backups/` directory
- `data/postgres-wal/` directory (WAL archive — disabled per Option A)
- `archive_mode=on` and friends in `docker-compose.yml`

## What is added

- `scripts/cold-archive.sh` (Parquet writer, host cron)
- `scripts/cold-restore.sh` (on-demand PG ← Parquet)
- `scripts/install-pgbackrest.sh` (one-shot host install + config)
- `/etc/pgbackrest/pgbackrest.conf` (host config)
- `/etc/systemd/system/pgbackrest-archive.service` (WAL streamer unit)
- `postgres/init/30_pgbackrest.sql` (replication user, WAL settings)
- `postgres/init/31_cold_archive_log.sql` (audit/manifest table)
- `.env` key `NT_V3_COLD_ARCHIVE_PATH`
- `scripts/start.sh` cold-archive path prompt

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
