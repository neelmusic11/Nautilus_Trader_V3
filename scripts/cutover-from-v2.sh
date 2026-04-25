#!/usr/bin/env bash
# cutover-from-v2.sh — pre-cutover gate for operators migrating from V2.
#
# Walks a checklist before touching V2:
#   1. Every V3 platform container is healthy
#   2. Every V3 strategy overlay has a corresponding healthy container
#   3. V3 PG candle freshness is within the safety threshold
#   4. V2 → V3 historical data import is current (per migrate-v2-data.sh)
#   5. V3 has been running for at least $SOAK_HOURS hours (default 72)
#
# Exits non-zero if anything fails. Operators only run the actual V2-stop
# sequence (./scripts/decommission-v2.sh) after this script passes.

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
[[ -f .env ]] && set -a && source .env && set +a

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
PASS=0; FAIL=0
chk()  { echo -e "${GRN}[ ok ]${RST} $*"; PASS=$((PASS+1)); }
fail() { echo -e "${RED}[FAIL]${RST} $*"; FAIL=$((FAIL+1)); }
log()  { echo -e "${BLU}[cutover]${RST} $*"; }

SOAK_HOURS="${SOAK_HOURS:-72}"
V3_PG_CONTAINER="${V3_PG_CONTAINER:-nt-v3-postgres}"
V3_PG_USER="${V3_PG_USER:-nt_trading_ops}"
V3_PG_DB="${V3_PG_DB:-nt_trading}"
V2_PG_CONTAINER="${V2_PG_CONTAINER:-nautilus-postgres}"
V2_PG_USER="${V2_PG_USER:-nautilus_user}"
V2_PG_DB="${V2_PG_DB:-nautilus}"

echo -e "${BLU}NT-V3 cutover-readiness check${RST}    $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo "Soak threshold: ${SOAK_HOURS}h"

# 1. V3 platform containers
log "── 1. V3 platform health ──"
PLATFORM=(nt-v3-postgres nt-v3-manager nt-v3-binance-data-updater nt-v3-health-monitor nt-v3-docker-socket-proxy)
for c in "${PLATFORM[@]}"; do
  if ! docker inspect "$c" >/dev/null 2>&1; then
    fail "$c missing"
    continue
  fi
  STATUS=$(docker inspect -f '{{.State.Status}}' "$c")
  HEALTH=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$c")
  if [[ "$STATUS" == "running" && ( "$HEALTH" == "healthy" || "$HEALTH" == "none" ) ]]; then
    chk "$c — $STATUS / $HEALTH"
  else
    fail "$c — $STATUS / $HEALTH"
  fi
done

# 2. V3 strategy overlays running
log "── 2. V3 strategies (label-discovered) ──"
mapfile -t STRATEGIES < <(docker ps --filter "label=nautilus.monitor=true" --format '{{.Names}}' | grep -E '^nt-v3-' || true)
if [[ ${#STRATEGIES[@]} -eq 0 ]]; then
  fail "no V3 strategies running (you may want to verify this is intentional)"
else
  for s in "${STRATEGIES[@]}"; do
    HEALTH=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$s")
    [[ "$HEALTH" == "healthy" ]] && chk "$s healthy" || fail "$s health=$HEALTH"
  done
fi

# 3. Candle freshness
log "── 3. V3 candle freshness ──"
LAG=$(docker exec -i "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d "$V3_PG_DB" -tAc \
  "SELECT EXTRACT(EPOCH FROM (NOW() - MAX(ts))) FROM candles WHERE venue='BINANCE' AND timeframe='1h'" 2>/dev/null || echo "")
if [[ -z "$LAG" ]]; then
  fail "candle freshness unknown — query failed"
else
  LAG_INT=${LAG%.*}
  if [[ $LAG_INT -lt 14400 ]]; then  # 4h
    chk "1h candles ${LAG_INT}s old (under 4h gate)"
  else
    fail "1h candles ${LAG_INT}s old (exceeds 4h gate — restarting strategies will block)"
  fi
fi

# 4. Data parity
log "── 4. V2 ↔ V3 data parity ──"
if docker inspect "$V2_PG_CONTAINER" >/dev/null 2>&1; then
  V2_PASS=$(docker exec "$V2_PG_CONTAINER" cat /run/secrets/pg_password 2>/dev/null || echo "")
  if [[ -n "$V2_PASS" ]]; then
    for tbl in candles funding_rates market_caps; do
      ts_col="ts"; [[ "$tbl" == "market_caps" ]] && ts_col="date"
      V3_MAX=$(docker exec -i "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d "$V3_PG_DB" -tAc "SELECT MAX($ts_col) FROM $tbl" 2>/dev/null || echo "")
      V2_NEWER=$(docker exec -i -e PGPASSWORD="$V2_PASS" "$V2_PG_CONTAINER" psql -U "$V2_PG_USER" -d "$V2_PG_DB" -tAc \
        "SELECT COUNT(*) FROM $tbl WHERE $ts_col > '$V3_MAX'::timestamptz" 2>/dev/null || echo "?")
      if [[ "$V2_NEWER" == "0" ]]; then
        chk "$tbl: V3 caught up (V3 max=$V3_MAX)"
      else
        fail "$tbl: V2 has $V2_NEWER newer rows — run ./scripts/migrate-v2-data.sh first"
      fi
    done
  else
    fail "cannot read V2 password — set V2_PG_PASSWORD env"
  fi
else
  echo -e "${YEL}[skip]${RST} V2 postgres not present — data-parity check skipped"
fi

# 5. Soak duration
log "── 5. V3 platform soak ──"
MGR_STARTED=$(docker inspect -f '{{.State.StartedAt}}' nt-v3-manager 2>/dev/null || echo "")
if [[ -n "$MGR_STARTED" ]]; then
  STARTED_SEC=$(date -d "$MGR_STARTED" +%s 2>/dev/null || date -j -f '%Y-%m-%dT%H:%M:%S' "${MGR_STARTED%.*}" +%s 2>/dev/null || echo "")
  NOW_SEC=$(date +%s)
  if [[ -n "$STARTED_SEC" ]]; then
    AGE_HOURS=$(( (NOW_SEC - STARTED_SEC) / 3600 ))
    if [[ $AGE_HOURS -ge $SOAK_HOURS ]]; then
      chk "manager up ${AGE_HOURS}h (>= ${SOAK_HOURS}h soak)"
    else
      fail "manager only ${AGE_HOURS}h old — need ${SOAK_HOURS}h soak"
    fi
  fi
fi

echo ""
echo "──────────────────────────────────────────"
echo -e "${GRN}${PASS} pass${RST}  ${RED}${FAIL} fail${RST}"
echo "──────────────────────────────────────────"
if [[ $FAIL -eq 0 ]]; then
  echo ""
  echo -e "${GRN}V3 is cutover-ready.${RST}"
  echo "Next step: ./scripts/decommission-v2.sh  (stops V2 stack, archives data)"
  exit 0
else
  exit 1
fi
