"""INT-012 regression — ErrorBoundary protects every page and sub-tab; defensive
reads in PerformanceTab guarantee a single failed endpoint cannot blank the App.

Failure mode being permanently eliminated: prior to INT-012, when
GET /api/v1/strategies/{sid}/execution_quality returned 500 (PG pool
exhausted), `eq.slippageBps` in PerformanceTab threw
`TypeError: Cannot read properties of undefined (reading 'slippageBps')`
and — with no error boundary — the whole React tree blanked.

This test is source-only + bundle-only; it does NOT need a running manager.
Operator browser-verifies separately.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
APP_SRC  = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
EXT_SRC  = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_ext.jsx"
APP_DIST = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"
EXT_DIST = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_ext.js"


# -- ErrorBoundary class definition ----------------------------------------- #

def test_error_boundary_class_defined():
    src = APP_SRC.read_text()
    assert "class ErrorBoundary extends React.Component" in src, (
        "ErrorBoundary class must be defined in v3_app.jsx"
    )
    assert "componentDidCatch" in src, "componentDidCatch lifecycle required"
    assert "static getDerivedStateFromError" in src, (
        "getDerivedStateFromError required for state transition on throw"
    )


def test_error_boundary_logs_to_NTStore_alerts():
    """The boundary must publish the crash to NTStore.alerts so operators see it."""
    src = APP_SRC.read_text()
    # Snippet must be present in the boundary block.
    eb_start = src.index("class ErrorBoundary")
    # Take a generous window — class body fits within ~3 KB.
    eb_block = src[eb_start: eb_start + 4000]
    assert "NTStore.alerts.unshift" in eb_block, (
        "ErrorBoundary must push to NTStore.alerts so the crash is operator-visible"
    )
    assert 'level:"error"' in eb_block, "alert must be flagged level=error"


def test_error_boundary_renders_fallback_marker():
    """The fallback DOM must contain the structured marker the operator sees."""
    src = APP_SRC.read_text()
    assert "COMPONENT CRASHED" in src, (
        "fallback must show 'COMPONENT CRASHED · {label}' so the operator can identify it"
    )


# -- Boundary placements ---------------------------------------------------- #

def test_app_root_wrapped_in_boundary():
    src = APP_SRC.read_text()
    # Find the createRoot(...).render(...) call. The outer createRoot(...) wraps
    # `document.getElementById("root")` which itself contains parens, so we
    # locate the `.render(` substring directly.
    m = re.search(r"\.render\(([^)]+(?:</[A-Z][^)]+)?)\)", src)
    assert m, "createRoot(...).render(...) must be present"
    rendered = m.group(1)
    assert "ErrorBoundary" in rendered, (
        "root <App/> must be wrapped in <ErrorBoundary>: got\n" + rendered
    )


def test_each_route_wrapped():
    """Every top-level page (Portfolio, Strategy, Logs, Health) is its own boundary."""
    src = APP_SRC.read_text()
    for route_label, page_component in [
        ("Portfolio", "PortfolioPage"),
        ("Strategy", "StrategyPage"),
        ("Logs & Reports", "LogsReportsPage"),
        ("Health", "HealthPage"),
    ]:
        # Look for `<ErrorBoundary label="…"><PageComponent …/></ErrorBoundary>` pattern
        # spanning a single line OR two lines (we allow whitespace/newlines).
        pattern = re.compile(
            r'<ErrorBoundary[^>]*label=\{?"[^"]*' + re.escape(route_label.split()[0]) + r'[^"]*"\}?[^>]*>\s*<' + page_component,
            re.DOTALL,
        )
        # Strategy uses dynamic label like {"Strategy:"+(sid||"?")} — handle that too.
        if page_component == "StrategyPage":
            pattern = re.compile(
                r'<ErrorBoundary[^>]*label=\{[^}]*Strategy[^}]*\}[^>]*>\s*<StrategyPage',
                re.DOTALL,
            )
        assert pattern.search(src), (
            f"{page_component} must be wrapped in an ErrorBoundary with a recognisable label"
        )


def test_strategy_subtabs_wrapped():
    """Each Strategy sub-tab body lives inside its own boundary so a crash in
    one tab (notably Performance) does not blank the others."""
    src = APP_SRC.read_text()
    for tab in [
        "StrategyOverview",
        "V3.PerformanceTab",
        "V3.OrdersTab",
        "StrategyLogsTab",
        "V3.CommandsTab",
        "StrategyRisk",
        "StrategyPlan",
        "StrategyConfig",
        "V3.MetadataTab",
    ]:
        # Look for ErrorBoundary opening *just before* the tab component.
        # `re.escape` already escapes the literal `.` correctly — no need to
        # double-escape.
        pattern = re.compile(
            r"<ErrorBoundary[^>]*>\s*<" + re.escape(tab),
            re.DOTALL,
        )
        assert pattern.search(src), f"strategy sub-tab {tab} must be wrapped in <ErrorBoundary>"


# -- Defensive reads in PerformanceTab -------------------------------------- #

def test_perftab_execquality_panel_removed():
    """T-P2-07: the Execution quality panel was removed (endpoint + view dropped —
    Q-P2i). PerformanceTab must NO LONGER read NTStore.execQuality at all; the old
    INT-012 `eq = …execQuality.find(…) || {}` defensive lookup is gone with the panel.
    (Supersedes test_perftab_eq_has_default_object — there is no longer an eq object
    to default.)"""
    src = EXT_SRC.read_text()
    code_lines = [l for l in src.splitlines() if not l.lstrip().startswith("//")]
    code = "\n".join(code_lines)
    assert "NTStore.execQuality" not in code, (
        "PerformanceTab still reads NTStore.execQuality — the T-P2-07 panel removal "
        "is incomplete (endpoint /execution_quality was deleted, so any read is dead)."
    )


def test_perftab_no_unguarded_eq_member_access():
    """Forbid the old direct-throw patterns inside the PerformanceTab body."""
    src = EXT_SRC.read_text()
    start = src.index("function PerformanceTab")
    # Until next function definition or 6 KB, whichever comes first.
    end_match = re.search(r"\n\s*function\s+\w+\(", src[start + 30:])
    end = (start + 30 + end_match.start()) if end_match else start + 6000
    body = src[start:end]
    forbidden = (
        "eq.slippageBps.toFixed",
        "eq.slippageP95Bps.toFixed",
        "eq.avgSpreadBps.toFixed",
    )
    for needle in forbidden:
        assert needle not in body, (
            f"unguarded {needle!r} would crash when execQuality is empty"
        )


# -- Compiled bundle ------------------------------------------------------- #

def test_compiled_bundles_have_boundary_and_defensive_reads():
    app = APP_DIST.read_text()
    ext = EXT_DIST.read_text()
    assert "componentDidCatch" in app
    assert "COMPONENT CRASHED" in app
    assert "ErrorBoundary" in app
    # Defensive reads compile to the _n / _i helpers in the IIFE scope.
    assert "_n(eq" in ext or "Number.isFinite" in ext


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
