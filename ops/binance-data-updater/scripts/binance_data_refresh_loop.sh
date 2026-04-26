#!/usr/bin/env bash
# binance_data_refresh_loop.sh — DBV3 (dev): PG-canonical Binance updater loop.
#
# Non-negotiable: SQLite is NOT authoritative in this stack.
# This loop writes marketdata into PostgreSQL/Timescale only.
#
# W4-001: All data fetching now uses fetch_data.py (direct Binance REST API,
# zero ccxt dependency). Old ccxt scripts removed.
#
# Schedule (UTC):
#   00:05  CMC market caps (optional if no key)
#   00:30  CoinGecko market caps (optional if no key)
#   01:00  Funding rates (Binance)
#   01:10  1h futures candles
#   01:15  5m spot candles
#   01:30  6h futures candles
#   03:10  1h futures candles
#   03:15  5m spot candles
#   06:10  1h futures candles
#   06:15  5m spot candles
#   06:30  6h futures candles
#   09:10  1h futures candles
#   09:15  5m spot candles
#   12:10  1h futures candles
#   12:15  5m spot candles
#   12:30  6h futures candles
#   15:10  1h futures candles
#   15:15  5m spot candles
#   18:10  1h futures candles
#   18:15  5m spot candles
#   18:30  6h futures candles
#   21:10  1h futures candles
#   21:15  5m spot candles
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

_sleep_until_next_utc() {
  # Sleep until HH:MM UTC. If the target time passed within the last GRACE_MIN
  # minutes (default 10), return 0 (run immediately) instead of sleeping 24h.
  # This prevents a slow prior step from cascading skips across all later slots.
  python3 -c "
import datetime as dt, sys
now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
h, m = int(sys.argv[1]), int(sys.argv[2])
grace = int(sys.argv[3]) if len(sys.argv) > 3 else 10
target = now.replace(hour=h, minute=m, second=0, microsecond=0)
if target <= now:
    missed_by = (now - target).total_seconds()
    if missed_by <= grace * 60:
        print(0)  # just missed — run now
    else:
        target += dt.timedelta(days=1)
        print(int((target - now).total_seconds()))
else:
    print(int((target - now).total_seconds()))
" "$1" "$2"
}

_sleep_catchup_or_wait() {
  # First-cycle helper: if scheduled time already passed today, return 0 (run now).
  # Otherwise sleep until it occurs today.
  python3 -c "
import datetime as dt, sys
now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
h, m = int(sys.argv[1]), int(sys.argv[2])
target = now.replace(hour=h, minute=m, second=0, microsecond=0)
if target <= now:
    print(0)
else:
    print(int((target-now).total_seconds()))
" "$1" "$2"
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

_log "dbv3-updater started (PG canonical). scripts_dir=/app/scripts"
_stamp_health

FIRST_CYCLE=true

while true; do
  # 00:05 — CMC market caps (optional)
  if $FIRST_CYCLE; then sleep "$(_sleep_catchup_or_wait 0 5)"; else sleep "$(_sleep_until_next_utc 0 5)"; fi
  _run_optional "CMC market caps" scripts/fetch_daily_mcap.py
  _stamp_health

  # 00:30 — CoinGecko market caps (optional)
  if $FIRST_CYCLE; then sleep "$(_sleep_catchup_or_wait 0 30)"; else sleep "$(_sleep_until_next_utc 0 30)"; fi
  _run_optional "CoinGecko market caps" scripts/fetch_daily_mcap_cg.py
  _stamp_health

  # 01:00 — Funding rates (critical)
  if $FIRST_CYCLE; then sleep "$(_sleep_catchup_or_wait 1 0)"; else sleep "$(_sleep_until_next_utc 1 0)"; fi
  _run_critical "Funding rates" scripts/fetch_data.py funding --venue binance --all
  _stamp_health

  # 01:10 — 1h futures candles (critical)
  if $FIRST_CYCLE; then sleep "$(_sleep_catchup_or_wait 1 10)"; else sleep "$(_sleep_until_next_utc 1 10)"; fi
  _run_critical "1h futures candles" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # 01:15 — 5m spot candles (critical)
  if $FIRST_CYCLE; then sleep "$(_sleep_catchup_or_wait 1 15)"; else sleep "$(_sleep_until_next_utc 1 15)"; fi
  _run_critical "5m spot candles" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # 01:30 — 6h futures candles (critical)
  if $FIRST_CYCLE; then sleep "$(_sleep_catchup_or_wait 1 30)"; else sleep "$(_sleep_until_next_utc 1 30)"; fi
  _run_critical "6h futures candles" scripts/fetch_data.py candles --venue binance -t 6h --all
  _stamp_health

  # 01:45 — 1d futures candles (critical for BTC regime SMA200 + ATR rank).
  # Item 51-D (2026-04-26): added because BTC regime endpoint reads 1d
  # closes for SMA200 and Wilder-14 ATR rank; previously no step in
  # the loop fetched 1d, so the regime classifier was reading 18-day
  # stale data. Once daily is enough — daily closes settle at 00:00
  # UTC and don't move intraday.
  if $FIRST_CYCLE; then sleep "$(_sleep_catchup_or_wait 1 45)"; else sleep "$(_sleep_until_next_utc 1 45)"; fi
  _run_critical "1d futures candles" scripts/fetch_data.py candles --venue binance -t 1d --all --days 365
  _stamp_health

  # Intraday scheduling:
  # If the first cycle runs long (e.g. cold start backfills), some intraday times
  # (03:10, 03:15, ...) may already have passed by the time we reach them.
  # In that case, we must catch up immediately instead of sleeping until tomorrow.
  INTRADAY_CATCHUP=$FIRST_CYCLE
  FIRST_CYCLE=false

  # 03:10 — 1h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 3 10)"; else sleep "$(_sleep_until_next_utc 3 10)"; fi
  _run_critical "1h futures candles (03:10)" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # 03:15 — 5m spot candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 3 15)"; else sleep "$(_sleep_until_next_utc 3 15)"; fi
  _run_critical "5m spot candles (03:15)" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # 06:10 — 1h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 6 10)"; else sleep "$(_sleep_until_next_utc 6 10)"; fi
  _run_critical "1h futures candles (06:10)" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # 06:15 — 5m spot candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 6 15)"; else sleep "$(_sleep_until_next_utc 6 15)"; fi
  _run_critical "5m spot candles (06:15)" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # 06:30 — 6h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 6 30)"; else sleep "$(_sleep_until_next_utc 6 30)"; fi
  _run_critical "6h futures candles (06:30)" scripts/fetch_data.py candles --venue binance -t 6h --all
  _stamp_health

  # 09:10 — 1h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 9 10)"; else sleep "$(_sleep_until_next_utc 9 10)"; fi
  _run_critical "1h futures candles (09:10)" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # 09:15 — 5m spot candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 9 15)"; else sleep "$(_sleep_until_next_utc 9 15)"; fi
  _run_critical "5m spot candles (09:15)" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # 12:10 — 1h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 12 10)"; else sleep "$(_sleep_until_next_utc 12 10)"; fi
  _run_critical "1h futures candles (12:10)" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # 12:15 — 5m spot candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 12 15)"; else sleep "$(_sleep_until_next_utc 12 15)"; fi
  _run_critical "5m spot candles (12:15)" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # 12:30 — 6h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 12 30)"; else sleep "$(_sleep_until_next_utc 12 30)"; fi
  _run_critical "6h futures candles (12:30)" scripts/fetch_data.py candles --venue binance -t 6h --all
  _stamp_health

  # 15:10 — 1h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 15 10)"; else sleep "$(_sleep_until_next_utc 15 10)"; fi
  _run_critical "1h futures candles (15:10)" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # 15:15 — 5m spot candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 15 15)"; else sleep "$(_sleep_until_next_utc 15 15)"; fi
  _run_critical "5m spot candles (15:15)" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # 18:10 — 1h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 18 10)"; else sleep "$(_sleep_until_next_utc 18 10)"; fi
  _run_critical "1h futures candles (18:10)" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # 18:15 — 5m spot candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 18 15)"; else sleep "$(_sleep_until_next_utc 18 15)"; fi
  _run_critical "5m spot candles (18:15)" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # 18:30 — 6h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 18 30)"; else sleep "$(_sleep_until_next_utc 18 30)"; fi
  _run_critical "6h futures candles (18:30)" scripts/fetch_data.py candles --venue binance -t 6h --all
  _stamp_health

  # 21:10 — 1h futures candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 21 10)"; else sleep "$(_sleep_until_next_utc 21 10)"; fi
  _run_critical "1h futures candles (21:10)" scripts/fetch_data.py candles --venue binance -t 1h --all
  _stamp_health

  # 21:15 — 5m spot candles
  if $INTRADAY_CATCHUP; then sleep "$(_sleep_catchup_or_wait 21 15)"; else sleep "$(_sleep_until_next_utc 21 15)"; fi
  _run_critical "5m spot candles (21:15)" scripts/fetch_data.py candles --venue binance -t 5m --type spot --all --days 30
  _stamp_health

  # Loop continues; next day begins at 00:05.
done
