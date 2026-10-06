"""Disposable-PostgreSQL regression tests for migration-57 trust/provenance."""
from __future__ import annotations

import pathlib
import subprocess

from tests.test_initdb_replay import IMAGE, _PG_PASSWORD, fresh_initdb_container


ROOT = pathlib.Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "postgres" / "init" / "57_restart_drawdown_baselines.sql"
ROLLBACK = ROOT / "postgres" / "rollback" / "57_restart_drawdown_baselines.rollback.sql"


def _psql_script(container: str, script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "docker", "exec", "-i", container,
            "psql", "-v", "ON_ERROR_STOP=1", "-U", "nt_trading_ops", "-d", "nt_trading",
        ],
        input=script,
        text=True,
        capture_output=True,
        check=False,
    )


def _tcp_psql_script(container: str, script: str) -> subprocess.CompletedProcess[str]:
    """Connect over TCP from the replacement container network namespace."""
    return subprocess.run(
        [
            "docker", "run", "--rm", "-i",
            "--tmpfs", "/var/lib/postgresql/data",
            "--network", f"container:{container}",
            "-e", f"PGPASSWORD={_PG_PASSWORD}", IMAGE,
            "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1",
            "-U", "nt_trading_ops", "-d", "nt_trading",
        ],
        input=script,
        text=True,
        capture_output=True,
        check=False,
    )


def _must_succeed(container: str, script: str) -> None:
    result = _psql_script(container, script)
    assert result.returncode == 0, result.stdout + result.stderr


def _replace_trigger_without_marker(container: str) -> None:
    _must_succeed(
        container,
        """
        DROP TRIGGER trg_finalize_restart_drawdown_baseline ON public.equity_snapshots;
        CREATE TRIGGER trg_finalize_restart_drawdown_baseline
        AFTER INSERT ON public.equity_snapshots
        FOR EACH ROW EXECUTE FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot();
        """,
    )


def _restore_trigger_marker(container: str) -> None:
    _must_succeed(
        container,
        """
        DO $$
        DECLARE trigger_oid pg_catalog.oid;
        BEGIN
          SELECT oid INTO trigger_oid FROM pg_catalog.pg_trigger
           WHERE tgrelid = 'public.equity_snapshots'::pg_catalog.regclass
             AND tgname = 'trg_finalize_restart_drawdown_baseline';
          EXECUTE 'COMMENT ON TRIGGER trg_finalize_restart_drawdown_baseline ON public.equity_snapshots IS '
            || pg_catalog.quote_literal(
              'restart-drawdown-57:trigger:' || trigger_oid::TEXT || ':'
              || pg_catalog.md5(pg_catalog.pg_get_triggerdef(trigger_oid))
            );
        END $$;
        """,
    )


def _replace_registration_trigger_without_marker(container: str) -> None:
    _must_succeed(
        container,
        """
        DROP TRIGGER trg_capture_restart_registration ON public.strategies;
        CREATE TRIGGER trg_capture_restart_registration
        AFTER INSERT OR UPDATE OF registered_at ON public.strategies
        FOR EACH ROW EXECUTE FUNCTION public.capture_restart_registration_from_strategy();
        """,
    )


def _tamper_registration_function_marker(container: str) -> None:
    _must_succeed(
        container,
        "COMMENT ON FUNCTION public.capture_restart_registration_from_strategy() "
        "IS 'unowned-registration-function';",
    )


def _restore_registration_function_marker(container: str) -> None:
    _must_succeed(
        container,
        """
        DO $$
        DECLARE function_oid pg_catalog.oid;
        BEGIN
          function_oid := pg_catalog.to_regprocedure(
            'public.capture_restart_registration_from_strategy()'
          )::pg_catalog.oid;
          EXECUTE 'COMMENT ON FUNCTION public.capture_restart_registration_from_strategy() IS '
            || pg_catalog.quote_literal(
              'restart-drawdown-57:registration-function:' || function_oid::TEXT || ':'
              || pg_catalog.md5(pg_catalog.pg_get_functiondef(function_oid))
            );
        END $$;
        """,
    )


def _restore_registration_trigger_marker(container: str) -> None:
    _must_succeed(
        container,
        """
        DO $$
        DECLARE trigger_oid pg_catalog.oid;
        BEGIN
          SELECT oid INTO trigger_oid FROM pg_catalog.pg_trigger
           WHERE tgrelid = 'public.strategies'::pg_catalog.regclass
             AND tgname = 'trg_capture_restart_registration';
          EXECUTE 'COMMENT ON TRIGGER trg_capture_restart_registration ON public.strategies IS '
            || pg_catalog.quote_literal(
              'restart-drawdown-57:registration-trigger:' || trigger_oid::TEXT || ':'
              || pg_catalog.md5(pg_catalog.pg_get_triggerdef(trigger_oid))
            );
        END $$;
        """,
    )


def _replace_index_without_marker(container: str) -> None:
    _must_succeed(
        container,
        """
        DROP INDEX public.idx_strategy_restart_drawdown_events_one_actionable;
        CREATE INDEX idx_strategy_restart_drawdown_events_one_actionable
          ON public.strategy_restart_drawdown_events (strategy_id);
        """,
    )


def _restore_index_marker(container: str) -> None:
    _must_succeed(
        container,
        """
        DROP INDEX public.idx_strategy_restart_drawdown_events_one_actionable;
        CREATE UNIQUE INDEX idx_strategy_restart_drawdown_events_one_actionable
          ON public.strategy_restart_drawdown_events (strategy_id)
          WHERE state IN ('PENDING', 'ACTUATED');
        DO $$
        DECLARE index_oid pg_catalog.oid;
        BEGIN
          index_oid := pg_catalog.to_regclass(
            'public.idx_strategy_restart_drawdown_events_one_actionable'
          )::pg_catalog.oid;
          EXECUTE 'COMMENT ON INDEX public.idx_strategy_restart_drawdown_events_one_actionable IS '
            || pg_catalog.quote_literal(
              'restart-drawdown-57:index:' || index_oid::TEXT || ':'
              || pg_catalog.md5(pg_catalog.pg_get_indexdef(index_oid))
            );
        END $$;
        """,
    )


def _replace_newest_index_with_wrong_owned_shape(container: str) -> None:
    _must_succeed(
        container,
        """
        DROP INDEX public.idx_strategy_restart_drawdown_events_newest;
        CREATE INDEX idx_strategy_restart_drawdown_events_newest
          ON public.strategy_restart_drawdown_events (strategy_id, requested_at DESC);
        DO $$
        DECLARE index_oid pg_catalog.oid;
        BEGIN
          index_oid := pg_catalog.to_regclass(
            'public.idx_strategy_restart_drawdown_events_newest'
          )::pg_catalog.oid;
          EXECUTE 'COMMENT ON INDEX public.idx_strategy_restart_drawdown_events_newest IS '
            || pg_catalog.quote_literal(
              'restart-drawdown-57:newest-index:' || index_oid::TEXT || ':'
              || pg_catalog.md5(pg_catalog.pg_get_indexdef(index_oid))
            );
        END $$;
        """,
    )


def _restore_newest_index(container: str) -> None:
    _must_succeed(
        container,
        """
        DROP INDEX public.idx_strategy_restart_drawdown_events_newest;
        CREATE INDEX idx_strategy_restart_drawdown_events_newest
          ON public.strategy_restart_drawdown_events (
            strategy_id, requested_at DESC, id DESC
          );
        DO $$
        DECLARE index_oid pg_catalog.oid;
        BEGIN
          index_oid := pg_catalog.to_regclass(
            'public.idx_strategy_restart_drawdown_events_newest'
          )::pg_catalog.oid;
          EXECUTE 'COMMENT ON INDEX public.idx_strategy_restart_drawdown_events_newest IS '
            || pg_catalog.quote_literal(
              'restart-drawdown-57:newest-index:' || index_oid::TEXT || ':'
              || pg_catalog.md5(pg_catalog.pg_get_indexdef(index_oid))
            );
        END $$;
        """,
    )


def test_untrusted_snapshot_values_and_unowned_objects_are_refused(
    fresh_initdb_container: str,
) -> None:
    """Server insertion time, object markers, and atomic recovery stay fail-closed."""
    # The trusted lifecycle must persist the exact address from Docker inspect
    # on nt-v3-nautilus-net, not an address from strategy-net. Both spoof cases
    # below use non-NULL TCP sources and SET ROLE strategy_user.
    _must_succeed(
        fresh_initdb_container,
        """
        INSERT INTO public.strategies (id, display_name)
        VALUES ('provenance-target', 'Provenance target');
        INSERT INTO public.strategy_restart_drawdown_events (
          id, strategy_id, container_id, expected_client_addr, restart_source, correlation_id,
          requested_at, expires_at, restart_succeeded_at, registered_at, registration_marker, state
        ) VALUES (
          '00000000-0000-0000-0000-000000000057', 'provenance-target', 'exact-container', '127.0.0.1',
          'auto_remediation', '10000000-0000-0000-0000-000000000057',
          pg_catalog.statement_timestamp() - INTERVAL '2 seconds',
          pg_catalog.statement_timestamp() + INTERVAL '2 hours',
          pg_catalog.statement_timestamp() - INTERVAL '1 second',
          pg_catalog.statement_timestamp() + INTERVAL '1 hour',
          '20000000-0000-0000-0000-000000000057', 'ACTUATED'
        );
        """,
    )
    spoofed_ts = _tcp_psql_script(
        fresh_initdb_container,
        """
        SET ROLE strategy_user;
        INSERT INTO public.equity_snapshots (strategy_id, ts, ts_ns, equity, open_pnl, open_positions)
        VALUES ('provenance-target', 0, 999999999999999999, 1000, 0, 0);
        """,
    )
    assert spoofed_ts.returncode == 0, spoofed_ts.stdout + spoofed_ts.stderr
    state = _psql_script(
        fresh_initdb_container,
        "SELECT state || ':' || COALESCE(first_snapshot_id::TEXT, 'none') "
        "FROM public.strategy_restart_drawdown_events "
        "WHERE id = '00000000-0000-0000-0000-000000000057';",
    )
    assert state.returncode == 0, state.stderr
    assert "ACTUATED:none" in state.stdout

    # A socket client reports NULL inet_client_addr() and must not consume a
    # baseline even after a trusted registration marker is old enough.
    _must_succeed(
        fresh_initdb_container,
        """
        INSERT INTO public.strategies (id, display_name)
        VALUES ('unix-target', 'Unix target');
        INSERT INTO public.strategy_restart_drawdown_events (
          id, strategy_id, container_id, expected_client_addr, restart_source, correlation_id,
          requested_at, expires_at, restart_succeeded_at, registered_at, registration_marker, state
        ) VALUES (
          '00000000-0000-0000-0000-000000000058', 'unix-target', 'exact-container', '127.0.0.1',
          'operator', '10000000-0000-0000-0000-000000000058',
          pg_catalog.statement_timestamp() - INTERVAL '3 seconds',
          pg_catalog.statement_timestamp() + INTERVAL '10 minutes',
          pg_catalog.statement_timestamp() - INTERVAL '2 seconds',
          pg_catalog.statement_timestamp() - INTERVAL '1 second',
          '20000000-0000-0000-0000-000000000058', 'ACTUATED'
        );
        """,
    )
    unix_source = _psql_script(
        fresh_initdb_container,
        """
        SET ROLE strategy_user;
        INSERT INTO public.equity_snapshots (strategy_id, ts, ts_ns, equity, open_pnl, open_positions)
        VALUES ('unix-target', 0, 1, 1000, 0, 0);
        """,
    )
    assert unix_source.returncode == 0, unix_source.stdout + unix_source.stderr
    unix_state = _psql_script(
        fresh_initdb_container,
        "SELECT state || ':' || COALESCE(first_snapshot_id::TEXT, 'none') "
        "FROM public.strategy_restart_drawdown_events "
        "WHERE id = '00000000-0000-0000-0000-000000000058';",
    )
    assert unix_state.returncode == 0, unix_state.stderr
    assert "ACTUATED:none" in unix_state.stdout

    _must_succeed(
        fresh_initdb_container,
        """
        INSERT INTO public.strategies (id, display_name)
        VALUES ('mismatch-target', 'Mismatch target');
        INSERT INTO public.strategy_restart_drawdown_events (
          id, strategy_id, container_id, expected_client_addr, restart_source, correlation_id,
          requested_at, expires_at, restart_succeeded_at, registered_at, registration_marker, state
        ) VALUES (
          '00000000-0000-0000-0000-000000000060', 'mismatch-target', 'exact-container', '203.0.113.60',
          'operator', '10000000-0000-0000-0000-000000000060',
          pg_catalog.statement_timestamp() - INTERVAL '3 seconds',
          pg_catalog.statement_timestamp() + INTERVAL '10 minutes',
          pg_catalog.statement_timestamp() - INTERVAL '2 seconds',
          pg_catalog.statement_timestamp() - INTERVAL '1 second',
          '20000000-0000-0000-0000-000000000060', 'ACTUATED'
        );
        """,
    )
    mismatch_source = _tcp_psql_script(
        fresh_initdb_container,
        """
        SET ROLE strategy_user;
        INSERT INTO public.equity_snapshots (strategy_id, ts, ts_ns, equity, open_pnl, open_positions)
        VALUES ('mismatch-target', 0, 1, 1000, 0, 0);
        """,
    )
    assert mismatch_source.returncode == 0, mismatch_source.stdout + mismatch_source.stderr
    mismatch_state = _psql_script(
        fresh_initdb_container,
        "SELECT state || ':' || COALESCE(first_snapshot_id::TEXT, 'none') "
        "FROM public.strategy_restart_drawdown_events "
        "WHERE id = '00000000-0000-0000-0000-000000000060';",
    )
    assert mismatch_state.returncode == 0, mismatch_state.stderr
    assert "ACTUATED:none" in mismatch_state.stdout

    # The same trusted lifecycle state establishes only when PostgreSQL sees
    # the exact expected TCP source address from the container namespace.
    _must_succeed(
        fresh_initdb_container,
        """
        INSERT INTO public.strategies (id, display_name)
        VALUES ('tcp-target', 'TCP target');
        INSERT INTO public.strategy_restart_drawdown_events (
          id, strategy_id, container_id, expected_client_addr, restart_source, correlation_id,
          requested_at, expires_at, restart_succeeded_at, registered_at, registration_marker, state
        ) VALUES (
          '00000000-0000-0000-0000-000000000059', 'tcp-target', 'exact-container', '127.0.0.1',
          'operator', '10000000-0000-0000-0000-000000000059',
          pg_catalog.statement_timestamp() - INTERVAL '3 seconds',
          pg_catalog.statement_timestamp() + INTERVAL '10 minutes',
          pg_catalog.statement_timestamp() - INTERVAL '2 seconds',
          pg_catalog.statement_timestamp() - INTERVAL '1 second',
          '20000000-0000-0000-0000-000000000059', 'ACTUATED'
        );
        """,
    )
    established = _tcp_psql_script(
        fresh_initdb_container,
        """
        SET ROLE strategy_user;
        INSERT INTO public.equity_snapshots (strategy_id, ts, ts_ns, equity, open_pnl, open_positions)
        VALUES ('tcp-target', 0, 1, 1000, 0, 0);
        """,
    )
    assert established.returncode == 0, established.stdout + established.stderr
    matching = _psql_script(
        fresh_initdb_container,
        "SELECT state || ':' || COALESCE(first_snapshot_id::TEXT, 'none') "
        "FROM public.strategy_restart_drawdown_events "
        "WHERE id = '00000000-0000-0000-0000-000000000059';",
    )
    assert matching.returncode == 0, matching.stderr
    assert "ESTABLISHED:" in matching.stdout

    _replace_trigger_without_marker(fresh_initdb_container)
    rerun = _psql_script(fresh_initdb_container, MIGRATION.read_text(encoding="utf-8"))
    assert rerun.returncode != 0
    assert "migration-57 object provenance mismatch" in (rerun.stdout + rerun.stderr)
    _restore_trigger_marker(fresh_initdb_container)

    _tamper_registration_function_marker(fresh_initdb_container)
    rerun = _psql_script(fresh_initdb_container, MIGRATION.read_text(encoding="utf-8"))
    assert rerun.returncode != 0
    assert "migration-57 object provenance mismatch" in (rerun.stdout + rerun.stderr)
    _restore_registration_function_marker(fresh_initdb_container)

    _replace_registration_trigger_without_marker(fresh_initdb_container)
    rerun = _psql_script(fresh_initdb_container, MIGRATION.read_text(encoding="utf-8"))
    assert rerun.returncode != 0
    assert "migration-57 object provenance mismatch" in (rerun.stdout + rerun.stderr)
    _restore_registration_trigger_marker(fresh_initdb_container)

    _replace_index_without_marker(fresh_initdb_container)
    rerun = _psql_script(fresh_initdb_container, MIGRATION.read_text(encoding="utf-8"))
    assert rerun.returncode != 0
    assert "migration-57 index provenance mismatch" in (rerun.stdout + rerun.stderr)
    _restore_index_marker(fresh_initdb_container)

    # A forged ownership marker cannot make a wrong non-partial newest-event
    # index satisfy the expected-shape guard.
    _replace_newest_index_with_wrong_owned_shape(fresh_initdb_container)
    rerun = _psql_script(fresh_initdb_container, MIGRATION.read_text(encoding="utf-8"))
    assert rerun.returncode != 0
    assert "migration-57 newest-event index shape mismatch" in (
        rerun.stdout + rerun.stderr
    )
    _restore_newest_index(fresh_initdb_container)

    # Simulate the small pre-tail crash window: committed objects/markers but
    # no ledger row. Rerun deterministically adopts only the verified objects.
    _must_succeed(
        fresh_initdb_container,
        "DELETE FROM public.schema_migrations WHERE filename = '57_restart_drawdown_baselines.sql';",
    )
    recovered = _psql_script(fresh_initdb_container, MIGRATION.read_text(encoding="utf-8"))
    assert recovered.returncode == 0, recovered.stdout + recovered.stderr

    # Marker ownership also makes an empty-table rollback deterministic before
    # the ledger tail is restored (the interruption path must not strand DDL).
    _must_succeed(
        fresh_initdb_container,
        """
        DELETE FROM public.strategy_restart_drawdown_events;
        DELETE FROM public.schema_migrations WHERE filename = '57_restart_drawdown_baselines.sql';
        """,
    )
    rollback = _psql_script(fresh_initdb_container, ROLLBACK.read_text(encoding="utf-8"))
    assert rollback.returncode == 0, rollback.stdout + rollback.stderr
    repeated = _psql_script(fresh_initdb_container, ROLLBACK.read_text(encoding="utf-8"))
    assert repeated.returncode == 0, repeated.stdout + repeated.stderr
