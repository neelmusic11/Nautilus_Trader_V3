-- 35_audit_log_immutability.sql — DP-01 · INT-AUDIT-001
--
-- Makes nui_audit_log tamper-proof:
--   1. Transfers ownership to postgres so nt_trading_ops cannot GRANT itself rights back.
--   2. Strips all mutation rights from nt_trading_ops; grants INSERT + SELECT only.
--   3. Adds prev_hash / row_hash columns and a BEFORE INSERT trigger that chains
--      every row to its predecessor using pgcrypto SHA-256.
--   4. Adds amendment columns (orig_id) so the reaper can record state changes as
--      new rows instead of UPDATEs (see commands.py).
--   5. Creates v_audit_log view that overlays the latest amendment on each original row.
--
-- Run order: after 27_manager_tables.sql on fresh init.
-- For existing deployments: run manually as postgres superuser with manager stopped.
--
-- Pre-migration checklist (run before applying):
--   SELECT pid, usename, state FROM pg_stat_activity
--    WHERE usename = 'nt_trading_ops' AND state != 'idle';
--   SELECT rolname FROM pg_roles WHERE rolname = 'backup_user';
--   SELECT tgname FROM pg_trigger WHERE tgrelid = 'nui_audit_log'::regclass;

-- Note: NO explicit BEGIN;/COMMIT; — under `psql -v ON_ERROR_STOP=1` an
-- explicit transaction would abort the whole permissions sequence on the
-- first hiccup, leaving REVOKEs/GRANTs partially applied in an inconsistent
-- state. Every individual REVOKE/GRANT/ALTER/CREATE below is idempotent
-- (REVOKE-then-REVOKE is a no-op; CREATE EXTENSION IF NOT EXISTS handles
-- re-runs; ALTER TABLE OWNER TO is idempotent at the privilege layer).
-- (A2.T3 Commit 0 fix.)

-- Step 1: pgcrypto (idempotent)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Step 2: Transfer ownership so nt_trading_ops cannot GRANT itself rights back
ALTER TABLE nui_audit_log OWNER TO postgres;

-- Step 3: Strip all rights from the manager's operational role
REVOKE ALL ON nui_audit_log FROM nt_trading_ops;

-- Step 4: Grant only INSERT + SELECT to the manager
GRANT INSERT, SELECT ON nui_audit_log TO nt_trading_ops;

-- Step 5: Explicit SELECT grant for backup_user
GRANT SELECT ON nui_audit_log TO backup_user;

-- Step 6: Amendment columns (idempotent)
ALTER TABLE nui_audit_log
  ADD COLUMN IF NOT EXISTS orig_id   BIGINT,
  ADD COLUMN IF NOT EXISTS row_hash  TEXT,
  ADD COLUMN IF NOT EXISTS prev_hash TEXT;

-- Step 7: Amendment integrity constraint (A2.T3 Commit 5 fix: wrapped in
-- existence guard because ALTER TABLE ADD CONSTRAINT lacks IF NOT EXISTS
-- syntax in PG < 16, and ON_ERROR_STOP=1 surfaces the re-apply error).
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_amendment_has_orig'
          AND conrelid = 'nui_audit_log'::regclass
    ) THEN
        ALTER TABLE nui_audit_log
          ADD CONSTRAINT chk_amendment_has_orig
          CHECK (action != 'audit_amendment' OR orig_id IS NOT NULL);
    END IF;
END
$$;

-- Step 8: Index for amendment lookups
CREATE INDEX IF NOT EXISTS idx_audit_amendments
  ON nui_audit_log (orig_id)
  WHERE action = 'audit_amendment';

-- Step 9: Hash-chain trigger
--   'aaa_' prefix sorts before other BEFORE INSERT triggers alphabetically.
--   ts is DOUBLE PRECISION (Unix epoch float) — cast ::text for hashing.
--   payload is TEXT — included directly, no ::jsonb cast.
--   source is NOT NULL — included in hash for full-row coverage.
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

-- A2.T3 Commit 5 fix: CREATE OR REPLACE TRIGGER (PG 14+) for idempotency
-- under ON_ERROR_STOP=1 re-apply. The original CREATE TRIGGER errors when
-- the trigger already exists.
CREATE OR REPLACE TRIGGER aaa_compute_audit_hash
  BEFORE INSERT ON nui_audit_log
  FOR EACH ROW EXECUTE FUNCTION compute_audit_hash();

-- Step 10: View — originals with latest amendment overlaid.
--   payload is TEXT: must cast ::jsonb to use ->> operator.
CREATE OR REPLACE VIEW v_audit_log AS
SELECT
  a.id,
  a.action,
  a.strategy_id,
  a.payload,
  COALESCE(amend.payload::jsonb->>'new_result', a.result) AS result,
  a.actor,
  a.source,
  a.ts,
  a.row_hash,
  a.prev_hash,
  amend.id   AS amendment_id,
  amend.ts   AS amended_at,
  amend.actor AS amended_by
FROM nui_audit_log a
LEFT JOIN LATERAL (
  SELECT id, payload, ts, actor
    FROM nui_audit_log
   WHERE action = 'audit_amendment' AND orig_id = a.id
   ORDER BY id DESC
   LIMIT 1
) amend ON true
WHERE a.action != 'audit_amendment';

INSERT INTO schema_migrations(filename, checksum) VALUES ('35_audit_log_immutability.sql', 'a9e6a76fdc1c2eaeeeeacc9d13c20659') ON CONFLICT DO NOTHING;
