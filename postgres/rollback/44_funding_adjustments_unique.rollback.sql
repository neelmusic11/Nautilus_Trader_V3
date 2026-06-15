-- Rollback for 44_funding_adjustments_unique.sql (F-008 SCH-010).
--
-- Drops the unique idempotency index on funding_adjustments. After rollback,
-- duplicate PositionAdjusted rows are again possible on bridge replay.
--
-- ⚠ Revert the coupled writer edit FIRST: if the bridge funding writer was
-- converted to `INSERT ... ON CONFLICT (position_id, ts_event,
-- adjustment_type) DO NOTHING`, that ON CONFLICT clause RAISES once this index
-- is gone (no matching unique constraint). Revert the writer back to a plain
-- INSERT before running this rollback, or duplicates will hard-error.
--
-- We do NOT restore the duplicate rows removed by the forward migration's
-- Step-1 cleanup — they were true same-key duplicates (double-counted PnL);
-- re-creating them would re-introduce the bug the index prevents.
--
-- Idempotent: DROP INDEX IF EXISTS.

DO $$
BEGIN
    IF to_regclass('funding_adjustments') IS NOT NULL THEN
        DROP INDEX IF EXISTS uniq_funding_adj_position_ts_type;
    END IF;
END $$;
