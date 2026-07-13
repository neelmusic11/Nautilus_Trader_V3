--
-- PostgreSQL database dump
--

\restrict 06edM3BgisUq1Q9y61vrnPad6pudPnkiBiSllDoMkbdPeDWXXOQ36oi2GR8rjcZ

-- Dumped from database version 16.13
-- Dumped by pg_dump version 16.13

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: order_attempts; Type: TABLE; Schema: public; Owner: nt_trading_ops
--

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

--
-- Name: fills; Type: TABLE; Schema: public; Owner: nt_trading_ops
--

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

--
-- Name: fills_id_seq; Type: SEQUENCE; Schema: public; Owner: nt_trading_ops
--

CREATE SEQUENCE public.fills_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.fills_id_seq OWNER TO nt_trading_ops;

--
-- Name: fills_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: nt_trading_ops
--

ALTER SEQUENCE public.fills_id_seq OWNED BY public.fills.id;


--
-- Name: order_attempts_id_seq; Type: SEQUENCE; Schema: public; Owner: nt_trading_ops
--

CREATE SEQUENCE public.order_attempts_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.order_attempts_id_seq OWNER TO nt_trading_ops;

--
-- Name: order_attempts_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: nt_trading_ops
--

ALTER SEQUENCE public.order_attempts_id_seq OWNED BY public.order_attempts.id;


--
-- Name: fills id; Type: DEFAULT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.fills ALTER COLUMN id SET DEFAULT nextval('public.fills_id_seq'::regclass);


--
-- Name: order_attempts id; Type: DEFAULT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.order_attempts ALTER COLUMN id SET DEFAULT nextval('public.order_attempts_id_seq'::regclass);


--
-- Name: fills fills_pkey; Type: CONSTRAINT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.fills
    ADD CONSTRAINT fills_pkey PRIMARY KEY (id);


--
-- Name: order_attempts order_attempts_pkey; Type: CONSTRAINT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.order_attempts
    ADD CONSTRAINT order_attempts_pkey PRIMARY KEY (id);


--
-- Name: idx_fills_strategy; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_fills_strategy ON public.fills USING btree (strategy_id, fill_ts DESC);


--
-- Name: idx_fills_strategy_ts; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_fills_strategy_ts ON public.fills USING btree (strategy_id, fill_ts DESC);


--
-- Name: idx_oa_strategy_state; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_oa_strategy_state ON public.order_attempts USING btree (strategy_id, state) WHERE (state = ANY (ARRAY['PLACING'::text, 'PLACED'::text]));


--
-- Name: idx_order_attempts_filled; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_order_attempts_filled ON public.order_attempts USING btree (strategy_id, fill_ts DESC) WHERE (state = 'FILLED'::text);


--
-- Name: idx_order_attempts_strategy_state; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_order_attempts_strategy_state ON public.order_attempts USING btree (strategy_id, state) WHERE (state = ANY (ARRAY['PLACING'::text, 'PLACED'::text]));


--
-- Name: fills fills_order_attempt_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.fills
    ADD CONSTRAINT fills_order_attempt_id_fkey FOREIGN KEY (order_attempt_id) REFERENCES public.order_attempts(id);


--
-- Name: TABLE order_attempts; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,INSERT,UPDATE ON TABLE public.order_attempts TO strategy_user;
GRANT SELECT ON TABLE public.order_attempts TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.order_attempts TO trading_ops_writer;


--
-- Name: TABLE fills; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,INSERT,UPDATE ON TABLE public.fills TO strategy_user;
GRANT SELECT ON TABLE public.fills TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.fills TO trading_ops_writer;


--
-- Name: SEQUENCE fills_id_seq; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,USAGE ON SEQUENCE public.fills_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.fills_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.fills_id_seq TO trading_ops_writer;


--
-- Name: SEQUENCE order_attempts_id_seq; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,USAGE ON SEQUENCE public.order_attempts_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.order_attempts_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.order_attempts_id_seq TO trading_ops_writer;


--
-- PostgreSQL database dump complete
--

\unrestrict 06edM3BgisUq1Q9y61vrnPad6pudPnkiBiSllDoMkbdPeDWXXOQ36oi2GR8rjcZ

