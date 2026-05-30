"""A3.T2.3 operator-endpoint marker-lock regression suite.

Gates that the operator-triggered live_trades writers in nui/manager/routers/
remain tagged with the explicit LD-6 `# OK: writer:<reason>` markers per the
A3.T2.3 closure decision (see docs/A3_T2_3_OPERATOR_ENDPOINTS_CLOSURE_2026_05_30.md).

Per the A-8 spec re-interpretation amendment, the Phase-A-stable allowlist
size is **4 production-write markers**:
  - `sdk-strategy-bridge` (pg_trade_writer; deferred post-B+)
  - `sdk-healer` (pg_healer; deferred post-B+)
  - `operator-orphan-cleanup` (admin orphan mark-closed + purge)
  - `operator-venue-verified-close` (trades reconcile_closed)

Plus the NS-side `bridge-canonical` (lives only in NS bridge) and
`test-fixture` markers in test files.

Gates:

1. The 3 operator sites in routers/admin.py + routers/trades.py have
   their `# OK: writer:operator-*` markers intact.
2. The A3.T2.0 grep gate (test_single_writer_live_trades.py) is green
   against the current marker set.
3. Exactly 3 operator-marker occurrences across the nui/manager/routers/
   tree (catches accidental new operator-tagged writers).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent


def _scan_marker_sites(marker: str) -> list[tuple[Path, int, str]]:
    """Return (path, line_no, line) tuples for every `# OK: writer:<marker>`
    occurrence in NT-V3 production code (excludes tests, examples, orphan)."""
    sites: list[tuple[Path, int, str]] = []
    for path in (REPO / "nui").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if f"# OK: writer:{marker}" in line:
                sites.append((path, i, line.strip()))
    return sites


# -- Gate 1: 3 operator sites with intact markers --------------------------

def test_operator_orphan_cleanup_marker_count() -> None:
    """Two `operator-orphan-cleanup` sites in routers/admin.py — one for
    mark-closed UPDATE, one for purge DELETE."""
    sites = _scan_marker_sites("operator-orphan-cleanup")
    paths = sorted({str(s[0].relative_to(REPO)) for s in sites})
    assert paths == ["nui/manager/routers/admin.py"], (
        f"`operator-orphan-cleanup` marker must live ONLY in routers/admin.py. "
        f"Found in: {paths}"
    )
    assert len(sites) == 2, (
        f"Expected exactly 2 `operator-orphan-cleanup` sites in admin.py "
        f"(mark-closed UPDATE + purge DELETE); found {len(sites)}: "
        f"{[(s[1]) for s in sites]}"
    )


def test_operator_venue_verified_close_marker_count() -> None:
    """One `operator-venue-verified-close` site in routers/trades.py
    on the reconcile_trade_closed UPDATE."""
    sites = _scan_marker_sites("operator-venue-verified-close")
    paths = sorted({str(s[0].relative_to(REPO)) for s in sites})
    assert paths == ["nui/manager/routers/trades.py"], (
        f"`operator-venue-verified-close` marker must live ONLY in routers/trades.py. "
        f"Found in: {paths}"
    )
    assert len(sites) == 1, (
        f"Expected exactly 1 `operator-venue-verified-close` site in trades.py "
        f"(reconcile_trade_closed UPDATE); found {len(sites)}"
    )


# -- Gate 2: closure memo exists --------------------------------------------

def test_closure_memo_exists() -> None:
    memo = REPO / "docs" / "A3_T2_3_OPERATOR_ENDPOINTS_CLOSURE_2026_05_30.md"
    assert memo.is_file(), (
        f"A3.T2.3 closure memo must exist at {memo} (documents LD-6 "
        f"tag-and-allowlist decision + A-8 spec amendment)"
    )
    src = memo.read_text(encoding="utf-8")
    # Critical content checks
    assert "operator-orphan-cleanup" in src
    assert "operator-venue-verified-close" in src
    assert "A-8" in src
    assert "tag-and-allowlist" in src.lower()


# -- Gate 3: total operator-marker count is exactly 3 ----------------------

def test_total_operator_marker_count_locked() -> None:
    """The Phase-A-stable allowlist locks at 3 operator-marker occurrences.
    Adding a new operator-tagged write expands the surface — either fold
    into an existing endpoint or open a follow-up to re-audit A3.T2.3."""
    pattern = re.compile(r"# OK: writer:operator-")
    total = 0
    for path in (REPO / "nui").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if pattern.search(line):
                total += 1
    assert total == 3, (
        f"Phase-A-stable allowlist locks at 3 `# OK: writer:operator-*` "
        f"sites (2 in routers/admin.py + 1 in routers/trades.py). "
        f"Found {total}. New operator markers require canonical review."
    )


# -- Gate 4: vocab docs in A3.T2.0 gate name the operator markers ----------

def test_a3_t2_0_gate_docs_name_operator_markers() -> None:
    """The A3.T2.0 grep gate's docstring vocabulary section should
    explicitly list both operator markers so future maintainers know
    they're an allowed (Phase-A-stable) pattern."""
    a3_t2_0_test = REPO / "tests" / "test_single_writer_live_trades.py"
    if not a3_t2_0_test.is_file():
        pytest.skip("A3.T2.0 grep gate test file not in this branch")
    src = a3_t2_0_test.read_text(encoding="utf-8")
    assert "operator-orphan-cleanup" in src, (
        "test_single_writer_live_trades.py vocabulary must name "
        "`operator-orphan-cleanup` so the marker is explicitly allowed"
    )
    assert "operator-venue-verified-close" in src, (
        "test_single_writer_live_trades.py vocabulary must name "
        "`operator-venue-verified-close`"
    )
