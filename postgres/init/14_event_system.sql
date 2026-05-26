-- 14_event_system.sql
-- Redis → PG consolidation: replaces Redis pub/sub (nautilus:events channel)
-- and Redis key-value (risk:{sid}:peak, risk:{sid}:halted) with PG tables
-- + LISTEN/NOTIFY.
--
-- Run against the 'trading_ops' database:
--   psql -U nautilus_user -d trading_ops -f 14_event_system.sql
--
-- Idempotent: all CREATE TABLE/INDEX/FUNCTION use IF NOT EXISTS / OR REPLACE.

-- ─── strategy_events ────────────────────────────────────────────────────────
-- Durable event log replacing Redis pub/sub on "nautilus:events" channel.
-- Strategies INSERT; relay and manager LISTEN on 'nautilus_events' channel.
-- The AFTER INSERT trigger fires pg_notify() with the full JSON envelope,
-- matching the exact schema consumers already expect from Redis.
--
-- Retention: rows older than 7 days should be pruned by a scheduled job.
-- Events are operational telemetry, not long-term audit data.

CREATE TABLE IF NOT EXISTS strategy_events (
    id              BIGSERIAL       PRIMARY KEY,
    strategy_id     TEXT            NOT NULL,
    event_type      TEXT            NOT NULL,
    payload         JSONB           NOT NULL DEFAULT '{}',
    ts              DOUBLE PRECISION NOT NULL,    -- Unix epoch (time.time())
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_se_strategy_ts
    ON strategy_events (strategy_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_se_event_type
    ON strategy_events (event_type, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_se_created_at
    ON strategy_events (created_at);

-- Auto-NOTIFY on insert: fires pg_notify('nautilus_events', <full envelope JSON>).
-- The payload column stores the complete envelope (strategy_id, venue, dry_run,
-- event, ts, data) — same structure as the old Redis message — so consumers
-- parse it identically.
--
-- PG NOTIFY payload limit is 8000 bytes. Our events are typically 200-2000
-- bytes. UPNL_TICK with 50 positions would be ~5KB — still within limit.
-- If payload exceeds 8000 bytes, the trigger silently truncates to avoid
-- blocking the INSERT. Consumers can fall back to table queries.

CREATE OR REPLACE FUNCTION notify_strategy_event()
RETURNS TRIGGER AS $$
DECLARE
    _payload TEXT;
BEGIN
    _payload := NEW.payload::text;
    -- Guard against oversized payloads (PG NOTIFY limit ~8000 bytes).
    -- INSERT always succeeds; NOTIFY is best-effort.
    IF length(_payload) <= 7900 THEN
        PERFORM pg_notify('nautilus_events', _payload);
    ELSE
        PERFORM pg_notify('nautilus_events', json_build_object(
            'id', NEW.id,
            'event', NEW.event_type,
            'strategy_id', NEW.strategy_id,
            'ts', NEW.ts,
            'truncated', true
        )::text);
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- PG 14+ CREATE OR REPLACE TRIGGER is idempotent AND survives a function-
-- signature/return-type change in notify_strategy_event() without the
-- DROP+CREATE race (the prior DROP TRIGGER IF EXISTS ... CREATE TRIGGER
-- pattern would fail the CREATE half if the function's return-type
-- changed between deploys, aborting under ON_ERROR_STOP=1). (A2.T3
-- Commit 0 fix.)
CREATE OR REPLACE TRIGGER trg_strategy_event_notify
    AFTER INSERT ON strategy_events
    FOR EACH ROW EXECUTE FUNCTION notify_strategy_event();


-- ─── risk_state ─────────────────────────────────────────────────────────────
-- Replaces Redis keys risk:{sid}:peak and risk:{sid}:halted.
-- Persists drawdown high-water mark and kill-switch flag across container
-- restarts. Strategies UPSERT on state changes; read on on_start().

CREATE TABLE IF NOT EXISTS risk_state (
    strategy_id     TEXT            PRIMARY KEY,
    peak_equity     DOUBLE PRECISION,
    halted          BOOLEAN         NOT NULL DEFAULT FALSE,
    updated_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);


-- ─── Event retention helper ─────────────────────────────────────────────────
-- Call periodically (e.g. daily cron or from relay startup):
--   SELECT prune_strategy_events(7);
-- Deletes events older than N days. Returns count of deleted rows.

CREATE OR REPLACE FUNCTION prune_strategy_events(retention_days INT DEFAULT 7)
RETURNS BIGINT AS $$
DECLARE
    _deleted BIGINT;
BEGIN
    DELETE FROM strategy_events
    WHERE created_at < NOW() - (retention_days || ' days')::INTERVAL;
    GET DIAGNOSTICS _deleted = ROW_COUNT;
    RETURN _deleted;
END;
$$ LANGUAGE plpgsql;

INSERT INTO schema_migrations(filename, checksum) VALUES ('14_event_system.sql', 'd1f79aa2a7ac62a010d033163a172340') ON CONFLICT DO NOTHING;
