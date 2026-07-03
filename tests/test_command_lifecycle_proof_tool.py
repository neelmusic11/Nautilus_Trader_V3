from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL = REPO_ROOT / "scripts" / "verify-command-lifecycle-e2e.py"


def test_command_lifecycle_proof_tool_exists_and_is_executable():
    assert TOOL.exists(), "missing command lifecycle proof harness"
    assert TOOL.stat().st_mode & 0o111, "proof harness must be executable"


def test_command_lifecycle_proof_tool_has_safe_modes():
    text = TOOL.read_text()

    assert "live-read-only" in text
    assert "disposable-e2e" in text
    assert "enqueue_command" in text
    assert "target_position_ids" in text
    assert "CommandProjection" in text
    assert "INSERT INTO strategies" in text
    assert "UPDATE nui_commands" in text
    assert "status='processing'" in text
    assert "lease_expires_ts=NULL" in text
    assert "project_position_event" in text
