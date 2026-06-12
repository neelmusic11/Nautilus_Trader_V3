-- Sprint 6: Component state tracking + quote snapshots
-- Safe: all CREATE TABLE IF NOT EXISTS

-- AL-P2-ARCH-002: component_state_log — REMOVED (Plan 14 S3 cutover)
-- → events(category='component_state'); component_id/trader_id/component_type/
--   state/ts_event/ts_init now in events.type + payload. See 14b §8.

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

-- AL-P2-DATA-004: instrument_status_log — REMOVED (Plan 14 S3 cutover)
-- → events(category='instrument_status'); action→type, instrument_id, the rest in payload.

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
GRANT SELECT, INSERT, UPDATE ON quote_snapshots TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON portfolio_stats TO strategy_user;
-- component_state_log + instrument_status_log grants removed (Plan 14 S3 → events)
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('20_sprint6_component_state_and_quotes.sql', 'edbded4d5d32328a46ee8ca7d01867b8') ON CONFLICT DO NOTHING;
