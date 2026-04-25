"""INT-011 regression — Modify stop dialog must offer a numeric `new_sl` input.

The action dispatcher in v3_app.jsx reads `vals.new_sl` and toasts
"Missing new SL price" if undefined. The dialog therefore must declare an
input with key="new_sl" and kind="number". Without it the action is broken
end-to-end and the operator cannot modify stops from the UI.

This test parses both the source jsx and the compiled bundle so a regression
in either layer is caught.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SRC  = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
DIST = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"


def _modify_stop_block(text: str) -> str:
    """Return the modify-stop onAction object (source + a generous tail)."""
    idx = text.find('title:"Modify stop"')
    assert idx >= 0, "modify-stop dialog not found in jsx"
    return text[idx : idx + 2000]


def test_jsx_source_has_new_sl_number_input():
    body = _modify_stop_block(SRC.read_text())
    assert 'key:"new_sl"' in body, "modify-stop dialog must declare key:'new_sl' input"
    assert 'kind:"number"' in body, "modify-stop input must be kind:'number'"
    assert "label:" in body, "modify-stop input must have a label"


def test_compiled_bundle_contains_new_sl_input():
    text = DIST.read_text()
    assert "new_sl" in text, "compiled bundle missing new_sl — npm run build needs to run"
    assert text.count("new_sl") >= 2, "expected new_sl referenced in inputs + effects"


def test_dispatcher_reads_new_sl():
    """The dispatcher (v3_app.jsx) must read vals.new_sl in the modify-stop branch."""
    text = SRC.read_text()
    idx = text.find('title === "modify stop"')
    assert idx >= 0, "dispatcher branch for modify stop not found"
    branch = text[idx : idx + 400]
    assert "vals.new_sl" in branch, "dispatcher branch must reference vals.new_sl"
    assert "NTBus.modifyStop" in branch, "dispatcher must call NTBus.modifyStop"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
