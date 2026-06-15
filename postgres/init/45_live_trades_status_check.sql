-- 45_live_trades_status_check.sql
-- F-008 SCH-008: lock the live_trades.status vocabulary with a CHECK constraint.
--
-- PG_AUDIT_01 (2026-06-07) SCH-008: live_trades.status is a free-form TEXT
-- column (11_trading_ops_schema.sql:26, DEFAULT 'open'). A typo or a stray
-- code path can write an out-of-vocabulary status that silently breaks the
-- open-position index (38_live_trades_unique_open.sql WHERE status='open'),
-- the reconciliation queries, and the retention sweep. This adds a declarative
-- CHECK fixing the state-machine vocabulary, mirroring 36_nui_commands_status_check.sql.
--
-- Allowed values (derived from the writers + schema):
--   'open'              — PgTradeWriter.log_trade_open / bridge projection
--                         (nui/sdk/pg_trade_writer.py; 11_…:26 default)
--   'closed'            — PgTradeWriter close path (pg_trade_writer.py:104)
--   'closed_orphan'     — operator orphan-close (routers/admin.py orphans)
--   'reconciled_closed' — bridge duplicate/recon close
--                         (38_live_trades_unique_open.sql; NS NUIBridgeActor)
-- NOTE: recon_status (22_reconciliation_log.sql) is a SEPARATE column with its
-- own vocabulary ('reconciled_duplicate', …) and is NOT constrained here.
--
-- ─────────────────────────────────────────────────────────────────────────
-- ⚠ MANDATORY PRE-APPLY CHECK (operator) — the live_trades writer set spans
-- BOTH repos; the NS-side NUIBridgeActor (runs in strategy containers) is not
-- visible from NT-V3. Before APPLY you MUST confirm the live vocabulary:
--     SELECT status, COUNT(*) FROM live_trades GROUP BY status ORDER BY 2 DESC;
-- Every value must be in the allowed set above. If any other value exists
-- (a real status this constraint would then reject on the next write → a live
-- writer error), add it to the CHECK first, or migrate/rewrite those rows.
-- Also grep the NS NUIBridgeActor for any `status=` literal not listed above.
-- ─────────────────────────────────────────────────────────────────────────
--
-- APPLY-GATED: applies to a fresh DB via init replay at the trading re-arm.
-- For a manual live-apply on a POPULATED live_trades (avoid the full-table
-- scan + long lock of a plain validating CHECK), apply in two steps in
-- SEPARATE transactions instead of the block below:
--     ALTER TABLE live_trades ADD CONSTRAINT chk_live_trades_status_valid
--       CHECK (status IN ('open','closed','closed_orphan','reconciled_closed'))
--       NOT VALID;                                   -- instant, no scan
--     -- (verify the SELECT … GROUP BY above shows only allowed values)
--     ALTER TABLE live_trades VALIDATE CONSTRAINT chk_live_trades_status_valid;
--
-- Idempotent: guarded on pg_constraint existence; declarative (no data mutated).

BEGIN;

DO $$
BEGIN
    IF to_regclass('live_trades') IS NOT NULL AND NOT EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conname = 'chk_live_trades_status_valid'
           AND conrelid = 'live_trades'::regclass
    ) THEN
        ALTER TABLE live_trades
          ADD CONSTRAINT chk_live_trades_status_valid
          CHECK (status IN ('open', 'closed', 'closed_orphan', 'reconciled_closed'));
    END IF;
END $$;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('45_live_trades_status_check.sql', '7372a3ccc4243a8d0de3771c9ab008c1') ON CONFLICT DO NOTHING;
