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
import threading
import time
from uuid import NAMESPACE_URL, uuid5

import pytest

from tests.test_initdb_replay import (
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
):
    return _docker(
        "exec",
        name,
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
    assert "does not exist" not in error, error
    assert any(term in error for term in expected_terms), error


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
    hold_seconds: float = 0,
) -> str:
    pool = "NULL" if pool_key is None else _literal(pool_key)
    call = (
        "SELECT decision, claim_id::text, lifecycle_state, "
        "COALESCE(reason, '') "
        "FROM public.reserve_strategy_position_claim("
        f"{_literal(strategy_id)}, {_literal(request_id)}::uuid, {pool}, "
        f"{_literal(instrument_id)}, {_literal(position_side)}, {_literal(source)})"
    )
    if not hold_seconds:
        return call
    return f"BEGIN; {call}; SELECT pg_sleep({hold_seconds}); COMMIT;"


def _reserve(
    name: str,
    strategy_id: str,
    request_id: str,
    pool_key: str | None,
    instrument_id: str,
    position_side: str,
    *,
    source: str = "strategy_entry",
    hold_seconds: float = 0,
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
            hold_seconds=hold_seconds,
        ),
        timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    rows = [line for line in result.stdout.splitlines() if "\t" in line]
    assert len(rows) == 1, result.stdout
    decision, claim_id, state, reason = rows[0].split("\t")
    return Reservation(decision, claim_id, state, reason)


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
    assert set(re.findall(r"'([A-Z]+)'", side_check)) == {
        "LONG", "SHORT", "BOTH", "SPOT",
    }
    assert set(re.findall(r"'([A-Z_]+)'", lifecycle_check)) == LIFECYCLE_STATES
    assert set(re.findall(r"'([A-Z_]+)'", active_check)) == {"RELEASED"}
    assert "active" in active_check and "<>" in active_check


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
    first = _reserve(
        capacity_pg,
        "capacity-a",
        request_id,
        POOL,
        "IDEMPOTENTUSDT-PERP.BINANCE",
        "LONG",
    )
    retried = _reserve(
        capacity_pg,
        "capacity-a",
        request_id,
        POOL,
        "IDEMPOTENTUSDT-PERP.BINANCE",
        "LONG",
    )
    assert first.claim_id == retried.claim_id
    assert retried.lifecycle_state == "RESERVED"
    assert _scalar(
        capacity_pg,
        f"SELECT count(*) FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == "1"
    assert _scalar(
        capacity_pg,
        "SELECT count(*) FROM public.events "
        "WHERE category='position_capacity' "
        f"AND payload->>'request_id'={_literal(request_id)}",
    ) == "1"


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
    strategy_id, request_id, _ = _build_lifecycle_state(
        capacity_pg,
        current_state,
        label=label,
    )
    if target_state == "SUBMITTED":
        resulting_state = _attach(
            capacity_pg,
            strategy_id,
            request_id,
            f"client-{label}",
            f"venue-{label}",
        )
    elif target_state == "QUARANTINED":
        resulting_state = _quarantine(
            capacity_pg,
            strategy_id,
            request_id,
        )
    else:
        filled, remaining = _transition_quantities(
            capacity_pg,
            request_id,
            target_state,
        )
        resulting_state = _advance(
            capacity_pg,
            strategy_id,
            request_id,
            current_state,
            target_state,
            filled,
            remaining,
            f"allowed transition {current_state}->{target_state}",
        )
    assert resulting_state == target_state
    assert _scalar(
        capacity_pg,
        "SELECT lifecycle_state FROM public.strategy_instrument_claims "
        f"WHERE request_id={_literal(request_id)}::uuid",
    ) == target_state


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
            f"{_literal(f'client-{label}')}, {_literal(f'venue-{label}')})",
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
    _assert_semantic_error(result, "transition", "released")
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


def test_advisory_lock_serializes_concurrent_cross_strategy_reservations(
    capacity_pg: str,
) -> None:
    barrier = threading.Barrier(2)

    def reserve(strategy_id: str, request_id: str) -> Reservation:
        barrier.wait(timeout=5)
        return _reserve(
            capacity_pg,
            strategy_id,
            request_id,
            POOL,
            "RACEUSDT-PERP.BINANCE",
            "LONG" if strategy_id == "capacity-a" else "SHORT",
            hold_seconds=0.75,
        )

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = (
            executor.submit(
                reserve, "capacity-a", "35000000-0000-0000-0000-000000000001"
            ),
            executor.submit(
                reserve, "capacity-b", "35000000-0000-0000-0000-000000000002"
            ),
        )
        results = [future.result(timeout=10) for future in futures]
    elapsed = time.monotonic() - started

    assert sum(result.lifecycle_state == "RESERVED" for result in results) == 1
    assert sum(_is_conflict(result) for result in results) == 1
    assert elapsed >= 1.25, "the second transaction did not wait for the xact lock"
    assert _scalar(
        capacity_pg,
        "SELECT count(*) FROM public.strategy_instrument_claims "
        "WHERE instrument_id='RACEUSDT-PERP.BINANCE'",
    ) == "1"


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
    _reserve(
        capacity_pg,
        "capacity-c",
        request_id,
        POOL,
        "AUDITEDUSDT-PERP.BINANCE",
        "LONG",
    )
    _attach(
        capacity_pg,
        "capacity-c",
        request_id,
        "audited-client",
        "audited-venue",
    )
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
    assert _scalar(
        capacity_pg,
        "SELECT public.quarantine_strategy_position_claim("
        f"'capacity-c', {_literal(request_id)}::uuid, 'contradictory evidence')::text",
    ) == "QUARANTINED"
    assert _scalar(
        capacity_pg,
        "SELECT count(*) FROM public.events "
        "WHERE category='position_capacity' "
        f"AND payload->>'request_id'={_literal(request_id)}",
    ) == "4"

    rollback_request = "37000000-0000-0000-0000-000000000002"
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
    signatures = (
        "reserve_strategy_position_claim(text,uuid,text,text,text,text)",
        "attach_strategy_position_claim_submission(text,uuid,text,text)",
        "advance_strategy_position_claim(text,uuid,text,text,numeric,numeric,text)",
        "read_strategy_position_claims(text,text)",
        "quarantine_strategy_position_claim(text,uuid,text)",
    )
    for signature in signatures:
        assert _rows(
            capacity_pg,
            "SELECT "
            f"has_function_privilege('strategy_user', 'public.{signature}', 'EXECUTE')::text, "
            f"has_function_privilege('public', 'public.{signature}', 'EXECUTE')::text",
        ) == [("true", "false")]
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
    expected = {
        "reserve_strategy_position_claim",
        "attach_strategy_position_claim_submission",
        "advance_strategy_position_claim",
        "read_strategy_position_claims",
        "quarantine_strategy_position_claim",
    }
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
