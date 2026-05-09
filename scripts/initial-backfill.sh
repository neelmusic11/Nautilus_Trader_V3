#!/usr/bin/env bash
# initial-backfill.sh — manual trigger for the one-shot historical seed.
#
# Normally the data-updater container runs initial_historical_backfill.py
# automatically at startup on a fresh deployment, gated on the
# initial_backfill_log sentinel. This wrapper exists for the cases where
# the operator wants to:
#
#   - run the backfill on demand (e.g. before bringing strategies online)
#   - retry after a partial-failure status='failed'
#   - force a re-run for testing (FORCE=1)
#   - tune the per-target day windows interactively
#
# All env-var overrides documented in initial_historical_backfill.py are
# accepted; pass them via env in the usual way:
#
#   FORCE=1 INITIAL_BACKFILL_DAYS_5M=180 ./scripts/initial-backfill.sh
#
# Exit codes:
#   0  — success (or no-op when sentinel says completed)
#   1  — backfill ran but at least one target failed
#   2  — could not reach PG (data-updater not healthy yet?)

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

GRN='\033[0;32m'; YEL='\033[0;33m'; RED='\033[0;31m'; BLU='\033[0;34m'; RST='\033[0m'
log()  { echo -e "${BLU}[backfill]${RST} $*"; }
warn() { echo -e "${YEL}[warn]${RST} $*"; }
err()  { echo -e "${RED}[FAIL]${RST} $*" >&2; }

# ── Pre-flight ──────────────────────────────────────────────────────────────
if ! docker compose ps binance-data-updater 2>/dev/null \
     | grep -q "binance-data-updater.*Up"; then
  err "nt-v3-binance-data-updater is not running. Start it first: ./scripts/start.sh"
  exit 2
fi

# ── Forward env overrides into the container ───────────────────────────────
# We pass each tunable explicitly rather than `--env-file` so the operator
# can see exactly which override is in effect.
DOCKER_ENV_ARGS=()
for var in \
    INITIAL_BACKFILL_DAYS_5M \
    INITIAL_BACKFILL_DAYS_1H \
    INITIAL_BACKFILL_DAYS_6H \
    INITIAL_BACKFILL_DAYS_1D \
    INITIAL_BACKFILL_DAYS_FUNDING \
    INITIAL_BACKFILL_SKIP_5M \
    INITIAL_BACKFILL_LOG_LEVEL \
; do
  if [[ -n "${!var:-}" ]]; then
    DOCKER_ENV_ARGS+=(-e "$var=${!var}")
    log "passing $var=${!var}"
  fi
done

# Convenience: accept FORCE=1 (shorter than INITIAL_BACKFILL_FORCE=1)
if [[ "${FORCE:-0}" == "1" || "${INITIAL_BACKFILL_FORCE:-0}" == "1" ]]; then
  DOCKER_ENV_ARGS+=(-e "INITIAL_BACKFILL_FORCE=1")
  log "FORCE=1 — will bypass non-empty-tables and in_progress gates"
fi

DOCKER_ENV_ARGS+=(-e "INITIAL_BACKFILL_OPERATOR=manual:$(whoami)@$(hostname)")

# ── Run ─────────────────────────────────────────────────────────────────────
log "Invoking initial_historical_backfill.py inside nt-v3-binance-data-updater…"
log "(this may take 30-90 min on a fresh deployment; ~1s on a populated one)"

set +e
docker compose exec -T \
  "${DOCKER_ENV_ARGS[@]}" \
  binance-data-updater \
  python3 /app/scripts/initial_historical_backfill.py
RC=$?
set -e

if [[ $RC -eq 0 ]]; then
  echo -e "${GRN}✓ initial historical backfill exited cleanly (rc=0).${RST}"
elif [[ $RC -eq 1 ]]; then
  echo -e "${YEL}⚠ initial historical backfill finished with errors (rc=1). Check sentinel:${RST}"
  echo "    docker compose exec postgres psql -U \$POSTGRES_USER -d \$POSTGRES_DB \\"
  echo "      -c \"SELECT * FROM initial_backfill_log;\""
else
  echo -e "${RED}✗ initial historical backfill could not start (rc=${RC}). PG unreachable?${RST}"
fi

exit $RC
