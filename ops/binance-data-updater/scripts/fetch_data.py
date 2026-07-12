#!/usr/bin/env python3
"""
fetch_data.py — Unified data fetcher (W3-006). Replaces 7 separate ccxt scripts.

Uses binance_fetcher.py (direct REST API, zero ccxt dependency).
Writes to PostgreSQL via pg_sync.PgMarketdataSync.

Subcommands:
  candles   — Fetch OHLCV candles (spot or futures, any timeframe)
  funding   — Fetch 8h funding rates
  mcap      — Fetch market cap snapshots (delegates to existing CMC/CG scripts)

Examples (drop-in replacements for old scripts):
  # Was: python scripts/fetch_binance_1h_ohlcv.py --all
  python scripts/fetch_data.py candles --venue binance --timeframe 1h --all

  # Was: python scripts/fetch_binance_5m_ohlcv.py --all --days 30
  python scripts/fetch_data.py candles --venue binance --timeframe 5m --type spot --days 30 --all

  # Was: python scripts/fetch_ohlcv.py --venue binance
  python scripts/fetch_data.py candles --venue binance --timeframe 6h

  # Was: python scripts/fetch_binance_15m_ohlcv.py --all
  python scripts/fetch_data.py candles --venue binance --timeframe 15m --all

  # Was: python scripts/fetch_binance_1d_ohlcv.py --all
  python scripts/fetch_data.py candles --venue binance --timeframe 1d --all

  # Was: python scripts/fetch_funding_rates.py --venue binance
  python scripts/fetch_data.py funding --venue binance

  # CMC / CoinGecko market caps (delegates to existing scripts):
  python scripts/fetch_data.py mcap --source cmc
  python scripts/fetch_data.py mcap --source coingecko
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

# Ensure scripts/ is on path for pg_sync and binance_fetcher imports
_SCRIPTS_DIR = str(Path(__file__).parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

MS_PER_NS = 1_000_000


# ── Logging ──────────────────────────────────────────────────────────────────

def _setup_logging(debug: bool = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )


def _ts(msg: str) -> None:
    """Timestamped print (for compat with old script output format)."""
    print(f"{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} {msg}", flush=True)


# ── PG connection ────────────────────────────────────────────────────────────

def _get_pg():
    """Get PgMarketdataSync instance. Raises on failure (fail-closed)."""
    from pg_sync import PgMarketdataSync
    pg = PgMarketdataSync()
    if not pg.connected:
        raise RuntimeError("PostgreSQL not connected — check pg_strategy_dsn secret")
    return pg


def _pg_last_candle_ms(pg, symbol: str, venue: str, timeframe: str, table: str = "candles") -> int | None:
    """Return last known candle timestamp (ms) from PG, or None."""
    try:
        with pg._conn.cursor() as cur:
            if table == "candles_5m":
                cur.execute(
                    "SELECT EXTRACT(EPOCH FROM MAX(ts)) * 1000 FROM candles_5m "
                    "WHERE symbol = %s AND venue = %s",
                    (symbol, venue),
                )
            else:
                cur.execute(
                    "SELECT EXTRACT(EPOCH FROM MAX(ts)) * 1000 FROM candles "
                    "WHERE symbol = %s AND venue = %s AND timeframe = %s",
                    (symbol, venue, timeframe),
                )
            row = cur.fetchone()
        if row and row[0] is not None:
            return int(row[0])
        return None
    except Exception as e:
        log.warning("[PG] _pg_last_candle_ms(%s, %s): %s", symbol, timeframe, e)
        return None


def _pg_last_funding_ms(pg, symbol: str, venue: str) -> int | None:
    """Return last known funding rate timestamp (ms) from PG, or None."""
    try:
        with pg._conn.cursor() as cur:
            cur.execute(
                "SELECT EXTRACT(EPOCH FROM MAX(ts)) * 1000 FROM funding_rates "
                "WHERE symbol = %s AND venue = %s",
                (symbol, venue),
            )
            row = cur.fetchone()
        if row and row[0] is not None:
            return int(row[0])
        return None
    except Exception as e:
        log.warning("[PG] _pg_last_funding_ms(%s): %s", symbol, e)
        return None


def _pg_existing_symbols(pg, table: str, venue: str, timeframe: str | None = None) -> list[str]:
    """Return sorted list of symbols already present in a PG table."""
    try:
        with pg._conn.cursor() as cur:
            if timeframe and table == "candles":
                cur.execute(
                    "SELECT DISTINCT symbol FROM candles WHERE venue = %s AND timeframe = %s ORDER BY symbol",
                    (venue, timeframe),
                )
            elif table == "candles_5m":
                cur.execute(
                    "SELECT DISTINCT symbol FROM candles_5m WHERE venue = %s ORDER BY symbol",
                    (venue,),
                )
            else:
                cur.execute(
                    "SELECT DISTINCT symbol FROM funding_rates WHERE venue = %s ORDER BY symbol",
                    (venue,),
                )
            return [r[0] for r in cur.fetchall()]
    except Exception as e:
        log.warning("[PG] _pg_existing_symbols: %s", e)
        return []


# ── Symbol resolution ────────────────────────────────────────────────────────

def _resolve_pairs(
    venue: str,
    symbols_filter: list[str] | None,
    all_flag: bool,
    pg,
    table: str,
    timeframe: str | None,
    candle_type: str,
) -> list[tuple[str, str]]:
    """
    Resolve (db_symbol, exchange_symbol) pairs.
    One exchangeInfo call shared across all symbols.
    """
    import binance_fetcher as bf

    market = "spot" if (venue.upper() == "BINANCE" and candle_type == "spot") else "futures"

    if all_flag or symbols_filter:
        # Discover all from exchange (single API call)
        all_pairs = bf.discover_symbols(venue, market=market)
    else:
        all_pairs = None

    if symbols_filter:
        wanted = {s.upper() for s in symbols_filter}
        if all_pairs:
            return [(db, ex) for db, ex in all_pairs if db in wanted]
        # Fallback: construct symbols directly (no discovery call)
        return [(s.upper(), f"{s.upper()}USDT") for s in symbols_filter]

    if all_flag:
        return all_pairs or []

    # Default: update existing symbols in PG
    t = "candles_5m" if (candle_type == "spot" and timeframe == "5m") else "candles"
    existing = _pg_existing_symbols(pg, t, venue.upper(), timeframe)
    if not existing:
        _ts(f"No existing {timeframe} symbols in PG. Use --all to bootstrap.")
        return []

    # Need discovery to map db_symbol → exchange_symbol
    if all_pairs is None:
        all_pairs = bf.discover_symbols(venue, market=market)
    pair_map = {db: ex for db, ex in all_pairs}

    result = []
    for sym in existing:
        if sym in pair_map:
            result.append((sym, pair_map[sym]))
        else:
            # Try direct construction (works for most non-prefixed symbols)
            result.append((sym, f"{sym}USDT"))
    return result


# ── Candles subcommand ──────────────────────────────────────���────────────────

def _candles_up_to_date(last_ms: int, now_ms: int, tf_ms: int, catchup: bool) -> bool:
    """Return True if the DB already holds the latest bar we need for a symbol.

    `last_ms` is the open-timestamp of the newest bar in PG for this symbol.

    Normal (scheduled) mode applies a 10-minute settle grace after each bar
    close: within 10 min of a boundary we do NOT require the just-closed bar
    yet (Binance may still be settling it, and the next scheduled fire will
    pick it up minutes later). Every scheduled fire runs at least 10 min past
    the *candle's* boundary for the low-cadence timeframes (1h at :10, 6h at
    :30, 1d at :45), so the grace never bites them. (This grace is separate from
    binance_fetcher._bar_is_final's few-second settle buffer, which guards the
    insert against clock skew.)

    Catch-up mode (`catchup=True`) drops that grace and requires the last fully
    closed bar unconditionally. This is the whole point of the startup catch-up:
    it exists precisely because a scheduled fire was skipped by a restart, so a
    restart landing seconds after a boundary MUST still pull the just-closed bar
    rather than treating the stale DB as up-to-date. Fetching it is safe —
    binance_fetcher.fetch_candles already excludes the currently-forming bar.
    """
    last_closed_ms = (now_ms // tf_ms) * tf_ms - tf_ms
    if not catchup:
        boundary_grace_ms = 10 * 60 * 1000  # 10 min settle grace after bar close
        ms_since_boundary = now_ms - (now_ms // tf_ms) * tf_ms
        if ms_since_boundary < boundary_grace_ms:
            last_closed_ms -= tf_ms
    return last_ms >= last_closed_ms


def cmd_candles(args) -> int:
    import binance_fetcher as bf

    venue = args.venue.upper()
    timeframe = args.timeframe
    candle_type = args.type
    pg = _get_pg()

    pairs = _resolve_pairs(
        venue, args.symbols, args.all, pg,
        table="candles", timeframe=timeframe, candle_type=candle_type,
    )
    if not pairs:
        pg.close()
        return 2

    # PG target table
    pg_table = "candles_5m" if (candle_type == "spot" and timeframe == "5m") else "candles"

    now_ms = int(time.time() * 1000)
    bootstrap_days = args.days or 400
    default_since_ms = now_ms - bootstrap_days * 24 * 3600 * 1000

    # Open-bar boundary: skip the currently forming bar
    tf_ms = bf.TF_MS.get(timeframe, 3600_000)
    catchup = getattr(args, "catchup", False)

    _ts(f"START venue={venue} timeframe={timeframe} type={candle_type} "
        f"symbols={len(pairs)} table={pg_table} days={bootstrap_days}"
        f"{' catchup=1' if catchup else ''}")

    total_inserted = 0
    t0 = time.time()

    for i, (db_sym, ex_sym) in enumerate(pairs, 1):
        last_ms = _pg_last_candle_ms(pg, db_sym, venue, timeframe, pg_table)

        if last_ms is not None:
            # Check if already up to date (catch-up mode drops the settle grace)
            if _candles_up_to_date(last_ms, now_ms, tf_ms, catchup):
                if i % 100 == 0:
                    log.debug("[%d/%d] %s — up to date", i, len(pairs), db_sym)
                continue
            since_ms = last_ms + 1
        else:
            since_ms = default_since_ms

        try:
            candles = bf.fetch_candles(
                venue, ex_sym, timeframe, since_ms,
                candle_type=candle_type,
            )
        except Exception as exc:
            log.warning("[%d/%d] %s: fetch error: %s", i, len(pairs), db_sym, exc)
            continue

        if not candles:
            continue

        # Convert to pg_sync row format: (symbol, venue, timeframe, candle_type, ts_ns, o, h, l, c, v)
        rows = [
            (db_sym, venue, timeframe, candle_type, ts_ms * MS_PER_NS, o, h, low_px, c, v)
            for ts_ms, o, h, low_px, c, v in candles
        ]

        try:
            inserted = pg.insert_candles(rows)
            total_inserted += inserted
        except Exception as exc:
            log.warning("[%d/%d] %s: PG insert error: %s", i, len(pairs), db_sym, exc)
            continue

        if inserted:
            log.debug("[%d/%d] %s: +%d rows", i, len(pairs), db_sym, inserted)

        if i % 50 == 0:
            _ts(f"PROGRESS {i}/{len(pairs)} inserted={total_inserted}")

    elapsed = time.time() - t0
    _ts(f"END inserted={total_inserted} runtime_s={elapsed:.1f}")
    pg.close()
    return 0


# ── Funding subcommand ───────────────────────────────────────────────────────

def cmd_funding(args) -> int:
    import binance_fetcher as bf

    venue = args.venue.upper()
    pg = _get_pg()

    pairs = _resolve_pairs(
        venue, args.symbols, args.all, pg,
        table="funding_rates", timeframe=None, candle_type="futures",
    )
    # For funding, --all defaults to true if no symbols specified
    if not pairs and not args.symbols:
        pairs = bf.discover_symbols(venue)
    if not pairs:
        pg.close()
        return 2

    now_ms = int(time.time() * 1000)
    max_days = args.days or 90
    cutoff_ms = now_ms - max_days * 24 * 3600 * 1000

    _ts(f"START venue={venue} type=funding symbols={len(pairs)} days={max_days}")

    total_inserted = 0
    t0 = time.time()

    for i, (db_sym, ex_sym) in enumerate(pairs, 1):
        last_ms = _pg_last_funding_ms(pg, db_sym, venue)

        if last_ms is not None:
            age_h = (now_ms - last_ms) / 3_600_000
            if age_h < 7.5:
                continue  # up to date
            since_ms = last_ms
        else:
            since_ms = cutoff_ms

        try:
            rates = bf.fetch_funding_rates(venue, ex_sym, since_ms)
        except Exception as exc:
            log.warning("[%d/%d] %s: fetch error: %s", i, len(pairs), db_sym, exc)
            continue

        if not rates:
            continue

        # Convert to pg_sync row format: (symbol, venue, ts_ns, rate)
        rows = [(db_sym, venue, ts_ms * MS_PER_NS, rate) for ts_ms, rate in rates]

        try:
            inserted = pg.insert_funding_rates(rows)
            total_inserted += inserted
        except Exception as exc:
            log.warning("[%d/%d] %s: PG insert error: %s", i, len(pairs), db_sym, exc)
            continue

        if inserted:
            log.debug("[%d/%d] %s: +%d rows", i, len(pairs), db_sym, inserted)

        if i % 50 == 0:
            _ts(f"PROGRESS {i}/{len(pairs)} inserted={total_inserted}")

    elapsed = time.time() - t0
    _ts(f"END inserted={total_inserted} runtime_s={elapsed:.1f}")
    pg.close()
    return 0


# ── Market cap subcommand (delegates to existing scripts) ────────────────────

def cmd_mcap(args) -> int:
    """
    Delegate to the existing market cap scripts — they're self-contained and
    have their own API key handling, error recovery, and PG writes.
    """
    source = args.source.lower()
    if source == "cmc":
        _ts("Delegating to fetch_daily_mcap.py")
        try:
            from fetch_daily_mcap import fetch_and_persist
            n = fetch_and_persist(dry_run=args.dry_run)
            _ts(f"CMC: inserted={n}")
            return 0
        except Exception as exc:
            _ts(f"CMC failed: {exc}")
            return 1

    elif source == "coingecko":
        _ts("Delegating to fetch_daily_mcap_cg.py")
        try:
            from fetch_daily_mcap_cg import main as cg_main
            return cg_main()
        except Exception as exc:
            _ts(f"CoinGecko failed: {exc}")
            return 1

    else:
        _ts(f"Unknown mcap source: {source}. Use 'cmc' or 'coingecko'.")
        return 2


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Unified data fetcher — candles, funding rates, market caps (no ccxt)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--debug", action="store_true", help="Enable DEBUG logging")
    sub = parser.add_subparsers(dest="command", required=True)

    # ── candles ──
    p_candles = sub.add_parser("candles", help="Fetch OHLCV candles")
    p_candles.add_argument("--venue", default="binance", choices=["binance", "bybit"],
                           help="Exchange (default: binance)")
    p_candles.add_argument("--timeframe", "-t", required=True,
                           choices=["5m", "15m", "1h", "4h", "6h", "1d"],
                           help="Candle timeframe")
    p_candles.add_argument("--type", default="futures", choices=["futures", "spot"],
                           help="Market type (default: futures)")
    p_candles.add_argument("--symbols", nargs="+", metavar="SYM",
                           help="Only fetch these base symbols (e.g. BTC ETH SOL)")
    p_candles.add_argument("--all", action="store_true",
                           help="Auto-discover all active symbols from exchange")
    p_candles.add_argument("--days", type=int, default=400,
                           help="Bootstrap backfill window for new symbols (default: 400)")
    p_candles.add_argument("--dry-run", action="store_true",
                           help="Show what would be fetched (not implemented yet)")
    p_candles.add_argument("--catchup", action="store_true",
                           help="Drop the 10-min post-boundary settle grace so the "
                                "just-closed bar is fetched even seconds after its "
                                "close. Used by the updater's startup catch-up to "
                                "close gaps left by a restart that skipped a "
                                "scheduled fire.")
    p_candles.set_defaults(func=cmd_candles)

    # ── funding ──
    p_funding = sub.add_parser("funding", help="Fetch funding rates")
    p_funding.add_argument("--venue", default="binance", choices=["binance", "bybit"],
                           help="Exchange (default: binance)")
    p_funding.add_argument("--symbols", nargs="+", metavar="SYM",
                           help="Only fetch these base symbols")
    p_funding.add_argument("--all", action="store_true",
                           help="Auto-discover all active symbols")
    p_funding.add_argument("--days", type=int, default=90,
                           help="Backfill window for new symbols (default: 90)")
    p_funding.add_argument("--dry-run", action="store_true")
    p_funding.set_defaults(func=cmd_funding)

    # ── mcap ──
    p_mcap = sub.add_parser("mcap", help="Fetch market cap snapshots")
    p_mcap.add_argument("--source", required=True, choices=["cmc", "coingecko"],
                        help="Data source")
    p_mcap.add_argument("--dry-run", action="store_true")
    p_mcap.set_defaults(func=cmd_mcap)

    # ── Parse and dispatch ──
    args = parser.parse_args()
    _setup_logging(args.debug)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
