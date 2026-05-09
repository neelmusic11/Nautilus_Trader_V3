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
#   01:00  Funding rates          (Binance)
#   01:45  1d futures candles     (BTC regime SMA200 + ATR rank)
#   00:30 / 06:30 / 12:30 / 18:30  6h futures candles
#
# Health: writes /tmp/data_updater_health at startup + after every step.
# Fail-closed: if a critical PG write step fails, the process exits non-zero so
#              Docker restarts it (self-healing).

set -euo pipefail

LOG_DIR="/app/logs"
mkdir -p "$LOG_DIR"

_log() {
	  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') [dbv3-updater] $*" \
	    | tee -a "$LOG_DIR/dbv3_binance_refresh_$(date -u +%Y-%m-%d).log"
}

_stamp_health() {
  date +%s > /tmp/data_updater_health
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

_log "dbv3-updater started (PG canonical, hourly cycle). scripts_dir=/app/scripts"
_stamp_health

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

  # ── H:00 — Funding rates (only at 01:00) ────────────────────────────────
  if [ "$H" -eq 1 ]; then
    _run_critical "Funding rates" scripts/fetch_data.py funding --venue binance --all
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

  # Loop iterates: next iteration sleeps to the top of the next hour.
done
