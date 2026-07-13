-- Rollback for 49_nui_commands_target_positions.sql — Phase 15 M-CL3.
-- Drops the force_exit target-position reference array. Idempotent + replay-safe.
-- WARNING: discards the position-flat completion reference; a force_exit in
-- flight at rollback time reverts to the pre-M-CL3 completion path.

BEGIN;

ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS target_position_ids;

COMMIT;

DELETE FROM schema_migrations WHERE filename = '49_nui_commands_target_positions.sql';
