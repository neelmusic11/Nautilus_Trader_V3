-- 53_nt_core_portfolio_projection.sql
-- Durable projection tables for NautilusTrader core Portfolio, Position, and AccountState truth.
--
-- These tables let NUI read NT-core-derived accounting first while keeping
-- live_trades as the operator trade journal and fallback source.

CREATE TABLE IF NOT EXISTS nt_core_position_snapshots (
    id                  BIGSERIAL PRIMARY KEY,
    strategy_id          TEXT NOT NULL,
    account_id           TEXT,
    venue                TEXT NOT NULL DEFAULT 'BINANCE',
    instrument_id        TEXT NOT NULL,
    nt_position_id       TEXT NOT NULL,
    side                 TEXT NOT NULL,
    signed_qty           NUMERIC(30,12),
    quantity             NUMERIC(30,12),
    avg_px_open          NUMERIC(30,12),
    avg_px_close         NUMERIC(30,12),
    realized_pnl         NUMERIC(30,12),
    unrealized_pnl       NUMERIC(30,12),
    total_pnl            NUMERIC(30,12),
    notional_value       NUMERIC(30,12),
    pnl_currency         TEXT NOT NULL DEFAULT 'USDT',
    price_source         TEXT,
    is_open              BOOLEAN NOT NULL DEFAULT TRUE,
    is_stale             BOOLEAN NOT NULL DEFAULT FALSE,
    ts_event             BIGINT,
    ts_init              BIGINT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_nt_core_position_latest
    ON nt_core_position_snapshots (strategy_id, nt_position_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_nt_core_position_strategy_open
    ON nt_core_position_snapshots (strategy_id, instrument_id, created_at DESC)
    WHERE is_open = TRUE;

CREATE TABLE IF NOT EXISTS nt_core_closed_position_ledger (
    id                  BIGSERIAL PRIMARY KEY,
    strategy_id          TEXT NOT NULL,
    account_id           TEXT,
    venue                TEXT NOT NULL DEFAULT 'BINANCE',
    instrument_id        TEXT NOT NULL,
    nt_position_id       TEXT NOT NULL,
    opening_order_id     TEXT,
    closing_order_id     TEXT,
    side                 TEXT,
    peak_qty             NUMERIC(30,12),
    quantity             NUMERIC(30,12),
    avg_px_open          NUMERIC(30,12),
    avg_px_close         NUMERIC(30,12),
    realized_pnl         NUMERIC(30,12) NOT NULL,
    realized_return      NUMERIC(30,12),
    pnl_currency         TEXT NOT NULL DEFAULT 'USDT',
    commission_json      JSONB,
    adjustments_json     JSONB,
    ts_opened            BIGINT,
    ts_closed            BIGINT,
    ts_event             BIGINT NOT NULL,
    event_id             TEXT,
    source               TEXT NOT NULL DEFAULT 'nt_core_position_closed',
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (strategy_id, nt_position_id, ts_event, source)
);

CREATE INDEX IF NOT EXISTS idx_nt_core_closed_position_strategy_latest
    ON nt_core_closed_position_ledger (strategy_id, created_at DESC);

CREATE TABLE IF NOT EXISTS nt_core_portfolio_snapshots (
    id                  BIGSERIAL PRIMARY KEY,
    strategy_id          TEXT NOT NULL,
    account_id           TEXT,
    venue                TEXT NOT NULL DEFAULT 'BINANCE',
    currency             TEXT NOT NULL DEFAULT 'USDT',
    realized_pnl         NUMERIC(30,12) NOT NULL DEFAULT 0,
    unrealized_pnl       NUMERIC(30,12) NOT NULL DEFAULT 0,
    total_pnl            NUMERIC(30,12) NOT NULL DEFAULT 0,
    net_exposure         NUMERIC(30,12) NOT NULL DEFAULT 0,
    mark_value           NUMERIC(30,12),
    equity               NUMERIC(30,12),
    missing_price_count  INTEGER NOT NULL DEFAULT 0,
    stale                BOOLEAN NOT NULL DEFAULT FALSE,
    source               TEXT NOT NULL DEFAULT 'nt_core_portfolio',
    ts_calculated        BIGINT NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_nt_core_portfolio_latest
    ON nt_core_portfolio_snapshots (strategy_id, currency, created_at DESC);

CREATE TABLE IF NOT EXISTS nt_core_account_snapshots (
    id                  BIGSERIAL PRIMARY KEY,
    strategy_id          TEXT NOT NULL,
    account_id           TEXT NOT NULL,
    venue                TEXT NOT NULL DEFAULT 'BINANCE',
    account_type         TEXT,
    currency             TEXT NOT NULL DEFAULT 'USDT',
    balance_total        NUMERIC(30,12),
    balance_free         NUMERIC(30,12),
    balance_locked       NUMERIC(30,12),
    margin_init          NUMERIC(30,12),
    margin_maint         NUMERIC(30,12),
    equity               NUMERIC(30,12),
    source               TEXT NOT NULL DEFAULT 'nt_core_account_state',
    ts_event             BIGINT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_nt_core_account_latest
    ON nt_core_account_snapshots (venue, account_id, currency, created_at DESC);

GRANT SELECT, INSERT, UPDATE ON nt_core_position_snapshots TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON nt_core_closed_position_ledger TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON nt_core_portfolio_snapshots TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON nt_core_account_snapshots TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('53_nt_core_portfolio_projection.sql', 'ca5ab931957137c22448415d16141b42') ON CONFLICT DO NOTHING;
