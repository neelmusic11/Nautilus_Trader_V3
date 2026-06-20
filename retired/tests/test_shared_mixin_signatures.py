"""A1.T6 / AUD-047 CI gate — shared-mixin signature snapshot.

The 4 shared mixins (`sl_gate_mixin`, `position_metadata_mixin`,
`order_lifecycle_mixin`, `daily_pnl_kill_mixin`) are consumed by every
production strategy via the canonical MRO chain enforced by
`test_mixin_mro_canonical.py`. Strategies call mixin methods by name,
relying on the implicit contract that **method names and signatures
remain stable** across releases.

Per the audit (AUD-047 VERIFIED HIGH):
> "no test enforces it" — the contract for `_sl_on_btc_bar(self, high, low)`
> currently lives only in prose at STRATEGY_ARCHITECTURE.md:1221.
> FM-11's 18h S3 outage was caused exactly by an undetected signature
> drift in this method.

This test snapshots every public method on every shared mixin class and
fails CI on drift. If a method is renamed, removed, or has its
parameters changed, the test surfaces the diff and the developer must
either:

  (a) Revert the change (most often the right answer).
  (b) Regenerate the snapshot via:
        UPDATE_MIXIN_SIGNATURE_SNAPSHOT=1 python3 -m pytest \\
            tests/test_shared_mixin_signatures.py
      …in the same PR that updated the call sites, with the PR
      description acknowledging the breaking change.

The accompanying pre-commit hook (`.pre-commit-config.yaml`) runs this
test on every commit that touches `strategies/shared/*_mixin.py`, so
the snapshot stays load-bearing rather than rotting silently.

Citation:
- `AUDIT_NT-V3_2026_05_20_VERIFIED.md:421-423` (AUD-047 VERIFIED HIGH)
- `02_failure_modes_history.md` L287 (FM-11 S3 outage write-time class)
- Canonical plan §4.2.3 (A1.T6, LD-18 (d))
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

# The snapshot-building + diffing logic + the shared-mixin class set are the
# single source of truth in nui/sdk/strategy_checks.py (B.1.T2.b), shared with
# `ntv3 strategy validate`. This gate keeps the snapshot file I/O + the
# explicit bootstrap / UPDATE_MIXIN_SIGNATURE_SNAPSHOT regeneration path.
from nui.sdk.strategy_checks import (
    SHARED_MIXIN_CLASSES,
    build_mixin_snapshot,
    diff_mixin_snapshots,
)

NS_REPO = Path("/home/neelesh/Nautilus_Strategies")

SNAPSHOT_PATH = Path(__file__).resolve().parent / "snapshots" / "mixin_signatures.json"


def _load_snapshot() -> dict[str, dict[str, str]]:
    if not SNAPSHOT_PATH.exists():
        return {}
    with SNAPSHOT_PATH.open() as f:
        return json.load(f)


def _save_snapshot(snap: dict[str, dict[str, str]]) -> None:
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with SNAPSHOT_PATH.open("w") as f:
        json.dump(snap, f, indent=2, sort_keys=True)
        f.write("\n")  # trailing newline so file is POSIX-clean


def test_shared_mixin_signatures_match_snapshot() -> None:
    """Snapshot-compare every contract method on every shared mixin.

    If `UPDATE_MIXIN_SIGNATURE_SNAPSHOT=1` is set, regenerate the
    snapshot and pass. This is the explicit bump path — the developer
    must opt in via env var, so an accidental signature change still
    fails CI.
    """
    current = build_mixin_snapshot(NS_REPO)

    if os.environ.get("UPDATE_MIXIN_SIGNATURE_SNAPSHOT"):
        _save_snapshot(current)
        pytest.skip(
            "Snapshot regenerated. Re-run without "
            "UPDATE_MIXIN_SIGNATURE_SNAPSHOT to verify."
        )

    snapshot = _load_snapshot()
    if not snapshot:
        # Bootstrap path: first-run, no snapshot. Write it and pass with
        # a clear note. Once committed, subsequent runs compare against
        # it.
        _save_snapshot(current)
        pytest.skip(
            "Bootstrap: no prior snapshot. Wrote "
            f"{SNAPSHOT_PATH.relative_to(Path('/home/neelesh/NT-V3'))}. "
            "Commit it; subsequent runs will diff against it."
        )

    # Build human-readable diff if drift exists.
    diff_lines = diff_mixin_snapshots(current, snapshot)

    assert not diff_lines, (
        "Shared-mixin signature drift detected. Strategies call these "
        "methods by name; renaming or changing their signature is a "
        "breaking change.\n\n"
        + "\n".join(diff_lines)
        + "\n\nIf the change is intentional, regenerate the snapshot in "
        "the same PR that updates the call sites:\n"
        "  UPDATE_MIXIN_SIGNATURE_SNAPSHOT=1 python3 -m pytest "
        "tests/test_shared_mixin_signatures.py\n"
        "Otherwise, revert the change.\n"
    )


def test_snapshot_file_is_committed() -> None:
    """The snapshot file MUST exist on disk in committed form — it is
    the ground truth the CI gate compares against. If it's missing,
    bootstrap it explicitly via the test above (which writes it on
    first run) and commit the result.
    """
    assert SNAPSHOT_PATH.exists(), (
        f"Snapshot file missing: {SNAPSHOT_PATH}. Run the snapshot test "
        f"once to bootstrap, then commit the generated JSON."
    )


def test_all_four_canonical_mixins_in_snapshot_set() -> None:
    """Sanity: the snapshot covers all 4 shared mixins. If a 5th mixin
    is added, update `SHARED_MIXIN_CLASSES` AND `CANONICAL_MRO_TAIL` in
    `nui/sdk/strategy_checks.py` AND `MIXIN_ORDER.md` in the same PR.
    """
    assert len(SHARED_MIXIN_CLASSES) == 4, (
        f"Expected 4 shared mixin classes; have {len(SHARED_MIXIN_CLASSES)}"
    )
