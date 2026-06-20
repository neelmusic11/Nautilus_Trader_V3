"""A1.T6 / AUD-006 CI gate — canonical strategy MRO (post-v1-retirement).

Originally this gate enforced the canonical 4-mixin MRO chain that
``MIXIN_ORDER.md`` declared as the single source of truth:

    OrderLifecycleMixin · PositionMetadataMixin · SLGateMixin ·
    DailyPnLKillMixin · Strategy

The fleet has since migrated entirely off that chain to composed services +
forwarder mixins (B-006 / B-007), and BP-004 RETIRED the v1 mixin modules to
``/retired``. There are no conforming-MRO (v1) strategies left in the live
fleet, so this gate's remaining job is the INVERSE: assert every live strategy
is a composed-service migration that declares ``_NTV3_COMPOSED_SERVICES`` and
inherits NONE of the (now-retired) deprecated mixins.

``check_canonical_mro`` (in nui/sdk/strategy_checks.py, shared with
``ntv3 strategy validate``) still carries the composed-service branch this test
exercises. The shelved S2/ZvwapStrategy + S7/VisionDonchianChand strategies (the
last v1-mixin holdouts) were retired to ``Nautilus_Strategies/retired/`` in
BP-004 and are no longer part of the live fleet.

Citation:
- Canonical plan §4.2.3 (A1.T6, LD-18 (d))
- `strategies/shared/MIXIN_ORDER.md`
- BP-004 v1-mixin retirement (this PR)
"""
from __future__ import annotations

from pathlib import Path

import pytest

from nui.sdk.strategy_checks import check_canonical_mro, filtered_mro_names, import_class

# Make the strategies package importable.
NS_REPO = Path("/home/neelesh/Nautilus_Strategies")

# Every live strategy class — dotted import path → leaf class name. All are
# composed-service migrations (the v1-mixin holdouts S2/S7 were retired in
# BP-004). S1V1C/S1V12 are migrated but not in the active deploy lineup.
LIVE_STRATEGIES: dict[str, str] = {
    "S1V1C": "strategies.S1.S1_VisionDonchian_Binance.VisionDonchianV1C_NT:VisionDonchianV1C_NTStrategy",
    "S1V12": "strategies.S1.S1_VisionDonchian_Binance.VisionDonchianV1_2_NT:VisionDonchianV1_2_NTStrategy",
    "S3":    "strategies.S3.S3_MacheteV8b_Binance.MacheteV8b_NT:MacheteV8b_NT",
    "S4":    "strategies.S4.S4_RalliV1_Binance.RalliV1_NT:RalliV1_NTStrategy",
    "S5":    "strategies.S5.S5_ElliotV5HO_30m_Binance.ElliotV5HO_30m_NT:ElliotV5HO_30m_NTStrategy",
    "S6":    "strategies.S6.S6_AdaptiveTrend_V11_HO_Binance.AdaptiveTrendV11_NT:AdaptiveTrendV11_NTStrategy",
    "S8":    "strategies.S8.S8_ElliotV5HO_5m_Binance.ElliotV5HO_5m_NT:ElliotV5HO_NT",
    "S11":   "strategies.S11.S11_ns4dca_Binance.Newstrategy4dcaCTL_NT:Newstrategy4dcaCTL_NTStrategy",
}

_DEPRECATED_MIXINS = frozenset({
    "OrderLifecycleMixin", "PositionMetadataMixin",
    "SLGateMixin", "DailyPnLKillMixin",
})


@pytest.mark.parametrize(
    "label,spec",
    list(LIVE_STRATEGIES.items()),
    ids=lambda x: x if isinstance(x, str) and not x.startswith("strategies") else None,
)
def test_migrated_strategies_are_composed(label: str, spec: str) -> None:
    """Every live strategy declares the migration marker, inherits NO deprecated
    (retired) mixin, and passes check #3's composed-service branch."""
    cls = import_class(spec, NS_REPO)
    declared = getattr(cls, "_NTV3_COMPOSED_SERVICES", None)
    assert declared, (
        f"{label} ({cls.__name__}) must declare `_NTV3_COMPOSED_SERVICES`")
    mro_names = set(filtered_mro_names(cls))
    leaked = sorted(mro_names & _DEPRECATED_MIXINS)
    assert not leaked, (
        f"{label} ({cls.__name__}) still inherits retired mixin(s): {leaked}")
    # check #3 must AGREE (composed-service branch passes).
    assert check_canonical_mro(cls).passed


def test_live_strategy_registry_count() -> None:
    """Sanity: 8 live strategies post-v1-retirement (was 10; S2 + S7 retired to
    /retired in BP-004). If the fleet inventory changes, update this constant
    AND the overlay set in `strategies.d/*.yml`.
    """
    assert len(LIVE_STRATEGIES) == 8, (
        f"Expected 8 live strategies; have {len(LIVE_STRATEGIES)}"
    )
