"""Behavioural tests for F-007 RS-009 — silence lookup connection reuse.

`_silenced_event_types(conn)` replaces the old per-row `_is_silenced()` that
opened a fresh psycopg2 connection for every pending notification (up to 20 per
dispatch-loop iteration). The new helper does ONE query on the loop's already
open connection and must:
  - return exactly the silenced event types (notify_<type>='false'),
  - strip the `notify_` prefix,
  - fail OPEN (empty set → nothing silenced → alerts delivered) on any error,
  - never open its own connection.
"""
from __future__ import annotations

import pytest

from nui.manager.notifications import _is_stale_startup_event, _silenced_event_types


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeConn:
    """Minimal stand-in for the loop's open PGConnection."""
    def __init__(self, rows=None, raise_exc=None):
        self._rows = rows or []
        self._raise = raise_exc
        self.execute_calls = 0

    def execute(self, sql, params=None):
        self.execute_calls += 1
        if self._raise:
            raise self._raise
        return _Result(self._rows)


def test_returns_silenced_types_stripped():
    conn = _FakeConn(rows=[{"key": "notify_KILL_SWITCH"}, {"key": "notify_ACCOUNT_STATE"}])
    out = _silenced_event_types(conn)
    assert out == {"KILL_SWITCH", "ACCOUNT_STATE"}


def test_empty_when_nothing_silenced():
    assert _silenced_event_types(_FakeConn(rows=[])) == set()


def test_single_query_only():
    """The whole point of RS-009: one query, not one-per-row."""
    conn = _FakeConn(rows=[{"key": "notify_X"}])
    _silenced_event_types(conn)
    assert conn.execute_calls == 1


def test_fail_open_on_error():
    """A read failure must NOT silence everything — return empty set so alerts
    are still delivered."""
    conn = _FakeConn(raise_exc=RuntimeError("pg down"))
    assert _silenced_event_types(conn) == set()


def test_uses_passed_connection_not_a_new_one(monkeypatch):
    """The helper must reuse the given conn and never call get_db()."""
    import nui.manager.notifications as notif

    def _boom(*a, **k):
        raise AssertionError("opened a new connection — RS-009 regression")

    monkeypatch.setattr(notif, "get_db", _boom)
    conn = _FakeConn(rows=[{"key": "notify_FOO"}])
    assert _silenced_event_types(conn) == {"FOO"}


def test_membership_semantics_match_old_behaviour():
    """An event whose flag is 'false' is silenced; one with no flag is not."""
    conn = _FakeConn(rows=[{"key": "notify_MUTED"}])
    silenced = _silenced_event_types(conn)
    assert "MUTED" in silenced       # was notify_MUTED='false'
    assert "LOUD" not in silenced     # no row → delivered


def test_like_wildcard_overmatch_is_filtered():
    """The SQL `LIKE 'notify_%'` `_` is a single-char wildcard, so the DB can
    hand back a key like `notifyXfoo` (notify + non-underscore). The Python
    startswith guard must drop it so it is NOT treated as a silenced event
    `foo` — otherwise a future stray key would silence the wrong alert."""
    conn = _FakeConn(rows=[
        {"key": "notify_REAL"},   # legitimate → REAL silenced
        {"key": "notifyXfoo"},     # LIKE over-match → must be dropped
        {"key": "notify"},          # too short / no suffix → dropped
    ])
    out = _silenced_event_types(conn)
    assert out == {"REAL"}
    assert "foo" not in out and "Xfoo" not in out


def test_empty_suffix_only_silences_empty_event_type():
    """A literal `notify_` key yields '' — silences only event_type=='' (a
    non-real event), exactly as the old exact-match code did."""
    out = _silenced_event_types(_FakeConn(rows=[{"key": "notify_"}]))
    assert out == {""}
    assert "ACCOUNT_STATE" not in out  # real events unaffected


def test_none_key_row_is_skipped_not_crashing():
    """A None key short-circuits the guard and is dropped, not crashed on."""
    out = _silenced_event_types(_FakeConn(rows=[{"key": None}, {"key": "notify_OK"}]))
    assert out == {"OK"}


def test_background_start_uses_package_notification_dispatcher(monkeypatch):
    """Manager package startup must start the real notification dispatcher.

    Pending strategy_up rows are produced by the SDK into notification_events.
    If background.py uses a bare `from notifications import ...` in package
    mode, the import is skipped and those rows remain pending forever.
    """
    from nui.manager import background
    from nui.manager import manager as mgr
    from nui.manager import notifications

    started: list[str] = []
    spawned_threads: list[str] = []

    monkeypatch.setattr(
        notifications,
        "start_notification_dispatcher",
        lambda: started.append("notification-dispatcher"),
    )
    monkeypatch.setattr(mgr, "_UPNL_STREAM_ENABLED", False)

    class _NoopThread:
        def __init__(self, *args, **kwargs):
            spawned_threads.append(kwargs.get("name", ""))

        def start(self):
            return None

    monkeypatch.setattr(background.threading, "Thread", _NoopThread)

    background._start_background_threads()

    assert started == ["notification-dispatcher"]
    # T-P2-08: the legacy-`commands`-table "pg-cmd-reaper" thread was removed with
    # its _reap_stale_pg_commands function; the durable-bus "cmd-reaper"
    # (_run_command_reaper over nui_commands) remains.
    assert {"hb-monitor", "db-broadcaster", "cmd-reaper"} <= set(spawned_threads)
    assert "pg-cmd-reaper" not in spawned_threads


def test_stale_strategy_up_rows_are_skipped_not_dispatched():
    now = 1_000_000.0
    assert _is_stale_startup_event("strategy_up", now - 901, now) is True
    assert _is_stale_startup_event("strategy_up", now - 900, now) is False


def test_stale_guard_only_applies_to_strategy_up():
    now = 1_000_000.0
    assert _is_stale_startup_event("error", now - 3600, now) is False
