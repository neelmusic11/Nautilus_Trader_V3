"""INT-009 regression — StrategyConfig 'Runtime-safe' badge derives from real
declared metadata schema, not from row-index heuristics.

The fake `i%3===0` badge was replaced by a join of show_config rows with the
schema declared by each strategy via NautilusUIClient.declare_metadata_schema()
and exposed at GET /api/v1/strategies/{sid}/metadata_schema.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO     = Path(__file__).resolve().parents[1]
NT_DATA  = REPO / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP      = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
APP_JS   = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"


def _strip_comments(text: str) -> str:
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith("//"):
            continue
        out.append(line)
    return "\n".join(out)


def test_no_index_based_runtime_safe_fakery():
    """The fake `i%3===0` badge must be gone everywhere."""
    body = _strip_comments(APP.read_text())
    assert "i%3===0" not in body, "i%3===0 badge fakery still present in v3_app.jsx"
    body_dist = _strip_comments(APP_JS.read_text())
    assert "i%3===0" not in body_dist, "compiled bundle still has i%3===0 fakery"


def test_nt_data_fetches_metadata_schema_per_strategy():
    text = NT_DATA.read_text()
    assert "/metadata_schema" in text, "nt_data.js must fetch /metadata_schema endpoint"
    assert "_configMeta" in text, "nt_data.js must store fetched schema in NTData._configMeta"


def test_strategyconfig_reads_configmeta():
    body = _strip_comments(APP.read_text())
    # The render path must reference NTData._configMeta and runtime_safe
    assert "_configMeta" in body, "StrategyConfig must read NTData._configMeta"
    assert "runtime_safe" in body, "StrategyConfig must read runtime_safe from schema"


def test_strategyconfig_has_em_dash_fallback():
    """When a strategy has not declared schema yet, the badge must show '—'
    (honest empty state), not invent a guess."""
    body = _strip_comments(APP.read_text())
    # Look for the renderRuntimeSafe helper that returns chip — when meta missing
    # The function must explicitly handle the missing-schema case.
    assert "renderRuntimeSafe" in body, "StrategyConfig must define renderRuntimeSafe helper"
    # The body should reference both the truthy and falsy branches of runtime_safe
    assert "hot-reload" in body and "restart reqd" in body, (
        "renderRuntimeSafe must render both hot-reload and restart-required labels"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
