#!/usr/bin/env bash
# binance_data_refresh_loop.sh — DBV3 (dev): PG-canonical Binance updater loop.
#
# Non-negotiable: SQLite is NOT authoritative in this stack.
# This loop writes marketdata into PostgreSQL/Timescale only.
#
# W4-001: All data fetching now uses fetch_data.py (direct Binance REST API,
# zero ccxt dependency). Old ccxt scripts removed.
#
# Schedule (UTC) — refactored 2026-05-09 to fix the 4h freshness gap that
# fired STALE_DATA Telegram alerts at ~00:25 every day. The previous schedule
# ran 1h/5m candles every 3 hours starting at 01:10/01:15, leaving a 4-hour
# void from 21:10/21:15 → 01:10/01:15 that crossed the health monitor's 4h
# stale threshold.
#
# Hourly (every HH):
#   HH:10  1h futures candles
#   HH:15  5m spot candles
#
# Daily-once / less-frequent (gated by hour-of-day inside the loop):
#   00:05  CMC market caps        (optional if no key)
#   00:30  CoinGecko market caps  (optional if no key)
#   00:00 / 08:00 / 16:00  Funding rates          (Binance 8h cadence)
#   01:45  1d futures candles     (BTC regime SMA200 + ATR rank)
#   00:30 / 06:30 / 12:30 / 18:30  6h futures candles
#
# Health: writes /tmp/data_updater_health at startup + after every step.
# Fail-closed: if a critical PG write step fails, the process exits non-zero so
#              Docker restarts it (self-healing).

set -euo pipefail

LOG_DIR="/app/logs"
mkdir -p "$LOG_DIR" 2>/dev/null || true

# File logging is best-effort, never fatal.
#
# Bug fixed 2026-06-08: previously `_log` piped through `tee -a "$LOG_DIR/..."`,
# and under `set -euo pipefail` a `tee` failure (the bind-mounted host log dir
# created with the wrong owner → "Permission denied") returned non-zero and
# EXITED the whole updater on its very first log line. Docker's `unless-stopped`
# policy then turned that into a tight crash-loop (observed: RestartCount=1283
# before the dir perms happened to get fixed). stdout (captured by `docker logs`)
# is the source of truth; the on-disk file is a convenience. So a log-write
# failure must NEVER crash the loop. (The intentional fail-closed behaviour —
# exit non-zero so Docker restarts us when a *critical PG write* step fails —
# is unchanged; only the log-write path is made non-fatal.)
if [[ -w "$LOG_DIR" ]]; then
  _LOG_FILE_OK=1
else
  _LOG_FILE_OK=0
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') [dbv3-updater] WARNING: log dir $LOG_DIR is not writable — continuing with stdout-only logging (on-disk log file disabled). Fix the host log-dir ownership (uid 1000) to restore file logs." >&2
fi

_log() {
	  local _line="$(date -u '+%Y-%m-%dT%H:%M:%SZ') [dbv3-updater] $*"
	  printf '%s\n' "$_line"
	  if [[ "${_LOG_FILE_OK:-0}" == "1" ]]; then
	    printf '%s\n' "$_line" >> "$LOG_DIR/dbv3_binance_refresh_$(date -u +%Y-%m-%d).log" 2>/dev/null || true
	  fi
}

_stamp_health() {
  date +%s > "${DBV3_DATA_UPDATER_HEALTH_FILE:-/tmp/data_updater_health}"
}

_load_secret_to_env() {
  local secret_name="$1" env_name="$2"
  local secret_file="/run/secrets/${secret_name}"
  if [[ -f "$secret_file" && -s "$secret_file" ]]; then
    export "${env_name}"="$(cat "$secret_file")"
  fi
}

# Optional API keys for market cap snapshots
_load_secret_to_env "cmc_api_key" "CMC_API_KEY"
_load_secret_to_env "cg_api_key"  "CG_API_KEY"

# ── Sleep helpers ───────────────────────────────────────────────────────────

_sleep_until_next_minute() {
  # Sleep until the next occurrence of HH:MM where MM is the supplied minute.
  # If we're past MM in the current hour, the next occurrence is in the next
  # hour. If we're at exactly MM (within 5s) the sleep returns ~0 — caller
  # may end up running back-to-back, which is fine and idempotent.
  #
  # The +1s buffer ensures we wake AFTER the boundary, not 1ms before. Without
  # it, int() truncation can cause a sub-second early wake-up that lands in
  # the previous hour — making `date +%H` return the wrong hour and breaking
  # the per-iteration H gates (e.g. funding gated on H=1 would fire when the
  # iteration was supposed to start at H=2).
  python3 -c "
import datetime as dt, sys
mm = int(sys.argv[1])
now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
target = now.replace(minute=mm, second=0, microsecond=0)
if target <= now:
    target += dt.timedelta(hours=1)
print(int((target - now).total_seconds()) + 1)
" "$1"
}

_run_optional() {
  local name="$1"; shift
  _log "--- OPTIONAL: ${name} ---"
  if python3 "$@"; then
    _log "${name} OK"
    return 0
  fi
  _log "WARN: ${name} failed (optional; continuing)"
  return 0
}

_run_critical() {
  local name="$1"; shift
  _log "--- CRITICAL: ${name} ---"
  if python3 "$@"; then
    _log "${name} OK"
    return 0
  fi
  _log "ERROR: ${name} failed (critical; exiting for restart)"
  exit 1
}

_wait_for_pg_ready() {
  local timeout_s="${DBV3_STARTUP_PG_READY_TIMEOUT_SECONDS:-60}"
  local interval_s="${DBV3_STARTUP_PG_READY_INTERVAL_SECONDS:-2}"
  local start_s
  local deadline_s
  local now_s
  local remaining_s
  local sleep_s
  local attempt=1

  if ! [[ "$timeout_s" =~ ^[0-9]+$ ]]; then
    _log "ERROR: DBV3_STARTUP_PG_READY_TIMEOUT_SECONDS must be a non-negative integer; got '${timeout_s}'."
    return 1
  fi
  if ! [[ "$interval_s" =~ ^[0-9]+$ ]] || [ "$interval_s" -lt 1 ]; then
    _log "WARN: DBV3_STARTUP_PG_READY_INTERVAL_SECONDS must be a positive integer; using 2s instead of '${interval_s}'."
    interval_s=2
  fi

  start_s="$(date +%s)"
  deadline_s=$((start_s + timeout_s))

  while true; do
    now_s="$(date +%s)"
    if [ "$now_s" -ge "$deadline_s" ]; then
      _log "ERROR: canonical PostgreSQL readiness probe failed after ${timeout_s}s (attempts=$((attempt - 1))); exiting for Docker restart."
      return 1
    fi

    remaining_s=$((deadline_s - now_s))
    if timeout --kill-after=1s "${remaining_s}s" python3 scripts/startup_pg_ready_probe.py; then
      _log "Canonical PostgreSQL readiness OK"
      return 0
    fi

    now_s="$(date +%s)"
    if [ "$now_s" -ge "$deadline_s" ]; then
      _log "ERROR: canonical PostgreSQL readiness probe failed after ${timeout_s}s (attempts=${attempt}); exiting for Docker restart."
      return 1
    fi

    _log "WARN: canonical PostgreSQL readiness probe failed (attempt=${attempt}); retrying in ${interval_s}s."
    remaining_s=$((deadline_s - now_s))
    sleep_s="$interval_s"
    if [ "$sleep_s" -gt "$remaining_s" ]; then
      sleep_s="$remaining_s"
    fi
    if [ "$sleep_s" -gt 0 ]; then
      sleep "$sleep_s"
    fi
    attempt=$((attempt + 1))
  done
}

_log "dbv3-updater started (PG canonical, hourly cycle). scripts_dir=/app/scripts"
_log "--- STARTUP: canonical PostgreSQL readiness check ---"
if ! _wait_for_pg_ready; then
  exit 1
fi
_stamp_health

# ── One-shot initial historical backfill (fresh-deployment seeding) ────────
# Self-gating: exits immediately as a no-op on every startup AFTER the first
# successful run (sentinel row in initial_backfill_log says 'completed').
# Only does real work on a brand-new deployment with empty marketdata tables.
# See initial_historical_backfill.py header for full design + tunable env vars.
#
# Wall time on a fresh deployment: ~30-90 minutes. We block the regular
# hourly cron on this because strategies that boot before the seed completes
# would have no historical data for their gates/filters/regime classifiers.
# On every subsequent restart this is a sub-second no-op.
_log "--- STARTUP: initial historical backfill check ---"
if INITIAL_BACKFILL_OPERATOR="data-updater-startup" \
     python3 scripts/initial_historical_backfill.py; then
  _log "initial historical backfill check OK"
else
  _log "WARN: initial historical backfill exited with errors — see above. Regular cron continues; missing data will accumulate gaps until backfill is re-run."
fi
_stamp_health

# ── One-shot startup catch-up for low-cadence fetches ───────────────────────
#
# Bug fixed 2026-07-12: a restart that lands AFTER a low-cadence job's fire
# minute but before the next top-of-hour makes the main loop sleep past that
# job's window, leaving its data stale until the *next* scheduled fire — up to
# 6h for 6h candles, 24h for 1d, 8h for funding. (Observed: a 06:00 UTC restart
# skipped the 06:30 6h fire; 6h marketdata stayed frozen at the 18:00 bar and
# the health monitor fired hourly CRITICAL "PG marketdata stale" Telegram
# alerts until the 12:30 fire.) This one-shot re-fetches the low-cadence
# sources once at startup so a restart never opens a multi-hour marketdata gap.
#
# Alerting vs correctness: only 6h staleness raises the CRITICAL alert (the
# health monitor + staleness poller watch 6h/1h/5m, not 1d/funding). 1d and
# funding are re-fetched here for DATA correctness — strategies read 1d for the
# BTC regime SMA200/ATR rank and funding for carry cost — not because their
# staleness is independently alerted. Keep all three; do not "optimize away"
# the 1d/funding lines thinking only 6h matters.
#
# --catchup on the candle fetches drops fetch_data.py's 10-min post-boundary
# settle grace. Without it, a restart within 10 min of a boundary (exactly the
# 06:00 incident) treats the stale DB as "up to date" and re-opens the very gap
# this block exists to close. Fetching the just-closed bar that early is safe:
# binance_fetcher.fetch_candles still excludes the currently-forming bar.
#
# Only the low-cadence jobs are covered. 1h and 5m candles fire every hour and
# recover on the very next fire, well inside the health monitor's 4h stale
# threshold — so they need no catch-up, and skipping them keeps startup fast
# and avoids extra Binance API load at boot.
#
# Best-effort by design: a transient Binance/API blip at boot must NOT crash
# the updater into a Docker restart loop. Each fetch logs and continues on
# failure; the next scheduled fire (and the 04:30 daily backfill) stay as the
# backstop, so a failed catch-up leaves us no worse off than before this block
# existed. fetch_data.py is idempotent (ON CONFLICT DO NOTHING), so re-fetching
# the recent window when no gap exists is a cheap no-op.
_log "--- STARTUP: low-cadence catch-up (6h / 1d / funding) ---"
# Funding needs no --catchup: cmd_funding's own 7.5h "up to date" grace is
# narrower than the 8h fire cadence, so a skipped funding fire is always past
# grace (>=8h stale) by the next top-of-hour and re-fetches without help.
_run_optional "Startup catch-up: 6h futures candles" scripts/fetch_data.py candles --venue binance -t 6h --all --catchup
_run_optional "Startup catch-up: 1d futures candles" scripts/fetch_data.py candles --venue binance -t 1d --all --days 365 --catchup
_run_optional "Startup catch-up: funding rates"      scripts/fetch_data.py funding --venue binance --all
_stamp_health

# Test seam (behavioural gate only): exit 0 after the startup path (initial-
# backfill check + catch-up) instead of entering the infinite main loop. Gated
# on a MARKER FILE that must be a regular, non-empty file. A stray env value in
# production therefore cannot trigger the early exit (which under
# `restart: unless-stopped` would silently crash-loop the updater and risk a
# Binance -1003 ban). The behavioural test creates the marker in a temp dir; no
# real deployment sets DBV3_STARTUP_CATCHUP_ONLY_MARKER, so the main loop below
# runs normally.
_catchup_only_marker="${DBV3_STARTUP_CATCHUP_ONLY_MARKER:-}"
if [ -n "$_catchup_only_marker" ] && [ -f "$_catchup_only_marker" ] && [ -s "$_catchup_only_marker" ]; then
  _log "Startup catch-up self-test marker present — exiting after catch-up (test mode)."
  exit 0
fi

# ── Main loop — one iteration per hour ──────────────────────────────────────
#
# Each iteration starts by waiting for the top of the next hour, then fires
# all events scheduled for that hour. Events at H:00 / H:05 / H:30 / H:45 are
# gated by hour-of-day; events at H:10 (1h candles) and H:15 (5m candles)
# fire every hour unconditionally — that's the change vs the old script.
#
# Catch-up note: on container restart mid-hour, this loop sleeps until the
# next HH:00 before firing anything. The next HH:10 / HH:15 runs will pull
# all candles since the last successful fetch (within fetch_data.py's --days
# window), so no permanent data gap results. The trade-off is up to ~50 min
# of extra staleness on a startup that lands just after HH:00.

while true; do
  # Sleep to the top of the next hour.
  sleep "$(_sleep_until_next_minute 0)"
  H=$(date -u +%-H)
  H_FMT=$(date -u +%H)

  # ── H:00 — Funding rates (at 00:00, 08:00, 16:00 UTC) ───────────────────
  if [ "$H" -eq 0 ] || [ "$H" -eq 8 ] || [ "$H" -eq 16 ]; then
    _run_critical "Funding rates (${H_FMT}:00)" scripts/fetch_data.py funding --venue binance --all
    _stamp_health
  fi

  # ── H:05 — CMC market caps (only at 00:05) ──────────────────────────────
  if [ "$H" -eq 0 ]; then
    sleep "$(_sleep_until_next_minute 5)"
    _run_optional "CMC market caps" scripts/fetch_daily_mcap.py
    _stamp_health
  fi

  # ── H:10 — 1h futures candles (every hour) ──────────────────────────────
  sleep "$(_sleep_until_next_minute 10)"
  _run_critical "1h futures candles (${H_FMT}:10)" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # ── H:15 — 5m spot candles (every hour) ─────────────────────────────────
  sleep "$(_sleep_until_next_minute 15)"
  _run_critical "5m spot candles (${H_FMT}:15)" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # ── H:30 — 6h futures candles (at 00:30, 06:30, 12:30, 18:30) ──────────
  # Aligns with Binance's 6h candle close boundary cadence; running more often
  # would just re-fetch unchanged data.
  if [ "$H" -eq 0 ] || [ "$H" -eq 6 ] || [ "$H" -eq 12 ] || [ "$H" -eq 18 ]; then
    sleep "$(_sleep_until_next_minute 30)"
    _run_critical "6h futures candles (${H_FMT}:30)" scripts/fetch_data.py candles --venue binance -t 6h --all
    _stamp_health
  fi

  # ── H:30 — CoinGecko market caps (only at 00:30) ────────────────────────
  # If we just ran 6h candles at 00:30 above, the next-minute(30) sleep
  # returns ~0 and CoinGecko fires immediately after.
  if [ "$H" -eq 0 ]; then
    sleep "$(_sleep_until_next_minute 30)"
    _run_optional "CoinGecko market caps" scripts/fetch_daily_mcap_cg.py
    _stamp_health
  fi

  # ── H:45 — 1d futures candles (only at 01:45) ───────────────────────────
  # BTC regime SMA200 + ATR rank reads 1d closes; once daily is enough since
  # daily closes settle at 00:00 UTC and don't move intraday.
  if [ "$H" -eq 1 ]; then
    sleep "$(_sleep_until_next_minute 45)"
    _run_critical "1d futures candles" scripts/fetch_data.py candles --venue binance -t 1d --all --days 365
    _stamp_health
  fi

  # ── H:50 — instruments.listing_date (N-08 Phase 3, only at 02:50 Mon) ───
  # Pulls onboardDate from /fapi/v1/exchangeInfo and upserts the universe
  # registry. Used by shared/universe_discovery.filter_by_rc1 as the
  # canonical age source for both SPOT and FUTURES strategies. Weekly is
  # plenty — onboardDate doesn't change once set; the upsert is idempotent.
  # `date +%u` returns 1..7 (Mon..Sun).
  if [ "$H" -eq 2 ] && [ "$(date -u +%u)" -eq 1 ]; then
    sleep "$(_sleep_until_next_minute 50)"
    _run_optional "instruments.listing_date (Mon 02:50)" scripts/fetch_listing_dates.py
  fi

  # ── H:30 — Daily backfill safety net (only at 04:30) ────────────────────
  # Once-per-24h gap scan + targeted re-fetch. Runs at 04:30 UTC: after the
  # morning rush (funding 00:00, 1h 02:10, 5m 02:15, 1d 02:45, 6h fires),
  # before US trading session warmup. Defends against:
  #   - container restart inside a critical fire window (e.g. 6h candles
  #     missing today's 00:30 fire because container restarted at 01:16)
  #   - transient Binance API blips that returned partial data
  #   - mid-batch crashes that the next regular fire didn't fully recover
  #
  # Strategy: scan + report findings, then re-run every critical fetch as
  # a no-op-when-clean idempotent safety net. fetch_data.py uses ON
  # CONFLICT DO NOTHING so cost is just the API round-trips when no real
  # work needed; ~2-5 minutes total runtime for the full re-fetch.
  if [ "$H" -eq 4 ]; then
    sleep "$(_sleep_until_next_minute 30)"
    _log "--- DAILY BACKFILL: pre-scan + re-fetch all critical marketdata ---"
    # Pre-scan: log gap summary; --report keeps exit 0 so we always proceed.
    python3 scripts/scan_marketdata_gaps.py --report || true
    # Re-fetch all critical sources idempotently. If pre-scan was clean
    # these are pure no-ops (Binance returns the latest candles, every row
    # already exists, ON CONFLICT DO NOTHING skips them).
    _run_critical "Daily backfill: 1h futures candles"  scripts/fetch_data.py candles --venue binance -t 1h --all
    _run_critical "Daily backfill: 5m spot candles"     scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
    _run_critical "Daily backfill: 6h futures candles"  scripts/fetch_data.py candles --venue binance -t 6h --all
    _run_critical "Daily backfill: 1d futures candles"  scripts/fetch_data.py candles --venue binance -t 1d --all --days 365
    _run_critical "Daily backfill: funding rates"       scripts/fetch_data.py funding --venue binance --all
    # Post-scan: confirm gaps closed (or document remaining as known
    # delisted/paused symbols that fetch_data can't fix).
    _log "--- DAILY BACKFILL: post-scan ---"
    python3 scripts/scan_marketdata_gaps.py --report || true
    _stamp_health
  fi

  # Loop iterates: next iteration sleeps to the top of the next hour.
done
