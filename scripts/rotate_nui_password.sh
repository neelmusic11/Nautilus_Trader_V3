#!/usr/bin/env bash
# rotate_nui_password.sh — INT-016A — set or rotate the NUI login password.
#
# Usage:
#   scripts/rotate_nui_password.sh                # interactive prompt (hidden input)
#   scripts/rotate_nui_password.sh 'new-pass'     # one-shot (avoid in shared shells)
#   scripts/rotate_nui_password.sh --random       # generate a 24-char random pass + print it once
#
# What it does:
#   1. Writes secrets/nautilus_ui_password.secret with mode 600.
#   2. Restarts nt-v3-manager so the new password is loaded at startup.
#   3. Verifies the new password works against /api/v1/token/login.
#   4. (Best effort) clears the manager's in-memory login rate-limit counter
#      by bouncing the container — fresh process = fresh counter.
#
# Notes:
#   - This script does NOT log the password anywhere.
#   - Active SPA sessions remain valid until their refresh cookie expires
#     (NAUTILUS_UI_REFRESH_TTL_S). To force-evict every operator, ALSO bump
#     NAUTILUS_UI_SECRET (the JWT signing key) — every existing token will
#     fail signature verification and be rejected as 401.

set -euo pipefail

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"

SECRET_FILE="$REPO/secrets/nautilus_ui_password.secret"
CONTAINER="${NT_V3_MANAGER_CONTAINER:-nt-v3-manager}"
PORT="${NT_V3_MANAGER_PORT:-8095}"
HOST="${NT_V3_MANAGER_HOST:-127.0.0.1}"

mode=""
new_pass=""
case "${1:-}" in
  --random)
    mode="random"
    new_pass="$(head -c 32 /dev/urandom | base64 | tr -d '/+= \n' | cut -c1-24)"
    ;;
  --help|-h)
    sed -n '1,30p' "$0"; exit 0
    ;;
  "")
    mode="prompt"
    read -r -s -p "New NUI password (input hidden): " new_pass; echo
    if [[ -z "$new_pass" ]]; then
      echo "✗ password may not be empty" >&2; exit 1
    fi
    read -r -s -p "Confirm: " confirm; echo
    if [[ "$new_pass" != "$confirm" ]]; then
      echo "✗ passwords do not match" >&2; exit 1
    fi
    ;;
  *)
    mode="argv"
    new_pass="$1"
    ;;
esac

# ── Write the secret ───────────────────────────────────────────────────────
mkdir -p "$(dirname "$SECRET_FILE")"
printf '%s' "$new_pass" > "$SECRET_FILE"
chmod 600 "$SECRET_FILE"
echo "→ wrote $SECRET_FILE (mode 600, $(wc -c < "$SECRET_FILE") bytes)"

# ── Bounce the manager so the new password is loaded ───────────────────────
if docker ps --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  echo "→ restarting $CONTAINER so the new password is loaded…"
  docker compose restart manager > /dev/null
  for _ in $(seq 1 30); do
    if curl -sS -o /dev/null -w '' "http://${HOST}:${PORT}/api/v1/health" 2>/dev/null; then
      break
    fi
    sleep 1
  done
else
  echo "⚠ manager container '$CONTAINER' not running — secret saved; bring up the stack with 'docker compose up -d manager' to apply."
  if [[ "$mode" == "random" ]]; then
    echo
    echo "Generated password (save this — it is NOT logged anywhere):"
    echo "  $new_pass"
  fi
  exit 0
fi

# ── Verify the new password works ──────────────────────────────────────────
echo "→ verifying new password against /api/v1/token/login…"
http_status="$(curl -sS -o /dev/null -w '%{http_code}' \
  -X POST "http://${HOST}:${PORT}/api/v1/token/login" \
  -H 'Content-Type: application/json' \
  --data "$(printf '{"password":"%s"}' "$new_pass")")"

if [[ "$http_status" == "200" ]]; then
  echo "✓ new password accepted by manager"
else
  echo "✗ login probe returned HTTP $http_status — investigate:" >&2
  echo "  docker logs --tail 50 $CONTAINER" >&2
  exit 2
fi

if [[ "$mode" == "random" ]]; then
  echo
  echo "Generated password (save this — it is NOT logged anywhere and will not be shown again):"
  echo "  $new_pass"
fi
