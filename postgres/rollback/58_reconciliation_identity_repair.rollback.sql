-- Rollback for 58_reconciliation_identity_repair.sql.
--
-- This removes only the identity-repair feature schema.  It NEVER reverses a
-- live_trades.nt_position_id rebind: any inverse operation requires a fresh,
-- proof-backed operator action.  This rollback is deliberately fail-closed and
-- refuses to discard nonterminal repair work; resolve or supersede that work
-- through the normal ledger lifecycle before running this script.

BEGIN;

-- Ownership/provenance preflight. Migration 58 is fresh-install only, so its
-- exact ledger checksum and every migration-owned live_trades column must be
-- present. The legacy index name must still be free after the forward migration
-- dropped it; never accept an unrelated definition through IF NOT EXISTS.
DO $$
DECLARE
    expected_migration_checksum CONSTANT TEXT := 'e53761ad6a64b202962a8ec7966e1d1d';
    installed_checksum TEXT;
    owned_column_count INTEGER;
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION
            'refusing rollback: migration 58 ledger ownership is absent or mismatched'
            USING ERRCODE = '55000';
    END IF;
    EXECUTE $q$
        SELECT checksum
          FROM public.schema_migrations
         WHERE filename = '58_reconciliation_identity_repair.sql'
    $q$ INTO installed_checksum;
    IF installed_checksum IS DISTINCT FROM expected_migration_checksum THEN
        RAISE EXCEPTION
            'refusing rollback: migration 58 ledger ownership is absent or mismatched'
            USING ERRCODE = '55000';
    END IF;

    SELECT count(*)
      INTO owned_column_count
      FROM pg_attribute
     WHERE attrelid = 'public.live_trades'::regclass
       AND attnum > 0 AND NOT attisdropped
       AND attname IN (
           'account_id', 'declared_position_mode', 'position_mode_source',
           'nt_strategy_id', 'instrument_id', 'manager_strategy_id',
           'cache_position_id', 'opening_client_order_id', 'identity_revision'
       );
    IF owned_column_count <> 9 THEN
        RAISE EXCEPTION
            'refusing rollback: migration 58 live_trades ownership is incomplete'
            USING ERRCODE = '55000';
    END IF;
    IF to_regclass('public.uniq_live_trades_open') IS NOT NULL THEN
        RAISE EXCEPTION
            'refusing rollback: legacy index name is already occupied'
            USING ERRCODE = '55000';
    END IF;
END;
$$;

DO $$
DECLARE
    has_nonterminal BOOLEAN := FALSE;
    has_active_rebind_command BOOLEAN := FALSE;
    has_legacy_open_collision BOOLEAN := FALSE;
    broken_terminal_audit_chain BOOLEAN := FALSE;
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
        SELECT EXISTS (
            SELECT 1
              FROM reconciliation_identity_repairs AS r
             WHERE r.lifecycle_state IN ('operator_repaired', 'auto_repaired')
               AND (
                   (
                       SELECT count(*)
                         FROM reconciliation_identity_repair_audit AS a
                        WHERE a.repair_id = r.id
                          AND a.event_type = 'identity_rebind_committed'
                          AND a.candidate_version = r.candidate_version
                          AND a.command_id = r.repair_command_id
                          AND a.evidence_snapshot_hash = r.evidence_snapshot_hash
                          AND a.after_snapshot IS NOT DISTINCT FROM r.repair_after_snapshot
                   ) <> 1
                   OR (
                       SELECT count(*)
                         FROM reconciliation_identity_repair_audit AS verification
                         JOIN reconciliation_identity_repair_audit AS committed
                           ON committed.repair_id = r.id
                          AND committed.event_type = 'identity_rebind_committed'
                          AND committed.candidate_version = r.candidate_version
                          AND committed.command_id = r.repair_command_id
                          AND committed.evidence_snapshot_hash = r.evidence_snapshot_hash
                          AND committed.after_snapshot IS NOT DISTINCT FROM r.repair_after_snapshot
                        WHERE verification.repair_id = r.id
                          AND verification.event_type = 'verification_verified'
                          AND verification.candidate_version = r.candidate_version
                          AND verification.command_id = r.repair_command_id
                          AND verification.evidence_snapshot_hash = r.evidence_snapshot_hash
                          AND verification.to_lifecycle_state = r.lifecycle_state
                          AND verification.created_at >= committed.created_at
                          AND verification.created_at >= r.repair_committed_at
                          AND verification.id > committed.id
                          AND jsonb_typeof(committed.after_snapshot) = 'object'
                          AND committed.after_snapshot->>'journal_trade_id'
                                = r.journal_trade_id::TEXT
                          AND committed.after_snapshot->>'cache_position_id'
                                = r.cache_position_id
                          AND committed.after_snapshot->>'identity_revision'
                                = (r.journal_identity_revision + 1)::TEXT
                          AND committed.after_snapshot->>'candidate_version'
                                = r.candidate_version::TEXT
                          AND committed.after_snapshot->>'evidence_snapshot_hash'
                                = r.evidence_snapshot_hash
                          AND jsonb_typeof(verification.detail->'readiness_receipt')
                                = 'object'
                          AND verification.detail->>'verification_state' = 'verified'
                          AND verification.detail->>'verification_outcome' = 'verified'
                          AND verification.detail->'readiness_receipt'->>'committed_position_id'
                                    = committed.after_snapshot->>'cache_position_id'
                          AND verification.detail->'readiness_receipt'->>'manager_strategy_id'
                                    = r.manager_strategy_id
                          AND verification.detail->'readiness_receipt'->>'nt_strategy_id'
                                    = r.nt_strategy_id
                          AND verification.detail->'readiness_receipt'->>'venue'
                                    = r.venue
                          AND verification.detail->'readiness_receipt'->>'client_id'
                                    = r.readiness_client_id
                          AND verification.detail->'readiness_receipt'->>'account_id'
                                    = r.account_id
                          AND verification.detail->'readiness_receipt'->>'instrument_id'
                                    = r.cache_instrument_id
                          AND verification.detail->'readiness_receipt'->>'opening_order_id'
                                    = r.cache_opening_client_order_id
                          AND verification.detail->'readiness_receipt'->>'position_mode'
                                    = r.position_mode
                          AND verification.detail->'readiness_receipt'->>'position_side'
                                    = r.cache_direction
                          AND jsonb_typeof(verification.detail->'verification_result')
                                = 'object'
                          AND verification.detail->'verification_result'->>'repair_id'
                                    = r.id::TEXT
                          AND verification.detail->'verification_result'->>'command_id'
                                    = r.repair_command_id::TEXT
                          AND verification.detail->'verification_result'->>'candidate_version'
                                    = r.candidate_version::TEXT
                          AND verification.detail->'verification_result'->>'verification_state'
                                    = 'verified'
                          AND verification.detail->'verification_result'->>'lifecycle_state'
                                    = r.lifecycle_state
                   ) <> 1
               )
        ) INTO broken_terminal_audit_chain;
        IF broken_terminal_audit_chain THEN
            RAISE EXCEPTION
                'refusing rollback: repaired candidate audit chain is incomplete or ambiguous'
                USING ERRCODE = '55000';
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

-- Task 18 rollback restores the migration-42 retention contract before the
-- verification columns are removed.  It does not delete any command row.
CREATE OR REPLACE FUNCTION prune_operational_logs(
    p_equity_days              int DEFAULT 90,
    p_notification_days        int DEFAULT 90,
    p_strategy_events_days     int DEFAULT 7,
    p_nui_strategy_events_days int DEFAULT 30,
    p_component_state_days     int DEFAULT 30,
    p_nui_commands_days        int DEFAULT 30
)
RETURNS TABLE(tbl text, deleted bigint)
LANGUAGE plpgsql
AS $fn$
DECLARE
    _n bigint;
BEGIN
    DELETE FROM equity_snapshots
     WHERE ts < extract(epoch FROM now() - make_interval(days => p_equity_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'equity_snapshots'; deleted := _n; RETURN NEXT;
    DELETE FROM notification_events
     WHERE created_at < extract(epoch FROM now() - make_interval(days => p_notification_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'notification_events'; deleted := _n; RETURN NEXT;
    DELETE FROM events
     WHERE category = 'strategy'
       AND created_at < now() - make_interval(days => p_strategy_events_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:strategy'; deleted := _n; RETURN NEXT;
    DELETE FROM events
     WHERE category = 'nui_strategy'
       AND created_at < now() - make_interval(days => p_nui_strategy_events_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:nui_strategy'; deleted := _n; RETURN NEXT;
    DELETE FROM events
     WHERE category = 'component_state'
       AND created_at < now() - make_interval(days => p_component_state_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:component_state'; deleted := _n; RETURN NEXT;
    DELETE FROM nui_commands
     WHERE status IN ('done', 'failed')
       AND COALESCE(completed_at, issued_at)
           < extract(epoch FROM now() - make_interval(days => p_nui_commands_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'nui_commands'; deleted := _n; RETURN NEXT;
    RETURN;
END;
$fn$;

COMMENT ON FUNCTION prune_operational_logs(int, int, int, int, int, int) IS
    'F-006: prune unbounded operational/log tables by age (terminal rows only for '
    'nui_commands). Excludes nui_audit_log (immutable/hash-chained). Returns '
    'per-table deleted counts. Scheduled nightly via postgres/scheduler/crontab.';

DROP INDEX IF EXISTS uq_nui_commands_rebind_identity_repair;
ALTER TABLE IF EXISTS nui_commands
  DROP CONSTRAINT IF EXISTS fk_nui_commands_identity_repair;
ALTER TABLE IF EXISTS nui_commands
  DROP CONSTRAINT IF EXISTS chk_nui_commands_rebind_identity_repair_reference;
ALTER TABLE IF EXISTS nui_commands
  DROP CONSTRAINT IF EXISTS chk_nui_commands_identity_repair_verification_state;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS identity_repair_verification_last_error;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS identity_repair_verification_next_attempt_ts;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS identity_repair_verification_attempts;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS identity_repair_verification_lease_expires_ts;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS identity_repair_verification_lease_id;
ALTER TABLE IF EXISTS nui_commands DROP COLUMN IF EXISTS identity_repair_verification_state;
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
DROP FUNCTION IF EXISTS read_reconciliation_identity_repair_model(BIGINT, INTEGER, INTEGER);
DROP FUNCTION IF EXISTS record_reconciliation_identity_repair_observation(JSONB);
DROP FUNCTION IF EXISTS reconciliation_identity_repair_framed_sha256(TEXT, TEXT[]);
DROP FUNCTION IF EXISTS claim_reconciliation_identity_repair_command(
  BIGINT, TEXT, DOUBLE PRECISION
);
DROP FUNCTION IF EXISTS claim_reconciliation_identity_repair_verification(
  BIGINT, TEXT, DOUBLE PRECISION
);
DROP FUNCTION IF EXISTS finalize_reconciliation_identity_repair_verification(
  BIGINT, TEXT, INTEGER, TEXT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS recover_reconciliation_identity_repair_command(BIGINT);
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
CREATE UNIQUE INDEX uniq_live_trades_open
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
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'identity_repair_manager') THEN
        REVOKE CONNECT ON DATABASE nt_trading FROM identity_repair_manager;
        REVOKE USAGE ON SCHEMA public FROM identity_repair_manager;
        REVOKE identity_repair_intent FROM identity_repair_manager;
    END IF;
END;
$$;
DROP ROLE IF EXISTS identity_repair_manager;
DROP ROLE IF EXISTS identity_repair_intent;
DROP ROLE IF EXISTS identity_repair_owner;

DELETE FROM schema_migrations WHERE filename = '58_reconciliation_identity_repair.sql';

COMMIT;
