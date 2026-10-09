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
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_observations_append_only
  ON reconciliation_identity_repair_observations;
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_audit_append_only
  ON reconciliation_identity_repair_audit;

DROP FUNCTION IF EXISTS reconciliation_identity_repair_reject_mutation();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_terminal_immutability();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_predecessor();
DROP FUNCTION IF EXISTS enforce_reconciliation_identity_repair_initial_receipt();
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

DROP INDEX IF EXISTS idx_live_trades_identity_scope_open;
DROP TRIGGER IF EXISTS trg_live_trades_identity_revision ON live_trades;
DROP FUNCTION IF EXISTS increment_live_trade_identity_revision();
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS identity_revision;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS position_mode;
ALTER TABLE IF EXISTS live_trades DROP COLUMN IF EXISTS account_id;

DELETE FROM schema_migrations WHERE filename = '58_reconciliation_identity_repair.sql';

COMMIT;
