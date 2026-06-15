"""
NautilusUI auth — JWT, password loading, CSRF, rate limiting.

Extracted from manager.py (NT-AUDIT-P2-002 extraction #1).
Pure auth primitives with no DB or SSE dependencies.
"""

import os
import time
import json
import hmac
import base64
import secrets
import logging
from pathlib import Path
from typing import Optional
from collections import defaultdict

from fastapi import HTTPException, Depends, Request, Cookie, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

log = logging.getLogger("nautilus_ui")

# ── JWT secret — Docker secret file (production) or ephemeral (dev) ─────────
# Precedence: NAUTILUS_UI_SECRET_FILE → generate ephemeral.
# Ephemeral tokens are invalidated on restart — acceptable for dev.

def _load_or_create_secret() -> str:
    env_val = os.environ.get("NAUTILUS_UI_SECRET", "").strip()
    if env_val:
        return env_val
    secret_file_path = os.environ.get("NAUTILUS_UI_SECRET_FILE", "/run/secrets/nautilus_ui_secret")
    secret_file = Path(secret_file_path)
    if secret_file.exists():
        val = secret_file.read_text().strip()
        if val:
            log.info(f"[SEC] JWT secret loaded from {secret_file}")
            return val
    new_secret = secrets.token_hex(32)
    log.warning(
        "[SEC] No persistent JWT secret found — generated ephemeral secret. "
        "Sessions will be invalidated on restart. "
        "Set NAUTILUS_UI_SECRET_FILE to a Docker secret path to persist sessions."
    )
    return new_secret

UI_SECRET = _load_or_create_secret()

# ── Password — Docker secret file (production) or env var (dev) ──────────────
# Precedence: NAUTILUS_UI_PASSWORD_FILE → NAUTILUS_UI_PASSWORD → disabled (random token).
# In production use NAUTILUS_UI_PASSWORD_FILE pointing to a Docker secret.
# Never set NAUTILUS_UI_PASSWORD in production container environment.
def _load_password() -> str:
    file_path = os.environ.get("NAUTILUS_UI_PASSWORD_FILE", "").strip()
    if file_path:
        p = Path(file_path)
        if p.exists():
            val = p.read_text().strip()
            if val:
                log.info(f"[SEC] Dashboard password loaded from {p}")
                return val
            log.error("[SEC] NAUTILUS_UI_PASSWORD_FILE exists but is empty — login disabled.")
        else:
            log.error(f"[SEC] NAUTILUS_UI_PASSWORD_FILE '{file_path}' not found — login disabled.")
        return secrets.token_hex(16)
    env_val = os.environ.get("NAUTILUS_UI_PASSWORD", "").strip()
    if env_val:
        return env_val
    log.warning(
        "[SEC] Neither NAUTILUS_UI_PASSWORD_FILE nor NAUTILUS_UI_PASSWORD is set — "
        "login disabled. Set NAUTILUS_UI_PASSWORD_FILE to a Docker secret path."
    )
    return secrets.token_hex(16)

UI_PASS = _load_password()

# ── Login rate limiter — max 5 attempts per IP per 5 minutes ─────────────────
_login_attempts: dict[str, list[float]] = defaultdict(list)
_LOGIN_WINDOW = 300
_LOGIN_MAX_ATTEMPTS = 5

def _check_login_rate_limit(ip: str) -> None:
    """Raise HTTP 429 if the IP has exceeded the login rate limit."""
    now = time.time()
    attempts = _login_attempts[ip]
    _login_attempts[ip] = [t for t in attempts if now - t < _LOGIN_WINDOW]
    if len(_login_attempts[ip]) >= _LOGIN_MAX_ATTEMPTS:
        log.warning(f"[SEC] Login rate limit exceeded for IP {ip}")
        raise HTTPException(
            status_code=429,
            detail=f"Too many login attempts. Try again in {_LOGIN_WINDOW // 60} minutes.",
        )
    _login_attempts[ip].append(now)


# ── JWT (no external library — built on stdlib hmac/base64) ──────────────────

def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

# INT-016A: session TTLs are env-overridable so operators can tune without
# code changes. Defaults: 15 min access, 30 days refresh. Override via .env:
#   NAUTILUS_UI_ACCESS_TTL_S  = 1800     # 30 min
#   NAUTILUS_UI_REFRESH_TTL_S = 604800   # 7 days
# Bounded to sensible ranges so a typo (e.g. "60" meaning 1 minute) cannot
# silently produce a 1-second session.
def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        v = int(raw)
    except ValueError:
        log.warning(f"[auth] invalid {name}={raw!r} — using default {default}s")
        return default
    if v < lo or v > hi:
        log.warning(
            f"[auth] {name}={v} outside [{lo}, {hi}] — using default {default}s"
        )
        return default
    return v


_ACCESS_TOKEN_TTL  = _env_int("NAUTILUS_UI_ACCESS_TTL_S",  900,         60,  86400)        # 1 min .. 24 h
_REFRESH_TOKEN_TTL = _env_int("NAUTILUS_UI_REFRESH_TTL_S", 86400 * 30,  3600, 86400 * 365)  # 1 h .. 365 d

def create_token(payload: dict, token_type: str = "access") -> str:
    # Canonical JWT requires the JSON payload to omit whitespace between
    # tokens; otherwise consumers performing strict signature recomputation
    # over the canonical form would compute a different b64 input than us.
    # json.dumps default uses ", " and ": " — pass separators=(",", ":").
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    if token_type == "access":
        ttl = _ACCESS_TOKEN_TTL
    else:
        ttl = _REFRESH_TOKEN_TTL
    exp = time.time() + ttl
    body = _b64url(json.dumps(
        {**payload, "jti": secrets.token_hex(16), "exp": exp, "type": token_type},
        separators=(",", ":"),
    ).encode())
    sig = _b64url(hmac.new(UI_SECRET.encode(), f"{header}.{body}".encode(), "sha256").digest())
    return f"{header}.{body}.{sig}"

def verify_token(token: str, token_type: str = "access") -> dict:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("malformed")
        header, body, sig = parts
        expected = _b64url(hmac.new(UI_SECRET.encode(), f"{header}.{body}".encode(), "sha256").digest())
        if not hmac.compare_digest(sig, expected):
            raise ValueError("invalid signature")
        payload = json.loads(base64.urlsafe_b64decode(body + "=="))
        if payload.get("type") != token_type:
            raise ValueError("wrong token type")
        if payload.get("exp", 0) < time.time():
            raise ValueError("expired")
        return payload
    except Exception:
        # Don't echo the reason (expired vs malformed vs wrong-type) to the
        # caller — that is a token-state oracle for an unauthenticated client
        # (F-007 SEC-005). The 401 status is the contract; the detail is generic.
        raise HTTPException(status_code=401, detail="Unauthorized")


security = HTTPBearer(auto_error=False)

# HTTPS is required for the Secure cookie flag. Set NAUTILUS_UI_HTTPS=true in
# production (behind TLS termination). In local dev (HTTP) Secure is omitted
# so the cookie is still set; cookies remain HttpOnly regardless.
_HTTPS = os.environ.get("NAUTILUS_UI_HTTPS", "false").lower() == "true"
_SESSION_COOKIE = "nautilus_session"
_CSRF_COOKIE = "nautilus_csrf"
_CSRF_HEADER = "X-CSRF-Token"
# INT-016: HttpOnly refresh cookie. Scoped to the refresh path so it never
# leaves the browser except when explicitly requesting a new access token.
# 30-day TTL matches _REFRESH_TOKEN_TTL above.
_REFRESH_COOKIE = "nautilus_refresh"
_REFRESH_COOKIE_PATH = "/api/v1/token"


def require_csrf_token(request: Request) -> None:
    """Validate CSRF double-submit cookie on state-changing requests."""
    cookie_val = request.cookies.get(_CSRF_COOKIE, "")
    header_val = request.headers.get(_CSRF_HEADER, "")
    if not cookie_val or not header_val:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing CSRF token")
    if not hmac.compare_digest(cookie_val, header_val):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid CSRF token")


def require_auth(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """Accept either a Bearer token (API clients) or an HttpOnly session cookie (browser)."""
    if credentials and credentials.credentials:
        return verify_token(credentials.credentials, "access")
    if session_token:
        return verify_token(session_token, "access")
    raise HTTPException(401, "Missing token")
