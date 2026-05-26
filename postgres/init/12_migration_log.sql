-- 12_migration_log.sql
-- DBA C0: migration progress tracking table.
-- Run against the 'nautilus' database (the existing one — accessible immediately).
--
--   psql -U nautilus_user -d nautilus -f 12_migration_log.sql

CREATE TABLE IF NOT EXISTS dba_migration_log (
    checkpoint      TEXT            PRIMARY KEY,  -- 'C0','C1',...'C8'
    status          TEXT            NOT NULL DEFAULT 'pending',
    -- pending | in_progress | complete | failed | rolled_back
    started_ts      TIMESTAMPTZ,
    completed_ts    TIMESTAMPTZ,
    rows_migrated   BIGINT,
    notes           TEXT,
    operator        TEXT            NOT NULL DEFAULT 'system'
);

-- Seed the checkpoint rows so they exist from the start
INSERT INTO dba_migration_log (checkpoint, status, notes) VALUES
    ('C0', 'in_progress',  'Governance freeze, artifact shells, baseline capture'),
    ('C1', 'pending',      'TimescaleDB marketdata DB created'),
    ('C2', 'pending',      'SQLite→PG backfill: candles + funding_rates + market_caps'),
    ('C3', 'pending',      'SQLite→PG backfill: trading state + Redis equity wiring'),
    ('C4', 'pending',      'Dual-write mode: all transactional tables'),
    ('C5', 'pending',      'Read migration: strategies read candles from PG'),
    ('C6', 'pending',      'ClickHouse sync source switch + unhealthy fix'),
    ('C7', 'pending',      'SQLite retirement'),
    ('C8', 'pending',      'Final validation and close')
ON CONFLICT (checkpoint) DO NOTHING;

INSERT INTO schema_migrations(filename, checksum) VALUES ('12_migration_log.sql', 'bcac07f79da3581ac14f61fdb2059ea1') ON CONFLICT DO NOTHING;
