"""PF6.2 static/non-live recovery and settlement contract tests."""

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
FIXTURE = REPO / "tests" / "v4" / "fixtures" / "recovery_cases.json"
SPEC = (
    REPO / "docs" / "superpowers" / "specs" / "2026-12-21-v4-pf6-recovery-contract.md"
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
    assert set(payload) == {
        "schema_version",
        "task",
        "status",
        "contract",
        "base_episode",
        "cases",
    }
    assert payload["schema_version"] == "nt-v4-pf6-recovery-cases/v1"
    assert payload["task"] == "V4-PF6.2"
    assert payload["status"] == "offline_adversarial_fixture_only"
    assert "episode_id" in payload["contract"]["required_identity_fields"]
    assert "operation_id" in payload["contract"]["required_identity_fields"]
    assert "episode_operation_binding" in payload["contract"]["required_evidence"]
    assert "flat_or_verified" in payload["contract"]["postcondition_identifiers"]
    return payload


def _pointer_parent(document: object, path: str) -> tuple[object, str]:
    tokens = path.removeprefix("/").split("/") if path.startswith("/") else []
    if not tokens or any(token == "" for token in tokens):
        raise ValueError(f"invalid fixture JSON pointer: {path}")
    current = document
    for token in tokens[:-1]:
        token = token.replace("~1", "/").replace("~0", "~")
        current = current[int(token)] if isinstance(current, list) else current[token]
    final = tokens[-1].replace("~1", "/").replace("~0", "~")
    return current, final


def _apply_fixture_operation(episode: dict, operation: dict) -> None:
    parent, key = _pointer_parent(episode, operation["path"])
    if operation["op"] == "replace":
        if isinstance(parent, list):
            parent[int(key)] = deepcopy(operation["value"])
        else:
            parent[key] = deepcopy(operation["value"])
        return
    raise ValueError(f"unsupported fixture operation: {operation['op']}")


def _episode_for_case(payload: dict, case: dict) -> dict:
    episode = deepcopy(payload["base_episode"])
    for operation in case["operations"]:
        _apply_fixture_operation(episode, operation)
    return episode


def _dispatch_episode(payload: dict) -> dict:
    episode = deepcopy(payload["base_episode"])
    episode["action"] = "exchange_mutation"
    episode["policy"]["scope_approved"] = True
    episode["postconditions"]["required"] = ["flat_or_verified"]
    episode["outcome"]["type"] = "DISPATCH_PENDING"
    return episode


@pytest.mark.parametrize(
    ("case_id", "mutate", "reason"),
    [
        (
            "operation_id_type",
            lambda episode: episode.update(operation_id=7),
            "episode_identity_invalid",
        ),
        (
            "whitespace_episode_id",
            lambda episode: episode.update(episode_id="   "),
            "episode_identity_invalid",
        ),
        (
            "intent_id_type",
            lambda episode: episode["intent"].update(id=7),
            "intent_identity_invalid",
        ),
        (
            "idempotency_key_type",
            lambda episode: episode["idempotency"].update(key=7),
            "idempotency_identity_invalid",
        ),
        (
            "idempotency_state_type",
            lambda episode: episode["idempotency"].update(prior_terminal="true"),
            "idempotency_state_invalid",
        ),
        (
            "intent_operation_binding",
            lambda episode: episode["intent"].update(
                episode_id=episode["episode_id"], operation_id="operation:other"
            ),
            "intent_operation_binding_mismatch",
        ),
        (
            "idempotency_episode_binding",
            lambda episode: episode["idempotency"].update(
                episode_id="episode:other", operation_id=episode["operation_id"]
            ),
            "idempotency_episode_binding_mismatch",
        ),
        (
            "boolean_lease_generation",
            lambda episode: episode["lease"].update(
                generation=True, expected_generation=True
            ),
            "lease_generation_invalid",
        ),
        (
            "lease_owner_binding",
            lambda episode: episode["lease"].update(owner="manager-other"),
            "lease_owner_binding_mismatch",
        ),
        (
            "durable_episode_binding",
            lambda episode: episode["durable"].update(episode_id="episode:other"),
            "durable_episode_binding_mismatch",
        ),
        (
            "restart_operation_binding",
            lambda episode: episode["restart"].update(operation_id="operation:other"),
            "restart_operation_binding_mismatch",
        ),
        (
            "risk_episode_binding",
            lambda episode: episode["risk"].update(episode_id="episode:other"),
            "risk_episode_binding_mismatch",
        ),
        (
            "postconditions_operation_binding",
            lambda episode: episode["postconditions"].update(
                operation_id="operation:other"
            ),
            "postconditions_operation_binding_mismatch",
        ),
        (
            "duplicate_pending_conflict",
            lambda episode: episode["idempotency"].update(prior_terminal=True),
            "idempotency_outcome_mismatch",
        ),
        (
            "duplicate_conflict_uncertain",
            lambda episode: (
                episode["idempotency"].update(duplicate_conflict=True)
                or episode["outcome"].update(type="UNCERTAIN", known=False)
            ),
            "idempotency_conflict",
        ),
        (
            "mutation_reconciled_conflict",
            lambda episode: episode["outcome"].update(type="RECONCILED"),
            "action_outcome_mismatch",
        ),
        (
            "postcondition_type",
            lambda episode: episode["postconditions"].update(required=[None]),
            "postconditions_invalid",
        ),
    ],
)
def test_pf62_adversarial_finding_is_fail_closed(case_id, mutate, reason) -> None:
    episode = _dispatch_episode(_fixture())
    mutate(episode)

    result = recovery_ops.evaluate_recovery_episode(episode)

    assert result["outcome"] == "denied", case_id
    assert result["dispatch_allowed"] is False, case_id
    assert reason in result["reasons"], (case_id, result)


def test_reconcile_only_episode_never_mutates_the_venue() -> None:
    episode = {
        "schema_version": "nt-v4-pf6-recovery/v1",
        "episode_id": "episode:1",
        "operation_id": "operation:1",
        "action": "reconcile_only",
        "account_uid": "BINANCE-FUTURES-S3",
        "account_mode": "HEDGING",
        "strategy_id": "S3",
        "config_identity": "config:s3:v1",
        "source_identity": "source:s3:v1",
        "accounting_epoch": "epoch:1",
        "expected_version": 4,
        "observed_version": 4,
        "lease": {
            "owner": "manager-1",
            "expected_owner": "manager-1",
            "operation_id": "operation:1",
            "generation": 7,
            "expected_generation": 7,
            "state": "HELD",
        },
        "intent": {
            "id": "intent:1",
            "episode_id": "episode:1",
            "operation_id": "operation:1",
            "persisted": True,
            "pre_dispatch": True,
        },
        "durable": {
            "episode_id": "episode:1",
            "operation_id": "operation:1",
            "persisted": True,
            "survives_restart": True,
        },
        "restart": {
            "episode_id": "episode:1",
            "operation_id": "operation:1",
            "recovered": True,
        },
        "idempotency": {
            "key": "idempotency:1",
            "episode_id": "episode:1",
            "operation_id": "operation:1",
            "prior_terminal": False,
            "duplicate_conflict": False,
        },
        "retry": {"attempt": 0, "max_attempts": 3},
        "policy": {
            "allowed": True,
            "scope": "account:BINANCE-FUTURES-S3",
            "identity": {
                "account_uid": "BINANCE-FUTURES-S3",
                "account_mode": "HEDGING",
                "strategy_id": "S3",
                "config_identity": "config:s3:v1",
                "source_identity": "source:s3:v1",
                "accounting_epoch": "epoch:1",
            },
        },
        "risk": {
            "episode_id": "episode:1",
            "operation_id": "operation:1",
            "allowed": True,
        },
        "postconditions": {
            "episode_id": "episode:1",
            "operation_id": "operation:1",
            "required": [],
            "satisfied": True,
        },
        "outcome": {"type": "RECONCILED", "known": True},
    }

    assert hasattr(recovery_ops, "evaluate_recovery_episode")
    result = recovery_ops.evaluate_recovery_episode(episode)

    assert result["outcome"] == "reconcile_only"
    assert result["venue_mutation"] is False
    assert result["dispatch_allowed"] is False


def test_nonterminal_episode_at_retry_limit_is_denied() -> None:
    episode = {
        "schema_version": "nt-v4-pf6-recovery/v1",
        "episode_id": "episode:retry-limit",
        "operation_id": "operation:retry-limit",
        "action": "exchange_mutation",
        "account_uid": "BINANCE-FUTURES-S3",
        "account_mode": "HEDGING",
        "strategy_id": "S3",
        "config_identity": "config:s3:v1",
        "source_identity": "source:s3:v1",
        "accounting_epoch": "epoch:1",
        "expected_version": 4,
        "observed_version": 4,
        "lease": {
            "owner": "manager-1",
            "expected_owner": "manager-1",
            "operation_id": "operation:retry-limit",
            "generation": 7,
            "expected_generation": 7,
            "state": "HELD",
        },
        "intent": {
            "id": "intent:retry-limit",
            "episode_id": "episode:retry-limit",
            "operation_id": "operation:retry-limit",
            "persisted": True,
            "pre_dispatch": True,
        },
        "durable": {
            "episode_id": "episode:retry-limit",
            "operation_id": "operation:retry-limit",
            "persisted": True,
            "survives_restart": True,
        },
        "restart": {
            "episode_id": "episode:retry-limit",
            "operation_id": "operation:retry-limit",
            "recovered": True,
        },
        "idempotency": {
            "key": "idempotency:retry-limit",
            "episode_id": "episode:retry-limit",
            "operation_id": "operation:retry-limit",
            "prior_terminal": False,
            "duplicate_conflict": False,
        },
        "retry": {"attempt": 3, "max_attempts": 3},
        "policy": {
            "allowed": True,
            "scope": "account:BINANCE-FUTURES-S3",
            "scope_approved": True,
            "identity": {
                "account_uid": "BINANCE-FUTURES-S3",
                "account_mode": "HEDGING",
                "strategy_id": "S3",
                "config_identity": "config:s3:v1",
                "source_identity": "source:s3:v1",
                "accounting_epoch": "epoch:1",
            },
        },
        "risk": {
            "episode_id": "episode:retry-limit",
            "operation_id": "operation:retry-limit",
            "allowed": True,
        },
        "postconditions": {
            "episode_id": "episode:retry-limit",
            "operation_id": "operation:retry-limit",
            "required": ["flat_or_verified"],
            "satisfied": True,
        },
        "outcome": {"type": "DISPATCH_PENDING", "known": True},
    }

    result = recovery_ops.evaluate_recovery_episode(episode)

    assert result["outcome"] == "denied"
    assert "retry_budget_exhausted" in result["reasons"]
    assert result["dispatch_allowed"] is False


def test_pf62_fixture_cases_are_machine_readable_and_fail_closed() -> None:
    payload = _fixture()
    expected_ids = {
        "schema_version_mismatch",
        "episode_identity_missing",
        "operation_id_type",
        "whitespace_episode_id",
        "intent_id_type",
        "idempotency_key_type",
        "idempotency_state_type",
        "intent_operation_binding",
        "idempotency_episode_binding",
        "boolean_lease_generation",
        "lease_owner_binding",
        "durable_episode_binding",
        "restart_operation_binding",
        "risk_episode_binding",
        "postconditions_operation_binding",
        "reconcile_only_no_mutation",
        "pre_dispatch_intent_missing",
        "restart_durability_missing",
        "restart_reconciliation_missing",
        "stale_expected_version",
        "stale_lease_generation",
        "duplicate_terminal_is_no_op",
        "duplicate_pending_conflict",
        "duplicate_conflict_uncertain",
        "duplicate_conflict_is_denied",
        "uncertain_outcome_stays_uncertain",
        "retry_budget_exhausted",
        "mutation_requires_explicit_scope",
        "mutation_requires_postconditions",
        "mutation_postconditions_incomplete",
        "mutation_reconciled_conflict",
        "postcondition_type",
        "policy_identity_mismatch",
        "policy_denied",
        "risk_denied",
        "scoped_mutation_is_only_dispatch_eligible",
        "terminal_success_is_typed",
        "terminal_failure_is_typed",
    }
    cases = {case["id"]: case for case in payload["cases"]}
    assert set(cases) == expected_ids

    for case in payload["cases"]:
        result = recovery_ops.evaluate_recovery_episode(
            _episode_for_case(payload, case)
        )
        expected = case["expected"]
        assert result["outcome"] == expected["outcome"], case["id"]
        assert result["venue_mutation"] is False, case["id"]
        for reason in expected.get("reasons", []):
            assert reason in result["reasons"], (case["id"], result)
        for key, value in expected.get("equals", {}).items():
            assert result[key] == value, (case["id"], key, result)


def test_pf62_contract_spec_is_machine_readable_and_non_live() -> None:
    text = SPEC.read_text(encoding="utf-8")
    marker = (
        "<!-- NT_V4_PF62_RECOVERY_CONTRACT_V1_BEGIN -->"
        r"\s*```json\s*(.*?)\s*```\s*"
        "<!-- NT_V4_PF62_RECOVERY_CONTRACT_V1_END -->"
    )
    matches = re.findall(marker, text, re.DOTALL)
    assert len(matches) == 1
    contract = _strict_json_loads(matches[0])
    assert contract["schema_version"] == "nt-v4-pf6-recovery-contract/v1"
    assert contract["task"] == "V4-PF6.2"
    assert contract["runtime_effect"] is False
    assert contract["venue_mutation"] is False
    assert "episode_operation_binding" in contract["required_evidence"]
    assert "pre_dispatch_intent" in contract["required_evidence"]
    assert "uncertain" in contract["outcomes"]
    assert (
        "flat_or_verified"
        in contract["episode_requirements"]["postcondition_identifiers"]
    )


def test_pf62_binding_failure_is_not_restart_safe() -> None:
    episode = _dispatch_episode(_fixture())
    episode["durable"]["episode_id"] = "episode:other"

    result = recovery_ops.evaluate_recovery_episode(episode)

    assert result["outcome"] == "denied"
    assert result["restart_safe"] is False


def test_pf62_evaluator_has_no_io_dispatch_or_mutating_helper_calls() -> None:
    tree = ast.parse(inspect.getsource(recovery_ops.evaluate_recovery_episode))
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
            "connect",
            "execute",
            "dispatch",
            "cancel",
            "delete",
            "expire",
        }
    )


def test_pf62_fixture_loader_rejects_duplicate_json_keys() -> None:
    with pytest.raises(ValueError, match="duplicate JSON key"):
        _strict_json_loads('{"x": 1, "x": 2}')


def _assert_blocked(episode, reason, outcome="denied"):
    result = recovery_ops.evaluate_recovery_episode(episode)
    assert result["outcome"] == outcome
    assert reason in result["reasons"]
    assert result["dispatch_allowed"] is False
    assert result["venue_mutation"] is False
    assert result["terminal"] is False
    assert result["restart_safe"] is False


@pytest.mark.parametrize("mode", ["UNKNOWN", "hedging", "HEDGE", {}, []])
def test_pf62_matching_policy_cannot_establish_an_unknown_mode(mode):
    episode = _dispatch_episode(_fixture())
    episode["account_mode"] = episode["policy"]["identity"]["account_mode"] = mode
    _assert_blocked(episode, "unsupported_account_mode")


@pytest.mark.parametrize("field", ["strategy_id", "account_uid", "source_identity",
                                   "config_identity", "accounting_epoch"])
@pytest.mark.parametrize("separator", ["\0", "\n", "\u200b"])
def test_pf62_matching_policy_cannot_mask_control_characters(field, separator):
    episode = _dispatch_episode(_fixture())
    value = "a" + separator + "b"
    episode[field] = episode["policy"]["identity"][field] = value
    episode["policy"]["scope"] = "account:" + episode["account_uid"]
    _assert_blocked(episode, "missing_" + field)


@pytest.mark.parametrize("selector", ["action", "outcome"])
@pytest.mark.parametrize("value", [[], {}])
@pytest.mark.parametrize("exhausted", [True, False])
def test_pf62_unhashable_selector_has_typed_denial(selector, value, exhausted):
    episode = _dispatch_episode(_fixture())
    if exhausted:
        episode["retry"]["attempt"] = episode["retry"]["max_attempts"]
    if selector == "action":
        episode["action"] = value
        _assert_blocked(episode, "unsupported_action")
    else:
        episode["outcome"]["type"] = value
        _assert_blocked(episode, "outcome_type_invalid")


@pytest.mark.parametrize("required,satisfied,reason", [
    ([None], True, "postconditions_invalid"),
    (["bogus"], True, "postconditions_invalid"),
    (["flat_or_verified"] * 2, True, "postconditions_invalid"),
    (["fresh_reconciliation"], False, "postconditions_incomplete"),
    (["fresh_reconciliation"], 1, "postconditions_incomplete"),
    ([], False, "postconditions_incomplete"),
    ([], None, "postconditions_incomplete"),
    ([], 1, "postconditions_incomplete"),
])
def test_pf62_reconcile_only_must_prove_declared_conditions(required, satisfied, reason):
    episode = _fixture()["base_episode"]
    episode["postconditions"].update(required=required, satisfied=satisfied)
    _assert_blocked(episode, reason)


@pytest.mark.parametrize("field", ["episode_id", "operation_id"])
def test_pf62_consistently_missing_binding_cannot_establish_restart_safety(field):
    episode = _dispatch_episode(_fixture())
    for record in (episode, *episode.values()):
        if isinstance(record, dict):
            record.pop(field, None)
    _assert_blocked(episode, "episode_identity_missing")


def test_pf62_non_object_has_negative_restart_evidence():
    _assert_blocked(None, "episode_not_object")


@pytest.mark.parametrize("mode", ["HEDGING", "NETTING"])
def test_pf62_only_valid_known_episodes_have_positive_restart_evidence(mode):
    payload = _fixture()
    for case in payload["cases"]:
        episode = _episode_for_case(payload, case)
        if episode["account_mode"] == episode["policy"]["identity"]["account_mode"]:
            episode["account_mode"] = episode["policy"]["identity"]["account_mode"] = mode
        result = recovery_ops.evaluate_recovery_episode(episode)
        expected = case["expected"]["outcome"]
        assert result["outcome"] == expected, case["id"]
        assert result["restart_safe"] is (expected not in {"denied", "uncertain"}), case["id"]
        assert result["dispatch_allowed"] is (expected == "ready_for_scoped_dispatch")
        assert result["venue_mutation"] is False


@pytest.mark.parametrize("required", [[], ["fresh_reconciliation"]])
def test_pf62_reconcile_only_must_prove_declared_conditions_when_flag_omitted(required):
    episode = _fixture()["base_episode"]
    episode["postconditions"].pop("satisfied")
    episode["postconditions"]["required"] = required
    if required:
        _assert_blocked(episode, "postconditions_incomplete")
    else:
        result = recovery_ops.evaluate_recovery_episode(episode)
        assert result["outcome"] == "reconcile_only" and not result["reasons"]
        assert result["restart_safe"] is True and result["observe_only"] is True
        assert result["dispatch_allowed"] is False and result["venue_mutation"] is False


@pytest.mark.parametrize("section", [
    "lease", "intent", "durable", "restart", "idempotency", "retry",
    "policy", "policy.identity", "risk", "postconditions", "outcome",
])
@pytest.mark.parametrize("field", [
    "episode_id", "operation_id", "account_uid", "account_mode", "strategy_id",
    "config_identity", "source_identity", "accounting_epoch",
])
def test_pf62_explicit_record_identity_cannot_cross_episode(section, field):
    episode = _dispatch_episode(_fixture())
    record = episode["policy"]["identity"] if section == "policy.identity" else episode[section]
    record[field] = episode[field]
    control = recovery_ops.evaluate_recovery_episode(episode)
    assert control["dispatch_allowed"] and control["restart_safe"]
    assert not control["venue_mutation"]
    for bad in ("other", None, True):
        record[field] = bad
        result = recovery_ops.evaluate_recovery_episode(episode)
        assert result["outcome"] == "denied" and result["reasons"]
        assert not result["restart_safe"] and not result["dispatch_allowed"]
        assert not result["venue_mutation"] and not result["terminal"]
