#!/bin/sh
# scheduler-run.sh — shared job wrapper for nt-v3-backup-scheduler crontab.
#
# Usage from a crontab line:
#   /opt/scheduler-run.sh JOB_NAME COMMAND ARGS...
#
# Responsibilities:
#   1. Drop privilege to UID 1000:1000 IMMEDIATELY (before any write to
#      bind-mounted host paths) so that log files and any output the job
#      creates end up operator-owned, not root-owned.
#   2. Non-blocking flock so concurrent fires (overrun, fast-tick) exit
#      immediately rather than collide on shared resources (e.g. pgbackrest
#      stanza lock, pg-backup.sh's manager-API session).
#   3. Per-job structured log redirect to /opt/nt-v3/logs/backups/<JOB>.log
#      (logrotate handles rotation weekly).
#
# Tiny by design — busybox /bin/sh, only depends on `flock` (util-linux)
# and `su-exec` (alpine package), both in the scheduler image.

set -eu

if [ "$#" -lt 2 ]; then
    echo "usage: scheduler-run.sh JOB_NAME COMMAND [ARGS...]" >&2
    exit 2
fi

# Drop privilege FIRST. Everything below runs as UID 1000:1000 — file
# creation, log appends, lock files, and the actual job invocation.
# `_` is the conventional shell-arg-zero placeholder; positional args
# JOB_NAME and the original command tokens follow.
exec su-exec 1000:1000 /bin/sh -c '
set -eu
JOB="$1"; shift

LOG="/opt/nt-v3/logs/backups/${JOB}.log"
LOCK="/tmp/nt-v3-${JOB}.lock"

ts() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }

mkdir -p "$(dirname "$LOG")"
echo "[$(ts)] [scheduler-run/$JOB] start" >> "$LOG"

# util-linux flock: --conflict-exit-code=N sets the exit when the lock is
# already held under -n. We use 99 so we can distinguish lock-conflict from
# the underlying COMMAND exit codes (most scripts naturally use 1 for
# generic failure; with default flock behaviour the two would be ambiguous).
LOCK_HELD_RC=99
rc=0
flock -n --conflict-exit-code $LOCK_HELD_RC "$LOCK" "$@" >> "$LOG" 2>&1 || rc=$?

if [ "$rc" -eq 0 ]; then
    echo "[$(ts)] [scheduler-run/$JOB] ok" >> "$LOG"
elif [ "$rc" -eq "$LOCK_HELD_RC" ]; then
    echo "[$(ts)] [scheduler-run/$JOB] LOCK_HELD (skip)" >> "$LOG"
    rc=0
else
    echo "[$(ts)] [scheduler-run/$JOB] FAILED rc=$rc" >> "$LOG"
fi

exit $rc
' _ "$@"
