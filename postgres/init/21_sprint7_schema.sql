-- Sprint 7: Backtesting, Catalog, and advanced monitoring tables
-- Safe: all CREATE TABLE IF NOT EXISTS
-- Covers: AL-P2-EXEC-003, AL-P2-MISC-002, AL-P2-DATA-003, AL-P2-DATA-005,
--         AL-P2-BT-007, AL-P2-STAT-003, AL-P2-CACHE-001, AL-P2-MISC-003

-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-EXEC-003 / AL-P2-MISC-002: reconciliation_events + position_check_events
-- REMOVED (Plan 14 S3 cutover). → events(category='reconciliation' | 'position_check').
-- reconciliation's NOTIFY (notify_reconciliation_event) is now carried by events'
-- notify_event() — the writer builds the {type:'RECONCILIATION_EVENT',…} envelope
-- into events.payload (14b §7h gate A2). See 14b §8.
-- ═══════════════════════════════════════════════════════════════════════════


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
-- AL-P2-DATA-005: signal_events — REMOVED (Plan 14 S3 cutover)
-- → events(category='signal'); signal_type→type, strategy_id/instrument_id direct,
-- the rest in payload. signal's NOTIFY (notify_signal_event) is now carried by
-- events' notify_event() — the writer builds the {type:'SIGNAL_EVENT',…} envelope
-- into events.payload (14b §7h gate A2). See 14b §8.
-- ═══════════════════════════════════════════════════════════════════════════


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-BT-007: Backtest run tracking — REMOVED
-- [Plan 14 S4, 2026-06-11] backtest_runs / backtest_results / backtest_trades
-- DROPPED as dead (all 0 rows, 0 code consumers; dropped live in S2/alembic 002).
-- The internal FKs (results/trades → runs) all live within this removed set, so
-- nothing kept references them. Removed from the schema build so a fresh Re-Arm
-- initdb does not recreate them. See 14a.
-- ═══════════════════════════════════════════════════════════════════════════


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
-- AL-P2-MISC-003 / AL-P2-CACHE-001: timestamp_audit_log + cache_integrity_log
-- REMOVED (Plan 14 S3 cutover). → events(category='timestamp_audit' | 'cache_integrity').
-- event_type/check_type→type; source/original_ts/parsed_ts/description and
-- result/details/ts_checked move to events.payload. See 14b §8.
-- ═══════════════════════════════════════════════════════════════════════════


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
-- [Plan 14 S4, 2026-06-11] position_adjustments DROPPED as dead (0 rows, 0 code
-- consumers; dropped live in S2/alembic 002).


-- ═══════════════════════════════════════════════════════════════════════════
-- AL-P2-SCHEMA-002: Risk events (state changes, rate limits, order denials)
-- Tracks TradingState transitions and RiskEngine rejections for
-- the NUI risk dashboard and Telegram alerting.
-- ═══════════════════════════════════════════════════════════════════════════
-- [Plan 14 S4, 2026-06-11] risk_events DROPPED as dead (0 rows, 0 code consumers;
-- dropped live in S2/alembic 002).

-- Strategy containers and the manager write/read these sprint tables at runtime.
-- Existing bootstrap grants do not automatically cover tables created by later
-- migrations, so keep explicit grants in the migration itself.
GRANT SELECT, INSERT, UPDATE ON order_book_snapshots TO strategy_user;
-- [Plan 14 S3 cutover, 2026-06-11] grants for reconciliation_events,
-- position_check_events, signal_events, timestamp_audit_log, cache_integrity_log
-- removed with their dropped tables (→ events). [S4] backtest/position_adjustments/
-- risk_events grants likewise already removed.
GRANT SELECT, INSERT, UPDATE ON queue_fill_alerts TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('21_sprint7_schema.sql', 'd70a7eb1724de79590ea8f045490c438') ON CONFLICT DO NOTHING;
