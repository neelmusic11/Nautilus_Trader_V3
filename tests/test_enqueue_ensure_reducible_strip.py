"""M-CL5 R3-F1: `ensure_reducible` is an internal kill-switch contract — it must be
settable ONLY via the trusted kwarg on enqueue_durable_command, never accepted from
a caller-supplied payload. This stops a generic command ingress (which forwards raw
payload) from forging the flag to un-HALT a strategy halted by the autonomous breaker.
"""
from __future__ import annotations

from nui.manager import commands


def _capture(monkeypatch):
    captured = {}

    def fake_enqueue_command(
        sid, command, payload, *, source="web_ui", actor="", require_terminal_latch_reset=False,
    ):
        assert not captured, "single durable request enqueued more than once"
        captured["payload"] = dict(payload)
        captured["require_terminal_latch_reset"] = require_terminal_latch_reset
        return {"command_id": 1, "correlation_id": "c", "deduped": False, "command": command}

    monkeypatch.setattr(commands, "enqueue_command", fake_enqueue_command)
    return captured


def test_external_payload_flag_is_stripped(monkeypatch):
    captured = _capture(monkeypatch)
    # A caller (e.g. generic submit_command) puts the flag in the payload, no kwarg.
    commands.enqueue_durable_command(
        "s8", "CLOSE_ALL", {"ordertype": "market", "ensure_reducible": True}, actor_sub="op",
    )
    assert "ensure_reducible" not in captured["payload"], "external flag must be stripped"
    assert captured["require_terminal_latch_reset"] is False


def test_trusted_latch_reset_does_not_grant_reduce_authority(monkeypatch):
    captured = _capture(monkeypatch)
    commands.enqueue_durable_command(
        "s8", "CLOSE_ALL", {"ensure_reducible": True}, require_terminal_latch_reset=True,
    )
    assert captured["require_terminal_latch_reset"] is True
    assert "ensure_reducible" not in captured["payload"]


def test_kwarg_sets_the_flag(monkeypatch):
    captured = _capture(monkeypatch)
    commands.enqueue_durable_command(
        "s8", "CLOSE_ALL", {"ordertype": "market"}, actor_sub="op", ensure_reducible=True,
    )
    assert captured["payload"].get("ensure_reducible") is True


def test_external_flag_stripped_even_when_kwarg_false(monkeypatch):
    captured = _capture(monkeypatch)
    commands.enqueue_durable_command(
        "s8", "CLOSE_ALL", {"ensure_reducible": True}, ensure_reducible=False,
    )
    assert "ensure_reducible" not in captured["payload"]
