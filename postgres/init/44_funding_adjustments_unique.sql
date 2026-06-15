-- 44_funding_adjustments_unique.sql
-- F-008 SCH-010: idempotency guard on funding_adjustments.
--
-- PG_AUDIT_01 (2026-06-07) SCH-010: `funding_adjustments` (created in
-- 18_funding_adjustments.sql) has three non-unique indexes but NO uniqueness
-- constraint. The NUIBridgeActor writes one row per NT PositionAdjusted event
-- (FUNDING / COMMISSION); on a bridge reconnect or replay the SAME event can
-- be re-emitted, producing duplicate rows that double-count funding PnL in the
-- per-position `cumulative_pnl` and in any funding report.
--
-- This adds a UNIQUE index on the natural event identity
-- (position_id, ts_event, adjustment_type):
--   * position_id     — the NT PositionId the adjustment belongs to
--   * ts_event        — the event timestamp (unix ns); distinct real events
--                       for one position have distinct ts_event
--   * adjustment_type — 1=COMMISSION, 2=FUNDING; a position can legitimately
--                       receive BOTH a commission and a funding adjustment at
--                       the same ts_event, so the type MUST be in the key or
--                       one would wrongly collide with the other.
--
-- ─────────────────────────────────────────────────────────────────────────
-- ⚠ COUPLED WRITER EDIT (cross-repo, strategy-side, re-arm-gated) — REQUIRED.
-- The bridge funding writer currently does a plain INSERT. Once this unique
-- index exists, a duplicate INSERT RAISES (unique_violation) instead of
-- silently duplicating — which would surface as a writer error on every
-- replay. The writer (NUIBridgeActor PositionAdjusted handler, in the
-- Nautilus_Strategies repo — runs inside strategy containers) MUST be
-- converted to `INSERT ... ON CONFLICT (position_id, ts_event,
-- adjustment_type) DO NOTHING` in the SAME deployment. This mirrors
-- 38_live_trades_unique_open.sql's bridge-side coupling. Because that writer
-- lives in a live strategy container, this migration is APPLY-GATED on the
-- trading re-arm window, not a standalone live ALTER.
--
-- ⚠ KEY ASSUMPTION (operator to validate before APPLY): the writer's
-- ON CONFLICT DO NOTHING silently discards ANY second row with the same
-- (position_id, ts_event, adjustment_type). That is correct for a true replay
-- (byte-identical), but it also means:
--   (a) two DISTINCT commission events for one position at the exact same
--       ts_event nanosecond would collide and the second be dropped. Funding
--       (8h cadence) cannot collide; commission-per-fill at an identical
--       nanosecond is the only theoretical case.
--   (b) a CORRECTED re-emit (same key, different pnl_change/cumulative_pnl —
--       e.g. the venue amends an amount) would keep the FIRST value, not the
--       correction (DO NOTHING, not DO UPDATE). Funding amounts are immutable
--       once settled, so this is not expected — but confirm before applying.
-- If either can occur, extend the key (add a fill/event id column) or switch
-- the writer to ON CONFLICT DO UPDATE before applying.
-- ─────────────────────────────────────────────────────────────────────────
--
-- Production NOTE: CREATE UNIQUE INDEX takes an ACCESS EXCLUSIVE lock while
-- building. funding_adjustments is small (≈0 rows pre-re-arm), so this is
-- instant; on a large table apply manually with CONCURRENTLY (which cannot
-- live in a transaction and so cannot be in this init script).
--
-- Idempotent: bounded pre-cleanup DELETE of existing duplicates (keep newest
-- id per key) + CREATE UNIQUE INDEX IF NOT EXISTS. Re-running is a no-op.

DO $$
BEGIN
    IF to_regclass('funding_adjustments') IS NOT NULL THEN
        -- Step 1: collapse any pre-existing duplicates so the unique index can
        -- be built. Keep the highest id (latest-written) row per natural key;
        -- delete older same-key rows. Bounded by duplicate count, not table
        -- size. A true replay-duplicate has identical pnl_change, so dropping
        -- it loses nothing; the KEY ASSUMPTION note above governs the
        -- (theoretical) distinct-collision case.
        DELETE FROM funding_adjustments fa
        USING (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY position_id, ts_event, adjustment_type
                       ORDER BY id DESC
                   ) AS rn
            FROM funding_adjustments
        ) dup
        WHERE fa.id = dup.id
          AND dup.rn > 1;

        -- Step 2: enforce idempotency going forward.
        CREATE UNIQUE INDEX IF NOT EXISTS uniq_funding_adj_position_ts_type
            ON funding_adjustments (position_id, ts_event, adjustment_type);
    END IF;
END $$;

INSERT INTO schema_migrations(filename, checksum) VALUES ('44_funding_adjustments_unique.sql', '8e9c5a1cbfd346961b50d4d79e536221') ON CONFLICT DO NOTHING;
