-- 27_manager_tables.sql
-- AL-P2-CTRL-001 implementation: NUI manager-owned tables migrated from SQLite to PostgreSQL.
--
-- All timestamp fields use DOUBLE PRECISION (unix epoch float) for compatibility
-- with Python code that uses time.time(). This matches the existing equity_snapshots
-- and live_trades conventions already in PG.
--
-- Table naming:
--   - strategies, equity_snapshots, metadata: no prefix (no PG conflict)
--   - nui_commands:        renamed from 'commands'       (conflicts with bridge commands table)
--   - nui_audit_log:       renamed from 'audit_log'      (conflicts with bridge audit_log table)
--   - nui_strategy_events: renamed from 'strategy_events' (conflicts with bridge strategy_events table)
--   - nui_logs:            renamed from 'logs'
--   - notification_events, pair_locks: no prefix (no PG conflict)
--
-- Idempotent: all CREATE TABLE/INDEX use IF NOT EXISTS.
-- Run after 02_permissions.sql (strategy_user role must exist).

-- ─── strategies ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS strategies (
    id               TEXT PRIMARY KEY,
    display_name     TEXT NOT NULL,
    version          TEXT,
    status           TEXT NOT NULL DEFAULT 'offline',
    mode             TEXT NOT NULL DEFAULT 'dry',
    venue            TEXT,
    initial_equity   DOUBLE PRECISION,
    equity_peak      DOUBLE PRECISION,
    peak_seeded_at   DOUBLE PRECISION,
    last_heartbeat   DOUBLE PRECISION,
    last_data_ts     DOUBLE PRECISION,
    registered_at    DOUBLE PRECISION,
    poll_interval_s  INTEGER NOT NULL DEFAULT 1800,
    data_interval_s  INTEGER NOT NULL DEFAULT 1800
);

-- ─── equity_snapshots ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS equity_snapshots (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    ts              DOUBLE PRECISION NOT NULL,
    ts_ns           BIGINT,
    equity          DOUBLE PRECISION NOT NULL,
    open_pnl        DOUBLE PRECISION NOT NULL DEFAULT 0,
    drawdown_pct    DOUBLE PRECISION,
    open_positions  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_equity_strategy_ts ON equity_snapshots (strategy_id, ts DESC);

-- ─── metadata ────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS metadata (
    strategy_id TEXT NOT NULL,
    key         TEXT NOT NULL,
    value       TEXT,
    updated_at  DOUBLE PRECISION,
    PRIMARY KEY (strategy_id, key)
);

-- ─── nui_commands ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS nui_commands (
    id               BIGSERIAL PRIMARY KEY,
    strategy_id      TEXT NOT NULL,
    command          TEXT NOT NULL,
    payload          TEXT,
    issued_at        DOUBLE PRECISION NOT NULL,
    acked_at         DOUBLE PRECISION,
    completed_at     DOUBLE PRECISION,
    status           TEXT NOT NULL DEFAULT 'pending',
    lease_expires_ts DOUBLE PRECISION,
    lease_id         TEXT,
    retry_count      INTEGER NOT NULL DEFAULT 0,
    error_detail     TEXT
);
CREATE INDEX IF NOT EXISTS idx_nui_commands_strategy_status ON nui_commands (strategy_id, status);

-- ─── pair_locks ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS pair_locks (
    id           BIGSERIAL PRIMARY KEY,
    strategy_id  TEXT NOT NULL,
    pair         TEXT NOT NULL,
    locked_until TEXT NOT NULL,
    reason       TEXT,
    side         TEXT NOT NULL DEFAULT 'both',
    created_at   DOUBLE PRECISION NOT NULL,
    is_active    INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_locks_active ON pair_locks (strategy_id, is_active);

-- ─── notification_events ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS notification_events (
    id          BIGSERIAL PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    event_type  TEXT NOT NULL,
    payload     TEXT NOT NULL,
    created_at  DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW()),
    sent_at     DOUBLE PRECISION,
    status      TEXT NOT NULL DEFAULT 'pending',
    retry_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_notif_pending ON notification_events (status, created_at);

-- ─── nui_strategy_events ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS nui_strategy_events (
    id          BIGSERIAL PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    event       TEXT NOT NULL,
    detail      TEXT,
    ts          DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW())
);
CREATE INDEX IF NOT EXISTS idx_nui_events_strategy_ts ON nui_strategy_events (strategy_id, ts DESC);

-- ─── nui_logs ────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS nui_logs (
    id          BIGSERIAL PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    ts          DOUBLE PRECISION NOT NULL,
    level       TEXT NOT NULL,
    message     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nui_logs_strategy_ts ON nui_logs (strategy_id, ts DESC);

-- ─── nui_audit_log ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS nui_audit_log (
    id          BIGSERIAL PRIMARY KEY,
    ts          DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW()),
    source      TEXT NOT NULL,
    actor       TEXT,
    strategy_id TEXT,
    action      TEXT NOT NULL,
    payload     TEXT,
    result      TEXT NOT NULL DEFAULT 'pending',
    detail      TEXT,
    command_id  BIGINT
);
CREATE INDEX IF NOT EXISTS idx_nui_audit_ts ON nui_audit_log (ts DESC);
CREATE INDEX IF NOT EXISTS idx_nui_audit_strategy ON nui_audit_log (strategy_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_nui_audit_source ON nui_audit_log (source, ts DESC);

-- ─── Permissions ─────────────────────────────────────────────────────────────
GRANT SELECT, INSERT, UPDATE ON
    strategies, equity_snapshots, metadata,
    nui_commands, pair_locks, notification_events,
    nui_strategy_events, nui_logs, nui_audit_log
TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

-- Audit log: append-only — no UPDATE, no DELETE (same integrity guarantee as audit_log bridge table)
REVOKE UPDATE, DELETE ON nui_audit_log FROM strategy_user;
-- Logs: append-only
REVOKE UPDATE, DELETE ON nui_logs FROM strategy_user;
-- Strategy events: append-only
REVOKE UPDATE, DELETE ON nui_strategy_events FROM strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('27_manager_tables.sql', '33659c41de6a549533afd92337458961') ON CONFLICT DO NOTHING;
