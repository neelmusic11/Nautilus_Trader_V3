"""Disposable-PostgreSQL coverage for restart-baseline lifecycle semantics."""
from __future__ import annotations

import os
import selectors
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_initdb_replay import IMAGE, _PG_PASSWORD, fresh_initdb_container


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


def _psql_script(container: str, script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            container,
            "psql",
            "-At",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "nt_trading_ops",
            "-d",
            "nt_trading",
        ],
        input=script,
        text=True,
        capture_output=True,
        check=False,
    )


def _tcp_psql_command(container: str) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "-i",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "--network",
        f"container:{container}",
        "-e",
        f"PGPASSWORD={_PG_PASSWORD}",
        IMAGE,
        "psql",
        "-At",
        "-v",
        "ON_ERROR_STOP=1",
        "-h",
        "127.0.0.1",
        "-U",
        "nt_trading_ops",
        "-d",
        "nt_trading",
    ]


def _tcp_psql_script(container: str, script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _tcp_psql_command(container),
        input=script,
        text=True,
        capture_output=True,
        check=False,
    )


def _must_succeed(container: str, script: str, *, tcp: bool = False) -> str:
    result = (
        _tcp_psql_script(container, script)
        if tcp
        else _psql_script(container, script)
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()


def _event_values(
    strategy_id: str,
    event_id: str,
    correlation_id: str,
    *,
    state: str = "ACTUATED",
    expected_client_addr: str = "127.0.0.1",
    requested: str = "pg_catalog.statement_timestamp() - INTERVAL '3 seconds'",
    expires: str = "pg_catalog.statement_timestamp() + INTERVAL '15 minutes'",
    restart_succeeded: str = "pg_catalog.statement_timestamp() - INTERVAL '2 seconds'",
    registered: str = "pg_catalog.statement_timestamp() - INTERVAL '1 second'",
    marker: str = "gen_random_uuid()",
    failure_reason: str = "NULL",
) -> str:
    return f"""
      '{event_id}', '{strategy_id}', 'exact-container-{strategy_id}',
      '{expected_client_addr}', 'auto_remediation', '{correlation_id}',
      {requested}, {expires}, {restart_succeeded}, {registered}, {marker},
      '{state}', {failure_reason}
    """


def _insert_event(container: str, values: str) -> None:
    _must_succeed(
        container,
        f"""
        INSERT INTO public.strategy_restart_drawdown_events (
          id, strategy_id, container_id, expected_client_addr, restart_source,
          correlation_id, requested_at, expires_at, restart_succeeded_at,
          registered_at, registration_marker, state, failure_reason
        ) VALUES ({values});
        """,
    )


def _insert_snapshot(
    container: str,
    strategy_id: str,
    equity: str,
    ts_ns: int,
) -> subprocess.CompletedProcess[str]:
    return _tcp_psql_script(
        container,
        f"""
        SET ROLE strategy_user;
        INSERT INTO public.equity_snapshots (
          strategy_id, ts, ts_ns, equity, open_pnl, open_positions
        ) VALUES ('{strategy_id}', 0, {ts_ns}, {equity}, 0, 0);
        """,
    )


def _register_strategy(
    container: str,
    strategy_id: str,
    *,
    registered_at_sql: str = "EXTRACT(EPOCH FROM pg_catalog.statement_timestamp())",
) -> subprocess.CompletedProcess[str]:
    return _tcp_psql_script(
        container,
        f"""
        SET ROLE strategy_user;
        UPDATE public.strategies
           SET registered_at = {registered_at_sql},
               status = 'online'
         WHERE id = '{strategy_id}';
        """,
    )


def _event_row(container: str, event_id: str) -> str:
    return _must_succeed(
        container,
        "SELECT state || '|' || COALESCE(first_snapshot_id::TEXT, 'none') || '|' "
        "|| COALESCE(baseline_equity::TEXT, 'none') || '|' "
        "|| COALESCE(failure_reason, 'none') FROM "
        "public.strategy_restart_drawdown_events "
        f"WHERE id = '{event_id}';",
    )


def _unique_ids(number: int) -> tuple[str, str]:
    return (
        f"00000000-0000-0000-0001-{number:012d}",
        f"10000000-0000-0000-0001-{number:012d}",
    )


def test_first_finite_snapshot_after_actuated_registered_restart_establishes_baseline(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-first-valid"
    event_id, correlation_id = _unique_ids(1)
    _must_succeed(
        fresh_initdb_container,
        "INSERT INTO public.strategies (id, display_name, equity_peak) "
        f"VALUES ('{strategy_id}', 'First valid', 2000);",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            registered="NULL",
            marker="NULL",
        ),
    )

    registration = _register_strategy(fresh_initdb_container, strategy_id)
    assert registration.returncode == 0, registration.stdout + registration.stderr
    captured = _must_succeed(
        fresh_initdb_container,
        "SELECT (registered_at IS NOT NULL)::TEXT || '|' "
        "|| (registration_marker IS NOT NULL)::TEXT || '|' || version::TEXT "
        "FROM public.strategy_restart_drawdown_events "
        f"WHERE id = '{event_id}';",
    )
    assert captured == "true|true|2"

    inserted = _insert_snapshot(fresh_initdb_container, strategy_id, "1234.50000000", 101)
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr

    row = _event_row(fresh_initdb_container, event_id)
    assert row.startswith("ESTABLISHED|")
    assert "|none|" not in row
    assert "|1234.50000000|none" in row
    assert _must_succeed(
        fresh_initdb_container,
        f"SELECT equity_peak = 2000 FROM public.strategies WHERE id = '{strategy_id}';",
    ) == "t"


def test_registration_before_pending_or_actuation_does_not_qualify(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-registration-too-early"
    event_id, correlation_id = _unique_ids(3)
    created = _tcp_psql_script(
        fresh_initdb_container,
        f"""
        SET ROLE strategy_user;
        INSERT INTO public.strategies (id, display_name, registered_at)
        VALUES (
          '{strategy_id}', 'Registration too early',
          EXTRACT(EPOCH FROM pg_catalog.statement_timestamp())
        );
        """,
    )
    assert created.returncode == 0, created.stdout + created.stderr
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            state="PENDING",
            restart_succeeded="NULL",
            registered="NULL",
            marker="NULL",
        ),
    )
    _must_succeed(
        fresh_initdb_container,
        f"""
        UPDATE public.strategy_restart_drawdown_events
           SET state = 'ACTUATED',
               restart_succeeded_at = pg_catalog.statement_timestamp()
         WHERE id = '{event_id}';
        """,
    )

    inserted = _insert_snapshot(fresh_initdb_container, strategy_id, "902", 203)
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    assert _event_row(fresh_initdb_container, event_id).startswith("ACTUATED|none|none|")
    captured = _must_succeed(
        fresh_initdb_container,
        "SELECT (registered_at IS NULL)::TEXT || '|' "
        "|| (registration_marker IS NULL)::TEXT "
        "FROM public.strategy_restart_drawdown_events "
        f"WHERE id = '{event_id}';",
    )
    assert captured == "true|true"


def test_registration_while_pending_does_not_qualify_after_later_actuation(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-registration-while-pending"
    event_id, correlation_id = _unique_ids(4)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Pending registration');",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            state="PENDING",
            restart_succeeded="NULL",
            registered="NULL",
            marker="NULL",
        ),
    )

    registration = _register_strategy(fresh_initdb_container, strategy_id)
    assert registration.returncode == 0, registration.stdout + registration.stderr
    assert _event_row(fresh_initdb_container, event_id).startswith("PENDING|none|none|")
    _must_succeed(
        fresh_initdb_container,
        f"""
        UPDATE public.strategy_restart_drawdown_events
           SET state = 'ACTUATED',
               restart_succeeded_at = pg_catalog.statement_timestamp()
         WHERE id = '{event_id}';
        """,
    )

    inserted = _insert_snapshot(fresh_initdb_container, strategy_id, "903", 204)
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    assert _event_row(fresh_initdb_container, event_id).startswith("ACTUATED|none|none|")
    assert _must_succeed(
        fresh_initdb_container,
        "SELECT (registered_at IS NULL)::TEXT || '|' "
        "|| (registration_marker IS NULL)::TEXT || '|' || version::TEXT "
        "FROM public.strategy_restart_drawdown_events "
        f"WHERE id = '{event_id}';",
    ) == "true|true|1"


def test_status_only_update_does_not_capture_existing_registration_value(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-status-only-registration"
    event_id, correlation_id = _unique_ids(5)
    _must_succeed(
        fresh_initdb_container,
        f"""
        INSERT INTO public.strategies (id, display_name, registered_at)
        VALUES ('{strategy_id}', 'Status only', 1);
        """,
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            registered="NULL",
            marker="NULL",
        ),
    )

    status_only = _tcp_psql_script(
        fresh_initdb_container,
        f"""
        SET ROLE strategy_user;
        UPDATE public.strategies SET status = 'online' WHERE id = '{strategy_id}';
        """,
    )
    assert status_only.returncode == 0, status_only.stdout + status_only.stderr
    assert _must_succeed(
        fresh_initdb_container,
        "SELECT (registered_at IS NULL)::TEXT || '|' "
        "|| (registration_marker IS NULL)::TEXT || '|' || version::TEXT "
        "FROM public.strategy_restart_drawdown_events "
        f"WHERE id = '{event_id}';",
    ) == "true|true|1"


def test_registration_uses_server_time_and_distinct_database_markers(
    fresh_initdb_container: str,
) -> None:
    markers: list[str] = []
    for number in (6, 7):
        strategy_id = f"lifecycle-server-registration-{number}"
        event_id, correlation_id = _unique_ids(number)
        _must_succeed(
            fresh_initdb_container,
            f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Server registration');",
        )
        _insert_event(
            fresh_initdb_container,
            _event_values(
                strategy_id,
                event_id,
                correlation_id,
                registered="NULL",
                marker="NULL",
            ),
        )

        registration = _register_strategy(
            fresh_initdb_container,
            strategy_id,
            registered_at_sql="1",
        )
        assert registration.returncode == 0, registration.stdout + registration.stderr
        captured = _must_succeed(
            fresh_initdb_container,
            "SELECT (registered_at > pg_catalog.statement_timestamp() - INTERVAL '1 minute')::TEXT "
            "|| '|' || registration_marker::TEXT FROM "
            "public.strategy_restart_drawdown_events "
            f"WHERE id = '{event_id}';",
        )
        is_current, marker = captured.split("|", maxsplit=1)
        assert is_current == "true"
        assert marker
        markers.append(marker)
        assert _must_succeed(
            fresh_initdb_container,
            f"SELECT registered_at::TEXT FROM public.strategies WHERE id = '{strategy_id}';",
        ) == "1"

    assert markers[0] != markers[1]


def test_pre_restart_and_server_stale_snapshots_cannot_establish_baseline(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-stale"
    event_id, correlation_id = _unique_ids(2)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Stale');",
    )

    before_event = _insert_snapshot(fresh_initdb_container, strategy_id, "900", 201)
    assert before_event.returncode == 0, before_event.stdout + before_event.stderr

    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            expires="pg_catalog.statement_timestamp() + INTERVAL '2 hours'",
            restart_succeeded="pg_catalog.statement_timestamp() + INTERVAL '1 hour'",
            registered="pg_catalog.statement_timestamp() + INTERVAL '1 hour 1 second'",
        ),
    )
    stale = _insert_snapshot(fresh_initdb_container, strategy_id, "901", 1)
    assert stale.returncode == 0, stale.stdout + stale.stderr
    assert _event_row(fresh_initdb_container, event_id).startswith("ACTUATED|none|none|")


@pytest.mark.parametrize(
    ("suffix", "equity"),
    [
        ("zero", "0"),
        ("negative", "-1"),
        ("nan", "'NaN'::numeric"),
        ("positive-infinity", "'Infinity'::numeric"),
        ("negative-infinity", "'-Infinity'::numeric"),
    ],
)
def test_non_finite_or_non_positive_snapshot_cannot_establish_baseline(
    fresh_initdb_container: str,
    suffix: str,
    equity: str,
) -> None:
    number = {
        "zero": 10,
        "negative": 11,
        "nan": 12,
        "positive-infinity": 13,
        "negative-infinity": 14,
    }[suffix]
    strategy_id = f"lifecycle-invalid-{suffix}"
    event_id, correlation_id = _unique_ids(number)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Invalid');",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(strategy_id, event_id, correlation_id),
    )

    inserted = _insert_snapshot(fresh_initdb_container, strategy_id, equity, 200 + number)
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    assert _event_row(fresh_initdb_container, event_id).startswith("ACTUATED|none|none|")


def test_wrong_source_snapshot_cannot_establish_baseline(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-wrong-source"
    event_id, correlation_id = _unique_ids(20)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Wrong source');",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            expected_client_addr="203.0.113.20",
        ),
    )

    inserted = _insert_snapshot(fresh_initdb_container, strategy_id, "1000", 220)
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    assert _event_row(fresh_initdb_container, event_id).startswith("ACTUATED|none|none|")


def test_unregistered_snapshot_cannot_establish_baseline(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-unregistered"
    event_id, correlation_id = _unique_ids(21)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Unregistered');",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            registered="NULL",
            marker="NULL",
        ),
    )

    inserted = _insert_snapshot(fresh_initdb_container, strategy_id, "1000", 221)
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    assert _event_row(fresh_initdb_container, event_id).startswith("ACTUATED|none|none|")


def test_registration_handoff_rejects_wrong_source(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-registration-wrong-source"
    event_id, correlation_id = _unique_ids(22)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Wrong registration source');",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            expected_client_addr="203.0.113.22",
            registered="NULL",
            marker="NULL",
        ),
    )

    registration = _register_strategy(fresh_initdb_container, strategy_id)
    assert registration.returncode == 0, registration.stdout + registration.stderr
    captured = _must_succeed(
        fresh_initdb_container,
        "SELECT (registered_at IS NULL)::TEXT || '|' "
        "|| (registration_marker IS NULL)::TEXT || '|' || version::TEXT "
        "FROM public.strategy_restart_drawdown_events "
        f"WHERE id = '{event_id}';",
    )
    assert captured == "true|true|1"


def test_second_snapshot_cannot_replace_established_baseline(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-immutable"
    event_id, correlation_id = _unique_ids(30)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Immutable');",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(strategy_id, event_id, correlation_id),
    )
    first = _insert_snapshot(fresh_initdb_container, strategy_id, "1100", 301)
    assert first.returncode == 0, first.stdout + first.stderr
    original = _event_row(fresh_initdb_container, event_id)

    second = _insert_snapshot(fresh_initdb_container, strategy_id, "999", 302)
    assert second.returncode == 0, second.stdout + second.stderr
    assert _event_row(fresh_initdb_container, event_id) == original
    assert "|1100.00000000|none" in original


def test_expiry_records_evidence_and_default_is_fifteen_minutes(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-expiry"
    event_id, correlation_id = _unique_ids(40)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Expiry');",
    )
    default_delta = _must_succeed(
        fresh_initdb_container,
        f"""
        INSERT INTO public.strategy_restart_drawdown_events (
          id, strategy_id, container_id, expected_client_addr, restart_source,
          correlation_id, state
        ) VALUES (
          '{event_id}', '{strategy_id}', 'exact-container', '127.0.0.1',
          'operator', '{correlation_id}', 'PENDING'
        ) RETURNING expires_at - requested_at;
        """,
    )
    assert "00:15:00" in default_delta

    _must_succeed(
        fresh_initdb_container,
        f"""
        UPDATE public.strategy_restart_drawdown_events
           SET state = 'ACTUATED',
               requested_at = pg_catalog.statement_timestamp() - INTERVAL '20 minutes',
               expires_at = pg_catalog.statement_timestamp() - INTERVAL '5 minutes',
               restart_succeeded_at = pg_catalog.statement_timestamp() - INTERVAL '19 minutes',
               registered_at = pg_catalog.statement_timestamp() - INTERVAL '18 minutes',
               registration_marker = gen_random_uuid()
         WHERE id = '{event_id}';
        """,
    )
    inserted = _insert_snapshot(fresh_initdb_container, strategy_id, "1000", 401)
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    expired = _event_row(fresh_initdb_container, event_id)
    assert expired.startswith("EXPIRED|none|none|")
    assert "expiry reached" in expired


@pytest.mark.parametrize(("newer_state", "number"), [("FAILED", 50), ("EXPIRED", 51)])
def test_newer_failed_or_expired_event_prevents_older_event_fallback(
    fresh_initdb_container: str,
    newer_state: str,
    number: int,
) -> None:
    strategy_id = f"lifecycle-no-fallback-{newer_state.lower()}"
    old_event_id, old_correlation_id = _unique_ids(number)
    new_event_id, new_correlation_id = _unique_ids(number + 100)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'No fallback');",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            old_event_id,
            old_correlation_id,
            requested="pg_catalog.statement_timestamp() - INTERVAL '10 minutes'",
            expires="pg_catalog.statement_timestamp() + INTERVAL '10 minutes'",
            restart_succeeded="pg_catalog.statement_timestamp() - INTERVAL '9 minutes'",
            registered="NULL",
            marker="NULL",
        ),
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            new_event_id,
            new_correlation_id,
            state=newer_state,
            requested="pg_catalog.statement_timestamp() - INTERVAL '2 minutes'",
            expires="pg_catalog.statement_timestamp() + INTERVAL '13 minutes'",
            restart_succeeded="NULL",
            registered="NULL",
            marker="NULL",
            failure_reason=f"'{newer_state.lower()} restart evidence'",
        ),
    )

    registration = _register_strategy(fresh_initdb_container, strategy_id)
    assert registration.returncode == 0, registration.stdout + registration.stderr
    assert _event_row(fresh_initdb_container, old_event_id).startswith(
        "ACTUATED|none|none|"
    )

    inserted = _insert_snapshot(fresh_initdb_container, strategy_id, "1200", 500 + number)
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    assert _event_row(fresh_initdb_container, old_event_id).startswith(
        "ACTUATED|none|none|"
    )
    assert _event_row(fresh_initdb_container, new_event_id).startswith(
        f"{newer_state}|none|none|{newer_state.lower()} restart evidence"
    )


@pytest.mark.parametrize(
    ("operation", "sql"),
    [
        (
            "insert",
            "INSERT INTO public.strategy_restart_drawdown_events "
            "(id, strategy_id, container_id, expected_client_addr, restart_source, correlation_id, state) "
            "VALUES ('00000000-0000-0000-0001-000000000161', 'lifecycle-permissions', "
            "'forged', '127.0.0.1', 'operator', "
            "'10000000-0000-0000-0001-000000000161', 'PENDING')",
        ),
        (
            "update",
            "UPDATE public.strategy_restart_drawdown_events SET state = 'FAILED', "
            "failure_reason = 'forged' WHERE id = "
            "'00000000-0000-0000-0001-000000000060'",
        ),
        (
            "delete",
            "DELETE FROM public.strategy_restart_drawdown_events WHERE id = "
            "'00000000-0000-0000-0001-000000000060'",
        ),
    ],
)
def test_strategy_user_cannot_mutate_restart_events(
    fresh_initdb_container: str,
    operation: str,
    sql: str,
) -> None:
    strategy_id = "lifecycle-permissions"
    event_id, correlation_id = _unique_ids(60)
    exists = _must_succeed(
        fresh_initdb_container,
        f"SELECT count(*) FROM public.strategies WHERE id = '{strategy_id}';",
    )
    if exists == "0":
        _must_succeed(
            fresh_initdb_container,
            f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Permissions');",
        )
        _insert_event(
            fresh_initdb_container,
            _event_values(strategy_id, event_id, correlation_id, state="PENDING", restart_succeeded="NULL", registered="NULL", marker="NULL"),
        )

    denied = _tcp_psql_script(
        fresh_initdb_container,
        f"SET ROLE strategy_user; {sql};",
    )
    assert denied.returncode != 0, f"strategy_user unexpectedly performed {operation}"
    assert "permission denied" in (denied.stdout + denied.stderr).lower()


def _close_process(process: subprocess.Popen[str]) -> tuple[str, str]:
    stdout, stderr = process.communicate(timeout=10)
    return stdout, stderr


def test_snapshot_finalizer_serializes_against_terminal_kill_latch_writer(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-lock-race"
    event_id, correlation_id = _unique_ids(70)
    _must_succeed(
        fresh_initdb_container,
        f"""
        INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Lock race');
        INSERT INTO public.strategy_terminal_kill_latch (
          strategy_id, state, reason, source
        ) VALUES ('{strategy_id}', 'NOT_KILLED', 'initial', 'test');
        """,
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(strategy_id, event_id, correlation_id),
    )

    holder = subprocess.Popen(
        [
            "docker",
            "exec",
            "-i",
            fresh_initdb_container,
            "psql",
            "-At",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "nt_trading_ops",
            "-d",
            "nt_trading",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    waiter: subprocess.Popen[str] | None = None
    try:
        assert holder.stdin is not None
        assert holder.stdout is not None
        holder.stdin.write(
            f"""
            BEGIN;
            SELECT id FROM public.strategies WHERE id = '{strategy_id}' FOR UPDATE;
            UPDATE public.strategy_terminal_kill_latch
               SET state = 'KILLED', reason = 'race winner', version = version + 1
             WHERE strategy_id = '{strategy_id}';
            \\echo LOCK_ACQUIRED
            """
        )
        holder.stdin.flush()
        deadline = time.monotonic() + 5
        holder_output = ""
        with selectors.DefaultSelector() as selector:
            selector.register(holder.stdout, selectors.EVENT_READ)
            while "LOCK_ACQUIRED\n" not in holder_output:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    pytest.fail(
                        "terminal-latch writer did not acquire the parent strategy lock"
                    )
                if not selector.select(timeout=remaining):
                    pytest.fail(
                        "terminal-latch writer did not acquire the parent strategy lock"
                    )
                chunk = os.read(holder.stdout.fileno(), 4096).decode()
                if not chunk:
                    pytest.fail(
                        "terminal-latch writer exited before acquiring the parent strategy lock"
                    )
                holder_output += chunk

        waiter = subprocess.Popen(
            _tcp_psql_command(fresh_initdb_container),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert waiter.stdin is not None
        waiter.stdin.write(
            f"""
            SET ROLE strategy_user;
            SET lock_timeout = '5s';
            INSERT INTO public.equity_snapshots (
              strategy_id, ts, ts_ns, equity, open_pnl, open_positions
            ) VALUES ('{strategy_id}', 0, 701, 1300, 0, 0);
            """
        )
        waiter.stdin.close()
        waiter.stdin = None

        blocked = False
        block_deadline = time.monotonic() + 5
        while time.monotonic() < block_deadline:
            waiting = _must_succeed(
                fresh_initdb_container,
                "SELECT count(*) FROM pg_catalog.pg_stat_activity "
                "WHERE wait_event_type = 'Lock' AND query LIKE "
                f"'%{strategy_id}%';",
            )
            if int(waiting) >= 1:
                blocked = True
                break
            time.sleep(0.05)
        assert blocked, "snapshot finalizer did not wait on the shared parent-row lock"
        assert waiter.poll() is None

        holder.stdin.write("COMMIT;\n")
        holder.stdin.close()
        holder.stdin = None
        holder_stdout, holder_stderr = _close_process(holder)
        assert holder.returncode == 0, holder_stdout + holder_stderr
        waiter_stdout, waiter_stderr = _close_process(waiter)
        assert waiter.returncode == 0, waiter_stdout + waiter_stderr
    finally:
        if holder.poll() is None and holder.stdin is not None:
            holder.stdin.write("ROLLBACK;\n")
            holder.stdin.close()
            holder.stdin = None
        for process in (waiter, holder):
            if process is not None and process.poll() is None:
                try:
                    process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.communicate(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate(timeout=5)

    assert _event_row(fresh_initdb_container, event_id).startswith("ESTABLISHED|")
    latch = _must_succeed(
        fresh_initdb_container,
        "SELECT state || '|' || version::TEXT FROM public.strategy_terminal_kill_latch "
        f"WHERE strategy_id = '{strategy_id}';",
    )
    assert latch == "KILLED|2"


def test_snapshot_and_baseline_establishment_are_one_transaction(
    fresh_initdb_container: str,
) -> None:
    strategy_id = "lifecycle-atomicity"
    event_id, correlation_id = _unique_ids(80)
    _must_succeed(
        fresh_initdb_container,
        f"INSERT INTO public.strategies (id, display_name) VALUES ('{strategy_id}', 'Atomicity');",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(strategy_id, event_id, correlation_id),
    )
    _must_succeed(
        fresh_initdb_container,
        """
        CREATE FUNCTION public.zz_test_reject_snapshot_after_finalizer()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'forced downstream snapshot failure';
        END;
        $$;
        CREATE TRIGGER zz_test_reject_snapshot_after_finalizer
        AFTER INSERT ON public.equity_snapshots
        FOR EACH ROW EXECUTE FUNCTION public.zz_test_reject_snapshot_after_finalizer();
        """,
    )
    try:
        failed = _insert_snapshot(fresh_initdb_container, strategy_id, "1400", 801)
        assert failed.returncode != 0
        assert "forced downstream snapshot failure" in (failed.stdout + failed.stderr)
    finally:
        _must_succeed(
            fresh_initdb_container,
            """
            DROP TRIGGER IF EXISTS zz_test_reject_snapshot_after_finalizer
              ON public.equity_snapshots;
            DROP FUNCTION IF EXISTS public.zz_test_reject_snapshot_after_finalizer();
            """,
        )

    snapshot_count = _must_succeed(
        fresh_initdb_container,
        "SELECT count(*) FROM public.equity_snapshots "
        f"WHERE strategy_id = '{strategy_id}' AND ts_ns = 801;",
    )
    assert snapshot_count == "0"
    assert _event_row(fresh_initdb_container, event_id).startswith("ACTUATED|none|none|")


def test_disposable_rollout_reaches_next_evaluation_and_notification(
    fresh_initdb_container: str,
) -> None:
    """Exercise the reviewed release path without using the live stack."""
    import auto_remediation
    import kill_switch_daemon

    strategy_id = "rollout-release-parity"
    event_id, correlation_id = _unique_ids(90)
    _must_succeed(
        fresh_initdb_container,
        "INSERT INTO public.strategies (id, display_name, equity_peak) "
        f"VALUES ('{strategy_id}', 'Rollout parity', 1200);",
    )
    _insert_event(
        fresh_initdb_container,
        _event_values(
            strategy_id,
            event_id,
            correlation_id,
            registered="NULL",
            marker="NULL",
        ),
    )
    assert _event_row(fresh_initdb_container, event_id).startswith(
        "ACTUATED|none|none|"
    )

    registration = _register_strategy(fresh_initdb_container, strategy_id)
    assert registration.returncode == 0, registration.stdout + registration.stderr
    assert _must_succeed(
        fresh_initdb_container,
        "SELECT state || '|' || (registered_at IS NOT NULL)::TEXT || '|' "
        "|| (registration_marker IS NOT NULL)::TEXT FROM "
        "public.strategy_restart_drawdown_events "
        f"WHERE id = '{event_id}';",
    ) == "ACTUATED|true|true"

    first = _insert_snapshot(fresh_initdb_container, strategy_id, "1000", 901)
    assert first.returncode == 0, first.stdout + first.stderr
    assert _event_row(fresh_initdb_container, event_id).startswith(
        "ESTABLISHED|"
    )
    second = _insert_snapshot(fresh_initdb_container, strategy_id, "850", 902)
    assert second.returncode == 0, second.stdout + second.stderr
    persisted = _must_succeed(
        fresh_initdb_container,
        "SELECT state || '|' || baseline_equity::TEXT || '|' "
        "|| first_snapshot_id::TEXT || '|' || restart_source FROM "
        "public.strategy_restart_drawdown_events "
        f"WHERE id = '{event_id}';",
    ).split("|")
    assert persisted[0] == "ESTABLISHED"
    assert persisted[1] == "1000.00000000"
    assert persisted[2].isdigit()
    assert persisted[3] == "auto_remediation"

    evidence = kill_switch_daemon.build_drawdown_evidence(
        strategy_id,
        {"equity": 850.0, "peak": 1200.0},
        {
            "event_id": event_id,
            "state": persisted[0],
            "source": persisted[3],
            "baseline_equity": float(persisted[1]),
        },
    )
    assert evidence["lifetime_high_water"]["drawdown"] == pytest.approx(-0.2916666667)
    assert evidence["container_restart"]["drawdown"] == pytest.approx(-0.15)

    notifications: list[str] = []
    auto_remediation.set_enabled(True)
    result = auto_remediation.evaluate_event(
        "KILL_SWITCH_TRIGGERED",
        {
            "strategy_id": strategy_id,
            "container": strategy_id,
            "drawdown_evidence": evidence,
        },
        notifications.append,
    )
    assert result == "notified"
    assert len(notifications) == 1
    assert strategy_id in notifications[0]
    assert "Review /pnl 1" in notifications[0]
