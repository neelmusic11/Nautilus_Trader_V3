from __future__ import annotations

import re
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "postgres/init/58_reconciliation_identity_repair.sql"
STRATEGY_TEMPLATE = ROOT / "strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example"
STRATEGY_README = ROOT / "strategies.d/README.md"
ROLLBACK = ROOT / "postgres/rollback/58_reconciliation_identity_repair.rollback.sql"
COMPOSE = ROOT / "docker-compose.yml"
PROVISION = ROOT / "scripts/provision-db-credentials.sh"


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _function(name: str) -> str:
    sql = _sql()
    match = re.search(
        rf"CREATE OR REPLACE FUNCTION {name}\([\s\S]+?\n\$\$;",
        sql,
    )
    assert match, f"missing {name}"
    return match.group(0)


def test_manager_role_is_dedicated_nonlogin_capability_until_provisioned():
    sql = _sql()
    assert "CREATE ROLE identity_repair_manager NOLOGIN INHERIT" in sql
    assert "GRANT identity_repair_intent TO identity_repair_manager" in sql
    assert "GRANT CONNECT ON DATABASE nt_trading TO identity_repair_manager" in sql
    assert "GRANT USAGE ON SCHEMA public TO identity_repair_manager" in sql
    assert "GRANT identity_repair_executor TO identity_repair_manager" not in sql
    assert "GRANT identity_repair_owner TO identity_repair_manager" not in sql


def test_manager_reads_only_through_bounded_security_definer_model():
    sql = _sql()
    function = _function("read_reconciliation_identity_repair_model")
    assert "RETURNS JSONB" in function
    assert "SECURITY DEFINER" in function
    assert "SET search_path = pg_catalog, public, pg_temp" in function
    assert "p_limit < 1 OR p_limit > 200" in function
    assert "contract_version" in function
    assert "auto_enqueue_enabled" in function
    assert function.count("AND command_row.command_id IS NULL") == 2
    assert function.count("AND c.identity_repair_version = r.candidate_version") == 3
    assert function.count("'journal_cache_position_id', r.journal_cache_position_id") == 2
    assert function.count("'journal_position_mode_source', r.journal_position_mode_source") == 2
    assert "'journal_quantity', r.journal_quantity" in function
    assert "'journal_entry_price', r.journal_entry_price" in function
    assert "'readiness_evidence_received_at', r.readiness_evidence_received_at" in function
    assert "'evidence_checks', r.evidence_checks" in function
    assert "readiness_receipt->>'freshness_ns'" not in function
    assert "last_seen_at - r.readiness_evidence_received_at" not in function
    assert "'readiness_receipt'," not in function
    assert "'first_readiness_receipt'," not in function
    assert "'repair_readiness_receipt'," not in function
    assert "GRANT EXECUTE ON FUNCTION read_reconciliation_identity_repair_model(" in sql
    assert ") TO identity_repair_intent;" in sql
    for table in (
        "reconciliation_identity_repairs",
        "reconciliation_identity_repair_observations",
        "reconciliation_identity_repair_audit",
        "reconciliation_identity_repair_control",
    ):
        assert f"GRANT SELECT ON {table} TO identity_repair_manager" not in sql


def test_manual_intent_allows_only_default_off_with_exact_evidence():
    function = _function("create_reconciliation_identity_repair_command")
    approval = function.index("operator_repair_approved")
    command = function.index("INSERT INTO nui_commands")
    assert approval < command
    assert "unexpected identity-repair decision reason" in function
    assert "automatic_enqueue_disabled" in function
    assert "quantity_tolerance_review" not in function
    assert "entry_price_tolerance_review" not in function
    assert "INSERT INTO reconciliation_identity_repair_audit" in function
    assert "operator_repair_approved" in function
    assert "UPDATE reconciliation_identity_repairs" not in function
    assert "operator_approved_soft_block" not in function
    assert "'approved_reason_codes', candidate.decision_reason_codes" in function
    assert "proposed_position_id" not in function


def test_apply_requires_exact_immutable_operator_approval_audit():
    function = _function("apply_reconciliation_identity_repair")
    assert "approval.event_type = 'operator_repair_approved'" in function
    assert "approval.candidate_version = candidate.candidate_version" in function
    assert "approval.evidence_snapshot_hash = candidate.evidence_snapshot_hash" in function
    assert "approval.actor = p_actor" in function
    assert "operator_approved_soft_block" not in function


def test_manager_secret_and_role_are_staged_but_not_shared_with_admin_pool():
    compose = COMPOSE.read_text(encoding="utf-8")
    provision = PROVISION.read_text(encoding="utf-8")
    assert "identity_repair_manager_dsn:" in compose
    assert "IDENTITY_REPAIR_MANAGER_DSN_FILE: /run/secrets/identity_repair_manager_dsn" in compose
    assert "identity_repair_manager|identity_repair_manager_dsn|" in provision
    assert "trading_ops_dsn" not in next(
        line for line in provision.splitlines() if line.strip().startswith('"identity_repair_manager|')
    )


def test_executor_secret_is_provisioned_as_a_distinct_unmounted_capability():
    compose = COMPOSE.read_text(encoding="utf-8")
    provision = PROVISION.read_text(encoding="utf-8")
    assert "pg_identity_repair_executor_dsn:" in compose
    assert (
        "file: ./secrets/pg_identity_repair_executor_dsn.secret"
        in compose
    )
    executor = next(
        line for line in provision.splitlines()
        if line.strip().startswith('"identity_repair_executor|')
    )
    assert "|pg_identity_repair_executor_dsn|" in executor
    assert "trading_ops_dsn" not in executor

    manager = yaml.safe_load(compose)["services"]["manager"]
    assert "pg_identity_repair_executor_dsn" not in manager["secrets"]
    assert "IDENTITY_REPAIR_EXECUTOR_DSN_FILE" not in manager["environment"]


def test_executor_secret_is_documented_as_a_futures_only_overlay_opt_in():
    template = STRATEGY_TEMPLATE.read_text(encoding="utf-8")
    readme = STRATEGY_README.read_text(encoding="utf-8")

    assert "# IDENTITY_REPAIR_EXECUTOR_DSN_FILE:" in template
    assert "# - pg_identity_repair_executor_dsn" in template
    assert "audited Binance Futures overlays only" in readme
    assert "fail closed" in readme


def test_manager_intent_role_has_no_candidate_disposition_capability():
    sql = _sql()
    grant = "GRANT EXECUTE ON FUNCTION transition_reconciliation_identity_repair_lifecycle("
    assert grant not in sql


def test_rollback_removes_read_function_and_manager_role_in_dependency_order():
    rollback = ROLLBACK.read_text(encoding="utf-8")
    function = rollback.index(
        "DROP FUNCTION IF EXISTS read_reconciliation_identity_repair_model(BIGINT, INTEGER, INTEGER)"
    )
    intent = rollback.index("DROP ROLE IF EXISTS identity_repair_intent")
    manager = rollback.index("DROP ROLE IF EXISTS identity_repair_manager")
    assert function < manager < intent
    assert rollback.index(
        "REVOKE CONNECT ON DATABASE nt_trading FROM identity_repair_manager"
    ) < manager
    assert rollback.index(
        "REVOKE USAGE ON SCHEMA public FROM identity_repair_manager"
    ) < manager
    assert rollback.index(
        "REVOKE identity_repair_intent FROM identity_repair_manager"
    ) < manager
