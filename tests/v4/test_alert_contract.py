"""Static checks for PF1.3 alert delivery and escalation controls."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "docs/superpowers/specs/2026-12-08-v4-pf1-operational-control-contract.md"
CONTRACT_MARKER = "PF1_OPERATIONAL_CONTROL_CONTRACT_V1"

EXPECTED_CASE_IDS = {
    "alerts.delivery",
    "alerts.acknowledgement",
    "alerts.escalation",
    "alerts.delivery_failure_blocks_activation",
    "alerts.no_unsafe_auto_remediation",
}

EXPECTED_CASES = {
    "alerts.delivery": {
        "required_evidence": ["alert_id", "delivery_attempt", "delivery_result"],
        "outcome": "DELIVERY_RESULT_IS_DURABLE_AND_VISIBLE",
    },
    "alerts.acknowledgement": {
        "required_evidence": [
            "alert_id",
            "acknowledgement_status",
            "acknowledgement_deadline",
        ],
        "outcome": "ALERT_REMAINS_UNACKNOWLEDGED",
    },
    "alerts.escalation": {
        "required_evidence": [
            "escalation_policy",
            "escalation_attempt",
            "recipient_result",
        ],
        "outcome": "ESCALATE_TO_THE_NEXT_DECLARED_RECIPIENT",
    },
    "alerts.delivery_failure_blocks_activation": {
        "required_evidence": ["delivery_failure", "trading_readiness_decision"],
        "outcome": "DENY_ACTIVATION_WHEN_REQUIRED_ALERT_DELIVERY_IS_UNVERIFIED",
    },
    "alerts.no_unsafe_auto_remediation": {
        "required_evidence": ["alert_handler_policy", "operator_approval_boundary"],
        "outcome": "ALERTS_NEVER_PERFORM_UNSAFE_AUTO_REMEDIATION",
    },
}

EXPECTED_GUARDS = {
    "alerts.delivery": {
        "must_not": ["dispatch_new_entry", "auto_resume", "discard_delivery_result"],
        "requirements": ["OBS-01", "API-01"],
    },
    "alerts.acknowledgement": {
        "must_not": ["dispatch_new_entry", "auto_resume", "assume_acknowledgement"],
        "requirements": ["OBS-01", "SEC-01"],
    },
    "alerts.escalation": {
        "must_not": ["dispatch_new_entry", "auto_resume", "silent_alert_expiry"],
        "requirements": ["OBS-01"],
    },
    "alerts.delivery_failure_blocks_activation": {
        "must_not": [
            "dispatch_new_entry",
            "auto_resume",
            "activate_without_alert_delivery",
        ],
        "requirements": ["OBS-01", "STR-02"],
    },
    "alerts.no_unsafe_auto_remediation": {
        "must_not": ["dispatch_new_entry", "auto_resume", "unsafe_auto_remediation"],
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


def test_alert_controls_require_delivery_acknowledgement_and_escalation() -> None:
    alerts = _contract()["alerts"]

    assert alerts["controls"] == {
        "delivery_required": True,
        "acknowledgement_required": True,
        "escalation_required": True,
        "delivery_failure_blocks_activation": True,
        "unsafe_auto_remediation": False,
        "delivery_channels": ["declared_primary", "declared_escalation"],
        "acknowledgement_window": "declared_per_severity",
        "escalation_window": "declared_per_severity",
        "delivery_receipt_durable": True,
        "timing_targets_seconds": {
            "critical": {
                "delivery": 300,
                "acknowledgement": 900,
                "escalation": 900,
                "resolution": 3600,
            },
            "high": {
                "delivery": 900,
                "acknowledgement": 1800,
                "escalation": 1800,
                "resolution": 7200,
            },
            "normal": {
                "delivery": 3600,
                "acknowledgement": 14400,
                "escalation": 14400,
                "resolution": 86400,
            },
        },
        "timing_targets_are_design_targets": True,
    }

    cases = alerts["cases"]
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
