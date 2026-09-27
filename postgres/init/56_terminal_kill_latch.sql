-- 56_terminal_kill_latch.sql
-- Durable, per-strategy terminal latch for autonomous kill-switch actions.
--
-- `strategies.status` is a liveness presentation field and is rewritten by
-- registration/heartbeats. It MUST NOT be used for restart authorization.
-- This table is the sole terminal-state authority: only the trusted relay
-- writer may latch KILLED and only the explicit manager reset moves it back to
-- NOT_KILLED. The version makes each state transition auditable.

BEGIN;

CREATE TABLE IF NOT EXISTS strategy_terminal_kill_latch (
    strategy_id TEXT PRIMARY KEY REFERENCES strategies(id) ON DELETE RESTRICT,
    state       TEXT NOT NULL,
    reason      TEXT NOT NULL,
    source      TEXT NOT NULL,
    latched_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    version     BIGINT NOT NULL DEFAULT 1,
    CONSTRAINT chk_strategy_terminal_kill_latch_state
        CHECK (state IN ('KILLED', 'NOT_KILLED')),
    CONSTRAINT chk_strategy_terminal_kill_latch_version
        CHECK (version > 0)
);

-- Fail loudly on a pre-existing lookalike table rather than accepting a state
-- vocabulary or shape that would make a restart decision ambiguous.  This is
-- deliberately an expected-state guard, not a migration that tries to repair
-- arbitrary operator-created tables in place.
DO $$
DECLARE
    expected RECORD;
BEGIN
    FOR expected IN
        SELECT * FROM (VALUES
            ('strategy_id', 'text', 'NO'),
            ('state',       'text', 'NO'),
            ('reason',      'text', 'NO'),
            ('source',      'text', 'NO'),
            ('latched_at',  'timestamp with time zone', 'NO'),
            ('version',     'bigint', 'NO')
        ) AS required(column_name, data_type, is_nullable)
    LOOP
        IF NOT EXISTS (
            SELECT 1
              FROM information_schema.columns c
             WHERE c.table_schema = current_schema()
               AND c.table_name = 'strategy_terminal_kill_latch'
               AND c.column_name = expected.column_name
               AND c.data_type = expected.data_type
               AND c.is_nullable = expected.is_nullable
        ) THEN
            RAISE EXCEPTION
                'strategy_terminal_kill_latch has unexpected shape; refusing arbitrary overwrite';
        END IF;
    END LOOP;

    IF NOT EXISTS (
        SELECT 1
          FROM pg_constraint c
         WHERE c.conrelid = 'strategy_terminal_kill_latch'::regclass
           AND c.contype = 'p'
           AND c.conkey = ARRAY[(SELECT attnum FROM pg_attribute
                                  WHERE attrelid = 'strategy_terminal_kill_latch'::regclass
                                    AND attname = 'strategy_id' AND NOT attisdropped)]
    ) OR NOT EXISTS (
        SELECT 1
          FROM pg_constraint c
         WHERE c.conrelid = 'strategy_terminal_kill_latch'::regclass
           AND c.contype = 'f'
           AND c.confrelid = 'strategies'::regclass
           AND c.conkey = ARRAY[(SELECT attnum FROM pg_attribute
                                  WHERE attrelid = 'strategy_terminal_kill_latch'::regclass
                                    AND attname = 'strategy_id' AND NOT attisdropped)]
           AND c.confkey = ARRAY[(SELECT attnum FROM pg_attribute
                                  WHERE attrelid = 'strategies'::regclass
                                    AND attname = 'id' AND NOT attisdropped)]
           AND c.confdeltype = 'r'
    ) OR NOT EXISTS (
        SELECT 1
          FROM pg_constraint c
         WHERE c.conrelid = 'strategy_terminal_kill_latch'::regclass
           AND c.contype = 'c'
           -- Do not accept substring checks such as pg_get_constraintdef(c.oid) LIKE
           -- '%KILLED%' or pg_get_constraintdef(c.oid) LIKE
           -- '%NOT_KILLED%':
           -- a lookalike constraint can contain both literals and allow other states.
           AND pg_get_constraintdef(c.oid) IN (
               'CHECK ((state = ANY (ARRAY[''KILLED''::text, ''NOT_KILLED''::text])))'
           )
    ) OR NOT EXISTS (
        SELECT 1
         FROM pg_constraint c
         WHERE c.conrelid = 'strategy_terminal_kill_latch'::regclass
           AND c.contype = 'c'
           AND pg_get_constraintdef(c.oid) = 'CHECK ((version > 0))'
    ) THEN
        RAISE EXCEPTION
            'strategy_terminal_kill_latch has unexpected shape; refusing arbitrary overwrite';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM strategy_terminal_kill_latch
         WHERE state NOT IN ('KILLED', 'NOT_KILLED')
            OR reason IS NULL
            OR source IS NULL
            OR latched_at IS NULL
            OR version IS NULL
            OR version <= 0
    ) THEN
        RAISE EXCEPTION
            'strategy_terminal_kill_latch has unexpected state; refusing arbitrary overwrite';
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_strategy_terminal_kill_latch_state
    ON strategy_terminal_kill_latch (state, latched_at DESC);

-- A strategy runtime must never clear or forge its own terminal latch. The
-- relay/manager use the trusted trading-ops role; generic strategy_user grants
-- from earlier migrations are explicitly overridden here. SDK boot needs only
-- a read to fail closed before enabling entries.
REVOKE ALL ON strategy_terminal_kill_latch FROM strategy_user;
GRANT SELECT ON strategy_terminal_kill_latch TO strategy_user;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('56_terminal_kill_latch.sql', '051ab46c8eaeb4c1e5d43ac34d5aff0d') ON CONFLICT DO NOTHING;
