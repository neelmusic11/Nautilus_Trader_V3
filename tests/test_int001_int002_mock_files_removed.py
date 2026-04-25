"""INT-001 + INT-002 regression — mock files deleted, README documents
permanent exclusion of tweaks-panel.

INT-001: nui/manager/static/v3/data/mock.js and mock_ext.js no longer exist
in the implementation tree. They were never loaded by the V3 shell
(ui_assets.py loads only helpers.js + nt_data.js + dist/*.js) so deletion
is purely cleanup.

INT-002: nui/manager/static/v3/components/README.md documents the
permanent exclusion of tweaks-panel.jsx (operator decision 2026-04-25).
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO          = Path(__file__).resolve().parents[1]
DATA_DIR      = REPO / "nui" / "manager" / "static" / "v3" / "data"
COMPONENTS    = REPO / "nui" / "manager" / "static" / "v3" / "components"
UI_ASSETS     = REPO / "nui" / "manager" / "ui_assets.py"


def test_mock_js_deleted():
    assert not (DATA_DIR / "mock.js").exists(), "mock.js must be removed"


def test_mock_ext_js_deleted():
    assert not (DATA_DIR / "mock_ext.js").exists(), "mock_ext.js must be removed"


def test_no_references_to_deleted_mock_files():
    """Anywhere in the v3 components/data tree or in ui_assets.py."""
    candidates = [
        *COMPONENTS.glob("*.jsx"),
        *DATA_DIR.glob("*.js"),
        UI_ASSETS,
    ]
    for path in candidates:
        text = path.read_text()
        for needle in ("mock.js", "mock_ext.js", "data/mock.js", "data/mock_ext.js"):
            for line in text.splitlines():
                if line.lstrip().startswith("#") or line.lstrip().startswith("//"):
                    continue  # comments allowed (e.g. INT-006 audit-trail comment)
                assert needle not in line, (
                    f"{path.name}: stale reference to {needle!r}: {line!r}"
                )


def test_components_readme_exists_and_documents_tweaks_panel_exclusion():
    readme = COMPONENTS / "README.md"
    assert readme.exists(), "components/README.md must exist (INT-002)"
    text = readme.read_text()
    assert "tweaks-panel.jsx" in text, "README must reference tweaks-panel.jsx"
    assert "DO NOT PORT" in text or "permanent" in text.lower(), (
        "README must explicitly document the permanent exclusion decision"
    )
    assert "INT-005" in text, "README should reference the removal INT for traceability"


def test_components_readme_documents_no_mocks_policy():
    text = (COMPONENTS / "README.md").read_text()
    assert "No mocks anywhere" in text or "no mocks" in text.lower(), (
        "README should remind future maintainers of the no-mocks policy"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
