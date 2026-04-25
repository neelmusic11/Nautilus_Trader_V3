"""
sender.py — Telegram sendMessage HTTP wrapper.

Uses stdlib urllib (no extra dependency). Runs synchronously — callers
wrap in asyncio.get_event_loop().run_in_executor() or a thread pool.

Never raises — all errors go to log.debug so the relay never crashes
due to a Telegram outage.
"""
from __future__ import annotations

import json
import logging
import urllib.request

log = logging.getLogger(__name__)

_TIMEOUT = 8  # seconds per request


def send_message(token: str, chat_id: str, text: str) -> bool:
    """
    Send a Telegram message. Returns True on success, False on any failure.
    Silently no-ops if token or chat_id are empty.
    """
    if not token or not chat_id:
        return False

    url  = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({
        "chat_id":    chat_id,
        "text":       text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode()
    req = urllib.request.Request(
        url,
        data    = body,
        headers = {"Content-Type": "application/json"},
        method  = "POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            if resp.status == 401:
                log.error("[sender] HTTP 401 Unauthorized — bot token is invalid or revoked")
                return False
            if resp.status == 404:
                log.error("[sender] HTTP 404 — bot token format is wrong (missing numeric prefix?)")
                return False
            if resp.status == 429:
                log.warning("[sender] HTTP 429 Rate limited by Telegram")
                return False
            if resp.status != 200:
                log.warning(f"[sender] HTTP {resp.status} from Telegram")
                return False
        return True
    except Exception as exc:
        log.warning(f"[sender] Send failed ({type(exc).__name__}): {exc}")
        return False


def send_message_with_inline_buttons(
    token:    str,
    chat_id:  str,
    text:     str,
    buttons:  list[list[dict]],  # [[{"text": "[OK] Yes", "callback_data": "confirm:abc"}]]
) -> str | None:
    """
    Send a message with inline keyboard buttons.
    Returns the message_id (str) on success, None on failure.
    """
    if not token or not chat_id:
        return None

    url  = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({
        "chat_id":    chat_id,
        "text":       text,
        "parse_mode": "HTML",
        "reply_markup": {"inline_keyboard": buttons},
        "disable_web_page_preview": True,
    }).encode()
    req = urllib.request.Request(
        url,
        data    = body,
        headers = {"Content-Type": "application/json"},
        method  = "POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            if resp.status != 200:
                log.debug(f"[sender] Unexpected status {resp.status} for inline msg")
                return None
            result = json.loads(resp.read())
            return str(result.get("result", {}).get("message_id", ""))
    except Exception as exc:
        log.debug(f"[sender] Inline send failed: {exc}")
        return None


def edit_message_reply_markup(
    token:      str,
    chat_id:    str,
    message_id: str,
    buttons:    list[list[dict]] | None = None,
) -> None:
    """
    Update or remove inline keyboard buttons on an existing message.
    Pass buttons=None to remove all buttons (expired confirm prompts).
    """
    if not token or not chat_id or not message_id:
        return

    url  = f"https://api.telegram.org/bot{token}/editMessageReplyMarkup"
    payload: dict = {
        "chat_id":    chat_id,
        "message_id": int(message_id),
    }
    if buttons is not None:
        payload["reply_markup"] = {"inline_keyboard": buttons}
    else:
        payload["reply_markup"] = {}

    body = json.dumps(payload).encode()
    req  = urllib.request.Request(
        url,
        data    = body,
        headers = {"Content-Type": "application/json"},
        method  = "POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT):
            pass
    except Exception as exc:
        log.debug(f"[sender] editMessageReplyMarkup failed: {exc}")


def answer_callback_query(token: str, callback_query_id: str, text: str = "") -> None:
    """Acknowledge a callback_query (removes loading spinner on the button)."""
    if not token or not callback_query_id:
        return
    url  = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    body = json.dumps({
        "callback_query_id": callback_query_id,
        "text": text,
    }).encode()
    req  = urllib.request.Request(
        url,
        data    = body,
        headers = {"Content-Type": "application/json"},
        method  = "POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT):
            pass
    except Exception as exc:
        log.debug(f"[sender] answerCallbackQuery failed: {exc}")


def get_updates(token: str, offset: int = 0) -> list[dict]:
    """
    Long-poll for incoming messages and callback queries.
    Returns list of update dicts. Returns [] on any error.
    """
    if not token:
        return []
    url  = f"https://api.telegram.org/bot{token}/getUpdates"
    body = json.dumps({
        "offset":  offset,
        "timeout": 10,
        "allowed_updates": ["message", "callback_query"],
    }).encode()
    req  = urllib.request.Request(
        url,
        data    = body,
        headers = {"Content-Type": "application/json"},
        method  = "POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status != 200:
                return []
            data = json.loads(resp.read())
            return data.get("result", [])
    except Exception as exc:
        log.debug(f"[sender] getUpdates failed: {exc}")
        return []
