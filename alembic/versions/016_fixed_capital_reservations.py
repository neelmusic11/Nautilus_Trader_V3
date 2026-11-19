"""016 — fixed capital, audited transfers, reservations, and fenced leases."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "016_fixed_capital_reservations"
down_revision = "015_fix_nui_pnl_misattribution"
branch_labels = None
depends_on = None


def _amount(name: str, *, nullable: bool = True, default: str | None = None):
    return sa.Column(
        name, sa.Numeric(38, 18), nullable=nullable,
        server_default=sa.text(default) if default is not None else None,
    )


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(r"""
DO $pool_key_contract$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.accounting_pools
        WHERE (pool_key='binance-futures-usdt' AND (
                   venue<>'BINANCE' OR pool_kind<>'FUTURES' OR asset<>'USDT'))
           OR (pool_key='binance-spot-usdt' AND (
                   venue<>'BINANCE' OR pool_kind<>'SPOT' OR asset<>'USDT'))
    ) THEN
        RAISE EXCEPTION 'legacy Binance accounting pool identity is ambiguous'
            USING ERRCODE='55000';
    END IF;
    IF (
        EXISTS (SELECT 1 FROM public.accounting_pools
                WHERE pool_key='binance-futures-usdt')
        AND EXISTS (SELECT 1 FROM public.accounting_pools
                    WHERE pool_key='binance_usdtm_futures')
    ) OR (
        EXISTS (SELECT 1 FROM public.accounting_pools
                WHERE pool_key='binance-spot-usdt')
        AND EXISTS (SELECT 1 FROM public.accounting_pools
                    WHERE pool_key='binance_spot')
    ) THEN
        RAISE EXCEPTION 'canonical Binance accounting pool identity already exists'
            USING ERRCODE='55000';
    END IF;
END
$pool_key_contract$;

DROP TRIGGER trg_protect_accounting_pool_identity ON public.accounting_pools;
UPDATE public.accounting_pools
SET pool_key=CASE pool_key
    WHEN 'binance-futures-usdt' THEN 'binance_usdtm_futures'
    WHEN 'binance-spot-usdt' THEN 'binance_spot'
END
WHERE pool_key IN ('binance-futures-usdt','binance-spot-usdt');
CREATE TRIGGER trg_protect_accounting_pool_identity
BEFORE UPDATE ON public.accounting_pools
FOR EACH ROW EXECUTE FUNCTION public.protect_accounting_pool_identity();
""")
    op.add_column(
        "strategy_capital_allocations",
        sa.Column(
            "allocation_basis", sa.Text(), nullable=False,
            server_default=sa.text("'PERCENTAGE_LEGACY'"),
        ), schema="public",
    )
    op.add_column(
        "strategy_capital_allocations",
        sa.Column("frozen_safety_buffer_pct", sa.Numeric(9, 6)),
        schema="public",
    )
    op.add_column(
        "strategy_capital_allocations", sa.Column("capital_policy_hash", sa.Text()),
        schema="public",
    )
    op.add_column(
        "accounting_epochs",
        sa.Column(
            "capital_adjustment_version", sa.BigInteger(), nullable=False,
            server_default=sa.text("0"),
        ), schema="public",
    )
    op.add_column(
        "accounting_epochs", sa.Column("capital_adjustment_hash", sa.Text()),
        schema="public",
    )
    op.add_column(
        "account_reconciliation_runs",
        sa.Column("capital_adjustment_control", postgresql.JSONB()),
        schema="public",
    )

    op.drop_constraint(
        "ck_strategy_allocation_frozen", "strategy_capital_allocations",
        schema="public", type_="check",
    )
    op.drop_constraint(
        "ck_strategy_allocation_active_evidence", "strategy_capital_allocations",
        schema="public", type_="check",
    )
    op.create_check_constraint(
        "ck_strategy_allocation_basis", "strategy_capital_allocations",
        "allocation_basis IN ('PERCENTAGE_LEGACY','FIXED_AMOUNT')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_allocation_capital_policy", "strategy_capital_allocations",
        "(allocation_basis='PERCENTAGE_LEGACY' AND frozen_safety_buffer_pct IS NULL "
        "AND capital_policy_hash IS NULL) OR (allocation_basis='FIXED_AMOUNT' "
        "AND frozen_safety_buffer_pct IS NOT NULL AND frozen_safety_buffer_pct>=0 "
        "AND frozen_safety_buffer_pct<=100 "
        "AND capital_policy_hash ~ '^[0-9a-f]{64}$')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_allocation_frozen", "strategy_capital_allocations",
        "(allocation_basis='PERCENTAGE_LEGACY' AND "
        " opening_allocation + approved_capital_transfers >= 0) OR "
        "allocation_basis='FIXED_AMOUNT'",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_allocation_active_evidence", "strategy_capital_allocations",
        "activation_state <> 'ACTIVE' OR (activated_at IS NOT NULL "
        "AND activation_journal_event_id IS NOT NULL AND "
        "((allocation_basis='PERCENTAGE_LEGACY' AND allocation_pct IS NOT NULL) OR "
        " (allocation_basis='FIXED_AMOUNT' AND allocation_pct IS NULL "
        "AND frozen_safety_buffer_pct IS NOT NULL AND capital_policy_hash IS NOT NULL)))",
        schema="public",
    )
    op.create_check_constraint(
        "ck_accounting_epoch_capital_adjustment", "accounting_epochs",
        "capital_adjustment_version >= 0 AND "
        "((capital_adjustment_version=0 AND capital_adjustment_hash IS NULL) OR "
        " (capital_adjustment_version>0 AND capital_adjustment_hash ~ '^[0-9a-f]{64}$'))",
        schema="public",
    )

    op.create_table(
        "strategy_entry_authority_evidence",
        sa.Column("order_event_id", sa.BigInteger(), primary_key=True),
        sa.Column("authority_epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("allocation_version", sa.BigInteger(), nullable=False),
        sa.Column("allocation_config_hash", sa.Text(), nullable=False),
        sa.Column("capital_adjustment_version", sa.BigInteger(), nullable=False),
        sa.Column("capital_adjustment_hash", sa.Text()),
        _amount("frozen_allocated_budget", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(
            ["order_event_id"], ["public.order_events.id"],
            name="fk_strategy_entry_authority_order_event", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["authority_epoch_id"], ["public.accounting_epochs.id"],
            name="fk_strategy_entry_authority_epoch", ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "allocation_version>0 AND allocation_config_hash~'^[0-9a-f]{64}$'",
            name="ck_strategy_entry_authority_allocation",
        ),
        sa.CheckConstraint(
            "capital_adjustment_version>=0 AND "
            "((capital_adjustment_version=0 AND capital_adjustment_hash IS NULL) OR "
            "(capital_adjustment_version>0 AND capital_adjustment_hash~'^[0-9a-f]{64}$'))",
            name="ck_strategy_entry_authority_adjustment",
        ),
        sa.CheckConstraint(
            "frozen_allocated_budget>=0",
            name="ck_strategy_entry_authority_budget",
        ),
        schema="public",
    )

    op.create_table(
        "capital_reservations",
        sa.Column(
            "reservation_id", postgresql.UUID(as_uuid=True), primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pool_key", sa.Text(), nullable=False),
        sa.Column("strategy_id", sa.Text(), nullable=False),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("position_side", sa.Text(), nullable=False),
        sa.Column("order_class", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("reservation_asset", sa.Text(), nullable=False),
        _amount("requested_quantity", nullable=False),
        _amount("approved_quantity", nullable=False),
        _amount("held_quantity", nullable=False, default="0"),
        _amount("committed_quantity", nullable=False, default="0"),
        _amount("risk_valuation_usdt", nullable=False),
        sa.Column("risk_valuation_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("client_order_id", sa.Text()),
        sa.Column("venue_order_id", sa.Text()),
        sa.Column("venue_fill_id", sa.Text()),
        sa.Column(
            "consumed_fill_evidence", postgresql.JSONB(), nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("binance_reflected_at", sa.DateTime(timezone=True)),
        sa.Column("lease_id", postgresql.UUID(as_uuid=True)),
        sa.Column("lease_fencing_generation", sa.BigInteger()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("block_reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["public.accounting_pools.id"],
            name="fk_capital_reservations_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_capital_reservations_epoch_pool", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "pool_id", "strategy_id", "request_id",
            name="uq_capital_reservations_request",
        ),
        sa.UniqueConstraint(
            "reservation_id", "pool_id", "epoch_id",
            name="uq_capital_reservations_domain",
        ),
        sa.CheckConstraint(
            "state IN ('HELD','SUBMITTING','SUBMITTED','PARTIALLY_FILLED',"
            "'FILLED','RELEASE_PENDING','RELEASED','EXPIRED_BLOCKED')",
            name="ck_capital_reservations_state",
        ),
        sa.CheckConstraint(
            "position_side IN ('LONG','SHORT','BOTH') AND side IN ('BUY','SELL')",
            name="ck_capital_reservations_side",
        ),
        sa.CheckConstraint(
            "order_class IN ('ENTRY_INCREASE','EXIT_REDUCE','SPOT_SELL')",
            name="ck_capital_reservations_order_class",
        ),
        sa.CheckConstraint(
            "requested_quantity>0 AND approved_quantity>0 "
            "AND held_quantity>=0 AND committed_quantity>=0 "
            "AND held_quantity+committed_quantity<=approved_quantity "
            "AND risk_valuation_usdt>=0",
            name="ck_capital_reservations_quantities",
        ),
        sa.CheckConstraint(
            "(lease_id IS NULL AND lease_fencing_generation IS NULL) OR "
            "(lease_id IS NOT NULL AND lease_fencing_generation>0)",
            name="ck_capital_reservations_lease_fence",
        ),
        schema="public",
    )
    op.create_table(
        "symbol_risk_configuration_leases",
        sa.Column(
            "lease_id", postgresql.UUID(as_uuid=True), primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pool_key", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("owner_strategy_id", sa.Text(), nullable=False),
        sa.Column("owner_instance_id", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("fencing_generation", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mutation_kind", sa.Text()),
        sa.Column("mutation_plan", postgresql.JSONB()),
        sa.Column(
            "last_validated_step", sa.SmallInteger(), nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("recovery_reason", sa.Text()),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["public.accounting_pools.id"],
            name="fk_symbol_risk_leases_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_symbol_risk_leases_epoch_pool", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "pool_id", "instrument_id", "fencing_generation",
            name="uq_symbol_risk_leases_generation",
        ),
        sa.CheckConstraint(
            "state IN ('HELD','MUTATING','RECOVERY_REQUIRED','RELEASED')",
            name="ck_symbol_risk_leases_state",
        ),
        sa.CheckConstraint(
            "recovery_reason IS NULL OR ("
            "char_length(recovery_reason) BETWEEN 1 AND 256 "
            "AND recovery_reason ~ '[^[:space:]]' "
            "AND recovery_reason !~ '^[[:space:]]' "
            "AND recovery_reason !~ '[[:space:]]$')",
            name="ck_symbol_risk_leases_recovery_reason",
        ),
        sa.CheckConstraint("fencing_generation>0", name="ck_symbol_risk_leases_fence"),
        sa.CheckConstraint(
            "last_validated_step BETWEEN 0 AND 2",
            name="ck_symbol_risk_leases_validated_step",
        ),
        schema="public",
    )
    op.create_index(
        "uq_symbol_risk_leases_active", "symbol_risk_configuration_leases",
        [sa.text("lower(pool_key)"), sa.text("upper(instrument_id)")],
        unique=True,
        postgresql_where=sa.text("state <> 'RELEASED'"), schema="public",
    )
    op.create_index(
        "idx_capital_reservations_active", "capital_reservations",
        ["pool_id", "epoch_id", "strategy_id"],
        postgresql_where=sa.text("state <> 'RELEASED'"), schema="public",
    )
    op.create_index(
        "idx_capital_reservations_lifecycle_identity", "capital_reservations",
        ["instrument_id", "client_order_id"], schema="public",
    )
    op.create_foreign_key(
        "fk_capital_reservations_lease",
        "capital_reservations", "symbol_risk_configuration_leases",
        ["lease_id"], ["lease_id"], source_schema="public",
        referent_schema="public", ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_strategy_instrument_claims_reservation",
        "strategy_instrument_claims", "capital_reservations",
        ["reservation_id"], ["reservation_id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_capital_reservations_claim",
        "capital_reservations", "strategy_instrument_claims",
        ["claim_id"], ["claim_id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
        deferrable=True, initially="DEFERRED",
    )

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.lock_accounting_pool_epoch(
    p_pool_id uuid, p_epoch_id uuid
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF p_pool_id IS NULL OR p_epoch_id IS NULL OR NOT EXISTS (
        SELECT 1 FROM public.accounting_epochs
         WHERE id=p_epoch_id AND pool_id=p_pool_id
    ) THEN
        RAISE EXCEPTION 'pool/epoch lock domain is invalid' USING ERRCODE='23503';
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
        p_pool_id::text || E'\x1f' || p_epoch_id::text, 0
    ));
END
$function$;
ALTER FUNCTION public.lock_accounting_pool_epoch(uuid,uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.lock_accounting_pool_epoch(uuid,uuid) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.protect_capital_reservation_claim_association()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF NEW.claim_id IS DISTINCT FROM OLD.claim_id THEN
        RAISE EXCEPTION 'capital reservation claim association is immutable'
            USING ERRCODE='55000';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_capital_reservation_claim_association()
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_capital_reservation_claim_association()
 FROM PUBLIC;
CREATE TRIGGER trg_protect_capital_reservation_claim_association
BEFORE UPDATE OF claim_id ON public.capital_reservations
FOR EACH ROW EXECUTE FUNCTION public.protect_capital_reservation_claim_association();

CREATE OR REPLACE FUNCTION public.validate_capital_reservation_claim_association()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF NOT EXISTS(
        SELECT 1
          FROM public.strategy_instrument_claims c
          JOIN public.accounting_pools p ON p.id=NEW.pool_id
         WHERE c.claim_id=NEW.claim_id
           AND c.epoch_id=NEW.epoch_id
           AND lower(c.pool_key)=lower(NEW.pool_key)
           AND lower(p.pool_key)=lower(NEW.pool_key)
           AND c.strategy_id=NEW.strategy_id
           AND upper(c.instrument_id)=upper(NEW.instrument_id)
           AND c.position_side=NEW.position_side
           AND lower(c.account_type)=lower(p.pool_kind)
    ) THEN
        RAISE EXCEPTION 'capital reservation claim association domain is invalid'
            USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END
$function$;
ALTER FUNCTION public.validate_capital_reservation_claim_association()
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_capital_reservation_claim_association()
 FROM PUBLIC;
CREATE CONSTRAINT TRIGGER trg_validate_capital_reservation_claim_association
AFTER INSERT OR UPDATE ON public.capital_reservations
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION public.validate_capital_reservation_claim_association();

CREATE OR REPLACE FUNCTION public.lock_accounting_economic_insert()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF NEW.epoch_id IS NOT NULL THEN
        PERFORM public.lock_accounting_pool_epoch(NEW.pool_id,NEW.epoch_id);
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.lock_accounting_economic_insert() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.lock_accounting_economic_insert() FROM PUBLIC;
CREATE TRIGGER trg_lock_venue_account_event_pool_epoch
BEFORE INSERT ON public.venue_account_events
FOR EACH ROW EXECUTE FUNCTION public.lock_accounting_economic_insert();
CREATE TRIGGER trg_lock_accounting_journal_pool_epoch
BEFORE INSERT ON public.accounting_journal_events
FOR EACH ROW EXECUTE FUNCTION public.lock_accounting_economic_insert();
CREATE TRIGGER trg_lock_reconciliation_pool_epoch
BEFORE INSERT OR UPDATE ON public.account_reconciliation_runs
FOR EACH ROW EXECUTE FUNCTION public.lock_accounting_economic_insert();
-- The journal trigger is the shared serialization point for every protected
-- append_accounting_journal_event, append_strategy_attribution_event, and
-- append_attributed_event_compensation_pair insertion path.

ALTER FUNCTION public.append_accounting_journal_event(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb)
 RENAME TO append_accounting_journal_event_016_inner;
ALTER FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb)
 RENAME TO append_strategy_attribution_event_016_inner;
ALTER FUNCTION public.append_attributed_event_compensation_pair(
 uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb)
 RENAME TO append_attributed_event_compensation_pair_016_inner;

CREATE FUNCTION public.append_accounting_journal_event(
 p_epoch_id uuid,p_source_event_id bigint,p_event_type text,p_currency text,
 p_asset text,p_amount numeric,p_idempotency_key text,p_compensates_event_id uuid,
 p_event_time timestamptz,p_postings jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE v_pool_id uuid;
BEGIN
 SELECT pool_id INTO v_pool_id FROM public.accounting_epochs WHERE id=p_epoch_id;
 PERFORM public.lock_accounting_pool_epoch(v_pool_id,p_epoch_id);
 RETURN public.append_accounting_journal_event_016_inner(
  p_epoch_id,p_source_event_id,p_event_type,p_currency,p_asset,p_amount,
  p_idempotency_key,p_compensates_event_id,p_event_time,p_postings);
END
$function$;
ALTER FUNCTION public.append_accounting_journal_event(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.append_accounting_journal_event_016_inner(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb) FROM PUBLIC,accounting_ingest;
REVOKE ALL ON FUNCTION public.append_accounting_journal_event(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.append_accounting_journal_event(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb) TO accounting_ingest;

CREATE FUNCTION public.append_strategy_attribution_event(
 p_epoch_id uuid,p_reclassifies_event_id uuid,p_idempotency_key text,p_postings jsonb)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE v_pool_id uuid;
BEGIN
 SELECT pool_id INTO v_pool_id FROM public.accounting_epochs WHERE id=p_epoch_id;
 PERFORM public.lock_accounting_pool_epoch(v_pool_id,p_epoch_id);
 RETURN public.append_strategy_attribution_event_016_inner(
  p_epoch_id,p_reclassifies_event_id,p_idempotency_key,p_postings);
END
$function$;
ALTER FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.append_strategy_attribution_event_016_inner(uuid,uuid,text,jsonb)
 FROM PUBLIC,accounting_ingest;
REVOKE ALL ON FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb)
 TO accounting_ingest;

CREATE FUNCTION public.append_attributed_event_compensation_pair(
 p_epoch_id uuid,p_reclassification_idempotency_key text,
 p_original_idempotency_key text,p_inverse_idempotency_key text,
 p_inverse_event_time timestamptz,p_inverse_postings jsonb,
 p_root_idempotency_key text,p_root_event_time timestamptz,p_root_postings jsonb)
RETURNS TABLE(inverse_event_id uuid,root_event_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE v_pool_id uuid;
BEGIN
 SELECT pool_id INTO v_pool_id FROM public.accounting_epochs WHERE id=p_epoch_id;
 PERFORM public.lock_accounting_pool_epoch(v_pool_id,p_epoch_id);
 RETURN QUERY SELECT * FROM public.append_attributed_event_compensation_pair_016_inner(
  p_epoch_id,p_reclassification_idempotency_key,p_original_idempotency_key,
  p_inverse_idempotency_key,p_inverse_event_time,p_inverse_postings,
  p_root_idempotency_key,p_root_event_time,p_root_postings);
END
$function$;
ALTER FUNCTION public.append_attributed_event_compensation_pair(
 uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.append_attributed_event_compensation_pair_016_inner(
 uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb) FROM PUBLIC,accounting_ingest;
REVOKE ALL ON FUNCTION public.append_attributed_event_compensation_pair(
 uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.append_attributed_event_compensation_pair(
 uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb) TO accounting_ingest;

CREATE OR REPLACE FUNCTION public.validate_claim_reservation_domain()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE reservation public.capital_reservations%ROWTYPE;
BEGIN
 IF NEW.reservation_id IS NULL THEN RETURN NEW; END IF;
 SELECT * INTO reservation FROM public.capital_reservations
  WHERE reservation_id=NEW.reservation_id;
 IF NOT FOUND OR reservation.epoch_id IS DISTINCT FROM NEW.epoch_id
    OR lower(reservation.pool_key) IS DISTINCT FROM lower(NEW.pool_key)
    OR reservation.strategy_id IS DISTINCT FROM NEW.strategy_id
    OR upper(reservation.instrument_id) IS DISTINCT FROM upper(NEW.instrument_id)
    OR reservation.position_side IS DISTINCT FROM NEW.position_side THEN
  RAISE EXCEPTION 'claim reservation differs from pool/epoch/owner/instrument/side domain'
   USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_claim_reservation_domain() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_claim_reservation_domain() FROM PUBLIC;
CREATE TRIGGER trg_validate_claim_reservation_domain
BEFORE INSERT OR UPDATE OF reservation_id ON public.strategy_instrument_claims
FOR EACH ROW EXECUTE FUNCTION public.validate_claim_reservation_domain();

CREATE OR REPLACE FUNCTION public.canonical_capital_target_vector(
    p_capital_version bigint, p_capital_hash text, p_targets jsonb
) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE canonical_targets jsonb; canonical_text text; computed_hash text;
BEGIN
    IF p_capital_version IS NULL OR p_capital_version<=0
       OR p_capital_hash !~ '^[0-9a-f]{64}$'
       OR jsonb_typeof(p_targets)<>'array'
       OR jsonb_array_length(p_targets)=0
       OR jsonb_array_length(p_targets)>256 THEN
        RAISE EXCEPTION 'capital target vector shape is invalid' USING ERRCODE='23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_catalog.jsonb_array_elements(p_targets) AS item
         WHERE jsonb_typeof(item)<>'object'
            OR (SELECT pg_catalog.array_agg(key ORDER BY key)
                  FROM pg_catalog.jsonb_object_keys(item) AS key)
               IS DISTINCT FROM ARRAY['strategy_id','target_realized_wallet']::text[]
            OR jsonb_typeof(item->'strategy_id')<>'string'
            OR jsonb_typeof(item->'target_realized_wallet')<>'string'
            OR item->>'strategy_id' !~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'
            OR item->>'target_realized_wallet' !~ '^(0|[1-9][0-9]*)\.[0-9]{3}$'
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.jsonb_array_elements(p_targets) AS item
         GROUP BY item->>'strategy_id' HAVING count(*)<>1
    ) THEN
        RAISE EXCEPTION 'capital target rows are not canonical' USING ERRCODE='23514';
    END IF;
    SELECT pg_catalog.jsonb_agg(item ORDER BY (item->>'strategy_id') COLLATE "C")
      INTO canonical_targets FROM pg_catalog.jsonb_array_elements(p_targets) AS item;
    IF canonical_targets IS DISTINCT FROM p_targets THEN
        RAISE EXCEPTION 'capital targets are not in canonical order' USING ERRCODE='23514';
    END IF;
    SELECT '{"capital_version":'||p_capital_version::text||',"targets":['||
           pg_catalog.string_agg(
             '{"strategy_id":'||pg_catalog.to_json(item->>'strategy_id')::text||
             ',"target_realized_wallet":'||
             pg_catalog.to_json(item->>'target_realized_wallet')::text||'}',
             ',' ORDER BY (item->>'strategy_id') COLLATE "C")||']}'
      INTO canonical_text FROM pg_catalog.jsonb_array_elements(canonical_targets) AS item;
    computed_hash := pg_catalog.encode(public.digest(
        pg_catalog.convert_to(canonical_text,'UTF8'),'sha256'),'hex');
    IF computed_hash IS DISTINCT FROM p_capital_hash THEN
        RAISE EXCEPTION 'capital target hash mismatch' USING ERRCODE='23514';
    END IF;
    RETURN pg_catalog.jsonb_build_object(
        'capital_version',p_capital_version,'capital_hash',computed_hash,
        'targets',canonical_targets
    );
END
$function$;
ALTER FUNCTION public.canonical_capital_target_vector(bigint,text,jsonb)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.canonical_capital_target_vector(bigint,text,jsonb)
    FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.create_fixed_accounting_reset_preview(
 p_pool_id uuid,p_payload_hash text,p_source_hash text,p_operator_identity text,
 p_token_hash text,p_expires_at timestamptz,p_audit_payload jsonb
) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE pool_asset text; preview_id uuid; vector jsonb; preview_reason text;
BEGIN
 SELECT asset INTO pool_asset FROM public.accounting_pools WHERE id=p_pool_id;
 preview_reason:=p_audit_payload->>'reason';
 IF NOT FOUND OR p_expires_at IS NULL OR NOT isfinite(p_expires_at)
    OR p_expires_at<=clock_timestamp()
    OR p_expires_at>clock_timestamp()+interval '15 minutes'
    OR jsonb_typeof(p_audit_payload->'reason') IS DISTINCT FROM 'string'
    OR preview_reason IS NULL OR preview_reason<>btrim(preview_reason)
    OR octet_length(preview_reason) NOT BETWEEN 1 AND 256 THEN
  RAISE EXCEPTION 'fixed reset preview requires a finite bounded expiry and canonical reason'
   USING ERRCODE='23514';
 END IF;
 vector:=public.canonical_capital_target_vector(
   (p_audit_payload->>'capital_version')::bigint,
   p_audit_payload->>'capital_hash',p_audit_payload->'targets');
 INSERT INTO public.account_reconciliation_runs(
  pool_id,operation_kind,status,currency,asset,lifecycle_state,
  preview_payload_hash,preview_source_hash,operator_identity,
  preview_token_hash,expires_at,reset_allocation_config)
 VALUES(p_pool_id,'RESET_PREVIEW','RECONSTRUCTING',pool_asset,pool_asset,
  'PREVIEWED',p_payload_hash,p_source_hash,p_operator_identity,p_token_hash,
  p_expires_at,vector||jsonb_build_object(
   'allocation_basis','FIXED_AMOUNT','reason',preview_reason))
 RETURNING id INTO preview_id;
 INSERT INTO public.nui_audit_log(source,actor,action,payload,result,detail)
 VALUES('accounting_manager',p_operator_identity,'accounting_reset_previewed',
   p_audit_payload::text,'previewed',preview_id::text);
 RETURN preview_id;
END
$function$;
ALTER FUNCTION public.create_fixed_accounting_reset_preview(
 uuid,text,text,text,text,timestamptz,jsonb
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.create_fixed_accounting_reset_preview(
 uuid,text,text,text,text,timestamptz,jsonb
) FROM PUBLIC,strategy_user,accounting_coordinator;

CREATE OR REPLACE FUNCTION public.activate_fixed_accounting_reset(
 p_preview_id uuid,p_operator_identity text,p_token_hash text,
 p_source_hash text,p_credential_fingerprint text,
 p_source_event_time timestamptz,p_fetched_at timestamptz,
 p_account_mode text,p_position_mode text,p_baseline_amount numeric,
 p_asset text,p_spot_usdt_free numeric,p_spot_usdt_locked numeric,
 p_inventory jsonb,p_signed_balances jsonb,p_symbol_universe jsonb,
 p_source_payload jsonb,p_audit_payload jsonb,
 p_capital_version bigint,p_capital_hash text,p_targets jsonb
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE result jsonb; target_pool public.accounting_pools%ROWTYPE;
 candidate_epoch uuid; vector jsonb; control_config jsonb; target jsonb;
 target_total numeric; opening numeric; activation_event_id uuid;
 inventory_item jsonb; inventory_asset text; inventory_amount numeric;
 preview_pool_id uuid; preview_pool_key text; policy_by_strategy jsonb:='{}'::jsonb;
 policy_min_at timestamptz; policy_max_at timestamptz; policy_row_count bigint;
 policy_pool text; policy_allocation_pct text; policy_compounding text;
 policy_compounding_enabled text; policy_safety_text text; policy_sizing_basis text;
 policy_slicing_mode text; policy_slicing_fraction text; policy_hash text;
 policy_canonical text; computed_policy_hash text; policy_safety_pct numeric;
BEGIN
 vector:=public.canonical_capital_target_vector(
   p_capital_version,p_capital_hash,p_targets);
 SELECT reset_allocation_config,pool_id INTO control_config,preview_pool_id
  FROM public.account_reconciliation_runs
  WHERE id=p_preview_id AND operation_kind='RESET_PREVIEW'
    AND lifecycle_state='EXECUTING' FOR UPDATE;
 IF NOT FOUND OR (control_config-'reason') IS DISTINCT FROM
    vector||jsonb_build_object('allocation_basis','FIXED_AMOUNT')
    OR p_audit_payload->>'capital_version' IS DISTINCT FROM p_capital_version::text
    OR p_audit_payload->>'capital_hash' IS DISTINCT FROM p_capital_hash
    OR p_audit_payload->'targets' IS DISTINCT FROM p_targets THEN
  RAISE EXCEPTION 'fixed reset vector differs from preview authority' USING ERRCODE='40001';
 END IF;
 IF jsonb_typeof(p_audit_payload->'reason') IS DISTINCT FROM 'string'
    OR p_audit_payload->>'reason' IS NULL
    OR p_audit_payload->>'reason'<>btrim(p_audit_payload->>'reason')
    OR octet_length(p_audit_payload->>'reason') NOT BETWEEN 1 AND 256
    OR control_config->>'reason' IS DISTINCT FROM p_audit_payload->>'reason' THEN
  RAISE EXCEPTION 'fixed reset reason differs from preview authority' USING ERRCODE='40001';
 END IF;
 SELECT sum((item->>'target_realized_wallet')::numeric) INTO target_total
  FROM jsonb_array_elements(p_targets) item;
 IF target_total>p_baseline_amount THEN
 RAISE EXCEPTION 'fixed reset target total exceeds signed baseline' USING ERRCODE='23514';
 END IF;
 SELECT pool_key INTO preview_pool_key FROM public.accounting_pools
  WHERE id=preview_pool_id;
 FOR target IN SELECT item FROM jsonb_array_elements(p_targets) item
  ORDER BY (item->>'strategy_id') COLLATE "C" LOOP
  PERFORM 1 FROM public.metadata
   WHERE strategy_id=target->>'strategy_id' AND key IN(
    'config_capital_pool','config_capital_allocation_pct',
    'config_capital_compounding','config_capital_compounding_enabled',
    'config_capital_safety_buffer_pct','config_capital_sizing_basis',
    'config_capital_slicing_mode','config_capital_slicing_fraction',
    'config_capital_policy_hash')
   ORDER BY key FOR SHARE;
  SELECT count(*),min(updated_at),max(updated_at),
   max(value) FILTER(WHERE key='config_capital_pool'),
   max(value) FILTER(WHERE key='config_capital_allocation_pct'),
   max(value) FILTER(WHERE key='config_capital_compounding'),
   max(value) FILTER(WHERE key='config_capital_compounding_enabled'),
   max(value) FILTER(WHERE key='config_capital_safety_buffer_pct'),
   max(value) FILTER(WHERE key='config_capital_sizing_basis'),
   max(value) FILTER(WHERE key='config_capital_slicing_mode'),
   max(value) FILTER(WHERE key='config_capital_slicing_fraction'),
   max(value) FILTER(WHERE key='config_capital_policy_hash')
  INTO policy_row_count,policy_min_at,policy_max_at,policy_pool,
   policy_allocation_pct,policy_compounding,policy_compounding_enabled,
   policy_safety_text,policy_sizing_basis,policy_slicing_mode,
   policy_slicing_fraction,policy_hash
  FROM public.metadata WHERE strategy_id=target->>'strategy_id' AND key IN(
    'config_capital_pool','config_capital_allocation_pct',
    'config_capital_compounding','config_capital_compounding_enabled',
    'config_capital_safety_buffer_pct','config_capital_sizing_basis',
    'config_capital_slicing_mode','config_capital_slicing_fraction',
    'config_capital_policy_hash');
  IF policy_row_count<>9 OR policy_min_at IS DISTINCT FROM policy_max_at
     OR policy_max_at<clock_timestamp()-interval '15 minutes'
     OR policy_max_at>clock_timestamp()+interval '1 second'
     OR policy_pool IS DISTINCT FROM preview_pool_key
     OR policy_allocation_pct IS DISTINCT FROM ''
     OR policy_compounding IS DISTINCT FROM 'realized_only'
     OR policy_compounding_enabled IS DISTINCT FROM 'false'
     OR policy_safety_text !~ '^(0|[1-9][0-9]{0,2})(\.[0-9]{1,6})?$'
     OR policy_sizing_basis IS DISTINCT FROM 'realized_wallet'
     OR policy_slicing_mode NOT IN(
       'equal_max_open_trade_fraction','signal_weighted','fixed_fraction')
     OR (policy_slicing_mode='fixed_fraction' AND
         policy_slicing_fraction !~ '^0\.[0-9]*[1-9][0-9]*$')
     OR (policy_slicing_mode<>'fixed_fraction' AND
         policy_slicing_fraction IS DISTINCT FROM '')
     OR policy_hash !~ '^[0-9a-f]{64}$' THEN
   RAISE EXCEPTION 'fixed reset requires canonical recent strategy capital metadata'
    USING ERRCODE='23514';
  END IF;
  policy_safety_pct:=policy_safety_text::numeric;
  IF policy_safety_pct<0 OR policy_safety_pct>100 THEN
   RAISE EXCEPTION 'fixed reset strategy safety buffer is outside 0..100'
    USING ERRCODE='23514';
  END IF;
  policy_canonical:='{"allocation_pct"'||chr(58)||'null,"compounding":"realized_only",'||
   '"compounding_enabled"'||chr(58)||'false,"pool":'||to_json(policy_pool)::text||
   ',"safety_buffer_pct":'||to_json(policy_safety_text)::text||
   ',"sizing_basis":"realized_wallet","slicing":{"fraction":'||
   CASE WHEN policy_slicing_fraction='' THEN 'null'
        ELSE to_json(policy_slicing_fraction)::text END||
   ',"mode":'||to_json(policy_slicing_mode)::text||'}}';
  computed_policy_hash:=encode(digest(convert_to(policy_canonical,'UTF8'),'sha256'),'hex');
  IF computed_policy_hash IS DISTINCT FROM policy_hash THEN
   RAISE EXCEPTION 'fixed reset capital policy metadata hash mismatch'
    USING ERRCODE='23514';
  END IF;
  policy_by_strategy:=policy_by_strategy||jsonb_build_object(
   target->>'strategy_id',jsonb_build_object(
    'frozen_safety_buffer_pct',policy_safety_text,
    'capital_policy_hash',policy_hash,'metadata_at',policy_max_at));
 END LOOP;
 result:=public.activate_accounting_reset(
   p_preview_id,p_operator_identity,p_token_hash,p_source_hash,
   p_credential_fingerprint,p_source_event_time,p_fetched_at,p_account_mode,
   p_position_mode,p_baseline_amount,p_asset,p_spot_usdt_free,p_spot_usdt_locked,
   p_inventory,p_signed_balances,p_symbol_universe,p_source_payload,p_audit_payload);
 candidate_epoch:=(result->>'epoch_id')::uuid;
 SELECT p.* INTO target_pool FROM public.accounting_pools p
  JOIN public.accounting_epochs e ON e.pool_id=p.id
  WHERE e.id=candidate_epoch AND e.state='ACTIVE' FOR UPDATE OF p;
 IF NOT FOUND THEN RAISE EXCEPTION 'fixed reset candidate is not active' USING ERRCODE='40001'; END IF;
 PERFORM public.lock_accounting_pool_epoch(target_pool.id,candidate_epoch);
 UPDATE public.accounting_epochs SET allocation_config_hash=p_capital_hash,
  capital_adjustment_version=0,capital_adjustment_hash=NULL,
  tie_out_evidence=COALESCE(tie_out_evidence,'{}'::jsonb)||jsonb_build_object(
    'allocation_basis','FIXED_AMOUNT','capital_version',p_capital_version,
    'allocation_config_hash',p_capital_hash,'opening_total',target_total::text,
    'capital_risk_policy',jsonb_build_object(
      'freshness_max_age_ms',30000,
      'metadata_max_age_ms',900000,
      'house_reserve_floor',(p_baseline_amount-target_total)::text,
      'pool_safety_buffer','0.000'))
  WHERE id=candidate_epoch AND allocation_config_hash IS NULL;
 IF NOT FOUND THEN RAISE EXCEPTION 'fixed reset opening authority already initialized' USING ERRCODE='40001'; END IF;
 PERFORM public.append_accounting_journal_event(
  candidate_epoch,NULL,'CAPITAL_TRANSFER',target_pool.asset,p_asset,0,
  'reset-reserve:'||p_preview_id::text,NULL,p_source_event_time,
  jsonb_build_array(
   jsonb_build_object('currency',target_pool.asset,'asset',p_asset,
    'account_scope','HOUSE','account_key','HOUSE/UNATTRIBUTED',
    'component','CAPITAL_TRANSFER','amount',(-p_baseline_amount)::text),
   jsonb_build_object('currency',target_pool.asset,'asset',p_asset,
    'account_scope','HOUSE','account_key','HOUSE/RESERVE',
    'component','CAPITAL_TRANSFER','amount',p_baseline_amount::text)));
 PERFORM set_config('nt.accounting_reset_allocation_activation','on',true);
 FOR inventory_item IN SELECT item FROM jsonb_array_elements(p_inventory) item
  ORDER BY item->>'asset' LOOP
  inventory_asset:=inventory_item->>'asset';
  inventory_amount:=(inventory_item->>'amount')::numeric;
  PERFORM public.append_accounting_journal_event(
   candidate_epoch,NULL,'CAPITAL_TRANSFER',target_pool.asset,inventory_asset,0,
   'reset-unallocated-inventory:'||p_preview_id::text||':'||inventory_asset,
   NULL,p_source_event_time,jsonb_build_array(
    jsonb_build_object('currency',target_pool.asset,'asset',inventory_asset,
     'account_scope','HOUSE','account_key','HOUSE/INVENTORY:'||inventory_asset,
     'component','CAPITAL_TRANSFER','amount',(-inventory_amount)::text),
    jsonb_build_object('currency',target_pool.asset,'asset',inventory_asset,
     'account_scope','HOUSE','account_key','HOUSE/UNALLOCATED_ASSETS',
     'component','CAPITAL_TRANSFER','amount',inventory_amount::text)));
 END LOOP;
 FOR target IN SELECT item FROM jsonb_array_elements(p_targets) item
  ORDER BY (item->>'strategy_id') COLLATE "C" LOOP
  opening:=(target->>'target_realized_wallet')::numeric;
  activation_event_id:=public.append_accounting_journal_event(
   candidate_epoch,NULL,'OPENING_ALLOCATION',target_pool.asset,p_asset,0,
   'reset-allocation:'||p_preview_id::text||':'||(target->>'strategy_id'),
   NULL,p_source_event_time,jsonb_build_array(
    jsonb_build_object('currency',target_pool.asset,'asset',p_asset,
     'account_scope','STRATEGY','account_key',target->>'strategy_id',
     'component','OPENING_ALLOCATION','amount',opening::text),
    jsonb_build_object('currency',target_pool.asset,'asset',p_asset,
     'account_scope','HOUSE','account_key','HOUSE/RESERVE',
     'component','OPENING_ALLOCATION','amount',(-opening)::text)));
  INSERT INTO public.strategy_capital_allocations(
   pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,
   allocation_config_hash,allocation_basis,activation_state,
   activation_journal_event_id,opening_allocation,approved_capital_transfers,
   frozen_safety_buffer_pct,capital_policy_hash,
   effective_at,activated_at,actor,reason,audit_identity)
  VALUES(target_pool.id,candidate_epoch,target_pool.pool_key,target->>'strategy_id',
   NULL,p_capital_version,p_capital_hash,'FIXED_AMOUNT','ACTIVE',activation_event_id,
   opening,0,(policy_by_strategy->(target->>'strategy_id')->>'frozen_safety_buffer_pct')::numeric,
   policy_by_strategy->(target->>'strategy_id')->>'capital_policy_hash',
   p_source_event_time,clock_timestamp(),p_operator_identity,
   'explicit signed Binance fixed opening allocation',
   'fixed-reset:'||p_preview_id::text||':'||(target->>'strategy_id'));
 END LOOP;
 IF (SELECT COALESCE(sum(amount),0) FROM public.accounting_postings
      WHERE epoch_id=candidate_epoch AND account_scope='HOUSE'
        AND account_key='HOUSE/UNATTRIBUTED' AND asset=p_asset)<>0
    OR (SELECT COALESCE(sum(amount),0) FROM public.accounting_postings
      WHERE epoch_id=candidate_epoch AND account_scope='HOUSE'
        AND account_key='HOUSE/RESERVE' AND asset=p_asset)<0 THEN
  RAISE EXCEPTION 'fixed reset conservation or HOUSE reserve invariant failed' USING ERRCODE='23514';
 END IF;
 RETURN result||jsonb_build_object('allocation_basis','FIXED_AMOUNT',
   'capital_version',p_capital_version,'capital_hash',p_capital_hash);
END
$function$;
ALTER FUNCTION public.activate_fixed_accounting_reset(
 uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
 numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.activate_fixed_accounting_reset(
 uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
 numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) FROM PUBLIC,strategy_user,accounting_manager,accounting_coordinator;
REVOKE EXECUTE ON FUNCTION public.activate_accounting_reset(
 uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
 numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) FROM accounting_reset_intent;
GRANT EXECUTE ON FUNCTION public.activate_fixed_accounting_reset(
 uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
 numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) TO accounting_reset_intent;
GRANT EXECUTE ON FUNCTION public.create_fixed_accounting_reset_preview(
 uuid,text,text,text,text,timestamptz,jsonb
) TO accounting_manager;
""")

    op.drop_constraint(
        "ck_account_reconciliation_operation", "account_reconciliation_runs",
        schema="public", type_="check",
    )
    op.drop_constraint(
        "ck_account_reconciliation_operation_shape", "account_reconciliation_runs",
        schema="public", type_="check",
    )
    op.drop_constraint(
        "ck_account_reconciliation_preview_expiry", "account_reconciliation_runs",
        schema="public", type_="check",
    )
    op.create_check_constraint(
        "ck_account_reconciliation_operation", "account_reconciliation_runs",
        "operation_kind IN ('RECONCILIATION','RESET_PREVIEW','CAPITAL_ADJUSTMENT_PREVIEW')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_account_reconciliation_preview_expiry", "account_reconciliation_runs",
        "operation_kind NOT IN ('RESET_PREVIEW','CAPITAL_ADJUSTMENT_PREVIEW') OR "
        "(pg_catalog.isfinite(expires_at) AND expires_at>created_at "
        "AND expires_at<=created_at+interval '15 minutes')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_account_reconciliation_operation_shape", "account_reconciliation_runs",
        "(operation_kind='RESET_PREVIEW' AND epoch_id IS NULL "
        "AND source_snapshot_id IS NULL AND expected_amount IS NULL "
        "AND observed_amount IS NULL AND difference IS NULL "
        "AND source_fresh_at IS NULL AND evidence_watermark IS NULL "
        "AND entry_authorization_enabled=FALSE "
        "AND lifecycle_state IN ('PREVIEWED','EXECUTING','FAILED','SUCCEEDED') "
        "AND preview_payload_hash IS NOT NULL AND length(trim(preview_payload_hash))>0 "
        "AND preview_source_hash IS NOT NULL AND length(trim(preview_source_hash))>0 "
        "AND operator_identity IS NOT NULL AND length(trim(operator_identity))>0 "
        "AND preview_token_hash IS NOT NULL AND length(trim(preview_token_hash))>0 "
        "AND expires_at IS NOT NULL AND capital_adjustment_control IS NULL "
        "AND ((lifecycle_state='PREVIEWED' AND consumed_at IS NULL) OR "
        "(lifecycle_state IN ('EXECUTING','FAILED','SUCCEEDED') "
        "AND consumed_at IS NOT NULL))) OR "
        "(operation_kind='RECONCILIATION' AND epoch_id IS NOT NULL "
        "AND source_snapshot_id IS NOT NULL AND expected_amount IS NOT NULL "
        "AND observed_amount IS NOT NULL AND difference=observed_amount-expected_amount "
        "AND source_fresh_at IS NOT NULL AND evidence_watermark IS NOT NULL "
        "AND lifecycle_state IS NULL AND preview_payload_hash IS NULL "
        "AND preview_source_hash IS NULL AND operator_identity IS NULL "
        "AND preview_token_hash IS NULL AND expires_at IS NULL AND consumed_at IS NULL "
        "AND reset_allocation_config IS NULL AND capital_adjustment_control IS NULL) OR "
        "(operation_kind='CAPITAL_ADJUSTMENT_PREVIEW' AND epoch_id IS NOT NULL "
        "AND source_snapshot_id IS NULL AND expected_amount IS NULL "
        "AND observed_amount IS NULL AND difference IS NULL "
        "AND source_fresh_at IS NULL AND evidence_watermark IS NULL "
        "AND entry_authorization_enabled=FALSE "
        "AND lifecycle_state IN ('PREVIEWED','EXECUTING','FAILED','SUCCEEDED') "
        "AND preview_payload_hash IS NULL AND preview_source_hash IS NULL "
        "AND operator_identity IS NOT NULL AND length(trim(operator_identity))>0 "
        "AND preview_token_hash IS NOT NULL AND length(trim(preview_token_hash))>0 "
        "AND expires_at IS NOT NULL AND reset_allocation_config IS NULL "
        "AND capital_adjustment_control IS NOT NULL "
        "AND ((lifecycle_state='PREVIEWED' AND consumed_at IS NULL) OR "
        "(lifecycle_state IN ('EXECUTING','FAILED','SUCCEEDED') "
        "AND consumed_at IS NOT NULL)))",
        schema="public",
    )

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.protect_account_reconciliation_run()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF TG_OP='DELETE' THEN
        RAISE EXCEPTION 'account reconciliation evidence is append-only' USING ERRCODE='55000';
    END IF;
    IF OLD.operation_kind IN ('RESET_PREVIEW','CAPITAL_ADJUSTMENT_PREVIEW')
       AND OLD.lifecycle_state='PREVIEWED' AND NEW.lifecycle_state='EXECUTING'
       AND OLD.consumed_at IS NULL AND NEW.consumed_at IS NOT NULL
       AND NEW.consumed_at<=OLD.expires_at
       AND (to_jsonb(NEW)-'lifecycle_state'-'consumed_at') IS NOT DISTINCT FROM
           (to_jsonb(OLD)-'lifecycle_state'-'consumed_at') THEN RETURN NEW;
    END IF;
    IF OLD.operation_kind IN ('RESET_PREVIEW','CAPITAL_ADJUSTMENT_PREVIEW')
       AND OLD.lifecycle_state='EXECUTING'
       AND NEW.lifecycle_state IN ('FAILED','SUCCEEDED')
       AND (to_jsonb(NEW)-'lifecycle_state') IS NOT DISTINCT FROM
           (to_jsonb(OLD)-'lifecycle_state') THEN RETURN NEW;
    END IF;
    RAISE EXCEPTION 'preview fields are immutable and lifecycle transitions are single-use'
        USING ERRCODE='55000';
END
$function$;
ALTER FUNCTION public.protect_account_reconciliation_run() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_account_reconciliation_run() FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.create_capital_adjustment_preview(
    p_pool_id uuid, p_operator_identity text, p_reason text, p_targets jsonb,
    p_token_hash text, p_expires_at timestamptz
) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE target_epoch public.accounting_epochs%ROWTYPE; target_pool public.accounting_pools%ROWTYPE;
        next_version bigint; next_hash text; vector jsonb; journal_watermark text;
        reconciliation_watermark text; preview_id uuid; target jsonb;
        opening_journal numeric; transfer_journal numeric; trading_contribution numeric;
        current_wallet numeric; requested_target numeric; delta numeric;
        house_balance numeric; transfer_total numeric:=0; house_reserve_floor numeric;
        reduction_eligibility jsonb; economics jsonb:='[]'::jsonb;
BEGIN
    IF p_operator_identity IS NULL OR p_operator_identity<>btrim(p_operator_identity)
       OR p_reason IS NULL OR p_reason<>btrim(p_reason) OR length(p_reason)>256
       OR p_token_hash !~ '^[0-9a-f]{64}$'
       OR jsonb_typeof(p_targets)<>'array'
       OR jsonb_array_length(p_targets) NOT BETWEEN 1 AND 256 THEN
        RAISE EXCEPTION 'capital adjustment preview identity is invalid' USING ERRCODE='23514';
    END IF;
    SELECT * INTO target_pool FROM public.accounting_pools WHERE id=p_pool_id;
    SELECT * INTO target_epoch FROM public.accounting_epochs
     WHERE pool_id=p_pool_id AND state='ACTIVE';
    IF NOT FOUND OR target_pool.eligibility_state<>'ELIGIBLE' THEN
        RAISE EXCEPTION 'capital adjustment requires ACTIVE ELIGIBLE epoch' USING ERRCODE='55000';
    END IF;
    PERFORM public.lock_accounting_pool_epoch(p_pool_id,target_epoch.id);
    SELECT * INTO target_epoch FROM public.accounting_epochs
     WHERE id=target_epoch.id AND pool_id=p_pool_id AND state='ACTIVE' FOR UPDATE;
    IF NOT FOUND OR target_pool.eligibility_state<>'ELIGIBLE' THEN
        RAISE EXCEPTION 'capital adjustment requires ACTIVE ELIGIBLE epoch' USING ERRCODE='55000';
    END IF;
    next_version := target_epoch.capital_adjustment_version+1;
    SELECT pg_catalog.encode(public.digest(pg_catalog.convert_to(
        '{"capital_version":'||next_version::text||',"targets":['||
        pg_catalog.string_agg(
          '{"strategy_id":'||pg_catalog.to_json(item->>'strategy_id')::text||
          ',"target_realized_wallet":'||pg_catalog.to_json(item->>'target_realized_wallet')::text||'}',
          ',' ORDER BY (item->>'strategy_id') COLLATE "C")||']}','UTF8'),'sha256'),'hex')
      INTO next_hash FROM pg_catalog.jsonb_array_elements(p_targets) AS item;
    vector := public.canonical_capital_target_vector(next_version,next_hash,p_targets);
    IF (SELECT count(*) FROM public.strategy_capital_allocations
         WHERE pool_id=p_pool_id AND epoch_id=target_epoch.id
           AND activation_state='ACTIVE' AND allocation_basis='FIXED_AMOUNT')
       <> jsonb_array_length(p_targets)
       OR EXISTS (
          (SELECT strategy_id FROM public.strategy_capital_allocations
            WHERE pool_id=p_pool_id AND epoch_id=target_epoch.id
              AND activation_state='ACTIVE' AND allocation_basis='FIXED_AMOUNT'
           EXCEPT SELECT item->>'strategy_id' FROM jsonb_array_elements(p_targets) item)
          UNION ALL
          (SELECT item->>'strategy_id' FROM jsonb_array_elements(p_targets) item
           EXCEPT SELECT strategy_id FROM public.strategy_capital_allocations
            WHERE pool_id=p_pool_id AND epoch_id=target_epoch.id
              AND activation_state='ACTIVE' AND allocation_basis='FIXED_AMOUNT')
       ) THEN
        RAISE EXCEPTION 'capital target vector must exactly match fixed roster' USING ERRCODE='23514';
    END IF;
    SELECT count(*)::text||':'||COALESCE(max(created_at)::text,'none') INTO journal_watermark
      FROM public.accounting_journal_events WHERE pool_id=p_pool_id AND epoch_id=target_epoch.id;
    SELECT COALESCE(max(created_at)::text,'none') INTO reconciliation_watermark
      FROM public.account_reconciliation_runs WHERE pool_id=p_pool_id
        AND epoch_id=target_epoch.id AND operation_kind='RECONCILIATION';
    SELECT COALESCE(sum(amount),0) INTO house_balance
      FROM public.accounting_postings WHERE pool_id=p_pool_id
       AND epoch_id=target_epoch.id AND account_scope='HOUSE'
       AND account_key='HOUSE/RESERVE' AND asset=target_pool.asset;
    IF target_epoch.tie_out_evidence->'capital_risk_policy'->>'house_reserve_floor'
         !~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$' THEN
      RAISE EXCEPTION 'frozen HOUSE reserve policy is missing or invalid'
        USING ERRCODE='23514';
    END IF;
    house_reserve_floor:=
      (target_epoch.tie_out_evidence->'capital_risk_policy'->>'house_reserve_floor')::numeric;
    FOR target IN SELECT item FROM jsonb_array_elements(p_targets) item
                  ORDER BY (item->>'strategy_id') COLLATE "C" LOOP
      SELECT COALESCE(sum(p.amount) FILTER(WHERE p.component='OPENING_ALLOCATION'),0),
             COALESCE(sum(p.amount) FILTER(WHERE p.component='CAPITAL_TRANSFER'),0),
             COALESCE(sum(p.amount) FILTER(WHERE p.component IN
               ('TRADE_REALIZED_PNL','COMMISSION','FUNDING')),0)
        INTO opening_journal,transfer_journal,trading_contribution
        FROM public.accounting_postings p
       WHERE p.pool_id=p_pool_id AND p.epoch_id=target_epoch.id
         AND p.account_scope='STRATEGY'
         AND p.account_key=target->>'strategy_id';
      current_wallet:=opening_journal+transfer_journal+trading_contribution;
      requested_target:=(target->>'target_realized_wallet')::numeric;
      delta:=requested_target-current_wallet;
      reduction_eligibility:=CASE WHEN delta<0 THEN
        public._strategy_reservation_eligibility(
          target_pool.pool_key,target->>'strategy_id',0) ELSE NULL END;
      transfer_total:=transfer_total+delta;
      economics:=economics||jsonb_build_array(jsonb_build_object(
        'strategy_id',target->>'strategy_id',
        'opening_allocation',opening_journal::text,
        'net_transfers',transfer_journal::text,
        'net_contributed_capital',(opening_journal+transfer_journal)::text,
        'trading_contribution',trading_contribution::text,
        'current_realized_wallet',current_wallet::text,
        'requested_target',requested_target::text,
        'computed_delta',delta::text,
        'strategy_free_capital',reduction_eligibility->>'max_deployable'));
    END LOOP;
    SELECT jsonb_agg(item||jsonb_build_object(
             'resulting_house',(house_balance-transfer_total)::text,
             'free_capital_check',CASE
               WHEN (item->>'computed_delta')::numeric>0 THEN
                 house_balance-transfer_total>=house_reserve_floor
               WHEN (item->>'computed_delta')::numeric<0 THEN
                 COALESCE((item->>'strategy_free_capital')::numeric,0)>=
                   -(item->>'computed_delta')::numeric
               ELSE true END)
             ORDER BY (item->>'strategy_id') COLLATE "C")
      INTO economics FROM jsonb_array_elements(economics) item;
    vector:=vector||jsonb_build_object(
      'operator_identity',p_operator_identity,'economics',economics);
    INSERT INTO public.account_reconciliation_runs(
      pool_id,epoch_id,operation_kind,status,currency,asset,
      entry_authorization_enabled,lifecycle_state,operator_identity,
      preview_token_hash,expires_at,capital_adjustment_control
    ) VALUES (
      p_pool_id,target_epoch.id,'CAPITAL_ADJUSTMENT_PREVIEW','RECONSTRUCTING',
      target_pool.asset,target_pool.asset,false,'PREVIEWED',p_operator_identity,
      p_token_hash,p_expires_at,vector||jsonb_build_object(
        'expected_version',target_epoch.capital_adjustment_version,
        'expected_hash',target_epoch.capital_adjustment_hash,
        'next_version',next_version,'journal_watermark',journal_watermark,
        'reconciliation_watermark',reconciliation_watermark,
        'evidence_watermark',reconciliation_watermark,'reason',p_reason)
    ) RETURNING id INTO preview_id;
    INSERT INTO public.nui_audit_log(source,actor,action,payload,result,detail)
    VALUES ('accounting_manager',p_operator_identity,'capital_adjustment_previewed',
            (vector||jsonb_build_object('reason',p_reason))::text,'previewed',preview_id::text);
    RETURN vector||jsonb_build_object(
      'preview_id',preview_id,'pool_id',p_pool_id,'epoch_id',target_epoch.id,
      'expected_version',target_epoch.capital_adjustment_version,
      'expected_hash',target_epoch.capital_adjustment_hash,
      'next_version',next_version,'reason',p_reason,'expires_at',p_expires_at);
END
$function$;
ALTER FUNCTION public.create_capital_adjustment_preview(uuid,text,text,jsonb,text,timestamptz)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.create_capital_adjustment_preview(uuid,text,text,jsonb,text,timestamptz)
 FROM PUBLIC,strategy_user,accounting_coordinator;

CREATE OR REPLACE FUNCTION public.execute_capital_adjustment(
    p_pool_id uuid, p_preview_id uuid, p_operator_identity text, p_token_hash text,
    p_reason text, p_targets jsonb
) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE control public.account_reconciliation_runs%ROWTYPE; epoch public.accounting_epochs%ROWTYPE;
        cfg jsonb; target jsonb; allocation public.strategy_capital_allocations%ROWTYPE;
        current_wallet numeric; opening_journal numeric; transfer_journal numeric;
        trading_contribution numeric; delta numeric;
        house_balance numeric; transfer_total numeric:=0; postings jsonb:='[]'::jsonb;
        event_id uuid; journal_watermark text; reconciliation_watermark text;
        identity text; reduction_eligibility jsonb; risk_policy jsonb;
        house_reserve_floor numeric;
BEGIN
    SELECT * INTO control FROM public.account_reconciliation_runs
     WHERE id=p_preview_id AND pool_id=p_pool_id
       AND operation_kind='CAPITAL_ADJUSTMENT_PREVIEW';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'capital adjustment preview is stale or unauthorized' USING ERRCODE='40001';
    END IF;
    PERFORM public.lock_accounting_pool_epoch(control.pool_id,control.epoch_id);
    SELECT * INTO control FROM public.account_reconciliation_runs
     WHERE id=p_preview_id AND pool_id=p_pool_id
       AND operation_kind='CAPITAL_ADJUSTMENT_PREVIEW' FOR UPDATE;
    cfg:=control.capital_adjustment_control;
    identity:='capital-adjustment:'||control.epoch_id::text||':'||
              (cfg->>'next_version')||':'||(cfg->>'capital_hash');
    IF FOUND AND control.lifecycle_state='SUCCEEDED'
       AND control.operator_identity IS NOT DISTINCT FROM p_operator_identity
       AND control.preview_token_hash IS NOT DISTINCT FROM p_token_hash
       AND cfg->>'reason' IS NOT DISTINCT FROM p_reason
       AND cfg->'targets' IS NOT DISTINCT FROM p_targets THEN
        SELECT id INTO event_id FROM public.accounting_journal_events
         WHERE pool_id=control.pool_id AND idempotency_key=identity;
        IF event_id IS NULL THEN
          RAISE EXCEPTION 'committed capital adjustment journal is missing'
           USING ERRCODE='55000';
        END IF;
        RETURN cfg||jsonb_build_object(
          'preview_id',p_preview_id,'journal_event_id',event_id,'replayed',true);
    END IF;
    IF NOT FOUND OR control.lifecycle_state<>'PREVIEWED'
       OR control.operator_identity IS DISTINCT FROM p_operator_identity
       OR control.preview_token_hash IS DISTINCT FROM p_token_hash
       OR control.expires_at<clock_timestamp() THEN
        RAISE EXCEPTION 'capital adjustment preview is stale or unauthorized' USING ERRCODE='40001';
    END IF;
    IF cfg->>'reason' IS DISTINCT FROM p_reason OR cfg->'targets' IS DISTINCT FROM p_targets THEN
        RAISE EXCEPTION 'capital adjustment request differs from preview' USING ERRCODE='40001';
    END IF;
    UPDATE public.account_reconciliation_runs SET lifecycle_state='EXECUTING',consumed_at=clock_timestamp()
     WHERE id=p_preview_id;
    SELECT * INTO epoch FROM public.accounting_epochs
     WHERE id=control.epoch_id AND pool_id=control.pool_id FOR UPDATE;
    identity:='capital-adjustment:'||epoch.id::text||':'||(cfg->>'next_version')||':'||(cfg->>'capital_hash');
    IF EXISTS (SELECT 1 FROM public.accounting_journal_events WHERE pool_id=control.pool_id
               AND idempotency_key=identity) THEN
        SELECT id INTO event_id FROM public.accounting_journal_events
         WHERE pool_id=control.pool_id AND idempotency_key=identity;
        UPDATE public.account_reconciliation_runs SET lifecycle_state='SUCCEEDED' WHERE id=p_preview_id;
        RETURN cfg||jsonb_build_object('preview_id',p_preview_id,'journal_event_id',event_id,'replayed',true);
    END IF;
    IF epoch.capital_adjustment_version IS DISTINCT FROM (cfg->>'expected_version')::bigint
       OR epoch.capital_adjustment_hash IS DISTINCT FROM cfg->>'expected_hash' THEN
        RAISE EXCEPTION 'capital adjustment version is stale' USING ERRCODE='40001';
    END IF;
    risk_policy:=epoch.tie_out_evidence->'capital_risk_policy';
    IF risk_policy IS NULL OR jsonb_typeof(risk_policy)<>'object'
       OR risk_policy->>'house_reserve_floor' !~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$' THEN
      RAISE EXCEPTION 'frozen HOUSE reserve policy is missing or invalid'
        USING ERRCODE='23514';
    END IF;
    house_reserve_floor:=(risk_policy->>'house_reserve_floor')::numeric;
    SELECT count(*)::text||':'||COALESCE(max(created_at)::text,'none') INTO journal_watermark
      FROM public.accounting_journal_events WHERE pool_id=control.pool_id AND epoch_id=control.epoch_id;
    SELECT COALESCE(max(created_at)::text,'none') INTO reconciliation_watermark
      FROM public.account_reconciliation_runs WHERE pool_id=control.pool_id
        AND epoch_id=control.epoch_id AND operation_kind='RECONCILIATION';
    IF journal_watermark IS DISTINCT FROM cfg->>'journal_watermark'
       OR reconciliation_watermark IS DISTINCT FROM cfg->>'reconciliation_watermark' THEN
        RAISE EXCEPTION 'capital adjustment watermark is stale' USING ERRCODE='40001';
    END IF;
    SELECT COALESCE(sum(amount),0) INTO house_balance FROM public.accounting_postings
     WHERE pool_id=control.pool_id AND epoch_id=control.epoch_id
       AND account_scope='HOUSE' AND account_key='HOUSE/RESERVE' AND asset=control.asset;
    IF house_balance<house_reserve_floor OR house_balance<0 THEN
      RAISE EXCEPTION 'HOUSE reserve is below its frozen minimum' USING ERRCODE='23514';
    END IF;
    FOR target IN SELECT item FROM jsonb_array_elements(p_targets) item
                  ORDER BY (item->>'strategy_id') COLLATE "C" LOOP
      SELECT * INTO allocation FROM public.strategy_capital_allocations
       WHERE pool_id=control.pool_id AND epoch_id=control.epoch_id
         AND strategy_id=target->>'strategy_id' AND activation_state='ACTIVE'
         AND allocation_basis='FIXED_AMOUNT' FOR UPDATE;
      SELECT COALESCE(sum(p.amount) FILTER (
               WHERE p.component='OPENING_ALLOCATION'),0),
             COALESCE(sum(p.amount) FILTER (
               WHERE p.component='CAPITAL_TRANSFER'),0),
             COALESCE(sum(p.amount) FILTER (WHERE p.component IN
               ('TRADE_REALIZED_PNL','COMMISSION','FUNDING')),0)
        INTO opening_journal,transfer_journal,trading_contribution
        FROM public.accounting_postings p
       WHERE p.pool_id=control.pool_id AND p.epoch_id=control.epoch_id
         AND p.account_scope='STRATEGY' AND p.account_key=allocation.strategy_id;
      IF opening_journal IS DISTINCT FROM allocation.opening_allocation
         OR transfer_journal IS DISTINCT FROM allocation.approved_capital_transfers THEN
        RAISE EXCEPTION 'allocation cache differs from journal authority' USING ERRCODE='23514';
      END IF;
      current_wallet:=opening_journal+transfer_journal+trading_contribution;
      delta:=(target->>'target_realized_wallet')::numeric-current_wallet;
      IF delta>0 AND house_balance-transfer_total-delta<house_reserve_floor THEN
        RAISE EXCEPTION 'HOUSE reserve cannot fund capital adjustment above frozen minimum'
          USING ERRCODE='23514';
      END IF;
      IF delta<0 THEN
        SELECT public._strategy_reservation_eligibility(
          p.pool_key,allocation.strategy_id,0) INTO reduction_eligibility
          FROM public.accounting_pools p WHERE p.id=control.pool_id;
        IF NOT COALESCE((reduction_eligibility->>'eligible')::boolean,false)
           OR -delta>COALESCE((reduction_eligibility->>'max_deployable')::numeric,0) THEN
          RAISE EXCEPTION 'strategy reduction exceeds proven downside-adjusted free capital'
            USING ERRCODE='23514';
        END IF;
      END IF;
      transfer_total:=transfer_total+delta;
      postings:=postings||jsonb_build_array(
        jsonb_build_object('currency',control.currency,'asset',control.asset,
          'account_scope','STRATEGY','account_key',allocation.strategy_id,
          'component','CAPITAL_TRANSFER','amount',delta::text),
        jsonb_build_object('currency',control.currency,'asset',control.asset,
          'account_scope','HOUSE','account_key','HOUSE/RESERVE',
          'component','CAPITAL_TRANSFER','amount',(-delta)::text));
    END LOOP;
    event_id:=public.append_accounting_journal_event(
      control.epoch_id,NULL,'CAPITAL_TRANSFER',control.currency,control.asset,0,
      identity,NULL,clock_timestamp(),postings);
    PERFORM set_config('nt.capital_adjustment_execute','on',true);
    UPDATE public.strategy_capital_allocations a
       SET approved_capital_transfers=derived.transfer_sum
      FROM (SELECT account_key,sum(amount) transfer_sum FROM public.accounting_postings
             WHERE pool_id=control.pool_id AND epoch_id=control.epoch_id
               AND account_scope='STRATEGY' AND component='CAPITAL_TRANSFER'
             GROUP BY account_key) derived
     WHERE a.pool_id=control.pool_id AND a.epoch_id=control.epoch_id
       AND a.strategy_id=derived.account_key AND a.allocation_basis='FIXED_AMOUNT';
    UPDATE public.accounting_epochs SET
      capital_adjustment_version=(cfg->>'next_version')::bigint,
      capital_adjustment_hash=cfg->>'capital_hash' WHERE id=control.epoch_id;
    UPDATE public.account_reconciliation_runs SET lifecycle_state='SUCCEEDED' WHERE id=p_preview_id;
    INSERT INTO public.nui_audit_log(source,actor,action,payload,result,detail)
    VALUES ('accounting_manager',p_operator_identity,'capital_adjustment_executed',
            cfg::text,'succeeded',event_id::text);
    RETURN cfg||jsonb_build_object('preview_id',p_preview_id,'journal_event_id',event_id,'replayed',false);
END
$function$;
ALTER FUNCTION public.execute_capital_adjustment(uuid,uuid,text,text,text,jsonb) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.execute_capital_adjustment(uuid,uuid,text,text,text,jsonb)
 FROM PUBLIC,strategy_user,accounting_coordinator;

CREATE OR REPLACE FUNCTION public.read_capital_adjustment_preview(p_preview_id uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
 SELECT capital_adjustment_control||jsonb_build_object(
   'preview_id',id,'lifecycle_state',lifecycle_state,'expires_at',expires_at)
 FROM public.account_reconciliation_runs
 WHERE id=p_preview_id AND operation_kind='CAPITAL_ADJUSTMENT_PREVIEW'
$function$;
ALTER FUNCTION public.read_capital_adjustment_preview(uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_capital_adjustment_preview(uuid) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.fail_capital_adjustment_preview(
 p_pool_id uuid,p_preview_id uuid,p_operator_identity text,p_token_hash text,p_detail text
) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE control public.account_reconciliation_runs%ROWTYPE;
BEGIN
 SELECT * INTO control FROM public.account_reconciliation_runs
  WHERE id=p_preview_id AND pool_id=p_pool_id
    AND operation_kind='CAPITAL_ADJUSTMENT_PREVIEW';
 IF NOT FOUND THEN RETURN false; END IF;
 PERFORM public.lock_accounting_pool_epoch(control.pool_id,control.epoch_id);
 SELECT * INTO control FROM public.account_reconciliation_runs
  WHERE id=p_preview_id AND pool_id=p_pool_id
    AND operation_kind='CAPITAL_ADJUSTMENT_PREVIEW' FOR UPDATE;
 IF control.operator_identity IS DISTINCT FROM p_operator_identity
    OR control.preview_token_hash IS DISTINCT FROM p_token_hash
    OR p_detail IS NULL OR btrim(p_detail)='' THEN
  RETURN false;
 END IF;
 IF control.lifecycle_state='SUCCEEDED' THEN RETURN false; END IF;
 IF control.lifecycle_state='PREVIEWED' THEN
  UPDATE public.account_reconciliation_runs SET lifecycle_state='EXECUTING',
    consumed_at=clock_timestamp() WHERE id=p_preview_id;
 END IF;
 UPDATE public.account_reconciliation_runs SET lifecycle_state='FAILED'
  WHERE id=p_preview_id AND lifecycle_state='EXECUTING';
 INSERT INTO public.nui_audit_log(source,actor,action,payload,result,detail)
 VALUES('accounting_manager',p_operator_identity,'capital_adjustment_failed',
   control.capital_adjustment_control::text,'failed',p_detail);
 RETURN true;
END
$function$;
ALTER FUNCTION public.fail_capital_adjustment_preview(uuid,uuid,text,text,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.fail_capital_adjustment_preview(uuid,uuid,text,text,text)
 FROM PUBLIC;
""")

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.validate_strategy_capital_allocation()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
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
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'strategy capital allocation evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'UPDATE' AND NOT (
        OLD.allocation_basis = 'FIXED_AMOUNT'
        AND NEW.allocation_basis = 'FIXED_AMOUNT'
        AND current_setting('nt.capital_adjustment_execute', true) = 'on'
        AND NEW.approved_capital_transfers IS DISTINCT FROM OLD.approved_capital_transfers
        AND (to_jsonb(NEW) - 'approved_capital_transfers' - 'frozen_allocated_budget')
            IS NOT DISTINCT FROM
            (to_jsonb(OLD) - 'approved_capital_transfers' - 'frozen_allocated_budget')
    ) THEN
        RAISE EXCEPTION 'strategy capital allocation evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.activation_state = 'ACTIVE' THEN
        PERFORM public.lock_accounting_pool_epoch(NEW.pool_id, NEW.epoch_id);
        SELECT pool.pool_key, pool.eligibility_state, epoch.state,
               epoch.allocation_config_hash, epoch.baseline_wallet
          INTO authoritative_pool_key, pool_eligibility, epoch_state,
               epoch_config_hash, epoch_baseline
          FROM public.accounting_epochs AS epoch
          JOIN public.accounting_pools AS pool ON pool.id = epoch.pool_id
         WHERE epoch.id = NEW.epoch_id AND epoch.pool_id = NEW.pool_id;
        IF authoritative_pool_key IS DISTINCT FROM NEW.pool_key THEN
            RAISE EXCEPTION 'active strategy allocation pool key differs from accounting pool'
                USING ERRCODE = '23514';
        END IF;
        IF epoch_state IS DISTINCT FROM 'ACTIVE' THEN
            RAISE EXCEPTION 'active strategy allocation requires ACTIVE epoch state'
                USING ERRCODE = '23514';
        END IF;
        IF pool_eligibility IS DISTINCT FROM 'ELIGIBLE'
           AND COALESCE(current_setting(
               'nt.accounting_reset_allocation_activation', true
           ), 'off') <> 'on' THEN
            RAISE EXCEPTION 'active strategy allocation requires ELIGIBLE pool eligibility'
                USING ERRCODE = '23514';
        END IF;
        IF epoch_config_hash IS NULL
           OR NEW.allocation_config_hash IS DISTINCT FROM epoch_config_hash THEN
            RAISE EXCEPTION 'active strategy allocation config hash differs from epoch authority'
                USING ERRCODE = '23514';
        END IF;

        IF NEW.allocation_basis = 'PERCENTAGE_LEGACY' THEN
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
                         AND posting.amount = NEW.opening_allocation),
                   count(posting.id) FILTER (
                       WHERE posting.account_scope = 'HOUSE'
                         AND posting.account_key = 'HOUSE/RESERVE'
                         AND posting.component = 'OPENING_ALLOCATION'
                         AND posting.amount = -unrounded_opening),
                   count(posting.id) FILTER (
                       WHERE posting.account_scope = 'HOUSE'
                         AND posting.account_key = 'HOUSE/ROUNDING'
                         AND posting.component = 'ROUNDING'
                         AND posting.amount = opening_residual)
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
            IF activation_posting_count <>
                   (CASE WHEN opening_residual = 0 THEN 2 ELSE 3 END)
               OR strategy_posting_count <> 1
               OR reserve_posting_count <> 1
               OR rounding_posting_count <>
                   (CASE WHEN opening_residual = 0 THEN 0 ELSE 1 END) THEN
                RAISE EXCEPTION 'active strategy allocation requires canonical journal evidence'
                    USING ERRCODE = '23514';
            END IF;
        ELSIF NEW.allocation_basis = 'FIXED_AMOUNT' THEN
            IF NEW.allocation_pct IS NOT NULL
               OR NEW.frozen_safety_buffer_pct IS NULL
               OR NEW.frozen_safety_buffer_pct<0
               OR NEW.frozen_safety_buffer_pct>100
               OR NEW.capital_policy_hash !~ '^[0-9a-f]{64}$' THEN
                RAISE EXCEPTION 'fixed allocation policy snapshot is invalid'
                    USING ERRCODE = '23514';
            END IF;
            SELECT count(posting.id),
                   count(posting.id) FILTER (
                       WHERE posting.account_scope = 'STRATEGY'
                         AND posting.account_key = NEW.strategy_id
                         AND posting.component = 'OPENING_ALLOCATION'
                         AND posting.amount = NEW.opening_allocation),
                   count(posting.id) FILTER (
                       WHERE posting.account_scope = 'HOUSE'
                         AND posting.account_key = 'HOUSE/RESERVE'
                         AND posting.component = 'OPENING_ALLOCATION'
                         AND posting.amount = -NEW.opening_allocation)
              INTO activation_posting_count, strategy_posting_count,
                   reserve_posting_count
              FROM public.accounting_journal_events AS event
              JOIN public.accounting_postings AS posting
                ON posting.journal_event_id = event.id
             WHERE event.id = NEW.activation_journal_event_id
               AND event.pool_id = NEW.pool_id
               AND event.epoch_id = NEW.epoch_id
               AND event.event_type = 'OPENING_ALLOCATION'
               AND event.amount = 0;
            IF activation_posting_count <> 2
               OR strategy_posting_count <> 1
               OR reserve_posting_count <> 1 THEN
                RAISE EXCEPTION 'fixed strategy allocation requires exact opening journal evidence'
                    USING ERRCODE = '23514';
            END IF;
        ELSE
            RAISE EXCEPTION 'strategy allocation basis is invalid'
                USING ERRCODE = '23514';
        END IF;

        SELECT COALESCE(sum(posting.amount) FILTER (
                   WHERE posting.component = 'OPENING_ALLOCATION'), 0),
               COALESCE(sum(posting.amount) FILTER (
                   WHERE posting.component = 'CAPITAL_TRANSFER'), 0)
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

CREATE OR REPLACE FUNCTION public.protect_strategy_entry_authority_evidence()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
 RAISE EXCEPTION 'strategy entry sizing authority evidence is immutable'
  USING ERRCODE='55000';
END
$function$;
ALTER FUNCTION public.protect_strategy_entry_authority_evidence() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_strategy_entry_authority_evidence() FROM PUBLIC;
CREATE TRIGGER trg_protect_strategy_entry_authority_evidence
BEFORE UPDATE OR DELETE ON public.strategy_entry_authority_evidence
FOR EACH ROW EXECUTE FUNCTION public.protect_strategy_entry_authority_evidence();

ALTER FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text)
 RENAME TO record_strategy_entry_intent_016_inner;
REVOKE ALL ON FUNCTION public.record_strategy_entry_intent_016_inner(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text) FROM PUBLIC,strategy_user;

CREATE FUNCTION public.record_strategy_entry_intent(
 p_pool_key text,p_strategy_id text,p_request_id text,p_client_order_id text,
 p_instrument_id text,p_side text,p_position_side text,p_trader_id text,
 p_desired_capital numeric,p_desired_quantity numeric,p_desired_notional numeric,
 p_requested_leverage numeric,p_margin_mode text,p_price_evidence numeric,
 p_price_evidence_source text,p_price_evidence_at timestamptz,
 p_intent_config_hash text,p_order_type text
) RETURNS bigint LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
 SELECT public.record_strategy_entry_intent_016_inner(
  p_pool_key,p_strategy_id,p_request_id,p_client_order_id,p_instrument_id,
  p_side,p_position_side,p_trader_id,p_desired_capital,p_desired_quantity,
  p_desired_notional,p_requested_leverage,p_margin_mode,p_price_evidence,
  p_price_evidence_source,p_price_evidence_at,p_intent_config_hash,p_order_type)
$function$;
ALTER FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text) TO strategy_user;

CREATE FUNCTION public.record_strategy_entry_intent(
 p_pool_key text,p_strategy_id text,p_request_id text,p_client_order_id text,
 p_instrument_id text,p_side text,p_position_side text,p_trader_id text,
 p_desired_capital numeric,p_desired_quantity numeric,p_desired_notional numeric,
 p_requested_leverage numeric,p_margin_mode text,p_price_evidence numeric,
 p_price_evidence_source text,p_price_evidence_at timestamptz,
 p_intent_config_hash text,p_order_type text,
 p_authority_epoch_id uuid,
 p_authority_allocation_version bigint,
 p_authority_allocation_config_hash text,
 p_authority_capital_adjustment_version bigint,
 p_authority_capital_adjustment_hash text,
 p_authority_frozen_allocated_budget numeric
) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE intent_id bigint; intent public.order_events%ROWTYPE;
        allocation public.strategy_capital_allocations%ROWTYPE;
        epoch public.accounting_epochs%ROWTYPE;
        evidence public.strategy_entry_authority_evidence%ROWTYPE;
        authority_absent boolean;
BEGIN
 authority_absent:=p_authority_epoch_id IS NULL
   AND p_authority_allocation_version IS NULL
   AND p_authority_allocation_config_hash IS NULL
   AND p_authority_capital_adjustment_version IS NULL
   AND p_authority_capital_adjustment_hash IS NULL
   AND p_authority_frozen_allocated_budget IS NULL;
 IF NOT authority_absent AND (
   p_authority_epoch_id IS NULL
   OR p_authority_allocation_version IS NULL OR p_authority_allocation_version<=0
   OR p_authority_allocation_config_hash !~ '^[0-9a-f]{64}$'
   OR p_authority_capital_adjustment_version IS NULL
   OR p_authority_capital_adjustment_version<0
   OR ((p_authority_capital_adjustment_version=0
        AND p_authority_capital_adjustment_hash IS NOT NULL)
       OR (p_authority_capital_adjustment_version>0
           AND p_authority_capital_adjustment_hash !~ '^[0-9a-f]{64}$'))
   OR p_authority_frozen_allocated_budget IS NULL
   OR p_authority_frozen_allocated_budget<0
   OR p_authority_frozen_allocated_budget IN
      ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
 ) THEN
  RAISE EXCEPTION 'invalid strategy entry sizing authority evidence'
   USING ERRCODE='22023';
 END IF;
 intent_id:=public.record_strategy_entry_intent_016_inner(
  p_pool_key,p_strategy_id,p_request_id,p_client_order_id,p_instrument_id,
  p_side,p_position_side,p_trader_id,p_desired_capital,p_desired_quantity,
  p_desired_notional,p_requested_leverage,p_margin_mode,p_price_evidence,
  p_price_evidence_source,p_price_evidence_at,p_intent_config_hash,p_order_type);
 IF authority_absent THEN RETURN intent_id; END IF;
 SELECT * INTO intent FROM public.order_events WHERE id=intent_id;
 PERFORM public.lock_accounting_pool_epoch(intent.pool_id,intent.epoch_id);
 SELECT * INTO epoch FROM public.accounting_epochs
  WHERE pool_id=intent.pool_id AND state='ACTIVE' FOR UPDATE;
 SELECT * INTO allocation FROM public.strategy_capital_allocations
  WHERE pool_id=intent.pool_id AND epoch_id=epoch.id
    AND strategy_id=intent.strategy_id AND allocation_basis='FIXED_AMOUNT'
    AND activation_state='ACTIVE' FOR UPDATE;
 IF intent.epoch_id IS DISTINCT FROM p_authority_epoch_id
    OR epoch.id IS DISTINCT FROM p_authority_epoch_id
    OR allocation.allocation_id IS NULL
    OR allocation.allocation_version IS DISTINCT FROM p_authority_allocation_version
    OR allocation.allocation_config_hash IS DISTINCT FROM p_authority_allocation_config_hash
    OR allocation.frozen_allocated_budget IS DISTINCT FROM p_authority_frozen_allocated_budget
    OR epoch.capital_adjustment_version IS DISTINCT FROM p_authority_capital_adjustment_version
    OR epoch.capital_adjustment_hash IS DISTINCT FROM p_authority_capital_adjustment_hash THEN
  RAISE EXCEPTION 'strategy entry sizing authority differs from current protected database state'
   USING ERRCODE='40001';
 END IF;
 INSERT INTO public.strategy_entry_authority_evidence(
  order_event_id,authority_epoch_id,allocation_version,allocation_config_hash,
  capital_adjustment_version,capital_adjustment_hash,frozen_allocated_budget)
 VALUES(intent_id,p_authority_epoch_id,p_authority_allocation_version,p_authority_allocation_config_hash,
  p_authority_capital_adjustment_version,p_authority_capital_adjustment_hash,
  p_authority_frozen_allocated_budget)
 ON CONFLICT(order_event_id) DO NOTHING;
 SELECT * INTO evidence FROM public.strategy_entry_authority_evidence
  WHERE order_event_id=intent_id;
 IF evidence.authority_epoch_id IS DISTINCT FROM p_authority_epoch_id
    OR evidence.allocation_version IS DISTINCT FROM p_authority_allocation_version
    OR evidence.allocation_config_hash IS DISTINCT FROM p_authority_allocation_config_hash
    OR evidence.capital_adjustment_version IS DISTINCT FROM p_authority_capital_adjustment_version
    OR evidence.capital_adjustment_hash IS DISTINCT FROM p_authority_capital_adjustment_hash
    OR evidence.frozen_allocated_budget IS DISTINCT FROM p_authority_frozen_allocated_budget THEN
  RAISE EXCEPTION 'strategy entry sizing authority replay differs from immutable evidence'
   USING ERRCODE='40001';
 END IF;
 RETURN intent_id;
END
$function$;
ALTER FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text,uuid,bigint,text,bigint,text,numeric)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text,uuid,bigint,text,bigint,text,numeric)
 FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text,uuid,bigint,text,bigint,text,numeric)
 TO strategy_user;

DO $projection_fixed_basis$
DECLARE definition text; revised text;
BEGIN
 definition:=pg_get_functiondef(
   'public.strategy_capital_pnl_summary(text,date,text,boolean)'::regprocedure);
 revised:=replace(definition,
   'allocation.approved_capital_transfers,'||chr(10)||
   '           allocation.frozen_allocated_budget',
   'allocation.approved_capital_transfers,'||chr(10)||
   '           allocation.frozen_allocated_budget,'||chr(10)||
   '           allocation.allocation_basis');
 revised:=replace(revised,
   'OR allocation.allocation_pct IS NULL',
   'OR (allocation.allocation_pct IS NULL AND allocation.allocation_basis<>''FIXED_AMOUNT'')');
 IF revised=definition OR position('allocation.allocation_basis' IN revised)=0 THEN
  RAISE EXCEPTION 'fixed projection rewrite did not bind revision-015 definition';
 END IF;
 EXECUTE revised;
END
$projection_fixed_basis$;

CREATE OR REPLACE FUNCTION public._strategy_reservation_eligibility(
 p_pool_key text,p_strategy_id text,p_risk_usdt numeric
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE pool public.accounting_pools%ROWTYPE; epoch public.accounting_epochs%ROWTYPE;
 alloc public.strategy_capital_allocations%ROWTYPE; realized numeric; held numeric;
 fresh public.account_reconciliation_runs%ROWTYPE; snapshot public.venue_account_snapshots%ROWTYPE;
 available numeric; physical_available numeric; pool_unreflected numeric;
 physical_headroom numeric; max_deployable numeric; pool_downside numeric;
 policy jsonb; strategy_safety_buffer numeric; house_reserve_floor numeric;
 pool_safety_buffer numeric; house_balance numeric;
BEGIN
 SELECT * INTO pool FROM public.accounting_pools WHERE lower(pool_key)=lower(trim(p_pool_key));
 SELECT * INTO epoch FROM public.accounting_epochs WHERE pool_id=pool.id AND state<>'CLOSED';
 IF NOT FOUND THEN RETURN jsonb_build_object('eligible',false,'block_reason','active epoch missing'); END IF;
 PERFORM public.lock_accounting_pool_epoch(pool.id,epoch.id);
 SELECT * INTO alloc FROM public.strategy_capital_allocations WHERE pool_id=pool.id
   AND epoch_id=epoch.id AND strategy_id=trim(p_strategy_id)
   AND allocation_basis='FIXED_AMOUNT' AND activation_state='ACTIVE' FOR UPDATE;
 SELECT * INTO fresh FROM public.account_reconciliation_runs WHERE pool_id=pool.id
   AND epoch_id=epoch.id AND operation_kind='RECONCILIATION'
   ORDER BY created_at DESC LIMIT 1;
 SELECT * INTO snapshot FROM public.venue_account_snapshots
  WHERE id=fresh.source_snapshot_id AND pool_id=pool.id AND epoch_id=epoch.id;
 policy:=epoch.tie_out_evidence->'capital_risk_policy';
 IF policy IS NULL OR jsonb_typeof(policy)<>'object'
    OR (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(policy) key)
       IS DISTINCT FROM ARRAY[
        'freshness_max_age_ms','house_reserve_floor',
        'metadata_max_age_ms','pool_safety_buffer']::text[]
    OR policy->>'freshness_max_age_ms' IS DISTINCT FROM '30000'
    OR policy->>'metadata_max_age_ms' IS DISTINCT FROM '900000'
    OR policy->>'house_reserve_floor' !~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
    OR policy->>'pool_safety_buffer' IS DISTINCT FROM '0.000' THEN
  RETURN jsonb_build_object('eligible',false,
    'block_reason','capital risk policy evidence is missing or invalid');
 END IF;
 IF alloc.allocation_id IS NULL OR alloc.frozen_safety_buffer_pct IS NULL
    OR alloc.frozen_safety_buffer_pct<0 OR alloc.frozen_safety_buffer_pct>100
    OR alloc.capital_policy_hash !~ '^[0-9a-f]{64}$' THEN
  RETURN jsonb_build_object('eligible',false,
    'block_reason','frozen strategy capital policy is missing or invalid');
 END IF;
 house_reserve_floor:=(policy->>'house_reserve_floor')::numeric;
 pool_safety_buffer:=(policy->>'pool_safety_buffer')::numeric;
 SELECT alloc.opening_allocation+alloc.approved_capital_transfers+
   COALESCE(sum(posting.amount) FILTER (WHERE posting.component IN
     ('TRADE_REALIZED_PNL','COMMISSION','FUNDING') AND journal.event_type IN
     ('TRADE_REALIZED_PNL','COMMISSION','FUNDING','CORRECTION')),0)
  INTO realized FROM public.accounting_postings posting
  JOIN public.accounting_journal_events journal ON journal.id=posting.journal_event_id
  WHERE posting.pool_id=pool.id AND posting.epoch_id=epoch.id
    AND posting.account_scope='STRATEGY' AND posting.account_key=trim(p_strategy_id);
 strategy_safety_buffer:=greatest(realized,0)*alloc.frozen_safety_buffer_pct/100;
 SELECT COALESCE(sum(amount),0) INTO house_balance
  FROM public.accounting_postings WHERE pool_id=pool.id AND epoch_id=epoch.id
   AND account_scope='HOUSE' AND account_key='HOUSE/RESERVE' AND asset=pool.asset;
 SELECT COALESCE(sum(active.held_quantity+active.committed_quantity),0) INTO held
 FROM (SELECT held_quantity,committed_quantity FROM public.capital_reservations
         WHERE pool_id=pool.id AND epoch_id=epoch.id
           AND strategy_id=trim(p_strategy_id) AND state<>'RELEASED'
           AND reservation_asset='USDT'
         ORDER BY reservation_id FOR UPDATE) active;
 SELECT CASE pool.pool_kind WHEN 'FUTURES' THEN snapshot.available_balance
                            WHEN 'SPOT' THEN snapshot.spot_free END,
        least(COALESCE(snapshot.total_unrealized_profit,0),0)
   INTO physical_available,pool_downside;
 SELECT COALESCE(sum(active.held_quantity+active.committed_quantity),0)
   INTO pool_unreflected
  FROM (SELECT held_quantity,committed_quantity FROM public.capital_reservations
         WHERE pool_id=pool.id AND epoch_id=epoch.id AND state<>'RELEASED'
           AND reservation_asset='USDT'
           AND (binance_reflected_at IS NULL OR state='EXPIRED_BLOCKED')
         ORDER BY reservation_id FOR UPDATE) active;
 -- Revision 015 has no authoritative per-strategy uPnL. Assign the entire
 -- proven pool downside to each strategy admission calculation; this is
 -- deliberately conservative and can only reduce, never invent, headroom.
 available:=realized+pool_downside-held-strategy_safety_buffer;
 physical_headroom:=physical_available-house_reserve_floor-pool_safety_buffer-pool_unreflected;
 max_deployable:=greatest(0,least(available,physical_headroom));
 IF epoch.state<>'ACTIVE' OR pool.eligibility_state<>'ELIGIBLE' OR alloc.allocation_id IS NULL
    OR fresh.status IS DISTINCT FROM 'HEALTHY' OR NOT COALESCE(fresh.entry_authorization_enabled,false)
    OR snapshot.id IS NULL OR snapshot.freshness_state IS DISTINCT FROM 'FRESH'
    OR fresh.source_fresh_at IS DISTINCT FROM snapshot.fetched_at
    OR snapshot.fetched_at<clock_timestamp()-interval '30 seconds'
    OR snapshot.source_event_time<clock_timestamp()-interval '30 seconds'
    OR snapshot.fetched_at>clock_timestamp()+interval '1 second'
    OR snapshot.source_event_time>clock_timestamp()+interval '1 second'
    OR physical_available IS NULL OR physical_headroom<0
    OR house_balance<house_reserve_floor OR house_balance<0
    OR p_risk_usdt IS NULL OR p_risk_usdt<0 OR max_deployable<p_risk_usdt THEN
   RETURN jsonb_build_object('eligible',false,'realized_wallet',realized,
     'held_committed',held,'physical_headroom',physical_headroom,
     'max_deployable',max_deployable,
     'safety_buffer_pct',alloc.frozen_safety_buffer_pct,
     'safety_buffer_amount',strategy_safety_buffer,
     'capital_policy_hash',alloc.capital_policy_hash,
     'block_reason',CASE
       WHEN snapshot.fetched_at<clock_timestamp()-interval '30 seconds'
         OR snapshot.source_event_time<clock_timestamp()-interval '30 seconds'
         THEN 'authoritative balance snapshot is stale'
       WHEN house_balance<house_reserve_floor OR house_balance<0
         THEN 'HOUSE reserve is below its frozen minimum'
       ELSE 'fixed capital, freshness, reconciliation, or headroom unproven' END);
 END IF;
 RETURN jsonb_build_object('eligible',true,'pool_id',pool.id,'epoch_id',epoch.id,
   'realized_wallet',realized,'held_committed',held,
   'physical_headroom',physical_headroom,
   'max_deployable',max_deployable,
   'safety_buffer_pct',alloc.frozen_safety_buffer_pct,
   'safety_buffer_amount',strategy_safety_buffer,
   'capital_policy_hash',alloc.capital_policy_hash,'block_reason',NULL);
END
$function$;
ALTER FUNCTION public._strategy_reservation_eligibility(text,text,numeric) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public._strategy_reservation_eligibility(text,text,numeric) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public._strategy_reservation_decision(
 p_pool_key text,p_strategy_id text,p_request_id text,p_instrument_id text,
 p_position_side text,p_order_class text,p_side text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE eligibility jsonb; intent public.order_events%ROWTYPE;
        pool public.accounting_pools%ROWTYPE; epoch public.accounting_epochs%ROWTYPE;
        allocation public.strategy_capital_allocations%ROWTYPE;
        authority_evidence public.strategy_entry_authority_evidence%ROWTYPE;
        claim record; claim_conflict boolean:=false;
        shared_owner_claim boolean:=false;
        shared_claim_id uuid;
        proven_spot_quantity numeric; reserved_spot_quantity numeric;
        approved_order_quantity numeric; approved_reservation_requirement numeric;
        required_risk numeric; v_reservation_asset text;
        safety_buffer_pct numeric; frozen_policy_hash text;
BEGIN
 SELECT * INTO pool FROM public.accounting_pools
  WHERE lower(pool_key)=lower(trim(p_pool_key));
 SELECT * INTO epoch FROM public.accounting_epochs
  WHERE pool_id=pool.id AND state='ACTIVE';
 IF epoch.id IS NULL THEN
  RETURN jsonb_build_object('eligible',false,'block_reason','active epoch missing',
   'approved_order_quantity',NULL,'approved_reservation_requirement',NULL,
   'native_side',NULL,'capital_policy_hash',NULL,'epoch_id',NULL);
 END IF;
 PERFORM public.lock_accounting_pool_epoch(pool.id,epoch.id);
 SELECT * INTO intent FROM public.order_events
  WHERE event_type='ENTRY_INTENT' AND pool_id=pool.id AND epoch_id=epoch.id
    AND strategy_id=trim(p_strategy_id) AND request_id=trim(p_request_id)
  FOR UPDATE;
 IF NOT FOUND OR intent.instrument_id IS DISTINCT FROM trim(p_instrument_id)
    OR intent.position_side IS DISTINCT FROM upper(p_position_side)
    OR intent.side IS DISTINCT FROM upper(p_side)
    OR intent.side NOT IN ('BUY','SELL')
    OR p_order_class IS NULL
    OR upper(p_order_class) NOT IN ('ENTRY_INCREASE','SPOT_SELL')
    OR (pool.pool_kind='FUTURES' AND upper(p_order_class)<>'ENTRY_INCREASE')
    OR (pool.pool_kind='SPOT' AND upper(p_side)='BUY'
        AND upper(p_order_class)<>'ENTRY_INCREASE')
    OR (pool.pool_kind='SPOT' AND upper(p_side)='SELL'
        AND upper(p_order_class)<>'SPOT_SELL') THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','immutable ENTRY_INTENT identity is missing or contradictory',
   'approved_order_quantity',NULL,'approved_reservation_requirement',NULL,
   'native_side',NULL,'capital_policy_hash',NULL,'epoch_id',epoch.id);
 END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended(
  lower(pool.pool_key)||E'\x1f'||upper(intent.instrument_id),0));
 FOR claim IN
 SELECT existing.claim_id,existing.epoch_id,existing.strategy_id,
         existing.position_side,
         (existing.epoch_id=epoch.id
          AND existing.strategy_id=trim(p_strategy_id)
          AND existing.position_side=upper(p_position_side)
          AND ((upper(p_order_class)='ENTRY_INCREASE'
                AND existing.lifecycle_state='ACTIVE')
               OR upper(p_order_class)='SPOT_SELL')) AS shared_owner,
         (existing.position_side='BOTH'
          OR upper(p_position_side)='BOTH'
          OR existing.position_side=upper(p_position_side)) AS conflicts
    FROM public.strategy_instrument_claims existing
   WHERE lower(existing.pool_key)=lower(pool.pool_key)
     AND upper(existing.instrument_id)=upper(intent.instrument_id)
     AND existing.active AND existing.lifecycle_state<>'RELEASED'
   ORDER BY existing.claim_id FOR UPDATE
 LOOP
  IF claim.shared_owner THEN
   shared_owner_claim:=true;
   shared_claim_id:=claim.claim_id;
  ELSIF claim.conflicts THEN
   claim_conflict:=true;
  END IF;
 END LOOP;
 SELECT * INTO allocation
  FROM public.strategy_capital_allocations
  WHERE pool_id=pool.id AND epoch_id=epoch.id
   AND strategy_id=trim(p_strategy_id) AND allocation_basis='FIXED_AMOUNT'
   AND activation_state='ACTIVE' FOR UPDATE;
 safety_buffer_pct:=allocation.frozen_safety_buffer_pct;
 frozen_policy_hash:=allocation.capital_policy_hash;
 approved_order_quantity:=intent.desired_quantity;
 IF allocation.allocation_id IS NULL
    OR intent.intent_config_hash IS DISTINCT FROM frozen_policy_hash THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','ENTRY_INTENT capital policy hash differs from frozen authority',
   'approved_order_quantity',approved_order_quantity,
   'approved_reservation_requirement',NULL,
   'native_side',intent.side,
   'capital_policy_hash',frozen_policy_hash,'epoch_id',epoch.id);
 END IF;
 SELECT * INTO authority_evidence
  FROM public.strategy_entry_authority_evidence
 WHERE order_event_id=intent.id;
 IF authority_evidence.order_event_id IS NULL
    OR authority_evidence.authority_epoch_id IS DISTINCT FROM epoch.id
    OR authority_evidence.allocation_version IS DISTINCT FROM allocation.allocation_version
    OR authority_evidence.allocation_config_hash IS DISTINCT FROM allocation.allocation_config_hash
    OR authority_evidence.capital_adjustment_version IS DISTINCT FROM epoch.capital_adjustment_version
    OR authority_evidence.capital_adjustment_hash IS DISTINCT FROM epoch.capital_adjustment_hash
    OR authority_evidence.frozen_allocated_budget IS DISTINCT FROM allocation.frozen_allocated_budget THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','sizing authority differs from current protected database state',
   'approved_order_quantity',approved_order_quantity,
   'approved_reservation_requirement',NULL,'native_side',intent.side,
   'capital_policy_hash',frozen_policy_hash,'epoch_id',epoch.id,
   'authority_epoch_id',epoch.id,
   'authority_allocation_version',allocation.allocation_version,
   'authority_allocation_config_hash',allocation.allocation_config_hash,
   'authority_capital_adjustment_version',epoch.capital_adjustment_version,
   'authority_capital_adjustment_hash',epoch.capital_adjustment_hash,
   'authority_frozen_allocated_budget',allocation.frozen_allocated_budget);
 END IF;
 IF intent.price_evidence_at IS NULL THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','immutable ENTRY_INTENT risk valuation timestamp is missing',
   'approved_order_quantity',approved_order_quantity,
   'approved_reservation_requirement',NULL,
   'native_side',intent.side,
   'capital_policy_hash',frozen_policy_hash,'epoch_id',epoch.id);
 END IF;
 IF pool.pool_kind='FUTURES' THEN
  IF intent.requested_leverage IS NULL OR intent.requested_leverage<=0
     OR intent.margin_mode IS NULL OR btrim(intent.margin_mode)='' THEN
   RETURN jsonb_build_object('eligible',false,
    'block_reason','paired Futures leverage and margin evidence is unknown or invalid',
    'approved_order_quantity',approved_order_quantity,
    'approved_reservation_requirement',NULL,
    'native_side',intent.side,
    'capital_policy_hash',frozen_policy_hash,'epoch_id',epoch.id);
  END IF;
  approved_reservation_requirement:=
   (intent.desired_notional/intent.requested_leverage)*(100+safety_buffer_pct)/100;
  required_risk:=approved_reservation_requirement;
  v_reservation_asset:=pool.asset;
 ELSIF upper(p_order_class)='SPOT_SELL' THEN
  approved_reservation_requirement:=intent.desired_quantity;
  required_risk:=intent.desired_notional;
  SELECT min(current.asset) INTO v_reservation_asset
   FROM public.strategy_inventory_lots current
   WHERE current.pool_id=pool.id AND current.epoch_id=epoch.id
     AND current.strategy_id=trim(p_strategy_id)
     AND current.instrument_id=trim(p_instrument_id)
     AND current.remaining_base_quantity>0
     AND NOT EXISTS(SELECT 1 FROM public.strategy_inventory_lots successor
                     WHERE successor.supersedes_lot_id=current.lot_id)
  HAVING count(DISTINCT current.asset)=1;
 ELSE
  approved_reservation_requirement:=
   intent.desired_notional*(100+safety_buffer_pct)/100;
  required_risk:=approved_reservation_requirement;
  v_reservation_asset:=pool.asset;
 END IF;
 eligibility:=public._strategy_reservation_eligibility(
  p_pool_key,p_strategy_id,
  CASE WHEN upper(p_order_class)='SPOT_SELL' THEN 0 ELSE required_risk END);
 eligibility:=eligibility||jsonb_build_object(
  'approved_order_quantity',approved_order_quantity,
  'approved_reservation_requirement',approved_reservation_requirement,
  'reservation_asset',upper(trim(v_reservation_asset)),
  'risk_valuation_usdt',required_risk,
 'risk_valuation_at',intent.price_evidence_at,
  'native_side',intent.side,
  'materialize_claim',NOT shared_owner_claim,
  'claim_id',shared_claim_id,
  'capital_policy_hash',frozen_policy_hash,'epoch_id',epoch.id,
  'authority_epoch_id',authority_evidence.authority_epoch_id,
  'authority_allocation_version',authority_evidence.allocation_version,
  'authority_allocation_config_hash',authority_evidence.allocation_config_hash,
  'authority_capital_adjustment_version',authority_evidence.capital_adjustment_version,
  'authority_capital_adjustment_hash',authority_evidence.capital_adjustment_hash,
  'authority_frozen_allocated_budget',authority_evidence.frozen_allocated_budget);
 IF NOT (eligibility->>'eligible')::boolean THEN RETURN eligibility; END IF;
 IF claim_conflict THEN
  RETURN eligibility||jsonb_build_object('eligible',false,
   'block_reason','strategy instrument claim conflicts with immutable entry intent');
 END IF;
 IF EXISTS(SELECT 1 FROM public.symbol_risk_configuration_leases l
   WHERE l.pool_id=pool.id AND upper(l.instrument_id)=upper(intent.instrument_id)
     AND l.state<>'RELEASED'
     AND NOT EXISTS(SELECT 1 FROM public.capital_reservations lease_owner
       WHERE lease_owner.lease_id=l.lease_id
        AND lease_owner.lease_fencing_generation=l.fencing_generation
        AND lease_owner.pool_id=pool.id AND lease_owner.epoch_id=epoch.id
        AND lease_owner.strategy_id=trim(p_strategy_id)
        AND lease_owner.request_id=trim(p_request_id))) THEN
  RETURN eligibility||jsonb_build_object('eligible',false,
   'block_reason','symbol risk configuration lease is held by another request');
 END IF;
 IF upper(p_order_class)='SPOT_SELL' THEN
  SELECT COALESCE(sum(l.remaining_base_quantity),0) INTO proven_spot_quantity
   FROM (SELECT current.remaining_base_quantity
          FROM public.strategy_inventory_lots current
         WHERE current.pool_id=pool.id AND current.epoch_id=epoch.id
           AND current.strategy_id=trim(p_strategy_id)
           AND current.instrument_id=trim(p_instrument_id)
           AND current.remaining_base_quantity>0
           AND NOT EXISTS(SELECT 1 FROM public.strategy_inventory_lots successor
                           WHERE successor.supersedes_lot_id=current.lot_id)
         FOR UPDATE) l;
  SELECT COALESCE(sum(active.held_quantity+active.committed_quantity),0)
    INTO reserved_spot_quantity
    FROM (SELECT held_quantity,committed_quantity
            FROM public.capital_reservations current
           WHERE current.pool_id=pool.id AND current.epoch_id=epoch.id
             AND current.strategy_id=trim(p_strategy_id)
             AND current.instrument_id=trim(p_instrument_id)
             AND current.order_class='SPOT_SELL'
             AND current.reservation_asset=upper(trim(v_reservation_asset))
             AND current.state<>'RELEASED'
           ORDER BY current.reservation_id FOR UPDATE) active;
  IF v_reservation_asset IS NULL
     OR proven_spot_quantity-reserved_spot_quantity<approved_reservation_requirement THEN
   RETURN eligibility||jsonb_build_object('eligible',false,
    'block_reason','Spot native oversell exceeds proven strategy inventory');
  END IF;
 END IF;
 RETURN eligibility;
END
$function$;
ALTER FUNCTION public._strategy_reservation_decision(text,text,text,text,text,text,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public._strategy_reservation_decision(text,text,text,text,text,text,text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.evaluate_strategy_capital_reservation(
 p_pool_key text,p_strategy_id text,p_request_id text,p_instrument_id text,
 p_position_side text,p_order_class text,p_side text
) RETURNS jsonb LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
 SELECT public._strategy_reservation_decision($1,$2,$3,$4,$5,$6,$7)
$function$;
ALTER FUNCTION public.evaluate_strategy_capital_reservation(text,text,text,text,text,text,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.evaluate_strategy_capital_reservation(text,text,text,text,text,text,text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.reserve_strategy_capital(
 p_pool_key text,p_strategy_id text,p_request_id text,p_instrument_id text,
 p_position_side text,p_order_class text,p_side text,p_expires_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE decision jsonb; reservation public.capital_reservations%ROWTYPE;
        intent public.order_events%ROWTYPE; pool public.accounting_pools%ROWTYPE;
        authority_evidence public.strategy_entry_authority_evidence%ROWTYPE;
        v_pool_id uuid; v_epoch_id uuid; required_quantity numeric;
        required_risk numeric; v_reservation_asset text; valuation_at timestamptz;
        v_reservation_id uuid; v_claim_id uuid;
BEGIN
 SELECT p.id,e.id INTO v_pool_id,v_epoch_id FROM public.accounting_pools p
 JOIN public.accounting_epochs e ON e.pool_id=p.id AND e.state='ACTIVE'
 WHERE lower(p.pool_key)=lower(trim(p_pool_key));
 IF v_epoch_id IS NULL THEN
  RETURN public._strategy_reservation_decision(
   p_pool_key,p_strategy_id,p_request_id,p_instrument_id,p_position_side,
   p_order_class,p_side);
 END IF;
 IF p_expires_at IS NULL OR NOT isfinite(p_expires_at)
    OR p_expires_at<=clock_timestamp()
    OR p_expires_at>clock_timestamp()+interval '15 minutes' THEN
  RAISE EXCEPTION 'reservation requires a finite future bounded expiry'
   USING ERRCODE='23514';
 END IF;
 IF p_order_class IS NULL THEN
  RETURN public._strategy_reservation_decision(
   p_pool_key,p_strategy_id,p_request_id,p_instrument_id,p_position_side,
   p_order_class,p_side);
 END IF;
 SELECT * INTO pool FROM public.accounting_pools WHERE id=v_pool_id;
 PERFORM public.lock_accounting_pool_epoch(v_pool_id,v_epoch_id);
 SELECT * INTO intent FROM public.order_events
  WHERE event_type='ENTRY_INTENT' AND pool_id=pool.id AND epoch_id=v_epoch_id
    AND strategy_id=trim(p_strategy_id) AND request_id=trim(p_request_id)
  FOR UPDATE;
 SELECT * INTO authority_evidence FROM public.strategy_entry_authority_evidence
  WHERE order_event_id=intent.id;
 IF NOT FOUND OR intent.instrument_id IS DISTINCT FROM trim(p_instrument_id)
    OR intent.position_side IS DISTINCT FROM upper(p_position_side)
    OR intent.side IS DISTINCT FROM upper(p_side)
    OR upper(p_order_class) NOT IN ('ENTRY_INCREASE','SPOT_SELL') THEN
  RETURN public._strategy_reservation_decision(
   p_pool_key,p_strategy_id,p_request_id,p_instrument_id,p_position_side,
   p_order_class,p_side);
 END IF;
 SELECT * INTO reservation FROM public.capital_reservations existing
  WHERE existing.pool_id=pool.id AND existing.strategy_id=trim(p_strategy_id)
   AND existing.request_id=trim(p_request_id) FOR UPDATE;
 IF FOUND THEN
  IF reservation.epoch_id IS DISTINCT FROM v_epoch_id
     OR reservation.instrument_id IS DISTINCT FROM trim(p_instrument_id)
     OR reservation.position_side IS DISTINCT FROM upper(p_position_side)
     OR reservation.order_class IS DISTINCT FROM upper(p_order_class)
     OR reservation.side IS DISTINCT FROM upper(p_side)
     OR reservation.client_order_id IS DISTINCT FROM intent.client_order_id THEN
   RAISE EXCEPTION 'reservation request replay conflicts with immutable identity'
    USING ERRCODE='40001';
  END IF;
  RETURN jsonb_build_object('eligible',true,'replayed',true,
   'reservation_id',reservation.reservation_id,'state',reservation.state,
   'claim_id',reservation.claim_id,
   'native_side',reservation.side,
   'approved_order_quantity',intent.desired_quantity,
   'approved_reservation_requirement',reservation.approved_quantity,
   'capital_policy_hash',intent.intent_config_hash,'epoch_id',reservation.epoch_id,
   'authority_epoch_id',authority_evidence.authority_epoch_id,
   'authority_allocation_version',authority_evidence.allocation_version,
   'authority_allocation_config_hash',authority_evidence.allocation_config_hash,
   'authority_capital_adjustment_version',authority_evidence.capital_adjustment_version,
   'authority_capital_adjustment_hash',authority_evidence.capital_adjustment_hash,
   'authority_frozen_allocated_budget',authority_evidence.frozen_allocated_budget,
   'block_reason',NULL);
 END IF;
 decision:=public._strategy_reservation_decision(
  p_pool_key,p_strategy_id,p_request_id,p_instrument_id,p_position_side,
  p_order_class,p_side);
 IF NOT (decision->>'eligible')::boolean THEN RETURN decision; END IF;
 required_quantity:=(decision->>'approved_reservation_requirement')::numeric;
 required_risk:=(decision->>'risk_valuation_usdt')::numeric;
 v_reservation_asset:=decision->>'reservation_asset';
 valuation_at:=(decision->>'risk_valuation_at')::timestamptz;
 v_reservation_id:=gen_random_uuid();
 IF COALESCE((decision->>'materialize_claim')::boolean,false) THEN
  v_claim_id:=gen_random_uuid();
 ELSE
  v_claim_id:=(decision->>'claim_id')::uuid;
 END IF;
 IF v_claim_id IS NULL THEN
  RAISE EXCEPTION 'eligible reservation decision lacks exact claim association'
   USING ERRCODE='23514';
 END IF;
 INSERT INTO public.capital_reservations(reservation_id,claim_id,pool_id,epoch_id,pool_key,
  strategy_id,request_id,
  instrument_id,position_side,order_class,side,reservation_asset,requested_quantity,
  approved_quantity,held_quantity,committed_quantity,risk_valuation_usdt,
  risk_valuation_at,state,client_order_id,expires_at)
 VALUES (v_reservation_id,v_claim_id,(decision->>'pool_id')::uuid,
  (decision->>'epoch_id')::uuid,trim(p_pool_key),
  trim(p_strategy_id),trim(p_request_id),trim(p_instrument_id),upper(p_position_side),
  upper(p_order_class),upper(p_side),upper(trim(v_reservation_asset)),
  required_quantity,required_quantity,required_quantity,0,
  required_risk,valuation_at,'HELD',intent.client_order_id,p_expires_at)
 ON CONFLICT(pool_id,strategy_id,request_id) DO NOTHING RETURNING * INTO reservation;
 IF NOT FOUND THEN SELECT * INTO reservation FROM public.capital_reservations
   WHERE pool_id=(decision->>'pool_id')::uuid AND strategy_id=trim(p_strategy_id)
     AND request_id=trim(p_request_id) FOR UPDATE; END IF;
 IF upper(p_order_class) IN ('ENTRY_INCREASE','SPOT_SELL')
    AND reservation.state='HELD'
    AND COALESCE((decision->>'materialize_claim')::boolean,false)
    AND NOT EXISTS(SELECT 1 FROM public.strategy_instrument_claims
                    WHERE reservation_id=reservation.reservation_id) THEN
  INSERT INTO public.strategy_instrument_claims(
    claim_id,strategy_id,instrument_id,account_type,venue,source,active,updated_at,note,
    request_id,pool_key,epoch_id,position_side,venue_position_id,reservation_id,
    lifecycle_state,created_at,released_at)
  SELECT v_claim_id,trim(p_strategy_id),trim(p_instrument_id),
    lower(domain_pool.pool_kind),'BINANCE',
    'capital_reservation',true,clock_timestamp(),'protected reservation claim',
    trim(p_request_id),trim(p_pool_key),(decision->>'epoch_id')::uuid,
    upper(p_position_side),CASE WHEN upper(p_position_side)='BOTH' THEN NULL
      ELSE trim(p_instrument_id)||'-'||upper(p_position_side) END,
    reservation.reservation_id,'PROVISIONAL',clock_timestamp(),NULL
   FROM public.accounting_pools domain_pool WHERE domain_pool.id=(decision->>'pool_id')::uuid;
 END IF;
 RETURN decision||jsonb_build_object('reservation_id',reservation.reservation_id,
   'claim_id',reservation.claim_id,'state',reservation.state);
END
$function$;
ALTER FUNCTION public.reserve_strategy_capital(text,text,text,text,text,text,text,timestamptz)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.reserve_strategy_capital(text,text,text,text,text,text,text,timestamptz)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.transition_strategy_capital_reservation(
 p_reservation_id uuid,p_expected_state text,p_next_state text,p_held numeric,
 p_committed numeric,p_client_order_id text,p_venue_order_id text,
 p_venue_fill_id text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id FOR UPDATE;
 IF r.state IS DISTINCT FROM p_expected_state THEN
  RAISE EXCEPTION 'reservation state replay conflict' USING ERRCODE='40001'; END IF;
 UPDATE public.capital_reservations SET state=p_next_state,held_quantity=p_held,
  committed_quantity=p_committed,client_order_id=COALESCE(p_client_order_id,client_order_id),
  venue_order_id=COALESCE(p_venue_order_id,venue_order_id),
  venue_fill_id=COALESCE(p_venue_fill_id,venue_fill_id),
  block_reason=CASE WHEN p_next_state='EXPIRED_BLOCKED'
    THEN 'unknown submission outcome requires venue recovery' ELSE block_reason END,
  updated_at=clock_timestamp() WHERE reservation_id=p_reservation_id RETURNING * INTO r;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
  'held_quantity',r.held_quantity,'committed_quantity',r.committed_quantity);
END
$function$;
ALTER FUNCTION public.transition_strategy_capital_reservation(uuid,text,text,numeric,numeric,text,text,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.transition_strategy_capital_reservation(uuid,text,text,numeric,numeric,text,text,text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.acquire_symbol_risk_configuration_lease(
 p_reservation_id uuid,p_pool_key text,p_instrument_id text,p_strategy_id text,
 p_instance_id text,p_expires_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
        c public.strategy_instrument_claims%ROWTYPE;
        existing public.symbol_risk_configuration_leases%ROWTYPE;
        fresh public.account_reconciliation_runs%ROWTYPE;
        snapshot public.venue_account_snapshots%ROWTYPE;
        v_generation bigint; v_lease_id uuid; shared_owner_claim boolean:=false;
        symbol_unsafe boolean:=false;
        open_rows jsonb; position_rows jsonb;
BEGIN
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503';
 END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 PERFORM pg_advisory_xact_lock(hashtextextended(
  lower(r.pool_key)||E'\x1f'||upper(r.instrument_id),0));
 PERFORM 1 FROM public.strategy_instrument_claims symbol_claim
  WHERE lower(symbol_claim.pool_key)=lower(r.pool_key)
    AND symbol_claim.epoch_id=r.epoch_id
    AND upper(symbol_claim.instrument_id)=upper(r.instrument_id)
  ORDER BY symbol_claim.claim_id FOR UPDATE;
 PERFORM 1 FROM public.capital_reservations symbol_reservation
  WHERE symbol_reservation.pool_id=r.pool_id
    AND symbol_reservation.epoch_id=r.epoch_id
    AND upper(symbol_reservation.instrument_id)=upper(r.instrument_id)
  ORDER BY symbol_reservation.reservation_id FOR UPDATE;
 PERFORM 1 FROM public.order_events symbol_order
  WHERE symbol_order.pool_id=r.pool_id AND symbol_order.epoch_id=r.epoch_id
    AND upper(symbol_order.instrument_id)=upper(r.instrument_id)
  ORDER BY symbol_order.id FOR UPDATE;
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id FOR UPDATE;
 SELECT * INTO c FROM public.strategy_instrument_claims
  WHERE claim_id=r.claim_id FOR UPDATE;
 shared_owner_claim:=c.reservation_id IS DISTINCT FROM r.reservation_id;
 IF p_expires_at IS NULL OR NOT isfinite(p_expires_at)
    OR p_expires_at<=clock_timestamp()
    OR p_expires_at>clock_timestamp()+interval '15 minutes' THEN
  RAISE EXCEPTION 'symbol risk lease requires a finite future bounded expiry'
   USING ERRCODE='23514';
 END IF;
 IF r.state<>'HELD'
    OR r.held_quantity IS DISTINCT FROM r.approved_quantity
    OR r.committed_quantity<>0
    OR r.expires_at<=clock_timestamp()
    OR p_expires_at>r.expires_at
    OR lower(r.pool_key) IS DISTINCT FROM lower(trim(p_pool_key))
    OR upper(r.instrument_id) IS DISTINCT FROM upper(trim(p_instrument_id))
    OR r.strategy_id IS DISTINCT FROM trim(p_strategy_id)
    OR c.claim_id IS NULL OR NOT c.active
    OR (shared_owner_claim AND c.lifecycle_state<>'ACTIVE')
    OR (NOT shared_owner_claim AND c.lifecycle_state<>'PROVISIONAL')
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR upper(c.instrument_id) IS DISTINCT FROM upper(r.instrument_id)
    OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.position_side IS DISTINCT FROM r.position_side
    OR p_instance_id IS NULL OR btrim(p_instance_id)=''
    OR p_instance_id IS DISTINCT FROM btrim(p_instance_id) THEN
  RAISE EXCEPTION 'symbol risk lease requires an exact held reservation and claim'
   USING ERRCODE='23514';
 END IF;
 SELECT * INTO fresh FROM public.account_reconciliation_runs
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id
    AND operation_kind='RECONCILIATION'
  ORDER BY created_at DESC LIMIT 1;
 SELECT * INTO snapshot FROM public.venue_account_snapshots
  WHERE id=fresh.source_snapshot_id AND pool_id=r.pool_id AND epoch_id=r.epoch_id;
 IF fresh.status IS DISTINCT FROM 'HEALTHY'
    OR NOT COALESCE(fresh.entry_authorization_enabled,false)
    OR snapshot.freshness_state IS DISTINCT FROM 'FRESH'
    OR fresh.source_fresh_at IS DISTINCT FROM snapshot.fetched_at
    OR fresh.evidence_watermark IS DISTINCT FROM snapshot.raw_payload_hash
    OR snapshot.fetched_at<clock_timestamp()-interval '30 seconds'
    OR snapshot.source_event_time<clock_timestamp()-interval '30 seconds'
    OR snapshot.fetched_at>clock_timestamp()+interval '1 second'
    OR snapshot.source_event_time>clock_timestamp()+interval '1 second'
    OR jsonb_typeof(snapshot.raw_payload->'open_orders') IS DISTINCT FROM 'array'
    OR jsonb_typeof(snapshot.raw_payload->'positions') IS DISTINCT FROM 'array' THEN
  RAISE EXCEPTION 'signed symbol exposure evidence is unsafe'
   USING ERRCODE='23514';
 END IF;
 open_rows:=snapshot.raw_payload->'open_orders';
 position_rows:=snapshot.raw_payload->'positions';
 IF EXISTS(
   SELECT 1 FROM jsonb_array_elements(open_rows) evidence
    WHERE jsonb_typeof(evidence) IS DISTINCT FROM 'object'
      OR NOT (evidence?'instrument_id' OR evidence?'symbol')
      OR (evidence?'instrument_id' AND (
       jsonb_typeof(evidence->'instrument_id') IS DISTINCT FROM 'string'
       OR btrim(evidence->>'instrument_id')=''
       OR evidence->>'instrument_id' IS DISTINCT FROM btrim(evidence->>'instrument_id')
       OR evidence->>'instrument_id' !~ '^[A-Za-z0-9][A-Za-z0-9_.-]*$'))
      OR (evidence?'symbol' AND (
       jsonb_typeof(evidence->'symbol') IS DISTINCT FROM 'string'
       OR btrim(evidence->>'symbol')=''
       OR evidence->>'symbol' IS DISTINCT FROM btrim(evidence->>'symbol')
       OR evidence->>'symbol' !~ '^[A-Za-z0-9][A-Za-z0-9_.-]*$'))
      OR (evidence?'instrument_id' AND evidence?'symbol'
       AND upper(evidence->>'instrument_id')<>upper(evidence->>'symbol')))
    OR EXISTS(
   SELECT 1 FROM jsonb_array_elements(position_rows) evidence
    WHERE jsonb_typeof(evidence) IS DISTINCT FROM 'object'
      OR NOT (evidence?'instrument_id' OR evidence?'symbol')
      OR (evidence?'instrument_id' AND (
       jsonb_typeof(evidence->'instrument_id') IS DISTINCT FROM 'string'
       OR btrim(evidence->>'instrument_id')=''
       OR evidence->>'instrument_id' IS DISTINCT FROM btrim(evidence->>'instrument_id')
       OR evidence->>'instrument_id' !~ '^[A-Za-z0-9][A-Za-z0-9_.-]*$'))
      OR (evidence?'symbol' AND (
       jsonb_typeof(evidence->'symbol') IS DISTINCT FROM 'string'
       OR btrim(evidence->>'symbol')=''
       OR evidence->>'symbol' IS DISTINCT FROM btrim(evidence->>'symbol')
       OR evidence->>'symbol' !~ '^[A-Za-z0-9][A-Za-z0-9_.-]*$'))
      OR (evidence?'instrument_id' AND evidence?'symbol'
       AND upper(evidence->>'instrument_id')<>upper(evidence->>'symbol'))) THEN
  RAISE EXCEPTION 'signed symbol exposure evidence is unsafe'
   USING ERRCODE='23514';
 END IF;
 IF EXISTS(
   SELECT 1 FROM jsonb_array_elements(open_rows) open_order
    WHERE upper(COALESCE(open_order->>'instrument_id',open_order->>'symbol')) IN(
      upper(r.instrument_id),upper(split_part(r.instrument_id,'-',1)),
      upper(split_part(r.instrument_id,'.',1)))
     AND (upper(COALESCE(open_order->>'side','')) NOT IN('BUY','SELL')
       OR upper(COALESCE(
            open_order->>'position_side',open_order->>'positionSide',''))
            NOT IN('LONG','SHORT','BOTH')
       OR (open_order?'close_position'
        AND jsonb_typeof(open_order->'close_position') IS DISTINCT FROM 'boolean')
       OR (COALESCE(open_order->>'close_position','false')<>'true' AND (
        COALESCE(open_order->>'original_quantity',open_order->>'origQty',
                 open_order->>'quantity','')
          !~ '^(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?$'
        OR COALESCE(open_order->>'executed_quantity',open_order->>'executedQty','')
          !~ '^(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?$')))) THEN
  RAISE EXCEPTION 'signed symbol exposure evidence is unsafe'
   USING ERRCODE='23514';
 END IF;
 IF EXISTS(
   SELECT 1 FROM jsonb_array_elements(position_rows) position
    WHERE upper(COALESCE(position->>'instrument_id',position->>'symbol')) IN(
      upper(r.instrument_id),upper(split_part(r.instrument_id,'-',1)),
      upper(split_part(r.instrument_id,'.',1)))
     AND (upper(COALESCE(
            position->>'position_side',position->>'positionSide',''))
            NOT IN('LONG','SHORT','BOTH')
       OR COALESCE(position->>'quantity',position->>'positionAmt','')
            !~ '^-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?$')) THEN
  RAISE EXCEPTION 'signed symbol exposure evidence is unsafe'
   USING ERRCODE='23514';
 END IF;
 symbol_unsafe:=
  EXISTS(SELECT 1 FROM public.strategy_instrument_claims symbol_claim
   WHERE lower(symbol_claim.pool_key)=lower(r.pool_key)
     AND symbol_claim.epoch_id=r.epoch_id
     AND upper(symbol_claim.instrument_id)=upper(r.instrument_id)
     AND symbol_claim.active AND symbol_claim.lifecycle_state<>'RELEASED'
     AND symbol_claim.claim_id<>r.claim_id)
  OR EXISTS(SELECT 1 FROM public.capital_reservations symbol_reservation
   WHERE symbol_reservation.pool_id=r.pool_id
     AND symbol_reservation.epoch_id=r.epoch_id
     AND upper(symbol_reservation.instrument_id)=upper(r.instrument_id)
     AND symbol_reservation.state<>'RELEASED'
     AND symbol_reservation.claim_id<>r.claim_id)
  OR EXISTS(
   SELECT 1 FROM public.order_events symbol_order
    WHERE symbol_order.pool_id=r.pool_id AND symbol_order.epoch_id=r.epoch_id
      AND upper(symbol_order.instrument_id)=upper(r.instrument_id)
      AND symbol_order.event_type NOT IN(
       'ENTRY_INTENT','FILLED','CANCELED','CANCELLED','REJECTED','DENIED',
       'EXPIRED','CLOSED')
      AND NOT EXISTS(
       SELECT 1 FROM public.order_events terminal
        WHERE terminal.pool_id=symbol_order.pool_id
          AND terminal.epoch_id=symbol_order.epoch_id
          AND terminal.strategy_id=symbol_order.strategy_id
          AND terminal.instrument_id=symbol_order.instrument_id
          AND terminal.client_order_id=symbol_order.client_order_id
          AND terminal.id>symbol_order.id
          AND terminal.event_type IN(
           'FILLED','CANCELED','CANCELLED','REJECTED','DENIED','EXPIRED','CLOSED')))
  OR EXISTS(
   SELECT 1 FROM jsonb_array_elements(open_rows) open_order
    WHERE upper(COALESCE(open_order->>'instrument_id',open_order->>'symbol')) IN(
      upper(r.instrument_id),upper(split_part(r.instrument_id,'-',1)),
      upper(split_part(r.instrument_id,'.',1))))
  OR EXISTS(
   SELECT 1 FROM jsonb_array_elements(position_rows) position
    WHERE upper(COALESCE(position->>'instrument_id',position->>'symbol')) IN(
      upper(r.instrument_id),upper(split_part(r.instrument_id,'-',1)),
      upper(split_part(r.instrument_id,'.',1)))
      AND (COALESCE(position->>'quantity',position->>'positionAmt'))::numeric<>0
      AND NOT (shared_owner_claim
       AND upper(COALESCE(
        position->>'position_side',position->>'positionSide',''))
          =r.position_side));
 IF symbol_unsafe THEN
  RAISE EXCEPTION 'symbol-wide risk mutation is unsafe' USING ERRCODE='23514';
 END IF;
 IF r.lease_id IS NOT NULL THEN
  SELECT * INTO existing FROM public.symbol_risk_configuration_leases
   WHERE lease_id=r.lease_id AND fencing_generation=r.lease_fencing_generation
   FOR UPDATE;
  IF existing.state='HELD' AND existing.expires_at>clock_timestamp()
     AND existing.owner_instance_id=p_instance_id THEN
   RETURN jsonb_build_object('lease_id',existing.lease_id,
    'fencing_generation',existing.fencing_generation,'state',existing.state,
    'reservation_id',r.reservation_id,'replayed',true);
  ELSIF existing.state<>'RELEASED' THEN
   RAISE EXCEPTION 'symbol risk lease recovery is required'
    USING ERRCODE='40001';
  END IF;
 END IF;
 IF EXISTS(SELECT 1 FROM public.symbol_risk_configuration_leases l WHERE l.pool_id=r.pool_id
   AND upper(instrument_id)=upper(r.instrument_id) AND state<>'RELEASED') THEN
  RAISE EXCEPTION 'symbol risk lease already held' USING ERRCODE='23505'; END IF;
 SELECT COALESCE(max(fencing_generation),0)+1 INTO v_generation
  FROM public.symbol_risk_configuration_leases WHERE pool_id=r.pool_id
   AND upper(instrument_id)=upper(r.instrument_id);
 INSERT INTO public.symbol_risk_configuration_leases(pool_id,epoch_id,pool_key,
  instrument_id,owner_strategy_id,owner_instance_id,state,fencing_generation,expires_at)
 VALUES(r.pool_id,r.epoch_id,r.pool_key,upper(r.instrument_id),r.strategy_id,
  p_instance_id,'HELD',v_generation,p_expires_at) RETURNING lease_id INTO v_lease_id;
 UPDATE public.capital_reservations SET lease_id=v_lease_id,
  lease_fencing_generation=v_generation,updated_at=clock_timestamp()
  WHERE reservation_id=r.reservation_id;
 RETURN jsonb_build_object('lease_id',v_lease_id,'fencing_generation',v_generation,
  'state','HELD','reservation_id',r.reservation_id,'replayed',false);
END
$function$;
ALTER FUNCTION public.acquire_symbol_risk_configuration_lease(uuid,text,text,text,text,timestamptz)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.acquire_symbol_risk_configuration_lease(uuid,text,text,text,text,timestamptz)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.transition_symbol_risk_configuration_lease(
 p_lease_id uuid,p_generation bigint,p_expected_state text,p_next_state text,p_mutation_kind text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE l public.symbol_risk_configuration_leases%ROWTYPE;
BEGIN SELECT * INTO l FROM public.symbol_risk_configuration_leases
 WHERE lease_id=p_lease_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'symbol lease is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(l.pool_id,l.epoch_id);
 SELECT * INTO l FROM public.symbol_risk_configuration_leases
  WHERE lease_id=p_lease_id FOR UPDATE;
 IF l.fencing_generation IS DISTINCT FROM p_generation
    OR l.state IS DISTINCT FROM p_expected_state THEN
  RAISE EXCEPTION 'symbol lease fencing conflict' USING ERRCODE='40001'; END IF;
 UPDATE public.symbol_risk_configuration_leases SET state=p_next_state,
  mutation_kind=COALESCE(p_mutation_kind,mutation_kind),updated_at=clock_timestamp(),
  confirmed_at=CASE WHEN p_next_state='RELEASED' THEN clock_timestamp() ELSE confirmed_at END
 WHERE lease_id=p_lease_id RETURNING * INTO l;
 RETURN jsonb_build_object('lease_id',l.lease_id,'fencing_generation',l.fencing_generation,'state',l.state);
END
$function$;
ALTER FUNCTION public.transition_symbol_risk_configuration_lease(uuid,bigint,text,text,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.transition_symbol_risk_configuration_lease(uuid,bigint,text,text,text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.expire_symbol_risk_configuration_leases(
 p_pool_key text
) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE p public.accounting_pools%ROWTYPE;
        e public.accounting_epochs%ROWTYPE; affected bigint;
BEGIN
 SELECT * INTO p FROM public.accounting_pools
  WHERE lower(pool_key)=lower(trim(p_pool_key));
 SELECT * INTO e FROM public.accounting_epochs
  WHERE pool_id=p.id AND state<>'CLOSED';
 IF e.id IS NULL THEN RETURN 0; END IF;
 PERFORM public.lock_accounting_pool_epoch(p.id,e.id);
 UPDATE public.symbol_risk_configuration_leases
  SET state='RECOVERY_REQUIRED',updated_at=clock_timestamp()
  WHERE pool_id=p.id AND epoch_id=e.id AND state IN('HELD','MUTATING')
   AND expires_at<=clock_timestamp();
 GET DIAGNOSTICS affected=ROW_COUNT;
 RETURN affected;
END
$function$;
ALTER FUNCTION public.expire_symbol_risk_configuration_leases(text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.expire_symbol_risk_configuration_leases(text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.activate_strategy_instrument_claim(
 p_reservation_id uuid,p_client_order_id text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE; c public.strategy_instrument_claims%ROWTYPE;
        shared_owner_claim boolean:=false;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO c FROM public.strategy_instrument_claims
  WHERE claim_id=r.claim_id FOR UPDATE;
 shared_owner_claim:=c.reservation_id IS DISTINCT FROM r.reservation_id;
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id FOR UPDATE;
 IF r.expires_at<=clock_timestamp() THEN
  RAISE EXCEPTION 'claim activation or reservation hold is stale'
   USING ERRCODE='40001';
 END IF;
 IF r.state='SUBMITTING' AND c.active
    AND r.client_order_id IS NOT DISTINCT FROM p_client_order_id THEN
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
    'claim_id',c.claim_id,'claim_state',c.lifecycle_state,'replayed',true);
 END IF;
 IF r.state<>'HELD'
    OR c.claim_id IS NULL
    OR (shared_owner_claim AND (NOT c.active
      OR (r.order_class='ENTRY_INCREASE' AND c.lifecycle_state<>'ACTIVE')
      OR (r.order_class='SPOT_SELL' AND c.lifecycle_state='RELEASED')))
    OR (NOT shared_owner_claim AND c.lifecycle_state<>'PROVISIONAL')
    OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR upper(c.instrument_id) IS DISTINCT FROM upper(r.instrument_id)
    OR c.position_side IS DISTINCT FROM r.position_side
    OR p_client_order_id IS NULL OR p_client_order_id<>btrim(p_client_order_id)
    OR p_client_order_id='' OR r.held_quantity+r.committed_quantity<>r.approved_quantity
    OR r.committed_quantity<>0
    OR (r.lease_id IS NOT NULL AND NOT EXISTS(
      SELECT 1 FROM public.symbol_risk_configuration_leases lease
       WHERE lease.lease_id=r.lease_id
        AND lease.fencing_generation=r.lease_fencing_generation
        AND lease.state='RELEASED')) THEN
  RAISE EXCEPTION 'claim activation or reservation hold is stale' USING ERRCODE='40001';
 END IF;
 IF NOT shared_owner_claim THEN
  UPDATE public.strategy_instrument_claims SET lifecycle_state='ACTIVE',active=true,
   updated_at=clock_timestamp() WHERE claim_id=c.claim_id;
 END IF;
 UPDATE public.capital_reservations SET state='SUBMITTING',client_order_id=p_client_order_id,
  updated_at=clock_timestamp() WHERE reservation_id=r.reservation_id;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state','SUBMITTING',
   'claim_id',c.claim_id,'claim_state',CASE WHEN shared_owner_claim
     THEN c.lifecycle_state ELSE 'ACTIVE' END,'replayed',false);
END
$function$;
ALTER FUNCTION public.activate_strategy_instrument_claim(uuid,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.activate_strategy_instrument_claim(uuid,text) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.mark_strategy_reservation_submitting(
 p_reservation_id uuid,p_client_order_id text
) RETURNS jsonb LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
 SELECT public.activate_strategy_instrument_claim($1,$2)
$function$;
ALTER FUNCTION public.mark_strategy_reservation_submitting(uuid,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.mark_strategy_reservation_submitting(uuid,text) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.mark_strategy_reservation_submitted(
 p_reservation_id uuid,p_client_order_id text,p_venue_order_id text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id FOR UPDATE;
 IF r.state='SUBMITTED' AND r.client_order_id IS NOT DISTINCT FROM p_client_order_id
    AND r.venue_order_id IS NOT DISTINCT FROM p_venue_order_id THEN
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,'replayed',true);
 END IF;
 IF r.state<>'SUBMITTING' OR r.client_order_id IS DISTINCT FROM p_client_order_id
    OR p_venue_order_id IS NULL OR p_venue_order_id<>btrim(p_venue_order_id)
    OR p_venue_order_id='' OR r.held_quantity+r.committed_quantity<>r.approved_quantity THEN
  RAISE EXCEPTION 'submitted reservation identity or hold is stale' USING ERRCODE='40001';
 END IF;
 UPDATE public.capital_reservations SET state='SUBMITTED',venue_order_id=p_venue_order_id,
  updated_at=clock_timestamp() WHERE reservation_id=p_reservation_id;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state','SUBMITTED','replayed',false);
END
$function$;
ALTER FUNCTION public.mark_strategy_reservation_submitted(uuid,text,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.mark_strategy_reservation_submitted(uuid,text,text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public._capital_reservation_reconciliation_proof(
 p_reservation_id uuid
) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
 pool public.accounting_pools%ROWTYPE;
 fresh public.account_reconciliation_runs%ROWTYPE;
 snapshot public.venue_account_snapshots%ROWTYPE;
 evidence_fresh boolean:=false; collections_valid boolean:=false;
 signed_rows_valid boolean:=false;
 open_orders_valid boolean:=false; positions_valid boolean:=false;
 inventory_valid boolean:=false; open_order boolean:=false;
 nonzero_position boolean:=false; flat_position boolean:=false;
 matched_position_count bigint:=0; nonzero_position_count bigint:=0;
 flat_position_count bigint:=0;
 terminal_order boolean:=false; filled_order boolean:=false;
 consumed_fill_proof boolean:=false;
 spot_buy_physical_reflection boolean:=false;
 spot_buy_lot_proof boolean:=false;
 signed_asset_quantity numeric:=0;
 strategy_leaf_quantity numeric:=0;
 unmaterialized_fill_quantity numeric:=0;
 house_unallocated_quantity numeric:=0;
 no_fill_terminal boolean:=false; spot_commitment_clear boolean:=false;
 open_rows jsonb:='[]'::jsonb; position_rows jsonb:='[]'::jsonb;
 inventory_rows jsonb:='[]'::jsonb;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 SELECT * INTO pool FROM public.accounting_pools WHERE id=r.pool_id;
 SELECT * INTO fresh FROM public.account_reconciliation_runs
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id
   AND operation_kind='RECONCILIATION' ORDER BY created_at DESC LIMIT 1;
 SELECT * INTO snapshot FROM public.venue_account_snapshots
  WHERE id=fresh.source_snapshot_id AND pool_id=r.pool_id AND epoch_id=r.epoch_id;
 open_orders_valid:=jsonb_typeof(snapshot.raw_payload->'open_orders')='array';
 positions_valid:=pool.pool_kind<>'FUTURES'
   OR jsonb_typeof(snapshot.raw_payload->'positions')='array';
 inventory_valid:=pool.pool_kind<>'SPOT'
   OR (r.reservation_asset=pool.asset
       AND NOT (r.order_class='ENTRY_INCREASE' AND r.side='BUY'))
   OR jsonb_typeof(snapshot.raw_payload->'inventory')='array';
 collections_valid:=open_orders_valid AND positions_valid AND inventory_valid;
 IF collections_valid THEN
  open_rows:=snapshot.raw_payload->'open_orders';
  IF pool.pool_kind='FUTURES' THEN
   position_rows:=snapshot.raw_payload->'positions';
  ELSIF jsonb_typeof(snapshot.raw_payload->'inventory')='array' THEN
   inventory_rows:=snapshot.raw_payload->'inventory';
  END IF;
  -- These collections are account-wide signed evidence.  Reject every
  -- malformed row, including an apparently unrelated extra row, rather than
  -- allowing ambiguous input to prove that the reservation exposure is clear.
  signed_rows_valid:=NOT EXISTS(
   SELECT 1 FROM jsonb_array_elements(open_rows) evidence
    WHERE jsonb_typeof(evidence) IS DISTINCT FROM 'object'
      OR NOT (evidence?'instrument_id' OR evidence?'symbol')
      OR jsonb_typeof(COALESCE(
           evidence->'instrument_id',evidence->'symbol')) IS DISTINCT FROM 'string'
      OR btrim(COALESCE(
           evidence->>'instrument_id',evidence->>'symbol',''))=''
      OR COALESCE(evidence->>'instrument_id',evidence->>'symbol','')
           IS DISTINCT FROM btrim(COALESCE(
             evidence->>'instrument_id',evidence->>'symbol',''))
      OR COALESCE(evidence->>'instrument_id',evidence->>'symbol','')
           !~ '^[A-Za-z0-9][A-Za-z0-9_.-]*$'
      OR (evidence?'instrument_id' AND evidence?'symbol'
       AND upper(evidence->>'instrument_id')<>upper(evidence->>'symbol'))
      OR NOT (evidence?'client_order_id' OR evidence?'clientOrderId')
      OR jsonb_typeof(COALESCE(
           evidence->'client_order_id',evidence->'clientOrderId'))
           IS DISTINCT FROM 'string'
      OR btrim(COALESCE(
           evidence->>'client_order_id',evidence->>'clientOrderId',''))=''
      OR COALESCE(evidence->>'client_order_id',evidence->>'clientOrderId','')
           IS DISTINCT FROM btrim(COALESCE(
             evidence->>'client_order_id',evidence->>'clientOrderId',''))
      OR (evidence?'client_order_id' AND evidence?'clientOrderId'
       AND evidence->>'client_order_id' IS DISTINCT FROM evidence->>'clientOrderId')
      OR NOT (evidence?'venue_order_id' OR evidence?'orderId')
      OR jsonb_typeof(COALESCE(
           evidence->'venue_order_id',evidence->'orderId')) IS DISTINCT FROM 'string'
      OR btrim(COALESCE(
           evidence->>'venue_order_id',evidence->>'orderId',''))=''
      OR COALESCE(evidence->>'venue_order_id',evidence->>'orderId','')
           IS DISTINCT FROM btrim(COALESCE(
             evidence->>'venue_order_id',evidence->>'orderId',''))
      OR (evidence?'venue_order_id' AND evidence?'orderId'
       AND evidence->>'venue_order_id' IS DISTINCT FROM evidence->>'orderId')
      OR NOT (evidence?'position_side' OR evidence?'positionSide')
      OR jsonb_typeof(COALESCE(
           evidence->'position_side',evidence->'positionSide'))
           IS DISTINCT FROM 'string'
      OR upper(COALESCE(
           evidence->>'position_side',evidence->>'positionSide',''))
           NOT IN('LONG','SHORT','BOTH')
      OR (evidence?'position_side' AND evidence?'positionSide'
       AND upper(evidence->>'position_side')<>upper(evidence->>'positionSide'))
  ) AND (pool.pool_kind<>'FUTURES' OR NOT EXISTS(
   SELECT 1 FROM jsonb_array_elements(position_rows) evidence
    WHERE jsonb_typeof(evidence) IS DISTINCT FROM 'object'
      OR NOT (evidence?'instrument_id' OR evidence?'symbol')
      OR jsonb_typeof(COALESCE(
           evidence->'instrument_id',evidence->'symbol')) IS DISTINCT FROM 'string'
      OR btrim(COALESCE(
           evidence->>'instrument_id',evidence->>'symbol',''))=''
      OR COALESCE(evidence->>'instrument_id',evidence->>'symbol','')
           IS DISTINCT FROM btrim(COALESCE(
             evidence->>'instrument_id',evidence->>'symbol',''))
      OR COALESCE(evidence->>'instrument_id',evidence->>'symbol','')
           !~ '^[A-Za-z0-9][A-Za-z0-9_.-]*$'
      OR (evidence?'instrument_id' AND evidence?'symbol'
       AND upper(evidence->>'instrument_id')<>upper(evidence->>'symbol'))
      OR NOT (evidence?'position_side' OR evidence?'positionSide')
      OR jsonb_typeof(COALESCE(
           evidence->'position_side',evidence->'positionSide'))
           IS DISTINCT FROM 'string'
      OR upper(COALESCE(
           evidence->>'position_side',evidence->>'positionSide',''))
           NOT IN('LONG','SHORT','BOTH')
      OR (evidence?'position_side' AND evidence?'positionSide'
       AND upper(evidence->>'position_side')<>upper(evidence->>'positionSide'))
      OR NOT (evidence?'quantity' OR evidence?'positionAmt')
      OR jsonb_typeof(COALESCE(evidence->'quantity',evidence->'positionAmt'))
           IS DISTINCT FROM 'string'
      OR COALESCE(evidence->>'quantity',evidence->>'positionAmt','')
           !~ '^-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?$'
      OR (evidence?'quantity' AND evidence?'positionAmt'
       AND evidence->>'quantity' IS DISTINCT FROM evidence->>'positionAmt')
  )) AND (
   pool.pool_kind<>'SPOT'
   OR (r.reservation_asset=pool.asset
       AND NOT (r.order_class='ENTRY_INCREASE' AND r.side='BUY'))
   OR NOT EXISTS(
    SELECT 1 FROM jsonb_array_elements(inventory_rows) evidence
     WHERE jsonb_typeof(evidence) IS DISTINCT FROM 'object'
       OR NOT evidence?'asset'
       OR jsonb_typeof(evidence->'asset') IS DISTINCT FROM 'string'
       OR btrim(COALESCE(evidence->>'asset',''))=''
       OR evidence->>'asset' IS DISTINCT FROM btrim(evidence->>'asset')
       OR evidence->>'asset' !~ '^[A-Za-z0-9][A-Za-z0-9_.-]*$'
       OR NOT evidence?'free'
       OR jsonb_typeof(evidence->'free') IS DISTINCT FROM 'string'
       OR COALESCE(evidence->>'free','')
            !~ '^(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?$'
       OR NOT evidence?'locked'
       OR jsonb_typeof(evidence->'locked') IS DISTINCT FROM 'string'
       OR COALESCE(evidence->>'locked','')
            !~ '^(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?$'
   )
  );
 END IF;
 evidence_fresh:=fresh.status IS NOT DISTINCT FROM 'HEALTHY'
    AND snapshot.id IS NOT NULL AND snapshot.freshness_state IS NOT DISTINCT FROM 'FRESH'
    AND fresh.source_fresh_at IS NOT DISTINCT FROM snapshot.fetched_at
    AND snapshot.fetched_at>=clock_timestamp()-interval '30 seconds'
    AND snapshot.source_event_time>=clock_timestamp()-interval '30 seconds'
    AND snapshot.fetched_at<=clock_timestamp()+interval '1 second'
    AND snapshot.source_event_time<=clock_timestamp()+interval '1 second'
    AND collections_valid
    AND signed_rows_valid;
 IF evidence_fresh THEN
  SELECT EXISTS(
   SELECT 1 FROM jsonb_array_elements(open_rows) row
    WHERE COALESCE(row->>'instrument_id',row->>'symbol') IN(
       r.instrument_id,split_part(r.instrument_id,'-',1),split_part(r.instrument_id,'.',1))
     AND COALESCE(row->>'client_order_id',row->>'clientOrderId')=r.client_order_id
     AND COALESCE(row->>'venue_order_id',row->>'orderId')=r.venue_order_id
     AND upper(COALESCE(row->>'position_side',row->>'positionSide',r.position_side))
         IN(r.position_side,'BOTH')
  ) INTO open_order;
  IF pool.pool_kind='FUTURES' THEN
   SELECT count(*),
     count(*) FILTER (WHERE COALESCE(pos->>'quantity',pos->>'positionAmt','')
       ~ '^-?(0|[1-9][0-9]*)(\.[0-9]+)?$'
       AND (COALESCE(pos->>'quantity',pos->>'positionAmt'))::numeric<>0),
     count(*) FILTER (WHERE COALESCE(pos->>'quantity',pos->>'positionAmt','')
       ~ '^-?(0|[1-9][0-9]*)(\.[0-9]+)?$'
       AND (COALESCE(pos->>'quantity',pos->>'positionAmt'))::numeric=0)
    INTO matched_position_count,nonzero_position_count,flat_position_count
    FROM jsonb_array_elements(position_rows) pos
     WHERE COALESCE(pos->>'instrument_id',pos->>'symbol') IN(
        r.instrument_id,split_part(r.instrument_id,'-',1),split_part(r.instrument_id,'.',1))
      AND upper(COALESCE(pos->>'position_side',pos->>'positionSide',r.position_side))
          IN(r.position_side,'BOTH');
   nonzero_position:=matched_position_count=1
     AND nonzero_position_count=1 AND flat_position_count=0;
   flat_position:=matched_position_count=1
     AND flat_position_count=1 AND nonzero_position_count=0;
  ELSE
   IF r.reservation_asset=pool.asset THEN
    spot_commitment_clear:=snapshot.spot_locked IS NOT NULL AND snapshot.spot_locked=0;
   ELSE
    SELECT EXISTS(
     SELECT 1 FROM jsonb_array_elements(inventory_rows) balance
      WHERE upper(balance->>'asset')=r.reservation_asset
       AND COALESCE(balance->>'locked','') ~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
       AND (balance->>'locked')::numeric=0
    ) INTO spot_commitment_clear;
   END IF;
  END IF;
 END IF;
 SELECT EXISTS(
  SELECT 1 FROM public.order_events terminal
   WHERE terminal.pool_id=r.pool_id AND terminal.epoch_id=r.epoch_id
    AND terminal.strategy_id=r.strategy_id
    AND terminal.instrument_id=r.instrument_id
    AND terminal.client_order_id=r.client_order_id
    AND terminal.venue_order_id IS NOT DISTINCT FROM r.venue_order_id
    AND terminal.event_type IN('FILLED','CANCELED','CANCELLED','REJECTED','DENIED','EXPIRED')
 ) INTO terminal_order;
 SELECT EXISTS(
  SELECT 1 FROM public.order_events terminal
   WHERE terminal.pool_id=r.pool_id AND terminal.epoch_id=r.epoch_id
    AND terminal.strategy_id=r.strategy_id
    AND terminal.instrument_id=r.instrument_id
    AND terminal.client_order_id=r.client_order_id
    AND terminal.venue_order_id IS NOT DISTINCT FROM r.venue_order_id
    AND terminal.event_type='FILLED'
 ) INTO filled_order;
 SELECT EXISTS(
  SELECT 1
   FROM public.order_events fill
   CROSS JOIN LATERAL jsonb_array_elements(r.consumed_fill_evidence) evidence(value)
   WHERE fill.pool_id=r.pool_id AND fill.epoch_id=r.epoch_id
    AND fill.strategy_id=r.strategy_id AND fill.instrument_id=r.instrument_id
    AND fill.client_order_id=r.client_order_id
    AND fill.venue_order_id IS NOT DISTINCT FROM r.venue_order_id
    AND fill.event_type='FILLED'
    AND evidence.value->>'evidence_kind' IS NULL
    AND evidence.value->>'order_event_id'=fill.id::text
 ) INTO consumed_fill_proof;
 IF evidence_fresh AND pool.pool_kind='SPOT'
    AND r.order_class='ENTRY_INCREASE' AND r.side='BUY'
    AND consumed_fill_proof THEN
  SELECT EXISTS(
   SELECT 1
    FROM public.order_events fill
    JOIN public.strategy_inventory_lots lot
      ON lot.order_event_id=fill.id
     AND lot.pool_id=fill.pool_id AND lot.epoch_id=fill.epoch_id
     AND lot.strategy_id=fill.strategy_id
     AND lot.instrument_id=fill.instrument_id
   WHERE fill.pool_id=r.pool_id AND fill.epoch_id=r.epoch_id
    AND fill.strategy_id=r.strategy_id AND fill.instrument_id=r.instrument_id
    AND fill.client_order_id=r.client_order_id
    AND fill.venue_order_id=r.venue_order_id
    AND fill.event_type='FILLED'
  ) INTO spot_buy_lot_proof;
  SELECT COALESCE(sum(current.remaining_base_quantity),0)
   INTO strategy_leaf_quantity
   FROM public.strategy_inventory_lots current
   WHERE current.pool_id=r.pool_id AND current.epoch_id=r.epoch_id
    AND current.asset=(SELECT lot.asset FROM public.strategy_inventory_lots lot
      JOIN public.order_events fill ON fill.id=lot.order_event_id
      WHERE fill.pool_id=r.pool_id AND fill.epoch_id=r.epoch_id
       AND fill.strategy_id=r.strategy_id AND fill.instrument_id=r.instrument_id
       AND fill.client_order_id=r.client_order_id
       AND fill.venue_order_id=r.venue_order_id AND fill.event_type='FILLED'
      ORDER BY lot.created_at,lot.lot_id LIMIT 1)
    AND current.remaining_base_quantity>0
    AND NOT EXISTS(SELECT 1 FROM public.strategy_inventory_lots successor
      WHERE successor.supersedes_lot_id=current.lot_id);
  SELECT COALESCE(sum(CASE
    WHEN COALESCE(evidence.value->>'filled_quantity','')
      ~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
    THEN (evidence.value->>'filled_quantity')::numeric ELSE 0 END),0)
   INTO unmaterialized_fill_quantity
   FROM public.capital_reservations pending
   CROSS JOIN LATERAL jsonb_array_elements(pending.consumed_fill_evidence)
     evidence(value)
   JOIN public.order_events fill
     ON fill.id=CASE WHEN COALESCE(evidence.value->>'order_event_id','')
          ~ '^[1-9][0-9]*$' THEN (evidence.value->>'order_event_id')::bigint END
    AND fill.pool_id=pending.pool_id AND fill.epoch_id=pending.epoch_id
   WHERE pending.pool_id=r.pool_id AND pending.epoch_id=r.epoch_id
    AND pending.order_class='ENTRY_INCREASE' AND pending.side='BUY'
    AND pending.state<>'RELEASED' AND pending.committed_quantity>0
    AND evidence.value->>'evidence_kind' IS NULL
    AND COALESCE(evidence.value->>'order_event_id','') ~ '^[1-9][0-9]*$'
    AND COALESCE(evidence.value->>'filled_quantity','')
        ~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
    AND NOT EXISTS(SELECT 1 FROM public.strategy_inventory_lots materialized
      WHERE materialized.order_event_id=fill.id);
  SELECT COALESCE(sum(posting.amount),0) INTO house_unallocated_quantity
   FROM public.accounting_postings posting
   WHERE posting.epoch_id=r.epoch_id AND posting.account_scope='HOUSE'
    AND posting.account_key='HOUSE/UNALLOCATED_ASSETS'
    AND posting.asset=(SELECT lot.asset FROM public.strategy_inventory_lots lot
      JOIN public.order_events fill ON fill.id=lot.order_event_id
      WHERE fill.pool_id=r.pool_id AND fill.epoch_id=r.epoch_id
       AND fill.strategy_id=r.strategy_id AND fill.instrument_id=r.instrument_id
       AND fill.client_order_id=r.client_order_id
       AND fill.venue_order_id=r.venue_order_id AND fill.event_type='FILLED'
      ORDER BY lot.created_at,lot.lot_id LIMIT 1);
  SELECT COALESCE(max(CASE
    WHEN COALESCE(balance->>'free','') ~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
     AND COALESCE(balance->>'locked','') ~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
    THEN (balance->>'free')::numeric+(balance->>'locked')::numeric ELSE 0 END),0)
   INTO signed_asset_quantity
   FROM jsonb_array_elements(inventory_rows) balance
   WHERE upper(balance->>'asset')=(SELECT lot.asset
      FROM public.strategy_inventory_lots lot
      JOIN public.order_events fill ON fill.id=lot.order_event_id
      WHERE fill.pool_id=r.pool_id AND fill.epoch_id=r.epoch_id
       AND fill.strategy_id=r.strategy_id AND fill.instrument_id=r.instrument_id
       AND fill.client_order_id=r.client_order_id
       AND fill.venue_order_id=r.venue_order_id AND fill.event_type='FILLED'
      ORDER BY lot.created_at,lot.lot_id LIMIT 1);
  spot_buy_physical_reflection:=spot_buy_lot_proof
   AND house_unallocated_quantity>=0
   AND signed_asset_quantity>=strategy_leaf_quantity
      +unmaterialized_fill_quantity+house_unallocated_quantity;
 END IF;
 SELECT EXISTS(
  SELECT 1 FROM public.order_events terminal
   WHERE terminal.pool_id=r.pool_id AND terminal.epoch_id=r.epoch_id
    AND terminal.strategy_id=r.strategy_id
    AND terminal.instrument_id=r.instrument_id
    AND terminal.client_order_id=r.client_order_id
    AND terminal.venue_order_id IS NOT DISTINCT FROM r.venue_order_id
    AND terminal.event_type IN('CANCELED','CANCELLED','REJECTED','DENIED','EXPIRED')
 ) INTO no_fill_terminal;
 -- A filled Spot ENTRY_INCREASE retains committed quote until the immutable
 -- inventory-lot chain proves an exact linked reduction.  A terminal partial
 -- fill may release only its obsolete held remainder here.
 RETURN jsonb_build_object(
  'fresh',evidence_fresh,'collections_valid',collections_valid,
  'signed_rows_valid',signed_rows_valid,
  'reflected_at',snapshot.fetched_at,
  'open_order',open_order,
  'reflection_ready',evidence_fresh AND (
    open_order OR (pool.pool_kind='FUTURES'
      AND jsonb_array_length(r.consumed_fill_evidence)>0 AND nonzero_position)
    OR (pool.pool_kind='SPOT' AND spot_buy_physical_reflection)),
  'terminal_order',terminal_order,'filled_order',filled_order,
  'no_fill_terminal',no_fill_terminal,
  'partial_fill_remainder_ready',evidence_fresh AND NOT open_order
    AND pool.pool_kind='SPOT' AND r.order_class='ENTRY_INCREASE'
    AND no_fill_terminal AND filled_order AND consumed_fill_proof
    AND r.held_quantity>0 AND r.committed_quantity>0,
  'finalization_ready',evidence_fresh AND terminal_order AND NOT open_order
    AND CASE pool.pool_kind WHEN 'FUTURES' THEN flat_position ELSE
      spot_commitment_clear AND CASE WHEN r.order_class='ENTRY_INCREASE' THEN
        no_fill_terminal AND (
          (NOT filled_order AND jsonb_array_length(r.consumed_fill_evidence)=0)
          OR (filled_order AND consumed_fill_proof
              AND r.held_quantity>0 AND r.committed_quantity>0))
      ELSE true END END);
END
$function$;
ALTER FUNCTION public._capital_reservation_reconciliation_proof(uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public._capital_reservation_reconciliation_proof(uuid)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.reflect_strategy_reservation_from_reconciliation(
 p_reservation_id uuid
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE; proof jsonb;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id FOR UPDATE;
 IF r.binance_reflected_at IS NOT NULL THEN
  RETURN jsonb_build_object('reservation_id',r.reservation_id,
   'reflected',true,'replayed',true,'reflected_at',r.binance_reflected_at);
 END IF;
 IF r.state NOT IN('SUBMITTED','PARTIALLY_FILLED','FILLED')
    OR r.client_order_id IS NULL OR r.venue_order_id IS NULL THEN
  RAISE EXCEPTION 'reservation is not eligible for signed reflection proof'
   USING ERRCODE='23514';
 END IF;
 proof:=public._capital_reservation_reconciliation_proof(p_reservation_id);
 IF NOT COALESCE((proof->>'reflection_ready')::boolean,false) THEN
  RAISE EXCEPTION 'signed venue reflection evidence is missing'
   USING ERRCODE='23514';
 END IF;
 UPDATE public.capital_reservations
 SET binance_reflected_at=(proof->>'reflected_at')::timestamptz,
  updated_at=clock_timestamp() WHERE reservation_id=p_reservation_id RETURNING * INTO r;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,
  'reflected',true,'replayed',false,'reflected_at',r.binance_reflected_at);
END
$function$;
ALTER FUNCTION public.reflect_strategy_reservation_from_reconciliation(uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.reflect_strategy_reservation_from_reconciliation(uuid)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.finalize_strategy_reservation_terminal(
 p_reservation_id uuid
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
 proof jsonb;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id FOR UPDATE;
 IF r.state='RELEASED' THEN
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state','RELEASED','replayed',true);
 END IF;
 IF r.state NOT IN('SUBMITTED','PARTIALLY_FILLED','FILLED','RELEASE_PENDING','EXPIRED_BLOCKED')
    OR r.client_order_id IS NULL OR r.venue_order_id IS NULL THEN
  RAISE EXCEPTION 'reservation is not in a terminal-finalization state'
   USING ERRCODE='23514';
 END IF;
 proof:=public._capital_reservation_reconciliation_proof(p_reservation_id);
 IF NOT COALESCE((proof->>'finalization_ready')::boolean,false) THEN
  RAISE EXCEPTION 'terminal signed venue evidence is incomplete'
   USING ERRCODE='23514';
 END IF;
 IF COALESCE((proof->>'partial_fill_remainder_ready')::boolean,false)
    AND r.committed_quantity>0 THEN
  UPDATE public.capital_reservations SET state='FILLED',held_quantity=0,
   block_reason=NULL,updated_at=clock_timestamp()
   WHERE reservation_id=p_reservation_id RETURNING * INTO r;
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
   'held_quantity',r.held_quantity,'committed_quantity',r.committed_quantity,
   'replayed',false,'released_remainder',true);
 END IF;
 UPDATE public.capital_reservations SET state='RELEASED',held_quantity=0,
  committed_quantity=0,block_reason=NULL,updated_at=clock_timestamp()
  WHERE reservation_id=p_reservation_id RETURNING * INTO r;
 UPDATE public.strategy_instrument_claims c
 SET lifecycle_state='RELEASED',active=false,
  released_at=clock_timestamp(),updated_at=clock_timestamp()
 WHERE c.claim_id=r.claim_id AND c.lifecycle_state<>'RELEASED'
  AND NOT EXISTS(SELECT 1 FROM public.capital_reservations linked
   WHERE linked.claim_id=r.claim_id AND linked.reservation_id<>r.reservation_id
    AND linked.state<>'RELEASED');
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,'replayed',false);
END
$function$;
ALTER FUNCTION public.finalize_strategy_reservation_terminal(uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.finalize_strategy_reservation_terminal(uuid) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.read_capital_reservation_reconciliation_candidates(
 p_pool_id uuid,p_epoch_id uuid
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE result jsonb;
BEGIN
 PERFORM public.lock_accounting_pool_epoch(p_pool_id,p_epoch_id);
 SELECT COALESCE(jsonb_agg(jsonb_build_object(
   'reservation_id',r.reservation_id::text,
   'reflect',r.binance_reflected_at IS NULL
      AND COALESCE((proof.value->>'reflection_ready')::boolean,false),
   'finalize',COALESCE((proof.value->>'finalization_ready')::boolean,false)
  ) ORDER BY r.reservation_id),'[]'::jsonb)
 INTO result
 FROM public.capital_reservations r
 CROSS JOIN LATERAL (SELECT public._capital_reservation_reconciliation_proof(
   r.reservation_id) AS value) proof
 WHERE r.pool_id=p_pool_id AND r.epoch_id=p_epoch_id AND r.state<>'RELEASED'
  AND ((r.binance_reflected_at IS NULL
        AND COALESCE((proof.value->>'reflection_ready')::boolean,false))
       OR COALESCE((proof.value->>'finalization_ready')::boolean,false));
 RETURN result;
END
$function$;
ALTER FUNCTION public.read_capital_reservation_reconciliation_candidates(uuid,uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_capital_reservation_reconciliation_candidates(uuid,uuid)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.consume_strategy_reservation(
 p_reservation_id uuid,p_venue_order_id text,p_venue_fill_id text,
 p_filled_requirement numeric,p_binance_reflected_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE; next_state text;
        fill public.order_events%ROWTYPE; intent public.order_events%ROWTYPE;
        derived_requirement numeric(38,18); fill_evidence jsonb;
        event_strategy_id text;
        cumulative_filled_quantity numeric(38,18);
        target_committed numeric(38,18);
        normalized_fill_quantity numeric(38,18);
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id FOR UPDATE;
 SELECT * INTO intent FROM public.order_events
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id AND event_type='ENTRY_INTENT'
    AND strategy_id=r.strategy_id AND request_id=r.request_id
    AND client_order_id=r.client_order_id FOR UPDATE;
 IF NOT FOUND OR intent.desired_quantity IS NULL OR intent.desired_quantity<=0 THEN
  RAISE EXCEPTION 'immutable ENTRY_INTENT fill basis is missing' USING ERRCODE='23514';
 END IF;
 IF p_venue_order_id IS NULL OR p_venue_order_id='' OR p_venue_order_id<>btrim(p_venue_order_id)
    OR p_venue_order_id IS DISTINCT FROM r.venue_order_id
    OR p_venue_fill_id IS NULL OR p_venue_fill_id=''
    OR p_venue_fill_id<>btrim(p_venue_fill_id) THEN
  RAISE EXCEPTION 'partial fill identity or requirement is invalid' USING ERRCODE='23514';
 END IF;
 event_strategy_id:=COALESCE(NULLIF(btrim(intent.trader_id),''),r.strategy_id);
 SELECT * INTO fill FROM public.order_events
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id
    AND event_type='FILLED' AND strategy_id=event_strategy_id
    AND instrument_id=r.instrument_id AND client_order_id=r.client_order_id
    AND venue_order_id=p_venue_order_id AND venue_fill_id=p_venue_fill_id
  FOR UPDATE;
 IF NOT FOUND OR fill.last_qty IS NULL OR fill.last_qty<=0 THEN
  RAISE EXCEPTION 'persisted exact fill evidence is missing or invalid' USING ERRCODE='23514';
 END IF;
 BEGIN
  normalized_fill_quantity:=fill.last_qty::numeric(38,18);
 EXCEPTION WHEN numeric_value_out_of_range THEN
  RAISE EXCEPTION 'partial fill identity or requirement is invalid' USING ERRCODE='23514';
 END;
 IF normalized_fill_quantity IS DISTINCT FROM fill.last_qty THEN
  RAISE EXCEPTION 'partial fill identity or requirement is invalid' USING ERRCODE='23514';
 END IF;
 IF r.consumed_fill_evidence @> jsonb_build_array(
      jsonb_build_object('order_event_id',fill.id)) THEN
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
    'held_quantity',r.held_quantity,'committed_quantity',r.committed_quantity,'replayed',true);
 END IF;
 BEGIN
  IF EXISTS(
    SELECT 1 FROM jsonb_array_elements(r.consumed_fill_evidence) e(value)
    WHERE e.value ? 'filled_quantity' AND (
      (e.value->>'filled_quantity')::numeric IS DISTINCT FROM
      (e.value->>'filled_quantity')::numeric(38,18))) THEN
   RAISE EXCEPTION 'partial fill identity or requirement is invalid' USING ERRCODE='23514';
  END IF;
  SELECT COALESCE(sum((e.value->>'filled_quantity')::numeric(38,18)),0)::numeric(38,18)
  INTO cumulative_filled_quantity
  FROM jsonb_array_elements(r.consumed_fill_evidence) e(value)
  WHERE e.value ? 'filled_quantity';
  cumulative_filled_quantity:=(
    cumulative_filled_quantity+normalized_fill_quantity)::numeric(38,18);
 EXCEPTION WHEN numeric_value_out_of_range OR invalid_text_representation THEN
  RAISE EXCEPTION 'partial fill identity or requirement is invalid' USING ERRCODE='23514';
 END;
 IF cumulative_filled_quantity>intent.desired_quantity THEN
  RAISE EXCEPTION 'partial fill identity or requirement is invalid' USING ERRCODE='23514';
 END IF;
 IF cumulative_filled_quantity=intent.desired_quantity THEN
  target_committed:=r.requested_quantity;
 ELSE
  target_committed:=round(
    r.requested_quantity*cumulative_filled_quantity/intent.desired_quantity,18
  )::numeric(38,18);
 END IF;
 derived_requirement:=target_committed-r.committed_quantity;
 IF r.state NOT IN ('SUBMITTED','PARTIALLY_FILLED')
    OR derived_requirement<=0
    OR target_committed>r.requested_quantity
    OR derived_requirement>r.held_quantity THEN
  RAISE EXCEPTION 'partial fill identity or requirement is invalid' USING ERRCODE='23514';
 END IF;
 next_state:=CASE WHEN target_committed=r.requested_quantity THEN 'FILLED'
                  ELSE 'PARTIALLY_FILLED' END;
 fill_evidence:=jsonb_build_object(
   'order_event_id',fill.id,'venue_fill_id',fill.venue_fill_id,
   'filled_quantity',normalized_fill_quantity::text,
   'consumed_requirement',derived_requirement::text);
 UPDATE public.capital_reservations SET state=next_state,
  held_quantity=held_quantity-derived_requirement,
  committed_quantity=committed_quantity+derived_requirement,
  venue_fill_id=p_venue_fill_id,
  consumed_fill_evidence=consumed_fill_evidence||jsonb_build_array(fill_evidence),
  updated_at=clock_timestamp() WHERE reservation_id=p_reservation_id RETURNING * INTO r;
 IF r.order_class='SPOT_SELL' THEN
  PERFORM public.release_spot_buy_commitments_from_reduction(
   r.pool_id,r.epoch_id,fill.id);
 END IF;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
  'held_quantity',r.held_quantity,'committed_quantity',r.committed_quantity,'replayed',false);
END
$function$;
ALTER FUNCTION public.consume_strategy_reservation(uuid,text,text,numeric,timestamptz)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.consume_strategy_reservation(uuid,text,text,numeric,timestamptz)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.amend_strategy_reservation(
 p_reservation_id uuid,p_expected_held numeric,p_new_held numeric,
 p_terminal_venue_proof_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE; amend public.order_events%ROWTYPE;
        intent public.order_events%ROWTYPE; target_total numeric; target_held numeric;
        increase_by numeric; eligibility jsonb; proven_spot numeric; other_spot numeric;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id FOR UPDATE;
 SELECT * INTO amend FROM public.order_events
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id AND event_type='UPDATED'
    AND strategy_id=r.strategy_id AND instrument_id=r.instrument_id
    AND client_order_id=r.client_order_id
    AND venue_order_id IS NOT DISTINCT FROM r.venue_order_id
    AND quantity IS NOT NULL AND quantity>0
  ORDER BY id DESC LIMIT 1 FOR UPDATE;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'immutable amended order evidence is missing' USING ERRCODE='23514';
 END IF;
 IF r.consumed_fill_evidence @> jsonb_build_array(
      jsonb_build_object('order_event_id',amend.id,'evidence_kind','AMEND')) THEN
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
    'held_quantity',r.held_quantity,'committed_quantity',r.committed_quantity,'replayed',true);
 END IF;
 SELECT * INTO intent FROM public.order_events
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id AND event_type='ENTRY_INTENT'
    AND strategy_id=r.strategy_id AND request_id=r.request_id FOR UPDATE;
 IF NOT FOUND OR intent.desired_quantity IS NULL OR intent.desired_quantity<=0 THEN
  RAISE EXCEPTION 'immutable ENTRY_INTENT amend basis is missing' USING ERRCODE='23514';
 END IF;
 target_total:=CASE WHEN r.order_class='SPOT_SELL' THEN amend.quantity
   ELSE (r.requested_quantity/intent.desired_quantity)*amend.quantity END;
 target_held:=target_total-r.committed_quantity;
 IF r.state NOT IN ('SUBMITTED','PARTIALLY_FILLED') OR target_held<0 THEN
  RAISE EXCEPTION 'amended order is below already committed quantity' USING ERRCODE='23514';
 END IF;
 increase_by:=target_held-r.held_quantity;
 IF increase_by>0 AND r.order_class<>'SPOT_SELL' THEN
  eligibility:=public._strategy_reservation_eligibility(r.pool_key,r.strategy_id,increase_by);
  IF NOT COALESCE((eligibility->>'eligible')::boolean,false) THEN
   RAISE EXCEPTION 'amend increase exceeds proven capital headroom' USING ERRCODE='23514';
  END IF;
 ELSIF increase_by>0 THEN
  SELECT COALESCE(sum(locked.remaining_base_quantity),0) INTO proven_spot
   FROM (SELECT l.remaining_base_quantity FROM public.strategy_inventory_lots l
          WHERE l.pool_id=r.pool_id AND l.epoch_id=r.epoch_id
            AND l.strategy_id=r.strategy_id AND l.instrument_id=r.instrument_id
            AND l.asset=r.reservation_asset AND l.remaining_base_quantity>0
            AND NOT EXISTS(SELECT 1 FROM public.strategy_inventory_lots successor
                            WHERE successor.supersedes_lot_id=l.lot_id)
          ORDER BY l.lot_id FOR UPDATE) locked;
  SELECT COALESCE(sum(x.held_quantity+x.committed_quantity),0) INTO other_spot
   FROM public.capital_reservations x
   WHERE x.pool_id=r.pool_id AND x.epoch_id=r.epoch_id
     AND x.strategy_id=r.strategy_id AND x.instrument_id=r.instrument_id
     AND x.order_class='SPOT_SELL' AND x.state<>'RELEASED'
     AND x.reservation_id<>r.reservation_id;
  IF proven_spot-other_spot<target_total THEN
   RAISE EXCEPTION 'amend increase exceeds proven native inventory' USING ERRCODE='23514';
  END IF;
 END IF;
 UPDATE public.capital_reservations SET held_quantity=target_held,
  approved_quantity=target_total,
  consumed_fill_evidence=consumed_fill_evidence||jsonb_build_array(jsonb_build_object(
    'order_event_id',amend.id,'evidence_kind','AMEND','target_total',target_total::text)),
  updated_at=clock_timestamp()
  WHERE reservation_id=p_reservation_id RETURNING * INTO r;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
  'held_quantity',r.held_quantity,'committed_quantity',r.committed_quantity);
END
$function$;
ALTER FUNCTION public.amend_strategy_reservation(uuid,numeric,numeric,timestamptz)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.amend_strategy_reservation(uuid,numeric,numeric,timestamptz)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.release_strategy_reservation(
 p_reservation_id uuid,p_terminal_venue_proof_at timestamptz,p_reason text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id FOR UPDATE;
 IF r.state='RELEASED' THEN
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,'replayed',true);
 END IF;
 IF p_terminal_venue_proof_at IS NULL OR p_terminal_venue_proof_at>clock_timestamp()
    OR r.state NOT IN ('HELD','RELEASE_PENDING')
    OR (r.state='HELD' AND r.venue_order_id IS NOT NULL)
    OR p_reason IS NULL OR btrim(p_reason)='' THEN
  RAISE EXCEPTION 'reservation release lacks proven terminal venue state' USING ERRCODE='23514';
 END IF;
 UPDATE public.capital_reservations SET state='RELEASED',held_quantity=0,
  committed_quantity=0,binance_reflected_at=p_terminal_venue_proof_at,
  block_reason=p_reason,updated_at=clock_timestamp()
  WHERE reservation_id=p_reservation_id RETURNING * INTO r;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,'replayed',false);
END
$function$;
ALTER FUNCTION public.release_strategy_reservation(uuid,timestamptz,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.release_strategy_reservation(uuid,timestamptz,text) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.expire_strategy_reservations(p_pool_key text)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE p public.accounting_pools%ROWTYPE; e public.accounting_epochs%ROWTYPE; affected bigint;
BEGIN
 SELECT * INTO p FROM public.accounting_pools WHERE lower(pool_key)=lower(trim(p_pool_key));
 SELECT * INTO e FROM public.accounting_epochs WHERE pool_id=p.id AND state<>'CLOSED';
 IF e.id IS NULL THEN RETURN 0; END IF;
 PERFORM public.lock_accounting_pool_epoch(p.id,e.id);
 UPDATE public.capital_reservations SET state='EXPIRED_BLOCKED',
  block_reason='unknown submission outcome requires venue recovery',updated_at=clock_timestamp()
  WHERE pool_id=p.id AND epoch_id=e.id AND expires_at<=clock_timestamp()
    AND state NOT IN ('RELEASED','EXPIRED_BLOCKED');
 GET DIAGNOSTICS affected=ROW_COUNT;
 UPDATE public.strategy_instrument_claims c SET lifecycle_state='RECOVERY_REQUIRED',
  active=true,updated_at=clock_timestamp()
  WHERE c.claim_id IN (SELECT r.claim_id FROM public.capital_reservations r
    WHERE r.pool_id=p.id AND r.epoch_id=e.id AND r.state='EXPIRED_BLOCKED')
    AND c.lifecycle_state<>'RELEASED';
 RETURN affected;
END
$function$;
ALTER FUNCTION public.expire_strategy_reservations(text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.expire_strategy_reservations(text) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public._strategy_claim_release_projection(
 p_claim_id uuid,p_target_reservation_id uuid
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE target public.capital_reservations%ROWTYPE;
        linked_nonreleased boolean:=false;
        pending_increasing_order boolean:=false;
BEGIN
 SELECT * INTO target FROM public.capital_reservations
  WHERE reservation_id=p_target_reservation_id AND claim_id=p_claim_id;
 PERFORM 1 FROM public.capital_reservations linked
  WHERE linked.claim_id=p_claim_id
  ORDER BY linked.reservation_id FOR UPDATE;
 PERFORM 1 FROM public.order_events linked_order
  WHERE EXISTS(
   SELECT 1 FROM public.capital_reservations linked
    WHERE linked.claim_id=p_claim_id
      AND linked.client_order_id=linked_order.client_order_id
      AND linked.pool_id=linked_order.pool_id
      AND linked.epoch_id=linked_order.epoch_id)
  ORDER BY linked_order.id FOR UPDATE;
 SELECT EXISTS(
  SELECT 1 FROM public.capital_reservations linked
   WHERE linked.claim_id=p_claim_id
     AND linked.reservation_id<>p_target_reservation_id
     AND linked.state<>'RELEASED')
 INTO linked_nonreleased;
 SELECT EXISTS(
  SELECT 1 FROM public.order_events pending
   WHERE pending.event_type NOT IN(
      'ENTRY_INTENT','FILLED','CANCELED','CANCELLED','REJECTED','DENIED',
      'EXPIRED','CLOSED')
     AND EXISTS(
      SELECT 1 FROM public.capital_reservations linked
       WHERE linked.claim_id=p_claim_id
         AND linked.pool_id=pending.pool_id AND linked.epoch_id=pending.epoch_id
         AND linked.client_order_id=pending.client_order_id)
     AND NOT EXISTS(
      SELECT 1 FROM public.order_events terminal
       WHERE terminal.pool_id=pending.pool_id AND terminal.epoch_id=pending.epoch_id
         AND terminal.strategy_id=pending.strategy_id
         AND terminal.instrument_id=pending.instrument_id
         AND terminal.client_order_id=pending.client_order_id
         AND terminal.id>pending.id
         AND terminal.event_type IN(
          'FILLED','CANCELED','CANCELLED','REJECTED','DENIED','EXPIRED','CLOSED')))
 INTO pending_increasing_order;
 RETURN jsonb_build_object(
  'safe',target.reservation_id IS NOT NULL
    AND target.held_quantity=0
    AND NOT linked_nonreleased AND NOT pending_increasing_order,
  'block_reason',CASE
    WHEN target.reservation_id IS NULL THEN 'claim target association is missing'
    WHEN target.held_quantity<>0 THEN 'target increasing order remains held'
    WHEN linked_nonreleased THEN 'linked nonreleased reservation remains'
    WHEN pending_increasing_order THEN 'pending increasing order remains'
    ELSE NULL END);
END
$function$;
ALTER FUNCTION public._strategy_claim_release_projection(uuid,uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public._strategy_claim_release_projection(uuid,uuid) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.reject_direct_strategy_reservation_lifecycle_event()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
 IF EXISTS(
  SELECT 1 FROM public.capital_reservations r
  WHERE NEW.instrument_id=r.instrument_id
    AND NEW.client_order_id=r.client_order_id
 ) THEN
  RAISE EXCEPTION 'protected reservation lifecycle writer is required'
   USING ERRCODE='42501';
 END IF;
 RETURN NEW;
END
$function$;
ALTER FUNCTION public.reject_direct_strategy_reservation_lifecycle_event()
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.reject_direct_strategy_reservation_lifecycle_event()
 FROM PUBLIC;

CREATE TRIGGER trg_reject_direct_strategy_reservation_lifecycle_event
BEFORE INSERT ON public.order_events
FOR EACH ROW WHEN (current_user='strategy_user')
EXECUTE FUNCTION public.reject_direct_strategy_reservation_lifecycle_event();

CREATE OR REPLACE FUNCTION public.record_strategy_reservation_lifecycle_event(
 p_reservation_id uuid,p_event jsonb
) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
        intent public.order_events%ROWTYPE;
        payload public.order_events%ROWTYPE;
        event_strategy_id text;
        inserted_id bigint;
BEGIN
 IF jsonb_typeof(p_event) IS DISTINCT FROM 'object'
    OR octet_length(p_event::text)>16384 THEN
  RAISE EXCEPTION 'reservation lifecycle event payload is invalid' USING ERRCODE='22023';
 END IF;
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id FOR UPDATE;
 IF r.state='RELEASED' THEN
  RAISE EXCEPTION 'released reservation cannot accept lifecycle evidence'
   USING ERRCODE='23514';
 END IF;
 SELECT * INTO intent FROM public.order_events
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id
    AND event_type='ENTRY_INTENT' AND strategy_id=r.strategy_id
    AND request_id=r.request_id AND client_order_id=r.client_order_id
  ORDER BY id DESC LIMIT 1 FOR UPDATE;
 IF intent.id IS NULL THEN
  RAISE EXCEPTION 'immutable ENTRY_INTENT lifecycle identity is missing'
   USING ERRCODE='23514';
 END IF;
 payload:=jsonb_populate_record(NULL::public.order_events,p_event);
 event_strategy_id:=COALESCE(NULLIF(btrim(intent.trader_id),''),r.strategy_id);
 IF payload.event_type NOT IN(
      'INITIALIZED','SUBMITTED','ACCEPTED','UPDATED','DENIED','REJECTED',
      'CANCELED','CANCELLED','EXPIRED','FILLED')
    OR payload.strategy_id IS DISTINCT FROM event_strategy_id
    OR payload.instrument_id IS DISTINCT FROM r.instrument_id
    OR payload.client_order_id IS DISTINCT FROM r.client_order_id THEN
  RAISE EXCEPTION 'lifecycle event identity is contradictory' USING ERRCODE='23514';
 END IF;
 IF payload.event_type='DENIED' AND (
      payload.reconciliation IS DISTINCT FROM false
      OR payload.venue_order_id IS NOT NULL
      OR payload.venue_fill_id IS NOT NULL
      OR payload.venue_trade_id IS NOT NULL) THEN
  RAISE EXCEPTION 'DENIED lifecycle evidence is not exact' USING ERRCODE='23514';
 END IF;
 INSERT INTO public.order_events(
  event_type,trader_id,strategy_id,instrument_id,client_order_id,
  venue_order_id,account_id,side,order_type,quantity,price,trigger_price,
  reason,last_qty,last_px,cum_qty,avg_px,commission,liquidity_side,
  reconciliation,ts_event,ts_init,tags,pool_id,epoch_id,position_side)
 VALUES(
  payload.event_type,payload.trader_id,payload.strategy_id,payload.instrument_id,
  payload.client_order_id,payload.venue_order_id,payload.account_id,payload.side,
  payload.order_type,payload.quantity,payload.price,payload.trigger_price,
  payload.reason,payload.last_qty,payload.last_px,payload.cum_qty,payload.avg_px,
  payload.commission,payload.liquidity_side,payload.reconciliation,
  payload.ts_event,payload.ts_init,payload.tags,r.pool_id,r.epoch_id,r.position_side)
 RETURNING id INTO inserted_id;
 RETURN inserted_id;
END
$function$;
ALTER FUNCTION public.record_strategy_reservation_lifecycle_event(uuid,jsonb)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_reservation_lifecycle_event(uuid,jsonb)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.release_proven_unsubmitted_strategy_reservation(
 p_reservation_id uuid
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
        c public.strategy_instrument_claims%ROWTYPE;
        denial public.order_events%ROWTYPE;
        intent public.order_events%ROWTYPE;
        projection jsonb;
        route_attempted boolean:=false;
        proof_event_id bigint;
        event_strategy_id text;
BEGIN
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503';
 END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO c FROM public.strategy_instrument_claims
  WHERE claim_id=r.claim_id FOR UPDATE;
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id FOR UPDATE;
 SELECT * INTO intent FROM public.order_events
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id
    AND event_type='ENTRY_INTENT' AND strategy_id=r.strategy_id
    AND request_id=r.request_id AND client_order_id=r.client_order_id
  ORDER BY id DESC LIMIT 1 FOR UPDATE;
 IF intent.id IS NULL THEN
  RAISE EXCEPTION 'local order denial lacks immutable intent identity'
   USING ERRCODE='23514';
 END IF;
 event_strategy_id:=COALESCE(NULLIF(btrim(intent.trader_id),''),r.strategy_id);

 -- Serialize every durable event for this exact process-owned order.  Route
 -- evidence may predate Phase-4 pool enrichment, so the no-route proof is
 -- deliberately stricter than the scoped DENIED-row proof below.
 PERFORM 1 FROM public.order_events route_event
  WHERE route_event.instrument_id=r.instrument_id
    AND route_event.client_order_id=r.client_order_id
  ORDER BY route_event.id FOR UPDATE;
 SELECT EXISTS(
  SELECT 1 FROM public.order_events route_event
   WHERE route_event.instrument_id=r.instrument_id
     AND route_event.client_order_id=r.client_order_id
     AND (route_event.venue_order_id IS NOT NULL
       OR route_event.venue_fill_id IS NOT NULL
       OR route_event.venue_trade_id IS NOT NULL
       OR route_event.event_type NOT IN('ENTRY_INTENT','INITIALIZED','DENIED'))
 ) INTO route_attempted;

 IF r.state='RELEASED' THEN
  SELECT (e.value->>'order_event_id')::bigint INTO proof_event_id
   FROM jsonb_array_elements(r.consumed_fill_evidence) e(value)
   WHERE e.value->>'evidence_kind'='LOCAL_DENIAL'
     AND COALESCE(e.value->>'order_event_id','')~'^[1-9][0-9]*$'
   ORDER BY (e.value->>'order_event_id')::bigint LIMIT 1;
  SELECT * INTO denial FROM public.order_events denied
   WHERE denied.id=proof_event_id AND denied.event_type='DENIED'
    AND denied.reconciliation IS FALSE
    AND denied.venue_order_id IS NULL
    AND ((denied.pool_id=r.pool_id AND denied.epoch_id=r.epoch_id)
      OR (denied.pool_id IS NULL AND denied.epoch_id IS NULL))
    AND denied.strategy_id=event_strategy_id
    AND denied.instrument_id=r.instrument_id
    AND denied.client_order_id=r.client_order_id
    AND (denied.position_side IS NULL OR denied.position_side=r.position_side);
  IF denial.id IS NULL OR route_attempted
     OR r.block_reason IS DISTINCT FROM 'proven local OrderDenied without venue route' THEN
   RAISE EXCEPTION 'local order denial lacks exact no-route proof'
    USING ERRCODE='23514';
  END IF;
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
   'claim_id',c.claim_id,'claim_state',c.lifecycle_state,
   'proof_order_event_id',denial.id,'replayed',true);
 END IF;

 SELECT * INTO denial FROM public.order_events denied
  WHERE denied.event_type='DENIED'
    AND denied.reconciliation IS FALSE
    AND denied.venue_order_id IS NULL
    AND ((denied.pool_id=r.pool_id AND denied.epoch_id=r.epoch_id)
      OR (denied.pool_id IS NULL AND denied.epoch_id IS NULL))
    AND denied.strategy_id=event_strategy_id
    AND denied.instrument_id=r.instrument_id
    AND denied.client_order_id=r.client_order_id
    AND (denied.position_side IS NULL OR denied.position_side=r.position_side)
  ORDER BY denied.id DESC LIMIT 1 FOR UPDATE;
 IF c.claim_id IS NULL
    OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR upper(c.instrument_id) IS DISTINCT FROM upper(r.instrument_id)
    OR c.position_side IS DISTINCT FROM r.position_side
    OR c.lifecycle_state NOT IN('PROVISIONAL','ACTIVE')
    OR NOT c.active
    OR r.state<>'SUBMITTING'
    OR r.client_order_id IS NULL
    OR r.venue_order_id IS NOT NULL
    OR r.committed_quantity<>0
    OR jsonb_array_length(r.consumed_fill_evidence)<>0
    OR denial.id IS NULL
    OR route_attempted THEN
  RAISE EXCEPTION 'local order denial lacks exact no-route proof'
   USING ERRCODE='23514';
 END IF;

 UPDATE public.capital_reservations
  SET state='RELEASED',held_quantity=0,committed_quantity=0,
      block_reason='proven local OrderDenied without venue route',
      consumed_fill_evidence=consumed_fill_evidence||jsonb_build_array(
       jsonb_build_object('evidence_kind','LOCAL_DENIAL',
                          'order_event_id',denial.id)),
      updated_at=clock_timestamp()
  WHERE reservation_id=r.reservation_id RETURNING * INTO r;
 projection:=public._strategy_claim_release_projection(c.claim_id,r.reservation_id);
 IF COALESCE((projection->>'safe')::boolean,false) THEN
  UPDATE public.strategy_instrument_claims
   SET lifecycle_state='RELEASED',active=false,released_at=clock_timestamp(),
       note='proven local OrderDenied without venue route',updated_at=clock_timestamp()
   WHERE claim_id=c.claim_id RETURNING * INTO c;
 END IF;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
  'claim_id',c.claim_id,'claim_state',c.lifecycle_state,
  'proof_order_event_id',denial.id,'replayed',false);
END
$function$;
ALTER FUNCTION public.release_proven_unsubmitted_strategy_reservation(uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.release_proven_unsubmitted_strategy_reservation(uuid)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.begin_strategy_instrument_claim_release(p_reservation_id uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE; c public.strategy_instrument_claims%ROWTYPE;
        projection jsonb;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO c FROM public.strategy_instrument_claims WHERE claim_id=r.claim_id FOR UPDATE;
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id FOR UPDATE;
 projection:=public._strategy_claim_release_projection(c.claim_id,r.reservation_id);
 IF c.claim_id IS NULL OR c.reservation_id IS DISTINCT FROM r.reservation_id
    OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR upper(c.instrument_id) IS DISTINCT FROM upper(r.instrument_id)
    OR c.position_side IS DISTINCT FROM r.position_side
    OR c.lifecycle_state NOT IN ('PROVISIONAL','ACTIVE','RELEASING')
    OR r.state='EXPIRED_BLOCKED'
    OR NOT COALESCE((projection->>'safe')::boolean,false) THEN
  RAISE EXCEPTION 'claim release is not proven safe' USING ERRCODE='23514'; END IF;
 IF c.lifecycle_state='RELEASING' THEN
  RETURN jsonb_build_object('claim_id',c.claim_id,'claim_state',c.lifecycle_state,'replayed',true);
 END IF;
 UPDATE public.strategy_instrument_claims SET lifecycle_state='RELEASING',active=true,
  updated_at=clock_timestamp() WHERE claim_id=c.claim_id;
 UPDATE public.capital_reservations SET state='RELEASE_PENDING',updated_at=clock_timestamp()
  WHERE reservation_id=r.reservation_id AND state<>'RELEASED';
 RETURN jsonb_build_object('claim_id',c.claim_id,'claim_state','RELEASING','replayed',false);
END
$function$;
ALTER FUNCTION public.begin_strategy_instrument_claim_release(uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.begin_strategy_instrument_claim_release(uuid) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.finalize_strategy_instrument_claim_release(
 p_reservation_id uuid,p_terminal_venue_proof_at timestamptz,p_reason text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE; c public.strategy_instrument_claims%ROWTYPE;
        projection jsonb;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO c FROM public.strategy_instrument_claims
  WHERE claim_id=r.claim_id FOR UPDATE;
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id FOR UPDATE;
 projection:=public._strategy_claim_release_projection(c.claim_id,r.reservation_id);
 IF c.claim_id IS NULL OR c.reservation_id IS DISTINCT FROM r.reservation_id
    OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR upper(c.instrument_id) IS DISTINCT FROM upper(r.instrument_id)
    OR c.position_side IS DISTINCT FROM r.position_side
    OR c.lifecycle_state NOT IN('RELEASING','RELEASED')
    OR r.state NOT IN('RELEASE_PENDING','RELEASED')
    OR r.held_quantity<>0 OR r.committed_quantity<>0
    OR NOT COALESCE((projection->>'safe')::boolean,false)
    OR p_terminal_venue_proof_at IS NULL
    OR p_terminal_venue_proof_at>clock_timestamp()
    OR p_reason IS NULL OR btrim(p_reason)='' THEN
  RAISE EXCEPTION 'claim finalization is stale' USING ERRCODE='40001'; END IF;
 IF c.lifecycle_state='RELEASED' THEN
  RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
    'claim_id',c.claim_id,'claim_state','RELEASED','replayed',true);
 END IF;
 UPDATE public.capital_reservations SET state='RELEASED',held_quantity=0,
  committed_quantity=0,binance_reflected_at=p_terminal_venue_proof_at,
  block_reason=p_reason,updated_at=clock_timestamp()
  WHERE reservation_id=r.reservation_id RETURNING * INTO r;
 UPDATE public.strategy_instrument_claims SET lifecycle_state='RELEASED',active=false,
  released_at=p_terminal_venue_proof_at,updated_at=clock_timestamp() WHERE claim_id=c.claim_id;
 RETURN jsonb_build_object('reservation_id',r.reservation_id,'state',r.state,
   'claim_id',c.claim_id,'claim_state','RELEASED','replayed',false);
END
$function$;
ALTER FUNCTION public.finalize_strategy_instrument_claim_release(uuid,timestamptz,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.finalize_strategy_instrument_claim_release(uuid,timestamptz,text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.release_spot_buy_commitments_from_reduction(
 p_pool_id uuid,p_epoch_id uuid,p_sell_fill_order_event_id bigint
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE pool_kind text; sell_fill public.order_events%ROWTYPE;
        sell_reservation_count integer; linked_lot_count integer;
        linked_asset text; consumed_base numeric; expected_base numeric;
        root record; entry public.capital_reservations%ROWTYPE;
        buy_evidence jsonb; buy_evidence_count integer;
        release_amount numeric; root_requirement numeric;
        root_prior_release numeric; root_remaining_requirement numeric;
        total_release numeric:=0;
        replayed_lots integer:=0; released_entries integer:=0;
BEGIN
 SELECT p.pool_kind INTO pool_kind FROM public.accounting_pools p
  JOIN public.accounting_epochs e ON e.id=p_epoch_id AND e.pool_id=p.id
  WHERE p.id=p_pool_id;
 IF pool_kind IS DISTINCT FROM 'SPOT' THEN
  RAISE EXCEPTION 'exact Spot reduction pool/epoch domain is invalid'
   USING ERRCODE='23514';
 END IF;
 PERFORM public.lock_accounting_pool_epoch(p_pool_id,p_epoch_id);
 SELECT * INTO sell_fill FROM public.order_events
  WHERE id=p_sell_fill_order_event_id AND pool_id=p_pool_id AND epoch_id=p_epoch_id
   AND event_type='FILLED' AND position_side='BOTH'
   AND last_qty IS NOT NULL AND last_qty>0
  FOR UPDATE;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'immutable exact Spot sell fill is missing'
   USING ERRCODE='23514';
 END IF;
 IF sell_fill.venue_trade_id IS NULL THEN
  RETURN jsonb_build_object('pending',true,'replayed',false,
   'released_commitment',0,'released_entries',0);
 END IF;
 SELECT count(*) INTO sell_reservation_count
  FROM public.capital_reservations r
  WHERE r.pool_id=p_pool_id AND r.epoch_id=p_epoch_id
   AND r.strategy_id=sell_fill.strategy_id
   AND r.instrument_id=sell_fill.instrument_id
   AND r.position_side='BOTH' AND r.order_class='SPOT_SELL' AND r.side='SELL'
   AND r.client_order_id=sell_fill.client_order_id
   AND r.venue_order_id=sell_fill.venue_order_id
   AND r.consumed_fill_evidence @> jsonb_build_array(
        jsonb_build_object('order_event_id',sell_fill.id));
 IF sell_reservation_count=0 THEN
  RETURN jsonb_build_object('pending',true,'replayed',false,
   'released_commitment',0,'released_entries',0);
 ELSIF sell_reservation_count<>1 THEN
  RAISE EXCEPTION 'conflicting exact Spot sell reservation evidence'
   USING ERRCODE='23505';
 END IF;
 SELECT count(*),min(sold.asset),
        COALESCE(sum(predecessor.remaining_base_quantity-sold.remaining_base_quantity),0)
  INTO linked_lot_count,linked_asset,consumed_base
  FROM public.strategy_inventory_lots sold
  JOIN public.strategy_inventory_lots predecessor
    ON predecessor.lot_id=sold.supersedes_lot_id
  WHERE sold.pool_id=p_pool_id AND sold.epoch_id=p_epoch_id
   AND sold.order_event_id=sell_fill.id
   AND sold.strategy_id=sell_fill.strategy_id
   AND sold.instrument_id=sell_fill.instrument_id;
 IF linked_lot_count=0 THEN
  RETURN jsonb_build_object('pending',true,'replayed',false,
   'released_commitment',0,'released_entries',0);
 END IF;
 IF EXISTS(
  SELECT 1 FROM public.strategy_inventory_lots sold
   WHERE sold.pool_id=p_pool_id AND sold.epoch_id=p_epoch_id
    AND sold.order_event_id=sell_fill.id
    AND (sold.strategy_id IS DISTINCT FROM sell_fill.strategy_id
      OR sold.instrument_id IS DISTINCT FROM sell_fill.instrument_id
      OR sold.asset IS DISTINCT FROM linked_asset)
 ) THEN
  RAISE EXCEPTION 'conflicting exact Spot reduction lot domain'
   USING ERRCODE='23505';
 END IF;
 expected_base:=sell_fill.last_qty+CASE
  WHEN upper(COALESCE(sell_fill.commission_asset,''))=upper(linked_asset)
   THEN COALESCE(sell_fill.commission_amount,0) ELSE 0 END;
 IF consumed_base IS DISTINCT FROM expected_base THEN
  RAISE EXCEPTION 'exact Spot reduction quantity conflicts with immutable fill'
   USING ERRCODE='23505';
 END IF;
 UPDATE public.capital_reservations sell_reservation SET state='RELEASED',
  held_quantity=0,committed_quantity=0,binance_reflected_at=clock_timestamp(),
  block_reason='exact Spot sell fill and inventory reduction are proven',
  updated_at=clock_timestamp()
 WHERE sell_reservation.pool_id=p_pool_id
   AND sell_reservation.epoch_id=p_epoch_id
   AND sell_reservation.strategy_id=sell_fill.strategy_id
   AND sell_reservation.instrument_id=sell_fill.instrument_id
   AND sell_reservation.position_side='BOTH'
   AND sell_reservation.order_class='SPOT_SELL'
   AND sell_reservation.side='SELL'
   AND sell_reservation.client_order_id=sell_fill.client_order_id
   AND sell_reservation.venue_order_id=sell_fill.venue_order_id
   AND sell_reservation.consumed_fill_evidence @> jsonb_build_array(
        jsonb_build_object('order_event_id',sell_fill.id));
 FOR root IN
  WITH RECURSIVE lineage AS (
   SELECT sold.lot_id AS sold_lot_id,predecessor.lot_id AS node_lot_id,
          predecessor.supersedes_lot_id AS next_parent_id,
          sold.remaining_base_quantity AS successor_remaining_base_quantity,
          predecessor.remaining_base_quantity-sold.remaining_base_quantity
            AS reduced_base_quantity
    FROM public.strategy_inventory_lots sold
    JOIN public.strategy_inventory_lots predecessor
      ON predecessor.lot_id=sold.supersedes_lot_id
   WHERE sold.pool_id=p_pool_id AND sold.epoch_id=p_epoch_id
    AND sold.order_event_id=sell_fill.id
    AND sold.strategy_id=sell_fill.strategy_id
    AND sold.instrument_id=sell_fill.instrument_id
   UNION ALL
   SELECT lineage.sold_lot_id,predecessor.lot_id,predecessor.supersedes_lot_id,
          lineage.successor_remaining_base_quantity,
          lineage.reduced_base_quantity
    FROM lineage JOIN public.strategy_inventory_lots predecessor
      ON predecessor.lot_id=lineage.next_parent_id
  )
  SELECT lineage.sold_lot_id,lineage.node_lot_id AS root_lot_id,
         lineage.reduced_base_quantity,lineage.successor_remaining_base_quantity,
         origin.base_quantity AS root_base_quantity,
         origin.order_event_id AS buy_fill_order_event_id
   FROM lineage JOIN public.strategy_inventory_lots origin
     ON origin.lot_id=lineage.node_lot_id
  WHERE lineage.next_parent_id IS NULL
  ORDER BY lineage.sold_lot_id
 LOOP
  IF root.reduced_base_quantity<=0 OR root.root_base_quantity<=0
     OR root.buy_fill_order_event_id IS NULL THEN
   RAISE EXCEPTION 'exact Spot reduction lineage is invalid'
    USING ERRCODE='23514';
  END IF;
  SELECT count(*) INTO buy_evidence_count
   FROM public.capital_reservations candidate
   CROSS JOIN LATERAL jsonb_array_elements(candidate.consumed_fill_evidence) evidence(value)
   WHERE candidate.pool_id=p_pool_id AND candidate.epoch_id=p_epoch_id
    AND candidate.strategy_id=sell_fill.strategy_id
    AND candidate.instrument_id=sell_fill.instrument_id
    AND candidate.position_side='BOTH' AND candidate.order_class='ENTRY_INCREASE'
    AND candidate.side='BUY'
    AND evidence.value->>'order_event_id'=root.buy_fill_order_event_id::text
    AND evidence.value->>'evidence_kind' IS NULL;
  IF buy_evidence_count<>1 THEN
   RAISE EXCEPTION 'exact Spot reduction buy reservation linkage is missing or conflicting'
    USING ERRCODE='23505';
  END IF;
  SELECT evidence.value INTO buy_evidence
   FROM public.capital_reservations candidate
   CROSS JOIN LATERAL jsonb_array_elements(candidate.consumed_fill_evidence) evidence(value)
   WHERE candidate.pool_id=p_pool_id AND candidate.epoch_id=p_epoch_id
    AND candidate.strategy_id=sell_fill.strategy_id
    AND candidate.instrument_id=sell_fill.instrument_id
    AND candidate.position_side='BOTH' AND candidate.order_class='ENTRY_INCREASE'
    AND candidate.side='BUY'
    AND evidence.value->>'order_event_id'=root.buy_fill_order_event_id::text
    AND evidence.value->>'evidence_kind' IS NULL;
  SELECT candidate.* INTO entry FROM public.capital_reservations candidate
   WHERE candidate.pool_id=p_pool_id AND candidate.epoch_id=p_epoch_id
    AND candidate.strategy_id=sell_fill.strategy_id
    AND candidate.instrument_id=sell_fill.instrument_id
    AND candidate.position_side='BOTH' AND candidate.order_class='ENTRY_INCREASE'
    AND candidate.side='BUY'
    AND candidate.consumed_fill_evidence @> jsonb_build_array(buy_evidence)
   FOR UPDATE;
  IF entry.consumed_fill_evidence @> jsonb_build_array(jsonb_build_object(
      'evidence_kind','SPOT_REDUCTION_RELEASE',
      'sell_order_event_id',sell_fill.id,'sold_lot_id',root.sold_lot_id)) THEN
   replayed_lots:=replayed_lots+1;
   CONTINUE;
  END IF;
  IF COALESCE(buy_evidence->>'filled_quantity','') !~
       '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
     OR COALESCE(buy_evidence->>'consumed_requirement','') !~
       '^(0|[1-9][0-9]*)(\.[0-9]+)?$' THEN
   RAISE EXCEPTION 'exact Spot buy commitment evidence is invalid'
    USING ERRCODE='23514';
  END IF;
  root_requirement:=(buy_evidence->>'consumed_requirement')::numeric;
  IF (buy_evidence->>'filled_quantity')::numeric<=0 OR root_requirement<=0 THEN
   RAISE EXCEPTION 'exact Spot buy commitment evidence is invalid'
    USING ERRCODE='23514';
  END IF;
  IF EXISTS(
   SELECT 1 FROM jsonb_array_elements(entry.consumed_fill_evidence) evidence(value)
    WHERE evidence.value->>'evidence_kind'='SPOT_REDUCTION_RELEASE'
     AND evidence.value->>'root_lot_id'=root.root_lot_id::text
     AND COALESCE(evidence.value->>'released_commitment','') !~
         '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
  ) THEN
   RAISE EXCEPTION 'exact Spot reduction release history is invalid'
    USING ERRCODE='23514';
  END IF;
  SELECT COALESCE(sum((evidence.value->>'released_commitment')::numeric),0)
   INTO root_prior_release
   FROM jsonb_array_elements(entry.consumed_fill_evidence) evidence(value)
   WHERE evidence.value->>'evidence_kind'='SPOT_REDUCTION_RELEASE'
    AND evidence.value->>'root_lot_id'=root.root_lot_id::text;
  IF root_prior_release<0 OR root_prior_release>=root_requirement THEN
   RAISE EXCEPTION 'exact Spot reduction release history conflicts with root occupancy'
    USING ERRCODE='23505';
  END IF;
  root_remaining_requirement:=root_requirement-root_prior_release;
  IF root.successor_remaining_base_quantity=0 THEN
   -- The immutable lot chain proves final root exhaustion.  Absorb any 18dp
   -- proportional residue instead of stranding committed occupancy.
   release_amount:=root_remaining_requirement;
  ELSE
   release_amount:=least(root_remaining_requirement,round(
    root_requirement*root.reduced_base_quantity/root.root_base_quantity,18));
   IF release_amount>=root_remaining_requirement THEN
    release_amount:=greatest(
     0,root_remaining_requirement-0.000000000000000001::numeric);
   END IF;
  END IF;
  IF release_amount<0 OR release_amount>entry.committed_quantity THEN
   RAISE EXCEPTION 'exact Spot reduction exceeds committed occupancy'
    USING ERRCODE='23514';
  END IF;
  UPDATE public.capital_reservations SET
   committed_quantity=committed_quantity-release_amount,
   consumed_fill_evidence=consumed_fill_evidence||jsonb_build_array(
    jsonb_build_object(
     'evidence_kind','SPOT_REDUCTION_RELEASE',
     'sell_order_event_id',sell_fill.id,'sold_lot_id',root.sold_lot_id,
     'root_lot_id',root.root_lot_id,
     'reduced_base_quantity',root.reduced_base_quantity::text,
     'released_commitment',release_amount::text)),
   updated_at=clock_timestamp()
  WHERE reservation_id=entry.reservation_id RETURNING * INTO entry;
  total_release:=total_release+release_amount;
  IF entry.committed_quantity=0 AND entry.held_quantity=0 THEN
   PERFORM public.begin_strategy_instrument_claim_release(entry.reservation_id);
   PERFORM public.finalize_strategy_instrument_claim_release(
    entry.reservation_id,clock_timestamp(),
    'exact linked Spot reduction exhausted committed occupancy');
   released_entries:=released_entries+1;
  END IF;
 END LOOP;
 RETURN jsonb_build_object('pending',false,
  'replayed',total_release=0 AND replayed_lots=linked_lot_count,
  'released_commitment',total_release,'released_entries',released_entries);
END
$function$;
ALTER FUNCTION public.release_spot_buy_commitments_from_reduction(uuid,uuid,bigint)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.release_spot_buy_commitments_from_reduction(uuid,uuid,bigint)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.recover_strategy_instrument_claim(
 p_reservation_id uuid,p_proven_state text,p_proof_at timestamptz,p_reason text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE; c public.strategy_instrument_claims%ROWTYPE;
BEGIN
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 SELECT * INTO c FROM public.strategy_instrument_claims WHERE claim_id=r.claim_id FOR UPDATE;
 IF c.claim_id IS NULL OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR upper(c.instrument_id) IS DISTINCT FROM upper(r.instrument_id)
    OR c.position_side IS DISTINCT FROM r.position_side
    OR p_proof_at IS NULL OR p_proof_at>clock_timestamp()
    OR p_proven_state NOT IN ('ACTIVE','RELEASED','RECOVERY_REQUIRED')
    OR p_reason IS NULL OR btrim(p_reason)='' THEN
  RAISE EXCEPTION 'claim recovery evidence is invalid' USING ERRCODE='23514'; END IF;
 IF p_proven_state='RELEASED' THEN
  RETURN public.finalize_strategy_instrument_claim_release(
    p_reservation_id,p_proof_at,p_reason);
 END IF;
 UPDATE public.strategy_instrument_claims SET lifecycle_state=p_proven_state,active=true,
  note=p_reason,updated_at=clock_timestamp() WHERE claim_id=c.claim_id RETURNING * INTO c;
 IF p_proven_state='RECOVERY_REQUIRED' THEN
  UPDATE public.capital_reservations SET state='EXPIRED_BLOCKED',
    block_reason='unknown submission outcome requires venue recovery',updated_at=clock_timestamp()
   WHERE reservation_id=p_reservation_id;
 END IF;
 RETURN jsonb_build_object('claim_id',c.claim_id,'claim_state',c.lifecycle_state);
END
$function$;
ALTER FUNCTION public.recover_strategy_instrument_claim(uuid,text,timestamptz,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.recover_strategy_instrument_claim(uuid,text,timestamptz,text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.authorize_symbol_risk_configuration(
 p_reservation_id uuid,p_pool_key text,p_instrument_id text,p_strategy_id text,
 p_instance_id text,p_expires_at timestamptz
) RETURNS jsonb LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
 SELECT public.acquire_symbol_risk_configuration_lease($1,$2,$3,$4,$5,$6)
$function$;
ALTER FUNCTION public.authorize_symbol_risk_configuration(uuid,text,text,text,text,timestamptz)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.authorize_symbol_risk_configuration(uuid,text,text,text,text,timestamptz)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.validate_symbol_risk_configuration_mutation(
 p_lease_id uuid,p_generation bigint,p_owner_strategy_id text,
 p_owner_instance_id text,p_instrument_id text,p_mutation_plan jsonb,
 p_step_index bigint
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE l public.symbol_risk_configuration_leases%ROWTYPE;
        r public.capital_reservations%ROWTYPE;
        c public.strategy_instrument_claims%ROWTYPE;
        intent public.order_events%ROWTYPE;
        step jsonb; step_kind text; step_value text;
        step_count bigint; v_index bigint;
        shared_owner_claim boolean:=false;
BEGIN
 SELECT * INTO l FROM public.symbol_risk_configuration_leases WHERE lease_id=p_lease_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'symbol lease is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(l.pool_id,l.epoch_id);
 PERFORM pg_advisory_xact_lock(hashtextextended(
  lower(l.pool_key)||E'\x1f'||upper(l.instrument_id),0));
 SELECT * INTO l FROM public.symbol_risk_configuration_leases WHERE lease_id=p_lease_id FOR UPDATE;
 SELECT * INTO r FROM public.capital_reservations
  WHERE lease_id=l.lease_id AND lease_fencing_generation=l.fencing_generation
  FOR UPDATE;
 SELECT * INTO c FROM public.strategy_instrument_claims
  WHERE claim_id=r.claim_id FOR UPDATE;
 shared_owner_claim:=c.reservation_id IS DISTINCT FROM r.reservation_id;
 SELECT * INTO intent FROM public.order_events
  WHERE event_type='ENTRY_INTENT' AND pool_id=l.pool_id AND epoch_id=l.epoch_id
   AND strategy_id=r.strategy_id AND request_id=r.request_id
   AND instrument_id=r.instrument_id;
 IF l.fencing_generation IS DISTINCT FROM p_generation
    OR l.owner_strategy_id IS DISTINCT FROM trim(p_owner_strategy_id)
    OR p_owner_instance_id IS NULL OR btrim(p_owner_instance_id)=''
    OR p_owner_instance_id IS DISTINCT FROM btrim(p_owner_instance_id)
    OR l.owner_instance_id IS DISTINCT FROM p_owner_instance_id
    OR upper(l.instrument_id) IS DISTINCT FROM upper(trim(p_instrument_id))
    OR r.reservation_id IS NULL OR intent.id IS NULL
    OR l.state NOT IN ('HELD','MUTATING') THEN
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason','symbol mutation lease identity or lifecycle is invalid');
 END IF;
 IF r.state<>'HELD'
    OR r.held_quantity IS DISTINCT FROM r.approved_quantity
    OR r.committed_quantity<>0
    OR r.expires_at<=clock_timestamp()
    OR r.pool_id IS DISTINCT FROM l.pool_id
    OR r.epoch_id IS DISTINCT FROM l.epoch_id
    OR lower(r.pool_key) IS DISTINCT FROM lower(l.pool_key)
    OR r.strategy_id IS DISTINCT FROM l.owner_strategy_id
    OR upper(r.instrument_id) IS DISTINCT FROM upper(l.instrument_id)
    OR c.claim_id IS NULL OR NOT c.active
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR upper(c.instrument_id) IS DISTINCT FROM upper(r.instrument_id)
    OR c.position_side IS DISTINCT FROM r.position_side
    OR (shared_owner_claim AND c.lifecycle_state<>'ACTIVE')
    OR (NOT shared_owner_claim AND (
      c.reservation_id IS DISTINCT FROM r.reservation_id
      OR c.lifecycle_state<>'PROVISIONAL'))
    OR intent.client_order_id IS DISTINCT FROM r.client_order_id
    OR intent.position_side IS DISTINCT FROM r.position_side
    OR intent.side IS DISTINCT FROM r.side THEN
  UPDATE public.symbol_risk_configuration_leases
   SET state='RECOVERY_REQUIRED',
       recovery_reason='reservation or claim is stale before signed mutation',
       updated_at=clock_timestamp()
   WHERE lease_id=p_lease_id AND state IN('HELD','MUTATING')
   RETURNING * INTO l;
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason',l.recovery_reason);
 END IF;
 IF p_mutation_plan IS NULL OR jsonb_typeof(p_mutation_plan)<>'object'
    OR (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(p_mutation_plan) key)
       IS DISTINCT FROM ARRAY['steps']::text[]
    OR jsonb_typeof(p_mutation_plan->'steps')<>'array' THEN
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason','symbol mutation plan shape is invalid');
 END IF;
 step_count:=jsonb_array_length(p_mutation_plan->'steps');
 IF step_count NOT IN (1,2) OR p_step_index<1 OR p_step_index>step_count THEN
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason','symbol mutation plan step is invalid');
 END IF;
 FOR v_index IN 0..step_count-1 LOOP
  step:=(p_mutation_plan->'steps')->v_index;
  IF jsonb_typeof(step)<>'object'
     OR (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(step) key)
        IS DISTINCT FROM ARRAY['kind','value']::text[]
     OR jsonb_typeof(step->'kind')<>'string'
     OR jsonb_typeof(step->'value')<>'string' THEN
   RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
    'fencing_generation',l.fencing_generation,'state',l.state,
    'block_reason','symbol mutation plan step shape is invalid');
  END IF;
  step_kind:=step->>'kind';
  step_value:=step->>'value';
  IF step_kind='MARGIN_TYPE' THEN
   IF step_value IS DISTINCT FROM intent.margin_mode
      OR step_value IS DISTINCT FROM upper(btrim(step_value)) THEN
    RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
     'fencing_generation',l.fencing_generation,'state',l.state,
     'block_reason','symbol mutation margin target differs from immutable intent');
   END IF;
  ELSIF step_kind='LEVERAGE' THEN
   IF step_value !~ '^(0|[1-9][0-9]*)\.[0-9]{18}$'
      OR step_value::numeric IS DISTINCT FROM intent.requested_leverage
      OR step_value IS DISTINCT FROM intent.requested_leverage::numeric(38,18)::text THEN
    RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
     'fencing_generation',l.fencing_generation,'state',l.state,
     'block_reason','symbol mutation leverage target differs from immutable intent');
   END IF;
  ELSE
   RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
    'fencing_generation',l.fencing_generation,'state',l.state,
    'block_reason','symbol mutation kind is invalid');
  END IF;
 END LOOP;
 IF step_count=2 AND (p_mutation_plan->'steps'->0->>'kind')
    IS NOT DISTINCT FROM (p_mutation_plan->'steps'->1->>'kind') THEN
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason','symbol mutation plan contains a duplicate step');
 END IF;
 IF l.expires_at<=clock_timestamp() THEN
  UPDATE public.symbol_risk_configuration_leases
   SET state='RECOVERY_REQUIRED',recovery_reason='lease expired before signed mutation',
       updated_at=clock_timestamp()
   WHERE lease_id=p_lease_id RETURNING * INTO l;
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason',l.recovery_reason);
 END IF;
 IF l.state='HELD' AND p_step_index<>1 THEN
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason','symbol mutation plan step is out of order');
 END IF;
 IF l.state='MUTATING' AND l.mutation_plan IS DISTINCT FROM p_mutation_plan THEN
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason','symbol mutation plan differs from the immutable lease plan');
 END IF;
 IF l.state='MUTATING' AND p_step_index=l.last_validated_step THEN
  RETURN jsonb_build_object('authorized',true,'replayed',true,
   'lease_id',p_lease_id,'fencing_generation',l.fencing_generation,
   'state',l.state,'last_validated_step',l.last_validated_step);
 END IF;
 IF l.state='MUTATING' AND p_step_index<>l.last_validated_step+1 THEN
  RETURN jsonb_build_object('authorized',false,'lease_id',p_lease_id,
   'fencing_generation',l.fencing_generation,'state',l.state,
   'block_reason','symbol mutation plan step is out of order');
 END IF;
 step:=(p_mutation_plan->'steps')->((p_step_index-1)::integer);
 UPDATE public.symbol_risk_configuration_leases SET state='MUTATING',
  mutation_plan=COALESCE(mutation_plan,p_mutation_plan),
  last_validated_step=p_step_index,mutation_kind=step->>'kind',
  updated_at=clock_timestamp() WHERE lease_id=p_lease_id RETURNING * INTO l;
 RETURN jsonb_build_object('authorized',true,'replayed',false,
  'lease_id',p_lease_id,'fencing_generation',l.fencing_generation,
  'state',l.state,'last_validated_step',l.last_validated_step,
  'mutation_kind',l.mutation_kind);
END
$function$;
ALTER FUNCTION public.validate_symbol_risk_configuration_mutation(
 uuid,bigint,text,text,text,jsonb,bigint) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_symbol_risk_configuration_mutation(
 uuid,bigint,text,text,text,jsonb,bigint) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.complete_symbol_risk_configuration(
 p_lease_id uuid,p_generation bigint,p_owner_strategy_id text,
 p_owner_instance_id text,p_instrument_id text,p_observed_leverage numeric,
 p_observed_margin_mode text,p_signed_readback_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE l public.symbol_risk_configuration_leases%ROWTYPE;
        r public.capital_reservations%ROWTYPE;
        c public.strategy_instrument_claims%ROWTYPE;
        intent public.order_events%ROWTYPE;
        pool public.accounting_pools%ROWTYPE;
        shared_owner_claim boolean:=false;
        mutation_step_count bigint:=0;
        v_recovery_reason text;
        observed_margin text;
        intended_margin text;
BEGIN
 SELECT * INTO l FROM public.symbol_risk_configuration_leases
  WHERE lease_id=p_lease_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'symbol lease is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(l.pool_id,l.epoch_id);
 PERFORM pg_advisory_xact_lock(hashtextextended(
  lower(l.pool_key)||E'\x1f'||upper(l.instrument_id),0));
 SELECT * INTO l FROM public.symbol_risk_configuration_leases
  WHERE lease_id=p_lease_id FOR UPDATE;
 IF l.fencing_generation IS DISTINCT FROM p_generation
    OR p_owner_strategy_id IS NULL
    OR p_owner_strategy_id IS DISTINCT FROM btrim(p_owner_strategy_id)
    OR l.owner_strategy_id IS DISTINCT FROM p_owner_strategy_id
    OR p_owner_instance_id IS NULL
    OR p_owner_instance_id IS DISTINCT FROM btrim(p_owner_instance_id)
    OR l.owner_instance_id IS DISTINCT FROM p_owner_instance_id
    OR p_instrument_id IS NULL
    OR p_instrument_id IS DISTINCT FROM btrim(p_instrument_id)
    OR l.instrument_id IS DISTINCT FROM p_instrument_id THEN
  RAISE EXCEPTION 'symbol lease completion identity or fence conflicts'
   USING ERRCODE='40001';
 END IF;
 SELECT * INTO r FROM public.capital_reservations
  WHERE lease_id=l.lease_id AND lease_fencing_generation=l.fencing_generation
   AND pool_id=l.pool_id AND epoch_id=l.epoch_id FOR UPDATE;
 SELECT * INTO c FROM public.strategy_instrument_claims
  WHERE claim_id=r.claim_id FOR UPDATE;
 shared_owner_claim:=c.reservation_id IS DISTINCT FROM r.reservation_id;
 SELECT * INTO intent FROM public.order_events
  WHERE event_type='ENTRY_INTENT' AND pool_id=r.pool_id AND epoch_id=r.epoch_id
   AND strategy_id=r.strategy_id AND request_id=r.request_id
   AND instrument_id=r.instrument_id AND side=r.side
   AND position_side=r.position_side FOR UPDATE;
 SELECT * INTO pool FROM public.accounting_pools WHERE id=l.pool_id;
 observed_margin:=CASE WHEN upper(p_observed_margin_mode) IN('CROSS','CROSSED')
   THEN 'CROSS' ELSE upper(p_observed_margin_mode) END;
 intended_margin:=CASE WHEN upper(intent.margin_mode) IN('CROSS','CROSSED')
   THEN 'CROSS' ELSE upper(intent.margin_mode) END;
 IF l.state='RELEASED' THEN
  IF r.reservation_id IS NULL OR intent.id IS NULL OR pool.pool_kind<>'FUTURES'
     OR p_signed_readback_at IS DISTINCT FROM l.confirmed_at
     OR p_observed_leverage IS DISTINCT FROM intent.requested_leverage
     OR observed_margin IS DISTINCT FROM intended_margin THEN
   RAISE EXCEPTION 'symbol lease completion replay conflicts with signed evidence'
    USING ERRCODE='40001';
  END IF;
  RETURN jsonb_build_object('lease_id',l.lease_id,
   'fencing_generation',l.fencing_generation,'reservation_id',r.reservation_id,
   'state','RELEASED','confirmed_at',l.confirmed_at,'replayed',true);
 END IF;
 IF l.state NOT IN('HELD','MUTATING') THEN
  RAISE EXCEPTION 'symbol lease completion is not in a completable state'
   USING ERRCODE='40001';
 END IF;
 IF l.expires_at<=clock_timestamp() THEN
  v_recovery_reason:='lease expired before foreground signed readback';
  UPDATE public.symbol_risk_configuration_leases
   SET state='RECOVERY_REQUIRED',recovery_reason=v_recovery_reason,
       updated_at=clock_timestamp()
   WHERE lease_id=l.lease_id RETURNING * INTO l;
  RETURN jsonb_build_object('lease_id',l.lease_id,
   'fencing_generation',l.fencing_generation,'reservation_id',r.reservation_id,
   'state',l.state,'block_reason',v_recovery_reason,'replayed',false);
 END IF;
 IF r.reservation_id IS NULL OR c.claim_id IS NULL OR intent.id IS NULL
    OR pool.pool_kind<>'FUTURES'
    OR r.state<>'HELD'
    OR r.held_quantity IS DISTINCT FROM r.approved_quantity
    OR r.committed_quantity<>0 OR r.expires_at<=clock_timestamp()
    OR r.pool_id IS DISTINCT FROM l.pool_id OR r.epoch_id IS DISTINCT FROM l.epoch_id
    OR lower(r.pool_key) IS DISTINCT FROM lower(l.pool_key)
    OR r.strategy_id IS DISTINCT FROM l.owner_strategy_id
    OR r.instrument_id IS DISTINCT FROM l.instrument_id
    OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR c.instrument_id IS DISTINCT FROM r.instrument_id
    OR c.position_side IS DISTINCT FROM r.position_side OR NOT c.active
    OR (shared_owner_claim AND c.lifecycle_state<>'ACTIVE')
    OR (NOT shared_owner_claim AND (c.reservation_id IS DISTINCT FROM r.reservation_id
      OR c.lifecycle_state<>'PROVISIONAL'))
    OR intent.client_order_id IS DISTINCT FROM r.client_order_id
    OR intent.requested_leverage IS NULL OR intent.requested_leverage<=0
    OR intent.margin_mode IS NULL THEN
  v_recovery_reason:='reservation, claim, or immutable entry intent is stale';
  UPDATE public.symbol_risk_configuration_leases
   SET state='RECOVERY_REQUIRED',recovery_reason=v_recovery_reason,
       updated_at=clock_timestamp()
   WHERE lease_id=l.lease_id RETURNING * INTO l;
  RETURN jsonb_build_object('lease_id',l.lease_id,
   'fencing_generation',l.fencing_generation,'reservation_id',r.reservation_id,
   'state',l.state,'block_reason',v_recovery_reason,'replayed',false);
 END IF;
 IF l.state='MUTATING' THEN
  IF l.mutation_plan IS NULL OR jsonb_typeof(l.mutation_plan)<>'object'
     OR jsonb_typeof(l.mutation_plan->'steps')<>'array' THEN
   mutation_step_count:=0;
  ELSE
   mutation_step_count:=jsonb_array_length(l.mutation_plan->'steps');
  END IF;
  IF mutation_step_count NOT IN(1,2)
     OR l.last_validated_step IS DISTINCT FROM mutation_step_count THEN
   v_recovery_reason:='symbol mutation plan is incomplete at foreground readback';
   UPDATE public.symbol_risk_configuration_leases
    SET state='RECOVERY_REQUIRED',recovery_reason=v_recovery_reason,
        updated_at=clock_timestamp()
    WHERE lease_id=l.lease_id RETURNING * INTO l;
   RETURN jsonb_build_object('lease_id',l.lease_id,
    'fencing_generation',l.fencing_generation,'reservation_id',r.reservation_id,
    'state',l.state,'block_reason',v_recovery_reason,'replayed',false);
  END IF;
 END IF;
 IF p_signed_readback_at IS NULL OR NOT isfinite(p_signed_readback_at)
    OR p_signed_readback_at<clock_timestamp()-interval '30 seconds'
    OR p_signed_readback_at>clock_timestamp()+interval '1 second'
    OR (l.state='MUTATING' AND p_signed_readback_at<=l.updated_at)
    OR (l.state='HELD' AND p_signed_readback_at<=l.created_at)
    OR p_observed_leverage IS NULL OR p_observed_leverage<=0
    OR p_observed_leverage>125
    OR p_observed_leverage<>trunc(p_observed_leverage)
    OR p_observed_margin_mode NOT IN('ISOLATED','CROSSED')
    OR p_observed_leverage IS DISTINCT FROM intent.requested_leverage
    OR observed_margin IS DISTINCT FROM intended_margin THEN
  IF l.state='MUTATING' THEN
   v_recovery_reason:='mutated symbol configuration lacks exact fresh signed readback';
   UPDATE public.symbol_risk_configuration_leases
    SET state='RECOVERY_REQUIRED',recovery_reason=v_recovery_reason,
        updated_at=clock_timestamp()
    WHERE lease_id=l.lease_id RETURNING * INTO l;
   RETURN jsonb_build_object('lease_id',l.lease_id,
    'fencing_generation',l.fencing_generation,'reservation_id',r.reservation_id,
    'state',l.state,'block_reason',v_recovery_reason,'replayed',false);
  END IF;
  RAISE EXCEPTION 'symbol lease completion lacks exact fresh signed readback'
   USING ERRCODE='23514';
 END IF;
 UPDATE public.symbol_risk_configuration_leases
  SET state='RELEASED',confirmed_at=p_signed_readback_at,
      updated_at=clock_timestamp()
  WHERE lease_id=l.lease_id RETURNING * INTO l;
 RETURN jsonb_build_object('lease_id',l.lease_id,
  'fencing_generation',l.fencing_generation,'reservation_id',r.reservation_id,
  'state',l.state,'confirmed_at',l.confirmed_at,'replayed',false);
END
$function$;
ALTER FUNCTION public.complete_symbol_risk_configuration(
 uuid,bigint,text,text,text,numeric,text,timestamptz) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.complete_symbol_risk_configuration(
 uuid,bigint,text,text,text,numeric,text,timestamptz) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public._symbol_risk_configuration_release_proof(
 p_lease_id uuid,p_signed_readback_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE l public.symbol_risk_configuration_leases%ROWTYPE;
        r public.capital_reservations%ROWTYPE;
        intent public.order_events%ROWTYPE;
        pool public.accounting_pools%ROWTYPE;
        fresh public.account_reconciliation_runs%ROWTYPE;
        snapshot public.venue_account_snapshots%ROWTYPE;
        durable_readback boolean:=false;
        exact_configuration boolean:=false;
        matched_position_count bigint:=0;
        exact_configuration_count bigint:=0;
BEGIN
 SELECT * INTO l FROM public.symbol_risk_configuration_leases
  WHERE lease_id=p_lease_id;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'symbol lease is missing' USING ERRCODE='23503';
 END IF;
 SELECT * INTO pool FROM public.accounting_pools WHERE id=l.pool_id;
 SELECT * INTO r FROM public.capital_reservations
  WHERE lease_id=l.lease_id AND lease_fencing_generation=l.fencing_generation
   AND pool_id=l.pool_id AND epoch_id=l.epoch_id;
 SELECT * INTO intent FROM public.order_events
  WHERE event_type='ENTRY_INTENT' AND pool_id=r.pool_id AND epoch_id=r.epoch_id
   AND strategy_id=r.strategy_id AND request_id=r.request_id
   AND instrument_id=r.instrument_id AND side=r.side
   AND position_side=r.position_side;
 SELECT * INTO fresh FROM public.account_reconciliation_runs
  WHERE pool_id=l.pool_id AND epoch_id=l.epoch_id
   AND operation_kind='RECONCILIATION'
   AND source_fresh_at=p_signed_readback_at
  ORDER BY created_at DESC LIMIT 1;
 SELECT * INTO snapshot FROM public.venue_account_snapshots
  WHERE id=fresh.source_snapshot_id AND pool_id=l.pool_id AND epoch_id=l.epoch_id;
 durable_readback:=p_signed_readback_at IS NOT NULL
   AND l.state IN('HELD','MUTATING','RECOVERY_REQUIRED')
   AND (l.state='RECOVERY_REQUIRED' OR l.expires_at>clock_timestamp())
   AND fresh.id IS NOT NULL AND snapshot.id IS NOT NULL
   AND fresh.status IS NOT DISTINCT FROM 'HEALTHY'
   AND snapshot.freshness_state IS NOT DISTINCT FROM 'FRESH'
   AND fresh.source_fresh_at IS NOT DISTINCT FROM snapshot.fetched_at
   AND snapshot.fetched_at IS NOT DISTINCT FROM p_signed_readback_at
   AND snapshot.fetched_at>=clock_timestamp()-interval '30 seconds'
   AND snapshot.source_event_time>=clock_timestamp()-interval '30 seconds'
   AND snapshot.fetched_at<=clock_timestamp()+interval '1 second'
   AND snapshot.source_event_time<=clock_timestamp()+interval '1 second'
   AND snapshot.fetched_at>CASE WHEN l.state IN('MUTATING','RECOVERY_REQUIRED')
     THEN l.updated_at ELSE l.created_at END;
 IF pool.pool_kind='FUTURES' AND r.reservation_id IS NOT NULL
    AND intent.id IS NOT NULL AND intent.requested_leverage IS NOT NULL
    AND intent.requested_leverage>0 AND intent.margin_mode IS NOT NULL THEN
  SELECT count(*),count(*) FILTER (WHERE
     COALESCE(pos->>'leverage','') ~ '^(0|[1-9][0-9]*)(\\.[0-9]+)?$'
     AND CASE WHEN COALESCE(pos->>'leverage','')
         ~ '^(0|[1-9][0-9]*)(\\.[0-9]+)?$'
       THEN (pos->>'leverage')::numeric END=intent.requested_leverage
     AND CASE
       WHEN upper(COALESCE(pos->>'margin_mode',pos->>'marginType',''))
            IN ('CROSS','CROSSED') THEN 'CROSS'
       ELSE upper(COALESCE(pos->>'margin_mode',pos->>'marginType',''))
     END=CASE
       WHEN upper(intent.margin_mode) IN ('CROSS','CROSSED') THEN 'CROSS'
       ELSE upper(intent.margin_mode)
     END)
   INTO matched_position_count,exact_configuration_count
   FROM jsonb_array_elements(CASE
     WHEN jsonb_typeof(snapshot.raw_payload->'positions')='array'
     THEN snapshot.raw_payload->'positions' ELSE '[]'::jsonb END) pos
    WHERE COALESCE(pos->>'instrument_id',pos->>'symbol') IN(
      r.instrument_id,split_part(r.instrument_id,'-',1),
      split_part(r.instrument_id,'.',1))
     AND upper(COALESCE(pos->>'position_side',pos->>'positionSide',r.position_side))
         IN(r.position_side,'BOTH');
  exact_configuration:=matched_position_count=1
    AND exact_configuration_count=1;
 END IF;
 RETURN jsonb_build_object(
  'release_ready',durable_readback AND (
    pool.pool_kind<>'FUTURES' OR exact_configuration),
  'durable_readback',durable_readback,
  'configuration_required',pool.pool_kind='FUTURES',
  'exact_configuration',exact_configuration,
  'signed_readback_at',p_signed_readback_at);
END
$function$;
ALTER FUNCTION public._symbol_risk_configuration_release_proof(uuid,timestamptz)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public._symbol_risk_configuration_release_proof(uuid,timestamptz)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.release_symbol_risk_configuration(
 p_lease_id uuid,p_generation bigint,p_signed_readback_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE l public.symbol_risk_configuration_leases%ROWTYPE;
        r public.capital_reservations%ROWTYPE;
        intent public.order_events%ROWTYPE;
        fresh public.account_reconciliation_runs%ROWTYPE;
        snapshot public.venue_account_snapshots%ROWTYPE;
        proof jsonb;
        exact_configuration boolean:=false;
        matched_position_count bigint:=0;
        exact_configuration_count bigint:=0;
BEGIN
 SELECT * INTO l FROM public.symbol_risk_configuration_leases WHERE lease_id=p_lease_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'symbol lease is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(l.pool_id,l.epoch_id);
 SELECT * INTO l FROM public.symbol_risk_configuration_leases WHERE lease_id=p_lease_id FOR UPDATE;
 IF l.fencing_generation IS DISTINCT FROM p_generation THEN
  RAISE EXCEPTION 'symbol lease fencing conflict' USING ERRCODE='40001';
 END IF;
 IF l.state='RELEASED' THEN
  IF p_signed_readback_at IS DISTINCT FROM l.confirmed_at THEN
   RAISE EXCEPTION 'symbol lease replay conflicts with durable signed readback'
    USING ERRCODE='40001';
  END IF;
  RETURN jsonb_build_object('lease_id',p_lease_id,
   'fencing_generation',p_generation,'state','RELEASED',
   'confirmed_at',l.confirmed_at,'replayed',true);
 END IF;
 IF l.state NOT IN ('HELD','MUTATING') THEN
  RAISE EXCEPTION 'symbol lease release is not in a releasable state'
   USING ERRCODE='40001';
 END IF;
 IF l.expires_at<=clock_timestamp() THEN
  UPDATE public.symbol_risk_configuration_leases SET state='RECOVERY_REQUIRED',
   updated_at=clock_timestamp() WHERE lease_id=p_lease_id RETURNING * INTO l;
 RETURN jsonb_build_object('lease_id',p_lease_id,
   'fencing_generation',p_generation,'state','RECOVERY_REQUIRED',
   'block_reason','lease expired before durable signed readback','replayed',false);
 END IF;
 proof:=public._symbol_risk_configuration_release_proof(
   p_lease_id,p_signed_readback_at);
 IF NOT COALESCE((proof->>'release_ready')::boolean,false) THEN
  RAISE EXCEPTION 'symbol lease release lacks durable signed readback'
   USING ERRCODE='23514';
 END IF;
 SELECT * INTO fresh FROM public.account_reconciliation_runs
  WHERE pool_id=l.pool_id AND epoch_id=l.epoch_id
   AND operation_kind='RECONCILIATION'
   AND source_fresh_at=p_signed_readback_at
  ORDER BY created_at DESC LIMIT 1;
 SELECT * INTO snapshot FROM public.venue_account_snapshots
  WHERE id=fresh.source_snapshot_id AND pool_id=l.pool_id AND epoch_id=l.epoch_id;
 IF p_signed_readback_at IS NULL OR fresh.id IS NULL OR snapshot.id IS NULL
    OR fresh.status IS DISTINCT FROM 'HEALTHY'
    OR snapshot.freshness_state IS DISTINCT FROM 'FRESH'
    OR fresh.source_fresh_at IS DISTINCT FROM snapshot.fetched_at
    OR snapshot.fetched_at IS DISTINCT FROM p_signed_readback_at
    OR snapshot.fetched_at<clock_timestamp()-interval '30 seconds'
    OR snapshot.source_event_time<clock_timestamp()-interval '30 seconds'
    OR snapshot.fetched_at>clock_timestamp()+interval '1 second'
    OR snapshot.source_event_time>clock_timestamp()+interval '1 second'
    OR snapshot.fetched_at<=l.created_at
    OR (l.state='MUTATING' AND snapshot.fetched_at<=l.updated_at) THEN
  RAISE EXCEPTION 'symbol lease release lacks durable signed readback'
   USING ERRCODE='23514';
 END IF;
 IF (SELECT pool_kind FROM public.accounting_pools WHERE id=l.pool_id)='FUTURES' THEN
  SELECT * INTO r FROM public.capital_reservations
   WHERE lease_id=l.lease_id AND lease_fencing_generation=l.fencing_generation
    AND pool_id=l.pool_id AND epoch_id=l.epoch_id;
  SELECT * INTO intent FROM public.order_events
   WHERE event_type='ENTRY_INTENT' AND pool_id=r.pool_id AND epoch_id=r.epoch_id
    AND strategy_id=r.strategy_id AND request_id=r.request_id
    AND instrument_id=r.instrument_id AND side=r.side
    AND position_side=r.position_side;
  IF r.reservation_id IS NOT NULL AND intent.id IS NOT NULL
     AND intent.requested_leverage IS NOT NULL AND intent.margin_mode IS NOT NULL THEN
   SELECT count(*),count(*) FILTER (WHERE
      COALESCE(pos->>'leverage','') ~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
      AND CASE WHEN COALESCE(pos->>'leverage','')
          ~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$'
        THEN (pos->>'leverage')::numeric END=intent.requested_leverage
      AND CASE
        WHEN upper(COALESCE(pos->>'margin_mode',pos->>'marginType',''))
             IN ('CROSS','CROSSED') THEN 'CROSS'
        ELSE upper(COALESCE(pos->>'margin_mode',pos->>'marginType',''))
      END=CASE
        WHEN upper(intent.margin_mode) IN ('CROSS','CROSSED') THEN 'CROSS'
        ELSE upper(intent.margin_mode)
      END)
    INTO matched_position_count,exact_configuration_count
    FROM jsonb_array_elements(CASE
      WHEN jsonb_typeof(snapshot.raw_payload->'positions')='array'
      THEN snapshot.raw_payload->'positions' ELSE '[]'::jsonb END) pos
     WHERE COALESCE(pos->>'instrument_id',pos->>'symbol') IN(
       r.instrument_id,split_part(r.instrument_id,'-',1),
       split_part(r.instrument_id,'.',1))
      AND upper(COALESCE(pos->>'position_side',pos->>'positionSide',r.position_side))
          IN(r.position_side,'BOTH');
   exact_configuration:=matched_position_count=1
     AND exact_configuration_count=1;
  END IF;
  IF NOT exact_configuration THEN
   RAISE EXCEPTION 'symbol lease release lacks durable signed readback'
    USING ERRCODE='23514';
  END IF;
 END IF;
 UPDATE public.symbol_risk_configuration_leases SET state='RELEASED',
  confirmed_at=p_signed_readback_at,updated_at=clock_timestamp() WHERE lease_id=p_lease_id;
 RETURN jsonb_build_object('lease_id',p_lease_id,'fencing_generation',p_generation,
  'state','RELEASED','confirmed_at',p_signed_readback_at,'replayed',false);
END
$function$;
ALTER FUNCTION public.release_symbol_risk_configuration(uuid,bigint,timestamptz)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.release_symbol_risk_configuration(uuid,bigint,timestamptz)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.read_symbol_risk_configuration_release_candidates(
 p_pool_id uuid,p_epoch_id uuid,p_signed_readback_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE result jsonb;
BEGIN
 PERFORM public.lock_accounting_pool_epoch(p_pool_id,p_epoch_id);
 SELECT COALESCE(jsonb_agg(jsonb_build_object(
   'lease_id',lease.lease_id::text,
   'fencing_generation',lease.fencing_generation
  ) ORDER BY lease.lease_id),'[]'::jsonb)
 INTO result
 FROM public.symbol_risk_configuration_leases lease
 CROSS JOIN LATERAL (SELECT public._symbol_risk_configuration_release_proof(
   lease.lease_id,p_signed_readback_at) AS value) proof
 WHERE lease.pool_id=p_pool_id AND lease.epoch_id=p_epoch_id
  AND lease.state IN('HELD','MUTATING')
  AND COALESCE((proof.value->>'release_ready')::boolean,false);
 RETURN result;
END
$function$;
ALTER FUNCTION public.read_symbol_risk_configuration_release_candidates(
 uuid,uuid,timestamptz) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_symbol_risk_configuration_release_candidates(
 uuid,uuid,timestamptz) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.recover_symbol_risk_configuration(
 p_lease_id uuid,p_generation bigint,p_signed_readback_at timestamptz,p_reason text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE l public.symbol_risk_configuration_leases%ROWTYPE;
        proof jsonb;
BEGIN
 SELECT * INTO l FROM public.symbol_risk_configuration_leases WHERE lease_id=p_lease_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'symbol lease is missing' USING ERRCODE='23503'; END IF;
 PERFORM public.lock_accounting_pool_epoch(l.pool_id,l.epoch_id);
 SELECT * INTO l FROM public.symbol_risk_configuration_leases WHERE lease_id=p_lease_id FOR UPDATE;
 IF l.fencing_generation IS DISTINCT FROM p_generation THEN
  RAISE EXCEPTION 'symbol lease recovery fencing conflict' USING ERRCODE='40001';
 END IF;
 IF l.state='RELEASED' THEN
  IF l.recovery_reason IS NULL
     OR p_signed_readback_at IS DISTINCT FROM l.confirmed_at
     OR p_reason IS DISTINCT FROM l.recovery_reason THEN
   RAISE EXCEPTION 'symbol lease recovery replay conflicts with durable signed readback or reason'
    USING ERRCODE='40001';
  END IF;
  RETURN jsonb_build_object('lease_id',p_lease_id,
   'fencing_generation',p_generation,'state','RELEASED',
   'confirmed_at',l.confirmed_at,'replayed',true);
 END IF;
 proof:=public._symbol_risk_configuration_release_proof(
   p_lease_id,p_signed_readback_at);
 IF l.state<>'RECOVERY_REQUIRED'
    OR NOT COALESCE((proof->>'release_ready')::boolean,false)
    OR NOT EXISTS(SELECT 1 FROM public.capital_reservations r
      JOIN public.strategy_instrument_claims c
        ON c.claim_id=r.claim_id
      WHERE r.lease_id=l.lease_id
       AND r.lease_fencing_generation=l.fencing_generation
       AND r.pool_id=l.pool_id AND r.epoch_id=l.epoch_id
       AND r.strategy_id=l.owner_strategy_id
       AND upper(r.instrument_id)=upper(l.instrument_id)
       AND r.state='HELD' AND r.held_quantity>0 AND r.committed_quantity=0
       AND r.client_order_id IS NOT NULL AND r.venue_order_id IS NULL
       AND c.active
       AND ((c.reservation_id=r.reservation_id
              AND c.lifecycle_state='PROVISIONAL')
         OR (c.reservation_id IS DISTINCT FROM r.reservation_id
              AND c.lifecycle_state IN ('ACTIVE','RECOVERY_REQUIRED')))
       AND c.pool_key=r.pool_key AND c.epoch_id=r.epoch_id
       AND c.strategy_id=r.strategy_id
       AND upper(c.instrument_id)=upper(r.instrument_id)
       AND c.position_side=r.position_side)
    OR p_reason IS NULL OR NOT (
      char_length(p_reason) BETWEEN 1 AND 256
      AND p_reason ~ '[^[:space:]]'
      AND p_reason !~ '^[[:space:]]'
      AND p_reason !~ '[[:space:]]$') THEN
  RAISE EXCEPTION 'symbol lease recovery lacks fenced signed readback or durable signed readback'
   USING ERRCODE='23514';
 END IF;
 UPDATE public.symbol_risk_configuration_leases SET state='RELEASED',
  confirmed_at=p_signed_readback_at,recovery_reason=p_reason,
  updated_at=clock_timestamp() WHERE lease_id=p_lease_id;
 RETURN jsonb_build_object('lease_id',p_lease_id,'fencing_generation',p_generation,
  'state','RELEASED','confirmed_at',p_signed_readback_at,'replayed',false);
END
$function$;
ALTER FUNCTION public.recover_symbol_risk_configuration(uuid,bigint,timestamptz,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.recover_symbol_risk_configuration(uuid,bigint,timestamptz,text)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public._capital_reservation_recovery_authority(
 p_reservation_id uuid
) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
 pool public.accounting_pools%ROWTYPE;
 epoch public.accounting_epochs%ROWTYPE;
 alloc public.strategy_capital_allocations%ROWTYPE;
 fresh public.account_reconciliation_runs%ROWTYPE;
 snapshot public.venue_account_snapshots%ROWTYPE;
 policy jsonb; house_balance numeric; house_reserve_floor numeric;
 physical_available numeric;
BEGIN
 SELECT * INTO r FROM public.capital_reservations
  WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN
  RETURN jsonb_build_object('eligible',false,'block_reason','reservation is missing');
 END IF;
 SELECT * INTO pool FROM public.accounting_pools WHERE id=r.pool_id;
 SELECT * INTO epoch FROM public.accounting_epochs
  WHERE id=r.epoch_id AND pool_id=r.pool_id;
 SELECT * INTO alloc FROM public.strategy_capital_allocations
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id AND strategy_id=r.strategy_id;
 SELECT * INTO fresh FROM public.account_reconciliation_runs
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id
   AND operation_kind='RECONCILIATION'
  ORDER BY created_at DESC LIMIT 1;
 SELECT * INTO snapshot FROM public.venue_account_snapshots
  WHERE id=fresh.source_snapshot_id AND pool_id=r.pool_id AND epoch_id=r.epoch_id;
 policy:=epoch.tie_out_evidence->'capital_risk_policy';
 SELECT COALESCE(sum(amount),0) INTO house_balance
  FROM public.accounting_postings
  WHERE pool_id=r.pool_id AND epoch_id=r.epoch_id
   AND account_scope='HOUSE' AND account_key='HOUSE/RESERVE'
   AND asset=pool.asset;
 physical_available:=CASE pool.pool_kind WHEN 'FUTURES'
  THEN snapshot.available_balance ELSE snapshot.spot_free END;
 IF epoch.state IS DISTINCT FROM 'ACTIVE' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','accounting epoch is not ACTIVE');
 ELSIF pool.eligibility_state IS DISTINCT FROM 'ELIGIBLE' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','accounting pool is not ELIGIBLE');
 ELSIF alloc.allocation_id IS NULL
   OR alloc.activation_state IS DISTINCT FROM 'ACTIVE'
   OR alloc.allocation_basis IS DISTINCT FROM 'FIXED_AMOUNT' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','active fixed allocation authority is missing');
 ELSIF policy IS NULL OR jsonb_typeof(policy)<>'object'
   OR (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(policy) key)
      IS DISTINCT FROM ARRAY[
       'freshness_max_age_ms','house_reserve_floor',
       'metadata_max_age_ms','pool_safety_buffer']::text[]
   OR policy->>'freshness_max_age_ms' IS DISTINCT FROM '30000'
   OR policy->>'metadata_max_age_ms' IS DISTINCT FROM '900000'
   OR policy->>'pool_safety_buffer' IS DISTINCT FROM '0.000' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','capital risk policy evidence is missing or invalid');
 ELSIF alloc.frozen_safety_buffer_pct IS NULL
   OR alloc.frozen_safety_buffer_pct<0 OR alloc.frozen_safety_buffer_pct>100
   OR alloc.capital_policy_hash !~ '^[0-9a-f]{64}$' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','frozen strategy capital policy is missing or invalid');
 ELSIF fresh.status IS DISTINCT FROM 'HEALTHY' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','reconciliation is not healthy');
 ELSIF NOT COALESCE(fresh.entry_authorization_enabled,false) THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','fresh entry-authorizing reconciliation is missing');
 ELSIF snapshot.id IS NULL OR snapshot.freshness_state IS DISTINCT FROM 'FRESH' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','authoritative balance snapshot is stale or incomplete');
 ELSIF fresh.source_fresh_at IS NULL THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','reconciliation source timestamp is missing');
 ELSIF snapshot.fetched_at IS NULL OR snapshot.source_event_time IS NULL THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','authoritative balance source timestamp is missing');
 ELSIF fresh.source_fresh_at IS DISTINCT FROM snapshot.fetched_at THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','reconciliation source timestamp does not match snapshot');
 ELSIF snapshot.fetched_at<clock_timestamp()-interval '30 seconds' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','authoritative balance snapshot is stale');
 ELSIF snapshot.source_event_time<clock_timestamp()-interval '30 seconds' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','authoritative balance source event is stale');
 ELSIF snapshot.fetched_at>clock_timestamp()+interval '1 second' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','authoritative balance snapshot timestamp is in the future');
 ELSIF snapshot.source_event_time>clock_timestamp()+interval '1 second' THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','authoritative balance source event timestamp is in the future');
 ELSIF (policy->>'house_reserve_floor'
   ~ '^(0|[1-9][0-9]*)(\.[0-9]+)?$') IS NOT TRUE THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','HOUSE reserve floor is missing or invalid');
 END IF;
 house_reserve_floor:=(policy->>'house_reserve_floor')::numeric;
 IF house_balance<house_reserve_floor OR house_balance<0 THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','HOUSE reserve is below required floor');
 ELSIF physical_available IS NULL THEN
  RETURN jsonb_build_object('eligible',false,
   'block_reason','max deployable is unavailable');
 END IF;
 RETURN jsonb_build_object('eligible',true,'block_reason',NULL,
  'pool_id',r.pool_id,'epoch_id',r.epoch_id,'strategy_id',r.strategy_id);
END
$function$;
ALTER FUNCTION public._capital_reservation_recovery_authority(uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public._capital_reservation_recovery_authority(uuid)
 FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.recover_orphaned_capital_reservation(
 p_pool_id uuid,p_reservation_id uuid,p_operator_identity text,p_reason text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE r public.capital_reservations%ROWTYPE;
        c public.strategy_instrument_claims%ROWTYPE;
        authority jsonb; proof jsonb;
        linked_remaining bigint:=0;
        proven_surviving bigint:=0;
BEGIN SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'reservation is missing' USING ERRCODE='23503'; END IF;
 IF r.pool_id IS DISTINCT FROM p_pool_id
    OR p_operator_identity IS NULL
    OR p_operator_identity IS DISTINCT FROM btrim(p_operator_identity)
    OR octet_length(p_operator_identity) NOT BETWEEN 1 AND 128
    OR p_reason IS NULL OR p_reason IS DISTINCT FROM btrim(p_reason)
    OR octet_length(p_reason) NOT BETWEEN 1 AND 256 THEN
  RAISE EXCEPTION 'reservation recovery identity is invalid' USING ERRCODE='23514';
 END IF;
 PERFORM public.lock_accounting_pool_epoch(r.pool_id,r.epoch_id);
 PERFORM 1 FROM public.accounting_pools
  WHERE id=r.pool_id FOR UPDATE;
 PERFORM 1 FROM public.accounting_epochs
  WHERE id=r.epoch_id AND pool_id=r.pool_id FOR UPDATE;
 SELECT * INTO c FROM public.strategy_instrument_claims WHERE claim_id=r.claim_id FOR UPDATE;
 PERFORM 1 FROM public.capital_reservations linked
  WHERE linked.claim_id=r.claim_id
  ORDER BY linked.reservation_id FOR UPDATE;
 PERFORM 1 FROM public.order_events linked_order
  WHERE EXISTS(
   SELECT 1 FROM public.capital_reservations linked
    WHERE linked.claim_id=r.claim_id
      AND linked.pool_id=linked_order.pool_id
      AND linked.epoch_id=linked_order.epoch_id
      AND linked.client_order_id=linked_order.client_order_id)
  ORDER BY linked_order.id FOR UPDATE;
 SELECT * INTO r FROM public.capital_reservations WHERE reservation_id=p_reservation_id FOR UPDATE;
 IF r.state NOT IN ('EXPIRED_BLOCKED','RELEASE_PENDING') OR r.committed_quantity<>0
    OR c.claim_id IS NULL
    OR c.epoch_id IS DISTINCT FROM r.epoch_id
    OR lower(c.pool_key) IS DISTINCT FROM lower(r.pool_key)
    OR c.strategy_id IS DISTINCT FROM r.strategy_id
    OR upper(c.instrument_id) IS DISTINCT FROM upper(r.instrument_id)
    OR c.position_side IS DISTINCT FROM r.position_side
    OR p_reason IS NULL OR btrim(p_reason)=''
    OR NOT EXISTS(
      SELECT 1 FROM public.order_events terminal
       WHERE terminal.pool_id=r.pool_id AND terminal.epoch_id=r.epoch_id
         AND terminal.strategy_id=r.strategy_id
         AND terminal.instrument_id=r.instrument_id
         AND terminal.client_order_id=r.client_order_id
         AND terminal.venue_order_id IS NOT DISTINCT FROM r.venue_order_id
         AND terminal.event_type IN ('CANCELED','CANCELLED','REJECTED','DENIED','EXPIRED'))
    OR EXISTS(
      SELECT 1 FROM public.order_events fill
       WHERE fill.pool_id=r.pool_id AND fill.epoch_id=r.epoch_id
         AND fill.strategy_id=r.strategy_id
         AND fill.instrument_id=r.instrument_id
         AND fill.client_order_id=r.client_order_id
         AND fill.event_type='FILLED') THEN
 RAISE EXCEPTION 'terminal venue order evidence is missing or exposure remains'
   USING ERRCODE='23514'; END IF;
 authority:=public._capital_reservation_recovery_authority(p_reservation_id);
 IF NOT COALESCE((authority->>'eligible')::boolean,false) THEN
  RAISE EXCEPTION 'bounded capital reservation authority is unavailable: %',
   COALESCE(authority->>'block_reason','unknown authority failure')
   USING ERRCODE='23514';
 END IF;
 proof:=public._capital_reservation_reconciliation_proof(p_reservation_id);
 IF NOT COALESCE((proof->>'fresh')::boolean,false)
    OR NOT COALESCE((proof->>'finalization_ready')::boolean,false)
    OR NOT COALESCE((proof->>'no_fill_terminal')::boolean,false)
    OR COALESCE((proof->>'open_order')::boolean,true)
    OR COALESCE((proof->>'filled_order')::boolean,true)
    OR jsonb_array_length(r.consumed_fill_evidence)<>0 THEN
  RAISE EXCEPTION 'authoritative signed recovery proof is missing or contradictory'
   USING ERRCODE='23514';
 END IF;
 UPDATE public.capital_reservations SET state='RELEASED',held_quantity=0,committed_quantity=0,
  block_reason=p_reason,updated_at=clock_timestamp() WHERE reservation_id=p_reservation_id RETURNING * INTO r;
 SELECT count(*),count(*) FILTER (WHERE
    linked.state IN('PARTIALLY_FILLED','FILLED')
    AND linked.order_class='ENTRY_INCREASE'
    AND linked.committed_quantity>0
    AND NOT EXISTS(
     SELECT 1 FROM public.order_events pending
      WHERE pending.pool_id=linked.pool_id AND pending.epoch_id=linked.epoch_id
        AND pending.strategy_id=linked.strategy_id
        AND pending.instrument_id=linked.instrument_id
        AND pending.client_order_id=linked.client_order_id
        AND pending.event_type NOT IN(
         'ENTRY_INTENT','FILLED','CANCELED','CANCELLED','REJECTED','DENIED',
         'EXPIRED','CLOSED')
        AND NOT EXISTS(
         SELECT 1 FROM public.order_events terminal
          WHERE terminal.pool_id=pending.pool_id
            AND terminal.epoch_id=pending.epoch_id
            AND terminal.strategy_id=pending.strategy_id
            AND terminal.instrument_id=pending.instrument_id
            AND terminal.client_order_id=pending.client_order_id
            AND terminal.id>pending.id
            AND terminal.event_type IN(
             'FILLED','CANCELED','CANCELLED','REJECTED','DENIED','EXPIRED','CLOSED')))
    AND EXISTS(
     SELECT 1 FROM jsonb_array_elements(linked.consumed_fill_evidence) evidence(value)
      JOIN public.order_events fill
        ON fill.id=CASE
          WHEN evidence.value->>'order_event_id' ~ '^[1-9][0-9]*$'
          THEN (evidence.value->>'order_event_id')::bigint END
       AND fill.pool_id=linked.pool_id AND fill.epoch_id=linked.epoch_id
       AND fill.strategy_id=linked.strategy_id
       AND fill.instrument_id=linked.instrument_id
       AND fill.client_order_id=linked.client_order_id
       AND fill.event_type='FILLED'
      WHERE evidence.value->>'evidence_kind' IS NULL))
  INTO linked_remaining,proven_surviving
  FROM public.capital_reservations linked
  WHERE linked.claim_id=c.claim_id AND linked.state<>'RELEASED';
 IF linked_remaining=0 THEN
  UPDATE public.strategy_instrument_claims SET lifecycle_state='RELEASED',active=false,
   released_at=clock_timestamp(),note='no linked nonreleased reservation remains',
   updated_at=clock_timestamp() WHERE claim_id=r.claim_id;
 ELSIF proven_surviving=linked_remaining THEN
  UPDATE public.strategy_instrument_claims SET lifecycle_state='ACTIVE',active=true,
   released_at=NULL,note='surviving linked ownership is proven by exact fill evidence',
   updated_at=clock_timestamp() WHERE claim_id=r.claim_id;
 ELSE
  UPDATE public.strategy_instrument_claims SET lifecycle_state='RECOVERY_REQUIRED',active=true,
   released_at=NULL,note='surviving linked ownership is unproven or mixed',
   updated_at=clock_timestamp() WHERE claim_id=r.claim_id;
 END IF;
 INSERT INTO public.nui_audit_log(source,actor,action,payload,result,detail)
 VALUES('accounting_manager',p_operator_identity,'reservation_orphan_recovered',
   jsonb_build_object('pool_id',p_pool_id,'reservation_id',r.reservation_id,
     'reason',p_reason)::text,'succeeded',r.state);
 RETURN jsonb_build_object('pool_id',p_pool_id,'reservation_id',r.reservation_id,
   'state',r.state,'replayed',false);
END
$function$;
ALTER FUNCTION public.recover_orphaned_capital_reservation(uuid,uuid,text,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.recover_orphaned_capital_reservation(uuid,uuid,text,text) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.read_accounting_manager_health()
RETURNS TABLE(
 pool_id text,epoch_id text,eligibility_state text,epoch_state text,
 snapshot_fetched_at timestamptz,income_covered_through timestamptz
) LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
 SELECT pool.id::text,epoch.id::text,pool.eligibility_state,
        epoch.state,snapshot.fetched_at,watermark.cursor_event_time
 FROM public.accounting_pools pool
 LEFT JOIN LATERAL(
  SELECT candidate.id,candidate.state FROM public.accounting_epochs candidate
  WHERE candidate.pool_id=pool.id AND candidate.state<>'CLOSED'
  ORDER BY candidate.created_at DESC LIMIT 1) epoch ON true
 LEFT JOIN LATERAL(
  SELECT evidence.fetched_at FROM public.venue_account_snapshots evidence
  WHERE evidence.pool_id=pool.id AND evidence.epoch_id=epoch.id
  ORDER BY evidence.fetched_at DESC,evidence.id DESC LIMIT 1) snapshot ON true
 LEFT JOIN public.accounting_ingestion_watermarks watermark
  ON watermark.pool_id=pool.id
  AND watermark.source_endpoint=CASE pool.pool_kind
   WHEN 'FUTURES' THEN 'binance_fapi_v1_income'
   ELSE 'binance_sapi_v1_asset_dividend' END
 WHERE pool.asset='USDT'
 ORDER BY pool.pool_key COLLATE "C"
$function$;
ALTER FUNCTION public.read_accounting_manager_health() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_accounting_manager_health()
 FROM PUBLIC,strategy_user,accounting_manager,accounting_coordinator;

CREATE OR REPLACE FUNCTION public.read_capital_reservation_health(p_pool_id uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
WITH pool_epoch AS (
 SELECT p.id pool_id,p.pool_key,p.pool_kind,p.asset,p.eligibility_state,e.id epoch_id,
        e.state epoch_state,e.capital_adjustment_version,e.capital_adjustment_hash,
        e.tie_out_evidence
 FROM public.accounting_pools p
 LEFT JOIN public.accounting_epochs e ON e.pool_id=p.id AND e.state<>'CLOSED'
 WHERE p.id=p_pool_id
 ORDER BY e.created_at DESC LIMIT 1
), latest_reconciliation AS (
 SELECT r.* FROM pool_epoch pe LEFT JOIN LATERAL(
  SELECT x.* FROM public.account_reconciliation_runs x
  WHERE x.pool_id=pe.pool_id AND x.epoch_id=pe.epoch_id
    AND x.operation_kind='RECONCILIATION'
  ORDER BY x.created_at DESC LIMIT 1) r ON true
), house AS (
 SELECT COALESCE(sum(po.amount),0) house_balance
 FROM pool_epoch pe LEFT JOIN public.accounting_postings po
  ON po.pool_id=pe.pool_id AND po.epoch_id=pe.epoch_id
  AND po.account_scope='HOUSE' AND po.account_key='HOUSE/RESERVE'
  AND po.asset=pe.asset
), pool_reservations AS (
 SELECT COALESCE(sum(r.held_quantity+r.committed_quantity) FILTER(
  WHERE r.binance_reflected_at IS NULL OR r.state='EXPIRED_BLOCKED'),0) unreflected
 FROM pool_epoch pe LEFT JOIN public.capital_reservations r
  ON r.pool_id=pe.pool_id AND r.epoch_id=pe.epoch_id
  AND r.state<>'RELEASED' AND r.reservation_asset='USDT'
), trading AS (
 SELECT po.account_key strategy_id,
  COALESCE(sum(po.amount) FILTER(WHERE po.component IN
    ('TRADE_REALIZED_PNL','COMMISSION','FUNDING')),0) trading_contribution
 FROM pool_epoch pe JOIN public.accounting_postings po
  ON po.pool_id=pe.pool_id AND po.epoch_id=pe.epoch_id
 WHERE po.account_scope='STRATEGY' GROUP BY po.account_key
), reservations AS (
 SELECT r.strategy_id,COALESCE(sum(r.held_quantity),0) held,
  COALESCE(sum(r.committed_quantity),0) committed,
  jsonb_agg(jsonb_build_object(
   'reservation_id',r.reservation_id,'state',r.state,
   'held',r.held_quantity::text,'committed',r.committed_quantity::text,
   'block_reason',r.block_reason,
   'orphan_recovery_candidate',(
     r.state IN('EXPIRED_BLOCKED','RELEASE_PENDING')
     AND r.committed_quantity=0
     AND jsonb_array_length(r.consumed_fill_evidence)=0
     AND c.claim_id IS NOT NULL
     AND c.epoch_id IS NOT DISTINCT FROM r.epoch_id
     AND lower(c.pool_key) IS NOT DISTINCT FROM lower(r.pool_key)
     AND c.strategy_id IS NOT DISTINCT FROM r.strategy_id
     AND upper(c.instrument_id) IS NOT DISTINCT FROM upper(r.instrument_id)
     AND c.position_side IS NOT DISTINCT FROM r.position_side
     AND COALESCE((authority.value->>'eligible')::boolean,false)
     AND COALESCE((proof.value->>'fresh')::boolean,false)
     AND COALESCE((proof.value->>'finalization_ready')::boolean,false)
     AND COALESCE((proof.value->>'no_fill_terminal')::boolean,false)
     AND NOT COALESCE((proof.value->>'open_order')::boolean,true)
     AND NOT COALESCE((proof.value->>'filled_order')::boolean,true)))
   ORDER BY r.reservation_id) reservation_health
 FROM pool_epoch pe JOIN public.capital_reservations r
  ON r.pool_id=pe.pool_id AND r.epoch_id=pe.epoch_id AND r.state<>'RELEASED'
 LEFT JOIN public.strategy_instrument_claims c ON c.claim_id=r.claim_id
 CROSS JOIN LATERAL (SELECT public._capital_reservation_reconciliation_proof(
   r.reservation_id) AS value) proof
 CROSS JOIN LATERAL (SELECT public._capital_reservation_recovery_authority(
   r.reservation_id) AS value) authority
 GROUP BY r.strategy_id
), strategies AS (
 SELECT a.strategy_id,a.opening_allocation,a.approved_capital_transfers,
  a.frozen_safety_buffer_pct,
  COALESCE(t.trading_contribution,0) trading_contribution,
  COALESCE(rs.held,0) held,COALESCE(rs.committed,0) committed,
  COALESCE(rs.reservation_health,'[]'::jsonb) reservation_health,
  CASE WHEN pe.epoch_state='ACTIVE' AND pe.eligibility_state='ELIGIBLE'
    AND a.allocation_basis='FIXED_AMOUNT'
    AND a.frozen_safety_buffer_pct BETWEEN 0 AND 100
    AND a.capital_policy_hash~'^[0-9a-f]{64}$'
    AND jsonb_typeof(pe.tie_out_evidence->'capital_risk_policy')='object'
    AND (SELECT array_agg(key ORDER BY key)
         FROM jsonb_object_keys(pe.tie_out_evidence->'capital_risk_policy') key)
        =ARRAY['freshness_max_age_ms','house_reserve_floor',
               'metadata_max_age_ms','pool_safety_buffer']::text[]
    AND pe.tie_out_evidence->'capital_risk_policy'->>'freshness_max_age_ms'='30000'
    AND pe.tie_out_evidence->'capital_risk_policy'->>'metadata_max_age_ms'='900000'
    AND pe.tie_out_evidence->'capital_risk_policy'->>'pool_safety_buffer'='0.000'
    AND lr.status='HEALTHY' AND COALESCE(lr.entry_authorization_enabled,false)
    AND v.id IS NOT NULL
    AND v.freshness_state='FRESH'
    AND lr.source_fresh_at IS NOT NULL
    AND v.fetched_at IS NOT NULL AND v.source_event_time IS NOT NULL
    AND lr.source_fresh_at IS NOT DISTINCT FROM v.fetched_at
    AND v.fetched_at>=clock_timestamp()-interval '30 seconds'
    AND v.source_event_time>=clock_timestamp()-interval '30 seconds'
    AND v.fetched_at<=clock_timestamp()+interval '1 second'
    AND v.source_event_time<=clock_timestamp()+interval '1 second'
    AND pe.tie_out_evidence->'capital_risk_policy'->>'house_reserve_floor'
        ~'^(0|[1-9][0-9]*)(\.[0-9]+)?$'
    AND h.house_balance>=(pe.tie_out_evidence->'capital_risk_policy'->>
                          'house_reserve_floor')::numeric
    AND h.house_balance>=0
    AND (CASE pe.pool_kind WHEN 'FUTURES' THEN v.available_balance
                          ELSE v.spot_free END) IS NOT NULL
   THEN greatest(0,least(
    a.opening_allocation+a.approved_capital_transfers+
      COALESCE(t.trading_contribution,0)+least(COALESCE(v.total_unrealized_profit,0),0)-
      COALESCE(rs.held,0)-COALESCE(rs.committed,0)-
      greatest(a.opening_allocation+a.approved_capital_transfers+
               COALESCE(t.trading_contribution,0),0)*a.frozen_safety_buffer_pct/100,
    (CASE pe.pool_kind WHEN 'FUTURES' THEN v.available_balance ELSE v.spot_free END)-
      (pe.tie_out_evidence->'capital_risk_policy'->>'house_reserve_floor')::numeric-
      pr.unreflected)) END max_deployable,
  CASE WHEN pe.epoch_state IS DISTINCT FROM 'ACTIVE'
       THEN 'accounting epoch is not ACTIVE'
       WHEN pe.eligibility_state IS DISTINCT FROM 'ELIGIBLE'
       THEN 'accounting pool is not ELIGIBLE'
       WHEN a.allocation_basis IS DISTINCT FROM 'FIXED_AMOUNT'
       THEN 'active fixed allocation authority is missing'
       WHEN jsonb_typeof(pe.tie_out_evidence->'capital_risk_policy')
              IS DISTINCT FROM 'object'
         OR (SELECT array_agg(key ORDER BY key)
             FROM jsonb_object_keys(pe.tie_out_evidence->'capital_risk_policy') key)
              IS DISTINCT FROM ARRAY[
                'freshness_max_age_ms','house_reserve_floor',
                'metadata_max_age_ms','pool_safety_buffer']::text[]
         OR pe.tie_out_evidence->'capital_risk_policy'->>'freshness_max_age_ms'
              IS DISTINCT FROM '30000'
         OR pe.tie_out_evidence->'capital_risk_policy'->>'metadata_max_age_ms'
              IS DISTINCT FROM '900000'
         OR pe.tie_out_evidence->'capital_risk_policy'->>'pool_safety_buffer'
              IS DISTINCT FROM '0.000'
       THEN 'capital risk policy evidence is missing or invalid'
       WHEN a.frozen_safety_buffer_pct IS NULL
         OR a.frozen_safety_buffer_pct<0 OR a.frozen_safety_buffer_pct>100
         OR a.capital_policy_hash !~ '^[0-9a-f]{64}$'
       THEN 'frozen strategy capital policy is missing or invalid'
       WHEN lr.status IS DISTINCT FROM 'HEALTHY'
       THEN 'reconciliation is not healthy'
       WHEN NOT COALESCE(lr.entry_authorization_enabled,false)
       THEN 'fresh entry-authorizing reconciliation is missing'
       WHEN v.id IS NULL OR v.freshness_state IS DISTINCT FROM 'FRESH'
       THEN 'authoritative balance snapshot is stale or incomplete'
       WHEN lr.source_fresh_at IS NULL
       THEN 'reconciliation source timestamp is missing'
       WHEN v.fetched_at IS NULL OR v.source_event_time IS NULL
       THEN 'authoritative balance source timestamp is missing'
       WHEN lr.source_fresh_at IS DISTINCT FROM v.fetched_at
       THEN 'reconciliation source timestamp does not match snapshot'
       WHEN v.fetched_at<clock_timestamp()-interval '30 seconds'
       THEN 'authoritative balance snapshot is stale'
       WHEN v.source_event_time<clock_timestamp()-interval '30 seconds'
       THEN 'authoritative balance source event is stale'
       WHEN v.fetched_at>clock_timestamp()+interval '1 second'
       THEN 'authoritative balance snapshot timestamp is in the future'
       WHEN v.source_event_time>clock_timestamp()+interval '1 second'
       THEN 'authoritative balance source event timestamp is in the future'
       WHEN (pe.tie_out_evidence->'capital_risk_policy'->>'house_reserve_floor'
             ~'^(0|[1-9][0-9]*)(\.[0-9]+)?$') IS NOT TRUE
       THEN 'HOUSE reserve floor is missing or invalid'
       WHEN h.house_balance<(pe.tie_out_evidence->'capital_risk_policy'->>
                             'house_reserve_floor')::numeric
         OR h.house_balance<0
       THEN 'HOUSE reserve is below required floor'
       WHEN (CASE pe.pool_kind WHEN 'FUTURES' THEN v.available_balance
                               ELSE v.spot_free END) IS NULL
       THEN 'max deployable is unavailable'
       END block_reason,
  least(COALESCE(v.total_unrealized_profit,0),0) downside_unrealized_pnl
 FROM pool_epoch pe
 JOIN public.strategy_capital_allocations a
  ON a.pool_id=pe.pool_id AND a.epoch_id=pe.epoch_id
  AND a.activation_state='ACTIVE'
 LEFT JOIN trading t ON t.strategy_id=a.strategy_id
 LEFT JOIN reservations rs ON rs.strategy_id=a.strategy_id
 LEFT JOIN latest_reconciliation lr ON true
 LEFT JOIN public.venue_account_snapshots v
  ON v.id=lr.source_snapshot_id AND v.pool_id=pe.pool_id AND v.epoch_id=pe.epoch_id
 CROSS JOIN house h CROSS JOIN pool_reservations pr
)
SELECT jsonb_build_object(
 'pool_id',pe.pool_id,'pool_key',pe.pool_key,'epoch_id',pe.epoch_id,
 'epoch_state',pe.epoch_state,'pool_eligibility',pe.eligibility_state,
 'capital_version',pe.capital_adjustment_version,
 'capital_hash',pe.capital_adjustment_hash,
 'source_fresh_at',lr.source_fresh_at,
 'block_reason',CASE
   WHEN pe.epoch_state IS DISTINCT FROM 'ACTIVE'
    THEN 'accounting epoch is not ACTIVE'
   WHEN pe.eligibility_state IS DISTINCT FROM 'ELIGIBLE'
    THEN 'accounting pool is not ELIGIBLE'
   WHEN NOT EXISTS(
    SELECT 1 FROM public.strategy_capital_allocations active
     WHERE active.pool_id=pe.pool_id AND active.epoch_id=pe.epoch_id
      AND active.activation_state='ACTIVE'
      AND active.allocation_basis='FIXED_AMOUNT')
    THEN 'active fixed allocation authority is missing'
   ELSE COALESCE((SELECT COALESCE(
      s.block_reason,'max deployable is unavailable')
     FROM strategies s
     WHERE s.block_reason IS NOT NULL OR s.max_deployable IS NULL
     ORDER BY s.strategy_id COLLATE "C" LIMIT 1),
     CASE WHEN NOT EXISTS(SELECT 1 FROM strategies)
          THEN 'capital strategy health is unavailable' END) END,
 'strategies',COALESCE((SELECT jsonb_agg(jsonb_build_object(
   'strategy_id',s.strategy_id,
   'opening_allocation',s.opening_allocation::text,
   'net_transfers',s.approved_capital_transfers::text,
   'net_contributed_capital',(s.opening_allocation+s.approved_capital_transfers)::text,
   'trading_contribution',s.trading_contribution::text,
   'realized_wallet',(s.opening_allocation+s.approved_capital_transfers+
                      s.trading_contribution)::text,
   'downside_unrealized_pnl',s.downside_unrealized_pnl::text,
   'held',s.held::text,'committed',s.committed::text,
   'max_deployable',s.max_deployable::text,
   'block_reason',s.block_reason,
   'reservations',s.reservation_health)
   ORDER BY s.strategy_id COLLATE "C") FROM strategies s),'[]'::jsonb))
FROM pool_epoch pe LEFT JOIN latest_reconciliation lr ON true
$function$;
ALTER FUNCTION public.read_capital_reservation_health(uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_capital_reservation_health(uuid) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.read_strategy_reservation_bootstrap(
 p_pool_key text,p_strategy_id text
) RETURNS TABLE(
 claim_id uuid,reservation_id uuid,pool_id uuid,pool_key text,epoch_id uuid,strategy_id text,
 instrument_id text,position_side text,venue_position_id text,request_id text,
 claim_lifecycle_state text,reservation_state text,client_order_id text,
 venue_order_id text,held_quantity numeric,committed_quantity numeric,
 lease_id uuid,lease_fencing_generation bigint,lease_state text,
 lease_expires_at timestamptz
) LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
 SELECT c.claim_id,r.reservation_id,p.id,r.pool_key,r.epoch_id,r.strategy_id,
  r.instrument_id,r.position_side,c.venue_position_id,r.request_id,
  c.lifecycle_state,r.state,r.client_order_id,r.venue_order_id,
  r.held_quantity,r.committed_quantity,r.lease_id,r.lease_fencing_generation,
  lease.state,lease.expires_at
 FROM public.accounting_pools p
 JOIN public.accounting_epochs e ON e.pool_id=p.id AND e.state<>'CLOSED'
 JOIN public.capital_reservations r ON r.pool_id=p.id AND r.epoch_id=e.id
  AND r.strategy_id=trim(p_strategy_id)
 JOIN public.strategy_instrument_claims c ON c.claim_id=r.claim_id
  AND c.epoch_id=e.id AND lower(c.pool_key)=lower(p.pool_key)
  AND c.strategy_id=r.strategy_id
  AND upper(c.instrument_id)=upper(r.instrument_id)
  AND c.position_side=r.position_side
 LEFT JOIN public.symbol_risk_configuration_leases lease
  ON lease.lease_id=r.lease_id
   AND lease.fencing_generation=r.lease_fencing_generation
 WHERE lower(p.pool_key)=lower(trim(p_pool_key))
  AND c.lifecycle_state IN ('PROVISIONAL','ACTIVE','RELEASING','RECOVERY_REQUIRED')
  AND r.state<>'RELEASED'
 ORDER BY r.instrument_id COLLATE "C",r.position_side COLLATE "C",r.reservation_id
$function$;
ALTER FUNCTION public.read_strategy_reservation_bootstrap(text,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_strategy_reservation_bootstrap(text,text) FROM PUBLIC;
""")

    op.execute(r"""
DROP FUNCTION public.read_strategy_capital_snapshot(text,text);
CREATE FUNCTION public.read_strategy_capital_snapshot(p_pool_key text,p_strategy_id text)
RETURNS TABLE(pool_key text,epoch_id uuid,epoch_state text,pool_eligibility text,
 allocation_version bigint,allocation_config_hash text,activation_state text,
 allocation_pct numeric,opening_allocation numeric,approved_capital_transfers numeric,
 frozen_allocated_budget numeric,allocation_basis text,capital_adjustment_version bigint,
 capital_adjustment_hash text,realized_wallet numeric,held_quantity numeric,
 committed_quantity numeric,physical_headroom numeric,max_deployable numeric,
 source_fresh_at timestamptz,block_reason text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp
AS $function$
WITH selected AS (
 SELECT p.*,e.id epoch_id,e.state epoch_state,e.capital_adjustment_version,
  e.capital_adjustment_hash,e.tie_out_evidence FROM public.accounting_pools p
 JOIN public.accounting_epochs e ON e.pool_id=p.id AND e.state<>'CLOSED'
 WHERE lower(p.pool_key)=lower(trim(p_pool_key))
), trading AS (
 SELECT COALESCE(sum(po.amount) FILTER(WHERE po.component IN
   ('TRADE_REALIZED_PNL','COMMISSION','FUNDING') AND je.event_type IN
   ('TRADE_REALIZED_PNL','COMMISSION','FUNDING','CORRECTION')),0) amount
 FROM selected s LEFT JOIN public.accounting_postings po ON po.pool_id=s.id
  AND po.epoch_id=s.epoch_id AND po.account_scope='STRATEGY'
  AND po.account_key=trim(p_strategy_id)
 LEFT JOIN public.accounting_journal_events je ON je.id=po.journal_event_id
), reserved AS (
 SELECT COALESCE(sum(r.held_quantity),0) held,
        COALESCE(sum(r.committed_quantity),0) committed
 FROM selected s LEFT JOIN public.capital_reservations r ON r.pool_id=s.id
  AND r.epoch_id=s.epoch_id AND r.strategy_id=trim(p_strategy_id)
  AND r.state<>'RELEASED' AND r.reservation_asset='USDT'
), pool_reserved AS (
 SELECT COALESCE(sum(r.held_quantity+r.committed_quantity) FILTER(
          WHERE r.binance_reflected_at IS NULL OR r.state='EXPIRED_BLOCKED'),0)
          pool_unreflected
 FROM selected s LEFT JOIN public.capital_reservations r ON r.pool_id=s.id
  AND r.epoch_id=s.epoch_id AND r.state<>'RELEASED' AND r.reservation_asset='USDT'
), house AS (
 SELECT COALESCE(sum(po.amount),0) house_balance
 FROM selected s LEFT JOIN public.accounting_postings po ON po.pool_id=s.id
  AND po.epoch_id=s.epoch_id AND po.account_scope='HOUSE'
  AND po.account_key='HOUSE/RESERVE' AND po.asset=s.asset
), recon AS (
 SELECT rr.* FROM selected s LEFT JOIN LATERAL(
  SELECT * FROM public.account_reconciliation_runs x WHERE x.pool_id=s.id
   AND x.epoch_id=s.epoch_id AND x.operation_kind='RECONCILIATION'
   ORDER BY x.created_at DESC LIMIT 1) rr ON true
), evidence AS (
 SELECT s.*,r.status,r.entry_authorization_enabled,r.source_fresh_at,
  v.id snapshot_id,v.freshness_state,v.fetched_at,v.source_event_time,
  CASE s.pool_kind WHEN 'FUTURES' THEN v.available_balance
                   WHEN 'SPOT' THEN v.spot_free END physical_available,
  least(COALESCE(v.total_unrealized_profit,0),0) pool_downside,
  s.tie_out_evidence->'capital_risk_policy' policy
 FROM selected s CROSS JOIN recon r
 LEFT JOIN public.venue_account_snapshots v ON v.id=r.source_snapshot_id
  AND v.pool_id=s.id AND v.epoch_id=s.epoch_id
), authority AS (
 SELECT s.*,a.allocation_version,a.allocation_config_hash,a.activation_state,
  a.allocation_pct,a.opening_allocation,a.approved_capital_transfers,
  a.frozen_allocated_budget,a.allocation_basis,a.frozen_safety_buffer_pct,
  a.capital_policy_hash,
  CASE WHEN jsonb_typeof(s.policy)='object'
    AND (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(s.policy) key)
      =ARRAY['freshness_max_age_ms','house_reserve_floor',
             'metadata_max_age_ms','pool_safety_buffer']::text[]
    AND s.policy->>'freshness_max_age_ms'='30000'
    AND s.policy->>'metadata_max_age_ms'='900000'
    AND s.policy->>'house_reserve_floor'~'^(0|[1-9][0-9]*)(\.[0-9]+)?$'
    AND s.policy->>'pool_safety_buffer'='0.000'
   THEN (s.policy->>'house_reserve_floor')::numeric END house_reserve_floor,
  CASE WHEN jsonb_typeof(s.policy)='object'
    AND (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(s.policy) key)
      =ARRAY['freshness_max_age_ms','house_reserve_floor',
             'metadata_max_age_ms','pool_safety_buffer']::text[]
    AND s.policy->>'freshness_max_age_ms'='30000'
    AND s.policy->>'metadata_max_age_ms'='900000'
    AND s.policy->>'house_reserve_floor'~'^(0|[1-9][0-9]*)(\.[0-9]+)?$'
    AND s.policy->>'pool_safety_buffer'='0.000'
    AND a.frozen_safety_buffer_pct BETWEEN 0 AND 100
    AND a.capital_policy_hash~'^[0-9a-f]{64}$'
   THEN true ELSE false END policy_valid
 FROM evidence s JOIN public.strategy_capital_allocations a ON a.pool_id=s.id
  AND a.epoch_id=s.epoch_id AND a.strategy_id=trim(p_strategy_id)
)
SELECT s.pool_key,s.epoch_id,s.epoch_state,s.eligibility_state,s.allocation_version,
 s.allocation_config_hash,s.activation_state,s.allocation_pct,s.opening_allocation,
 s.approved_capital_transfers,s.frozen_allocated_budget,s.allocation_basis,
 s.capital_adjustment_version,s.capital_adjustment_hash,
 s.opening_allocation+s.approved_capital_transfers+t.amount,x.held,x.committed,
 CASE WHEN s.policy_valid
      AND s.status='HEALTHY' AND COALESCE(s.entry_authorization_enabled,false)
      AND s.freshness_state='FRESH' AND s.source_fresh_at=s.fetched_at
      AND s.fetched_at>=clock_timestamp()-interval '30 seconds'
      AND s.source_event_time>=clock_timestamp()-interval '30 seconds'
      AND s.fetched_at<=clock_timestamp()+interval '1 second'
      AND s.source_event_time<=clock_timestamp()+interval '1 second'
      AND h.house_balance>=s.house_reserve_floor AND h.house_balance>=0
   THEN s.physical_available-s.house_reserve_floor-p.pool_unreflected ELSE NULL END,
 CASE WHEN s.policy_valid
      AND s.status='HEALTHY' AND COALESCE(s.entry_authorization_enabled,false)
      AND s.freshness_state='FRESH' AND s.source_fresh_at=s.fetched_at
      AND s.fetched_at>=clock_timestamp()-interval '30 seconds'
      AND s.source_event_time>=clock_timestamp()-interval '30 seconds'
      AND s.fetched_at<=clock_timestamp()+interval '1 second'
      AND s.source_event_time<=clock_timestamp()+interval '1 second'
      AND h.house_balance>=s.house_reserve_floor AND h.house_balance>=0
   THEN greatest(0,least(
          s.opening_allocation+s.approved_capital_transfers+t.amount+
           s.pool_downside-x.held-x.committed-
           greatest(s.opening_allocation+s.approved_capital_transfers+t.amount,0)*
             s.frozen_safety_buffer_pct/100,
          s.physical_available-s.house_reserve_floor-p.pool_unreflected)) ELSE NULL END,
 s.source_fresh_at,
 CASE WHEN s.epoch_state<>'ACTIVE' THEN 'accounting epoch is not ACTIVE'
      WHEN s.eligibility_state<>'ELIGIBLE' THEN 'accounting pool is not ELIGIBLE'
      WHEN s.allocation_basis<>'FIXED_AMOUNT' THEN 'fixed allocation authority is missing'
      WHEN NOT s.policy_valid
       THEN 'capital risk policy evidence is missing or invalid'
      WHEN s.status IS DISTINCT FROM 'HEALTHY' OR NOT COALESCE(s.entry_authorization_enabled,false)
       THEN 'fresh entry-authorizing reconciliation is missing'
      WHEN s.snapshot_id IS NULL OR s.freshness_state IS DISTINCT FROM 'FRESH'
        OR s.source_fresh_at IS DISTINCT FROM s.fetched_at
        OR s.fetched_at<clock_timestamp()-interval '30 seconds'
        OR s.source_event_time<clock_timestamp()-interval '30 seconds'
        OR s.fetched_at>clock_timestamp()+interval '1 second'
        OR s.source_event_time>clock_timestamp()+interval '1 second'
       THEN 'authoritative balance snapshot is stale or incomplete'
      WHEN h.house_balance<s.house_reserve_floor OR h.house_balance<0
       THEN 'HOUSE reserve is below its frozen minimum'
      ELSE NULL END
FROM authority s CROSS JOIN trading t CROSS JOIN reserved x
CROSS JOIN pool_reserved p CROSS JOIN house h
WHERE s.activation_state IN('ACTIVE','SHADOW')
ORDER BY s.allocation_version DESC LIMIT 1
$function$;
ALTER FUNCTION public.read_strategy_capital_snapshot(text,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_strategy_capital_snapshot(text,text) FROM PUBLIC;

ALTER TABLE public.capital_reservations OWNER TO accounting_owner;
ALTER TABLE public.symbol_risk_configuration_leases OWNER TO accounting_owner;
ALTER TABLE public.strategy_entry_authority_evidence OWNER TO accounting_owner;
GRANT SELECT,INSERT,UPDATE ON TABLE public.strategy_instrument_claims TO accounting_owner;
REVOKE ALL ON TABLE public.capital_reservations FROM PUBLIC,strategy_user,accounting_manager,
 accounting_coordinator,accounting_ingest,accounting_reader;
REVOKE ALL ON TABLE public.symbol_risk_configuration_leases FROM PUBLIC,strategy_user,
 accounting_manager,accounting_coordinator,accounting_ingest,accounting_reader;
REVOKE ALL ON TABLE public.strategy_entry_authority_evidence FROM PUBLIC,strategy_user,
 accounting_manager,accounting_coordinator,accounting_ingest,accounting_reader;
GRANT SELECT ON TABLE public.capital_reservations,public.symbol_risk_configuration_leases,
 public.strategy_entry_authority_evidence
 TO accounting_reader;
REVOKE EXECUTE ON FUNCTION public.release_strategy_reservation(uuid,timestamptz,text),
 public.finalize_strategy_instrument_claim_release(uuid,timestamptz,text),
 public.recover_strategy_instrument_claim(uuid,text,timestamptz,text)
 FROM strategy_user;
GRANT EXECUTE ON FUNCTION public.evaluate_strategy_capital_reservation(
 text,text,text,text,text,text,text)
 TO strategy_user;
GRANT EXECUTE ON FUNCTION public.reserve_strategy_capital(text,text,text,text,text,text,text,timestamptz)
 TO strategy_user;
GRANT EXECUTE ON FUNCTION public.mark_strategy_reservation_submitting(uuid,text),
 public.activate_strategy_instrument_claim(uuid,text),
 public.mark_strategy_reservation_submitted(uuid,text,text),
 public.consume_strategy_reservation(uuid,text,text,numeric,timestamptz),
 public.amend_strategy_reservation(uuid,numeric,numeric,timestamptz),
 public.expire_strategy_reservations(text),
 public.begin_strategy_instrument_claim_release(uuid),
 public.authorize_symbol_risk_configuration(uuid,text,text,text,text,timestamptz)
 TO strategy_user;
GRANT EXECUTE ON FUNCTION public.release_proven_unsubmitted_strategy_reservation(uuid)
 TO strategy_user;
GRANT EXECUTE ON FUNCTION public.record_strategy_reservation_lifecycle_event(uuid,jsonb)
 TO strategy_user;
GRANT EXECUTE ON FUNCTION public.validate_symbol_risk_configuration_mutation(
 uuid,bigint,text,text,text,jsonb,bigint) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.complete_symbol_risk_configuration(
 uuid,bigint,text,text,text,numeric,text,timestamptz) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.reflect_strategy_reservation_from_reconciliation(uuid)
 TO accounting_ingest,accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.finalize_strategy_reservation_terminal(uuid)
 TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.release_spot_buy_commitments_from_reduction(uuid,uuid,bigint)
 TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.read_capital_reservation_reconciliation_candidates(uuid,uuid)
 TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.expire_symbol_risk_configuration_leases(text)
 TO accounting_coordinator;
REVOKE EXECUTE ON FUNCTION public.expire_symbol_risk_configuration_leases(text)
 FROM strategy_user,accounting_manager,accounting_ingest;
GRANT EXECUTE ON FUNCTION public.release_symbol_risk_configuration(uuid,bigint,timestamptz)
 TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.read_symbol_risk_configuration_release_candidates(
 uuid,uuid,timestamptz) TO accounting_coordinator;
REVOKE EXECUTE ON FUNCTION public.reflect_strategy_reservation_from_reconciliation(uuid),
 public.finalize_strategy_reservation_terminal(uuid),
 public.read_capital_reservation_reconciliation_candidates(uuid,uuid)
 FROM strategy_user,accounting_manager;
REVOKE EXECUTE ON FUNCTION
 public.release_spot_buy_commitments_from_reduction(uuid,uuid,bigint)
 FROM strategy_user,accounting_manager;
REVOKE EXECUTE ON FUNCTION public.release_symbol_risk_configuration(uuid,bigint,timestamptz)
 FROM strategy_user,accounting_manager;
REVOKE EXECUTE ON FUNCTION public.read_symbol_risk_configuration_release_candidates(
 uuid,uuid,timestamptz) FROM strategy_user,accounting_manager,accounting_ingest;
GRANT EXECUTE ON FUNCTION public.read_strategy_capital_snapshot(text,text) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.read_strategy_reservation_bootstrap(text,text) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.create_capital_adjustment_preview(uuid,text,text,jsonb,text,timestamptz),
 public.execute_capital_adjustment(uuid,uuid,text,text,text,jsonb),
 public.fail_capital_adjustment_preview(uuid,uuid,text,text,text),
 public.read_capital_adjustment_preview(uuid),
 public.recover_symbol_risk_configuration(uuid,bigint,timestamptz,text)
 TO accounting_manager;
GRANT EXECUTE ON FUNCTION public.recover_orphaned_capital_reservation(uuid,uuid,text,text)
 TO accounting_manager;
GRANT EXECUTE ON FUNCTION public.read_capital_reservation_health(uuid)
 TO accounting_manager;
DO $do$
BEGIN
 IF EXISTS(SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='relay_rw') THEN
  EXECUTE 'GRANT EXECUTE ON FUNCTION public.read_capital_reservation_health(uuid) TO relay_rw';
  EXECUTE 'GRANT EXECUTE ON FUNCTION public.read_accounting_manager_health() TO relay_rw';
 END IF;
END
$do$;
""")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(r"""
DO $guard$
BEGIN
 IF EXISTS(SELECT 1 FROM public.strategy_capital_allocations
            WHERE allocation_basis='FIXED_AMOUNT' LIMIT 1)
 OR EXISTS(SELECT 1 FROM public.accounting_epochs
            WHERE capital_adjustment_version<>0 OR capital_adjustment_hash IS NOT NULL LIMIT 1)
 OR EXISTS(SELECT 1 FROM public.account_reconciliation_runs
            WHERE capital_adjustment_control IS NOT NULL LIMIT 1)
 OR EXISTS(SELECT 1 FROM public.capital_reservations LIMIT 1)
 OR EXISTS(SELECT 1 FROM public.symbol_risk_configuration_leases LIMIT 1)
 OR EXISTS(SELECT 1 FROM public.strategy_entry_authority_evidence LIMIT 1)
 OR EXISTS(SELECT 1 FROM public.strategy_instrument_claims
            WHERE reservation_id IS NOT NULL LIMIT 1) THEN
  RAISE EXCEPTION 'refusing downgrade 016: fixed capital, control, reservation, lease, or claim-link state exists; preserve schema and use forward rollback'
   USING ERRCODE='55000';
 END IF;
END
$guard$;
DROP FUNCTION public.append_accounting_journal_event(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb);
ALTER FUNCTION public.append_accounting_journal_event_016_inner(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb)
 RENAME TO append_accounting_journal_event;
GRANT EXECUTE ON FUNCTION public.append_accounting_journal_event(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb) TO accounting_ingest;
DROP FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb);
ALTER FUNCTION public.append_strategy_attribution_event_016_inner(uuid,uuid,text,jsonb)
 RENAME TO append_strategy_attribution_event;
GRANT EXECUTE ON FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb)
 TO accounting_ingest;
DROP FUNCTION public.append_attributed_event_compensation_pair(
 uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb);
ALTER FUNCTION public.append_attributed_event_compensation_pair_016_inner(
 uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb)
 RENAME TO append_attributed_event_compensation_pair;
GRANT EXECUTE ON FUNCTION public.append_attributed_event_compensation_pair(
 uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb) TO accounting_ingest;
DROP FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text,uuid,bigint,text,bigint,text,numeric);
DROP FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text);
ALTER FUNCTION public.record_strategy_entry_intent_016_inner(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text) RENAME TO record_strategy_entry_intent;
GRANT EXECUTE ON FUNCTION public.record_strategy_entry_intent(
 text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
 text,numeric,text,timestamptz,text,text) TO strategy_user;
DROP TRIGGER trg_protect_strategy_entry_authority_evidence
 ON public.strategy_entry_authority_evidence;
DROP FUNCTION public.protect_strategy_entry_authority_evidence();
DROP FUNCTION public.read_strategy_capital_snapshot(text,text);
DROP FUNCTION public.read_strategy_reservation_bootstrap(text,text);
DROP FUNCTION public.read_capital_reservation_health(uuid);
CREATE OR REPLACE FUNCTION public.read_accounting_manager_health()
RETURNS TABLE(
 pool_id text,epoch_id text,eligibility_state text,epoch_state text,
 snapshot_fetched_at timestamptz,income_covered_through timestamptz
) LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
 SELECT pool.id::text,epoch.id::text,pool.eligibility_state,
        epoch.state AS epoch_state,snapshot.fetched_at,
        watermark.cursor_event_time
 FROM public.accounting_pools pool
 LEFT JOIN LATERAL(
  SELECT candidate.id,candidate.state FROM public.accounting_epochs candidate
  WHERE candidate.pool_id=pool.id AND candidate.state<>'CLOSED'
  ORDER BY candidate.created_at DESC LIMIT 1) epoch ON true
 LEFT JOIN LATERAL(
  SELECT evidence.fetched_at FROM public.venue_account_snapshots evidence
  WHERE evidence.pool_id=pool.id AND evidence.epoch_id=epoch.id
  ORDER BY evidence.fetched_at DESC,evidence.id DESC LIMIT 1) snapshot ON true
 LEFT JOIN public.accounting_ingestion_watermarks watermark
  ON watermark.pool_id=pool.id
  AND watermark.source_endpoint='binance_fapi_v1_income'
 WHERE pool.pool_kind='FUTURES' AND pool.asset='USDT'
 ORDER BY pool.updated_at DESC LIMIT 1
$function$;
ALTER FUNCTION public.read_accounting_manager_health() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_accounting_manager_health()
 FROM PUBLIC,strategy_user,accounting_manager,accounting_coordinator;
DROP FUNCTION public.read_capital_reservation_reconciliation_candidates(uuid,uuid);
DROP FUNCTION public.finalize_strategy_reservation_terminal(uuid);
DROP FUNCTION public.reflect_strategy_reservation_from_reconciliation(uuid);
DROP FUNCTION public._capital_reservation_reconciliation_proof(uuid);
DROP FUNCTION public.recover_orphaned_capital_reservation(uuid,uuid,text,text);
DROP FUNCTION public._capital_reservation_recovery_authority(uuid);
DROP FUNCTION public.recover_symbol_risk_configuration(uuid,bigint,timestamptz,text);
DROP FUNCTION public.read_symbol_risk_configuration_release_candidates(
 uuid,uuid,timestamptz);
DROP FUNCTION public.release_symbol_risk_configuration(uuid,bigint,timestamptz);
DROP FUNCTION public._symbol_risk_configuration_release_proof(uuid,timestamptz);
DROP FUNCTION public.validate_symbol_risk_configuration_mutation(
 uuid,bigint,text,text,text,jsonb,bigint);
DROP FUNCTION public.complete_symbol_risk_configuration(
 uuid,bigint,text,text,text,numeric,text,timestamptz);
DROP FUNCTION public.authorize_symbol_risk_configuration(uuid,text,text,text,text,timestamptz);
DROP FUNCTION public.recover_strategy_instrument_claim(uuid,text,timestamptz,text);
DROP FUNCTION public.release_spot_buy_commitments_from_reduction(uuid,uuid,bigint);
DROP FUNCTION public.finalize_strategy_instrument_claim_release(uuid,timestamptz,text);
DROP FUNCTION public.begin_strategy_instrument_claim_release(uuid);
DROP FUNCTION public.release_proven_unsubmitted_strategy_reservation(uuid);
DROP FUNCTION public.record_strategy_reservation_lifecycle_event(uuid,jsonb);
DROP TRIGGER trg_reject_direct_strategy_reservation_lifecycle_event ON public.order_events;
DROP FUNCTION public.reject_direct_strategy_reservation_lifecycle_event();
DROP FUNCTION public._strategy_claim_release_projection(uuid,uuid);
DROP FUNCTION public.expire_strategy_reservations(text);
DROP FUNCTION public.release_strategy_reservation(uuid,timestamptz,text);
DROP FUNCTION public.amend_strategy_reservation(uuid,numeric,numeric,timestamptz);
DROP FUNCTION public.consume_strategy_reservation(uuid,text,text,numeric,timestamptz);
DROP FUNCTION public.mark_strategy_reservation_submitted(uuid,text,text);
DROP FUNCTION public.mark_strategy_reservation_submitting(uuid,text);
DROP FUNCTION public.activate_strategy_instrument_claim(uuid,text);
DROP FUNCTION public.transition_symbol_risk_configuration_lease(uuid,bigint,text,text,text);
DROP FUNCTION public.expire_symbol_risk_configuration_leases(text);
DROP FUNCTION public.acquire_symbol_risk_configuration_lease(uuid,text,text,text,text,timestamptz);
DROP FUNCTION public.transition_strategy_capital_reservation(uuid,text,text,numeric,numeric,text,text,text);
DROP FUNCTION public.reserve_strategy_capital(text,text,text,text,text,text,text,timestamptz);
DROP FUNCTION public.evaluate_strategy_capital_reservation(
 text,text,text,text,text,text,text);
DROP FUNCTION public._strategy_reservation_decision(
 text,text,text,text,text,text,text);
DROP FUNCTION public._strategy_reservation_eligibility(text,text,numeric);
DROP FUNCTION public.read_capital_adjustment_preview(uuid);
DROP FUNCTION public.fail_capital_adjustment_preview(uuid,uuid,text,text,text);
DROP FUNCTION public.execute_capital_adjustment(uuid,uuid,text,text,text,jsonb);
DROP FUNCTION public.create_capital_adjustment_preview(uuid,text,text,jsonb,text,timestamptz);
DROP FUNCTION public.activate_fixed_accounting_reset(
 uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
 numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
);
DROP FUNCTION public.create_fixed_accounting_reset_preview(uuid,text,text,text,text,timestamptz,jsonb);
GRANT EXECUTE ON FUNCTION public.activate_accounting_reset(
 uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
 numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) TO accounting_reset_intent;
DROP FUNCTION public.canonical_capital_target_vector(bigint,text,jsonb);
DROP TRIGGER trg_validate_claim_reservation_domain ON public.strategy_instrument_claims;
DROP FUNCTION public.validate_claim_reservation_domain();
REVOKE INSERT,UPDATE ON TABLE public.strategy_instrument_claims FROM accounting_owner;
DROP TRIGGER trg_lock_accounting_journal_pool_epoch ON public.accounting_journal_events;
DROP TRIGGER trg_lock_venue_account_event_pool_epoch ON public.venue_account_events;
DROP TRIGGER trg_lock_reconciliation_pool_epoch ON public.account_reconciliation_runs;
DROP TRIGGER trg_validate_capital_reservation_claim_association
 ON public.capital_reservations;
DROP TRIGGER trg_protect_capital_reservation_claim_association
 ON public.capital_reservations;
DROP FUNCTION public.validate_capital_reservation_claim_association();
DROP FUNCTION public.protect_capital_reservation_claim_association();
DROP FUNCTION public.lock_accounting_economic_insert();
DROP FUNCTION public.lock_accounting_pool_epoch(uuid,uuid);
""")
    # Restore the exact pre-016 trigger contracts before removing the columns
    # that the revision-016 replacements reference.
    op.execute(r"""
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

CREATE OR REPLACE FUNCTION public.validate_strategy_capital_allocation()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    active_total numeric(38,18); activation_posting_count bigint;
    strategy_posting_count bigint; reserve_posting_count bigint;
    rounding_posting_count bigint; authoritative_pool_key text;
    pool_eligibility text; epoch_state text; epoch_config_hash text;
    epoch_baseline numeric(38,18); unrounded_opening numeric(38,18);
    expected_opening numeric(38,18); opening_residual numeric(38,18);
    authoritative_opening numeric(38,18); authoritative_transfers numeric(38,18);
BEGIN
    IF TG_OP = 'UPDATE' AND (
        NEW.pool_id IS DISTINCT FROM OLD.pool_id OR NEW.epoch_id IS DISTINCT FROM OLD.epoch_id OR
        NEW.pool_key IS DISTINCT FROM OLD.pool_key OR NEW.strategy_id IS DISTINCT FROM OLD.strategy_id OR
        NEW.allocation_pct IS DISTINCT FROM OLD.allocation_pct OR
        NEW.allocation_version IS DISTINCT FROM OLD.allocation_version OR
        NEW.allocation_config_hash IS DISTINCT FROM OLD.allocation_config_hash OR
        NEW.activation_journal_event_id IS DISTINCT FROM OLD.activation_journal_event_id OR
        NEW.opening_allocation IS DISTINCT FROM OLD.opening_allocation OR
        NEW.approved_capital_transfers IS DISTINCT FROM OLD.approved_capital_transfers OR
        NEW.actor IS DISTINCT FROM OLD.actor OR NEW.audit_identity IS DISTINCT FROM OLD.audit_identity OR
        NEW.created_at IS DISTINCT FROM OLD.created_at) THEN
        RAISE EXCEPTION 'strategy capital allocation evidence is immutable' USING ERRCODE='55000';
    END IF;
    IF TG_OP='DELETE' THEN
        RAISE EXCEPTION 'strategy capital allocation evidence is immutable' USING ERRCODE='55000';
    END IF;
    IF NEW.activation_state='ACTIVE' THEN
        PERFORM pg_catalog.pg_advisory_xact_lock(
          pg_catalog.hashtextextended(NEW.pool_id::text||E'\x1f'||NEW.epoch_id::text,0));
        SELECT COALESCE(sum(allocation_pct),0) INTO active_total
          FROM public.strategy_capital_allocations
         WHERE pool_id=NEW.pool_id AND epoch_id=NEW.epoch_id
           AND activation_state='ACTIVE' AND allocation_id<>NEW.allocation_id;
        IF NEW.allocation_pct IS NULL OR active_total+NEW.allocation_pct>100 THEN
          RAISE EXCEPTION 'active strategy allocation total exceeds 100 percent or is missing'
            USING ERRCODE='23514';
        END IF;
        SELECT pool.pool_key,pool.eligibility_state,epoch.state,
               epoch.allocation_config_hash,epoch.baseline_wallet
          INTO authoritative_pool_key,pool_eligibility,epoch_state,
               epoch_config_hash,epoch_baseline
          FROM public.accounting_epochs epoch JOIN public.accounting_pools pool
            ON pool.id=epoch.pool_id
         WHERE epoch.id=NEW.epoch_id AND epoch.pool_id=NEW.pool_id;
        IF authoritative_pool_key IS DISTINCT FROM NEW.pool_key THEN
          RAISE EXCEPTION 'active strategy allocation pool key differs from accounting pool'
            USING ERRCODE='23514'; END IF;
        IF epoch_state IS DISTINCT FROM 'ACTIVE' THEN
          RAISE EXCEPTION 'active strategy allocation requires ACTIVE epoch state'
            USING ERRCODE='23514'; END IF;
        IF pool_eligibility IS DISTINCT FROM 'ELIGIBLE' AND COALESCE(
          current_setting('nt.accounting_reset_allocation_activation',true),'off')<>'on' THEN
          RAISE EXCEPTION 'active strategy allocation requires ELIGIBLE pool eligibility'
            USING ERRCODE='23514'; END IF;
        IF epoch_config_hash IS NULL OR NEW.allocation_config_hash IS DISTINCT FROM epoch_config_hash THEN
          RAISE EXCEPTION 'active strategy allocation config hash differs from epoch authority'
            USING ERRCODE='23514'; END IF;
        IF epoch_baseline IS NULL THEN
          RAISE EXCEPTION 'active strategy allocation requires an authoritative epoch baseline'
            USING ERRCODE='23514'; END IF;
        unrounded_opening:=epoch_baseline*NEW.allocation_pct/100;
        expected_opening:=trunc(unrounded_opening,3);
        opening_residual:=unrounded_opening-expected_opening;
        IF NEW.opening_allocation IS DISTINCT FROM expected_opening THEN
          RAISE EXCEPTION 'active strategy allocation opening differs from epoch baseline percentage'
            USING ERRCODE='23514'; END IF;
        SELECT count(posting.id),count(posting.id) FILTER(WHERE
          posting.account_scope='STRATEGY' AND posting.account_key=NEW.strategy_id
          AND posting.component='OPENING_ALLOCATION' AND posting.amount=NEW.opening_allocation),
          count(posting.id) FILTER(WHERE posting.account_scope='HOUSE'
          AND posting.account_key='HOUSE/RESERVE' AND posting.component='OPENING_ALLOCATION'
          AND posting.amount=-unrounded_opening),count(posting.id) FILTER(WHERE
          posting.account_scope='HOUSE' AND posting.account_key='HOUSE/ROUNDING'
          AND posting.component='ROUNDING' AND posting.amount=opening_residual)
          INTO activation_posting_count,strategy_posting_count,reserve_posting_count,
               rounding_posting_count
          FROM public.accounting_journal_events event JOIN public.accounting_postings posting
            ON posting.journal_event_id=event.id
         WHERE event.id=NEW.activation_journal_event_id AND event.pool_id=NEW.pool_id
           AND event.epoch_id=NEW.epoch_id AND event.event_type='OPENING_ALLOCATION'
           AND event.amount=0;
        IF activation_posting_count<>(CASE WHEN opening_residual=0 THEN 2 ELSE 3 END)
           OR strategy_posting_count<>1 OR reserve_posting_count<>1
           OR rounding_posting_count<>(CASE WHEN opening_residual=0 THEN 0 ELSE 1 END) THEN
          RAISE EXCEPTION 'active strategy allocation requires canonical journal evidence'
            USING ERRCODE='23514'; END IF;
        SELECT COALESCE(sum(posting.amount) FILTER(WHERE posting.component='OPENING_ALLOCATION'),0),
               COALESCE(sum(posting.amount) FILTER(WHERE posting.component='CAPITAL_TRANSFER'),0)
          INTO authoritative_opening,authoritative_transfers
          FROM public.accounting_postings posting
         WHERE posting.pool_id=NEW.pool_id AND posting.epoch_id=NEW.epoch_id
           AND posting.account_scope='STRATEGY' AND posting.account_key=NEW.strategy_id
           AND posting.component IN('OPENING_ALLOCATION','CAPITAL_TRANSFER');
        IF authoritative_opening IS DISTINCT FROM NEW.opening_allocation
           OR authoritative_transfers IS DISTINCT FROM NEW.approved_capital_transfers THEN
          RAISE EXCEPTION 'active strategy allocation frozen budget differs from journal evidence'
            USING ERRCODE='23514'; END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_strategy_capital_allocation() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_strategy_capital_allocation() FROM PUBLIC;
""")
    op.drop_constraint(
        "fk_strategy_instrument_claims_reservation", "strategy_instrument_claims",
        schema="public", type_="foreignkey",
    )
    op.drop_table("capital_reservations", schema="public")
    op.drop_table("symbol_risk_configuration_leases", schema="public")
    op.drop_table("strategy_entry_authority_evidence", schema="public")
    op.drop_constraint("ck_account_reconciliation_operation_shape", "account_reconciliation_runs", schema="public", type_="check")
    op.drop_constraint("ck_account_reconciliation_preview_expiry", "account_reconciliation_runs", schema="public", type_="check")
    op.drop_constraint("ck_account_reconciliation_operation", "account_reconciliation_runs", schema="public", type_="check")
    op.create_check_constraint(
        "ck_account_reconciliation_operation", "account_reconciliation_runs",
        "operation_kind IN ('RECONCILIATION','RESET_PREVIEW')", schema="public",
    )
    op.create_check_constraint(
        "ck_account_reconciliation_preview_expiry", "account_reconciliation_runs",
        "operation_kind <> 'RESET_PREVIEW' OR (pg_catalog.isfinite(expires_at) "
        "AND expires_at > created_at AND expires_at <= created_at + interval '15 minutes')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_account_reconciliation_operation_shape", "account_reconciliation_runs",
        "(operation_kind='RESET_PREVIEW' AND epoch_id IS NULL "
        "AND source_snapshot_id IS NULL AND expected_amount IS NULL "
        "AND observed_amount IS NULL AND difference IS NULL "
        "AND source_fresh_at IS NULL AND evidence_watermark IS NULL "
        "AND entry_authorization_enabled=FALSE "
        "AND lifecycle_state IN ('PREVIEWED','EXECUTING','FAILED','SUCCEEDED') "
        "AND preview_payload_hash IS NOT NULL AND length(trim(preview_payload_hash))>0 "
        "AND preview_source_hash IS NOT NULL AND length(trim(preview_source_hash))>0 "
        "AND operator_identity IS NOT NULL AND length(trim(operator_identity))>0 "
        "AND preview_token_hash IS NOT NULL AND length(trim(preview_token_hash))>0 "
        "AND expires_at IS NOT NULL "
        "AND ((lifecycle_state='PREVIEWED' AND consumed_at IS NULL) OR "
        "(lifecycle_state IN ('EXECUTING','FAILED','SUCCEEDED') AND consumed_at IS NOT NULL))) OR "
        "(operation_kind='RECONCILIATION' AND epoch_id IS NOT NULL "
        "AND source_snapshot_id IS NOT NULL AND expected_amount IS NOT NULL "
        "AND observed_amount IS NOT NULL AND difference=observed_amount-expected_amount "
        "AND source_fresh_at IS NOT NULL AND evidence_watermark IS NOT NULL "
        "AND lifecycle_state IS NULL AND preview_payload_hash IS NULL "
        "AND preview_source_hash IS NULL AND operator_identity IS NULL "
        "AND preview_token_hash IS NULL AND expires_at IS NULL AND consumed_at IS NULL)",
        schema="public",
    )
    op.execute(r"""
DO $projection_015_restore$
DECLARE definition text; restored text;
BEGIN
 definition:=pg_get_functiondef(
   'public.strategy_capital_pnl_summary(text,date,text,boolean)'::regprocedure);
 restored:=replace(definition,
   'allocation.approved_capital_transfers,'||chr(10)||
   '           allocation.frozen_allocated_budget,'||chr(10)||
   '           allocation.allocation_basis',
   'allocation.approved_capital_transfers,'||chr(10)||
   '           allocation.frozen_allocated_budget');
 restored:=replace(restored,
   'OR (allocation.allocation_pct IS NULL AND allocation.allocation_basis<>''FIXED_AMOUNT'')',
   'OR allocation.allocation_pct IS NULL');
 IF restored=definition OR position('allocation.allocation_basis' IN restored)>0 THEN
  RAISE EXCEPTION 'revision-015 projection restoration failed';
 END IF;
 EXECUTE restored;
END
$projection_015_restore$;
""")
    op.drop_column("account_reconciliation_runs", "capital_adjustment_control", schema="public")
    op.drop_constraint("ck_accounting_epoch_capital_adjustment", "accounting_epochs", schema="public", type_="check")
    op.drop_column("accounting_epochs", "capital_adjustment_hash", schema="public")
    op.drop_column("accounting_epochs", "capital_adjustment_version", schema="public")
    op.drop_constraint("ck_strategy_allocation_active_evidence", "strategy_capital_allocations", schema="public", type_="check")
    op.drop_constraint("ck_strategy_allocation_frozen", "strategy_capital_allocations", schema="public", type_="check")
    op.drop_constraint("ck_strategy_allocation_capital_policy", "strategy_capital_allocations", schema="public", type_="check")
    op.drop_constraint("ck_strategy_allocation_basis", "strategy_capital_allocations", schema="public", type_="check")
    op.create_check_constraint(
        "ck_strategy_allocation_frozen", "strategy_capital_allocations",
        "opening_allocation + approved_capital_transfers >= 0", schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_allocation_active_evidence", "strategy_capital_allocations",
        "activation_state <> 'ACTIVE' OR (allocation_pct IS NOT NULL AND activated_at IS NOT NULL "
        "AND activation_journal_event_id IS NOT NULL)", schema="public",
    )
    op.drop_column("strategy_capital_allocations", "capital_policy_hash", schema="public")
    op.drop_column("strategy_capital_allocations", "frozen_safety_buffer_pct", schema="public")
    op.drop_column("strategy_capital_allocations", "allocation_basis", schema="public")
    # Recreate the exact revision-014/015 read contract after the Phase-4 state guard.
    op.execute(r"""
CREATE FUNCTION public.read_strategy_capital_snapshot(p_pool_key text,p_strategy_id text)
RETURNS TABLE(pool_key text,epoch_id uuid,epoch_state text,pool_eligibility text,
 allocation_version bigint,allocation_config_hash text,activation_state text,
 allocation_pct numeric,opening_allocation numeric,approved_capital_transfers numeric,
 frozen_allocated_budget numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp
AS $function$
 SELECT p.pool_key,a.epoch_id,e.state,p.eligibility_state,a.allocation_version,
  a.allocation_config_hash,a.activation_state,a.allocation_pct,a.opening_allocation,
  a.approved_capital_transfers,a.frozen_allocated_budget
 FROM public.accounting_pools p JOIN public.accounting_epochs e ON e.pool_id=p.id AND e.state<>'CLOSED'
 JOIN public.strategy_capital_allocations a ON a.pool_id=p.id AND a.epoch_id=e.id
 WHERE lower(p.pool_key)=lower(trim(p_pool_key)) AND a.strategy_id=trim(p_strategy_id)
  AND a.activation_state IN('SHADOW','ACTIVE') ORDER BY a.allocation_version DESC LIMIT 1
$function$;
ALTER FUNCTION public.read_strategy_capital_snapshot(text,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_strategy_capital_snapshot(text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.read_strategy_capital_snapshot(text,text) TO strategy_user;
""")
