-- Rollback for 25_opening_closing_order_ids.sql.
DROP INDEX IF EXISTS idx_live_trades_closing_order;
DROP INDEX IF EXISTS idx_live_trades_opening_order;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS closing_order_id;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS opening_order_id;
