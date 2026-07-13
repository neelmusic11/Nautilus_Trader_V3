from __future__ import annotations

import sys
import types
from datetime import datetime, timezone


class _Row(dict):
    def __getitem__(self, key):
        return dict.__getitem__(self, key)


class _SqlError(Exception):
    pass


class _FakeSqliteDb:
    def execute(self, _sql):
        return self

    def fetchall(self):
        return [
            _Row(id="S1", last_data_ts=1_800_000_000.0, data_interval_s=300),
        ]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakeCursor:
    def __init__(self):
        self.sql: list[str] = []
        self._next = None

    def execute(self, sql, _params=None):
        self.sql.append(sql)
        if "funding_rates" in sql:
            assert "MAX(ts)" in sql
            assert "MAX(timestamp)" not in sql
            self._next = (10, datetime(2026, 6, 19, 4, tzinfo=timezone.utc))
        elif "FROM candles" in sql:
            self._next = (100, datetime(2026, 6, 19, 20, tzinfo=timezone.utc))
        elif "FROM live_trades" in sql:
            assert "last_price_ts" in sql
            assert "updated_at" not in sql
            raise _SqlError("synthetic live_trades probe failure")
        elif "FROM order_events" in sql:
            assert "created_at" in sql
            self._next = (2, datetime(2026, 6, 19, 20, 1, tzinfo=timezone.utc))
        # T-P2-07: the `FROM fills` probe branch was removed — the fills_writer probe
        # (and the fills table) were dropped with the dead 01/11 cluster.
        else:
            raise AssertionError(f"unexpected SQL: {sql}")

    def fetchone(self):
        return self._next

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakePgConnection:
    def __init__(self):
        self.cursor_obj = _FakeCursor()
        self.rollback_count = 0

    def cursor(self):
        return self.cursor_obj

    def rollback(self):
        self.rollback_count += 1

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakePgPool:
    def __init__(self):
        self.conn = _FakePgConnection()

    def connection(self):
        return self.conn


class _FakeLog:
    def __init__(self):
        self.messages = []

    def debug(self, message):
        self.messages.append(str(message))


def _install_fake_manager(monkeypatch):
    fake_mgr = types.SimpleNamespace(
        get_db=lambda: _FakeSqliteDb(),
        _pg_marketdata_conn=_FakePgPool(),
        _pg_conn=_FakePgPool(),
        log=_FakeLog(),
    )
    fake_module = types.ModuleType("nui.manager.manager")
    fake_module.__dict__.update(fake_mgr.__dict__)
    monkeypatch.setitem(sys.modules, "nui.manager.manager", fake_module)
    return fake_module


def test_admin_datafeeds_uses_funding_ts_not_legacy_timestamp(monkeypatch):
    _install_fake_manager(monkeypatch)
    from nui.manager.routers import admin

    result = admin.admin_datafeeds(_={"sub": "test"})

    feeds = {row["feed"]: row for row in result["feeds"]}
    assert "PG funding_rates" in feeds
    assert feeds["PG funding_rates"]["interval"] == "8h"


def test_admin_pg_subscribers_uses_real_columns_and_isolates_failed_probe(monkeypatch):
    fake_mgr = _install_fake_manager(monkeypatch)
    from nui.manager.routers import admin

    result = admin.admin_pg_subs(_={"sub": "test"})

    rows = {row["name"]: row for row in result["subscribers"]}
    assert rows["live_trades_writer"]["state"] == "error"
    assert rows["order_events_writer"]["state"] == "running"
    # T-P2-07: fills_writer probe removed (fills table dropped — dead cluster).
    assert "fills_writer" not in rows
    assert fake_mgr._pg_conn.conn.rollback_count >= 1
