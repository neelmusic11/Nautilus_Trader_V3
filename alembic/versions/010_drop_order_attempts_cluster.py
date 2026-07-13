"""010 — T-P2-07: drop the dead 01/11 `order_attempts` cluster + its view.

The 01/11 "cluster" here is the pair of tables defined identically in the two
frozen init files (`postgres/init/01_schema.sql` + `11_trading_ops_schema.sql`)
that are demonstrably dead:

  * public.order_attempts — 0 live rows, NO live writer (both repos + the SDK were
    swept: the only `order_attempts` hits are grants, this migration, the boot-gate
    tuple, the two readers removed below, and a 2026-05 pg_dump lock artifact). The
    anchor of the drop.
  * public.fills — 0 live rows, NO live writer (the only `fills` code hits are
    NT-core Rust order-book *simulation* and NS comment/topic-name text). Carries an
    FK `order_attempt_id → order_attempts(id)`.

Two objects read the cluster; both were removed in the same T-P2-07 change under
operator decisions Q-P2i / Q-P2d:

  * VIEW public.execution_quality (01_schema.sql) — `SELECT … FROM order_attempts
    WHERE state='FILLED'`. It is the ONLY pg_depend dependent of order_attempts
    (relkind 'v', live-confirmed) and would be SILENTLY CASCADE-dropped by the table
    drop; this migration drops it EXPLICITLY first so the intent is auditable. Its
    KPI panel had never shown data (source table always empty) and already degraded
    to "—" (INT-012). Operator Q-P2i = DROP the view + `GET /strategies/{sid}/
    execution_quality` (nui/manager/routers/strategies.py) + the UI panel together
    (a redefine over `order_events` was rejected: order_events lacks `signal_price`
    and `estimated_fee`, so it cannot reproduce the slippage-vs-signal / fee-error
    KPIs — it would put a different number under the same label).
  * GET /strategies/{sid}/pnl_decomposition (nui/manager/routers/strategies.py →
    nui/manager/pnl_decomposition.py) — JOINs fills → order_attempts. It has NO
    frontend consumer and no test. Operator Q-P2d = DELETE the endpoint + module; it
    was the only reader of `fills`.

Cross-repo (trim-before-drop, CLAUDE.md §5 rule 10): NS `strategies/run.py`
`required_ops_tables` fail-closed boot gate listed BOTH `order_attempts` and
`fills`; dropping either while the gate still lists it would `SystemExit(2)` every
strategy on its next boot. The NS trim (+ behavioral gate test
`tests/test_p2_07_order_attempts_gate_trim.py`) ships in lockstep and MUST be live
on the bind-mounted runner host BEFORE this migration applies.

The old `audit_log` table is NOT part of this drop (it stays in the boot gate); its
sole writer (nui/manager/routers/trades.py reconcile-close INSERT) is repointed to
the canonical hash-chained `nui_audit_log` in the same PR as independent hygiene.

Verify-before-destroy (2026-07-13 orchestrator re-query): order_attempts + fills
each hold 0 rows live; after this change ZERO readers of either table (or the view)
remain; neither is named in any boot-gate required-tables tuple after the NS trim;
pg_depend on order_attempts reaches only the execution_quality view (dropped here),
the fills FK (dropped with fills), and the tables' own sequences / pkeys / partial
indexes.

FROZEN init files (01_schema.sql create both tables + the view; 11_trading_ops_
schema.sql redundantly creates both tables via `CREATE TABLE IF NOT EXISTS` — 01
wins, 11 is a no-op) are NOT edited (baseline rule) — a fresh build creates the
objects via init and this migration drops them after `alembic upgrade head`,
matching the live path (migration-002/006/007/008/009 precedent). The paired
01_schema.rollback.sql / 11_trading_ops_schema.rollback.sql already carry the DROPs.

downgrade() faithfully recreates order_attempts + fills (tables + id sequences +
pkeys + all partial/plain indexes + the fills→order_attempts FK + all grants) and
then the execution_quality view (+ its grants) from the 2026-07-13 live
`pg_dump --schema-only -t public.order_attempts -t public.fills` capture and
`pg_get_viewdef('public.execution_quality')`. Recreation order is dependency-safe:
order_attempts → fills (FK) → view (reads order_attempts).
"""
from __future__ import annotations

from alembic import op

revision = "010_drop_order_attempts_cluster"
down_revision = "009_drop_commands"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Fail fast rather than queue behind a long lock (003–009 precedent).
    op.execute("SET LOCAL lock_timeout = '3s';")
    # Drop the view first (explicit — it is the sole external dependent of
    # order_attempts and would otherwise be a SILENT CASCADE casualty).
    op.execute("DROP VIEW IF EXISTS public.execution_quality;")
    # fills carries the FK to order_attempts — drop it before its parent. CASCADE is
    # defensive (002/006/007/008/009 precedent); pg_depend shows nothing external.
    op.execute("DROP TABLE IF EXISTS public.fills CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.order_attempts CASCADE;")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s';")
    # Faithful recreation from the pre-drop schema capture (2026-07-13), in
    # dependency order: order_attempts → fills (FK) → execution_quality (view).
    op.execute(_RECREATE_SQL)


_RECREATE_SQL = r"""
-- ── order_attempts ──────────────────────────────────────────────────────────
CREATE TABLE public.order_attempts (
    id bigint NOT NULL,
    strategy_id text NOT NULL,
    symbol text NOT NULL,
    side text NOT NULL,
    state text NOT NULL,
    exchange_order_id text,
    signal_ts timestamp with time zone,
    order_ts timestamp with time zone,
    fill_ts timestamp with time zone,
    signal_price double precision,
    order_price double precision,
    fill_price double precision,
    fill_qty double precision,
    exchange_fee double precision,
    estimated_fee double precision,
    retry_count integer DEFAULT 0 NOT NULL,
    error_msg text,
    created_ts timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE public.order_attempts OWNER TO nt_trading_ops;

CREATE SEQUENCE public.order_attempts_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.order_attempts_id_seq OWNER TO nt_trading_ops;
ALTER SEQUENCE public.order_attempts_id_seq OWNED BY public.order_attempts.id;
ALTER TABLE ONLY public.order_attempts
    ALTER COLUMN id SET DEFAULT nextval('public.order_attempts_id_seq'::regclass);

ALTER TABLE ONLY public.order_attempts
    ADD CONSTRAINT order_attempts_pkey PRIMARY KEY (id);

CREATE INDEX idx_oa_strategy_state ON public.order_attempts USING btree (strategy_id, state) WHERE (state = ANY (ARRAY['PLACING'::text, 'PLACED'::text]));
CREATE INDEX idx_order_attempts_filled ON public.order_attempts USING btree (strategy_id, fill_ts DESC) WHERE (state = 'FILLED'::text);
CREATE INDEX idx_order_attempts_strategy_state ON public.order_attempts USING btree (strategy_id, state) WHERE (state = ANY (ARRAY['PLACING'::text, 'PLACED'::text]));

GRANT SELECT, INSERT, UPDATE ON TABLE public.order_attempts TO strategy_user;
GRANT SELECT ON TABLE public.order_attempts TO marketdata_reader;
GRANT SELECT, INSERT, UPDATE ON TABLE public.order_attempts TO trading_ops_writer;
GRANT SELECT, USAGE ON SEQUENCE public.order_attempts_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.order_attempts_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.order_attempts_id_seq TO trading_ops_writer;

-- ── fills ───────────────────────────────────────────────────────────────────
CREATE TABLE public.fills (
    id bigint NOT NULL,
    strategy_id text NOT NULL,
    order_attempt_id bigint,
    symbol text NOT NULL,
    side text NOT NULL,
    fill_price double precision NOT NULL,
    fill_qty double precision NOT NULL,
    exchange_fee double precision DEFAULT 0 NOT NULL,
    fill_ts timestamp with time zone NOT NULL
);
ALTER TABLE public.fills OWNER TO nt_trading_ops;

CREATE SEQUENCE public.fills_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.fills_id_seq OWNER TO nt_trading_ops;
ALTER SEQUENCE public.fills_id_seq OWNED BY public.fills.id;
ALTER TABLE ONLY public.fills
    ALTER COLUMN id SET DEFAULT nextval('public.fills_id_seq'::regclass);

ALTER TABLE ONLY public.fills
    ADD CONSTRAINT fills_pkey PRIMARY KEY (id);

CREATE INDEX idx_fills_strategy ON public.fills USING btree (strategy_id, fill_ts DESC);
CREATE INDEX idx_fills_strategy_ts ON public.fills USING btree (strategy_id, fill_ts DESC);

ALTER TABLE ONLY public.fills
    ADD CONSTRAINT fills_order_attempt_id_fkey FOREIGN KEY (order_attempt_id) REFERENCES public.order_attempts(id);

GRANT SELECT, INSERT, UPDATE ON TABLE public.fills TO strategy_user;
GRANT SELECT ON TABLE public.fills TO marketdata_reader;
GRANT SELECT, INSERT, UPDATE ON TABLE public.fills TO trading_ops_writer;
GRANT SELECT, USAGE ON SEQUENCE public.fills_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.fills_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.fills_id_seq TO trading_ops_writer;

-- ── execution_quality view (reads order_attempts) ───────────────────────────
CREATE VIEW public.execution_quality AS
 SELECT strategy_id,
    symbol,
    date_trunc('day'::text, fill_ts) AS fill_date,
    avg((fill_price - signal_price) / signal_price * (10000)::double precision) AS avg_slippage_bp,
    stddev((fill_price - signal_price) / signal_price * (10000)::double precision) AS std_slippage_bp,
    avg((EXTRACT(epoch FROM (fill_ts - order_ts)) * (1000)::numeric)) AS avg_latency_ms,
    avg((exchange_fee - estimated_fee) / NULLIF((fill_price * fill_qty), (0)::double precision) * (10000)::double precision) AS avg_fee_error_bp,
    count(*) AS n_fills
   FROM public.order_attempts
  WHERE (state = 'FILLED'::text)
  GROUP BY strategy_id, symbol, (date_trunc('day'::text, fill_ts));
ALTER TABLE public.execution_quality OWNER TO nt_trading_ops;

GRANT SELECT ON TABLE public.execution_quality TO marketdata_reader;
GRANT SELECT, INSERT, UPDATE ON TABLE public.execution_quality TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON TABLE public.execution_quality TO trading_ops_writer;
"""
