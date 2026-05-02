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

# Run busybox crond in debug mode against the crontab; capture output;
# kill it after a few seconds (it would otherwise daemonize and idle).
# Parse-time errors appear as "process error" / "bad" / "cannot parse" in
# the debug output — grep for them.
OUTPUT=$(docker run --rm \
    --entrypoint /bin/sh \
    -v "$CRONTAB:/etc/crontabs/root:ro" \
    alpine:3.20 \
    -c 'crond -d 8 -f -L /dev/stdout 2>&1 &
        sleep 2
        kill %1 2>/dev/null || true
        wait
       ' 2>&1 || true)

# busybox crond's parse-error vocabulary
ERRORS=$(echo "$OUTPUT" | grep -iE 'process error|bad cmd|invalid|cannot parse|failed to parse|parsing failed' || true)
if [[ -n "$ERRORS" ]]; then
    echo "ERROR: crontab parse errors detected:" >&2
    echo "$ERRORS" >&2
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

echo "OK: crontab parsed without errors; $SCHEDULE_LINES schedule lines"
exit 0
