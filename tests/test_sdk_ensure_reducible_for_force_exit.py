"""M-CL5: NautilusUIClient.ensure_reducible_for_force_exit() moves a HALTED
strategy to REDUCING (so the reduce-only force_exit close is not denied) and is a
no-op otherwise. Best-effort — never raises.

Tested via __new__ (skip __init__) with _import_circuit_breaker + log stubbed.
"""
from __future__ import annotations

from nui.sdk.client import NautilusUIClient


def _client(state, *, importable=True, reduce_raises=False):
    c = NautilusUIClient.__new__(NautilusUIClient)
    rec = {"reduce_called": 0, "logs": []}
    c.log = lambda level, msg: rec["logs"].append((level, msg))

    def reduce_trading(reason=""):
        rec["reduce_called"] += 1
        if reduce_raises:
            raise RuntimeError("boom")
        return True

    if importable:
        c._import_circuit_breaker = lambda: (
            lambda: state,            # get_trading_state_str
            lambda **k: True,         # halt_trading
            reduce_trading,           # reduce_trading
            lambda **k: True,         # resume_trading
        )
    else:
        c._import_circuit_breaker = lambda: None
    return c, rec


def test_halted_moves_to_reducing():
    c, rec = _client("HALTED")
    c.ensure_reducible_for_force_exit()
    assert rec["reduce_called"] == 1


def test_active_is_noop():
    c, rec = _client("ACTIVE")
    c.ensure_reducible_for_force_exit()
    assert rec["reduce_called"] == 0


def test_reducing_is_noop():
    c, rec = _client("REDUCING")
    c.ensure_reducible_for_force_exit()
    assert rec["reduce_called"] == 0


def test_circuit_breaker_unimportable_does_not_raise():
    c, rec = _client("HALTED", importable=False)
    c.ensure_reducible_for_force_exit()  # must not raise
    assert rec["reduce_called"] == 0


def test_reduce_failure_is_swallowed():
    c, rec = _client("HALTED", reduce_raises=True)
    c.ensure_reducible_for_force_exit()  # best-effort — must not raise
    assert rec["reduce_called"] == 1
