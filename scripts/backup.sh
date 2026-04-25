#!/usr/bin/env bash
# backup.sh — pg_dump V3's nt_trading database to a gzipped file.
#
# Cron-friendly. Example: 0 3 * * * /path/to/scripts/backup.sh >> /tmp/backup.log 2>&1
#
# Output: ./backups/nt_trading_<UTC-iso>.sql.gz
# Retention: keeps the last $NT_V3_BACKUP_RETAIN files (default 7), oldest pruned.
#
# Configurable via .env or env:
#   NT_V3_BACKUP_DIR     (default: ./backups)
#   NT_V3_BACKUP_RETAIN  (default: 7)
#   V3_PG_CONTAINER      (default: nt-v3-postgres)
#   V3_PG_USER           (default: nt_trading_ops)
#   V3_PG_DB             (default: nt_trading)

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
[[ -f .env ]] && set -a && source .env && set +a

BACKUP_DIR="${NT_V3_BACKUP_DIR:-${REPO_ROOT}/backups}"
RETAIN="${NT_V3_BACKUP_RETAIN:-7}"
V3_PG_CONTAINER="${V3_PG_CONTAINER:-nt-v3-postgres}"
V3_PG_USER="${V3_PG_USER:-nt_trading_ops}"
V3_PG_DB="${V3_PG_DB:-nt_trading}"

mkdir -p "$BACKUP_DIR"
TS="$(date -u '+%Y-%m-%dT%H-%M-%SZ')"
OUT="$BACKUP_DIR/nt_trading_${TS}.sql.gz"

echo "[backup] dumping ${V3_PG_DB} from ${V3_PG_CONTAINER} -> ${OUT}"
docker exec -i "$V3_PG_CONTAINER" pg_dump -U "$V3_PG_USER" -d "$V3_PG_DB" --format=plain --no-owner \
  | gzip -9 > "$OUT"

SIZE_MB=$(( $(stat -c '%s' "$OUT") / 1024 / 1024 ))
echo "[backup] wrote ${OUT} (${SIZE_MB} MB)"

# Retention pruning — keep the most-recent $RETAIN files
mapfile -t OLD < <(ls -1t "$BACKUP_DIR"/nt_trading_*.sql.gz 2>/dev/null | tail -n +"$((RETAIN + 1))")
if [[ ${#OLD[@]} -gt 0 ]]; then
  echo "[backup] pruning ${#OLD[@]} old backup(s) (keeping last ${RETAIN}):"
  for f in "${OLD[@]}"; do
    echo "  - $(basename "$f")"
    rm -f "$f"
  done
fi

echo "[backup] done"
