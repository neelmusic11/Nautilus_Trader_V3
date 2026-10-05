"""The real kill path must persist a latch and restarts must retain identity."""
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


def _daemon():
    sys.modules.pop("kill_switch_daemon", None)
    return importlib.import_module("kill_switch_daemon")


def test_real_auto_pause_kill_path_uses_atomic_latch_and_pause_writer(monkeypatch):
    daemon = _daemon()
    writes = []
    writer = types.ModuleType("commands_writer")
    writer.write_kill_latched_pause = lambda strategy_id, payload, **kwargs: (
        writes.append((strategy_id, payload, kwargs)) or 42
    )
    monkeypatch.setitem(sys.modules, "commands_writer", writer)
    persisted = []
    monkeypatch.setattr(daemon, "_persist_breach_watermark", lambda breach, command_id: persisted.append(command_id))

    breach = daemon.ThresholdBreach(
        "daily loss", strategy_id="strategy_1", kind="daily_loss",
        watermark_key="wm", max_trade_id=7, auto_pause=True,
    )

    class Relay:
        async def on_event(self, *_args):
            return None

    asyncio.run(daemon._fire_kill_switch(Relay(), daemon.KillSwitchState(), breach))
    assert writes and writes[0][0] == "strategy_1"
    assert writes[0][2]["reason"] == "daily loss"
    assert writes[0][2]["source"] == "kill_switch_daemon"
    assert persisted == [42]


def test_auto_restart_passes_resolved_exact_identity_to_restart(monkeypatch):
    class State(str, Enum):
        KILLED = "KILLED"
        NOT_KILLED = "NOT_KILLED"
        UNKNOWN = "UNKNOWN"

    calls = []
    queries = types.ModuleType("queries")
    queries.resolve_container_info = lambda _target: {
        "name": "strategy-container", "id": "a" * 12, "strategy_id": "strategy_1",
        "is_strategy": True, "postgres_client_addr": "172.30.0.17",
    }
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
    daemon.TerminalKilledState = State
    daemon.get_terminal_killed_state = lambda _sid: State.NOT_KILLED
    monkeypatch.setitem(sys.modules, "queries", queries)
    monkeypatch.setitem(sys.modules, "kill_switch_daemon", daemon)
    monkeypatch.setitem(sys.modules, "restart_baselines", baselines)
    sys.modules.pop("auto_remediation", None)
    auto = importlib.import_module("auto_remediation")

    assert auto._do_restart("strategy-container") is True
    assert calls == [("a" * 12, "strategy_1")]


def test_exact_restart_rejects_changed_container_strategy_mapping(monkeypatch):
    import queries

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql, _params=()):
            self.sql = sql

        def fetchone(self):
            if "FROM strategies" in self.sql:
                return ("strategy_1",)
            return ("NOT_KILLED", 1)

    class Conn:
        def cursor(self, **_kwargs):
            return Cursor()

    @contextmanager
    def fake_pg():
        yield Conn()

    monkeypatch.setattr(queries, "_pg", fake_pg)

    monkeypatch.setattr(queries, "_docker_get", lambda _path: {
        "Config": {"Labels": {"nautilus.strategy_id": "strategy_2"}},
    })
    posted = []
    monkeypatch.setattr(queries, "_docker_post", lambda path: posted.append(path) or (True, "ok"))

    ok, detail = queries.restart_container_exact("a" * 12, "strategy_1")
    assert ok is False
    assert "mapping changed" in detail.lower()
    assert posted == []
