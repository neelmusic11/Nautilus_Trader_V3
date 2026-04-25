# V2 → V3 Schema & Data Migration

**Status:** Research Complete (2026-04-25)  
**Recommendation:** Proceed with cutover (low risk, high confidence)

---

## Documents in This Directory

### 1. **EXEC_SUMMARY.md** (4.5 KB, 5 min read)
**START HERE.** Executive summary for decision-makers:
- Key findings (schema safe, 26/27 files identical)
- Live data inventory (25.7M rows)
- Cutover timeline (90–160 min downtime)
- Rollback plan (5 min to revert)
- Verification checklist

### 2. **schema_audit/schema_and_data_migration.md** (42 KB, 30 min read)
**DETAILED TECHNICAL PLAN.** Complete migration strategy:
- Section 1: Schema file inventory (all 27 files)
- Section 2: Per-table column diffs
- Section 3: V3-only table additions (27_manager_tables.sql)
- Section 4: TimescaleDB → BRIN conversion (critical difference)
- Section 5: Live data inventory (row counts, date ranges)
- Section 6: Migration classification (IDENTICAL vs TIMESCALEDB vs V3_ONLY)
- Section 7: Step-by-step cutover procedure (10 phases)
- Section 8: Verification queries (post-migration)
- Section 9: Rollback plan (with trigger criteria)
- Section 10: Estimated downtime
- Section 11: Risk analysis & mitigation
- Section 12: Post-migration support

### 3. **schema_audit/MIGRATION_SQL_COMMANDS.sql** (8.1 KB)
**EXECUTABLE REFERENCE.** Copy-paste SQL commands organized by phase:
- Pre-migration verification (V2: row counts, date ranges, orphan checks)
- Post-migration verification (V3: counts, dates, indexes, permissions)
- Index rebuild (if needed)
- Performance testing (EXPLAIN ANALYZE on key queries)
- Rollback helpers (connection termination, hypertable status)

---

## Quick Navigation

### If you have 5 minutes:
Read **EXEC_SUMMARY.md** — decision-ready summary with timeline and rollback plan.

### If you have 30 minutes:
Read **EXEC_SUMMARY.md** + **schema_audit/schema_and_data_migration.md** sections 1–6 (inventory, diffs, V3-only, TimescaleDB).

### If you have 90 minutes:
Read **FULL schema_and_data_migration.md** — all sections, end-to-end procedure.

### For cutover execution:
1. Use **schema_audit/MIGRATION_SQL_COMMANDS.sql** for pre/post-migration checks
2. Follow **Section 7 (Cutover Procedure)** in schema_and_data_migration.md for step-by-step
3. Keep **Section 9 (Rollback Plan)** nearby in case needed

---

## Key Facts

| Aspect | Status |
|--------|--------|
| **Schema compatibility** | ✓ 26/27 files identical; no breaking changes |
| **Data size** | 25.7M rows (mostly time-series); all compatible |
| **Container migration** | TimescaleDB 16 (V2) → Alpine postgres:16 (V3) |
| **Index strategy change** | Hypertables → BRIN (no data loss; index-only) |
| **Downtime required** | 90–160 min (strategies offline) |
| **Recovery time** | ~100 min to return to normal trading |
| **Risk level** | LOW — direct data copy, no transformations |
| **Rollback time** | <5 min to revert to V2 if needed |

---

## Pre-Cutover Checklist

- [ ] Both containers running (V2: port 5432, V3: port 5433)
- [ ] V3 schema initialized (files 01–27)
- [ ] Backups taken (V2 + V3 empty schema)
- [ ] All strategies stopped
- [ ] Read EXEC_SUMMARY.md + understand rollback criteria
- [ ] Verify pre-migration row counts (MIGRATION_SQL_COMMANDS.sql)

---

## Cutover Decision

**Proceed** if:
- Schema diff is acceptable (26/27 identical, 0 breaking changes)
- Downtime window is available (90–160 min)
- Rollback understood and V2 can stay running idle

**Defer** if:
- Additional V2 data changes needed before cutover
- Live trading cannot be paused (schedule for maintenance window)
- Performance comparison required (benchmark V3 BRIN indexes against V2 Timescale)

---

## Support & Escalation

For issues during cutover:
1. **Check Section 8 (Verification Queries)** — run post-migration checks
2. **Compare actual vs expected row counts** — if mismatch > 1%, escalate
3. **Review Section 11 (Risks & Mitigation)** — match symptom to risk table
4. **Execute Section 9 (Rollback Plan)** — revert to V2 if in doubt

---

## File Locations

```
/home/neelesh/NT-V3/MIGRATION/
├── README.md                                    (this file)
├── EXEC_SUMMARY.md                             (executive summary)
└── schema_audit/
    ├── schema_and_data_migration.md            (detailed plan, 1000+ lines)
    └── MIGRATION_SQL_COMMANDS.sql              (copy-paste commands)
```

---

**Prepared:** 2026-04-25 09:57 UTC  
**Data Source:** V2 live container (nautilus-postgres) @ 2026-04-25 09:00 UTC  
**Total Data:** 25.7M rows (7+ years of OHLCV, 39 live trades)

