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


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("fault", ["surrogates", "mixed", "huge", "alias", "nan", "exact"])
def test_redelivery_check_precedes_suppression(first, fault):
    replay = _explicit_resume()
    for event in replay["events"]:
        event["operation_id"] = "operation:\U0001f600"
    approval = replay["events"][-1]
    approval["details"] = {"id": "\U0001f600"}
    duplicate = dict(approval)
    if fault == "surrogates":
        duplicate["operation_id"] = "operation:\ud83d\ude00"
    elif fault == "mixed":
        duplicate["operation_id"] = {"id": "one", 1: "two"}
    elif fault == "huge":
        duplicate["sequence"] = 10**5000
    elif fault == "alias":
        duplicate["details"] = {"id": "\ud83d\ude00"}
    elif fault == "nan":
        duplicate["details"] = {"id": float("nan")}
    replay["events"].insert(6 if first else 7, duplicate)
    result = recovery_ops.evaluate_recovery_replay(replay)
    if fault == "exact":
        assert result["readiness"] == "READY" and result["duplicate_events_suppressed"] == 1
        return
    assert result["duplicate_events_suppressed"] == 0
    assert result["readiness"] == "STOPPED" and result["uncertain"]
    assert not result["protective_orders_retained"] and not result["converged"]
    if fault in {"mixed", "surrogates"}:
        assert "event_operation_identity_invalid" in result["reasons"]
    if fault == "nan":
        assert "event_payload_invalid" in result["reasons"]
    assert not result["runtime_effect"] and not result["venue_mutation"]


def _ack_replay(first, second):
    replay = _explicit_resume()
    for event, data in zip(replay["events"][3:5], (first, second)):
        event.update(type="VENUE_ACK", **data)
    return replay


@pytest.mark.parametrize("field,first,second", [
    ("venue_order_id", "order:a", "order:b"), ("status", "ACCEPTED", "REJECTED"),
    ("ack", {"qty": "2"}, {"qty": "3"}), ("part", 1, True), ("side", "BUY", "SELL"),
    ("client_order_id", "a", "b"), ("position_id", "1", "2"), ("quantity", "1", "1.0"),
    ("ack", {"sequence": 1}, {"sequence": 2}), ("ack", {"event_id": "a"}, {"event_id": "b"}),
])
def test_repeated_ack_conflicts_survive_approval(field, first, second):
    replay = _ack_replay({field: first}, {field: second})
    _assert_replay_stopped(replay, "conflicting_acknowledgement")


def test_repeated_ack_redelivery_does_not_clear_an_intervening_conflict():
    replay = _ack_replay({"status": "ACCEPTED"}, {})
    events = replay["events"]
    events.insert(5, dict(events[3], event_id="ack:again"))
    for sequence, event in enumerate(events, 1):
        event["sequence"] = sequence
    _assert_replay_stopped(replay, "conflicting_acknowledgement")


@pytest.mark.parametrize("fault", ["bad_redelivery", "oversized_sequence", "changed_sequence"])
def test_repeated_ack_invalid_same_id_delivery(fault):
    replay = _ack_replay({"qty": "2"}, {"qty": "2"})
    first = replay["events"][3]
    extra = dict(first)
    if fault == "bad_redelivery":
        extra["qty"] = float("nan")
    elif fault == "oversized_sequence":
        extra["sequence"] = 10**5000
    else:
        extra["sequence"] += 1
    replay["events"].insert(4, extra)
    reason = "acknowledgement_invalid" if fault == "bad_redelivery" else "conflicting_duplicate_event"
    _assert_replay_stopped(replay, reason)


def test_repeated_ack_equal_nested_content_and_exact_event_redelivery():
    replay = _ack_replay({"ack": {"a": [1, True], "b": None}}, {"ack": {"b": None, "a": [1, True]}})
    replay["events"].insert(4, dict(replay["events"][3]))
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["duplicate_events_suppressed"] == 1
    assert result["reasons"] == ["duplicate_acknowledgement_suppressed"]
    assert result["readiness"] == "READY" and result["protective_orders_retained"]
    assert not result["runtime_effect"] and not result["venue_mutation"]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), {1: "bad"}, ("qty",), {1, 2}])
def test_repeated_ack_rejects_non_json_payload_even_with_same_event_id(value):
    replay = _ack_replay({"ack": value}, {"ack": value})
    replay["events"].insert(4, dict(replay["events"][3]))
    _assert_replay_stopped(replay, "acknowledgement_invalid")


def _explicit_resume():
    replay = _timeout_after_dispatch_replay()
    replay["desired_state"] = "RUNNING"
    replay["events"][-1]["command_state"] = "FILLED"
    replay["events"].append({
        "event_id": "event:7", "sequence": 7, "operation_id": "operation:1",
        "type": "OPERATOR_RESUME", "approved": True,
    })
    return replay


@pytest.mark.parametrize("changes", [
    {"protection_state": "UNKNOWN"},
    {"uncertain_commands": 1}, {"uncertain_commands": "false"}, {"uncertain_commands": None},
    {"uncertain_commands": []}, {"uncertain_commands": 0},
])
def test_approval_cannot_resolve_ambiguous_reconciliation(changes):
    replay = _explicit_resume()
    replay["events"][-2].update(changes)
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["readiness"] == "STOPPED"
    assert result["uncertain"] and not result["converged"]


def test_approval_before_reconciliation_is_not_a_future_resume():
    replay = _explicit_resume()
    events = replay["events"]
    events[-2], events[-1] = events[-1], events[-2]
    events[-2]["sequence"], events[-1]["sequence"] = 6, 7
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["converged"] and result["readiness"] == "STOPPED"


def test_new_reconciliation_after_restart_requires_another_approval():
    replay = _explicit_resume()
    events = replay["events"]
    assert recovery_ops.evaluate_recovery_replay(replay)["readiness"] == "READY"
    events.extend([
        dict(events[4], sequence=8, event_id="event:8"),
        dict(events[5], sequence=9, event_id="event:9"),
    ])
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["converged"] and result["readiness"] == "STOPPED"
    events.append(dict(events[6], sequence=10, event_id="event:10"))
    assert recovery_ops.evaluate_recovery_replay(replay)["readiness"] == "READY"


@pytest.mark.parametrize("bad", [
    {"protection_state": []}, {"owner_state": {}}, {"command_state": []},
    {"complete": 1}, {"uncertain_commands": {}},
])
def test_malformed_reconciliation_cannot_resume(bad):
    replay = _explicit_resume()
    replay["events"][-2].update(bad)
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["readiness"] == "STOPPED" and result["outcome"] == "DENIED"


@pytest.mark.parametrize("state", ["UNKNOWN", "NOT_REQUIRED"])
def test_partial_position_cannot_reuse_previous_protection(state):
    replay = _explicit_resume()
    events = replay["events"]
    events[5:5] = [
        dict(events[4], event_id="fill", type="FILL", fill_state="PARTIAL"),
        dict(events[4], event_id="stop", type="PROTECTION_OBSERVED",
             required=True, protection_state="RETAINED"),
    ]
    events[-2]["protection_state"] = state
    for seq, event in enumerate(events, 1):
        event["sequence"] = seq
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["readiness"] == "STOPPED" and not result["converged"]
    assert not result["protective_orders_retained"]


@pytest.mark.parametrize("change", [
    {"type": "OWNER_OBSERVED", "owner_state": "OTHER", "owner_id": "v4-s3-node"},
    {"type": "PROTECTION_OBSERVED", "required": "true", "protection_state": "RETAINED"},
    {"type": "PROTECTION_OBSERVED", "required": True, "protection_state": "OTHER"},
    {"type": "PROTECTION_OBSERVED", "required": True, "protection_state": "NOT_REQUIRED"},
    {"type": "OPERATOR_RESUME", "approved": "true"},
])
def test_reconciliation_cannot_repair_invalid_observation(change):
    replay = _explicit_resume()
    events = replay["events"]
    events.insert(5, dict(events[4], **change, event_id="event:observation"))
    for sequence, event in enumerate(events, 1):
        event["sequence"] = sequence
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["readiness"] == "STOPPED"
    assert result["outcome"] == "DENIED" and result["uncertain"]


def test_unknown_protection_needs_fresh_evidence_and_approval():
    replay = _explicit_resume()
    events = replay["events"]
    events[-2]["protection_state"] = "UNKNOWN"
    events.append(dict(events[5], sequence=8, event_id="event:8", protection_state="RETAINED"))
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["readiness"] == "STOPPED" and result["converged"]
    events.append(dict(events[6], sequence=9, event_id="event:9"))
    assert recovery_ops.evaluate_recovery_replay(replay)["readiness"] == "READY"


def test_recovered_database_requires_new_reconciliation_before_approval():
    replay = _explicit_resume()
    events = replay["events"]
    events.insert(5, dict(events[4], event_id="failed", type="DB_FAILURE"))
    events.insert(7, dict(events[4], event_id="restored", type="DB_RECOVERED"))
    for seq, event in enumerate(events, 1):
        event["sequence"] = seq
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert not result["converged"] and result["readiness"] == "STOPPED"
    events.append(dict(events[6], sequence=10, event_id="event:10"))
    assert recovery_ops.evaluate_recovery_replay(replay)["readiness"] == "STOPPED"
    events.append(dict(events[8], sequence=11, event_id="event:11"))
    assert recovery_ops.evaluate_recovery_replay(replay)["readiness"] == "READY"


def test_incomplete_reconciliation_does_not_attest_retention():
    replay = _explicit_resume()
    events = replay["events"]
    events[-2]["protection_state"] = "UNKNOWN"
    events.append(dict(events[5], sequence=8, event_id="event:8",
                       protection_state="RETAINED", complete=False))
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["uncertain"] and not result["protective_orders_retained"]


@pytest.mark.parametrize("field", ["fill_state", "type", "desired_state"])
@pytest.mark.parametrize("invalid", [[], {}])
def test_invalid_replay_tokens_are_denied(field, invalid):
    replay = _explicit_resume()
    if field == "desired_state":
        replay[field] = invalid
    else:
        replay["events"][4].update(type="FILL")
        replay["events"][4][field] = invalid
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["outcome"] == "DENIED" and result["readiness"] == "STOPPED"


@pytest.mark.parametrize("required", [True, "true"])
def test_observation_alone_cannot_clear_unknown_protection(required):
    replay = _explicit_resume()
    events = replay["events"]
    events[5]["protection_state"] = "UNKNOWN"
    events.insert(6, dict(events[4], type="PROTECTION_OBSERVED", sequence=7,
                          event_id="stop", required=required, protection_state="RETAINED"))
    events[-1]["sequence"] = 8
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert not result["protective_orders_retained"]
    assert result["uncertain"] and result["readiness"] == "STOPPED"


@pytest.mark.parametrize("fault", [
    "wrong_operation", "unknown_first", "retained_first", "gap", "reordered", "malformed",
])
def test_ambiguous_stream_never_attests_retained_protection(fault):
    replay = _explicit_resume()
    events = replay["events"]
    if fault == "wrong_operation":
        events[5]["protection_state"] = "UNKNOWN"
        events.append(dict(events[5], event_id="other", sequence=8,
                           operation_id="operation:2", protection_state="RETAINED"))
    elif fault == "gap":
        del events[4]
    elif fault == "reordered":
        events[3], events[4] = events[4], events[3]
    elif fault == "malformed":
        events.append({})
    else:
        duplicate = dict(events[5], protection_state="UNKNOWN")
        events.insert(5 if fault == "unknown_first" else 6, duplicate)
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["readiness"] == "STOPPED" and result["uncertain"]
    assert not result["protective_orders_retained"]


@pytest.mark.parametrize("partial", [True, False])
@pytest.mark.parametrize("command", ["CANCELED", "OPEN", "FILLED"])
def test_unbound_acknowledgement_cannot_be_resolved_by_later_approval(partial, command):
    replay = _explicit_resume()
    events = replay["events"]
    events[2:5] = [dict(events[2], type="VENUE_ACK")]
    if partial:
        events.insert(3, dict(events[2], type="FILL", event_id="fill", fill_state="PARTIAL"))
    events[-2]["command_state"] = command
    for seq, event in enumerate(events, 1):
        event["sequence"] = seq
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert "ack_without_dispatch" in result["reasons"]
    assert result["readiness"] == "STOPPED" and not result["converged"]
    assert result["uncertain"] and not result["protective_orders_retained"]


_REPLAY_CONTEXT = (
    "account_uid", "account_mode", "strategy_id", "config_identity",
    "source_identity", "accounting_epoch", "owner_id",
)


def _assert_replay_stopped(replay, reason):
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["readiness"] == "STOPPED" and result["uncertain"] is True
    assert reason in result["reasons"]
    for key in (
        "converged", "protective_orders_retained", "auto_resume", "redispatch_allowed",
        "auto_cancel_allowed", "venue_mutation", "runtime_effect",
    ):
        assert result[key] is False, key


@pytest.mark.parametrize("index", [0, 2, -2, -1])
@pytest.mark.parametrize("field", _REPLAY_CONTEXT)
def test_replay_context_conflicting_explicit_identity(index, field):
    replay = _explicit_resume()
    replay["events"][index][field] = "NETTING" if field == "account_mode" else "other"
    _assert_replay_stopped(replay, "event_context_mismatch")


@pytest.mark.parametrize("field", _REPLAY_CONTEXT)
def test_replay_context_no_embedded_separator(field):
    replay = _explicit_resume()
    replay[field] = "abc\0def"
    _assert_replay_stopped(replay, "missing_" + field)


@pytest.mark.parametrize("mode", ["UNKNOWN", "hedging", [], {}])
def test_replay_context_unsupported_mode(mode):
    replay = _explicit_resume()
    replay["account_mode"] = mode
    _assert_replay_stopped(replay, "unsupported_account_mode")


@pytest.mark.parametrize("mode", ["NETTING", "HEDGING"])
def test_replay_context_exact_repetitions_retain_valid_resume(mode):
    replay = _explicit_resume()
    replay["account_mode"] = mode
    expected = recovery_ops.evaluate_recovery_replay(replay)
    assert expected["readiness"] == "READY"
    for event in replay["events"]:
        event.update({name: replay[name] for name in _REPLAY_CONTEXT})
    assert recovery_ops.evaluate_recovery_replay(replay) == expected


def test_replay_context_missing_prefix_does_not_authorize_resume():
    replay = _explicit_resume()
    replay["events"] = replay["events"][-2:]
    _assert_replay_stopped(replay, "event_sequence_gap")


def test_replay_context_check_sparse_sequence_without_expanding_gaps(monkeypatch):
    replay = _explicit_resume()
    replay["events"][-1]["sequence"] = 1_000_000

    def bounded_range(*args):
        values = range(*args)
        assert len(values) <= len(replay["events"])
        return values

    monkeypatch.setattr(recovery_ops, "range", bounded_range, raising=False)
    _assert_replay_stopped(replay, "event_sequence_gap")


@pytest.mark.parametrize("index", [5, 6])
@pytest.mark.parametrize("binding", ["different", "omitted", "same", "before_other", None, True])
def test_replay_context_database_event_operation_identity(index, binding):
    replay = _explicit_resume()
    events = replay["events"]
    for i, kind in enumerate(("DB_FAILURE", "DB_RECOVERED"), 5):
        events.insert(i, {"type": kind, "event_id": kind, "operation_id": "operation:1"})
    if binding == "omitted":
        del events[index]["operation_id"]
    elif binding == "before_other":
        events[index]["operation_id"] = "operation:2"
        events[:] = events[5:7] + events[:5] + events[7:]
    elif binding != "same":
        events[index]["operation_id"] = binding
    for seq, event in enumerate(events, 1):
        event["sequence"] = seq
    if binding in ("omitted", "same"):
        assert recovery_ops.evaluate_recovery_replay(replay)["readiness"] == "READY"
    else:
        reason = "event_operation_binding_mismatch" if isinstance(binding, str) else "event_operation_identity_invalid"
        _assert_replay_stopped(replay, reason)


@pytest.mark.parametrize("identified", [True, False])
def test_replay_context_known_owner_observation_needs_explicit_identity(identified):
    replay = _explicit_resume()
    events = replay["events"]
    row = {"event_id": "owner", "type": "OWNER_OBSERVED", "operation_id": "operation:1",
           "owner_state": "KNOWN"}
    if identified:
        row["owner_id"] = replay["owner_id"]
    events.insert(5, row)
    for seq, event in enumerate(events, 1):
        event["sequence"] = seq
    if identified:
        assert recovery_ops.evaluate_recovery_replay(replay)["readiness"] == "READY"
    else:
        _assert_replay_stopped(replay, "unknown_owner")


def _dispatch_history(prefix):
    replay = _explicit_resume()
    events = replay["events"]
    replay["events"] = [
        dict(events[index], sequence=i, event_id=f"observation:{i}")
        for i, index in enumerate((*prefix, 3, 4, 5, 6), 1)
    ]
    return replay


@pytest.mark.parametrize("history,reason", [
    ((1,), "persistence_without_intent"),
    ((1, 2), "persistence_without_intent"),
    ((1, 0, 2), "persistence_without_intent"),
    ((1, 2, 0), "persistence_without_intent"),
    ((1, 0, 1, 2), "persistence_without_intent"),
    ((0, 2, 1), "dispatch_before_persistence"),
    ((0, 1, 2, 2), "multiple_dispatch_attempts"),
    ((0, 1, 2, 0, 1, 2), "multiple_dispatch_attempts"),
])
def test_dispatch_history_requires_prior_intent_and_one_attempt(history, reason):
    replay = _dispatch_history(history)
    _assert_replay_stopped(replay, reason)
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["observed_dispatch_attempts"] == history.count(2)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_dispatch_history_identical_redelivery_is_not_a_new_attempt(index):
    replay = _dispatch_history((0, 1, 2))
    replay["events"].append(deepcopy(replay["events"][index]))
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["readiness"] == "READY" and result["converged"]
    assert result["duplicate_events_suppressed"] == 1
    assert result["observed_dispatch_attempts"] == 1
    assert not result["venue_mutation"] and not result["redispatch_allowed"]


@pytest.mark.parametrize("history", [
    (0, 1, 0), (0, 1, 0, 1, 2), (0, 1, 2, 0), (0, 1, 2, 1),
])
def test_dispatch_history_cannot_regress_command_phase(history):
    _assert_replay_stopped(_dispatch_history(history), "command_phase_regressed")


@pytest.mark.parametrize("history", [(0, 0, 1, 2), (0, 1, 1, 2), (0, 0, 1, 1, 2)])
def test_dispatch_history_same_phase_repeat_is_not_a_new_dispatch(history):
    result = recovery_ops.evaluate_recovery_replay(_dispatch_history(history))
    assert result["readiness"] == "READY" and result["converged"]
    assert result["observed_dispatch_attempts"] == 1
    assert not result["venue_mutation"] and not result["redispatch_allowed"]


@pytest.mark.parametrize("prior", ["TIMEOUT", "VENUE_ACK", "PROCESS_RESTART"])
def test_dispatch_history_distinct_retry_is_not_proven_suppressed(prior):
    replay = _dispatch_history((0, 1, 2, 3, 2))
    replay["events"][3]["type"] = prior
    _assert_replay_stopped(replay, "multiple_dispatch_attempts")
    result = recovery_ops.evaluate_recovery_replay(replay)
    assert result["observed_dispatch_attempts"] == 2
    assert not result["duplicate_dispatch_suppressed"]


@pytest.mark.parametrize("cancel", ["CANCEL_ACK", "CANCEL_REQUEST"])
@pytest.mark.parametrize("fill", ["FULL", "PARTIAL"])
@pytest.mark.parametrize("cancel_first", [True, False])
def test_cancel_fill_order_requires_reconciliation_even_with_approval(cancel, fill, cancel_first):
    replay = _explicit_resume()
    observation, approval = replay["events"][-2:]
    observation.update(command_state="CANCELED", protection_state="RETAINED")
    pair = [{"type": cancel}, {"type": "FILL", "fill_state": fill}]
    if not cancel_first:
        pair.reverse()
    replay["events"] = [
        dict(event, sequence=i, event_id=f"event:{i}", operation_id="operation:1")
        for i, event in enumerate([*pair, observation, approval], 1)
    ]

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "STOPPED_RECONCILE_REQUIRED"
    assert "cancel_fill_race" in result["reasons"]
    assert result["readiness"] == "STOPPED" and result["uncertain"]
    assert not result["converged"] and result["protective_orders_retained"]
    assert result["protection_required"] is (fill == "PARTIAL")
    assert not result["redispatch_allowed"] and not result["auto_cancel_allowed"]
    assert not result["auto_resume"] and not result["venue_mutation"]
    assert result["runtime_effect"] is False


@pytest.mark.parametrize("first", ["FULL", "PARTIAL", "CANCEL_REQUEST", "CANCEL_ACK",
                                   "FILLED", "CANCELED"])
@pytest.mark.parametrize("latest", ["FILLED", "CANCELED", "OPEN"])
def test_cancel_fill_reconciliation_evidence_survives_newer_cut(first, latest):
    replay = _explicit_resume()
    observed, approval = replay["events"][-2:]
    if first in ("FULL", "PARTIAL"):
        prior = dict(type="FILL", fill_state=first)
    elif first in ("FILLED", "CANCELED"):
        prior = dict(observed, command_state=first)
    else:
        prior = dict(type=first)
    opposite = "CANCELED" if first in ("FULL", "PARTIAL", "FILLED") else "FILLED"
    events = [prior, dict(observed, command_state=opposite)]
    if latest != opposite:
        events.append(dict(observed, command_state=latest))
    replay["events"] = [
        dict(event, operation_id="operation:1", sequence=i, event_id=f"e:{i}")
        for i, event in enumerate([*events, approval], 1)
    ]

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["outcome"] == "STOPPED_RECONCILE_REQUIRED"
    explicit = first in ("CANCEL_ACK", "CANCEL_REQUEST")
    assert ("cancel_fill_race" in result["reasons"]) is explicit
    assert ("cancel_fill_goal_unverified" in result["reasons"]) is (
        not explicit or latest == "CANCELED"
    )
    assert result["readiness"] == "STOPPED" and result["uncertain"]
    assert not result["converged"] and result["protective_orders_retained"]
    assert result["protection_required"] is (first == "PARTIAL")
    assert not result["redispatch_allowed"] and not result["auto_cancel_allowed"]
    assert not result["auto_resume"] and not result["venue_mutation"]
    assert result["runtime_effect"] is False


@pytest.mark.parametrize("state", ["FILLED", "CANCELED"])
def test_cancel_fill_matching_reconciliations_do_not_invent_a_race(state):
    replay = _explicit_resume()
    observed, approval = replay["events"][-2:]
    observed["command_state"] = state
    replay["events"].insert(-1, dict(observed, event_id="confirmed", sequence=7))
    approval["sequence"] = 8

    result = recovery_ops.evaluate_recovery_replay(replay)

    assert result["converged"] and result["readiness"] == "READY"
    assert not result["reasons"] and not result["runtime_effect"]
    assert not result["auto_resume"] and not result["venue_mutation"]
