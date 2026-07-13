--
-- PostgreSQL database dump
--

\restrict X7b9z0tccpkKw48qU031qo4Ijq0m9RQUofOrNwKo6xCDSOIggQ7QwDceAD5Qeg4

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
-- Name: command_log; Type: TABLE; Schema: public; Owner: nt_trading_ops
--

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

--
-- Name: command_log_id_seq; Type: SEQUENCE; Schema: public; Owner: nt_trading_ops
--

CREATE SEQUENCE public.command_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.command_log_id_seq OWNER TO nt_trading_ops;

--
-- Name: command_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: nt_trading_ops
--

ALTER SEQUENCE public.command_log_id_seq OWNED BY public.command_log.id;


--
-- Name: command_log id; Type: DEFAULT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.command_log ALTER COLUMN id SET DEFAULT nextval('public.command_log_id_seq'::regclass);


--
-- Name: command_log command_log_pkey; Type: CONSTRAINT; Schema: public; Owner: nt_trading_ops
--

ALTER TABLE ONLY public.command_log
    ADD CONSTRAINT command_log_pkey PRIMARY KEY (id);


--
-- Name: idx_command_log_state; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_command_log_state ON public.command_log USING btree (state, created_ts DESC);


--
-- Name: idx_command_log_strategy; Type: INDEX; Schema: public; Owner: nt_trading_ops
--

CREATE INDEX idx_command_log_strategy ON public.command_log USING btree (strategy_id, created_ts DESC);


--
-- Name: TABLE command_log; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,INSERT,UPDATE ON TABLE public.command_log TO strategy_user;
GRANT SELECT ON TABLE public.command_log TO marketdata_reader;


--
-- Name: SEQUENCE command_log_id_seq; Type: ACL; Schema: public; Owner: nt_trading_ops
--

GRANT SELECT,USAGE ON SEQUENCE public.command_log_id_seq TO strategy_user;


--
-- PostgreSQL database dump complete
--

\unrestrict X7b9z0tccpkKw48qU031qo4Ijq0m9RQUofOrNwKo6xCDSOIggQ7QwDceAD5Qeg4

