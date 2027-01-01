"""Static checks for PF1.3 health and readiness controls."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "docs/superpowers/specs/2026-12-08-v4-pf1-operational-control-contract.md"
CONTRACT_MARKER = "PF1_OPERATIONAL_CONTROL_CONTRACT_V1"

EXPECTED_CASE_IDS = {
    "health.separate_liveness_readiness_trading_readiness",
    "health.complete_services_and_strategies",
    "health.command_recovery_accounting_data_freshness",
    "health.backup_disk_rate_authority_state",
    "health.no_unsafe_auto_remediation",
}

EXPECTED_CASES = {
    "health.separate_liveness_readiness_trading_readiness": {
        "required_evidence": ["three_distinct_probe_results", "failure_reason"],
        "outcome": "DO_NOT_COLLAPSE_PROBE_STATES",
    },
    "health.complete_services_and_strategies": {
        "required_evidence": [
            "declared_inventory",
            "observed_inventory",
            "complete_snapshot",
        ],
        "outcome": "HEALTH_SNAPSHOT_IS_INCOMPLETE",
    },
    "health.command_recovery_accounting_data_freshness": {
        "required_evidence": [
            "command_age",
            "recovery_age",
            "accounting_age",
            "market_data_age",
        ],
        "outcome": "TRADING_READINESS_DENIED_WITH_DIMENSION_REASON",
    },
    "health.backup_disk_rate_authority_state": {
        "required_evidence": [
            "backup_status",
            "disk_status",
            "rate_status",
            "authority_status",
        ],
        "outcome": "TRADING_READINESS_DENIED_UNTIL_OPERATIONAL_STATE_IS_KNOWN",
    },
    "health.no_unsafe_auto_remediation": {
        "required_evidence": ["failure_signal", "operator_decision_boundary"],
        "outcome": "REPORT_AND_ESCALATE_WITHOUT_UNSAFE_AUTO_REMEDIATION",
    },
}

EXPECTED_GUARDS = {
    "health.separate_liveness_readiness_trading_readiness": {
        "must_not": ["dispatch_new_entry", "auto_resume", "collapse_probe_states"],
        "requirements": ["OBS-01", "API-01"],
    },
    "health.complete_services_and_strategies": {
        "must_not": ["dispatch_new_entry", "auto_resume", "report_complete_inventory"],
        "requirements": ["OBS-01", "INF-01"],
    },
    "health.command_recovery_accounting_data_freshness": {
        "must_not": ["dispatch_new_entry", "auto_resume", "treat_unknown_as_fresh"],
        "requirements": ["OBS-01", "DATA-01", "ACCT-01", "REC-01"],
    },
    "health.backup_disk_rate_authority_state": {
        "must_not": [
            "dispatch_new_entry",
            "auto_resume",
            "ignore_operational_unknowns",
        ],
        "requirements": ["OBS-01", "INF-01", "EXEC-01"],
    },
    "health.no_unsafe_auto_remediation": {
        "must_not": ["dispatch_new_entry", "auto_resume", "automatic_mutating_repair"],
        "requirements": ["OBS-01", "SEC-01"],
    },
}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        assert key not in result, f"duplicate PF1.3 JSON key: {key}"
        result[key] = value
    return result


def _contract() -> dict[str, Any]:
    assert SPEC.is_file(), f"missing PF1.3 contract: {SPEC.relative_to(REPO)}"
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {CONTRACT_MARKER} JSON block"
    return json.loads(matches[0], object_pairs_hook=_no_duplicate_keys)


def test_health_controls_cover_readiness_and_operational_fitness() -> None:
    health = _contract()["health"]

    assert health["controls"] == {
        "probes": ["liveness", "readiness", "trading_readiness"],
        "complete_service_inventory": True,
        "complete_strategy_inventory": True,
        "freshness_dimensions": [
            "command",
            "recovery",
            "accounting",
            "market_data",
        ],
        "operational_dimensions": ["backup", "disk", "rate", "authority"],
        "activation_requires_trading_readiness": True,
        "unsafe_auto_remediation": False,
        "freshness_requirements": {
            "command": "declared_per_control_plane",
            "recovery": "declared_per_control_plane",
            "accounting": "declared_per_accounting_epoch",
            "market_data": "declared_per_consumer_cadence",
            "unknown_is_not_fresh": True,
        },
        "operational_requirements": {
            "backup_age": "declared_restore_window",
            "disk_headroom": "declared_capacity_threshold",
            "rate_budget": "declared_venue_budget",
            "authority_lease": "current_unexpired_generation",
        },
        "freshness_thresholds_seconds": {
            "command": 30,
            "recovery": 30,
            "accounting": 30,
            "market_data": 60,
        },
        "operational_thresholds": {
            "backup_max_age_seconds": 86400,
            "disk_headroom_percent": 30,
            "rate_budget_fraction": 1.0,
            "authority_lease_max_age_seconds": 30,
        },
        "thresholds_are_design_targets": True,
    }

    cases = health["cases"]
    assert len(cases) == len(EXPECTED_CASE_IDS)
    assert {case["id"] for case in cases} == EXPECTED_CASE_IDS
    for case in cases:
        assert set(case) == {
            "id",
            "trigger",
            "required_evidence",
            "outcome",
            "input",
            "expected",
            "must_not",
            "requirements",
            "mutates_venue",
            "auto_remediation",
        }
        expected = EXPECTED_CASES[case["id"]]
        assert case["required_evidence"] == expected["required_evidence"]
        assert case["outcome"] == expected["outcome"]
        assert case["input"] == {"trigger": case["trigger"]}
        assert case["expected"] == {
            "entry_admission": "DENY",
            "outcome": expected["outcome"],
        }
        guard = EXPECTED_GUARDS[case["id"]]
        assert case["must_not"] == guard["must_not"]
        assert case["requirements"] == guard["requirements"]
        assert set(case["requirements"]) <= set(
            _contract()["authority"]["requirements"]
        )
        assert case["mutates_venue"] is False
        assert case["auto_remediation"] is False


def test_ci_selects_all_pf13_contracts_in_the_governance_lane() -> None:
    workflow = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "Run V4 governance and fleet source-lock contracts" in workflow
    selected = {
        "lifecycle_contract_test": "tests/v4/test_lifecycle_contract.py",
        "restore_reconciliation_contract_test": "tests/v4/test_restore_reconciliation_contract.py",
        "rbac_contract_test": "tests/v4/test_rbac_contract.py",
        "health_contract_test": "tests/v4/test_health_contract.py",
        "alert_contract_test": "tests/v4/test_alert_contract.py",
    }
    for variable, path in selected.items():
        assert f'{variable}="{path}"' in workflow
        assert f'governance_contracts+=("${variable}")' in workflow
