-- Rollback for 16_venue_order_ids.sql.
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS trade_id_close;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS trade_id;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS venue_order_id_close;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS venue_order_id;
