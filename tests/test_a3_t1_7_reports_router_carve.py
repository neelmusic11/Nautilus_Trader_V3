"""A3.T1.7+ — reports router carve regression suite.

Gates that the 7 `/api/v1/reports/*` endpoints carved from `manager.py`
into `routers/reports.py` per canonical plan §4.4.1 (manager.py ≤ 800
LoC target). This carve removes ~600 LoC from manager.py and lands as
a router file using the same late-binding pattern as routers/auth.py +
admin.py + sse.py + system.py + strategies.py + strategies_2.py +
trades.py.

Gates:

1. `routers/reports.py` exists.
2. All 7 reports endpoints are exposed by the manager FastAPI app via
   the router include.
3. `manager.py` no longer defines the report endpoint handlers (the
   pre-carve `@app.get("/api/v1/reports/*")` decorators are gone).
4. Carved router uses the late-binding pattern (no top-level
   `from nui.manager.manager import` to avoid circular import).
"""

from __future__ import annotations

import ast
import inspect
import re
import sys
import types
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
MGR = REPO / "nui" / "manager" / "manager.py"
REPORTS = REPO / "nui" / "manager" / "routers" / "reports.py"

# Stub heavy deps so we can import manager.py in test
for stubbable in ("psycopg2", "psycopg2.extras", "psycopg2.pool", "redis", "requests"):
    if stubbable not in sys.modules:
        sys.modules[stubbable] = types.ModuleType(stubbable)


# -- Gate 1: file exists --------------------------------------------------

def test_reports_router_file_exists() -> None:
    assert REPORTS.is_file(), f"routers/reports.py must exist at {REPORTS}"


# -- Gate 2: all 7 endpoints exposed -------------------------------------

_EXPECTED_REPORT_PATHS = {
    "/api/v1/reports/orders",
    "/api/v1/reports/order-events",
    "/api/v1/reports/open-order-reconciliation",
    "/api/v1/reports/fills",
    "/api/v1/reports/positions",
    "/api/v1/reports/account",
    "/api/v1/reports/failed-entries",
    "/api/v1/reports/failed-entries/dismiss",
}


def test_all_seven_endpoints_routed():
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from nui.manager import manager as m
    paths = {str(r.path) for r in m.app.routes if hasattr(r, "path")}
    missing = _EXPECTED_REPORT_PATHS - paths
    assert not missing, f"Missing report endpoints in manager.app: {missing}"


def test_positions_compat_endpoint_routed():
    """GET /api/v1/positions is the legacy UI/operator entrypoint.

    The canonical data source remains the reports router's live_trades
    position query, but the top-level path must route to avoid a 404 when an
    older browser bundle or operator script calls the historical endpoint.
    """
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from nui.manager import manager as m
    paths = {str(r.path) for r in m.app.routes if hasattr(r, "path")}
    assert "/api/v1/positions" in paths


# -- Gate 3: manager.py no longer defines @app handlers for reports ------

def test_manager_no_longer_has_app_reports_handlers() -> None:
    src = MGR.read_text(encoding="utf-8")
    # Search for `@app.get("/api/v1/reports/...")` or `@app.post(...)`.
    pattern = re.compile(r'@app\.(get|post)\("/api/v1/reports/', re.MULTILINE)
    matches = pattern.findall(src)
    assert not matches, (
        f"manager.py still has {len(matches)} @app handlers for /api/v1/reports/* "
        f"after carve — should be 0. Move them all to routers/reports.py."
    )


# -- Gate 4: router uses late-binding pattern (no top-level manager import) -

def test_router_uses_late_binding_pattern() -> None:
    """The router must NOT have a top-level `from nui.manager.manager import X`
    (would cause circular import). It MAY do that import INSIDE function
    bodies — that's the late-binding pattern routers/strategies.py uses."""
    src = REPORTS.read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in tree.body:
        # Module-level Imports + ImportFroms
        if isinstance(node, ast.ImportFrom):
            assert node.module != "nui.manager.manager", (
                f"routers/reports.py imports `from nui.manager.manager import "
                f"...` at module level (line {node.lineno}). This would cause "
                f"circular import. Move the import inside the handler function "
                f"body via `from nui.manager import manager as _mgr`."
            )


def test_failed_entries_dismiss_csrf_dependency_accepts_request() -> None:
    """FastAPI must be able to inject Request into the CSRF wrapper.

    A no-arg wrapper causes POST /reports/failed-entries/dismiss to 500 with
    `require_csrf_token() missing 1 required positional argument: 'request'`.
    """
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from nui.manager.routers import reports

    sig = inspect.signature(reports._require_csrf_token_local)
    assert "request" in sig.parameters


def test_open_order_report_query_avoids_percent_like_literal() -> None:
    """psycopg2 treats % in parameterized SQL as paramstyle syntax.

    The open-order report query takes params, so a literal
    ``LIKE 'OPEN_ORDER_%'`` will 500 with ``tuple index out of range``.
    """
    src = REPORTS.read_text(encoding="utf-8")
    assert "LIKE 'OPEN_ORDER_%'" not in src
    assert "_OPEN_ORDER_RECONCILE_ACTIONS" in src


# -- Gate 5: router include wired in manager.py --------------------------

def test_router_included_in_manager_app() -> None:
    src = MGR.read_text(encoding="utf-8")
    assert "from .routers.reports import router as _reports_router" in src, (
        "manager.py must import reports router via relative path"
    )
    assert "app.include_router(_reports_router)" in src, (
        "manager.py must include the reports router into the FastAPI app"
    )


# -- Gate 6: manager.py size shrunk -------------------------------------

def test_manager_size_reduced() -> None:
    """The carve must measurably shrink manager.py. The 7 endpoints + their
    docstrings + helpers total ~600 LoC. Allow some slack; require manager.py
    be ≤ 2400 LoC (was 2508 pre-carve on PR #15 base)."""
    src = MGR.read_text(encoding="utf-8")
    line_count = src.count("\n") + 1
    assert line_count <= 2400, (
        f"manager.py is {line_count} LoC after carve; expected ≤2400. "
        f"Either the carve didn't remove enough or unrelated code grew. "
        f"Canonical §4.4.1 ultimate target: ≤800 LoC (requires further "
        f"A3.T1.7+ chunks for risk/diagnostics/dashboard/audit)."
    )
