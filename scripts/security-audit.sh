#!/usr/bin/env bash
# security-audit.sh — quick security posture check on the running stack.
#
# Reports per-container:
#   - Running as non-root?
#   - read_only rootfs?
#   - cap_drop ALL?
#   - no-new-privileges?
#   - Mounting /var/run/docker.sock? (only docker-socket-proxy should)
# Plus host-level:
#   - secrets/ dir mode 700, files mode 600?
#   - .env not world-readable?

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

GRN='\033[0;32m'; YEL='\033[0;33m'; RED='\033[0;31m'; BLU='\033[0;34m'; RST='\033[0m'
PASS=0; WARN=0; FAIL=0
chk()  { echo -e "${GRN}[ ok ]${RST} $*"; PASS=$((PASS+1)); }
warn() { echo -e "${YEL}[warn]${RST} $*"; WARN=$((WARN+1)); }
fail() { echo -e "${RED}[FAIL]${RST} $*"; FAIL=$((FAIL+1)); }

echo -e "${BLU}NT-V3 security audit${RST}   $(date -u '+%Y-%m-%dT%H:%M:%SZ')"

echo ""
echo "── Per-container hardening ──"
mapfile -t CONTAINERS < <(docker ps --filter "name=nt-v3" --format '{{.Names}}')
for c in "${CONTAINERS[@]}"; do
  USER=$(docker inspect -f '{{.Config.User}}' "$c")
  RO=$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}}' "$c")
  CAPDROP=$(docker inspect -f '{{join .HostConfig.CapDrop ","}}' "$c")
  NONEW=$(docker inspect -f '{{range .HostConfig.SecurityOpt}}{{.}} {{end}}' "$c" | grep -c "no-new-privileges:true" || true)
  HAS_SOCK=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/run/docker.sock"}}yes{{end}}{{end}}' "$c")

  STATUS=()
  [[ -z "$USER" ]] && STATUS+=("user=root") || STATUS+=("user=$USER")
  [[ "$RO" == "true" ]] && STATUS+=("ro=yes") || STATUS+=("ro=NO")
  [[ "$CAPDROP" == *"ALL"* ]] && STATUS+=("cap_drop=ALL") || STATUS+=("cap_drop=$CAPDROP")
  [[ "$NONEW" -gt 0 ]] && STATUS+=("nonew=yes") || STATUS+=("nonew=NO")
  [[ -n "$HAS_SOCK" ]] && STATUS+=("docker-sock!")

  joined="${STATUS[*]}"
  is_proxy="false"; [[ "$c" == "nt-v3-docker-socket-proxy" ]] && is_proxy="true"

  if [[ "$is_proxy" == "true" && -n "$HAS_SOCK" ]]; then
    chk "$c — $joined (proxy: socket mount expected)"
  elif [[ -n "$HAS_SOCK" ]]; then
    fail "$c — $joined  (UNEXPECTED docker.sock mount on a non-proxy container)"
  elif [[ -z "$USER" || "$RO" != "true" || "$CAPDROP" != *"ALL"* || "$NONEW" -eq 0 ]]; then
    warn "$c — $joined"
  else
    chk "$c — $joined"
  fi
done

echo ""
echo "── secrets/ permissions ──"
if [[ -d secrets ]]; then
  PERM=$(stat -c '%a' secrets)
  if [[ "$PERM" == "700" ]]; then chk "secrets/ mode 700"; else warn "secrets/ mode $PERM (recommend 700)"; fi
  while IFS= read -r f; do
    fp=$(stat -c '%a' "$f")
    if [[ "$fp" != "600" ]]; then warn "$f mode $fp (recommend 600)"; fi
  done < <(find secrets -type f -name '*.secret')
  chk "secrets/ files scanned"
else
  fail "secrets/ directory missing — run ./scripts/init-secrets.sh"
fi

echo ""
echo "── .env permissions ──"
if [[ -f .env ]]; then
  EPERM=$(stat -c '%a' .env)
  if [[ "$EPERM" == "600" || "$EPERM" == "640" ]]; then
    chk ".env mode $EPERM"
  else
    warn ".env mode $EPERM (recommend 600 — may contain secrets)"
  fi
else
  warn ".env not present"
fi

echo ""
echo "──────────────────────────────────────────"
echo -e "${GRN}${PASS} pass${RST}  ${YEL}${WARN} warn${RST}  ${RED}${FAIL} fail${RST}"
[[ $FAIL -eq 0 ]] || exit 1
