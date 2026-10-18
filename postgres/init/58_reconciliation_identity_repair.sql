-- 58_reconciliation_identity_repair.sql
-- Durable, evidence-driven ledger for exact live_trades.nt_position_id repairs.
--
-- Safety boundary: this migration creates durable proof/audit/control surfaces;
-- it does NOT enable automatic enqueue and does NOT change a journal identity.
-- A bridge command must still re-read fresh authoritative proof, but only the
-- dedicated SECURITY DEFINER function below may perform the compare-and-swap
-- update. Legacy rows with incomplete scope retain honest NULLs and are
-- represented only as hard-blocked candidates.
--
-- Additive and replay-safe.  Apply to a populated production DB only under the
-- separately approved rollout runbook: the live_trades revision trigger changes
-- every future UPDATE and therefore requires all writers to be compatibility
-- verified before automatic repair is ever enabled.

BEGIN;

-- The mutation owner, authenticated-intent capability, and proof-executor
-- capability are deliberately separate from every shared application/admin
-- login.  None can log in.  A later rollout must provision distinct manager
-- and bridge service identities and grant each only its single capability;
-- this migration does not make either capability live.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'identity_repair_owner') THEN
        CREATE ROLE identity_repair_owner NOLOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'identity_repair_executor') THEN
        CREATE ROLE identity_repair_executor NOLOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'identity_repair_intent') THEN
        CREATE ROLE identity_repair_intent NOLOGIN NOINHERIT;
    END IF;
END;
$$;

-- ---------------------------------------------------------------------------
-- Journal scope and optimistic-concurrency revision.
-- ---------------------------------------------------------------------------
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS account_id TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS declared_position_mode TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS position_mode_source TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS nt_strategy_id TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS instrument_id TEXT;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS manager_strategy_id TEXT
    GENERATED ALWAYS AS (strategy_id) STORED;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS cache_position_id TEXT
    GENERATED ALWAYS AS (nt_position_id) STORED;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS opening_client_order_id TEXT
    GENERATED ALWAYS AS (opening_order_id) STORED;
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS identity_revision BIGINT NOT NULL DEFAULT 1;

CREATE OR REPLACE FUNCTION increment_live_trade_identity_revision()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.strategy_id IS DISTINCT FROM OLD.strategy_id
       OR NEW.nt_strategy_id IS DISTINCT FROM OLD.nt_strategy_id
       OR NEW.venue IS DISTINCT FROM OLD.venue
       OR NEW.account_id IS DISTINCT FROM OLD.account_id
       OR NEW.declared_position_mode IS DISTINCT FROM OLD.declared_position_mode
       OR NEW.position_mode_source IS DISTINCT FROM OLD.position_mode_source
       OR NEW.instrument_id IS DISTINCT FROM OLD.instrument_id
       OR NEW.nt_position_id IS DISTINCT FROM OLD.nt_position_id
       OR NEW.opening_order_id IS DISTINCT FROM OLD.opening_order_id
       OR NEW.venue_order_id IS DISTINCT FROM OLD.venue_order_id
       OR NEW.symbol IS DISTINCT FROM OLD.symbol
       OR NEW.side IS DISTINCT FROM OLD.side
       OR NEW.direction IS DISTINCT FROM OLD.direction
       OR NEW.pos_dir IS DISTINCT FROM OLD.pos_dir THEN
        NEW.identity_revision := COALESCE(OLD.identity_revision, 0) + 1;
    ELSE
        -- Ignore telemetry updates and any attempted direct revision write.
        NEW.identity_revision := OLD.identity_revision;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_live_trades_identity_revision ON live_trades;
CREATE TRIGGER trg_live_trades_identity_revision
    BEFORE UPDATE ON live_trades
    FOR EACH ROW EXECUTE FUNCTION increment_live_trade_identity_revision();

-- Existing migrations intentionally grant broad UPDATE rights on live_trades
-- for telemetry and close paths.  PostgreSQL table-level UPDATE cannot be
-- selectively denied for one column, so this trigger is the database-enforced
-- deny boundary for identity changes.  Only the dedicated SECURITY DEFINER
-- owner can pass it; unrelated journal updates remain unaffected.
CREATE OR REPLACE FUNCTION enforce_live_trade_identity_repair_owner()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF (
        NEW.strategy_id IS DISTINCT FROM OLD.strategy_id
        OR NEW.nt_strategy_id IS DISTINCT FROM OLD.nt_strategy_id
        OR NEW.venue IS DISTINCT FROM OLD.venue
        OR NEW.account_id IS DISTINCT FROM OLD.account_id
        OR NEW.declared_position_mode IS DISTINCT FROM OLD.declared_position_mode
        OR NEW.position_mode_source IS DISTINCT FROM OLD.position_mode_source
        OR NEW.instrument_id IS DISTINCT FROM OLD.instrument_id
        OR NEW.nt_position_id IS DISTINCT FROM OLD.nt_position_id
        OR NEW.opening_order_id IS DISTINCT FROM OLD.opening_order_id
        OR NEW.venue_order_id IS DISTINCT FROM OLD.venue_order_id
        OR NEW.symbol IS DISTINCT FROM OLD.symbol
        OR NEW.side IS DISTINCT FROM OLD.side
        OR NEW.direction IS DISTINCT FROM OLD.direction
        OR NEW.pos_dir IS DISTINCT FROM OLD.pos_dir
    ) AND current_user <> 'identity_repair_owner' THEN
        RAISE EXCEPTION 'live_trades semantic identity may be changed only by the identity-repair owner'
            USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END;
$$;
ALTER FUNCTION enforce_live_trade_identity_repair_owner()
    OWNER TO identity_repair_owner;

DROP TRIGGER IF EXISTS trg_live_trades_00_identity_repair_owner ON live_trades;
CREATE TRIGGER trg_live_trades_00_identity_repair_owner
    BEFORE UPDATE ON live_trades
    FOR EACH ROW EXECUTE FUNCTION enforce_live_trade_identity_repair_owner();

-- Replace the legacy symbol/direction-only uniqueness rule. Complete rows use
-- the exact immutable identity scope; incomplete legacy rows remain quarantined
-- behind a narrower NULL-aware uniqueness rule and are never repair-eligible.
DROP INDEX IF EXISTS uniq_live_trades_open;
DROP INDEX IF EXISTS idx_live_trades_identity_scope_open;
CREATE UNIQUE INDEX IF NOT EXISTS uq_live_trades_complete_identity_open
    ON live_trades (
        manager_strategy_id, nt_strategy_id, venue, account_id,
        declared_position_mode, position_mode_source, instrument_id,
        cache_position_id, opening_client_order_id
    )
    WHERE status = 'open'
      AND account_id IS NOT NULL AND length(trim(account_id)) > 0
      AND declared_position_mode IN ('HEDGING', 'NETTING')
      AND position_mode_source = 'runner_config'
      AND nt_strategy_id IS NOT NULL AND length(trim(nt_strategy_id)) > 0
      AND instrument_id IS NOT NULL AND length(trim(instrument_id)) > 0
      AND cache_position_id IS NOT NULL AND length(trim(cache_position_id)) > 0
      AND opening_client_order_id IS NOT NULL
      AND length(trim(opening_client_order_id)) > 0;
CREATE UNIQUE INDEX IF NOT EXISTS uq_live_trades_incomplete_identity_open
    ON live_trades (manager_strategy_id, venue, account_id, symbol, pos_dir)
    NULLS NOT DISTINCT
    WHERE status = 'open'
      AND (
          account_id IS NULL OR length(trim(account_id)) = 0
          OR declared_position_mode IS NULL
          OR declared_position_mode NOT IN ('HEDGING', 'NETTING')
          OR position_mode_source IS DISTINCT FROM 'runner_config'
          OR nt_strategy_id IS NULL OR length(trim(nt_strategy_id)) = 0
          OR instrument_id IS NULL OR length(trim(instrument_id)) = 0
          OR cache_position_id IS NULL OR length(trim(cache_position_id)) = 0
          OR opening_client_order_id IS NULL
          OR length(trim(opening_client_order_id)) = 0
      );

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
    manager_strategy_id        TEXT NOT NULL,
    venue                      TEXT NOT NULL,
    account_id                 TEXT,
    position_mode              TEXT,
    readiness_client_id        TEXT,
    cache_position_id          TEXT NOT NULL,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_reconciliation_identity_repair_scope_guard
    UNIQUE NULLS NOT DISTINCT (
        manager_strategy_id, venue, account_id, position_mode, cache_position_id
    )
);

CREATE TABLE IF NOT EXISTS reconciliation_identity_repairs (
    id                         BIGSERIAL PRIMARY KEY,
    manager_strategy_id        TEXT NOT NULL,
    nt_strategy_id             TEXT NOT NULL,
    venue                      TEXT NOT NULL,
    account_id                 TEXT,
    position_mode              TEXT,
    readiness_client_id        TEXT,
    cache_position_id          TEXT NOT NULL,
    cache_opening_client_order_id TEXT,
    reported_position_id       TEXT,
    cache_instrument_id        TEXT,
    cache_direction            TEXT,
    cache_quantity             NUMERIC(30, 12),
    reported_quantity          NUMERIC(30, 12),
    reported_position_side     TEXT,
    cache_entry_price          NUMERIC(30, 12),
    reported_entry_price       NUMERIC(30, 12),
    reported_observed_at       TIMESTAMPTZ,
    readiness_evidence_received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    journal_trade_id           BIGINT REFERENCES live_trades(id) ON DELETE RESTRICT,
    journal_cache_position_id  TEXT,
    journal_declared_position_mode TEXT,
    journal_position_mode_source TEXT,
    journal_opening_client_order_id TEXT,
    journal_opening_venue_order_id  TEXT,
    journal_direction          TEXT,
    journal_quantity           NUMERIC(30, 12),
    journal_entry_price        NUMERIC(30, 12),
    journal_identity_revision  BIGINT,
    evidence_snapshot          JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence_snapshot_hash     TEXT NOT NULL,
    candidate_fingerprint      TEXT NOT NULL,
    readiness_receipt          JSONB NOT NULL,
    -- The first receipt is an immutable provenance record.  The three
    -- similarly named columns above are deliberately the *current* material
    -- evidence and advance with candidate_version on a proven material change.
    first_evidence_snapshot    JSONB NOT NULL,
    first_evidence_snapshot_hash TEXT NOT NULL,
    first_candidate_fingerprint TEXT NOT NULL,
    first_readiness_receipt    JSONB NOT NULL,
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
    repair_command_id          BIGINT,
    repair_command_lease_id    TEXT,
    repair_readiness_receipt   JSONB,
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
            scope_complete = COALESCE((
                length(trim(nt_strategy_id)) > 0
                AND length(trim(venue)) > 0
                AND account_id IS NOT NULL AND length(trim(account_id)) > 0
                AND position_mode IN ('HEDGING', 'NETTING')
                AND readiness_client_id IS NOT NULL
                AND length(trim(readiness_client_id)) > 0
                AND length(trim(cache_position_id)) > 0
                AND cache_instrument_id IS NOT NULL
                AND length(trim(cache_instrument_id)) > 0
                AND cache_opening_client_order_id IS NOT NULL
                AND length(trim(cache_opening_client_order_id)) > 0
                AND reported_position_id IS NOT NULL
                AND length(trim(reported_position_id)) > 0
                AND reported_position_side IS NOT NULL
                AND reported_position_side IN ('LONG', 'SHORT')
                AND reported_quantity IS NOT NULL AND reported_quantity > 0
                AND cache_quantity IS NOT NULL AND cache_quantity > 0
                AND cache_entry_price IS NOT NULL AND cache_entry_price > 0
                AND reported_entry_price IS NOT NULL AND reported_entry_price > 0
                AND journal_trade_id IS NOT NULL
                AND journal_cache_position_id IS NOT NULL
                AND length(trim(journal_cache_position_id)) > 0
                AND journal_declared_position_mode IS NOT NULL
                AND journal_declared_position_mode = position_mode
                AND journal_position_mode_source = 'runner_config'
                AND journal_opening_client_order_id IS NOT NULL
                AND journal_opening_client_order_id = cache_opening_client_order_id
                AND journal_direction IN ('LONG', 'SHORT')
                AND journal_quantity IS NOT NULL AND journal_quantity > 0
                AND journal_entry_price IS NOT NULL AND journal_entry_price > 0
                AND journal_identity_revision IS NOT NULL
                AND journal_identity_revision > 0
            ), FALSE)
            AND (
                scope_complete
                OR (
                    NOT scope_complete
             AND automated_decision = 'hard_block'
                    AND 'legacy_scope_incomplete' = ANY(decision_reason_codes)
                )
            )
        )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_reconciliation_identity_repairs_active_scope
    ON reconciliation_identity_repairs
       (manager_strategy_id, venue, account_id, position_mode, cache_position_id)
    NULLS NOT DISTINCT
    WHERE lifecycle_state NOT IN (
        'auto_repaired', 'operator_repaired', 'verification_failed',
        'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
    );

CREATE INDEX IF NOT EXISTS idx_reconciliation_identity_repairs_state_seen
    ON reconciliation_identity_repairs (lifecycle_state, last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_reconciliation_identity_repairs_strategy_seen
    ON reconciliation_identity_repairs (manager_strategy_id, last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_reconciliation_identity_repairs_predecessor
    ON reconciliation_identity_repairs (predecessor_repair_id)
    WHERE predecessor_repair_id IS NOT NULL;

-- Acquire a transaction-scoped row lock for the complete immutable scope.
-- The INSERT makes the guard durable for an otherwise empty/fully terminal
-- scope; the row lock then serializes every candidate INSERT and lifecycle
-- transition in that scope.  The later predecessor check consequently reads
-- the latest committed terminal record rather than a pre-transition snapshot.
CREATE OR REPLACE FUNCTION lock_reconciliation_identity_repair_scope(
    p_manager_strategy_id TEXT,
    p_venue TEXT,
    p_account_id TEXT,
    p_position_mode TEXT,
    p_cache_position_id TEXT
)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    INSERT INTO reconciliation_identity_repair_scope_guards (
        manager_strategy_id, venue, account_id, position_mode, cache_position_id
    ) VALUES (
        p_manager_strategy_id, p_venue, p_account_id, p_position_mode,
        p_cache_position_id
    )
    ON CONFLICT DO NOTHING;

    PERFORM 1
      FROM reconciliation_identity_repair_scope_guards
     WHERE manager_strategy_id = p_manager_strategy_id
       AND venue = p_venue
       AND account_id IS NOT DISTINCT FROM p_account_id
       AND position_mode IS NOT DISTINCT FROM p_position_mode
       AND cache_position_id = p_cache_position_id
     FOR UPDATE;
END;
$$;

REVOKE ALL ON reconciliation_identity_repair_scope_guards FROM PUBLIC;
REVOKE ALL ON FUNCTION lock_reconciliation_identity_repair_scope(
    TEXT, TEXT, TEXT, TEXT, TEXT
) FROM PUBLIC;

CREATE OR REPLACE FUNCTION lock_reconciliation_identity_repair_candidate_scope()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM lock_reconciliation_identity_repair_scope(
        NEW.manager_strategy_id, NEW.venue, NEW.account_id, NEW.position_mode,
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
    BEFORE INSERT ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION lock_reconciliation_identity_repair_candidate_scope();

-- Candidate creation always begins from the single canonical initial state.
-- Later states require an explicit, audited transition owned by a dedicated
-- database function.
CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_initial_state()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.lifecycle_state <> 'detected'
       OR NEW.candidate_version <> 1
       OR NEW.observation_sequence <> 1
       OR NEW.occurrence_count <> 1 THEN
        RAISE EXCEPTION 'new reconciliation identity-repair candidate must start at detected version 1'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_10_initial_state
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_10_initial_state
    BEFORE INSERT ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION enforce_reconciliation_identity_repair_initial_state();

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
        NEW.reported_position_id IS DISTINCT FROM OLD.reported_position_id
        OR NEW.reported_quantity IS DISTINCT FROM OLD.reported_quantity
        OR NEW.reported_position_side IS DISTINCT FROM OLD.reported_position_side
        OR NEW.reported_entry_price IS DISTINCT FROM OLD.reported_entry_price
        OR NEW.cache_instrument_id IS DISTINCT FROM OLD.cache_instrument_id
        OR NEW.cache_opening_client_order_id IS DISTINCT FROM OLD.cache_opening_client_order_id
        OR NEW.cache_direction IS DISTINCT FROM OLD.cache_direction
        OR NEW.cache_quantity IS DISTINCT FROM OLD.cache_quantity
        OR NEW.cache_entry_price IS DISTINCT FROM OLD.cache_entry_price
        OR NEW.journal_trade_id IS DISTINCT FROM OLD.journal_trade_id
        OR NEW.journal_cache_position_id IS DISTINCT FROM OLD.journal_cache_position_id
        OR NEW.journal_declared_position_mode
            IS DISTINCT FROM OLD.journal_declared_position_mode
        OR NEW.journal_position_mode_source IS DISTINCT FROM OLD.journal_position_mode_source
        OR NEW.journal_opening_client_order_id IS DISTINCT FROM OLD.journal_opening_client_order_id
        OR NEW.journal_opening_venue_order_id IS DISTINCT FROM OLD.journal_opening_venue_order_id
        OR NEW.journal_direction IS DISTINCT FROM OLD.journal_direction
        OR NEW.journal_quantity IS DISTINCT FROM OLD.journal_quantity
        OR NEW.journal_entry_price IS DISTINCT FROM OLD.journal_entry_price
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
    IF NEW.readiness_evidence_received_at IS DISTINCT FROM OLD.readiness_evidence_received_at
       AND NEW.readiness_receipt IS NOT DISTINCT FROM OLD.readiness_receipt THEN
        RAISE EXCEPTION 'readiness receipt timestamp cannot advance without a new receipt'
            USING ERRCODE = '23514';
    END IF;
    receipt_changed := NEW.readiness_receipt IS DISTINCT FROM OLD.readiness_receipt;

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
    IF NEW.manager_strategy_id IS DISTINCT FROM OLD.manager_strategy_id
       OR NEW.nt_strategy_id IS DISTINCT FROM OLD.nt_strategy_id
       OR NEW.venue IS DISTINCT FROM OLD.venue
       OR NEW.account_id IS DISTINCT FROM OLD.account_id
       OR NEW.position_mode IS DISTINCT FROM OLD.position_mode
       OR NEW.readiness_client_id IS DISTINCT FROM OLD.readiness_client_id
       OR NEW.cache_position_id IS DISTINCT FROM OLD.cache_position_id
       OR NEW.cache_opening_client_order_id IS DISTINCT FROM OLD.cache_opening_client_order_id
       OR NEW.predecessor_repair_id IS DISTINCT FROM OLD.predecessor_repair_id
       OR NEW.first_candidate_fingerprint IS DISTINCT FROM OLD.first_candidate_fingerprint
       OR NEW.first_readiness_receipt IS DISTINCT FROM OLD.first_readiness_receipt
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
       OR NEW.first_readiness_receipt IS DISTINCT FROM NEW.readiness_receipt
       OR NEW.first_evidence_received_at IS DISTINCT FROM NEW.readiness_evidence_received_at THEN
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
        NEW.manager_strategy_id, NEW.venue, NEW.account_id, NEW.position_mode,
        NEW.cache_position_id
    );

    -- A successor is linked to the *latest* terminal record in this exact
    -- scope.  NULL is valid only for the first candidate ever seen in scope.
    IF TG_OP = 'INSERT' THEN
        SELECT * INTO latest_terminal_predecessor
         FROM reconciliation_identity_repairs
         WHERE manager_strategy_id = NEW.manager_strategy_id
           AND venue = NEW.venue
           AND account_id IS NOT DISTINCT FROM NEW.account_id
           AND position_mode IS NOT DISTINCT FROM NEW.position_mode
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

    IF predecessor.manager_strategy_id IS DISTINCT FROM NEW.manager_strategy_id
       OR predecessor.nt_strategy_id IS DISTINCT FROM NEW.nt_strategy_id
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
    readiness_receipt          JSONB NOT NULL,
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

-- Every candidate lifecycle transition leaves an append-only audit record,
-- including ingestion/triage/verification paths outside the apply function.
-- Detailed repair_claimed/identity_rebind_committed events remain additive.
CREATE OR REPLACE FUNCTION append_reconciliation_identity_repair_lifecycle_audit()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF TG_OP = 'INSERT'
       OR OLD.lifecycle_state IS DISTINCT FROM NEW.lifecycle_state THEN
        INSERT INTO reconciliation_identity_repair_audit (
            repair_id, event_type, actor, candidate_version,
            from_lifecycle_state, to_lifecycle_state, command_id,
            detail, evidence_snapshot_hash
        ) VALUES (
            NEW.id, 'lifecycle_transition',
            COALESCE(NULLIF(NEW.repair_actor, ''), session_user),
            NEW.candidate_version,
            CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE OLD.lifecycle_state END,
            NEW.lifecycle_state, NEW.repair_command_id,
            jsonb_build_object('operation', TG_OP),
            NEW.evidence_snapshot_hash
        );
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION append_reconciliation_identity_repair_lifecycle_audit()
    FROM PUBLIC;

DROP TRIGGER IF EXISTS trg_reconciliation_identity_repair_lifecycle_audit
    ON reconciliation_identity_repairs;
CREATE TRIGGER trg_reconciliation_identity_repair_lifecycle_audit
    AFTER INSERT OR UPDATE OF lifecycle_state ON reconciliation_identity_repairs
    FOR EACH ROW EXECUTE FUNCTION append_reconciliation_identity_repair_lifecycle_audit();

-- Cross-language hash framing uses UTF-8 byte lengths, so arbitrary identifier
-- text cannot create delimiter collisions. Receipt timestamps/generations are
-- intentionally excluded from the material hash.
CREATE OR REPLACE FUNCTION reconciliation_identity_repair_framed_sha256(
    p_domain TEXT,
    p_values TEXT[]
)
RETURNS TEXT
LANGUAGE sql
IMMUTABLE
STRICT
SET search_path = pg_catalog, public
AS $$
    SELECT 'sha256:' || encode(
        digest(
            convert_to(
                p_domain || COALESCE((
                    SELECT string_agg(
                        CASE
                            WHEN framed.value IS NULL THEN '-1:'
                            ELSE octet_length(framed.value)::TEXT || ':' || framed.value
                        END,
                        '' ORDER BY framed.ordinality
                    )
                      FROM unnest(p_values) WITH ORDINALITY
                           AS framed(value, ordinality)
                ), ''),
                'UTF8'
            ),
            'sha256'
        ),
        'hex'
    );
$$;
ALTER FUNCTION reconciliation_identity_repair_framed_sha256(TEXT, TEXT[])
    OWNER TO identity_repair_owner;
REVOKE ALL ON FUNCTION reconciliation_identity_repair_framed_sha256(TEXT, TEXT[])
    FROM PUBLIC;

-- Sole candidate-observation persistence boundary. The caller supplies a
-- canonical v1 observation, while this function re-hashes it, obtains the
-- stable scope lock, re-reads the exact journal row, upserts only the active
-- candidate, and appends the immutable observation. It never enqueues or
-- applies a repair and never mutates live_trades.
CREATE OR REPLACE FUNCTION record_reconciliation_identity_repair_observation(
    p_observation JSONB
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    snapshot JSONB;
    receipt JSONB;
    manager_id TEXT;
    nt_id TEXT;
    venue_id TEXT;
    account TEXT;
    mode TEXT;
    client_id TEXT;
    cache_id TEXT;
    opening_id TEXT;
    instrument TEXT;
    evidence_hash TEXT;
    fingerprint TEXT;
    computed_evidence_hash TEXT;
    computed_fingerprint TEXT;
    received_ns NUMERIC;
    now_ns NUMERIC;
    complete_scope BOOLEAN;
    decision TEXT;
    reasons TEXT[];
    checks JSONB;
    material_changed BOOLEAN;
    conflicting_candidate_exists BOOLEAN := FALSE;
    predecessor_id BIGINT;
    journal live_trades%ROWTYPE;
    candidate reconciliation_identity_repairs%ROWTYPE;
BEGIN
    IF p_observation IS NULL
       OR jsonb_typeof(p_observation) <> 'object'
       OR NOT (p_observation ?& ARRAY[
            'contract_version', 'evidence_snapshot', 'evidence_snapshot_hash',
            'candidate_fingerprint', 'readiness_receipt'
       ])
       OR p_observation - ARRAY[
            'contract_version', 'evidence_snapshot', 'evidence_snapshot_hash',
            'candidate_fingerprint', 'readiness_receipt'
       ] <> '{}'::jsonb
       OR jsonb_typeof(p_observation->'contract_version') <> 'number'
       OR p_observation->>'contract_version' <> '1'
       OR jsonb_typeof(p_observation->'evidence_snapshot') <> 'object'
       OR jsonb_typeof(p_observation->'readiness_receipt') <> 'object'
       OR jsonb_typeof(p_observation->'evidence_snapshot_hash') <> 'string'
       OR jsonb_typeof(p_observation->'candidate_fingerprint') <> 'string' THEN
        RAISE EXCEPTION 'invalid reconciliation identity-repair observation envelope'
            USING ERRCODE = '22023';
    END IF;

    snapshot := p_observation->'evidence_snapshot';
    receipt := p_observation->'readiness_receipt';
    evidence_hash := p_observation->>'evidence_snapshot_hash';
    fingerprint := p_observation->>'candidate_fingerprint';

    IF NOT (snapshot ?& ARRAY[
            'contract_version', 'manager_strategy_id', 'nt_strategy_id',
            'venue', 'account_id', 'position_mode', 'readiness_client_id',
            'cache_position_id', 'cache_opening_client_order_id',
            'reported_position_id', 'cache_instrument_id', 'cache_direction',
            'cache_quantity', 'reported_quantity', 'reported_position_side',
            'cache_entry_price', 'reported_entry_price', 'outcome', 'health',
            'provenance', 'journal_trade_id', 'journal_cache_position_id',
            'journal_declared_position_mode', 'journal_position_mode_source',
            'journal_opening_client_order_id', 'journal_opening_venue_order_id',
            'journal_direction', 'journal_quantity', 'journal_entry_price',
            'journal_identity_revision'
       ])
       OR snapshot - ARRAY[
            'contract_version', 'manager_strategy_id', 'nt_strategy_id',
            'venue', 'account_id', 'position_mode', 'readiness_client_id',
            'cache_position_id', 'cache_opening_client_order_id',
            'reported_position_id', 'cache_instrument_id', 'cache_direction',
            'cache_quantity', 'reported_quantity', 'reported_position_side',
            'cache_entry_price', 'reported_entry_price', 'outcome', 'health',
            'provenance', 'journal_trade_id', 'journal_cache_position_id',
            'journal_declared_position_mode', 'journal_position_mode_source',
            'journal_opening_client_order_id', 'journal_opening_venue_order_id',
            'journal_direction', 'journal_quantity', 'journal_entry_price',
            'journal_identity_revision'
       ] <> '{}'::jsonb
       OR jsonb_typeof(snapshot->'contract_version') <> 'number'
       OR snapshot->>'contract_version' <> '1'
       OR jsonb_typeof(snapshot->'provenance') <> 'array'
       OR jsonb_array_length(snapshot->'provenance') = 0
       OR EXISTS (
            SELECT 1
              FROM jsonb_array_elements(snapshot->'provenance') AS source(value)
             WHERE jsonb_typeof(source.value) <> 'string'
                OR source.value #>> '{}' <> 'NATIVE'
       )
       OR EXISTS (
            SELECT 1
              FROM unnest(ARRAY[
                    'manager_strategy_id', 'nt_strategy_id', 'venue', 'account_id',
                    'position_mode', 'readiness_client_id', 'cache_position_id',
                    'cache_opening_client_order_id', 'reported_position_id',
                    'cache_instrument_id', 'cache_direction', 'cache_quantity',
                    'reported_quantity', 'reported_position_side',
                    'cache_entry_price', 'reported_entry_price', 'outcome', 'health',
                    'journal_cache_position_id', 'journal_declared_position_mode',
                    'journal_position_mode_source', 'journal_opening_client_order_id',
                    'journal_direction', 'journal_quantity', 'journal_entry_price'
              ]) AS required_text(key)
             WHERE jsonb_typeof(snapshot->required_text.key) <> 'string'
                OR length(trim(snapshot->>required_text.key)) = 0
       )
       OR NOT (
            jsonb_typeof(snapshot->'journal_opening_venue_order_id') = 'null'
            OR (
                jsonb_typeof(snapshot->'journal_opening_venue_order_id') = 'string'
                AND length(trim(snapshot->>'journal_opening_venue_order_id')) > 0
            )
       )
       OR jsonb_typeof(snapshot->'journal_trade_id') <> 'number'
       OR jsonb_typeof(snapshot->'journal_identity_revision') <> 'number'
       OR snapshot->>'journal_trade_id' !~ '^[1-9][0-9]*$'
       OR snapshot->>'journal_identity_revision' !~ '^[1-9][0-9]*$'
       OR snapshot->>'cache_quantity' !~ '^(?:0\.[0-9]*[1-9]|[1-9][0-9]*(?:\.[0-9]*[1-9])?)$'
       OR snapshot->>'reported_quantity' !~ '^(?:0\.[0-9]*[1-9]|[1-9][0-9]*(?:\.[0-9]*[1-9])?)$'
       OR snapshot->>'cache_entry_price' !~ '^(?:0\.[0-9]*[1-9]|[1-9][0-9]*(?:\.[0-9]*[1-9])?)$'
       OR snapshot->>'reported_entry_price' !~ '^(?:0\.[0-9]*[1-9]|[1-9][0-9]*(?:\.[0-9]*[1-9])?)$'
       OR snapshot->>'journal_quantity' !~ '^(?:0\.[0-9]*[1-9]|[1-9][0-9]*(?:\.[0-9]*[1-9])?)$'
       OR snapshot->>'journal_entry_price' !~ '^(?:0\.[0-9]*[1-9]|[1-9][0-9]*(?:\.[0-9]*[1-9])?)$'
       OR snapshot->>'position_mode' NOT IN ('HEDGING', 'NETTING')
       OR snapshot->>'cache_direction' NOT IN ('LONG', 'SHORT')
       OR snapshot->>'reported_position_side' NOT IN ('LONG', 'SHORT')
       OR snapshot->>'journal_direction' NOT IN ('LONG', 'SHORT')
       OR snapshot->>'outcome' <> 'COMPLETE'
       OR snapshot->>'health' <> 'HEALTHY'
       OR snapshot->>'reported_position_id' <> snapshot->>'cache_position_id'
       OR snapshot->>'journal_cache_position_id' = snapshot->>'cache_position_id' THEN
        RAISE EXCEPTION 'malformed reconciliation identity-repair material observation'
            USING ERRCODE = '22023';
    END IF;

    -- Bound every later cast to its destination storage type while the values
    -- are still canonical text. This preserves a controlled 22023 boundary
    -- for oversized but otherwise regex-valid input.
    IF length(snapshot->>'journal_trade_id') > 19
       OR (
            length(snapshot->>'journal_trade_id') = 19
            AND snapshot->>'journal_trade_id' > '9223372036854775807'
       )
       OR length(snapshot->>'journal_identity_revision') > 19
       OR (
            length(snapshot->>'journal_identity_revision') = 19
            AND snapshot->>'journal_identity_revision' > '9223372036854775807'
       )
       OR EXISTS (
            SELECT 1
              FROM unnest(ARRAY[
                    'cache_quantity', 'reported_quantity',
                    'cache_entry_price', 'reported_entry_price',
                    'journal_quantity', 'journal_entry_price'
              ]) AS bounded_decimal(key)
             WHERE length(split_part(snapshot->>bounded_decimal.key, '.', 1)) > 18
                OR length(split_part(snapshot->>bounded_decimal.key, '.', 2)) > 12
       ) THEN
        RAISE EXCEPTION 'malformed reconciliation identity-repair material observation'
            USING ERRCODE = '22023';
    END IF;

    IF NOT (receipt ?& ARRAY[
            'request_id', 'client_id', 'account_id', 'instrument_id',
            'position_mode', 'reported_position_id', 'position_side',
            'quantity', 'reported_entry_price',
            'request_generation', 'mode_source_generation',
            'mode_source_timestamp_ns', 'requested_at_ns', 'report_observed_at_ns',
            'completed_at_ns', 'received_at_ns', 'deadline_ns', 'freshness_ns',
            'outcome', 'health', 'provenance'
       ])
       OR receipt - ARRAY[
            'request_id', 'client_id', 'account_id', 'instrument_id',
            'position_mode', 'reported_position_id', 'position_side',
            'quantity', 'reported_entry_price',
            'request_generation', 'mode_source_generation',
            'mode_source_timestamp_ns', 'requested_at_ns', 'report_observed_at_ns',
            'completed_at_ns', 'received_at_ns', 'deadline_ns', 'freshness_ns',
            'outcome', 'health', 'provenance'
       ] <> '{}'::jsonb
       OR jsonb_typeof(receipt->'request_id') <> 'string'
       OR length(trim(receipt->>'request_id')) = 0
       OR EXISTS (
            SELECT 1
              FROM unnest(ARRAY[
                    'client_id', 'account_id', 'instrument_id', 'position_mode',
                    'reported_position_id', 'position_side', 'quantity',
                    'reported_entry_price'
              ]) AS receipt_text(key)
             WHERE jsonb_typeof(receipt->receipt_text.key) <> 'string'
                OR length(trim(receipt->>receipt_text.key)) = 0
       )
       OR receipt->>'client_id' <> snapshot->>'readiness_client_id'
       OR receipt->>'account_id' <> snapshot->>'account_id'
       OR receipt->>'instrument_id' <> snapshot->>'cache_instrument_id'
       OR receipt->>'position_mode' <> snapshot->>'position_mode'
       OR receipt->>'reported_position_id' <> snapshot->>'reported_position_id'
       OR receipt->>'position_side' <> snapshot->>'reported_position_side'
       OR receipt->>'quantity' <> snapshot->>'reported_quantity'
       OR receipt->>'reported_entry_price' <> snapshot->>'reported_entry_price'
       OR jsonb_typeof(receipt->'outcome') <> 'string'
       OR receipt->>'outcome' <> 'COMPLETE'
       OR jsonb_typeof(receipt->'health') <> 'string'
       OR receipt->>'health' <> 'HEALTHY'
       OR receipt->'provenance' IS DISTINCT FROM snapshot->'provenance'
       OR EXISTS (
            SELECT 1
              FROM unnest(ARRAY[
                    'request_generation', 'mode_source_generation',
                    'mode_source_timestamp_ns', 'requested_at_ns',
                    'report_observed_at_ns', 'completed_at_ns', 'received_at_ns',
                    'deadline_ns', 'freshness_ns'
              ]) AS numeric_receipt(key)
             WHERE jsonb_typeof(receipt->numeric_receipt.key) <> 'number'
                OR receipt->>numeric_receipt.key !~ '^[0-9]+$'
       )
       OR receipt->>'request_generation' !~ '^[1-9][0-9]*$'
       OR receipt->>'mode_source_generation' !~ '^[1-9][0-9]*$'
       OR receipt->>'freshness_ns' !~ '^[1-9][0-9]*$' THEN
        RAISE EXCEPTION 'malformed reconciliation identity-repair readiness receipt'
            USING ERRCODE = '22023';
    END IF;

    -- Cast-dependent temporal comparisons run only after the exact numeric
    -- JSON shape has been accepted above. PostgreSQL may reorder Boolean
    -- expressions, so mixing regex guards and casts in one predicate would
    -- not provide a controlled malformed-input boundary.
    IF (receipt->>'mode_source_timestamp_ns')::NUMERIC
            > (receipt->>'report_observed_at_ns')::NUMERIC
       OR (receipt->>'report_observed_at_ns')::NUMERIC
            > (receipt->>'completed_at_ns')::NUMERIC
       OR (receipt->>'requested_at_ns')::NUMERIC
            > (receipt->>'completed_at_ns')::NUMERIC
       OR (receipt->>'completed_at_ns')::NUMERIC
            > (receipt->>'received_at_ns')::NUMERIC
       OR (receipt->>'received_at_ns')::NUMERIC
            > (receipt->>'deadline_ns')::NUMERIC
       OR (receipt->>'received_at_ns')::NUMERIC
            - (receipt->>'completed_at_ns')::NUMERIC
            > (receipt->>'freshness_ns')::NUMERIC
       OR (receipt->>'received_at_ns')::NUMERIC
            - (receipt->>'mode_source_timestamp_ns')::NUMERIC
            > (receipt->>'freshness_ns')::NUMERIC THEN
        RAISE EXCEPTION 'malformed reconciliation identity-repair readiness receipt'
            USING ERRCODE = '22023';
    END IF;

    computed_evidence_hash := reconciliation_identity_repair_framed_sha256(
        'identity-repair-evidence-v1',
        ARRAY[
            snapshot->>'contract_version', snapshot->>'manager_strategy_id',
            snapshot->>'nt_strategy_id', snapshot->>'venue', snapshot->>'account_id',
            snapshot->>'position_mode', snapshot->>'readiness_client_id',
            snapshot->>'cache_position_id', snapshot->>'cache_opening_client_order_id',
            snapshot->>'reported_position_id', snapshot->>'cache_instrument_id',
            snapshot->>'cache_direction', snapshot->>'cache_quantity',
            snapshot->>'reported_quantity', snapshot->>'reported_position_side',
            snapshot->>'cache_entry_price', snapshot->>'reported_entry_price',
            snapshot->>'outcome', snapshot->>'health', snapshot->>'journal_trade_id',
            snapshot->>'journal_cache_position_id',
            snapshot->>'journal_declared_position_mode',
            snapshot->>'journal_position_mode_source',
            snapshot->>'journal_opening_client_order_id',
            snapshot->>'journal_opening_venue_order_id',
            snapshot->>'journal_direction', snapshot->>'journal_quantity',
            snapshot->>'journal_entry_price', snapshot->>'journal_identity_revision'
        ] || ARRAY(
            SELECT provenance.value
              FROM jsonb_array_elements_text(snapshot->'provenance')
                   WITH ORDINALITY AS provenance(value, ordinality)
             ORDER BY provenance.ordinality
        )
    );
    computed_fingerprint := reconciliation_identity_repair_framed_sha256(
        'identity-repair-candidate-v1',
        ARRAY[
            snapshot->>'manager_strategy_id', snapshot->>'venue',
            snapshot->>'account_id', snapshot->>'position_mode',
            snapshot->>'cache_position_id', computed_evidence_hash
        ]
    );
    IF evidence_hash IS DISTINCT FROM computed_evidence_hash
       OR fingerprint IS DISTINCT FROM computed_fingerprint THEN
        RAISE EXCEPTION 'reconciliation identity-repair observation hash mismatch'
            USING ERRCODE = '22023';
    END IF;

    manager_id := snapshot->>'manager_strategy_id';
    nt_id := snapshot->>'nt_strategy_id';
    venue_id := snapshot->>'venue';
    account := snapshot->>'account_id';
    mode := snapshot->>'position_mode';
    client_id := snapshot->>'readiness_client_id';
    cache_id := snapshot->>'cache_position_id';
    opening_id := snapshot->>'cache_opening_client_order_id';
    instrument := snapshot->>'cache_instrument_id';

    PERFORM lock_reconciliation_identity_repair_scope(
        manager_id, venue_id, account, mode, cache_id
    );
    SELECT * INTO candidate
      FROM reconciliation_identity_repairs
     WHERE manager_strategy_id = manager_id
       AND venue = venue_id
       AND account_id IS NOT DISTINCT FROM account
       AND position_mode IS NOT DISTINCT FROM mode
       AND cache_position_id = cache_id
       AND lifecycle_state NOT IN (
            'auto_repaired', 'operator_repaired', 'verification_failed',
            'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
       )
     FOR UPDATE;

    IF FOUND AND (
        candidate.nt_strategy_id IS DISTINCT FROM nt_id
        OR candidate.readiness_client_id IS DISTINCT FROM client_id
        OR candidate.cache_opening_client_order_id IS DISTINCT FROM opening_id
        OR candidate.lifecycle_state NOT IN ('detected', 'queued_auto', 'needs_decision')
    ) THEN
        RAISE EXCEPTION 'active reconciliation identity-repair candidate has conflicting immutable scope'
            USING ERRCODE = '55000';
    END IF;
    IF FOUND AND EXISTS (
        SELECT 1
          FROM nui_commands
         WHERE command = 'rebind_position_identity'
           AND identity_repair_id = candidate.id
           AND identity_repair_version = candidate.candidate_version
           AND status IN ('pending', 'processing')
    ) THEN
        RAISE EXCEPTION 'active reconciliation identity-repair command blocks observation refresh'
            USING ERRCODE = '55000';
    END IF;

    SELECT * INTO journal
      FROM live_trades
     WHERE id = (snapshot->>'journal_trade_id')::BIGINT
     FOR UPDATE;
    IF NOT FOUND
       OR journal.status <> 'open'
       OR journal.strategy_id IS DISTINCT FROM manager_id
       OR journal.nt_strategy_id IS DISTINCT FROM nt_id
       OR journal.venue IS DISTINCT FROM venue_id
       OR journal.account_id IS DISTINCT FROM account
       OR journal.instrument_id IS DISTINCT FROM instrument
       OR journal.nt_position_id IS DISTINCT FROM snapshot->>'journal_cache_position_id'
       OR journal.identity_revision IS DISTINCT FROM
            (snapshot->>'journal_identity_revision')::BIGINT
       OR journal.opening_order_id IS DISTINCT FROM
            snapshot->>'journal_opening_client_order_id'
       OR journal.venue_order_id IS DISTINCT FROM
            snapshot->>'journal_opening_venue_order_id'
       OR journal.declared_position_mode IS DISTINCT FROM
            snapshot->>'journal_declared_position_mode'
       OR journal.position_mode_source IS DISTINCT FROM
            snapshot->>'journal_position_mode_source'
       OR upper(NULLIF(journal.direction, ''))
            IS DISTINCT FROM snapshot->>'journal_direction'
       OR journal.qty::NUMERIC IS DISTINCT FROM
            (snapshot->>'journal_quantity')::NUMERIC
       OR journal.entry_price::NUMERIC IS DISTINCT FROM
            (snapshot->>'journal_entry_price')::NUMERIC THEN
        RAISE EXCEPTION 'reconciliation identity-repair journal observation changed'
            USING ERRCODE = '40001';
    END IF;

    received_ns := (receipt->>'received_at_ns')::NUMERIC;
    now_ns := floor(extract(epoch FROM clock_timestamp()) * 1000000000::NUMERIC);
    IF received_ns > now_ns
       OR now_ns - received_ns > (receipt->>'freshness_ns')::NUMERIC THEN
        RAISE EXCEPTION 'stale reconciliation identity-repair observation receipt'
            USING ERRCODE = '22023';
    END IF;

    SELECT EXISTS (
        SELECT 1
          FROM reconciliation_identity_repairs AS sibling
         WHERE sibling.journal_trade_id = journal.id
           AND sibling.lifecycle_state NOT IN (
                'auto_repaired', 'operator_repaired', 'verification_failed',
                'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
           )
           AND (candidate.id IS NULL OR sibling.id <> candidate.id)
    ) INTO conflicting_candidate_exists;

    complete_scope := (
        mode IN ('HEDGING', 'NETTING')
        AND snapshot->>'cache_direction' IN ('LONG', 'SHORT')
        AND snapshot->>'reported_position_side' IN ('LONG', 'SHORT')
        AND snapshot->>'journal_direction' IN ('LONG', 'SHORT')
        AND snapshot->>'journal_declared_position_mode' = mode
        AND snapshot->>'journal_position_mode_source' = 'runner_config'
        AND snapshot->>'journal_opening_client_order_id' = opening_id
    );
    checks := jsonb_build_object(
        'native_readiness', TRUE,
        'identity_mismatch', snapshot->>'journal_cache_position_id' <> cache_id,
        'position_mode_matches', snapshot->>'journal_declared_position_mode' = mode,
        'position_mode_source', snapshot->>'journal_position_mode_source' = 'runner_config',
        'opening_order_matches', snapshot->>'journal_opening_client_order_id' = opening_id,
        'direction_matches',
            snapshot->>'cache_direction' = snapshot->>'reported_position_side'
            AND snapshot->>'cache_direction' = snapshot->>'journal_direction',
        'quantity_matches',
            (snapshot->>'cache_quantity')::NUMERIC
                = (snapshot->>'reported_quantity')::NUMERIC
            AND (snapshot->>'cache_quantity')::NUMERIC
                = (snapshot->>'journal_quantity')::NUMERIC,
        'entry_price_matches',
            (snapshot->>'cache_entry_price')::NUMERIC
                = (snapshot->>'reported_entry_price')::NUMERIC
            AND (snapshot->>'cache_entry_price')::NUMERIC
                = (snapshot->>'journal_entry_price')::NUMERIC,
        'no_conflicting_candidate', NOT conflicting_candidate_exists
    );

    IF NOT complete_scope THEN
        decision := 'hard_block';
        reasons := ARRAY['legacy_scope_incomplete'];
        IF snapshot->>'journal_declared_position_mode' <> mode THEN
            reasons := reasons || 'position_mode_conflict';
        END IF;
        IF snapshot->>'journal_position_mode_source' <> 'runner_config' THEN
            reasons := reasons || 'position_mode_provenance_conflict';
        END IF;
        IF snapshot->>'journal_opening_client_order_id' <> opening_id THEN
            reasons := reasons || 'opening_order_conflict';
        END IF;
    ELSIF conflicting_candidate_exists THEN
        decision := 'hard_block';
        reasons := ARRAY['conflicting_active_candidate'];
    ELSIF NOT (checks->>'direction_matches')::BOOLEAN THEN
        decision := 'hard_block';
        reasons := ARRAY['direction_conflict'];
    ELSE
        decision := 'needs_decision';
        reasons := ARRAY[]::TEXT[];
        IF NOT (checks->>'quantity_matches')::BOOLEAN THEN
            reasons := reasons || 'quantity_tolerance_review';
        END IF;
        IF NOT (checks->>'entry_price_matches')::BOOLEAN THEN
            reasons := reasons || 'entry_price_tolerance_review';
        END IF;
        IF cardinality(reasons) = 0 THEN
            reasons := ARRAY['automatic_enqueue_disabled'];
        END IF;
    END IF;

    IF candidate.id IS NULL THEN
        SELECT id INTO predecessor_id
          FROM reconciliation_identity_repairs
         WHERE manager_strategy_id = manager_id
           AND venue = venue_id
           AND account_id IS NOT DISTINCT FROM account
           AND position_mode IS NOT DISTINCT FROM mode
           AND cache_position_id = cache_id
           AND lifecycle_state IN (
                'auto_repaired', 'operator_repaired', 'verification_failed',
                'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
           )
         ORDER BY id DESC
         LIMIT 1;

        INSERT INTO reconciliation_identity_repairs (
            manager_strategy_id, nt_strategy_id, venue, account_id,
            position_mode, readiness_client_id, cache_position_id,
            cache_opening_client_order_id, reported_position_id,
            cache_instrument_id, cache_direction, cache_quantity,
            reported_quantity, reported_position_side, cache_entry_price,
            reported_entry_price, reported_observed_at,
            readiness_evidence_received_at, journal_trade_id,
            journal_cache_position_id, journal_declared_position_mode,
            journal_position_mode_source, journal_opening_client_order_id,
            journal_opening_venue_order_id, journal_direction,
            journal_quantity, journal_entry_price, journal_identity_revision,
            evidence_snapshot, evidence_snapshot_hash, candidate_fingerprint,
            readiness_receipt, first_evidence_snapshot,
            first_evidence_snapshot_hash, first_candidate_fingerprint,
            first_readiness_receipt, first_evidence_received_at,
            evidence_checks, scope_complete, automated_decision,
            decision_reason_codes, predecessor_repair_id
        ) VALUES (
            manager_id, nt_id, venue_id, account, mode, client_id, cache_id,
            opening_id, snapshot->>'reported_position_id', instrument,
            snapshot->>'cache_direction', (snapshot->>'cache_quantity')::NUMERIC,
            (snapshot->>'reported_quantity')::NUMERIC,
            snapshot->>'reported_position_side',
            (snapshot->>'cache_entry_price')::NUMERIC,
            (snapshot->>'reported_entry_price')::NUMERIC,
            to_timestamp((receipt->>'report_observed_at_ns')::NUMERIC / 1000000000),
            to_timestamp(received_ns / 1000000000),
            (snapshot->>'journal_trade_id')::BIGINT,
            snapshot->>'journal_cache_position_id',
            snapshot->>'journal_declared_position_mode',
            snapshot->>'journal_position_mode_source',
            snapshot->>'journal_opening_client_order_id',
            snapshot->>'journal_opening_venue_order_id',
            snapshot->>'journal_direction',
            (snapshot->>'journal_quantity')::NUMERIC,
            (snapshot->>'journal_entry_price')::NUMERIC,
            (snapshot->>'journal_identity_revision')::BIGINT,
            snapshot, evidence_hash, fingerprint, receipt,
            snapshot, evidence_hash, fingerprint, receipt,
            to_timestamp(received_ns / 1000000000), checks, complete_scope,
            decision, reasons, predecessor_id
        ) RETURNING * INTO candidate;
    ELSE
        material_changed := (
            candidate.evidence_snapshot_hash IS DISTINCT FROM evidence_hash
            OR candidate.candidate_fingerprint IS DISTINCT FROM fingerprint
            OR candidate.evidence_checks IS DISTINCT FROM checks
            OR candidate.scope_complete IS DISTINCT FROM complete_scope
            OR candidate.automated_decision IS DISTINCT FROM decision
            OR candidate.decision_reason_codes IS DISTINCT FROM reasons
        );
        UPDATE reconciliation_identity_repairs
           SET reported_position_id = snapshot->>'reported_position_id',
               cache_instrument_id = instrument,
               cache_direction = snapshot->>'cache_direction',
               cache_quantity = (snapshot->>'cache_quantity')::NUMERIC,
               reported_quantity = (snapshot->>'reported_quantity')::NUMERIC,
               reported_position_side = snapshot->>'reported_position_side',
               cache_entry_price = (snapshot->>'cache_entry_price')::NUMERIC,
               reported_entry_price = (snapshot->>'reported_entry_price')::NUMERIC,
               reported_observed_at = to_timestamp(
                    (receipt->>'report_observed_at_ns')::NUMERIC / 1000000000
               ),
               readiness_evidence_received_at = to_timestamp(received_ns / 1000000000),
               journal_trade_id = (snapshot->>'journal_trade_id')::BIGINT,
               journal_cache_position_id = snapshot->>'journal_cache_position_id',
               journal_declared_position_mode = snapshot->>'journal_declared_position_mode',
               journal_position_mode_source = snapshot->>'journal_position_mode_source',
               journal_opening_client_order_id = snapshot->>'journal_opening_client_order_id',
               journal_opening_venue_order_id = snapshot->>'journal_opening_venue_order_id',
               journal_direction = snapshot->>'journal_direction',
               journal_quantity = (snapshot->>'journal_quantity')::NUMERIC,
               journal_entry_price = (snapshot->>'journal_entry_price')::NUMERIC,
               journal_identity_revision = (snapshot->>'journal_identity_revision')::BIGINT,
               evidence_snapshot = snapshot,
               evidence_snapshot_hash = evidence_hash,
               candidate_fingerprint = fingerprint,
               readiness_receipt = receipt,
               evidence_checks = checks,
               scope_complete = complete_scope,
               automated_decision = decision,
               decision_reason_codes = reasons,
               candidate_version = candidate.candidate_version
                    + CASE WHEN material_changed THEN 1 ELSE 0 END,
               observation_sequence = candidate.observation_sequence + 1,
               occurrence_count = candidate.occurrence_count + 1,
               last_seen_at = now()
         WHERE id = candidate.id
         RETURNING * INTO candidate;
    END IF;

    INSERT INTO reconciliation_identity_repair_observations (
        repair_id, observation_sequence, candidate_version,
        evidence_snapshot, evidence_snapshot_hash, candidate_fingerprint,
        decision, reason_codes, notification_fingerprint, readiness_receipt
    ) VALUES (
        candidate.id, candidate.observation_sequence, candidate.candidate_version,
        snapshot, evidence_hash, fingerprint, decision, reasons,
        fingerprint, receipt
    );

    RETURN jsonb_build_object(
        'repair_id', candidate.id,
        'candidate_version', candidate.candidate_version,
        'observation_sequence', candidate.observation_sequence,
        'occurrence_count', candidate.occurrence_count,
        'lifecycle_state', candidate.lifecycle_state,
        'evidence_snapshot_hash', candidate.evidence_snapshot_hash,
        'candidate_fingerprint', candidate.candidate_fingerprint
    );
END;
$$;
ALTER FUNCTION record_reconciliation_identity_repair_observation(JSONB)
    OWNER TO identity_repair_owner;
REVOKE ALL ON FUNCTION record_reconciliation_identity_repair_observation(JSONB)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION record_reconciliation_identity_repair_observation(JSONB)
    TO strategy_user;

-- Scope-first manager disposition API.  Direct table rights are revoked below;
-- this is the only externally callable path for non-repairing lifecycle
-- transitions.  Repairing/pending-verification and repaired terminal states
-- remain exclusively owned by the apply and future verification functions.
CREATE OR REPLACE FUNCTION transition_reconciliation_identity_repair_lifecycle(
    p_repair_id BIGINT,
    p_expected_candidate_version BIGINT,
    p_expected_state TEXT,
    p_target_state TEXT,
    p_actor TEXT
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    scope_manager_strategy_id TEXT;
    scope_venue TEXT;
    scope_account_id TEXT;
    scope_position_mode TEXT;
    scope_cache_position_id TEXT;
    candidate reconciliation_identity_repairs%ROWTYPE;
BEGIN
    IF p_repair_id IS NULL OR p_repair_id <= 0
       OR p_expected_candidate_version IS NULL OR p_expected_candidate_version <= 0
       OR p_expected_state IS NULL OR length(trim(p_expected_state)) = 0
       OR p_target_state IS NULL OR length(trim(p_target_state)) = 0
       OR p_actor IS NULL OR length(trim(p_actor)) = 0
       OR p_target_state NOT IN (
            'queued_auto', 'needs_decision', 'rejected_hard_blocker',
            'superseded', 'resolved_without_rebind'
       ) THEN
        RAISE EXCEPTION 'invalid reconciliation identity-repair lifecycle request'
            USING ERRCODE = '22023';
    END IF;

    SELECT manager_strategy_id, venue, account_id, position_mode, cache_position_id
      INTO scope_manager_strategy_id, scope_venue, scope_account_id,
           scope_position_mode, scope_cache_position_id
      FROM reconciliation_identity_repairs
     WHERE id = p_repair_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate % not found', p_repair_id
            USING ERRCODE = 'P0002';
    END IF;

    PERFORM lock_reconciliation_identity_repair_scope(
        scope_manager_strategy_id, scope_venue, scope_account_id,
        scope_position_mode, scope_cache_position_id
    );
    SELECT * INTO candidate
      FROM reconciliation_identity_repairs
     WHERE id = p_repair_id
     FOR UPDATE;
    IF NOT FOUND
       OR candidate.manager_strategy_id IS DISTINCT FROM scope_manager_strategy_id
       OR candidate.venue IS DISTINCT FROM scope_venue
       OR candidate.account_id IS DISTINCT FROM scope_account_id
       OR candidate.position_mode IS DISTINCT FROM scope_position_mode
       OR candidate.cache_position_id IS DISTINCT FROM scope_cache_position_id
       OR candidate.candidate_version IS DISTINCT FROM p_expected_candidate_version
       OR candidate.lifecycle_state IS DISTINCT FROM p_expected_state
       OR NOT reconciliation_identity_repair_allowed_transition(
            candidate.lifecycle_state, p_target_state
       ) THEN
        RAISE EXCEPTION 'reconciliation identity-repair lifecycle compare-and-swap lost'
            USING ERRCODE = '40001';
    END IF;

    -- The manager may not disposition a candidate while its unique repair
    -- command is actionable.  Lock in the same scope -> candidate -> command
    -- order used by command creation so concurrent intent cannot orphan a
    -- pending/processing command behind a terminal candidate.
    PERFORM 1
      FROM nui_commands
     WHERE command = 'rebind_position_identity'
       AND identity_repair_id = p_repair_id
       AND identity_repair_version = p_expected_candidate_version
       AND status IN ('pending', 'processing')
     FOR UPDATE;
    IF FOUND THEN
        RAISE EXCEPTION 'active reconciliation identity-repair command blocks lifecycle transition'
            USING ERRCODE = '55000';
    END IF;

    UPDATE reconciliation_identity_repairs
       SET lifecycle_state = p_target_state,
           repair_actor = p_actor
     WHERE id = p_repair_id
       AND candidate_version = p_expected_candidate_version
       AND lifecycle_state = p_expected_state;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'reconciliation identity-repair lifecycle compare-and-swap lost'
            USING ERRCODE = '40001';
    END IF;
    RETURN p_target_state;
END;
$$;
ALTER FUNCTION transition_reconciliation_identity_repair_lifecycle(
    BIGINT, BIGINT, TEXT, TEXT, TEXT
) OWNER TO identity_repair_owner;
REVOKE ALL ON FUNCTION transition_reconciliation_identity_repair_lifecycle(
    BIGINT, BIGINT, TEXT, TEXT, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION transition_reconciliation_identity_repair_lifecycle(
    BIGINT, BIGINT, TEXT, TEXT, TEXT
) TO identity_repair_intent;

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

-- Repair commands are capability records, not ordinary SDK commands.  Broad
-- historical grants on nui_commands remain for legacy verbs, but direct
-- creation or mutation of this verb is rejected.  The two SECURITY DEFINER
-- APIs below create and claim a command while recording the authenticated
-- session principal in its immutable payload.
CREATE OR REPLACE FUNCTION enforce_reconciliation_identity_repair_command_owner()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF (
        OLD.command = 'rebind_position_identity'
        OR NEW.command = 'rebind_position_identity'
        OR OLD.identity_repair_id IS DISTINCT FROM NEW.identity_repair_id
        OR OLD.identity_repair_version IS DISTINCT FROM NEW.identity_repair_version
    ) AND current_user <> 'identity_repair_owner' THEN
        RAISE EXCEPTION 'identity-repair commands may be changed only by the identity-repair owner'
            USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END;
$$;
ALTER FUNCTION enforce_reconciliation_identity_repair_command_owner()
    OWNER TO identity_repair_owner;

DROP TRIGGER IF EXISTS trg_nui_commands_00_identity_repair_owner ON nui_commands;
CREATE TRIGGER trg_nui_commands_00_identity_repair_owner
    BEFORE INSERT OR UPDATE ON nui_commands
    FOR EACH ROW EXECUTE FUNCTION enforce_reconciliation_identity_repair_command_owner();

CREATE OR REPLACE FUNCTION create_reconciliation_identity_repair_command(
    p_repair_id BIGINT,
    p_expected_candidate_version BIGINT,
    p_actor TEXT
)
RETURNS BIGINT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    scope_manager_strategy_id TEXT;
    scope_venue TEXT;
    scope_account_id TEXT;
    scope_position_mode TEXT;
    scope_cache_position_id TEXT;
    candidate reconciliation_identity_repairs%ROWTYPE;
    existing_command nui_commands%ROWTYPE;
    command_id BIGINT;
    issued_epoch DOUBLE PRECISION;
BEGIN
    IF p_repair_id IS NULL OR p_repair_id <= 0
       OR p_expected_candidate_version IS NULL OR p_expected_candidate_version <= 0
       OR p_actor IS NULL OR length(trim(p_actor)) = 0 THEN
        RAISE EXCEPTION 'invalid reconciliation identity-repair command request'
            USING ERRCODE = '22023';
    END IF;

    SELECT manager_strategy_id, venue, account_id, position_mode, cache_position_id
      INTO scope_manager_strategy_id, scope_venue, scope_account_id,
           scope_position_mode, scope_cache_position_id
      FROM reconciliation_identity_repairs
     WHERE id = p_repair_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate % not found', p_repair_id
            USING ERRCODE = 'P0002';
    END IF;

    PERFORM lock_reconciliation_identity_repair_scope(
        scope_manager_strategy_id, scope_venue, scope_account_id,
        scope_position_mode, scope_cache_position_id
    );
    SELECT * INTO candidate
      FROM reconciliation_identity_repairs
     WHERE id = p_repair_id
     FOR UPDATE;
    IF NOT FOUND
       OR candidate.manager_strategy_id IS DISTINCT FROM scope_manager_strategy_id
       OR candidate.venue IS DISTINCT FROM scope_venue
       OR candidate.account_id IS DISTINCT FROM scope_account_id
       OR candidate.position_mode IS DISTINCT FROM scope_position_mode
       OR candidate.cache_position_id IS DISTINCT FROM scope_cache_position_id
       OR candidate.candidate_version <> p_expected_candidate_version
       OR NOT candidate.scope_complete
       OR candidate.automated_decision = 'hard_block'
       OR candidate.lifecycle_state NOT IN ('queued_auto', 'needs_decision') THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate is not command-eligible'
            USING ERRCODE = '55000';
    END IF;

    IF candidate.lifecycle_state = 'queued_auto'
    THEN
        IF p_actor <> 'system'
           OR candidate.automated_decision <> 'auto_repair'
           OR NOT EXISTS (
                SELECT 1
                  FROM reconciliation_identity_repair_control
                 WHERE singleton = TRUE AND auto_enqueue_enabled = TRUE
           ) THEN
            RAISE EXCEPTION 'automatic reconciliation identity repair is disabled'
                USING ERRCODE = '55000';
        END IF;
    ELSIF p_actor = 'system'
       OR candidate.automated_decision <> 'needs_decision'
       OR NOT ('operator_approved_soft_block' = ANY(candidate.decision_reason_codes)) THEN
        RAISE EXCEPTION 'operator reconciliation identity repair lacks soft-block approval'
            USING ERRCODE = '55000';
    END IF;

    issued_epoch := extract(epoch FROM clock_timestamp());
    INSERT INTO nui_commands (
        strategy_id, command, payload, issued_at, status, lifecycle_state,
        idempotency_key, identity_repair_id, identity_repair_version
    ) VALUES (
        candidate.manager_strategy_id,
        'rebind_position_identity',
        jsonb_build_object(
            'actor', p_actor,
            'requested_by_principal', session_user
        )::TEXT,
        issued_epoch,
        'pending',
        'queued',
        'identity-repair:' || p_repair_id::TEXT || ':' || p_expected_candidate_version::TEXT,
        p_repair_id,
        p_expected_candidate_version
    )
    ON CONFLICT (identity_repair_id, identity_repair_version)
        WHERE command = 'rebind_position_identity'
          AND identity_repair_id IS NOT NULL
          AND identity_repair_version IS NOT NULL
    DO NOTHING
    RETURNING id INTO command_id;

    IF command_id IS NULL THEN
        SELECT * INTO existing_command
          FROM nui_commands
         WHERE command = 'rebind_position_identity'
           AND identity_repair_id = p_repair_id
           AND identity_repair_version = p_expected_candidate_version;
        IF NOT FOUND
           OR existing_command.strategy_id IS DISTINCT FROM candidate.manager_strategy_id
           OR existing_command.payload IS NULL
           OR existing_command.payload::jsonb->>'actor' IS DISTINCT FROM p_actor
           OR existing_command.payload::jsonb->>'requested_by_principal'
                IS DISTINCT FROM session_user THEN
            RAISE EXCEPTION 'existing reconciliation identity-repair command has different immutable intent'
                USING ERRCODE = '55000';
        END IF;
        command_id := existing_command.id;
    END IF;
    RETURN command_id;
END;
$$;
ALTER FUNCTION create_reconciliation_identity_repair_command(BIGINT, BIGINT, TEXT)
    OWNER TO identity_repair_owner;
REVOKE ALL ON FUNCTION create_reconciliation_identity_repair_command(
    BIGINT, BIGINT, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION create_reconciliation_identity_repair_command(
    BIGINT, BIGINT, TEXT
) TO identity_repair_intent;

CREATE OR REPLACE FUNCTION claim_reconciliation_identity_repair_command(
    p_command_id BIGINT,
    p_lease_id TEXT,
    p_lease_seconds DOUBLE PRECISION
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    claimed nui_commands%ROWTYPE;
    candidate reconciliation_identity_repairs%ROWTYPE;
    claim_epoch DOUBLE PRECISION;
BEGIN
    IF p_command_id IS NULL OR p_command_id <= 0
       OR p_lease_id IS NULL OR length(trim(p_lease_id)) = 0
       OR p_lease_seconds IS NULL
       OR NOT (
            p_lease_seconds > 0
            AND p_lease_seconds <= 300
            AND p_lease_seconds < 'Infinity'::DOUBLE PRECISION
       ) THEN
        RAISE EXCEPTION 'invalid reconciliation identity-repair command claim'
            USING ERRCODE = '22023';
    END IF;
    claim_epoch := extract(epoch FROM clock_timestamp());
    UPDATE nui_commands
       SET status = 'processing',
           lifecycle_state = 'claimed',
           acked_at = claim_epoch,
           lease_id = p_lease_id,
           lease_expires_ts = claim_epoch + p_lease_seconds,
           retry_count = retry_count + 1,
           payload = (
               COALESCE(payload, '{}')::jsonb
               || jsonb_build_object('actor_principal', session_user)
           )::TEXT
     WHERE id = p_command_id
       AND command = 'rebind_position_identity'
       AND (
            (status = 'pending' AND lifecycle_state = 'queued')
            OR (
                status = 'processing'
                AND lifecycle_state = 'claimed'
                AND lease_expires_ts IS NOT NULL
                AND lease_expires_ts <= claim_epoch
            )
       )
    RETURNING * INTO claimed;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'reconciliation identity-repair command is not claimable'
            USING ERRCODE = '55000';
    END IF;

    -- Do not lock the candidate here.  The claim is a narrow command lease:
    -- a failed validation rolls its UPDATE back, while observation refresh is
    -- already blocked by this pending/processing command and apply revalidates.
    IF claimed.identity_repair_id IS NULL
       OR claimed.identity_repair_id <= 0
       OR claimed.identity_repair_version IS NULL
       OR claimed.identity_repair_version <= 0 THEN
        RAISE EXCEPTION 'claimed reconciliation identity-repair command lacks a valid candidate link'
            USING ERRCODE = '55000';
    END IF;

    SELECT * INTO candidate
      FROM reconciliation_identity_repairs
     WHERE id = claimed.identity_repair_id
       AND candidate_version = claimed.identity_repair_version;

    IF NOT FOUND
       OR candidate.manager_strategy_id IS DISTINCT FROM claimed.strategy_id
       OR candidate.scope_complete IS NOT TRUE
       OR candidate.lifecycle_state NOT IN ('queued_auto', 'needs_decision')
       OR candidate.nt_strategy_id IS NULL
       OR length(trim(candidate.nt_strategy_id)) = 0
       OR candidate.venue IS NULL
       OR length(trim(candidate.venue)) = 0
       OR candidate.readiness_client_id IS NULL
       OR length(trim(candidate.readiness_client_id)) = 0
       OR candidate.account_id IS NULL
       OR length(trim(candidate.account_id)) = 0
       OR candidate.cache_instrument_id IS NULL
       OR length(trim(candidate.cache_instrument_id)) = 0
       OR candidate.cache_position_id IS NULL
       OR length(trim(candidate.cache_position_id)) = 0
       OR candidate.cache_opening_client_order_id IS NULL
       OR length(trim(candidate.cache_opening_client_order_id)) = 0
       OR candidate.position_mode NOT IN ('HEDGING', 'NETTING') THEN
        RAISE EXCEPTION 'claimed reconciliation identity-repair command has invalid pinned routing scope'
            USING ERRCODE = '55000';
    END IF;

    RETURN jsonb_build_object(
        'command_id', claimed.id,
        'lease_id', claimed.lease_id,
        'lease_expires_ts', claimed.lease_expires_ts,
        'actor', claimed.payload::jsonb->>'actor',
        'actor_principal', claimed.payload::jsonb->>'actor_principal',
        'repair_id', candidate.id,
        'candidate_version', candidate.candidate_version,
        'manager_strategy_id', candidate.manager_strategy_id,
        'nt_strategy_id', candidate.nt_strategy_id,
        'venue', candidate.venue,
        'client_id', candidate.readiness_client_id,
        'account_id', candidate.account_id,
        'position_mode', candidate.position_mode,
        'instrument_id', candidate.cache_instrument_id,
        'cache_position_id', candidate.cache_position_id,
        'opening_order_id', candidate.cache_opening_client_order_id
    );
END;
$$;
ALTER FUNCTION claim_reconciliation_identity_repair_command(BIGINT, TEXT, DOUBLE PRECISION)
    OWNER TO identity_repair_owner;
REVOKE ALL ON FUNCTION claim_reconciliation_identity_repair_command(
    BIGINT, TEXT, DOUBLE PRECISION
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION claim_reconciliation_identity_repair_command(
    BIGINT, TEXT, DOUBLE PRECISION
) TO identity_repair_executor;

-- Sole journal identity mutation boundary for this feature. The bridge owns
-- fresh readiness/cache proof orchestration; this function owns the fixed lock
-- order, exact candidate/command/journal checks, one-column CAS, audit insert,
-- and pending-verification transition. No caller supplies a free-form journal
-- row or scope: every value is cross-checked against the locked candidate.
CREATE OR REPLACE FUNCTION apply_reconciliation_identity_repair(
    p_repair_id BIGINT,
    p_expected_candidate_version BIGINT,
    p_expected_evidence_snapshot_hash TEXT,
    p_expected_candidate_fingerprint TEXT,
    p_expected_journal_identity_revision BIGINT,
    p_expected_current_cache_position_id TEXT,
    p_proposed_cache_position_id TEXT,
    p_actor TEXT,
    p_command_id BIGINT,
    p_command_lease_id TEXT,
    p_readiness_receipt JSONB
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    scope_manager_strategy_id TEXT;
    scope_venue TEXT;
    scope_account_id TEXT;
    scope_position_mode TEXT;
    scope_cache_position_id TEXT;
    candidate reconciliation_identity_repairs%ROWTYPE;
    claimed_command nui_commands%ROWTYPE;
    existing_commit reconciliation_identity_repair_audit%ROWTYPE;
    journal live_trades%ROWTYPE;
    updated_journal live_trades%ROWTYPE;
    before_snapshot JSONB;
    after_snapshot JSONB;
    affected_rows INTEGER;
    auto_enqueue_enabled BOOLEAN := FALSE;
    now_ns NUMERIC;
    repair_now_epoch DOUBLE PRECISION;
    receipt_expired BOOLEAN := FALSE;
BEGIN
    IF p_repair_id IS NULL OR p_repair_id <= 0
       OR p_expected_candidate_version IS NULL OR p_expected_candidate_version <= 0
       OR p_expected_journal_identity_revision IS NULL
       OR p_expected_journal_identity_revision <= 0
       OR p_command_id IS NULL OR p_command_id <= 0
       OR p_command_lease_id IS NULL OR length(trim(p_command_lease_id)) = 0
       OR p_expected_evidence_snapshot_hash IS NULL
       OR length(trim(p_expected_evidence_snapshot_hash)) = 0
       OR p_expected_candidate_fingerprint IS NULL
       OR length(trim(p_expected_candidate_fingerprint)) = 0
       OR p_expected_current_cache_position_id IS NULL
       OR length(trim(p_expected_current_cache_position_id)) = 0
       OR p_proposed_cache_position_id IS NULL
       OR length(trim(p_proposed_cache_position_id)) = 0
       OR p_proposed_cache_position_id = p_expected_current_cache_position_id
       OR p_actor IS NULL OR length(trim(p_actor)) = 0
       OR p_readiness_receipt IS NULL
       OR jsonb_typeof(p_readiness_receipt) <> 'object'
       OR NOT (p_readiness_receipt ?& ARRAY[
            'request_id', 'client_id', 'account_id', 'instrument_id',
            'position_mode', 'outcome', 'health', 'provenance',
            'reported_position_id', 'position_side', 'quantity',
            'reported_entry_price',
            'request_generation', 'mode_source_generation',
            'mode_source_timestamp_ns', 'report_observed_at_ns',
            'completed_at_ns', 'received_at_ns', 'requested_at_ns',
            'deadline_ns', 'freshness_ns', 'evidence_snapshot_hash'
       ]) THEN
        RAISE EXCEPTION 'invalid reconciliation identity-repair apply request'
            USING ERRCODE = '22023';
    END IF;

    IF jsonb_typeof(p_readiness_receipt->'request_id') <> 'string'
       OR length(trim(p_readiness_receipt->>'request_id')) = 0
       OR jsonb_typeof(p_readiness_receipt->'client_id') <> 'string'
       OR length(trim(p_readiness_receipt->>'client_id')) = 0
       OR jsonb_typeof(p_readiness_receipt->'account_id') <> 'string'
       OR length(trim(p_readiness_receipt->>'account_id')) = 0
       OR jsonb_typeof(p_readiness_receipt->'instrument_id') <> 'string'
       OR length(trim(p_readiness_receipt->>'instrument_id')) = 0
       OR jsonb_typeof(p_readiness_receipt->'position_mode') <> 'string'
       OR jsonb_typeof(p_readiness_receipt->'outcome') <> 'string'
       OR jsonb_typeof(p_readiness_receipt->'health') <> 'string'
       OR jsonb_typeof(p_readiness_receipt->'reported_position_id') <> 'string'
       OR jsonb_typeof(p_readiness_receipt->'position_side') <> 'string'
       OR jsonb_typeof(p_readiness_receipt->'quantity') <> 'string'
       OR jsonb_typeof(p_readiness_receipt->'reported_entry_price') <> 'string'
       OR jsonb_typeof(p_readiness_receipt->'evidence_snapshot_hash') <> 'string'
       OR jsonb_typeof(p_readiness_receipt->'provenance') <> 'array'
       OR jsonb_array_length(p_readiness_receipt->'provenance') = 0
       OR EXISTS (
            SELECT 1
              FROM jsonb_array_elements(p_readiness_receipt->'provenance') AS provenance(value)
             WHERE jsonb_typeof(provenance.value) <> 'string'
                OR provenance.value #>> '{}' <> 'NATIVE'
       )
       OR jsonb_typeof(p_readiness_receipt->'request_generation') <> 'number'
       OR jsonb_typeof(p_readiness_receipt->'mode_source_generation') <> 'number'
       OR jsonb_typeof(p_readiness_receipt->'mode_source_timestamp_ns') <> 'number'
       OR jsonb_typeof(p_readiness_receipt->'report_observed_at_ns') <> 'number'
       OR jsonb_typeof(p_readiness_receipt->'completed_at_ns') <> 'number'
       OR jsonb_typeof(p_readiness_receipt->'received_at_ns') <> 'number'
       OR jsonb_typeof(p_readiness_receipt->'requested_at_ns') <> 'number'
       OR jsonb_typeof(p_readiness_receipt->'deadline_ns') <> 'number'
       OR jsonb_typeof(p_readiness_receipt->'freshness_ns') <> 'number'
       OR p_readiness_receipt->>'request_generation' !~ '^[1-9][0-9]*$'
       OR p_readiness_receipt->>'mode_source_generation' !~ '^[1-9][0-9]*$'
       OR p_readiness_receipt->>'mode_source_timestamp_ns' !~ '^[0-9]+$'
       OR p_readiness_receipt->>'report_observed_at_ns' !~ '^[0-9]+$'
       OR p_readiness_receipt->>'completed_at_ns' !~ '^[0-9]+$'
       OR p_readiness_receipt->>'received_at_ns' !~ '^[0-9]+$'
       OR p_readiness_receipt->>'requested_at_ns' !~ '^[0-9]+$'
       OR p_readiness_receipt->>'deadline_ns' !~ '^[0-9]+$'
       OR p_readiness_receipt->>'freshness_ns' !~ '^[1-9][0-9]*$'
       OR p_readiness_receipt->>'quantity' !~ '^[0-9]+(?:\.[0-9]+)?$'
       OR (p_readiness_receipt->>'quantity')::NUMERIC <= 0
       OR p_readiness_receipt->>'reported_entry_price' !~ '^[0-9]+(?:\.[0-9]+)?$'
       OR (p_readiness_receipt->>'reported_entry_price')::NUMERIC <= 0
       OR p_readiness_receipt->>'position_side' NOT IN ('LONG', 'SHORT') THEN
        RAISE EXCEPTION 'malformed reconciliation identity-repair readiness receipt'
            USING ERRCODE = '22023';
    END IF;

    now_ns := floor(extract(epoch FROM clock_timestamp()) * 1000000000::NUMERIC);
    IF (p_readiness_receipt->>'mode_source_timestamp_ns')::NUMERIC
            > (p_readiness_receipt->>'report_observed_at_ns')::NUMERIC
       OR (p_readiness_receipt->>'report_observed_at_ns')::NUMERIC
            > (p_readiness_receipt->>'completed_at_ns')::NUMERIC
       OR (p_readiness_receipt->>'requested_at_ns')::NUMERIC
            > (p_readiness_receipt->>'completed_at_ns')::NUMERIC
       OR (p_readiness_receipt->>'completed_at_ns')::NUMERIC
            > (p_readiness_receipt->>'received_at_ns')::NUMERIC
       OR (p_readiness_receipt->>'received_at_ns')::NUMERIC
            > (p_readiness_receipt->>'deadline_ns')::NUMERIC
       OR (p_readiness_receipt->>'received_at_ns')::NUMERIC
            - (p_readiness_receipt->>'completed_at_ns')::NUMERIC
            > (p_readiness_receipt->>'freshness_ns')::NUMERIC
       OR (p_readiness_receipt->>'received_at_ns')::NUMERIC
            - (p_readiness_receipt->>'mode_source_timestamp_ns')::NUMERIC
            > (p_readiness_receipt->>'freshness_ns')::NUMERIC
       OR (p_readiness_receipt->>'received_at_ns')::NUMERIC > now_ns THEN
        RAISE EXCEPTION 'stale or temporally invalid reconciliation identity-repair readiness receipt'
            USING ERRCODE = '22023';
    END IF;

    -- Read the immutable key without a lock, acquire the stable scope guard,
    -- then re-read and lock the candidate.  Every mutation path uses the same
    -- scope -> candidate -> command -> journal order.
    SELECT manager_strategy_id, venue, account_id, position_mode, cache_position_id
      INTO scope_manager_strategy_id, scope_venue, scope_account_id,
           scope_position_mode, scope_cache_position_id
      FROM reconciliation_identity_repairs
     WHERE id = p_repair_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate % not found', p_repair_id
            USING ERRCODE = 'P0002';
    END IF;

    PERFORM lock_reconciliation_identity_repair_scope(
        scope_manager_strategy_id, scope_venue, scope_account_id,
        scope_position_mode, scope_cache_position_id
    );

    SELECT * INTO candidate
      FROM reconciliation_identity_repairs
     WHERE id = p_repair_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate % not found', p_repair_id
            USING ERRCODE = 'P0002';
    END IF;

    IF candidate.manager_strategy_id IS DISTINCT FROM scope_manager_strategy_id
       OR candidate.venue IS DISTINCT FROM scope_venue
       OR candidate.account_id IS DISTINCT FROM scope_account_id
       OR candidate.position_mode IS DISTINCT FROM scope_position_mode
       OR candidate.cache_position_id IS DISTINCT FROM scope_cache_position_id THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate scope changed during lock acquisition'
            USING ERRCODE = '40001';
    END IF;

    IF NOT candidate.scope_complete
       OR candidate.lifecycle_state NOT IN (
            'queued_auto', 'needs_decision', 'pending_verification',
            'auto_repaired', 'operator_repaired', 'verification_failed'
       )
       OR candidate.candidate_version <> p_expected_candidate_version
       OR candidate.evidence_snapshot_hash <> p_expected_evidence_snapshot_hash
       OR candidate.candidate_fingerprint <> p_expected_candidate_fingerprint
       OR candidate.journal_identity_revision IS NULL
       OR candidate.journal_identity_revision <= 0
       OR candidate.journal_identity_revision
            IS DISTINCT FROM p_expected_journal_identity_revision
       OR candidate.journal_cache_position_id <> p_expected_current_cache_position_id
       OR candidate.cache_position_id <> p_proposed_cache_position_id
       OR candidate.reported_position_id <> p_proposed_cache_position_id
       OR candidate.manager_strategy_id IS NULL
       OR length(trim(candidate.manager_strategy_id)) = 0
       OR candidate.nt_strategy_id IS NULL
       OR length(trim(candidate.nt_strategy_id)) = 0
       OR candidate.account_id IS NULL
       OR length(trim(candidate.account_id)) = 0
       OR candidate.position_mode IS NULL
       OR candidate.position_mode NOT IN ('HEDGING', 'NETTING')
       OR candidate.readiness_client_id IS NULL
       OR length(trim(candidate.readiness_client_id)) = 0
       OR candidate.cache_instrument_id IS NULL
       OR length(trim(candidate.cache_instrument_id)) = 0
       OR candidate.cache_opening_client_order_id IS NULL
       OR length(trim(candidate.cache_opening_client_order_id)) = 0
       OR candidate.journal_trade_id IS NULL
       OR candidate.journal_opening_client_order_id
            IS DISTINCT FROM candidate.cache_opening_client_order_id
       OR candidate.journal_declared_position_mode IS DISTINCT FROM candidate.position_mode
       OR candidate.journal_position_mode_source IS DISTINCT FROM 'runner_config'
       OR candidate.cache_direction NOT IN ('LONG', 'SHORT')
       OR candidate.reported_position_side IS DISTINCT FROM candidate.cache_direction
       OR candidate.reported_quantity IS NULL
       OR candidate.reported_quantity <= 0
       OR candidate.reported_entry_price IS NULL
       OR candidate.reported_entry_price <= 0
       OR candidate.journal_direction NOT IN ('LONG', 'SHORT')
       OR candidate.journal_quantity IS NULL
       OR candidate.journal_quantity <= 0
       OR candidate.journal_entry_price IS NULL
       OR candidate.journal_entry_price <= 0
       OR p_readiness_receipt->>'evidence_snapshot_hash'
            IS DISTINCT FROM p_expected_evidence_snapshot_hash
       OR p_readiness_receipt->>'client_id'
            IS DISTINCT FROM candidate.readiness_client_id
       OR p_readiness_receipt->>'account_id' IS DISTINCT FROM candidate.account_id
       OR p_readiness_receipt->>'instrument_id' IS DISTINCT FROM candidate.cache_instrument_id
       OR p_readiness_receipt->>'position_mode' IS DISTINCT FROM candidate.position_mode
       OR p_readiness_receipt->>'reported_position_id'
            IS DISTINCT FROM p_proposed_cache_position_id
       OR p_readiness_receipt->>'outcome' IS DISTINCT FROM 'COMPLETE'
       OR p_readiness_receipt->>'health' IS DISTINCT FROM 'HEALTHY'
       OR p_readiness_receipt->>'position_side'
            IS DISTINCT FROM candidate.reported_position_side
       OR (p_readiness_receipt->>'quantity')::NUMERIC
            IS DISTINCT FROM candidate.reported_quantity
       OR (p_readiness_receipt->>'reported_entry_price')::NUMERIC
            IS DISTINCT FROM candidate.reported_entry_price THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate proof changed or is incomplete'
            USING ERRCODE = '40001';
    END IF;

    IF candidate.automated_decision = 'hard_block' THEN
        RAISE EXCEPTION 'hard-blocked reconciliation identity repair cannot be applied'
            USING ERRCODE = '55000';
    END IF;

    SELECT * INTO claimed_command
      FROM nui_commands
     WHERE id = p_command_id
       AND command = 'rebind_position_identity'
       AND identity_repair_id = p_repair_id
       AND identity_repair_version = p_expected_candidate_version
       AND strategy_id = candidate.manager_strategy_id
       AND lease_id = p_command_lease_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'matching claimed reconciliation identity-repair command not found'
            USING ERRCODE = '55000';
    END IF;
    IF claimed_command.payload IS NULL
       OR claimed_command.payload::jsonb->>'actor' IS DISTINCT FROM p_actor
       OR claimed_command.payload::jsonb->>'actor_principal' IS DISTINCT FROM session_user THEN
        RAISE EXCEPTION 'reconciliation identity-repair command actor mismatch'
            USING ERRCODE = '55000';
    END IF;

    -- Crash-after-commit/response-loss replay returns the immutable committed
    -- result.  It never executes the journal CAS a second time.
    IF candidate.lifecycle_state IN (
        'pending_verification', 'auto_repaired', 'operator_repaired',
        'verification_failed'
    ) THEN
        SELECT * INTO existing_commit
          FROM reconciliation_identity_repair_audit
         WHERE repair_id = p_repair_id
           AND event_type = 'identity_rebind_committed'
           AND candidate_version = p_expected_candidate_version
           AND command_id = p_command_id
           AND actor = p_actor
         ORDER BY id DESC
         LIMIT 1;
        IF claimed_command.status <> 'done'
           OR claimed_command.lifecycle_state <> 'completed'
           OR NOT FOUND
           OR candidate.repair_readiness_receipt IS DISTINCT FROM p_readiness_receipt
           OR existing_commit.command_id <> p_command_id
           OR existing_commit.detail->>'command_lease_id'
                IS DISTINCT FROM p_command_lease_id
           OR existing_commit.detail->'readiness_receipt'
                IS DISTINCT FROM p_readiness_receipt
           OR existing_commit.before_snapshot->>'cache_position_id'
                IS DISTINCT FROM p_expected_current_cache_position_id
           OR existing_commit.after_snapshot->>'cache_position_id'
                IS DISTINCT FROM p_proposed_cache_position_id
           OR (existing_commit.after_snapshot->>'identity_revision')::BIGINT
                <> p_expected_journal_identity_revision + 1 THEN
            RAISE EXCEPTION 'matching committed reconciliation identity-repair result not found'
                USING ERRCODE = '55000';
        END IF;
        RETURN existing_commit.after_snapshot || jsonb_build_object(
            'repair_id', p_repair_id,
            'previous_cache_position_id', p_expected_current_cache_position_id,
            'lifecycle_state', 'pending_verification'
        );
    END IF;

    IF candidate.lifecycle_state = 'queued_auto' THEN
        SELECT control.auto_enqueue_enabled INTO auto_enqueue_enabled
          FROM reconciliation_identity_repair_control AS control
         WHERE control.singleton = TRUE;
        IF candidate.automated_decision <> 'auto_repair'
           OR NOT COALESCE(auto_enqueue_enabled, FALSE)
           OR p_actor <> 'system' THEN
            RAISE EXCEPTION 'automatic reconciliation identity repair is disabled'
                USING ERRCODE = '55000';
        END IF;
    ELSIF candidate.lifecycle_state = 'needs_decision' THEN
        IF p_actor = 'system'
           OR candidate.automated_decision <> 'needs_decision'
           OR NOT ('operator_approved_soft_block' = ANY(candidate.decision_reason_codes)) THEN
            RAISE EXCEPTION 'operator reconciliation identity repair lacks soft-block approval'
                USING ERRCODE = '55000';
        END IF;
    ELSE
        RAISE EXCEPTION 'reconciliation identity-repair candidate is not actionable'
            USING ERRCODE = '55000';
    END IF;

    SELECT * INTO journal
      FROM live_trades
     WHERE id = candidate.journal_trade_id
     FOR UPDATE;
    IF NOT FOUND
       OR journal.status <> 'open'
       OR journal.identity_revision <> p_expected_journal_identity_revision
       OR journal.nt_position_id <> p_expected_current_cache_position_id
       OR journal.strategy_id <> candidate.manager_strategy_id
       OR journal.venue <> candidate.venue
       OR journal.account_id <> candidate.account_id
       OR journal.declared_position_mode <> candidate.position_mode
       OR journal.position_mode_source IS DISTINCT FROM 'runner_config'
       OR journal.position_mode_source <> candidate.journal_position_mode_source
       OR journal.nt_strategy_id <> candidate.nt_strategy_id
       OR journal.instrument_id <> candidate.cache_instrument_id
       OR journal.opening_order_id <> candidate.cache_opening_client_order_id
       OR journal.venue_order_id IS DISTINCT FROM candidate.journal_opening_venue_order_id
       OR upper(NULLIF(journal.direction, ''))
            IS DISTINCT FROM candidate.journal_direction
       OR journal.qty::NUMERIC IS DISTINCT FROM candidate.journal_quantity
       OR journal.entry_price::NUMERIC IS DISTINCT FROM candidate.journal_entry_price THEN
        RAISE EXCEPTION 'reconciliation identity-repair journal scope changed'
            USING ERRCODE = '40001';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM reconciliation_identity_repairs AS sibling
         WHERE sibling.journal_trade_id = candidate.journal_trade_id
           AND sibling.id <> candidate.id
           AND sibling.lifecycle_state NOT IN (
                'auto_repaired', 'operator_repaired', 'verification_failed',
                'superseded', 'resolved_without_rebind', 'rejected_hard_blocker'
           )
    ) THEN
        RAISE EXCEPTION 'conflicting active reconciliation identity-repair candidate blocks apply'
            USING ERRCODE = '55000';
    END IF;

    -- The scope/candidate/command/journal locks above can block. Re-sample the
    -- wall clock only after all four are held so neither evidence freshness nor
    -- the command lease can be grandfathered by a pre-wait timestamp. Exact
    -- durable replay returned before this point and intentionally ignores age.
    now_ns := floor(extract(epoch FROM clock_timestamp()) * 1000000000::NUMERIC);
    repair_now_epoch := extract(epoch FROM clock_timestamp());
    receipt_expired := (
        now_ns - (p_readiness_receipt->>'received_at_ns')::NUMERIC
        > (p_readiness_receipt->>'freshness_ns')::NUMERIC
    );
    IF receipt_expired THEN
        RAISE EXCEPTION 'stale reconciliation identity-repair readiness receipt'
            USING ERRCODE = '22023';
    END IF;
    IF claimed_command.status <> 'processing'
       OR claimed_command.lifecycle_state <> 'claimed'
       OR claimed_command.lease_expires_ts IS NULL
       OR claimed_command.lease_expires_ts <= repair_now_epoch THEN
        RAISE EXCEPTION 'matching claimed reconciliation identity-repair command lease expired'
            USING ERRCODE = '55000';
    END IF;

    before_snapshot := jsonb_build_object(
        'journal_trade_id', journal.id,
        'cache_position_id', journal.nt_position_id,
        'identity_revision', journal.identity_revision,
        'candidate_version', candidate.candidate_version,
        'evidence_snapshot_hash', candidate.evidence_snapshot_hash
    );

    UPDATE reconciliation_identity_repairs
       SET lifecycle_state = 'repairing',
           repair_actor = p_actor,
           repair_command_id = p_command_id,
           repair_command_lease_id = p_command_lease_id,
           repair_readiness_receipt = p_readiness_receipt,
           repair_started_at = now()
     WHERE id = p_repair_id
       AND candidate_version = p_expected_candidate_version
       AND lifecycle_state = candidate.lifecycle_state;
    GET DIAGNOSTICS affected_rows = ROW_COUNT;
    IF affected_rows <> 1 THEN
        RAISE EXCEPTION 'reconciliation identity-repair candidate claim lost'
            USING ERRCODE = '40001';
    END IF;

    INSERT INTO reconciliation_identity_repair_audit (
        repair_id, event_type, actor, candidate_version,
        from_lifecycle_state, to_lifecycle_state, command_id,
        detail, evidence_snapshot_hash
    ) VALUES (
        p_repair_id, 'repair_claimed', p_actor,
        p_expected_candidate_version, candidate.lifecycle_state,
        'repairing', p_command_id,
        jsonb_build_object('command_lease_id', p_command_lease_id),
        p_expected_evidence_snapshot_hash
    );

    UPDATE live_trades
       SET nt_position_id = p_proposed_cache_position_id
     WHERE id = candidate.journal_trade_id
       AND status = 'open'
       AND identity_revision = p_expected_journal_identity_revision
       AND nt_position_id = p_expected_current_cache_position_id
       AND strategy_id = candidate.manager_strategy_id
       AND venue = candidate.venue
       AND account_id = candidate.account_id
       AND declared_position_mode = candidate.position_mode
       AND position_mode_source = 'runner_config'
       AND position_mode_source = candidate.journal_position_mode_source
       AND nt_strategy_id = candidate.nt_strategy_id
       AND instrument_id = candidate.cache_instrument_id
       AND opening_order_id = candidate.cache_opening_client_order_id
       AND venue_order_id IS NOT DISTINCT FROM candidate.journal_opening_venue_order_id
       AND upper(NULLIF(direction, '')) = candidate.journal_direction
       AND qty::NUMERIC = candidate.journal_quantity
       AND entry_price::NUMERIC = candidate.journal_entry_price
    RETURNING * INTO updated_journal;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'reconciliation identity-repair journal compare-and-swap lost'
            USING ERRCODE = '40001';
    END IF;

    after_snapshot := jsonb_build_object(
        'journal_trade_id', updated_journal.id,
        'cache_position_id', updated_journal.nt_position_id,
        'identity_revision', updated_journal.identity_revision,
        'candidate_version', candidate.candidate_version,
        'evidence_snapshot_hash', candidate.evidence_snapshot_hash
    );

    UPDATE reconciliation_identity_repairs
       SET lifecycle_state = 'pending_verification',
           repair_committed_at = now(),
           repair_before_snapshot = before_snapshot,
           repair_after_snapshot = after_snapshot
     WHERE id = p_repair_id
       AND candidate_version = p_expected_candidate_version
       AND lifecycle_state = 'repairing';
    GET DIAGNOSTICS affected_rows = ROW_COUNT;
    IF affected_rows <> 1 THEN
        RAISE EXCEPTION 'reconciliation identity-repair pending-verification transition lost'
            USING ERRCODE = '40001';
    END IF;

    INSERT INTO reconciliation_identity_repair_audit (
        repair_id, event_type, actor, candidate_version,
        from_lifecycle_state, to_lifecycle_state, command_id,
        detail, before_snapshot, after_snapshot, evidence_snapshot_hash
    ) VALUES (
        p_repair_id, 'identity_rebind_committed', p_actor,
        p_expected_candidate_version, 'repairing',
        'pending_verification', p_command_id,
        jsonb_build_object(
            'command_lease_id', p_command_lease_id,
            'readiness_receipt', p_readiness_receipt
        ),
        before_snapshot, after_snapshot, p_expected_evidence_snapshot_hash
    );

    UPDATE nui_commands
       SET status = 'done',
           lifecycle_state = 'completed',
           completed_at = repair_now_epoch,
           lease_expires_ts = NULL,
           error_detail = NULL
     WHERE id = p_command_id
       AND status = 'processing'
       AND lifecycle_state = 'claimed'
       AND lease_id = p_command_lease_id
       AND lease_expires_ts > repair_now_epoch;
    GET DIAGNOSTICS affected_rows = ROW_COUNT;
    IF affected_rows <> 1 THEN
        RAISE EXCEPTION 'reconciliation identity-repair command completion lost'
            USING ERRCODE = '40001';
    END IF;

    RETURN jsonb_build_object(
        'repair_id', p_repair_id,
        'journal_trade_id', updated_journal.id,
        'previous_cache_position_id', p_expected_current_cache_position_id,
        'cache_position_id', updated_journal.nt_position_id,
        'identity_revision', updated_journal.identity_revision,
        'candidate_version', candidate.candidate_version,
        'evidence_snapshot_hash', candidate.evidence_snapshot_hash,
        'lifecycle_state', 'pending_verification'
    );
END;
$$;

REVOKE ALL ON FUNCTION apply_reconciliation_identity_repair(
    BIGINT, BIGINT, TEXT, TEXT, BIGINT, TEXT, TEXT, TEXT, BIGINT, TEXT, JSONB
) FROM PUBLIC;
ALTER FUNCTION apply_reconciliation_identity_repair(
    BIGINT, BIGINT, TEXT, TEXT, BIGINT, TEXT, TEXT, TEXT, BIGINT, TEXT, JSONB
) OWNER TO identity_repair_owner;
GRANT EXECUTE ON FUNCTION apply_reconciliation_identity_repair(
    BIGINT, BIGINT, TEXT, TEXT, BIGINT, TEXT, TEXT, TEXT, BIGINT, TEXT, JSONB
) TO identity_repair_executor;

-- Transfer every repair-owned object away from the bootstrap/admin identity.
-- Broad default grants from migration 23 are then removed explicitly.  No
-- shared application role can forge candidates, control state, or audit rows.
ALTER TABLE reconciliation_identity_repairs OWNER TO identity_repair_owner;
ALTER TABLE reconciliation_identity_repair_scope_guards OWNER TO identity_repair_owner;
ALTER TABLE reconciliation_identity_repair_observations OWNER TO identity_repair_owner;
ALTER TABLE reconciliation_identity_repair_audit OWNER TO identity_repair_owner;
ALTER TABLE reconciliation_identity_repair_control OWNER TO identity_repair_owner;
ALTER SEQUENCE reconciliation_identity_repairs_id_seq OWNER TO identity_repair_owner;
ALTER SEQUENCE reconciliation_identity_repair_observations_id_seq OWNER TO identity_repair_owner;
ALTER SEQUENCE reconciliation_identity_repair_audit_id_seq OWNER TO identity_repair_owner;

ALTER FUNCTION lock_reconciliation_identity_repair_scope(TEXT, TEXT, TEXT, TEXT, TEXT)
    OWNER TO identity_repair_owner;
ALTER FUNCTION lock_reconciliation_identity_repair_candidate_scope()
    OWNER TO identity_repair_owner;
ALTER FUNCTION enforce_reconciliation_identity_repair_initial_state()
    OWNER TO identity_repair_owner;
ALTER FUNCTION reconciliation_identity_repair_allowed_transition(TEXT, TEXT)
    OWNER TO identity_repair_owner;
ALTER FUNCTION enforce_reconciliation_identity_repair_transition()
    OWNER TO identity_repair_owner;
ALTER FUNCTION enforce_reconciliation_identity_repair_monotonic()
    OWNER TO identity_repair_owner;
ALTER FUNCTION enforce_reconciliation_identity_repair_immutable_fields()
    OWNER TO identity_repair_owner;
ALTER FUNCTION enforce_reconciliation_identity_repair_initial_receipt()
    OWNER TO identity_repair_owner;
ALTER FUNCTION enforce_reconciliation_identity_repair_predecessor()
    OWNER TO identity_repair_owner;
ALTER FUNCTION enforce_reconciliation_identity_repair_terminal_immutability()
    OWNER TO identity_repair_owner;
ALTER FUNCTION reconciliation_identity_repair_reject_mutation()
    OWNER TO identity_repair_owner;
ALTER FUNCTION append_reconciliation_identity_repair_lifecycle_audit()
    OWNER TO identity_repair_owner;

GRANT SELECT ON live_trades, nui_commands TO identity_repair_owner;
GRANT UPDATE (nt_position_id) ON live_trades TO identity_repair_owner;
GRANT INSERT ON nui_commands TO identity_repair_owner;
GRANT USAGE, SELECT ON SEQUENCE nui_commands_id_seq TO identity_repair_owner;
GRANT UPDATE (
    status, lifecycle_state, acked_at, completed_at, lease_expires_ts,
    lease_id, retry_count, error_detail, payload
) ON nui_commands TO identity_repair_owner;

REVOKE ALL ON TABLE reconciliation_identity_repairs FROM PUBLIC, strategy_user;
REVOKE ALL ON TABLE reconciliation_identity_repair_scope_guards FROM PUBLIC, strategy_user;
REVOKE ALL ON TABLE reconciliation_identity_repair_observations FROM PUBLIC, strategy_user;
REVOKE ALL ON TABLE reconciliation_identity_repair_audit FROM PUBLIC, strategy_user;
REVOKE ALL ON TABLE reconciliation_identity_repair_control FROM PUBLIC, strategy_user;
REVOKE ALL ON SEQUENCE reconciliation_identity_repairs_id_seq FROM PUBLIC, strategy_user;
REVOKE ALL ON SEQUENCE reconciliation_identity_repair_observations_id_seq FROM PUBLIC, strategy_user;
REVOKE ALL ON SEQUENCE reconciliation_identity_repair_audit_id_seq FROM PUBLIC, strategy_user;
REVOKE UPDATE, DELETE ON reconciliation_identity_repair_observations FROM strategy_user;
REVOKE UPDATE, DELETE ON reconciliation_identity_repair_audit FROM strategy_user;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'trading_ops_writer') THEN
        REVOKE ALL ON TABLE reconciliation_identity_repairs,
            reconciliation_identity_repair_scope_guards,
            reconciliation_identity_repair_observations,
            reconciliation_identity_repair_audit,
            reconciliation_identity_repair_control FROM trading_ops_writer;
        REVOKE ALL ON SEQUENCE reconciliation_identity_repairs_id_seq,
            reconciliation_identity_repair_observations_id_seq,
            reconciliation_identity_repair_audit_id_seq FROM trading_ops_writer;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nt_trading_ops') THEN
        REVOKE ALL ON TABLE reconciliation_identity_repairs,
            reconciliation_identity_repair_scope_guards,
            reconciliation_identity_repair_observations,
            reconciliation_identity_repair_audit,
            reconciliation_identity_repair_control FROM nt_trading_ops;
        REVOKE ALL ON SEQUENCE reconciliation_identity_repairs_id_seq,
            reconciliation_identity_repair_observations_id_seq,
            reconciliation_identity_repair_audit_id_seq FROM nt_trading_ops;
        REVOKE UPDATE, DELETE ON reconciliation_identity_repair_observations,
            reconciliation_identity_repair_audit FROM nt_trading_ops;
    END IF;
END;
$$;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('58_reconciliation_identity_repair.sql', '313237d148d892f52c88eedfb7743a4c') ON CONFLICT DO NOTHING;
