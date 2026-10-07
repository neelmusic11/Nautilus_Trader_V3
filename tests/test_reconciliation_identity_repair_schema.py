"""Static contract tests for migration 56 identity-repair ledger.

The deployment migration is intentionally tested without a database: these
assertions pin the safety-critical schema objects and constraints so a later
runtime implementation cannot silently weaken the durable contract.
"""
from __future__ import annotations

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "postgres/init/58_reconciliation_identity_repair.sql"
ROLLBACK = ROOT / "postgres/rollback/58_reconciliation_identity_repair.rollback.sql"


def _sql() -> str:
    return MIGRATION.read_text()


def test_candidate_ledger_has_a_single_nonterminal_scoped_owner_key() -> None:
    sql = _sql()
    assert "CREATE TABLE IF NOT EXISTS reconciliation_identity_repairs" in sql
    assert "strategy_id, venue, account_id, position_mode, cache_position_id" in sql
    assert "uq_reconciliation_identity_repairs_active_scope" in sql
    assert "WHERE lifecycle_state NOT IN" in sql
    assert "predecessor_repair_id" in sql


def test_candidate_contract_contains_all_lifecycle_states_and_transitions() -> None:
    sql = _sql()
    for state in (
        "detected", "queued_auto", "needs_decision", "repairing",
        "pending_verification", "auto_repaired", "operator_repaired",
        "verification_failed", "superseded", "resolved_without_rebind",
        "rejected_hard_blocker",
    ):
        assert f"'{state}'" in sql
    assert "reconciliation_identity_repair_allowed_transition" in sql
    assert "trg_reconciliation_identity_repair_transition" in sql


def test_version_occurrence_observation_and_notification_contract_is_durable() -> None:
    sql = _sql()
    for field in (
        "candidate_version", "observation_sequence", "occurrence_count",
        "evidence_snapshot_hash", "notification_fingerprint",
        "notification_suppressed_until", "notification_resolved_at",
        "last_seen_at", "first_seen_at",
    ):
        assert field in sql
    assert "DEFAULT 1" in sql
    assert "trg_reconciliation_identity_repair_monotonic" in sql


def test_candidate_stable_key_and_first_receipt_proof_are_immutable() -> None:
    """The first receipt is retained independently from the mutable current proof."""
    sql = _sql()
    assert "enforce_reconciliation_identity_repair_immutable_fields" in sql
    assert "trg_reconciliation_identity_repair_immutable_fields" in sql
    for field in (
        "strategy_id", "venue", "account_id", "position_mode",
        "cache_position_id", "predecessor_repair_id", "first_candidate_fingerprint",
        "first_evidence_snapshot_hash", "first_evidence_snapshot",
    ):
        assert re.search(
            rf"NEW\.{field}\s+IS DISTINCT FROM\s+OLD\.{field}", sql
        ), field
    for current_field in (
        "candidate_fingerprint", "evidence_snapshot_hash", "evidence_snapshot",
    ):
        assert not re.search(
            rf"NEW\.{current_field}\s+IS DISTINCT FROM\s+OLD\.{current_field}"
            rf"[\s\S]{{0,120}}stable reconciliation identity-repair scope",
            sql,
        ), current_field


def test_predecessor_must_be_terminal_and_share_the_exact_stable_key() -> None:
    sql = _sql()
    assert "enforce_reconciliation_identity_repair_predecessor" in sql
    assert "trg_reconciliation_identity_repair_predecessor" in sql
    assert "predecessor.lifecycle_state NOT IN" in sql
    for field in (
        "strategy_id", "venue", "account_id", "position_mode", "cache_position_id",
    ):
        assert re.search(rf"predecessor\.{field}\s+IS DISTINCT FROM\s+NEW\.{field}", sql), field
    assert "latest_terminal_predecessor" in sql
    assert "new candidate must link to latest terminal predecessor" in sql
    assert "first reconciliation identity-repair candidate must not have a predecessor" in sql


def test_only_material_mutations_advance_candidate_version_once() -> None:
    sql = _sql()
    assert "material proof/decision changes require candidate_version + 1" in sql
    assert "unchanged proof/decision must retain candidate_version" in sql
    for field in (
        "evidence_checks", "automated_decision", "decision_reason_codes", "scope_complete",
    ):
        assert re.search(rf"NEW\.{field}\s+IS DISTINCT FROM\s+OLD\.{field}", sql), field
    assert "NEW.candidate_version <> OLD.candidate_version + 1" in sql
    assert "NEW.candidate_version <> OLD.candidate_version" in sql
    # Receipt/observation timestamps change on each receipt but are not new
    # material proof.  They drive recurrence counters, not candidate versions.
    material_block = re.search(
        r"material_identity_changed\s*:=([\s\S]+?);\n\n\s*current_evidence_changed",
        sql,
    )
    assert material_block, "material-change predicate missing"
    assert "native_observed_at" not in material_block.group(1)
    assert "native_evidence_received_at" not in material_block.group(1)
    assert "receipt_changed" in sql
    assert "recurrence receipt must increment observation_sequence and occurrence_count exactly once" in sql
    assert "non-receipt update must not change observation_sequence or occurrence_count" in sql


def test_terminal_candidate_proof_is_frozen_after_reaching_a_terminal_state() -> None:
    sql = _sql()
    assert "enforce_reconciliation_identity_repair_terminal_immutability" in sql
    assert "trg_reconciliation_identity_repair_terminal_immutability" in sql
    assert "OLD.lifecycle_state IN" in sql
    assert "terminal reconciliation identity-repair candidate is immutable" in sql


def test_observations_and_audits_are_database_enforced_append_only() -> None:
    sql = _sql()
    for table in (
        "reconciliation_identity_repair_observations",
        "reconciliation_identity_repair_audit",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql
        assert f"trg_{table}_append_only" in sql
    assert "reconciliation_identity_repair_reject_mutation" in sql
    assert "append-only" in sql.lower()


def test_live_trade_scope_and_revision_and_command_idempotency_are_added() -> None:
    sql = _sql()
    for column in ("account_id", "position_mode", "identity_revision"):
        assert f"ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS {column}" in sql
    assert "trg_live_trades_identity_revision" in sql
    assert "identity_repair_id" in sql
    assert "identity_repair_version" in sql
    assert "uq_nui_commands_rebind_identity_repair" in sql
    assert "command = 'rebind_position_identity'" in sql
    assert "chk_nui_commands_rebind_identity_repair_reference" in sql
    assert "rebind_position_identity commands require identity_repair_id and identity_repair_version" in sql


def test_control_is_default_off_and_cannot_enable_without_reviewed_dry_run() -> None:
    sql = _sql()
    assert "CREATE TABLE IF NOT EXISTS reconciliation_identity_repair_control" in sql
    assert re.search(r"auto_enqueue_enabled\s+BOOLEAN\s+NOT NULL\s+DEFAULT FALSE", sql)
    for field in (
        "approved_dry_run_digest", "reviewed_by", "reviewed_at",
        "enabled_by", "enabled_at",
    ):
        assert field in sql
    assert "chk_reconciliation_identity_repair_control_enable_proof" in sql


def test_legacy_scope_unknown_is_hard_blocked_and_feature_tables_have_least_privilege() -> None:
    sql = _sql()
    assert "legacy_scope_incomplete" in sql
    assert "rejected_hard_blocker" in sql
    assert "REVOKE UPDATE, DELETE ON reconciliation_identity_repair_observations" in sql
    assert "REVOKE UPDATE, DELETE ON reconciliation_identity_repair_audit" in sql


def test_rollback_fails_closed_for_nonterminal_work_and_never_rebinds_a_journal() -> None:
    sql = ROLLBACK.read_text()
    assert "58_reconciliation_identity_repair.sql" in "\n".join(sql.splitlines()[:5])
    assert "nonterminal reconciliation identity-repair candidate" in sql
    assert "RAISE EXCEPTION" in sql
    assert "UPDATE live_trades SET nt_position_id" not in sql
    assert "DROP TABLE IF EXISTS reconciliation_identity_repairs" in sql


def test_rollback_drops_every_identity_repair_trigger_and_function_before_tables() -> None:
    rollback = ROLLBACK.read_text()
    table_drop = rollback.index("DROP TABLE IF EXISTS reconciliation_identity_repairs")
    for trigger in (
        "trg_reconciliation_identity_repair_00_scope_lock",
        "trg_reconciliation_identity_repair_transition",
        "trg_reconciliation_identity_repair_monotonic",
        "trg_reconciliation_identity_repair_immutable_fields",
        "trg_reconciliation_identity_repair_predecessor",
        "trg_reconciliation_identity_repair_terminal_immutability",
        "trg_reconciliation_identity_repair_observations_append_only",
        "trg_reconciliation_identity_repair_audit_append_only",
    ):
        assert rollback.index(f"DROP TRIGGER IF EXISTS {trigger}") < table_drop
    for function in (
        "lock_reconciliation_identity_repair_candidate_scope",
        "lock_reconciliation_identity_repair_scope",
        "reconciliation_identity_repair_reject_mutation",
        "enforce_reconciliation_identity_repair_terminal_immutability",
        "enforce_reconciliation_identity_repair_predecessor",
        "enforce_reconciliation_identity_repair_immutable_fields",
        "enforce_reconciliation_identity_repair_monotonic",
        "enforce_reconciliation_identity_repair_transition",
        "reconciliation_identity_repair_allowed_transition",
    ):
        assert rollback.index(f"DROP FUNCTION IF EXISTS {function}") < table_drop
    scope_guard_table_drop = rollback.index(
        "DROP TABLE IF EXISTS reconciliation_identity_repair_scope_guards"
    )
    assert scope_guard_table_drop < table_drop
    assert rollback.index(
        "DROP FUNCTION IF EXISTS lock_reconciliation_identity_repair_candidate_scope"
    ) < scope_guard_table_drop
    assert rollback.index(
        "DROP FUNCTION IF EXISTS lock_reconciliation_identity_repair_scope"
    ) < scope_guard_table_drop
    assert "DROP CONSTRAINT IF EXISTS chk_nui_commands_rebind_identity_repair_reference" in rollback
