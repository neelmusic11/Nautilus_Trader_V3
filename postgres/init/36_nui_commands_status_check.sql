-- 36_nui_commands_status_check.sql — A3.T5-β
--
-- Defensive CHECK constraint on `nui_commands.status` to lock down the
-- state-machine vocabulary now that nui_commands is the canonical
-- command bus (the legacy `commands` table is no longer written; it is
-- retired in A3.T5-δ).
--
-- Allowed values: 'pending', 'processing', 'done', 'failed'.
--
-- The CHECK runs only when the constraint does not already exist, so this
-- migration is fully idempotent.  No data is mutated — the constraint is
-- declarative.
--
-- Pre-migration checklist:
--   - Verify no row already violates the vocabulary:
--       SELECT status, COUNT(*) FROM nui_commands GROUP BY status;
--       Expected: every row's status is in the allowed set above.
--   - If any row has an out-of-vocab status (e.g. 'expired' from legacy
--     code paths), surface to the operator and decide whether to migrate
--     or rewrite before applying.

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conname = 'chk_nui_commands_status_valid'
           AND conrelid = 'nui_commands'::regclass
    ) THEN
        ALTER TABLE nui_commands
          ADD CONSTRAINT chk_nui_commands_status_valid
          CHECK (status IN ('pending', 'processing', 'done', 'failed'));
    END IF;
END $$;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('36_nui_commands_status_check.sql', '01261746287872733779c4e0ad55a82b') ON CONFLICT DO NOTHING;
