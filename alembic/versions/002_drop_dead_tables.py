"""002 — drop 8 confirmed-dead tables (Plan 14 / S2).

Removes tables that are EMPTY (0 rows) and have ZERO real code references
(evidenced 2026-06-11, docs/dev_plan/14a_DB_TABLE_INVENTORY.md): never-wired
backtest_*/ab-test, ml_ekf_states, calibration_history, capital_pool_log,
position_adjustments, risk_events. They are created by FROZEN init files
(01_/06_/11_/21_*.sql); init is not edited (baseline rule) — on a fresh build
init creates them and this migration drops them after `alembic upgrade head`,
matching the live path. No external FK/view/trigger depends on them (only the
intra-group backtest_results/trades -> backtest_runs FKs, dropped via CASCADE).

downgrade() faithfully recreates them from the pre-drop pg_dump --schema-only
capture (backups/dead8_rollback_ddl_*.sql, 2026-06-11).

STATUS (2026-06-11): PROVEN on staging AND live (upgrade dropped 8 / 87->79 with
head-check passing; downgrade recreated all 8 + the FK, 79->87) but the live apply
was ROLLED BACK and is HELD. Deploying it needs the manager image to know revision
002 (image-baked alembic + head-check), and the manager image is currently NOT
rebuildable — nui/manager/pg_endpoints.py:300 does a bare `from dsn import ...`
that breaks under the Dockerfile's PYTHONPATH=/app (see
docs/sys_docs/_forensics/2026-06-11/FINDING_manager_image_not_rebuildable.md).
Fix that import, then this migration deploys cleanly via `alembic upgrade head`.
"""
from __future__ import annotations

from alembic import op

revision = "002_drop_dead_tables"
down_revision = "001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # CASCADE clears the intra-group backtest FKs; all 8 are empty + unreferenced.
    op.execute("DROP TABLE IF EXISTS public.backtest_trades CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.backtest_results CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.backtest_runs CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.calibration_history CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.capital_pool_log CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.ml_ekf_states CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.position_adjustments CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.risk_events CASCADE;")


def downgrade() -> None:
    # Faithful recreation from the pre-drop schema capture.
    op.execute(_RECREATE_SQL)


_RECREATE_SQL = r"""
CREATE TABLE public.backtest_results (
    id bigint NOT NULL,
    run_id text NOT NULL,
    stat_name text NOT NULL,
    stat_value double precision,
    currency text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.backtest_results OWNER TO nt_trading_ops;

CREATE SEQUENCE public.backtest_results_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.backtest_results_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.backtest_results_id_seq OWNED BY public.backtest_results.id;

CREATE TABLE public.backtest_runs (
    id bigint NOT NULL,
    run_id text NOT NULL,
    strategy_id text NOT NULL,
    strategy_path text NOT NULL,
    config_hash text,
    config_snapshot jsonb NOT NULL,
    venue_config jsonb,
    data_start timestamp with time zone,
    data_end timestamp with time zone,
    status text DEFAULT 'PENDING'::text NOT NULL,
    error_message text,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.backtest_runs OWNER TO nt_trading_ops;

CREATE SEQUENCE public.backtest_runs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.backtest_runs_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.backtest_runs_id_seq OWNED BY public.backtest_runs.id;

CREATE TABLE public.backtest_trades (
    id bigint NOT NULL,
    run_id text NOT NULL,
    instrument_id text NOT NULL,
    side text NOT NULL,
    entry_price numeric NOT NULL,
    exit_price numeric,
    quantity numeric NOT NULL,
    pnl numeric,
    pnl_pct numeric,
    commission numeric,
    entry_ts bigint NOT NULL,
    exit_ts bigint,
    hold_duration_ns bigint,
    tags jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.backtest_trades OWNER TO nt_trading_ops;

CREATE SEQUENCE public.backtest_trades_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.backtest_trades_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.backtest_trades_id_seq OWNED BY public.backtest_trades.id;

CREATE TABLE public.calibration_history (
    id bigint NOT NULL,
    strategy_id text NOT NULL,
    calibrated_ts timestamp with time zone DEFAULT now() NOT NULL,
    bar_ts timestamp with time zone,
    params jsonb NOT NULL,
    metrics jsonb,
    status text DEFAULT 'active'::text NOT NULL
);

ALTER TABLE public.calibration_history OWNER TO nt_trading_ops;

CREATE SEQUENCE public.calibration_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.calibration_history_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.calibration_history_id_seq OWNED BY public.calibration_history.id;

CREATE TABLE public.capital_pool_log (
    id bigint NOT NULL,
    pool_id text DEFAULT 'main'::text NOT NULL,
    ts timestamp with time zone DEFAULT now() NOT NULL,
    event text NOT NULL,
    strategy_id text,
    delta_usdt double precision,
    pool_total_after double precision,
    details jsonb
);

ALTER TABLE public.capital_pool_log OWNER TO nt_trading_ops;

CREATE SEQUENCE public.capital_pool_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.capital_pool_log_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.capital_pool_log_id_seq OWNED BY public.capital_pool_log.id;

CREATE TABLE public.ml_ekf_states (
    id bigint NOT NULL,
    strategy_id text NOT NULL,
    symbol text NOT NULL,
    ekf_state_json jsonb NOT NULL,
    n_updates integer DEFAULT 0 NOT NULL,
    updated_ts timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.ml_ekf_states OWNER TO nt_trading_ops;

CREATE SEQUENCE public.ml_ekf_states_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.ml_ekf_states_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.ml_ekf_states_id_seq OWNED BY public.ml_ekf_states.id;

CREATE TABLE public.position_adjustments (
    id bigint NOT NULL,
    strategy_id text NOT NULL,
    position_id text NOT NULL,
    instrument_id text NOT NULL,
    adjustment_type text NOT NULL,
    quantity_change numeric,
    pnl_change numeric,
    reason text,
    ts_event_ns bigint NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.position_adjustments OWNER TO nt_trading_ops;

CREATE SEQUENCE public.position_adjustments_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.position_adjustments_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.position_adjustments_id_seq OWNED BY public.position_adjustments.id;

CREATE TABLE public.risk_events (
    id bigint NOT NULL,
    strategy_id text NOT NULL,
    event_type text NOT NULL,
    trading_state text,
    details jsonb,
    ts_event_ns bigint NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.risk_events OWNER TO nt_trading_ops;

CREATE SEQUENCE public.risk_events_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.risk_events_id_seq OWNER TO nt_trading_ops;

ALTER SEQUENCE public.risk_events_id_seq OWNED BY public.risk_events.id;

ALTER TABLE ONLY public.backtest_results ALTER COLUMN id SET DEFAULT nextval('public.backtest_results_id_seq'::regclass);

ALTER TABLE ONLY public.backtest_runs ALTER COLUMN id SET DEFAULT nextval('public.backtest_runs_id_seq'::regclass);

ALTER TABLE ONLY public.backtest_trades ALTER COLUMN id SET DEFAULT nextval('public.backtest_trades_id_seq'::regclass);

ALTER TABLE ONLY public.calibration_history ALTER COLUMN id SET DEFAULT nextval('public.calibration_history_id_seq'::regclass);

ALTER TABLE ONLY public.capital_pool_log ALTER COLUMN id SET DEFAULT nextval('public.capital_pool_log_id_seq'::regclass);

ALTER TABLE ONLY public.ml_ekf_states ALTER COLUMN id SET DEFAULT nextval('public.ml_ekf_states_id_seq'::regclass);

ALTER TABLE ONLY public.position_adjustments ALTER COLUMN id SET DEFAULT nextval('public.position_adjustments_id_seq'::regclass);

ALTER TABLE ONLY public.risk_events ALTER COLUMN id SET DEFAULT nextval('public.risk_events_id_seq'::regclass);

ALTER TABLE ONLY public.backtest_results
    ADD CONSTRAINT backtest_results_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.backtest_runs
    ADD CONSTRAINT backtest_runs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.backtest_runs
    ADD CONSTRAINT backtest_runs_run_id_key UNIQUE (run_id);

ALTER TABLE ONLY public.backtest_trades
    ADD CONSTRAINT backtest_trades_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.calibration_history
    ADD CONSTRAINT calibration_history_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.capital_pool_log
    ADD CONSTRAINT capital_pool_log_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.ml_ekf_states
    ADD CONSTRAINT ml_ekf_states_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.ml_ekf_states
    ADD CONSTRAINT ml_ekf_states_strategy_id_symbol_key UNIQUE (strategy_id, symbol);

ALTER TABLE ONLY public.position_adjustments
    ADD CONSTRAINT position_adjustments_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.risk_events
    ADD CONSTRAINT risk_events_pkey PRIMARY KEY (id);

CREATE INDEX idx_backtest_results_run ON public.backtest_results USING btree (run_id);

CREATE INDEX idx_backtest_runs_status ON public.backtest_runs USING btree (status);

CREATE INDEX idx_backtest_runs_strategy ON public.backtest_runs USING btree (strategy_id, created_at DESC);

CREATE INDEX idx_backtest_trades_run ON public.backtest_trades USING btree (run_id);

CREATE INDEX idx_calibration_latest ON public.calibration_history USING btree (strategy_id, calibrated_ts DESC);

CREATE INDEX idx_ml_ekf_strategy ON public.ml_ekf_states USING btree (strategy_id);

CREATE INDEX idx_pos_adj_position ON public.position_adjustments USING btree (position_id);

CREATE INDEX idx_pos_adj_strategy ON public.position_adjustments USING btree (strategy_id, ts_event_ns DESC);

CREATE INDEX idx_risk_events_strategy ON public.risk_events USING btree (strategy_id, ts_event_ns DESC);

ALTER TABLE ONLY public.backtest_results
    ADD CONSTRAINT backtest_results_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.backtest_runs(run_id);

ALTER TABLE ONLY public.backtest_trades
    ADD CONSTRAINT backtest_trades_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.backtest_runs(run_id);

GRANT SELECT,INSERT,UPDATE ON TABLE public.backtest_results TO strategy_user;
GRANT SELECT ON TABLE public.backtest_results TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.backtest_results TO trading_ops_writer;

GRANT SELECT,USAGE ON SEQUENCE public.backtest_results_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.backtest_results_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.backtest_results_id_seq TO trading_ops_writer;

GRANT SELECT,INSERT,UPDATE ON TABLE public.backtest_runs TO strategy_user;
GRANT SELECT ON TABLE public.backtest_runs TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.backtest_runs TO trading_ops_writer;

GRANT SELECT,USAGE ON SEQUENCE public.backtest_runs_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.backtest_runs_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.backtest_runs_id_seq TO trading_ops_writer;

GRANT SELECT,INSERT,UPDATE ON TABLE public.backtest_trades TO strategy_user;
GRANT SELECT ON TABLE public.backtest_trades TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.backtest_trades TO trading_ops_writer;

GRANT SELECT,USAGE ON SEQUENCE public.backtest_trades_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.backtest_trades_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.backtest_trades_id_seq TO trading_ops_writer;

GRANT SELECT,INSERT,UPDATE ON TABLE public.calibration_history TO trading_ops_writer;
GRANT SELECT,INSERT,UPDATE ON TABLE public.calibration_history TO strategy_user;
GRANT SELECT ON TABLE public.calibration_history TO marketdata_reader;

GRANT USAGE ON SEQUENCE public.calibration_history_id_seq TO trading_ops_writer;
GRANT SELECT,USAGE ON SEQUENCE public.calibration_history_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.calibration_history_id_seq TO marketdata_writer;

GRANT SELECT,INSERT,UPDATE ON TABLE public.capital_pool_log TO trading_ops_writer;
GRANT SELECT,INSERT,UPDATE ON TABLE public.capital_pool_log TO strategy_user;
GRANT SELECT ON TABLE public.capital_pool_log TO marketdata_reader;

GRANT USAGE ON SEQUENCE public.capital_pool_log_id_seq TO trading_ops_writer;
GRANT SELECT,USAGE ON SEQUENCE public.capital_pool_log_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.capital_pool_log_id_seq TO marketdata_writer;

GRANT SELECT,INSERT,UPDATE ON TABLE public.ml_ekf_states TO trading_ops_writer;
GRANT SELECT,INSERT,UPDATE ON TABLE public.ml_ekf_states TO strategy_user;
GRANT SELECT ON TABLE public.ml_ekf_states TO marketdata_reader;

GRANT USAGE ON SEQUENCE public.ml_ekf_states_id_seq TO trading_ops_writer;
GRANT SELECT,USAGE ON SEQUENCE public.ml_ekf_states_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.ml_ekf_states_id_seq TO marketdata_writer;

GRANT SELECT,INSERT,UPDATE ON TABLE public.position_adjustments TO strategy_user;
GRANT SELECT ON TABLE public.position_adjustments TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.position_adjustments TO trading_ops_writer;

GRANT SELECT,USAGE ON SEQUENCE public.position_adjustments_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.position_adjustments_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.position_adjustments_id_seq TO trading_ops_writer;

GRANT SELECT,INSERT,UPDATE ON TABLE public.risk_events TO strategy_user;
GRANT SELECT ON TABLE public.risk_events TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.risk_events TO trading_ops_writer;

GRANT SELECT,USAGE ON SEQUENCE public.risk_events_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.risk_events_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.risk_events_id_seq TO trading_ops_writer;
"""
