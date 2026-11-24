"""013 — authorize Binance TRANSFER as canonical POOL_TRANSFER evidence."""
from __future__ import annotations

from alembic import op


revision = "013_accounting_transfer_type"
down_revision = "012_accounting_journal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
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
           AND source_row.event_type IS DISTINCT FROM NEW.event_type
           AND NOT (
               source_row.event_type = 'TRANSFER'
               AND NEW.event_type = 'POOL_TRANSFER'
           ) THEN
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
        IF original_row.event_type = 'OPENING_ALLOCATION' THEN
            RAISE EXCEPTION 'opening allocation cannot be compensated'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_accounting_journal_event() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_accounting_journal_event() FROM PUBLIC;
""")


def downgrade() -> None:
    op.execute("""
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
        IF original_row.event_type = 'OPENING_ALLOCATION' THEN
            RAISE EXCEPTION 'opening allocation cannot be compensated'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_accounting_journal_event() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_accounting_journal_event() FROM PUBLIC;
""")
