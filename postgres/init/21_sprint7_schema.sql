-- Sprint 7: Backtesting, Catalog, and advanced monitoring tables
-- Safe: all CREATE TABLE IF NOT EXISTS
-- Covers: AL-P2-EXEC-003, AL-P2-MISC-002, AL-P2-DATA-003, AL-P2-DATA-005,
--         AL-P2-BT-007, AL-P2-STAT-003, AL-P2-CACHE-001, AL-P2-MISC-003

-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-EXEC-003: Reconciliation corrective order events
-- Tracks automatic corrective orders fired by NT reconciliation engine.
-- Tier-1 alert: any row in this table indicates NT placed an order the
-- strategy did not initiate — must be reviewed immediately.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS reconciliation_events (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    instrument_id   TEXT NOT NULL,
    event_type      TEXT NOT NULL,           -- CORRECTIVE_ORDER, POSITION_MISMATCH, ORPHAN_ORDER
    side            TEXT,                    -- BUY, SELL
    quantity        NUMERIC,
    reason          TEXT,                    -- human-readable description
    before_state    JSONB,                   -- {position_qty, cached_qty, venue_qty} before correction
    after_state     JSONB,                   -- {position_qty, cached_qty, venue_qty} after correction
    ts_event        BIGINT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_reconciliation_events_strategy
    ON reconciliation_events (strategy_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_reconciliation_events_type
    ON reconciliation_events (event_type, created_at DESC);

-- Trigger: NOTIFY on reconciliation event for Telegram relay + NUI SSE
CREATE OR REPLACE FUNCTION notify_reconciliation_event() RETURNS trigger AS $$
BEGIN
    PERFORM pg_notify('nautilus_events', json_build_object(
        'type', 'RECONCILIATION_EVENT',
        'strategy_id', NEW.strategy_id,
        'instrument_id', NEW.instrument_id,
        'event_type', NEW.event_type,
        'side', NEW.side,
        'quantity', NEW.quantity,
        'reason', NEW.reason,
        'ts', extract(epoch from NEW.created_at)::bigint
    )::text);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- PG 14+ CREATE OR REPLACE TRIGGER is idempotent + survives function
-- return-type changes (A2.T3 Commit 0 fix; mirrors 14_event_system.sql).
CREATE OR REPLACE TRIGGER trg_reconciliation_event
    AFTER INSERT ON reconciliation_events
    FOR EACH ROW EXECUTE FUNCTION notify_reconciliation_event();


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-MISC-002: Position check discrepancy events
-- Logged when position_check finds a mismatch between cache and venue.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS position_check_events (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    instrument_id   TEXT NOT NULL,
    cached_qty      NUMERIC,
    venue_qty       NUMERIC,
    discrepancy     NUMERIC,                 -- venue_qty - cached_qty
    action_taken    TEXT,                     -- ALERT_ONLY, CORRECTIVE_ORDER, etc.
    ts_event        BIGINT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_position_check_events_strategy
    ON position_check_events (strategy_id, created_at DESC);


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-DATA-003: Order book snapshots (L2 depth top 10)
-- Upserted periodically (every 1s) per instrument while positions are open.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS order_book_snapshots (
    instrument_id   TEXT PRIMARY KEY,
    bids            JSONB NOT NULL,          -- [{price, size}, ...] top 10 bids
    asks            JSONB NOT NULL,          -- [{price, size}, ...] top 10 asks
    bid_depth_10    NUMERIC,                 -- total bid volume in top 10 levels
    ask_depth_10    NUMERIC,                 -- total ask volume in top 10 levels
    midpoint        DOUBLE PRECISION,
    spread          DOUBLE PRECISION,
    spread_bps      DOUBLE PRECISION,
    ts_event        BIGINT NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-DATA-005: Signal events from strategy CustomData publishing
-- Stores regime, gate, and confidence signal transitions.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS signal_events (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    signal_type     TEXT NOT NULL,            -- REGIME, GATE, CONFIDENCE
    signal_name     TEXT NOT NULL,            -- e.g. "btc_sma_regime", "g1_bear_gate"
    signal_value    TEXT NOT NULL,            -- e.g. "BULL_STABLE", "OPEN", "0.85"
    instrument_id   TEXT,                     -- NULL for global signals (BTC regime)
    metadata        JSONB,                    -- additional context
    ts_event        BIGINT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_signal_events_strategy
    ON signal_events (strategy_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_signal_events_type
    ON signal_events (signal_type, signal_name, created_at DESC);

-- Trigger: NOTIFY on signal event for NUI SSE real-time display
CREATE OR REPLACE FUNCTION notify_signal_event() RETURNS trigger AS $$
BEGIN
    PERFORM pg_notify('nautilus_events', json_build_object(
        'type', 'SIGNAL_EVENT',
        'strategy_id', NEW.strategy_id,
        'signal_type', NEW.signal_type,
        'signal_name', NEW.signal_name,
        'signal_value', NEW.signal_value,
        'instrument_id', COALESCE(NEW.instrument_id, ''),
        'ts', extract(epoch from NEW.created_at)::bigint
    )::text);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- PG 14+ CREATE OR REPLACE TRIGGER (A2.T3 Commit 0 fix).
CREATE OR REPLACE TRIGGER trg_signal_event
    AFTER INSERT ON signal_events
    FOR EACH ROW EXECUTE FUNCTION notify_signal_event();


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-BT-007: Backtest run tracking and results storage
-- Enables NUI backtest history view and result comparison.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS backtest_runs (
    id              BIGSERIAL PRIMARY KEY,
    run_id          TEXT UNIQUE NOT NULL,     -- UUID for each backtest run
    strategy_id     TEXT NOT NULL,
    strategy_path   TEXT NOT NULL,            -- e.g. "AdaptiveTrendV11_NT:AdaptiveTrendV11_NTStrategy"
    config_hash     TEXT,                     -- SHA256 of YAML config for dedup
    config_snapshot JSONB NOT NULL,           -- full strategy config at run time
    venue_config    JSONB,                    -- SimulatedExchange config (fees, fills, etc.)
    data_start      TIMESTAMPTZ,
    data_end        TIMESTAMPTZ,
    status          TEXT NOT NULL DEFAULT 'PENDING',  -- PENDING, RUNNING, COMPLETED, FAILED
    error_message   TEXT,
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_backtest_runs_strategy
    ON backtest_runs (strategy_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_backtest_runs_status
    ON backtest_runs (status);

CREATE TABLE IF NOT EXISTS backtest_results (
    id              BIGSERIAL PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES backtest_runs(run_id),
    stat_name       TEXT NOT NULL,            -- e.g. "sharpe_ratio", "max_drawdown", "total_pnl"
    stat_value      DOUBLE PRECISION,
    currency        TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_backtest_results_run
    ON backtest_results (run_id);

-- Backtest trade-level results for detailed analysis
CREATE TABLE IF NOT EXISTS backtest_trades (
    id              BIGSERIAL PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES backtest_runs(run_id),
    instrument_id   TEXT NOT NULL,
    side            TEXT NOT NULL,            -- BUY, SELL
    entry_price     NUMERIC NOT NULL,
    exit_price      NUMERIC,
    quantity        NUMERIC NOT NULL,
    pnl             NUMERIC,
    pnl_pct         NUMERIC,
    commission      NUMERIC,
    entry_ts        BIGINT NOT NULL,
    exit_ts         BIGINT,
    hold_duration_ns BIGINT,
    tags            JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_run
    ON backtest_trades (run_id);


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-STAT-003: Custom statistics storage
-- FundingAdjustedSharpe and RegimeConditionalSharpe extend the portfolio_stats
-- table (Sprint 6). These rows use stat_name values:
--   - 'funding_adjusted_sharpe'
--   - 'regime_conditional_sharpe_bull'
--   - 'regime_conditional_sharpe_bear'
-- No additional table needed — portfolio_stats already handles this.
-- ═══════════════════════════════════════════════════════════════════════════


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-MISC-003: Timestamp audit log
-- Tracks any detected nanosecond timestamp precision issues in serialization.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS timestamp_audit_log (
    id              BIGSERIAL PRIMARY KEY,
    source          TEXT NOT NULL,            -- SERIALIZER, BRIDGE, STRATEGY
    event_type      TEXT NOT NULL,            -- PRECISION_LOSS, OUT_OF_RANGE, OVERFLOW
    original_ts     BIGINT,                   -- original nanosecond timestamp
    parsed_ts       BIGINT,                   -- parsed/corrected timestamp
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_timestamp_audit_log_source
    ON timestamp_audit_log (source, created_at DESC);


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-CACHE-001: Cache integrity check results
-- Logged on every strategy startup and after reconciliation.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS cache_integrity_log (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    check_type      TEXT NOT NULL,            -- INTEGRITY, RESIDUALS
    result          TEXT NOT NULL,            -- PASS, FAIL, WARNING
    details         JSONB,                    -- {issues: [...], counts: {...}}
    ts_checked      BIGINT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_cache_integrity_log_strategy
    ON cache_integrity_log (strategy_id, created_at DESC);


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-CAT-011: Queue fill alert monitoring
-- Tracks when internal queue depths exceed thresholds.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS queue_fill_alerts (
    id              BIGSERIAL PRIMARY KEY,
    queue_name      TEXT NOT NULL,            -- DATA_ENGINE, EXEC_ENGINE, MESSAGE_BUS
    current_depth   INTEGER NOT NULL,
    max_depth       INTEGER NOT NULL,
    fill_pct        DOUBLE PRECISION NOT NULL,  -- current/max as percentage
    strategy_id     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_queue_fill_alerts_queue
    ON queue_fill_alerts (queue_name, created_at DESC);


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-SCHEMA-001: Position adjustments (commission, funding adjustments)
-- Tracks PositionAdjusted events for funding payments and commission
-- corrections that modify an existing position's PnL.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS position_adjustments (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    position_id     TEXT NOT NULL,
    instrument_id   TEXT NOT NULL,
    adjustment_type TEXT NOT NULL,            -- COMMISSION, FUNDING
    quantity_change NUMERIC,
    pnl_change      NUMERIC,
    reason          TEXT,
    ts_event_ns     BIGINT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_pos_adj_strategy
    ON position_adjustments (strategy_id, ts_event_ns DESC);
CREATE INDEX IF NOT EXISTS idx_pos_adj_position
    ON position_adjustments (position_id);


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-SCHEMA-002: Risk events (state changes, rate limits, order denials)
-- Tracks TradingState transitions and RiskEngine rejections for
-- the NUI risk dashboard and Telegram alerting.
-- ═══════════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS risk_events (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    event_type      TEXT NOT NULL,            -- STATE_CHANGE, RATE_LIMIT_HIT, ORDER_DENIED
    trading_state   TEXT,                     -- ACTIVE, HALTED, REDUCING
    details         JSONB,
    ts_event_ns     BIGINT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_risk_events_strategy
    ON risk_events (strategy_id, ts_event_ns DESC);

-- Strategy containers and the manager write/read these sprint tables at runtime.
-- Existing bootstrap grants do not automatically cover tables created by later
-- migrations, so keep explicit grants in the migration itself.
GRANT SELECT, INSERT, UPDATE ON reconciliation_events TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON position_check_events TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON order_book_snapshots TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON signal_events TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON backtest_runs TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON backtest_results TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON backtest_trades TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON timestamp_audit_log TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON cache_integrity_log TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON queue_fill_alerts TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON position_adjustments TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON risk_events TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('21_sprint7_schema.sql', '6205797d0528ebdc70ba644f143c2480') ON CONFLICT DO NOTHING;
