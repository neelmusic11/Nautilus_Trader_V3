#!/usr/bin/env bash
# install-pgbackrest-timers.sh — copy unit files to /etc/systemd/system,
# daemon-reload, enable timers. Idempotent: re-running is safe.
#
# Run with: sudo bash scripts/install-pgbackrest-timers.sh
#
# Part of WS-1 Stage 3g. The unit files live in postgres/systemd/ as
# git-tracked artifacts. This script copies them into place and enables
# them.

set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "ERROR: this script must run as root (use sudo)" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_SRC="$SCRIPT_DIR/postgres/systemd"
UNIT_DST="/etc/systemd/system"

UNITS=(
    pgbackrest-backup-full.service
    pgbackrest-backup-full.timer
    pgbackrest-backup-diff.service
    pgbackrest-backup-diff.timer
)

echo "==> Copying unit files from $UNIT_SRC to $UNIT_DST"
for unit in "${UNITS[@]}"; do
    if [[ ! -f "$UNIT_SRC/$unit" ]]; then
        echo "ERROR: missing unit file $UNIT_SRC/$unit" >&2
        exit 2
    fi
    install -m 644 -o root -g root "$UNIT_SRC/$unit" "$UNIT_DST/$unit"
    echo "  installed: $UNIT_DST/$unit"
done

echo "==> systemd-analyze verify"
systemd-analyze verify "$UNIT_DST"/pgbackrest-backup-*.service "$UNIT_DST"/pgbackrest-backup-*.timer

echo "==> daemon-reload"
systemctl daemon-reload

echo "==> Enable + start timers"
systemctl enable --now pgbackrest-backup-full.timer pgbackrest-backup-diff.timer

echo "==> list-timers (verify next-run)"
systemctl list-timers pgbackrest-backup-* --all

echo
echo "==> DONE. pgBackRest backup timers installed."
echo "    Next full:  Sundays 03:00 UTC"
echo "    Next diff:  Mon-Sat 03:00 UTC"
echo "    Manual run: sudo systemctl start pgbackrest-backup-{full,diff}.service"
echo "    Logs:       journalctl -u pgbackrest-backup-{full,diff}.service"
