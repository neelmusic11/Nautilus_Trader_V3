-- Rollback for 33_canonical_trade_idempotency.sql.
-- Drops the partial unique index that gates the CDC translator's
-- ON CONFLICT (instrument_id, venue_trade_id) DO NOTHING idempotency.
-- After rollback, the trade INSERT will fall back to its pre-33 behavior
-- (silent duplicate rows on translator replay).

DO $$
BEGIN
    IF to_regclass('"trade"') IS NOT NULL THEN
        DROP INDEX IF EXISTS ux_trade_venue_id;
    END IF;
END $$;
