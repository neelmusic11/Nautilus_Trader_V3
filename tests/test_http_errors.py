"""Behavioural tests for the F-007 SEC-005 sanitized-error helpers.

The invariant under test: the value returned to the CLIENT carries only the
generic public message and NEVER the raw exception text, while the full
exception (type + message + traceback) IS logged server-side so operators keep
debuggability.
"""
from __future__ import annotations

import logging

import pytest

from nui.manager._http_errors import http_error, error_payload, sanitized

SECRET = "postgresql://user:hunter2@db:5432/secret_dsn"


def _boom() -> Exception:
    return RuntimeError(SECRET)


def test_http_error_response_is_sanitized_and_logs_full(caplog):
    try:
        raise RuntimeError(SECRET)
    except RuntimeError as e:
        with caplog.at_level(logging.ERROR, logger="nautilus_ui"):
            exc = http_error(500, "backup failed", e)
    # Returned to client: only the public message, never the secret.
    assert exc.status_code == 500
    assert exc.detail == "backup failed"
    assert SECRET not in str(exc.detail)
    # Server-side log: the secret is in the message AND a real traceback is
    # attached (exc_info), so the "full exception logged" half is non-vacuous.
    rec = next(r for r in caplog.records if "backup failed" in r.getMessage())
    assert SECRET in rec.getMessage()
    assert rec.exc_info is not None and rec.exc_info[0] is RuntimeError
    assert rec.exc_info[2] is not None  # traceback object present


def test_http_error_preserves_status_code():
    assert http_error(502, "x", _boom()).status_code == 502
    assert http_error(503, "y", _boom()).status_code == 503


def test_error_payload_is_sanitized(caplog):
    with caplog.at_level(logging.ERROR, logger="nautilus_ui"):
        payload = error_payload("metrics unavailable", _boom())
    assert payload == {"_error": "metrics unavailable"}
    assert SECRET not in str(payload)
    assert any(r.levelno == logging.ERROR for r in caplog.records)


def test_sanitized_returns_public_and_logs(caplog):
    with caplog.at_level(logging.ERROR, logger="nautilus_ui"):
        msg = sanitized("vacuum failed", _boom())
    assert msg == "vacuum failed"
    assert SECRET not in msg


def test_logs_include_exception_type(caplog):
    """The server log must carry the exception TYPE so operators can triage."""
    with caplog.at_level(logging.ERROR, logger="nautilus_ui"):
        http_error(500, "x", ValueError("bad dsn"))
    blob = "\n".join(r.getMessage() for r in caplog.records)
    assert "ValueError" in blob


def test_custom_logger_is_used():
    log = logging.getLogger("test_custom_sec005")
    records = []
    log.addHandler(logging.Handler())
    log.handlers[-1].emit = lambda r: records.append(r)  # type: ignore
    log.setLevel(logging.ERROR)
    sanitized("oops", _boom(), log=log)
    assert records and any("oops" in r.getMessage() for r in records)
