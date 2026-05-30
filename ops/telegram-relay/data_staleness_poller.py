"""
data_staleness_poller.py — Periodic poller that fires STALE_DATA alerts when the
PostgreSQL/Timescale marketdata becomes stale.

DBV3 cutover:
  - PostgreSQL/Timescale is canonical for live execution.
  - SQLite is non-authoritative and is not used by this poller.

Checks per poll cycle:
  1) candles timeframe='6h' (boundary-based with 2h grace)
  2) candles timeframe='1h' (max age 4h)
  3) candles_5m            (max age 4h)
  4) market_caps           (max age 48h)

Fires:
  STALE_DATA           — when any source becomes stale
  STALE_DATA_RECOVERED — when a previously-stale source is healthy again

All blocking PG reads run in a thread executor so the asyncio event loop is never blocked.
All exceptions are caught — the poller never raises.

Environment variable:
  PG_MARKETDATA_DSN_FILE — path to Docker secret file containing the PG DSN
                           (default: /run/secrets/pg_marketdata_dsn)
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

# ── Thresholds ───────────────────────────────────────────────────────────────
# Item 51-D follow-up (2026-04-27): added 15-min buffer on every threshold so
# the alert doesn't fire during the natural fetch latency window.
# Operator's complaint: "I keep getting data staleness alert from telegram and
# after few mins another message about data being okay."
# Anatomy of the false alert: 1h fetch runs every 3h on the X:10 schedule. The
# 21:10 → 01:10 gap is 4h00m; just before 01:10 the data is 4h+epsilon stale,
# crossing the 4h threshold → STALE_DATA fires. Fetch lands ~01:12 → STALE_DATA_
# RECOVERED a few minutes later. Operator sees a useless ping pair.
# Fix: threshold = max-fetch-gap + ~10 min fetch latency + 5 min user buffer.
# (Operator explicitly asked for 5 min buffer "after the update has worked";
#  the extra 10 min covers the actual download/insert window.)
_MAX_AGE_1H: timedelta = timedelta(hours=4, minutes=15)
_MAX_AGE_5M: timedelta = timedelta(hours=4, minutes=15)
_MCAP_THRESHOLD: timedelta = timedelta(hours=48, minutes=15)
_GRACE_6H: timedelta = timedelta(hours=2, minutes=15)


def _read_text_file(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _read_marketdata_dsn(dsn_file: str | None) -> tuple[str, str]:
    """Return (dsn, source_label). Delegates DSN lookup to the canonical
    resolver (AUD-025); the source_label is best-effort (we don't get
    structured source info from the resolver, so use a generic label)."""
    # Honor explicit dsn_file argument first if caller passed one.
    if dsn_file:
        p = Path(dsn_file)
        if p.exists():
            dsn = _read_text_file(p)
            if dsn:
                return dsn, f"file:{dsn_file}"
    # Fall back to canonical resolver for the marketdata kind.
    from dsn import resolve_dsn_or_none
    dsn = resolve_dsn_or_none("marketdata")
    if dsn:
        return dsn, "canonical:marketdata"
    return "", "missing"


@dataclass(frozen=True)
class PgSnapshot:
    max_6h: datetime | None
    max_1h: datetime | None
    max_5m: datetime | None
    max_mcap_date: date | None


def _pg_snapshot(dsn: str) -> PgSnapshot:
    import psycopg2  # local import: dependency is in the relay image

    def _scalar(cur, sql: str):
        cur.execute(sql)
        row = cur.fetchone()
        return row[0] if row else None

    conn = psycopg2.connect(dsn, connect_timeout=5)
    try:
        with conn.cursor() as cur:
            max_6h = _scalar(
                cur,
                "SELECT MAX(ts) FROM candles WHERE venue='BINANCE' AND timeframe='6h'",
            )
            max_1h = _scalar(
                cur,
                "SELECT MAX(ts) FROM candles WHERE venue='BINANCE' AND timeframe='1h'",
            )
            max_5m = _scalar(
                cur,
                "SELECT MAX(ts) FROM candles_5m WHERE venue='BINANCE'",
            )
            max_mcap_date = _scalar(cur, "SELECT MAX(date) FROM market_caps")

        return PgSnapshot(max_6h=max_6h, max_1h=max_1h, max_5m=max_5m, max_mcap_date=max_mcap_date)
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _is_6h_fresh(now: datetime, max_ts: datetime) -> tuple[bool, str]:
    tf_seconds = 6 * 3600
    current_open = datetime.fromtimestamp(int(now.timestamp() // tf_seconds) * tf_seconds, tz=UTC)
    grace_deadline = current_open + _GRACE_6H
    required_open = (current_open - timedelta(hours=12)) if now < grace_deadline else (current_open - timedelta(hours=6))
    ok = max_ts >= required_open
    return ok, f"required_open>={required_open.strftime('%Y-%m-%d %H:%M UTC')}"


def _age_hours(now: datetime, ts: datetime) -> float:
    return (now - ts).total_seconds() / 3600.0


async def run_data_staleness_poller(
    on_event: Callable[[str, dict], Awaitable[None]],
    *,
    dsn_file: str | None = None,
    interval_s: float = 1800.0,
) -> None:
    """Async coroutine — polls PG every *interval_s* seconds and fires events."""
    was_stale: dict[str, bool] = {
        "candles_6h": False,
        "candles_1h": False,
        "candles_5m": False,
        "market_caps": False,
    }

    loop = asyncio.get_running_loop()

    while True:
        try:
            dsn, dsn_source = _read_marketdata_dsn(dsn_file)
            if not dsn:
                detail = f"PG DSN missing (source={dsn_source})."
                for db_type in was_stale:
                    if not was_stale[db_type]:
                        was_stale[db_type] = True
                        await on_event(
                            "STALE_DATA",
                            {
                                "db_type": db_type,
                                "age_hours": 999.0,
                                "threshold_hours": 0.0,
                                "strategy_id": "system",
                                "detail": detail,
                            },
                        )
                await asyncio.sleep(interval_s)
                continue

            try:
                snap: PgSnapshot = await loop.run_in_executor(None, _pg_snapshot, dsn)
            except Exception as exc:
                detail = f"PG query failed ({dsn_source}): {exc}"
                log.warning("[staleness] %s", detail)
                for db_type in was_stale:
                    if not was_stale[db_type]:
                        was_stale[db_type] = True
                        await on_event(
                            "STALE_DATA",
                            {
                                "db_type": db_type,
                                "age_hours": 999.0,
                                "threshold_hours": 0.0,
                                "strategy_id": "system",
                                "detail": detail,
                            },
                        )
                await asyncio.sleep(interval_s)
                continue

            now = datetime.now(UTC)

            # ── 6h candles ───────────────────────────────────────────────
            if snap.max_6h is None:
                await _set_stale(on_event, "candles_6h", was_stale, age_h=None, threshold_h=0.0, detail="missing 6h candles")
            else:
                ok_6h, detail_6h = _is_6h_fresh(now, snap.max_6h.astimezone(UTC))
                age_h = _age_hours(now, snap.max_6h.astimezone(UTC))
                await _set_stale(
                    on_event,
                    "candles_6h",
                    was_stale,
                    age_h=age_h,
                    threshold_h=0.0,
                    detail=detail_6h,
                    is_stale=(not ok_6h),
                )

            # ── 1h candles ───────────────────────────────────────────────
            if snap.max_1h is None:
                await _set_stale(on_event, "candles_1h", was_stale, age_h=None, threshold_h=_MAX_AGE_1H.total_seconds() / 3600.0, detail="missing 1h candles")
            else:
                max_1h = snap.max_1h.astimezone(UTC)
                age_h = _age_hours(now, max_1h)
                await _set_stale(
                    on_event,
                    "candles_1h",
                    was_stale,
                    age_h=age_h,
                    threshold_h=_MAX_AGE_1H.total_seconds() / 3600.0,
                    detail=f"max_ts={max_1h.strftime('%Y-%m-%d %H:%M UTC')}",
                    is_stale=(now - max_1h) > _MAX_AGE_1H,
                )

            # ── 5m candles ───────────────────────────────────────────────
            if snap.max_5m is None:
                await _set_stale(on_event, "candles_5m", was_stale, age_h=None, threshold_h=_MAX_AGE_5M.total_seconds() / 3600.0, detail="missing 5m candles")
            else:
                max_5m = snap.max_5m.astimezone(UTC)
                age_h = _age_hours(now, max_5m)
                await _set_stale(
                    on_event,
                    "candles_5m",
                    was_stale,
                    age_h=age_h,
                    threshold_h=_MAX_AGE_5M.total_seconds() / 3600.0,
                    detail=f"max_ts={max_5m.strftime('%Y-%m-%d %H:%M UTC')}",
                    is_stale=(now - max_5m) > _MAX_AGE_5M,
                )

            # ── market_caps ──────────────────────────────────────────────
            if snap.max_mcap_date is None:
                await _set_stale(on_event, "market_caps", was_stale, age_h=None, threshold_h=_MCAP_THRESHOLD.total_seconds() / 3600.0, detail="missing market_caps")
            else:
                mcap_dt = datetime.combine(snap.max_mcap_date, datetime.min.time(), tzinfo=UTC)
                age_h = _age_hours(now, mcap_dt)
                await _set_stale(
                    on_event,
                    "market_caps",
                    was_stale,
                    age_h=age_h,
                    threshold_h=_MCAP_THRESHOLD.total_seconds() / 3600.0,
                    detail=f"max_date={snap.max_mcap_date.isoformat()}",
                    is_stale=(now - mcap_dt) > _MCAP_THRESHOLD,
                )

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("[staleness] Unexpected error in poll loop: %s", exc)

        await asyncio.sleep(interval_s)


async def _set_stale(
    on_event: Callable[[str, dict], Awaitable[None]],
    db_type: str,
    was_stale: dict[str, bool],
    *,
    age_h: float | None,
    threshold_h: float,
    detail: str = "",
    is_stale: bool | None = None,
) -> None:
    if is_stale is None:
        if age_h is None:
            is_stale = True
        else:
            is_stale = age_h > threshold_h

    if is_stale and not was_stale[db_type]:
        was_stale[db_type] = True
        await on_event(
            "STALE_DATA",
            {
                "db_type": db_type,
                "age_hours": 999.0 if age_h is None else round(age_h, 1),
                "threshold_hours": threshold_h,
                "strategy_id": "system",
                "detail": detail,
            },
        )
        return

    if (not is_stale) and was_stale[db_type]:
        was_stale[db_type] = False
        await on_event(
            "STALE_DATA_RECOVERED",
            {
                "db_type": db_type,
                "strategy_id": "system",
            },
        )


