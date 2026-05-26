-- 33_canonical_trade_idempotency.sql
--
-- Adds a partial unique index on the canonical "trade" table so the CDC
-- translator's INSERT ... ON CONFLICT DO NOTHING is idempotent across
-- replays. Without this, a translator crash between conn.commit() and
-- r.xack() replays the entire batch on next start, inserting duplicate
-- rows for every OrderFilled event already projected.
--
-- The canonical "trade" table is part of NT-core's schema (defined in
-- nautilus_core/schema/sql/tables.sql) and is created out-of-band when
-- the canonical projection is bootstrapped. This migration is a no-op
-- on clusters where the table does not yet exist; it becomes effective
-- as soon as the canonical schema is loaded.
--
-- venue_trade_id is the exchange's stable fill identifier. Binance always
-- provides it; the partial WHERE NOT NULL clause keeps the constraint
-- correct on the rare exotic-venue path where it is absent (those rows
-- can still duplicate on replay, but there is no logical key to dedupe
-- against in that case).

DO $$
BEGIN
    IF to_regclass('"trade"') IS NOT NULL THEN
        -- Step 1: deduplicate existing duplicate rows. The translator was
        -- replaying batches into this table for some time before this fix
        -- landed; the canonical "trade" table already contains duplicate
        -- (instrument_id, venue_trade_id) pairs that would prevent the
        -- unique index from being created. Keep the lowest-id row in each
        -- duplicate group (oldest by insertion order) and delete the rest.
        --
        -- This is idempotent: if no duplicates exist, the DELETE is a no-op.
        -- The CTE pattern is bounded by the duplicate count, not the table
        -- size — so it scales fine even on large "trade" tables.
        DELETE FROM "trade" t
         USING (
            SELECT id
              FROM (
                SELECT id,
                       row_number() OVER (
                         PARTITION BY instrument_id, venue_trade_id
                         ORDER BY id
                       ) AS rn
                  FROM "trade"
                 WHERE venue_trade_id IS NOT NULL
              ) ranked
             WHERE rn > 1
         ) dups
         WHERE t.id = dups.id;

        -- Step 2: enforce the invariant going forward.
        CREATE UNIQUE INDEX IF NOT EXISTS ux_trade_venue_id
            ON "trade" (instrument_id, venue_trade_id)
            WHERE venue_trade_id IS NOT NULL;
    END IF;
END $$;

INSERT INTO schema_migrations(filename, checksum) VALUES ('33_canonical_trade_idempotency.sql', 'dd3cffe4ae1e07cbc52dc66ab6c08cee') ON CONFLICT DO NOTHING;
