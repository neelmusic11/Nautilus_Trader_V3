-- AL-P1-SCHEMA-002: Create funding_adjustments table for PositionAdjusted events
-- Stores funding payments and commission adjustments from NT PositionAdjusted events.
-- adjustment_type maps to NT's AdjustmentType enum: 1=COMMISSION, 2=FUNDING.
-- Prerequisite for AL-P1-POSADJ-001 (capturing PositionAdjusted via NUIBridgeActor).
-- Safe to run on existing databases (IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS funding_adjustments (
    id              BIGSERIAL PRIMARY KEY,
    position_id     VARCHAR(64) NOT NULL,   -- NT PositionId string (e.g. "ATV11-BTC-42-LONG")
    strategy_id     VARCHAR(64) NOT NULL,   -- strategy that owns the position
    instrument_id   VARCHAR(128) NOT NULL,  -- e.g. BTCUSDT-PERP.BINANCE
    adjustment_type SMALLINT NOT NULL DEFAULT 2,  -- 1=COMMISSION, 2=FUNDING
    pnl_change      NUMERIC(20,8) NOT NULL, -- funding payment amount (positive=received, negative=paid)
    cumulative_pnl  NUMERIC(20,8),          -- running total for this position (app-computed)
    ts_event        BIGINT NOT NULL,        -- event timestamp (unix nanoseconds)
    ts_init         BIGINT NOT NULL,        -- init timestamp (unix nanoseconds)
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Per-position queries (funding history for a specific position)
CREATE INDEX IF NOT EXISTS idx_funding_adj_position
    ON funding_adjustments (position_id);

-- Per-strategy queries (all funding for a strategy's positions)
CREATE INDEX IF NOT EXISTS idx_funding_adj_strategy
    ON funding_adjustments (strategy_id, ts_event);

-- Time-based queries (funding in a date range for reporting)
CREATE INDEX IF NOT EXISTS idx_funding_adj_ts
    ON funding_adjustments (ts_event);

-- NUIBridgeActor writes PositionAdjusted/FUNDING rows from strategy containers.
GRANT SELECT, INSERT, UPDATE ON funding_adjustments TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('18_funding_adjustments.sql', 'f0975c9aee3cbaa3bba9b5aece919f86') ON CONFLICT DO NOTHING;
