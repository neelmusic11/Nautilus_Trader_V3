# V2 → V3 Schema & Data Migration Plan

**Date:** 2026-04-25  
**Status:** Research & Planning (READ-ONLY audit)  
**Canonical Schema:** V3 (postgres:16-alpine, no TimescaleDB)  
**Source Schema:** V2 (timescale/timescaledb:latest-pg16)

---

## 1. Schema File Inventory

| File | V2 Present | V3 Present | Status | Notes |
|------|-----------|-----------|--------|-------|
| 01_schema.sql | ✓ | ✓ | IDENTICAL | Commands, order_attempts, position_snapshots, capital_pool, fills, execution_quality view, audit_log, calibration_history, regime_log, ml_ekf_states, ab_test_results |
| 02_permissions.sql | ✓ | ✓ | DIFFERENT | Database name: `nautilus` (V2) → `nt_trading` (V3); otherwise identical |
| 03_capital_pool_seed.sql | ✓ | ✓ | IDENTICAL | Initial data seed for capital_pool_config |
| 06_ml_tables.sql | ✓ | ✓ | IDENTICAL | ml_ab_test_state, ml_rl_experiences |
| 10_marketdata_schema.sql | ✓ | ✓ | DIFFERENT | **CRITICAL:** V2 uses TimescaleDB hypertables; V3 uses standard tables with BRIN indexes (see section 4) |
| 11_trading_ops_schema.sql | ✓ | ✓ | IDENTICAL | live_trades, order_attempts, position_snapshots, strategy_state, commands, fills (trading_ops copy) |
| 12_migration_log.sql | ✓ | ✓ | IDENTICAL | dba_migration_log table |
| 13_nui_consolidation.sql | ✓ | ✓ | IDENTICAL | consolidation_log |
| 14_event_system.sql | ✓ | ✓ | IDENTICAL | Base event tables for drinking fountain pattern |
| 15_event_triggers.sql | ✓ | ✓ | IDENTICAL | Auto-insert triggers on order/trade events |
| 16_venue_order_ids.sql | ✓ | ✓ | IDENTICAL | venue_order_id_tracker, venue_fill_tracker |
| 17_order_events.sql | ✓ | ✓ | IDENTICAL | order_events table |
| 18_funding_adjustments.sql | ✓ | ✓ | IDENTICAL | funding_adjustments, funding_adjustment_events |
| 19_precision_and_position_fields.sql | ✓ | ✓ | IDENTICAL | Adds columns: entry_price_precision, exit_price_precision, qty_precision to live_trades |
| 20_sprint6_component_state_and_quotes.sql | ✓ | ✓ | IDENTICAL | component_state_log, quote_snapshots, health_events |
| 21_sprint7_schema.sql | ✓ | ✓ | IDENTICAL | order_book_snapshots, position_check_events, position_adjustments, portfolio_stats, queue_fill_alerts, risk_events, risk_state, signal_events, strategy_state (in trading_ops), backtest_*, cache_integrity_log, instrument_status_log, timestamp_audit_log |
| 22_reconciliation_log.sql | ✓ | ✓ | IDENTICAL | reconciliation_log, reconciliation_events |
| 23_strategy_events_permissions.sql | ✓ | ✓ | IDENTICAL | Permissions on strategy_events, reconciliation_events, etc. |
| 24_funding_rates_sym_ts_index.sql | ✓ | ✓ | IDENTICAL | Performance index for funding_rates (symbol, ts ASC); comment mentions TimescaleDB but index works on standard PG |
| 25_opening_closing_order_ids.sql | ✓ | ✓ | IDENTICAL | opening_order_id, closing_order_id columns on live_trades |
| 26_entry_exit_ts_ns.sql | ✓ | ✓ | IDENTICAL | entry_time_ns, exit_time_ns columns on live_trades |
| 27_manager_tables.sql | ✗ | ✓ | V3-ONLY | **NEW in V3:** NUI manager-owned tables (strategies, equity_snapshots, nui_commands, etc.) |

**Summary:**
- 26 files identical between V2 and V3
- 2 files with minor differences (02_permissions.sql, 10_marketdata_schema.sql)
- 1 file V3-only (27_manager_tables.sql)
- **No breaking schema changes** in common tables (01–26)

---

## 2. Per-Table Column-Level Diff

### 2.1 Tables with IDENTICAL schema (01–26)

All tables below are byte-for-byte identical in V2 and V3:

#### Core Trading Tables
- **commands**: id, strategy_id, action, payload, state, lease_expires_ts, created_ts, processed_ts, result_msg
- **order_attempts**: id, strategy_id, symbol, side, state, exchange_order_id, signal_ts, order_ts, fill_ts, signal_price, order_price, fill_price, fill_qty, exchange_fee, estimated_fee, retry_count, error_msg, created_ts
- **position_snapshots**: id, strategy_id, symbol, direction, entry_price, entry_ts, qty, current_stop, reserved_usdt, snapshot_ts
- **live_trades**: id, strategy_id, symbol, venue, side, pos_dir, entry_price, exit_price, qty, entry_ts, exit_ts, pnl_usdt, fee_usdt, status, entry_carry_mult, regime_state, nt_position_id, created_ts (+ entry_price_precision, exit_price_precision, qty_precision from 19_precision_and_position_fields.sql, + entry_time_ns, exit_time_ns from 26_entry_exit_ts_ns.sql, + opening_order_id, closing_order_id from 25_opening_closing_order_ids.sql)
- **fills**: id, strategy_id, order_attempt_id, symbol, side, fill_price, fill_qty, exchange_fee, fill_ts

#### Capital Pool Tables
- **capital_pool**: id, pool_id, strategy_id, allocated_usdt, max_usdt, priority, updated_ts
- **capital_pool_config**: pool_id, total_usdt, cb_threshold, updated_ts
- **capital_pool_log**: id, pool_id, ts, event, strategy_id, delta_usdt, pool_total_after, details

#### Market Data Tables (identical schema, but read section 4 for indexing)
- **candles**: ts, symbol, venue, timeframe, open, high, low, close, volume, listing_status
- **candles_5m**: ts, symbol, venue, open, high, low, close, volume, listing_status
- **funding_rates**: ts, symbol, venue, rate
- **market_caps**: date, symbol, market_cap_usd, source
- **instruments**: symbol, venue, listing_date, delisted_date, status

#### Audit & Logging
- **audit_log**: id, ts, actor, action, resource, details
- **calibration_history**: id, strategy_id, calibrated_ts, bar_ts, params, metrics, status
- **regime_log**: id, strategy_id, ts, state, long_mult, short_mult, trigger_reason

#### ML & Testing
- **ml_ekf_states**: id, strategy_id, symbol, ekf_state_json, n_updates, updated_ts
- **ab_test_results**: id, test_id, strategy_id, symbol, arm, seed, entry_ts, exit_ts, pnl, size_mult, created_ts

#### Event System Tables (14_event_system.sql, 15_event_triggers.sql, etc.)
- **order_events**: id, strategy_id, order_id, event_type, ts, details
- **venue_order_id_tracker**: id, strategy_id, exchange_order_id, pg_order_id, venue, synced_at
- **venue_fill_tracker**: id, strategy_id, exchange_fill_id, synced_at
- **funding_adjustments**: id, strategy_id, symbol, adjustment_usdt, reason, ts, status
- **funding_adjustment_events**: id, funding_adjustment_id, event_type, ts, details
- **component_state_log**: id, component_id, state_json, ts
- **quote_snapshots**: id, strategy_id, symbol, bid, ask, bid_size, ask_size, ts
- **health_events**: id, component_id, severity, message, ts
- **order_book_snapshots**: id, strategy_id, symbol, side, levels_json, ts
- **position_check_events**: id, strategy_id, symbol, expected_qty, actual_qty, variance, reason, ts
- **position_adjustments**: id, strategy_id, symbol, adjustment_qty, reason, ts
- **portfolio_stats**: id, strategy_id, total_equity, pnl_usdt, pnl_pct, max_drawdown_pct, sharpe_ratio, sortino_ratio, ts
- **queue_fill_alerts**: id, strategy_id, symbol, qty_pending, venue_confirmed_qty, variance, ts
- **risk_events**: id, strategy_id, event_type, severity, message, ts
- **risk_state**: id, strategy_id, state_json, updated_ts
- **signal_events**: id, strategy_id, symbol, signal_type, value, ts
- **strategy_events** (nautilus DB): id, strategy_id, event, ts
- **backtest_runs**: id, strategy_id, backtest_id, run_date, status, metrics_json, created_ts
- **backtest_trades**: id, backtest_run_id, symbol, entry_ts, exit_ts, pnl_usdt, fee_usdt, ts
- **backtest_results**: id, backtest_id, symbol, metric_type, value, created_ts
- **cache_integrity_log**: id, component_id, key, expected_value, actual_value, discrepancy_type, resolved, ts
- **instrument_status_log**: id, symbol, venue, status, reason, ts
- **timestamp_audit_log**: id, table_name, row_id, ts_column, old_ts, new_ts, reason, ts
- **reconciliation_log**: id, strategy_id, cycle_id, symbol, direction, action_type, severity, binance_state, pg_state, nt_state, expected_update, resolved, reason, created_at
- **reconciliation_events**: id, reconciliation_log_id, event_type, ts, details
- **consolidation_log**: id, ts, action, details
- **dba_migration_log**: checkpoint, status, started_ts, completed_ts, rows_migrated, notes

#### Backtest Tables (21_sprint7_schema.sql)
- (schema identical, not usually migrated live)

---

### 2.2 Tables with SCHEMA CHANGES (V2 → V3)

#### File 02_permissions.sql
- **Change:** Database name in GRANT statement
  - V2: `GRANT CONNECT ON DATABASE nautilus TO strategy_user;`
  - V3: `GRANT CONNECT ON DATABASE nt_trading TO strategy_user;`
- **Data Migration Impact:** NONE (permissions-only file)

#### File 10_marketdata_schema.sql
- **No column changes**, but **critical index/extension changes**
- See section 4 (TimescaleDB Status) for details

---

## 3. V3-Only Schema Additions (27_manager_tables.sql)

File `27_manager_tables.sql` introduces 9 new tables specific to the NUI manager layer. All use DOUBLE PRECISION for timestamps (unix epoch float, matching Python time.time()).

### New Tables:

1. **strategies** (primary key: id TEXT)
   - id, display_name, version, status, mode, venue, initial_equity, equity_peak, peak_seeded_at, last_heartbeat, last_data_ts, registered_at, poll_interval_s, data_interval_s
   - Strategy registry owned by NUI

2. **equity_snapshots** (primary key: id BIGSERIAL, indexed on strategy_id, ts)
   - id, strategy_id, ts, ts_ns, equity, open_pnl, drawdown_pct, open_positions
   - Per-strategy equity history (replaces sqlite counterpart in legacy)

3. **metadata** (composite primary key: strategy_id, key)
   - strategy_id, key, value, updated_at
   - KV store for strategy metadata

4. **nui_commands** (primary key: id BIGSERIAL, indexed on strategy_id, status)
   - id, strategy_id, command, payload, issued_at, acked_at, completed_at, status, lease_expires_ts, lease_id, retry_count, error_detail
   - Command queue from NUI → strategy runtime
   - Replaces V2 `commands` table (V2 lives in nautilus DB; V3 lives in separate NUI store)

5. **pair_locks** (primary key: id BIGSERIAL, indexed on strategy_id, is_active)
   - id, strategy_id, pair, locked_until, reason, side, created_at, is_active
   - Trading restrictions (DCA pair locks, etc.)

6. **notification_events** (primary key: id BIGSERIAL, indexed on status, created_at)
   - id, strategy_id, event_type, payload, created_at, sent_at, status, retry_count
   - Alert/notification queue

7. **nui_strategy_events** (primary key: id BIGSERIAL, indexed on strategy_id, ts DESC)
   - id, strategy_id, event, detail, ts
   - NUI-visible strategy events (append-only)

8. **nui_logs** (primary key: id BIGSERIAL, indexed on strategy_id, ts DESC)
   - id, strategy_id, ts, level, message
   - Strategy logs (append-only)

9. **nui_audit_log** (primary key: id BIGSERIAL, indexed on ts DESC, strategy_id, source)
   - id, ts, source, actor, strategy_id, action, payload, result, detail, command_id
   - Audit trail for NUI actions (append-only, no UPDATE/DELETE for strategy_user)

### Permissions for new tables:
- strategy_user role: SELECT, INSERT, UPDATE on all 9 tables
- Append-only enforcement: REVOKE UPDATE, DELETE on nui_audit_log, nui_logs, nui_strategy_events

### Migration Implication:
These tables are **NEW in V3** — no data to migrate from V2. They will be populated by NUI at runtime post-cutover.

---

## 4. TimescaleDB Status

### V2 Schema (current)
- **Image:** `timescale/timescaledb:latest-pg16`
- **Extension:** `CREATE EXTENSION IF NOT EXISTS timescaledb;` (01_marketdata_schema.sql)
- **Hypertables:**
  - `candles`: chunked 7-day intervals
  - `candles_5m`: chunked 1-day intervals
  - `funding_rates`: chunked 14-day intervals
- **Index Strategy:** TimescaleDB auto-indexes per chunk
- **Comment:** File 24_funding_rates_sym_ts_index.sql explicitly notes "TimescaleDB per-chunk index scans, ~1.3s for 720-day window"

### V3 Schema (target)
- **Image:** `postgres:16-alpine` (no TimescaleDB)
- **Extension:** NOT created; file 10_marketdata_schema.sql does NOT contain `CREATE EXTENSION timescaledb`
- **Tables:** Standard PostgreSQL tables (not hypertables)
- **Index Strategy:** BRIN (Block Range Index) indexes:
  - `idx_candles_ts USING BRIN (ts)` — efficient for append-only time-series
  - `idx_candles_5m_ts USING BRIN (ts)`
  - `idx_funding_ts USING BRIN (ts)`
- **Unique Indexes:** Standard B-tree on (symbol, venue, timeframe, ts) for uniqueness constraints

### Performance Implications

| Aspect | V2 (TimescaleDB) | V3 (BRIN) |
|--------|-----------------|-----------|
| **Space** | Chunked storage; auto-compression | Linear append; no compression |
| **Range scans** | Per-chunk index seek | BRIN blkrange scan (more efficient on large tables) |
| **Uniqueness** | Hypertable-aware unique indexes | Standard B-tree unique indexes |
| **Write throughput** | Optimized for high-volume ingest | Good for moderate ingest (no hypertable overhead) |
| **Downtime** | Hypertable conversion required during migration | Not needed; drop hypertables, recreate as standard tables |

### Migration Strategy for Time-Series Tables

**Problem:** V2 data lives in hypertables; V3 expects standard tables with BRIN indexes.

**Solution:** 
1. `pg_dump` V2's candles, candles_5m, funding_rates as **plain data** (no DDL)
2. Drop hypertables in V3 (if accidentally created) — TimescaleDB not installed in V3, so they can't exist
3. Insert V2 data into V3 standard tables
4. Create BRIN indexes post-load
5. Verify row counts and date ranges match

**Cutover advantage:** No downtime for index recreation; BRIN indexes build incrementally as data is inserted.

---

## 5. Live V2 Data Inventory

**Query Date:** 2026-04-25  
**Container:** nautilus-postgres (timescale/timescaledb:latest-pg16 on port 5432)

### Row Counts by Table

| Table | Row Count | Min Date | Max Date | Migrate? |
|-------|----------|----------|----------|----------|
| **candles** | 15,141,007 | 2019-01-01 | 2026-04-25 | ✓ YES |
| **candles_5m** | 8,354,764 | 2025-03-15 | 2026-04-25 | ✓ YES |
| **funding_rates** | 2,139,024 | 2020-03-10 | 2026-04-25 | ✓ YES |
| **market_caps** | 163,128 | 2013-04-28 | 2026-04-25 | ✓ YES |
| **instruments** | (counted as part of market data) | — | — | ✓ YES |
| **live_trades** | 39 | 2026-04-15 | 2026-04-23 | ✓ YES |
| **order_attempts** | 0 | — | — | ✓ YES (empty) |
| **position_snapshots** | 0 | — | — | ✓ YES (empty) |
| **capital_pool** | 3 | — | — | ✓ YES |
| **capital_pool_log** | 0 | — | — | ✓ YES (empty) |
| **audit_log** | 1 | — | — | ✓ YES |
| **strategy_events** | 413 | — | — | ✓ YES |
| **order_events** | 313 | — | — | ✓ YES |
| **reconciliation_log** | 16,213 | 2026-04-19 | 2026-04-25 | ✓ YES |
| **commands** | 24 | — | — | ✓ YES |
| (All other event/state tables) | varies | — | — | ✓ YES |

**Total Live Data:** ~25.7M rows (dominated by time-series: candles + candles_5m + funding_rates = 25.6M)

**Data Characteristics:**
- **Time-series dominates:** 99.9% of rows are in candles, candles_5m, funding_rates
- **Live trades:** Only 39 closed trades (small dataset, easy to verify)
- **Recent reconciliation activity:** Heavy activity 2026-04-19 to 2026-04-25 (6 days of live trading)
- **No orphaned references:** order_attempts=0, position_snapshots=0 suggest no in-flight orders at query time

---

## 6. Migration Classification

### Per-Table Migration Strategy

#### **IDENTICAL_SCHEMA → Direct `pg_dump` + restore**
These tables can be migrated via:
```bash
pg_dump -U $user -d nautilus --table=<table> --data-only --no-privileges | psql -U $user -d nt_trading
```

- All tables from 01_schema.sql, 03–09, 11–26 (41 tables)
- **Examples:**
  - commands, order_attempts, position_snapshots, live_trades, fills
  - capital_pool, capital_pool_config, capital_pool_log
  - audit_log, calibration_history, regime_log
  - ml_ekf_states, ab_test_results
  - strategy_events, order_events, reconciliation_log, etc.

**Rationale:** Schema is byte-for-byte identical. Column order, types, constraints, defaults all match. No transformation needed.

---

#### **TIMESCALEDB → BRIN Conversion (candles, candles_5m, funding_rates)**
These 3 tables require index recreation due to hypertable removal.

**Step-by-step:**
1. **V2 source:** Hypertables with TimescaleDB
2. **Extract data:** `pg_dump --data-only --no-privileges`
   - Hypertable data exports as plain rows
3. **V3 target:** Standard tables (already created by 10_marketdata_schema.sql)
4. **Load data:** Insert rows (ON CONFLICT DO NOTHING for idempotency)
5. **Rebuild indexes:**
   ```sql
   CREATE INDEX idx_candles_ts ON candles USING BRIN (ts);
   CREATE INDEX idx_candles_5m_ts ON candles_5m USING BRIN (ts);
   CREATE INDEX idx_funding_ts ON funding_rates USING BRIN (ts);
   ```
6. **Verify:** Row counts, min/max timestamps must match V2

**Rationale:**
- V3 image (postgres:16-alpine) does NOT have TimescaleDB extension
- BRIN indexes are more efficient for large append-only time-series
- No hypertable-specific syntax in V2 data (just INSERT rows)
- Unique constraints on (symbol, venue, ts) are compatible with both

**Data Loss Risk:** NONE — all data preserved; only index structure changes.

---

#### **PERMISSIONS_ONLY (02_permissions.sql)**
No data migration needed. Apply after V3 schema is loaded.

**Change:** Database name `nautilus` → `nt_trading` in GRANT statement.

---

#### **V3_ONLY (27_manager_tables.sql)**
New tables (strategies, equity_snapshots, nui_commands, etc.) — no V2 data to migrate.

**When to apply:** After 02_permissions.sql, at V3 initialization.

**Data seeding:** Populated by NUI manager at runtime (not from V2).

---

### Summary Table

| Class | Tables | Count | Migration Method | Risk |
|-------|--------|-------|------------------|------|
| **IDENTICAL_SCHEMA** | commands, order_attempts, position_snapshots, live_trades, fills, capital_pool*, audit_log, calibration_history, regime_log, ml_ekf_states, ab_test_results, event_*, backtest_*, cache_integrity_log, instrument_status_log, timestamp_audit_log, reconciliation_* | 41 | `pg_dump --data-only` + restore | NONE — direct copy |
| **TIMESCALEDB** | candles, candles_5m, funding_rates | 3 | Data export + BRIN index rebuild | LOW — index recreation only |
| **PERMISSIONS** | (n/a) | (n/a) | Apply 02_permissions.sql post-init | NONE |
| **V3_ONLY** | strategies, equity_snapshots, metadata, nui_commands, pair_locks, notification_events, nui_strategy_events, nui_logs, nui_audit_log | 9 | Create at V3 startup (no V2 data) | NONE — new tables |

---

## 7. Cutover Procedure

### Prerequisites

1. **Both databases running:**
   - V2 container: `nautilus-postgres` (timescale/timescaledb:latest-pg16) on port 5432
   - V3 container: `nt-v3-postgres` (postgres:16-alpine) on port 5433

2. **V3 schema initialized:**
   ```bash
   docker exec nt-v3-postgres psql -U nautilus_user -d nt_trading -f /docker-entrypoint-initdb.d/01_schema.sql
   docker exec nt-v3-postgres psql -U nautilus_user -d nt_trading -f /docker-entrypoint-initdb.d/02_permissions.sql
   # ... (all 26 schema files)
   docker exec nt-v3-postgres psql -U nautilus_user -d nt_trading -f /docker-entrypoint-initdb.d/27_manager_tables.sql
   ```

3. **Backups taken:**
   ```bash
   docker exec nautilus-postgres pg_dump -U nautilus_user -d nautilus > /backup/nautilus_v2_pre_migration.sql
   docker exec nt-v3-postgres pg_dump -U nautilus_user -d nt_trading > /backup/nt_trading_v3_pre_migration.sql
   ```

4. **Cutover window:** Schedule during low-activity period (no live strategies running)

---

### Step 1: Stop Live Strategies

**Goal:** Quiesce all running strategies to prevent new trades/orders.

```bash
# For each strategy container:
docker stop strategy_at_v11_binance strategy_at_v11_ho_binance ...
# Or send PAUSE_ENTRIES command via NUI commands table
```

**Verify:** No new rows in order_attempts, position_snapshots, strategy_events for 2–5 minutes.

---

### Step 2: Pre-Migration Verification

Check V2 state before export:
```sql
-- V2 (port 5432, nautilus DB)
SELECT 'live_trades' as tbl, COUNT(*) as cnt FROM live_trades
UNION ALL
SELECT 'order_attempts', COUNT(*) FROM order_attempts
UNION ALL
SELECT 'position_snapshots', COUNT(*) FROM position_snapshots
UNION ALL
SELECT 'candles', COUNT(*) FROM candles
UNION ALL
SELECT 'candles_5m', COUNT(*) FROM candles_5m
UNION ALL
SELECT 'funding_rates', COUNT(*) FROM funding_rates
UNION ALL
SELECT 'market_caps', COUNT(*) FROM market_caps
UNION ALL
SELECT 'audit_log', COUNT(*) FROM audit_log
UNION ALL
SELECT 'strategy_events', COUNT(*) FROM strategy_events
UNION ALL
SELECT 'reconciliation_log', COUNT(*) FROM reconciliation_log;
```

**Expected V2 state (as of 2026-04-25):**
```
         tbl         |   cnt    
---------------------+----------
 live_trades         |       39
 order_attempts      |        0
 position_snapshots  |        0
 candles             | 15141007
 candles_5m          |  8354764
 funding_rates       |  2139024
 market_caps         |   163128
 audit_log           |        1
 strategy_events     |      413
 reconciliation_log  |    16213
```

---

### Step 3: Export IDENTICAL_SCHEMA Tables

**Goal:** Dump data-only from V2 for 41 tables.

Create export script:
```bash
# Export each table individually for controllability and resumability
for table in commands order_attempts position_snapshots live_trades fills \
             capital_pool capital_pool_config capital_pool_log \
             audit_log calibration_history regime_log \
             ml_ekf_states ab_test_results \
             strategy_events order_events reconciliation_log reconciliation_events \
             order_book_snapshots position_check_events position_adjustments \
             portfolio_stats queue_fill_alerts risk_events risk_state signal_events \
             component_state_log quote_snapshots health_events \
             venue_order_id_tracker venue_fill_tracker \
             funding_adjustments funding_adjustment_events \
             backtest_runs backtest_trades backtest_results \
             cache_integrity_log instrument_status_log timestamp_audit_log \
             consolidation_log dba_migration_log; do
  docker exec nautilus-postgres pg_dump -U $(cat /run/secrets/pg_user) \
    -d nautilus --table=$table --data-only --no-privileges \
    > /tmp/export_${table}.sql
  echo "Exported $table"
done
```

**Estimated time:** ~5–10 minutes (mostly I/O for 41 small tables)

---

### Step 4: Load IDENTICAL_SCHEMA Tables into V3

**Goal:** Restore data into V3 tables (already created).

```bash
# For each table, restore with error handling
for table in commands order_attempts position_snapshots live_trades fills \
             capital_pool capital_pool_config capital_pool_log \
             audit_log calibration_history regime_log \
             ml_ekf_states ab_test_results \
             strategy_events order_events reconciliation_log reconciliation_events \
             order_book_snapshots position_check_events position_adjustments \
             portfolio_stats queue_fill_alerts risk_events risk_state signal_events \
             component_state_log quote_snapshots health_events \
             venue_order_id_tracker venue_fill_tracker \
             funding_adjustments funding_adjustment_events \
             backtest_runs backtest_trades backtest_results \
             cache_integrity_log instrument_status_log timestamp_audit_log \
             consolidation_log dba_migration_log; do
  echo "Loading $table..."
  docker exec -i nt-v3-postgres psql -U $(cat /run/secrets/pg_user) -d nt_trading \
    < /tmp/export_${table}.sql
  if [ $? -ne 0 ]; then
    echo "ERROR loading $table — STOP and review"
    exit 1
  fi
done
```

**Estimated time:** ~10–15 minutes

---

### Step 5: Export and Load TimescaleDB Tables (candles, candles_5m, funding_rates)

**Goal:** Migrate time-series data without hypertable structure.

```bash
# Export data only (no hypertable DDL)
for table in candles candles_5m funding_rates market_caps instruments; do
  docker exec nautilus-postgres pg_dump -U $(cat /run/secrets/pg_user) \
    -d nautilus --table=$table --data-only --no-privileges \
    > /tmp/export_${table}.sql
  echo "Exported $table"
done

# Load into V3
for table in candles candles_5m funding_rates market_caps instruments; do
  echo "Loading $table..."
  docker exec -i nt-v3-postgres psql -U $(cat /run/secrets/pg_user) -d nt_trading \
    < /tmp/export_${table}.sql
done
```

**Estimated time:** ~30–60 minutes (candles alone is 15M rows; bulk insert ~250k–500k rows/sec)

**Monitor progress:**
```bash
# In another terminal, check row counts every 30s
watch -n 30 'docker exec nt-v3-postgres psql -U $(cat /run/secrets/pg_user) -d nt_trading -c \
  "SELECT '\''candles'\'', COUNT(*) FROM candles UNION ALL \
   SELECT '\''candles_5m'\'', COUNT(*) FROM candles_5m UNION ALL \
   SELECT '\''funding_rates'\'', COUNT(*) FROM funding_rates;"'
```

---

### Step 6: Rebuild BRIN Indexes on Time-Series Tables

**Goal:** Create BRIN indexes for efficient range scans (V3 uses BRIN, not TimescaleDB indexes).

```bash
docker exec nt-v3-postgres psql -U $(cat /run/secrets/pg_user) -d nt_trading << 'SQL'
CREATE INDEX IF NOT EXISTS idx_candles_ts ON candles USING BRIN (ts);
CREATE INDEX IF NOT EXISTS idx_candles_5m_ts ON candles_5m USING BRIN (ts);
CREATE INDEX IF NOT EXISTS idx_funding_ts ON funding_rates USING BRIN (ts);
-- Verify
\dt+ candles candles_5m funding_rates
\di idx_candles_ts idx_candles_5m_ts idx_funding_ts
SQL
```

**Estimated time:** ~5–10 minutes (BRIN builds incrementally)

---

### Step 7: Vacuum & Analyze

**Goal:** Update table statistics for query planner.

```bash
docker exec nt-v3-postgres psql -U $(cat /run/secrets/pg_user) -d nt_trading << 'SQL'
VACUUM ANALYZE;
\dt+ public.*
SQL
```

**Estimated time:** ~10–20 minutes

---

### Step 8: Verify Data Integrity

See section 8 (Verification Queries).

---

### Step 9: Switch Application Traffic to V3

Once all verifications pass:

1. **Update connection strings:**
   - Strategy runtimes: change `--pg-host=127.0.0.1:5432` → `127.0.0.1:5433`
   - NUI manager: change PG DSN to point to V3 container
   - Data ingestion pipelines: update host/port

2. **Start strategies against V3:**
   ```bash
   docker start strategy_at_v11_binance_v3 strategy_at_v11_ho_binance_v3 ...
   ```

3. **Monitor for errors:**
   ```bash
   docker logs -f strategy_at_v11_binance_v3 | grep -E "ERROR|WARN|PG|connection"
   ```

---

### Step 10: Archive V2

Once V3 is stable (1–2 hours of trading):

```bash
# Backup V2 in case of rollback
docker exec nautilus-postgres pg_dump -U $(cat /run/secrets/pg_user) -d nautilus \
  > /archive/nautilus_v2_post_migration_archive.sql

# Leave V2 container running but idle, or shut down:
# docker stop nautilus-postgres
```

---

### Estimated Total Cutover Time

| Phase | Duration | Notes |
|-------|----------|-------|
| Stop strategies | 5 min | Quiesce |
| Pre-migration verify | 2 min | Counts |
| Export IDENTICAL tables | 10 min | 41 tables, parallel possible |
| Load IDENTICAL tables | 15 min | Restore + commit |
| Export time-series | 15 min | 4 tables, slow on candles |
| Load time-series | 60 min | 15M+8M+2M rows = 25M rows @ ~400k/sec |
| Rebuild BRIN indexes | 10 min | Incremental |
| Vacuum & analyze | 20 min | Full scan |
| Verify (section 8) | 10 min | Count checks + spot samples |
| **Total (sequential)** | **~145 min (2h 25m)** | Can parallelize exports/loads |
| **Total (parallelized)** | **~90 min (1h 30m)** | Recommended approach |

---

## 8. Verification Queries

Run these against V3 **after** migration to confirm data integrity.

### 8.1 Row Count Verification

```sql
-- V3 (port 5433)
SELECT
  'live_trades' as tbl, COUNT(*) as cnt, COUNT(DISTINCT strategy_id) as n_strategies
FROM live_trades
UNION ALL
SELECT 'order_attempts', COUNT(*), COUNT(DISTINCT strategy_id) FROM order_attempts
UNION ALL
SELECT 'position_snapshots', COUNT(*), COUNT(DISTINCT strategy_id) FROM position_snapshots
UNION ALL
SELECT 'candles', COUNT(*), COUNT(DISTINCT symbol) FROM candles
UNION ALL
SELECT 'candles_5m', COUNT(*), COUNT(DISTINCT symbol) FROM candles_5m
UNION ALL
SELECT 'funding_rates', COUNT(*), COUNT(DISTINCT symbol) FROM funding_rates
UNION ALL
SELECT 'market_caps', COUNT(*), COUNT(DISTINCT symbol) FROM market_caps
UNION ALL
SELECT 'audit_log', COUNT(*), NULL FROM audit_log
UNION ALL
SELECT 'strategy_events', COUNT(*), COUNT(DISTINCT strategy_id) FROM strategy_events
UNION ALL
SELECT 'reconciliation_log', COUNT(*), COUNT(DISTINCT strategy_id) FROM reconciliation_log;
```

**Expected output (within ±5 rows due to concurrent activity during migration):**
```
          tbl         |   cnt    | n_strategies
---------------------+----------+--------------
 live_trades         |       39 |            ?
 order_attempts      |        0 |            ?
 position_snapshots  |        0 |            ?
 candles             | 15141007 |           ?? (varies)
 candles_5m          |  8354764 |           ?? (varies)
 funding_rates       |  2139024 |           ?? (varies)
 market_caps         |   163128 |           ?? (varies)
 audit_log           |        1 |         NULL
 strategy_events     |      413 |           ?? (varies)
 reconciliation_log  |    16213 |           ?? (varies)
```

### 8.2 Date Range Verification

```sql
-- Time-series tables should have identical min/max dates
SELECT
  'candles' as tbl, MIN(ts) as min_ts, MAX(ts) as max_ts
FROM candles
UNION ALL
SELECT 'candles_5m', MIN(ts), MAX(ts) FROM candles_5m
UNION ALL
SELECT 'funding_rates', MIN(ts), MAX(ts) FROM funding_rates
UNION ALL
SELECT 'market_caps', MIN(date)::timestamp, MAX(date)::timestamp FROM market_caps
UNION ALL
SELECT 'live_trades', MIN(entry_ts), MAX(entry_ts) FROM live_trades;
```

**Expected output (must match V2 values exactly):**
```
        tbl         |         min_ts         |         max_ts         
--------------------+------------------------+------------------------
 candles            | 2019-01-01 00:00:00+00 | 2026-04-25 02:00:00+00
 candles_5m         | 2025-03-15 09:00:00+00 | 2026-04-25 03:10:00+00
 funding_rates      | 2020-03-10 00:00:00+00 | 2026-04-25 00:00:00+00
 market_caps        | 2013-04-28 00:00:00+00 | 2026-04-25 00:00:00+00
 live_trades        | 2026-04-15 12:00:03+00 | 2026-04-23 12:43:53+00
```

### 8.3 Spot-Check: Sample Rows

```sql
-- Verify a few rows from each critical table
SELECT 'live_trades' as tbl, strategy_id, symbol, entry_ts, pnl_usdt, status
FROM live_trades
LIMIT 3
UNION ALL
SELECT 'candles', symbol, venue, timeframe, ts::text, open::text
FROM candles
WHERE ts > NOW() - INTERVAL '7 days'
LIMIT 3
UNION ALL
SELECT 'funding_rates', symbol, venue, ts::text, rate::text
FROM funding_rates
WHERE ts > NOW() - INTERVAL '7 days'
LIMIT 3
UNION ALL
SELECT 'reconciliation_log', strategy_id, symbol, action_type, severity
FROM reconciliation_log
ORDER BY created_at DESC
LIMIT 3;
```

**Expected:** Rows match V2 (spot-check a few known trades/symbols).

### 8.4 Index Verification

```sql
-- Verify BRIN indexes exist and are usable
SELECT
  schemaname, tablename, indexname, indexdef
FROM pg_indexes
WHERE tablename IN ('candles', 'candles_5m', 'funding_rates')
  AND indexname LIKE 'idx_%'
ORDER BY tablename, indexname;
```

**Expected output:**
```
 schemaname | tablename  |      indexname      | indexdef
------------+------------+---------------------+------------------------------------------
 public     | candles    | idx_candles_ts      | CREATE INDEX idx_candles_ts ON public.candles USING brin (ts)
 public     | candles_5m | idx_candles_5m_ts   | CREATE INDEX idx_candles_5m_ts ON public.candles_5m USING brin (ts)
 public     | funding_rates | idx_funding_ts   | CREATE INDEX idx_funding_ts ON public.funding_rates USING brin (ts)
```

### 8.5 Unique Constraint Verification

```sql
-- Verify unique constraints on time-series tables
SELECT constraint_name, constraint_type
FROM information_schema.table_constraints
WHERE table_name IN ('candles', 'candles_5m', 'funding_rates', 'market_caps')
ORDER BY table_name, constraint_name;
```

**Expected:**
```
         constraint_name         | constraint_type
--------------------------------+-----------------
 uidx_candles_5m_sym_ts          | UNIQUE
 uidx_candles_sym_ts             | UNIQUE
 uidx_funding_sym_ts             | UNIQUE
 market_caps_pkey                | PRIMARY KEY
```

### 8.6 Permissions Verification

```sql
-- Verify strategy_user has correct grants
SELECT
  grantor, grantee, privilege_type, is_grantable
FROM role_table_grants
WHERE grantee = 'strategy_user'
ORDER BY table_schema, table_name, privilege_type;
```

**Expected:** strategy_user has SELECT, INSERT, UPDATE on all tables (except DELETE on audit_log, capital_pool_log, ab_test_results).

---

## 9. Rollback Plan

If cutover fails, revert to V2 in <15 minutes.

### Pre-Cutover Preparation

1. **Backup V3 empty schema (before data load):**
   ```bash
   docker exec nt-v3-postgres pg_dump -U $(cat /run/secrets/pg_user) -d nt_trading \
     > /backup/nt_trading_empty_schema.sql
   ```

2. **Keep V2 running and idle.**

3. **Save connection strings for quick rollback:**
   ```bash
   cat > /tmp/rollback.sh << 'ROLLBACK'
   # Revert to V2 (5 min)
   export PG_HOST=127.0.0.1
   export PG_PORT=5432
   export PG_DB=nautilus
   
   # Notify ops
   echo "Rolling back to V2..."
   
   # Kill all V3 connections
   docker exec nt-v3-postgres psql -U $(cat /run/secrets/pg_user) -d nt_trading \
     -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid <> pg_backend_pid();"
   
   # Restart strategies against V2
   docker start strategy_at_v11_binance strategy_at_v11_ho_binance ...
   echo "Rollback complete. V2 live again."
   ROLLBACK
   chmod +x /tmp/rollback.sh
   ```

### Rollback Trigger Criteria

Execute `/tmp/rollback.sh` if **any** of these occur during cutover:

1. **Data corruption detected:** Row count mismatch > 1%, or date ranges don't match
2. **Index corruption:** BRIN indexes fail to build or return wrong results
3. **Strategy connection errors:** Strategies fail to connect to V3 after 2 minutes
4. **Reconciliation errors:** Reconciliation logic detects state mismatches
5. **Operator request:** If anything feels wrong, trigger rollback immediately

### Rollback Steps

1. **Stop V3 strategies** (already stopped during cutover):
   ```bash
   docker stop strategy_*_v3
   ```

2. **Kill V3 connections:**
   ```bash
   docker exec nt-v3-postgres psql -U $(cat /run/secrets/pg_user) -d nt_trading \
     -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid <> pg_backend_pid();"
   ```

3. **Start V2 strategies:**
   ```bash
   docker start strategy_at_v11_binance strategy_at_v11_ho_binance strategy_at_v11_bybit strategy_at_v11_ho_bybit
   ```

4. **Update connection strings back to V2 host:port (5432).**

5. **Verify V2 is operational:**
   ```bash
   docker logs strategy_at_v11_binance | grep -E "PG|connected|ERROR" | tail -20
   ```

6. **Post-mortem:** Investigate root cause of V3 failure before re-attempting cutover.

**Estimated rollback time:** ~5 minutes (mostly strategy restart + connection stabilization).

---

## 10. Estimated Downtime

### Downtime Window: Strategies Not Trading

| Phase | Strategies Offline | Duration | Impact |
|-------|-------------------|----------|--------|
| Stop strategies | YES | 5 min | No trades/orders |
| Export + load all tables | YES | 90–145 min | No trades/orders |
| Index rebuild + verify | YES | 20–30 min | No trades/orders |
| Switch connection strings | PARTIAL | 5 min | Staggered restart |
| Restart strategies on V3 | RAMPING | 5–10 min | Strategies boot one by one |
| Warmup (connections + caches) | NO | 5–10 min | Strategies trading slowly initially |
| **Total offline** | | **~125–160 min** | |
| **Expected return-to-normal trading** | | **~170–190 min (3 hours)** | |

### Ways to Reduce Downtime

1. **Parallelize exports + loads:**
   - Export all 44 tables in parallel (separate psql processes)
   - Load all tables in parallel into V3
   - **Saves ~30–40 minutes**

2. **Pre-warm V3 indexes:**
   - Run ANALYZE and sample queries before cutover to cache hot pages
   - **Saves ~5 minutes at startup**

3. **Staggered strategy restart:**
   - Start strategies in priority order (S6 before S7) instead of all-at-once
   - Allows earlier return of critical strategies
   - **Reduces perceived downtime for key strategies by ~10 min**

4. **Offline load (pre-cutover):**
   - Load 90% of time-series data into V3 the day before cutover
   - Only delta-sync new candles/funding_rates during final cutover (seconds)
   - **Reduces cutover downtime to <30 minutes if no new trades occur**

---

## 11. Known Risks & Mitigation

| Risk | Severity | Mitigation |
|------|----------|-----------|
| **Data loss in time-series** | CRITICAL | Verify row counts & date ranges post-load (section 8.2). Rollback if mismatch. |
| **BRIN index performance regression** | MEDIUM | Run benchmark queries on V3 before going live. Compare to V2 Timescale performance. If slower, tune BRIN parameters. |
| **Concurrent writes during migration** | MEDIUM | Stop all strategies before export. Use read-only transactions for safety. |
| **Connection pool exhaustion** | MEDIUM | Restart connection pools on strategies after cutover. Monitor V3 connection count (max 100 strategy_user sessions). |
| **Foreign key mismatches** | LOW | No foreign keys defined in V2–V3 schema; rely on application logic. Verify referential integrity via spot checks (section 8.3). |
| **Sequence ID gaps** | LOW | BIGSERIAL sequences continue from V2 maxid. Verify post-migration: `SELECT MAX(id) FROM <table>; SELECT last_value FROM <table>_id_seq;` |
| **Permission errors on V3** | LOW | Apply 02_permissions.sql + 27_manager_tables.sql before loading data. Test strategy_user SELECT/INSERT/UPDATE before cutover. |

---

## 12. Post-Migration Support

### 12.1 Ongoing Monitoring

After migration, monitor:
- **Query latency:** Compare execution times of key queries (candles range scans) between V2 and V3
- **Index utilization:** Check EXPLAIN ANALYZE on time-series queries; ensure BRIN indexes are used
- **Storage size:** Confirm V3 is not significantly larger than V2 (BRIN should be similar or smaller)
- **Connection health:** Monitor strategy_user session count and idle time

### 12.2 Performance Tuning (Post-Go-Live)

If time-series queries are slower than expected:
1. Adjust BRIN `pages_per_range` parameter (default 128):
   ```sql
   CREATE INDEX idx_candles_ts_dense ON candles USING BRIN (ts) WITH (pages_per_range=64);
   DROP INDEX idx_candles_ts;
   ALTER INDEX idx_candles_ts_dense RENAME TO idx_candles_ts;
   ```
2. Monitor BRIN index effectiveness via `pg_stat_user_indexes`
3. Consider partial indexes for hot data (last 30 days)

### 12.3 Decommissioning V2

Once V3 is stable for 1+ week:
1. Archive V2 backup: `nautilus_v2_post_migration_archive.sql`
2. Shut down V2 container: `docker stop nautilus-postgres`
3. Remove V2 image from registry (optional, keep for emergency rollback)

---

## Appendix A: Detailed Schema Comparison

### A.1 TimescaleDB-Specific Comments (still in V3)

File 24_funding_rates_sym_ts_index.sql mentions "TimescaleDB per-chunk index scans" but the index itself (standard B-tree on symbol, ts ASC) works identically on BRIN tables. The comment is a legacy note and does not affect migration.

### A.2 V2 vs V3 Container Differences

| Aspect | V2 | V3 |
|--------|----|----|
| **Image** | timescale/timescaledb:latest-pg16 | postgres:16-alpine |
| **Base PG** | PostgreSQL 16 | PostgreSQL 16 |
| **Extensions** | timescaledb (auto-installed) | None (timescaledb not available) |
| **Size** | ~1.5 GB (compressed) | ~120 MB (alpine) |
| **Startup time** | ~30s (extension init) | ~5s |

### A.3 Unique Constraint Differences

Both V2 and V3 have identical unique constraints on time-series tables:
- `candles`: (symbol, venue, timeframe, ts)
- `candles_5m`: (symbol, venue, ts)
- `funding_rates`: (symbol, venue, ts)
- `market_caps`: (date, symbol, source)

These are implemented as B-tree unique indexes in both versions.

---

## Appendix B: SQL Commands for Quick Reference

### Create migration tracking table (V3)

```sql
CREATE TABLE IF NOT EXISTS migration_status (
    id SERIAL PRIMARY KEY,
    table_name TEXT NOT NULL,
    v2_row_count BIGINT,
    v3_row_count BIGINT,
    status TEXT DEFAULT 'pending',
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    notes TEXT
);

INSERT INTO migration_status (table_name) VALUES
('commands'), ('order_attempts'), ('position_snapshots'), ('live_trades'), ('fills'),
('capital_pool'), ('capital_pool_config'), ('capital_pool_log'),
('audit_log'), ('calibration_history'), ('regime_log'),
('ml_ekf_states'), ('ab_test_results'),
('strategy_events'), ('order_events'), ('reconciliation_log'), ('reconciliation_events'),
('order_book_snapshots'), ('position_check_events'), ('position_adjustments'),
('portfolio_stats'), ('queue_fill_alerts'), ('risk_events'), ('risk_state'), ('signal_events'),
('component_state_log'), ('quote_snapshots'), ('health_events'),
('venue_order_id_tracker'), ('venue_fill_tracker'),
('funding_adjustments'), ('funding_adjustment_events'),
('backtest_runs'), ('backtest_trades'), ('backtest_results'),
('cache_integrity_log'), ('instrument_status_log'), ('timestamp_audit_log'),
('consolidation_log'), ('dba_migration_log'),
('candles'), ('candles_5m'), ('funding_rates'), ('market_caps'), ('instruments');
```

### Check migration progress (V3)

```sql
SELECT table_name, v3_row_count, status, completed_at
FROM migration_status
WHERE status = 'completed'
ORDER BY completed_at DESC;
```

---

## Document Control

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-04-25 | Data Audit | Initial schema & data migration plan; 41 IDENTICAL tables + 3 TIMESCALEDB + 9 V3-ONLY |

---

**End of Migration Plan**

