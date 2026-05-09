"""P1 wave (Wave 2 + Wave 3) regression — INT-017 through INT-028.

Source-only checks; live verification done separately.

INT-017  nui_metadata baseline seeded at startup
INT-018  Transfers tab shows honest empty state, not silent empty table
INT-019  Portfolio cards renamed: Allocated equity / Allocated free / Venue margin
INT-020  Strategy code uniqueness (V1.2 → V12; collisions get _2 suffix)
INT-021  Heartbeat thresholds unified — both per-row chips and Portfolio
         header chip read window.HB_THRESHOLDS from helpers.js
INT-022  ReconChip renders awaiting state when state==null instead of CLEAN
INT-023  Equity-curve renders honest empty state when sliced.length === 0
INT-024  LogsReports subtitle derives strategy count from NTStore.strategies
INT-025  Filter chips already recompute per-render (transitive via INT-015)
INT-026  Strategies-table count uses s.openPositions scalar with row-derived split
INT-027  Strategy header joins container metrics via /admin/containers
INT-028  BTC regime "Recent history" derives count from regime.history.length
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO       = Path(__file__).resolve().parents[1]
APP_JSX    = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
EXT_JSX    = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_ext.jsx"
NT_DATA    = REPO / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
HELPERS    = REPO / "nui" / "manager" / "static" / "v3" / "data" / "helpers.js"
APP_DIST   = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"
EXT_DIST   = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_ext.js"
MANAGER_PY = REPO / "nui" / "manager" / "manager.py"


# ── INT-017 ────────────────────────────────────────────────────────────── #

def test_017_seed_function_present():
    body = MANAGER_PY.read_text()
    assert "_seed_nui_metadata_baseline" in body
    # Must be called from lifespan startup
    assert re.search(r"_seed_nui_metadata_baseline\(\)", body)
    # Must include the canonical baseline keys
    for k in ("schema_version", "kill_switch", "maintenance_mode", "telegram_enabled"):
        assert f'"{k}"' in body, f"baseline must seed {k}"


def test_017_uses_on_conflict_do_nothing():
    """Must NOT clobber existing operator-set values on subsequent boots."""
    body = MANAGER_PY.read_text()
    seed_block = body[body.index("def _seed_nui_metadata_baseline"):]
    seed_block = seed_block[: seed_block.index("\n\n\n") if "\n\n\n" in seed_block else len(seed_block)]
    # Use a generous window for the search, capped by ~3 KB
    seed_block = body[body.index("def _seed_nui_metadata_baseline"):][:3000]
    assert "ON CONFLICT" in seed_block
    assert "DO NOTHING" in seed_block


# ── INT-018 ────────────────────────────────────────────────────────────── #

def test_018_transfers_empty_state_message():
    body = EXT_JSX.read_text()
    assert "INT-018-FOLLOWUP" in body, "must reference the follow-up plan item"
    assert "/reports/transfers" in body, "must name the missing endpoint"
    assert "No deposit/withdrawal data wired" in body


# ── INT-019 ────────────────────────────────────────────────────────────── #

def test_019_aggkpi_renamed_labels():
    body = APP_JSX.read_text()
    # New labels present
    assert ">Allocated equity<" in body
    assert ">Allocated free<" in body
    assert ">Venue margin<" in body
    # Old labels removed from the AggKpi render path (allow them in
    # tooltips/strings since they describe the venue-equivalent metric).
    # Must ensure ">Total equity<" and ">Free equity<" no longer appear as
    # k-l labels.
    assert re.search(r'>Total equity<.+>(\$|—)', body) is None
    assert re.search(r'>Free equity<.+>(\$|—)', body) is None


# ── INT-020 ────────────────────────────────────────────────────────────── #

def test_020_derive_code_supports_v12():
    body = NT_DATA.read_text()
    # Regex must allow optional .digits group so "V1.2" is captured
    assert re.search(r"V\\d\+\(\?:\\.\\d\+\)\?\[A-Z\]\?", body), (
        "_deriveCode must capture optional .digits suffix"
    )
    # Must strip the dot to produce V12 (clean chip label)
    assert 'replace(".", "")' in body


def test_020_unique_code_post_pass():
    body = NT_DATA.read_text()
    assert "function _ensureUniqueCodes" in body
    assert "_ensureUniqueCodes(out)" in body, "post-pass must run on transform output"


# ── INT-021 ────────────────────────────────────────────────────────────── #

def test_021_helpers_exports_thresholds():
    body = HELPERS.read_text()
    assert "window.HB_THRESHOLDS" in body
    assert "classifyHb" in body


def test_021_heartbeat_uses_classifier():
    body = APP_JSX.read_text()
    assert "window.classifyHb" in body
    assert "window.HB_THRESHOLDS" in body, "tooltip must derive thresholds dynamically"


def test_021_stale_heartbeats_uses_amber_threshold():
    body = NT_DATA.read_text()
    # The header staleHeartbeats list must use HB_THRESHOLDS.amber, not 120
    assert "HB_THRESHOLDS" in body and "amber" in body, (
        "header stale list must align with per-row amber threshold"
    )


# ── INT-022 ────────────────────────────────────────────────────────────── #

def test_022_recon_default_state_null():
    body = NT_DATA.read_text()
    # Initial reconcile object in _transformStrategies must use null defaults
    assert re.search(r"reconcile:\s*\{\s*state:\s*null,\s*lastRunS:\s*null", body), (
        "INT-022: reconcile defaults must be {state:null, lastRunS:null, …}"
    )


def test_022_recon_chip_handles_null():
    body = APP_JSX.read_text()
    eb = body.index("function ReconChip")
    block = body[eb: eb + 1500]
    assert "if (!state)" in block, "ReconChip must handle null state"
    assert "awaiting" in block.lower(), "fallback label should say 'awaiting'"


def test_022_post_pass_only_writes_when_data():
    body = NT_DATA.read_text()
    assert "hasReconSse" in body, "post-pass must check for SSE recon data"
    assert "hasPositionsData" in body, "post-pass must check for positions data"


# ── INT-023 ────────────────────────────────────────────────────────────── #

def test_023_equity_curve_handles_empty_sliced():
    body = APP_JSX.read_text()
    assert "No equity samples yet" in body, (
        "INT-023: empty-state message must replace inverted date range"
    )


# ── INT-024 ────────────────────────────────────────────────────────────── #

def test_024_no_hardcoded_five_strategies():
    body = APP_JSX.read_text()
    assert "tailing five strategies" not in body
    # Must derive from NTStore
    assert re.search(r'tailing\s+\{[^}]*NTStore\.strategies', body)


# ── INT-026 ────────────────────────────────────────────────────────────── #

def test_026_uses_openPositions_scalar():
    body = APP_JSX.read_text()
    # The Strategies-table count must use s.openPositions scalar AS the
    # primary count (with row-derived split as secondary)
    assert "s.openPositions" in body
    assert re.search(r"Number\.isFinite\(\+s\.openPositions\)", body), (
        "must check finiteness before using s.openPositions"
    )


# ── INT-027 ────────────────────────────────────────────────────────────── #

def test_027_per_strategy_container_join():
    body = NT_DATA.read_text()
    # There are two apiFetch("/api/v1/admin/containers") sites — NTBus action
    # and fetchAllData fan-out. The join logic lives in fetchAllData; locate
    # it via the .then handler that writes NTStore.containers.
    fan_out_idx = body.index('window.NTStore.containers = rows.map')
    # 5000 chars covers both the rows.map block and the per-strategy join
    # block underneath (post-INT-027-FOLLOWUP refactor expanded the comment
    # block, so the literal "uptimeHrs" sits a bit further down).
    cont_block = body[fan_out_idx: fan_out_idx + 5000]
    assert "uptimeHrs" in cont_block
    assert "cpuPct" in cont_block
    assert "memMb" in cont_block
    assert 'NTStore.strategies' in cont_block


def test_027_header_renders_dash_when_unjoined():
    body = APP_JSX.read_text()
    # The header must render "—" when metrics aren't populated yet.
    eb = body.index('up {s.uptimeHrs')
    block = body[eb: eb + 600]
    assert '"—"' in block, "header must show — when uptimeHrs not yet populated"


# ── INT-028 ────────────────────────────────────────────────────────────── #

def test_028_recent_history_count_dynamic():
    body = APP_JSX.read_text()
    assert "Recent history · 12 cycles" not in body, "old hardcoded string must be removed"
    assert "r.history.length" in body, "count must derive from regime.history.length"


# ── Compiled bundles include the changes ──────────────────────────────── #

def test_compiled_bundles_have_p1_wave_changes():
    a = APP_DIST.read_text()
    e = EXT_DIST.read_text()
    assert "Allocated equity" in a
    assert "No equity samples yet" in a
    assert "INT-018-FOLLOWUP" in e


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
