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


def _fallback_normalize_logical_symbol(value: str) -> str:
    raw = str(value or "").upper().strip()
    if "." in raw:
        raw = raw.split(".", 1)[0]
    if "-" in raw:
        raw = raw.split("-", 1)[0]
    if raw.endswith("USDT"):
        raw = raw[:-4]
    futures_map = {
        "1000PEPE": "PEPE",
        "1000SHIB": "SHIB",
        "1000BONK": "BONK",
        "1000FLOKI": "FLOKI",
        "1000XEC": "XEC",
        "1000LUNC": "LUNC",
        "1000SATS": "SATS",
        "1000RATS": "RATS",
        "1000CAT": "CAT",
        "1000CHEEMS": "CHEEMS",
        "1000000MOG": "MOG",
    }
    raw = futures_map.get(raw, raw)
    if raw.startswith("1000000"):
        return raw[7:]
    if raw.startswith("1000"):
        return raw[4:]
    if raw.startswith("1M"):
        return raw[2:]
    return raw


def _normalize_operator_retry_symbol(value: str) -> str:
    """Normalize failed-entry instrument IDs to strategy logical symbols."""
    try:
        from strategies.shared.symbol_normalization import normalize_logical_symbol
    except ImportError:
        try:
            from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
        except ImportError:
            normalize_logical_symbol = _fallback_normalize_logical_symbol
    return normalize_logical_symbol(value)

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

# NT-AUDIT-P2-002 extraction #2 — dashboard HTML template lives in ui_assets.py
try:
    from .ui_assets import _get_dashboard_html, _get_dashboard_html_v2  # type: ignore
except ImportError:
    from ui_assets import _get_dashboard_html, _get_dashboard_html_v2  # type: ignore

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
        _init_pg_conn, _init_pg_conn_from_env, _probe_sqlite, _probe_pg,
        _fetch_realized_pnl_30d, _fetch_realized_pnl_today,
        _start_pool_watchdog,
    )
except ImportError:
    from pg_endpoints import (  # type: ignore
        _init_pg_conn, _init_pg_conn_from_env, _probe_sqlite, _probe_pg,
        _fetch_realized_pnl_30d, _fetch_realized_pnl_today,
        _start_pool_watchdog,
    )


# ── PostgreSQL connection (Phase 7 — optional) ────────────────────────────────
# Connected during lifespan startup. None when POSTGRES_DSN_FILE / POSTGRES_DSN
# env vars are absent or psycopg2 is not installed.
# All Phase 7 PG endpoints return HTTP 503 when pg_conn is None.
_pg_conn = None   # module-level; assigned once during lifespan
_pg_marketdata_conn = None  # independent pool for candles/candles_5m (optional)
_last_pg_poll_ok_ts: float = 0.0  # updated by _db_change_broadcaster on each successful full poll

# DP-44: Redis JTI revocation store (DB 1, isolated from NT-core MsgBus DB 0)
try:
    import redis as _redis_lib
    _REDIS_AVAILABLE = True
except ImportError:
    _redis_lib = None
    _REDIS_AVAILABLE = False

_redis_revoke: object = None   # redis.Redis, assigned in lifespan; None = fail-open
_REVOKE_PREFIX = "nui:revoked:"

def _require_authed(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """require_auth + JTI revocation check. Fail-open if Redis is unavailable."""
    payload = require_auth(credentials=credentials, session_token=session_token)
    jti = payload.get("jti")
    if jti and _redis_revoke is not None:
        try:
            if _redis_revoke.exists(f"{_REVOKE_PREFIX}{jti}"):
                raise HTTPException(status_code=401, detail="Token revoked")
        except HTTPException:
            raise
        except Exception as exc:
            log.warning(f"[auth] Redis revocation check failed (fail-open): {exc}")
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
# SSE  — thread-safe broadcast using call_soon_threadsafe (Fix 1)
# ─────────────────────────────────────────────────────────────────────────────

_event_loop: asyncio.AbstractEventLoop | None = None
_sse_queues: list[tuple[asyncio.Queue, asyncio.Queue]] = []  # (critical_q, bulk_q) per subscriber
_sse_lock   = threading.Lock()

CRITICAL_SSE_EVENTS = frozenset({
    "kill_switch_ack", "force_exit_ack", "halt_ack",
    "risk_state", "recon_alert",
})

# NT-AUDIT-P2-001 — SSE counters. All increments happen inside `_put`, which
# runs on the event loop (single-threaded), so writes are race-free. Readers
# (the metrics endpoint) take `_sse_lock` for an atomic snapshot.
_sse_metrics = {
    "broadcasts_total":            0,  # _broadcast_sse calls accepted by the loop
    "queue_drops_total":           0,  # individual put_nowait failures
    "subscribers_dropped_total":   0,  # subscriber queues evicted because full
}

# DP-36: SSE client registry — populated/cleared by sse_generator, read by admin endpoint
_sse_registry: dict = {"clients": [], "topics": {}}
_sse_registry_lock = threading.Lock()

# DP-37: monotonic event counter + bounded replay buffer for reconnect recovery
_sse_event_counter: int = 0          # incremented once per broadcast (on event loop)
_sse_replay_buffer: deque = deque(maxlen=200)  # last 200 events for Last-Event-ID replay
_SSE_RETRY_MS: int = 3000            # browser auto-reconnect delay (ms)

# NT-AUDIT-P2-001 — command reaper counters live in commands.py
# (imported above: _reaper_metrics_lock, _reaper_metrics)


def _broadcast_sse(event_type: str, payload: dict):
    """Thread-safe. Called from sync background threads."""
    if _event_loop is None:
        return
    msg = {"type": event_type, "payload": payload, "ts": time.time()}

    def _put():
        # DP-37: stamp a monotonic event ID and snapshot to replay buffer
        # before touching queues (single writer on event loop — no mutex needed).
        global _sse_event_counter
        _sse_event_counter += 1
        msg["eid"] = _sse_event_counter
        _sse_replay_buffer.append(dict(msg))
        with _sse_lock:
            for (crit_q, bulk_q) in list(_sse_queues):
                if msg.get("type") in CRITICAL_SSE_EVENTS:
                    try:
                        crit_q.put_nowait(msg)
                        _sse_metrics["broadcasts_total"] += 1
                    except asyncio.QueueFull:
                        log.error(f"[SSE] CRITICAL queue full — event {msg.get('type')} may be lost")
                        _sse_metrics["queue_drops_total"] += 1
                else:
                    try:
                        bulk_q.put_nowait(msg)
                        _sse_metrics["broadcasts_total"] += 1
                    except asyncio.QueueFull:
                        # Drop-oldest: remove front, append new
                        try:
                            bulk_q.get_nowait()
                            _sse_metrics["queue_drops_total"] += 1
                        except asyncio.QueueEmpty:
                            pass
                        try:
                            bulk_q.put_nowait(msg)
                        except asyncio.QueueFull:
                            pass

    _event_loop.call_soon_threadsafe(_put)


async def sse_generator(request: Request, strategy_filter: Optional[str] = None) -> AsyncGenerator[str, None]:
    # Cookie auth is verified in sse_stream before this generator is called.
    # DP-03: two-queue architecture — critical events use a small priority
    # queue (maxsize=50); bulk events use a large drop-oldest queue (maxsize=500).
    # DP-36: register each client in _sse_registry for admin monitoring.
    # DP-37: send retry directive + replay missed events via Last-Event-ID header.
    crit_q: asyncio.Queue = asyncio.Queue(maxsize=50)
    bulk_q: asyncio.Queue = asyncio.Queue(maxsize=500)
    client_id = f"{int(time.time() * 1000)}-{id(crit_q)}"
    client_info: dict = {
        "id":           client_id,
        "ip":           (request.client.host if request.client else ""),
        "ua":           request.headers.get("user-agent", "")[:120],
        "connected_at": time.time(),
        "sent":         0,
    }
    with _sse_lock:
        _sse_queues.append((crit_q, bulk_q))
    with _sse_registry_lock:
        _sse_registry["clients"].append(client_info)
    # DP-37: snapshot replay buffer BEFORE the first yield so that events
    # broadcast while the retry frame is in flight cannot be both replayed
    # AND delivered via the queue (duplicate-delivery race — audit Q3).
    # list() here is synchronous and no _put() can fire before the first yield.
    _replay_snapshot = list(_sse_replay_buffer)
    try:
        # DP-37: tell browser to wait _SSE_RETRY_MS ms before auto-reconnect
        yield f"retry: {_SSE_RETRY_MS}\n\n"

        # DP-37: replay events the client missed after a reconnect
        last_eid_hdr = request.headers.get("last-event-id", "").strip()
        if last_eid_hdr:
            try:
                last_eid = int(last_eid_hdr)
                for m in _replay_snapshot:
                    if m.get("eid", 0) <= last_eid:
                        continue
                    if strategy_filter:
                        pl = m.get("payload", {})
                        msid = pl.get("strategy_id") or pl.get("id")
                        if msid and msid != strategy_filter:
                            continue
                    eid = m.get("eid", 0)
                    event_type = str(m.get("type") or "message")
                    data_obj = m.get("payload", m)
                    client_info["sent"] += 1
                    yield f"id: {eid}\nevent: {event_type}\ndata: {json.dumps(data_obj)}\n\n"
            except (ValueError, TypeError):
                pass

        while True:
            if await request.is_disconnected():
                break
            msg = None
            # Drain critical first (non-blocking check)
            try:
                msg = crit_q.get_nowait()
            except asyncio.QueueEmpty:
                pass
            if msg is None:
                try:
                    msg = await asyncio.wait_for(bulk_q.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    # Try critical once more before emitting keepalive
                    try:
                        msg = crit_q.get_nowait()
                    except asyncio.QueueEmpty:
                        yield ": keepalive\n\n"
                        continue
            if msg is None:
                yield ": keepalive\n\n"
                continue
            # W4-004: Server-side strategy filter — skip events not matching
            # the requested strategy_id. Events without a strategy_id (e.g.
            # global broadcasts) always pass through.
            if strategy_filter:
                payload = msg.get("payload", {})
                sid = payload.get("strategy_id") or payload.get("id")
                if sid and sid != strategy_filter:
                    continue
            eid = msg.get("eid", 0)
            event_type = str(msg.get("type") or "message")
            data_obj = msg.get("payload", msg)
            client_info["sent"] += 1
            yield f"id: {eid}\nevent: {event_type}\ndata: {json.dumps(data_obj)}\n\n"
    finally:
        with _sse_lock:
            _sse_queues[:] = [(c, b) for (c, b) in _sse_queues if c is not crit_q]
        with _sse_registry_lock:
            _sse_registry["clients"][:] = [
                c for c in _sse_registry["clients"] if c.get("id") != client_id
            ]


# ─────────────────────────────────────────────────────────────────────────────
# Background threads
# ─────────────────────────────────────────────────────────────────────────────

def _heartbeat_monitor():
    """Mark strategies offline if heartbeat stales. Auto-expire pair locks."""
    while True:
        try:
            with get_db() as db:
                strategies = db.execute(
                    "SELECT id, display_name, last_heartbeat, status, poll_interval_s "
                    "FROM strategies WHERE status != 'offline'"
                ).fetchall()
                now = time.time()
                for s in strategies:
                    if not s["last_heartbeat"]:
                        continue
                    threshold = (s["poll_interval_s"] or 1800) * 2.5
                    elapsed   = now - s["last_heartbeat"]
                    if elapsed > threshold:
                        db.execute("UPDATE strategies SET status='offline' WHERE id=?", (s["id"],))
                        db.execute(
                            "INSERT INTO notification_events (strategy_id, event_type, payload, created_at) "
                            "VALUES (?,?,?,?)",
                            (s["id"], "strategy_down",
                             json.dumps({"strategy": s["display_name"], "minutes": int(elapsed / 60)}),
                             time.time())
                        )
                        db.execute(
                            "INSERT INTO nui_strategy_events (strategy_id, event, detail, ts) VALUES (?,?,?,?)",
                            (s["id"], "crashed",
                             f"No heartbeat for {int(elapsed/60)} min (threshold {int(threshold/60)} min)",
                             time.time())
                        )
                        _broadcast_sse("strategy_update", {"id": s["id"], "status": "offline"})

                # Fix 8: Auto-expire pair locks past locked_until
                db.execute(
                    "UPDATE pair_locks SET is_active=0 "
                    "WHERE is_active=1 AND locked_until < ?",
                    (time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),),
                )
                db.commit()
        except Exception as e:
            log.error(f"Heartbeat monitor error: {e}")
        time.sleep(30)


_last_trade_id  = 0
_last_log_id    = 0
_last_equity_id = 0  # Fix 7


def _db_change_broadcaster():
    # AL-P2-CTRL-001: All polling now via PostgreSQL (nui_logs, equity_snapshots).
    # W2-004: Trade polling from PG via pg_trades.fetch_trades_since().
    global _last_trade_id, _last_log_id, _last_equity_id, _last_pg_poll_ok_ts
    _initialized = False
    while True:
        try:
            with get_db() as conn:
                if not _initialized:
                    _last_trade_id  = pg_trades.max_trade_id()
                    row = conn.execute("SELECT MAX(id) FROM nui_logs").fetchone()
                    _last_log_id    = int(row[0] or 0) if row else 0
                    row = conn.execute("SELECT MAX(id) FROM equity_snapshots").fetchone()
                    _last_equity_id = int(row[0] or 0) if row else 0
                    _initialized = True

                # New trades from PG live_trades
                new_trades = pg_trades.fetch_trades_since(_last_trade_id)
                for t in new_trades:
                    _broadcast_sse("trade_update", t)
                    tid = t.get("id")
                    if tid is not None and tid > _last_trade_id:
                        _last_trade_id = tid

                # New logs from nui_logs
                new_logs = conn.execute(
                    "SELECT * FROM nui_logs WHERE id > ? ORDER BY id LIMIT 50",
                    (_last_log_id,),
                ).fetchall()
                for log_row in new_logs:
                    _broadcast_sse("log", dict(log_row))
                    _last_log_id = log_row["id"]

                # New equity snapshots
                new_equity = conn.execute(
                    "SELECT * FROM equity_snapshots WHERE id > ? ORDER BY id LIMIT 20",
                    (_last_equity_id,),
                ).fetchall()
                for e in new_equity:
                    _broadcast_sse("equity_update", dict(e))
                    _last_equity_id = e["id"]

                # All PG operations in this tick succeeded — advance health timestamp
                _last_pg_poll_ok_ts = time.time()

        except Exception as e:
            log.error(f"DB broadcaster error: {e}")
            _initialized = False
        time.sleep(2)


def _reap_stale_pg_commands() -> None:
    """Expire PG commands stuck in PENDING state for >24h every hour.

    Uses the module-level `_pg_conn` pool (initialised once during lifespan
    startup). Previously this loop called `_init_pg_conn()` on every tick,
    which built a fresh `ThreadedConnectionPool` per hour, AND then called
    `conn.cursor()` on the `_PGConnManager` wrapper — which has no such
    method, so the loop never actually expired anything (the AttributeError
    was caught by the broad except below and silently logged).
    """
    while True:
        time.sleep(3600)
        try:
            if _pg_conn is None:
                continue
            with _pg_conn.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE commands
                        SET state = 'EXPIRED',
                            processed_ts = NOW(),
                            result_msg = 'auto-expired: PENDING > 24h'
                        WHERE state = 'PENDING'
                          AND created_ts < NOW() - INTERVAL '24 hours'
                        """,
                    )
                    expired = cur.rowcount
                conn.commit()
            if expired:
                log.info(f"[cmd-reaper-pg] expired {expired} stale PENDING commands")
        except Exception as exc:
            log.warning(f"[cmd-reaper-pg] error: {exc}")


def _start_background_threads():
    try:
        from notifications import start_notification_dispatcher
        start_notification_dispatcher()
    except ImportError:
        log.warning("notifications.py not found — Telegram/Discord alerts disabled")
    threading.Thread(target=_heartbeat_monitor,        daemon=True, name="hb-monitor").start()
    threading.Thread(target=_db_change_broadcaster,    daemon=True, name="db-broadcaster").start()
    threading.Thread(target=_run_command_reaper,       daemon=True, name="cmd-reaper").start()
    threading.Thread(target=_reap_stale_pg_commands,   daemon=True, name="pg-cmd-reaper").start()

    # C9.9 uPnL stream — PG LISTEN subscriber + SSE fan-out (optional).
    # Pass _broadcast_sse as dependency injection — upnl_stream.py doesn't import manager.
    if _UPNL_STREAM_ENABLED:
        threading.Thread(target=_upnl_pg_subscriber, args=(_broadcast_sse,), daemon=True, name="upnl-sub").start()
        threading.Thread(target=_upnl_sse_flusher,   args=(_broadcast_sse,), daemon=True, name="upnl-flush").start()
        # INT-014: detect 'connected but silent' subscriber and force-reconnect
        threading.Thread(
            target=_upnl_subscriber_watchdog,
            args=(_broadcast_sse,),
            daemon=True, name="upnl-watchdog",
        ).start()
        log.info(
            f"uPnL stream fan-out enabled (flush_hz={_UPNL_FLUSH_HZ}, "
            f"channel={_UPNL_PG_CHANNEL})"
        )
    else:
        log.info("uPnL stream fan-out disabled via NAUTILUS_UI_UPNL_STREAM_ENABLED=false")
    log.info("Background threads started")


# ─────────────────────────────────────────────────────────────────────────────
# C9.9 uPnL stream — extracted to upnl_stream.py (NT-AUDIT-P2-002 #5, migrated to PG LISTEN)
# Constants, buffers, state, subscriber, flusher all imported above.
# ─────────────────────────────────────────────────────────────────────────────


# ─────────────────────────────────────────────────────────────────────────────
# App
# ─────────────────────────────────────────────────────────────────────────────

def _seed_nui_metadata_baseline() -> None:
    """INT-017: ensure key system metadata rows exist on a fresh deploy.

    The MetadataTab in the UI lists rows from `metadata WHERE strategy_id =
    '__system__'` plus a fixed allow-list of high-value keys. On a fresh
    install this query returns 0 rows because nothing has written them yet,
    leading to an empty tab and a broken UX hint that the manager isn't
    populating its state.

    This function inserts the baseline keys with safe defaults using
    `ON CONFLICT (strategy_id, key) DO NOTHING`, so re-runs preserve any
    operator-set values verbatim. Runtime transitions (kill_switch arm/disarm,
    schema upgrade, etc.) update these via existing write paths.
    """
    baseline = [
        ("schema_version",                "1.0"),
        ("kill_switch",                   "false"),
        ("maintenance_mode",              "false"),
        ("telegram_enabled",              "true"),
        ("market_direction",              "neutral"),
        ("portfolio_stats_interval_s",    "300"),
        ("regime_classify_interval_h",    "4"),
    ]
    try:
        with get_db() as db:
            for key, default in baseline:
                db.execute(
                    "INSERT INTO metadata (strategy_id, key, value, updated_at) "
                    "VALUES ('__system__', ?, ?, ?) "
                    "ON CONFLICT(strategy_id, key) DO NOTHING",
                    (key, default, time.time()),
                )
            db.commit()
        log.info(f"[seed] nui_metadata baseline ensured ({len(baseline)} keys)")
    except Exception as exc:
        # INT-017-FOLLOWUP (I-12): seed failure must be operator-visible, not
        # buried in a WARNING log. Write to nui_audit_log so the failure
        # appears in the Audit tab — the very surface the operator goes to
        # when something seems off.
        log.warning(f"[seed] nui_metadata seed failed (non-fatal): {exc}")
        try:
            _audit_v3(
                "seed_nui_metadata_failed",
                target="metadata",
                detail=f"{type(exc).__name__}: {exc}"[:500],
                actor="system",
            )
        except Exception:
            pass   # auditor itself failed — already logged above


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _event_loop, _pg_conn, _pg_marketdata_conn, _redis_revoke
    _event_loop = asyncio.get_event_loop()
    init_db()
    _pg_conn = _init_pg_conn()
    # DP-44: Redis revocation client — DB 1 (DB 0 is NT-core MsgBus)
    if _REDIS_AVAILABLE:
        try:
            _redis_revoke = _redis_lib.Redis(
                host=os.environ.get("REDIS_HOST", "nt-v3-redis"),
                port=int(os.environ.get("REDIS_PORT", 6379)),
                db=int(os.environ.get("REDIS_REVOKE_DB", 1)),
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            _redis_revoke.ping()
            log.info("[auth] Redis revocation store connected (DB 1)")
        except Exception as exc:
            log.warning(f"[auth] Redis revocation store unavailable — fail-open: {exc}")
            _redis_revoke = None
    _pg_marketdata_conn = _init_pg_conn_from_env(
        dsn_env="PG_MARKETDATA_DSN",
        dsn_file_env="PG_MARKETDATA_DSN_FILE",
        label="[PG-MD]",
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


def _write_audit_log_standalone(action: str, actor: str = "web_ui",
                                strategy_id: str = None, detail: str = "") -> None:
    """Fire-and-forget audit write for endpoints that don't hold an open get_db()."""
    try:
        with get_db() as db:
            _write_audit_log(db, time.time(), "web_ui", actor, strategy_id,
                             action, None, "success", detail)
    except Exception as exc:
        log.debug(f"[audit] standalone write failed: {exc}")


# ─────────────────────────────────────────────────────────────────────────────
# Auth endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/v1/token/login")
def login(body: dict, request: Request, response: Response):
    # Rate limit: max 5 attempts per IP per 5 minutes
    client_ip = request.client.host if request.client else "unknown"
    _check_login_rate_limit(client_ip)

    # SEC-02b: use hmac.compare_digest to prevent timing attacks
    provided = body.get("password", "")
    if not hmac.compare_digest(provided.encode(), UI_PASS.encode()):
        log.warning(f"[SEC] Failed login attempt from {client_ip}")
        raise HTTPException(401, "Wrong password")

    log.info(f"[SEC] Successful login from {client_ip}")
    access_token  = create_token({"sub": "admin"}, "access")
    refresh_token = create_token({"sub": "admin"}, "refresh")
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
        value    = refresh_token,
        httponly = True,
        samesite = "strict",
        secure   = _HTTPS,
        max_age  = _REFRESH_TOKEN_TTL,
        path     = _REFRESH_COOKIE_PATH,
    )
    return {
        "access_token":  access_token,
        "refresh_token": refresh_token,
    }


@app.post("/api/v1/token/refresh")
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


@app.post("/api/v1/token/logout")
def logout(
    request: Request,
    response: Response,
    _: dict = Depends(_require_authed),
    _csrf: None = Depends(require_csrf_token),
    refresh_cookie: Optional[str] = Cookie(default=None, alias=_REFRESH_COOKIE),
):
    """Invalidate the current session: revoke both JTIs in Redis, clear all cookies."""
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
    if _redis_revoke is not None:
        for jti, exp in tokens_to_revoke:
            try:
                ttl = max(1, int(exp - time.time()))
                _redis_revoke.setex(f"{_REVOKE_PREFIX}{jti}", ttl, "1")
            except Exception as exc:
                log.warning(f"[auth] Redis revoke write failed for jti={jti[:8]}…: {exc}")

    # Delete cookies with the exact paths they were set with (must match set paths)
    response.delete_cookie(_SESSION_COOKIE,  path="/")
    response.delete_cookie(_CSRF_COOKIE,     path="/")
    response.delete_cookie(_REFRESH_COOKIE,  path=_REFRESH_COOKIE_PATH)

    _write_audit_log_standalone("logout", actor=_.get("sub", "web_ui"))
    return {"ok": True}


# ─────────────────────────────────────────────────────────────────────────────
# Public endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/ping")
def ping():
    return {"status": "pong"}


@app.get("/api/v1/version")
def version():
    return {"version": API_VER}


@app.get("/api/v1/health")
def health():
    """Public liveness probe (no auth). Used by:
      * Docker HEALTHCHECK
      * External monitors / load balancers
      * Smoke tests

    Authoritative subsystem health snapshot is at /api/v1/admin/health
    (auth-gated, returns per-subsystem detail).
    """
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": API_VER,
    }


@app.get("/api/v1/healthz")
def healthz():
    """No-auth liveness + readiness probe. Used by Docker HEALTHCHECK.
    Returns 200 only when _db_change_broadcaster successfully polled PG
    within the last 30 seconds. Returns 503 when PG is unreachable or
    the broadcaster has stalled.
    """
    age = time.time() - _last_pg_poll_ok_ts
    if age >= 30:
        raise HTTPException(
            status_code=503,
            detail={"ok": False, "pg_poll_age_s": round(age, 1)},
        )
    return {"ok": True, "pg_poll_age_s": round(age, 1)}


@app.get("/api/v1/debug/msgbus")
def debug_msgbus():
    """AL-P3-MSGBUS-001: MessageBus subscription diagnostic.

    Returns the latest MSGBUS_DIAGNOSTIC payload published by each strategy's
    NUIBridgeActor (via pg_notify → PG events table). Gated on NAUTILUS_DEBUG=1.
    Strategies publish a snapshot on demand by calling get_msgbus_snapshot().
    """
    if not os.environ.get("NAUTILUS_DEBUG"):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Not found")
    if _pg_conn is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="PG unavailable")
    try:
        import json
        with _pg_conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT ON (payload->>'strategy_id')
                    payload->>'strategy_id' AS strategy_id,
                    payload,
                    created_at
                FROM events
                WHERE event_type = 'MSGBUS_DIAGNOSTIC'
                ORDER BY payload->>'strategy_id', created_at DESC
                """,
            )
            rows = cur.fetchall()
        return {
            "strategies": [
                {
                    "strategy_id": r[0],
                    "snapshot": r[1] if isinstance(r[1], dict) else json.loads(r[1] or "{}"),
                    "as_of": str(r[2]),
                }
                for r in rows
            ]
        }
    except Exception as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=str(exc))


# NT-AUDIT-P1-002 — subsystem probes extracted to pg_endpoints.py and upnl_stream.py
# _probe_sqlite, _probe_pg imported from pg_endpoints; _probe_pg_upnl from upnl_stream


@app.get("/api/v1/admin/health")
def admin_health(_=Depends(_require_authed)):
    """
    Aggregate subsystem health snapshot. Consumed by:
      * UI: polls every 10s to render the degraded-mode banner
      * Telegram /status: appends a degraded marker if ok=False

    Returns ``ok=False`` when ANY configured subsystem is unhealthy.
    Subsystems marked ``configured=False`` do not count toward overall
    status — they are intentionally disabled.
    """
    subsystems = {
        "sqlite": _probe_sqlite(),
        "pg":     _probe_pg(_pg_conn),
        "pg_upnl": _probe_pg_upnl(),
    }
    overall_ok = all(
        s["ok"] for s in subsystems.values() if s.get("configured", True)
    )
    return {
        "ts": time.time(),
        "ok": overall_ok,
        "subsystems": subsystems,
    }


# ─────────────────────────────────────────────────────────────────────────────
# INT-013B — PG pool diagnostics
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/admin/pool-stats")
def admin_pool_stats(_=Depends(_require_authed)):
    """Pool saturation snapshot. Consumed by Health page (INT-013F panel) and
    integration tests asserting the watchdog behaves under load."""
    if _pg_conn is None:
        return {"configured": False, "in_use": 0, "idle": 0, "max": 0, "saturation": 0.0}
    s = _pg_conn.stats()
    return {**s, "configured": True}


# ─────────────────────────────────────────────────────────────────────────────
# NT-AUDIT-P2-001 — control-plane metrics
#
# Surfaces the health of the command bus and the SSE fanout. Used to drive
# alerts when:
#   * the reaper hasn't run in much longer than its 300s interval
#   * the oldest pending command is older than the dispatch SLA
#   * a strategy has crashed mid-execution (oldest_processing > lease)
#   * SSE subscribers are getting evicted because consumers can't keep up
#
# Counters are in-memory and reset on manager restart. Alerts should be
# expressed as rates over a window, not absolute values.
# ─────────────────────────────────────────────────────────────────────────────


@app.get("/api/v1/admin/command_metrics")
def admin_command_metrics(_=Depends(_require_authed)):
    """
    Control-plane health snapshot.

    Fields:
      ts                          server epoch
      commands.counts             {pending, processing, done, failed}
      commands.oldest_pending_age_s     None if no pending rows
      commands.oldest_processing_age_s  None if no in-flight rows
      reaper.runs_total           successful sweeps since startup
      reaper.runs_failed          sweeps that raised
      reaper.reset_total          processing→pending rows reset cumulatively
      reaper.failed_total         processing→failed rows marked cumulatively
      reaper.last_run_ts          epoch of last sweep start (0 == never)
      reaper.last_error           repr of last sweep exception (or None)
      sse.broadcasts_total        broadcast envelopes accepted by event loop
      sse.queue_drops_total       per-subscriber put_nowait failures
      sse.subscribers_dropped_total   subscriber queues evicted (full)
      sse.subscribers_active      live subscriber count at snapshot time
    """
    cmd_breakdown = _query_command_status_breakdown()
    with _reaper_metrics_lock:
        reaper_snap = dict(_reaper_metrics)
    with _sse_lock:
        sse_snap = dict(_sse_metrics)
        sse_snap["subscribers_active"] = len(_sse_queues)
    return {
        "ts":       time.time(),
        "commands": cmd_breakdown,
        "reaper":   reaper_snap,
        "sse":      sse_snap,
    }


@app.get("/api/v1/admin/upnl_stream_metrics")
def upnl_stream_metrics(_=Depends(_require_authed)):
    """Live health of the C9.9 uPnL PG→SSE pipeline."""
    with _upnl_buffer_lock:
        buf_depth = len(_upnl_buffer)
        buf_keys = sorted(_upnl_buffer.keys())
    return {
        "enabled": _UPNL_STREAM_ENABLED,
        "flush_hz": _UPNL_FLUSH_HZ,
        "pg_channel": _UPNL_PG_CHANNEL,
        "buffer_depth": buf_depth,
        "buffer_strategies": buf_keys,
        "upnl_metrics": dict(_upnl_metrics),
        "event_stream_metrics": _probe_event_stream(),
    }


@app.get("/api/v1/admin/container-logs")
def get_container_logs(
    container: str,
    lines: int = 100,
    stderr: bool = True,
    _=Depends(_require_authed),
):
    """Fetch recent log lines from a container via docker-socket-proxy."""
    if not re.fullmatch(r"[a-zA-Z0-9_.\-]+", container):
        raise HTTPException(status_code=400, detail="invalid container name")

    docker_host = os.environ.get("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
    host = docker_host.removeprefix("tcp://")
    tail = min(max(1, lines), 500)
    url = (
        f"http://{host}/containers/{container}/logs"
        f"?stdout=1&stderr={'1' if stderr else '0'}&tail={tail}&timestamps=1"
    )

    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise HTTPException(status_code=404, detail=f"container '{container}' not found")
        raise HTTPException(status_code=502, detail=f"docker proxy error: {exc.code}")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"docker proxy unreachable: {exc}")

    # Docker multiplexed stream: 8-byte header per frame.
    # Byte 0: stream type (1=stdout, 2=stderr); bytes 4-7: frame payload size (big-endian uint32).
    log_lines: list[dict] = []
    offset = 0
    while offset + 8 <= len(raw):
        stream_type = raw[offset]
        frame_size = struct.unpack_from(">I", raw, offset + 4)[0]
        offset += 8
        if offset + frame_size > len(raw):
            break
        frame = raw[offset: offset + frame_size].decode("utf-8", errors="replace").rstrip("\n")
        offset += frame_size
        if frame:
            log_lines.append({
                "stream": "stderr" if stream_type == 2 else "stdout",
                "line": frame,
            })

    return {"container": container, "lines": log_lines, "count": len(log_lines)}


# ─────────────────────────────────────────────────────────────────────────────
# Strategies
# ─────────────────────────────────────────────────────────────────────────────

_NON_RUNNING_STRATEGY_STATES = {"offline", "stopped", "error", "halted", "paused", "faulted"}
_LIVE_TRADE_STALE_S = int(os.environ.get("NAUTILUS_UI_LIVE_TRADE_STALE_S", "21600") or "21600")


def _apply_unmanaged_status_for_stopped_strategies(
    open_trades: list[dict],
    strategy_rows: list[dict] | None = None,
) -> list[dict]:
    """Mark open positions as unmanaged when the owning strategy is not running."""
    if not open_trades:
        return open_trades

    if strategy_rows is not None:
        statuses = {
            str(row.get("id") or ""): str(row.get("status") or "").strip().lower()
            for row in strategy_rows
        }
    else:
        with get_db() as db:
            rows = db.execute("SELECT id, status FROM strategies").fetchall()
        statuses = {str(r["id"]): str(r["status"] or "").strip().lower() for r in rows}

    for trade in open_trades:
        sid = str(trade.get("strategy_id") or "")
        if not sid:
            continue
        state = statuses.get(sid, "")
        if state in _NON_RUNNING_STRATEGY_STATES and str(trade.get("status") or "").lower() == "open":
            trade["recon_status"] = "unmanaged"
            trade["recon_reason"] = f"strategy_{state}"
    return open_trades


def _parse_trade_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _normalize_trade_direction(value: str | None) -> str:
    raw = str(value or "").strip().lower()
    if raw in ("buy", "long"):
        return "long"
    if raw in ("sell", "short"):
        return "short"
    return raw


def _trade_qty(trade: dict) -> float:
    try:
        return abs(float(trade.get("amount") or 0.0))
    except Exception:
        return 0.0


def _filter_live_truth_open_trades(open_trades: list[dict]) -> list[dict]:
    """Reduce stale/duplicate open rows for dashboard live-truth rendering.

    - Drops rows stale beyond ``_LIVE_TRADE_STALE_S`` only when live price telemetry exists.
      (Spot/cash external holdings may have no per-position mark stream; keep those rows.)
    - Deduplicates to a single freshest row per (strategy_id, symbol, direction).
    """
    if not open_trades:
        return open_trades

    now_dt = datetime.now(timezone.utc)
    filtered: list[dict] = []

    for trade in open_trades:
        qty = _trade_qty(trade)
        # Drop ghost/tombstone rows that can linger after reconciliation close.
        # These pollute portfolio totals and duplicate strategy-owned positions.
        if qty <= 1e-9:
            continue

        last_px_dt = _parse_trade_ts(trade.get("last_price_ts"))
        entry_dt = _parse_trade_ts(trade.get("entry_time"))
        recon_dt = _parse_trade_ts(trade.get("recon_ts"))
        ref_dt = last_px_dt or entry_dt
        if ref_dt is None:
            continue
        has_live_price = (
            last_px_dt is not None
            or trade.get("last_price") is not None
            or trade.get("current_price") is not None
            or trade.get("unrealized_pnl") is not None
        )
        age_s = (now_dt - ref_dt).total_seconds()
        has_nt_position = bool(str(trade.get("nt_position_id") or "").strip())
        # Drop stale rows that have price telemetry, or that have neither live
        # price nor an NT position ID (orphan rows with no anchor to keep alive).
        if age_s > _LIVE_TRADE_STALE_S and (has_live_price or not has_nt_position):
            continue
        trade["_live_age_s"] = max(0.0, age_s)
        trade["_recon_ts"] = recon_dt.timestamp() if recon_dt is not None else -1.0
        trade["_has_nt_position_id"] = 1 if has_nt_position else 0
        trade["_has_live_price"] = 1 if has_live_price else 0
        trade["_qty"] = qty
        try:
            trade["_has_entry_price"] = 1 if float(trade.get("entry_price") or 0.0) > 0.0 else 0
        except Exception:
            trade["_has_entry_price"] = 0
        trade["_has_upnl"] = 1 if trade.get("unrealized_pnl") is not None else 0
        filtered.append(trade)

    def _rank(t: dict) -> tuple:
        return (
            t.get("_has_entry_price", 0),
            t.get("_has_upnl", 0),
            t.get("_recon_ts", -1.0),
            t.get("_has_nt_position_id", 0),
            t.get("_has_live_price", 0),
            t.get("_qty", 0.0),
            -t.get("_live_age_s", 1e18),
        )

    best: dict[tuple[str, str, str], tuple[dict, tuple]] = {}
    for trade in filtered:
        key = (
            str(trade.get("strategy_id") or ""),
            str(trade.get("symbol") or ""),
            _normalize_trade_direction(trade.get("direction")),
        )
        rank = _rank(trade)
        prev = best.get(key)
        if prev is None or rank > prev[1]:
            best[key] = (trade, rank)

    _scratch = ("_live_age_s", "_recon_ts", "_has_nt_position_id", "_has_live_price",
                 "_qty", "_has_entry_price", "_has_upnl")
    out = []
    for trade, _ in best.values():
        trade["direction"] = _normalize_trade_direction(trade.get("direction"))
        for k in _scratch:
            trade.pop(k, None)
        out.append(trade)
    return out

@app.get("/api/v1/strategies")
def list_strategies(_=Depends(_require_authed)):
    with get_db() as db:
        rows = db.execute("SELECT * FROM strategies ORDER BY registered_at").fetchall()
    now = time.time()
    return [_decorate_strategy_row(r, now=now) for r in rows]


@app.get("/api/v1/strategies/{sid}")
def get_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed)):
    with get_db() as db:
        row = db.execute("SELECT * FROM strategies WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, "Strategy not found")
    return _decorate_strategy_row(row)


# ─────────────────────────────────────────────────────────────────────────────
# Portfolio (aggregated across all strategies)
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/portfolio")
def get_portfolio(_=Depends(_require_authed)):
    with get_db() as db:
        now = time.time()
        strategies  = [_decorate_strategy_row(r, now=now) for r in db.execute("SELECT * FROM strategies").fetchall()]
        # W2-004: All trade reads from PG live_trades (authoritative).
        open_trades = pg_trades.fetch_open_trades()
        open_trades = _apply_unmanaged_status_for_stopped_strategies(open_trades, strategies)
        open_trades = _filter_live_truth_open_trades(open_trades)
        # NUI-03: single batched query instead of N+1 per-strategy queries
        # FIX-02: restrict to registered strategies only — prevents ghost equity
        #         from deregistered strategy IDs surfacing in portfolio totals
        equity = {}
        _eq_rows = db.execute("""
            SELECT e.strategy_id, e.equity, e.open_pnl, e.drawdown_pct
            FROM equity_snapshots e
            INNER JOIN (
                SELECT strategy_id, MAX(id) AS max_id
                FROM equity_snapshots
                WHERE strategy_id IN (SELECT id FROM strategies)
                GROUP BY strategy_id
            ) L ON e.id = L.max_id
        """).fetchall()
        for _er in _eq_rows:
            equity[_er["strategy_id"]] = dict(_er)
        for s in strategies:
            if s["id"] not in equity:
                equity[s["id"]] = {"equity": 0, "open_pnl": 0, "drawdown_pct": None}

    # UI truth: compute open PnL from authoritative open trade rows. This avoids
    # "0 open PnL" when equity_snapshots haven't been updated yet.
    open_pnl_by_strategy: dict[str, float] = {}
    for t in open_trades:
        sid = str(t.get("strategy_id") or "")
        if not sid:
            continue
        upnl = t.get("unrealized_pnl")
        try:
            upnl_f = float(upnl) if upnl is not None else 0.0
        except (TypeError, ValueError):
            upnl_f = 0.0
        open_pnl_by_strategy[sid] = open_pnl_by_strategy.get(sid, 0.0) + upnl_f

    for sid, snap in equity.items():
        snap["open_pnl"] = open_pnl_by_strategy.get(sid, 0.0)

    total_eq       = sum(v["equity"] or 0 for v in equity.values())
    total_open_pnl = sum(open_pnl_by_strategy.values())
    return {
        "strategies":     strategies,
        "open_trades":    open_trades,
        "equity":         equity,
        "total_equity":   total_eq,
        "total_open_pnl": total_open_pnl,
        "open_count":     len(open_trades),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Trades
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/strategies/{sid}/status")
def get_open_trades(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    """All open positions for a strategy. Equivalent to Freqtrade GET /status"""
    # W2-004: All trade reads from PG live_trades.
    rows = pg_trades.fetch_open_trades(sid)
    rows = _apply_unmanaged_status_for_stopped_strategies(rows)
    return _filter_live_truth_open_trades(rows)


@app.get("/api/v1/strategies/{sid}/trades")
def get_trades(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    status: str = Query("closed"),   # open | closed | all
    limit:  int = Query(500, ge=1, le=5000),   # FIX-06: cap unbounded limit
    offset: int = Query(0, ge=0),
    symbol: Optional[str] = None,
    direction: Optional[str] = None,
    _=Depends(_check_strategy_exists),
):
    # W2-004: All trade reads from PG live_trades.
    rows, total = pg_trades.fetch_trades(
        strategy_id=sid,
        status=status,
        limit=limit,
        offset=offset,
        symbol=symbol,
        direction=direction,
    )
    return {"trades": rows, "total": total, "offset": offset, "limit": limit}


@app.get("/api/v1/strategies/{sid}/trades/{trade_id}")
def get_trade(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: int, _=Depends(_require_authed)):
    # W2-004: All trade reads from PG live_trades.
    row = pg_trades.fetch_trade(sid, trade_id)
    if not row:
        raise HTTPException(404, "Trade not found")
    return row


@app.delete("/api/v1/strategies/{sid}/trades/{trade_id}")
def delete_trade(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: int, _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """
    DISABLED — returns HTTP 403.

    Direct DB-row deletion can corrupt the live trade ledger if called on an
    open position. Trade records are managed exclusively by the strategy runtime.
    Use force_exit to close a live position through the command channel instead.
    """
    raise HTTPException(
        status_code=403,
        detail=(
            "Direct trade deletion is disabled. "
            "Use POST /api/v1/strategies/{sid}/forceexit to close an open position."
        ),
    )


@app.post("/api/v1/strategies/{sid}/forceexit")
def force_exit(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: dict, _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """
    Equivalent to Freqtrade POST /forceexit
    body: {tradeid: int|"all", ordertype: str|null, amount: float|null, price: float|null}
    amount = actual position units for partial exit (not a fraction)

    Implementation notes:
      - tradeid='all' -> CLOSE_ALL durable command
      - tradeid=<id>  -> CLOSE_POSITION durable command (symbol required/resolved)
    """
    trade_id  = body.get("tradeid")
    ordertype = body.get("ordertype")
    amount    = body.get("amount")
    price     = body.get("price")
    symbol    = str(body.get("symbol") or "").strip().upper()
    allow_unmanaged = bool(body.get("allow_unmanaged", False))

    if (ordertype or "market").lower() == "limit":
        raise HTTPException(status_code=422, detail="limit ordertype not supported for force-exit; use market")

    def _audit_reject(detail: str) -> None:
        try:
            with get_db() as db:
                _write_audit_log(
                    db,
                    time.time(),
                    "web_ui",
                    "",
                    sid,
                    "force_exit",
                    json.dumps(body or {}),
                    result="failed",
                    detail=detail,
                    command_id=None,
                )
                db.commit()
        except Exception:
            pass

    if trade_id is None:
        _audit_reject("tradeid missing")
        raise HTTPException(400, "tradeid required (int or 'all')")

    if trade_id == "all":
        cmd_payload: dict[str, object] = {
            "ordertype": ordertype or "market",
        }
        if allow_unmanaged:
            cmd_payload["allow_unmanaged"] = True
        if price is not None:
            cmd_payload["price"] = price
        if amount is not None:
            cmd_payload["amount"] = amount
        command_result = submit_command(
            sid,
            {"action": "CLOSE_ALL", "payload": cmd_payload},
            _=_,
            _csrf=_csrf,
        )
        return {
            "result": "Exit command queued for all open trades.",
            "action": "CLOSE_ALL",
            "command": command_result,
        }

    # trade_id-specific close: resolve symbol from payload or live_trades row.
    trade_row = None
    trade_row_id = None
    try:
        trade_row_id = int(trade_id)
        trade_row = pg_trades.fetch_trade(sid, trade_row_id)
    except (TypeError, ValueError):
        trade_row_id = None
    if (
        trade_row
        and trade_row_id is not None
        and not str(trade_row.get("nt_position_id") or "").strip()
        and not allow_unmanaged
    ):
        _audit_reject("per-position force_exit rejected: unmanaged trade row (nt_position_id missing)")
        raise HTTPException(
            409,
            (
                "Per-position force_exit rejected: trade row is unmanaged "
                "(nt_position_id missing). Reconcile/match the live position first "
                "or close manually on venue."
            ),
        )
    if not symbol and trade_row:
        symbol = str(trade_row.get("symbol") or "").strip().upper()
    if not symbol:
        _audit_reject("per-position force_exit rejected: missing symbol (unresolvable tradeid)")
        raise HTTPException(
            422,
            "Per-position force_exit requires symbol (or a resolvable integer tradeid).",
        )

    cmd_payload = {
        "symbol": symbol,
        "tradeid": trade_id,
        "ordertype": ordertype or "market",
    }
    if trade_row_id is not None:
        cmd_payload["trade_row_id"] = trade_row_id
    if price is not None:
        cmd_payload["price"] = price
    if amount is not None:
        cmd_payload["amount"] = amount
    if allow_unmanaged:
        cmd_payload["allow_unmanaged"] = True

    command_result = submit_command(
        sid,
        {"action": "CLOSE_POSITION", "payload": cmd_payload},
        _=_,
        _csrf=_csrf,
    )
    return {
        "result": f"Exit command queued for {symbol}.",
        "action": "CLOSE_POSITION",
        "command": command_result,
    }


@app.post("/api/v1/strategies/{sid}/trades/{trade_id}/reconcile_closed")
def reconcile_trade_closed(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    trade_id: int,
    body: dict,
    _=Depends(_require_authed),
    _csrf=Depends(require_csrf_token),
):
    """
    Operator repair for orphan/stale PG rows after venue-history verification.

    This endpoint does not place orders. It only marks an already-verified open
    live_trades row closed when Binance account/order history proves the venue
    position is absent, closed, or below min-notional dust. The explicit
    confirm_venue_verified flag is required so accidental UI clicks cannot
    mutate the ledger.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    if not bool(body.get("confirm_venue_verified", False)):
        raise HTTPException(
            status_code=409,
            detail="confirm_venue_verified=true required after Binance history/account verification",
        )

    resolution = str(body.get("resolution") or "").strip().lower()
    allowed = {
        "venue_absent_closed",
        "venue_order_history_closed",
        "dust_below_min_notional",
    }
    if resolution not in allowed:
        raise HTTPException(status_code=422, detail=f"resolution must be one of {sorted(allowed)}")

    trade = pg_trades.fetch_trade(sid, int(trade_id))
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")
    if str(trade.get("status") or "").lower() != "open":
        raise HTTPException(status_code=409, detail="Only open trade rows can be reconciled closed")

    exit_price = body.get("exit_price")
    if exit_price is None:
        exit_price = trade.get("current_price") or trade.get("entry_price")
    try:
        exit_price_f = float(exit_price) if exit_price is not None else None
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="exit_price must be numeric when supplied")
    if exit_price_f is not None and exit_price_f <= 0.0:
        exit_price_f = None

    evidence = {
        "resolution": resolution,
        "symbol": trade.get("symbol"),
        "operator_note": str(body.get("note") or "")[:500],
        "venue_order_id": str(body.get("venue_order_id") or "")[:120],
        "venue_trade_id": str(body.get("venue_trade_id") or "")[:120],
    }

    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    UPDATE live_trades
                       SET status = 'closed',
                           exit_ts = COALESCE(exit_ts, NOW()),
                           exit_price = COALESCE(%s, exit_price, current_price, entry_price),
                           reason = %s,
                           recon_status = %s,
                           recon_ts = NOW(),
                           pnl_usdt = COALESCE(
                               pnl_usdt,
                               CASE
                                 WHEN COALESCE(%s, exit_price, current_price, entry_price) IS NOT NULL
                                  AND entry_price IS NOT NULL
                                  AND qty IS NOT NULL
                                  AND entry_price > 0
                                  AND COALESCE(%s, exit_price, current_price, entry_price) > 0
                                  AND qty > 0
                                 THEN (
                                   (COALESCE(%s, exit_price, current_price, entry_price) - entry_price) * qty *
                                   CASE
                                     WHEN lower(COALESCE(direction, CASE WHEN pos_dir < 0 THEN 'short' ELSE 'long' END)) = 'short'
                                     THEN -1 ELSE 1
                                   END
                                 ) - COALESCE(fee_usdt, 0)
                                 ELSE pnl_usdt
                               END
                           )
                     WHERE id = %s
                       AND strategy_id = %s
                       AND status = 'open'
                     RETURNING id, symbol, status, exit_price, pnl_usdt, reason, recon_status
                    """,
                    (
                        exit_price_f,
                        f"operator_reconcile_{resolution}",
                        resolution,
                        exit_price_f,
                        exit_price_f,
                        exit_price_f,
                        int(trade_id),
                        sid,
                    ),
                )
                updated = cur.fetchone()
                if not updated:
                    raise HTTPException(status_code=409, detail="No open row updated")
                try:
                    cur.execute(
                        """
                        INSERT INTO audit_log (ts, actor, action, resource, details)
                        VALUES (NOW(), %s, %s, %s, %s)
                        """,
                        (
                            "web_ui",
                            "reconcile_trade_closed",
                            f"live_trades:{trade_id}",
                            json.dumps(evidence),
                        ),
                    )
                except Exception as audit_exc:
                    log.warning(f"[RECONCILE] PG audit write failed for trade {trade_id}: {audit_exc}")
            pg_conn.commit()
        return {"ok": True, "trade": dict(updated), "evidence": evidence}
    except HTTPException:
        raise
    except Exception as exc:
        log.error(f"[RECONCILE] close repair failed sid={sid} trade_id={trade_id}: {exc}")
        raise HTTPException(status_code=500, detail="Trade reconcile update failed")


@app.delete("/api/v1/strategies/{sid}/trades/{trade_id}/open-order")
def cancel_open_order(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: int, _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Cancel pending entry/exit order without closing the position. W2-004: PG check."""
    row = pg_trades.fetch_trade(sid, trade_id)
    if not row or row.get("status") != "open":
        raise HTTPException(404, "Trade not found or not open")
    _queue_command(sid, "cancel_order", {"trade_id": trade_id})
    return {"result": f"Cancel order command queued for trade {trade_id}."}


@app.post("/api/v1/strategies/{sid}/trades/{trade_id}/reload")
def reload_trade(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: int, _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Reload trade state from exchange."""
    _queue_command(sid, "reload_trade", {"trade_id": trade_id})
    return {"result": f"Reload command queued for trade {trade_id}."}


# ─────────────────────────────────────────────────────────────────────────────
# Analytics
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/strategies/{sid}/profit")
def get_profit(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    # W2-004: All trade reads from PG live_trades.
    closed = pg_trades.fetch_closed_pnl_series(sid)
    open_cnt = pg_trades.open_trade_count(sid)

    if not closed:
        return {
            "trade_count": 0, "closed_count": 0, "open_count": open_cnt,
            "profit_today": 0.0, "profit_today_realized": 0.0,
            "profit_7d": 0.0, "profit_mtd": 0.0,
        }

    pnls    = [r["pnl_pct"] for r in closed if r["pnl_pct"] is not None]
    pnl_abs = [r["pnl_abs"] for r in closed if r["pnl_abs"] is not None]
    wins    = [p for p in pnls if p > 0]
    holds   = [r["hold_bars"] for r in closed if r["hold_bars"]]

    # Max drawdown from cumulative equity
    cumsum, peak, max_dd = 0.0, 0.0, 0.0
    for p in (r["pnl_abs"] or 0 for r in closed):
        cumsum += p
        peak    = max(peak, cumsum)
        max_dd  = min(max_dd, cumsum - peak)

    avg_pnl = sum(pnls) / len(pnls) if pnls else 0

    # NUI-01: annualized Sharpe from monthly returns * sqrt(12)
    _monthly_map: dict = defaultdict(list)
    for _t in closed:
        _mk = (_t["exit_time"] or "")[:7]
        if _mk and _t["pnl_pct"] is not None:
            _monthly_map[_mk].append(_t["pnl_pct"])
    _monthly_rets = [sum(v) for v in _monthly_map.values()]
    if len(_monthly_rets) >= 2:
        _m_mean = statistics.mean(_monthly_rets)
        _m_std  = statistics.stdev(_monthly_rets)
        sharpe  = (_m_mean / _m_std * (12 ** 0.5)) if _m_std > 0 else 0.0
    else:
        sharpe = 0.0

    # PERIOD-PNL 2026-04-26: bucket pnl_abs by exit time so the dashboard's
    # PnL today / 7d / MTD tiles populate. Frontend already reads these
    # field names — they were just missing from the response.
    today_start_utc = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    seven_d_ago     = (datetime.utcnow() - timedelta(days=7)).isoformat()
    mtd_start_utc   = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
    profit_today = sum((r["pnl_abs"] or 0) for r in closed if (r.get("exit_time") or "") >= today_start_utc)
    profit_7d    = sum((r["pnl_abs"] or 0) for r in closed if (r.get("exit_time") or "") >= seven_d_ago)
    profit_mtd   = sum((r["pnl_abs"] or 0) for r in closed if (r.get("exit_time") or "") >= mtd_start_utc)

    # Calmar ratio = annualised return / |max drawdown|
    _ann_ret = statistics.mean(_monthly_rets) * 12 if _monthly_rets else 0.0
    calmar   = round(_ann_ret / abs(max_dd), 3) if max_dd < 0 else 0.0

    return {
        "trade_count":      len(pnls),
        "closed_count":     len(pnls),
        "open_count":       open_cnt,
        "win_count":        len(wins),
        "loss_count":       len(pnls) - len(wins),
        "win_rate":         len(wins) / len(pnls) if pnls else 0,
        "avg_profit_pct":   avg_pnl,
        "total_profit_abs": sum(pnl_abs) if pnl_abs else 0,
        "max_profit_pct":   max(pnls) if pnls else 0,
        "max_loss_pct":     min(pnls) if pnls else 0,
        "max_drawdown_abs": max_dd,
        "max_drawdown":     round(max_dd, 2),   # alias read by frontend
        "avg_hold_bars":    sum(holds) / len(holds) if holds else 0,
        "sharpe":           round(sharpe, 3),
        "calmar":           calmar,
        "best_pair":        _best_pair(closed),
        "worst_pair":       _worst_pair(closed),
        # Frontend strategies-table aliases (drive PnL today / 7d / MTD tiles).
        "profit_today":           round(profit_today, 4),
        "profit_today_realized":  round(profit_today, 4),
        "profit_7d":              round(profit_7d, 4),
        "profit_mtd":             round(profit_mtd, 4),
    }


def _best_pair(rows):
    totals: dict[str, float] = defaultdict(float)
    for r in rows:
        if r["pnl_pct"]:
            totals[r["symbol"]] += r["pnl_pct"]
    return max(totals, key=totals.get) if totals else None


def _worst_pair(rows):
    totals: dict[str, float] = defaultdict(float)
    for r in rows:
        if r["pnl_pct"]:
            totals[r["symbol"]] += r["pnl_pct"]
    return min(totals, key=totals.get) if totals else None


@app.get("/api/v1/strategies/{sid}/profit_all")
def get_profit_all(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    """Profit split by direction (long vs short). W2-004: PG-backed."""
    return pg_trades.profit_by_direction(sid)


@app.get("/api/v1/strategies/{sid}/stats")
def get_stats(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    """Exit reason breakdown. W2-004: PG-backed."""
    return {"exit_reasons": pg_trades.exit_reason_stats(sid)}


@app.get("/api/v1/strategies/{sid}/performance")
def get_performance(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    """Per-pair performance. W2-004: PG-backed unconditionally."""
    return pg_trades.perf_by_symbol(sid)


@app.get("/api/v1/strategies/{sid}/entries")
def get_entries(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], pair: Optional[str] = None, _=Depends(_check_strategy_exists)):
    """Entry tag performance. W2-004: PG-backed unconditionally."""
    return pg_trades.perf_by_entry_tag(sid, pair)


@app.get("/api/v1/strategies/{sid}/exits")
def get_exits(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], pair: Optional[str] = None, _=Depends(_check_strategy_exists)):
    """Exit reason performance. W2-004: PG-backed unconditionally."""
    return pg_trades.perf_by_exit_reason(sid, pair)


@app.get("/api/v1/strategies/{sid}/mix_tags")
def get_mix_tags(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], pair: Optional[str] = None, _=Depends(_check_strategy_exists)):
    """Entry x exit combo stats. W2-004: PG-backed unconditionally."""
    return pg_trades.perf_by_mix_tags(sid, pair)


@app.get("/api/v1/strategies/{sid}/daily")
def get_daily(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], timescale: int = Query(7, ge=1), _=Depends(_check_strategy_exists)):
    """W2-004: Daily PnL from PG (replaces SQLite strftime group-by)."""
    cutoff = time.time() - timescale * 86400
    return {"data": pg_trades.daily_pnl(sid, cutoff), "timescale": timescale}


@app.get("/api/v1/strategies/{sid}/weekly")
def get_weekly(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], timescale: int = Query(4, ge=1), _=Depends(_check_strategy_exists)):
    """W2-004: Weekly PnL from PG."""
    cutoff = time.time() - timescale * 7 * 86400
    return {"data": pg_trades.weekly_pnl(sid, cutoff), "timescale": timescale}


@app.get("/api/v1/strategies/{sid}/monthly")
def get_monthly(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], timescale: int = Query(3, ge=1), _=Depends(_check_strategy_exists)):
    """W2-004: Monthly PnL from PG."""
    cutoff = time.time() - timescale * 30 * 86400
    return {"data": pg_trades.monthly_pnl(sid, cutoff), "timescale": timescale}


EQUITY_RANGE_MAP = {
    "1D": ("hour",  "NOW() - INTERVAL '1 day'"),
    "1W": ("day",   "NOW() - INTERVAL '7 days'"),
    "1M": ("day",   "NOW() - INTERVAL '30 days'"),
    "3M": ("week",  "NOW() - INTERVAL '90 days'"),
    "1Y": ("month", "NOW() - INTERVAL '365 days'"),
}


@app.get("/api/v1/strategies/{sid}/equity")
def get_equity(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    range: Optional[str] = Query(None),
    limit: int = Query(500, ge=1, le=10000),
    _=Depends(_check_strategy_exists),
):
    if _pg_conn is None:
        # Fallback to SQLite raw path when PG unavailable
        with get_db() as db:
            rows = db.execute(
                "SELECT ts, equity FROM equity_snapshots WHERE strategy_id=? ORDER BY ts DESC LIMIT ?",
                (sid, limit)
            ).fetchall()
        return {"snapshots": list(reversed([{"ts": r["ts"], "equity": r["equity"]} for r in rows]))}

    if range in EQUITY_RANGE_MAP:
        trunc, cutoff = EQUITY_RANGE_MAP[range]
        # Whitelist trunc to prevent SQL injection if EQUITY_RANGE_MAP is ever extended.
        if trunc not in {"hour", "day", "week", "month"}:
            raise HTTPException(500, "Invalid trunc value in EQUITY_RANGE_MAP")
        sql = f"""
            SELECT
              EXTRACT(EPOCH FROM
                DATE_TRUNC('{trunc}', TO_TIMESTAMP(ts) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
              ) AS ts,
              AVG(equity) AS equity
            FROM equity_snapshots
            WHERE strategy_id = %s
              AND TO_TIMESTAMP(ts) AT TIME ZONE 'UTC' > {cutoff}
            GROUP BY DATE_TRUNC('{trunc}', TO_TIMESTAMP(ts) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
            ORDER BY 1 ASC
        """
        with _pg_conn.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (sid,))
                rows = cur.fetchall()
        return {"snapshots": [{"ts": float(r[0]), "equity": float(r[1])} for r in rows if r[0] is not None]}
    elif range == "All":
        sql = """
            SELECT
              EXTRACT(EPOCH FROM
                DATE_TRUNC('day', TO_TIMESTAMP(ts) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
              ) AS ts,
              AVG(equity) AS equity
            FROM equity_snapshots
            WHERE strategy_id = %s
            GROUP BY DATE_TRUNC('day', TO_TIMESTAMP(ts) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
            ORDER BY 1 ASC
        """
        with _pg_conn.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (sid,))
                rows = cur.fetchall()
        return {"snapshots": [{"ts": float(r[0]), "equity": float(r[1])} for r in rows if r[0] is not None]}
    else:
        # Raw path (no range) — used by fetchAllData for sparklines
        with _pg_conn.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT ts, equity FROM equity_snapshots WHERE strategy_id = %s ORDER BY ts DESC LIMIT %s",
                    (sid, limit),
                )
                rows = cur.fetchall()
        return {"snapshots": list(reversed([{"ts": float(r[0]), "equity": float(r[1])} for r in rows]))}


@app.get("/api/v1/strategies/{sid}/count")
def get_count(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    """Open trade count vs configured max. W2-004: PG-backed open count."""
    current = pg_trades.open_trade_count(sid)
    with get_db() as db:
        max_long  = db.execute(
            "SELECT value FROM metadata WHERE strategy_id=? AND key='config_max_long'", (sid,)
        ).fetchone()
        max_short = db.execute(
            "SELECT value FROM metadata WHERE strategy_id=? AND key='config_max_short'", (sid,)
        ).fetchone()
    ml = int(max_long["value"]) if max_long else None
    ms = int(max_short["value"]) if max_short else None
    return {
        "current":   current,
        "max_long":  ml,
        "max_short": ms,
        "max_total": (ml or 0) + (ms or 0) if (ml or ms) else None,
    }


@app.get("/api/v1/strategies/{sid}/balance")
def get_balance(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    """Strategy equity. Equivalent to Freqtrade GET /balance"""
    with get_db() as db:
        snap = db.execute(
            "SELECT equity, open_pnl, drawdown_pct, open_positions, ts "
            "FROM equity_snapshots WHERE strategy_id=? ORDER BY ts DESC LIMIT 1",
            (sid,)
        ).fetchone()
        s = db.execute("SELECT status, mode FROM strategies WHERE id=?", (sid,)).fetchone()
    if not snap:
        return {"equity": 0, "open_pnl": 0, "mode": "dry", "note": "no equity data yet"}
    return {
        "equity":         snap["equity"],
        "open_pnl":       snap["open_pnl"] or 0,
        "total":          (snap["equity"] or 0) + (snap["open_pnl"] or 0),
        "drawdown_pct":   snap["drawdown_pct"],
        "open_positions": snap["open_positions"],
        "mode":           s["mode"] if s else "dry",
        "last_updated":   snap["ts"],
    }


@app.get("/api/v1/comparison")
def get_comparison(_=Depends(_require_authed)):
    """Cross-strategy performance comparison. W2-004: PG-backed trade reads."""
    with get_db() as db:
        strategies = [dict(r) for r in db.execute("SELECT * FROM strategies").fetchall()]
        result = []
        sids = [s["id"] for s in strategies]
        pg_summary = pg_trades.summary_stats(sids)
        for s in strategies:
            sid  = s["id"]
            summary = pg_summary.get(sid, {})
            pnls = summary.get("pnl_pcts", [])
            wins = summary.get("wins", 0)
            avg_pnl = (sum(pnls) / len(pnls)) if pnls else 0.0
            snap = db.execute(
                "SELECT equity, drawdown_pct FROM equity_snapshots "
                "WHERE strategy_id=? ORDER BY ts DESC LIMIT 1", (sid,)
            ).fetchone()

            # NUI-01: annualized Sharpe from monthly returns * sqrt(12)
            closed = pg_trades.fetch_closed_pnl_series(sid)
            _cmp_monthly: dict = defaultdict(list)
            for _r in closed:
                _mk = (_r["exit_time"] or "")[:7]
                if _mk and _r["pnl_pct"] is not None:
                    _cmp_monthly[_mk].append(_r["pnl_pct"])
            _cmp_rets = [sum(v) for v in _cmp_monthly.values()]
            if len(_cmp_rets) >= 2:
                _cm_mean = statistics.mean(_cmp_rets)
                _cm_std  = statistics.stdev(_cmp_rets)
                sharpe   = (_cm_mean / _cm_std * (12 ** 0.5)) if _cm_std > 0 else 0.0
            else:
                sharpe = 0.0

            result.append({
                "strategy_id":  sid,
                "display_name": s["display_name"],
                "status":       s["status"],
                "mode":         s["mode"],
                "trade_count":  len(pnls),
                "win_rate":     wins / len(pnls) if pnls else 0,
                "avg_pnl":      avg_pnl,
                "sharpe":       round(sharpe, 3),
                "equity":       snap["equity"] if snap else None,
                "drawdown_pct": snap["drawdown_pct"] if snap else None,
            })
    return sorted(result, key=lambda x: x["sharpe"] or 0, reverse=True)


# ─────────────────────────────────────────────────────────────────────────────
# Strategy info & health
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/strategies/{sid}/health")
def get_health(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed)):
    with get_db() as db:
        row = db.execute(
            "SELECT status, last_heartbeat, poll_interval_s, last_data_ts, data_interval_s, registered_at "
            "FROM strategies WHERE id=?",
            (sid,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Strategy not found")
    return _derive_strategy_health(row)


@app.get("/api/v1/strategies/{sid}/data_flow_health")
def get_data_flow_health(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    fresh_window_secs: int = Query(60, ge=5, le=3600),
    _=Depends(_check_strategy_exists),
):
    """Per-strategy mark/trade-tick freshness summary derived from
    live_trades.last_price_ts. Used by the NUI 'Data flow health' tile to
    tell the operator whether the bridge actor's price-persist pipeline is
    actually delivering for every open position.
    """
    return pg_trades.data_flow_health(sid, fresh_window_secs=fresh_window_secs)


@app.get("/api/v1/strategies/{sid}/metadata")
def get_metadata(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    with get_db() as db:
        rows = db.execute(
            "SELECT key, value, updated_at FROM metadata WHERE strategy_id=?", (sid,)
        ).fetchall()
    return {r["key"]: {"value": r["value"], "updated_at": r["updated_at"]} for r in rows}


@app.get("/api/v1/strategies/{sid}/metadata_schema")
def get_metadata_schema(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    """
    Return UI rendering hints for this strategy's metadata keys.
    Stored by NautilusUIClient.declare_metadata_schema() at startup.
    Used by the dashboard for schema-driven metadata rendering (V11.3).
    Returns {} if schema has not been declared.
    """
    import json as _json
    with get_db() as db:
        row = db.execute(
            "SELECT value FROM metadata WHERE strategy_id=? AND key='_schema'",
            (sid,),
        ).fetchone()
    if not row:
        return {}
    try:
        return _json.loads(row["value"])
    except Exception:
        return {}


@app.get("/api/v1/strategies/{sid}/show_config")
def show_config(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    """Running config. Equivalent to Freqtrade GET /show_config"""
    with get_db() as db:
        rows = db.execute(
            "SELECT key, value FROM metadata WHERE strategy_id=? AND key LIKE 'config_%'", (sid,)
        ).fetchall()
    return {r["key"].replace("config_", "", 1): r["value"] for r in rows}


# ─────────────────────────────────────────────────────────────────────────────
# Logs
# ─────────────────────────────────────────────────────────────────────────────

_LOG_LEVELS = {"ALL", "INFO", "WARN", "WARNING", "ERROR", "DEBUG"}

@app.get("/api/v1/logs")
def get_logs_combined(
    limit:  int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    level: Optional[str] = Query(None),
    _=Depends(_require_authed),
):
    """Item 46/48: aggregate log feed for the Live logs panel.

    The panel previously relied entirely on SSE pushes which arrive only
    AFTER mount, so navigating into the page from cold or refreshing
    showed an empty buffer until the next strategy heartbeat. Returning
    the most recent N rows here lets the frontend seed the buffer at
    mount time so historical context is preserved across navigation.
    """
    if level is not None and level.upper() not in _LOG_LEVELS:
        raise HTTPException(422, f"Invalid level '{level}'. Valid: {sorted(_LOG_LEVELS)}")
    sql    = "SELECT id, strategy_id, ts, level, message FROM nui_logs"
    params: list = []
    if level and level.upper() not in ("ALL", ""):
        sql += " WHERE level=?"
        params.append(level.upper())
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with get_db() as db:
        rows = db.execute(sql, params).fetchall()
    return {"logs": [dict(r) for r in rows], "log_count": len(rows)}


@app.get("/api/v1/strategies/{sid}/logs")
def get_logs(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    limit:  int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    level: Optional[str] = Query(None),
    _=Depends(_check_strategy_exists),
):
    if level is not None and level.upper() not in _LOG_LEVELS:
        raise HTTPException(422, f"Invalid level '{level}'. Valid: {sorted(_LOG_LEVELS)}")
    sql    = "SELECT ts, level, message FROM nui_logs WHERE strategy_id=?"
    params: list = [sid]
    if level and level.upper() not in ("ALL", ""):
        sql += " AND level=?"
        params.append(level.upper())
    sql += " ORDER BY ts DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with get_db() as db:
        rows = db.execute(sql, params).fetchall()
    return {"logs": list(reversed([dict(r) for r in rows])), "log_count": len(rows)}


# ─────────────────────────────────────────────────────────────────────────────
# Bot control commands
# ─────────────────────────────────────────────────────────────────────────────

# NT-AUDIT-P2-002 extraction #4 — command bus logic extracted to commands.py
# _queue_command, _write_audit_log, _run_command_reaper,
# _strategy_capability_enabled all imported above.


@app.post("/api/v1/strategies/{sid}/start")
def start_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    return _queue_command(sid, "start", {})


@app.post("/api/v1/strategies/{sid}/stop")
def stop_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Stop the strategy. Docker restart: unless-stopped will auto-restart the container."""
    if not _strategy_capability_enabled(sid, "cap_cooperative_stop"):
        raise HTTPException(409, "Unsupported: cap_cooperative_stop not enabled for this strategy")
    return _queue_command(sid, "stop", {})


@app.post("/api/v1/strategies/{sid}/pause")
def pause_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Pause new entries; keep managing exits. Equivalent to Freqtrade POST /pause"""
    if not _strategy_capability_enabled(sid, "cap_pause_entries"):
        raise HTTPException(409, "Unsupported: cap_pause_entries not enabled for this strategy")
    return _queue_command(sid, "pause", {})


@app.post("/api/v1/strategies/{sid}/resume")
def resume_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    if not _strategy_capability_enabled(sid, "cap_pause_entries"):
        raise HTTPException(409, "Unsupported: cap_pause_entries not enabled for this strategy")
    return _queue_command(sid, "resume", {})


@app.post("/api/v1/strategies/{sid}/reload_config")
def reload_config_cmd(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    return _queue_command(sid, "reload_config", {})


@app.post("/api/v1/strategies/{sid}/reset_halt")
def reset_halt_cmd(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Reset the circuit-breaker halt flag so the strategy resumes new entries.

    The circuit breaker fires automatically when drawdown from peak exceeds
    max_drawdown_halt (default -25%). It auto-resets when drawdown recovers
    above half the halt threshold (-12.5%). This endpoint provides an operator
    override to force-reset the halt immediately, e.g. after investigating the
    drawdown and deciding to resume manually.
    """
    if not _strategy_capability_enabled(sid, "cap_reset_halt"):
        raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")
    return _queue_command(sid, "reset_halt", {})


@app.post("/api/v1/risk/set-state")
def set_risk_state_cmd(body: dict, _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Set strategy RiskEngine state to ACTIVE/REDUCING/HALTED via command bus."""
    sid = str(body.get("strategy_id", "") or "").strip()
    target = str(body.get("state", "") or "").strip().upper()
    if not sid:
        raise HTTPException(400, "strategy_id is required")
    if target not in {"ACTIVE", "REDUCING", "HALTED"}:
        raise HTTPException(422, "state must be one of ACTIVE | REDUCING | HALTED")
    if target != "HALTED" and not _strategy_capability_enabled(sid, "cap_reset_halt"):
        raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")
    return _queue_command(sid, "set_risk_state", {"state": target})


@app.post("/api/v1/kill-switch")
def kill_switch_atomic(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Fleet-wide atomic halt — 1 connection, 1 commit, O(1) at any fleet size.

    Reads strategy list from DB (not stale client-side array). All-or-nothing:
    if PG fails mid-insert, transaction rolls back, HTTP 500 returned.
    """
    now = time.time()
    with get_db() as db:  # auto-commits on clean exit
        sids = [r["id"] for r in db.execute("SELECT id FROM strategies").fetchall() if r["id"]]
        if not sids:
            return {"halted": [], "count": 0, "warning": "no_strategies_registered"}
        db.executemany(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status) "
            "VALUES (?,?,?,?,?)",
            [(sid, "set_risk_state", json.dumps({"state": "HALTED"}), now, "pending")
             for sid in sids],
        )
        _write_audit_log(
            db, now, _.get("sub", "web_ui"), "web_ui", None, "kill_switch",
            json.dumps({"strategies": sids, "count": len(sids)}), "success",
        )
    _broadcast_sse("kill_switch_ack", {"halted": sids, "count": len(sids)})
    return {"halted": sids, "count": len(sids)}


# ─────────────────────────────────────────────────────────────────────────────
# Pair locks
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/strategies/{sid}/locks")
def get_locks(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_check_strategy_exists)):
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM pair_locks WHERE strategy_id=? AND is_active=1 ORDER BY created_at DESC",
            (sid,)
        ).fetchall()
    return {"locks": [dict(r) for r in rows], "lock_count": len(rows)}


class AddLockRequest(BaseModel):
    pair: str
    until: str
    reason: str = "manual"
    side: str = "both"


@app.post("/api/v1/strategies/{sid}/locks", status_code=201)
def add_lock(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: AddLockRequest, _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    if not _strategy_capability_enabled(sid, "cap_pair_locks"):
        raise HTTPException(409, "Unsupported: cap_pair_locks not enabled for this strategy")
    pair = body.pair.strip().upper()
    # Normalize common venue suffixes so locks match strategy logical symbols.
    if "USDT" in pair:
        pair = pair.split("USDT")[0]
    if "-" in pair:
        pair = pair.split("-")[0]
    with get_db() as db:
        # DP-35: deactivate any existing active lock for this strategy+pair before
        # inserting — gives upsert semantics so re-locking doesn't accumulate rows.
        db.execute(
            "UPDATE pair_locks SET is_active=0 WHERE strategy_id=? AND pair=? AND is_active=1",
            (sid, pair),
        )
        db.execute(
            "INSERT INTO pair_locks (strategy_id, pair, locked_until, reason, side, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (sid, pair, body.until, body.reason, body.side, time.time())
        )
        db.commit()
    _queue_command(sid, "add_lock", {"pair": pair, "until": body.until,
                                      "reason": body.reason, "side": body.side})
    return {"result": f"Lock added for {pair} until {body.until}"}


@app.delete("/api/v1/strategies/{sid}/locks/{lock_id}")
def delete_lock(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], lock_id: int, _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    if not _strategy_capability_enabled(sid, "cap_pair_locks"):
        raise HTTPException(409, "Unsupported: cap_pair_locks not enabled for this strategy")
    with get_db() as db:
        db.execute(
            "UPDATE pair_locks SET is_active=0 WHERE strategy_id=? AND id=?", (sid, lock_id)
        )
        db.commit()
    _queue_command(sid, "delete_lock", {"lock_id": lock_id})
    return {"result": f"Lock {lock_id} deleted"}


# ─────────────────────────────────────────────────────────────────────────────
# System & notifications
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/sysinfo")
def sysinfo(_=Depends(_require_authed)):
    try:
        import psutil
        return {"cpu_pct": psutil.cpu_percent(interval=0.1), "ram_pct": psutil.virtual_memory().percent}
    except ImportError:
        return {"cpu_pct": None, "ram_pct": None, "note": "install psutil"}


@app.get("/api/v1/notifications/config")
def get_notification_config(_=Depends(_require_authed)):
    with get_db() as db:
        rows = db.execute(
            "SELECT key, value FROM metadata WHERE strategy_id='__system__' AND key LIKE 'notify_%'"
        ).fetchall()
    return {r["key"].replace("notify_", "", 1): r["value"] != "false" for r in rows}


class NotificationConfigRequest(RootModel[dict[str, bool]]):
    pass


@app.post("/api/v1/notifications/config", status_code=201)
def set_notification_config(body: NotificationConfigRequest, _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    with get_db() as db:
        for event_type, enabled in body.root.items():
            db.execute(
                "INSERT INTO metadata (strategy_id, key, value, updated_at) VALUES ('__system__',?,?,?) "
                "ON CONFLICT(strategy_id, key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (f"notify_{event_type}", str(enabled).lower(), time.time())
            )
        db.commit()
    return {"status": "updated", "config": body.root}


@app.get("/api/v1/notifications/feed")
def get_notification_feed(
    limit:  int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status_filter: Optional[str] = Query(None, alias="status"),
    _=Depends(_require_authed),
):
    """
    Sprint 6 UI-002: Notification event feed for the Telegram screen.
    Returns recent notification_events (sent, pending, failed, skipped).
    """
    with get_db() as db:
        if status_filter:
            rows = db.execute(
                "SELECT id, strategy_id, event_type, payload, created_at, sent_at, status "
                "FROM notification_events WHERE status=? ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (status_filter, limit, offset),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id, strategy_id, event_type, payload, created_at, sent_at, status "
                "FROM notification_events ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
    result = []
    for r in rows:
        payload = {}
        try:
            payload = json.loads(r["payload"]) if r["payload"] else {}
        except Exception:
            payload = {"raw": r["payload"]}
        result.append({
            "id":          r["id"],
            "strategy_id": r["strategy_id"],
            "event_type":  r["event_type"],
            "payload":     payload,
            "created_at":  r["created_at"],
            "sent_at":     r["sent_at"],
            "status":      r["status"],
        })
    return result


# ─────────────────────────────────────────────────────────────────────────────
# SSE endpoint
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/events")
async def sse_stream(
    request: Request,
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
    strategy: Optional[str] = Query(default=None, description="Filter events to a single strategy_id"),
):
    """
    Server-Sent Events. Authenticated via HttpOnly session cookie only.

    The browser sends the cookie set at /api/v1/token/login automatically on
    same-origin EventSource connections — the token never appears in the URL,
    server logs, or JavaScript.

    W4-004: Optional ``?strategy=<sid>`` query parameter filters events
    server-side so the client only receives events for the given strategy.
    Omit the parameter to receive all events (backward compatible).
    """
    if not session_token:
        raise HTTPException(401, "No authentication — session cookie required")
    verify_token(session_token, "access")

    return StreamingResponse(
        sse_generator(request, strategy_filter=strategy),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ─────────────────────────────────────────────────────────────────────────────
# Phase 7 — PostgreSQL-backed analytics endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/strategies/{sid}/pnl_decomposition")
def get_pnl_decomposition(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    days: int = Query(30, ge=1, le=365),
    _=Depends(_require_authed),
):
    """
    PnL attribution for the last `days` days: alpha, fee drag, slippage, funding.
    funding_drag is always 0 until Phase 9 (ClickHouse microstructure).
    The response includes funding_drag_partial=true — UI must label this field
    "N/A — pending Phase 9".
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        from pnl_decomposition import compute_pnl_decomposition, pnl_components_to_dict
    except ImportError:
        raise HTTPException(status_code=503, detail="pnl_decomposition module not available")

    now  = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    try:
        with _pg_conn.connection() as pg_conn:
            result = compute_pnl_decomposition(pg_conn, sid, start, now)
            return pnl_components_to_dict(result)
    except Exception as exc:
        log.error(f"[PNL] compute_pnl_decomposition failed for {sid}: {exc}")
        raise HTTPException(status_code=500, detail="PnL decomposition query failed")


@app.get("/api/v1/strategies/{sid}/regime_timeline")
def get_regime_timeline_route(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    days: int = Query(90, ge=1, le=730),
    _=Depends(_require_authed),
):
    """
    Regime state history for the last `days` days.
    Returns list of {ts, state, long_mult, short_mult}.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        from regime_timeline import get_regime_timeline
    except ImportError:
        raise HTTPException(status_code=503, detail="regime_timeline module not available")

    try:
        with _pg_conn.connection() as pg_conn:
            rows = get_regime_timeline(pg_conn, sid, days)
            return {"strategy_id": sid, "days": days, "rows": rows}
    except Exception as exc:
        log.error(f"[REGIME] get_regime_timeline failed for {sid}: {exc}")
        raise HTTPException(status_code=500, detail="Regime timeline query failed")


@app.get("/api/v1/strategies/{sid}/execution_quality")
def get_execution_quality(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    days: int = Query(30, ge=1, le=365),
    _=Depends(_check_strategy_exists),
):
    """
    Execution quality metrics (slippage, latency, fee error) from PostgreSQL.
    Summary uses fill-weighted avg_slippage_bp — not a simple row average.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        symbol,
                        fill_date,
                        avg_slippage_bp,
                        std_slippage_bp,
                        avg_latency_ms,
                        avg_fee_error_bp,
                        n_fills
                    FROM execution_quality
                    WHERE strategy_id = %s
                      AND fill_date > NOW() - interval '1 day' * %s
                    ORDER BY fill_date DESC, symbol
                    """,
                    (sid, days),
                )
                rows = [dict(r) for r in cur.fetchall()]
    except Exception as exc:
        log.error(f"[EQ] execution_quality query failed for {sid}: {exc}")
        raise HTTPException(status_code=500, detail="Execution quality query failed")

    # Fill-weighted slippage: SUM(avg_bp × n_fills) / SUM(n_fills)
    # A simple mean of avg_slippage_bp rows is WRONG — symbols with 1 fill would
    # carry equal weight as symbols with 100 fills.
    total_fills = sum(r.get("n_fills") or 0 for r in rows)
    if total_fills > 0:
        weighted_slippage = sum(
            (r.get("avg_slippage_bp") or 0.0) * (r.get("n_fills") or 0)
            for r in rows
        ) / total_fills
    else:
        weighted_slippage = 0.0

    # Serialise dates for JSON
    for r in rows:
        if hasattr(r.get("fill_date"), "isoformat"):
            r["fill_date"] = r["fill_date"].isoformat()

    return {
        "strategy_id": sid,
        "period_days": days,
        "rows": rows,
        "summary": {
            "avg_slippage_bp": round(weighted_slippage, 4),
            "total_fills":     total_fills,
        },
    }


@app.post("/api/v1/strategies/{sid}/commands")
def submit_command(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    body: dict,
    _=Depends(_require_authed),
    _csrf=Depends(require_csrf_token),
):
    """
    Submit a durable command to a strategy via PostgreSQL.
    Fallback: NautilusUI SQLite command channel when PG is unavailable.
    Valid actions: PAUSE_ENTRIES, RESUME_ENTRIES, CLOSE_ALL, CLOSE_POSITION,
                   TRIGGER_CALIBRATION, RESET_CIRCUIT_BREAKER
    """
    _VALID_ACTIONS = {
        "PAUSE_ENTRIES", "RESUME_ENTRIES", "CLOSE_ALL",
        "CLOSE_POSITION", "TRIGGER_CALIBRATION", "RESET_CIRCUIT_BREAKER",
    }
    action  = body.get("action")
    payload = body.get("payload", {})

    if action not in _VALID_ACTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid action '{action}'. Valid: {sorted(_VALID_ACTIONS)}",
        )

    def _runtime_command_from_action(action_name: str, raw_payload: dict) -> tuple[str, dict]:
        payload_copy = dict(raw_payload or {})
        mapping = {
            "PAUSE_ENTRIES": "pause",
            "RESUME_ENTRIES": "resume",
            "CLOSE_ALL": "force_exit",
            "CLOSE_POSITION": "force_exit",
            "TRIGGER_CALIBRATION": "trigger_calibration",
            "RESET_CIRCUIT_BREAKER": "reset_halt",
        }
        cmd = mapping.get(action_name, str(action_name or "").lower())
        if action_name == "CLOSE_ALL":
            payload_copy.setdefault("tradeid", "all")
        elif action_name == "CLOSE_POSITION":
            payload_copy.setdefault(
                "tradeid",
                payload_copy.get("trade_row_id")
                or payload_copy.get("tradeid")
                or "all",
            )
        return cmd, payload_copy

    def _mirror_to_runtime_bus(
        strategy_id: str,
        action_name: str,
        raw_payload: dict,
        *,
        issued_at: float,
        durable_command_id: int | None = None,
    ) -> dict:
        runtime_command, runtime_payload = _runtime_command_from_action(action_name, raw_payload)
        with get_db() as db:
            exists = db.execute(
                "SELECT 1 FROM strategies WHERE id=?",
                (strategy_id,),
            ).fetchone()
            if not exists:
                raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
            cursor = db.execute(
                """
                INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status)
                VALUES (?, ?, ?, ?, 'pending')
                """,
                (strategy_id, runtime_command, json.dumps(runtime_payload), issued_at),
            )
            local_cmd_id = int(cursor.lastrowid)
            detail = (
                f"runtime_mirror local_id={local_cmd_id}"
                if durable_command_id is None
                else f"runtime_mirror local_id={local_cmd_id} durable_id={durable_command_id}"
            )
            _write_audit_log(
                db,
                issued_at,
                _.get("sub", "web_ui"),
                "web_ui",
                strategy_id,
                action_name,
                json.dumps(raw_payload),
                "pending",
                detail=detail,
                command_id=durable_command_id or local_cmd_id,
            )
            db.commit()
        return {"local_command_id": local_cmd_id, "command": runtime_command}

    now = time.time()

    if _pg_conn is not None:
        try:
            with _pg_conn.connection() as pg_conn:
                with pg_conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO commands (strategy_id, action, payload, state)
                        VALUES (%s, %s, %s, 'PENDING')
                        RETURNING id
                        """,
                        (sid, action, psycopg2.extras.Json(payload)),
                    )
                    cmd_id = cur.fetchone()[0]
                pg_conn.commit()
            try:
                mirror = _mirror_to_runtime_bus(
                    sid,
                    action,
                    payload,
                    issued_at=now,
                    durable_command_id=cmd_id,
                )
            except Exception as mirror_exc:
                log.error(
                    f"[CMD] Runtime mirror failed for durable command {cmd_id} "
                    f"({sid}/{action}): {mirror_exc}",
                )
                try:
                    with _pg_conn.connection() as pg_conn:
                        with pg_conn.cursor() as cur:
                            cur.execute(
                                """
                                UPDATE commands
                                   SET state='FAILED',
                                       processed_ts=now(),
                                       result_msg=%s
                                 WHERE id=%s
                                """,
                                (f"runtime_mirror_failed: {mirror_exc}", cmd_id),
                            )
                        pg_conn.commit()
                except Exception as update_exc:
                    log.error(
                        f"[CMD] Failed to mark durable command {cmd_id} failed "
                        f"after runtime mirror error: {update_exc}",
                    )
                raise HTTPException(status_code=500, detail="Command mirror failed")
            return {
                "command_id": cmd_id,
                "state": "PENDING",
                "durable": True,
                "runtime_mirror": mirror,
            }
        except Exception as exc:
            log.error(f"[CMD] PG command insert failed for {sid}/{action}: {exc}")
            # Fall through to SQLite fallback

    # SQLite fallback — not durable across PG failures
    mirror = _mirror_to_runtime_bus(
        sid,
        action,
        payload,
        issued_at=now,
        durable_command_id=None,
    )
    return {"state": "PENDING", "durable": False, "runtime_mirror": mirror}


@app.get("/api/v1/strategies/{sid}/commands")
def list_commands(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    limit: int = Query(20, ge=1, le=200),
    _=Depends(_require_authed),
):
    """Recent command history with execution state from PostgreSQL."""
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT id, action, payload, state, created_ts, processed_ts, result_msg
                    FROM commands
                    WHERE strategy_id = %s
                    ORDER BY created_ts DESC
                    LIMIT %s
                    """,
                    (sid, limit),
                )
                rows = cur.fetchall()
    except Exception as exc:
        log.error(f"[CMD] list_commands query failed for {sid}: {exc}")
        raise HTTPException(status_code=500, detail="Commands query failed")

    result = []
    for r in rows:
        d = dict(r)
        for ts_key in ("created_ts", "processed_ts"):
            if d.get(ts_key) and hasattr(d[ts_key], "isoformat"):
                d[ts_key] = d[ts_key].isoformat()
        result.append(d)

    return {"strategy_id": sid, "commands": result}


@app.get("/api/v1/dashboard/overview")
def dashboard_overview(_=Depends(_require_authed)):
    """
    Summary of all registered strategies: state, open positions, 30-day realized
    P&L, regime state, last heartbeat.
    NOTE: pnl_30d is REALIZED P&L only (paired FIFO fills).
    Unrealized P&L of open positions is NOT included — the response contains
    pnl_30d_note to make this explicit.
    """
    with get_db() as db:
        rows = db.execute(
            "SELECT id, display_name, status, last_heartbeat, mode FROM strategies"
        ).fetchall()

    result = []
    for row in rows:
        sid           = row["id"]
        pnl_30d       = 0.0
        pnl_today     = 0.0
        n_positions   = 0

        if _pg_conn is not None:
            try:
                with _pg_conn.connection() as pg_conn:
                    pnl_30d = _fetch_realized_pnl_30d(pg_conn, sid)
                    pnl_today = _fetch_realized_pnl_today(pg_conn, sid)
                    # Count open positions from authoritative live_trades, not position_snapshots.
                    # position_snapshots is optional telemetry and can be empty even when
                    # live trading is active.
                    n_positions = len(pg_trades.fetch_open_trades(sid))
            except Exception as exc:
                log.warning(f"[OVERVIEW] PG query failed for {sid}: {exc}")

        result.append({
            "strategy_id":    sid,
            "display_name":   row["display_name"] or sid,
            "status":         row["status"],
            "mode":           row["mode"],
            "n_positions":    n_positions,
            "pnl_realized_today": pnl_today,
            "pnl_today":      pnl_today,
            "pnl_30d":        pnl_30d,
            "pnl_30d_note":   "realized only — unrealized P&L of open positions not included",
            "last_heartbeat": row["last_heartbeat"],
        })

    return {"strategies": result}


# ─────────────────────────────────────────────────────────────────────────────
# Dashboard HTML
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse(
        _get_dashboard_html(),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@app.get("/v2", response_class=HTMLResponse)
def dashboard_v2():
    return HTMLResponse(
        _get_dashboard_html_v2(),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


# ─────────────────────────────────────────────────────────────────────────────
# Audit log API
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/audit")
def get_audit_log(
    limit:  int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    source: Optional[str] = None,
    strategy_id: Optional[str] = None,
    _=Depends(_require_authed),
):
    """
    Query the unified audit log. Filters: source (telegram|web_ui|system|strategy),
    strategy_id. Returns most recent entries first.
    """
    with get_db() as db:
        sql = "SELECT * FROM nui_audit_log WHERE 1=1"
        params = []
        if source:
            sql += " AND source = ?"
            params.append(source)
        if strategy_id:
            sql += " AND strategy_id = ?"
            params.append(strategy_id)
        sql += " ORDER BY ts DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = db.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


# ─────────────────────────────────────────────────────────────────────────────
# RR-W2-003: Risk Engine status (reads from strategy metadata)
# ─────────────────────────────────────────────────────────────────────────────


@app.get("/api/v1/risk-status")
def get_risk_status(_=Depends(_require_authed)):
    """Aggregate risk engine state across all strategies.

    Reads ``risk_trading_state`` metadata key published by circuit_breaker
    module on each state change. Returns per-strategy state + overall status.
    """
    with get_db() as db:
        rows = db.execute(
            "SELECT strategy_id, value, updated_at FROM metadata "
            "WHERE key='risk_trading_state'"
        ).fetchall()
        # Also fetch drawdown from latest equity snapshots
        dd_rows = db.execute("""
            SELECT e.strategy_id, e.drawdown_pct, e.equity
            FROM equity_snapshots e
            INNER JOIN (
                SELECT strategy_id, MAX(id) AS max_id
                FROM equity_snapshots
                WHERE strategy_id IN (SELECT id FROM strategies)
                GROUP BY strategy_id
            ) L ON e.id = L.max_id
        """).fetchall()
    dd_map = {r["strategy_id"]: {"drawdown_pct": r["drawdown_pct"], "equity": r["equity"]} for r in dd_rows}
    strategies = []
    any_halted = False
    any_reducing = False
    for r in rows:
        state = r["value"] or "UNKNOWN"
        sid = r["strategy_id"]
        if state == "HALTED":
            any_halted = True
        elif state == "REDUCING":
            any_reducing = True
        entry = {
            "strategy_id": sid,
            "trading_state": state,
            "updated_at": r["updated_at"],
        }
        if sid in dd_map:
            entry["drawdown_pct"] = dd_map[sid]["drawdown_pct"]
            entry["equity"] = dd_map[sid]["equity"]
        strategies.append(entry)
    overall = "HALTED" if any_halted else ("REDUCING" if any_reducing else "ACTIVE")
    return {
        "overall_state": overall,
        "strategies": strategies,
    }


# ─────────────────────────────────────────────────────────────────────────────
# AL-P2-RISK-001 / SAFE-006: Risk dashboard — rejection history from PG
# ─────────────────────────────────────────────────────────────────────────────


@app.get("/api/v1/risk/rejections")
def get_risk_rejections(
    strategy: Optional[str] = Query(default=None),
    limit:  int = Query(default=50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _=Depends(_require_authed),
):
    """Return recent order denials and rejections from PG order_events.

    AL-P2-RISK-001: Rejection history for risk dashboard.
    Queries order_events WHERE event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED').
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # Item 51-B: build the NT-actor → manager-sid lookup so
                # the dashboard's risk envelope and Failed Entries panels
                # show the same sid the operator's commands use. Mirrors
                # the translation applied to /reports/failed-entries
                # (item 29).
                cur.execute(
                    "SELECT strategy_id, value FROM metadata WHERE key='nt_strategy_id'"
                )
                actor_to_sid = {str(r["value"]): str(r["strategy_id"]) for r in cur.fetchall()}
                sql = """
                    SELECT event_type, strategy_id, instrument_id,
                           client_order_id, reason, side, order_type,
                           ts_event, created_at
                    FROM order_events
                    WHERE event_type IN ('REJECTED', 'DENIED', 'CANCEL_REJECTED', 'MODIFY_REJECTED')
                """
                params: list = []
                if strategy:
                    # Accept either the manager sid or the NT actor name as
                    # filter input — pick whichever is stored in PG.
                    sid_to_actor = {v: k for k, v in actor_to_sid.items()}
                    pg_value = sid_to_actor.get(strategy, strategy)
                    sql += " AND strategy_id = %s"
                    params.append(pg_value)
                sql += " ORDER BY ts_event DESC LIMIT %s OFFSET %s"
                params.extend([limit, offset])
                cur.execute(sql, params)
                rows = cur.fetchall()
        out = []
        for r in rows:
            row = dict(r)
            actor = row.get("strategy_id")
            row["strategy_id"] = actor_to_sid.get(str(actor), actor)
            out.append(row)
        return {"rejections": out}
    except Exception as exc:
        log.error(f"[RISK] rejection query failed: {exc}")
        raise HTTPException(status_code=500, detail="Rejection query failed")


@app.get("/api/v1/risk/funding")
def get_funding_summary(
    strategy: Optional[str] = Query(default=None),
    days: int = Query(default=30, ge=1, le=365),
    _=Depends(_require_authed),
):
    """Return funding adjustment summary from PG funding_adjustments.

    AL-P1-POSADJ-001: Funding payment history for PnL decomposition.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cutoff_ns = int((time.time() - days * 86400) * 1e9)
                sql = """
                    SELECT strategy_id, instrument_id, position_id,
                           adjustment_type, pnl_change, ts_event, created_at
                    FROM funding_adjustments
                    WHERE ts_event >= %s
                """
                params: list = [cutoff_ns]
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                sql += " ORDER BY ts_event DESC LIMIT 500"
                cur.execute(sql, params)
                rows = cur.fetchall()

                # Also compute per-strategy totals
                total_sql = """
                    SELECT strategy_id,
                           SUM(CASE WHEN adjustment_type = 2 THEN pnl_change ELSE 0 END) AS total_funding,
                           SUM(CASE WHEN adjustment_type = 1 THEN pnl_change ELSE 0 END) AS total_commission,
                           COUNT(*) AS event_count
                    FROM funding_adjustments
                    WHERE ts_event >= %s
                """
                total_params: list = [cutoff_ns]
                if strategy:
                    total_sql += " AND strategy_id = %s"
                    total_params.append(strategy)
                total_sql += " GROUP BY strategy_id"
                cur.execute(total_sql, total_params)
                totals = cur.fetchall()

        return {
            "adjustments": [dict(r) for r in rows],
            "totals": [dict(r) for r in totals],
            "days": days,
        }
    except Exception as exc:
        log.error(f"[RISK] funding query failed: {exc}")
        raise HTTPException(status_code=500, detail="Funding query failed")


# ─────────────────────────────────────────────────────────────────────────────
# AL-P2-ACCT-003: RiskEngine rate utilization display
# ─────────────────────────────────────────────────────────────────────────────

_RATE_STAT_NAMES = frozenset({
    "submit_rate_limit", "submit_rate_interval_secs", "submit_rate_recv_count",
    "submit_rate_sent_count", "submit_rate_qsize", "submit_rate_is_limiting",
    "modify_rate_limit", "modify_rate_interval_secs", "modify_rate_recv_count",
    "modify_rate_sent_count", "modify_rate_qsize", "modify_rate_is_limiting",
})
_RATE_INT_FIELDS = frozenset({"limit", "recv_count", "sent_count", "qsize"})


def _coerce_rate_field(field: str, value: float):
    if field == "is_limiting":
        return bool(value)
    if field in _RATE_INT_FIELDS:
        return int(value)
    return value


@app.get("/api/v1/risk/rate-utilization")
def get_rate_utilization(
    strategy: Optional[str] = Query(default=None),
    _=Depends(_require_authed),
):
    """Return RiskEngine order-rate throttler utilization per strategy.

    AL-P2-ACCT-003: Reads the latest submit/modify rate stats written by
    NUIBridgeActor into portfolio_stats (stat_name prefix submit_rate_*
    / modify_rate_*). Published every stats_calc_interval_min (default 15m).
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = """
                    SELECT DISTINCT ON (strategy_id, stat_name)
                        strategy_id, stat_name, stat_value, ts_calculated
                    FROM portfolio_stats
                    WHERE stat_name = ANY(%s)
                """
                params: list = [list(_RATE_STAT_NAMES)]
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                sql += " ORDER BY strategy_id, stat_name, ts_calculated DESC"
                cur.execute(sql, params)
                rows = cur.fetchall()

        result: dict = {}
        for r in rows:
            sid = r["strategy_id"]
            if sid not in result:
                result[sid] = {"submit": {}, "modify": {}, "ts_calculated": r["ts_calculated"]}
            name: str = r["stat_name"]
            for prefix, bucket in (("submit_rate_", "submit"), ("modify_rate_", "modify")):
                if name.startswith(prefix):
                    field = name[len(prefix):]
                    result[sid][bucket][field] = _coerce_rate_field(field, r["stat_value"])
                    break
            if r["ts_calculated"] > result[sid]["ts_calculated"]:
                result[sid]["ts_calculated"] = r["ts_calculated"]

        return {"strategies": result, "count": len(result)}
    except Exception as exc:
        log.error(f"[RISK] rate utilization query failed: {exc}")
        raise HTTPException(status_code=500, detail="Rate utilization query failed")


# ─────────────────────────────────────────────────────────────────────────────
# AL-P2-RISK-003: Max notional limits per instrument
# ─────────────────────────────────────────────────────────────────────────────

_MAX_NOTIONAL_PREFIX = "max_notional_"
_ADPT_ACCT_CODES: dict[float, str] = {1.0: "futures", 2.0: "spot", 3.0: "dual"}
_ADPT_OMS_CODES:  dict[float, str] = {1.0: "HEDGING", 0.0: "NETTING"}


@app.get("/api/v1/risk/max-notionals")
def get_max_notionals(
    strategy: Optional[str] = Query(default=None),
    _=Depends(_require_authed),
):
    """Return per-instrument max_notional_per_order limits from the RiskEngine.

    AL-P2-RISK-003: Reads the latest max_notional_{instrument_id} entries written
    by NUIBridgeActor into portfolio_stats. Published every stats_calc_interval_min
    (default 15m). Returns empty instruments dict when no limits are configured.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = """
                    SELECT DISTINCT ON (strategy_id, stat_name)
                        strategy_id, stat_name, stat_value, ts_calculated
                    FROM portfolio_stats
                    WHERE stat_name LIKE %s
                """
                params: list = [f"{_MAX_NOTIONAL_PREFIX}%"]
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                sql += " ORDER BY strategy_id, stat_name, ts_calculated DESC"
                cur.execute(sql, params)
                rows = cur.fetchall()

        result: dict = {}
        for r in rows:
            sid = r["strategy_id"]
            if sid not in result:
                result[sid] = {"instruments": {}, "ts_calculated": r["ts_calculated"]}
            iid = r["stat_name"][len(_MAX_NOTIONAL_PREFIX):]
            result[sid]["instruments"][iid] = r["stat_value"]
            if r["ts_calculated"] > result[sid]["ts_calculated"]:
                result[sid]["ts_calculated"] = r["ts_calculated"]

        return {"strategies": result, "count": len(result)}
    except Exception as exc:
        log.error(f"[RISK] max notionals query failed: {exc}")
        raise HTTPException(status_code=500, detail="Max notionals query failed")


# ─────────────────────────────────────────────────────────────────────────────
# RR-W2-002: Account state (reads from strategy metadata)
# ─────────────────────────────────────────────────────────────────────────────


@app.get("/api/v1/account-state")
def get_account_state(_=Depends(_require_authed)):
    """Return latest account state data published by strategies.

    Reads ``account_*`` metadata keys written by strategies via
    NautilusUIClient.report_account_state().
    """
    with get_db() as db:
        rows = db.execute(
            "SELECT strategy_id, key, value, updated_at FROM metadata "
            "WHERE key LIKE 'account_%'"
        ).fetchall()
    result: dict = {}
    for r in rows:
        sid = r["strategy_id"]
        if sid not in result:
            result[sid] = {}
        key = r["key"].replace("account_", "", 1)
        try:
            result[sid][key] = json.loads(r["value"])
        except (json.JSONDecodeError, TypeError):
            result[sid][key] = r["value"]
        result[sid]["_updated_at"] = r["updated_at"]
    return {"strategies": result}


@app.get("/api/v1/adapter-config")
def get_adapter_config(
    strategy: Optional[str] = Query(default=None),
    _=Depends(_require_authed),
):
    """Return adapter configuration published by strategies (AL-P3-ADPT-001).

    Reads adapter_* stat rows from portfolio_stats and decodes numeric codes
    to human-readable account_type / oms_type strings.
    """
    try:
        sql = (
            "SELECT DISTINCT ON (strategy_id, stat_name) "
            "strategy_id, stat_name, stat_value, created_at "
            "FROM portfolio_stats WHERE stat_name LIKE 'adapter_%'"
        )
        params: tuple = ()
        if strategy:
            sql += " AND strategy_id = ?"
            params = (strategy,)
        sql += " ORDER BY strategy_id, stat_name, created_at DESC"
        with get_db() as db:
            rows = db.execute(sql, params).fetchall()
        raw_by_sid: dict = {}
        for r in rows:
            sid = r["strategy_id"]
            if sid not in raw_by_sid:
                raw_by_sid[sid] = {}
            val = r["stat_value"]
            fval = float(val) if val is not None else 0.0
            raw_by_sid[sid][r["stat_name"]] = 0.0 if fval != fval else fval
        result = {
            sid: {
                "account_type": _ADPT_ACCT_CODES.get(raw.get("adapter_account_type_code"), "unknown"),
                "oms_type":     _ADPT_OMS_CODES.get(raw.get("adapter_oms_type_code"), "unknown"),
                "rate_per_sec": raw.get("adapter_rate_per_sec", 0.0),
            }
            for sid, raw in raw_by_sid.items()
        }
        return {"strategies": result}
    except Exception as exc:
        log.error(f"[ADPT] adapter-config query failed: {exc}")
        raise HTTPException(status_code=500, detail="Adapter config query failed")


# ─────────────────────────────────────────────────────────────────────────────
# Sprint 6: Component health, quotes, instrument status, portfolio stats
# ─────────────────────────────────────────────────────────────────────────────


@app.get("/api/v1/component-state")
def get_component_state(
    component_id: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    _=Depends(_require_authed),
):
    """Return component state transitions from PG (AL-P2-ARCH-002).

    Optionally filter by component_id or state (e.g. DEGRADED, FAULTED).
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = "SELECT * FROM component_state_log WHERE 1=1"
                params: list = []
                if component_id:
                    sql += " AND component_id = %s"
                    params.append(component_id)
                if state:
                    sql += " AND state = %s"
                    params.append(state.upper())
                sql += " ORDER BY created_at DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"transitions": [dict(r) for r in rows]}
    except Exception as exc:
        log.error(f"[COMPONENT] state query failed: {exc}")
        raise HTTPException(status_code=500, detail="Component state query failed")


@app.get("/api/v1/component-health")
def get_component_health(_=Depends(_require_authed)):
    """Return latest state per component (AL-P2-ARCH-002).

    Shows the most recent state for each component, with severity color.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("""
                    SELECT DISTINCT ON (component_id)
                        component_id, component_type, state, trader_id,
                        ts_event, created_at
                    FROM component_state_log
                    ORDER BY component_id, created_at DESC
                """)
                rows = cur.fetchall()

        _severity_map = {
            "PRE_INITIALIZED": "grey", "READY": "blue", "STARTING": "blue",
            "RUNNING": "green", "STOPPING": "blue", "STOPPED": "grey",
            "RESUMING": "blue", "RESETTING": "blue", "DISPOSING": "grey",
            "DISPOSED": "grey", "DEGRADING": "yellow", "DEGRADED": "yellow",
            "FAULTING": "red", "FAULTED": "red",
        }
        result = []
        for r in rows:
            d = dict(r)
            d["severity"] = _severity_map.get(d["state"], "grey")
            result.append(d)
        return {"components": result}
    except Exception as exc:
        log.error(f"[COMPONENT] health query failed: {exc}")
        raise HTTPException(status_code=500, detail="Component health query failed")


@app.get("/api/v1/quotes")
def get_quotes(
    instrument_id: Optional[str] = Query(default=None),
    _=Depends(_require_authed),
):
    """Return latest quote snapshots (AL-P2-DATA-001/007).

    Bid/ask/spread/spread_bps for all instruments with active positions.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                if instrument_id:
                    cur.execute(
                        "SELECT * FROM quote_snapshots WHERE instrument_id = %s",
                        (instrument_id,),
                    )
                else:
                    cur.execute("SELECT * FROM quote_snapshots ORDER BY updated_at DESC")
                rows = cur.fetchall()
        return {"quotes": [dict(r) for r in rows]}
    except Exception as exc:
        log.error(f"[QUOTES] query failed: {exc}")
        raise HTTPException(status_code=500, detail="Quotes query failed")


@app.get("/api/v1/regime")
def get_btc_regime(_=Depends(_require_authed)):
    """
    BTC regime snapshot for the Portfolio BTC regime panel (NUI V2).

    Source of truth: PG market data tables (candles / candles_5m).
    This endpoint is intentionally defensive — if the required tables or data
    are missing it returns an "unknown" regime rather than raising, so the UI
    can keep rendering other live data.
    """
    pg = _pg_marketdata_conn or _pg_conn
    if pg is None:
        return {
            "state": "—",
            "stateLabel": "PG not configured",
            "btcPrice": 0.0,
            "btcSma200": 0.0,
            "atrRank": 0.0,
            "volThreshold": 0.0,
            "longMult": 0.0,
            "shortMult": 0.0,
            "asOf": int(time.time() * 1000),
            "history": [],
        }

    btc_symbol = (os.environ.get("NAUTILUS_UI_BTC_SYMBOL") or "BTCUSDT").strip().upper()
    btc_symbol_candidates = [btc_symbol]
    if btc_symbol.endswith("USDT") and len(btc_symbol) > 4:
        btc_symbol_candidates.append(btc_symbol[:-4])
    elif btc_symbol == "BTC":
        btc_symbol_candidates.append("BTCUSDT")
    btc_symbol_candidates = list(dict.fromkeys(btc_symbol_candidates))
    venue = (os.environ.get("NAUTILUS_UI_BTC_VENUE") or "BINANCE").strip().upper()

    btc_price = 0.0
    sma200 = 0.0
    as_of_ms = int(time.time() * 1000)

    try:
        with pg.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                # Prefer 5m close for "current" BTC price.
                # Marketdata stores some symbols as base assets (BTC) while
                # strategy config commonly uses pairs (BTCUSDT).
                for symbol in btc_symbol_candidates:
                    cur.execute(
                        "SELECT ts, close FROM candles_5m WHERE symbol=%s AND venue=%s ORDER BY ts DESC LIMIT 1",
                        (symbol, venue),
                    )
                    row = cur.fetchone()
                    if row and row[1] is not None:
                        btc_price = float(row[1])
                        if row[0] is not None:
                            as_of_ms = int(row[0].timestamp() * 1000)
                        break

                # Fallback to 1d close if candles_5m is unavailable or empty.
                if btc_price <= 0:
                    for symbol in btc_symbol_candidates:
                        cur.execute(
                            "SELECT ts, close FROM candles WHERE symbol=%s AND venue=%s AND timeframe='1d' ORDER BY ts DESC LIMIT 1",
                            (symbol, venue),
                        )
                        row = cur.fetchone()
                        if row and row[1] is not None:
                            btc_price = float(row[1])
                            if row[0] is not None:
                                as_of_ms = int(row[0].timestamp() * 1000)
                            break

                # SMA200 from last 200 daily closes
                for symbol in btc_symbol_candidates:
                    cur.execute(
                        "SELECT close FROM candles WHERE symbol=%s AND venue=%s AND timeframe='1d' ORDER BY ts DESC LIMIT 200",
                        (symbol, venue),
                    )
                    closes = [float(r[0]) for r in cur.fetchall() if r and r[0] is not None]
                    # DP-26: require exactly 200 closes so the SMA200 is valid.
                    if len(closes) >= 200:
                        sma200 = sum(closes[:200]) / 200.0
                        break
    except Exception as exc:
        log.warning(f"[REGIME] BTC regime query failed (symbols={btc_symbol_candidates}, venue={venue}): {exc}")

    # Item 41: read live regime classification + multipliers from regime_log
    # (every strategy's regime classifier writes here). Falls back to the
    # SMA200 sniff above if regime_log is empty (cold-boot or pre-strategy).
    state_labels = {
        "A": "State A (Bull + Stable)",
        "B": "State B (Bull + Vol)",
        "C": "State C (Bear + Stable)",
        "D": "State D (Bear + Vol)",
    }
    state = "—"
    label = "Loading…"
    long_mult = 0.0
    short_mult = 0.0
    history: list = []
    try:
        with get_db() as db:
            latest = db.execute(
                "SELECT state, long_mult, short_mult, ts FROM regime_log "
                "ORDER BY ts DESC LIMIT 1"
            ).fetchone()
            if latest:
                state = str(latest["state"] or "—")
                long_mult = float(latest["long_mult"] or 0.0)
                short_mult = float(latest["short_mult"] or 0.0)
                label = state_labels.get(state, f"State {state}")
            cycle_rows = db.execute(
                "SELECT state, long_mult, short_mult, ts FROM regime_log "
                "ORDER BY ts DESC LIMIT 12"
            ).fetchall()
            history = [
                {
                    "state": str(r["state"] or "—"),
                    "long":  float(r["long_mult"] or 0.0),
                    "short": float(r["short_mult"] or 0.0),
                    "t":     _iso_string(r["ts"]) if r.get("ts") is not None else None,
                }
                for r in reversed(cycle_rows)
            ]
    except Exception as exc:
        log.warning(f"[REGIME] regime_log read failed: {exc}")

    if state == "—" and btc_price > 0 and sma200 > 0:
        # Cold-boot fallback: classify from SMA200 only (B/C unreachable
        # until the volatility classifier publishes ATR rank).
        if btc_price >= sma200:
            state = "A"
            label = state_labels["A"]
        else:
            state = "D"
            label = state_labels["D"]

    # ATR rank: rank current 14-day TR vs the trailing 100-day distribution
    # so the panel shows where today's volatility sits historically. 0 means
    # the calmest quintile, 1 means the most volatile.
    atr_rank = 0.0
    vol_threshold = 0.6
    try:
        with pg.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                for symbol in btc_symbol_candidates:
                    cur.execute(
                        "SELECT high, low, close FROM candles WHERE symbol=%s AND venue=%s "
                        "AND timeframe='1d' ORDER BY ts DESC LIMIT 115",
                        (symbol, venue),
                    )
                    rows = cur.fetchall()
                    if len(rows) < 30:
                        continue
                    closes = [float(r[2]) for r in rows if r and r[2] is not None]
                    highs = [float(r[0]) for r in rows if r and r[0] is not None]
                    lows = [float(r[1]) for r in rows if r and r[1] is not None]
                    if len(closes) < 30 or len(highs) != len(closes) or len(lows) != len(closes):
                        continue
                    # Rows are newest-first: build TR series then Wilder-smooth.
                    trs = []
                    for i in range(len(closes) - 1):
                        h, l, prev_c = highs[i], lows[i], closes[i + 1]
                        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
                    if len(trs) < 14:
                        continue
                    # 14-day Wilder ATR for the most recent 100 days.
                    atr_series = []
                    atr = sum(trs[:14]) / 14.0
                    atr_series.append(atr)
                    for tr in trs[14:114]:
                        atr = (atr * 13 + tr) / 14.0
                        atr_series.append(atr)
                    if not atr_series:
                        continue
                    current_atr = atr_series[0]
                    # Rank current ATR within the trailing window (high-to-low order
                    # gives 0..1 percentile).
                    sorted_window = sorted(atr_series)
                    # DP-26: strict-less to avoid inflating rank when current_atr
                    # equals multiple values (always-1.0 pathology).
                    pos = sum(1 for v in sorted_window if v < current_atr)
                    atr_rank = pos / float(len(sorted_window))
                    break
    except Exception as exc:
        log.warning(f"[REGIME] ATR rank computation failed: {exc}")

    return {
        "state": state,
        "stateLabel": label,
        "btcPrice": btc_price,
        "btcSma200": sma200,
        "atrRank": atr_rank,
        "volThreshold": vol_threshold,
        "longMult": long_mult,
        "shortMult": short_mult,
        "asOf": as_of_ms,
        "history": history,
    }


def _iso_string(value) -> Optional[str]:
    """Best-effort ISO8601 stringification for tz-aware datetimes."""
    if value is None:
        return None
    try:
        return value.isoformat()
    except Exception:
        return str(value)


@app.get("/api/v1/instrument-status")
def get_instrument_status(
    instrument_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    _=Depends(_require_authed),
):
    """Return instrument status events (AL-P2-DATA-004).

    HALT/SUSPEND/RESUME events for market condition awareness.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = "SELECT * FROM instrument_status_log WHERE 1=1"
                params: list = []
                if instrument_id:
                    sql += " AND instrument_id = %s"
                    params.append(instrument_id)
                sql += " ORDER BY created_at DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"events": [dict(r) for r in rows]}
    except Exception as exc:
        log.error(f"[INSTRUMENT] status query failed: {exc}")
        raise HTTPException(status_code=500, detail="Instrument status query failed")


@app.get("/api/v1/stats")
def get_portfolio_stats(
    strategy: Optional[str] = Query(default=None),
    _=Depends(_require_authed),
):
    """Return latest portfolio statistics per strategy (AL-P2-STAT-001/002).

    Returns the most recent calculation for each stat_name.
    """
    try:
        sql = (
            "SELECT DISTINCT ON (strategy_id, stat_name, currency) "
            "strategy_id, stat_name, stat_value, currency, ts_calculated, created_at "
            "FROM portfolio_stats"
        )
        params: tuple = ()
        if strategy:
            sql += " WHERE strategy_id = ?"
            params = (strategy,)
        sql += " ORDER BY strategy_id, stat_name, currency, created_at DESC"
        with get_db() as db:
            rows = db.execute(sql, params).fetchall()

        # Group by strategy
        result: dict = {}
        for r in rows:
            sid = r["strategy_id"]
            if sid not in result:
                result[sid] = {"returns_stats": {}, "pnl_stats": {}}
            val = r["stat_value"]
            fval = float(val) if val is not None else None
            stat = {"value": None if (fval is not None and fval != fval) else fval, "calculated_at": str(r["created_at"])}
            if r["currency"]:
                key = f"{r['stat_name']}_{r['currency']}"
                result[sid]["pnl_stats"][key] = stat
            else:
                result[sid]["returns_stats"][r["stat_name"]] = stat

        return {"strategies": result}
    except Exception as exc:
        log.error(f"[STATS] query failed: {exc}")
        raise HTTPException(status_code=500, detail="Portfolio stats query failed")


@app.get("/api/v1/reports/orders")
def get_orders_report(
    strategy: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    _=Depends(_require_authed),
):
    """Order report from PG order_events (AL-P2-RPT-001).

    Equivalent to ReportProvider.generate_orders_report() but from PG.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # DISTINCT ON (client_order_id) requires ORDER BY client_order_id
                # first, which makes a naive LIMIT N return the alphabetically-
                # first N orders rather than the most-recent ones. Wrap in an
                # outer ORDER BY ts_event DESC so the LIMIT clips to recency.
                inner_sql = """
                    SELECT DISTINCT ON (client_order_id)
                        client_order_id, venue_order_id, strategy_id,
                        instrument_id, side, order_type, quantity, price,
                        trigger_price, event_type AS last_event,
                        ts_event, created_at
                    FROM order_events
                """
                params: list = []
                if strategy:
                    inner_sql += " WHERE strategy_id = %s"
                    params.append(strategy)
                inner_sql += " ORDER BY client_order_id, ts_event DESC"
                sql = (
                    f"SELECT * FROM ({inner_sql}) latest "
                    f"ORDER BY ts_event DESC LIMIT %s"
                )
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"orders": [dict(r) for r in rows]}
    except Exception as exc:
        log.error(f"[REPORTS] orders query failed: {exc}")
        raise HTTPException(status_code=500, detail="Orders report failed")


@app.get("/api/v1/reports/order-events")
def get_order_events_report(
    strategy: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=2000),
    event_types: Optional[str] = Query(default=None),
    _=Depends(_require_authed),
):
    """Full order event stream from PG order_events (AL-P1-OEVT-001).

    Unlike /reports/orders (DISTINCT ON client_order_id), this returns every
    event row for full lifecycle visibility: INITIALIZED → SUBMITTED → ACCEPTED
    → FILLED (or REJECTED/DENIED). Used by the dashboard Order Events tab.
    ``event_types`` is an optional comma-separated filter, e.g. ``REJECTED,DENIED``.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = """
                    SELECT event_type, strategy_id, instrument_id,
                           client_order_id, venue_order_id, side, order_type,
                           quantity, last_qty, cum_qty, avg_px, reason,
                           ts_event, created_at
                    FROM order_events
                    WHERE 1=1
                """
                params: list = []
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                if event_types:
                    types_list = [t.strip().upper() for t in event_types.split(",") if t.strip()]
                    if types_list:
                        sql += " AND event_type = ANY(%s)"
                        params.append(types_list)
                sql += " ORDER BY ts_event DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"events": [dict(r) for r in rows], "count": len(rows)}
    except Exception as exc:
        log.error(f"[REPORTS] order-events query failed: {exc}")
        raise HTTPException(status_code=500, detail="Order events query failed")


@app.get("/api/v1/reports/fills")
def get_fills_report(
    strategy: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    _=Depends(_require_authed),
):
    """Fill report from PG order_events (AL-P2-RPT-001).

    Equivalent to ReportProvider.generate_fills_report() from PG data.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = """
                    SELECT client_order_id, venue_order_id, strategy_id,
                           instrument_id, side, last_qty, last_px,
                           cum_qty, avg_px, commission, liquidity_side,
                           reconciliation, ts_event, created_at
                    FROM order_events
                    WHERE event_type = 'FILLED'
                """
                params: list = []
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                sql += " ORDER BY ts_event DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"fills": [dict(r) for r in rows]}
    except Exception as exc:
        log.error(f"[REPORTS] fills query failed: {exc}")
        raise HTTPException(status_code=500, detail="Fills report failed")


@app.get("/api/v1/reports/positions")
def get_positions_report(
    strategy: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    _=Depends(_require_authed),
):
    """Position report from PG live_trades (AL-P2-RPT-001).

    Equivalent to ReportProvider.generate_positions_report() from PG data.
    """
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = "SELECT * FROM live_trades WHERE 1=1"
                params: list = []
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                if status:
                    sql += " AND status = %s"
                    params.append(status.lower())
                sql += " ORDER BY opened_at DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"positions": [dict(r) for r in rows]}
    except Exception as exc:
        log.error(f"[REPORTS] positions query failed: {exc}")
        raise HTTPException(status_code=500, detail="Positions report failed")


@app.get("/api/v1/reports/account")
def get_account_report(_=Depends(_require_authed)):
    """Account report — latest balances per strategy (AL-P2-RPT-001)."""
    with get_db() as db:
        rows = db.execute(
            "SELECT strategy_id, key, value, updated_at FROM metadata "
            "WHERE key LIKE 'account_%' ORDER BY updated_at DESC"
        ).fetchall()
    result: dict = {}
    for r in rows:
        sid = r["strategy_id"]
        if sid not in result:
            result[sid] = {}
        result[sid][r["key"]] = r["value"]
    return {"accounts": result}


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

def _audit_v3(action: str, target: str = None, result: str = "success",
              detail: str = "", strategy_id: str = None,
              actor: str = "web_ui") -> None:
    """Write a system-action audit row from the web UI layer."""
    try:
        with get_db() as db:
            _write_audit_log(
                db, time.time(), actor, "web_ui",
                strategy_id, action, None, result, detail or (target or ""), None,
            )
            db.commit()
    except Exception as exc:
        log.debug(f"[audit_v3] write failed: {exc}")


# ─────────────────────────────────────────────────────────────────────────────
# Per-position operations (strategy-bound via command bus)
# ─────────────────────────────────────────────────────────────────────────────

class ModifyStopRequest(BaseModel):
    new_sl: float


@app.post("/api/v1/strategies/{sid}/trades/{trade_id}/modify_stop")
def modify_stop(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: str, body: ModifyStopRequest,
                _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Modify the stop-loss level on an open position.

    DP-28: hardened with cap_modify_stop gate, trade row existence + status +
    unmanaged-position checks, and a ±30% LTP sanity guard.
    Strategy-side SDK must handle ``modify_stop``: cancel the current SL order
    and replace at ``new_sl``. ``trade_id`` is the NT position ID.
    """
    if body.new_sl <= 0:
        raise HTTPException(422, "new_sl must be > 0")
    # Cap gate: strategy must advertise modify_stop capability
    if not _strategy_capability_enabled(sid, "cap_modify_stop"):
        raise HTTPException(409, "Unsupported: cap_modify_stop not enabled for this strategy")
    # Trade row gate: fetch and validate
    try:
        trade_row_id = int(trade_id)
        trade_row = pg_trades.fetch_trade(sid, trade_row_id)
    except (TypeError, ValueError):
        trade_row = pg_trades.fetch_trade_by_nt_position_id(sid, str(trade_id))
        trade_row_id = int(trade_row["id"]) if trade_row and trade_row.get("id") else None
    if trade_row is None:
        raise HTTPException(409, f"modify_stop rejected: trade {trade_id!r} not found for strategy {sid}")
    status_val = str(trade_row.get("status") or "").strip().lower()
    if status_val != "open":
        raise HTTPException(409, f"modify_stop rejected: trade {trade_id!r} is not open (status={status_val})")
    if not str(trade_row.get("nt_position_id") or "").strip():
        raise HTTPException(409, "modify_stop rejected: position is unmanaged (nt_position_id missing)")
    # LTP sanity guard: reject new_sl that is >30% away from last traded price
    ltp = trade_row.get("last_price") or trade_row.get("ltp") or 0.0
    try:
        ltp = float(ltp)
    except (TypeError, ValueError):
        ltp = 0.0
    if ltp > 0 and abs(body.new_sl - ltp) / ltp > 0.30:
        raise HTTPException(
            422,
            f"modify_stop rejected: new_sl={body.new_sl} is more than 30% from LTP={ltp:.6f}; "
            "check price scale (use USDT price, not % or bps).",
        )
    return _queue_command(sid, "modify_stop", {"trade_id": str(trade_id), "new_sl": body.new_sl})


@app.post("/api/v1/strategies/{sid}/trades/{trade_id}/reduce")
def reduce_position(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], trade_id: str, body: dict,
                    _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Partial exit — reduce this position by a percentage or fixed qty.

    Body accepts either ``reduce_pct`` (1..100) or ``reduce_qty`` (absolute).
    The strategy's reduce_position handler posts a reduce-only market order
    for the computed quantity and keeps the remainder + stop order intact.
    """
    symbol = str(body.get("symbol") or "").strip().upper()
    trade_row = None
    trade_row_id = None
    try:
        trade_row_id = int(trade_id)
        trade_row = pg_trades.fetch_trade(sid, trade_row_id)
    except (TypeError, ValueError):
        # Non-integer trade_id (e.g. "ATV11-DOGE-1-LONG"): resolve via
        # nt_position_id so the same row-state checks below still apply.
        trade_row = pg_trades.fetch_trade_by_nt_position_id(sid, str(trade_id))
        if trade_row is not None and trade_row.get("id") is not None:
            try:
                trade_row_id = int(trade_row["id"])
            except (TypeError, ValueError):
                trade_row_id = None
    if trade_row is None:
        log.warning(
            "[reduce_position] no live_trades row resolved for strategy=%s trade_id=%s",
            sid, trade_id,
        )
        raise HTTPException(
            409,
            f"Per-position reduce rejected: trade row {trade_id!r} not found for strategy {sid}.",
        )
    status_val = str(trade_row.get("status") or "").strip().lower()
    if status_val != "open":
        raise HTTPException(
            409,
            (
                f"Per-position reduce rejected: trade row {trade_id!r} is not open "
                f"(status={status_val or 'unknown'})."
            ),
        )
    if not str(trade_row.get("nt_position_id") or "").strip():
        raise HTTPException(
            409,
            (
                "Per-position reduce rejected: trade row is unmanaged "
                "(nt_position_id missing). Reconcile/match the live position first."
            ),
        )
    # Resolve symbol from the trade_row (source of truth). If the body
    # supplied a symbol that disagrees, refuse — a body/row mismatch means
    # the caller has the wrong trade_row_id paired with this symbol.
    row_symbol = str(trade_row.get("symbol") or "").strip().upper()
    # Fail-closed: trade_row was resolved but its symbol field is empty.
    # We refuse rather than silently fall back to the body symbol — an
    # empty row symbol indicates a corrupt/incomplete live_trades row and
    # we cannot trust the caller's body to fill the gap.
    if not row_symbol:
        raise HTTPException(
            409,
            (
                f"Per-position reduce rejected: trade row {trade_id!r} has no "
                "symbol; refusing to reduce."
            ),
        )
    if symbol and symbol != row_symbol:
        raise HTTPException(
            409,
            (
                f"Symbol mismatch: body specified {symbol}, trade row has "
                f"{row_symbol}; refusing to reduce."
            ),
        )
    symbol = row_symbol

    pct = body.get("reduce_pct")
    qty = body.get("reduce_qty")
    payload = {"trade_id": trade_id, "symbol": symbol}
    if trade_row_id is not None:
        payload["trade_row_id"] = trade_row_id
    if pct is not None:
        try:
            pct_f = float(pct)
        except (TypeError, ValueError):
            raise HTTPException(422, "reduce_pct must be numeric")
        if not (0 < pct_f <= 100):
            raise HTTPException(422, "reduce_pct must be in (0, 100]")
        payload["reduce_pct"] = pct_f
    elif qty is not None:
        try:
            qty_f = float(qty)
        except (TypeError, ValueError):
            raise HTTPException(422, "reduce_qty must be numeric")
        if qty_f <= 0:
            raise HTTPException(422, "reduce_qty must be > 0")
        payload["reduce_qty"] = qty_f
    else:
        raise HTTPException(400, "Either reduce_pct or reduce_qty is required")
    return _queue_command(sid, "reduce_position", payload)


@app.post("/api/v1/strategies/{sid}/orders/resubmit")
def resubmit_order(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: dict,
                   _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Re-submit a previously-rejected order.

    Body:
      * ``order_event_id`` — the PG order_events row to resubmit from, OR
      * ``symbol`` + ``side`` + ``qty`` [+ ``order_type``, ``limit_price``]
    Strategy handles the ``resubmit_order`` command: re-queues the order
    through the RiskEngine with the (optionally overridden) parameters.
    """
    payload = {}
    if "order_event_id" in body:
        payload["order_event_id"] = body["order_event_id"]
    else:
        sym = body.get("symbol")
        side = body.get("side")
        qty = body.get("qty")
        if not (sym and side and qty is not None):
            raise HTTPException(400, "order_event_id OR (symbol + side + qty) required")
        payload.update({
            "symbol": _normalize_operator_retry_symbol(sym),
            "side": side,
            "qty": qty,
        })
    for opt in ("order_type", "limit_price", "leg", "reason"):
        if opt in body and body[opt] is not None:
            payload[opt] = body[opt]
    return _queue_command(sid, "resubmit_order", payload)


# ─────────────────────────────────────────────────────────────────────────────
# Reconciliation — mass + per-strategy + adopt/accept
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/v1/admin/reconcile")
def admin_reconcile(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Run a reconciliation cycle across every registered strategy.

    Enqueues a ``reconcile_now`` command for each strategy. The strategy SDK's
    reconcile handler fetches current exchange positions via its adapter and
    diffs against PG ``live_trades``, writing any drift to ``reconciliation_log``.
    """
    with get_db() as db:
        rows = db.execute("SELECT id FROM strategies").fetchall()
    enqueued = []
    for r in rows:
        sid = r["id"]
        try:
            _queue_command(sid, "reconcile_now", {})
            enqueued.append(sid)
        except Exception as e:
            log.warning(f"[reconcile] queue failed for {sid}: {e}")
    return {"enqueued": enqueued, "count": len(enqueued)}


@app.post("/api/v1/strategies/{sid}/reconcile")
def strategy_reconcile(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Run a reconciliation cycle for this strategy only."""
    return _queue_command(sid, "reconcile_now", {})


class ReconAdoptRequest(BaseModel):
    symbol: str
    direction: str
    qty: float
    entry_price: float
    position_id: Optional[str] = None
    confirm_venue_verified: bool = False


@app.post("/api/v1/strategies/{sid}/recon/adopt")
def recon_adopt(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: ReconAdoptRequest,
                _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Adopt an unmanaged exchange position into this strategy.

    DP-29: requires ``confirm_venue_verified=true`` in body to prevent typo-
    driven ghost positions. Writes a before-snapshot audit row before queuing.
    """
    if body.direction.lower() not in {"long", "short"}:
        raise HTTPException(422, "direction must be long|short")
    # DP-29 gate: caller must confirm they verified on the exchange
    if not getattr(body, "confirm_venue_verified", False):
        raise HTTPException(
            422,
            "confirm_venue_verified must be true — verify position on exchange before adopting",
        )
    # Before-snapshot audit
    _audit_v3(
        "recon_adopt_before",
        target=f"{sid}/{body.symbol}/{body.direction}",
        detail=f"qty={body.qty} entry_price={body.entry_price} position_id={body.position_id}",
        strategy_id=sid,
        actor=_.get("sub", "web_ui"),
    )
    return _queue_command(sid, "recon_adopt", body.model_dump())


@app.post("/api/v1/strategies/{sid}/recon/accept")
def recon_accept(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: dict,
                 _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Accept the exchange-reported size for a drift conflict.

    DP-29: requires ``confirm_venue_verified=true`` in body. Writes a
    before-snapshot audit row before queuing. Body: ``symbol``, ``direction``,
    ``qty``.
    """
    required = ("symbol", "direction", "qty")
    for k in required:
        if body.get(k) in (None, ""):
            raise HTTPException(400, f"{k} is required")
    # DP-29 gate
    if not body.get("confirm_venue_verified"):
        raise HTTPException(
            422,
            "confirm_venue_verified must be true — verify position size on exchange before accepting",
        )
    try:
        body["qty"] = float(body["qty"])
    except (TypeError, ValueError):
        raise HTTPException(422, "qty must be numeric")
    # Before-snapshot audit
    _audit_v3(
        "recon_accept_before",
        target=f"{sid}/{body.get('symbol')}/{body.get('direction')}",
        detail=f"qty={body.get('qty')}",
        strategy_id=sid,
        actor=_.get("sub", "web_ui"),
    )
    return _queue_command(sid, "recon_accept", dict(body))


# ─────────────────────────────────────────────────────────────────────────────
# Container operations (via docker-socket-proxy)
# ─────────────────────────────────────────────────────────────────────────────

_DOCKER_HOST_ENV = os.environ.get("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
_DOCKER_HOST = _DOCKER_HOST_ENV.removeprefix("tcp://")


def _docker_request(
    method: str,
    path: str,
    timeout: int = 5,
    body: bytes | None = None,
    headers: dict | None = None,
) -> tuple[int, bytes]:
    """Thin wrapper around urllib for docker-socket-proxy calls.

    Item 51-C/c: body + headers params added so /containers/exec and
    /exec/{id}/start can post their JSON envelopes. Backward compatible
    with callers that don't pass body.
    """
    url = f"http://{_DOCKER_HOST}{path}"
    req = urllib.request.Request(url, method=method, data=body)
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"docker proxy unreachable: {e}")


# Cached compose-project name for the manager's own deployment.
# Resolved once on first call to list_containers() — the daemon's project
# label doesn't change after boot. None = couldn't determine (fall back to
# unfiltered list).
_compose_project_cache: str | None = None
_compose_project_resolved: bool = False


def _resolve_compose_project(arr: list) -> str | None:
    """Return the compose project that owns this manager container, so the
    Health page only lists containers from this NT-V3 deployment instead of
    every container on the host's Docker daemon.

    Resolution order:
      1. NT_V3_COMPOSE_PROJECT env var (operator escape hatch)
      2. The manager's own entry in `arr`, matched by HOSTNAME → its
         `com.docker.compose.project` label
      3. None → caller falls back to unfiltered list
    """
    global _compose_project_cache, _compose_project_resolved
    if _compose_project_resolved:
        return _compose_project_cache
    _compose_project_resolved = True

    override = os.environ.get("NT_V3_COMPOSE_PROJECT", "").strip()
    if override:
        _compose_project_cache = override
        return override

    hostname = os.environ.get("HOSTNAME", "").strip()
    if hostname and arr:
        for c in arr:
            cid = c.get("Id") or ""
            names = c.get("Names") or []
            if cid.startswith(hostname) or any(
                n.lstrip("/") == hostname for n in names
            ):
                project = (c.get("Labels") or {}).get("com.docker.compose.project")
                if project:
                    _compose_project_cache = project
                    log.info(f"[admin] auto-detected compose project: {project}")
                    return project
                break
    return None


@app.get("/api/v1/admin/containers")
def list_containers(_=Depends(_require_authed)):
    """List docker containers with status, image, uptime, CPU, mem (when available).

    Filtered to the manager's own compose project — i.e. this NT-V3
    deployment's containers — so a sibling NT-V3 stack on the same host
    (testing alongside production) doesn't bleed into this dashboard.
    Set `NT_V3_COMPOSE_PROJECT=` (empty) in the manager env to disable the
    filter and see every container on the host's Docker daemon.

    INT-030: per-container CPU/RAM via Docker /containers/{id}/stats.
    Stats are gathered with bounded concurrency (16 parallel calls, 4 s
    timeout each — measured ~1 s per call against tecnativa proxy under
    moderate load) so a slow stats response can't stall the endpoint.
    Result cached in module-level _container_stats_cache for 30 s — UI
    polls every 30 s, no point re-collecting on every call.
    """
    try:
        code, body = _docker_request("GET", "/containers/json?all=1")
    except HTTPException:
        return {"containers": [], "unavailable": True, "reason": "docker-socket-proxy not configured"}
    if code != 200:
        return {"containers": [], "unavailable": True, "reason": f"docker proxy returned {code}"}
    try:
        arr = json.loads(body or "[]")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"docker parse error: {e}")
    project = _resolve_compose_project(arr)

    # INT-030: collect stats only for running containers
    running_ids = []
    filtered = []
    now = time.time()
    for c in arr:
        if project:
            c_proj = (c.get("Labels") or {}).get("com.docker.compose.project")
            if c_proj != project:
                continue
        filtered.append(c)
        if c.get("State") == "running":
            cid = (c.get("Id") or "")
            if cid:
                running_ids.append(cid)

    stats_by_id = _collect_container_stats(running_ids)

    out = []
    for c in filtered:
        names = c.get("Names") or []
        name = (names[0] if names else "").lstrip("/")
        created = c.get("Created") or 0
        uptime_s = max(0, int(now - created)) if created else 0
        cid = c.get("Id") or ""
        st = stats_by_id.get(cid, {})
        out.append({
            "name":     name,
            "image":    c.get("Image") or "",
            "status":   c.get("State") or "",       # running / exited / paused
            "health":   (c.get("Status") or "").lower(),
            "uptime_s": uptime_s,
            "id":       cid[:12],
            "cpu_pct":  st.get("cpu_pct"),     # None when not collected (stopped, timed out)
            "ram_mb":   st.get("ram_mb"),
        })
    return {
        "containers": out,
        "count": len(out),
        "docker_host": _DOCKER_HOST,
        "compose_project": project,
    }


# INT-030: container stats cache (30 s TTL) and one-shot stats fetcher.
_container_stats_cache: dict = {"ts": 0.0, "by_id": {}}
_CONTAINER_STATS_TTL_S = 30.0
# INT-030-FOLLOWUP (I-3): singleton ThreadPoolExecutor reused across calls so
# every UI poll doesn't spin up a fresh pool. Sized for ~8 concurrent
# strategies + manager + redis + postgres + sockets — header room over the
# typical 4-strategy install but bounded so we don't hammer the
# docker-socket-proxy under hot-start surge.
import concurrent.futures as _cf
_STATS_EXECUTOR = _cf.ThreadPoolExecutor(max_workers=8, thread_name_prefix="container-stats")


def _collect_container_stats(ids: list) -> dict:
    """Return {container_id: {cpu_pct, ram_mb}} for the given IDs.

    Uses /containers/{id}/stats?stream=false from the docker-socket-proxy.
    Bounded by a 1.5 s per-call timeout and a 16-worker thread pool so a
    slow daemon can't stall the /admin/containers endpoint. Result cached
    for 30 s because the UI polls /admin/containers every 30 s anyway.
    """
    if not ids:
        return {}
    now = time.time()
    cache = _container_stats_cache
    if (now - cache["ts"]) < _CONTAINER_STATS_TTL_S and cache["by_id"]:
        return {cid: cache["by_id"].get(cid, {}) for cid in ids}

    def _one(cid: str) -> tuple:
        try:
            code, body = _docker_request(
                "GET", f"/containers/{cid}/stats?stream=false", timeout=4.0,
            )
            if code != 200 or not body:
                return cid, {}
            d = json.loads(body)
            # Docker stats CPU calculation:
            #   cpu_pct = (cpu_total_delta / system_cpu_delta) * online_cpus * 100
            cpu = d.get("cpu_stats") or {}
            pre = d.get("precpu_stats") or {}
            cpu_total = (cpu.get("cpu_usage") or {}).get("total_usage") or 0
            pre_cpu_total = (pre.get("cpu_usage") or {}).get("total_usage") or 0
            sys_cur = cpu.get("system_cpu_usage") or 0
            sys_pre = pre.get("system_cpu_usage") or 0
            online = cpu.get("online_cpus") or 1
            cpu_pct = None
            cpu_delta = cpu_total - pre_cpu_total
            sys_delta = sys_cur - sys_pre
            if cpu_delta > 0 and sys_delta > 0:
                cpu_pct = round((cpu_delta / sys_delta) * online * 100, 1)
            ram_bytes = (d.get("memory_stats") or {}).get("usage") or 0
            ram_mb = round(ram_bytes / (1024 * 1024), 1) if ram_bytes else None
            return cid, {"cpu_pct": cpu_pct, "ram_mb": ram_mb}
        except Exception as exc:
            log.debug(f"[container-stats] {cid[:12]} failed: {exc}")
            return cid, {}

    # INT-030 + INT-030-FOLLOWUP (I-3): use the module-level singleton
    # executor. as_completed with an outer wallclock budget means a single
    # hung container can't consume the whole window — partial results land
    # in the cache and missing entries render as "—" in the UI.
    # INT-030 + INT-030-FOLLOWUP-2 (review found this raised TimeoutError when
    # any future hadn't completed by the deadline, surfacing as HTTP 500).
    # Fix: wrap as_completed in a try/except for TimeoutError so partial
    # results are returned cleanly. Using concurrent.futures.wait with
    # FIRST_COMPLETED is even safer — it returns done/not-done sets without
    # raising on incomplete futures.
    out = {cid: {} for cid in ids}
    futures = {_STATS_EXECUTOR.submit(_one, cid): cid for cid in ids}
    budget = 5.0   # outer wallclock budget across all containers
    try:
        done, not_done = _cf.wait(list(futures.keys()), timeout=budget,
                                  return_when=_cf.ALL_COMPLETED)
    except Exception as exc:
        log.debug(f"[container-stats] wait error: {exc}")
        done, not_done = set(), set(futures.keys())
    for fut in done:
        try:
            cid, stats = fut.result(timeout=0.1)
            out[cid] = stats
        except Exception as exc:
            log.debug(f"[container-stats] future failed: {exc}")
    # Cancel still-pending futures so they don't pollute the singleton.
    for fut in not_done:
        try: fut.cancel()
        except Exception: pass
    _container_stats_cache["ts"]    = now
    _container_stats_cache["by_id"] = out
    return out


@app.post("/api/v1/admin/container/{name}/restart")
def restart_container(name: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_.\\-]{1,128}$")], _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Restart a docker container by name."""
    if not re.fullmatch(r"[a-zA-Z0-9_.\-]+", name):
        raise HTTPException(400, "invalid container name")
    code, body = _docker_request("POST", f"/containers/{name}/restart?t=10", timeout=30)
    if code not in (204, 304):
        raise HTTPException(502, f"docker restart failed: {code} {body[:200].decode('utf-8','replace')}")
    _audit_v3("restart_container", target=name, actor=_.get("sub", "web_ui"))
    return {"result": "restarted", "container": name}


@app.post("/api/v1/admin/container/{name}/stop")
def stop_container_by_name(name: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_.\\-]{1,128}$")],
                            _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Stop a docker container by name."""
    if not re.fullmatch(r"[a-zA-Z0-9_.\-]+", name):
        raise HTTPException(400, "invalid container name")
    code, body = _docker_request("POST", f"/containers/{name}/stop?t=10", timeout=30)
    if code not in (204, 304):
        raise HTTPException(502, f"docker stop failed: {code} {body[:200].decode('utf-8','replace')}")
    _audit_v3("stop_container", target=name, actor=_.get("sub", "web_ui"))
    return {"result": "stopped", "container": name}


# ─────────────────────────────────────────────────────────────────────────────
# Heartbeat + manager + logs
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/v1/admin/heartbeats/clear")
def clear_stale_heartbeats(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Mark strategies with stale heartbeats as offline (sets last_heartbeat=NULL).

    A heartbeat is "stale" when older than 2× the strategy's poll_interval_s.
    Strategies re-announce on next heartbeat and state returns to online.
    """
    cutoff_mult = 2.0
    now = time.time()
    cleared = []
    with get_db() as db:
        rows = db.execute("SELECT id, poll_interval_s, last_heartbeat FROM strategies").fetchall()
        for r in rows:
            hb = r["last_heartbeat"]
            poll = r["poll_interval_s"] or 1800
            if hb and (now - float(hb)) > (cutoff_mult * poll):
                db.execute(
                    "UPDATE strategies SET last_heartbeat=NULL, status='offline' WHERE id=?",
                    (r["id"],)
                )
                cleared.append(r["id"])
        db.commit()
    _audit_v3("clear_stale_heartbeats", target=",".join(cleared) or "none", actor=_.get("sub", "web_ui"))
    return {"cleared": cleared, "count": len(cleared)}


@app.post("/api/v1/admin/manager/restart")
def restart_manager(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Request a manager process restart.

    Exits with code 0 after a 1s delay. The container's restart policy
    (``unless-stopped``) brings it back up. Caller gets an immediate 202.
    """
    _audit_v3("restart_manager", result="pending", actor=_.get("sub", "web_ui"))
    def _exit_later():
        time.sleep(1.2)
        log.warning("[admin] manager restart requested — exiting")
        os._exit(0)
    threading.Thread(target=_exit_later, daemon=True).start()
    return Response(status_code=202, content='{"status":"restart_queued"}',
                    media_type="application/json")


@app.get("/api/v1/admin/logs/archive")
def archive_logs(
    hours: int = Query(24, ge=1, le=168),
    _=Depends(_require_authed),
):
    """Stream a tar.gz of recent container logs for every strategy + manager."""
    import io, tarfile
    since = int((time.time() - hours * 3600) * 1e9)  # docker API wants nanoseconds
    # Fetch container list to know which to include
    code, raw = _docker_request("GET", "/containers/json?all=0")
    if code != 200:
        raise HTTPException(502, f"docker proxy returned {code}")
    containers = json.loads(raw or "[]")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for c in containers:
            name = (c.get("Names") or [""])[0].lstrip("/")
            if not name:
                continue
            try:
                url = f"/containers/{name}/logs?stdout=1&stderr=1&timestamps=1&tail=5000"
                _, logs = _docker_request("GET", url, timeout=30)
                # Strip multiplex framing
                decoded = []
                off = 0
                while off + 8 <= len(logs):
                    sz = struct.unpack_from(">I", logs, off + 4)[0]
                    off += 8
                    if off + sz > len(logs):
                        break
                    decoded.append(logs[off:off+sz].decode("utf-8", errors="replace"))
                    off += sz
                data = ("".join(decoded)).encode("utf-8")
                info = tarfile.TarInfo(name=f"{name}.log")
                info.size = len(data)
                info.mtime = int(time.time())
                tar.addfile(info, io.BytesIO(data))
            except Exception as e:
                log.warning(f"[logs-archive] {name}: {e}")
                continue
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="application/gzip",
        headers={"Content-Disposition": f'attachment; filename="nautilus_logs_{int(time.time())}.tar.gz"'}
    )


# ─────────────────────────────────────────────────────────────────────────────
# PostgreSQL admin — backup / vacuum / migrate
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/v1/admin/pg/vacuum")
def pg_vacuum(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Run VACUUM ANALYZE on hot tables (live_trades, order_events, fills).

    Autocommit required for VACUUM. Runs synchronously — typically completes
    in a few seconds for normal-sized tables.
    """
    if _pg_conn is None:
        raise HTTPException(503, "PostgreSQL not configured")
    tables = ["live_trades", "order_events", "fills"]
    ran = []
    errs = []
    try:
        with _pg_conn.connection() as pg_conn:
            pg_conn.set_isolation_level(0)  # AUTOCOMMIT
            with pg_conn.cursor() as cur:
                for t in tables:
                    try:
                        cur.execute(f"VACUUM ANALYZE {t}")
                        ran.append(t)
                    except Exception as e:
                        errs.append({"table": t, "error": str(e)})
    except Exception as e:
        raise HTTPException(500, f"vacuum failed: {e}")
    _audit_v3("pg_vacuum", target=",".join(ran),
              result="success" if not errs else "partial",
              actor=_.get("sub", "web_ui"))
    return {"vacuumed": ran, "errors": errs}


@app.post("/api/v1/admin/pg/backup")
def pg_backup(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Write a pg_dump snapshot to /backups/.

    Item 51-C/c (2026-04-26): manager image now ships pg_dump
    (postgresql-client added to Dockerfile). /backups is a host bind-
    mount so the dump persists across manager restarts and can be
    fetched off-host. Resolves DSN from secret file when env override
    is absent — the Docker secrets layout was the reason the original
    endpoint always 503'd.
    """
    import subprocess

    def _resolve_dsn() -> str:
        for env_key in ("POSTGRES_DSN", "TRADING_OPS_DSN"):
            v = (os.environ.get(env_key) or "").strip()
            if v:
                return v
        for env_key in ("POSTGRES_DSN_FILE", "TRADING_OPS_DSN_FILE"):
            p = (os.environ.get(env_key) or "").strip()
            if p:
                try:
                    return open(p).read().strip()
                except OSError:
                    continue
        return ""

    dsn = _resolve_dsn()
    if not dsn:
        raise HTTPException(503, "no POSTGRES_DSN configured")
    backup_dir = os.environ.get("NAUTILUS_BACKUP_DIR", "/backups")
    try:
        os.makedirs(backup_dir, exist_ok=True)
    except OSError as e:
        raise HTTPException(500, f"cannot create backup dir: {e}")
    ts = int(time.time())
    fname = f"nautilus_pg_{ts}.dump"
    path = os.path.join(backup_dir, fname)
    # Parse DSN so we can pass the password via the subprocess env (PGPASSWORD)
    # instead of as an argv element. argv is visible to anyone with read access
    # to /proc/<pid>/cmdline (e.g. another process inside the same container,
    # an attacker with code-exec via a hypothetical injection bug). The env
    # of a child process is only readable by root and the process owner — much
    # tighter blast radius.
    from urllib.parse import urlparse, unquote
    try:
        u = urlparse(dsn)
    except ValueError as e:
        raise HTTPException(500, f"invalid DSN: {e}")
    if u.scheme not in ("postgres", "postgresql"):
        raise HTTPException(500, f"unsupported DSN scheme: {u.scheme!r}")
    pg_host = u.hostname or ""
    pg_port = str(u.port or 5432)
    pg_user = unquote(u.username or "")
    pg_password = unquote(u.password or "")
    pg_db = (u.path or "/").lstrip("/")
    if not (pg_host and pg_user and pg_db):
        raise HTTPException(500, "DSN missing host/user/database")
    pg_env = {**os.environ}
    if pg_password:
        pg_env["PGPASSWORD"] = pg_password
    # INT-013C + INT-013-FOLLOWUP-2 (C-1 from review): hold the advisory lock
    # on a DEDICATED psycopg2 connection — NOT a pooled checkout. Pre-fix the
    # 32-slot pool was pinned for up to 30 min during a backup, AND the
    # per-checkout SET statement_timeout=60s would fire on the eventual
    # pg_advisory_unlock and leak the lock (rollback does NOT release session
    # advisory locks). Dedicated conn means the dump cannot starve the pool
    # nor leak locks back into it.
    BACKUP_ADVISORY_KEY = 8096_8096

    # Resolve DSN — same path the pool uses, but we connect fresh so we can
    # override session settings without touching pool conns.
    try:
        from db import get_db_dsn  # type: ignore
    except ImportError:
        from .db import get_db_dsn  # type: ignore
    try:
        _backup_dsn = get_db_dsn()
    except Exception as exc:
        raise HTTPException(500, f"backup DSN resolution failed: {exc}")

    _backup_conn = None
    try:
        try:
            _backup_conn = psycopg2.connect(_backup_dsn, connect_timeout=5)
            _backup_conn.autocommit = True   # advisory lock held for the session
        except Exception as exc:
            raise HTTPException(503, f"backup conn failed: {exc}")

        # Disable the per-role 60 s statement_timeout for THIS session only.
        # Long lock_timeout is fine; the actual pg_dump runs as a subprocess
        # over its own DB conn, so the session timeout here would only ever
        # affect the unlock call.
        with _backup_conn.cursor() as _lc:
            _lc.execute("SET statement_timeout = 0; SET lock_timeout = 0")
            _lc.execute("SELECT pg_try_advisory_lock(%s)", (BACKUP_ADVISORY_KEY,))
            got_lock = bool(_lc.fetchone()[0])
        if not got_lock:
            _audit_v3("pg_backup_skipped", target=fname, detail="another backup in progress", actor=_.get("sub", "web_ui"))
            raise HTTPException(409, "another pg_dump is in progress; skipping")

        try:
            cmd = [
                "pg_dump",
                "--host", pg_host,
                "--port", pg_port,
                "--username", pg_user,
                "--dbname", pg_db,
                "--format=custom",
                "--compress=6",
                "--no-password",
                # INT-013C: fail fast if locks aren't available within 120s
                # instead of queueing forever behind operator DDL.
                "--lock-wait-timeout=120000",
            ]
            with open(path, "wb") as fh:
                p = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.PIPE, env=pg_env)
                # INT-013C: 30 min hard wall-clock kill (was 600 s; raised
                # to accommodate larger DBs while still bounded).
                _, err = p.communicate(timeout=1800)
                if p.returncode != 0:
                    raise RuntimeError(err.decode("utf-8", errors="replace")[:500])
        finally:
            # Best-effort unlock; even if it fails, closing the connection
            # below will release the session-scoped advisory lock.
            try:
                with _backup_conn.cursor() as _lc2:
                    _lc2.execute("SELECT pg_advisory_unlock(%s)", (BACKUP_ADVISORY_KEY,))
            except Exception as exc:
                log.warning(f"[pg_backup] advisory_unlock failed (closing conn anyway): {exc}")
    except HTTPException:
        raise
    except FileNotFoundError:
        raise HTTPException(500, "pg_dump not found in PATH (install postgresql-client in image)")
    except Exception as e:
        try: os.remove(path)
        except OSError: pass
        raise HTTPException(500, f"backup failed: {e}")
    finally:
        # INT-013-FOLLOWUP-2 (C-1): always close the dedicated backup conn so
        # the session-scoped advisory lock is released even on exception.
        if _backup_conn is not None:
            try: _backup_conn.close()
            except Exception: pass
    size = os.path.getsize(path)
    _audit_v3("pg_backup", target=fname, detail=f"{size} bytes", actor=_.get("sub", "web_ui"))
    return {"filename": fname, "path": path, "size": size}


@app.post("/api/v1/admin/pg/migrate")
def pg_migrate(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Re-apply PG init SQL files idempotently.

    Reads the init SQL files from /app/db/pg_init/ and executes them in order.
    All SQL uses ``CREATE ... IF NOT EXISTS`` so it is safe to re-run.
    """
    applied = []
    errs = []
    if _pg_conn is None:
        return {"applied": [], "errors": [{"file": "pg_conn", "error": "PG pool not initialised"}]}
    pg_init_dir = Path("/app/db/pg_init")
    if pg_init_dir.exists():
        for f in sorted(pg_init_dir.glob("*.sql")):
            try:
                with _pg_conn.connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(f.read_text())  # full file — PG parses dollar-quoting natively
                    conn.commit()
                applied.append(f"pg:{f.name}")
            except Exception as e:
                errs.append({"file": f"pg:{f.name}", "error": str(e)[:200]})
    else:
        errs.append({"file": "pg_init_dir", "error": f"{pg_init_dir} not found"})
    _audit_v3("pg_migrate", target=",".join(applied),
              result="success" if not errs else "partial",
              actor=_.get("sub", "web_ui"))
    return {"applied": applied, "errors": errs}


@app.post("/api/v1/admin/kill_switch/reset")
def reset_kill_switch_flag(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Reset every strategy's risk state from HALTED/REDUCING back to ACTIVE."""
    with get_db() as db:
        rows = db.execute("SELECT id FROM strategies").fetchall()
    enqueued = []
    for r in rows:
        sid = r["id"]
        try:
            _queue_command(sid, "set_risk_state", {"state": "ACTIVE"})
            enqueued.append(sid)
        except Exception as e:
            log.warning(f"[kill-reset] {sid}: {e}")
    _audit_v3("reset_kill_switch", target=",".join(enqueued), actor=_.get("sub", "web_ui"))
    return {"reset": enqueued, "count": len(enqueued)}


# ─────────────────────────────────────────────────────────────────────────────
# Reports — Failed entries (REJECTED/DENIED order events for the UI table)
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/reports/failed-entries")
def get_failed_entries(
    limit:  int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    hours: int = Query(24, ge=1, le=168),
    _=Depends(_require_authed),
):
    """Recent order rejections/denials for the Portfolio Failed Entries table.

    Sourced from PG ``order_events`` where event_type IN (REJECTED, DENIED).
    Shape aligns with the MOCK.failedEntries format the V3 UI expects.
    """
    since_ns = int((datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp() * 1e9)
    try:
        with get_db() as db:
            # Item 40: dismissed_at column added by 30_order_events_dismissal.sql.
            # Operator-cleared rows drop out of the panel here, server-side, so
            # the queue stays clean across browser reloads + multiple operators.
            rows = db.execute("""
                SELECT id, event_type, strategy_id, instrument_id, client_order_id,
                       side, order_type, quantity, avg_px, reason, ts_event
                FROM order_events
                WHERE event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED')
                  AND ts_event >= ?
                  AND dismissed_at IS NULL
                ORDER BY ts_event DESC
                LIMIT ? OFFSET ?
            """, (since_ns, limit, offset)).fetchall()
            # Item 29: order_events.strategy_id stores the NT actor name
            # (e.g. "Newstrategy4dcaCTL_NTStrategy-000"), but operator action
            # endpoints (RETRY/MODIFY → /orders/resubmit) are keyed by the
            # manager sid (e.g. "ns4dca_ctl_binance_nt"). The bridge actor
            # writes the mapping to metadata.nt_strategy_id on first capture.
            map_rows = db.execute(
                "SELECT strategy_id, value FROM metadata WHERE key=?",
                ("nt_strategy_id",),
            ).fetchall()
            actor_to_sid = {str(r.get("value")): str(r.get("strategy_id")) for r in map_rows}
    except Exception as e:
        raise HTTPException(500, f"failed-entries query failed: {e}")
    entries = []
    for r in rows:
        nt_actor = r.get("strategy_id")
        manager_sid = actor_to_sid.get(str(nt_actor), nt_actor)
        entries.append({
            "id":         r.get("client_order_id") or f"evt-{int(time.time()*1e6)}",
            # Item 40: row id needed by the dismiss endpoint so the
            # operator can clear individual rows or the whole panel.
            "row_id":     r.get("id"),
            "strat":      manager_sid,
            "sym":        _normalize_operator_retry_symbol(r.get("instrument_id")),
            "side":   str(r.get("side") or "").lower(),
            "qty":    float(r.get("quantity") or 0),
            "px":     float(r.get("avg_px") or 0),
            "t":      int(r.get("ts_event") or 0) // 1_000_000,
            "err":    r.get("reason") or r.get("event_type") or "REJECTED",
            "hint":   "",
            "leg":    1,
            "event_type": r.get("event_type"),
            "order_type": r.get("order_type"),
        })
    return {"entries": entries, "count": len(entries)}


@app.post("/api/v1/reports/failed-entries/dismiss")
def dismiss_failed_entries(
    body: dict,
    _=Depends(_require_authed),
    _csrf=Depends(require_csrf_token),
):
    """Item 40: dismiss one or more rows from the Failed Entries panel.

    Operator-clearable, server-side, durable across browser reloads and
    visible to every operator (not localStorage-private). Two payload
    shapes accepted:

      {"row_ids": [123, 456, ...]}        # exact rows
      {"strategy": "ns4...", "symbol": "AXSUSDT.BINANCE"}   # whole group
      {"all": true}                       # bulk-clear every visible
                                          # rejection in the last 24h

    "Dismissal" sets order_events.dismissed_at = now(); the row stays in
    the audit log forever, just stops appearing in the panel. There is
    no undo from the UI; an operator who wants to resurface a row can
    UPDATE order_events SET dismissed_at = NULL directly.
    """
    row_ids = body.get("row_ids") or []
    strategy = (body.get("strategy") or body.get("strategy_id") or "").strip()
    symbol   = (body.get("symbol") or "").strip()
    clear_all = bool(body.get("all"))

    if not (row_ids or (strategy and symbol) or clear_all):
        raise HTTPException(400, "Provide row_ids, (strategy, symbol), or all=true")

    # Translate manager sid → NT actor name for the WHERE clause (order_events
    # stores the NT runtime StrategyId — same direction as item 51-B).
    sid_to_actor: dict = {}
    with get_db() as db:
        if strategy:
            map_rows = db.execute(
                "SELECT strategy_id, value FROM metadata WHERE key=?",
                ("nt_strategy_id",),
            ).fetchall()
            sid_to_actor = {str(r["strategy_id"]): str(r["value"]) for r in map_rows}
            actor = sid_to_actor.get(strategy, strategy)

        if row_ids:
            placeholders = ",".join(["?"] * len(row_ids))
            db.execute(
                f"UPDATE order_events SET dismissed_at = now() "
                f"WHERE id IN ({placeholders}) AND dismissed_at IS NULL",
                list(row_ids),
            )
        elif strategy and symbol:
            db.execute(
                "UPDATE order_events SET dismissed_at = now() "
                "WHERE strategy_id = ? AND instrument_id = ? AND dismissed_at IS NULL "
                "AND event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED')",
                (actor, symbol),
            )
        elif clear_all:
            since_ns = int((datetime.now(timezone.utc) - timedelta(hours=24)).timestamp() * 1e9)
            db.execute(
                "UPDATE order_events SET dismissed_at = now() "
                "WHERE event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED') "
                "AND ts_event >= ? AND dismissed_at IS NULL",
                (since_ns,),
            )
        db.commit()
    return {"status": "ok"}


# ═════════════════════════════════════════════════════════════════════════════
# V3 dashboard — missing-table backing endpoints
# ═════════════════════════════════════════════════════════════════════════════
# Every UI table that previously read mock data now has a real source. These
# endpoints aggregate + derive state from the existing SQLite/PG tables so the
# dashboard shows authentic operational data, never static placeholders.
# ═════════════════════════════════════════════════════════════════════════════


@app.get("/api/v1/admin/session")
def admin_session(_=Depends(_require_authed)):
    """Return the current authenticated session info — used by V3 SessionChip.

    Role is hardcoded to 'operator' (single-user system). Timeout comes from
    JWT TTL constants. Because we authenticate via an HttpOnly cookie, the UI
    calls this instead of trying to parse the JWT client-side.
    """
    import auth
    return {
        "user":              "operator",
        "role":              "operator",
        "login_at_ms":       int(time.time() * 1000),   # session re-verified now
        "last_activity_ms":  int(time.time() * 1000),
        "access_ttl_s":      getattr(auth, "_ACCESS_TOKEN_TTL", 900),
        "refresh_ttl_s":     getattr(auth, "_REFRESH_TOKEN_TTL", 2592000),
        "csrf_ok":           True,
        "mfa_ok":            False,
    }


@app.get("/api/v1/admin/nui_metadata")
def admin_nui_metadata(_=Depends(_require_authed)):
    """System-wide nui_metadata table — merges metadata rows whose strategy_id
    is ``__system__`` (global settings) into one list. Also surfaces high-value
    keys that the V3 MetadataTab displays.
    """
    with get_db() as db:
        rows = db.execute(
            "SELECT strategy_id, key, value, updated_at FROM metadata "
            "WHERE strategy_id='__system__' "
            "OR key IN ('schema_version','kill_switch','market_direction','maintenance_mode',"
            "          'telegram_enabled','last_manual_recon','portfolio_stats_interval_s',"
            "          'regime_classify_interval_h') "
            "ORDER BY updated_at DESC"
        ).fetchall()
    editable_keys = {"kill_switch", "market_direction", "maintenance_mode",
                     "telegram_enabled", "portfolio_stats_interval_s",
                     "regime_classify_interval_h"}
    out = []
    for r in rows:
        out.append({
            "k":        r["key"],
            "v":        r["value"],
            "scope":    "system" if r["strategy_id"] == "__system__" else r["strategy_id"],
            "updated":  int((r["updated_at"] or 0) * 1000),
            "editable": r["key"] in editable_keys,
        })
    return {"metadata": out, "count": len(out)}


@app.post("/api/v1/admin/nui_metadata/{key}")
def set_nui_metadata(key: str, body: dict,
                     _=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
    """Update or insert a system-wide metadata key."""
    value = body.get("value")
    if value is None:
        raise HTTPException(400, "value is required")
    value = str(value)
    with get_db() as db:
        db.execute(
            "INSERT INTO metadata (strategy_id, key, value, updated_at) "
            "VALUES ('__system__', ?, ?, ?) "
            "ON CONFLICT(strategy_id, key) DO UPDATE "
            "SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, time.time()),
        )
        db.commit()
    _audit_v3("set_nui_metadata", target=key, detail=value[:100], actor=_.get("sub", "web_ui"))
    return {"key": key, "value": value}


@app.get("/api/v1/admin/datafeeds")
def admin_datafeeds(_=Depends(_require_authed)):
    """Report freshness of core market-data feeds.

    Uses the PG market-data pool if configured; otherwise returns best-effort
    metadata from strategy ``last_data_ts`` fields.
    """
    feeds: list[dict] = []
    now = time.time()

    # Per-strategy data freshness from last_data_ts on the strategies table.
    with get_db() as db:
        rows = db.execute(
            "SELECT id, last_data_ts, data_interval_s FROM strategies"
        ).fetchall()
    for r in rows:
        last = r["last_data_ts"]
        if last:
            age_s = max(0, now - float(last))
            expected = r["data_interval_s"] or 1800
            status = "fresh" if age_s < expected * 2 else "stale"
            feeds.append({
                "feed":      f"{r['id']} · market data",
                "lastFetchMs": int(float(last) * 1000),
                "interval":  f"{expected}s",
                "rows":      0,
                "status":    status,
                "ageS":      int(age_s),
            })

    # PG market-data candle counts (if pool available)
    if _pg_marketdata_conn is not None:
        try:
            with _pg_marketdata_conn.connection() as pg_conn:
                with pg_conn.cursor() as cur:
                    try:
                        cur.execute("SELECT COUNT(*), MAX(ts) FROM candles")
                        count, latest = cur.fetchone()
                        age_s = (now - latest.timestamp()) if latest else None
                        feeds.append({
                            "feed":        "PG candles (OHLCV)",
                            "lastFetchMs": int(latest.timestamp() * 1000) if latest else 0,
                            "interval":    "varies",
                            "rows":        int(count or 0),
                            "status":      "fresh" if (age_s is not None and age_s < 21600) else "stale",
                            "ageS":        int(age_s or 0),
                        })
                    except Exception:
                        pass
                    try:
                        cur.execute("SELECT COUNT(*), MAX(timestamp) FROM funding_rates")
                        count, latest = cur.fetchone()
                        if latest:
                            if hasattr(latest, "timestamp"):
                                latest_ts = latest.timestamp()
                            else:
                                latest_ts = float(latest)
                            age_s = now - latest_ts
                            # 8h cadence — alert if older than 10h (one missed cycle)
                            feeds.append({
                                "feed":        "PG funding_rates",
                                "lastFetchMs": int(latest_ts * 1000),
                                "interval":    "8h",
                                "rows":        int(count or 0),
                                "status":      "fresh" if age_s < 36000 else "stale",
                                "ageS":        int(age_s),
                            })
                    except Exception:
                        pass
        except Exception as exc:
            log.debug(f"[datafeeds] PG error: {exc}")

    return {"feeds": feeds, "count": len(feeds), "checked_at_ms": int(now * 1000)}


@app.get("/api/v1/admin/sse_clients")
def admin_sse_clients(_=Depends(_require_authed)):
    """Return live SSE subscriber list + per-topic event counters.

    Uses the module-level registry we maintain in the SSE broadcaster.
    """
    clients = []
    topics = []
    try:
        # These globals are populated by the broadcaster; fall back to empty
        reg = getattr(app.state, "_sse_registry", None) or {"clients": [], "topics": {}}
        for c in reg.get("clients", []):
            clients.append({
                "id":            c.get("id") or "unknown",
                "ip":            c.get("ip") or "",
                "ua":            c.get("ua") or "",
                "connected_at":  int((c.get("connected_at") or 0) * 1000),
                "sent":          int(c.get("sent") or 0),
            })
        raw_topics = reg.get("topics", {})
        topic_iter = raw_topics.values() if isinstance(raw_topics, dict) else raw_topics
        for t in topic_iter:
            topics.append({
                "topic":      t.get("topic") or "",
                "evt_per_s":  float(t.get("evt_per_s") or 0),
                "last_evt":   int((t.get("last_evt") or 0) * 1000),
                "clients":    int(t.get("clients") or 0),
            })
    except Exception as exc:
        log.debug(f"[sse_clients] registry unavailable: {exc}")
    return {"clients": clients, "topics": topics,
            "count": len(clients), "topic_count": len(topics)}


@app.get("/api/v1/admin/pg_subscribers")
def admin_pg_subs(_=Depends(_require_authed)):
    """Report PG writer threads + rows/min for the data pipeline panel.

    Computes from recent rows in live_trades / order_events / fills over the
    last 60 seconds. Cheap aggregate — acceptable for a 10s-poll dashboard.
    """
    out = []
    now = time.time()
    if _pg_conn is None:
        return {"subscribers": out, "count": 0, "_reason": "pg_not_configured"}
    tables = [
        ("live_trades_writer",  "live_trades",  "updated_at"),
        ("order_events_writer", "order_events", "created_at"),
        ("fills_writer",        "fills",        "created_at"),
    ]
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                for name, tbl, ts_col in tables:
                    try:
                        cur.execute(
                            f"SELECT COUNT(*), MAX({ts_col}) "
                            f"FROM {tbl} WHERE {ts_col} > NOW() - INTERVAL '60 seconds'"
                        )
                        count, latest = cur.fetchone()
                        last_write_s = int(now - latest.timestamp()) if latest else 9999
                        out.append({
                            "name":         name,
                            "state":        "running" if count and count > 0 else "idle",
                            "last_write_s": last_write_s,
                            "rows_per_min": int(count or 0),
                        })
                    except Exception as e:
                        log.debug(f"[pg_subs] {tbl}: {e}")
                        out.append({"name": name, "state": "error",
                                    "last_write_s": 9999, "rows_per_min": 0})
    except Exception as exc:
        log.debug(f"[pg_subs] connection error: {exc}")
    return {"subscribers": out, "count": len(out)}


# ─────────────────────────────────────────────────────────────────────────────
# P2-1: System resource stats (psutil)
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/admin/system-stats")
def admin_system_stats(_=Depends(_require_authed)):
    """Host-level resource snapshot: cpu, ram, disk, load, uptime."""
    try:
        import psutil
        vm   = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        load = psutil.getloadavg()
        boot = psutil.boot_time()
        return {
            "ts":          time.time(),
            "cpu_pct":     psutil.cpu_percent(interval=0.1),
            "ram_pct":     vm.percent,
            "ram_used_mb": round(vm.used / 1e6),
            "ram_total_mb":round(vm.total / 1e6),
            "disk_pct":    disk.percent,
            "disk_used_gb":round(disk.used / 1e9, 1),
            "disk_total_gb":round(disk.total / 1e9, 1),
            "load_1m":     round(load[0], 2),
            "load_5m":     round(load[1], 2),
            "uptime_s":    int(time.time() - boot),
        }
    except ImportError:
        return {"ts": time.time(), "_note": "psutil not installed"}
    except Exception as exc:
        return {"ts": time.time(), "_error": str(exc)}


# ─────────────────────────────────────────────────────────────────────────────
# P2-2: PostgreSQL database stats
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/admin/db-stats")
def admin_db_stats(_=Depends(_require_authed)):
    """PG connection count, live_trades totals, schema version."""
    if _pg_conn is None:
        return {"ts": time.time(), "_reason": "pg_not_configured"}
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                # Connection count from pg_stat_activity
                cur.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                )
                conn_count = cur.fetchone()[0] or 0

                # Max connections from pg_settings
                cur.execute("SELECT setting::int FROM pg_settings WHERE name='max_connections'")
                max_conn = cur.fetchone()[0] or 100

                # live_trades open/closed
                cur.execute(
                    "SELECT "
                    "  COUNT(*) FILTER (WHERE status IN ('open','active')) AS open_count,"
                    "  COUNT(*) FILTER (WHERE status NOT IN ('open','active') AND status IS NOT NULL) AS closed_count"
                    " FROM live_trades"
                )
                row = cur.fetchone()
                open_count   = row[0] or 0
                closed_count = row[1] or 0

        # Schema version from SQLite nui_metadata (faster than PG for this)
        schema_ver = "—"
        with get_db() as db:
            r = db.execute(
                "SELECT value FROM metadata WHERE strategy_id='__system__' AND key='schema_version'"
            ).fetchone()
            if r:
                schema_ver = r["value"]

        return {
            "ts":           time.time(),
            "conn_count":   conn_count,
            "max_conn":     max_conn,
            "open_trades":  open_count,
            "closed_trades":closed_count,
            "schema_version": schema_ver,
        }
    except Exception as exc:
        log.debug(f"[db-stats] {exc}")
        return {"ts": time.time(), "_error": str(exc)}


# ─────────────────────────────────────────────────────────────────────────────
# P3-4: OrphanPanel — list / mark-closed / purge orphan live_trades rows
# ─────────────────────────────────────────────────────────────────────────────
# Three classes of orphan surfaced to operators:
#   1. status='closed_orphan'         — already auto-closed by pg_healer
#   2. status='open' AND nt_position_id IS NULL — legacy pre-migration rows
#   3. status='open' older than stale_hours with no recent activity — suspects
# Operators can mark-closed (soft, reversible via DB) or purge (DELETE; guarded).


@app.get("/api/v1/admin/orphans")
def list_orphans(
    stale_hours: int = Query(default=24, ge=1, le=720),
    limit: int = Query(default=500, ge=1, le=5000),
    _=Depends(_require_authed),
):
    """Return orphan candidate rows. See module docstring for classifications."""
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT id, strategy_id, nt_position_id, symbol, pos_dir,
                           status, entry_ts, exit_ts, entry_price, qty
                    FROM live_trades
                    WHERE status = 'closed_orphan'
                       OR (status = 'open' AND nt_position_id IS NULL)
                       OR (status = 'open' AND entry_ts IS NOT NULL
                           AND entry_ts < now() - (%s || ' hours')::interval)
                    ORDER BY COALESCE(exit_ts, entry_ts) DESC NULLS LAST
                    LIMIT %s
                    """,
                    (str(stale_hours), limit),
                )
                rows = cur.fetchall()
        out = []
        for r in rows:
            kind = ("closed_orphan"  if r["status"] == "closed_orphan"
                    else "legacy_null" if r["nt_position_id"] is None
                    else "stale_open")
            out.append({**dict(r), "orphan_kind": kind})
        return {"ts": time.time(), "orphans": out, "count": len(out)}
    except Exception as exc:
        log.error(f"[orphans] list failed: {exc}")
        raise HTTPException(status_code=500, detail="Orphan list query failed")


@app.post("/api/v1/admin/orphans/mark-closed")
def mark_orphans_closed(body: dict,
                        _=Depends(_require_authed),
                        _csrf=Depends(require_csrf_token)):
    """Set status='closed_orphan' + exit_ts=now() on the given open rows."""
    ids = body.get("ids") or []
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, "ids (non-empty list) required")
    try:
        ids = [int(i) for i in ids]
    except (TypeError, ValueError):
        raise HTTPException(422, "ids must all be integers")
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                cur.execute(
                    "UPDATE live_trades SET status='closed_orphan', exit_ts=now() "
                    "WHERE id = ANY(%s) AND status='open'",
                    (ids,),
                )
                updated = cur.rowcount or 0
        _audit_v3("orphan_mark_closed", f"ids={ids}", "success", f"updated={updated}", actor=_.get("sub", "web_ui"))
        return {"ts": time.time(), "updated": updated}
    except Exception as exc:
        log.error(f"[orphans] mark-closed failed: {exc}")
        raise HTTPException(status_code=500, detail="Mark-closed failed")


@app.post("/api/v1/admin/orphans/purge")
def purge_orphans(body: dict,
                  _=Depends(_require_authed),
                  _csrf=Depends(require_csrf_token)):
    """Hard DELETE of closed_orphan rows. Requires {confirm: true} + ids list.

    Safety: refuses to delete rows still in status='open'. Operators must
    mark-closed first (two-step workflow prevents accidental data loss).
    """
    ids     = body.get("ids") or []
    confirm = bool(body.get("confirm"))
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, "ids (non-empty list) required")
    if not confirm:
        raise HTTPException(400, "confirm: true required to purge")
    try:
        ids = [int(i) for i in ids]
    except (TypeError, ValueError):
        raise HTTPException(422, "ids must all be integers")
    if _pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM live_trades "
                    "WHERE id = ANY(%s) AND status = 'closed_orphan'",
                    (ids,),
                )
                deleted = cur.rowcount or 0
        _audit_v3("orphan_purge", f"ids={ids}", "success", f"deleted={deleted}", actor=_.get("sub", "web_ui"))
        return {"ts": time.time(), "deleted": deleted}
    except Exception as exc:
        log.error(f"[orphans] purge failed: {exc}")
        raise HTTPException(status_code=500, detail="Purge failed")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("NAUTILUS_UI_PORT", "8095"))
    host = os.environ.get("NAUTILUS_UI_HOST", "127.0.0.1")
    uvicorn.run("manager:app", host=host, port=port, reload=False, workers=1, server_header=False)  # FIX-09
