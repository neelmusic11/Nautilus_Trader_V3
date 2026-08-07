from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
NT_DATA = REPO_ROOT / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP_JSX = REPO_ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"


def test_ntbus_recovery_methods_exist():
    body = NT_DATA.read_text()

    assert "listRecoveryActions" in body
    assert "listRecoveryTargets" in body
    assert "runRecoveryAction" in body
    assert "pollRecoveryOp" in body
    assert "/api/v1/admin/recovery/actions/" in body
    assert "/api/v1/admin/recovery/targets" in body


def test_recovery_store_tracks_targets_and_active_op():
    body = NT_DATA.read_text()

    assert "recovery:" in body
    assert "activeOp" in body
    assert "lastOps" in body
    assert "targets" in body


def test_health_page_manual_recovery_panel():
    body = APP_JSX.read_text()

    assert "Manual recovery" in body
    assert "Restart updater: startup catch-up" in body
    assert "Clear stale Redis slot" in body
    assert "Quiet fleet restart" in body
    assert "Restart + reconcile" in body
    assert "Clean restart" in body
    assert "_recoveryAction" in body


def test_health_page_uses_backend_recovery_targets_not_name_heuristic():
    body = APP_JSX.read_text()

    assert "NTStore.recovery.targets" in body
    assert "const infraContainers = new Set" not in body
    assert 'startsWith("nt-v3-") && !infraContainers' not in body


def test_recovery_ui_has_no_arbitrary_command_input():
    body = APP_JSX.read_text().lower()

    assert "command textarea" not in body
    assert "shell command" not in body
    assert "run arbitrary" not in body
