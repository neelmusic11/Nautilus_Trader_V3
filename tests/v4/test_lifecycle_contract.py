"""Static checks for the PF1.3 lifecycle contract."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "docs/superpowers/specs/2026-12-08-v4-pf1-operational-control-contract.md"
CONTRACT_MARKER = "PF1_OPERATIONAL_CONTROL_CONTRACT_V1"

EXPECTED_CASE_IDS = {
    "lifecycle.durable_desired_observed",
    "lifecycle.truthful_command_outcome",
    "lifecycle.offline_start.supervisor_owned",
    "lifecycle.stop.restart_policy_fenced",
    "lifecycle.pause.persistence_failure",
    "lifecycle.resume.rechecks_gates",
    "lifecycle.restart.reconcile_before_entries",
    "lifecycle.reconcile.real_evidence",
    "lifecycle.force_exit.actual_outcome",
    "lifecycle.remove.explicit_tombstone_only",
}

EXPECTED_RECOVERY_CASE_IDS = {
    "recovery.manager_restart_durable",
    "recovery.cas_lease_idempotency",
    "recovery.pre_dispatch_intent",
    "recovery.bounded_retry",
    "recovery.typed_uncertain_terminal_noop",
    "recovery.reconcile_only_no_venue_mutation",
}

EXPECTED_LIFECYCLE_CASES = {
    "lifecycle.durable_desired_observed": {
        "required_evidence": [
            "durable_desired_state",
            "observed_state_version",
            "reconciliation_receipt",
        ],
        "outcome": "DESIRED_STATE_PRESERVED_AND_OBSERVED_RECONCILED",
    },
    "lifecycle.truthful_command_outcome": {
        "required_evidence": [
            "command_receipt",
            "typed_native_outcome_or_pending_state",
        ],
        "outcome": "NO_FALSE_SUCCESS_ACK",
    },
    "lifecycle.offline_start.supervisor_owned": {
        "required_evidence": [
            "durable_start_intent",
            "supervisor_claim",
            "startup_attestation",
        ],
        "outcome": "DENY_MANAGER_DIRECT_START_UNTIL_SUPERVISOR_OWNS_IT",
    },
    "lifecycle.stop.restart_policy_fenced": {
        "required_evidence": [
            "durable_stop",
            "restart_policy_fence",
            "process_absence_or_stopped_attestation",
        ],
        "outcome": "STOPPED_REMAINS_STOPPED",
    },
    "lifecycle.pause.persistence_failure": {
        "required_evidence": ["persistence_failure", "no_pause_acknowledgement"],
        "outcome": "FAILURE_AND_ENTRIES_DENIED_UNTIL_STATE_IS_KNOWN",
    },
    "lifecycle.resume.rechecks_gates": {
        "required_evidence": [
            "fresh_authority",
            "fresh_reconciliation",
            "fresh_risk",
            "fresh_accounting",
            "desired_state_cas",
        ],
        "outcome": "DENY_RESUME_UNTIL_ALL_GATES_PASS",
    },
    "lifecycle.restart.reconcile_before_entries": {
        "required_evidence": [
            "startup_attestation",
            "complete_reconciliation",
            "uncertainty_classification",
        ],
        "outcome": "NO_NEW_ENTRY_BEFORE_RECONCILIATION",
    },
    "lifecycle.reconcile.real_evidence": {
        "required_evidence": [
            "venue_snapshot_or_native_query",
            "journal_cursor",
            "orders_positions_protection_tieout",
        ],
        "outcome": "ACKNOWLEDGEMENT_ONLY_IS_NOT_RECONCILIATION",
    },
    "lifecycle.force_exit.actual_outcome": {
        "required_evidence": [
            "native_force_exit_result",
            "remaining_positions_orders_protection",
            "typed_command_receipt",
        ],
        "outcome": "REPORT_ACTUAL_OUTCOME_AND_REMAIN_REDUCING_WHEN_NOT_FLAT",
    },
    "lifecycle.remove.explicit_tombstone_only": {
        "required_evidence": [
            "explicit_remove_decision",
            "stopped",
            "orderless",
            "positionless",
            "protection_free",
            "no_uncertain_commands",
        ],
        "outcome": "DENY_TOMBSTONE_AND_NEVER_IMPLICITLY_FLATTEN_OR_DELETE_HISTORY",
    },
}

EXPECTED_RECOVERY_CASES = {
    "recovery.manager_restart_durable": {
        "required_evidence": [
            "durable_operation",
            "owner_lease",
            "resume_or_terminal_receipt",
        ],
        "outcome": "OPERATION_REAPPEARS_WITHOUT_DUPLICATE_DISPATCH",
    },
    "recovery.cas_lease_idempotency": {
        "required_evidence": [
            "expected_version",
            "lease_generation",
            "idempotency_key",
        ],
        "outcome": "ONE_CLAIM_WINS_AND_STALE_CLAIM_IS_DENIED",
    },
    "recovery.pre_dispatch_intent": {
        "required_evidence": [
            "pre_dispatch_intent",
            "dispatch_attempt",
            "uncertain_classification",
        ],
        "outcome": "RECONCILE_BEFORE_ANY_RETRY",
    },
    "recovery.bounded_retry": {
        "required_evidence": ["retry_budget", "backoff_record", "terminal_transition"],
        "outcome": "RETRIES_STOP_AT_DECLARED_BOUND",
    },
    "recovery.typed_uncertain_terminal_noop": {
        "required_evidence": [
            "native_observation",
            "typed_outcome",
            "operator_receipt",
        ],
        "outcome": "UNCERTAIN_TERMINAL_AND_NO_OP_REMAIN_DISTINCT",
    },
    "recovery.reconcile_only_no_venue_mutation": {
        "required_evidence": ["read_only_operation_type", "observation_receipt"],
        "outcome": "RECONCILIATION_OBSERVES_AND_NEVER_MUTATES_VENUE",
    },
}

EXPECTED_GUARDS = {
    "lifecycle.durable_desired_observed": {
        "must_not": ["dispatch_new_entry", "auto_resume"],
        "requirements": ["STR-02", "REC-01", "OBS-01"],
    },
    "lifecycle.truthful_command_outcome": {
        "must_not": ["dispatch_new_entry", "auto_resume"],
        "requirements": ["STR-02", "API-01", "REC-01"],
    },
    "lifecycle.offline_start.supervisor_owned": {
        "must_not": ["dispatch_new_entry", "auto_resume", "manager_direct_start"],
        "requirements": ["STR-02", "REC-01", "INF-01"],
    },
    "lifecycle.stop.restart_policy_fenced": {
        "must_not": ["dispatch_new_entry", "auto_resume", "restart_resurrection"],
        "requirements": ["STR-02", "REC-01", "INF-01"],
    },
    "lifecycle.pause.persistence_failure": {
        "must_not": ["dispatch_new_entry", "auto_resume", "false_success"],
        "requirements": ["STR-02", "API-01", "REC-01"],
    },
    "lifecycle.resume.rechecks_gates": {
        "must_not": ["dispatch_new_entry", "auto_resume", "stale_gate_reuse"],
        "requirements": ["STR-02", "EXEC-01", "RISK-01", "ACCT-01"],
    },
    "lifecycle.restart.reconcile_before_entries": {
        "must_not": ["dispatch_new_entry", "auto_resume", "skip_reconciliation"],
        "requirements": ["STR-02", "EXEC-01", "POS-01", "RECON-01"],
    },
    "lifecycle.reconcile.real_evidence": {
        "must_not": ["dispatch_new_entry", "auto_resume", "ack_without_evidence"],
        "requirements": ["RECON-01", "REC-01", "OBS-01"],
    },
    "lifecycle.force_exit.actual_outcome": {
        "must_not": ["dispatch_new_entry", "auto_resume", "claim_flat_when_open"],
        "requirements": ["REC-01", "POS-01", "EXEC-01"],
    },
    "lifecycle.remove.explicit_tombstone_only": {
        "must_not": [
            "dispatch_new_entry",
            "auto_resume",
            "implicit_flatten",
            "history_deletion",
        ],
        "requirements": ["STR-02", "REC-01", "DOC-01"],
    },
    "recovery.manager_restart_durable": {
        "must_not": ["dispatch_new_entry", "auto_resume", "duplicate_dispatch"],
        "requirements": ["REC-01", "API-01"],
    },
    "recovery.cas_lease_idempotency": {
        "must_not": [
            "dispatch_new_entry",
            "auto_resume",
            "write_after_cas_mismatch",
        ],
        "requirements": ["REC-01", "EXEC-01", "SEC-01"],
    },
    "recovery.pre_dispatch_intent": {
        "must_not": ["dispatch_new_entry", "auto_resume", "blind_retry"],
        "requirements": ["REC-01", "EXEC-01"],
    },
    "recovery.bounded_retry": {
        "must_not": ["dispatch_new_entry", "auto_resume", "unbounded_retry"],
        "requirements": ["REC-01", "OBS-01"],
    },
    "recovery.typed_uncertain_terminal_noop": {
        "must_not": [
            "dispatch_new_entry",
            "auto_resume",
            "collapse_typed_outcomes",
        ],
        "requirements": ["REC-01", "EXEC-01"],
    },
    "recovery.reconcile_only_no_venue_mutation": {
        "must_not": ["dispatch_new_entry", "auto_resume", "mutate_venue"],
        "requirements": ["REC-01", "RECON-01"],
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


def test_lifecycle_contract_is_static_and_effect_free() -> None:
    contract = _contract()

    assert contract["schema_version"] == "nt-v4-pf1-operational-control-contract/v1"
    assert contract["status"] == "design_only_unexecuted"
    assert contract["effects"] == {
        "design_only": True,
        "credentials_contacted": False,
        "database_contacted": False,
        "exchange_contacted": False,
        "runtime_controls_enabled": False,
        "venue_mutation": False,
    }
    assert contract["authority"]["task"] == "V4-PF1.3"
    assert contract["authority"]["authorizes"] == [
        "static design",
        "offline adversarial fixtures",
    ]
    assert contract["authority"]["does_not_authorize"] == [
        "endpoint enablement",
        "runtime control enablement",
        "database access",
        "DDL",
        "restore execution",
        "credentials",
        "exchange access",
        "Docker actions",
        "deployment",
        "release",
        "cutover",
    ]
    assert contract["invariants"] == [
        "native_execution_and_native_risk_remain_authoritative",
        "durable_desired_state_is_not_observed_success",
        "uncertain_is_not_success_and_is_not_blind_retry",
        "failure_is_fail_closed_for_new_entries",
        "protection_remains_managed_until_flat_or_verifiably_replaced",
        "history_journal_and_audit_evidence_are_append_only",
        "reconcile_only_never_mutates_the_venue",
    ]

    assert contract["lifecycle"]["state_model"] == {
        "desired": [
            "STOPPED",
            "PAUSED",
            "RUNNING",
            "REDUCING",
            "KILLED",
            "REMOVED_TOMBSTONE",
        ],
        "observed": [
            "UNKNOWN",
            "STARTING",
            "RUNNING",
            "PAUSED",
            "REDUCING",
            "STOPPED",
            "KILLED",
            "ERROR",
        ],
    }
    assert contract["lifecycle"]["state_semantics"] == {
        "PAUSED": {
            "new_entries": "DENY",
            "flatten": False,
            "pause_and_cancel": "EXPLICIT_ONLY",
        },
        "STOPPED": {
            "new_entries": "DENY",
            "flatten": False,
            "restart_policy": "MUST_NOT_RESURRECT_AFTER_DURABLE_STOP",
        },
        "REDUCING": {
            "new_entries": "DENY",
            "flatten": "EXPLICIT_REDUCING_OR_FORCE_EXIT_ONLY",
            "protection": "MANAGED_UNTIL_FLAT_OR_REPLACED",
        },
        "KILLED": {
            "new_entries": "DENY",
            "resume": "EXPLICIT_AUTHORIZED_RECOVERY_ONLY",
        },
    }


def test_lifecycle_controls_and_negative_cases_are_explicit() -> None:
    lifecycle = _contract()["lifecycle"]

    assert lifecycle["controls"] == {
        "desired_state_durable": True,
        "observed_state_durable": True,
        "observed_state_is_evidence_projection": True,
        "command_outcomes_truthful": True,
        "offline_start_owner": "supervisor",
        "manager_direct_start": False,
        "stop_survives_restart_policy": True,
        "pause_persistence_failure": "FAILURE",
        "resume_requires_fresh_gate_check": True,
        "restart_reconciles_before_entries": True,
        "reconcile_requires_real_evidence": True,
        "force_exit_reports_actual_outcome": True,
    }
    assert lifecycle["remove"] == {
        "explicit_decision_required": True,
        "tombstone_only_when": [
            "STOPPED",
            "ORDERLESS",
            "POSITIONLESS",
            "PROTECTION_FREE",
            "NO_UNCERTAIN_COMMANDS",
        ],
        "implicit_flatten": False,
        "history_deletion": False,
        "undeploy_is_configuration_only": True,
        "preserve_history": ["journal", "state", "logs", "audit", "configuration"],
    }

    cases = lifecycle["cases"]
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
        expected = EXPECTED_LIFECYCLE_CASES[case["id"]]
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


def test_recovery_controls_are_durable_and_reconcile_only_is_non_mutating() -> None:
    recovery = _contract()["recovery"]

    assert recovery["controls"] == {
        "durable_across_manager_restart": True,
        "compare_and_set": True,
        "lease_fencing": True,
        "idempotency": True,
        "pre_dispatch_intent": True,
        "bounded_retries": True,
        "typed_outcomes": ["UNCERTAIN", "TERMINAL", "NO_OP"],
        "reconcile_only_mutates_venue": False,
        "durable_states": [
            "QUEUED",
            "CLAIMED",
            "INTENT_RECORDED",
            "DISPATCHED",
            "UNCERTAIN",
            "TERMINAL",
            "NO_OP",
        ],
        "retry_policy": {
            "finite_budget_required": True,
            "budget_durable": True,
            "uncertain_requires_reconciliation_before_retry": True,
        },
    }

    cases = recovery["cases"]
    assert len(cases) == len(EXPECTED_RECOVERY_CASE_IDS)
    assert {case["id"] for case in cases} == EXPECTED_RECOVERY_CASE_IDS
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
        expected = EXPECTED_RECOVERY_CASES[case["id"]]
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
