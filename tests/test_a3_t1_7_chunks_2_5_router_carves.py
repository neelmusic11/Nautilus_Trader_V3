"""A3.T1.7+ chunks 2-5 — manager.py router carve completion.

Verifies the four post-reports carve chunks (audit, dashboard, risk,
diagnostics) per canonical plan §4.4.1 are in their dedicated router
files and registered in manager.py. After these carves no
``@app.get / @app.post`` decorators should remain in manager.py — all
endpoints now live in ``nui/manager/routers/*``.

Source-grep / regex assertions over canonical files. No PG / FastAPI
runtime required.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MANAGER_PY = REPO_ROOT / "nui" / "manager" / "manager.py"
ROUTERS_DIR = REPO_ROOT / "nui" / "manager" / "routers"

AUDIT_PY = ROUTERS_DIR / "audit.py"
DASHBOARD_PY = ROUTERS_DIR / "dashboard.py"
RISK_PY = ROUTERS_DIR / "risk.py"
DIAGNOSTICS_PY = ROUTERS_DIR / "diagnostics.py"


def _read(p: Path) -> str:
    return p.read_text()


def _manager() -> str:
    return _read(MANAGER_PY)


# ─────────────────────────────────────────────────────────────────────────────
# Router files exist
# ─────────────────────────────────────────────────────────────────────────────

def test_router_files_exist():
    for path in (AUDIT_PY, DASHBOARD_PY, RISK_PY, DIAGNOSTICS_PY):
        assert path.is_file(), f"Expected carved router file {path}"


# ─────────────────────────────────────────────────────────────────────────────
# Each router owns its expected endpoints
# ─────────────────────────────────────────────────────────────────────────────

def test_audit_router_owns_audit_endpoint():
    text = _read(AUDIT_PY)
    assert re.search(r'@router\.get\(\s*["\']/audit["\']', text), (
        "routers/audit.py must own GET /api/v1/audit"
    )


def test_dashboard_router_owns_endpoints():
    text = _read(DASHBOARD_PY)
    assert re.search(r'@api_router\.get\(\s*["\']/dashboard/overview["\']', text), (
        "routers/dashboard.py must own GET /api/v1/dashboard/overview"
    )
    assert re.search(r'@root_router\.get\(\s*["\']/["\']', text), (
        "routers/dashboard.py must own GET /"
    )


def test_risk_router_owns_all_five():
    text = _read(RISK_PY)
    for path in (
        "/risk-status",
        "/risk/rejections",
        "/risk/funding",
        "/risk/rate-utilization",
        "/risk/max-notionals",
    ):
        assert re.search(
            r'@router\.get\(\s*["\']' + re.escape(path) + r'["\']',
            text,
        ), f"routers/risk.py must own GET /api/v1{path}"


def test_diagnostics_router_owns_all_eight():
    text = _read(DIAGNOSTICS_PY)
    for path in (
        "/account-state",
        "/adapter-config",
        "/component-state",
        "/component-health",
        "/quotes",
        "/regime",
        "/instrument-status",
        "/stats",
    ):
        assert re.search(
            r'@router\.get\(\s*["\']' + re.escape(path) + r'["\']',
            text,
        ), f"routers/diagnostics.py must own GET /api/v1{path}"


# ─────────────────────────────────────────────────────────────────────────────
# Routers registered in manager.py
# ─────────────────────────────────────────────────────────────────────────────

def test_manager_includes_audit_router():
    text = _manager()
    assert re.search(
        r"from\s+\.routers\.audit\s+import\s+router\s+as\s+_audit_router",
        text,
    ), "manager.py must import _audit_router"
    assert "app.include_router(_audit_router)" in text, (
        "manager.py must include _audit_router"
    )


def test_manager_includes_dashboard_routers():
    text = _manager()
    assert "from .routers.dashboard import" in text, (
        "manager.py must import from routers.dashboard"
    )
    assert "app.include_router(_dashboard_api_router)" in text
    assert "app.include_router(_dashboard_root_router)" in text


def test_manager_includes_risk_router():
    text = _manager()
    assert re.search(
        r"from\s+\.routers\.risk\s+import\s+router\s+as\s+_risk_router",
        text,
    ), "manager.py must import _risk_router"
    assert "app.include_router(_risk_router)" in text


def test_manager_includes_diagnostics_router():
    text = _manager()
    assert re.search(
        r"from\s+\.routers\.diagnostics\s+import\s+router\s+as\s+_diagnostics_router",
        text,
    ), "manager.py must import _diagnostics_router"
    assert "app.include_router(_diagnostics_router)" in text


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints no longer registered against `app` in manager.py
# ─────────────────────────────────────────────────────────────────────────────

def test_no_app_endpoints_remain_in_manager():
    """After chunks 2-5, no ``@app.<verb>`` route decorators should
    remain in manager.py — every endpoint lives in a router file."""
    text = _manager()
    # Find offenders: any `@app.<verb>(` outside of a comment line.
    offenders = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if re.match(r"@app\.(get|post|put|delete|patch)\b", stripped):
            offenders.append((lineno, line.strip()))
    assert not offenders, (
        f"manager.py still has @app.<verb> endpoints — should be 0 after "
        f"A3.T1.7+ chunks 2-5. Offenders: {offenders}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# manager.py LoC progress gate (informational; NOT the strict ≤800 target)
# ─────────────────────────────────────────────────────────────────────────────

def test_manager_loc_below_canonical_target():
    """A-7 acceptance gate: ``nui/manager/manager.py`` ≤ 800 LoC per
    canonical plan §4.4.1.

    Achieved 2026-05-31 via chunks 2-5 router carve + helper-extraction
    pass (docker_helpers / audit_log / trade_utils / symbol_utils /
    background / helpers / sse_state).

    A small headroom is allowed for incidental edits (imports, comments)
    but not enough to reintroduce a non-trivial helper.
    """
    text = _manager()
    loc = sum(1 for _ in text.splitlines())
    assert loc <= 800, (
        f"manager.py is {loc} LoC; canonical A-7 target is ≤800. "
        f"Re-introducing a helper into manager.py should land in a "
        f"sibling module instead (docker_helpers / audit_log / "
        f"trade_utils / symbol_utils / background / helpers / sse_state)."
    )
