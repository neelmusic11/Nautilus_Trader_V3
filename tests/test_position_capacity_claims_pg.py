"""PostgreSQL behavior contract for Alembic 014 position-capacity claims.

The module deliberately uses the disposable fresh-initdb fixture.  It never
connects to a host or live database.  Legacy rows are inserted before Alembic
upgrade so the same database proves migration preservation and the new runtime
API.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
import json
import re
import time
from uuid import NAMESPACE_URL, uuid5

import pytest

from tests.test_initdb_replay import (
    _alembic_downgrade,
    _alembic_upgrade_head,
    _docker,
    _require_manager_image,
    fresh_initdb_container,  # noqa: F401
)


POOL = "binance:demo:capacity_primary:usdt_futures"
SECOND_NAMESPACE_POOL = "binance:demo:capacity_secondary:usdt_futures"
LIVE_POOL = "binance:live:capacity_primary:usdt_futures"
SPOT_POOL = "binance:demo:capacity_primary:spot"
LIFECYCLE_STATES = {
    "QUARANTINED",
    "RESERVED",
    "SUBMITTED",
    "PARTIAL",
    "OPEN",
    "EXIT_PENDING",
    "FLAT_RETAINED",
    "RELEASED",
}
CAPACITY_FUNCTIONS = {
    "advance_strategy_position_claim(text,uuid,text,text,numeric,numeric,text)",
    "attach_strategy_position_claim_submission(text,uuid,text,text)",
    "quarantine_strategy_position_claim(text,uuid,text)",
    "read_strategy_position_claims(text,text)",
    "reserve_strategy_position_claim(text,uuid,text,text,text,text)",
}
CAPACITY_EVENT_RESERVE = "reserve"
CAPACITY_EVENT_ATTACH = "attach_submission"
CAPACITY_EVENT_ADVANCE = "advance"
CAPACITY_EVENT_QUARANTINE = "quarantine"
CAPACITY_EVENT_RETIRE = "retire_flat_retained"
ALLOWED_TRANSITIONS = {
    ("QUARANTINED", "OPEN"),
    ("QUARANTINED", "FLAT_RETAINED"),
    ("QUARANTINED", "RELEASED"),
    ("RESERVED", "SUBMITTED"),
    ("RESERVED", "QUARANTINED"),
    ("RESERVED", "RELEASED"),
    ("SUBMITTED", "PARTIAL"),
    ("SUBMITTED", "OPEN"),
    ("SUBMITTED", "QUARANTINED"),
    ("SUBMITTED", "RELEASED"),
    ("PARTIAL", "OPEN"),
    ("PARTIAL", "EXIT_PENDING"),
    ("PARTIAL", "QUARANTINED"),
    ("OPEN", "EXIT_PENDING"),
    ("OPEN", "QUARANTINED"),
    ("EXIT_PENDING", "OPEN"),
    ("EXIT_PENDING", "FLAT_RETAINED"),
    ("EXIT_PENDING", "QUARANTINED"),
    ("FLAT_RETAINED", "RELEASED"),
    ("FLAT_RETAINED", "QUARANTINED"),
}
FORBIDDEN_TRANSITIONS = sorted(
    (current, target)
    for current in LIFECYCLE_STATES
    for target in LIFECYCLE_STATES
    if current != target and (current, target) not in ALLOWED_TRANSITIONS
)


@dataclass(frozen=True)
class Reservation:
    decision: str
    claim_id: str
    lifecycle_state: str
    reason: str


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _sql(
    name: str,
    statement: str,
    *,
    timeout: int = 30,
    application_name: str | None = None,
):
    exec_args = ["exec"]
    if application_name is not None:
        exec_args.extend(("-e", f"PGAPPNAME={application_name}"))
    exec_args.extend((name,))
    return _docker(
        *exec_args,
        "psql",
        "-X",
        "-q",
        "-v",
        "ON_ERROR_STOP=1",
        "-P",
        "null=__NULL__",
        "-U",
        "nt_trading_ops",
        "-d",
        "nt_trading",
        "-At",
        "-F",
        "\t",
        "-c",
        statement,
        timeout=timeout,
    )


def _rows(name: str, statement: str) -> list[tuple[str, ...]]:
    result = _sql(name, statement)
    assert result.returncode == 0, result.stdout + result.stderr
    return [
        tuple(line.split("\t"))
        for line in result.stdout.splitlines()
        if line.strip()
    ]


def _scalar(name: str, statement: str) -> str:
    rows = _rows(name, statement)
    assert len(rows) == 1 and len(rows[0]) == 1, rows
    return rows[0][0]


def _error_text(result) -> str:
    return (result.stdout + result.stderr).lower()


def _assert_semantic_error(result, *expected_terms: str) -> None:
    assert result.returncode != 0
    error = _error_text(result)
    missing_harness_object = re.search(
        r"\b(?:function|procedure|relation|schema|column|type)\b[^\n]*"
        r"\bdoes not exist\b",
        error,
    )
    assert not missing_harness_object, error
    assert any(term in error for term in expected_terms), error


@pytest.mark.parametrize(
    "error",
    (
        'ERROR: function public.reserve_strategy_position_claim() does not exist',
        'ERROR: relation "strategy_instrument_claims" does not exist',
        'ERROR: schema "public" does not exist',
    ),
)
def test_semantic_error_guard_rejects_missing_harness_objects(error: str) -> None:
    result = type("Result", (), {"returncode": 1, "stdout": "", "stderr": error})()
    with pytest.raises(AssertionError):
        _assert_semantic_error(result, "strategy")


def test_semantic_error_guard_accepts_natural_missing_strategy_error() -> None:
    result = type(
        "Result",
        (),
        {
            "returncode": 1,
            "stdout": "",
            "stderr": "ERROR: strategy capacity-missing does not exist",
        },
    )()
    _assert_semantic_error(result, "strategy")


def _is_conflict(reservation: Reservation) -> bool:
    return "conflict" in f"{reservation.decision} {reservation.reason}".lower()


def _reserve_sql(
    strategy_id: str,
    request_id: str,
    pool_key: str | None,
    instrument_id: str,
    position_side: str,
    *,
    source: str = "strategy_entry",
) -> str:
    pool = "NULL" if pool_key is None else _literal(pool_key)
    call = (
        "SELECT decision, claim_id::text, lifecycle_state, "
        "COALESCE(reason, '') "
        "FROM public.reserve_strategy_position_claim("
        f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, {pool}, "
        f"{_literal(instrument_id)}, {_literal(position_side)}, {_literal(source)})"
    )
    return call


def _reserve(
    name: str,
    strategy_id: str,
    request_id: str,
    pool_key: str | None,
    instrument_id: str,
    position_side: str,
    *,
    source: str = "strategy_entry",
    application_name: str | None = None,
) -> Reservation:
    result = _sql(
        name,
        _reserve_sql(
            strategy_id,
            request_id,
            pool_key,
            instrument_id,
            position_side,
            source=source,
        ),
        timeout=45,
        application_name=application_name,
    )
    return _reservation_from_result(result)


def _reservation_from_result(result) -> Reservation:
    assert result.returncode == 0, result.stdout + result.stderr
    rows = [line for line in result.stdout.splitlines() if "\t" in line]
    assert len(rows) == 1, result.stdout
    decision, claim_id, state, reason = rows[0].split("\t")
    return Reservation(decision, claim_id, state, reason)


def _wait_for_advisory_locks(
    name: str,
    application_name: str,
    *,
    granted: int,
    waiting: int,
) -> None:
    deadline = time.monotonic() + 8
    last: list[tuple[str, ...]] = []
    while time.monotonic() < deadline:
        last = _rows(
            name,
            "SELECT count(*) FILTER (WHERE lock.granted)::text, "
            "count(*) FILTER (WHERE NOT lock.granted)::text "
            "FROM pg_catalog.pg_stat_activity AS activity "
            "JOIN pg_catalog.pg_locks AS lock ON lock.pid=activity.pid "
            f"WHERE activity.application_name={_literal(application_name)} "
            "AND lock.locktype='advisory'",
        )
        if last == [(str(granted), str(waiting))]:
            return
        time.sleep(0.05)
    raise AssertionError(
        f"{application_name} advisory lock state never became "
        f"granted={granted}, waiting={waiting}; last={last}"
    )


def _wait_for_relation_lock(
    name: str,
    relation: str,
    mode: str,
    *,
    granted: bool,
) -> None:
    deadline = time.monotonic() + 8
    last = "0"
    while time.monotonic() < deadline:
        last = _scalar(
            name,
            "SELECT count(*)::text FROM pg_catalog.pg_locks AS lock "
            f"WHERE lock.relation={_literal(relation)}::regclass "
            f"AND lock.mode={_literal(mode)} "
            f"AND lock.granted IS {'TRUE' if granted else 'FALSE'}",
        )
        if int(last) >= 1:
            return
        time.sleep(0.05)
    raise AssertionError(
        f"{relation} never had a {mode} lock with granted={granted}; last={last}"
    )


def _terminate_application(name: str, application_name: str) -> None:
    result = _sql(
        name,
        "SELECT pg_catalog.pg_terminate_backend(pid) "
        "FROM pg_catalog.pg_stat_activity "
        f"WHERE application_name={_literal(application_name)} "
        "AND pid <> pg_catalog.pg_backend_pid()",
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _assert_pool_instrument_sha256_lock(function: str) -> None:
    compact = re.sub(r"\s+", " ", function.lower())
    compact = re.sub(r"\s*([(),])\s*", r"\1", compact)
    assert "pg_advisory_xact_lock" in compact
    assert re.search(
        r"pool_key[\s\S]{0,300}(?:chr\(31\)|\\x1f|\\037|\x1f)"
        r"[\s\S]{0,300}instrument_id",
        compact,
    ), compact
    assert "digest(" in compact and "sha256" in compact
    assert re.search(r"substr(?:ing)?\(", compact) and ",1,16)" in compact
    assert "bit(64)" in compact and "bigint" in compact


def _attach(
    name: str,
    strategy_id: str,
    request_id: str,
    client_order_id: str,
    venue_order_id: str,
    *,
    role: str | None = None,
) -> str:
    prefix = f"SET ROLE {role}; " if role else ""
    return _scalar(
        name,
        prefix
        + "SELECT public.attach_strategy_position_claim_submission("
        f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, "
        f"{_literal(client_order_id)}, {_literal(venue_order_id)})::text",
    )


def _advance(
    name: str,
    strategy_id: str,
    request_id: str,
    expected_state: str,
    next_state: str,
    cumulative_filled_qty: str,
    remaining_qty: str,
    reason: str,
    *,
    role: str | None = None,
) -> str:
    prefix = f"SET ROLE {role}; " if role else ""
    return _scalar(
        name,
        prefix
        + "SELECT public.advance_strategy_position_claim("
        f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, "
        f"{_literal(expected_state)}, {_literal(next_state)}, "
        f"{_literal(cumulative_filled_qty)}::numeric, "
        f"{_literal(remaining_qty)}::numeric, {_literal(reason)})::text",
    )


def _quarantine(
    name: str,
    strategy_id: str,
    request_id: str,
    reason: str = "test reconciliation quarantine",
) -> str:
    return _scalar(
        name,
        "SELECT public.quarantine_strategy_position_claim("
        f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, "
        f"{_literal(reason)})::text",
    )


def _read_claims(name: str, strategy_id: str, pool_key: str, *, role: str | None = None):
    prefix = f"SET ROLE {role}; " if role else ""
    rows = _rows(
        name,
        prefix
        + "SELECT pg_catalog.row_to_json(claim)::text "
        "FROM public.read_strategy_position_claims("
        f"{_literal(strategy_id)}, {_literal(pool_key)}) AS claim",
    )
    return [json.loads(row[0]) for row in rows]


def _capacity_events(name: str, request_id: str) -> list[dict[str, object]]:
    rows = _rows(
        name,
        "SELECT type, COALESCE(strategy_id, ''), COALESCE(instrument_id, ''), "
        "payload::text FROM public.events "
        "WHERE category='position_capacity' "
        f"AND payload->>'request_id'={_literal(request_id)} ORDER BY id",
    )
    return [
        {
            "type": event_type,
            "strategy_id": strategy_id,
            "instrument_id": instrument_id,
            "payload": json.loads(payload),
        }
        for event_type, strategy_id, instrument_id, payload in rows
    ]


def _assert_capacity_event(
    event: dict[str, object],
    *,
    event_type: str,
    strategy_id: str,
    instrument_id: str,
    payload: dict[str, str],
) -> None:
    assert event["type"] == event_type
    assert event["strategy_id"] == strategy_id
    assert event["instrument_id"] == instrument_id
    actual_payload = event["payload"]
    assert isinstance(actual_payload, dict)
    assert {key: actual_payload.get(key) for key in payload} == payload


def test_capacity_event_assertion_accepts_additional_payload_metadata() -> None:
    _assert_capacity_event(
        {
            "type": CAPACITY_EVENT_RESERVE,
            "strategy_id": "capacity-a",
            "instrument_id": "BTCUSDT-PERP.BINANCE",
            "payload": {
                "request_id": "request-1",
                "trace_id": "harmless-extension",
            },
        },
        event_type=CAPACITY_EVENT_RESERVE,
        strategy_id="capacity-a",
        instrument_id="BTCUSDT-PERP.BINANCE",
        payload={"request_id": "request-1"},
    )


def _request_id(label: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"position-capacity-transition:{label}"))


def _build_lifecycle_state(
    name: str,
    state: str,
    *,
    label: str,
) -> tuple[str, str, str]:
    strategy_id = "capacity-c"
    request_id = _request_id(label)
    instrument_id = f"TRANSITION-{label.upper()}.BINANCE"
    _reserve(name, strategy_id, request_id, POOL, instrument_id, "LONG")
    if state == "RESERVED":
        return strategy_id, request_id, instrument_id
    if state == "QUARANTINED":
        assert _quarantine(name, strategy_id, request_id) == "QUARANTINED"
        return strategy_id, request_id, instrument_id
    if state == "RELEASED":
        assert _advance(
            name, strategy_id, request_id, "RESERVED", "RELEASED", "0", "0",
            "state fixture release",
        ) == "RELEASED"
        return strategy_id, request_id, instrument_id

    assert _attach(
        name,
        strategy_id,
        request_id,
        f"client-{label}",
        f"venue-{label}",
    ) == "SUBMITTED"
    if state == "SUBMITTED":
        return strategy_id, request_id, instrument_id
    if state == "PARTIAL":
        assert _advance(
            name, strategy_id, request_id, "SUBMITTED", "PARTIAL", "0.5", "0.5",
            "state fixture partial",
        ) == "PARTIAL"
        return strategy_id, request_id, instrument_id

    assert _advance(
        name, strategy_id, request_id, "SUBMITTED", "OPEN", "1", "1",
        "state fixture open",
    ) == "OPEN"
    if state == "OPEN":
        return strategy_id, request_id, instrument_id
    assert _advance(
        name, strategy_id, request_id, "OPEN", "EXIT_PENDING", "1", "1",
        "state fixture exit",
    ) == "EXIT_PENDING"
    if state == "EXIT_PENDING":
        return strategy_id, request_id, instrument_id
    assert state == "FLAT_RETAINED"
    assert _advance(
        name, strategy_id, request_id, "EXIT_PENDING", "FLAT_RETAINED", "1", "0",
        "state fixture flat",
    ) == "FLAT_RETAINED"
    return strategy_id, request_id, instrument_id


def _transition_quantities(name: str, request_id: str, target: str) -> tuple[str, str]:
    current_filled, current_remaining = _rows(
        name,
        "SELECT cumulative_filled_qty::text, remaining_qty::text "
        "FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    )[0]
    if target == "PARTIAL":
        return "0.5", "0.5"
    if target in {"OPEN", "EXIT_PENDING"}:
        return str(max(Decimal(current_filled), Decimal("1"))), "1"
    if target in {"FLAT_RETAINED", "RELEASED"}:
        return current_filled, "0"
    return current_filled, current_remaining


@pytest.fixture(scope="module")
def capacity_pg(fresh_initdb_container: str) -> str:  # noqa: F811
    """Seed legacy data, then upgrade only the disposable fixture to head."""
    name = fresh_initdb_container
    _require_manager_image()
    seeded = _sql(
        name,
        """
        INSERT INTO public.strategies (id, display_name, status)
        VALUES
          ('capacity-a', 'Capacity A', 'offline'),
          ('capacity-b', 'Capacity B', 'offline'),
          ('capacity-c', 'Capacity C', 'offline'),
          ('legacy-futures', 'Legacy Futures', 'offline'),
          ('legacy-spot', 'Legacy Spot', 'offline'),
          ('legacy-history', 'Legacy History', 'offline')
        ON CONFLICT (id) DO NOTHING;

        INSERT INTO public.strategy_instrument_claims
          (strategy_id, instrument_id, account_type, venue, source, active, updated_at, note)
        VALUES
          ('legacy-futures', 'LEGACYUSDT-PERP.BINANCE', 'futures', 'BINANCE',
           'operator-import', TRUE, '2026-10-20 01:02:03+00', 'keep futures note'),
          ('legacy-spot', 'LEGACYUSDT.BINANCE', 'spot', 'BINANCE',
           'operator-import', TRUE, '2026-10-20 02:03:04+00', 'keep spot note'),
          ('legacy-history', 'OLDUSDT-PERP.BINANCE', 'futures', 'BINANCE',
           'historic-import', FALSE, '2026-10-19 03:04:05+00', 'keep inactive history');
        """,
    )
    assert seeded.returncode == 0, seeded.stdout + seeded.stderr
    upgraded = _alembic_upgrade_head(name)
    assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
    return name


def test_upgrade_reaches_014_and_preserves_and_quarantines_legacy_rows(
    capacity_pg: str,
) -> None:
    assert _scalar(capacity_pg, "SELECT version_num FROM public.alembic_version") == (
        "014_position_capacity_claims"
    )
    rows = _rows(
        capacity_pg,
        """
        SELECT strategy_id, instrument_id, account_type, venue, source,
               active::text, to_char(updated_at AT TIME ZONE 'UTC',
                                     'YYYY-MM-DD HH24:MI:SS'),
               note, position_side, lifecycle_state,
               (claim_id IS NOT NULL)::text, (request_id IS NOT NULL)::text
          FROM public.strategy_instrument_claims
         WHERE strategy_id LIKE 'legacy-%'
         ORDER BY strategy_id
        """,
    )
    assert rows == [
        (
            "legacy-futures", "LEGACYUSDT-PERP.BINANCE", "futures", "BINANCE",
            "operator-import", "true", "2026-10-20 01:02:03",
            "keep futures note", "BOTH", "QUARANTINED", "true", "true",
        ),
        (
            "legacy-history", "OLDUSDT-PERP.BINANCE", "futures", "BINANCE",
            "historic-import", "false", "2026-10-19 03:04:05",
            "keep inactive history", "BOTH", "RELEASED", "true", "true",
        ),
        (
            "legacy-spot", "LEGACYUSDT.BINANCE", "spot", "BINANCE",
            "operator-import", "true", "2026-10-20 02:03:04",
            "keep spot note", "SPOT", "QUARANTINED", "true", "true",
        ),
    ]

    # Exact legacy reader projection remains available during the rolling deploy.
    assert len(
        _rows(
            capacity_pg,
            """
            SELECT strategy_id, instrument_id, account_type, venue,
                   source, active::text, updated_at::text, note
              FROM public.strategy_instrument_claims
             WHERE strategy_id LIKE 'legacy-%'
            """,
        )
    ) == 3


def test_upgraded_catalog_has_exact_types_nullability_uniqueness_and_checks(
    capacity_pg: str,
) -> None:
    columns = _rows(
        capacity_pg,
        """
        SELECT column_name, data_type, udt_name, is_nullable,
               COALESCE(numeric_precision::text, ''),
               COALESCE(numeric_scale::text, '')
          FROM information_schema.columns
         WHERE table_schema='public'
           AND table_name='strategy_instrument_claims'
           AND column_name IN (
             'claim_id', 'request_id', 'pool_key', 'position_side',
             'venue_position_id', 'client_order_id', 'venue_order_id',
             'cumulative_filled_qty', 'remaining_qty', 'lifecycle_state',
             'created_at', 'updated_at', 'terminal_at'
           )
         ORDER BY column_name
        """,
    )
    actual = {row[0]: row[1:] for row in columns}
    assert actual == {
        "claim_id": ("uuid", "uuid", "NO", "", ""),
        "client_order_id": ("text", "text", "YES", "", ""),
        "created_at": (
            "timestamp with time zone", "timestamptz", "NO", "", "",
        ),
        "cumulative_filled_qty": ("numeric", "numeric", "NO", "38", "18"),
        "lifecycle_state": ("text", "text", "NO", "", ""),
        "pool_key": ("text", "text", "NO", "", ""),
        "position_side": ("text", "text", "NO", "", ""),
        "remaining_qty": ("numeric", "numeric", "NO", "38", "18"),
        "request_id": ("uuid", "uuid", "NO", "", ""),
        "terminal_at": (
            "timestamp with time zone", "timestamptz", "YES", "", "",
        ),
        "updated_at": (
            "timestamp with time zone", "timestamptz", "NO", "", "",
        ),
        "venue_order_id": ("text", "text", "YES", "", ""),
        "venue_position_id": ("text", "text", "YES", "", ""),
    }

    unique_keys = set(
        _rows(
            capacity_pg,
            """
            SELECT index_row.indisprimary::text,
                   string_agg(attribute.attname, ',' ORDER BY key.ordinality)
              FROM pg_catalog.pg_index AS index_row
              CROSS JOIN LATERAL unnest(index_row.indkey)
                WITH ORDINALITY AS key(attnum, ordinality)
              JOIN pg_catalog.pg_attribute AS attribute
                ON attribute.attrelid=index_row.indrelid
               AND attribute.attnum=key.attnum
             WHERE index_row.indrelid=
                   'public.strategy_instrument_claims'::regclass
               AND index_row.indisunique
             GROUP BY index_row.indexrelid, index_row.indisprimary
            """,
        )
    )
    assert ("true", "claim_id") in unique_keys
    assert (
        ("false", "request_id") in unique_keys
        or ("false", "strategy_id,request_id") in unique_keys
    )

    check_definitions = [
        row[0]
        for row in _rows(
            capacity_pg,
            """
            SELECT pg_catalog.pg_get_constraintdef(constraint_row.oid)
              FROM pg_catalog.pg_constraint AS constraint_row
             WHERE constraint_row.conrelid=
                   'public.strategy_instrument_claims'::regclass
               AND constraint_row.contype='c'
            """,
        )
    ]
    side_check = next(
        definition for definition in check_definitions if "position_side" in definition
    )
    lifecycle_check = next(
        definition
        for definition in check_definitions
        if "lifecycle_state" in definition and "active" not in definition
    )
    active_check = next(
        definition
        for definition in check_definitions
        if "lifecycle_state" in definition and "active" in definition
    )
    terminal_quantity_check = next(
        definition
        for definition in check_definitions
        if "remaining_qty" in definition and "FLAT_RETAINED" in definition
    )
    assert set(re.findall(r"'([A-Z]+)'", side_check)) == {
        "LONG", "SHORT", "BOTH", "SPOT",
    }
    assert set(re.findall(r"'([A-Z_]+)'", lifecycle_check)) == LIFECYCLE_STATES
    assert set(re.findall(r"'([A-Z_]+)'", active_check)) == {"RELEASED"}
    assert "active" in active_check and "<>" in active_check
    assert set(re.findall(r"'([A-Z_]+)'", terminal_quantity_check)) == {
        "FLAT_RETAINED", "RELEASED",
    }
    assert "remaining_qty" in terminal_quantity_check


@pytest.mark.parametrize("pool_key", (None, "", "binance:demo:default:usdt_futures"))
def test_reserve_rejects_missing_or_default_account_namespace(
    capacity_pg: str,
    pool_key: str | None,
) -> None:
    result = _sql(
        capacity_pg,
        _reserve_sql(
            "capacity-a",
            "10000000-0000-0000-0000-000000000001",
            pool_key,
            "MISSINGNSUSDT-PERP.BINANCE",
            "LONG",
        ),
    )
    _assert_semantic_error(result, "namespace", "pool")


@pytest.mark.parametrize(
    "pool_key",
    (
        "binance:paper:capacity_primary:usdt_futures",
        "binance:demo:ab:usdt_futures",
        "binance:demo:UPPER:usdt_futures",
        "binance:demo:capacity_primary:margin",
        "demo:capacity_primary:usdt_futures",
    ),
)
def test_reserve_rejects_invalid_pool_keys(capacity_pg: str, pool_key: str) -> None:
    result = _sql(
        capacity_pg,
        _reserve_sql(
            "capacity-a",
            "10000000-0000-0000-0000-000000000002",
            pool_key,
            "INVALIDPOOLUSDT-PERP.BINANCE",
            "LONG",
        ),
    )
    _assert_semantic_error(result, "pool")


def test_reserve_requires_an_existing_strategy(capacity_pg: str) -> None:
    result = _sql(
        capacity_pg,
        _reserve_sql(
            "does-not-exist",
            "10000000-0000-0000-0000-000000000003",
            POOL,
            "UNKNOWNOWNERUSDT-PERP.BINANCE",
            "LONG",
        ),
    )
    _assert_semantic_error(result, "strategy")


def test_same_pool_and_side_conflicts_across_strategies(capacity_pg: str) -> None:
    first = _reserve(
        capacity_pg,
        "capacity-a",
        "20000000-0000-0000-0000-000000000001",
        POOL,
        "SAMEPOOLUSDT-PERP.BINANCE",
        "LONG",
    )
    second = _reserve(
        capacity_pg,
        "capacity-b",
        "20000000-0000-0000-0000-000000000002",
        POOL,
        "SAMEPOOLUSDT-PERP.BINANCE",
        "LONG",
    )
    assert first.lifecycle_state == "RESERVED"
    assert first.claim_id
    assert _is_conflict(second)
    assert _scalar(
        capacity_pg,
        "SELECT count(*) FROM public.strategy_instrument_claims "
        "WHERE instrument_id='SAMEPOOLUSDT-PERP.BINANCE'",
    ) == "1"


def test_conflict_lookup_uses_active_partial_index_despite_released_history(
    capacity_pg: str,
) -> None:
    instrument_id = "INDEXEDCONFLICTUSDT-PERP.BINANCE"
    inserted = _sql(
        capacity_pg,
        """
        INSERT INTO public.strategy_instrument_claims (
            claim_id, request_id, strategy_id, instrument_id, pool_key,
            account_type, venue, position_side, source, active,
            cumulative_filled_qty, remaining_qty, lifecycle_state,
            created_at, updated_at, terminal_at, lifecycle_reason
        )
        SELECT gen_random_uuid(), gen_random_uuid(), 'capacity-a',
               'INDEXEDCONFLICTUSDT-PERP.BINANCE',
               'binance:demo:capacity_primary:usdt_futures',
               'futures', 'BINANCE', 'LONG', 'index-plan-history', FALSE,
               1, 0, 'RELEASED',
               clock_timestamp() - (series || ' seconds')::interval,
               clock_timestamp(), clock_timestamp(), 'released history'
          FROM generate_series(1, 2000) AS series
        """,
    )
    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    _reserve(
        capacity_pg,
        "capacity-a",
        "20500000-0000-0000-0000-000000000001",
        POOL,
        instrument_id,
        "LONG",
    )
    plan = "\n".join(
        row[0]
        for row in _rows(
            capacity_pg,
            "BEGIN; SET LOCAL enable_seqscan=off; "
            "EXPLAIN (COSTS OFF) "
            "SELECT c.* FROM public.strategy_instrument_claims AS c "
            "WHERE c.active IS TRUE "
            f"AND c.instrument_id={_literal(instrument_id)} "
            f"AND (c.pool_key={_literal(POOL)} "
            "OR c.pool_key LIKE 'binance:legacy:%') "
            "ORDER BY c.created_at, c.claim_id LIMIT 1 FOR UPDATE; ROLLBACK",
        )
    )
    assert "idx_strategy_instrument_claims_active_instrument" in plan, plan


def test_opposite_futures_side_still_conflicts_across_strategies(
    capacity_pg: str,
) -> None:
    first = _reserve(
        capacity_pg,
        "capacity-a",
        "21000000-0000-0000-0000-000000000001",
        POOL,
        "OPPOSITEUSDT-PERP.BINANCE",
        "LONG",
    )
    opposite = _reserve(
        capacity_pg,
        "capacity-b",
        "21000000-0000-0000-0000-000000000002",
        POOL,
        "OPPOSITEUSDT-PERP.BINANCE",
        "SHORT",
    )
    assert first.lifecycle_state == "RESERVED"
    assert _is_conflict(opposite)
    assert _scalar(
        capacity_pg,
        "SELECT count(*) FROM public.strategy_instrument_claims "
        "WHERE instrument_id='OPPOSITEUSDT-PERP.BINANCE'",
    ) == "1"


def test_namespace_mode_and_account_type_are_distinct_ownership_pools(
    capacity_pg: str,
) -> None:
    reservations = (
        _reserve(
            capacity_pg,
            "capacity-a",
            "22000000-0000-0000-0000-000000000001",
            POOL,
            "SEPARATEUSDT.BINANCE",
            "LONG",
        ),
        _reserve(
            capacity_pg,
            "capacity-b",
            "22000000-0000-0000-0000-000000000002",
            SECOND_NAMESPACE_POOL,
            "SEPARATEUSDT.BINANCE",
            "SHORT",
        ),
        _reserve(
            capacity_pg,
            "capacity-c",
            "22000000-0000-0000-0000-000000000003",
            LIVE_POOL,
            "SEPARATEUSDT.BINANCE",
            "LONG",
        ),
        _reserve(
            capacity_pg,
            "capacity-b",
            "22000000-0000-0000-0000-000000000004",
            SPOT_POOL,
            "SEPARATEUSDT.BINANCE",
            "SPOT",
        ),
    )
    assert [reservation.lifecycle_state for reservation in reservations] == [
        "RESERVED",
        "RESERVED",
        "RESERVED",
        "RESERVED",
    ]
    assert len({reservation.claim_id for reservation in reservations}) == 4


def test_request_idempotency_returns_one_stable_claim_and_one_reserve_event(
    capacity_pg: str,
) -> None:
    request_id = "30000000-0000-0000-0000-000000000001"
    events_before = _capacity_events(capacity_pg, request_id)
    assert events_before == []
    first = _reserve(
        capacity_pg,
        "capacity-a",
        request_id,
        POOL,
        "IDEMPOTENTUSDT-PERP.BINANCE",
        "LONG",
    )
    events_after_first = _capacity_events(capacity_pg, request_id)
    assert len(events_after_first) == len(events_before) + 1
    retried = _reserve(
        capacity_pg,
        "capacity-a",
        request_id,
        POOL,
        "IDEMPOTENTUSDT-PERP.BINANCE",
        "LONG",
    )
    events_after_retry = _capacity_events(capacity_pg, request_id)
    assert events_after_retry == events_after_first
    assert first.claim_id == retried.claim_id
    assert retried.lifecycle_state == "RESERVED"
    assert _scalar(
        capacity_pg,
        f"SELECT count(*) FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == "1"
    _assert_capacity_event(
        events_after_first[len(events_before)],
        event_type=CAPACITY_EVENT_RESERVE,
        strategy_id="capacity-a",
        instrument_id="IDEMPOTENTUSDT-PERP.BINANCE",
        payload={
            "claim_id": first.claim_id,
            "request_id": request_id,
            "pool_key": POOL,
            "position_side": "LONG",
            "source": "strategy_entry",
            "lifecycle_state": "RESERVED",
        },
    )


def test_advance_cannot_bypass_submission_identity_attachment(
    capacity_pg: str,
) -> None:
    request_id = "30500000-0000-0000-0000-000000000001"
    _reserve(
        capacity_pg,
        "capacity-a",
        request_id,
        POOL,
        "ATTACHBOUNDARYUSDT-PERP.BINANCE",
        "LONG",
    )
    events_before = _capacity_events(capacity_pg, request_id)
    result = _sql(
        capacity_pg,
        "SELECT public.advance_strategy_position_claim("
        f"'capacity-a', {_literal(request_id)}::uuid, "
        "'RESERVED', 'SUBMITTED', 0::numeric, 0::numeric, "
        "'invalid submission bypass')",
    )
    _assert_semantic_error(result, "transition", "submission")
    assert _rows(
        capacity_pg,
        "SELECT lifecycle_state, client_order_id, venue_order_id "
        "FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == [("RESERVED", "__NULL__", "__NULL__")]
    assert _capacity_events(capacity_pg, request_id) == events_before


def test_attach_validates_and_persists_both_submission_identities(
    capacity_pg: str,
) -> None:
    request_id = "30500000-0000-0000-0000-000000000002"
    _reserve(
        capacity_pg,
        "capacity-a",
        request_id,
        POOL,
        "ATTACHIDENTITYUSDT-PERP.BINANCE",
        "LONG",
    )
    events_before = _capacity_events(capacity_pg, request_id)

    for client_order_id, venue_order_id in (
        ("NULL", "'venue-order-1'"),
        ("''", "'venue-order-1'"),
        ("'client-order-1'", "NULL"),
        ("'client-order-1'", "''"),
    ):
        result = _sql(
            capacity_pg,
            "SELECT public.attach_strategy_position_claim_submission("
            f"'capacity-a', {_literal(request_id)}::uuid, "
            f"{client_order_id}, {venue_order_id})",
        )
        _assert_semantic_error(result, "required", "order id")

    assert _rows(
        capacity_pg,
        "SELECT lifecycle_state, client_order_id, venue_order_id "
        "FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == [("RESERVED", "__NULL__", "__NULL__")]
    assert _capacity_events(capacity_pg, request_id) == events_before

    assert _attach(
        capacity_pg,
        "capacity-a",
        request_id,
        "client-order-1",
        "venue-order-1",
    ) == "SUBMITTED"
    assert _rows(
        capacity_pg,
        "SELECT lifecycle_state, client_order_id, venue_order_id "
        "FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == [("SUBMITTED", "client-order-1", "venue-order-1")]
    assert len(_capacity_events(capacity_pg, request_id)) == len(events_before) + 1


@pytest.mark.parametrize(
    "downstream_state",
    ("PARTIAL", "OPEN", "QUARANTINED", "RELEASED"),
)
def test_attach_exact_identity_retry_returns_current_downstream_state_without_event(
    capacity_pg: str,
    downstream_state: str,
) -> None:
    label = f"attach-retry-{downstream_state.lower()}"
    request_id = _request_id(label)
    client_order_id = f"client-{label}"
    venue_order_id = f"venue-{label}"
    _reserve(
        capacity_pg,
        "capacity-b",
        request_id,
        POOL,
        f"{label.upper()}.BINANCE",
        "LONG",
    )
    assert _attach(
        capacity_pg,
        "capacity-b",
        request_id,
        client_order_id,
        venue_order_id,
    ) == "SUBMITTED"
    if downstream_state == "PARTIAL":
        assert _advance(
            capacity_pg, "capacity-b", request_id, "SUBMITTED", "PARTIAL",
            "0.5", "0.5", "partial before retry",
        ) == downstream_state
    elif downstream_state == "OPEN":
        assert _advance(
            capacity_pg, "capacity-b", request_id, "SUBMITTED", "OPEN",
            "1", "1", "open before retry",
        ) == downstream_state
    elif downstream_state == "QUARANTINED":
        assert _quarantine(
            capacity_pg, "capacity-b", request_id, "retry reconciliation",
        ) == downstream_state
    else:
        assert _advance(
            capacity_pg, "capacity-b", request_id, "SUBMITTED", "RELEASED",
            "0", "0", "zero-fill release before retry",
        ) == downstream_state

    events_before = _capacity_events(capacity_pg, request_id)
    assert _attach(
        capacity_pg,
        "capacity-b",
        request_id,
        client_order_id,
        venue_order_id,
    ) == downstream_state
    assert _capacity_events(capacity_pg, request_id) == events_before

    mismatched = _sql(
        capacity_pg,
        "SELECT public.attach_strategy_position_claim_submission("
        f"'capacity-b', {_literal(request_id)}::uuid, "
        f"{_literal(client_order_id + '-different')}, "
        f"{_literal(venue_order_id)})",
    )
    _assert_semantic_error(mismatched, "immutable", "identity")
    assert _capacity_events(capacity_pg, request_id) == events_before
    assert _scalar(
        capacity_pg,
        "SELECT lifecycle_state FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == downstream_state


def test_submission_and_partial_fill_preserve_exact_numeric_quantities(
    capacity_pg: str,
) -> None:
    request_id = "31000000-0000-0000-0000-000000000001"
    reserved = _reserve(
        capacity_pg,
        "capacity-a",
        request_id,
        POOL,
        "EXACTQTYUSDT-PERP.BINANCE",
        "LONG",
    )
    assert reserved.lifecycle_state == "RESERVED"
    assert _attach(
        capacity_pg,
        "capacity-a",
        request_id,
        "capacity-client-1",
        "987654321",
    ) == "SUBMITTED"
    assert _advance(
        capacity_pg,
        "capacity-a",
        request_id,
        "SUBMITTED",
        "PARTIAL",
        "0.123456789012345678",
        "0.876543210987654322",
        "partial fill",
    ) == "PARTIAL"
    assert _rows(
        capacity_pg,
        f"""
        SELECT cumulative_filled_qty::text, remaining_qty::text,
               client_order_id, venue_order_id
          FROM public.strategy_instrument_claims
         WHERE request_id={_literal(request_id)}::uuid
        """,
    ) == [
        (
            str(Decimal("0.123456789012345678")),
            str(Decimal("0.876543210987654322")),
            "capacity-client-1",
            "987654321",
        )
    ]


def test_partial_same_state_multi_fill_is_monotonic_audited_and_idempotent(
    capacity_pg: str,
) -> None:
    request_id = "31500000-0000-0000-0000-000000000001"
    reserved = _reserve(
        capacity_pg, "capacity-a", request_id, POOL,
        "MULTIFILLUSDT-PERP.BINANCE", "LONG",
    )
    _attach(capacity_pg, "capacity-a", request_id, "multi-client", "multi-venue")
    _advance(
        capacity_pg, "capacity-a", request_id, "SUBMITTED", "PARTIAL",
        "0.25", "0.75", "first partial",
    )
    events_before = _capacity_events(capacity_pg, request_id)
    assert _advance(
        capacity_pg, "capacity-a", request_id, "PARTIAL", "PARTIAL",
        "0.60", "0.40", "second partial",
    ) == "PARTIAL"
    events_after_progress = _capacity_events(capacity_pg, request_id)
    assert len(events_after_progress) == len(events_before) + 1
    _assert_capacity_event(
        events_after_progress[-1],
        event_type=CAPACITY_EVENT_ADVANCE,
        strategy_id="capacity-a",
        instrument_id="MULTIFILLUSDT-PERP.BINANCE",
        payload={
            "claim_id": reserved.claim_id,
            "request_id": request_id,
            "from_state": "PARTIAL",
            "to_state": "PARTIAL",
            "cumulative_filled_qty": "0.60",
            "remaining_qty": "0.40",
            "reason": "second partial",
        },
    )
    assert _rows(
        capacity_pg,
        "SELECT cumulative_filled_qty::text, remaining_qty::text "
        "FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == [("0.600000000000000000", "0.400000000000000000")]

    assert _advance(
        capacity_pg, "capacity-a", request_id, "PARTIAL", "PARTIAL",
        "0.60", "0.40", "duplicate second partial",
    ) == "PARTIAL"
    assert _capacity_events(capacity_pg, request_id) == events_after_progress


def test_partial_progress_rejects_stale_decrease_and_inconsistent_quantities(
    capacity_pg: str,
) -> None:
    request_id = "31500000-0000-0000-0000-000000000002"
    _reserve(
        capacity_pg, "capacity-a", request_id, POOL,
        "STALEFILLUSDT-PERP.BINANCE", "LONG",
    )
    _attach(capacity_pg, "capacity-a", request_id, "stale-client", "stale-venue")
    _advance(
        capacity_pg, "capacity-a", request_id, "SUBMITTED", "PARTIAL",
        "0.50", "0.50", "current partial",
    )
    events_before = _capacity_events(capacity_pg, request_id)
    attempts = (
        ("PARTIAL", "PARTIAL", "0.40", "0.60", "stale partial"),
        ("PARTIAL", "PARTIAL", "0.60", "0.45", "inconsistent total"),
        ("PARTIAL", "OPEN", "0.40", "0.50", "stale open"),
    )
    for expected_state, next_state, filled, remaining, reason in attempts:
        result = _sql(
            capacity_pg,
            "SELECT public.advance_strategy_position_claim("
            f"'capacity-a', {_literal(request_id)}::uuid, "
            f"{_literal(expected_state)}, {_literal(next_state)}, "
            f"{_literal(filled)}::numeric, {_literal(remaining)}::numeric, "
            f"{_literal(reason)})",
        )
        _assert_semantic_error(result, "quantity", "decrease", "monotonic")

    assert _rows(
        capacity_pg,
        "SELECT lifecycle_state, cumulative_filled_qty::text, remaining_qty::text "
        "FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == [("PARTIAL", "0.500000000000000000", "0.500000000000000000")]
    assert _capacity_events(capacity_pg, request_id) == events_before


def test_exit_pending_partial_exit_progress_is_audited_monotonic_and_idempotent(
    capacity_pg: str,
) -> None:
    request_id = "31500000-0000-0000-0000-000000000003"
    reserved = _reserve(
        capacity_pg, "capacity-a", request_id, POOL,
        "PARTIALEXITUSDT-PERP.BINANCE", "LONG",
    )
    _attach(capacity_pg, "capacity-a", request_id, "exit-client", "exit-venue")
    _advance(
        capacity_pg, "capacity-a", request_id, "SUBMITTED", "OPEN",
        "1", "1", "entry open",
    )
    _advance(
        capacity_pg, "capacity-a", request_id, "OPEN", "EXIT_PENDING",
        "1", "1", "exit submitted",
    )
    events_before = _capacity_events(capacity_pg, request_id)
    assert _advance(
        capacity_pg, "capacity-a", request_id, "EXIT_PENDING", "EXIT_PENDING",
        "1", "0.40", "partial exit",
    ) == "EXIT_PENDING"
    events_after_progress = _capacity_events(capacity_pg, request_id)
    assert len(events_after_progress) == len(events_before) + 1
    _assert_capacity_event(
        events_after_progress[-1],
        event_type=CAPACITY_EVENT_ADVANCE,
        strategy_id="capacity-a",
        instrument_id="PARTIALEXITUSDT-PERP.BINANCE",
        payload={
            "claim_id": reserved.claim_id,
            "request_id": request_id,
            "from_state": "EXIT_PENDING",
            "to_state": "EXIT_PENDING",
            "cumulative_filled_qty": "1",
            "remaining_qty": "0.40",
            "reason": "partial exit",
        },
    )
    assert _advance(
        capacity_pg, "capacity-a", request_id, "EXIT_PENDING", "EXIT_PENDING",
        "1", "0.40", "duplicate partial exit",
    ) == "EXIT_PENDING"
    assert _capacity_events(capacity_pg, request_id) == events_after_progress

    for filled, remaining, reason in (
        ("1.10", "0.30", "exit changed entry fill"),
        ("1", "0.50", "stale exit remainder"),
    ):
        result = _sql(
            capacity_pg,
            "SELECT public.advance_strategy_position_claim("
            f"'capacity-a', {_literal(request_id)}::uuid, "
            "'EXIT_PENDING', 'EXIT_PENDING', "
            f"{_literal(filled)}::numeric, {_literal(remaining)}::numeric, "
            f"{_literal(reason)})",
        )
        _assert_semantic_error(result, "quantity", "exit", "monotonic")
    assert _capacity_events(capacity_pg, request_id) == events_after_progress


def test_terminal_states_require_zero_remaining_quantity(capacity_pg: str) -> None:
    strategy_id, request_id, _ = _build_lifecycle_state(
        capacity_pg,
        "EXIT_PENDING",
        label="terminal-remaining",
    )
    nonflat = _sql(
        capacity_pg,
        "SELECT public.advance_strategy_position_claim("
        f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, "
        "'EXIT_PENDING', 'FLAT_RETAINED', 1::numeric, 0.1::numeric, "
        "'not actually flat')",
    )
    _assert_semantic_error(nonflat, "remaining", "zero", "flat")
    assert _advance(
        capacity_pg, strategy_id, request_id, "EXIT_PENDING", "FLAT_RETAINED",
        "1", "0", "confirmed flat",
    ) == "FLAT_RETAINED"

    nonterminal = _sql(
        capacity_pg,
        "SELECT public.advance_strategy_position_claim("
        f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, "
        "'FLAT_RETAINED', 'RELEASED', 1::numeric, 0.1::numeric, "
        "'invalid retained release')",
    )
    _assert_semantic_error(nonterminal, "remaining", "zero", "released")
    assert _advance(
        capacity_pg, strategy_id, request_id, "FLAT_RETAINED", "RELEASED",
        "1", "0", "maintenance release",
    ) == "RELEASED"


@pytest.mark.parametrize(
    ("expected_state", "next_state"),
    (("NULL", "'RELEASED'"), ("'RESERVED'", "NULL")),
)
def test_advance_rejects_null_expected_and_next_states_explicitly(
    capacity_pg: str,
    expected_state: str,
    next_state: str,
) -> None:
    suffix = "expected" if expected_state == "NULL" else "next"
    request_id = _request_id(f"null-{suffix}-state")
    _reserve(
        capacity_pg,
        "capacity-b",
        request_id,
        POOL,
        f"NULL-{suffix.upper()}-STATE.BINANCE",
        "LONG",
    )
    events_before = _capacity_events(capacity_pg, request_id)
    result = _sql(
        capacity_pg,
        "SELECT public.advance_strategy_position_claim("
        f"'capacity-b', {_literal(request_id)}::uuid, "
        f"{expected_state}, {next_state}, 0::numeric, 0::numeric, "
        "'null state must reject')",
    )
    _assert_semantic_error(result, "state", "required")
    assert _scalar(
        capacity_pg,
        "SELECT lifecycle_state FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == "RESERVED"
    assert _capacity_events(capacity_pg, request_id) == events_before


@pytest.mark.parametrize(
    ("current_state", "target_state"),
    sorted(ALLOWED_TRANSITIONS),
    ids=lambda state: state.lower(),
)
def test_every_declared_lifecycle_transition_is_accepted(
    capacity_pg: str,
    current_state: str,
    target_state: str,
) -> None:
    label = f"allowed-{current_state}-to-{target_state}"
    strategy_id, request_id, instrument_id = _build_lifecycle_state(
        capacity_pg,
        current_state,
        label=label,
    )
    claim_id = _scalar(
        capacity_pg,
        "SELECT claim_id::text FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    )
    events_before = _capacity_events(capacity_pg, request_id)
    if target_state == "SUBMITTED":
        client_order_id = f"client-{label}"
        venue_order_id = f"venue-{label}"
        resulting_state = _attach(
            capacity_pg,
            strategy_id,
            request_id,
            client_order_id,
            venue_order_id,
        )
        event_type = CAPACITY_EVENT_ATTACH
        event_payload = {
            "claim_id": claim_id,
            "request_id": request_id,
            "from_state": current_state,
            "to_state": target_state,
            "client_order_id": client_order_id,
            "venue_order_id": venue_order_id,
        }
    elif target_state == "QUARANTINED":
        reason = "test reconciliation quarantine"
        resulting_state = _quarantine(
            capacity_pg,
            strategy_id,
            request_id,
            reason,
        )
        event_type = CAPACITY_EVENT_QUARANTINE
        event_payload = {
            "claim_id": claim_id,
            "request_id": request_id,
            "from_state": current_state,
            "to_state": target_state,
            "reason": reason,
        }
    else:
        filled, remaining = _transition_quantities(
            capacity_pg,
            request_id,
            target_state,
        )
        reason = f"allowed transition {current_state}->{target_state}"
        resulting_state = _advance(
            capacity_pg,
            strategy_id,
            request_id,
            current_state,
            target_state,
            filled,
            remaining,
            reason,
        )
        event_type = CAPACITY_EVENT_ADVANCE
        event_payload = {
            "claim_id": claim_id,
            "request_id": request_id,
            "from_state": current_state,
            "to_state": target_state,
            "cumulative_filled_qty": filled,
            "remaining_qty": remaining,
            "reason": reason,
        }
    assert resulting_state == target_state
    assert _scalar(
        capacity_pg,
        "SELECT lifecycle_state FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == target_state
    events_after = _capacity_events(capacity_pg, request_id)
    assert len(events_after) == len(events_before) + 1
    _assert_capacity_event(
        events_after[len(events_before)],
        event_type=event_type,
        strategy_id=strategy_id,
        instrument_id=instrument_id,
        payload=event_payload,
    )


@pytest.mark.parametrize(
    ("current_state", "target_state"),
    FORBIDDEN_TRANSITIONS,
    ids=lambda state: state.lower(),
)
def test_every_undeclared_lifecycle_regression_is_rejected(
    capacity_pg: str,
    current_state: str,
    target_state: str,
) -> None:
    label = f"forbidden-{current_state}-to-{target_state}"
    strategy_id, request_id, _ = _build_lifecycle_state(
        capacity_pg,
        current_state,
        label=label,
    )
    if target_state == "SUBMITTED":
        result = _sql(
            capacity_pg,
            "SELECT public.attach_strategy_position_claim_submission("
            f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, "
            f"{_literal(f'client-{label}-mismatch')}, "
            f"{_literal(f'venue-{label}')})",
        )
    elif target_state == "QUARANTINED":
        result = _sql(
            capacity_pg,
            "SELECT public.quarantine_strategy_position_claim("
            f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, "
            f"{_literal(f'forbidden transition {current_state}->{target_state}')})",
        )
    else:
        filled, remaining = _transition_quantities(
            capacity_pg,
            request_id,
            target_state,
        )
        result = _sql(
            capacity_pg,
            "SELECT public.advance_strategy_position_claim("
            f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, "
            f"{_literal(current_state)}, {_literal(target_state)}, "
            f"{_literal(filled)}::numeric, {_literal(remaining)}::numeric, "
            f"{_literal(f'forbidden transition {current_state}->{target_state}')})",
        )
    _assert_semantic_error(result, "transition", "released", "immutable")
    assert _scalar(
        capacity_pg,
        "SELECT lifecycle_state FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == current_state


def test_released_has_no_outgoing_transition_in_the_contract() -> None:
    assert {
        target
        for current, target in FORBIDDEN_TRANSITIONS
        if current == "RELEASED"
    } == LIFECYCLE_STATES - {"RELEASED"}
    assert not any(current == "RELEASED" for current, _ in ALLOWED_TRANSITIONS)


def test_release_from_pre_submission_requires_zero_exact_quantities(
    capacity_pg: str,
) -> None:
    request_id = "33000000-0000-0000-0000-000000000001"
    _reserve(
        capacity_pg,
        "capacity-a",
        request_id,
        POOL,
        "ZERORELEASEUSDT-PERP.BINANCE",
        "LONG",
    )
    nonzero = _sql(
        capacity_pg,
        "SELECT public.advance_strategy_position_claim("
        f"'capacity-a', {_literal(request_id)}::uuid, 'RESERVED', 'RELEASED', "
        "0.000000000000000001, 0, 'definite rejection')",
    )
    assert nonzero.returncode != 0
    assert _advance(
        capacity_pg,
        "capacity-a",
        request_id,
        "RESERVED",
        "RELEASED",
        "0",
        "0",
        "definite rejection",
    ) == "RELEASED"
    assert _rows(
        capacity_pg,
        f"SELECT lifecycle_state, active::text, (terminal_at IS NOT NULL)::text "
        f"FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == [("RELEASED", "false", "true")]


def test_two_consecutive_entries_retire_retained_claim_across_process_restart(
    capacity_pg: str,
) -> None:
    first_request = "34000000-0000-0000-0000-000000000001"
    second_request = "34000000-0000-0000-0000-000000000002"
    first = _reserve(
        capacity_pg,
        "capacity-a",
        first_request,
        POOL,
        "CONSECUTIVEUSDT-PERP.BINANCE",
        "LONG",
    )
    _attach(
        capacity_pg,
        "capacity-a",
        first_request,
        "capacity-client-first",
        "first-venue-order",
    )
    _advance(
        capacity_pg, "capacity-a", first_request, "SUBMITTED", "OPEN", "2", "2",
        "first entry filled",
    )
    _advance(
        capacity_pg, "capacity-a", first_request, "OPEN", "EXIT_PENDING", "2", "2",
        "exit submitted",
    )
    assert _advance(
        capacity_pg,
        "capacity-a",
        first_request,
        "EXIT_PENDING",
        "FLAT_RETAINED",
        "2",
        "0",
        "venue flat",
    ) == "FLAT_RETAINED"

    # Every helper call is a fresh docker-exec/psql process.  The second reserve
    # therefore proves durable behavior without carried in-process state.
    first_events_before = _capacity_events(capacity_pg, first_request)
    second_events_before = _capacity_events(capacity_pg, second_request)
    assert second_events_before == []
    second = _reserve(
        capacity_pg,
        "capacity-a",
        second_request,
        POOL,
        "CONSECUTIVEUSDT-PERP.BINANCE",
        "LONG",
    )
    assert second.lifecycle_state == "RESERVED"
    assert second.claim_id != first.claim_id
    assert _rows(
        capacity_pg,
        """
        SELECT request_id::text, lifecycle_state, active::text
          FROM public.strategy_instrument_claims
         WHERE instrument_id='CONSECUTIVEUSDT-PERP.BINANCE'
         ORDER BY created_at, request_id
        """,
    ) == [
        (first_request, "RELEASED", "false"),
        (second_request, "RESERVED", "true"),
    ]
    first_events_after = _capacity_events(capacity_pg, first_request)
    second_events_after = _capacity_events(capacity_pg, second_request)
    assert len(first_events_after) == len(first_events_before) + 1
    assert len(second_events_after) == len(second_events_before) + 1
    _assert_capacity_event(
        first_events_after[len(first_events_before)],
        event_type=CAPACITY_EVENT_RETIRE,
        strategy_id="capacity-a",
        instrument_id="CONSECUTIVEUSDT-PERP.BINANCE",
        payload={
            "claim_id": first.claim_id,
            "request_id": first_request,
            "from_state": "FLAT_RETAINED",
            "to_state": "RELEASED",
            "successor_request_id": second_request,
        },
    )
    _assert_capacity_event(
        second_events_after[len(second_events_before)],
        event_type=CAPACITY_EVENT_RESERVE,
        strategy_id="capacity-a",
        instrument_id="CONSECUTIVEUSDT-PERP.BINANCE",
        payload={
            "claim_id": second.claim_id,
            "request_id": second_request,
            "pool_key": POOL,
            "position_side": "LONG",
            "source": "strategy_entry",
            "lifecycle_state": "RESERVED",
        },
    )


def test_reserve_function_uses_pool_instrument_sha256_signed_lock_key(
    capacity_pg: str,
) -> None:
    definition = json.loads(
        _scalar(
            capacity_pg,
            "SELECT pg_catalog.to_json(pg_catalog.pg_get_functiondef("
            "'public.reserve_strategy_position_claim(text,uuid,text,text,text,text)'"
            "::regprocedure))::text",
        )
    )
    _assert_pool_instrument_sha256_lock(definition)


def test_advisory_lock_serializes_concurrent_cross_strategy_reservations(
    capacity_pg: str,
) -> None:
    gate_key = 9_223_372_036_854_770_001
    gate_app = "capacity-lock-gate-same"
    holder_app = "capacity-lock-holder-same"
    contender_app = "capacity-lock-contender-same"
    with ThreadPoolExecutor(max_workers=3) as executor:
        gate = executor.submit(
            _sql,
            capacity_pg,
            f"SELECT pg_advisory_lock({gate_key}); SELECT pg_sleep(30)",
            timeout=40,
            application_name=gate_app,
        )
        try:
            _wait_for_advisory_locks(
                capacity_pg,
                gate_app,
                granted=1,
                waiting=0,
            )
            holder = executor.submit(
                _sql,
                capacity_pg,
                "BEGIN; "
                + _reserve_sql(
                    "capacity-a",
                    "35000000-0000-0000-0000-000000000001",
                    POOL,
                    "RACEUSDT-PERP.BINANCE",
                    "LONG",
                )
                + f"; SELECT pg_advisory_xact_lock({gate_key}); COMMIT",
                timeout=40,
                application_name=holder_app,
            )
            # The holder owns the derived capacity key before it waits on our
            # independent gate, making the test's critical-section readiness
            # observable through pg_locks.
            _wait_for_advisory_locks(
                capacity_pg,
                holder_app,
                granted=1,
                waiting=1,
            )
            contender = executor.submit(
                _reserve,
                capacity_pg,
                "capacity-b",
                "35000000-0000-0000-0000-000000000002",
                POOL,
                "RACEUSDT-PERP.BINANCE",
                "SHORT",
                application_name=contender_app,
            )
            _wait_for_advisory_locks(
                capacity_pg,
                contender_app,
                granted=0,
                waiting=1,
            )
            assert not contender.done(), "same-key reserve did not block behind holder"

            _terminate_application(capacity_pg, gate_app)
            held = _reservation_from_result(holder.result(timeout=8))
            challenged = contender.result(timeout=8)
        finally:
            for application_name in (gate_app, holder_app, contender_app):
                _terminate_application(capacity_pg, application_name)
            gate.result(timeout=8)

    results = (held, challenged)
    assert sum(result.lifecycle_state == "RESERVED" for result in results) == 1
    assert sum(_is_conflict(result) for result in results) == 1
    assert _scalar(
        capacity_pg,
        "SELECT count(*) FROM public.strategy_instrument_claims "
        "WHERE instrument_id='RACEUSDT-PERP.BINANCE'",
    ) == "1"


@pytest.mark.parametrize(
    ("pool_key", "instrument_id", "suffix"),
    (
        (POOL, "RACE-INDEPENDENT-INSTRUMENT.BINANCE", "instrument"),
        (SECOND_NAMESPACE_POOL, "RACE-CROSS-POOL.BINANCE", "pool"),
    ),
)
def test_advisory_lock_does_not_serialize_distinct_capacity_keys(
    capacity_pg: str,
    pool_key: str,
    instrument_id: str,
    suffix: str,
) -> None:
    gate_key = {
        "instrument": 9_223_372_036_854_770_002,
        "pool": 9_223_372_036_854_770_003,
    }[suffix]
    holder_instrument = (
        "RACE-CROSS-POOL.BINANCE"
        if suffix == "pool"
        else "RACE-HELD-INSTRUMENT.BINANCE"
    )
    gate_app = f"capacity-lock-gate-{suffix}"
    holder_app = f"capacity-lock-holder-{suffix}"
    contender_app = f"capacity-lock-contender-{suffix}"
    holder = None
    held = None
    with ThreadPoolExecutor(max_workers=3) as executor:
        gate = executor.submit(
            _sql,
            capacity_pg,
            f"SELECT pg_advisory_lock({gate_key}); SELECT pg_sleep(30)",
            timeout=40,
            application_name=gate_app,
        )
        try:
            _wait_for_advisory_locks(
                capacity_pg,
                gate_app,
                granted=1,
                waiting=0,
            )
            holder = executor.submit(
                _sql,
                capacity_pg,
                "BEGIN; "
                + _reserve_sql(
                    "capacity-a",
                    f"35000000-0000-0000-0000-00000000001{2 if suffix == 'pool' else 1}",
                    POOL,
                    holder_instrument,
                    "LONG",
                )
                + f"; SELECT pg_advisory_xact_lock({gate_key}); COMMIT",
                timeout=40,
                application_name=holder_app,
            )
            _wait_for_advisory_locks(
                capacity_pg,
                holder_app,
                granted=1,
                waiting=1,
            )
            contender = executor.submit(
                _reserve,
                capacity_pg,
                "capacity-b",
                f"35000000-0000-0000-0000-00000000002{2 if suffix == 'pool' else 1}",
                pool_key,
                instrument_id,
                "SHORT",
                application_name=contender_app,
            )
            independent = contender.result(timeout=8)
            assert independent.lifecycle_state == "RESERVED"
            assert not _is_conflict(independent)
        finally:
            _terminate_application(capacity_pg, gate_app)
            if holder is not None:
                held = _reservation_from_result(holder.result(timeout=8))
            for application_name in (holder_app, contender_app):
                _terminate_application(capacity_pg, application_name)
            gate.result(timeout=8)
    assert held is not None
    assert held.lifecycle_state == "RESERVED"


def test_uncertain_retry_is_found_by_request_after_a_new_process_connects(
    capacity_pg: str,
) -> None:
    request_id = "36000000-0000-0000-0000-000000000001"
    reserved = _reserve(
        capacity_pg,
        "capacity-c",
        request_id,
        POOL,
        "UNCERTAINUSDT-PERP.BINANCE",
        "LONG",
    )
    recovered = _read_claims(capacity_pg, "capacity-c", POOL)
    matching = [row for row in recovered if row["request_id"] == request_id]
    assert len(matching) == 1
    assert str(matching[0]["claim_id"]) == reserved.claim_id
    assert matching[0]["lifecycle_state"] == "RESERVED"

    retried = _reserve(
        capacity_pg,
        "capacity-c",
        request_id,
        POOL,
        "UNCERTAINUSDT-PERP.BINANCE",
        "LONG",
    )
    assert retried.claim_id == reserved.claim_id


def test_each_accepted_mutation_is_audited_and_rolls_back_with_its_claim(
    capacity_pg: str,
) -> None:
    request_id = "37000000-0000-0000-0000-000000000001"
    events_before = _capacity_events(capacity_pg, request_id)
    assert events_before == []
    reserved = _reserve(
        capacity_pg,
        "capacity-c",
        request_id,
        POOL,
        "AUDITEDUSDT-PERP.BINANCE",
        "LONG",
    )
    events_after_reserve = _capacity_events(capacity_pg, request_id)
    assert len(events_after_reserve) == len(events_before) + 1
    _attach(
        capacity_pg,
        "capacity-c",
        request_id,
        "audited-client",
        "audited-venue",
    )
    events_after_attach = _capacity_events(capacity_pg, request_id)
    assert len(events_after_attach) == len(events_after_reserve) + 1
    _advance(
        capacity_pg,
        "capacity-c",
        request_id,
        "SUBMITTED",
        "PARTIAL",
        "0.5",
        "0.5",
        "partial",
    )
    events_after_advance = _capacity_events(capacity_pg, request_id)
    assert len(events_after_advance) == len(events_after_attach) + 1
    assert _scalar(
        capacity_pg,
        "SELECT public.quarantine_strategy_position_claim("
        f"'capacity-c', {_literal(request_id)}::uuid, 'contradictory evidence')::text",
    ) == "QUARANTINED"
    events_after_quarantine = _capacity_events(capacity_pg, request_id)
    assert len(events_after_quarantine) == len(events_after_advance) + 1
    new_events = (
        events_after_reserve[len(events_before)],
        events_after_attach[len(events_after_reserve)],
        events_after_advance[len(events_after_attach)],
        events_after_quarantine[len(events_after_advance)],
    )
    expected_events = (
        (
            CAPACITY_EVENT_RESERVE,
            {
                "claim_id": reserved.claim_id,
                "request_id": request_id,
                "pool_key": POOL,
                "position_side": "LONG",
                "source": "strategy_entry",
                "lifecycle_state": "RESERVED",
            },
        ),
        (
            CAPACITY_EVENT_ATTACH,
            {
                "claim_id": reserved.claim_id,
                "request_id": request_id,
                "from_state": "RESERVED",
                "to_state": "SUBMITTED",
                "client_order_id": "audited-client",
                "venue_order_id": "audited-venue",
            },
        ),
        (
            CAPACITY_EVENT_ADVANCE,
            {
                "claim_id": reserved.claim_id,
                "request_id": request_id,
                "from_state": "SUBMITTED",
                "to_state": "PARTIAL",
                "cumulative_filled_qty": "0.5",
                "remaining_qty": "0.5",
                "reason": "partial",
            },
        ),
        (
            CAPACITY_EVENT_QUARANTINE,
            {
                "claim_id": reserved.claim_id,
                "request_id": request_id,
                "from_state": "PARTIAL",
                "to_state": "QUARANTINED",
                "reason": "contradictory evidence",
            },
        ),
    )
    for event, (event_type, payload) in zip(new_events, expected_events, strict=True):
        _assert_capacity_event(
            event,
            event_type=event_type,
            strategy_id="capacity-c",
            instrument_id="AUDITEDUSDT-PERP.BINANCE",
            payload=payload,
        )

    rollback_request = "37000000-0000-0000-0000-000000000002"
    rollback_events_before = _capacity_events(capacity_pg, rollback_request)
    assert rollback_events_before == []
    rolled_back = _sql(
        capacity_pg,
        "BEGIN; "
        + _reserve_sql(
            "capacity-c",
            rollback_request,
            POOL,
            "ROLLBACKUSDT-PERP.BINANCE",
            "LONG",
        )
        + "; ROLLBACK;",
    )
    assert rolled_back.returncode == 0, rolled_back.stdout + rolled_back.stderr
    assert _capacity_events(capacity_pg, rollback_request) == rollback_events_before
    assert _rows(
        capacity_pg,
        "SELECT "
        f"(SELECT count(*) FROM public.strategy_instrument_claims WHERE request_id={_literal(rollback_request)}::uuid), "
        "(SELECT count(*) FROM public.events WHERE category='position_capacity' "
        f"AND payload->>'request_id'={_literal(rollback_request)})",
    ) == [("0", "0")]


def test_strategy_user_has_select_and_only_named_function_mutation(
    capacity_pg: str,
) -> None:
    catalog = _rows(
        capacity_pg,
        "SELECT procedure.proname || '(' || "
        "replace(pg_catalog.pg_get_function_identity_arguments(procedure.oid), ' ', '') "
        "|| ')', "
        "has_function_privilege('strategy_user', procedure.oid, 'EXECUTE')::text, "
        "has_function_privilege('public', procedure.oid, 'EXECUTE')::text "
        "FROM pg_catalog.pg_proc AS procedure "
        "JOIN pg_catalog.pg_namespace AS namespace "
        "ON namespace.oid=procedure.pronamespace "
        "WHERE namespace.nspname='public' AND ("
        "procedure.proname LIKE '%strategy_position_claim%' OR "
        "procedure.proname LIKE '%position_capacity%' OR "
        "procedure.prosrc ILIKE '%strategy_instrument_claims%') "
        "ORDER BY 1",
    )
    privileges = {
        signature: (strategy_execute, public_execute)
        for signature, strategy_execute, public_execute in catalog
    }
    assert CAPACITY_FUNCTIONS <= privileges.keys()
    assert {
        signature
        for signature, (strategy_execute, _) in privileges.items()
        if strategy_execute == "true"
    } == CAPACITY_FUNCTIONS
    assert all(privileges[signature] == ("true", "false") for signature in CAPACITY_FUNCTIONS)
    assert _rows(
        capacity_pg,
        "SELECT "
        "has_table_privilege('strategy_user', "
        "'public.strategy_instrument_claims', 'SELECT')::text, "
        "has_table_privilege('strategy_user', "
        "'public.strategy_instrument_claims', 'INSERT')::text, "
        "has_table_privilege('strategy_user', "
        "'public.strategy_instrument_claims', 'UPDATE')::text, "
        "has_table_privilege('strategy_user', "
        "'public.strategy_instrument_claims', 'DELETE')::text",
    ) == [("true", "false", "false", "false")]

    request_id = "38000000-0000-0000-0000-000000000001"
    reserved_result = _sql(
        capacity_pg,
        "SET ROLE strategy_user; "
        + _reserve_sql(
            "capacity-c",
            request_id,
            SECOND_NAMESPACE_POOL,
            "GRANTBOUNDARYUSDT-PERP.BINANCE",
            "LONG",
        ),
    )
    assert reserved_result.returncode == 0, reserved_result.stdout + reserved_result.stderr
    assert _attach(
        capacity_pg,
        "capacity-c",
        request_id,
        "grant-client",
        "grant-venue",
        role="strategy_user",
    ) == "SUBMITTED"
    assert _advance(
        capacity_pg,
        "capacity-c",
        request_id,
        "SUBMITTED",
        "OPEN",
        "1",
        "1",
        "filled",
        role="strategy_user",
    ) == "OPEN"
    assert any(
        row["request_id"] == request_id
        for row in _read_claims(
            capacity_pg, "capacity-c", SECOND_NAMESPACE_POOL, role="strategy_user"
        )
    )
    assert _scalar(
        capacity_pg,
        "SET ROLE strategy_user; "
        "SELECT public.quarantine_strategy_position_claim("
        f"'capacity-c', {_literal(request_id)}::uuid, 'grant boundary check')::text",
    ) == "QUARANTINED"


@pytest.mark.parametrize(
    "statement",
    (
        "INSERT INTO public.strategy_instrument_claims "
        "(strategy_id,instrument_id) VALUES ('capacity-a','DIRECTUSDT-PERP.BINANCE')",
        "UPDATE public.strategy_instrument_claims SET note='direct update denied' WHERE false",
        "DELETE FROM public.strategy_instrument_claims WHERE false",
    ),
)
def test_strategy_user_cannot_directly_mutate_claim_table(
    capacity_pg: str,
    statement: str,
) -> None:
    result = _sql(capacity_pg, f"SET ROLE strategy_user; {statement}")
    assert result.returncode != 0
    assert "permission denied" in _error_text(result)
    assert "permission denied" in (result.stdout + result.stderr).lower()


def test_functions_are_owned_pinned_security_definers(capacity_pg: str) -> None:
    expected = {signature.split("(", 1)[0] for signature in CAPACITY_FUNCTIONS}
    rows = _rows(
        capacity_pg,
        """
        SELECT procedure.proname, owner.rolname, procedure.prosecdef::text,
               COALESCE(array_to_string(procedure.proconfig, ','), '')
          FROM pg_catalog.pg_proc AS procedure
          JOIN pg_catalog.pg_roles AS owner ON owner.oid=procedure.proowner
          JOIN pg_catalog.pg_namespace AS namespace
            ON namespace.oid=procedure.pronamespace
         WHERE namespace.nspname='public'
           AND procedure.proname IN (
             'reserve_strategy_position_claim',
             'attach_strategy_position_claim_submission',
             'advance_strategy_position_claim',
             'read_strategy_position_claims',
             'quarantine_strategy_position_claim'
           )
         ORDER BY procedure.proname
        """,
    )
    assert {row[0] for row in rows} == expected
    assert all(
        row[1:] == (
            "nt_trading_ops",
            "true",
            "search_path=pg_catalog, public",
        )
        for row in rows
    )


@pytest.mark.parametrize("writer_kind", ("status", "reservation"))
def test_downgrade_preflight_locks_before_reading_concurrent_writes(
    capacity_pg: str,
    writer_kind: str,
) -> None:
    gate_key = {
        "status": 9_223_372_036_854_770_020,
        "reservation": 9_223_372_036_854_770_021,
    }[writer_kind]
    gate_app = f"downgrade-gate-{writer_kind}"
    writer_app = f"downgrade-writer-{writer_kind}"
    request_id = "39000000-0000-0000-0000-000000000001"
    relation = "public.strategies"
    writer_sql = "UPDATE public.strategies SET status='paused' WHERE id='capacity-c'"
    granted_before_wait = 0
    if writer_kind == "reservation":
        relation = "public.strategy_instrument_claims"
        writer_sql = _reserve_sql(
            "capacity-c",
            request_id,
            POOL,
            "DOWNGRADERACEUSDT-PERP.BINANCE",
            "LONG",
        )
        granted_before_wait = 1

    with ThreadPoolExecutor(max_workers=3) as executor:
        gate = executor.submit(
            _sql,
            capacity_pg,
            f"SELECT pg_advisory_lock({gate_key}); SELECT pg_sleep(30)",
            timeout=40,
            application_name=gate_app,
        )
        writer = None
        downgrade = None
        try:
            _wait_for_advisory_locks(
                capacity_pg, gate_app, granted=1, waiting=0,
            )
            writer = executor.submit(
                _sql,
                capacity_pg,
                f"BEGIN; {writer_sql}; "
                f"SELECT pg_advisory_xact_lock({gate_key}); COMMIT",
                timeout=40,
                application_name=writer_app,
            )
            _wait_for_advisory_locks(
                capacity_pg,
                writer_app,
                granted=granted_before_wait,
                waiting=1,
            )
            downgrade = executor.submit(
                _alembic_downgrade,
                capacity_pg,
                "013_accounting_transfer_type",
            )
            _wait_for_relation_lock(
                capacity_pg,
                relation,
                "ShareLock",
                granted=False,
            )
            assert not downgrade.done(), "downgrade did not wait for preflight lock"

            _terminate_application(capacity_pg, gate_app)
            written = writer.result(timeout=8)
            assert written.returncode == 0, written.stdout + written.stderr
            refused = downgrade.result(timeout=20)
            assert refused.returncode != 0
            assert "refusing migration 014" in _error_text(refused)
            assert _scalar(
                capacity_pg,
                "SELECT version_num FROM public.alembic_version",
            ) == "014_position_capacity_claims"
        finally:
            for application_name in (gate_app, writer_app):
                _terminate_application(capacity_pg, application_name)
            gate.result(timeout=8)
            if writer is not None and not writer.done():
                writer.result(timeout=8)
            if downgrade is not None and not downgrade.done():
                downgrade.result(timeout=20)

    if writer_kind == "status":
        reset = _sql(
            capacity_pg,
            "UPDATE public.strategies SET status='offline' WHERE id='capacity-c'",
        )
        assert reset.returncode == 0, reset.stdout + reset.stderr
    else:
        assert _advance(
            capacity_pg,
            "capacity-c",
            request_id,
            "RESERVED",
            "RELEASED",
            "0",
            "0",
            "downgrade race cleanup",
        ) == "RELEASED"


def test_downgrade_refusal_is_pre_ddl_and_atomic(capacity_pg: str) -> None:
    paused = _sql(
        capacity_pg,
        "UPDATE public.strategies SET status='paused' WHERE id='capacity-a'",
    )
    assert paused.returncode == 0, paused.stdout + paused.stderr
    snapshot_sql = """
        SELECT
          (SELECT version_num FROM public.alembic_version),
          (SELECT count(*) FROM public.strategy_instrument_claims),
          (SELECT count(*) FROM information_schema.columns
            WHERE table_schema='public'
              AND table_name='strategy_instrument_claims'
              AND column_name='claim_id'),
          (SELECT count(*) FROM pg_catalog.pg_proc AS procedure
             JOIN pg_catalog.pg_namespace AS namespace
               ON namespace.oid=procedure.pronamespace
            WHERE namespace.nspname='public'
              AND procedure.proname IN (
                'reserve_strategy_position_claim',
                'attach_strategy_position_claim_submission',
                'advance_strategy_position_claim',
                'read_strategy_position_claims',
                'quarantine_strategy_position_claim'
              )),
          (SELECT count(*) FROM pg_catalog.pg_indexes
            WHERE schemaname='public'
              AND tablename='strategy_instrument_claims'),
          has_table_privilege(
            'strategy_user', 'public.strategy_instrument_claims', 'SELECT'
          )::text,
          has_table_privilege(
            'strategy_user', 'public.strategy_instrument_claims', 'INSERT'
          )::text
    """
    before = _rows(capacity_pg, snapshot_sql)

    refused = _alembic_downgrade(capacity_pg, "013_accounting_transfer_type")
    assert refused.returncode != 0
    assert "refusing migration 014" in _error_text(refused)
    assert _rows(capacity_pg, snapshot_sql) == before
    assert before[0][0] == "014_position_capacity_claims"
    assert before[0][2] == "1"
    assert before[0][3] == "5"
    assert int(before[0][4]) >= 4
    assert before[0][5:] == ("true", "false")
