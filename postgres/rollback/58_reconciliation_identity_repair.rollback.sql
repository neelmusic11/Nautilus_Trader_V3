-- Rollback for 58_reconciliation_identity_repair.sql.
--
-- This removes only the identity-repair feature schema.  It NEVER reverses a
-- live_trades.nt_position_id rebind: any inverse operation requires a fresh,
-- proof-backed operator action.  This rollback is deliberately fail-closed and
-- refuses to discard nonterminal repair work; resolve or supersede that work
-- through the normal ledger lifecycle before running this script.

BEGIN;

DO $$
DECLARE
    has_nonterminal BOOLEAN := FALSE;
    has_active_rebind_command BOOLEAN := FALSE;
    has_legacy_open_collision BOOLEAN := FALSE;
BEGIN
    IF to_regclass('reconciliation_identity_repairs') IS NOT NULL THEN
        EXECUTE $q$
            SELECT EXISTS (
                SELECT 1
                  FROM reconciliation_identity_repairs
                 WHERE lifecycle_state NOT IN (
                    'auto_repaired', 'operator_repaired', 'verification_failed',
                    'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
                 )
            )
        $q$ INTO has_nonterminal;
        IF has_nonterminal THEN
            RAISE EXCEPTION
                'refusing rollback: nonterminal reconciliation identity-repair candidate exists; resolve or supersede it first';
        END IF;
    END IF;
    IF to_regclass('nui_commands') IS NOT NULL THEN
        EXECUTE $q$
            SELECT EXISTS (
                SELECT 1
                  FROM nui_commands
                 WHERE command = 'rebind_position_identity'
                   AND status IN ('pending', 'processing')
            )
        $q$ INTO has_active_rebind_command;
        IF has_active_rebind_command THEN
            RAISE EXCEPTION
                'refusing rollback: active rebind_position_identity command exists; complete or fail it first';
        END IF;
    END IF;
    IF to_regclass('live_trades') IS NOT NULL THEN
        SELECT EXISTS (
            SELECT 1
              FROM live_trades
             WHERE status = 'open'
             GROUP BY strategy_id, symbol, pos_dir
            HAVING count(*) > 1
        ) INTO has_legacy_open_collision;
        IF has_legacy_open_collision THEN
            RAISE EXCEPTION
                'refusing rollback: legacy open-trade uniqueness would collide; quarantine or close the duplicate exact-scope rows first';
        END IF;
    END IF;
END;
$$;

DROP INDEX IF EXISTS uq_nui_commands_rebind_identity_repair;
ALTER TABLE IF EXISTS nui_commands
  DROP CONSTRAINT IF EXISTS fk_nui_commands_identity_repair;
ALTER TABLE IF EXISTS nui_commands
  DROP CONSTRAINT IF EXISTS chk_nui_commands_rebind_identity_repair_reference;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS identity_repair_version;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS identity_repair_id;

-- Remove every trigger before its function/table.  The predecessor function
-- references the candidate composite row type, so dropping the table first
-- would leave a dependency failure (or require an unsafe CASCADE).
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_00_scope_lock
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_10_initial_state
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_transition
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_monotonic
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_immutable_fields
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_initial_receipt
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_predecessor
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_terminal_immutability
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_lifecycle_audit
  ON reconciliation_identity_repairs;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_observations_append_only
  ON reconciliation_identity_repair_observations;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_audit_append_only
  ON reconciliation_identity_repair_audit;
DROP TRIGGER IF EXISTS trg_nui_commands_00_identity_repair_owner ON nui_commands;

DROP FUNCTION IF EXISTS reconciliation_identity_repair_reject_mutation();
DROP FUNCTION IF EXISTS append_reconciliation_identity_repair_lifecycle_audit();
DROP FUNCTION IF EXISTS record_reconciliation_identity_repair_observation(JSONB);
DROP FUNCTION IF EXISTS reconciliation_identity_repair_framed_sha256(TEXT, TEXT[]);
DROP FUNCTION IF EXISTS claim_reconciliation_identity_repair_command(
  BIGINT, TEXT, DOUBLE PRECISION
);
DROP FUNCTION IF EXISTS create_reconciliation_identity_repair_command(
  BIGINT, BIGINT, TEXT
);
DROP FUNCTION IF EXISTS transition_reconciliation_identity_repair_lifecycle(
  BIGINT, BIGINT, TEXT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS apply_reconciliation_identity_repair(
  BIGINT, BIGINT, TEXT, TEXT, BIGINT, TEXT, TEXT, TEXT, BIGINT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_command_owner();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_terminal_immutability();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_predecessor();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_initial_receipt();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_initial_state();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_immutable_fields();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_monotonic();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_transition();
DROP FUNCTION IF EXISTS reconciliation_identity_repair_allowed_transition(TEXT, TEXT);
DROP FUNCTION IF EXISTS lock_reconciliation_identity_repair_candidate_scope();
DROP FUNCTION IF EXISTS lock_reconciliation_identity_repair_scope(TEXT, TEXT, TEXT, TEXT, TEXT);

DROP TABLE IF EXISTS reconciliation_identity_repair_audit;
DROP TABLE IF EXISTS reconciliation_identity_repair_observations;
DROP TABLE IF EXISTS reconciliation_identity_repair_control;
DROP TABLE IF EXISTS reconciliation_identity_repair_scope_guards;
DROP TABLE IF EXISTS reconciliation_identity_repairs;

DROP INDEX IF EXISTS uq_live_trades_complete_identity_open;
DROP INDEX IF EXISTS uq_live_trades_incomplete_identity_open;
CREATE UNIQUE INDEX IF NOT EXISTS uniq_live_trades_open
    ON live_trades (strategy_id, symbol, pos_dir)
    WHERE status = 'open';
DROP TRIGGER IF EXISTS trg_live_trades_00_identity_repair_owner ON live_trades;
DROP TRIGGER IF EXISTS trg_live_trades_identity_revision ON live_trades;
DROP FUNCTION IF EXISTS enforce_live_trade_identity_repair_owner();
DROP FUNCTION IF EXISTS increment_live_trade_identity_revision();
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS identity_revision;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS opening_client_order_id;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS cache_position_id;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS manager_strategy_id;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS instrument_id;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS nt_strategy_id;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS position_mode_source;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS declared_position_mode;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS account_id;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'identity_repair_owner') THEN
        REVOKE SELECT ON live_trades, nui_commands FROM identity_repair_owner;
        REVOKE UPDATE (nt_position_id) ON live_trades FROM identity_repair_owner;
        REVOKE UPDATE (
            status, lifecycle_state, acked_at, completed_at, lease_expires_ts,
            lease_id, retry_count, error_detail, payload
        ) ON nui_commands FROM identity_repair_owner;
        REVOKE INSERT ON nui_commands FROM identity_repair_owner;
        REVOKE USAGE, SELECT ON SEQUENCE nui_commands_id_seq FROM identity_repair_owner;
    END IF;
END;
$$;

DROP ROLE IF EXISTS identity_repair_executor;
DROP ROLE IF EXISTS identity_repair_intent;
DROP ROLE IF EXISTS identity_repair_owner;

DELETE FROM schema_migrations WHERE filename = '58_reconciliation_identity_repair.sql';

COMMIT;
