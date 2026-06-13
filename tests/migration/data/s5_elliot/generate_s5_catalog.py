"""Generate the deterministic 5m catalog for the S5 (ElliotV5HO_30m) B-007
golden-parity gate (tests/migration/test_s5_elliot_parity.py).

S5 trades on 5m bars aggregated 6->1 into synthetic 30m bars; the 30m signal
(ElliotV5HO Entry-1 + the ROI/trail/signal exit) drives orders. The parity
harness loads ``<symbol>_5m.csv`` and feeds them as 5-MINUTE bars.

The catalog is engineered so S5's UNCHANGED Entry-1 fires a real LONG entry on
ETH and the UNCHANGED exit logic fires a real exit, exercising the full live
order path (submit_order -> engine fill -> on_order_filled -> the composed
PositionMetadataService / OrderLogService / SLGateService / DailyPnLKillService
the migration introduced). BTC carries benign ranging data (it drives the
SLGate BTC-bar observe path + macro EMAs; with reg_v11 OFF it has no sizing
effect).

Entry-1 (decisions.evaluate_entry):
    close < ema_buy * dyn_offset  AND  ewo > ewo_high  AND  rsi < rsi_buy
    AND health_ok
The test sets ewo_high=-100 and rsi_buy=100 so only the ``close < ema_buy*dyn``
band has to be hit on a dip after a long climb. The exit then fires via the
mean-reversion ``signal`` (close > ema_sell*high_offset), ROI, or trail.

This generator SIMULATES the actual S5 indicator stack (NT-core EMAs/RSI/ATR +
the shared EWO) + the pure decision functions over the candidate 30m closes and
ASSERTS at least one entry + one exit fire before writing the CSVs — so the
committed catalog can never silently stop exercising the migrated path.

Run inside the runner image (needs nautilus_trader + the NS strategies pkg)::

  docker run --rm -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work --entrypoint python \
    nt-v3-nautilus-runner-test:latest \
    tests/migration/data/s5_elliot/generate_s5_catalog.py
"""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
START = "2024-01-01 00:00:00"  # naive UTC; harness parses with utc=True
BAR_MINUTES = 5


def _ts_iter(n: int):
    t = dt.datetime.strptime(START, "%Y-%m-%d %H:%M:%S")
    step = dt.timedelta(minutes=BAR_MINUTES)
    for _ in range(n):
        yield t.strftime("%Y-%m-%d %H:%M:%S")
        t += step


def _eth_30m_closes() -> list[float]:
    """30m close path: long steady climb (warms EMA200/EWO; ema50>ema200), then
    a one-bar dip (fires Entry-1), then a strong rally (fires the 'signal' /
    ROI exit). Deterministic; no randomness."""
    closes: list[float] = []
    c = 1000.0
    # Long climb: 260 bars at +0.4%/bar -> EMA200 + EWO fully warm, ema50>ema200.
    for _ in range(260):
        c *= 1.004
        closes.append(c)
    # Dip: one sharp down bar so close < ema_buy(17)*dyn_offset -> Entry-1.
    c *= 0.90
    closes.append(c)
    # Rally hard so close > ema_sell(39)*high_offset -> mean-reversion 'signal'
    # exit (also clears ROI tiers). A few bars to let it resolve.
    for _ in range(20):
        c *= 1.05
        closes.append(c)
    # Settle.
    for _ in range(10):
        closes.append(c)
    return closes


def _btc_30m_closes(n: int) -> list[float]:
    closes = []
    base = 42000.0
    for i in range(n):
        closes.append(base + (50.0 if i % 2 == 0 else -50.0))
    return closes


def _30m_to_5m(closes_30m: list[float]) -> list[dict]:
    """Expand each 30m close into 6 identical-ish 5m bars whose aggregation
    (open=first.open, high=max, low=min, close=last.close, vol=sum) reproduces a
    clean 30m bar. Each 5m sub-bar carries a small real range so ATR > 0."""
    rows: list[dict] = []
    prev_close = closes_30m[0]
    for c in closes_30m:
        o = prev_close
        # Build 6 sub-bars linearly interpolating prev_close -> c.
        for k in range(6):
            sub_close = o + (c - o) * (k + 1) / 6.0
            sub_open = o + (c - o) * k / 6.0
            hi = max(sub_open, sub_close) * 1.001
            lo = min(sub_open, sub_close) * 0.999
            rows.append({"open": sub_open, "high": hi, "low": lo,
                         "close": sub_close, "volume": 1000.0})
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


def _simulate_and_assert(eth_30m: list[float]) -> None:
    """Run the real S5 indicator stack + decision functions over the ETH 30m
    closes and assert >=1 entry + >=1 exit fire. Mirrors _process_30m_bar's
    entry/exit branch (Entry-1 only; BTC EMAs not needed for Entry-1)."""
    from nautilus_trader.indicators.averages import (
        ExponentialMovingAverage, MovingAverageType)
    from nautilus_trader.indicators.momentum import RelativeStrengthIndex
    from nautilus_trader.indicators.volatility import AverageTrueRange
    from strategies.shared.custom_indicators import EWO
    from strategies.S5.S5_ElliotV5HO_30m_Binance.core.decisions import (
        evaluate_entry, evaluate_exit)
    from strategies.S5.S5_ElliotV5HO_30m_Binance.core.signals import (
        dynamic_offset, health_ok)
    from collections import deque

    ema_buy = ExponentialMovingAverage(17)
    ema_sell = ExponentialMovingAverage(39)
    ema50 = ExponentialMovingAverage(50)
    ema200 = ExponentialMovingAverage(200)
    rsi = RelativeStrengthIndex(14, ma_type=MovingAverageType.WILDER)
    atr = AverageTrueRange(14, ma_type=MovingAverageType.WILDER)
    ewo = EWO(short_period=50, long_period=200, divisor="close")

    roi_table = sorted([(0, 0.215), (40, 0.132), (87, 0.086), (201, 0.03)],
                       key=lambda x: x[0], reverse=True)
    atr_pct_buf: deque = deque(maxlen=50)
    atr_prev_close = None
    bar_count = 0
    entry_price = None
    peak_price = None
    entry_bar = 0
    entries = exits = 0
    prev_close = eth_30m[0]
    for c in eth_30m:
        h = max(prev_close, c) * 1.001
        l = min(prev_close, c) * 0.999
        ema_buy.update_raw(c); ema_sell.update_raw(c)
        ema50.update_raw(c); ema200.update_raw(c)
        rsi.update_raw(c); atr.update_raw(h, l, c)
        ewo.update(close=c, low=l)
        bar_count += 1
        if atr.initialized and c > 0:
            atr_pct_buf.append(atr.value / c)
        atr_prev_close = c

        ready = all(i.initialized for i in (ema_buy, ema_sell, ema50, ema200,
                                            rsi, atr, ewo))
        if entry_price is not None:
            peak_price = max(peak_price or c, c)
            reason = evaluate_exit(
                close=c,
                ema_sell=ema_sell.value if ema_sell.initialized else c,
                high_offset=1.011, entry_price=entry_price, peak_price=peak_price,
                bars_held=bar_count - entry_bar, stoploss=0.189,
                custom_sl_bars=5, custom_sl_profit=0.001, custom_sl_value=0.005,
                trailing_offset=0.03, trailing_positive=0.005,
                roi_table=roi_table, time_exit_bars=24, time_exit_profit=-0.01)
            if reason is not None:
                exits += 1
                entry_price = None; peak_price = None
            prev_close = c
            continue
        if bar_count < 5 or not ready:
            prev_close = c
            continue
        dyn = dynamic_offset(atr_val=atr.value if atr.initialized else 0.0,
                             atr_prev_close=atr_prev_close, atr_pct_buf=atr_pct_buf,
                             low_offset=0.978, vol_k=0.02)
        rsi_canon = rsi.value * 100.0
        tag = evaluate_entry(
            close=c, ema_buy=ema_buy.value, dyn_offset_val=dyn,
            ewo=ewo.value, rsi=rsi_canon, health_ok_flag=health_ok(
                qv_mean_24h=None, atr_pct=None, candle_range=None,
                min_quote_vol_24h=0.0, max_atr_pct=10.0, max_candle_range_pct=10.0),
            ema50_1h=0.0, ema200_1h=0.0, btc_ema50_1h=0.0, btc_ema200_1h=0.0,
            ewo_high=-100.0, ewo_low=-17.457, rsi_buy=100)
        if tag is not None:
            entries += 1
            entry_price = c; peak_price = c; entry_bar = bar_count
        prev_close = c

    print(f"[simulate] entries={entries} exits={exits}")
    assert entries >= 1, "catalog fires no entry — adjust the dip"
    assert exits >= 1, "catalog fires no exit — adjust the rally"


def main() -> None:
    eth_30m = _eth_30m_closes()
    btc_30m = _btc_30m_closes(len(eth_30m))
    _simulate_and_assert(eth_30m)
    _write("ETH", _30m_to_5m(eth_30m), prec=4)
    _write("BTC", _30m_to_5m(btc_30m), prec=1)
    n5 = len(eth_30m) * 6
    print(f"catalog spans {len(eth_30m)} 30m bars = {n5} 5m bars "
          f"= {n5 * BAR_MINUTES / 60 / 24:.1f} days")


if __name__ == "__main__":
    main()
