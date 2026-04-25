# Migrating historical data from a V2 deployment to V3

Run this **once** if you are migrating an existing V2 deployment to V3 and
want V2's historical candles, funding rates, and market caps imported into
V3's PostgreSQL. **Skip this entirely if you are a fresh operator** — V3
starts empty and the `binance-data-updater` service backfills from the
venues directly.

## What gets migrated

| Table | Migrated | Notes |
|---|---|---|
| `candles` (all timeframes) | ✓ | TimescaleDB hypertable in V2, BRIN-indexed plain table in V3. Plain rows; no extension required on V3. |
| `candles_5m` | ✓ | |
| `funding_rates` | ✓ | |
| `market_caps` | ✓ | |
| `strategies` registry | ✗ | V2 strategy IDs would orphan in V3 — register strategies cleanly via your `strategies.d/` overlays. |
| `live_trades` / closed trades | ✗ | Belong to V2 strategy lifetimes; migrating them creates phantom trade history under V3 strategy IDs. |
| ML feature tables | ✗ | Re-derive in V3 from migrated candles. |

## How to run

```bash
# 1. Inspect what would migrate (zero writes)
./scripts/migrate-v2-data.sh --dry-run

# 2. Run the real migration (interactive confirmation per table)
./scripts/migrate-v2-data.sh

# Or non-interactive
./scripts/migrate-v2-data.sh --yes

# Run only specific tables
./scripts/migrate-v2-data.sh --table=market_caps --yes

# Override V2 connection (defaults shown)
V2_PG_CONTAINER=nautilus-postgres \
V2_PG_USER=nautilus_user \
V2_PG_DB=nautilus \
./scripts/migrate-v2-data.sh
```

## Safety properties

- **Idempotent** — every INSERT is wrapped in `ON CONFLICT DO NOTHING` via a
  temp staging table. Re-run as many times as you like; existing rows are skipped.
- **Watermark-based** — by default each table only pulls V2 rows newer than
  V3's current `MAX(ts)` (or `MAX(date)` for `market_caps`). Override with
  `--since=ISO_TIMESTAMP` if you need to backfill older history.
- **No writes during dry-run** — `--dry-run` only reports counts.
- **Per-table confirmation** — without `--yes`, each table prompts before writing.

## Rollback

`scripts/migrate-v2-data.sh` only inserts rows. To revert a migration:

```sql
-- inside V3 postgres
DELETE FROM market_caps WHERE date >= '<your migration cutoff>';
```

PostgreSQL's MVCC means active queries during migration see consistent
snapshots; your strategies are not affected by row inserts in tables they
read for reference data only.

## After the migration

V3's `binance-data-updater` continues to keep market data fresh going
forward. You should never need to run `migrate-v2-data.sh` more than once
unless you want to backfill an older range with `--since=...`.

When you're satisfied that V3 is the source of truth (typically after a
72-hour soak), follow [DEPLOYMENT.md](DEPLOYMENT.md) to decommission the
V2 stack.
