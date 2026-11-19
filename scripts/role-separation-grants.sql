-- role-separation-grants.sql — T-P1-05 phased role-separation grant top-ups.
--
-- PURPOSE
--   Grant the least-privilege deltas each scoped role needs so that the phased
--   set of services can be repointed OFF the superuser `nt_trading_ops` onto
--   their scoped role without loss of function. Coverage was established by a
--   per-service DB-operation audit (2026-07-14, delegated) — see FIX_LOG_P2
--   [T-P1-05] and docs/sys_docs/_evidence/2026-07/p1-05-pg-grants.md.
--
-- WHEN / HOW
--   Applied at the drain-checked live window with:
--       docker exec -i -u postgres nt-v3-postgres \
--         psql -v ON_ERROR_STOP=1 nt_trading < scripts/role-separation-grants.sql
--   Run it AFTER provision-db-credentials.sh --apply has set LOGIN + passwords,
--   and BEFORE the services are repointed onto the roles. Idempotent + wrapped
--   in a single transaction — safe to re-run; GRANT is a no-op if already held.
--
-- SCOPE (phased pass — low-risk services only)
--   strategy_user     : 6 strategy runners
--   marketdata_writer : binance-data-updater
--   marketdata_reader : health-monitor  (no top-up needed — SELECT-only already
--                       covers its 2-table read; listed here for completeness)
--   relay_rw (NEW)    : telegram-relay
--   NOT in this pass (stay on nt_trading_ops admin): manager, backup-scheduler.

\set ON_ERROR_STOP on
BEGIN;

-- ── connect + schema usage (robustness) ──────────────────────────────────────
-- The scoped roles connect today only via PUBLIC's implicit CONNECT + USAGE ON
-- SCHEMA public. strategy_user has these explicitly (02_permissions.sql:25-26);
-- grant them to the marketdata + relay roles too so a future REVOKE ... FROM
-- PUBLIC hardening does not silently lock these services out (audit W4).
GRANT CONNECT ON DATABASE nt_trading TO marketdata_reader, marketdata_writer;
GRANT USAGE ON SCHEMA public TO marketdata_reader, marketdata_writer;

-- ── strategy_user (6 runners) ────────────────────────────────────────────────
-- Boot-time dynamic-universe claim read (run.py:718-781); SELECT-only.
GRANT SELECT ON strategy_instrument_claims TO strategy_user;
-- nui_logs ring-buffer trim fires every 100 log writes (client.py:892-902).
GRANT DELETE ON nui_logs TO strategy_user;

-- ── marketdata_writer (binance-data-updater) ─────────────────────────────────
-- fetch_listing_dates upserts listing_date: ON CONFLICT DO UPDATE (pg_sync.py:289).
GRANT UPDATE ON instruments TO marketdata_writer;
-- initial_historical_backfill sentinel: SELECT every startup + INSERT/UPDATE on
-- a fresh/empty deploy (initial_historical_backfill.py:190,212-248).
GRANT SELECT, INSERT, UPDATE ON initial_backfill_log TO marketdata_writer;

-- ── relay_rw (NEW — telegram-relay) ──────────────────────────────────────────
-- Purpose-built least-privilege role: scoped reads + the tables the relay
-- writes. LOGIN + password are set by provision-db-credentials.sh (not here).
DO $do$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'relay_rw') THEN
    CREATE ROLE relay_rw NOLOGIN;
  END IF;
END
$do$;
GRANT CONNECT ON DATABASE nt_trading TO relay_rw;
GRANT USAGE ON SCHEMA public TO relay_rw;
-- Reads (exactly the tables the relay SELECTs — pg_live_trades/queries/
-- data_staleness_poller/bot_handler/commands_writer). nui_commands is needed
-- because commands_writer.py uses INSERT ... RETURNING id for audit linkage.
GRANT SELECT ON
  live_trades, equity_snapshots, strategies, metadata, candles, candles_5m,
  market_caps, funding_rates, pair_locks, relay_state, nui_audit_log,
  nui_commands
  TO relay_rw;
-- Writes (commands_writer.py: nui_commands/nui_audit_log/events/
-- notification_events INSERT; relay_state INSERT + UPDATE via ON CONFLICT;
-- kill_switch_daemon.py persists loss-guard watermarks in metadata via
-- INSERT ... ON CONFLICT DO UPDATE).
GRANT INSERT ON nui_commands, nui_audit_log, events, notification_events, relay_state TO relay_rw;
GRANT UPDATE ON relay_state TO relay_rw;
GRANT INSERT ON metadata TO relay_rw;
GRANT UPDATE ON metadata TO relay_rw;
-- Terminal kill/rearm is serialized directly against the durable latch:
-- reads gate auto-remediation, INSERT establishes the first latch, and UPDATE
-- advances its versioned state. DELETE remains deliberately unavailable.
GRANT SELECT, INSERT, UPDATE ON strategy_terminal_kill_latch TO relay_rw;
-- Restart baseline evidence follows the same direct state-machine pattern:
-- relay creates the UUID-keyed event and advances lifecycle state; DELETE is
-- reserved for the guarded migration rollback path and is not granted here.
GRANT SELECT, INSERT, UPDATE ON strategy_restart_drawdown_events TO relay_rw;
-- BIGSERIAL id sequences for the four INSERT tables (relay_state has a TEXT PK).
GRANT USAGE ON SEQUENCE
  nui_commands_id_seq, nui_audit_log_id_seq, notification_events_id_seq, events_id_seq
  TO relay_rw;

-- ── Phase-1 accounting observation roles ───────────────────────────────────
-- Revision 011 owns role/object creation.  This window workflow deliberately
-- owns the service-facing memberships and the relay's named read grants so it
-- remains the one authorization top-up workflow used by operators.
DO $do$
BEGIN
  IF (
    SELECT count(*) FROM pg_roles
     WHERE rolname IN (
       'accounting_ingest', 'accounting_reader',
       'accounting_coordinator', 'accounting_manager'
     )
  ) <> 4 THEN
    RAISE EXCEPTION
      'accounting observation roles are absent; apply Alembic revision 011 first';
  END IF;
END
$do$;
GRANT accounting_ingest TO accounting_coordinator;
GRANT accounting_reader TO accounting_coordinator;
REVOKE accounting_reader FROM accounting_manager;
GRANT CONNECT ON DATABASE nt_trading TO accounting_coordinator, accounting_manager;
GRANT USAGE ON SCHEMA public TO accounting_coordinator, accounting_manager;
-- component_state is retained in the existing unified event log. Its category
-- is intentionally silent at the table trigger, so the coordinator inserts one
-- audit row and explicitly emits one nautilus_events notification. A separate
-- no-login capability keeps these existing-schema grants narrow and allows
-- revision 011's empty-evidence downgrade to drop its service roles cleanly.
DO $do$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname = 'accounting_component_state_writer'
  ) THEN
    CREATE ROLE accounting_component_state_writer
      NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
END
$do$;
GRANT INSERT ON events TO accounting_component_state_writer;
GRANT USAGE ON SEQUENCE events_id_seq TO accounting_component_state_writer;
GRANT accounting_component_state_writer TO accounting_coordinator;
GRANT SELECT ON
  accounting_pools, accounting_epochs, venue_account_snapshots,
  venue_account_events, accounting_ingestion_watermarks
  TO relay_rw;

-- ── Phase-2 accounting control capability ─────────────────────────────────
-- Revision 012 creates the no-login capability and owns all object grants.
-- This workflow only restores the intended manager membership. Manager and
-- relay receive no raw journal/posting/reconciliation table access here;
-- later read APIs expose approved projections through protected functions.
DO $do$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname = 'accounting_reset_intent'
  ) THEN
    RAISE EXCEPTION
      'accounting reset-intent capability is absent; apply Alembic revision 012 first';
  END IF;
END
$do$;
GRANT accounting_reset_intent TO accounting_manager;
REVOKE ALL ON FUNCTION public.set_accounting_metadata(text,text,timestamptz)
  FROM accounting_ingest, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.set_accounting_risk_timezone(text,text,jsonb)
  TO accounting_reset_intent;
GRANT EXECUTE ON FUNCTION public.initialize_accounting_risk_timezone(text)
  TO accounting_coordinator;

-- ── Phase-3 strategy accounting schema/core capability boundary ──────────
-- Revision 014 owns the protected objects and column-scoped lifecycle grant.
-- This operator workflow reapplies the negative grants so role drift cannot
-- restore the init-era broad UPDATE privilege on order_events.
DO $do$
BEGIN
  IF to_regclass('public.strategy_capital_allocations') IS NULL
     OR to_regclass('public.strategy_inventory_lots') IS NULL
     OR NOT EXISTS (
       SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'order_events'
          AND column_name = 'request_id'
     ) THEN
    RAISE EXCEPTION
      'strategy accounting schema is absent; apply Alembic revision 014 first';
  END IF;
END
$do$;
REVOKE ALL ON strategy_capital_allocations FROM strategy_user;
REVOKE ALL ON strategy_inventory_lots FROM strategy_user;
REVOKE UPDATE ON order_events FROM strategy_user;
-- The accounting coordinator resolves signed venue fills to the immutable
-- ENTRY_INTENT owner recorded in order_events.  Keep this operational read
-- direct and coordinator-only: do not broaden accounting_reader, manager, or
-- relay access, and do not grant any order_events mutation capability.
GRANT SELECT ON order_events TO accounting_coordinator;
-- Existing wildcard and exact-side claims share this one canonical registry.
GRANT SELECT ON strategy_instrument_claims TO strategy_user;
-- The strategy wallet projection is the only Phase-3 financial read surface.
-- Reapply its deny-by-default contract after relay role provisioning so a
-- post-migration bootstrap cannot inherit broad function execution.
REVOKE ALL ON FUNCTION public.strategy_capital_pnl_summary(text,date,text,boolean)
  FROM PUBLIC, strategy_user, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.strategy_capital_pnl_summary(text,date,text,boolean)
  TO accounting_manager, relay_rw;
-- Reset intent may only invoke the fixed-opening Phase-4 wrapper. Reapply all
-- denials so a post-migration grant repair cannot reopen either legacy path.
REVOKE EXECUTE ON FUNCTION public.activate_accounting_reset(
  uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
  numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb
) FROM accounting_reset_intent;
REVOKE EXECUTE ON FUNCTION public.activate_accounting_reset(
  uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
  numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) FROM accounting_reset_intent;
GRANT EXECUTE ON FUNCTION public.activate_fixed_accounting_reset(
  uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
  numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) TO accounting_reset_intent;
GRANT EXECUTE ON FUNCTION public.create_fixed_accounting_reset_preview(
  uuid,text,text,text,text,timestamptz,jsonb
) TO accounting_manager;

-- ── Phase-4 fixed-capital reservation capabilities ───────────────────────
DO $do$
BEGIN
  IF to_regclass('public.capital_reservations') IS NULL
     OR to_regclass('public.symbol_risk_configuration_leases') IS NULL
     OR NOT EXISTS (
       SELECT 1 FROM information_schema.columns
        WHERE table_schema='public' AND table_name='strategy_capital_allocations'
          AND column_name='allocation_basis'
     ) THEN
    RAISE EXCEPTION
      'fixed-capital reservation schema is absent; apply Alembic revision 016 first';
  END IF;
END
$do$;
REVOKE ALL ON capital_reservations FROM strategy_user;
REVOKE ALL ON capital_reservations FROM accounting_manager;
REVOKE ALL ON symbol_risk_configuration_leases FROM strategy_user;
REVOKE ALL ON symbol_risk_configuration_leases FROM accounting_manager;
GRANT EXECUTE ON FUNCTION public.evaluate_strategy_capital_reservation(
  text,text,text,text,text,text,text
)
  TO strategy_user;
GRANT EXECUTE ON FUNCTION public.reserve_strategy_capital(
  text,text,text,text,text,text,text,timestamptz
) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.mark_strategy_reservation_submitting(uuid,text),
  public.activate_strategy_instrument_claim(uuid,text),
  public.mark_strategy_reservation_submitted(uuid,text,text),
  public.consume_strategy_reservation(uuid,text,text,numeric,timestamptz),
  public.amend_strategy_reservation(uuid,numeric,numeric,timestamptz),
  public.expire_strategy_reservations(text),
  public.begin_strategy_instrument_claim_release(uuid),
  public.authorize_symbol_risk_configuration(uuid,text,text,text,text,timestamptz)
TO strategy_user;
GRANT EXECUTE ON FUNCTION public.validate_symbol_risk_configuration_mutation(
  uuid,bigint,text,text,text,jsonb,bigint
) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.complete_symbol_risk_configuration(
  uuid,bigint,text,text,text,numeric,text,timestamptz
) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.release_proven_unsubmitted_strategy_reservation(uuid)
TO strategy_user;
GRANT EXECUTE ON FUNCTION public.record_strategy_reservation_lifecycle_event(uuid,jsonb)
TO strategy_user;
GRANT EXECUTE ON FUNCTION public.reflect_strategy_reservation_from_reconciliation(uuid)
TO accounting_ingest, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.finalize_strategy_reservation_terminal(uuid)
TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.release_spot_buy_commitments_from_reduction(uuid,uuid,bigint)
TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.read_capital_reservation_reconciliation_candidates(uuid,uuid)
TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.expire_symbol_risk_configuration_leases(text)
TO accounting_coordinator;
REVOKE EXECUTE ON FUNCTION public.expire_symbol_risk_configuration_leases(text)
FROM strategy_user, accounting_manager, accounting_ingest;
GRANT EXECUTE ON FUNCTION public.release_symbol_risk_configuration(uuid,bigint,timestamptz)
TO accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.read_symbol_risk_configuration_release_candidates(
  uuid,uuid,timestamptz)
TO accounting_coordinator;
REVOKE EXECUTE ON FUNCTION public.reflect_strategy_reservation_from_reconciliation(uuid),
  public.finalize_strategy_reservation_terminal(uuid),
  public.expire_symbol_risk_configuration_leases(text),
  public.read_capital_reservation_reconciliation_candidates(uuid,uuid)
FROM strategy_user, accounting_manager;
REVOKE EXECUTE ON FUNCTION
  public.release_spot_buy_commitments_from_reduction(uuid,uuid,bigint)
FROM strategy_user, accounting_manager;
REVOKE EXECUTE ON FUNCTION public.release_symbol_risk_configuration(uuid,bigint,timestamptz)
FROM strategy_user, accounting_manager;
REVOKE EXECUTE ON FUNCTION public.read_symbol_risk_configuration_release_candidates(
  uuid,uuid,timestamptz)
FROM strategy_user, accounting_manager, accounting_ingest;
REVOKE EXECUTE ON FUNCTION public.release_strategy_reservation(uuid,timestamptz,text)
FROM strategy_user;
REVOKE EXECUTE ON FUNCTION
  public.finalize_strategy_instrument_claim_release(uuid,timestamptz,text),
  public.recover_strategy_instrument_claim(uuid,text,timestamptz,text)
FROM strategy_user;
REVOKE ALL ON FUNCTION public._strategy_claim_release_projection(uuid,uuid)
FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator,
  accounting_ingest, accounting_reader;
GRANT EXECUTE ON FUNCTION public.read_strategy_reservation_bootstrap(text,text)
TO strategy_user;
GRANT EXECUTE ON FUNCTION public.read_capital_reservation_health(uuid)
TO accounting_manager, relay_rw;
GRANT EXECUTE ON FUNCTION public.read_accounting_manager_health()
TO relay_rw;
GRANT EXECUTE ON FUNCTION public.recover_orphaned_capital_reservation(
  uuid,uuid,text,text
) TO accounting_manager;
GRANT EXECUTE ON FUNCTION public.create_capital_adjustment_preview(
  uuid,text,text,jsonb,text,timestamptz
) TO accounting_manager;
GRANT EXECUTE ON FUNCTION public.execute_capital_adjustment(
  uuid,uuid,text,text,text,jsonb
) TO accounting_manager;
GRANT EXECUTE ON FUNCTION public.fail_capital_adjustment_preview(
  uuid,uuid,text,text,text
) TO accounting_manager;
GRANT EXECUTE ON FUNCTION public.read_capital_adjustment_preview(uuid)
  TO accounting_manager;
GRANT EXECUTE ON FUNCTION public.recover_symbol_risk_configuration(
  uuid,bigint,timestamptz,text
) TO accounting_manager;

COMMIT;
