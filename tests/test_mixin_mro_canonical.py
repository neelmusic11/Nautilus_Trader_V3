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

import sys
from pathlib import Path

import pytest

# Make the strategies package importable.
NS_REPO = Path("/home/neelesh/Nautilus_Strategies")
if str(NS_REPO) not in sys.path:
    sys.path.insert(0, str(NS_REPO))

CANONICAL_MRO_TAIL: list[str] = [
    "OrderLifecycleMixin",
    "PositionMetadataMixin",
    "SLGateMixin",
    "DailyPnLKillMixin",
    "Strategy",
]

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

# What the outliers currently have — used by the allowlisted-state test
# so PR2 progress is testable rather than just informational.
CURRENT_OUTLIER_MRO: list[str] = [
    "OrderLifecycleMixin",
    "PositionMetadataMixin",
    "Strategy",
]


def _import_class(spec: str) -> type:
    """Import a class given a `module.path:ClassName` spec."""
    module_path, _, class_name = spec.partition(":")
    module = __import__(module_path, fromlist=[class_name])
    return getattr(module, class_name)


def _filtered_mro_names(cls: type) -> list[str]:
    """Walk `cls.__mro__[1:]` and stop at `Strategy` — anything below
    (Actor / Component / object) is NT-core base infrastructure.
    """
    names = [c.__name__ for c in cls.__mro__[1:]]
    if "Strategy" not in names:
        raise AssertionError(
            f"{cls.__name__} bases {names!r} do not contain 'Strategy'"
        )
    return names[: names.index("Strategy") + 1]


@pytest.mark.parametrize(
    "label,spec",
    [(k, v) for k, v in LIVE_STRATEGIES.items() if k not in PR2_RETROFIT_ALLOWLIST],
    ids=lambda x: x if isinstance(x, str) and not x.startswith("strategies") else None,
)
def test_canonical_mro_for_conforming_strategies(label: str, spec: str) -> None:
    """Every non-allowlisted strategy MUST match the canonical 4-mixin chain."""
    cls = _import_class(spec)
    actual = _filtered_mro_names(cls)
    assert actual == CANONICAL_MRO_TAIL, (
        f"{label} ({cls.__name__}): MRO drift from canonical chain.\n"
        f"  expected: {CANONICAL_MRO_TAIL}\n"
        f"  actual:   {actual}\n"
        f"See strategies/shared/MIXIN_ORDER.md for the canonical order. "
        f"If you intentionally introduced a new mixin, update MIXIN_ORDER.md "
        f"AND CANONICAL_MRO_TAIL in this test in the same PR."
    )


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
    cls = _import_class(spec)
    actual = _filtered_mro_names(cls)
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
