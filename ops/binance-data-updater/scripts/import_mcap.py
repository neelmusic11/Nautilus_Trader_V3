"""
import_mcap.py — Import market cap data into SQLite market_caps table.

Sources supported:
    1. Historical CoinGecko CSV  (data/marketcap/coingecko_mcap.csv)
    2. Historical CMC CSV        (data/marketcap/cmc_mcap.csv)
    3. Live CMC API snapshot     (data/marketcap/live_mcap_cmc.csv or fetched fresh)

Idempotent: uses INSERT OR IGNORE — safe to re-run.

Usage:
    # Import all local CSVs (no API call)
    python scripts/import_mcap.py

    # Import + fetch fresh live CMC snapshot (requires CMC_API_KEY)
    python scripts/import_mcap.py --fetch-live

    # Import specific CSV file
    python scripts/import_mcap.py --file /path/to/cmc_mcap.csv --source hist_csv

    # Dry run
    python scripts/import_mcap.py --dry-run
"""
# A3.T3: import-tolerance-allowlist:ops-script-fallback


from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).parent.parent
DEFAULT_DB   = PROJECT_ROOT / "db" / "binance_master_data.sqlite"
DATA_DIR     = PROJECT_ROOT.parent / "data" / "marketcap"

# Maps CSV filename → source label in the DB
KNOWN_CSVS = {
    "cmc_mcap.csv":           "hist_csv",
    "coingecko_mcap.csv":     "hist_csv",
    "live_mcap_cmc.csv":      "cmc_live",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger(__name__)


def import_csv(
    con: sqlite3.Connection,
    csv_path: Path,
    source: str,
    dry_run: bool = False,
) -> tuple[int, int]:
    """
    Read a market cap CSV and insert into market_caps table.

    Expected columns: date, symbol, market_cap_usd  [, cmc_rank]
    Returns (inserted, skipped).
    """
    df = pd.read_csv(csv_path)

    required = {"date", "symbol", "market_cap_usd"}
    if not required.issubset(df.columns):
        log.error(f"  {csv_path.name}: missing columns {required - set(df.columns)}")
        return 0, 0

    df["date"] = df["date"].astype(str).str[:10]  # keep YYYY-MM-DD only
    df = df[df["market_cap_usd"] > 0].copy()

    if "cmc_rank" not in df.columns:
        df["cmc_rank"] = None

    log.info(f"  {csv_path.name}  → source='{source}'  rows={len(df)}")

    if dry_run:
        log.info(f"  [DRY RUN] would insert up to {len(df)} rows")
        return 0, len(df)

    now_ns = time.time_ns()
    rows = [
        (
            str(row["date"]),
            str(row["symbol"]).upper().strip(),
            float(row["market_cap_usd"]),
            int(row["cmc_rank"]) if pd.notna(row.get("cmc_rank")) else None,
            source,
            now_ns,
        )
        for _, row in df.iterrows()
    ]

    before = con.execute("SELECT COUNT(*) FROM market_caps").fetchone()[0]
    con.executemany(
        """INSERT OR IGNORE INTO market_caps
           (date, symbol, market_cap_usd, cmc_rank, source, imported_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        rows,
    )
    con.commit()
    after   = con.execute("SELECT COUNT(*) FROM market_caps").fetchone()[0]
    inserted = after - before
    skipped  = len(rows) - inserted
    return inserted, skipped


def run_import(
    db_path: Path,
    fetch_live: bool = False,
    single_file: Path | None = None,
    source_override: str | None = None,
    dry_run: bool = False,
    cmc_api_key: str | None = None,
) -> None:
    if not db_path.exists():
        log.error(f"DB not found: {db_path}  (run init_db.py first)")
        sys.exit(1)

    con = sqlite3.connect(db_path)
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")

    total_ins = total_skip = 0

    if single_file is not None:
        source = source_override or KNOWN_CSVS.get(single_file.name, "hist_csv")
        ins, skip = import_csv(con, single_file, source, dry_run)
        total_ins += ins
        total_skip += skip

    elif fetch_live:
        # Fetch fresh live snapshot from CMC API
        import os
        sys.path.insert(0, str(PROJECT_ROOT.parent / "scripts"))
        try:
            from fetch_live_mcap_cmc import fetch_live_mcap_cmc
        except ImportError:
            log.error("Could not import fetch_live_mcap_cmc — check scripts/ path")
            sys.exit(1)
        key = cmc_api_key or os.environ.get("CMC_API_KEY")
        if not key:
            log.error("CMC_API_KEY not set — cannot fetch live data")
            sys.exit(1)
        log.info("Fetching live CMC snapshot...")
        live_df = fetch_live_mcap_cmc(api_key=key, verbose=True)
        # Save to temp path for import
        tmp = DATA_DIR / "live_mcap_cmc.csv"
        live_df.to_csv(tmp, index=False)
        ins, skip = import_csv(con, tmp, "cmc_live", dry_run)
        total_ins += ins
        total_skip += skip

    else:
        # Import all known local CSVs
        # Look in local data/marketcap/
        search_dirs = [DATA_DIR, PROJECT_ROOT / "data" / "marketcap"]
        for d in search_dirs:
            if not d.exists():
                continue
            for fname, source in KNOWN_CSVS.items():
                fpath = d / fname
                if fpath.exists():
                    ins, skip = import_csv(con, fpath, source, dry_run)
                    total_ins += ins
                    total_skip += skip

    con.close()
    log.info(f"Done.  inserted={total_ins}  skipped={total_skip}")

    # Print coverage summary
    if not dry_run:
        con2 = sqlite3.connect(db_path)
        try:
            rows = con2.execute(
                "SELECT source, first_date, last_date, n_dates, n_symbols, total_rows "
                "FROM mcap_coverage ORDER BY source"
            ).fetchall()
        finally:
            con2.close()
        if rows:
            log.info(f"\n  {'Source':<25} {'First':<12} {'Last':<12} "
                     f"{'Dates':>6} {'Symbols':>8} {'Rows':>8}")
            log.info(f"  {'-'*25} {'-'*12} {'-'*12} {'-'*6} {'-'*8} {'-'*8}")
            for r in rows:
                log.info(f"  {r[0]:<25} {r[1]:<12} {r[2]:<12} "
                         f"{r[3]:>6} {r[4]:>8} {r[5]:>8}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import market cap data into SQLite")
    parser.add_argument("--db",           default=str(DEFAULT_DB),
                        help="Path to the master DB (binance_master_data.sqlite). "
                             "Always uses this DB — no sibling-file auto-routing.")
    parser.add_argument("--fetch-live",   action="store_true",
                        help="Fetch fresh live snapshot from CMC API before importing")
    parser.add_argument("--file",         default=None,
                        help="Import a single CSV file")
    parser.add_argument("--source",       default=None,
                        help="Source label for --file (default: inferred from filename)")
    parser.add_argument("--cmc-api-key",  default=None,
                        help="CMC API key (default: CMC_API_KEY env var)")
    parser.add_argument("--dry-run",      action="store_true")
    args = parser.parse_args()

    run_import(
        db_path       = Path(args.db),
        fetch_live    = args.fetch_live,
        single_file   = Path(args.file) if args.file else None,
        source_override = args.source,
        dry_run       = args.dry_run,
        cmc_api_key   = args.cmc_api_key,
    )
