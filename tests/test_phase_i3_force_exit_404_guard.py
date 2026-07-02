"""Phase I (I-3) — C1 guard: pin BOTH sides of the force_exit 404 contract.

The force_exit `.catch` (nt_data.js) shows a NEUTRAL "verify in Positions" toast
ONLY for the endpoint's exact per-position 404 detail — any other error re-throws.
This is load-bearing safety logic: if the regex were broadened or the backend
string reworded, a force_exit that FAILED to target a still-open position could
be silently shown as a non-error (the C1 hazard). This test pins both sides so a
future reword on EITHER side fails CI.
"""
from __future__ import annotations

import os
import re

_HERE = os.path.dirname(__file__)
_REPO = os.path.abspath(os.path.join(_HERE, ".."))
_TRADES = os.path.join(_REPO, "nui", "manager", "routers", "trades.py")
_NT_DATA = os.path.join(_REPO, "nui", "manager", "static", "v3", "data", "nt_data.js")

# The exact per-position 404 detail the endpoint returns (trades.py force_exit).
_BACKEND_404_DETAIL = "could not be found — refresh the page and retry"
# The frontend narrowed matcher (must stay exclusive to the per-position 404).
_FRONTEND_REGEX = r"/could not be found.*refresh the page and retry/i"


def _read(p: str) -> str:
    with open(p, "r", encoding="utf-8") as fh:
        return fh.read()


def test_backend_per_position_404_string_unchanged():
    assert _BACKEND_404_DETAIL in _read(_TRADES), (
        "trades.py per-position force_exit 404 detail changed — update the "
        "nt_data.js force_exit .catch regex IN THE SAME COMMIT or C1 re-opens "
        "(a failed targeting would be shown as a non-error)."
    )


def test_frontend_regex_present_and_narrow():
    src = _read(_NT_DATA)
    assert _FRONTEND_REGEX in src, "force_exit .catch must keep the narrowed 404 regex (I-3 C1)"
    # The broad pre-fix tokens must be gone (they swallowed unrelated errors).
    assert "no open position|already flat" not in src
    assert "HTTP 404|\\b404\\b" not in src


def test_regex_matches_only_the_per_position_404():
    rx = re.compile(r"could not be found.*refresh the page and retry", re.IGNORECASE)
    assert rx.search(
        "That position could not be found — refresh the page and retry, or close it on the exchange."
    )
    for other in [
        "Strategy not found",
        "Trade not found or not open",
        "Per-position force_exit rejected: trade row is unmanaged",
        "Per-position force_exit requires symbol (or a resolvable integer tradeid).",
        "Session expired",
        "HTTP 500 Internal Server Error",
    ]:
        assert not rx.search(other), f"regex must NOT match: {other!r}"
