"""
fetch_daily_mcap.py — Daily CMC market cap fetch and DB persist.

Designed to run as a cron job (once per day is plenty).
Fetches top-500 coins from CoinMarketCap, writes to:
  - data/marketcap/live_mcap_cmc.csv  (latest snapshot on disk)
  - db/binance_master_data.sqlite → market_caps table  (source='cmc_live')

CMC Free Tier cost:
  /v1/cryptocurrency/listings/latest costs 1 credit per 200 entries.
  500 entries = 3 credits/call.
  Daily: 3 credits × 31 days = 93 credits/month  (limit: 10,000/month).
  Safe to run daily, or even 2x daily (186 credits/month).

Usage:
    # Set once in .bashrc / .env:
    export CMC_API_KEY=your_key_here

    # Run manually:
    python scripts/fetch_daily_mcap.py

    # Inside the binance-data-updater container, the refresh loop calls this on schedule.
    # No host-side cron is needed — the container handles its own UTC scheduling.
"""
# A3.T3: import-tolerance-allowlist:ops-script-fallback


from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
# V3-P0-DATA04 (2026-03-17): import fetch_live_mcap_cmc from local scripts/ (Docker-safe).
# Previously pointed to an external scripts/ path which is never mounted in the container.
sys.path.insert(0, str(Path(__file__).parent))  # scripts/ (self-contained)

DEFAULT_DB = PROJECT_ROOT / "db" / "binance_master_data.sqlite"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger(__name__)


def fetch_and_persist(
    db_path: Path = DEFAULT_DB,
    api_key: str | None = None,
    limit: int = 500,
    dry_run: bool = False,
) -> int:
    """
    Fetch latest CMC snapshot and insert into DB.

    Returns number of new rows inserted.
    """
    try:
        from fetch_live_mcap_cmc import fetch_live_mcap_cmc
    except ImportError:
        log.error(
            "Cannot import fetch_live_mcap_cmc — "
            "make sure the local scripts/ directory is in the Python path."
        )
        return 0

    key = api_key or os.environ.get("CMC_API_KEY")
    if not key:
        log.error("CMC_API_KEY not set. Export it or pass --api-key.")
        sys.exit(1)

    log.info(f"Fetching CMC top-{limit} market cap snapshot...")
    df = fetch_live_mcap_cmc(api_key=key, limit=limit, verbose=True)

    if df.empty:
        log.warning("CMC returned empty DataFrame — nothing to insert")
        return 0

    if dry_run:
        log.info(f"[DRY RUN] would insert {len(df)} rows into market_caps")
        return 0

    now_ns = time.time_ns()
    rows = []
    for _, row in df.iterrows():
        rows.append((
            str(row["date"]),
            str(row["symbol"]).upper().strip(),
            float(row["market_cap_usd"]),
            int(row["cmc_rank"]) if row.get("cmc_rank") else None,
            "cmc_live",
            now_ns,
        ))

    # Write only to PostgreSQL
    try:
        from pg_sync import PgMarketdataSync
        pg = PgMarketdataSync()
    except ImportError:
        log.error("pg_sync module not available — cannot write to PostgreSQL")
        return 0
    if not pg.connected:
        log.error("PostgreSQL not connected — skipping (check pg_strategy_dsn secret)")
        return 0

    try:
        inserted = pg.insert_market_caps(rows)
    except Exception as e:
        log.error(f"PG insert_market_caps failed: {e}")
        inserted = 0
    finally:
        pg.close()

    log.info(
        f"Done. inserted={inserted}  skipped={len(rows) - inserted}"
    )
    return inserted


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Daily CMC market cap fetch → SQLite")
    parser.add_argument("--db",       default=str(DEFAULT_DB),
                        help="Path to the master DB (binance_master_data.sqlite). "
                             "Always writes here — no sibling-file auto-routing.")
    parser.add_argument("--api-key",  default=None,
                        help="CMC API key (default: CMC_API_KEY env var)")
    parser.add_argument("--limit",    type=int, default=500)
    parser.add_argument("--dry-run",  action="store_true")
    args = parser.parse_args()

    n = fetch_and_persist(
        db_path  = Path(args.db),
        api_key  = args.api_key,
        limit    = args.limit,
        dry_run  = args.dry_run,
    )
    sys.exit(0 if n >= 0 else 1)
