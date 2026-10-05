-- 57_restart_drawdown_baselines.sql rollback
-- Removes only migration 57's trigger, finaliser, table, and ledger record.
-- Normal rollback refuses to erase historical restart evidence.  An operator
-- making an explicit approved deletion decision must issue this in the same
-- transaction before running the DROP statements below:
--   SET LOCAL nt_v3.allow_restart_drawdown_record_deletion = 'on';

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM public.schema_migrations
         WHERE filename = '57_restart_drawdown_baselines.sql'
    ) THEN
        RAISE EXCEPTION
            'rollback refused: migration 57 ownership marker is absent';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM public.strategy_restart_drawdown_events
    ) AND pg_catalog.current_setting(
        'nt_v3.allow_restart_drawdown_record_deletion', true
    ) IS DISTINCT FROM 'on' THEN
        RAISE EXCEPTION
            'rollback refused: restart drawdown event records exist; set LOCAL nt_v3.allow_restart_drawdown_record_deletion = ''on'' after explicit operator approval';
    END IF;
END $$;

DROP TRIGGER IF EXISTS trg_finalize_restart_drawdown_baseline ON public.equity_snapshots;
DROP FUNCTION IF EXISTS public.finalize_restart_drawdown_baseline_from_snapshot();
DROP TABLE public.strategy_restart_drawdown_events;
DELETE FROM public.schema_migrations
 WHERE filename = '57_restart_drawdown_baselines.sql';

COMMIT;
