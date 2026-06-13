"""Generate the deterministic catalog for the S1V12 (VisionDonchianV1_2) B-007
golden-parity gate (tests/migration/test_s1_vd_v12_parity.py).

S1V12 is the bidirectional sibling of S1V1C: long-only in bull regimes (A/B),
short-only in bear regimes (C/D). It is a 1h-bar Donchian-breakout strategy. The
parity harness loads ``<symbol>_5m.csv`` (the ``_5m`` suffix is the harness's
fixed filename convention — the *content* is whatever bar_spec the runner is told
to use; the S1V12 test passes ``bar_spec="1-HOUR-LAST-EXTERNAL"``).

The catalog is engineered so that — with a small Donchian window
(``donchian_n=5``) + small ATR window (``atr_len=3``) injected by the test
config (live deps are stubbed EQUALLY for v1 and v2) — S1V12's UNCHANGED long
Donchian breakout fires a real LONG entry on ETH and its UNCHANGED trailing
stop / Donchian-mid logic fires a real exit, exercising the full live order
path (submit_order -> engine fill -> on_position_opened/on_order_filled -> the
composed PositionMetadataService / OrderLogService the migration introduced).

The migrated services (OrderLogService, PositionMetadataService) and the
order-event handlers are direction-AGNOSTIC: the long path drives every code
path the migration touched. The test config forces a BULL fixed regime so the
run is deterministic (no SMA-window warmup race) and long-only, matching the
behaviour the V1C parity gate proves on the shared signal core; the short
overlay is left to the dedicated short-leg backtests (it is preserved
byte-identical, not re-validated here).

BTC carries a gently RISING series (kept for symmetry with the S1V1C catalog;
with a fixed BULL regime its SMA is not consulted, but a real intrabar range
keeps Wilder ATR positive).

Bars are spaced exactly 1h. Each bar has a real intrabar range so Wilder ATR
is positive (required by the stop computation).

Run from anywhere::

    python tests/migration/data/s1_vd_v12/generate_s1_vd_v12_catalog.py
"""
from __future__ import annotations

import csv
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
BAR_HOURS = 1
START = "2024-01-01 00:00:00"  # naive UTC; harness parses with utc=True


def _ts_iter(n: int):
    import datetime as dt

    t = dt.datetime.strptime(START, "%Y-%m-%d %H:%M:%S")
    step = dt.timedelta(hours=BAR_HOURS)
    for _ in range(n):
        yield t.strftime("%Y-%m-%d %H:%M:%S")
        t += step


def _bar(close_prev: float, close: float, prec: int):
    """OHLC with a real range. open=prev close, high/low bracket the move."""
    o = close_prev
    hi = max(o, close) * 1.01
    lo = min(o, close) * 0.99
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
    """ETH: flat warmup (fills the Donchian buffer of 5 + the ATR window of 3),
    then a steady climb that breaks the Donchian channel high (fires the LONG
    entry), then a sharp multi-bar drop (drives close below the trailing stop /
    Donchian mid -> exit). Deterministic; no randomness.

    The 10-bar flat warmup gives donchian_n=5 a fully-populated buffer and lets
    the Wilder ATR(3) leave warmup; the 8-bar climb pushes close above the prior
    5-bar Donchian high; the 8-bar crash trips the trailing stop."""
    closes = [3000.0] * 10        # flat warmup (Donchian + ATR fill)
    c = closes[-1]
    for _ in range(8):            # uptrend -> Donchian breakout entry
        c *= 1.03
        closes.append(c)
    for _ in range(8):            # crash -> trailing-stop / mid exit
        c *= 0.93
        closes.append(c)
    for _ in range(6):            # settle
        closes.append(c)
    return closes


def _btc_closes(n: int) -> list[float]:
    """BTC: a gently RISING deterministic series with a small saw so ATR>0.
    Length matches ETH so both series cover the same window."""
    closes = []
    base = 42000.0
    for i in range(n):
        closes.append(base + i * 20.0 + (10.0 if i % 2 == 0 else -10.0))
    return closes


def main() -> None:
    eth = _eth_closes()
    btc = _btc_closes(len(eth))
    _write("ETH", eth, prec=2)
    _write("BTC", btc, prec=1)
    print(f"catalog spans {len(eth)} bars x {BAR_HOURS}h "
          f"= {len(eth) * BAR_HOURS / 24:.1f} days")


if __name__ == "__main__":
    main()
