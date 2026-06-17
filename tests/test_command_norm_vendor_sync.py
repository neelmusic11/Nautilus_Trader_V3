"""Drift gate (Phase 15 M-CL1c): the telegram-relay's vendored command_norm.py
MUST stay byte-equivalent (in behavior) to the canonical normalization in
nui/manager/commands.py. The relay runs in its own build context with no nui/
mount, so the logic is duplicated; this gate enforces single-source-of-truth via
a test instead of a shared import (CLAUDE.md §5.10).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from nui.manager import commands as canonical

_VENDOR = Path(__file__).resolve().parents[1] / "ops" / "telegram-relay" / "command_norm.py"


def _load_vendor():
    spec = importlib.util.spec_from_file_location("tg_command_norm", _VENDOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_alias_map_matches_canonical():
    vendor = _load_vendor()
    assert vendor._CANONICAL_ALIASES == canonical._CANONICAL_ALIASES, (
        "telegram-relay command_norm._CANONICAL_ALIASES drifted from "
        "nui/manager/commands.py — update BOTH together"
    )


def test_normalize_command_matches_canonical():
    vendor = _load_vendor()
    for v in ["FORCE_EXIT", "force_exit", "CLOSE_ALL", "PAUSE_ENTRIES", "pause",
              "RESUME_ENTRIES", "stop", "SET_PARAM", "CANCEL_OPEN_ORDER", "reduce_position",
              "RESET_CIRCUIT_BREAKER", "weird_unknown_VERB"]:
        assert vendor.normalize_command(v) == canonical.normalize_command(v), v


def test_idempotency_key_matches_canonical():
    vendor = _load_vendor()
    cases = [
        ("S1", "force_exit", {"tradeid": "all"}, 1000.0),
        ("S2", "pause", {}, 1234.5),
        ("S3", "reduce_position", {"trade_id": 7, "reduce_pct": 50}, 9999.9),
    ]
    for sid, canon, payload, ts in cases:
        assert (vendor.compute_idempotency_key(sid, canon, payload, ts)
                == canonical.compute_idempotency_key(sid, canon, payload, ts)), (sid, canon)
