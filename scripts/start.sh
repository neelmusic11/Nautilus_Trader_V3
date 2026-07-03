#!/usr/bin/env bash
# start.sh — bring up the production platform + auto-include strategy overlays.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# Pick up operator port overrides from .env (NT_V3_MANAGER_PORT, …)
[[ -f .env ]] && set -a && source .env && set +a

GRN='\033[0;32m'; YEL='\033[0;33m'; RED='\033[0;31m'; BLU='\033[0;34m'; RST='\033[0m'
log() { echo -e "${BLU}[start]${RST} $*"; }

# ── Build provenance (baked into manager + runner images) ───────────────────
export NTV3_BUILD_COMMIT="${NTV3_BUILD_COMMIT:-$(git rev-parse --short=12 HEAD 2>/dev/null || echo unknown)}"
export NTV3_BUILD_BRANCH="${NTV3_BUILD_BRANCH:-$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)}"
export NTV3_BUILD_DATE="${NTV3_BUILD_DATE:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}"
export NTV3_BUILD_SOURCE="${NTV3_BUILD_SOURCE:-local}"

# ── Preflight (idempotent) ──────────────────────────────────────────────────
log "Running preflight..."
./scripts/preflight.sh || { echo -e "${RED}preflight failed — fix above and retry${RST}"; exit 1; }

# ── External Docker network ─────────────────────────────────────────────────
# `nt-v3-strategy-net` is declared `external: true` in docker-compose.yml so
# strategy overlays can attach to it without compose recreating it on each
# `up`. On a fresh machine (or after `docker network prune`) the network
# doesn't exist yet and `docker compose up` fails immediately. Create it
# idempotently here.
docker network create nt-v3-strategy-net >/dev/null 2>&1 || true

# ── Build the shared nautilus-runner image (every strategy uses this) ───────
# Always rebuild — fast on no-change because Docker layer cache hits.
NT_CORE_BUILD_MODE="${NT_CORE_BUILD_MODE:-local}"
case "$NT_CORE_BUILD_MODE" in
  local|release-wheel)
    ;;
  vendor)
    if [[ "${NTV3_ALLOW_VENDOR_NT_CORE:-0}" != "1" ]]; then
      echo -e "${RED}Refusing vendor NT core runtime build.${RST}"
      echo "Set NT_CORE_BUILD_MODE=local (recommended) or release-wheel, or explicitly acknowledge vendor fallback with:"
      echo "  NTV3_ALLOW_VENDOR_NT_CORE=1 NT_CORE_BUILD_MODE=vendor ./scripts/start.sh"
      echo ""
      echo "Vendor NT runtime disables managed reduce_position and execution reconciliation."
      exit 1
    fi
    echo -e "${YEL}[start] Vendor NT core runtime requested.${RST}"
    echo -e "${YEL}[start] Managed reduce_position and reconciliation will be disabled at runtime.${RST}"
    ;;
  *)
    echo -e "${RED}Unknown NT_CORE_BUILD_MODE='${NT_CORE_BUILD_MODE}'.${RST}"
    echo "Supported values: local, release-wheel, vendor."
    exit 1
    ;;
esac

log "Building nt-v3-nautilus-runner image (mode=${NT_CORE_BUILD_MODE}, used by every strategy in strategies.d/)..."
docker build \
  --build-arg NT_CORE_BUILD_MODE="${NT_CORE_BUILD_MODE}" \
  --build-arg NTV3_BUILD_COMMIT="${NTV3_BUILD_COMMIT}" \
  --build-arg NTV3_BUILD_BRANCH="${NTV3_BUILD_BRANCH}" \
  --build-arg NTV3_BUILD_DATE="${NTV3_BUILD_DATE}" \
  --build-arg NTV3_BUILD_SOURCE="${NTV3_BUILD_SOURCE}" \
  -t nt-v3-nautilus-runner:latest \
  -f runner/Dockerfile .

# ── Compose -f arguments: platform + every strategy overlay ─────────────────
# A4.T4 (AUD-038): overlay glob lives in scripts/lib/_overlay_args.sh.
source "$REPO_ROOT/scripts/lib/_overlay_args.sh"
COMPOSE_ARGS=(-f docker-compose.yml)
collect_overlay_args COMPOSE_ARGS
OVERLAYS=()
collect_overlay_names OVERLAYS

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

# ── Default-password nag (only triggers if password is still 'admin') ───────
# init-secrets.sh writes 'admin' as the default for usability on demo deploys.
# We refuse to leave it in place silently — prompt to change every time
# start.sh runs while the password is still the default. Skip if no TTY (CI).
PWFILE="secrets/nautilus_ui_password.secret"
if [[ -s "$PWFILE" ]] && [[ "$(cat "$PWFILE")" == "admin" ]]; then
  if [[ -t 0 && -t 1 ]]; then
    echo ""
    echo -e "${YEL}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RST}"
    echo -e "${YEL}⚠  Dashboard password is still the default 'admin'.${RST}"
    echo -e "${YEL}   Anyone who can reach http://localhost:${PORT} can log in.${RST}"
    echo -e "${YEL}   Change it now (recommended) or skip with N (NOT for production).${RST}"
    echo -e "${YEL}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RST}"
    read -rp "Change password now? [Y/n]: " yn
    yn="${yn:-Y}"
    if [[ "$yn" =~ ^[Yy]$ ]]; then
      while true; do
        read -rsp "  New password (min 8 chars, hidden): " pw1; echo
        if [[ ${#pw1} -lt 8 ]]; then
          echo -e "${RED}  Too short — at least 8 characters.${RST}"
          continue
        fi
        if [[ "$pw1" == "admin" ]]; then
          echo -e "${RED}  'admin' is the default — pick something else.${RST}"
          continue
        fi
        read -rsp "  Confirm password: " pw2; echo
        [[ "$pw1" == "$pw2" ]] || { echo -e "${RED}  Mismatch — try again.${RST}"; continue; }
        printf '%s' "$pw1" > "$PWFILE"
        chmod 600 "$PWFILE"
        echo -e "${GRN}  ✓ Password updated. Restarting manager to load it...${RST}"
        docker compose "${COMPOSE_ARGS[@]}" restart manager >/dev/null
        # Re-wait for health so the closing message reflects the new state
        for _ in {1..30}; do
          curl -sSf "$URL" >/dev/null 2>&1 && break
          sleep 1
        done
        break
      done
    else
      echo -e "${YEL}  Keeping 'admin' — re-run ./scripts/start.sh any time to change it.${RST}"
    fi
  else
    echo -e "${YEL}[start] Default password 'admin' in use (non-interactive shell — not prompting).${RST}"
    echo -e "${YEL}        Change with: echo 'NEWPASS' > ${PWFILE} && chmod 600 ${PWFILE} && docker compose restart manager${RST}"
  fi
fi

# ── Show endpoints ──────────────────────────────────────────────────────────
echo ""
echo -e "${GRN}NT-V3 is up.${RST}"
echo "  Dashboard:  http://localhost:${PORT}"
if [[ -s "$PWFILE" ]] && [[ "$(cat "$PWFILE")" == "admin" ]]; then
  echo -e "  Login:      ${YEL}admin${RST}  (default — change with ./scripts/start.sh next time)"
else
  echo "  Login:      password from ${PWFILE}"
fi
echo "  Logs:       make logs    (or: docker compose ${COMPOSE_ARGS[*]} logs -f manager)"
echo "  Status:     make ps"
echo "  Stop:       make down"
