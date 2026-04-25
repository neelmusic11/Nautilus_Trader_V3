"""INT-010 regression — "How it trades" panel composes from real config rows.

The panel previously hardcoded fake strategy parameters ("5% default, 20% cap
per signal", "trailing ATR(14) stop", "Binance best-bid/ask") regardless of
the actual strategy. Per operator decision option B, the panel now composes
each segment from the live show_config rows + adapter_config + risk-engine
state. Missing keys render as "—" rather than fake values.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO   = Path(__file__).resolve().parents[1]
APP    = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
APP_JS = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"


def _strip_comments(text: str) -> str:
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith("//"):
            continue
        out.append(line)
    return "\n".join(out)


def test_no_hardcoded_strategy_prose_in_render_path():
    body = _strip_comments(APP.read_text())
    fingerprints = [
        "5% default, 20% cap per signal",
        "trailing ATR(14) stop set at entry",
        "Binance best-bid/ask",
        "stop cancel+replace goes through the same Actor as entries",
    ]
    for needle in fingerprints:
        assert needle not in body, f"hardcoded strategy prose still in render path: {needle!r}"


def test_compiled_bundle_no_hardcoded_strategy_prose():
    body = _strip_comments(APP_JS.read_text())
    fingerprints = [
        "5% default, 20% cap per signal",
        "trailing ATR(14) stop set at entry",
        "Binance best-bid/ask",
    ]
    for needle in fingerprints:
        assert needle not in body, f"compiled bundle still has hardcoded prose: {needle!r}"


def test_how_it_trades_reads_config_and_adapter_and_risk():
    """The 'How it trades' panel should derive values from at least three
    live sources: NTStore.config (show_config), NTData._adapterConfig, and
    NTStore.riskEngine."""
    body = APP.read_text()
    # Find the How-it-trades label and look at a window after it
    idx = body.find('How it trades')
    assert idx >= 0
    window = body[idx : idx + 3500]
    assert "NTStore.config" in window, "must read NTStore.config"
    assert "_adapterConfig" in window or "adapter" in window.lower(), "must consider adapter_config"
    assert "riskEngine" in window, "must read risk-engine limits for max-notional"


def test_em_dash_fallback_for_missing_config():
    """If a config key has not been published the segment must render '—'."""
    body = APP.read_text()
    idx = body.find('How it trades')
    window = body[idx : idx + 3500]
    # The seg() helper returns "—" for null values
    assert "—" in window, "must use em-dash for missing config values"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
