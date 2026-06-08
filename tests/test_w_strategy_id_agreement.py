"""A1.T4 / AUD-040 CI gate — strategy_id 4-source in-tree agreement.

For every overlay in `strategies.d/*.yml`, assert the strategy identifier
agrees across the 4 in-tree sources:

  1. Overlay env  — `services.<svc>.environment.NAUTILUS_UI_STRATEGY_ID`
  2. Overlay label — `services.<svc>.labels.nautilus.strategy_id`
  3. Strategy YAML — `nui.strategy_id`
  4. Dataclass default — `<Config>.nui_strategy_id`

The 5th source (PG `strategies.id` runtime UPSERT) is deferred until
testcontainers-python lands in Phase A.1 per LD-33. Live PG agreement was
verified out-of-band by the 2026-05-20 audit
(`AUDIT_NT-V3_2026_05_20_VERIFIED.md:362-370`); this gate covers the
sources that diverge silently at *deploy time* — which is what FM-03
(strategy_id 5-place agreement) actually catches.

Citation:
- `AUDIT_NT-V3_2026_05_20_VERIFIED.md:391-393` (AUD-040 VERIFIED HIGH)
- `docs/audit_2026_05_20/22_wiring_verification.md:305-376`
- Canonical plan §4.2.1 A1.T4

Per LD-18 (b) this gate is one of the 4 mandatory CI gates from
Phase A.1 onward.

The check logic lives in nui/sdk/strategy_checks.py (B.1.T2.b) as the
single source of truth shared with `ntv3 strategy validate`. This gate
keeps the fleet inventory (the 10 overlays) and the per-overlay sanity
test; it calls `check_strategy_id_agreement` for each overlay.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from nui.sdk.strategy_checks import check_strategy_id_agreement

# Repo roots.
NT_V3_ROOT = Path(__file__).resolve().parent.parent
NS_REPO = Path("/home/neelesh/Nautilus_Strategies")

OVERLAY_DIR = NT_V3_ROOT / "strategies.d"


def _discover_overlays() -> list[Path]:
    """Return overlay YAMLs to gate — skips README + the template example."""
    return [p for p in sorted(OVERLAY_DIR.glob("*.yml")) if not p.name.startswith("_")]


OVERLAYS = _discover_overlays()


@pytest.mark.parametrize("overlay_path", OVERLAYS, ids=lambda p: p.stem)
def test_strategy_id_agrees_across_four_in_tree_sources(overlay_path: Path) -> None:
    result = check_strategy_id_agreement(overlay_path, NS_REPO)
    assert result.passed, (
        f"{overlay_path.name}: {result.summary}\n" + "\n".join(result.details)
    )


def test_all_ten_overlays_discovered() -> None:
    """Sanity: 10 production overlays. If this count changes, update the audit
    baseline and the W-6/W-8 wiring annex.
    """
    assert len(OVERLAYS) == 10, (
        f"Expected 10 production overlays; discovered {len(OVERLAYS)}: "
        f"{[p.name for p in OVERLAYS]}"
    )
