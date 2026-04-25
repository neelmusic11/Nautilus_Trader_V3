#!/usr/bin/env bash
# migrate-v2-data.sh — one-shot historical data import from V2 → V3 PostgreSQL.
#
# Idempotent: every INSERT is wrapped in `ON CONFLICT DO NOTHING` via a temp
# staging table, so this script is safe to re-run. Rows that already exist in
# V3 are skipped; only new rows land.
#
# When to use this script:
#   - You are migrating from an existing V2 deployment to V3 and want to
#     bring V2's historical candles, funding rates, and market caps forward.
#   - Brand-new operators (no V2) should NOT run this — V3 starts empty and
#     the binance-data-updater service backfills from the venues directly.
#
# Tables migrated:
#   - candles (all timeframes)  – V2 hypertable → V3 BRIN-indexed plain table
#   - candles_5m
#   - funding_rates
#   - market_caps
#
# Strategy / trade tables are NOT auto-migrated — V2 strategy state belongs
# to V2's strategy IDs and would create orphans if blindly copied. Operators
# can `pg_dump` specific strategies manually if needed.
#
# Required (env or CLI):
#   V2_PG_CONTAINER  Docker container name of V2 postgres   (default: nautilus-postgres)
#   V2_PG_USER       postgres user inside that container    (default: nautilus_user)
#   V2_PG_DB         database name                          (default: nautilus)
#   V2_PG_PASSWORD   password — auto-detected from V2 secret if not set
#   V3_PG_CONTAINER  Docker container name of V3 postgres   (default: nt-v3-postgres)
#   V3_PG_USER                                              (default: nt_trading_ops)
#   V3_PG_DB                                                (default: nt_trading)
#
# Flags:
#   --dry-run        Show row counts that WOULD be migrated; do not write.
#   --table=NAME     Migrate only this table (repeatable).
#   --since=ISO_TS   Only migrate rows with ts > given timestamp.
#                    Default: V3's own MAX(ts) per table.
#   --yes            Don't prompt for confirmation.
#
# Examples:
#   ./scripts/migrate-v2-data.sh --dry-run
#   ./scripts/migrate-v2-data.sh --table=candles --table=funding_rates --yes
#   V2_PG_CONTAINER=my-old-pg ./scripts/migrate-v2-data.sh

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log()  { echo -e "${BLU}[migrate]${RST} $*"; }
ok()   { echo -e "${GRN}[ ok ]${RST} $*"; }
warn() { echo -e "${YEL}[warn]${RST} $*"; }
die()  { echo -e "${RED}[FAIL]${RST} $*" >&2; exit 1; }

# ── Config ──────────────────────────────────────────────────────────────────
V2_PG_CONTAINER="${V2_PG_CONTAINER:-nautilus-postgres}"
V2_PG_USER="${V2_PG_USER:-nautilus_user}"
V2_PG_DB="${V2_PG_DB:-nautilus}"
V3_PG_CONTAINER="${V3_PG_CONTAINER:-nt-v3-postgres}"
V3_PG_USER="${V3_PG_USER:-nt_trading_ops}"
V3_PG_DB="${V3_PG_DB:-nt_trading}"
DRY_RUN=0
ASSUME_YES=0
SINCE=""
declare -a TABLE_FILTER=()

# ── CLI ─────────────────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)   DRY_RUN=1 ;;
    --yes)       ASSUME_YES=1 ;;
    --table=*)   TABLE_FILTER+=("${1#*=}") ;;
    --since=*)   SINCE="${1#*=}" ;;
    -h|--help)   sed -n '1,/^set -/p' "$0" | sed 's/^# \?//' | head -n -1; exit 0 ;;
    *)           die "Unknown arg: $1 (use --help)" ;;
  esac
  shift
done

ALL_TABLES=("candles" "candles_5m" "funding_rates" "market_caps")
if [[ ${#TABLE_FILTER[@]} -eq 0 ]]; then
  TABLES=("${ALL_TABLES[@]}")
else
  TABLES=("${TABLE_FILTER[@]}")
fi

# ── Resolve V2 password (best-effort from secret file inside V2 container) ──
if [[ -z "${V2_PG_PASSWORD:-}" ]]; then
  if docker exec "$V2_PG_CONTAINER" test -f /run/secrets/pg_password 2>/dev/null; then
    V2_PG_PASSWORD="$(docker exec "$V2_PG_CONTAINER" cat /run/secrets/pg_password)"
  fi
fi
[[ -n "${V2_PG_PASSWORD:-}" ]] || die "V2 password not configured. Set V2_PG_PASSWORD env or place a /run/secrets/pg_password file in $V2_PG_CONTAINER."

# ── Reachability ────────────────────────────────────────────────────────────
log "Verifying V2 reachable: $V2_PG_CONTAINER ($V2_PG_USER@$V2_PG_DB)"
docker exec -e PGPASSWORD="$V2_PG_PASSWORD" "$V2_PG_CONTAINER" \
  psql -U "$V2_PG_USER" -d "$V2_PG_DB" -tAc "SELECT 1" >/dev/null 2>&1 || die "Cannot reach V2 PG"
ok  "V2 reachable"

log "Verifying V3 reachable: $V3_PG_CONTAINER ($V3_PG_USER@$V3_PG_DB)"
docker exec "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d "$V3_PG_DB" -tAc "SELECT 1" >/dev/null 2>&1 || die "Cannot reach V3 PG"
ok  "V3 reachable"

v2_psql() { docker exec -i -e PGPASSWORD="$V2_PG_PASSWORD" "$V2_PG_CONTAINER" psql -U "$V2_PG_USER" -d "$V2_PG_DB" "$@"; }
v3_psql() { docker exec -i "$V3_PG_CONTAINER" psql -U "$V3_PG_USER" -d "$V3_PG_DB" "$@"; }

# ── Per-table migration ─────────────────────────────────────────────────────
migrate_table() {
  local tbl="$1"
  echo ""
  log "─── ${tbl} ───"

  # Use ts as the watermark column. market_caps uses `date`.
  local ts_col="ts"
  if [[ "$tbl" == "market_caps" ]]; then ts_col="date"; fi

  local v3_max v2_count_total
  v3_max="$(v3_psql -tAc "SELECT MAX(${ts_col})::text FROM ${tbl}" 2>/dev/null || echo "")"
  v3_max="${v3_max:-NULL}"

  local effective_since
  if [[ -n "$SINCE" ]]; then
    effective_since="$SINCE"
  elif [[ "$v3_max" == "NULL" || -z "$v3_max" ]]; then
    effective_since=""   # full table — V3 is empty
  else
    effective_since="$v3_max"
  fi

  local v2_count_filter
  if [[ -z "$effective_since" ]]; then
    v2_count_filter="SELECT COUNT(*) FROM ${tbl}"
  else
    v2_count_filter="SELECT COUNT(*) FROM ${tbl} WHERE ${ts_col} > '${effective_since}'::timestamptz"
  fi
  v2_count_total="$(v2_psql -tAc "$v2_count_filter")"
  log "V3 current MAX(${ts_col}) = ${v3_max}"
  log "V2 rows with ${ts_col} > ${effective_since:-(none)} = ${v2_count_total}"

  if [[ "$v2_count_total" -eq 0 ]]; then
    ok "Nothing to migrate for ${tbl} — already up to date"
    return 0
  fi

  if [[ "$DRY_RUN" -eq 1 ]]; then
    warn "[dry-run] would migrate ${v2_count_total} rows for ${tbl}"
    return 0
  fi

  if [[ "$ASSUME_YES" -ne 1 ]]; then
    read -rp "Migrate ${v2_count_total} ${tbl} rows into V3? [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]] || { warn "skipped ${tbl}"; return 0; }
  fi

  local tmpfile
  tmpfile="$(mktemp /tmp/v3_migrate.${tbl}.XXXXXX.csv)"
  trap "rm -f '$tmpfile'" RETURN

  local select_sql
  if [[ -z "$effective_since" ]]; then
    select_sql="SELECT * FROM ${tbl}"
  else
    select_sql="SELECT * FROM ${tbl} WHERE ${ts_col} > '${effective_since}'::timestamptz"
  fi

  log "Dumping V2 rows to $(basename "$tmpfile")..."
  v2_psql -c "\\copy (${select_sql}) TO STDOUT WITH (FORMAT csv)" > "$tmpfile"
  local dumped
  dumped="$(wc -l < "$tmpfile")"
  ok "Dumped ${dumped} rows"

  log "Loading into V3 staging table..."
  # Stage CSV inside the V3 container at a known path, then drive psql via
  # heredoc (which accepts `\copy` meta-commands; psql -c does not).
  local in_container_path="/tmp/_v3_migrate_${tbl}.csv"
  docker cp "$tmpfile" "${V3_PG_CONTAINER}:${in_container_path}"
  v3_psql -v ON_ERROR_STOP=1 <<EOSQL >/dev/null
BEGIN;
CREATE TEMP TABLE _stage_${tbl} (LIKE ${tbl});
\copy _stage_${tbl} FROM '${in_container_path}' WITH (FORMAT csv);
INSERT INTO ${tbl} SELECT * FROM _stage_${tbl} ON CONFLICT DO NOTHING;
DROP TABLE _stage_${tbl};
COMMIT;
EOSQL
  docker exec "$V3_PG_CONTAINER" rm -f "$in_container_path"
  ok "Loaded into ${tbl} (duplicates skipped via ON CONFLICT)"

  local v3_count_after
  v3_count_after="$(v3_psql -tAc "SELECT COUNT(*) FROM ${tbl}")"
  log "V3 ${tbl} now has ${v3_count_after} total rows"
}

# ── Run ─────────────────────────────────────────────────────────────────────
echo ""
log "Migration plan:"
log "  Source: ${V2_PG_CONTAINER} ${V2_PG_USER}@${V2_PG_DB}"
log "  Target: ${V3_PG_CONTAINER} ${V3_PG_USER}@${V3_PG_DB}"
log "  Tables: ${TABLES[*]}"
log "  Dry-run: $([[ $DRY_RUN -eq 1 ]] && echo yes || echo no)"

for t in "${TABLES[@]}"; do
  migrate_table "$t"
done

echo ""
ok "Done."
