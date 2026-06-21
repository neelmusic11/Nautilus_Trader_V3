"""M-CL5: the /kill-switch endpoint must honour the request ``mode``.

Before M-CL5 the endpoint took no body, so the frontend ``mode="halt_flat"``
("Flat now") was silently dropped and the kill switch only HALTED — it never
closed positions. Now:

  * ``halt`` (default / no body) — set every strategy to HALTED, no flatten
    (backward-compatible).
  * ``halt_flat`` — set every strategy to REDUCING (a HALTED RiskEngine would
    DENY the reduce-only close) THEN enqueue CLOSE_ALL per strategy.

Drives the endpoint function directly with the DB + both enqueue ingresses
stubbed (mirrors tests/test_force_exit_endpoint_nt_position_id.py).
"""
from __future__ import annotations

import pytest

from nui.manager import manager
from nui.manager.routers import strategies_2


class _FakeRows:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeDB:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, sql, params=()):
        if "FROM strategies" in sql:
            return _FakeRows(self._rows)
        return _FakeRows([])

    def commit(self):
        pass


class _FakeGetDB:
    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return _FakeDB(self._rows)

    def __exit__(self, *exc):
        return False


@pytest.fixture
def harness(monkeypatch):
    """Stub the DB (two strategies) + both enqueue ingresses; capture every call
    in order so we can assert REDUCING-before-CLOSE_ALL and zero-flatten paths."""
    sids = [{"id": "s8_elliotv5ho_5m_binance_nt"}, {"id": "s4_ralli_v1_binance_nt"}]
    calls: list = []
    fail_block_for: set = set()

    def fake_enqueue_command(sid, command, payload=None, *, source="web_ui", actor=""):
        if sid in fail_block_for:
            raise RuntimeError("simulated enqueue failure")
        calls.append(("set_risk_state", sid, dict(payload or {})))
        return {"command_id": len(calls)}

    def fake_enqueue_durable(sid, action, payload, actor_sub="web_ui", *, pg_conn=None,
                             ensure_reducible=False):
        calls.append(("close", sid, action, dict(payload or {}), ensure_reducible))
        return {"command_id": len(calls)}

    monkeypatch.setattr(strategies_2, "enqueue_command", fake_enqueue_command)
    monkeypatch.setattr(strategies_2, "enqueue_durable_command", fake_enqueue_durable)
    monkeypatch.setattr(strategies_2, "_write_audit_log", lambda *a, **k: None)
    monkeypatch.setattr(manager, "get_db", lambda: _FakeGetDB(sids))
    monkeypatch.setattr(manager, "_broadcast_sse", lambda *a, **k: None, raising=False)

    return {"calls": calls, "sids": [r["id"] for r in sids], "fail_block_for": fail_block_for}


def _call(body):
    return strategies_2.kill_switch_atomic(body=body, _={"sub": "test"}, _csrf=None)


def test_default_no_body_halts_only(harness):
    """A body-less POST behaves exactly as before: HALTED per strategy, no flatten."""
    result = _call(None)

    set_states = [c for c in harness["calls"] if c[0] == "set_risk_state"]
    closes = [c for c in harness["calls"] if c[0] == "close"]
    assert {c[1] for c in set_states} == set(harness["sids"])
    assert all(c[2]["state"] == "HALTED" for c in set_states)
    assert closes == [], "halt mode must NOT enqueue any CLOSE_ALL"
    assert result["mode"] == "halt"
    assert result["halted_count"] == 2
    assert "flattened" not in result and "next_step" not in result


def test_explicit_halt_mode_halts_only(harness):
    result = _call({"mode": "halt"})
    assert all(c[2]["state"] == "HALTED" for c in harness["calls"] if c[0] == "set_risk_state")
    assert not [c for c in harness["calls"] if c[0] == "close"]
    assert result["mode"] == "halt"


def test_halt_flat_sets_reducing_then_closes_all(harness):
    """halt_flat = REDUCING (allows the reduce-only close) + CLOSE_ALL per strategy."""
    result = _call({"mode": "halt_flat"})

    set_states = [c for c in harness["calls"] if c[0] == "set_risk_state"]
    closes = [c for c in harness["calls"] if c[0] == "close"]
    # Every strategy set to REDUCING (NOT HALTED — a HALTED engine denies the close).
    assert {c[1] for c in set_states} == set(harness["sids"])
    assert all(c[2]["state"] == "REDUCING" for c in set_states)
    # Every strategy gets a CLOSE_ALL with the ensure_reducible KWARG (not a payload
    # key) so the force_exit dispatch un-HALTs ONLY on the kill-switch path, and a
    # generic command ingress can't forge the flag via raw payload (R3-F1).
    assert {c[1] for c in closes} == set(harness["sids"])
    assert all(
        c[2] == "CLOSE_ALL"
        and c[3].get("ordertype") == "market"
        and c[4] is True  # the ensure_reducible kwarg
        for c in closes
    )
    assert result["mode"] == "halt_flat"
    assert result["entry_state"] == "REDUCING"
    assert set(result["flattened"]) == set(harness["sids"])
    assert "next_step" in result


def test_halt_flat_enqueues_reducing_before_close_per_strategy(harness):
    """The endpoint ENQUEUES REDUCING before that strategy's CLOSE_ALL. NOTE: this
    asserts manager-side *enqueue* order, NOT cross-process *consumption* order — the
    set_risk_state and CLOSE_ALL are drained by two different consumers (SDK daemon vs
    lifecycle bridge) with no ordering guarantee. The actual race (a close submitted
    before REDUCING lands on an already-HALTED strategy) is closed separately by the
    force_exit handler calling ensure_reducible_for_force_exit() on the same consumer
    thread right before the submit — see tests/test_sdk_ensure_reducible_for_force_exit.py
    and strategies/shared/tests/test_force_exit_ensure_reducible.py."""
    _call({"mode": "halt_flat"})
    for sid in harness["sids"]:
        order = [c[0] for c in harness["calls"] if c[1] == sid]
        assert order == ["set_risk_state", "close"], f"bad order for {sid}: {order}"


def test_unknown_mode_is_failsafe_halt(harness):
    """An unknown/garbage mode must NEVER flatten — fail safe to halt-only."""
    result = _call({"mode": "obliterate"})
    assert result["mode"] == "halt"
    assert all(c[2]["state"] == "HALTED" for c in harness["calls"] if c[0] == "set_risk_state")
    assert not [c for c in harness["calls"] if c[0] == "close"]


def test_block_failure_skips_flatten_for_that_strategy(harness):
    """If a strategy's entry-block enqueue fails, it must be reported as failed and
    NOT flattened (never strip a strategy we couldn't even put into REDUCING)."""
    harness["fail_block_for"].add("s4_ralli_v1_binance_nt")
    result = _call({"mode": "halt_flat"})

    closes = [c[1] for c in harness["calls"] if c[0] == "close"]
    assert "s4_ralli_v1_binance_nt" not in closes, "must not CLOSE_ALL a strategy whose block failed"
    assert result["failed"] == ["s4_ralli_v1_binance_nt"]
    assert result["flattened"] == ["s8_elliotv5ho_5m_binance_nt"]
    assert result["halted_count"] == 1


def test_no_strategies_registered(harness, monkeypatch):
    monkeypatch.setattr(manager, "get_db", lambda: _FakeGetDB([]))
    result = _call({"mode": "halt_flat"})
    assert result["halted_count"] == 0
    assert result.get("warning") == "no_strategies_registered"
