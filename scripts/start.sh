#!/usr/bin/env bash
# start.sh — bring up the production platform + auto-include strategy overlays.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# Pick up operator port overrides from .env (NT_V3_MANAGER_PORT, …)
[[ -f .env ]] && set -a && source .env && set +a

GRN='\033[0;32m'; YEL='\033[0;33m'; RED='\033[0;31m'; BLU='\033[0;34m'; RST='\033[0m'
log() { echo -e "${BLU}[start]${RST} $*"; }

# ── Preflight (idempotent) ──────────────────────────────────────────────────
log "Running preflight..."
./scripts/preflight.sh || { echo -e "${RED}preflight failed — fix above and retry${RST}"; exit 1; }

# ── Build the shared nautilus-runner image (every strategy uses this) ───────
# Always rebuild — fast on no-change because Docker layer cache hits.
log "Building nt-v3-nautilus-runner image (used by every strategy in strategies.d/)..."
docker build -t nt-v3-nautilus-runner:latest -f runner/Dockerfile runner/

# ── Compose -f arguments: platform + every strategy overlay ─────────────────
COMPOSE_ARGS=(-f docker-compose.yml)
shopt -s nullglob
OVERLAYS=()
for f in strategies.d/*.yml; do
  COMPOSE_ARGS+=(-f "$f")
  OVERLAYS+=("$(basename "$f")")
done
shopt -u nullglob

if [[ ${#OVERLAYS[@]} -gt 0 ]]; then
  log "Strategy overlays: ${OVERLAYS[*]}"
else
  log "No strategy overlays in strategies.d/ — starting platform only."
fi

# ── Build + up ──────────────────────────────────────────────────────────────
log "docker compose ${COMPOSE_ARGS[*]} up -d --build"
docker compose "${COMPOSE_ARGS[@]}" up -d --build

# ── Wait for health ─────────────────────────────────────────────────────────
PORT="${NT_V3_MANAGER_PORT:-8095}"
URL="http://localhost:${PORT}/api/v1/ping"
log "Waiting for manager health at ${URL} (max 60s)"
TIMEOUT=60
START=$(date +%s)
while true; do
  if curl -sSf "$URL" >/dev/null 2>&1; then
    DUR=$(( $(date +%s) - START ))
    echo -e "${GRN}✓ Manager healthy after ${DUR}s${RST}"
    break
  fi
  ELAPSED=$(( $(date +%s) - START ))
  if [[ $ELAPSED -ge $TIMEOUT ]]; then
    echo -e "${RED}✗ Manager did not become healthy within ${TIMEOUT}s${RST}"
    echo "Last 20 lines of manager logs:"
    docker compose "${COMPOSE_ARGS[@]}" logs --tail 20 manager
    exit 1
  fi
  sleep 2
done

# ── Show endpoints ──────────────────────────────────────────────────────────
echo ""
echo -e "${GRN}NT-V3 is up.${RST}"
echo "  Dashboard:  http://localhost:${PORT}"
echo "  Login:      Use the password from secrets/nautilus_ui_password.secret"
echo "  Logs:       make logs    (or: docker compose ${COMPOSE_ARGS[*]} logs -f manager)"
echo "  Status:     make ps"
echo "  Stop:       make down"
