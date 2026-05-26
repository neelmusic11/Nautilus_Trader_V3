-- AL-P3-SCHEMA-001: Add opening_order_id and closing_order_id to live_trades.
-- These are the ClientOrderId values from PositionOpened.opening_order_id and
-- PositionClosed.closing_order_id (NT position events). Written by the bridge
-- actor's position event handlers. Safe to run on existing databases (ADD COLUMN IF NOT EXISTS).

ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS opening_order_id TEXT;  -- ClientOrderId of first fill
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS closing_order_id TEXT;  -- ClientOrderId of last fill (NULL until closed)

CREATE INDEX IF NOT EXISTS idx_live_trades_opening_order
    ON live_trades (opening_order_id)
    WHERE opening_order_id IS NOT NULL;

GRANT SELECT, INSERT, UPDATE ON live_trades TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('25_opening_closing_order_ids.sql', '6e32f7bfaa699598de002ece5cf3bff7') ON CONFLICT DO NOTHING;
