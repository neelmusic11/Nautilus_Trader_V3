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

from dsn import resolve_dsn


def main() -> int:
    try:
        connect_timeout = int(
            os.environ.get("DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS", "5")
        )
    except ValueError:
        print(
            "Invalid DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS; expected integer seconds",
            file=sys.stderr,
        )
        return 2

    try:
        dsn = resolve_dsn("marketdata")
        with psycopg2.connect(dsn, connect_timeout=connect_timeout) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
    except Exception as exc:
        print(f"canonical PostgreSQL readiness probe failed: {exc}", file=sys.stderr)
        return 1

    print("canonical PostgreSQL readiness probe OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
