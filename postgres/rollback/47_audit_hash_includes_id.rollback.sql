-- Rollback for 47_audit_hash_includes_id.sql — SEC-007.
--
-- Reverses SEC-007 by restoring migration 35's v1 hash formula, dropping the
-- verifier, dropping the hash_version column, and relaxing row_hash/prev_hash
-- back to nullable.
--
-- ⚠ DATA CAVEAT: any rows written AFTER the forward migration carry v2 hashes
-- (over id, length-prefixed, +detail/command_id). Once this rollback restores
-- the v1 trigger, NEW rows are hashed under v1 again, but the already-written
-- v2 rows are NOT rehashed — a v1-only verifier sees them as mismatches.
--
-- ⚠⚠ DO NOT rollback-then-reapply-forward on a POPULATED table. This rollback
-- DROPs the hash_version column; re-applying the forward migration re-ADDs it
-- with DEFAULT 1, which silently backfills EVERY surviving v2 row to
-- hash_version=1. The epoch labels are then physically destroyed and
-- unrecoverable, so even the epoch-aware verify_audit_chain() will recompute
-- those genuine v2 rows under the v1 formula and report them as tampered
-- (false positives). On a fresh init (empty table) this never happens. If you
-- must recover from this state, you cannot — the v2 rows must be re-derived
-- from an external source of truth or accepted as an epoch-loss event.
-- Therefore: roll back ONLY during a forensic incident, and do NOT forward-apply
-- again over the same populated table — rebuild from a fresh init instead.
--
-- Pre-flight refusal guard (same control as the 35 rollback): this removes a
-- security hardening, so refuse unless the operator opts in explicitly.
--   SET nui.audit_rollback_explicit = 'I_KNOW_WHAT_I_AM_DOING';
--   \i postgres/rollback/47_audit_hash_includes_id.rollback.sql
--
-- Idempotent: CREATE OR REPLACE, DROP ... IF EXISTS, guarded NOT NULL drop.

DO $$
BEGIN
    IF current_setting('nui.audit_rollback_explicit', true) IS DISTINCT FROM 'I_KNOW_WHAT_I_AM_DOING' THEN
        RAISE EXCEPTION
            'Refusing to rollback SEC-007 audit-hash hardening without explicit '
            'operator consent. Set: SET nui.audit_rollback_explicit = ''I_KNOW_WHAT_I_AM_DOING''; '
            'before re-running this file.';
    END IF;
END
$$;

BEGIN;

-- Step 5 (reverse): drop the epoch-aware verifier.
DROP FUNCTION IF EXISTS verify_audit_chain();

-- Step 3 (reverse): relax the hash columns back to nullable.
DO $$
BEGIN
    IF (SELECT attnotnull FROM pg_attribute
         WHERE attrelid = 'nui_audit_log'::regclass AND attname = 'row_hash') THEN
        ALTER TABLE nui_audit_log ALTER COLUMN row_hash DROP NOT NULL;
    END IF;
    IF (SELECT attnotnull FROM pg_attribute
         WHERE attrelid = 'nui_audit_log'::regclass AND attname = 'prev_hash') THEN
        ALTER TABLE nui_audit_log ALTER COLUMN prev_hash DROP NOT NULL;
    END IF;
END
$$;

-- Step 2 (reverse): restore migration 35's v1 hash function verbatim, so new
-- inserts revert to the pre-SEC-007 behaviour.
CREATE OR REPLACE FUNCTION compute_audit_hash() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE
  _prev TEXT;
BEGIN
  SELECT row_hash INTO _prev
    FROM nui_audit_log
   ORDER BY id DESC
   LIMIT 1;

  NEW.prev_hash := COALESCE(_prev, 'GENESIS');

  NEW.row_hash := encode(
    digest(
      COALESCE(NEW.prev_hash,         '') ||
      COALESCE(NEW.action,            '') ||
      COALESCE(NEW.strategy_id::text, '') ||
      COALESCE(NEW.payload,           '') ||
      COALESCE(NEW.result,            '') ||
      COALESCE(NEW.actor,             '') ||
      COALESCE(NEW.source,            '') ||
      COALESCE(NEW.ts::text,          ''),
      'sha256'
    ),
    'hex'
  );
  RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER aaa_compute_audit_hash
  BEFORE INSERT ON nui_audit_log
  FOR EACH ROW EXECUTE FUNCTION compute_audit_hash();

-- Step 2b (reverse): drop the v2 formula helper (the restored v1 trigger above
-- inlines its own formula and does not reference it).
DROP FUNCTION IF EXISTS audit_hash_v2(BIGINT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, DOUBLE PRECISION, TEXT, BIGINT);

-- Step 1 (reverse): drop the epoch column.
ALTER TABLE nui_audit_log DROP COLUMN IF EXISTS hash_version;

COMMIT;

-- Remove the schema_migrations ledger entry if the table exists.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class
         WHERE relname = 'schema_migrations' AND relkind = 'r'
    ) THEN
        DELETE FROM schema_migrations
         WHERE filename = '47_audit_hash_includes_id.sql';
    END IF;
END
$$;
