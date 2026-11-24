"""014 — extend existing strategy accounting and ownership contracts.

Numbering-only deviation: the approved Phase-3 plan originally named this work
``013_extend_strategy_accounting``.  Revision 013 was subsequently consumed by
the forward-only ``013_accounting_transfer_event_type.py`` hotfix.  That hotfix
is immutable, so this migration advances from it as revision 014 without
changing the approved Task-3.1 scope.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "014_extend_strategy_accounting"
down_revision = "013_accounting_transfer_type"
branch_labels = None
depends_on = None


def _amount(name: str, *, nullable: bool = True, default: str | None = None) -> sa.Column:
    return sa.Column(
        name,
        sa.Numeric(38, 18),
        nullable=nullable,
        server_default=sa.text(default) if default is not None else None,
    )


def _replace_strategy_capital_pnl_summary() -> None:
    """Replace the compatibility projection without creating a second wallet."""
    op.execute(
        "DROP FUNCTION IF EXISTS public.strategy_capital_pnl_summary(text,date)"
    )
    op.execute(r"""
CREATE FUNCTION public.strategy_capital_pnl_summary(
    p_report_currency text DEFAULT 'USDT',
    p_trade_date_override date DEFAULT NULL,
    p_pool_key text DEFAULT NULL,
    p_strategy_accounting boolean DEFAULT false
)
RETURNS TABLE (
    strategy_id text,
    strategy_name text,
    allocated_capital numeric,
    capital_deployed numeric,
    open_reserved_entry_capital numeric,
    open_mark_notional numeric,
    realized_pnl numeric,
    unrealized_pnl numeric,
    net_pnl numeric,
    pnl_7d numeric,
    realized_capital numeric,
    current_capital numeric,
    marked_equity numeric,
    capital_available numeric,
    unknown_pnl_rows bigint,
    closed_verified_count bigint,
    closed_unknown_count bigint,
    closed_total_count bigint,
    open_count bigint,
    open_priced_count bigint,
    open_unpriced_count bigint,
    accounting_source text,
    report_currency text,
    capital_currency text,
    row_kind text,
    pool_key text,
    pool_kind text,
    epoch_id uuid,
    epoch_state text,
    pool_eligibility text,
    allocation_version bigint,
    allocation_config_hash text,
    allocation_state text,
    allocation_pct numeric,
    opening_allocation numeric,
    capital_transfers numeric,
    frozen_allocated_budget numeric,
    trade_realized_pnl numeric,
    fee_pnl numeric,
    funding_pnl numeric,
    correction_pnl numeric,
    realized_wallet numeric,
    unattributed_balance numeric,
    rounding_balance numeric,
    loss_contribution numeric,
    loss_contribution_rank bigint,
    coverage_status text,
    projection_display_ready boolean,
    projection_unavailable_reason text
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
WITH
legacy_latest_core AS (
    SELECT DISTINCT ON (snapshot.strategy_id,snapshot.currency)
           snapshot.strategy_id,snapshot.realized_pnl,snapshot.unrealized_pnl
      FROM public.nt_core_portfolio_snapshots AS snapshot
     WHERE snapshot.currency=upper(COALESCE(p_report_currency,'USDT'))
     ORDER BY snapshot.strategy_id,snapshot.currency,snapshot.created_at DESC
),
legacy_trade_pnl AS (
    SELECT lt.strategy_id,
           sum(CASE WHEN lt.status='open' THEN COALESCE(
               lt.stake_amount::numeric,
               abs(COALESCE(lt.qty_num,lt.qty::numeric,0) *
                   COALESCE(NULLIF(COALESCE(lt.entry_price_num,lt.entry_price::numeric),0),0)),
               0) ELSE 0 END) AS open_reserved_entry_capital,
           sum(CASE WHEN lt.status='open' THEN abs(
               COALESCE(lt.qty_num,lt.qty::numeric,0) * COALESCE(
                   NULLIF(COALESCE(lt.current_price_num,lt.current_price::numeric),0),
                   NULLIF(COALESCE(lt.entry_price_num,lt.entry_price::numeric),0),0
               )) ELSE 0 END) AS open_mark_notional,
           sum(CASE WHEN lt.status='open' AND (
                    p_trade_date_override IS NULL OR
                    (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                     AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override)
               THEN COALESCE(lt.upnl_usdt_num,lt.upnl_usdt::numeric,0)
                    ELSE 0 END) AS unrealized_pnl,
           sum(CASE WHEN lt.status<>'open' AND (
                    p_trade_date_override IS NULL OR
                    (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                     AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override)
               THEN public.verified_realized_pnl(
                   p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
                   lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
                   lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
               ) END) AS realized_pnl,
           sum(CASE WHEN lt.status<>'open' AND (
                    (p_trade_date_override IS NULL AND lt.exit_ts >= now()-interval '7 days') OR
                    (p_trade_date_override IS NOT NULL AND
                     (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                      AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override))
               THEN public.verified_realized_pnl(
                   p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
                   lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
                   lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
               ) END) AS pnl_7d,
           count(*) FILTER (WHERE lt.status<>'open' AND (
               p_trade_date_override IS NULL OR
               (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override
           )) AS closed_total_count,
           count(*) FILTER (WHERE lt.status<>'open' AND (
               p_trade_date_override IS NULL OR
               (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override
           ) AND public.verified_realized_pnl(
               p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
               lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
               lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
           ) IS NOT NULL) AS closed_verified_count,
           count(*) FILTER (WHERE lt.status<>'open' AND (
               p_trade_date_override IS NULL OR
               (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override
           ) AND public.verified_realized_pnl(
               p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
               lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
               lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
           ) IS NULL) AS closed_unknown_count,
           count(*) FILTER (WHERE lt.status='open') AS open_count,
           count(*) FILTER (WHERE lt.status='open' AND lt.current_price IS NOT NULL
                            AND lt.upnl_usdt IS NOT NULL) AS open_priced_count,
           count(*) FILTER (WHERE lt.status='open' AND (lt.current_price IS NULL
                            OR lt.upnl_usdt IS NULL)) AS open_unpriced_count
      FROM public.live_trades AS lt GROUP BY lt.strategy_id
),
legacy_rows AS (
    SELECT s.id AS strategy_id, s.display_name AS strategy_name,
           COALESCE(s.initial_equity,0)::numeric AS allocated_capital,
           COALESCE(t.open_mark_notional,0) AS capital_deployed,
           COALESCE(t.open_reserved_entry_capital,0) AS open_reserved_entry_capital,
           COALESCE(t.open_mark_notional,0) AS open_mark_notional,
           CASE WHEN p_trade_date_override IS NULL
                THEN COALESCE(core.realized_pnl,t.realized_pnl,0)
                WHEN COALESCE(t.closed_unknown_count,0)>0
                     AND COALESCE(t.closed_verified_count,0)=0 THEN NULL
                ELSE COALESCE(t.realized_pnl,0) END AS realized_pnl,
           CASE WHEN p_trade_date_override IS NULL
                THEN COALESCE(core.unrealized_pnl,t.unrealized_pnl,0)
                ELSE COALESCE(t.unrealized_pnl,0) END AS unrealized_pnl,
           COALESCE(t.pnl_7d,0) AS pnl_7d,
           COALESCE(t.closed_verified_count,0) AS closed_verified_count,
           COALESCE(t.closed_unknown_count,0) AS closed_unknown_count,
           COALESCE(t.closed_total_count,0) AS closed_total_count,
           COALESCE(t.open_count,0) AS open_count,
           COALESCE(t.open_priced_count,0) AS open_priced_count,
           COALESCE(t.open_unpriced_count,0) AS open_unpriced_count,
           CASE WHEN p_trade_date_override IS NOT NULL
                THEN 'live_trades_day:' || p_trade_date_override::text || chr(58) || 'Asia/Dubai'
                WHEN core.strategy_id IS NOT NULL
                THEN 'nt_core_portfolio_pnl_live_trades_deployed'
                ELSE 'live_trades_fallback' END AS source
      FROM public.strategies AS s
      LEFT JOIN legacy_trade_pnl AS t ON t.strategy_id=s.id
      LEFT JOIN legacy_latest_core AS core ON core.strategy_id=s.id
),
selected_pool AS (
    SELECT pool.id AS pool_id,pool.pool_key,pool.pool_kind,pool.eligibility_state,
           epoch.id AS epoch_id,epoch.state AS epoch_state,
           epoch.allocation_config_hash
      FROM public.accounting_pools AS pool
      LEFT JOIN LATERAL (
          SELECT candidate.* FROM public.accounting_epochs AS candidate
           WHERE candidate.pool_id=pool.id AND candidate.state<>'CLOSED'
           ORDER BY candidate.created_at DESC LIMIT 1
      ) AS epoch ON true
     WHERE p_strategy_accounting
       AND (p_pool_key IS NULL OR lower(pool.pool_key)=lower(trim(p_pool_key)))
     ORDER BY CASE WHEN lower(pool.pool_key)='binance_usdtm_futures' THEN 0
                   WHEN pool.pool_kind='FUTURES' THEN 1 ELSE 2 END,
              pool.updated_at DESC
     LIMIT 1
),
candidate_strategies AS (
    SELECT allocation.strategy_id FROM selected_pool AS selected
    JOIN public.strategy_capital_allocations AS allocation
      ON allocation.pool_id=selected.pool_id AND allocation.epoch_id=selected.epoch_id
    UNION
    SELECT posting.account_key FROM selected_pool AS selected
    JOIN public.accounting_postings AS posting
      ON posting.pool_id=selected.pool_id AND posting.epoch_id=selected.epoch_id
     AND posting.account_scope='STRATEGY'
    UNION
    SELECT intent.strategy_id FROM selected_pool AS selected
    JOIN public.order_events AS intent
      ON intent.pool_id=selected.pool_id AND intent.epoch_id=selected.epoch_id
     AND intent.event_type='ENTRY_INTENT'
    UNION
    SELECT claim.strategy_id FROM selected_pool AS selected
    JOIN public.strategy_instrument_claims AS claim
      ON lower(claim.pool_key)=lower(selected.pool_key)
     AND claim.active AND claim.lifecycle_state='ACTIVE'
),
latest_allocations AS (
    SELECT DISTINCT ON (allocation.strategy_id)
           allocation.strategy_id,allocation.allocation_version,
           allocation.allocation_config_hash,allocation.activation_state,
           allocation.allocation_pct,allocation.opening_allocation,
           allocation.approved_capital_transfers,
           allocation.frozen_allocated_budget
      FROM selected_pool AS selected
      JOIN public.strategy_capital_allocations AS allocation
        ON allocation.pool_id=selected.pool_id AND allocation.epoch_id=selected.epoch_id
       AND allocation.activation_state IN ('ACTIVE','SHADOW')
     ORDER BY allocation.strategy_id,
              CASE allocation.activation_state WHEN 'ACTIVE' THEN 0 ELSE 1 END,
              allocation.allocation_version DESC
),
strategy_components AS (
    SELECT posting.account_key AS strategy_id,
           COALESCE(sum(posting.amount) FILTER (
               WHERE event.event_type<>'CORRECTION'
                 AND posting.component='OPENING_ALLOCATION'),0) AS opening_allocation,
           COALESCE(sum(posting.amount) FILTER (
               WHERE posting.component='CAPITAL_TRANSFER'),0) AS capital_transfers,
           COALESCE(sum(posting.amount) FILTER (
               WHERE event.event_type<>'CORRECTION'
                 AND posting.component='TRADE_REALIZED_PNL'),0) AS trade_realized_pnl,
           COALESCE(sum(posting.amount) FILTER (
               WHERE event.event_type<>'CORRECTION'
                 AND posting.component='COMMISSION'),0) AS fee_pnl,
           COALESCE(sum(posting.amount) FILTER (
               WHERE event.event_type<>'CORRECTION'
                 AND posting.component='FUNDING'),0) AS funding_pnl,
           COALESCE(sum(posting.amount) FILTER (
               WHERE event.event_type='CORRECTION'
                 AND posting.component IN (
                     'TRADE_REALIZED_PNL','COMMISSION','FUNDING'
                 )),0) AS correction_pnl
      FROM selected_pool AS selected
      JOIN public.accounting_postings AS posting
        ON posting.pool_id=selected.pool_id AND posting.epoch_id=selected.epoch_id
       AND posting.account_scope='STRATEGY'
      JOIN public.accounting_journal_events AS event
        ON event.id=posting.journal_event_id
     GROUP BY posting.account_key
),
house_components AS (
    SELECT COALESCE(sum(posting.amount) FILTER (
               WHERE posting.account_key='HOUSE/UNATTRIBUTED'),0) AS unattributed_balance,
           COALESCE(sum(posting.amount) FILTER (
               WHERE posting.account_key='HOUSE/ROUNDING'),0) AS rounding_balance
      FROM selected_pool AS selected
      LEFT JOIN public.accounting_postings AS posting
        ON posting.pool_id=selected.pool_id AND posting.epoch_id=selected.epoch_id
       AND posting.account_scope='HOUSE'
),
ownership_conflicts AS (
    SELECT count(*) AS conflict_count FROM selected_pool AS selected
    JOIN public.strategy_instrument_claims AS left_claim
      ON lower(left_claim.pool_key)=lower(selected.pool_key)
     AND left_claim.active AND left_claim.lifecycle_state='ACTIVE'
    JOIN public.strategy_instrument_claims AS right_claim
      ON right_claim.claim_id>left_claim.claim_id
     AND lower(right_claim.pool_key)=lower(left_claim.pool_key)
     AND lower(right_claim.instrument_id)=lower(left_claim.instrument_id)
     AND right_claim.active AND right_claim.lifecycle_state='ACTIVE'
     AND right_claim.strategy_id<>left_claim.strategy_id
     AND (left_claim.position_side='BOTH' OR right_claim.position_side='BOTH'
          OR left_claim.position_side=right_claim.position_side)
),
readiness AS (
    SELECT selected.*,
           house.unattributed_balance,house.rounding_balance,
           false AS complete_wallet_coverage,
           (SELECT count(*) FROM candidate_strategies) AS strategy_count,
           (SELECT count(*) FROM candidate_strategies AS candidate
             LEFT JOIN latest_allocations AS allocation
               ON allocation.strategy_id=candidate.strategy_id
            WHERE allocation.strategy_id IS NULL
               OR allocation.activation_state<>'ACTIVE'
               OR allocation.allocation_pct IS NULL
               OR allocation.allocation_config_hash IS DISTINCT FROM
                  selected.allocation_config_hash) AS missing_allocation_count,
           conflicts.conflict_count
      FROM selected_pool AS selected CROSS JOIN house_components AS house
      CROSS JOIN ownership_conflicts AS conflicts
),
readiness_status AS (
    SELECT readiness.*,
           (readiness.epoch_state='ACTIVE'
            AND readiness.eligibility_state='ELIGIBLE'
            AND readiness.strategy_count>0
            AND readiness.missing_allocation_count=0
            AND readiness.conflict_count=0
            AND readiness.unattributed_balance=0
            AND readiness.complete_wallet_coverage) AS display_ready,
           CASE
             WHEN readiness.epoch_id IS NULL THEN 'active accounting epoch is missing'
             WHEN readiness.epoch_state<>'ACTIVE' THEN 'accounting epoch is not ACTIVE'
             WHEN readiness.eligibility_state<>'ELIGIBLE' THEN 'accounting pool is not ELIGIBLE'
             WHEN readiness.strategy_count=0 THEN 'strategy attribution evidence is missing'
             WHEN readiness.missing_allocation_count>0 THEN 'operator-approved allocations are missing'
             WHEN readiness.conflict_count>0 THEN 'same-side ownership conflict is unresolved'
             WHEN readiness.unattributed_balance<>0 THEN 'HOUSE/UNATTRIBUTED balance is unresolved'
             WHEN NOT readiness.complete_wallet_coverage
               THEN 'unrealized and deployed capital sources are not authoritative'
             ELSE NULL END AS unavailable_reason
      FROM readiness
),
wallet_rows AS (
    SELECT candidate.strategy_id,COALESCE(strategy.display_name,candidate.strategy_id) AS strategy_name,
           ready.*,allocation.allocation_version,allocation.allocation_config_hash AS strategy_config_hash,
           allocation.activation_state,allocation.allocation_pct,
           COALESCE(component.opening_allocation,0) AS opening_allocation,
           COALESCE(component.capital_transfers,0) AS capital_transfers,
           allocation.frozen_allocated_budget,
           COALESCE(component.trade_realized_pnl,0) AS trade_realized_pnl,
           COALESCE(component.fee_pnl,0) AS fee_pnl,
           COALESCE(component.funding_pnl,0) AS funding_pnl,
           COALESCE(component.correction_pnl,0) AS correction_pnl
      FROM readiness_status AS ready CROSS JOIN candidate_strategies AS candidate
      LEFT JOIN public.strategies AS strategy ON strategy.id=candidate.strategy_id
      LEFT JOIN latest_allocations AS allocation ON allocation.strategy_id=candidate.strategy_id
      LEFT JOIN strategy_components AS component ON component.strategy_id=candidate.strategy_id
),
ranked_wallets AS (
    SELECT wallet.*,
           wallet.trade_realized_pnl+wallet.fee_pnl+wallet.funding_pnl+
             wallet.correction_pnl AS contribution,
           dense_rank() OVER (ORDER BY
             wallet.trade_realized_pnl+wallet.fee_pnl+wallet.funding_pnl+
             wallet.correction_pnl ASC) AS contribution_rank
      FROM wallet_rows AS wallet
)
SELECT legacy.strategy_id,legacy.strategy_name,legacy.allocated_capital,
       legacy.capital_deployed,legacy.open_reserved_entry_capital,
       legacy.open_mark_notional,legacy.realized_pnl,legacy.unrealized_pnl,
       legacy.realized_pnl+legacy.unrealized_pnl,legacy.pnl_7d,
       legacy.allocated_capital+COALESCE(legacy.realized_pnl,0),
       legacy.allocated_capital+COALESCE(legacy.realized_pnl,0),
       legacy.allocated_capital+COALESCE(legacy.realized_pnl,0)+legacy.unrealized_pnl,
       legacy.allocated_capital+COALESCE(legacy.realized_pnl,0)+legacy.unrealized_pnl-
         legacy.capital_deployed,
       legacy.closed_unknown_count,legacy.closed_verified_count,
       legacy.closed_unknown_count,legacy.closed_total_count,legacy.open_count,
       legacy.open_priced_count,legacy.open_unpriced_count,legacy.source,
       upper(COALESCE(p_report_currency,'USDT')),
       upper(COALESCE(p_report_currency,'USDT')),
       'STRATEGY',NULL::text,NULL::text,NULL::uuid,NULL::text,NULL::text,
       NULL::bigint,NULL::text,NULL::text,NULL::numeric,NULL::numeric,NULL::numeric,
       NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,
       NULL::numeric,NULL::numeric,NULL::numeric,NULL::bigint,NULL::text,
       false,NULL::text
  FROM legacy_rows AS legacy WHERE NOT p_strategy_accounting
UNION ALL
SELECT wallet.strategy_id,wallet.strategy_name,wallet.frozen_allocated_budget,
       NULL::numeric,NULL::numeric,NULL::numeric,wallet.contribution,NULL::numeric,
       NULL::numeric,NULL::numeric,
       wallet.opening_allocation+wallet.capital_transfers+wallet.contribution,
       wallet.opening_allocation+wallet.capital_transfers+wallet.contribution,
       NULL::numeric,NULL::numeric,0::bigint,0::bigint,0::bigint,0::bigint,
       0::bigint,0::bigint,0::bigint,'strategy_capital_pnl_summary:epoch_journal',
       upper(COALESCE(p_report_currency,'USDT')),
       upper(COALESCE(p_report_currency,'USDT')),
       'STRATEGY',wallet.pool_key,wallet.pool_kind,wallet.epoch_id,wallet.epoch_state,
       wallet.eligibility_state,wallet.allocation_version,wallet.strategy_config_hash,
       wallet.activation_state,wallet.allocation_pct,wallet.opening_allocation,
       wallet.capital_transfers,wallet.frozen_allocated_budget,wallet.trade_realized_pnl,
       wallet.fee_pnl,wallet.funding_pnl,wallet.correction_pnl,
       wallet.opening_allocation+wallet.capital_transfers+wallet.contribution,
       wallet.unattributed_balance,wallet.rounding_balance,wallet.contribution,
       wallet.contribution_rank::bigint,'UNREALIZED_AND_DEPLOYED_UNAVAILABLE',
       wallet.display_ready,wallet.unavailable_reason
  FROM ranked_wallets AS wallet WHERE p_strategy_accounting
UNION ALL
SELECT NULL::text,NULL::text,NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,
       NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,
       NULL::numeric,NULL::numeric,0::bigint,0::bigint,0::bigint,0::bigint,0::bigint,
       0::bigint,0::bigint,'strategy_capital_pnl_summary:epoch_journal',
       upper(COALESCE(p_report_currency,'USDT')),
       upper(COALESCE(p_report_currency,'USDT')),
       'POOL_STATUS',ready.pool_key,ready.pool_kind,ready.epoch_id,ready.epoch_state,
       ready.eligibility_state,NULL::bigint,ready.allocation_config_hash,NULL::text,
       NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,
       NULL::numeric,NULL::numeric,NULL::numeric,ready.unattributed_balance,
       ready.rounding_balance,NULL::numeric,NULL::bigint,
       'UNREALIZED_AND_DEPLOYED_UNAVAILABLE',ready.display_ready,ready.unavailable_reason
  FROM readiness_status AS ready WHERE p_strategy_accounting
$function$;
ALTER FUNCTION public.strategy_capital_pnl_summary(text,date,text,boolean)
    OWNER TO accounting_owner;
GRANT SELECT ON TABLE public.strategies, public.equity_snapshots, public.live_trades,
    public.nt_core_portfolio_snapshots
    TO accounting_owner;
REVOKE ALL ON FUNCTION public.strategy_capital_pnl_summary(text,date,text,boolean)
    FROM PUBLIC, strategy_user, marketdata_reader, accounting_coordinator,
         accounting_ingest, accounting_reader;
GRANT EXECUTE ON FUNCTION public.strategy_capital_pnl_summary(text,date,text,boolean)
    TO accounting_manager;

DO $relay_grant$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'relay_rw') THEN
        EXECUTE 'GRANT EXECUTE ON FUNCTION public.strategy_capital_pnl_summary(text,date,text,boolean) TO relay_rw';
    END IF;
END
$relay_grant$;
""")


def _restore_legacy_strategy_capital_pnl_summary() -> None:
    """Restore revision-013's two-argument compatibility shape on downgrade."""
    op.execute(
        "DROP FUNCTION IF EXISTS public.strategy_capital_pnl_summary(text,date,text,boolean)"
    )
    op.execute(r"""
CREATE FUNCTION public.strategy_capital_pnl_summary(
    p_report_currency text DEFAULT 'USDT',
    p_trade_date_override date DEFAULT NULL
)
RETURNS TABLE (
    strategy_id text,strategy_name text,allocated_capital numeric,
    capital_deployed numeric,open_reserved_entry_capital numeric,
    open_mark_notional numeric,realized_pnl numeric,unrealized_pnl numeric,
    net_pnl numeric,pnl_7d numeric,realized_capital numeric,current_capital numeric,
    marked_equity numeric,capital_available numeric,unknown_pnl_rows bigint,
    closed_verified_count bigint,closed_unknown_count bigint,closed_total_count bigint,
    open_count bigint,open_priced_count bigint,open_unpriced_count bigint,
    accounting_source text,report_currency text,capital_currency text
)
LANGUAGE sql STABLE AS $function$
WITH latest_equity AS (
    SELECT DISTINCT ON (strategy_id) strategy_id,equity,open_pnl
      FROM public.equity_snapshots ORDER BY strategy_id,id DESC
),
trade_pnl AS (
    SELECT lt.strategy_id,
           sum(CASE WHEN lt.status='open' THEN COALESCE(
               lt.stake_amount::numeric,
               abs(COALESCE(lt.qty_num,lt.qty::numeric,0) *
                   COALESCE(NULLIF(COALESCE(lt.entry_price_num,lt.entry_price::numeric),0),0)),
               0) ELSE 0 END) AS open_reserved_entry_capital,
           sum(CASE WHEN lt.status='open' THEN abs(
               COALESCE(lt.qty_num,lt.qty::numeric,0) * COALESCE(
                   NULLIF(lt.current_price::numeric,0),
                   NULLIF(COALESCE(lt.entry_price_num,lt.entry_price::numeric),0),0
               )) ELSE 0 END) AS open_mark_notional,
           sum(CASE WHEN lt.status='open' THEN COALESCE(lt.upnl_usdt::numeric,0)
                    ELSE 0 END) AS live_trade_unrealized_pnl,
           sum(CASE WHEN lt.status<>'open' AND (
                    p_trade_date_override IS NULL OR
                    (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                     AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override)
               THEN public.verified_realized_pnl(
                   p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
                   lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
                   lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
               ) END) AS realized_pnl,
           sum(CASE WHEN lt.status<>'open' AND (
                    (p_trade_date_override IS NULL AND lt.exit_ts >= now()-interval '7 days') OR
                    (p_trade_date_override IS NOT NULL AND
                     (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                      AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override))
               THEN public.verified_realized_pnl(
                   p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
                   lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
                   lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
               ) END) AS pnl_7d,
           count(*) FILTER (WHERE lt.status<>'open' AND (
               p_trade_date_override IS NULL OR
               (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override
           )) AS closed_total_count,
           count(*) FILTER (WHERE lt.status<>'open' AND (
               p_trade_date_override IS NULL OR
               (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override
           ) AND public.verified_realized_pnl(
               p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
               lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
               lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
           ) IS NOT NULL) AS closed_verified_count,
           count(*) FILTER (WHERE lt.status<>'open' AND (
               p_trade_date_override IS NULL OR
               (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override
           ) AND public.verified_realized_pnl(
               p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
               lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
               lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
           ) IS NULL) AS closed_unknown_count,
           count(*) FILTER (WHERE lt.status='open') AS open_count,
           count(*) FILTER (WHERE lt.status='open' AND lt.current_price IS NOT NULL
                            AND lt.upnl_usdt IS NOT NULL) AS open_priced_count,
           count(*) FILTER (WHERE lt.status='open' AND (lt.current_price IS NULL
                            OR lt.upnl_usdt IS NULL)) AS open_unpriced_count
      FROM public.live_trades AS lt GROUP BY lt.strategy_id
),
projected AS (
    SELECT s.id AS strategy_id,s.display_name AS strategy_name,
           COALESCE(s.initial_equity,0)::numeric AS allocated_capital,
           COALESCE(t.open_reserved_entry_capital,0) AS open_reserved_entry_capital,
           COALESCE(t.open_mark_notional,0) AS open_mark_notional,
           COALESCE(t.realized_pnl,0) AS realized_pnl,
           COALESCE(e.open_pnl,t.live_trade_unrealized_pnl,0) AS unrealized_pnl,
           COALESCE(t.pnl_7d,0) AS pnl_7d,
           COALESCE(t.closed_verified_count,0) AS closed_verified_count,
           COALESCE(t.closed_unknown_count,0) AS closed_unknown_count,
           COALESCE(t.closed_total_count,0) AS closed_total_count,
           COALESCE(t.open_count,0) AS open_count,
           COALESCE(t.open_priced_count,0) AS open_priced_count,
           COALESCE(t.open_unpriced_count,0) AS open_unpriced_count,
           CASE WHEN e.strategy_id IS NULL
                THEN 'capital_summary_db_function:live_trades_open_pnl_fallback'
                ELSE 'capital_summary_db_function:equity_snapshot_open_pnl' END AS source
      FROM public.strategies AS s
      LEFT JOIN trade_pnl AS t ON t.strategy_id=s.id
      LEFT JOIN latest_equity AS e ON e.strategy_id=s.id
)
SELECT projected.strategy_id,projected.strategy_name,projected.allocated_capital,
       projected.open_reserved_entry_capital,projected.open_reserved_entry_capital,
       projected.open_mark_notional,projected.realized_pnl,projected.unrealized_pnl,
       projected.realized_pnl+projected.unrealized_pnl,projected.pnl_7d,
       projected.allocated_capital+projected.realized_pnl,
       projected.allocated_capital+projected.realized_pnl,
       projected.allocated_capital+projected.realized_pnl+projected.unrealized_pnl,
       projected.allocated_capital+projected.realized_pnl-
         projected.open_reserved_entry_capital,
       projected.closed_unknown_count,projected.closed_verified_count,
       projected.closed_unknown_count,projected.closed_total_count,
       projected.open_count,projected.open_priced_count,projected.open_unpriced_count,
       projected.source,upper(COALESCE(p_report_currency,'USDT')),
       upper(COALESCE(p_report_currency,'USDT'))
  FROM projected ORDER BY projected.strategy_name
$function$;
""")


def _add_order_event_columns() -> None:
    columns = (
        sa.Column("request_id", sa.Text()),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True)),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True)),
        sa.Column("position_side", sa.Text()),
        _amount("desired_capital"),
        _amount("desired_quantity"),
        _amount("desired_notional"),
        _amount("requested_leverage"),
        sa.Column("margin_mode", sa.Text()),
        _amount("price_evidence"),
        sa.Column("price_evidence_source", sa.Text()),
        sa.Column("price_evidence_at", sa.DateTime(timezone=True)),
        sa.Column("intent_config_hash", sa.Text()),
        sa.Column("venue_trade_id", sa.Text()),
        sa.Column("venue_fill_id", sa.Text()),
        sa.Column("venue_event_id", sa.Text()),
        sa.Column("position_id", sa.Text()),
        sa.Column("venue_position_id", sa.Text()),
        sa.Column("commission_asset", sa.Text()),
        sa.Column("commission_currency", sa.Text()),
        _amount("commission_amount"),
        _amount("fee_price"),
        sa.Column("fee_price_source", sa.Text()),
        sa.Column("fee_price_at", sa.DateTime(timezone=True)),
    )
    for column in columns:
        op.add_column("order_events", column, schema="public")

    op.create_foreign_key(
        "fk_order_events_strategy_accounting_pool",
        "order_events", "accounting_pools", ["pool_id"], ["id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_order_events_strategy_accounting_epoch_pool",
        "order_events", "accounting_epochs", ["epoch_id", "pool_id"], ["id", "pool_id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_order_events_strategy_position_side",
        "order_events",
        "position_side IS NULL OR position_side IN ('LONG','SHORT','BOTH')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_order_events_entry_intent_evidence",
        "order_events",
        "event_type <> 'ENTRY_INTENT' OR ("
        "request_id IS NOT NULL AND length(trim(request_id)) > 0 "
        "AND pool_id IS NOT NULL AND epoch_id IS NOT NULL "
        "AND side IS NOT NULL AND side IN ('BUY','SELL') "
        "AND position_side IS NOT NULL AND position_side IN ('LONG','SHORT','BOTH') "
        "AND desired_capital IS NOT NULL AND desired_capital >= 0 "
        "AND desired_quantity IS NOT NULL AND desired_quantity > 0 "
        "AND desired_notional IS NOT NULL AND desired_notional >= 0 "
        "AND ((requested_leverage IS NULL AND margin_mode IS NULL) OR "
        "(requested_leverage IS NOT NULL AND requested_leverage > 0 "
        "AND margin_mode IS NOT NULL AND length(trim(margin_mode)) > 0)) "
        "AND intent_config_hash IS NOT NULL AND length(trim(intent_config_hash)) > 0)",
        schema="public",
    )
    op.create_index(
        "uq_order_events_entry_intent_request",
        "order_events", ["pool_id", "strategy_id", "request_id"], unique=True,
        postgresql_where=sa.text("event_type = 'ENTRY_INTENT'"), schema="public",
    )
    op.create_index(
        "uq_order_events_entry_intent_client",
        "order_events", ["pool_id", "strategy_id", "client_order_id"], unique=True,
        postgresql_where=sa.text("event_type = 'ENTRY_INTENT'"), schema="public",
    )
    op.create_index(
        "uq_order_events_venue_trade_replay",
        "order_events", ["pool_id", "instrument_id", "venue_trade_id"], unique=True,
        postgresql_where=sa.text("venue_trade_id IS NOT NULL"), schema="public",
    )
    op.create_index(
        "uq_order_events_venue_fill_replay",
        "order_events", ["pool_id", "instrument_id", "venue_fill_id"], unique=True,
        postgresql_where=sa.text("venue_fill_id IS NOT NULL"), schema="public",
    )
    op.create_index(
        "uq_order_events_venue_event_replay",
        "order_events", ["pool_id", "instrument_id", "venue_event_id"], unique=True,
        postgresql_where=sa.text("venue_event_id IS NOT NULL"), schema="public",
    )
    op.create_check_constraint(
        "ck_order_events_venue_trade_identity",
        "order_events",
        "venue_trade_id IS NULL OR (pool_id IS NOT NULL "
        "AND venue_order_id IS NOT NULL AND length(trim(venue_order_id)) > 0)",
        schema="public",
    )
    op.create_check_constraint(
        "ck_order_events_venue_fill_identity",
        "order_events",
        "venue_fill_id IS NULL OR (pool_id IS NOT NULL "
        "AND venue_order_id IS NOT NULL AND length(trim(venue_order_id)) > 0)",
        schema="public",
    )
    op.create_check_constraint(
        "ck_order_events_venue_event_identity",
        "order_events",
        "venue_event_id IS NULL OR (pool_id IS NOT NULL "
        "AND venue_order_id IS NOT NULL AND length(trim(venue_order_id)) > 0)",
        schema="public",
    )


def _extend_claims() -> None:
    op.execute(
        "DROP INDEX IF EXISTS public.uq_strategy_instrument_claims_one_active_owner"
    )
    op.execute(
        "ALTER TABLE public.strategy_instrument_claims "
        "DROP CONSTRAINT strategy_instrument_claims_pkey"
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "claim_id", postgresql.UUID(as_uuid=True), nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        schema="public",
    )
    op.add_column("strategy_instrument_claims", sa.Column("request_id", sa.Text()), schema="public")
    op.add_column("strategy_instrument_claims", sa.Column("pool_key", sa.Text()), schema="public")
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True)),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("position_side", sa.Text(), server_default=sa.text("'BOTH'")),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims", sa.Column("venue_position_id", sa.Text()), schema="public"
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("reservation_id", postgresql.UUID(as_uuid=True)),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column("lifecycle_state", sa.Text(), server_default=sa.text("'ACTIVE'")),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        schema="public",
    )
    op.add_column(
        "strategy_instrument_claims", sa.Column("released_at", sa.DateTime(timezone=True)),
        schema="public",
    )
    op.execute(r"""
UPDATE public.strategy_instrument_claims
   SET request_id = 'legacy:' || strategy_id || ':' || instrument_id,
       pool_key = CASE lower(account_type)
           WHEN 'futures' THEN CASE WHEN upper(venue) = 'BINANCE'
               THEN 'binance_usdtm_futures' ELSE lower(venue) || '_usdtm_futures' END
           WHEN 'spot' THEN CASE WHEN upper(venue) = 'BINANCE'
               THEN 'binance_spot' ELSE lower(venue) || '_spot' END
           ELSE lower(venue) || '_' || lower(account_type)
       END,
       position_side = 'BOTH',
       venue_position_id = NULL,
       lifecycle_state = CASE WHEN active THEN 'ACTIVE' ELSE 'RELEASED' END,
       created_at = updated_at,
       released_at = CASE WHEN active THEN NULL ELSE updated_at END
""")
    op.alter_column("strategy_instrument_claims", "request_id", nullable=False, schema="public")
    op.alter_column("strategy_instrument_claims", "pool_key", nullable=False, schema="public")
    op.alter_column("strategy_instrument_claims", "position_side", nullable=False, schema="public")
    op.alter_column("strategy_instrument_claims", "lifecycle_state", nullable=False, schema="public")
    op.create_primary_key(
        "strategy_instrument_claims_pkey",
        "strategy_instrument_claims", ["claim_id"], schema="public",
    )
    op.create_foreign_key(
        "fk_strategy_instrument_claims_epoch",
        "strategy_instrument_claims", "accounting_epochs", ["epoch_id"], ["id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_strategy_instrument_claims_request",
        "strategy_instrument_claims", ["pool_key", "request_id"], schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_position_side",
        "strategy_instrument_claims",
        "position_side IN ('LONG','SHORT','BOTH')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_native_identity",
        "strategy_instrument_claims",
        "((position_side = 'BOTH' AND venue_position_id IS NULL) OR "
        "(position_side IN ('LONG','SHORT') AND venue_position_id IS NOT NULL "
        "AND venue_position_id = instrument_id || '-' || position_side))",
        schema="public",
    )
    op.create_check_constraint(
        "ck_strategy_instrument_claims_lifecycle",
        "strategy_instrument_claims",
        "lifecycle_state IN ('PROVISIONAL','ACTIVE','RELEASING','RELEASED','RECOVERY_REQUIRED') "
        "AND active = (lifecycle_state <> 'RELEASED')",
        schema="public",
    )
    op.execute("""
CREATE INDEX idx_strategy_instrument_claims_active_native
ON public.strategy_instrument_claims (
    lower(pool_key), upper(instrument_id), position_side
)
WHERE active IS TRUE AND lifecycle_state <> 'RELEASED'
""")


def _extend_attribution_links() -> None:
    op.add_column(
        "accounting_journal_events",
        sa.Column("source_evidence_event_id", sa.BigInteger()),
        schema="public",
    )
    op.create_foreign_key(
        "fk_accounting_journal_source_evidence",
        "accounting_journal_events", "venue_account_events",
        ["source_evidence_event_id"], ["id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )
    # Phase-2 Spot sources already have one directly-linked base leg and
    # source-null economic siblings. Backfill only an exact unique
    # pool/epoch/time/venue-identity match before enabling new attribution.
    op.execute(r"""
DO $spot_sibling_preflight$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM public.accounting_journal_events AS event
         WHERE event.source_event_id IS NULL
           AND event.compensates_event_id IS NULL
           AND left(event.idempotency_key,6)='venue:'
           AND (
               SELECT count(*) FROM public.venue_account_events AS source
                WHERE source.pool_id=event.pool_id
                  AND source.epoch_id=event.epoch_id
                  AND source.event_type='SPOT_TRADE'
                  AND source.event_time=event.event_time
                  AND substring(
                      event.idempotency_key FROM 7 FOR length(source.venue_identity)
                  )=source.venue_identity
                  AND substring(
                      event.idempotency_key FROM 7+length(source.venue_identity) FOR 1
                  )=':'
           ) <> 1
    ) THEN
        RAISE EXCEPTION 'ambiguous pre-014 Spot journal sibling source evidence'
            USING ERRCODE='23514';
    END IF;
END
$spot_sibling_preflight$;
ALTER TABLE public.accounting_journal_events
    DISABLE TRIGGER USER;
WITH exact_source AS (
    SELECT event.id AS journal_id,min(source.id) AS source_id
      FROM public.accounting_journal_events AS event
      JOIN public.venue_account_events AS source
        ON source.pool_id=event.pool_id AND source.epoch_id=event.epoch_id
       AND source.event_type='SPOT_TRADE'
       AND source.event_time=event.event_time
       AND substring(event.idempotency_key FROM 7 FOR length(source.venue_identity))
           = source.venue_identity
       AND substring(
           event.idempotency_key FROM 7+length(source.venue_identity) FOR 1
       )=':'
     WHERE event.source_event_id IS NULL
       AND event.compensates_event_id IS NULL
       AND left(event.idempotency_key,6)='venue:'
     GROUP BY event.id HAVING count(*)=1
)
UPDATE public.accounting_journal_events AS event
   SET source_evidence_event_id=exact_source.source_id
  FROM exact_source WHERE event.id=exact_source.journal_id;
ALTER TABLE public.accounting_journal_events
    ENABLE TRIGGER USER;
""")
    op.add_column(
        "accounting_journal_events",
        sa.Column("reclassifies_event_id", postgresql.UUID(as_uuid=True)),
        schema="public",
    )
    op.create_foreign_key(
        "fk_accounting_journal_reclassification_domain",
        "accounting_journal_events",
        "accounting_journal_events",
        ["reclassifies_event_id", "pool_id", "epoch_id", "currency", "asset"],
        ["id", "pool_id", "epoch_id", "currency", "asset"],
        source_schema="public",
        referent_schema="public",
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_accounting_journal_one_reclassification",
        "accounting_journal_events",
        ["reclassifies_event_id"],
        schema="public",
    )
    op.create_check_constraint(
        "ck_accounting_journal_reclassification_shape",
        "accounting_journal_events",
        "reclassifies_event_id IS NULL OR (source_event_id IS NULL "
        "AND source_evidence_event_id IS NULL "
        "AND compensates_event_id IS NULL AND amount = 0 "
        "AND event_type IN ('TRADE_REALIZED_PNL','COMMISSION','FUNDING'))",
        schema="public",
    )


def _extend_funding_adjustments() -> None:
    op.alter_column(
        "funding_adjustments", "pnl_change", schema="public",
        existing_type=sa.Numeric(20, 8), nullable=True,
    )
    for column in (
        sa.Column("position_side", sa.Text()),
        _amount("signed_quantity"),
        sa.Column("quantity_at_ns", sa.BigInteger()),
        sa.Column("expected_leg_count", sa.Integer()),
        sa.Column("margin_type", sa.Text()),
        sa.Column("evidence_source", sa.Text()),
    ):
        op.add_column("funding_adjustments", column, schema="public")
    op.create_check_constraint(
        "ck_funding_adjustments_exact_snapshot",
        "funding_adjustments",
        "(pnl_change IS NOT NULL AND position_side IS NULL "
        "AND signed_quantity IS NULL AND quantity_at_ns IS NULL "
        "AND expected_leg_count IS NULL AND margin_type IS NULL "
        "AND evidence_source IS NULL) "
        "OR (adjustment_type = 2 "
        "AND position_side IN ('LONG','SHORT') "
        "AND ((position_side='LONG' AND signed_quantity > 0) "
        "OR (position_side='SHORT' AND signed_quantity < 0)) "
        "AND quantity_at_ns = ts_event AND expected_leg_count > 0 "
        "AND margin_type = 'ISOLATED' "
        "AND evidence_source = 'BINANCE_ACCOUNT_UPDATE_FUNDING_FEE')",
        schema="public",
    )
    op.create_index(
        "uq_funding_adjustments_boundary_leg",
        "funding_adjustments",
        ["position_id", "ts_event", "adjustment_type"],
        unique=True,
        schema="public",
        postgresql_where=sa.text(
            "evidence_source = 'BINANCE_ACCOUNT_UPDATE_FUNDING_FEE'"
        ),
    )


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.add_column(
        "account_reconciliation_runs",
        sa.Column("reset_allocation_config", postgresql.JSONB()),
        schema="public",
    )

    op.create_table(
        "strategy_capital_allocations",
        sa.Column(
            "allocation_id", postgresql.UUID(as_uuid=True), primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pool_key", sa.Text(), nullable=False),
        sa.Column("strategy_id", sa.Text(), nullable=False),
        sa.Column("allocation_pct", sa.Numeric(9, 6)),
        sa.Column("allocation_version", sa.BigInteger(), nullable=False),
        sa.Column("allocation_config_hash", sa.Text(), nullable=False),
        sa.Column("activation_state", sa.Text(), nullable=False),
        sa.Column("activation_journal_event_id", postgresql.UUID(as_uuid=True)),
        _amount("opening_allocation", nullable=False),
        _amount("approved_capital_transfers", nullable=False, default="0"),
        sa.Column(
            "frozen_allocated_budget", sa.Numeric(38, 18),
            sa.Computed("opening_allocation + approved_capital_transfers", persisted=True),
        ),
        sa.Column("effective_at", sa.DateTime(timezone=True)),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("audit_identity", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["public.accounting_pools.id"],
            name="fk_strategy_capital_allocations_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_strategy_capital_allocations_epoch_pool", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["activation_journal_event_id"], ["public.accounting_journal_events.id"],
            name="fk_strategy_capital_allocation_activation_journal", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "pool_id", "epoch_id", "strategy_id", "allocation_version",
            name="uq_strategy_capital_allocation_version",
        ),
        sa.UniqueConstraint(
            "pool_id", "audit_identity", name="uq_strategy_capital_allocation_audit",
        ),
        sa.CheckConstraint("length(trim(strategy_id)) > 0", name="ck_strategy_allocation_strategy"),
        sa.CheckConstraint("allocation_pct IS NULL OR allocation_pct >= 0", name="ck_strategy_allocation_pct_nonnegative"),
        sa.CheckConstraint("allocation_pct IS NULL OR allocation_pct <= 100", name="ck_strategy_allocation_pct_boundary"),
        sa.CheckConstraint("allocation_version > 0", name="ck_strategy_allocation_version"),
        sa.CheckConstraint("opening_allocation >= 0", name="ck_strategy_allocation_opening"),
        sa.CheckConstraint("opening_allocation + approved_capital_transfers >= 0", name="ck_strategy_allocation_frozen"),
        sa.CheckConstraint(
            "activation_state IN ('SHADOW','ACTIVE','SUPERSEDED')",
            name="ck_strategy_allocation_activation_state",
        ),
        sa.CheckConstraint(
            "activation_state <> 'ACTIVE' OR (allocation_pct IS NOT NULL "
            "AND activated_at IS NOT NULL AND activation_journal_event_id IS NOT NULL)",
            name="ck_strategy_allocation_active_evidence",
        ),
        schema="public",
    )

    op.create_table(
        "strategy_inventory_lots",
        sa.Column(
            "lot_id", postgresql.UUID(as_uuid=True), primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("strategy_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        _amount("base_quantity", nullable=False),
        _amount("cost_amount", nullable=False),
        sa.Column("cost_currency", sa.Text(), nullable=False),
        _amount("remaining_base_quantity", nullable=False),
        _amount("remaining_cost_amount"),
        _amount("consumed_cost_amount"),
        _amount("fee_amount", nullable=False, default="0"),
        sa.Column("fee_asset", sa.Text()),
        sa.Column("fee_currency", sa.Text()),
        sa.Column("client_order_id", sa.Text(), nullable=False),
        sa.Column("venue_order_id", sa.Text(), nullable=False),
        sa.Column("trade_id", sa.Text(), nullable=False),
        sa.Column("venue_fill_id", sa.Text()),
        sa.Column("order_event_id", sa.BigInteger()),
        sa.Column("supersedes_lot_id", postgresql.UUID(as_uuid=True)),
        sa.Column("lot_state", sa.Text(), nullable=False, server_default=sa.text("'OPEN'")),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(["pool_id"], ["public.accounting_pools.id"], name="fk_strategy_inventory_lots_pool", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["epoch_id", "pool_id"], ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"], name="fk_strategy_inventory_lots_epoch_pool", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["order_event_id"], ["public.order_events.id"], name="fk_strategy_inventory_lots_order_event", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["supersedes_lot_id"], ["public.strategy_inventory_lots.lot_id"], name="fk_strategy_inventory_lots_history", ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "pool_id", "instrument_id", "trade_id",
            name="uq_strategy_inventory_lot_trade",
        ),
        sa.UniqueConstraint("supersedes_lot_id", name="uq_strategy_inventory_lot_successor"),
        sa.CheckConstraint("base_quantity > 0", name="ck_strategy_inventory_lot_base_qty"),
        sa.CheckConstraint("cost_amount >= 0", name="ck_strategy_inventory_lot_cost"),
        sa.CheckConstraint("remaining_base_quantity >= 0 AND remaining_base_quantity <= base_quantity", name="ck_strategy_inventory_lot_remaining"),
        sa.CheckConstraint(
            "(supersedes_lot_id IS NULL AND remaining_cost_amount IS NULL "
            "AND consumed_cost_amount IS NULL) OR "
            "(supersedes_lot_id IS NOT NULL AND remaining_cost_amount >= 0 "
            "AND consumed_cost_amount >= 0)",
            name="ck_strategy_inventory_lot_cost_history",
        ),
        sa.CheckConstraint("fee_amount >= 0", name="ck_strategy_inventory_lot_fee"),
        sa.CheckConstraint("lot_state IN ('OPEN','CLOSED','TRANSFERRED')", name="ck_strategy_inventory_lot_state"),
        schema="public",
    )

    _add_order_event_columns()
    _extend_claims()
    _extend_attribution_links()
    _extend_funding_adjustments()

    op.create_index(
        "uq_strategy_capital_allocation_active",
        "strategy_capital_allocations",
        ["pool_id", "epoch_id", "strategy_id"],
        unique=True,
        postgresql_where=sa.text("activation_state = 'ACTIVE'"),
        schema="public",
    )

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.is_canonical_house_account_key(p_account_key text)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE
SET search_path = pg_catalog, public, pg_temp
AS $function$
    SELECT p_account_key IN (
        'HOUSE/UNATTRIBUTED',
        'HOUSE/RESERVE',
        'HOUSE/ROUNDING',
        'HOUSE/UNALLOCATED_ASSETS',
        'HOUSE/RECONCILIATION'
    ) OR p_account_key LIKE 'HOUSE/INVENTORY:%'
$function$;
ALTER FUNCTION public.is_canonical_house_account_key(text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.is_canonical_house_account_key(text) FROM PUBLIC;
ALTER TABLE public.accounting_postings
ADD CONSTRAINT ck_accounting_posting_house_account_key
CHECK (account_scope <> 'HOUSE' OR public.is_canonical_house_account_key(account_key));
""")

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.validate_strategy_capital_allocation()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    active_total numeric(38,18);
    activation_posting_count bigint;
    strategy_posting_count bigint;
    reserve_posting_count bigint;
    rounding_posting_count bigint;
    authoritative_pool_key text;
    pool_eligibility text;
    epoch_state text;
    epoch_config_hash text;
    epoch_baseline numeric(38,18);
    unrounded_opening numeric(38,18);
    expected_opening numeric(38,18);
    opening_residual numeric(38,18);
    authoritative_opening numeric(38,18);
    authoritative_transfers numeric(38,18);
BEGIN
    IF TG_OP = 'UPDATE' AND (
        NEW.pool_id IS DISTINCT FROM OLD.pool_id OR
        NEW.epoch_id IS DISTINCT FROM OLD.epoch_id OR
        NEW.pool_key IS DISTINCT FROM OLD.pool_key OR
        NEW.strategy_id IS DISTINCT FROM OLD.strategy_id OR
        NEW.allocation_pct IS DISTINCT FROM OLD.allocation_pct OR
        NEW.allocation_version IS DISTINCT FROM OLD.allocation_version OR
        NEW.allocation_config_hash IS DISTINCT FROM OLD.allocation_config_hash OR
        NEW.activation_journal_event_id IS DISTINCT FROM OLD.activation_journal_event_id OR
        NEW.opening_allocation IS DISTINCT FROM OLD.opening_allocation OR
        NEW.approved_capital_transfers IS DISTINCT FROM OLD.approved_capital_transfers OR
        NEW.actor IS DISTINCT FROM OLD.actor OR
        NEW.audit_identity IS DISTINCT FROM OLD.audit_identity OR
        NEW.created_at IS DISTINCT FROM OLD.created_at
    ) THEN
        RAISE EXCEPTION 'strategy capital allocation evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'strategy capital allocation evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.activation_state = 'ACTIVE' THEN
        PERFORM pg_catalog.pg_advisory_xact_lock(
            pg_catalog.hashtextextended(NEW.pool_id::text || E'\x1f' || NEW.epoch_id::text, 0)
        );
        SELECT COALESCE(sum(allocation_pct), 0)
          INTO active_total
          FROM public.strategy_capital_allocations
         WHERE pool_id = NEW.pool_id
           AND epoch_id = NEW.epoch_id
           AND activation_state = 'ACTIVE'
           AND allocation_id <> NEW.allocation_id;
        IF NEW.allocation_pct IS NULL OR active_total + NEW.allocation_pct > 100 THEN
            RAISE EXCEPTION 'active strategy allocation total exceeds 100 percent or is missing'
                USING ERRCODE = '23514';
        END IF;

        SELECT pool.pool_key,
               pool.eligibility_state,
               epoch.state,
               epoch.allocation_config_hash,
               epoch.baseline_wallet
          INTO authoritative_pool_key, pool_eligibility, epoch_state,
               epoch_config_hash, epoch_baseline
          FROM public.accounting_epochs AS epoch
          JOIN public.accounting_pools AS pool ON pool.id = epoch.pool_id
         WHERE epoch.id = NEW.epoch_id
           AND epoch.pool_id = NEW.pool_id;
        IF authoritative_pool_key IS DISTINCT FROM NEW.pool_key THEN
            RAISE EXCEPTION 'active strategy allocation pool key differs from accounting pool'
                USING ERRCODE = '23514';
        END IF;
        IF epoch_state IS DISTINCT FROM 'ACTIVE' THEN
            RAISE EXCEPTION 'active strategy allocation requires ACTIVE epoch state'
                USING ERRCODE = '23514';
        END IF;
        IF pool_eligibility IS DISTINCT FROM 'ELIGIBLE'
           AND COALESCE(current_setting(
               'nt.accounting_reset_allocation_activation', true
           ), 'off') <> 'on' THEN
            RAISE EXCEPTION 'active strategy allocation requires ELIGIBLE pool eligibility'
                USING ERRCODE = '23514';
        END IF;
        IF epoch_config_hash IS NULL
           OR NEW.allocation_config_hash IS DISTINCT FROM epoch_config_hash THEN
            RAISE EXCEPTION 'active strategy allocation config hash differs from epoch authority'
                USING ERRCODE = '23514';
        END IF;
        IF epoch_baseline IS NULL THEN
            RAISE EXCEPTION 'active strategy allocation requires an authoritative epoch baseline'
                USING ERRCODE = '23514';
        END IF;
        unrounded_opening := epoch_baseline * NEW.allocation_pct / 100;
        expected_opening := trunc(unrounded_opening, 3);
        opening_residual := unrounded_opening - expected_opening;
        IF NEW.opening_allocation IS DISTINCT FROM expected_opening THEN
            RAISE EXCEPTION 'active strategy allocation opening differs from epoch baseline percentage'
                USING ERRCODE = '23514';
        END IF;

        SELECT count(posting.id),
               count(posting.id) FILTER (
                   WHERE posting.account_scope = 'STRATEGY'
                     AND posting.account_key = NEW.strategy_id
                     AND posting.component = 'OPENING_ALLOCATION'
                     AND posting.amount = NEW.opening_allocation
               ),
               count(posting.id) FILTER (
                   WHERE posting.account_scope = 'HOUSE'
                     AND posting.account_key = 'HOUSE/RESERVE'
                     AND posting.component = 'OPENING_ALLOCATION'
                     AND posting.amount = -unrounded_opening
               ),
               count(posting.id) FILTER (
                   WHERE posting.account_scope = 'HOUSE'
                     AND posting.account_key = 'HOUSE/ROUNDING'
                     AND posting.component = 'ROUNDING'
                     AND posting.amount = opening_residual
               )
          INTO activation_posting_count, strategy_posting_count,
               reserve_posting_count, rounding_posting_count
          FROM public.accounting_journal_events AS event
          JOIN public.accounting_postings AS posting
            ON posting.journal_event_id = event.id
         WHERE event.id = NEW.activation_journal_event_id
           AND event.pool_id = NEW.pool_id
           AND event.epoch_id = NEW.epoch_id
           AND event.event_type = 'OPENING_ALLOCATION'
           AND event.amount = 0;
        IF activation_posting_count <> (CASE WHEN opening_residual = 0 THEN 2 ELSE 3 END)
           OR strategy_posting_count <> 1
           OR reserve_posting_count <> 1
           OR rounding_posting_count <> (CASE WHEN opening_residual = 0 THEN 0 ELSE 1 END) THEN
            RAISE EXCEPTION 'active strategy allocation requires canonical journal evidence'
                USING ERRCODE = '23514';
        END IF;

        SELECT COALESCE(sum(posting.amount) FILTER (
                   WHERE posting.component = 'OPENING_ALLOCATION'
               ), 0),
               COALESCE(sum(posting.amount) FILTER (
                   WHERE posting.component = 'CAPITAL_TRANSFER'
               ), 0)
          INTO authoritative_opening, authoritative_transfers
          FROM public.accounting_postings AS posting
         WHERE posting.pool_id = NEW.pool_id
           AND posting.epoch_id = NEW.epoch_id
           AND posting.account_scope = 'STRATEGY'
           AND posting.account_key = NEW.strategy_id
           AND posting.component IN ('OPENING_ALLOCATION','CAPITAL_TRANSFER');
        IF authoritative_opening IS DISTINCT FROM NEW.opening_allocation
           OR authoritative_transfers IS DISTINCT FROM NEW.approved_capital_transfers THEN
            RAISE EXCEPTION 'active strategy allocation frozen budget differs from journal evidence'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_strategy_capital_allocation() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_strategy_capital_allocation() FROM PUBLIC;
CREATE TRIGGER trg_validate_strategy_capital_allocation
BEFORE INSERT OR UPDATE OR DELETE ON public.strategy_capital_allocations
FOR EACH ROW EXECUTE FUNCTION public.validate_strategy_capital_allocation();

CREATE OR REPLACE FUNCTION public.protect_strategy_inventory_lot()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    pool_kind text;
BEGIN
    IF TG_OP IN ('UPDATE','DELETE') THEN
        RAISE EXCEPTION 'strategy inventory lot history is immutable'
            USING ERRCODE = '55000';
    END IF;
    SELECT pool.pool_kind INTO pool_kind
      FROM public.accounting_pools AS pool WHERE pool.id = NEW.pool_id;
    IF pool_kind IS DISTINCT FROM 'SPOT' THEN
        RAISE EXCEPTION 'strategy inventory lots are Spot-only'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_strategy_inventory_lot() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_strategy_inventory_lot() FROM PUBLIC;
CREATE TRIGGER trg_protect_strategy_inventory_lot
BEFORE INSERT OR UPDATE OR DELETE ON public.strategy_inventory_lots
FOR EACH ROW EXECUTE FUNCTION public.protect_strategy_inventory_lot();

CREATE OR REPLACE FUNCTION public.attach_spot_journal_source_evidence()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    matched_id bigint;
    matched_count integer;
BEGIN
    IF NEW.source_event_id IS NULL
       AND NEW.source_evidence_event_id IS NULL
       AND NEW.compensates_event_id IS NULL
       AND NEW.reclassifies_event_id IS NULL
       AND left(NEW.idempotency_key,6)='venue:' THEN
        SELECT min(source.id),count(*) INTO matched_id,matched_count
          FROM public.venue_account_events AS source
         WHERE source.pool_id=NEW.pool_id AND source.epoch_id=NEW.epoch_id
           AND source.event_type='SPOT_TRADE'
           AND source.event_time=NEW.event_time
           AND substring(NEW.idempotency_key FROM 7 FOR length(source.venue_identity))
               = source.venue_identity
           AND substring(
               NEW.idempotency_key FROM 7+length(source.venue_identity) FOR 1
           )=':';
        IF matched_count <> 1 THEN
            RAISE EXCEPTION 'Spot journal sibling lacks one exact venue source'
                USING ERRCODE='23514';
        END IF;
        NEW.source_evidence_event_id := matched_id;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.attach_spot_journal_source_evidence() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.attach_spot_journal_source_evidence() FROM PUBLIC;
CREATE TRIGGER trg_attach_spot_journal_source_evidence
BEFORE INSERT ON public.accounting_journal_events
FOR EACH ROW EXECUTE FUNCTION public.attach_spot_journal_source_evidence();

CREATE OR REPLACE FUNCTION public.protect_strategy_order_event_evidence()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF TG_OP = 'UPDATE'
       AND current_user = 'accounting_owner'
       AND current_setting('nt.strategy_fill_evidence_enrichment', true) = 'on' THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' AND (
       OLD.event_type = 'ENTRY_INTENT'
       OR OLD.request_id IS NOT NULL
       OR OLD.pool_id IS NOT NULL
       OR OLD.epoch_id IS NOT NULL
       OR OLD.position_side IS NOT NULL
       OR OLD.desired_capital IS NOT NULL
       OR OLD.desired_quantity IS NOT NULL
       OR OLD.desired_notional IS NOT NULL
       OR OLD.requested_leverage IS NOT NULL
       OR OLD.margin_mode IS NOT NULL
       OR OLD.price_evidence IS NOT NULL
       OR OLD.price_evidence_source IS NOT NULL
       OR OLD.price_evidence_at IS NOT NULL
       OR OLD.intent_config_hash IS NOT NULL
       OR OLD.venue_trade_id IS NOT NULL
       OR OLD.venue_fill_id IS NOT NULL
       OR OLD.venue_event_id IS NOT NULL
       OR OLD.position_id IS NOT NULL
       OR OLD.venue_position_id IS NOT NULL
       OR OLD.commission_asset IS NOT NULL
       OR OLD.commission_currency IS NOT NULL
       OR OLD.commission_amount IS NOT NULL
       OR OLD.fee_price IS NOT NULL
       OR OLD.fee_price_source IS NOT NULL
       OR OLD.fee_price_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'strategy order intent and financial evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF NEW.event_type IS DISTINCT FROM OLD.event_type
       OR NEW.strategy_id IS DISTINCT FROM OLD.strategy_id
       OR NEW.instrument_id IS DISTINCT FROM OLD.instrument_id
       OR NEW.client_order_id IS DISTINCT FROM OLD.client_order_id
       OR NEW.side IS DISTINCT FROM OLD.side
       OR NEW.request_id IS DISTINCT FROM OLD.request_id
       OR NEW.pool_id IS DISTINCT FROM OLD.pool_id
       OR NEW.epoch_id IS DISTINCT FROM OLD.epoch_id
       OR NEW.position_side IS DISTINCT FROM OLD.position_side
       OR NEW.desired_capital IS DISTINCT FROM OLD.desired_capital
       OR NEW.desired_quantity IS DISTINCT FROM OLD.desired_quantity
       OR NEW.desired_notional IS DISTINCT FROM OLD.desired_notional
       OR NEW.requested_leverage IS DISTINCT FROM OLD.requested_leverage
       OR NEW.margin_mode IS DISTINCT FROM OLD.margin_mode
       OR NEW.price_evidence IS DISTINCT FROM OLD.price_evidence
       OR NEW.price_evidence_source IS DISTINCT FROM OLD.price_evidence_source
       OR NEW.price_evidence_at IS DISTINCT FROM OLD.price_evidence_at
       OR NEW.intent_config_hash IS DISTINCT FROM OLD.intent_config_hash
       OR NEW.venue_trade_id IS DISTINCT FROM OLD.venue_trade_id
       OR NEW.venue_fill_id IS DISTINCT FROM OLD.venue_fill_id
       OR NEW.venue_event_id IS DISTINCT FROM OLD.venue_event_id
       OR NEW.position_id IS DISTINCT FROM OLD.position_id
       OR NEW.venue_position_id IS DISTINCT FROM OLD.venue_position_id
       OR NEW.commission_asset IS DISTINCT FROM OLD.commission_asset
       OR NEW.commission_currency IS DISTINCT FROM OLD.commission_currency
       OR NEW.commission_amount IS DISTINCT FROM OLD.commission_amount
       OR NEW.fee_price IS DISTINCT FROM OLD.fee_price
       OR NEW.fee_price_source IS DISTINCT FROM OLD.fee_price_source
       OR NEW.fee_price_at IS DISTINCT FROM OLD.fee_price_at THEN
        RAISE EXCEPTION 'strategy order intent and financial evidence is immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_strategy_order_event_evidence() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_strategy_order_event_evidence() FROM PUBLIC;
CREATE TRIGGER trg_protect_strategy_order_event_evidence
BEFORE UPDATE OR DELETE ON public.order_events
FOR EACH ROW EXECUTE FUNCTION public.protect_strategy_order_event_evidence();

CREATE OR REPLACE FUNCTION public.protect_strategy_funding_evidence()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF TG_OP = 'DELETE' AND OLD.evidence_source IS NOT NULL THEN
        RAISE EXCEPTION 'exact strategy funding evidence is immutable'
            USING ERRCODE='55000';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF OLD.evidence_source IS NOT NULL
       AND (NEW.position_id IS DISTINCT FROM OLD.position_id
            OR NEW.strategy_id IS DISTINCT FROM OLD.strategy_id
            OR NEW.instrument_id IS DISTINCT FROM OLD.instrument_id
            OR NEW.adjustment_type IS DISTINCT FROM OLD.adjustment_type
            OR NEW.ts_event IS DISTINCT FROM OLD.ts_event
            OR NEW.ts_init IS DISTINCT FROM OLD.ts_init
            OR NEW.position_side IS DISTINCT FROM OLD.position_side
            OR NEW.signed_quantity IS DISTINCT FROM OLD.signed_quantity
            OR NEW.quantity_at_ns IS DISTINCT FROM OLD.quantity_at_ns
            OR NEW.expected_leg_count IS DISTINCT FROM OLD.expected_leg_count
            OR NEW.margin_type IS DISTINCT FROM OLD.margin_type
            OR NEW.evidence_source IS DISTINCT FROM OLD.evidence_source) THEN
        RAISE EXCEPTION 'exact strategy funding evidence is immutable'
            USING ERRCODE='55000';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_strategy_funding_evidence() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_strategy_funding_evidence() FROM PUBLIC;
CREATE TRIGGER trg_protect_strategy_funding_evidence
BEFORE UPDATE OR DELETE ON public.funding_adjustments
FOR EACH ROW EXECUTE FUNCTION public.protect_strategy_funding_evidence();

CREATE OR REPLACE FUNCTION public.validate_strategy_instrument_claim()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'strategy instrument claim history is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'UPDATE' AND (
       NEW.claim_id IS DISTINCT FROM OLD.claim_id OR
       NEW.request_id IS DISTINCT FROM OLD.request_id OR
       NEW.pool_key IS DISTINCT FROM OLD.pool_key OR
       NEW.epoch_id IS DISTINCT FROM OLD.epoch_id OR
       NEW.strategy_id IS DISTINCT FROM OLD.strategy_id OR
       NEW.instrument_id IS DISTINCT FROM OLD.instrument_id OR
       NEW.position_side IS DISTINCT FROM OLD.position_side OR
       NEW.venue_position_id IS DISTINCT FROM OLD.venue_position_id OR
       NEW.reservation_id IS DISTINCT FROM OLD.reservation_id OR
       NEW.created_at IS DISTINCT FROM OLD.created_at
    ) THEN
        RAISE EXCEPTION 'strategy instrument claim identity is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.active AND NEW.lifecycle_state <> 'RELEASED' THEN
        PERFORM pg_catalog.pg_advisory_xact_lock(
            pg_catalog.hashtextextended(
                pg_catalog.lower(NEW.pool_key) || E'\x1f' || pg_catalog.upper(NEW.instrument_id),
                0
            )
        );
        IF EXISTS (
            SELECT 1 FROM public.strategy_instrument_claims AS existing
             WHERE pg_catalog.lower(existing.pool_key) = pg_catalog.lower(NEW.pool_key)
               AND pg_catalog.upper(existing.instrument_id) = pg_catalog.upper(NEW.instrument_id)
               AND existing.claim_id <> NEW.claim_id
               AND existing.active
               AND existing.lifecycle_state <> 'RELEASED'
               AND (
                   existing.position_side = 'BOTH'
                   OR NEW.position_side = 'BOTH'
                   OR existing.position_side = NEW.position_side
               )
        ) THEN
            RAISE EXCEPTION 'conflicting strategy instrument claim for pool %, instrument %, side %',
                NEW.pool_key, NEW.instrument_id, NEW.position_side
                USING ERRCODE = '23505';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_strategy_instrument_claim() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_strategy_instrument_claim() FROM PUBLIC;
CREATE TRIGGER trg_validate_strategy_instrument_claim
BEFORE INSERT OR UPDATE OR DELETE ON public.strategy_instrument_claims
FOR EACH ROW EXECUTE FUNCTION public.validate_strategy_instrument_claim();

CREATE OR REPLACE FUNCTION public.record_strategy_entry_intent(
    p_pool_key text,
    p_strategy_id text,
    p_request_id text,
    p_client_order_id text,
    p_instrument_id text,
    p_side text,
    p_position_side text,
    p_trader_id text,
    p_desired_capital numeric,
    p_desired_quantity numeric,
    p_desired_notional numeric,
    p_requested_leverage numeric,
    p_margin_mode text,
    p_price_evidence numeric,
    p_price_evidence_source text,
    p_price_evidence_at timestamptz,
    p_intent_config_hash text,
    p_order_type text
) RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    target_pool_id uuid;
    target_epoch_id uuid;
    request_event_id bigint;
    client_event_id bigint;
    existing public.order_events%ROWTYPE;
    intent_time timestamptz := clock_timestamp();
    intent_time_ns bigint;
    normalized_desired_capital numeric(38,18);
    normalized_desired_quantity numeric(38,18);
    normalized_desired_notional numeric(38,18);
    normalized_requested_leverage numeric(38,18);
    normalized_price_evidence numeric(38,18);
BEGIN
    IF p_pool_key IS NULL OR length(trim(p_pool_key)) = 0
       OR p_strategy_id IS NULL OR length(trim(p_strategy_id)) = 0
       OR p_request_id IS NULL OR length(trim(p_request_id)) = 0
       OR p_client_order_id IS NULL OR length(trim(p_client_order_id)) = 0
       OR p_instrument_id IS NULL OR length(trim(p_instrument_id)) = 0
       OR p_side IS NULL OR upper(p_side) NOT IN ('BUY','SELL')
       OR p_position_side IS NULL OR upper(p_position_side) NOT IN ('LONG','SHORT','BOTH')
       OR p_desired_capital IS NULL OR p_desired_capital < 0
       OR p_desired_quantity IS NULL OR p_desired_quantity <= 0
       OR p_desired_notional IS NULL OR p_desired_notional < 0
       OR ((p_requested_leverage IS NULL) <> (p_margin_mode IS NULL))
       OR (p_requested_leverage IS NOT NULL AND p_requested_leverage <= 0)
       OR p_desired_capital IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_desired_quantity IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_desired_notional IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_requested_leverage IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_price_evidence IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR (p_margin_mode IS NOT NULL AND length(trim(p_margin_mode)) = 0)
       OR p_intent_config_hash IS NULL OR length(trim(p_intent_config_hash)) = 0 THEN
        RAISE EXCEPTION 'invalid strategy entry intent evidence'
            USING ERRCODE = '22023';
    END IF;

    BEGIN
        normalized_desired_capital := p_desired_capital::numeric(38,18);
        normalized_desired_quantity := p_desired_quantity::numeric(38,18);
        normalized_desired_notional := p_desired_notional::numeric(38,18);
        normalized_requested_leverage := p_requested_leverage::numeric(38,18);
        normalized_price_evidence := p_price_evidence::numeric(38,18);
    EXCEPTION WHEN numeric_value_out_of_range THEN
        RAISE EXCEPTION 'strategy entry intent numeric evidence exceeds NUMERIC(38,18)'
            USING ERRCODE = '22003';
    END;
    IF p_desired_capital IS DISTINCT FROM normalized_desired_capital
       OR p_desired_quantity IS DISTINCT FROM normalized_desired_quantity
       OR p_desired_notional IS DISTINCT FROM normalized_desired_notional
       OR p_requested_leverage IS DISTINCT FROM normalized_requested_leverage
       OR p_price_evidence IS DISTINCT FROM normalized_price_evidence THEN
        RAISE EXCEPTION 'strategy entry intent numeric evidence is not exactly representable as NUMERIC(38,18)'
            USING ERRCODE = '22003';
    END IF;

    SELECT pool.id, epoch.id
      INTO target_pool_id, target_epoch_id
      FROM public.accounting_pools AS pool
      JOIN public.accounting_epochs AS epoch ON epoch.pool_id = pool.id
     WHERE lower(pool.pool_key) = lower(trim(p_pool_key))
       AND epoch.state <> 'CLOSED';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'no open accounting epoch for pool %', p_pool_key
            USING ERRCODE = '23503';
    END IF;

    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtextextended(
            target_pool_id::text || E'\x1f' || trim(p_strategy_id)
            || E'\x1f' || trim(p_request_id) || E'\x1f' || trim(p_client_order_id),
            0
        )
    );

    SELECT event.id INTO request_event_id
      FROM public.order_events AS event
     WHERE event.event_type = 'ENTRY_INTENT'
       AND event.pool_id = target_pool_id
       AND event.strategy_id = trim(p_strategy_id)
       AND event.request_id = trim(p_request_id);
    SELECT event.id INTO client_event_id
      FROM public.order_events AS event
     WHERE event.event_type = 'ENTRY_INTENT'
       AND event.pool_id = target_pool_id
       AND event.strategy_id = trim(p_strategy_id)
       AND event.client_order_id = trim(p_client_order_id);

    IF request_event_id IS NOT NULL OR client_event_id IS NOT NULL THEN
        IF request_event_id IS DISTINCT FROM client_event_id THEN
            RAISE EXCEPTION 'strategy entry intent identity conflicts with existing evidence'
                USING ERRCODE = '23505';
        END IF;
        SELECT * INTO existing
          FROM public.order_events
         WHERE id = request_event_id;
        IF existing.epoch_id IS DISTINCT FROM target_epoch_id
           OR existing.instrument_id IS DISTINCT FROM trim(p_instrument_id)
           OR existing.trader_id IS DISTINCT FROM
              coalesce(nullif(trim(p_trader_id), ''), trim(p_strategy_id))
           OR existing.side IS DISTINCT FROM upper(p_side)
           OR existing.order_type IS DISTINCT FROM nullif(upper(trim(p_order_type)), '')
           OR existing.position_side IS DISTINCT FROM upper(p_position_side)
           OR existing.desired_capital IS DISTINCT FROM normalized_desired_capital
           OR existing.desired_quantity IS DISTINCT FROM normalized_desired_quantity
           OR existing.desired_notional IS DISTINCT FROM normalized_desired_notional
           OR existing.requested_leverage IS DISTINCT FROM normalized_requested_leverage
           OR existing.margin_mode IS DISTINCT FROM upper(trim(p_margin_mode))
           OR existing.price_evidence IS DISTINCT FROM normalized_price_evidence
           OR existing.price_evidence_source IS DISTINCT FROM nullif(trim(p_price_evidence_source), '')
           OR existing.price_evidence_at IS DISTINCT FROM p_price_evidence_at
           OR existing.intent_config_hash IS DISTINCT FROM trim(p_intent_config_hash) THEN
            RAISE EXCEPTION 'strategy entry intent replay differs from immutable evidence'
                USING ERRCODE = '23505';
        END IF;
        RETURN existing.id;
    END IF;

    intent_time_ns := (extract(epoch FROM intent_time) * 1000000000)::bigint;
    INSERT INTO public.order_events (
        event_type, trader_id, strategy_id, instrument_id, client_order_id,
        side, order_type, quantity, price, ts_event, ts_init,
        request_id, pool_id, epoch_id, position_side, desired_capital,
        desired_quantity, desired_notional, requested_leverage, margin_mode,
        price_evidence, price_evidence_source, price_evidence_at, intent_config_hash
    ) VALUES (
        'ENTRY_INTENT', coalesce(nullif(trim(p_trader_id), ''), trim(p_strategy_id)),
        trim(p_strategy_id), trim(p_instrument_id), trim(p_client_order_id),
        upper(p_side), nullif(upper(trim(p_order_type)), ''), normalized_desired_quantity,
        normalized_price_evidence, intent_time_ns, intent_time_ns,
        trim(p_request_id), target_pool_id, target_epoch_id, upper(p_position_side),
        normalized_desired_capital, normalized_desired_quantity, normalized_desired_notional,
        normalized_requested_leverage, upper(trim(p_margin_mode)), normalized_price_evidence,
        nullif(trim(p_price_evidence_source), ''), p_price_evidence_at,
        trim(p_intent_config_hash)
    ) RETURNING id INTO request_event_id;
    RETURN request_event_id;
END
$function$;
ALTER FUNCTION public.record_strategy_entry_intent(
    text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
    text,numeric,text,timestamptz,text,text
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_entry_intent(
    text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
    text,numeric,text,timestamptz,text,text
) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.read_strategy_capital_snapshot(
    p_pool_key text,
    p_strategy_id text
) RETURNS TABLE(
    pool_key text,
    epoch_id uuid,
    epoch_state text,
    pool_eligibility text,
    allocation_version bigint,
    allocation_config_hash text,
    activation_state text,
    allocation_pct numeric,
    opening_allocation numeric,
    approved_capital_transfers numeric,
    frozen_allocated_budget numeric
)
LANGUAGE sql
STABLE
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
    SELECT pool.pool_key,
           allocation.epoch_id,
           epoch.state,
           pool.eligibility_state,
           allocation.allocation_version,
           allocation.allocation_config_hash,
           allocation.activation_state,
           allocation.allocation_pct,
           allocation.opening_allocation,
           allocation.approved_capital_transfers,
           allocation.frozen_allocated_budget
      FROM public.accounting_pools AS pool
      JOIN public.accounting_epochs AS epoch
        ON epoch.pool_id = pool.id AND epoch.state <> 'CLOSED'
      JOIN public.strategy_capital_allocations AS allocation
        ON allocation.pool_id = pool.id
       AND allocation.epoch_id = epoch.id
     WHERE lower(pool.pool_key) = lower(trim(p_pool_key))
       AND allocation.strategy_id = trim(p_strategy_id)
       AND allocation.activation_state IN ('SHADOW','ACTIVE')
     ORDER BY allocation.allocation_version DESC
     LIMIT 1
$function$;
ALTER FUNCTION public.read_strategy_capital_snapshot(text,text) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.read_strategy_capital_snapshot(text,text) FROM PUBLIC;
""")

    op.execute(r"""
CREATE OR REPLACE FUNCTION public.accounting_correction_root_is_effective(
    p_root_id uuid
) RETURNS boolean
LANGUAGE sql STABLE
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
    WITH RECURSIVE correction_chain AS (
        SELECT event.id, 0::integer AS depth
          FROM public.accounting_journal_events AS event
         WHERE event.id = p_root_id
        UNION ALL
        SELECT child.id, correction_chain.depth + 1
          FROM correction_chain
          JOIN public.accounting_journal_events AS child
            ON child.compensates_event_id = correction_chain.id
    )
    SELECT COALESCE(mod(max(depth), 2) = 0, false)
      FROM correction_chain
$function$;
ALTER FUNCTION public.accounting_correction_root_is_effective(uuid)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.accounting_correction_root_is_effective(uuid)
    FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.validate_accounting_reclassification()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    original public.accounting_journal_events%ROWTYPE;
BEGIN
    IF NEW.reclassifies_event_id IS NULL THEN
        RETURN NEW;
    END IF;
    SELECT * INTO original
      FROM public.accounting_journal_events
     WHERE id = NEW.reclassifies_event_id;
    IF FOUND THEN
        PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
            'strategy-attribution-v1:' || original.id::text, 0
        ));
    END IF;
    IF NOT FOUND
       OR (original.source_event_id IS NULL
           AND original.source_evidence_event_id IS NULL)
       OR original.compensates_event_id IS NOT NULL
       OR original.reclassifies_event_id IS NOT NULL
       OR original.event_type NOT IN ('TRADE_REALIZED_PNL','COMMISSION','FUNDING')
       OR NOT public.accounting_correction_root_is_effective(original.id)
       OR NEW.event_type IS DISTINCT FROM original.event_type
       OR NEW.event_time IS DISTINCT FROM original.event_time THEN
        RAISE EXCEPTION
            'strategy attribution must reclassify one source-backed economic event in the same domain and time'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_accounting_reclassification() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_accounting_reclassification() FROM PUBLIC;
CREATE TRIGGER trg_validate_accounting_reclassification
BEFORE INSERT ON public.accounting_journal_events
FOR EACH ROW EXECUTE FUNCTION public.validate_accounting_reclassification();

CREATE OR REPLACE FUNCTION public.validate_attribution_effective_topology()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    invalid_pair record;
BEGIN
    SELECT attribution.id AS attribution_id,
           attribution.reclassifies_event_id AS original_id
      INTO invalid_pair
      FROM public.accounting_journal_events AS attribution
     WHERE attribution.reclassifies_event_id IS NOT NULL
       AND public.accounting_correction_root_is_effective(attribution.id)
           IS DISTINCT FROM
           public.accounting_correction_root_is_effective(
               attribution.reclassifies_event_id
           )
     LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION
            'strategy reclassification and source root must have equal effective state at commit'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.validate_attribution_effective_topology()
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.validate_attribution_effective_topology() FROM PUBLIC;
CREATE CONSTRAINT TRIGGER trg_validate_attribution_effective_topology
AFTER INSERT ON public.accounting_journal_events
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION public.validate_attribution_effective_topology();

CREATE OR REPLACE FUNCTION public.record_strategy_fill_evidence(
    p_order_event_id bigint,
    p_pool_key text,
    p_strategy_id text,
    p_client_order_id text,
    p_instrument_id text,
    p_venue_order_id text,
    p_venue_trade_id text,
    p_venue_fill_id text,
    p_venue_event_id text,
    p_position_id text,
    p_venue_position_id text,
    p_position_side text,
    p_commission_amount numeric,
    p_commission_asset text,
    p_commission_currency text,
    p_fee_price numeric,
    p_fee_price_source text,
    p_fee_price_at timestamptz
) RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    target_pool_id uuid;
    target_epoch_id uuid;
    existing public.order_events%ROWTYPE;
    normalized_commission numeric(38,18);
    normalized_fee_price numeric(38,18);
BEGIN
    IF p_order_event_id IS NULL OR p_order_event_id <= 0
       OR p_pool_key IS NULL OR length(trim(p_pool_key)) = 0
       OR p_strategy_id IS NULL OR length(trim(p_strategy_id)) = 0
       OR p_client_order_id IS NULL OR length(trim(p_client_order_id)) = 0
       OR p_instrument_id IS NULL OR length(trim(p_instrument_id)) = 0
       OR p_venue_order_id IS NULL OR length(trim(p_venue_order_id)) = 0
       OR p_venue_trade_id IS NULL OR length(trim(p_venue_trade_id)) = 0
       OR upper(p_position_side) NOT IN ('LONG','SHORT','BOTH')
       OR ((p_commission_amount IS NULL) <> (p_commission_asset IS NULL))
       OR ((p_commission_amount IS NULL) <> (p_commission_currency IS NULL))
       OR p_commission_amount < 0
       OR p_commission_amount IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR p_fee_price IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
       OR ((p_fee_price IS NULL) <> (nullif(trim(p_fee_price_source), '') IS NULL))
       OR ((p_fee_price IS NULL) <> (p_fee_price_at IS NULL))
       OR (p_fee_price IS NOT NULL AND p_fee_price <= 0) THEN
        RAISE EXCEPTION 'invalid exact strategy fill evidence'
            USING ERRCODE = '22023';
    END IF;
    BEGIN
        normalized_commission := p_commission_amount::numeric(38,18);
        normalized_fee_price := p_fee_price::numeric(38,18);
    EXCEPTION WHEN numeric_value_out_of_range THEN
        RAISE EXCEPTION 'strategy fill numeric evidence exceeds NUMERIC(38,18)'
            USING ERRCODE = '22003';
    END;
    IF p_commission_amount IS DISTINCT FROM normalized_commission
       OR p_fee_price IS DISTINCT FROM normalized_fee_price THEN
        RAISE EXCEPTION 'strategy fill numeric evidence is not exactly representable as NUMERIC(38,18)'
            USING ERRCODE = '22003';
    END IF;

    SELECT pool.id, epoch.id
      INTO target_pool_id, target_epoch_id
      FROM public.accounting_pools AS pool
      JOIN public.accounting_epochs AS epoch
        ON epoch.pool_id = pool.id AND epoch.state <> 'CLOSED'
     WHERE lower(pool.pool_key) = lower(trim(p_pool_key));
    IF NOT FOUND THEN
        RAISE EXCEPTION 'no open accounting epoch for fill pool %', p_pool_key
            USING ERRCODE = '23503';
    END IF;

    SELECT * INTO existing
      FROM public.order_events
     WHERE id = p_order_event_id
     FOR UPDATE;
    IF NOT FOUND
       OR existing.event_type <> 'FILLED'
       OR existing.strategy_id IS DISTINCT FROM trim(p_strategy_id)
       OR existing.client_order_id IS DISTINCT FROM trim(p_client_order_id)
       OR existing.instrument_id IS DISTINCT FROM trim(p_instrument_id)
       OR existing.venue_order_id IS DISTINCT FROM trim(p_venue_order_id) THEN
        RAISE EXCEPTION 'fill evidence does not match one existing native fill row'
            USING ERRCODE = '23505';
    END IF;

    IF existing.venue_trade_id IS NOT NULL THEN
        IF existing.pool_id IS DISTINCT FROM target_pool_id
           OR existing.epoch_id IS DISTINCT FROM target_epoch_id
           OR existing.position_side IS DISTINCT FROM upper(p_position_side)
           OR existing.venue_trade_id IS DISTINCT FROM trim(p_venue_trade_id)
           OR existing.venue_fill_id IS DISTINCT FROM nullif(trim(p_venue_fill_id), '')
           OR existing.venue_event_id IS DISTINCT FROM nullif(trim(p_venue_event_id), '')
           OR existing.position_id IS DISTINCT FROM nullif(trim(p_position_id), '')
           OR existing.venue_position_id IS DISTINCT FROM nullif(trim(p_venue_position_id), '')
           OR existing.commission_amount IS DISTINCT FROM normalized_commission
           OR existing.commission_asset IS DISTINCT FROM nullif(upper(trim(p_commission_asset)), '')
           OR existing.commission_currency IS DISTINCT FROM nullif(upper(trim(p_commission_currency)), '')
           OR existing.fee_price IS DISTINCT FROM normalized_fee_price
           OR existing.fee_price_source IS DISTINCT FROM nullif(trim(p_fee_price_source), '')
           OR existing.fee_price_at IS DISTINCT FROM p_fee_price_at THEN
            RAISE EXCEPTION 'strategy fill replay differs from immutable evidence'
                USING ERRCODE = '23505';
        END IF;
        RETURN existing.id;
    END IF;

    PERFORM pg_catalog.set_config('nt.strategy_fill_evidence_enrichment', 'on', true);
    UPDATE public.order_events
       SET pool_id = target_pool_id,
           epoch_id = target_epoch_id,
           position_side = upper(p_position_side),
           venue_trade_id = trim(p_venue_trade_id),
           venue_fill_id = nullif(trim(p_venue_fill_id), ''),
           venue_event_id = nullif(trim(p_venue_event_id), ''),
           position_id = nullif(trim(p_position_id), ''),
           venue_position_id = nullif(trim(p_venue_position_id), ''),
           commission_amount = normalized_commission,
           commission_asset = nullif(upper(trim(p_commission_asset)), ''),
           commission_currency = nullif(upper(trim(p_commission_currency)), ''),
           fee_price = normalized_fee_price,
           fee_price_source = nullif(trim(p_fee_price_source), ''),
           fee_price_at = p_fee_price_at
     WHERE id = p_order_event_id;
    RETURN p_order_event_id;
END
$function$;
ALTER FUNCTION public.record_strategy_fill_evidence(
    bigint,text,text,text,text,text,text,text,text,text,text,text,
    numeric,text,text,numeric,text,timestamptz
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_fill_evidence(
    bigint,text,text,text,text,text,text,text,text,text,text,text,
    numeric,text,text,numeric,text,timestamptz
) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.record_strategy_funding_evidence(
    p_position_id text,
    p_strategy_id text,
    p_instrument_id text,
    p_position_side text,
    p_signed_quantity numeric,
    p_funding_timestamp_ns bigint,
    p_observed_at_ns bigint,
    p_expected_leg_count integer,
    p_margin_type text,
    p_evidence_source text
) RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    existing public.funding_adjustments%ROWTYPE;
    normalized_quantity numeric(38,18);
BEGIN
    IF p_position_id IS NULL OR length(trim(p_position_id)) = 0
       OR p_strategy_id IS NULL OR length(trim(p_strategy_id)) = 0
       OR p_instrument_id IS NULL OR length(trim(p_instrument_id)) = 0
       OR p_funding_timestamp_ns IS NULL OR p_funding_timestamp_ns <= 0
       OR p_observed_at_ns IS NULL OR p_observed_at_ns <= 0
       OR p_expected_leg_count IS NULL OR p_expected_leg_count <= 0
       OR upper(p_position_side) NOT IN ('LONG','SHORT')
       OR p_signed_quantity IS NULL
       OR (upper(p_position_side) = 'LONG' AND p_signed_quantity <= 0)
       OR (upper(p_position_side) = 'SHORT' AND p_signed_quantity >= 0)
       OR upper(p_margin_type) IS DISTINCT FROM 'ISOLATED'
       OR p_evidence_source IS DISTINCT FROM
            'BINANCE_ACCOUNT_UPDATE_FUNDING_FEE'
       OR p_signed_quantity IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric) THEN
        RAISE EXCEPTION 'invalid exact strategy funding evidence'
            USING ERRCODE = '22023';
    END IF;
    BEGIN
        normalized_quantity := p_signed_quantity::numeric(38,18);
    EXCEPTION WHEN numeric_value_out_of_range THEN
        RAISE EXCEPTION 'strategy funding numeric evidence exceeds exact schema precision'
            USING ERRCODE = '22003';
    END;
    IF p_signed_quantity IS DISTINCT FROM normalized_quantity THEN
        RAISE EXCEPTION 'strategy funding numeric evidence is not exactly representable'
            USING ERRCODE = '22003';
    END IF;

    INSERT INTO public.funding_adjustments (
        position_id, strategy_id, instrument_id, adjustment_type, pnl_change,
        cumulative_pnl, ts_event, ts_init, position_side, signed_quantity,
        quantity_at_ns, expected_leg_count, margin_type, evidence_source
    ) VALUES (
        trim(p_position_id), trim(p_strategy_id), trim(p_instrument_id), 2, NULL,
        NULL, p_funding_timestamp_ns, p_observed_at_ns, upper(p_position_side),
        normalized_quantity, p_funding_timestamp_ns, p_expected_leg_count,
        'ISOLATED', p_evidence_source
    ) ON CONFLICT DO NOTHING
    RETURNING * INTO existing;

    IF NOT FOUND THEN
        SELECT * INTO existing
          FROM public.funding_adjustments
         WHERE position_id = trim(p_position_id)
           AND ts_event = p_funding_timestamp_ns
           AND adjustment_type = 2
         FOR UPDATE;
        IF NOT FOUND
           OR existing.strategy_id IS DISTINCT FROM trim(p_strategy_id)
           OR existing.instrument_id IS DISTINCT FROM trim(p_instrument_id)
           OR (existing.evidence_source IS NOT NULL AND (
               existing.position_side IS DISTINCT FROM upper(p_position_side)
               OR existing.signed_quantity IS DISTINCT FROM normalized_quantity
               OR existing.quantity_at_ns IS DISTINCT FROM p_funding_timestamp_ns
               OR existing.expected_leg_count IS DISTINCT FROM p_expected_leg_count
               OR existing.margin_type IS DISTINCT FROM 'ISOLATED'
               OR existing.evidence_source IS DISTINCT FROM p_evidence_source
           )) THEN
            RAISE EXCEPTION 'strategy funding replay differs from immutable evidence'
                USING ERRCODE = '23505';
        END IF;
        IF existing.evidence_source IS NULL THEN
            UPDATE public.funding_adjustments
               SET position_side=upper(p_position_side),
                   signed_quantity=normalized_quantity,
                   quantity_at_ns=p_funding_timestamp_ns,
                   expected_leg_count=p_expected_leg_count,
                   margin_type='ISOLATED', evidence_source=p_evidence_source
             WHERE id=existing.id RETURNING * INTO existing;
        END IF;
    END IF;
    RETURN existing.id;
END
$function$;
ALTER FUNCTION public.record_strategy_funding_evidence(
    text,text,text,text,numeric,bigint,bigint,integer,text,text
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_funding_evidence(
    text,text,text,text,numeric,bigint,bigint,integer,text,text
) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.record_strategy_funding_adjustment(
    p_position_id text, p_strategy_id text, p_instrument_id text,
    p_pnl_change numeric, p_cumulative_pnl numeric,
    p_funding_timestamp_ns bigint, p_observed_at_ns bigint
) RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    existing public.funding_adjustments%ROWTYPE;
    normalized_pnl numeric(20,8);
    normalized_cumulative numeric(20,8);
BEGIN
    IF p_position_id IS NULL OR length(trim(p_position_id))=0
       OR p_strategy_id IS NULL OR length(trim(p_strategy_id))=0
       OR p_instrument_id IS NULL OR length(trim(p_instrument_id))=0
       OR p_pnl_change IS NULL
       OR p_funding_timestamp_ns IS NULL OR p_funding_timestamp_ns <= 0
       OR p_observed_at_ns IS NULL OR p_observed_at_ns <= 0
       OR p_pnl_change IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)
       OR p_cumulative_pnl IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric) THEN
        RAISE EXCEPTION 'invalid exact strategy funding adjustment'
            USING ERRCODE='22023';
    END IF;
    BEGIN
        normalized_pnl := p_pnl_change::numeric(20,8);
        normalized_cumulative := p_cumulative_pnl::numeric(20,8);
    EXCEPTION WHEN numeric_value_out_of_range THEN
        RAISE EXCEPTION 'strategy funding adjustment exceeds exact schema precision'
            USING ERRCODE='22003';
    END;
    IF p_pnl_change IS DISTINCT FROM normalized_pnl
       OR p_cumulative_pnl IS DISTINCT FROM normalized_cumulative THEN
        RAISE EXCEPTION 'strategy funding adjustment is not exactly representable'
            USING ERRCODE='22003';
    END IF;

    INSERT INTO public.funding_adjustments (
        position_id,strategy_id,instrument_id,adjustment_type,pnl_change,
        cumulative_pnl,ts_event,ts_init
    ) VALUES (
        trim(p_position_id),trim(p_strategy_id),trim(p_instrument_id),2,
        normalized_pnl,normalized_cumulative,p_funding_timestamp_ns,p_observed_at_ns
    ) ON CONFLICT DO NOTHING RETURNING * INTO existing;
    IF NOT FOUND THEN
        SELECT * INTO existing FROM public.funding_adjustments
         WHERE position_id=trim(p_position_id)
           AND ts_event=p_funding_timestamp_ns AND adjustment_type=2
         FOR UPDATE;
        IF NOT FOUND
           OR existing.strategy_id IS DISTINCT FROM trim(p_strategy_id)
           OR existing.instrument_id IS DISTINCT FROM trim(p_instrument_id)
           OR (existing.pnl_change IS NOT NULL
               AND existing.pnl_change IS DISTINCT FROM normalized_pnl)
           OR (existing.cumulative_pnl IS NOT NULL
               AND normalized_cumulative IS NOT NULL
               AND existing.cumulative_pnl IS DISTINCT FROM normalized_cumulative) THEN
            RAISE EXCEPTION 'strategy funding adjustment replay differs from immutable evidence'
                USING ERRCODE='23505';
        END IF;
        IF existing.pnl_change IS NULL
           OR (existing.cumulative_pnl IS NULL AND normalized_cumulative IS NOT NULL) THEN
            UPDATE public.funding_adjustments
               SET pnl_change=COALESCE(existing.pnl_change,normalized_pnl),
                   cumulative_pnl=COALESCE(existing.cumulative_pnl,normalized_cumulative)
             WHERE id=existing.id RETURNING * INTO existing;
        END IF;
    END IF;
    RETURN existing.id;
END
$function$;
ALTER FUNCTION public.record_strategy_funding_adjustment(
    text,text,text,numeric,numeric,bigint,bigint
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_funding_adjustment(
    text,text,text,numeric,numeric,bigint,bigint
) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.record_strategy_spot_buy_lot(
    p_pool_id uuid, p_epoch_id uuid, p_order_event_id bigint,
    p_strategy_id text, p_instrument_id text, p_asset text,
    p_base_quantity numeric, p_cost_amount numeric,
    p_fee_amount numeric, p_fee_asset text, p_fee_currency text,
    p_client_order_id text, p_venue_order_id text, p_trade_id text,
    p_acquired_at timestamptz
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    existing public.strategy_inventory_lots%ROWTYPE;
    fill public.order_events%ROWTYPE;
    owner_count integer;
BEGIN
    SELECT * INTO fill FROM public.order_events
     WHERE id=p_order_event_id AND event_type='FILLED'
       AND pool_id=p_pool_id AND epoch_id=p_epoch_id
       AND instrument_id=p_instrument_id
       AND client_order_id=p_client_order_id
       AND venue_order_id=p_venue_order_id AND venue_trade_id=p_trade_id;
    SELECT count(*) INTO owner_count FROM public.order_events AS intent
     WHERE intent.event_type='ENTRY_INTENT'
       AND intent.pool_id=p_pool_id AND intent.epoch_id=p_epoch_id
       AND intent.client_order_id=p_client_order_id
       AND intent.instrument_id=p_instrument_id
       AND intent.strategy_id=p_strategy_id
       AND intent.side='BUY' AND intent.position_side='BOTH';
    IF fill.id IS NULL OR owner_count <> 1 OR p_base_quantity <= 0
       OR fill.position_side IS DISTINCT FROM 'BOTH'
       OR p_cost_amount < 0 OR p_fee_amount < 0 OR p_acquired_at IS NULL THEN
        RAISE EXCEPTION 'invalid exact Spot buy-lot evidence' USING ERRCODE='23514';
    END IF;
    INSERT INTO public.strategy_inventory_lots (
        pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,
        cost_amount,cost_currency,remaining_base_quantity,fee_amount,
        fee_asset,fee_currency,client_order_id,venue_order_id,trade_id,
        order_event_id,lot_state,acquired_at
    ) VALUES (
        p_pool_id,p_epoch_id,trim(p_strategy_id),p_instrument_id,upper(p_asset),
        p_base_quantity,p_cost_amount,'USDT',p_base_quantity,p_fee_amount,
        nullif(upper(p_fee_asset),''),nullif(upper(p_fee_currency),''),
        p_client_order_id,p_venue_order_id,p_trade_id,p_order_event_id,'OPEN',
        p_acquired_at
    ) ON CONFLICT (pool_id,instrument_id,trade_id) DO NOTHING
    RETURNING * INTO existing;
    IF NOT FOUND THEN
        SELECT * INTO existing FROM public.strategy_inventory_lots
         WHERE pool_id=p_pool_id AND instrument_id=p_instrument_id
           AND trade_id=p_trade_id;
        IF NOT FOUND OR existing.epoch_id IS DISTINCT FROM p_epoch_id
           OR existing.strategy_id IS DISTINCT FROM trim(p_strategy_id)
           OR existing.base_quantity IS DISTINCT FROM p_base_quantity
           OR existing.cost_amount IS DISTINCT FROM p_cost_amount
           OR existing.order_event_id IS DISTINCT FROM p_order_event_id
           OR existing.instrument_id IS DISTINCT FROM p_instrument_id
           OR existing.asset IS DISTINCT FROM upper(p_asset)
           OR existing.fee_amount IS DISTINCT FROM p_fee_amount
           OR existing.fee_asset IS DISTINCT FROM nullif(upper(p_fee_asset),'')
           OR existing.fee_currency IS DISTINCT FROM nullif(upper(p_fee_currency),'')
           OR existing.client_order_id IS DISTINCT FROM p_client_order_id
           OR existing.venue_order_id IS DISTINCT FROM p_venue_order_id
           OR existing.acquired_at IS DISTINCT FROM p_acquired_at THEN
            RAISE EXCEPTION 'Spot buy-lot replay conflicts with immutable evidence'
                USING ERRCODE='23505';
        END IF;
    END IF;
    RETURN existing.lot_id;
END
$function$;
ALTER FUNCTION public.record_strategy_spot_buy_lot(
    uuid,uuid,bigint,text,text,text,numeric,numeric,numeric,text,text,text,text,text,timestamptz
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.record_strategy_spot_buy_lot(
    uuid,uuid,bigint,text,text,text,numeric,numeric,numeric,text,text,text,text,text,timestamptz
) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.consume_strategy_spot_lots(
    p_pool_id uuid, p_epoch_id uuid, p_order_event_id bigint,
    p_strategy_id text, p_instrument_id text, p_asset text,
    p_base_quantity numeric, p_client_order_id text,
    p_venue_order_id text, p_trade_id text, p_consumed_at timestamptz
) RETURNS numeric
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    lot public.strategy_inventory_lots%ROWTYPE;
    total_quantity numeric := 0;
    total_cost numeric := 0;
    allocated numeric := 0;
    consume_quantity numeric;
    proposed_quantity numeric;
    minimum_quantity numeric;
    maximum_quantity numeric;
    remaining_to_allocate numeric;
    remaining_available numeric;
    remaining_cost_to_allocate numeric;
    remaining_pool_quantity numeric;
    remaining_pool_cost numeric;
    consumed_cost numeric;
    successor_remaining_cost numeric;
    remaining numeric;
    sold_cost numeric;
    prior_cost numeric := 0;
    prior_quantity numeric := 0;
    fill_count integer;
BEGIN
    SELECT count(*) INTO fill_count FROM public.order_events AS fill
      JOIN public.order_events AS intent
        ON intent.event_type='ENTRY_INTENT'
       AND intent.pool_id=fill.pool_id AND intent.epoch_id=fill.epoch_id
       AND intent.client_order_id=fill.client_order_id
       AND intent.instrument_id=fill.instrument_id
       AND intent.strategy_id=p_strategy_id
       AND intent.side='SELL' AND intent.position_side='BOTH'
     WHERE fill.id=p_order_event_id AND fill.event_type='FILLED'
       AND fill.pool_id=p_pool_id AND fill.epoch_id=p_epoch_id
       AND fill.instrument_id=p_instrument_id
       AND fill.client_order_id=p_client_order_id
       AND fill.venue_order_id=p_venue_order_id
       AND fill.venue_trade_id=p_trade_id
       AND fill.position_side='BOTH';
    IF fill_count <> 1 OR p_base_quantity <= 0 OR p_consumed_at IS NULL THEN
        RAISE EXCEPTION 'invalid exact Spot sale-lot evidence' USING ERRCODE='23514';
    END IF;
    SELECT COALESCE(sum(successor.consumed_cost_amount),0),
           COALESCE(sum(
               predecessor.remaining_base_quantity-successor.remaining_base_quantity
           ),0)
      INTO prior_cost, prior_quantity
      FROM public.strategy_inventory_lots AS successor
      JOIN public.strategy_inventory_lots AS predecessor
        ON predecessor.lot_id=successor.supersedes_lot_id
     WHERE successor.pool_id=p_pool_id AND successor.epoch_id=p_epoch_id
       AND successor.instrument_id=p_instrument_id
       AND successor.trade_id LIKE p_trade_id || ':%';
    IF prior_quantity <> 0 THEN
        IF prior_quantity IS DISTINCT FROM p_base_quantity THEN
            RAISE EXCEPTION 'Spot sale-lot replay conflicts with immutable evidence'
                USING ERRCODE='23505';
        END IF;
        RETURN prior_cost;
    END IF;
    FOR lot IN
        SELECT current.* FROM public.strategy_inventory_lots AS current
         WHERE current.pool_id=p_pool_id AND current.epoch_id=p_epoch_id
           AND current.strategy_id=trim(p_strategy_id)
           AND current.instrument_id=p_instrument_id
           AND current.asset=upper(p_asset)
           AND current.remaining_base_quantity > 0
           AND NOT EXISTS (
               SELECT 1 FROM public.strategy_inventory_lots AS successor
                WHERE successor.supersedes_lot_id=current.lot_id
           )
         ORDER BY current.acquired_at,current.lot_id FOR UPDATE
    LOOP
        total_quantity := total_quantity + lot.remaining_base_quantity;
        total_cost := total_cost + COALESCE(
            lot.remaining_cost_amount,
            lot.cost_amount / lot.base_quantity * lot.remaining_base_quantity
        );
    END LOOP;
    IF total_quantity < p_base_quantity OR total_quantity = 0 THEN
        RAISE EXCEPTION 'Spot sale exceeds proven same-owner lots' USING ERRCODE='23514';
    END IF;
    sold_cost := round(
        total_cost / total_quantity * p_base_quantity, 18
    );
    remaining_to_allocate := p_base_quantity;
    remaining_available := total_quantity;
    remaining_cost_to_allocate := sold_cost;
    remaining_pool_quantity := total_quantity - p_base_quantity;
    remaining_pool_cost := total_cost - sold_cost;
    FOR lot IN
        SELECT current.* FROM public.strategy_inventory_lots AS current
         WHERE current.pool_id=p_pool_id AND current.epoch_id=p_epoch_id
           AND current.strategy_id=trim(p_strategy_id)
           AND current.instrument_id=p_instrument_id
           AND current.asset=upper(p_asset)
           AND current.remaining_base_quantity > 0
           AND NOT EXISTS (
               SELECT 1 FROM public.strategy_inventory_lots AS successor
                WHERE successor.supersedes_lot_id=current.lot_id
           )
         ORDER BY current.acquired_at,current.lot_id
    LOOP
        proposed_quantity := round(
            p_base_quantity * lot.remaining_base_quantity / total_quantity, 18
        );
        minimum_quantity := greatest(
            0,
            remaining_to_allocate
                - (remaining_available - lot.remaining_base_quantity)
        );
        maximum_quantity := least(
            lot.remaining_base_quantity, remaining_to_allocate
        );
        consume_quantity := greatest(
            minimum_quantity, least(proposed_quantity, maximum_quantity)
        );
        allocated := allocated + consume_quantity;
        IF consume_quantity = remaining_to_allocate THEN
            consumed_cost := remaining_cost_to_allocate;
        ELSE
            consumed_cost := least(
                remaining_cost_to_allocate,
                greatest(
                    0,
                    round(
                        sold_cost * consume_quantity / p_base_quantity, 18
                    )
                )
            );
        END IF;
        remaining_to_allocate := remaining_to_allocate - consume_quantity;
        remaining_available := remaining_available - lot.remaining_base_quantity;
        remaining_cost_to_allocate := remaining_cost_to_allocate - consumed_cost;
        remaining := lot.remaining_base_quantity-consume_quantity;
        IF remaining = 0 THEN
            successor_remaining_cost := 0;
        ELSIF remaining = remaining_pool_quantity THEN
            successor_remaining_cost := remaining_pool_cost;
        ELSE
            successor_remaining_cost := least(
                remaining_pool_cost,
                greatest(
                    0,
                    round(
                        (total_cost - sold_cost) * remaining
                            / (total_quantity - p_base_quantity), 18
                    )
                )
            );
        END IF;
        remaining_pool_quantity := remaining_pool_quantity - remaining;
        remaining_pool_cost := remaining_pool_cost - successor_remaining_cost;
        INSERT INTO public.strategy_inventory_lots (
            pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,
            cost_amount,cost_currency,remaining_base_quantity,
            remaining_cost_amount,consumed_cost_amount,fee_amount,
            fee_asset,fee_currency,client_order_id,venue_order_id,trade_id,
            order_event_id,supersedes_lot_id,lot_state,acquired_at
        ) VALUES (
            lot.pool_id,lot.epoch_id,lot.strategy_id,lot.instrument_id,lot.asset,
            lot.base_quantity,lot.cost_amount,lot.cost_currency,remaining,
            successor_remaining_cost,consumed_cost,
            lot.fee_amount,lot.fee_asset,lot.fee_currency,p_client_order_id,
            p_venue_order_id,p_trade_id || ':' || lot.lot_id::text,
            p_order_event_id,lot.lot_id,
            CASE WHEN remaining=0 THEN 'CLOSED' ELSE 'OPEN' END,lot.acquired_at
        );
    END LOOP;
    IF allocated IS DISTINCT FROM p_base_quantity THEN
        RAISE EXCEPTION 'Spot sale allocation cannot preserve exact quantity'
            USING ERRCODE='23514';
    END IF;
    RETURN sold_cost;
END
$function$;
ALTER FUNCTION public.consume_strategy_spot_lots(
    uuid,uuid,bigint,text,text,text,numeric,text,text,text,timestamptz
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.consume_strategy_spot_lots(
    uuid,uuid,bigint,text,text,text,numeric,text,text,text,timestamptz
) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.append_strategy_attribution_event(
    p_epoch_id uuid,
    p_reclassifies_event_id uuid,
    p_idempotency_key text,
    p_postings jsonb
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    original public.accounting_journal_events%ROWTYPE;
    existing public.accounting_journal_events%ROWTYPE;
    event_id uuid;
    posting jsonb;
    posting_hash text;
    posting_sum numeric;
    strategy_sum numeric := 0;
    rounding_sum numeric := 0;
    reversal_count bigint := 0;
    strategy_count bigint := 0;
    rounding_count bigint := 0;
BEGIN
    SELECT * INTO original
      FROM public.accounting_journal_events
     WHERE id = p_reclassifies_event_id
       AND epoch_id = p_epoch_id
     FOR SHARE;
    IF NOT FOUND
       OR (original.source_event_id IS NULL
           AND original.source_evidence_event_id IS NULL)
       OR original.compensates_event_id IS NOT NULL
       OR original.reclassifies_event_id IS NOT NULL
       OR original.event_type NOT IN ('TRADE_REALIZED_PNL','COMMISSION','FUNDING') THEN
        RAISE EXCEPTION 'attribution requires one original source-backed economic event'
            USING ERRCODE = '23514';
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
        'strategy-attribution-v1:' || original.id::text, 0
    ));
    IF NOT public.accounting_correction_root_is_effective(original.id) THEN
        RAISE EXCEPTION 'attribution root is already compensated'
            USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (
        SELECT 1
          FROM public.accounting_postings AS source_posting
         WHERE source_posting.journal_event_id = original.id
         GROUP BY source_posting.journal_event_id
        HAVING count(*) = 1
           AND bool_and(source_posting.account_scope = 'HOUSE')
           AND bool_and(source_posting.account_key = 'HOUSE/UNATTRIBUTED')
           AND bool_and(source_posting.component = original.event_type)
           AND bool_and(source_posting.amount = original.amount)
    ) THEN
        RAISE EXCEPTION 'original economics are not wholly HOUSE/UNATTRIBUTED'
            USING ERRCODE = '23514';
    END IF;
    IF p_idempotency_key IS NULL OR length(trim(p_idempotency_key)) = 0
       OR jsonb_typeof(p_postings) <> 'array'
       OR jsonb_array_length(p_postings) < 2 THEN
        RAISE EXCEPTION 'attribution identity and postings are required'
            USING ERRCODE = '23514';
    END IF;
    posting_hash := encode(digest(convert_to(p_postings::text, 'UTF8'), 'sha256'), 'hex');
    SELECT * INTO existing
      FROM public.accounting_journal_events
     WHERE reclassifies_event_id = original.id
        OR (pool_id = original.pool_id AND idempotency_key = trim(p_idempotency_key))
     ORDER BY id LIMIT 1;
    IF FOUND THEN
        IF existing.reclassifies_event_id IS DISTINCT FROM original.id
           OR existing.epoch_id IS DISTINCT FROM original.epoch_id
           OR existing.event_type IS DISTINCT FROM original.event_type
           OR existing.amount IS DISTINCT FROM 0
           OR existing.idempotency_key IS DISTINCT FROM trim(p_idempotency_key)
           OR existing.posting_batch_hash IS DISTINCT FROM posting_hash THEN
            RAISE EXCEPTION 'strategy attribution replay conflicts with immutable evidence'
                USING ERRCODE = '23505';
        END IF;
        RETURN existing.id;
    END IF;

    SELECT sum((item->>'amount')::numeric)
      INTO posting_sum FROM jsonb_array_elements(p_postings) AS item;
    IF posting_sum IS DISTINCT FROM 0 THEN
        RAISE EXCEPTION 'strategy attribution must be zero-net'
            USING ERRCODE = '23514';
    END IF;
    FOR posting IN SELECT value FROM jsonb_array_elements(p_postings) LOOP
        IF posting->>'currency' IS DISTINCT FROM original.currency
           OR posting->>'asset' IS DISTINCT FROM original.asset
           OR (posting->>'amount')::numeric IN (
               'NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric
           ) THEN
            RAISE EXCEPTION 'attribution posting differs from original domain'
                USING ERRCODE = '23514';
        END IF;
        IF posting->>'account_scope' = 'HOUSE'
           AND posting->>'account_key' = 'HOUSE/UNATTRIBUTED'
           AND posting->>'component' = original.event_type
           AND (posting->>'amount')::numeric = -original.amount THEN
            reversal_count := reversal_count + 1;
        ELSIF posting->>'account_scope' = 'STRATEGY'
           AND posting->>'component' = original.event_type
           AND length(trim(posting->>'account_key')) > 0
           AND trunc((posting->>'amount')::numeric, 3) = (posting->>'amount')::numeric THEN
            strategy_count := strategy_count + 1;
            strategy_sum := strategy_sum + (posting->>'amount')::numeric;
        ELSIF posting->>'account_scope' = 'HOUSE'
           AND posting->>'account_key' = 'HOUSE/ROUNDING'
           AND posting->>'component' = 'ROUNDING' THEN
            rounding_count := rounding_count + 1;
            rounding_sum := rounding_sum + (posting->>'amount')::numeric;
        ELSE
            RAISE EXCEPTION 'attribution posting has an unauthorized account/component'
                USING ERRCODE = '23514';
        END IF;
    END LOOP;
    IF reversal_count <> 1 OR strategy_count < 1 OR rounding_count > 1
       OR strategy_sum + rounding_sum IS DISTINCT FROM original.amount THEN
        RAISE EXCEPTION 'attribution does not exactly move original HOUSE economics'
            USING ERRCODE = '23514';
    END IF;
    IF abs(rounding_sum) >= 0.001 THEN
        RAISE EXCEPTION 'HOUSE/ROUNDING attribution residual must be below 0.001'
            USING ERRCODE = '23514';
    END IF;

    INSERT INTO public.accounting_journal_events
        (pool_id, epoch_id, source_event_id, event_type, currency, asset, amount,
         idempotency_key, posting_batch_hash, compensates_event_id,
         reclassifies_event_id, event_time)
    VALUES
        (original.pool_id, original.epoch_id, NULL, original.event_type,
         original.currency, original.asset, 0, trim(p_idempotency_key),
         posting_hash, NULL, original.id, original.event_time)
    RETURNING id INTO event_id;

    INSERT INTO public.accounting_postings
        (journal_event_id, pool_id, epoch_id, currency, asset,
         account_scope, account_key, component, amount)
    SELECT event_id, original.pool_id, original.epoch_id,
           original.currency, original.asset,
           item->>'account_scope', item->>'account_key', item->>'component',
           (item->>'amount')::numeric
      FROM jsonb_array_elements(p_postings) AS item;
    RETURN event_id;
END
$function$;
ALTER FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb)
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb)
    FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb)
    TO accounting_ingest;

CREATE OR REPLACE FUNCTION public.append_attributed_event_compensation_pair(
    p_epoch_id uuid,
    p_reclassification_idempotency_key text,
    p_original_idempotency_key text,
    p_inverse_idempotency_key text,
    p_inverse_event_time timestamptz,
    p_inverse_postings jsonb,
    p_root_idempotency_key text,
    p_root_event_time timestamptz,
    p_root_postings jsonb
) RETURNS TABLE(inverse_event_id uuid, root_event_id uuid)
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    attribution_tip public.accounting_journal_events%ROWTYPE;
    original_tip public.accounting_journal_events%ROWTYPE;
    attribution_child public.accounting_journal_events%ROWTYPE;
    original_child public.accounting_journal_events%ROWTYPE;
    attribution_root_id uuid;
    attribution_source_root_id uuid;
    original_root_id uuid;
    attribution_depth integer;
    original_depth integer;
BEGIN
    SELECT * INTO attribution_tip
      FROM public.accounting_journal_events
     WHERE idempotency_key=p_reclassification_idempotency_key
       AND epoch_id=p_epoch_id
     FOR SHARE;
    SELECT * INTO original_tip
      FROM public.accounting_journal_events
     WHERE idempotency_key=p_original_idempotency_key
       AND epoch_id=p_epoch_id
     FOR SHARE;

    WITH RECURSIVE correction_chain AS (
        SELECT event.id, event.compensates_event_id,
               event.reclassifies_event_id, 0::integer AS depth
          FROM public.accounting_journal_events AS event
         WHERE event.id=attribution_tip.id
        UNION ALL
        SELECT parent.id, parent.compensates_event_id,
               parent.reclassifies_event_id, correction_chain.depth + 1
          FROM correction_chain
          JOIN public.accounting_journal_events AS parent
            ON parent.id=correction_chain.compensates_event_id
    )
    SELECT id, reclassifies_event_id, depth
      INTO attribution_root_id, attribution_source_root_id, attribution_depth
      FROM correction_chain
     WHERE compensates_event_id IS NULL;
    WITH RECURSIVE correction_chain AS (
        SELECT event.id, event.compensates_event_id, 0::integer AS depth
          FROM public.accounting_journal_events AS event
         WHERE event.id=original_tip.id
        UNION ALL
        SELECT parent.id, parent.compensates_event_id,
               correction_chain.depth + 1
          FROM correction_chain
          JOIN public.accounting_journal_events AS parent
            ON parent.id=correction_chain.compensates_event_id
    )
    SELECT id, depth INTO original_root_id, original_depth
      FROM correction_chain
     WHERE compensates_event_id IS NULL;

    IF attribution_tip.id IS NULL OR original_tip.id IS NULL
       OR attribution_root_id IS NULL OR original_root_id IS NULL
       OR attribution_source_root_id IS DISTINCT FROM original_root_id
       OR attribution_depth IS DISTINCT FROM original_depth
       OR attribution_tip.event_type IS DISTINCT FROM original_tip.event_type
       OR attribution_tip.currency IS DISTINCT FROM original_tip.currency
       OR attribution_tip.asset IS DISTINCT FROM original_tip.asset
       OR public.accounting_correction_root_is_effective(attribution_root_id)
          IS DISTINCT FROM
          public.accounting_correction_root_is_effective(original_root_id) THEN
        RAISE EXCEPTION 'atomic compensation requires one exact attribution/root pair'
            USING ERRCODE='23514';
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
        'strategy-attribution-v1:' || original_root_id::text, 0
    ));

    SELECT * INTO attribution_child
      FROM public.accounting_journal_events
     WHERE compensates_event_id=attribution_tip.id;
    SELECT * INTO original_child
      FROM public.accounting_journal_events
     WHERE compensates_event_id=original_tip.id;
    IF attribution_child.id IS NOT NULL OR original_child.id IS NOT NULL THEN
        IF attribution_child.id IS NULL OR original_child.id IS NULL
           OR attribution_child.idempotency_key IS DISTINCT FROM
              p_inverse_idempotency_key
           OR original_child.idempotency_key IS DISTINCT FROM
              p_root_idempotency_key THEN
            RAISE EXCEPTION
                'atomic compensation requires current corresponding correction-chain tips'
                USING ERRCODE='23514';
        END IF;
    END IF;

    inverse_event_id := public.append_accounting_journal_event(
        p_epoch_id,NULL,'CORRECTION',attribution_tip.currency,attribution_tip.asset,
        -attribution_tip.amount,p_inverse_idempotency_key,attribution_tip.id,
        p_inverse_event_time,p_inverse_postings
    );
    root_event_id := public.append_accounting_journal_event(
        p_epoch_id,NULL,'CORRECTION',original_tip.currency,original_tip.asset,
        -original_tip.amount,p_root_idempotency_key,original_tip.id,
        p_root_event_time,p_root_postings
    );
    RETURN NEXT;
END
$function$;
ALTER FUNCTION public.append_attributed_event_compensation_pair(
    uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.append_attributed_event_compensation_pair(
    uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb
) FROM PUBLIC, strategy_user, accounting_manager, accounting_coordinator;
GRANT EXECUTE ON FUNCTION public.append_attributed_event_compensation_pair(
    uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb
) TO accounting_ingest;
GRANT EXECUTE ON FUNCTION public.record_strategy_fill_evidence(
    bigint,text,text,text,text,text,text,text,text,text,text,text,
    numeric,text,text,numeric,text,timestamptz
) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.record_strategy_funding_evidence(
    text,text,text,text,numeric,bigint,bigint,integer,text,text
) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.record_strategy_funding_adjustment(
    text,text,text,numeric,numeric,bigint,bigint
) TO strategy_user;
GRANT EXECUTE ON FUNCTION public.record_strategy_spot_buy_lot(
    uuid,uuid,bigint,text,text,text,numeric,numeric,numeric,text,text,text,text,text,timestamptz
) TO accounting_ingest;
GRANT EXECUTE ON FUNCTION public.consume_strategy_spot_lots(
    uuid,uuid,bigint,text,text,text,numeric,text,text,text,timestamptz
) TO accounting_ingest;
""")

    # Bind allocation authority to the immutable reset-control row. Audit rows
    # remain evidence and cannot authorize a different allocation snapshot.
    op.execute(r"""
CREATE OR REPLACE FUNCTION public.create_accounting_reset_preview(
    p_pool_id uuid, p_payload_hash text, p_source_hash text,
    p_operator_identity text, p_token_hash text, p_expires_at timestamptz,
    p_audit_payload jsonb
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    pool_currency text;
    preview_id uuid;
    allocation_config jsonb;
BEGIN
    SELECT asset INTO pool_currency
      FROM public.accounting_pools WHERE id=p_pool_id;
    allocation_config := pg_catalog.jsonb_build_object(
        'allocation_version',p_audit_payload->'allocation_version',
        'allocation_config_hash',p_audit_payload->'allocation_config_hash',
        'allocations',p_audit_payload->'allocations'
    );
    IF NOT FOUND
       OR p_expires_at IS NULL
       OR NOT pg_catalog.isfinite(p_expires_at)
       OR p_expires_at <= pg_catalog.clock_timestamp()
       OR p_expires_at > pg_catalog.clock_timestamp()+interval '15 minutes'
       OR allocation_config->'allocation_version' IS NULL
       OR allocation_config->'allocation_config_hash' IS NULL
       OR allocation_config->'allocations' IS NULL THEN
        RAISE EXCEPTION 'reset preview requires finite expiry and allocation authority'
            USING ERRCODE='23514';
    END IF;
    INSERT INTO public.account_reconciliation_runs(
        pool_id,operation_kind,status,currency,asset,lifecycle_state,
        preview_payload_hash,preview_source_hash,operator_identity,
        preview_token_hash,expires_at,reset_allocation_config
    ) VALUES (
        p_pool_id,'RESET_PREVIEW','RECONSTRUCTING',pool_currency,pool_currency,
        'PREVIEWED',p_payload_hash,p_source_hash,p_operator_identity,
        p_token_hash,p_expires_at,allocation_config
    ) RETURNING id INTO preview_id;
    INSERT INTO public.nui_audit_log(
        source,actor,action,payload,result,detail
    ) VALUES (
        'accounting_manager',p_operator_identity,'accounting_reset_previewed',
        p_audit_payload::text,'previewed',preview_id::text
    );
    RETURN preview_id;
END
$function$;
ALTER FUNCTION public.create_accounting_reset_preview(
    uuid,text,text,text,text,timestamptz,jsonb
) OWNER TO accounting_owner;
""")

    # Allocation-bound clean reset: call the Phase-2 signed reset inside this
    # transaction, retaining its accounting_reset_succeeded hash-chain audit,
    # then atomically install the versioned strategy openings. The returned
    # contract remains entry_authorization_enabled', FALSE (Phase 4 forbidden).
    op.execute(r"""
CREATE OR REPLACE FUNCTION public.protect_accounting_epoch_allocation_hash()
RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $function$
BEGIN
    IF OLD.allocation_config_hash IS NOT NULL
       AND NEW.allocation_config_hash IS DISTINCT FROM OLD.allocation_config_hash THEN
        RAISE EXCEPTION 'epoch allocation configuration hash is immutable'
            USING ERRCODE='55000';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_accounting_epoch_allocation_hash()
    OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_accounting_epoch_allocation_hash() FROM PUBLIC;
CREATE TRIGGER trg_protect_accounting_epoch_allocation_hash
BEFORE UPDATE OF allocation_config_hash ON public.accounting_epochs
FOR EACH ROW EXECUTE FUNCTION public.protect_accounting_epoch_allocation_hash();

CREATE OR REPLACE FUNCTION public.activate_accounting_reset(
    p_preview_id uuid, p_operator_identity text, p_token_hash text,
    p_source_hash text, p_credential_fingerprint text,
    p_source_event_time timestamptz, p_fetched_at timestamptz,
    p_account_mode text, p_position_mode text, p_baseline_amount numeric,
    p_asset text, p_spot_usdt_free numeric, p_spot_usdt_locked numeric,
    p_inventory jsonb, p_signed_balances jsonb, p_symbol_universe jsonb,
    p_source_payload jsonb, p_audit_payload jsonb,
    p_allocation_version bigint, p_allocation_config_hash text,
    p_allocations jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    result jsonb;
    candidate_epoch uuid;
    target_pool public.accounting_pools%ROWTYPE;
    allocation jsonb;
    inventory_item jsonb;
    canonical_allocations jsonb;
    control_config jsonb;
    canonical_hash_input text;
    computed_config_hash text;
    strategy_id text;
    allocation_pct numeric;
    inventory_asset text;
    inventory_amount numeric;
    allocation_total numeric;
    unrounded_opening numeric;
    strategy_opening numeric;
    opening_residual numeric;
    activation_event_id uuid;
    allocation_count bigint;
    account_total numeric;
    pool_total numeric;
    unattributed_total numeric;
BEGIN
    IF p_allocation_version IS NULL OR p_allocation_version <= 0
       OR p_allocation_config_hash !~ '^[0-9a-f]{64}$'
       OR jsonb_typeof(p_allocations) <> 'array'
       OR jsonb_array_length(p_allocations) = 0
       OR jsonb_array_length(p_allocations) > 256 THEN
        RAISE EXCEPTION 'versioned strategy allocations are required for reset'
            USING ERRCODE='23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_catalog.jsonb_array_elements(p_allocations) AS item
         WHERE jsonb_typeof(item) <> 'object'
            OR (SELECT pg_catalog.array_agg(key ORDER BY key)
                  FROM pg_catalog.jsonb_object_keys(item) AS key)
               IS DISTINCT FROM ARRAY['allocation_pct','strategy_id']::text[]
            OR jsonb_typeof(item->'strategy_id') IS DISTINCT FROM 'string'
            OR jsonb_typeof(item->'allocation_pct') IS DISTINCT FROM 'string'
            OR item->>'strategy_id' IS NULL
            OR item->>'strategy_id' <> pg_catalog.btrim(item->>'strategy_id')
            OR item->>'strategy_id'
               !~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'
            OR COALESCE(item->>'allocation_pct','')
               !~ '^(0|[1-9][0-9]*)(\.[0-9]{1,6})?$'
            OR (item->>'allocation_pct' LIKE '%.%'
                AND pg_catalog.right(item->>'allocation_pct',1)='0')
    ) THEN
        RAISE EXCEPTION 'strategy allocation rows are not canonical'
            USING ERRCODE='23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_catalog.jsonb_array_elements(p_allocations) AS item
         GROUP BY item->>'strategy_id' HAVING count(*) <> 1
    ) THEN
        RAISE EXCEPTION 'duplicate strategy allocation'
            USING ERRCODE='23514';
    END IF;
    SELECT COALESCE(sum((item->>'allocation_pct')::numeric),0),
           pg_catalog.jsonb_agg(
               item ORDER BY (item->>'strategy_id') COLLATE "C"
           )
      INTO allocation_total,canonical_allocations
      FROM pg_catalog.jsonb_array_elements(p_allocations) AS item;
    IF allocation_total < 0 OR allocation_total > 100 THEN
        RAISE EXCEPTION 'strategy allocation total must be between zero and 100 percent'
            USING ERRCODE='23514';
    END IF;
    SELECT '{"allocation_version":' || p_allocation_version::text ||
           ',"allocations":[' || pg_catalog.string_agg(
               '{"allocation_pct":' ||
               pg_catalog.to_json(item->>'allocation_pct')::text ||
               ',"strategy_id":' ||
               pg_catalog.to_json(item->>'strategy_id')::text || '}',
               ',' ORDER BY (item->>'strategy_id') COLLATE "C"
           ) || ']}'
      INTO canonical_hash_input
      FROM pg_catalog.jsonb_array_elements(canonical_allocations) AS item;
    computed_config_hash := pg_catalog.encode(
        public.digest(pg_catalog.convert_to(canonical_hash_input,'UTF8'),'sha256'),
        'hex'
    );
    IF computed_config_hash IS DISTINCT FROM p_allocation_config_hash THEN
        RAISE EXCEPTION 'strategy allocation configuration hash is stale'
            USING ERRCODE='23514';
    END IF;
    SELECT reset_allocation_config INTO control_config
      FROM public.account_reconciliation_runs
     WHERE id=p_preview_id
       AND operation_kind='RESET_PREVIEW'
       AND lifecycle_state='EXECUTING'
     FOR UPDATE;
    IF NOT FOUND OR control_config IS DISTINCT FROM pg_catalog.jsonb_build_object(
           'allocation_version',p_allocation_version,
           'allocation_config_hash',p_allocation_config_hash,
           'allocations',canonical_allocations
       ) THEN
        RAISE EXCEPTION 'reset allocation configuration differs from preview authority'
            USING ERRCODE='40001';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.nui_audit_log AS audit
         WHERE audit.source='accounting_manager'
           AND audit.action='accounting_reset_previewed'
           AND audit.detail=p_preview_id::text
           AND (audit.payload::jsonb)->>'allocation_version'
               = p_allocation_version::text
           AND (audit.payload::jsonb)->>'allocation_config_hash'
               = p_allocation_config_hash
           AND (audit.payload::jsonb)->'allocations' = canonical_allocations
    ) OR p_audit_payload->>'allocation_version' IS DISTINCT FROM
            p_allocation_version::text
       OR p_audit_payload->>'allocation_config_hash' IS DISTINCT FROM
            p_allocation_config_hash
       OR p_audit_payload->'allocations' IS DISTINCT FROM canonical_allocations THEN
        RAISE EXCEPTION 'reset allocation configuration differs from preview authority'
            USING ERRCODE='40001';
    END IF;

    result := public.activate_accounting_reset(
        p_preview_id,p_operator_identity,p_token_hash,p_source_hash,
        p_credential_fingerprint,p_source_event_time,p_fetched_at,
        p_account_mode,p_position_mode,p_baseline_amount,p_asset,
        p_spot_usdt_free,p_spot_usdt_locked,p_inventory,p_signed_balances,
        p_symbol_universe,p_source_payload,p_audit_payload
    );
    candidate_epoch := (result->>'epoch_id')::uuid;
    SELECT pool.* INTO target_pool
      FROM public.accounting_pools AS pool
      JOIN public.accounting_epochs AS epoch ON epoch.pool_id=pool.id
     WHERE epoch.id=candidate_epoch AND epoch.state='ACTIVE'
     FOR UPDATE OF pool;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'allocation reset candidate is not active'
            USING ERRCODE='40001';
    END IF;
    UPDATE public.accounting_epochs
       SET allocation_config_hash=p_allocation_config_hash,
           tie_out_evidence=tie_out_evidence || pg_catalog.jsonb_build_object(
               'allocation_version',p_allocation_version,
               'allocation_config_hash',p_allocation_config_hash,
               'allocation_total_pct',allocation_total::text
           )
     WHERE id=candidate_epoch AND allocation_config_hash IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'epoch allocation authority was already initialized'
            USING ERRCODE='40001';
    END IF;

    PERFORM public.append_accounting_journal_event(
        candidate_epoch,NULL,'CAPITAL_TRANSFER',target_pool.asset,p_asset,0,
        'reset-reserve:' || p_preview_id::text,NULL,p_source_event_time,
        pg_catalog.jsonb_build_array(
            pg_catalog.jsonb_build_object(
                'currency',target_pool.asset,'asset',p_asset,
                'account_scope','HOUSE','account_key','HOUSE/UNATTRIBUTED',
                'component','CAPITAL_TRANSFER','amount',(-p_baseline_amount)::text
            ),
            pg_catalog.jsonb_build_object(
                'currency',target_pool.asset,'asset',p_asset,
                'account_scope','HOUSE','account_key','HOUSE/RESERVE',
                'component','CAPITAL_TRANSFER','amount',p_baseline_amount::text
            )
        )
    );
    PERFORM pg_catalog.set_config(
        'nt.accounting_reset_allocation_activation','on',true
    );
    FOR inventory_item IN
        SELECT item FROM pg_catalog.jsonb_array_elements(p_inventory) AS item
         ORDER BY item->>'asset'
    LOOP
        inventory_asset := inventory_item->>'asset';
        inventory_amount := (inventory_item->>'amount')::numeric;
        PERFORM public.append_accounting_journal_event(
            candidate_epoch,NULL,'CAPITAL_TRANSFER',target_pool.asset,
            inventory_asset,0,
            'reset-unallocated-inventory:' || p_preview_id::text || ':' ||
                inventory_asset,
            NULL,p_source_event_time,
            pg_catalog.jsonb_build_array(
                pg_catalog.jsonb_build_object(
                    'currency',target_pool.asset,'asset',inventory_asset,
                    'account_scope','HOUSE',
                    'account_key','HOUSE/INVENTORY:' || inventory_asset,
                    'component','CAPITAL_TRANSFER',
                    'amount',(-inventory_amount)::text
                ),
                pg_catalog.jsonb_build_object(
                    'currency',target_pool.asset,'asset',inventory_asset,
                    'account_scope','HOUSE',
                    'account_key','HOUSE/UNALLOCATED_ASSETS',
                    'component','CAPITAL_TRANSFER',
                    'amount',inventory_amount::text
                )
            )
        );
    END LOOP;
    FOR allocation IN
        SELECT item FROM pg_catalog.jsonb_array_elements(canonical_allocations) AS item
         ORDER BY (item->>'strategy_id') COLLATE "C"
    LOOP
        strategy_id := allocation->>'strategy_id';
        allocation_pct := (allocation->>'allocation_pct')::numeric;
        unrounded_opening := p_baseline_amount * allocation_pct / 100;
        strategy_opening := trunc(unrounded_opening,3);
        opening_residual := unrounded_opening-strategy_opening;
        activation_event_id := public.append_accounting_journal_event(
            candidate_epoch,NULL,'OPENING_ALLOCATION',target_pool.asset,p_asset,0,
            'reset-allocation:' || p_preview_id::text || ':' || strategy_id,
            NULL,p_source_event_time,
            pg_catalog.jsonb_build_array(
                pg_catalog.jsonb_build_object(
                    'currency',target_pool.asset,'asset',p_asset,
                    'account_scope','STRATEGY','account_key',strategy_id,
                    'component','OPENING_ALLOCATION','amount',strategy_opening::text
                ),
                pg_catalog.jsonb_build_object(
                    'currency',target_pool.asset,'asset',p_asset,
                    'account_scope','HOUSE','account_key','HOUSE/RESERVE',
                    'component','OPENING_ALLOCATION','amount',(-unrounded_opening)::text
                )
            ) || CASE WHEN opening_residual=0 THEN '[]'::jsonb ELSE
                pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
                    'currency',target_pool.asset,'asset',p_asset,
                    'account_scope','HOUSE','account_key','HOUSE/ROUNDING',
                    'component','ROUNDING','amount',opening_residual::text
                )) END
        );
        INSERT INTO public.strategy_capital_allocations(
            pool_id,epoch_id,pool_key,strategy_id,allocation_pct,
            allocation_version,allocation_config_hash,activation_state,
            activation_journal_event_id,opening_allocation,
            approved_capital_transfers,effective_at,activated_at,actor,reason,
            audit_identity
        ) VALUES (
            target_pool.id,candidate_epoch,target_pool.pool_key,strategy_id,
            allocation_pct,p_allocation_version,p_allocation_config_hash,'ACTIVE',
            activation_event_id,strategy_opening,0,p_source_event_time,
            pg_catalog.clock_timestamp(),p_operator_identity,
            'explicit signed Binance reset opening allocation',
            'reset:' || p_preview_id::text || ':' || strategy_id
        );
    END LOOP;

    SELECT count(*) INTO allocation_count
      FROM public.strategy_capital_allocations
     WHERE pool_id=target_pool.id AND epoch_id=candidate_epoch
       AND activation_state='ACTIVE'
       AND allocation_version=p_allocation_version
       AND allocation_config_hash=p_allocation_config_hash;
    SELECT COALESCE(sum(posting.amount),0),
           COALESCE(sum(event.amount),0),
           COALESCE(sum(posting.amount) FILTER (
               WHERE posting.account_scope='HOUSE'
                 AND posting.account_key='HOUSE/UNATTRIBUTED'
                 AND posting.asset=p_asset
           ),0)
      INTO account_total,pool_total,unattributed_total
      FROM public.accounting_journal_events AS event
      JOIN public.accounting_postings AS posting ON posting.journal_event_id=event.id
     WHERE event.epoch_id=candidate_epoch AND event.asset=p_asset;
    IF allocation_count <> jsonb_array_length(canonical_allocations)
       OR account_total IS DISTINCT FROM p_baseline_amount
       OR pool_total IS DISTINCT FROM p_baseline_amount
       OR unattributed_total IS DISTINCT FROM 0
       OR EXISTS (
           SELECT 1 FROM public.strategy_capital_allocations AS snapshot
            WHERE snapshot.epoch_id=candidate_epoch
              AND snapshot.activation_state='ACTIVE'
              AND snapshot.allocation_config_hash IS DISTINCT FROM
                  p_allocation_config_hash
       ) THEN
        RAISE EXCEPTION 'allocation reset conservation or snapshot invariant failed'
            USING ERRCODE='23514';
    END IF;
    RETURN result;
END
$function$;
ALTER FUNCTION public.activate_accounting_reset(
    uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
    numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.activate_accounting_reset(
    uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
    numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) FROM PUBLIC,strategy_user,accounting_manager,accounting_coordinator;
REVOKE EXECUTE ON FUNCTION public.activate_accounting_reset(
    uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
    numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb
) FROM accounting_reset_intent;
GRANT EXECUTE ON FUNCTION public.activate_accounting_reset(
    uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
    numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) TO accounting_reset_intent;
""")

    _replace_strategy_capital_pnl_summary()

    op.execute("ALTER TABLE public.strategy_capital_allocations OWNER TO accounting_owner")
    op.execute("ALTER TABLE public.strategy_inventory_lots OWNER TO accounting_owner")
    op.execute("REVOKE ALL ON TABLE public.strategy_capital_allocations FROM PUBLIC")
    op.execute("REVOKE ALL ON TABLE public.strategy_inventory_lots FROM PUBLIC")
    op.execute(
        "REVOKE ALL ON TABLE public.strategy_capital_allocations "
        "FROM strategy_user, marketdata_reader, accounting_manager, "
        "accounting_coordinator, accounting_ingest, accounting_reader"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.strategy_inventory_lots "
        "FROM strategy_user, marketdata_reader, accounting_manager, "
        "accounting_coordinator, accounting_ingest, accounting_reader"
    )
    op.execute(
        "GRANT SELECT ON TABLE public.strategy_capital_allocations TO accounting_reader"
    )
    op.execute(
        "GRANT SELECT ON TABLE public.strategy_inventory_lots TO accounting_reader"
    )

    op.execute(
        "REVOKE ALL ON TABLE public.strategy_instrument_claims FROM PUBLIC"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.strategy_instrument_claims "
        "FROM strategy_user, marketdata_reader, accounting_manager, "
        "accounting_coordinator, accounting_ingest, accounting_reader"
    )
    op.execute(
        "GRANT SELECT ON TABLE public.strategy_instrument_claims "
        "TO strategy_user, accounting_reader"
    )
    # The SECURITY DEFINER conflict trigger owns no broad table role; grant
    # only the canonical-registry read it needs to serialize/check conflicts.
    op.execute(
        "GRANT SELECT ON TABLE public.strategy_instrument_claims TO accounting_owner"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.order_events FROM PUBLIC"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.order_events "
        "FROM strategy_user"
    )
    op.execute("GRANT SELECT ON TABLE public.order_events TO strategy_user")
    op.execute("""
GRANT INSERT (event_type, trader_id, strategy_id, instrument_id, client_order_id,
    venue_order_id, account_id, side, order_type, quantity, price,
    trigger_price, reason, last_qty, last_px, cum_qty, avg_px, commission,
    liquidity_side, reconciliation, ts_event, ts_init, tags
) ON TABLE public.order_events TO strategy_user
""")
    op.execute(
        "GRANT USAGE, SELECT ON SEQUENCE public.order_events_id_seq TO strategy_user"
    )
    op.execute(
        "GRANT SELECT, INSERT ON TABLE public.order_events TO accounting_owner"
    )
    op.execute("""
GRANT UPDATE (pool_id, epoch_id, position_side, venue_trade_id, venue_fill_id,
    venue_event_id, position_id, venue_position_id, commission_asset,
    commission_currency, commission_amount, fee_price, fee_price_source,
    fee_price_at
) ON TABLE public.order_events TO accounting_owner
""")
    op.execute(
        "GRANT USAGE, SELECT ON SEQUENCE public.order_events_id_seq TO accounting_owner"
    )
    op.execute("""
REVOKE INSERT, UPDATE ON TABLE public.funding_adjustments FROM strategy_user;
GRANT INSERT (id, position_id, strategy_id, instrument_id, adjustment_type,
    pnl_change, cumulative_pnl, ts_event, ts_init, created_at)
    ON TABLE public.funding_adjustments TO strategy_user;
GRANT SELECT, INSERT, UPDATE (position_side, signed_quantity, quantity_at_ns,
    expected_leg_count, margin_type, evidence_source, pnl_change, cumulative_pnl)
    ON TABLE public.funding_adjustments TO accounting_owner;
GRANT USAGE, SELECT ON SEQUENCE public.funding_adjustments_id_seq TO accounting_owner;
GRANT SELECT ON TABLE public.funding_adjustments TO accounting_ingest;
""")
    op.execute("""
GRANT EXECUTE ON FUNCTION public.record_strategy_entry_intent(
    text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,
    text,numeric,text,timestamptz,text,text
) TO strategy_user
""")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.read_strategy_capital_snapshot(text,text) "
        "TO strategy_user"
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(r"""
DO $evidence_guard$
BEGIN
    IF EXISTS (SELECT 1 FROM public.strategy_capital_allocations LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.strategy_inventory_lots LIMIT 1)
       OR EXISTS (
            SELECT 1 FROM public.account_reconciliation_runs
             WHERE reset_allocation_config IS NOT NULL LIMIT 1
       )
       OR EXISTS (
            SELECT 1 FROM public.accounting_journal_events
             WHERE reclassifies_event_id IS NOT NULL
                OR source_evidence_event_id IS NOT NULL LIMIT 1
       )
       OR EXISTS (
            SELECT 1 FROM public.funding_adjustments
             WHERE position_side IS NOT NULL LIMIT 1
       )
       OR EXISTS (
            SELECT 1 FROM public.order_events
             WHERE request_id IS NOT NULL OR venue_trade_id IS NOT NULL
                OR venue_fill_id IS NOT NULL OR venue_event_id IS NOT NULL
             LIMIT 1
       )
       OR EXISTS (
            SELECT 1 FROM public.strategy_instrument_claims
             WHERE request_id NOT LIKE 'legacy:%'
                OR position_side <> 'BOTH'
                OR venue_position_id IS NOT NULL
                OR reservation_id IS NOT NULL
                OR lifecycle_state NOT IN ('ACTIVE','RELEASED')
             LIMIT 1
       ) THEN
        RAISE EXCEPTION
            'refusing downgrade 014: strategy accounting evidence exists; preserve the schema and use forward operational rollback'
            USING ERRCODE = '55000';
    END IF;
END
$evidence_guard$;
""")
    op.execute(r"""
REVOKE EXECUTE ON FUNCTION public.activate_accounting_reset(
    uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
    numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
) FROM accounting_reset_intent;
DROP FUNCTION public.activate_accounting_reset(
    uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
    numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb,bigint,text,jsonb
);
DROP TRIGGER trg_protect_accounting_epoch_allocation_hash
    ON public.accounting_epochs;
DROP FUNCTION public.protect_accounting_epoch_allocation_hash();
CREATE OR REPLACE FUNCTION public.create_accounting_reset_preview(
    p_pool_id uuid, p_payload_hash text, p_source_hash text,
    p_operator_identity text, p_token_hash text, p_expires_at timestamptz,
    p_audit_payload jsonb
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE preview_id uuid;
BEGIN
    preview_id := public.create_accounting_reset_preview(
        p_pool_id,p_payload_hash,p_source_hash,p_operator_identity,
        p_token_hash,p_expires_at
    );
    INSERT INTO public.nui_audit_log(
        source,actor,action,payload,result,detail
    ) VALUES (
        'accounting_manager',p_operator_identity,'accounting_reset_previewed',
        p_audit_payload::text,'previewed',preview_id::text
    );
    RETURN preview_id;
END
$function$;
GRANT EXECUTE ON FUNCTION public.activate_accounting_reset(
    uuid,text,text,text,text,timestamptz,timestamptz,text,text,numeric,text,
    numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb
) TO accounting_reset_intent;
""")
    op.drop_column(
        "account_reconciliation_runs", "reset_allocation_config", schema="public"
    )
    _restore_legacy_strategy_capital_pnl_summary()
    op.execute(
        "REVOKE SELECT ON TABLE public.strategies, public.equity_snapshots, "
        "public.live_trades, public.nt_core_portfolio_snapshots FROM accounting_owner"
    )
    op.execute(
        "DROP FUNCTION public.append_attributed_event_compensation_pair("
        "uuid,text,text,text,timestamptz,jsonb,text,timestamptz,jsonb)"
    )
    op.execute(
        "DROP FUNCTION public.append_strategy_attribution_event(uuid,uuid,text,jsonb)"
    )
    op.execute(
        "DROP FUNCTION public.record_strategy_fill_evidence("
        "bigint,text,text,text,text,text,text,text,text,text,text,text,"
        "numeric,text,text,numeric,text,timestamptz)"
    )
    op.execute(
        "DROP FUNCTION public.record_strategy_funding_adjustment("
        "text,text,text,numeric,numeric,bigint,bigint)"
    )
    op.execute(
        "DROP FUNCTION public.record_strategy_funding_evidence("
        "text,text,text,text,numeric,bigint,bigint,integer,text,text)"
    )
    op.execute(
        "DROP FUNCTION public.consume_strategy_spot_lots("
        "uuid,uuid,bigint,text,text,text,numeric,text,text,text,timestamptz)"
    )
    op.execute(
        "DROP FUNCTION public.record_strategy_spot_buy_lot("
        "uuid,uuid,bigint,text,text,text,numeric,numeric,numeric,text,text,text,"
        "text,text,timestamptz)"
    )
    op.execute(
        "DROP TRIGGER trg_protect_strategy_funding_evidence "
        "ON public.funding_adjustments"
    )
    op.execute("DROP FUNCTION public.protect_strategy_funding_evidence()")
    op.execute(
        "DROP TRIGGER trg_attach_spot_journal_source_evidence "
        "ON public.accounting_journal_events"
    )
    op.execute("DROP FUNCTION public.attach_spot_journal_source_evidence()")
    op.execute(
        "DROP TRIGGER trg_validate_attribution_effective_topology "
        "ON public.accounting_journal_events"
    )
    op.execute("DROP FUNCTION public.validate_attribution_effective_topology()")
    op.execute(
        "DROP TRIGGER trg_validate_accounting_reclassification "
        "ON public.accounting_journal_events"
    )
    op.execute("DROP FUNCTION public.validate_accounting_reclassification()")
    op.execute("DROP FUNCTION public.accounting_correction_root_is_effective(uuid)")
    op.drop_constraint(
        "ck_accounting_journal_reclassification_shape",
        "accounting_journal_events", schema="public", type_="check",
    )
    op.drop_constraint(
        "uq_accounting_journal_one_reclassification",
        "accounting_journal_events", schema="public", type_="unique",
    )
    op.drop_constraint(
        "fk_accounting_journal_reclassification_domain",
        "accounting_journal_events", schema="public", type_="foreignkey",
    )
    op.drop_column(
        "accounting_journal_events", "reclassifies_event_id", schema="public"
    )
    op.drop_constraint(
        "fk_accounting_journal_source_evidence",
        "accounting_journal_events", schema="public", type_="foreignkey",
    )
    op.drop_column(
        "accounting_journal_events", "source_evidence_event_id", schema="public"
    )
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE ON TABLE public.funding_adjustments "
        "FROM accounting_owner"
    )
    op.execute(
        "REVOKE USAGE, SELECT ON SEQUENCE public.funding_adjustments_id_seq "
        "FROM accounting_owner"
    )
    op.execute(
        "REVOKE SELECT ON TABLE public.funding_adjustments FROM accounting_ingest"
    )
    op.execute(
        "REVOKE INSERT, UPDATE ON TABLE public.funding_adjustments FROM strategy_user"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE public.funding_adjustments "
        "TO strategy_user"
    )
    op.drop_constraint(
        "ck_funding_adjustments_exact_snapshot",
        "funding_adjustments", schema="public", type_="check",
    )
    op.drop_index(
        "uq_funding_adjustments_boundary_leg",
        table_name="funding_adjustments", schema="public",
    )
    for column in (
        "evidence_source", "margin_type", "expected_leg_count", "quantity_at_ns",
        "signed_quantity",
        "position_side",
    ):
        op.drop_column("funding_adjustments", column, schema="public")
    op.alter_column(
        "funding_adjustments", "pnl_change", schema="public",
        existing_type=sa.Numeric(20, 8), nullable=False,
    )
    op.execute(
        "REVOKE ALL ON TABLE public.order_events FROM strategy_user"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE public.order_events TO strategy_user"
    )
    op.execute(
        "DROP FUNCTION public.record_strategy_entry_intent("
        "text,text,text,text,text,text,text,text,numeric,numeric,numeric,numeric,"
        "text,numeric,text,timestamptz,text,text)"
    )
    op.execute("DROP FUNCTION public.read_strategy_capital_snapshot(text,text)")
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE ON TABLE public.order_events FROM accounting_owner"
    )
    op.execute(
        "REVOKE USAGE, SELECT ON SEQUENCE public.order_events_id_seq "
        "FROM accounting_owner"
    )
    op.execute(
        "REVOKE SELECT ON TABLE public.strategy_instrument_claims FROM accounting_owner"
    )
    # 014 is the first revision to expose legacy claims to accounting_reader.
    # Remove that dependency so a downgrade through 011 can drop the role.
    op.execute(
        "REVOKE SELECT ON TABLE public.strategy_instrument_claims FROM accounting_reader"
    )
    op.execute("DROP TRIGGER trg_validate_strategy_instrument_claim ON public.strategy_instrument_claims")
    op.execute("DROP FUNCTION public.validate_strategy_instrument_claim()")
    op.execute("DROP TRIGGER trg_protect_strategy_order_event_evidence ON public.order_events")
    op.execute("DROP FUNCTION public.protect_strategy_order_event_evidence()")
    op.execute("DROP TRIGGER trg_protect_strategy_inventory_lot ON public.strategy_inventory_lots")
    op.execute("DROP FUNCTION public.protect_strategy_inventory_lot()")
    op.execute("DROP TRIGGER trg_validate_strategy_capital_allocation ON public.strategy_capital_allocations")
    op.execute("DROP FUNCTION public.validate_strategy_capital_allocation()")

    op.drop_constraint("fk_strategy_instrument_claims_epoch", "strategy_instrument_claims", schema="public", type_="foreignkey")
    op.drop_constraint("uq_strategy_instrument_claims_request", "strategy_instrument_claims", schema="public", type_="unique")
    op.drop_index("idx_strategy_instrument_claims_active_native", table_name="strategy_instrument_claims", schema="public")
    op.drop_constraint("strategy_instrument_claims_pkey", "strategy_instrument_claims", schema="public", type_="primary")
    for column in (
        "released_at", "created_at", "lifecycle_state", "reservation_id",
        "venue_position_id", "position_side", "epoch_id", "pool_key", "request_id", "claim_id",
    ):
        op.drop_column("strategy_instrument_claims", column, schema="public")
    op.create_primary_key(
        "strategy_instrument_claims_pkey",
        "strategy_instrument_claims", ["strategy_id", "instrument_id"], schema="public",
    )
    op.create_index(
        "uq_strategy_instrument_claims_one_active_owner",
        "strategy_instrument_claims", ["instrument_id"], unique=True,
        postgresql_where=sa.text("active IS TRUE"), schema="public",
    )
    op.execute("GRANT SELECT ON TABLE public.strategy_instrument_claims TO strategy_user")

    for index in (
        "uq_order_events_venue_event_replay", "uq_order_events_venue_fill_replay",
        "uq_order_events_venue_trade_replay", "uq_order_events_entry_intent_client",
        "uq_order_events_entry_intent_request",
    ):
        op.drop_index(index, table_name="order_events", schema="public")
    for constraint in (
        "ck_order_events_venue_event_identity",
        "ck_order_events_venue_fill_identity",
        "ck_order_events_venue_trade_identity",
    ):
        op.drop_constraint(constraint, "order_events", schema="public", type_="check")
    op.drop_constraint("ck_order_events_entry_intent_evidence", "order_events", schema="public", type_="check")
    op.drop_constraint("ck_order_events_strategy_position_side", "order_events", schema="public", type_="check")
    op.drop_constraint("fk_order_events_strategy_accounting_epoch_pool", "order_events", schema="public", type_="foreignkey")
    op.drop_constraint("fk_order_events_strategy_accounting_pool", "order_events", schema="public", type_="foreignkey")
    for column in (
        "fee_price_at", "fee_price_source", "fee_price", "commission_amount",
        "commission_currency", "commission_asset", "venue_position_id", "position_id",
        "venue_event_id", "venue_fill_id", "venue_trade_id", "intent_config_hash",
        "price_evidence_at", "price_evidence_source", "price_evidence", "margin_mode",
        "requested_leverage", "desired_notional", "desired_quantity", "desired_capital",
        "position_side", "epoch_id", "pool_id", "request_id",
    ):
        op.drop_column("order_events", column, schema="public")

    op.drop_table("strategy_inventory_lots", schema="public")
    op.drop_table("strategy_capital_allocations", schema="public")
    op.drop_constraint(
        "ck_accounting_posting_house_account_key",
        "accounting_postings",
        schema="public",
        type_="check",
    )
    op.execute("DROP FUNCTION public.is_canonical_house_account_key(text)")
