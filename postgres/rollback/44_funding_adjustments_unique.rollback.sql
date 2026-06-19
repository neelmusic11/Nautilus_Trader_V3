-- Rollback for 44_funding_adjustments_unique.sql (F-008 SCH-010).
--
-- Drops the unique idempotency index on funding_adjustments. After rollback,
-- duplicate PositionAdjusted rows are again possible on bridge replay.
--
-- ⚠ Revert the coupled writer edit FIRST: if the bridge funding writer was
-- converted to `INSERT ... ON CONFLICT (position_id, ts_event, adjustment_type,
-- event_id) DO NOTHING`, that ON CONFLICT clause RAISES once this index is gone
-- (no matching unique constraint). Revert the writer back to a plain INSERT
-- (and remove the event_id column from its INSERT) before running this
-- rollback, or duplicates will hard-error.
--
-- We do NOT restore the duplicate rows removed by the forward migration's
-- Step-2 cleanup — they were true same-key duplicates (double-counted PnL).
--
-- The event_id column is RETAINED on rollback (it is harmless data and the
-- writer may still populate it); only the unique index is dropped. Drop the
-- column manually if a full revert to the pre-SCH-010 schema is required.
--
-- Idempotent: DROP INDEX IF EXISTS.

DO $$
BEGIN
    IF to_regclass('funding_adjustments') IS NOT NULL THEN
        DROP INDEX IF EXISTS uniq_funding_adj_position_ts_type_event;
        -- Also drop the legacy-named index in case an older forward migration
        -- built it (defensive; no-op if absent).
        DROP INDEX IF EXISTS uniq_funding_adj_position_ts_type;
    END IF;
END $$;
