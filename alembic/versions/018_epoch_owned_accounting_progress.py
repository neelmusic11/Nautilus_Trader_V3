"""018 — own journal replay identity and ingestion progress by epoch."""
from __future__ import annotations

from alembic import op


revision = "018_epoch_owned_progress"
down_revision = "017_epoch_scoped_ingestion"
branch_labels = None
depends_on = None


def _journal_append_inner(*, epoch_owned: bool) -> str:
    key_predicate = (
        "pool_id=target_pool AND epoch_id=p_epoch_id "
        "AND idempotency_key=p_idempotency_key"
        if epoch_owned
        else "pool_id=target_pool AND idempotency_key=p_idempotency_key"
    )
    source_predicate = (
        "id=p_source_event_id AND pool_id=target_pool AND epoch_id=p_epoch_id"
        if epoch_owned
        else "id=p_source_event_id"
    )
    advisory_scope = (
        "target_pool::text||':'||p_epoch_id::text||':'||"
        if epoch_owned
        else "target_pool::text||':'||"
    )
    return f"""
CREATE OR REPLACE FUNCTION public.append_accounting_journal_event_016_inner(
 p_epoch_id uuid,p_source_event_id bigint,p_event_type text,p_currency text,
 p_asset text,p_amount numeric,p_idempotency_key text,p_compensates_event_id uuid,
 p_event_time timestamptz,p_postings jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE
 target_pool uuid; pool_currency text;
 existing public.accounting_journal_events%ROWTYPE;
 event_id uuid; posting jsonb; posting_sum numeric; posting_hash text;
 effective_event_time timestamptz;
BEGIN
 SELECT epoch.pool_id,pool.asset INTO target_pool,pool_currency
 FROM public.accounting_epochs epoch
 JOIN public.accounting_pools pool ON pool.id=epoch.pool_id
 WHERE epoch.id=p_epoch_id;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'accounting epoch does not exist' USING ERRCODE='23503';
 END IF;
 IF p_currency IS DISTINCT FROM pool_currency OR length(trim(p_asset))=0 THEN
  RAISE EXCEPTION 'journal event is outside its pool/currency/asset domain'
   USING ERRCODE='23514';
 END IF;
 IF p_amount IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric) THEN
  RAISE EXCEPTION 'journal event amount must be finite' USING ERRCODE='22003';
 END IF;
 IF jsonb_typeof(p_postings)<>'array' OR jsonb_array_length(p_postings)=0 THEN
  RAISE EXCEPTION 'journal event requires at least one posting' USING ERRCODE='23514';
 END IF;
 posting_hash:=encode(digest(convert_to(p_postings::text,'UTF8'),'sha256'),'hex');
 effective_event_time:=p_event_time;
 IF p_source_event_id IS NOT NULL THEN
  SELECT event_time INTO effective_event_time
  FROM public.venue_account_events WHERE {source_predicate};
  IF NOT FOUND THEN
   RAISE EXCEPTION 'journal source event does not match accounting epoch'
    USING ERRCODE='23503';
  END IF;
  IF p_event_time IS DISTINCT FROM effective_event_time THEN
   RAISE EXCEPTION 'journal event_time conflicts with immutable venue event_time'
    USING ERRCODE='23505';
  END IF;
 ELSIF effective_event_time IS NULL THEN
  RAISE EXCEPTION 'journal event_time is required' USING ERRCODE='23502';
 END IF;
 PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
  'accounting-journal-v1:'||{advisory_scope}
  CASE WHEN p_source_event_id IS NOT NULL THEN 'source:'||p_source_event_id::text
       ELSE 'key:'||p_idempotency_key END,0));
 SELECT * INTO existing FROM public.accounting_journal_events
 WHERE (p_source_event_id IS NOT NULL AND source_event_id=p_source_event_id)
    OR ({key_predicate})
 ORDER BY id LIMIT 1;
 IF FOUND THEN
  IF existing.pool_id IS DISTINCT FROM target_pool
   OR existing.epoch_id IS DISTINCT FROM p_epoch_id
   OR existing.source_event_id IS DISTINCT FROM p_source_event_id
   OR existing.event_type IS DISTINCT FROM p_event_type
   OR existing.currency IS DISTINCT FROM p_currency
   OR existing.asset IS DISTINCT FROM p_asset
   OR existing.amount IS DISTINCT FROM p_amount
   OR existing.idempotency_key IS DISTINCT FROM p_idempotency_key
   OR existing.compensates_event_id IS DISTINCT FROM p_compensates_event_id
   OR existing.event_time IS DISTINCT FROM effective_event_time
   OR existing.posting_batch_hash IS DISTINCT FROM posting_hash THEN
   RAISE EXCEPTION 'idempotent journal replay conflicts with immutable event'
    USING ERRCODE='23505';
  END IF;
  RETURN existing.id;
 END IF;
 SELECT sum((item->>'amount')::numeric) INTO posting_sum
 FROM jsonb_array_elements(p_postings) item;
 IF posting_sum IS DISTINCT FROM p_amount THEN
  RAISE EXCEPTION 'accounting event postings do not conserve the event amount'
   USING ERRCODE='23514';
 END IF;
 FOR posting IN SELECT value FROM jsonb_array_elements(p_postings) LOOP
  IF (posting->>'amount')::numeric IN
   ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric) THEN
   RAISE EXCEPTION 'accounting posting amount must be finite' USING ERRCODE='22003';
  END IF;
  IF posting->>'currency' IS DISTINCT FROM p_currency
   OR posting->>'asset' IS DISTINCT FROM p_asset THEN
   RAISE EXCEPTION 'posting domain differs from journal event domain'
    USING ERRCODE='23514';
  END IF;
  IF posting->>'account_scope'='STRATEGY'
   AND trunc((posting->>'amount')::numeric,3) IS DISTINCT FROM
       (posting->>'amount')::numeric THEN
   RAISE EXCEPTION 'strategy posting must be quantized to 0.001 exactly; post residual to HOUSE/ROUNDING'
    USING ERRCODE='23514';
  END IF;
  IF (posting->>'component'='ROUNDING') IS DISTINCT FROM
   (posting->>'account_scope'='HOUSE' AND posting->>'account_key'='HOUSE/ROUNDING') THEN
   RAISE EXCEPTION 'rounding residual must be posted only to HOUSE/ROUNDING'
    USING ERRCODE='23514';
  END IF;
 END LOOP;
 INSERT INTO public.accounting_journal_events(
  pool_id,epoch_id,source_event_id,event_type,currency,asset,amount,
  idempotency_key,posting_batch_hash,compensates_event_id,event_time)
 VALUES(target_pool,p_epoch_id,p_source_event_id,p_event_type,p_currency,p_asset,
  p_amount,p_idempotency_key,posting_hash,p_compensates_event_id,effective_event_time)
 RETURNING id INTO event_id;
 INSERT INTO public.accounting_postings(
  journal_event_id,pool_id,epoch_id,currency,asset,
  account_scope,account_key,component,amount)
 SELECT event_id,target_pool,p_epoch_id,p_currency,p_asset,
  item->>'account_scope',item->>'account_key',item->>'component',
  (item->>'amount')::numeric
 FROM jsonb_array_elements(p_postings) item;
 RETURN event_id;
END
$function$;
ALTER FUNCTION public.append_accounting_journal_event_016_inner(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.append_accounting_journal_event_016_inner(
 uuid,bigint,text,text,text,numeric,text,uuid,timestamptz,jsonb)
 FROM PUBLIC,accounting_ingest;
"""


def _spot_coverage(*, epoch_owned: bool) -> str:
    epoch_join = (
        "JOIN public.accounting_epochs epoch ON epoch.pool_id=p_pool_id "
        "AND epoch.state<>'CLOSED' "
        if epoch_owned else ""
    )
    epoch_predicate = "AND watermark.epoch_id=epoch.id" if epoch_owned else ""
    return f"""
CREATE OR REPLACE FUNCTION public.read_accounting_spot_universe_coverage(
 p_pool_id uuid,p_symbols jsonb) RETURNS timestamptz
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
DECLARE requested_count integer; distinct_count integer; covered_count integer;
 coverage_watermark timestamptz;
BEGIN
 IF jsonb_typeof(p_symbols)<>'array' OR jsonb_array_length(p_symbols)=0 THEN
  RAISE EXCEPTION 'Spot universe symbols must be a non-empty array' USING ERRCODE='22023';
 END IF;
 IF NOT EXISTS(SELECT 1 FROM public.accounting_pools pool
  WHERE pool.id=p_pool_id AND pool.venue='BINANCE' AND pool.pool_kind='SPOT') THEN
  RAISE EXCEPTION 'Spot accounting pool was not found' USING ERRCODE='P0002';
 END IF;
 SELECT count(*),count(DISTINCT symbol) INTO requested_count,distinct_count
 FROM pg_catalog.jsonb_array_elements_text(p_symbols) requested(symbol)
 WHERE symbol~'^[A-Z0-9]{{2,64}}$';
 IF requested_count<>jsonb_array_length(p_symbols) OR distinct_count<>requested_count THEN
  RAISE EXCEPTION 'Spot universe symbols are invalid or ambiguous' USING ERRCODE='22023';
 END IF;
 SELECT count(*),min(watermark.cursor_event_time)
 INTO covered_count,coverage_watermark
 FROM pg_catalog.jsonb_array_elements_text(p_symbols) requested(symbol)
 {epoch_join}
 JOIN public.accounting_ingestion_watermarks watermark
  ON watermark.pool_id=p_pool_id {epoch_predicate}
  AND watermark.source_endpoint='binance_spot:trades:'||requested.symbol
  AND watermark.cursor_event_time IS NOT NULL
  AND watermark.last_successful_fetch IS NOT NULL;
 IF covered_count<>requested_count THEN RETURN NULL; END IF;
 RETURN coverage_watermark;
END
$function$;
ALTER FUNCTION public.read_accounting_spot_universe_coverage(uuid,jsonb)
 OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_accounting_spot_universe_coverage(uuid,jsonb)
 FROM PUBLIC,strategy_user,accounting_manager,accounting_coordinator;
"""


def _manager_health(*, epoch_owned: bool) -> str:
    epoch_predicate = "AND watermark.epoch_id=epoch.id" if epoch_owned else ""
    return f"""
CREATE OR REPLACE FUNCTION public.read_accounting_manager_health()
RETURNS TABLE(pool_id text,epoch_id text,eligibility_state text,epoch_state text,
 snapshot_fetched_at timestamptz,income_covered_through timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp
AS $function$
 SELECT pool.id::text,epoch.id::text,pool.eligibility_state,epoch.state,
        snapshot.fetched_at,watermark.cursor_event_time
 FROM public.accounting_pools pool
 LEFT JOIN LATERAL(
  SELECT candidate.id,candidate.state FROM public.accounting_epochs candidate
  WHERE candidate.pool_id=pool.id AND candidate.state<>'CLOSED'
  ORDER BY candidate.created_at DESC LIMIT 1) epoch ON true
 LEFT JOIN LATERAL(
  SELECT evidence.fetched_at FROM public.venue_account_snapshots evidence
  WHERE evidence.pool_id=pool.id AND evidence.epoch_id=epoch.id
  ORDER BY evidence.fetched_at DESC,evidence.id DESC LIMIT 1) snapshot ON true
 LEFT JOIN public.accounting_ingestion_watermarks watermark
  ON watermark.pool_id=pool.id {epoch_predicate}
  AND watermark.source_endpoint=CASE pool.pool_kind
   WHEN 'FUTURES' THEN 'binance_fapi_v1_income'
   ELSE 'binance_sapi_v1_asset_dividend' END
 WHERE pool.asset='USDT' ORDER BY pool.pool_key COLLATE "C"
$function$;
ALTER FUNCTION public.read_accounting_manager_health() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_accounting_manager_health()
 FROM PUBLIC,strategy_user,accounting_manager,accounting_coordinator;
"""


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(r"""
ALTER TABLE public.accounting_ingestion_watermarks ADD COLUMN epoch_id uuid;
UPDATE public.accounting_ingestion_watermarks watermark
SET epoch_id=(
 SELECT epoch.id FROM public.accounting_epochs epoch
 WHERE epoch.pool_id=watermark.pool_id
   AND epoch.cutoff_at<=COALESCE(
    watermark.overlap_boundary,watermark.cursor_event_time,watermark.updated_at)
 ORDER BY epoch.cutoff_at DESC,epoch.created_at DESC LIMIT 1);
DO $watermark_epoch_guard$
BEGIN
 IF EXISTS(SELECT 1 FROM public.accounting_ingestion_watermarks WHERE epoch_id IS NULL) THEN
  RAISE EXCEPTION 'cannot assign legacy accounting watermark to an epoch'
   USING ERRCODE='55000';
 END IF;
END
$watermark_epoch_guard$;
ALTER TABLE public.accounting_ingestion_watermarks
 DROP CONSTRAINT pk_accounting_ingestion_watermarks;
ALTER TABLE public.accounting_ingestion_watermarks ALTER COLUMN epoch_id SET NOT NULL;
ALTER TABLE public.accounting_ingestion_watermarks
 ADD CONSTRAINT fk_accounting_ingestion_watermark_epoch_pool
 FOREIGN KEY(epoch_id,pool_id) REFERENCES public.accounting_epochs(id,pool_id)
 ON DELETE RESTRICT;
ALTER TABLE public.accounting_ingestion_watermarks
 ADD CONSTRAINT pk_accounting_ingestion_watermarks
 PRIMARY KEY(pool_id,epoch_id,source_endpoint);

ALTER TABLE public.accounting_journal_events
 DROP CONSTRAINT uq_accounting_journal_idempotency;
ALTER TABLE public.accounting_journal_events
 ADD CONSTRAINT uq_accounting_journal_idempotency
 UNIQUE(pool_id,epoch_id,idempotency_key);
""")
    op.execute(_journal_append_inner(epoch_owned=True))
    op.execute(_spot_coverage(epoch_owned=True))
    op.execute(_manager_health(epoch_owned=True))


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(r"""
DO $downgrade_guard$
BEGIN
 IF EXISTS(
  SELECT 1 FROM public.accounting_journal_events
  GROUP BY pool_id,idempotency_key HAVING count(*)>1) THEN
  RAISE EXCEPTION 'refusing downgrade 018: cross-epoch journal identities exist'
   USING ERRCODE='55000';
 END IF;
 IF EXISTS(
  SELECT 1 FROM public.accounting_ingestion_watermarks
  GROUP BY pool_id,source_endpoint HAVING count(*)>1) THEN
  RAISE EXCEPTION 'refusing downgrade 018: cross-epoch ingestion progress exists'
   USING ERRCODE='55000';
 END IF;
END
$downgrade_guard$;
""")
    op.execute(_journal_append_inner(epoch_owned=False))
    op.execute(_spot_coverage(epoch_owned=False))
    op.execute(_manager_health(epoch_owned=False))
    op.execute(r"""
ALTER TABLE public.accounting_journal_events
 DROP CONSTRAINT uq_accounting_journal_idempotency;
ALTER TABLE public.accounting_journal_events
 ADD CONSTRAINT uq_accounting_journal_idempotency
 UNIQUE(pool_id,idempotency_key);

ALTER TABLE public.accounting_ingestion_watermarks
 DROP CONSTRAINT pk_accounting_ingestion_watermarks;
ALTER TABLE public.accounting_ingestion_watermarks
 DROP CONSTRAINT fk_accounting_ingestion_watermark_epoch_pool;
ALTER TABLE public.accounting_ingestion_watermarks
 ADD CONSTRAINT pk_accounting_ingestion_watermarks
 PRIMARY KEY(pool_id,source_endpoint);
ALTER TABLE public.accounting_ingestion_watermarks DROP COLUMN epoch_id;
""")
