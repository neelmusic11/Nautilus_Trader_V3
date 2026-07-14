#!/usr/bin/env bash
# operational-log-trim.sh — F-006 operational/log retention runner.
#
# Runs prune_operational_logs() (the authoritative age/terminal-state prune
# for the unbounded operational/log tables — see
# postgres/init/42_operational_log_retention.sql) and THEN reclaims the
# pruned tables with VACUUM (PARALLEL 0, ANALYZE).
#
# WHY A WRAPPER (U-OPS-oplog-vacuum): the prune is a plpgsql function, and
# VACUUM cannot run inside a function/transaction block — so the DELETEs it
# performs left dead tuples to autovacuum ONLY (bloat accumulates, planner
# stats go stale between autovacuum passes). The old crontab called the
# function inline via a bare `psql -c` with no reclaim. This wrapper adds the
# explicit VACUUM the function structurally cannot do itself, on the exact
# tables the prune touches.
#
# These tables are NOT cold-archived, so there is no verify-before-destroy
# gate (unlike hot-tier-trim.sh) — the function's conservative windows +
# terminal-only nui_commands rule are the safety boundary.
#
# FAIL-LOUD + CONTINUE-AND-AGGREGATE (same contract as hot-tier-trim.sh):
# a prune or VACUUM failure does NOT abort the run silently — every step is
# attempted, failures are collected, and the run exits non-zero with a SINGLE
# aggregate Telegram alert naming every failure. A clean run stays silent.
#
# Schedule: 05:45 UTC daily via nt-v3-backup-scheduler crontab (after
# hot-tier-trim at 05:30). PARALLEL 0 mirrors hot-tier-trim: it removes the
# /dev/shm dependency of parallel maintenance workers on the 64 MB-default
# postgres container (see hot-tier-trim.sh for the full rationale).

set -euo pipefail

PSQL_EXEC="docker exec -u postgres nt-v3-postgres psql -U nt_trading_ops -d nt_trading -tA"
LOG_FILE="${LOG_FILE:-/opt/nt-v3/logs/backups/operational-log-trim.log}"
TELEGRAM_RELAY="${TELEGRAM_RELAY:-http://nt-v3-telegram-relay:8101/alert}"

# Tables prune_operational_logs() DELETEs from — the reclaim set. The three
# strategy/nui_strategy/component_state prunes all hit the single unified
# `events` table (Plan 14 S3), so it appears once.
RECLAIM_TABLES=(equity_snapshots notification_events events nui_commands)

ts() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }
log() { mkdir -p "$(dirname "$LOG_FILE")"; echo "[$(ts)] $*" | tee -a "$LOG_FILE" >&2; }

telegram_alert() {
    local msg="$1"
    if command -v jq >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then
        curl -fsS --max-time 5 -X POST "$TELEGRAM_RELAY" \
            -H 'Content-Type: application/json' \
            -d "$(jq -nc --arg m "[operational-log-trim] $msg" '{message:$m}')" \
            >/dev/null 2>&1 || log "WARN: Telegram alert failed (relay down?) — orig msg: $msg"
    else
        # jq/curl missing => the alert channel is unusable. Never swallow this
        # silently — log it loudly so the un-sent alert is recoverable.
        log "WARN: cannot send Telegram alert (jq/curl missing) — orig msg: $msg"
    fi
}

FAILURES=()
record_failure() {
    local what="$1" rc="$2"
    FAILURES+=("$what (rc=$rc)")
    log "ERROR: $what failed rc=$rc — continuing with remaining steps"
}

log "==== operational-log-trim start ===="

# ─── 1) prune (DELETEs; the function is transaction-safe) ───────────────
# `|| rc=$?` shields the command-substitution from `set -e` so a prune
# failure is recorded + alerted, not a silent abort (the same fail-loud
# lesson as the trim/VACUUM stage).
prune_rc=0
PRUNE_OUT="$($PSQL_EXEC -c 'SELECT * FROM prune_operational_logs();' 2>&1)" || prune_rc=$?
if [ "$prune_rc" -ne 0 ]; then
    record_failure "prune_operational_logs()" "$prune_rc"
    log "prune output: $PRUNE_OUT"
else
    log "prune per-table deleted counts:"
    printf '%s\n' "$PRUNE_OUT" | tee -a "$LOG_FILE" >&2
fi

# ─── 2) reclaim (VACUUM cannot run inside the function/txn) ─────────────
# nt_trading_ops carries statement_timeout=60s / lock_timeout=5s
# (00_cluster_config.sql) — sane guards for APP queries, but statement_timeout
# also applies to a maintenance VACUUM and would cancel a legitimate long
# reclaim (a first-run/catch-up on an accumulated-bloat table) → a spurious
# fail-loud alert. So the VACUUM session sets statement_timeout=0 via PGOPTIONS
# (passed as a docker env so the psql backend picks it up at connection).
# lock_timeout is NOT zeroed — an unbounded lock wait would hang the job under
# scheduler-run.sh's `flock -n` (no timeout backstop), holding the lock and
# silently skipping every future nightly run, defeating the fail-loud contract.
# It is bounded to 30s: long enough to ride out brief transient contention,
# short enough that a genuinely stuck lock still fails → alert. A bash array
# preserves the space-bearing PGOPTIONS value under `set -u`.
# (U-OPS-vacuum-timeout: hot-tier-trim.sh's VACUUMs want the same treatment —
# tracked as a follow-up.)
VACUUM_PSQL=(docker exec
    -e "PGOPTIONS=-c statement_timeout=0 -c lock_timeout=30s"
    -u postgres nt-v3-postgres
    psql -U nt_trading_ops -d nt_trading -tA)

vacuum_table() {
    local label="$1"
    local rc=0
    "${VACUUM_PSQL[@]}" -c "VACUUM (PARALLEL 0, ANALYZE) $label;" >>"$LOG_FILE" 2>&1 || rc=$?
    if [ "$rc" -ne 0 ]; then
        record_failure "VACUUM $label" "$rc"
    fi
}

log "INFO: VACUUM (PARALLEL 0, ANALYZE) on pruned tables"
for t in "${RECLAIM_TABLES[@]}"; do
    vacuum_table "$t"
done

if [ "${#FAILURES[@]}" -gt 0 ]; then
    log "==== operational-log-trim end rc=1 — ${#FAILURES[@]} failure(s): ${FAILURES[*]} ===="
    telegram_alert "operational-log-trim finished with ${#FAILURES[@]} failure(s): ${FAILURES[*]}"
    exit 1
fi

log "==== operational-log-trim end rc=0 ===="
exit 0
