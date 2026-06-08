"""A1.T7 / AUD-035 follow-on CI gate — `forbid_unknown_fields` coverage.

This is gate (a) of the 4 mandatory LD-18 Phase A.1 CI gates. It asserts
that every Config subclass shipping a strategy or shared component
declares `forbid_unknown_fields=True` (alongside `frozen=True`), so that
a typo or stale key in a strategy YAML fails strategy boot loudly with
the offending key named — replacing the prior silent-drop behaviour.

This is the **NT-V3 CI mirror** of the existing NS-side test at
`Nautilus_Strategies/tests/test_forbid_unknown_fields_coverage.py`,
which was shipped as part of W1.T1 (NS commit `42eb132`). Both tests
exist intentionally:

  - NS-side: runs in the strategies repo's own CI, catching drift at
    the moment a Config is edited.
  - NT-V3-side (this file): runs in NT-V3 CI as one of the 4 LD-18
    gates; provides cross-repo enforcement so a forgetful Config edit
    in NS is caught even if NS CI is bypassed.

The companion behaviour-level gate is the NS-side
`tests/test_yaml_typo_loud_fail.py` (also from W1.T1), which exercises
the dynamic msgspec decode path — together they form gate (a) per
LD-18: "forbid_unknown_fields coverage".

Citation:
- `AUDIT_NT-V3_2026_05_20_VERIFIED.md:365-370` (AUD-035 VERIFIED CRITICAL)
- Canonical plan §4.2.4 (A1.T7, LD-18 (a))
- Originating W1.T1 commit: NS `42eb132`
- Fleet-remediation commit (declares 3 runtime-injected `nui_*` fields
  on every Config so this gate's invariant + run.py:660-672 are
  compatible): NS `a5518bf`.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# The check logic is the single source of truth in nui/sdk/strategy_checks.py
# (B.1.T2.b), shared with `ntv3 strategy validate`. This gate keeps the fleet
# inventory (COVERAGE_TARGETS) + the file-anchored class loading.
from nui.sdk.strategy_checks import check_forbid_unknown_fields

NS_REPO = Path("/home/neelesh/Nautilus_Strategies")
if str(NS_REPO) not in sys.path:
    sys.path.insert(0, str(NS_REPO))

# Reuse the validate_yamls helper (W1.T1) — finds the .py file alongside
# the YAML and imports the class via a synthetic module path.
from strategies.shared.validate_yamls import import_from_file  # type: ignore  # noqa: E402

# (module relative path under NS_REPO, class name).
# 10 strategy Configs + 1 dormant S11 Futures variant + 1 shared
# NUIBridgeConfig + 1 demo template Config = 13 total. Matches NS-side test
# exactly.
COVERAGE_TARGETS: list[tuple[str, str]] = [
    ("strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py",
     "VisionDonchianV1C_NTConfig"),
    ("strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1_2_NT.py",
     "VisionDonchianV1_2_NTConfig"),
    ("strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py",
     "ZvwapStrategyConfig"),
    ("strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py",
     "MacheteV8bConfig"),
    ("strategies/S4/S4_RalliV1_Binance/core/config.py",
     "RalliV1_NTConfig"),
    ("strategies/S5/S5_ElliotV5HO_30m_Binance/core/config.py",
     "ElliotV5HO_30m_NTConfig"),
    ("strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py",
     "AdaptiveTrendV11_NTConfig"),
    ("strategies/S7/S7_VisionDonchianChand_Binance/VisionDonchianChand_NT.py",
     "VisionDonchianV1_2_Chand_NTConfig"),
    ("strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py",
     "ElliotV5HOConfig"),
    ("strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py",
     "Newstrategy4dcaCTL_NTConfig"),
    ("strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT_Futures.py",
     "Newstrategy4dcaCTL_NTFuturesConfig"),
    ("strategies/shared/nui_bridge_actor.py",
     "NUIBridgeConfig"),
    # The demo template Config — the seed `ntv3 strategy new` copies. It must
    # ship the flag so every fresh scaffold starts compliant (closes the
    # 2026-06-08 gap: it previously shipped forbid_unknown_fields=False).
    ("strategies/demo_strategy/DemoStrategy_NT.py",
     "DemoStrategyConfig"),
]


@pytest.mark.parametrize(
    "mod_rel,class_name",
    COVERAGE_TARGETS,
    ids=[c for _, c in COVERAGE_TARGETS],
)
def test_config_class_sets_forbid_unknown_fields(mod_rel: str, class_name: str) -> None:
    """Every shipping Config MUST declare `forbid_unknown_fields=True`.

    The check is structural (reads `cls.__struct_config__`) so it catches
    the regression at class-definition time — no need to construct a
    YAML or trigger a decode path.
    """
    cls = import_from_file(NS_REPO / mod_rel, class_name, NS_REPO)
    result = check_forbid_unknown_fields(cls)
    assert result.passed, (
        f"{class_name}: {result.summary}\n" + "\n".join(result.details)
    )


def test_coverage_target_count_matches_fleet_inventory() -> None:
    """Sanity: 10 live strategies + 1 dormant S11 Futures + 1 shared
    NUIBridgeConfig + 1 demo template = 13. If a new Config is added (a new
    strategy, or a new shared component), this test prompts the developer to
    add it to COVERAGE_TARGETS in the same PR.
    """
    assert len(COVERAGE_TARGETS) == 13, (
        f"Expected 13 coverage targets; have {len(COVERAGE_TARGETS)}. "
        f"If a new Config was added, append it to COVERAGE_TARGETS in this "
        f"file AND in the NS-side mirror at "
        f"Nautilus_Strategies/tests/test_forbid_unknown_fields_coverage.py."
    )
