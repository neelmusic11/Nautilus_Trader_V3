-- Sprint 6: Component state tracking + quote snapshots
-- Safe: all CREATE TABLE IF NOT EXISTS

-- AL-P2-ARCH-002: Component lifecycle FSM transitions
CREATE TABLE IF NOT EXISTS component_state_log (
    id              BIGSERIAL PRIMARY KEY,
    trader_id       TEXT NOT NULL,
    component_id    TEXT NOT NULL,
    component_type  TEXT NOT NULL,
    state           TEXT NOT NULL,           -- PRE_INITIALIZED, READY, STARTING, RUNNING, etc.
    ts_event        BIGINT NOT NULL,         -- nanosecond timestamp
    ts_init         BIGINT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_component_state_log_component
    ON component_state_log (component_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_component_state_log_state
    ON component_state_log (state, created_at DESC);

-- AL-P2-DATA-001 / DATA-007: Latest quote snapshot per instrument (upserted)
CREATE TABLE IF NOT EXISTS quote_snapshots (
    instrument_id   TEXT PRIMARY KEY,
    bid_price       DOUBLE PRECISION,
    ask_price       DOUBLE PRECISION,
    bid_size        DOUBLE PRECISION,
    ask_size        DOUBLE PRECISION,
    spread          DOUBLE PRECISION,
    spread_bps      DOUBLE PRECISION,        -- spread in basis points
    ts_event        BIGINT NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- AL-P2-DATA-004: Instrument status events
CREATE TABLE IF NOT EXISTS instrument_status_log (
    id              BIGSERIAL PRIMARY KEY,
    instrument_id   TEXT NOT NULL,
    action          TEXT NOT NULL,            -- TRADING, HALT, SUSPEND, etc.
    reason          TEXT,
    trading_event   TEXT,
    is_trading      BOOLEAN,
    is_quoting      BOOLEAN,
    ts_event        BIGINT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_instrument_status_log_instrument
    ON instrument_status_log (instrument_id, created_at DESC);

-- AL-P2-STAT-001: Cached portfolio statistics snapshots
CREATE TABLE IF NOT EXISTS portfolio_stats (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    stat_name       TEXT NOT NULL,
    stat_value      DOUBLE PRECISION,
    currency        TEXT,
    ts_calculated   BIGINT NOT NULL,         -- nanosecond timestamp when calculated
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_portfolio_stats_strategy
    ON portfolio_stats (strategy_id, created_at DESC);

-- Strategy containers write these tables from NUIBridgeActor. Existing init
-- grants only cover tables present when 11_trading_ops_schema.sql ran, so
-- sprint tables require explicit grants.
GRANT SELECT, INSERT, UPDATE ON component_state_log TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON quote_snapshots TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON instrument_status_log TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON portfolio_stats TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('20_sprint6_component_state_and_quotes.sql', '57c742078b033bb7d930f77437c74ec2') ON CONFLICT DO NOTHING;
