from __future__ import annotations

import sys
import types
from datetime import datetime, timezone


psycopg2 = sys.modules.setdefault("psycopg2", types.ModuleType("psycopg2"))
extras = sys.modules.setdefault("psycopg2.extras", types.ModuleType("psycopg2.extras"))
extras.RealDictCursor = getattr(extras, "RealDictCursor", object)
psycopg2.extras = extras


class _FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.execute_count = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self.execute_count += 1

    def fetchone(self):
        return {"cycle_id": "cycle-1"}

    def fetchall(self):
        return self.rows


class _FakeConnection:
    def __init__(self, rows):
        self.cursor_obj = _FakeCursor(rows)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def cursor(self, cursor_factory=None):
        return self.cursor_obj


class _FakePool:
    def __init__(self, rows):
        self.rows = rows

    def connection(self):
        return _FakeConnection(self.rows)


class _FakeLog:
    def error(self, *args, **kwargs):
        raise AssertionError(args)


def test_open_order_reconciliation_report_exposes_nt_report_health(monkeypatch):
    from nui.manager.routers import reports

    report_health = {
        "order": {"kind": "order", "status": "FAILED", "returned_count": 0},
        "fill": {"kind": "fill", "status": "OK", "returned_count": 12},
        "position": {"kind": "position", "status": "OK", "returned_count": 2},
    }
    rows = [
        {
            "strategy_id": "broker_account",
            "cycle_id": "cycle-1",
            "symbol": "ACCOUNT",
            "direction": "n/a",
            "action_type": "OPEN_ORDER_RECONCILE_SUMMARY",
            "severity": "WARN",
            "binance_state": {"mode": "startup"},
            "pg_state": {},
            "nt_state": {"report_health": report_health},
            "expected_update": {},
            "resolved": False,
            "reason": "startup report health degraded",
            "created_at": datetime(2026, 8, 5, tzinfo=timezone.utc),
        },
    ]
    fake_manager = types.ModuleType("nui.manager.manager")
    fake_manager._pg_conn = _FakePool(rows)
    fake_manager.log = _FakeLog()
    monkeypatch.setitem(sys.modules, "nui.manager.manager", fake_manager)

    result = reports.get_open_order_reconciliation_report(cycle_id=None, limit=500, _=None)

    assert result["cycle_id"] == "cycle-1"
    assert result["report_health"] == report_health
    assert result["summary"]["report_health"] == report_health
