"""INT-006 regression — LogsTable must read NTData._logBuffer with no mock fallback.

The previous code defined a const LOG_LINES = (() => {...})() that produced
fake log entries with hardcoded strategy names + symbols + prices, and used
it as the fallback when _logBuffer was empty. This test ensures the
generator and its fingerprints stay out of both source and compiled bundle.

The V3 log path (nui/sdk/client.py NautilusUIClient.log() → nui_logs PG table
→ manager polls every 2s → SSE "log" → nt_data.js _logBuffer) is verified
live end-to-end (see OPEN_QUESTIONS.md OQ-7).
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SRC  = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
DIST = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"


def _logstable_block(text: str) -> str:
    """Return the LogsTable function body."""
    start = text.find("function LogsTable(")
    assert start >= 0, "LogsTable function not found"
    # End at next top-level `function ` after a reasonable distance.
    end = text.find("\nfunction ", start + 100)
    if end < 0:
        end = start + 5000
    return text[start:end]


def test_log_lines_const_is_gone():
    """The mock generator must not be redefined anywhere in the source."""
    text = SRC.read_text()
    # The audit-trail comment may mention LOG_LINES — but no `const LOG_LINES = ...`
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("//"):
            continue  # comment — allowed
        assert "const LOG_LINES" not in line, (
            f"LOG_LINES const should be removed, found: {line!r}"
        )


def test_logstable_uses_buffer_only():
    body = _logstable_block(SRC.read_text())
    assert "NTData._logBuffer" in body, "LogsTable must read NTData._logBuffer"
    # Must NOT fall back to LOG_LINES anymore
    assert "LOG_LINES" not in body, (
        "LogsTable must not reference LOG_LINES — fall back to [] instead"
    )
    # Should fall back to empty array
    assert "_logBuffer || []" in body or "_logBuffer ?? []" in body, (
        "LogsTable must fall back to empty array when _logBuffer is missing"
    )


def test_compiled_bundle_no_mock_log_fingerprints():
    """Mock-specific strings must be absent from the compiled bundle's
    runtime-active code (comments preserved by --retain-lines are exempt)."""
    text = DIST.read_text()
    fingerprints = [
        "BTCUSDT 68120",
        "ETHUSDT",
        "signal emitted: LONG",
        "S1·v1.2",
        "ATR stop recalc · trailing 65800",
        "snapshot_orders → PG",
    ]
    for needle in fingerprints:
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("//"):
                continue
            assert needle not in line, (
                f"compiled bundle still has mock log fingerprint {needle!r} in: {line!r}"
            )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
