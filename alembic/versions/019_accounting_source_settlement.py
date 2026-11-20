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


_SETTLEMENT_STATE_MACHINE = r"""
ALTER TABLE public.venue_account_snapshots
 ADD CONSTRAINT uq_venue_account_snapshot_id_pool_epoch
 UNIQUE(id,pool_id,epoch_id);
ALTER TABLE public.account_reconciliation_runs
 ADD CONSTRAINT uq_account_reconciliation_id_pool_epoch
 UNIQUE(id,pool_id,epoch_id);

CREATE TABLE public.accounting_source_settlement_windows(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 pool_id uuid NOT NULL,
 epoch_id uuid NOT NULL,
 first_snapshot_id bigint NOT NULL,
 latest_snapshot_id bigint NOT NULL,
 first_seen_at timestamptz NOT NULL,
 deadline_at timestamptz NOT NULL,
 last_seen_at timestamptz NOT NULL,
 first_expected_wallet numeric(38,18) NOT NULL,
 first_observed_wallet numeric(38,18) NOT NULL,
 first_difference numeric(38,18) NOT NULL,
 first_income_covered_through timestamptz NOT NULL,
 first_unrealized_pnl numeric(38,18) NOT NULL,
 first_expected_margin numeric(38,18) NOT NULL,
 first_observed_margin numeric(38,18) NOT NULL,
 first_margin_difference numeric(38,18) NOT NULL,
 first_snapshot_payload_hash text NOT NULL,
 first_journal_state_token text NOT NULL,
 latest_expected_wallet numeric(38,18) NOT NULL,
 latest_observed_wallet numeric(38,18) NOT NULL,
 latest_difference numeric(38,18) NOT NULL,
 latest_income_covered_through timestamptz NOT NULL,
 latest_unrealized_pnl numeric(38,18) NOT NULL,
 latest_expected_margin numeric(38,18) NOT NULL,
 latest_observed_margin numeric(38,18) NOT NULL,
 latest_margin_difference numeric(38,18) NOT NULL,
 latest_snapshot_payload_hash text NOT NULL,
 latest_journal_state_token text NOT NULL,
 state text NOT NULL,
 resolved_at timestamptz,
 terminal_reconciliation_run_id uuid,
 terminal_block_reason text,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CONSTRAINT fk_source_settlement_epoch_pool FOREIGN KEY(epoch_id,pool_id)
  REFERENCES public.accounting_epochs(id,pool_id) ON DELETE RESTRICT,
 CONSTRAINT fk_source_settlement_first_snapshot
  FOREIGN KEY(first_snapshot_id,pool_id,epoch_id)
  REFERENCES public.venue_account_snapshots(id,pool_id,epoch_id) ON DELETE RESTRICT,
 CONSTRAINT fk_source_settlement_latest_snapshot
  FOREIGN KEY(latest_snapshot_id,pool_id,epoch_id)
  REFERENCES public.venue_account_snapshots(id,pool_id,epoch_id) ON DELETE RESTRICT,
 CONSTRAINT fk_source_settlement_terminal_run
  FOREIGN KEY(terminal_reconciliation_run_id,pool_id,epoch_id)
  REFERENCES public.account_reconciliation_runs(id,pool_id,epoch_id)
  ON DELETE RESTRICT,
 CONSTRAINT ck_source_settlement_state CHECK(state IN('PENDING','RESOLVED','EXPIRED')),
 CONSTRAINT ck_source_settlement_times CHECK(
  pg_catalog.isfinite(first_seen_at) AND pg_catalog.isfinite(deadline_at)
  AND pg_catalog.isfinite(last_seen_at) AND deadline_at>=first_seen_at
  AND last_seen_at>=first_seen_at),
 CONSTRAINT ck_source_settlement_amounts_finite CHECK(
  first_expected_wallet NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND first_observed_wallet NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND first_difference NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND first_unrealized_pnl NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND first_expected_margin NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND first_observed_margin NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND first_margin_difference NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND latest_expected_wallet NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND latest_observed_wallet NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND latest_difference NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND latest_unrealized_pnl NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND latest_expected_margin NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND latest_observed_margin NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
  AND latest_margin_difference NOT IN('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)),
 CONSTRAINT ck_source_settlement_evidence_identity CHECK(
  length(trim(first_snapshot_payload_hash))>0
  AND length(trim(first_journal_state_token))>0
  AND length(trim(latest_snapshot_payload_hash))>0
  AND length(trim(latest_journal_state_token))>0),
 CONSTRAINT ck_source_settlement_terminal CHECK(
  (state='PENDING' AND resolved_at IS NULL
   AND terminal_reconciliation_run_id IS NULL AND terminal_block_reason IS NULL)
  OR (state='RESOLVED' AND resolved_at IS NOT NULL
   AND terminal_reconciliation_run_id IS NOT NULL AND terminal_block_reason IS NULL)
  OR (state='EXPIRED' AND resolved_at IS NOT NULL
   AND terminal_reconciliation_run_id IS NOT NULL
   AND terminal_block_reason IN(
    'source settlement deadline expired',
    'signed margin evidence contradicts wallet state',
    'source settlement evidence regressed'))),
 CONSTRAINT ck_source_settlement_deadline CHECK(
  deadline_at=first_seen_at+interval '180 seconds'
  OR (state='EXPIRED' AND deadline_at=first_seen_at
   AND terminal_block_reason='signed margin evidence contradicts wallet state'))
);
CREATE UNIQUE INDEX uq_source_settlement_open_pool_epoch
 ON public.accounting_source_settlement_windows(pool_id,epoch_id)
 WHERE state='PENDING';
ALTER TABLE public.accounting_source_settlement_windows OWNER TO accounting_owner;
REVOKE ALL ON TABLE public.accounting_source_settlement_windows
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,
  strategy_user,accounting_reader;

CREATE FUNCTION public.protect_accounting_source_settlement_identity_019()
RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,public,pg_temp
AS $function$
BEGIN
 IF TG_OP='DELETE' THEN
  RAISE EXCEPTION 'source settlement evidence is append-only'
   USING ERRCODE='55000';
 END IF;
 IF NEW.id IS DISTINCT FROM OLD.id
  OR NEW.pool_id IS DISTINCT FROM OLD.pool_id
  OR NEW.epoch_id IS DISTINCT FROM OLD.epoch_id
  OR NEW.first_snapshot_id IS DISTINCT FROM OLD.first_snapshot_id
  OR NEW.first_seen_at IS DISTINCT FROM OLD.first_seen_at
  OR NEW.deadline_at IS DISTINCT FROM OLD.deadline_at
  OR NEW.first_expected_wallet IS DISTINCT FROM OLD.first_expected_wallet
  OR NEW.first_observed_wallet IS DISTINCT FROM OLD.first_observed_wallet
  OR NEW.first_difference IS DISTINCT FROM OLD.first_difference
  OR NEW.first_income_covered_through IS DISTINCT FROM OLD.first_income_covered_through
  OR NEW.first_unrealized_pnl IS DISTINCT FROM OLD.first_unrealized_pnl
  OR NEW.first_expected_margin IS DISTINCT FROM OLD.first_expected_margin
  OR NEW.first_observed_margin IS DISTINCT FROM OLD.first_observed_margin
  OR NEW.first_margin_difference IS DISTINCT FROM OLD.first_margin_difference
  OR NEW.first_snapshot_payload_hash IS DISTINCT FROM OLD.first_snapshot_payload_hash
  OR NEW.first_journal_state_token IS DISTINCT FROM OLD.first_journal_state_token
  OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
  RAISE EXCEPTION 'source settlement first evidence is immutable'
   USING ERRCODE='55000';
 END IF;
 RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_accounting_source_settlement_identity_019()
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_accounting_source_settlement_identity_019()
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,
  strategy_user,accounting_reader;
CREATE TRIGGER trg_protect_accounting_source_settlement_identity_019
BEFORE UPDATE OR DELETE ON public.accounting_source_settlement_windows
FOR EACH ROW EXECUTE FUNCTION
 public.protect_accounting_source_settlement_identity_019();

CREATE FUNCTION public._futures_expected_wallet_019(p_epoch_id uuid)
RETURNS TABLE(expected_wallet numeric,journal_state_token text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
 SELECT epoch.baseline_wallet+COALESCE(SUM(event.amount) FILTER(
          WHERE event.event_type<>'OPENING_ALLOCATION'
            AND event.currency=pool.asset AND event.asset=pool.asset),0),
        encode(digest(convert_to(COALESCE(string_agg(
          event.id::text||':'||event.idempotency_key||':'||event.event_type||':'||
          event.amount::text||':'||COALESCE(event.compensates_event_id::text,'')||':'||
          COALESCE(event.reclassifies_event_id::text,''),
          '|' ORDER BY event.id),'EMPTY'),'UTF8'),'sha256'),'hex')
 FROM public.accounting_epochs epoch
 JOIN public.accounting_pools pool ON pool.id=epoch.pool_id
 LEFT JOIN public.accounting_journal_events event ON event.epoch_id=epoch.id
 WHERE epoch.id=p_epoch_id AND pool.pool_kind='FUTURES'
 GROUP BY epoch.baseline_wallet,pool.asset
$function$;
ALTER FUNCTION public._futures_expected_wallet_019(uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public._futures_expected_wallet_019(uuid)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,
  strategy_user,accounting_reader;

ALTER FUNCTION public.record_account_reconciliation_run(
 uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)
 RENAME TO _record_account_reconciliation_run_019_legacy_inner;
REVOKE ALL ON FUNCTION public._record_account_reconciliation_run_019_legacy_inner(
 uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;

CREATE FUNCTION public.record_spot_account_reconciliation_run(
 p_epoch_id uuid,p_currency text,p_asset text,p_source_snapshot_id bigint,
 p_expected numeric,p_observed numeric,p_source_fresh_at timestamptz,
 p_evidence_watermark text,p_status text,p_entry_authorization_enabled boolean)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE result uuid;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM public.accounting_epochs epoch
  JOIN public.accounting_pools pool ON pool.id=epoch.pool_id
  WHERE epoch.id=p_epoch_id AND pool.pool_kind='SPOT') THEN
  RAISE EXCEPTION 'Spot reconciliation requires a Spot accounting epoch'
   USING ERRCODE='23514';
 END IF;
 SELECT public._record_account_reconciliation_run_019_legacy_inner(
  p_epoch_id,p_currency,p_asset,p_source_snapshot_id,p_expected,p_observed,
  p_source_fresh_at,p_evidence_watermark,p_status,p_entry_authorization_enabled)
 INTO result;
 RETURN result;
END
$function$;
ALTER FUNCTION public.record_spot_account_reconciliation_run(
 uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_spot_account_reconciliation_run(
 uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;
GRANT EXECUTE ON FUNCTION public.record_spot_account_reconciliation_run(
 uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)
 TO accounting_ingest;

CREATE FUNCTION public._effective_futures_source_settlement_state_019(
 p_pool_id uuid,p_epoch_id uuid)
RETURNS TABLE(effective_status text,settlement_window_id uuid,
 first_seen_at timestamptz,deadline_at timestamptz,effective_expired boolean,
 block_reason text)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE pending public.accounting_source_settlement_windows%ROWTYPE;
 latest_run public.account_reconciliation_runs%ROWTYPE;
 terminal_reason text;
 v_now timestamptz;
BEGIN
 v_now:=clock_timestamp();
 SELECT settlement.* INTO pending
 FROM public.accounting_source_settlement_windows settlement
 WHERE settlement.pool_id=p_pool_id AND settlement.epoch_id=p_epoch_id
  AND settlement.state='PENDING'
 ORDER BY settlement.first_seen_at DESC LIMIT 1;
 IF FOUND THEN
  effective_status:=CASE WHEN v_now>=pending.deadline_at
    THEN 'EXPIRED' ELSE 'STALE' END;
  settlement_window_id:=pending.id;
  first_seen_at:=pending.first_seen_at;
  deadline_at:=pending.deadline_at;
  effective_expired:=v_now>=pending.deadline_at;
  block_reason:=CASE WHEN effective_expired
   THEN 'source settlement deadline expired'
   ELSE 'source settlement evidence pending' END;
  RETURN NEXT; RETURN;
 END IF;
 SELECT run.* INTO latest_run FROM public.account_reconciliation_runs run
 WHERE run.pool_id=p_pool_id AND run.epoch_id=p_epoch_id
  AND run.operation_kind='RECONCILIATION'
 ORDER BY run.created_at DESC,run.id DESC LIMIT 1;
 IF NOT FOUND THEN
  effective_status:='RECONSTRUCTING'; effective_expired:=FALSE;
  block_reason:='reconciliation evidence missing'; RETURN NEXT; RETURN;
 END IF;
 SELECT settlement.id,settlement.first_seen_at,settlement.deadline_at,
        settlement.terminal_block_reason
 INTO settlement_window_id,first_seen_at,deadline_at,terminal_reason
 FROM public.accounting_source_settlement_windows settlement
 WHERE settlement.terminal_reconciliation_run_id=latest_run.id LIMIT 1;
 effective_status:=latest_run.status;
 effective_expired:=latest_run.status='BROKEN';
 block_reason:=CASE WHEN latest_run.status='HEALTHY' THEN NULL
  ELSE COALESCE(terminal_reason,'reconciliation is not healthy') END;
 RETURN NEXT;
END
$function$;
ALTER FUNCTION public._effective_futures_source_settlement_state_019(uuid,uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public._effective_futures_source_settlement_state_019(uuid,uuid)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,
  strategy_user,accounting_reader;

CREATE FUNCTION public.materialize_futures_source_settlement_expiry(
 p_pool_id uuid,p_epoch_id uuid)
RETURNS TABLE(reconciliation_run_id uuid,effective_status text,
 settlement_window_id uuid,deadline_at timestamptz,block_reason text)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE
 domain_pool public.accounting_pools%ROWTYPE;
 domain_epoch public.accounting_epochs%ROWTYPE;
 pending public.accounting_source_settlement_windows%ROWTYPE;
 source_snapshot public.venue_account_snapshots%ROWTYPE;
 terminal public.accounting_source_settlement_windows%ROWTYPE;
 v_run uuid;
 latest_run_id uuid;
 v_now timestamptz;
BEGIN
 PERFORM public.lock_accounting_pool_epoch(p_pool_id,p_epoch_id);
 SELECT pool.* INTO domain_pool FROM public.accounting_pools pool
 WHERE pool.id=p_pool_id FOR UPDATE;
 SELECT epoch.* INTO domain_epoch FROM public.accounting_epochs epoch
 WHERE epoch.id=p_epoch_id AND epoch.pool_id=p_pool_id FOR UPDATE;
 IF NOT FOUND OR domain_pool.pool_kind<>'FUTURES' THEN
  RAISE EXCEPTION 'Futures expiry requires a Futures pool and epoch'
   USING ERRCODE='23514';
 END IF;
 SELECT settlement.* INTO pending
 FROM public.accounting_source_settlement_windows settlement
 WHERE settlement.pool_id=p_pool_id AND settlement.epoch_id=p_epoch_id
  AND settlement.state='PENDING' FOR UPDATE;
 v_now:=clock_timestamp();
 IF NOT FOUND THEN
  SELECT run.id INTO latest_run_id
  FROM public.account_reconciliation_runs run
  WHERE run.pool_id=p_pool_id AND run.epoch_id=p_epoch_id
   AND run.operation_kind='RECONCILIATION'
  ORDER BY run.created_at DESC,run.id DESC LIMIT 1;
  SELECT settlement.* INTO terminal
  FROM public.accounting_source_settlement_windows settlement
  WHERE settlement.pool_id=p_pool_id AND settlement.epoch_id=p_epoch_id
   AND settlement.state='EXPIRED'
   AND settlement.terminal_block_reason='source settlement deadline expired'
   AND settlement.terminal_reconciliation_run_id=latest_run_id
  ORDER BY settlement.resolved_at DESC,settlement.id DESC LIMIT 1;
  IF FOUND THEN
   reconciliation_run_id:=terminal.terminal_reconciliation_run_id;
   effective_status:='BROKEN'; settlement_window_id:=terminal.id;
   deadline_at:=terminal.deadline_at;
   block_reason:=terminal.terminal_block_reason;
   RETURN NEXT;
  END IF;
  RETURN;
 END IF;
 settlement_window_id:=pending.id; deadline_at:=pending.deadline_at;
 IF v_now<pending.deadline_at THEN
  effective_status:='STALE';
  block_reason:='source settlement evidence pending';
  RETURN NEXT; RETURN;
 END IF;
 SELECT snapshot.* INTO source_snapshot
 FROM public.venue_account_snapshots snapshot
 WHERE snapshot.id=pending.latest_snapshot_id AND snapshot.pool_id=p_pool_id
  AND snapshot.epoch_id=p_epoch_id FOR UPDATE;
 IF NOT FOUND OR source_snapshot.raw_payload_hash IS DISTINCT FROM
  pending.latest_snapshot_payload_hash THEN
  RAISE EXCEPTION 'settlement expiry snapshot evidence is absent or stale'
   USING ERRCODE='23514';
 END IF;
 SELECT public._record_account_reconciliation_run_019_legacy_inner(
  p_epoch_id,domain_pool.asset,source_snapshot.asset,pending.latest_snapshot_id,
  pending.latest_expected_wallet,pending.latest_observed_wallet,
  source_snapshot.fetched_at,source_snapshot.raw_payload_hash,'BROKEN',FALSE)
 INTO v_run;
 UPDATE public.accounting_source_settlement_windows SET
  state='EXPIRED',resolved_at=v_now,terminal_reconciliation_run_id=v_run,
  terminal_block_reason='source settlement deadline expired',updated_at=v_now
 WHERE id=pending.id;
 reconciliation_run_id:=v_run; effective_status:='BROKEN';
 block_reason:='source settlement deadline expired';
 RETURN NEXT;
END
$function$;
ALTER FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;
GRANT EXECUTE ON FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid)
 TO accounting_ingest;

CREATE FUNCTION public.record_futures_account_reconciliation_with_settlement(
 p_epoch_id uuid,p_currency text,p_asset text,p_source_snapshot_id bigint,
 p_projection_assertion numeric,p_source_fresh_at timestamptz,
 p_income_covered_through timestamptz,p_requested_authorization boolean)
RETURNS TABLE(reconciliation_run_id uuid,effective_status text,
 settlement_window_id uuid,first_seen_at timestamptz,deadline_at timestamptz,
 effective_expired boolean,block_reason text,entry_authorization_enabled boolean,
 expected_amount numeric,observed_amount numeric,difference numeric,
 expected_margin numeric,observed_margin numeric,margin_difference numeric,
 evidence_watermark text)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE
 domain_pool public.accounting_pools%ROWTYPE;
 domain_epoch public.accounting_epochs%ROWTYPE;
 source_watermark public.accounting_ingestion_watermarks%ROWTYPE;
 source_snapshot public.venue_account_snapshots%ROWTYPE;
 terminal_anchor_snapshot public.venue_account_snapshots%ROWTYPE;
 terminal_decision_snapshot public.venue_account_snapshots%ROWTYPE;
 pending public.accounting_source_settlement_windows%ROWTYPE;
 replay_window public.accounting_source_settlement_windows%ROWTYPE;
 latest_decision public.account_reconciliation_runs%ROWTYPE;
 terminal_decision public.account_reconciliation_runs%ROWTYPE;
 v_expected numeric; v_observed numeric; v_difference numeric;
 v_expected_margin numeric; v_observed_margin numeric; v_margin_difference numeric;
 v_journal_token text; v_now timestamptz; v_status text; v_reason text;
 v_authorize boolean; v_window_id uuid; v_first timestamptz; v_deadline timestamptz;
 v_expired boolean:=FALSE; v_contradiction boolean; v_regression boolean:=FALSE;
 v_has_pending boolean:=FALSE; v_has_terminal_floor boolean:=FALSE;
 v_pool_id uuid;
 v_run uuid;
BEGIN
 SELECT epoch.pool_id INTO v_pool_id FROM public.accounting_epochs epoch
 WHERE epoch.id=p_epoch_id;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'Futures reconciliation requires a Futures accounting epoch'
   USING ERRCODE='23514';
 END IF;
 PERFORM public.lock_accounting_pool_epoch(v_pool_id,p_epoch_id);
 SELECT pool.* INTO domain_pool FROM public.accounting_pools pool
 WHERE pool.id=v_pool_id FOR UPDATE;
 IF NOT FOUND OR domain_pool.pool_kind<>'FUTURES' THEN
  RAISE EXCEPTION 'Futures reconciliation requires a Futures accounting epoch'
   USING ERRCODE='23514';
 END IF;
 SELECT epoch.* INTO domain_epoch FROM public.accounting_epochs epoch
 WHERE epoch.id=p_epoch_id AND epoch.pool_id=domain_pool.id FOR UPDATE;
 SELECT watermark.* INTO source_watermark
 FROM public.accounting_ingestion_watermarks watermark
 WHERE watermark.pool_id=domain_pool.id AND watermark.epoch_id=p_epoch_id
  AND watermark.source_endpoint='binance_fapi_v1_income' FOR UPDATE;
 IF NOT FOUND OR source_watermark.cursor_event_time IS DISTINCT FROM
  p_income_covered_through THEN
  RAISE EXCEPTION 'Futures income watermark assertion is stale'
   USING ERRCODE='23514';
 END IF;
 SELECT snapshot.* INTO source_snapshot FROM public.venue_account_snapshots snapshot
 WHERE snapshot.id=p_source_snapshot_id AND snapshot.pool_id=domain_pool.id
  AND snapshot.epoch_id=p_epoch_id AND snapshot.asset=p_asset FOR UPDATE;
 IF NOT FOUND OR source_snapshot.fetched_at IS DISTINCT FROM p_source_fresh_at
  OR p_currency IS DISTINCT FROM domain_pool.asset
  OR source_snapshot.wallet_balance IS NULL
  OR source_snapshot.total_unrealized_profit IS NULL
  OR source_snapshot.total_margin_balance IS NULL THEN
  RAISE EXCEPTION 'Futures snapshot assertion is absent or stale'
   USING ERRCODE='23514';
 END IF;
 SELECT projection.expected_wallet,projection.journal_state_token
 INTO v_expected,v_journal_token
 FROM public._futures_expected_wallet_019(p_epoch_id) projection;
 IF v_expected IS NULL OR p_projection_assertion IS DISTINCT FROM v_expected THEN
  RAISE EXCEPTION 'Futures expected-wallet assertion is stale'
   USING ERRCODE='23514';
 END IF;
 v_observed:=source_snapshot.wallet_balance;
 v_difference:=v_observed-v_expected;
 v_expected_margin:=v_expected+source_snapshot.total_unrealized_profit;
 v_observed_margin:=source_snapshot.total_margin_balance;
 v_margin_difference:=v_observed_margin-v_expected_margin;
 evidence_watermark:=source_snapshot.raw_payload_hash;
 v_contradiction:=source_snapshot.freshness_state<>'FRESH'
  OR v_observed_margin IS DISTINCT FROM
     v_observed+source_snapshot.total_unrealized_profit
  OR v_difference IS DISTINCT FROM v_margin_difference
  OR ((v_difference=0) IS DISTINCT FROM (v_margin_difference=0));
 SELECT settlement.* INTO pending
 FROM public.accounting_source_settlement_windows settlement
 WHERE settlement.pool_id=domain_pool.id AND settlement.epoch_id=p_epoch_id
  AND settlement.state='PENDING' FOR UPDATE;
 v_has_pending:=FOUND;
 v_now:=clock_timestamp();
 -- Snapshot time and income coverage are the monotonic settlement evidence.
 IF v_has_pending THEN
  v_regression:=source_snapshot.fetched_at<(
    SELECT snapshot.fetched_at FROM public.venue_account_snapshots snapshot
    WHERE snapshot.id=pending.latest_snapshot_id)
    OR source_watermark.cursor_event_time<pending.latest_income_covered_through;
 END IF;

 -- A terminal BROKEN run owns a monotonic source-evidence floor until a
 -- genuinely newer snapshot or income cursor arrives.  A different payload
 -- does not make older evidence new, and journal reclassification alone must
 -- not reopen a bounded source-settlement interval.
 IF NOT v_has_pending THEN
  SELECT run.* INTO terminal_decision
  FROM public.account_reconciliation_runs run
  WHERE run.pool_id=domain_pool.id AND run.epoch_id=p_epoch_id
   AND run.operation_kind='RECONCILIATION'
  ORDER BY run.created_at DESC,run.id DESC LIMIT 1;
  IF FOUND
   AND terminal_decision.status='BROKEN'
   AND NOT terminal_decision.entry_authorization_enabled THEN
   SELECT settlement.* INTO replay_window
   FROM public.accounting_source_settlement_windows settlement
   WHERE settlement.terminal_reconciliation_run_id=terminal_decision.id
    AND settlement.state='EXPIRED'
   LIMIT 1 FOR UPDATE;
   IF FOUND THEN
    SELECT snapshot.* INTO terminal_anchor_snapshot
    FROM public.venue_account_snapshots snapshot
    WHERE snapshot.id=replay_window.latest_snapshot_id
     AND snapshot.pool_id=domain_pool.id AND snapshot.epoch_id=p_epoch_id;
    IF FOUND THEN
     SELECT snapshot.* INTO terminal_decision_snapshot
     FROM public.venue_account_snapshots snapshot
     WHERE snapshot.id=terminal_decision.source_snapshot_id
      AND snapshot.pool_id=domain_pool.id AND snapshot.epoch_id=p_epoch_id;
     v_has_terminal_floor:=FOUND;
    END IF;
   END IF;
   IF v_has_terminal_floor AND (
    source_snapshot.fetched_at<terminal_anchor_snapshot.fetched_at
    OR source_watermark.cursor_event_time<
       replay_window.latest_income_covered_through
    OR (source_snapshot.fetched_at=terminal_anchor_snapshot.fetched_at
        AND source_watermark.cursor_event_time=
            replay_window.latest_income_covered_through)
   ) THEN
    reconciliation_run_id:=terminal_decision.id; effective_status:='BROKEN';
    settlement_window_id:=replay_window.id;
    first_seen_at:=replay_window.first_seen_at;
    deadline_at:=replay_window.deadline_at; effective_expired:=TRUE;
    block_reason:=replay_window.terminal_block_reason;
    entry_authorization_enabled:=FALSE;
    expected_amount:=terminal_decision.expected_amount;
    observed_amount:=terminal_decision.observed_amount;
    difference:=observed_amount-expected_amount;
    expected_margin:=expected_amount+
      terminal_decision_snapshot.total_unrealized_profit;
    observed_margin:=terminal_decision_snapshot.total_margin_balance;
    margin_difference:=observed_margin-expected_margin;
    evidence_watermark:=terminal_decision.evidence_watermark;
    RETURN NEXT; RETURN;
   END IF;
  END IF;
 END IF;

 IF v_has_pending AND v_now>=pending.deadline_at THEN
  v_status:='BROKEN'; v_reason:='source settlement deadline expired';
  v_authorize:=FALSE; v_expired:=TRUE;
 ELSIF NOT v_contradiction AND v_difference=0 AND v_margin_difference=0 THEN
  v_status:='HEALTHY'; v_reason:=NULL;
  v_authorize:=COALESCE(p_requested_authorization,FALSE)
   AND domain_epoch.state='ACTIVE' AND domain_pool.eligibility_state='ELIGIBLE';
 ELSIF v_contradiction THEN
  v_status:='BROKEN'; v_reason:='signed margin evidence contradicts wallet state';
  v_authorize:=FALSE; v_expired:=TRUE;
 ELSIF v_has_pending AND v_regression THEN
  v_status:='BROKEN';
  v_reason:='source settlement evidence regressed';
  v_authorize:=FALSE; v_expired:=TRUE;
 ELSE
  v_status:='STALE'; v_reason:='source settlement evidence pending';
  v_authorize:=FALSE;
 END IF;

 SELECT run.* INTO latest_decision
 FROM public.account_reconciliation_runs run
 WHERE run.pool_id=domain_pool.id AND run.epoch_id=p_epoch_id
  AND run.operation_kind='RECONCILIATION'
 ORDER BY run.created_at DESC,run.id DESC LIMIT 1;
 IF FOUND
  AND latest_decision.source_snapshot_id=p_source_snapshot_id
  AND latest_decision.expected_amount=v_expected
  AND latest_decision.observed_amount=v_observed
  AND latest_decision.source_fresh_at=source_snapshot.fetched_at
  AND latest_decision.evidence_watermark=source_snapshot.raw_payload_hash
  AND latest_decision.status=v_status
  AND latest_decision.entry_authorization_enabled=v_authorize
  AND (v_status<>'STALE' OR (v_has_pending
   AND pending.latest_snapshot_id=p_source_snapshot_id
   AND pending.latest_expected_wallet=v_expected
   AND pending.latest_observed_wallet=v_observed
   AND pending.latest_difference=v_difference
   AND pending.latest_income_covered_through=source_watermark.cursor_event_time
   AND pending.latest_unrealized_pnl=source_snapshot.total_unrealized_profit
   AND pending.latest_expected_margin=v_expected_margin
   AND pending.latest_observed_margin=v_observed_margin
   AND pending.latest_margin_difference=v_margin_difference
   AND pending.latest_snapshot_payload_hash=source_snapshot.raw_payload_hash
   AND pending.latest_journal_state_token=v_journal_token)) THEN
  SELECT settlement.* INTO replay_window
  FROM public.accounting_source_settlement_windows settlement
  WHERE settlement.terminal_reconciliation_run_id=latest_decision.id LIMIT 1;
  v_run:=latest_decision.id;
  reconciliation_run_id:=v_run; effective_status:=v_status;
  settlement_window_id:=CASE WHEN v_has_pending THEN pending.id
    ELSE replay_window.id END;
  first_seen_at:=CASE WHEN v_has_pending THEN pending.first_seen_at
    ELSE replay_window.first_seen_at END;
  deadline_at:=CASE WHEN v_has_pending THEN pending.deadline_at
    ELSE replay_window.deadline_at END;
  effective_expired:=v_status='BROKEN'; block_reason:=v_reason;
  entry_authorization_enabled:=v_authorize; expected_amount:=v_expected;
  observed_amount:=v_observed; difference:=v_difference;
  expected_margin:=v_expected_margin; observed_margin:=v_observed_margin;
  margin_difference:=v_margin_difference;
  RETURN NEXT; RETURN;
 END IF;

 SELECT public._record_account_reconciliation_run_019_legacy_inner(
  p_epoch_id,p_currency,p_asset,p_source_snapshot_id,v_expected,v_observed,
  source_snapshot.fetched_at,source_snapshot.raw_payload_hash,v_status,v_authorize)
 INTO v_run;

 IF v_status='STALE' AND NOT v_has_pending THEN
  INSERT INTO public.accounting_source_settlement_windows(
   pool_id,epoch_id,first_snapshot_id,latest_snapshot_id,first_seen_at,
   deadline_at,last_seen_at,first_expected_wallet,first_observed_wallet,
   first_difference,first_income_covered_through,first_unrealized_pnl,
   first_expected_margin,first_observed_margin,first_margin_difference,
   first_snapshot_payload_hash,first_journal_state_token,
   latest_expected_wallet,latest_observed_wallet,latest_difference,
   latest_income_covered_through,latest_unrealized_pnl,latest_expected_margin,
   latest_observed_margin,latest_margin_difference,latest_snapshot_payload_hash,
   latest_journal_state_token,state)
  VALUES(domain_pool.id,p_epoch_id,p_source_snapshot_id,p_source_snapshot_id,
   v_now,v_now+interval '180 seconds',v_now,v_expected,v_observed,v_difference,
   source_watermark.cursor_event_time,source_snapshot.total_unrealized_profit,
   v_expected_margin,v_observed_margin,v_margin_difference,
   source_snapshot.raw_payload_hash,v_journal_token,v_expected,v_observed,
   v_difference,source_watermark.cursor_event_time,
   source_snapshot.total_unrealized_profit,v_expected_margin,v_observed_margin,
   v_margin_difference,source_snapshot.raw_payload_hash,v_journal_token,'PENDING')
  RETURNING id,accounting_source_settlement_windows.first_seen_at,
   accounting_source_settlement_windows.deadline_at
  INTO v_window_id,v_first,v_deadline;
 ELSIF v_has_pending THEN
  v_window_id:=pending.id; v_first:=pending.first_seen_at;
  v_deadline:=pending.deadline_at;
  IF NOT v_regression THEN
   UPDATE public.accounting_source_settlement_windows SET
   latest_snapshot_id=p_source_snapshot_id,last_seen_at=v_now,
   latest_expected_wallet=v_expected,latest_observed_wallet=v_observed,
   latest_difference=v_difference,
   latest_income_covered_through=source_watermark.cursor_event_time,
   latest_unrealized_pnl=source_snapshot.total_unrealized_profit,
   latest_expected_margin=v_expected_margin,latest_observed_margin=v_observed_margin,
   latest_margin_difference=v_margin_difference,
   latest_snapshot_payload_hash=source_snapshot.raw_payload_hash,
    latest_journal_state_token=v_journal_token,updated_at=v_now
   WHERE id=pending.id;
  END IF;
 ELSIF v_status='BROKEN' THEN
  INSERT INTO public.accounting_source_settlement_windows(
   pool_id,epoch_id,first_snapshot_id,latest_snapshot_id,first_seen_at,
   deadline_at,last_seen_at,first_expected_wallet,first_observed_wallet,
   first_difference,first_income_covered_through,first_unrealized_pnl,
   first_expected_margin,first_observed_margin,first_margin_difference,
   first_snapshot_payload_hash,first_journal_state_token,
   latest_expected_wallet,latest_observed_wallet,latest_difference,
   latest_income_covered_through,latest_unrealized_pnl,latest_expected_margin,
   latest_observed_margin,latest_margin_difference,latest_snapshot_payload_hash,
   latest_journal_state_token,state,resolved_at,terminal_reconciliation_run_id,
   terminal_block_reason)
  VALUES(domain_pool.id,p_epoch_id,p_source_snapshot_id,p_source_snapshot_id,
   v_now,v_now,v_now,v_expected,v_observed,v_difference,
   source_watermark.cursor_event_time,source_snapshot.total_unrealized_profit,
   v_expected_margin,v_observed_margin,v_margin_difference,
   source_snapshot.raw_payload_hash,v_journal_token,v_expected,v_observed,
   v_difference,source_watermark.cursor_event_time,
   source_snapshot.total_unrealized_profit,v_expected_margin,v_observed_margin,
   v_margin_difference,source_snapshot.raw_payload_hash,v_journal_token,'EXPIRED',
   v_now,v_run,v_reason) RETURNING
   accounting_source_settlement_windows.id,
   accounting_source_settlement_windows.first_seen_at,
   accounting_source_settlement_windows.deadline_at
   INTO v_window_id,v_first,v_deadline;
 END IF;
 IF v_window_id IS NOT NULL AND v_status IN('HEALTHY','BROKEN') THEN
  UPDATE public.accounting_source_settlement_windows SET
   state=CASE WHEN v_status='HEALTHY' THEN 'RESOLVED' ELSE 'EXPIRED' END,
   resolved_at=v_now,terminal_reconciliation_run_id=v_run,
   terminal_block_reason=CASE WHEN v_status='BROKEN' THEN v_reason ELSE NULL END,
   updated_at=v_now WHERE id=v_window_id;
 END IF;
 reconciliation_run_id:=v_run; effective_status:=v_status;
 settlement_window_id:=v_window_id; first_seen_at:=v_first; deadline_at:=v_deadline;
 effective_expired:=v_expired; block_reason:=v_reason;
 entry_authorization_enabled:=v_authorize; expected_amount:=v_expected;
 observed_amount:=v_observed; difference:=v_difference;
 expected_margin:=v_expected_margin; observed_margin:=v_observed_margin;
 margin_difference:=v_margin_difference;
 RETURN NEXT;
END
$function$;
ALTER FUNCTION public.record_futures_account_reconciliation_with_settlement(
 uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_futures_account_reconciliation_with_settlement(
 uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;
GRANT EXECUTE ON FUNCTION public.record_futures_account_reconciliation_with_settlement(
 uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean)
 TO accounting_ingest;
"""


_READ_POOL_RECONCILIATION_019 = r"""
CREATE OR REPLACE FUNCTION public.read_accounting_pool_reconciliation(p_pool_id uuid)
RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE result jsonb;
BEGIN
 SELECT pg_catalog.jsonb_build_object(
   'pool_id',pool.id::text,
   'epoch_id',epoch.id::text,
   'epoch_state',epoch.state,
   'status',CASE WHEN pool.pool_kind='FUTURES'
     THEN effective.effective_status ELSE COALESCE(run.status,'RECONSTRUCTING') END,
   'entry_authorization_enabled',CASE WHEN pool.pool_kind='FUTURES'
     THEN COALESCE(run.entry_authorization_enabled,FALSE)
          AND effective.effective_status='HEALTHY'
     ELSE COALESCE(run.entry_authorization_enabled,FALSE) END,
   'expected_amount',run.expected_amount::text,
   'observed_amount',run.observed_amount::text,
   'difference',run.difference::text,
   'source_fresh_at',run.source_fresh_at,
   'evidence_watermark',run.evidence_watermark,
   'block_reason',CASE WHEN pool.pool_kind='FUTURES'
     THEN effective.block_reason
     WHEN run.status IS NULL OR run.status='HEALTHY' THEN NULL
     ELSE 'reconciliation is not healthy' END)
 INTO result
 FROM public.accounting_pools pool
 LEFT JOIN LATERAL(
  SELECT candidate.* FROM public.accounting_epochs candidate
  WHERE candidate.pool_id=pool.id AND candidate.state<>'CLOSED'
  ORDER BY candidate.created_at DESC LIMIT 1) epoch ON TRUE
 LEFT JOIN LATERAL(
  SELECT candidate.* FROM public.account_reconciliation_runs candidate
  WHERE candidate.pool_id=pool.id
   AND candidate.operation_kind='RECONCILIATION'
   AND candidate.epoch_id=epoch.id
  ORDER BY candidate.created_at DESC,candidate.id DESC LIMIT 1) run ON TRUE
 LEFT JOIN LATERAL public._effective_futures_source_settlement_state_019(
  pool.id,epoch.id) effective ON pool.pool_kind='FUTURES'
 WHERE pool.id=p_pool_id;
 IF result IS NULL THEN
  RAISE EXCEPTION 'accounting pool was not found' USING ERRCODE='P0002';
 END IF;
 RETURN result;
END
$function$;
ALTER FUNCTION public.read_accounting_pool_reconciliation(uuid)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_accounting_pool_reconciliation(uuid)
 FROM PUBLIC,strategy_user,accounting_manager,accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.read_accounting_pool_reconciliation(uuid)
 TO accounting_reset_intent;
"""


_READ_POOL_RECONCILIATION_PRE_019 = r"""
CREATE OR REPLACE FUNCTION public.read_accounting_pool_reconciliation(p_pool_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    result jsonb;
BEGIN
    SELECT pg_catalog.jsonb_build_object(
               'pool_id', pool.id::text,
               'epoch_id', epoch.id::text,
               'epoch_state', epoch.state,
               'status', COALESCE(run.status, 'RECONSTRUCTING'),
               'entry_authorization_enabled', COALESCE(run.entry_authorization_enabled, FALSE),
               'expected_amount', run.expected_amount::text,
               'observed_amount', run.observed_amount::text,
               'difference', run.difference::text,
               'source_fresh_at', run.source_fresh_at,
               'evidence_watermark', run.evidence_watermark
           )
      INTO result
      FROM public.accounting_pools AS pool
      LEFT JOIN LATERAL (
          SELECT candidate.* FROM public.accounting_epochs AS candidate
           WHERE candidate.pool_id = pool.id AND candidate.state <> 'CLOSED'
           ORDER BY candidate.created_at DESC LIMIT 1
      ) AS epoch ON TRUE
      LEFT JOIN LATERAL (
          SELECT candidate.* FROM public.account_reconciliation_runs AS candidate
           WHERE candidate.pool_id = pool.id
             AND candidate.operation_kind = 'RECONCILIATION'
             AND candidate.epoch_id = epoch.id
           ORDER BY candidate.created_at DESC LIMIT 1
      ) AS run ON TRUE
     WHERE pool.id = p_pool_id;
    IF result IS NULL THEN
        RAISE EXCEPTION 'accounting pool was not found' USING ERRCODE = 'P0002';
    END IF;
    RETURN result;
END
$function$;
ALTER FUNCTION public.read_accounting_pool_reconciliation(uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_accounting_pool_reconciliation(uuid)
    FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.read_accounting_pool_reconciliation(uuid)
    TO accounting_reset_intent;
"""


_CAPITAL_READER_REPLACEMENTS_019 = r"""
ALTER FUNCTION public.read_capital_reservation_health(uuid)
 RENAME TO _read_capital_reservation_health_019_inner;
REVOKE ALL ON FUNCTION public._read_capital_reservation_health_019_inner(uuid)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;
DO $revoke_relay$
BEGIN
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='relay_rw') THEN
  REVOKE ALL ON FUNCTION public._read_capital_reservation_health_019_inner(uuid)
   FROM relay_rw;
 END IF;
END
$revoke_relay$;

CREATE FUNCTION public.read_capital_reservation_health(p_pool_id uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE
 base jsonb;
 pool_kind text;
 epoch_id uuid;
 effective record;
 masked_strategies jsonb;
BEGIN
 SELECT public._read_capital_reservation_health_019_inner(p_pool_id) INTO base;
 SELECT pool.pool_kind,epoch.id INTO pool_kind,epoch_id
 FROM public.accounting_pools pool
 LEFT JOIN LATERAL(
  SELECT candidate.id FROM public.accounting_epochs candidate
  WHERE candidate.pool_id=pool.id AND candidate.state<>'CLOSED'
  ORDER BY candidate.created_at DESC LIMIT 1) epoch ON TRUE
 WHERE pool.id=p_pool_id;
 IF pool_kind='FUTURES' THEN
  SELECT * INTO effective
  FROM public._effective_futures_source_settlement_state_019(p_pool_id,epoch_id);
  IF effective.effective_status IS DISTINCT FROM 'HEALTHY' THEN
   SELECT COALESCE(jsonb_agg(
     strategy||jsonb_build_object(
      'max_deployable',NULL,'block_reason',effective.block_reason)
     ORDER BY strategy->>'strategy_id'),'[]'::jsonb)
   INTO masked_strategies
   FROM jsonb_array_elements(COALESCE(base->'strategies','[]'::jsonb)) strategy;
   base:=jsonb_set(base,'{strategies}',masked_strategies,true);
   base:=jsonb_set(base,'{block_reason}',to_jsonb(effective.block_reason),true);
  END IF;
 END IF;
 RETURN base;
END
$function$;
ALTER FUNCTION public.read_capital_reservation_health(uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_capital_reservation_health(uuid)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;
GRANT EXECUTE ON FUNCTION public.read_capital_reservation_health(uuid)
 TO accounting_manager;
DO $grant_relay$
BEGIN
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='relay_rw') THEN
  GRANT EXECUTE ON FUNCTION public.read_capital_reservation_health(uuid) TO relay_rw;
 END IF;
END
$grant_relay$;

ALTER FUNCTION public.read_strategy_capital_snapshot(text,text)
 RENAME TO _read_strategy_capital_snapshot_019_inner;
REVOKE ALL ON FUNCTION public._read_strategy_capital_snapshot_019_inner(text,text)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;

CREATE FUNCTION public.read_strategy_capital_snapshot(
 p_pool_key text,p_strategy_id text)
RETURNS TABLE(pool_key text,epoch_id uuid,epoch_state text,pool_eligibility text,
 allocation_version bigint,allocation_config_hash text,activation_state text,
 allocation_pct numeric,opening_allocation numeric,approved_capital_transfers numeric,
 frozen_allocated_budget numeric,allocation_basis text,capital_adjustment_version bigint,
 capital_adjustment_hash text,realized_wallet numeric,held_quantity numeric,
 committed_quantity numeric,physical_headroom numeric,max_deployable numeric,
 source_fresh_at timestamptz,block_reason text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
WITH base AS (
 SELECT * FROM public._read_strategy_capital_snapshot_019_inner(
  p_pool_key,p_strategy_id)
), domain AS (
 SELECT pool.id,pool.pool_kind,epoch.id epoch_id
 FROM public.accounting_pools pool
 LEFT JOIN LATERAL(
  SELECT candidate.id FROM public.accounting_epochs candidate
  WHERE candidate.pool_id=pool.id AND candidate.state<>'CLOSED'
  ORDER BY candidate.created_at DESC LIMIT 1) epoch ON TRUE
 WHERE lower(pool.pool_key)=lower(trim(p_pool_key))
), effective AS (
 SELECT state.* FROM domain
 CROSS JOIN LATERAL public._effective_futures_source_settlement_state_019(
  domain.id,domain.epoch_id) state
 WHERE domain.pool_kind='FUTURES'
)
SELECT base.pool_key,base.epoch_id,base.epoch_state,base.pool_eligibility,
 base.allocation_version,base.allocation_config_hash,base.activation_state,
 base.allocation_pct,base.opening_allocation,base.approved_capital_transfers,
 base.frozen_allocated_budget,base.allocation_basis,
 base.capital_adjustment_version,base.capital_adjustment_hash,
 base.realized_wallet,base.held_quantity,base.committed_quantity,
 CASE WHEN domain.pool_kind='FUTURES'
            AND effective.effective_status IS DISTINCT FROM 'HEALTHY'
      THEN NULL ELSE base.physical_headroom END,
 CASE WHEN domain.pool_kind='FUTURES'
            AND effective.effective_status IS DISTINCT FROM 'HEALTHY'
      THEN NULL ELSE base.max_deployable END,
 base.source_fresh_at,
 CASE WHEN domain.pool_kind='FUTURES'
            AND effective.effective_status IS DISTINCT FROM 'HEALTHY'
      THEN effective.block_reason ELSE base.block_reason END
FROM base CROSS JOIN domain LEFT JOIN effective ON TRUE
$function$;
ALTER FUNCTION public.read_strategy_capital_snapshot(text,text)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_strategy_capital_snapshot(text,text)
 FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user;
GRANT EXECUTE ON FUNCTION public.read_strategy_capital_snapshot(text,text)
 TO strategy_user;
"""


_CAPITAL_READER_RESTORE_PRE_019 = r"""
DROP FUNCTION public.read_strategy_capital_snapshot(text,text);
ALTER FUNCTION public._read_strategy_capital_snapshot_019_inner(text,text)
 RENAME TO read_strategy_capital_snapshot;
GRANT EXECUTE ON FUNCTION public.read_strategy_capital_snapshot(text,text)
 TO strategy_user;

DROP FUNCTION public.read_capital_reservation_health(uuid);
ALTER FUNCTION public._read_capital_reservation_health_019_inner(uuid)
 RENAME TO read_capital_reservation_health;
GRANT EXECUTE ON FUNCTION public.read_capital_reservation_health(uuid)
 TO accounting_manager;
DO $restore_relay$
BEGIN
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='relay_rw') THEN
  GRANT EXECUTE ON FUNCTION public.read_capital_reservation_health(uuid) TO relay_rw;
 END IF;
END
$restore_relay$;
"""


def upgrade() -> None:
    """Install the first revision-019 protected writer seam."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(_WATERMARK_WRITER)
    op.execute(_SETTLEMENT_STATE_MACHINE)
    op.execute(_READ_POOL_RECONCILIATION_019)
    op.execute(_CAPITAL_READER_REPLACEMENTS_019)


def downgrade() -> None:
    """Restore revision 018 only when revision-019 evidence is absent."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(_CAPITAL_READER_RESTORE_PRE_019)
    op.execute(_READ_POOL_RECONCILIATION_PRE_019)
    op.execute(
        r"""
        DO $guard$
        BEGIN
          IF EXISTS(
            SELECT 1 FROM public.accounting_source_settlement_windows LIMIT 1
          ) THEN
            RAISE EXCEPTION
              'refusing downgrade 019: settlement evidence exists'
              USING ERRCODE='55000';
          END IF;
        END
        $guard$;

        DROP FUNCTION public.record_futures_account_reconciliation_with_settlement(
         uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean);
        DROP FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid);
        DROP FUNCTION public.record_spot_account_reconciliation_run(
         uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean);
        DROP FUNCTION public._effective_futures_source_settlement_state_019(uuid,uuid);
        DROP FUNCTION public._futures_expected_wallet_019(uuid);

        ALTER FUNCTION public._record_account_reconciliation_run_019_legacy_inner(
         uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)
         RENAME TO record_account_reconciliation_run;
        GRANT EXECUTE ON FUNCTION public.record_account_reconciliation_run(
         uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)
         TO accounting_ingest;

        DROP TABLE public.accounting_source_settlement_windows;
        DROP FUNCTION public.protect_accounting_source_settlement_identity_019();
        ALTER TABLE public.account_reconciliation_runs
         DROP CONSTRAINT uq_account_reconciliation_id_pool_epoch;
        ALTER TABLE public.venue_account_snapshots
         DROP CONSTRAINT uq_venue_account_snapshot_id_pool_epoch;
        DROP FUNCTION public.advance_accounting_ingestion_watermark(
         uuid,uuid,text,timestamptz,timestamptz,text);
        GRANT SELECT,INSERT,UPDATE ON public.accounting_ingestion_watermarks
         TO accounting_ingest;
        """
    )
