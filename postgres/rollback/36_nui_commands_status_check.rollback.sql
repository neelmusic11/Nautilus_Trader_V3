-- Rollback for 36_nui_commands_status_check.sql — A3.T5-β.
--
-- Drops the defensive CHECK constraint on nui_commands.status.
-- No data is mutated; the constraint is purely declarative.
--
-- A3.T5-β.1 (PR_STACK_REVIEW_2026_05_28.md finding #5): the symmetric
-- ledger DELETE that previously lived here was removed. The forward
-- migration on this branch never INSERTs into schema_migrations
-- (the ledger is a PR #5 / A2.T3 artifact that lives on a parallel
-- branch), so deleting an entry that was never written is a no-op at
-- best and confusing at worst. When PR #5 merges and the canonical
-- sync_schema_migrations_checksums.sh autogenerates a tail INSERT
-- into this migration, the matching rollback DELETE should be
-- restored in the same pass.

BEGIN;

ALTER TABLE nui_commands DROP CONSTRAINT IF EXISTS chk_nui_commands_status_valid;

COMMIT;
