"""Unit gate for fetch_data._candles_up_to_date — pins the F1 fix.

The startup catch-up (binance_data_refresh_loop.sh) exists because a container
restart can skip a scheduled low-cadence candle fire. The catch-up is only
effective if it can fetch the just-closed bar even seconds after a boundary —
i.e. it must NOT inherit fetch_data.py's 10-minute post-boundary settle grace.

These tests reproduce the exact 2026-07-12 incident timing (a 6h restart 44s
after the 06:00 boundary, DB frozen at the 18:00 bar) and assert:

  - normal (scheduled) mode judges the stale DB "up to date" inside the grace
    window — the behaviour the scheduled :30 fires rely on, and the reason a
    boundary-time catch-up WITHOUT --catchup would no-op; and
  - catch-up mode does NOT — it requires the just-closed bar, so the fetch runs
    and the gap closes.
"""

import sys
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parent.parent
    / "ops" / "binance-data-updater" / "scripts"
)
sys.path.insert(0, str(SCRIPTS))

from fetch_data import _candles_up_to_date  # noqa: E402

TF_6H = 6 * 3600 * 1000
TF_1D = 24 * 3600 * 1000
HOUR = 3600 * 1000


def _ms(day_hour: str) -> int:
    """'2026-07-12T00:00' -> epoch ms (UTC), via a fixed reference to avoid
    depending on wall clock."""
    from datetime import datetime, timezone

    return int(
        datetime.fromisoformat(day_hour)
        .replace(tzinfo=timezone.utc)
        .timestamp()
        * 1000
    )


def test_incident_timing_normal_mode_wrongly_says_up_to_date():
    # now = 06:00:44 UTC (44s after the 6h boundary); DB frozen at the 18:00 bar.
    now = _ms("2026-07-12T06:00") + 44_000
    db_last = _ms("2026-07-11T18:00")
    # Inside the 10-min grace, normal mode only requires the 18:00 bar -> the
    # stale DB looks "up to date" and a non-catchup fetch would skip. This is
    # exactly why the scheduled fire is skipped-then-delayed, and why a plain
    # catch-up would not close the gap.
    assert _candles_up_to_date(db_last, now, TF_6H, catchup=False) is True


def test_incident_timing_catchup_mode_requires_just_closed_bar():
    now = _ms("2026-07-12T06:00") + 44_000
    db_last = _ms("2026-07-11T18:00")
    # Catch-up drops the grace: the last fully-closed bar is 00:00, which the DB
    # lacks -> NOT up to date -> the fetch runs and pulls the 00:00 bar.
    assert _candles_up_to_date(db_last, now, TF_6H, catchup=True) is False


def test_catchup_is_a_noop_when_db_already_current():
    # Same 06:00:44 timing, but DB already has the 00:00 bar. Even in catch-up
    # mode there is nothing to do -> up to date (idempotent no-op, no re-fetch).
    now = _ms("2026-07-12T06:00") + 44_000
    db_last = _ms("2026-07-12T00:00")
    assert _candles_up_to_date(db_last, now, TF_6H, catchup=True) is True


def test_well_past_boundary_both_modes_agree():
    # now = 11:00 UTC (5h past the 06:00 boundary, outside the grace). The last
    # closed 6h bar is 00:00; a DB at 18:00 is stale in BOTH modes.
    now = _ms("2026-07-12T11:00")
    db_last = _ms("2026-07-11T18:00")
    assert _candles_up_to_date(db_last, now, TF_6H, catchup=False) is False
    assert _candles_up_to_date(db_last, now, TF_6H, catchup=True) is False


def test_grace_edge_exactly_10min_past_boundary():
    # ms_since_boundary == grace (600_000): the guard uses strict `<`, so at
    # exactly 10 min past the boundary the grace no longer applies and the
    # just-closed bar is required even in normal mode. Pins the `<` vs `<=`.
    now = _ms("2026-07-12T06:00") + 10 * 60 * 1000  # exactly 06:10:00
    db_last = _ms("2026-07-11T18:00")
    # last closed at 06:10 is the 00:00 bar; DB at 18:00 is stale -> not up to date.
    assert _candles_up_to_date(db_last, now, TF_6H, catchup=False) is False


def test_normal_mode_matches_reference_formula_across_timeframes():
    # Guards the extraction: _candles_up_to_date(..., catchup=False) must equal
    # the original inline formula for every timeframe at a spread of offsets.
    def reference(last_ms, now_ms, tf_ms):
        last_closed = (now_ms // tf_ms) * tf_ms - tf_ms
        if (now_ms - (now_ms // tf_ms) * tf_ms) < 10 * 60 * 1000:
            last_closed -= tf_ms
        return last_ms >= last_closed

    base = _ms("2026-07-12T00:00")
    for tf in (5 * 60_000, 15 * 60_000, HOUR, 4 * HOUR, TF_6H, TF_1D):
        for off_min in (0, 1, 9, 10, 11, 30, 359):
            now = base + off_min * 60_000
            for back in (0, 1, 2, 5):
                last = (now // tf) * tf - back * tf
                assert _candles_up_to_date(last, now, tf, catchup=False) == reference(
                    last, now, tf
                ), f"divergence tf={tf} off={off_min} back={back}"


def test_daily_boundary_grace_bypass():
    # 1d bar closes at 00:00 daily. Restart 44s after 00:00 with DB at the prior
    # day's bar: normal mode says up-to-date (grace); catch-up requires the
    # just-closed bar.
    now = _ms("2026-07-12T00:00") + 44_000
    db_last = _ms("2026-07-10T00:00")  # newest closed at 00:00 is 07-11
    assert _candles_up_to_date(db_last, now, TF_1D, catchup=False) is True
    assert _candles_up_to_date(db_last, now, TF_1D, catchup=True) is False
