#!/usr/bin/env bash
# decommission-v2.sh — final V2 stop + archive after cutover.
#
# Run only AFTER ./scripts/cutover-from-v2.sh passes. This:
#   1. Confirms with the operator (DESTRUCTIVE)
#   2. Takes a final V2 PG dump (stored in ./backups/v2-final/)
#   3. Stops every V2 container (graceful)
#   4. Optionally removes V2 containers + images (with --remove)
#   5. Records decommission timestamp in V3 PG audit_log
#
# V2 volumes / data dirs are never touched — manual rm is the operator's
# call once they've confirmed the V3 is stable for a comfortable window.

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
[[ -f .env ]] && set -a && source .env && set +a

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log()  { echo -e "${BLU}[decom]${RST} $*"; }
ok()   { echo -e "${GRN}[ ok ]${RST} $*"; }
warn() { echo -e "${YEL}[warn]${RST} $*"; }
die()  { echo -e "${RED}[FAIL]${RST} $*" >&2; exit 1; }

REMOVE_CONTAINERS=0
REMOVE_IMAGES=0
for arg in "$@"; do
  case "$arg" in
    --remove)        REMOVE_CONTAINERS=1 ;;
    --remove-images) REMOVE_CONTAINERS=1; REMOVE_IMAGES=1 ;;
    -h|--help)
      sed -n '1,/^set -/p' "$0" | sed 's/^# \?//' | head -n -1
      exit 0
      ;;
    *) die "unknown arg: $arg" ;;
  esac
done

V2_PG_CONTAINER="${V2_PG_CONTAINER:-nautilus-postgres}"
V2_PG_USER="${V2_PG_USER:-nautilus_user}"
V2_PG_DB="${V2_PG_DB:-nautilus}"
V2_FINAL_DIR="${REPO_ROOT}/backups/v2-final"

echo ""
echo -e "${YEL}V2 DECOMMISSION${RST}"
echo "  Final dump dir: $V2_FINAL_DIR"
echo "  Remove containers: $([[ $REMOVE_CONTAINERS -eq 1 ]] && echo yes || echo no)"
echo "  Remove images:     $([[ $REMOVE_IMAGES -eq 1 ]] && echo yes || echo no)"
echo ""
echo "Run ./scripts/cutover-from-v2.sh first if you haven't."
echo ""
read -rp "Type 'decommission' to proceed: " confirm
[[ "$confirm" == "decommission" ]] || { echo "aborted"; exit 0; }

# 1. Final V2 PG dump
if docker inspect "$V2_PG_CONTAINER" >/dev/null 2>&1; then
  mkdir -p "$V2_FINAL_DIR"
  TS="$(date -u '+%Y-%m-%dT%H-%M-%SZ')"
  OUT="$V2_FINAL_DIR/v2-final-${TS}.sql.gz"
  V2_PASS=$(docker exec "$V2_PG_CONTAINER" cat /run/secrets/pg_password 2>/dev/null || echo "")
  if [[ -n "$V2_PASS" ]]; then
    log "Final V2 dump → $OUT"
    docker exec -i -e PGPASSWORD="$V2_PASS" "$V2_PG_CONTAINER" \
      pg_dump -U "$V2_PG_USER" -d "$V2_PG_DB" --format=plain --no-owner \
      | gzip -9 > "$OUT"
    ok "Final V2 dump saved ($(du -h "$OUT" | cut -f1))"
  else
    warn "V2 password not readable; skipping final dump (manual pg_dump recommended)"
  fi
else
  warn "V2 postgres not running; skipping final dump"
fi

# 2. Identify V2 containers (by V2 prefix / known names)
V2_CONTAINERS=()
for c in $(docker ps -a --format '{{.Names}}'); do
  case "$c" in
    nautilus-postgres|nautilus-redis|nautilus-manager|nautilus-manager-dev|\
    telegram-relay|health-monitor|at-binance-data-updater|docker-socket-proxy|\
    *-binance-demo)
      [[ "$c" == nt-v3-* ]] && continue   # never touch V3 containers
      V2_CONTAINERS+=("$c")
      ;;
  esac
done

if [[ ${#V2_CONTAINERS[@]} -eq 0 ]]; then
  ok "No V2 containers to stop"
else
  log "Stopping ${#V2_CONTAINERS[@]} V2 container(s) (graceful, 30s timeout each)..."
  for c in "${V2_CONTAINERS[@]}"; do
    docker stop -t 30 "$c" >/dev/null 2>&1 && ok "stopped $c" || warn "stop $c failed"
  done

  if [[ $REMOVE_CONTAINERS -eq 1 ]]; then
    log "Removing ${#V2_CONTAINERS[@]} V2 container(s)..."
    for c in "${V2_CONTAINERS[@]}"; do
      docker rm "$c" >/dev/null 2>&1 && ok "removed $c" || warn "rm $c failed"
    done
  fi
fi

# 3. Optionally remove V2 images
if [[ $REMOVE_IMAGES -eq 1 ]]; then
  log "Removing V2-specific images..."
  V2_IMAGES=(
    nautilus_ui-manager
    telegram-relay:latest
    health-monitor:latest
    at-binance-data-updater:latest
    nautilus-runner:latest
  )
  for img in "${V2_IMAGES[@]}"; do
    docker rmi "$img" >/dev/null 2>&1 && ok "removed image $img" || warn "image $img not present"
  done
fi

# 4. Audit-log the decommission in V3 PG (best-effort)
V3_PG_CONTAINER="${V3_PG_CONTAINER:-nt-v3-postgres}"
V3_PG_USER="${V3_PG_USER:-nt_trading_ops}"
V3_PG_DB="${V3_PG_DB:-nt_trading}"
docker exec -i "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d "$V3_PG_DB" -v ON_ERROR_STOP=1 <<EOSQL >/dev/null 2>&1 || true
INSERT INTO audit_log (ts, event_type, payload)
VALUES (NOW(), 'v2_decommissioned', jsonb_build_object(
  'final_dump', '$([[ -n "${OUT:-}" ]] && echo "$OUT" || echo "")',
  'containers_stopped', ${#V2_CONTAINERS[@]},
  'containers_removed', $REMOVE_CONTAINERS,
  'images_removed',     $REMOVE_IMAGES
));
EOSQL

echo ""
ok "V2 decommissioned at $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo ""
echo "Volumes left untouched (operator's call):"
echo "  docker volume ls | grep -E 'nautilus|v2'"
