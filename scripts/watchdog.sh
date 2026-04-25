#!/usr/bin/env bash
# watchdog.sh — periodic platform liveness check (cron-friendly).
#
# Designed for: */5 * * * * /path/to/scripts/watchdog.sh >> /tmp/watchdog.log 2>&1
#
# Verifies every expected V3 container is running + healthy. Exits non-zero
# if anything is down so cron failure mail / monitoring catches it. Distinct
# from the in-stack health-monitor service (which sends Telegram alerts) —
# this is an external belt-and-suspenders for when the entire stack is gone.
#
# Container list comes from HEALTH_MONITOR_CONTAINERS env (CSV) or, by
# default, every container with the `nautilus.monitor=true` label plus the
# core platform set. Same discovery shape as health-monitor.

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
[[ -f .env ]] && set -a && source .env && set +a

PLATFORM_DEFAULT="nt-v3-postgres,nt-v3-manager,nt-v3-binance-data-updater,nt-v3-health-monitor,nt-v3-docker-socket-proxy"
IFS=',' read -ra PLATFORM <<< "${HEALTH_MONITOR_CONTAINERS:-$PLATFORM_DEFAULT}"

mapfile -t LABELED < <(docker ps -a --filter "label=nautilus.monitor=true" --format '{{.Names}}' 2>/dev/null || true)

declare -A SEEN
EXPECTED=()
for c in "${PLATFORM[@]}" "${LABELED[@]}"; do
  [[ -z "$c" ]] && continue
  [[ -n "${SEEN[$c]:-}" ]] && continue
  SEEN[$c]=1
  EXPECTED+=("$c")
done

NOW="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
FAIL=0
DETAILS=()

for c in "${EXPECTED[@]}"; do
  if ! docker inspect "$c" >/dev/null 2>&1; then
    FAIL=1
    DETAILS+=("$c: NOT FOUND")
    continue
  fi
  STATUS="$(docker inspect -f '{{.State.Status}}' "$c")"
  HEALTH="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$c")"
  if [[ "$STATUS" != "running" ]]; then
    FAIL=1
    DETAILS+=("$c: status=$STATUS")
  elif [[ "$HEALTH" == "unhealthy" ]]; then
    FAIL=1
    DETAILS+=("$c: health=unhealthy")
  fi
done

if [[ $FAIL -eq 0 ]]; then
  echo "[$NOW] watchdog OK — ${#EXPECTED[@]} container(s) healthy"
  exit 0
fi

echo "[$NOW] watchdog FAIL — ${#DETAILS[@]} container(s) bad:"
printf '  - %s\n' "${DETAILS[@]}"
exit 1
