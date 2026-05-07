"""Runtime resilience tests for the CDC translator consume loop."""
from __future__ import annotations

from contextlib import contextmanager
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

import translator  # noqa: E402


class _FakeRedis:
    def __init__(self, entries):
        self.entries = entries
        self.xreadgroup_calls = []
        self.xacks = []

    def xreadgroup(self, group, consumer, streams_arg, *, block, count):
        self.xreadgroup_calls.append(
            {
                "group": group,
                "consumer": consumer,
                "streams_arg": streams_arg,
                "block": block,
                "count": count,
            }
        )
        return self.entries

    def xack(self, stream, group, *ids):
        self.xacks.append((stream, group, ids))


class _FakeConn:
    def __init__(self, *, closed=0):
        self.closed = closed
        self.closed_called = False
        self.rollback_called = False
        self.commit_called = False

    def close(self):
        self.closed_called = True

    def commit(self):
        self.commit_called = True

    def rollback(self):
        self.rollback_called = True
        if self.closed:
            raise RuntimeError("connection already closed")


def test_stream_read_args_supports_pending_replay_id():
    assert translator.stream_read_args([b"stream-a", b"stream-b"], b"0") == {
        b"stream-a": b"0",
        b"stream-b": b"0",
    }


def test_consume_once_uses_requested_block_and_count():
    r = _FakeRedis(entries=[])

    assert translator.consume_once(
        r,
        _FakeConn(),
        {b"stream-a": b"0"},
        block_ms=1,
        count=250,
    ) == (0, 0)

    assert r.xreadgroup_calls == [
        {
            "group": translator.GROUP,
            "consumer": translator.CONSUMER,
            "streams_arg": {b"stream-a": b"0"},
            "block": 1,
            "count": 250,
        }
    ]


def test_consume_once_acks_tombstoned_pending_messages_without_pg_cursor(monkeypatch):
    def fail_if_called(_conn):
        raise AssertionError("tombstoned pending message should not open PG cursor")

    monkeypatch.setattr(translator.pg, "cursor", fail_if_called)
    r = _FakeRedis(entries=[(b"stream-a", [(b"1-0", {})])])

    assert translator.consume_once(r, _FakeConn(), {b"stream-a": b"0"}) == (1, 0)
    assert r.xacks == [(b"stream-a", translator.GROUP, (b"1-0",))]


def test_consume_once_does_not_raise_when_rollback_connection_is_closed(monkeypatch):
    @contextmanager
    def broken_cursor(_conn):
        raise RuntimeError("connection already closed")
        yield  # pragma: no cover

    monkeypatch.setattr(translator.pg, "cursor", broken_cursor)
    conn = _FakeConn(closed=1)
    r = _FakeRedis(
        entries=[
            (
                b"stream-a",
                [
                    (
                        b"1-0",
                        {
                            b"topic": b"events.position.TEST",
                            b"payload": b"not-used",
                        },
                    )
                ],
            )
        ]
    )

    assert translator.consume_once(r, conn, {b"stream-a": b"0"}) == (0, 0)
    assert conn.rollback_called is True
    assert r.xacks == []


def test_ensure_pg_connection_reconnects_closed_connection(monkeypatch):
    old_conn = _FakeConn(closed=1)
    new_conn = _FakeConn(closed=0)
    monkeypatch.setattr(translator.pg, "connect", lambda: new_conn)

    assert translator.ensure_pg_connection(old_conn) is new_conn
    assert old_conn.closed_called is True
