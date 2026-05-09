#!/usr/bin/env python3
"""initial_historical_backfill.py — one-shot historical seed for fresh deployments.

Why this exists
===============
Strategies, regime classifiers, and risk gates in this stack require
historical lookback windows ranging from a few days (5m intraday signals)
to two years (BTC SMA200 / ATR-rank, multi-quarter funding-skew studies).
On a brand-new deployment the marketdata tables are empty — the regular
hourly cron would only have a few candles to work with on its first fires,
and every gate would either fail open (no data → neutral) or fail closed
(no data → no trade), neither of which gives the operator a working system.

This script seeds the canonical marketdata tables with one-shot historical
loads sized to satisfy the longest known lookback. After it completes, the
regular cron takes over for incremental refreshes.

Idempotency
===========
Three gates, in order:

    1. Sentinel row in `initial_backfill_log` with status='completed'
       → exit 0 immediately (already done)

    2. Marketdata tables already non-empty (any of candles, candles_5m,
       funding_rates) AND no sentinel row
       → refuse to run; print warning and exit 0
       → operator must explicitly re-run with INITIAL_BACKFILL_FORCE=1

    3. All clear → INSERT sentinel as 'in_progress', run fetches, on
       success UPDATE to 'completed', on failure UPDATE to 'failed' with
       error message (so a retry can pick up where it left off)

Coverage
========
Defaults are sized for a typical multi-strategy fleet:

    Timeframe  Days  Reason
    ─────────  ────  ──────
    5m         90    Intraday strategies use 1-30 day lookbacks; 90 gives
                     headroom for any new strategy that wants more.
    1h         730   Two years — covers BTC regime SMA200 + ATR rank +
                     all currently shipped strategies.
    6h         730   Same — used by some longer-horizon trend filters.
    1d         730   BTC SMA200 (~6 months) + multi-year regime studies.
    funding    730   Funding-skew strategies look back 1-3 months
                     typically; 2 years gives statistical headroom for
                     regime backtests.

Tunable via env (override before invocation):

    INITIAL_BACKFILL_DAYS_5M       (default 90)
    INITIAL_BACKFILL_DAYS_1H       (default 730)
    INITIAL_BACKFILL_DAYS_6H       (default 730)
    INITIAL_BACKFILL_DAYS_1D       (default 730)
    INITIAL_BACKFILL_DAYS_FUNDING  (default 730)
    INITIAL_BACKFILL_SKIP_5M       (set to "1" to skip 5m — useful on
                                    constrained-disk deployments; ~26M rows)
    INITIAL_BACKFILL_FORCE         (set to "1" to bypass the empty-tables
                                    gate; used for re-runs after a partial
                                    failure or for testing)

Operational profile
===================
Runtime: ~30-90 minutes depending on Binance rate limits and the number
of currently-listed symbols. Each fetch_data.py subprocess respects the
existing rate limiter so this won't trip the 1500 req/min ceiling.

Disk: ~38M rows added (~6-8 GB after PG compression). Operator should
have at least 20 GB free on the data volume before running.

Safety: every fetch uses ON CONFLICT DO NOTHING, so a mid-stream crash
followed by a retry will not corrupt existing rows. The sentinel goes
through 'in_progress' → 'completed' so a partial run doesn't get marked
done; operator can re-run with FORCE=1 to retry.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg2

log = logging.getLogger("initial_backfill")

SENTINEL_NAME = "initial_historical_backfill"
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
FETCH_DATA = os.path.join(SCRIPTS_DIR, "fetch_data.py")


# ─── Targets ─────────────────────────────────────────────────────────────

@dataclass
class FetchTarget:
    label: str
    days_env: str
    default_days: int
    fetch_args: list[str]   # args after `python3 fetch_data.py`
    skip_env: str = ""      # if set + truthy → skip this target

    def resolved_days(self) -> int:
        return int(os.environ.get(self.days_env, str(self.default_days)))

    def should_skip(self) -> bool:
        return bool(self.skip_env) and bool(int(os.environ.get(self.skip_env, "0") or "0"))


TARGETS: list[FetchTarget] = [
    # Order matters: cheapest-first so an early failure leaves something
    # useful (1d done means BTC regime works even if 5m doesn't finish).
    FetchTarget(
        label="1d  futures candles (BTC regime + ATR-rank)",
        days_env="INITIAL_BACKFILL_DAYS_1D",
        default_days=730,
        fetch_args=["candles", "--venue", "binance", "-t", "1d", "--all"],
    ),
    FetchTarget(
        label="6h  futures candles",
        days_env="INITIAL_BACKFILL_DAYS_6H",
        default_days=730,
        fetch_args=["candles", "--venue", "binance", "-t", "6h", "--all"],
    ),
    FetchTarget(
        label="funding rates (8h cycle)",
        days_env="INITIAL_BACKFILL_DAYS_FUNDING",
        default_days=730,
        fetch_args=["funding", "--venue", "binance", "--all"],
    ),
    FetchTarget(
        label="1h  futures candles",
        days_env="INITIAL_BACKFILL_DAYS_1H",
        default_days=730,
        fetch_args=["candles", "--venue", "binance", "-t", "1h", "--all"],
    ),
    FetchTarget(
        label="5m  spot candles (largest — ~26M rows)",
        days_env="INITIAL_BACKFILL_DAYS_5M",
        default_days=90,
        fetch_args=["candles", "--venue", "binance", "-t", "5m", "--type", "spot", "--all"],
        skip_env="INITIAL_BACKFILL_SKIP_5M",
    ),
]


# ─── PG plumbing ─────────────────────────────────────────────────────────

def _connect():
    """Same env-var contract as fetch_data.py / pg_sync.py / scan_marketdata_gaps.py."""
    dsn_file = os.environ.get("PG_MARKETDATA_DSN_FILE")
    if dsn_file and os.path.isfile(dsn_file):
        with open(dsn_file, "r", encoding="utf-8") as fh:
            dsn = fh.read().strip()
        if dsn:
            return psycopg2.connect(dsn, connect_timeout=10)
    dsn = os.environ.get("PG_MARKETDATA_DSN") or os.environ.get("DATABASE_URL")
    if dsn:
        return psycopg2.connect(dsn, connect_timeout=10)
    return psycopg2.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        user=os.environ.get("POSTGRES_USERNAME") or os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ.get("POSTGRES_DATABASE") or os.environ["POSTGRES_DB"],
        connect_timeout=10,
    )


@contextmanager
def _conn():
    c = _connect()
    try:
        yield c
    finally:
        c.close()


# ─── Gate logic ──────────────────────────────────────────────────────────

def _sentinel_status() -> str | None:
    """Return current status of our sentinel row, or None if it does not exist."""
    with _conn() as c, c.cursor() as cur:
        # Tolerate the table not existing yet (very-fresh DB before
        # init/34 ran) so this script can be invoked safely from any
        # bootstrap path. Caller treats None as "first attempt".
        cur.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema='public' AND table_name='initial_backfill_log'"
        )
        if not cur.fetchone():
            return None
        cur.execute(
            "SELECT status FROM initial_backfill_log WHERE name=%s",
            (SENTINEL_NAME,),
        )
        row = cur.fetchone()
        return row[0] if row else None


def _marketdata_is_empty() -> bool:
    """True iff every primary marketdata table has zero rows."""
    with _conn() as c, c.cursor() as cur:
        for table in ("candles", "candles_5m", "funding_rates"):
            cur.execute(f'SELECT EXISTS (SELECT 1 FROM "{table}" LIMIT 1)')
            (has_row,) = cur.fetchone()
            if has_row:
                return False
    return True


def _record_started(operator: str) -> None:
    with _conn() as c, c.cursor() as cur:
        cur.execute(
            """
            INSERT INTO initial_backfill_log (name, status, started_ts, operator, notes)
            VALUES (%s, 'in_progress', now(), %s,
                    'Started by initial_historical_backfill.py')
            ON CONFLICT (name) DO UPDATE SET
              status      = 'in_progress',
              started_ts  = now(),
              completed_ts = NULL,
              operator    = EXCLUDED.operator,
              notes       = EXCLUDED.notes
            """,
            (SENTINEL_NAME, operator),
        )
        c.commit()


def _record_completed(notes: str) -> None:
    with _conn() as c, c.cursor() as cur:
        cur.execute(
            """
            UPDATE initial_backfill_log
               SET status='completed', completed_ts=now(), notes=%s
             WHERE name=%s
            """,
            (notes, SENTINEL_NAME),
        )
        c.commit()


def _record_failed(notes: str) -> None:
    with _conn() as c, c.cursor() as cur:
        cur.execute(
            """
            UPDATE initial_backfill_log
               SET status='failed', completed_ts=now(), notes=%s
             WHERE name=%s
            """,
            (notes, SENTINEL_NAME),
        )
        c.commit()


# ─── Worker ──────────────────────────────────────────────────────────────

def _run_target(t: FetchTarget) -> tuple[bool, str]:
    """Invoke fetch_data.py for one target. Returns (success, summary)."""
    if t.should_skip():
        msg = f"SKIPPED via {t.skip_env}=1"
        log.warning("[%s] %s", t.label, msg)
        return True, msg

    days = t.resolved_days()
    args = ["python3", FETCH_DATA] + t.fetch_args + ["--days", str(days)]
    log.info("[%s] starting (days=%d) — cmd=%s", t.label, days, " ".join(args))
    started = time.time()
    try:
        # Stream stdout/stderr through to our own so cron-tail captures it.
        proc = subprocess.run(args, check=False)
    except Exception as exc:
        return False, f"subprocess exception: {exc}"
    elapsed = time.time() - started
    if proc.returncode != 0:
        return False, f"exit={proc.returncode} after {elapsed:.0f}s"
    return True, f"OK ({elapsed:.0f}s, {days}d)"


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("INITIAL_BACKFILL_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    operator = os.environ.get("INITIAL_BACKFILL_OPERATOR", "data-updater-startup")
    force = bool(int(os.environ.get("INITIAL_BACKFILL_FORCE", "0") or "0"))

    # ── Gate 1: completed sentinel ──────────────────────────────────────
    try:
        status = _sentinel_status()
    except Exception as exc:
        log.error("Could not read sentinel (PG unreachable?): %s", exc)
        return 2
    if status == "completed":
        log.info("Sentinel says initial_historical_backfill is already completed — nothing to do.")
        return 0

    # ── Gate 2: marketdata already populated ────────────────────────────
    try:
        empty = _marketdata_is_empty()
    except Exception as exc:
        log.error("Could not check marketdata tables: %s", exc)
        return 2

    if not empty and not force:
        log.warning(
            "Marketdata tables already contain rows but no completed sentinel exists. "
            "Refusing to run to avoid touching existing data. "
            "If this is intentional (e.g. partial-failure retry), re-run with "
            "INITIAL_BACKFILL_FORCE=1."
        )
        return 0

    if status == "in_progress" and not force:
        log.warning(
            "Sentinel says a previous attempt is in_progress. Either it is still "
            "running in another process, or it crashed mid-load. Re-run with "
            "INITIAL_BACKFILL_FORCE=1 to retry."
        )
        return 0

    # ── Run ─────────────────────────────────────────────────────────────
    log.info(
        "Starting initial historical backfill (operator=%s, force=%s, marketdata_empty=%s)",
        operator, force, empty,
    )
    _record_started(operator)

    summaries: list[str] = []
    overall_ok = True
    overall_started = time.time()
    for t in TARGETS:
        ok, summary = _run_target(t)
        summaries.append(f"{t.label}: {summary}")
        if not ok:
            overall_ok = False
            log.error("Target failed: %s — %s", t.label, summary)
            # Continue with remaining targets so we get partial progress
            # rather than all-or-nothing. Sentinel records 'failed' below
            # so a retry can pick up where this run stopped.

    overall_elapsed = time.time() - overall_started
    notes = (
        f"Completed in {overall_elapsed:.0f}s. "
        f"Outcomes:\n  - " + "\n  - ".join(summaries)
    )

    if overall_ok:
        _record_completed(notes)
        log.info("Initial historical backfill completed in %.0fs.", overall_elapsed)
        return 0
    else:
        _record_failed(notes)
        log.error("Initial historical backfill finished with errors after %.0fs.", overall_elapsed)
        return 1


if __name__ == "__main__":
    sys.exit(main())
