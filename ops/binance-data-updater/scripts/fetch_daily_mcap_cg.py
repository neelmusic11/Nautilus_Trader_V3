"""
fetch_daily_mcap_cg.py — Daily CoinGecko market cap snapshot (free-tier safe).

Fetches today's market cap rankings from CoinGecko /coins/markets
(top 750 coins, 3 API calls) and writes to the market_caps table
with source='coingecko'.

Why /coins/markets instead of /market_chart/range:
  - Returns current market caps for top-N coins in ONE call per 250 coins
  - Free tier: 30 calls/min → 3 calls = done in <10 seconds
  - /market_chart/range needs 1 call per coin (3000+ calls = 2.5 hours)
  - We only need TODAY's snapshot going forward

Source priority (when load_mcap reads back):
  coingecko (this script) > cmc_live > hist_csv

For historical dates before CoinGecko coverage (before 2025-03-16):
  CMC hist_csv is used automatically by load_mcap's merged query.

Usage:
  python scripts/fetch_daily_mcap_cg.py
  python scripts/fetch_daily_mcap_cg.py --db /path/to/binance_master_data.sqlite
  python scripts/fetch_daily_mcap_cg.py --dry-run   # preview, no writes
  python scripts/fetch_daily_mcap_cg.py --pages 5   # top 1250 coins

DB schema required (S6 market_caps schema):
  date TEXT, symbol TEXT, market_cap_usd REAL, cmc_rank INT, source TEXT, ...
  UNIQUE(date, symbol, source)
"""
# A3.T3: import-tolerance-allowlist:ops-script-fallback

from __future__ import annotations

import argparse
import os
import time
from datetime import date
from pathlib import Path

import requests

# ── Config ─────────────────────────────────────────────────────────────────────

# V3-P1-SEC02 (2026-03-17): hardcoded fallback key removed; explicit fail if missing.
# Previously defaulted to the literal demo key — if CG_API_KEY was unset in the
# environment, the script silently used the hardcoded key (which could be revoked).
# CG_API_KEY is loaded from the cg_api_key Docker secret by the refresh loop.
CG_API_KEY   = os.environ.get("CG_API_KEY", "")
if not CG_API_KEY:
    import sys as _sys
    print(
        "ERROR: CG_API_KEY environment variable not set. "
        "Add it to .env or /etc/environment then restart the container.",
        file=_sys.stderr,
    )
    _sys.exit(1)
_CG_HEADERS  = {"x-cg-demo-api-key": CG_API_KEY}
BASE_URL     = "https://api.coingecko.com/api/v3"
CALL_DELAY   = 2.5     # seconds between pages (Demo free tier = 30 calls/min)
PAGES        = 3       # 3 × 250 = top 750 coins (covers full trading universe)
PER_PAGE     = 250     # CoinGecko max per page
SOURCE_TAG   = "coingecko"

# ── CoinGecko fetch ────────────────────────────────────────────────────────────

def _fetch_page(page: int) -> list[dict]:
    """
    Fetch one page of /coins/markets (250 coins per page, sorted by market cap desc).
    Returns list of {id, symbol, market_cap_rank, current_price, market_cap}.
    """
    url    = f"{BASE_URL}/coins/markets"
    params = {
        "vs_currency": "usd",
        "order":       "market_cap_desc",
        "per_page":    PER_PAGE,
        "page":        page,
        "sparkline":   "false",
    }
    for attempt in range(4):
        try:
            resp = requests.get(url, params=params, headers=_CG_HEADERS, timeout=20)
            if resp.status_code == 429:
                wait = 70 if attempt == 0 else 120
                print(f"  [rate limit] waiting {wait}s before retry {attempt+1}...")
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            print(f"  [error page {page} attempt {attempt+1}]: {e}")
            time.sleep(10)
    return []


def fetch_all_pages(pages: int) -> list[dict]:
    """Fetch `pages` pages and return combined list."""
    results = []
    for p in range(1, pages + 1):
        print(f"  Fetching page {p}/{pages} (coins {(p-1)*PER_PAGE+1}–{p*PER_PAGE})...")
        rows = _fetch_page(p)
        if not rows:
            print(f"  No data on page {p} — stopping.")
            break
        results.extend(rows)
        if p < pages:
            time.sleep(CALL_DELAY)
    return results


# ── Write to PG ────────────────────────────────────────────────────────────────

def write_snapshot_pg(
    pg,
    rows:  list[dict],
    today: str,
    dry_run: bool = False,
) -> int:
    """
    Write today's CoinGecko market cap snapshot to PostgreSQL.
    Returns number of rows written (or would-write in dry_run).
    """
    records = []
    for coin in rows:
        raw_sym = coin.get("symbol", "")
        mcap    = coin.get("market_cap")
        rank    = coin.get("market_cap_rank")
        if not raw_sym or not mcap:
            continue
        symbol = raw_sym.strip().upper()
        # PgMarketdataSync.insert_market_caps expects (date, symbol, mcap, source)
        records.append((today, symbol, float(mcap), SOURCE_TAG))

    if dry_run:
        print(f"\n  [dry-run] would write {len(records)} rows to market_caps for {today}")
        for sym, mcap, _src in [(r[1], r[2], r[3]) for r in records[:10]]:
            print(f"    {sym:<12}  mcap ${mcap/1e9:.2f}B")
        print(f"    ... and {max(0, len(records)-10)} more")
        return len(records)

    inserted = pg.insert_market_caps(records)
    return inserted


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Daily CoinGecko market cap snapshot → PostgreSQL")
    parser.add_argument(
        "--pages", type=int, default=PAGES,
        help=f"Number of pages to fetch (250 coins/page, default: {PAGES})",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Fetch and print without writing to DB",
    )
    parser.add_argument(
        "--date", default=str(date.today()),
        help="Date to record snapshot for (YYYY-MM-DD, default: today)",
    )
    # --db kept for backwards-compat with existing cron entries; value is ignored
    parser.add_argument("--db", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()

    today   = args.date
    dry_run = args.dry_run

    print(f"{'='*60}")
    print(f"  CoinGecko Daily MCap Fetch  [{today}]")
    print(f"{'='*60}")
    print(f"  Pages  : {args.pages}  ({args.pages * PER_PAGE} coins max)")
    print(f"  Source : {SOURCE_TAG}")
    print(f"  DryRun : {dry_run}")
    print()

    if not dry_run:
        try:
            from pg_sync import PgMarketdataSync
            pg = PgMarketdataSync()
        except ImportError:
            print("  ERROR: pg_sync module not available — cannot write to PostgreSQL")
            return
        if not pg.connected:
            print("  ERROR: PostgreSQL not connected — skipping (check pg_strategy_dsn secret)")
            return

        # Check if already fetched today
        try:
            with pg._conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM market_caps WHERE date = %s AND source = %s",
                    (today, SOURCE_TAG),
                )
                existing = cur.fetchone()[0]
            if existing > 0:
                print(f"  Already have {existing} CoinGecko rows for {today} — skipping.")
                pg.close()
                return
        except Exception as e:
            print(f"  WARNING: could not check for existing rows: {e} — proceeding")
    else:
        pg = None

    # Fetch
    coins = fetch_all_pages(args.pages)
    if not coins:
        print("  ERROR: No data returned from CoinGecko. Check API key and rate limits.")
        return

    print(f"\n  Fetched {len(coins)} coins total.")

    if not dry_run and pg is not None:
        n = write_snapshot_pg(pg, coins, today, dry_run=False)
        pg.close()
        print(f"  Written {n} rows to market_caps  source={SOURCE_TAG}  date={today}")
    else:
        write_snapshot_pg(None, coins, today, dry_run=True)  # type: ignore[arg-type]

    print("\n  Done.")


if __name__ == "__main__":
    main()
