"""Static contract tests for migration 58 identity-repair ledger.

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


def _candidate_table_sql() -> str:
    sql = _sql()
    return sql.split(
        "CREATE TABLE IF NOT EXISTS reconciliation_identity_repairs (",
        1,
    )[1].split("CREATE UNIQUE INDEX IF NOT EXISTS uq_reconciliation_identity_repairs_active_scope", 1)[0]


def _observation_function_sql() -> str:
    function = re.search(
        r"CREATE OR REPLACE FUNCTION record_reconciliation_identity_repair_observation\("
        r"([\s\S]+?)\n\$\$;",
        _sql(),
    )
    assert function, "candidate observation function missing"
    return function.group(1)


def _repair_command_claim_function_sql() -> str:
    function = re.search(
        r"CREATE OR REPLACE FUNCTION claim_reconciliation_identity_repair_command\("
        r"([\s\S]+?)\n\$\$;",
        _sql(),
    )
    assert function, "identity-repair command claim function missing"
    return function.group(1)


def _task18_retention_override_sql() -> str:
    function = re.search(
        r"CREATE OR REPLACE FUNCTION prune_operational_logs\("
        r"([\s\S]+?)\n\$identity_repair_retention\$;",
        _sql(),
    )
    assert function, "Task 18 retention override missing"
    return function.group(1)


def _verification_claim_function_sql() -> str:
    match = re.search(
        r"CREATE OR REPLACE FUNCTION claim_reconciliation_identity_repair_verification\("
        r"[\s\S]+?\n\$\$;",
        _sql(),
    )
    assert match, "Task 18 verification claim function missing"
    return match.group(0)


def _verification_finalize_function_sql() -> str:
    match = re.search(
        r"CREATE OR REPLACE FUNCTION finalize_reconciliation_identity_repair_verification\("
        r"[\s\S]+?\n\$\$;",
        _sql(),
    )
    assert match, "Task 18 verification finalizer missing"
    return match.group(0)


def _identity_repair_recovery_function_sql() -> str:
    match = re.search(
        r"CREATE OR REPLACE FUNCTION recover_reconciliation_identity_repair_command\("
        r"[\s\S]+?\n\$\$;",
        _sql(),
    )
    assert match, "Task 18 command recovery function missing"
    return match.group(0)


def test_candidate_ledger_has_a_single_nonterminal_scoped_owner_key() -> None:
    sql = _sql()
    assert "CREATE TABLE IF NOT EXISTS reconciliation_identity_repairs" in sql
    assert "manager_strategy_id, venue, account_id, position_mode, cache_position_id" in sql
    assert "uq_reconciliation_identity_repairs_active_scope" in sql
    assert "WHERE lifecycle_state NOT IN" in sql
    assert "predecessor_repair_id" in sql


def test_candidate_schema_distinguishes_every_identity_authority() -> None:
    candidate = _candidate_table_sql()
    for field in (
        "manager_strategy_id",
        "nt_strategy_id",
        "readiness_client_id",
        "cache_position_id",
        "cache_opening_client_order_id",
        "reported_position_id",
        "journal_cache_position_id",
        "journal_opening_client_order_id",
    ):
        assert re.search(rf"^\s*{field}\s+", candidate, re.MULTILINE), field
    for ambiguous in ("strategy_id", "native_position_id", "journal_nt_position_id"):
        assert not re.search(rf"^\s*{ambiguous}\s+", candidate, re.MULTILINE), ambiguous


def test_candidate_observation_uses_only_a_versioned_security_definer_api() -> None:
    sql = _sql()
    body = _observation_function_sql()
    assert "RETURNS JSONB" in body
    assert "SECURITY DEFINER" in body
    assert "SET search_path = pg_catalog, public" in body
    assert "PERFORM lock_reconciliation_identity_repair_scope(" in body
    assert "INSERT INTO reconciliation_identity_repairs" in body
    assert "INSERT INTO reconciliation_identity_repair_observations" in body
    assert "UPDATE live_trades" not in body
    assert "INSERT INTO nui_commands" not in body
    assert "record_reconciliation_identity_repair_observation(JSONB)" in sql
    assert "GRANT EXECUTE ON FUNCTION record_reconciliation_identity_repair_observation(" in sql
    assert re.search(
        r"GRANT EXECUTE ON FUNCTION record_reconciliation_identity_repair_observation\(JSONB\)\s+"
        r"TO strategy_user;",
        sql,
    )
    assert "GRANT INSERT ON reconciliation_identity_repairs TO strategy_user" not in sql
    rollback = ROLLBACK.read_text()
    assert "DROP FUNCTION IF EXISTS record_reconciliation_identity_repair_observation(JSONB)" in rollback
    assert "DROP FUNCTION IF EXISTS reconciliation_identity_repair_framed_sha256(TEXT, TEXT[])" in rollback


def test_candidate_observation_receipt_has_exactly_two_freshness_age_checks() -> None:
    validation = _observation_function_sql().split(
        "-- Cast-dependent temporal comparisons",
        1,
    )[1].split(
        "RAISE EXCEPTION 'malformed reconciliation identity-repair readiness receipt'",
        1,
    )[0]
    assert validation.count("> (receipt->>'freshness_ns')::NUMERIC") == 2


def test_candidate_observation_receipt_binds_the_complete_native_identity_tuple() -> None:
    function = _observation_function_sql()
    for receipt_key, snapshot_key in (
        ("client_id", "readiness_client_id"),
        ("account_id", "account_id"),
        ("instrument_id", "cache_instrument_id"),
        ("position_mode", "position_mode"),
        ("reported_position_id", "reported_position_id"),
        ("position_side", "reported_position_side"),
        ("quantity", "reported_quantity"),
        ("reported_entry_price", "reported_entry_price"),
    ):
        assert (
            f"receipt->>'{receipt_key}' <> snapshot->>'{snapshot_key}'"
            in function
        ), receipt_key
    assert "receipt->>'outcome' <> 'COMPLETE'" in function
    assert "receipt->>'health' <> 'HEALTHY'" in function
    assert "receipt->'provenance' IS DISTINCT FROM snapshot->'provenance'" in function


def test_candidate_observation_rehashes_and_locks_before_freshness_and_upsert() -> None:
    function = _observation_function_sql()
    lock_scope = function.index("PERFORM lock_reconciliation_identity_repair_scope(")
    lock_candidate = function.index("FROM reconciliation_identity_repairs", lock_scope)
    lock_journal = function.index("FROM live_trades", lock_candidate)
    post_lock_freshness = function.index("now_ns - received_ns", lock_journal)
    upsert = function.index("INSERT INTO reconciliation_identity_repairs", post_lock_freshness)
    assert lock_scope < lock_candidate < lock_journal < post_lock_freshness < upsert
    assert "evidence_hash IS DISTINCT FROM computed_evidence_hash" in function
    assert "fingerprint IS DISTINCT FROM computed_fingerprint" in function
    assert "candidate_version = candidate.candidate_version" in function
    assert "+ CASE WHEN material_changed THEN 1 ELSE 0 END" in function
    assert "observation_sequence = candidate.observation_sequence + 1" in function
    assert "occurrence_count = candidate.occurrence_count + 1" in function


def test_candidate_observation_hash_preserves_provenance_array_order() -> None:
    function = _observation_function_sql()
    assert re.search(
        r"jsonb_array_elements_text\(snapshot->'provenance'\)\s+"
        r"WITH ORDINALITY AS provenance\(value, ordinality\)\s+"
        r"ORDER BY provenance\.ordinality",
        function,
    )


def test_candidate_observation_validates_numeric_shape_before_casting() -> None:
    function = _observation_function_sql()
    shape_guard = function.index("receipt->>'freshness_ns' !~ '^[1-9][0-9]*$'")
    shape_guard_end = function.index("END IF;", shape_guard)
    first_numeric_cast = function.index(
        "(receipt->>'mode_source_timestamp_ns')::NUMERIC",
        shape_guard,
    )
    assert shape_guard < shape_guard_end < first_numeric_cast


def test_candidate_observation_bounds_snapshot_values_to_storage_types() -> None:
    function = _observation_function_sql()
    assert "snapshot->>'journal_trade_id' > '9223372036854775807'" in function
    assert "snapshot->>'journal_identity_revision' > '9223372036854775807'" in function
    for key in (
        "cache_quantity",
        "reported_quantity",
        "cache_entry_price",
        "reported_entry_price",
        "journal_quantity",
        "journal_entry_price",
    ):
        assert f"'{key}'" in function, key
    assert "length(split_part(snapshot->>bounded_decimal.key, '.', 1)) > 18" in function
    assert "length(split_part(snapshot->>bounded_decimal.key, '.', 2)) > 12" in function


def test_live_trade_identity_revision_ignores_telemetry_and_direct_assignment() -> None:
    sql = _sql()
    function = re.search(
        r"CREATE OR REPLACE FUNCTION increment_live_trade_identity_revision\(\)"
        r"([\s\S]+?)\$\$;",
        sql,
    )
    assert function, "identity-revision trigger function missing"
    body = function.group(1)
    for field in (
        "strategy_id",
        "nt_strategy_id",
        "venue",
        "account_id",
        "declared_position_mode",
        "position_mode_source",
        "instrument_id",
        "nt_position_id",
        "opening_order_id",
    ):
        assert f"NEW.{field} IS DISTINCT FROM OLD.{field}" in body, field
    assert "NEW.identity_revision := COALESCE(OLD.identity_revision, 0) + 1" in body
    assert "NEW.identity_revision := OLD.identity_revision" in body
    for telemetry in (
        "current_price",
        "upnl_usdt",
        "qty",
        "entry_price",
        "recon_ts",
        "last_price_ts",
    ):
        assert telemetry not in body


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
        "manager_strategy_id", "nt_strategy_id", "venue", "account_id", "position_mode",
        "cache_position_id", "cache_opening_client_order_id", "predecessor_repair_id",
        "first_candidate_fingerprint",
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
        "manager_strategy_id", "nt_strategy_id", "venue", "account_id", "position_mode",
        "cache_position_id",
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
    assert "reported_observed_at" not in material_block.group(1)
    assert "readiness_evidence_received_at" not in material_block.group(1)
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


def test_audit_table_has_no_duplicate_column_declarations() -> None:
    sql = _sql()
    audit = sql.split(
        "CREATE TABLE IF NOT EXISTS reconciliation_identity_repair_audit (",
        1,
    )[1].split(");", 1)[0]
    declared = re.findall(r"^\s*([a-z_][a-z0-9_]*)\s+", audit, re.MULTILINE)
    assert len(declared) == len(set(declared)), declared


def test_scope_guard_lock_uses_security_definer_without_direct_role_table_grants() -> None:
    sql = _sql()
    function = re.search(
        r"CREATE OR REPLACE FUNCTION lock_reconciliation_identity_repair_scope\("
        r"[\s\S]+?\$\$;",
        sql,
    )
    assert function
    body = function.group(0)
    assert "SECURITY DEFINER" in body
    assert "SET search_path = pg_catalog, public" in body
    assert "REVOKE ALL ON reconciliation_identity_repair_scope_guards FROM PUBLIC" in sql
    assert "GRANT SELECT ON reconciliation_identity_repair_scope_guards" not in sql
    assert "GRANT INSERT ON reconciliation_identity_repair_scope_guards" not in sql
    assert "GRANT UPDATE ON reconciliation_identity_repair_scope_guards" not in sql


def _repair_apply_function_sql() -> str:
    sql = _sql()
    match = re.search(
        r"CREATE OR REPLACE FUNCTION apply_reconciliation_identity_repair\("
        r"[\s\S]+?\n\$\$;",
        sql,
    )
    assert match, "dedicated identity-repair apply function missing"
    return match.group(0)


def test_dedicated_repair_function_is_the_security_definer_mutation_owner() -> None:
    sql = _sql()
    function = _repair_apply_function_sql()
    assert "SECURITY DEFINER" in function
    assert "SET search_path = pg_catalog, public" in function
    assert "REVOKE ALL ON FUNCTION apply_reconciliation_identity_repair(" in sql
    assert "GRANT EXECUTE ON FUNCTION apply_reconciliation_identity_repair(" in sql
    assert "TO identity_repair_executor" in sql
    function_grants = sql.split(
        "REVOKE ALL ON FUNCTION apply_reconciliation_identity_repair(",
        1,
    )[1].split("-- Least privilege", 1)[0]
    assert "TO strategy_user" not in function_grants


def test_database_guard_makes_the_dedicated_owner_the_only_position_id_writer() -> None:
    sql = _sql()
    assert "CREATE ROLE identity_repair_owner NOLOGIN NOINHERIT" in sql
    assert "CREATE ROLE identity_repair_executor NOLOGIN NOINHERIT" in sql
    assert "CREATE ROLE identity_repair_intent NOLOGIN NOINHERIT" in sql
    assert "CREATE OR REPLACE FUNCTION enforce_live_trade_identity_repair_owner()" in sql
    assert "NEW.nt_position_id IS DISTINCT FROM OLD.nt_position_id" in sql
    assert "current_user <> 'identity_repair_owner'" in sql
    assert "BEFORE UPDATE ON live_trades" in sql
    assert "ALTER FUNCTION apply_reconciliation_identity_repair(" in sql
    assert "OWNER TO identity_repair_owner" in sql


def test_repair_tables_are_not_mutable_by_shared_application_or_admin_roles() -> None:
    sql = _sql()
    for table in (
        "reconciliation_identity_repairs",
        "reconciliation_identity_repair_scope_guards",
        "reconciliation_identity_repair_observations",
        "reconciliation_identity_repair_audit",
        "reconciliation_identity_repair_control",
    ):
        assert f"ALTER TABLE {table} OWNER TO identity_repair_owner" in sql
        assert re.search(
            rf"REVOKE ALL ON (?:TABLE )?{table}[\s\S]+?FROM strategy_user",
            sql,
        ), table
    assert "GRANT SELECT, INSERT, UPDATE ON reconciliation_identity_repairs TO strategy_user" not in sql
    assert "GRANT SELECT, INSERT ON reconciliation_identity_repair_audit TO strategy_user" not in sql
    assert "GRANT INSERT ON reconciliation_identity_repair_audit TO nt_trading_ops" not in sql


def test_dedicated_repair_function_locks_and_checks_exact_cas_scope() -> None:
    function = _repair_apply_function_sql()
    scope_lock = function.index("PERFORM lock_reconciliation_identity_repair_scope(")
    candidate_lock = function.index("SELECT * INTO candidate\n      FROM reconciliation_identity_repairs")
    command_lock = function.index("SELECT * INTO claimed_command\n      FROM nui_commands")
    journal_lock = function.index("SELECT * INTO journal\n      FROM live_trades")
    assert scope_lock < candidate_lock < command_lock < journal_lock
    assert function.count("FOR UPDATE") >= 3  # candidate, command, journal
    for token in (
        "p_expected_candidate_version",
        "p_expected_evidence_snapshot_hash",
        "p_expected_candidate_fingerprint",
        "p_expected_journal_identity_revision",
        "p_expected_current_cache_position_id",
        "p_proposed_cache_position_id",
        "p_readiness_receipt",
        "p_command_lease_id",
        "candidate.scope_complete",
        "candidate.manager_strategy_id",
        "candidate.nt_strategy_id",
        "candidate.account_id",
        "candidate.position_mode",
        "candidate.cache_instrument_id",
        "candidate.cache_opening_client_order_id",
        "candidate.reported_position_id",
    ):
        assert token in function, token
    assert "command = 'rebind_position_identity'" in function
    assert "identity_repair_id = p_repair_id" in function
    assert "identity_repair_version = p_expected_candidate_version" in function
    assert "lease_id = p_command_lease_id" in function
    assert "claimed_command.lease_expires_ts <= repair_now_epoch" in function
    assert "claimed_command.payload::jsonb->>'actor'" in function


def test_command_clock_uses_epoch_seconds_for_legacy_float_columns() -> None:
    function = _repair_apply_function_sql()
    assert "repair_now_epoch DOUBLE PRECISION" in function
    assert "extract(epoch FROM clock_timestamp())" in function
    assert "completed_at = repair_now_epoch" in function
    assert "lease_expires_ts > repair_now_epoch" in function
    assert "lease_expires_ts <= now()" not in function
    assert "lease_expires_ts > now()" not in function
    assert "completed_at = now()" not in function


def test_apply_validates_fresh_receipt_separately_from_stable_candidate_proof() -> None:
    function = _repair_apply_function_sql()
    assert "candidate.evidence_snapshot @> p_readiness_receipt" not in function
    for key in (
        "request_id",
        "client_id",
        "account_id",
        "instrument_id",
        "position_mode",
        "outcome",
        "health",
        "provenance",
        "reported_position_id",
        "position_side",
        "quantity",
        "request_generation",
        "mode_source_generation",
        "mode_source_timestamp_ns",
        "report_observed_at_ns",
        "completed_at_ns",
        "received_at_ns",
        "requested_at_ns",
        "deadline_ns",
        "freshness_ns",
        "evidence_snapshot_hash",
    ):
        assert f"'{key}'" in function, key
    assert "p_readiness_receipt->>'account_id' IS DISTINCT FROM candidate.account_id" in function
    assert "p_readiness_receipt->>'instrument_id' IS DISTINCT FROM candidate.cache_instrument_id" in function
    assert "p_readiness_receipt->>'position_mode' IS DISTINCT FROM candidate.position_mode" in function
    assert re.search(
        r"p_readiness_receipt->>'reported_position_id'\s+"
        r"IS DISTINCT FROM p_proposed_cache_position_id",
        function,
    )
    assert "p_readiness_receipt->>'outcome' IS DISTINCT FROM 'COMPLETE'" in function
    assert "p_readiness_receipt->>'health' IS DISTINCT FROM 'HEALTHY'" in function
    assert "jsonb_array_length(p_readiness_receipt->'provenance') = 0" in function
    assert "jsonb_array_elements(p_readiness_receipt->'provenance')" in function
    assert "provenance.value #>> '{}' <> 'NATIVE'" in function


def test_apply_receipt_contract_accepts_late_joiners_but_bounds_mode_age() -> None:
    function = _repair_apply_function_sql()
    assert "requested_at_ns')::NUMERIC\n            > (p_readiness_receipt->>'completed_at_ns" in function
    assert "requested_at_ns')::NUMERIC\n            > (p_readiness_receipt->>'mode_source_timestamp_ns" not in function
    assert "received_at_ns')::NUMERIC\n            - (p_readiness_receipt->>'mode_source_timestamp_ns" in function
    assert "received_at_ns')::NUMERIC\n            - (p_readiness_receipt->>'completed_at_ns" in function


def test_apply_receipt_requires_native_json_types_and_nonflat_side() -> None:
    function = _repair_apply_function_sql()
    for key in (
        "request_generation", "mode_source_generation",
        "mode_source_timestamp_ns", "report_observed_at_ns", "completed_at_ns",
        "received_at_ns", "requested_at_ns", "deadline_ns", "freshness_ns",
    ):
        assert f"jsonb_typeof(p_readiness_receipt->'{key}') <> 'number'" in function
    assert "jsonb_typeof(p_readiness_receipt->'quantity') <> 'string'" in function
    assert "jsonb_typeof(p_readiness_receipt->'evidence_snapshot_hash') <> 'string'" in function
    assert "jsonb_typeof(provenance.value) <> 'string'" in function
    assert "provenance.value #>> '{}' <> 'NATIVE'" in function
    assert "p_readiness_receipt->>'position_side' NOT IN ('LONG', 'SHORT')" in function
    assert "upper(p_readiness_receipt->>'position_side')" not in function


def test_apply_completes_command_audits_each_transition_and_replays_exact_result() -> None:
    function = _repair_apply_function_sql()
    assert "event_type, actor, candidate_version" in function
    assert "'repair_claimed'" in function
    assert "'identity_rebind_committed'" in function
    assert "SET status = 'done'" in function
    assert "lifecycle_state = 'completed'" in function
    assert "completed_at = repair_now_epoch" in function
    assert "existing_commit" in function
    assert re.search(
        r"candidate\.lifecycle_state IN \(\s*'pending_verification'",
        function,
    )
    assert "existing_commit.command_id <> p_command_id" in function
    assert "existing_commit.detail->>'command_lease_id'" in function
    assert "RETURN existing_commit.after_snapshot" in function


def test_exact_committed_replay_is_not_invalidated_by_wall_clock_freshness() -> None:
    function = _repair_apply_function_sql()
    replay_return = function.index("RETURN existing_commit.after_snapshot")
    expiry_reject = function.index("IF receipt_expired THEN")
    assert "receipt_expired BOOLEAN" in function
    assert "candidate.repair_readiness_receipt IS DISTINCT FROM p_readiness_receipt" in function
    assert "existing_commit.detail->'readiness_receipt'" in function
    assert replay_return < expiry_reject, (
        "an exact durable replay must return its committed result before current-time "
        "freshness is enforced for a new mutation"
    )


def test_apply_recaptures_time_after_all_blocking_locks_before_mutation() -> None:
    function = _repair_apply_function_sql()
    replay_return = function.index("RETURN existing_commit.after_snapshot")
    journal_lock = function.index("SELECT * INTO journal")
    post_lock_clock = function.index(
        "now_ns := floor(extract(epoch FROM clock_timestamp())",
        journal_lock,
    )
    receipt_expiry = function.index("IF receipt_expired THEN", post_lock_clock)
    lease_expiry = function.index(
        "claimed_command.lease_expires_ts <= repair_now_epoch",
        post_lock_clock,
    )
    first_mutation = function.index("UPDATE reconciliation_identity_repairs", journal_lock)

    assert replay_return < journal_lock < post_lock_clock
    assert post_lock_clock < receipt_expiry < first_mutation
    assert post_lock_clock < lease_expiry < first_mutation


def test_every_candidate_lifecycle_transition_is_append_audited() -> None:
    sql = _sql()
    assert "append_reconciliation_identity_repair_lifecycle_audit" in sql
    assert "trg_reconciliation_identity_repair_lifecycle_audit" in sql
    assert "AFTER INSERT OR UPDATE OF lifecycle_state" in sql
    assert "'lifecycle_transition'" in sql
    assert "OLD.lifecycle_state IS DISTINCT FROM NEW.lifecycle_state" in sql


def test_candidate_insert_starts_only_at_detected_and_hard_blocks_cannot_repair() -> None:
    sql = _sql()
    function = _repair_apply_function_sql()
    assert "enforce_reconciliation_identity_repair_initial_state" in sql
    assert "NEW.lifecycle_state <> 'detected'" in sql
    assert "NEW.candidate_version <> 1" in sql
    assert "candidate.automated_decision = 'hard_block'" in function
    assert "hard-blocked reconciliation identity repair cannot be applied" in function
    assert "candidate.automated_decision <> 'auto_repair'" in function
    assert "approval.event_type = 'operator_repair_approved'" in function
    assert "approval.candidate_version = candidate.candidate_version" in function


def test_observation_reason_arrays_append_scalars_without_array_literal_coercion() -> None:
    function = _observation_function_sql()
    assert "reasons := reasons || '" not in function
    for reason in (
        "position_mode_conflict",
        "position_mode_provenance_conflict",
        "opening_order_conflict",
        "quantity_conflict",
        "entry_price_conflict",
    ):
        assert f"reasons := array_append(reasons, '{reason}')" in function


def test_quantity_and_entry_price_mismatches_fail_closed_without_threshold_policy() -> None:
    sql = _sql()
    function = _observation_function_sql()
    assert "quantity_tolerance_review" not in sql
    assert "entry_price_tolerance_review" not in sql
    mismatch = function.index(
        "ELSIF NOT (checks->>'quantity_matches')::BOOLEAN"
    )
    hard_block = function.index("decision := 'hard_block'", mismatch)
    exact_only = function.index("reasons := ARRAY['automatic_enqueue_disabled']", hard_block)
    assert mismatch < hard_block < exact_only


def test_observation_persists_successful_freshness_validation_in_evidence_checks() -> None:
    function = _observation_function_sql()
    temporal_validation = function.index(
        "malformed reconciliation identity-repair readiness receipt"
    )
    stored_check = function.index(
        "'freshness_validated_at_observation', TRUE",
        temporal_validation,
    )
    upsert = function.index("INSERT INTO reconciliation_identity_repairs", stored_check)
    assert temporal_validation < stored_check < upsert


def test_dedicated_repair_function_performs_only_exact_one_column_identity_cas() -> None:
    function = _repair_apply_function_sql()
    update = re.search(
        r"UPDATE live_trades\s+SET nt_position_id = p_proposed_cache_position_id"
        r"([\s\S]+?)RETURNING",
        function,
    )
    assert update, "exact journal identity CAS missing"
    body = update.group(1)
    for predicate in (
        "id = candidate.journal_trade_id",
        "status = 'open'",
        "identity_revision = p_expected_journal_identity_revision",
        "nt_position_id = p_expected_current_cache_position_id",
        "strategy_id = candidate.manager_strategy_id",
        "venue = candidate.venue",
        "account_id = candidate.account_id",
        "declared_position_mode = candidate.position_mode",
        "position_mode_source = candidate.journal_position_mode_source",
        "nt_strategy_id = candidate.nt_strategy_id",
        "instrument_id = candidate.cache_instrument_id",
        "opening_order_id = candidate.cache_opening_client_order_id",
    ):
        assert predicate in body, predicate
    assert "symbol" not in body
    assert "pos_dir" not in body
    assert "pending_verification" in function
    assert "INSERT INTO reconciliation_identity_repair_audit" in function


def test_scope_complete_requires_the_full_repair_identity_tuple() -> None:
    candidate = _candidate_table_sql()
    for predicate in (
        "length(trim(nt_strategy_id)) > 0",
        "length(trim(account_id)) > 0",
        "position_mode IN ('HEDGING', 'NETTING')",
        "length(trim(readiness_client_id)) > 0",
        "length(trim(cache_instrument_id)) > 0",
        "length(trim(cache_opening_client_order_id)) > 0",
        "journal_trade_id IS NOT NULL",
        "length(trim(journal_cache_position_id)) > 0",
        "journal_declared_position_mode = position_mode",
        "journal_position_mode_source = 'runner_config'",
        "journal_opening_client_order_id = cache_opening_client_order_id",
        "journal_identity_revision > 0",
    ):
        assert predicate in candidate, predicate


def test_repair_command_is_created_and_guarded_by_database_owned_api() -> None:
    sql = _sql()
    assert "CREATE OR REPLACE FUNCTION create_reconciliation_identity_repair_command(" in sql
    assert "SECURITY DEFINER" in sql
    assert "OWNER TO identity_repair_owner" in sql
    create_grant = re.search(
        r"GRANT EXECUTE ON FUNCTION create_reconciliation_identity_repair_command\("
        r"[\s\S]+?\) TO identity_repair_intent;",
        sql,
    )
    assert create_grant
    assert "different immutable intent" in sql
    assert "CREATE OR REPLACE FUNCTION claim_reconciliation_identity_repair_command(" in sql
    assert "TO identity_repair_executor" in sql
    assert "lease_expires_ts <= claim_epoch" in sql
    assert "CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_command_owner()" in sql
    assert "BEFORE INSERT OR UPDATE ON nui_commands" in sql
    assert "current_user <> 'identity_repair_owner'" in sql
    assert "OLD.command = 'rebind_position_identity'" in sql
    assert "NEW.command = 'rebind_position_identity'" in sql
    assert "actor_principal" in sql
    function = _repair_apply_function_sql()
    assert "claimed_command.payload::jsonb->>'actor_principal' IS DISTINCT FROM session_user" in function


def test_repair_command_claim_has_one_unchanged_executor_only_entrypoint() -> None:
    sql = _sql()
    function = _repair_command_claim_function_sql()
    assert sql.count("CREATE OR REPLACE FUNCTION claim_reconciliation_identity_repair_command(") == 1
    assert "p_command_id BIGINT," in function
    assert "p_lease_id TEXT," in function
    assert "p_lease_seconds DOUBLE PRECISION" in function
    assert "SECURITY DEFINER" in function
    assert "SET search_path = pg_catalog, public" in function
    assert re.search(
        r"REVOKE ALL ON FUNCTION claim_reconciliation_identity_repair_command\("
        r"\s*BIGINT, TEXT, DOUBLE PRECISION\s*\) FROM PUBLIC;",
        sql,
    )
    assert re.search(
        r"GRANT EXECUTE ON FUNCTION claim_reconciliation_identity_repair_command\("
        r"\s*BIGINT, TEXT, DOUBLE PRECISION\s*\) TO identity_repair_executor;",
        sql,
    )
    assert sql.count("GRANT EXECUTE ON FUNCTION claim_reconciliation_identity_repair_command(") == 1
    assert "TO strategy_user" not in function


def test_repair_command_claim_bounds_executor_lease_to_five_minutes() -> None:
    function = _repair_command_claim_function_sql()
    assert re.search(
        r"p_lease_seconds\s*<=\s*300(?:\.0+)?",
        function,
    ), "executor claim boundary must cap leases at five minutes"


def test_task18_retention_preserves_nonterminal_verification_work() -> None:
    function = _task18_retention_override_sql()
    assert "DELETE FROM nui_commands" in function
    assert "lower(command) <> 'rebind_position_identity'" in function
    assert "identity_repair_verification_state IN (" in function
    for state in ("'pending'", "'claimed'", "'manual_review_required'"):
        assert state in function
    assert "identity_repair_verification_state IN ('verified', 'failed')" in function
    rollback = ROLLBACK.read_text()
    assert "Task 18 rollback restores the migration-42 retention contract" in rollback


def test_task18_command_verification_state_is_separate_and_owner_protected() -> None:
    sql = _sql()
    for column in (
        "identity_repair_verification_state",
        "identity_repair_verification_lease_id",
        "identity_repair_verification_lease_expires_ts",
        "identity_repair_verification_attempts",
        "identity_repair_verification_next_attempt_ts",
        "identity_repair_verification_last_error",
    ):
        assert f"ADD COLUMN IF NOT EXISTS {column}" in sql
    assert "chk_nui_commands_identity_repair_verification_state" in sql
    assert "identity_repair_verification_state IS NULL" in sql
    assert "identity_repair_verification_state IS NOT NULL" in sql
    assert "identity_repair_verification_attempts IS NOT NULL" in sql
    assert "identity_repair_verification_next_attempt_ts IS NOT NULL" in sql
    assert "identity_repair_verification_next_attempt_ts IS NULL" in sql
    assert "OLD.identity_repair_verification_state IS DISTINCT FROM NEW.identity_repair_verification_state" in sql


def test_apply_initializes_durable_verification_without_reusing_execution_lease() -> None:
    function = _repair_apply_function_sql()
    completion = function.split("UPDATE nui_commands", 1)[1]
    assert "identity_repair_verification_state = 'pending'" in completion
    assert "identity_repair_verification_attempts = 0" in completion
    assert "identity_repair_verification_next_attempt_ts = repair_now_epoch" in completion
    assert "identity_repair_verification_lease_id = NULL" in completion
    assert "identity_repair_verification_lease_expires_ts = NULL" in completion


def test_verification_claim_is_exact_id_executor_only_and_scope_first() -> None:
    sql = _sql()
    function = _verification_claim_function_sql()
    assert "SECURITY DEFINER" in function
    assert "SET search_path = pg_catalog, public" in function
    assert "p_command_id BIGINT" in function
    assert "p_lease_seconds <= 300" in function
    scope = function.index("PERFORM lock_reconciliation_identity_repair_scope(")
    candidate = function.index("SELECT * INTO candidate")
    command = function.index("SELECT * INTO verification_command")
    journal = function.index("SELECT * INTO journal")
    assert scope < candidate < command < journal
    assert "identity_repair_verification_attempts < 5" in function
    assert "identity_repair_verification_next_attempt_ts > claim_epoch" in function
    assert "identity_repair_verification_attempts = identity_repair_verification_attempts + 1" in function
    assert "WHEN 5 THEN p_lease_seconds" in function
    assert "GRANT EXECUTE ON FUNCTION claim_reconciliation_identity_repair_verification(" in sql
    assert "TO identity_repair_executor" in sql


def test_verification_finalizer_owns_backoff_truth_table_and_terminal_states() -> None:
    sql = _sql()
    function = _verification_finalize_function_sql()
    assert "SECURITY DEFINER" in function
    assert "p_outcome NOT IN ('verified', 'failed', 'unproven')" in function
    assert "identity_repair_verification_lease_id = p_lease_id" in function
    assert "identity_repair_verification_attempts = p_verification_attempt" in function
    assert "identity_repair_verification_lease_expires_ts > finalize_epoch" in function
    assert "jsonb_array_length(p_readiness_receipt->'same_side_report_ids') <> 1" in function
    assert "p_readiness_receipt->>'committed_position_id'" in function
    for delay in (120, 300, 600, 900):
        assert str(delay) in function
    for state in ("operator_repaired", "auto_repaired", "verification_failed"):
        assert state in function
    assert "manual_review_required" in function
    assert "GRANT EXECUTE ON FUNCTION finalize_reconciliation_identity_repair_verification(" in sql


def test_verification_finalizer_accepts_correlated_unproven_without_native_proof() -> None:
    function = _verification_finalize_function_sql()
    common_scope = function.index("verification receipt scope is invalid")
    terminal_native = function.index("terminal identity-repair verification receipt")
    outcome_guard = function.index("IF p_outcome IN ('verified', 'failed') THEN")

    assert common_scope < outcome_guard < terminal_native
    assert "p_readiness_receipt->>'request_id'" in function
    assert "jsonb_typeof(p_readiness_receipt->'same_side_report_ids') <> 'array'" in function


def test_terminal_verification_requires_complete_core_timing_and_mode_receipt() -> None:
    function = _verification_finalize_function_sql()
    terminal = function[function.index("IF p_outcome IN ('verified', 'failed') THEN"):]

    for field in (
        "reported_position_mode",
        "request_generation",
        "mode_source_generation",
        "mode_source_timestamp_ns",
        "completed_at_ns",
        "freshness_ns",
    ):
        assert f"p_readiness_receipt->'{field}'" in terminal
    assert "p_readiness_receipt->>'reported_position_mode'" in terminal
    assert "p_readiness_receipt->>'position_mode'" in terminal
    assert "mode_source_timestamp_ns')::NUMERIC" in terminal
    assert "completed_at_ns')::NUMERIC" in terminal
    assert "p_readiness_receipt ?& ARRAY[" in terminal
    assert "jsonb_array_elements(p_readiness_receipt->'raw_reports')" in terminal
    assert "raw_report.value->>'position_side'" in terminal
    assert "raw_report.value->>'quantity'" in terminal
    assert "raw_report.value->>'venue_position_id'" in terminal
    assert "committed PositionId remains present in raw reports" in terminal


def test_verification_finalizer_replays_exact_durable_result_before_lease_validation() -> None:
    function = _verification_finalize_function_sql()
    replay = function.index("verification_result_replayed")
    lease_validation = function.index(
        "verification_command.identity_repair_verification_state <> 'claimed'"
    )

    assert replay < lease_validation
    assert "existing_verification.detail->'verification_result'" in function
    assert "existing_verification.detail->>'verification_outcome'" in function
    assert "existing_verification.detail->'readiness_receipt'" in function
    assert "existing_verification.detail->>'error_detail'" in function
    assert "existing_verification.detail->>'verification_attempt'" in function
    assert "p_verification_attempt::TEXT" in function


def test_initial_claim_atomic_update_enforces_five_attempt_cap() -> None:
    function = _repair_command_claim_function_sql()
    update = function[function.index("UPDATE nui_commands"):]
    assert "retry_count < 5" in update


def test_first_verification_requires_exact_committed_apply_audit_snapshot() -> None:
    function = _verification_finalize_function_sql()
    replay_end = function.index("IF candidate.id IS NULL")
    first_time = function[:replay_end]
    assert "event_type = 'identity_rebind_committed'" in first_time
    assert "committed_audit.after_snapshot->>'journal_trade_id'" in first_time
    assert "committed_audit.after_snapshot->>'cache_position_id'" in first_time
    assert "committed_audit.after_snapshot->>'identity_revision'" in first_time
    assert "committed_audit.evidence_snapshot_hash" in first_time


def test_identity_repair_owner_can_update_every_protected_verification_column() -> None:
    sql = _sql()
    grant = sql[sql.index("GRANT UPDATE (\n    status"):]
    for column in (
        "identity_repair_verification_state",
        "identity_repair_verification_lease_id",
        "identity_repair_verification_lease_expires_ts",
        "identity_repair_verification_attempts",
        "identity_repair_verification_next_attempt_ts",
        "identity_repair_verification_last_error",
    ):
        assert column in grant


def test_dedicated_recovery_handles_only_exhausted_apply_or_verification_leases() -> None:
    sql = _sql()
    function = _identity_repair_recovery_function_sql()
    assert "SECURITY DEFINER" in function
    assert function.index("PERFORM lock_reconciliation_identity_repair_scope(") < function.index(
        "SELECT * INTO candidate"
    ) < function.index("SELECT * INTO recovery_command")
    assert "retry_count >= 5" in function
    assert "lease_expires_ts <= recovery_epoch" in function
    assert "identity_repair_claim_attempts_exhausted" in function
    assert "identity_repair_verification_attempts >= 5" in function
    assert "identity_repair_verification_next_attempt_ts <= recovery_epoch" in function
    assert "identity_repair_verification_state = 'manual_review_required'" in function
    assert "candidate.lifecycle_state = 'pending_verification'" in function
    assert "UPDATE reconciliation_identity_repairs" not in function
    assert "GRANT EXECUTE ON FUNCTION recover_reconciliation_identity_repair_command(" in sql


def test_repair_command_claim_validates_linked_candidate_after_atomic_claim_without_locking_it() -> None:
    function = _repair_command_claim_function_sql()
    update = function.index("UPDATE nui_commands")
    returning = function.index("RETURNING * INTO claimed", update)
    candidate_select = function.index("FROM reconciliation_identity_repairs", returning)
    assert update < returning < candidate_select
    assert "SELECT * INTO candidate" in function
    assert "FOR UPDATE" not in function
    for predicate in (
        "claimed.identity_repair_id IS NULL",
        "claimed.identity_repair_id <= 0",
        "claimed.identity_repair_version IS NULL",
        "claimed.identity_repair_version <= 0",
        "WHERE id = claimed.identity_repair_id",
        "AND candidate_version = claimed.identity_repair_version",
        "candidate.manager_strategy_id IS DISTINCT FROM claimed.strategy_id",
        "candidate.scope_complete IS NOT TRUE",
        "candidate.lifecycle_state NOT IN ('queued_auto', 'needs_decision')",
        "candidate.nt_strategy_id",
        "candidate.venue",
        "candidate.readiness_client_id",
        "candidate.account_id",
        "candidate.cache_instrument_id",
        "candidate.cache_position_id",
        "candidate.cache_opening_client_order_id",
        "candidate.position_mode NOT IN ('HEDGING', 'NETTING')",
        "USING ERRCODE = '55000'",
    ):
        assert predicate in function, predicate


def test_repair_command_claim_returns_only_pinned_routing_scope() -> None:
    function = _repair_command_claim_function_sql()
    returned = function.split("RETURN jsonb_build_object(", 1)[1].split(");", 1)[0]
    keys = re.findall(r"^\s*'([^']+)'\s*,", returned, re.MULTILINE)
    assert keys == [
        "command_id", "lease_id", "lease_expires_ts", "actor", "actor_principal",
        "repair_id", "candidate_version", "manager_strategy_id", "nt_strategy_id",
        "venue", "client_id", "account_id", "position_mode", "instrument_id",
        "cache_position_id", "opening_order_id",
    ]
    for forbidden in (
        "evidence", "fingerprint", "quantity", "price", "provenance", "generation",
        "reported_", "journal_",
    ):
        assert forbidden not in returned.lower(), forbidden


def test_manager_lifecycle_transition_is_scope_first_and_excludes_repair_states() -> None:
    sql = _sql()
    match = re.search(
        r"CREATE OR REPLACE FUNCTION transition_reconciliation_identity_repair_lifecycle\("
        r"[\s\S]+?\n\$\$;",
        sql,
    )
    assert match
    function = match.group(0)
    assert function.index("PERFORM lock_reconciliation_identity_repair_scope(") < function.index(
        "SELECT * INTO candidate"
    )
    assert function.index("SELECT * INTO candidate") < function.index(
        "FROM nui_commands"
    ) < function.index("UPDATE reconciliation_identity_repairs")
    assert "FOR UPDATE" in function
    assert "status IN ('pending', 'processing')" in function
    assert "active reconciliation identity-repair command blocks lifecycle transition" in function
    assert "candidate.candidate_version IS DISTINCT FROM p_expected_candidate_version" in function
    assert "candidate.lifecycle_state IS DISTINCT FROM p_expected_state" in function
    assert "'repairing'" not in function
    assert "'pending_verification'" not in function
    assert not re.search(
        r"GRANT EXECUTE ON FUNCTION transition_reconciliation_identity_repair_lifecycle\("
        r"[\s\S]+?\) TO identity_repair_intent;",
        sql,
    )


def test_every_security_definer_places_pg_temp_last() -> None:
    sql = _sql()
    assert "SECURITY DEFINER\nSET search_path = pg_catalog, public\n" not in sql
    assert sql.count("\nSECURITY DEFINER\n") == sql.count(
        "SECURITY DEFINER\nSET search_path = pg_catalog, public, pg_temp"
    )


def test_repair_command_creation_uses_scope_candidate_command_lock_order() -> None:
    sql = _sql()
    match = re.search(
        r"CREATE OR REPLACE FUNCTION create_reconciliation_identity_repair_command\("
        r"[\s\S]+?\n\$\$;",
        sql,
    )
    assert match
    function = match.group(0)
    assert function.index("PERFORM lock_reconciliation_identity_repair_scope(") < function.index(
        "SELECT * INTO candidate"
    ) < function.index("INSERT INTO nui_commands")


def test_all_semantic_journal_identity_fields_are_owner_guarded() -> None:
    sql = _sql()
    guard = re.search(
        r"CREATE OR REPLACE FUNCTION enforce_live_trade_identity_repair_owner\(\)"
        r"([\s\S]+?)\$\$;",
        sql,
    )
    assert guard
    for field in (
        "strategy_id", "nt_strategy_id", "venue", "account_id",
        "declared_position_mode", "position_mode_source", "instrument_id",
        "nt_position_id", "opening_order_id", "venue_order_id", "symbol",
        "side", "direction", "pos_dir",
    ):
        assert f"NEW.{field} IS DISTINCT FROM OLD.{field}" in guard.group(1), field
    assert "BEFORE UPDATE ON live_trades" in sql


def test_rollback_removes_dedicated_repair_function() -> None:
    rollback = ROLLBACK.read_text()
    assert "DROP FUNCTION IF EXISTS apply_reconciliation_identity_repair(" in rollback


def test_live_trade_scope_and_revision_and_command_idempotency_are_added() -> None:
    sql = _sql()
    for column in (
        "account_id",
        "declared_position_mode",
        "position_mode_source",
        "nt_strategy_id",
        "instrument_id",
        "manager_strategy_id",
        "cache_position_id",
        "opening_client_order_id",
        "identity_revision",
    ):
        assert f"ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS {column}" in sql
    assert "trg_live_trades_identity_revision" in sql
    assert "identity_repair_id" in sql
    assert "identity_repair_version" in sql
    assert "uq_nui_commands_rebind_identity_repair" in sql
    assert "command = 'rebind_position_identity'" in sql
    assert "chk_nui_commands_rebind_identity_repair_reference" in sql
    assert "rebind_position_identity commands require identity_repair_id and identity_repair_version" in sql


def test_open_journal_uniqueness_uses_complete_identity_scope_and_legacy_quarantine() -> None:
    sql = _sql()
    assert "DROP INDEX uniq_live_trades_open" in sql
    assert "DROP INDEX IF EXISTS uniq_live_trades_open" not in sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_live_trades_complete_identity_open" in sql
    complete_index = re.search(
        r"CREATE UNIQUE INDEX IF NOT EXISTS uq_live_trades_complete_identity_open"
        r"\s+ON live_trades \(([^)]+)\)",
        sql,
    )
    assert complete_index
    for column in (
        "manager_strategy_id",
        "nt_strategy_id",
        "venue",
        "account_id",
        "declared_position_mode",
        "position_mode_source",
        "instrument_id",
        "cache_position_id",
        "opening_client_order_id",
    ):
        assert column in complete_index.group(1)
    assert "status = 'open'" in sql
    assert "account_id IS NOT NULL" in sql
    assert "declared_position_mode IN ('HEDGING', 'NETTING')" in sql
    assert "position_mode_source = 'runner_config'" in sql
    for column in (
        "nt_strategy_id",
        "instrument_id",
        "opening_client_order_id",
    ):
        assert f"{column} IS NOT NULL" in sql
        assert f"length(trim({column})) > 0" in sql
    assert "cache_position_id IS NOT NULL" in sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_live_trades_incomplete_identity_open" in sql
    assert "OR declared_position_mode IS NULL" in sql
    for incomplete in (
        "declared_position_mode NOT IN ('HEDGING', 'NETTING')",
        "position_mode_source IS DISTINCT FROM 'runner_config'",
        "nt_strategy_id IS NULL",
        "instrument_id IS NULL",
        "opening_client_order_id IS NULL",
    ):
        assert incomplete in sql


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


def test_migration_58_is_fresh_only_and_refuses_preexisting_feature_ownership() -> None:
    sql = _sql()
    preflight = sql.split("-- Journal scope and optimistic-concurrency revision.", 1)[0]
    assert "migration 58 requires a fresh identity-repair schema" in preflight
    assert "identity_repair_owner" in preflight
    assert "c.relname LIKE '%identity_repair%'" in preflight
    assert "account_id" in preflight
    assert "identity_repair_verification_state" in preflight
    assert "increment_live_trade_identity_revision" in preflight
    assert "trg_live_trades_identity_revision" in preflight
    assert "CREATE ROLE identity_repair_owner NOLOGIN NOINHERIT NOSUPERUSER" in preflight
    assert "CREATE ROLE identity_repair_executor NOLOGIN NOINHERIT NOSUPERUSER" in preflight
    assert "CREATE ROLE identity_repair_intent NOLOGIN NOINHERIT NOSUPERUSER" in preflight
    assert "CREATE ROLE identity_repair_manager NOLOGIN INHERIT NOSUPERUSER" in preflight
    assert "IF NOT EXISTS (SELECT 1 FROM pg_roles" not in preflight


def test_forward_migration_proves_legacy_index_before_replacing_it() -> None:
    sql = _sql()
    preflight = sql.split("-- Journal scope and optimistic-concurrency revision.", 1)[0]
    assert "refusing migration 58: legacy open-trade index is absent or mismatched" in preflight
    assert "i.indnatts = 3" in preflight
    assert "i.indnkeyatts = 3" in preflight
    assert "NOT i.indisprimary" in preflight
    assert "am.amname = 'btree'" in preflight
    assert "i.indoption[0] = 0" in preflight
    assert "i.indoption[1] = 0" in preflight
    assert "i.indoption[2] = 0" in preflight
    assert "opc_strategy.opcname = 'text_ops'" in preflight
    assert "opc_symbol.opcname = 'text_ops'" in preflight
    assert "opc_pos_dir.opcname = 'int4_ops'" in preflight
    assert "pg_get_indexdef(i.indexrelid, 1, TRUE) = 'strategy_id'" in preflight
    assert "pg_get_indexdef(i.indexrelid, 2, TRUE) = 'symbol'" in preflight
    assert "pg_get_indexdef(i.indexrelid, 3, TRUE) = 'pos_dir'" in preflight
    assert "pg_get_expr(i.indpred, i.indrelid, TRUE)" in preflight
    assert "refusing migration 58: unsupported identity-scope legacy index exists" in preflight
    assert "DROP INDEX uniq_live_trades_open;" in sql
    assert "DROP INDEX IF EXISTS uniq_live_trades_open;" not in sql
    assert "DROP INDEX IF EXISTS idx_live_trades_identity_scope_open;" not in sql


def test_default_off_control_insert_cannot_preserve_a_preexisting_enabled_row() -> None:
    sql = _sql()
    assert (
        "INSERT INTO reconciliation_identity_repair_control "
        "(singleton, auto_enqueue_enabled)\nVALUES (TRUE, FALSE);"
    ) in sql
    control_insert = sql.split(
        "INSERT INTO reconciliation_identity_repair_control",
        1,
    )[1].split("-- Dedicated command identity.", 1)[0]
    assert "ON CONFLICT" not in control_insert


def test_rollback_requires_exact_migration_ledger_and_absent_legacy_index() -> None:
    sql = _sql()
    rollback = ROLLBACK.read_text()
    checksum = re.search(
        r"58_reconciliation_identity_repair\.sql', '([0-9a-f]{32})'",
        sql,
    )
    assert checksum
    assert f"expected_migration_checksum CONSTANT TEXT := '{checksum.group(1)}'" in rollback
    assert "refusing rollback: migration 58 ledger ownership is absent or mismatched" in rollback
    assert "refusing rollback: legacy index name is already occupied" in rollback
    assert "CREATE UNIQUE INDEX uniq_live_trades_open" in rollback
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uniq_live_trades_open" not in rollback


def test_rollback_requires_exact_terminal_repair_audit_chain() -> None:
    rollback = ROLLBACK.read_text()
    assert "broken_terminal_audit_chain" in rollback
    assert "identity_rebind_committed" in rollback
    assert "verification_verified" in rollback
    assert "a.candidate_version = r.candidate_version" in rollback
    assert "a.command_id = r.repair_command_id" in rollback
    assert "a.evidence_snapshot_hash = r.evidence_snapshot_hash" in rollback
    assert "a.after_snapshot IS NOT DISTINCT FROM r.repair_after_snapshot" in rollback
    assert "verification.created_at >= committed.created_at" in rollback
    assert "verification.created_at >= r.repair_committed_at" in rollback
    assert "verification.id > committed.id" in rollback
    assert "verification.detail->>'verification_state' = 'verified'" in rollback
    assert "verification.detail->>'verification_outcome' = 'verified'" in rollback
    assert (
        "verification.detail->'readiness_receipt'->>'committed_position_id'\n"
        "                                    = committed.after_snapshot->>'cache_position_id'"
    ) in rollback
    assert (
        "verification.detail->'verification_result'->>'repair_id'\n"
        "                                    = r.id::TEXT"
    ) in rollback
    assert (
        "verification.detail->'verification_result'->>'candidate_version'\n"
        "                                    = r.candidate_version::TEXT"
    ) in rollback
    assert "refusing rollback: repaired candidate audit chain is incomplete or ambiguous" in rollback


def test_legacy_scope_unknown_is_hard_blocked_and_feature_tables_have_least_privilege() -> None:
    sql = _sql()
    assert "legacy_scope_incomplete" in sql
    assert "rejected_hard_blocker" in sql
    assert "__unknown__" not in sql
    candidate = _candidate_table_sql()
    assert re.search(r"^\s*account_id\s+TEXT,", candidate, re.MULTILINE)
    assert re.search(r"^\s*position_mode\s+TEXT,", candidate, re.MULTILINE)
    assert "scope_complete = COALESCE((" in candidate
    assert "journal_identity_revision IS NOT NULL" in candidate
    assert "NOT scope_complete" in candidate
    assert "UNIQUE NULLS NOT DISTINCT" in sql
    assert "account_id IS NOT DISTINCT FROM p_account_id" in sql
    assert "position_mode IS NOT DISTINCT FROM p_position_mode" in sql
    assert "REVOKE UPDATE, DELETE ON reconciliation_identity_repair_observations" in sql
    assert "REVOKE UPDATE, DELETE ON reconciliation_identity_repair_audit" in sql


def test_rollback_fails_closed_for_nonterminal_work_and_never_rebinds_a_journal() -> None:
    sql = ROLLBACK.read_text()
    assert "58_reconciliation_identity_repair.sql" in "\n".join(sql.splitlines()[:5])
    assert "nonterminal reconciliation identity-repair candidate" in sql
    assert "RAISE EXCEPTION" in sql
    assert "rebind_position_identity" in sql
    assert "status IN ('pending', 'processing')" in sql
    assert "UPDATE live_trades SET nt_position_id" not in sql
    assert "DROP TABLE IF EXISTS reconciliation_identity_repairs" in sql
    assert "legacy open-trade uniqueness would collide" in sql
    assert "GROUP BY strategy_id, symbol, pos_dir" in sql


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
        "trg_reconciliation_identity_repair_lifecycle_audit",
        "trg_reconciliation_identity_repair_observations_append_only",
        "trg_reconciliation_identity_repair_audit_append_only",
    ):
        assert rollback.index(f"DROP TRIGGER IF EXISTS {trigger}") < table_drop
    for function in (
        "lock_reconciliation_identity_repair_candidate_scope",
        "lock_reconciliation_identity_repair_scope",
        "reconciliation_identity_repair_reject_mutation",
        "append_reconciliation_identity_repair_lifecycle_audit",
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
