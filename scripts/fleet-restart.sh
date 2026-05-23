#!/usr/bin/env bash
# fleet-restart.sh — sequential rolling restart of every strategy container.
#
# Replaces the prior parallel pattern in emergency-restart.sh (which fanned
# `docker stop` + `docker compose up` in parallel and saturated the Binance
# REST API IP rate-limit during NT-core startup mass-position-status
# reconciliation — see the 2026-05-23 Phase 2.5 rollout incident).
#
# This script restarts each strategy ONE AT A TIME with a configurable
# inter-restart gap, polling health after each restart before moving on.
# For automatic crash-loop recovery (multiple strategies failing
# simultaneously), the corresponding throttle is the
# `wait-fleet-slot` ENTRYPOINT (runner/wait_fleet_slot.py) which acquires
# a Redis SETNX lock with TTL=150s before NT-core boots.
#
# USAGE:
#   ./scripts/fleet-restart.sh                          # restart everything
#   ./scripts/fleet-restart.sh nt-v3-s2-zvwap-strategy  # restart one
#   ./scripts/fleet-restart.sh --gap 90 --first-settle 30
#
# ENV:
#   FLEET_RESTART_GAP_SECS         default 150  (gap between containers)
#   FLEET_RESTART_FIRST_SETTLE     default 60   (first wait before health poll)
#   FLEET_RESTART_HEALTH_TIMEOUT   default 300  (per-container health-poll cap)
#
# Exit codes:
#   0 — every requested container reached healthy
#   1 — usage / argument error
#   2 — at least one container failed to reach healthy within timeout

set -euo pipefail

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'

GAP="${FLEET_RESTART_GAP_SECS:-150}"
FIRST_SETTLE="${FLEET_RESTART_FIRST_SETTLE:-60}"
HEALTH_TIMEOUT="${FLEET_RESTART_HEALTH_TIMEOUT:-300}"

# ── Parse flags ─────────────────────────────────────────────────────────────
TARGETS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --gap)             GAP="$2"; shift 2 ;;
    --first-settle)    FIRST_SETTLE="$2"; shift 2 ;;
    --health-timeout)  HEALTH_TIMEOUT="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,30p' "$0"
      exit 0
      ;;
    -*)
      echo -e "${RED}unknown flag: $1${RST}" >&2
      exit 1
      ;;
    *)
      TARGETS+=("$1")
      shift
      ;;
  esac
done

# ── Discover containers if none specified ───────────────────────────────────
if [[ ${#TARGETS[@]} -eq 0 ]]; then
  mapfile -t TARGETS < <(docker ps --filter "label=nautilus.monitor=true" --format '{{.Names}}' \
    | grep -E '^nt-v3-' \
    | grep -vE '^nt-v3-(postgres|manager|health-monitor|binance-data-updater|docker-socket-proxy|redis|cdc-translator|backup-scheduler|telegram-relay)$' \
    | sort)
fi

if [[ ${#TARGETS[@]} -eq 0 ]]; then
  echo -e "${YEL}no strategy containers found — nothing to restart${RST}"
  exit 0
fi

echo -e "${BLU}fleet-restart:${RST} ${#TARGETS[@]} container(s), gap=${GAP}s, first-settle=${FIRST_SETTLE}s"
echo "  targets:"
for t in "${TARGETS[@]}"; do echo "    - $t"; done
echo ""

# ── Sequential restart loop ─────────────────────────────────────────────────
FAILED=()
for i in "${!TARGETS[@]}"; do
  c="${TARGETS[$i]}"

  if [[ "$i" -gt 0 ]]; then
    echo -e "${BLU}[gap]${RST} sleeping ${GAP}s before next restart..."
    sleep "$GAP"
  fi

  echo ""
  echo -e "${BLU}[$((i+1))/${#TARGETS[@]}]${RST} restart $c ..."
  docker restart "$c" > /dev/null

  echo "  first-settle: ${FIRST_SETTLE}s"
  sleep "$FIRST_SETTLE"

  echo -n "  polling health..."
  deadline=$((SECONDS + HEALTH_TIMEOUT))
  status="unknown"
  while [[ "$SECONDS" -lt "$deadline" ]]; do
    status=$(docker inspect --format='{{.State.Health.Status}}' "$c" 2>/dev/null || echo "missing")
    if [[ "$status" == "healthy" ]]; then
      echo -e " ${GRN}HEALTHY${RST}"
      break
    fi
    sleep 5
    echo -n "."
  done

  if [[ "$status" != "healthy" ]]; then
    echo -e " ${RED}TIMEOUT${RST} (status=$status)"
    FAILED+=("$c")
    continue
  fi

  # Sanity-grep for any common boot regression markers
  if docker exec "$c" python3 -c "import strategies.shared.nui_bridge_actor" 2>/dev/null; then
    echo -e "  ${GRN}imports OK${RST}"
  else
    echo -e "  ${YEL}import smoke-test failed (non-fatal — strategy may not use bridge)${RST}"
  fi
done

# ── Summary ─────────────────────────────────────────────────────────────────
echo ""
echo "=== fleet-restart summary ==="
docker ps --filter "label=nautilus.monitor=true" --format "table {{.Names}}\t{{.Status}}"

if [[ ${#FAILED[@]} -gt 0 ]]; then
  echo ""
  echo -e "${RED}FAILED:${RST}"
  for c in "${FAILED[@]}"; do echo "  - $c"; done
  exit 2
fi

echo ""
echo -e "${GRN}All ${#TARGETS[@]} container(s) reached healthy.${RST}"
exit 0
