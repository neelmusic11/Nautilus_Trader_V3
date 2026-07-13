"""
fetch_listing_dates.py — Populate instruments.listing_date from Binance Futures onboardDate.

Single source: GET /fapi/v1/exchangeInfo (one unauthenticated call, ~1s).
Each USD-M perp entry carries an `onboardDate` (millis UTC) which is the
canonical "first tradeable on Binance" timestamp for that symbol's USDT
perp listing.

N-08 reuses this value as the age source for BOTH SPOT and FUTURES
strategies' RC1 filter — the user's chosen design: a coin with a Binance
USDT-perp listing older than 12 months is "established enough" to trade
on either venue. Symbols on Binance SPOT but with no USDT-perp (some
smaller coins) won't have a row here — the caller falls back to candles
MIN(ts) for them.

Cadence: weekly is plenty (onboardDate doesn't change once set).

Usage:
    python scripts/fetch_listing_dates.py
    python scripts/fetch_listing_dates.py --dry-run

Writes to PG instruments(symbol, venue, listing_date) via
pg_sync.PgMarketdataSync.upsert_instrument_listing_dates.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import logging
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from pg_sync import PgMarketdataSync

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("fetch_listing_dates")

FUTURES_EXCHANGE_INFO = "https://fapi.binance.com/fapi/v1/exchangeInfo"


def fetch_futures_onboard_dates() -> list[tuple[str, str, _dt.date]]:
    """Return [(base_symbol, venue, listing_date)] for all USDT perps.

    Base symbol is stripped of the USDT suffix to match the convention
    used by ``candles_5m`` and ``discover_symbols_from_pg`` (BTC, not BTCUSDT).
    """
    log.info(f"GET {FUTURES_EXCHANGE_INFO}")
    resp = requests.get(FUTURES_EXCHANGE_INFO, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    rows: list[tuple[str, str, _dt.date]] = []
    skipped_non_usdt = 0
    skipped_no_onboard = 0
    for s in data.get("symbols", []):
        symbol_full = s["symbol"]
        # USDT-quoted perps only; matches the universe S2/S3/S7/S8/S11 trade.
        if not symbol_full.endswith("USDT"):
            skipped_non_usdt += 1
            continue
        base = symbol_full[:-4]  # 'BTCUSDT' -> 'BTC'
        onboard_ms = s.get("onboardDate")
        if onboard_ms is None or int(onboard_ms) <= 0:
            skipped_no_onboard += 1
            continue
        # onboardDate is millis UTC; date-only is sufficient for an age filter.
        listing_date = _dt.datetime.utcfromtimestamp(int(onboard_ms) / 1000.0).date()
        rows.append((base, "BINANCE", listing_date))

    log.info(
        f"Parsed {len(rows)} symbols (skipped {skipped_non_usdt} non-USDT, "
        f"{skipped_no_onboard} missing onboardDate)"
    )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Populate instruments.listing_date from Binance Futures.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch + log; do not write to PG.")
    args = parser.parse_args()

    try:
        rows = fetch_futures_onboard_dates()
    except Exception as exc:
        log.error(f"fetch failed: {exc}")
        return 1

    if not rows:
        log.warning("No rows to upsert — exit 2")
        return 2

    # Sample for visibility
    sample = sorted(rows, key=lambda r: r[2])[:5]
    log.info("Earliest 5 listings:")
    for sym, venue, dt in sample:
        log.info(f"  {sym} ({venue}) listed {dt}")

    if args.dry_run:
        log.info(f"[DRY-RUN] would upsert {len(rows)} instruments")
        return 0

    # PgMarketdataSync() resolves the canonical marketdata DSN itself (AUD-025,
    # via pg_sync.read_dsn) and raises fail-closed on a missing/bad DSN — the
    # same no-arg construction every sibling script uses. Passing `dsn` here was
    # the bug: __init__ takes no positional args, so the weekly listing-date
    # refresh crashed with "takes 1 positional argument but 2 were given" and
    # instruments.listing_status was never populated.
    try:
        pg = PgMarketdataSync()
    except Exception as exc:
        log.error(f"Marketdata PG connection failed — abort: {exc}")
        return 1
    try:
        inserted = pg.upsert_instrument_listing_dates(rows)
        log.info(f"upserted {inserted} instruments rows")
    finally:
        pg.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
