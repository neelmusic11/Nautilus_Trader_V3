"""Static checks for the PF1.2 execution-authority contract."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "docs/superpowers/specs/2026-12-08-v4-pf1-execution-authority-contract.md"
FIXTURE = REPO / "tests/v4/fixtures/execution_authority_cases.json"
CONTRACT_MARKER = "PF1_EXECUTION_AUTHORITY_CONTRACT_V1"

IDENTITY_FIELDS = [
    "account_uid",
    "account_mode",
    "credential_version",
    "strategy_id",
    "strategy_version",
    "config_id",
    "config_sha256",
    "source_commit",
    "source_tree",
    "livenode_id",
    "deployment_id",
    "deployment_digest",
    "accounting_epoch",
    "desired_state_owner",
    "fencing_generation",
]

EXPECTED_CASE_IDS = {
    "duplicate_active_v4_same_scope",
    "stale_generation_denied",
    "renewal_race_cas_loser_denied",
    "crash_before_persistence_no_dispatch",
    "crash_after_persistence_reconcile_before_retry",
    "database_loss_fails_closed",
    "v3_restart_resurrection_denied",
    "wrong_account_or_mode_denied",
    "wrong_credential_version_denied",
    "wrong_strategy_config_or_source_denied",
    "wrong_accounting_epoch_denied",
    "incomplete_reconciliation_denies_running",
    "uncertain_command_denies_retry",
    "open_orders_positions_protection_force_reducing",
    "credential_rotation_revokes_old_version",
    "interrupted_cutover_preserves_exclusive_authority",
    "interrupted_rollback_requires_delta_reconcile",
    "no_qualified_v3_fallback_stays_reducing",
}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        assert key not in result, f"duplicate PF1.2 JSON key: {key}"
        result[key] = value
    return result


def _contract() -> dict[str, Any]:
    assert SPEC.is_file(), f"missing PF1.2 contract: {SPEC.relative_to(REPO)}"
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {CONTRACT_MARKER} JSON block"
    return json.loads(matches[0], object_pairs_hook=_no_duplicate_keys)


def _cases() -> list[dict[str, Any]]:
    assert FIXTURE.is_file(), f"missing PF1.2 fixture: {FIXTURE.relative_to(REPO)}"
    payload = json.loads(
        FIXTURE.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys
    )
    assert payload["schema_version"] == "nt-v4-pf1-execution-authority-cases/v1"
    assert payload["task"] == "V4-PF1.2"
    cases = payload["cases"]
    assert isinstance(cases, list)
    return cases


def test_pf12_contract_and_fixture_exist() -> None:
    assert SPEC.is_file(), f"missing PF1.2 contract: {SPEC.relative_to(REPO)}"
    assert FIXTURE.is_file(), f"missing PF1.2 fixture: {FIXTURE.relative_to(REPO)}"


def test_contract_is_static_and_effect_free() -> None:
    contract = _contract()

    assert contract["schema_version"] == "nt-v4-pf1-execution-authority-contract/v1"
    assert contract["status"] == "design_only_unexecuted"
    assert contract["authority"] == {
        "task": "V4-PF1.2",
        "requirements": [
            "EXEC-01",
            "SEC-01",
            "STR-02",
            "FND-002",
            "FND-008",
            "FND-018",
            "FND-021",
            "V4-1.3",
            "V4-3.2",
            "V4-7.3",
        ],
        "authorizes": ["static design", "offline adversarial fixtures"],
        "does_not_authorize": [
            "credentials",
            "database access",
            "DDL",
            "deployment",
            "exchange access",
            "live cutover",
            "runtime lease creation",
        ],
    }
    assert contract["effects"] == {
        "design_only": True,
        "credentials_contacted": False,
        "database_contacted": False,
        "exchange_contacted": False,
        "lease_created": False,
        "runtime_contacted": False,
    }
    assert contract["identity"]["required_fields"] == IDENTITY_FIELDS
    assert contract["identity"]["secret_material_allowed"] is False


def test_identity_scope_and_lease_transitions_are_explicit() -> None:
    contract = _contract()
    identity = contract["identity"]
    scope = contract["scope"]
    lease = contract["lease"]

    assert identity["match_policy"] == "exact_all_fields"
    assert identity["sha256_fields"] == [
        "config_sha256",
        "deployment_digest",
    ]
    assert identity["git_object_id_fields"] == ["source_commit", "source_tree"]
    assert identity["source_binding"] == {
        "format": "40_lower_hex_git_object_id",
        "source_of_truth": "config/v4/fleet.lock.yaml",
        "not_sha256": True,
    }
    assert scope["modes"] == ["HEDGING", "NETTING"]
    assert scope["launch_bindings"] == [
        {
            "account_mode": "HEDGING",
            "strategies": ["S1_V1C", "S3", "S4", "S5", "S6", "S8"],
            "venue": "BINANCE_USDT_M",
        },
        {
            "account_mode": "NETTING",
            "strategies": ["S11"],
            "venue": "BINANCE_SPOT",
        },
    ]
    assert scope["one_exclusive_owner_per_account_scope"] is True
    assert lease["operations"] == [
        "acquire",
        "renew",
        "revoke",
        "expire",
        "supersede",
    ]
    assert lease["generation"] == {
        "initial": 1,
        "monotonic": True,
        "increments_on": ["acquire", "credential_rotation", "supersede"],
        "renew_preserves_generation": True,
    }
    assert lease["cas"] == {
        "expected_version_required": True,
        "mismatch_outcome": "DENY_STALE",
        "mutating_operations": [
            "acquire",
            "renew",
            "revoke",
            "expire",
            "supersede",
        ],
        "expected_version_required_operations": [
            "acquire",
            "renew",
            "revoke",
            "expire",
            "supersede",
        ],
        "write_after_mismatch": False,
    }
    assert lease["durability"]["persist_fence_before_dispatch"] is True
    assert lease["durability"]["uncertain_dispatch_requires_reconciliation"] is True


def test_fencing_restart_and_database_failure_fail_closed() -> None:
    contract = _contract()

    assert contract["fencing"]["stale_or_duplicate"] == {
        "deny_reasons": [
            "active_owner_exists",
            "generation_not_current",
            "identity_mismatch",
            "lease_expired_or_revoked",
        ],
        "venue_dispatch_allowed": False,
    }
    assert contract["fencing"]["database_unavailable"] == {
        "new_entry_allowed": False,
        "new_recovery_mutation_allowed": False,
        "renewal_allowed": False,
        "existing_protection": "continue_managed_until_flat_or_replaced",
        "open_state": "REDUCING",
        "flat_state": "STOPPED",
        "persistence_bypass_allowed": False,
    }
    assert contract["fencing"]["v3_restart_policy"] == {
        "required_steps": [
            "persist_v3_quiesced",
            "disable_v3_restart_policy",
            "stop_v3_process",
            "revoke_or_rotate_v3_credential",
            "verify_v3_identity_denied",
        ],
        "resurrection_is_denied": True,
    }
    assert contract["fencing"]["credential_rotation"] == {
        "old_version_denied": True,
        "new_version_requires_exact_identity_match": True,
        "secret_material_in_contract": False,
    }
    assert contract["fencing"]["v3_v4_mutual_exclusion"] is True


def test_cutover_and_delta_preserving_fallback_are_ordered() -> None:
    contract = _contract()
    cutover = contract["cutover"]

    assert cutover["sequence"] == [
        "persist_v3_quiesced_and_stop_entries",
        "reconcile_complete_open_state_and_classify_deltas",
        "stop_v3_and_disable_restart_policy",
        "revoke_or_rotate_v3_credential_and_verify_denial",
        "bind_v4_credential_version_and_start_attesting_or_reducing",
        "prove_fresh_native_reconciliation_risk_accounting_and_cas",
        "explicitly_authorize_running",
    ]
    assert cutover["running_preconditions"] == [
        "exact_identity_match",
        "current_unexpired_generation",
        "complete_fresh_reconciliation",
        "no_uncertain_commands_or_orders",
        "open_orders_positions_and_protection_known",
        "accounting_epoch_and_settlement_current",
        "native_risk_ready",
        "desired_state_allows_running",
    ]
    assert cutover["failure_behavior"] == {
        "entries": "DENY",
        "flat_and_orderless": "STOPPED",
        "open_or_protected_or_uncertain": "REDUCING",
        "auto_flatten": False,
        "auto_resume": False,
        "history_deletion": False,
    }
    assert cutover["fallback"] == {
        "delta_preserving": True,
        "required_steps": [
            "stop_v4_entries",
            "preserve_v4_positions_orders_protection_and_facts",
            "capture_post_cutover_venue_and_journal_delta",
            "revoke_v4_authority",
            "verify_qualified_v3_fallback_identity_and_credential",
            "ingest_and_reconcile_every_post_cutover_delta",
            "resume_v3_only_after_fresh_reconciliation_and_approval",
        ],
        "old_database_restore_as_rollback": False,
        "no_qualified_v3_fallback_state": "REDUCING",
    }


def test_adversarial_fixture_covers_required_failure_modes() -> None:
    cases = _cases()
    assert len(cases) == len(EXPECTED_CASE_IDS)
    assert {case["case_id"] for case in cases} == EXPECTED_CASE_IDS

    for case in cases:
        assert set(case) == {
            "case_id",
            "category",
            "scenario",
            "input",
            "expected",
            "must_not",
            "requirements",
        }
        assert case["requirements"]
        assert case["expected"]["entry_admission"] == "DENY"
        assert "dispatch_new_entry" in case["must_not"]
        assert "auto_resume" in case["must_not"]

    by_id = {case["case_id"]: case for case in cases}
    assert by_id["renewal_race_cas_loser_denied"]["expected"] == {
        "entry_admission": "DENY",
        "outcome": "DENY_STALE",
        "owner_state": "UNCHANGED",
        "cas": {
            "operation": "renew",
            "expected_version": 12,
            "mismatch_outcome": "DENY_STALE",
            "write_after_mismatch": False,
        },
    }
    assert by_id["crash_before_persistence_no_dispatch"]["expected"]["outcome"] == (
        "NO_DISPATCH"
    )
    assert (
        by_id["crash_after_persistence_reconcile_before_retry"]["expected"]["outcome"]
        == "RECONCILE_BEFORE_RETRY"
    )
    assert (
        by_id["open_orders_positions_protection_force_reducing"]["expected"][
            "lifecycle"
        ]
        == "REDUCING"
    )
    assert (
        by_id["interrupted_rollback_requires_delta_reconcile"]["expected"]["outcome"]
        == "DELTA_RECONCILIATION_REQUIRED"
    )
    assert (
        by_id["no_qualified_v3_fallback_stays_reducing"]["expected"]["lifecycle"]
        == "REDUCING"
    )


def test_fixture_covers_lease_operations_and_identity_fields() -> None:
    cases = _cases()
    cas_evidence_by_operation: dict[str, dict[str, Any]] = {}
    identity_evidence: dict[str, dict[str, Any]] = {}

    for case in cases:
        input_data = case["input"]
        declared_identity_fields = set(input_data.get("identity_fields", []))
        comparisons = input_data.get("identity_comparisons", {})
        assert set(comparisons) == declared_identity_fields
        for field, comparison in comparisons.items():
            assert field in IDENTITY_FIELDS
            assert set(comparison) == {"durable", "presented", "matches"}
            assert comparison["matches"] is False
            assert comparison["durable"] != comparison["presented"]
            identity_evidence[field] = comparison

        lease_operation = input_data.get("lease_operation")
        if lease_operation is None:
            continue

        assert lease_operation in {"acquire", "renew", "revoke", "expire", "supersede"}
        assert isinstance(input_data.get("expected_version"), int)
        cas = input_data.get("cas")
        assert cas == {
            "expected_version_required": True,
            "expected_version": input_data["expected_version"],
            "mismatch_outcome": "DENY_STALE",
            "write_after_mismatch": False,
        }
        assert case["expected"]["cas"] == {
            "operation": lease_operation,
            "expected_version": input_data["expected_version"],
            "mismatch_outcome": "DENY_STALE",
            "write_after_mismatch": False,
        }
        cas_evidence_by_operation[lease_operation] = cas

    assert set(cas_evidence_by_operation) == {
        "acquire",
        "renew",
        "revoke",
        "expire",
        "supersede",
    }
    assert set(identity_evidence) == set(IDENTITY_FIELDS)


def test_contract_test_has_no_runtime_or_external_effect_imports() -> None:
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    forbidden_modules = {
        "alembic",
        "boto3",
        "docker",
        "psycopg2",
        "requests",
        "sqlalchemy",
    }
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".", 1)[0])
    assert not imports & forbidden_modules
