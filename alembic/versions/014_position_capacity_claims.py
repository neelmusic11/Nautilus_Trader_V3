"""014 - durable position-capacity ownership claims and narrow SQL APIs."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "014_position_capacity_claims"
down_revision: str | None = "013_accounting_transfer_type"
branch_labels = None
depends_on = None


_SIGNATURES = (
    "reserve_strategy_position_claim(text,uuid,text,text,text,text)",
    "attach_strategy_position_claim_submission(text,uuid,text,text)",
    "advance_strategy_position_claim(text,uuid,text,text,numeric,numeric,text)",
    "read_strategy_position_claims(text,text)",
    "quarantine_strategy_position_claim(text,uuid,text)",
)


def upgrade() -> None:
    # Defaults are used only to make the rewrite of existing rows atomic.  The
    # caller-controlled lifecycle fields lose those defaults after backfill.
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "claim_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "pool_key",
            sa.Text(),
            nullable=False,
            server_default="binance:legacy:unassigned:usdt_futures",
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "position_side", sa.Text(), nullable=False, server_default="BOTH"
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("venue_position_id", sa.Text()),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("client_order_id", sa.Text()),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("venue_order_id", sa.Text()),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "cumulative_filled_qty",
            sa.Numeric(38, 18),
            nullable=False,
            server_default=sa.text("0"),
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "remaining_qty",
            sa.Numeric(38, 18),
            nullable=False,
            server_default=sa.text("0"),
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "lifecycle_state",
            sa.Text(),
            nullable=False,
            server_default="QUARANTINED",
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("terminal_at", sa.DateTime(timezone=True)),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("lifecycle_reason", sa.Text()),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("reconciled_at", sa.DateTime(timezone=True)),
        schema="public",
    )

    op.execute("""
UPDATE public.strategy_instrument_claims
   SET pool_key = CASE
           WHEN lower(account_type) = 'spot'
               THEN 'binance:legacy:unassigned:spot'
           ELSE 'binance:legacy:unassigned:usdt_futures'
       END,
       position_side = CASE
           WHEN lower(account_type) = 'spot' THEN 'SPOT'
           ELSE 'BOTH'
       END,
       lifecycle_state = 'QUARANTINED',
       created_at = updated_at,
       terminal_at = NULL,
       lifecycle_reason = 'legacy active row quarantined by migration 014'
 WHERE active IS TRUE;

UPDATE public.strategy_instrument_claims
   SET pool_key = CASE
           WHEN lower(account_type) = 'spot'
               THEN 'binance:legacy:unassigned:spot'
           ELSE 'binance:legacy:unassigned:usdt_futures'
       END,
       position_side = CASE
           WHEN lower(account_type) = 'spot' THEN 'SPOT'
           ELSE 'BOTH'
       END,
       lifecycle_state = 'RELEASED',
       created_at = updated_at,
       terminal_at = updated_at,
       lifecycle_reason = 'legacy inactive history migrated by migration 014'
 WHERE active IS FALSE;
""")

    for column in ("request_id", "pool_key", "position_side", "lifecycle_state"):
        op.alter_column(
            "strategy_instrument_claims",
            column,
            server_default=None,
            schema="public",
        )

    op.drop_constraint(
        "strategy_instrument_claims_pkey",
        "strategy_instrument_claims",
        type_="primary",
        schema="public",
    )
    op.drop_index(
        "uq_strategy_instrument_claims_one_active_owner",
        table_name="strategy_instrument_claims",
        schema="public",
    )
    op.create_primary_key(
        "strategy_instrument_claims_pkey",
        "strategy_instrument_claims",
        ["claim_id"],
        schema="public",
    )
    op.create_unique_constraint(
        "uq_strategy_instrument_claims_request_id",
        "strategy_instrument_claims",
        ["request_id"],
        schema="public",
    )
    op.create_index(
        "uq_strategy_instrument_claims_active_pool_instrument",
        "strategy_instrument_claims",
        ["pool_key", "instrument_id"],
        unique=True,
        postgresql_where=sa.text("active IS TRUE"),
        schema="public",
    )
    op.create_index(
        "ix_strategy_instrument_claims_strategy_pool_created",
        "strategy_instrument_claims",
        ["strategy_id", "pool_key", "created_at"],
        schema="public",
    )

    op.create_check_constraint(
        "ck_strategy_instrument_claims_position_side",
        "strategy_instrument_claims",
        "position_side IN ('LONG','SHORT','BOTH','SPOT')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_lifecycle_state",
        "strategy_instrument_claims",
        "lifecycle_state IN ('RESERVED','SUBMITTED','PARTIAL','OPEN',"
        "'EXIT_PENDING','FLAT_RETAINED','RELEASED','QUARANTINED')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_active_lifecycle",
        "strategy_instrument_claims",
        "active = (lifecycle_state <> 'RELEASED')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_pool_key",
        "strategy_instrument_claims",
        "(pool_key ~ '^binance:(demo|live):[a-z0-9][a-z0-9_-]{2,63}:(usdt_futures|spot)$' "
        "AND split_part(pool_key, ':', 3) <> 'default') "
        "OR pool_key IN ('binance:legacy:unassigned:usdt_futures',"
        "'binance:legacy:unassigned:spot')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_account_side",
        "strategy_instrument_claims",
        "(account_type = 'spot' AND position_side = 'SPOT') OR "
        "(account_type = 'futures' AND position_side IN ('LONG','SHORT','BOTH'))",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_quantities",
        "strategy_instrument_claims",
        "cumulative_filled_qty >= 0 AND remaining_qty >= 0 AND "
        "cumulative_filled_qty NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric) "
        "AND remaining_qty NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_terminal_timestamp",
        "strategy_instrument_claims",
        "(lifecycle_state = 'RELEASED') = (terminal_at IS NOT NULL)",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_terminal_quantity",
        "strategy_instrument_claims",
        "lifecycle_state NOT IN ('FLAT_RETAINED','RELEASED') OR remaining_qty = 0",
        schema="public",
    )

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.reserve_strategy_position_claim(
    text, uuid, text, text, text, text
)
RETURNS TABLE(decision text, claim_id uuid, lifecycle_state text, reason text)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    p_strategy_id ALIAS FOR $1;
    p_request_id ALIAS FOR $2;
    p_pool_key ALIAS FOR $3;
    p_instrument_id ALIAS FOR $4;
    p_position_side ALIAS FOR $5;
    p_source ALIAS FOR $6;
    v_existing public.strategy_instrument_claims%ROWTYPE;
    v_new public.strategy_instrument_claims%ROWTYPE;
    v_account_type text;
BEGIN
    IF p_strategy_id IS NULL OR p_strategy_id = '' OR p_strategy_id <> btrim(p_strategy_id) THEN
        RAISE EXCEPTION 'strategy id must be a non-empty exact value' USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.strategies AS s WHERE s.id = p_strategy_id) THEN
        RAISE EXCEPTION 'strategy % does not exist', p_strategy_id USING ERRCODE = '23503';
    END IF;
    IF p_request_id IS NULL THEN
        RAISE EXCEPTION 'request id is required' USING ERRCODE = '22023';
    END IF;
    IF p_pool_key IS NULL OR p_pool_key = ''
       OR p_pool_key !~ '^binance:(demo|live):[a-z0-9][a-z0-9_-]{2,63}:(usdt_futures|spot)$'
       OR split_part(p_pool_key, ':', 3) = 'default' THEN
        RAISE EXCEPTION 'pool key requires an explicit valid account namespace' USING ERRCODE = '22023';
    END IF;
    IF p_instrument_id IS NULL OR p_instrument_id = ''
       OR p_instrument_id <> btrim(p_instrument_id) THEN
        RAISE EXCEPTION 'instrument id must be a non-empty exact value' USING ERRCODE = '22023';
    END IF;
    IF p_source IS NULL OR p_source = '' OR p_source <> btrim(p_source) THEN
        RAISE EXCEPTION 'claim source must be a non-empty exact value' USING ERRCODE = '22023';
    END IF;

    v_account_type := CASE
        WHEN pg_catalog.right(p_pool_key, 4) = 'spot' THEN 'spot'
        ELSE 'futures'
    END;
    IF p_position_side NOT IN ('LONG', 'SHORT', 'BOTH', 'SPOT')
       OR (v_account_type = 'spot' AND p_position_side <> 'SPOT')
       OR (v_account_type = 'futures' AND p_position_side = 'SPOT') THEN
        RAISE EXCEPTION 'position side is invalid for pool account type' USING ERRCODE = '22023';
    END IF;

    -- First signed 64 bits of SHA-256(pool_key || US || instrument_id).
    PERFORM pg_catalog.pg_advisory_xact_lock(
        ('x' || pg_catalog.substr(
            pg_catalog.encode(
                public.digest(
                    pg_catalog.convert_to(
                        p_pool_key || pg_catalog.chr(31) || p_instrument_id,
                        'UTF8'
                    ),
                    'sha256'
                ),
                'hex'
            ),
            1,
            16
        ))::bit(64)::bigint
    );

    SELECT c.* INTO v_existing
      FROM public.strategy_instrument_claims AS c
     WHERE c.request_id = p_request_id
     FOR UPDATE;
    IF FOUND THEN
        IF v_existing.strategy_id IS DISTINCT FROM p_strategy_id
           OR v_existing.pool_key IS DISTINCT FROM p_pool_key
           OR v_existing.instrument_id IS DISTINCT FROM p_instrument_id
           OR v_existing.position_side IS DISTINCT FROM p_position_side
           OR v_existing.source IS DISTINCT FROM p_source THEN
            RAISE EXCEPTION 'request id is immutable and already names a different claim'
                USING ERRCODE = '23505';
        END IF;
        RETURN QUERY SELECT 'IDEMPOTENT'::text, v_existing.claim_id,
                            v_existing.lifecycle_state, 'existing request'::text;
        RETURN;
    END IF;

    SELECT c.* INTO v_existing
      FROM public.strategy_instrument_claims AS c
     WHERE c.active IS TRUE
       AND c.instrument_id = p_instrument_id
       AND (c.pool_key = p_pool_key OR c.pool_key LIKE 'binance:legacy:%')
     ORDER BY c.created_at, c.claim_id
     LIMIT 1
     FOR UPDATE;

    IF FOUND AND v_existing.strategy_id = p_strategy_id
       AND v_existing.pool_key = p_pool_key
       AND v_existing.lifecycle_state = 'FLAT_RETAINED' THEN
        UPDATE public.strategy_instrument_claims AS c
           SET lifecycle_state = 'RELEASED',
               active = FALSE,
               terminal_at = pg_catalog.clock_timestamp(),
               updated_at = pg_catalog.clock_timestamp(),
               lifecycle_reason = 'retired for consecutive reservation'
         WHERE c.claim_id = v_existing.claim_id;

        INSERT INTO public.events(category, type, strategy_id, instrument_id, payload)
        VALUES (
            'position_capacity',
            'retire_flat_retained',
            v_existing.strategy_id,
            v_existing.instrument_id,
            pg_catalog.jsonb_build_object(
                'claim_id', v_existing.claim_id,
                'request_id', v_existing.request_id,
                'from_state', 'FLAT_RETAINED',
                'to_state', 'RELEASED',
                'successor_request_id', p_request_id
            )
        );
    ELSIF FOUND THEN
        RETURN QUERY SELECT 'CONFLICT'::text, v_existing.claim_id,
                            NULL::text,
                            ('instrument already claimed by strategy ' ||
                             v_existing.strategy_id)::text;
        RETURN;
    END IF;

    INSERT INTO public.strategy_instrument_claims (
        claim_id, request_id, strategy_id, instrument_id, pool_key,
        account_type, venue, position_side, source, active,
        cumulative_filled_qty, remaining_qty, lifecycle_state,
        created_at, updated_at, terminal_at, note, lifecycle_reason
    ) VALUES (
        gen_random_uuid(), p_request_id, p_strategy_id, p_instrument_id, p_pool_key,
        v_account_type, 'BINANCE', p_position_side, p_source, TRUE,
        0, 0, 'RESERVED', pg_catalog.clock_timestamp(),
        pg_catalog.clock_timestamp(), NULL, NULL, 'reservation accepted'
    )
    RETURNING * INTO v_new;

    INSERT INTO public.events(category, type, strategy_id, instrument_id, payload)
    VALUES (
        'position_capacity',
        'reserve',
        v_new.strategy_id,
        v_new.instrument_id,
        pg_catalog.jsonb_build_object(
            'claim_id', v_new.claim_id,
            'request_id', v_new.request_id,
            'pool_key', v_new.pool_key,
            'position_side', v_new.position_side,
            'source', v_new.source,
            'lifecycle_state', v_new.lifecycle_state
        )
    );

    RETURN QUERY SELECT 'ACCEPTED'::text, v_new.claim_id,
                        v_new.lifecycle_state, 'reservation accepted'::text;
END
$function$;
""")

    op.execute("""
CREATE OR REPLACE FUNCTION public.attach_strategy_position_claim_submission(
    text, uuid, text, text
)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    p_strategy_id ALIAS FOR $1;
    p_request_id ALIAS FOR $2;
    p_client_order_id ALIAS FOR $3;
    p_venue_order_id ALIAS FOR $4;
    v_claim public.strategy_instrument_claims%ROWTYPE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.strategies AS s WHERE s.id = p_strategy_id) THEN
        RAISE EXCEPTION 'strategy % does not exist', p_strategy_id USING ERRCODE = '23503';
    END IF;
    IF p_client_order_id IS NULL OR p_client_order_id = ''
       OR p_venue_order_id IS NULL OR p_venue_order_id = '' THEN
        RAISE EXCEPTION 'client and venue order ids are required' USING ERRCODE = '22023';
    END IF;

    SELECT c.* INTO v_claim
      FROM public.strategy_instrument_claims AS c
     WHERE c.strategy_id = p_strategy_id AND c.request_id = p_request_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'position claim request does not exist' USING ERRCODE = 'P0002';
    END IF;
    IF v_claim.client_order_id IS NOT NULL OR v_claim.venue_order_id IS NOT NULL THEN
        IF v_claim.client_order_id IS NOT DISTINCT FROM p_client_order_id
           AND v_claim.venue_order_id IS NOT DISTINCT FROM p_venue_order_id THEN
            RETURN v_claim.lifecycle_state;
        END IF;
        RAISE EXCEPTION 'submission client and venue order identity is immutable'
            USING ERRCODE = '23505';
    END IF;
    IF v_claim.lifecycle_state <> 'RESERVED' THEN
        RAISE EXCEPTION 'illegal lifecycle transition % -> SUBMITTED', v_claim.lifecycle_state
            USING ERRCODE = '23514';
    END IF;

    UPDATE public.strategy_instrument_claims AS c
       SET client_order_id = p_client_order_id,
           venue_order_id = p_venue_order_id,
           lifecycle_state = 'SUBMITTED',
           lifecycle_reason = 'submission identity attached',
           updated_at = pg_catalog.clock_timestamp()
     WHERE c.claim_id = v_claim.claim_id;

    INSERT INTO public.events(category, type, strategy_id, instrument_id, payload)
    VALUES (
        'position_capacity', 'attach_submission', v_claim.strategy_id,
        v_claim.instrument_id,
        pg_catalog.jsonb_build_object(
            'claim_id', v_claim.claim_id,
            'request_id', v_claim.request_id,
            'from_state', 'RESERVED',
            'to_state', 'SUBMITTED',
            'client_order_id', p_client_order_id,
            'venue_order_id', p_venue_order_id
        )
    );
    RETURN 'SUBMITTED';
END
$function$;
""")

    op.execute("""
CREATE OR REPLACE FUNCTION public.advance_strategy_position_claim(
    text, uuid, text, text, numeric, numeric, text
)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    p_strategy_id ALIAS FOR $1;
    p_request_id ALIAS FOR $2;
    p_expected_state ALIAS FOR $3;
    p_next_state ALIAS FOR $4;
    p_cumulative_filled_qty ALIAS FOR $5;
    p_remaining_qty ALIAS FOR $6;
    p_reason ALIAS FOR $7;
    v_claim public.strategy_instrument_claims%ROWTYPE;
    v_allowed boolean := FALSE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.strategies AS s WHERE s.id = p_strategy_id) THEN
        RAISE EXCEPTION 'strategy % does not exist', p_strategy_id USING ERRCODE = '23503';
    END IF;
    IF p_expected_state IS NULL OR p_next_state IS NULL THEN
        RAISE EXCEPTION 'expected and next lifecycle state are required'
            USING ERRCODE = '22023';
    END IF;
    IF p_cumulative_filled_qty IS NULL OR p_remaining_qty IS NULL
       OR p_cumulative_filled_qty < 0 OR p_remaining_qty < 0
       OR p_cumulative_filled_qty IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_remaining_qty IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric) THEN
        RAISE EXCEPTION 'claim quantities must be finite non-negative numerics'
            USING ERRCODE = '22023';
    END IF;
    IF p_reason IS NULL OR p_reason = '' THEN
        RAISE EXCEPTION 'lifecycle reason is required' USING ERRCODE = '22023';
    END IF;

    SELECT c.* INTO v_claim
      FROM public.strategy_instrument_claims AS c
     WHERE c.strategy_id = p_strategy_id AND c.request_id = p_request_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'position claim request does not exist' USING ERRCODE = 'P0002';
    END IF;
    IF v_claim.lifecycle_state IS DISTINCT FROM p_expected_state THEN
        RAISE EXCEPTION 'stale lifecycle transition expected %, found %',
            p_expected_state, v_claim.lifecycle_state USING ERRCODE = '40001';
    END IF;
    IF p_next_state = v_claim.lifecycle_state THEN
        IF v_claim.cumulative_filled_qty IS NOT DISTINCT FROM p_cumulative_filled_qty
           AND v_claim.remaining_qty IS NOT DISTINCT FROM p_remaining_qty THEN
            RETURN v_claim.lifecycle_state;
        END IF;
    END IF;
    IF p_next_state = v_claim.lifecycle_state THEN
        IF v_claim.lifecycle_state = 'PARTIAL' THEN
            IF p_cumulative_filled_qty <= v_claim.cumulative_filled_qty
               OR p_remaining_qty >= v_claim.remaining_qty
               OR p_cumulative_filled_qty + p_remaining_qty
                  <> v_claim.cumulative_filled_qty + v_claim.remaining_qty THEN
                RAISE EXCEPTION
                    'PARTIAL quantity progression must monotonically increase fill, decrease remaining, and preserve total'
                    USING ERRCODE = '23514';
            END IF;
        ELSIF v_claim.lifecycle_state = 'EXIT_PENDING' THEN
            IF p_cumulative_filled_qty IS DISTINCT FROM v_claim.cumulative_filled_qty
               OR p_remaining_qty >= v_claim.remaining_qty THEN
                RAISE EXCEPTION
                    'EXIT_PENDING quantity progression must preserve entry fill and monotonically decrease remaining'
                    USING ERRCODE = '23514';
            END IF;
        ELSE
            RAISE EXCEPTION 'same-state quantity progression is invalid for %',
                v_claim.lifecycle_state USING ERRCODE = '23514';
        END IF;
    ELSE
        v_allowed := CASE v_claim.lifecycle_state
            WHEN 'QUARANTINED' THEN p_next_state IN ('OPEN','FLAT_RETAINED','RELEASED')
            WHEN 'RESERVED' THEN p_next_state IN ('QUARANTINED','RELEASED')
            WHEN 'SUBMITTED' THEN p_next_state IN ('PARTIAL','OPEN','QUARANTINED','RELEASED')
            WHEN 'PARTIAL' THEN p_next_state IN ('OPEN','EXIT_PENDING','QUARANTINED')
            WHEN 'OPEN' THEN p_next_state IN ('EXIT_PENDING','QUARANTINED')
            WHEN 'EXIT_PENDING' THEN p_next_state IN ('OPEN','FLAT_RETAINED','QUARANTINED')
            WHEN 'FLAT_RETAINED' THEN p_next_state IN ('RELEASED','QUARANTINED')
            ELSE FALSE
        END;
        IF NOT v_allowed THEN
            RAISE EXCEPTION 'illegal lifecycle transition % -> %',
                v_claim.lifecycle_state, p_next_state USING ERRCODE = '23514';
        END IF;
    END IF;
    IF p_cumulative_filled_qty < v_claim.cumulative_filled_qty THEN
        RAISE EXCEPTION 'cumulative filled quantity cannot decrease'
            USING ERRCODE = '23514';
    END IF;
    IF p_next_state IN ('FLAT_RETAINED','RELEASED') AND p_remaining_qty <> 0 THEN
        RAISE EXCEPTION 'FLAT_RETAINED and RELEASED require zero remaining quantity'
            USING ERRCODE = '23514';
    END IF;
    IF v_claim.lifecycle_state IN ('RESERVED','SUBMITTED')
       AND p_next_state = 'RELEASED'
       AND (p_cumulative_filled_qty <> 0 OR p_remaining_qty <> 0) THEN
        RAISE EXCEPTION 'release before open requires both exact quantities to be zero'
            USING ERRCODE = '23514';
    END IF;

    UPDATE public.strategy_instrument_claims AS c
       SET cumulative_filled_qty = p_cumulative_filled_qty,
           remaining_qty = p_remaining_qty,
           lifecycle_state = p_next_state,
           active = (p_next_state <> 'RELEASED'),
           terminal_at = CASE WHEN p_next_state = 'RELEASED'
                              THEN pg_catalog.clock_timestamp() ELSE NULL END,
           lifecycle_reason = p_reason,
           reconciled_at = pg_catalog.clock_timestamp(),
           updated_at = pg_catalog.clock_timestamp()
     WHERE c.claim_id = v_claim.claim_id;

    INSERT INTO public.events(category, type, strategy_id, instrument_id, payload)
    VALUES (
        'position_capacity', 'advance', v_claim.strategy_id, v_claim.instrument_id,
        pg_catalog.jsonb_build_object(
            'claim_id', v_claim.claim_id,
            'request_id', v_claim.request_id,
            'from_state', v_claim.lifecycle_state,
            'to_state', p_next_state,
            'cumulative_filled_qty', p_cumulative_filled_qty::text,
            'remaining_qty', p_remaining_qty::text,
            'reason', p_reason
        )
    );
    RETURN p_next_state;
END
$function$;
""")

    op.execute("""
CREATE OR REPLACE FUNCTION public.read_strategy_position_claims(
    text, text
)
RETURNS SETOF public.strategy_instrument_claims
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    p_strategy_id ALIAS FOR $1;
    p_pool_key ALIAS FOR $2;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.strategies AS s WHERE s.id = p_strategy_id) THEN
        RAISE EXCEPTION 'strategy % does not exist', p_strategy_id USING ERRCODE = '23503';
    END IF;
    IF p_pool_key IS NULL OR p_pool_key = '' THEN
        RAISE EXCEPTION 'pool key is required' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    SELECT c.*
      FROM public.strategy_instrument_claims AS c
     WHERE c.strategy_id = p_strategy_id AND c.pool_key = p_pool_key
     ORDER BY c.created_at, c.claim_id;
END
$function$;
""")

    op.execute("""
CREATE OR REPLACE FUNCTION public.quarantine_strategy_position_claim(
    text, uuid, text
)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    p_strategy_id ALIAS FOR $1;
    p_request_id ALIAS FOR $2;
    p_reason ALIAS FOR $3;
    v_claim public.strategy_instrument_claims%ROWTYPE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.strategies AS s WHERE s.id = p_strategy_id) THEN
        RAISE EXCEPTION 'strategy % does not exist', p_strategy_id USING ERRCODE = '23503';
    END IF;
    IF p_reason IS NULL OR p_reason = '' THEN
        RAISE EXCEPTION 'quarantine reason is required' USING ERRCODE = '22023';
    END IF;
    SELECT c.* INTO v_claim
      FROM public.strategy_instrument_claims AS c
     WHERE c.strategy_id = p_strategy_id AND c.request_id = p_request_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'position claim request does not exist' USING ERRCODE = 'P0002';
    END IF;
    IF v_claim.lifecycle_state = 'QUARANTINED' THEN
        RETURN v_claim.lifecycle_state;
    END IF;
    IF v_claim.lifecycle_state = 'RELEASED' THEN
        RAISE EXCEPTION 'released claim has no outgoing lifecycle transition'
            USING ERRCODE = '23514';
    END IF;

    UPDATE public.strategy_instrument_claims AS c
       SET lifecycle_state = 'QUARANTINED',
           active = TRUE,
           terminal_at = NULL,
           lifecycle_reason = p_reason,
           reconciled_at = pg_catalog.clock_timestamp(),
           updated_at = pg_catalog.clock_timestamp()
     WHERE c.claim_id = v_claim.claim_id;

    INSERT INTO public.events(category, type, strategy_id, instrument_id, payload)
    VALUES (
        'position_capacity', 'quarantine', v_claim.strategy_id, v_claim.instrument_id,
        pg_catalog.jsonb_build_object(
            'claim_id', v_claim.claim_id,
            'request_id', v_claim.request_id,
            'from_state', v_claim.lifecycle_state,
            'to_state', 'QUARANTINED',
            'reason', p_reason
        )
    );
    RETURN 'QUARANTINED';
END
$function$;
""")

    op.execute("REVOKE INSERT, UPDATE, DELETE ON public.strategy_instrument_claims FROM strategy_user")
    op.execute("GRANT SELECT ON public.strategy_instrument_claims TO strategy_user")
    op.execute("""
ALTER FUNCTION public.reserve_strategy_position_claim(text,uuid,text,text,text,text) OWNER TO nt_trading_ops;
REVOKE ALL ON FUNCTION public.reserve_strategy_position_claim(text,uuid,text,text,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.reserve_strategy_position_claim(text,uuid,text,text,text,text) TO strategy_user;

ALTER FUNCTION public.attach_strategy_position_claim_submission(text,uuid,text,text) OWNER TO nt_trading_ops;
REVOKE ALL ON FUNCTION public.attach_strategy_position_claim_submission(text,uuid,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.attach_strategy_position_claim_submission(text,uuid,text,text) TO strategy_user;

ALTER FUNCTION public.advance_strategy_position_claim(text,uuid,text,text,numeric,numeric,text) OWNER TO nt_trading_ops;
REVOKE ALL ON FUNCTION public.advance_strategy_position_claim(text,uuid,text,text,numeric,numeric,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.advance_strategy_position_claim(text,uuid,text,text,numeric,numeric,text) TO strategy_user;

ALTER FUNCTION public.read_strategy_position_claims(text,text) OWNER TO nt_trading_ops;
REVOKE ALL ON FUNCTION public.read_strategy_position_claims(text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.read_strategy_position_claims(text,text) TO strategy_user;

ALTER FUNCTION public.quarantine_strategy_position_claim(text,uuid,text) OWNER TO nt_trading_ops;
REVOKE ALL ON FUNCTION public.quarantine_strategy_position_claim(text,uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.quarantine_strategy_position_claim(text,uuid,text) TO strategy_user;
""")


def downgrade() -> None:
    # This block is deliberately the first database action.  A refused
    # downgrade therefore leaves functions, indexes, grants, rows, and the
    # Alembic version untouched.
    op.execute("""
DO $preflight$
BEGIN
    LOCK TABLE public.strategies IN SHARE MODE;
    LOCK TABLE public.strategy_instrument_claims IN SHARE MODE;

    IF EXISTS (
        SELECT 1 FROM public.strategies AS s
         WHERE lower(s.status) IN ('online', 'paused')
    ) THEN
        RAISE EXCEPTION
            'refusing migration 014 downgrade while a strategy is online or paused'
            USING ERRCODE = '55000';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.strategy_instrument_claims AS c
         WHERE c.lifecycle_state NOT IN ('QUARANTINED','FLAT_RETAINED','RELEASED')
    ) THEN
        RAISE EXCEPTION
            'refusing migration 014 downgrade with non-legacy lifecycle rows'
            USING ERRCODE = '55000';
    END IF;
    IF EXISTS (
        SELECT 1
          FROM public.strategy_instrument_claims AS c
         GROUP BY c.strategy_id, c.instrument_id
        HAVING count(*) > 1
    ) OR EXISTS (
        SELECT 1
          FROM public.strategy_instrument_claims AS c
         WHERE c.active IS TRUE
         GROUP BY c.instrument_id
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION
            'refusing migration 014 downgrade because legacy keys cannot preserve claim history'
            USING ERRCODE = '55000';
    END IF;
END
$preflight$;
""")

    for signature in reversed(_SIGNATURES):
        op.execute(f"DROP FUNCTION public.{signature}")

    op.drop_constraint(
        "ck_strategy_instrument_claims_terminal_quantity",
        "strategy_instrument_claims",
        type_="check",
        schema="public",
    )
    op.drop_constraint(
        "ck_strategy_instrument_claims_terminal_timestamp",
        "strategy_instrument_claims",
        type_="check",
        schema="public",
    )
    op.drop_constraint(
        "ck_strategy_instrument_claims_quantities",
        "strategy_instrument_claims",
        type_="check",
        schema="public",
    )
    op.drop_constraint(
        "ck_strategy_instrument_claims_account_side",
        "strategy_instrument_claims",
        type_="check",
        schema="public",
    )
    op.drop_constraint(
        "ck_strategy_instrument_claims_pool_key",
        "strategy_instrument_claims",
        type_="check",
        schema="public",
    )
    op.drop_constraint(
        "ck_strategy_instrument_claims_active_lifecycle",
        "strategy_instrument_claims",
        type_="check",
        schema="public",
    )
    op.drop_constraint(
        "ck_strategy_instrument_claims_lifecycle_state",
        "strategy_instrument_claims",
        type_="check",
        schema="public",
    )
    op.drop_constraint(
        "ck_strategy_instrument_claims_position_side",
        "strategy_instrument_claims",
        type_="check",
        schema="public",
    )
    op.drop_index(
        "ix_strategy_instrument_claims_strategy_pool_created",
        table_name="strategy_instrument_claims",
        schema="public",
    )
    op.drop_index(
        "uq_strategy_instrument_claims_active_pool_instrument",
        table_name="strategy_instrument_claims",
        schema="public",
    )
    op.drop_constraint(
        "uq_strategy_instrument_claims_request_id",
        "strategy_instrument_claims",
        type_="unique",
        schema="public",
    )
    op.drop_constraint(
        "strategy_instrument_claims_pkey",
        "strategy_instrument_claims",
        type_="primary",
        schema="public",
    )

    for column in (
        "reconciled_at",
        "lifecycle_reason",
        "terminal_at",
        "created_at",
        "lifecycle_state",
        "remaining_qty",
        "cumulative_filled_qty",
        "venue_order_id",
        "client_order_id",
        "venue_position_id",
        "position_side",
        "pool_key",
        "request_id",
        "claim_id",
    ):
        op.drop_column("strategy_instrument_claims", column, schema="public")

    op.create_primary_key(
        "strategy_instrument_claims_pkey",
        "strategy_instrument_claims",
        ["strategy_id", "instrument_id"],
        schema="public",
    )
    op.create_index(
        "uq_strategy_instrument_claims_one_active_owner",
        "strategy_instrument_claims",
        ["instrument_id"],
        unique=True,
        postgresql_where=sa.text("active IS TRUE"),
        schema="public",
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON public.strategy_instrument_claims TO strategy_user"
    )
