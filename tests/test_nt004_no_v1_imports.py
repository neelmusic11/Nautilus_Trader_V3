"""BP-004 / LD-B+3 — NT004 v1-mixin-import CI gate.

Companion to ``tools/ruff_rules/nt004_no_v1_imports.py``. Asserts that no NEW
code imports the 4 deprecated v1 strategy mixins
(``sl_gate_mixin`` / ``position_metadata_mixin`` / ``order_lifecycle_mixin`` /
``daily_pnl_kill_mixin``). The migrated fleet uses ``strategies.shared.services``
+ the forwarder mixins; the v1 modules survive only to back the frozen v1 parity
oracles + a handful of grandfathered (shelved / not-yet-migrated) strategies,
which are exempted by ``*_v1_frozen.py`` path-allowlist or per-site
``# OK: nt004-v1-import:<reason>`` markers.

Scope
-----

  * Scans the NT-V3 tree (REPO_ROOT).
  * Scans the sibling Nautilus_Strategies ``strategies/`` tree where the live
    strategy code lives -- located via ``NT_V3_NS_STRATEGIES_DIR`` (the same env
    the migration-parity tests use), falling back to the default host path.
    Loud-skips ONLY when that tree cannot be found (matching the
    command_projection cross-repo tests); the always-on positive control below
    keeps the gate from silently passing in that case.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools" / "ruff_rules"))
import nt004_no_v1_imports as _nt004  # type: ignore  # noqa: E402

_EXCLUDE = _nt004._DEFAULT_EXCLUDE_DIRS


def _ns_strategies_dir() -> Path | None:
    env = os.environ.get("NT_V3_NS_STRATEGIES_DIR")
    candidates = []
    if env:
        candidates.append(Path(env))
    # Sibling-checkout relative fallback, then the canonical host path.
    candidates.append(REPO_ROOT.parent / "Nautilus_Strategies" / "strategies")
    candidates.append(Path("/home/neelesh/Nautilus_Strategies/strategies"))
    for c in candidates:
        if c.is_dir():
            return c
    return None


def test_nt004_no_new_v1_imports_in_ntv3():
    """No new v1-mixin import anywhere in the NT-V3 tree."""
    offenders = _nt004.find_offenders(REPO_ROOT, _EXCLUDE)
    if offenders:
        pytest.fail(
            f"\n\nNT004 gate found {len(offenders)} new v1-mixin import(s) in "
            f"NT-V3:\n  " + "\n  ".join(offenders)
            + "\n\nUse strategies.shared.services.* + the forwarder mixins, or "
            "tag a grandfathered site with `# OK: nt004-v1-import:<reason>`."
        )


def test_nt004_no_new_v1_imports_in_ns_strategies():
    """No new v1-mixin import anywhere in the live Nautilus_Strategies tree."""
    ns_dir = _ns_strategies_dir()
    if ns_dir is None:
        pytest.skip(
            "Nautilus_Strategies/strategies not found (set NT_V3_NS_STRATEGIES_DIR "
            "or mount the sibling repo). NT-V3-tree scan + positive control still run."
        )
    offenders = _nt004.find_offenders(ns_dir, _EXCLUDE)
    if offenders:
        pytest.fail(
            f"\n\nNT004 gate found {len(offenders)} new v1-mixin import(s) in "
            f"{ns_dir}:\n  " + "\n  ".join(offenders)
            + "\n\nUse strategies.shared.services.* + the forwarder mixins, or "
            "tag a grandfathered site with `# OK: nt004-v1-import:<reason>`."
        )


def test_nt004_has_teeth(tmp_path):
    """Positive control: the checker MUST flag a genuine new v1 import and MUST
    NOT flag the non-deprecated replacements / exempt sites. Guards against an
    over-broad allowlist that would silently pass everything."""
    (tmp_path / "new_strategy.py").write_text(
        "from strategies.shared.sl_gate_mixin import SLGateMixin\n"
        "import shared.daily_pnl_kill_mixin as dk\n"
        "from strategies.shared.entry_metadata import BaseEntryMetadata\n"
        "from strategies.shared.services.sl_gate_service import SLGateService\n",
        encoding="utf-8",
    )
    (tmp_path / "grandfathered.py").write_text(
        "from strategies.shared.sl_gate_mixin import SLGateMixin  "
        "# OK: nt004-v1-import:shelved\n",
        encoding="utf-8",
    )
    # Tightened (BP-004 R1/F7): filename-based exemptions were removed. A file
    # named *_v1_frozen.py or test_*.py OUTSIDE a tests/ dir is NO LONGER exempt
    # — it must be flagged, so a new offender can't dodge the gate by naming.
    (tmp_path / "evil_v1_frozen.py").write_text(
        "from strategies.shared.position_metadata_mixin import PositionMetadataMixin\n",
        encoding="utf-8",
    )
    (tmp_path / "test_evil.py").write_text(
        "from strategies.shared.order_lifecycle_mixin import OrderLifecycleMixin\n",
        encoding="utf-8",
    )
    # A genuine test fixture UNDER a tests/ dir IS exempt (scoped exemption).
    tdir = tmp_path / "tests"
    tdir.mkdir()
    (tdir / "test_fixture.py").write_text(
        "from strategies.shared.sl_gate_mixin import SLGateMixin\n",
        encoding="utf-8",
    )

    offenders = _nt004.find_offenders(tmp_path, _EXCLUDE)

    # new_strategy.py's 2 real imports + the two filename-dodge files = 4 flagged.
    assert len(offenders) == 4, offenders
    assert any("new_strategy.py:1" in o and "sl_gate_mixin" in o for o in offenders)
    assert any("new_strategy.py:2" in o and "daily_pnl_kill_mixin" in o for o in offenders)
    # Filename dodges are NOW flagged (the F7 tightening).
    assert any("evil_v1_frozen.py" in o for o in offenders)
    assert any("test_evil.py" in o for o in offenders)
    # The non-deprecated replacements are NOT flagged.
    assert not any("entry_metadata" in o for o in offenders)
    assert not any("sl_gate_service" in o for o in offenders)
    # Exempt sites are NOT flagged: the # OK marker + a fixture under tests/.
    assert not any("grandfathered.py" in o for o in offenders)
    assert not any("tests/test_fixture.py" in o or "tests\\test_fixture.py" in o
                   for o in offenders)
