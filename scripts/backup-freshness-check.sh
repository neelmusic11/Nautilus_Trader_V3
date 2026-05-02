#!/usr/bin/env bash
# backup-freshness-check.sh — daily probe of pgbackrest archive freshness.
#
# WS-1 Stage 3g v2.6 (B6 fix): defense against silent backup-not-firing.
# Runs from the nt-v3-backup-scheduler crontab daily at 04:00 UTC. Probes
# `pgbackrest info --output=json` and alerts via the existing
# nt-v3-telegram-relay if:
#   - last full backup is >14 days old, OR
#   - last diff backup is >2 days old (and there's a non-zero diff retention)
#
# Exits non-zero on threshold breach (caller logs + scheduler-run.sh
# captures the exit code in /opt/nt-v3/logs/backups/backup-freshness.log).
#
# Telegram alerting is opt-in via BACKUP_FRESHNESS_TELEGRAM=1 env (kept
# off by default so first deployments don't spam during initial seeding).

set -euo pipefail

CONTAINER="${CONTAINER:-nt-v3-postgres}"
STANZA="${STANZA:-nt-v3}"
FRESHNESS_FULL_DAYS="${FRESHNESS_FULL_DAYS:-14}"
FRESHNESS_DIFF_DAYS="${FRESHNESS_DIFF_DAYS:-2}"

ts() { date -u +'%Y-%m-%dT%H:%M:%SZ'; }

# Probe pgbackrest info via the dedicated socket-proxy. Save JSON to a tmpfile
# so python can read from a path argument (avoids the heredoc-vs-pipe stdin
# precedence pitfall — see scripts/pgbackrest-diff-with-escalation.sh).
TMP_JSON="$(mktemp)"
trap 'rm -f "$TMP_JSON"' EXIT

if ! docker exec -u postgres "$CONTAINER" pgbackrest --stanza="$STANZA" info --output=json >"$TMP_JSON" 2>/dev/null; then
    echo "$(ts) ERROR: docker exec pgbackrest info failed (proxy down? stanza missing?)" >&2
    exit 2
fi

# Parse json. Emit `FULL_DAYS DIFF_DAYS` (use -1 for "no backup of that type").
read -r FULL_DAYS DIFF_DAYS <<EOF
$(python3 - "$TMP_JSON" <<'PYEOF'
import datetime
import json
import sys

try:
    with open(sys.argv[1]) as f:
        data = json.load(f)
    if not data:
        print(-1, -1)
        sys.exit(0)
    backups = data[0].get("backup", [])
    fulls = [b for b in backups if b.get("type") == "full"]
    diffs = [b for b in backups if b.get("type") == "diff"]
    now = datetime.datetime.now(datetime.timezone.utc)

    def age(b):
        stop_ts = b["timestamp"]["stop"]
        bt = datetime.datetime.fromtimestamp(stop_ts, datetime.timezone.utc)
        return (now - bt).days

    full_days = age(fulls[-1]) if fulls else -1
    diff_days = age(diffs[-1]) if diffs else -1
    print(full_days, diff_days)
except Exception as exc:
    print(-2, -2, file=sys.stderr)  # parse error
    print(-1, -1)  # fall through to "no data" semantics
EOF
)
EOF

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

    # Optional Telegram alert via existing relay
    if [[ "${BACKUP_FRESHNESS_TELEGRAM:-0}" == "1" ]]; then
        # Stub — depends on relay endpoint contract (TBD).
        # When wired, this should curl-POST to the telegram-relay's
        # `/alert` endpoint (or whatever the relay exposes).
        echo "$(ts) [backup-freshness] WARN Telegram alert opt-in but relay endpoint stub not implemented" >&2
    fi

    exit 1
fi

echo "$(ts) [backup-freshness] ok: full=${FULL_DAYS}d diff=${DIFF_DAYS}d (thresholds: full<=${FRESHNESS_FULL_DAYS}d diff<=${FRESHNESS_DIFF_DAYS}d)"
exit 0
