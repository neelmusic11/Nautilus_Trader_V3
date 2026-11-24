from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "nui/manager/static/v3/data/nt_data.js"
APP = ROOT / "nui/manager/static/v3/components/v3_app.jsx"
EXT = ROOT / "nui/manager/static/v3/components/v3_ext.jsx"


def test_ui_store_and_bus_use_only_identity_repair_api():
    data = DATA.read_text(encoding="utf-8")
    assert "identityRepairs:" in data
    assert 'apiFetch("/api/v1/identity-repairs?limit=50&offset=0")' in data
    assert 'apiFetch("/api/v1/identity-repairs/" + encodeURIComponent(repairId))' in data
    assert 'apiFetch("/api/v1/identity-repairs/commands"' in data
    assert "repair_id: repairId" in data
    assert "expected_candidate_version: candidateVersion" in data
    assert "proposed_position_id" not in data
    assert "auto_enqueue" not in data.lower().replace("auto_enqueue_enabled", "")
    assert data.count("identityRepairListSeq !== _identityRepairListSeq") == 2


def test_health_page_renders_review_panel_and_dispatches_only_manual_intent():
    app = APP.read_text(encoding="utf-8")
    ext = EXT.read_text(encoding="utf-8")
    assert "<V3.IdentityRepairPanel onAction={onAction}/>" in app
    assert 'title === "queue identity repair"' in app
    assert "NTBus.queueIdentityRepair" in app
    assert "function IdentityRepairPanel" in ext
    assert "AUTO ENQUEUE OFF" in ext
    assert "Queue fresh proof" in ext
    assert "This does not mark the position repaired" in ext
    assert 'data-testid="identity-repair-panel"' in ext
    assert 'data-testid="identity-repair-confirm"' in ext
    assert "cache / native / journal" in ext
    assert "entry price" in ext
    assert "fresh when recorded" in ext
    assert "journal revision" in ext
    assert "NT StrategyId" in ext
    assert "mode source" in ext
    assert "journal PositionId" in ext
    assert "current cache PositionId" in ext
    assert "native reported PositionId" in ext
    assert "IDENTITY_REPAIR_REQUIRED_CHECKS" in ext
    assert "IDENTITY_REPAIR_REQUIRED_SCOPE" in ext
    assert "identityRepairEvidenceReady" in ext
    assert "detailValue !== row[key]" in ext
    assert 'detail.repair.journal_position_mode_source !== "runner_config"' in ext
    assert "detail.repair.cache_position_id !== detail.repair.reported_position_id" in ext
    assert "detail.repair.journal_cache_position_id === detail.repair.cache_position_id" in ext
    assert "row.command_eligible !== true" in ext
    assert "detail.repair.command_eligible !== true" in ext
    assert "checks[key] === true" in ext
    assert "IdentityRepairPanel" in ext.split("window.V3 =", 1)[1]


def test_ui_has_unavailable_empty_blocked_pending_verification_and_terminal_copy():
    ext = EXT.read_text(encoding="utf-8")
    for copy in (
        "Identity-repair capability unavailable",
        "No identity mismatches need review",
        "Hard blocked",
        "Fresh proof queued",
        "Pending verification",
        "Verification failed",
        "Manual review required",
        "Operator repaired",
    ):
        assert copy in ext
