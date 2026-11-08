"""015 — reject unscoped core aggregates as strategy-owned PnL.

Core portfolio snapshots remain available only as diagnostics.  Legacy/off-mode
strategy economics come exclusively from strategy-owned live_trades evidence,
and incomplete evidence propagates NULL instead of a plausible substitute.
"""
from __future__ import annotations

from alembic import op


revision = "015_fix_nui_pnl_misattribution"
down_revision = "014_extend_strategy_accounting"
branch_labels = None
depends_on = None


_REVISION_015_FUNCTION = r"""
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
    projection_unavailable_reason text,
    pnl_7d_unknown_count bigint,
    diagnostic_core_realized_pnl numeric,
    diagnostic_core_unrealized_pnl numeric,
    diagnostic_core_net_exposure numeric,
    diagnostic_core_source text,
    core_scope_status text,
    core_consistency_status text,
    attribution_conflict boolean
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $function$
WITH
legacy_latest_core AS (
    SELECT DISTINCT ON (snapshot.strategy_id,snapshot.currency)
           snapshot.strategy_id,snapshot.realized_pnl,snapshot.unrealized_pnl,
           snapshot.net_exposure,snapshot.source,snapshot.stale
      FROM public.nt_core_portfolio_snapshots AS snapshot
     WHERE snapshot.currency=upper(COALESCE(p_report_currency,'USDT'))
     ORDER BY snapshot.strategy_id,snapshot.currency,snapshot.created_at DESC,
              snapshot.id DESC
),
legacy_trade_pnl AS (
    SELECT lt.strategy_id,
           sum(CASE WHEN lt.status='open' THEN COALESCE(
               lt.stake_amount_num,
               lt.stake_amount::numeric,
               CASE
                 WHEN COALESCE(lt.qty_num,lt.qty::numeric) IS NOT NULL
                  AND COALESCE(lt.entry_price_num,lt.entry_price::numeric) IS NOT NULL
                   THEN abs(COALESCE(lt.qty_num,lt.qty::numeric) *
                            COALESCE(lt.entry_price_num,lt.entry_price::numeric))
               END
           ) END) AS open_reserved_entry_capital,
           sum(CASE WHEN lt.status='open'
                     AND COALESCE(lt.qty_num,lt.qty::numeric) IS NOT NULL
                     AND NULLIF(
                           COALESCE(lt.current_price_num,lt.current_price::numeric),0
                         ) IS NOT NULL
               THEN abs(COALESCE(lt.qty_num,lt.qty::numeric) *
                        NULLIF(
                          COALESCE(lt.current_price_num,lt.current_price::numeric),0
                        ))
               END) AS open_mark_notional,
           sum(CASE WHEN lt.status='open' AND (
                    p_trade_date_override IS NULL OR
                    (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                     AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override)
               THEN COALESCE(lt.upnl_usdt_num,lt.upnl_usdt::numeric)
               END) AS unrealized_pnl,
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
               (p_trade_date_override IS NULL AND lt.exit_ts IS NULL)
               OR ((
                   (p_trade_date_override IS NULL
                    AND lt.exit_ts >= now()-interval '7 days')
                   OR (p_trade_date_override IS NOT NULL AND
                       (COALESCE(lt.exit_ts,lt.created_ts,lt.entry_ts)
                        AT TIME ZONE 'Asia/Dubai')::date=p_trade_date_override)
               ) AND public.verified_realized_pnl(
                   p_report_currency,lt.pnl_currency,lt.pnl_usdt_num,lt.pnl_usdt,
                   lt.entry_price_num,lt.entry_price,lt.exit_price_num,lt.exit_price,
                   lt.qty_num,lt.qty,lt.fee_usdt_num,lt.fee_usdt,lt.direction,lt.pos_dir
               ) IS NULL)
           )) AS pnl_7d_unknown_count,
           count(*) FILTER (WHERE lt.status<>'open'
                            AND p_trade_date_override IS NULL
                            AND lt.exit_ts IS NULL)
             AS pnl_7d_membership_unknown_count,
           count(*) FILTER (WHERE lt.status<>'open') AS all_time_closed_count,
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
           count(*) FILTER (WHERE lt.status='open'
                            AND NULLIF(
                                  COALESCE(lt.current_price_num,lt.current_price::numeric),0
                                )
                                IS NOT NULL
                            AND COALESCE(lt.upnl_usdt_num,lt.upnl_usdt::numeric)
                                IS NOT NULL) AS open_priced_count,
           count(*) FILTER (WHERE lt.status='open'
                            AND (NULLIF(
                                   COALESCE(lt.current_price_num,lt.current_price::numeric),0
                                 )
                                   IS NULL
                              OR COALESCE(lt.upnl_usdt_num,lt.upnl_usdt::numeric)
                                   IS NULL)) AS open_unpriced_count,
           count(*) FILTER (WHERE lt.status='open'
                             AND COALESCE(lt.qty_num,lt.qty::numeric) IS NULL)
             AS open_missing_quantity_count,
           count(*) FILTER (WHERE lt.status='open'
                             AND COALESCE(lt.stake_amount_num,lt.stake_amount::numeric)
                                   IS NULL
                             AND COALESCE(lt.entry_price_num,lt.entry_price::numeric)
                                   IS NULL)
             AS open_missing_cost_basis_count,
           count(*) FILTER (WHERE lt.status='open'
                             AND COALESCE(lt.stake_amount_num,lt.stake_amount::numeric)
                                   IS NULL
                             AND (
                               COALESCE(lt.qty_num,lt.qty::numeric) IS NULL
                               OR COALESCE(lt.entry_price_num,lt.entry_price::numeric)
                                    IS NULL
                             ))
             AS open_reserved_unknown_count,
           count(*) FILTER (WHERE lt.status='open'
                             AND (
                               COALESCE(lt.qty_num,lt.qty::numeric) IS NULL
                               OR NULLIF(
                                    COALESCE(lt.current_price_num,lt.current_price::numeric),0
                                  )
                                    IS NULL
                             ))
             AS open_mark_notional_unknown_count
      FROM public.live_trades AS lt GROUP BY lt.strategy_id
),
legacy_evidence AS (
    SELECT s.id AS strategy_id,s.display_name AS strategy_name,
           COALESCE(s.initial_equity,0)::numeric AS allocated_capital,
           CASE WHEN COALESCE(t.open_count,0)=0 THEN 0
                WHEN COALESCE(t.open_reserved_unknown_count,0)>0 THEN NULL
                ELSE t.open_reserved_entry_capital END AS open_reserved_entry_capital,
           CASE WHEN COALESCE(t.open_count,0)=0 THEN 0
                WHEN COALESCE(t.open_mark_notional_unknown_count,0)>0 THEN NULL
                ELSE t.open_mark_notional END AS open_mark_notional,
           t.realized_pnl AS trade_realized_pnl,
           t.unrealized_pnl AS trade_unrealized_pnl,
           t.pnl_7d AS trade_pnl_7d,
           COALESCE(t.pnl_7d_unknown_count,0) AS pnl_7d_unknown_count,
           COALESCE(t.pnl_7d_membership_unknown_count,0)
             AS pnl_7d_membership_unknown_count,
           COALESCE(t.all_time_closed_count,0) AS all_time_closed_count,
           COALESCE(t.closed_verified_count,0) AS closed_verified_count,
           COALESCE(t.closed_unknown_count,0) AS closed_unknown_count,
           COALESCE(t.closed_total_count,0) AS closed_total_count,
           COALESCE(t.open_count,0) AS open_count,
           COALESCE(t.open_priced_count,0) AS open_priced_count,
           COALESCE(t.open_unpriced_count,0) AS open_unpriced_count,
           COALESCE(t.open_missing_quantity_count,0) AS open_missing_quantity_count,
           COALESCE(t.open_missing_cost_basis_count,0)
             AS open_missing_cost_basis_count,
           COALESCE(t.open_reserved_unknown_count,0)
             AS open_reserved_unknown_count,
           COALESCE(t.open_mark_notional_unknown_count,0)
             AS open_mark_notional_unknown_count,
           core.realized_pnl AS diagnostic_core_realized_pnl,
           core.unrealized_pnl AS diagnostic_core_unrealized_pnl,
           core.net_exposure AS diagnostic_core_net_exposure,
           core.source AS diagnostic_core_source,
           core.stale AS diagnostic_core_stale,
           CASE
             WHEN core.strategy_id IS NULL THEN 'MISSING'
             WHEN core.source IN (
                    'nt_core_portfolio',
                    'nt_core_reconciled_portfolio_unscoped'
                  ) THEN 'UNSCOPED'
             ELSE 'UNKNOWN_UNTRUSTED_SOURCE'
           END AS core_scope_status,
           (
             (core.realized_pnl<>0 AND COALESCE(t.all_time_closed_count,0)=0)
             OR (
               (core.unrealized_pnl<>0 OR core.net_exposure<>0)
               AND COALESCE(t.open_count,0)=0
             )
           ) IS TRUE AS attribution_conflict
      FROM public.strategies AS s
      LEFT JOIN legacy_trade_pnl AS t ON t.strategy_id=s.id
      LEFT JOIN legacy_latest_core AS core ON core.strategy_id=s.id
),
legacy_classified AS (
    SELECT evidence.*,
           CASE
             WHEN evidence.diagnostic_core_source IS NULL THEN 'NOT_AVAILABLE'
             WHEN evidence.attribution_conflict THEN 'IMPOSSIBLE_ATTRIBUTION'
             WHEN evidence.diagnostic_core_stale THEN 'STALE'
             WHEN p_trade_date_override IS NOT NULL THEN 'NOT_COMPARABLE'
             WHEN evidence.closed_total_count>0
              AND evidence.closed_unknown_count=0
              AND evidence.diagnostic_core_realized_pnl
                    IS DISTINCT FROM evidence.trade_realized_pnl
               THEN 'REALIZED_DISAGREEMENT'
             WHEN evidence.closed_total_count>0
              AND evidence.closed_unknown_count=0
              AND evidence.diagnostic_core_realized_pnl=evidence.trade_realized_pnl
               THEN 'REALIZED_MATCH'
             ELSE 'NOT_COMPARABLE'
           END AS core_consistency_status
      FROM legacy_evidence AS evidence
),
legacy_rows AS (
    SELECT classified.*,
           CASE
             WHEN classified.attribution_conflict
               OR classified.open_unpriced_count>0
               OR classified.open_missing_quantity_count>0
               OR classified.open_missing_cost_basis_count>0 THEN NULL
             ELSE classified.open_mark_notional
           END AS capital_deployed,
           CASE
             WHEN classified.attribution_conflict
               OR classified.closed_unknown_count>0 THEN NULL
             ELSE COALESCE(classified.trade_realized_pnl,0)
           END AS realized_pnl,
           CASE
             WHEN classified.attribution_conflict
               OR classified.open_unpriced_count>0 THEN NULL
             ELSE COALESCE(classified.trade_unrealized_pnl,0)
           END AS unrealized_pnl,
           CASE
             WHEN classified.pnl_7d_unknown_count>0 THEN NULL
             ELSE COALESCE(classified.trade_pnl_7d,0)
           END AS pnl_7d,
           'live_trades_strategy_owned'::text AS source,
           CASE
             WHEN classified.attribution_conflict THEN 'ATTRIBUTION_CONFLICT'
             WHEN classified.closed_unknown_count>0
               OR classified.pnl_7d_unknown_count>0
               OR classified.open_unpriced_count>0
               OR classified.open_missing_quantity_count>0
               OR classified.open_missing_cost_basis_count>0 THEN 'INCOMPLETE'
             ELSE 'COMPLETE'
           END AS coverage_status,
           CASE
             WHEN classified.attribution_conflict
               THEN CASE
                 -- Diagnose only the missing strategy-owned evidence that made
                 -- the unscoped core observation impossible to attribute.
                 WHEN classified.diagnostic_core_realized_pnl<>0
                  AND classified.all_time_closed_count=0
                  AND (
                    classified.diagnostic_core_unrealized_pnl<>0
                    OR classified.diagnostic_core_net_exposure<>0
                  )
                  AND classified.open_count=0
                   THEN 'unscoped core observation contradicts zero strategy-owned open and closed trades'
                 WHEN classified.diagnostic_core_realized_pnl<>0
                  AND classified.all_time_closed_count=0
                   THEN 'unscoped core realized PnL contradicts zero strategy-owned closed trades'
                 ELSE 'unscoped core unrealized PnL or exposure contradicts zero strategy-owned open trades'
               END
             WHEN classified.closed_unknown_count>0
               OR classified.pnl_7d_unknown_count>0
               OR classified.open_unpriced_count>0
               OR classified.open_missing_quantity_count>0
               OR classified.open_missing_cost_basis_count>0
               THEN concat_ws(
                 '; ',
                 CASE WHEN classified.closed_unknown_count>0
                   THEN 'one or more strategy-owned closed trades have unknown realized PnL'
                 END,
                 CASE WHEN classified.pnl_7d_membership_unknown_count>0
                   THEN 'one or more closed trades have missing exit time; seven-day window membership is unknown'
                 END,
                 CASE WHEN classified.pnl_7d_unknown_count>
                                classified.pnl_7d_membership_unknown_count
                   THEN 'one or more rolling seven-day strategy-owned closed trades have unknown realized PnL'
                 END,
                 CASE WHEN classified.open_unpriced_count>0
                   THEN 'one or more unpriced strategy-owned open trades make mark-dependent values unavailable'
                 END,
                 CASE WHEN classified.open_missing_quantity_count>0
                   THEN 'one or more strategy-owned open trades have missing quantity'
                 END,
                 CASE WHEN classified.open_missing_cost_basis_count>0
                   THEN 'one or more strategy-owned open trades have missing entry/stake cost basis'
                 END
               )
             ELSE NULL
           END AS unavailable_reason
      FROM legacy_classified AS classified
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
       legacy.allocated_capital+legacy.realized_pnl,
       legacy.allocated_capital+legacy.realized_pnl,
       CASE WHEN legacy.open_missing_quantity_count>0
                  OR legacy.open_missing_cost_basis_count>0 THEN NULL
            ELSE legacy.allocated_capital+legacy.realized_pnl+legacy.unrealized_pnl
       END,
       legacy.allocated_capital+legacy.realized_pnl+legacy.unrealized_pnl-
         legacy.capital_deployed,
       legacy.closed_unknown_count,legacy.closed_verified_count,
       legacy.closed_unknown_count,legacy.closed_total_count,legacy.open_count,
       legacy.open_priced_count,legacy.open_unpriced_count,legacy.source,
       upper(COALESCE(p_report_currency,'USDT')),
       upper(COALESCE(p_report_currency,'USDT')),
       'STRATEGY',NULL::text,NULL::text,NULL::uuid,NULL::text,NULL::text,
       NULL::bigint,NULL::text,NULL::text,NULL::numeric,NULL::numeric,NULL::numeric,
       NULL::numeric,legacy.trade_realized_pnl,NULL::numeric,NULL::numeric,NULL::numeric,
       NULL::numeric,NULL::numeric,NULL::numeric,NULL::numeric,NULL::bigint,
       legacy.coverage_status,false,legacy.unavailable_reason,
       legacy.pnl_7d_unknown_count,legacy.diagnostic_core_realized_pnl,
       legacy.diagnostic_core_unrealized_pnl,legacy.diagnostic_core_net_exposure,
       legacy.diagnostic_core_source,legacy.core_scope_status,
       legacy.core_consistency_status,legacy.attribution_conflict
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
       wallet.display_ready,wallet.unavailable_reason,
       0::bigint,NULL::numeric,NULL::numeric,NULL::numeric,NULL::text,
       NULL::text,NULL::text,false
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
       'UNREALIZED_AND_DEPLOYED_UNAVAILABLE',ready.display_ready,ready.unavailable_reason,
       0::bigint,NULL::numeric,NULL::numeric,NULL::numeric,NULL::text,
       NULL::text,NULL::text,false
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
"""


_REVISION_014_FUNCTION = r"""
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
"""


def _install_projection(function_sql: str) -> None:
    op.execute(
        "DROP FUNCTION IF EXISTS "
        "public.strategy_capital_pnl_summary(text,date,text,boolean)"
    )
    op.execute(function_sql)


def upgrade() -> None:
    _install_projection(_REVISION_015_FUNCTION)


def downgrade() -> None:
    _install_projection(_REVISION_014_FUNCTION)
