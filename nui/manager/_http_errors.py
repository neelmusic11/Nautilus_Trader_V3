"""Sanitized HTTP error helpers (F-007 SEC-005).

Raw exception text in HTTP responses leaks internal detail — DSNs/connection
strings, table and column names, filesystem paths, library stack context — to
the client. The fix is uniform: log the full exception server-side (so an
operator keeps complete debuggability in the manager log) and return only a
generic, operator-actionable public message to the client.

Usage:

    from nui.manager._http_errors import http_error, error_payload

    try:
        ...
    except Exception as exc:
        raise http_error(500, "Database vacuum failed", exc, log=_mgr.log)

    # for handlers that return a dict body instead of raising:
    except Exception as exc:
        return {"ts": time.time(), **error_payload("metrics unavailable", exc, log=_mgr.log)}

The public message should say WHAT failed (so the operator knows where to
look) without echoing the raw exception. The full `(type: message)` + traceback
goes to the server log only.
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import HTTPException

# Fallback when a call site has no manager logger handy (e.g. module-level
# helpers). This is the SAME logger the manager uses (`manager.py` →
# logging.getLogger("nautilus_ui")), so sanitized errors land in the operator's
# normal manager log even when `log=` is omitted.
_fallback_log = logging.getLogger("nautilus_ui")


def sanitized(
    public_detail: str,
    exc: BaseException,
    *,
    log: Optional[logging.Logger] = None,
) -> str:
    """Log the full exception server-side; return the generic public string.

    The core primitive for the helpers below and for call sites that embed the
    message in a larger structure (e.g. a per-item `errors` list) and must keep
    their existing response key.
    """
    (log or _fallback_log).error(
        "%s (%s: %s)", public_detail, type(exc).__name__, exc, exc_info=exc
    )
    return public_detail


def http_error(
    status_code: int,
    public_detail: str,
    exc: BaseException,
    *,
    log: Optional[logging.Logger] = None,
) -> HTTPException:
    """Log the full exception server-side; return a sanitized HTTPException.

    The returned exception carries only `public_detail` — never the raw
    exception text — so the response cannot leak internal detail.
    """
    return HTTPException(
        status_code=status_code, detail=sanitized(public_detail, exc, log=log)
    )


def error_payload(
    public_detail: str,
    exc: BaseException,
    *,
    log: Optional[logging.Logger] = None,
) -> dict:
    """Log the full exception server-side; return a sanitized `{_error: ...}`.

    For handlers that return a JSON body (HTTP 200 with an error field) rather
    than raising. Merge into the response dict.
    """
    return {"_error": sanitized(public_detail, exc, log=log)}
