-- AL-P2-PREC-001: Add NUMERIC precision columns alongside existing DOUBLE PRECISION
-- AL-P2-PREC-002: Add pnl_currency column for currency-aware PnL aggregation
-- AL-P2-POS-001:  Add position detail fields from NT PositionClosed event
-- Safe to run on existing databases (IF NOT EXISTS / ADD COLUMN IF NOT EXISTS).

-- ── PREC-001: NUMERIC precision columns (dual-write migration) ─────────
-- Strategy: add NUMERIC columns alongside existing DOUBLE, dual-write both,
-- then switch reads to NUMERIC after validation. Old columns remain for rollback.

ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS entry_price_num  NUMERIC(20,8);
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS exit_price_num   NUMERIC(20,8);
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS qty_num          NUMERIC(20,8);
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS pnl_usdt_num     NUMERIC(20,8);
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS fee_usdt_num     NUMERIC(20,8);

-- Backfill existing rows from DOUBLE columns (one-time, idempotent)
UPDATE live_trades SET
    entry_price_num = entry_price::NUMERIC(20,8),
    exit_price_num  = exit_price::NUMERIC(20,8),
    qty_num         = qty::NUMERIC(20,8),
    pnl_usdt_num    = pnl_usdt::NUMERIC(20,8),
    fee_usdt_num    = fee_usdt::NUMERIC(20,8)
WHERE entry_price_num IS NULL AND entry_price IS NOT NULL;

-- ── PREC-002: PnL currency column ─────────────────────────────────────
-- All current strategies use USDT settlement, but this column enables
-- correct aggregation when BUSD or other settlement currencies appear.

ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS pnl_currency TEXT NOT NULL DEFAULT 'USDT';

-- ── POS-001: Position detail fields from PositionClosed event ──────────
-- These fields come from the NT Position object at close time.

ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS peak_qty         NUMERIC(20,8);   -- max position size during trade
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS duration_ns      BIGINT;          -- precise hold time in nanoseconds
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS avg_px_close     NUMERIC(20,8);   -- VWAP close price (not last fill)
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS realized_return  NUMERIC(12,8);   -- fractional return (NT authoritative)
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS commissions      JSONB;           -- per-currency: {"USDT": 1.23, "BNB": 0.001}

INSERT INTO schema_migrations(filename, checksum) VALUES ('19_precision_and_position_fields.sql', 'cce74bf0ba49cd727c2eabf423df7527') ON CONFLICT DO NOTHING;
