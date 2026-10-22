#!/usr/bin/env python3
"""One-shot canonical PostgreSQL readiness probe for binance-data-updater startup.

The shell refresh loop owns retry timing and process exit. This script performs
exactly one marketdata DSN resolution + a non-mutating privilege/schema check,
prints diagnostics to stderr on failure, and exits non-zero if canonical
PostgreSQL is not usable by the writer paths that run immediately after startup.
"""

from __future__ import annotations

import os
import sys

import psycopg2

from marketdata_dsn import read_marketdata_dsn

_DEFAULT_CONNECT_TIMEOUT_SECONDS = 5
_MIN_CONNECT_TIMEOUT_SECONDS = 1
_MAX_CONNECT_TIMEOUT_SECONDS = 5

_REQUIRED_TABLE_PRIVILEGES: tuple[tuple[str, str], ...] = (
    # pg_sync.PgMarketdataSync.insert_candles()
    ("candles", "SELECT"),
    ("candles", "INSERT"),
    ("candles_5m", "SELECT"),
    ("candles_5m", "INSERT"),
    # pg_sync.PgMarketdataSync.insert_funding_rates()
    ("funding_rates", "SELECT"),
    ("funding_rates", "INSERT"),
    # pg_sync.PgMarketdataSync.insert_market_caps()
    ("market_caps", "SELECT"),
    ("market_caps", "INSERT"),
    # pg_sync.PgMarketdataSync.upsert_instrument_listing_dates()
    ("instruments", "SELECT"),
    ("instruments", "INSERT"),
    ("instruments", "UPDATE"),
    # initial_historical_backfill.py sentinel gate and status updates.
    ("initial_backfill_log", "SELECT"),
    ("initial_backfill_log", "INSERT"),
    ("initial_backfill_log", "UPDATE"),
)


def _required_privileges_values_sql() -> tuple[str, tuple[str, ...]]:
    row_placeholders = ",\n        ".join(["(%s, %s)"] * len(_REQUIRED_TABLE_PRIVILEGES))
    params = tuple(
        value
        for table, privilege in _REQUIRED_TABLE_PRIVILEGES
        for value in (table, privilege)
    )
    return f"""
    WITH required(table_name, privilege) AS (
        VALUES
        {row_placeholders}
    ),
    resolved AS (
        SELECT
            table_name,
            privilege,
            to_regclass(format('%%I', table_name)) AS unqualified_relation,
            to_regclass(format('public.%%I', table_name)) AS public_relation
        FROM required
    )
    SELECT
        table_name,
        privilege,
        CASE
            WHEN NOT has_schema_privilege('public', 'USAGE') THEN 'missing public schema USAGE'
            WHEN public_relation IS NULL THEN 'missing public relation'
            WHEN unqualified_relation IS DISTINCT FROM public_relation THEN
                'unqualified relation does not resolve to public'
            WHEN NOT has_table_privilege(public_relation, privilege) THEN
                'missing table privilege'
        END AS reason
    FROM resolved
    WHERE
        CASE
            WHEN NOT has_schema_privilege('public', 'USAGE') THEN true
            WHEN public_relation IS NULL THEN true
            WHEN unqualified_relation IS DISTINCT FROM public_relation THEN true
            ELSE NOT has_table_privilege(public_relation, privilege)
        END
    ORDER BY table_name, privilege
    """, params


def _assert_writer_readiness(conn) -> None:
    """Prove the startup writer can reach every required target table.

    This deliberately avoids probe mutations: PostgreSQL's catalog functions
    tell us whether the connected role can access the exact relations and
    privileges used by pg_sync and initial_historical_backfill before the
    updater stamps health or starts best-effort catch-up work.
    """
    with conn.cursor() as cur:
        query, params = _required_privileges_values_sql()
        cur.execute(query, params)
        missing = cur.fetchall()
    if missing:
        formatted = ", ".join(
            f"{table}:{privilege} ({reason})" for table, privilege, reason in missing
        )
        raise RuntimeError(f"marketdata writer readiness check failed: {formatted}")


def _connect_timeout_seconds() -> int:
    raw = os.environ.get(
        "DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS",
        str(_DEFAULT_CONNECT_TIMEOUT_SECONDS),
    )
    try:
        parsed = int(raw)
    except ValueError:
        print(
            "Invalid DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS; expected integer seconds",
            file=sys.stderr,
        )
        raise

    if parsed < _MIN_CONNECT_TIMEOUT_SECONDS:
        print(
            "WARN: DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS must be positive; "
            f"using {_MIN_CONNECT_TIMEOUT_SECONDS}s instead of {raw!r}",
            file=sys.stderr,
        )
        return _MIN_CONNECT_TIMEOUT_SECONDS
    if parsed > _MAX_CONNECT_TIMEOUT_SECONDS:
        print(
            "WARN: DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS is too large for "
            "startup readiness; "
            f"using {_MAX_CONNECT_TIMEOUT_SECONDS}s instead of {raw!r}",
            file=sys.stderr,
        )
        return _MAX_CONNECT_TIMEOUT_SECONDS
    return parsed


def main() -> int:
    try:
        connect_timeout = _connect_timeout_seconds()
    except ValueError:
        return 2

    try:
        dsn, source = read_marketdata_dsn()
        with psycopg2.connect(dsn, connect_timeout=connect_timeout) as conn:
            _assert_writer_readiness(conn)
    except Exception as exc:
        print(f"canonical PostgreSQL readiness probe failed: {exc}", file=sys.stderr)
        return 1

    print(f"canonical PostgreSQL readiness probe OK ({source})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
