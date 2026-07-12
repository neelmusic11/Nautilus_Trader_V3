--
-- PostgreSQL database dump
--

\restrict YcMHxms3dkYPlZisxAGTRNkGuXYCaTbIz1nIBMx4Ws13dgbDNLZ4yLFYvPoKF8R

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
-- Name: order_book_snapshots; Type: TABLE; Schema: public; Owner: nt_trading_ops
--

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

--
-- Name: queue_fill_alerts; Type: TABLE; Schema: public; Owner: nt_trading_ops
--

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

--
-- Name: queue_fill_alerts_id_seq; Type: SEQUENCE; Schema: public; Owner: nt_trading_ops
--

CREATE SEQUENCE public.queue_fill_alerts_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.queue_fill_alerts_id_seq OWNER TO nt_trading_ops;

--
-- Name: queue_fill_alerts_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: nt_trading_ops
--

ALTER SEQUENCE public.queue_fill_alerts_id_seq OWNED BY public.queue_fill_alerts.id;


--
-- Name: queue_fill_alerts id; Type: DEFAULT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.queue_fill_alerts ALTER COLUMN id SET DEFAULT nextval('public.queue_fill_alerts_id_seq'::regclass);


--
-- Name: order_book_snapshots order_book_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.order_book_snapshots
    ADD CONSTRAINT order_book_snapshots_pkey PRIMARY KEY (instrument_id);


--
-- Name: queue_fill_alerts queue_fill_alerts_pkey; Type: CONSTRAINT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.queue_fill_alerts
    ADD CONSTRAINT queue_fill_alerts_pkey PRIMARY KEY (id);


--
-- Name: idx_queue_fill_alerts_queue; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_queue_fill_alerts_queue ON public.queue_fill_alerts USING btree (queue_name, created_at DESC);


--
-- Name: TABLE order_book_snapshots; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT ON TABLE public.order_book_snapshots TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.order_book_snapshots TO strategy_user;


--
-- Name: TABLE queue_fill_alerts; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT ON TABLE public.queue_fill_alerts TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.queue_fill_alerts TO strategy_user;


--
-- Name: SEQUENCE queue_fill_alerts_id_seq; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,USAGE ON SEQUENCE public.queue_fill_alerts_id_seq TO strategy_user;


--
-- PostgreSQL database dump complete
--

\unrestrict YcMHxms3dkYPlZisxAGTRNkGuXYCaTbIz1nIBMx4Ws13dgbDNLZ4yLFYvPoKF8R

