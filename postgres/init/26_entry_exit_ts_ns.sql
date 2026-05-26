-- AL-P3-SCHEMA-002: Add BIGINT nanosecond timestamp columns to live_trades.
-- These mirror entry_ts/exit_ts (TIMESTAMPTZ) but store the full NT nanosecond
-- precision. Written by PgTradeWriter.log_trade_open/close alongside the existing
-- TIMESTAMPTZ columns. Safe to run on existing databases (ADD COLUMN IF NOT EXISTS).

ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS entry_ts_ns BIGINT;  -- unix ns from NT clock
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS exit_ts_ns  BIGINT;  -- unix ns from NT clock (NULL until closed)

-- Backfill existing rows from TIMESTAMPTZ (microsecond precision, sub-µs precision lost)
UPDATE live_trades
SET entry_ts_ns = (EXTRACT(EPOCH FROM entry_ts) * 1e9)::BIGINT
WHERE entry_ts_ns IS NULL AND entry_ts IS NOT NULL;

UPDATE live_trades
SET exit_ts_ns = (EXTRACT(EPOCH FROM exit_ts) * 1e9)::BIGINT
WHERE exit_ts_ns IS NULL AND exit_ts IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_live_trades_entry_ts_ns
    ON live_trades (strategy_id, entry_ts_ns DESC)
    WHERE entry_ts_ns IS NOT NULL;

GRANT SELECT, INSERT, UPDATE ON live_trades TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('26_entry_exit_ts_ns.sql', '371a18370c7e33dcf3882bdfea8c0db7') ON CONFLICT DO NOTHING;
