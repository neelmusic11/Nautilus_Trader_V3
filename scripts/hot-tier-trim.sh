#!/usr/bin/env bash
# hot-tier-trim.sh — WS-1 Stage 2 hot-tier retention enforcer.
#
# CURRENT MODE: --dry-run only. Real-trim mode is gated behind WS-1 Stage 4
# (Parquet cold-tier writer). Until Stage 4 ships, this script reports what
# would be deleted but does NOT delete.
#
# Usage:
#   hot-tier-trim.sh --dry-run    # supported
#   hot-tier-trim.sh              # errors out: must specify --dry-run
#
# Retention windows are documented in postgres/init/32_retention_policy.sql.
# When real-trim mode is enabled (post-Stage-4), invocations from cron will
# run AFTER cold-archive at 03:00 has verified Parquet writes for the affected
# row range.
#
# Read-only at this stage — script makes no DELETE statements.

set -euo pipefail

# Requires GNU coreutils (Linux). The `date -u -d '... days ago'` syntax is
# GNU-specific; on macOS/BSD use `date -u -j -v-Nd` instead. NT-V3 hosts are
# Linux-only per the deployment contract.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

MODE="${1:-}"

case "$MODE" in
    --dry-run)
        ;;
    --help|-h)
        cat <<EOF
hot-tier-trim.sh — WS-1 hot-tier retention enforcer (dry-run only).

USAGE:
  $0 --dry-run        # supported (this stage)
  $0 --real           # ERROR — gated behind Stage 4 cold-tier verify

Reports row counts that would be trimmed by the documented retention
windows in postgres/init/32_retention_policy.sql.

Retention summary (180 d default):
  candles, candles_5m, funding_rates, order_events: > 180 d
  live_trades closed: > 365 d
  portfolio_stats: NEVER (persistent)
EOF
        exit 0
        ;;
    "")
        cat >&2 <<EOF
hot-tier-trim.sh — WS-1 hot-tier retention enforcer (dry-run only).

USAGE:
  $0 --dry-run        # supported (this stage)
  $0 --real           # ERROR — gated behind Stage 4 cold-tier verify

Reports row counts that would be trimmed by the documented retention
windows in postgres/init/32_retention_policy.sql.

Retention summary (180 d default):
  candles, candles_5m, funding_rates, order_events: > 180 d
  live_trades closed: > 365 d
  portfolio_stats: NEVER (persistent)
EOF
        echo "ERROR: missing required argument (--dry-run, --help, or --real)" >&2
        exit 1
        ;;
    --real)
        echo "ERROR: --real (real-trim) mode is GATED behind WS-1 Stage 4." >&2
        echo "Stage 4 (Parquet cold-tier writer) must verify cold-tier writes" >&2
        echo "BEFORE any DELETE runs (verify-before-destroy)." >&2
        exit 2
        ;;
    *)
        echo "Unknown mode: $MODE. Use --dry-run or --help." >&2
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

echo "Time-series tables (180-day retention):"
run_query "candles"        "SELECT count(*) FROM candles WHERE ts < now() - INTERVAL '180 days';"
run_query "candles_5m"     "SELECT count(*) FROM candles_5m WHERE ts < now() - INTERVAL '180 days';"
run_query "funding_rates"  "SELECT count(*) FROM funding_rates WHERE ts < now() - INTERVAL '180 days';"
run_query "order_events"   "SELECT count(*) FROM order_events WHERE created_at < now() - INTERVAL '180 days';"
echo

echo "Operational tables (longer or persistent retention):"
run_query "live_trades (closed > 365d)"   "SELECT count(*) FROM live_trades WHERE status = 'closed' AND exit_ts < now() - INTERVAL '365 days';"
echo

echo "Persistent (NEVER trimmed — user override):"
echo "  portfolio_stats     would-trim: 0 (persistent)"
echo

echo "Total table sizes (current):"
$PSQL_EXEC -c "SELECT relname AS table, pg_size_pretty(pg_total_relation_size(relid)) AS size, n_live_tup AS rows FROM pg_stat_user_tables WHERE relname IN ('candles', 'candles_5m', 'funding_rates', 'order_events', 'live_trades', 'portfolio_stats') ORDER BY pg_total_relation_size(relid) DESC;" 2>/dev/null

echo
echo "=========================================="
echo "DRY-RUN COMPLETE — no rows deleted"
echo "Real trim is GATED behind Stage 4 (Parquet cold-tier writer)."
echo "=========================================="
