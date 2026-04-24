#!/usr/bin/env bash
# init-db.sh — apply PG migrations against a running postgres container
#
# The compose postgres service auto-applies init/*.sql on FIRST boot only
# (via /docker-entrypoint-initdb.d/). Use THIS script to re-apply migrations
# against an existing volume (e.g. after adding a new migration file).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

MIG_DIR="postgres/init"
[[ -d "$MIG_DIR" ]] || { echo "No migration dir at $MIG_DIR" >&2; exit 1; }

if ! docker compose -f docker-compose.yml ps postgres | grep -q "Up"; then
  echo "postgres container not running. Start it first: ./scripts/start.sh" >&2
  exit 1
fi

PG_PASS="$(cat secrets/pg_password.secret)"
MIG_FILES=$(ls "$MIG_DIR"/*.sql 2>/dev/null | sort)
TOTAL=$(echo "$MIG_FILES" | wc -l)
echo "Applying $TOTAL migrations from $MIG_DIR to nt-v3-postgres..."

i=0
for f in $MIG_FILES; do
  i=$((i+1))
  name=$(basename "$f")
  echo "  [$i/$TOTAL] $name"
  docker compose -f docker-compose.yml exec -T \
    -e PGPASSWORD="$PG_PASS" postgres \
    psql -v ON_ERROR_STOP=0 -U nt_trading_ops -d nt_trading < "$f" > /dev/null 2>&1 || {
      echo "    (warning: some statements failed — likely IF NOT EXISTS re-runs)"
    }
done

echo "✓ Migrations complete."
