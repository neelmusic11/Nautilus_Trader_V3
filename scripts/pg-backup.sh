#!/usr/bin/env bash
# pg-backup.sh — host-side rolling pg_dump driver.
# Tier-A item A3 in CUTOVER_PORT_LOG.md.
#
# Usage:
#   pg-backup.sh hourly|daily|weekly
#   pg-backup.sh test     # writes to ./backups/test/test.dump (no rotation)
#
# Each tier writes to ./backups/<tier>/ with rolling retention:
#   hourly  → keep 24
#   daily   → keep 7
#   weekly  → keep 4
#
# Backup is invoked via the manager's authenticated /admin/pg/backup
# endpoint (Tier 51-C/c) so it shares the same auth path the operator
# uses interactively. No DB credentials needed in cron.
#
# Lives on the HOST (not inside any container) so it survives a Docker
# daemon crash. Any new deployment installs the same script via
# install-backup-cron.sh.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$SCRIPT_DIR"

TIER="${1:-}"
case "$TIER" in
    hourly)  KEEP=24 ;;
    daily)   KEEP=7  ;;
    weekly)  KEEP=4  ;;
    test)    KEEP=0  ;;
    *)
        echo "Usage: $0 hourly|daily|weekly|test" >&2
        exit 2
        ;;
esac

LOG_DIR="$SCRIPT_DIR/logs/backups"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/pg-backup.log"

_log() { echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') [$TIER] $*" | tee -a "$LOG"; }

# NUI_HOST defaults to localhost for back-compat with host invocations.
# When pg-backup.sh runs INSIDE the nt-v3-backup-scheduler container (v2.6),
# `localhost` resolves to the scheduler itself — set NUI_HOST=nt-v3-manager
# in that compose service so the manager API is reachable on the
# nautilus-net Docker DNS.
NUI_HOST="${NUI_HOST:-localhost}"
NUI_PORT="${NUI_PORT:-8095}"
NUI_PASSWORD_FILE="${NUI_PASSWORD_FILE:-$SCRIPT_DIR/secrets/nautilus_ui_password.secret}"
COOKIES="$(mktemp)"
trap 'rm -f "$COOKIES"' EXIT

if [[ ! -f "$NUI_PASSWORD_FILE" ]]; then
    _log "ERROR: NUI password file missing at $NUI_PASSWORD_FILE"
    exit 1
fi
PASSWORD="$(cat "$NUI_PASSWORD_FILE")"

# 1. Login → cookie file
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" -c "$COOKIES" \
    -X POST -H 'Content-Type: application/json' \
    -d "{\"password\":\"$PASSWORD\"}" \
    "http://${NUI_HOST}:${NUI_PORT}/api/v1/token/login")
if [[ "$HTTP_CODE" != "200" ]]; then
    _log "ERROR: login failed HTTP $HTTP_CODE"
    exit 1
fi

CSRF=$(awk '$6=="nautilus_csrf"{print $7}' "$COOKIES")
if [[ -z "$CSRF" ]]; then
    _log "ERROR: no CSRF cookie after login"
    exit 1
fi

# 2. POST /admin/pg/backup
RESPONSE=$(curl -s -b "$COOKIES" -X POST \
    -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json' -d '{}' \
    "http://${NUI_HOST}:${NUI_PORT}/api/v1/admin/pg/backup")
SOURCE_PATH=$(echo "$RESPONSE" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('path',''))" 2>/dev/null || echo "")
SIZE=$(echo "$RESPONSE" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('size',0))" 2>/dev/null || echo 0)

if [[ -z "$SOURCE_PATH" ]]; then
    _log "ERROR: backup endpoint returned no path. Response: $RESPONSE"
    exit 1
fi

# Manager wrote the dump to /backups/<source_filename> inside the manager
# container. From the host's view, that's $SCRIPT_DIR/backups/<filename>.
SRC_BASENAME=$(basename "$SOURCE_PATH")
HOST_SRC="$SCRIPT_DIR/backups/$SRC_BASENAME"

if [[ ! -f "$HOST_SRC" ]]; then
    _log "ERROR: dump file not found at $HOST_SRC"
    exit 1
fi

# 3. Move to tier subdir with timestamp prefix
TIER_DIR="$SCRIPT_DIR/backups/$TIER"
mkdir -p "$TIER_DIR"
TS_NAME="${TIER}_$(date -u +'%Y%m%d_%H%M%S').dump"
mv "$HOST_SRC" "$TIER_DIR/$TS_NAME"
_log "ok: ${SIZE} bytes → $TIER_DIR/$TS_NAME"

# 3b. Smoke-test dump TOC — catches truncated/corrupt dumps before rotation.
# Note: drop the trailing `-` after `--list`. In pg_restore 16.x, passing
# `-` as a positional arg makes it try to open a file literally named `-`
# (errors with "could not open input file "-": No such file or directory")
# instead of reading from stdin. The shell redirect already wires stdin
# correctly; pg_restore reads from stdin by default when no positional
# arg is given.
PG_CTR=$(docker ps --filter "name=nt-v3-postgres" --format "{{.Names}}" 2>/dev/null | head -1)
if [[ -n "$PG_CTR" ]]; then
    if ! docker exec -i "$PG_CTR" pg_restore --list \
            < "$TIER_DIR/$TS_NAME" > /dev/null 2>&1; then
        _log "ERROR: pg_restore --list failed — dump is corrupt or truncated; aborting rotation"
        rm -f "$TIER_DIR/$TS_NAME"
        exit 1
    fi
    _log "smoke: dump TOC verified via $PG_CTR"
else
    _log "WARN: postgres container not running — dump TOC check skipped"
fi

# 4. Rotate: keep $KEEP newest, delete the rest
if (( KEEP > 0 )); then
    DELETED=0
    while IFS= read -r old; do
        rm -f -- "$old"
        DELETED=$((DELETED + 1))
    done < <(ls -1t "$TIER_DIR"/${TIER}_*.dump 2>/dev/null | tail -n +$((KEEP + 1)))
    if (( DELETED > 0 )); then
        _log "rotation: removed $DELETED old backup(s)"
    fi
fi

# (Removed 2026-05-01) WAL archive housekeeping block deleted as part of
# WS-1 Stage 1c. The block targeted data/postgres-wal/ which was orphaned
# by Stage 1's archive_mode=off (commit a2eceba) and removed by Stage 1b
# (rmdir empty dir). pgBackRest manages its own WAL archive going forward.

exit 0
