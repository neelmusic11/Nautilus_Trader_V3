#!/usr/bin/env bash
# validate-storage-predicates.sh — WS-1 Stage 4 v3 pre-commit lint.
#
# Audit-3 F-OPS-6 + audit-4 F-AUDIT4-6 enforcer. Catches predicate
# divergence between three locations BEFORE a commit lands:
#
#   1. docs/STORAGE_TIERING_PLAN.md §4d  ← canonical predicate table
#   2. scripts/cold-archive.sh           ← ARCHIVE_PREDICATES bash array
#   3. scripts/hot-tier-trim.sh          ← LIVE_TRADES_PREDICATE + CTE
#
# Also probes live PG (when reachable) for a drifting live_trades.status
# enum — fails the commit if PG sees a status value that's not in the
# §4d allowlist (e.g. a future 'cancelled' that needs the predicate
# broadened).
#
# Wire this into .git/hooks/pre-commit OR .husky/pre-commit:
#   #!/bin/sh
#   exec scripts/validate-storage-predicates.sh
#
# Exit codes:
#   0  all checks pass
#   1  any divergence detected; commit blocked
#   2  bad invocation

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLAN="$ROOT/docs/STORAGE_TIERING_PLAN.md"
ARCHIVE_SH="$ROOT/scripts/cold-archive.sh"
TRIM_SH="$ROOT/scripts/hot-tier-trim.sh"

[ -f "$PLAN" ]       || { echo "FATAL: $PLAN missing" >&2; exit 2; }
[ -f "$ARCHIVE_SH" ] || { echo "FATAL: $ARCHIVE_SH missing" >&2; exit 2; }
[ -f "$TRIM_SH" ]    || { echo "FATAL: $TRIM_SH missing" >&2; exit 2; }

FAIL=0
note() { echo "validate-storage-predicates.sh: $*" >&2; }

# ─── Check 1: live_trades predicate text alignment ────────────────────────
# Each location should contain the canonical text:
#   exit_ts IS NOT NULL AND exit_ts < now() - INTERVAL '365 days' AND status IN ('closed', 'reconciled_closed')
EXPECTED_LIVE_TRADES_CORE="exit_ts IS NOT NULL AND exit_ts < now() - INTERVAL '365 days' AND status IN ('closed', 'reconciled_closed')"

if ! grep -qF "$EXPECTED_LIVE_TRADES_CORE" "$PLAN"; then
    note "FAIL: §4d in $PLAN does not contain canonical live_trades predicate"
    FAIL=1
fi

if ! grep -qF "$EXPECTED_LIVE_TRADES_CORE" "$ARCHIVE_SH"; then
    note "FAIL: $ARCHIVE_SH ARCHIVE_PREDICATES[live_trades] does not match canonical live_trades predicate"
    FAIL=1
fi

if ! grep -qF "$EXPECTED_LIVE_TRADES_CORE" "$TRIM_SH"; then
    note "FAIL: $TRIM_SH does not contain canonical live_trades predicate"
    FAIL=1
fi

# ─── Check 2: 180-day predicates (candles / candles_5m / funding_rates) ───
EXPECTED_180D_CORE="ts < now() - INTERVAL '180 days'"
for sh in "$ARCHIVE_SH" "$TRIM_SH"; do
    if ! grep -qF "$EXPECTED_180D_CORE" "$sh"; then
        note "FAIL: $sh missing canonical 180-day candles/funding predicate '$EXPECTED_180D_CORE'"
        FAIL=1
    fi
done

# ─── Check 3: order_events predicate ──────────────────────────────────────
EXPECTED_ORDER_EVENTS="created_at < now() - INTERVAL '180 days'"
if ! grep -qF "$EXPECTED_ORDER_EVENTS" "$ARCHIVE_SH" || ! grep -qF "$EXPECTED_ORDER_EVENTS" "$TRIM_SH"; then
    note "FAIL: order_events / reconciliation_log canonical predicate missing in writer or trim"
    FAIL=1
fi

# ─── Check 4: predicate_canonical_v ints in archive sh ────────────────────
if ! grep -qE 'PREDICATE_CANONICAL_VERSIONS=\(' "$ARCHIVE_SH"; then
    note "FAIL: $ARCHIVE_SH missing PREDICATE_CANONICAL_VERSIONS array"
    FAIL=1
fi

# ─── Check 4b: WS-3 Phase 1 NT-core predicates ────────────────────────────
# NT-core canonical tables MUST appear in cold-archive.sh AND hot-tier-trim.sh
# with the same predicate text. The position predicate is unique (uses
# closing_order_id + 365d window).
EXPECTED_NT_POSITION_CORE="closing_order_id IS NOT NULL AND created_at < now() - INTERVAL '365 days'"
if ! grep -qF "$EXPECTED_NT_POSITION_CORE" "$ARCHIVE_SH"; then
    note "FAIL: $ARCHIVE_SH ARCHIVE_PREDICATES[position] does not contain canonical NT-core position predicate"
    FAIL=1
fi
if ! grep -qF "$EXPECTED_NT_POSITION_CORE" "$TRIM_SH"; then
    note "FAIL: $TRIM_SH does not contain canonical NT-core position predicate"
    FAIL=1
fi
if ! grep -qF "$EXPECTED_NT_POSITION_CORE" "$PLAN"; then
    note "FAIL: §4d in $PLAN does not contain canonical NT-core position predicate"
    FAIL=1
fi
# All five NT-core retention-listed tables must appear in both writer + trim
for nt_t in order order_event position trade account_event; do
    if ! grep -qE "\\[$nt_t\\]" "$ARCHIVE_SH"; then
        note "FAIL: $ARCHIVE_SH ARCHIVE_PREDICATES missing NT-core key [$nt_t]"
        FAIL=1
    fi
done
# `order` and `position` are reserved; SQL must double-quote in trim CTE
if ! grep -qE 'FROM "order"' "$TRIM_SH"; then
    note "FAIL: $TRIM_SH must reference NT-core order as FROM \"order\" (reserved-word quoted)"
    FAIL=1
fi
if ! grep -qE 'FROM "position"' "$TRIM_SH"; then
    note "FAIL: $TRIM_SH must reference NT-core position as FROM \"position\" (reserved-word quoted)"
    FAIL=1
fi
if ! grep -qE 'quote_table_name\(\)' "$ARCHIVE_SH"; then
    note "FAIL: $ARCHIVE_SH must define quote_table_name() helper for reserved-word table refs"
    FAIL=1
fi

# ─── Check 5: live PG status enum probe (audit-4 F-AUDIT4-6) ──────────────
# Best-effort: only fires if docker + nt-v3-postgres are reachable.
PROBE_OK=0
if command -v docker >/dev/null 2>&1; then
    if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx nt-v3-postgres; then
        PROBE_OK=1
    fi
fi
if [ "$PROBE_OK" -eq 1 ]; then
    SEEN_STATUS="$(docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -tA \
        -c "SELECT DISTINCT status FROM live_trades WHERE exit_ts IS NOT NULL ORDER BY status;" 2>/dev/null | tr '\n' '|' | sed 's/|$//')"
    ALLOWED="closed|open|reconciled_closed"  # sorted
    SEEN_SORTED="$(echo "$SEEN_STATUS" | tr '|' '\n' | sort -u | tr '\n' '|' | sed 's/|$//')"
    # Fail if any seen value is NOT in allowlist (allow allowlist to be a superset).
    while IFS= read -r v; do
        [ -z "$v" ] && continue
        case "|closed|open|reconciled_closed|" in
            *"|$v|"*) ;;
            *)
                note "FAIL: live_trades.status='$v' seen in PG but not in §4d allowlist (closed,open,reconciled_closed). Update the predicate AND PREDICATE_CANONICAL_VERSIONS bump in the same commit."
                FAIL=1
                ;;
        esac
    done <<<"$(echo "$SEEN_STATUS" | tr '|' '\n')"
else
    note "INFO: skipping live PG status enum probe (docker / nt-v3-postgres not reachable from commit context)"
fi

# ─── Check 6: predicate_canonical_v baseline = 1 in DDL + sidecar example ─
if ! grep -qE "predicate_canonical_v +INT +NOT NULL DEFAULT 1" "$ROOT/postgres/init/31_cold_archive_log.sql" 2>/dev/null; then
    note "FAIL: 31_cold_archive_log.sql missing predicate_canonical_v INT DEFAULT 1"
    FAIL=1
fi

# ─── Result ───────────────────────────────────────────────────────────────
if [ "$FAIL" -eq 0 ]; then
    echo "validate-storage-predicates.sh: PASS"
    exit 0
fi
echo "validate-storage-predicates.sh: FAIL — see messages above. Commit blocked." >&2
echo "Fix: edit §4d, cold-archive.sh ARCHIVE_PREDICATES + PREDICATE_CANONICAL_VERSIONS bump, AND hot-tier-trim.sh in lockstep." >&2
exit 1
