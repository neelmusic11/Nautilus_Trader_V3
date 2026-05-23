#!/usr/bin/env bash
# emergency-restart.sh — full-stack restart with two modes.
#
# DEFAULT (sequential): graceful-stop each strategy SEQUENTIALLY with a gap
#   between containers, then docker compose down + up -d --build. Avoids
#   saturating the Binance REST API IP rate-limit (6000 req/min, fleet-
#   shared) during the post-up startup mass-position-status reconciliation
#   burst — the failure mode observed during the 2026-05-23 Phase 2.5
#   rollout that left S8 in a "RUNNING but disconnected" state for ~10
#   minutes. The runner image's wait-fleet-slot ENTRYPOINT also throttles
#   parallel boot via a Redis SETNX lock, so this script is the manual
#   operator entry point and the lock is the automatic safety net.
#
# --parallel mode: legacy behavior (parallel `docker stop &` + `wait`).
#   Use ONLY for true emergencies where you're knowingly going to eat the
#   rate-limit cost (e.g., total fleet wedge that needs immediate full
#   teardown). Otherwise prefer the default sequential mode.
#
# USAGE:
#   ./scripts/emergency-restart.sh            # sequential (recommended)
#   ./scripts/emergency-restart.sh --parallel # legacy parallel mode
#
# ENV:
#   EMERGENCY_GRACE_SEC          per-strategy graceful-stop timeout (default 30)
#   EMERGENCY_STOP_GAP_SECS      gap between sequential stops (default 30)

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'

GRACE_SEC="${EMERGENCY_GRACE_SEC:-30}"
STOP_GAP="${EMERGENCY_STOP_GAP_SECS:-30}"
PARALLEL=0

for arg in "$@"; do
  case "$arg" in
    --parallel) PARALLEL=1 ;;
    -h|--help)
      sed -n '2,30p' "$0"
      exit 0
      ;;
  esac
done

if [[ "$PARALLEL" -eq 1 ]]; then
  read -rp "$(echo -e ${RED}--parallel will eat the Binance rate-limit cost on next boot. Type \'restart-parallel\' to proceed:${RST} ) " confirm
  [[ "$confirm" == "restart-parallel" ]] || { echo "aborted"; exit 0; }
else
  read -rp "$(echo -e ${YEL}Emergency restart will sequentially graceful-stop every strategy then recreate the full stack. Type \'restart\' to proceed:${RST} ) " confirm
  [[ "$confirm" == "restart" ]] || { echo "aborted"; exit 0; }
fi

# 1. Stop strategy containers (label-based discovery)
mapfile -t STRATEGIES < <(docker ps --filter "label=nautilus.monitor=true" --format '{{.Names}}' \
  | grep -E '^nt-v3-' \
  | grep -vE '^nt-v3-(postgres|manager|health-monitor|binance-data-updater|docker-socket-proxy|redis|cdc-translator|backup-scheduler|telegram-relay)$' \
  | sort)

if [[ ${#STRATEGIES[@]} -gt 0 ]]; then
  if [[ "$PARALLEL" -eq 1 ]]; then
    echo -e "${BLU}[1/3]${RST} sending SIGTERM in PARALLEL to ${#STRATEGIES[@]} strategy container(s) — grace ${GRACE_SEC}s each"
    for s in "${STRATEGIES[@]}"; do
      docker stop -t "$GRACE_SEC" "$s" >/dev/null 2>&1 &
    done
    wait
  else
    echo -e "${BLU}[1/3]${RST} sequentially stopping ${#STRATEGIES[@]} strategy container(s) — grace ${GRACE_SEC}s, gap ${STOP_GAP}s"
    for i in "${!STRATEGIES[@]}"; do
      s="${STRATEGIES[$i]}"
      if [[ "$i" -gt 0 ]]; then
        sleep "$STOP_GAP"
      fi
      echo -n "  stopping $s (grace ${GRACE_SEC}s)... "
      docker stop -t "$GRACE_SEC" "$s" >/dev/null 2>&1 && echo "done" || echo "FAILED"
    done
  fi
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

# 3. Bring it back up — the runner image's wait-fleet-slot ENTRYPOINT
#    (runner/wait_fleet_slot.py) acquires a Redis SETNX lock per container
#    so even though `docker compose up` schedules every container in
#    parallel, NT-core startup itself is naturally serialised fleet-wide
#    by the lock's TTL=150s window.
echo -e "${BLU}[3/3]${RST} bringing platform up..."
exec ./scripts/start.sh
