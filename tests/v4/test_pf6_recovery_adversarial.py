"""PF6.3 static/non-live adversarial recovery replay contract tests."""

from __future__ import annotations

import ast
from copy import deepcopy
import inspect
import json
from pathlib import Path
import re
import sys
import types

import pytest


try:
    __import__("fastapi")
except ModuleNotFoundError:
    fastapi_stub = types.ModuleType("fastapi")

    class HTTPException(Exception):
        def __init__(self, status_code=None, detail=None):
            self.status_code = status_code
            self.detail = detail
            super().__init__(detail)

    fastapi_stub.HTTPException = HTTPException
    sys.modules["fastapi"] = fastapi_stub

from nui.manager import recovery_ops


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "v4" / "fixtures" / "recovery_adversarial_cases.json"
SPEC = (
    REPO
    / "docs"
    / "superpowers"
    / "specs"
    / "2026-12-21-v4-pf6-recovery-adversarial-contract.md"
)


def _strict_json_loads(text: str):
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(text, object_pairs_hook=reject_duplicate_keys)


def _fixture() -> dict:
    payload = _strict_json_loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(payload) == {"schema_version", "task", "status", "contract", "base_replay", "cases"}
    assert payload["schema_version"] == "nt-v4-pf6-recovery-adversarial-cases/v1"
    assert payload["task"] == "V4-PF6.3"
    assert payload["status"] == "offline_disposable_simulator_only"
    assert payload["contract"]["runtime_effect"] is False
    assert payload["contract"]["venue_mutation"] is False
    assert "unknown_owner" in payload["contract"]["required_invariants"][1]
    return payload


def _replay_for_case(payload: dict, case: dict) -> dict:
    replay = deepcopy(payload["base_replay"])
    replay.update(deepcopy(case.get("replay_overrides", {})))
    replay["events"] = deepcopy(case["events"])
    return replay


def _timeout_after_dispatch_replay() -> dict:
    return {
        "schema_version": "nt-v4-pf6-recovery-replay/v1",
        "account_uid": "BINANCE-FUTURES-S3",
        "account_mode": "HEDGING",
        "strategy_id": "S3",
        "config_identity": "config:s3:v1",
        "source_identity": "source:s3:v1",
        "accounting_epoch": "epoch:1",
        "owner_id": "v4-s3-node",
        "desired_state": "PAUSED",
        "events": [
            {
                "event_id": "event:1",
                "sequence": 1,
                "type": "COMMAND_INTENT",
                "operation_id": "operation:1",
                "command": "CANCEL_OPEN_ORDER",
                "side": "SELL",
                "quantity": "1.000000",
            },
            {
                "event_id": "event:2",
                "sequence": 2,
                "type": "INTENT_PERSISTED",
                "operation_id": "operation:1",
            },
            {
                "event_id": "event:3",
                "sequence": 3,
                "type": "DISPATCH_ATTEMPT",
                "operation_id": "operation:1",
            },
            {
                "event_id": "event:4",
                "sequence": 4,
                "type": "TIMEOUT",
                "operation_id": "operation:1",
            },
            {
                "event_id": "event:5",
                "sequence": 5,
                "type": "PROCESS_RESTART",
                "operation_id": "operation:1",
            },
            {
                "event_id": "event:6",
                "sequence": 6,
                "type": "RECONCILIATION",
                "operation_id": "operation:1",
                "complete": True,
                "owner_state": "KNOWN",
                "command_state": "UNKNOWN",
                "protection_state": "RETAINED",
            },
        ],
    }


def test_timeout_after_dispatch_stops_without_redispatch_or_auto_resume() -> None:
    result = recovery_ops.evaluate_recovery_replay(_timeout_after_dispatch_replay())

    assert result["outcome"] == "STOPPED_UNCERTAIN"
    assert result["redispatch_allowed"] is False
    assert result["auto_resume"] is False
    assert result["venue_mutation"] is False


def test_invalid_desired_state_is_denied_without_a_recovery_decision() -> None:
    replay = _timeout_after_dispatch_replay()
    replay["desired_state"] = "CORRUPT"

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "DENIED"
    assert result["redispatch_allowed"] is False
    assert result["auto_resume"] is False
    assert result["venue_mutation"] is False


def test_incomplete_reconciliation_stays_stopped_and_not_converged() -> None:
    replay = _timeout_after_dispatch_replay()
    replay["events"] = [
        event
        for event in deepcopy(replay["events"][:3])
        if event["type"] != "TIMEOUT"
    ]
    replay["events"].extend(
        [
            {
                "event_id": "event:4",
                "sequence": 4,
                "type": "VENUE_ACK",
                "operation_id": "operation:1",
            },
            {
                "event_id": "event:5",
                "sequence": 5,
                "type": "RECONCILIATION",
                "operation_id": "operation:1",
                "complete": False,
                "owner_state": "KNOWN",
                "command_state": "OPEN",
                "protection_state": "RETAINED",
            },
        ]
    )

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "STOPPED_RECONCILE_REQUIRED"
    assert result["converged"] is False
    assert result["uncertain"] is True
    assert result["readiness"] == "STOPPED"
    assert result["auto_resume"] is False


def test_reconciled_timeout_converges_but_remains_stopped() -> None:
    replay = _timeout_after_dispatch_replay()
    replay["events"][-1]["command_state"] = "CANCELED"

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "CONVERGED_STOPPED"
    assert result["converged"] is True
    assert result["readiness"] == "STOPPED"
    assert result["auto_resume"] is False
    assert result["redispatch_allowed"] is False


def test_events_after_reconciliation_require_a_fresh_reconciliation() -> None:
    replay = _timeout_after_dispatch_replay()
    replay["events"][-1]["command_state"] = "CANCELED"
    replay["events"].append(
        {
            "event_id": "event:7",
            "sequence": 7,
            "type": "DISCONNECT",
            "operation_id": "operation:1",
        }
    )

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "STOPPED_RECONCILE_REQUIRED"
    assert result["converged"] is False
    assert result["uncertain"] is True
    assert result["readiness"] == "STOPPED"
    assert result["auto_resume"] is False


def test_static_replay_never_authorizes_automatic_cancellation() -> None:
    payload = _fixture()

    for case in payload["cases"]:
        result = recovery_ops.evaluate_recovery_replay(
            _replay_for_case(payload, case)
        )
        assert result["auto_cancel_allowed"] is False, case["id"]


def test_reconciliation_event_must_bind_to_the_operation() -> None:
    replay = _timeout_after_dispatch_replay()
    replay["events"][-1].pop("operation_id")

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "DENIED"
    assert "event_operation_identity_invalid" in result["reasons"]
    assert result["redispatch_allowed"] is False


def test_readiness_can_change_only_after_explicit_operator_resume() -> None:
    replay = _timeout_after_dispatch_replay()
    replay["desired_state"] = "RUNNING"
    replay["events"][-1]["command_state"] = "CANCELED"
    replay["events"].append(
        {
            "event_id": "event:7",
            "sequence": 7,
            "type": "OPERATOR_RESUME",
            "operation_id": "operation:1",
            "approved": True,
        }
    )

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "CONVERGED_STOPPED"
    assert result["readiness"] == "READY"
    assert result["auto_resume"] is False
    assert result["venue_mutation"] is False


def test_reconciliation_state_vocabulary_is_fail_closed() -> None:
    replay = _timeout_after_dispatch_replay()
    replay["events"][-1]["command_state"] = "NOT_A_STATE"

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "DENIED"
    assert "reconciliation_state_invalid" in result["reasons"]
    assert result["redispatch_allowed"] is False
    assert result["venue_mutation"] is False


def test_pf63_fixture_cases_are_machine_readable_and_fail_closed() -> None:
    payload = _fixture()
    expected_ids = {
        "cut_before_persistence",
        "cut_after_dispatch_before_ack",
        "cut_after_ack_before_persistence",
        "duplicate_delivery",
        "conflicting_duplicate_delivery",
        "out_of_order_delivery",
        "cancel_fill_race",
        "partial_fill_with_protection",
        "partial_fill_without_protection",
        "database_failure",
        "unknown_owner_never_auto_cancels",
        "readiness_requires_operator_resume",
        "explicit_operator_resume",
    }
    cases = {case["id"]: case for case in payload["cases"]}
    assert set(cases) == expected_ids

    for case in payload["cases"]:
        result = recovery_ops.evaluate_recovery_replay(
            _replay_for_case(payload, case)
        )
        expected = case["expected"]
        assert result["outcome"] == expected["outcome"], case["id"]
        assert result["venue_mutation"] is False, case["id"]
        assert result["runtime_effect"] is False, case["id"]
        for reason in expected.get("reasons", []):
            assert reason in result["reasons"], (case["id"], result)
        for key, value in expected.get("equals", {}).items():
            assert result[key] == value, (case["id"], key, result)


def test_pf63_spec_is_machine_readable_and_non_live() -> None:
    text = SPEC.read_text(encoding="utf-8")
    marker = (
        "<!-- NT_V4_PF63_RECOVERY_ADVERSARIAL_CONTRACT_V1_BEGIN -->"
        r"\s*```json\s*(.*?)\s*```\s*"
        "<!-- NT_V4_PF63_RECOVERY_ADVERSARIAL_CONTRACT_V1_END -->"
    )
    matches = re.findall(marker, text, re.DOTALL)
    assert len(matches) == 1
    contract = _strict_json_loads(matches[0])
    assert contract["schema_version"] == "nt-v4-pf6-recovery-adversarial-contract/v1"
    assert contract["task"] == "V4-PF6.3"
    assert contract["runtime_effect"] is False
    assert contract["venue_mutation"] is False
    assert "cancel_fill_race" in contract["adversarial_cuts"]
    assert contract["invariants"]["readiness"] == "never auto-resume"


def test_pf63_replay_evaluator_has_no_effectful_calls() -> None:
    tree = ast.parse(inspect.getsource(recovery_ops.evaluate_recovery_replay))
    calls = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            calls.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            calls.add(node.func.attr)
    assert not calls.intersection(
        {
            "open",
            "connect",
            "execute",
            "dispatch",
            "cancel",
            "subprocess",
            "docker_restart",
            "start_operation",
            "_redis_db0",
            "_docker_request",
            "run",
            "delete",
            "expire",
        }
    )


def test_pf63_fixture_loader_rejects_duplicate_json_keys() -> None:
    with pytest.raises(ValueError, match="duplicate JSON key"):
        _strict_json_loads('{"x": 1, "x": 2}')
