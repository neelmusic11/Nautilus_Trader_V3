"""Synthetic in-memory market feed for ``ntv3 dev`` (Phase B+ BP-005).

No catalog, no parquet, no network. Builds a NautilusTrader ``CryptoPerpetual``
instrument and a deterministic OHLCV ``Bar`` stream that an offline
``BacktestEngine`` can consume. The series is a sine wave plus a slow drift —
chosen so a fast/slow SMA crossover strategy (the shipped ``s99-demo``) fires
entries and exits within a short window, and so the SAME stream replays
identically on every run (no RNG → hot-reload diffs reflect *your* edits, not
feed noise).

Public API
==========
``make_instrument(canon, venue, price_precision, size_precision)`` → CryptoPerpetual
``make_bars(bar_type, n_bars, ...)`` → list[Bar]
``timeframe_step_ns(timeframe)`` → int (nanoseconds per bar)
"""
from __future__ import annotations

import math
from decimal import Decimal
from typing import List

from nautilus_trader.model.currencies import USDT
from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CryptoPerpetual
from nautilus_trader.model.objects import Currency, Price, Quantity

# Nanoseconds per bar for each supported timeframe. Kept in step with the
# strategy-side ``_TF_TO_NT`` map; the runner validates both agree.
_NS = 1_000_000_000
_TF_STEP_NS = {
    "1m": 60 * _NS,
    "5m": 5 * 60 * _NS,
    "15m": 15 * 60 * _NS,
    "1h": 60 * 60 * _NS,
}


def timeframe_step_ns(timeframe: str) -> int:
    """Nanoseconds between consecutive bars for ``timeframe`` (e.g. ``5m``)."""
    try:
        return _TF_STEP_NS[timeframe]
    except KeyError:
        raise ValueError(
            f"Unsupported timeframe {timeframe!r}. Supported: {sorted(_TF_STEP_NS)}"
        )


def make_instrument(
    canon: str,
    venue: str = "BINANCE",
    price_precision: int = 2,
    size_precision: int = 3,
) -> CryptoPerpetual:
    """Build a synthetic ``<canon>USDT-PERP.<venue>`` perpetual instrument.

    Field values mirror the offline-backtest instrument factory in
    ``research/strategy_league/scripts/sl_backtest_run.py`` (USDT-settled linear
    perp, 5%/2.5% margins, Binance-like fees).
    """
    raw = f"{canon}USDT-PERP"
    try:
        base_currency = Currency.from_str(canon)
    except Exception:
        base_currency = Currency(
            code=canon[:8], precision=8, iso4217=0, name=canon, currency_type=2,
        )
    tick = 10 ** (-price_precision)
    lot = 10 ** (-size_precision)
    return CryptoPerpetual(
        instrument_id=InstrumentId(Symbol(raw), Venue(venue)),
        raw_symbol=Symbol(raw),
        base_currency=base_currency,
        quote_currency=USDT,
        settlement_currency=USDT,
        is_inverse=False,
        price_precision=price_precision,
        size_precision=size_precision,
        price_increment=Price(tick, price_precision),
        size_increment=Quantity(lot, size_precision),
        margin_init=Decimal("0.05"),
        margin_maint=Decimal("0.025"),
        maker_fee=Decimal("0.0002"),
        taker_fee=Decimal("0.0005"),
        ts_event=0,
        ts_init=0,
    )


def make_bars(
    bar_type: BarType,
    n_bars: int = 120,
    *,
    base_price: float = 100.0,
    amplitude: float = 8.0,
    period_bars: int = 24,
    drift_per_bar: float = 0.02,
    price_precision: int = 2,
    size_precision: int = 3,
    start_ts_ns: int = 0,
    step_ns: int = 5 * 60 * _NS,
    phase: float = 0.0,
) -> List[Bar]:
    """Generate ``n_bars`` deterministic OHLCV bars for ``bar_type``.

    close[i] = base + drift*i + amplitude*sin(2π·i/period + phase). open is the
    previous close (first open == first close); high/low bracket the open/close
    by a small fixed wick. Timestamps are monotonic at ``step_ns``. ``phase``
    lets the runner de-correlate multiple symbols so they don't trade in lockstep.
    """
    if n_bars <= 0:
        raise ValueError(f"n_bars must be positive, got {n_bars}")
    bars: List[Bar] = []
    prev_close = base_price
    for i in range(n_bars):
        close = base_price + drift_per_bar * i + amplitude * math.sin(
            2.0 * math.pi * i / period_bars + phase
        )
        close = max(close, tick_floor(price_precision))  # never non-positive
        open_ = prev_close
        high = max(open_, close) + amplitude * 0.05
        low = max(min(open_, close) - amplitude * 0.05, tick_floor(price_precision))
        ts = start_ts_ns + i * step_ns
        bars.append(
            Bar(
                bar_type,
                Price(round(open_, price_precision), price_precision),
                Price(round(high, price_precision), price_precision),
                Price(round(low, price_precision), price_precision),
                Price(round(close, price_precision), price_precision),
                Quantity(round(1000.0 + 10.0 * i, size_precision), size_precision),
                ts,
                ts,
            )
        )
        prev_close = close
    return bars


def tick_floor(price_precision: int) -> float:
    """Smallest representable positive price at ``price_precision`` (one tick)."""
    return 10 ** (-price_precision)
