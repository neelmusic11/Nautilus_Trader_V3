-- Rollback for 26_entry_exit_ts_ns.sql.
DROP INDEX IF EXISTS idx_live_trades_exit_ts_ns;
DROP INDEX IF EXISTS idx_live_trades_entry_ts_ns;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS exit_ts_ns;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS entry_ts_ns;
