"""
margin_poller.py — Periodic margin utilization monitor for Telegram alerts.

Polls every *interval_s* seconds (default 300 = 5 min), reads margin data
from V3 PG metadata (written by the SDK ``report_account_state()``), and
fires MARGIN_WARNING (>70%) or MARGIN_CRITICAL (>85%) events through the
relay. Hysteresis prevents duplicate alerts.

Events fired:
  MARGIN_WARNING    — margin_ratio > 70% (first time or re-crossed)
  MARGIN_CRITICAL   — margin_ratio > 85%
  MARGIN_RECOVERED  — margin was alerted, now < 60%

Data source (V3 native):
  PG `metadata` table — keys `account_margin_used` and `account_balance_total`
  per strategy, written by `NautilusUIClient.report_account_state()`. If no
  strategy publishes margin data, this poller is a no-op.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg2

log = logging.getLogger(__name__)

_WARN_THRESHOLD     = float(os.environ.get("MARGIN_WARN_PCT",     "70"))
_CRITICAL_THRESHOLD = float(os.environ.get("MARGIN_CRITICAL_PCT", "85"))
_RECOVER_THRESHOLD  = float(os.environ.get("MARGIN_RECOVER_PCT",  "60"))

_POLL_INTERVAL = float(os.environ.get("MARGIN_POLL_S", "300"))


async def run_margin_poller(
    on_event:   Callable[[str, dict], Awaitable[None]],
    interval_s: float = _POLL_INTERVAL,
) -> None:
    """
    Async coroutine — polls NUI metadata for margin data every *interval_s*.
    Never returns unless cancelled.  Never raises.
    """
    # Per-strategy alert state: strategy_id → alert level ("warning" | "critical" | None)
    _alerted: dict[str, str | None] = {}

    log.info(
        "[margin] Poller started (poll=%ss, warn=%s%%, critical=%s%%, recover=%s%%)",
        interval_s, _WARN_THRESHOLD, _CRITICAL_THRESHOLD, _RECOVER_THRESHOLD,
    )

    while True:
        await asyncio.sleep(interval_s)

        try:
            loop = asyncio.get_running_loop()
            margin_data = await loop.run_in_executor(None, _read_margin_data)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.debug("[margin] Read error: %s", exc)
            continue

        if not margin_data:
            continue

        # Prune stale entries
        for stale in [k for k in _alerted if k not in margin_data]:
            del _alerted[stale]

        for strategy_id, (margin_used, balance_total) in margin_data.items():
            if balance_total <= 0:
                continue
            margin_pct = (margin_used / balance_total) * 100.0
            prev_level = _alerted.get(strategy_id)

            base = {
                "strategy_id":   strategy_id,
                "margin_pct":    round(margin_pct, 1),
                "margin_used":   round(margin_used, 2),
                "balance_total": round(balance_total, 2),
            }

            if margin_pct >= _CRITICAL_THRESHOLD and prev_level != "critical":
                _alerted[strategy_id] = "critical"
                await on_event("MARGIN_CRITICAL", base)

            elif margin_pct >= _WARN_THRESHOLD and prev_level is None:
                _alerted[strategy_id] = "warning"
                await on_event("MARGIN_WARNING", base)

            elif margin_pct < _RECOVER_THRESHOLD and prev_level is not None:
                _alerted[strategy_id] = None
                await on_event("MARGIN_RECOVERED", base)


def _resolve_dsn() -> str:
    dsn = os.environ.get("POSTGRES_DSN", "").strip()
    if dsn:
        return dsn
    for env_var in ("POSTGRES_DSN_FILE", "PG_NUI_DSN_FILE"):
        path = os.environ.get(env_var, "").strip()
        if path:
            try:
                return Path(path).read_text().strip()
            except Exception:
                continue
    return ""


@contextmanager
def _pg() -> Iterator[psycopg2.extensions.connection]:
    dsn = _resolve_dsn()
    if not dsn:
        raise RuntimeError("POSTGRES_DSN not configured for margin_poller")
    conn = psycopg2.connect(
        dsn, connect_timeout=3, options="-c statement_timeout=5000"
    )
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _read_margin_data() -> dict[str, tuple[float, float]]:
    """Read margin_used + balance_total from V3 PG `metadata`.
    Returns {strategy_id: (margin_used, balance_total)}.
    Never raises — empty dict on any failure."""
    try:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT strategy_id, key, value
                    FROM metadata
                    WHERE key IN ('account_margin_used', 'account_balance_total')
                """)
                rows = cur.fetchall()
    except Exception as exc:
        log.debug("[margin] PG read error: %s", exc)
        return {}

    raw: dict[str, dict[str, float]] = {}
    for sid, key, value in rows:
        try:
            v = float(json.loads(value)) if isinstance(value, str) else float(value)
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        raw.setdefault(sid, {})[key] = v

    out: dict[str, tuple[float, float]] = {}
    for sid, d in raw.items():
        margin  = d.get("account_margin_used")
        balance = d.get("account_balance_total")
        if margin is not None and balance is not None:
            out[sid] = (margin, balance)
    return out
