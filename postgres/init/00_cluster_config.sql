-- 00_cluster_config.sql — INT-013A: cluster-level self-healing timeouts.
--
-- Runs first (lexicographic order) on FRESH installs only. For existing
-- clusters, operators apply the same settings via:
--   scripts/apply_pg_cluster_config.sh
--
-- These settings together close root causes RC-1 (idle-in-txn pile-up) and
-- RC-7 (silent slow queries) from docs/NUI_FIX_PLAN.md INT-013.
--
-- Self-healing claim: with these in place, a strategy actor that leaves a
-- transaction idle is auto-killed by PG within 5 minutes — the operator-DDL
-- pile-up that froze the cluster on 2026-05-09 cannot recur even if every
-- other layer's safety net fails.

-- ─── Ledger bootstrap (Plan 13 — collation-robust) ────────────────────────
-- The schema_migrations ledger is canonically defined+owned by
-- 00a_schema_migrations.sql. But EVERY init file (this one included) appends a
-- tail `INSERT INTO schema_migrations(...)`, and the postgres entrypoint globs
-- /docker-entrypoint-initdb.d/* in BYTE order on the alpine/musl base image
-- (`_`=0x5F < `a`=0x61), so THIS file (00_cluster_config.sql) runs BEFORE
-- 00a_schema_migrations.sql under ON_ERROR_STOP=1 → the tail INSERT below would
-- hit a missing table (42P01) and abort the whole init (proven 2026-06-11 Re-Arm
-- rehearsal; regression of the 2026-05-29 finding #6). We therefore create the
-- ledger here, idempotently, so it exists before the first tail INSERT under
-- EITHER collation: under musl this file wins and creates it; under glibc 00a
-- sorts first and creates it, and this IF NOT EXISTS is a harmless no-op. The
-- column set below MUST stay byte-identical to 00a's (enforced by
-- tests/test_initdb_bootstrap_invariants.py).
CREATE TABLE IF NOT EXISTS schema_migrations (
    filename     TEXT PRIMARY KEY,
    checksum     TEXT NOT NULL,
    applied_ts   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    applied_by   TEXT NOT NULL DEFAULT CURRENT_USER
);

-- ─── Cluster-wide auto-killers ────────────────────────────────────────────
ALTER SYSTEM SET idle_in_transaction_session_timeout = '5min';
ALTER SYSTEM SET log_lock_waits = on;
ALTER SYSTEM SET deadlock_timeout = '1s';
ALTER SYSTEM SET log_min_duration_statement = '5000';   -- 5 s
SELECT pg_reload_conf();

-- ─── Per-role policy ──────────────────────────────────────────────────────
-- Manager API role: short statement_timeout (60s) — interactive queries; if
-- one is slower than this it is almost certainly stuck on a lock and should
-- be cancelled to free the pool slot.
ALTER ROLE nt_trading_ops SET statement_timeout = '60s';
ALTER ROLE nt_trading_ops SET lock_timeout      = '5s';

-- Strategy role: longer (120s) because some strategy startup queries scan
-- larger windows; idle-in-txn cap (60s) is the more important one.
-- Nested EXCEPTION blocks per ALTER ROLE so a single non-critical failure
-- (e.g. privilege gap on a managed PG) doesn't abort the whole init script
-- under `psql -v ON_ERROR_STOP=1`. (A2.T3 Commit 0 fix.)
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'strategy_user') THEN
    BEGIN
      EXECUTE 'ALTER ROLE strategy_user SET statement_timeout                       = ''120s''';
      EXECUTE 'ALTER ROLE strategy_user SET idle_in_transaction_session_timeout     = ''60s''';
      EXECUTE 'ALTER ROLE strategy_user SET lock_timeout                            = ''10s''';
    EXCEPTION WHEN OTHERS THEN
      RAISE NOTICE '[00_cluster_config] ALTER ROLE strategy_user skipped: %', SQLERRM;
    END;
  END IF;
END
$$;

-- Backup role: long statement_timeout (pg_dump can run minutes on big tables)
-- but short lock_timeout so dumps fail fast under contention instead of
-- piling up. Created here if missing; password applied separately like
-- strategy_user (never embedded in SQL file).
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'backup_user') THEN
    CREATE ROLE backup_user LOGIN;
    GRANT pg_read_all_data TO backup_user;
  END IF;
END
$$;
ALTER ROLE backup_user SET statement_timeout = '30min';
ALTER ROLE backup_user SET lock_timeout      = '120s';

-- Verification query (operator can run after deploy):
-- SELECT rolname, rolconfig FROM pg_roles WHERE rolname IN
--   ('nt_trading_ops','strategy_user','backup_user');

INSERT INTO schema_migrations(filename, checksum) VALUES ('00_cluster_config.sql', 'fc6ac0a9287d3bef688caa1f6078c4b7') ON CONFLICT DO NOTHING;
