"""019 — bound Futures source settlement and ingestion-watermark authority."""
from __future__ import annotations

from alembic import op


revision = "019_accounting_source_settlement"
down_revision = "018_epoch_owned_progress"
branch_labels = None
depends_on = None


# Static public/private lifecycle markers locked before behavioral TDD.  These
# are intentionally data, not executable SQL; upgrade/downgrade stay fail-closed
# until the corresponding disposable-PostgreSQL REDs exist.
CONTRACT_MARKERS = (
    "record_spot_account_reconciliation_run",
    "record_futures_account_reconciliation_with_settlement",
    "advance_accounting_ingestion_watermark",
    "_effective_futures_source_settlement_state_019",
    "materialize_futures_source_settlement_expiry",
    "SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE INSERT,UPDATE,DELETE ON public.accounting_ingestion_watermarks",
    "_record_account_reconciliation_run_019_legacy_inner",
    "read_accounting_pool_reconciliation",
    "read_capital_reservation_health",
    "read_strategy_capital_snapshot",
    "RESTORE_PRE_019_DEFINITIONS_OWNERS_ACLS",
    "REFUSE_DOWNGRADE_WITH_SETTLEMENT_EVIDENCE",
    "record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) RETURNS uuid",
    "record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) RETURNS TABLE(reconciliation_run_id uuid,effective_status text,settlement_window_id uuid,first_seen_at timestamptz,deadline_at timestamptz,effective_expired boolean,block_reason text,entry_authorization_enabled boolean,expected_amount numeric,observed_amount numeric,difference numeric,expected_margin numeric,observed_margin numeric,margin_difference numeric,evidence_watermark text)",
    "advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) RETURNS TABLE(cursor_event_time timestamptz,cursor_venue_identity text,overlap_boundary timestamptz,last_successful_fetch timestamptz,coordinator_revision text)",
    "materialize_futures_source_settlement_expiry(uuid,uuid) RETURNS TABLE(reconciliation_run_id uuid,effective_status text,settlement_window_id uuid,deadline_at timestamptz,block_reason text)",
    "_effective_futures_source_settlement_state_019(uuid,uuid) RETURNS TABLE(effective_status text,settlement_window_id uuid,first_seen_at timestamptz,deadline_at timestamptz,effective_expired boolean,block_reason text)",
    "_record_account_reconciliation_run_019_legacy_inner(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) RETURNS uuid",
    "REVOKE EXECUTE ON FUNCTION public._record_account_reconciliation_run_019_legacy_inner(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "ALTER FUNCTION public._effective_futures_source_settlement_state_019(uuid,uuid) OWNER TO accounting_owner",
    "REVOKE ALL ON FUNCTION public._effective_futures_source_settlement_state_019(uuid,uuid) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "REVOKE INSERT,UPDATE,DELETE ON public.accounting_ingestion_watermarks FROM accounting_ingest",
    "GRANT SELECT ON public.accounting_ingestion_watermarks TO accounting_ingest",
    "read_accounting_pool_reconciliation(uuid) RETURNS jsonb OWNER accounting_owner EXECUTE accounting_reset_intent",
    "read_capital_reservation_health(uuid) RETURNS jsonb OWNER accounting_owner EXECUTE accounting_manager,relay_rw",
    "read_strategy_capital_snapshot(text,text) RETURNS TABLE(pool_key text,epoch_id uuid,epoch_state text,pool_eligibility text,allocation_version bigint,allocation_config_hash text,activation_state text,allocation_pct numeric,opening_allocation numeric,approved_capital_transfers numeric,frozen_allocated_budget numeric,allocation_basis text,capital_adjustment_version bigint,capital_adjustment_hash text,realized_wallet numeric,held_quantity numeric,committed_quantity numeric,physical_headroom numeric,max_deployable numeric,source_fresh_at timestamptz,block_reason text) OWNER accounting_owner EXECUTE strategy_user",
    "DOWNGRADE RESTORE record_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) OWNER accounting_owner EXECUTE accounting_ingest",
    "DOWNGRADE RESTORE GRANT SELECT,INSERT,UPDATE ON public.accounting_ingestion_watermarks TO accounting_ingest",
    "DOWNGRADE RESTORE EXACT READER DEFINITIONS OWNERS ACLS BEFORE DROPPING EFFECTIVE HELPER",
    "record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE ALL ON FUNCTION public.record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "GRANT EXECUTE ON FUNCTION public.record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) TO accounting_ingest",
    "record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE ALL ON FUNCTION public.record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "GRANT EXECUTE ON FUNCTION public.record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) TO accounting_ingest",
    "advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE ALL ON FUNCTION public.advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "GRANT EXECUTE ON FUNCTION public.advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) TO accounting_ingest",
    "materialize_futures_source_settlement_expiry(uuid,uuid) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE ALL ON FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "GRANT EXECUTE ON FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid) TO accounting_ingest",
    "_effective_futures_source_settlement_state_019(uuid,uuid) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
)


_WATERMARK_WRITER = r"""
CREATE OR REPLACE FUNCTION public.advance_accounting_ingestion_watermark(
 p_pool_id uuid,p_epoch_id uuid,p_source_endpoint text,
 p_cursor_event_time timestamptz,p_overlap_boundary timestamptz,
 p_coordinator_revision text)
RETURNS TABLE(cursor_event_time timestamptz,cursor_venue_identity text,
 overlap_boundary timestamptz,last_successful_fetch timestamptz,
 coordinator_revision text)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE
 domain_pool public.accounting_pools%ROWTYPE;
 domain_epoch public.accounting_epochs%ROWTYPE;
 current_watermark public.accounting_ingestion_watermarks%ROWTYPE;
 server_now timestamptz;
 bounded_identity text;
 trade_symbol text;
BEGIN
 IF p_pool_id IS NULL OR p_epoch_id IS NULL OR p_source_endpoint IS NULL THEN
  RAISE EXCEPTION 'watermark pool, epoch, and endpoint are required'
   USING ERRCODE='23502';
 END IF;

 -- This existing helper validates the pair, then takes the shared transaction
 -- advisory lock before this function accesses the watermark row.
 PERFORM public.lock_accounting_pool_epoch(p_pool_id,p_epoch_id);
 server_now:=clock_timestamp();

 SELECT pool.* INTO domain_pool
 FROM public.accounting_pools pool WHERE pool.id=p_pool_id FOR UPDATE;
 SELECT epoch.* INTO domain_epoch
 FROM public.accounting_epochs epoch
 WHERE epoch.id=p_epoch_id AND epoch.pool_id=p_pool_id FOR UPDATE;
 IF NOT FOUND OR domain_epoch.state='CLOSED' THEN
  RAISE EXCEPTION 'watermark epoch is absent, closed, or outside the pool'
   USING ERRCODE='23503';
 END IF;

 IF domain_pool.pool_kind='FUTURES' THEN
  IF p_source_endpoint IS DISTINCT FROM 'binance_fapi_v1_income' THEN
   RAISE EXCEPTION 'Futures watermark endpoint is outside its pool domain'
    USING ERRCODE='23514';
  END IF;
 ELSIF domain_pool.pool_kind='SPOT' THEN
  IF p_source_endpoint LIKE 'binance_spot:trades:%' THEN
   trade_symbol:=substring(
    p_source_endpoint FROM length('binance_spot:trades:')+1);
   IF trade_symbol!~'^[A-Z0-9]{2,64}$'
    OR pg_catalog.jsonb_typeof(
      domain_epoch.tie_out_evidence->'spot_symbol_registry')<>'array'
    OR NOT EXISTS(
      SELECT 1
      FROM pg_catalog.jsonb_array_elements(
       domain_epoch.tie_out_evidence->'spot_symbol_registry') registry(entry)
      WHERE pg_catalog.jsonb_typeof(entry)='array'
        AND pg_catalog.jsonb_array_length(entry)=3
        AND entry->>0=trade_symbol
    ) THEN
    RAISE EXCEPTION 'Spot trade watermark symbol lacks signed registry authority'
     USING ERRCODE='23514';
   END IF;
  ELSIF p_source_endpoint NOT IN(
   'binance_spot:deposits','binance_spot:withdrawals',
   'binance_spot:transfers:MAIN_UMFUTURE',
   'binance_spot:transfers:UMFUTURE_MAIN') THEN
   RAISE EXCEPTION 'Spot watermark endpoint is outside its pool domain'
    USING ERRCODE='23514';
  END IF;
 ELSE
  RAISE EXCEPTION 'watermark pool kind is unsupported' USING ERRCODE='23514';
 END IF;

 IF p_cursor_event_time IS NULL OR p_overlap_boundary IS NULL
  OR NOT pg_catalog.isfinite(p_cursor_event_time)
  OR NOT pg_catalog.isfinite(p_overlap_boundary)
  OR p_overlap_boundary<domain_epoch.cutoff_at
  OR p_overlap_boundary>p_cursor_event_time
  OR p_cursor_event_time>server_now+interval '1 second' THEN
  RAISE EXCEPTION 'watermark coverage times are invalid'
   USING ERRCODE='22007';
 END IF;
 IF p_coordinator_revision IS NULL
  OR p_coordinator_revision IS DISTINCT FROM pg_catalog.btrim(p_coordinator_revision)
  OR p_coordinator_revision=''
  OR length(p_coordinator_revision)>128 THEN
  RAISE EXCEPTION 'watermark coordinator revision is invalid'
   USING ERRCODE='22023';
 END IF;

 SELECT watermark.* INTO current_watermark
 FROM public.accounting_ingestion_watermarks watermark
 WHERE watermark.pool_id=p_pool_id AND watermark.epoch_id=p_epoch_id
   AND watermark.source_endpoint=p_source_endpoint
 FOR UPDATE;
 IF FOUND AND(
  p_cursor_event_time<current_watermark.cursor_event_time
  OR p_overlap_boundary<current_watermark.overlap_boundary) THEN
  RAISE EXCEPTION 'watermark coverage must not regress' USING ERRCODE='23514';
 END IF;

 IF domain_pool.pool_kind='FUTURES' THEN
  SELECT event.venue_identity INTO bounded_identity
  FROM public.venue_account_events event
  WHERE event.pool_id=p_pool_id AND event.epoch_id=p_epoch_id
    AND event.source_endpoint='binance_fapi_v1_income'
    AND event.event_time<=p_cursor_event_time
  ORDER BY event.event_time DESC,event.venue_identity DESC LIMIT 1;
  bounded_identity:=COALESCE(
   bounded_identity,current_watermark.cursor_venue_identity);
 ELSE
  bounded_identity:=NULL;
 END IF;

 INSERT INTO public.accounting_ingestion_watermarks(
  pool_id,epoch_id,source_endpoint,cursor_event_time,cursor_venue_identity,
  overlap_boundary,last_successful_fetch,coordinator_revision,updated_at)
 VALUES(p_pool_id,p_epoch_id,p_source_endpoint,p_cursor_event_time,
  bounded_identity,p_overlap_boundary,server_now,p_coordinator_revision,server_now)
 ON CONFLICT(pool_id,epoch_id,source_endpoint) DO UPDATE SET
  cursor_event_time=EXCLUDED.cursor_event_time,
  cursor_venue_identity=EXCLUDED.cursor_venue_identity,
  overlap_boundary=EXCLUDED.overlap_boundary,
  last_successful_fetch=EXCLUDED.last_successful_fetch,
  coordinator_revision=EXCLUDED.coordinator_revision,
  updated_at=EXCLUDED.updated_at;

 RETURN QUERY SELECT watermark.cursor_event_time,
  watermark.cursor_venue_identity,watermark.overlap_boundary,
  watermark.last_successful_fetch,watermark.coordinator_revision
 FROM public.accounting_ingestion_watermarks watermark
 WHERE watermark.pool_id=p_pool_id AND watermark.epoch_id=p_epoch_id
  AND watermark.source_endpoint=p_source_endpoint;
END
$function$;
ALTER FUNCTION public.advance_accounting_ingestion_watermark(
 uuid,uuid,text,timestamptz,timestamptz,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.advance_accounting_ingestion_watermark(
 uuid,uuid,text,timestamptz,timestamptz,text)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;
GRANT EXECUTE ON FUNCTION public.advance_accounting_ingestion_watermark(
 uuid,uuid,text,timestamptz,timestamptz,text) TO accounting_ingest;
REVOKE INSERT,UPDATE,DELETE ON public.accounting_ingestion_watermarks
 FROM accounting_ingest;
GRANT SELECT ON public.accounting_ingestion_watermarks TO accounting_ingest;
"""


def upgrade() -> None:
    """Install the first revision-019 protected writer seam."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(_WATERMARK_WRITER)


def downgrade() -> None:
    """Restore the exact pre-019 watermark authority for this partial seam."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        DROP FUNCTION public.advance_accounting_ingestion_watermark(
         uuid,uuid,text,timestamptz,timestamptz,text);
        GRANT SELECT,INSERT,UPDATE ON public.accounting_ingestion_watermarks
         TO accounting_ingest;
        """
    )
