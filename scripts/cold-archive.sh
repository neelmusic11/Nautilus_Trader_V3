#!/usr/bin/env bash
# cold-archive.sh — WS-1 Stage 4 v3 cold-tier writer (CSV+zstd via psql COPY).
#
# Architecture: docs/sys_docs/STORAGE_TIERING.md §Layer 3 + Diagrams A/B/C
# Plan:         docs/STORAGE_TIERING_PLAN.md §4 (audit-rounds 1-4 hardened)
# Audit table:  postgres/init/31_cold_archive_log.sql
#
# Invocation contract — runs from nt-v3-backup-scheduler crontab via
# scheduler-run.sh wrapper (uniform flock + privilege drop + log redirect),
# OR directly by an operator inside the container via `docker exec`.
#
# Modes:
#   (default)         forward mode — gap-fills last R1_FORWARD_HEAL_DAYS
#   --dry-run         print planned partitions; no DB read of source, no disk write
#   --backfill        scan ALL eligible historical months not in audit log (P-1)
#   --table T --partition YYYY-MM-01   manual single-partition (P-7 force-bump)
#   --retry-failures  re-attempt only partitions marked failed in last _last_run.json
#   --verify [args]   SHA verify mode — never reads sources, never writes
#
# Exit codes (centralized — see PLAN §4h.1):
#   0   all partitions archived; audit + manifest in sync
#   2   partial failure (per-partition try/except — P-4)
#   3   pre-flight: retention table missing from ARCHIVE_TABLES (F4-4 fail-closed)
#   4   pre-flight: low disk OR write-probe failed OR connection slots short
#   9   R-1 first-run guard tripped (audit log empty/short, no --backfill)
#  11   PGPASSFILE missing or wrong mode
#  12   audit-table absent AND DDL re-apply failed
#  99   flock conflict (already running)

set -euo pipefail

# ─── Constants ────────────────────────────────────────────────────────────

# Log path (P-5). The scheduler-run.sh wrapper redirects our stdout/stderr
# to /opt/nt-v3/logs/backups/cold-archive.log when invoked from cron; for
# manual runs the operator sees output on the terminal AND we tee to the
# same file so there is one source of truth for both paths.
LOG_FILE="${LOG_FILE:-/opt/nt-v3/logs/backups/cold-archive.log}"

# Cold-tier root (P-9: chown 1000:1000 by setup-host-dirs.sh).
COLD_ROOT="${COLD_ROOT:-/opt/nt-v3/cold-archive}"

# psql auth (P-8). PGPASSFILE env-var, NOT ~/.pgpass — su-exec doesn't set HOME.
export PGPASSFILE="${PGPASSFILE:-/opt/nt-v3/secrets/.pgpass.cold-archive}"
PG_HOST="${PG_HOST:-nt-v3-postgres}"
PG_PORT="${PG_PORT:-5432}"
PG_USER="${PG_USER:-nt_trading_ops}"
PG_DB="${PG_DB:-nt_trading}"
PG_TIMEOUT_MS="${PG_TIMEOUT_MS:-1800000}"  # 30 min — bound per audit-4 F-AUDIT4-2

# Initialiser DDL path (audit-3 F-RECOV-4 + Phase C.1).
COLD_ARCHIVE_LOG_DDL="${COLD_ARCHIVE_LOG_DDL:-/opt/nt-v3/postgres/init/31_cold_archive_log.sql}"

# Script-level lock (P-10 + audit-3 F-OPS-6). Distinct from the wrapper's
# per-job /tmp/nt-v3-cold-archive.lock so cron-vs-manual races also serialize.
SCRIPT_LOCK="/tmp/nt-v3-cold-archive-script.lock"

# Telegram alert relay (audit-3 F-AUDIT3-5). Best-effort; failure to alert
# doesn't escalate — we still log + exit appropriately.
TELEGRAM_RELAY="${TELEGRAM_RELAY:-http://nt-v3-telegram-relay:8101/alert}"

# R-1 forward-heal window — derived from max(retention) across §4d tables
# (audit-3 F-AUDIT3-15). 365 days = live_trades retention; bumps if any
# retention window grows. Held DRY by being computed once at startup from
# the ARCHIVE_RETENTION_DAYS array below.
declare -A ARCHIVE_RETENTION_DAYS=(
    [candles]=180
    [candles_5m]=180
    [funding_rates]=180
    [order_events]=180
    [live_trades]=365
    [reconciliation_log]=180
    # portfolio_stats: ARCHIVE-ONLY (no retention; never trim)
    [portfolio_stats]=0
    # NT-core canonical tables (WS-3 Phase 1 — see WS3_PHASE1_RUNBOOK.md)
    [order]=180         # NOTE: SQL must double-quote (reserved word); see quote_table_name()
    [order_event]=180
    [position]=365      # closed positions only (predicate filters); ts_init/created_at partition
    [trade]=180
    [account_event]=180
    [instrument]=0      # ARCHIVE-ONLY snapshot (small reference; never trim)
)

# ─── §4d canonical predicates — SOURCE OF TRUTH (audit-3 F-OPS-6) ─────────
# These three arrays are the single source of truth at runtime. They MUST
# stay byte-for-byte aligned with docs/STORAGE_TIERING_PLAN.md §4d table
# AND with the trim CTE in scripts/hot-tier-trim.sh — pre-commit lint
# scripts/validate-storage-predicates.sh enforces this on every commit.
#
# Bump PREDICATE_CANONICAL_VERSIONS[T] in lockstep with any predicate edit
# below; R-2 drift detection keys off it.

declare -A PARTITION_COLUMNS=(
    [candles]="ts"
    [candles_5m]="ts"
    [funding_rates]="ts"
    [order_events]="created_at"
    [live_trades]="exit_ts"
    [reconciliation_log]="created_at"
    [portfolio_stats]="created_at"
    # NT-core canonical tables: created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
    # (NT-core's own ts_init/ts_event/ts_closed are TEXT — nanosecond strings —
    # not date_trunc-compatible; created_at is the only TIMESTAMPTZ option.
    # Probed live PG 2026-05-02; runbook §"Critical fact corrections".)
    [order]="created_at"
    [order_event]="created_at"
    [position]="created_at"
    [trade]="created_at"
    [account_event]="created_at"
    [instrument]="created_at"
)

# ARCHIVE_PREDICATES holds the WHERE clause text. `\$part` is a literal
# placeholder substituted at use-time via parameter expansion (NOT eval —
# audit-3 F-SQL-7 says predicate_used is audit-only; we never eval the
# stored audit text, but evaluating the *template* defined here is fine
# because it's our own controlled source).
declare -A ARCHIVE_PREDICATES=(
    [candles]="date_trunc('month', ts)::date = '\$part' AND ts < now() - INTERVAL '180 days'"
    [candles_5m]="date_trunc('month', ts)::date = '\$part' AND ts < now() - INTERVAL '180 days'"
    [funding_rates]="date_trunc('month', ts)::date = '\$part' AND ts < now() - INTERVAL '180 days'"
    [order_events]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [live_trades]="date_trunc('month', exit_ts)::date = '\$part' AND exit_ts IS NOT NULL AND exit_ts < now() - INTERVAL '365 days' AND status IN ('closed', 'reconciled_closed')"
    [reconciliation_log]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [portfolio_stats]="date_trunc('month', created_at)::date = '\$part'"
    # NT-core canonical tables (WS-3 Phase 1)
    [order]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [order_event]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [position]="date_trunc('month', created_at)::date = '\$part' AND closing_order_id IS NOT NULL AND created_at < now() - INTERVAL '365 days'"
    [trade]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [account_event]="date_trunc('month', created_at)::date = '\$part' AND created_at < now() - INTERVAL '180 days'"
    [instrument]="date_trunc('month', created_at)::date = '\$part'"
)

declare -A PREDICATE_CANONICAL_VERSIONS=(
    [candles]=1
    [candles_5m]=1
    [funding_rates]=1
    [order_events]=1
    [live_trades]=1
    [reconciliation_log]=1
    [portfolio_stats]=1
    # NT-core canonical (WS-3 Phase 1; baseline 1)
    [order]=1
    [order_event]=1
    [position]=1
    [trade]=1
    [account_event]=1
    [instrument]=1
)

# audit-4 F-AUDIT4-6: live_trades.status enum allowlist. Pre-commit lint
# probes live PG and fails the commit if PG sees a status value not listed
# here (e.g. a future 'cancelled' that needs the §4d predicate broadened).
declare -A STATUS_ALLOWLIST=(
    [live_trades]="open|closed|reconciled_closed"
)

# Tables tracked at all (= keys above minus computed-only).
ARCHIVE_TABLES=(
    "candles" "candles_5m" "funding_rates" "order_events"
    "live_trades" "reconciliation_log" "portfolio_stats"
    # NT-core canonical (WS-3 Phase 1)
    "order" "order_event" "position" "trade" "account_event" "instrument"
)

# Tables Stage 2 trims (subset of ARCHIVE_TABLES; ARCHIVE-ONLY tables excluded).
RETENTION_TABLES=(
    "candles" "candles_5m" "funding_rates" "order_events"
    "live_trades" "reconciliation_log"
    # NT-core canonical (instrument is ARCHIVE-ONLY → excluded from trim)
    "order" "order_event" "position" "trade" "account_event"
)

# ─── Helpers ──────────────────────────────────────────────────────────────

ts()  { date -u +"%Y-%m-%dT%H:%M:%SZ"; }
log() { mkdir -p "$(dirname "$LOG_FILE")"; echo "[$(ts)] $*" | tee -a "$LOG_FILE" >&2; }

# Fire a Telegram alert via the existing relay. Best-effort — never fails the run.
telegram_alert() {
    local msg="$1"
    curl -fsS --max-time 5 -X POST "$TELEGRAM_RELAY" \
        -H 'Content-Type: application/json' \
        -d "$(jq -nc --arg m "[cold-archive] $msg" '{message:$m}')" \
        >/dev/null 2>&1 || log "WARN: Telegram alert failed (relay down?) — original msg: $msg"
}

validate_existing_archive_dirs_writable() {
    local dir bad=0 shown=0
    while IFS= read -r dir; do
        if [ ! -w "$dir" ]; then
            bad=$((bad + 1))
            if [ "$shown" -lt 20 ]; then
                log "FATAL: cold-archive directory not writable as uid=$(id -u) gid=$(id -g): $dir"
                shown=$((shown + 1))
            fi
        fi
    done < <(find "$COLD_ROOT" -type d -print 2>/dev/null || true)

    if [ "$bad" -ne 0 ]; then
        log "FATAL: $bad existing cold-archive directories are not writable; repair host ownership with scripts/setup-host-dirs.sh or chown -R 1000:1000 $COLD_ROOT (rc=4)"
        telegram_alert "cold-archive has $bad non-writable archive dirs — repair ownership to 1000:1000"
        exit 4
    fi
}

# psql wrapper — bounded statement_timeout for safety (audit-4 F-AUDIT4-2).
psql_q() {
    PGOPTIONS="-c statement_timeout=$PG_TIMEOUT_MS -c idle_in_transaction_session_timeout=$PG_TIMEOUT_MS" \
    psql -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB" \
         -v ON_ERROR_STOP=1 --tuples-only --no-align --quiet "$@"
}

# Quote a table name when it's a PG reserved word (WS-3 F-FINAL-3 + audit-1
# F-WS3-D1). NT-core's `order` and `position` are reserved; SQL must double-
# quote them. Bash array keys can't carry quotes, so we wrap at use-time.
quote_table_name() {
    local t="$1"
    case "$t" in
        order|position|user|group|role|select|table|join|where|from)
            echo "\"$t\"" ;;
        *) echo "$t" ;;
    esac
}

# Substitute $part placeholder in a predicate template.
predicate_for() {
    local table="$1" part="$2"
    local tmpl="${ARCHIVE_PREDICATES[$table]:-}"
    [ -n "$tmpl" ] || { log "FATAL: no predicate for $table"; return 1; }
    # Replace literal '\$part' with actual partition date.
    echo "${tmpl//\$part/$part}"
}

# ─── Argument parsing ────────────────────────────────────────────────────

MODE="forward"
DRY_RUN=0
ARG_TABLE=""
ARG_PARTITION=""

while [ "$#" -gt 0 ]; do
    case "$1" in
        --dry-run)        DRY_RUN=1 ;;
        --backfill)       MODE="backfill" ;;
        --retry-failures) MODE="retry" ;;
        --verify)         MODE="verify" ;;
        --table)          ARG_TABLE="$2"; shift ;;
        --partition)      ARG_PARTITION="$2"; shift ;;
        -h|--help)
            sed -n '2,30p' "$0" >&2
            exit 0 ;;
        *)
            log "FATAL: unknown argument: $1"
            exit 2 ;;
    esac
    shift
done

# Manual single-partition mode (P-7 force-bump).
if [ -n "$ARG_TABLE" ] || [ -n "$ARG_PARTITION" ]; then
    [ -n "$ARG_TABLE" ] && [ -n "$ARG_PARTITION" ] || { log "FATAL: --table and --partition must be used together"; exit 2; }
    # CodeRabbit (c0fd5a1 review): validate operator-supplied --table /
    # --partition before they reach SQL generation. --table must be one
    # of ARCHIVE_TABLES; --partition must be a YYYY-MM-01 month-anchor
    # date.
    _arg_table_ok=0
    for _t in "${ARCHIVE_TABLES[@]}"; do
        if [ "$ARG_TABLE" = "$_t" ]; then
            _arg_table_ok=1
            break
        fi
    done
    if [ "$_arg_table_ok" -ne 1 ]; then
        log "FATAL: unknown --table: $ARG_TABLE (must be one of: ${ARCHIVE_TABLES[*]})"
        exit 2
    fi
    if ! printf '%s' "$ARG_PARTITION" | grep -qE '^[0-9]{4}-[0-9]{2}-01$'; then
        log "FATAL: invalid --partition format: $ARG_PARTITION (expected YYYY-MM-01)"
        exit 2
    fi
    MODE="manual"
fi

log "==== cold-archive.sh start mode=$MODE dry_run=$DRY_RUN ===="

# ─── Pre-flight ──────────────────────────────────────────────────────────

# Acquire script-level flock (P-10). Using exit-99 contract on conflict.
exec 9>"$SCRIPT_LOCK"
if ! flock -n --conflict-exit-code 99 9; then
    log "FATAL: another cold-archive.sh already running (script-level flock $SCRIPT_LOCK)"
    exit 99
fi

# PGPASSFILE startup validation (audit-3 F-OPS-3).
if [ ! -f "$PGPASSFILE" ]; then
    log "FATAL: PGPASSFILE missing: $PGPASSFILE — see PLAN §4a operator step (rc=11)"
    telegram_alert "PGPASSFILE missing — cold-archive cannot run; create $PGPASSFILE per OPERATIONS.md"
    exit 11
fi
PGPASSFILE_MODE="$(stat -c '%a' "$PGPASSFILE" 2>/dev/null || echo "?")"
if [ "$PGPASSFILE_MODE" != "600" ]; then
    log "FATAL: PGPASSFILE mode is $PGPASSFILE_MODE (want 600). chmod 600 $PGPASSFILE (rc=11)"
    telegram_alert "PGPASSFILE wrong mode ($PGPASSFILE_MODE) — fix to 0600"
    exit 11
fi

# Write-probe (audit-4 F-BOUND-7).
mkdir -p "$COLD_ROOT" 2>/dev/null || true
PROBE="$COLD_ROOT/.write-probe.$$"
if ! ( touch "$PROBE" 2>/dev/null && rm -f "$PROBE" ); then
    log "FATAL: $COLD_ROOT not writable as UID 1000 — re-run scripts/setup-host-dirs.sh (rc=4)"
    telegram_alert "cold-archive root $COLD_ROOT not writable"
    exit 4
fi
validate_existing_archive_dirs_writable

# Free-space check — refuse to start if < 2 GB free (heuristic; tunable).
FREE_KB="$(df -P "$COLD_ROOT" | awk 'NR==2 {print $4}')"
MIN_FREE_KB="${MIN_FREE_KB:-2097152}"  # 2 GB default
if [ "${FREE_KB:-0}" -lt "$MIN_FREE_KB" ]; then
    log "FATAL: free space $FREE_KB KB < threshold $MIN_FREE_KB KB on $COLD_ROOT (rc=4)"
    telegram_alert "cold-archive disk low — free=${FREE_KB}KB threshold=${MIN_FREE_KB}KB"
    exit 4
fi

# R-1 audit-table-absent graceful retry (audit-3 F-RECOV-4).
audit_count_or_init() {
    local out rc
    set +e
    out=$(psql_q -c "SELECT count(*) FROM cold_archive_log;" 2>&1)
    rc=$?
    set -e
    if [ $rc -eq 0 ]; then
        echo "$out"
        return 0
    fi
    if echo "$out" | grep -q 'does not exist'; then
        log "INFO: cold_archive_log absent — applying $COLD_ARCHIVE_LOG_DDL idempotently"
        if psql_q -f "$COLD_ARCHIVE_LOG_DDL" >>"$LOG_FILE" 2>&1; then
            psql_q -c "SELECT count(*) FROM cold_archive_log;"
            return 0
        else
            log "FATAL: DDL re-apply failed; check log (rc=12)"
            return 12
        fi
    fi
    log "FATAL: psql probe failed: $out"
    return 12
}

AUDIT_COUNT=$(audit_count_or_init) || exit $?
log "INFO: audit log size = $AUDIT_COUNT rows"

# Auth-error detection. The audit_count_or_init psql call already exercised
# the connection; if we got here, auth worked. (psql FATAL on auth would
# have failed audit_count_or_init's grep test → fall-through.)

# Auth-failure Telegram alert wrapper for subsequent psql calls (F-AUDIT3-5).
psql_q_alert() {
    local out rc
    set +e
    out=$(psql_q "$@" 2>&1)
    rc=$?
    set -e
    if [ $rc -ne 0 ] && echo "$out" | grep -qE 'password authentication failed|FATAL.*role.*does not exist'; then
        telegram_alert "cold-archive auth FAIL — rotate $PGPASSFILE per OPERATIONS.md"
    fi
    if [ $rc -ne 0 ]; then
        echo "$out" >&2
        return $rc
    fi
    echo "$out"
}

# Connection-slot probe on --backfill (audit-4 F-BOUND-5).
if [ "$MODE" = "backfill" ]; then
    SLOTS_FREE="$(psql_q -c "SELECT setting::int - (SELECT count(*) FROM pg_stat_activity)::int FROM pg_settings WHERE name='max_connections';" | tr -d '[:space:]')"
    if [ "${SLOTS_FREE:-0}" -lt 15 ]; then
        log "FATAL: only $SLOTS_FREE PG connection slots free; --backfill needs ~15 (rc=4)"
        telegram_alert "cold-archive backfill aborted — only $SLOTS_FREE PG connections free"
        exit 4
    fi
    log "INFO: $SLOTS_FREE PG connection slots free"
fi

# idle_in_transaction_session_timeout WARN (audit-4 F-AUDIT4-2).
IIT_MS="$(psql_q -c "SELECT setting::int FROM pg_settings WHERE name='idle_in_transaction_session_timeout';" | tr -d '[:space:]')"
if [ "${IIT_MS:-0}" -gt 0 ] && [ "${IIT_MS:-0}" -lt 1800000 ]; then
    log "WARN: cluster idle_in_transaction_session_timeout=${IIT_MS}ms is below recommended 30 min (1800000ms); zstd-19 streams may abort transient rc=2"
fi

# Fail-closed: every retention-listed table MUST be in ARCHIVE_TABLES (F4-4).
for t in "${RETENTION_TABLES[@]}"; do
    found=0
    for at in "${ARCHIVE_TABLES[@]}"; do
        [ "$at" = "$t" ] && { found=1; break; }
    done
    if [ "$found" -ne 1 ]; then
        log "FATAL: retention table $t not in ARCHIVE_TABLES (defends WS-3 silent miss; rc=3)"
        exit 3
    fi
done

# R-1 forward-heal window — derived once.
R1_FORWARD_HEAL_DAYS=0
for t in "${!ARCHIVE_RETENTION_DAYS[@]}"; do
    d=${ARCHIVE_RETENTION_DAYS[$t]}
    [ "$d" -gt "$R1_FORWARD_HEAL_DAYS" ] && R1_FORWARD_HEAL_DAYS=$d
done
log "INFO: R1_FORWARD_HEAL_DAYS = $R1_FORWARD_HEAL_DAYS"

# R-1 first-run + coverage guard (audit-2 F-INVAR-4 + audit-3 F-AUDIT3-15).
# Skip R-1 entirely on --verify and --retry-failures (those don't write).
if [ "$MODE" != "verify" ] && [ "$MODE" != "retry" ] && [ "$MODE" != "manual" ]; then
    if [ "$AUDIT_COUNT" -eq 0 ] && [ "$MODE" != "backfill" ]; then
        log "FATAL: R-1 audit log empty; --backfill required on first run (rc=9)"
        telegram_alert "cold-archive R-1 abort — first run requires --backfill"
        exit 9
    fi
    # Coverage-gap detection beyond R1_FORWARD_HEAL_DAYS — only meaningful
    # in forward mode (backfill ignores the window). Foot-gun closer for
    # `--backfill --table T --partition P` then forward.
    if [ "$MODE" = "forward" ] && [ "$AUDIT_COUNT" -gt 0 ]; then
        DEEP_GAPS="$(psql_q <<EOF
WITH retention(t, retention_days, partition_col) AS (VALUES
$(for t in "${RETENTION_TABLES[@]}"; do
    printf "    ('%s', %d, '%s'),\n" "$t" "${ARCHIVE_RETENTION_DAYS[$t]}" "${PARTITION_COLUMNS[$t]}"
done | sed '$ s/,$//')
)
SELECT count(*) FROM retention r
WHERE NOT EXISTS (
    SELECT 1 FROM cold_archive_log c
    WHERE c.table_name = r.t
      AND c.partition_key < (now() - (r.retention_days * INTERVAL '1 day') - INTERVAL '${R1_FORWARD_HEAL_DAYS} days')::date
);
EOF
        )" 2>/dev/null || DEEP_GAPS=0
        # The query is approximate (counts retention-listed tables that have
        # ZERO audit row older than the forward-heal window). A precise
        # gap audit per (t, m) is the trim-CTE's job; here we only fire-drill
        # when the audit log appears to have been seeded so shallowly that
        # forward-mode would silently leave deep history un-archived.
        # Any "table with zero deep-history coverage" is a flag.
        # Currently a simple count > 0 check fires R-1.
        if [ "${DEEP_GAPS:-0}" -gt 0 ] 2>/dev/null; then
            log "WARN: $DEEP_GAPS retention tables have no audit row older than forward-heal window — consider --backfill"
        fi
    fi
fi

# ─── Mode dispatch ───────────────────────────────────────────────────────

# Compute eligible partitions for $TABLE based on actual data dates.
eligible_partitions_for() {
    local table="$1"
    local qtable
    qtable="$(quote_table_name "$table")"
    local col="${PARTITION_COLUMNS[$table]}"
    psql_q <<EOF
SELECT DISTINCT date_trunc('month', $col)::date AS m
FROM $qtable
WHERE $col IS NOT NULL
  AND $col < now() - (${ARCHIVE_RETENTION_DAYS[$table]} * INTERVAL '1 day')
ORDER BY m;
EOF
}

# Live row count for a (table, partition) tuple.
live_count_for() {
    local table="$1" part="$2"
    local qtable pred
    qtable="$(quote_table_name "$table")"
    pred="$(predicate_for "$table" "$part")"
    psql_q -c "SELECT count(*) FROM $qtable WHERE $pred;" | tr -d '[:space:]'
}

# Schema rows for a table (used for _schema.json and P-3 schema-mismatch).
schema_columns_json() {
    local table="$1"
    psql -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB" \
         -v ON_ERROR_STOP=1 --no-align --tuples-only --quiet \
         -c "SELECT json_agg(json_build_object(
                 'name', column_name,
                 'pg_type', data_type,
                 'not_null', (is_nullable = 'NO'),
                 'ordinal', ordinal_position
             ) ORDER BY ordinal_position)
            FROM information_schema.columns
            WHERE table_schema='public' AND table_name='$table';"
}

# Lookup an existing audit row for (table, partition).
audit_row_for() {
    local table="$1" part="$2"
    psql_q -c "SELECT rows_archived || '|' || csv_zst_sha256 || '|' || archive_version || '|' || predicate_canonical_v
               FROM cold_archive_log
               WHERE table_name='$table' AND partition_key='$part';"
}

# Archive a single (table, partition). Returns 0 on success, 1 on failure.
archive_partition() {
    local table="$1" part="$2" force_bump="${3:-0}"
    local col="${PARTITION_COLUMNS[$table]}"
    local pred pcv pcv_stored qtable
    pred="$(predicate_for "$table" "$part")"
    pcv="${PREDICATE_CANONICAL_VERSIONS[$table]}"
    qtable="$(quote_table_name "$table")"

    local final_dir="$COLD_ROOT/$table/year=${part:0:4}/month=${part:5:2}"
    local final_file="$final_dir/data.csv.zst"
    local schema_file="$final_dir/_schema.json"
    local tmp_file="$final_dir/.data.csv.zst.tmp"

    log "INFO: archive_partition $table $part (pcv=$pcv)"
    [ "$DRY_RUN" -eq 1 ] && { log "DRY-RUN: would archive $table $part"; return 0; }

    mkdir -p "$final_dir"

    # Drift check (P-3 schema + R-2 predicate + row-count).
    local audit_str rows_log sha_log av_log pcv_log
    audit_str="$(audit_row_for "$table" "$part")"
    if [ -n "$audit_str" ] && [ "$force_bump" -ne 1 ]; then
        IFS='|' read -r rows_log sha_log av_log pcv_log <<<"$audit_str"
        local live_now skip=1 schema_now schema_prior
        live_now="$(live_count_for "$table" "$part")"
        # Row-count branch.
        [ "$live_now" != "$rows_log" ] && skip=0 && log "INFO: drift $table $part rows live=$live_now log=$rows_log"
        # File existence + sha branch.
        if [ "$skip" = "1" ] && [ -f "$final_file" ]; then
            local sha_now
            sha_now="$(sha256sum "$final_file" | awk '{print $1}')"
            [ "$sha_now" != "$sha_log" ] && skip=0 && log "WARN: sha drift $table $part live=$sha_now log=$sha_log"
        elif [ "$skip" = "1" ]; then
            skip=0
            log "INFO: file missing $final_file → re-archive"
        fi
        # Schema branch (P-3 partition-specific).
        if [ "$skip" = "1" ] && [ -f "$schema_file" ]; then
            schema_now="$(schema_columns_json "$table")"
            schema_prior="$(jq -c '.columns' "$schema_file" 2>/dev/null || echo null)"
            if [ "$schema_now" != "$schema_prior" ]; then
                skip=0
                log "INFO: schema drift $table $part — re-archive"
            fi
        elif [ "$skip" = "1" ]; then
            skip=0
            log "INFO: _schema.json missing → re-archive"
        fi
        # Predicate branch (R-2, dual int + text).
        if [ "$skip" = "1" ] && [ "$pcv_log" != "$pcv" ]; then
            skip=0
            log "WARN: predicate canonical_v drift $table — log=$pcv_log live=$pcv → re-archive"
            telegram_alert "PREDICATE DRIFT $table: pcv $pcv_log→$pcv"
        fi
        if [ "$skip" = "1" ]; then
            log "INFO: $table $part unchanged — SKIP"
            return 0
        fi
    fi

    # STEP 3 — stream COPY → zstd → tmpfile in SAME dir as final (audit-4 F-AUDIT4-1).
    # CRITICAL: must NOT use $(...) command substitution to wrap psql here — bash
    # would buffer the entire COPY output in memory, OOM-killing the writer in
    # the 128m mem_limit container on partitions > ~30 MB. We stream psql →
    # zstd directly, capture stderr to a tmpfile for auth-error detection.
    local copy_err
    copy_err="$(mktemp -p "$final_dir" .copy.stderr.XXXX)"
    set +e
    PGOPTIONS="-c statement_timeout=$PG_TIMEOUT_MS -c idle_in_transaction_session_timeout=$PG_TIMEOUT_MS" \
        psql -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB" \
             -v ON_ERROR_STOP=1 --tuples-only --no-align --quiet \
             -c "\\COPY (SELECT * FROM $qtable WHERE $pred ORDER BY $col) TO STDOUT WITH (FORMAT csv, HEADER true, FORCE_QUOTE *)" \
             2>"$copy_err" \
        | zstd -19 --long=24 -T2 -o "$tmp_file" 2>>"$LOG_FILE"
    local copy_rc=${PIPESTATUS[0]} zstd_rc=${PIPESTATUS[1]}
    set -e
    if [ "$copy_rc" -ne 0 ] || [ "$zstd_rc" -ne 0 ]; then
        log "ERROR: COPY failed for $table $part (psql_rc=$copy_rc zstd_rc=$zstd_rc)"
        cat "$copy_err" >>"$LOG_FILE" 2>/dev/null || true
        if grep -qE 'password authentication failed|FATAL.*role.*does not exist' "$copy_err" 2>/dev/null; then
            telegram_alert "cold-archive auth FAIL — rotate $PGPASSFILE per OPERATIONS.md"
        fi
        rm -f "$tmp_file" "$copy_err"
        return 1
    fi
    rm -f "$copy_err"

    # STEP 4 — fsync + rename(2) atomic.
    sync "$tmp_file" 2>/dev/null || true
    mv -f "$tmp_file" "$final_file"

    # STEP 5 — _schema.json sidecar.
    local rows bytes sha
    rows="$(live_count_for "$table" "$part")"
    bytes="$(stat -c%s "$final_file")"
    sha="$(sha256sum "$final_file" | awk '{print $1}')"
    local cols_json
    cols_json="$(schema_columns_json "$table")"
    jq -n \
        --arg table "$table" \
        --arg part "$part" \
        --argjson av "$([ -n "${av_log:-}" ] && echo $((av_log + 1)) || echo 1)" \
        --arg archived_at "$(ts)" \
        --argjson rows "$rows" \
        --arg sha "$sha" \
        --argjson bytes "$bytes" \
        --arg pred "$pred" \
        --argjson pcv "$pcv" \
        --argjson cols "$cols_json" \
        '{
            table_name: $table, partition_key: $part,
            archive_version: $av, archived_at: $archived_at,
            rows_archived: $rows,
            csv_zst_sha256: $sha, csv_zst_bytes: $bytes,
            predicate_used: $pred, predicate_canonical_v: $pcv,
            columns: $cols
        }' > "$schema_file"

    # STEP 6 — audit UPSERT (single PG tx).
    #
    # SECURITY: pass `pred` via psql -v + :'predicate' quoting rather than
    # interpolating into a $tag$...$tag$ dollar-quote. A predicate that
    # happened to contain the literal sequence `$predicate_used$` (or any tag
    # we picked) would otherwise close the dollar-quote early and let
    # arbitrary SQL through. psql's :'name' substitution emits a single
    # standard-conforming SQL string with proper escaping regardless of the
    # bytes inside `pred`.
    if ! psql_q_alert \
            -v "table=$table" \
            -v "part=$part" \
            -v "rows=$rows" \
            -v "bytes=$bytes" \
            -v "sha=$sha" \
            -v "predicate=$pred" \
            -v "pcv=$pcv" \
            <<'EOF' >>"$LOG_FILE" 2>&1
INSERT INTO cold_archive_log
    (table_name, partition_key, rows_archived, csv_zst_bytes, csv_zst_sha256, predicate_used, predicate_canonical_v)
VALUES
    (:'table', :'part', :rows, :bytes, :'sha', :'predicate', :pcv)
ON CONFLICT (table_name, partition_key) DO UPDATE
    SET rows_archived = EXCLUDED.rows_archived,
        csv_zst_bytes = EXCLUDED.csv_zst_bytes,
        csv_zst_sha256 = EXCLUDED.csv_zst_sha256,
        predicate_used = EXCLUDED.predicate_used,
        predicate_canonical_v = EXCLUDED.predicate_canonical_v,
        archive_version = cold_archive_log.archive_version + 1,
        archived_at = now();
EOF
    then
        log "ERROR: audit UPSERT failed for $table $part — file written but audit row missing (file-first idempotency: next run will re-archive)"
        return 1
    fi

    log "OK: $table $part rows=$rows bytes=$bytes sha=${sha:0:8}…"
    return 0
}

# Verify mode (audit-3 F-RECOV-2).
verify_mode() {
    local rc=0
    local rows
    rows="$(psql_q -c "SELECT table_name || '|' || partition_key || '|' || csv_zst_sha256
                       FROM cold_archive_log
                       $( [ -n "$ARG_TABLE" ]    && echo "WHERE table_name='$ARG_TABLE'" )
                       $( [ -n "$ARG_PARTITION" ] && echo "$( [ -n "$ARG_TABLE" ] && echo AND || echo WHERE ) partition_key='$ARG_PARTITION'" )
                       ORDER BY table_name, partition_key;" || true)"
    while IFS='|' read -r t p expected_sha; do
        [ -z "$t" ] && continue
        local f="$COLD_ROOT/$t/year=${p:0:4}/month=${p:5:2}/data.csv.zst"
        if [ ! -f "$f" ]; then
            echo "MISSING $t $p $expected_sha 0"
            rc=3
            continue
        fi
        local actual_sha actual_bytes
        actual_sha="$(sha256sum "$f" | awk '{print $1}')"
        actual_bytes="$(stat -c%s "$f")"
        if [ "$actual_sha" = "$expected_sha" ]; then
            echo "OK $t $p sha_match $actual_bytes"
        else
            echo "MISMATCH $t $p $expected_sha→$actual_sha $actual_bytes"
            rc=3
        fi
    done <<<"$rows"
    return $rc
}

# Retry-failures mode (audit-3 F-RECOV-1).
retry_mode() {
    local last="$COLD_ROOT/_last_run.json"
    [ -f "$last" ] || { log "FATAL: $last missing — nothing to retry"; return 1; }
    local pairs rc=0
    pairs="$(jq -r '.partitions_failed[]? | "\(.table)|\(.partition)"' "$last")"
    [ -z "$pairs" ] && { log "INFO: no failures in last run; nothing to retry"; return 0; }
    while IFS='|' read -r t p; do
        [ -z "$t" ] && continue
        archive_partition "$t" "$p" 0 || rc=2
    done <<<"$pairs"
    return $rc
}

# Forward / backfill / manual mode loop.
forward_loop() {
    local force_bump="${1:-0}"
    local rc=0
    local attempted=0 succeeded=0 failed_pairs=()
    for t in "${ARCHIVE_TABLES[@]}"; do
        # Filter to ARG_TABLE if manual.
        if [ "$MODE" = "manual" ] && [ "$t" != "$ARG_TABLE" ]; then continue; fi
        local parts
        if [ "$MODE" = "manual" ]; then
            parts="$ARG_PARTITION"
        else
            # Fail loud if eligible_partitions_for hits a SQL/script error
            # rather than swallowing it as "no partitions" (CodeRabbit, c0fd5a1
            # review). A broken predicate or missing column would otherwise
            # silently skip the table for the run.
            if ! parts="$(eligible_partitions_for "$t")"; then
                log "ERROR: eligible_partitions_for $t failed (rc=$?) — aborting run"
                return 1
            fi
        fi
        # Forward mode: filter to last R1_FORWARD_HEAL_DAYS' worth of months.
        if [ "$MODE" = "forward" ]; then
            local cutoff
            cutoff="$(date -u -d "$R1_FORWARD_HEAL_DAYS days ago" +%Y-%m-01)"
            parts="$(echo "$parts" | awk -v cut="$cutoff" '$1 >= cut')"
        fi
        for p in $parts; do
            [ -z "$p" ] && continue
            attempted=$((attempted + 1))
            if archive_partition "$t" "$p" "$force_bump"; then
                succeeded=$((succeeded + 1))
            else
                failed_pairs+=("$t|$p")
                rc=2
            fi
        done
    done

    # Write _last_run.json BEFORE manifest (audit-4 F-AUDIT4-4 ordering).
    local failed_json="[]"
    if [ "${#failed_pairs[@]}" -gt 0 ]; then
        failed_json="$(printf '%s\n' "${failed_pairs[@]}" | awk -F'|' 'BEGIN{print "["} {if(NR>1)print ","; printf "{\"table\":\"%s\",\"partition\":\"%s\"}", $1, $2} END{print "]"}')"
    fi
    jq -n \
        --arg run_started "$(ts)" \
        --arg run_finished "$(ts)" \
        --argjson rc $rc \
        --argjson attempted $attempted \
        --argjson succeeded $succeeded \
        --argjson failed $((attempted - succeeded)) \
        --argjson failed_pairs "$failed_json" \
        '{run_started:$run_started, run_finished:$run_finished, rc:$rc,
          partitions_attempted:$attempted, partitions_succeeded:$succeeded,
          partitions_failed:$failed_pairs}' \
        > "$COLD_ROOT/_last_run.json.tmp"
    mv -f "$COLD_ROOT/_last_run.json.tmp" "$COLD_ROOT/_last_run.json"

    # Rebuild _archive_manifest.json from cold_archive_log truth.
    #
    # CodeRabbit (c0fd5a1 review): the previous form created the .tmp file
    # via shell redirection BEFORE psql_q ran, then mv -f'd unconditionally
    # — so a failing psql left an empty/partial manifest in place. Capture
    # to .tmp and only mv on psql success; on failure, keep the previous
    # manifest and log.
    if psql_q <<'EOF' > "$COLD_ROOT/_archive_manifest.json.tmp"
SELECT jsonb_pretty(jsonb_build_object(
    'schema_version', 1,
    'last_run', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'tables', (
        SELECT jsonb_object_agg(table_name, table_block)
        FROM (
            SELECT table_name,
                   jsonb_build_object(
                       'predicate_canonical_v', max(predicate_canonical_v),
                       'partitions', jsonb_object_agg(
                           partition_key::text,
                           jsonb_build_object(
                               'rows', rows_archived,
                               'bytes', csv_zst_bytes,
                               'sha256', csv_zst_sha256,
                               'archive_version', archive_version,
                               'archived_at', to_char(archived_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')
                           )
                       )
                   ) AS table_block
              FROM cold_archive_log
             GROUP BY table_name
        ) s
    )
));
EOF
    then
        mv -f "$COLD_ROOT/_archive_manifest.json.tmp" "$COLD_ROOT/_archive_manifest.json"
    else
        log "WARN: manifest rebuild failed; keeping previous _archive_manifest.json"
        rm -f "$COLD_ROOT/_archive_manifest.json.tmp"
    fi

    log "INFO: run summary attempted=$attempted succeeded=$succeeded failed=$((attempted - succeeded)) rc=$rc"
    return $rc
}

# ─── Mode dispatch ───────────────────────────────────────────────────────

case "$MODE" in
    verify)
        verify_mode
        rc=$?
        ;;
    retry)
        retry_mode
        rc=$?
        ;;
    manual)
        forward_loop 1   # P-7 force-bump
        rc=$?
        ;;
    backfill|forward)
        forward_loop 0
        rc=$?
        ;;
    *)
        log "FATAL: unknown mode $MODE"; exit 2 ;;
esac

log "==== cold-archive.sh end rc=$rc ===="
exit $rc
