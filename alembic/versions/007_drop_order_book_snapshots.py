"""007 — T-P2-10: drop order_book_snapshots (dead L2-snapshot feature removed).

The only writer of order_book_snapshots — NS NUIBridgeActor.on_order_book_deltas
→ _upsert_order_book_snapshot (AL-P2-DATA-003) — was DEAD CODE: the actor never
calls subscribe_order_book_deltas anywhere (grep-verified across NS), so nautilus
never invoked the handler and the table stayed empty since inception. The NS side
removes the override handler, the _upsert helper, the throttle state
(_book_snapshot_ns / _book_last_push_ns / _book_subscribed) and the now-unused
book_snapshot_interval_ms config field; this migration removes the table.

Verify-before-destroy (2026-07-12, orchestrator re-query): order_book_snapshots
holds 0 rows live; ZERO readers (no SELECT in nui/ or NS; the ORDER_BOOK_SNAPSHOT
NOTIFY string is NOT in the manager NOTIFY→SSE map at upnl_stream.py, so even the
NOTIFY — which never fires because the handler is dead — had no consumer). No FK /
view / trigger depends on it. Not named in the NS boot-gate required_ops_tables
(run.py:2232-2243), so no trim-before-drop step is required for THIS table.

FROZEN init file (21_sprint7_schema.sql) is NOT edited (baseline rule) — a fresh
build creates the table via init and this migration drops it after `alembic upgrade
head`, matching the live path (migration-002/006 precedent).

downgrade() faithfully recreates the table + pkey + grants from the 2026-07-12 live
pg_dump --schema-only capture (no sequence — the pkey is the natural key
instrument_id).
"""
from __future__ import annotations

from alembic import op

revision = "007_drop_order_book_snapshots"
down_revision = "006_drop_queue_fill_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Fail fast rather than queue behind a long lock (003/004/005/006 precedent).
    op.execute("SET LOCAL lock_timeout = '3s';")
    # 0 rows, 0 readers, no external dependents (pg_depend clean — only the pkey
    # drops with the table). CASCADE is defensive (002/006 precedent).
    op.execute("DROP TABLE IF EXISTS public.order_book_snapshots CASCADE;")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s';")
    # Faithful recreation from the pre-drop schema capture (2026-07-12).
    op.execute(_RECREATE_SQL)


_RECREATE_SQL = r"""
CREATE TABLE public.order_book_snapshots (
    instrument_id text NOT NULL,
    bids jsonb NOT NULL,
    asks jsonb NOT NULL,
    bid_depth_10 numeric,
    ask_depth_10 numeric,
    midpoint double precision,
    spread double precision,
    spread_bps double precision,
    ts_event bigint NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.order_book_snapshots OWNER TO nt_trading_ops;

ALTER TABLE ONLY public.order_book_snapshots
    ADD CONSTRAINT order_book_snapshots_pkey PRIMARY KEY (instrument_id);

GRANT SELECT ON TABLE public.order_book_snapshots TO marketdata_reader;
GRANT SELECT, INSERT, UPDATE ON TABLE public.order_book_snapshots TO strategy_user;
"""
