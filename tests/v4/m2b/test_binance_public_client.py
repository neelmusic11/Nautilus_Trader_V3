from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

import pytest

from ntv4.marketdata import binance_public


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


class _ScriptedUrlOpen:
    def __init__(self, *steps: bytes | BaseException) -> None:
        self._steps = list(steps)
        self.calls: list[tuple[str, str | None, int]] = []

    def __call__(
        self,
        request: urllib.request.Request,
        *,
        timeout: int,
    ) -> _FakeResponse:
        self.calls.append((request.full_url, request.get_header("User-agent"), timeout))
        step = self._steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return _FakeResponse(step)


class _ScriptedJsonTransport:
    def __init__(self, *pages: Any) -> None:
        self._pages = list(pages)
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str] | None = None) -> Any:
        self.calls.append((url, dict(params or {})))
        return self._pages.pop(0)


def _kline(
    ts_ms: int,
    open_px: str,
    high_px: str,
    low_px: str,
    close_px: str,
    volume: str,
) -> list[Any]:
    """Return the complete documented Binance kline row shape."""
    return [
        ts_ms,
        open_px,
        high_px,
        low_px,
        close_px,
        volume,
        ts_ms + 899_999,
        "123.45",
        7,
        "4.5",
        "67.89",
        "0",
    ]


def _json_body(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def test_get_json_retries_with_exact_backoff_query_and_headers() -> None:
    transport = _ScriptedUrlOpen(
        urllib.error.URLError("first"),
        TimeoutError("second"),
        b'{"ok":true}',
    )
    sleeps: list[int] = []

    result = binance_public.get_json(
        "https://public.example.test/data",
        {
            "symbol": "ALPHA/BETA",
            "omit": None,
            "ids": ["x y", "z"],
            "safe": "-_.~",
        },
        timeout=7,
        retries=3,
        urlopen=transport,
        sleep=sleeps.append,
    )

    expected_url = (
        "https://public.example.test/data?symbol=ALPHA%2FBETA&ids=x+y&ids=z&safe=-_.~"
    )
    assert result == {"ok": True}
    assert transport.calls == [
        (expected_url, "NautilusDataFetcher/1.0", 7),
        (expected_url, "NautilusDataFetcher/1.0", 7),
        (expected_url, "NautilusDataFetcher/1.0", 7),
    ]
    assert sleeps == [3, 9]


def test_get_json_reraises_the_terminal_transport_error() -> None:
    first = OSError("first")
    terminal = urllib.error.URLError("terminal")
    transport = _ScriptedUrlOpen(first, terminal)
    sleeps: list[int] = []

    with pytest.raises(urllib.error.URLError) as raised:
        binance_public.get_json(
            "https://public.example.test/data",
            retries=2,
            urlopen=transport,
            sleep=sleeps.append,
        )

    assert raised.value is terminal
    assert sleeps == [3]


def test_spot_discovery_filters_normalizes_deduplicates_and_sorts() -> None:
    exchange_info = {
        "timezone": "UTC",
        "serverTime": 1_234_567,
        "rateLimits": [],
        "exchangeFilters": [],
        "symbols": [
            {
                "symbol": "ZETAUSDT",
                "status": "TRADING",
                "baseAsset": "ZETA",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
                "filters": [],
            },
            {
                "symbol": "1000ALPHAUSDT",
                "status": "TRADING",
                "baseAsset": "1000ALPHA",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
                "filters": [],
            },
            {
                "symbol": "ALPHAUSDT",
                "status": "TRADING",
                "baseAsset": "ALPHA",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
                "filters": [],
            },
            {
                "symbol": "1MBETAUSDT",
                "status": "TRADING",
                "baseAsset": "1MBETA",
                "quoteAsset": "USDT",
                "filters": [],
            },
            {
                "symbol": "HALTEDUSDT",
                "status": "BREAK",
                "baseAsset": "HALTED",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
                "filters": [],
            },
            {
                "symbol": "OTHERFDUSD",
                "status": "TRADING",
                "baseAsset": "OTHER",
                "quoteAsset": "FDUSD",
                "isSpotTradingAllowed": True,
                "filters": [],
            },
            {
                "symbol": "DISABLEDUSDT",
                "status": "TRADING",
                "baseAsset": "DISABLED",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": False,
                "filters": [],
            },
            {
                "symbol": "NÑUSDT",
                "status": "TRADING",
                "baseAsset": "NÑ",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
                "filters": [],
            },
        ],
    }
    transport = _ScriptedJsonTransport(exchange_info)

    result = binance_public.discover_binance_spot(get_json=transport)

    assert result == [
        ("ALPHA", "1000ALPHAUSDT"),
        ("BETA", "1MBETAUSDT"),
        ("ZETA", "ZETAUSDT"),
    ]
    assert transport.calls == [(binance_public.BINANCE_SPOT_INFO, {})]
    assert binance_public.resolve_binance_symbol("BETA", result) == "1MBETAUSDT"
    assert binance_public.resolve_binance_symbol("beta", result) is None
    assert binance_public.resolve_binance_symbol("MISSING", result) is None


def test_spot_discovery_quote_and_endpoint_are_configurable() -> None:
    custom_url = "https://public.example.test/exchange-info"
    exchange_info = {
        "symbols": [
            {
                "symbol": "ALPHAEUR",
                "status": "TRADING",
                "baseAsset": "ALPHA",
                "quoteAsset": "EUR",
                "isSpotTradingAllowed": True,
            }
        ]
    }
    transport = _ScriptedJsonTransport(exchange_info)

    assert binance_public.discover_binance_spot(
        get_json=transport,
        info_url=custom_url,
        quote_asset="EUR",
    ) == [("ALPHA", "ALPHAEUR")]
    assert transport.calls == [(custom_url, {})]


def test_candles_paginate_filter_final_bars_and_emit_exact_ohlcv() -> None:
    page_one = [
        _kline(0, "9", "10", "8", "9.5", "1"),
        _kline(900_000, "1", "2", "0.5", "1.5", "10"),
        _kline(1_700_000, "3", "0", "2", "2.5", "11"),
    ]
    page_two = [
        _kline(1_800_000, "2", "3", "1", "2.5", "20"),
        _kline(2_700_000, "4", "5", "3", "4.5", "30"),
        _kline(3_600_000, "6", "7", "5", "6.5", "40"),
    ]
    transport = _ScriptedJsonTransport(page_one, page_two)
    sleeps: list[float] = []

    result = binance_public.fetch_binance_candles(
        "ALPHAUSDT",
        "15m",
        900_000,
        futures=False,
        limit=3,
        sleep_s=0.25,
        get_json=transport,
        now_ms=lambda: 2_705_000,
        sleep=sleeps.append,
    )

    assert _json_body(result) == (
        b"[[900000,1.0,2.0,0.5,1.5,10.0],[1800000,2.0,3.0,1.0,2.5,20.0]]"
    )
    assert transport.calls == [
        (
            binance_public.BINANCE_SPOT_KLINES,
            {
                "symbol": "ALPHAUSDT",
                "interval": "15m",
                "startTime": "900000",
                "limit": "3",
            },
        ),
        (
            binance_public.BINANCE_SPOT_KLINES,
            {
                "symbol": "ALPHAUSDT",
                "interval": "15m",
                "startTime": "1700001",
                "limit": "3",
            },
        ),
    ]
    assert sleeps == [0.25, 0.25]


def test_candle_progress_guard_stops_a_nonadvancing_full_page() -> None:
    page = [_kline(900_000, "1", "2", "0.5", "1.5", "10")]
    transport = _ScriptedJsonTransport(page)
    sleeps: list[float] = []

    result = binance_public.fetch_binance_candles(
        "ALPHAUSDT",
        "15m",
        900_000,
        futures=False,
        limit=1,
        get_json=transport,
        now_ms=lambda: 10_000_000,
        sleep=sleeps.append,
    )

    assert result == [(900_000, 1.0, 2.0, 0.5, 1.5, 10.0)]
    assert len(transport.calls) == 1
    assert sleeps == []


def test_candle_timeframe_mapping_is_configurable() -> None:
    transport = _ScriptedJsonTransport([])

    assert (
        binance_public.fetch_binance_candles(
            "ALPHAEUR",
            "2m",
            0,
            futures=False,
            get_json=transport,
            now_ms=lambda: 240_005,
            timeframe_ms={"2m": 120_000},
        )
        == []
    )
    assert transport.calls[0][1]["interval"] == "2m"


def test_unknown_timeframe_keeps_the_existing_error_contract() -> None:
    with pytest.raises(ValueError, match=r"^Unknown timeframe: unknown$"):
        binance_public.fetch_binance_candles(
            "ALPHAUSDT",
            "unknown",
            0,
            futures=False,
            get_json=lambda _url, _params: pytest.fail("transport was called"),
        )


@pytest.mark.parametrize(
    ("ts_ms", "now_ms", "expected"),
    [
        (900_000, 1_804_999, False),
        (900_000, 1_805_000, True),
        (2_700_000, 2_700_001, False),
    ],
)
def test_final_bar_filter_keeps_the_existing_settle_edges(
    ts_ms: int,
    now_ms: int,
    expected: bool,
) -> None:
    assert (
        binance_public.bar_is_final(
            ts_ms,
            900_000,
            now_ms,
        )
        is expected
    )


def test_legacy_discovery_uses_shared_active_spot_resolution_primitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[object, str]] = []
    original = binance_public.resolve_active_spot_pairs

    def recording(
        exchange_info: object,
        *,
        quote_asset: str,
        normalize_base: object,
    ) -> list[tuple[str, str]]:
        calls.append((exchange_info, quote_asset))
        return original(
            exchange_info,
            quote_asset=quote_asset,
            normalize_base=normalize_base,
        )

    monkeypatch.setattr(binance_public, "resolve_active_spot_pairs", recording)
    exchange_info = {
        "symbols": [
            {
                "symbol": "ALPHAUSDT",
                "status": "TRADING",
                "baseAsset": "ALPHA",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
            }
        ]
    }

    assert binance_public.discover_binance_spot(
        get_json=_ScriptedJsonTransport(exchange_info)
    ) == [("ALPHA", "ALPHAUSDT")]
    assert calls == [(exchange_info, "USDT")]


def test_legacy_http_retry_uses_shared_backoff_primitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int, int, int]] = []
    original = binance_public.retry_backoff_seconds

    def recording(
        attempt: int,
        *,
        maximum_attempts: int,
        initial_backoff_seconds: int,
        multiplier: int,
    ) -> int | None:
        calls.append(
            (
                attempt,
                maximum_attempts,
                initial_backoff_seconds,
                multiplier,
            )
        )
        return original(
            attempt,
            maximum_attempts=maximum_attempts,
            initial_backoff_seconds=initial_backoff_seconds,
            multiplier=multiplier,
        )

    monkeypatch.setattr(binance_public, "retry_backoff_seconds", recording)
    transport = _ScriptedUrlOpen(urllib.error.URLError("retry"), b'{"ok":true}')

    assert binance_public.get_json(
        "https://public.example.test/data",
        retries=2,
        urlopen=transport,
        sleep=lambda _seconds: None,
    ) == {"ok": True}
    assert calls == [(1, 2, 3, 3)]


def test_legacy_pagination_uses_shared_cursor_progress_primitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int, int]] = []
    original = binance_public.advance_kline_cursor

    def recording(
        current_cursor_ms: int,
        last_open_ms: int,
        *,
        step_ms: int,
    ) -> int | None:
        calls.append((current_cursor_ms, last_open_ms, step_ms))
        return original(current_cursor_ms, last_open_ms, step_ms=step_ms)

    monkeypatch.setattr(binance_public, "advance_kline_cursor", recording)
    transport = _ScriptedJsonTransport(
        [_kline(900_000, "1", "2", "0.5", "1.5", "10")],
        [],
    )

    assert binance_public.fetch_binance_candles(
        "ALPHAUSDT",
        "15m",
        900_000,
        futures=False,
        limit=1,
        get_json=transport,
        now_ms=lambda: 10_000_000,
        sleep=lambda _seconds: None,
    ) == [(900_000, 1.0, 2.0, 0.5, 1.5, 10.0)]
    assert calls == [(900_000, 900_000, 1)]
