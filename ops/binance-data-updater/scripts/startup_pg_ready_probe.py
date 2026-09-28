#!/usr/bin/env python3
"""One-shot canonical PostgreSQL readiness probe for binance-data-updater startup.

The shell refresh loop owns retry timing and process exit. This script performs
exactly one marketdata DSN resolution + `SELECT 1` check, prints diagnostics to
stderr on failure, and exits non-zero if canonical PostgreSQL is not usable.
"""

from __future__ import annotations

import os
import sys

import psycopg2

from marketdata_dsn import read_marketdata_dsn

_DEFAULT_CONNECT_TIMEOUT_SECONDS = 5
_MIN_CONNECT_TIMEOUT_SECONDS = 1
_MAX_CONNECT_TIMEOUT_SECONDS = 5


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
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
    except Exception as exc:
        print(f"canonical PostgreSQL readiness probe failed: {exc}", file=sys.stderr)
        return 1

    print(f"canonical PostgreSQL readiness probe OK ({source})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
