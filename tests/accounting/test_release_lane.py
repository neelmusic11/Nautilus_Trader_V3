import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess


def test_phase1_plan_is_explicitly_scoped(repo_root: Path) -> None:
    lane = repo_root / "scripts" / "test-accounting-release.sh"
    assert lane.is_file(), "the dedicated accounting release lane is missing"

    result = subprocess.run(
        ["bash", str(lane), "--list", "phase1"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "tests/accounting" in result.stdout
    assert "tests/migration" not in result.stdout
    assert "python3 -m pytest nautilus_core" not in result.stdout
    assert "nautilus_core/tests/unit_tests/accounting" in result.stdout
    assert "NT_CORE_BUILD_MODE=local" in result.stdout


def test_phase2_plan_is_explicitly_scoped(repo_root: Path) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase2"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    for section in (
        "phase2-schema",
        "phase2-ledger",
        "phase2-reset-restart",
        "phase2-calendar",
        "phase2-rebuild-reconciliation",
        "phase2-reuse-do-not-create",
        "phase2-ui-screenshot-chain",
    ):
        assert section in result.stdout
    for test_path in (
        "tests/accounting/test_012_accounting_journal.py",
        "tests/accounting/test_futures_ledger.py",
        "tests/accounting/test_spot_ledger.py",
        "tests/accounting/test_rounding_and_compensation.py",
        "tests/accounting/test_binance_cashflow_sources.py",
        "tests/accounting/test_accounting_reset_api.py",
        "tests/accounting/test_restart_same_epoch.py",
        "tests/accounting/test_risk_calendar.py",
        "tests/accounting/test_observation_coordinator.py",
        "tests/accounting/test_release_lane.py",
        "tests/ui/accounting_*.spec.js",
        "tests/ui/identity_repair*_manager.spec.js",
    ):
        assert test_path in result.stdout
    assert "hard_do_not_create_registry" in result.stdout
    assert "designated_reuse_seams_remain_canonical" in result.stdout


def test_phase2_evidence_marks_authorization_gates_not_exercised(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    env = os.environ.copy()
    env.pop("STRATEGIES_REPO", None)
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path),
        ACCOUNTING_RELEASE_INJECT_FAIL_SECTION="phase2-schema",
        ACCOUNTING_RELEASE_UTC="2026-10-28T12:00:00Z",
        STRATEGIES_COMMIT="b0879799c264a592bfa0c3d18786173dfd56706f",
    )
    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase2"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 97
    evidence = next((tmp_path / "phase2").glob("*.md")).read_text()
    assert "Demo accounting reset: `NOT EXERCISED (authorization-gated)`" in evidence
    assert "Operator canary: `NOT EXERCISED (authorization-gated)`" in evidence
    assert "Soak: `NOT EXERCISED (out of scope)`" in evidence
    assert "Runner build mode: `not-participating`" in evidence
    assert "outside Phase 2 selection; no additional exclusion" in evidence
    assert "Strategy section: `SKIP (reference-only; STRATEGIES_REPO not set)`" in evidence
    assert "Result: `FAIL (exit 97)`" in evidence


def test_unknown_phase_is_rejected(repo_root: Path) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "phase-does-not-exist"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "unknown accounting release phase" in result.stderr.lower()


def test_failed_child_propagates_and_stamps_evidence(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    env = os.environ.copy()
    env.pop("STRATEGIES_REPO", None)
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path),
        ACCOUNTING_RELEASE_INJECT_FAIL_SECTION="manager-sdk-schema",
        ACCOUNTING_RELEASE_UTC="2026-10-26T20:00:00Z",
        STRATEGIES_COMMIT="b0879799c264a592bfa0c3d18786173dfd56706f",
    )
    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 97
    artifacts = list((tmp_path / "phase1").glob("*.md"))
    assert len(artifacts) == 1
    evidence = artifacts[0].read_text()
    assert f"NT-V3 commit: `{_git_head(repo_root)}`" in evidence
    assert (
        "Strategies reference-only commit: "
        "`b0879799c264a592bfa0c3d18786173dfd56706f`" in evidence
    )
    assert "not exercised" in evidence
    assert "UTC run time: `2026-10-26T20:00:00Z`" in evidence
    assert (
        "Exact command: `bash ./scripts/test-accounting-release.sh phase1`" in evidence
    )
    assert "Result: `FAIL (exit 97)`" in evidence
    assert "Image revision: `not-participating`" in evidence


def test_evidence_records_non_normalized_invocation(
    repo_root: Path, tmp_path: Path
) -> None:
    env = os.environ.copy()
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path),
        ACCOUNTING_RELEASE_INJECT_FAIL_SECTION="manager-sdk-schema",
        ACCOUNTING_RELEASE_UTC="2026-10-26T20:01:00Z",
    )
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 97
    artifact = next((tmp_path / "phase1").glob("*.md"))
    assert (
        "Exact command: `bash scripts/test-accounting-release.sh phase1`"
        in artifact.read_text()
    )


def test_evidence_waits_for_trailing_child_output(
    repo_root: Path, tmp_path: Path
) -> None:
    env = os.environ.copy()
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path),
        ACCOUNTING_RELEASE_INJECT_FAIL_SECTION="manager-sdk-schema",
        ACCOUNTING_RELEASE_INJECT_TRAILING_LINES="500",
        ACCOUNTING_RELEASE_UTC="2026-10-26T20:02:00Z",
    )
    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 97
    evidence = next((tmp_path / "phase1").glob("*.md")).read_text()
    trailing_line = "trailing-child-line-0500"
    assert trailing_line in evidence
    assert evidence.index(trailing_line) < evidence.index("```\n\n- Result:")


def test_evidence_fails_when_tee_cannot_persist_output(
    repo_root: Path, tmp_path: Path
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real_tee = shutil.which("tee")
    assert real_tee is not None
    for command in ("python3", "docker", "npx"):
        shim = bin_dir / command
        shim.write_text("#!/usr/bin/env bash\nexit 0\n")
        shim.chmod(0o755)
    tee_shim = bin_dir / "tee"
    tee_shim.write_text("#!/usr/bin/env bash\n" '"$REAL_TEE" "$@"\n' "exit 41\n")
    tee_shim.chmod(0o755)
    env = os.environ.copy()
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path / "evidence"),
        ACCOUNTING_RELEASE_UTC="2026-10-26T20:02:30Z",
        PATH=f"{bin_dir}:{env['PATH']}",
        REAL_TEE=real_tee,
    )
    env.pop("STRATEGIES_REPO", None)
    env.pop("STRATEGIES_COMMIT", None)

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 41
    evidence = next((tmp_path / "evidence/phase1").glob("*.md")).read_text()
    assert "Result: `FAIL (exit 41)`" in evidence
    assert "Result: `PASS`" not in evidence


def test_semantic_registry_auditor_catches_normally_named_duplicates(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    coordinator = tmp_path / "ops/accounting-coordinator/observer.py"
    coordinator.parent.mkdir(parents=True)
    coordinator.write_text(
        "EXTERNAL_ORDER_CLAIMS = {}\n"
        "FUTURES_ORDER_PATH = '/fapi/' + 'v1/order'\n"
        "COMMAND_HANDLERS = {'accounting_evidence_order': 'handler'}\n"
        "class BinanceExecutionClient:\n    pass\n"
    )
    ui = tmp_path / "nui/manager/static/v3/accounting.js"
    ui.parent.mkdir(parents=True)
    ui.write_text(
        "const accountState = createStore();\n"
        "const riskOverview = createDashboard();\n"
        "const accountRefresh = new Poller();\n"
        "const protectedActions = createConfirmationFramework();\n"
        "const messages = new EventEmitter();\n"
    )

    violations = "\n".join(auditor(tmp_path))
    for expected in (
        "external-order claim registry",
        "Binance Futures execution/mutation client",
        "accounting-only order command",
        "account/risk store",
        "account/risk dashboard",
        "account/risk poller",
        "confirmation framework",
        "notification/event bus",
    ):
        assert expected in violations


def test_semantic_registry_scans_runtime_outside_nui_and_ops(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "runner/accounting_runtime.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text("class BinanceFuturesMutationClient:\n    pass\n")

    violations = "\n".join(auditor(tmp_path))
    assert "Binance Futures execution/mutation client" in violations
    assert "runner/accounting_runtime.py" in violations


def test_semantic_registry_scans_tracked_runtime_under_data_directory(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime_paths = (
        "services/data/client.py",
        "nautilus_core/nautilus_trader/data/accounting_client.py",
        "tools/accounting_client.py",
        "services/generated/accounting_client.py",
    )
    for relative in runtime_paths:
        runtime = tmp_path / relative
        runtime.parent.mkdir(parents=True, exist_ok=True)
        runtime.write_text("class BinanceFuturesMutationClient:\n    pass\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", *runtime_paths], cwd=tmp_path, check=True)

    violations = "\n".join(auditor(tmp_path))
    assert "Binance Futures execution/mutation client" in violations
    for relative in runtime_paths:
        assert relative in violations


def test_semantic_registry_scans_cython_runtime_definitions(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "services/data/accounting_client.pyx"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(
        "cdef class BinanceFuturesMutationClient:\n"
        "    pass\n"
        "cdef dict EXTERNAL_ORDER_CLAIM_REGISTRY = {}\n"
        "cpdef handle_accounting_order_command():\n"
        "    pass\n"
    )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "add", "services/data/accounting_client.pyx"],
        cwd=tmp_path,
        check=True,
    )

    violations = "\n".join(auditor(tmp_path))
    assert "Binance Futures execution/mutation client" in violations
    assert "external-order claim registry" in violations
    assert "accounting-only order command" in violations


def test_semantic_registry_rejects_accounting_order_post_command(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "services/api.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(
        '@router.post("/accounting/orders")\n'
        "def create_accounting_order():\n"
        "    return {}\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "accounting-only order command" in violations
    assert "services/api.py" in violations


def test_semantic_registry_combines_router_prefix_with_command_route(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "services/accounting_api.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(
        "from fastapi import APIRouter\n"
        'router = APIRouter(prefix="/accounting")\n'
        '@router.post("/orders")\n'
        "def create_order():\n"
        "    return {}\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "accounting-only order command" in violations
    assert "/accounting/orders" in violations


def test_semantic_registry_detects_contextual_external_order_owners(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "services/ownership.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(
        "OWNERS = {}\n"
        "def claim(external_order_id, strategy_id):\n"
        "    OWNERS[external_order_id] = strategy_id\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "external-order claim registry" in violations
    assert "services/ownership.py" in violations


def test_semantic_registry_detects_natural_binance_signer(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "services/binance_signing.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text("def sign_binance_request(payload):\n" "    return payload\n")

    violations = "\n".join(auditor(tmp_path))
    assert "Binance signer" in violations
    assert "services/binance_signing.py" in violations


def test_semantic_registry_detects_accounting_database_client(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "ops/accounting-coordinator/storage.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text("class AccountingDatabaseClient:\n    pass\n")

    violations = "\n".join(auditor(tmp_path))
    assert "DB framework" in violations
    assert "ops/accounting-coordinator/storage.py" in violations


def test_semantic_registry_rejects_duplicate_accounting_runtime_frameworks(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "services/accounting_runtime.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(
        "class AccountingBinanceSigner:\n    pass\n"
        "class AccountingBinanceHttpTransport:\n    pass\n"
        "class AccountingBinanceCredentialReader:\n    pass\n"
        "class AccountingEndpointWrapper:\n    pass\n"
        "class AccountingDsnParser:\n    pass\n"
        "class AccountingSettingsLoader:\n    pass\n"
        "class AccountingDatabaseFramework:\n    pass\n"
        '@router.get("/health")\n'
        "def accounting_health():\n    return {}\n"
        '@router.get("/account-state")\n'
        "def accounting_account_state():\n    return {}\n"
    )

    violations = "\n".join(auditor(tmp_path))
    for expected in (
        "Binance signer",
        "Binance HTTP transport",
        "Binance credential reader",
        "coordinator-local endpoint wrapper",
        "DSN parser",
        "settings loader",
        "DB framework",
        "health endpoint",
        "account read endpoint",
    ):
        assert expected in violations


def test_semantic_registry_rejects_duplicate_account_ui_frameworks(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "nui/manager/static/v3/accounting.js"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(
        "const accountingState = createStore();\n"
        "const accountingDashboard = createDashboard();\n"
        "const accountingPoller = createPoller();\n"
        "const accountingFetch = createFetchWrapper();\n"
        "const accountingModal = createModal();\n"
        "const accountingRisk = createRiskControl();\n"
    )

    violations = "\n".join(auditor(tmp_path))
    for expected in (
        "account/risk store",
        "account/risk dashboard",
        "account/risk poller",
        "account/risk fetch wrapper",
        "account/risk modal",
        "account/risk control",
    ):
        assert expected in violations


def test_schema_auditor_catches_arbitrarily_named_duplicate_registries(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    schema = tmp_path / "postgres/init/99_semantic_duplicates.sql"
    schema.parent.mkdir(parents=True)
    schema.write_text(
        "CREATE TABLE venue_assignments (\n"
        "  external_order_id TEXT NOT NULL,\n"
        "  owner_strategy_id TEXT NOT NULL,\n"
        "  claimed_at TIMESTAMPTZ NOT NULL\n"
        ");\n"
        "CREATE TABLE release_queue (\n"
        "  command_type TEXT NOT NULL CHECK "
        "(command_type = 'accounting_order_evidence'),\n"
        "  order_id TEXT NOT NULL\n"
        ");\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "external-order ownership registry schema" in violations
    assert "accounting-only order command schema" in violations


def test_schema_auditor_allows_accounting_order_event_table(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    schema = tmp_path / "postgres/init/99_accounting_order_events.sql"
    schema.parent.mkdir(parents=True)
    schema.write_text(
        "CREATE TABLE accounting_order_events (\n"
        "  id BIGSERIAL PRIMARY KEY,\n"
        "  command_type TEXT NOT NULL,\n"
        "  payload JSONB NOT NULL\n"
        ");\n"
    )

    violations = [
        violation
        for violation in auditor(tmp_path)
        if "accounting-only order command schema" in violation
    ]
    assert violations == []


def test_schema_auditor_allows_accounting_order_read_model_view(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    schema = tmp_path / "postgres/init/99_accounting_order_read_model.sql"
    schema.parent.mkdir(parents=True)
    schema.write_text(
        "CREATE VIEW accounting_order_read_model AS\n"
        "SELECT command_type, payload FROM order_events;\n"
    )

    violations = [
        violation
        for violation in auditor(tmp_path)
        if "accounting-only order command schema" in violation
    ]
    assert violations == []


def test_schema_auditor_allows_non_order_claims_table(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    schema = tmp_path / "postgres/init/99_insurance_claims.sql"
    schema.parent.mkdir(parents=True)
    schema.write_text(
        "CREATE TABLE insurance_claims (\n"
        "  claim_id BIGSERIAL PRIMARY KEY,\n"
        "  policy_id TEXT NOT NULL\n"
        ");\n"
    )

    violations = [
        violation
        for violation in auditor(tmp_path)
        if "external-order ownership registry schema" in violation
    ]
    assert violations == []


def test_schema_auditor_allows_accounting_order_command_event_view(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    schema = tmp_path / "postgres/init/99_accounting_command_events.sql"
    schema.parent.mkdir(parents=True)
    schema.write_text(
        "CREATE VIEW accounting_order_command_events AS\n"
        "SELECT command_type, payload FROM order_events;\n"
    )

    violations = [
        violation
        for violation in auditor(tmp_path)
        if "accounting-only order command schema" in violation
    ]
    assert violations == []


def test_schema_auditor_rejects_accounting_command_in_canonical_queue(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    schema = tmp_path / "postgres/init/99_nui_commands_duplicate.sql"
    schema.parent.mkdir(parents=True)
    schema.write_text(
        "CREATE TABLE nui_commands (\n"
        "  id BIGSERIAL PRIMARY KEY,\n"
        "  accounting_order_command TEXT NOT NULL\n"
        ");\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "accounting-only order command schema" in violations
    assert "nui_commands" in violations


def test_schema_auditor_rejects_sql_alter_accounting_command_persistence(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    schema = tmp_path / "postgres/init/99_alter_nui_commands.sql"
    schema.parent.mkdir(parents=True)
    schema.write_text(
        "ALTER TABLE nui_commands\n"
        "  ADD COLUMN accounting_evidence_command TEXT;\n"
        "ALTER TABLE nui_commands\n"
        "  ADD CONSTRAINT chk_accounting_evidence_command\n"
        "  CHECK (command <> 'accounting_evidence');\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "accounting-only order command schema" in violations
    assert "99_alter_nui_commands.sql" in violations


def test_schema_auditor_rejects_alembic_accounting_command_mutations(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    migration = tmp_path / "alembic/versions/999_accounting_command.py"
    migration.parent.mkdir(parents=True)
    migration.write_text(
        "def upgrade():\n"
        "    op.add_column('nui_commands', "
        "sa.Column('accounting_evidence_command', sa.Text()))\n"
        "    op.create_check_constraint(\n"
        "        'chk_accounting_evidence_command', 'nui_commands',\n"
        "        \"command <> 'accounting_evidence'\",\n"
        "    )\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "accounting-only order command schema" in violations
    assert "999_accounting_command.py" in violations


def test_accounting_order_observations_are_allowed_but_commands_are_not(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "ops/accounting_observer.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(
        "class AccountingOrderEvent:\n    pass\n"
        "def observe_accounting_orders():\n    return []\n"
        "ACCOUNTING_ORDER_READ_MODEL = {}\n"
    )
    allowed_violations = [
        violation
        for violation in auditor(tmp_path)
        if "accounting-only order command" in violation
    ]
    assert allowed_violations == []

    runtime.write_text(
        "COMMAND_HANDLERS = {'accounting_evidence_order': "
        "'handle_accounting_evidence_order_command'}\n"
        "def handle_accounting_evidence_order_command():\n    pass\n"
    )
    forbidden_violations = [
        violation
        for violation in auditor(tmp_path)
        if "accounting-only order command" in violation
    ]
    assert forbidden_violations


def test_accounting_evidence_command_registration_is_rejected_without_order_token(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "services/accounting_commands.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text("COMMAND_HANDLERS = {'accounting_evidence': 'handler'}\n")

    violations = "\n".join(auditor(tmp_path))
    assert "accounting-only order command" in violations
    assert "accounting_evidence" in violations


def test_accounting_order_command_type_is_rejected(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    runtime = tmp_path / "services/accounting_commands.py"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(
        "class CommandType:\n"
        "    ACCOUNTING_EVIDENCE_ORDER = 'accounting_evidence_order'\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "accounting-only order command" in violations
    assert "CommandType.ACCOUNTING_EVIDENCE_ORDER" in violations


def test_coordinator_reuse_auditor_requires_real_imports(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_accounting_reuse")
    coordinator = tmp_path / "ops/accounting-coordinator/observer.py"
    coordinator.parent.mkdir(parents=True)
    coordinator.write_text(
        '"""Mentions nui.sdk.venue_binance, nui.sdk.dsn and nui.sdk.settings."""\n'
        "def local_signer():\n    pass\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "must import nui.sdk.venue_binance" in violations
    assert "must import nui.sdk.dsn" in violations
    assert "must import nui.sdk.settings" in violations
    assert "local signer/transport/DSN/settings owner" in violations

    coordinator.write_text(
        "from nui.sdk import dsn, settings, venue_binance\n"
        "def observe():\n    return venue_binance, dsn, settings\n"
    )
    coordinator_violations = [
        violation
        for violation in auditor(tmp_path)
        if "ops/accounting-coordinator/observer.py" in violation
    ]
    assert coordinator_violations == []


def test_coordinator_reuse_allows_imports_split_by_call_site(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_accounting_reuse")
    coordinator = tmp_path / "ops/accounting-coordinator"
    coordinator.mkdir(parents=True)
    (coordinator / "binance_reader.py").write_text(
        "from nui.sdk import venue_binance\n"
        "def observe():\n"
        "    return venue_binance.fetch_account()\n"
    )
    (coordinator / "config.py").write_text(
        "from nui.sdk import dsn, settings\n"
        "def load():\n"
        "    return dsn.resolve_dsn('trading_ops'), settings.Settings()\n"
    )

    coordinator_violations = [
        violation
        for violation in auditor(tmp_path)
        if "accounting-coordinator" in violation
    ]
    assert coordinator_violations == []


def test_coordinator_reuse_checks_imports_at_actual_call_sites(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_accounting_reuse")
    coordinator = tmp_path / "ops/accounting-coordinator"
    coordinator.mkdir(parents=True)
    (coordinator / "imports.py").write_text(
        "from nui.sdk import dsn, settings, venue_binance\n"
    )
    (coordinator / "reader.py").write_text(
        "def observe():\n" "    return venue_binance.fetch_account()\n"
    )
    (coordinator / "config.py").write_text(
        "def load():\n"
        "    return dsn.resolve_dsn('trading_ops'), settings.Settings()\n"
    )

    violations = "\n".join(auditor(tmp_path))
    assert "reader.py Binance call site must import nui.sdk.venue_binance" in violations
    assert "config.py DSN call site must import nui.sdk.dsn" in violations
    assert "config.py Settings call site must import nui.sdk.settings" in violations


def test_reuse_auditor_catches_duplicate_profit_endpoint(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    auditor = _boundary_auditor(repo_root, "audit_accounting_reuse")
    route_sources = {
        "diagnostics.py": '@router.get("/account-state")\ndef account_state():\n    pass\n',
        "reports.py": '@router.get("/reports/capital-summary")\ndef capital():\n    pass\n',
        "strategies.py": (
            '@router.get("/strategies/{sid}/profit")\ndef profit():\n    pass\n'
            '@router.get("/strategies/{sid}/profit_all")\ndef profit_all():\n    pass\n'
        ),
        "duplicate.py": '@router.get("/strategies/{sid}/profit")\ndef duplicate():\n    pass\n',
    }
    route_root = tmp_path / "nui/manager/routers"
    route_root.mkdir(parents=True)
    for name, source in route_sources.items():
        (route_root / name).write_text(source)

    violations = "\n".join(auditor(tmp_path))
    assert "canonical route owner mismatch for /strategies/{sid}/profit" in violations


def test_strategy_checkout_commit_mismatch_fails_before_lane(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    actual_sha = _init_git_repo(strategies_repo)
    expected_sha = "0" * 40
    assert actual_sha != expected_sha
    env = os.environ.copy()
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path / "evidence"),
        ACCOUNTING_RELEASE_INJECT_FAIL_SECTION="manager-sdk-schema",
        STRATEGIES_REPO=str(strategies_repo),
        STRATEGIES_COMMIT=expected_sha,
    )

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert expected_sha in result.stderr
    assert actual_sha in result.stderr
    assert "does not match" in result.stderr
    assert "injecting deliberate test failure" not in result.stdout


def test_strategy_commit_without_checkout_is_reference_only(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    reference_sha = "b0879799c264a592bfa0c3d18786173dfd56706f"
    env = os.environ.copy()
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path),
        ACCOUNTING_RELEASE_INJECT_FAIL_SECTION="manager-sdk-schema",
        ACCOUNTING_RELEASE_UTC="2026-10-26T20:03:00Z",
        STRATEGIES_COMMIT=reference_sha,
    )
    env.pop("STRATEGIES_REPO", None)

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 97
    evidence = next((tmp_path / "phase1").glob("*.md")).read_text()
    assert f"Strategies reference-only commit: `{reference_sha}`" in evidence
    assert "not exercised" in evidence
    assert "Strategy section: `SKIP" in evidence


def test_strategy_checkout_must_be_clean_immediately_before_tests(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    initial_sha = _init_git_repo(strategies_repo)
    (strategies_repo / "README.md").write_text("dirty strategy fixture\n")
    env = _fast_lane_env(tmp_path, strategies_repo)

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Strategies checkout must be clean before tests" in output
    assert "injecting deliberate test failure in vendored-core-build" not in output
    evidence = next((tmp_path / "evidence/phase1").glob("*.md")).read_text()
    assert f"Strategies initial reference commit: `{initial_sha}`" in evidence
    assert "Strategies tested commit: `not-exercised`" in evidence
    assert "Strategy section: `DIRTY" in evidence


def test_strategy_status_error_before_tests_is_unverified(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    _init_git_repo(strategies_repo)
    env = _fast_lane_env(tmp_path, strategies_repo, status_error_on_call=1)

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Unable to verify Strategies checkout status before tests" in output
    assert "injecting deliberate test failure in vendored-core-build" not in output
    evidence = next((tmp_path / "evidence/phase1").glob("*.md")).read_text()
    assert "Strategies tested commit: `not-exercised`" in evidence
    assert "Strategy section: `UNVERIFIED" in evidence


def test_strategy_head_change_before_tests_fails_binding(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    initial_sha = _init_git_repo(strategies_repo)
    env = _fast_lane_env(tmp_path, strategies_repo, change_on_git_call=2)

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Strategies checkout HEAD changed before tests" in output
    assert initial_sha in output
    evidence = next((tmp_path / "evidence/phase1").glob("*.md")).read_text()
    assert "Strategies tested commit: `not-exercised`" in evidence
    assert "Strategy section: `UNSTABLE" in evidence


def test_strategy_head_change_after_tests_fails_binding(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    initial_sha = _init_git_repo(strategies_repo)
    env = _fast_lane_env(tmp_path, strategies_repo, change_on_git_call=3)

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Strategies checkout HEAD changed during tests" in output
    assert initial_sha in output
    evidence = next((tmp_path / "evidence/phase1").glob("*.md")).read_text()
    assert "Strategies tested commit: `unverified" in evidence
    assert "Strategy section: `UNSTABLE" in evidence


def test_strategy_failure_still_records_stable_tested_sha(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    tested_sha = _init_git_repo(strategies_repo)
    env = _fast_lane_env(tmp_path, strategies_repo, strategy_exit_status=23)

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase1"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 23
    evidence = next((tmp_path / "evidence/phase1").glob("*.md")).read_text()
    assert f"Strategies tested commit: `{tested_sha}`" in evidence
    assert (
        "Strategy section: `FAILED (exit 23; clean, stable checkout verified)`"
        in evidence
    )
    assert "Result: `FAIL (exit 23)`" in evidence


def test_strategy_subset_runs_from_its_own_repository(repo_root: Path) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    assert 'pushd "$STRATEGIES_REPO"' in lane
    assert "popd" in lane


def test_core_subset_uses_compiled_local_install_without_source_shadow(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    assert '"pytest>=7.4.4,<8.0.0"' in lane
    assert "pytest-asyncio==0.23.8" in lane
    assert "--import-mode=importlib" in lane
    assert (
        "tests/test_data:/opt/ntv3-venv/lib/python3.12/site-packages/tests/test_data:ro"
        in lane
    )


def test_playwright_keeps_identity_repair_and_adds_accounting(repo_root: Path) -> None:
    config = (repo_root / "tests/ui/playwright.config.js").read_text()
    assert "identity_repair*_manager.spec.js" in config
    assert "accounting_*.spec.js" in config


def test_shared_ui_fixture_initializes_calendar_before_epoch_seed(
    repo_root: Path,
) -> None:
    fixture = (
        repo_root / "tests/ui/manager_db_fixture_server.py"
    ).read_text()
    startup = fixture[
        fixture.index("def _start_database()"):
        fixture.index("def _build_app(")
    ]

    calendar = "SELECT public.set_accounting_risk_timezone('UTC','ui-fixture')"
    assert calendar in startup
    assert startup.index("_upgrade_to_alembic_head") < startup.index(calendar)
    assert startup.index(calendar) < startup.index("_adapt_identity_command_for_head_schema")

    seeder = fixture[
        fixture.index("def _insert_accounting_scenario("):
        fixture.index("def _mock_futures_account(")
    ]
    assert "cutoff_at, risk_timezone, actor, reason" in seeder
    assert "VALUES (%s, %s, %s, %s, %s, 'UTC', 'ui-fixture', %s)" in seeder


def test_hard_do_not_create_registry(repo_root: Path) -> None:
    semantic_audit = _boundary_auditor(
        repo_root,
        "audit_hard_do_not_create_registry",
    )
    assert semantic_audit(repo_root) == []

    forbidden_paths = (
        "ops/accounting-coordinator/binance_source.py",
        "ops/accounting-coordinator/calendar.py",
        "nui/sdk/strategy_accounting.py",
        "strategies/shared/strategy_accounting.py",
        "tests/ui/accounting_fixture_server.py",
    )
    for relative in forbidden_paths:
        assert not (repo_root / relative).exists(), relative
    strategies_repo = os.environ.get("STRATEGIES_REPO")
    if strategies_repo:
        assert not (
            Path(strategies_repo) / "strategies/shared/strategy_accounting.py"
        ).exists()

    forbidden_relations = (
        "accounting_settings",
        "accounting_cash_movements",
        "strategy_order_intents",
        "strategy_position_claims",
        "strategy_capital_accounts",
        "accounting_reset_operations",
    )
    schema_files = [
        *repo_root.glob("postgres/**/*.sql"),
        *repo_root.glob("alembic/versions/*.py"),
    ]
    schema = "\n".join(path.read_text(errors="replace") for path in schema_files)
    for relation in forbidden_relations:
        assert re.search(rf"\b{relation}\b", schema) is None, relation

    claim_creations = re.findall(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-z_]*claims[a-z_]*)",
        schema,
        flags=re.IGNORECASE,
    )
    assert [name.lower() for name in claim_creations] == ["strategy_instrument_claims"]

    accounting_runtime = list((repo_root / "ops/accounting-coordinator").glob("*.py"))
    runtime_source = "\n".join(path.read_text() for path in accounting_runtime)
    for forbidden_transport in (
        "hmac.new",
        "urlopen(",
        "requests.get(",
        "requests.post(",
        "/fapi/v1/order",
        "_signed_delete",
    ):
        assert forbidden_transport not in runtime_source
    assert re.search(r"accounting[_-]evidence.*command", runtime_source, re.I) is None

    signed_transport_owners = {
        path.relative_to(repo_root).as_posix()
        for base in (repo_root / "nui/sdk", repo_root / "ops/accounting-coordinator")
        for path in base.glob("*.py")
        if "hmac.new" in path.read_text(errors="replace")
    }
    assert signed_transport_owners == {"nui/sdk/venue_binance.py"}

    ui_root = repo_root / "nui/manager/static/v3"
    forbidden_ui_files = (
        "*account*store*",
        "*risk*store*",
        "*account*poller*",
        "*risk*poller*",
        "*confirmation*framework*",
    )
    for pattern in forbidden_ui_files:
        assert not list(ui_root.rglob(pattern)), pattern

    for pattern in ("*event_bus*", "*notification_bus*"):
        assert not [
            path
            for base in (repo_root / "nui", repo_root / "ops")
            for path in base.rglob(pattern)
        ], pattern


def test_designated_reuse_seams_remain_canonical(repo_root: Path) -> None:
    reuse_audit = _boundary_auditor(repo_root, "audit_accounting_reuse")
    assert reuse_audit(repo_root) == []

    for relative in (
        "nui/sdk/venue_binance.py",
        "nui/sdk/dsn.py",
        "nui/sdk/settings.py",
        "tests/ui/manager_db_fixture_server.py",
    ):
        assert (repo_root / relative).is_file(), relative

    manager_source = "\n".join(
        path.read_text(errors="replace")
        for path in (repo_root / "nui/manager").rglob("*.py")
    )
    assert manager_source.count('@router.get("/account-state")') == 1
    assert manager_source.count('@router.get("/reports/capital-summary")') == 1
    profit_routes = set(
        re.findall(r'@router\.get\("([^"]*profit[^\"]*)"\)', manager_source)
    )
    assert profit_routes == {
        "/strategies/{sid}/profit",
        "/strategies/{sid}/profit_all",
    }

    data_layer = (repo_root / "nui/manager/static/v3/data/nt_data.js").read_text()
    assert data_layer.count("window.NTStore = {") == 1
    assert data_layer.count("window.NTBus = {") == 1
    store_owners = {
        path.relative_to(repo_root).as_posix()
        for pattern in ("*.js", "*.jsx")
        for path in (repo_root / "nui/manager/static/v3").rglob(pattern)
        if "window.NTStore = {" in path.read_text(errors="replace")
        or "window.NTBus = {" in path.read_text(errors="replace")
    }
    assert store_owners == {"nui/manager/static/v3/data/nt_data.js"}

    event_transport = (repo_root / "nui/manager/upnl_stream.py").read_text()
    assert '"nautilus_events"' in event_transport
    assert "_NOTIFY_TO_SSE_TYPE" in event_transport

    accounting_runtime = list((repo_root / "ops/accounting-coordinator").glob("*.py"))
    if accounting_runtime:
        source = "\n".join(path.read_text() for path in accounting_runtime)
        assert "nui.sdk.venue_binance" in source
        assert "nui.sdk.dsn" in source
        assert "nui.sdk.settings" in source
        assert "hmac.new" not in source
        assert "urlopen(" not in source


def test_ci_invokes_the_release_lane_and_reuse_contract(repo_root: Path) -> None:
    workflow = (repo_root / ".github/workflows/ci.yml").read_text()
    assert "accounting-contract:" in workflow
    assert '"codex/binance-accounting-phase*"' in workflow
    assert "./scripts/test-accounting-release.sh phase1" in workflow
    assert "./scripts/test-accounting-release.sh phase2" in workflow
    assert "docs/sys_docs/_forensics/accounting/phase2/*.md" in workflow
    assert "tests/accounting/test_release_lane.py" in workflow


def test_runbook_records_release_evidence_boundaries(repo_root: Path) -> None:
    runbook = repo_root / "docs/sys_docs/runbooks/accounting-release-evidence.md"
    text = runbook.read_text()
    for required in (
        "NT-V3 commit",
        "Strategies reference commit",
        "UTC run time",
        "Exact command",
        "Result",
        "Image revision",
        "signed",
        "deployment",
        "baseline debt",
        "reference-only",
        "checkout HEAD",
    ):
        assert required.lower() in text.lower(), required


def test_phase2_operator_docs_record_safe_boundaries(repo_root: Path) -> None:
    reset = (repo_root / "docs/sys_docs/runbooks/accounting-reset.md").read_text()
    reconciliation = (
        repo_root / "docs/sys_docs/runbooks/accounting-reconciliation.md"
    ).read_text()
    quickstart = (repo_root / "docs/QUICKSTART.md").read_text()
    user_guide = (repo_root / "docs/USER_GUIDE.md").read_text()

    for required in (
        "preview",
        "flat",
        "orderless",
        "authorization",
        "restart",
        "same epoch",
        "rollback",
    ):
        assert required.lower() in reset.lower(), required
    for required in (
        "RECONSTRUCTING",
        "HEALTHY",
        "STALE",
        "BROKEN",
        "BLOCKED_EXTERNAL",
        "0.001 USDT",
        "Spot",
        "HOUSE",
    ):
        assert required.lower() in reconciliation.lower(), required
    for document in (quickstart, user_guide):
        for required in (
            "RISK_TIMEZONE",
            "IANA",
            "migration",
            "environment mismatch",
            "restart",
        ):
            assert required.lower() in document.lower(), required


def _git_head(repo_root: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _init_git_repo(path: Path) -> str:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "accounting-lane@example.invalid"],
        cwd=path,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Accounting Lane"], cwd=path, check=True
    )
    (path / "README.md").write_text("strategy fixture\n")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-qm", "fixture"], cwd=path, check=True)
    return _git_head(path)


def _fast_lane_env(
    tmp_path: Path,
    strategies_repo: Path,
    *,
    change_on_git_call: int | None = None,
    status_error_on_call: int | None = None,
    strategy_exit_status: int = 0,
) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    python_shim = bin_dir / "python3"
    python_shim.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${PYTHONPATH:-}" == "$STRATEGIES_REPO" ]]; then\n'
        '  exit "$STRATEGY_TEST_EXIT_STATUS"\n'
        "fi\n"
        "exit 0\n"
    )
    python_shim.chmod(0o755)

    env = os.environ.copy()
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path / "evidence"),
        ACCOUNTING_RELEASE_INJECT_FAIL_SECTION="vendored-core-build",
        PATH=f"{bin_dir}:{env['PATH']}",
        STRATEGIES_REPO=str(strategies_repo),
        STRATEGY_TEST_EXIT_STATUS=str(strategy_exit_status),
    )
    if change_on_git_call is None and status_error_on_call is None:
        return env

    real_git = shutil.which("git")
    assert real_git is not None
    git_shim = bin_dir / "git"
    git_shim.write_text(
        "#!/usr/bin/env bash\n"
        "set -eu\n"
        'if [[ "${1:-}" == "-C" && "${2:-}" == "$STRATEGIES_REPO" '
        '&& "${3:-}" == "rev-parse" && "${4:-}" == "HEAD" ]]; then\n'
        '  count="$(cat "$GIT_CALL_COUNT" 2>/dev/null || printf 0)"\n'
        "  count=$((count + 1))\n"
        '  printf "%s\\n" "$count" > "$GIT_CALL_COUNT"\n'
        "  if (( count >= GIT_CHANGE_ON_CALL )); then\n"
        "    printf 'ffffffffffffffffffffffffffffffffffffffff\\n'\n"
        "    exit 0\n"
        "  fi\n"
        "fi\n"
        'if [[ "${1:-}" == "-C" && "${2:-}" == "$STRATEGIES_REPO" '
        '&& "${3:-}" == "status" && "${4:-}" == "--porcelain" ]]; then\n'
        '  count="$(cat "$GIT_STATUS_CALL_COUNT" 2>/dev/null || printf 0)"\n'
        "  count=$((count + 1))\n"
        '  printf "%s\\n" "$count" > "$GIT_STATUS_CALL_COUNT"\n'
        '  if [[ -n "${GIT_STATUS_ERROR_ON_CALL:-}" ]] '
        "&& (( count >= GIT_STATUS_ERROR_ON_CALL )); then\n"
        '    echo "injected git status failure" >&2\n'
        "    exit 42\n"
        "  fi\n"
        "fi\n"
        'exec "$REAL_GIT" "$@"\n'
    )
    git_shim.chmod(0o755)
    env.update(
        GIT_CALL_COUNT=str(tmp_path / "git-call-count"),
        GIT_CHANGE_ON_CALL=str(change_on_git_call or 999999),
        GIT_STATUS_CALL_COUNT=str(tmp_path / "git-status-call-count"),
        GIT_STATUS_ERROR_ON_CALL=(
            str(status_error_on_call) if status_error_on_call is not None else ""
        ),
        REAL_GIT=real_git,
    )
    return env


def _boundary_auditor(repo_root: Path, name: str):
    conftest_path = repo_root / "tests/accounting/conftest.py"
    spec = importlib.util.spec_from_file_location(
        "accounting_lane_conftest", conftest_path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    auditor = getattr(module, name, None)
    assert callable(auditor), f"missing semantic boundary auditor: {name}"
    return auditor
