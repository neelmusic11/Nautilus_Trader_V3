"""Gates for the SDK command-lifecycle helper methods (Phase 15 M-CL3 3d).

These are the nui_client interface consumed by
Nautilus_Strategies/strategies/shared/command_lifecycle.py:
  resolve_force_exit_targets / set_command_targets / submit_force_exit /
  finalize_untracked_command / audit_command_event.

Tested via __new__ (skip __init__) + a fake PGConnection-style conn so the
validation/routing/SQL-shape/status-mirror logic is covered with no DB/NT-core.
The full real-PG path is exercised by the M-CL3 3g behavioural e2e.
"""
from __future__ import annotations

import threading

import pytest

from nui.sdk.client import NautilusUIClient


class _FakeResult:
    def __init__(self, rows=None, rowcount=1):
        self._rows = rows or []
        self.rowcount = rowcount

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _FakeConn:
    def __init__(self, select_rows=None):
        self.calls = []           # (sql, params)
        self._select_rows = select_rows or []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if sql.strip().upper().startswith("SELECT"):
            return _FakeResult(self._select_rows)
        return _FakeResult(rowcount=1)

    def commit(self):
        self.calls.append(("COMMIT", None))

    def rollback(self):
        self.calls.append(("ROLLBACK", None))


def _client(select_rows=None):
    c = NautilusUIClient.__new__(NautilusUIClient)
    c.strategy_id = "PROJ"
    c._lock = threading.Lock()
    fake = _FakeConn(select_rows=select_rows)
    c._conn = lambda: fake
    c._fake = fake
    c._actor = None  # universal-fix cache resolution: no actor → stored id kept
    c.write_audit = lambda **kw: c.__dict__.setdefault("_audits", []).append(kw)
    return c


class _RaisingThenOkConn:
    """3GB-R2-H1 harness: the FIRST execute (the open-trade lookup) raises a
    transient DB error; later executes (the status-agnostic existence check)
    succeed and return ``second_rows``. Models 'lookup timed out but the trade is
    genuinely open' — the fail-open scenario the H1 fix must prevent."""

    def __init__(self, second_rows):
        self.calls = []
        self.rolled_back = 0
        self._second_rows = second_rows

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if len(self.calls) == 1:
            raise RuntimeError("statement timeout")
        return _FakeResult(self._second_rows)

    def rollback(self):
        self.rolled_back += 1

    def commit(self):
        pass


def _client_conn(conn):
    c = NautilusUIClient.__new__(NautilusUIClient)
    c.strategy_id = "PROJ"
    c._lock = threading.Lock()
    c._conn = lambda: conn
    c._actor = None  # universal-fix cache resolution: no actor → stored id kept
    return c


def test_complete_command_writes_terminal_lifecycle_state() -> None:
    c = _client()

    c.complete_command(7, success=True, lease_id="lease-1")
    sql, params = c._fake.calls[0]
    assert "lifecycle_state" in sql
    assert params[0] == "done"
    assert params[1] == "completed"

    c = _client()
    c.complete_command(8, success=False, error="boom")
    sql, params = c._fake.calls[0]
    assert "lifecycle_state" in sql
    assert params[0] == "failed"
    assert params[1] == "failed"


class _AuditUpdateFailsConn:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if "UPDATE nui_audit_log" in sql:
            raise PermissionError("permission denied for table nui_audit_log")
        return _FakeResult(rowcount=1)

    def commit(self):
        self.calls.append(("COMMIT", None))

    def rollback(self):
        self.calls.append(("ROLLBACK", None))


def test_complete_command_commits_command_before_best_effort_audit_update() -> None:
    conn = _AuditUpdateFailsConn()
    c = _client_conn(conn)

    c.complete_command(7, success=True, lease_id="lease-1")

    command_update_idx = next(
        idx for idx, (sql, _params) in enumerate(conn.calls)
        if isinstance(sql, str) and "UPDATE nui_commands" in sql
    )
    first_commit_idx = conn.calls.index(("COMMIT", None))
    audit_update_idx = next(
        idx for idx, (sql, _params) in enumerate(conn.calls)
        if isinstance(sql, str) and "UPDATE nui_audit_log" in sql
    )
    rollback_idx = conn.calls.index(("ROLLBACK", None))

    assert command_update_idx < first_commit_idx < audit_update_idx < rollback_idx


# ── resolve_force_exit_targets ──────────────────────────────────────────────
def test_resolve_all_returns_open_position_ids():
    # No actor on this client → the universal-fix cache resolution is a no-op and
    # the stored ids pass through unchanged (the cache-authoritative behaviour has
    # its own behavioural suite in test_sdk_force_exit_cache_authoritative.py).
    c = _client(select_rows=[
        {"nt_position_id": "P-1", "symbol": "BTCUSDT", "pos_dir": 1},
        {"nt_position_id": "P-2", "symbol": "ETHUSDT", "pos_dir": 1},
        {"nt_position_id": "", "symbol": "XRPUSDT", "pos_dir": 1},   # unmanaged → skipped
    ])
    assert c.resolve_force_exit_targets({"tradeid": "all"}) == ["P-1", "P-2"]


def test_resolve_all_symbol_filter():
    c = _client(select_rows=[
        {"nt_position_id": "P-1", "symbol": "BTCUSDT", "pos_dir": 1},
        {"nt_position_id": "P-2", "symbol": "ETHUSDT", "pos_dir": -1},
    ])
    assert c.resolve_force_exit_targets({"tradeid": "all", "symbol": "ETHUSDT"}) == ["P-2"]


def test_resolve_specific_tradeid(monkeypatch):
    c = _client()
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t, **kw: {"nt_position_id": "P-9"})
    assert c.resolve_force_exit_targets({"tradeid": 9}) == ["P-9"]


def test_resolve_specific_open_but_unmanaged_raises(monkeypatch):
    """3GB-M2: an OPEN row with no nt_position_id cannot be closed automatically
    → must raise (→ caller manual_action_required), NOT report a false 'already
    flat' on a genuinely open position."""
    c = _client()
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t, **kw: {"nt_position_id": ""})
    with pytest.raises(RuntimeError, match="no tracked position id"):
        c.resolve_force_exit_targets({"tradeid": 9})


def test_resolve_specific_already_closed_returns_empty(monkeypatch):
    """3G-B: ref matched a row but it's already CLOSED → legitimately already
    flat → [] (caller completes as a no-op)."""
    c = _client()
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t, **kw: None)        # no OPEN row
    monkeypatch.setattr(c, "_pg_trade_exists_any_status", lambda t: True)  # but a closed row exists
    assert c.resolve_force_exit_targets({"tradeid": 9}) == []


def test_resolve_specific_unresolvable_ref_raises(monkeypatch):
    """3G-B core: ref matched NO row at all (e.g. the venue trade id, not the
    trade row id) → MUST raise (loud failure), NEVER a false 'already flat' on a
    destructive close."""
    c = _client()
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t, **kw: None)         # no OPEN row
    monkeypatch.setattr(c, "_pg_trade_exists_any_status", lambda t: False)  # AND no closed row
    with pytest.raises(ValueError, match="did not match"):
        c.resolve_force_exit_targets({"tradeid": 45506556})


def test_resolve_specific_db_error_propagates_not_flat(monkeypatch):
    """3G-B fail-closed: a DB error during the existence check must propagate
    (caller → manual_action_required), NOT be swallowed into a false 'already
    flat' success."""
    c = _client()
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t, **kw: None)

    def _boom(_t):
        raise RuntimeError("pg down")
    monkeypatch.setattr(c, "_pg_trade_exists_any_status", _boom)
    with pytest.raises(RuntimeError):
        c.resolve_force_exit_targets({"tradeid": 9})


def test_resolve_open_lookup_db_error_fails_closed_not_false_flat():
    """3GB-R2-H1 regression: the open-trade lookup hits a transient DB error
    while the trade is genuinely OPEN. Must PROPAGATE (→ caller
    manual_action_required), NOT swallow-to-None and then — because the
    status-agnostic existence check succeeds — report a false 'already flat' on a
    destructive close. Also confirms the aborted txn is rolled back (3GB-M1).

    On the pre-H1 code (no raise_on_error) this returns [] (false already_flat)
    and the test fails — that is the regression this locks in."""
    conn = _RaisingThenOkConn(second_rows=[{"exists": 1}])  # existence check WOULD find the open row
    c = _client_conn(conn)
    with pytest.raises(RuntimeError):
        c.resolve_force_exit_targets({"tradeid": 9})
    assert conn.rolled_back >= 1


def test_pg_trade_exists_any_status_by_id():
    c = _client(select_rows=[{"exists": 1}])  # SELECT 1 → one row
    assert c._pg_trade_exists_any_status(9) is True
    sql, params = c._fake.calls[-1]
    assert "live_trades" in sql and "id = ?" in sql and "status" not in sql.lower()
    assert params == ("PROJ", 9)


def test_pg_trade_exists_any_status_no_row():
    c = _client(select_rows=[])  # no row
    assert c._pg_trade_exists_any_status(45506556) is False


def test_pg_trade_exists_any_status_by_nt_position_id():
    c = _client(select_rows=[{"exists": 1}])
    assert c._pg_trade_exists_any_status("S8-ELLIOT-LAUSDT-PERP-1-LONG") is True
    sql, params = c._fake.calls[-1]
    assert "nt_position_id = ?" in sql
    assert params == ("PROJ", "S8-ELLIOT-LAUSDT-PERP-1-LONG")


@pytest.mark.parametrize("payload", [
    {},                              # missing tradeid
    {"tradeid": None},
    {"tradeid": "abc"},              # non-numeric
    {"tradeid": True},               # bool not allowed
    {"tradeid": [1, 2]},
])
def test_resolve_malformed_raises(payload):
    c = _client()
    with pytest.raises(ValueError):
        c.resolve_force_exit_targets(payload)


# ── set_command_targets ─────────────────────────────────────────────────────
def test_set_command_targets_updates_array():
    c = _client()
    c.set_command_targets(7, ["P-1", "P-2"])
    sql, params = c._fake.calls[0]
    assert "UPDATE nui_commands SET target_position_ids" in sql
    assert params == (["P-1", "P-2"], 7)


# ── finalize_untracked_command ──────────────────────────────────────────────
@pytest.mark.parametrize("lifecycle,expect_status,expect_result", [
    ("completed", "done", "success"),
    ("failed", "failed", "failure"),
    ("manual_action_required", "failed", "failure"),
    ("cancelled", "failed", "failure"),
])
def test_finalize_status_mirror_and_audit(lifecycle, expect_status, expect_result):
    c = _client()
    c.finalize_untracked_command(
        7, lifecycle_state=lifecycle, failure_stage="x", error="boom",
        next_action="do y", evidence={"already_flat": True},
    )
    sql, params = c._fake.calls[0]
    assert "UPDATE nui_commands SET lifecycle_state" in sql
    assert params[0] == lifecycle
    assert params[1] == expect_status
    # audit written outside the lock with the mirrored result
    audit = c.__dict__["_audits"][0]
    assert audit["action"] == f"lifecycle:{lifecycle}"
    assert audit["result"] == expect_result
    assert audit["command_id"] == 7
    assert audit["payload"] == {"already_flat": True}


def test_finalize_unknown_state_defaults_failed():
    c = _client()
    c.finalize_untracked_command(7, lifecycle_state="weird")
    assert c._fake.calls[0][1][1] == "failed"


# ── submit_force_exit routing (close_* monkeypatched) ───────────────────────
def test_submit_force_exit_all(monkeypatch):
    c = _client()
    seen = {}
    monkeypatch.setattr(c, "close_all_positions",
                        lambda **kw: seen.update(kw) or 3)
    assert c.submit_force_exit({"tradeid": "all"}, 7) == 3
    assert seen["command_id"] == 7


def test_submit_force_exit_specific(monkeypatch):
    c = _client()
    seen = {}
    monkeypatch.setattr(c, "close_position",
                        lambda tid, **kw: seen.update({"tid": tid, **kw}) or True)
    assert c.submit_force_exit({"tradeid": "456"}, 7) == 1
    assert seen["tid"] == 456
    assert seen["command_id"] == 7
