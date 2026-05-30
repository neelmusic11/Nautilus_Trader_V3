"""INT-014 + INT-016 regression — completes Wave 1 (P0).

INT-014: upnl PG-NOTIFY subscriber must self-detect 'connected but silent'
state and force-reconnect; UI receives subscriber_stale / subscriber_recovered
SSE events. Plus the INT-013B pool_alert / pool_recovered / pool_recreated
events get UI handlers (was deferred to INT-013F in the plan).

INT-016: silent refresh on 401. The browser holds an HttpOnly nautilus_refresh
cookie issued at login; apiFetch attempts POST /token/refresh once on 401,
replays the original request, only surfaces the relogin overlay if the replay
also 401s. Concurrent 401s share a single in-flight refresh promise.

Source-only tests; live verification is run separately against a healthy
manager.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MANAGER_PY  = REPO / "nui" / "manager" / "manager.py"
AUTH_PY     = REPO / "nui" / "manager" / "auth.py"
UPNL_PY     = REPO / "nui" / "manager" / "upnl_stream.py"
NT_DATA_JS  = REPO / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"


# ── INT-014 — upnl subscriber self-watchdog ────────────────────────────── #

def test_014_watchdog_function_exists():
    body = UPNL_PY.read_text()
    assert "def _upnl_subscriber_watchdog(" in body, (
        "INT-014 requires _upnl_subscriber_watchdog function in upnl_stream.py"
    )


def test_014_watchdog_threshold_120s():
    body = UPNL_PY.read_text()
    # Default threshold should be 120s (matching _UPNL_STALE_THRESHOLD_S used
    # by _probe_pg_upnl); allow a literal int or float.
    assert re.search(r"threshold_s:\s*float\s*=\s*120(\.0)?\b", body), (
        "watchdog default threshold must be 120s"
    )


def test_014_watchdog_broadcasts_sse_events():
    body = UPNL_PY.read_text()
    assert '"subscriber_stale"' in body, "must broadcast subscriber_stale SSE"
    assert '"subscriber_recovered"' in body, "must broadcast subscriber_recovered SSE"


def test_014_force_reconnect_event_shared():
    body = UPNL_PY.read_text()
    assert "_upnl_force_reconnect" in body, "shared Event between watchdog and subscriber"
    # Subscriber must check it inside the inner select() loop
    assert re.search(r"_upnl_force_reconnect\.is_set\(\)", body), (
        "subscriber must check the force-reconnect flag inside its select() loop"
    )


def test_014_manager_starts_watchdog_thread():
    body = MANAGER_PY.read_text()
    assert "_upnl_subscriber_watchdog" in body, (
        "manager.py must import + start the watchdog thread"
    )
    # Inside the upnl-stream-enabled branch
    assert re.search(r'name="upnl-watchdog"', body), (
        "watchdog thread must be named 'upnl-watchdog' for ps/ops visibility"
    )


def test_014_ui_handles_subscriber_events():
    body = NT_DATA_JS.read_text()
    assert 'addEventListener("subscriber_stale"' in body
    assert 'addEventListener("subscriber_recovered"' in body
    # Pushes to NTStore.alerts so the operator sees a banner
    assert re.search(r'subscriber_stale.*?NTStore\.alerts', body, re.S)


def test_014_ui_handles_pool_events_too():
    """INT-013F was folded into the same patch — pool watchdog SSE wired up."""
    body = NT_DATA_JS.read_text()
    assert 'addEventListener("pool_alert"' in body
    assert 'addEventListener("pool_recovered"' in body
    assert 'addEventListener("pool_recreated"' in body


# ── INT-016 — silent refresh on 401 ────────────────────────────────────── #

def test_016_refresh_cookie_constants_defined():
    body = AUTH_PY.read_text()
    assert "_REFRESH_COOKIE" in body, "auth.py must define _REFRESH_COOKIE"
    assert "_REFRESH_COOKIE_PATH" in body, "auth.py must define _REFRESH_COOKIE_PATH"
    # Path-scoped to /api/v1/token so the cookie is never sent except on
    # refresh (and login response).
    assert '"/api/v1/token"' in body, "_REFRESH_COOKIE_PATH must be /api/v1/token"


def test_016_login_sets_refresh_cookie():
    # Login handler was carved into nui/manager/routers/auth.py per A3.T1.1
    # (AUD-002, LD-5).  Source-grep updated to look in the new location.
    auth_router = REPO / "nui" / "manager" / "routers" / "auth.py"
    body = auth_router.read_text()
    # The login handler must set a cookie keyed _REFRESH_COOKIE with
    # httponly=True, samesite=strict, max_age=_REFRESH_TOKEN_TTL.
    # Find the login handler block and check inside.
    # Match the handler block from the @router.post line through to the next
    # @router. decorator (or end of file).  Body content lives between them.
    m = re.search(
        r'@router\.post\("/login"\)\s*\ndef login\b(.+?)(?=@router\.|\Z)',
        body,
        re.S,
    )
    assert m, "login handler not found in routers/auth.py"
    block = m.group(1)
    assert "_REFRESH_COOKIE" in block
    assert "_REFRESH_TOKEN_TTL" in block
    assert "httponly" in block
    assert "_REFRESH_COOKIE_PATH" in block


def test_016_refresh_endpoint_accepts_cookie():
    # Refresh handler was carved into nui/manager/routers/auth.py per A3.T1.1.
    auth_router = REPO / "nui" / "manager" / "routers" / "auth.py"
    body = auth_router.read_text()
    # The refresh handler must read the cookie via Cookie(default=None,
    # alias=_REFRESH_COOKIE), and accept it OR a Bearer header.
    m = re.search(
        r'@router\.post\("/refresh"\)\s*\ndef refresh_token\b(.+?)(?=@router\.|\Z)',
        body,
        re.S,
    )
    assert m, "refresh handler not found in routers/auth.py"
    block = m.group(1)
    assert "Cookie" in block
    assert "_REFRESH_COOKIE" in block
    # Must mint AND re-issue the access cookie + CSRF cookie
    assert "_SESSION_COOKIE" in block
    assert "_CSRF_COOKIE" in block


def test_016_apifetch_singleton_refresh():
    body = NT_DATA_JS.read_text()
    assert "_refreshTokenOnce" in body, "singleton refresh helper required"
    assert "_refreshInflight" in body, "in-flight promise singleton required"
    # Original 401 path must NOT immediately surface the overlay if refresh
    # has not been attempted yet (the new code gates on _isRefreshAttempt /
    # _isRetry flags).
    assert "_isRetry" in body, "retry guard required to avoid infinite loops"


def test_016_apifetch_replays_on_successful_refresh():
    body = NT_DATA_JS.read_text()
    # On 401 → call _refreshTokenOnce() → if true, recursively call apiFetch
    # with _isRetry=true.
    assert re.search(r"_refreshTokenOnce\(\)\.then", body)
    assert re.search(r"return apiFetch\(url, retryOpts\)", body)


def test_016_no_immediate_overlay_on_first_401():
    """The OLD code showed the overlay on every 401. After INT-016, only the
    REPLAY's 401 (or refresh failure) reaches that path."""
    body = NT_DATA_JS.read_text()
    # Find the apiFetch block.
    start = body.index("function apiFetch(")
    # Find the next top-level helper after apiFetch.
    end_match = re.search(r"\n\s+function _refreshTokenOnce\(\)", body[start:])
    assert end_match, "apiFetch end-marker not found"
    block = body[start: start + end_match.start()]
    # The first 401 branch must check _isRetry / _isRefreshAttempt before
    # calling showLoginOverlay.
    overlay_calls = [m.start() for m in re.finditer(r"showLoginOverlay\(", block)]
    # There must be at least one overlay call (the unrecoverable path), but
    # the first 401 branch must be guarded.
    assert overlay_calls, "showLoginOverlay must still be reachable for unrecoverable 401"
    # The text 'Session expired' must appear AFTER the refresh attempt path —
    # i.e. the first conditional on r.status===401 in the block must not be
    # an immediate overlay.
    first_401 = re.search(r"r\.status\s*===\s*401", block)
    assert first_401, "401 check must exist"
    # Within ~200 chars of the first 401 check, we should see _refreshTokenOnce
    snippet = block[first_401.start(): first_401.start() + 400]
    assert "_refreshTokenOnce" in snippet, (
        "first 401 check must attempt silent refresh before overlay"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
