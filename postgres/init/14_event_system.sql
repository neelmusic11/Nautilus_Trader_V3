-- 14_event_system.sql
-- Redis → PG consolidation: replaces Redis pub/sub (nautilus:events channel)
-- and Redis key-value (risk:{sid}:peak, risk:{sid}:halted) with PG tables
-- + LISTEN/NOTIFY.
--
-- Run against the 'trading_ops' database:
--   psql -U nautilus_user -d trading_ops -f 14_event_system.sql
--
-- Idempotent: all CREATE TABLE/INDEX/FUNCTION use IF NOT EXISTS / OR REPLACE.

-- ─── strategy_events — REMOVED (Plan 14 S3 cutover, 2026-06-11) ──────────────
-- strategy_events + notify_strategy_event() + trg_strategy_event_notify folded
-- into the unified `events` table (43_events_unified.sql). The 4 PG triggers in
-- 15_event_triggers.sql now INSERT INTO events(category='strategy', …) and
-- events' notify_event() forwards the same 'nautilus_events' envelope. See
-- 14b §7/§8. This file now owns only risk_state.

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


-- ─── Event retention helper — REMOVED (Plan 14 S3 cutover) ───────────────────
-- prune_strategy_events() is gone with strategy_events; events retention is owned
-- by prune_operational_logs() (42_operational_log_retention.sql), which now prunes
-- the `events` table per category. (42 already DROPs the old prune_strategy_events.)

INSERT INTO schema_migrations(filename, checksum) VALUES ('14_event_system.sql', '32f8f86cc7458d3e663daa5347f9e2d8') ON CONFLICT DO NOTHING;
