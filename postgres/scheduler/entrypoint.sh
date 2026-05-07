#!/bin/sh
# Prepare the runtime crontab before starting BusyBox crond.
#
# BusyBox crond silently ignores unsafe crontab files. The source schedule is
# bind-mounted from the host as the operator user, so copy it into the cron
# spool with root ownership and restrictive permissions before exec'ing crond.

set -eu

SOURCE="${SCHEDULER_CRONTAB_SOURCE:-/opt/nt-v3/postgres/scheduler/crontab}"
TARGET_DIR="${SCHEDULER_CRONTAB_DIR:-/var/spool/cron/crontabs}"
TARGET="${TARGET_DIR}/root"

if [ ! -s "$SOURCE" ]; then
    echo "ERROR: scheduler crontab source missing or empty: $SOURCE" >&2
    exit 2
fi

mkdir -p "$TARGET_DIR"
cp "$SOURCE" "$TARGET"
chown root:root "$TARGET"
chmod 600 "$TARGET"

# Prevent a stale heartbeat from a previous container filesystem from masking
# a crond startup failure.
rm -f /tmp/crond.alive

exec "$@"
