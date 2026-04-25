# Schema rollback scripts

Each `NN_<name>.rollback.sql` reverts the corresponding
`postgres/init/NN_<name>.sql` forward migration.

## When to use

- Recovering a broken local dev DB without rebuilding the volume
- Backing out a single migration during testing
- Producing a clean reference of "what does this migration touch"

**Not a substitute for backups** — rollbacks DROP tables and columns. If
the DB has live data, run `./scripts/backup.sh` first, then either restore
from backup or apply the rollback selectively.

## Order

Rollbacks run in **reverse numeric order** (27 first, then 26, …, 01).
The forward init order is the dependency chain; the reverse is its inverse.

```bash
# Apply all rollbacks (DESTRUCTIVE — destroys all data)
for f in $(ls -r postgres/rollback/*.sql); do
  echo "→ $f"
  docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading -v ON_ERROR_STOP=1 < "$f"
done

# Apply a single rollback
docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
  -v ON_ERROR_STOP=1 < postgres/rollback/27_manager_tables.rollback.sql
```

## Idempotency

Every rollback uses `DROP ... IF EXISTS` and `ALTER TABLE ... DROP COLUMN
IF EXISTS`, so running the same rollback twice is a no-op. Permission
rollbacks check for the role in a `DO $$...$$` block so they survive a
missing `strategy_user`.

## What is NOT rolled back

- Data in `candles` / `funding_rates` / `market_caps` etc. is destroyed
  alongside the table drop. There is no row-level rollback — that's what
  `pg_restore` from a backup is for.
- TimescaleDB hypertable definitions (V2 only) — V3 uses plain tables
  with BRIN indexes; not applicable.
