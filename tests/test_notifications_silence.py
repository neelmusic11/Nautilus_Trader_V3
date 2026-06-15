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

from nui.manager.notifications import _silenced_event_types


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
