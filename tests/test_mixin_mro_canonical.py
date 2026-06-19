"""A1.T6 / AUD-006 CI gate — canonical strategy MRO.

This is the *stricter* of the two MRO tests in the repo. The NS-side
`strategies/shared/tests/test_mixin_mro.py` enforces "no regression from
the current per-strategy MRO" (it accepts the 3-mixin outliers as
expected state). This test enforces the **canonical 4-mixin MRO** that
`MIXIN_ORDER.md` declares as the single source of truth:

    OrderLifecycleMixin
    PositionMetadataMixin
    SLGateMixin
    DailyPnLKillMixin
    Strategy

The audit (AUD-006 PARTIALLY-VERIFIED MED) identified 4 strategies that
ship today with only the first 2 mixins + Strategy: S1V1C, S1V12, S6,
S11. Retrofitting them is A1.T6 PR2 (per the proposed PR split — see
`memory/project_redesign_execution_2026_05_21.md` §"Latest decisions").
PR1 (this file) ships the gate and an explicit allowlist documenting
the pending retrofit; PR2 progressively removes strategies from the
allowlist as each is retrofitted + container-verified.

The companion test `test_allowlist_is_eventually_empty` is marked xfail
(strict=False) so PR2 progress is visible in CI output without breaking
the build, and so the day the allowlist hits empty, the xfail flips to
xpass and surfaces "A1.T6 PR2 complete — remove the xfail marker."

Citation:
- `AUDIT_NT-V3_2026_05_20_VERIFIED.md:181-185` (AUD-006 PARTIALLY-VERIFIED MED)
- Canonical plan §4.2.3 (A1.T6, LD-18 (d))
- `strategies/shared/MIXIN_ORDER.md` (source of truth for the canonical order)
"""
from __future__ import annotations

from pathlib import Path

import pytest

# The canonical MRO tail + the check logic are the single source of truth in
# nui/sdk/strategy_checks.py (B.1.T2.b), shared with `ntv3 strategy validate`.
# This gate keeps the fleet inventory (LIVE_STRATEGIES) + the PR2 tracking
# tests; it calls `check_canonical_mro` per strategy.
from nui.sdk.strategy_checks import check_canonical_mro, filtered_mro_names, import_class

# Make the strategies package importable.
NS_REPO = Path("/home/neelesh/Nautilus_Strategies")

# Every live strategy class — dotted import path → leaf class name.
LIVE_STRATEGIES: dict[str, str] = {
    "S1V1C": "strategies.S1.S1_VisionDonchian_Binance.VisionDonchianV1C_NT:VisionDonchianV1C_NTStrategy",
    "S1V12": "strategies.S1.S1_VisionDonchian_Binance.VisionDonchianV1_2_NT:VisionDonchianV1_2_NTStrategy",
    "S2":    "strategies.S2.S2_ZvwapStrategy_Binance.ZvwapStrategy_NT:ZvwapStrategy_NT",
    "S3":    "strategies.S3.S3_MacheteV8b_Binance.MacheteV8b_NT:MacheteV8b_NT",
    "S4":    "strategies.S4.S4_RalliV1_Binance.RalliV1_NT:RalliV1_NTStrategy",
    "S5":    "strategies.S5.S5_ElliotV5HO_30m_Binance.ElliotV5HO_30m_NT:ElliotV5HO_30m_NTStrategy",
    "S6":    "strategies.S6.S6_AdaptiveTrend_V11_HO_Binance.AdaptiveTrendV11_NT:AdaptiveTrendV11_NTStrategy",
    "S7":    "strategies.S7.S7_VisionDonchianChand_Binance.VisionDonchianChand_NT:VisionDonchianV1_2_Chand_NTStrategy",
    "S8":    "strategies.S8.S8_ElliotV5HO_5m_Binance.ElliotV5HO_5m_NT:ElliotV5HO_NT",
    "S11":   "strategies.S11.S11_ns4dca_Binance.Newstrategy4dcaCTL_NT:Newstrategy4dcaCTL_NTStrategy",
}

# A1.T6 PR2 (2026-05-23): allowlist emptied. All 4 outliers (S1V1C, S1V12,
# S6, S11) were retrofitted with SLGateMixin + DailyPnLKillMixin in NS
# commit `<pr2-sha>` and now match the canonical 4-mixin chain. The
# xfail tracker test below now xpasses; the test_allowlisted_outliers_
# have_known_current_mro parametrization yields zero cases.
PR2_RETROFIT_ALLOWLIST: frozenset[str] = frozenset()

# B-006 (M5) onward: strategies migrated off the 4-mixin chain to composed
# services (OrderLogService + PositionMetadataService). They stay in the
# 10-strategy registry but are NOT held to the canonical 4-mixin MRO — instead
# `test_migrated_strategies_are_composed` asserts they declare the migration
# marker (`_NTV3_COMPOSED_SERVICES`) and inherit NO deprecated mixin. Behavior
# preservation is proven by the per-strategy LD-22 parity gate
# (tests/migration/test_<alias>_parity.py). Future B.2/B.3 migrations add here.
#   S6    — B-006 (M5, first deletion); parity tests/migration/test_s6_at_v11_parity.py
#   S1V1C — B-007 (M6, 2nd deletion);   parity tests/migration/test_s1_vd_parity.py
#   S11   — B-007 (M6, 3rd deletion);   parity tests/migration/test_s11_ns4dca_parity.py
#   S5    — B-007 (4th deletion);       parity tests/migration/test_s5_elliot_parity.py
#           (UNLIKE the prior three, S5 ACTIVELY used SLGateMixin +
#           DailyPnLKillMixin, so the migration BUILT SLGateService +
#           DailyPnLKillService; S5 holds all four composed services.)
#   S1V12 — B-007 (5th deletion);       parity tests/migration/test_s1_vd_v12_parity.py
#           (the bidirectional sibling of S1V1C; like S6/S1V1C/S11 its
#           SLGateMixin + DailyPnLKillMixin were DORMANT and are dropped — it
#           holds OrderLogService + PositionMetadataService only.)
#   S4    — B-007 (6th + final deletion); parity tests/migration/test_s4_ralli_parity.py
#           (the dynamic-universe RalliV1; LIKE S5 it ACTIVELY used SLGateMixin +
#           DailyPnLKillMixin, so the migration holds all four composed
#           services: OrderLogService + PositionMetadataService + SLGateService +
#           DailyPnLKillService.)
#   S3    — B-007 (7th deletion);        parity tests/migration/test_s3_machete_parity.py
#           (MacheteV8b; LIKE S5/S4 it ACTIVELY used SLGateMixin + DailyPnLKillMixin
#           (incl. _sl_observe_close), so the migration holds all four composed
#           services. S3 never overrode _metadata_class() -> the
#           PositionMetadataService uses the default BaseEntryMetadata.)
#   S8    — B-007 (8th deletion);        parity tests/migration/test_s8_elliot_5m_parity.py
#           (ElliotV5HO_NT, the 5m ElliotV5HO; LIKE S5/S4/S3 it ACTIVELY used
#           SLGateMixin + DailyPnLKillMixin (incl. _sl_observe_close), so the
#           migration holds all four composed services. Like S3 it never overrode
#           _metadata_class() -> the PositionMetadataService uses the default
#           BaseEntryMetadata. Carries the LD-RD-2 "fix + record" daily-kill
#           threshold correction (config was DEAD in v1; v2 respects it; no change
#           at the deployed 0.08). NOTE: the class name ElliotV5HO_NT is the
#           SEPARATE Phase-E.5 commingled-id concern, intentionally LEFT UNCHANGED.)
MIGRATED_TO_COMPOSITION: frozenset[str] = frozenset({"S6", "S1V1C", "S11", "S5", "S1V12", "S4", "S3", "S8"})

_DEPRECATED_MIXINS = frozenset({
    "OrderLifecycleMixin", "PositionMetadataMixin",
    "SLGateMixin", "DailyPnLKillMixin",
})

# What the outliers currently have — used by the allowlisted-state test
# so PR2 progress is testable rather than just informational.
CURRENT_OUTLIER_MRO: list[str] = [
    "OrderLifecycleMixin",
    "PositionMetadataMixin",
    "Strategy",
]


@pytest.mark.parametrize(
    "label,spec",
    [(k, v) for k, v in LIVE_STRATEGIES.items()
     if k not in PR2_RETROFIT_ALLOWLIST and k not in MIGRATED_TO_COMPOSITION],
    ids=lambda x: x if isinstance(x, str) and not x.startswith("strategies") else None,
)
def test_canonical_mro_for_conforming_strategies(label: str, spec: str) -> None:
    """Every non-allowlisted, non-migrated strategy MUST match the canonical 4-mixin chain."""
    cls = import_class(spec, NS_REPO)
    result = check_canonical_mro(cls)
    assert result.passed, (
        f"{label} ({cls.__name__}): {result.summary}\n" + "\n".join(result.details)
    )


@pytest.mark.parametrize(
    "label,spec",
    [(k, v) for k, v in LIVE_STRATEGIES.items() if k in MIGRATED_TO_COMPOSITION],
    ids=lambda x: x if isinstance(x, str) and not x.startswith("strategies") else None,
)
def test_migrated_strategies_are_composed(label: str, spec: str) -> None:
    """B-006+: a composed-service migrated strategy declares the migration marker,
    inherits NO deprecated mixin, and passes check #3's composed-service branch."""
    cls = import_class(spec, NS_REPO)
    declared = getattr(cls, "_NTV3_COMPOSED_SERVICES", None)
    assert declared, (
        f"{label} ({cls.__name__}) is in MIGRATED_TO_COMPOSITION but does not "
        "declare `_NTV3_COMPOSED_SERVICES`")
    mro_names = set(filtered_mro_names(cls))
    leaked = sorted(mro_names & _DEPRECATED_MIXINS)
    assert not leaked, (
        f"{label} ({cls.__name__}) migrated to composition but still inherits "
        f"deprecated mixin(s): {leaked}")
    # check #3 must AGREE (composed-service branch passes).
    assert check_canonical_mro(cls).passed


@pytest.mark.parametrize(
    "label,spec",
    [(k, v) for k, v in LIVE_STRATEGIES.items() if k in PR2_RETROFIT_ALLOWLIST],
    ids=lambda x: x if isinstance(x, str) and not x.startswith("strategies") else None,
)
def test_allowlisted_outliers_have_known_current_mro(label: str, spec: str) -> None:
    """The 4 outliers currently have OLM + PMM + Strategy (no SLGateMixin
    or DailyPnLKillMixin). When PR2 retrofits one of them, this test
    fails for that strategy — the fix is to remove it from
    `PR2_RETROFIT_ALLOWLIST` (which moves it to the canonical-conforming
    test above) and re-run.
    """
    cls = import_class(spec, NS_REPO)
    actual = filtered_mro_names(cls)
    assert actual == CURRENT_OUTLIER_MRO, (
        f"{label} ({cls.__name__}): MRO no longer matches the allowlisted "
        f"outlier shape.\n"
        f"  outlier shape: {CURRENT_OUTLIER_MRO}\n"
        f"  actual:        {actual}\n"
        f"If you retrofitted this strategy (PR2), REMOVE '{label}' from "
        f"PR2_RETROFIT_ALLOWLIST so it falls under the strict canonical "
        f"check above."
    )


@pytest.mark.xfail(
    strict=False,
    reason=(
        "A1.T6 PR2 retrofits the 4 outliers (S1V1C, S1V12, S6, S11). When "
        "PR2 completes, this xfail will xpass — remove the marker and "
        "delete the PR2_RETROFIT_ALLOWLIST + the outlier-shape test above."
    ),
)
def test_pr2_retrofit_allowlist_is_empty() -> None:
    """Tracks PR2 progress. Fails (xfail) until the allowlist hits empty.
    Then xpasses, signalling A1.T6 closure.
    """
    assert not PR2_RETROFIT_ALLOWLIST, (
        f"PR2 retrofit pending for: {sorted(PR2_RETROFIT_ALLOWLIST)}"
    )


def test_all_ten_live_strategies_in_registry() -> None:
    """Sanity: 10 live strategies. If the fleet inventory changes, update
    this constant AND the overlay set in `strategies.d/*.yml`.
    """
    assert len(LIVE_STRATEGIES) == 10, (
        f"Expected 10 live strategies; have {len(LIVE_STRATEGIES)}"
    )
