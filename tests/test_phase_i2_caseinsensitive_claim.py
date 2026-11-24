"""Phase I (I-2) — SDK daemon must EXCLUDE force_exit/recon_adopt case-insensitively.

The bridge is the sole force_exit claimer; the SDK daemon excludes it. If the
exclusion were case-sensitive, an un-normalized 'FORCE_EXIT' row would be claimed
by the SDK daemon and rejected with "no handler registered" (the 2026-06-21
fleet-wide Halt+Flat failure). This guards the exclusion against regression.
"""
from __future__ import annotations

import os

_CLIENT = os.path.join(os.path.dirname(__file__), "..", "nui", "sdk", "client.py")


def _src() -> str:
    with open(_CLIENT, "r", encoding="utf-8") as fh:
        return fh.read()


def test_sdk_daemon_exclusion_is_case_insensitive():
    src = _src()
    assert "lower(command) NOT IN ('recon_adopt', 'force_exit', 'rebind_position_identity')" in src, \
        "SDK daemon claim must exclude force_exit/recon_adopt case-insensitively (I-2)"
    # Pre-fix case-sensitive form must be gone.
    assert "AND command NOT IN ('recon_adopt', 'force_exit', 'rebind_position_identity')" not in src


def test_inflight_dedup_is_case_insensitive():
    # I-2 R1/H1: the in-flight force_exit dedup must match case-insensitively, else
    # two close clicks straddling the window (one un-normalized) don't dedup →
    # double-close on the reduce_only=False path.
    src = _src()
    assert "lower(command)='force_exit'" in src
    assert "WHERE command='force_exit' AND id <" not in src
