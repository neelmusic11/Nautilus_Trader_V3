"""Background threads — A3.T1.7+ helper extraction (post-chunk-5).

Spawned once from manager.lifespan() at boot. Each loop is a daemon
thread that polls PG/SQLite state and fans out SSE notifications via
the live ``_mgr._broadcast_sse`` callable.

Why late binding (``from nui.manager import manager as _mgr``) ::

  ``_broadcast_sse`` mutates the SSE queue+lock+replay state that lives
  in manager.py. The lifespan assigns ``_pg_conn`` AFTER import time, so
  these threads must dereference globals at run time, not import time.

Re-exported from manager.py for back-compat with anything that
imported the symbols directly.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from decimal import Decimal
from datetime import datetime, timezone  # T-P2-05: timestamptz (last_heartbeat age + created_at)

log = logging.getLogger("nautilus_ui")

# Trade-poll cursors — module-level so they survive between ticks. They
# are also exposed via manager.X late-binding for /healthz cursors view.
_last_trade_id = 0
_last_log_id = 0
_last_equity_id = 0


def _heartbeat_monitor() -> None:
    """Mark strategies offline if heartbeat stales. Auto-expire pair locks."""
    from nui.manager import manager as _mgr
    while True:
        try:
            with _mgr.get_db() as db:
                strategies = db.execute(
                    "SELECT id, display_name, last_heartbeat, status, poll_interval_s "
                    "FROM strategies WHERE status != 'offline'"
                ).fetchall()
                # T-P2-05: last_heartbeat is now timestamptz (datetime); use tz-aware
                # now_dt and datetime subtraction (.total_seconds()) for the age.
                now_dt = datetime.now(timezone.utc)
                for s in strategies:
                    if not s["last_heartbeat"]:
                        continue
                    threshold = (s["poll_interval_s"] or 1800) * 2.5
                    elapsed   = (now_dt - s["last_heartbeat"]).total_seconds()
                    if elapsed > threshold:
                        db.execute("UPDATE strategies SET status='offline' WHERE id=?", (s["id"],))
                        db.execute(
                            "INSERT INTO notification_events (strategy_id, event_type, payload, created_at) "
                            "VALUES (?,?,?,?)",
                            (s["id"], "strategy_down",
                             json.dumps({"strategy": s["display_name"], "minutes": int(elapsed / 60)}),
                             datetime.now(timezone.utc))  # T-P2-05: timestamptz (notification_events.created_at)
                        )
                        # Plan 14 S3: nui_strategy_events → events(category='nui_strategy').
                        db.execute(
                            "INSERT INTO events (category, type, strategy_id, payload, ts) "
                            "VALUES ('nui_strategy','crashed',?,?::jsonb, to_timestamp(?))",
                            (s["id"],
                             json.dumps({"detail": f"No heartbeat for {int(elapsed/60)} min "
                                         f"(threshold {int(threshold/60)} min)"}),
                             time.time())
                        )
                        _mgr._broadcast_sse("strategy_update", {"id": s["id"], "status": "offline"})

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


def _db_change_broadcaster() -> None:
    """Poll PG (trades) + SQLite (logs, equity) and fan out SSE updates.

    AL-P2-CTRL-001: All polling now via PostgreSQL (nui_logs, equity_snapshots).
    W2-004: Trade polling from PG via pg_trades.fetch_trades_since().
    """
    from nui.manager import manager as _mgr
    global _last_trade_id, _last_log_id, _last_equity_id
    _initialized = False
    while True:
        try:
            with _mgr.get_db() as conn:
                if not _initialized:
                    _last_trade_id = _mgr.pg_trades.max_trade_id()
                    row = conn.execute("SELECT MAX(id) FROM nui_logs").fetchone()
                    _last_log_id = int(row[0] or 0) if row else 0
                    row = conn.execute("SELECT MAX(id) FROM equity_snapshots").fetchone()
                    _last_equity_id = int(row[0] or 0) if row else 0
                    _initialized = True

                new_trades = _mgr.pg_trades.fetch_trades_since(_last_trade_id)
                for t in new_trades:
                    _mgr._broadcast_sse("trade_update", t)
                    tid = t.get("id")
                    if tid is not None and tid > _last_trade_id:
                        _last_trade_id = tid

                new_logs = conn.execute(
                    "SELECT * FROM nui_logs WHERE id > ? ORDER BY id LIMIT 50",
                    (_last_log_id,),
                ).fetchall()
                for log_row in new_logs:
                    # T-P2-05: nui_logs.ts is timestamptz post-migration 005 →
                    # datetime; the SSE JSON encoder (_sse_json_default) only handles
                    # Decimal and raises TypeError otherwise, which would kill the
                    # whole event stream. Launder ts to float epoch seconds (also keeps
                    # nt_data.js _normalizeLogRow's numeric branch working).
                    _lr = dict(log_row)
                    _ts = _lr.get("ts")
                    if hasattr(_ts, "timestamp"):
                        _lr["ts"] = _ts.timestamp()
                    _mgr._broadcast_sse("log", _lr)
                    _last_log_id = log_row["id"]

                new_equity = conn.execute(
                    "SELECT * FROM equity_snapshots WHERE id > ? ORDER BY id LIMIT 20",
                    (_last_equity_id,),
                ).fetchall()
                for e in new_equity:
                    # T-P2-04: equity_snapshots money columns (equity, open_pnl) are
                    # NUMERIC post-migration 004 → psycopg2 returns Decimal. Launder to
                    # float before broadcast so the SSE payload is JSON-serializable and
                    # any in-memory consumer sees floats (the sse_state json.dumps also
                    # has a Decimal default= as a second line of defence).
                    row = {k: (float(v) if isinstance(v, Decimal) else v)
                           for k, v in dict(e).items()}
                    _mgr._broadcast_sse("equity_update", row)
                    _last_equity_id = e["id"]

                _mgr._last_pg_poll_ok_ts = time.time()

        except Exception as e:
            log.error(f"DB broadcaster error: {e}")
            _initialized = False
        # T-P1-03: self-heal the JTI revocation store so a Redis blip clears the
        # fail-closed grace without a manager restart. Cheap no-op when healthy.
        try:
            _maybe_reconnect_revoke_store(_mgr)
        except Exception as exc:
            log.debug(f"[auth] revocation-store reconnect poll failed: {exc}")
        time.sleep(2)


# T-P1-03: throttle the revocation-store reconnect so a sustained outage doesn't
# ping every 2s poll cycle (R1 audit F6). monotonic ts of the last attempt.
_revoke_reconnect_last: float = 0.0
_REVOKE_RECONNECT_INTERVAL_S = 10.0


def _maybe_reconnect_revoke_store(_mgr) -> None:
    """Heal ``_mgr._redis_revoke`` when the store is disconnected or degraded.

    Runs on the DB-broadcaster cadence (~2s) but throttles its actual reconnect
    attempt to ~every 10s (F6). Healthy operation returns after two attribute
    reads. A successful reconnect/ping feeds ``_revoke_store_healthy()`` so the
    fail-closed window clears after a SUSTAINED recovery (R1 audit F1) even with
    zero request traffic — it never force-clears on a single success.
    """
    global _revoke_reconnect_last
    if not _mgr._REDIS_AVAILABLE:
        return
    if _mgr._redis_revoke is not None and _mgr._revoke_degraded_since is None:
        return  # healthy — nothing to do
    now = time.monotonic()
    if (now - _revoke_reconnect_last) < _REVOKE_RECONNECT_INTERVAL_S:
        return  # backoff — don't hammer the store while it's down
    _revoke_reconnect_last = now
    if _mgr._redis_revoke is None:
        client = _mgr._connect_revoke_store()
        if client is not None:
            _mgr._redis_revoke = client
            _mgr._revoke_store_healthy()  # first healthy tick toward sustained recovery
            log.info("[auth] Redis revocation store reconnected — recovering (grace "
                     "clears after a sustained healthy streak)")
    else:
        # Client present but window still degraded: ping to accrue a healthy tick.
        try:
            _mgr._redis_revoke.ping()
            _mgr._revoke_store_healthy()
        except Exception:
            pass  # still down — request path / next poll handles it


def _broker_open_order_reconciler() -> None:
    """Account-wide broker open-order reconciliation loop.

    Observe-only by default. Cancellation requires
    ``ORDER_RECONCILE_CANCEL_ENABLED=true`` and still only applies to
    deterministic owned orphan conditional orders.
    """
    from nui.manager import manager as _mgr
    from nui.manager.order_reconciler import (
        fetch_latest_core_position_rows,
        fetch_live_trade_rows,
        fetch_recent_order_event_rows,
        run_reconciliation_cycle,
    )
    from nui.sdk.venue_binance import (
        cancel_open_order,
        fetch_open_orders,
        fetch_position_details,
    )

    interval = max(30, int(os.environ.get("ORDER_RECONCILE_INTERVAL_SECS", "300") or "300"))
    account_type = os.environ.get("ORDER_RECONCILE_ACCOUNT_TYPE", "futures")
    base_url = os.environ.get("ORDER_RECONCILE_BINANCE_BASE_URL") or None
    cancel_enabled = str(os.environ.get("ORDER_RECONCILE_CANCEL_ENABLED", "false")).lower() in {
        "1", "true", "yes", "on",
    }
    log.info(
        "[order-reconcile] started account_type=%s interval=%ss cancel_enabled=%s",
        account_type,
        interval,
        cancel_enabled,
    )
    while True:
        try:
            if _mgr._pg_conn is None:
                time.sleep(interval)
                continue
            broker_orders = fetch_open_orders(base_url=base_url, account_type=account_type)
            broker_positions = fetch_position_details(base_url=base_url, account_type=account_type)
            with _mgr.get_db() as db:
                if broker_orders is None or broker_positions is None:
                    from nui.manager.order_reconciler import persist_reconciliation_rows
                    persist_reconciliation_rows(
                        db,
                        cycle_id=f"open-order-unavailable-{int(time.time())}",
                        rows=[],
                        summary={
                            "mode": "cancel" if cancel_enabled else "observe",
                            "broker_open_orders": None,
                            "error": "broker_snapshot_unavailable",
                            "reason": "Binance open-order or position snapshot unavailable",
                        },
                    )
                    log.warning("[order-reconcile] broker snapshot unavailable")
                else:
                    summary = run_reconciliation_cycle(
                        db,
                        broker_orders=broker_orders,
                        live_trades=fetch_live_trade_rows(db),
                        order_events=fetch_recent_order_event_rows(db),
                        broker_positions=broker_positions,
                        core_positions=fetch_latest_core_position_rows(db),
                        cancel_enabled=cancel_enabled,
                        cancel_order=cancel_open_order,
                    )
                    log.info("[order-reconcile] %s", summary)
        except Exception as exc:
            log.exception("[order-reconcile] cycle failed: %s", exc)
        time.sleep(interval)


def _start_background_threads() -> None:
    from nui.manager import manager as _mgr
    try:
        from .notifications import start_notification_dispatcher
    except ImportError:
        try:
            from notifications import start_notification_dispatcher  # type: ignore
        except ImportError:
            log.warning("notifications.py not found — Telegram/Discord alerts disabled")
            start_notification_dispatcher = None
    if start_notification_dispatcher is not None:
        start_notification_dispatcher()
    threading.Thread(target=_heartbeat_monitor,        daemon=True, name="hb-monitor").start()
    threading.Thread(target=_db_change_broadcaster,    daemon=True, name="db-broadcaster").start()
    threading.Thread(target=_mgr._run_command_reaper,  daemon=True, name="cmd-reaper").start()
    threading.Thread(target=_broker_open_order_reconciler, daemon=True, name="order-reconcile").start()

    if _mgr._UPNL_STREAM_ENABLED:
        threading.Thread(target=_mgr._upnl_pg_subscriber, args=(_mgr._broadcast_sse,), daemon=True, name="upnl-sub").start()
        threading.Thread(target=_mgr._upnl_sse_flusher,   args=(_mgr._broadcast_sse,), daemon=True, name="upnl-flush").start()
        threading.Thread(
            target=_mgr._upnl_subscriber_watchdog,
            args=(_mgr._broadcast_sse,),
            daemon=True, name="upnl-watchdog",
        ).start()
        log.info(
            f"uPnL stream fan-out enabled (flush_hz={_mgr._UPNL_FLUSH_HZ}, "
            f"channel={_mgr._UPNL_PG_CHANNEL})"
        )
    else:
        log.info("uPnL stream fan-out disabled via NAUTILUS_UI_UPNL_STREAM_ENABLED=false")
    log.info("Background threads started")
