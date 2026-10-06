"""Typed SQL lifecycle for trusted container-restart drawdown baselines.

Docker identity and actuation intentionally live in ``queries.py``.  This
module only persists and reads the restart-event state machine.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from ipaddress import ip_address
from typing import Any
from uuid import UUID, uuid4


class RestartSource(str, Enum):
    AUTO_REMEDIATION = "auto_remediation"
    OPERATOR = "operator"


class RestartState(str, Enum):
    PENDING = "PENDING"
    ACTUATED = "ACTUATED"
    ESTABLISHED = "ESTABLISHED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"


@dataclass(frozen=True)
class RestartEvent:
    id: UUID
    strategy_id: str
    container_id: str
    expected_client_addr: str
    source: RestartSource
    correlation_id: UUID
    state: RestartState
    version: int
    baseline_equity: float | None = None


def _coerce_source(source: RestartSource | str) -> RestartSource:
    return source if isinstance(source, RestartSource) else RestartSource(str(source))


def _event_from_row(row: Any) -> RestartEvent:
    def value(name: str, position: int):
        if isinstance(row, dict) or hasattr(row, "keys"):
            return row[name]
        return row[position]

    baseline = value("baseline_equity", 8)
    return RestartEvent(
        id=UUID(str(value("id", 0))),
        strategy_id=str(value("strategy_id", 1)),
        container_id=str(value("container_id", 2)),
        expected_client_addr=str(value("expected_client_addr", 3)),
        source=RestartSource(str(value("restart_source", 4))),
        correlation_id=UUID(str(value("correlation_id", 5))),
        state=RestartState(str(value("state", 6))),
        version=int(value("version", 7)),
        baseline_equity=float(baseline) if baseline is not None else None,
    )


_RETURNING = """
RETURNING id, strategy_id, container_id, expected_client_addr, restart_source,
          correlation_id, state, version, baseline_equity
"""


def create_pending_restart(
    *,
    strategy_id: str,
    container_id: str,
    expected_client_addr: str,
    source: RestartSource | str,
    correlation_id: UUID | str | None = None,
    event_id: UUID | str | None = None,
    expiry_minutes: int = 15,
) -> RestartEvent:
    """Persist PENDING before Docker actuation so failures retain evidence."""
    from queries import trusted_pg_transaction

    sid = str(strategy_id or "").strip()
    cid = str(container_id or "").strip().lower()
    addr = str(ip_address(str(expected_client_addr or "").strip()))
    if not sid or not cid:
        raise ValueError("strategy_id and immutable container_id are required")
    expiry = int(expiry_minutes)
    if not 1 <= expiry <= 1440:
        raise ValueError("expiry_minutes must be between 1 and 1440")
    source_value = _coerce_source(source)
    eid = UUID(str(event_id)) if event_id is not None else uuid4()
    corr = UUID(str(correlation_id)) if correlation_id is not None else uuid4()

    with trusted_pg_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM public.strategies WHERE id=%s", (sid,))
            if cur.fetchone() is None:
                raise RuntimeError("strategy does not exist; restart blocked")
            cur.execute(
                """
                INSERT INTO public.strategy_restart_drawdown_events (
                    id, strategy_id, container_id, expected_client_addr,
                    restart_source, correlation_id, expires_at, state
                ) VALUES (%s, %s, %s, %s::inet, %s, %s,
                          pg_catalog.statement_timestamp()
                            + (%s * INTERVAL '1 minute'), 'PENDING')
                """ + _RETURNING,
                (str(eid), sid, cid, addr, source_value.value, str(corr), expiry),
            )
            row = cur.fetchone()
            if row is None:
                raise RuntimeError("pending restart event was not persisted")
    return _event_from_row(row)


def mark_actuated(conn: Any, event_id: UUID | str) -> RestartEvent:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE public.strategy_restart_drawdown_events
               SET state = 'ACTUATED',
                   restart_succeeded_at = pg_catalog.statement_timestamp(),
                   failure_reason = NULL,
                   version = version + 1
             WHERE id = %s AND state = 'PENDING'
            """ + _RETURNING,
            (str(event_id),),
        )
        row = cur.fetchone()
    if row is None:
        raise RuntimeError("restart event is not PENDING; ACTUATED transition refused")
    return _event_from_row(row)


def mark_failed(conn: Any, event_id: UUID | str, reason: str) -> RestartEvent:
    failure = str(reason or "restart actuation failed")[:1000]
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE public.strategy_restart_drawdown_events
               SET state = 'FAILED', failure_reason = %s, version = version + 1
             WHERE id = %s AND state = 'PENDING'
            """ + _RETURNING,
            (failure, str(event_id)),
        )
        row = cur.fetchone()
    if row is None:
        raise RuntimeError("restart event is not PENDING; FAILED transition refused")
    return _event_from_row(row)


def expire_overdue(conn: Any) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE public.strategy_restart_drawdown_events
               SET state = 'EXPIRED',
                   failure_reason = 'restart baseline expiry reached before establishment',
                   version = version + 1
             WHERE state IN ('PENDING', 'ACTUATED')
               AND expires_at <= pg_catalog.clock_timestamp()
            """
        )
        return int(cur.rowcount or 0)


def read_latest(conn: Any, strategy_id: str) -> RestartEvent | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, strategy_id, container_id, expected_client_addr,
                   restart_source, correlation_id, state, version, baseline_equity
              FROM public.strategy_restart_drawdown_events
             WHERE strategy_id = %s
             ORDER BY requested_at DESC, id DESC
             LIMIT 1
            """,
            (strategy_id,),
        )
        row = cur.fetchone()
    return _event_from_row(row) if row is not None else None
