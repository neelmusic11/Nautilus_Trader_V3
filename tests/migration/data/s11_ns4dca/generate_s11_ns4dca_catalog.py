"""Generate the deterministic catalog for the S11 (ns4dca CTL) B-007 (3rd
deletion) golden-parity gate (tests/migration/test_s11_ns4dca_parity.py).

S11 is a 5m-bar spot strategy with a 220-bar warmup gate
(``WARMUP_BARS = 220``) and a heavy NFI signal stack computed from real
indicator arrays (core/signals.compute_entry_signals over 700-bar buffers).
Deterministically firing a *real* NFI entry from synthetic OHLCV is
impractical, and the signal-computation logic is UNCHANGED by the B-007
composed-service migration (it touches only order-event logging + position
metadata, never indicator/signal math). So the parity test forces a
deterministic entry + exit by stubbing ``_check_entry`` / ``_check_exit`` to
call the strategy's UNCHANGED ``_open_position`` / ``_close_position`` (the real
live order path) at chosen bars — identically for v1 and v2. That exercises
the full migrated surface: ``submit_order`` -> engine fill -> ``on_event``
OrderFilled -> ``_fill_handlers.handle_entry_fill`` -> ``finalize_entry`` ->
``attach_metadata`` (PositionMetadataService) and the exit fill ->
``detach_metadata`` + the 16 composed order-event handlers (OrderLogService).

This catalog therefore only needs to:
  * be 5m-spaced and long enough to clear the 220-bar warmup gate
    (``_bars_processed >= WARMUP_BARS``) so ``on_bar`` reaches the
    exit/entry checks; and
  * have a real intrabar range and a gentle climb AFTER the forced entry
    so the forced exit realises a small positive PnL (proves the realised-PnL
    path, not just a flat zero).

Both BTC (used only for the S13/S14/G1 gate buffers, all gates default OFF in
the parity config) and ETH (the traded symbol) get a file. The harness loads
``<symbol>_5m.csv``.

Run from anywhere::

    python tests/migration/data/s11_ns4dca/generate_s11_ns4dca_catalog.py
"""
from __future__ import annotations

import csv
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
BAR_MINUTES = 5
START = "2024-01-01 00:00:00"  # naive UTC; harness parses with utc=True

# Warmup is 220 bars; we need a handful of post-warmup bars for the
# forced entry (1 bar) + a few bars for the trade to ride up + the forced
# exit. 240 bars gives 20 post-warmup bars of headroom.
N_BARS = 240


def _ts_iter(n: int):
    import datetime as dt

    t = dt.datetime.strptime(START, "%Y-%m-%d %H:%M:%S")
    step = dt.timedelta(minutes=BAR_MINUTES)
    for _ in range(n):
        yield t.strftime("%Y-%m-%d %H:%M:%S")
        t += step


def _bar(close_prev: float, close: float, prec: int):
    """OHLC with a real range. open=prev close, high/low bracket the move."""
    o = close_prev
    hi = max(o, close) * 1.005
    lo = min(o, close) * 0.995
    return (round(o, prec), round(hi, prec), round(lo, prec), round(close, prec))


def _write(symbol: str, closes: list[float], prec: int):
    rows = []
    prev = closes[0]
    for ts, c in zip(_ts_iter(len(closes)), closes):
        o, h, l, cl = _bar(prev, c, prec)
        rows.append({"timestamp": ts, "open": o, "high": h, "low": l,
                     "close": cl, "volume": 1000.0})
        prev = c
    path = OUT_DIR / f"{symbol}_5m.csv"
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["timestamp", "open", "high", "low",
                                           "close", "volume"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {path}  ({len(rows)} bars, close {closes[0]} -> {closes[-1]})")


def _eth_closes() -> list[float]:
    """ETH: a near-flat warmup region (slight ±saw so ATR>0) for the first
    ~225 bars, then a steady climb for the rest so the trade forced open at
    bar ~226 rides up into a small positive PnL before the forced exit near
    the end. Deterministic; no randomness."""
    closes: list[float] = []
    base = 3000.0
    for i in range(N_BARS):
        if i < 226:
            closes.append(base + (2.0 if i % 2 == 0 else -2.0))  # flat + saw
        else:
            base += 6.0  # ~0.2%/bar climb post-entry
            closes.append(base + (2.0 if i % 2 == 0 else -2.0))
    return closes


def _btc_closes(n: int) -> list[float]:
    """BTC: a gently rising deterministic series with a small saw so ATR>0.
    BTC is only used for the S13/S14/G1 gate buffers, which are all OFF in the
    parity config; it just needs to exist + be well-formed. Length matches
    ETH so both series cover the same window."""
    closes = []
    base = 42000.0
    for i in range(n):
        closes.append(base + i * 5.0 + (10.0 if i % 2 == 0 else -10.0))
    return closes


def main() -> None:
    eth = _eth_closes()
    btc = _btc_closes(len(eth))
    _write("ETH", eth, prec=2)
    _write("BTC", btc, prec=1)
    print(f"catalog spans {len(eth)} bars x {BAR_MINUTES}m "
          f"= {len(eth) * BAR_MINUTES / 60 / 24:.2f} days")


if __name__ == "__main__":
    main()
