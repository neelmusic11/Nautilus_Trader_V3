"""
NT-AUDIT-P2-002 extraction #5 — PG event stream ingestion and health probes.

Extracted from manager.py to reduce monolith size. Contains:
  - General PG LISTEN subscriber for ALL nautilus_events NOTIFY types
  - UPNL_TICK coalescing buffer (special path — high-frequency, needs merge)
  - SSE flusher thread for coalesced uPnL data
  - PG health probe (_probe_pg_upnl)
  - PG DSN resolution
  - Metrics for all event types
"""
# A3.T3: import-tolerance-allowlist:manager-sibling-fallbacks — pg_endpoints + db sibling imports


import os
import select
import time
import json
import threading
import logging
from pathlib import Path

log = logging.getLogger("nautilus_ui")

# ─────────────────────────────────────────────────────────────────────────────
# C9.9 uPnL stream — PG LISTEN ingress → coalesced SSE fan-out
# ─────────────────────────────────────────────────────────────────────────────

_UPNL_STREAM_ENABLED = os.environ.get(
    "NAUTILUS_UI_UPNL_STREAM_ENABLED", "true",
).strip().lower() in ("1", "true", "yes", "on")

try:
    _UPNL_FLUSH_HZ = float(os.environ.get("NAUTILUS_UI_UPNL_SSE_HZ", "1") or 1)
except ValueError:
    _UPNL_FLUSH_HZ = 1.0
_UPNL_FLUSH_HZ = max(0.1, min(50.0, _UPNL_FLUSH_HZ))

_UPNL_PG_CHANNEL = "nautilus_events"  # PG LISTEN channel name

_UPNL_STALE_THRESHOLD_S = 120.0  # ~24× nominal 5s UPNL_TICK cadence

# Sprint 6: Map PG NOTIFY event types to SSE event types.
# UPNL_TICK is special (coalesced buffer). All others → direct SSE broadcast.
_NOTIFY_TO_SSE_TYPE: dict[str, str] = {
    "QUOTE_TICK":          "quote_tick",
    "TRADE_TICK":          "trade_tick",
    "ORDER_EVENT":         "order_event",
    "RECON_ORDER_EVENT":   "recon_order_event",
    "TRADE_ENTRY":         "trade_entry",
    "TRADE_EXIT":          "trade_exit",
    "POSITION_CHANGED":    "position_changed",
    "POSITION_ADJUSTED":   "position_adjusted",
    "ACCOUNT_STATE":       "account_state",
    "COMPONENT_STATE":     "component_state",
    "COMPONENT_ALERT":     "component_alert",
    "WS_HEALTH":           "ws_health",
    "INSTRUMENT_STATUS":   "instrument_status",
    "INSTRUMENT_ALERT":    "instrument_alert",
    "RECONCILIATION_LOG":  "reconciliation_log",
    "RECONCILIATION_STATUS": "reconciliation_status",
    "RECONCILIATION_ALERT": "reconciliation_alert",
    "HEARTBEAT_STALE":     "heartbeat_stale",
    "HEARTBEAT_RECOVERED": "heartbeat_recovered",
    "CACHE_INTEGRITY_FAIL": "cache_integrity_fail",
    "POSITION_CHECK_DISCREPANCY": "position_check_discrepancy",
    "QUEUE_ALERT":         "queue_alert",
    "SIGNAL_EVENT":        "signal_event",
    "MSGBUS_DIAGNOSTIC":   "msgbus_diagnostic",
    "FUNDING_RATE":        "funding_rate",
    "INDEX_PRICE":         "index_price",
    "KILL_SWITCH":         "kill_switch",
    "KILL_SWITCH_ACK":     "kill_switch_ack",
    "FORCE_EXIT_ACK":      "force_exit_ack",
    "RISK_STATE_CHANGE":   "risk_state_change",
    "EXTERNAL_ORDER":      "external_order",
    "STATS_CALCULATED":    "stats_calculated",
    "VENUE_POSITIONS_SNAPSHOT": "venue_positions_snapshot",
}

# Metrics for general event stream (separate from uPnL metrics)
_event_stream_metrics = {
    "received":      0,    # total non-UPNL events received
    "broadcast":     0,    # events broadcast to SSE
    "unknown_types": 0,    # events with unmapped type (still broadcast as generic)
}

# Coalescing buffer: strategy_id → {"ts_ms": int, "positions": list[dict]}.
# Strategies publish the full open-position snapshot each tick, so the latest
# message supersedes any earlier unflushed one — no per-pid merge needed.
_upnl_buffer: dict[str, dict] = {}
_upnl_buffer_lock = threading.Lock()
_upnl_metrics = {
    "received":   0,
    "coalesced":  0,    # received messages that overwrote an unflushed one
    "flushed":    0,    # SSE frames emitted
    "parse_errs": 0,
    "last_emit_ts": 0.0,
}

# NT-AUDIT-P1-002 — PG subscriber liveness (read by /api/v1/admin/health).
_upnl_pg_state = {
    "connected":          False,
    "configured":         False,
    "last_event_ts":      0.0,
    "last_disconnect_ts": 0.0,
    "last_disconnect_reason": "",
    "connect_attempts":   0,
}
_upnl_pg_state_lock = threading.Lock()


def _resolve_pg_dsn_for_manager() -> str:
    """Read PG DSN from Docker secret or env var."""
    for secret_path in (
        "/run/secrets/trading_ops_dsn",
        "/run/secrets/pg_strategy_dsn",
        "/run/secrets/pg_dsn",
    ):
        try:
            text = Path(secret_path).read_text().strip()
            if text:
                return text
        except (OSError, PermissionError):
            pass
    for env_file_var in ("TRADING_OPS_DSN_FILE", "POSTGRES_DSN_FILE"):
        fpath = os.environ.get(env_file_var, "").strip()
        if not fpath:
            continue
        p = Path(fpath)
        if p.exists():
            text = p.read_text().strip()
            if text:
                return text
    direct = os.environ.get("TRADING_OPS_DSN", "").strip()
    if direct:
        return direct
    direct = os.environ.get("POSTGRES_DSN", "").strip()
    if direct:
        return direct
    return ""


# INT-014: shared signal between watchdog and subscriber. The subscriber
# checks this flag in its select() poll loop and force-closes the conn when
# set, triggering the outer reconnect path. Threading.Event chosen over a
# plain bool so the subscriber wakeup is deterministic.
_upnl_force_reconnect = threading.Event()


def _upnl_subscriber_watchdog(broadcast_sse_fn, threshold_s: float = 120.0,
                              check_period_s: float = 30.0):
    """INT-014: watchdog that detects 'connected but silent' subscriber state
    and forces a reconnect.

    Symptom from 2026-05-09 incident: _upnl_pg_state.connected=True but
    last_event_ts hadn't advanced for 11.7 hours. PG side may have silently
    closed the LISTEN session at the network/proxy layer; our select() poll
    keeps spinning without seeing any NOTIFY.

    Behavior:
      * Every check_period_s, examine state.connected and now-last_event_ts.
      * If connected AND silent for > threshold_s: log WARN, broadcast SSE
        'subscriber_stale', set _upnl_force_reconnect so the subscriber drops
        its conn and reconnects.
      * On the next event after a stale period, broadcast 'subscriber_recovered'.
    """
    last_alerted = False
    while True:
        try:
            time.sleep(check_period_s)
            with _upnl_pg_state_lock:
                connected = _upnl_pg_state["connected"]
                last_event = _upnl_pg_state["last_event_ts"]
            if not connected:
                last_alerted = False
                continue
            now = time.time()
            age = now - last_event if last_event else None
            if age is not None and age > threshold_s:
                if not last_alerted:
                    log.warning(
                        f"[upnl-watchdog] silent {int(age)}s > threshold {int(threshold_s)}s "
                        "— forcing reconnect"
                    )
                    try:
                        broadcast_sse_fn("subscriber_stale", {
                            "subsystem": "pg_upnl",
                            "last_event_age_s": age,
                            "threshold_s": threshold_s,
                        })
                    except Exception:
                        pass
                    last_alerted = True
                _upnl_force_reconnect.set()
            else:
                if last_alerted and age is not None and age < threshold_s:
                    try:
                        broadcast_sse_fn("subscriber_recovered", {
                            "subsystem": "pg_upnl",
                            "last_event_age_s": age,
                        })
                    except Exception:
                        pass
                    last_alerted = False
        except Exception as exc:
            log.debug(f"[upnl-watchdog] tick error (continuing): {exc}")


def _upnl_pg_subscriber(broadcast_sse_fn):
    """LISTEN on PG nautilus_events for ALL event types.

    UPNL_TICK: special path — coalesced into _upnl_buffer (flushed by _upnl_sse_flusher).
    All other types: broadcast directly to SSE via _broadcast_sse.

    Never raises — reconnects indefinitely.

    INT-014: respects _upnl_force_reconnect; when set, drops the current
    connection on the next select() wake and reconnects with backoff.

    Args:
        broadcast_sse_fn: The _broadcast_sse function from manager.py (dependency injection).
    """
    dsn = _resolve_pg_dsn_for_manager()
    if not dsn:
        log.warning("[event-sub] TRADING_OPS_DSN not configured — event stream subscriber idle")
        with _upnl_pg_state_lock:
            _upnl_pg_state["configured"] = False
            _upnl_pg_state["last_disconnect_reason"] = "TRADING_OPS_DSN not configured"
        return
    try:
        import psycopg2
        import psycopg2.extensions
    except ImportError:  # OK: import-tolerance:optional-postgres-driver
        log.warning("[event-sub] psycopg2 package not installed — event stream subscriber idle")
        with _upnl_pg_state_lock:
            _upnl_pg_state["configured"] = False
            _upnl_pg_state["last_disconnect_reason"] = "psycopg2 package not installed"
        return

    with _upnl_pg_state_lock:
        _upnl_pg_state["configured"] = True

    backoff = 1.0
    while True:
        conn = None
        try:
            with _upnl_pg_state_lock:
                _upnl_pg_state["connect_attempts"] += 1
            conn = psycopg2.connect(dsn, connect_timeout=5)
            conn.set_isolation_level(
                psycopg2.extensions.ISOLATION_LEVEL_AUTOCOMMIT
            )
            with conn.cursor() as cur:
                cur.execute(f"LISTEN {_UPNL_PG_CHANNEL}")
            log.info(f"[event-sub] LISTEN on PG channel {_UPNL_PG_CHANNEL!r} (all event types)")
            backoff = 1.0
            with _upnl_pg_state_lock:
                _upnl_pg_state["connected"] = True

            while True:
                # INT-014: if the watchdog set force-reconnect, exit the inner
                # loop so the outer `with` finally-closes the conn and the
                # outer reconnect-with-backoff branch takes over.
                if _upnl_force_reconnect.is_set():
                    _upnl_force_reconnect.clear()
                    raise RuntimeError("watchdog requested reconnect")
                # select() with 10s timeout for liveness checks
                ready = select.select([conn], [], [], 10.0)
                if not ready[0]:
                    continue
                conn.poll()
                while conn.notifies:
                    notify = conn.notifies.pop(0)
                    raw = notify.payload
                    if not raw:
                        continue
                    try:
                        envelope = json.loads(raw)
                    except Exception:
                        _upnl_metrics["parse_errs"] += 1
                        continue

                    event_type = envelope.get("type") or envelope.get("event")
                    if not event_type:
                        continue

                    # ── UPNL_TICK: special coalescing path ──
                    if event_type == "UPNL_TICK":
                        sid = envelope.get("strategy_id")
                        data = envelope.get("data") or {}
                        if not sid:
                            # Fallback: extract strategy_id from first position entry
                            positions_fb = data.get("positions") or envelope.get("positions") or []
                            if positions_fb and isinstance(positions_fb[0], dict):
                                sid = positions_fb[0].get("strategy_id")
                        if not sid:
                            continue
                        # Handle both envelope formats:
                        # NUIBridgeActor format: {"type": "UPNL_TICK", "instrument_id": ..., "positions": [...]}
                        # Legacy format: {"event": "UPNL_TICK", "strategy_id": ..., "data": {"positions": [...]}}
                        positions = data.get("positions") or envelope.get("positions") or []
                        ts_ms = int(
                            data.get("ts_ms")
                            or envelope.get("ts_event", 0) // 1_000_000
                            or int(time.time() * 1000)
                        )
                        entry = {
                            "ts_ms":     ts_ms,
                            "positions": positions,
                            "venue":     envelope.get("venue", ""),
                            "instrument_id": envelope.get("instrument_id") or data.get("instrument_id"),
                            "mark_price": envelope.get("mark_price") or data.get("mark_price"),
                        }
                        with _upnl_buffer_lock:
                            if sid in _upnl_buffer:
                                _upnl_metrics["coalesced"] += 1
                            _upnl_buffer[sid] = entry
                            _upnl_metrics["received"] += 1
                        with _upnl_pg_state_lock:
                            _upnl_pg_state["last_event_ts"] = time.time()
                        continue

                    # ── All other event types: direct SSE broadcast ──
                    sse_type = _NOTIFY_TO_SSE_TYPE.get(event_type)
                    if sse_type is None:
                        # Unknown type — still broadcast as generic event
                        sse_type = event_type.lower()
                        _event_stream_metrics["unknown_types"] += 1

                    # Strip the "type" key from payload (it's in the SSE event type)
                    payload = {k: v for k, v in envelope.items() if k != "type"}
                    broadcast_sse_fn(sse_type, payload)
                    _event_stream_metrics["received"] += 1
                    _event_stream_metrics["broadcast"] += 1

        except Exception as exc:
            log.warning(f"[event-sub] disconnected ({type(exc).__name__}) — retry in {backoff:.1f}s")
            with _upnl_pg_state_lock:
                _upnl_pg_state["connected"] = False
                _upnl_pg_state["last_disconnect_ts"] = time.time()
                _upnl_pg_state["last_disconnect_reason"] = f"{type(exc).__name__}: {exc}"
            time.sleep(backoff)
            backoff = min(backoff * 2.0, 30.0)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


def _upnl_sse_flusher(broadcast_sse_fn):
    """Drain _upnl_buffer at _UPNL_FLUSH_HZ and broadcast one SSE frame per
    strategy. Runs forever; never raises.

    Args:
        broadcast_sse_fn: The _broadcast_sse function from manager.py (dependency injection).
    """
    period = 1.0 / max(0.1, _UPNL_FLUSH_HZ)
    while True:
        time.sleep(period)
        try:
            with _upnl_buffer_lock:
                if not _upnl_buffer:
                    continue
                snapshot = dict(_upnl_buffer)
                _upnl_buffer.clear()
            for sid, entry in snapshot.items():
                broadcast_sse_fn("upnl_tick", {
                    "strategy_id": sid,
                    "ts_ms":       entry.get("ts_ms"),
                    "positions":   entry.get("positions", []),
                    "instrument_id": entry.get("instrument_id"),
                    "mark_price": entry.get("mark_price"),
                })
                _upnl_metrics["flushed"] += 1
                _upnl_metrics["last_emit_ts"] = time.time()
        except Exception as exc:
            log.debug(f"[upnl-flush] cycle error: {type(exc).__name__}: {exc}")


def _probe_event_stream() -> dict:
    """Return metrics for the general event stream (non-UPNL events)."""
    return dict(_event_stream_metrics)


def _probe_pg_upnl() -> dict:
    """
    PG LISTEN health for the uPnL stream subscriber. Reports:
      * connected — is the subscriber currently LISTENing on the PG channel
      * last_event_age_s — seconds since most recent UPNL_TICK
      * stale — connected but no event in _UPNL_STALE_THRESHOLD_S

    Degraded ("ok"=False) when: configured AND not connected, OR
    configured AND stale.
    """
    if not _UPNL_STREAM_ENABLED:
        return {
            "ok": True,
            "reason": "upnl stream disabled",
            "configured": False,
        }
    with _upnl_pg_state_lock:
        state = dict(_upnl_pg_state)
    if not state["configured"]:
        return {
            "ok": False,
            "reason": state["last_disconnect_reason"] or "not configured",
            "configured": False,
            "connected": False,
        }
    now = time.time()
    last_event = state["last_event_ts"] or 0.0
    last_event_age = (now - last_event) if last_event else None
    stale = (
        state["connected"]
        and last_event_age is not None
        and last_event_age > _UPNL_STALE_THRESHOLD_S
    )
    if not state["connected"]:
        return {
            "ok": False,
            "reason": state["last_disconnect_reason"] or "disconnected",
            "configured": True,
            "connected": False,
            "last_event_age_s": last_event_age,
        }
    if stale:
        return {
            "ok": False,
            "reason": (
                f"no UPNL_TICK in {int(last_event_age)}s "
                f"(threshold {int(_UPNL_STALE_THRESHOLD_S)}s) — "
                "strategy publisher may be down"
            ),
            "configured": True,
            "connected": True,
            "last_event_age_s": last_event_age,
        }
    return {
        "ok": True,
        "reason": None,
        "configured": True,
        "connected": True,
        "last_event_age_s": last_event_age,
    }
