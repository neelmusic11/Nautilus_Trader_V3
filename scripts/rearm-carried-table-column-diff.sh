#!/usr/bin/env bash
# rearm-carried-table-column-diff.sh — Re-Arm prereq P-5 / edge F10 guard.
#
# Before the Re-Arm data carry (`pg_dump --data-only` of the expensive market-data
# tables from the OLD live DB into the freshly-`initdb`'d NEW DB), prove that EACH
# carried table's column layout is IDENTICAL between the live cluster and the schema
# a fresh `initdb` of postgres/init/*.sql produces. A `pg_dump --data-only` restore
# binds by column NAME, so a drifted column (added/renamed/retyped/reordered-default)
# silently misaligns or aborts the COPY. A whole-DB diff is drowned by index/role
# noise, so we diff per-table on (ordinal, name, type, nullable, default) only.
#
# Mechanism mirrors tests/test_initdb_replay.py: spin a throwaway, fully-ephemeral
# PG from postgres/init on an EMPTY data dir (container-internal storage, no host
# volume) = the "new schema"; compare against the live container = the "old data".
#
# Exit 0  = every carried table matches → carry is safe.
# Exit 1  = at least one table drifted (per-table diff printed) → BLOCK the carry.
# Exit 2  = setup/usage error (docker/image/live-DB unavailable).
#
# Usage:
#   scripts/rearm-carried-table-column-diff.sh                  # default carry set
#   scripts/rearm-carried-table-column-diff.sh candles funding_rates   # explicit set
#
# Env overrides: LIVE_CONTAINER (nt-v3-postgres), LIVE_DB (nt_trading),
#                PG_IMAGE (nt-v3-postgres:16-pgbr).

set -euo pipefail

LIVE_CONTAINER="${LIVE_CONTAINER:-nt-v3-postgres}"
LIVE_DB="${LIVE_DB:-nt_trading}"
PG_IMAGE="${PG_IMAGE:-nt-v3-postgres:16-pgbr}"
INIT_DIR="$(cd "$(dirname "$0")/.." && pwd)/postgres/init"

# The expensive market-data carry set (Plan 13 §5 P3; verified defined only in
# 10_marketdata_schema.sql, no ALTERs). Override by passing table names as args.
DEFAULT_TABLES=(candles candles_5m funding_rates market_caps)
TABLES=("${@:-}")
if [[ -z "${TABLES[0]:-}" ]]; then TABLES=("${DEFAULT_TABLES[@]}"); fi

_die() { echo "ERROR: $*" >&2; exit 2; }

command -v docker >/dev/null 2>&1 || _die "docker CLI not available"
docker inspect -f '{{.State.Running}}' "$LIVE_CONTAINER" >/dev/null 2>&1 \
  || _die "live container $LIVE_CONTAINER not running"
docker image inspect "$PG_IMAGE" >/dev/null 2>&1 \
  || _die "image $PG_IMAGE not present (docker compose build postgres)"
[[ -d "$INIT_DIR" ]] || _die "init dir $INIT_DIR not found"

# Canonical per-table column signature. ARRAY_AGG over information_schema.columns
# ordered by ordinal so a reorder is caught too. type+nullable+default included.
_sig_sql() {
  local t="$1"
  cat <<SQL
SELECT ordinal_position || '|' || column_name || '|' || data_type || '|' ||
       is_nullable || '|' || COALESCE(column_default, '')
FROM information_schema.columns
WHERE table_schema='public' AND table_name='${t}'
ORDER BY ordinal_position;
SQL
}

# ── bring up a throwaway fresh-initdb cluster = the NEW schema ────────────────
THROWAWAY="nt-rearm-coldiff-$$-$RANDOM"
cleanup() { docker rm -f "$THROWAWAY" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker rm -f "$THROWAWAY" >/dev/null 2>&1 || true

echo "==> starting throwaway fresh-initdb cluster ($THROWAWAY) from $INIT_DIR"
# Env MUST match the init files' assumptions (POSTGRES_USER=nt_trading_ops is the
# role 00_cluster_config.sql ALTERs) — mirrors tests/test_initdb_replay.py.
docker run -d --name "$THROWAWAY" \
  -e POSTGRES_DB=nt_trading \
  -e POSTGRES_USER=nt_trading_ops \
  -e POSTGRES_PASSWORD=coldiff-gate \
  -e PGDATA=/var/lib/postgresql/data/pgdata \
  -v "$INIT_DIR:/docker-entrypoint-initdb.d:ro" \
  "$PG_IMAGE" postgres -c wal_level=replica >/dev/null \
  || _die "failed to start throwaway cluster"

# The entrypoint runs init scripts against a TEMP server, then restarts — so wait
# for the init-complete marker AND a ready real server, or detect an init abort.
_INIT_DONE_MARKER="PostgreSQL init process complete"
for _ in $(seq 1 90); do
  if [[ "$(docker inspect -f '{{.State.Status}}' "$THROWAWAY" 2>/dev/null)" == "exited" ]]; then
    echo "---- throwaway init log (tail) ----" >&2
    docker logs "$THROWAWAY" 2>&1 | tail -30 >&2
    _die "throwaway cluster exited during init (fresh initdb did not complete)"
  fi
  if docker logs "$THROWAWAY" 2>&1 | grep -q "$_INIT_DONE_MARKER" \
     && docker exec "$THROWAWAY" pg_isready -U nt_trading_ops -d nt_trading >/dev/null 2>&1; then
    ready=1; break
  fi
  sleep 1
done
[[ "${ready:-0}" == "1" ]] || _die "throwaway cluster did not become ready in 90s"

# ── per-table diff: live vs fresh ────────────────────────────────────────────
drift=0
for t in "${TABLES[@]}"; do
  live_sig="$(docker exec -i "$LIVE_CONTAINER" psql -U postgres -d "$LIVE_DB" -tA -c "$(_sig_sql "$t")")" \
    || _die "failed to read live signature for $t"
  new_sig="$(docker exec -i "$THROWAWAY" psql -U nt_trading_ops -d nt_trading -tA -c "$(_sig_sql "$t")")" \
    || _die "failed to read fresh signature for $t"

  if [[ -z "$live_sig" ]]; then echo "DRIFT  $t — MISSING in LIVE DB"; drift=1; continue; fi
  if [[ -z "$new_sig"  ]]; then echo "DRIFT  $t — MISSING in fresh-init schema"; drift=1; continue; fi

  if [[ "$live_sig" == "$new_sig" ]]; then
    n="$(echo "$live_sig" | grep -c '|')"
    echo "OK     $t — $n columns identical (live == fresh)"
  else
    echo "DRIFT  $t — column layout differs (ordinal|name|type|nullable|default):"
    diff <(echo "$live_sig") <(echo "$new_sig") | sed 's/^/         /' || true
    drift=1
  fi
done

echo
if [[ "$drift" -ne 0 ]]; then
  echo "RESULT: DRIFT DETECTED — DO NOT carry data until resolved (P-5 / edge F10 BLOCK)."
  exit 1
fi
echo "RESULT: all ${#TABLES[@]} carried tables column-identical — carry is safe (P-5 PASS)."
exit 0
