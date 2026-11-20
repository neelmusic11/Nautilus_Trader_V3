import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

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
    assert "--deselect" not in result.stdout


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


def test_phase3_plan_is_explicitly_scoped(repo_root: Path) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase3"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    for section in (
        "phase3-schema",
        "phase3-client-sdk",
        "phase3-attribution",
        "phase3-wallet",
        "phase3-reset",
        "phase3-core",
        "phase3-strategies",
        "phase3-ui",
        "phase3-later-task-checkpoint",
        "phase3-settings-reuse-contract",
    ):
        assert section in result.stdout
    for collected_path in (
        "alembic/versions/014_extend_strategy_accounting.py",
        "tests/accounting/test_014_strategy_accounting.py",
        "alembic/versions/015_fix_nui_pnl_misattribution.py",
        "tests/accounting/test_015_nui_pnl_misattribution.py",
        "tests/accounting/test_strategy_accounting_client.py",
        "tests/test_sdk_equity_drawdown_reporting.py",
        "tests/test_sdk_pre_session_pnl_source.py",
        "nautilus_core/tests/unit_tests/execution/test_engine.py",
        "nautilus_core/tests/unit_tests/live/test_execution_engine.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_parsing_common.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_parsing_ws.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py",
        "Nautilus_Strategies/tests/test_strategy_accounting_runner.py",
        "Nautilus_Strategies/tests/test_strategy_capital_config.py",
        "Nautilus_Strategies/tests/test_strategy_accounting_entry_paths.py",
        "Nautilus_Strategies/tests/test_phase3_fill_funding_evidence.py",
        "tests/accounting/test_strategy_wallet_api.py",
        "tests/test_capital_summary_core_projection.py",
        "tests/ui/accounting_strategy_wallets_manager.spec.js",
    ):
        assert collected_path in result.stdout
    for planned_path in (
        "tests/accounting/test_fill_attribution.py",
        "tests/accounting/test_funding_attribution.py",
        "tests/accounting/test_external_activity.py",
        "tests/accounting/test_accounting_reset_api.py",
        "tests/accounting/test_reset_allocations_atomic.py",
        "tests/accounting/test_fleet_allocation_config.py",
        "tests/ui/accounting_strategy_wallets_manager.spec.js",
    ):
        assert planned_path in result.stdout
    assert "phase3-schema (Task 3.1 collected)" in result.stdout
    assert "phase3-client-sdk (Task 3.2 collected)" in result.stdout
    assert "phase3-attribution (Task 3.3 collected)" in result.stdout
    assert "phase3-wallet (Task 3.4 collected)" in result.stdout
    assert "phase3-reset (Task 3.5 collected)" in result.stdout
    assert "phase3-ui (Task 3.4 collected)" in result.stdout
    assert "npm --prefix nui/manager/static/v3 run build" in result.stdout
    assert "tests/test_frontend_build.py" in result.stdout
    assert "tests/test_sdk_settings.py" in result.stdout
    assert (
        "phase3-core (Task 3.1 collected; runner build: "
        "NT_CORE_BUILD_MODE=release-wheel)" in result.stdout
    )
    assert (
        "phase3-strategies (Tasks 3.2+3.3 paths/evidence collected; "
        "STRATEGIES_REPO required)"
        in result.stdout
    )
    assert "not collected at Task 3.5 checkpoint" in result.stdout
    assert "test_settings_imports_from_runner_sdk_bind_mount_topology" in result.stdout
    assert "phase3-schema (planned; not collected" not in result.stdout
    assert "phase3-core (planned; not collected" not in result.stdout
    assert "tests/migration" not in result.stdout

    schema_section = result.stdout.split(
        "phase3-schema (Task 3.1 collected)", 1
    )[1].split("phase3-client-sdk (Task 3.2 collected)", 1)[0]
    assert "alembic/versions/014_extend_strategy_accounting.py" in schema_section
    assert "tests/accounting/test_014_strategy_accounting.py" in schema_section
    assert "alembic/versions/015_fix_nui_pnl_misattribution.py" in schema_section
    assert "tests/accounting/test_015_nui_pnl_misattribution.py" in schema_section
    revision_014_chain = (
        "revision: 014_extend_strategy_accounting; "
        "down_revision: 013_accounting_transfer_type"
    )
    revision_015_chain = (
        "revision: 015_fix_nui_pnl_misattribution; "
        "down_revision: 014_extend_strategy_accounting"
    )
    assert revision_014_chain in schema_section
    assert revision_015_chain in schema_section
    assert schema_section.index(revision_014_chain) < schema_section.index(revision_015_chain)

    wallet_section = result.stdout.split(
        "phase3-wallet (Task 3.4 collected)", 1
    )[1].split("phase3-reset (Task 3.5 collected)", 1)[0]
    assert "tests/accounting/test_015_nui_pnl_misattribution.py" in wallet_section

    revision_014 = repo_root / "alembic/versions/014_extend_strategy_accounting.py"
    revision_014_bytes = revision_014.read_bytes()
    revision_014_hash = hashlib.sha1(
        f"blob {len(revision_014_bytes)}\0".encode("ascii") + revision_014_bytes,
        usedforsecurity=False,
    ).hexdigest()
    assert revision_014_hash == "b0435d02eaaa342c4d9f142be551a86600712fab"


def test_phase3_docs_reserve_revision_016_for_future_phase4(
    repo_root: Path,
) -> None:
    design = (
        repo_root
        / "docs/superpowers/specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md"
    ).read_text()
    plan = (
        repo_root
        / "docs/superpowers/plans/2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md"
    ).read_text()
    handoff = (
        repo_root
        / "docs/superpowers/plans/2026-10-26-binance-pnl-rolling-wallet-development-handoff.md"
    ).read_text()

    for document in (design, plan, handoff):
        assert "`014_extend_strategy_accounting`" in document
        assert "`015_fix_nui_pnl_misattribution`" in document
        assert "revision 016" in document

    assert "The database is at head 014" in design
    assert "The deployed database now reports head 014" in plan
    assert "Database head: 014" in handoff

    assert "future Phase 4 reservation revision is 015" not in design
    assert "future Phase 4 reservation revision moves from the originally planned 014 to 015" not in plan
    assert "alembic/versions/015_capital_reservations.py" not in plan
    assert "tests/accounting/test_015_capital_reservations.py" not in plan
    assert "Future Phase 4 reservations must use revision 015" not in handoff


def test_phase4_lane_orders_current_revisions_015_016_017_018(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    revision_015_path = "alembic/versions/015_fix_nui_pnl_misattribution.py"
    revision_016_path = "alembic/versions/016_fixed_capital_reservations.py"
    revision_017_path = "alembic/versions/017_epoch_scoped_accounting_ingestion.py"
    revision_018_path = "alembic/versions/018_epoch_owned_accounting_progress.py"
    revision_015_chain = (
        "revision: 015_fix_nui_pnl_misattribution; "
        "down_revision: 014_extend_strategy_accounting"
    )
    revision_016_chain = (
        "revision: 016_fixed_capital_reservations; "
        "down_revision: 015_fix_nui_pnl_misattribution"
    )
    revision_017_chain = (
        "revision: 017_epoch_scoped_ingestion; "
        "down_revision: 016_fixed_capital_reservations"
    )
    revision_018_chain = (
        "revision: 018_epoch_owned_progress; "
        "down_revision: 017_epoch_scoped_ingestion"
    )
    for marker in (
        revision_015_path,
        revision_016_path,
        revision_017_path,
        revision_018_path,
        revision_015_chain,
        revision_016_chain,
        revision_017_chain,
        revision_018_chain,
        "Nautilus_Strategies/tests/test_strategy_accounting_entry_paths.py",
    ):
        assert marker in result.stdout
    assert result.stdout.index(revision_015_path) < result.stdout.index(
        revision_016_path
    )
    assert result.stdout.index(revision_015_chain) < result.stdout.index(
        revision_016_chain
    )
    assert result.stdout.index(revision_016_path) < result.stdout.index(
        revision_017_path
    )
    assert result.stdout.index(revision_016_chain) < result.stdout.index(
        revision_017_chain
    )
    assert result.stdout.index(revision_017_path) < result.stdout.index(
        revision_018_path
    )
    assert result.stdout.index(revision_017_chain) < result.stdout.index(
        revision_018_chain
    )


def test_phase4_plan_collects_task46_exact_release_artifacts(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    for section in (
        "phase4-settings",
        "phase4-compose",
        "phase4-compose-tracked-s11",
        "phase4-compose-runner-template",
        "phase4-task44-strategies",
        "phase4-reuse-do-not-create",
        "phase4-fixed-capital-reservations",
        "phase4-task43-sdk",
        "phase4-task45-manager-backend",
        "phase4-task45-frontend-build",
        "phase4-task45-frontend-contract",
        "phase4-task45-ui",
        "phase4-task46-manager-image",
        "phase4-task46-telegram-relay-image",
        "phase4-task46-runner-wheel",
        "phase4-task46-runner-image",
        "phase4-task46-installed-wheel",
        "phase4-task46-component-content",
        "phase4-task46-source-manifest",
    ):
        assert section in result.stdout
    for collected_path in (
        "nui/sdk/settings.py",
        "tests/test_sdk_settings.py",
        "tests/accounting/test_release_lane.py",
        "Nautilus_Strategies/tests/test_strategy_accounting_runner.py",
        "Nautilus_Strategies/tests/test_strategy_capital_config.py",
        "alembic/versions/016_fixed_capital_reservations.py",
        "alembic/versions/017_epoch_scoped_accounting_ingestion.py",
        "alembic/versions/018_epoch_owned_accounting_progress.py",
        "tests/accounting/test_016_fixed_capital_reservations.py",
        "tests/accounting/test_017_epoch_scoped_accounting_ingestion.py",
        "tests/accounting/test_018_epoch_owned_accounting_progress.py",
        "tests/accounting/test_capital_transfers_atomic.py",
        "tests/accounting/test_reservation_concurrency_pg.py",
        "tests/accounting/test_capital_adjustment_api.py",
        "tests/test_p1_05_role_separation_grants.py",
        "tests/accounting/test_strategy_accounting_client.py",
        "nautilus_core/nautilus_trader/adapters/binance/config.py",
        "nautilus_core/nautilus_trader/adapters/binance/execution.py",
        "nautilus_core/nautilus_trader/adapters/binance/futures/execution.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_config_validation.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_execution_spot.py",
        "nui/manager/accounting_admin.py",
        "nui/manager/routers/accounting.py",
    ):
        assert collected_path in result.stdout
    assert "Task 4.1 collected" in result.stdout
    assert "Task 4.2 collected" in result.stdout
    assert "Task 4.3P collected" in result.stdout
    assert "Task 4.3A collected" in result.stdout
    assert "Task 4.3B collected" in result.stdout
    assert "Task 4.5 collected" in result.stdout
    assert "CAPITAL_RESERVATION_MODE" in result.stdout
    assert "NT_CORE_BUILD_MODE=release-wheel" in result.stdout
    assert "NTV3_BUILD_SOURCE=accounting-phase4-task46" in result.stdout
    for tag in (
        "nt-v3-accounting-task46-runner:current-NT-short-head",
        "nt-v3-accounting-task46-manager:current-NT-short-head",
        "nt-v3-accounting-task46-telegram-relay:current-NT-short-head",
    ):
        assert tag in result.stdout
    assert "--workdir /tmp" in result.stdout
    assert "--import-mode=importlib" in result.stdout
    assert "nautilus_trader.adapters.binance.config" in result.stdout
    assert "nautilus_trader.adapters.binance.execution" in result.stdout
    assert "nautilus_trader.adapters.binance.futures.execution" in result.stdout
    assert "nautilus_trader.execution.messages" in result.stdout
    assert "phase4-task43-core-source" not in result.stdout
    assert "tracked evidence only" in result.stdout
    assert "strategies.d/ns4dca-ctl.yml config" in result.stdout
    assert "strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example config" in result.stdout
    assert "fleet propagation is Task 4.7 deployment work" in result.stdout
    assert "phase4-later-task-checkpoint" not in result.stdout
    for operator_overlay in (
        "at-v11-ho.yml",
        "s3-machete-v8b.yml",
        "s4-ralli-v1.yml",
        "s5-elliot-v5ho-30m.yml",
        "s8-elliotv5ho-5m.yml",
    ):
        assert f"operator overlay checkpoint: {operator_overlay}" in result.stdout
    assert "tests/migration" not in result.stdout


def test_phase4_task43_manifest_records_current_source_hashes(repo_root: Path) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    for relative in (
        "alembic/versions/016_fixed_capital_reservations.py",
        "nui/sdk/client.py",
        "tests/accounting/test_strategy_accounting_client.py",
        "nautilus_core/nautilus_trader/adapters/binance/config.py",
        "nautilus_core/nautilus_trader/adapters/binance/execution.py",
        "nautilus_core/nautilus_trader/adapters/binance/futures/execution.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_config_validation.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py",
        "nautilus_core/tests/integration_tests/adapters/binance/test_execution_spot.py",
        "scripts/build-nautilus-wheel.sh",
        "runner/Dockerfile",
        "runner/Dockerfile.ntcore-wheel",
        "runner/release-build-materials.env",
        "runner/requirements-ntcore-build.lock",
        "runner/requirements-runtime.lock",
    ):
        digest = hashlib.sha256((repo_root / relative).read_bytes()).hexdigest()
        assert f"sha256: {relative}={digest}" in result.stdout


def test_phase4_task44_manifest_records_every_changed_source(
    repo_root: Path,
) -> None:
    strategies_repo = Path(
        "/home/neelesh/.config/superpowers/worktrees/"
        "Nautilus_Strategies/binance-accounting-phase4-integration"
    )
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    nt_sources = (
        "alembic/versions/016_fixed_capital_reservations.py",
        "nautilus_core/nautilus_trader/adapters/binance/execution.py",
        "nautilus_core/nautilus_trader/adapters/binance/futures/execution.py",
        "nautilus_core/nautilus_trader/execution/engine.pyx",
        "nautilus_core/nautilus_trader/live/execution_engine.py",
        "nui/sdk/client.py",
        "scripts/role-separation-grants.sql",
    )
    strategy_sources = (
        "strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py",
        "strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py",
        "strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py",
        "strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py",
        "strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py",
        "strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py",
        "strategies/run.py",
        "strategies/shared/fill_handlers.py",
        "strategies/shared/futures_risk.py",
        "strategies/shared/nui_bridge_actor.py",
        "strategies/shared/order_sizing.py",
        "strategies/shared/strategy_capital.py",
    )
    for relative in nt_sources:
        digest = hashlib.sha256((repo_root / relative).read_bytes()).hexdigest()
        assert f"sha256: {relative}={digest}" in result.stdout
    for relative in strategy_sources:
        digest = hashlib.sha256((strategies_repo / relative).read_bytes()).hexdigest()
        assert f"sha256: Nautilus_Strategies/{relative}={digest}" in result.stdout


def test_phase4_runs_s3_nested_regression_in_an_isolated_pytest_process(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()

    assert "PHASE4_TASK47_S3_TESTS=(" in lane
    assert (
        "strategies/S3/S3_MacheteV8b_Binance/tests/"
        "test_capacity_drift_guard.py"
    ) in lane
    assert "phase4-task47-s3-isolated" in lane


def test_phase4_task45_manifest_records_every_changed_input(repo_root: Path) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "phase4-task45-source-manifest (Task 4.5 collected)" in result.stdout
    for relative in (
        "alembic/versions/016_fixed_capital_reservations.py",
        "scripts/role-separation-grants.sql",
        "nui/sdk/settings.py",
        "nui/manager/accounting_admin.py",
        "nui/manager/routers/accounting.py",
        "nui/manager/routers/reports.py",
        "nui/manager/static/v3/data/nt_data.js",
        "nui/manager/static/v3/components/v3_app.jsx",
        "nui/manager/static/v3/components/v3_ext.jsx",
        "nui/manager/static/v3/dist/v3_app.js",
        "nui/manager/static/v3/dist/v3_ext.js",
        "ops/telegram-relay/queries.py",
        "ops/telegram-relay/bot_handler.py",
        "tests/accounting/test_016_fixed_capital_reservations.py",
        "tests/accounting/test_capital_adjustment_api.py",
        "tests/accounting/test_reservation_concurrency_pg.py",
        "tests/accounting/test_strategy_wallet_api.py",
        "tests/test_capital_summary_core_projection.py",
        "tests/test_frontend_build.py",
        "tests/test_p1_05_role_separation_grants.py",
        "tests/test_sdk_settings.py",
        "tests/ui/accounting_strategy_wallets_manager.spec.js",
        "tests/ui/manager_db_fixture_server.py",
    ):
        digest = hashlib.sha256((repo_root / relative).read_bytes()).hexdigest()
        assert f"sha256: {relative}={digest}" in result.stdout


def test_phase4_task46_manifest_records_every_image_build_input(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "phase4-task46-source-manifest (Task 4.6 collected)" in result.stdout
    for relative in (
        ".dockerignore",
        "runner/Dockerfile",
        "nui/manager/Dockerfile",
        "nui/manager/requirements.txt",
        "nui/manager/static/v3/package.json",
        "nui/manager/static/v3/package-lock.json",
        "nui/manager/static/v3/.babelrc.json",
        "ops/telegram-relay/Dockerfile",
        "ops/telegram-relay/requirements.txt",
    ):
        digest = hashlib.sha256((repo_root / relative).read_bytes()).hexdigest()
        assert f"sha256: {relative}={digest}" in result.stdout


def test_task46_relay_runtime_requirements_pin_settings_dependency(
    repo_root: Path,
) -> None:
    requirements = (
        repo_root / "ops/telegram-relay/requirements.txt"
    ).read_text().splitlines()
    declared = [
        line.split("#", 1)[0].strip()
        for line in requirements
        if line.split("#", 1)[0].strip()
    ]

    assert declared.count("pydantic==2.14.3") == 1
    assert sum(item.lower().startswith("pydantic==") for item in declared) == 1


def test_task46_runner_runtime_requirements_pin_settings_dependency(
    repo_root: Path,
) -> None:
    requirements = (
        repo_root / "runner/requirements-runtime.lock"
    ).read_text().splitlines()
    declared = [
        line.split("#", 1)[0].strip()
        for line in requirements
        if line.split("#", 1)[0].strip()
    ]

    assert sum(item.lower().startswith("pydantic==2.14.3 ") for item in declared) == 1
    assert sum(item.lower().startswith("pydantic==") for item in declared) == 1


def test_phase4_task46_runner_proves_mounted_settings_import(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    installed = lane.split("PHASE4_INSTALLED_WHEEL_SCRIPT='", 1)[1].split(
        "\n'\n", 1
    )[0]

    assert "import pydantic" in installed
    assert "import nui.sdk.settings as settings" in installed
    assert 'assert pydantic.__version__ == "2.14.3"' in installed
    assert "settings.get_settings()" in installed


def test_phase4_task46_runs_offline_component_runtime_and_closure_proof(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "phase4-task46-component-runtime-smokes" in result.stdout
    assert "verify_task46_component_runtime" in lane
    runtime = lane.split("verify_task46_component_runtime()", 1)[1].split(
        "\nverify_task47_coordinator_image_file()", 1
    )[0]
    assert runtime.count("--pull=never") >= 5
    assert runtime.count("--rm") >= 5
    assert runtime.count("--network none") >= 5
    for manager_contract in (
        "nui.manager.manager",
        "nui.manager.accounting_admin",
        "nui.manager.routers.accounting",
        "nui.manager.routers.reports",
        "016_fixed_capital_reservations.py",
        "/api/v1/accounting/pools/{pool_id}/capital-adjustments/preview",
        "/api/v1/reports/capital-summary",
        "MANAGER_OFFLINE_SMOKE=PASS",
    ):
        assert manager_contract in runtime
    for relay_contract in (
        "import relay",
        "import bot_handler",
        "import queries",
        "import formatter",
        "import nui.sdk.settings",
        "relay.Relay()",
        "queries.get_pnl_statement",
        "bot_handler._fmt_usdt",
        "RELAY_OFFLINE_SMOKE=PASS",
    ):
        assert relay_contract in runtime
    assert "python -m pip freeze --all | LC_ALL=C sort" in runtime
    assert runtime.count("python -m pip freeze --all | LC_ALL=C sort") == 2
    assert "dpkg-query -W" in runtime
    for evidence_binding in (
        "MANAGER_PIP_FREEZE_SHA256",
        "MANAGER_DPKG_QUERY_SHA256",
        "RELAY_PIP_FREEZE_SHA256",
        "MANAGER_RUNTIME_SMOKE_IMAGE_ID",
        "RELAY_RUNTIME_SMOKE_IMAGE_ID",
    ):
        assert evidence_binding in lane


def test_phase4_task46_runs_every_preartifact_boundary_before_single_builds(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    for marker in (
        "phase4-task44-strategies",
        "phase4-task8-income-identity",
        "tests/accounting/test_binance_income_identity_evidence.py",
        "tests/test_fixed_capital_authorization.py",
        "tests/test_capital_reservation_lifecycle.py",
        "tests/test_futures_risk.py",
        "tests/test_strategy_accounting_entry_paths.py",
        "tests/test_s6_live_stop_regressions.py",
        "tests/test_s11_order_cancel_coverage.py",
        "phase4-task45-manager-backend",
        "tests/accounting/test_strategy_wallet_api.py",
        "phase4-task45-frontend-build",
        "tests/test_frontend_build.py",
        "phase4-task45-ui",
        "tests/ui/accounting_strategy_wallets_manager.spec.js",
        "phase4-task46-manager-image",
        "phase4-task46-telegram-relay-image",
        "phase4-task46-runner-wheel",
        "phase4-task46-runner-image",
        "phase4-task46-installed-wheel",
        "NTV3_BUILD_SOURCE=accounting-phase4-task46",
    ):
        assert marker in result.stdout
    first_build = result.stdout.index("phase4-task46-manager-image")
    for preartifact in (
        "phase4-task44-strategies",
        "phase4-task45-manager-backend",
        "phase4-task45-frontend-build",
        "phase4-task45-frontend-contract",
        "phase4-task45-ui",
    ):
        assert result.stdout.index(preartifact) < first_build
    assert result.stdout.count("./scripts/build-nautilus-wheel.sh") == 1
    assert result.stdout.count("--file runner/Dockerfile") == 1
    assert result.stdout.count("--file nui/manager/Dockerfile") == 1
    assert result.stdout.count("--file ops/telegram-relay/Dockerfile") == 1
    assert ":latest" not in "\n".join(
        line for line in result.stdout.splitlines() if "task46" in line
    )


def test_phase3_reuses_exact_task46_runner_before_standalone_fallback(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase3"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    for marker in (
        "phase3-task46-runner-reuse",
        "nt-v3-accounting-task46-runner:current-NT-short-head",
        "same HEAD and validated provenance labels",
        "standalone fallback only when the exact Task 4.6 runner is absent",
    ):
        assert marker in result.stdout
    for marker in (
        "reuse_phase4_task46_runner",
        "org.opencontainers.image.revision",
        "ntv3.nt_core.build_mode",
        "ntv3.build.input_tree_sha256",
        "ntv3.build.materials_sha256",
        "ntv3.build.wheel_sha256",
        "accounting-phase4-task46",
        "REUSED (validated Task 4.6 runner image)",
    ):
        assert marker in lane
    phase3 = lane.split('if [[ "$PHASE" == "phase3" ]]', 2)[-1]
    reuse = lane.split("reuse_phase4_task46_runner()", 1)[1].split(
        '\nif [[ "$PHASE" == "phase4" ]]', 1
    )[0]
    assert phase3.index("reuse_phase4_task46_runner") < phase3.index(
        "phase3-core-wheel"
    )
    assert "Phase 3 found Task 4.6 runner with invalid provenance" in lane
    assert '"ntv3.release.component"' in reuse
    assert '"$image_component" != "runner"' in reuse


def test_task46_runner_tests_mount_only_nui_as_read_only_test_dependency(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert f"{repo_root}/nui:/release-test-deps/nui:ro" in result.stdout
    assert lane.count(
        '--volume "$ROOT_DIR/nui:/release-test-deps/nui:ro"'
    ) == 2
    assert lane.count("export PYTHONPATH=/release-test-deps") == 2
    phase4_image_test = lane.split("run_child phase4-task46-installed-wheel", 1)[1]
    phase4_image_test = phase4_image_test.split("exit 0", 1)[0]
    phase3_image_test = lane.split("run_child phase3-core-tests", 1)[1]
    phase3_image_test = phase3_image_test.split('if [[ -n "${STRATEGIES_REPO:-}" ]]', 1)[0]
    assert '--volume "$ROOT_DIR:/work:ro"' not in phase4_image_test
    assert '--volume "$ROOT_DIR:/work:ro"' not in phase3_image_test
    for origin_contract in (
        'assert "/site-packages/" in module.__file__',
        'assert "/work/" not in module.__file__',
        'assert messages.__file__.endswith(".so")',
    ):
        assert origin_contract in lane


def test_phase4_task44_checkpoint_accepts_final_source_manifests(
    repo_root: Path,
) -> None:
    strategies_repo = (
        "/home/neelesh/.config/superpowers/worktrees/"
        "Nautilus_Strategies/task47-entry-intent-settlement"
    )
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--check-planned", "phase4"],
        cwd=repo_root,
        env={**os.environ, "STRATEGIES_REPO": strategies_repo},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_phase4_task46_uses_one_archive_and_proves_component_content(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    phase4_start = lane.rindex('\nif [[ "$PHASE" == "phase4" ]]; then\n')
    phase3_start = lane.index('\nif [[ "$PHASE" == "phase3" ]]; then\n', phase4_start)
    phase4 = lane[phase4_start:phase3_start]

    assert phase4.count('git archive --format=tar "$NT_COMMIT"') == 1
    assert phase4.count('verify_nt_release_source "$NT_COMMIT"') == 3
    assert "mktemp -d /tmp/ntv3-task46-release.XXXXXX" in phase4
    for component in ("runner", "manager", "telegram-relay"):
        assert f'nt-v3-accounting-task46-{component}:$SHORT_COMMIT' in phase4
    for label in (
        "org.opencontainers.image.revision",
        "org.opencontainers.image.source",
        "ntv3.build.input_tree_sha256",
        "ntv3.release.component",
    ):
        assert label in phase4
    for embedded in (
        "/app/alembic/versions/016_fixed_capital_reservations.py",
        "/app/alembic/versions/017_epoch_scoped_accounting_ingestion.py",
        "/app/alembic/versions/018_epoch_owned_accounting_progress.py",
        "/app/nui/manager/accounting_admin.py",
        "/app/nui/manager/routers/accounting.py",
        "/app/nui/manager/routers/reports.py",
        "/app/nui/sdk/settings.py",
        "/app/nui/manager/static/v3/data/nt_data.js",
        "/app/nui/manager/static/v3/components/v3_app.jsx",
        "/app/nui/manager/static/v3/components/v3_ext.jsx",
        "/app/nui/manager/static/v3/dist/v3_app.js",
        "/app/nui/manager/static/v3/dist/v3_ext.js",
        "/app/queries.py",
        "/app/bot_handler.py",
    ):
        assert embedded in lane
    assert "bot_handler._fmt_usdt" in lane
    assert "queries.__file__" in lane


def test_phase4_lists_isolated_task47_coordinator_artifact(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    for marker in (
        "phase4-task47-coordinator-image",
        "phase4-task47-coordinator-content",
        "phase4-task47-coordinator-runtime-smoke",
        "phase4-task47-coordinator-source-manifest",
        "nt-v3-accounting-task47-coordinator:current-NT-short-head",
        "org.opencontainers.image.source=accounting-phase4-task47",
        "ntv3.release.component=accounting-coordinator",
        "--build-task47-coordinator phase4",
    ):
        assert marker in result.stdout


def test_phase4_task47_manifest_records_every_rollout_input(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    for relative in (
        ".dockerignore",
        "docker-compose.yml",
        "nui/manager/accounting_admin.py",
        "nui/manager/routers/accounting.py",
        "ops/accounting-coordinator/Dockerfile",
        "ops/accounting-coordinator/Dockerfile.dockerignore",
        "ops/accounting-coordinator/requirements.txt",
        "ops/accounting-coordinator/main.py",
        "ops/accounting-coordinator/repository.py",
        "alembic/versions/011_accounting_observation.py",
        "alembic/versions/017_epoch_scoped_accounting_ingestion.py",
        "alembic/versions/018_epoch_owned_accounting_progress.py",
        "ops/accounting-coordinator/ledger.py",
        "ops/accounting-coordinator/reconciliation.py",
        "ops/accounting-coordinator/attribution.py",
        "nui/sdk/accounting_types.py",
        "nui/sdk/dsn.py",
        "nui/sdk/risk_calendar.py",
        "nui/sdk/settings.py",
        "nui/sdk/venue_binance.py",
        "tests/accounting/test_accounting_reset_api.py",
        "tests/accounting/test_011_accounting_observation.py",
        "tests/accounting/test_012_accounting_journal.py",
        "tests/accounting/test_014_strategy_accounting.py",
        "tests/accounting/test_015_nui_pnl_misattribution.py",
        "tests/accounting/test_capital_transfers_atomic.py",
        "tests/accounting/test_observation_coordinator.py",
        "tests/accounting/test_restart_same_epoch.py",
        "tests/accounting/test_017_epoch_scoped_accounting_ingestion.py",
        "tests/accounting/test_018_epoch_owned_accounting_progress.py",
    ):
        digest = hashlib.sha256((repo_root / relative).read_bytes()).hexdigest()
        assert f"sha256: {relative}={digest}" in result.stdout


def test_phase4_task47_repair_manifest_binds_final_cross_repo_sources(
    repo_root: Path,
) -> None:
    strategies_repo = Path(
        "/home/neelesh/.config/superpowers/worktrees/"
        "Nautilus_Strategies/task47-entry-intent-settlement"
    )
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "phase4-task47-repair-source-manifest" in result.stdout
    assert "phase4-task47-repair-strategies-source-manifest" in result.stdout
    for relative in (
        "alembic/versions/019_accounting_source_settlement.py",
        "ops/accounting-coordinator/main.py",
        "ops/accounting-coordinator/repository.py",
        "nui/manager/routers/reports.py",
        "nui/manager/static/v3/components/v3_app.jsx",
        "nui/manager/static/v3/dist/v3_app.js",
        "tests/accounting/test_011_accounting_observation.py",
        "tests/accounting/test_012_accounting_journal.py",
        "tests/accounting/test_014_strategy_accounting.py",
        "tests/accounting/test_015_nui_pnl_misattribution.py",
        "tests/accounting/test_017_epoch_scoped_accounting_ingestion.py",
        "tests/accounting/test_018_epoch_owned_accounting_progress.py",
        "tests/accounting/test_019_accounting_source_settlement.py",
        "tests/accounting/test_capital_transfers_atomic.py",
        "tests/accounting/test_observation_coordinator.py",
        "tests/accounting/test_reservation_concurrency_pg.py",
        "tests/accounting/test_restart_same_epoch.py",
        "tests/accounting/test_strategy_wallet_api.py",
        "tests/test_capital_summary_core_projection.py",
        "tests/ui/accounting_strategy_wallets_manager.spec.js",
    ):
        digest = hashlib.sha256((repo_root / relative).read_bytes()).hexdigest()
        assert f"sha256: {relative}={digest}" in result.stdout
    for relative in (
        "strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py",
        "strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py",
        "strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py",
        "strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py",
        "strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py",
        "strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py",
        "strategies/shared/strategy_capital.py",
        "tests/test_fixed_capital_authorization.py",
        "tests/test_strategy_accounting_entry_paths.py",
    ):
        digest = hashlib.sha256((strategies_repo / relative).read_bytes()).hexdigest()
        assert f"sha256: Nautilus_Strategies/{relative}={digest}" in result.stdout


def test_phase4_task47_repair_commands_pin_reviewed_heads_and_no_build(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert (
        'PHASE4_TASK47_REPAIR_STRATEGIES_HEAD="'
        '1f40e1b779cff9789bec382081040adf329f483e"'
    ) in lane
    for marker in (
        "PHASE4_TASK47_REPAIR_TESTS=(",
        "PHASE4_TASK47_REPAIR_STRATEGIES_TESTS=(",
        "phase4-task47-repair-backend",
        "phase4-task47-repair-frontend",
        "phase4-task47-repair-ui",
        "phase4-task47-repair-strategies",
        "Task 4.7 deployed observation images remain historical",
    ):
        assert marker in result.stdout or marker in lane
    repair_listing = result.stdout.split("phase4-task47-repair-backend", 1)[1]
    assert "alembic/versions/019_accounting_source_settlement.py" in repair_listing
    assert "tests/accounting/test_012_accounting_journal.py" in repair_listing
    assert "tests/accounting/test_observation_coordinator.py" in repair_listing
    assert "tests/accounting/test_reservation_concurrency_pg.py" in repair_listing
    assert "tests/accounting/test_restart_same_epoch.py" in repair_listing
    assert "tests/accounting/test_strategy_wallet_api.py" in repair_listing
    assert "tests/test_capital_summary_core_projection.py" in repair_listing
    assert "tests/ui/accounting_strategy_wallets_manager.spec.js" in repair_listing
    assert "docker build" not in repair_listing
    assert "docker tag" not in repair_listing
    assert "nt-v3-accounting-coordinator:latest" not in repair_listing
    phase4_execution = lane.rsplit('if [[ "$PHASE" == "phase4" ]]; then', 1)[1]
    first_build = phase4_execution.index(
        "run_child phase4-task46-manager-image"
    )
    prebuild = phase4_execution[:first_build]
    for marker in (
        "run_child phase4-task45-frontend-build",
        "run_child phase4-task45-frontend-contract",
        "run_child phase4-task45-ui",
        "run_phase4_task44_strategies",
        "run_task47_repair_prebuild_gates reuse",
    ):
        assert marker in prebuild
    assert "tests/accounting/test_019_accounting_source_settlement.py" in lane
    shared_gate = lane.split("run_task47_repair_prebuild_gates()", 1)[1].split(
        "\nreuse_phase4_task46_runner()", 1
    )[0]
    for marker in (
        "run_child phase4-task47-repair-backend",
        "${PHASE4_TASK47_REPAIR_TESTS[@]}",
        "run_child phase4-task47-repair-frontend-build",
        "run_child phase4-task47-repair-frontend-contract",
        "run_child phase4-task47-repair-ui",
        "run_phase4_task44_strategies",
        "run_child phase4-task47-repair-equivalence",
        "verify_task47_repair_prebuild_coverage",
    ):
        assert marker in shared_gate
    verifier = lane.split("verify_task47_repair_prebuild_coverage()", 1)[1].split(
        "\nrun_task47_repair_prebuild_gates()", 1
    )[0]
    for marker in (
        "PHASE4_TASK45_FRONTEND_TESTS",
        "PHASE4_TASK47_REPAIR_FRONTEND_TESTS",
        "PHASE4_TASK44_STRATEGIES_TESTS",
        "PHASE4_TASK47_S3_TESTS",
        "PHASE4_TASK47_REPAIR_STRATEGIES_TESTS",
        "PHASE4_TASK47_REPAIR_STRATEGIES_HEAD",
        "STRATEGIES_TESTED_SHA",
    ):
        assert marker in verifier
    standalone = lane.rsplit(
        'if [[ "$ACTION" == "--build-task47-coordinator" ]]; then', 1
    )[1].split('if [[ "$PHASE" == "phase4" ]]; then', 1)[0]
    assert standalone.index("run_task47_repair_prebuild_gates execute") < (
        standalone.index("build_task47_coordinator")
    )


def test_phase4_task47_repair_freezes_immutable_migration_hashes(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "phase4-task47-immutable-migration-manifest" in result.stdout
    for relative in (
        "alembic/versions/014_extend_strategy_accounting.py",
        "alembic/versions/015_fix_nui_pnl_misattribution.py",
        "alembic/versions/016_fixed_capital_reservations.py",
    ):
        digest = hashlib.sha256((repo_root / relative).read_bytes()).hexdigest()
        assert f"sha256: {relative}={digest}" in result.stdout


def test_task47_coordinator_runtime_proof_is_offline_read_only_and_closed(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()

    assert "verify_task47_coordinator_runtime()" in lane
    runtime = lane.split("verify_task47_coordinator_runtime()", 1)[1].split(
        "\nbuild_task47_coordinator()", 1
    )[0]
    for marker in (
        "--pull=never",
        "--network none",
        "--read-only",
        "--rm",
        "import main",
        "import repository",
        "import ledger",
        "import reconciliation",
        "import attribution",
        "ACCOUNTING_MODE=off",
        "STRATEGY_ACCOUNTING_MODE=off",
        "CAPITAL_RESERVATION_MODE=off",
        "COORDINATOR_OFFLINE_SMOKE=PASS",
        "python -m pip freeze --all | LC_ALL=C sort",
        "dpkg-query -W",
        "TASK47_COORDINATOR_PIP_FREEZE_SHA256",
        "TASK47_COORDINATOR_DPKG_QUERY_SHA256",
        "TASK47_COORDINATOR_RUNTIME_IMAGE_BEFORE",
        "TASK47_COORDINATOR_RUNTIME_IMAGE_AFTER",
        "TASK47_COORDINATOR_CONTAINER_REFS",
    ):
        assert marker in runtime


def test_task47_coordinator_build_is_single_isolated_and_never_retags_latest(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()

    assert "build_task47_coordinator()" in lane
    build = lane.split("build_task47_coordinator()", 1)[1].split(
        '\nif [[ "$ACTION" == "--build-task47-coordinator" ]]', 1
    )[0]
    assert build.count('git archive --format=tar "$NT_COMMIT"') == 1
    assert build.count("docker build") == 1
    assert build.count("ops/accounting-coordinator/Dockerfile") >= 1
    assert "nt-v3-accounting-task47-coordinator:$SHORT_COMMIT" in build
    assert "accounting-phase4-task47" in build
    assert "ntv3.release.component=accounting-coordinator" in build
    assert "verify_task47_coordinator_runtime" in build
    assert "--tag nt-v3-accounting-coordinator:latest" not in build
    assert "-t nt-v3-accounting-coordinator:latest" not in build
    assert "docker tag" not in build


def test_task47_demo_reset_packet_binds_six_strategy_identities_and_overlays(
    repo_root: Path,
) -> None:
    packet = (
        repo_root
        / "docs/sys_docs/_forensics/accounting/phase4/task47-demo-reset"
    )
    inventory = json.loads((packet / "overlay-inventory.json").read_text())
    patch = (packet / "operator-overlays.patch").read_text()

    expected = {
        "S3": ("s3_machete_v8b_binance_nt", "s3-machete-v8b.yml"),
        "S4": ("s4_ralli_v1_binance_nt", "s4-ralli-v1.yml"),
        "S5": ("s5_elliotv5ho_30m_binance_nt", "s5-elliot-v5ho-30m.yml"),
        "S6": ("at_v11_ho_binance_nt", "at-v11-ho.yml"),
        "S8": ("s8_elliotv5ho_5m_binance_nt", "s8-elliotv5ho-5m.yml"),
        "S11": ("ns4dca_ctl_binance_nt", "ns4dca-ctl.yml"),
    }
    observed = {
        item["slot"]: (item["strategy_id"], item["overlay_name"])
        for item in inventory["strategies"]
    }
    assert observed == expected
    strategies_repo = Path(inventory["strategies_repository"]["path"])
    for item in inventory["strategies"]:
        assert (strategies_repo / item["strategies_path"]).is_dir()
        for evidence_path in item["identity_evidence"]:
            evidence = strategies_repo / evidence_path
            assert evidence.is_file(), evidence
            assert item["strategy_id"] in evidence.read_text(), evidence
    assert inventory["source_worktree"]["head"] == (
        "741efbecf7e71e9b50724aaacacbb310389762f4"
    )
    assert inventory["operator_overlay_mutation"] == "NOT_APPLIED"
    assert len(inventory["ignored_operator_overlays"]) == 5
    for item in inventory["ignored_operator_overlays"]:
        assert item["git_ignored"] is True
        assert item["original_sha256"] == item["post_preparation_sha256"]
        assert item["container"]["compose_project"] == "nt-v3"
        assert item["container"]["image_id"].startswith("sha256:")

    mode_line = (
        "      CAPITAL_RESERVATION_MODE: "
        "${CAPITAL_RESERVATION_MODE-off}"
    )
    assert patch.count(f"+{mode_line}") == 5
    assert "CAPITAL_RESERVATION_MODE:-off" not in patch
    for _slot, (_strategy_id, overlay_name) in expected.items():
        if overlay_name != "ns4dca-ctl.yml":
            assert f"strategies.d/{overlay_name}" in patch

    for relative in (
        "strategies.d/ns4dca-ctl.yml",
        "strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example",
    ):
        tracked = (repo_root / relative).read_text()
        assert "CAPITAL_RESERVATION_MODE: ${CAPITAL_RESERVATION_MODE-off}" in tracked
        assert "${CAPITAL_RESERVATION_MODE:-off}" not in tracked


def test_task47_demo_reset_packet_freezes_capital_and_fail_closed_preflight(
    repo_root: Path,
) -> None:
    packet = (
        repo_root
        / "docs/sys_docs/_forensics/accounting/phase4/task47-demo-reset"
    )
    targets = json.loads((packet / "fixed-targets.json").read_text())
    checklist = (packet / "reset-checklist.md").read_text()

    by_slot = {item["slot"]: item for item in targets["targets"]}
    assert set(by_slot) == {"S3", "S4", "S5", "S6", "S8", "S11"}
    assert {item["fixed_capital_usdt"] for item in by_slot.values()} == {"400"}
    assert targets["total_fixed_capital_usdt"] == "2400"
    assert targets["residual_owner"] == "HOUSE"
    for slot in ("S3", "S4", "S5", "S6", "S8"):
        assert by_slot[slot]["pool_kind"] == "FUTURES"
        assert by_slot[slot]["max_leverage"] == "3"
        assert by_slot[slot]["gross_exposure_ceiling_usdt"] == "1200"
    assert by_slot["S11"]["pool_kind"] == "SPOT"
    assert by_slot["S11"]["max_leverage"] == "1"
    assert by_slot["S11"]["gross_exposure_ceiling_usdt"] == "400"
    spot_asset_policy = targets["unselected_spot_asset_policy"]
    assert spot_asset_policy == {
        "ownership": "HOUSE/UNALLOCATED_ASSETS",
        "strategy_capital_effect": "excluded",
        "opt_in_required": True,
        "opt_in_authority": "explicit user-selected trading market",
    }

    for required_stop in (
        "signed balance is below `2400 USDT`",
        "position is non-flat",
        "configured strategy-traded Spot asset",
        "open order exists",
        "pool or epoch identity differs",
        "signed evidence is stale",
        "target vector or version/hash differs",
        "Do not use a Binance withdrawal as a test",
        "wait for the operator to confirm the Binance demo reset is complete",
    ):
        assert required_stop in checklist
    assert "unselected non-USDT balances do not block" in checklist
    assert "HOUSE/UNALLOCATED_ASSETS" in checklist


def test_task47_futures_ceiling_matches_reviewed_regime_sources(
    repo_root: Path,
) -> None:
    strategies_repo = Path(
        "/home/neelesh/.config/superpowers/worktrees/"
        "Nautilus_Strategies/binance-accounting-phase4-integration"
    )
    s6 = (
        strategies_repo
        / "strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py"
    ).read_text()
    s8 = (
        strategies_repo
        / "strategies/S8/S8_ElliotV5HO_5m_Binance/core/regime_tracker.py"
    ).read_text()
    checklist = (
        repo_root
        / "docs/sys_docs/_forensics/accounting/phase4/task47-demo-reset/"
        "reset-checklist.md"
    ).read_text()

    for marker in (
        "leverage_state_a:       int  = 3",
        "leverage_state_b:       int  = 3",
        "leverage_state_c:       int  = 2",
        "leverage_state_d:       int  = 1",
    ):
        assert marker in s6
    assert 'REGIME_LEVERAGE = MappingProxyType({"A": 3, "B": 3, "C": 2, "D": 1})' in s8
    for slot in ("S3", "S4", "S5"):
        assert f"{slot}: explicit deployment cap `<= 3x`" in checklist


def test_phase4_nt_build_gate_rejects_dirty_and_untracked_inputs(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    lane_source = (repo_root / "scripts/test-accounting-release.sh").read_text()
    cases = (
        ("runner/Dockerfile", False),
        ("scripts/build-nautilus-wheel.sh", True),
        ("nautilus_core/nautilus_trader/core.py", False),
        ("nautilus_core/untracked_build_input.py", None),
    )

    for index, (relative, stage_change) in enumerate(cases):
        fixture = tmp_path / f"nt-release-{index}"
        fixture.mkdir()
        for tracked in (
            "scripts/test-accounting-release.sh",
            "scripts/build-nautilus-wheel.sh",
            "runner/Dockerfile",
            "runner/Dockerfile.ntcore-wheel",
            "runner/release-build-materials.env",
            "runner/requirements-ntcore-build.lock",
            "runner/requirements-runtime.lock",
            "nautilus_core/nautilus_trader/core.py",
        ):
            target = fixture / tracked
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                lane_source if tracked == "scripts/test-accounting-release.sh" else "fixture\n"
            )
        subprocess.run(["git", "init", "-q"], cwd=fixture, check=True)
        subprocess.run(
            ["git", "config", "user.email", "release-gate@example.invalid"],
            cwd=fixture,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Release Gate"],
            cwd=fixture,
            check=True,
        )
        subprocess.run(["git", "add", "."], cwd=fixture, check=True)
        subprocess.run(["git", "commit", "-qm", "fixture"], cwd=fixture, check=True)

        changed = fixture / relative
        changed.parent.mkdir(parents=True, exist_ok=True)
        changed.write_text("changed build input\n")
        if stage_change:
            subprocess.run(["git", "add", relative], cwd=fixture, check=True)

        result = subprocess.run(
            [
                "bash",
                "scripts/test-accounting-release.sh",
                "--verify-build-inputs",
                "phase4",
            ],
            cwd=fixture,
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode != 0, relative
        assert "NT-V3 release source must be clean" in result.stderr
        assert relative in result.stderr
        assert "build input tree sha256:" not in result.stdout


def test_phase4_nt_build_gate_allows_only_forensics_and_reports_tree(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    fixture = tmp_path / "nt-release-clean"
    fixture.mkdir()
    lane = fixture / "scripts/test-accounting-release.sh"
    lane.parent.mkdir()
    lane.write_text((repo_root / "scripts/test-accounting-release.sh").read_text())
    (fixture / "tracked.txt").write_text("tracked\n")
    subprocess.run(["git", "init", "-q"], cwd=fixture, check=True)
    subprocess.run(
        ["git", "config", "user.email", "release-gate@example.invalid"],
        cwd=fixture,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Release Gate"], cwd=fixture, check=True
    )
    subprocess.run(["git", "add", "."], cwd=fixture, check=True)
    subprocess.run(["git", "commit", "-qm", "fixture"], cwd=fixture, check=True)
    forensic = fixture / "docs/sys_docs/_forensics/accounting/phase4/run.md"
    forensic.parent.mkdir(parents=True)
    forensic.write_text("preserved\n")
    durable_bundle = (
        fixture
        / "docs/sys_docs/_forensics/accounting/phase4"
        / "task46-local-verification/invalid-attempt.log"
    )
    durable_bundle.parent.mkdir(parents=True)
    durable_bundle.write_text("preserved invalid attempt\n")
    test_result = fixture / "test-results/.last-run.json"
    test_result.parent.mkdir()
    test_result.write_text("{}\n")

    expected = subprocess.run(
        ["git", "ls-tree", "-r", "-z", "--full-tree", "HEAD"],
        cwd=fixture,
        capture_output=True,
        check=True,
    ).stdout
    expected_digest = hashlib.sha256(expected).hexdigest()
    result = subprocess.run(
        [
            "bash",
            "scripts/test-accounting-release.sh",
            "--verify-build-inputs",
            "phase4",
        ],
        cwd=fixture,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert f"build input tree sha256: {expected_digest}" in result.stdout


def test_phase4_nt_build_gate_rejects_ignored_prior_build_material(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    fixture = tmp_path / "nt-release-prior-build"
    fixture.mkdir()
    lane = fixture / "scripts/test-accounting-release.sh"
    lane.parent.mkdir()
    lane.write_text((repo_root / "scripts/test-accounting-release.sh").read_text())
    (fixture / ".gitignore").write_text("runner/wheelhouse/\n")
    subprocess.run(["git", "init", "-q"], cwd=fixture, check=True)
    subprocess.run(
        ["git", "config", "user.email", "release-gate@example.invalid"],
        cwd=fixture,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Release Gate"],
        cwd=fixture,
        check=True,
    )
    subprocess.run(["git", "add", "."], cwd=fixture, check=True)
    subprocess.run(["git", "commit", "-qm", "fixture"], cwd=fixture, check=True)
    prior_wheel = fixture / "runner/wheelhouse/amd64/prior.whl"
    prior_wheel.parent.mkdir(parents=True)
    prior_wheel.write_text("unexpected prior artifact\n")

    result = subprocess.run(
        [
            "bash",
            "scripts/test-accounting-release.sh",
            "--verify-build-inputs",
            "phase4",
        ],
        cwd=fixture,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "unexpected pre-existing build material" in result.stderr.lower()
    assert "runner/wheelhouse/amd64/prior.whl" in result.stderr


def test_task43_release_build_is_pinned_and_release_stage_is_rust_free(
    repo_root: Path,
) -> None:
    wheel_script = (repo_root / "scripts/build-nautilus-wheel.sh").read_text()
    wheel_dockerfile = (repo_root / "runner/Dockerfile.ntcore-wheel").read_text()
    runtime_dockerfile = (repo_root / "runner/Dockerfile").read_text()
    materials = (repo_root / "runner/release-build-materials.env").read_text()
    build_lock = (repo_root / "runner/requirements-ntcore-build.lock").read_text()
    runtime_lock = (repo_root / "runner/requirements-runtime.lock").read_text()

    assert "RUST_TOOLCHAIN_VERSION=1.93.1" in materials
    assert "RUSTUP_INIT_SHA256_AMD64=" in materials
    assert "RUSTUP_INIT_SHA256_ARM64=" in materials
    assert "RUSTUP_INIT_SHA256_URL" not in wheel_script
    assert "rustup-init.sha256" not in wheel_script
    assert 'source "$REPO_ROOT/runner/release-build-materials.env"' in wheel_script
    assert "--no-deps" in wheel_dockerfile
    assert "--require-hashes" in wheel_dockerfile
    assert " stable" not in wheel_dockerfile

    release_stage = runtime_dockerfile.split(
        " AS nt-core-release-wheel", 1
    )[1].split("\nFROM ", 1)[0]
    for forbidden in ("apt-get", "rustup", "build-essential", "clang", "gcc"):
        assert forbidden not in release_stage
    assert "--require-hashes" in release_stage
    assert "--no-deps" in release_stage
    assert 'if [ -f "${wheel_dir}/ntcore-build-materials.txt" ]; then' in release_stage
    assert 'printf \'%s\\n\' "uncollected"' in release_stage

    for lock_text in (build_lock, runtime_lock):
        requirement_lines = [
            line for line in lock_text.splitlines() if line and not line.startswith("#")
        ]
        assert requirement_lines
        assert all("==" in line and "--hash=sha256:" in line for line in requirement_lines)

    # The wheel builder supports both release architectures. Keep every
    # architecture-specific build wheel available under --require-hashes.
    assert (
        "numpy==1.26.4 "
        "--hash=sha256:675d61ffbfa78604709862923189bad94014bef562cc35cf61d3a07bba02a7ed "
        "--hash=sha256:9fad7dcb1aac3c7f0584a5a8133e3a43eeb2fe127f47e3632d43d677c66c102b"
    ) in build_lock
    assert (
        "cython==3.2.4 "
        "--hash=sha256:55b6c44cd30821f0b25220ceba6fe636ede48981d2a41b9bbfe3c7902ce44ea7 "
        "--hash=sha256:869487ea41d004f8b92171f42271fbfadb1ec03bede3158705d16cd570d6b891"
    ) in build_lock
    assert (
        "packaging==26.3 "
        "--hash=sha256:d7193f7c8e4e93f444fde0262bf90af30e16fa0ad0ad44cb553c87339b23cd1c"
    ) in build_lock


def test_task43_release_build_uses_the_exact_project_rust_toolchain(
    repo_root: Path,
) -> None:
    materials = (repo_root / "runner/release-build-materials.env").read_text()
    toolchain = (repo_root / "nautilus_core/rust-toolchain.toml").read_text()
    wheel_dockerfile = (repo_root / "runner/Dockerfile.ntcore-wheel").read_text()
    release_script = (repo_root / "scripts/test-accounting-release.sh").read_text()

    assert "RUST_TOOLCHAIN_VERSION=1.93.1" in materials
    assert 'channel = "1.93.1"' in toolchain
    assert 'channel = "stable"' not in toolchain
    assert "version =" not in toolchain

    project_build = wheel_dockerfile.split(
        "WORKDIR /build/nautilus_core", 1
    )[1]
    assert (
        'test "$(rustc --version | awk \'{print $2}\')" = '
        '"${RUST_TOOLCHAIN_VERSION}"'
    ) in project_build
    assert (
        'test "$(cargo --version | awk \'{print $2}\')" = '
        '"${RUST_TOOLCHAIN_VERSION}"'
    ) in project_build
    assert project_build.index("rustc --version") < project_build.index(
        "python -m pip wheel"
    )

    assert "nautilus_core/rust-toolchain.toml=" in release_script
    assert 'grep -Fq "rustc $RUST_TOOLCHAIN_VERSION ("' in release_script
    assert 'grep -Fqx "release: $RUST_TOOLCHAIN_VERSION"' in release_script
    assert 'grep -Fq "cargo $RUST_TOOLCHAIN_VERSION ("' in release_script


def test_phase4_release_uses_clean_archive_and_labels_complete_tree(
    repo_root: Path,
) -> None:
    lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    runtime_dockerfile = (repo_root / "runner/Dockerfile").read_text()

    assert 'git archive --format=tar "$NT_COMMIT"' in lane
    assert "verify_nt_release_source" in lane
    assert lane.count("verify_nt_release_source") >= 3
    assert "NTV3_BUILD_INPUT_TREE_SHA256" in lane
    assert "ntv3.build.input_tree_sha256" in lane
    assert "Build input tree SHA-256" in lane
    assert 'RELEASE_OUTPUT_DIR="$RELEASE_CONTEXT/runner/wheelhouse/$RELEASE_ARCH"' in lane
    assert "NTV3_BUILD_WHEEL_SHA256" in lane
    assert "ntv3.build.wheel_sha256" in lane
    assert "ntv3.build.wheel_sha256" in runtime_dockerfile


def test_ntcore_wheel_builder_isolates_parallel_exports(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    wheel_script = repo_root / "scripts/build-nautilus-wheel.sh"
    script_source = wheel_script.read_text()

    # Fail before invoking Docker on an implementation without the injectable,
    # per-run exporter boundary.
    assert "NTCORE_DOCKER_BIN" in script_source
    assert "mktemp -d" in script_source

    fake_docker = tmp_path / "fake-docker"
    fake_docker.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
destination=""
while [[ $# -gt 0 ]]; do
  if [[ "$1" == "--output" ]]; then
    destination="${2##*dest=}"
    shift 2
    continue
  fi
  shift
done
test -n "$destination"
mkdir -p "$destination"
printf '%s' "$FAKE_SENTINEL" > "$destination/nautilus_trader-1.224.0-cp312-cp312-manylinux_2_36_x86_64.whl"
printf '%s' "$FAKE_SENTINEL-materials" > "$destination/ntcore-build-materials.txt"
touch "$FAKE_READY_FILE"
if [[ -n "${FAKE_HOLD_FILE:-}" ]]; then
  while [[ -e "$FAKE_HOLD_FILE" ]]; do sleep 0.01; done
fi
"""
    )
    fake_docker.chmod(0o755)
    extract_root = tmp_path / "extracts"
    extract_root.mkdir()
    hold_a = tmp_path / "hold-a"
    hold_a.touch()
    ready_a = tmp_path / "ready-a"
    ready_b = tmp_path / "ready-b"
    output_a = tmp_path / "output-a"
    output_b = tmp_path / "output-b"

    common_env = {
        **os.environ,
        "ARCH": "amd64",
        "TMPDIR": str(extract_root),
        "NTCORE_DOCKER_BIN": str(fake_docker),
    }
    process_a = subprocess.Popen(
        ["bash", str(wheel_script)],
        cwd=repo_root,
        env={
            **common_env,
            "NTCORE_WHEEL_OUTPUT_DIR": str(output_a),
            "FAKE_SENTINEL": "alpha",
            "FAKE_READY_FILE": str(ready_a),
            "FAKE_HOLD_FILE": str(hold_a),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(200):
        if ready_a.exists():
            break
        time.sleep(0.01)
    assert ready_a.exists(), process_a.communicate(timeout=5)

    process_b = subprocess.run(
        ["bash", str(wheel_script)],
        cwd=repo_root,
        env={
            **common_env,
            "NTCORE_WHEEL_OUTPUT_DIR": str(output_b),
            "FAKE_SENTINEL": "bravo",
            "FAKE_READY_FILE": str(ready_b),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    hold_a.unlink()
    stdout_a, stderr_a = process_a.communicate(timeout=5)

    assert process_a.returncode == 0, (stdout_a, stderr_a)
    assert process_b.returncode == 0, (process_b.stdout, process_b.stderr)
    for output, sentinel in ((output_a, "alpha"), (output_b, "bravo")):
        wheels = list(output.glob("nautilus_trader-*.whl"))
        assert len(wheels) == 1
        assert wheels[0].read_text() == sentinel
        assert (output / "ntcore-build-materials.txt").read_text() == (
            f"{sentinel}-materials"
        )
    assert list(extract_root.iterdir()) == []


def test_phase4_checkpoint_requires_explicit_strategies_checkout(
    repo_root: Path,
) -> None:
    env = os.environ.copy()
    env.pop("STRATEGIES_REPO", None)
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--check-planned", "phase4"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 3
    assert "STRATEGIES_REPO is required" in result.stderr


def test_phase4_checkpoint_rejects_dirty_strategies_checkout(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    _init_git_repo(strategies_repo)
    (strategies_repo / "dirty.txt").write_text("not committed\n")
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--check-planned", "phase4"],
        cwd=repo_root,
        env={**os.environ, "STRATEGIES_REPO": str(strategies_repo)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 3
    assert "Strategies checkout must be clean" in result.stderr


def test_phase4_manifest_names_every_explicit_later_task_artifact(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--list", "phase4"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    for relative in (
        "scripts/role-separation-grants.sql",
        "tests/test_p1_05_role_separation_grants.py",
        "nui/sdk/client.py",
        "nautilus_core/nautilus_trader/adapters/binance/config.py",
        "nautilus_core/nautilus_trader/adapters/binance/futures/execution.py",
        "Nautilus_Strategies/strategies/shared/strategy_capital.py",
        "Nautilus_Strategies/strategies/shared/futures_risk.py",
        "Nautilus_Strategies/strategies/shared/order_sizing.py",
        "Nautilus_Strategies/strategies/run.py",
        "nui/manager/accounting_admin.py",
        "nui/manager/routers/accounting.py",
        "nui/manager/routers/reports.py",
        "nui/manager/static/v3/data/nt_data.js",
        "nui/manager/static/v3/components/v3_app.jsx",
        "nui/manager/static/v3/components/v3_ext.jsx",
        "nui/manager/static/v3/dist/v3_app.js",
        "nui/manager/static/v3/dist/v3_ext.js",
        "tests/test_frontend_build.py",
        "tests/test_capital_summary_core_projection.py",
        "tests/ui/manager_db_fixture_server.py",
        "ops/telegram-relay/queries.py",
        "ops/telegram-relay/bot_handler.py",
    ):
        assert relative in result.stdout, relative


def test_phase4_futures_readback_time_cases_are_derived_at_test_execution(
    repo_root: Path,
) -> None:
    fixture = (
        repo_root
        / "nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py"
    ).read_text()
    test_start = fixture.index(
        "def test_enforce_rejects_malformed_stale_future_or_cross_identity_readback("
    )
    test_end = fixture.index(
        "def test_enforce_revalidates_readback_freshness_on_retry(",
        test_start,
    )
    parametrization_start = fixture.rindex("@pytest.mark.parametrize", 0, test_start)
    case = fixture[parametrization_start:test_end]

    assert 'readback_time_case' in case
    assert '{}, "STALE", "STALE"' in case
    assert '{}, "FUTURE", "FUTURE"' in case
    assert 'if readback_time_case == "STALE":' in case
    assert 'elif readback_time_case == "FUTURE":' in case
    assert "datetime.now(UTC) - timedelta(seconds=31)" in case
    assert "datetime.now(UTC) + timedelta(seconds=2)" in case
    assert "datetime.now(UTC)" not in case[: case.index("def test_enforce_")]


def test_phase4_plan_defers_operator_overlay_mutation_to_deployment(
    repo_root: Path,
) -> None:
    plan = (
        repo_root
        / "docs/superpowers/plans/2026-10-30-binance-pnl-phase4-execution.md"
    ).read_text()
    task41 = plan[plan.index("### Task 4.1"):plan.index("### Task 4.2")]
    task47 = plan[plan.index("### Task 4.7"):plan.index("## Handoff after Phase 4")]
    assert "tracked S11 overlay and runner template" in task41
    assert "Do not claim all six operator-managed overlays" in task41
    for overlay in (
        "at-v11-ho.yml",
        "s3-machete-v8b.yml",
        "s4-ralli-v1.yml",
        "s5-elliot-v5ho-30m.yml",
        "s8-elliotv5ho-5m.yml",
    ):
        assert overlay in task47


def test_phase4_checkpoint_rejects_changed_task44_artifact(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    script = tmp_path / "scripts/test-accounting-release.sh"
    script.parent.mkdir(parents=True)
    script.write_text((repo_root / "scripts/test-accounting-release.sh").read_text())
    planned = tmp_path / "nui/sdk/client.py"
    planned.parent.mkdir(parents=True)
    planned.write_text("# intentionally changed Phase 4 Task 4.3 artifact\n")

    strategies_repo = tmp_path / "strategies"
    _init_git_repo(strategies_repo)
    result = subprocess.run(
        ["bash", str(script), "--check-planned", "phase4"],
        cwd=tmp_path,
        env={**os.environ, "STRATEGIES_REPO": str(strategies_repo)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Phase 4 Task 4.4 source manifest is stale" in result.stderr
    assert "nui/sdk/client.py" in result.stderr


def test_phase3_requires_strategies_checkout_before_running(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    env = os.environ.copy()
    env.pop("STRATEGIES_REPO", None)
    env.update(
        ACCOUNTING_EVIDENCE_ROOT=str(tmp_path / "evidence"),
        ACCOUNTING_RELEASE_INJECT_FAIL_SECTION="phase3-settings-reuse-contract",
    )

    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "phase3"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 3
    assert "STRATEGIES_REPO is required for phase3" in result.stderr
    assert "injecting deliberate test failure" not in result.stdout


def test_phase3_rejects_unverifiable_strategy_status_before_running(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    _init_git_repo(strategies_repo)
    env = _fast_lane_env(tmp_path, strategies_repo, status_error_on_call=1)
    env["ACCOUNTING_RELEASE_INJECT_FAIL_SECTION"] = "phase3-settings-reuse-contract"

    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "phase3"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Unable to verify Strategies checkout status" in output
    assert "injecting deliberate test failure" not in output
    assert "tests/test_identity_repair_executor.py" not in result.stdout


def test_phase3_checkpoint_is_clear_before_feature_artifacts_exist(
    repo_root: Path,
) -> None:
    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--check-planned", "phase3"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_phase3_checkpoint_accepts_collected_strategy_policy_tests(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "Nautilus_Strategies"
    tests_dir = strategies_repo / "tests"
    tests_dir.mkdir(parents=True)
    for filename in (
        "test_strategy_accounting_runner.py",
        "test_strategy_capital_config.py",
        "test_strategy_accounting_entry_paths.py",
    ):
        (tests_dir / filename).write_text("# collected Phase 3 strategy test\n")

    result = subprocess.run(
        ["bash", "scripts/test-accounting-release.sh", "--check-planned", "phase3"],
        cwd=repo_root,
        env={**os.environ, "STRATEGIES_REPO": str(strategies_repo)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_phase3_checkpoint_rejects_materialized_planned_artifact(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    script = tmp_path / "scripts/test-accounting-release.sh"
    script.parent.mkdir(parents=True)
    script.write_text((repo_root / "scripts/test-accounting-release.sh").read_text())
    planned = tmp_path / "tests/accounting/test_fleet_allocation_config.py"
    planned.parent.mkdir(parents=True)
    planned.write_text("# intentionally materialized planned Phase 3 test\n")

    result = subprocess.run(
        ["bash", str(script), "--check-planned", "phase3"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "integrate planned later-task artifact into lane" in result.stderr
    assert "tests/accounting/test_fleet_allocation_config.py" in result.stderr


def test_phase3_checkpoint_accepts_collected_reset_artifacts(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    script = tmp_path / "scripts/test-accounting-release.sh"
    script.parent.mkdir(parents=True)
    script.write_text((repo_root / "scripts/test-accounting-release.sh").read_text())
    collected_reset = (
        "tests/accounting/test_accounting_reset_api.py",
        "tests/accounting/test_reset_allocations_atomic.py",
    )
    for relative in collected_reset:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_root / relative, target)

    result = subprocess.run(
        ["bash", str(script), "--check-planned", "phase3"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def _preflight_compose_validator(repo_root: Path) -> str:
    source = (repo_root / "scripts/preflight.sh").read_text()
    start_marker = "# BEGIN_STRATEGY_ACCOUNTING_COMPOSE_VALIDATOR"
    end_marker = "# END_STRATEGY_ACCOUNTING_COMPOSE_VALIDATOR"
    assert start_marker in source
    assert end_marker in source
    return source.split(start_marker, 1)[1].split(end_marker, 1)[0]


def test_preflight_validates_resolved_runner_environment_not_raw_occurrences(
    repo_root: Path,
) -> None:
    validator = _preflight_compose_validator(repo_root)

    def validate(
        payload: dict,
        expected_accounting: str = "off",
        expected_reservation: str = "off",
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                "python3", "-c", validator,
                expected_accounting, expected_reservation,
            ],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
        )

    runner = {
        "image": "nt-v3-nautilus-runner:latest",
        "labels": {"nautilus.strategy_id": "S11"},
        "environment": {
            "STRATEGY_ACCOUNTING_MODE": "off",
            "CAPITAL_RESERVATION_MODE": "off",
        },
    }
    assert validate({"services": {"s11": runner}}).returncode == 0

    for invalid_runner in (
        {**runner, "environment": {}},
        {
            **runner,
            "environment": {
                "STRATEGY_ACCOUNTING_MODE": "shadow",
                "CAPITAL_RESERVATION_MODE": "off",
            },
        },
        {
            **runner,
            "environment": {
                "STRATEGY_ACCOUNTING_MODE": "off",
                "CAPITAL_RESERVATION_MODE": "observe",
            },
        },
        {
            **runner,
            "environment": {
                "STRATEGY_ACCOUNTING_MODE": "off",
                "CAPITAL_RESERVATION_MODE": "",
            },
        },
        {
            **runner,
            "environment": {
                "STRATEGY_ACCOUNTING_MODE": "off",
                "CAPITAL_RESERVATION_MODE": "invalid",
            },
        },
    ):
        payload = {
            "x-raw-extension": {"STRATEGY_ACCOUNTING_MODE": "off"},
            "services": {
                "unrelated": {
                    "environment": {"STRATEGY_ACCOUNTING_MODE": "off"},
                },
                "s11": invalid_runner,
            },
        }
        result = validate(payload)
        assert result.returncode != 0
        assert "s11" in result.stderr

    result = validate({"services": {"s11": runner}}, expected_reservation="")
    assert result.returncode != 0
    assert "CAPITAL_RESERVATION_MODE" in result.stderr


def test_phase3_platform_and_runner_mode_wiring_defaults_off(repo_root: Path) -> None:
    compose = (repo_root / "docker-compose.yml").read_text()
    for service in (
        "manager",
        "accounting-coordinator",
        "spot-accounting-coordinator",
        "telegram-relay",
    ):
        match = re.search(
            rf"^  {re.escape(service)}:\n(?P<body>.*?)(?=^  [a-z][a-z0-9-]*:\n|\Z)",
            compose,
            flags=re.MULTILINE | re.DOTALL,
        )
        assert match is not None, service
        assert (
            'STRATEGY_ACCOUNTING_MODE: "${STRATEGY_ACCOUNTING_MODE:-off}"'
            in match.group("body")
        ), service

    for relative in (
        "strategies.d/ns4dca-ctl.yml",
        "strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example",
    ):
        overlay = (repo_root / relative).read_text()
        assert "STRATEGY_ACCOUNTING_MODE: ${STRATEGY_ACCOUNTING_MODE:-off}" in overlay

    preflight = (repo_root / "scripts/preflight.sh").read_text()
    assert "STRATEGY_ACCOUNTING_MODE" in preflight
    assert 'STRATEGY_ACCOUNTING_MODE="${STRATEGY_ACCOUNTING_MODE-off}"' in preflight
    assert "off|shadow|display" in preflight
    assert 'source "$REPO_ROOT/scripts/lib/_overlay_args.sh"' in preflight
    assert "collect_overlay_names RUNNER_OVERLAYS" in preflight
    assert "docker compose" in preflight
    assert "config --format json" in preflight
    assert "grep -E" not in preflight


def test_spot_accounting_coordinator_has_measured_startup_memory_headroom(
    repo_root: Path,
) -> None:
    compose = (repo_root / "docker-compose.yml").read_text()
    match = re.search(
        r"^  spot-accounting-coordinator:\n(?P<body>.*?)(?=^  [a-z][a-z0-9-]*:\n|\Z)",
        compose,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match is not None
    assert "mem_limit: 256m" in match.group("body")
    release_lane = (repo_root / "scripts/test-accounting-release.sh").read_text()
    assert '"docker-compose.yml=' in release_lane


def test_phase4_platform_and_tracked_runner_mode_wiring_preserves_explicit_empty(
    repo_root: Path,
) -> None:
    compose = (repo_root / "docker-compose.yml").read_text()
    for service in (
        "manager",
        "accounting-coordinator",
        "spot-accounting-coordinator",
        "telegram-relay",
    ):
        match = re.search(
            rf"^  {re.escape(service)}:\n(?P<body>.*?)(?=^  [a-z][a-z0-9-]*:\n|\Z)",
            compose,
            flags=re.MULTILINE | re.DOTALL,
        )
        assert match is not None, service
        assert (
            'CAPITAL_RESERVATION_MODE: "${CAPITAL_RESERVATION_MODE-off}"'
            in match.group("body")
        )
        assert "${CAPITAL_RESERVATION_MODE:-off}" not in match.group("body")

    for relative in (
        "strategies.d/ns4dca-ctl.yml",
        "strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example",
    ):
        overlay = (repo_root / relative).read_text()
        assert "CAPITAL_RESERVATION_MODE: ${CAPITAL_RESERVATION_MODE-off}" in overlay
        assert "${CAPITAL_RESERVATION_MODE:-off}" not in overlay

    preflight = (repo_root / "scripts/preflight.sh").read_text()
    assert 'CAPITAL_RESERVATION_MODE="${CAPITAL_RESERVATION_MODE-off}"' in preflight
    assert "off|observe|enforce" in preflight


def test_phase4_invalid_mode_is_validated_before_manager_relay_and_coordinator_io(
    repo_root: Path,
) -> None:
    manager = (repo_root / "nui/manager/manager.py").read_text()
    assert manager.index("_SETTINGS = get_settings()") < manager.index(
        "from .auth import"
    )

    relay = (repo_root / "ops/telegram-relay/relay.py").read_text()
    relay_init = relay[relay.index("    def __init__(self) -> None:"):relay.index("    def _validate_token_on_startup")]
    assert relay_init.index("get_settings()") < relay_init.index("_read_secret(")
    assert relay_init.index("get_settings()") < relay_init.index("resolve_dsn_or_none(")

    coordinator = (repo_root / "ops/accounting-coordinator/main.py").read_text()
    run = coordinator[coordinator.index("def run() -> None:"):]
    assert run.index("settings = get_settings()") < run.index("psycopg2.connect(")


def test_phase4_reuses_existing_capabilities_without_parallel_owners(
    repo_root: Path,
) -> None:
    semantic_audit = _boundary_auditor(repo_root, "audit_hard_do_not_create_registry")
    assert semantic_audit(repo_root) == []
    reuse_audit = _boundary_auditor(repo_root, "audit_accounting_reuse")
    assert reuse_audit(repo_root) == []

    source = "\n".join(
        path.read_text(errors="replace")
        for base in (repo_root / "nui", repo_root / "ops")
        for path in base.rglob("*.py")
    )
    assert source.count('@router.get("/account-state")') == 1
    assert source.count('@router.get("/reports/capital-summary")') == 1
    assert source.count("window.NTStore = {") == 0  # JavaScript is checked below.

    ui_source = "\n".join(
        path.read_text(errors="replace")
        for path in (repo_root / "nui/manager/static/v3").rglob("*")
        if path.is_file() and path.suffix in {".js", ".jsx"}
    )
    assert ui_source.count("window.NTStore = {") == 1
    assert ui_source.count("window.NTBus = {") == 1

    canonical = (repo_root / "nui/sdk/venue_binance.py").read_text()
    assert "def _make_signer(" in canonical
    assert "def _credentials_and_signer(" in canonical
    assert not (repo_root / "nui/sdk/capital_reservation_client.py").exists()
    assert not (repo_root / "ops/accounting-coordinator/claim_registry.py").exists()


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
    assert "Init schema count: `57 (verified; no deselection)`" in evidence
    assert "Known baseline debt" not in evidence
    assert "Strategy section: `SKIP (reference-only; STRATEGIES_REPO not set)`" in evidence
    assert "Result: `FAIL (exit 97)`" in evidence


def test_phase3_evidence_names_task31_through_task35_collected_scope(
    repo_root: Path,
    tmp_path: Path,
) -> None:
    strategies_repo = tmp_path / "strategies"
    _init_git_repo(strategies_repo)
    env = _fast_lane_env(tmp_path, strategies_repo)
    env["ACCOUNTING_RELEASE_INJECT_FAIL_SECTION"] = "phase3-settings-reuse-contract"

    result = subprocess.run(
        ["./scripts/test-accounting-release.sh", "phase3"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 97
    evidence = next((tmp_path / "evidence/phase3").glob("*.md")).read_text()
    assert "Phase 3 Task 3.1 schema/core: `COLLECTED`" in evidence
    assert "Phase 3 Task 3.2 client/SDK and strategy entry paths: `COLLECTED`" in evidence
    assert "Phase 3 Task 3.3 fill/fee/funding attribution: `COLLECTED`" in evidence
    assert "Phase 3 Task 3.4 strategy wallets/UI: `COLLECTED`" in evidence
    assert "Phase 3 Task 3.5 reset allocations: `COLLECTED`" in evidence
    assert "Phase 3 later-task modules" not in evidence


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

    calendar = "SELECT public.initialize_accounting_risk_timezone('UTC')"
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


def test_accounting_coordinator_image_copies_strategy_attribution_module(
    repo_root: Path,
) -> None:
    dockerfile = (
        repo_root / "ops/accounting-coordinator/Dockerfile"
    ).read_text()
    assert (
        "COPY ops/accounting-coordinator/attribution.py /app/attribution.py"
        in dockerfile
    )


def test_phase3_hard_do_not_create_registry(repo_root: Path) -> None:
    forbidden_paths = (
        "nui/sdk/strategy_accounting.py",
        "strategies/shared/strategy_accounting.py",
        "nui/manager/routers/strategy_wallets.py",
        "nui/manager/static/v3/data/strategy_wallet_store.js",
        "nui/manager/static/v3/data/strategy_wallet_poller.js",
        "nui/manager/static/v3/components/strategy_wallet_modal.jsx",
        "nui/manager/strategy_wallet_auth.py",
        "ops/accounting-coordinator/strategy_wallet_ledger.py",
    )
    for relative in forbidden_paths:
        assert not (repo_root / relative).exists(), relative

    schema_files = [
        *repo_root.glob("postgres/**/*.sql"),
        *repo_root.glob("alembic/versions/*.py"),
    ]
    schema = "\n".join(path.read_text(errors="replace") for path in schema_files)
    for relation in (
        "strategy_order_intents",
        "strategy_position_claims",
        "strategy_capital_accounts",
    ):
        assert re.search(rf"\b{relation}\b", schema) is None, relation

    assert _wallet_route_violations(repo_root / "nui/manager") == []

    for root, suffixes in (
        (repo_root / "nui/manager/static/v3", {".js", ".jsx"}),
        (repo_root / "nui/manager", {".py"}),
        (repo_root / "ops/accounting-coordinator", {".py"}),
    ):
        for path in root.rglob("*"):
            if path.suffix not in suffixes:
                continue
            compact_name = re.sub(r"[^a-z0-9]", "", path.stem.lower())
            assert not (
                "wallet" in compact_name
                and any(
                    owner in compact_name
                    for owner in ("store", "poller", "modal", "auth", "ledger")
                )
            ), path.relative_to(repo_root).as_posix()


def _wallet_route_violations(manager_root: Path) -> list[str]:
    """Return decorated or registered constant wallet routes in manager code."""
    route_methods = {
        "get",
        "post",
        "put",
        "patch",
        "delete",
        "options",
        "head",
        "api_route",
    }
    registration_methods = {"add_api_route", "add_route"}

    def constant_path(call: ast.Call) -> str | None:
        route_node = call.args[0] if call.args else None
        if route_node is None:
            route_node = next(
                (
                    keyword.value
                    for keyword in call.keywords
                    if keyword.arg == "path"
                ),
                None,
            )
        if isinstance(route_node, ast.Constant) and isinstance(route_node.value, str):
            return route_node.value
        return None

    violations: list[str] = []
    for path in manager_root.rglob("*.py"):
        source = path.read_text(errors="replace")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                calls = node.decorator_list
                allowed_methods = route_methods
            elif isinstance(node, ast.Call):
                calls = (node,)
                allowed_methods = registration_methods
            else:
                continue
            for call in calls:
                if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                    continue
                method = call.func.attr.lower()
                route_path = constant_path(call)
                if (
                    method in allowed_methods
                    and route_path is not None
                    and "wallet" in route_path.lower()
                ):
                    violations.append(f"{path.name}:{method}:{route_path}")
    return violations


def test_phase3_wallet_route_guard_catches_decorator_bypass_forms(
    tmp_path: Path,
) -> None:
    manager_root = tmp_path / "nui/manager"
    router_root = manager_root / "routers"
    router_root.mkdir(parents=True)
    (router_root / "canonical.py").write_text(
        "@router.get('/reports/capital-summary')\n"
        "def capital_summary(): ...\n"
        "@router.get('/strategies/{sid}/profit')\n"
        "def profit(): ...\n"
    )
    bypasses = {
        "get_double.py": '@other.get("/wallet")\ndef route(): ...\n',
        "post_single.py": "@wallet_router.post('/strategy-wallet')\ndef route(): ...\n",
        "put.py": "@api.put('/wallet/allocation')\ndef route(): ...\n",
        "patch.py": "@api.patch('/wallet/allocation')\ndef route(): ...\n",
        "delete.py": "@api.delete('/wallet/allocation')\ndef route(): ...\n",
        "head_keyword.py": "@api.head(path='/wallet')\ndef route(): ...\n",
        "options.py": '@other.options("/wallet/options")\ndef route(): ...\n',
        "api_route.py": (
            "@custom.api_route('/wallet/rebuild', methods=['PUT'])\n"
            "def route(): ...\n"
        ),
    }
    for name, source in bypasses.items():
        (router_root / name).write_text(source)

    (manager_root / "outside_router.py").write_text(
        "@legacy_wallet_router.get('/wallet/outside-router')\n"
        "def route(): ...\n"
    )
    (manager_root / "registrations.py").write_text(
        "router.add_api_route('/wallet/programmatic', handler, methods=['GET'])\n"
        'app.add_route("/wallet/raw", handler)\n'
    )
    (manager_root / "plain_strings.py").write_text(
        "# /wallet/comment-only\n"
        "WALLET_HELP = '/wallet/not-a-route'\n"
    )
    bypasses.update(
        {
            "outside_router.py": "",
            "registrations.py": "",
        }
    )

    violating_files = {
        violation.split(":", 1)[0]
        for violation in _wallet_route_violations(manager_root)
    }
    assert violating_files == set(bypasses)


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
