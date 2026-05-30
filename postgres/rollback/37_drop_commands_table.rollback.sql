-- Rollback for 37_drop_commands_table.sql — A3.T5-δ.
--
-- Recreates the legacy `commands` table at its pre-α 9-column shape.
-- Source-of-truth schema lives in postgres/init/11_trading_ops_schema.sql
-- (the original Sprint-0 DDL); this rollback duplicates that shape so a
-- δ-only rollback restores the orphaned table without re-running init 11.
--
-- Note: α's `38_commands_lease_unification.sql` (PR #17 closed) added
-- columns (cmd_kind, payload_v2, etc.) to this table. δ rollback restores
-- only the pre-α 9-column shape because α was abandoned; if someone needs
-- the α shape they should rebuild against a snapshot from the α branch.
--
-- Idempotency: re-applying this rollback when the table already exists is
-- a no-op via CREATE TABLE IF NOT EXISTS + CREATE INDEX IF NOT EXISTS.
--
-- No data is restored: δ only drops if the table is empty (per init 37's
-- DO-block guard). Rolling back δ on an empty source therefore restores
-- structure only — there is no data to recover.

BEGIN;

CREATE TABLE IF NOT EXISTS commands (
    id               BIGSERIAL       PRIMARY KEY,
    strategy_id      TEXT            NOT NULL,
    action           TEXT            NOT NULL,
    payload          JSONB,
    state            TEXT            NOT NULL DEFAULT 'PENDING',
    -- PENDING, PROCESSING, DONE, FAILED
    lease_expires_ts TIMESTAMPTZ,
    created_ts       TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    processed_ts     TIMESTAMPTZ,
    result_msg       TEXT
);

CREATE INDEX IF NOT EXISTS idx_commands_pending
    ON commands (strategy_id, state)
    WHERE state = 'PENDING';

COMMIT;
