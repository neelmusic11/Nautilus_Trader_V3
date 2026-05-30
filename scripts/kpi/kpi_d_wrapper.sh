#!/usr/bin/env bash
# scripts/kpi/kpi_d_wrapper.sh
#
# Wrapper around kpi_d_first_stable_trade.sql.
#
# 1. Discovers strategy aliases by listing strategies.d/*.yml in $NTV3_REPO.
# 2. For each alias, finds the earliest "add" commit (feat: with the alias)
#    in NS_REPO over the last 60 days.
# 3. For each alias, finds the earliest fix: commit AFTER the add commit.
# 4. Pipes INSERT statements into a temp table, then runs the SQL file.
#
# PG connection: defaults to the running container `nt-v3-postgres`. Override
# with $PSQL_CMD to point at a different instance.

set -u

NTV3_REPO="${NTV3_REPO:-/home/neelesh/NT-V3}"
NS_REPO="${NS_REPO:-/home/neelesh/Nautilus_Strategies}"
SQL_FILE="${SQL_FILE:-$NTV3_REPO/scripts/kpi/kpi_d_first_stable_trade.sql}"
LOOKBACK_DAYS="${LOOKBACK_DAYS:-60}"

PSQL_CMD="${PSQL_CMD:-docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading}"

aliases=()
while IFS= read -r f; do
  base=$(basename "$f" .yml)
  [ "$base" = "_TEMPLATE_DO_NOT_RUN" ] && continue
  [[ "$base" == _* ]] && continue
  aliases+=("$base")
done < <(find "$NTV3_REPO/strategies.d" -maxdepth 1 -name '*.yml' 2>/dev/null | sort)

if [ "${#aliases[@]}" -eq 0 ]; then
  echo "kpi-d wrapper: no overlay YAMLs found under $NTV3_REPO/strategies.d" >&2
  exit 0
fi

declare -A add_ts_map next_fix_map

for alias in "${aliases[@]}"; do
  # Strategy ID heuristics: NS commit messages reference (S2|s2|s2_zvwap|S2-...) etc.
  # We use the overlay alias as the primary match plus a couple of common variants.
  short=$(echo "$alias" | sed -E 's/^s([0-9]+)-.*/S\1/' | tr '[:lower:]' '[:upper:]')
  pat="${alias}|${short}|$(echo "$alias" | tr '-' '_')"

  add_line=$(cd "$NS_REPO" 2>/dev/null && git log --since="${LOOKBACK_DAYS}.days" \
    --regexp-ignore-case --extended-regexp --grep="^feat" \
    --pretty='%H|%cI|%s' 2>/dev/null \
    | grep -iE "$pat" \
    | tail -1 || true)

  if [ -z "$add_line" ]; then
    continue
  fi

  add_ts="${add_line#*|}"; add_ts="${add_ts%%|*}"
  add_ts_map["$alias"]="$add_ts"

  fix_line=$(cd "$NS_REPO" 2>/dev/null && git log --since="$add_ts" \
    --regexp-ignore-case --extended-regexp --grep="^fix" \
    --pretty='%H|%cI|%s' 2>/dev/null \
    | grep -iE "$pat" \
    | tail -1 || true)
  if [ -n "$fix_line" ]; then
    fix_ts="${fix_line#*|}"; fix_ts="${fix_ts%%|*}"
    next_fix_map["$alias"]="$fix_ts"
  fi
done

# Build the SQL: replace the smoke-fallback INSERT with real seed rows.
{
  echo "BEGIN;"
  echo "CREATE TEMP TABLE kpi_d_adds (strategy_id TEXT NOT NULL, add_ts TIMESTAMPTZ NOT NULL, next_fix_ts TIMESTAMPTZ);"
  for alias in "${!add_ts_map[@]}"; do
    add_ts="${add_ts_map[$alias]}"
    next_fix="${next_fix_map[$alias]:-}"
    # PG live_trades.strategy_id is suffixed `_binance_nt`. Map alias accordingly.
    sid="$(echo "$alias" | tr '-' '_')_binance_nt"
    if [ -n "$next_fix" ]; then
      echo "INSERT INTO kpi_d_adds VALUES ('$sid', '$add_ts'::timestamptz, '$next_fix'::timestamptz);"
    else
      echo "INSERT INTO kpi_d_adds VALUES ('$sid', '$add_ts'::timestamptz, NULL);"
    fi
  done
  # Append the bulk query bodies from kpi_d_first_stable_trade.sql (excluding its
  # own BEGIN/seed-INSERT/ROLLBACK so we don't double-wrap).
  awk '
    /^BEGIN;/                              { next }
    /CREATE TEMP TABLE IF NOT EXISTS kpi_d_adds/,/\);/ { next }
    /^-- If the wrapper did not seed/,/ON CONFLICT DO NOTHING;/ { next }
    /^ROLLBACK;/                           { next }
    { print }
  ' "$SQL_FILE"
  echo "ROLLBACK;"
} | $PSQL_CMD
