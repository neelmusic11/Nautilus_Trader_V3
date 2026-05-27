-- 02c_alembic_baseline_stamp.rollback.sql — undoes 02c_alembic_baseline_stamp.sql.
-- (AUD-023 closure, A2.T3 Commit 1/5; rollback added 2026-05-26.)
--
-- Drops the alembic_version table.  After this rollback, the manager's
-- boot-time assert_alembic_at_head() will fail with the
-- "alembic_version table empty / missing" error path (a planned 3-state
-- taxonomy entry — see nui/manager/db.py and TROUBLESHOOTING.md §18 →
-- "Alembic boot failure").  So this rollback is ONLY safe as part of a
-- full A2.T3 reversal on a cluster being decommissioned; for a routine
-- restore, leave alembic_version stamped and only roll back the upgrade
-- migration in Alembic itself.
--
-- Run as postgres superuser:
--   docker exec -i nt-v3-postgres psql -U postgres -d nt_trading \
--       --no-psqlrc -v ON_ERROR_STOP=1 \
--       < postgres/rollback/02c_alembic_baseline_stamp.rollback.sql

DROP TABLE IF EXISTS alembic_version;
