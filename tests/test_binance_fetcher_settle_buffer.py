"""Unit gate for binance_fetcher._bar_is_final — the settle buffer (R2 F2-1).

The candle fetchers exclude the currently-forming bar by the *local* clock. If
the container clock runs ahead of Binance (or Binance is still settling the
just-closed bar) at a boundary, a still-forming bar can slip through that check
and then be frozen forever by the candles `ON CONFLICT DO NOTHING` insert. The
settle buffer rejects any bar until SETTLE_BUFFER_MS after its close.

These tests pin that behaviour directly (the fetch functions call this helper
per row), including the exact 2026-07-12 incident timing and the clock-skew
scenario the buffer exists to defuse.
"""

import sys
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parent.parent
    / "ops" / "binance-data-updater" / "scripts"
)
sys.path.insert(0, str(SCRIPTS))

from binance_fetcher import _bar_is_final, SETTLE_BUFFER_MS  # noqa: E402

TF_6H = 6 * 3600 * 1000
BOUNDARY = 6 * 3600 * 1000 * 3  # some 6h boundary in ms (18:00 epoch-ish)


def test_currently_forming_bar_excluded():
    now = BOUNDARY + 60_000  # 1 min into the current bar
    assert _bar_is_final(BOUNDARY, TF_6H, now) is False  # open == current boundary


def test_skew_forming_bar_from_earlier_open_excluded():
    # Clock-skew scenario: local clock 0.2s past the boundary, Binance still
    # forming the previous bar. The previous bar opens one tf back and closes
    # at BOUNDARY; its close is ~now, inside the buffer -> excluded.
    now = BOUNDARY + 200
    prev_open = BOUNDARY - TF_6H
    assert _bar_is_final(prev_open, TF_6H, now) is False


def test_incident_timing_just_closed_bar_accepted_after_44s():
    # 44s past the boundary (the real incident restart time): the just-closed
    # bar (open one tf back, closed at BOUNDARY) is now settled -> accepted.
    now = BOUNDARY + 44_000
    prev_open = BOUNDARY - TF_6H
    assert _bar_is_final(prev_open, TF_6H, now) is True


def test_buffer_edge_exactly_at_and_just_inside():
    prev_open = BOUNDARY - TF_6H  # closes at BOUNDARY
    # Exactly SETTLE_BUFFER_MS after close -> accepted (`<=`).
    assert _bar_is_final(prev_open, TF_6H, BOUNDARY + SETTLE_BUFFER_MS) is True
    # 1ms inside the buffer -> excluded.
    assert _bar_is_final(prev_open, TF_6H, BOUNDARY + SETTLE_BUFFER_MS - 1) is False


def test_well_past_bar_accepted():
    now = BOUNDARY + 3 * 3600 * 1000  # 3h past the boundary
    prev_open = BOUNDARY - TF_6H
    assert _bar_is_final(prev_open, TF_6H, now) is True
