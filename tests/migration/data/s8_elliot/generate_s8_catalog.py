"""Generate the deterministic 5m catalog for the S8 (ElliotV5HO_5m) B-007
golden-parity gate (tests/migration/test_s8_elliot_5m_parity.py).

S8 is a PURE 5m strategy (unlike S5, which aggregates 6 5m -> 30m). on_bar
dispatches straight to ``_process_5m`` per completed 5m bar; the ElliotV5HO
Entry (sig1 / sig2) + the ROI/trail/hard-stop/signal exit drive orders. The
parity harness loads ``<symbol>_5m.csv`` and feeds them as 5-MINUTE bars.

The catalog is engineered so S8's UNCHANGED entry fires a real LONG entry on
ETH and the UNCHANGED exit logic fires a real exit, exercising the full live
order path (submit_order -> engine fill -> on_order_filled -> the composed
PositionMetadataService / OrderLogService / SLGateService / DailyPnLKillService
the migration introduced). BTC carries benign ranging data (consumed only by the
BTC-1h branch, which S8 subscribes ONLY when g1/reg_v11 are enabled — both OFF
in the parity config; loaded purely to keep the harness symmetric).

S8 entry (in _process_5m):
    sig1 = close < ema_buy*low_offset AND ewo > ewo_high AND rsi < rsi_buy
    sig2 = close < ema_buy*low_offset AND ewo < ewo_low
The test sets ewo_high=-100 and rsi_buy=100 so sig1 fires once the
``close < ema_buy(17)*0.978`` dip band is hit. The exit fires via the
mean-reversion ``signal`` (close > ema_sell(39)*high_offset), or ROI/trail.

This generator SIMULATES S8's EXACT INLINE indicator math (the EMA recurrences +
the Wilder RSI in ElliotV5HO_5m_NT._update_indicators — S8's core/ dir is empty;
all logic is inline) over the candidate 5m closes and ASSERTS at least one entry
+ one exit fire before writing the CSVs.

Run inside the runner image (needs the NS strategies pkg)::

  docker run --rm -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work --entrypoint python \
    nt-v3-nautilus-runner-test:latest \
    tests/migration/data/s8_elliot/generate_s8_catalog.py
"""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
START = "2024-01-01 00:00:00"  # naive UTC; harness parses with utc=True
BAR_MINUTES = 5

# S8 config defaults exercised by the parity test.
STARTUP_BARS = 79
BASE_NB_BUY = 17
BASE_NB_SELL = 39
LOW_OFFSET = 0.978
HIGH_OFFSET = 1.011
EWO_HIGH = -100.0   # parity-test override (mirror _build_config)
EWO_LOW = -17.457
RSI_BUY = 100       # parity-test override
STOPLOSS = 0.189
TRAILING_POSITIVE = 0.005
TRAILING_OFFSET = 0.03


def _ts_iter(n: int):
    t = dt.datetime.strptime(START, "%Y-%m-%d %H:%M:%S")
    step = dt.timedelta(minutes=BAR_MINUTES)
    for _ in range(n):
        yield t.strftime("%Y-%m-%d %H:%M:%S")
        t += step


def _eth_5m_closes() -> list[float]:
    """5m close path: long steady climb (warms EMA200/EWO; ema50>ema200), then a
    one-bar dip (fires entry via close<ema_buy*low_offset), then a strong rally
    (fires the mean-reversion 'signal' exit / ROI). Deterministic."""
    closes: list[float] = []
    c = 1000.0
    for _ in range(300):       # climb, well past the 79-bar startup gate
        c *= 1.004
        closes.append(c)
    c *= 0.90                  # one sharp dip bar -> entry sig1
    closes.append(c)
    for _ in range(25):        # hard rally -> signal exit / ROI
        c *= 1.05
        closes.append(c)
    for _ in range(10):        # settle
        closes.append(c)
    return closes


def _btc_5m_closes(n: int) -> list[float]:
    return [42000.0 + (50.0 if i % 2 == 0 else -50.0) for i in range(n)]


def _closes_to_rows(closes: list[float]) -> list[dict]:
    rows: list[dict] = []
    prev_close = closes[0]
    for c in closes:
        o = prev_close
        hi = max(o, c) * 1.001
        lo = min(o, c) * 0.999
        rows.append({"open": o, "high": hi, "low": lo, "close": c, "volume": 1000.0})
        prev_close = c
    return rows


def _write(symbol: str, rows: list[dict], prec: int) -> None:
    out = []
    for ts, r in zip(_ts_iter(len(rows)), rows):
        out.append({
            "timestamp": ts,
            "open": round(r["open"], prec),
            "high": round(r["high"], prec),
            "low": round(r["low"], prec),
            "close": round(r["close"], prec),
            "volume": r["volume"],
        })
    path = OUT_DIR / f"{symbol}_5m.csv"
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["timestamp", "open", "high", "low",
                                           "close", "volume"])
        w.writeheader()
        w.writerows(out)
    print(f"wrote {path}  ({len(out)} 5m bars)")


def _simulate_and_assert(eth_5m: list[float]) -> None:
    """Replicate S8's EXACT inline indicator + decision math and assert >=1 entry
    + >=1 exit fire. Mirrors ElliotV5HO_5m_NT._update_indicators + _process_5m.
    S8's core/ is empty; all math is the inline recurrence below, copied 1:1."""
    from strategies.S8.S8_ElliotV5HO_5m_Binance.ElliotV5HO_5m_NT import (
        ElliotV5HOConfig, _wilder_rsi,
    )

    cfg = ElliotV5HOConfig()
    a_buy = 2.0 / (BASE_NB_BUY + 1)
    a_sell = 2.0 / (BASE_NB_SELL + 1)
    a50 = 2.0 / 51
    a200 = 2.0 / 201

    ema_buy = ema_sell = ema50 = ema200 = None
    rsi_prev = rsi_g = rsi_l = rsi_val = None
    rsi_n = 0
    rsi_g_sum = rsi_l_sum = 0.0

    bar_count = 0
    entry_price = peak = None
    entry_idx = 0
    entries = exits = 0

    def roi_threshold(held_min: float) -> float:
        if held_min >= 201:
            return cfg.roi_201
        if held_min >= 87:
            return cfg.roi_87
        if held_min >= 40:
            return cfg.roi_40
        return cfg.roi_0

    for i, close in enumerate(eth_5m):
        if ema_buy is None:
            ema_buy = ema_sell = ema50 = ema200 = close
        else:
            ema_buy += a_buy * (close - ema_buy)
            ema_sell += a_sell * (close - ema_sell)
            ema50 += a50 * (close - ema50)
            ema200 += a200 * (close - ema200)
        if rsi_prev is not None:
            chg = close - rsi_prev
            gain = max(chg, 0.0)
            loss = max(-chg, 0.0)
            if rsi_n < 14:
                rsi_g_sum += gain
                rsi_l_sum += loss
                rsi_n += 1
                if rsi_n == 14:
                    rsi_g = rsi_g_sum / 14
                    rsi_l = rsi_l_sum / 14
                    rs = rsi_g / rsi_l if rsi_l > 1e-10 else 1e9
                    rsi_val = 100.0 - 100.0 / (1.0 + rs)
            else:
                rsi_g, rsi_l, rsi_val = _wilder_rsi(rsi_g, rsi_l, gain, loss)
        rsi_prev = close
        bar_count += 1

        if bar_count < STARTUP_BARS:
            continue

        if entry_price is not None:
            peak = max(peak, close)
            profit = (close - entry_price) / entry_price
            if close <= entry_price * (1.0 - STOPLOSS):
                exits += 1; entry_price = None; continue
            if profit >= TRAILING_OFFSET:
                if close < peak * (1.0 - TRAILING_POSITIVE):
                    exits += 1; entry_price = None; continue
            held_min = (i - entry_idx) * BAR_MINUTES
            if profit >= roi_threshold(held_min):
                exits += 1; entry_price = None; continue
            if ema_sell is not None and close > ema_sell * HIGH_OFFSET:
                exits += 1; entry_price = None; continue
            continue

        if (ema_buy is not None and ema50 is not None and ema200 is not None
                and rsi_val is not None):
            ewo = (ema50 - ema200) / close * 100.0
            below = close < ema_buy * LOW_OFFSET
            sig1 = below and ewo > EWO_HIGH and rsi_val < RSI_BUY
            sig2 = below and ewo < EWO_LOW
            if sig1 or sig2:
                entries += 1; entry_price = close; peak = close; entry_idx = i

    print(f"[simulate] entries={entries} exits={exits}")
    assert entries >= 1, "catalog fires no entry — adjust the dip"
    assert exits >= 1, "catalog fires no exit — adjust the rally"


def main() -> None:
    eth_5m = _eth_5m_closes()
    btc_5m = _btc_5m_closes(len(eth_5m))
    _simulate_and_assert(eth_5m)
    _write("ETH", _closes_to_rows(eth_5m), prec=4)
    _write("BTC", _closes_to_rows(btc_5m), prec=1)
    n5 = len(eth_5m)
    print(f"catalog spans {n5} 5m bars = {n5 * BAR_MINUTES / 60 / 24:.1f} days")


if __name__ == "__main__":
    main()
