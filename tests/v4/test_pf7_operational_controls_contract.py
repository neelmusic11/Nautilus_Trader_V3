"""PF7.2/PF7.3 pure security, health, and alert contract tests."""

from __future__ import annotations

import ast
from collections import UserDict
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import re

import pytest


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "v4" / "fixtures" / "pf7_operational_controls_cases.json"
MODULE = REPO / "nui" / "sdk" / "operational_controls_contract.py"
SPEC = (
    REPO
    / "docs"
    / "superpowers"
    / "specs"
    / "2026-12-22-v4-pf7-security-observability-contract.md"
)
CI_WORKFLOW = REPO / ".github" / "workflows" / "ci.yml"
CONTRACT_MARKER = "V4_PF7_OPERATIONAL_CONTROLS_CONTRACT_V1"


def _fixture() -> dict:
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    payload = json.loads(
        FIXTURE.read_text(encoding="utf-8"),
        object_pairs_hook=reject_duplicate_keys,
    )
    assert payload["schema_version"] == "nt-v4-pf7-operational-controls-cases/v1"
    assert payload["task"] == "V4-PF7.2/PF7.3"
    assert payload["status"] == "offline_fixture_only"
    return payload


def _contract_module():
    assert MODULE.is_file(), f"missing PF7.2/PF7.3 implementation: {MODULE}"
    spec = importlib.util.spec_from_file_location(
        "ntv4_pf7_operational_controls_contract", MODULE
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fixture_covers_security_health_and_alert_families() -> None:
    payload = _fixture()

    assert {case["id"] for case in payload["security_cases"]} >= {
        "allow_scoped_pause",
        "deny_scope_mismatch",
        "deny_client_only_policy",
        "deny_session_proof",
        "allow_two_person_restore",
        "deny_incomplete_two_person",
        "deny_self_approval",
        "deny_arbitrary_container_name",
        "deny_unapproved_proxy_verb",
        "deny_js_token",
        "deny_non_durable_recovery",
    }
    assert {case["id"] for case in payload["health_cases"]} >= {
        "ready_complete_snapshot",
        "deny_incomplete_inventory",
        "deny_probe_state_incomplete",
        "deny_stale_freshness",
        "deny_unknown_operational_state",
        "deny_unsafe_auto_remediation_policy",
    }
    assert {case["id"] for case in payload["alert_cases"]} >= {
        "critical_alert_verified",
        "delivery_failure_blocks_activation",
        "missing_acknowledgement",
        "critical_escalation_failure",
        "unsafe_alert_handler_denied",
    }


@pytest.mark.parametrize(
    "case_id",
    [
        "allow_scoped_pause",
        "deny_scope_mismatch",
        "deny_client_only_policy",
        "deny_session_proof",
        "allow_two_person_restore",
        "deny_incomplete_two_person",
        "deny_self_approval",
        "deny_arbitrary_container_name",
        "deny_unapproved_proxy_verb",
        "deny_js_token",
        "deny_non_durable_recovery",
    ],
)
def test_security_cases_return_truthful_server_side_decisions(case_id: str) -> None:
    contract = _contract_module()
    case = next(item for item in _fixture()["security_cases"] if item["id"] == case_id)

    result = contract.evaluate_authorization(
        case["input"], expected_target=_fixture()["trusted_target"]
    )

    assert result["contract"] == "V4-PF7.2"
    assert result["decision"] == case["expected"]["decision"]
    assert result["reason"] == case["expected"]["reason"]
    assert result["server_side"] is True
    assert result["venue_mutation"] is False
    assert result["auto_remediation"] is False


def test_security_decision_deep_copies_target_and_operation_evidence() -> None:
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["security_cases"]
        if item["id"] == "allow_scoped_pause"
    )
    request = deepcopy(case["input"])

    result = contract.evaluate_authorization(request, expected_target=_fixture()["trusted_target"])
    request["target"]["labels"]["strategy_id"] = "mutated"
    request["operation"]["operation_id"] = "mutated"

    assert result["target"]["labels"]["strategy_id"] == "s1"
    assert result["operation"]["operation_id"] == "op-pause-1"


def test_security_decision_preserves_approval_and_session_evidence() -> None:
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["security_cases"]
        if item["id"] == "allow_two_person_restore"
    )

    result = contract.evaluate_authorization(
        case["input"], expected_target=_fixture()["trusted_target"]
    )

    assert result["approvals"] == case["input"]["approvals"]
    assert result["session"]["httponly"] is True
    assert result["session"]["csrf_valid"] is True


@pytest.mark.parametrize(
    "case_id",
    [
        "ready_complete_snapshot",
        "deny_incomplete_inventory",
        "deny_probe_state_incomplete",
        "deny_stale_freshness",
        "deny_unknown_operational_state",
        "deny_unsafe_auto_remediation_policy",
    ],
)
def test_health_cases_keep_probe_and_readiness_states_distinct(case_id: str) -> None:
    contract = _contract_module()
    case = next(item for item in _fixture()["health_cases"] if item["id"] == case_id)

    result = contract.build_health_snapshot(case["input"], expected_generations={"s1": 7})

    assert result["contract"] == "V4-PF7.3"
    assert result["trading_readiness"] == case["expected"]["trading_readiness"]
    assert result["entry_admission"] == case["expected"]["entry_admission"]
    assert result["reason"] == case["expected"]["reason"]
    assert set(result["probes"]) == {"liveness", "readiness", "trading_readiness"}
    assert result["venue_mutation"] is False
    assert result["auto_remediation"] is False


@pytest.mark.parametrize(
    "case_id",
    [
        "critical_alert_verified",
        "delivery_failure_blocks_activation",
        "missing_acknowledgement",
        "critical_escalation_failure",
        "unsafe_alert_handler_denied",
    ],
)
def test_alert_cases_require_delivery_acknowledgement_and_escalation(
    case_id: str,
) -> None:
    contract = _contract_module()
    case = next(item for item in _fixture()["alert_cases"] if item["id"] == case_id)

    result = contract.build_alert_receipt(case["input"])

    assert result["contract"] == "V4-PF7.3"
    assert result["activation_allowed"] is case["expected"]["activation_allowed"]
    assert result["outcome"] == case["expected"]["outcome"]
    assert result["venue_mutation"] is False
    assert result["auto_remediation"] is False


def test_contract_rejects_malformed_identity_and_missing_health_dimensions() -> None:
    contract = _contract_module()
    security = next(
        item
        for item in _fixture()["security_cases"]
        if item["id"] == "allow_scoped_pause"
    )
    bad_security = deepcopy(security["input"])
    bad_security["target"]["container_id"] = ""

    with pytest.raises(ValueError, match="container_id"):
        contract.evaluate_authorization(bad_security)

    health = next(
        item
        for item in _fixture()["health_cases"]
        if item["id"] == "ready_complete_snapshot"
    )
    bad_health = deepcopy(health["input"])
    del bad_health["freshness"]["accounting"]

    with pytest.raises(ValueError, match="freshness"):
        contract.build_health_snapshot(bad_health)


def test_health_rejects_malformed_remediation_policy_even_when_stale() -> None:
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["health_cases"]
        if item["id"] == "deny_stale_freshness"
    )
    bad_health = deepcopy(case["input"])
    bad_health["no_unsafe_auto_remediation"] = "yes"

    with pytest.raises(ValueError, match="no_unsafe_auto_remediation"):
        contract.build_health_snapshot(bad_health)


def test_health_rejects_malformed_operational_dimensions() -> None:
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["health_cases"]
        if item["id"] == "ready_complete_snapshot"
    )

    bad_health = deepcopy(case["input"])
    bad_health["operations"]["backup"]["age_seconds"] = "unknown"

    with pytest.raises(ValueError, match="operations.backup.age_seconds"):
        contract.build_health_snapshot(bad_health)

    bad_health = deepcopy(case["input"])
    bad_health["operations"]["disk"]["headroom_percent"] = 101

    with pytest.raises(ValueError, match="operations.disk.headroom_percent"):
        contract.build_health_snapshot(bad_health)

    bad_health = deepcopy(case["input"])
    bad_health["operations"]["rate"]["budget_fraction"] = "unknown"

    with pytest.raises(ValueError, match="operations.rate.budget_fraction"):
        contract.build_health_snapshot(bad_health)

    bad_health = deepcopy(case["input"])
    del bad_health["operations"]["authority"]["lease"]

    with pytest.raises(ValueError, match="operations.authority.lease"):
        contract.build_health_snapshot(bad_health)


def test_module_is_pure_and_has_no_runtime_control_side_channel() -> None:
    source = MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden_imports = {
        "asyncpg",
        "boto3",
        "docker",
        "fastapi",
        "httpx",
        "psycopg",
        "redis",
        "requests",
        "sqlalchemy",
        "subprocess",
    }
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & forbidden_imports
    assert "live_trades" not in source
    assert "venue_dispatch" not in source
    assert "auto_resume" not in source


def test_spec_binds_security_observability_controls_and_fixture_families() -> None:
    assert SPEC.is_file(), f"missing PF7.2/PF7.3 specification: {SPEC}"
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {CONTRACT_MARKER} JSON block"
    contract = json.loads(matches[0])

    assert contract["contract"] == "V4-PF7.2/PF7.3"
    assert contract["schema_version"] == "1.0.0"
    assert contract["status"] == "offline_fixture_only"
    assert contract["authority"]["venue_mutation"] is False
    assert contract["authority"]["auto_remediation"] is False
    assert contract["authority"]["runtime_effect"] is False
    assert contract["security"]["server_side_enforcement"] is True
    assert contract["security"]["js_visible_token"] is False
    assert contract["security"]["arbitrary_name_target"] == "DENY"
    assert "deny_self_approval" in contract["security"]["case_ids"]
    assert contract["observability"]["probes"] == [
        "liveness",
        "readiness",
        "trading_readiness",
    ]
    assert contract["observability"]["unknown_is_not_fresh"] is True
    assert contract["observability"]["operational_evidence_typed"] is True
    assert contract["observability"]["delivery_failure_blocks_activation"] is True
    assert set(contract["fixture_case_families"]) == {
        "security_cases",
        "health_cases",
        "alert_cases",
    }


def test_ci_selects_pf7_operational_controls_in_governance_lane() -> None:
    text = CI_WORKFLOW.read_text(encoding="utf-8")

    assert (
        'pf7_operational_controls_test="tests/v4/'
        'test_pf7_operational_controls_contract.py"'
    ) in text
    assert 'if [[ -f "$pf7_operational_controls_test" ]]; then' in text
    assert 'governance_contracts+=("$pf7_operational_controls_test")' in text


def test_alert_contract_rejects_duplicate_delivery_receipts_and_unrequired_critical_escalation() -> (
    None
):
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["alert_cases"]
        if item["id"] == "critical_alert_verified"
    )
    duplicate = deepcopy(case["input"])
    duplicate["delivery_attempts"].append(
        {
            "channel": "declared_primary",
            "result": "delivered",
            "receipt_id": "delivery-1",
        }
    )

    with pytest.raises(ValueError, match="receipt_id"):
        contract.build_alert_receipt(duplicate)

    not_escalated = deepcopy(case["input"])
    not_escalated["escalation"][0]["result"] = "not_required"
    result = contract.build_alert_receipt(not_escalated)

    assert result["activation_allowed"] is False
    assert result["outcome"] == "DENY_ESCALATION_REQUIRED"


@pytest.mark.parametrize("restore", [False, True])
@pytest.mark.parametrize("field,prefix", [("container_id", ""), ("image_digest", "sha256:")])
@pytest.mark.parametrize("last", ["0", "1"])
def test_bound_authorization_requires_nonzero_target_even_when_all_records_agree(
    restore, field, prefix, last
):
    request, trusted = _policy_input(restore=restore)
    value = prefix + "0" * 63 + last
    trusted[field] = request["target"][field] = value
    for row in request["approvals"]:
        row["target"][field] = value
        row["target_key"] = f'{trusted["project_id"]}/{trusted["container_id"]}'
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["venue_mutation"] is False
    assert (result["decision"], result["reason"]) == (
        ("DENY", "DENY_TARGET_MISMATCH") if last == "0" else ("ALLOW", "AUTHORIZED")
    )


def test_bound_authorization_needs_independent_target():
    pause = _fixture()["security_cases"][0]["input"]
    assert pause["action"] == "pause" and pause["target_match"] is True
    result = _contract_module().evaluate_authorization(pause)
    assert result["decision"] == "DENY"


def _policy_input(restore=False):
    payload = _fixture()
    case_id = "allow_two_person_restore" if restore else "allow_scoped_pause"
    case = next(c for c in payload["security_cases"] if c["id"] == case_id)
    return case["input"], payload["trusted_target"]


@pytest.mark.parametrize("field,value", [
    ("name", "unrelated"), ("container_id", "container-123"),
    ("container_id", "A" * 64), ("container_id", "a" * 63),
    ("image_digest", "sha256:platform"), ("image_digest", "sha256:" + "A" * 64),
    ("project_id", "nt-v4/other"), ("labels", {"strategy_id": "s1"}),
    ("labels", {"strategy_id": True, "account_uid": "acct-1"}),
    ("labels", {"strategy_id": "s1", "account_uid": " acct-1"}),
])
def test_bound_authorization_even_matching_targets_must_be_immutable(field, value):
    request, trusted = _policy_input()
    request["target"][field] = value
    trusted[field] = value
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["decision"] == "DENY" and result["reason"] == "DENY_TARGET_MISMATCH"


@pytest.mark.parametrize("field,value", [
    ("container_id", "f" * 64), ("image_digest", "sha256:" + "f" * 64),
    ("project_id", "nt-v3"), ("strategy_id", "s4"), ("account_uid", "acct-2"),
])
def test_bound_authorization_match_flag_is_insufficient(field, value):
    request, trusted = _policy_input()
    where = request["target"]
    if field in where["labels"]:
        where = where["labels"]
    where[field] = value
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["decision"] == "DENY" and result["reason"] == "DENY_TARGET_MISMATCH"


@pytest.mark.parametrize("field,value", [
    ("principal", "viewer"), ("principal", "unlisted"), ("scope", "declared_read_scope"),
    ("action", "unknown"), ("action", "RESTORE"), ("action", "restore "),
    ("action", "reconcile"), ("action", "force_exit"), ("action", "HEAD"),
])
def test_bound_authorization_rejects_scope_assertion_outside_matrix(field, value):
    request, trusted = _policy_input()
    request[field] = value
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["decision"] == "DENY" and result["reason"] == "DENY_SCOPE_MISMATCH"


@pytest.mark.parametrize("change", [
    "operation", "requester", "image", "account", "strategy", "approval", "same_actor",
    "self", "padded", "unknown_field", "wrong_action", "unbound",
])
def test_bound_authorization_rejects_reused_approvals(change):
    request, trusted = _policy_input(restore=True)
    first, second = request["approvals"]
    if change == "operation":
        request["operation"]["operation_id"] = "other-operation"
    elif change == "requester":
        request["subject_id"] = "other-subject"
    elif change == "image":
        trusted["image_digest"] = request["target"]["image_digest"] = "sha256:" + "f" * 64
    elif change in ("account", "strategy"):
        key = "account_uid" if change == "account" else "strategy_id"
        trusted["labels"][key] = request["target"]["labels"][key] = "other"
    elif change == "approval":
        second["approval_id"] = first["approval_id"]
    elif change == "same_actor":
        second["approver_id"] = first["approver_id"]
    elif change == "self":
        second["approver_id"] = request["subject_id"]
    elif change == "padded":
        second["approver_id"] = first["approver_id"] + " "
    elif change == "unknown_field":
        second["revoked"] = True
    elif change == "wrong_action":
        second["action"] = "restore_prepare"
    else:
        del second["target"]
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["decision"] == "DENY"
    assert result["reason"] == "DENY_INCOMPLETE_TWO_PERSON_APPROVAL"


def test_bound_authorization_matches_pf13_matrix():
    from tests.v4.test_rbac_contract import _contract

    contract = _contract_module()
    policy = _contract()["rbac"]
    expected = {
        (row["principal"], row["scope"]): frozenset(row["actions"])
        for row in policy["role_scope_action_matrix"]
    }
    assert contract._ROLE_ACTIONS == expected
    assert contract._TWO_PERSON_ACTIONS == frozenset(policy["two_person_actions"])
    for (role, scope), actions in expected.items():
        for action in actions:
            request, trusted = _policy_input(restore=action in policy["two_person_actions"])
            request.update(principal=role, scope=scope, action=action)
            if role == "viewer":
                if action == "HEAD":
                    mismatch = contract.evaluate_authorization(request, expected_target=trusted)
                    assert mismatch["decision"] == "DENY"
                request["proxy_verb"] = action
            for row in request["approvals"]:
                row["action"] = action
            result = contract.evaluate_authorization(request, expected_target=trusted)
            assert result["decision"] == "ALLOW"
            assert result["venue_mutation"] is False
            assert result["subject_id"] == request["subject_id"]
            if action in policy["two_person_actions"]:
                request["approvals"].pop()
                denied = contract.evaluate_authorization(request, expected_target=trusted)
                assert denied["decision"] == "DENY"
                assert denied["reason"] == "DENY_INCOMPLETE_TWO_PERSON_APPROVAL"


@pytest.mark.parametrize("action", ["pause", "reconcile", "restore_prepare"])
@pytest.mark.parametrize("operation_id", [" OP-1 ", "op-１"])
def test_bound_authorization_canonical_operation_for_every_role(action, operation_id):
    request, trusted = _policy_input()
    if action != "pause":
        request.update(principal="recovery_operator", scope="assigned_recovery_scope", action=action)
    request["operation"]["operation_id"] = operation_id
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["decision"] == "DENY" and result["reason"] == "DENY_INVALID_OPERATION_ID"


def test_bound_authorization_role_name_is_not_actor_identity():
    request, trusted = _policy_input(restore=True)
    request["approvals"][1]["approver_id"] = request["principal"]
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["decision"] == "ALLOW"


@pytest.mark.parametrize("fault", ["missing", "malformed", "mismatch"])
def test_bound_authorization_missing_or_contradictory_proof(fault):
    request, trusted = _policy_input()
    if fault == "missing":
        del request["subject_id"]
    elif fault == "malformed":
        request["subject_id"] = ["actor-01"]
    else:
        request["target_match"] = False
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["decision"] == "DENY"
    if fault == "malformed":
        request["subject_id"].append("other")
        assert result["subject_id"] is None


@pytest.mark.parametrize("change", ["fresh_label", "expired", "empty", "backup", "disk", "rate"])
def test_readiness_proof_rejects_contradictory_claims(change):
    request = _fixture()["health_cases"][0]["input"]
    operations = request["operations"]
    if change == "fresh_label":
        request["freshness"]["accounting"]["age_seconds"] = 30
    elif change == "expired":
        operations["authority"]["lease"] = "expired"
    elif change == "empty":
        request["declared_strategies"] = request["observed_strategies"] = []
    elif change == "backup":
        operations["backup"]["age_seconds"] = 86_401
    elif change == "disk":
        operations["disk"]["headroom_percent"] = 0
    else:
        operations["rate"]["budget_fraction"] = 1
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert result["trading_readiness"] == result["entry_admission"] == "DENY"


@pytest.mark.parametrize("kind", ["service", "strategy"])
@pytest.mark.parametrize("name", [" worker", "worker ", "a\nb", "a\0b", "a\u200bb", "a\ud800b", "Δ-node"])
def test_readiness_inventory_requires_exact_names_even_on_agreement(kind, name):
    request = _ready_evidence()
    strategy = name if kind == "strategy" else "s1"
    services = ["manager", "runner:" + strategy]
    if kind == "service":
        services.append(name)
    for side in ("declared", "observed"):
        request[side + "_strategies"] = [strategy]
        request[side + "_services"] = services.copy()
    leases = request["operations"]["authority"]["leases"]
    leases[strategy] = leases.pop("s1")
    result = _contract_module().build_health_snapshot(request, expected_generations={strategy: 7})
    assert result["venue_mutation"] is False and result["auto_remediation"] is False
    if name == "Δ-node":
        assert result["entry_admission"] == "ALLOW" and result["trading_readiness"] == "READY"
    else:
        assert result["reason"] == "DENY_INCOMPLETE_INVENTORY"
        assert result["entry_admission"] == result["trading_readiness"] == "DENY"


@pytest.mark.parametrize("state", ["failed", "ready", "unknown"])
def test_readiness_unknown_probe_cannot_disappear(state):
    request = _ready_evidence()
    request["probes"]["accounting"] = state
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert result["entry_admission"] == result["trading_readiness"] == "DENY"
    assert result["reason"] == "DENY_PROBE_STATE_INCOMPLETE"
    assert not result["auto_remediation"] and not result["venue_mutation"]


def _ready_evidence():
    return _fixture()["health_cases"][0]["input"]


@pytest.mark.parametrize("dimension", ["command", "recovery", "accounting", "market_data"])
@pytest.mark.parametrize("offset", [-1, 0, 1, None])
def test_readiness_proof_freshness_edges(dimension, offset):
    from tests.v4.test_health_contract import _contract

    request = _ready_evidence()
    limit = _contract()["health"]["controls"]["freshness_thresholds_seconds"][dimension]
    if offset is None:
        del request["freshness"][dimension]["age_seconds"]
    else:
        request["freshness"][dimension]["age_seconds"] = limit + offset
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert result["entry_admission"] == ("ALLOW" if offset == -1 else "DENY")


@pytest.mark.parametrize("name,field,value,ready", [
    ("backup", "age_seconds", 86_400, True),
    ("disk", "headroom_percent", 30, True),
    ("disk", "headroom_percent", 29.999, False),
    ("rate", "budget_fraction", 0.999, True),
    ("rate", "budget_basis", "remaining", False),
    ("authority", "lease", "revoked", False),
])
def test_readiness_proof_capacity(name, field, value, ready):
    request = _ready_evidence()
    request["operations"][name][field] = value
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert result["entry_admission"] == ("ALLOW" if ready else "DENY")


@pytest.mark.parametrize("field,value,ready", [
    ("generation", True, False), ("generation", 6, False), ("generation", 8, False),
    ("renewed_at_ms", 1699999971001, True), ("renewed_at_ms", 1699999971000, False),
    ("renewed_at_ms", 1700000001001, False), ("expires_at_ms", 1700000001000, False),
    ("expires_at_ms", 1700000001001, True), ("expires_at_ms", None, False),
    ("revoked", True, False),
])
def test_readiness_proof_lease_boundaries(field, value, ready):
    request = _ready_evidence()
    request["operations"]["authority"]["leases"]["s1"][field] = value
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert result["entry_admission"] == ("ALLOW" if ready else "DENY")


@pytest.mark.parametrize("expected", [None, {}, {"s1": True}, {"s1": 6}, {"s1": 7, "s2": 8}])
def test_readiness_proof_requires_independent_inventory(expected):
    request = _ready_evidence()
    result = _contract_module().build_health_snapshot(request, expected_generations=expected)
    assert result["entry_admission"] == "DENY"


def test_readiness_proof_requires_every_lease():
    request = _ready_evidence()
    check = _contract_module().build_health_snapshot
    for key in ("declared", "observed"):
        request[key + "_strategies"].append("s2")
        request[key + "_services"].append("runner:s2")
    leases = request["operations"]["authority"]["leases"]
    expected = {"s1": 7, "s2": 8}
    assert check(request, expected_generations=expected)["entry_admission"] == "DENY"
    leases["s2"] = dict(leases["s1"], generation=8)
    assert check(request, expected_generations=expected)["entry_admission"] == "ALLOW"
    leases["s2"]["expires_at_ms"] = request["as_of_ms"]
    assert check(request, expected_generations=expected)["entry_admission"] == "DENY"

@pytest.mark.parametrize("mutation", ["empty_services", "missing_runner", "missing_manager",
                                       "missing_rate_basis", "extra_dimension", "revoked"])
def test_readiness_proof_closed_evidence(mutation):
    request = _ready_evidence()
    if mutation == "empty_services":
        request["declared_services"] = request["observed_services"] = []
    elif mutation in ("missing_runner", "missing_manager"):
        services = ["manager"] if mutation == "missing_runner" else ["runner:s1"]
        request["declared_services"] = request["observed_services"] = services
    elif mutation == "missing_rate_basis":
        del request["operations"]["rate"]["budget_basis"]
    elif mutation == "extra_dimension":
        request["freshness"]["extra"] = {"state": "error"}
    else:
        request["operations"]["authority"]["revoked"] = True
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert result["entry_admission"] == "DENY"


def test_readiness_proof_outsize_capacity_is_invalid():
    request = _ready_evidence()
    request["operations"]["disk"]["headroom_percent"] = 10**500
    with pytest.raises(ValueError, match="headroom_percent"):
        _contract_module().build_health_snapshot(request)


def test_readiness_proof_manager_only():
    request = _ready_evidence()
    request["declared_strategies"] = request["observed_strategies"] = []
    request["declared_services"] = request["observed_services"] = ["manager"]
    request["operations"]["authority"]["leases"] = {}
    result = _contract_module().build_health_snapshot(request, expected_generations={})
    assert result["reason"] == "DENY_INCOMPLETE_INVENTORY"
    assert result["entry_admission"] == "DENY"


@pytest.mark.parametrize("expected,observed,ready", [
    (1, True, False), (True, 1, False), (0, 0, False), (1, 1, True),
])
def test_readiness_proof_generation_identity(expected, observed, ready):
    request = _ready_evidence()
    request["operations"]["authority"]["leases"]["s1"]["generation"] = observed
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": expected})
    assert result["entry_admission"] == ("ALLOW" if ready else "DENY")


@pytest.mark.parametrize("state", ["stale", "unknown", "error"])
def test_readiness_proof_state_overrules_recent_age(state):
    request = _ready_evidence()
    request["freshness"]["command"]["state"] = state
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert result["reason"] == "DENY_FRESHNESS_NOT_FRESH"
    assert result["entry_admission"] == "DENY"


def _alert_evidence():
    return next(c["input"] for c in _fixture()["alert_cases"] if c["id"] == "critical_alert_verified")


@pytest.mark.parametrize("path", [
    "alert_id", "delivery_attempts.channel", "delivery_attempts.receipt_id", "escalation.recipient",
])
@pytest.mark.parametrize("value", [" alias", "alias ", "a\0b", "a\nb", "a\u200bb"])
def test_alert_evidence_exact_identity(path, value):
    data = _alert_evidence()
    *container, key = path.split(".")
    target = data[container[0]][0] if container else data
    target[key] = value
    with pytest.raises(ValueError, match=key):
        _contract_module().build_alert_receipt(data)


@pytest.mark.parametrize("field", ["as_of_ms", "deadline_ms"])
@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_alert_evidence_chronology_includes_equal_boundary(field, delta):
    api = _contract_module()
    data = _alert_evidence()
    record = data["acknowledgement"] if field == "deadline_ms" else data
    record[field] = data["raised_at_ms"] + delta
    if delta < 0:
        with pytest.raises(ValueError):
            api.build_alert_receipt(data)
    else:
        receipt = api.build_alert_receipt(data)
        assert receipt["outcome"] == "VERIFIED"
        assert receipt["venue_mutation"] is False and receipt["auto_remediation"] is False


@pytest.mark.parametrize("result", ["not_required", "failed"])
def test_alert_evidence_critical_escalation_cannot_mix_dispositions(result):
    data = _alert_evidence()
    data["escalation"].append({"recipient": "other", "result": result})
    receipt = _contract_module().build_alert_receipt(data)
    assert receipt["activation_allowed"] is False
    assert receipt["outcome"] == "DENY_ESCALATION_REQUIRED"
    assert receipt["escalation"] == data["escalation"]


@pytest.mark.parametrize("scope", ["root", "delivery_attempts", "escalation", "acknowledgement"])
def test_alert_evidence_does_not_strip_cross_alert_bindings(scope):
    data = _alert_evidence()
    if scope == "root":
        data["auto_remediation"] = True
    elif scope == "acknowledgement":
        data[scope]["alert_id"] = "other"
    else:
        data[scope][0]["alert_id"] = "other"
    with pytest.raises(ValueError):
        _contract_module().build_alert_receipt(data)


@pytest.mark.parametrize("field", ["raised_at_ms", "as_of_ms", "deadline_ms"])
@pytest.mark.parametrize("invalid", [True, -1, 2**53])
def test_alert_evidence_timestamp_preserves_wire_integer(field, invalid):
    data = _alert_evidence()
    record = data["acknowledgement"] if field == "deadline_ms" else data
    record[field] = invalid
    with pytest.raises(ValueError):
        _contract_module().build_alert_receipt(data)


@pytest.mark.parametrize("at", [0, 2**53 - 1])
def test_alert_evidence_inclusive_wire_time(at):
    data = _alert_evidence()
    data["as_of_ms"] = data["raised_at_ms"] = data["acknowledgement"]["deadline_ms"] = at
    result = _contract_module().build_alert_receipt(data)
    assert result["outcome"] == "VERIFIED"
    assert result["as_of_ms"] == result["raised_at_ms"] == at


@pytest.mark.parametrize("count", [0, 2])
def test_alert_evidence_critical_requires_nonempty_delivered_escalations(count):
    data = _alert_evidence()
    data["escalation"] = [
        {"recipient": f"recipient-{i}", "result": "delivered"} for i in range(count)
    ]
    receipt = _contract_module().build_alert_receipt(data)
    assert receipt["escalation"] == data["escalation"]
    assert receipt["activation_allowed"] is bool(count)
    assert receipt["outcome"] == ("VERIFIED" if count else "DENY_ESCALATION_REQUIRED")
    assert receipt["venue_mutation"] is False and receipt["auto_remediation"] is False


class _ChangingObservation(UserDict):
    """Expose the first recorded value, then a more favorable later one."""

    def __init__(self, row, key, first, limit=1):
        super().__init__(row)
        self.key, self.first, self.limit = key, first, limit
        self.reads = 0

    def __getitem__(self, key):
        if key == self.key:
            self.reads += 1
            if self.reads <= self.limit:
                return self.first
        return super().__getitem__(key)


@pytest.mark.parametrize("field", [
    "capture", "generation", "freshness", "disk", "authority", "expired", "lease_generation",
])
def test_readiness_single_observation_cannot_upgrade_failed_health(field):
    request = _ready_evidence()
    expected = {"s1": 7}
    operations = request["operations"]
    expiry = operations["authority"]["leases"]["s1"]["expires_at_ms"]
    if field == "capture":
        request = _ChangingObservation(request, "as_of_ms", expiry, limit=2)
    elif field == "generation":
        expected = _ChangingObservation(expected, "s1", 8)
    elif field == "freshness":
        request["freshness"]["command"] = _ChangingObservation(
            request["freshness"]["command"], "state", "stale",
        )
    elif field == "disk":
        operations["disk"] = _ChangingObservation(operations["disk"], "headroom_percent", 10)
    elif field == "authority":
        operations["authority"] = _ChangingObservation(operations["authority"], "state", "failed")
    else:
        leases = operations["authority"]["leases"]
        if field == "expired":
            leases["s1"] = _ChangingObservation(leases["s1"], "expires_at_ms", request["as_of_ms"])
        else:
            leases["s1"] = _ChangingObservation(leases["s1"], "generation", 6)

    result = _contract_module().build_health_snapshot(request, expected_generations=expected)
    assert result["entry_admission"] == "DENY" and result["trading_readiness"] == "DENY"
    if field == "capture":
        assert result["as_of_ms"] == expiry


def test_readiness_single_observation_rejects_duplicate_lease_field():
    class ConflictingLease(UserDict):
        def items(self):
            yield "generation", 8
            yield from super().items()

    request = _ready_evidence()
    leases = request["operations"]["authority"]["leases"]
    leases["s1"] = ConflictingLease(leases["s1"])
    with pytest.raises(ValueError, match="duplicate"):
        _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})


def test_readiness_single_observation_rejects_cyclic_evidence():
    request = _ready_evidence()
    request["operations"]["authority"]["leases"]["s1"] = request
    with pytest.raises(ValueError, match="cyclic"):
        _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})


def test_readiness_single_observation_shared_lease_cannot_match_two_generations():
    request = _ready_evidence()
    for kind in ("declared", "observed"):
        request[kind + "_strategies"].append("s2")
        request[kind + "_services"].append("runner:s2")
    leases = request["operations"]["authority"]["leases"]
    shared = _ChangingObservation(leases["s1"], "generation", 7)
    shared["generation"] = 8
    leases.update(s1=shared, s2=shared)
    result = _contract_module().build_health_snapshot(request, expected_generations={"s1": 7, "s2": 8})
    assert result["entry_admission"] == "DENY"
    assert shared.reads == 1


def test_readiness_single_observation_rejects_changing_cycle_before_second_visit():
    class Cycle(UserDict):
        visits = 0

        def items(self):
            self.visits += 1
            if self.visits == 1:
                yield "state", "known"
                yield "lease", "current"
                yield "leases", {"s1": self}
            else:
                yield from super().items()

    request = _ready_evidence()
    cycle = Cycle(request["operations"]["authority"]["leases"]["s1"])
    request["operations"]["authority"] = cycle
    with pytest.raises(ValueError, match="cyclic"):
        _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert cycle.visits == 1


@pytest.mark.parametrize("field", ["observed_services", "observed_strategies"])
def test_readiness_single_observation_inventory_cannot_be_repaired_later(field):
    class RepairAfterObservation(UserDict):
        def items(self):
            for name, items in super().items():
                yield name, items
                if name == field:
                    items.append(missing)

    request = _ready_evidence()
    missing = request[field].pop()
    original = list(request[field])
    result = _contract_module().build_health_snapshot(
        RepairAfterObservation(request), expected_generations={"s1": 7},
    )
    assert result["entry_admission"] == "DENY"
    assert result[field] == original


def test_readiness_single_observation_rejects_cycle_through_sequence():
    request = _ready_evidence()
    request["observed_services"].append(request)
    with pytest.raises(ValueError, match="cyclic"):
        _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})


def test_readiness_single_observation_rejects_graph_deeper_than_lease_record():
    request = _ready_evidence()
    leaf = _ChangingObservation({"value": 1}, "value", 0)
    branch = leaf
    for _ in range(8):
        branch = {"a": branch, "b": branch}
    request["extra"] = branch
    with pytest.raises(ValueError, match="too deep"):
        _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
    assert leaf.reads == 0


def test_readiness_single_observation_depth_also_applies_to_reused_subtrees():
    request = _ready_evidence()
    branch = {"data": {}}
    request["earlier"] = branch
    request["later"] = {"x": {"x": {"x": branch}}}
    with pytest.raises(ValueError, match="too deep"):
        _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})


@pytest.mark.parametrize("first", [True, False])
def test_control_capture_session_matches_decision(first):
    request, trusted = _policy_input()
    request["session"]["csrf_valid"] = not first
    session = _ChangingObservation(request["session"], "csrf_valid", first)
    request["session"] = session
    receipt = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert receipt["decision"] == ("ALLOW" if first else "DENY")
    assert receipt["session"]["csrf_valid"] is first
    assert session.reads == 1


@pytest.mark.parametrize("section", ["request", "target", "expected", "labels", "expected_labels"])
def test_control_capture_does_not_promote_target_views(section):
    request, trusted = _policy_input()
    if section == "request":
        request = UserDict(request)
    elif section == "target":
        request["target"] = UserDict(request["target"])
    elif section == "expected":
        trusted = UserDict(trusted)
    else:
        target = trusted if section == "expected_labels" else request["target"]
        target["labels"] = UserDict(target["labels"])
    receipt = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert receipt["decision"] == ("ALLOW" if section == "request" else "DENY")


@pytest.mark.parametrize("section,key", [
    ("policy", "scope_match"), ("session", "csrf_valid"), ("approval", "approval_id"),
    ("operation", "durable"), ("alert", "handler_auto_remediation"),
    ("acknowledgement", "status"), ("delivery_attempts", "result"), ("escalation", "result"),
])
@pytest.mark.parametrize("same", [True, False])
def test_control_capture_rejects_duplicate_evidence(section, key, same):
    class Repeated(UserDict):
        def items(self):
            yield key, self[key] if same else "conflict"
            yield from super().items()

    api = _contract_module()
    if section in ("policy", "session", "approval", "operation"):
        request, trusted = _policy_input(restore=True)
        if section == "policy":
            request = Repeated(request)
        elif section == "approval":
            request["approvals"][0] = Repeated(request["approvals"][0])
        else:
            request[section] = Repeated(request[section])
        with pytest.raises(ValueError, match="duplicate"):
            api.evaluate_authorization(request, expected_target=trusted)
    else:
        alert = _alert_evidence()
        if section == "alert":
            alert = Repeated(alert)
        elif section == "acknowledgement":
            alert[section] = Repeated(alert[section])
        else:
            alert[section][0] = Repeated(alert[section][0])
        with pytest.raises(ValueError, match="duplicate"):
            api.build_alert_receipt(alert)


def test_control_capture_cannot_upgrade_pending_acknowledgement_after_yield():
    class Alert(UserDict):
        def __getitem__(self, key):
            if key == "escalation":
                self.data["acknowledgement"]["status"] = "acknowledged"
            return super().__getitem__(key)

    row = _alert_evidence()
    alert = Alert({"acknowledgement": row["acknowledgement"], **row})
    alert["acknowledgement"]["status"] = "pending"
    result = _contract_module().build_alert_receipt(alert)
    assert result["outcome"] == "DENY_ACKNOWLEDGEMENT_REQUIRED"
    assert result["acknowledgement"]["status"] == "pending"


@pytest.mark.parametrize("family", ["policy", "alert"])
def test_control_capture_rejects_active_cycles(family):
    api = _contract_module()
    if family == "policy":
        request, trusted = _policy_input()
        request["operation"]["metadata"] = [request]
        with pytest.raises(ValueError, match="cyclic"):
            api.evaluate_authorization(request, expected_target=trusted)
    else:
        alert = _alert_evidence()
        alert["escalation"][0]["recipient"] = alert
        with pytest.raises(ValueError, match="cyclic"):
            api.build_alert_receipt(alert)


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("labels", [True, False])
def test_control_capture_approval_target_must_be_plain(index, labels):
    request, trusted = _policy_input(restore=True)
    approval = request["approvals"][index]
    if labels:
        approval["target"]["labels"] = UserDict(approval["target"]["labels"])
    else:
        approval["target"] = UserDict(approval["target"])
    result = _contract_module().evaluate_authorization(request, expected_target=trusted)
    assert result["decision"] == "DENY"
    assert result["reason"] == "DENY_INCOMPLETE_TWO_PERSON_APPROVAL"


@pytest.mark.parametrize("index", [None, 0, 1])
@pytest.mark.parametrize("labels", [True, False])
@pytest.mark.parametrize("wire", [True, False])
def test_control_capture_rejected_view_stays_invalid_in_receipt(index, labels, wire):
    api = _contract_module()
    request, trusted = _policy_input(restore=True)
    record = request if index is None else request["approvals"][index]
    if labels:
        record["target"]["labels"] = UserDict(record["target"]["labels"])
    else:
        record["target"] = UserDict(record["target"])
    receipt = api.evaluate_authorization(request, expected_target=trusted)
    assert receipt["decision"] == "DENY"
    if wire:
        receipt = json.loads(json.dumps(receipt, allow_nan=False))
    emitted = receipt if index is None else receipt["approvals"][index]
    assert emitted["target"]["container_id"] == trusted["container_id"]
    record["target"] = emitted["target"]
    replay = api.evaluate_authorization(request, expected_target=trusted)
    assert replay["decision"] == "DENY" and replay["reason"] == receipt["reason"]


@pytest.mark.parametrize("distinct", [False, True])
@pytest.mark.parametrize("view", [False, True])
def test_control_capture_denial_keeps_one_detached_shared_subtree(distinct, view):
    api = _contract_module()
    request, trusted = _policy_input(restore=True)
    evidence = list(range(16))
    target = {**trusted, "extra": evidence}
    if view:
        target = UserDict(target)
    template = request["approvals"][0]
    request["approvals"] = [
        {**template, "target": target.copy() if distinct else target,
         "approver_id": f"person-{i}", "approval_id": f"id-{i}"}
        for i in range(16)
    ]
    receipt = api.evaluate_authorization(request, expected_target=trusted)
    assert receipt["decision"] == "DENY"
    emitted = [row["target"] for row in receipt["approvals"]]
    assert len(emitted) == 16
    assert len({id(item) for item in emitted}) == (16 if distinct else 1)
    assert len({id(item["extra"]) for item in emitted}) == 1
    evidence.clear()
    assert emitted[0]["extra"] == list(range(16))
    request["approvals"] = json.loads(json.dumps(receipt["approvals"]))
    assert api.evaluate_authorization(request, expected_target=trusted)["decision"] == "DENY"


@pytest.mark.parametrize("restore", [False, True])
@pytest.mark.parametrize("location,field,value", [
    ("request", "expected_target", {"project_id": "other"}),
    ("request", "decision", "DENY"),
    ("session", "expired", True),
    ("session", "csrf_verified", False),
    ("operation", "target", {"project_id": "other"}),
    ("operation", "action", "other"),
])
def test_closed_evidence_policy_never_discards_extra_fields(restore, location, field, value):
    request, trusted = _policy_input(restore=restore)
    record = request if location == "request" else request[location]
    record[field] = value
    with pytest.raises(ValueError, match=location):
        _contract_module().evaluate_authorization(request, expected_target=trusted)


@pytest.mark.parametrize("field,value", [
    ("auto_remediation", True),
    ("entry_admission", "DENY"),
    ("expected_generations", {"s1": 8}),
    ("trading_readiness", "DENY"),
])
def test_closed_evidence_health_never_discards_extra_fields(field, value):
    request = _ready_evidence()
    request[field] = value
    with pytest.raises(ValueError, match="request"):
        _contract_module().build_health_snapshot(request, expected_generations={"s1": 7})
