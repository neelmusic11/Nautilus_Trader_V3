-- Rollback for 35_audit_log_immutability.sql — DP-01 · INT-AUDIT-001.
--
-- A3.T5-β.1 finding #13: PR_STACK_REVIEW_2026_05_28.md identified this
-- rollback as MISSING — `test_h_schema_rollbacks::test_every_init_has_a_rollback`
-- was shipping RED on PR #5. This file closes that gap.
--
-- Reverses the forward migration's:
--   * Hash-chain BEFORE INSERT trigger
--   * compute_audit_hash() function
--   * v_audit_log view
--   * amendment integrity CHECK constraint
--   * amendment + hash columns (orig_id, row_hash, prev_hash)
--   * idx_audit_amendments index
--   * GRANTs to backup_user
--   * Restored manager-side ALL privileges + ownership
--
-- Pre-flight refusal guard
-- ────────────────────────
-- This rollback REMOVES a security control (audit-log immutability).
-- Running it by mistake — e.g. inside an automated CI rerun loop —
-- silently re-opens an attack surface that the SOC depends on. Refuse
-- unless the operator explicitly sets a session-level GUC.
--
-- To run this rollback in a forensic incident:
--   SET nui.audit_rollback_explicit = 'I_KNOW_WHAT_I_AM_DOING';
--   \i postgres/rollback/35_audit_log_immutability.rollback.sql
--
-- The CI gate `test_every_init_has_a_rollback` (in
-- tests/test_h_schema_rollbacks.py) just checks the file exists. It
-- doesn't run this SQL. The guard below is for protection against
-- accidental manual execution.
--
-- Note: NO explicit BEGIN;/COMMIT; — same rationale as the forward
-- migration. Every statement below is idempotent under re-apply.

DO $$
BEGIN
    IF current_setting('nui.audit_rollback_explicit', true) IS DISTINCT FROM 'I_KNOW_WHAT_I_AM_DOING' THEN
        RAISE EXCEPTION
            'Refusing to rollback audit-log immutability without explicit '
            'operator consent. Set: SET nui.audit_rollback_explicit = ''I_KNOW_WHAT_I_AM_DOING''; '
            'before re-running this file.';
    END IF;
END
$$;

-- Step 10 (reverse): drop the overlay view.
DROP VIEW IF EXISTS v_audit_log;

-- Step 9 (reverse): drop the hash-chain trigger + function.
DROP TRIGGER IF EXISTS aaa_compute_audit_hash ON nui_audit_log;
DROP FUNCTION IF EXISTS compute_audit_hash();

-- Step 8 (reverse): drop the amendment-lookup index.
DROP INDEX IF EXISTS idx_audit_amendments;

-- Step 7 (reverse): drop the amendment integrity CHECK constraint.
-- Guarded because PG < 16 has no `DROP CONSTRAINT IF EXISTS` syntax
-- pre-existing-aware (it actually does support IF EXISTS in 14+, but
-- the existence guard is defensible and idempotent).
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'chk_amendment_has_orig'
           AND conrelid = 'nui_audit_log'::regclass
    ) THEN
        ALTER TABLE nui_audit_log DROP CONSTRAINT chk_amendment_has_orig;
    END IF;
END
$$;

-- Step 6 (reverse): drop the amendment + hash columns.
ALTER TABLE nui_audit_log
  DROP COLUMN IF EXISTS prev_hash,
  DROP COLUMN IF EXISTS row_hash,
  DROP COLUMN IF EXISTS orig_id;

-- Step 5 (reverse): revoke backup_user's SELECT.
-- Guarded because backup_user is created in 02a_pgbackrest_role.sql and
-- may be absent on a partial-init cluster (revoking from a non-existent
-- role errors).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'backup_user') THEN
        REVOKE SELECT ON nui_audit_log FROM backup_user;
    END IF;
END
$$;

-- Step 4 (reverse): drop the manager's INSERT + SELECT grants (they're
-- about to be replaced with ALL).
REVOKE INSERT, SELECT ON nui_audit_log FROM nt_trading_ops;

-- Step 3 (reverse): restore ALL rights to nt_trading_ops. The forward
-- migration revoked everything; this re-grants the canonical pre-35
-- privilege state (matches the GRANTs the table received via the
-- defaults inherited from postgres when it was first created in
-- 27_manager_tables.sql).
GRANT ALL ON nui_audit_log TO nt_trading_ops;

-- Step 2 (reverse): transfer ownership back. nt_trading_ops is the
-- canonical owner pre-35.
ALTER TABLE nui_audit_log OWNER TO nt_trading_ops;

-- Step 1 (reverse — NOT reversed):
-- pgcrypto is shared infrastructure used by many migrations (e.g.
-- gen_random_uuid in operator session generation pre-A3.T5-β.1, digest
-- in any other hash-using path). Dropping the extension would break
-- unrelated functionality. Leave it.

-- Remove the schema_migrations ledger entry if the table exists.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class
         WHERE relname = 'schema_migrations' AND relkind = 'r'
    ) THEN
        DELETE FROM schema_migrations
         WHERE filename = '35_audit_log_immutability.sql';
    END IF;
END
$$;
