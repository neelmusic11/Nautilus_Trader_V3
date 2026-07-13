-- Rollback for 50_strategy_instrument_claims.sql.
-- Drops the durable external_order_claims ownership ledger. A plain DROP TABLE
-- already removes the table's own partial indexes; CASCADE is intentionally
-- omitted so that if a future migration adds an FK/view onto this table, a
-- rollback fails loudly rather than silently dropping that dependent.
-- Idempotent + replay-safe.
-- WARNING: discards any operator-declared explicit InstrumentId claims; runners
-- revert to the pre-claim fail-closed conflict behaviour with no ledger to read.

BEGIN;

DROP TABLE IF EXISTS strategy_instrument_claims;

COMMIT;

DELETE FROM schema_migrations WHERE filename = '50_strategy_instrument_claims.sql';
