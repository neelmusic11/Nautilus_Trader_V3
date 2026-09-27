"""Terminal latch must be enforced by the SDK command consumer itself."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from nui.sdk.client import NautilusUIClient


class _Cursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _LatchConn:
    def __init__(self, row=None, error: Exception | None = None):
        self.row = row
        self.error = error
        self.commits = 0
        self.rollbacks = 0
        self.sql: list[str] = []

    def execute(self, sql, _params=()):
        self.sql.append(sql)
        if self.error is not None:
            raise self.error
        return _Cursor(self.row)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _client(conn: _LatchConn) -> NautilusUIClient:
    client = NautilusUIClient(strategy_id="terminal-latch-test", display_name="Terminal latch test")
    client._conn = MagicMock(return_value=conn)
    client._persist_paused_state = MagicMock(return_value=True)
    client.heartbeat = MagicMock()
    client.log = MagicMock()
    client._queue_notification = MagicMock()
    return client


def test_directly_injected_lowercase_resume_is_failed_when_terminal_latch_is_killed():
    """A writer with direct nui_commands INSERT must not bypass producer checks."""
    conn = _LatchConn(("KILLED", 2))
    client = _client(conn)
    client._paused = True
    completions = []
    audits = []
    client.check_commands = lambda: [{
        "id": 41,
        "command": "resume",  # direct database injection: canonical lowercase
        "payload": {},
        "lease_id": "lease-41",
    }]
    client.complete_command = lambda *args, **kwargs: completions.append((args, kwargs))
    client.write_audit = lambda **kwargs: audits.append(kwargs)

    client._poll_and_dispatch()

    assert client.is_paused is True
    assert completions == [((41,), {
        "success": False,
        "error": "terminal latch is KILLED; resume blocked and strategy remains paused",
        "lease_id": "lease-41",
    })]
    assert audits[-1]["result"] == "failed"
    assert "cmd_executed:resume" == audits[-1]["action"]
    assert conn.rollbacks == 1
    assert any("read_strategy_terminal_kill_latch_for_boot" in sql for sql in conn.sql)


@pytest.mark.parametrize(
    ("command", "payload"),
    [
        ("resume", {}),
        ("start", {}),
        ("reset_halt", {}),
        ("set_risk_state", {"state": "ACTIVE"}),
    ],
)
def test_killed_latch_blocks_every_entry_enabling_command(command, payload):
    client = _client(_LatchConn(("KILLED", 4)))
    client._execute_standard_command = MagicMock(return_value="must not run")
    client._cmd_callbacks["start"] = MagicMock()

    success, detail = client._dispatch_command(command, payload)

    assert success is False
    assert command in detail
    assert client.is_paused is True
    client._execute_standard_command.assert_not_called()
    client._cmd_callbacks["start"].assert_not_called()


@pytest.mark.parametrize(
    ("conn", "reason"),
    [
        (_LatchConn(None), "terminal latch state is missing"),
        (_LatchConn(("NOT_KILLED", 0)), "terminal latch state is malformed"),
        (_LatchConn(error=RuntimeError("database unavailable")), "terminal latch lookup failed"),
    ],
)
def test_resume_fails_closed_when_latch_is_missing_malformed_or_unreadable(conn, reason):
    client = _client(conn)
    client._paused = True

    success, detail = client._dispatch_command("resume", {})

    assert success is False
    assert reason in detail
    assert "remains paused" in detail
    assert client.is_paused is True
    assert conn.rollbacks == 1


def test_not_killed_latch_allows_resume_execution():
    client = _client(_LatchConn(("NOT_KILLED", 5)))
    client._execute_standard_command = MagicMock(return_value="resumed")

    success, detail = client._dispatch_command("resume", {})

    assert (success, detail) == (True, "resumed")
    client._execute_standard_command.assert_called_once()
    assert client._execute_standard_command.call_args.args == ("resume", {})
    assert client._execute_standard_command.call_args.kwargs["transaction_conn"] is client._conn.return_value


def test_legacy_check_commands_consumer_cannot_bypass_terminal_latch():
    """Legacy consumers terminally fail a denied claim instead of requeueing it."""
    client = _client(_LatchConn(("KILLED", 8)))
    client._execute_standard_command = MagicMock(return_value="must not run")
    completions = []
    audits = []
    client.complete_command = lambda *args, **kwargs: completions.append((args, kwargs))
    client.write_audit = lambda **kwargs: audits.append(kwargs)

    handled = client.handle_command({
        "id": 99,
        "command": "resume",
        "payload": {"source": "direct_insert"},
        "lease_id": "legacy-lease-99",
    })

    assert handled is True
    assert client.is_paused is True
    client._execute_standard_command.assert_not_called()
    assert completions == [((99,), {
        "success": False,
        "error": "terminal latch is KILLED; resume blocked and strategy remains paused",
        "lease_id": "legacy-lease-99",
    })]
    assert audits == [{
        "source": "strategy",
        "action": "cmd_failed:resume",
        "payload": {"source": "direct_insert"},
        "result": "failed",
        "detail": "terminal latch is KILLED; resume blocked and strategy remains paused",
        "command_id": 99,
    }]


def test_resume_holds_terminal_latch_transaction_until_durable_activation_commit():
    """The paused flag and online status are written before the guard can commit."""
    conn = _LatchConn(("NOT_KILLED", 9))
    client = NautilusUIClient(strategy_id="terminal-latch-test", display_name="Terminal latch test")
    client._conn = MagicMock(return_value=conn)
    client.log = MagicMock()
    client._queue_notification = MagicMock()
    commit_sql_lengths = []
    original_commit = conn.commit

    def commit():
        commit_sql_lengths.append(len(conn.sql))
        original_commit()

    conn.commit = commit
    client._paused = True

    success, detail = client._dispatch_command("resume", {})

    assert (success, detail) == (True, "resumed")
    assert client.is_paused is False
    first_commit_sql = conn.sql[:commit_sql_lengths[0]]
    assert any("INSERT INTO metadata" in sql for sql in first_commit_sql)
    assert any("UPDATE strategies SET status=?" in sql for sql in first_commit_sql)
    assert conn.rollbacks == 0
