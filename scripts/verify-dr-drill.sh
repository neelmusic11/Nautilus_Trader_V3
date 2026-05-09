#!/usr/bin/env bash
# verify-dr-drill.sh — automated pass/fail check for the DR drill rehearsal.
#
# Run AFTER manually executing Phase 2 (pgBackRest restore to a parallel
# container) per docs/sys_docs/DR_DRILL_RUNBOOK.md. This script then runs Phases 3-6:
#   - row-count parity check (DR vs live)
#   - translator replay against DR
#   - cleanup
#
# Usage:
#   ./scripts/verify-dr-drill.sh \
#       --dr-name nt-v3-postgres-dr \
#       [--skip-translator-replay]
#
# Exits 0 if all pass criteria met; non-zero on failure.
#
# Note: --dr-port was removed in c9311b0+ — psql inside the DR container
# uses default 5432 (the host-side 5434 mapping isn't needed for
# docker-exec connections).

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
PASS=0; FAIL=0
chk()  { echo -e "${GRN}[ ok ]${RST} $*"; PASS=$((PASS+1)); }
fail() { echo -e "${RED}[FAIL]${RST} $*"; FAIL=$((FAIL+1)); }
warn() { echo -e "${YEL}[warn]${RST} $*"; }

# ── Args ───────────────────────────────────────────────────────────────────
DR_NAME="nt-v3-postgres-dr"
SKIP_TRANSLATOR=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dr-name)                 DR_NAME="$2"; shift 2 ;;
    --dr-port)                 shift 2 ;;     # accepted for backward compat; no-op
    --skip-translator-replay)  SKIP_TRANSLATOR=1; shift ;;
    -h|--help)
      grep -E '^# (Usage|Run|Exits)' "$0" | sed 's/^# //'; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

echo -e "${BLU}DR drill verification${RST} — DR=$DR_NAME"
echo ""

# ── Phase 1: confirm DR container is up ────────────────────────────────────
echo "── DR container ──"
if docker inspect "$DR_NAME" --format '{{.State.Status}}' 2>/dev/null | grep -q running; then
  chk "$DR_NAME is running"
else
  fail "$DR_NAME is not running. Run pgBackRest restore first (see DR_DRILL_RUNBOOK §3)."
  exit 1
fi

# ── Phase 2: row-count parity ──────────────────────────────────────────────
echo ""
echo "── Row-count parity (live vs DR) ──"
TABLES=("position" "order" "trade" "order_event" "live_trades")

declare -A LIVE_COUNTS DR_COUNTS

for tbl in "${TABLES[@]}"; do
  LIVE_COUNTS[$tbl]=$(docker exec nt-v3-postgres bash -c \
    "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tAc 'SELECT count(*) FROM \"$tbl\"'" \
    2>/dev/null | tr -d ' ')
  # PG inside the DR container listens on default 5432; the 5434 host-side
  # mapping is only for external connections. docker exec talks via the
  # container's localhost, so no -p flag.
  DR_COUNTS[$tbl]=$(docker exec "$DR_NAME" bash -c \
    "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tAc 'SELECT count(*) FROM \"$tbl\"'" \
    2>/dev/null | tr -d ' ')

  live="${LIVE_COUNTS[$tbl]:-?}"
  dr="${DR_COUNTS[$tbl]:-?}"
  printf "  %-15s live=%s  DR=%s  " "$tbl" "$live" "$dr"

  # DR must be ≥ live - 5% tolerance (allows for trading during the drill)
  if [[ -z "$live" || -z "$dr" || "$live" == "?" || "$dr" == "?" ]]; then
    fail "could not query"; continue
  fi
  if [[ "$dr" -ge "$live" ]]; then
    chk ""
  else
    drift=$((live - dr))
    pct=$(( drift * 100 / (live + 1) ))
    if [[ $pct -le 5 ]]; then
      warn "DR is $drift rows behind ($pct%) — within tolerance"
      PASS=$((PASS+1))
    else
      fail "DR is $drift rows behind ($pct%) — exceeds 5% tolerance"
    fi
  fi
done

# ── Phase 3: translator replay (optional) ──────────────────────────────────
if [[ $SKIP_TRANSLATOR -eq 0 ]]; then
  echo ""
  echo "── Translator replay against DR ──"
  if docker ps --format '{{.Names}}' | grep -q '^nt-v3-cdc-translator-dr$'; then
    failed=$(docker logs --since 5m nt-v3-cdc-translator-dr 2>&1 | grep -oE 'failed=[0-9]+' | awk -F= '{s+=$2} END{print s+0}')
    if [[ "$failed" -eq 0 ]]; then
      chk "translator-dr: failed=0 over last 5m"
    else
      fail "translator-dr: failed=$failed (handler errors during replay)"
    fi
  else
    warn "translator-dr container not running; skipped replay check (run Phase 4 in runbook first or pass --skip-translator-replay)"
  fi
fi

# ── Summary ────────────────────────────────────────────────────────────────
echo ""
echo "──────────────────────────────────────────"
echo -e "${GRN}${PASS} pass${RST}  ${RED}${FAIL} fail${RST}"
echo "──────────────────────────────────────────"
[[ $FAIL -eq 0 ]] || exit 1
