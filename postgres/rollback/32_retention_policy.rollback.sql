-- Rollback for 32_retention_policy.sql.
--
-- 32_retention_policy.sql is documentation-only (comment block describing
-- hot-tier retention windows; no DDL). The runtime authoritative policy
-- lives in scripts/hot-tier-trim.sh.
--
-- This rollback is therefore a no-op: there is no schema to revert. The
-- file exists only to satisfy the test_every_init_has_a_rollback contract
-- (every postgres/init/*.sql must have a paired postgres/rollback/*.sql).
--
-- If a future revision of 32_retention_policy.sql adds DDL (e.g., a
-- retention_audit table), update this file with the matching DROP.

-- intentional no-op
SELECT 1;
