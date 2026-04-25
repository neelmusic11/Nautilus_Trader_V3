"""
fetch_live_mcap_cmc.py — Fetch live market cap from CoinMarketCap API
======================================================================

Replaces the static cmc_mcap.csv with a live API call for dry-run / live trading.
Returns a DataFrame in the same format as the historical CSV so it drops in
directly with `load_coingecko_mcap()` and all variant scripts.

Output format (identical to data/marketcap/cmc_mcap.csv):
    date (YYYY-MM-DD)  symbol  market_cap_usd  cmc_rank

Usage:
    # One-off fetch (prints table):
    python scripts/fetch_live_mcap_cmc.py

    # In strategy code (dry run / live):
    from scripts.fetch_live_mcap_cmc import fetch_live_mcap_cmc
    mcap_df = fetch_live_mcap_cmc(api_key="YOUR_KEY")

    # Or read from env variable (recommended):
    export CMC_API_KEY=your_key_here
    mcap_df = fetch_live_mcap_cmc()

API: CoinMarketCap Pro (https://pro-api.coinmarketcap.com)
Plan: Basic (free) — 333 calls/day, 30 calls/min
      /v1/cryptocurrency/listings/latest costs 1 credit per 200 results.
      Top-500 = 3 credits. Called once/month → well within limits.

Setup:
    1. Register at https://coinmarketcap.com/api/ (free, no credit card)
    2. Copy API key from dashboard
    3. Set env variable: export CMC_API_KEY=your_key_here
       Or pass api_key= directly to fetch_live_mcap_cmc()

Symbol mapping:
    CMC returns uppercase tickers (BTC, ETH, SOL...) which match our exchange
    symbols directly. A small manual override table handles known mismatches
    (e.g. CMC "MATIC" → exchange "POL", CMC "MIOTA" → exchange "IOTA").
"""

import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
import pandas as pd

# ── Config ─────────────────────────────────────────────────────────────────────

CMC_API_BASE = "https://pro-api.coinmarketcap.com"
CMC_LISTINGS = "/v1/cryptocurrency/listings/latest"

# How many coins to fetch — top 500 comfortably covers our 103–200 pair universe.
# Each page is 200 results; 500 = 3 API credits (within 333/day Basic limit).
FETCH_LIMIT = 500

# CMC symbol → exchange symbol overrides (where they differ)
# Add to this table as you encounter mismatches.
SYMBOL_OVERRIDES = {
    "MATIC":  "POL",      # Polygon rebranded
    "MIOTA":  "IOTA",
    "LUNA2":  "LUNA",     # Post-collapse Terra 2.0
    "WBTC":   None,       # Wrapped BTC — not a futures pair, skip
    "WETH":   None,       # Wrapped ETH — not a futures pair, skip
    "STETH":  None,       # Lido stETH — not a futures pair, skip
    "WEETH":  None,
    "WSTETH": None,
}

# Path to append/update the live snapshot in the existing CSV (optional)
DATA_DIR     = Path(__file__).parent.parent / "data" / "marketcap"
LIVE_CSV     = DATA_DIR / "live_mcap_cmc.csv"     # standalone live file
HIST_CSV     = DATA_DIR / "cmc_mcap.csv"          # historical file (not modified)


# ── Core fetch ─────────────────────────────────────────────────────────────────

def fetch_live_mcap_cmc(
    api_key: str | None = None,
    limit: int = FETCH_LIMIT,
    append_to_hist: bool = False,
    verbose: bool = True,
) -> pd.DataFrame:
    """
    Fetch current market cap rankings from CoinMarketCap API.

    Parameters
    ----------
    api_key : str, optional
        CMC API key. Falls back to CMC_API_KEY environment variable.
    limit : int
        Number of coins to fetch (default 500; Basic plan can handle).
    append_to_hist : bool
        If True, appends today's snapshot to data/marketcap/cmc_mcap.csv
        so it seamlessly extends the historical CSV. Useful for keeping
        the backtest data fresh without re-downloading everything.
    verbose : bool
        Print progress and summary.

    Returns
    -------
    pd.DataFrame with columns: date, symbol, market_cap_usd, cmc_rank
        date = today (UTC), same format as historical CSV.
        Ready to pass directly to load_coingecko_mcap() or any variant.
    """
    key = api_key or os.environ.get("CMC_API_KEY")
    if not key:
        raise ValueError(
            "CoinMarketCap API key not provided.\n"
            "  Option 1: export CMC_API_KEY=your_key_here\n"
            "  Option 2: fetch_live_mcap_cmc(api_key='your_key')\n"
            "  Get a free key at: https://coinmarketcap.com/api/"
        )

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if verbose:
        print(f"Fetching CMC market cap (top {limit})  date={today_str} ...")

    # CMC API paginates at 5000 max per call, so one call covers our limit.
    headers = {
        "Accepts":        "application/json",
        "X-CMC_PRO_API_KEY": key,
    }
    params = {
        "start":          "1",
        "limit":          str(limit),
        "convert":        "USD",
        "sort":           "market_cap",
        "sort_dir":       "desc",
        "cryptocurrency_type": "all",
    }

    _retries = 3
    for _attempt in range(1, _retries + 1):
        resp = requests.get(
            CMC_API_BASE + CMC_LISTINGS,
            headers=headers,
            params=params,
            timeout=30,
        )
        if resp.status_code == 429:
            wait = 2 ** _attempt
            if verbose:
                print(f"  CMC rate limit (attempt {_attempt}/{_retries}), waiting {wait}s...")
            time.sleep(wait)
            continue
        break

    if resp.status_code == 401:
        raise ValueError("CMC API key invalid or expired. Check your key.")
    if resp.status_code == 429:
        raise RuntimeError(
            "CMC API rate limit hit after retries. Basic plan: 333 calls/day, 30/min.\n"
            "Wait a minute and retry, or upgrade your plan."
        )
    resp.raise_for_status()

    payload = resp.json()
    if payload.get("status", {}).get("error_code", 0) != 0:
        raise RuntimeError(
            f"CMC API error: {payload['status'].get('error_message', 'unknown')}"
        )

    rows = []
    skipped = 0
    for coin in payload.get("data", []):
        raw_sym = coin.get("symbol", "").upper().strip()

        # Apply override table
        exchange_sym = SYMBOL_OVERRIDES.get(raw_sym, raw_sym)
        if exchange_sym is None:
            skipped += 1
            continue

        mcap = coin.get("quote", {}).get("USD", {}).get("market_cap")
        if mcap is None or mcap <= 0:
            skipped += 1
            continue

        rows.append({
            "date":           today_str,
            "symbol":         exchange_sym,
            "market_cap_usd": float(mcap),
            "cmc_rank":       int(coin.get("cmc_rank", 0)),
        })

    if not rows:
        raise RuntimeError("CMC returned no valid data rows. Check your API key and quota.")

    df = pd.DataFrame(rows, columns=["date", "symbol", "market_cap_usd", "cmc_rank"])
    df = df.sort_values("cmc_rank").reset_index(drop=True)

    if verbose:
        print(f"  Fetched {len(df)} coins  (skipped {skipped} wrapped/zero-cap)")
        print(f"  Top 10 by market cap:")
        for _, row in df.head(10).iterrows():
            print(f"    #{int(row['cmc_rank']):>3}  {row['symbol']:<10}  "
                  f"${row['market_cap_usd']/1e9:>8.1f}B")

    # Save standalone live snapshot
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(LIVE_CSV, index=False)
    if verbose:
        print(f"  Saved → {LIVE_CSV}")

    # Optionally extend the historical CSV so it stays current
    if append_to_hist and HIST_CSV.exists():
        hist = pd.read_csv(HIST_CSV)
        # Drop any existing entry for today to avoid duplicates
        hist = hist[hist["date"] != today_str]
        # Append today's rows (may not have cmc_rank column in older hist CSV)
        append_cols = [c for c in ["date", "symbol", "market_cap_usd", "cmc_rank"]
                       if c in hist.columns or c in df.columns]
        combined = pd.concat([hist, df[append_cols]], ignore_index=True)
        combined.to_csv(HIST_CSV, index=False)
        if verbose:
            print(f"  Appended today's snapshot to {HIST_CSV}")

    return df


# ── Strategy integration helper ─────────────────────────────────────────────

def load_mcap_with_live_fallback(
    api_key: str | None = None,
    max_hist_age_days: int = 35,
    verbose: bool = True,
) -> pd.DataFrame | None:
    """
    Drop-in replacement for load_coingecko_mcap() that works for dry runs.

    Logic:
      1. If historical CSV exists AND has data within max_hist_age_days → use it
         (covers backtests that have the full 2013-2026 history downloaded)
      2. If historical CSV is stale (or missing) AND api_key / CMC_API_KEY set
         → fetch live from CoinMarketCap, return that
      3. If no key available → return None (falls back to approx market cap)

    Parameters
    ----------
    max_hist_age_days : int
        How many days old the historical CSV can be before triggering a live fetch.
        Default 35 (slightly more than one month, so a monthly rebalance always
        has fresh-enough data from the previous fetch).
    """
    from datetime import date as date_cls

    today = date_cls.today()

    # Check historical CSV freshness
    for csv_path in [HIST_CSV, DATA_DIR / "live_mcap_cmc.csv", DATA_DIR / "coingecko_mcap.csv"]:
        if csv_path.exists():
            df = pd.read_csv(csv_path)
            if "date" not in df.columns or "market_cap_usd" not in df.columns:
                continue
            df["date"] = df["date"].astype(str)
            latest_date_str = df["date"].max()
            try:
                latest = date_cls.fromisoformat(latest_date_str)
                age_days = (today - latest).days
                if age_days <= max_hist_age_days:
                    if verbose:
                        print(f"  Market cap: {csv_path.name} "
                              f"({df['symbol'].nunique()} symbols, latest={latest_date_str}, "
                              f"age={age_days}d)")
                    return df
            except (ValueError, TypeError):
                continue

    # Historical data is stale or missing — try live API
    key = api_key or os.environ.get("CMC_API_KEY")
    if key:
        if verbose:
            print("  Historical market cap data stale/missing — fetching live from CMC API...")
        try:
            return fetch_live_mcap_cmc(api_key=key, verbose=verbose)
        except Exception as e:
            print(f"  WARNING: CMC live fetch failed: {e}")
            print("  Falling back to approx market cap (price × circulating supply).")
            return None
    else:
        if verbose:
            print("  No CMC_API_KEY set and historical data stale. "
                  "Using approx market cap fallback.")
        return None


# ── CLI ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Fetch live CMC market cap snapshot")
    parser.add_argument(
        "--api-key", default=None,
        help="CMC API key (default: reads CMC_API_KEY env var)",
    )
    parser.add_argument(
        "--limit", type=int, default=FETCH_LIMIT,
        help=f"Number of coins to fetch (default: {FETCH_LIMIT})",
    )
    parser.add_argument(
        "--append-to-hist", action="store_true",
        help="Append today's snapshot to data/marketcap/cmc_mcap.csv",
    )
    args = parser.parse_args()

    try:
        df = fetch_live_mcap_cmc(
            api_key=args.api_key,
            limit=args.limit,
            append_to_hist=args.append_to_hist,
        )
        print(f"\nDone. {len(df)} rows. Ready to use as mcap_df in any variant.")
    except ValueError as e:
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\nUnexpected error: {e}", file=sys.stderr)
        sys.exit(1)
