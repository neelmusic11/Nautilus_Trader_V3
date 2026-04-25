#!/usr/bin/env bash
# stop.sh — bring the production stack down (keeps volumes/data)
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# Match start.sh — load operator overrides so compose project name + ports resolve
[[ -f .env ]] && set -a && source .env && set +a

# Same compose -f set as start.sh — platform + all strategy overlays
COMPOSE_ARGS=(-f docker-compose.yml)
shopt -s nullglob
for f in strategies.d/*.yml; do
  COMPOSE_ARGS+=(-f "$f")
done
shopt -u nullglob

echo "Stopping NT-V3 stack..."
docker compose "${COMPOSE_ARGS[@]}" down
echo "Stopped. Data preserved under volume nt-v3-postgres-data."
echo "To wipe data too: docker compose ${COMPOSE_ARGS[*]} down -v"
