-- Rollback for 48_nui_commands_lifecycle.sql — Phase 15 M-CL1.
-- Removes the fine-grained command-lifecycle columns/indexes/constraint added
-- to nui_commands, restoring the legacy 4-state `status` model. The legacy
-- `status` column + its CHECK (file 36) are untouched. Idempotent + replay-safe.
--
-- WARNING: this discards lifecycle_state / correlation_id / idempotency_key and
-- the failure-evidence columns. Consumers still on the legacy `status` mirror
-- keep working; any consumer already reading lifecycle_state must be reverted
-- in lockstep (M-CL2 CommandProjectionActor).

BEGIN;

-- Indexes first (explicit; DROP COLUMN would cascade these anyway).
DROP INDEX IF EXISTS idx_nui_commands_correlation;
DROP INDEX IF EXISTS idx_nui_commands_lifecycle;
DROP INDEX IF EXISTS uq_nui_commands_idempotency_active;

-- Lifecycle vocabulary CHECK.
ALTER TABLE IF EXISTS nui_commands
  DROP CONSTRAINT IF EXISTS chk_nui_commands_lifecycle_valid;

-- Columns (DROP COLUMN removes the lifecycle_state DEFAULT with the column, so
-- no separate DROP DEFAULT is needed — and an unguarded DROP DEFAULT would break
-- idempotency on a re-run after the column is already gone).
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS next_action;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS client_order_ids;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS target_position_id;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS target_order_id;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS target_symbol;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS venue_raw;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS error_code;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS failure_stage;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS lifecycle_state;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS idempotency_key;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS correlation_id;

COMMIT;

DELETE FROM schema_migrations WHERE filename = '48_nui_commands_lifecycle.sql';
