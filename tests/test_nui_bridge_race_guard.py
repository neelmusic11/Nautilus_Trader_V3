"""SLBT Gate-3 §6.1 NEW-1 regression tests.

Verifies the bridge-side cache-projection INSERT (in
``strategies/shared/nui_bridge_actor.py:_project_cache_to_pg``) uses
``ON CONFLICT DO UPDATE`` against the partial unique index
``uniq_live_trades_open`` defined in
``postgres/init/38_live_trades_unique_open.sql``.

The pair forms a SQL-level race guard between the two writers:
  1. ``PgTradeWriter.log_trade_open`` (strategy-side, advisory-locked
     only on (strategy_id, nt_position_id)).
  2. ``NUIBridgeActor._project_cache_to_pg`` (bridge-side, in-memory
     ``key not in pg_index`` guard).

Without ON CONFLICT, the second INSERT raises IntegrityError and the
bridge would surface a hard error. With ON CONFLICT DO UPDATE, the
INSERT atomically becomes an UPDATE that syncs the qty + records the
race-recovery via ``recon_status='cache_projected_recovered'`` plus the
``summary['race_recovered']`` counter.

Phase 2.5 propagation (2026-05-23): the canonical bridge is in the
Nautilus_Strategies (NS) repo. This test imports from the NS package
by adding NS to ``sys.path`` per-file (NOT in conftest, to avoid
shadowing other NT-V3 tests that import the orphan
``strategy_actor.shared.*`` modules).

These tests guard:
  (a) the SQL text shape (regression against accidental removal),
  (b) the migration + rollback files are present and parseable.
"""
from __future__ import annotations

import inspect
import re
import sys
from pathlib import Path

import pytest

# Per-file sys.path insertion so this test imports the NS canonical
# bridge (`strategies.shared.nui_bridge_actor`) rather than the NT-V3
# orphan (`strategy_actor.shared.nui_bridge_actor`). Scoped to this
# file to avoid shadowing other NT-V3 tests. Matches the pattern in
# `test_w_strategy_id_agreement.py:42`.
_NS_REPO = "/home/neelesh/Nautilus_Strategies"
if _NS_REPO not in sys.path:
    sys.path.insert(0, _NS_REPO)

from strategies.shared.nui_bridge_actor import NUIBridgeActor

REPO_ROOT = Path(__file__).resolve().parent.parent
MIGRATION_INIT = REPO_ROOT / "postgres" / "init" / "38_live_trades_unique_open.sql"
MIGRATION_ROLLBACK = REPO_ROOT / "postgres" / "rollback" / "38_live_trades_unique_open.rollback.sql"


# -----------------------------------------------------------------------------
# Migration files exist + contain the expected DDL shape
# -----------------------------------------------------------------------------

def test_migration_init_file_exists():
    assert MIGRATION_INIT.is_file(), (
        f"Expected SLBT §6.1 NEW-1 migration at {MIGRATION_INIT}"
    )


def test_migration_rollback_file_exists():
    assert MIGRATION_ROLLBACK.is_file(), (
        f"Expected rollback at {MIGRATION_ROLLBACK} "
        f"(test_h_schema_rollbacks.py enforces this pairing)"
    )


def test_migration_creates_partial_unique_index():
    sql = MIGRATION_INIT.read_text()
    # The unique partial index — accept compact or expanded whitespace
    pattern = re.compile(
        r"CREATE\s+UNIQUE\s+INDEX\s+IF\s+NOT\s+EXISTS\s+uniq_live_trades_open"
        r".*?ON\s+live_trades\s*\(\s*strategy_id\s*,\s*symbol\s*,\s*pos_dir\s*\)"
        r".*?WHERE\s+status\s*=\s*'open'",
        re.IGNORECASE | re.DOTALL,
    )
    assert pattern.search(sql), (
        "Migration must create unique partial index "
        "uniq_live_trades_open (strategy_id, symbol, pos_dir) "
        "WHERE status='open'"
    )


def test_migration_includes_pre_cleanup_step():
    """Pre-cleanup step closes lingering duplicate open rows BEFORE creating
    the unique index, otherwise CREATE UNIQUE INDEX would fail on prod DBs
    with existing duplicates from past races (the shared to_regclass
    fresh-DB guard pattern)."""
    sql = MIGRATION_INIT.read_text()
    assert re.search(
        r"ROW_NUMBER\(\)\s+OVER\s*\(", sql, re.IGNORECASE
    ), "Pre-cleanup step must use ROW_NUMBER() to rank duplicates"
    assert re.search(
        r"PARTITION\s+BY\s+strategy_id\s*,\s*symbol", sql, re.IGNORECASE
    ), "Partition key must match the unique index columns"
    assert "reconciled_duplicate" in sql, (
        "Closed duplicates must use recon_status='reconciled_duplicate' "
        "(canonical pattern from nui_bridge_actor.py:2175)"
    )


def test_migration_wrapped_in_to_regclass_guard():
    """to_regclass guard makes the migration a no-op on fresh DBs where
    live_trades may not yet exist — the shared to_regclass fresh-DB guard
    pattern."""
    sql = MIGRATION_INIT.read_text()
    assert "to_regclass('live_trades')" in sql, (
        "Migration must be guarded by to_regclass('live_trades') for "
        "fresh-DB safety (the shared to_regclass fresh-DB guard pattern)"
    )


def test_rollback_drops_only_the_index():
    """Rollback must drop the index but MUST NOT re-open the duplicates
    that were closed by the forward migration's pre-cleanup step
    (that would re-create the race condition the index prevents)."""
    sql = MIGRATION_ROLLBACK.read_text()
    assert re.search(
        r"DROP\s+INDEX\s+IF\s+EXISTS\s+uniq_live_trades_open",
        sql,
        re.IGNORECASE,
    ), "Rollback must DROP INDEX IF EXISTS uniq_live_trades_open"
    # Reversing the duplicate-close would be wrong
    assert "UPDATE live_trades" not in sql, (
        "Rollback must NOT reverse the duplicate-close step — those rows "
        "are correctly terminal as reconciled_duplicate"
    )


# -----------------------------------------------------------------------------
# Bridge code uses ON CONFLICT DO UPDATE against the unique index
# -----------------------------------------------------------------------------

def test_project_cache_to_pg_insert_uses_on_conflict_do_update():
    """Cache-projection INSERT at nui_bridge_actor.py:~3071 must use
    ON CONFLICT DO UPDATE keyed on (strategy_id, symbol, pos_dir)
    WHERE status='open' to handle the TOCTOU race with PgTradeWriter."""
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)

    # The conflict target must match the partial unique index's columns
    # AND its predicate.
    assert re.search(
        r"ON\s+CONFLICT\s*\(\s*strategy_id\s*,\s*symbol\s*,\s*pos_dir\s*\)",
        src,
        re.IGNORECASE,
    ), "Bridge INSERT must use ON CONFLICT (strategy_id, symbol, pos_dir)"

    assert re.search(
        r"WHERE\s+status\s*=\s*'open'", src, re.IGNORECASE
    ), "Conflict target must reference the partial-index predicate WHERE status='open'"

    assert "DO UPDATE SET" in src, "Must use DO UPDATE SET (not DO NOTHING)"


def test_project_cache_to_pg_returning_xmax_distinguishes_insert_from_update():
    """RETURNING (xmax = 0) lets the Python caller distinguish a true
    INSERT (xmax=0) from a conflict-driven UPDATE (xmax!=0) so the
    inserted/race_recovered summary counters stay accurate."""
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    assert re.search(
        r"RETURNING\s*\(\s*xmax\s*=\s*0\s*\)", src, re.IGNORECASE
    ), (
        "INSERT must end with RETURNING (xmax = 0) so the Python caller "
        "can tell INSERT (xmax=0) apart from UPDATE (xmax!=0)"
    )


def test_project_cache_to_pg_increments_race_recovered_counter():
    """When the conflict branch fires (xmax!=0), the bridge must
    increment summary['race_recovered'] — distinct from qty_synced so
    operators can grep the count and page on anomalies."""
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    assert "race_recovered" in src, (
        "summary must include a 'race_recovered' key (canonical anomaly-"
        "counter pattern; not reused 'qty_synced' which conflates with "
        "normal drift updates)"
    )
    # Both initialization AND incrementing must be present
    assert re.search(
        r'"race_recovered"\s*:\s*0', src
    ), "summary dict must initialise 'race_recovered': 0"
    assert re.search(
        r'summary\[\s*"race_recovered"\s*\]\s*\+=\s*1', src
    ), "Conflict branch must increment summary['race_recovered']"


def test_project_cache_to_pg_conflict_branch_uses_exact_recon_status_string():
    """The hardcoded recon_status value on conflict must be exactly
    'cache_projected_recovered'. This string is the audit-trail key —
    a typo (e.g. 'cache_projected_recvered') would silently pass every
    shape test, never crash, and only manifest later when operators
    query the audit log and find no matching rows. The bridge's own
    `_prepare_reconciliation_rows` (nui_bridge_actor.py:2130-2185)
    doesn't consume this string today, but downstream dashboards and
    audit queries do."""
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    # Look for the literal SET assignment in the DO UPDATE clause
    assert re.search(
        r"recon_status\s*=\s*'cache_projected_recovered'", src
    ), (
        "ON CONFLICT DO UPDATE must set recon_status = "
        "'cache_projected_recovered' exactly (no typos)"
    )


def test_project_cache_to_pg_conflict_branch_does_not_overwrite_entry_price():
    """When the conflict branch fires, entry_price MUST NOT be
    overwritten — the existing row's entry_price came from the actual
    fill event (PgTradeWriter), which is more authoritative than the
    cache-snapshot value the bridge holds."""
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    # Isolate the ON CONFLICT DO UPDATE SET clause (between DO UPDATE SET
    # and RETURNING). The SET list must not mention entry_price.
    match = re.search(
        r"DO\s+UPDATE\s+SET\s+(.*?)\s+RETURNING",
        src,
        re.IGNORECASE | re.DOTALL,
    )
    assert match, "Couldn't locate the DO UPDATE SET clause"
    set_clause = match.group(1)
    assert "entry_price" not in set_clause, (
        "DO UPDATE SET must NOT reassign entry_price (the existing fill-"
        "sourced value is more authoritative than the cache projection)"
    )


def test_project_cache_to_pg_logs_race_recovered_at_summary_emit():
    """The summary log line must include race_recovered alongside the
    existing counters so operators see the race-event count in normal
    log review."""
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    # The log emission gate must check race_recovered too — otherwise a
    # cycle with only race events would be silently logged
    assert re.search(
        r'summary\[\s*"race_recovered"\s*\]', src
    ), "race_recovered key must be referenced (gate check + log line)"
    # The structured log message must surface the counter
    assert "race_recovered=" in src or "race_recovered={" in src, (
        "Summary log line must include 'race_recovered=' so operators "
        "can grep + alert on the count"
    )


# -----------------------------------------------------------------------------
# Cross-reference: the ON CONFLICT clause matches the migration's index columns
# -----------------------------------------------------------------------------

def test_phase_2_5_pg_trade_writer_log_trade_open_uses_on_conflict():
    """Phase 2.5: pg_trade_writer.log_trade_open INSERT must use
    ON CONFLICT DO NOTHING + re-query so the strategy always gets a
    usable pg_id even when the bridge raced ahead and inserted first.

    Without ON CONFLICT, the IntegrityError raised by the new unique
    partial index (postgres/init/38_live_trades_unique_open.sql) is
    only caught as a warning at pg_trade_writer.py:243, leaving the
    strategy without its trade_row_id."""
    from nui.sdk.pg_trade_writer import PgTradeWriter

    src = inspect.getsource(PgTradeWriter.log_trade_open)
    assert "ON CONFLICT (strategy_id, symbol, pos_dir)" in src, (
        "log_trade_open INSERT must use ON CONFLICT keyed on the same "
        "columns as uniq_live_trades_open"
    )
    assert re.search(r"WHERE\s+status\s*=\s*'open'", src, re.IGNORECASE), (
        "Conflict target must reference the partial-index predicate WHERE status='open'"
    )
    assert "DO NOTHING" in src, (
        "log_trade_open should use DO NOTHING (not DO UPDATE) — the "
        "existing row's entry-fill data is more authoritative than this "
        "writer's INSERT values when the bridge raced ahead"
    )
    # Must include the re-query fallback so pg_id is never None when
    # a row exists.
    assert re.search(
        r"SELECT\s+id\s+FROM\s+live_trades", src, re.IGNORECASE
    ), (
        "Must include a fallback SELECT to recover the existing row's "
        "id when ON CONFLICT DO NOTHING swallows the INSERT"
    )


def test_phase_2_5_update_live_trade_from_native_row_uses_on_conflict():
    """Phase 2.5: _update_live_trade_from_native_row's INSERT must use
    ON CONFLICT DO NOTHING (preserves the prior 'skip if already
    reclaimed' semantic via cur.rowcount=0 silent skip, eliminates the
    IntegrityError that the prior WHERE NOT EXISTS pattern would raise
    under race)."""
    src = inspect.getsource(NUIBridgeActor._update_live_trade_from_native_row)
    assert "ON CONFLICT (strategy_id, symbol, pos_dir)" in src, (
        "Native-row reclaim INSERT must use ON CONFLICT keyed on the "
        "same columns as uniq_live_trades_open"
    )
    assert "DO NOTHING" in src, (
        "Native-row reclaim should DO NOTHING on conflict (a row already "
        "exists for this position; reclaim is a no-op)"
    )
    # The old SELECT-wrapped INSERT pattern uses a SELECT ... WHERE NOT
    # EXISTS subquery; the new ON CONFLICT pattern uses VALUES. Check
    # the INSERT-source-row syntax is VALUES, not SELECT.
    assert re.search(
        r"INSERT\s+INTO\s+live_trades.*?VALUES\s*\(",
        src,
        re.IGNORECASE | re.DOTALL,
    ), "Must use VALUES (...) row source — not SELECT ... WHERE NOT EXISTS"


def test_phase_2_5_apply_reconciliation_actions_uses_on_conflict_do_update():
    """Phase 2.5: MISSED_INSERTED branch in _apply_reconciliation_actions
    must use ON CONFLICT DO UPDATE — preserves the prior fallback's
    `COALESCE(nt_position_id, %s)` idempotent backfill in one atomic
    statement (replaces the prior SELECT-WHERE-NOT-EXISTS INSERT +
    separate UPDATE rowcount=0 fallback at the now-removed lines)."""
    src = inspect.getsource(NUIBridgeActor._apply_reconciliation_actions)
    assert "ON CONFLICT (strategy_id, symbol, pos_dir)" in src, (
        "MISSED_INSERTED INSERT must use ON CONFLICT"
    )
    assert "DO UPDATE SET" in src, (
        "Reconciliation INSERT should DO UPDATE (not DO NOTHING) — "
        "the prior fallback backfilled nt_position_id; that backfill "
        "is now consolidated into the DO UPDATE clause"
    )
    # Must use VALUES (...) syntax in the row source — the prior pattern
    # used a SELECT ... WHERE NOT EXISTS subquery which is non-atomic.
    assert re.search(
        r"INSERT\s+INTO\s+live_trades.*?VALUES\s*\(",
        src,
        re.IGNORECASE | re.DOTALL,
    ), (
        "Reconciliation INSERT must use VALUES (...) — not the prior "
        "SELECT-WHERE-NOT-EXISTS subquery pattern"
    )
    # The COALESCE idempotent backfill must survive in the DO UPDATE
    assert re.search(
        r"COALESCE\(\s*live_trades\.nt_position_id\s*,\s*EXCLUDED\.nt_position_id\s*\)",
        src,
    ), (
        "DO UPDATE must preserve the COALESCE(existing, new) idempotent "
        "backfill semantic from the prior fallback UPDATE"
    )


def test_bridge_on_conflict_matches_migration_unique_index():
    """Symmetry: the bridge's ON CONFLICT (strategy_id, symbol, pos_dir)
    WHERE status='open' must match the migration's index columns +
    predicate exactly. Drift between them would mean PG can't infer the
    conflict arbiter."""
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    sql = MIGRATION_INIT.read_text()

    # Bridge cols
    bridge_on_conflict = re.search(
        r"ON\s+CONFLICT\s*\(\s*([^)]+)\)", src, re.IGNORECASE
    )
    assert bridge_on_conflict, "Couldn't extract bridge ON CONFLICT columns"
    bridge_cols = [c.strip() for c in bridge_on_conflict.group(1).split(",")]

    # Migration cols
    migration_on_cols = re.search(
        r"uniq_live_trades_open\s*ON\s+live_trades\s*\(\s*([^)]+)\)",
        sql,
        re.IGNORECASE,
    )
    assert migration_on_cols, "Couldn't extract migration index columns"
    migration_cols = [c.strip() for c in migration_on_cols.group(1).split(",")]

    assert bridge_cols == migration_cols, (
        f"Bridge ON CONFLICT columns {bridge_cols} must match the "
        f"migration's unique index columns {migration_cols}"
    )


# -----------------------------------------------------------------------------
# Cold-start guard relaxation (incident 2026-05-26): time-escape with
# venue-mass-status precondition.
# -----------------------------------------------------------------------------
#
# Background: before 2026-05-26 the cold-start guard at
# `_project_cache_to_pg` refused to flip `_has_observed_populated_cache`
# until `cache_index` (the post-stablecoin-filter admitted set) was
# non-empty. For ns4dca-ctl on SPOT — where the stablecoin filter rejects
# every entry AND the demo account may genuinely hold zero positions —
# the flag never flipped, the orphan-close pass stayed blocked, and 5
# stale PG `live_trades.status='open'` rows from 2026-05-17/18/20 had to
# be cleaned manually via the TROUBLESHOOTING §18 runbook.
#
# Two earlier patch drafts were rejected in audit:
#   Path 2: `if cache_index or cache_positions` — unsound because the
#     raw cache can contain peer-strategy phantoms on a shared NT
#     runtime (cache_positions has no strategy_id filter early in
#     lifecycle).
#   Strategy-observed precondition: `_last_seen_nt_strategy_id is not
#     None` — accepted any hyphenated peer StrategyId AND failed for
#     genuinely-flat strategies that never emit OrderEvent/PositionEvent.
#
# The shipped v3 patch keeps the original `if cache_index:` flip and
# adds a time-based escape gated on `_native_mass_status_ts_ns > 0`
# (NT-core's `ExecutionMassStatus` has fired — strictly stronger than
# "we saw an event" because it proves NT actually queried the venue and
# got an authoritative response, including the empty-positions case).


def test_cold_start_guard_path1_preserved():
    """Original WS-2.1 admit-set flag-flip remains the primary signal.

    `if cache_index: self._has_observed_populated_cache = True` is the
    fast path for any strategy whose filter ever admits at least one
    cache entry. The time-escape (path 3) is purely a fallback for
    flat-account SPOT strategies that never reach this branch.
    """
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    assert re.search(
        r"if\s+cache_index\s*:\s*\n\s+self\._has_observed_populated_cache\s*=\s*True",
        src,
    ), (
        "Original cold-start guard fast-path (flip on cache_index) must "
        "remain — it is the primary signal and the time-escape only "
        "triggers when this fails to flip"
    )


def test_cold_start_guard_rejected_path2_not_reintroduced():
    """Negative regression: the audit-rejected `cache_index or cache_positions`
    pattern must NOT be present.

    Raw cache_positions can contain peer-strategy phantoms on the shared
    NT runtime (cache_positions is built without a strategy_id= filter
    when _last_seen_nt_strategy_id is None, see line ~2932). Trusting
    raw-cache as proof of NT-sync would let the downstream orphan-close
    loop nuke our PG-open rows based on peer presence.
    """
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    forbidden = re.compile(
        r"if\s+cache_index\s+or\s+cache_positions\s*:",
    )
    assert not forbidden.search(src), (
        "Rejected Path 2 relaxation has been re-introduced. "
        "Raw cache_positions on a shared NT runtime can contain "
        "peer-strategy positions during early lifecycle — flipping "
        "_has_observed_populated_cache based on that would let the "
        "orphan-close loop close our PG-open rows based on a peer's "
        "presence. See audit findings 2/4/6 in commit message for "
        "the long form."
    )


def test_cold_start_guard_time_escape_uses_mass_status_signal():
    """The time-escape must gate on `_native_mass_status_ts_ns`, not on
    `_last_seen_nt_strategy_id`.

    `_native_mass_status_ts_ns` is set by `_capture_native_mass_status`
    when NT-core delivers an `ExecutionMassStatus` report — strictly
    stronger than the event-based signal because (a) it fires even when
    venue is flat (handles ns4dca-flat) and (b) it cannot be triggered
    by a peer strategy's events (the strategy-observed predicate was
    rejected for accepting any hyphenated peer StrategyId).
    """
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    # Look for the assignment that's the precondition: venue_synced
    # variable derived from _native_mass_status_ts_ns.
    assert re.search(
        r"venue_synced\s*=\s*self\._native_mass_status_ts_ns\s*>\s*0",
        src,
    ), (
        "Time-escape precondition must check "
        "`self._native_mass_status_ts_ns > 0` — that is the venue-truth "
        "signal from NT-core's ExecutionMassStatus reconciliation. "
        "Earlier drafts using `_last_seen_nt_strategy_id` were rejected"
    )
    # Both preconditions (grace_elapsed AND venue_synced) must gate the flip.
    assert re.search(
        r"if\s+grace_elapsed\s+and\s+venue_synced\s*:",
        src,
    ), (
        "Time-escape release must require BOTH `grace_elapsed` AND "
        "`venue_synced` — neither alone is sufficient."
    )


def test_cold_start_guard_time_escape_uses_heartbeat_startup_grace_secs():
    """The grace threshold reuses `heartbeat_startup_grace_secs` (default
    300s) — same semantic of "grace period after actor start before
    acting on edge cases" already used for heartbeat-stale alert
    suppression. Reusing the config avoids adding a new field and keeps
    behaviour aligned across two related guards.
    """
    src = inspect.getsource(NUIBridgeActor._project_cache_to_pg)
    assert re.search(
        r"since_start_ns\s*>=\s*self\._heartbeat_grace_ns",
        src,
    ), (
        "Time-escape threshold must use `self._heartbeat_grace_ns` "
        "(plumbed from `heartbeat_startup_grace_secs` config, default "
        "300s). Hardcoding a different value would introduce config drift."
    )
