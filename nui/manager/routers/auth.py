"""Auth endpoints — first router in the A3.T1 (AUD-002, LD-5) carve.

Three endpoints, all under ``/api/v1/token``:

  - POST /login    — verify password, mint access+refresh+csrf, set cookies
  - POST /refresh  — silent refresh, rotate refresh JTI (INT-016A)
  - POST /logout   — revoke both JTIs in Redis, clear all cookies

Imports
-------

Module load only imports stdlib + fastapi + ``nui.manager.auth``.  The
latter has no dependency on ``nui.manager.manager`` so this module is
importable in any order — no circular dependency.

Everything from ``nui.manager.manager`` (``log``, ``_require_authed``,
``_write_audit_log_standalone``, ``_REVOKE_PREFIX``, ``_redis_revoke``)
is accessed lazily — either via ``_mgr.X`` inside handler bodies (live
attribute lookup at request time, picks up lifespan-assigned values)
or via the wrapper ``_require_authed_local`` below that has the correct
``Depends`` signature for FastAPI introspection and delegates to the
manager-side implementation at request time.

This means manager.py can be loading or fully loaded when this module is
imported — both orderings work.  ``app.include_router(_auth_router)``
in manager.py is at the bottom of the file, so by the time these
handlers run their bodies, manager.py is fully loaded and ``_mgr.X``
lookups succeed.
"""
from __future__ import annotations

import hmac
import secrets
import time
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager.auth import (
    UI_PASS,
    _check_login_rate_limit,
    _ACCESS_TOKEN_TTL,
    _REFRESH_TOKEN_TTL,
    create_token,
    verify_token,
    security,
    _HTTPS,
    _SESSION_COOKIE,
    _CSRF_COOKIE,
    _REFRESH_COOKIE,
    _REFRESH_COOKIE_PATH,
    require_csrf_token,
)

router = APIRouter(prefix="/api/v1/token", tags=["auth"])


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """Late-bound wrapper around ``nui.manager.manager._require_authed``.

    Has the full ``Depends(security)`` + ``Cookie`` signature so FastAPI
    introspection works at handler definition time.  At request time the
    wrapper performs a lazy import of the real implementation in
    ``manager.py`` (which has the Redis JTI revocation check that needs
    the lifespan-assigned ``_redis_revoke``) and delegates.

    This wrapper is the only thing standing between this router module
    and a circular import on manager.py — without it, the standalone
    ``from nui.manager.routers.auth import router`` import fails because
    ``_require_authed`` would need to be resolved at module load.
    """
    from nui.manager.manager import _require_authed as _impl
    return _impl(credentials=credentials, session_token=session_token)


@router.post("/login")
def login(body: dict, request: Request, response: Response):
    # Late access for log + audit helper (avoids module-load circular dep).
    from nui.manager import manager as _mgr

    # Rate limit: max 5 attempts per IP per 5 minutes
    client_ip = request.client.host if request.client else "unknown"
    _check_login_rate_limit(client_ip)

    # SEC-02b: use hmac.compare_digest to prevent timing attacks
    provided = body.get("password", "")
    if not hmac.compare_digest(provided.encode(), UI_PASS.encode()):
        _mgr.log.warning(f"[SEC] Failed login attempt from {client_ip}")
        raise HTTPException(401, "Wrong password")

    _mgr.log.info(f"[SEC] Successful login from {client_ip}")
    access_token  = create_token({"sub": "admin"}, "access")
    refresh_token_value = create_token({"sub": "admin"}, "refresh")
    csrf_token    = secrets.token_hex(32)

    # Set an HttpOnly session cookie so browser clients don't need to store
    # the token in script-accessible storage (sessionStorage/localStorage).
    # The cookie is sent automatically by the browser on every same-origin
    # request, including SSE connections — no query-param token needed for SSE.
    response.set_cookie(
        key      = _SESSION_COOKIE,
        value    = access_token,
        httponly = True,                     # not accessible to JavaScript
        samesite = "strict",                 # no cross-site sending
        secure   = _HTTPS,                   # HTTPS only in prod; HTTP OK in dev
        max_age  = _ACCESS_TOKEN_TTL,        # keep cookie lifetime aligned with access token TTL
        path     = "/",
    )
    # Set a non-HttpOnly CSRF cookie so JavaScript can read and echo it back as
    # X-CSRF-Token header. A cross-site attacker cannot read this cookie due to
    # SameSite=strict + browser same-origin cookie policy.
    response.set_cookie(
        key      = _CSRF_COOKIE,
        value    = csrf_token,
        httponly = False,                    # JS must be able to read it to echo it
        samesite = "strict",
        secure   = _HTTPS,
        max_age  = _ACCESS_TOKEN_TTL,
        path     = "/",
    )
    # INT-016: HttpOnly refresh cookie. Path-scoped to /api/v1/token so the
    # refresh JWT is only ever sent to the refresh endpoint — never leaks to
    # any other handler. 30-day TTL — outlives the access cookie's 15 min so
    # the SPA can transparently re-mint access tokens for half a month.
    response.set_cookie(
        key      = _REFRESH_COOKIE,
        value    = refresh_token_value,
        httponly = True,
        samesite = "strict",
        secure   = _HTTPS,
        max_age  = _REFRESH_TOKEN_TTL,
        path     = _REFRESH_COOKIE_PATH,
    )
    return {
        "access_token":  access_token,
        "refresh_token": refresh_token_value,
    }


@router.post("/refresh")
def refresh_token(
    response: Response,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    refresh_cookie: Optional[str] = Cookie(default=None, alias=_REFRESH_COOKIE),
):
    """INT-016: silent refresh path. Accepts either a Bearer header (API
    clients) OR the HttpOnly nautilus_refresh cookie (browser SPA). On
    success, mints a new access token AND re-issues the access cookie + CSRF
    cookie so the SPA's existing fetch wrapper transparently uses the new
    credentials on the very next call.
    """
    token = (credentials.credentials if credentials and credentials.credentials else None) or refresh_cookie
    if not token:
        raise HTTPException(401, "Missing refresh token")
    payload = verify_token(token, "refresh")
    new_access  = create_token({"sub": payload["sub"]}, "access")
    new_refresh = create_token({"sub": payload["sub"]}, "refresh")
    new_csrf    = secrets.token_hex(32)
    response.set_cookie(
        key      = _SESSION_COOKIE,
        value    = new_access,
        httponly = True,
        samesite = "strict",
        secure   = _HTTPS,
        max_age  = _ACCESS_TOKEN_TTL,
        path     = "/",
    )
    response.set_cookie(
        key      = _CSRF_COOKIE,
        value    = new_csrf,
        httponly = False,
        samesite = "strict",
        secure   = _HTTPS,
        max_age  = _ACCESS_TOKEN_TTL,
        path     = "/",
    )
    # INT-016A-FOLLOWUP (I-9): rotate the refresh cookie on every successful
    # refresh. Old cookie was valid for the full 30-day TTL even after use —
    # if a refresh JWT leaked, the attacker had a 30-day window. Cross-tab
    # consistency is solved by the SPA's _refreshTokenOnce singleton (see
    # nt_data.js) which serialises concurrent refresh attempts.
    response.set_cookie(
        key      = _REFRESH_COOKIE,
        value    = new_refresh,
        httponly = True,
        samesite = "strict",
        secure   = _HTTPS,
        max_age  = _REFRESH_TOKEN_TTL,
        path     = _REFRESH_COOKIE_PATH,
    )
    return {"access_token": new_access}


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    _: dict = Depends(_require_authed_local),
    _csrf: None = Depends(require_csrf_token),
    refresh_cookie: Optional[str] = Cookie(default=None, alias=_REFRESH_COOKIE),
):
    """Invalidate the current session: revoke both JTIs in Redis, clear all cookies."""
    # Late access for log + Redis client + audit helper (avoids module-load
    # circular dep).  By request time, manager.py is fully loaded and these
    # attributes are set (Redis assigned by lifespan() at startup).
    from nui.manager import manager as _mgr

    tokens_to_revoke: list = []

    # Access token JTI + exp from the already-verified payload
    access_jti = _.get("jti")
    access_exp = _.get("exp", 0)
    if access_jti:
        tokens_to_revoke.append((access_jti, float(access_exp)))

    # Refresh token JTI — decode without requiring CSRF (path-scoped cookie)
    if refresh_cookie:
        try:
            refresh_payload = verify_token(refresh_cookie, "refresh")
            refresh_jti = refresh_payload.get("jti")
            refresh_exp = refresh_payload.get("exp", 0)
            if refresh_jti:
                tokens_to_revoke.append((refresh_jti, float(refresh_exp)))
        except HTTPException:
            pass   # expired/invalid refresh token — nothing to revoke

    # Write revocation entries (TTL = remaining token lifetime)
    redis_revoke = _mgr._redis_revoke
    if redis_revoke is not None:
        for jti, exp in tokens_to_revoke:
            try:
                ttl = max(1, int(exp - time.time()))
                redis_revoke.setex(f"{_mgr._REVOKE_PREFIX}{jti}", ttl, "1")
            except Exception as exc:
                _mgr.log.warning(f"[auth] Redis revoke write failed for jti={jti[:8]}…: {exc}")

    # Delete cookies with the exact paths they were set with (must match set paths)
    response.delete_cookie(_SESSION_COOKIE,  path="/")
    response.delete_cookie(_CSRF_COOKIE,     path="/")
    response.delete_cookie(_REFRESH_COOKIE,  path=_REFRESH_COOKIE_PATH)

    _mgr._write_audit_log_standalone("logout", actor=_.get("sub", "web_ui"))
    return {"ok": True}
