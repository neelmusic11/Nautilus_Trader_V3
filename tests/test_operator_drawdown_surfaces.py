"""Operator messages and manager payloads name every drawdown basis."""
from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


def _statement():
    return {
        "strategy_1": {
            "realized_pnl": -5.0,
            "open_unrealized_pnl": 2.0,
            "known_net_pnl": -3.0,
            "currency": "USDT",
        }
    }


def _evidence(restart):
    return {
        "strategy_1": {
            "lifetime_high_water": {
                "basis": "lifetime_high_water", "available": True,
                "drawdown": -0.375, "baseline_equity": 1200.0,
            },
            "operator_approval": {
                "basis": "operator_approval", "available": False,
                "drawdown": None, "state": "UNAVAILABLE",
                "reason": "no_typed_operator_baseline",
            },
            "container_restart": restart,
        }
    }


def test_telegram_pnl_names_all_bases_and_pending_is_never_zero():
    import bot_handler

    text = bot_handler._build_pnl_statement_message(
        _statement(),
        n_days=1,
        resolve_name=lambda _sid: "Strategy One",
        drawdown_evidence=_evidence({
            "basis": "container_restart", "available": False,
            "drawdown": None, "state": "ACTUATED", "event_id": "event-57",
            "source": "operator", "reason": "baseline_not_established",
        }),
    )
    assert "Lifetime high-water: <b>-37.50%</b>" in text
    assert "Since approved resume: <b>Unavailable" in text
    assert "Since container restart: <b>Unavailable — awaiting first post-restart equity</b>" in text
    assert "ACTUATED" in text and "event-57" in text
    assert "0.00%" not in text


def test_telegram_pnl_established_restart_includes_source_event_and_age():
    import bot_handler

    text = bot_handler._build_pnl_statement_message(
        _statement(),
        n_days=1,
        resolve_name=lambda _sid: "Strategy One",
        drawdown_evidence=_evidence({
            "basis": "container_restart", "available": True,
            "drawdown": -0.25, "state": "ESTABLISHED", "event_id": "event-57",
            "source": "auto_remediation", "established_at": 100.0,
        }),
        server_time=160.0,
    )
    assert "Since container restart: <b>-25.00%</b>" in text
    assert "auto_remediation" in text
    assert "event-57" in text
    assert "established 1970-01-01 00:01:40Z" in text
    assert "age 1m" in text


def test_manager_risk_payload_and_ui_render_explicit_bases():
    risk = (ROOT / "nui" / "manager" / "routers" / "risk.py").read_text(encoding="utf-8")
    data = (ROOT / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js").read_text(encoding="utf-8")
    ui = (ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx").read_text(encoding="utf-8")
    assert 'entry["drawdown_bases"]' in risk
    assert '"lifetime_high_water"' in risk
    assert '"operator_approval"' in risk
    assert '"container_restart"' in risk
    assert "drawdownBases:" in data
    assert "Lifetime high-water" in ui
    assert "Since approved resume" in ui
    assert "Since container restart" in ui
    assert "restart.established_at" in ui
    assert "restart.age_s != null" in ui
    assert "Unavailable — awaiting first post-restart equity" in ui
    assert "drawdownPct:  _num(r.drawdown_pct)      || 0" not in data
    assert "mdd:                _num(eq.drawdown_pct) || 0" not in data
    assert "s.mdd            = _num(p.max_drawdown) || 0" not in data
    assert "Number.isFinite(s.mdd)" in ui


def test_circuit_breaker_missing_drawdown_is_unavailable_not_zero(monkeypatch):
    import formatter
    import queries

    monkeypatch.setattr(queries, "_RESOLVER", None)
    monkeypatch.setattr(queries, "_resolve_pg_dsn", lambda: "")
    text = formatter._fmt_circuit_breaker({
        "strategy_id": "strategy_1",
        "equity": 750.0,
    })
    assert "Drawdown: <b>Unavailable</b>" in text
    assert "0.0%" not in text


def test_manager_server_calculates_established_and_pending_restart_states():
    from nui.manager.routers.risk import _drawdown_bases_from_row

    base = {
        "equity": 750.0,
        "equity_peak": 1200.0,
        "restart_event_id": "event-57",
        "restart_source": "operator",
        "restart_state": "ESTABLISHED",
        "restart_baseline_equity": 1000.0,
        "restart_established_ts_ns": 100_000_000_000,
    }
    established = _drawdown_bases_from_row(base, server_time=160.0)
    assert established["lifetime_high_water"]["drawdown"] == -0.375
    assert established["container_restart"]["drawdown"] == -0.25
    assert established["container_restart"]["age_s"] == 60.0

    pending = _drawdown_bases_from_row(
        {**base, "restart_state": "ACTUATED", "restart_baseline_equity": None,
         "restart_established_ts_ns": None},
        server_time=160.0,
    )
    assert pending["container_restart"]["drawdown"] is None
    assert pending["container_restart"]["display"] == (
        "Unavailable — awaiting first post-restart equity"
    )
