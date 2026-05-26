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

import importlib
import inspect
import json
import os
import sys
from pathlib import Path

import pytest

NS_REPO = Path("/home/neelesh/Nautilus_Strategies")
if str(NS_REPO) not in sys.path:
    sys.path.insert(0, str(NS_REPO))

SNAPSHOT_PATH = Path(__file__).resolve().parent / "snapshots" / "mixin_signatures.json"

# Each entry: <module path>:<class name>. The class is the mixin itself,
# defined in that module. Public methods only (no leading underscore? —
# see note below: SL-prefixed `_sl_*` methods are part of the public
# contract by convention, so the underscore filter is bypassed).
SHARED_MIXIN_CLASSES: list[str] = [
    "strategies.shared.sl_gate_mixin:SLGateMixin",
    "strategies.shared.position_metadata_mixin:PositionMetadataMixin",
    "strategies.shared.order_lifecycle_mixin:OrderLifecycleMixin",
    "strategies.shared.daily_pnl_kill_mixin:DailyPnLKillMixin",
]


def _import_class(spec: str) -> type:
    module_path, _, class_name = spec.partition(":")
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def _is_contract_method(name: str) -> bool:
    """Filter to the contract surface.

    The shared mixins use the `_sl_*` and `_pnl_*` prefixes for their
    public-by-convention API (strategies call them by name) and the
    plain prefix for genuinely internal helpers. Dunders are excluded.

    Specifically: include `_sl_*`, `_pnl_*`, `attach_*`, `detach_*`,
    `register_*`, and any method without a leading underscore. Exclude
    `__*` (dunders) and `_<single>*` private one-underscore-only names
    that don't match a documented prefix.
    """
    if name.startswith("__") and name.endswith("__"):
        return False
    if not name.startswith("_"):
        return True
    # Allow documented prefixes — these are part of the cross-mixin
    # contract that strategies depend on.
    for prefix in ("_sl_", "_pnl_", "_olm_", "_pmm_", "_daily_pnl_kill_"):
        if name.startswith(prefix):
            return True
    return False


def _signature_str(method: object) -> str:
    """Return a stable string representation of a method signature.

    `inspect.signature(method)` returns a Signature object whose `str()`
    is sufficient for our purpose (`(self, high: float, low: float) -> None`
    style). We capture both names and annotations.
    """
    try:
        sig = inspect.signature(method)  # type: ignore[arg-type]
    except (ValueError, TypeError) as e:
        # Some C-extension methods (rare in pure-Python mixins) lack a
        # signature; record the failure rather than masking it.
        return f"<unintrospectable: {type(e).__name__}: {e}>"
    return str(sig)


def _build_current_snapshot() -> dict[str, dict[str, str]]:
    """Walk every shared mixin class and build the current snapshot.

    Output shape:
      {
        "strategies.shared.sl_gate_mixin:SLGateMixin": {
          "_sl_on_btc_bar": "(self, high: float, low: float) -> None",
          ...
        },
        ...
      }
    """
    out: dict[str, dict[str, str]] = {}
    for spec in SHARED_MIXIN_CLASSES:
        cls = _import_class(spec)
        # Only methods defined on the mixin itself (not inherited).
        members: dict[str, str] = {}
        for name in sorted(vars(cls)):
            if not _is_contract_method(name):
                continue
            attr = getattr(cls, name)
            if not callable(attr):
                continue
            members[name] = _signature_str(attr)
        out[spec] = members
    return out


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
    current = _build_current_snapshot()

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
    diff_lines: list[str] = []
    all_keys = set(current) | set(snapshot)
    for cls_spec in sorted(all_keys):
        cur_methods = current.get(cls_spec, {})
        snap_methods = snapshot.get(cls_spec, {})
        method_keys = set(cur_methods) | set(snap_methods)
        for m in sorted(method_keys):
            cur_sig = cur_methods.get(m)
            snap_sig = snap_methods.get(m)
            if cur_sig == snap_sig:
                continue
            if snap_sig is None:
                diff_lines.append(f"  ADDED    {cls_spec}::{m}{cur_sig}")
            elif cur_sig is None:
                diff_lines.append(f"  REMOVED  {cls_spec}::{m}{snap_sig}")
            else:
                diff_lines.append(
                    f"  CHANGED  {cls_spec}::{m}\n"
                    f"    snapshot: {snap_sig}\n"
                    f"    current : {cur_sig}"
                )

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
    is added, update `SHARED_MIXIN_CLASSES` AND `MIXIN_ORDER.md` AND
    `CANONICAL_MRO_TAIL` in `test_mixin_mro_canonical.py` in the same PR.
    """
    assert len(SHARED_MIXIN_CLASSES) == 4, (
        f"Expected 4 shared mixin classes; have {len(SHARED_MIXIN_CLASSES)}"
    )
