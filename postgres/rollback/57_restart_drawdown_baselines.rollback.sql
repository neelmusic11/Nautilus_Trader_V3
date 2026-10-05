-- 57_restart_drawdown_baselines.sql rollback
-- Removes only migration 57's trigger, finaliser, table, and ledger record.
-- Historical restart evidence must be exported before an approved rollback.

BEGIN;

DROP TRIGGER IF EXISTS trg_finalize_restart_drawdown_baseline ON public.equity_snapshots;
DROP FUNCTION IF EXISTS public.finalize_restart_drawdown_baseline_from_snapshot();
DROP TABLE IF EXISTS public.strategy_restart_drawdown_events;
DELETE FROM public.schema_migrations
 WHERE filename = '57_restart_drawdown_baselines.sql';

COMMIT;
