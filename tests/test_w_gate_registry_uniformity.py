"""A1.T5 / AUD-036 CI gate — GATE_REGISTRY uniformity.

For every production strategy YAML, assert all 15 canonical gate toggles
declared in `Nautilus_Strategies/strategies/GATE_REGISTRY.md` are present.
A YAML may set a toggle to `false` (the operator default) — what matters
is that the uniform menu exists across the whole fleet.

Why uniformity matters (per GATE_REGISTRY.md §"Why 'unwired but present' is the standard"):
- Operator UX: `grep -c '_enabled' strategy_config.yaml` returns the same
  count for every strategy.
- NUI dashboard introspection: uniform schema → uniform dashboard.
- Retrofit safety: when a future PR wires a previously-unwired gate, the
  toggle is already in YAML + Config, so the change is config-only with
  zero deployment lag.

This gate also enforces the contract that paired with W1.T1
(`forbid_unknown_fields=True` on every Config): every YAML key now MUST
have a matching dataclass field, AND every canonical gate toggle MUST be
present in every YAML.

Citation:
- `AUDIT_NT-V3_2026_05_20_VERIFIED.md:371-375` (AUD-036 PARTIALLY-VERIFIED CRITICAL)
- `docs/audit_2026_05_20/22_wiring_verification.md` §AUD-036
- Canonical plan §4.2.2 (A1.T5, LD-18 (c))

The audit's claim of "S4 also missing gvwap_macro_enabled" was already
addressed pre-audit in NS commit `6efe02a`. Verified-at-source backfill
on 2026-05-22 is S4: g7_volume_sort (1) + S5: g7_volume_sort,
gvwap_macro/dev/width_enabled (4) = 5 gates total. The plan's
"15 toggles" canonical count comes from the GATE_REGISTRY.md table;
the registry's prior header claim of "16 toggles" double-counted
`upnl_stream_enabled` (a UI streaming toggle, NOT a gate).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

# Repo roots.
NS_REPO = Path("/home/neelesh/Nautilus_Strategies")
NS_STRATEGIES_DIR = NS_REPO / "strategies"

# Canonical 15-toggle set per GATE_REGISTRY.md table (lines 25-39).
# Note: `g7_volume_sort` is the canonical name (no `_enabled` suffix).
CANONICAL_GATE_TOGGLES: frozenset[str] = frozenset({
    "g1_enabled",
    "g2_enabled",
    "g9_enabled",
    "g9_liq_enabled",
    "g7_volume_sort",
    "rc1_enabled",
    "reg_v11_enabled",
    "s13_enabled",
    "s14_enabled",
    "vscore_enabled",
    "gamma_enabled",
    "g2_ho_enabled",
    "gvwap_macro_enabled",
    "gvwap_dev_enabled",
    "gvwap_width_enabled",
})

# The 10 production strategy YAML paths (matching the overlays in
# strategies.d/*.yml). demo_strategy is excluded — it's the canonical
# reference but not a production strategy.
PRODUCTION_YAML_PATHS: list[Path] = [
    NS_STRATEGIES_DIR / "S1/S1_VisionDonchian_Binance/s1_vd_nt_config.yaml",
    NS_STRATEGIES_DIR / "S1/S1_VisionDonchian_Binance/s1_vd_v12_config.yaml",
    NS_STRATEGIES_DIR / "S2/S2_ZvwapStrategy_Binance/strategy_config.yaml",
    NS_STRATEGIES_DIR / "S3/S3_MacheteV8b_Binance/strategy_config.yaml",
    NS_STRATEGIES_DIR / "S4/S4_RalliV1_Binance/strategy_config.yaml",
    NS_STRATEGIES_DIR / "S5/S5_ElliotV5HO_30m_Binance/strategy_config.yaml",
    NS_STRATEGIES_DIR / "S6/S6_AdaptiveTrend_V11_HO_Binance/at_v11_ho_nt_config.yaml",
    NS_STRATEGIES_DIR / "S7/S7_VisionDonchianChand_Binance/strategy_config.yaml",
    NS_STRATEGIES_DIR / "S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml",
    NS_STRATEGIES_DIR / "S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml",
]


def _flatten_keys(node: Any, out: set[str]) -> None:
    """Walk a YAML tree and collect every mapping key encountered.

    The `strategy:` block in many strategy YAMLs nests params one level
    deep; the canonical gate toggles live there. By flattening, we tolerate
    `strategy.g1_enabled: true` and `g1_enabled: true` alike — what matters
    is whether the key is anywhere in the document.
    """
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str):
                out.add(k)
            _flatten_keys(v, out)
    elif isinstance(node, list):
        for item in node:
            _flatten_keys(item, out)


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open() as f:
        return yaml.safe_load(f) or {}


@pytest.mark.parametrize(
    "yaml_path",
    PRODUCTION_YAML_PATHS,
    ids=lambda p: p.parent.name,
)
def test_strategy_yaml_declares_all_canonical_gate_toggles(yaml_path: Path) -> None:
    assert yaml_path.exists(), f"Production YAML missing: {yaml_path}"
    doc = _read_yaml(yaml_path)

    present: set[str] = set()
    _flatten_keys(doc, present)

    missing = CANONICAL_GATE_TOGGLES - present
    assert not missing, (
        f"{yaml_path.relative_to(NS_REPO)}: missing canonical gate toggle(s) "
        f"{sorted(missing)}.\n"
        f"Canonical set ({len(CANONICAL_GATE_TOGGLES)}): "
        f"{sorted(CANONICAL_GATE_TOGGLES)}.\n"
        f"Add each missing key with `false` default to the YAML + the "
        f"matching Config dataclass field (per GATE_REGISTRY.md §"
        f"'Adding a new gate to the canonical schema'). Defaults MUST be "
        f"`false` to preserve current behaviour (LD-36)."
    )


def test_canonical_set_size_matches_registry() -> None:
    """Guard against accidental edits to CANONICAL_GATE_TOGGLES. The
    registry table at strategies/GATE_REGISTRY.md lines 25-39 enumerates
    exactly 15 gate toggles; if a future PR adds a 16th gate, it must
    update both that table AND this constant together.
    """
    assert len(CANONICAL_GATE_TOGGLES) == 15, (
        f"CANONICAL_GATE_TOGGLES has {len(CANONICAL_GATE_TOGGLES)} keys; "
        f"expected 15 per GATE_REGISTRY.md. If a gate was added/removed, "
        f"update both this constant AND the registry's gate table in the "
        f"same PR."
    )


def test_all_ten_production_yamls_discovered() -> None:
    """Sanity: 10 production YAMLs. If this count changes, update the
    fleet inventory and the strategies.d/ overlay set."""
    assert len(PRODUCTION_YAML_PATHS) == 10, (
        f"Expected 10 production YAMLs; have {len(PRODUCTION_YAML_PATHS)}"
    )
    for p in PRODUCTION_YAML_PATHS:
        assert p.exists(), f"Production YAML missing on disk: {p}"
