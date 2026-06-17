-- 49_nui_commands_target_positions.sql — Phase 15 M-CL3 (force_exit reference)
--
-- A force_exit targets ONE position (close_position by tradeid) or N positions
-- (close_all). The CommandProjection completes a force_exit only when ALL its
-- target positions are flat ("position-flat completion", M-CL3 — operator
-- decision 2026-06-17). The strategy records the position(s) it is closing here
-- when it executes the command; the projection's events.position.* path checks
-- them against live_trades (status='open') and writes 'completed' once none remain.
--
-- Additive, idempotent, replay-safe (ADD COLUMN IF NOT EXISTS). Applies on a
-- fresh initdb (Re-Arm) and on the live DB.

BEGIN;

ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS target_position_ids TEXT[];

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('49_nui_commands_target_positions.sql', 'bcff54e72fb8f89d8610854fb855c587') ON CONFLICT DO NOTHING;
