"""Audit log helpers — A3.T1.7+ helper extraction (post-chunk-5).

Provides the standalone audit-write helpers used by manager.py and all
carved routers (admin / auth / trades). Each function opens its own
short-lived SQLite connection via ``get_db`` so the caller doesn't have
to hold one open.

Re-exported from manager.py so router files using
``_mgr._audit_v3`` / ``_mgr._write_audit_log_standalone`` keep working.
"""

from __future__ import annotations

import logging
import time

log = logging.getLogger(__name__)


def _write_audit_log_standalone(action: str, actor: str = "web_ui",
                                strategy_id: str = None, detail: str = "") -> None:
    """Fire-and-forget audit write for endpoints that don't hold an open get_db()."""
    from nui.manager.db import get_db
    from nui.manager.commands import _write_audit_log
    try:
        with get_db() as db:
            _write_audit_log(db, time.time(), "web_ui", actor, strategy_id,
                             action, None, "success", detail)
    except Exception as exc:
        log.debug(f"[audit] standalone write failed: {exc}")


def _audit_v3(action: str, target: str = None, result: str = "success",
              detail: str = "", strategy_id: str = None,
              actor: str = "web_ui") -> None:
    """Write a system-action audit row from the web UI layer."""
    from nui.manager.db import get_db
    from nui.manager.commands import _write_audit_log
    try:
        with get_db() as db:
            _write_audit_log(
                db, time.time(), actor, "web_ui",
                strategy_id, action, None, result, detail or (target or ""), None,
            )
            db.commit()
    except Exception as exc:
        log.debug(f"[audit_v3] write failed: {exc}")
