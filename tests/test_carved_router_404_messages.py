"""A3.T5-β.1 finding #16 — carved-router 404 message alignment.

The carve PRs (#11/#12/#13) introduced a regression: every
``_check_strategy_exists_local`` site in the new routers raised
``HTTPException(404, "Strategy not found")`` — dropping the sid that
the original manager.py-side ``_check_strategy_exists`` always
embedded in its message (``f"Strategy '{sid}' not found"``).

Inconsistency surface: log scrapers, UI toast renderers, and tests
that match on the response detail would silently work for some
endpoints and break for others.

These tests pin the consistent form so future router additions
inherit it without thinking about it.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
ROUTERS_DIR = REPO_ROOT / "nui" / "manager" / "routers"
MANAGER_PY = REPO_ROOT / "nui" / "manager" / "manager.py"

# The canonical form, matching manager.py:240's _check_strategy_exists:
#   raise HTTPException(404, f"Strategy '{sid}' not found")
# Detail-style equivalent for sites that use keyword args:
#   raise HTTPException(status_code=404, detail=f"Strategy '{strategy_id}' not found")
_CANONICAL_BARE_RE = re.compile(
    r"""HTTPException\(\s*404\s*,\s*f["']Strategy '\{[A-Za-z_]+\}' not found["']\s*\)"""
)
_CANONICAL_DETAIL_RE = re.compile(
    r"""HTTPException\(\s*status_code\s*=\s*404\s*,\s*detail\s*=\s*f["']Strategy '\{[A-Za-z_]+\}' not found["']\s*\)"""
)


def _all_router_files() -> list[Path]:
    return sorted(p for p in ROUTERS_DIR.glob("*.py") if p.name != "__init__.py")


def test_no_bare_strategy_not_found_message():
    """Every router 404-for-missing-strategy must embed the sid via
    an f-string. The pre-β.1 ``"Strategy not found"`` (no sid) form
    is the regression we're guarding against."""
    bad_sites: list[str] = []
    for path in _all_router_files():
        text = path.read_text()
        for line_no, line in enumerate(text.splitlines(), 1):
            # Catches both `"Strategy not found"` and `'Strategy not found'`.
            # No \b before the opening quote — space/comma to quote is not a
            # word boundary; require the literal quote directly.
            if re.search(r'HTTPException\([^)]*?["\']Strategy not found["\']', line):
                bad_sites.append(f"{path.relative_to(REPO_ROOT)}:{line_no}")
    assert not bad_sites, (
        f"β.1 finding #16 regressed — carved routers contain "
        f"sid-less 'Strategy not found' messages: {bad_sites}. "
        f"Use f\"Strategy '{{sid}}' not found\" (matches manager.py:240)"
    )


def test_strategy_404_messages_match_canonical_form():
    """Positive check: every strategy-404 site in the routers uses
    the canonical f-string form. Catches creative rewordings that
    bypass the negative test above."""
    sites = []
    for path in _all_router_files():
        text = path.read_text()
        for line_no, line in enumerate(text.splitlines(), 1):
            if "Strategy" not in line or "not found" not in line:
                continue
            if "HTTPException" not in line:
                continue
            # Must match one of the two canonical forms.
            if _CANONICAL_BARE_RE.search(line) or _CANONICAL_DETAIL_RE.search(line):
                continue
            sites.append((path.relative_to(REPO_ROOT), line_no, line.strip()))
    assert not sites, (
        f"β.1 finding #16 — non-canonical strategy-404 message(s): "
        f"{sites}. Required form: "
        f"f\"Strategy '{{sid}}' not found\" (bare) or "
        f"detail=f\"Strategy '{{strategy_id}}' not found\" (kwarg)"
    )


def test_manager_py_canonical_form_still_present():
    """Anchor: the canonical message lives at manager.py:240. If
    manager.py is refactored or the message is changed there, the
    canonical form on the router side needs to track."""
    text = MANAGER_PY.read_text()
    assert "f\"Strategy '{sid}' not found\"" in text, (
        "manager.py no longer carries the canonical "
        "f\"Strategy '{sid}' not found\" message — update this test "
        "and the routers to match the new canonical form"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
