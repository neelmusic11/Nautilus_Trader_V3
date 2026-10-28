"""014 — extend existing strategy accounting and ownership contracts.

Numbering-only deviation: the approved Phase-3 plan originally named this work
``013_extend_strategy_accounting``.  Revision 013 was subsequently consumed by
the forward-only ``013_accounting_transfer_event_type.py`` hotfix.  That hotfix
is immutable, so this migration advances from it as revision 014 without
changing the approved Task-3.1 scope.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "014_extend_strategy_accounting"
down_revision = "013_accounting_transfer_type"
branch_labels = None
depends_on = None


def _amount(name: str, *, nullable: bool = True, default: str | None = None) -> sa.Column:
    return sa.Column(
        name,
        sa.Numeric(38, 18),
        nullable=nullable,
        server_default=sa.text(default) if default is not None else None,
    )


def _add_order_event_columns() -> None:
    columns = (
        sa.Column("request_id", sa.Text()),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True)),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True)),
        sa.Column("position_side", sa.Text()),
        _amount("desired_capital"),
        _amount("desired_quantity"),
        _amount("desired_notional"),
        _amount("requested_leverage"),
        sa.Column("margin_mode", sa.Text()),
        _amount("price_evidence"),
        sa.Column("price_evidence_source", sa.Text()),
        sa.Column("price_evidence_at", sa.DateTime(timezone=True)),
        sa.Column("intent_config_hash", sa.Text()),
        sa.Column("venue_trade_id", sa.Text()),
        sa.Column("venue_fill_id", sa.Text()),
        sa.Column("venue_event_id", sa.Text()),
        sa.Column("position_id", sa.Text()),
        sa.Column("venue_position_id", sa.Text()),
        sa.Column("commission_asset", sa.Text()),
        sa.Column("commission_currency", sa.Text()),
        _amount("commission_amount"),
        _amount("fee_price"),
        sa.Column("fee_price_source", sa.Text()),
        sa.Column("fee_price_at", sa.DateTime(timezone=True)),
    )
    for column in columns:
        op.add_column("order_events", column, schema="public")

    op.create_foreign_key(
        "fk_order_events_strategy_accounting_pool",
        "order_events", "accounting_pools", ["pool_id"], ["id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_order_events_strategy_accounting_epoch_pool",
        "order_events", "accounting_epochs", ["epoch_id", "pool_id"], ["id", "pool_id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_order_events_strategy_position_side",
        "order_events",
        "position_side IS NULL OR position_side IN ('LONG','SHORT','BOTH')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_order_events_entry_intent_evidence",
        "order_events",
        "event_type <> 'ENTRY_INTENT' OR ("
        "request_id IS NOT NULL AND length(trim(request_id)) > 0 "
        "AND pool_id IS NOT NULL AND epoch_id IS NOT NULL "
        "AND side IS NOT NULL AND side IN ('BUY','SELL') "
        "AND position_side IS NOT NULL AND position_side IN ('LONG','SHORT','BOTH') "
        "AND desired_capital IS NOT NULL AND desired_capital >= 0 "
        "AND desired_quantity IS NOT NULL AND desired_quantity > 0 "
        "AND desired_notional IS NOT NULL AND desired_notional >= 0 "
        "AND ((requested_leverage IS NULL AND margin_mode IS NULL) OR "
        "(requested_leverage IS NOT NULL AND requested_leverage > 0 "
        "AND margin_mode IS NOT NULL AND length(trim(margin_mode)) > 0)) "
        "AND intent_config_hash IS NOT NULL AND length(trim(intent_config_hash)) > 0)",
        schema="public",
    )
    op.create_index(
        "uq_order_events_entry_intent_request",
        "order_events", ["pool_id", "strategy_id", "request_id"], unique=True,
        postgresql_where=sa.text("event_type = 'ENTRY_INTENT'"), schema="public",
    )
    op.create_index(
        "uq_order_events_entry_intent_client",
        "order_events", ["pool_id", "strategy_id", "client_order_id"], unique=True,
        postgresql_where=sa.text("event_type = 'ENTRY_INTENT'"), schema="public",
    )
    op.create_index(
        "uq_order_events_venue_trade_replay",
        "order_events", ["pool_id", "instrument_id", "venue_trade_id"], unique=True,
        postgresql_where=sa.text("venue_trade_id IS NOT NULL"), schema="public",
    )
    op.create_index(
        "uq_order_events_venue_fill_replay",
        "order_events", ["pool_id", "instrument_id", "venue_fill_id"], unique=True,
        postgresql_where=sa.text("venue_fill_id IS NOT NULL"), schema="public",
    )
    op.create_index(
        "uq_order_events_venue_event_replay",
        "order_events", ["pool_id", "instrument_id", "venue_event_id"], unique=True,
        postgresql_where=sa.text("venue_event_id IS NOT NULL"), schema="public",
    )
    op.create_check_constraint(
        "ck_order_events_venue_trade_identity",
        "order_events",
        "venue_trade_id IS NULL OR (pool_id IS NOT NULL "
        "AND venue_order_id IS NOT NULL AND length(trim(venue_order_id)) > 0)",
        schema="public",
    )
    op.create_check_constraint(
        "ck_order_events_venue_fill_identity",
        "order_events",
        "venue_fill_id IS NULL OR (pool_id IS NOT NULL "
        "AND venue_order_id IS NOT NULL AND length(trim(venue_order_id)) > 0)",
        schema="public",
    )
    op.create_check_constraint(
        "ck_order_events_venue_event_identity",
        "order_events",
        "venue_event_id IS NULL OR (pool_id IS NOT NULL "
        "AND venue_order_id IS NOT NULL AND length(trim(venue_order_id)) > 0)",
        schema="public",
    )


def _extend_claims() -> None:
    op.execute(
        "DROP INDEX IF EXISTS public.uq_strategy_instrument_claims_one_active_owner"
    )
    op.execute(
        "ALTER TABLE public.strategy_instrument_claims "
        "DROP CONSTRAINT strategy_instrument_claims_pkey"
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "claim_id", postgresql.UUID(as_uuid=True), nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        schema="public",
    )
    op.add_column("strategy_instrument_claims", sa.Column("request_id", sa.Text()), schema="public")
    op.add_column("strategy_instrument_claims", sa.Column("pool_key", sa.Text()), schema="public")
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True)),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("position_side", sa.Text(), server_default=sa.text("'BOTH'")),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims", sa.Column("venue_position_id", sa.Text()), schema="public"
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("reservation_id", postgresql.UUID(as_uuid=True)),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("lifecycle_state", sa.Text(), server_default=sa.text("'ACTIVE'")),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims", sa.Column("released_at", sa.DateTime(timezone=True)),
        schema="public",
    )
    op.execute(r"""
UPDATE public.strategy_instrument_claims
   SET request_id = 'legacy:' || strategy_id || ':' || instrument_id,
       pool_key = CASE lower(account_type)
           WHEN 'futures' THEN CASE WHEN upper(venue) = 'BINANCE'
               THEN 'binance_usdtm_futures' ELSE lower(venue) || '_usdtm_futures' END
           WHEN 'spot' THEN CASE WHEN upper(venue) = 'BINANCE'
               THEN 'binance_spot' ELSE lower(venue) || '_spot' END
           ELSE lower(venue) || '_' || lower(account_type)
       END,
       position_side = 'BOTH',
       venue_position_id = NULL,
       lifecycle_state = CASE WHEN active THEN 'ACTIVE' ELSE 'RELEASED' END,
       created_at = updated_at,
       released_at = CASE WHEN active THEN NULL ELSE updated_at END
""")
    op.alter_column("strategy_instrument_claims", "request_id", nullable=False, schema="public")
    op.alter_column("strategy_instrument_claims", "pool_key", nullable=False, schema="public")
    op.alter_column("strategy_instrument_claims", "position_side", nullable=False, schema="public")
    op.alter_column("strategy_instrument_claims", "lifecycle_state", nullable=False, schema="public")
    op.create_primary_key(
        "strategy_instrument_claims_pkey",
        "strategy_instrument_claims", ["claim_id"], schema="public",
    )
    op.create_foreign_key(
        "fk_strategy_instrument_claims_epoch",
        "strategy_instrument_claims", "accounting_epochs", ["epoch_id"], ["id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_strategy_instrument_claims_request",
        "strategy_instrument_claims", ["pool_key", "request_id"], schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_position_side",
        "strategy_instrument_claims",
        "position_side IN ('LONG','SHORT','BOTH')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_native_identity",
        "strategy_instrument_claims",
        "((position_side = 'BOTH' AND venue_position_id IS NULL) OR "
        "(position_side IN ('LONG','SHORT') AND venue_position_id IS NOT NULL "
        "AND venue_position_id = instrument_id || '-' || position_side))",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_lifecycle",
        "strategy_instrument_claims",
        "lifecycle_state IN ('PROVISIONAL','ACTIVE','RELEASING','RELEASED','RECOVERY_REQUIRED') "
        "AND active = (lifecycle_state <> 'RELEASED')",
        schema="public",
    )
    op.execute("""
CREATE INDEX idx_strategy_instrument_claims_active_native
ON public.strategy_instrument_claims (
    lower(pool_key), upper(instrument_id), position_side
)
WHERE active IS TRUE AND lifecycle_state <> 'RELEASED'
""")


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")

    op.create_table(
        "strategy_capital_allocations",
        sa.Column(
            "allocation_id", postgresql.UUID(as_uuid=True), primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pool_key", sa.Text(), nullable=False),
        sa.Column("strategy_id", sa.Text(), nullable=False),
        sa.Column("allocation_pct", sa.Numeric(9, 6)),
        sa.Column("allocation_version", sa.BigInteger(), nullable=False),
        sa.Column("allocation_config_hash", sa.Text(), nullable=False),
        sa.Column("activation_state", sa.Text(), nullable=False),
        sa.Column("activation_journal_event_id", postgresql.UUID(as_uuid=True)),
        _amount("opening_allocation", nullable=False),
        _amount("approved_capital_transfers", nullable=False, default="0"),
        sa.Column(
            "frozen_allocated_budget", sa.Numeric(38, 18),
            sa.Computed("opening_allocation + approved_capital_transfers", persisted=True),
        ),
        sa.Column("effective_at", sa.DateTime(timezone=True)),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("audit_identity", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["public.accounting_pools.id"],
            name="fk_strategy_capital_allocations_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_strategy_capital_allocations_epoch_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["activation_journal_event_id"], ["public.accounting_journal_events.id"],
            name="fk_strategy_capital_allocation_activation_journal", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "pool_id", "epoch_id", "strategy_id", "allocation_version",
            name="uq_strategy_capital_allocation_version",
        ),
        sa.UniqueConstraint(
            "pool_id", "audit_identity", name="uq_strategy_capital_allocation_audit",
        ),
        sa.CheckConstraint("length(trim(strategy_id)) > 0", name="ck_strategy_allocation_strategy"),
        sa.CheckConstraint("allocation_pct IS NULL OR allocation_pct >= 0", name="ck_strategy_allocation_pct_nonnegative"),
        sa.CheckConstraint("allocation_pct IS NULL OR allocation_pct <= 100", name="ck_strategy_allocation_pct_boundary"),
        sa.CheckConstraint("allocation_version > 0", name="ck_strategy_allocation_version"),
        sa.CheckConstraint("opening_allocation >= 0", name="ck_strategy_allocation_opening"),
        sa.CheckConstraint("opening_allocation + approved_capital_transfers >= 0", name="ck_strategy_allocation_frozen"),
        sa.CheckConstraint(
            "activation_state IN ('SHADOW','ACTIVE','SUPERSEDED')",
            name="ck_strategy_allocation_activation_state",
        ),
        sa.CheckConstraint(
            "activation_state <> 'ACTIVE' OR (allocation_pct IS NOT NULL "
            "AND activated_at IS NOT NULL AND activation_journal_event_id IS NOT NULL)",
            name="ck_strategy_allocation_active_evidence",
        ),
        schema="public",
    )

    op.create_table(
        "strategy_inventory_lots",
        sa.Column(
            "lot_id", postgresql.UUID(as_uuid=True), primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("strategy_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        _amount("base_quantity", nullable=False),
        _amount("cost_amount", nullable=False),
        sa.Column("cost_currency", sa.Text(), nullable=False),
        _amount("remaining_base_quantity", nullable=False),
        _amount("fee_amount", nullable=False, default="0"),
        sa.Column("fee_asset", sa.Text()),
        sa.Column("fee_currency", sa.Text()),
        sa.Column("client_order_id", sa.Text(), nullable=False),
        sa.Column("venue_order_id", sa.Text(), nullable=False),
        sa.Column("trade_id", sa.Text(), nullable=False),
        sa.Column("venue_fill_id", sa.Text()),
        sa.Column("order_event_id", sa.BigInteger()),
        sa.Column("supersedes_lot_id", postgresql.UUID(as_uuid=True)),
        sa.Column("lot_state", sa.Text(), nullable=False, server_default=sa.text("'OPEN'")),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(["pool_id"], ["public.accounting_pools.id"], name="fk_strategy_inventory_lots_pool", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["epoch_id", "pool_id"], ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"], name="fk_strategy_inventory_lots_epoch_pool", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["order_event_id"], ["public.order_events.id"], name="fk_strategy_inventory_lots_order_event", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["supersedes_lot_id"], ["public.strategy_inventory_lots.lot_id"], name="fk_strategy_inventory_lots_history", ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "pool_id", "instrument_id", "trade_id",
            name="uq_strategy_inventory_lot_trade",
        ),
        sa.UniqueConstraint("supersedes_lot_id", name="uq_strategy_inventory_lot_successor"),
        sa.CheckConstraint("base_quantity > 0", name="ck_strategy_inventory_lot_base_qty"),
        sa.CheckConstraint("cost_amount >= 0", name="ck_strategy_inventory_lot_cost"),
        sa.CheckConstraint("remaining_base_quantity >= 0 AND remaining_base_quantity <= base_quantity", name="ck_strategy_inventory_lot_remaining"),
        sa.CheckConstraint("fee_amount >= 0", name="ck_strategy_inventory_lot_fee"),
        sa.CheckConstraint("lot_state IN ('OPEN','CLOSED','TRANSFERRED')", name="ck_strategy_inventory_lot_state"),
        schema="public",
    )

    _add_order_event_columns()
    _extend_claims()

    op.create_index(
        "uq_strategy_capital_allocation_active",
        "strategy_capital_allocations",
        ["pool_id", "epoch_id", "strategy_id"],
        unique=True,
        postgresql_where=sa.text("activation_state = 'ACTIVE'"),
        schema="public",
    )

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.is_canonical_house_account_key(p_account_key text)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE
SET search_path = pg_catalog, public, pg_temp
AS $function$
    SELECT p_account_key IN (
        'HOUSE/UNATTRIBUTED',
        'HOUSE/RESERVE',
        'HOUSE/ROUNDING',
        'HOUSE/UNALLOCATED_ASSETS',
        'HOUSE/RECONCILIATION'
    ) OR p_account_key LIKE 'HOUSE/INVENTORY:%'
$function$;
ALTER FUNCTION public.is_canonical_house_account_key(text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.is_canonical_house_account_key(text) FROM PUBLIC;
ALTER TABLE public.accounting_postings
ADD CONSTRAINT ck_accounting_posting_house_account_key
CHECK (account_scope <> 'HOUSE' OR public.is_canonical_house_account_key(account_key));
""")

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.validate_strategy_capital_allocation()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    active_total numeric(38,18);
    activation_posting_count bigint;
    strategy_posting_count bigint;
    reserve_posting_count bigint;
    rounding_posting_count bigint;
    authoritative_pool_key text;
    pool_eligibility text;
    epoch_state text;
    epoch_config_hash text;
    epoch_baseline numeric(38,18);
    unrounded_opening numeric(38,18);
    expected_opening numeric(38,18);
    opening_residual numeric(38,18);
    authoritative_opening numeric(38,18);
    authoritative_transfers numeric(38,18);
BEGIN
    IF TG_OP = 'UPDATE' AND (
        NEW.pool_id IS DISTINCT FROM OLD.pool_id OR
        NEW.epoch_id IS DISTINCT FROM OLD.epoch_id OR
        NEW.pool_key IS DISTINCT FROM OLD.pool_key OR
        NEW.strategy_id IS DISTINCT FROM OLD.strategy_id OR
        NEW.allocation_pct IS DISTINCT FROM OLD.allocation_pct OR
        NEW.allocation_version IS DISTINCT FROM OLD.allocation_version OR
        NEW.allocation_config_hash IS DISTINCT FROM OLD.allocation_config_hash OR
        NEW.activation_journal_event_id IS DISTINCT FROM OLD.activation_journal_event_id OR
        NEW.opening_allocation IS DISTINCT FROM OLD.opening_allocation OR
        NEW.approved_capital_transfers IS DISTINCT FROM OLD.approved_capital_transfers OR
        NEW.actor IS DISTINCT FROM OLD.actor OR
        NEW.audit_identity IS DISTINCT FROM OLD.audit_identity OR
        NEW.created_at IS DISTINCT FROM OLD.created_at
    ) THEN
        RAISE EXCEPTION 'strategy capital allocation evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'strategy capital allocation evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.activation_state = 'ACTIVE' THEN
        PERFORM pg_catalog.pg_advisory_xact_lock(
            pg_catalog.hashtextextended(NEW.pool_id::text || E'\x1f' || NEW.epoch_id::text, 0)
        );
        SELECT COALESCE(sum(allocation_pct), 0)
          INTO active_total
          FROM public.strategy_capital_allocations
         WHERE pool_id = NEW.pool_id
           AND epoch_id = NEW.epoch_id
           AND activation_state = 'ACTIVE'
           AND allocation_id <> NEW.allocation_id;
        IF NEW.allocation_pct IS NULL OR active_total + NEW.allocation_pct > 100 THEN
            RAISE EXCEPTION 'active strategy allocation total exceeds 100 percent or is missing'
                USING ERRCODE = '23514';
        END IF;

        SELECT pool.pool_key,
               pool.eligibility_state,
               epoch.state,
               epoch.allocation_config_hash,
               epoch.baseline_wallet
          INTO authoritative_pool_key, pool_eligibility, epoch_state,
               epoch_config_hash, epoch_baseline
          FROM public.accounting_epochs AS epoch
          JOIN public.accounting_pools AS pool ON pool.id = epoch.pool_id
         WHERE epoch.id = NEW.epoch_id
           AND epoch.pool_id = NEW.pool_id;
        IF authoritative_pool_key IS DISTINCT FROM NEW.pool_key THEN
            RAISE EXCEPTION 'active strategy allocation pool key differs from accounting pool'
                USING ERRCODE = '23514';
        END IF;
        IF epoch_state IS DISTINCT FROM 'ACTIVE' THEN
            RAISE EXCEPTION 'active strategy allocation requires ACTIVE epoch state'
                USING ERRCODE = '23514';
        END IF;
        IF pool_eligibility IS DISTINCT FROM 'ELIGIBLE' THEN
            RAISE EXCEPTION 'active strategy allocation requires ELIGIBLE pool eligibility'
                USING ERRCODE = '23514';
        END IF;
        IF epoch_config_hash IS NULL
           OR NEW.allocation_config_hash IS DISTINCT FROM epoch_config_hash THEN
            RAISE EXCEPTION 'active strategy allocation config hash differs from epoch authority'
                USING ERRCODE = '23514';
        END IF;
        IF epoch_baseline IS NULL THEN
            RAISE EXCEPTION 'active strategy allocation requires an authoritative epoch baseline'
                USING ERRCODE = '23514';
        END IF;
        unrounded_opening := epoch_baseline * NEW.allocation_pct / 100;
        expected_opening := trunc(unrounded_opening, 3);
        opening_residual := unrounded_opening - expected_opening;
        IF NEW.opening_allocation IS DISTINCT FROM expected_opening THEN
            RAISE EXCEPTION 'active strategy allocation opening differs from epoch baseline percentage'
                USING ERRCODE = '23514';
        END IF;

        SELECT count(posting.id),
               count(posting.id) FILTER (
                   WHERE posting.account_scope = 'STRATEGY'
                     AND posting.account_key = NEW.strategy_id
                     AND posting.component = 'OPENING_ALLOCATION'
                     AND posting.amount = NEW.opening_allocation
               ),
               count(posting.id) FILTER (
                   WHERE posting.account_scope = 'HOUSE'
                     AND posting.account_key = 'HOUSE/RESERVE'
                     AND posting.component = 'OPENING_ALLOCATION'
                     AND posting.amount = -unrounded_opening
               ),
               count(posting.id) FILTER (
                   WHERE posting.account_scope = 'HOUSE'
                     AND posting.account_key = 'HOUSE/ROUNDING'
                     AND posting.component = 'ROUNDING'
                     AND posting.amount = opening_residual
               )
          INTO activation_posting_count, strategy_posting_count,
               reserve_posting_count, rounding_posting_count
          FROM public.accounting_journal_events AS event
          JOIN public.accounting_postings AS posting
            ON posting.journal_event_id = event.id
         WHERE event.id = NEW.activation_journal_event_id
           AND event.pool_id = NEW.pool_id
           AND event.epoch_id = NEW.epoch_id
           AND event.event_type = 'OPENING_ALLOCATION'
           AND event.amount = 0;
        IF activation_posting_count <> (CASE WHEN opening_residual = 0 THEN 2 ELSE 3 END)
           OR strategy_posting_count <> 1
           OR reserve_posting_count <> 1
           OR rounding_posting_count <> (CASE WHEN opening_residual = 0 THEN 0 ELSE 1 END) THEN
            RAISE EXCEPTION 'active strategy allocation requires canonical journal evidence'
                USING ERRCODE = '23514';
        END IF;

        SELECT COALESCE(sum(posting.amount) FILTER (
                   WHERE posting.component = 'OPENING_ALLOCATION'
               ), 0),
               COALESCE(sum(posting.amount) FILTER (
                   WHERE posting.component = 'CAPITAL_TRANSFER'
               ), 0)
          INTO authoritative_opening, authoritative_transfers
          FROM public.accounting_postings AS posting
         WHERE posting.pool_id = NEW.pool_id
           AND posting.epoch_id = NEW.epoch_id
           AND posting.account_scope = 'STRATEGY'
           AND posting.account_key = NEW.strategy_id
           AND posting.component IN ('OPENING_ALLOCATION','CAPITAL_TRANSFER');
        IF authoritative_opening IS DISTINCT FROM NEW.opening_allocation
           OR authoritative_transfers IS DISTINCT FROM NEW.approved_capital_transfers THEN
            RAISE EXCEPTION 'active strategy allocation frozen budget differs from journal evidence'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_strategy_capital_allocation() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_strategy_capital_allocation() FROM PUBLIC;
CREATE TRIGGER trg_validate_strategy_capital_allocation
BEFORE INSERT OR UPDATE OR DELETE ON public.strategy_capital_allocations
FOR EACH ROW EXECUTE FUNCTION public.validate_strategy_capital_allocation();

CREATE OR REPLACE FUNCTION public.protect_strategy_inventory_lot()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    pool_kind text;
BEGIN
    IF TG_OP IN ('UPDATE','DELETE') THEN
        RAISE EXCEPTION 'strategy inventory lot history is immutable'
            USING ERRCODE = '55000';
    END IF;
    SELECT pool.pool_kind INTO pool_kind
      FROM public.accounting_pools AS pool WHERE pool.id = NEW.pool_id;
    IF pool_kind IS DISTINCT FROM 'SPOT' THEN
        RAISE EXCEPTION 'strategy inventory lots are Spot-only'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_strategy_inventory_lot() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_strategy_inventory_lot() FROM PUBLIC;
CREATE TRIGGER trg_protect_strategy_inventory_lot
BEFORE INSERT OR UPDATE OR DELETE ON public.strategy_inventory_lots
FOR EACH ROW EXECUTE FUNCTION public.protect_strategy_inventory_lot();

CREATE OR REPLACE FUNCTION public.protect_strategy_order_event_evidence()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF TG_OP = 'DELETE' AND (
       OLD.event_type = 'ENTRY_INTENT'
       OR OLD.request_id IS NOT NULL
       OR OLD.pool_id IS NOT NULL
       OR OLD.epoch_id IS NOT NULL
       OR OLD.position_side IS NOT NULL
       OR OLD.desired_capital IS NOT NULL
       OR OLD.desired_quantity IS NOT NULL
       OR OLD.desired_notional IS NOT NULL
       OR OLD.requested_leverage IS NOT NULL
       OR OLD.margin_mode IS NOT NULL
       OR OLD.price_evidence IS NOT NULL
       OR OLD.price_evidence_source IS NOT NULL
       OR OLD.price_evidence_at IS NOT NULL
       OR OLD.intent_config_hash IS NOT NULL
       OR OLD.venue_trade_id IS NOT NULL
       OR OLD.venue_fill_id IS NOT NULL
       OR OLD.venue_event_id IS NOT NULL
       OR OLD.position_id IS NOT NULL
       OR OLD.venue_position_id IS NOT NULL
       OR OLD.commission_asset IS NOT NULL
       OR OLD.commission_currency IS NOT NULL
       OR OLD.commission_amount IS NOT NULL
       OR OLD.fee_price IS NOT NULL
       OR OLD.fee_price_source IS NOT NULL
       OR OLD.fee_price_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'strategy order intent and financial evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF NEW.event_type IS DISTINCT FROM OLD.event_type
       OR NEW.strategy_id IS DISTINCT FROM OLD.strategy_id
       OR NEW.instrument_id IS DISTINCT FROM OLD.instrument_id
       OR NEW.client_order_id IS DISTINCT FROM OLD.client_order_id
       OR NEW.side IS DISTINCT FROM OLD.side
       OR NEW.request_id IS DISTINCT FROM OLD.request_id
       OR NEW.pool_id IS DISTINCT FROM OLD.pool_id
       OR NEW.epoch_id IS DISTINCT FROM OLD.epoch_id
       OR NEW.position_side IS DISTINCT FROM OLD.position_side
       OR NEW.desired_capital IS DISTINCT FROM OLD.desired_capital
       OR NEW.desired_quantity IS DISTINCT FROM OLD.desired_quantity
       OR NEW.desired_notional IS DISTINCT FROM OLD.desired_notional
       OR NEW.requested_leverage IS DISTINCT FROM OLD.requested_leverage
       OR NEW.margin_mode IS DISTINCT FROM OLD.margin_mode
       OR NEW.price_evidence IS DISTINCT FROM OLD.price_evidence
       OR NEW.price_evidence_source IS DISTINCT FROM OLD.price_evidence_source
       OR NEW.price_evidence_at IS DISTINCT FROM OLD.price_evidence_at
       OR NEW.intent_config_hash IS DISTINCT FROM OLD.intent_config_hash
       OR NEW.venue_trade_id IS DISTINCT FROM OLD.venue_trade_id
       OR NEW.venue_fill_id IS DISTINCT FROM OLD.venue_fill_id
       OR NEW.venue_event_id IS DISTINCT FROM OLD.venue_event_id
       OR NEW.position_id IS DISTINCT FROM OLD.position_id
       OR NEW.venue_position_id IS DISTINCT FROM OLD.venue_position_id
       OR NEW.commission_asset IS DISTINCT FROM OLD.commission_asset
       OR NEW.commission_currency IS DISTINCT FROM OLD.commission_currency
       OR NEW.commission_amount IS DISTINCT FROM OLD.commission_amount
       OR NEW.fee_price IS DISTINCT FROM OLD.fee_price
       OR NEW.fee_price_source IS DISTINCT FROM OLD.fee_price_source
       OR NEW.fee_price_at IS DISTINCT FROM OLD.fee_price_at THEN
        RAISE EXCEPTION 'strategy order intent and financial evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_strategy_order_event_evidence() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_strategy_order_event_evidence() FROM PUBLIC;
CREATE TRIGGER trg_protect_strategy_order_event_evidence
BEFORE UPDATE OR DELETE ON public.order_events
FOR EACH ROW EXECUTE FUNCTION public.protect_strategy_order_event_evidence();

CREATE OR REPLACE FUNCTION public.validate_strategy_instrument_claim()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'strategy instrument claim history is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'UPDATE' AND (
       NEW.claim_id IS DISTINCT FROM OLD.claim_id OR
       NEW.request_id IS DISTINCT FROM OLD.request_id OR
       NEW.pool_key IS DISTINCT FROM OLD.pool_key OR
       NEW.epoch_id IS DISTINCT FROM OLD.epoch_id OR
       NEW.strategy_id IS DISTINCT FROM OLD.strategy_id OR
       NEW.instrument_id IS DISTINCT FROM OLD.instrument_id OR
       NEW.position_side IS DISTINCT FROM OLD.position_side OR
       NEW.venue_position_id IS DISTINCT FROM OLD.venue_position_id OR
       NEW.reservation_id IS DISTINCT FROM OLD.reservation_id OR
       NEW.created_at IS DISTINCT FROM OLD.created_at
    ) THEN
        RAISE EXCEPTION 'strategy instrument claim identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.active AND NEW.lifecycle_state <> 'RELEASED' THEN
        PERFORM pg_catalog.pg_advisory_xact_lock(
            pg_catalog.hashtextextended(
                pg_catalog.lower(NEW.pool_key) || E'\x1f' || pg_catalog.upper(NEW.instrument_id),
                0
            )
        );
        IF EXISTS (
            SELECT 1 FROM public.strategy_instrument_claims AS existing
             WHERE pg_catalog.lower(existing.pool_key) = pg_catalog.lower(NEW.pool_key)
               AND pg_catalog.upper(existing.instrument_id) = pg_catalog.upper(NEW.instrument_id)
               AND existing.claim_id <> NEW.claim_id
               AND existing.active
               AND existing.lifecycle_state <> 'RELEASED'
               AND (
                   existing.position_side = 'BOTH'
                   OR NEW.position_side = 'BOTH'
                   OR existing.position_side = NEW.position_side
               )
        ) THEN
            RAISE EXCEPTION 'conflicting strategy instrument claim for pool %, instrument %, side %',
                NEW.pool_key, NEW.instrument_id, NEW.position_side
                USING ERRCODE = '23505';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_strategy_instrument_claim() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_strategy_instrument_claim() FROM PUBLIC;
CREATE TRIGGER trg_validate_strategy_instrument_claim
BEFORE INSERT OR UPDATE OR DELETE ON public.strategy_instrument_claims
FOR EACH ROW EXECUTE FUNCTION public.validate_strategy_instrument_claim();

CREATE OR REPLACE FUNCTION public.record_strategy_entry_intent(
    p_pool_key text,
    p_strategy_id text,
    p_request_id text,
    p_client_order_id text,
    p_instrument_id text,
    p_side text,
    p_position_side text,
    p_trader_id text,
    p_desired_capital numeric,
    p_desired_quantity numeric,
    p_desired_notional numeric,
    p_requested_leverage numeric,
    p_margin_mode text,
    p_price_evidence numeric,
    p_price_evidence_source text,
    p_price_evidence_at timestamptz,
    p_intent_config_hash text,
    p_order_type text
) RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    target_pool_id uuid;
    target_epoch_id uuid;
    request_event_id bigint;
    client_event_id bigint;
    existing public.order_events%ROWTYPE;
    intent_time timestamptz := clock_timestamp();
    intent_time_ns bigint;
    normalized_desired_capital numeric(38,18);
    normalized_desired_quantity numeric(38,18);
    normalized_desired_notional numeric(38,18);
    normalized_requested_leverage numeric(38,18);
    normalized_price_evidence numeric(38,18);
BEGIN
    IF p_pool_key IS NULL OR length(trim(p_pool_key)) = 0
       OR p_strategy_id IS NULL OR length(trim(p_strategy_id)) = 0
       OR p_request_id IS NULL OR length(trim(p_request_id)) = 0
       OR p_client_order_id IS NULL OR length(trim(p_client_order_id)) = 0
       OR p_instrument_id IS NULL OR length(trim(p_instrument_id)) = 0
       OR p_side IS NULL OR upper(p_side) NOT IN ('BUY','SELL')
       OR p_position_side IS NULL OR upper(p_position_side) NOT IN ('LONG','SHORT','BOTH')
       OR p_desired_capital IS NULL OR p_desired_capital < 0
       OR p_desired_quantity IS NULL OR p_desired_quantity <= 0
       OR p_desired_notional IS NULL OR p_desired_notional < 0
       OR ((p_requested_leverage IS NULL) <> (p_margin_mode IS NULL))
       OR (p_requested_leverage IS NOT NULL AND p_requested_leverage <= 0)
       OR p_desired_capital IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_desired_quantity IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_desired_notional IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_requested_leverage IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_price_evidence IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR (p_margin_mode IS NOT NULL AND length(trim(p_margin_mode)) = 0)
       OR p_intent_config_hash IS NULL OR length(trim(p_intent_config_hash)) = 0 THEN
        RAISE EXCEPTION 'invalid strategy entry intent evidence'
            USING ERRCODE = '22023';
    END IF;

    BEGIN
        normalized_desired_capital := p_desired_capital::numeric(38,18);
        normalized_desired_quantity := p_desired_quantity::numeric(38,18);
        normalized_desired_notional := p_desired_notional::numeric(38,18);
        normalized_requested_leverage := p_requested_leverage::numeric(38,18);
        normalized_price_evidence := p_price_evidence::numeric(38,18);
    EXCEPTION WHEN numeric_value_out_of_range THEN
        RAISE EXCEPTION 'strategy entry intent numeric evidence exceeds NUMERIC(38,18)'
            USING ERRCODE = '22003';
    END;
    IF p_desired_capital IS DISTINCT FROM normalized_desired_capital
       OR p_desired_quantity IS DISTINCT FROM normalized_desired_quantity
       OR p_desired_notional IS DISTINCT FROM normalized_desired_notional
       OR p_requested_leverage IS DISTINCT FROM normalized_requested_leverage
       OR p_price_evidence IS DISTINCT FROM normalized_price_evidence THEN
        RAISE EXCEPTION 'strategy entry intent numeric evidence is not exactly representable as NUMERIC(38,18)'
            USING ERRCODE = '22003';
    END IF;

    SELECT pool.id, epoch.id
      INTO target_pool_id, target_epoch_id
      FROM public.accounting_pools AS pool
      JOIN public.accounting_epochs AS epoch ON epoch.pool_id = pool.id
     WHERE lower(pool.pool_key) = lower(trim(p_pool_key))
       AND epoch.state <> 'CLOSED';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'no open accounting epoch for pool %', p_pool_key
            USING ERRCODE = '23503';
    END IF;

    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtextextended(
            target_pool_id::text || E'\x1f' || trim(p_strategy_id)
            || E'\x1f' || trim(p_request_id) || E'\x1f' || trim(p_client_order_id),
            0
        )
    );

    SELECT event.id INTO request_event_id
      FROM public.order_events AS event
     WHERE event.event_type = 'ENTRY_INTENT'
       AND event.pool_id = target_pool_id
       AND event.strategy_id = trim(p_strategy_id)
       AND event.request_id = trim(p_request_id);
    SELECT event.id INTO client_event_id
      FROM public.order_events AS event
     WHERE event.event_type = 'ENTRY_INTENT'
       AND event.pool_id = target_pool_id
       AND event.strategy_id = trim(p_strategy_id)
       AND event.client_order_id = trim(p_client_order_id);

    IF request_event_id IS NOT NULL OR client_event_id IS NOT NULL THEN
        IF request_event_id IS DISTINCT FROM client_event_id THEN
            RAISE EXCEPTION 'strategy entry intent identity conflicts with existing evidence'
                USING ERRCODE = '23505';
        END IF;
        SELECT * INTO existing
          FROM public.order_events
         WHERE id = request_event_id;
        IF existing.epoch_id IS DISTINCT FROM target_epoch_id
           OR existing.instrument_id IS DISTINCT FROM trim(p_instrument_id)
           OR existing.trader_id IS DISTINCT FROM
              coalesce(nullif(trim(p_trader_id), ''), trim(p_strategy_id))
           OR existing.side IS DISTINCT FROM upper(p_side)
           OR existing.order_type IS DISTINCT FROM nullif(upper(trim(p_order_type)), '')
           OR existing.position_side IS DISTINCT FROM upper(p_position_side)
           OR existing.desired_capital IS DISTINCT FROM normalized_desired_capital
           OR existing.desired_quantity IS DISTINCT FROM normalized_desired_quantity
           OR existing.desired_notional IS DISTINCT FROM normalized_desired_notional
           OR existing.requested_leverage IS DISTINCT FROM normalized_requested_leverage
           OR existing.margin_mode IS DISTINCT FROM upper(trim(p_margin_mode))
           OR existing.price_evidence IS DISTINCT FROM normalized_price_evidence
           OR existing.price_evidence_source IS DISTINCT FROM nullif(trim(p_price_evidence_source), '')
           OR existing.price_evidence_at IS DISTINCT FROM p_price_evidence_at
           OR existing.intent_config_hash IS DISTINCT FROM trim(p_intent_config_hash) THEN
            RAISE EXCEPTION 'strategy entry intent replay differs from immutable evidence'
                USING ERRCODE = '23505';
        END IF;
        RETURN existing.id;
    END IF;

    intent_time_ns := (extract(epoch FROM intent_time) * 1000000000)::bigint;
    INSERT INTO public.order_events (
        event_type, trader_id, strategy_id, instrument_id, client_order_id,
        side, order_type, quantity, price, ts_event, ts_init,
        request_id, pool_id, epoch_id, position_side, desired_capital,
        desired_quantity, desired_notional, requested_leverage, margin_mode,
        price_evidence, price_evidence_source, price_evidence_at, intent_config_hash
    ) VALUES (
        'ENTRY_INTENT', coalesce(nullif(trim(p_trader_id), ''), trim(p_strategy_id)),
        trim(p_strategy_id), trim(p_instrument_id), trim(p_client_order_id),
        upper(p_side), nullif(upper(trim(p_order_type)), ''), normalized_desired_quantity,
        normalized_price_evidence, intent_time_ns, intent_time_ns,
        trim(p_request_id), target_pool_id, target_epoch_id, upper(p_position_side),
        normalized_desired_capital, normalized_desired_quantity, normalized_desired_notional,
        normalized_requested_leverage, upper(trim(p_margin_mode)), normalized_price_evidence,
        nullif(trim(p_price_evidence_source), ''), p_price_evidence_at,
        trim(p_intent_config_hash)
    ) RETURNING id INTO request_event_id;
    RETURN request_event_id;
END
$function$;
ALTER FUNCTION public.record_strategy_entry_intent(
    text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
    text,numeric,text,timestamptz,text,text
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_entry_intent(
    text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
    text,numeric,text,timestamptz,text,text
) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.read_strategy_capital_snapshot(
    p_pool_key text,
    p_strategy_id text
) RETURNS TABLE(
    pool_key text,
    epoch_id uuid,
    epoch_state text,
    pool_eligibility text,
    allocation_version bigint,
    allocation_config_hash text,
    activation_state text,
    allocation_pct numeric,
    opening_allocation numeric,
    approved_capital_transfers numeric,
    frozen_allocated_budget numeric
)
LANGUAGE sql
STABLE
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
    SELECT pool.pool_key,
           allocation.epoch_id,
           epoch.state,
           pool.eligibility_state,
           allocation.allocation_version,
           allocation.allocation_config_hash,
           allocation.activation_state,
           allocation.allocation_pct,
           allocation.opening_allocation,
           allocation.approved_capital_transfers,
           allocation.frozen_allocated_budget
      FROM public.accounting_pools AS pool
      JOIN public.accounting_epochs AS epoch
        ON epoch.pool_id = pool.id AND epoch.state <> 'CLOSED'
      JOIN public.strategy_capital_allocations AS allocation
        ON allocation.pool_id = pool.id
       AND allocation.epoch_id = epoch.id
     WHERE lower(pool.pool_key) = lower(trim(p_pool_key))
       AND allocation.strategy_id = trim(p_strategy_id)
       AND allocation.activation_state IN ('SHADOW','ACTIVE')
     ORDER BY allocation.allocation_version DESC
     LIMIT 1
$function$;
ALTER FUNCTION public.read_strategy_capital_snapshot(text,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_strategy_capital_snapshot(text,text) FROM PUBLIC;
""")

    op.execute("ALTER TABLE public.strategy_capital_allocations OWNER TO accounting_owner")
    op.execute("ALTER TABLE public.strategy_inventory_lots OWNER TO accounting_owner")
    op.execute("REVOKE ALL ON TABLE public.strategy_capital_allocations FROM PUBLIC")
    op.execute("REVOKE ALL ON TABLE public.strategy_inventory_lots FROM PUBLIC")
    op.execute(
        "REVOKE ALL ON TABLE public.strategy_capital_allocations "
        "FROM strategy_user, marketdata_reader, accounting_manager, "
        "accounting_coordinator, accounting_ingest, accounting_reader"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.strategy_inventory_lots "
        "FROM strategy_user, marketdata_reader, accounting_manager, "
        "accounting_coordinator, accounting_ingest, accounting_reader"
    )
    op.execute(
        "GRANT SELECT ON TABLE public.strategy_capital_allocations TO accounting_reader"
    )
    op.execute(
        "GRANT SELECT ON TABLE public.strategy_inventory_lots TO accounting_reader"
    )

    op.execute(
        "REVOKE ALL ON TABLE public.strategy_instrument_claims FROM PUBLIC"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.strategy_instrument_claims "
        "FROM strategy_user, marketdata_reader, accounting_manager, "
        "accounting_coordinator, accounting_ingest, accounting_reader"
    )
    op.execute(
        "GRANT SELECT ON TABLE public.strategy_instrument_claims "
        "TO strategy_user, accounting_reader"
    )
    # The SECURITY DEFINER conflict trigger owns no broad table role; grant
    # only the canonical-registry read it needs to serialize/check conflicts.
    op.execute(
        "GRANT SELECT ON TABLE public.strategy_instrument_claims TO accounting_owner"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.order_events FROM PUBLIC"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.order_events "
        "FROM strategy_user"
    )
    op.execute("GRANT SELECT ON TABLE public.order_events TO strategy_user")
    op.execute("""
GRANT INSERT (event_type, trader_id, strategy_id, instrument_id, client_order_id,
    venue_order_id, account_id, side, order_type, quantity, price,
    trigger_price, reason, last_qty, last_px, cum_qty, avg_px, commission,
    liquidity_side, reconciliation, ts_event, ts_init, tags
) ON TABLE public.order_events TO strategy_user
""")
    op.execute(
        "GRANT USAGE, SELECT ON SEQUENCE public.order_events_id_seq TO strategy_user"
    )
    op.execute(
        "GRANT SELECT, INSERT ON TABLE public.order_events TO accounting_owner"
    )
    op.execute(
        "GRANT USAGE, SELECT ON SEQUENCE public.order_events_id_seq TO accounting_owner"
    )
    op.execute("""
GRANT EXECUTE ON FUNCTION public.record_strategy_entry_intent(
    text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
    text,numeric,text,timestamptz,text,text
) TO strategy_user
""")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.read_strategy_capital_snapshot(text,text) "
        "TO strategy_user"
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(r"""
DO $evidence_guard$
BEGIN
    IF EXISTS (SELECT 1 FROM public.strategy_capital_allocations LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.strategy_inventory_lots LIMIT 1)
       OR EXISTS (
            SELECT 1 FROM public.order_events
             WHERE request_id IS NOT NULL OR venue_trade_id IS NOT NULL
                OR venue_fill_id IS NOT NULL OR venue_event_id IS NOT NULL
             LIMIT 1
       )
       OR EXISTS (
            SELECT 1 FROM public.strategy_instrument_claims
             WHERE request_id NOT LIKE 'legacy:%'
                OR position_side <> 'BOTH'
                OR venue_position_id IS NOT NULL
                OR reservation_id IS NOT NULL
                OR lifecycle_state NOT IN ('ACTIVE','RELEASED')
             LIMIT 1
       ) THEN
        RAISE EXCEPTION
            'refusing downgrade 014: strategy accounting evidence exists; preserve the schema and use forward operational rollback'
            USING ERRCODE = '55000';
    END IF;
END
$evidence_guard$;
""")
    op.execute(
        "REVOKE ALL ON TABLE public.order_events FROM strategy_user"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE public.order_events TO strategy_user"
    )
    op.execute(
        "DROP FUNCTION public.record_strategy_entry_intent("
        "text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,"
        "text,numeric,text,timestamptz,text,text)"
    )
    op.execute("DROP FUNCTION public.read_strategy_capital_snapshot(text,text)")
    op.execute(
        "REVOKE SELECT, INSERT ON TABLE public.order_events FROM accounting_owner"
    )
    op.execute(
        "REVOKE USAGE, SELECT ON SEQUENCE public.order_events_id_seq "
        "FROM accounting_owner"
    )
    op.execute(
        "REVOKE SELECT ON TABLE public.strategy_instrument_claims FROM accounting_owner"
    )
    # 014 is the first revision to expose legacy claims to accounting_reader.
    # Remove that dependency so a downgrade through 011 can drop the role.
    op.execute(
        "REVOKE SELECT ON TABLE public.strategy_instrument_claims FROM accounting_reader"
    )
    op.execute("DROP TRIGGER trg_validate_strategy_instrument_claim ON public.strategy_instrument_claims")
    op.execute("DROP FUNCTION public.validate_strategy_instrument_claim()")
    op.execute("DROP TRIGGER trg_protect_strategy_order_event_evidence ON public.order_events")
    op.execute("DROP FUNCTION public.protect_strategy_order_event_evidence()")
    op.execute("DROP TRIGGER trg_protect_strategy_inventory_lot ON public.strategy_inventory_lots")
    op.execute("DROP FUNCTION public.protect_strategy_inventory_lot()")
    op.execute("DROP TRIGGER trg_validate_strategy_capital_allocation ON public.strategy_capital_allocations")
    op.execute("DROP FUNCTION public.validate_strategy_capital_allocation()")

    op.drop_constraint("fk_strategy_instrument_claims_epoch", "strategy_instrument_claims", schema="public", type_="foreignkey")
    op.drop_constraint("uq_strategy_instrument_claims_request", "strategy_instrument_claims", schema="public", type_="unique")
    op.drop_index("idx_strategy_instrument_claims_active_native", table_name="strategy_instrument_claims", schema="public")
    op.drop_constraint("strategy_instrument_claims_pkey", "strategy_instrument_claims", schema="public", type_="primary")
    for column in (
        "released_at", "created_at", "lifecycle_state", "reservation_id",
        "venue_position_id", "position_side", "epoch_id", "pool_key", "request_id", "claim_id",
    ):
        op.drop_column("strategy_instrument_claims", column, schema="public")
    op.create_primary_key(
        "strategy_instrument_claims_pkey",
        "strategy_instrument_claims", ["strategy_id", "instrument_id"], schema="public",
    )
    op.create_index(
        "uq_strategy_instrument_claims_one_active_owner",
        "strategy_instrument_claims", ["instrument_id"], unique=True,
        postgresql_where=sa.text("active IS TRUE"), schema="public",
    )
    op.execute("GRANT SELECT ON TABLE public.strategy_instrument_claims TO strategy_user")

    for index in (
        "uq_order_events_venue_event_replay", "uq_order_events_venue_fill_replay",
        "uq_order_events_venue_trade_replay", "uq_order_events_entry_intent_client",
        "uq_order_events_entry_intent_request",
    ):
        op.drop_index(index, table_name="order_events", schema="public")
    for constraint in (
        "ck_order_events_venue_event_identity",
        "ck_order_events_venue_fill_identity",
        "ck_order_events_venue_trade_identity",
    ):
        op.drop_constraint(constraint, "order_events", schema="public", type_="check")
    op.drop_constraint("ck_order_events_entry_intent_evidence", "order_events", schema="public", type_="check")
    op.drop_constraint("ck_order_events_strategy_position_side", "order_events", schema="public", type_="check")
    op.drop_constraint("fk_order_events_strategy_accounting_epoch_pool", "order_events", schema="public", type_="foreignkey")
    op.drop_constraint("fk_order_events_strategy_accounting_pool", "order_events", schema="public", type_="foreignkey")
    for column in (
        "fee_price_at", "fee_price_source", "fee_price", "commission_amount",
        "commission_currency", "commission_asset", "venue_position_id", "position_id",
        "venue_event_id", "venue_fill_id", "venue_trade_id", "intent_config_hash",
        "price_evidence_at", "price_evidence_source", "price_evidence", "margin_mode",
        "requested_leverage", "desired_notional", "desired_quantity", "desired_capital",
        "position_side", "epoch_id", "pool_id", "request_id",
    ):
        op.drop_column("order_events", column, schema="public")

    op.drop_table("strategy_inventory_lots", schema="public")
    op.drop_table("strategy_capital_allocations", schema="public")
    op.drop_constraint(
        "ck_accounting_posting_house_account_key",
        "accounting_postings",
        schema="public",
        type_="check",
    )
    op.execute("DROP FUNCTION public.is_canonical_house_account_key(text)")
