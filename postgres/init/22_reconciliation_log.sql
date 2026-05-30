-- AL-P1-RECON-002: Three-way Binance/NT/PG position reconciliation.
-- Safe/additive: adds reconciliation projection columns and an append-only log.

ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS recon_status TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS recon_ts TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_live_trades_recon_status
    ON live_trades (strategy_id, recon_status, recon_ts DESC);

CREATE TABLE IF NOT EXISTS reconciliation_log (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    cycle_id        TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    direction       TEXT NOT NULL,
    action_type     TEXT NOT NULL,
    severity        TEXT NOT NULL DEFAULT 'INFO',
    binance_state   JSONB,
    pg_state        JSONB,
    nt_state        JSONB,
    expected_update JSONB,
    resolved        BOOLEAN NOT NULL DEFAULT TRUE,
    reason          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_reconciliation_log_strategy
    ON reconciliation_log (strategy_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_reconciliation_log_cycle
    ON reconciliation_log (cycle_id);
CREATE INDEX IF NOT EXISTS idx_reconciliation_log_action
    ON reconciliation_log (action_type, severity, created_at DESC);

CREATE OR REPLACE FUNCTION notify_reconciliation_log() RETURNS trigger AS $$
BEGIN
    PERFORM pg_notify('nautilus_events', json_build_object(
        'type', 'RECONCILIATION_LOG',
        'strategy_id', NEW.strategy_id,
        'cycle_id', NEW.cycle_id,
        'symbol', NEW.symbol,
        'direction', NEW.direction,
        'action_type', NEW.action_type,
        'severity', NEW.severity,
        'resolved', NEW.resolved,
        'reason', COALESCE(NEW.reason, ''),
        'ts', extract(epoch from NEW.created_at)::bigint
    )::text);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_reconciliation_log ON reconciliation_log;
CREATE TRIGGER trg_reconciliation_log
    AFTER INSERT ON reconciliation_log
    FOR EACH ROW EXECUTE FUNCTION notify_reconciliation_log();

GRANT SELECT, INSERT, UPDATE ON reconciliation_log TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'trading_ops_writer') THEN
        GRANT SELECT ON reconciliation_log TO trading_ops_writer;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nautilus_user') THEN
        GRANT SELECT ON reconciliation_log TO nautilus_user;
    END IF;
END;
$$;

INSERT INTO schema_migrations(filename, checksum) VALUES ('22_reconciliation_log.sql', 'df2000d0e363a0a5735cc96ca25a9642') ON CONFLICT DO NOTHING;
