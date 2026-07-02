-- 50_nui_commands_command_lowercase_check.sql — Phase I (I-2)
--
-- Defensive CHECK constraint forcing `nui_commands.command` to be lowercase.
--
-- The command bus partitions claimers by verb: the NS NUIBridgeActor is the
-- SOLE claimer of force_exit/kill_switch; the SDK daemon EXCLUDES them. That
-- partition is only correct if every consumer agrees on case. I-2 made all the
-- claim/completion/dedup READS case-insensitive (lower(command)); this
-- constraint closes the class STRUCTURALLY on the WRITE side — an un-normalized
-- ('FORCE_EXIT') verb becomes physically un-insertable, so no future producer
-- that forgets to normalize can ever reintroduce the 2026-06-21 "no handler
-- registered" fleet-wide flatten failure. All current producers already
-- normalize via normalize_command (manager enqueue_command, telegram-relay
-- write_command), so this can never reject a legitimate write.
--
-- Idempotent: the constraint is added only when absent; no data is mutated.
--
-- Pre-migration checklist (MUST be empty before applying):
--   SELECT command, COUNT(*) FROM nui_commands
--    WHERE command <> lower(command) GROUP BY command;
--   Expected: 0 rows. If any uppercase verb is resident (legacy), normalize it
--   (UPDATE nui_commands SET command = lower(command) WHERE command <> lower(command))
--   or surface to the operator BEFORE applying — ADD CONSTRAINT validates
--   existing rows and will fail if any violate.

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conname = 'chk_nui_commands_command_lowercase'
           AND conrelid = 'nui_commands'::regclass
    ) THEN
        ALTER TABLE nui_commands
          ADD CONSTRAINT chk_nui_commands_command_lowercase
          CHECK (command = lower(command));
    END IF;
END $$;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('50_nui_commands_command_lowercase_check.sql', '9eecef26121c5ee54944c116785b7f3e') ON CONFLICT DO NOTHING;
