"""RiskEngine rate-utilization API/UI contract tests.

The Health page consumes /api/v1/risk/rate-utilization. The endpoint must keep
its legacy keyed strategy object while also exposing a flat row list that the
frontend can iterate without silently dropping the display.
"""
from __future__ import annotations

import types
from pathlib import Path

from nui.manager.routers import risk


ROOT = Path(__file__).resolve().parents[1]
DATA_JS = ROOT / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP_JSX = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"


class _RateCursor:
    def __init__(self, pool):
        self.pool = pool
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.pool.queries.append((sql, params))
        if "FROM portfolio_stats" in sql:
            self.rows = self.pool.rate_rows
        elif "FROM metadata" in sql:
            self.rows = self.pool.metadata_rows
        else:
            self.rows = []

    def fetchall(self):
        return list(self.rows)


class _RateConnection:
    def __init__(self, pool):
        self.pool = pool

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self, *args, **kwargs):
        return _RateCursor(self.pool)


class _RatePool:
    def __init__(self, *, rate_rows, metadata_rows):
        self.rate_rows = rate_rows
        self.metadata_rows = metadata_rows
        self.queries = []

    def connection(self):
        return _RateConnection(self)


def test_rate_utilization_returns_flat_rows_with_submit_modify_and_backlog(monkeypatch):
    import nui.manager.manager as mgr

    fake = _RatePool(
        rate_rows=[
            {"strategy_id": "S8", "stat_name": "submit_rate_limit", "stat_value": 30, "ts_calculated": 10},
            {"strategy_id": "S8", "stat_name": "submit_rate_qsize", "stat_value": 2, "ts_calculated": 11},
            {"strategy_id": "S8", "stat_name": "submit_rate_is_limiting", "stat_value": 1, "ts_calculated": 11},
            {"strategy_id": "S8", "stat_name": "modify_rate_limit", "stat_value": 30, "ts_calculated": 9},
            {"strategy_id": "S8", "stat_name": "modify_rate_qsize", "stat_value": 0, "ts_calculated": 9},
        ],
        metadata_rows=[
            {"strategy_id": "S8", "key": "config_risk_max_order_submit_safety_rate", "value": "50/00:00:01", "updated_at": 12},
            {"strategy_id": "S8", "key": "config_risk_safety_backlog_warning_threshold", "value": "50", "updated_at": 12},
            {"strategy_id": "S8", "key": "config_risk_safety_backlog_critical_threshold", "value": "100", "updated_at": 12},
            {"strategy_id": "S8", "key": "config_risk_safety_backlog_max_threshold", "value": "250", "updated_at": 12},
        ],
    )
    monkeypatch.setattr(mgr, "_pg_conn", fake, raising=False)
    monkeypatch.setattr(mgr, "log", types.SimpleNamespace(error=lambda *a, **k: None), raising=False)

    out = risk.get_rate_utilization(strategy=None, _={})

    assert out["count"] == 1
    assert out["strategies"]["S8"]["submit"]["limit"] == 30
    assert out["strategies"]["S8"]["submit"]["qsize"] == 2
    assert out["strategies"]["S8"]["submit"]["is_limiting"] is True
    assert out["strategies"]["S8"]["modify"]["qsize"] == 0
    assert out["strategies"]["S8"]["safety_backlog"] == {
        "warning_threshold": 50,
        "critical_threshold": 100,
        "max_threshold": 250,
    }
    assert out["strategies"]["S8"]["max_order_submit_safety_rate"] == "50/00:00:01"
    assert out["utilization"] == [
        {
            "strategy_id": "S8",
            "submit": {"limit": 30, "qsize": 2, "is_limiting": True},
            "modify": {"limit": 30, "qsize": 0},
            "safety_backlog": {"warning_threshold": 50, "critical_threshold": 100, "max_threshold": 250},
            "max_order_submit_safety_rate": "50/00:00:01",
            "ts_calculated": 11,
        }
    ]


def test_frontend_rate_utilization_consumes_object_or_flat_rows():
    body = DATA_JS.read_text()

    assert "_riskRateRows" in body
    assert "Object.values(d.strategies || {})" in body
    assert "submit.qsize" in body
    assert "modify.qsize" in body
    assert "safety_backlog" in body


def test_health_page_surfaces_submit_modify_limiter_and_safety_backlog():
    body = APP_JSX.read_text()
    idx = body.find("Risk engine · rate utilization")
    assert idx >= 0
    window = body[idx : idx + 9000]

    assert "Submit queue" in window
    assert "Modify queue" in window
    assert "Limiter" in window
    assert "Safety backlog" in window
    assert "max_order_submit_safety_rate" in window
