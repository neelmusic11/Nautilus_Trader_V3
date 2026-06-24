-- Rollback for 50_nui_commands_command_lowercase_check.sql (Phase I / I-2)
-- Drops the lowercase CHECK constraint on nui_commands.command. Idempotent.

BEGIN;

ALTER TABLE nui_commands
  DROP CONSTRAINT IF EXISTS chk_nui_commands_command_lowercase;

COMMIT;

DELETE FROM schema_migrations WHERE filename = '50_nui_commands_command_lowercase_check.sql';
