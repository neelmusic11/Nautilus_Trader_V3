#!/usr/bin/env bash
# apply_pg_cluster_config.sh — INT-013A — apply postgres/init/00_cluster_config.sql
# to an EXISTING (already-initialised) cluster.
#
# Postgres only runs init scripts on FIRST start with an empty data dir, so
# operators bringing up a new install get the cluster config automatically.
# Existing clusters need this script run once (idempotent — safe to re-run).
#
# Usage:
#   bash scripts/apply_pg_cluster_config.sh
#
# Verification afterwards:
#   docker exec nt-v3-postgres psql -U "$POSTGRES_USER" -d nt_trading -c \
#     "SHOW idle_in_transaction_session_timeout;"
#   → expected: 5min
set -euo pipefail

CONTAINER="${PG_CONTAINER:-nt-v3-postgres}"
SQL_FILE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)/postgres/init/00_cluster_config.sql"

if [[ ! -f "$SQL_FILE" ]]; then
  echo "✗ cluster config SQL file not found: $SQL_FILE" >&2
  exit 1
fi

if ! docker ps --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  echo "✗ postgres container '$CONTAINER' is not running" >&2
  exit 1
fi

echo "→ applying cluster config to $CONTAINER…"
docker cp "$SQL_FILE" "$CONTAINER:/tmp/00_cluster_config.sql"
docker exec "$CONTAINER" bash -c \
  'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d nt_trading -f /tmp/00_cluster_config.sql'

echo
echo "→ verification:"
docker exec "$CONTAINER" bash -c \
  'psql -U "$POSTGRES_USER" -d nt_trading -tA -c "SHOW idle_in_transaction_session_timeout"'
docker exec "$CONTAINER" bash -c \
  'psql -U "$POSTGRES_USER" -d nt_trading -tA -c "SHOW log_lock_waits"'
docker exec "$CONTAINER" bash -c \
  'psql -U "$POSTGRES_USER" -d nt_trading -c "SELECT rolname, rolconfig FROM pg_roles WHERE rolname IN ('"'"'nt_trading_ops'"'"','"'"'strategy_user'"'"','"'"'backup_user'"'"') ORDER BY rolname"'

echo
echo "✓ INT-013A applied. Self-heal claim: idle-in-txn auto-killed at 5 min, ALTER fails fast at 5 s lock_timeout."
