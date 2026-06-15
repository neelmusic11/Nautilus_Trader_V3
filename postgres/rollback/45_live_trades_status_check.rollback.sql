-- Rollback for 45_live_trades_status_check.sql (F-008 SCH-008).
--
-- Drops the live_trades.status vocabulary CHECK. After rollback, status is
-- free-form TEXT again (a typo/stray write can re-introduce an out-of-vocab
-- value). No data is mutated by either direction.
--
-- Idempotent: guarded on pg_constraint existence.

BEGIN;

DO $$
BEGIN
    IF to_regclass('live_trades') IS NOT NULL AND EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conname = 'chk_live_trades_status_valid'
           AND conrelid = 'live_trades'::regclass
    ) THEN
        ALTER TABLE live_trades
          DROP CONSTRAINT chk_live_trades_status_valid;
    END IF;
END $$;

COMMIT;
