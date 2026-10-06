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
#   ./scripts/fleet-restart.sh --recreate               # recreate containers
#                                                       # to pick up new image
#   ./scripts/fleet-restart.sh --include-stopped \\
#     --confirm-start-stopped                            # explicitly start
#                                                       # intentionally stopped
#                                                       # strategy containers
#   ./scripts/fleet-restart.sh --rate-aware             # wait for Binance IP
#                                                       # weight to clear before
#                                                       # each restart (avoids
#                                                       # -1003 cascade)
#
# MODES:
#   default   — `docker restart` (stops + starts same container; keeps
#               existing image. Use after live bind-mount code changes
#               that the running process needs to re-import.)
#   --recreate — `docker compose up -d --force-recreate --no-deps <service>`
#               (removes + recreates the container; pulls latest image
#               tag. Use after a runner image rebuild — e.g. when
#               activating the wait-fleet-slot ENTRYPOINT, or after
#               nautilus_core wheel upgrades.)
#
# ENV:
#   FLEET_RESTART_GAP_SECS         default 150  (gap between containers)
#   FLEET_RESTART_FIRST_SETTLE     default 60   (first wait before health poll)
#   FLEET_RESTART_HEALTH_TIMEOUT   default 300  (per-container health-poll cap)
#   FLEET_RESTART_RATE_THRESHOLD   default 1000 (max Binance X-MBX-USED-WEIGHT-1M
#                                                allowed before proceeding with
#                                                next container — only when
#                                                --rate-aware is set)
#   FLEET_RESTART_RATE_MAX_WAIT    default 600  (max seconds to wait for
#                                                Binance weight to drop below
#                                                threshold before giving up
#                                                and proceeding anyway)
#   FLEET_RESTART_RATE_POLL_EVERY  default 15   (poll cadence for Binance probe)
#
# RATE-AWARE MODE (--rate-aware):
#   Before each container restart, polls https://fapi.binance.com/fapi/v1/time
#   and reads the `x-mbx-used-weight-1m` header. Waits (up to RATE_MAX_WAIT
#   seconds) until that value is below RATE_THRESHOLD before issuing the
#   restart. Solves the chronic boot-storm pattern where one container's
#   NT-core retry loop after a -1003 error consumes IP quota that the next
#   container needs for its own first connect. Recommended for any
#   multi-container restart after a recent Binance rate-limit incident.
#
#   The Binance IP rate limit is shared fleet-wide (all containers + host),
#   so a low reading correlates strongly with "next container's boot will
#   not get -1003". If RATE_MAX_WAIT elapses, the script logs a warning
#   and proceeds anyway rather than blocking indefinitely.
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
RATE_THRESHOLD="${FLEET_RESTART_RATE_THRESHOLD:-1000}"
RATE_MAX_WAIT="${FLEET_RESTART_RATE_MAX_WAIT:-600}"
RATE_POLL_EVERY="${FLEET_RESTART_RATE_POLL_EVERY:-15}"
RECREATE=0
RATE_AWARE=0
INCLUDE_STOPPED=0
CONFIRM_START_STOPPED=0

# ── Parse flags ─────────────────────────────────────────────────────────────
TARGETS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --gap)             GAP="$2"; shift 2 ;;
    --first-settle)    FIRST_SETTLE="$2"; shift 2 ;;
    --health-timeout)  HEALTH_TIMEOUT="$2"; shift 2 ;;
    --rate-threshold)  RATE_THRESHOLD="$2"; shift 2 ;;
    --rate-max-wait)   RATE_MAX_WAIT="$2"; shift 2 ;;
    --rate-poll-every) RATE_POLL_EVERY="$2"; shift 2 ;;
    --rate-aware)      RATE_AWARE=1; shift ;;
    --recreate)        RECREATE=1; shift ;;
    --include-stopped) INCLUDE_STOPPED=1; shift ;;
    --confirm-start-stopped) CONFIRM_START_STOPPED=1; shift ;;
    -h|--help)
      sed -n '2,62p' "$0"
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

if [[ "$INCLUDE_STOPPED" -eq 1 && "$CONFIRM_START_STOPPED" -ne 1 ]]; then
  echo -e "${RED}--include-stopped requires --confirm-start-stopped; no containers were changed${RST}" >&2
  exit 1
fi

if [[ "$CONFIRM_START_STOPPED" -eq 1 && "$INCLUDE_STOPPED" -ne 1 ]]; then
  echo -e "${RED}--confirm-start-stopped requires --include-stopped; no containers were changed${RST}" >&2
  exit 1
fi

EXPLICIT_TARGETS=0
if [[ ${#TARGETS[@]} -gt 0 ]]; then
  EXPLICIT_TARGETS=1
fi

# ── Binance rate-limit pre-check (--rate-aware only) ────────────────────────
#
# Probes BOTH demo endpoints that strategy containers connect to:
#   - https://demo-fapi.binance.com/fapi/v1/time  (Binance futures DEMO)
#   - https://demo-api.binance.com/api/v3/time    (Binance spot DEMO)
# Production endpoints (fapi.binance.com, api.binance.com) maintain SEPARATE
# rate-limit counters per-IP, so probing them is misleading — every NS
# strategy currently runs against the demo cluster (see
# Nautilus_Strategies/strategies/shared/environment_loader.py).
#
# Two signals are checked:
#   1. HTTP status — if EITHER probe returns non-200, the IP is currently
#      rate-limited (Binance returns 429 / 418 in that case). Wait + retry.
#   2. Weight headers — futures uses `x-mbx-used-weight-1m`, spot uses
#      `x-mbx-used-weight`. We take the MAX of the two values and require it
#      to be below RATE_THRESHOLD before proceeding (soft trend signal — a
#      rising count means the next container's first-connect may be at risk
#      even though we'd technically still be under the 6000/min hard limit).
#
# Behaviour:
# - Polls every RATE_POLL_EVERY seconds (default 15).
# - Proceeds as soon as BOTH endpoints return 200 AND max-weight < RATE_THRESHOLD.
# - If RATE_MAX_WAIT (default 600) elapses, logs WARN and proceeds anyway
#   (never blocks indefinitely — fail-open).
# - On curl failure (network blip, DNS hiccup) treats that endpoint as
#   "unknown" for one tick and continues polling.
#
# Important caveat: a clear weight reading does NOT guarantee the next
# container's heavy boot (e.g. instrument-load) will succeed. Binance also
# enforces a raw request-count limit (~6000/min/IP) AND extended IP bans
# (5-60 min) after repeated -1003 violations — neither is exposed in any
# header. This pre-check minimises the probability of a cascade but cannot
# eliminate it. The first signal of an extended IP ban is that ALL probes
# start returning non-200 simultaneously.
wait_for_binance_rate_clear() {
  local container="$1"
  local deadline=$((SECONDS + RATE_MAX_WAIT))
  local fut_w spot_w max_w fut_status spot_status last_summary=""

  echo -n -e "  ${BLU}[rate-aware]${RST} probing demo-fapi + demo-api"

  while [[ "$SECONDS" -lt "$deadline" ]]; do
    # -s silent, -X GET (Binance returns 404 on HEAD), --max-time 8s,
    # -D - dumps headers to stdout, -o /dev/null discards body,
    # -w "STATUS=%{http_code}" appends a trailing line we can grep for.
    local fut_resp spot_resp
    fut_resp="$(curl -s -X GET --max-time 8 -D - -o /dev/null \
      -w 'STATUS=%{http_code}\n' \
      'https://demo-fapi.binance.com/fapi/v1/time' 2>/dev/null)"
    spot_resp="$(curl -s -X GET --max-time 8 -D - -o /dev/null \
      -w 'STATUS=%{http_code}\n' \
      'https://demo-api.binance.com/api/v3/time' 2>/dev/null)"

    fut_status="$(echo "$fut_resp" | grep -E '^STATUS=' | awk -F= '{print $2}' | tr -d '[:space:]')"
    spot_status="$(echo "$spot_resp" | grep -E '^STATUS=' | awk -F= '{print $2}' | tr -d '[:space:]')"
    fut_w="$(echo "$fut_resp" | grep -i '^x-mbx-used-weight-1m:' | tr -d '\r' | awk -F': *' '{print $2}' | tr -d '[:space:]')"
    spot_w="$(echo "$spot_resp" | grep -i '^x-mbx-used-weight:' | tr -d '\r' | awk -F': *' '{print $2}' | tr -d '[:space:]')"

    # Treat curl failures / empty status as "unknown" and continue.
    [[ -z "$fut_status" ]] && fut_status="??"
    [[ -z "$spot_status" ]] && spot_status="??"
    [[ -z "$fut_w" ]] && fut_w=0
    [[ -z "$spot_w" ]] && spot_w=0
    max_w=$fut_w; (( spot_w > max_w )) && max_w=$spot_w

    local both_ok=0
    if [[ "$fut_status" == "200" && "$spot_status" == "200" ]]; then
      both_ok=1
    fi

    if [[ "$both_ok" -eq 1 ]] && (( max_w < RATE_THRESHOLD )); then
      echo -e "\n  ${GRN}[rate-aware]${RST} fut=${fut_status}/w=${fut_w} spot=${spot_status}/w=${spot_w} (max=${max_w}<${RATE_THRESHOLD}) → proceeding with ${container}"
      return 0
    fi

    local summary="fut=${fut_status}/w=${fut_w} spot=${spot_status}/w=${spot_w}"
    if [[ "$summary" != "$last_summary" ]]; then
      echo -n -e "\n   ${summary}"
      last_summary="$summary"
    else
      echo -n "."
    fi
    sleep "$RATE_POLL_EVERY"
  done

  echo -e "\n  ${YEL}[rate-aware]${RST} max-wait ${RATE_MAX_WAIT}s elapsed (last: fut=${fut_status:-?}/w=${fut_w:-?} spot=${spot_status:-?}/w=${spot_w:-?}); proceeding anyway"
  return 0
}

# ── Discover containers if none specified ───────────────────────────────────
if [[ ${#TARGETS[@]} -eq 0 ]]; then
  # Do not use -a by default: an explicit docker stop is operator intent and
  # `restart: unless-stopped` preserves that intent across a host reboot.
  PS_ARGS=(ps)
  if [[ "$INCLUDE_STOPPED" -eq 1 ]]; then
    PS_ARGS+=(-a)
  fi
  mapfile -t TARGETS < <(docker "${PS_ARGS[@]}" --filter "label=nautilus.monitor=true" --format '{{.Names}}' \
    | grep -E '^nt-v3-' \
    | grep -vE '^nt-v3-(postgres|manager|health-monitor|binance-data-updater|docker-socket-proxy|redis|backup-scheduler|telegram-relay)$' \
    | sort)
fi

if [[ ${#TARGETS[@]} -eq 0 ]]; then
  echo -e "${YEL}no strategy containers found — nothing to restart${RST}"
  exit 0
fi

# Inspect every candidate immediately before actuation.  Discovery can race a
# manual `docker stop`; never turn that intentional stop into an unexpected
# start.  Explicit stopped targets require the two-part acknowledgement above.
VERIFIED_TARGETS=()
TARGET_DESCRIPTIONS=()
STOPPED_EXPLICIT=()
UNINSPECTABLE_EXPLICIT=()
for c in "${TARGETS[@]}"; do
  running="$(docker inspect "$c" --format '{{.State.Running}}' 2>/dev/null || true)"
  case "$running" in
    true)
      VERIFIED_TARGETS+=("$c")
      TARGET_DESCRIPTIONS+=("$c")
      ;;
    false)
      if [[ "$INCLUDE_STOPPED" -eq 1 && "$CONFIRM_START_STOPPED" -eq 1 ]]; then
        VERIFIED_TARGETS+=("$c")
        TARGET_DESCRIPTIONS+=("$c (stopped; start confirmed)")
      elif [[ "$EXPLICIT_TARGETS" -eq 1 ]]; then
        STOPPED_EXPLICIT+=("$c")
      else
        echo -e "${YEL}skipping $c: container stopped before restart${RST}" >&2
      fi
      ;;
    *)
      if [[ "$EXPLICIT_TARGETS" -eq 1 ]]; then
        UNINSPECTABLE_EXPLICIT+=("$c")
      else
        echo -e "${YEL}skipping $c: unable to confirm it is running${RST}" >&2
      fi
      ;;
  esac
done

if [[ ${#UNINSPECTABLE_EXPLICIT[@]} -gt 0 ]]; then
  echo -e "${RED}unable to inspect explicit target(s); no containers were changed:${RST}" >&2
  for c in "${UNINSPECTABLE_EXPLICIT[@]}"; do echo "  - $c" >&2; done
  exit 1
fi

if [[ ${#STOPPED_EXPLICIT[@]} -gt 0 ]]; then
  echo -e "${RED}refusing to start stopped explicit target(s); pass --include-stopped --confirm-start-stopped to proceed:${RST}" >&2
  for c in "${STOPPED_EXPLICIT[@]}"; do echo "  - $c" >&2; done
  exit 1
fi

TARGETS=("${VERIFIED_TARGETS[@]}")
if [[ ${#TARGETS[@]} -eq 0 ]]; then
  echo -e "${YEL}no running strategy containers found — nothing to restart${RST}"
  exit 0
fi

# The initial inspection above filters discovery and validates explicit names,
# but a target can still be stopped while this script waits for an earlier
# member's gap or rate limit.  Re-check directly before a state-changing
# Docker command so that a manual stop is never converted into a start.
# Returns 0 to actuate, 1 to skip a discovered target, and 2 to refuse an
# explicit target (the caller exits before issuing that target's action).
confirm_running_before_actuation() {
  local container="$1"
  local target_index="$2"
  local current_running
  current_running="$(docker inspect "$container" --format '{{.State.Running}}' 2>/dev/null || true)"

  case "$current_running" in
    true)
      return 0
      ;;
    false)
      if [[ "$INCLUDE_STOPPED" -eq 1 && "$CONFIRM_START_STOPPED" -eq 1 ]]; then
        echo -e "${YEL}[$((target_index+1))/${#TARGETS[@]}]${RST} $container stopped after target selection; start confirmed"
        return 0
      fi
      if [[ "$EXPLICIT_TARGETS" -eq 1 ]]; then
        echo -e "${RED}[$((target_index+1))/${#TARGETS[@]}] refusing to start $container: it stopped after target selection${RST}" >&2
        return 2
      fi
      echo -e "${YEL}[$((target_index+1))/${#TARGETS[@]}] skipping $container: it stopped after target selection${RST}" >&2
      return 1
      ;;
    *)
      if [[ "$EXPLICIT_TARGETS" -eq 1 ]]; then
        echo -e "${RED}[$((target_index+1))/${#TARGETS[@]}] refusing to act on $container: unable to confirm it is running${RST}" >&2
        return 2
      fi
      echo -e "${YEL}[$((target_index+1))/${#TARGETS[@]}] skipping $container: unable to confirm it is running${RST}" >&2
      return 1
      ;;
  esac
}

RATE_DESC=""
if [[ "$RATE_AWARE" -eq 1 ]]; then
  RATE_DESC=", rate-aware (threshold=${RATE_THRESHOLD}, max-wait=${RATE_MAX_WAIT}s)"
fi
echo -e "${BLU}fleet-restart:${RST} ${#TARGETS[@]} container(s), gap=${GAP}s, first-settle=${FIRST_SETTLE}s${RATE_DESC}"
echo "  targets:"
for t in "${TARGET_DESCRIPTIONS[@]}"; do echo "    - $t"; done
echo ""

# ── If --recreate, pre-build the compose-args array (all overlays) ──────────
COMPOSE_ARGS=()
if [[ "$RECREATE" -eq 1 ]]; then
  REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  COMPOSE_ARGS=(-f "${REPO_ROOT}/docker-compose.yml")
  shopt -s nullglob
  for f in "${REPO_ROOT}"/strategies.d/*.yml; do
    COMPOSE_ARGS+=(-f "$f")
  done
  shopt -u nullglob
fi

# ── Sequential restart loop ─────────────────────────────────────────────────
FAILED=()
for i in "${!TARGETS[@]}"; do
  c="${TARGETS[$i]}"

  if [[ "$i" -gt 0 ]]; then
    echo -e "${BLU}[gap]${RST} sleeping ${GAP}s before next restart..."
    sleep "$GAP"
  fi

  if [[ "$RATE_AWARE" -eq 1 ]]; then
    wait_for_binance_rate_clear "$c"
  fi

  echo ""
  if [[ "$RECREATE" -eq 1 ]]; then
    svc=$(docker inspect "$c" --format '{{ index .Config.Labels "com.docker.compose.service" }}' 2>/dev/null || true)
    if [[ -z "$svc" ]]; then
      echo -e "${RED}[$((i+1))/${#TARGETS[@]}] cannot resolve compose service for $c — skipping${RST}"
      FAILED+=("$c")
      continue
    fi
    if confirm_running_before_actuation "$c" "$i"; then
      :
    else
      guard_status=$?
      if [[ "$guard_status" -eq 2 ]]; then
        exit 1
      fi
      continue
    fi
    echo -e "${BLU}[$((i+1))/${#TARGETS[@]}]${RST} recreate $c (service=$svc) — picks up new image ..."
    docker compose "${COMPOSE_ARGS[@]}" up -d --force-recreate --no-deps "$svc" > /dev/null
  else
    if confirm_running_before_actuation "$c" "$i"; then
      :
    else
      guard_status=$?
      if [[ "$guard_status" -eq 2 ]]; then
        exit 1
      fi
      continue
    fi
    echo -e "${BLU}[$((i+1))/${#TARGETS[@]}]${RST} restart $c ..."
    docker restart "$c" > /dev/null
  fi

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
