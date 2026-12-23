"""PF8.1 static/non-live supervisor lifecycle contract tests."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "nui/sdk/supervisor_onboarding_contract.py"
FIXTURE = REPO / "tests/v4/fixtures/pf8_supervisor_onboarding_cases.json"


def _fixture() -> dict:
    assert FIXTURE.is_file(), f"missing PF8.1 fixture: {FIXTURE}"
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _contract_module():
    assert SOURCE.is_file(), f"missing PF8.1 evaluator: {SOURCE}"
    spec = importlib.util.spec_from_file_location("pf81_supervisor", SOURCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pf81_lifecycle_module_exposes_fail_closed_contract() -> None:
    module = _contract_module()
    assert module.PF81_STATES == (
        "OFFLINE",
        "RUNNING",
        "PAUSED",
        "STOPPED",
        "REDUCING",
        "KILLED",
    )
    assert callable(module.evaluate_supervisor_lifecycle)


def test_pf81_lifecycle_fixture_has_unique_complete_case_ids() -> None:
    cases = _fixture()["lifecycle_cases"]
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids))
    assert len(ids) >= 10
    assert all(set(case) == {"id", "action", "inputs", "expected"} for case in cases)


@pytest.mark.parametrize(
    "case_index",
    range(len(_fixture()["lifecycle_cases"])),
    ids=lambda index: f"fixture-case-{index}",
)
def test_pf81_lifecycle_fixture_cases_are_evaluated_fail_closed(
    case_index: int,
) -> None:
    payload = _fixture()
    case = payload["lifecycle_cases"][case_index]
    module = _contract_module()
    result = module.evaluate_supervisor_lifecycle(case["action"], **case["inputs"])
    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["venue_mutation"] is False
    assert result["entry_admission"] == "DENY"
    assert result["command_id"] == case["inputs"]["command_id"]


def _evaluate(action, **changes):
    case = next(c for c in _fixture()["lifecycle_cases"] if c["action"] == action)
    inputs = dict(case["inputs"], **changes)
    return _contract_module().evaluate_supervisor_lifecycle(action, **inputs)


@pytest.mark.parametrize("stop", ["operator_stop", "risk_stop"])
def test_persistent_stops_block_start(stop):
    assert _evaluate("start", **{stop: True})["reason"] == "PERSISTENT_STOP_ACTIVE"


@pytest.mark.parametrize("action", ["resume", "restart"])
def test_queue_is_never_entry_authority(action):
    for persisted in (False, True):
        result = _evaluate(
            action, persistence_succeeded=persisted, reconciliation_complete=True
        )
        assert result["outcome"] == ("QUEUED" if persisted else "FAILED")
        assert result["entry_admission"] == "DENY"


@pytest.mark.parametrize(
    "action", ["start", "pause", "stop", "resume", "restart", "remove", "force_exit"]
)
def test_receipts_require_command_identity(action):
    assert _evaluate(action, command_id=None)["outcome"] == "DENY"


@pytest.mark.parametrize("action", ["remove", "force_exit"])
@pytest.mark.parametrize(
    "field",
    [
        "open_orders",
        "open_positions",
        "protection_orders",
        "uncertain_commands",
        "native_state_known",
        "reconciliation_complete",
        "persistence_succeeded",
    ],
)
def test_missing_state_is_not_empty(action, field):
    inputs = dict(
        observed_state="STOPPED" if action == "remove" else "REDUCING",
        command_id="cmd",
        persistence_succeeded=True,
        remove_decision="TOMBSTONE",
        force_exit_outcome="VERIFIED",
        native_state_known=True,
        reconciliation_complete=True,
        open_positions=0,
        open_orders=0,
        protection_orders=0,
        uncertain_commands=0,
    )
    evaluate = _contract_module().evaluate_supervisor_lifecycle
    assert evaluate(action, **inputs)["outcome"] == (
        "QUEUED" if action == "remove" else "VERIFIED"
    )
    del inputs[field]
    result = evaluate(action, **inputs)
    assert result["outcome"] in {"DENY", "FAILED"}
    if action == "force_exit":
        assert result["desired_state"] == "REDUCING"
        assert result["exit_and_protection"] == "CONTINUE_MANAGED"


def test_uncertain_commands_preclude_verified_flat():
    result = _evaluate(
        "force_exit",
        uncertain_commands=1,
        native_state_known=True,
        reconciliation_complete=True,
    )
    assert result["desired_state"] == "REDUCING"
    assert result["outcome"] == "DENY"


@pytest.mark.parametrize("fence", [True, False])
@pytest.mark.parametrize("absent", [True, False])
def test_stop_requires_observed_fence_and_process_absence(fence, absent):
    result = _evaluate(
        "stop",
        restart_policy="always",
        restart_fence_verified=fence,
        process_absent=absent,
    )
    assert result["restart_fenced"] is fence
    assert result["stays_stopped"] is (fence and absent)
    assert result["desired_state"] == "STOPPED"


def test_restart_policy_name_alone_does_not_prove_a_fence():
    result = _contract_module().evaluate_supervisor_lifecycle(
        "stop",
        observed_state="RUNNING",
        command_id="cmd",
        persistence_succeeded=True,
        restart_policy="always",
    )
    assert result["restart_fenced"] is result["stays_stopped"] is False


def test_pause_cannot_assume_persistence():
    result = _contract_module().evaluate_supervisor_lifecycle(
        "pause", observed_state="RUNNING", command_id="cmd"
    )
    assert result["outcome"] != "QUEUED"


def test_force_exit_never_resets_a_kill():
    result = _evaluate(
        "force_exit",
        observed_state="KILLED",
        risk_stop=True,
        uncertain_commands=0,
        reconciliation_complete=True,
        native_state_known=True,
    )
    assert result["desired_state"] == "KILLED"


def test_missing_command_id_cannot_replace_killed_with_reducing():
    result = _evaluate("force_exit", observed_state="KILLED", command_id=None)
    assert result["outcome"] == "DENY"
    assert result["desired_state"] == "KILLED"


def test_malformed_exit_stays_reducing():
    result = _evaluate("force_exit", force_exit_outcome={})
    assert result["outcome"] == "DENY"
    assert result["desired_state"] == "REDUCING"


def test_stop_cannot_clear_risk_stop():
    assert _evaluate("stop", risk_stop=True)["desired_state"] == "KILLED"


def test_malformed_observation_retains_valid_command_id():
    result = _evaluate("pause", observed_state=None)
    assert result["outcome"] == "DENY"
    assert result["command_id"] == "cmd-pause-1"


@pytest.mark.parametrize("action", ["start", "resume", "restart"])
@pytest.mark.parametrize("key", ["risk_stop", "operator_stop", "uncertain_commands"])
def test_activation_requires_explicit_clearance(action, key):
    inputs = dict(
        observed_state={"start": "OFFLINE", "resume": "PAUSED", "restart": "STOPPED"}[
            action
        ],
        command_id="cmd",
        persistence_succeeded=True,
        supervisor_owned=True,
        operator_stop=False,
        risk_stop=False,
        uncertain_commands=0,
        reconciliation_complete=True,
        native_state_known=True,
        gates_current=True,
    )
    del inputs[key]
    assert (
        _contract_module().evaluate_supervisor_lifecycle(action, **inputs)["outcome"]
        == "DENY"
    )


def test_pf81_unknown_lifecycle_action_is_denied_without_mutation() -> None:
    module = _contract_module()
    result = module.evaluate_supervisor_lifecycle(
        "unknown", observed_state="RUNNING", command_id="cmd-unknown"
    )
    assert result == {
        "contract": "V4-PF8.1",
        "outcome": "DENY",
        "reason": "UNKNOWN_ACTION",
        "entry_admission": "DENY",
        "venue_mutation": False,
    }
