#!/usr/bin/env bash
# emergency-restart.sh — graceful full-stack restart.
#
# Sends SIGTERM to every strategy first (gives them up to GRACE_SEC to flush
# positions and exit cleanly), then docker compose down + up -d --build.
# Use when something has wedged badly enough that a rolling restart isn't
# enough but you don't want to risk corrupted state from `docker kill`.

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'

GRACE_SEC="${EMERGENCY_GRACE_SEC:-30}"

read -rp "$(echo -e ${YEL}Emergency restart will graceful-stop every strategy and recreate the full stack. Type \'restart\' to proceed:${RST} ) " confirm
[[ "$confirm" == "restart" ]] || { echo "aborted"; exit 0; }

# 1. Send graceful stop to strategy containers (label-based discovery)
mapfile -t STRATEGIES < <(docker ps --filter "label=nautilus.monitor=true" --format '{{.Names}}' \
  | grep -E '^nt-v3-' | grep -vE '^nt-v3-(postgres|manager|health-monitor|binance-data-updater|docker-socket-proxy)$' || true)

if [[ ${#STRATEGIES[@]} -gt 0 ]]; then
  echo -e "${BLU}[1/3]${RST} sending SIGTERM to ${#STRATEGIES[@]} strategy container(s) — grace ${GRACE_SEC}s"
  for s in "${STRATEGIES[@]}"; do
    docker stop -t "$GRACE_SEC" "$s" >/dev/null 2>&1 &
  done
  wait
  echo -e "${GRN}[1/3]${RST} strategies stopped"
else
  echo -e "${BLU}[1/3]${RST} no running strategies to stop"
fi

# 2. Stop the platform stack
echo -e "${BLU}[2/3]${RST} bringing platform down..."
# A4.T4 (AUD-038): overlay glob lives in scripts/lib/_overlay_args.sh.
source "$REPO_ROOT/scripts/lib/_overlay_args.sh"
COMPOSE_ARGS=(-f docker-compose.yml)
collect_overlay_args COMPOSE_ARGS
docker compose "${COMPOSE_ARGS[@]}" down 2>&1 | tail -10

# 3. Bring it back up
echo -e "${BLU}[3/3]${RST} bringing platform up..."
exec ./scripts/start.sh
