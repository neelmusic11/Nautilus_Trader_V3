-- 47_audit_hash_includes_id.sql — SEC-007 (audit-hash binds row identity)
--
-- PG_AUDIT_01 (2026-06-07) SEC-007: the hash-chain trigger from
-- 35_audit_log_immutability.sql computes row_hash over the row's content
-- (action/strategy_id/payload/result/actor/source/ts) and prev_hash, but NOT
-- over the row's own serial identity `id`. It also (a) leaves row_hash/prev_hash
-- nullable, (b) concatenates fields with no separator (a field-boundary
-- ambiguity), (c) omits `detail` and `command_id` despite claiming "full-row
-- coverage", and (d) renders `ts` (DOUBLE PRECISION) via bare `::text`, whose
-- output depends on the session `extra_float_digits` — so a row written under
-- one setting and re-hashed under another reads as tampered.
--
-- This migration introduces a "v2" hash that fixes all of the above and ships a
-- verifier so the chain is testable:
--   * audit_hash_v2() — ONE canonical, IMMUTABLE formula used by BOTH the
--     INSERT trigger and the verifier (so the two can never drift). It binds
--     the row id, a 'v2' version tag, AND every content column (incl. detail +
--     command_id), encodes each field length-prefixed `len:value` (NULL → 'N')
--     so embedded separators in free-text fields cannot shift boundaries, and
--     renders ts as a canonical numeric(20,6) (deterministic regardless of
--     extra_float_digits).
--   * compute_audit_hash() trigger — takes a per-table advisory xact lock so
--     concurrent appenders cannot read the same chain head and fork the chain,
--     stamps hash_version=2, and delegates to audit_hash_v2(). Pinned
--     search_path (it is SECURITY DEFINER).
--   * hash_version column (SMALLINT NOT NULL DEFAULT 1): the epoch each row was
--     hashed under travels WITH the row. Pre-existing rows backfill to 1; the
--     trigger stamps new rows 2. Verification is epoch-aware per-row with no
--     external boundary state.
--   * row_hash / prev_hash → NOT NULL.
--   * verify_audit_chain() — walks the chain in id order, recomputes each row
--     under its declared epoch (v1 = migration 35's frozen formula; v2 =
--     audit_hash_v2()), and checks the prev_hash linkage. Zero rows = intact.
--
-- Run order: after 35_audit_log_immutability.sql. On FRESH init the table is
-- empty when this runs, so every audit row is written under v2 from the start
-- (no epoch split, no seal needed). The v1 epoch + seal only matter on an
-- in-place live APPLY where v1 rows already exist — see the APPLY runbook.
--
-- ─── THREAT MODEL & RESIDUAL LIMITS (be honest about what this does NOT do) ──
-- The protected attackers are the application INSERT+SELECT roles: nt_trading_ops
-- (the manager) and strategy_user (27_manager_tables.sql:132-140) — both have
-- INSERT+SELECT on nui_audit_log and nothing more. The trigger is owned by
-- postgres and fires on every INSERT (incl. COPY) and cannot be disabled by
-- those roles, so neither can write a v1-labeled or unhashed row, choose
-- hash_version, or UPDATE/DELETE. Against those attackers the chain is
-- append-only and tamper-evident.
-- Residual limits (pre-existing in the migration-35 design; SEC-007 does NOT
-- close these — tracked as a follow-up, deferred 2026-06-15):
--   * An owner/superuser (full DB compromise) can UPDATE/DELETE and recompute
--     hashes, or DROP the table outright — no in-DB chain defends against that.
--     In particular tail-truncation (deleting the most recent rows) leaves a
--     shorter, internally-valid chain that verify_audit_chain() reports clean;
--     detecting it needs an external/append-only head anchor (not built here).
--   * verify_audit_chain() is not yet run on a schedule, so tamper-evidence is
--     latent until someone invokes it (operational wiring is re-arm-coupled).
--   * detail/command_id are now hashed, but a privileged attacker who rewrites
--     them and re-chains the tail is still only bounded by the points above.
--   * AVAILABILITY (not integrity): pg_advisory_lock is executable by PUBLIC, so
--     an INSERT-capable role could hold the chain lock key and stall new audit
--     writes (denial-of-audit). It cannot alter existing rows, and an INSERT-only
--     attacker could equally just stop emitting audit rows — so this is a
--     nuisance, not a tamper vector. The key (hashtext('nui_audit_log_hash_chain'))
--     shares the cluster-wide 64-bit advisory space with other advisory-lock
--     users (pg_trade_writer, admin backup lock); a hashtext collision would only
--     cause spurious cross-contention (a liveness nuisance), never an integrity
--     issue.
--
-- ─────────────────────────────────────────────────────────────────────────
-- ⚠ APPLY-GATED — NOT to be applied to the live DB outside the trading re-arm.
--
-- FRESH init (re-arm rebuild / disaster recovery): replayed automatically;
-- nothing extra to do (table empty → all rows v2, no seal).
--
-- LIVE in-place apply — run as a SUPERUSER / the table owner (postgres), with
-- the manager STOPPED (the SET NOT NULL below takes ACCESS EXCLUSIVE and scans
-- the table once; run as nt_trading_ops would risk its 5s lock_timeout):
--   PRE-APPLY CHECK 1 — no NULL hashes (SET NOT NULL would fail otherwise;
--   there should be none, but confirm):
--       SELECT COUNT(*) FROM nui_audit_log
--        WHERE row_hash IS NULL OR prev_hash IS NULL;        -- must be 0
--   PRE-APPLY CHECK 2 — capture the v1 chain head BEFORE the function swap:
--       SELECT MAX(id), (SELECT row_hash FROM nui_audit_log ORDER BY id DESC LIMIT 1)
--         FROM nui_audit_log;
--
--   Then run THIS file, and IMMEDIATELY — same session, before re-enabling
--   manager writes — SEAL the v1 epoch. The seal is just the first v2 row (it
--   chains to the v1 head via prev_hash exactly as any row chains to its
--   predecessor — it is NOT a special cryptographic anchor); its value is that
--   its payload RECORDS the boundary (max v1 id + head hash) as chain-protected
--   data, giving operators an explicit, queryable epoch boundary to triage from:
--       INSERT INTO nui_audit_log (source, actor, action, result, payload)
--       SELECT 'system', 'rearm-migration', 'audit_hash_epoch_seal', 'sealed',
--              json_build_object(
--                'sealed_epoch',       1,
--                'boundary_max_id',    (SELECT COALESCE(MAX(id), 0) FROM nui_audit_log WHERE hash_version = 1),
--                'boundary_head_hash', (SELECT row_hash FROM nui_audit_log
--                                        WHERE hash_version = 1 ORDER BY id DESC LIMIT 1)
--              )::text;
--   FINALLY verify the whole chain — must return 0 rows:
--       SELECT * FROM verify_audit_chain();
--   If it does NOT, triage BEFORE trusting it: a pre-existing row that predates
--   migration 35 (or was written with the trigger disabled) is stamped v1 by
--   the column default and will fail the v1 branch — that is a historical data
--   issue to investigate, not necessarily live tampering.
-- ─────────────────────────────────────────────────────────────────────────
--
-- Idempotent under ON_ERROR_STOP=1 re-apply: ADD COLUMN IF NOT EXISTS,
-- CREATE OR REPLACE for every function/trigger, guarded SET NOT NULL.
--
-- Wrapped in a single transaction (unlike migration 35, which deliberately
-- avoided one for its REVOKE/GRANT permission sequence): every statement here
-- is pure idempotent DDL, so all-or-nothing is the safer choice — a partial
-- apply cannot leave a half-built hash function.

BEGIN;

-- Step 1: self-describing epoch column. NOT NULL DEFAULT 1 backfills every
-- pre-existing (v1) row to 1; the trigger stamps new rows with 2. On fresh
-- init the table is empty so no backfill occurs and all rows arrive as v2.
ALTER TABLE nui_audit_log
  ADD COLUMN IF NOT EXISTS hash_version SMALLINT NOT NULL DEFAULT 1;

-- Step 2: the canonical v2 formula — the SINGLE source of truth shared by the
-- trigger and the verifier (they cannot drift because there is one function).
--   * Length-prefixed `len:value` encoding (NULL → 'N') makes the concatenation
--     injective: embedded characters in free-text fields cannot shift field
--     boundaries (the v1 no-separator concat could not guarantee this).
--   * ts rendered as numeric(20,6): deterministic regardless of the session
--     extra_float_digits (bare DOUBLE::text is not).
--   * 'v2' tag is bound into the digest, so a row's hash_version cannot be
--     flipped without breaking row_hash.
--   * IMMUTABLE: output depends only on the arguments.
CREATE OR REPLACE FUNCTION audit_hash_v2(
  _id         BIGINT,
  _prev       TEXT,
  _action     TEXT,
  _strategy   TEXT,
  _payload    TEXT,
  _result     TEXT,
  _actor      TEXT,
  _source     TEXT,
  _ts         DOUBLE PRECISION,
  _detail     TEXT,
  _command_id BIGINT
) RETURNS TEXT
LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, public
AS $$
  SELECT encode(
    digest(
      'v2'
      || CASE WHEN _id        IS NULL THEN 'N' ELSE octet_length(_id::text)        ::text || ':' || _id::text END
      || CASE WHEN _prev      IS NULL THEN 'N' ELSE octet_length(_prev)            ::text || ':' || _prev END
      || CASE WHEN _action    IS NULL THEN 'N' ELSE octet_length(_action)          ::text || ':' || _action END
      || CASE WHEN _strategy  IS NULL THEN 'N' ELSE octet_length(_strategy)        ::text || ':' || _strategy END
      || CASE WHEN _payload   IS NULL THEN 'N' ELSE octet_length(_payload)         ::text || ':' || _payload END
      || CASE WHEN _result    IS NULL THEN 'N' ELSE octet_length(_result)          ::text || ':' || _result END
      || CASE WHEN _actor     IS NULL THEN 'N' ELSE octet_length(_actor)           ::text || ':' || _actor END
      || CASE WHEN _source    IS NULL THEN 'N' ELSE octet_length(_source)          ::text || ':' || _source END
      || CASE WHEN _ts        IS NULL THEN 'N' ELSE octet_length(_ts::numeric(20,6)::text)::text || ':' || _ts::numeric(20,6)::text END
      || CASE WHEN _detail    IS NULL THEN 'N' ELSE octet_length(_detail)          ::text || ':' || _detail END
      || CASE WHEN _command_id IS NULL THEN 'N' ELSE octet_length(_command_id::text)::text || ':' || _command_id::text END,
      'sha256'
    ),
    'hex'
  );
$$;

-- Step 3: trigger — serialize appenders, stamp v2, delegate to the formula.
CREATE OR REPLACE FUNCTION compute_audit_hash() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
  _prev TEXT;
BEGIN
  -- Serialize concurrent appenders so the "read head → chain → insert" step is
  -- atomic across transactions; without this, two concurrent INSERTs read the
  -- same chain head and both chain to it, forking the chain. The audit log is
  -- low-volume, so the contention cost is negligible. Lock releases at xact end.
  PERFORM pg_advisory_xact_lock(hashtext('nui_audit_log_hash_chain'));

  SELECT row_hash INTO _prev
    FROM nui_audit_log
   ORDER BY id DESC
   LIMIT 1;

  NEW.prev_hash    := COALESCE(_prev, 'GENESIS');
  NEW.hash_version := 2;
  NEW.row_hash     := audit_hash_v2(
    NEW.id, NEW.prev_hash, NEW.action, NEW.strategy_id, NEW.payload,
    NEW.result, NEW.actor, NEW.source, NEW.ts, NEW.detail, NEW.command_id
  );
  RETURN NEW;
END;
$$;

-- Trigger already exists from migration 35; CREATE OR REPLACE FUNCTION above
-- re-points it. Re-assert for fresh-init ordering + idempotency.
CREATE OR REPLACE TRIGGER aaa_compute_audit_hash
  BEFORE INSERT ON nui_audit_log
  FOR EACH ROW EXECUTE FUNCTION compute_audit_hash();

-- Step 4: close the nullable-hash gap (migration 35 added these as nullable).
-- Guarded so re-apply no-ops without a needless scan.
DO $$
BEGIN
    IF NOT (SELECT attnotnull FROM pg_attribute
             WHERE attrelid = 'nui_audit_log'::regclass AND attname = 'row_hash') THEN
        ALTER TABLE nui_audit_log ALTER COLUMN row_hash SET NOT NULL;
    END IF;
    IF NOT (SELECT attnotnull FROM pg_attribute
             WHERE attrelid = 'nui_audit_log'::regclass AND attname = 'prev_hash') THEN
        ALTER TABLE nui_audit_log ALTER COLUMN prev_hash SET NOT NULL;
    END IF;
END
$$;

-- Step 5: epoch-aware verifier. Walks the chain in id order, recomputes each
-- row under its OWN hash_version (v1 rows under migration 35's frozen formula,
-- v2 rows under audit_hash_v2()), and checks the prev_hash linkage. One row per
-- defect; an intact chain returns zero rows.
CREATE OR REPLACE FUNCTION verify_audit_chain()
RETURNS TABLE(bad_id BIGINT, reason TEXT)
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
  r              nui_audit_log%ROWTYPE;
  _expected_prev TEXT := 'GENESIS';
  _calc          TEXT;
BEGIN
  FOR r IN SELECT * FROM nui_audit_log ORDER BY id ASC LOOP
    IF r.prev_hash IS DISTINCT FROM _expected_prev THEN
      bad_id := r.id;
      reason := format('prev_hash linkage broken (expected %s, found %s)',
                       _expected_prev, r.prev_hash);
      RETURN NEXT;
    END IF;

    IF r.hash_version = 2 THEN
      _calc := audit_hash_v2(
        r.id, r.prev_hash, r.action, r.strategy_id, r.payload,
        r.result, r.actor, r.source, r.ts, r.detail, r.command_id);
    ELSE
      -- v1: MUST mirror migration 35's frozen formula EXACTLY (no version tag,
      -- no id, no length-prefix, no detail/command_id; field order prev_hash/
      -- action/strategy_id/payload/result/actor/source/ts, bare ts::text). Do
      -- NOT "improve" this branch — it has to reproduce hashes already on disk.
      _calc := encode(digest(
        COALESCE(r.prev_hash,         '') ||
        COALESCE(r.action,            '') ||
        COALESCE(r.strategy_id::text, '') ||
        COALESCE(r.payload,           '') ||
        COALESCE(r.result,            '') ||
        COALESCE(r.actor,             '') ||
        COALESCE(r.source,            '') ||
        COALESCE(r.ts::text,          ''),
        'sha256'), 'hex');
    END IF;

    IF r.row_hash IS DISTINCT FROM _calc THEN
      bad_id := r.id;
      reason := format('row_hash mismatch under v%s formula', r.hash_version);
      RETURN NEXT;
    END IF;

    _expected_prev := r.row_hash;
  END LOOP;
END;
$$;

-- Lock the verifier + formula helper down to the privileged roles (they read /
-- mirror the full audit table). Guard the grants so a fresh init onto a cluster
-- with a different bootstrap role name does not abort the replay.
REVOKE ALL ON FUNCTION verify_audit_chain() FROM PUBLIC;
REVOKE ALL ON FUNCTION audit_hash_v2(BIGINT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, DOUBLE PRECISION, TEXT, BIGINT) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nt_trading_ops') THEN
        GRANT EXECUTE ON FUNCTION verify_audit_chain() TO nt_trading_ops;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'backup_user') THEN
        GRANT EXECUTE ON FUNCTION verify_audit_chain() TO backup_user;
    END IF;
END
$$;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('47_audit_hash_includes_id.sql', '744248e5e9755a48abab70449ea6f844') ON CONFLICT DO NOTHING;
