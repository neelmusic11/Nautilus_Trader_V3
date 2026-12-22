"""PF7.2/PF7.3 pure security, health, and alert contract tests."""

from __future__ import annotations

import ast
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

    result = contract.evaluate_authorization(case["input"])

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

    result = contract.evaluate_authorization(request)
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

    result = contract.evaluate_authorization(case["input"])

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

    result = contract.build_health_snapshot(case["input"])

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
