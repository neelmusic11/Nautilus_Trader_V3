# V2 → V3 Migration: Executive Summary

**Date:** 2026-04-25  
**Status:** Research Complete — Ready for Cutover Planning  
**Downtime Required:** 90–160 minutes (1.5–2.7 hours)

---

## Key Findings

### Schema Status: Safe to Migrate ✓
- **26/27 schema files identical** between V2 and V3
- **0 breaking changes** in shared tables (01–26)
- **All live data compatible** with V3 schema
- **1 new file in V3** (27_manager_tables.sql): 9 tables for NUI manager layer — no V2 data to migrate

### Critical Difference: TimescaleDB → Standard PostgreSQL
- **V2:** Uses `timescale/timescaledb:latest-pg16` with hypertables (candles, candles_5m, funding_rates)
- **V3:** Uses `postgres:16-alpine` with standard tables + BRIN indexes
- **Migration:** Data exports as plain rows; rebuild BRIN indexes on V3 — **no data loss**
- **Performance:** BRIN indexes are more efficient for large append-only time-series (15M+ candles rows)

### Live Data Inventory (2026-04-25)

| Table | Row Count | Migrate |
|-------|-----------|---------|
| **candles** | 15,141,007 | ✓ YES (7 years: 2019–2026) |
| **candles_5m** | 8,354,764 | ✓ YES (13 months: Mar 2025–Apr 2026) |
| **funding_rates** | 2,139,024 | ✓ YES (6 years: 2020–2026) |
| **market_caps** | 163,128 | ✓ YES |
| **live_trades** | 39 | ✓ YES (9 days of recent trading) |
| **reconciliation_log** | 16,213 | ✓ YES (6 days: Apr 19–25) |
| **Other transactional** | ~50k rows total | ✓ YES |
| **TOTAL** | ~25.7 million | ✓ All safe |

### Migration Strategy: Low-Risk Direct Copy

| Table Class | Count | Method | Risk |
|-------------|-------|--------|------|
| **IDENTICAL_SCHEMA** | 41 | `pg_dump --data-only` + restore | NONE |
| **TIMESCALEDB** | 3 | Export + BRIN index rebuild | LOW (index-only) |
| **PERMISSIONS** | — | Apply 02_permissions.sql | NONE |
| **V3_ONLY** | 9 | Create at startup (no V2 data) | NONE |

---

## Cutover Timeline

### Prerequisites
1. Both containers running (V2 on port 5432, V3 on port 5433)
2. V3 schema initialized (files 01–27)
3. Backups taken (V2 + V3 empty schema)
4. All strategies stopped
5. **Total prep: ~30 minutes**

### Cutover Steps (Parallelized)
| Phase | Duration | Notes |
|-------|----------|-------|
| Stop strategies | 5 min | Quiesce |
| Export 44 tables (parallel) | 20 min | All `.sql` files written |
| Load tables (parallel) | 60 min | 25M rows @ ~400k/sec |
| Rebuild BRIN indexes | 10 min | Incremental |
| Verify + analyze | 15 min | Row counts, date ranges, spot checks |
| **Total cutover** | **~90 min** | Strategies offline |
| Strategy restart + warmup | 10 min | Ramping start |
| **Full recovery** | **~100 min (1h 40m)** | Return to normal trading |

### Extended Window (Sequential Approach)
If parallel not feasible, sequential: ~145–160 minutes

---

## Verification Checklist

Post-migration, confirm:
- [ ] Row counts match V2 (within ±5 rows for concurrent activity)
- [ ] Date ranges identical: candles (2019–2026), funding_rates (2020–2026), etc.
- [ ] BRIN indexes exist on time-series tables
- [ ] permissions on strategy_user are correct (SELECT, INSERT, UPDATE; no DELETE on audit tables)
- [ ] 39 live_trades rows present with correct entry/exit dates
- [ ] spot-check: 3 random candles rows match V2 (symbol, venue, timeframe, ts, OHLCV values)
- [ ] Strategies connect to V3 without errors (check logs)
- [ ] Reconciliation detects no state mismatches post-cutover

---

## Rollback Plan

If V3 fails, revert to V2 in **<5 minutes**:
1. Stop V3 strategies
2. Kill V3 PG connections
3. Start V2 strategies (already running, idle)
4. Update connection strings back to V2 (5432)
5. Resume trading on V2

**Trigger rollback if:**
- Row count mismatch > 1%
- Date ranges don't match
- Strategies fail to connect within 2 min
- Any data corruption detected

---

## Detailed Documentation

Full migration plan (1000+ lines, all procedures, SQL commands, risk analysis) is at:
```
/home/neelesh/NT-V3/MIGRATION/schema_audit/schema_and_data_migration.md
```

---

## Recommendation

**Proceed with cutover.** Schema is safe, data is complete, and migration procedure is low-risk. Recommend parallelized approach to minimize downtime (90 min vs 145 min).

**Optimal timing:** Schedule during low-activity market window (e.g., weekend morning UTC, or post-market).

---

**Prepared:** 2026-04-25 09:56 UTC  
**Source:** V2 live container (nautilus-postgres, ~25.7M rows)  
**Target:** V3 empty schema (nt-v3-postgres, postgres:16-alpine)  

