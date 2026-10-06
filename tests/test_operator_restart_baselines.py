"""Operator restart paths use the trusted restart-baseline lifecycle."""
from __future__ import annotations

import sys
import types
from contextlib import contextmanager
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


def test_relay_operator_restart_persists_pending_then_transitions_under_lock(monkeypatch):
    import queries

    calls: list[tuple] = []
    connection = object()
    event = types.SimpleNamespace(id="00000000-0000-0000-0000-000000000057")
    baselines = types.ModuleType("restart_baselines")
    baselines.create_pending_restart = lambda **kwargs: calls.append(("pending", kwargs)) or event
    baselines.mark_actuated = lambda conn, event_id: calls.append(("actuated", conn, event_id)) or event
    baselines.mark_failed = lambda conn, event_id, reason: calls.append(("failed", conn, event_id, reason)) or event
    monkeypatch.setitem(sys.modules, "restart_baselines", baselines)

    @contextmanager
    def transaction():
        calls.append(("tx_enter", connection))
        yield connection
        calls.append(("tx_commit", connection))

    monkeypatch.setattr(queries, "trusted_pg_transaction", transaction)
    monkeypatch.setattr(queries, "_precheck_strategy_restart", lambda _sid: (True, "ok"))
    monkeypatch.setattr(
        queries,
        "restart_container_exact",
        lambda cid, sid, **kwargs: calls.append(("docker", cid, sid, kwargs)) or (True, "ok"),
    )

    result = queries.restart_strategy_with_baseline(
        "a" * 64,
        "strategy_1",
        "172.30.0.17",
        source="operator",
    )

    assert result == (True, "ok", str(event.id))
    assert calls[0][0] == "pending"
    pending = calls[0][1]
    assert pending["container_id"] == "a" * 64
    assert pending["strategy_id"] == "strategy_1"
    assert pending["expected_client_addr"] == "172.30.0.17"
    assert pending["source"] == "operator"
    docker_i = next(i for i, call in enumerate(calls) if call[0] == "docker")
    actuated_i = next(i for i, call in enumerate(calls) if call[0] == "actuated")
    commit_i = next(i for i, call in enumerate(calls) if call[0] == "tx_commit")
    assert docker_i < actuated_i < commit_i
    assert calls[docker_i][3]["connection"] is connection
    assert calls[docker_i][3]["expected_client_addr"] == "172.30.0.17"


def test_relay_operator_docker_failure_is_durable_failed(monkeypatch):
    import queries

    calls: list[tuple] = []
    event = types.SimpleNamespace(id="00000000-0000-0000-0000-000000000057")
    baselines = types.ModuleType("restart_baselines")
    baselines.create_pending_restart = lambda **kwargs: calls.append(("pending", kwargs)) or event
    baselines.mark_actuated = lambda *args: calls.append(("actuated", *args))
    baselines.mark_failed = lambda conn, event_id, reason: calls.append(("failed", event_id, reason)) or event
    monkeypatch.setitem(sys.modules, "restart_baselines", baselines)

    @contextmanager
    def transaction():
        yield object()
        calls.append(("commit",))

    monkeypatch.setattr(queries, "trusted_pg_transaction", transaction)
    monkeypatch.setattr(queries, "_precheck_strategy_restart", lambda _sid: (True, "ok"))
    monkeypatch.setattr(queries, "restart_container_exact", lambda *args, **kwargs: (False, "HTTP 500"))

    assert queries.restart_strategy_with_baseline(
        "a" * 64, "strategy_1", "172.30.0.17", source="operator"
    ) == (False, "HTTP 500", str(event.id))
    assert any(call[0] == "failed" and "500" in call[2] for call in calls)
    assert calls[-1] == ("commit",)
    assert not any(call[0] == "actuated" for call in calls)


def test_relay_operator_terminal_precheck_blocks_before_pending(monkeypatch):
    import queries

    baselines = types.ModuleType("restart_baselines")
    baselines.create_pending_restart = lambda **_kwargs: pytest.fail("must not create PENDING")
    monkeypatch.setitem(sys.modules, "restart_baselines", baselines)
    monkeypatch.setattr(
        queries,
        "_precheck_strategy_restart",
        lambda _sid: (False, "Terminal KILLED/UNKNOWN state; restart blocked"),
    )

    ok, detail, event_id = queries.restart_strategy_with_baseline(
        "a" * 64, "strategy_1", "172.30.0.17", source="operator"
    )
    assert ok is False
    assert "KILLED" in detail
    assert event_id == ""


def test_telegram_strategy_restart_paths_use_baseline_service_but_infra_does_not():
    source = (RELAY_DIR / "bot_handler.py").read_text(encoding="utf-8")
    assert source.count("_q.restart_strategy_with_baseline") >= 2
    assert "_q.container_action_exact, container_id, resolved, \"restart\"" in source
    assert "_q.container_action_exact, container_id, container_name, \"restart\"" in source


def test_manager_strategy_restart_writes_event_and_non_strategy_restart_does_not(monkeypatch):
    from nui.manager import manager as mgr
    from nui.manager import recovery_ops

    docker_calls: list[tuple] = []
    sql: list[tuple[str, tuple]] = []
    commits: list[str] = []

    class Cursor:
        def __init__(self, row=None):
            self._row = row

        def fetchone(self):
            return self._row

    class DB:
        def execute(self, statement, params=()):
            sql.append((statement, params))
            if "FROM strategies" in statement:
                return Cursor(("strategy_1",))
            if "strategy_terminal_kill_latch" in statement:
                return Cursor({"state": "NOT_KILLED", "version": 2})
            if "UPDATE strategy_restart_drawdown_events" in statement:
                return Cursor((params[-1],))
            return Cursor()

    @contextmanager
    def fake_db():
        yield DB()
        commits.append("commit")

    monkeypatch.setattr(mgr, "get_db", fake_db)
    monkeypatch.setattr(
        mgr,
        "_docker_request",
        lambda method, path, timeout=0: docker_calls.append((method, path, timeout)) or (204, b""),
    )
    monkeypatch.setattr(recovery_ops, "inspect_container", lambda _name: {
        "Name": "/strategy-container",
        "Id": "a" * 64,
        "Config": {"Labels": {"nautilus.strategy_id": "strategy_1"}},
        "NetworkSettings": {"Networks": {"nt-v3-nautilus-net": {"IPAddress": "172.30.0.17"}}},
    })

    result = recovery_ops.restart_container_guarded("strategy-container")
    assert result["baseline_state"] == "ACTUATED"
    assert result["restart_event_id"]
    assert len(commits) == 3  # latch precheck, durable PENDING, locked actuation.
    assert any("INSERT INTO strategy_restart_drawdown_events" in statement for statement, _ in sql)
    assert any("SET state = 'ACTUATED'" in statement for statement, _ in sql)

    sql.clear()
    commits.clear()
    monkeypatch.setattr(recovery_ops, "inspect_container", lambda _name: {
        "Name": "/nt-v3-binance-data-updater",
        "Id": "b" * 64,
        "Config": {"Labels": {}},
        "NetworkSettings": {"Networks": {}},
    })
    infra = recovery_ops.restart_container_guarded("nt-v3-binance-data-updater")
    assert "restart_event_id" not in infra
    assert not any("strategy_restart_drawdown_events" in statement for statement, _ in sql)


def test_manager_strategy_restart_requires_exact_postgres_network_address(monkeypatch):
    from nui.manager import manager as mgr
    from nui.manager import recovery_ops

    class Cursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class DB:
        def execute(self, statement, _params=()):
            return Cursor(("strategy_1",) if "FROM strategies" in statement else None)

    @contextmanager
    def fake_db():
        yield DB()

    monkeypatch.setattr(mgr, "get_db", fake_db)

    monkeypatch.setattr(recovery_ops, "inspect_container", lambda _name: {
        "Name": "/strategy-container",
        "Id": "a" * 64,
        "Config": {"Labels": {"nautilus.strategy_id": "strategy_1"}},
        "NetworkSettings": {"Networks": {"strategy-net": {"IPAddress": "172.99.0.2"}}},
    })
    with pytest.raises(RuntimeError, match="PostgreSQL network"):
        recovery_ops.restart_container_guarded("strategy-container")
