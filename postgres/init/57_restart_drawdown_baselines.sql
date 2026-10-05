-- 57_restart_drawdown_baselines.sql
-- Durable, trusted lifecycle for a post-container-restart drawdown baseline.
--
-- A lifecycle row is created only by the relay/manager after its exact-target
-- terminal-latch guarded restart workflow.  This migration intentionally owns
-- no presentation value: callers must treat every state other than ESTABLISHED
-- as unavailable.

BEGIN;

-- The migration ledger is the durable ownership marker.  Do not adopt an
-- operator-created table/function/trigger by name: a later rollback could
-- otherwise erase an object this migration did not create.
DO $$
DECLARE
    has_ledger_marker BOOLEAN;
    table_oid pg_catalog.oid;
    function_oid pg_catalog.oid;
    trigger_oid pg_catalog.oid;
    registration_function_oid pg_catalog.oid;
    registration_trigger_oid pg_catalog.oid;
    index_oid pg_catalog.oid;
    newest_index_oid pg_catalog.oid;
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

    objects_present := table_oid IS NOT NULL OR function_oid IS NOT NULL
        OR trigger_oid IS NOT NULL OR registration_function_oid IS NOT NULL
        OR registration_trigger_oid IS NOT NULL OR index_oid IS NOT NULL
        OR newest_index_oid IS NOT NULL;

    -- Object comments bind identity+definition within the same transaction as
    -- the DDL.  They therefore recover the small post-COMMIT/pre-ledger window
    -- without adopting a partial or unmarked lookalike.
    IF has_ledger_marker OR objects_present THEN
        IF table_oid IS NULL OR function_oid IS NULL OR trigger_oid IS NULL
           OR registration_function_oid IS NULL OR registration_trigger_oid IS NULL THEN
            RAISE EXCEPTION
                'migration-57 object provenance mismatch; refusing arbitrary overwrite';
        END IF;

        IF pg_catalog.obj_description(table_oid, 'pg_class')
           IS DISTINCT FROM ('restart-drawdown-57:table:' || table_oid::TEXT) THEN
            RAISE EXCEPTION
                'migration-57 object provenance mismatch; refusing arbitrary overwrite';
        END IF;

        expected_marker := 'restart-drawdown-57:function:' || function_oid::TEXT || ':'
            || pg_catalog.md5(pg_catalog.pg_get_functiondef(function_oid));
        IF pg_catalog.obj_description(function_oid, 'pg_proc') IS DISTINCT FROM expected_marker THEN
            RAISE EXCEPTION
                'migration-57 object provenance mismatch; refusing arbitrary overwrite';
        END IF;

        expected_marker := 'restart-drawdown-57:trigger:' || trigger_oid::TEXT || ':'
            || pg_catalog.md5(pg_catalog.pg_get_triggerdef(trigger_oid));
        IF pg_catalog.obj_description(trigger_oid, 'pg_trigger') IS DISTINCT FROM expected_marker THEN
            RAISE EXCEPTION
                'migration-57 object provenance mismatch; refusing arbitrary overwrite';
        END IF;

        expected_marker := 'restart-drawdown-57:registration-function:'
            || registration_function_oid::TEXT || ':'
            || pg_catalog.md5(pg_catalog.pg_get_functiondef(registration_function_oid));
        IF pg_catalog.obj_description(registration_function_oid, 'pg_proc')
           IS DISTINCT FROM expected_marker THEN
            RAISE EXCEPTION
                'migration-57 object provenance mismatch; refusing arbitrary overwrite';
        END IF;

        expected_marker := 'restart-drawdown-57:registration-trigger:'
            || registration_trigger_oid::TEXT || ':'
            || pg_catalog.md5(pg_catalog.pg_get_triggerdef(registration_trigger_oid));
        IF pg_catalog.obj_description(registration_trigger_oid, 'pg_trigger')
           IS DISTINCT FROM expected_marker THEN
            RAISE EXCEPTION
                'migration-57 object provenance mismatch; refusing arbitrary overwrite';
        END IF;

        IF index_oid IS NULL THEN
            RAISE EXCEPTION
                'migration-57 index provenance mismatch; refusing arbitrary overwrite';
        END IF;
        expected_marker := 'restart-drawdown-57:index:' || index_oid::TEXT || ':'
            || pg_catalog.md5(pg_catalog.pg_get_indexdef(index_oid));
        IF pg_catalog.obj_description(index_oid, 'pg_class') IS DISTINCT FROM expected_marker THEN
            RAISE EXCEPTION
                'migration-57 index provenance mismatch; refusing arbitrary overwrite';
        END IF;

        IF newest_index_oid IS NULL THEN
            RAISE EXCEPTION
                'migration-57 newest-event index provenance mismatch; refusing arbitrary overwrite';
        END IF;
        expected_marker := 'restart-drawdown-57:newest-index:' || newest_index_oid::TEXT || ':'
            || pg_catalog.md5(pg_catalog.pg_get_indexdef(newest_index_oid));
        IF pg_catalog.obj_description(newest_index_oid, 'pg_class')
           IS DISTINCT FROM expected_marker THEN
            RAISE EXCEPTION
                'migration-57 newest-event index provenance mismatch; refusing arbitrary overwrite';
        END IF;
        IF pg_catalog.pg_get_indexdef(newest_index_oid) IS DISTINCT FROM
           expected_newest_index_definition THEN
            RAISE EXCEPTION
                'migration-57 newest-event index shape mismatch; refusing arbitrary overwrite';
        END IF;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS public.strategy_restart_drawdown_events (
    id                   UUID PRIMARY KEY,
    strategy_id          TEXT NOT NULL REFERENCES public.strategies(id) ON DELETE RESTRICT,
    container_id         TEXT NOT NULL,
    expected_client_addr INET NOT NULL,
    restart_source       TEXT NOT NULL,
    correlation_id       UUID NOT NULL,
    requested_at         TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
    expires_at           TIMESTAMPTZ NOT NULL DEFAULT (pg_catalog.now() + INTERVAL '15 minutes'),
    restart_succeeded_at TIMESTAMPTZ,
    registered_at        TIMESTAMPTZ,
    registration_marker  UUID,
    first_snapshot_id    BIGINT REFERENCES public.equity_snapshots(id) ON DELETE RESTRICT,
    baseline_equity      NUMERIC(20,8),
    state                TEXT NOT NULL DEFAULT 'PENDING',
    failure_reason       TEXT,
    version              BIGINT NOT NULL DEFAULT 1,
    CONSTRAINT chk_strategy_restart_drawdown_events_source
        CHECK (restart_source IN ('auto_remediation', 'operator')),
    CONSTRAINT chk_strategy_restart_drawdown_events_state
        CHECK (state IN ('PENDING', 'ACTUATED', 'ESTABLISHED', 'FAILED', 'EXPIRED')),
    CONSTRAINT chk_strategy_restart_drawdown_events_version
        CHECK (version > 0),
    CONSTRAINT chk_strategy_restart_drawdown_events_finite_baseline
        CHECK (
            baseline_equity IS NULL
            OR (baseline_equity > 0 AND baseline_equity < 'Infinity'::numeric)
        ),
    CONSTRAINT chk_strategy_restart_drawdown_events_lifecycle
        CHECK (
            (state = 'PENDING'
             AND restart_succeeded_at IS NULL
             AND registered_at IS NULL
             AND registration_marker IS NULL
             AND first_snapshot_id IS NULL
             AND baseline_equity IS NULL)
            OR
            (state = 'ACTUATED'
             AND restart_succeeded_at IS NOT NULL
             AND first_snapshot_id IS NULL
             AND baseline_equity IS NULL)
            OR
            (state = 'ESTABLISHED'
             AND restart_succeeded_at IS NOT NULL
             AND registered_at IS NOT NULL
             AND registration_marker IS NOT NULL
             AND first_snapshot_id IS NOT NULL
             AND baseline_equity IS NOT NULL)
            OR
            (state IN ('FAILED', 'EXPIRED')
             AND first_snapshot_id IS NULL
             AND baseline_equity IS NULL)
        ),
    CONSTRAINT chk_strategy_restart_drawdown_events_timestamps
        CHECK (
            expires_at > requested_at
            AND (restart_succeeded_at IS NULL OR restart_succeeded_at >= requested_at)
            AND (registered_at IS NULL OR (
                restart_succeeded_at IS NOT NULL AND registered_at >= restart_succeeded_at
            ))
        ),
    CONSTRAINT chk_strategy_restart_drawdown_events_registration_marker
        CHECK ((registered_at IS NULL) = (registration_marker IS NULL)),
    CONSTRAINT chk_strategy_restart_drawdown_events_failure_reason
        CHECK (
            (state IN ('FAILED', 'EXPIRED')) = (failure_reason IS NOT NULL)
        ),
    CONSTRAINT uq_strategy_restart_drawdown_events_correlation UNIQUE (correlation_id)
);

-- Refuse an operator-created or stale lookalike table.  A safety decision
-- cannot tolerate an unknown state vocabulary, parent relationship, or a
-- nullable lifecycle field masquerading as this contract.
DO $$
DECLARE
    expected RECORD;
BEGIN
    FOR expected IN
        SELECT * FROM (VALUES
            ('id',                   'uuid',                     'NO'),
            ('strategy_id',          'text',                     'NO'),
            ('container_id',         'text',                     'NO'),
            ('expected_client_addr', 'inet',                     'NO'),
            ('restart_source',       'text',                     'NO'),
            ('correlation_id',       'uuid',                     'NO'),
            ('requested_at',         'timestamp with time zone', 'NO'),
            ('expires_at',           'timestamp with time zone', 'NO'),
            ('restart_succeeded_at', 'timestamp with time zone', 'YES'),
            ('registered_at',        'timestamp with time zone', 'YES'),
            ('registration_marker',  'uuid',                     'YES'),
            ('first_snapshot_id',    'bigint',                   'YES'),
            ('baseline_equity',      'numeric',                  'YES'),
            ('state',                'text',                     'NO'),
            ('failure_reason',       'text',                     'YES'),
            ('version',              'bigint',                   'NO')
        ) AS required(column_name, data_type, is_nullable)
    LOOP
        IF NOT EXISTS (
            SELECT 1
              FROM information_schema.columns AS c
             WHERE c.table_schema = 'public'
               AND c.table_name = 'strategy_restart_drawdown_events'
               AND c.column_name = expected.column_name
               AND c.data_type = expected.data_type
               AND c.is_nullable = expected.is_nullable
        ) THEN
            RAISE EXCEPTION
                'strategy_restart_drawdown_events has unexpected shape; refusing arbitrary overwrite';
        END IF;
    END LOOP;

    IF NOT EXISTS (
        SELECT 1
          FROM pg_catalog.pg_constraint AS c
         WHERE c.conrelid = 'public.strategy_restart_drawdown_events'::pg_catalog.regclass
           AND c.contype = 'f'
           AND c.confrelid = 'public.strategies'::pg_catalog.regclass
           AND c.confdeltype = 'r'
    ) OR NOT EXISTS (
        SELECT 1
          FROM pg_catalog.pg_constraint AS c
         WHERE c.conrelid = 'public.strategy_restart_drawdown_events'::pg_catalog.regclass
           AND c.contype = 'f'
           AND c.confrelid = 'public.equity_snapshots'::pg_catalog.regclass
           AND c.confdeltype = 'r'
    ) OR NOT EXISTS (
        SELECT 1
          FROM pg_catalog.pg_constraint AS c
         WHERE c.conrelid = 'public.strategy_restart_drawdown_events'::pg_catalog.regclass
           AND c.contype = 'c'
           AND pg_catalog.pg_get_constraintdef(c.oid) =
               'CHECK ((state = ANY (ARRAY[''PENDING''::text, ''ACTUATED''::text, ''ESTABLISHED''::text, ''FAILED''::text, ''EXPIRED''::text])))'
    ) OR NOT EXISTS (
        SELECT 1
          FROM pg_catalog.pg_constraint AS c
         WHERE c.conrelid = 'public.strategy_restart_drawdown_events'::pg_catalog.regclass
           AND c.contype = 'c'
           AND pg_catalog.pg_get_constraintdef(c.oid) = 'CHECK ((version > 0))'
    ) THEN
        RAISE EXCEPTION
            'strategy_restart_drawdown_events has unexpected safety contract; refusing arbitrary overwrite';
    END IF;
END $$;

DO $$
BEGIN
    IF pg_catalog.to_regclass(
        'public.idx_strategy_restart_drawdown_events_one_actionable'
    ) IS NULL THEN
        EXECUTE 'CREATE UNIQUE INDEX idx_strategy_restart_drawdown_events_one_actionable '
            || 'ON public.strategy_restart_drawdown_events (strategy_id) '
            || 'WHERE state IN (''PENDING'', ''ACTUATED'')';
    END IF;
    IF pg_catalog.to_regclass(
        'public.idx_strategy_restart_drawdown_events_newest'
    ) IS NULL THEN
        EXECUTE 'CREATE INDEX idx_strategy_restart_drawdown_events_newest '
            || 'ON public.strategy_restart_drawdown_events '
            || '(strategy_id, requested_at DESC, id DESC)';
    END IF;
END $$;

-- Replacement registration is captured from the real strategy connection,
-- never pre-populated by the trusted lifecycle writer.  The strategy DML has
-- already locked its parent row; the explicit lock below documents and
-- preserves the parent-row -> restart-event ordering shared by the snapshot
-- finalizer and terminal-latch writers.
CREATE OR REPLACE FUNCTION public.capture_restart_registration_from_strategy()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    restart_event public.strategy_restart_drawdown_events%ROWTYPE;
    registration_statement_at TIMESTAMPTZ := pg_catalog.statement_timestamp();
    registration_client_addr INET := pg_catalog.inet_client_addr();
BEGIN
    IF NEW.registered_at IS NULL THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF NEW.registered_at IS NOT DISTINCT FROM OLD.registered_at THEN
            RETURN NEW;
        END IF;
    END IF;

    PERFORM 1
      FROM public.strategies
     WHERE id = NEW.id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'strategy % is not registered', NEW.id;
    END IF;

    -- Select newest-first across every state so terminal evidence blocks any
    -- older ACTUATED event from becoming a registration fallback.
    SELECT *
      INTO restart_event
      FROM public.strategy_restart_drawdown_events
     WHERE strategy_id = NEW.id
     ORDER BY requested_at DESC, id DESC
     LIMIT 1
     FOR UPDATE;
    IF NOT FOUND
       OR restart_event.state <> 'ACTUATED'
       OR restart_event.restart_succeeded_at IS NULL
       OR restart_event.registered_at IS NOT NULL
       OR restart_event.registration_marker IS NOT NULL THEN
        RETURN NEW;
    END IF;

    IF registration_statement_at >= restart_event.expires_at THEN
        UPDATE public.strategy_restart_drawdown_events
           SET state = 'EXPIRED',
               failure_reason = 'restart baseline expiry reached before replacement registration',
               version = version + 1
         WHERE id = restart_event.id
           AND state = 'ACTUATED'
           AND version = restart_event.version;
        RETURN NEW;
    END IF;

    IF registration_client_addr IS NULL
       OR registration_client_addr IS DISTINCT FROM restart_event.expected_client_addr THEN
        RETURN NEW;
    END IF;

    IF registration_statement_at <= restart_event.restart_succeeded_at THEN
        RETURN NEW;
    END IF;

    UPDATE public.strategy_restart_drawdown_events
       SET registered_at = registration_statement_at,
           registration_marker = pg_catalog.gen_random_uuid(),
           version = version + 1
     WHERE id = restart_event.id
       AND state = 'ACTUATED'
       AND registered_at IS NULL
       AND registration_marker IS NULL
       AND version = restart_event.version;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_capture_restart_registration ON public.strategies;
CREATE TRIGGER trg_capture_restart_registration
AFTER INSERT OR UPDATE OF registered_at ON public.strategies
FOR EACH ROW EXECUTE FUNCTION public.capture_restart_registration_from_strategy();

-- The trigger runs in the inserting snapshot transaction.  It first serializes
-- with any concurrent trusted restart/latch writer through the parent strategy
-- row, then locks the sole actionable event before changing it once.
CREATE OR REPLACE FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    restart_event public.strategy_restart_drawdown_events%ROWTYPE;
    snapshot_statement_at TIMESTAMPTZ := pg_catalog.statement_timestamp();
    snapshot_client_addr INET := pg_catalog.inet_client_addr();
BEGIN
    PERFORM 1
      FROM public.strategies
     WHERE id = NEW.strategy_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'strategy % is not registered', NEW.strategy_id;
    END IF;

    -- Do not let an unusable value consume the one permitted baseline.
    IF NEW.equity IS NULL
       OR NEW.equity <= 0
       OR NEW.equity::numeric >= 'Infinity'::numeric THEN
        RETURN NEW;
    END IF;

    -- Select the newest lifecycle record before considering its state.  A
    -- newer terminal record is authoritative evidence that must block an
    -- older actionable record from becoming a fallback baseline.
    SELECT *
      INTO restart_event
      FROM public.strategy_restart_drawdown_events
     WHERE strategy_id = NEW.strategy_id
     ORDER BY requested_at DESC, id DESC
     LIMIT 1
     FOR UPDATE;
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;

    IF restart_event.state NOT IN ('PENDING', 'ACTUATED') THEN
        RETURN NEW;
    END IF;

    IF pg_catalog.clock_timestamp() >= restart_event.expires_at THEN
        UPDATE public.strategy_restart_drawdown_events
           SET state = 'EXPIRED',
               failure_reason = 'restart baseline expiry reached before first valid registered snapshot',
               version = version + 1
         WHERE id = restart_event.id
           AND state IN ('PENDING', 'ACTUATED')
           AND version = restart_event.version;
        RETURN NEW;
    END IF;

    -- Only trusted lifecycle writes can set registered_at/registration_marker.
    -- Snapshot timestamps and strategy IDs are strategy_user-controlled, so
    -- eligibility is based only on PostgreSQL's server statement timestamp.
    -- This exact-container IP binding rejects another strategy container even
    -- though strategy_user is shared. PostgreSQL cannot distinguish another
    -- process inside the same restarted container/network namespace; that is
    -- the remaining exact-container trust boundary.
    IF restart_event.state <> 'ACTUATED'
       OR restart_event.restart_succeeded_at IS NULL
       OR restart_event.registered_at IS NULL
       OR restart_event.registration_marker IS NULL THEN
        RETURN NEW;
    END IF;

    -- Docker's exact-container inspection supplies expected_client_addr from
    -- nt-v3-nautilus-net (never strategy-net) to the trusted lifecycle writer.
    -- Unix sockets have NULL inet_client_addr() and are deliberately
    -- unavailable rather than treated as a trusted default.
    IF snapshot_client_addr IS NULL
       OR snapshot_client_addr IS DISTINCT FROM restart_event.expected_client_addr THEN
        RETURN NEW;
    END IF;

    -- The lifecycle constraint guarantees registered_at >=
    -- restart_succeeded_at, so requiring a statement after registration also
    -- proves it occurred after actuation without a redundant branch.
    IF snapshot_statement_at <= restart_event.registered_at THEN
        RETURN NEW;
    END IF;

    UPDATE public.strategy_restart_drawdown_events
       SET state = 'ESTABLISHED',
           first_snapshot_id = NEW.id,
           baseline_equity = NEW.equity::numeric,
           failure_reason = NULL,
           version = version + 1
     WHERE id = restart_event.id
       AND state = 'ACTUATED'
       AND version = restart_event.version;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_finalize_restart_drawdown_baseline ON public.equity_snapshots;
CREATE TRIGGER trg_finalize_restart_drawdown_baseline
AFTER INSERT ON public.equity_snapshots
FOR EACH ROW EXECUTE FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot();

-- A definition fingerprint makes provenance verifiable even when
-- CREATE OR REPLACE FUNCTION preserves a pre-existing COMMENT.  The table
-- marker prevents a same-named drop/recreate from being adopted on rerun.
DO $$
DECLARE
    table_oid pg_catalog.oid;
    function_oid pg_catalog.oid;
    trigger_oid pg_catalog.oid;
    registration_function_oid pg_catalog.oid;
    registration_trigger_oid pg_catalog.oid;
    index_oid pg_catalog.oid;
    newest_index_oid pg_catalog.oid;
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

    EXECUTE 'COMMENT ON TABLE public.strategy_restart_drawdown_events IS '
        || pg_catalog.quote_literal('restart-drawdown-57:table:' || table_oid::TEXT);
    EXECUTE 'COMMENT ON FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot() IS '
        || pg_catalog.quote_literal(
            'restart-drawdown-57:function:' || function_oid::TEXT || ':' || pg_catalog.md5(
                pg_catalog.pg_get_functiondef(function_oid)
            )
        );
    EXECUTE 'COMMENT ON TRIGGER trg_finalize_restart_drawdown_baseline '
        || 'ON public.equity_snapshots IS '
        || pg_catalog.quote_literal(
            'restart-drawdown-57:trigger:' || trigger_oid::TEXT || ':' || pg_catalog.md5(
                pg_catalog.pg_get_triggerdef(trigger_oid)
            )
        );
    EXECUTE 'COMMENT ON FUNCTION public.capture_restart_registration_from_strategy() IS '
        || pg_catalog.quote_literal(
            'restart-drawdown-57:registration-function:'
            || registration_function_oid::TEXT || ':' || pg_catalog.md5(
                pg_catalog.pg_get_functiondef(registration_function_oid)
            )
        );
    EXECUTE 'COMMENT ON TRIGGER trg_capture_restart_registration '
        || 'ON public.strategies IS '
        || pg_catalog.quote_literal(
            'restart-drawdown-57:registration-trigger:'
            || registration_trigger_oid::TEXT || ':' || pg_catalog.md5(
                pg_catalog.pg_get_triggerdef(registration_trigger_oid)
            )
        );
    EXECUTE 'COMMENT ON INDEX public.idx_strategy_restart_drawdown_events_one_actionable IS '
        || pg_catalog.quote_literal(
            'restart-drawdown-57:index:' || index_oid::TEXT || ':' || pg_catalog.md5(
                pg_catalog.pg_get_indexdef(index_oid)
            )
        );
    EXECUTE 'COMMENT ON INDEX public.idx_strategy_restart_drawdown_events_newest IS '
        || pg_catalog.quote_literal(
            'restart-drawdown-57:newest-index:' || newest_index_oid::TEXT || ':'
            || pg_catalog.md5(pg_catalog.pg_get_indexdef(newest_index_oid))
        );
END $$;

-- Later migrations grant broad strategy_user rights on historical tables.
-- This table is deliberately excluded: only the trusted relay/manager writer
-- may create or transition restart evidence; snapshots finalise through the
-- narrowly scoped trigger above.
REVOKE ALL ON TABLE public.strategy_restart_drawdown_events FROM PUBLIC;
REVOKE ALL ON TABLE public.strategy_restart_drawdown_events FROM strategy_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.strategy_restart_drawdown_events TO nt_trading_ops;
REVOKE ALL ON FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot() FROM strategy_user;
REVOKE ALL ON FUNCTION public.capture_restart_registration_from_strategy() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.capture_restart_registration_from_strategy() FROM strategy_user;

COMMIT;

INSERT INTO public.schema_migrations(filename, checksum) VALUES ('57_restart_drawdown_baselines.sql', '96e76ea1efb4f0a23e7df08447b52595') ON CONFLICT DO NOTHING;
