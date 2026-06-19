-- 48_nui_commands_lifecycle.sql — Phase 15 M-CL1 (Universal Command Lifecycle)
--
-- Adds the fine-grained command lifecycle to nui_commands:
--   * lifecycle_state  — the new source-of-truth state, driven by the
--                        CommandProjectionActor from REAL NT order events
--                        (NOT optimistic submit-return). Makes false-success
--                        structurally impossible: 'completed' is written only
--                        on OrderFilled, 'exchange_rejected'/'nt_denied' on the
--                        corresponding NT events with the venue reason.
--   * correlation_id   — links a command to the order(s)/fills it spawned
--                        (carried into NT via order tags=[f"cmd:{command_id}"]).
--   * idempotency_key   — dedupe retries / double-clicks / reaper re-fires.
--   * failure_stage / error_code / venue_raw / next_action — failure evidence.
--   * target_symbol / target_order_id / target_position_id / client_order_ids
--                        — what the command acted on, for UI + reconciliation.
--
-- The legacy 4-state `status` column is KEPT as a back-compat mirror during
-- rollout (operator decision 5, 2026-06-16). Its CHECK (chk_nui_commands_status_valid,
-- file 36) is untouched. Consumers migrate to lifecycle_state incrementally.
--
-- Fully idempotent: ADD COLUMN IF NOT EXISTS, guarded CHECK, IF NOT EXISTS
-- indexes, NULL-guarded backfill. Safe to replay on a fresh initdb (Re-Arm) and
-- on the live DB.

BEGIN;

ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS correlation_id      TEXT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS idempotency_key     TEXT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS lifecycle_state     TEXT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS failure_stage       TEXT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS error_code          TEXT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS venue_raw           JSONB;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS target_symbol       TEXT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS target_order_id     TEXT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS target_position_id  TEXT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS client_order_ids    TEXT[];
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS next_action         TEXT;

-- Backfill lifecycle_state from the legacy status for pre-existing rows
-- (idempotent — only rows not yet carrying a fine-grained state).
UPDATE nui_commands
   SET lifecycle_state = CASE status
        WHEN 'pending'    THEN 'queued'
        WHEN 'processing' THEN 'claimed'
        WHEN 'done'       THEN 'completed'
        WHEN 'failed'     THEN 'failed'
        ELSE 'queued'
       END
 WHERE lifecycle_state IS NULL;

-- New inserts default to 'queued' unless the producer sets it explicitly.
ALTER TABLE nui_commands ALTER COLUMN lifecycle_state SET DEFAULT 'queued';

-- Lock the lifecycle vocabulary (guarded; idempotent).
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'chk_nui_commands_lifecycle_valid'
           AND conrelid = 'nui_commands'::regclass
    ) THEN
        ALTER TABLE nui_commands
          ADD CONSTRAINT chk_nui_commands_lifecycle_valid
          CHECK (lifecycle_state IS NULL OR lifecycle_state IN (
            'requested','validated','queued','claimed',
            'submitted_to_nt','nt_denied',
            'submitted_to_exchange','exchange_accepted','exchange_rejected',
            'partially_filled','filled','completed',
            'cancelled','timed_out','failed','manual_action_required','rejected'
          ));
    END IF;
END $$;

-- Idempotency: at most one ACTIVE command per idempotency_key. "Active" is keyed
-- off the legacy 4-state `status` mirror ('done'/'failed' = terminal), NOT
-- lifecycle_state — because the existing consumers (SDK check_commands, bridge
-- poll, complete_command, reaper) advance `status` TODAY, whereas lifecycle_state
-- is only advanced once the M-CL2 CommandProjectionActor lands. Keying off status
-- makes the key release correctly during the rollout window (a completed/failed
-- command frees its key immediately) instead of relying solely on the 5s time
-- bucket in compute_idempotency_key. M-CL2/M-CL3 keep status as the back-compat
-- mirror, so this stays correct after projection lands.
CREATE UNIQUE INDEX IF NOT EXISTS uq_nui_commands_idempotency_active
    ON nui_commands (idempotency_key)
 WHERE idempotency_key IS NOT NULL
   AND status NOT IN ('done', 'failed');

-- Lifecycle scan index (projection + reaper + UI status views).
CREATE INDEX IF NOT EXISTS idx_nui_commands_lifecycle
    ON nui_commands (lifecycle_state, issued_at);

-- Correlation lookup (projection joins NT order events → command).
CREATE INDEX IF NOT EXISTS idx_nui_commands_correlation
    ON nui_commands (correlation_id);

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('48_nui_commands_lifecycle.sql', 'd6adc91af779a360e09360d2218f1329') ON CONFLICT DO NOTHING;
