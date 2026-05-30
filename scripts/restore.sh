#!/usr/bin/env bash
# restore.sh — interactively restore V3's nt_trading from a backup file.
#
# DANGER: this overwrites the current database. Strategy containers and
# manager are stopped first, then PG schema is dropped + recreated, then
# the backup is loaded. Health-monitor + data-updater + proxy are paused
# during the restore.
#
# Usage:
#   ./scripts/restore.sh                   # picks the latest backup interactively
#   ./scripts/restore.sh path/to/file.sql.gz
#
# Required env (or .env):
#   V3_PG_CONTAINER, V3_PG_USER, V3_PG_DB (defaults match the platform)

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
[[ -f .env ]] && set -a && source .env && set +a

V3_PG_CONTAINER="${V3_PG_CONTAINER:-nt-v3-postgres}"
V3_PG_USER="${V3_PG_USER:-nt_trading_ops}"
V3_PG_DB="${V3_PG_DB:-nt_trading}"
BACKUP_DIR="${NT_V3_BACKUP_DIR:-${REPO_ROOT}/backups}"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'

if [[ $# -ge 1 ]]; then
  BACKUP_FILE="$1"
else
  BACKUP_FILE="$(ls -1t "$BACKUP_DIR"/nt_trading_*.sql.gz 2>/dev/null | head -n1 || true)"
  if [[ -z "$BACKUP_FILE" ]]; then
    echo -e "${RED}No backups found in $BACKUP_DIR. Pass a file path explicitly.${RST}" >&2
    exit 1
  fi
  echo -e "${BLU}Latest backup:${RST} $BACKUP_FILE"
fi

[[ -f "$BACKUP_FILE" ]] || { echo -e "${RED}Backup not found: $BACKUP_FILE${RST}" >&2; exit 1; }
[[ "$BACKUP_FILE" == *.sql.gz ]] || { echo -e "${RED}Expected .sql.gz file${RST}" >&2; exit 1; }

echo ""
echo -e "${YEL}WARNING: This will OVERWRITE the current $V3_PG_DB database.${RST}"
echo "Backup file: $BACKUP_FILE"
echo "Backup size: $(du -h "$BACKUP_FILE" | cut -f1)"
echo ""
read -rp "Type 'restore' to proceed: " confirm
[[ "$confirm" == "restore" ]] || { echo "aborted"; exit 0; }

# Stop everything that writes to PG
echo -e "${BLU}[restore]${RST} stopping strategy + monitoring containers..."
# A4.T4 (AUD-038): overlay glob lives in scripts/lib/_overlay_args.sh.
source "$REPO_ROOT/scripts/lib/_overlay_args.sh"
COMPOSE_ARGS=(-f docker-compose.yml)
collect_overlay_args COMPOSE_ARGS
docker compose "${COMPOSE_ARGS[@]}" stop manager health-monitor binance-data-updater 2>/dev/null || true
# Stop every strategy container that's running
mapfile -t RUNNING_STRAT < <(docker ps --filter "label=nautilus.monitor=true" --format '{{.Names}}')
[[ ${#RUNNING_STRAT[@]} -gt 0 ]] && docker stop "${RUNNING_STRAT[@]}" >/dev/null 2>&1 || true

# Pre-overwrite snapshot — written to backups/pre-restore/ so a botched
# restore can be reversed. We do NOT skip this: if the heredoc DROP
# succeeds but the gunzip|psql load fails halfway, the operator's only
# fallback is this snapshot.
PRE_DUMP_DIR="${BACKUP_DIR}/pre-restore"
mkdir -p "$PRE_DUMP_DIR"
PRE_DUMP_FILE="${PRE_DUMP_DIR}/pre-restore_$(date -u +%Y%m%d_%H%M%S).sql.gz"
echo -e "${BLU}[restore]${RST} taking pre-overwrite snapshot to ${PRE_DUMP_FILE}..."
if docker exec -i "$V3_PG_CONTAINER" pg_dump -U "$V3_PG_USER" -d "$V3_PG_DB" 2>/dev/null \
    | gzip -6 > "$PRE_DUMP_FILE"; then
  PRE_DUMP_SIZE=$(du -h "$PRE_DUMP_FILE" | cut -f1)
  echo -e "${GRN}[restore]${RST} pre-overwrite snapshot saved (${PRE_DUMP_SIZE})"
else
  rm -f "$PRE_DUMP_FILE"
  echo -e "${YEL}[restore]${RST} pre-overwrite snapshot failed (current DB may be empty/unreachable). Continue anyway?"
  read -rp "Type 'yes' to proceed without snapshot: " confirm_no_snap
  [[ "$confirm_no_snap" == "yes" ]] || { echo "aborted"; exit 0; }
fi

echo -e "${BLU}[restore]${RST} dropping + recreating $V3_PG_DB schema..."
docker exec -i "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d postgres <<SQL
DROP DATABASE IF EXISTS ${V3_PG_DB};
CREATE DATABASE ${V3_PG_DB} OWNER ${V3_PG_USER};
SQL

echo -e "${BLU}[restore]${RST} loading backup..."
if ! gunzip -c "$BACKUP_FILE" | docker exec -i "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d "$V3_PG_DB" -v ON_ERROR_STOP=1 >/dev/null; then
  echo -e "${RED}[restore]${RST} load failed. To recover from the pre-overwrite snapshot:"
  echo "  ./scripts/restore.sh ${PRE_DUMP_FILE}"
  exit 1
fi
echo -e "${GRN}[restore]${RST} backup loaded"

echo -e "${BLU}[restore]${RST} bringing services back up..."
docker compose "${COMPOSE_ARGS[@]}" up -d 2>&1 | tail -5

echo ""
echo -e "${GRN}Restore complete.${RST}"
echo "Verify with: docker compose ps  +  curl http://localhost:\${NT_V3_MANAGER_PORT}/api/v1/health"
