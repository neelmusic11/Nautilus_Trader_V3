-- Rollback for 19_precision_and_position_fields.sql.
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS realized_return;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS qty_num;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS pnl_usdt_num;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS pnl_currency;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS peak_qty;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS fee_usdt_num;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS exit_price_num;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS entry_price_num;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS duration_ns;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS commissions;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS avg_px_close;
