-- 10_marketdata_schema.sql
-- DBA C1: marketdata tables — OHLCV, funding_rates, market_caps, instruments.
--
-- NOTE (DBV3): 5m spot candles are stored in a dedicated table `candles_5m`
-- (instead of overloading candles(timeframe='5m')).
--
-- TimescaleDB NOT required — this runs on standard postgres:16-alpine.
-- BRIN indexes provide efficient range scans for time-series append workloads
-- without hypertable chunking.
--
-- Idempotent: all CREATE TABLE/INDEX use IF NOT EXISTS.

-- ─── candles (6h/1h OHLCV) ───────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS candles (
    ts          TIMESTAMPTZ      NOT NULL,
    symbol      TEXT             NOT NULL,
    venue       TEXT             NOT NULL,
    timeframe   TEXT             NOT NULL DEFAULT '6h',
    open        DOUBLE PRECISION NOT NULL,
    high        DOUBLE PRECISION NOT NULL,
    low         DOUBLE PRECISION NOT NULL,
    close       DOUBLE PRECISION NOT NULL,
    volume      DOUBLE PRECISION NOT NULL,
    listing_status TEXT          NOT NULL DEFAULT 'active'
);
CREATE UNIQUE INDEX IF NOT EXISTS uidx_candles_sym_ts
    ON candles (symbol, venue, timeframe, ts DESC);
CREATE INDEX IF NOT EXISTS idx_candles_ts
    ON candles USING BRIN (ts);

-- ─── candles_5m (5m spot OHLCV) ──────────────────────────────────────────────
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
CREATE UNIQUE INDEX IF NOT EXISTS uidx_candles_5m_sym_ts
    ON candles_5m (symbol, venue, ts DESC);
CREATE INDEX IF NOT EXISTS idx_candles_5m_ts
    ON candles_5m USING BRIN (ts);

-- ─── funding_rates (8h) ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS funding_rates (
    ts      TIMESTAMPTZ      NOT NULL,
    symbol  TEXT             NOT NULL,
    venue   TEXT             NOT NULL,
    rate    DOUBLE PRECISION NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uidx_funding_sym_ts
    ON funding_rates (symbol, venue, ts DESC);
CREATE INDEX IF NOT EXISTS idx_funding_ts
    ON funding_rates USING BRIN (ts);

-- ─── market_caps (daily, one row per symbol per day) ─────────────────────────
CREATE TABLE IF NOT EXISTS market_caps (
    date            DATE    NOT NULL,
    symbol          TEXT    NOT NULL,
    market_cap_usd  BIGINT,
    source          TEXT    NOT NULL DEFAULT 'cmc',
    PRIMARY KEY (date, symbol, source)
);
CREATE INDEX IF NOT EXISTS idx_mcap_symbol ON market_caps (symbol, date DESC);

-- ─── instruments (universe registry) ────────────────────────────────────────
CREATE TABLE IF NOT EXISTS instruments (
    symbol          TEXT    NOT NULL,
    venue           TEXT    NOT NULL DEFAULT 'BINANCE',
    listing_date    DATE,
    delisted_date   DATE,
    status          TEXT    NOT NULL DEFAULT 'active',
    PRIMARY KEY (symbol, venue)
);

-- ─── Permissions ─────────────────────────────────────────────────────────────
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marketdata_reader') THEN
        CREATE ROLE marketdata_reader;
    END IF;
END $$;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO marketdata_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO marketdata_reader;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'marketdata_writer') THEN
        CREATE ROLE marketdata_writer;
    END IF;
END $$;
GRANT SELECT, INSERT ON candles, candles_5m, funding_rates, market_caps, instruments TO marketdata_writer;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO marketdata_writer;

INSERT INTO schema_migrations(filename, checksum) VALUES ('10_marketdata_schema.sql', '57442fc09339732e49df3356fa207bfa') ON CONFLICT DO NOTHING;
