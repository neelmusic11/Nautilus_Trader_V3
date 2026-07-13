--
-- PostgreSQL database dump
--

\restrict LxnL2g8hdf0Nmck4ZuAVZx5rUn1fu2mYeAxytBz3GiMVQTaIky8Xm5iK4qQViQB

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
-- Name: commands; Type: TABLE; Schema: public; Owner: nt_trading_ops
--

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

--
-- Name: commands_id_seq; Type: SEQUENCE; Schema: public; Owner: nt_trading_ops
--

CREATE SEQUENCE public.commands_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.commands_id_seq OWNER TO nt_trading_ops;

--
-- Name: commands_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: nt_trading_ops
--

ALTER SEQUENCE public.commands_id_seq OWNED BY public.commands.id;


--
-- Name: commands id; Type: DEFAULT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.commands ALTER COLUMN id SET DEFAULT nextval('public.commands_id_seq'::regclass);


--
-- Name: commands commands_pkey; Type: CONSTRAINT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.commands
    ADD CONSTRAINT commands_pkey PRIMARY KEY (id);


--
-- Name: idx_commands_pending; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_commands_pending ON public.commands USING btree (strategy_id, state) WHERE (state = 'PENDING'::text);


--
-- Name: TABLE commands; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,INSERT,UPDATE ON TABLE public.commands TO strategy_user;
GRANT SELECT ON TABLE public.commands TO marketdata_reader;
GRANT SELECT,INSERT,UPDATE ON TABLE public.commands TO trading_ops_writer;


--
-- Name: SEQUENCE commands_id_seq; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,USAGE ON SEQUENCE public.commands_id_seq TO strategy_user;
GRANT USAGE ON SEQUENCE public.commands_id_seq TO marketdata_writer;
GRANT USAGE ON SEQUENCE public.commands_id_seq TO trading_ops_writer;


--
-- PostgreSQL database dump complete
--

\unrestrict LxnL2g8hdf0Nmck4ZuAVZx5rUn1fu2mYeAxytBz3GiMVQTaIky8Xm5iK4qQViQB

