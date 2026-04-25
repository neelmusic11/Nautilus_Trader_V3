"""INT-005 regression — V3TweaksPanel is permanently dropped from deployment.

Operator decision (2026-04-25): the tweaks panel is a design-only feature
and must not appear in the deployed UI. This test guards against accidental
re-introduction either as a separate file (per INT-002) or inlined back into
v3_ext.jsx + mounted from v3_app.jsx.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO   = Path(__file__).resolve().parents[1]
APP    = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
EXT    = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_ext.jsx"
APP_JS = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"
EXT_JS = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_ext.js"
COMPONENTS_DIR = REPO / "nui" / "manager" / "static" / "v3" / "components"


def _strip_comments(text: str) -> str:
    """Drop // line comments and /* block comments */ (single-line forms only)."""
    out_lines = []
    for line in text.splitlines():
        # block-comment-on-one-line stripping
        while "/*" in line and "*/" in line:
            i, j = line.find("/*"), line.find("*/")
            if i < j:
                line = line[:i] + line[j + 2 :]
            else:
                break
        s = line.strip()
        if s.startswith("//"):
            continue
        out_lines.append(line)
    return "\n".join(out_lines)


def test_no_v3tweakspanel_function_definition():
    body = _strip_comments(EXT.read_text())
    assert "function V3TweaksPanel" not in body, (
        "V3TweaksPanel function definition must remain removed from v3_ext.jsx"
    )


def test_v3tweakspanel_not_exported():
    body = _strip_comments(EXT.read_text())
    assert "V3TweaksPanel," not in body and "V3TweaksPanel\n" not in body, (
        "V3TweaksPanel must not appear in the V3 module exports"
    )


def test_v3tweakspanel_not_mounted():
    body = _strip_comments(APP.read_text())
    assert "V3.V3TweaksPanel" not in body and "<V3TweaksPanel" not in body, (
        "V3TweaksPanel must not be mounted in v3_app.jsx"
    )


def test_compiled_bundles_have_no_v3tweakspanel():
    for path in (APP_JS, EXT_JS):
        body = _strip_comments(path.read_text())
        assert "V3TweaksPanel" not in body, (
            f"compiled bundle {path.name} still contains V3TweaksPanel — npm run build needed"
        )


def test_no_standalone_tweaks_panel_jsx_file():
    """Per INT-002: the design's standalone tweaks-panel.jsx must never be
    copied into the implementation tree."""
    assert not (COMPONENTS_DIR / "tweaks-panel.jsx").exists()
    assert not (COMPONENTS_DIR / "TweaksPanel.jsx").exists()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
