"""Vendored copy of the canonical command-normalization helpers (Phase 15 M-CL1c).

The telegram-relay runs in its OWN build context (`./ops/telegram-relay`) with no
`nui/` mount, so it cannot import `nui.manager.commands`. This module mirrors the
canonical normalize/idempotency logic so telegram-issued commands land in
`nui_commands` with the SAME canonical verb + idempotency_key the manager ingress
produces (kills the FORCE_EXIT/force_exit case mismatch and the missing-idempotency
gap on the relay path).

SINGLE SOURCE OF TRUTH: `nui/manager/commands.py`. The drift gate
`tests/test_command_norm_vendor_sync.py` fails if `_CANONICAL_ALIASES` here ever
diverges from the canonical map. Update BOTH together (CLAUDE.md §5.10).

stdlib-only (hashlib, json) so it carries no deps into the relay image.
"""
from __future__ import annotations

import hashlib
import json

# alias (any case) → canonical lowercase verb.  MUST match
# nui/manager/commands.py::_CANONICAL_ALIASES exactly (drift-gated).
_CANONICAL_ALIASES = {
    "FORCE_EXIT": "force_exit", "CLOSE_ALL": "force_exit", "CLOSE_POSITION": "force_exit",
    "PAUSE_ENTRIES": "pause", "RESUME_ENTRIES": "resume",
    "RESET_CIRCUIT_BREAKER": "reset_halt", "SET_RISK_STATE": "set_risk_state",
    "RELOAD_CONFIG": "reload_config", "SET_PARAM": "set_param",
    "BLACKLIST": "blacklist", "BLACKLIST_DELETE": "blacklist_delete",
    "CANCEL_OPEN_ORDER": "cancel_order", "TRIGGER_CALIBRATION": "trigger_calibration",
}


def normalize_command(command: str) -> str:
    """Map any producer's verb (any case / alias) to the canonical lowercase verb."""
    raw = str(command or "").strip()
    return _CANONICAL_ALIASES.get(raw.upper(), raw.lower())


def compute_idempotency_key(sid: str, canonical: str, payload: dict, ts: float, window_s: int = 5) -> str:
    """Stable dedupe key: same strategy+canonical-command+payload within a 5s window.
    MUST match nui/manager/commands.py::compute_idempotency_key byte-for-byte."""
    blob = json.dumps(payload or {}, sort_keys=True, separators=(",", ":"))
    bucket = int(ts // window_s)
    return hashlib.sha256(f"{sid}|{canonical}|{blob}|{bucket}".encode()).hexdigest()
