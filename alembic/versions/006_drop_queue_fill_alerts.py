"""006 — T-P2-11: drop queue_fill_alerts (repointed to the unified events table).

The single writer of queue_fill_alerts — NS NUIBridgeActor._insert_queue_fill_alert
(strategies/shared/nui_bridge_actor.py) — was repointed to
events(category='queue_fill_alert', type=queue_name, strategy_id, payload) in the
same manner as the Plan-14 S3 telemetry cutover. The parallel live-alert path
(_pg_notify('QUEUE_ALERT', …) → nautilus_events NOTIFY → manager SSE 'queue_alert')
is UNCHANGED; only the durable table INSERT moved. This migration removes the now
write-free table.

Verify-before-destroy (2026-07-12, orchestrator re-query): queue_fill_alerts holds
0 rows live; grep confirms ZERO readers (no SELECT in nui/ or NS, no manager
endpoint, no UI panel) — only the SSE NOTIFY map entry at nui/manager/upnl_stream.py
which keys off the QUEUE_ALERT NOTIFY, not the table. No FK / view / trigger depends
on it (pg_depend clean). Not named in any run.py boot-gate table tuple, so no
trim-before-drop step is required for THIS table (the general manager-image-knows-006
ordering still applies at deploy).

FROZEN init file (21_sprint7_schema.sql) is NOT edited (baseline rule) — on a fresh
build init creates the table and this migration drops it after `alembic upgrade head`,
matching the live path (the migration-002 precedent).

downgrade() faithfully recreates the table + sequence + pkey + index + grants from the
2026-07-12 live pg_dump --schema-only capture.
"""
from __future__ import annotations

from alembic import op

revision = "006_drop_queue_fill_alerts"
down_revision = "005_timestamp_convention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Fail fast rather than queue behind a long lock (003/004/005 precedent). DROP
    # TABLE takes ACCESS EXCLUSIVE; 0 rows + the writer already repointed to events
    # makes contention unlikely, but the guard restores the established pattern.
    op.execute("SET LOCAL lock_timeout = '3s';")
    # pg_depend verified clean (2026-07-12): the ONLY dependents are the owned
    # sequence, the pkey, and the index — all of which drop with a plain DROP TABLE.
    # CASCADE is defensive (matches the 002 precedent); it reaches no view/FK/trigger.
    op.execute("DROP TABLE IF EXISTS public.queue_fill_alerts CASCADE;")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s';")
    # Faithful recreation from the pre-drop schema capture (2026-07-12).
    op.execute(_RECREATE_SQL)


_RECREATE_SQL = r"""
CREATE TABLE public.queue_fill_alerts (
    id bigint NOT NULL,
    queue_name text NOT NULL,
    current_depth integer NOT NULL,
    max_depth integer NOT NULL,
    fill_pct double precision NOT NULL,
    strategy_id text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.queue_fill_alerts OWNER TO nt_trading_ops;

CREATE SEQUENCE public.queue_fill_alerts_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.queue_fill_alerts_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.queue_fill_alerts_id_seq OWNED BY public.queue_fill_alerts.id;

ALTER TABLE ONLY public.queue_fill_alerts
    ALTER COLUMN id SET DEFAULT nextval('public.queue_fill_alerts_id_seq'::regclass);

ALTER TABLE ONLY public.queue_fill_alerts
    ADD CONSTRAINT queue_fill_alerts_pkey PRIMARY KEY (id);

CREATE INDEX idx_queue_fill_alerts_queue
    ON public.queue_fill_alerts USING btree (queue_name, created_at DESC);

GRANT SELECT ON TABLE public.queue_fill_alerts TO marketdata_reader;
GRANT SELECT, INSERT, UPDATE ON TABLE public.queue_fill_alerts TO strategy_user;
GRANT SELECT, USAGE ON SEQUENCE public.queue_fill_alerts_id_seq TO strategy_user;
"""
