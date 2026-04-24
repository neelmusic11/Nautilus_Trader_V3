-- 10_marketdata_schema.sql
-- DBA C1: marketdata database — TimescaleDB hypertables for OHLCV, funding_rates,
--         market_caps, instruments.
--
-- NOTE (DBV3): 5m spot candles are stored in a dedicated hypertable `candles_5m`
-- (instead of overloading candles(timeframe='5m')).
--
-- Idempotent: all CREATE TABLE/INDEX/EXTENSION use IF NOT EXISTS.
-- Requires: TimescaleDB extension available in the PG container.

-- ─── TimescaleDB extension ────────────────────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ─── candles (6h/1h OHLCV — Timescale hypertable, 7-day chunks) ─────────────
CREATE TABLE IF NOT EXISTS candles (
    ts          TIMESTAMPTZ      NOT NULL,
    symbol      TEXT             NOT NULL,  -- base ticker e.g. 'BTC' (not 'BTCUSDT')
    venue       TEXT             NOT NULL,  -- 'BINANCE' | 'BYBIT'
    timeframe   TEXT             NOT NULL DEFAULT '6h',
    open        DOUBLE PRECISION NOT NULL,
    high        DOUBLE PRECISION NOT NULL,
    low         DOUBLE PRECISION NOT NULL,
    close       DOUBLE PRECISION NOT NULL,
    volume      DOUBLE PRECISION NOT NULL,
    listing_status TEXT          NOT NULL DEFAULT 'active'
);
SELECT create_hypertable(
    'candles', 'ts',
    chunk_time_interval => INTERVAL '7 days',
    if_not_exists       => TRUE
);
CREATE UNIQUE INDEX IF NOT EXISTS uidx_candles_sym_ts
    ON candles (symbol, venue, timeframe, ts DESC);
CREATE INDEX IF NOT EXISTS idx_candles_ts
    ON candles (ts DESC);

-- ─── candles_5m (5m spot OHLCV — Timescale hypertable, 1-day chunks) ─────────
CREATE TABLE IF NOT EXISTS candles_5m (
    ts          TIMESTAMPTZ      NOT NULL,
    symbol      TEXT             NOT NULL,
    venue       TEXT             NOT NULL,
    open        DOUBLE PRECISION NOT NULL,
    high        DOUBLE PRECISION NOT NULL,
    low         DOUBLE PRECISION NOT NULL,
    close       DOUBLE PRECISION NOT NULL,
    volume      DOUBLE PRECISION NOT NULL,
    listing_status TEXT          NOT NULL DEFAULT 'active'
);
SELECT create_hypertable(
    'candles_5m', 'ts',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists       => TRUE
);
CREATE UNIQUE INDEX IF NOT EXISTS uidx_candles_5m_sym_ts
    ON candles_5m (symbol, venue, ts DESC);
CREATE INDEX IF NOT EXISTS idx_candles_5m_ts
    ON candles_5m (ts DESC);

-- ─── funding_rates (8h — Timescale hypertable, 14-day chunks) ────────────────
CREATE TABLE IF NOT EXISTS funding_rates (
    ts      TIMESTAMPTZ      NOT NULL,
    symbol  TEXT             NOT NULL,
    venue   TEXT             NOT NULL,
    rate    DOUBLE PRECISION NOT NULL
);
SELECT create_hypertable(
    'funding_rates', 'ts',
    chunk_time_interval => INTERVAL '14 days',
    if_not_exists       => TRUE
);
CREATE UNIQUE INDEX IF NOT EXISTS uidx_funding_sym_ts
    ON funding_rates (symbol, venue, ts DESC);
CREATE INDEX IF NOT EXISTS idx_funding_ts
    ON funding_rates (ts DESC);

-- ─── market_caps (daily, one row per symbol per day) ─────────────────────────
CREATE TABLE IF NOT EXISTS market_caps (
    date            DATE    NOT NULL,
    symbol          TEXT    NOT NULL,
    market_cap_usd  BIGINT,
    source          TEXT    NOT NULL DEFAULT 'cmc',  -- 'cmc' | 'coingecko'
    PRIMARY KEY (date, symbol, source)
);
CREATE INDEX IF NOT EXISTS idx_mcap_symbol ON market_caps (symbol, date DESC);

-- ─── instruments (universe registry) ────────────────────────────────────────
CREATE TABLE IF NOT EXISTS instruments (
    symbol          TEXT    NOT NULL,
    venue           TEXT    NOT NULL DEFAULT 'BINANCE',
    listing_date    DATE,
    delisted_date   DATE,
    status          TEXT    NOT NULL DEFAULT 'active',  -- 'active' | 'delisted'
    PRIMARY KEY (symbol, venue)
);

-- ─── Permissions ─────────────────────────────────────────────────────────────
-- marketdata_reader: strategies read candles/funding/mcap (no writes)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marketdata_reader') THEN
        CREATE ROLE marketdata_reader;
    END IF;
END $$;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO marketdata_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO marketdata_reader;

-- marketdata_writer: data-updater inserts new rows (no DROP/TRUNCATE/DELETE)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marketdata_writer') THEN
        CREATE ROLE marketdata_writer;
    END IF;
END $$;
GRANT SELECT, INSERT ON candles, candles_5m, funding_rates, market_caps, instruments TO marketdata_writer;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO marketdata_writer;
