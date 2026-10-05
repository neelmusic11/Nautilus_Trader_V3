"""Trusted auto-remediation restart-baseline orchestration."""
from __future__ import annotations

import importlib
import sys
import types
from contextlib import contextmanager
from enum import Enum
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


class TerminalKilledState(str, Enum):
    KILLED = "KILLED"
    NOT_KILLED = "NOT_KILLED"
    UNKNOWN = "UNKNOWN"


def _load_auto(monkeypatch, *, mapping, state=TerminalKilledState.NOT_KILLED,
               docker=(True, "ok"), transition_error: Exception | None = None):
    calls: list[tuple] = []
    connection = object()

    @contextmanager
    def transaction():
        calls.append(("tx_enter", connection))
        yield connection
        calls.append(("tx_commit", connection))

    queries = types.ModuleType("queries")
    queries.resolve_container_info = lambda target: (
        calls.append(("resolve", target)) or mapping
    )
    queries.trusted_pg_transaction = transaction
    queries.restart_container_exact = lambda cid, sid, **kwargs: (
        calls.append(("docker", cid, sid, kwargs)) or docker
    )

    daemon = types.ModuleType("kill_switch_daemon")
    daemon.TerminalKilledState = TerminalKilledState
    daemon.get_terminal_killed_state = lambda sid: (
        calls.append(("latch", sid)) or state
    )

    event = types.SimpleNamespace(id="00000000-0000-0000-0000-000000000057")
    baselines = types.ModuleType("restart_baselines")
    baselines.create_pending_restart = lambda **kwargs: (
        calls.append(("pending", kwargs)) or event
    )

    def mark_actuated(conn, event_id):
        calls.append(("actuated", conn, event_id))
        if transition_error:
            raise transition_error
        return event

    baselines.mark_actuated = mark_actuated
    baselines.mark_failed = lambda conn, event_id, reason: (
        calls.append(("failed", conn, event_id, reason)) or event
    )

    monkeypatch.setitem(sys.modules, "queries", queries)
    monkeypatch.setitem(sys.modules, "kill_switch_daemon", daemon)
    monkeypatch.setitem(sys.modules, "restart_baselines", baselines)
    sys.modules.pop("auto_remediation", None)
    return importlib.import_module("auto_remediation"), calls


def _mapping(**overrides):
    value = {
        "name": "strategy-container",
        "id": "a" * 64,
        "strategy_id": "strategy_1",
        "is_strategy": True,
        "postgres_client_addr": "172.30.0.17",
    }
    value.update(overrides)
    return value


def test_success_persists_pending_then_actuated_inside_locked_restart_transaction(monkeypatch):
    auto, calls = _load_auto(monkeypatch, mapping=_mapping())
    messages: list[str] = []

    assert auto._do_restart("strategy-container", messages.append) is True

    pending = next(call for call in calls if call[0] == "pending")[1]
    assert pending["strategy_id"] == "strategy_1"
    assert pending["container_id"] == "a" * 64
    assert pending["expected_client_addr"] == "172.30.0.17"
    assert pending["source"] == "auto_remediation"
    assert pending["correlation_id"]
    docker_index = next(i for i, call in enumerate(calls) if call[0] == "docker")
    actuated_index = next(i for i, call in enumerate(calls) if call[0] == "actuated")
    commit_index = next(i for i, call in enumerate(calls) if call[0] == "tx_commit")
    assert docker_index < actuated_index < commit_index
    docker_call = calls[docker_index]
    assert docker_call[3]["connection"] is calls[actuated_index][1]
    assert docker_call[3]["expected_client_addr"] == "172.30.0.17"
    assert any("00000000-0000-0000-0000-000000000057" in message for message in messages)
    assert any("waiting for first healthy equity snapshot" in message.lower() for message in messages)


@pytest.mark.parametrize(
    "mapping,state",
    [
        (None, TerminalKilledState.NOT_KILLED),
        (_mapping(strategy_id=""), TerminalKilledState.NOT_KILLED),
        (_mapping(is_strategy=False), TerminalKilledState.NOT_KILLED),
        (_mapping(postgres_client_addr=""), TerminalKilledState.NOT_KILLED),
        (_mapping(), TerminalKilledState.KILLED),
        (_mapping(), TerminalKilledState.UNKNOWN),
    ],
)
def test_untrusted_targets_never_create_event_or_restart(monkeypatch, mapping, state):
    auto, calls = _load_auto(monkeypatch, mapping=mapping, state=state)
    assert auto._do_restart("strategy-container") is False
    assert not any(call[0] in {"pending", "docker"} for call in calls)


def test_docker_failure_persists_failed_before_transaction_commit(monkeypatch):
    auto, calls = _load_auto(monkeypatch, mapping=_mapping(), docker=(False, "HTTP 500"))
    assert auto._do_restart("strategy-container") is False
    docker_index = next(i for i, call in enumerate(calls) if call[0] == "docker")
    failed_index = next(i for i, call in enumerate(calls) if call[0] == "failed")
    commit_index = next(i for i, call in enumerate(calls) if call[0] == "tx_commit")
    assert docker_index < failed_index < commit_index
    assert "HTTP 500" in calls[failed_index][3]
    assert not any(call[0] == "actuated" for call in calls)


def test_post_restart_transition_failure_is_fail_closed_and_operator_visible(monkeypatch):
    auto, calls = _load_auto(
        monkeypatch,
        mapping=_mapping(),
        transition_error=RuntimeError("database unavailable"),
    )
    messages: list[str] = []
    assert auto._do_restart("strategy-container", messages.append) is False
    assert any(call[0] == "docker" for call in calls)
    assert not any(call[0] == "tx_commit" for call in calls)
    assert any("PENDING" in message and "operator" in message.lower() for message in messages)


def test_kill_switch_rule_remains_notify_only(monkeypatch):
    auto, calls = _load_auto(monkeypatch, mapping=_mapping())
    messages: list[str] = []
    assert auto.evaluate_event(
        "KILL_SWITCH_TRIGGERED", {"container": "strategy-container"}, messages.append
    ) == "notified"
    assert not any(call[0] in {"pending", "docker"} for call in calls)


def test_restart_baseline_service_has_no_docker_dependency():
    source = (RELAY_DIR / "restart_baselines.py").read_text(encoding="utf-8")
    assert "_docker_" not in source
    assert "restart_container" not in source
    assert "strategy_restart_drawdown_events" in source
    assert "state = 'ACTUATED'" in source
    assert "state = 'FAILED'" in source
