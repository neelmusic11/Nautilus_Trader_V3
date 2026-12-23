"""PF8.1 static/non-live onboarding contract tests."""

from __future__ import annotations

import importlib.util
import json
import re
from copy import deepcopy
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "nui/sdk/supervisor_onboarding_contract.py"
SPEC = (
    REPO
    / "docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md"
)
FIXTURE = REPO / "tests/v4/fixtures/pf8_supervisor_onboarding_cases.json"
MARKER = "NT_V4_PF81_SUPERVISOR_ONBOARDING_CLI_CONTRACT_V1"


def _fixture() -> dict:
    assert FIXTURE.is_file(), f"missing PF8.1 fixture: {FIXTURE}"

    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    payload = json.loads(
        FIXTURE.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys
    )
    assert set(payload) == {
        "schema_version",
        "task",
        "status",
        "contract",
        "base_manifest",
        "base_evidence",
        "manager_install_config",
        "onboarding_cases",
        "onboarding_command_cases",
        "lifecycle_cases",
        "cli_cases",
    }
    assert payload["task"] == "V4-PF8.1"
    assert payload["contract"] == "V4-PF8.1"
    assert payload["status"] == "offline_fixture_only"
    return payload


def _contract_from_spec() -> dict:
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {MARKER} JSON block"

    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(matches[0], object_pairs_hook=reject_duplicate_keys)


def _contract_module():
    assert SOURCE.is_file(), f"missing PF8.1 evaluator: {SOURCE}"
    spec = importlib.util.spec_from_file_location("pf81_onboarding", SOURCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pf81_machine_readable_spec_and_fixture_exist() -> None:
    assert SPEC.is_file()
    assert FIXTURE.is_file()
    contract = _contract_from_spec()
    assert contract["contract"] == "V4-PF8.1"
    assert (
        contract["schema_version"] == "nt-v4-pf8-supervisor-onboarding-cli-contract/v1"
    )
    assert contract["authority"]["runtime_effect"] is False
    assert contract["authority"]["venue_mutation"] is False
    assert contract["fixture_case_families"] == [
        "onboarding_cases",
        "onboarding_command_cases",
        "lifecycle_cases",
        "cli_cases",
    ]
    assert _fixture()["schema_version"] == "nt-v4-pf8-supervisor-onboarding-cases/v1"


def test_pf81_spec_declares_static_boundary_and_disabled_deployment() -> None:
    contract = _contract_from_spec()
    assert contract["status"] == "implementation_candidate_non_live"
    assert contract["manager"]["file_self_attestation_allowed"] is False
    assert contract["lifecycle"]["entry_admission"] == "DENY"
    assert contract["onboarding"]["deployment_mode"] == "DISABLED_SYNTHETIC_ONLY"
    assert contract["manager"]["hard_coded_default_url"] is False
    assert contract["manager"]["localhost_port_fallback"] is False


@pytest.mark.parametrize(
    "case_index",
    range(len(_fixture()["onboarding_cases"])),
    ids=lambda index: f"onboarding-case-{index}",
)
def test_pf81_onboarding_cases_fail_closed(case_index: int) -> None:
    payload = _fixture()
    case = payload["onboarding_cases"][case_index]
    manifest = deepcopy(payload["base_manifest"])
    evidence = deepcopy(payload["base_evidence"])
    evidence.update(case["evidence"])
    module = _contract_module()
    result = module.evaluate_onboarding(manifest, evidence)
    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["venue_mutation"] is False


def test_pf81_onboarding_rejects_unknown_or_missing_evidence() -> None:
    payload = _fixture()
    module = _contract_module()
    evidence = deepcopy(payload["base_evidence"])
    evidence.pop("warmup_complete")
    result = module.evaluate_onboarding(payload["base_manifest"], evidence)
    assert result["outcome"] == "DENY"
    assert result["reason"] == "EVIDENCE_MISSING"
    assert result["entry_admission"] == "DENY"
    assert result["venue_mutation"] is False


def test_pf81_manifest_requires_declared_risk_and_deployment_identity() -> None:
    payload = _fixture()
    module = _contract_module()
    manifest = deepcopy(payload["base_manifest"])
    manifest["risk"]["declared"] = False
    result = module.evaluate_onboarding(manifest, payload["base_evidence"])
    assert result["reason"] == "MANIFEST_INVALID"

    manifest = deepcopy(payload["base_manifest"])
    manifest["deployment"].pop("deployment_id")
    result = module.evaluate_onboarding(manifest, payload["base_evidence"])
    assert result["reason"] == "MANIFEST_INVALID"


@pytest.mark.parametrize(
    "path,value",
    [
        ("data", {}),
        ("data.warmup_bars", True),
        ("data.instrument", ""),
        ("data.bar_type", ""),
        ("native.account_mode", "HEDGING"),
        ("native.oms_type", "UNKNOWN"),
        ("native.adapter", "OTHER"),
        ("risk.authority", "manager"),
        ("deployment.digest", "bad"),
        ("config_path", "../config"),
        ("executable_path", "/outside"),
        ("dependencies", ["nautilus_trader==1.0.0"]),
    ],
)
def test_invalid_manifest_cannot_be_overridden_by_positive_flags(path, value):
    payload = _fixture()
    manifest = payload["base_manifest"]
    parent, _, key = path.rpartition(".")
    (manifest[parent] if parent else manifest)[key] = value
    assert (
        _contract_module().evaluate_onboarding(manifest, payload["base_evidence"])[
            "outcome"
        ]
        == "DENY"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("config_sha256", "c" * 64),
        ("source_commit", "d" * 40),
        ("strategy_id", "another"),
        ("executable_path", "another/strategy.py"),
    ],
)
def test_evidence_must_match_the_exact_manifest(field, value):
    payload = _fixture()
    payload["base_manifest"][field] = value
    result = _contract_module().evaluate_onboarding(
        payload["base_manifest"], payload["base_evidence"]
    )
    assert result["outcome"] == "DENY"


@pytest.mark.parametrize("action", ["register", "validate", "deploy"])
def test_onboarding_command_needs_identity(action):
    payload = _fixture()
    result = _contract_module().evaluate_onboarding_command(
        action, payload["base_manifest"], payload["base_evidence"]
    )
    assert result["outcome"] == "DENY"


@pytest.mark.parametrize(
    "key,value",
    [
        ("data", {}),
        ("data", {"instrument": "BTC", "bar_type": "1m", "warmup_bars": -1}),
        ("risk", {"declared": True, "authority": "other"}),
        (
            "native",
            {
                "adapter": "SYNTHETIC_NATIVE",
                "account_mode": "HEDGING",
                "oms_type": "NETTING",
            },
        ),
    ],
)
def test_invalid_manifest_is_rejected_before_evidence_checks(key, value):
    manifest = dict(_fixture()["base_manifest"], **{key: value})
    assert (
        _contract_module().evaluate_onboarding(manifest, {})["reason"]
        == "MANIFEST_INVALID"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("dependencies", ["nautilus_trader==1.224.0", "nautilus-trader==1.100.0"]),
        ("dependencies", ["nautilus_trader==1.224.0", "  "]),
        ("source_commit", "0" * 40),
    ],
)
def test_invalid_source_declarations_are_denied_before_binding(field, value):
    manifest = dict(_fixture()["base_manifest"], **{field: value})
    assert (
        _contract_module().evaluate_onboarding(manifest, {})["reason"]
        == "MANIFEST_INVALID"
    )


def test_spec_requires_all_observed_evidence():
    expected = set(_contract_from_spec()["onboarding"]["required_evidence"])
    assert expected == set(_fixture()["base_evidence"])
    for key in expected:
        payload = _fixture()
        del payload["base_evidence"][key]
        assert (
            _contract_module().evaluate_onboarding(
                payload["base_manifest"], payload["base_evidence"]
            )["reason"]
            == "EVIDENCE_MISSING"
        )


@pytest.mark.parametrize(
    "case_index",
    range(len(_fixture()["onboarding_command_cases"])),
    ids=lambda index: f"command-case-{index}",
)
def test_pf81_register_validate_deploy_are_truthful_static_commands(
    case_index: int,
) -> None:
    payload = _fixture()
    case = payload["onboarding_command_cases"][case_index]
    module = _contract_module()
    result = module.evaluate_onboarding_command(
        case["action"],
        payload["base_manifest"],
        payload["base_evidence"],
        command_id=case["command_id"],
    )
    for key, expected in case["expected"].items():
        assert result[key] == expected
