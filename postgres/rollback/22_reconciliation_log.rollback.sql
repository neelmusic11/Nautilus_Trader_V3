-- Rollback for 22_reconciliation_log.sql.
DROP TRIGGER IF EXISTS trg_reconciliation_log ON reconciliation_log;
DROP FUNCTION IF EXISTS notify_reconciliation_log() CASCADE;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS recon_ts;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS recon_status;
DROP TABLE IF EXISTS reconciliation_log CASCADE;
