-- 50_strategy_instrument_claims.sql
-- Durable explicit external_order_claims ownership ledger.
--
-- Dynamic-universe strategies cannot safely "claim all" instruments in a
-- shared futures account. This table lets an operator or future reconciler
-- declare exact full InstrumentId claims (e.g. BTCUSDT-PERP.BINANCE) for a
-- strategy. The runner treats active conflicts across strategies as a
-- fail-closed boot error.

CREATE TABLE IF NOT EXISTS strategy_instrument_claims (
    strategy_id    TEXT NOT NULL,
    instrument_id  TEXT NOT NULL,
    account_type   TEXT NOT NULL DEFAULT 'futures',
    venue          TEXT NOT NULL DEFAULT 'BINANCE',
    source         TEXT NOT NULL DEFAULT 'operator',
    active         BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    note           TEXT,
    PRIMARY KEY (strategy_id, instrument_id)
);

CREATE INDEX IF NOT EXISTS idx_strategy_instrument_claims_active_instrument
    ON strategy_instrument_claims (instrument_id)
    WHERE active IS TRUE;

CREATE UNIQUE INDEX IF NOT EXISTS uq_strategy_instrument_claims_one_active_owner
    ON strategy_instrument_claims (instrument_id)
    WHERE active IS TRUE;

INSERT INTO schema_migrations(filename, checksum) VALUES ('50_strategy_instrument_claims.sql', 'f8afe3a33bd8e973ea2643067bde4089') ON CONFLICT DO NOTHING;
