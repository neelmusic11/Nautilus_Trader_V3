"""INT-008 regression — PortfolioPage heart-beat chip must read live state.

The chip previously rendered "all heart-beats green · last recon 42s ago"
regardless of actual heart-beat staleness or recon cycle age. This test
ensures the literal string is gone from runtime code paths and that the
chip derives from NTStore.manager.staleHeartbeats + NTStore.systemHealth.recon.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SRC  = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
DIST = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"


def _portfoliopage_block(text: str) -> str:
    start = text.find("function PortfolioPage(")
    assert start >= 0
    end = text.find("\nfunction ", start + 100)
    return text[start : end if end > 0 else start + 6000]


def test_portfoliopage_reads_stale_heartbeats_and_recon():
    body = _portfoliopage_block(SRC.read_text())
    assert "staleHeartbeats" in body, "PortfolioPage must read NTStore.manager.staleHeartbeats"
    assert "lastRunS" in body or "systemHealth" in body, "PortfolioPage must read recon state"


def test_no_hardcoded_chip_text_in_render_path():
    body = _portfoliopage_block(SRC.read_text())
    needle = "all heart-beats green · last recon 42s ago"
    for line in body.splitlines():
        if line.strip().startswith("//"):
            continue
        assert needle not in line, f"hardcoded chip text in render path: {line!r}"


def test_compiled_bundle_no_hardcoded_chip_text():
    text = DIST.read_text()
    needle = "all heart-beats green · last recon 42s ago"
    for line in text.splitlines():
        if line.strip().startswith("//"):
            continue
        assert needle not in line, f"compiled bundle still has hardcoded chip text: {line!r}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
