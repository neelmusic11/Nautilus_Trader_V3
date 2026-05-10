#!/usr/bin/env bash
# backup-freshness-check.sh — daily probe of pgbackrest archive freshness.
#
# WS-1 Stage 3g v2.6 (B6 fix): defense against silent backup-not-firing.
# Runs from the nt-v3-backup-scheduler crontab daily at 04:00 UTC. Probes
# `pgbackrest info --output=json` and alerts via the existing
# nt-v3-telegram-relay if last full > FRESHNESS_FULL_DAYS days (default 14)
# or last diff > FRESHNESS_DIFF_DAYS days (default 2).
#
# Telegram alerting is opt-in via BACKUP_FRESHNESS_TELEGRAM=1 env (off by
# default so first deployments don't spam during initial seeding).

set -euo pipefail

CONTAINER="${CONTAINER:-nt-v3-postgres}"
STANZA="${STANZA:-nt-v3}"
FRESHNESS_FULL_DAYS="${FRESHNESS_FULL_DAYS:-14}"
FRESHNESS_DIFF_DAYS="${FRESHNESS_DIFF_DAYS:-2}"
TELEGRAM_RELAY="${TELEGRAM_RELAY:-http://nt-v3-telegram-relay:8101/alert}"

ts() { date -u +'%Y-%m-%dT%H:%M:%SZ'; }

telegram_alert() {
    local msg="$1"
    if command -v jq >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then
        curl -fsS --max-time 5 -X POST "$TELEGRAM_RELAY" \
            -H 'Content-Type: application/json' \
            -d "$(jq -nc --arg m "[backup-freshness] $msg" '{message:$m}')" \
            >/dev/null 2>&1 || echo "$(ts) WARN: Telegram alert failed (relay down?)" >&2
    fi
}

# Probe pgbackrest info via the dedicated socket-proxy. Save JSON to a tmpfile
# so python can read from a path argument (avoids the heredoc-vs-pipe stdin
# precedence pitfall — see scripts/pgbackrest-diff-with-escalation.sh).
TMP_JSON="$(mktemp)"
trap 'rm -f "$TMP_JSON"' EXIT

if ! docker exec -u postgres "$CONTAINER" pgbackrest --stanza="$STANZA" info --output=json >"$TMP_JSON" 2>/dev/null; then
    echo "$(ts) ERROR: docker exec pgbackrest info failed (proxy down? stanza missing?)" >&2
    exit 2
fi

# Parse JSON via standalone python heredoc (single heredoc, no nesting).
# Python prints a single line "FULL_DAYS DIFF_DAYS"; -1 = no backup of that
# type, -2 = parse error (treated as missing in the freshness check below).
AGES="$(python3 - "$TMP_JSON" <<'PYEOF'
import datetime
import json
import sys

try:
    with open(sys.argv[1]) as f:
        data = json.load(f)
    if not data:
        print("-1 -1")
        sys.exit(0)
    backups = data[0].get("backup", [])
    fulls = [b for b in backups if b.get("type") == "full"]
    diffs = [b for b in backups if b.get("type") == "diff"]
    now = datetime.datetime.now(datetime.timezone.utc)

    def age_days(b):
        stop_ts = b["timestamp"]["stop"]
        bt = datetime.datetime.fromtimestamp(stop_ts, datetime.timezone.utc)
        return (now - bt).days

    full_days = age_days(fulls[-1]) if fulls else -1
    diff_days = age_days(diffs[-1]) if diffs else -1
    print(f"{full_days} {diff_days}")
except Exception:
    # Parse failure: emit -2 sentinels and let the freshness check trip.
    print("-2 -2")
PYEOF
)"

read -r FULL_DAYS DIFF_DAYS <<<"$AGES"

# Coerce missing/parse-error sentinels into "very stale" so they trip alerts.
if ! [[ "$FULL_DAYS" =~ ^-?[0-9]+$ ]]; then FULL_DAYS=999; fi
if ! [[ "$DIFF_DAYS" =~ ^-?[0-9]+$ ]]; then DIFF_DAYS=999; fi

ALERT=""
if [[ "$FULL_DAYS" -lt 0 ]]; then
    ALERT="${ALERT}NO FULL BACKUP RECORDED. "
elif (( FULL_DAYS > FRESHNESS_FULL_DAYS )); then
    ALERT="${ALERT}LAST FULL is ${FULL_DAYS} days old (threshold ${FRESHNESS_FULL_DAYS}). "
fi

# Diff staleness only matters if a full exists (diffs always rebase on a full).
# If no diffs at all and full is recent, that's fine (Sunday-only window).
if [[ "$FULL_DAYS" -ge 0 && "$DIFF_DAYS" -ge 0 ]] && (( DIFF_DAYS > FRESHNESS_DIFF_DAYS )); then
    ALERT="${ALERT}LAST DIFF is ${DIFF_DAYS} days old (threshold ${FRESHNESS_DIFF_DAYS}). "
fi

if [[ -n "$ALERT" ]]; then
    MSG="$(ts) [backup-freshness] ALERT: ${ALERT}stanza=${STANZA}"
    echo "$MSG" >&2

    # Telegram alert via nt-v3-telegram-relay (opt-in: BACKUP_FRESHNESS_TELEGRAM=1)
    if [[ "${BACKUP_FRESHNESS_TELEGRAM:-0}" == "1" ]]; then
        telegram_alert "${ALERT}stanza=${STANZA}"
    fi

    exit 1
fi

echo "$(ts) [backup-freshness] ok: full=${FULL_DAYS}d diff=${DIFF_DAYS}d (thresholds: full<=${FRESHNESS_FULL_DAYS}d diff<=${FRESHNESS_DIFF_DAYS}d)"
exit 0
