"""A4.T1 regression gates — V2 rollback dashboard fully retired (AUD-003).

V2 (Claude Design V2 — Paper Dark/Light) was kept as a rollback path
post-V3-ship but was never made the primary surface. AUD-003 flagged it
for deletion. This module's tests lock in the post-A4.T1 state:

  * ``_get_dashboard_html_v2`` is GONE from ``nui/manager/ui_assets.py``
  * the ``/v2`` endpoint is GONE from ``nui/manager/manager.py``
  * ``manager.py`` imports of V2 are gone (would NameError otherwise on
    boot once the function is gone)
  * V3 surface (``_get_dashboard_html`` + ``_get_dashboard_html_v3``)
    is still present + importable (gates that A4.T1 didn't accidentally
    delete the live dashboard)

Source-grep / regex assertions over canonical files; no PG container
or FastAPI app instantiation required so the suite runs anywhere.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_ASSETS = REPO_ROOT / "nui" / "manager" / "ui_assets.py"
MANAGER_PY = REPO_ROOT / "nui" / "manager" / "manager.py"
DASHBOARD_ROUTER = REPO_ROOT / "nui" / "manager" / "routers" / "dashboard.py"


def _ui_text() -> str:
    return UI_ASSETS.read_text()


def _manager_text() -> str:
    return MANAGER_PY.read_text()


def _dashboard_router_text() -> str:
    """Return routers/dashboard.py contents, or empty string if it doesn't
    exist (pre-A3.T1.7+ chunk 3)."""
    if DASHBOARD_ROUTER.is_file():
        return DASHBOARD_ROUTER.read_text()
    return ""


# ─────────────────────────────────────────────────────────────────────────────
# V2 surface is gone
# ─────────────────────────────────────────────────────────────────────────────

def test_v2_function_definition_removed():
    """``def _get_dashboard_html_v2`` must not exist anywhere in
    ``nui/manager/ui_assets.py`` post-A4.T1."""
    text = _ui_text()
    assert not re.search(r"^def\s+_get_dashboard_html_v2\b", text, re.MULTILINE), (
        "ui_assets.py still defines _get_dashboard_html_v2() after A4.T1. "
        "AUD-003: the V2 rollback dashboard was retired; only V3 is live."
    )


def test_v2_endpoint_removed():
    """``@app.get(\"/v2\")`` must not exist anywhere in manager.py
    post-A4.T1."""
    text = _manager_text()
    # Match @app.get("/v2") or @app.get('/v2') with optional kwargs.
    bad = re.search(r"""@app\.get\(\s*['"]/v2['"]""", text)
    assert bad is None, (
        "manager.py still registers an /v2 endpoint after A4.T1. "
        f"Found at offset {bad.start()}. AUD-003: drop the route."
    )


def test_v2_function_not_imported_in_manager():
    """manager.py must not import ``_get_dashboard_html_v2``. If left in
    place after the function is deleted, the manager process raises
    ImportError on boot (the symbol no longer exists in ui_assets.py)."""
    text = _manager_text()
    assert "_get_dashboard_html_v2" not in text or all(
        # Only allow the symbol to appear inside line-comments that
        # explain the retirement (A4.T1 annotation comments).
        line.lstrip().startswith("#")
        for line in text.splitlines()
        if "_get_dashboard_html_v2" in line
    ), (
        "manager.py still references _get_dashboard_html_v2 outside of a "
        "retirement-marker comment. Either remove the import / call site, "
        "or annotate the line as a `#` comment explaining A4.T1."
    )


def test_dashboard_v2_handler_function_removed():
    """The Python function ``def dashboard_v2`` (the FastAPI route handler)
    must not exist in manager.py post-A4.T1."""
    text = _manager_text()
    assert not re.search(r"^def\s+dashboard_v2\b", text, re.MULTILINE), (
        "manager.py still defines `dashboard_v2()` handler function. "
        "AUD-003: drop the function alongside its @app.get decorator."
    )


# ─────────────────────────────────────────────────────────────────────────────
# V3 surface is intact — A4.T1 didn't accidentally delete the live dashboard
# ─────────────────────────────────────────────────────────────────────────────

def test_v3_function_still_present():
    """``def _get_dashboard_html_v3`` must still exist — V3 IS the live
    dashboard."""
    text = _ui_text()
    assert re.search(r"^def\s+_get_dashboard_html_v3\b", text, re.MULTILINE), (
        "_get_dashboard_html_v3 missing from ui_assets.py after A4.T1. "
        "A4.T1 was supposed to delete V2 only — V3 is the live "
        "production dashboard."
    )


def test_dispatcher_still_returns_v3():
    """``_get_dashboard_html`` must still dispatch to V3 — no fallthrough
    to a V2 helper that no longer exists."""
    text = _ui_text()
    # Walk forward from the dispatcher header up to the next top-level def
    # and assert the body contains exactly `return _get_dashboard_html_v3(...)`
    # (and nothing referencing _get_dashboard_html_v2).
    m = re.search(r"^def\s+_get_dashboard_html\s*\([^)]*\)\s*->\s*str:\s*$", text, re.MULTILINE)
    assert m, "dispatcher signature not found in ui_assets.py"
    after = text[m.end():]
    next_def = re.search(r"^def\s+\w+", after, re.MULTILINE)
    body = after if next_def is None else after[: next_def.start()]
    assert re.search(r"\breturn\s+_get_dashboard_html_v3\b", body), (
        "_get_dashboard_html() dispatcher body does not call "
        "_get_dashboard_html_v3(). Live dashboard would 500."
    )
    assert "_get_dashboard_html_v2" not in body, (
        "_get_dashboard_html() dispatcher body still mentions "
        "_get_dashboard_html_v2 — A4.T1 should leave only V3."
    )


def test_v3_root_endpoint_still_registered():
    """The ``/`` route handler must still serve the V3 dashboard.

    Post A3.T1.7+ chunk 3 carve, the endpoint lives in
    ``nui/manager/routers/dashboard.py`` instead of manager.py. Either
    location is acceptable; both must end up serving the live dashboard.
    """
    manager_text = _manager_text()
    dashboard_text = _dashboard_router_text()
    # `/` route may be declared via @app.get("/") (manager.py) or
    # @<router>.get("/") (routers/dashboard.py).
    app_pattern = re.compile(r"""@app\.get\(\s*['"]/['"]""")
    router_pattern = re.compile(r"""@\w+_?router\.get\(\s*['"]/['"]""")
    has_app = bool(app_pattern.search(manager_text))
    has_router = bool(router_pattern.search(dashboard_text))
    assert has_app or has_router, (
        "Neither manager.py nor routers/dashboard.py registers the `/` "
        "root dashboard endpoint."
    )
    if has_router:
        # When the route lives in the router file, manager.py must include it.
        assert re.search(
            r"from\s+\.routers\.dashboard\s+import\s+.*root_router",
            manager_text,
        ), (
            "routers/dashboard.py registers `/` but manager.py does not "
            "include the router — the live dashboard would 404."
        )
    # Either file must still call _get_dashboard_html() (or _mgr._get_dashboard_html()).
    assert "_get_dashboard_html()" in manager_text or "_get_dashboard_html()" in dashboard_text, (
        "Nothing calls _get_dashboard_html() — the live dashboard would "
        "have been deleted alongside V2."
    )


def test_v3_imported_in_manager():
    """``_get_dashboard_html`` must be imported in manager.py."""
    text = _manager_text()
    assert re.search(
        r"from\s+(\.|)ui_assets\s+import\s+_get_dashboard_html\b",
        text,
    ), (
        "manager.py no longer imports _get_dashboard_html from ui_assets — "
        "the live dashboard would NameError on first request."
    )


# ─────────────────────────────────────────────────────────────────────────────
# File-size sanity — V2 deletion should have shrunk ui_assets.py substantially
# ─────────────────────────────────────────────────────────────────────────────

def test_ui_assets_size_below_v2_threshold():
    """V2 was ~6300 lines of inline HTML; total ui_assets.py was ~6730
    lines. Post-A4.T1 the file should be well under 1000 lines (only V3
    shell + dispatcher + cache-bust remain). A surprise growth past 1000
    would suggest the V2 block was reintroduced.
    """
    line_count = len(_ui_text().splitlines())
    assert line_count < 1000, (
        f"ui_assets.py has {line_count} lines after A4.T1 — expected <1000. "
        "V2 may have been reintroduced; investigate before merging."
    )
