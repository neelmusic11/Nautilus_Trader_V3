-- 46_strategy_id_foreign_keys.sql
-- F-008 SCH-009: referential integrity on strategy_id for the trading tables.
--
-- PG_AUDIT_01 (2026-06-07) SCH-009: no foreign keys tie the trading tables'
-- strategy_id back to the strategies registry (27_manager_tables.sql:21,
-- `id TEXT PRIMARY KEY`). A typo'd or orphaned strategy_id can therefore live
-- in live_trades / risk_state / nui_commands with no parent — invisible to the
-- dashboard's per-strategy joins and to the kill-switch lookup.
--
-- Adds FKs (child.strategy_id → strategies.id) ON DELETE RESTRICT on the three
-- trading/safety tables (operator decision 2026-06-15 = RESTRICT: a strategies
-- row cannot be deleted while it still owns trades / risk state / commands —
-- financial history is never orphaned or cascade-destroyed):
--   * live_trades.strategy_id  (TEXT, 11_trading_ops_schema.sql:14)
--   * risk_state.strategy_id   (TEXT PK, 14_event_system.sql:24)
--   * nui_commands.strategy_id (TEXT, 27_manager_tables.sql:62)
-- All three are TEXT, matching strategies.id TEXT — type-compatible.
--
-- SCOPE NOTE: deliberately NOT applied to metadata (its strategy_id includes
-- the synthetic '__system__' row, which is not a registered strategy and would
-- fail the FK) nor to other strategy_id tables — only the three trading tables
-- the audit named. equity_snapshots / events / portfolio_stats can follow in a
-- later migration once their orphan-freedom is confirmed.
--
-- ─────────────────────────────────────────────────────────────────────────
-- ⚠ MANDATORY PRE-APPLY CHECKS (operator), per table — a FK VALIDATE FAILS if
-- any child strategy_id has no parent row. Before APPLY confirm zero orphans:
--     SELECT DISTINCT strategy_id FROM live_trades
--       WHERE strategy_id NOT IN (SELECT id FROM strategies);
--     SELECT DISTINCT strategy_id FROM risk_state
--       WHERE strategy_id NOT IN (SELECT id FROM strategies);
--     SELECT DISTINCT strategy_id FROM nui_commands
--       WHERE strategy_id NOT IN (SELECT id FROM strategies);
-- Each must return 0 rows. If not, register the missing strategy or clean the
-- orphan rows first. (Strategies self-register at boot before they write any
-- child row, so at steady state there are no orphans — but a since-removed
-- strategy with leftover history is the case to check.)
-- ─────────────────────────────────────────────────────────────────────────
--
-- APPLY-GATED: applies to a fresh DB via init replay at the trading re-arm
-- (all tables empty → instant, no scan). For a manual live-apply on populated
-- tables, add NOT VALID then VALIDATE in SEPARATE transactions per FK to avoid
-- a long lock, running the orphan check above between the two steps, e.g.:
--     ALTER TABLE live_trades ADD CONSTRAINT fk_live_trades_strategy
--       FOREIGN KEY (strategy_id) REFERENCES strategies(id)
--       ON DELETE RESTRICT NOT VALID;
--     ALTER TABLE live_trades VALIDATE CONSTRAINT fk_live_trades_strategy;
--
-- Idempotent: per-FK guard on pg_constraint + to_regclass on parent & child.

BEGIN;

DO $$
BEGIN
    -- live_trades → strategies
    IF to_regclass('strategies') IS NOT NULL
       AND to_regclass('live_trades') IS NOT NULL
       AND NOT EXISTS (
           SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_live_trades_strategy'
              AND conrelid = 'live_trades'::regclass
       ) THEN
        ALTER TABLE live_trades
          ADD CONSTRAINT fk_live_trades_strategy
          FOREIGN KEY (strategy_id) REFERENCES strategies(id)
          ON DELETE RESTRICT;
    END IF;

    -- risk_state → strategies
    IF to_regclass('strategies') IS NOT NULL
       AND to_regclass('risk_state') IS NOT NULL
       AND NOT EXISTS (
           SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_risk_state_strategy'
              AND conrelid = 'risk_state'::regclass
       ) THEN
        ALTER TABLE risk_state
          ADD CONSTRAINT fk_risk_state_strategy
          FOREIGN KEY (strategy_id) REFERENCES strategies(id)
          ON DELETE RESTRICT;
    END IF;

    -- nui_commands → strategies
    IF to_regclass('strategies') IS NOT NULL
       AND to_regclass('nui_commands') IS NOT NULL
       AND NOT EXISTS (
           SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_nui_commands_strategy'
              AND conrelid = 'nui_commands'::regclass
       ) THEN
        ALTER TABLE nui_commands
          ADD CONSTRAINT fk_nui_commands_strategy
          FOREIGN KEY (strategy_id) REFERENCES strategies(id)
          ON DELETE RESTRICT;
    END IF;
END $$;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('46_strategy_id_foreign_keys.sql', 'feffebbf9b5b4de84191df37d86535a5') ON CONFLICT DO NOTHING;
