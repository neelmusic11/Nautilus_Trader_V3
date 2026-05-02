#!/usr/bin/env bash
# disk-watch.sh — pgBackRest disk-pressure circuit breaker.
#
# Runs every 30 min via host crontab. If free disk on the data filesystem
# drops below the configured threshold:
#   1. Logs a CRITICAL line
#   2. (Optional) sends Telegram alert via the existing relay
#   3. (Optional) auto-runs `pgbackrest expire` to enforce retention if
#      backups appear to be blocked
#
# Part of WS-1 Stage 3h.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG="$SCRIPT_DIR/logs/backups/disk-watch.log"
mkdir -p "$(dirname "$LOG")"

# Threshold in GB. 10 GB is the documented floor for pgBackRest + pg_dump
# coexistence per docs/WS1_STAGE_2_3_PLAN.md disk-pressure math.
THRESHOLD_GB="${DISK_WATCH_THRESHOLD_GB:-10}"

# Path to monitor — defaults to the filesystem this script lives on (so the
# default is portable: a fresh clone on any operator's host points at the
# right mount automatically).
MOUNT="${DISK_WATCH_MOUNT:-$SCRIPT_DIR}"

_log() {
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') [$1] $2" | tee -a "$LOG"
}

# Free GB on target filesystem. df reports in kB by default; convert.
FREE_KB=$(df -P "$MOUNT" | awk 'NR==2 {print $4}')
FREE_GB=$((FREE_KB / 1024 / 1024))

if [[ "${VERBOSE:-0}" == "1" ]]; then
    _log INFO "free=${FREE_GB}GB threshold=${THRESHOLD_GB}GB mount=$MOUNT"
fi

if (( FREE_GB < THRESHOLD_GB )); then
    _log CRITICAL "Free disk ${FREE_GB}GB below threshold ${THRESHOLD_GB}GB on $MOUNT"

    # Optional: enforce pgBackRest retention to free space if archive grew
    if [[ "${DISK_WATCH_AUTO_EXPIRE:-1}" == "1" ]]; then
        _log INFO "Running pgbackrest expire to enforce retention"
        if docker exec -u postgres nt-v3-postgres pgbackrest --stanza=nt-v3 expire 2>&1 | while IFS= read -r line; do _log expire "$line"; done; then
            FREE_KB=$(df -P "$MOUNT" | awk 'NR==2 {print $4}')
            FREE_GB=$((FREE_KB / 1024 / 1024))
            _log INFO "Post-expire: free=${FREE_GB}GB"
        fi
    fi

    # Optional: Telegram alert via existing nt-v3-telegram-relay container
    if [[ "${DISK_WATCH_TELEGRAM:-0}" == "1" ]]; then
        # If you wire this, post a message to the relay's HTTP endpoint.
        # Left as opt-in stub — user must configure DISK_WATCH_TELEGRAM=1
        # plus relay endpoint + auth before this fires.
        _log WARN "Telegram alert requested but DISK_WATCH_TELEGRAM stub not implemented"
    fi

    exit 1
fi

exit 0
