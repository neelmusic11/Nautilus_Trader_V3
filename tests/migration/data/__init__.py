"""Catalog data for tests/migration/.

This directory holds the tiny synthetic catalog committed to the repo per
locked decision D3 (2026-06-04 session): 2 symbols × 3 days × 5m bars,
generated deterministically by ``generate_synthetic_catalog.py``.

Real per-strategy 30d catalogs (for B.2 / B.3 / D.0.2 migrations) live
OUTSIDE this directory — they're sourced from
``/home/neelesh/NT-V3/data/cold-archive/candles_5m/year=YYYY/month=MM/``
and referenced by absolute path in each per-strategy parity test.

This directory's data is sized for fast CI runtime (target ≤ 5 s for the
self-parity test under BacktestEngine).
"""
