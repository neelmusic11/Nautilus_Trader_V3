"""Generate the deterministic 15m + 1h catalog for the S3 (MacheteV8b) B-007
golden-parity gate (tests/migration/test_s3_machete_parity.py).

Unlike S4/S5 (single 5m stream — S5 aggregates 5m->30m internally, S4 is a pure
5m signal), S3 is a TWO-TIMEFRAME strategy: it subscribes per-pair 15m SIGNAL
bars + per-pair 1h INFORMATIVE bars + BTC 1h (G1 / SLGate observe). on_bar
dispatches by bar aggregation:
  - 1h pair bar  -> _process_1h  (SSL ATR channel + Ichimoku tenkan/kijun)
  - 15m pair bar -> _process_15m (6 sub-signals; entry gated by _entry_filter_1h)
  - BTC 1h bar   -> _btc_1h buffer + _sl_on_btc_bar (SLGate observe; inert here)

So the S3 parity harness (_S3ParityRunner in the test) feeds BOTH a
``<symbol>_15m.csv`` stream (at 15-MINUTE) and a ``<symbol>_1h.csv`` stream (at
1-HOUR) per symbol. This generator produces both, engineered so S3's UNCHANGED
`adx_smas` sub-signal (ADX>25 AND SMA3(close) crosses above SMA6(close)) fires a
real LONG entry on ETH while the 1h informative filter (SSL bullish + higher-
high up_trend + tenkan>kijun + above-cloud) is satisfied, then the UNCHANGED
hard -10% stop OR the 1h SSL-cross exit fires a real exit — exercising the full
live order path (submit_order -> engine fill -> on_order_filled -> the composed
PositionMetadataService / OrderLogService / SLGateService / DailyPnLKillService
the migration introduced). BTC carries a benign matching uptrend (its 1h bars
drive the SLGate BTC-bar observe path; with every SLGate gate OFF it has no
sizing/blocking effect).

The two streams are kept time-consistent: the 1h closes are the every-4th 15m
close, so the 1h SSL/Ichimoku state a real run would see is reproduced. The
generator SIMULATES S3's actual indicator stack + sub-signal + 1h filter (by
driving the FROZEN v1 class through a real engine) and ASSERTS at least one
entry + exit fire before writing — so the committed catalog can never silently
stop exercising the path.

Run inside the runner image (needs nautilus_trader + the NS strategies pkg)::

  docker run --rm -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work --entrypoint python \
    nt-v3-nautilus-runner-test:latest \
    tests/migration/data/s3_machete/generate_s3_catalog.py
"""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
START = "2024-01-01 00:00:00"  # naive UTC; harness parses with utc=True
BAR_15M_MINUTES = 15


def _ts_iter(n: int, step_minutes: int):
    t = dt.datetime.strptime(START, "%Y-%m-%d %H:%M:%S")
    step = dt.timedelta(minutes=step_minutes)
    for _ in range(n):
        yield t.strftime("%Y-%m-%d %H:%M:%S")
        t += step


def _eth_15m_closes() -> list[float]:
    """15m close path engineered to fire S3's UNCHANGED `hlhb` sub-signal — a
    fresh CROSS, not a sustained state. NOTE: `adx_smas` is structurally dead in
    S3 (it compares st.prev_sma3/prev_sma6 against sma3/sma6 that are computed
    from the SAME post-append c6 buffer, so prev==current and the cross is never
    True) — that is a faithful pre-existing quirk we must NOT fix, so we target
    `hlhb` (RSI10(hl2) crosses above 50 AND EMA5(close) crosses above EMA10(close)
    AND ADX>25) instead, whose prev_* are genuine prior-bar values.

    Shape:
      1) steady climb: warm ADX/EMA5/EMA10/RSI/SMA200/TEMA + the 1h SSL ATR
         channel (>=14 1h bars) + Ichimoku tenkan(20)/kijun(60) -> 1h filter open
         and trending up (so _entry_filter_1h passes).
      2) a DIP: pull back so EMA5<EMA10 and RSI<50 (arm the cross).
      3) a RECOVERY RALLY: sharp up-move so RSI crosses back above 50 AND EMA5
         crosses back above EMA10 with ADX>25 -> hlhb fires the LONG entry.
      4) a SHARP DROP: breach the -10% hard stop -> exit.
    """
    closes: list[float] = []
    px = 1000.0
    # 1) steady climb (warmup) — long enough to seat all indicators + 60+ 1h bars
    for _ in range(300):
        px *= 1.0025
        closes.append(px)
    # 2) dip: ~10 bars of -0.6%/bar so EMA5 drops below EMA10 and RSI<50
    for _ in range(10):
        px *= 0.994
        closes.append(px)
    # 3) recovery rally: ~12 bars of +1.0%/bar so RSI crosses >50 and EMA5
    #    crosses back above EMA10 (the hlhb cross) with ADX still >25
    for _ in range(12):
        px *= 1.010
        closes.append(px)
    # 4) hold a couple bars so the entry fill is observed in-position + up
    for _ in range(4):
        px *= 1.001
        closes.append(px)
    # 5) sharp multi-bar drop: -4%/bar for 6 bars -> breach -10% hard stop
    for _ in range(6):
        px *= 0.96
        closes.append(px)
    # 6) tail so the exit fill is observed and the run ends flat
    for _ in range(8):
        px *= 0.999
        closes.append(px)
    return closes


def _rows_from_closes(closes: list[float], step_minutes: int) -> list[dict]:
    rows: list[dict] = []
    prev = closes[0]
    ts = list(_ts_iter(len(closes), step_minutes))
    for i, c in enumerate(closes):
        o = prev
        hi = max(o, c) * 1.001
        lo = min(o, c) * 0.999
        rows.append({
            "timestamp": ts[i],
            "open": o, "high": hi, "low": lo, "close": c,
            "volume": 1_000_000.0,
        })
        prev = c
    return rows


def _to_1h(closes_15m: list[float]) -> list[float]:
    return [closes_15m[i] for i in range(3, len(closes_15m), 4)]


def _write(symbol: str, rows: list[dict], suffix: str, prec: int) -> None:
    path = OUT_DIR / f"{symbol}_{suffix}.csv"
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["timestamp", "open", "high", "low", "close", "volume"])
        for r in rows:
            w.writerow([
                r["timestamp"],
                f"{r['open']:.{prec}f}", f"{r['high']:.{prec}f}",
                f"{r['low']:.{prec}f}", f"{r['close']:.{prec}f}",
                f"{r['volume']:.1f}",
            ])
    print(f"  wrote {path.name}: {len(rows)} bars")


def _simulate_and_assert() -> None:
    from tests.migration.test_s3_machete_parity import (
        _CfgV1, STRATEGY_V1, _run_capture, _v1_module,
    )
    import _pytest.monkeypatch as _mp
    mp = _mp.MonkeyPatch()
    try:
        trace = _run_capture(mp, STRATEGY_V1, _CfgV1, _v1_module())
    finally:
        mp.undo()
    print(f"[simulate] entries={len(trace.entry_events)} "
          f"exits={len(trace.exit_events)} gates={len(trace.gate_decisions)}")
    assert len(trace.entry_events) >= 1, "catalog fires no entry — adjust the burst"
    assert len(trace.exit_events) >= 1, "catalog fires no exit — adjust the drop"


def main() -> None:
    eth_closes = _eth_15m_closes()
    eth_15m = _rows_from_closes(eth_closes, BAR_15M_MINUTES)
    eth_1h = _rows_from_closes(_to_1h(eth_closes), 60)
    btc_closes = [c * 40.0 for c in eth_closes]
    btc_15m = _rows_from_closes(btc_closes, BAR_15M_MINUTES)
    btc_1h = _rows_from_closes(_to_1h(btc_closes), 60)

    print(f"catalog: {len(eth_15m)} 15m bars "
          f"({len(eth_15m) * BAR_15M_MINUTES / 60 / 24:.2f} days), "
          f"{len(eth_1h)} 1h bars")
    _write("ETH", eth_15m, "15m", prec=4)
    _write("ETH", eth_1h, "1h", prec=4)
    _write("BTC", btc_15m, "15m", prec=1)
    _write("BTC", btc_1h, "1h", prec=1)
    # Base ParityRunner.__init__ fail-fast checks for `<symbol>_5m.csv`;
    # _S3ParityRunner._load_data overrides loading (feeds 15m+1h) and ignores
    # the alias. Write a copy so the base existence check passes.
    import shutil
    for sym in ("ETH", "BTC"):
        shutil.copyfile(OUT_DIR / f"{sym}_15m.csv", OUT_DIR / f"{sym}_5m.csv")
        print(f"  wrote {sym}_5m.csv (alias of {sym}_15m.csv for base validator)")
    _simulate_and_assert()
    print("catalog OK — fires >=1 entry + >=1 exit through the frozen v1 class")


if __name__ == "__main__":
    main()
