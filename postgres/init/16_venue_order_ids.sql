-- AL-P1-DATA-004: Add VenueOrderId + TradeId columns to live_trades
-- These store exchange-assigned IDs from OrderFilled events for cross-reference
-- with Binance trade history API. Safe to run on existing tables (IF NOT EXISTS).

-- Entry fill IDs
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS venue_order_id      VARCHAR(64);
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS trade_id            VARCHAR(64);

-- Exit fill IDs (closing fill may have different order/trade IDs)
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS venue_order_id_close VARCHAR(64);
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS trade_id_close       VARCHAR(64);

-- Index for fast lookup by venue_order_id (reconciliation + Binance API cross-ref)
CREATE INDEX IF NOT EXISTS idx_lt_venue_order_id
    ON live_trades (venue_order_id)
    WHERE venue_order_id IS NOT NULL;

INSERT INTO schema_migrations(filename, checksum) VALUES ('16_venue_order_ids.sql', '7dfaeedfa61ce46c67a271b17f25a9af') ON CONFLICT DO NOTHING;
