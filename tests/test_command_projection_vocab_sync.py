"""Drift gate (Phase 15 M-CL2, audit Design-C1): the command-lifecycle vocabulary
now lives in THREE places that must stay consistent:

  1. the AUTHORITATIVE database CHECK  — postgres/init/48_nui_commands_lifecycle.sql
     (`chk_nui_commands_lifecycle_valid`)
  2. the manager-side set              — nui/manager/commands.py::TERMINAL_LIFECYCLE_STATES
  3. the strategy-side projection      — Nautilus_Strategies/.../command_projection.py
     (`_RANK` / `_TERMINAL` / `_STATUS_MIRROR`)

The projection writes lifecycle_state values via UPDATE against the CHECK'd column;
if it ever emits a state the CHECK rejects, the UPDATE throws and (because the
projection swallows errors) the command SILENTLY never advances — the exact
silent-no-op class Phase 15 exists to kill. M-CL1 added the same kind of gate for
the telegram vendored normalizer (test_command_norm_vendor_sync.py); this is its
projection counterpart.

Require the verified strategy checkout in CI, or its local sibling for development.
"""
from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path

from nui.manager import commands as manager

_INIT48 = Path(__file__).resolve().parents[1] / "postgres" / "init" / "48_nui_commands_lifecycle.sql"
_STRATEGIES = Path(os.environ.get(
    "NT_V3_NS_STRATEGIES_DIR",
    Path(__file__).resolve().parents[2] / "Nautilus_Strategies" / "strategies",
))
assert _STRATEGIES.is_absolute()
_NS_MODULE = _STRATEGIES / "shared" / "command_projection.py"
# the 4-state coarse mirror (postgres/init/36 chk_nui_commands_status_valid)
_VALID_STATUS = {"pending", "processing", "done", "failed"}


def _check_vocabulary() -> set:
    """Parse the lifecycle states allowed by the init-48 CHECK constraint."""
    txt = _INIT48.read_text()
    # grab the IN (...) list inside chk_nui_commands_lifecycle_valid
    m = re.search(r"lifecycle_state\s+IS\s+NULL\s+OR\s+lifecycle_state\s+IN\s*\((.*?)\)",
                  txt, re.IGNORECASE | re.DOTALL)
    assert m, "could not locate the lifecycle CHECK vocabulary in init 48"
    return set(re.findall(r"'([a-z_]+)'", m.group(1)))


def _load_projection():
    assert _NS_MODULE.is_file(), _NS_MODULE
    spec = importlib.util.spec_from_file_location("ns_command_projection_vocab", _NS_MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_projection_states_are_all_valid_check_states():
    """Every lifecycle_state the projection can read/write MUST be in the DB CHECK,
    else the UPDATE throws and the command silently stalls."""
    check = _check_vocabulary()
    proj = _load_projection()
    proj_states = set(proj._RANK) | set(proj._TERMINAL) | set(proj._STATUS_MIRROR)
    missing = proj_states - check
    assert not missing, (
        f"projection lifecycle states not permitted by init-48 CHECK: {sorted(missing)} "
        f"— add them to chk_nui_commands_lifecycle_valid or remove from the projection"
    )


def test_status_mirror_values_are_valid_coarse_statuses():
    proj = _load_projection()
    vals = set(proj._STATUS_MIRROR.values())
    bad = vals - _VALID_STATUS
    assert not bad, f"_STATUS_MIRROR maps to non-existent coarse status(es): {sorted(bad)}"


def test_manager_terminal_set_subset_of_projection_terminal():
    """The manager's terminal set must be recognised as terminal by the projection
    (so the projection never advances a command the manager considers finished)."""
    proj = _load_projection()
    missing = set(manager.TERMINAL_LIFECYCLE_STATES) - set(proj._TERMINAL)
    assert not missing, (
        f"manager TERMINAL_LIFECYCLE_STATES not in projection._TERMINAL: {sorted(missing)} "
        f"— the two repos disagree on what 'terminal' means"
    )


def test_soft_terminals_are_terminal():
    proj = _load_projection()
    assert proj._SOFT_TERMINAL <= proj._TERMINAL, "soft terminals must be a subset of terminals"
