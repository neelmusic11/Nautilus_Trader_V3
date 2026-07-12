"""
binance_fetcher.py — Direct Binance REST API client for historical data fetching.

Replaces 7 separate ccxt-based fetch_*.py scripts with a single shared module.
Zero external dependencies — stdlib only (urllib, json, time).

Consolidation (W3-006):
  Old scripts → unified by this module + fetch_data.py CLI runner.

  fetch_ohlcv.py                     → fetch_candles(venue="bybit"|"binance", tf="6h", type="futures")
  fetch_binance_1h_ohlcv.py          → fetch_candles(venue="binance", tf="1h", type="futures")
  fetch_binance_5m_ohlcv.py          → fetch_candles(venue="binance", tf="5m", type="spot")
  fetch_binance_5m_futures_historical → fetch_candles(venue="binance", tf="5m", type="futures")
  fetch_binance_15m_ohlcv.py         → fetch_candles(venue="binance", tf="15m", type="futures")
  fetch_binance_1d_ohlcv.py          → fetch_candles(venue="binance", tf="1d", type="futures")
  fetch_funding_rates.py             → fetch_funding_rates(venue="bybit"|"binance")

Public endpoints used (no API key required):
  Binance Futures: https://fapi.binance.com/fapi/v1/klines
  Binance Futures: https://fapi.binance.com/fapi/v1/fundingRate
  Binance Futures: https://fapi.binance.com/fapi/v1/exchangeInfo
  Binance Spot:    https://api.binance.com/api/v3/klines
  Bybit Linear:    https://api.bybit.com/v5/market/kline
  Bybit Linear:    https://api.bybit.com/v5/market/funding/history
  Bybit Linear:    https://api.bybit.com/v5/market/instruments-info

Rate limiting:
  Manual sleep between requests (configurable, default 0.12s for candles, 0.15s
  for funding). Binance public weight limits are generous (1200/min for klines).
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

try:
    from strategies.shared.symbol_normalization import normalize_binance_base
except Exception:  # pragma: no cover - fallback for standalone script paths
    def normalize_binance_base(base: str) -> str:
        raw = str(base or "").upper().strip()
        if raw.startswith("1000000"):
            return raw[7:]
        if raw.startswith("1000"):
            return raw[4:]
        if raw.startswith("1M"):
            return raw[2:]
        return raw

log = logging.getLogger(__name__)

# ── Endpoints ────────────────────────────────────────────────────────────────

_BINANCE_FUTURES_KLINES    = "https://fapi.binance.com/fapi/v1/klines"
_BINANCE_FUTURES_FUNDING   = "https://fapi.binance.com/fapi/v1/fundingRate"
_BINANCE_FUTURES_INFO      = "https://fapi.binance.com/fapi/v1/exchangeInfo"
_BINANCE_SPOT_KLINES       = "https://api.binance.com/api/v3/klines"
_BINANCE_SPOT_INFO         = "https://api.binance.com/api/v3/exchangeInfo"

_BYBIT_KLINES              = "https://api.bybit.com/v5/market/kline"
_BYBIT_FUNDING             = "https://api.bybit.com/v5/market/funding/history"
_BYBIT_INSTRUMENTS         = "https://api.bybit.com/v5/market/instruments-info"

# ── Timeframe → milliseconds ────────────────────────────────────────────────

TF_MS: dict[str, int] = {
    "5m":  5 * 60 * 1000,
    "15m": 15 * 60 * 1000,
    "1h":  60 * 60 * 1000,
    "4h":  4 * 60 * 60 * 1000,
    "6h":  6 * 60 * 60 * 1000,
    "1d":  24 * 60 * 60 * 1000,
}

MS_PER_NS = 1_000_000
FUNDING_INTERVAL_MS = 8 * 3600 * 1000  # 8h

# A candle bar is only accepted once its close is at least this far in the past.
# See _bar_is_final for why.
SETTLE_BUFFER_MS = 5_000  # 5s


def _bar_is_final(ts_ms: int, tf_ms: int, now_ms: int) -> bool:
    """True if the bar opening at `ts_ms` is fully closed AND settled.

    Two exclusions, both needed:

    1. The currently-forming bar, by the *local-clock* boundary
       (`ts_ms >= floor(now/tf)*tf`).
    2. Any bar whose close is within SETTLE_BUFFER_MS of `now_ms`.

    (1) alone is not enough: it is computed from the container clock, so if that
    clock runs ahead of Binance (or Binance is still settling the just-closed
    bar) at a boundary, a still-forming bar can slip through (1) and then be
    frozen forever by the candles `ON CONFLICT DO NOTHING` insert. The settle
    buffer in (2) absorbs realistic NTP skew / finalization lag.

    Scheduled fires run well past the close (1h at :10, 6h at :30, 1d at :45),
    so the buffer never affects them. The lone exception is the hourly 5m fire
    at :15, which lands on a 5m boundary: its just-closed bar defers one cycle —
    immaterial to the health monitor's 4h freshness gate. This is also what
    makes fetch_data.py --catchup (which drops the up-to-date grace) safe: a
    restart seconds after a boundary fetches the just-closed bar once it settles
    rather than inserting a partial one. (A restart landing inside the buffer
    defers that bar to the next fire / the 04:30 daily backfill — never worse
    than the pre-catch-up behaviour.)
    """
    current_bar_open_ms = (now_ms // tf_ms) * tf_ms
    if ts_ms >= current_bar_open_ms:
        return False
    return (ts_ms + tf_ms) <= (now_ms - SETTLE_BUFFER_MS)


# ── HTTP helper ──────────────────────────────────────────────────────────────

def _get_json(url: str, params: dict | None = None,
              timeout: int = 15, retries: int = 3) -> Any:
    """
    GET request with retry + exponential backoff.
    Returns parsed JSON. Raises on total failure.
    """
    if params:
        qs = urllib.parse.urlencode(
            {k: v for k, v in params.items() if v is not None},
            doseq=True,
            safe="-_.~",
        )
        url = f"{url}?{qs}"

    delay = 3
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "NautilusDataFetcher/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            if attempt >= retries:
                raise
            log.debug("  [HTTP] %s attempt %d/%d: %s — retrying in %ds",
                      url[:80], attempt, retries, exc, delay)
            time.sleep(delay)
            delay *= 3
    return None  # unreachable


# ── Symbol discovery ─────────────────────────────────────────────────────────

def discover_binance_futures() -> list[tuple[str, str]]:
    """
    Query Binance exchangeInfo for all active USDT perpetual futures.
    Returns sorted list of (db_symbol, binance_symbol) tuples.
    Example: ("PEPE", "1000PEPEUSDT"), ("BTC", "BTCUSDT")
    """
    data = _get_json(_BINANCE_FUTURES_INFO)
    results: list[tuple[str, str]] = []
    seen: set[str] = set()

    for entry in data.get("symbols", []):
        if (
            entry.get("contractType") != "PERPETUAL"
            or entry.get("quoteAsset") != "USDT"
            or entry.get("status") != "TRADING"
        ):
            continue
        base = str(entry.get("baseAsset") or "")
        symbol = str(entry.get("symbol") or "")
        if not base:
            continue
        # Guard against malformed/non-canonical symbols from exchangeInfo
        # so downstream funding/candle fetches never attempt non-ASCII pairs.
        if not base.isascii() or not symbol.isascii() or not symbol.endswith("USDT"):
            continue
        db_sym = normalize_binance_base(base)
        if not db_sym or not db_sym.isascii():
            continue
        binance_sym = symbol or f"{base}USDT"  # e.g. "1000PEPEUSDT"
        if db_sym not in seen:
            results.append((db_sym, binance_sym))
            seen.add(db_sym)

    return sorted(results, key=lambda x: x[0])


def discover_binance_spot() -> list[tuple[str, str]]:
    """
    Query Binance spot exchangeInfo for all active USDT spot symbols.
    Returns sorted list of (db_symbol, binance_symbol) tuples.
    Example: ("BTC", "BTCUSDT"), ("PEPE", "PEPEUSDT")
    """
    data = _get_json(_BINANCE_SPOT_INFO)
    results: list[tuple[str, str]] = []
    seen: set[str] = set()

    for entry in data.get("symbols", []):
        if (
            entry.get("quoteAsset") != "USDT"
            or entry.get("status") != "TRADING"
            or not bool(entry.get("isSpotTradingAllowed", True))
        ):
            continue
        base = str(entry.get("baseAsset") or "")
        symbol = str(entry.get("symbol") or "")
        if not base or not symbol:
            continue
        # Guard against malformed/non-canonical symbols that cause HTTP 400
        if not symbol.isascii() or not symbol.endswith("USDT"):
            continue
        db_sym = normalize_binance_base(base)
        if not db_sym or not db_sym.isascii():
            continue
        if db_sym not in seen:
            results.append((db_sym, symbol))
            seen.add(db_sym)

    return sorted(results, key=lambda x: x[0])


def discover_bybit_linear() -> list[tuple[str, str]]:
    """
    Query Bybit instruments for all active linear USDT perpetuals.
    Returns sorted list of (db_symbol, bybit_symbol) tuples.
    """
    data = _get_json(_BYBIT_INSTRUMENTS, params={
        "category": "linear", "limit": "1000",
    })
    results: list[tuple[str, str]] = []
    seen: set[str] = set()

    for item in data.get("result", {}).get("list", []):
        if item.get("quoteCoin") != "USDT" or item.get("status") != "Trading":
            continue
        bybit_sym = item.get("symbol", "")       # e.g. "BTCUSDT"
        base = item.get("baseCoin", "")           # e.g. "BTC"
        db_sym = normalize_binance_base(base)
        if db_sym and db_sym not in seen:
            results.append((db_sym, bybit_sym))
            seen.add(db_sym)

    return sorted(results, key=lambda x: x[0])


def discover_symbols(venue: str, market: str = "futures") -> list[tuple[str, str]]:
    """Unified symbol discovery. Returns [(db_symbol, exchange_symbol), ...]."""
    if venue.upper() == "BINANCE":
        if str(market).lower() == "spot":
            return discover_binance_spot()
        return discover_binance_futures()
    elif venue.upper() == "BYBIT":
        return discover_bybit_linear()
    else:
        raise ValueError(f"Unknown venue: {venue}")


def resolve_binance_symbol(db_sym: str, known_pairs: list[tuple[str, str]]) -> str | None:
    """Resolve a db_symbol (e.g. 'PEPE') to its Binance futures symbol (e.g. '1000PEPEUSDT')."""
    for ds, bs in known_pairs:
        if ds == db_sym:
            return bs
    return None


# ── Candle fetching ──────────────────────────────────────────────────────────

def fetch_binance_candles(
    binance_symbol: str,
    timeframe: str,
    since_ms: int,
    *,
    futures: bool = True,
    limit: int = 1000,
    sleep_s: float = 0.12,
) -> list[tuple[int, float, float, float, float, float]]:
    """
    Fetch all OHLCV candles from Binance since `since_ms`.
    Returns list of (ts_ms, open, high, low, close, volume).
    Paginates automatically. Excludes the currently-open bar.
    """
    endpoint = _BINANCE_FUTURES_KLINES if futures else _BINANCE_SPOT_KLINES
    interval = timeframe
    tf_ms = TF_MS.get(timeframe)
    if tf_ms is None:
        raise ValueError(f"Unknown timeframe: {timeframe}")

    now_ms = int(time.time() * 1000)

    all_candles: list[tuple[int, float, float, float, float, float]] = []
    cursor = since_ms

    while cursor < now_ms:
        data = _get_json(endpoint, params={
            "symbol":    binance_symbol,
            "interval":  interval,
            "startTime": str(cursor),
            "limit":     str(limit),
        })

        if not data:
            break

        for row in data:
            ts_ms = int(row[0])
            open_px, high_px, low_px, close_px, volume = (
                float(row[1]),
                float(row[2]),
                float(row[3]),
                float(row[4]),
                float(row[5]),
            )

            # Skip bars at or before our start point
            if ts_ms < since_ms:
                continue
            # Skip the currently-open bar and any not-yet-settled bar (see
            # _bar_is_final) — data may be incomplete / still forming under skew.
            if not _bar_is_final(ts_ms, tf_ms, now_ms):
                continue
            # Sanity: reject invalid prices
            if close_px <= 0 or open_px <= 0 or high_px <= 0 or low_px <= 0:
                continue
            if volume < 0:
                continue
            all_candles.append((ts_ms, open_px, high_px, low_px, close_px, volume))

        if len(data) < limit:
            break

        last_ts = int(data[-1][0])
        if last_ts <= cursor:
            break  # no forward progress
        cursor = last_ts + 1

        time.sleep(sleep_s)

    return all_candles


def fetch_bybit_candles(
    bybit_symbol: str,
    timeframe: str,
    since_ms: int,
    *,
    limit: int = 1000,
    sleep_s: float = 0.12,
) -> list[tuple[int, float, float, float, float, float]]:
    """
    Fetch all OHLCV candles from Bybit since `since_ms`.
    Returns list of (ts_ms, open, high, low, close, volume).
    """
    # Bybit interval mapping
    interval_map = {"5m": "5", "15m": "15", "1h": "60", "4h": "240", "6h": "360", "1d": "D"}
    interval = interval_map.get(timeframe, timeframe)

    tf_ms = TF_MS.get(timeframe)
    if tf_ms is None:
        raise ValueError(f"Unknown timeframe: {timeframe}")

    now_ms = int(time.time() * 1000)

    all_candles: list[tuple[int, float, float, float, float, float]] = []
    cursor = since_ms

    while cursor < now_ms:
        data = _get_json(_BYBIT_KLINES, params={
            "category": "linear",
            "symbol":   bybit_symbol,
            "interval": interval,
            "start":    str(cursor),
            "limit":    str(limit),
        })

        rows = data.get("result", {}).get("list", [])
        if not rows:
            break

        for row in rows:
            # Bybit returns: [startTime, openPrice, highPrice, lowPrice, closePrice, volume, turnover]
            ts_ms = int(row[0])
            open_px, high_px, low_px, close_px, volume = (
                float(row[1]),
                float(row[2]),
                float(row[3]),
                float(row[4]),
                float(row[5]),
            )

            if ts_ms < since_ms:
                continue
            # Skip the currently-open bar and any not-yet-settled bar (see
            # _bar_is_final) — data may be incomplete / still forming under skew.
            if not _bar_is_final(ts_ms, tf_ms, now_ms):
                continue
            if close_px <= 0 or open_px <= 0:
                continue
            all_candles.append((ts_ms, open_px, high_px, low_px, close_px, volume))

        if len(rows) < limit:
            break

        # Bybit returns newest first — find the oldest (min ts) for cursor advance
        oldest_ts = min(int(r[0]) for r in rows)
        if oldest_ts <= cursor:
            break
        cursor = oldest_ts + 1

        time.sleep(sleep_s)

    # Bybit returns desc order; sort asc for consistency
    all_candles.sort(key=lambda x: x[0])
    return all_candles


def fetch_candles(
    venue: str,
    exchange_symbol: str,
    timeframe: str,
    since_ms: int,
    *,
    candle_type: str = "futures",
    limit: int = 1000,
    sleep_s: float = 0.12,
) -> list[tuple[int, float, float, float, float, float]]:
    """
    Unified candle fetch — dispatches to the correct venue.
    """
    if venue.upper() == "BINANCE":
        return fetch_binance_candles(
            exchange_symbol, timeframe, since_ms,
            futures=(candle_type == "futures"),
            limit=limit, sleep_s=sleep_s,
        )
    elif venue.upper() == "BYBIT":
        return fetch_bybit_candles(
            exchange_symbol, timeframe, since_ms,
            limit=limit, sleep_s=sleep_s,
        )
    raise ValueError(f"Unknown venue: {venue}")


# ── Funding rate fetching ────────────────────────────────────────────────────

def fetch_binance_funding(
    binance_symbol: str,
    since_ms: int,
    *,
    limit: int = 1000,
    sleep_s: float = 0.15,
) -> list[tuple[int, float]]:
    """
    Fetch all funding rates from Binance since `since_ms`.
    Returns list of (ts_ms, rate).
    """
    all_rates: list[tuple[int, float]] = []
    cursor = since_ms

    while True:
        data = _get_json(_BINANCE_FUTURES_FUNDING, params={
            "symbol":    binance_symbol,
            "startTime": str(cursor),
            "limit":     str(limit),
        })

        if not data:
            break

        for entry in data:
            ts_ms = int(entry["fundingTime"])
            rate = float(entry["fundingRate"])
            if ts_ms <= since_ms:
                continue
            all_rates.append((ts_ms, rate))

        if len(data) < limit:
            break

        last_ts = int(data[-1]["fundingTime"])
        if last_ts <= cursor:
            break
        cursor = last_ts

        time.sleep(sleep_s)

    return all_rates


def fetch_bybit_funding(
    bybit_symbol: str,
    since_ms: int,
    *,
    limit: int = 200,
    sleep_s: float = 0.15,
) -> list[tuple[int, float]]:
    """
    Fetch all funding rates from Bybit since `since_ms`.
    Returns list of (ts_ms, rate).
    """
    all_rates: list[tuple[int, float]] = []
    cursor = since_ms

    while True:
        data = _get_json(_BYBIT_FUNDING, params={
            "category": "linear",
            "symbol":   bybit_symbol,
            "startTime": str(cursor),
            "limit":     str(limit),
        })

        rows = data.get("result", {}).get("list", [])
        if not rows:
            break

        for entry in rows:
            ts_ms = int(entry["fundingRateTimestamp"])
            rate = float(entry["fundingRate"])
            if ts_ms <= since_ms:
                continue
            all_rates.append((ts_ms, rate))

        if len(rows) < limit:
            break

        oldest_ts = min(int(r["fundingRateTimestamp"]) for r in rows)
        if oldest_ts <= cursor:
            break
        cursor = oldest_ts + 1

        time.sleep(sleep_s)

    all_rates.sort(key=lambda x: x[0])
    return all_rates


def fetch_funding_rates(
    venue: str,
    exchange_symbol: str,
    since_ms: int,
    **kwargs,
) -> list[tuple[int, float]]:
    """Unified funding rate fetch — dispatches to the correct venue."""
    if venue.upper() == "BINANCE":
        return fetch_binance_funding(exchange_symbol, since_ms, **kwargs)
    elif venue.upper() == "BYBIT":
        return fetch_bybit_funding(exchange_symbol, since_ms, **kwargs)
    raise ValueError(f"Unknown venue: {venue}")
