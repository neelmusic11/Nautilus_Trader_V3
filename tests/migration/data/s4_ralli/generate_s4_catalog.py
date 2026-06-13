"""Generate the deterministic 5m catalog for the S4 (RalliV1) B-007
golden-parity gate (tests/migration/test_s4_ralli_parity.py).

S4 is a PURE 5m signal (no aggregation): every completed 5m bar runs
_process_5m_bar, which updates the indicator stack and then evaluates the
RalliV1 entry (EWO dip-buy, Groups A/B) / exit (stop / custom-SL / ROI /
signal) decision functions directly. The parity harness loads
``<symbol>_5m.csv`` and feeds them as 5-MINUTE bars.

The catalog is engineered so S4's UNCHANGED Group-B entry (B1) fires a real
LONG entry on ETH and the UNCHANGED ROI exit fires a real exit, exercising the
full live order path (submit_order -> engine fill -> on_order_filled -> the
composed PositionMetadataService / OrderLogService / SLGateService /
DailyPnLKillService the migration introduced). BTC carries benign ranging data
(it drives the SLGate BTC-bar observe path; with reg_v11 OFF it has no sizing
effect).

Entry B1 (decisions.evaluate_entry, ema_buy >= ema_100 branch):
    4 < rsi_4 < 35  AND  close < ema_sell*high_offset
    AND  close < ema_buy*low_offset  AND  ewo > ewo_high  AND  rsi_14 < rsi_buy
After a long climb (warms EMA200 + EWO, ema_buy>ema_100, ewo large positive),
a sharp multi-bar dip drives rsi_4/rsi_14 down and close below ema_buy*0.975.
The ROI tier (roi_0=0.04 at bars_held<40) then fires the exit on a rally.

This generator SIMULATES the actual S4 indicator stack (NT-core EMAs/HMA/SMA/RSI
+ the shared EWO with divisor='prev_low') + the pure decision functions over the
candidate 5m closes and ASSERTS at least one entry + one exit fire before
writing the CSVs — so the committed catalog can never silently stop exercising
the migrated path.

Run inside the runner image (needs nautilus_trader + the NS strategies pkg)::

  docker run --rm -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work --entrypoint python \
    nt-v3-nautilus-runner-test:latest \
    tests/migration/data/s4_ralli/generate_s4_catalog.py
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


def _eth_closes() -> list[float]:
    """5m close path designed to fire a Group-B (B1) entry then an ROI exit.

    1. Long steady climb (280 bars at +0.3%/bar) -> EMA200/EWO fully warm,
       ema_buy(14) > ema_100, EWO large positive.
    2. Sharp 3-bar dip (-4%/bar) -> close < ema_buy*0.975, rsi_4 into (4,35),
       rsi_14 < 60, EWO still > ewo_high (slow EMAs lag) -> B1 fires.
    3. Rally (+2%/bar) past the +4% ROI-0 tier -> 'roi' exit within <40 bars.
    4. Settle.
    """
    closes: list[float] = []
    c = 1000.0
    for _ in range(280):
        c *= 1.003
        closes.append(c)
    for _ in range(3):
        c *= 0.96
        closes.append(c)
    for _ in range(8):
        c *= 1.02
        closes.append(c)
    for _ in range(10):
        closes.append(c)
    return closes


def _btc_closes(n: int) -> list[float]:
    closes = []
    base = 42000.0
    for i in range(n):
        closes.append(base + (50.0 if i % 2 == 0 else -50.0))
    return closes


def _rows_from_closes(closes: list[float]) -> list[dict]:
    """Each close becomes one 5m bar with a small real range (so RSI/EWO have
    movement and HMA/EMA update cleanly). open = prev close."""
    rows: list[dict] = []
    prev_close = closes[0]
    for c in closes:
        o = prev_close
        hi = max(o, c) * 1.001
        lo = min(o, c) * 0.999
        rows.append({"open": o, "high": hi, "low": lo, "close": c,
                     "volume": 1000.0})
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


def _simulate_and_assert(eth_rows: list[dict]) -> None:
    """Run the real S4 indicator stack + decision functions over the ETH 5m
    rows and assert >=1 entry + >=1 exit fire. Mirrors _process_5m_bar's
    entry/exit branch."""
    from nautilus_trader.indicators.averages import (
        ExponentialMovingAverage, HullMovingAverage, MovingAverageType,
        SimpleMovingAverage)
    from nautilus_trader.indicators.momentum import RelativeStrengthIndex
    from strategies.shared.custom_indicators import EWO
    from strategies.S4.S4_RalliV1_Binance.core.config import RalliV1_NTConfig
    from strategies.S4.S4_RalliV1_Binance.core.decisions import (
        evaluate_entry, evaluate_exit)

    cfg = RalliV1_NTConfig(startup_bars=5)
    ema_buy = ExponentialMovingAverage(cfg.base_nb_candles_buy)
    ema_sell = ExponentialMovingAverage(cfg.base_nb_candles_sell)
    ema_50 = ExponentialMovingAverage(50)
    ema_100 = ExponentialMovingAverage(100)
    ema_200 = ExponentialMovingAverage(200)
    hma_50 = HullMovingAverage(50)
    sma_9 = SimpleMovingAverage(9)
    rsi_14 = RelativeStrengthIndex(14, ma_type=MovingAverageType.WILDER)
    rsi_4 = RelativeStrengthIndex(4, ma_type=MovingAverageType.WILDER)
    rsi_20 = RelativeStrengthIndex(20, ma_type=MovingAverageType.WILDER)
    ewo = EWO(short_period=50, long_period=200, divisor="prev_low")

    roi_table = sorted([(0, cfg.roi_0), (40, cfg.roi_40), (87, cfg.roi_87),
                        (201, cfg.roi_201)], key=lambda x: x[0], reverse=True)
    bar_count = 0
    entry_price = None
    entry_bar = 0
    entries = exits = 0

    for r in eth_rows:
        c = r["close"]; l = r["low"]
        for ind in (ema_buy, ema_sell, ema_50, ema_100, ema_200, hma_50,
                    sma_9, rsi_14, rsi_4, rsi_20):
            ind.update_raw(c)
        ewo.update(close=c, low=l)
        bar_count += 1

        ready = all(i.initialized for i in (
            ema_buy, ema_sell, ema_50, ema_100, ema_200, hma_50, sma_9,
            rsi_14, rsi_4, rsi_20, ewo))

        if entry_price is not None:
            reason = evaluate_exit(
                close=c, entry_price=entry_price,
                bars_held=bar_count - entry_bar,
                ema_sell=ema_sell.value, ema_100=ema_100.value,
                hma_50=hma_50.value, sma_9=sma_9.value,
                rsi_14=rsi_14.value * 100.0, rsi_4=rsi_4.value * 100.0,
                rsi_20=rsi_20.value * 100.0,
                high_offset=cfg.high_offset, high_offset_2=cfg.high_offset_2,
                stoploss=cfg.stoploss, custom_sl_bars=cfg.custom_sl_bars,
                custom_sl_profit=cfg.custom_sl_profit,
                custom_sl_value=cfg.custom_sl_value, roi_table=roi_table)
            if reason is not None:
                exits += 1
                entry_price = None
            continue
        if bar_count < cfg.startup_bars or not ready:
            continue
        tag = evaluate_entry(
            close=c, ema_buy=ema_buy.value, ema_sell=ema_sell.value,
            ema_100=ema_100.value, sma_9=sma_9.value, ewo=ewo.value,
            rsi_14=rsi_14.value * 100.0, rsi_4=rsi_4.value * 100.0,
            low_offset=cfg.low_offset, low_offset_2=cfg.low_offset_2,
            high_offset=cfg.high_offset, ewo_high=cfg.ewo_high,
            ewo_high_2=cfg.ewo_high_2, ewo_low=cfg.ewo_low,
            rsi_buy=cfg.rsi_buy, rsi_buy_2=cfg.rsi_buy_2)
        if tag is not None:
            entries += 1
            entry_price = c
            entry_bar = bar_count

    print(f"[simulate] entries={entries} exits={exits}")
    assert entries >= 1, "catalog fires no entry — adjust the dip"
    assert exits >= 1, "catalog fires no exit — adjust the rally"


def main() -> None:
    eth_closes = _eth_closes()
    eth_rows = _rows_from_closes(eth_closes)
    btc_rows = _rows_from_closes(_btc_closes(len(eth_closes)))
    _simulate_and_assert(eth_rows)
    _write("ETH", eth_rows, prec=4)
    _write("BTC", btc_rows, prec=1)
    n5 = len(eth_closes)
    print(f"catalog spans {n5} 5m bars = {n5 * BAR_MINUTES / 60 / 24:.2f} days")


if __name__ == "__main__":
    main()
