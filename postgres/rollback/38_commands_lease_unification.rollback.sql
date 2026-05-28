-- Rollback for 38_commands_lease_unification.sql — A3.T5-α (PR α).
--
-- Removes the sync trigger + sync-trigger function + index + all new-shape
-- columns from the `commands` table.  Restores NOT NULL on `action`.
-- Old-shape columns (action, state, created_ts, processed_ts, lease_expires_ts,
-- result_msg) are PRESERVED — they were never modified by the forward migration.
--
-- WARNING: do not run this rollback while PR β producers or consumers are
-- running.  PR β reads the new-shape columns directly.  This rollback assumes
-- the deployment has reverted to pre-PR-β state.  After PR β, use the dedicated
-- PR-β rollback which restores old-shape writes/reads BEFORE dropping the
-- new-shape columns.
--
-- Pre-rollback checklist:
--   - No active PR-β producer (verify with grep for "INSERT INTO commands" sites)
--   - No active PR-β consumer (NS bridge + SDK client polling commands.command/status)
--   - All rows must have non-NULL action (forward migration's sync trigger
--     guarantees this).  Verify:  SELECT COUNT(*) FROM commands WHERE action IS NULL;
--     Expected: 0.  If non-zero, surface to operator before continuing.

BEGIN;

-- Step 1: Drop CHECK constraints (added in audit-fix commit on PR α)
ALTER TABLE commands DROP CONSTRAINT IF EXISTS chk_commands_status_valid;
ALTER TABLE commands DROP CONSTRAINT IF EXISTS chk_commands_state_valid;

-- Step 2: Drop trigger
DROP TRIGGER IF EXISTS commands_shape_sync ON commands;

-- Step 3: Drop trigger function
DROP FUNCTION IF EXISTS commands_shape_sync_trigger();

-- Step 4: Drop new-shape index
DROP INDEX IF EXISTS idx_commands_strategy_status;

-- Step 4: Drop new-shape columns (in reverse-add order for symmetry)
ALTER TABLE commands DROP COLUMN IF EXISTS error_detail;
ALTER TABLE commands DROP COLUMN IF EXISTS retry_count;
ALTER TABLE commands DROP COLUMN IF EXISTS lease_id;
ALTER TABLE commands DROP COLUMN IF EXISTS lease_expires_ts_unix;
ALTER TABLE commands DROP COLUMN IF EXISTS completed_at;
ALTER TABLE commands DROP COLUMN IF EXISTS acked_at;
ALTER TABLE commands DROP COLUMN IF EXISTS issued_at;
ALTER TABLE commands DROP COLUMN IF EXISTS status;
ALTER TABLE commands DROP COLUMN IF EXISTS command;

-- Step 5: Restore NOT NULL on action (was relaxed in forward migration).
-- Will fail if any row has NULL action; the pre-rollback checklist above
-- guarantees this is safe.
ALTER TABLE commands ALTER COLUMN action SET NOT NULL;

COMMIT;

-- Step 6: Remove the schema_migrations ledger entry if the table exists
-- (it might not if A2.T3's ledger table itself was never created on main).
DO $$ BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class
        WHERE relname = 'schema_migrations' AND relkind = 'r'
    ) THEN
        DELETE FROM schema_migrations
         WHERE filename = '38_commands_lease_unification.sql';
    END IF;
END $$;
