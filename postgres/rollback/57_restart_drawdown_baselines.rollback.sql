-- 57_restart_drawdown_baselines.sql rollback
-- Removes only migration 57's trigger, finaliser, table, and ledger record.
-- Normal rollback refuses to erase historical restart evidence.  An operator
-- making an explicit approved deletion decision must issue this in the same
-- transaction before running the DROP statements below:
--   SET LOCAL nt_v3.allow_restart_drawdown_record_deletion = 'on';

BEGIN;

DO $$
DECLARE
    table_oid pg_catalog.oid;
    function_oid pg_catalog.oid;
    trigger_oid pg_catalog.oid;
    registration_function_oid pg_catalog.oid;
    registration_trigger_oid pg_catalog.oid;
    index_oid pg_catalog.oid;
    newest_index_oid pg_catalog.oid;
    has_ledger_marker BOOLEAN;
    objects_present BOOLEAN;
    expected_marker TEXT;
    expected_newest_index_definition TEXT :=
        'CREATE INDEX idx_strategy_restart_drawdown_events_newest ON '
        'public.strategy_restart_drawdown_events USING btree '
        '(strategy_id, requested_at DESC, id DESC)';
BEGIN
    table_oid := pg_catalog.to_regclass(
        'public.strategy_restart_drawdown_events'
    )::pg_catalog.oid;
    function_oid := pg_catalog.to_regprocedure(
        'public.finalize_restart_drawdown_baseline_from_snapshot()'
    )::pg_catalog.oid;
    SELECT t.oid
      INTO trigger_oid
      FROM pg_catalog.pg_trigger AS t
     WHERE t.tgrelid = 'public.equity_snapshots'::pg_catalog.regclass
       AND t.tgname = 'trg_finalize_restart_drawdown_baseline'
       AND NOT t.tgisinternal;
    registration_function_oid := pg_catalog.to_regprocedure(
        'public.capture_restart_registration_from_strategy()'
    )::pg_catalog.oid;
    SELECT t.oid
      INTO registration_trigger_oid
      FROM pg_catalog.pg_trigger AS t
     WHERE t.tgrelid = 'public.strategies'::pg_catalog.regclass
       AND t.tgname = 'trg_capture_restart_registration'
       AND NOT t.tgisinternal;
    index_oid := pg_catalog.to_regclass(
        'public.idx_strategy_restart_drawdown_events_one_actionable'
    )::pg_catalog.oid;
    newest_index_oid := pg_catalog.to_regclass(
        'public.idx_strategy_restart_drawdown_events_newest'
    )::pg_catalog.oid;

    SELECT EXISTS (
        SELECT 1
          FROM public.schema_migrations
         WHERE filename = '57_restart_drawdown_baselines.sql'
    ) INTO has_ledger_marker;
    objects_present := table_oid IS NOT NULL
        OR function_oid IS NOT NULL
        OR trigger_oid IS NOT NULL
        OR registration_function_oid IS NOT NULL
        OR registration_trigger_oid IS NOT NULL
        OR index_oid IS NOT NULL
        OR newest_index_oid IS NOT NULL;

    -- A fully completed rollback is safe to repeat.  Any partial state still
    -- enters the strict provenance checks below and fails closed rather than
    -- deleting an object that migration 57 did not create.
    IF NOT has_ledger_marker AND NOT objects_present THEN
        RETURN;
    END IF;

    IF table_oid IS NULL OR function_oid IS NULL OR trigger_oid IS NULL
       OR registration_function_oid IS NULL OR registration_trigger_oid IS NULL
       OR pg_catalog.obj_description(table_oid, 'pg_class')
          IS DISTINCT FROM ('restart-drawdown-57:table:' || table_oid::TEXT) THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 object provenance mismatch';
    END IF;

    expected_marker := 'restart-drawdown-57:function:' || function_oid::TEXT || ':'
        || pg_catalog.md5(pg_catalog.pg_get_functiondef(function_oid));
    IF pg_catalog.obj_description(function_oid, 'pg_proc') IS DISTINCT FROM expected_marker THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 object provenance mismatch';
    END IF;

    expected_marker := 'restart-drawdown-57:trigger:' || trigger_oid::TEXT || ':'
        || pg_catalog.md5(pg_catalog.pg_get_triggerdef(trigger_oid));
    IF pg_catalog.obj_description(trigger_oid, 'pg_trigger') IS DISTINCT FROM expected_marker THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 object provenance mismatch';
    END IF;

    expected_marker := 'restart-drawdown-57:registration-function:'
        || registration_function_oid::TEXT || ':'
        || pg_catalog.md5(pg_catalog.pg_get_functiondef(registration_function_oid));
    IF pg_catalog.obj_description(registration_function_oid, 'pg_proc')
       IS DISTINCT FROM expected_marker THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 object provenance mismatch';
    END IF;

    expected_marker := 'restart-drawdown-57:registration-trigger:'
        || registration_trigger_oid::TEXT || ':'
        || pg_catalog.md5(pg_catalog.pg_get_triggerdef(registration_trigger_oid));
    IF pg_catalog.obj_description(registration_trigger_oid, 'pg_trigger')
       IS DISTINCT FROM expected_marker THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 object provenance mismatch';
    END IF;

    IF index_oid IS NULL THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 index provenance mismatch';
    END IF;
    expected_marker := 'restart-drawdown-57:index:' || index_oid::TEXT || ':'
        || pg_catalog.md5(pg_catalog.pg_get_indexdef(index_oid));
    IF pg_catalog.obj_description(index_oid, 'pg_class') IS DISTINCT FROM expected_marker THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 index provenance mismatch';
    END IF;

    IF newest_index_oid IS NULL THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 newest-event index provenance mismatch';
    END IF;
    expected_marker := 'restart-drawdown-57:newest-index:' || newest_index_oid::TEXT || ':'
        || pg_catalog.md5(pg_catalog.pg_get_indexdef(newest_index_oid));
    IF pg_catalog.obj_description(newest_index_oid, 'pg_class')
       IS DISTINCT FROM expected_marker THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 newest-event index provenance mismatch';
    END IF;
    IF pg_catalog.pg_get_indexdef(newest_index_oid) IS DISTINCT FROM
       expected_newest_index_definition THEN
        RAISE EXCEPTION
            'rollback refused: migration-57 newest-event index shape mismatch';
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

DROP TRIGGER IF EXISTS trg_capture_restart_registration ON public.strategies;
DROP TRIGGER IF EXISTS trg_finalize_restart_drawdown_baseline ON public.equity_snapshots;
DROP FUNCTION IF EXISTS public.capture_restart_registration_from_strategy();
DROP FUNCTION IF EXISTS public.finalize_restart_drawdown_baseline_from_snapshot();
DROP INDEX IF EXISTS public.idx_strategy_restart_drawdown_events_newest;
DROP INDEX IF EXISTS public.idx_strategy_restart_drawdown_events_one_actionable;
DROP TABLE IF EXISTS public.strategy_restart_drawdown_events;
DELETE FROM public.schema_migrations
 WHERE filename = '57_restart_drawdown_baselines.sql';

COMMIT;
