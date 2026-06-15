-- Rollback for 46_strategy_id_foreign_keys.sql (F-008 SCH-009).
--
-- Drops the three strategy_id → strategies(id) foreign keys. After rollback,
-- strategy_id is unconstrained text again (orphaned strategy_ids become
-- possible). No data is mutated.
--
-- Idempotent: per-FK guard on pg_constraint existence + to_regclass.

BEGIN;

DO $$
BEGIN
    IF to_regclass('live_trades') IS NOT NULL AND EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'fk_live_trades_strategy'
           AND conrelid = 'live_trades'::regclass
    ) THEN
        ALTER TABLE live_trades DROP CONSTRAINT fk_live_trades_strategy;
    END IF;

    IF to_regclass('risk_state') IS NOT NULL AND EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'fk_risk_state_strategy'
           AND conrelid = 'risk_state'::regclass
    ) THEN
        ALTER TABLE risk_state DROP CONSTRAINT fk_risk_state_strategy;
    END IF;

    IF to_regclass('nui_commands') IS NOT NULL AND EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'fk_nui_commands_strategy'
           AND conrelid = 'nui_commands'::regclass
    ) THEN
        ALTER TABLE nui_commands DROP CONSTRAINT fk_nui_commands_strategy;
    END IF;
END $$;

COMMIT;
