"""012 — append-only account journal, reconciliation, and reset-preview evidence."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "012_accounting_journal"
down_revision = "011_accounting_observation"
branch_labels = None
depends_on = None


def _amount(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Numeric(38, 18), nullable=nullable)


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute("""
DO $preflight$
DECLARE
    unexpected_memberships text;
BEGIN
    SELECT pg_catalog.string_agg(
               granted.rolname || '->' || member_role.rolname,
               ', ' ORDER BY granted.rolname, member_role.rolname
           )
      INTO unexpected_memberships
      FROM pg_catalog.pg_auth_members AS membership
      JOIN pg_catalog.pg_roles AS granted ON granted.oid = membership.roleid
      JOIN pg_catalog.pg_roles AS member_role ON member_role.oid = membership.member
     WHERE granted.rolname IN (
               'accounting_owner', 'accounting_ingest', 'accounting_reader',
               'accounting_coordinator', 'accounting_manager'
           )
       AND NOT (
           (granted.rolname = 'accounting_ingest'
            AND member_role.rolname = 'accounting_coordinator')
           OR (granted.rolname = 'accounting_reader'
               AND member_role.rolname IN ('accounting_coordinator', 'accounting_manager'))
       );
    IF unexpected_memberships IS NOT NULL THEN
        RAISE EXCEPTION
            'refusing migration 012: unexpected accounting role membership: %',
            unexpected_memberships
            USING ERRCODE = '55000';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_roles
         WHERE rolname = 'accounting_reset_intent'
    ) THEN
        RAISE EXCEPTION
            'refusing migration 012: accounting_reset_intent role pre-exists'
            USING ERRCODE = '55000';
    END IF;
END
$preflight$;
CREATE ROLE accounting_reset_intent NOLOGIN NOINHERIT NOSUPERUSER
    NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
""")

    op.create_table(
        "accounting_journal_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_event_id", sa.BigInteger()),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        _amount("amount", nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("posting_batch_hash", sa.Text(), nullable=False),
        sa.Column("compensates_event_id", postgresql.UUID(as_uuid=True)),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_accounting_journal_event_epoch_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_event_id"], ["public.venue_account_events.id"],
            name="fk_accounting_journal_source_event", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["compensates_event_id"], ["public.accounting_journal_events.id"],
            name="fk_accounting_journal_compensation", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("source_event_id", name="uq_accounting_journal_source_event"),
        sa.UniqueConstraint("compensates_event_id",
                            name="uq_accounting_journal_one_compensation"),
        sa.UniqueConstraint("pool_id", "idempotency_key",
                            name="uq_accounting_journal_idempotency"),
        sa.UniqueConstraint(
            "id", "pool_id", "epoch_id", "currency", "asset",
            name="uq_accounting_journal_event_domain",
        ),
        sa.CheckConstraint("length(trim(currency)) > 0", name="ck_accounting_journal_currency"),
        sa.CheckConstraint("length(trim(asset)) > 0", name="ck_accounting_journal_asset"),
        sa.CheckConstraint("length(trim(idempotency_key)) > 0",
                           name="ck_accounting_journal_idempotency_key"),
        sa.CheckConstraint(
            "amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
            name="ck_accounting_journal_amount_finite",
        ),
        sa.CheckConstraint(
            "event_type IN ('OPENING_ALLOCATION','CAPITAL_TRANSFER',"
            "'TRADE_REALIZED_PNL','COMMISSION','FUNDING','DEPOSIT','WITHDRAWAL',"
            "'POOL_TRANSFER','ROUNDING','UNATTRIBUTED','CORRECTION')",
            name="ck_accounting_journal_event_type",
        ),
        sa.CheckConstraint(
            "(event_type = 'CORRECTION') = (compensates_event_id IS NOT NULL)",
            name="ck_accounting_journal_compensation_shape",
        ),
        schema="public",
    )

    op.create_table(
        "accounting_postings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("journal_event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        sa.Column("account_scope", sa.Text(), nullable=False),
        sa.Column("account_key", sa.Text(), nullable=False),
        sa.Column("component", sa.Text(), nullable=False),
        _amount("amount", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.ForeignKeyConstraint(
            ["journal_event_id", "pool_id", "epoch_id", "currency", "asset"],
            ["public.accounting_journal_events.id", "public.accounting_journal_events.pool_id",
             "public.accounting_journal_events.epoch_id", "public.accounting_journal_events.currency",
             "public.accounting_journal_events.asset"],
            name="fk_accounting_postings_event_domain", ondelete="RESTRICT",
        ),
        sa.CheckConstraint("account_scope IN ('POOL','HOUSE','STRATEGY')",
                           name="ck_accounting_posting_scope"),
        sa.CheckConstraint("length(trim(account_key)) > 0",
                           name="ck_accounting_posting_account_key"),
        sa.CheckConstraint(
            "amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
            name="ck_accounting_posting_amount_finite",
        ),
        sa.CheckConstraint(
            "component IN ('OPENING_ALLOCATION','CAPITAL_TRANSFER',"
            "'TRADE_REALIZED_PNL','COMMISSION','FUNDING','DEPOSIT','WITHDRAWAL',"
            "'POOL_TRANSFER','ROUNDING','UNATTRIBUTED','CORRECTION')",
            name="ck_accounting_posting_component",
        ),
        sa.CheckConstraint(
            "account_scope <> 'STRATEGY' OR amount = trunc(amount, 3)",
            name="ck_accounting_strategy_posting_quantized",
        ),
        sa.CheckConstraint(
            "(component = 'ROUNDING') = "
            "(account_scope = 'HOUSE' AND account_key = 'HOUSE/ROUNDING')",
            name="ck_accounting_rounding_account",
        ),
        schema="public",
    )
    op.create_index(
        "ix_accounting_postings_journal_event_id",
        "accounting_postings", ["journal_event_id"], schema="public",
    )

    op.create_table(
        "account_reconciliation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True)),
        sa.Column("operation_kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        sa.Column("source_snapshot_id", sa.BigInteger()),
        _amount("expected_amount"),
        _amount("observed_amount"),
        _amount("difference"),
        sa.Column("source_fresh_at", sa.DateTime(timezone=True)),
        sa.Column("evidence_watermark", sa.Text()),
        sa.Column("entry_authorization_enabled", sa.Boolean(), nullable=False,
                  server_default=sa.text("false")),
        sa.Column("lifecycle_state", sa.Text()),
        sa.Column("preview_payload_hash", sa.Text()),
        sa.Column("preview_source_hash", sa.Text()),
        sa.Column("operator_identity", sa.Text()),
        sa.Column("preview_token_hash", sa.Text()),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.ForeignKeyConstraint(["pool_id"], ["public.accounting_pools.id"],
                                name="fk_account_reconciliation_pool", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_account_reconciliation_epoch_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_snapshot_id", "pool_id"],
            ["public.venue_account_snapshots.id", "public.venue_account_snapshots.pool_id"],
            name="fk_account_reconciliation_snapshot_pool", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "id", "pool_id", "epoch_id", "currency", "asset",
            name="uq_account_reconciliation_domain",
        ),
        sa.UniqueConstraint("preview_token_hash",
                            name="uq_account_reconciliation_preview_token_hash"),
        sa.CheckConstraint("operation_kind IN ('RECONCILIATION','RESET_PREVIEW')",
                           name="ck_account_reconciliation_operation"),
        sa.CheckConstraint(
            "status IN ('RECONSTRUCTING','HEALTHY','STALE','BROKEN','BLOCKED_EXTERNAL')",
            name="ck_account_reconciliation_status",
        ),
        sa.CheckConstraint(
            "entry_authorization_enabled = FALSE OR "
            "(operation_kind = 'RECONCILIATION' AND status = 'HEALTHY')",
            name="ck_account_reconciliation_entry_authorization",
        ),
        sa.CheckConstraint(
            "expected_amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric) "
            "AND observed_amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric) "
            "AND difference NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
            name="ck_account_reconciliation_amounts_finite",
        ),
        # Reset previews are deliberately short-lived authorization evidence.
        sa.CheckConstraint(
            "operation_kind <> 'RESET_PREVIEW' OR "
            "(pg_catalog.isfinite(expires_at) AND expires_at > created_at "
            "AND expires_at <= created_at + interval '15 minutes')",
            name="ck_account_reconciliation_preview_expiry",
        ),
        sa.CheckConstraint(
            "(operation_kind = 'RESET_PREVIEW' AND epoch_id IS NULL "
            "AND source_snapshot_id IS NULL "
            "AND expected_amount IS NULL AND observed_amount IS NULL AND difference IS NULL "
            "AND source_fresh_at IS NULL AND evidence_watermark IS NULL "
            "AND entry_authorization_enabled = FALSE "
            "AND lifecycle_state IN ('PREVIEWED','EXECUTING','FAILED','SUCCEEDED') "
            "AND preview_payload_hash IS NOT NULL AND length(trim(preview_payload_hash)) > 0 "
            "AND preview_source_hash IS NOT NULL AND length(trim(preview_source_hash)) > 0 "
            "AND operator_identity IS NOT NULL AND length(trim(operator_identity)) > 0 "
            "AND preview_token_hash IS NOT NULL AND length(trim(preview_token_hash)) > 0 "
            "AND expires_at IS NOT NULL "
            "AND ((lifecycle_state = 'PREVIEWED' AND consumed_at IS NULL) "
            "OR (lifecycle_state IN ('EXECUTING','FAILED','SUCCEEDED') "
            "AND consumed_at IS NOT NULL))) OR "
            "(operation_kind = 'RECONCILIATION' AND epoch_id IS NOT NULL "
            "AND source_snapshot_id IS NOT NULL "
            "AND expected_amount IS NOT NULL AND observed_amount IS NOT NULL "
            "AND difference = observed_amount - expected_amount "
            "AND source_fresh_at IS NOT NULL AND evidence_watermark IS NOT NULL "
            "AND lifecycle_state IS NULL AND preview_payload_hash IS NULL "
            "AND preview_source_hash IS NULL AND operator_identity IS NULL "
            "AND preview_token_hash IS NULL AND expires_at IS NULL AND consumed_at IS NULL)",
            name="ck_account_reconciliation_operation_shape",
        ),
        schema="public",
    )

    op.create_table(
        "accounting_daily_baselines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("risk_date", sa.Date(), nullable=False),
        sa.Column("risk_timezone", sa.Text(), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        _amount("amount", nullable=False),
        sa.Column("reconciliation_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_accounting_daily_baseline_epoch_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reconciliation_run_id", "pool_id", "epoch_id", "currency", "asset"],
            ["public.account_reconciliation_runs.id", "public.account_reconciliation_runs.pool_id",
             "public.account_reconciliation_runs.epoch_id", "public.account_reconciliation_runs.currency",
             "public.account_reconciliation_runs.asset"],
            name="fk_accounting_daily_baseline_reconciliation", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "epoch_id", "risk_date", "currency", "asset",
            name="uq_accounting_daily_baseline_domain",
        ),
        sa.CheckConstraint("length(trim(risk_timezone)) > 0",
                           name="ck_accounting_daily_baseline_timezone"),
        sa.CheckConstraint(
            "amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
            name="ck_accounting_daily_baseline_amount_finite",
        ),
        schema="public",
    )

    op.execute("""
CREATE OR REPLACE FUNCTION public.reject_accounting_evidence_mutation()
RETURNS trigger LANGUAGE plpgsql
AS $function$
BEGIN
    RAISE EXCEPTION 'accounting evidence is append-only; post a compensating event'
        USING ERRCODE = '55000';
END
$function$;
ALTER FUNCTION public.reject_accounting_evidence_mutation() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.reject_accounting_evidence_mutation() FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.validate_accounting_journal_event()
RETURNS trigger LANGUAGE plpgsql
AS $function$
DECLARE
    source_row public.venue_account_events%ROWTYPE;
    original_row public.accounting_journal_events%ROWTYPE;
BEGIN
    IF NEW.source_event_id IS NOT NULL THEN
        SELECT * INTO source_row
          FROM public.venue_account_events
         WHERE id = NEW.source_event_id;
        IF NOT FOUND
           OR source_row.pool_id IS DISTINCT FROM NEW.pool_id
           OR source_row.epoch_id IS DISTINCT FROM NEW.epoch_id
           OR source_row.asset IS DISTINCT FROM NEW.asset
           OR source_row.amount IS DISTINCT FROM NEW.amount THEN
            RAISE EXCEPTION 'journal source event does not match its pool, epoch, asset, or exact amount'
                USING ERRCODE = '23514';
        END IF;
        IF NEW.event_type IN ('DEPOSIT','WITHDRAWAL','POOL_TRANSFER')
           AND source_row.event_type IS DISTINCT FROM NEW.event_type THEN
            RAISE EXCEPTION 'cash movement type does not match immutable venue event'
                USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.event_type IN ('DEPOSIT','WITHDRAWAL','POOL_TRANSFER') THEN
        RAISE EXCEPTION 'cash movements require immutable venue_account_events evidence'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.compensates_event_id IS NOT NULL THEN
        SELECT * INTO original_row
          FROM public.accounting_journal_events
         WHERE id = NEW.compensates_event_id;
        IF NOT FOUND
           OR original_row.pool_id IS DISTINCT FROM NEW.pool_id
           OR original_row.epoch_id IS DISTINCT FROM NEW.epoch_id
           OR original_row.currency IS DISTINCT FROM NEW.currency
           OR original_row.asset IS DISTINCT FROM NEW.asset
           OR NEW.amount IS DISTINCT FROM -original_row.amount THEN
            RAISE EXCEPTION 'correction must exactly reverse its compensated event in the same domain'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_accounting_journal_event() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_accounting_journal_event() FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.check_accounting_event_conservation()
RETURNS trigger LANGUAGE plpgsql
AS $function$
DECLARE
    target_event uuid;
    compensated_event uuid;
    expected_amount NUMERIC(38, 18);
    posted_amount NUMERIC(38, 18);
    posting_count BIGINT;
BEGIN
    IF TG_TABLE_NAME = 'accounting_journal_events' THEN
        target_event := COALESCE(NEW.id, OLD.id);
    ELSE
        target_event := COALESCE(NEW.journal_event_id, OLD.journal_event_id);
    END IF;
    SELECT event.amount, event.compensates_event_id,
           count(posting.id), COALESCE(sum(posting.amount), 0)
      INTO expected_amount, compensated_event, posting_count, posted_amount
      FROM public.accounting_journal_events AS event
      LEFT JOIN public.accounting_postings AS posting
        ON posting.journal_event_id = event.id
     WHERE event.id = target_event
     GROUP BY event.amount, event.compensates_event_id;
    IF FOUND AND (posting_count = 0 OR posted_amount IS DISTINCT FROM expected_amount) THEN
        RAISE EXCEPTION 'accounting event postings do not conserve the event amount'
            USING ERRCODE = '23514';
    END IF;
    IF compensated_event IS NOT NULL AND EXISTS (
        SELECT 1
          FROM (
              (
                  SELECT posting.pool_id, posting.epoch_id, posting.currency,
                         posting.asset, posting.account_scope, posting.account_key,
                         posting.component, posting.amount
                    FROM public.accounting_postings AS posting
                   WHERE posting.journal_event_id = target_event
                  EXCEPT ALL
                  SELECT posting.pool_id, posting.epoch_id, posting.currency,
                         posting.asset, posting.account_scope, posting.account_key,
                         posting.component, -posting.amount
                    FROM public.accounting_postings AS posting
                   WHERE posting.journal_event_id = compensated_event
              )
              UNION ALL
              (
                  SELECT posting.pool_id, posting.epoch_id, posting.currency,
                         posting.asset, posting.account_scope, posting.account_key,
                         posting.component, -posting.amount
                    FROM public.accounting_postings AS posting
                   WHERE posting.journal_event_id = compensated_event
                  EXCEPT ALL
                  SELECT posting.pool_id, posting.epoch_id, posting.currency,
                         posting.asset, posting.account_scope, posting.account_key,
                         posting.component, posting.amount
                    FROM public.accounting_postings AS posting
                   WHERE posting.journal_event_id = target_event
              )
          ) AS mismatch
    ) THEN
        RAISE EXCEPTION
            'correction postings must be the exact inverse coordinates and amounts of the compensated event'
            USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END
$function$;
ALTER FUNCTION public.check_accounting_event_conservation() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.check_accounting_event_conservation() FROM PUBLIC;

CREATE TRIGGER trg_accounting_journal_events_append_only
BEFORE UPDATE OR DELETE ON public.accounting_journal_events
FOR EACH ROW EXECUTE FUNCTION public.reject_accounting_evidence_mutation();
CREATE TRIGGER trg_accounting_postings_append_only
BEFORE UPDATE OR DELETE ON public.accounting_postings
FOR EACH ROW EXECUTE FUNCTION public.reject_accounting_evidence_mutation();
CREATE TRIGGER trg_accounting_daily_baselines_append_only
BEFORE UPDATE OR DELETE ON public.accounting_daily_baselines
FOR EACH ROW EXECUTE FUNCTION public.reject_accounting_evidence_mutation();
CREATE TRIGGER trg_validate_accounting_journal_event
BEFORE INSERT ON public.accounting_journal_events
FOR EACH ROW EXECUTE FUNCTION public.validate_accounting_journal_event();
CREATE CONSTRAINT TRIGGER trg_accounting_event_conservation
AFTER INSERT OR UPDATE ON public.accounting_journal_events
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION public.check_accounting_event_conservation();
CREATE CONSTRAINT TRIGGER trg_accounting_posting_conservation
AFTER INSERT OR UPDATE OR DELETE ON public.accounting_postings
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION public.check_accounting_event_conservation();

CREATE OR REPLACE FUNCTION public.protect_account_reconciliation_run()
RETURNS trigger LANGUAGE plpgsql
AS $function$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'account reconciliation evidence is append-only'
            USING ERRCODE = '55000';
    END IF;
    IF OLD.operation_kind <> 'RESET_PREVIEW' THEN
        RAISE EXCEPTION 'account reconciliation evidence is append-only'
            USING ERRCODE = '55000';
    END IF;
    IF OLD.lifecycle_state = 'PREVIEWED'
       AND NEW.lifecycle_state = 'EXECUTING'
       AND OLD.consumed_at IS NULL
       AND NEW.consumed_at IS NOT NULL
       AND NEW.consumed_at <= OLD.expires_at
       AND (to_jsonb(NEW) - 'lifecycle_state' - 'consumed_at')
           IS NOT DISTINCT FROM
           (to_jsonb(OLD) - 'lifecycle_state' - 'consumed_at') THEN
        RETURN NEW;
    END IF;
    IF OLD.lifecycle_state = 'EXECUTING'
       AND NEW.lifecycle_state IN ('FAILED','SUCCEEDED')
       AND (to_jsonb(NEW) - 'lifecycle_state')
           IS NOT DISTINCT FROM (to_jsonb(OLD) - 'lifecycle_state') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION
        'reset preview fields are immutable and lifecycle transitions are single-use'
        USING ERRCODE = '55000';
END
$function$;
ALTER FUNCTION public.protect_account_reconciliation_run() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_account_reconciliation_run() FROM PUBLIC;
CREATE TRIGGER trg_protect_account_reconciliation_run
BEFORE UPDATE OR DELETE ON public.account_reconciliation_runs
FOR EACH ROW EXECUTE FUNCTION public.protect_account_reconciliation_run();

CREATE OR REPLACE FUNCTION public.validate_account_reconciliation_run()
RETURNS trigger LANGUAGE plpgsql
AS $function$
DECLARE
    epoch_state text;
    pool_kind text;
    pool_asset text;
    snapshot_pool uuid;
    snapshot_epoch uuid;
    snapshot_asset text;
    snapshot_freshness text;
    snapshot_fetched_at timestamptz;
    authoritative_observed NUMERIC(38, 18);
BEGIN
    IF NEW.operation_kind = 'RECONCILIATION' THEN
        SELECT epoch.state, pool.pool_kind, pool.asset
          INTO epoch_state, pool_kind, pool_asset
          FROM public.accounting_epochs AS epoch
          JOIN public.accounting_pools AS pool ON pool.id = epoch.pool_id
         WHERE epoch.id = NEW.epoch_id AND epoch.pool_id = NEW.pool_id
           FOR UPDATE OF epoch;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'reconciliation snapshot evidence has no matching epoch and pool'
                USING ERRCODE = '23503';
        END IF;
        SELECT snapshot.pool_id, snapshot.epoch_id, snapshot.asset,
               snapshot.freshness_state, snapshot.fetched_at,
               CASE pool_kind
                   WHEN 'FUTURES' THEN snapshot.wallet_balance
                   WHEN 'SPOT' THEN
                       CASE WHEN snapshot.spot_free IS NULL OR snapshot.spot_locked IS NULL
                            THEN NULL
                            ELSE snapshot.spot_free + snapshot.spot_locked END
               END
          INTO snapshot_pool, snapshot_epoch, snapshot_asset,
               snapshot_freshness, snapshot_fetched_at, authoritative_observed
          FROM public.venue_account_snapshots AS snapshot
         WHERE snapshot.id = NEW.source_snapshot_id;
        IF NOT FOUND
           OR snapshot_pool IS DISTINCT FROM NEW.pool_id
           OR snapshot_epoch IS DISTINCT FROM NEW.epoch_id
           OR snapshot_asset IS DISTINCT FROM NEW.asset
           OR NEW.currency IS DISTINCT FROM pool_asset
           OR (pool_kind = 'FUTURES' AND snapshot_asset IS DISTINCT FROM pool_asset)
           OR snapshot_fetched_at IS DISTINCT FROM NEW.source_fresh_at
           OR authoritative_observed IS NULL
           OR NEW.observed_amount IS DISTINCT FROM authoritative_observed THEN
            RAISE EXCEPTION
                'reconciliation snapshot evidence must exactly match pool, epoch, asset, source_fresh_at, and observed amount'
                USING ERRCODE = '23514';
        END IF;
        IF snapshot_freshness IS DISTINCT FROM 'FRESH'
           AND (NEW.status = 'HEALTHY' OR NEW.entry_authorization_enabled) THEN
            RAISE EXCEPTION
                'non-FRESH snapshot evidence cannot be HEALTHY or entry-authorizing'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    IF NEW.operation_kind = 'RECONCILIATION'
       AND NEW.entry_authorization_enabled THEN
        IF NEW.status <> 'HEALTHY'
           OR NEW.difference IS NULL
           OR abs(NEW.difference) >= 0.001
           OR epoch_state IS DISTINCT FROM 'ACTIVE' THEN
            RAISE EXCEPTION
                'entry authorization requires a HEALTHY exact reconciliation below 0.001 in an ACTIVE epoch'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_account_reconciliation_run() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_account_reconciliation_run() FROM PUBLIC;
CREATE TRIGGER trg_validate_account_reconciliation_run
BEFORE INSERT ON public.account_reconciliation_runs
FOR EACH ROW EXECUTE FUNCTION public.validate_account_reconciliation_run();

CREATE OR REPLACE FUNCTION public.protect_accounting_metadata()
RETURNS trigger LANGUAGE plpgsql
AS $function$
DECLARE
    guarded BOOLEAN;
BEGIN
    guarded := CASE WHEN TG_OP = 'DELETE'
        THEN OLD.strategy_id = '__system__' AND OLD.key LIKE 'accounting.%'
        ELSE NEW.strategy_id = '__system__' AND NEW.key LIKE 'accounting.%' END;
    IF guarded AND current_user <> 'accounting_owner' THEN
        RAISE EXCEPTION 'accounting metadata is function-managed'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'UPDATE'
       AND OLD.strategy_id = '__system__' AND OLD.key LIKE 'accounting.%'
       AND (NEW.strategy_id <> '__system__' OR NEW.key NOT LIKE 'accounting.%')
       AND current_user <> 'accounting_owner' THEN
        RAISE EXCEPTION 'accounting metadata is function-managed'
            USING ERRCODE = '55000';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END
$function$;
ALTER FUNCTION public.protect_accounting_metadata() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_accounting_metadata() FROM PUBLIC;
CREATE TRIGGER trg_protect_accounting_metadata
BEFORE INSERT OR UPDATE OR DELETE ON public.metadata
FOR EACH ROW EXECUTE FUNCTION public.protect_accounting_metadata();
""")

    for table in (
        "accounting_journal_events", "accounting_postings",
        "account_reconciliation_runs", "accounting_daily_baselines",
    ):
        op.execute(f"ALTER TABLE public.{table} OWNER TO accounting_owner")
        op.execute(
            f"REVOKE ALL ON TABLE public.{table} "
            "FROM PUBLIC, strategy_user, marketdata_reader, accounting_manager, "
            "accounting_coordinator, accounting_ingest, accounting_reader"
        )

    op.execute("""
DO $scrub_table_acls$
DECLARE
    object_name text;
    grantee_sql text;
BEGIN
    FOREACH object_name IN ARRAY ARRAY[
        'accounting_journal_events', 'accounting_postings',
        'account_reconciliation_runs', 'accounting_daily_baselines'
    ] LOOP
        FOR grantee_sql IN
            SELECT DISTINCT CASE WHEN acl.grantee = 0 THEN 'PUBLIC'
                                 ELSE pg_catalog.format('%I', role.rolname) END
              FROM pg_catalog.pg_class AS relation
              CROSS JOIN LATERAL pg_catalog.aclexplode(COALESCE(
                  relation.relacl,
                  pg_catalog.acldefault('r', relation.relowner)
              )) AS acl
              LEFT JOIN pg_catalog.pg_roles AS role ON role.oid = acl.grantee
             WHERE relation.oid = pg_catalog.to_regclass('public.' || object_name)
               AND acl.grantee <> relation.relowner
        LOOP
            EXECUTE pg_catalog.format(
                'REVOKE ALL PRIVILEGES ON TABLE public.%I FROM ', object_name
            ) || grantee_sql;
        END LOOP;
    END LOOP;
END
$scrub_table_acls$;
""")

    # The no-login owner needs only the existing metadata rights used by the
    # fixed-path SECURITY DEFINER setter below.
    op.execute("GRANT SELECT, INSERT, UPDATE ON TABLE public.metadata TO accounting_owner")

    op.execute("""
CREATE OR REPLACE FUNCTION public.ensure_approved_spot_accounting_epoch(
    p_pool_id uuid
) RETURNS TABLE(id uuid, cutoff_at timestamptz, state text)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    approved_epoch public.accounting_epochs%ROWTYPE;
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM public.accounting_pools AS pool
         WHERE pool.id = p_pool_id
           AND pool.venue = 'BINANCE'
           AND pool.pool_kind = 'SPOT'
           AND pool.asset = 'USDT'
           AND pg_catalog.upper(pool.account_mode) = 'CASH'
    ) THEN
        RAISE EXCEPTION 'approved Binance Spot USDT pool is required'
            USING ERRCODE = '55000';
    END IF;

    INSERT INTO public.accounting_epochs AS epoch
        (pool_id, state, is_reconstructed, reconstruction_method, cutoff_at,
         actor, reason)
    VALUES
        (p_pool_id, 'RECONSTRUCTING', TRUE, 'VENUE_TRADE_REPLAY',
         '2026-10-22 19:11:53+00'::timestamptz,
         'accounting-coordinator',
         'approved Spot current-era reconstruction')
    ON CONFLICT (pool_id) WHERE epoch.state <> 'CLOSED' DO NOTHING
    RETURNING epoch.* INTO approved_epoch;

    IF NOT FOUND THEN
        SELECT epoch.*
          INTO approved_epoch
          FROM public.accounting_epochs AS epoch
         WHERE epoch.pool_id = p_pool_id
           AND epoch.state <> 'CLOSED';
    END IF;

    IF approved_epoch.id IS NULL
       OR approved_epoch.state <> 'RECONSTRUCTING'
       OR approved_epoch.is_reconstructed IS DISTINCT FROM TRUE
       OR approved_epoch.reconstruction_method <> 'VENUE_TRADE_REPLAY'
       OR approved_epoch.cutoff_at <>
          '2026-10-22 19:11:53+00'::timestamptz
       OR approved_epoch.actor <> 'accounting-coordinator'
       OR approved_epoch.reason <>
          'approved Spot current-era reconstruction'
       OR approved_epoch.baseline_wallet IS NOT NULL
       OR approved_epoch.baseline_snapshot_id IS NOT NULL
       OR approved_epoch.baseline_source_hash IS NOT NULL
       OR approved_epoch.tie_out_evidence IS NOT NULL
       OR approved_epoch.activated_at IS NOT NULL THEN
        RAISE EXCEPTION
            'active accounting epoch does not match approved Spot reconstruction'
            USING ERRCODE = '55000';
    END IF;

    RETURN QUERY
    SELECT approved_epoch.id, approved_epoch.cutoff_at, approved_epoch.state;
END
$function$;
ALTER FUNCTION public.ensure_approved_spot_accounting_epoch(uuid)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.ensure_approved_spot_accounting_epoch(uuid)
    FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.append_accounting_journal_event(
    p_epoch_id uuid,
    p_source_event_id bigint,
    p_event_type text,
    p_currency text,
    p_asset text,
    p_amount numeric,
    p_idempotency_key text,
    p_compensates_event_id uuid,
    p_event_time timestamptz,
    p_postings jsonb
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    target_pool uuid;
    pool_currency text;
    existing public.accounting_journal_events%ROWTYPE;
    event_id uuid;
    posting jsonb;
    posting_sum numeric;
    posting_hash text;
    effective_event_time timestamptz;
BEGIN
    SELECT epoch.pool_id, pool.asset
      INTO target_pool, pool_currency
      FROM public.accounting_epochs AS epoch
      JOIN public.accounting_pools AS pool ON pool.id = epoch.pool_id
     WHERE epoch.id = p_epoch_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'accounting epoch does not exist' USING ERRCODE = '23503';
    END IF;
    IF p_currency IS DISTINCT FROM pool_currency OR length(trim(p_asset)) = 0 THEN
        RAISE EXCEPTION 'journal event is outside its pool/currency/asset domain'
            USING ERRCODE = '23514';
    END IF;
    IF p_amount IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric) THEN
        RAISE EXCEPTION 'journal event amount must be finite' USING ERRCODE = '22003';
    END IF;
    IF jsonb_typeof(p_postings) <> 'array' OR jsonb_array_length(p_postings) = 0 THEN
        RAISE EXCEPTION 'journal event requires at least one posting' USING ERRCODE = '23514';
    END IF;

    posting_hash := encode(digest(convert_to(p_postings::text, 'UTF8'), 'sha256'), 'hex');
    effective_event_time := p_event_time;
    IF p_source_event_id IS NOT NULL THEN
        SELECT event_time INTO effective_event_time
          FROM public.venue_account_events WHERE id = p_source_event_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'journal source event does not exist'
                USING ERRCODE = '23503';
        END IF;
        IF p_event_time IS DISTINCT FROM effective_event_time THEN
            RAISE EXCEPTION 'journal event_time conflicts with immutable venue event_time'
                USING ERRCODE = '23505';
        END IF;
    ELSIF effective_event_time IS NULL THEN
        RAISE EXCEPTION 'journal event_time is required' USING ERRCODE = '23502';
    END IF;

    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
        'accounting-journal-v1:' || target_pool::text || ':' ||
        CASE WHEN p_source_event_id IS NOT NULL
             THEN 'source:' || p_source_event_id::text
             ELSE 'key:' || p_idempotency_key END,
        0
    ));
    SELECT * INTO existing
      FROM public.accounting_journal_events
     WHERE (p_source_event_id IS NOT NULL AND source_event_id = p_source_event_id)
        OR (pool_id = target_pool AND idempotency_key = p_idempotency_key)
     ORDER BY id
     LIMIT 1;
    IF FOUND THEN
        IF existing.pool_id IS DISTINCT FROM target_pool
           OR existing.epoch_id IS DISTINCT FROM p_epoch_id
           OR existing.source_event_id IS DISTINCT FROM p_source_event_id
           OR existing.event_type IS DISTINCT FROM p_event_type
           OR existing.currency IS DISTINCT FROM p_currency
           OR existing.asset IS DISTINCT FROM p_asset
           OR existing.amount IS DISTINCT FROM p_amount
           OR existing.idempotency_key IS DISTINCT FROM p_idempotency_key
           OR existing.compensates_event_id IS DISTINCT FROM p_compensates_event_id
           OR existing.event_time IS DISTINCT FROM effective_event_time
           OR existing.posting_batch_hash IS DISTINCT FROM posting_hash THEN
            RAISE EXCEPTION 'idempotent journal replay conflicts with immutable event'
                USING ERRCODE = '23505';
        END IF;
        RETURN existing.id;
    END IF;

    SELECT sum((item->>'amount')::numeric)
      INTO posting_sum FROM jsonb_array_elements(p_postings) AS item;
    IF posting_sum IS DISTINCT FROM p_amount THEN
        RAISE EXCEPTION 'accounting event postings do not conserve the event amount'
            USING ERRCODE = '23514';
    END IF;
    FOR posting IN SELECT value FROM jsonb_array_elements(p_postings) LOOP
        IF (posting->>'amount')::numeric IN (
            'NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric
        ) THEN
            RAISE EXCEPTION 'accounting posting amount must be finite'
                USING ERRCODE = '22003';
        END IF;
        IF posting->>'currency' IS DISTINCT FROM p_currency
           OR posting->>'asset' IS DISTINCT FROM p_asset THEN
            RAISE EXCEPTION 'posting domain differs from journal event domain'
                USING ERRCODE = '23514';
        END IF;
        IF posting->>'account_scope' = 'STRATEGY'
           AND trunc((posting->>'amount')::numeric, 3) IS DISTINCT FROM
               (posting->>'amount')::numeric THEN
            RAISE EXCEPTION 'strategy posting must be quantized to 0.001 exactly; post residual to HOUSE/ROUNDING'
                USING ERRCODE = '23514';
        END IF;
        IF (posting->>'component' = 'ROUNDING') IS DISTINCT FROM
           (posting->>'account_scope' = 'HOUSE' AND posting->>'account_key' = 'HOUSE/ROUNDING') THEN
            RAISE EXCEPTION 'rounding residual must be posted only to HOUSE/ROUNDING'
                USING ERRCODE = '23514';
        END IF;
    END LOOP;

    INSERT INTO public.accounting_journal_events
        (pool_id, epoch_id, source_event_id, event_type, currency, asset, amount,
         idempotency_key, posting_batch_hash, compensates_event_id, event_time)
    VALUES
        (target_pool, p_epoch_id, p_source_event_id, p_event_type, p_currency,
         p_asset, p_amount, p_idempotency_key, posting_hash,
         p_compensates_event_id, effective_event_time)
    RETURNING id INTO event_id;

    INSERT INTO public.accounting_postings
        (journal_event_id, pool_id, epoch_id, currency, asset,
         account_scope, account_key, component, amount)
    SELECT event_id, target_pool, p_epoch_id, p_currency, p_asset,
           item->>'account_scope', item->>'account_key', item->>'component',
           (item->>'amount')::numeric
      FROM jsonb_array_elements(p_postings) AS item;
    RETURN event_id;
END
$function$;
ALTER FUNCTION public.append_accounting_journal_event(
    uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.append_accounting_journal_event(
    uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb
) FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.append_accounting_journal_event(
    uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb
) TO accounting_ingest;

CREATE OR REPLACE FUNCTION public.record_account_reconciliation_run(
    p_epoch_id uuid, p_currency text, p_asset text, p_source_snapshot_id bigint,
    p_expected numeric, p_observed numeric, p_source_fresh_at timestamptz,
    p_evidence_watermark text, p_status text, p_entry_authorization_enabled boolean
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    target_pool uuid;
    pool_currency text;
    pool_kind text;
    snapshot_freshness text;
    snapshot_fetched_at timestamptz;
    authoritative_observed NUMERIC(38, 18);
    run_id uuid;
BEGIN
    SELECT epoch.pool_id, pool.asset, pool.pool_kind
      INTO target_pool, pool_currency, pool_kind
      FROM public.accounting_epochs AS epoch
      JOIN public.accounting_pools AS pool ON pool.id = epoch.pool_id
     WHERE epoch.id = p_epoch_id;
    IF NOT FOUND OR p_currency IS DISTINCT FROM pool_currency THEN
        RAISE EXCEPTION 'reconciliation is outside its pool domain' USING ERRCODE = '23514';
    END IF;
    IF p_expected IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_observed IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric) THEN
        RAISE EXCEPTION 'reconciliation amounts must be finite' USING ERRCODE = '22003';
    END IF;
    IF p_source_snapshot_id IS NULL THEN
        RAISE EXCEPTION 'reconciliation snapshot evidence is required'
            USING ERRCODE = '23514';
    END IF;
    SELECT snapshot.freshness_state, snapshot.fetched_at,
           CASE pool_kind
               WHEN 'FUTURES' THEN snapshot.wallet_balance
               WHEN 'SPOT' THEN
                   CASE WHEN snapshot.spot_free IS NULL OR snapshot.spot_locked IS NULL
                        THEN NULL
                        ELSE snapshot.spot_free + snapshot.spot_locked END
           END
      INTO snapshot_freshness, snapshot_fetched_at, authoritative_observed
      FROM public.venue_account_snapshots AS snapshot
     WHERE snapshot.id = p_source_snapshot_id
       AND snapshot.pool_id = target_pool
       AND snapshot.epoch_id = p_epoch_id
       AND snapshot.asset = p_asset
       AND (pool_kind = 'SPOT' OR snapshot.asset = pool_currency);
    IF NOT FOUND
       OR snapshot_fetched_at IS DISTINCT FROM p_source_fresh_at
       OR authoritative_observed IS NULL
       OR p_observed IS DISTINCT FROM authoritative_observed THEN
        RAISE EXCEPTION
            'reconciliation snapshot evidence must exactly match pool, epoch, asset, source_fresh_at, and observed amount'
            USING ERRCODE = '23514';
    END IF;
    IF authoritative_observed IN (
        'NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric
    ) THEN
        RAISE EXCEPTION 'reconciliation amounts must be finite' USING ERRCODE = '22003';
    END IF;
    IF snapshot_freshness IS DISTINCT FROM 'FRESH'
       AND (p_status = 'HEALTHY' OR p_entry_authorization_enabled) THEN
        RAISE EXCEPTION
            'non-FRESH snapshot evidence cannot be HEALTHY or entry-authorizing'
            USING ERRCODE = '23514';
    END IF;
    INSERT INTO public.account_reconciliation_runs
        (pool_id, epoch_id, operation_kind, status, currency, asset,
         source_snapshot_id, expected_amount, observed_amount, difference,
         source_fresh_at, evidence_watermark, entry_authorization_enabled)
    VALUES
        (target_pool, p_epoch_id, 'RECONCILIATION', p_status, p_currency, p_asset,
         p_source_snapshot_id, p_expected, authoritative_observed,
         authoritative_observed - p_expected,
         p_source_fresh_at, p_evidence_watermark, p_entry_authorization_enabled)
    RETURNING id INTO run_id;
    RETURN run_id;
END
$function$;
ALTER FUNCTION public.record_account_reconciliation_run(
    uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_account_reconciliation_run(
    uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean
) FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.record_account_reconciliation_run(
    uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean
) TO accounting_ingest;

CREATE OR REPLACE FUNCTION public.create_accounting_reset_preview(
    p_pool_id uuid, p_payload_hash text, p_source_hash text,
    p_operator_identity text, p_token_hash text, p_expires_at timestamptz
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    pool_currency text;
    preview_id uuid;
BEGIN
    SELECT asset INTO pool_currency FROM public.accounting_pools WHERE id = p_pool_id;
    IF NOT FOUND
       OR p_expires_at IS NULL
       OR NOT pg_catalog.isfinite(p_expires_at)
       OR p_expires_at <= clock_timestamp()
       OR p_expires_at > clock_timestamp() + interval '15 minutes' THEN
        RAISE EXCEPTION
            'reset preview expiry must be finite, future, and no more than 15 minutes'
            USING ERRCODE = '23514';
    END IF;
    INSERT INTO public.account_reconciliation_runs
        (pool_id, operation_kind, status, currency, asset,
         lifecycle_state, preview_payload_hash, preview_source_hash,
         operator_identity, preview_token_hash, expires_at)
    VALUES
        (p_pool_id, 'RESET_PREVIEW', 'RECONSTRUCTING', pool_currency, pool_currency,
         'PREVIEWED', p_payload_hash, p_source_hash, p_operator_identity,
         p_token_hash, p_expires_at)
    RETURNING id INTO preview_id;
    RETURN preview_id;
END
$function$;
ALTER FUNCTION public.create_accounting_reset_preview(uuid,text,text,text,text,timestamptz)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.create_accounting_reset_preview(uuid,text,text,text,text,timestamptz)
    FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.create_accounting_reset_preview(uuid,text,text,text,text,timestamptz)
    TO accounting_reset_intent;

CREATE OR REPLACE FUNCTION public.consume_accounting_reset_preview(
    p_preview_id uuid, p_payload_hash text, p_source_hash text,
    p_operator_identity text, p_token_hash text
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    UPDATE public.account_reconciliation_runs
       SET lifecycle_state = 'EXECUTING', consumed_at = clock_timestamp()
     WHERE id = p_preview_id
       AND operation_kind = 'RESET_PREVIEW'
       AND lifecycle_state = 'PREVIEWED'
       AND preview_payload_hash = p_payload_hash
       AND preview_source_hash = p_source_hash
       AND operator_identity = p_operator_identity
       AND preview_token_hash = p_token_hash
       AND consumed_at IS NULL
       AND expires_at > clock_timestamp();
    RETURN FOUND;
END
$function$;
ALTER FUNCTION public.consume_accounting_reset_preview(uuid,text,text,text,text)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.consume_accounting_reset_preview(uuid,text,text,text,text)
    FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.consume_accounting_reset_preview(uuid,text,text,text,text)
    TO accounting_ingest;

CREATE OR REPLACE FUNCTION public.finish_accounting_reset_preview(
    p_preview_id uuid, p_operator_identity text, p_token_hash text,
    p_result_state text
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF p_result_state NOT IN ('FAILED','SUCCEEDED') THEN
        RAISE EXCEPTION 'reset preview result state must be FAILED or SUCCEEDED'
            USING ERRCODE = '22023';
    END IF;
    UPDATE public.account_reconciliation_runs
       SET lifecycle_state = p_result_state
     WHERE id = p_preview_id
       AND operation_kind = 'RESET_PREVIEW'
       AND lifecycle_state = 'EXECUTING'
       AND operator_identity = p_operator_identity
       AND preview_token_hash = p_token_hash;
    RETURN FOUND;
END
$function$;
ALTER FUNCTION public.finish_accounting_reset_preview(uuid,text,text,text)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.finish_accounting_reset_preview(uuid,text,text,text)
    FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.finish_accounting_reset_preview(uuid,text,text,text)
    TO accounting_ingest;

CREATE OR REPLACE FUNCTION public.record_accounting_daily_baseline(
    p_epoch_id uuid, p_risk_date date, p_risk_timezone text,
    p_currency text, p_asset text, p_amount numeric, p_reconciliation_run_id uuid
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    target_pool uuid;
    baseline public.accounting_daily_baselines%ROWTYPE;
BEGIN
    SELECT pool_id INTO target_pool FROM public.accounting_epochs WHERE id = p_epoch_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'accounting epoch does not exist' USING ERRCODE = '23503';
    END IF;
    IF p_amount IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric) THEN
        RAISE EXCEPTION 'daily baseline amount must be finite' USING ERRCODE = '22003';
    END IF;
    INSERT INTO public.accounting_daily_baselines
        (pool_id, epoch_id, risk_date, risk_timezone, currency, asset,
         amount, reconciliation_run_id)
    VALUES
        (target_pool, p_epoch_id, p_risk_date, p_risk_timezone, p_currency,
         p_asset, p_amount, p_reconciliation_run_id)
    ON CONFLICT (epoch_id, risk_date, currency, asset) DO NOTHING
    RETURNING * INTO baseline;
    IF NOT FOUND THEN
        SELECT * INTO baseline FROM public.accounting_daily_baselines
         WHERE epoch_id = p_epoch_id AND risk_date = p_risk_date
           AND currency = p_currency AND asset = p_asset;
        IF baseline.risk_timezone IS DISTINCT FROM p_risk_timezone
           OR baseline.amount IS DISTINCT FROM p_amount
           OR baseline.reconciliation_run_id IS DISTINCT FROM p_reconciliation_run_id THEN
            RAISE EXCEPTION 'daily baseline replay conflicts with immutable evidence'
                USING ERRCODE = '23505';
        END IF;
    END IF;
    RETURN baseline.id;
END
$function$;
ALTER FUNCTION public.record_accounting_daily_baseline(uuid,date,text,text,text,numeric,uuid)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_accounting_daily_baseline(uuid,date,text,text,text,numeric,uuid)
    FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.record_accounting_daily_baseline(uuid,date,text,text,text,numeric,uuid)
    TO accounting_ingest;

CREATE OR REPLACE FUNCTION public.set_accounting_metadata(
    p_key text, p_value text, p_updated_at timestamptz
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF p_key NOT LIKE 'accounting.%' OR length(trim(p_key)) <= length('accounting.') THEN
        RAISE EXCEPTION 'only accounting.* metadata keys are accepted' USING ERRCODE = '22023';
    END IF;
    INSERT INTO public.metadata (strategy_id, key, value, updated_at)
    VALUES ('__system__', p_key, p_value, p_updated_at)
    ON CONFLICT (strategy_id, key) DO UPDATE
       SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at;
END
$function$;
ALTER FUNCTION public.set_accounting_metadata(text,text,timestamptz)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.set_accounting_metadata(text,text,timestamptz)
    FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.set_accounting_metadata(text,text,timestamptz)
    TO accounting_ingest;

DO $scrub_function_acls$
DECLARE
    function_oid oid;
    function_identity text;
    grantee_sql text;
BEGIN
    FOR function_oid, function_identity IN
        SELECT proc.oid,
               pg_catalog.format('%I.%I(%s)', namespace.nspname, proc.proname,
                                 pg_catalog.pg_get_function_identity_arguments(proc.oid))
          FROM pg_catalog.pg_proc AS proc
          JOIN pg_catalog.pg_namespace AS namespace ON namespace.oid = proc.pronamespace
         WHERE namespace.nspname = 'public'
           AND proc.proname = ANY (ARRAY[
               'reject_accounting_evidence_mutation',
               'validate_accounting_journal_event',
               'check_accounting_event_conservation',
               'protect_account_reconciliation_run',
               'validate_account_reconciliation_run',
               'protect_accounting_metadata',
               'ensure_approved_spot_accounting_epoch',
               'append_accounting_journal_event',
               'record_account_reconciliation_run',
               'create_accounting_reset_preview',
               'consume_accounting_reset_preview',
               'finish_accounting_reset_preview',
               'record_accounting_daily_baseline',
               'set_accounting_metadata'
           ])
    LOOP
        FOR grantee_sql IN
            SELECT DISTINCT CASE WHEN acl.grantee = 0 THEN 'PUBLIC'
                                 ELSE pg_catalog.format('%I', role.rolname) END
              FROM pg_catalog.pg_proc AS proc
              CROSS JOIN LATERAL pg_catalog.aclexplode(COALESCE(
                  proc.proacl,
                  pg_catalog.acldefault('f', proc.proowner)
              )) AS acl
              LEFT JOIN pg_catalog.pg_roles AS role ON role.oid = acl.grantee
             WHERE proc.oid = function_oid
               AND acl.grantee <> proc.proowner
        LOOP
            EXECUTE 'REVOKE ALL PRIVILEGES ON FUNCTION ' || function_identity ||
                    ' FROM ' || grantee_sql;
        END LOOP;
    END LOOP;
END
$scrub_function_acls$;

GRANT EXECUTE ON FUNCTION public.append_accounting_journal_event(
    uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb
) TO accounting_ingest;
GRANT EXECUTE ON FUNCTION public.ensure_approved_spot_accounting_epoch(uuid)
    TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.record_account_reconciliation_run(
    uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean
) TO accounting_ingest;
GRANT EXECUTE ON FUNCTION public.create_accounting_reset_preview(
    uuid,text,text,text,text,timestamptz
) TO accounting_reset_intent;
GRANT EXECUTE ON FUNCTION public.consume_accounting_reset_preview(
    uuid,text,text,text,text
) TO accounting_ingest;
GRANT EXECUTE ON FUNCTION public.finish_accounting_reset_preview(
    uuid,text,text,text
) TO accounting_ingest;
GRANT EXECUTE ON FUNCTION public.record_accounting_daily_baseline(
    uuid,date,text,text,text,numeric,uuid
) TO accounting_ingest;
GRANT EXECUTE ON FUNCTION public.set_accounting_metadata(text,text,timestamptz)
    TO accounting_ingest;
""")

    op.execute("GRANT SELECT ON TABLE public.accounting_journal_events, public.accounting_postings, public.account_reconciliation_runs, public.accounting_daily_baselines TO accounting_coordinator")
    op.execute("GRANT accounting_reset_intent TO accounting_manager")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute("""
DO $evidence_guard$
BEGIN
    IF EXISTS (SELECT 1 FROM public.accounting_journal_events LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.accounting_postings LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.account_reconciliation_runs LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.accounting_daily_baselines LIMIT 1)
       OR EXISTS (
            SELECT 1 FROM public.metadata
             WHERE strategy_id = '__system__' AND key LIKE 'accounting.%' LIMIT 1
       ) THEN
        RAISE EXCEPTION
            'refusing downgrade 012: accounting journal evidence exists; preserve the schema and use forward operational rollback'
            USING ERRCODE = '55000';
    END IF;
END
$evidence_guard$;
""")
    op.execute("DROP TRIGGER trg_protect_accounting_metadata ON public.metadata")
    op.execute("DROP FUNCTION public.ensure_approved_spot_accounting_epoch(uuid)")
    op.execute("DROP FUNCTION public.append_accounting_journal_event(uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb)")
    op.execute("DROP FUNCTION public.record_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)")
    op.execute("DROP FUNCTION public.create_accounting_reset_preview(uuid,text,text,text,text,timestamptz)")
    op.execute("DROP FUNCTION public.consume_accounting_reset_preview(uuid,text,text,text,text)")
    op.execute("DROP FUNCTION public.finish_accounting_reset_preview(uuid,text,text,text)")
    op.execute("DROP FUNCTION public.record_accounting_daily_baseline(uuid,date,text,text,text,numeric,uuid)")
    op.execute("DROP FUNCTION public.set_accounting_metadata(text,text,timestamptz)")
    op.drop_table("accounting_daily_baselines", schema="public")
    op.drop_table("account_reconciliation_runs", schema="public")
    op.drop_table("accounting_postings", schema="public")
    op.drop_table("accounting_journal_events", schema="public")
    op.execute("DROP FUNCTION public.protect_accounting_metadata()")
    op.execute("DROP FUNCTION public.validate_account_reconciliation_run()")
    op.execute("DROP FUNCTION public.protect_account_reconciliation_run()")
    op.execute("DROP FUNCTION public.check_accounting_event_conservation()")
    op.execute("DROP FUNCTION public.validate_accounting_journal_event()")
    op.execute("DROP FUNCTION public.reject_accounting_evidence_mutation()")
    op.execute("REVOKE SELECT, INSERT, UPDATE ON TABLE public.metadata FROM accounting_owner")
    op.execute("REVOKE accounting_reset_intent FROM accounting_manager")
    op.execute("DROP ROLE accounting_reset_intent")
