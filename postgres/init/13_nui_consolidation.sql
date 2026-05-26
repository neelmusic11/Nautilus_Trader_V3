-- 13_nui_consolidation.sql
-- W2-004: Extend live_trades with NUI-only columns so PG becomes the
-- single canonical trade store. All ADDs are nullable — zero downtime.
--
-- Run against the 'trading_ops' database:
--   psql -U nautilus_user -d trading_ops -f 13_nui_consolidation.sql
--
-- Idempotent: all ALTERs use IF NOT EXISTS; backfills use WHERE ... IS NULL.

-- ─── Add NUI-only columns ──────────────────────────────────────────────────

ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS pnl_pct       DOUBLE PRECISION;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS hold_bars      INT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS hold_hours     DOUBLE PRECISION;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS reason         TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS entry_tag      TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS stake_amount   DOUBLE PRECISION;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS fee_pct        DOUBLE PRECISION;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS direction      TEXT;  -- 'long' | 'short'

-- ─── Add uPnL live-tracking columns (runtime ALTER, may already exist) ─────

ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS current_price  DOUBLE PRECISION;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS upnl_usdt      DOUBLE PRECISION;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS last_price_ts  TIMESTAMPTZ;

-- ─── Backfill direction from pos_dir ───────────────────────────────────────

UPDATE live_trades SET direction = 'long'
 WHERE pos_dir = 1  AND direction IS NULL;

UPDATE live_trades SET direction = 'short'
 WHERE pos_dir = -1 AND direction IS NULL;

-- ─── Backfill pnl_pct from prices for closed rows ─────────────────────────

UPDATE live_trades SET pnl_pct = CASE
    WHEN pos_dir = 1  THEN (exit_price - entry_price) / NULLIF(entry_price, 0) * 100.0
    WHEN pos_dir = -1 THEN (entry_price - exit_price) / NULLIF(entry_price, 0) * 100.0
END
WHERE status = 'closed'
  AND pnl_pct IS NULL
  AND entry_price > 0
  AND exit_price IS NOT NULL;

-- ─── Backfill stake_amount where computable ────────────────────────────────

UPDATE live_trades SET stake_amount = qty * entry_price
WHERE stake_amount IS NULL
  AND qty > 0
  AND entry_price > 0;

-- ─── Backfill hold_hours for closed trades ─────────────────────────────────

UPDATE live_trades SET hold_hours = EXTRACT(EPOCH FROM (exit_ts - entry_ts)) / 3600.0
WHERE hold_hours IS NULL
  AND status = 'closed'
  AND entry_ts IS NOT NULL
  AND exit_ts IS NOT NULL;

-- ─── Analytics indexes ─────────────────────────────────────────────────────

CREATE INDEX IF NOT EXISTS idx_lt_exit_ts
    ON live_trades (strategy_id, exit_ts DESC)
    WHERE status = 'closed';

CREATE INDEX IF NOT EXISTS idx_lt_entry_tag
    ON live_trades (strategy_id, entry_tag)
    WHERE entry_tag IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_lt_direction
    ON live_trades (strategy_id, direction)
    WHERE direction IS NOT NULL;

-- ─── Permissions (same roles as 11_trading_ops_schema.sql) ─────────────────

GRANT SELECT, INSERT, UPDATE ON live_trades TO trading_ops_writer;
GRANT SELECT, INSERT, UPDATE ON live_trades TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('13_nui_consolidation.sql', '9436aa2354ccfcc0bdc0392fcf866599') ON CONFLICT DO NOTHING;
