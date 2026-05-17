#!/usr/bin/env python3
"""scan_marketdata_gaps.py — daily safety-net gap scanner for marketdata tables.

What it does:
    For each (table, timeframe) target, finds time slots missing relative to
    the regular cadence and reports a structured summary. Designed to run
    once per day from binance_data_refresh_loop.sh as a defence against any
    missed cron fire (container restart inside a critical window, exchange
    blip, mid-batch crash that wasn't caught by the next regular fetch).

How it detects gaps:
    SQL window-function approach (LAG over ordered timestamps per symbol).
    For each symbol with rows in the last LOOKBACK_DAYS, find any pair of
    consecutive rows whose interval exceeds the expected cadence by 1.5x
    (jitter tolerance). Each such pair is a gap.

    Also detects "tail gaps" — symbols whose latest row is older than
    `now - 1.5 × expected_interval`, i.e. recent fetches missed them.

Why LAG vs cross-join generate_series:
    Cross-join scales O(symbols × intervals_in_window). For 5m × 500
    symbols × 30 days that's ~4M expected slots to LEFT JOIN against ~4M
    actual rows. LAG runs over the actual rows (typically ≤ expected) and
    only flags real gaps. Much faster on the same data.

Modes:
    --report      print a summary table; exit 0 (no backfill triggered)
    --report-json emit JSON for downstream alerting
    Default      exit 1 if any non-trivial gap detected (>5% missing for any target)

The bash loop wraps this with the existing fetch_data.py invocations; if
the scanner reports gaps, the loop re-runs the relevant fetch (which is
ON CONFLICT DO NOTHING idempotent and will fill the gap).

Schema reference:
    candles      (ts, symbol, venue, timeframe, ...)  — 1h, 6h, 1d
    candles_5m   (ts, symbol, venue, ...)              — 5m only
    funding_rates (ts, symbol, venue, rate)            — 8h cycle
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import dataclass, asdict
from datetime import date
from typing import Optional

import psycopg2
import psycopg2.extras


log = logging.getLogger("backfill.scan")


# ─── Targets ────────────────────────────────────────────────────────────────
#
# Each target = (label, table, timeframe_filter, expected_interval_seconds,
#                lookback_days). timeframe_filter is None for tables that
# don't have a `timeframe` column (candles_5m, funding_rates).
#
# Lookback windows are intentionally tighter than each fetch's own --days
# window — the goal is to catch RECENT gaps that would degrade live
# strategy decisions, not to backfill all of history.

@dataclass
class Target:
    label: str
    table: str
    timeframe: Optional[str]   # None means table has no `timeframe` column
    interval_seconds: int
    lookback_days: int
    # Maximum tolerated gap as a multiple of interval. 1.5 means a gap
    # > 1.5 * interval flags as a missed fetch. Set higher for cadences
    # where the upstream API itself has irregularity (funding 8h has
    # multi-second jitter on Binance; raise to 1.2 to avoid false positives
    # while still catching missed fetches).
    jitter_factor: float = 1.5
    # Symbol is considered "currently active" if it has at least one row
    # within the last (active_window_seconds) seconds. This filters out
    # delisted symbols whose most-recent row sits weeks back — those
    # aren't gaps the cron can fix (Binance no longer serves the symbol),
    # so reporting them as actionable findings is noise.
    active_window_seconds: int = 0   # 0 = derived from interval × 24 below

    def effective_active_window(self) -> int:
        if self.active_window_seconds:
            return self.active_window_seconds
        # Default: 24 intervals back. 5m → 2h, 1h → 24h, 6h → 6d, 1d → 24d.
        return self.interval_seconds * 24


TARGETS: list[Target] = [
    # active_window override for fast cadences: 5m gives 2h via default but
    # we want a tighter "actively traded recently" gate to avoid stale
    # symbols floating in the report; explicit overrides below.
    Target("5m  spot",      "candles_5m",    None, 5 * 60,        7,  active_window_seconds=2 * 3600),
    Target("1h  futures",   "candles",       "1h", 60 * 60,      14,  active_window_seconds=12 * 3600),
    Target("6h  futures",   "candles",       "6h", 6 * 60 * 60,  30,  active_window_seconds=2 * 86400),
    Target("1d  futures",   "candles",       "1d", 24 * 60 * 60, 60,  active_window_seconds=4 * 86400),
    Target("8h  funding",   "funding_rates", None, 8 * 60 * 60,  30,  jitter_factor=1.2, active_window_seconds=2 * 86400),
]


# ─── Result types ───────────────────────────────────────────────────────────

@dataclass
class TargetResult:
    label: str
    table: str
    active_symbols: int
    rows_in_window: int
    midstream_gap_pairs: int       # gaps between two existing rows
    tail_gap_symbols: int          # symbols whose latest row is too old
    oldest_midstream_gap_ts: Optional[str]
    worst_tail_gap_seconds: Optional[int]
    sample_offending_symbols: list[str]   # up to 5
    healthy: bool                  # all derived signals == 0


def severity_threshold_pct() -> float:
    """When `--report` is NOT set, exit nonzero if any target's missing
    fraction exceeds this. Loose enough to ignore single-row blips, tight
    enough to catch real misses."""
    return float(os.environ.get("BACKFILL_FAIL_PCT", "5.0"))


# ─── Core scan ──────────────────────────────────────────────────────────────

def _scan_target(cur, t: Target) -> TargetResult:
    """Run two queries against the target table:

    Q1. Mid-stream gaps via LAG: any two consecutive rows for a symbol
        where the interval exceeds t.interval_seconds * jitter_factor.

    Q2. Tail gaps: symbols whose max(ts) is older than
        now - 1.5 * expected_interval.
    """
    timeframe_pred = "AND timeframe = %(timeframe)s" if t.timeframe else ""
    params = {
        "lookback_days": t.lookback_days,
        "tail_threshold_seconds": int(t.interval_seconds * t.jitter_factor),
        "max_gap_seconds": int(t.interval_seconds * t.jitter_factor),
        "active_window_seconds": t.effective_active_window(),
    }
    if t.timeframe:
        params["timeframe"] = t.timeframe

    # Restrict every analysis below to "currently active" symbols — those
    # with at least one row within the active window. Without this filter,
    # delisted symbols (whose latest row may be weeks old) flood the report
    # with non-actionable findings — fetch_data.py won't refetch them
    # because Binance no longer lists them.
    active_symbols_cte = """
        active_symbols AS (
            SELECT DISTINCT symbol
              FROM \"{table}\"
             WHERE venue = 'BINANCE'
               AND ts > NOW() - (%(active_window_seconds)s || ' seconds')::interval
               {tf}
        ),
        window_rows AS (
            SELECT c.symbol, c.ts
              FROM \"{table}\" c
              JOIN active_symbols a USING (symbol)
             WHERE c.venue = 'BINANCE'
               AND c.ts > NOW() - (%(lookback_days)s || ' days')::interval
               {tf_c}
        )
    """.format(
        table=t.table,
        tf=timeframe_pred,
        tf_c=("AND c.timeframe = %(timeframe)s" if t.timeframe else ""),
    )

    # Q1: mid-stream gaps (only across active symbols)
    cur.execute(
        f"""
        WITH {active_symbols_cte},
        ordered AS (
            SELECT
                symbol,
                ts,
                LAG(ts) OVER (PARTITION BY symbol ORDER BY ts) AS prev_ts
              FROM window_rows
        ),
        gaps AS (
            SELECT symbol, ts, prev_ts,
                   EXTRACT(EPOCH FROM (ts - prev_ts))::bigint AS gap_s
              FROM ordered
             WHERE prev_ts IS NOT NULL
               AND ts - prev_ts > (%(max_gap_seconds)s || ' seconds')::interval
        )
        SELECT
            (SELECT count(*) FROM gaps)                       AS gap_count,
            (SELECT count(DISTINCT symbol) FROM gaps)         AS gap_symbols,
            (SELECT MIN(prev_ts) FROM gaps)                   AS oldest_gap_after,
            (SELECT count(DISTINCT symbol) FROM active_symbols) AS active_symbols,
            (SELECT count(*) FROM window_rows)                AS rows_in_window
        """,
        params,
    )
    row = cur.fetchone()
    gap_count = row["gap_count"] or 0
    gap_symbols = row["gap_symbols"] or 0
    oldest_gap_after = row["oldest_gap_after"]
    active_symbols = row["active_symbols"] or 0
    rows_in_window = row["rows_in_window"] or 0

    # Q2: tail gaps (active symbols whose latest row is stale)
    cur.execute(
        f"""
        WITH {active_symbols_cte},
        per_symbol AS (
            SELECT symbol, MAX(ts) AS last_ts
              FROM window_rows
             GROUP BY symbol
        ),
        stale AS (
            SELECT symbol, last_ts,
                   EXTRACT(EPOCH FROM (NOW() - last_ts))::bigint AS lag_s
              FROM per_symbol
             WHERE NOW() - last_ts > (%(tail_threshold_seconds)s || ' seconds')::interval
        )
        SELECT count(*)                AS tail_count,
               max(lag_s)              AS worst_lag_s,
               array_agg(symbol)
                 FILTER (WHERE lag_s IS NOT NULL) AS sample
          FROM stale
        """,
        params,
    )
    tail = cur.fetchone()
    tail_count = tail["tail_count"] or 0
    worst_lag_s = tail["worst_lag_s"]
    sample = (tail["sample"] or [])[:5]

    healthy = gap_count == 0 and tail_count == 0
    return TargetResult(
        label=t.label,
        table=t.table,
        active_symbols=active_symbols,
        rows_in_window=rows_in_window,
        midstream_gap_pairs=gap_count,
        tail_gap_symbols=tail_count,
        oldest_midstream_gap_ts=oldest_gap_after.isoformat() if oldest_gap_after else None,
        worst_tail_gap_seconds=worst_lag_s,
        sample_offending_symbols=sample,
        healthy=healthy,
    )


def _connect():
    """Same env-var contract as fetch_data.py / pg_sync.py: prefer
    `PG_MARKETDATA_DSN_FILE` (Docker secret path), then `PG_MARKETDATA_DSN`
    (literal DSN), then `DATABASE_URL`, then discrete `POSTGRES_*` envs."""
    # 1. Docker-secret-style file pointer
    dsn_file = os.environ.get("PG_MARKETDATA_DSN_FILE")
    if dsn_file and os.path.isfile(dsn_file):
        with open(dsn_file, "r", encoding="utf-8") as fh:
            dsn = fh.read().strip()
        if dsn:
            return psycopg2.connect(dsn, connect_timeout=10)

    # 2. Literal DSN env var
    dsn = os.environ.get("PG_MARKETDATA_DSN") or os.environ.get("DATABASE_URL")
    if dsn:
        return psycopg2.connect(dsn, connect_timeout=10)

    # 3. Discrete POSTGRES_* env vars
    return psycopg2.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        user=os.environ.get("POSTGRES_USERNAME") or os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ.get("POSTGRES_DATABASE") or os.environ["POSTGRES_DB"],
        connect_timeout=10,
    )


def _format_report(results: list[TargetResult]) -> str:
    """Pretty multi-line report for human eyes / container logs."""
    lines = []
    lines.append(
        "{:<14} {:>9} {:>11} {:>12} {:>11} {:>9}  {}".format(
            "TARGET", "SYMBOLS", "ROWS", "MID-GAPS", "TAIL-LAGS", "STATUS", "WORST"
        )
    )
    lines.append("-" * 100)
    for r in results:
        worst_lag = (
            f"{r.worst_tail_gap_seconds // 3600}h{(r.worst_tail_gap_seconds % 3600) // 60}m"
            if r.worst_tail_gap_seconds is not None
            else "-"
        )
        lines.append(
            "{:<14} {:>9} {:>11} {:>12} {:>11} {:>9}  {}".format(
                r.label,
                r.active_symbols,
                r.rows_in_window,
                r.midstream_gap_pairs,
                r.tail_gap_symbols,
                "ok" if r.healthy else "GAP",
                worst_lag,
            )
        )
        if r.sample_offending_symbols:
            lines.append(
                f"               example tail-lag symbols: {', '.join(r.sample_offending_symbols)}"
            )
        if r.oldest_midstream_gap_ts:
            lines.append(
                f"               oldest mid-stream gap after: {r.oldest_midstream_gap_ts}"
            )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--report",
        action="store_true",
        help="Print report and exit 0 regardless of findings.",
    )
    parser.add_argument(
        "--report-json",
        action="store_true",
        help="Emit JSON to stdout (for parsing by alerting/log shippers).",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        conn = _connect()
    except Exception as exc:
        log.error("PG connect failed: %s", exc)
        return 2

    results: list[TargetResult] = []
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        for t in TARGETS:
            try:
                r = _scan_target(cur, t)
                results.append(r)
            except Exception as exc:
                log.error("scan failed for target=%s: %s", t.label, exc)
                results.append(TargetResult(
                    label=t.label, table=t.table, active_symbols=0,
                    rows_in_window=0, midstream_gap_pairs=-1,
                    tail_gap_symbols=-1, oldest_midstream_gap_ts=None,
                    worst_tail_gap_seconds=None,
                    sample_offending_symbols=[], healthy=False,
                ))

        # ── market_caps freshness (daily snapshot, not covered by TARGETS above) ──
        try:
            cur.execute("SELECT MAX(date) AS latest FROM market_caps")
            mc_row = cur.fetchone()
            mc_latest_raw = mc_row["latest"] if mc_row and mc_row["latest"] is not None else None
            if mc_latest_raw is None:
                log.warning("market_caps: table is empty — no CMC/CG data loaded")
            else:
                mc_date = (
                    mc_latest_raw if isinstance(mc_latest_raw, date)
                    else date.fromisoformat(str(mc_latest_raw)[:10])
                )
                staleness_days = (date.today() - mc_date).days
                if staleness_days > 1:
                    log.warning(
                        "market_caps stale: latest=%s (%dd old) — CMC/CG fetch may have failed",
                        mc_date, staleness_days,
                    )
                else:
                    log.info("market_caps: fresh (latest=%s)", mc_date)
        except Exception as exc:
            log.error("market_caps freshness check failed: %s", exc)

    conn.close()

    if args.report_json:
        print(json.dumps([asdict(r) for r in results], default=str, indent=2))
    else:
        print(_format_report(results))

    if args.report or args.report_json:
        return 0

    # Default: nonzero exit if any target shows gaps above threshold.
    # Threshold definition: any tail gap OR mid-stream gaps for >5% of active
    # symbols (default — override via BACKFILL_FAIL_PCT env var).
    threshold = severity_threshold_pct()
    bad = []
    for r in results:
        if r.tail_gap_symbols > 0:
            bad.append(f"{r.label}: {r.tail_gap_symbols} symbols tail-stale")
        if r.midstream_gap_pairs > 0 and r.active_symbols > 0:
            pct = (r.midstream_gap_pairs / r.active_symbols) * 100.0
            if pct > threshold:
                bad.append(
                    f"{r.label}: {r.midstream_gap_pairs} mid-stream gaps "
                    f"across symbols ({pct:.1f}% > {threshold:.1f}% threshold)"
                )
    if bad:
        log.warning("Gap findings above threshold:\n  - " + "\n  - ".join(bad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
