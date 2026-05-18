#!/usr/bin/env bash
# hot-tier-trim.sh — WS-1 Stage 2 hot-tier retention enforcer.
#
# Modes:
#   --dry-run             reports row counts; no DELETE
#   --real                runs verify-before-destroy CTE pre-flight; DELETEs only
#                         if every eligible (table, month) has matching coverage
#                         in cold_archive_log; aborts rc=10 otherwise
#   --force-skip-verify   --real but skip the CTE gate (manual-recovery only;
#                         logs SECURITY-level event)
#
# Architecture: docs/sys_docs/STORAGE_TIERING.md §Layer 1 + Diagram C
# Plan:         docs/STORAGE_TIERING_PLAN.md §4f verify-before-destroy contract
# Retention:    postgres/init/32_retention_policy.sql (comments only)
#
# Schedule: 05:30 UTC daily via nt-v3-backup-scheduler crontab — 3.5 h after
# cold-archive at 02:00 UTC. The gap is deliberate: a silent 02:00 UTC
# writer failure surfaces in /opt/nt-v3/logs/backups/cold-archive.log AND
# in 04:00 UTC backup-freshness-check Telegram alerts BEFORE trim's
# pre-flight queries the audit table.

set -euo pipefail

# Requires GNU coreutils (Linux). The `date -u -d '... days ago'` syntax is
# GNU-specific; on macOS/BSD use `date -u -j -v-Nd` instead. NT-V3 hosts are
# Linux-only per the deployment contract.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

MODE="${1:-}"

case "$MODE" in
    --dry-run|--real|--force-skip-verify)
        ;;
    --help|-h)
        cat <<EOF
hot-tier-trim.sh — WS-1 hot-tier retention enforcer.

USAGE:
  $0 --dry-run                # report what would be trimmed; no DELETE
  $0 --real                   # verify-before-destroy gated DELETE + VACUUM
  $0 --force-skip-verify      # --real with NO cold-archive coverage check
                              # (manual recovery ONLY — logs SECURITY event)

Pre-flight verify-before-destroy (--real):
  Runs §4f trim CTE, LEFT JOIN cold_archive_log. If any (table, month)
  partition has rows in the trim predicate but missing/short audit row,
  trim aborts with rc=10 and Telegram alert. Otherwise DELETE + VACUUM.

Retention summary:
  candles, candles_5m: > 365 d; funding_rates, order_events: > 180 d
  live_trades terminal-closed: > 365 d AND status IN ('closed', 'reconciled_closed')
  reconciliation_log: > 180 d
  portfolio_stats: NEVER (user override)
EOF
        exit 0
        ;;
    "")
        echo "ERROR: missing required argument. Use $0 --help" >&2
        exit 1
        ;;
    *)
        echo "ERROR: unknown mode: $MODE. Use $0 --help" >&2
        exit 1
        ;;
esac

# ----------------------------------------------------------------------------
# Dry-run mode: emit row counts that match each retention predicate.
# ----------------------------------------------------------------------------

PSQL_EXEC="docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading -tA"

run_query() {
    local label="$1"
    local query="$2"
    local count rc err tmp_err
    # Capture stderr separately so a failed psql invocation surfaces the real
    # error instead of being silently swallowed into "ERROR". On non-zero
    # exit we hard-fail the script — masking a query failure here could
    # under-report row counts and hide a real problem (broken DB, missing
    # table, auth failure) from cron operators.
    #
    # Use a tmpfile for stderr so we faithfully reflect psql's exit code.
    # Wrap the assignment in `if ... then ... else rc=$?` so `set -e` does
    # NOT abort the script when psql exits non-zero — the command in an
    # `if` condition is allowed to fail, and we want to surface the real
    # error message ourselves instead of dying silently.
    tmp_err=$(mktemp)
    if count=$($PSQL_EXEC -c "$query" 2>"$tmp_err"); then
        rc=0
    else
        rc=$?
    fi
    err=$(cat "$tmp_err")
    rm -f "$tmp_err"
    if [ "$rc" -ne 0 ]; then
        echo "ERROR: psql failed for label='${label}' (exit ${rc}):" >&2
        echo "  query: ${query}" >&2
        echo "  stderr: ${err}" >&2
        exit 1
    fi
    printf "  %-20s  would-trim: %s\n" "$label" "$count"
}

echo "=========================================="
echo "WS-1 Stage 2 hot-tier retention DRY-RUN"
echo "Date: $(date -u +'%Y-%m-%dT%H:%M:%SZ')"
echo "Mode: --dry-run (no DELETE issued)"
echo "=========================================="
echo
echo "Retention thresholds:"
echo "  180-day cutoff: $(date -u -d '180 days ago' +'%Y-%m-%d')"
echo "  365-day cutoff: $(date -u -d '365 days ago' +'%Y-%m-%d')"
echo

# ----------------------------------------------------------------------------
# Predicate text — keep byte-aligned with §4d / cold-archive.sh /
# §4f trim CTE. Pre-commit lint scripts/validate-storage-predicates.sh
# enforces this on every commit.
# ----------------------------------------------------------------------------
LIVE_TRADES_PREDICATE="exit_ts IS NOT NULL AND exit_ts < now() - INTERVAL '365 days' AND status IN ('closed', 'reconciled_closed')"

# WS-3 Phase 1: NT-core canonical tables. Note that `order` and `position` are
# PG reserved words and MUST be double-quoted in SQL — the inline use below
# already does that.
NT_POSITION_PREDICATE="closing_order_id IS NOT NULL AND created_at < now() - INTERVAL '365 days'"

if [ "$MODE" = "--dry-run" ]; then
    echo "Time-series tables (180-day retention):"
    run_query "candles"            "SELECT count(*) FROM candles WHERE ts < now() - INTERVAL '365 days';"
    run_query "candles_5m"         "SELECT count(*) FROM candles_5m WHERE ts < now() - INTERVAL '365 days';"
    run_query "funding_rates"      "SELECT count(*) FROM funding_rates WHERE ts < now() - INTERVAL '180 days';"
    run_query "order_events"       "SELECT count(*) FROM order_events WHERE created_at < now() - INTERVAL '180 days';"
    run_query "reconciliation_log" "SELECT count(*) FROM reconciliation_log WHERE created_at < now() - INTERVAL '180 days';"
    echo

    echo "NT-core canonical (WS-3 Phase 1; 180-day retention except position):"
    run_query 'nt_order'           'SELECT count(*) FROM "order" WHERE created_at < now() - INTERVAL $$180 days$$;'
    run_query "nt_order_event"     "SELECT count(*) FROM order_event WHERE created_at < now() - INTERVAL '180 days';"
    run_query 'nt_position (closed > 365d)' "SELECT count(*) FROM \"position\" WHERE $NT_POSITION_PREDICATE;"
    run_query "nt_trade"           "SELECT count(*) FROM trade WHERE created_at < now() - INTERVAL '180 days';"
    run_query "nt_account_event"   "SELECT count(*) FROM account_event WHERE created_at < now() - INTERVAL '180 days';"
    echo

    echo "Operational tables (longer or persistent retention):"
    run_query "live_trades (terminal-closed > 365d)"   "SELECT count(*) FROM live_trades WHERE $LIVE_TRADES_PREDICATE;"
    echo

    echo "Persistent (NEVER trimmed — user override + NT-core reference data):"
    echo "  portfolio_stats     would-trim: 0 (persistent)"
    echo "  instrument          would-trim: 0 (NT-core; reference; ARCHIVE-ONLY)"
    echo "  account/currency/strategy/client/trader/general/chain  would-trim: 0 (NT-core; no timestamp; not archived)"
    echo

    echo "Total table sizes (current):"
    $PSQL_EXEC -c "SELECT relname AS table, pg_size_pretty(pg_total_relation_size(relid)) AS size, n_live_tup AS rows FROM pg_stat_user_tables WHERE relname IN ('candles', 'candles_5m', 'funding_rates', 'order_events', 'live_trades', 'reconciliation_log', 'portfolio_stats', 'order', 'order_event', 'position', 'trade', 'account_event', 'instrument') ORDER BY pg_total_relation_size(relid) DESC;" 2>/dev/null

    echo
    echo "=========================================="
    echo "DRY-RUN COMPLETE — no rows deleted"
    echo "=========================================="
    exit 0
fi

# ----------------------------------------------------------------------------
# --real / --force-skip-verify: verify-before-destroy gate, then DELETE.
# ----------------------------------------------------------------------------

LOG_FILE="${LOG_FILE:-/opt/nt-v3/logs/backups/hot-tier-trim.log}"
TELEGRAM_RELAY="${TELEGRAM_RELAY:-http://nt-v3-telegram-relay:8101/alert}"

ts() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }
log() { mkdir -p "$(dirname "$LOG_FILE")"; echo "[$(ts)] $*" | tee -a "$LOG_FILE" >&2; }

telegram_alert() {
    local msg="$1"
    if command -v jq >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then
        curl -fsS --max-time 5 -X POST "$TELEGRAM_RELAY" \
            -H 'Content-Type: application/json' \
            -d "$(jq -nc --arg m "[hot-tier-trim] $msg" '{message:$m}')" \
            >/dev/null 2>&1 || log "WARN: Telegram alert failed (relay down?) — orig msg: $msg"
    fi
}

if [ "$MODE" = "--force-skip-verify" ]; then
    log "SECURITY: --force-skip-verify invoked — bypassing §4f cold-archive coverage gate. Proceeding to DELETE without verify-before-destroy."
    telegram_alert "SECURITY: hot-tier-trim --force-skip-verify ran (manual override)"
else
    # ─── §4f verify-before-destroy CTE pre-flight ──────────────────────
    log "INFO: running §4f verify-before-destroy CTE pre-flight"
    PREFLIGHT_OUT="$($PSQL_EXEC <<EOF
WITH eligible_months AS (
    SELECT 'candles' AS t,
           date_trunc('month', ts)::date AS m,
           count(*) AS live_count
      FROM candles
     WHERE ts < now() - INTERVAL '365 days'
     GROUP BY date_trunc('month', ts)

    UNION ALL
    SELECT 'candles_5m' AS t,
           date_trunc('month', ts)::date AS m,
           count(*) AS live_count
      FROM candles_5m
     WHERE ts < now() - INTERVAL '365 days'
     GROUP BY date_trunc('month', ts)

    UNION ALL
    SELECT 'funding_rates' AS t,
           date_trunc('month', ts)::date AS m,
           count(*) AS live_count
      FROM funding_rates
     WHERE ts < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', ts)

    UNION ALL
    SELECT 'order_events' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM order_events
     WHERE created_at < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', created_at)

    UNION ALL
    SELECT 'live_trades' AS t,
           date_trunc('month', exit_ts)::date AS m,
           count(*) AS live_count
      FROM live_trades
     WHERE $LIVE_TRADES_PREDICATE
     GROUP BY date_trunc('month', exit_ts)

    UNION ALL
    SELECT 'reconciliation_log' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM reconciliation_log
     WHERE created_at < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', created_at)

    -- WS-3 Phase 1 NT-core canonical tables. The audit-table key for these
    -- in cold_archive_log is the unquoted name (e.g. 'order', 'position'),
    -- but in the SQL we MUST double-quote the reserved words.
    UNION ALL
    SELECT 'order' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM "order"
     WHERE created_at < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', created_at)

    UNION ALL
    SELECT 'order_event' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM order_event
     WHERE created_at < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', created_at)

    UNION ALL
    SELECT 'position' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM "position"
     WHERE closing_order_id IS NOT NULL
       AND created_at < now() - INTERVAL '365 days'
     GROUP BY date_trunc('month', created_at)

    UNION ALL
    SELECT 'trade' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM trade
     WHERE created_at < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', created_at)

    UNION ALL
    SELECT 'account_event' AS t,
           date_trunc('month', created_at)::date AS m,
           count(*) AS live_count
      FROM account_event
     WHERE created_at < now() - INTERVAL '180 days'
     GROUP BY date_trunc('month', created_at)

    -- portfolio_stats: NEVER trim (user override) — deliberately omitted
    -- reconciliation_log: included above (180-day window per §4d D-5)
    -- instrument: NT-core ARCHIVE-ONLY; never trim
    -- account/currency/strategy/client/trader/general/chain: no timestamp; not archived/trimmed
)
SELECT e.t || '|' || e.m || '|' || e.live_count || '|' || COALESCE(c.rows_archived::text, 'NULL') || '|' || COALESCE(c.archive_version::text, 'NULL')
  FROM eligible_months e
  LEFT JOIN cold_archive_log c
    ON c.table_name = e.t
   AND c.partition_key = e.m
 WHERE c.rows_archived IS NULL
    OR c.rows_archived < e.live_count;
EOF
)"
    if [ -n "$PREFLIGHT_OUT" ]; then
        log "FATAL: §4f pre-flight returned $(echo "$PREFLIGHT_OUT" | wc -l) un/under-archived partitions:"
        echo "$PREFLIGHT_OUT" | tee -a "$LOG_FILE"
        telegram_alert "TRIM ABORTED: $(echo "$PREFLIGHT_OUT" | wc -l) partitions un/under-archived; see cold_archive_log; cold-archive may have failed at 02 Z (rc=10)"
        exit 10
    fi
    log "OK: §4f pre-flight returned 0 rows — coverage verified, proceeding to DELETE"
fi

# ─── DELETE + VACUUM ANALYZE ───────────────────────────────────────────
trim_table() {
    local label="$1" sql="$2"
    log "TRIM: $label"
    local rc=0
    $PSQL_EXEC -c "$sql" 2>&1 | tee -a "$LOG_FILE" || rc=$?
    if [ "$rc" -ne 0 ]; then
        log "ERROR: $label trim failed rc=$rc"
        return $rc
    fi
}

log "==== hot-tier-trim --real start ===="
trim_table "candles"            "DELETE FROM candles WHERE ts < now() - INTERVAL '365 days';"
trim_table "candles_5m"         "DELETE FROM candles_5m WHERE ts < now() - INTERVAL '365 days';"
trim_table "funding_rates"      "DELETE FROM funding_rates WHERE ts < now() - INTERVAL '180 days';"
trim_table "order_events"       "DELETE FROM order_events WHERE created_at < now() - INTERVAL '180 days';"
trim_table "live_trades"        "DELETE FROM live_trades WHERE $LIVE_TRADES_PREDICATE;"
trim_table "reconciliation_log" "DELETE FROM reconciliation_log WHERE created_at < now() - INTERVAL '180 days';"
# WS-3 Phase 1 NT-core canonical tables (reserved words quoted)
trim_table 'nt_order'           'DELETE FROM "order" WHERE created_at < now() - INTERVAL $$180 days$$;'
trim_table "nt_order_event"     "DELETE FROM order_event WHERE created_at < now() - INTERVAL '180 days';"
trim_table "nt_position"        "DELETE FROM \"position\" WHERE $NT_POSITION_PREDICATE;"
trim_table "nt_trade"           "DELETE FROM trade WHERE created_at < now() - INTERVAL '180 days';"
trim_table "nt_account_event"   "DELETE FROM account_event WHERE created_at < now() - INTERVAL '180 days';"

log "INFO: VACUUM ANALYZE on trimmed tables"
$PSQL_EXEC -c "VACUUM ANALYZE candles;" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE candles_5m;" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE funding_rates;" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE order_events;" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE live_trades;" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE reconciliation_log;" >>"$LOG_FILE" 2>&1
# NT-core
$PSQL_EXEC -c "VACUUM ANALYZE \"order\";" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE order_event;" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE \"position\";" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE trade;" >>"$LOG_FILE" 2>&1
$PSQL_EXEC -c "VACUUM ANALYZE account_event;" >>"$LOG_FILE" 2>&1

log "==== hot-tier-trim --real end rc=0 ===="
exit 0
