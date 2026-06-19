#!/usr/bin/env bash
# audit-chain-verify.sh — scheduled tamper-evidence probe for nui_audit_log.
#
# SEC-007 follow-up (closes the two deferred bullets in
# postgres/init/47_audit_hash_includes_id.sql §RESIDUAL LIMITS):
#   1. "verify_audit_chain() is not yet run on a schedule, so tamper-evidence
#      is latent" — this script runs it nightly from the nt-v3-backup-scheduler
#      crontab and ALERTS (Telegram) the moment it returns any bad row.
#   2. "tail-truncation … needs an external/append-only head anchor" — after a
#      clean in-DB verify, the chain head (max_id, row_count, head_hash) is
#      recorded as an append-only JSONL line and compared against the previous
#      head + the continuity of the previously-anchored row.
#
# HONEST SCOPE: the anchor lives on the same host as the DB and is unsigned, so
# it does NOT defend against a host-level superuser who can rewrite both the
# table and the anchor. It raises the bar against accidental truncation and an
# attacker with only DELETE on nui_audit_log, and makes verify non-latent.
# Off-host/signed anchoring is further SEC-007 hardening, not done here.
#
# Runs daily 04:15 UTC (between backup-freshness 04:00 and the 04:30 logrotate).
# Same docker-exec + Telegram-relay pattern as scripts/backup-freshness-check.sh.
#
# Exit codes: 0 ok · 1 in-DB chain tamper (verify_audit_chain returned rows) ·
# 3 head-anchor violation (truncation/refill/re-chain/corrupt-anchor) ·
# 2 probe failure (DB unreachable, non-numeric result, or checker missing).

set -euo pipefail

CONTAINER="${AUDIT_CHAIN_CONTAINER:-nt-v3-postgres}"
PSQL_USER="${AUDIT_CHAIN_PSQL_USER:-nt_trading_ops}"
PSQL_DB="${AUDIT_CHAIN_PSQL_DB:-nt_trading}"
# Append-only anchor on the backed-up host volume (.jsonl is outside logrotate's
# *.log glob, so it is never rotated/truncated).
ANCHOR_FILE="${AUDIT_CHAIN_ANCHOR_FILE:-/opt/nt-v3/logs/backups/audit_chain_anchor.jsonl}"
TELEGRAM_RELAY="${TELEGRAM_RELAY:-http://nt-v3-telegram-relay:8101/alert}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANCHOR_CHECK="${AUDIT_CHAIN_ANCHOR_CHECK:-$SCRIPT_DIR/_audit_chain_anchor.py}"

ts() { date -u +'%Y-%m-%dT%H:%M:%SZ'; }

telegram_alert() {
    # On by default for THIS script: it only fires on a genuine anomaly (real
    # tamper or anchor violation), never on a threshold/seeding condition, so
    # there is no spam to suppress. Set AUDIT_CHAIN_VERIFY_TELEGRAM=0 to mute.
    local msg="$1"
    if [[ "${AUDIT_CHAIN_VERIFY_TELEGRAM:-1}" != "1" ]]; then
        return 0
    fi
    if command -v jq >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then
        curl -fsS --max-time 5 -X POST "$TELEGRAM_RELAY" \
            -H 'Content-Type: application/json' \
            -d "$(jq -nc --arg m "[audit-chain] $msg" '{message:$m}')" \
            >/dev/null 2>&1 || echo "$(ts) WARN: Telegram alert failed (relay down?)" >&2
    fi
}

psql_q() {
    # -tA = tuples-only, unaligned; one value/row to stdout.
    docker exec "$CONTAINER" psql -U "$PSQL_USER" -d "$PSQL_DB" -tAc "$1"
}

# L2: a missing/undeployed checker must read as a probe failure (exit 2), never
# as a false head-anchor violation.
if [[ ! -r "$ANCHOR_CHECK" ]]; then
    echo "$(ts) [audit-chain] ERROR: anchor checker not found at $ANCHOR_CHECK (deploy gap?)" >&2
    exit 2
fi

# ── 1. In-DB chain integrity ────────────────────────────────────────────────
if ! BAD_COUNT="$(psql_q 'SELECT count(*) FROM verify_audit_chain();' 2>/dev/null)"; then
    echo "$(ts) [audit-chain] ERROR: verify_audit_chain probe failed (DB unreachable / role lost EXECUTE?)" >&2
    exit 2
fi

# M3: a non-numeric / empty result must NOT fall through to the tamper branch
# (empty != "0" would falsely alert). Treat anything non-numeric as a probe error.
if ! [[ "$BAD_COUNT" =~ ^[0-9]+$ ]]; then
    echo "$(ts) [audit-chain] ERROR: verify_audit_chain returned non-numeric result '${BAD_COUNT}'" >&2
    exit 2
fi

if [[ "$BAD_COUNT" != "0" ]]; then
    DETAIL="$(psql_q "SELECT string_agg(bad_id || ':' || reason, '; ') FROM verify_audit_chain();" 2>/dev/null || echo '<detail query failed>')"
    MSG="TAMPER DETECTED: verify_audit_chain returned ${BAD_COUNT} bad row(s): ${DETAIL}"
    echo "$(ts) [audit-chain] ALERT: ${MSG}" >&2
    telegram_alert "$MSG"
    exit 1
fi

# ── 2. External head-anchor (truncation / delete-and-refill / re-chain) ──────
# M2: read id + head_hash from ONE row via a CTE so they are mutually consistent
# under concurrent inserts; count(*) only feeds the monotonic regression check.
HEAD_ROW="$(psql_q "WITH h AS (SELECT id, row_hash FROM nui_audit_log ORDER BY id DESC LIMIT 1) SELECT COALESCE((SELECT id FROM h), -1) || '|' || (SELECT count(*) FROM nui_audit_log) || '|' || COALESCE((SELECT row_hash FROM h), '');" 2>/dev/null || true)"

if [[ -z "$HEAD_ROW" ]]; then
    echo "$(ts) [audit-chain] WARN: head-state query returned empty; skipping anchor this run" >&2
    echo "$(ts) [audit-chain] ok: chain clean (0 bad rows); anchor skipped"
    exit 0
fi

IFS='|' read -r MAX_ID ROW_COUNT HEAD_HASH <<<"$HEAD_ROW"

# Empty table (no audit rows yet): nothing to anchor, chain is trivially clean.
if [[ "$ROW_COUNT" == "0" ]]; then
    echo "$(ts) [audit-chain] ok: chain clean (0 audit rows); anchor not yet meaningful"
    exit 0
fi

# M1: fetch the CURRENT hash of the row at the PREVIOUS anchored max_id (if any)
# so the checker can detect delete-and-refill / old-head rewrite. A corrupt
# anchor tail makes --print-prev-max-id exit 3 → surface it as a violation.
PREV_HASH_ARG=()
if PREV_MAX_ID="$(python3 "$ANCHOR_CHECK" --anchor-file "$ANCHOR_FILE" --print-prev-max-id 2>/dev/null)"; then
    # Belt-and-suspenders: the checker only ever prints int(max_id) or empty,
    # but never interpolate an unvalidated value into SQL.
    if [[ "$PREV_MAX_ID" =~ ^[0-9]+$ ]]; then
        PREV_ID_HASH_NOW="$(psql_q "SELECT COALESCE((SELECT row_hash FROM nui_audit_log WHERE id = ${PREV_MAX_ID}), '');" 2>/dev/null || echo '')"
        PREV_HASH_ARG=(--prev-id-hash-now "$PREV_ID_HASH_NOW")
    fi
else
    MSG="ANCHOR CORRUPT: trailing anchor line failed to parse (file=$ANCHOR_FILE)"
    echo "$(ts) [audit-chain] ALERT: ${MSG}" >&2
    telegram_alert "$MSG"
    exit 3
fi

if ANCHOR_OUT="$(python3 "$ANCHOR_CHECK" \
        --anchor-file "$ANCHOR_FILE" \
        --max-id "$MAX_ID" --row-count "$ROW_COUNT" --head-hash "$HEAD_HASH" \
        "${PREV_HASH_ARG[@]}" \
        --ts "$(ts)" --update 2>&1)"; then
    echo "$(ts) [audit-chain] ok: chain clean (0 bad rows); anchor max_id=${MAX_ID} rows=${ROW_COUNT}"
    exit 0
else
    rc=$?
    MSG="HEAD-ANCHOR VIOLATION: ${ANCHOR_OUT}"
    echo "$(ts) [audit-chain] ALERT: ${MSG}" >&2
    telegram_alert "$MSG"
    exit "$rc"
fi
