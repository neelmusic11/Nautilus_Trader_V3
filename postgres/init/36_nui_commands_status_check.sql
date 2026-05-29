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

-- A3.T5-β.1 (PR_STACK_REVIEW_2026_05_28.md finding #9): pre-flight scan.
-- If any existing row carries an out-of-vocab status (e.g. legacy 'expired',
-- uppercase variants, or operator forensic edits), the ALTER TABLE below
-- would fail at COMMIT with a misleading error. Fail loudly up-front with
-- a list of the offending statuses so the operator can clean them before
-- re-applying.
DO $$
DECLARE
    bad_statuses TEXT[];
BEGIN
    SELECT array_agg(DISTINCT status)
      INTO bad_statuses
      FROM nui_commands
     WHERE status NOT IN ('pending', 'processing', 'done', 'failed')
        OR status IS NULL;
    IF bad_statuses IS NOT NULL AND array_length(bad_statuses, 1) > 0 THEN
        RAISE EXCEPTION
            'nui_commands has rows with out-of-vocab status (%) — clean before applying 36_nui_commands_status_check.sql',
            bad_statuses;
    END IF;
END $$;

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
