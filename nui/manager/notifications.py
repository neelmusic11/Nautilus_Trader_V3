"""
Notification dispatcher — background thread started by manager.py.
Polls notification_events every 10 s and dispatches to Telegram + webhook.

Channels configured via environment variables:
  TELEGRAM_TOKEN      — Telegram bot token
  TELEGRAM_CHAT_ID    — Telegram chat / channel ID
  NAUTILUS_WEBHOOK_URL — Discord/Slack/generic webhook URL
  NAUTILUS_WEBHOOK_TYPE — "discord" (default) | "slack" | "generic"

Per-event silencing:
  Set metadata key `notify_{event_type}` = "false" for strategy_id='__system__'
  via POST /api/v1/notifications/config to silence any event type.
"""
import html
import os
import time
import json
import sqlite3
import threading
import logging
import urllib.request
import urllib.parse
from contextlib import contextmanager

log = logging.getLogger("notifications")

def _read_secret(env_var: str, file_env_var: str = "") -> str:
    """Read from env var directly, or from a Docker secret file path."""
    val = os.environ.get(env_var, "")
    if val:
        return val.strip()
    file_path = os.environ.get(file_env_var, "")
    if file_path:
        try:
            return open(file_path).read().strip()
        except Exception:
            pass
    return ""

TELEGRAM_TOKEN   = _read_secret("TELEGRAM_TOKEN",   "TELEGRAM_TOKEN_FILE")
TELEGRAM_CHAT_ID = _read_secret("TELEGRAM_CHAT_ID", "TELEGRAM_CHAT_ID_FILE")
WEBHOOK_URL      = os.environ.get("NAUTILUS_WEBHOOK_URL")
WEBHOOK_TYPE     = os.environ.get("NAUTILUS_WEBHOOK_TYPE", "discord")  # discord | slack | generic

_POLL_INTERVAL = 10  # seconds between polls


@contextmanager
def _db(db_path: str):
    c = sqlite3.connect(db_path, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    try:
        yield c
    finally:
        c.close()


# ── Delivery functions ───────────────────────────────────────────────────────

def _send_telegram(message: str) -> bool:
    """Send message via Telegram. Returns True on success, False on failure (NTF-001)."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    data = urllib.parse.urlencode({
        "chat_id":    TELEGRAM_CHAT_ID,
        "text":       message,
        "parse_mode": "HTML",
    }).encode()
    try:
        urllib.request.urlopen(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            data=data,
            timeout=10,
        )
        return True
    except Exception as exc:
        log.warning(f"Telegram send failed: {exc}")
        return False


def _send_webhook(message: str) -> bool:
    """Send message via webhook. Returns True on success, False on failure (NTF-001)."""
    if not WEBHOOK_URL:
        return False
    if WEBHOOK_TYPE == "slack":
        payload = json.dumps({"text": message}).encode()
    else:
        # Discord format (also accepted by most generic webhooks)
        payload = json.dumps({
            "content":  message,
            "username": "NautilusUI",
        }).encode()
    try:
        req = urllib.request.Request(
            WEBHOOK_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as exc:
        log.warning(f"Webhook send failed: {exc}")
        return False


# ── HTML escaping helper ──────────────────────────────────────────────────────

def _esc(value: object) -> str:
    """HTML-escape a value for safe interpolation into parse_mode='HTML' messages (NTF-002)."""
    return html.escape(str(value))


# ── Message formatter ────────────────────────────────────────────────────────

def _format(event_type: str, payload: dict) -> str:
    strat = _esc(payload.get("strategy", "?"))

    if event_type == "trade_open":
        d   = _esc(payload.get("direction", "?")).upper()
        sym = _esc(payload.get("symbol", "?"))
        px  = _esc(payload.get("entry_price", "?"))
        tag = f" [{_esc(payload['entry_tag'])}]" if payload.get("entry_tag") else ""
        icon = "🟢" if d == "LONG" else "🔴"
        return f"{icon} <b>OPEN {d}</b> [{strat}]{tag}\n<b>{sym}</b> @ {px}"

    elif event_type == "trade_close":
        pnl  = payload.get("pnl_pct", 0) or 0
        sym  = _esc(payload.get("symbol", "?"))
        bars = _esc(payload.get("hold_bars", "?"))
        rsn  = _esc(payload.get("reason", "stop"))
        icon = "✅" if pnl >= 0 else "❌"
        return (
            f"{icon} <b>CLOSE</b> [{strat}]\n"
            f"<b>{sym}</b>  PnL: {pnl:+.2%}  held {bars}b  [{rsn}]"
        )

    elif event_type == "trade_forced":
        sym = _esc(payload.get("symbol", "ALL"))
        rsn = _esc(payload.get("reason", "force_exit"))
        return f"🛑 <b>FORCED EXIT</b> [{strat}]\n<b>{sym}</b>  reason: {rsn}"

    elif event_type == "regime_change":
        old = _esc(payload.get("old_state", "?"))
        new = _esc(payload.get("new_state", "?"))
        return f"🔄 <b>REGIME CHANGE</b> [{strat}]\n{old} → <b>{new}</b>"

    elif event_type == "strategy_down":
        mins = _esc(payload.get("minutes", "?"))
        return f"⚠️ <b>STRATEGY OFFLINE</b> [{strat}]\nNo heartbeat for {mins} min"

    elif event_type == "strategy_up":
        mode = _esc(payload.get("mode", "dry")).upper()
        ver  = _esc(payload.get("version", ""))
        return f"🟢 <b>STRATEGY ONLINE</b> [{strat}]  mode: {mode}{' ' + ver if ver else ''}"

    elif event_type == "startup_complete":
        subs    = _esc(payload.get("subscriptions", "?"))
        regime  = _esc(payload.get("regime", "?"))
        lev     = _esc(payload.get("leverage", "?"))
        trend   = _esc(payload.get("btc_trend", "?"))
        warmup  = _esc(payload.get("warmup_s", "?"))
        equity  = payload.get("equity", "?")
        mode    = _esc(payload.get("mode", "dry")).upper()
        equity_str = f"${equity:,.0f}" if isinstance(equity, (int, float)) else _esc(equity)
        return (
            f"🚀 <b>STARTUP COMPLETE</b> [{strat}]\n"
            f"Mode: {mode} | Regime: <b>{regime}</b> ({lev})\n"
            f"Subscriptions: {subs} | BTC: {trend}\n"
            f"Equity: {equity_str} | Warmup: {warmup}s"
        )

    elif event_type == "error":
        msg = _esc(str(payload.get("message", ""))[:500])
        return f"🚨 <b>ERROR</b> [{strat}]\n{msg}"

    elif event_type == "command_ack":
        cmd = _esc(payload.get("command", "?"))
        return f"⚙️ <b>CMD ACK</b> [{strat}]\nCommand '{cmd}' acknowledged"

    elif event_type == "risk_state_change":
        state = _esc(str(payload.get("state", "UNKNOWN")).upper())
        prev = _esc(str(payload.get("from_state", "UNKNOWN")).upper())
        reason = _esc(str(payload.get("reason", "")).strip())
        icon = "🟢" if state == "ACTIVE" else ("🟡" if state == "REDUCING" else "🔴")
        line = f"{icon} <b>RISK STATE</b> [{strat}]\n{prev} → <b>{state}</b>"
        if reason:
            line += f"\nReason: {reason[:240]}"
        return line

    else:
        return f"[{strat}] {_esc(event_type)}: {_esc(str(payload)[:200])}"


# ── Silence check ─────────────────────────────────────────────────────────────

def _is_silenced(db_path: str, event_type: str) -> bool:
    """Returns True if this event type has been silenced via /notifications/config."""
    try:
        with _db(db_path) as conn:
            row = conn.execute(
                "SELECT value FROM metadata WHERE strategy_id='__system__' AND key=?",
                (f"notify_{event_type}",),
            ).fetchone()
        return row is not None and row["value"] == "false"
    except Exception:
        return False


# ── Retry constants ───────────────────────────────────────────────────────────

_MAX_RETRIES    = 3   # failed events retried up to this many times
_RETRY_BACKOFF  = 60  # minimum seconds between retry attempts


def _ensure_retry_column(conn: sqlite3.Connection) -> None:
    """Add retry_count column to notification_events if absent (idempotent)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(notification_events)").fetchall()}
    if "retry_count" not in cols:
        conn.execute("ALTER TABLE notification_events ADD COLUMN retry_count INTEGER DEFAULT 0")
        conn.commit()


# ── Dispatch loop ─────────────────────────────────────────────────────────────

def _dispatch_loop(db_path: str):
    log.info("Notification dispatch loop started")
    _schema_ready = False
    while True:
        try:
            with _db(db_path) as conn:
                # NTI-072: lazy schema migration — add retry_count once per process lifetime
                if not _schema_ready:
                    _ensure_retry_column(conn)
                    _schema_ready = True  # noqa: F841 (intentional closure update)

                now = time.time()

                # NTI-072: promote retryable failed events back to pending
                # Backoff: retry only after RETRY_BACKOFF seconds since last attempt (sent_at).
                conn.execute(
                    """UPDATE notification_events
                       SET status='pending'
                       WHERE status='failed'
                         AND (retry_count IS NULL OR retry_count < ?)
                         AND (sent_at IS NULL OR ? - sent_at >= ?)""",
                    (_MAX_RETRIES, now, _RETRY_BACKOFF),
                )

                rows = conn.execute("""
                    SELECT id, strategy_id, event_type, payload,
                           COALESCE(retry_count, 0) AS retry_count
                    FROM notification_events
                    WHERE status = 'pending'
                    ORDER BY created_at
                    LIMIT 20
                """).fetchall()

                for row in rows:
                    eid        = row["id"]
                    event_type = row["event_type"]
                    payload    = json.loads(row["payload"] or "{}")
                    rc         = row["retry_count"]

                    if _is_silenced(db_path, event_type):
                        # Silenced — mark skipped (not sent) so delivery state is accurate
                        conn.execute(
                            "UPDATE notification_events SET status='skipped', sent_at=? WHERE id=?",
                            (now, eid),
                        )
                        continue

                    telegram_configured = bool(TELEGRAM_TOKEN and TELEGRAM_CHAT_ID)
                    webhook_configured  = bool(WEBHOOK_URL)
                    any_channel_configured = telegram_configured or webhook_configured
                    telegram_partial = bool(TELEGRAM_TOKEN) ^ bool(TELEGRAM_CHAT_ID)

                    # NTI-072/NTF-003: if no channels are configured, mark skipped (truthful).
                    # If Telegram is partially configured (token set but chat_id missing, or vice versa),
                    # treat as misconfiguration and mark failed (do NOT mark sent).
                    if not any_channel_configured:
                        if telegram_partial:
                            log.error(
                                "Notifications misconfigured: TELEGRAM_TOKEN and TELEGRAM_CHAT_ID "
                                "must both be set (or configure NAUTILUS_WEBHOOK_URL)."
                            )
                            conn.execute(
                                "UPDATE notification_events "
                                "SET status='failed', retry_count=?, sent_at=? WHERE id=?",
                                (0, now, eid),
                            )
                        else:
                            conn.execute(
                                "UPDATE notification_events SET status='skipped', sent_at=? WHERE id=?",
                                (now, eid),
                            )
                        continue

                    try:
                        msg = _format(event_type, payload)
                        tg_ok      = _send_telegram(msg)
                        webhook_ok = _send_webhook(msg)
                        # NTF-001: only mark 'sent' when at least one channel
                        # delivered successfully. If all configured channels
                        # failed, mark 'failed' to preserve the retry trail.
                        delivered = tg_ok or webhook_ok
                        if delivered:
                            conn.execute(
                                "UPDATE notification_events SET status='sent', sent_at=? WHERE id=?",
                                (now, eid),
                            )
                        else:
                            log.warning(
                                f"All channels failed for event {eid} "
                                f"(attempt {rc+1}/{_MAX_RETRIES}) — marking failed"
                            )
                            conn.execute(
                                "UPDATE notification_events "
                                "SET status='failed', retry_count=?, sent_at=? WHERE id=?",
                                (rc + 1, now, eid),
                            )
                    except Exception as exc:
                        log.error(f"Failed to dispatch event {eid} (attempt {rc+1}/{_MAX_RETRIES}): {exc}")
                        conn.execute(
                            "UPDATE notification_events "
                            "SET status='failed', retry_count=?, sent_at=? WHERE id=?",
                            (rc + 1, now, eid),
                        )

                conn.commit()

        except Exception as exc:
            log.error(f"dispatch_loop outer error: {exc}")

        time.sleep(_POLL_INTERVAL)


def start_notification_dispatcher(db_path: str):
    """Start the notification dispatcher as a daemon thread. Call once from lifespan."""
    t = threading.Thread(
        target=_dispatch_loop,
        args=(db_path,),
        daemon=True,
        name="notif-dispatcher",
    )
    t.start()
    log.info("Notification dispatcher thread started")
