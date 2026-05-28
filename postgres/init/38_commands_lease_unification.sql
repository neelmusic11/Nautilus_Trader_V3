-- 38_commands_lease_unification.sql — A3.T5-α (PR α): unify `commands` table shape
-- with `nui_commands` as the first step toward retiring the dual-bus topology.
--
-- ─── Forensic background ────────────────────────────────────────────────────
-- Two PG command tables coexist today:
--   - commands       (Sprint-0 design, 01_schema.sql) — half-wired state machine;
--                     written only by enqueue_durable_command; read only by the
--                     list_commands UI history view.
--   - nui_commands   (AL-P2-CTRL-001 era, 27_manager_tables.sql; commit 9d91bc6,
--                     2026-04-25) — operational queue with lease semantics;
--                     written by Telegram bot + manager-UI mirror; polled by SDK
--                     client (5s) + NS bridge (30s).
-- The two-table state arose because AL-P2-CTRL-001's SQLite→PG cutover renamed
-- NUI's `commands` table to `nui_commands` to avoid collision with the existing
-- `commands` table. Unification was deferred indefinitely.
-- See ~/.claude/projects/-home-neelesh/memory/project_a3_t5_forensic_2026_05_28.md
-- for the full chronology + unified-on-Sprint-0 solution.
--
-- ─── A3.T5 phased plan ──────────────────────────────────────────────────────
-- PR α (this file): schema-only changes. Add nui_commands-shape columns to the
--                   `commands` table + bidirectional sync trigger so old code
--                   (writing action/state/created_ts) and new code (writing
--                   command/status/issued_at) both work atomically. No code
--                   change in this PR.
-- PR β:             migrate producers (enqueue_durable_command, kill_switch_atomic,
--                   _queue_command, Telegram-bot) to write `commands` with the
--                   new-shape columns; migrate consumers (NS bridge,
--                   SDK client) to poll `commands` instead of `nui_commands`;
--                   wire the Sprint-6 state machine fully
--                   (PENDING → PROCESSING → DONE/FAILED).
-- PR γ:             add LISTEN/NOTIFY push delivery via channel `cmd_pending`;
--                   tighten safety polls to 5s.
-- PR δ:             drop `nui_commands` table + sync trigger + old-shape columns.
--
-- ─── Strategy: additive columns + bidirectional sync trigger ────────────────
-- - Existing columns kept (action, state, created_ts, processed_ts,
--   lease_expires_ts, result_msg) — old producers/consumers keep working.
-- - New columns added (command, status, issued_at, acked_at, completed_at,
--   lease_expires_ts_unix, lease_id, retry_count, error_detail) matching the
--   nui_commands shape exactly.
-- - BEFORE INSERT/UPDATE trigger keeps both shapes in sync atomically.
-- - Backfill existing rows so the trigger invariant holds from migration time.
--
-- Idempotent: all ALTER/CREATE use IF NOT EXISTS / OR REPLACE. Safe to re-run.

BEGIN;

-- Step 1: Add new-shape columns (all nullable; sync trigger populates from old shape)
ALTER TABLE commands
  ADD COLUMN IF NOT EXISTS command                TEXT,
  ADD COLUMN IF NOT EXISTS status                 TEXT,
  ADD COLUMN IF NOT EXISTS issued_at              DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS acked_at               DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS completed_at           DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS lease_expires_ts_unix  DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS lease_id               TEXT,
  ADD COLUMN IF NOT EXISTS retry_count            INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS error_detail           TEXT;

-- Step 2: Relax NOT NULL on action so PR-β producers can omit it (sync trigger fills)
ALTER TABLE commands ALTER COLUMN action DROP NOT NULL;

-- Step 3: Index on new-shape (strategy_id, status='pending') —
--         mirrors idx_nui_commands_strategy_status on the other table.
CREATE INDEX IF NOT EXISTS idx_commands_strategy_status
  ON commands (strategy_id, status)
  WHERE status = 'pending';

-- Step 4: Bidirectional sync trigger function.
-- Fires BEFORE INSERT/UPDATE.  Idempotent — if both shapes are already filled,
-- it leaves them alone.  If one is filled, fills the other.
CREATE OR REPLACE FUNCTION commands_shape_sync_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    -- ─── action ↔ command ───
    IF NEW.action IS NOT NULL AND NEW.command IS NULL THEN
        -- Forward: existing producers write UPPERCASE action enum.
        NEW.command := CASE NEW.action
            WHEN 'PAUSE_ENTRIES'         THEN 'pause'
            WHEN 'RESUME_ENTRIES'        THEN 'resume'
            WHEN 'CLOSE_ALL'             THEN 'force_exit'
            WHEN 'CLOSE_POSITION'        THEN 'force_exit'
            WHEN 'TRIGGER_CALIBRATION'   THEN 'trigger_calibration'
            WHEN 'RESET_CIRCUIT_BREAKER' THEN 'reset_halt'
            ELSE lower(NEW.action)
        END;
    END IF;

    IF NEW.command IS NOT NULL AND NEW.action IS NULL THEN
        -- Reverse: PR-β producers write lowercase command; reconstruct UPPERCASE
        -- action via the inverse mapping. CLOSE_ALL vs CLOSE_POSITION is
        -- disambiguated by payload.tradeid (matches the _runtime_command_from_action
        -- logic in nui/manager/commands.py).
        NEW.action := CASE NEW.command
            WHEN 'pause'               THEN 'PAUSE_ENTRIES'
            WHEN 'resume'              THEN 'RESUME_ENTRIES'
            WHEN 'force_exit' THEN
                CASE
                    WHEN NEW.payload IS NOT NULL
                     AND (NEW.payload::text LIKE '%"tradeid":"all"%'
                          OR NEW.payload::text LIKE '%"tradeid": "all"%')
                    THEN 'CLOSE_ALL'
                    ELSE 'CLOSE_POSITION'
                END
            WHEN 'trigger_calibration' THEN 'TRIGGER_CALIBRATION'
            WHEN 'reset_halt'          THEN 'RESET_CIRCUIT_BREAKER'
            ELSE upper(NEW.command)
        END;
    END IF;

    -- ─── state ↔ status ───
    -- state values: PENDING/PROCESSING/DONE/FAILED.  status values: lowercase.
    IF NEW.state IS NOT NULL AND NEW.status IS NULL THEN
        NEW.status := lower(NEW.state);
    END IF;
    IF NEW.status IS NOT NULL AND NEW.state IS NULL THEN
        NEW.state := upper(NEW.status);
    END IF;

    -- ─── created_ts ↔ issued_at ───
    IF NEW.created_ts IS NOT NULL AND NEW.issued_at IS NULL THEN
        NEW.issued_at := EXTRACT(EPOCH FROM NEW.created_ts);
    END IF;
    IF NEW.issued_at IS NOT NULL AND NEW.created_ts IS NULL THEN
        NEW.created_ts := to_timestamp(NEW.issued_at);
    END IF;

    -- ─── processed_ts ↔ completed_at ───
    IF NEW.processed_ts IS NOT NULL AND NEW.completed_at IS NULL THEN
        NEW.completed_at := EXTRACT(EPOCH FROM NEW.processed_ts);
    END IF;
    IF NEW.completed_at IS NOT NULL AND NEW.processed_ts IS NULL THEN
        NEW.processed_ts := to_timestamp(NEW.completed_at);
    END IF;

    -- ─── lease_expires_ts ↔ lease_expires_ts_unix ───
    IF NEW.lease_expires_ts IS NOT NULL AND NEW.lease_expires_ts_unix IS NULL THEN
        NEW.lease_expires_ts_unix := EXTRACT(EPOCH FROM NEW.lease_expires_ts);
    END IF;
    IF NEW.lease_expires_ts_unix IS NOT NULL AND NEW.lease_expires_ts IS NULL THEN
        NEW.lease_expires_ts := to_timestamp(NEW.lease_expires_ts_unix);
    END IF;

    -- ─── result_msg ↔ error_detail ───
    -- Conceptually different (result_msg = success-or-failure message;
    -- error_detail = failure-only).  During transition we mirror them so the
    -- list_commands UI view keeps showing whichever the writer set.  PR δ
    -- retires result_msg.
    IF NEW.result_msg IS NOT NULL AND NEW.error_detail IS NULL THEN
        NEW.error_detail := NEW.result_msg;
    END IF;
    IF NEW.error_detail IS NOT NULL AND NEW.result_msg IS NULL THEN
        NEW.result_msg := NEW.error_detail;
    END IF;

    RETURN NEW;
END;
$$;

-- Step 5: Apply sync trigger
DROP TRIGGER IF EXISTS commands_shape_sync ON commands;
CREATE TRIGGER commands_shape_sync
    BEFORE INSERT OR UPDATE ON commands
    FOR EACH ROW EXECUTE FUNCTION commands_shape_sync_trigger();

-- Step 6: Backfill existing rows.  The trigger fires on UPDATE so a no-op
-- self-SET suffices to populate the new-shape columns for any pre-existing rows.
-- Only updates rows where the new-shape columns are still NULL (idempotent).
UPDATE commands
   SET state = state
 WHERE command IS NULL
    OR status IS NULL
    OR issued_at IS NULL;

COMMIT;

-- Step 7: schema_migrations ledger entry.  A2.T3's init-db.sh wrapper writes
-- this with a SHA-256 checksum on each apply; the inline INSERT below is a
-- defensive fallback in case this file is applied via a different mechanism
-- (e.g. manual psql run before A2.T3's wrapper ships on main).
-- Guarded by table-existence check because A2.T3 ships the schema_migrations
-- table itself; without that PR, the table doesn't exist yet on main.
DO $$ BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class
        WHERE relname = 'schema_migrations' AND relkind = 'r'
    ) THEN
        INSERT INTO schema_migrations (filename, checksum)
        VALUES (
            '38_commands_lease_unification.sql',
            'inline-placeholder-recomputed-by-init-db-sh'
        ) ON CONFLICT (filename) DO NOTHING;
    END IF;
END $$;
