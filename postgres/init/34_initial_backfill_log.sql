-- 34_initial_backfill_log.sql
-- Sentinel table for one-shot operational tasks that must run exactly once
-- on a fresh deployment (currently: initial_historical_backfill).
--
-- Why a dedicated table rather than dba_migration_log (init/12):
--   dba_migration_log holds historical "migrate from SQLite to PG" checkpoints
--   (C0..C8) seeded via INSERT … ON CONFLICT DO NOTHING. Reusing it would
--   muddle two unrelated event streams. This table is for operational
--   bootstrap tasks specific to fresh deployments.
--
-- Schema:
--   name          — task identifier (e.g. 'initial_historical_backfill')
--   status        — pending | in_progress | completed | failed
--   started_ts    — when this attempt began
--   completed_ts  — when it finished successfully (NULL on failure)
--   notes         — JSON or free-text record of what was loaded / why it failed
--   operator      — who or what ran it (e.g. 'data-updater-startup', 'manual')

CREATE TABLE IF NOT EXISTS initial_backfill_log (
    name          TEXT        PRIMARY KEY,
    status        TEXT        NOT NULL DEFAULT 'pending'
                              CHECK (status IN ('pending', 'in_progress', 'completed', 'failed')),
    started_ts    TIMESTAMPTZ,
    completed_ts  TIMESTAMPTZ,
    notes         TEXT,
    operator      TEXT        NOT NULL DEFAULT 'system'
);

-- We do NOT pre-seed any rows here. The worker script INSERTs its own
-- row when it starts, so the absence of a row means "never attempted"
-- — the cleanest signal for the gate logic to detect a fresh deployment.

INSERT INTO schema_migrations(filename, checksum) VALUES ('34_initial_backfill_log.sql', 'ba70983f6301746b9186778d5bd19ac9') ON CONFLICT DO NOTHING;
