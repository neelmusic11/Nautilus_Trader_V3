-- Rollback for 13_nui_consolidation.sql.
-- Drops the 11 columns added to live_trades.
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS upnl_usdt;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS stake_amount;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS reason;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS pnl_pct;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS last_price_ts;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS hold_hours;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS hold_bars;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS fee_pct;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS entry_tag;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS direction;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS current_price;
