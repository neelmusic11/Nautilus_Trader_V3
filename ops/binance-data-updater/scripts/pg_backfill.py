"""
pg_backfill.py — One-shot backfill from SQLite → PostgreSQL marketdata DB.

Reads candles, funding_rates, and market_caps from the local SQLite DB and
inserts them into the PostgreSQL marketdata DB. Uses ON CONFLICT DO NOTHING
so it's safe to re-run (idempotent).

Usage:
    python scripts/pg_backfill.py --db /app/db/binance_master_data.sqlite
    python scripts/pg_backfill.py --db /app/db/binance_master_data.sqlite --table candles
    python scripts/pg_backfill.py --db /app/db/binance_master_data.sqlite --since 2026-03-23
    python scripts/pg_backfill.py --dry-run
"""
from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_DB = Path("/app/db/binance_master_data.sqlite")
BATCH_SIZE = 5000  # rows per PG executemany call


def _backfill_candles(sqlite_con: sqlite3.Connection, pg, since_ns: int | None) -> int:
    """Backfill candles table from SQLite → PG."""
    query = "SELECT symbol, venue, timeframe, candle_type, ts_ns, open, high, low, close, volume FROM candles"
    params = []
    if since_ns:
        query += " WHERE ts_ns >= ?"
        params.append(since_ns)
    query += " ORDER BY ts_ns"

    cursor = sqlite_con.execute(query, params)
    total = 0
    batch = []

    while True:
        row = cursor.fetchone()
        if row is None:
            if batch:
                total += pg.insert_candles(batch)
            break
        batch.append(row)
        if len(batch) >= BATCH_SIZE:
            total += pg.insert_candles(batch)
            batch = []

    return total


def _backfill_funding_rates(sqlite_con: sqlite3.Connection, pg, since_ns: int | None) -> int:
    """Backfill funding_rates table from SQLite → PG."""
    query = "SELECT symbol, venue, ts_ns, rate FROM funding_rates"
    params = []
    if since_ns:
        query += " WHERE ts_ns >= ?"
        params.append(since_ns)
    query += " ORDER BY ts_ns"

    cursor = sqlite_con.execute(query, params)
    total = 0
    batch = []

    while True:
        row = cursor.fetchone()
        if row is None:
            if batch:
                total += pg.insert_funding_rates(batch)
            break
        batch.append(row)
        if len(batch) >= BATCH_SIZE:
            total += pg.insert_funding_rates(batch)
            batch = []

    return total


def _backfill_market_caps(sqlite_con: sqlite3.Connection, pg, since_date: str | None) -> int:
    """Backfill market_caps table from SQLite → PG."""
    query = "SELECT date, symbol, market_cap_usd, source FROM market_caps"
    params = []
    if since_date:
        query += " WHERE date >= ?"
        params.append(since_date)
    query += " ORDER BY date"

    cursor = sqlite_con.execute(query, params)
    total = 0
    batch = []

    while True:
        row = cursor.fetchone()
        if row is None:
            if batch:
                total += pg.insert_market_caps(batch)
            break
        batch.append(row)
        if len(batch) >= BATCH_SIZE:
            total += pg.insert_market_caps(batch)
            batch = []

    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill SQLite → PostgreSQL marketdata")
    parser.add_argument("--db", default=str(DEFAULT_DB),
                        help=f"Path to SQLite DB (default: {DEFAULT_DB})")
    parser.add_argument("--since", default=None,
                        help="Only backfill data since this date (YYYY-MM-DD). Default: all data.")
    parser.add_argument("--table", default=None, choices=["candles", "funding_rates", "market_caps"],
                        help="Only backfill this table (default: all tables)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show row counts without writing to PG")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    db_path = Path(args.db)
    if not db_path.exists():
        log.error(f"SQLite DB not found: {db_path}")
        return

    # Convert --since date to nanosecond timestamp
    since_ns = None
    since_date = args.since
    if args.since:
        dt = datetime.strptime(args.since, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        since_ns = int(dt.timestamp() * 1_000_000_000)
        log.info(f"Backfilling data since {args.since} (ts_ns >= {since_ns})")

    sqlite_con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)

    if args.dry_run:
        # Just count rows
        tables = [args.table] if args.table else ["candles", "funding_rates", "market_caps"]
        for t in tables:
            if t == "market_caps" and since_date:
                count = sqlite_con.execute(f"SELECT COUNT(*) FROM {t} WHERE date >= ?", (since_date,)).fetchone()[0]
            elif since_ns and t != "market_caps":
                count = sqlite_con.execute(f"SELECT COUNT(*) FROM {t} WHERE ts_ns >= ?", (since_ns,)).fetchone()[0]
            else:
                count = sqlite_con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            log.info(f"[DRY RUN] {t}: {count:,} rows to backfill")
        sqlite_con.close()
        return

    # Connect to PG
    from pg_sync import PgMarketdataSync
    pg = PgMarketdataSync()
    if not pg.connected:
        log.error("Cannot connect to PostgreSQL — check PG_MARKETDATA_DSN or Docker secrets")
        sqlite_con.close()
        return

    tables = [args.table] if args.table else ["candles", "funding_rates", "market_caps"]
    t0 = time.time()

    for table in tables:
        log.info(f"Backfilling {table}...")
        t1 = time.time()
        if table == "candles":
            n = _backfill_candles(sqlite_con, pg, since_ns)
        elif table == "funding_rates":
            n = _backfill_funding_rates(sqlite_con, pg, since_ns)
        elif table == "market_caps":
            n = _backfill_market_caps(sqlite_con, pg, since_date)
        else:
            continue
        elapsed = time.time() - t1
        log.info(f"  {table}: {n:,} rows inserted in {elapsed:.1f}s")

    total_elapsed = time.time() - t0
    log.info(f"Backfill complete in {total_elapsed:.1f}s")

    pg.close()
    sqlite_con.close()


if __name__ == "__main__":
    main()
