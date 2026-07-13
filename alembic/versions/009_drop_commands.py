"""009 — T-P2-08: drop the legacy `commands` table (dead readers removed).

The durable command bus is `nui_commands`. The legacy `public.commands` table
(0 live rows, no live writer) had exactly two readers, both handled in the same
change before this drop:

  * nui/manager/background.py `_reap_stale_pg_commands` — a once-an-hour
    `UPDATE commands SET state='EXPIRED' WHERE state='PENDING' AND created_ts<…` —
    is DELETED together with its thread registration in `_start_background_threads`
    (leaving the registration would NameError at manager boot — the T-P2-09
    call-site lesson). The active durable-bus lease reaper `_run_command_reaper`
    (nui/manager/commands.py, over `nui_commands`) is a SEPARATE function and is
    untouched — no stuck-command safety is lost.
  * nui/manager/routers/strategies_2.py `list_commands`
    (`GET /strategies/{sid}/commands`) — a `SELECT … FROM commands` history route
    with no live UI consumer (the v3 CommandsTab renders action buttons only) — is
    DELETED entirely (operator human-checkpoint choice over repointing: it was a
    0-row, zero-consumer route; command history is served by /admin/command_metrics
    and /commands/stuck, both over `nui_commands`).

Everything else that greps `commands` reads `nui_commands` already (admin
cmd_breakdown, /commands/stuck, _run_command_reaper) or is a Python-module import
(`from commands import …`), a UI tab-state string, or the stale-SQLite comment in
nui/db/init_db.sql (PG-only deployment; unreachable — L-1 hygiene follow-up).

Verify-before-destroy (2026-07-13 orchestrator re-query): `commands` holds 0 rows
live; after this change ZERO readers of the table remain; not named in any
boot-gate required-tables tuple; no FK / view / trigger depends on it (pg_depend
clean — only its own sequence, pkey and one partial index drop with it).

FROZEN init files (01_schema.sql, 11_trading_ops_schema.sql — both create the
table identically via `CREATE TABLE IF NOT EXISTS`; 01 wins, 11 is a no-op) are
NOT edited (baseline rule) — a fresh build creates the table via init and this
migration drops it after `alembic upgrade head`, matching the live path
(migration-002/006/007/008 precedent). The paired
01_schema.rollback.sql / 11_trading_ops_schema.rollback.sql already carry the DROP.

downgrade() faithfully recreates the table + id sequence + pkey + the partial
`idx_commands_pending` index + all 6 grants (3 table + 3 sequence) from the
2026-07-13 live `pg_dump --schema-only -t public.commands` capture.
"""
from __future__ import annotations

from alembic import op

revision = "009_drop_commands"
down_revision = "008_drop_command_log"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Fail fast rather than queue behind a long lock (003/004/005/006/007/008 precedent).
    op.execute("SET LOCAL lock_timeout = '3s';")
    # 0 rows, 0 readers (reaper deleted, list_commands route deleted), no external
    # dependents (pg_depend clean — only the owned sequence, pkey and partial index
    # drop with the table). CASCADE is defensive (002/006/007/008 precedent).
    op.execute("DROP TABLE IF EXISTS public.commands CASCADE;")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s';")
    # Faithful recreation from the pre-drop schema capture (2026-07-13).
    op.execute(_RECREATE_SQL)


_RECREATE_SQL = r"""
CREATE TABLE public.commands (
    id bigint NOT NULL,
    strategy_id text NOT NULL,
    action text NOT NULL,
    payload jsonb,
    state text DEFAULT 'PENDING'::text NOT NULL,
    lease_expires_ts timestamp with time zone,
    created_ts timestamp with time zone DEFAULT now() NOT NULL,
    processed_ts timestamp with time zone,
    result_msg text
);

ALTER TABLE public.commands OWNER TO nt_trading_ops;

CREATE SEQUENCE public.commands_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.commands_id_seq OWNER TO nt_trading_ops;
ALTER SEQUENCE public.commands_id_seq OWNED BY public.commands.id;
ALTER TABLE ONLY public.commands
    ALTER COLUMN id SET DEFAULT nextval('public.commands_id_seq'::regclass);

ALTER TABLE ONLY public.commands
    ADD CONSTRAINT commands_pkey PRIMARY KEY (id);

CREATE INDEX idx_commands_pending ON public.commands USING btree (strategy_id, state) WHERE (state = 'PENDING'::text);

GRANT SELECT, INSERT, UPDATE ON TABLE public.commands TO strategy_user;
GRANT SELECT ON TABLE public.commands TO marketdata_reader;
GRANT SELECT, INSERT, UPDATE ON TABLE public.commands TO trading_ops_writer;
GRANT SELECT, USAGE ON SEQUENCE public.commands_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.commands_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.commands_id_seq TO trading_ops_writer;
"""
