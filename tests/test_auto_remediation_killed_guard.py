"""Automatic restarts and resumes must never bypass terminal kill state."""
from __future__ import annotations

import asyncio
import importlib
import sys
import types
from contextlib import contextmanager
from enum import Enum
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


class TerminalKilledState(str, Enum):
    KILLED = "KILLED"
    NOT_KILLED = "NOT_KILLED"
    UNKNOWN = "UNKNOWN"


def _auto(monkeypatch, terminal_state, mapping):
    calls = []
    if isinstance(mapping, dict) and mapping.get("strategy_id") and mapping.get("id"):
        mapping = {
            "is_strategy": True,
            "postgres_client_addr": "172.30.0.17",
            **mapping,
        }
    queries = types.ModuleType("queries")
    queries.resolve_container_info = lambda target: mapping
    queries.restart_container_exact = lambda cid, sid, **_kwargs: (calls.append((cid, sid)) or (True, "ok"))
    @contextmanager
    def transaction():
        yield object()
    queries.trusted_pg_transaction = transaction
    baselines = types.ModuleType("restart_baselines")
    event = types.SimpleNamespace(id="00000000-0000-0000-0000-000000000057")
    baselines.create_pending_restart = lambda **_kwargs: event
    baselines.mark_actuated = lambda *_args: event
    baselines.mark_failed = lambda *_args: event
    daemon = types.ModuleType("kill_switch_daemon")
    daemon.TerminalKilledState = TerminalKilledState
    daemon.get_terminal_killed_state = lambda sid: terminal_state
    monkeypatch.setitem(sys.modules, "queries", queries)
    monkeypatch.setitem(sys.modules, "kill_switch_daemon", daemon)
    monkeypatch.setitem(sys.modules, "restart_baselines", baselines)
    sys.modules.pop("auto_remediation", None)
    return importlib.import_module("auto_remediation"), calls


def test_auto_restart_only_runs_for_explicit_not_killed_state(monkeypatch):
    auto, calls = _auto(
        monkeypatch, TerminalKilledState.KILLED,
        {"name": "strategy-container", "id": "a" * 12, "strategy_id": "strategy_1"},
    )
    messages = []
    assert auto._do_restart("strategy-container", messages.append) is False
    assert calls == []
    assert any("KILLED" in message for message in messages)

    auto, calls = _auto(
        monkeypatch, TerminalKilledState.NOT_KILLED,
        {"name": "strategy-container", "id": "a" * 12, "strategy_id": "strategy_1"},
    )
    assert auto._do_restart("strategy-container") is True
    assert calls == [("a" * 12, "strategy_1")]


def test_auto_restart_blocks_unknown_mapping_and_notifies_operator(monkeypatch):
    for mapping in (
        None,
        {"name": "strategy-container", "id": "a" * 12, "strategy_id": ""},
        {"name": "strategy-container", "strategy_id": "strategy_1"},
    ):
        auto, calls = _auto(monkeypatch, TerminalKilledState.NOT_KILLED, mapping)
        messages = []
        assert auto._do_restart("strategy-container", messages.append) is False
        assert calls == []
        assert any("UNKNOWN" in message and "blocked" in message.lower() for message in messages)


def _bot(monkeypatch, terminal_state):
    queries = types.ModuleType("queries")
    queries.strategy_capability_enabled = lambda sid, cap: True
    daemon = types.ModuleType("kill_switch_daemon")
    daemon.TerminalKilledState = TerminalKilledState
    daemon.get_terminal_killed_state = lambda sid: terminal_state
    monkeypatch.setitem(sys.modules, "queries", queries)
    monkeypatch.setitem(sys.modules, "kill_switch_daemon", daemon)
    sys.modules.pop("bot_handler", None)
    bot_handler = importlib.import_module("bot_handler")
    relay = types.SimpleNamespace(
        _monitored_containers={"strategy-container": "strategy_1"},
        _kill_switch_state=None,
        _executor=None,
    )
    sent = []
    sender = types.SimpleNamespace(send_message=lambda *args: sent.append(args))
    store = types.SimpleNamespace(load=lambda: "chat")
    return bot_handler, bot_handler.BotHandler(store, sender, "token", relay), sent


def test_resume_commands_and_execution_time_recheck_fail_closed(monkeypatch):
    bot_handler, bot, sent = _bot(monkeypatch, TerminalKilledState.UNKNOWN)
    confirmed = []

    async def confirm(*args, **kwargs):
        confirmed.append((args, kwargs))

    monkeypatch.setattr(bot, "_cmd_confirm", confirm)
    asyncio.run(bot._cmd_resume("chat", "strategy_1"))
    asyncio.run(bot._cmd_resume_all("chat"))
    assert confirmed == []
    assert len(sent) == 2
    assert all("UNKNOWN" in args[-1] for args in sent)

    writes = []
    writer = types.ModuleType("commands_writer")
    writer.write_command = lambda *args, **kwargs: writes.append(args) or 1
    monkeypatch.setitem(sys.modules, "commands_writer", writer)
    asyncio.run(bot._do_resume("chat", ["strategy_1"], None, clear_kill_cooldown=False))
    assert writes == []
    assert "UNKNOWN" in sent[-1][-1]
