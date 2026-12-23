"""PF4.1 static/non-live account-bound admission contract tests."""

from __future__ import annotations

from copy import deepcopy
import importlib
import json
from pathlib import Path
from typing import Any

import pytest


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests/v4/fixtures/risk_admission_cases.json"
SCHEMA_VERSION = "nt-v4-pf4-account-admission/v3"

EXPECTED_CASE_IDS = {
    "default_disabled_even_with_complete_proof",
    "exact_identity_and_lease_hypothetically_admits",
    "wrong_account_denied",
    "wrong_mode_denied",
    "wrong_credential_version_denied",
    "wrong_config_or_source_denied",
    "wrong_epoch_denied",
    "stale_generation_denied",
    "lease_owner_mismatch_denied",
    "expected_version_mismatch_denied",
    "database_unavailable_denied",
    "native_risk_not_ready_denied",
    "native_risk_bypass_denied",
    "reconciliation_incomplete_denied",
    "uncertain_commands_denied",
    "stopped_state_denied",
    "reducing_state_denied",
    "pf5_evidence_incomplete_denied",
    "gross_proof_missing_denied",
    "negative_upnl_proof_missing_denied",
    "direct_venue_side_channel_denied",
    "malformed_identity_denied",
    "lease_expired_denied",
    "paused_state_denied",
    "killed_state_denied",
    "pf5_evidence_identity_mismatch_denied",
    "pf5_evidence_epoch_mismatch_denied",
    "pf5_evidence_stale_denied",
    "pf5_signature_unverified_denied",
    "pf5_calculator_version_mismatch_denied",
    "malformed_nested_type_denied",
    "malformed_journal_reference_denied",
}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise AssertionError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _fixture() -> dict[str, Any]:
    raw = json.loads(
        FIXTURE.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys
    )
    assert set(raw) == {"schema_version", "task", "status", "base_request", "cases"}
    assert raw["schema_version"] == SCHEMA_VERSION
    assert raw["task"] == "V4-PF4.1"
    assert raw["status"] == "offline_adversarial_fixture_only"
    assert isinstance(raw["base_request"], dict)
    assert isinstance(raw["cases"], list)
    return raw


def _merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _cases() -> list[dict[str, Any]]:
    raw = _fixture()
    cases = raw["cases"]
    assert all(isinstance(case, dict) for case in cases)
    normalized: list[dict[str, Any]] = []
    for case in cases:
        assert set(case) == {"id", "request_patch", "expected"}
        normalized.append(
            {
                "id": case["id"],
                "request": _merge(raw["base_request"], case["request_patch"]),
                "expected": case["expected"],
            }
        )
    return normalized


def _symbols():
    module = importlib.import_module("ntv4.risk_admission")
    return module


def _decision(case: dict[str, Any]):
    symbols = _symbols()
    try:
        request = symbols.AdmissionRequest.from_dict(case["request"])
    except (TypeError, ValueError):
        return symbols.AdmissionDecision.deny_invalid_request()
    return symbols.evaluate_account_bound_admission(request)


def test_pf41_admission_module_exists() -> None:
    assert importlib.import_module("ntv4.risk_admission") is not None


def test_machine_readable_fixture_covers_pf41_failure_surface() -> None:
    cases = _cases()
    ids = [case["id"] for case in cases]

    assert len(ids) == len(set(ids))
    assert set(ids) == EXPECTED_CASE_IDS
    for case in cases:
        assert set(case["expected"]) == {
            "status",
            "reason",
            "entry_admitted",
            "venue_dispatch",
        }


@pytest.mark.parametrize(
    "case",
    _cases() if FIXTURE.is_file() else [],
    ids=lambda case: case["id"],
)
def test_fixture_cases_fail_closed_or_admit_only_exact_proof(
    case: dict[str, Any],
) -> None:
    decision = _decision(case)
    expected = case["expected"]

    assert decision.status.value == expected["status"]
    assert decision.reason.value == expected["reason"]
    assert decision.entry_admitted is expected["entry_admitted"]
    assert decision.venue_dispatch is expected["venue_dispatch"]
    if decision.status.value != "ALLOW":
        assert decision.entry_admitted is False
    assert decision.venue_dispatch is False


def test_livenode_exact_pf12_identity_is_mandatory():
    from tests.v4.test_execution_authority import IDENTITY_FIELDS as required

    symbols = _symbols()
    assert tuple(symbols.IDENTITY_FIELDS) == tuple(required)
    request = _fixture()["base_request"]
    request["seam_enabled"] = True
    assert request["durable_identity"]["livenode_id"] != request["durable_identity"]["deployment_id"]
    result = symbols.evaluate_account_bound_admission(request)
    assert result.entry_admitted and not result.venue_dispatch
    for identity in (request["presented_identity"], request["durable_identity"],
                     request["financial_evidence"]["identity"]):
        original = identity.pop("livenode_id")
        for value in (None, "", " node", 12, "another-node"):
            if value is not None:
                identity["livenode_id"] = value
            result = symbols.evaluate_account_bound_admission(request)
            assert not result.entry_admitted and not result.venue_dispatch
        identity["livenode_id"] = original


def test_livenode_legacy_request_cannot_authorize_entry():
    request = _fixture()["base_request"]
    request["seam_enabled"] = True
    request["schema_version"] = "nt-v4-pf4-account-admission/v1"
    for identity in (request["presented_identity"], request["durable_identity"],
                     request["financial_evidence"]["identity"]):
        identity.pop("livenode_id", None)
    result = _symbols().evaluate_account_bound_admission(request)
    assert not result.entry_admitted and not result.venue_dispatch


def test_exact_identity_is_required_for_every_bound_field() -> None:
    symbols = _symbols()
    request = _cases()[1]["request"]
    identity_fields = symbols.IDENTITY_FIELDS
    replacements = {
        "account_mode": "NETTING",
        "config_sha256": "a" * 64,
        "source_commit": "a" * 40,
        "source_tree": "b" * 40,
        "deployment_digest": "c" * 64,
        "fencing_generation": 3,
    }

    assert set(identity_fields) == set(request["durable_identity"])
    for field in identity_fields:
        mutated = deepcopy(request)
        mutated["presented_identity"][field] = replacements.get(
            field, f"different-{field}"
        )
        case = {"request": mutated}
        decision = symbols.evaluate_account_bound_admission(
            symbols.AdmissionRequest.from_dict(case["request"])
        )
        assert decision.status.value == "DENY"
        assert decision.reason.value == "IDENTITY_MISMATCH"


def test_default_is_disabled_and_hypothetical_admission_has_no_venue_side_channel() -> (
    None
):
    case = next(
        case
        for case in _cases()
        if case["id"] == "exact_identity_and_lease_hypothetically_admits"
    )
    symbols = _symbols()
    disabled = deepcopy(case["request"])
    disabled["seam_enabled"] = False
    disabled_decision = symbols.evaluate_account_bound_admission(
        symbols.AdmissionRequest.from_dict(disabled)
    )
    assert disabled_decision.reason.value == "ADMISSION_DISABLED"
    assert disabled_decision.entry_admitted is False
    assert disabled_decision.venue_dispatch is False


def test_malformed_or_unknown_request_fields_fail_closed() -> None:
    symbols = _symbols()
    request = deepcopy(_cases()[0]["request"])
    request["unexpected"] = True
    with pytest.raises(ValueError, match="unknown fields"):
        symbols.AdmissionRequest.from_dict(request)

    request = deepcopy(_cases()[0]["request"])
    request["presented_identity"]["fencing_generation"] = 0
    with pytest.raises(ValueError, match="fencing_generation"):
        symbols.AdmissionRequest.from_dict(request)


def test_admission_module_has_no_database_credential_or_venue_side_channel() -> None:
    import ast
    import inspect

    source = inspect.getsource(_symbols())
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    assert imported.isdisjoint(
        {
            "alembic",
            "ccxt",
            "docker",
            "httpx",
            "psycopg2",
            "requests",
            "sqlalchemy",
            "socket",
        }
    )
    forbidden_names = {
        node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
    } | {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert forbidden_names.isdisjoint(
        {"submit_order", "create_order", "send_order", "requests", "socket"}
    )


def test_direct_constructor_cannot_bypass_request_validation() -> None:
    symbols = _symbols()
    with pytest.raises(ValueError, match="schema_version"):
        symbols.AdmissionRequest(
            schema_version="not-pf4",
            seam_enabled=True,
            database_available=True,
            now_ns=1,
            durable_identity={},
            presented_identity={},
            durable_lease={},
            presented_lease={},
            expected_lease_version=1,
            desired_state="RUNNING",
            reconciliation_complete=True,
            uncertain_commands=0,
            native_risk={},
            financial_evidence={},
            direct_venue_dispatch_requested=False,
        )


def test_valid_request_snapshots_and_allow_binding_are_immutable() -> None:
    symbols = _symbols()
    request = symbols.AdmissionRequest.from_dict(_cases()[1]["request"])
    with pytest.raises(TypeError):
        request.durable_lease["expires_at_ns"] = 1  # type: ignore[index]

    decision = symbols.evaluate_account_bound_admission(request)
    assert decision.status.value == "ALLOW"
    assert decision.binding.identity == request.durable_identity
    assert decision.binding.lease == request.durable_lease
    assert decision.binding.financial_evidence == request.financial_evidence
    with pytest.raises(TypeError):
        decision.binding.identity["account_uid"] = "other"  # type: ignore[index]


def test_malformed_mapping_is_a_typed_fail_closed_decision() -> None:
    symbols = _symbols()
    decision = symbols.evaluate_account_bound_admission({"schema_version": "wrong"})
    assert decision.status.value == "DENY"
    assert decision.reason.value == "INVALID_REQUEST"
    assert decision.entry_admitted is False


def test_decision_constructor_rejects_raw_status_values() -> None:
    symbols = _symbols()
    with pytest.raises(ValueError, match="status"):
        symbols.AdmissionDecision(
            status="ALLOW",
            reason=symbols.AdmissionReason.ADMITTED_TO_NATIVE_RISK,
            entry_admitted=True,
        )


def test_binding_freezes_tuple_contained_mappings() -> None:
    symbols = _symbols()
    binding = symbols.AdmissionBinding(
        identity={"tuple": ({"mutable": 1},)},
        lease={},
        financial_evidence={},
    )
    with pytest.raises(TypeError):
        binding.identity["tuple"][0]["mutable"] = 2  # type: ignore[index]


def test_pf5_evidence_is_bound_to_identity_epoch_and_freshness() -> None:
    symbols = _symbols()
    request = deepcopy(_cases()[1]["request"])
    request["seam_enabled"] = True
    request["financial_evidence"]["identity"]["account_uid"] = "other-account"
    decision = symbols.evaluate_account_bound_admission(
        symbols.AdmissionRequest.from_dict(request)
    )
    assert decision.reason.value == "PF5_EVIDENCE_MISMATCH"

    request = deepcopy(_cases()[1]["request"])
    request["seam_enabled"] = True
    request["now_ns"] = 30_000_001_001
    request["durable_lease"]["expires_at_ns"] = 40_000_000_000
    request["presented_lease"]["expires_at_ns"] = 40_000_000_000
    decision = symbols.evaluate_account_bound_admission(
        symbols.AdmissionRequest.from_dict(request)
    )
    assert decision.reason.value == "PF5_EVIDENCE_STALE"


def test_ci_selects_pf41_in_the_non_live_governance_lane() -> None:
    workflow = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert 'risk_admission_test="tests/v4/test_pf4_risk_admission.py"' in workflow
    assert 'governance_contracts+=("$risk_admission_test")' in workflow
