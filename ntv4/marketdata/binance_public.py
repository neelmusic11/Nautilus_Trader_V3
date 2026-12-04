"""Credential-free Binance public REST behavior shared with the V3 updater.

The functions retain the updater's low-level behavior: transport failures use
the same bounded backoff, discovery keeps the historical normalization and
filtering rules, and candle pages preserve its progress, settlement, sanity,
and tuple-output semantics. Callers can inject transport, time, and sleep for
deterministic offline use.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any, Protocol


BINANCE_FUTURES_KLINES = "https://fapi.binance.com/fapi/v1/klines"
BINANCE_SPOT_KLINES = "https://api.binance.com/api/v3/klines"
BINANCE_SPOT_INFO = "https://api.binance.com/api/v3/exchangeInfo"

TIMEFRAME_MS: dict[str, int] = {
    "5m": 5 * 60 * 1000,
    "15m": 15 * 60 * 1000,
    "1h": 60 * 60 * 1000,
    "4h": 4 * 60 * 60 * 1000,
    "6h": 6 * 60 * 60 * 1000,
    "1d": 24 * 60 * 60 * 1000,
}

SETTLE_BUFFER_MS = 5_000

_USER_AGENT = "NautilusDataFetcher/1.0"

log = logging.getLogger(__name__)


class JsonGetter(Protocol):
    """Callable seam used by discovery and paginated candle fetching."""

    def __call__(
        self,
        url: str,
        params: dict[str, str] | None = None,
    ) -> Any: ...


def normalize_binance_base(base: str) -> str:
    """Return the updater's canonical database symbol for a Binance base."""
    raw = str(base or "").upper().strip()
    if raw.startswith("1000000"):
        return raw[7:]
    if raw.startswith("1000"):
        return raw[4:]
    if raw.startswith("1M"):
        return raw[2:]
    return raw


def bar_is_final(
    ts_ms: int,
    tf_ms: int,
    now_ms: int,
    *,
    settle_buffer_ms: int = SETTLE_BUFFER_MS,
) -> bool:
    """Return whether the bar is closed and past the settlement buffer."""
    current_bar_open_ms = (now_ms // tf_ms) * tf_ms
    if ts_ms >= current_bar_open_ms:
        return False
    return (ts_ms + tf_ms) <= (now_ms - settle_buffer_ms)


def get_json(
    url: str,
    params: dict | None = None,
    timeout: int = 15,
    retries: int = 3,
    *,
    urlopen: Callable[..., Any] | None = None,
    sleep: Callable[[float], object] | None = None,
    logger: logging.Logger | Callable[[], logging.Logger] | None = None,
) -> Any:
    """GET and parse JSON with the updater's retry and backoff contract."""
    if params:
        query = urllib.parse.urlencode(
            {key: value for key, value in params.items() if value is not None},
            doseq=True,
            safe="-_.~",
        )
        url = f"{url}?{query}"

    delay = 3
    for attempt in range(1, retries + 1):
        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": _USER_AGENT},
            )
            open_url = urllib.request.urlopen if urlopen is None else urlopen
            with open_url(request, timeout=timeout) as response:
                return json.loads(response.read())
        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            TimeoutError,
            OSError,
        ) as exc:
            if attempt >= retries:
                raise
            active_logger = log if logger is None else logger
            if callable(active_logger):
                active_logger = active_logger()
            active_logger.debug(
                "  [HTTP] %s attempt %d/%d: %s — retrying in %ds",
                url[:80],
                attempt,
                retries,
                exc,
                delay,
            )
            sleeper = time.sleep if sleep is None else sleep
            sleeper(delay)
            delay *= 3
    return None


_DEFAULT_JSON_GETTER: JsonGetter = get_json


def discover_binance_spot(
    *,
    get_json: JsonGetter | None = None,
    info_url: str = BINANCE_SPOT_INFO,
    quote_asset: str = "USDT",
    normalize_base: Callable[[str], str] | None = None,
) -> list[tuple[str, str]]:
    """Return sorted active Spot pairs as ``(normalized_base, symbol)``."""
    json_getter = _DEFAULT_JSON_GETTER if get_json is None else get_json
    normalizer = normalize_binance_base if normalize_base is None else normalize_base
    data = json_getter(info_url)
    results: list[tuple[str, str]] = []
    seen: set[str] = set()

    for entry in data.get("symbols", []):
        if (
            entry.get("quoteAsset") != quote_asset
            or entry.get("status") != "TRADING"
            or not bool(entry.get("isSpotTradingAllowed", True))
        ):
            continue
        base = str(entry.get("baseAsset") or "")
        symbol = str(entry.get("symbol") or "")
        if not base or not symbol:
            continue
        if not symbol.isascii() or not symbol.endswith(quote_asset):
            continue
        db_symbol = normalizer(base)
        if not db_symbol or not db_symbol.isascii():
            continue
        if db_symbol not in seen:
            results.append((db_symbol, symbol))
            seen.add(db_symbol)

    return sorted(results, key=lambda pair: pair[0])


def resolve_binance_symbol(
    db_sym: str,
    known_pairs: list[tuple[str, str]],
) -> str | None:
    """Resolve one normalized database symbol through discovered pairs."""
    for db_symbol, binance_symbol in known_pairs:
        if db_symbol == db_sym:
            return binance_symbol
    return None


def fetch_binance_candles(
    binance_symbol: str,
    timeframe: str,
    since_ms: int,
    *,
    futures: bool = True,
    limit: int = 1000,
    sleep_s: float = 0.12,
    get_json: JsonGetter | None = None,
    now_ms: Callable[[], int] | None = None,
    sleep: Callable[[float], object] | None = None,
    timeframe_ms: Mapping[str, int] | None = None,
    futures_endpoint: str = BINANCE_FUTURES_KLINES,
    spot_endpoint: str = BINANCE_SPOT_KLINES,
    finality: Callable[[int, int, int], bool] | None = None,
) -> list[tuple[int, float, float, float, float, float]]:
    """Fetch normalized OHLCV tuples with the updater's pagination behavior."""
    endpoint = futures_endpoint if futures else spot_endpoint
    durations = TIMEFRAME_MS if timeframe_ms is None else timeframe_ms
    tf_ms = durations.get(timeframe)
    if tf_ms is None:
        raise ValueError(f"Unknown timeframe: {timeframe}")

    json_getter = _DEFAULT_JSON_GETTER if get_json is None else get_json
    clock = (lambda: int(time.time() * 1000)) if now_ms is None else now_ms
    sleeper = time.sleep if sleep is None else sleep
    is_final = bar_is_final if finality is None else finality
    current_time_ms = int(clock())

    all_candles: list[tuple[int, float, float, float, float, float]] = []
    cursor = since_ms

    while cursor < current_time_ms:
        data = json_getter(
            endpoint,
            params={
                "symbol": binance_symbol,
                "interval": timeframe,
                "startTime": str(cursor),
                "limit": str(limit),
            },
        )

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

            if ts_ms < since_ms:
                continue
            if not is_final(ts_ms, tf_ms, current_time_ms):
                continue
            if close_px <= 0 or open_px <= 0 or high_px <= 0 or low_px <= 0:
                continue
            if volume < 0:
                continue
            all_candles.append(
                (ts_ms, open_px, high_px, low_px, close_px, volume)
            )

        if len(data) < limit:
            break

        last_ts = int(data[-1][0])
        if last_ts <= cursor:
            break
        cursor = last_ts + 1

        sleeper(sleep_s)

    return all_candles


__all__ = [
    "BINANCE_FUTURES_KLINES",
    "BINANCE_SPOT_INFO",
    "BINANCE_SPOT_KLINES",
    "JsonGetter",
    "SETTLE_BUFFER_MS",
    "TIMEFRAME_MS",
    "bar_is_final",
    "discover_binance_spot",
    "fetch_binance_candles",
    "get_json",
    "normalize_binance_base",
    "resolve_binance_symbol",
]
