"""INT-015 regression — fetchAllData() must:
  (1) use Promise.allSettled (not Promise.all) so a single rejected job
      cannot abort the cycle,
  (2) advance NTData.lastFetchTs in a .finally() block so React re-renders
      even when every endpoint fails,
  (3) protect every apiFetch with an AbortController-based timeout so a
      hung backend cannot stall the cycle indefinitely.

Failure mode being permanently eliminated: prior to INT-015,
`Promise.all(jobs).then(finalize)` short-circuited on the first rejection,
`lastFetchTs` stayed at 0, the App-level _tick state never bumped, and
every page rendered empty even when NTStore had data.

Source-only test (no running manager required).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
NT_DATA = REPO / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"


# -- helpers -------------------------------------------------------------- #

def _fetch_all_data_block(text: str) -> str:
    """Return the body of fetchAllData() — start to its closing function."""
    start = text.index("function fetchAllData()")
    # Find the next top-level function declaration as a rough end marker.
    # fetchAllData is followed by a comment then `function connectSSE()`.
    end_match = re.search(r"\n\s*//\s*─.*\n\s*var _sseSource = null;", text[start:])
    if not end_match:
        end_match = re.search(r"\n\s*function\s+connectSSE\(\)", text[start:])
    end = (start + end_match.start()) if end_match else (start + 30000)
    return text[start:end]


def _api_fetch_block(text: str) -> str:
    start = text.index("function apiFetch(")
    end_match = re.search(r"\n\s*//\s*─+.*Utility helpers", text[start:])
    end = (start + end_match.start()) if end_match else (start + 4000)
    return text[start:end]


# -- (1) Promise.allSettled in fetchAllData ------------------------------- #

def test_fetch_all_data_uses_allsettled_for_top_jobs():
    body = _fetch_all_data_block(NT_DATA.read_text())
    # Must call Promise.allSettled on the jobs array.
    assert re.search(r"Promise\.allSettled\(jobs\)", body), (
        "fetchAllData must use Promise.allSettled(jobs), not Promise.all(jobs)"
    )


def test_fetch_all_data_uses_allsettled_for_perstrat_jobs():
    body = _fetch_all_data_block(NT_DATA.read_text())
    assert re.search(r"Promise\.allSettled\(perStratJobs\)", body), (
        "fetchAllData must use Promise.allSettled(perStratJobs)"
    )


def test_fetch_all_data_no_promise_all_at_chain_boundaries():
    """Promise.all is fine for tightly-coupled paired calls (e.g. risk-status +
    rejections — both must succeed for the transform), but NOT at the outer
    boundaries that govern lastFetchTs advancement."""
    body = _fetch_all_data_block(NT_DATA.read_text())
    # The two chain-boundary calls must be allSettled.
    assert "Promise.all(jobs)" not in body, (
        "Promise.all(jobs) at the outer chain still present — must be allSettled"
    )
    assert "Promise.all(perStratJobs)" not in body, (
        "Promise.all(perStratJobs) at the inner chain still present — must be allSettled"
    )


# -- (2) lastFetchTs in a .finally() block -------------------------------- #

def test_lastfetchts_is_in_finally_block():
    body = _fetch_all_data_block(NT_DATA.read_text())
    # The advance line must appear inside a .finally(...) — find the .finally
    # call and check the line is present in its callback body.
    m = re.search(r"\.finally\(function\s*\(\)\s*\{([^}]*?lastFetchTs[^}]*)\}", body, re.DOTALL)
    assert m, (
        "NTData.lastFetchTs = Date.now() must live inside a .finally() block; "
        "if it stays in a .then() it does not run when the chain rejects."
    )
    finally_body = m.group(1)
    assert "Date.now()" in finally_body, "lastFetchTs must be set to Date.now() in finally"
    assert "_ntForceUpdate" in finally_body, (
        "finally must also call window._ntForceUpdate() so React re-renders "
        "even when every job rejected"
    )


def test_only_one_lastfetchts_assignment_in_fetchalldata():
    """Defensive — there must not be a leftover assignment in a .then block."""
    body = _fetch_all_data_block(NT_DATA.read_text())
    count = len(re.findall(r"NTData\.lastFetchTs\s*=\s*Date\.now\(\)", body))
    assert count == 1, (
        f"expected exactly one NTData.lastFetchTs = Date.now() inside fetchAllData "
        f"(in the .finally block); found {count}"
    )


# -- (3) AbortController timeout in apiFetch ------------------------------ #

def test_apifetch_uses_abortcontroller_with_timeout():
    body = _api_fetch_block(NT_DATA.read_text())
    assert "AbortController" in body, (
        "apiFetch must construct an AbortController so a hung backend cannot "
        "stall the cycle indefinitely"
    )
    assert "ctrl.abort" in body, "AbortController.abort() must be called via setTimeout"
    assert "setTimeout" in body, "timeout must be scheduled with setTimeout"
    # Default timeout must be present so callers don't need to opt in.
    assert re.search(r"timeoutMs\s*=.*25000", body), (
        "apiFetch should default to a 25 s per-call timeout (override via opts.timeout)"
    )


def test_apifetch_handles_abort_error_clearly():
    """An AbortError must be re-thrown with a recognizable message so caller
    .catch handlers log it as a timeout rather than a generic network error."""
    body = _api_fetch_block(NT_DATA.read_text())
    assert re.search(r'AbortError', body), "apiFetch must check for AbortError"
    assert re.search(r'timeout\s*"\s*\+\s*timeoutMs', body) or re.search(r'"timeout', body), (
        "AbortError must be re-thrown with a 'timeout' marker for log clarity"
    )


def test_apifetch_clears_timer_on_resolve_and_reject():
    """If the timer is not cleared on resolve, an aborted fetch could try to
    abort an already-completed request — harmless but noisy. Both paths must
    call _clearTimer."""
    body = _api_fetch_block(NT_DATA.read_text())
    # Two _clearTimer calls expected: one in .then(success), one in error handler.
    assert body.count("_clearTimer") >= 2, (
        "_clearTimer must be called in both fetch resolve AND fetch reject paths"
    )


# -- (4) compiled bundles unaffected (nt_data.js is served as-is) ------- #

def test_nt_data_js_served_unmodified():
    """nt_data.js is served raw (no Babel transform) — the source IS the
    bundle. The test confirms the file syntactically parses by checking the
    last line balances braces (rough check)."""
    text = NT_DATA.read_text()
    # Brace balance — a truncated file would have unbalanced braces.
    opens = text.count("{")
    closes = text.count("}")
    assert opens == closes, (
        f"brace mismatch in nt_data.js: {opens} '{{' vs {closes} '}}' "
        "— file likely truncated or malformed"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
