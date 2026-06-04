"""Behavioural + AST regression tests for the kill-switch PnL units contract.

Reference incident (2026-06-04 13:00:07 UTC)
--------------------------------------------
The kill-switch daemon fired on S4 ralli-v1 with diagnostic
``daily_loss -171.97% < -5% (strategy: s4_ralli_v1_binance_nt)``. The
actual loss was -1.72% on a single closed trade — a routine intraday
move, not a fleet-wide crisis. The threshold was correct (-5%); the
units were wrong.

Root cause: ``ops/telegram-relay/pg_live_trades.py:get_pnl_today_all``
(and four siblings) multiplied the per-trade fractional return by 100
and returned percent-points (``-1.72``), while every consumer in the
codebase (``kill_switch_daemon.DAILY_LOSS_THRESHOLD = -0.05``,
``daily_summary.py``, ``bot_handler._cmd_summary``, …) compares and
formats those numbers as FRACTIONS. The comparison ``-1.72 < -0.05``
trips on any closed losing trade ≥ ~5 bp of stake, fan-out PAUSEs the
fleet, and FORCE_EXITs every open position. The fix removes the
``* 100.0`` from all five sites so the functions return fractions.

This file locks in the contract three ways:

  1. Unit test on the bare arithmetic — drive a known stake + PnL
     through ``get_pnl_today_all`` with a mocked PG cursor and assert
     the returned value is the FRACTION, not 100× the fraction.
  2. Daemon-level test — stub ``queries.get_pnl_today`` to return a
     fractional -1% and assert the daemon does NOT trip
     (the routine-loss false-positive case).
  3. AST regression — read the source of ``pg_live_trades.py`` and
     assert no remaining ``* 100.0`` multiplier next to the per-trade
     ``pnl_usdt / stake`` formula. If a future contributor adds back
     the multiplier "to match SQLite-era percent-points", this test
     fails immediately.

See project_telegram_killswitch_incident_2026_06_04.md for the full
2026-06-04 forensic record.
"""
from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


# ── 1. Arithmetic contract — pg_live_trades returns fractions ──────────────


def _mock_query(rows):
    """Patch pg_live_trades._query to return the supplied rows."""
    import pg_live_trades
    return patch.object(pg_live_trades, "_query", return_value=rows)


def test_get_pnl_today_all_returns_fraction_not_percent_points():
    """A real -1% closed trade must surface as fraction -0.01, NOT -1.0.

    This is the smoking-gun assertion from the 2026-06-04 incident: with
    the broken ``* 100.0`` multiplier, get_pnl_today_all returned -1.0
    for a -1% loss, then DAILY_LOSS_THRESHOLD = -0.05 caused
    ``-1.0 < -0.05`` to trip the kill switch on routine noise.
    """
    import pg_live_trades

    # Single trade: 100 USDT stake (entry 1.0 × qty 100), -1.00 USDT PnL.
    # Fractional return = -1.00 / 100.00 = -0.01 (= -1%).
    rows = [
        {
            "strategy_id": "s4_ralli_v1_binance_nt",
            "entry_price": 1.0,
            "qty": 100.0,
            "pnl_usdt": -1.00,
        },
    ]
    with _mock_query(rows):
        result = pg_live_trades.get_pnl_today_all()

    assert "s4_ralli_v1_binance_nt" in result
    pnl = result["s4_ralli_v1_binance_nt"]
    # Tolerance handles round(..., 6) tail; expected value is -0.01.
    assert abs(pnl - (-0.01)) < 1e-6, (
        f"get_pnl_today_all must return fractional -0.01 for a -1% trade; "
        f"got {pnl!r}. If this value is ~-1.0 the * 100.0 percent-point "
        f"multiplier regressed (incident 2026-06-04)."
    )


def test_get_pnl_today_all_aggregates_multiple_trades():
    """Two trades on the same strategy sum at the fractional level."""
    import pg_live_trades

    rows = [
        {"strategy_id": "X", "entry_price": 1.0, "qty": 100.0, "pnl_usdt": -1.0},   # -1%
        {"strategy_id": "X", "entry_price": 1.0, "qty": 100.0, "pnl_usdt": -2.0},   # -2%
    ]
    with _mock_query(rows):
        result = pg_live_trades.get_pnl_today_all()
    assert abs(result["X"] - (-0.03)) < 1e-6, result


def test_get_pnl_today_all_threshold_does_not_trip_on_routine_loss():
    """End-to-end contract: a -3% day on a strategy MUST NOT exceed the
    fractional -5% kill-switch threshold."""
    import pg_live_trades

    rows = [
        {"strategy_id": "X", "entry_price": 1.0, "qty": 100.0, "pnl_usdt": -3.0},
    ]
    with _mock_query(rows):
        result = pg_live_trades.get_pnl_today_all()
    pnl = result["X"]
    assert pnl >= -0.05, (
        f"Routine -3% day should be above the -5% kill-switch threshold; "
        f"got pnl={pnl!r}. If this is ~-3.0 the percent-points bug is back."
    )


def test_get_pnl_today_all_threshold_trips_on_real_crisis():
    """The threshold MUST still trip when daily PnL is genuinely below -5%."""
    import pg_live_trades

    rows = [
        {"strategy_id": "X", "entry_price": 1.0, "qty": 100.0, "pnl_usdt": -6.0},
    ]
    with _mock_query(rows):
        result = pg_live_trades.get_pnl_today_all()
    pnl = result["X"]
    assert pnl < -0.05, (
        f"A -6% day must trip the -5% kill-switch threshold; got pnl={pnl!r}"
    )


def test_get_pnl_today_for_single_strategy_returns_fraction():
    import pg_live_trades

    rows = [
        {"entry_price": 1.0, "qty": 100.0, "pnl_usdt": -1.50},
    ]
    with _mock_query(rows):
        result = pg_live_trades.get_pnl_today_for("X")
    assert abs(result - (-0.015)) < 1e-6, result


def test_get_pnl_today_all_zero_stake_handled():
    """Defensive: a row with zero stake (data quality issue) must not
    raise ZeroDivisionError and must contribute 0.0 (not NaN, not inf)."""
    import pg_live_trades

    rows = [
        {"strategy_id": "X", "entry_price": 0.0, "qty": 0.0, "pnl_usdt": -1.0},
    ]
    with _mock_query(rows):
        result = pg_live_trades.get_pnl_today_all()
    assert result["X"] == 0.0, result


# ── 2. Daemon-level — fractional input must NOT trip threshold ─────────────


def test_kill_switch_does_not_trip_on_minus_1pct_day(monkeypatch):
    """End-to-end: drive a -1% fractional daily PnL through the daemon's
    queries layer and assert the daemon does NOT issue a kill.

    This catches the 2026-06-04 incident as a behavioural regression: if
    a future refactor reintroduces the percent-points scaling on
    ``get_pnl_today_all``, the daemon's threshold check (``-1.0 < -0.05``)
    will trip again and this test will fail."""
    # Import the daemon with module-cache isolation per the existing
    # test_kill_switch_daemon_force_exit_payload.py pattern.
    for mod_name in ("queries", "kill_switch_daemon", "commands_writer", "dsn"):
        monkeypatch.delitem(sys.modules, mod_name, raising=False)
    daemon = importlib.import_module("kill_switch_daemon")

    fake_queries = MagicMock(spec=[
        "_trades_available",
        "get_pnl_today",
        "find_consec_loss_breaches",
        "get_nui_capital_state",
        "get_nui_equity_with_peak",
    ])
    fake_queries._trades_available = MagicMock(return_value=True)
    # -1% fractional daily loss for a real strategy — should NOT trip the
    # -5% (-0.05 fractional) threshold.
    fake_queries.get_pnl_today = MagicMock(
        return_value={"s4_ralli_v1_binance_nt": -0.01},
    )
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=([], []))
    fake_queries.get_nui_capital_state = MagicMock(return_value={})
    fake_queries.get_nui_equity_with_peak = MagicMock(return_value={})

    monkeypatch.setitem(sys.modules, "queries", fake_queries)
    monkeypatch.setattr(daemon, "DAILY_LOSS_THRESHOLD", -0.05, raising=True)
    monkeypatch.setattr(daemon, "MAX_DRAWDOWN_THRESHOLD", -0.15, raising=True)
    monkeypatch.setattr(daemon, "CONSEC_LOSSES", 5, raising=True)
    monkeypatch.setattr(daemon, "SEED_GRACE_S", 600, raising=True)
    monkeypatch.setattr(daemon, "INITIAL_SANITY_PCT", 0.10, raising=True)

    reason = daemon._check_thresholds()
    assert reason is None, (
        f"Daemon must not trip on a -1% fractional daily loss against a "
        f"-5% threshold; got reason={reason!r}. If reason mentions "
        f"'daily_loss', the units regressed (incident 2026-06-04)."
    )


def test_kill_switch_trips_on_minus_6pct_day(monkeypatch):
    """The same code path must still trip when daily PnL genuinely
    breaches the threshold."""
    for mod_name in ("queries", "kill_switch_daemon", "commands_writer", "dsn"):
        monkeypatch.delitem(sys.modules, mod_name, raising=False)
    daemon = importlib.import_module("kill_switch_daemon")

    fake_queries = MagicMock(spec=[
        "_trades_available",
        "get_pnl_today",
        "find_consec_loss_breaches",
        "get_nui_capital_state",
        "get_nui_equity_with_peak",
    ])
    fake_queries._trades_available = MagicMock(return_value=True)
    fake_queries.get_pnl_today = MagicMock(
        return_value={"s4_ralli_v1_binance_nt": -0.06},
    )
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=([], []))
    fake_queries.get_nui_capital_state = MagicMock(return_value={})
    fake_queries.get_nui_equity_with_peak = MagicMock(return_value={})

    monkeypatch.setitem(sys.modules, "queries", fake_queries)
    monkeypatch.setattr(daemon, "DAILY_LOSS_THRESHOLD", -0.05, raising=True)
    monkeypatch.setattr(daemon, "MAX_DRAWDOWN_THRESHOLD", -0.15, raising=True)
    monkeypatch.setattr(daemon, "CONSEC_LOSSES", 5, raising=True)
    monkeypatch.setattr(daemon, "SEED_GRACE_S", 600, raising=True)
    monkeypatch.setattr(daemon, "INITIAL_SANITY_PCT", 0.10, raising=True)

    reason = daemon._check_thresholds()
    assert reason is not None, (
        "Daemon must trip on a -6% fractional daily loss against a -5% threshold"
    )
    assert "daily_loss" in reason, reason
    assert "s4_ralli_v1_binance_nt" in reason, reason


# ── 3. AST regression — no `* 100.0` multiplier next to pnl_usdt / stake ──


def test_pg_live_trades_has_no_percent_point_multiplier():
    """Read pg_live_trades.py and assert no per-trade computation
    multiplies ``pnl_usdt / stake`` by 100. A re-introduction of the
    multiplier (in any of several common formulations) would silently
    revive the 2026-06-04 incident.

    F3 audit fix — broadened the pattern set to also catch
    ``pnl_abs * 100 / stake``, ``(pnl / stake) * 100``, and any single-
    line ``... * 100`` (or ``* 100.0``) inside the PnL-deriving functions.
    """
    src = (RELAY_DIR / "pg_live_trades.py").read_text()

    # Locate the functions that DERIVE per-trade percent / fraction.
    # Any ``* 100`` anywhere inside these function bodies is the smoking
    # gun for the incident pattern.
    pnl_function_names = (
        "get_pnl_today_all",
        "get_pnl_today_for",
        "get_recent_closed_for",
        "get_pnl_ndays_all",
        "get_closed_trades_all",
        "get_performance_by_symbol_all",
    )

    # Slice source into per-function bodies by walking from `def NAME` to
    # the next top-level `def ` or EOF.
    lines = src.splitlines()
    funcs: dict[str, tuple[int, int]] = {}
    for i, ln in enumerate(lines):
        for fname in pnl_function_names:
            if ln.startswith(f"def {fname}(") or ln.startswith(f"def {fname} ("):
                # Find end: next top-level def OR EOF.
                end = len(lines)
                for j in range(i + 1, len(lines)):
                    if lines[j].startswith("def ") or lines[j].startswith("class "):
                        end = j
                        break
                funcs[fname] = (i, end)

    bad_lines: list[str] = []
    # Two patterns:
    #   (a) anywhere matching `* 100` (or `* 100.0`) — direct multiplier.
    #   (b) anywhere matching `/ stake` followed soon after by `* 100`.
    pat_mul100 = re.compile(r"\*\s*100(?:\.0+)?\b")
    for fname, (start, end) in funcs.items():
        for idx in range(start, end):
            ln = lines[idx]
            stripped = ln.strip()
            # Skip pure comments and docstring-only lines so a comment like
            # ``# multiply by 100`` doesn't false-trip the gate.
            if stripped.startswith("#"):
                continue
            if pat_mul100.search(ln):
                bad_lines.append(f"{fname} (line {idx + 1}): {stripped}")

    assert not bad_lines, (
        "pg_live_trades.py contains a `* 100` multiplier inside one of the "
        "per-trade PnL-deriving functions. Per incident 2026-06-04 these "
        "must return FRACTIONS (consumers compare against fractional "
        "thresholds + format with `:+.2%`). Offending lines:\n"
        + "\n".join(bad_lines)
    )
