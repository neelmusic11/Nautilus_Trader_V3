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
-- This adds a UNIQUE index on the FULL event identity
-- (position_id, ts_event, adjustment_type, event_id):
--   * position_id     — the NT PositionId the adjustment belongs to
--   * ts_event        — the event timestamp (unix ns)
--   * adjustment_type — 1=COMMISSION, 2=FUNDING; a position can legitimately
--                       receive BOTH at the same ts_event, so the type MUST be
--                       in the key or one would wrongly collide with the other.
--   * event_id        — the NT PositionAdjusted event UUID (PositionAdjusted.id,
--                       generated once per adjustment in Position.apply();
--                       nautilus_trader/model/position.pyx). This is the stable
--                       disambiguator: a replay re-delivers the SAME event with
--                       the SAME event_id (so it dedups), while two DISTINCT
--                       same-nanosecond COMMISSION fills for one position carry
--                       DIFFERENT event_ids (so both are kept, no silent loss).
--
-- 2026-06-19 — event_id added to the key (was position_id, ts_event,
-- adjustment_type). The 3-column key silently dropped a second distinct
-- COMMISSION adjustment sharing a nanosecond ts_event with the first (one order
-- filling multiple book levels → multiple fills → multiple per-fill commission
-- adjustments at one venue-stamped ts). event_id closes that (former "KEY
-- ASSUMPTION (a)") while still deduping true replays. Verified replay-safe: NT
-- core Position._check_duplicate_trade_id rejects re-applying the same fill, so
-- each adjustment's event_id is generated exactly once and is stable across any
-- bridge re-delivery.
--
-- ─────────────────────────────────────────────────────────────────────────
-- ⚠ COUPLED WRITER EDIT (cross-repo, strategy-side, re-arm-gated) — REQUIRED.
-- The bridge funding writer (NUIBridgeActor PositionAdjusted handler, in the
-- Nautilus_Strategies repo — runs inside strategy containers) MUST, in the
-- SAME deployment, (1) include event_id (str(event.id)) in the INSERT and
-- (2) use `ON CONFLICT (position_id, ts_event, adjustment_type, event_id)
-- DO NOTHING`. Once this index exists a plain duplicate INSERT raises
-- (unique_violation), and an ON CONFLICT whose column list does not match this
-- index raises ("no matching unique constraint"). Mirrors
-- 38_live_trades_unique_open.sql's bridge-side coupling. APPLY-GATED on the
-- trading re-arm window, not a standalone live ALTER. (The bridge also gains a
-- startup index-presence guard so a writer-before-index deploy fails loud
-- instead of silently dropping every funding insert.)
--
-- Residual (DO NOTHING, not DO UPDATE): a CORRECTED re-emit of the SAME
-- event_id with a different pnl_change keeps the FIRST value. Funding/commission
-- amounts are immutable once settled, so this is not expected.
-- ─────────────────────────────────────────────────────────────────────────
--
-- Production NOTE: CREATE UNIQUE INDEX takes an ACCESS EXCLUSIVE lock while
-- building. funding_adjustments is small (≈0 rows pre-re-arm), so this is
-- instant; on a large table apply manually with CONCURRENTLY (which cannot
-- live in a transaction and so cannot be in this init script).
--
-- Idempotent: add column IF NOT EXISTS + legacy-duplicate cleanup + backfill +
-- CREATE UNIQUE INDEX IF NOT EXISTS. Re-running is a no-op.

DO $$
BEGIN
    IF to_regclass('funding_adjustments') IS NOT NULL THEN
        -- Step 1: add the per-adjustment event id. Nullable on add (an ALTER
        -- ADD COLUMN NOT NULL would fail on a populated table); set NOT NULL
        -- after backfill below.
        ALTER TABLE funding_adjustments ADD COLUMN IF NOT EXISTS event_id TEXT;

        -- Step 2: collapse any pre-existing LEGACY duplicates (rows written
        -- before event_id capture, so event_id IS NULL) by the old natural key
        -- (position_id, ts_event, adjustment_type), keeping the newest id. A
        -- true replay-duplicate has identical pnl_change so this loses nothing.
        -- No-op on the empty post-fresh-start table; preserved for a populated
        -- apply. Rows that already carry an event_id are NOT touched here.
        DELETE FROM funding_adjustments fa
        USING (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY position_id, ts_event, adjustment_type
                       ORDER BY id DESC
                   ) AS rn
            FROM funding_adjustments
            WHERE event_id IS NULL
        ) dup
        WHERE fa.id = dup.id
          AND dup.rn > 1;

        -- Step 3: backfill remaining legacy rows with a synthetic unique id so
        -- they stay distinct under the new index (their true event id cannot be
        -- reconstructed). No-op on the empty table.
        UPDATE funding_adjustments
           SET event_id = gen_random_uuid()::text
         WHERE event_id IS NULL;

        -- event_id is mandatory going forward (the bridge always supplies
        -- str(event.id)); enforce it so no NULL row can escape the unique key
        -- (Postgres treats NULLs as distinct).
        ALTER TABLE funding_adjustments ALTER COLUMN event_id SET NOT NULL;

        -- Step 4: enforce idempotency going forward on the full event identity.
        CREATE UNIQUE INDEX IF NOT EXISTS uniq_funding_adj_position_ts_type_event
            ON funding_adjustments (position_id, ts_event, adjustment_type, event_id);
    END IF;
END $$;

INSERT INTO schema_migrations(filename, checksum) VALUES ('44_funding_adjustments_unique.sql', '01233d0c387b2db1075d390da3fb16d7') ON CONFLICT DO NOTHING;
