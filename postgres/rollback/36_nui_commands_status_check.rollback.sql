-- Rollback for 36_nui_commands_status_check.sql — A3.T5-β.
--
-- Drops the defensive CHECK constraint on nui_commands.status.
-- No data is mutated; the constraint is purely declarative.

BEGIN;

ALTER TABLE nui_commands DROP CONSTRAINT IF EXISTS chk_nui_commands_status_valid;

COMMIT;

-- Remove the schema_migrations ledger entry if the table exists.
DO $$ BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class
        WHERE relname = 'schema_migrations' AND relkind = 'r'
    ) THEN
        DELETE FROM schema_migrations
         WHERE filename = '36_nui_commands_status_check.sql';
    END IF;
END $$;
