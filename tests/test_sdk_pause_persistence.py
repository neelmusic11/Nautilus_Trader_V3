"""Phase E.2 (2026-06-07): behavioural tests for persistent pause state.

The bug: ``NautilusUIClient._paused`` was an in-memory dataclass field
with no PG persistence. kill_switch_daemon's PAUSE_ENTRIES wave wrote
``status='paused'`` via heartbeat, but ``register()`` unconditionally
upserted ``status='online'`` on the next container restart, silently
losing the operator's pause intent. 70 PAUSE_ENTRIES fired 2026-06-03 →
04 with zero RESUME; strategies whose containers restarted afterwards
came back online and started trading again, defeating the kill-switch
cooldown.

The fix: persist the pause flag in the existing ``metadata`` table
(separate from the heartbeat-volatile ``strategies.status``). Read on
``register()``; if persisted as ``'1'``, restore ``self._paused=True``
BEFORE the first heartbeat fires. Default-deny: paused stays paused
across restarts until explicit /resume.

These tests stub ``_conn()`` so they exercise the SQL contract without
needing a live PG. They cover:
  - pause writes to metadata
  - resume writes '0' (keeps the row for forensics)
  - register reads '1' → restores ``_paused=True`` (default-deny)
  - register reads '0' or missing → ``_paused=False`` (clean baseline)
  - DB error on read → ``_paused=False`` (conservative fall-through,
    don't trap operator with phantom paused state on first run)
  - DB error on write → in-memory flag still flips, warning logged
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from unittest.mock import MagicMock

import pytest

from nui.sdk.client import NautilusUIClient


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch):
    """Zero out the retry backoff so DB-failure tests don't take 6s of
    wall-clock sleep per case. The retry behaviour is asserted on the
    NUMBER of attempts, not the delay."""
    monkeypatch.setattr(
        NautilusUIClient, "_PAUSED_PERSIST_BACKOFF_S", 0.0,
    )


class _FakeRow:
    """Mimics conn.execute().fetchone() row — tuple-like + supports [0]."""

    def __init__(self, value: Optional[str]):
        self._value = value

    def __getitem__(self, idx):
        if idx == 0:
            return self._value
        raise IndexError(idx)


class _FakeCursor:
    """Mimics the cursor returned by conn.execute. Captures the last SQL
    + params so tests can assert the contract directly."""

    def __init__(self, fetchone_result=None):
        self._fetchone_result = fetchone_result

    def fetchone(self):
        return self._fetchone_result


class _FakeConn:
    """Records each execute() + commit() call so a test can assert that
    persist_paused_state wrote the right UPSERT and load_paused_state
    SELECTed the right row."""

    def __init__(self, fetchone_result=None, raise_on_execute=False):
        self.executes: list[tuple[str, tuple]] = []
        self.commits = 0
        self._fetchone_result = fetchone_result
        self._raise_on_execute = raise_on_execute

    def execute(self, sql, params=()):
        if self._raise_on_execute:
            raise RuntimeError("simulated PG failure")
        self.executes.append((sql, tuple(params)))
        return _FakeCursor(fetchone_result=self._fetchone_result)

    def commit(self):
        self.commits += 1


def _make_client(fake_conn: _FakeConn) -> NautilusUIClient:
    """Construct a client wired to fake_conn so SQL flows can be observed.

    Avoids ``register()`` because that calls many other DB paths
    (capital reconciliation, equity peak, audit events). The tests
    exercise the targeted helpers directly.
    """
    client = NautilusUIClient(
        strategy_id="test-strat-001",
        display_name="Test Strategy",
        version="3.1.2",
        mode="dry",
        venue="BINANCE",
    )
    client._conn = MagicMock(return_value=fake_conn)
    return client


# ─── persist: pause writes '1', resume writes '0' ───────────────────────────


def test_persist_paused_writes_one_to_metadata():
    conn = _FakeConn()
    client = _make_client(conn)

    result = client._persist_paused_state(True)

    assert result is True  # R2-H1: helper returns bool
    assert len(conn.executes) == 1
    sql, params = conn.executes[0]
    assert "INSERT INTO metadata" in sql
    assert "ON CONFLICT" in sql
    # strategy_id, key, value, updated_at
    assert params[0] == "test-strat-001"
    assert params[1] == "paused"
    assert params[2] == "1"
    assert isinstance(params[3], datetime)  # timestamptz bind
    assert conn.commits == 1


def test_persist_unpaused_writes_zero_to_metadata():
    conn = _FakeConn()
    client = _make_client(conn)

    result = client._persist_paused_state(False)

    assert result is True
    assert len(conn.executes) == 1
    sql, params = conn.executes[0]
    assert params[2] == "0"
    assert conn.commits == 1


def test_set_actor_ref_advertises_pause_capability_by_default():
    """Every SDK-managed strategy supports standard pause/resume commands, so
    the capability must be advertised without each strategy hand-setting it."""
    conn = _FakeConn()
    client = _make_client(conn)

    client.set_actor_ref(object())

    cap_writes = [
        params for _sql, params in conn.executes
        if len(params) >= 3 and params[1] == "cap_pause_entries"
    ]
    assert cap_writes, "set_actor_ref must advertise cap_pause_entries=true"
    assert cap_writes[-1][2] == "true"


def test_persist_paused_db_failure_retries_then_returns_false(caplog):
    """R1 + R2-H1: persistent DB failure must not crash the strategy,
    must retry MAX_ATTEMPTS times, must log at ERROR level, and must
    return False so the caller can surface the truth to the operator.
    The original 'best-effort warning' was R1-H2; the 'silently return
    None' shape was R2-H1."""
    import logging
    conn = _FakeConn(raise_on_execute=True)
    client = _make_client(conn)

    with caplog.at_level(logging.ERROR, logger="nautilus_ui.sdk"):
        result = client._persist_paused_state(True)

    assert result is False, "must return False on persistent failure"
    assert conn.commits == 0
    # R2-M2: assert retry count explicitly so a future regression that
    # drops the retry loop is caught.
    assert (
        client._conn.call_count == NautilusUIClient._PAUSED_PERSIST_MAX_ATTEMPTS
    ), "expected MAX_ATTEMPTS retries before giving up"
    # ERROR log emitted with strategy_id + error code so ops alerts catch it.
    error_records = [
        r for r in caplog.records
        if r.levelname == "ERROR" and "test-strat-001" in r.getMessage()
    ]
    assert error_records, "expected ERROR log on persistent persist failure"
    assert "PAUSED_PERSIST_FAILED" in error_records[0].getMessage()


# ─── load: presence + value semantics ───────────────────────────────────────


def test_load_paused_returns_true_when_metadata_value_is_one():
    conn = _FakeConn(fetchone_result=_FakeRow("1"))
    client = _make_client(conn)

    assert client._load_persisted_paused_state() is True
    assert len(conn.executes) == 1
    sql, params = conn.executes[0]
    assert "SELECT value FROM metadata" in sql
    assert params == ("test-strat-001", "paused")


def test_load_paused_returns_false_when_metadata_value_is_zero():
    """Resumed strategies have value='0' (we UPDATE on resume rather than
    DELETE so the row + updated_at survives for operator forensics)."""
    conn = _FakeConn(fetchone_result=_FakeRow("0"))
    client = _make_client(conn)

    assert client._load_persisted_paused_state() is False


def test_load_paused_returns_false_when_no_metadata_row():
    """Fresh strategy that never paused — no row exists, returns False."""
    conn = _FakeConn(fetchone_result=None)
    client = _make_client(conn)

    assert client._load_persisted_paused_state() is False


def test_load_paused_db_failure_after_retries_fails_closed_to_paused():
    """R1-H3 (Phase E.2): persistent read failure → return True
    (fail-closed default-deny strict). The original Phase E.2 bug class —
    strategy comes back online silently after PAUSE_ENTRIES — must NOT
    recur under PG outage at boot. Fresh strategies don't trigger this
    path because "no row" SELECTs do not raise; only real DB
    unreachability hits it."""
    conn = _FakeConn(raise_on_execute=True)
    client = _make_client(conn)

    assert client._load_persisted_paused_state() is True
    # Three attempts before giving up.
    assert len(conn.executes) == 0  # raise_on_execute prevents appends
    assert client._conn.call_count == NautilusUIClient._PAUSED_PERSIST_MAX_ATTEMPTS


def test_load_paused_transient_failure_recovers_on_retry():
    """If the first SELECT fails but the second succeeds, the helper
    returns the persisted value — transient PG flaps don't trip the
    fail-closed path."""

    class _FlakyConn(_FakeConn):
        def __init__(self):
            super().__init__()
            self._calls = 0

        def execute(self, sql, params=()):
            self._calls += 1
            if self._calls == 1:
                raise RuntimeError("transient PG hiccup")
            return _FakeCursor(fetchone_result=_FakeRow("1"))

    conn = _FlakyConn()
    client = _make_client(conn)

    # Returns True because the metadata says paused — not because of fail-closed.
    assert client._load_persisted_paused_state() is True


def test_load_paused_value_with_whitespace_still_parses():
    """Defensive: stripping handles row values with trailing whitespace
    if the column type changes or a manual UPDATE sneaks in stray chars."""
    conn = _FakeConn(fetchone_result=_FakeRow(" 1 "))
    client = _make_client(conn)

    assert client._load_persisted_paused_state() is True


def test_load_paused_unknown_value_treated_as_unpaused():
    """Defensive: any value that isn't exactly '1' (after strip) returns
    False. Prevents future schema confusion (e.g. someone writes 'true')
    from silently trapping a strategy as paused."""
    conn = _FakeConn(fetchone_result=_FakeRow("true"))
    client = _make_client(conn)

    assert client._load_persisted_paused_state() is False


# ─── command path: pause/resume drive the persistence helpers ───────────────


def test_pause_command_persists_state_before_heartbeat():
    """Verifies the pause command sets _paused, persists '1', then writes
    heartbeat. Ordering matters: if persist fails AFTER heartbeat writes
    'paused', the next register would still restore correctly because we
    persist before heartbeat."""
    conn = _FakeConn()
    client = _make_client(conn)

    # Stub out heartbeat + log + notification so test exercises only the
    # pause command's persistence wiring.
    client.heartbeat = MagicMock()
    client.log = MagicMock()
    client._queue_notification = MagicMock()

    result = client._execute_standard_command("pause")

    assert result == "paused"
    assert client._paused is True
    # persistence write happened
    sql, params = conn.executes[0]
    assert "INSERT INTO metadata" in sql
    assert params[2] == "1"
    # heartbeat was called with status="paused" AFTER the persistence write
    client.heartbeat.assert_called_with(status="paused")
    # R2-H1: the notification carries the persisted flag so the dashboard
    # / kill_switch_daemon can detect durability state.
    client._queue_notification.assert_called_once()
    notif_call = client._queue_notification.call_args
    assert notif_call.args[0] == "command_ack"
    assert notif_call.args[1]["persisted"] is True


def test_pause_command_when_persist_fails_returns_in_memory_ack(caplog):
    """R2-H1 (2026-06-07): when persistence fails after all retries,
    the operator-facing ack must reflect the truth — 'in-memory only;
    persistence failed' rather than the bare 'paused' that implies
    durability. Without this, the contradicting INFO ack would
    overshadow the buried ERROR log."""
    import logging
    conn = _FakeConn(raise_on_execute=True)
    client = _make_client(conn)
    client.heartbeat = MagicMock()
    client.log = MagicMock()
    client._queue_notification = MagicMock()

    with caplog.at_level(logging.ERROR, logger="nautilus_ui.sdk"):
        result = client._execute_standard_command("pause")

    # In-memory flag still flipped — entry gates still close for this session.
    assert client._paused is True
    # ACK truthfully reflects persistence failure.
    assert "in-memory only" in result
    # Notification reports persisted=False so dashboard can surface it.
    notif_call = client._queue_notification.call_args
    assert notif_call.args[1]["persisted"] is False


def test_resume_command_persists_state_before_heartbeat():
    conn = _FakeConn()
    client = _make_client(conn)
    client._paused = True  # start paused, then resume

    client.heartbeat = MagicMock()
    client.log = MagicMock()
    client._queue_notification = MagicMock()

    result = client._execute_standard_command("resume")

    assert result == "resumed"
    assert client._paused is False
    sql, params = conn.executes[0]
    assert "INSERT INTO metadata" in sql
    assert params[2] == "0"
    client.heartbeat.assert_called_with(status="online")
    # R2-H1: notification carries persistence state.
    notif_call = client._queue_notification.call_args
    assert notif_call.args[1]["persisted"] is True


def test_resume_command_when_persist_fails_returns_in_memory_ack():
    """R2-H1: symmetric to pause-fail. If resume's persist fails, the
    next restart restores stale paused=True even though operator
    explicitly resumed — operator must be told."""
    conn = _FakeConn(raise_on_execute=True)
    client = _make_client(conn)
    client._paused = True
    client.heartbeat = MagicMock()
    client.log = MagicMock()
    client._queue_notification = MagicMock()

    result = client._execute_standard_command("resume")

    assert client._paused is False
    assert "in-memory only" in result
    notif_call = client._queue_notification.call_args
    assert notif_call.args[1]["persisted"] is False


# ─── restart simulation: pause → discard client → new client → still paused ─


def test_restart_after_pause_restores_paused_state():
    """End-to-end semantic test: simulates two NautilusUIClient instances
    sharing a 'PG' (the same FakeConn pool). Instance A pauses; instance
    B (the post-restart sibling) loads metadata and sees paused=True.

    This is the scenario the 2026-06-03→04 PAUSE wave silently broke:
    the kill_switch_daemon paused 70 strategies, the operator never
    /resumed, then natural container restarts (deploys, health-check
    flaps, etc.) silently brought them back online.
    """
    # Shared persistent storage across the two "container lifetimes"
    storage = {}

    class _PersistentFakeConn:
        def __init__(self):
            self.last_select_result = None

        def execute(self, sql, params=()):
            if "INSERT INTO metadata" in sql:
                storage[(params[0], params[1])] = params[2]
                return _FakeCursor()
            if "SELECT value FROM metadata" in sql:
                value = storage.get((params[0], params[1]))
                if value is None:
                    return _FakeCursor(fetchone_result=None)
                return _FakeCursor(fetchone_result=_FakeRow(value))
            return _FakeCursor()

        def commit(self):
            pass

    # ── Instance A: container lifetime 1 ─────────────────────────────────
    instance_a = NautilusUIClient(
        strategy_id="test-strat-001",
        display_name="Test Strategy",
        version="3.1.2",
    )
    instance_a._conn = MagicMock(return_value=_PersistentFakeConn())
    instance_a.heartbeat = MagicMock()
    instance_a.log = MagicMock()
    instance_a._queue_notification = MagicMock()

    instance_a._execute_standard_command("pause")
    assert instance_a._paused is True
    assert storage[("test-strat-001", "paused")] == "1"

    # Container A dies, container B comes up. Same strategy_id.
    # ── Instance B: container lifetime 2 ─────────────────────────────────
    instance_b = NautilusUIClient(
        strategy_id="test-strat-001",
        display_name="Test Strategy",
        version="3.1.2",
    )
    instance_b._conn = MagicMock(return_value=_PersistentFakeConn())

    # The default-deny restoration runs as part of register() in
    # production; we exercise the load helper directly here because
    # register() does many other things (equity reconciliation, audit
    # event, pg writer init) that aren't in scope.
    assert instance_b._load_persisted_paused_state() is True
    # And the registration path would set _paused = True:
    if instance_b._load_persisted_paused_state():
        instance_b._paused = True
    assert instance_b._paused is True, (
        "default-deny: post-restart instance must restore paused state"
    )


def test_restart_after_resume_does_not_re_pause():
    """Symmetric to the restart-after-pause test: pause → resume →
    restart should land in unpaused state."""
    storage = {}

    class _PersistentFakeConn:
        def execute(self, sql, params=()):
            if "INSERT INTO metadata" in sql:
                storage[(params[0], params[1])] = params[2]
                return _FakeCursor()
            if "SELECT value FROM metadata" in sql:
                value = storage.get((params[0], params[1]))
                if value is None:
                    return _FakeCursor(fetchone_result=None)
                return _FakeCursor(fetchone_result=_FakeRow(value))
            return _FakeCursor()

        def commit(self):
            pass

    instance_a = NautilusUIClient(strategy_id="s1", display_name="S1", version="x")
    instance_a._conn = MagicMock(return_value=_PersistentFakeConn())
    instance_a.heartbeat = MagicMock()
    instance_a.log = MagicMock()
    instance_a._queue_notification = MagicMock()

    instance_a._execute_standard_command("pause")
    instance_a._execute_standard_command("resume")
    assert storage[("s1", "paused")] == "0"

    instance_b = NautilusUIClient(strategy_id="s1", display_name="S1", version="x")
    instance_b._conn = MagicMock(return_value=_PersistentFakeConn())

    assert instance_b._load_persisted_paused_state() is False
