"""Synthetic catalog generator for the B1.T4 parity-harness self-parity test.

Generates two committed CSV files of OHLCV bars for the parity harness to
load via NT-core ``BarDataWrangler``:

  - ``BTCUSDT-PERP_5m.csv``
  - ``ETHUSDT-PERP_5m.csv``

Per locked decision D3 (project_b1_t4_handover.md): 2 symbols × 3 days × 5m
bars, deterministic via fixed numpy seed so the files are bit-for-bit
reproducible across machines. CSV chosen over parquet for git-diff
readability.

Usage:

  python tests/migration/data/generate_synthetic_catalog.py

The generator is idempotent: re-running overwrites the files with identical
content. Symbol names map to real NT-core test instruments
(``TestInstrumentProvider.btcusdt_perp_binance()`` /
``ethusdt_perp_binance()``) so the harness doesn't have to construct custom
instrument specs.
"""
from __future__ import annotations

import hashlib
from decimal import Context, Decimal, ROUND_HALF_EVEN
from pathlib import Path

import numpy as np
import pandas as pd

CATALOG_DIR = Path(__file__).resolve().parent
START_DATE = "2024-01-01 00:00:00"
DAYS = 3
INTERVAL_MIN = 5
BARS_PER_DAY = (24 * 60) // INTERVAL_MIN  # 288
TOTAL_BARS = DAYS * BARS_PER_DAY  # 864
# Changing SEED re-rolls every committed CSV; only modify together with
# an intentional catalog refresh. The CI gate at
# tests/migration/test_catalog_matches_generator.py asserts the committed
# CSVs match what this generator produces — a SEED bump without a commit
# of the regenerated CSVs will fail that gate.
SEED = 20260604

# Per-symbol generator parameters. start_price ~ realistic ranges so the
# harness's PnL/equity numbers look reasonable in WARN logs; vol_per_step
# is per-5m geometric log-step sigma; vol_mean_usdt drives the per-bar
# volume so the G9 universe gate sees a non-trivial avg daily notional.
SYMBOLS: dict[str, dict] = {
    "BTCUSDT-PERP": {
        "start_price": 40_000.0,
        "step_sigma": 0.0010,
        "vol_mean_usdt": 1_500_000.0,
    },
    "ETHUSDT-PERP": {
        "start_price": 2_500.0,
        "step_sigma": 0.0012,
        "vol_mean_usdt": 800_000.0,
    },
}


def _build_ohlcv(start_price: float, step_sigma: float, vol_mean_usdt: float,
                 rng: np.random.Generator) -> pd.DataFrame:
    """Generate a deterministic OHLCV DataFrame for one symbol.

    Close path is a geometric Brownian motion in log space.  Open is close *
    exp(-body_jitter); high/low extend symmetrically around the open/close
    body via positive-only wick jitters. Volume is uniform around
    vol_mean_usdt expressed as a quantity (so close * volume ≈ mean USDT
    notional per bar, which is what G9 reads).
    """
    # CPU-dispatched log/exp can differ by an ulp and change eight-place
    # OHLC values. Evaluate only these functions in a fixed context and
    # return to binary64 at the original boundaries. Keep the RNG stream.
    ctx = Context(prec=50, rounding=ROUND_HALF_EVEN)

    def exp(values: np.ndarray) -> np.ndarray:
        return np.fromiter(
            (float(ctx.exp(Decimal.from_float(float(x)))) for x in values),
            dtype=np.float64, count=len(values),
        )

    log_steps = rng.normal(0.0, step_sigma, size=TOTAL_BARS)
    log_prices = float(ctx.ln(Decimal.from_float(start_price))) + np.cumsum(log_steps)
    close = exp(log_prices)

    body_jitter = rng.normal(0.0, step_sigma * 0.4, size=TOTAL_BARS)
    high_jitter = np.abs(rng.normal(0.0, step_sigma * 0.6, size=TOTAL_BARS))
    low_jitter = np.abs(rng.normal(0.0, step_sigma * 0.6, size=TOTAL_BARS))

    open_ = close * exp(-body_jitter)
    high = np.maximum(close, open_) * exp(high_jitter)
    low = np.minimum(close, open_) * exp(-low_jitter)
    qty = (rng.uniform(0.5, 1.5, size=TOTAL_BARS) * vol_mean_usdt) / close

    timestamps = pd.date_range(
        START_DATE,
        periods=TOTAL_BARS,
        freq=f"{INTERVAL_MIN}min",
    )

    return pd.DataFrame({
        "timestamp": timestamps.strftime("%Y-%m-%d %H:%M:%S"),
        "open": np.round(open_, 8),
        "high": np.round(high, 8),
        "low": np.round(low, 8),
        "close": np.round(close, 8),
        "volume": np.round(qty, 8),
    })


def _child_seed(symbol: str) -> int:
    """Deterministic per-symbol child seed independent of dict iteration order.

    The parent SEED is mixed with a stable hash of the symbol name so
    inserting a new symbol (or reordering ``SYMBOLS``) does not perturb
    the seeds — and therefore the CSV bytes — for any other symbol.
    """
    digest = hashlib.blake2b(
        f"{SEED}:{symbol}".encode("utf-8"),
        digest_size=4,
    ).digest()
    return int.from_bytes(digest, byteorder="big", signed=False)


def main() -> None:
    for symbol, params in SYMBOLS.items():
        rng = np.random.default_rng(_child_seed(symbol))
        df = _build_ohlcv(
            start_price=params["start_price"],
            step_sigma=params["step_sigma"],
            vol_mean_usdt=params["vol_mean_usdt"],
            rng=rng,
        )
        out = CATALOG_DIR / f"{symbol}_5m.csv"
        df.to_csv(out, index=False)
        print(f"Wrote {out.name} — {len(df)} bars")


if __name__ == "__main__":
    main()
