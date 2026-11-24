"""A2.T3 / AUD-021 + AUD-023 — canonical init-file count gate.

Catches silent deletions or unintended additions of `postgres/init/*.sql`
files that the `test_schema_migrations_drift.py` per-file parametrization
would miss (drift parametrizes over what's CURRENTLY on disk; deletion
of a file therefore reduces the parametrization set rather than failing
a test). This gate locks the expected count.

If a new init file is intentionally added, bump EXPECTED_COUNT in the
SAME commit. If a file is intentionally removed, ditto. The audit trail
in git history makes "why did the count change?" provable.

Always-on (no PG dependency).
"""
from __future__ import annotations

import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
INIT_DIR = REPO_ROOT / "postgres" / "init"

# Set at A2.T3 closure: 34 pre-existing init files + 00a_schema_migrations.sql
# + 02b_schema_migrations_grants.sql + 02c_alembic_baseline_stamp.sql = 37.
# Post-baseline, schema changes ship as Alembic migrations only; this count
# is FROZEN. Bump only if a new init file is consciously added (rare; per
# A2.T3 design init files are FROZEN after baseline).
#
# RC-002 (2026-06-11): bumped 37 -> 38. The +1 is
# 36_nui_commands_status_check.sql, added in PR #18 (a3-t5-beta, commit
# e8dc535) when the fleet canonicalised on nui_commands; the count was not
# bumped at the time, leaving this gate red. Numbering legitimately SKIPS
# 37: commit b0c414d ("rebase init 36/37 -> 38/39 per A3.T5 Option A")
# renumbered the prior 36/37 files to 38/39, so no 37_*.sql exists by
# design — it was renamed, not lost (verified in git history). The gate is
# back to truthfully matching the 38 files on disk.
#
# 2026-06-11 (F-001): +1 → 39. Added 40_portfolio_stats_covering_indexes.sql
# (the portfolio_stats upsert-key + covering indexes that bound the disk-bomb).
# Numbering continues 39 → 40 (the 37 gap from b0c414d remains by design).
# 2026-06-11 (F-005): +1 → 40. Added 41_f005_query_indexes.sql (covering indexes
# for the candles / candles_5m / funding_rates / nui_commands hot read paths).
# 2026-06-11 (F-006): +1 → 41. Added 42_operational_log_retention.sql
# (prune_operational_logs() for the unbounded operational/log tables).
# 2026-06-11 (Plan 14 S3): +1 → 42. Added 43_events_unified.sql (the additive
# unified `events` table; the 11 source tables drop in the Re-Arm cutover).
# 2026-06-11 (Plan 14 S4): -1 → 41. Removed 03_capital_pool_seed.sql (the
# capital-pool feature is dead — both tables dropped from init as 0-row/0-consumer).
# 2026-06-12 (Plan 14 S6): -1 → 40. Removed 33_canonical_trade_idempotency.sql
# (dead with the canonical "trade" table — the whole NT-core projection was
# deleted; see docs/dev_plan/14f).
# 2026-06-15 (F-008 SCH-010): +1 → 41. Added 44_funding_adjustments_unique.sql
# (unique idempotency index on funding_adjustments(position_id, ts_event,
# adjustment_type); apply-gated on the trading re-arm + coupled bridge-writer
# ON CONFLICT edit).
# 2026-06-15 (F-008 SCH-008): +1 → 42. Added 45_live_trades_status_check.sql
# (CHECK on live_trades.status vocabulary; apply-gated, mandatory pre-apply
# SELECT DISTINCT status vocab cross-check incl. the NS bridge writer).
# 2026-06-15 (F-008 SCH-009): +1 → 43. Added 46_strategy_id_foreign_keys.sql
# (FKs live_trades/risk_state/nui_commands.strategy_id → strategies(id) ON
# DELETE RESTRICT; apply-gated, mandatory pre-apply orphan check per table).
# 2026-06-15 (SEC-007): +1 → 44. Added 47_audit_hash_includes_id.sql (audit
# hash-chain v2: binds id + version tag, hash_version epoch column, row_hash/
# prev_hash NOT NULL, verify_audit_chain(); apply-gated, live apply seals the
# v1 epoch per the file's runbook).
# 2026-06-16 (Phase 15 M-CL1): +1 → 45. Added 48_nui_commands_lifecycle.sql
# (universal command lifecycle: lifecycle_state + correlation_id/idempotency_key
# + failure-evidence columns on nui_commands; legacy 4-state `status` kept as a
# back-compat mirror; idempotency UNIQUE partial index + lifecycle/correlation
# indexes; idempotent ALTERs, replay-safe on fresh initdb + live).
# 2026-06-17 (Phase 15 M-CL3): +1 → 46. Added 49_nui_commands_target_positions.sql
# (target_position_ids TEXT[] for force_exit position-flat completion: the
# CommandProjection's events.position.* path completes a force_exit only when all
# its target positions are flat; additive idempotent ALTER, replay-safe).
# Phase I (I-2): +1 for 50_nui_commands_command_lowercase_check.sql (structural
# CHECK that command is lowercase — makes the case-insensitivity bug class
# physically impossible on the write side).
# Phase I (I-4 H1): +1 → 48. Added 51_order_events_tags.sql (tags TEXT[] on
# order_events so the Failed Entries panel can badge is_safety from the canonical
# "safety" tag rather than the order_type='STOP*' proxy; catches denied MARKET
# reduce-only protective closes). Additive idempotent ALTER, replay-safe on fresh
# initdb + live; apply-gated, coupled with the NS bridge writer per §5 rule 10.
# T-P2-02b (2026-07-04): bumped 48 → 49. File 51_order_events_tags.sql was added
# (comment above documents it) but EXPECTED_COUNT was not bumped in that commit,
# leaving this gate AND test_initdb_replay red on main. 49 = the true sealed,
# drift-green init set.
# 2026-07-06 (Telegram trade-notify dedup): +1 → 50. Added
# 52_drop_trade_notify_triggers.sql (retires the duplicate live_trades
# TRADE_ENTRY/TRADE_EXIT triggers so the NS bridge is the single notification
# producer — 4 Telegram messages/trade → 2; idempotent DROP, replay-safe on fresh
# initdb. Numbered 52 because 50/51 are already taken on main by the two 50_*
# files + 51_order_events_tags.sql). Apply is operator-gated (sequence after the
# NS bridge deploy).
# 2026-09-27 (P1 terminal latch): +2 → 52. The previously added
# 53_nt_core_portfolio_projection.sql was not reflected in this frozen gate;
# 56_terminal_kill_latch.sql adds the explicit restart-authority state store.
# 2026-09-28 (Chunk 4 capital summary checksum): +3 → 55. Added
# 54_verified_realized_pnl_function.sql, 55_strategy_capital_pnl_summary.sql,
# and 55a_strategy_capital_pnl_summary_checksum_repair.sql. The 55a fix-up
# is intentionally a forward migration so existing DBs can repair the known
# legacy 55 ledger checksum via scripts/init-db.sh without manual prod SQL.
# 2026-10-05 (restart drawdown): +1 → 56. Added
# 57_restart_drawdown_baselines.sql for trusted post-restart baseline state.
# 2026-10-09 (universal reconciliation identity repair): +1 → 57. Added
# 58_reconciliation_identity_repair.sql after the current 56 terminal-latch
# and 57 restart-drawdown migrations, preserving unambiguous lexical ordering.
EXPECTED_COUNT = 57


def test_init_file_count_matches_expected() -> None:
    """`postgres/init/*.sql` count must match EXPECTED_COUNT (37 at A2.T3).

    If this fails:
      - Count INCREASED: someone added a new init file. Audit the change;
        post-baseline schema changes belong in alembic/versions/, NOT in
        new init/*.sql files. If the addition is justified (e.g. cluster-
        level config that genuinely can't be expressed via Alembic), bump
        EXPECTED_COUNT in this test in the SAME commit.
      - Count DECREASED: someone deleted an init file. Almost always wrong;
        deletion of an init file orphans the corresponding schema_migrations
        ledger row. Restore from git.
    """
    init_files = sorted(INIT_DIR.glob("*.sql"))
    assert len(init_files) == EXPECTED_COUNT, (
        f"postgres/init/ has {len(init_files)} files, expected "
        f"{EXPECTED_COUNT}. If the change is intentional, bump "
        f"EXPECTED_COUNT in tests/test_init_file_count.py.\n"
        f"Files present: {[f.name for f in init_files]}"
    )
