"""008 — T-P2-09: drop command_log (durable command-lifecycle table, NTI-062).

The sole writer of command_log — ops/telegram-relay/commands_writer.py
_write_command_log — is removed in the same change. Two call sites went with it:

  * the "sent" record (write_command success path) was REDUNDANT — the same
    transaction already writes the authoritative nui_commands row (status/
    lifecycle_state) AND a nui_audit_log row (queued), so command_log added no
    lifecycle fact not already durable elsewhere;
  * the best-effort "failed" record (only reachable when the nui_commands INSERT
    itself throws) is retained by the existing log.warning at the top of the
    except block — operator-ratified 2026-07-13 that the relay application log is
    the sufficient breadcrumb for that rare total-write-failure case.

Verify-before-destroy (2026-07-13 orchestrator re-query): command_log holds 0 rows
live; ZERO readers (grep across nui/, ops/, NS — no SELECT; no manager endpoint,
no UI panel; not a NOTIFY→SSE source); not named in any boot-gate required-tables
tuple (NS run.py has no command_log reference). No FK / view / trigger depends on
it (pg_depend clean — only its own sequence, pkey and 2 indexes drop with it).
command_log.created_ts/sent_ts were the T-P2-05 float-epoch carve-outs precisely
because the table is dropped here (see alembic 005 docstring), so no timestamptz
conversion was owed.

FROZEN init file (28_telegram_relay_tables.sql) is NOT edited (baseline rule) — a
fresh build creates the table via init and this migration drops it after
`alembic upgrade head`, matching the live path (migration-002/006/007 precedent).
The paired 28_telegram_relay_tables.rollback.sql already carries the DROP.

downgrade() faithfully recreates the table + id sequence + pkey + both indexes +
grants (incl. the sequence grant to strategy_user) from the 2026-07-13 live
pg_dump --schema-only capture.
"""
from __future__ import annotations

from alembic import op

revision = "008_drop_command_log"
down_revision = "007_drop_order_book_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Fail fast rather than queue behind a long lock (003/004/005/006/007 precedent).
    op.execute("SET LOCAL lock_timeout = '3s';")
    # 0 rows, 0 readers, no external dependents (pg_depend clean — only the owned
    # sequence, pkey and 2 indexes drop with the table). CASCADE is defensive
    # (002/006/007 precedent).
    op.execute("DROP TABLE IF EXISTS public.command_log CASCADE;")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s';")
    # Faithful recreation from the pre-drop schema capture (2026-07-13).
    op.execute(_RECREATE_SQL)


_RECREATE_SQL = r"""
CREATE TABLE public.command_log (
    id bigint NOT NULL,
    strategy_id text,
    command text NOT NULL,
    params text,
    source text DEFAULT 'telegram'::text NOT NULL,
    actor text,
    state text DEFAULT 'sent'::text NOT NULL,
    created_ts double precision NOT NULL,
    sent_ts double precision,
    result text,
    error_msg text,
    commands_row_id bigint
);

ALTER TABLE public.command_log OWNER TO nt_trading_ops;

CREATE SEQUENCE public.command_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.command_log_id_seq OWNER TO nt_trading_ops;
ALTER SEQUENCE public.command_log_id_seq OWNED BY public.command_log.id;
ALTER TABLE ONLY public.command_log
    ALTER COLUMN id SET DEFAULT nextval('public.command_log_id_seq'::regclass);

ALTER TABLE ONLY public.command_log
    ADD CONSTRAINT command_log_pkey PRIMARY KEY (id);

CREATE INDEX idx_command_log_state ON public.command_log USING btree (state, created_ts DESC);
CREATE INDEX idx_command_log_strategy ON public.command_log USING btree (strategy_id, created_ts DESC);

GRANT SELECT, INSERT, UPDATE ON TABLE public.command_log TO strategy_user;
GRANT SELECT ON TABLE public.command_log TO marketdata_reader;
GRANT SELECT, USAGE ON SEQUENCE public.command_log_id_seq TO strategy_user;
"""
