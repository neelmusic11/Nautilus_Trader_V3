"""event_log — the single write path into the unified `events` table (Plan 14 S3).

Plan 14 S3 collapses 11 narrow append-only event/log tables into one `events`
table (see docs/dev_plan/14b_DB_EVENTS_UNIFICATION_DESIGN.md). This module is the
ONE helper every former writer calls at cutover, replacing ~12 bespoke INSERTs
spread across two repos and three services.

Design (14b §7):
  * `build_event_insert()` is PURE — it builds the (sql, params) for one row and
    has no DB dependency, so the column/placeholder contract is exhaustively
    unit-testable offline. The cutover depends on THIS contract.
  * `log_event()` is a thin fail-soft executor mirroring PgTradeWriter.log_regime
    (try / warn / rollback; never raises into the caller's bar/event handler).
  * For the NOTIFY-categories (strategy/signal/reconciliation) the caller passes
    the COMPLETE relay envelope as `payload`; the events NOTIFY trigger forwards
    `payload::text` on channel 'nautilus_events' (43_events_unified.sql).

STATUS: additive/staged. This module is NOT yet wired into the 16 writers — that
is the fleet-coupled cutover (S3 steps 3–6) that lands at Re-Arm. Building it now
(offline-proven) means the write contract is frozen before the cutover rides on it.
"""

from __future__ import annotations

import json
import logging
from typing import Any

log = logging.getLogger(__name__)

# The events table column set this helper writes (43_events_unified.sql).
# `id`/`created_at` are DB-assigned; `ts` defaults to NOW() when omitted.
_OPTIONAL_COLS = ("type", "strategy_id", "instrument_id", "severity")


def build_event_insert(
    category: str,
    *,
    type: str | None = None,
    strategy_id: str | None = None,
    instrument_id: str | None = None,
    severity: str | None = None,
    payload: Any | None = None,
    ts: Any | None = None,
) -> tuple[str, tuple]:
    """Build the parameterized INSERT for one `events` row. Pure (no DB).

    Returns ``(sql, params)`` for a psycopg2-style ``cursor.execute(sql, params)``.

    * ``category`` is required (the source bucket; NOT NULL in the schema).
    * ``payload`` is JSON-serialized (``default=str`` so datetimes/Decimals don't
      blow up) and cast to ``jsonb``; ``None`` → ``{}`` (matches the column DEFAULT).
    * ``ts`` is omitted when ``None`` so the column DEFAULT NOW() applies; when given,
      pass a ``datetime`` (preferred) or an ISO-8601 string — psycopg2 adapts it to
      ``timestamptz``. A non-ISO / tz-naive string lands in the server timezone, so
      prefer an aware ``datetime``.
    * the other optional columns are always written (NULL when not provided) so the
      column list is stable and index-friendly.
    """
    if not category or not isinstance(category, str):
        raise ValueError("log_event: `category` is required and must be a non-empty str")

    payload_json = json.dumps(
        payload if payload is not None else {},
        default=str,
        separators=(",", ":"),
        sort_keys=True,
    )

    cols: list[str] = ["category", *_OPTIONAL_COLS, "payload"]
    placeholders: list[str] = ["%s"] * (1 + len(_OPTIONAL_COLS)) + ["%s::jsonb"]
    params: list[Any] = [category, type, strategy_id, instrument_id, severity, payload_json]

    if ts is not None:
        cols.insert(1, "ts")            # after `category`, before the optional cols
        placeholders.insert(1, "%s")
        params.insert(1, ts)

    sql = (
        "INSERT INTO events (" + ", ".join(cols) + ") "
        "VALUES (" + ", ".join(placeholders) + ")"
    )
    return sql, tuple(params)


def log_event(
    conn,
    category: str,
    *,
    type: str | None = None,
    strategy_id: str | None = None,
    instrument_id: str | None = None,
    severity: str | None = None,
    payload: Any | None = None,
    ts: Any | None = None,
    commit: bool = True,
) -> bool:
    """Insert one row into `events` on the caller's psycopg2 ``conn``. Fail-soft.

    Returns ``True`` on success, ``False`` on any failure (logged at WARNING, with a
    best-effort rollback) — NEVER raises into the caller's hot path. Mirrors the
    established PgTradeWriter.log_regime contract.

    Pass ``commit=False`` to participate in the caller's surrounding transaction
    (the caller owns the commit); default ``True`` commits this single row.

    NOTE (commit=False): on failure this does NOT roll back — by design, the caller
    owns the txn. psycopg2 leaves the connection in an ABORTED state after a failed
    statement, so the caller MUST roll back (or use a SAVEPOINT around this call)
    before issuing further statements, or they will all fail with
    "current transaction is aborted".
    """
    if conn is None:
        return False
    try:
        sql, params = build_event_insert(
            category,
            type=type,
            strategy_id=strategy_id,
            instrument_id=instrument_id,
            severity=severity,
            payload=payload,
            ts=ts,
        )
        with conn.cursor() as cur:
            cur.execute(sql, params)
        if commit:
            conn.commit()
        return True
    except Exception as exc:  # noqa: BLE001 — fail-soft telemetry write
        log.warning("[events] log_event(category=%s, type=%s): %s", category, type, exc)
        if commit:
            try:
                conn.rollback()
            except Exception:
                pass
        return False
