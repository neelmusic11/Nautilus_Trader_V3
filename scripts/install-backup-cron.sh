#!/usr/bin/env bash
# install-backup-cron.sh — register pg-backup.sh in the host crontab.
# Tier-A item A3 in CUTOVER_PORT_LOG.md.
#
# Idempotent: re-running won't duplicate entries.
# Resolves its own location so the same script works on any deploy host.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_SCRIPT="$SCRIPT_DIR/scripts/pg-backup.sh"
LOG_DIR="$SCRIPT_DIR/logs/backups"
mkdir -p "$LOG_DIR"

if [[ ! -x "$BACKUP_SCRIPT" ]]; then
    chmod +x "$BACKUP_SCRIPT"
fi

TAG="# nt-v3-pg-backup"

NEW_LINES="$(cat <<EOF
${TAG}
0 * * * *   bash $BACKUP_SCRIPT hourly  >> $LOG_DIR/cron.log 2>&1   $TAG
30 0 * * *  bash $BACKUP_SCRIPT daily   >> $LOG_DIR/cron.log 2>&1   $TAG
0 2 * * 0   bash $BACKUP_SCRIPT weekly  >> $LOG_DIR/cron.log 2>&1   $TAG
EOF
)"

CURRENT="$(crontab -l 2>/dev/null || true)"
CLEAN="$(echo "$CURRENT" | grep -v "$TAG" || true)"

{
    [[ -n "$CLEAN" ]] && echo "$CLEAN"
    echo "$NEW_LINES"
} | crontab -

echo "✓ Installed cron entries:"
crontab -l | grep "$TAG" | head -10
echo ""
echo "Logs at: $LOG_DIR/{pg-backup.log, cron.log}"
echo ""
echo "Smoke test the script now:"
echo "  bash $BACKUP_SCRIPT hourly"
