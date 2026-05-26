-- 28_telegram_relay_tables.sql
-- Adds the two tables the V3 telegram-relay port (B1) needs that don't already
-- exist in the V3 schema:
--   - command_log:  durable lifecycle record for every operator-issued command
--                   (NTI-062). Mirrors V2's on-demand SQLite command_log.
--   - relay_state:  single-row kv table for relay-internal persistence
--                   (Telegram getUpdates offset).
-- The relay writes its other state to existing V3 tables:
--   nui_commands         (strategy command queue — schema matches V2 exactly)
--   nui_audit_log        (audit trail — schema matches V2 exactly)
--   notification_events  (outbound Telegram delivery — V3 native; severity +
--                         error_msg packed into payload JSON)
--   strategies           (registry; ids enumerated for broadcast commands)
--   metadata             (kv per-strategy reads — e.g. account_margin_used)

CREATE TABLE IF NOT EXISTS command_log (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT,
    command         TEXT NOT NULL,
    params          TEXT,
    source          TEXT NOT NULL DEFAULT 'telegram',
    actor           TEXT,
    state           TEXT NOT NULL DEFAULT 'sent',  -- 'sent' | 'failed' | 'acked' | 'completed'
    created_ts      DOUBLE PRECISION NOT NULL,
    sent_ts         DOUBLE PRECISION,
    result          TEXT,
    error_msg       TEXT,
    commands_row_id BIGINT
);
CREATE INDEX IF NOT EXISTS idx_command_log_strategy ON command_log (strategy_id, created_ts DESC);
CREATE INDEX IF NOT EXISTS idx_command_log_state    ON command_log (state, created_ts DESC);

CREATE TABLE IF NOT EXISTS relay_state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Permissions: grants are defined in 23_strategy_events_permissions.sql
-- (covers ALL TABLES IN SCHEMA public). No grant needed here.

INSERT INTO schema_migrations(filename, checksum) VALUES ('28_telegram_relay_tables.sql', 'aa06aa61976dba59aae3a99257699293') ON CONFLICT DO NOTHING;
