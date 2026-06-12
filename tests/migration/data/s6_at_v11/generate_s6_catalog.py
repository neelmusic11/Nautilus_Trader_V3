"""Generate the deterministic 6h catalog for the S6 (AdaptiveTrendV11) B-006
golden-parity gate (tests/migration/test_s6_at_v11_parity.py).

S6 trades on 6-HOUR bars over a logical universe ({"BTC", "ETH"} here). The
parity harness loads ``<symbol>_5m.csv`` (the ``_5m`` suffix is the harness's
fixed filename convention — the *content* is whatever bar_spec the runner is
told to use; the S6 test passes ``bar_spec="6-HOUR-LAST-EXTERNAL"``).

The catalog is engineered so that — with the deterministic MonthPlan the test
injects in place of the PG-backed ``_calibrate`` (a live dependency, stubbed
EQUALLY for v1 and v2) — S6's UNCHANGED momentum signal fires a real LONG entry
on ETH and the UNCHANGED ATR trailing-stop fires a real exit, exercising the
full live order path (submit_order -> engine fill -> on_order_filled -> the
composed PositionMetadataService / OrderLogService that the migration
introduced). BTC carries benign ranging data (it drives regime + the monthly
recalibration trigger; the injected plan keeps long_mult fixed at 1.0).

Bars are spaced exactly 6h. Each bar has a real intrabar range so Wilder ATR
is positive (required by both _check_entry and _compute_new_stop).

Run from anywhere::

    python tests/migration/data/s6_at_v11/generate_s6_catalog.py
"""
from __future__ import annotations

import csv
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
BAR_HOURS = 6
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
    """ETH: 30-bar flat warmup (fills the >=max(L,14)+5 buffer + ATR window),
    then a steady ~1.5%/bar climb for ~12 bars (fires the LONG momentum gate),
    then a sharp multi-bar drop (drives close below the ATR trailing stop ->
    exit). Deterministic; no randomness."""
    closes = [3000.0] * 30
    c = closes[-1]
    for _ in range(12):           # uptrend -> momentum entry
        c *= 1.015
        closes.append(c)
    for _ in range(10):           # crash -> trailing-stop exit
        c *= 0.95
        closes.append(c)
    for _ in range(8):            # settle
        closes.append(c)
    return closes


def _btc_closes(n: int) -> list[float]:
    """BTC: gentle deterministic ranging around 42k with a small saw so ATR>0.
    Length matches ETH so both series cover the same window."""
    closes = []
    base = 42000.0
    for i in range(n):
        closes.append(base + (50.0 if i % 2 == 0 else -50.0))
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
