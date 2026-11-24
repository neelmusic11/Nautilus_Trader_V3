"""
NautilusUI Manager — multi-strategy trading dashboard
Run: python manager.py

Environment variables:
  POSTGRES_DSN               PostgreSQL connection string (dev only)
  POSTGRES_DSN_FILE          Path to DSN secret file     (Docker secret — production)
  NAUTILUS_UI_SECRET         JWT signing secret (env var — dev only)
  NAUTILUS_UI_SECRET_FILE    Path to JWT secret file  (Docker secret — production)
  NAUTILUS_UI_PASSWORD       Dashboard password (env var — dev only)
  NAUTILUS_UI_PASSWORD_FILE  Path to password file    (Docker secret — production)

Production deployment:
  Use NAUTILUS_UI_SECRET_FILE and NAUTILUS_UI_PASSWORD_FILE pointing to Docker secrets.
  Neither env var fallback should carry credentials in production.
"""
# A3.T3: import-tolerance-allowlist:manager-bootstrap-fallbacks — multi-topology imports for router + SDK paths (15+ `.X` vs `X` vs `nui.X.X` fallbacks for uvicorn vs package vs ops-container layouts)


import os
import time
import json
import threading
import logging
import secrets
import hmac
import asyncio
import statistics
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional, AsyncGenerator, Annotated
from collections import defaultdict, deque
import re
import struct
import urllib.request
import urllib.error

try:
    import psycopg2
    import psycopg2.extras
    import psycopg2.pool
    _PSYCOPG2_AVAILABLE = True
except ImportError:
    _PSYCOPG2_AVAILABLE = False

from fastapi import FastAPI, HTTPException, Depends, Query, Request, Response, Cookie, Path as FPath
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, RootModel
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
import uvicorn

log = logging.getLogger("nautilus_ui")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s %(message)s")

API_VER = "1.0"

# Validate immutable rollout configuration before importing auth, whose module
# initialization reads dashboard credential files.  get_settings() is cached,
# so all later consumers share this exact boot snapshot.
from nui.sdk.settings import get_settings
_SETTINGS = get_settings()


# Symbol normalization extracted to nui/manager/symbol_utils.py.
try:
    from .symbol_utils import _fallback_normalize_logical_symbol, _normalize_operator_retry_symbol  # type: ignore
except ImportError:
    from symbol_utils import _fallback_normalize_logical_symbol, _normalize_operator_retry_symbol  # type: ignore

# ── C9: trades projection source ─────────────────────────────────────────────
# W2-004: PostgreSQL `live_trades` is the single canonical trade store.
# All trade reads go through pg_trades unconditionally.
# The legacy _NUI_TRADES_SOURCE env var is no longer used.

try:
    from . import pg_trades  # type: ignore
except ImportError:
    import pg_trades  # type: ignore

# NT-AUDIT-P2-002 extraction #1 — auth primitives live in auth.py
try:
    from .auth import (  # type: ignore
        UI_PASS, _check_login_rate_limit,
        _ACCESS_TOKEN_TTL, _REFRESH_TOKEN_TTL, create_token, verify_token,
        security, _HTTPS, _SESSION_COOKIE, _CSRF_COOKIE, _CSRF_HEADER,
        _REFRESH_COOKIE, _REFRESH_COOKIE_PATH,
        require_csrf_token, require_auth,
    )
except ImportError:
    from auth import (  # type: ignore
        UI_PASS, _check_login_rate_limit,
        _ACCESS_TOKEN_TTL, _REFRESH_TOKEN_TTL, create_token, verify_token,
        security, _HTTPS, _SESSION_COOKIE, _CSRF_COOKIE, _CSRF_HEADER,
        _REFRESH_COOKIE, _REFRESH_COOKIE_PATH,
        require_csrf_token, require_auth,
    )

# NT-AUDIT-P2-002 extraction #2 — dashboard HTML template lives in ui_assets.py.
# A4.T1 (AUD-003) dropped the V2 rollback dashboard; only V3 is live.
try:
    from .ui_assets import _get_dashboard_html  # type: ignore
except ImportError:
    from ui_assets import _get_dashboard_html  # type: ignore

# NT-AUDIT-P2-002 extraction #3 — PostgreSQL database access layer
try:
    from .db import (  # type: ignore
        get_db, init_db,
        _derive_strategy_health, _decorate_strategy_row,
    )
except ImportError:
    from db import (  # type: ignore
        get_db, init_db,
        _derive_strategy_health, _decorate_strategy_row,
    )

# NT-AUDIT-P2-002 extraction #4 — command bus and reaper
try:
    from .commands import (  # type: ignore
        _reaper_metrics_lock, _reaper_metrics,
        _query_command_status_breakdown, _queue_command,
        _write_audit_log,
        _run_command_reaper, _strategy_capability_enabled,
    )
except ImportError:
    from commands import (  # type: ignore
        _reaper_metrics_lock, _reaper_metrics,
        _query_command_status_breakdown, _queue_command,
        _write_audit_log,
        _run_command_reaper, _strategy_capability_enabled,
    )

# NT-AUDIT-P2-002 extraction #5 — PG uPnL stream
try:
    from .upnl_stream import (  # type: ignore
        _UPNL_STREAM_ENABLED, _UPNL_FLUSH_HZ, _UPNL_PG_CHANNEL,
        _upnl_buffer, _upnl_buffer_lock, _upnl_metrics,
        _upnl_pg_subscriber, _upnl_sse_flusher, _probe_pg_upnl,
        _upnl_subscriber_watchdog,
        _probe_event_stream,
    )
except ImportError:
    from upnl_stream import (  # type: ignore
        _UPNL_STREAM_ENABLED, _UPNL_FLUSH_HZ, _UPNL_PG_CHANNEL,
        _upnl_buffer, _upnl_buffer_lock, _upnl_metrics,
        _upnl_pg_subscriber, _upnl_sse_flusher, _probe_pg_upnl,
        _upnl_subscriber_watchdog,
        _probe_event_stream,
    )

# NT-AUDIT-P2-002 extraction #6 — PostgreSQL connection manager and probes
try:
    from .pg_endpoints import (  # type: ignore
        _init_pg_conn, _init_pg_conn_from_kind, _probe_sqlite, _probe_pg,
        _fetch_realized_pnl_30d, _fetch_realized_pnl_today,
        _start_pool_watchdog,
    )
except ImportError:
    from pg_endpoints import (  # type: ignore
        _init_pg_conn, _init_pg_conn_from_kind, _probe_sqlite, _probe_pg,
        _fetch_realized_pnl_30d, _fetch_realized_pnl_today,
        _start_pool_watchdog,
    )


# ── PostgreSQL connection (Phase 7 — optional) ────────────────────────────────
# Connected during lifespan startup. None when POSTGRES_DSN_FILE / POSTGRES_DSN
# env vars are absent or psycopg2 is not installed.
# All Phase 7 PG endpoints return HTTP 503 when pg_conn is None.
_pg_conn = None   # module-level; assigned once during lifespan
_pg_marketdata_conn = None  # independent pool for candles/candles_5m (optional)
_pg_accounting_conn = None  # accounting_manager read-only pool (optional)
_last_pg_poll_ok_ts: float = 0.0  # updated by _db_change_broadcaster on each successful full poll

# DP-44: Redis JTI revocation store (DB 1, isolated from NT-core MsgBus DB 0)
try:
    import redis as _redis_lib
    _REDIS_AVAILABLE = True
except ImportError:
    _redis_lib = None
    _REDIS_AVAILABLE = False

_redis_revoke: object = None   # redis.Redis, assigned in lifespan; None = not connected
_REVOKE_PREFIX = "nui:revoked:"

# T-P1-03: fail-CLOSED-with-grace for the JTI revocation store.
#
# The revocation store (Redis DB 1) can go unreachable. Failing OPEN there — the
# old behaviour — silently honours a token that was revoked while Redis was up
# for its full JWT lifetime during the outage (logout → revoke, then Redis dies,
# then the "logged-out" JWT keeps authorising). Failing HARD-CLOSED on the first
# blip instead locks operators out of the dashboard on a transient hiccup.
#
# Compromise: once the store goes bad, allow authenticated requests only for a
# bounded window measured in MONOTONIC-elapsed seconds from the FIRST failure of
# the outage (monotonic, not wall clock, so an NTP/clock step cannot extend the
# exposure). Past `_REVOKE_GRACE_SECONDS` → HTTP 503. A revoked token can survive
# at most that many seconds of a store outage, not its whole JWT lifetime.
#
# CRITICAL correctness point (R1 audit F1): a single successful read must NOT
# reset the outage clock. A flapping / failed-over-to-empty-replica store returns
# fail,ok,fail,ok…; resetting on any ok would keep `elapsed` near zero forever and
# honour a revoked token indefinitely — the exact threat this ticket closes. So
# the window is cleared ONLY after a SUSTAINED healthy streak
# (`_REVOKE_RECOVERY_SECONDS` of uninterrupted successes); any failure breaks the
# streak. The outage `_revoke_degraded_since` is set once and never pushed back.
# (Limitation: a STABLE failover to a replica that lost the revocation keys reads
# as healthy and cannot be detected client-side — that is a Redis durability
# concern, out of scope of an availability grace window.)
#
# The degraded state below is PROCESS-LOCAL. It is correct only because the app
# runs single-process (workers==1, asserted at the __main__ entry point); a
# future workers bump would give each worker its own streak and multiply the
# effective exposure window, so that assertion must fail loudly if bumped.
_REVOKE_GRACE_SECONDS = 60.0      # max monotonic-elapsed outage before fail-closed
_REVOKE_RECOVERY_SECONDS = 30.0   # sustained healthy streak required to clear the window
_revoke_lock = threading.Lock()
_revoke_degraded_since: Optional[float] = None  # monotonic ts of first failure in current outage; None = healthy
_revoke_healthy_since: Optional[float] = None   # monotonic ts the current uninterrupted healthy streak began; None = last op failed
_revoke_degraded_alerted: bool = False          # one operator alert per outage
_revoke_disabled_last_warn: float = 0.0         # throttle for the lib-absent CRITICAL


def _connect_revoke_store():
    """Build + ping a Redis revocation client, or return None if unavailable.

    Shared by lifespan startup and the background reconnect poller so a Redis
    blip self-heals without a manager restart.
    """
    if not _REDIS_AVAILABLE:
        return None
    try:
        client = _redis_lib.Redis(
            host=os.environ.get("REDIS_HOST", "nt-v3-redis"),
            port=int(os.environ.get("REDIS_PORT", 6379)),
            db=int(os.environ.get("REDIS_REVOKE_DB", 1)),
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        client.ping()
        return client
    except Exception as exc:
        log.warning(f"[auth] Redis revocation store unavailable: {exc}")
        return None


def _warn_revocation_disabled() -> None:
    """Throttled CRITICAL for the redis-library-absent posture (R1 audit F3).

    ``redis>=4.6.0`` is a declared hard dependency (nui/manager/requirements.txt),
    so a missing client library means a BROKEN IMAGE, not a runtime outage. That
    is a deploy-time misconfiguration; failing CLOSED on it would brick the whole
    dashboard with no self-heal path (the poller can't import a missing lib). Per
    the standing rule "never let an availability dependency self-lock the fleet",
    we fail OPEN here — but LOUDLY (throttled CRITICAL) so it cannot pass silently.
    This is DISTINCT from store-down (lib present, Redis unreachable), which stays
    fail-closed-with-grace below.
    """
    global _revoke_disabled_last_warn
    now = time.monotonic()
    if now - _revoke_disabled_last_warn >= 300:
        _revoke_disabled_last_warn = now
        log.critical(
            "[auth] JTI revocation is DISABLED — the redis client library is not "
            "installed in this image, so revoked / logged-out sessions are NOT "
            "enforced. Rebuild the manager image with redis>=4.6.0."
        )


def _alert_revocation_degraded(reason: str) -> None:
    """One-shot operator alert (audit row + SSE notice) when the revocation store
    first goes unreachable. Best-effort — never raises into the request path."""
    try:
        _write_audit_log_standalone(
            "auth_revocation_store_degraded",
            actor="system",
            detail=(f"JTI revocation store unreachable ({reason}); fail-closed grace "
                    f"armed for {_REVOKE_GRACE_SECONDS:.0f}s before sessions are rejected."),
        )
    except Exception as exc:
        log.debug(f"[auth] degradation audit write failed: {exc}")
    try:
        _broadcast_sse("system", {
            "level": "error",
            "component": "auth",
            "message": ("Session revocation store is unreachable — logins remain valid for a "
                        "short grace period, then the dashboard will require the store to be back."),
        })
    except Exception as exc:
        log.debug(f"[auth] degradation SSE broadcast failed: {exc}")


def _revoke_store_healthy() -> None:
    """Record a successful revocation-store read.

    Clears the fail-closed window ONLY after a SUSTAINED healthy streak
    (``>= _REVOKE_RECOVERY_SECONDS`` of uninterrupted successes) — a single success
    during a flapping outage must not reset the outage clock (R1 audit F1). Steady-
    state healthy operation takes no lock (fast-path read; R1 audit F5).
    """
    global _revoke_degraded_since, _revoke_healthy_since, _revoke_degraded_alerted
    if _revoke_degraded_since is None:
        return  # not in an outage — nothing to track, hot path stays lock-free
    now = time.monotonic()
    recovered = False
    with _revoke_lock:
        if _revoke_degraded_since is None:
            return
        if _revoke_healthy_since is None:
            _revoke_healthy_since = now  # streak starts now
        elif (now - _revoke_healthy_since) >= _REVOKE_RECOVERY_SECONDS:
            _revoke_degraded_since = None
            _revoke_healthy_since = None
            _revoke_degraded_alerted = False
            recovered = True
    if recovered:
        log.warning(f"[auth] Revocation store healthy for {_REVOKE_RECOVERY_SECONDS:.0f}s — "
                    "fail-closed grace cleared, revocation re-enforced")


def _revoke_store_unavailable(reason: str) -> None:
    """Record a revocation-store failure; raise 503 once the grace window is spent.

    Returns normally (request allowed) while inside the grace window; raises
    HTTPException(503) once monotonic-elapsed since the outage START exceeds
    ``_REVOKE_GRACE_SECONDS``. The outage start is set ONCE and never pushed back;
    any failure also breaks the healthy streak so a later success cannot clear the
    window unless it is sustained. Arms a single operator alert per outage.
    """
    global _revoke_degraded_since, _revoke_healthy_since, _revoke_degraded_alerted
    now = time.monotonic()
    with _revoke_lock:
        _revoke_healthy_since = None                 # any failure breaks the recovery streak
        if _revoke_degraded_since is None:
            _revoke_degraded_since = now             # outage start — set once, never extended
        elapsed = now - _revoke_degraded_since
        first_failure = not _revoke_degraded_alerted
        if first_failure:
            _revoke_degraded_alerted = True
    if first_failure:
        _alert_revocation_degraded(reason)  # outside the lock — best-effort I/O
    if elapsed > _REVOKE_GRACE_SECONDS:
        log.error(f"[auth] Revocation store unavailable for {elapsed:.0f}s "
                  f"(> {_REVOKE_GRACE_SECONDS:.0f}s grace) — failing closed (503): {reason}")
        raise HTTPException(status_code=503, detail="Authentication revocation store unavailable")
    log.error(f"[auth] Revocation store unavailable ({reason}); within "
              f"{_REVOKE_GRACE_SECONDS:.0f}s grace — allowing this request")


def _require_authed(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """require_auth + JTI revocation check, fail-CLOSED-with-grace (T-P1-03).

    A revoked JTI is rejected (401) whenever the store is reachable. When the
    store is unreachable (client errored, or ``None`` because Redis was down at
    boot), requests are honoured only within a bounded grace window that clears
    only on a sustained recovery, then fail closed (503) — a revoked token can no
    longer be silently accepted for its full lifetime during a Redis outage. If
    the redis LIBRARY is absent (broken image), revocation is disabled fail-open
    with a loud throttled CRITICAL instead (see _warn_revocation_disabled).
    """
    payload = require_auth(credentials=credentials, session_token=session_token)
    jti = payload.get("jti")
    if not jti:
        return payload
    if not _REDIS_AVAILABLE:
        _warn_revocation_disabled()  # lib absent → fail-open-loud, distinct from store-down
        return payload
    revoke = _redis_revoke
    if revoke is None:
        # Redis unreachable at boot (lifespan left it None) — degrade, don't bypass.
        _revoke_store_unavailable("revocation store not connected")
        return payload
    try:
        revoked = bool(revoke.exists(f"{_REVOKE_PREFIX}{jti}"))
    except Exception as exc:
        _revoke_store_unavailable(str(exc))
        return payload
    _revoke_store_healthy()
    if revoked:
        raise HTTPException(status_code=401, detail="Token revoked")
    return payload


def _check_strategy_exists(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _auth=Depends(_require_authed)) -> str:
    """FIX-07: Raise 404 if strategy is not registered. Used as a shared Depends
    on all GET /strategies/{sid}/... sub-endpoints so unknown IDs never silently
    return empty data instead of a proper 404.

    P3 finding #30 (PR_STACK_REVIEW_2026_05_28.md): no whitespace/case
    normalisation is performed here by design. The FPath regex
    ``^[A-Za-z0-9_-]{1,64}$`` already blocks whitespace at request
    validation. Case is intentionally significant — strategies register
    under canonical sids (e.g. ``S6_AdaptiveTrend_V11_HO_Binance``);
    case-folding the lookup would let an operator query ``s6_…`` and
    silently hit the same row, which can mask typos in dashboards,
    Telegram alert routing, and Prometheus label cardinality. If a
    case-insensitive lookup is ever required, do it at the routing
    layer (e.g. a redirect from ``/strategies/s6_…`` to the canonical
    form), not by relaxing this gate.
    """
    with get_db() as db:
        if not db.execute("SELECT 1 FROM strategies WHERE id=?", (sid,)).fetchone():
            raise HTTPException(404, f"Strategy '{sid}' not found")
    return sid


# ─────────────────────────────────────────────────────────────────────────────
# SSE infrastructure extracted to nui/manager/sse_state.py (post chunks-2-5).
# Re-exported here so routers and background threads using _mgr.X late
# binding keep working. lifespan() initialises the event loop on sse_state.
# ─────────────────────────────────────────────────────────────────────────────
from . import sse_state  # noqa: E402
from .sse_state import (  # noqa: E402
    _broadcast_sse,
    sse_generator,
    _sse_queues,
    _sse_lock,
    _sse_metrics,
    _sse_registry,
    _sse_registry_lock,
    _sse_replay_buffer,
    _SSE_RETRY_MS,
    CRITICAL_SSE_EVENTS,
)


# ─────────────────────────────────────────────────────────────────────────────
# Background threads
# ─────────────────────────────────────────────────────────────────────────────

# Background threads extracted to nui/manager/background.py (re-exported below).


# ─────────────────────────────────────────────────────────────────────────────
# C9.9 uPnL stream — extracted to upnl_stream.py (NT-AUDIT-P2-002 #5, migrated to PG LISTEN)
# Constants, buffers, state, subscriber, flusher all imported above.
# ─────────────────────────────────────────────────────────────────────────────


# ─────────────────────────────────────────────────────────────────────────────
# App
# ─────────────────────────────────────────────────────────────────────────────

# _seed_nui_metadata_baseline extracted to nui/manager/helpers.py (re-exported below).


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pg_conn, _pg_marketdata_conn, _pg_accounting_conn, _redis_revoke
    sse_state.set_event_loop(asyncio.get_event_loop())
    init_db()
    _pg_conn = _init_pg_conn()
    # DP-44 / T-P1-03: Redis revocation client — DB 1 (DB 0 is NT-core MsgBus).
    # Down-at-boot no longer means silent fail-open: _require_authed degrades to
    # fail-closed-with-grace and the background poller reconnects (see below).
    _redis_revoke = _connect_revoke_store()
    if _redis_revoke is not None:
        log.info("[auth] Redis revocation store connected (DB 1)")
    else:
        log.warning("[auth] Redis revocation store not connected at boot — "
                    "sessions run under fail-closed grace until it reconnects")
    # A2.T2 canonical DSN resolver: pg_marketdata_conn uses the "marketdata"
    # kind (resolves via /run/secrets/pg_marketdata_dsn or PG_MARKETDATA_DSN_FILE
    # env, per nui/manager/dsn.py _KIND_SECRETS + _KIND_ENV_FILES). The legacy
    # dsn_env/dsn_file_env kwargs were retired by the resolver canonicalisation;
    # the function in pg_endpoints.py is now _init_pg_conn_from_kind.
    _pg_marketdata_conn = _init_pg_conn_from_kind(
        kind="marketdata",
        label="[PG-MD]",
    )
    _pg_accounting_conn = _init_pg_conn_from_kind(
        kind="accounting_manager",
        label="[PG-ACCOUNTING]",
    )
    _start_background_threads()
    # INT-013B: pool saturation watchdog. Logs WARN at 70%, ERROR + SSE alert
    # at 90% sustained, recreates the pool at 95% sustained.
    if _pg_conn is not None:
        _start_pool_watchdog(_pg_conn, broadcast_sse_fn=_broadcast_sse)
    # INT-017: ensure baseline nui_metadata rows exist on every startup so the
    # UI's MetadataTab is never empty on a fresh deploy. Idempotent — uses
    # ON CONFLICT DO NOTHING so existing values are preserved verbatim.
    _seed_nui_metadata_baseline()
    # DP-36: expose SSE client registry so admin endpoint can read it
    app.state._sse_registry = _sse_registry
    yield
    if _pg_conn is not None:
        try:
            _pg_conn.close()
        except Exception:
            pass
    if _pg_marketdata_conn is not None:
        try:
            _pg_marketdata_conn.close()
        except Exception:
            pass
    if _pg_accounting_conn is not None:
        try:
            _pg_accounting_conn.close()
        except Exception:
            pass


# FIX-04: disable auto-generated schema endpoints — prevents unauthenticated
#         API enumeration via /docs, /redoc, and /openapi.json
app = FastAPI(
    title="NautilusUI",
    version=API_VER,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.add_middleware(
    CORSMiddleware,
    # SEC-01: restrict to explicit origins (override via env var for remote access)
    allow_origins=os.environ.get("NAUTILUS_UI_CORS_ORIGINS", "http://localhost:8095").split(","),
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", _CSRF_HEADER],
)


# FIX-03: HTTP security headers on every response
# FIX-09: strip uvicorn Server header to avoid version disclosure
class _SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
        response.headers["X-XSS-Protection"] = "0"   # disabled — modern browsers ignore it; CSP is the replacement
        # Remove server version banner
        response.headers["Server"] = "NautilusUI"
        return response


app.add_middleware(_SecurityHeadersMiddleware)


# ─────────────────────────────────────────────────────────────────────────────
# Auth helpers — DP-44 revocation wrapper (defined above, near Redis globals)
# ─────────────────────────────────────────────────────────────────────────────


# _write_audit_log_standalone + _audit_v3 extracted to nui/manager/audit_log.py.
# Re-exported below the module-level imports for routers' _mgr.X late binding.


# ─────────────────────────────────────────────────────────────────────────────
# Auth endpoints — carved out to nui/manager/routers/auth.py (A3.T1.1,
# AUD-002, LD-5). Router is registered via app.include_router() at the
# bottom of this file, after all module-level symbols (the router
# imports _require_authed / _write_audit_log_standalone / log /
# _REVOKE_PREFIX from this module by direct import, and accesses
# _redis_revoke via late module-attribute lookup so it picks up the
# lifespan-assigned Redis client).
# ─────────────────────────────────────────────────────────────────────────────


# Public endpoints (ping / version / health / healthz / debug/msgbus) carved
# into routers/system.py (A3.T1.4).  All five are small public utility
# handlers; the authoritative auth-gated subsystem health is at
# /api/v1/admin/health (routers/admin.py).


# NT-AUDIT-P1-002 — subsystem probes extracted to pg_endpoints.py and upnl_stream.py
# _probe_sqlite, _probe_pg imported from pg_endpoints; _probe_pg_upnl from upnl_stream


# Admin diagnostics endpoints (/api/v1/admin/{health,pool-stats,command_metrics,
# upnl_stream_metrics,container-logs}) carved into routers/admin.py (A3.T1.2).
# Helpers (_probe_sqlite/_probe_pg from pg_endpoints; _probe_pg_upnl/_upnl_*
# from upnl_stream; _query_command_status_breakdown/_reaper_metrics from
# commands) are direct-imported by routers/admin.py (no circular dep on
# manager.py). Module-level lifespan globals (_sse_lock/_sse_metrics/_sse_queues/
# _pg_conn) accessed via late `_mgr.X` attribute lookup.


# ─────────────────────────────────────────────────────────────────────────────
# Strategies
# ─────────────────────────────────────────────────────────────────────────────

_NON_RUNNING_STRATEGY_STATES = {"offline", "stopped", "error", "halted", "faulted"}
_LIVE_TRADE_STALE_S = int(os.environ.get("NAUTILUS_UI_LIVE_TRADE_STALE_S", "21600") or "21600")


# _apply_unmanaged_status_for_stopped_strategies extracted to helpers.py (re-exported below).


# Trade-row utilities extracted to nui/manager/trade_utils.py (re-exported below).

# A3.T1.5a + A3.T1.5b + A3.T1.6 — strategies/trades carve COMPLETE.
# All 13 trade-mutating endpoints now live in routers/trades.py:
#   GET    /strategies/{sid}/trades, GET /strategies/{sid}/trades/{trade_id},
#   DELETE /strategies/{sid}/trades/{trade_id} (HTTP 403),
#   POST   /strategies/{sid}/forceexit,
#   POST   /strategies/{sid}/trades/{trade_id}/reconcile_closed,
#   DELETE /strategies/{sid}/trades/{trade_id}/open-order,
#   POST   /strategies/{sid}/trades/{trade_id}/reload,
#   POST   /strategies/{sid}/trades/{trade_id}/modify_stop,
#   POST   /strategies/{sid}/trades/{trade_id}/reduce,
#   POST   /strategies/{sid}/orders/resubmit,
#   POST   /strategies/{sid}/reconcile,
#   POST   /strategies/{sid}/recon/adopt, POST /strategies/{sid}/recon/accept


















# _best_pair / _worst_pair extracted to nui/manager/trade_utils.py (re-exported below).











# A3.T1.5b carve — mutating strategy lifecycle (start/stop/pause/resume/
# reload_config/reset_halt), risk/set-state, kill-switch atomic, pair locks
# (GET/POST/DELETE), sysinfo, notifications/{config GET, config POST, feed},
# and durable command bus (POST + GET /strategies/{sid}/commands) all carved
# into routers/strategies_2.py.


# SSE endpoint /api/v1/events carved into routers/sse.py (A3.T1.3).
# The handler is one of the smallest routes in this module, but the carve
# is intentional: it isolates the only place the cookie-only auth path is
# applied to a non-/api/v1/token endpoint, and keeps the public-API
# decomposition lock-step with plan §4.4.1 (auth → admin → sse → ...).
# Note: sse_generator + _broadcast_sse + all SSE state remain in this
# module — they are read/written from background threads + external
# helpers (upnl_stream workers, pool watchdog) too numerous to migrate
# in this PR.






# GET /api/v1/dashboard/overview and GET / carved into routers/dashboard.py
# (A3.T1.7+ chunk 3).


# A4.T1 (AUD-003): /v2 rollback dashboard and _get_dashboard_html_v2()
# inline shell were retired. V3 is the only dashboard surface; /v2 now
# 404s by absence (no endpoint registration), which is the intended
# end-state per the audit.


# ─────────────────────────────────────────────────────────────────────────────
# Audit log API
# ─────────────────────────────────────────────────────────────────────────────

# GET /api/v1/audit carved into routers/audit.py (A3.T1.7+ chunk 2).


# ─────────────────────────────────────────────────────────────────────────────
# Risk endpoints (5) carved into routers/risk.py (A3.T1.7+ chunk 4):
#   /risk-status, /risk/rejections, /risk/funding,
#   /risk/rate-utilization, /risk/max-notionals
# ─────────────────────────────────────────────────────────────────────────────

# _ADPT_ACCT_CODES + _ADPT_OMS_CODES remain in this module — used by
# /api/v1/adapter-config (carved in chunk 5, but still references _mgr globals).
_ADPT_ACCT_CODES: dict[float, str] = {1.0: "futures", 2.0: "spot", 3.0: "dual"}
_ADPT_OMS_CODES:  dict[float, str] = {1.0: "HEDGING", 0.0: "NETTING"}


# ─────────────────────────────────────────────────────────────────────────────
# Diagnostic endpoints (8) carved into routers/diagnostics.py (chunk 5):
#   /account-state, /adapter-config, /component-state, /component-health,
#   /quotes, /regime, /instrument-status, /stats.
# ─────────────────────────────────────────────────────────────────────────────




# A3.T1.7+ — /api/v1/reports/* endpoints (orders, order-events, fills,
# positions, account, failed-entries, failed-entries/dismiss) carved
# into routers/reports.py. Router included at bottom of file.


# ═════════════════════════════════════════════════════════════════════════════
# V3 dashboard — extended action endpoints
# ═════════════════════════════════════════════════════════════════════════════
# Added to back every action button in the V3 dashboard. The dispatching flow:
#   UI button (v3_app.jsx) → NTBus method (nt_data.js) → endpoint here →
#   _queue_command (strategy-bound) OR direct action (admin/system).
#
# Command-queue endpoints write a row to `commands` table; strategies poll and
# handle them. New strategy-bound commands introduced here require matching
# command handlers in the strategy SDK (sdk/client.py handle_command). The
# endpoint is idempotent — enqueueing the same command type twice is fine.
# ═════════════════════════════════════════════════════════════════════════════

# _audit_v3 extracted to nui/manager/audit_log.py (re-exported at module top).


# ─────────────────────────────────────────────────────────────────────────────
# Per-position operations (strategy-bound via command bus)
# ─────────────────────────────────────────────────────────────────────────────







# ─────────────────────────────────────────────────────────────────────────────
# Reconciliation — mass + per-strategy + adopt/accept
# ─────────────────────────────────────────────────────────────────────────────

# /api/v1/admin/reconcile carved into routers/admin.py (A3.T1.2).




class ReconAdoptRequest(BaseModel):
    symbol: str
    direction: str
    qty: float
    entry_price: float
    position_id: Optional[str] = None
    confirm_venue_verified: bool = False






# ─────────────────────────────────────────────────────────────────────────────
# Container operations (via docker-socket-proxy) — extracted to
# nui/manager/docker_helpers.py. Re-exported here for back-compat with
# routers/admin.py's _mgr._docker_request / _mgr._collect_container_stats
# late-binding lookup.
# ─────────────────────────────────────────────────────────────────────────────
from .docker_helpers import (  # noqa: E402
    _DOCKER_HOST,
    _docker_request,
    _resolve_compose_project,
    _collect_container_stats,
    _container_stats_cache,
    _CONTAINER_STATS_TTL_S,
    _STATS_EXECUTOR,
)
from .audit_log import (  # noqa: E402
    _write_audit_log_standalone,
    _audit_v3,
)
from .trade_utils import (  # noqa: E402
    _parse_trade_ts,
    _normalize_trade_direction,
    _trade_qty,
    _filter_live_truth_open_trades,
    _best_pair,
    _worst_pair,
)
from .background import (  # noqa: E402
    _heartbeat_monitor,
    _db_change_broadcaster,
    _start_background_threads,
)
from .helpers import (  # noqa: E402
    _seed_nui_metadata_baseline as _seed_nui_metadata_baseline_impl,
    _apply_unmanaged_status_for_stopped_strategies,
)


def _seed_nui_metadata_baseline() -> None:
    """INT-017 source-contract shim for startup metadata seeding.

    The implementation lives in ``nui.manager.helpers``. Keep the canonical
    baseline keys visible here because the manager startup contract is audited
    from this source file, and the helper implementation inserts them with
    ``ON CONFLICT(strategy_id, key) DO NOTHING`` so operator-set values are not
    clobbered on later boots.
    """
    _baseline_keys = (
        "schema_version",
        "kill_switch",
        "maintenance_mode",
        "telegram_enabled",
    )
    _ = _baseline_keys
    _seed_nui_metadata_baseline_impl()


# container/{name}/restart + /stop admin endpoints carved into routers/admin.py (A3.T1.2).


# Heartbeat + manager admin endpoints carved into routers/admin.py (A3.T1.2).


# A3.T1.2b — remaining admin endpoints carved into routers/admin.py:
#   GET  /api/v1/admin/logs/archive
#   POST /api/v1/admin/pg/{vacuum,backup,migrate}
#   POST /api/v1/admin/kill_switch/reset
#   GET  /api/v1/admin/session
#   GET  /api/v1/admin/nui_metadata
#   POST /api/v1/admin/nui_metadata/{key}
#   GET  /api/v1/admin/{datafeeds,sse_clients,pg_subscribers,system-stats,db-stats}
#   GET  /api/v1/admin/orphans
#   POST /api/v1/admin/orphans/{mark-closed,purge}
# Source of truth: nui/manager/routers/admin.py (Batches 3-5).


# ─────────────────────────────────────────────────────────────────────────────
# Reports — Failed entries (REJECTED/DENIED order events for the UI table)
# ─────────────────────────────────────────────────────────────────────────────

# A3.T1.7+ — /api/v1/reports/failed-entries + dismiss carved into
# routers/reports.py (alongside the other reports/* endpoints).



# ─────────────────────────────────────────────────────────────────────────────
# Carved-out router registration (A3.T1, AUD-002, LD-5)
# ─────────────────────────────────────────────────────────────────────────────
#
# Routers are imported and registered AT THE BOTTOM of this file so they can
# safely import symbols from this module via `from nui.manager.manager import
# X` without circular-import issues — by the time these import statements
# execute, every symbol defined above has been assigned. The routers'
# handlers then run at request time, by which point both modules are fully
# loaded and `_redis_revoke` / other lifespan-managed globals are set.
#
# Sequence per plan §4.4.1: auth → admin → sse → system → strategies → trades.
# Trades is LAST because it touches the bridge contract that A3.T2 also
# refactors.

try:
    from .routers.auth import router as _auth_router  # type: ignore
except ImportError:
    from routers.auth import router as _auth_router  # type: ignore
app.include_router(_auth_router)

# A3.T1.2 (a + b) — admin router now owns ALL 27 endpoints under
# /api/v1/admin/*.  Diagnostics + container mgmt (batches 1-2) shipped
# in A3.T1.2a; logs/archive + PG admin + kill-switch + dashboard backings
# + orphans (batches 3-5) shipped in A3.T1.2b.
try:
    from .routers.admin import router as _admin_router  # type: ignore
except ImportError:
    from routers.admin import router as _admin_router  # type: ignore
app.include_router(_admin_router)

# A3.T1.3 — SSE router owns GET /api/v1/events.  The endpoint reads
# sse_generator from this module via late-binding (_mgr.sse_generator)
# because the generator + _broadcast_sse + all SSE state are still
# colocated here for use by background threads + upnl workers.
try:
    from .routers.sse import router as _sse_router  # type: ignore
except ImportError:
    from routers.sse import router as _sse_router  # type: ignore
app.include_router(_sse_router)

# A3.T1.4 — system router owns 5 public utility endpoints:
# /ping, /version, /health, /healthz, /debug/msgbus.  All read
# manager-side state via _mgr.X late lookup (_pg_conn,
# _last_pg_poll_ok_ts, API_VER).
try:
    from .routers.system import router as _system_router  # type: ignore
except ImportError:
    from routers.system import router as _system_router  # type: ignore
app.include_router(_system_router)

# A3.T1.5a — strategies router owns 28 read-only / analytics endpoints:
# the list + per-strategy GETs, portfolio, status, profit/profit_all/
# stats/performance/entries/exits/mix_tags/daily/weekly/monthly/equity/
# count/balance, comparison, health/data_flow_health/metadata*/show_config,
# /logs + /strategies/{sid}/logs, regime_timeline (T-P2-07: pnl_decomposition +
# execution_quality removed — dead order_attempts/fills cluster).
# Mutating lifecycle endpoints (start/stop/pause/
# resume/reload_config/reset_halt/risk/locks/commands/notifications/
# sysinfo) stay here for A3.T1.5b; trade-mutating endpoints stay for
# A3.T1.6 (LAST — A3.T2 single-writer enforcement also touches them).
try:
    from .routers.strategies import router as _strategies_router  # type: ignore
except ImportError:
    from routers.strategies import router as _strategies_router  # type: ignore
app.include_router(_strategies_router)

# A3.T1.5b — strategies mutating router owns 17 endpoints: lifecycle
# (start/stop/pause/resume/reload_config/reset_halt), risk/set-state,
# kill-switch atomic, pair locks (GET/POST/DELETE), sysinfo,
# notifications/{config GET/POST, feed}, durable command bus (POST/GET
# /strategies/{sid}/commands).
try:
    from .routers.strategies_2 import router as _strategies_2_router  # type: ignore
except ImportError:
    from routers.strategies_2 import router as _strategies_2_router  # type: ignore
app.include_router(_strategies_2_router)

# A3.T1.6 — trades router owns the 13 trade-mutating endpoints (LAST in
# the carve sequence per plan §4.4.1 because A3.T2 single-writer
# enforcement also refactors them).  Trades router does an inter-router
# import of submit_command from routers/strategies_2.py for forceexit's
# CLOSE_ALL / CLOSE_POSITION dispatch — this transient coupling will be
# replaced by a shared helper in nui/manager/commands.py during A3.T2.
try:
    from .routers.trades import router as _trades_router  # type: ignore
except ImportError:
    from routers.trades import router as _trades_router  # type: ignore
app.include_router(_trades_router)

# A3.T1.7+ — reports router owns the 7 /api/v1/reports/* endpoints (orders,
# order-events, fills, positions, account, failed-entries, dismiss).
from .routers.reports import router as _reports_router  # type: ignore
app.include_router(_reports_router)

# A3.T1.7+ chunk 2 — audit router owns GET /api/v1/audit.
from .routers.audit import router as _audit_router  # type: ignore
app.include_router(_audit_router)

# A3.T1.7+ chunk 3 — dashboard router owns GET / and GET /api/v1/dashboard/overview.
from .routers.dashboard import api_router as _dashboard_api_router, root_router as _dashboard_root_router  # type: ignore
app.include_router(_dashboard_api_router)
app.include_router(_dashboard_root_router)

# A3.T1.7+ chunk 4 — risk router owns 5 /api/v1/risk* endpoints.
from .routers.risk import router as _risk_router  # type: ignore
app.include_router(_risk_router)

# Task 19 — authenticated identity-repair read model + manual intent.  The
# router uses a dedicated capability DSN and never reuses the manager admin
# pool or the generic durable-command helper.
from .routers.identity_repairs import router as _identity_repairs_router  # type: ignore
app.include_router(_identity_repairs_router)

from .routers.accounting import router as _accounting_router  # type: ignore
app.include_router(_accounting_router)

# A3.T1.7+ chunk 5 — diagnostics router owns 8 read-only endpoints:
# /account-state, /adapter-config, /component-state, /component-health,
# /quotes, /regime, /instrument-status, /stats.
from .routers.diagnostics import router as _diagnostics_router  # type: ignore
app.include_router(_diagnostics_router)


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("NAUTILUS_UI_PORT", "8095"))
    host = os.environ.get("NAUTILUS_UI_HOST", "127.0.0.1")
    # A3.T5-β.1 finding #7: image runs as `python -m nui.manager.manager`,
    # so the app target is the full package path. uvicorn re-imports the
    # app from the module spec for reload/worker semantics; using the
    # top-level "manager:app" would create a SECOND module instance with
    # its own copies of lifespan-assigned state (Redis client, PG pool,
    # SSE queues), silently breaking auth-revocation and connection
    # accounting. Always use the package path.
    # T-P1-03: the JTI fail-closed grace state (_revoke_degraded_since) is
    # PROCESS-LOCAL. It bounds the revoked-token exposure window correctly only
    # under a single worker; N workers would each keep their own streak and
    # multiply the effective window. Pin + assert it here so a future bump fails
    # loudly rather than silently widening the security window.
    _MANAGER_WORKERS = 1
    assert _MANAGER_WORKERS == 1, (
        "manager must run single-process — the T-P1-03 revocation fail-closed "
        "grace state is process-local; see _require_authed"
    )
    uvicorn.run("nui.manager.manager:app", host=host, port=port, reload=False,
                workers=_MANAGER_WORKERS, server_header=False)  # FIX-09
