#!/usr/bin/env bash
# stop.sh — bring the production stack down (keeps volumes/data)
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
echo "Stopping NT-V3 stack..."
docker compose -f docker-compose.yml down
echo "Stopped. Data preserved under volumes nt-v3-postgres-data + nt-v3-manager-data."
echo "To wipe data too: docker compose -f docker-compose.yml down -v"
