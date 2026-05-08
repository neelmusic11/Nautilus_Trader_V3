#!/usr/bin/env bash
# verify-redis-loss.sh — automated pass/fail check for the Redis-loss rehearsal.
#
# Run BEFORE the outage with --phase pre, AFTER recovery with --phase post.
# Compares the two snapshots; reports pass/fail.
#
# Usage:
#   ./scripts/verify-redis-loss.sh --phase pre     # before docker stop nt-v3-redis
#   # ... operator stops + starts Redis per REDIS_LOSS_REHEARSAL.md ...
#   ./scripts/verify-redis-loss.sh --phase post    # after docker start + 3min settle
#
# Exits 0 if all pass criteria met; non-zero on failure.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

SNAP_DIR="/tmp/redis_loss_rehearsal"
mkdir -p "$SNAP_DIR"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
PASS=0; FAIL=0
chk()  { echo -e "${GRN}[ ok ]${RST} $*"; PASS=$((PASS+1)); }
fail() { echo -e "${RED}[FAIL]${RST} $*"; FAIL=$((FAIL+1)); }
warn() { echo -e "${YEL}[warn]${RST} $*"; }

# ── Args ───────────────────────────────────────────────────────────────────
PHASE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --phase) PHASE="$2"; shift 2 ;;
    -h|--help) grep -E '^# (Usage|Run|Exits)' "$0" | sed 's/^# //'; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

if [[ "$PHASE" != "pre" && "$PHASE" != "post" ]]; then
  echo "Usage: $0 --phase pre|post" >&2
  exit 1
fi

snapshot() {
  local f="$1"
  : > "$f"
  echo "ts=$(date -u '+%Y-%m-%dT%H:%M:%SZ')" >> "$f"

  # Pull POSTGRES_USER/DB from the running container's env once. Reuse for
  # every psql call below — avoids the brittle nested-quote escape pattern.
  local PG_USER PG_DB
  PG_USER=$(docker exec nt-v3-postgres printenv POSTGRES_USER 2>/dev/null)
  PG_DB=$(docker exec nt-v3-postgres printenv POSTGRES_DB 2>/dev/null)

  # Per-table row counts. Using -c '"...identifier..."' with a single-quoted
  # bash arg lets us pass quoted SQL identifiers without shell-escape gymnastics.
  for tbl in "position" "order" "trade" "live_trades"; do
    n=$(docker exec -i nt-v3-postgres psql -U "$PG_USER" -d "$PG_DB" -tAc \
        "SELECT count(*) FROM \"$tbl\"" 2>/dev/null | tr -d ' ' || echo "?")
    echo "${tbl}_count=$n" >> "$f"
  done

  for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
    status=$(docker inspect "$c" --format '{{.State.Status}}/{{.State.Health.Status}}' 2>/dev/null || echo "missing")
    echo "${c}=$status" >> "$f"
  done

  redis_status=$(docker inspect nt-v3-redis --format '{{.State.Status}}' 2>/dev/null || echo missing)
  echo "redis_status=$redis_status" >> "$f"

  translator_failed=$(docker logs --since 5m nt-v3-cdc-translator 2>&1 \
    | awk 'match($0, /failed=([0-9]+)/, m) { s += m[1] } END { print s + 0 }')
  echo "translator_failed_5m=$translator_failed" >> "$f"
}

if [[ "$PHASE" == "pre" ]]; then
  echo -e "${BLU}Capturing PRE-rehearsal snapshot${RST}"
  snapshot "$SNAP_DIR/pre.txt"
  chk "snapshot saved to $SNAP_DIR/pre.txt"
  cat "$SNAP_DIR/pre.txt"
  exit 0
fi

# POST: capture and diff
echo -e "${BLU}Capturing POST-rehearsal snapshot${RST}"
snapshot "$SNAP_DIR/post.txt"

if [[ ! -f "$SNAP_DIR/pre.txt" ]]; then
  fail "no pre snapshot at $SNAP_DIR/pre.txt — run with --phase pre first"
  exit 1
fi

echo ""
echo "── Comparing pre vs post ──"

pre_position=$(grep '^position_count=' "$SNAP_DIR/pre.txt" | cut -d= -f2)
post_position=$(grep '^position_count=' "$SNAP_DIR/post.txt" | cut -d= -f2)
if [[ "$pre_position" =~ ^[0-9]+$ && "$post_position" =~ ^[0-9]+$ ]]; then
  if [[ "$post_position" -ge "$pre_position" ]]; then
    chk "position rows: pre=$pre_position post=$post_position (≥ baseline)"
  else
    fail "position rows shrank: pre=$pre_position post=$post_position"
  fi
else
  fail "position row counts unavailable (pre='$pre_position' post='$post_position') — psql query failed"
fi

pre_order=$(grep '^order_count=' "$SNAP_DIR/pre.txt" | cut -d= -f2)
post_order=$(grep '^order_count=' "$SNAP_DIR/post.txt" | cut -d= -f2)
if [[ "$pre_order" =~ ^[0-9]+$ && "$post_order" =~ ^[0-9]+$ ]]; then
  if [[ "$post_order" -ge "$pre_order" ]]; then
    chk "order rows: pre=$pre_order post=$post_order (≥ baseline)"
  else
    fail "order rows shrank: pre=$pre_order post=$post_order"
  fi
else
  fail "order row counts unavailable (pre='$pre_order' post='$post_order') — psql query failed"
fi

# All 4 strategies must be running/healthy AFTER recovery
for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
  post_state=$(grep "^$c=" "$SNAP_DIR/post.txt" | cut -d= -f2)
  if [[ "$post_state" == "running/healthy" ]]; then
    chk "$c: $post_state"
  else
    fail "$c: $post_state (expected running/healthy)"
  fi
done

# Redis is back up
post_redis=$(grep '^redis_status=' "$SNAP_DIR/post.txt" | cut -d= -f2)
if [[ "$post_redis" == "running" ]]; then
  chk "Redis: $post_redis"
else
  fail "Redis: $post_redis (expected running)"
fi

# Translator: failed=0 sustained
post_failed=$(grep '^translator_failed_5m=' "$SNAP_DIR/post.txt" | cut -d= -f2)
if [[ "$post_failed" == "0" ]]; then
  chk "Translator failed=0 over last 5m"
else
  fail "Translator failed=$post_failed over last 5m (expected 0)"
fi

# Bridge ↔ canonical reconciliation: no stale rows.
# Heredoc keeps the SQL readable and dodges the nested-quote escape mess.
PG_USER=$(docker exec nt-v3-postgres printenv POSTGRES_USER 2>/dev/null)
PG_DB=$(docker exec nt-v3-postgres printenv POSTGRES_DB 2>/dev/null)
stale=$(docker exec -i nt-v3-postgres psql -U "$PG_USER" -d "$PG_DB" -tA \
  2>/dev/null <<'SQL' | tr -d ' '
SELECT count(*)
FROM live_trades wt
JOIN "position" c ON c.id = wt.nt_position_id
WHERE wt.status = 'open'
  AND c.signed_qty = 0
  AND c.ts_closed IS NOT NULL;
SQL
)
[ -z "$stale" ] && stale="?"
if [[ "$stale" == "0" ]]; then
  chk "Bridge↔canonical: no stale open rows ($stale)"
else
  fail "Bridge↔canonical: $stale stale open rows (canonical says closed; reconcile didn't fire)"
fi

echo ""
echo "──────────────────────────────────────────"
echo -e "${GRN}${PASS} pass${RST}  ${RED}${FAIL} fail${RST}"
echo "──────────────────────────────────────────"
[[ $FAIL -eq 0 ]] || exit 1
