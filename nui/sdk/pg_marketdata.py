"""
pg_marketdata.py — PostgreSQL market data reads for all strategies.

Replaces SQLite reads in S6, S1, and S11 strategies.
All functions accept `dsn` as the first argument (the PG DSN string).
They raise on failure so strategy startup logs clearly if data cannot be loaded.

PG schema notes:
  candles:       ts (timestamptz), symbol, venue, timeframe, open, high, low, close, volume, listing_status
  candles_5m:    ts (timestamptz), symbol, venue, open, high, low, close, volume, listing_status
  funding_rates: ts (timestamptz), symbol, venue, rate
  market_caps:   date (date), symbol, market_cap_usd (bigint), source

ts_ns convention: PG stores ts as timestamptz; strategies expect int nanoseconds.
Conversion: int(ts.timestamp() * 1e9)  (aware datetime → unix ns)
"""
# A3.T3: import-tolerance-allowlist:multi-topology-sdk — `.dsn` three-form fallback

from __future__ import annotations

import logging
from datetime import timezone

import pandas as pd

log = logging.getLogger(__name__)

try:
    import psycopg2
    _PSYCOPG2_AVAILABLE = True
except ImportError:
    _PSYCOPG2_AVAILABLE = False


def _connect(dsn: str):
    """Open and return a psycopg2 connection. Raises on failure."""
    if not _PSYCOPG2_AVAILABLE:
        raise RuntimeError("psycopg2 not installed — cannot read from PostgreSQL")
    return psycopg2.connect(
        dsn,
        connect_timeout=3,
        options="-c statement_timeout=10000",
    )


def _ts_to_ns(ts) -> int:
    """Convert a psycopg2 datetime (aware) to integer nanoseconds."""
    if ts is None:
        return 0
    # ts is a datetime.datetime with tzinfo set by psycopg2
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return int(ts.timestamp() * 1_000_000_000)


# ─────────────────────────────────────────────────────────────────────────────
# S6 — AdaptiveTrend V11 HO
# ─────────────────────────────────────────────────────────────────────────────

def load_candles_warmup(
    dsn: str,
    symbols: list[str],
    venue: str,
    timeframe: str,
    max_bars: int,
) -> dict[str, pd.DataFrame]:
    """
    Load recent OHLCV bars per symbol for strategy buffer warm-up.

    Returns {symbol: DataFrame} with columns [ts_ns, open, high, low, close, volume].
    ts_ns is int nanoseconds (matches existing buffer append code).
    Each symbol limited to max_bars rows, ordered oldest-first.
    """
    if not symbols:
        return {}

    conn = _connect(dsn)
    try:
        result: dict[str, pd.DataFrame] = {}
        with conn.cursor() as cur:
            for sym in symbols:
                cur.execute(
                    """
                    SELECT ts, open, high, low, close, volume
                    FROM (
                        SELECT ts, open, high, low, close, volume
                        FROM candles
                        WHERE symbol = %s AND venue = %s AND timeframe = %s
                        ORDER BY ts DESC
                        LIMIT %s
                    ) sub
                    ORDER BY ts ASC
                    """,
                    (sym, venue.upper(), timeframe, max_bars),
                )
                rows = cur.fetchall()
                if not rows:
                    continue
                df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
                df["ts_ns"] = df["ts"].apply(_ts_to_ns)
                df = df.drop(columns=["ts"])
                # Reorder to match original SQLite column order
                df = df[["ts_ns", "open", "high", "low", "close", "volume"]]
                result[sym] = df
        log.info(
            f"[PG] load_candles_warmup: {len(result)}/{len(symbols)} symbols loaded "
            f"(venue={venue}, timeframe={timeframe}, max_bars={max_bars})"
        )
        return result
    finally:
        conn.close()


def load_candles_for_calibration(
    dsn: str,
    venue: str,
    timeframe: str,
    since_ns: int,
    until_ns: int,
) -> pd.DataFrame:
    """
    Load all symbols for calibration over a time range.

    Returns DataFrame with columns [symbol, venue, ts_ns, open, high, low, close, volume].
    Equivalent to the SQLite query on timeframe='6h' AND ts_ns >= since AND ts_ns <= until.
    NOTE: PG candles has no candle_type column — that filter is omitted.
    """
    # Convert ns → timestamptz via to_timestamp()
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT symbol, venue, ts, open, high, low, close, volume
                FROM candles
                WHERE timeframe = %s
                  AND venue = %s
                  AND ts >= to_timestamp(%s / 1e9)
                  AND ts <= to_timestamp(%s / 1e9)
                ORDER BY symbol, venue, ts
                """,
                (timeframe, venue.upper(), since_ns, until_ns),
            )
            rows = cur.fetchall()
        if not rows:
            return pd.DataFrame(columns=["symbol", "venue", "ts_ns", "open", "high", "low", "close", "volume"])
        df = pd.DataFrame(rows, columns=["symbol", "venue", "ts", "open", "high", "low", "close", "volume"])
        df["ts_ns"] = df["ts"].apply(_ts_to_ns)
        df = df.drop(columns=["ts"])
        df = df[["symbol", "venue", "ts_ns", "open", "high", "low", "close", "volume"]]
        log.info(
            f"[PG] load_candles_for_calibration: {len(df)} rows, "
            f"{df['symbol'].nunique()} symbols (venue={venue}, timeframe={timeframe})"
        )
        return df
    finally:
        conn.close()


def load_funding_rates(
    dsn: str,
    max_rows_per_sym: int = 250,
) -> list[tuple]:
    """
    Load the most recent max_rows_per_sym funding rate rows per symbol.

    Returns list of (symbol, ts_ns, rate) tuples ordered by (symbol, ts_ns ASC).
    Matches the SQLite query in _load_funding_rates().
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT symbol, ts, rate
                FROM (
                    SELECT symbol, ts, rate,
                           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY ts DESC) AS rn
                    FROM funding_rates
                ) sub
                WHERE rn <= %s
                ORDER BY symbol, ts
                """,
                (max_rows_per_sym,),
            )
            rows = cur.fetchall()
        result = [(sym, _ts_to_ns(ts), float(rate)) for sym, ts, rate in rows]
        log.info(f"[PG] load_funding_rates: {len(result)} rows loaded (max_per_sym={max_rows_per_sym})")
        return result
    finally:
        conn.close()


def load_market_caps(
    dsn: str,
    limit: int = 10000,
) -> pd.DataFrame:
    """
    Load the most recent market cap rows.

    Returns DataFrame with columns [date, symbol, market_cap_usd].
    Matches the SQLite query in _load_mcap().
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT date, symbol, market_cap_usd
                FROM market_caps
                ORDER BY date DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
        if not rows:
            return pd.DataFrame(columns=["date", "symbol", "market_cap_usd"])
        df = pd.DataFrame(rows, columns=["date", "symbol", "market_cap_usd"])
        # Ensure date is string (matches SQLite TEXT behaviour)
        df["date"] = df["date"].astype(str)
        log.info(f"[PG] load_market_caps: {len(df)} rows loaded")
        return df
    finally:
        conn.close()


# ─────────────────────────────────────────────────────────────────────────────
# S1 — VisionDonchian
# ─────────────────────────────────────────────────────────────────────────────

def load_candles_s1(
    dsn: str,
    db_path_unused: str,
    max_bars: int,
) -> tuple[set, pd.DataFrame]:
    """
    S1 universe discovery + bulk candle load in one PG round-trip.

    Returns (set_of_symbols, DataFrame[symbol, ts_ns, open, high, low, close, volume]).

    Replaces two separate SQLite reads:
      1. SELECT DISTINCT symbol FROM candles WHERE timeframe='1h' AND venue='BINANCE'
      2. Per-symbol SELECT ts_ns, open, high, low, close, volume ... ORDER BY ts_ns DESC LIMIT max_bars
    """
    conn = _connect(dsn)
    try:
        # Step 1: discover symbols for 1h BINANCE candles.
        #
        # Performance note:
        # The `candles` hypertable can be large. A full-table DISTINCT scan can
        # exceed the global statement_timeout, especially at strategy boot when
        # multiple processes start concurrently. For S1's dynamic universe, we
        # only need symbols that are *currently active* in recent history (the
        # strategy's volume gate uses a 30d lookback), so we restrict discovery
        # to a rolling window to keep startup deterministic.
        with conn.cursor() as cur:
            # S1 startup depends on this discovery. On a large candles hypertable,
            # DISTINCT+ORDER can exceed the global 10s statement_timeout. Permit a
            # longer budget for this one query only (keeps other queries bounded).
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(
                """
                SELECT DISTINCT symbol FROM candles
                WHERE timeframe = '1h' AND venue = 'BINANCE'
                  AND ts >= (now() - interval '60 days')
                ORDER BY symbol
                """
            )
            syms = {row[0] for row in cur.fetchall()}
        log.info(f"[PG] load_candles_s1: discovered {len(syms)} symbols")
        return syms, pd.DataFrame(columns=["symbol", "ts_ns", "open", "high", "low", "close", "volume"])
    finally:
        conn.close()


def load_candles_s1_per_symbol(
    dsn: str,
    symbol: str,
    venue: str,
    timeframe: str,
    max_bars: int,
    until_ns: int | None = None,
) -> pd.DataFrame:
    """
    Load 1h bars for a single symbol for S1 historical warmup.

    Returns DataFrame with columns [ts_ns, open, high, low, close, volume], oldest-first.
    If until_ns is set, only rows with ts < until_ns are returned (backtest preload gate).
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            if until_ns is not None:
                cur.execute(
                    """
                    SELECT ts, open, high, low, close, volume
                    FROM (
                        SELECT ts, open, high, low, close, volume
                        FROM candles
                        WHERE symbol = %s AND venue = %s AND timeframe = %s
                          AND ts < to_timestamp(%s / 1e9)
                        ORDER BY ts DESC
                        LIMIT %s
                    ) sub
                    ORDER BY ts ASC
                    """,
                    (symbol, venue.upper(), timeframe, until_ns, max_bars),
                )
            else:
                cur.execute(
                    """
                    SELECT ts, open, high, low, close, volume
                    FROM (
                        SELECT ts, open, high, low, close, volume
                        FROM candles
                        WHERE symbol = %s AND venue = %s AND timeframe = %s
                        ORDER BY ts DESC
                        LIMIT %s
                    ) sub
                    ORDER BY ts ASC
                    """,
                    (symbol, venue.upper(), timeframe, max_bars),
                )
            rows = cur.fetchall()
        if not rows:
            return pd.DataFrame(columns=["ts_ns", "open", "high", "low", "close", "volume"])
        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
        df["ts_ns"] = df["ts"].apply(_ts_to_ns)
        df = df.drop(columns=["ts"])
        df = df[["ts_ns", "open", "high", "low", "close", "volume"]]
        return df
    finally:
        conn.close()


def load_first_bar_per_symbol_s1(
    dsn: str,
    venue: str,
    timeframe: str,
) -> dict[str, int]:
    """
    Load the earliest ts_ns per symbol for S1's RC1 history filter.

    Returns {symbol: first_ts_ns}.
    Replaces: SELECT symbol, MIN(ts_ns) FROM candles WHERE venue='BINANCE' AND timeframe='1h' GROUP BY symbol
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            # RC1 history filter runs MIN(ts) GROUP BY symbol, which can exceed the
            # default statement_timeout on large histories. Permit a longer budget
            # for this one query only.
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(
                """
                WITH recent AS (
                    SELECT DISTINCT symbol
                    FROM candles
                    WHERE venue = %s AND timeframe = %s
                      AND ts >= (now() - interval '60 days')
                )
                SELECT symbol, MIN(ts) AS first_ts
                FROM candles
                WHERE venue = %s AND timeframe = %s
                  AND symbol IN (SELECT symbol FROM recent)
                GROUP BY symbol
                """,
                (venue.upper(), timeframe, venue.upper(), timeframe),
            )
            rows = cur.fetchall()
        return {sym: _ts_to_ns(first_ts) for sym, first_ts in rows}
    finally:
        conn.close()


def load_last_bar_per_symbol_s1(
    dsn: str,
    venue: str,
    timeframe: str,
) -> dict[str, int]:
    """
    Load the latest ts_ns per symbol for the universe freshness (recency)
    filter.

    A delisted symbol keeps its full history but stops receiving new bars, so
    its MAX(ts) goes stale while its MIN(ts) (the RC1 history-depth filter)
    still passes — recency is exactly the signal RC1 misses, which is how dead
    symbols (e.g. TON, stale since 2026-06-23) leaked into the traded universe.

    Only symbols with a bar in the last 30 days are returned; a symbol absent
    from the result has no recent data at all and must be treated as stale by
    the caller. Bounded to 30 days so the MAX(ts) scan stays cheap.

    Returns {symbol: last_ts_ns}.
    Mirror of load_first_bar_per_symbol_s1 (MAX instead of MIN).
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(
                """
                SELECT symbol, MAX(ts) AS last_ts
                FROM candles
                WHERE venue = %s AND timeframe = %s
                  AND ts >= (now() - interval '30 days')
                GROUP BY symbol
                """,
                (venue.upper(), timeframe),
            )
            rows = cur.fetchall()
        return {sym: _ts_to_ns(last_ts) for sym, last_ts in rows}
    finally:
        conn.close()


def load_candles_s1_spot(
    dsn: str,
    db_path_unused: str,
    max_bars: int,
) -> tuple[set, pd.DataFrame]:
    """
    N-08 SPOT universe discovery from candles_5m (no timeframe column needed).

    Mirrors load_candles_s1 but queries the SPOT 5m table for spot-account
    strategies (e.g. S11 ns4dca). Uses the same 60d-rolling-window filter so
    a recently-delisted SPOT pair is excluded automatically.

    Returns (set_of_symbols, empty_DataFrame) — callers don't need the bars
    for discovery, just the symbol set.
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(
                """
                SELECT DISTINCT symbol FROM candles_5m
                WHERE venue = 'BINANCE'
                  AND ts >= (now() - interval '60 days')
                ORDER BY symbol
                """
            )
            syms = {row[0] for row in cur.fetchall()}
        log.info(f"[PG] load_candles_s1_spot: discovered {len(syms)} SPOT symbols")
        return syms, pd.DataFrame(columns=["symbol", "ts_ns", "open", "high", "low", "close", "volume"])
    finally:
        conn.close()


def load_first_bar_per_symbol_s1_spot(
    dsn: str,
    venue: str = "BINANCE",
) -> dict[str, int]:
    """
    N-08 SPOT age source from candles_5m (binance SPOT exchangeInfo lacks
    onboardDate, so the earliest 5m bar timestamp is the best proxy for
    listing date).

    Returns {symbol: first_ts_ns}.
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(
                """
                WITH recent AS (
                    SELECT DISTINCT symbol
                    FROM candles_5m
                    WHERE venue = %s
                      AND ts >= (now() - interval '60 days')
                )
                SELECT symbol, MIN(ts) AS first_ts
                FROM candles_5m
                WHERE venue = %s
                  AND symbol IN (SELECT symbol FROM recent)
                GROUP BY symbol
                """,
                (venue.upper(), venue.upper()),
            )
            rows = cur.fetchall()
        return {sym: _ts_to_ns(first_ts) for sym, first_ts in rows}
    finally:
        conn.close()


def load_last_bar_per_symbol_s1_spot(
    dsn: str,
    venue: str = "BINANCE",
) -> dict[str, int]:
    """
    SPOT recency source from candles_5m — latest ts_ns per symbol for the
    universe freshness filter (N-08 / S11 ns4dca path). Only symbols with a
    5m bar in the last 30 days are returned; absence means stale/delisted.

    Returns {symbol: last_ts_ns}.
    Mirror of load_first_bar_per_symbol_s1_spot (MAX instead of MIN).
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(
                """
                SELECT symbol, MAX(ts) AS last_ts
                FROM candles_5m
                WHERE venue = %s
                  AND ts >= (now() - interval '30 days')
                GROUP BY symbol
                """,
                (venue.upper(),),
            )
            rows = cur.fetchall()
        return {sym: _ts_to_ns(last_ts) for sym, last_ts in rows}
    finally:
        conn.close()


def load_instrument_listing_dates(
    dsn: str,
    venue: str = "BINANCE",
) -> dict[str, int]:
    """
    N-08 Phase 3 — read instruments.listing_date as ts_ns.

    Returns {base_symbol: listing_date_as_ts_ns}. Empty dict if the table
    is empty or unreadable. Used by filter_by_rc1 as the preferred age
    source; falls back to candles MIN(ts) for symbols not present here.
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT symbol, listing_date
                FROM instruments
                WHERE venue = %s AND listing_date IS NOT NULL
                """,
                (venue.upper(),),
            )
            rows = cur.fetchall()
        result: dict[str, int] = {}
        for sym, ld in rows:
            if ld is None:
                continue
            # listing_date is a DATE; convert to ns at UTC midnight.
            import datetime as _dt
            dt = _dt.datetime.combine(ld, _dt.time(0, 0), tzinfo=_dt.timezone.utc)
            result[sym] = int(dt.timestamp() * 1_000_000_000)
        return result
    finally:
        conn.close()


def load_latest_market_caps(
    dsn: str,
    symbols: list[str],
    max_age_days: int = 14,
) -> dict[str, int]:
    """
    N-08 market cap lookup for the universe filter.

    Returns {symbol: market_cap_usd} for symbols with a market_caps row no
    older than ``max_age_days``. Symbols not present (or stale) are omitted
    — the caller decides whether missing == drop or missing == keep.

    Uses DISTINCT ON for efficient latest-per-symbol selection.
    """
    if not symbols:
        return {}
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '30s'")
            cur.execute(
                """
                SELECT DISTINCT ON (symbol) symbol, market_cap_usd
                FROM market_caps
                WHERE symbol = ANY(%s)
                  AND date >= (current_date - %s::int)
                  AND market_cap_usd IS NOT NULL
                ORDER BY symbol, date DESC
                """,
                (list(symbols), max_age_days),
            )
            return {row[0]: int(row[1]) for row in cur.fetchall()}
    finally:
        conn.close()


def load_funding_rates_s1(
    dsn: str,
    lookback_days: int = 720,
) -> pd.DataFrame:
    """
    Load funding rates for S1's G2 gate (rolling window, not full history).

    Returns DataFrame with columns [symbol, ts_ns, rate], ordered by symbol, ts_ns.
    lookback_days=720 covers 2000 × 8h funding observations per symbol, matching
    the strategy's funding_rolling_win=2000 default. Without the window, the full
    table scan (2M+ rows) exceeds the global statement_timeout.
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT symbol, ts, rate
                FROM funding_rates
                WHERE ts > NOW() - INTERVAL %(lookback)s
                ORDER BY symbol, ts
                """,
                {"lookback": f"{lookback_days} days"},
            )
            rows = cur.fetchall()
        if not rows:
            return pd.DataFrame(columns=["symbol", "ts_ns", "rate"])
        df = pd.DataFrame(rows, columns=["symbol", "ts", "rate"])
        df["ts_ns"] = df["ts"].apply(_ts_to_ns)
        df = df.drop(columns=["ts"])
        df = df[["symbol", "ts_ns", "rate"]]
        log.info(f"[PG] load_funding_rates_s1: {len(df)} rows, {df['symbol'].nunique()} symbols (lookback={lookback_days}d)")
        return df
    finally:
        conn.close()


# ─────────────────────────────────────────────────────────────────────────────
# S11 — Newstrategy4dca
# ─────────────────────────────────────────────────────────────────────────────

def load_candles_s11_btc_1h(
    dsn: str,
    limit: int = 300,
) -> list[tuple]:
    """
    Load BTC 1h close prices for S11's S13/S14 gates.

    Returns list of (ts_ns, close) tuples ordered oldest-first.
    Replaces:
      SELECT ts_ns, close FROM candles WHERE symbol='BTC' AND timeframe='1h'
      ORDER BY ts_ns DESC LIMIT 300
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ts, close
                FROM (
                    SELECT ts, close
                    FROM candles
                    WHERE symbol = 'BTC' AND timeframe = '1h'
                    ORDER BY ts DESC
                    LIMIT %s
                ) sub
                ORDER BY ts ASC
                """,
                (limit,),
            )
            rows = cur.fetchall()
        return [(_ts_to_ns(ts), float(c)) for ts, c in rows]
    finally:
        conn.close()


def load_candles_s11_1h_pair(
    dsn: str,
    symbol: str,
    limit: int,
) -> list[tuple]:
    """
    Load 1h OHLCV for a single pair for S11's 1h indicators.

    Returns list of (ts_ns, open, high, low, close, volume) ordered oldest-first.
    Replaces per-symbol:
      SELECT ts_ns, open, high, low, close, volume FROM candles
      WHERE symbol=? AND timeframe='1h' ORDER BY ts_ns DESC LIMIT ?
    """
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ts, open, high, low, close, volume
                FROM (
                    SELECT ts, open, high, low, close, volume
                    FROM candles
                    WHERE symbol = %s AND timeframe = '1h'
                    ORDER BY ts DESC
                    LIMIT %s
                ) sub
                ORDER BY ts ASC
                """,
                (symbol, limit),
            )
            rows = cur.fetchall()
        return [
            (
                _ts_to_ns(ts),
                float(open_price),
                float(high_price),
                float(low_price),
                float(close_price),
                float(volume),
            )
            for ts, open_price, high_price, low_price, close_price, volume in rows
        ]
    finally:
        conn.close()


def load_candles_s11_5m_pair(
    dsn: str,
    symbol: str,
    limit: int,
) -> list[tuple]:
    """
    Load 5m OHLCV for a single pair for S11's 5m indicators (if 5m data exists in PG).

    Returns list of (ts_ns, open, high, low, close, volume) ordered oldest-first.
    Returns [] if no 5m data found (strategy then warms up from live bars).
    """
    log.info("[DBV3] S11 5m warmup: reading from candles_5m")
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ts, open, high, low, close, volume
                FROM (
                    SELECT ts, open, high, low, close, volume
                    FROM candles_5m
                    WHERE symbol = %s AND venue = 'BINANCE'
                    ORDER BY ts DESC
                    LIMIT %s
                ) sub
                ORDER BY ts ASC
                """,
                (symbol, limit),
            )
            rows = cur.fetchall()
        return [
            (
                _ts_to_ns(ts),
                float(open_price),
                float(high_price),
                float(low_price),
                float(close_price),
                float(volume),
            )
            for ts, open_price, high_price, low_price, close_price, volume in rows
        ]
    finally:
        conn.close()


def has_5m_candles(dsn: str) -> bool:
    """Check whether any 5m candles exist in PG. Used by S11 warmup."""
    conn = _connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM candles_5m LIMIT 1")
            return cur.fetchone() is not None
    finally:
        conn.close()
