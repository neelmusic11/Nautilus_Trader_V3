"""`ntv3 dev` — local offline strategy runner (Phase B+ BP-005, LD-B+4).

Runs a strategy on a developer laptop against a synthetic in-memory market feed
with hot-reload, so signal logic can be iterated without touching the live fleet,
Postgres, or the NUI/manager. Purely local; requires no role and no network.

Modules
=======
- ``stub_feed`` — synthetic instrument + deterministic OHLCV bar stream.
- ``runner``    — the offline ``BacktestEngine`` driver + alias resolution.
- ``command``   — the ``ntv3 dev`` CLI verb (argparse wiring + hot-reload loop).
"""
