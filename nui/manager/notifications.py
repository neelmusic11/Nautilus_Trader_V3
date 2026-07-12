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
# A3.T3: import-tolerance-allowlist:manager-sibling-fallbacks — telegram dispatcher optional

import html
import os
import time
import json
import threading
import logging
from datetime import datetime, timezone, timedelta  # T-P2-05: timestamptz (sent_at writes + backoff cutoff)
import urllib.request
import urllib.parse

try:
    from .db import get_db  # type: ignore
except ImportError:
    from db import get_db  # type: ignore

log = logging.getLogger("notifications")


def _read_secret(env_var: str, file_env_var: str = "") -> str:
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
WEBHOOK_TYPE     = os.environ.get("NAUTILUS_WEBHOOK_TYPE", "discord")

_POLL_INTERVAL = 10


# ── Delivery functions ───────────────────────────────────────────────────────

def _send_telegram(message: str) -> bool:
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
    if not WEBHOOK_URL:
        return False
    if WEBHOOK_TYPE == "slack":
        payload = json.dumps({"text": message}).encode()
    else:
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

def _silenced_event_types(conn) -> set:
    """Return the set of event types currently silenced by the operator.

    RS-009: the dispatch loop checks silence once per pending row (up to 20 per
    iteration). The previous per-row `_is_silenced()` opened a FRESH psycopg2
    connection each call (`get_db()` → `psycopg2.connect`), so a busy queue
    meant up to 20 redundant connects per loop pass. This reads all
    `notify_<event_type>='false'` flags in a SINGLE query on the loop's
    already-open connection, re-read each iteration so an operator's silence
    change is still picked up on the next pass.

    Fail-OPEN on error (returns the empty set → nothing silenced → alerts are
    delivered): a metadata read failure must never silently suppress alerts.
    """
    prefix = "notify_"
    try:
        # The LIKE is a coarse, index-friendly pre-filter — note the `_` in
        # `notify_%` is a SQL single-char WILDCARD, so it can over-match keys
        # like `notifyXfoo`. The Python `startswith` guard below makes the
        # result EXACTLY equivalent to the old per-key `key='notify_<et>'`
        # exact match (it drops any over-matched key), so a future
        # `notify`-prefixed-but-not-`notify_` key can never be mis-silenced.
        rows = conn.execute(
            "SELECT key FROM metadata "
            "WHERE strategy_id='__system__' AND key LIKE 'notify_%' AND value='false'",
        ).fetchall()
        return {
            r["key"][len(prefix):] for r in rows
            if r["key"] and r["key"].startswith(prefix)
        }
    except Exception as exc:
        log.debug(f"[notifications] silence-flags read failed (fail-open): {exc}")
        return set()


# ── Retry constants ───────────────────────────────────────────────────────────

_MAX_RETRIES   = 3
_RETRY_BACKOFF = 60
_STALE_STRATEGY_UP_SECS = 900


def _is_stale_startup_event(event_type: str, created_at: float, now: float) -> bool:
    """Return True when an old startup notification should be skipped.

    `strategy_up` is an instantaneous boot signal. If the dispatcher was down,
    replaying accumulated rows hours later is misleading and noisy; current
    rows still send normally. Other event types are not suppressed here because
    errors, commands, and risk events are operator-relevant even when delayed.
    """
    return event_type == "strategy_up" and now - float(created_at or 0) > _STALE_STRATEGY_UP_SECS


# ── Dispatch loop ─────────────────────────────────────────────────────────────

def _ensure_retry_column(conn) -> None:
    """Idempotent live-migration: add retry_count column if missing.

    Restored from V2 (NTI-072) 2026-04-26. The V3 cutover dropped this
    helper assuming initdb scripts were always current, but a stale PG
    schema (e.g. a long-running instance) could be missing the column,
    causing the dispatch loop's UPDATE / SELECT on `retry_count` to fail
    silently and stop telegram retries forever. PG version uses
    information_schema rather than V2's PRAGMA table_info.
    """
    try:
        row = conn.execute(
            """SELECT 1 FROM information_schema.columns
               WHERE table_name = 'notification_events'
                 AND column_name = 'retry_count'"""
        ).fetchone()
    except Exception as exc:
        log.debug(f"[notifications] retry_count probe failed: {exc}")
        return
    if row is None:
        try:
            conn.execute("ALTER TABLE notification_events ADD COLUMN retry_count INTEGER DEFAULT 0")
            conn.commit()
            log.info("[notifications] live-migration: added notification_events.retry_count column")
        except Exception as exc:
            log.warning(f"[notifications] retry_count ADD COLUMN failed: {exc}")


def _dispatch_loop():
    log.info("Notification dispatch loop started")
    _schema_ready = False
    while True:
        try:
            with get_db() as conn:
                if not _schema_ready:
                    _ensure_retry_column(conn)
                    _schema_ready = True
                now = time.time()
                # T-P2-05: now_dt is the tz-aware bind for the sent_at timestamptz
                # WRITES and the backoff cutoff below; float `now` still drives
                # _is_stale_startup_event's float math (created_at is laundered to
                # float per-row at read, see below).
                now_dt = datetime.now(timezone.utc)

                # T-P2-05: sent_at is timestamptz post-migration 005 — the old
                # `? - sent_at >= backoff` (float epoch − timestamptz) raises
                # `double precision - timestamptz`. Compare sent_at against the
                # tz-aware backoff cutoff (now - backoff) instead; equivalent logic.
                conn.execute(
                    """UPDATE notification_events
                       SET status='pending'
                       WHERE status='failed'
                         AND (retry_count IS NULL OR retry_count < ?)
                         AND (sent_at IS NULL OR sent_at <= ?)""",
                    (_MAX_RETRIES, now_dt - timedelta(seconds=_RETRY_BACKOFF)),
                )

                rows = conn.execute("""
                    SELECT id, strategy_id, event_type, payload, created_at,
                           COALESCE(retry_count, 0) AS retry_count
                    FROM notification_events
                    WHERE status = 'pending'
                    ORDER BY created_at
                    LIMIT 20
                """).fetchall()

                # RS-009: read silence flags ONCE per iteration on this open
                # connection, not once per row via a fresh connection.
                silenced = _silenced_event_types(conn)

                for row in rows:
                    eid        = row["id"]
                    event_type = row["event_type"]
                    payload    = json.loads(row["payload"] or "{}")
                    # T-P2-05: created_at is timestamptz post-migration 005 →
                    # datetime; launder to float epoch for _is_stale_startup_event's
                    # `now - float(created_at)` staleness math.
                    created_at = row["created_at"]
                    if hasattr(created_at, "timestamp"):
                        created_at = created_at.timestamp()
                    rc         = row["retry_count"]

                    if event_type in silenced:
                        conn.execute(
                            "UPDATE notification_events SET status='skipped', sent_at=? WHERE id=?",
                            (now_dt, eid),  # T-P2-05: timestamptz (sent_at)
                        )
                        continue

                    if _is_stale_startup_event(event_type, created_at, now):
                        conn.execute(
                            "UPDATE notification_events SET status='skipped', sent_at=? WHERE id=?",
                            (now_dt, eid),  # T-P2-05: timestamptz (sent_at)
                        )
                        continue

                    telegram_configured    = bool(TELEGRAM_TOKEN and TELEGRAM_CHAT_ID)
                    webhook_configured     = bool(WEBHOOK_URL)
                    any_channel_configured = telegram_configured or webhook_configured
                    telegram_partial       = bool(TELEGRAM_TOKEN) ^ bool(TELEGRAM_CHAT_ID)

                    if not any_channel_configured:
                        if telegram_partial:
                            log.error(
                                "Notifications misconfigured: TELEGRAM_TOKEN and TELEGRAM_CHAT_ID "
                                "must both be set (or configure NAUTILUS_WEBHOOK_URL)."
                            )
                            conn.execute(
                                "UPDATE notification_events "
                                "SET status='failed', retry_count=?, sent_at=? WHERE id=?",
                                (0, now_dt, eid),  # T-P2-05: timestamptz (sent_at)
                            )
                        else:
                            conn.execute(
                                "UPDATE notification_events SET status='skipped', sent_at=? WHERE id=?",
                                (now_dt, eid),  # T-P2-05: timestamptz (sent_at)
                            )
                        continue

                    try:
                        msg        = _format(event_type, payload)
                        tg_ok      = _send_telegram(msg)
                        webhook_ok = _send_webhook(msg)
                        delivered  = tg_ok or webhook_ok
                        if delivered:
                            conn.execute(
                                "UPDATE notification_events SET status='sent', sent_at=? WHERE id=?",
                                (now_dt, eid),  # T-P2-05: timestamptz (sent_at)
                            )
                        else:
                            log.warning(
                                f"All channels failed for event {eid} "
                                f"(attempt {rc+1}/{_MAX_RETRIES}) — marking failed"
                            )
                            conn.execute(
                                "UPDATE notification_events "
                                "SET status='failed', retry_count=?, sent_at=? WHERE id=?",
                                (rc + 1, now_dt, eid),  # T-P2-05: timestamptz (sent_at)
                            )
                    except Exception as exc:
                        log.error(f"Failed to dispatch event {eid} (attempt {rc+1}/{_MAX_RETRIES}): {exc}")
                        conn.execute(
                            "UPDATE notification_events "
                            "SET status='failed', retry_count=?, sent_at=? WHERE id=?",
                            (rc + 1, now_dt, eid),  # T-P2-05: timestamptz (sent_at)
                        )

                conn.commit()

        except Exception as exc:
            log.error(f"dispatch_loop outer error: {exc}")

        time.sleep(_POLL_INTERVAL)


def start_notification_dispatcher():
    """Start the notification dispatcher as a daemon thread. Call once from lifespan."""
    t = threading.Thread(
        target=_dispatch_loop,
        daemon=True,
        name="notif-dispatcher",
    )
    t.start()
    log.info("Notification dispatcher thread started")
