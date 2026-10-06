"""Canonical marketdata DSN policy shared by updater writers and readiness.

The generic ``dsn.resolve_dsn("marketdata")`` resolver intentionally includes
direct ``*_DSN`` env fallbacks for dev/test compatibility. The data-updater
writer path has an additional security gate: direct env DSNs are ignored unless
``ALLOW_PG_DSN_ENV=1``. Startup readiness must use the same gate, otherwise it
can pass against a DSN source the subsequent writer/backfill path rejects.
"""

from __future__ import annotations

import os


def read_marketdata_dsn() -> tuple[str, str]:
    """Resolve marketdata PG DSN using the writer's canonical policy.

    Returns ``(dsn, source_label)``. The source label is
    ``"canonical:marketdata"`` when the resolver succeeds; structured per-tier
    attribution is not exposed by the resolver but is available in its error
    message on miss.
    """
    from dsn import DSNUnresolvedError, resolve_dsn, resolve_dsn_or_none

    allow_env = os.environ.get("ALLOW_PG_DSN_ENV", "").strip() == "1"
    if not allow_env:
        backup = {k: os.environ.pop(k, None) for k in ("PG_MARKETDATA_DSN", "POSTGRES_DSN")}
        try:
            dsn = resolve_dsn_or_none("marketdata")
        finally:
            for key, value in backup.items():
                if value is not None:
                    os.environ[key] = value
    else:
        dsn = resolve_dsn_or_none("marketdata")

    if dsn:
        return dsn, "canonical:marketdata"

    hint = "" if allow_env else (
        " (note: direct PG_MARKETDATA_DSN/POSTGRES_DSN env vars are ignored "
        "unless ALLOW_PG_DSN_ENV=1 — dev only; production uses the pg_dsn secret)"
    )
    try:
        resolve_dsn("marketdata")
    except DSNUnresolvedError as exc:
        raise RuntimeError(f"PG DSN not configured: {exc}{hint}") from exc
    raise RuntimeError(
        f"PG DSN not configured (expected /run/secrets/pg_marketdata_dsn){hint}"
    )
