"""
chat_id_store.py — Persistent chat_id storage backed by a secret file.

The relay writes chat_id here on first /start from the operator.
All subsequent runs auto-load it — no per-strategy config needed.

File: relay_state/telegram_chat_id.secret (bind-mounted :rw to relay only)
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

_DEFAULT_PATH = "/run/secrets/telegram_chat_id"
_WRITABLE_PATH_ENV = "TELEGRAM_CHAT_ID_WRITE_PATH"
# Item 47-A: when the writable path is empty, fall back to this read-only
# secret mount so a pre-provisioned chat_id (set at deploy time) is honoured
# without requiring the operator to send /start manually after every restart.
_BOOTSTRAP_PATH = "/run/secrets/telegram_chat_id"


class ChatIdStore:
    """
    Read/write helper for the persisted chat_id secret file.

    On cold-start the file is empty → chat_id = None → alerts suppressed until
    the operator sends /start to the bot.
    """

    def __init__(self, path: str | None = None) -> None:
        # Writable path: env override (for local dev) or default secret mount
        self._path = Path(
            path or os.environ.get(_WRITABLE_PATH_ENV, _DEFAULT_PATH)
        )
        # Read-only bootstrap path is consulted only when the writable path
        # holds no chat_id yet — keeps deploy-time secrets from being lost.
        self._bootstrap = Path(_BOOTSTRAP_PATH)

    def _read_bootstrap(self) -> str | None:
        if self._path == self._bootstrap or not self._bootstrap.exists():
            return None
        try:
            text = self._bootstrap.read_text().strip()
            if not text:
                return None
            int(text)
            return text
        except (ValueError, OSError):
            return None

    def load(self) -> str | None:
        """Return the stored chat_id, or None if not yet registered."""
        try:
            text = self._path.read_text().strip()
            if not text:
                # Writable path is present but blank — fall back to the
                # read-only bootstrap secret if it carries a chat_id.
                return self._read_bootstrap()
            # Validate: Telegram chat IDs are integers (may be negative for groups)
            try:
                int(text)
            except ValueError:
                log.warning(
                    f"[chat_id_store] Corrupted chat_id file — contains non-numeric "
                    f"content: {text!r}. Clear the file and send /start again."
                )
                return None
            return text
        except FileNotFoundError:
            # Writable file does not exist yet — bootstrap from the read-only
            # secret mount if one is provided at deploy time.
            return self._read_bootstrap()
        except Exception as exc:
            log.warning(f"[chat_id_store] Load failed: {exc}")
            return None

    def save(self, chat_id: str | int) -> bool:
        """
        Persist chat_id. Returns True on success.

        IMPORTANT: do NOT chmod the file here. With cap_drop:ALL the container
        loses CAP_FOWNER — chmod on a host-owned file silently fails or raises
        PermissionError even when write succeeds. The file's host permissions
        are set once by setup_relay.sh (chmod 600) and must not be changed from
        inside the container. Calling chmod here risks corrupting permissions
        across restarts.
        """
        try:
            chat_id_str = str(chat_id).strip()
            # Validate before writing — Telegram chat IDs are integers
            try:
                int(chat_id_str)
            except ValueError:
                log.error(
                    f"[chat_id_store] Refusing to save invalid chat_id: {chat_id_str!r} "
                    "(expected an integer)"
                )
                return False
            self._path.write_text(chat_id_str)
            log.info(f"[chat_id_store] Saved chat_id={chat_id_str!r} → {self._path}")
            return True
        except Exception as exc:
            log.warning(f"[chat_id_store] Save failed: {exc}")
            return False
