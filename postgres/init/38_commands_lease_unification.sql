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
-- Fires BEFORE INSERT/UPDATE.  Two modes:
--   - INSERT: fill the missing side from whichever side was supplied.
--   - UPDATE: propagate changes — if the caller updated one side, mirror to
--     the other.  Uses IS DISTINCT FROM OLD to detect which side was modified.
--     This is critical for PR-β consumers that update only `state` (claim →
--     PROCESSING; complete → DONE/FAILED) — the trigger must propagate to
--     `status` so the queue-poller stays in sync.
-- payload.tradeid disambiguation uses the JSONB extractor `->>'tradeid'` (not
-- a substring LIKE on the text representation) so nested keys don't false-match.
CREATE OR REPLACE FUNCTION commands_shape_sync_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        -- ─── INSERT: fill missing side ───

        -- action ↔ command
        IF NEW.action IS NOT NULL AND NEW.command IS NULL THEN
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
            NEW.action := CASE NEW.command
                WHEN 'pause'               THEN 'PAUSE_ENTRIES'
                WHEN 'resume'              THEN 'RESUME_ENTRIES'
                WHEN 'force_exit' THEN
                    CASE WHEN (NEW.payload->>'tradeid') = 'all'
                         THEN 'CLOSE_ALL'
                         ELSE 'CLOSE_POSITION'
                    END
                WHEN 'trigger_calibration' THEN 'TRIGGER_CALIBRATION'
                WHEN 'reset_halt'          THEN 'RESET_CIRCUIT_BREAKER'
                ELSE upper(NEW.command)
            END;
        END IF;

        -- state ↔ status
        IF NEW.state IS NOT NULL AND NEW.status IS NULL THEN
            NEW.status := lower(NEW.state);
        END IF;
        IF NEW.status IS NOT NULL AND NEW.state IS NULL THEN
            NEW.state := upper(NEW.status);
        END IF;

        -- created_ts ↔ issued_at
        IF NEW.created_ts IS NOT NULL AND NEW.issued_at IS NULL THEN
            NEW.issued_at := EXTRACT(EPOCH FROM NEW.created_ts);
        END IF;
        IF NEW.issued_at IS NOT NULL AND NEW.created_ts IS NULL THEN
            NEW.created_ts := to_timestamp(NEW.issued_at);
        END IF;

        -- processed_ts ↔ completed_at
        IF NEW.processed_ts IS NOT NULL AND NEW.completed_at IS NULL THEN
            NEW.completed_at := EXTRACT(EPOCH FROM NEW.processed_ts);
        END IF;
        IF NEW.completed_at IS NOT NULL AND NEW.processed_ts IS NULL THEN
            NEW.processed_ts := to_timestamp(NEW.completed_at);
        END IF;

        -- lease_expires_ts ↔ lease_expires_ts_unix
        IF NEW.lease_expires_ts IS NOT NULL AND NEW.lease_expires_ts_unix IS NULL THEN
            NEW.lease_expires_ts_unix := EXTRACT(EPOCH FROM NEW.lease_expires_ts);
        END IF;
        IF NEW.lease_expires_ts_unix IS NOT NULL AND NEW.lease_expires_ts IS NULL THEN
            NEW.lease_expires_ts := to_timestamp(NEW.lease_expires_ts_unix);
        END IF;

        -- result_msg ↔ error_detail
        IF NEW.result_msg IS NOT NULL AND NEW.error_detail IS NULL THEN
            NEW.error_detail := NEW.result_msg;
        END IF;
        IF NEW.error_detail IS NOT NULL AND NEW.result_msg IS NULL THEN
            NEW.result_msg := NEW.error_detail;
        END IF;

    ELSIF TG_OP = 'UPDATE' THEN
        -- ─── UPDATE: propagate changed side to the other ───
        -- IS DISTINCT FROM treats NULL symmetrically.  If the caller explicitly
        -- SET a column to NULL, we preserve the OTHER side (don't cascade NULL).

        -- action ↔ command
        IF NEW.action IS DISTINCT FROM OLD.action THEN
            IF NEW.action IS NOT NULL THEN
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
        ELSIF NEW.command IS DISTINCT FROM OLD.command THEN
            IF NEW.command IS NOT NULL THEN
                NEW.action := CASE NEW.command
                    WHEN 'pause'               THEN 'PAUSE_ENTRIES'
                    WHEN 'resume'              THEN 'RESUME_ENTRIES'
                    WHEN 'force_exit' THEN
                        CASE WHEN (NEW.payload->>'tradeid') = 'all'
                             THEN 'CLOSE_ALL'
                             ELSE 'CLOSE_POSITION'
                        END
                    WHEN 'trigger_calibration' THEN 'TRIGGER_CALIBRATION'
                    WHEN 'reset_halt'          THEN 'RESET_CIRCUIT_BREAKER'
                    ELSE upper(NEW.command)
                END;
            END IF;
        END IF;

        -- state ↔ status
        IF NEW.state IS DISTINCT FROM OLD.state THEN
            IF NEW.state IS NOT NULL THEN
                NEW.status := lower(NEW.state);
            END IF;
        ELSIF NEW.status IS DISTINCT FROM OLD.status THEN
            IF NEW.status IS NOT NULL THEN
                NEW.state := upper(NEW.status);
            END IF;
        END IF;

        -- created_ts ↔ issued_at
        IF NEW.created_ts IS DISTINCT FROM OLD.created_ts THEN
            IF NEW.created_ts IS NOT NULL THEN
                NEW.issued_at := EXTRACT(EPOCH FROM NEW.created_ts);
            END IF;
        ELSIF NEW.issued_at IS DISTINCT FROM OLD.issued_at THEN
            IF NEW.issued_at IS NOT NULL THEN
                NEW.created_ts := to_timestamp(NEW.issued_at);
            END IF;
        END IF;

        -- processed_ts ↔ completed_at
        IF NEW.processed_ts IS DISTINCT FROM OLD.processed_ts THEN
            IF NEW.processed_ts IS NOT NULL THEN
                NEW.completed_at := EXTRACT(EPOCH FROM NEW.processed_ts);
            END IF;
        ELSIF NEW.completed_at IS DISTINCT FROM OLD.completed_at THEN
            IF NEW.completed_at IS NOT NULL THEN
                NEW.processed_ts := to_timestamp(NEW.completed_at);
            END IF;
        END IF;

        -- lease_expires_ts ↔ lease_expires_ts_unix
        IF NEW.lease_expires_ts IS DISTINCT FROM OLD.lease_expires_ts THEN
            IF NEW.lease_expires_ts IS NOT NULL THEN
                NEW.lease_expires_ts_unix := EXTRACT(EPOCH FROM NEW.lease_expires_ts);
            END IF;
        ELSIF NEW.lease_expires_ts_unix IS DISTINCT FROM OLD.lease_expires_ts_unix THEN
            IF NEW.lease_expires_ts_unix IS NOT NULL THEN
                NEW.lease_expires_ts := to_timestamp(NEW.lease_expires_ts_unix);
            END IF;
        END IF;

        -- result_msg ↔ error_detail
        IF NEW.result_msg IS DISTINCT FROM OLD.result_msg THEN
            IF NEW.result_msg IS NOT NULL THEN
                NEW.error_detail := NEW.result_msg;
            END IF;
        ELSIF NEW.error_detail IS DISTINCT FROM OLD.error_detail THEN
            IF NEW.error_detail IS NOT NULL THEN
                NEW.result_msg := NEW.error_detail;
            END IF;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

-- Step 4.5: CHECK constraints on the canonical state-machine enum values.
-- Idempotent via NOT EXISTS pre-check (ADD CONSTRAINT doesn't support IF NOT EXISTS).
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_commands_state_valid' AND conrelid = 'commands'::regclass
    ) THEN
        ALTER TABLE commands ADD CONSTRAINT chk_commands_state_valid
            CHECK (state IN ('PENDING','PROCESSING','DONE','FAILED'));
    END IF;
END $$;

DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_commands_status_valid' AND conrelid = 'commands'::regclass
    ) THEN
        ALTER TABLE commands ADD CONSTRAINT chk_commands_status_valid
            CHECK (status IS NULL OR status IN ('pending','processing','done','failed'));
    END IF;
END $$;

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
