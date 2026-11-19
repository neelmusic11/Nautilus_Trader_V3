"""017 — scope immutable venue event identity to an accounting epoch."""
from __future__ import annotations

from alembic import op


revision = "017_epoch_scoped_ingestion"
down_revision = "016_fixed_capital_reservations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(r"""
ALTER TABLE public.venue_account_events
    DROP CONSTRAINT uq_venue_account_event_identity;
ALTER TABLE public.venue_account_events
    ADD CONSTRAINT uq_venue_account_event_identity
    UNIQUE NULLS NOT DISTINCT
    (pool_id, epoch_id, source_endpoint, venue_identity);
""")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(r"""
DO $downgrade_guard$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM public.venue_account_events
         GROUP BY pool_id, source_endpoint, venue_identity
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION
            'refusing downgrade 017: cross-epoch venue identities exist'
            USING ERRCODE='55000';
    END IF;
END
$downgrade_guard$;

ALTER TABLE public.venue_account_events
    DROP CONSTRAINT uq_venue_account_event_identity;
ALTER TABLE public.venue_account_events
    ADD CONSTRAINT uq_venue_account_event_identity
    UNIQUE (pool_id, source_endpoint, venue_identity);
""")
