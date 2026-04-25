"""INT-007 regression — AggKpi BTC regime card must read NTStore.regime live.

The card previously hardcoded "A · Bull+Stable" and "BTC 68,120 · ATR rank 28%"
regardless of actual regime state. This test ensures the literal strings stay
out of the value-rendering path AND that the AggKpi function declares
`const r = NTStore.regime`.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SRC  = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
DIST = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"


def _aggkpi_block(text: str) -> str:
    """Return the AggKpi function body (start to next function declaration)."""
    start = text.find("function AggKpi(")
    assert start >= 0, "AggKpi function not found"
    # Find the next top-level `function ` after AggKpi as a rough end marker.
    end_pat = re.compile(r"^function\s+\w+\(", re.MULTILINE)
    m = end_pat.search(text, start + len("function AggKpi("))
    end = m.start() if m else start + 5000
    return text[start:end]


def test_aggkpi_reads_live_regime():
    body = _aggkpi_block(SRC.read_text())
    assert "NTStore.regime" in body, "AggKpi must read NTStore.regime"
    assert "r.state" in body or "r.btcPrice" in body, "AggKpi must reference fields on r"


def test_btc_regime_card_no_hardcoded_values_in_render_path():
    """The literal strings must not appear in any value-rendering position.

    Comments are allowed (we keep an INT-007 audit-trail comment). The check
    looks for the strings outside of single-line comments.
    """
    body = _aggkpi_block(SRC.read_text())
    for needle in ("A · Bull+Stable", "BTC 68,120", "ATR rank 28%"):
        for line in body.splitlines():
            stripped = line.strip()
            if stripped.startswith("//"):
                continue  # comment — allowed
            assert needle not in line, (
                f"hardcoded {needle!r} still in AggKpi render path: {line!r}"
            )


def test_compiled_bundle_no_hardcoded_btc_card():
    """Compiled bundle should not contain the old hardcoded card text in any
    runtime-active code path. Babel preserves comments with --retain-lines so
    the INT-007 audit-trail comment is allowed; everything else is forbidden."""
    text = DIST.read_text()
    for needle in ("A · Bull+Stable", "68,120", "ATR rank 28%"):
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("//"):
                continue  # comment — preserved by --retain-lines, not executed
            assert needle not in line, (
                f"compiled bundle has hardcoded {needle!r} in non-comment line: {line!r}"
            )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
