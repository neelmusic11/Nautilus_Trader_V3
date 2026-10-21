from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNBOOK = ROOT / "docs/sys_docs/runbooks/reconciliation-identity-repair-operator.md"
ROUTER = ROOT / "nui/manager/routers/identity_repairs.py"
UI_DATA = ROOT / "nui/manager/static/v3/data/nt_data.js"


def test_operator_runbook_records_isolated_runtime_evidence_and_remaining_gates():
    text = RUNBOOK.read_text(encoding="utf-8")
    for required in (
        "Automatic enqueue remains off",
        "SELECT filename, checksum FROM schema_migrations",
        "identity_repair_manager_dsn.secret",
        "read_reconciliation_identity_repair_model",
        "create_reconciliation_identity_repair_command",
        "actual fresh actor process",
        "production-shaped 01–57 schema",
        "`identity_repair_manager` PostgreSQL login",
        "Automatic enqueue remained false",
        "Read-only live-stack validation",
        "reviewed rollout/rollback approval",
        "explicit operator release approval",
    ):
        assert required in text


def test_operator_runbook_distinguishes_queued_proof_from_repaired_state():
    text = RUNBOOK.read_text(encoding="utf-8")
    assert "Fresh proof queued is not a repaired state" in text
    assert "pending_verification" in text
    assert "manual_review_required" in text
    assert "operator_repaired" in text
    assert "verification_failed" in text
    assert "nui_commands" in text
    assert "reconciliation_identity_repair_audit" in text


def test_operator_runbook_has_fail_closed_rollback_refusal_conditions():
    text = RUNBOOK.read_text(encoding="utf-8")
    assert "Rollback refusal" in text
    assert "active rebind_position_identity commands" in text
    assert "complete-scope open rows" in text
    assert "Stop and escalate" in text


def test_operator_runbook_preflight_uses_current_control_schema_columns():
    text = RUNBOOK.read_text(encoding="utf-8")
    for column in (
        "approved_dry_run_digest",
        "reviewed_by",
        "reviewed_at",
        "enabled_by",
        "enabled_at",
    ):
        assert column in text
    for stale_column in (
        "enablement_reviewed_at",
        "enablement_reviewed_by",
        "dry_run_evidence_hash",
    ):
        assert stale_column not in text


def test_operator_runbook_requires_exact_quantity_and_price_until_policy_exists():
    text = RUNBOOK.read_text(encoding="utf-8")
    assert "Every invariant evidence check must pass" in text
    assert "quantity_matches" in text
    assert "entry_price_matches" in text
    assert "must both pass" in text
    assert "Database-enforced tolerance policy is deferred" in text
    assert "Confirm every displayed evidence check passes" not in text


def test_operator_runbook_records_live_stack_no_go_and_ordered_rollout_gates():
    text = RUNBOOK.read_text(encoding="utf-8")
    for required in (
        "highest applied migration is 55",
        "56_terminal_kill_latch.sql",
        "57_restart_drawdown_baselines.sql",
        "58_reconciliation_identity_repair.sql",
        "`nt-v3-redis` is stopped",
        "Do not restart or recreate it as part of this feature",
        "39 open `live_trades` rows",
        "no automatic backfill",
        "Current decision: **NO-GO**",
        "Phase A — platform recovery",
        "Phase B — schema catch-up rehearsal",
        "Phase C — migration-58 maintenance window",
        "Phase D — application rollout",
        "Phase E — read-only observation",
        "Automatic enqueue remains `FALSE`",
    ):
        assert required in text


def test_manager_surface_has_no_auto_enqueue_mutation_endpoint_or_payload():
    router = ROUTER.read_text(encoding="utf-8")
    data = UI_DATA.read_text(encoding="utf-8")
    assert "auto_enqueue_enabled" not in router
    assert "reconciliation_identity_repair_control" not in router
    assert "auto_enqueue_enabled:" not in data
    assert "/auto-enqueue" not in data
