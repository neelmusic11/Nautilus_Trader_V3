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


def test_get_realized_pnl_today_usdt_all_returns_usdt_and_dq_counts():
    """The corrected daily-loss source returns absolute USDT + data-quality
    counts per strategy (NOT per-trade fractions). PG SUM ignores NULLs and
    COUNT(pnl_usdt) counts only non-NULL, so the daemon can apply equity
    division + the >50%-NULL guard."""
    import pg_live_trades

    # Simulates the GROUP BY aggregate rows PG returns.
    rows = [
        {"strategy_id": "s8", "n_total": 15, "n_non_null": 6, "total_pnl_usdt": -2.77},
        {"strategy_id": "x",  "n_total": 5,  "n_non_null": 5, "total_pnl_usdt": -300.0},
    ]
    with _mock_query(rows):
        result = pg_live_trades.get_realized_pnl_today_usdt_all()
    assert result["s8"] == (-2.77, 6, 15)
    assert result["x"] == (-300.0, 5, 5)


def test_relay_realized_pnl_coverage_uses_currency_gated_derived_semantics():
    """Daily-loss coverage must share migration-54 semantics.

    Non-USDT rows are unknown even if they carry a numeric pnl_usdt value or can
    be entry/exit-derived. USDT rows with only entry/exit/qty are verified.
    """
    import inspect
    import pg_live_trades

    src = inspect.getsource(pg_live_trades)
    fn = inspect.getsource(pg_live_trades.get_realized_pnl_today_usdt_all)

    assert "pnl_currency" in src
    assert "upper(COALESCE(pnl_currency, 'USDT')) = 'USDT'" in src
    assert "entry_price_num" in src
    assert "exit_price_num" in src
    assert "qty_num" in src
    assert "_DERIVED_REALIZED_PNL_SQL" in fn
    assert "COUNT(" in fn and "total_pnl_usdt" in fn


def test_relay_pnl_statement_uses_same_currency_gated_derived_semantics():
    import inspect
    import pg_live_trades

    src = inspect.getsource(pg_live_trades)
    fn = inspect.getsource(pg_live_trades.get_pnl_statement_all)

    assert "pnl_currency" in src
    assert "upper(COALESCE(pnl_currency, 'USDT')) = 'USDT'" in src
    assert "entry_price_num" in src
    assert "exit_price_num" in src
    assert "qty_num" in src
    assert "_DERIVED_REALIZED_PNL_SQL" in fn


def test_relay_pnl_statement_counts_reconciled_closed_like_api_report_graph():
    import inspect
    import pg_live_trades

    fn = inspect.getsource(pg_live_trades.get_pnl_statement_all)

    assert "status IN ('closed','reconciled_closed')" in fn
    assert "COUNT(*) AS closed_total_count" in fn
    assert "COUNT(*) FILTER (WHERE" in fn


def test_parameterized_pg_sql_has_no_raw_percent_in_comments():
    """psycopg2 scans the full SQL string for percent placeholders.

    A raw percent sign inside a SQL comment caused tuple-index failures in the
    live relay when the consecutive-loss query executed with two ``%s`` params.
    """
    import inspect
    import pg_live_trades

    src = inspect.getsource(pg_live_trades.find_consec_loss_breaches)

    assert ">50%-NULL" not in src


def test_get_pnl_statement_all_returns_strategy_wise_known_net_and_quality_counts():
    """Operator-facing Telegram PnL must be absolute USDT with quality counts.

    This is intentionally separate from ``get_pnl_today_all``: that legacy helper
    returns summed fractional trade returns. `/pnl` needs the money statement:
    verified realized USDT + currently known open uPnL, plus explicit counts for
    open rows whose mark/uPnL is unknown.
    """
    import pg_live_trades

    realized_rows = [
        {
            "strategy_id": "s3",
            "realized_pnl_usdt": "-9.50",
            "closed_verified_count": 2,
            "closed_unknown_count": 7,
            "closed_total_count": 9,
        },
        {
            "strategy_id": "s8",
            "realized_pnl_usdt": "-3.25",
            "closed_verified_count": 1,
            "closed_unknown_count": 0,
            "closed_total_count": 1,
        },
    ]
    open_rows = [
        {
            "strategy_id": "s3",
            "open_upnl_usdt": "-1.50",
            "open_count": 8,
            "open_priced_count": 1,
            "open_unpriced_count": 7,
        },
        {
            "strategy_id": "s5",
            "open_upnl_usdt": "0.25",
            "open_count": 1,
            "open_priced_count": 1,
            "open_unpriced_count": 0,
        },
    ]
    with patch.object(pg_live_trades, "_query", side_effect=[realized_rows, open_rows]):
        statement = pg_live_trades.get_pnl_statement_all(days=1)

    assert statement["s3"] == {
        "realized_pnl": -9.5,
        "realized_pnl_usdt": -9.5,
        "open_unrealized_pnl": -1.5,
        "open_upnl_usdt": -1.5,
        "known_net_pnl": -11.0,
        "known_net_pnl_usdt": -11.0,
        "closed_verified_count": 2,
        "closed_unknown_count": 7,
        "closed_total_count": 9,
        "open_count": 8,
        "open_priced_count": 1,
        "open_unpriced_count": 7,
        "currency": "USDT",
        "conversion_applied": False,
        "closed_pnl_coverage": {"verified": 2, "unknown": 7, "total": 9},
    }
    assert statement["s5"]["realized_pnl_usdt"] == 0.0
    assert statement["s5"]["known_net_pnl_usdt"] == 0.25
    assert statement["s8"]["open_unpriced_count"] == 0
    for row in statement.values():
        assert row["currency"] == "USDT"
        assert row["conversion_applied"] is False
        assert "closed_pnl_coverage" in row
        assert "verified" in row["closed_pnl_coverage"]
        assert "unknown" in row["closed_pnl_coverage"]


def test_pnl_statement_payload_keeps_legacy_usdt_aliases_only_at_boundary():
    """Neutral money names are canonical; *_usdt aliases remain compat-only."""
    import inspect
    import pg_live_trades

    src = inspect.getsource(pg_live_trades.get_pnl_statement_all)

    assert '"realized_pnl"' in src
    assert '"open_unrealized_pnl"' in src
    assert '"known_net_pnl"' in src
    assert '"realized_pnl_usdt"' in src
    assert '"open_upnl_usdt"' in src
    assert '"known_net_pnl_usdt"' in src
    assert "compat" in src.lower() or "legacy" in src.lower()


def test_build_pnl_message_displays_usdt_net_and_unknown_counts():
    """The Telegram `/pnl` body must label values as USDT and surface gaps."""
    import bot_handler

    statement = {
        "s3": {
            "realized_pnl_usdt": 0.0,
            "open_upnl_usdt": -1.6676,
            "known_net_pnl_usdt": -1.6676,
            "closed_verified_count": 0,
            "closed_unknown_count": 9,
            "closed_total_count": 9,
            "open_count": 8,
            "open_priced_count": 1,
            "open_unpriced_count": 7,
        },
        "s5": {
            "realized_pnl_usdt": 0.0,
            "open_upnl_usdt": -0.0711,
            "known_net_pnl_usdt": -0.0711,
            "closed_verified_count": 0,
            "closed_unknown_count": 0,
            "closed_total_count": 0,
            "open_count": 1,
            "open_priced_count": 1,
            "open_unpriced_count": 0,
        },
    }

    msg = bot_handler._build_pnl_statement_message(
        statement,
        n_days=1,
        resolve_name=lambda sid: {"s3": "S3 Machete", "s5": "S5 Elliot"}[sid],
    )

    assert "<b>PnL — Today</b>" in msg
    assert "S3 Machete" in msg
    assert "Realized: $+0.00" in msg
    assert "uPnL: $-1.67" in msg
    assert "Known net: $-1.67" in msg
    assert "USDT" in msg
    assert "priced 1/8" in msg
    assert "closed coverage 0/9" in msg
    assert "unknown closed 9" in msg
    assert "<b>Portfolio</b>" in msg
    assert "Known net: <b>$-1.74</b>" in msg
    assert "Coverage:" in msg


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


def test_get_unrealized_pnl_open_all_sums_pg_upnl_by_strategy():
    """Telegram live status must use the same open-row uPnL source as NUI.

    NUI projects ``live_trades.upnl_usdt`` into open-position ``pnl_abs``.
    Telegram status should therefore aggregate the same DB field for open
    strategy status, not infer live PnL from closed-trade ``pnl_usdt``.
    """
    import pg_live_trades

    rows = [
        {"strategy_id": "s8", "unrealized_pnl": "2.25"},
        {"strategy_id": "s3", "unrealized_pnl": -0.5},
    ]
    with _mock_query(rows):
        result = pg_live_trades.get_unrealized_pnl_open_all()

    assert result == {"s8": 2.25, "s3": -0.5}


def test_get_open_positions_all_includes_unrealized_pnl_fields():
    """Open-position rows returned to Telegram must carry per-row uPnL."""
    import pg_live_trades

    rows = [
        {
            "strategy_id": "s8",
            "symbol": "CHZ",
            "pos_dir": 1,
            "side": "buy",
            "entry_price": 0.016,
            "current_price": 0.017,
            "entry_ts": None,
            "qty": 1000.0,
            "upnl_usdt": 1.0,
            "upnl_usdt_num": None,
        },
    ]
    with _mock_query(rows):
        positions = pg_live_trades.get_open_positions_all()

    assert positions[0]["unrealized_pnl"] == 1.0
    assert positions[0]["upnl_usdt"] == 1.0
    assert positions[0]["current_price"] == 0.017


# ── 2. Daemon-level — fractional input must NOT trip threshold ─────────────


def _make_daemon(monkeypatch, *, pnl_usdt_map, capital):
    """Import the daemon with module-cache isolation and stub its queries layer
    for the CORRECTED daily-loss metric (2026-06-21). ``pnl_usdt_map`` is
    ``{sid: (total_pnl_usdt, n_non_null, n_total)}`` (the new
    get_realized_pnl_today_usdt contract); ``capital`` is
    ``{sid: {"initial_equity": E, "equity": .., "peak": .., "peak_seeded_at": ..}}``."""
    for mod_name in ("queries", "kill_switch_daemon", "commands_writer", "dsn"):
        monkeypatch.delitem(sys.modules, mod_name, raising=False)
    daemon = importlib.import_module("kill_switch_daemon")

    fake_queries = MagicMock(spec=[
        "_trades_available",
        "get_pnl_today",
        "get_realized_pnl_today_usdt",
        "find_consec_loss_breaches",
        "get_nui_capital_state",
        "get_nui_equity_with_peak",
    ])
    fake_queries._trades_available = MagicMock(return_value=True)
    fake_queries.get_realized_pnl_today_usdt = MagicMock(return_value=pnl_usdt_map)
    fake_queries.find_consec_loss_breaches = MagicMock(return_value=([], []))
    fake_queries.get_nui_capital_state = MagicMock(return_value=capital)
    fake_queries.get_nui_equity_with_peak = MagicMock(return_value={})

    monkeypatch.setitem(sys.modules, "queries", fake_queries)
    # Empty watermark reads with no DSN select the supplied query fixtures.
    monkeypatch.setattr(daemon, "_pg_query", lambda sql, params=(): [])
    monkeypatch.setattr(daemon, "_pg_dsn_configured", lambda: False)
    monkeypatch.setattr(daemon, "DAILY_LOSS_THRESHOLD", -0.05, raising=True)
    monkeypatch.setattr(daemon, "MAX_DRAWDOWN_THRESHOLD", -0.15, raising=True)
    monkeypatch.setattr(daemon, "CONSEC_LOSSES", 5, raising=True)
    monkeypatch.setattr(daemon, "SEED_GRACE_S", 600, raising=True)
    return daemon


_EQ = {"equity": 5000.0, "peak": 5000.0, "initial_equity": 5000.0, "peak_seeded_at": None}


def test_kill_switch_does_not_trip_on_minus_1pct_day(monkeypatch):
    """-1% portfolio loss (−50 USDT / 5000 equity) must NOT trip the −5%
    threshold. Corrected metric: realized pnl_usdt / initial_equity."""
    daemon = _make_daemon(
        monkeypatch,
        pnl_usdt_map={"s4_ralli_v1_binance_nt": (-50.0, 5, 5)},
        capital={"s4_ralli_v1_binance_nt": dict(_EQ)},
    )
    reason = daemon._check_thresholds()
    assert reason is None, f"-1% portfolio loss must not trip; got {reason!r}"


def test_kill_switch_trips_on_minus_6pct_day(monkeypatch):
    """-6% portfolio loss (−300 USDT / 5000 equity) MUST trip the −5% threshold."""
    daemon = _make_daemon(
        monkeypatch,
        pnl_usdt_map={"s4_ralli_v1_binance_nt": (-300.0, 5, 5)},
        capital={"s4_ralli_v1_binance_nt": dict(_EQ)},
    )
    reason = daemon._check_thresholds()
    assert reason is not None and "daily_loss" in reason, reason
    assert "s4_ralli_v1_binance_nt" in reason, reason


def test_daily_loss_no_false_trip_on_recon_artifacts(monkeypatch, caplog):
    """THE 2026-06-21 INCIDENT, locked as a regression. After a restart S8 had
    15 closed rows today, 9 with NULL pnl (recon artifacts), real realized loss
    −2.77 USDT on ~5000 equity (−0.055%). The OLD metric Σ(pnl/stake) read
    −5.61% and false-fired the −5% breaker hourly. The corrected metric +
    NULL-guard must NOT trip."""
    daemon = _make_daemon(
        monkeypatch,
        # Nine NULL rows out of 15 require a visible skip, not a safe-loss verdict.
        pnl_usdt_map={"s8_elliotv5ho_5m_binance_nt": (-2.77, 6, 15)},
        capital={"s8_elliotv5ho_5m_binance_nt": dict(_EQ)},
    )
    reason = daemon._check_thresholds()
    assert reason is None, (
        f"The 2026-06-21 recon-artifact day (real −0.055%) must NOT trip the "
        f"−5% breaker; got {reason!r}."
    )
    assert "9 of 15 closed rows today have NULL pnl_usdt" in caplog.text


def test_daily_loss_evaluates_exactly_half_known_rows(monkeypatch):
    """The sparse-data skip is strict: exactly half known is still evaluable."""
    sid = "s8_elliotv5ho_5m_binance_nt"
    daemon = _make_daemon(
        monkeypatch, pnl_usdt_map={sid: (-400.0, 5, 10)}, capital={sid: dict(_EQ)},
    )
    reason = daemon._check_thresholds()
    assert reason is not None and "daily_loss" in reason and sid in reason


def test_daily_loss_skips_when_mostly_null_pnl(monkeypatch):
    """Data-quality guard (mirrors consec-loss): a strategy whose today's closes
    are >50% NULL pnl_usdt is SKIPPED, even if the few non-NULL rows look bad —
    too sparse to trust (recon closes)."""
    daemon = _make_daemon(
        monkeypatch,
        # 1 of 10 non-NULL, and that one is a big loss — but 90% NULL → skip,
        # don't trip on sparse/recon data.
        pnl_usdt_map={"s8_elliotv5ho_5m_binance_nt": (-400.0, 1, 10)},
        capital={"s8_elliotv5ho_5m_binance_nt": dict(_EQ)},
    )
    reason = daemon._check_thresholds()
    assert reason is None, f"Mostly-NULL day must be skipped, not tripped; got {reason!r}"


def test_daily_loss_skips_when_no_equity_baseline(monkeypatch):
    """No initial_equity baseline (post-reconcile / unseeded) → SKIP rather than
    divide by a bad denominator (fail-safe, same posture as drawdown's unseeded
    skip)."""
    daemon = _make_daemon(
        monkeypatch,
        pnl_usdt_map={"s8_elliotv5ho_5m_binance_nt": (-400.0, 5, 5)},
        capital={"s8_elliotv5ho_5m_binance_nt":
                 {"equity": 5000.0, "peak": 5000.0,
                  "initial_equity": None, "peak_seeded_at": None}},
    )
    reason = daemon._check_thresholds()
    assert reason is None, f"No equity baseline must skip daily-loss; got {reason!r}"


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
