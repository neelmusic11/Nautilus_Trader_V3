"""Wave 4 (P2/P3) regression — INT-029 through INT-033 + INT-013-FOLLOWUP-1.

Source-only checks; live verification done separately.

INT-029 SystemStatus tally includes /admin/health subsystems + parses
        the {components: [...]} array from /component-health correctly.
INT-030 /admin/containers populates cpu_pct/ram_mb via Docker stats with
        bounded concurrency and 30 s cache; UI renders "—" when null.
INT-031 localStorage migration v2.* → v3.* runs once at module load.
INT-032 docs/_archive/README documents the living-docs policy decision.
INT-033 No "mock"/"fake"/"sample" tokens remain in jsx/data files
        outside policy-compliant comments.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO        = Path(__file__).resolve().parents[1]
APP_JSX     = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
EXT_JSX     = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_ext.jsx"
NT_DATA     = REPO / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
HELPERS     = REPO / "nui" / "manager" / "static" / "v3" / "data" / "helpers.js"
MANAGER_PY  = REPO / "nui" / "manager" / "manager.py"
ARCHIVE_RM  = REPO / "docs" / "_archive" / "README.md"


# ── INT-029 SystemStatus tally ───────────────────────────────────────── #

def test_029_systemstatus_parses_components_array():
    body = EXT_JSX.read_text()
    # Must read ch.components (array) not Object.entries(ch)
    assert "ch.components" in body
    assert "componentRows.map" in body, "must map over the array"


def test_029_systemstatus_includes_admin_health_subsystems():
    body = EXT_JSX.read_text()
    # Must build subsystemRows from NTData._adminHealth.subsystems
    assert "_adminHealth" in body
    assert re.search(r'"sqlite"\s*,\s*"pg"\s*,\s*"pg_upnl"', body), (
        "must surface the three /admin/health subsystems in the tally"
    )


# ── INT-030 Docker stats ─────────────────────────────────────────────── #

def test_030_collect_container_stats_function():
    body = MANAGER_PY.read_text()
    assert "_collect_container_stats" in body
    assert "_container_stats_cache" in body
    assert "_CONTAINER_STATS_TTL_S" in body


def test_030_per_container_stats_concurrent_with_timeout():
    body = MANAGER_PY.read_text()
    block = body[body.index("def _collect_container_stats"):]
    block = block[: 4000]
    # INT-030-FOLLOWUP (I-3): module-level singleton _STATS_EXECUTOR replaces
    # the per-call ThreadPoolExecutor. Either the function uses the singleton
    # OR builds its own — both forms are acceptable as long as parallelism
    # is bounded.
    assert "_STATS_EXECUTOR" in body or "ThreadPoolExecutor" in block, (
        "stats fan-out must use a thread pool"
    )
    # Must pass a per-call timeout (4.0 s — measured ~1 s per call against
    # tecnativa proxy under moderate load; bumped from 1.5 s after live
    # verification showed only 1/14 containers populating stats with the
    # tighter timeout).
    assert "timeout=4.0" in block
    # Must hit the stats endpoint
    assert "stream=false" in block
    # INT-030-FOLLOWUP (I-3): must use as_completed with an outer wallclock
    # budget so a single hung container can't consume the full window.
    assert "as_completed" in block, (
        "stats fan-out must use as_completed for partial-result tolerance"
    )


def test_030_list_containers_includes_cpu_and_ram():
    body = MANAGER_PY.read_text()
    block = body[body.index('@app.get("/api/v1/admin/containers")'):]
    block = block[: 4000]
    assert '"cpu_pct"' in block
    assert '"ram_mb"' in block
    assert "_collect_container_stats" in block


def test_030_ui_renders_dash_when_null():
    """Both Strategy header AND Health docker table must render "—" when
    cpu/mem is null (e.g. stopped container, daemon timed out). 0 should
    NOT be rendered as "0%".
    """
    body = APP_JSX.read_text()
    # Strategy header path:
    header_pat = re.search(r'Number\.isFinite\(s\.cpuPct\)', body)
    assert header_pat, "Strategy header must use Number.isFinite for cpuPct"
    # Health docker table:
    docker_table_pat = re.search(r'Number\.isFinite\(c\.cpu\)\s*&&\s*c\.cpu\s*>\s*0', body)
    assert docker_table_pat, "Health Docker table must guard CPU with Number.isFinite + >0"


def test_030_ntdata_preserves_null():
    body = NT_DATA.read_text()
    # The container-row mapping must NOT coalesce null to 0
    assert re.search(r'cpu:\s*\(c\.cpu_pct\s*==\s*null\)\s*\?\s*null\s*:\s*c\.cpu_pct', body), (
        "INT-030: cpu must preserve null (don't coalesce to 0)"
    )


# ── INT-031 localStorage migration ────────────────────────────────────── #

def test_031_migration_runs_at_module_load():
    body = APP_JSX.read_text()
    # The IIFE must run at module load (BEFORE any function declaration that
    # uses localStorage.getItem("v3.*")).
    assert "_ls_migrate_v2_to_v3" in body
    # The renames object must include v2.theme, v2.route, v2.sview
    block = body[body.index("_ls_migrate_v2_to_v3"):][: 1500]
    for k in ('"v2.theme"', '"v2.route"', '"v2.sview"'):
        assert k in block, f"migration must include {k}"
    # And remove the old keys after migrating
    assert "removeItem(oldK)" in block


def test_031_no_v2_keys_remain_in_runtime_paths():
    body = APP_JSX.read_text()
    # Outside the migration IIFE, no localStorage.getItem("v2.… or .setItem("v2.… should remain
    # Chunk the file: anything after the migration IIFE end
    iife_end = body.index("})();", body.index("_ls_migrate_v2_to_v3"))
    runtime = body[iife_end:]
    leftover = re.findall(r'localStorage\.(?:get|set)Item\("v2\.\w+"', runtime)
    assert not leftover, f"runtime localStorage v2.* keys must be migrated to v3.*: {leftover}"


# ── INT-032 living-docs policy ───────────────────────────────────────── #

def test_032_archive_readme_documents_policy():
    body = ARCHIVE_RM.read_text()
    assert "INT-032" in body
    assert "INTEGRATION_CHECKLIST.md" in body
    assert "NUI_FIX_PLAN.md" in body
    # Must explain the long-term-robust rationale
    assert "long-term-robust" in body or "session loss" in body


# ── INT-033 mock-content re-audit ────────────────────────────────────── #

def test_033_no_mock_or_fake_in_jsx_code():
    """No 'mock' or 'fake' tokens outside comments. We DO permit 'sample'
    (legitimate English: 'equity samples') and 'hardcoded' (legitimate
    developer-doc verb). The original audit policy targets synthetic/mock
    data, not English vocabulary."""
    forbidden = ("mock", "fake")
    for path in (APP_JSX, EXT_JSX, NT_DATA):
        for line in path.read_text().splitlines():
            stripped = line.strip()
            # Strip JSX comments {/* ... */} that span a single line
            if "{/*" in stripped and "*/}" in stripped:
                continue
            # Strip line/block comments
            if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
                continue
            for word in forbidden:
                assert word not in line.lower(), (
                    f"{path.name}: code line contains forbidden token {word!r}: {line!r}"
                )


def test_033_helpers_thresholds_present():
    """INT-021 helpers shouldn't have regressed."""
    body = HELPERS.read_text()
    assert "HB_THRESHOLDS" in body
    assert "classifyHb" in body


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
