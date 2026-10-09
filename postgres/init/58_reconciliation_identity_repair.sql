-- 58_reconciliation_identity_repair.sql
-- Durable, evidence-driven ledger for exact live_trades.nt_position_id repairs.
--
-- Safety boundary: this migration creates durable proof/audit/control surfaces;
-- it does NOT enable automatic enqueue and does NOT change a journal identity.
-- A bridge command must still re-read fresh authoritative proof and perform the
-- only permitted compare-and-swap update.  Legacy rows with incomplete scope
-- are represented only as hard-blocked candidates using __unknown__ sentinels.
--
-- Additive and replay-safe.  Apply to a populated production DB only under the
-- separately approved rollout runbook: the live_trades revision trigger changes
-- every future UPDATE and therefore requires all writers to be compatibility
-- verified before automatic repair is ever enabled.

BEGIN;

-- ---------------------------------------------------------------------------
-- Journal scope and optimistic-concurrency revision.
-- ---------------------------------------------------------------------------
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS account_id TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS position_mode TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS identity_revision BIGINT NOT NULL DEFAULT 1;

CREATE OR REPLACE FUNCTION increment_live_trade_identity_revision()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.identity_revision := COALESCE(OLD.identity_revision, 0) + 1;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_live_trades_identity_revision ON live_trades;
CREATE TRIGGER trg_live_trades_identity_revision
    BEFORE UPDATE ON live_trades
    FOR EACH ROW EXECUTE FUNCTION increment_live_trade_identity_revision();

CREATE INDEX IF NOT EXISTS idx_live_trades_identity_scope_open
    ON live_trades (strategy_id, venue, account_id, position_mode, nt_position_id)
    WHERE status = 'open' AND nt_position_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Repair candidate.  There is at most one *nonterminal* candidate for a
-- current cache position in an immutable strategy/venue/account/mode scope.
-- A post-terminal recurrence creates a new row linked to its predecessor.
-- ---------------------------------------------------------------------------
--
-- The partial active-candidate index below is necessary but insufficient for
-- concurrent terminal transitions and successor creation: an INSERT could
-- otherwise check for a terminal predecessor before a concurrent transition
-- commits, then wait only at the partial index and insert with NULL after the
-- transition commits.  This exact-key guard table is the transaction lock
-- namespace.  It uses the complete immutable scope as its primary key (not a
-- hash/advisory key), so unrelated scopes cannot collide.
CREATE TABLE IF NOT EXISTS reconciliation_identity_repair_scope_guards (
    strategy_id                TEXT NOT NULL,
    venue                      TEXT NOT NULL,
    account_id                 TEXT NOT NULL,
    position_mode              TEXT NOT NULL,
    cache_position_id          TEXT NOT NULL,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (
        strategy_id, venue, account_id, position_mode, cache_position_id
    )
);

CREATE TABLE IF NOT EXISTS reconciliation_identity_repairs (
    id                         BIGSERIAL PRIMARY KEY,
    strategy_id                TEXT NOT NULL,
    venue                      TEXT NOT NULL,
    account_id                 TEXT NOT NULL,
    position_mode              TEXT NOT NULL,
    cache_position_id          TEXT NOT NULL,
    native_position_id         TEXT,
    cache_instrument_id        TEXT,
    cache_direction            TEXT,
    cache_quantity             NUMERIC(30, 12),
    cache_entry_price          NUMERIC(30, 12),
    native_observed_at         TIMESTAMPTZ,
    native_evidence_received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    journal_trade_id           BIGINT REFERENCES live_trades(id) ON DELETE RESTRICT,
    journal_nt_position_id     TEXT,
    journal_opening_client_order_id TEXT,
    journal_opening_venue_order_id  TEXT,
    journal_identity_revision  BIGINT,
    evidence_snapshot          JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence_snapshot_hash     TEXT NOT NULL,
    candidate_fingerprint      TEXT NOT NULL,
    -- The first receipt is an immutable provenance record.  The three
    -- similarly named columns above are deliberately the *current* material
    -- evidence and advance with candidate_version on a proven material change.
    first_evidence_snapshot    JSONB NOT NULL,
    first_evidence_snapshot_hash TEXT NOT NULL,
    first_candidate_fingerprint TEXT NOT NULL,
    first_evidence_received_at TIMESTAMPTZ NOT NULL,
    evidence_checks            JSONB NOT NULL DEFAULT '{}'::jsonb,
    scope_complete             BOOLEAN NOT NULL DEFAULT TRUE,
    automated_decision         TEXT NOT NULL DEFAULT 'needs_decision',
    decision_reason_codes      TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    lifecycle_state            TEXT NOT NULL DEFAULT 'detected',
    predecessor_repair_id      BIGINT REFERENCES reconciliation_identity_repairs(id) ON DELETE RESTRICT,
    candidate_version          BIGINT NOT NULL DEFAULT 1,
    observation_sequence       BIGINT NOT NULL DEFAULT 1,
    occurrence_count           BIGINT NOT NULL DEFAULT 1,
    first_seen_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    notification_fingerprint   TEXT,
    notification_suppressed_until TIMESTAMPTZ,
    notification_last_sent_at  TIMESTAMPTZ,
    notification_resolved_at   TIMESTAMPTZ,
    notification_resolution_sent_at TIMESTAMPTZ,
    repair_actor               TEXT,
    repair_started_at          TIMESTAMPTZ,
    repair_committed_at        TIMESTAMPTZ,
    repair_before_snapshot     JSONB,
    repair_after_snapshot      JSONB,
    verification_outcome       TEXT,
    verification_checked_at    TIMESTAMPTZ,
    verification_failure_reason TEXT,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_reconciliation_identity_repair_decision
        CHECK (automated_decision IN ('auto_repair', 'needs_decision', 'hard_block')),
    CONSTRAINT chk_reconciliation_identity_repair_lifecycle
        CHECK (lifecycle_state IN (
            'detected', 'queued_auto', 'needs_decision', 'repairing',
            'pending_verification', 'auto_repaired', 'operator_repaired',
            'verification_failed', 'superseded', 'resolved_without_rebind',
            'rejected_hard_blocker'
        )),
    CONSTRAINT chk_reconciliation_identity_repair_versions
        CHECK (candidate_version >= 1 AND observation_sequence >= 1 AND occurrence_count >= 1),
    CONSTRAINT chk_reconciliation_identity_repair_scope_completeness
        CHECK (
            (scope_complete
             AND account_id <> '__unknown__'
             AND position_mode <> '__unknown__')
            OR
            (NOT scope_complete
             AND account_id = '__unknown__'
             AND position_mode = '__unknown__'
             AND automated_decision = 'hard_block'
             AND 'legacy_scope_incomplete' = ANY(decision_reason_codes))
        )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_reconciliation_identity_repairs_active_scope
    ON reconciliation_identity_repairs
       (strategy_id, venue, account_id, position_mode, cache_position_id)
    WHERE lifecycle_state NOT IN (
        'auto_repaired', 'operator_repaired', 'verification_failed',
        'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
    );

CREATE INDEX IF NOT EXISTS idx_reconciliation_identity_repairs_state_seen
    ON reconciliation_identity_repairs (lifecycle_state, last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_reconciliation_identity_repairs_strategy_seen
    ON reconciliation_identity_repairs (strategy_id, last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_reconciliation_identity_repairs_predecessor
    ON reconciliation_identity_repairs (predecessor_repair_id)
    WHERE predecessor_repair_id IS NOT NULL;

-- Acquire a transaction-scoped row lock for the complete immutable scope.
-- The INSERT makes the guard durable for an otherwise empty/fully terminal
-- scope; the row lock then serializes every candidate INSERT and lifecycle
-- transition in that scope.  The later predecessor check consequently reads
-- the latest committed terminal record rather than a pre-transition snapshot.
CREATE OR REPLACE FUNCTION lock_reconciliation_identity_repair_scope(
    p_strategy_id TEXT,
    p_venue TEXT,
    p_account_id TEXT,
    p_position_mode TEXT,
    p_cache_position_id TEXT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO reconciliation_identity_repair_scope_guards (
        strategy_id, venue, account_id, position_mode, cache_position_id
    ) VALUES (
        p_strategy_id, p_venue, p_account_id, p_position_mode,
        p_cache_position_id
    )
    ON CONFLICT (strategy_id, venue, account_id, position_mode, cache_position_id)
    DO NOTHING;

    PERFORM 1
      FROM reconciliation_identity_repair_scope_guards
     WHERE strategy_id = p_strategy_id
       AND venue = p_venue
       AND account_id = p_account_id
       AND position_mode = p_position_mode
       AND cache_position_id = p_cache_position_id
     FOR UPDATE;
END;
$$;

CREATE OR REPLACE FUNCTION lock_reconciliation_identity_repair_candidate_scope()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM lock_reconciliation_identity_repair_scope(
        NEW.strategy_id, NEW.venue, NEW.account_id, NEW.position_mode,
        NEW.cache_position_id
    );
    RETURN NEW;
END;
$$;

-- The numeric prefix is intentional: PostgreSQL executes same-timing
-- triggers alphabetically.  Scope serialization must happen before every
-- other INSERT/lifecycle validator that reads candidate state.
DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_00_scope_lock
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_00_scope_lock
    BEFORE INSERT OR UPDATE OF lifecycle_state ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION lock_reconciliation_identity_repair_candidate_scope();

-- Explicit lifecycle transition enforcement.  Same-state updates are allowed
-- for new evidence/observations; terminal rows can never transition again.
CREATE OR REPLACE FUNCTION reconciliation_identity_repair_allowed_transition(
    old_state TEXT,
    new_state TEXT
)
RETURNS BOOLEAN
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT CASE
        WHEN old_state = new_state THEN TRUE
        WHEN old_state IN (
            'auto_repaired', 'operator_repaired', 'verification_failed',
            'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
        ) THEN FALSE
        WHEN old_state = 'detected' THEN new_state IN (
            'queued_auto', 'needs_decision', 'rejected_hard_blocker',
            'superseded', 'resolved_without_rebind'
        )
        WHEN old_state = 'queued_auto' THEN new_state IN (
            'repairing', 'needs_decision', 'rejected_hard_blocker',
            'superseded', 'resolved_without_rebind'
        )
        WHEN old_state = 'needs_decision' THEN new_state IN (
            'repairing', 'rejected_hard_blocker', 'superseded',
            'resolved_without_rebind'
        )
        WHEN old_state = 'repairing' THEN new_state IN (
            'pending_verification', 'needs_decision', 'rejected_hard_blocker',
            'verification_failed'
        )
        WHEN old_state = 'pending_verification' THEN new_state IN (
            'auto_repaired', 'operator_repaired', 'verification_failed'
        )
        ELSE FALSE
    END;
$$;

CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_transition()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NOT reconciliation_identity_repair_allowed_transition(
        OLD.lifecycle_state, NEW.lifecycle_state
    ) THEN
        RAISE EXCEPTION 'invalid reconciliation identity-repair lifecycle transition: % -> %',
            OLD.lifecycle_state, NEW.lifecycle_state
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_monotonic()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    material_proof_or_decision_changed BOOLEAN;
    material_identity_changed BOOLEAN;
    current_evidence_changed BOOLEAN;
    receipt_changed BOOLEAN;
BEGIN
    -- Receipt timestamps are recurrence metadata, never material proof.
    -- The immutable first_* fields retain the original receipt while these
    -- current fields may advance once per changed proof/decision.
    material_identity_changed :=
        NEW.native_position_id IS DISTINCT FROM OLD.native_position_id
        OR NEW.cache_instrument_id IS DISTINCT FROM OLD.cache_instrument_id
        OR NEW.cache_direction IS DISTINCT FROM OLD.cache_direction
        OR NEW.cache_quantity IS DISTINCT FROM OLD.cache_quantity
        OR NEW.cache_entry_price IS DISTINCT FROM OLD.cache_entry_price
        OR NEW.journal_trade_id IS DISTINCT FROM OLD.journal_trade_id
        OR NEW.journal_nt_position_id IS DISTINCT FROM OLD.journal_nt_position_id
        OR NEW.journal_opening_client_order_id IS DISTINCT FROM OLD.journal_opening_client_order_id
        OR NEW.journal_opening_venue_order_id IS DISTINCT FROM OLD.journal_opening_venue_order_id
        OR NEW.journal_identity_revision IS DISTINCT FROM OLD.journal_identity_revision
        OR NEW.evidence_checks IS DISTINCT FROM OLD.evidence_checks
        OR NEW.scope_complete IS DISTINCT FROM OLD.scope_complete
        OR NEW.automated_decision IS DISTINCT FROM OLD.automated_decision
        OR NEW.decision_reason_codes IS DISTINCT FROM OLD.decision_reason_codes;

    current_evidence_changed :=
        NEW.evidence_snapshot IS DISTINCT FROM OLD.evidence_snapshot
        OR NEW.evidence_snapshot_hash IS DISTINCT FROM OLD.evidence_snapshot_hash
        OR NEW.candidate_fingerprint IS DISTINCT FROM OLD.candidate_fingerprint;

    material_proof_or_decision_changed :=
        material_identity_changed OR current_evidence_changed;
    receipt_changed := NEW.native_evidence_received_at IS DISTINCT FROM OLD.native_evidence_received_at;

    -- A changed proof/decision must replace each current evidence identity;
    -- otherwise a stale command fingerprint could be reused for new facts.
    IF material_identity_changed
       AND (
            NEW.evidence_snapshot IS NOT DISTINCT FROM OLD.evidence_snapshot
            OR NEW.evidence_snapshot_hash IS NOT DISTINCT FROM OLD.evidence_snapshot_hash
            OR NEW.candidate_fingerprint IS NOT DISTINCT FROM OLD.candidate_fingerprint
       ) THEN
        RAISE EXCEPTION 'material reconciliation identity-repair change must update current candidate fingerprint and evidence snapshot/hash'
            USING ERRCODE = '23514';
    END IF;

    -- material proof/decision changes require candidate_version + 1; a
    -- recurrence with unchanged proof/decision must retain candidate_version.
    IF material_proof_or_decision_changed
       AND NEW.candidate_version <> OLD.candidate_version + 1 THEN
        RAISE EXCEPTION 'material reconciliation identity-repair proof/decision change requires candidate_version + 1'
            USING ERRCODE = '23514';
    ELSIF NOT material_proof_or_decision_changed
       AND NEW.candidate_version <> OLD.candidate_version THEN
        RAISE EXCEPTION 'unchanged reconciliation identity-repair proof/decision must retain candidate_version'
            USING ERRCODE = '23514';
    END IF;

    IF receipt_changed THEN
        IF NEW.observation_sequence <> OLD.observation_sequence + 1
           OR NEW.occurrence_count <> OLD.occurrence_count + 1 THEN
            RAISE EXCEPTION 'recurrence receipt must increment observation_sequence and occurrence_count exactly once'
                USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.observation_sequence <> OLD.observation_sequence
       OR NEW.occurrence_count <> OLD.occurrence_count THEN
        RAISE EXCEPTION 'non-receipt update must not change observation_sequence or occurrence_count'
            USING ERRCODE = '23514';
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_transition
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_transition
    BEFORE UPDATE OF lifecycle_state ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION enforce_reconciliation_identity_repair_transition();

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_monotonic
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_monotonic
    BEFORE UPDATE ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION enforce_reconciliation_identity_repair_monotonic();

-- Stable scope and the original evidence receipt are immutable.  The durable
-- observations/audit tables retain every later receipt while the candidate
-- summary carries the latest material proof for its current version.
CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_immutable_fields()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.strategy_id IS DISTINCT FROM OLD.strategy_id
       OR NEW.venue IS DISTINCT FROM OLD.venue
       OR NEW.account_id IS DISTINCT FROM OLD.account_id
       OR NEW.position_mode IS DISTINCT FROM OLD.position_mode
       OR NEW.cache_position_id IS DISTINCT FROM OLD.cache_position_id
       OR NEW.predecessor_repair_id IS DISTINCT FROM OLD.predecessor_repair_id
       OR NEW.first_candidate_fingerprint IS DISTINCT FROM OLD.first_candidate_fingerprint
       OR NEW.first_evidence_snapshot_hash IS DISTINCT FROM OLD.first_evidence_snapshot_hash
       OR NEW.first_evidence_snapshot IS DISTINCT FROM OLD.first_evidence_snapshot
       OR NEW.first_evidence_received_at IS DISTINCT FROM OLD.first_evidence_received_at
       OR NEW.first_seen_at IS DISTINCT FROM OLD.first_seen_at
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'stable reconciliation identity-repair scope and first evidence receipt are immutable'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_initial_receipt()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.first_candidate_fingerprint IS DISTINCT FROM NEW.candidate_fingerprint
       OR NEW.first_evidence_snapshot_hash IS DISTINCT FROM NEW.evidence_snapshot_hash
       OR NEW.first_evidence_snapshot IS DISTINCT FROM NEW.evidence_snapshot
       OR NEW.first_evidence_received_at IS DISTINCT FROM NEW.native_evidence_received_at THEN
        RAISE EXCEPTION 'first reconciliation identity-repair receipt must equal the initial current evidence'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_initial_receipt
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_initial_receipt
    BEFORE INSERT ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION enforce_reconciliation_identity_repair_initial_receipt();

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_immutable_fields
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_immutable_fields
    BEFORE UPDATE ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION enforce_reconciliation_identity_repair_immutable_fields();

-- A recurrence can only link to an already terminal candidate for exactly the
-- same immutable scope.  This prevents a completed repair in one account,
-- mode, or cache position from authorizing another candidate.
CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_predecessor()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    predecessor reconciliation_identity_repairs%ROWTYPE;
    latest_terminal_predecessor reconciliation_identity_repairs%ROWTYPE;
BEGIN
    -- Defensive duplicate acquisition: the dedicated scope trigger runs
    -- first, and this keeps the predecessor invariant safe if trigger naming
    -- is changed in a later migration.
    PERFORM lock_reconciliation_identity_repair_scope(
        NEW.strategy_id, NEW.venue, NEW.account_id, NEW.position_mode,
        NEW.cache_position_id
    );

    -- A successor is linked to the *latest* terminal record in this exact
    -- scope.  NULL is valid only for the first candidate ever seen in scope.
    IF TG_OP = 'INSERT' THEN
        SELECT * INTO latest_terminal_predecessor
          FROM reconciliation_identity_repairs
         WHERE strategy_id = NEW.strategy_id
           AND venue = NEW.venue
           AND account_id = NEW.account_id
           AND position_mode = NEW.position_mode
           AND cache_position_id = NEW.cache_position_id
           AND lifecycle_state IN (
                'auto_repaired', 'operator_repaired', 'verification_failed',
                'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
           )
         ORDER BY id DESC
         LIMIT 1;

        IF FOUND THEN
            IF NEW.predecessor_repair_id IS DISTINCT FROM latest_terminal_predecessor.id THEN
                RAISE EXCEPTION 'new candidate must link to latest terminal predecessor %', latest_terminal_predecessor.id
                    USING ERRCODE = '23514';
            END IF;
        ELSIF NEW.predecessor_repair_id IS NOT NULL THEN
            RAISE EXCEPTION 'first reconciliation identity-repair candidate must not have a predecessor'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF NEW.predecessor_repair_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT * INTO predecessor
      FROM reconciliation_identity_repairs
     WHERE id = NEW.predecessor_repair_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'reconciliation identity-repair predecessor % does not exist', NEW.predecessor_repair_id
            USING ERRCODE = '23503';
    END IF;

    IF predecessor.id = NEW.id THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate cannot be its own predecessor'
            USING ERRCODE = '23514';
    END IF;

    IF predecessor.lifecycle_state NOT IN (
        'auto_repaired', 'operator_repaired', 'verification_failed',
        'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
    ) THEN
        RAISE EXCEPTION 'reconciliation identity-repair predecessor must be terminal'
            USING ERRCODE = '23514';
    END IF;

    IF predecessor.strategy_id IS DISTINCT FROM NEW.strategy_id
       OR predecessor.venue IS DISTINCT FROM NEW.venue
       OR predecessor.account_id IS DISTINCT FROM NEW.account_id
       OR predecessor.position_mode IS DISTINCT FROM NEW.position_mode
       OR predecessor.cache_position_id IS DISTINCT FROM NEW.cache_position_id THEN
        RAISE EXCEPTION 'reconciliation identity-repair predecessor must share the exact stable scope'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_predecessor
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_predecessor
    BEFORE INSERT OR UPDATE OF predecessor_repair_id ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION enforce_reconciliation_identity_repair_predecessor();

-- Once terminal, the complete candidate is a durable proof record.  The only
-- tolerated no-op is the automatic timestamp touch performed by the monotonic
-- trigger, which is normalised back to the existing value here.
CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_terminal_immutability()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.lifecycle_state IN (
        'auto_repaired', 'operator_repaired', 'verification_failed',
        'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
    ) THEN
        NEW.updated_at := OLD.updated_at;
        IF NEW IS DISTINCT FROM OLD THEN
            RAISE EXCEPTION 'terminal reconciliation identity-repair candidate is immutable'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_terminal_immutability
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_terminal_immutability
    BEFORE UPDATE ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION enforce_reconciliation_identity_repair_terminal_immutability();

-- Immutable receipts retain every observation and every decision/command event.
CREATE TABLE IF NOT EXISTS reconciliation_identity_repair_observations (
    id                         BIGSERIAL PRIMARY KEY,
    repair_id                  BIGINT NOT NULL REFERENCES reconciliation_identity_repairs(id) ON DELETE RESTRICT,
    observation_sequence       BIGINT NOT NULL,
    candidate_version          BIGINT NOT NULL,
    observed_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
    evidence_snapshot          JSONB NOT NULL,
    evidence_snapshot_hash     TEXT NOT NULL,
    candidate_fingerprint      TEXT NOT NULL,
    decision                   TEXT NOT NULL,
    reason_codes               TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    notification_fingerprint   TEXT,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_reconciliation_identity_repair_observation_sequence
        UNIQUE (repair_id, observation_sequence)
);

CREATE TABLE IF NOT EXISTS reconciliation_identity_repair_audit (
    id                         BIGSERIAL PRIMARY KEY,
    repair_id                  BIGINT NOT NULL REFERENCES reconciliation_identity_repairs(id) ON DELETE RESTRICT,
    event_type                 TEXT NOT NULL,
    actor                      TEXT,
    candidate_version          BIGINT,
    from_lifecycle_state       TEXT,
    to_lifecycle_state         TEXT,
    command_id                 BIGINT,
    detail                     JSONB NOT NULL DEFAULT '{}'::jsonb,
    before_snapshot            JSONB,
    after_snapshot             JSONB,
    evidence_snapshot_hash     TEXT,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_reconciliation_identity_repair_observations_repair
    ON reconciliation_identity_repair_observations (repair_id, observation_sequence DESC);
CREATE INDEX IF NOT EXISTS idx_reconciliation_identity_repair_audit_repair
    ON reconciliation_identity_repair_audit (repair_id, created_at DESC);

CREATE OR REPLACE FUNCTION reconciliation_identity_repair_reject_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'reconciliation identity-repair evidence is append-only; % is not permitted on %',
        TG_OP, TG_TABLE_NAME
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_observations_append_only
    ON reconciliation_identity_repair_observations;
CREATE TRIGGER trg_reconciliation_identity_repair_observations_append_only
    BEFORE UPDATE OR DELETE ON reconciliation_identity_repair_observations
    FOR EACH ROW EXECUTE FUNCTION reconciliation_identity_repair_reject_mutation();

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_audit_append_only
    ON reconciliation_identity_repair_audit;
CREATE TRIGGER trg_reconciliation_identity_repair_audit_append_only
    BEFORE UPDATE OR DELETE ON reconciliation_identity_repair_audit
    FOR EACH ROW EXECUTE FUNCTION reconciliation_identity_repair_reject_mutation();

-- Automatic repair starts disabled.  Enabling it requires a separately
-- reviewed, approved dry-run digest and attributable enable action.  Runtime
-- code must additionally compare the current dry-run digest before enqueue.
CREATE TABLE IF NOT EXISTS reconciliation_identity_repair_control (
    singleton                   BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    auto_enqueue_enabled        BOOLEAN NOT NULL DEFAULT FALSE,
    approved_dry_run_digest     TEXT,
    reviewed_by                 TEXT,
    reviewed_at                 TIMESTAMPTZ,
    enabled_by                  TEXT,
    enabled_at                  TIMESTAMPTZ,
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_reconciliation_identity_repair_control_enable_proof
        CHECK (
            NOT auto_enqueue_enabled OR (
                approved_dry_run_digest IS NOT NULL
                AND length(trim(approved_dry_run_digest)) > 0
                AND reviewed_by IS NOT NULL
                AND reviewed_at IS NOT NULL
                AND enabled_by IS NOT NULL
                AND enabled_at IS NOT NULL
            )
        )
);
INSERT INTO reconciliation_identity_repair_control (singleton)
VALUES (TRUE)
ON CONFLICT (singleton) DO NOTHING;

-- Dedicated command identity.  This permanent partial uniqueness key prevents
-- a retry after completion from creating another rebind command for the same
-- candidate evidence version.
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS identity_repair_id BIGINT;
ALTER TABLE nui_commands ADD COLUMN IF NOT EXISTS identity_repair_version BIGINT;
DO $$
BEGIN
    -- rebind_position_identity commands require identity_repair_id and identity_repair_version;
    -- other commands must not smuggle those idempotency fields.
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'fk_nui_commands_identity_repair'
           AND conrelid = 'nui_commands'::regclass
    ) THEN
        ALTER TABLE nui_commands
          ADD CONSTRAINT fk_nui_commands_identity_repair
          FOREIGN KEY (identity_repair_id)
          REFERENCES reconciliation_identity_repairs(id)
          ON DELETE RESTRICT;
    END IF;
END;
$$;
CREATE UNIQUE INDEX IF NOT EXISTS uq_nui_commands_rebind_identity_repair
    ON nui_commands (identity_repair_id, identity_repair_version)
    WHERE command = 'rebind_position_identity'
      AND identity_repair_id IS NOT NULL
      AND identity_repair_version IS NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'chk_nui_commands_rebind_identity_repair_reference'
           AND conrelid = 'nui_commands'::regclass
    ) THEN
        ALTER TABLE nui_commands
          ADD CONSTRAINT chk_nui_commands_rebind_identity_repair_reference
          CHECK (
              (command = 'rebind_position_identity'
               AND identity_repair_id IS NOT NULL
               AND identity_repair_version IS NOT NULL)
              OR
              (command <> 'rebind_position_identity'
               AND identity_repair_id IS NULL
               AND identity_repair_version IS NULL)
          );
    END IF;
END;
$$;

-- Least privilege: the bridge can append/read the ledger and advance candidate
-- state, but no application role can alter or erase observation/audit history.
GRANT SELECT, INSERT, UPDATE ON reconciliation_identity_repairs TO strategy_user;
GRANT SELECT, INSERT ON reconciliation_identity_repair_observations TO strategy_user;
GRANT SELECT, INSERT ON reconciliation_identity_repair_audit TO strategy_user;
GRANT SELECT ON reconciliation_identity_repair_control TO strategy_user;
GRANT USAGE, SELECT ON SEQUENCE reconciliation_identity_repairs_id_seq,
    reconciliation_identity_repair_observations_id_seq,
    reconciliation_identity_repair_audit_id_seq TO strategy_user;
REVOKE UPDATE, DELETE ON reconciliation_identity_repair_observations FROM strategy_user;
REVOKE UPDATE, DELETE ON reconciliation_identity_repair_audit FROM strategy_user;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nt_trading_ops') THEN
        GRANT SELECT ON reconciliation_identity_repairs,
            reconciliation_identity_repair_observations,
            reconciliation_identity_repair_audit,
            reconciliation_identity_repair_control TO nt_trading_ops;
        GRANT INSERT ON reconciliation_identity_repair_audit TO nt_trading_ops;
        GRANT USAGE, SELECT ON SEQUENCE reconciliation_identity_repair_audit_id_seq
            TO nt_trading_ops;
        REVOKE UPDATE, DELETE ON reconciliation_identity_repair_observations,
            reconciliation_identity_repair_audit FROM nt_trading_ops;
    END IF;
END;
$$;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('58_reconciliation_identity_repair.sql', '09eb1cc5b694d793fd99031c9d67804a') ON CONFLICT DO NOTHING;
