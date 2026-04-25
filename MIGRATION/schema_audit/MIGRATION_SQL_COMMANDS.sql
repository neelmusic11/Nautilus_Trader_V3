-- V2 → V3 Migration: Quick-Reference SQL Commands
-- Date: 2026-04-25
-- For full documentation, see schema_and_data_migration.md

-- ============================================================================
-- PRE-MIGRATION VERIFICATION (Run on V2: nautilus-postgres:5432)
-- ============================================================================

-- Count rows before migration
SELECT
  'live_trades' as tbl, COUNT(*) as cnt, COUNT(DISTINCT strategy_id) as n_strats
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

-- Date range check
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

-- Check for orphaned orders (should be 0)
SELECT COUNT(*) as orphaned_orders
FROM order_attempts oa
WHERE NOT EXISTS (SELECT 1 FROM live_trades lt WHERE lt.id = oa.id)
  AND oa.state NOT IN ('FILLED', 'CANCELLED', 'FAILED');

-- ============================================================================
-- POST-MIGRATION VERIFICATION (Run on V3: nt-v3-postgres:5433)
-- ============================================================================

-- Verify row counts match V2
SELECT
  'live_trades' as tbl, COUNT(*) as cnt, COUNT(DISTINCT strategy_id) as n_strats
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

-- Verify date ranges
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

-- Verify BRIN indexes exist
SELECT
  schemaname, tablename, indexname, indexdef
FROM pg_indexes
WHERE tablename IN ('candles', 'candles_5m', 'funding_rates')
  AND indexname LIKE 'idx_%'
ORDER BY tablename, indexname;

-- Check BRIN index health
SELECT
  schemaname, tablename, indexname,
  pg_size_pretty(pg_relation_size(indexrelid)) as index_size,
  idx_scan, idx_tup_read, idx_tup_fetch
FROM pg_stat_user_indexes
WHERE tablename IN ('candles', 'candles_5m', 'funding_rates')
ORDER BY tablename;

-- Verify unique constraints
SELECT constraint_name, constraint_type
FROM information_schema.table_constraints
WHERE table_name IN ('candles', 'candles_5m', 'funding_rates', 'market_caps')
ORDER BY table_name, constraint_name;

-- Spot-check: Recent live trades
SELECT strategy_id, symbol, entry_ts, entry_price, exit_ts, pnl_usdt, status
FROM live_trades
ORDER BY entry_ts DESC
LIMIT 5;

-- Spot-check: Recent candles (last 3 days)
SELECT symbol, venue, timeframe, ts, open, high, low, close, volume
FROM candles
WHERE ts > NOW() - INTERVAL '3 days'
ORDER BY ts DESC
LIMIT 5;

-- Spot-check: Recent funding rates (last 3 days)
SELECT symbol, venue, ts, rate
FROM funding_rates
WHERE ts > NOW() - INTERVAL '3 days'
ORDER BY ts DESC
LIMIT 5;

-- Verify permissions on strategy_user
SELECT
  grantee, privilege_type, is_grantable
FROM role_table_grants
WHERE grantee = 'strategy_user'
  AND table_name IN ('audit_log', 'capital_pool_log', 'ab_test_results', 'nui_audit_log')
ORDER BY table_name, privilege_type;

-- Check append-only table restrictions (should have no UPDATE/DELETE)
SELECT
  table_name, privilege_type
FROM role_table_grants
WHERE grantee = 'strategy_user'
  AND table_name IN ('audit_log', 'capital_pool_log', 'nui_audit_log', 'nui_logs', 'nui_strategy_events')
  AND privilege_type IN ('UPDATE', 'DELETE')
ORDER BY table_name, privilege_type;
-- Expected: EMPTY result (no UPDATE/DELETE grants)

-- ============================================================================
-- INDEX REBUILD (if needed post-migration)
-- ============================================================================

-- Drop old indexes (if migrating from different index strategy)
DROP INDEX IF EXISTS idx_candles_ts;
DROP INDEX IF EXISTS idx_candles_5m_ts;
DROP INDEX IF EXISTS idx_funding_ts;

-- Create BRIN indexes for time-series tables
CREATE INDEX IF NOT EXISTS idx_candles_ts ON candles USING BRIN (ts);
CREATE INDEX IF NOT EXISTS idx_candles_5m_ts ON candles_5m USING BRIN (ts);
CREATE INDEX IF NOT EXISTS idx_funding_ts ON funding_rates USING BRIN (ts);

-- Optional: Tune BRIN parameters for dense data
-- CREATE INDEX idx_candles_ts_dense ON candles USING BRIN (ts) WITH (pages_per_range=64);

-- ============================================================================
-- PERFORMANCE TESTING (Post-migration, compare with V2)
-- ============================================================================

-- Test 1: Range scan on candles (7 days)
EXPLAIN ANALYZE
SELECT symbol, ts, open, close
FROM candles
WHERE ts > NOW() - INTERVAL '7 days'
  AND symbol IN ('BTC', 'ETH')
ORDER BY symbol, ts;

-- Test 2: Range scan on funding_rates (30 days)
EXPLAIN ANALYZE
SELECT symbol, ts, rate
FROM funding_rates
WHERE ts > NOW() - INTERVAL '30 days'
  AND symbol IN ('BTC', 'ETH')
ORDER BY symbol, ts;

-- Test 3: Unique constraint scan (symbol+ts)
EXPLAIN ANALYZE
SELECT ts
FROM candles
WHERE symbol = 'BTC' AND venue = 'BINANCE' AND timeframe = '1h'
  AND ts > NOW() - INTERVAL '365 days'
ORDER BY ts DESC
LIMIT 100;

-- ============================================================================
-- CLEANUP (After confirming all data is correct)
-- ============================================================================

-- Vacuum and analyze to update statistics
VACUUM ANALYZE;

-- Reindex if needed (should not be necessary)
-- REINDEX TABLE candles;
-- REINDEX TABLE candles_5m;
-- REINDEX TABLE funding_rates;

-- ============================================================================
-- ROLLBACK HELPER QUERIES
-- ============================================================================

-- If rollback to V2 needed, kill V3 connections first
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE pid <> pg_backend_pid()
  AND datname = 'nt_trading';

-- Check V3 connection count before cutover
SELECT usename, count(*) as conn_count
FROM pg_stat_activity
WHERE datname = 'nt_trading'
GROUP BY usename
ORDER BY conn_count DESC;

-- Check V2 hypertable status (before migration)
SELECT * FROM timescaledb_information.hypertables;

-- List all sequences (to verify IDs continue from V2)
SELECT sequence_name, last_value
FROM information_schema.sequences
WHERE sequence_schema = 'public'
ORDER BY sequence_name;

