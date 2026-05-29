-- 37_drop_commands_table.sql — A3.T5-δ
--
-- Retires the legacy PostgreSQL `commands` table. After A3.T5-β + γ the
-- production code paths no longer reference it:
--
--   * The bridge (NS) writes to `nui_commands` (β + γ machinery).
--   * The manager submit_command / enqueue_durable_command helper writes
--     to `nui_commands` (β).
--   * The reaper `_run_command_reaper` operates on `nui_commands` (β
--     dropped `_reap_stale_pg_commands`).
--   * `list_commands` returns rows from `nui_commands` with field
--     translation for backward UI compatibility (β).
--   * SDK client claim path SELECTs/UPDATEs `nui_commands` (β + β.1).
--
-- The pre-α `commands` schema (init 11) is now orphaned. A3.T5-α attempted
-- to dual-write into both tables; that pivot was abandoned (PR #17 closed)
-- in favour of canonicalizing on `nui_commands`. The legacy table has
-- been kept untouched on the path β + γ + β.1 as a safety net during
-- rollout. δ retires it.
--
-- Pre-flight (mirrored as runtime guard inside the migration):
--   * Verify zero rows: `SELECT COUNT(*) FROM commands;` Expected: 0.
--   * Confirm no production code references it: grep across nui/, ops/,
--     scripts/, strategies/ returns only documentation hits.
--   * Confirm no foreign-key dependency: `commands` was never an FK
--     target (init 11 + audits in PR_STACK_REVIEW_2026_05_28.md verified).
--
-- Idempotency: re-applying this migration after the table is gone is a
-- no-op. The runtime row-count guard short-circuits with a clear
-- exception if any rows accumulated unexpectedly between runs.

BEGIN;

-- Runtime safety guard: refuse to drop a non-empty table. After A3.T5-β
-- + γ no producer writes to `commands`, but a stray operator INSERT or
-- a half-rolled-back deploy state could leave rows. Fail loudly in
-- either case so the operator investigates before re-running.
DO $$
DECLARE
    row_count BIGINT;
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class WHERE relname = 'commands' AND relkind = 'r'
    ) THEN
        EXECUTE 'SELECT COUNT(*) FROM commands' INTO row_count;
        IF row_count > 0 THEN
            RAISE EXCEPTION
                'commands table has % rows — refusing to drop. '
                'Investigate the source (forensic INSERT? half-rolled-back deploy?) '
                'and either purge intentionally or pause δ.',
                row_count;
        END IF;
    END IF;
END $$;

-- Drop the table. The owning sequence `commands_id_seq` is owned by the
-- table (BIGSERIAL default) and is dropped automatically with it. The
-- partial index `idx_commands_pending` is also dropped automatically.
DROP TABLE IF EXISTS commands;

COMMIT;
