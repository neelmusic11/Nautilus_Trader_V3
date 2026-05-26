-- 02c_alembic_baseline_stamp.sql — pure-SQL Alembic baseline stamp.
-- (AUD-023 closure, A2.T3 Commit 1/5).
--
-- Replaces the originally-planned `alembic stamp 001_baseline` orchestrated
-- via `docker compose exec manager ...` from scripts/init-db.sh. Round-2
-- audit Lens-5 caught a chicken-egg in that approach: manager refuses to
-- boot until alembic_version is stamped, but the stamp command runs against
-- the manager container, which is not up because it refuses to boot.
--
-- This file does the equivalent stamp via plain SQL — no alembic binary
-- needed at boot time. The manager's boot-time assert_alembic_at_head()
-- (added in A2.T3 Commit 3) validates that the row exists and matches the
-- expected head from the bundled alembic/versions/ directory.
--
-- Idempotent via ON CONFLICT DO NOTHING — re-running init-db.sh against an
-- already-stamped DB is a no-op.

CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Permissions: only nt_trading_ops needs to read this (manager's boot check).
-- strategy_user does not need access — strategies don't touch alembic state.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nt_trading_ops') THEN
        GRANT SELECT ON alembic_version TO nt_trading_ops;
    END IF;
END
$$;

-- Seed the baseline row. Future alembic upgrade head invocations will
-- UPDATE this row to the new head; alembic owns the table from here on.
INSERT INTO alembic_version(version_num) VALUES ('001_baseline') ON CONFLICT (version_num) DO NOTHING;

INSERT INTO schema_migrations(filename, checksum) VALUES ('02c_alembic_baseline_stamp.sql', '76132675defdbd273f256fdc6501bc30') ON CONFLICT DO NOTHING;
