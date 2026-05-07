#!/usr/bin/env bash
# validate-scheduler-crontab.sh — pre-commit lint for the scheduler crontab.
#
# WS-1 Stage 3g v2.6 (B9 fix): defense against single-point fragility.
# busybox crond's parsing is lenient for typos but a missing newline at
# EOF or a malformed schedule field can disable ALL schedules in the
# file. This validator runs the actual busybox crond against the on-disk
# crontab in a disposable alpine container and reports parse errors.
#
# Intended as a pre-commit hook OR a manual sanity check after editing
# postgres/scheduler/crontab. Does NOT run jobs — only parses the file.
#
# Usage:
#   bash scripts/validate-scheduler-crontab.sh
#   echo $?    # 0 = OK, non-zero = parse errors

set -euo pipefail

CRONTAB="${CRONTAB:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/postgres/scheduler/crontab}"

if [[ ! -f "$CRONTAB" ]]; then
    echo "ERROR: crontab not found at $CRONTAB" >&2
    exit 2
fi

# Run BusyBox crond in debug mode against a runtime-shaped crontab; capture
# output; kill it after a bounded wait. This intentionally mimics the
# scheduler entrypoint: the host-mounted source is copied into BusyBox's spool
# as root:root 0600. A direct bind-mount to /etc/crontabs/root can parse but be
# silently ignored at runtime when the host file is operator-owned/group-
# writable.
#
# To avoid running real backup commands in the disposable container, preserve
# each schedule's first five fields but replace the command with ":". Add one
# validator heartbeat line and prove crond executes at least one job.
#
# Parse-time errors appear as "process error" / "bad" / "cannot parse" in the
# debug output — grep for them.
OUTPUT=$(docker run --rm \
    --entrypoint /bin/sh \
    -v "$CRONTAB:/mnt/scheduler-crontab:ro" \
    alpine:3.20 \
    -c 'set -eu
        mkdir -p /var/spool/cron/crontabs
        awk '"'"'
            /^[[:space:]]*($|#)/ { print; next }
            /^[A-Za-z_][A-Za-z0-9_]*=/ { print; next }
            { print $1, $2, $3, $4, $5, ":" }
        '"'"' /mnt/scheduler-crontab > /var/spool/cron/crontabs/root
        printf "* * * * * touch /tmp/scheduler-crontab-validator.alive\n" >> /var/spool/cron/crontabs/root
        chown root:root /var/spool/cron/crontabs/root
        chmod 600 /var/spool/cron/crontabs/root
        crond -f -l 0 -L /tmp/crond.log &
        pid=$!
        rc=42
        for _ in $(seq 1 75); do
            if [ -e /tmp/scheduler-crontab-validator.alive ]; then
                rc=0
                break
            fi
            sleep 1
        done
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
        cat /tmp/crond.log 2>/dev/null || true
        exit "$rc"
       ' 2>&1 || true)

# busybox crond's parse-error vocabulary
ERRORS=$(echo "$OUTPUT" | grep -iE 'process error|bad cmd|invalid|cannot parse|failed to parse|parsing failed' || true)
if [[ -n "$ERRORS" ]]; then
    echo "ERROR: crontab parse errors detected:" >&2
    echo "$ERRORS" >&2
    exit 1
fi

if ! echo "$OUTPUT" | grep -q 'scheduler-crontab-validator.alive'; then
    echo "ERROR: crond did not execute the validator heartbeat from the runtime crontab" >&2
    echo "$OUTPUT" >&2
    exit 1
fi

# Sanity: file should be non-empty and contain at least one schedule line
SCHEDULE_LINES=$(grep -cE '^[0-9*/,-]+[[:space:]]+[0-9*/,-]+[[:space:]]+' "$CRONTAB" || true)
if [[ "$SCHEDULE_LINES" -lt 1 ]]; then
    echo "ERROR: $CRONTAB has zero schedule lines (only comments/blanks)" >&2
    exit 1
fi

# busybox crond startup banner = at least the parser ran without aborting.
if ! echo "$OUTPUT" | grep -qE 'crond.*started'; then
    echo "ERROR: crond did not start successfully against $CRONTAB" >&2
    echo "$OUTPUT" >&2
    exit 1
fi

echo "OK: crontab parsed and executed heartbeat; $SCHEDULE_LINES schedule lines"
exit 0
