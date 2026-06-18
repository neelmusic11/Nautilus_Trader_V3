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


def _client(select_rows=None):
    c = NautilusUIClient.__new__(NautilusUIClient)
    c.strategy_id = "PROJ"
    c._lock = threading.Lock()
    fake = _FakeConn(select_rows=select_rows)
    c._conn = lambda: fake
    c._fake = fake
    c.write_audit = lambda **kw: c.__dict__.setdefault("_audits", []).append(kw)
    return c


# ── resolve_force_exit_targets ──────────────────────────────────────────────
def test_resolve_all_returns_open_position_ids():
    c = _client(select_rows=[
        {"nt_position_id": "P-1", "symbol": "BTCUSDT"},
        {"nt_position_id": "P-2", "symbol": "ETHUSDT"},
        {"nt_position_id": "", "symbol": "XRPUSDT"},     # unmanaged → skipped
    ])
    assert c.resolve_force_exit_targets({"tradeid": "all"}) == ["P-1", "P-2"]


def test_resolve_all_symbol_filter():
    c = _client(select_rows=[
        {"nt_position_id": "P-1", "symbol": "BTCUSDT"},
        {"nt_position_id": "P-2", "symbol": "ETHUSDT"},
    ])
    assert c.resolve_force_exit_targets({"tradeid": "all", "symbol": "ETHUSDT"}) == ["P-2"]


def test_resolve_specific_tradeid(monkeypatch):
    c = _client()
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t: {"nt_position_id": "P-9"})
    assert c.resolve_force_exit_targets({"tradeid": 9}) == ["P-9"]


def test_resolve_specific_not_open_returns_empty(monkeypatch):
    c = _client()
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t: None)   # already flat / unknown
    assert c.resolve_force_exit_targets({"tradeid": 9}) == []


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
