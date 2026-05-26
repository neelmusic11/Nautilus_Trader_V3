#!/usr/bin/env bash
# init-db.sh — apply PG migrations against a running postgres container
#
# The compose postgres service auto-applies init/*.sql on FIRST boot only
# (via /docker-entrypoint-initdb.d/). Use THIS script to re-apply
# migrations against an existing volume (e.g. after adding a new init file
# OR to populate the schema_migrations ledger on a deployment of A2.T3
# against a previously-bootstrapped DB).
#
# A2.T3 hardening (AUD-021 closure): `psql -v ON_ERROR_STOP=1` so a
# broken init file aborts the script loudly instead of being swallowed by
# the previous `|| { warn ... }` pattern. Precondition: all init files
# must be idempotent under ON_ERROR_STOP=1 (Commit 0 fixed the 6 latent
# bugs that would otherwise surface under this flag).
#
# Usage
#   ./scripts/init-db.sh                       # apply all init files
#   ./scripts/init-db.sh --skip-file 99_x.sql  # skip a specific file
#                                              # (emergency; repeat to skip many)
#   ./scripts/init-db.sh --dry-run             # list what would apply, no exec
#
# Exit codes
#   0  every applied file returned exit 0 from psql
#   1  usage / argument error
#   2  at least one init file failed (psql returned non-zero)
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

MIG_DIR="postgres/init"
DRY_RUN=0
SKIP_FILES=()

# Parse flags
while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-file)
      SKIP_FILES+=("$2")
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      sed -n '2,24p' "$0"
      exit 0
      ;;
    *)
      echo "unknown argument: $1" >&2
      echo "usage: $0 [--skip-file <basename>]... [--dry-run]" >&2
      exit 1
      ;;
  esac
done

[[ -d "$MIG_DIR" ]] || { echo "No migration dir at $MIG_DIR" >&2; exit 1; }

if ! docker compose -f docker-compose.yml ps postgres 2>/dev/null | grep -q "Up"; then
  echo "postgres container not running. Start it first: ./scripts/start.sh" >&2
  exit 1
fi

PG_PASS="$(cat secrets/pg_password.secret)"
MIG_FILES=$(ls "$MIG_DIR"/*.sql 2>/dev/null | sort)
TOTAL=$(echo "$MIG_FILES" | wc -l)
echo "Applying $TOTAL migrations from $MIG_DIR to nt-v3-postgres (ON_ERROR_STOP=1)..."
if [[ "${#SKIP_FILES[@]}" -gt 0 ]]; then
  echo "  Skipping: ${SKIP_FILES[*]}"
fi

i=0
applied=0
skipped=0
for f in $MIG_FILES; do
  i=$((i+1))
  name=$(basename "$f")

  # Honor --skip-file
  skip_this=0
  for skip in "${SKIP_FILES[@]:-}"; do
    if [[ "$name" == "$skip" ]]; then
      echo "  [$i/$TOTAL] $name  (SKIPPED)"
      skipped=$((skipped+1))
      skip_this=1
      break
    fi
  done
  [[ "$skip_this" -eq 1 ]] && continue

  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "  [$i/$TOTAL] $name  (dry-run, would apply)"
    continue
  fi

  echo "  [$i/$TOTAL] $name"
  # NB: ON_ERROR_STOP=1 — a syntax error or constraint violation now aborts
  # this file's psql invocation with non-zero exit, which under `set -e`
  # aborts the whole script. Operators get a loud signal instead of a
  # swallowed warning. To work around a known-broken file in an emergency:
  # ./scripts/init-db.sh --skip-file <NN_broken_name.sql>
  if ! docker compose -f docker-compose.yml exec -T \
        -e PGPASSWORD="$PG_PASS" postgres \
        psql -v ON_ERROR_STOP=1 -U nt_trading_ops -d nt_trading < "$f"; then
    echo "    FAILED: $name (exit non-zero — see psql output above)" >&2
    echo "    Fix the file and re-run init-db.sh, OR pass --skip-file $name to bypass." >&2
    exit 2
  fi
  applied=$((applied+1))
done

echo ""
if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Dry run: would apply $((TOTAL - skipped)) of $TOTAL files."
else
  echo "✓ Applied: $applied  Skipped: $skipped"
fi
exit 0
