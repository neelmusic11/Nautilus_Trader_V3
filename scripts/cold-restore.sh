#!/usr/bin/env bash
# cold-restore.sh — WS-1 Stage 4 v3 cold-tier reader (CSV+zstd → PG).
#
# Architecture: docs/sys_docs/STORAGE_TIERING.md §Layer 3 + Diagram B
# Plan:         docs/STORAGE_TIERING_PLAN.md §4e
#
# Usage:
#   cold-restore.sh --table NAME --from YYYY-MM-DD --to YYYY-MM-DD
#                   [--temp-only | --insert-into TARGET_TABLE]
#                   [--force] [--allow-schema-drift]
#
# Defaults: --temp-only if neither --temp-only nor --insert-into passed (P-6).
# Verify-before-destroy on the read side: SHA mismatch (rc=3), schema drift
# (rc=4 unless --allow-schema-drift), non-empty target (rc=5 unless --force),
# missing audit row (rc=6 unless --force).

set -euo pipefail

# ─── Constants (kept aligned with cold-archive.sh) ───────────────────────
COLD_ROOT="${COLD_ROOT:-/opt/nt-v3/cold-archive}"
export PGPASSFILE="${PGPASSFILE:-/opt/nt-v3/secrets/.pgpass.cold-archive}"
PG_HOST="${PG_HOST:-nt-v3-postgres}"
PG_PORT="${PG_PORT:-5432}"
PG_USER="${PG_USER:-nt_trading_ops}"
PG_DB="${PG_DB:-nt_trading}"

ts()  { date -u +"%Y-%m-%dT%H:%M:%SZ"; }
log() { echo "[$(ts)] $*" >&2; }

# Quote reserved-word table names (WS-3 F-FINAL-3). NT-core's `order`,
# `position` are reserved; SQL must double-quote. TEMP table names get a
# `_restored` suffix so they're never reserved, but INSERT_INTO targets
# may be reserved words depending on operator input.
quote_table_name() {
    local t="$1"
    case "$t" in
        order|position|user|group|role|select|table|join|where|from)
            echo "\"$t\"" ;;
        *) echo "$t" ;;
    esac
}

psql_q() {
    psql -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB" \
         -v ON_ERROR_STOP=1 --tuples-only --no-align --quiet "$@"
}

# ─── Argument parsing ────────────────────────────────────────────────────
TABLE=""
FROM=""
TO=""
TEMP_ONLY=0
INSERT_INTO=""
FORCE=0
ALLOW_SCHEMA_DRIFT=0

while [ "$#" -gt 0 ]; do
    case "$1" in
        --table)                TABLE="$2"; shift ;;
        --from)                 FROM="$2"; shift ;;
        --to)                   TO="$2"; shift ;;
        --temp-only)            TEMP_ONLY=1 ;;
        --insert-into)          INSERT_INTO="$2"; shift ;;
        --force)                FORCE=1 ;;
        --allow-schema-drift)   ALLOW_SCHEMA_DRIFT=1 ;;
        -h|--help)
            sed -n '2,15p' "$0" >&2; exit 0 ;;
        *) log "FATAL: unknown argument: $1"; exit 2 ;;
    esac
    shift
done

[ -n "$TABLE" ] && [ -n "$FROM" ] && [ -n "$TO" ] || {
    log "FATAL: --table, --from, --to are all required"
    exit 2
}

# P-6: default --temp-only if neither flag set; error if both set.
if [ "$TEMP_ONLY" -eq 1 ] && [ -n "$INSERT_INTO" ]; then
    log "FATAL: --temp-only and --insert-into are mutually exclusive"
    exit 2
fi
if [ "$TEMP_ONLY" -eq 0 ] && [ -z "$INSERT_INTO" ]; then
    TEMP_ONLY=1
fi

# Sanity: --insert-into must NOT target the source table itself.
if [ -n "$INSERT_INTO" ] && [ "$INSERT_INTO" = "$TABLE" ]; then
    log "FATAL: refusing to --insert-into the source table $TABLE (would corrupt live data)"
    exit 2
fi

# Identifier safety: --insert-into is operator-supplied and gets interpolated
# into SQL further down. Restrict it to the canonical PostgreSQL unquoted
# identifier shape (letter/underscore start, then alnum/underscore) so a
# malformed/malicious value can't break out of the identifier slot. This is
# stricter than quote_ident() (which would happily quote `"; DROP TABLE …"`)
# but matches every legitimate target table name in this repo.
if [ -n "$INSERT_INTO" ] && ! printf '%s' "$INSERT_INTO" | grep -qE '^[A-Za-z_][A-Za-z0-9_]*$'; then
    log "FATAL: --insert-into target '$INSERT_INTO' is not a valid plain identifier (rc=2)"
    exit 2
fi

log "==== cold-restore.sh start table=$TABLE from=$FROM to=$TO mode=$( [ "$TEMP_ONLY" -eq 1 ] && echo --temp-only || echo "--insert-into=$INSERT_INTO" ) ===="

# ─── Enumerate partitions in [FROM, TO] (monthly) ────────────────────────
PARTITIONS="$(psql_q -c "
    WITH months AS (
        SELECT generate_series(
            date_trunc('month', '$FROM'::date),
            date_trunc('month', '$TO'::date),
            INTERVAL '1 month'
        )::date AS m
    )
    SELECT m FROM months ORDER BY m;
")"

[ -z "$PARTITIONS" ] && { log "FATAL: no partitions in [$FROM, $TO]"; exit 2; }

# ─── Per-partition pre-flight (SHA verify before any read) ───────────────
declare -a VERIFIED_PARTS
for p in $PARTITIONS; do
    expected_sha="$(psql_q -c "SELECT csv_zst_sha256 FROM cold_archive_log
                               WHERE table_name='$TABLE' AND partition_key='$p';")"
    f="$COLD_ROOT/$TABLE/year=${p:0:4}/month=${p:5:2}/data.csv.zst"
    sf="$COLD_ROOT/$TABLE/year=${p:0:4}/month=${p:5:2}/_schema.json"
    if [ -z "$expected_sha" ]; then
        if [ "$FORCE" -ne 1 ]; then
            log "FATAL: cold_archive_log has no row for $TABLE $p (--force to skip SHA verify) (rc=6)"
            exit 6
        fi
        log "WARN: --force overrides missing audit row for $TABLE $p (no SHA verify)"
    else
        if [ ! -f "$f" ]; then
            log "FATAL: file missing $f (rc=3)"
            exit 3
        fi
        actual_sha="$(sha256sum "$f" | awk '{print $1}')"
        if [ "$actual_sha" != "$expected_sha" ]; then
            log "FATAL: SHA mismatch $TABLE $p expected=$expected_sha actual=$actual_sha"
            log "       (audit-2 F-BOUND-4: a sub-second window during concurrent re-archive can cause a transient mismatch — wait 1 minute and retry)"
            exit 3
        fi
    fi
    [ -f "$sf" ] || { log "FATAL: missing _schema.json sidecar at $sf (rc=4)"; exit 4; }
    VERIFIED_PARTS+=("$p")
    log "OK: SHA verified $TABLE $p"
done

# ─── Build CREATE TEMP TABLE DDL from _schema.json ───────────────────────
first_part="${VERIFIED_PARTS[0]}"
first_schema="$COLD_ROOT/$TABLE/year=${first_part:0:4}/month=${first_part:5:2}/_schema.json"

DDL_COLS="$(jq -r '.columns[] |
    "    \"" + .name + "\" " + .pg_type + (if .not_null then " NOT NULL" else "" end)
' "$first_schema" | paste -sd, -)"

TEMP_TABLE="${TABLE}_restored"

# ─── Schema-drift check (when --insert-into) ─────────────────────────────
if [ -n "$INSERT_INTO" ] && [ "$ALLOW_SCHEMA_DRIFT" -ne 1 ]; then
    log "INFO: comparing _schema.json column set to live $INSERT_INTO"
    SIDECAR_COLS="$(jq -r '.columns[] | .name + ":" + .pg_type' "$first_schema" | sort)"
    # Use information_schema.columns.udt_name (canonical PG type name, e.g.
    # "timestamptz", "int8", "numeric") to compare against the sidecar's
    # `pg_type` field, which is itself written from pg_type.typname (i.e. the
    # same identifier udt_name resolves to). Earlier code used `data_type`,
    # which yields the SQL-standard form ("timestamp with time zone",
    # "bigint", …) and never matched the sidecar — so every restore tripped
    # the drift check spuriously and required --allow-schema-drift.
    LIVE_COLS="$(psql_q -c "SELECT column_name || ':' || udt_name
                            FROM information_schema.columns
                            WHERE table_schema='public' AND table_name='$INSERT_INTO'
                            ORDER BY column_name;")"
    if [ "$SIDECAR_COLS" != "$LIVE_COLS" ]; then
        log "FATAL: schema drift between cold archive and $INSERT_INTO. Use --allow-schema-drift to override (rc=4)."
        diff <(echo "$SIDECAR_COLS") <(echo "$LIVE_COLS") || true
        exit 4
    fi
fi

# ─── --insert-into TARGET non-empty refusal (P-6 / F4-6) ─────────────────
if [ -n "$INSERT_INTO" ] && [ "$FORCE" -ne 1 ]; then
    cnt="$(psql_q -c "SELECT count(*) FROM $INSERT_INTO;" | tr -d '[:space:]')"
    if [ "${cnt:-0}" -gt 0 ]; then
        log "FATAL: --insert-into target $INSERT_INTO is non-empty (rows=$cnt). Use --force to override (rc=5)."
        exit 5
    fi
fi

# ─── Restore loop ────────────────────────────────────────────────────────
# Single psql session — TEMP table persists ON COMMIT PRESERVE ROWS.
# Build the COPY commands for each partition, then run them all in one session.

PSQL_SCRIPT="$(mktemp)"
trap 'rm -f "$PSQL_SCRIPT"' EXIT

{
    echo "-- cold-restore.sh generated SQL"
    echo "BEGIN;"
    echo "CREATE TEMP TABLE $TEMP_TABLE ($DDL_COLS) ON COMMIT PRESERVE ROWS;"
    for p in "${VERIFIED_PARTS[@]}"; do
        f="$COLD_ROOT/$TABLE/year=${p:0:4}/month=${p:5:2}/data.csv.zst"
        echo "\\COPY $TEMP_TABLE FROM PROGRAM 'zstd -dc $f' WITH (FORMAT csv, HEADER true);"
    done
    if [ -n "$INSERT_INTO" ]; then
        # Belt-and-braces: even though INSERT_INTO is regex-validated above,
        # delegate identifier quoting to PostgreSQL's quote_ident() via
        # format(%I) inside a DO block so the binding is authoritative
        # (handles every reserved word, never trusts the bash side).
        echo "DO \$cold_restore\$"
        echo "BEGIN"
        echo "  EXECUTE format('INSERT INTO %I SELECT * FROM %I', '$INSERT_INTO', '$TEMP_TABLE');"
        echo "END"
        echo "\$cold_restore\$;"
    fi
    # Report row count to stdout (for operator visibility).
    echo "SELECT count(*) AS restored_rows FROM $TEMP_TABLE;"
    echo "COMMIT;"
} > "$PSQL_SCRIPT"

log "INFO: executing restore SQL ($PSQL_SCRIPT)"

psql -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB" \
     -v ON_ERROR_STOP=1 -f "$PSQL_SCRIPT"

log "==== cold-restore.sh end rc=0 ===="
exit 0
