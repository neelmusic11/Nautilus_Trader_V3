-- Canonical strategy capital/PnL projection for operator displays.
--
-- NUI and Telegram must consume this function instead of maintaining separate
-- display formulas. Realized PnL is verified by verified_realized_pnl(...).
-- Open PnL is the latest strategy-owned equity_snapshots.open_pnl value, with
-- live_trades open uPnL only as a bootstrap fallback before the first equity
-- snapshot arrives.

CREATE OR REPLACE FUNCTION strategy_capital_pnl_summary(
    p_report_currency text DEFAULT 'USDT',
    p_trade_date_override date DEFAULT NULL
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
    capital_currency text
)
LANGUAGE sql
STABLE
AS $$
    WITH
    latest_equity AS (
        SELECT DISTINCT ON (strategy_id)
            strategy_id,
            equity,
            open_pnl
        FROM equity_snapshots
        ORDER BY strategy_id, id DESC
    ),
    trade_pnl AS (
        SELECT
            lt.strategy_id,
            SUM(CASE WHEN lt.status = 'open'
                THEN COALESCE(
                    lt.stake_amount_num,
                    NULLIF(lt.stake_amount::text, '')::numeric,
                    abs(COALESCE(lt.qty_num, lt.qty::numeric, 0) *
                        COALESCE(NULLIF(COALESCE(lt.entry_price_num, lt.entry_price::numeric), 0), 0)),
                    0
                )
                ELSE 0 END) AS open_reserved_entry_capital,
            SUM(CASE WHEN lt.status = 'open'
                THEN abs(COALESCE(lt.qty_num, lt.qty::numeric, 0) *
                         COALESCE(
                             NULLIF(COALESCE(lt.current_price_num, lt.current_price::numeric), 0),
                             NULLIF(COALESCE(lt.entry_price_num, lt.entry_price::numeric), 0),
                             0
                         ))
                ELSE 0 END) AS open_mark_notional,
            SUM(CASE WHEN lt.status = 'open'
                THEN COALESCE(lt.upnl_usdt_num, lt.upnl_usdt::numeric, 0)
                ELSE 0 END) AS live_trade_unrealized_pnl,
            SUM(CASE
                WHEN lt.status <> 'open'
                 AND (
                    p_trade_date_override IS NULL
                    OR (COALESCE(lt.exit_ts, lt.created_ts, lt.entry_ts) AT TIME ZONE 'Asia/Dubai')::date = p_trade_date_override
                 )
                THEN verified_realized_pnl(
                    p_report_currency,
                    lt.pnl_currency,
                    lt.pnl_usdt_num,
                    lt.pnl_usdt,
                    lt.entry_price_num,
                    lt.entry_price,
                    lt.exit_price_num,
                    lt.exit_price,
                    lt.qty_num,
                    lt.qty,
                    lt.fee_usdt_num,
                    lt.fee_usdt,
                    lt.direction,
                    lt.pos_dir
                ) END) AS realized_pnl,
            SUM(CASE
                WHEN lt.status <> 'open'
                 AND (
                    (
                        p_trade_date_override IS NULL
                        AND lt.exit_ts >= NOW() - INTERVAL '7 days'
                    )
                    OR (
                        p_trade_date_override IS NOT NULL
                        AND (COALESCE(lt.exit_ts, lt.created_ts, lt.entry_ts) AT TIME ZONE 'Asia/Dubai')::date = p_trade_date_override
                    )
                 )
                THEN verified_realized_pnl(
                    p_report_currency,
                    lt.pnl_currency,
                    lt.pnl_usdt_num,
                    lt.pnl_usdt,
                    lt.entry_price_num,
                    lt.entry_price,
                    lt.exit_price_num,
                    lt.exit_price,
                    lt.qty_num,
                    lt.qty,
                    lt.fee_usdt_num,
                    lt.fee_usdt,
                    lt.direction,
                    lt.pos_dir
                ) END) AS pnl_7d,
            COUNT(*) FILTER (
                WHERE lt.status <> 'open'
                  AND (
                    p_trade_date_override IS NULL
                    OR (COALESCE(lt.exit_ts, lt.created_ts, lt.entry_ts) AT TIME ZONE 'Asia/Dubai')::date = p_trade_date_override
                  )
            ) AS closed_total_count,
            COUNT(*) FILTER (
                WHERE lt.status <> 'open'
                  AND (
                    p_trade_date_override IS NULL
                    OR (COALESCE(lt.exit_ts, lt.created_ts, lt.entry_ts) AT TIME ZONE 'Asia/Dubai')::date = p_trade_date_override
                  )
                  AND verified_realized_pnl(
                    p_report_currency,
                    lt.pnl_currency,
                    lt.pnl_usdt_num,
                    lt.pnl_usdt,
                    lt.entry_price_num,
                    lt.entry_price,
                    lt.exit_price_num,
                    lt.exit_price,
                    lt.qty_num,
                    lt.qty,
                    lt.fee_usdt_num,
                    lt.fee_usdt,
                    lt.direction,
                    lt.pos_dir
                  ) IS NOT NULL
            ) AS closed_verified_count,
            COUNT(*) FILTER (
                WHERE lt.status <> 'open'
                  AND (
                    p_trade_date_override IS NULL
                    OR (COALESCE(lt.exit_ts, lt.created_ts, lt.entry_ts) AT TIME ZONE 'Asia/Dubai')::date = p_trade_date_override
                  )
                  AND verified_realized_pnl(
                    p_report_currency,
                    lt.pnl_currency,
                    lt.pnl_usdt_num,
                    lt.pnl_usdt,
                    lt.entry_price_num,
                    lt.entry_price,
                    lt.exit_price_num,
                    lt.exit_price,
                    lt.qty_num,
                    lt.qty,
                    lt.fee_usdt_num,
                    lt.fee_usdt,
                    lt.direction,
                    lt.pos_dir
                  ) IS NULL
            ) AS closed_unknown_count,
            COUNT(*) FILTER (WHERE lt.status = 'open') AS open_count,
            COUNT(*) FILTER (
                WHERE lt.status = 'open'
                  AND lt.current_price IS NOT NULL
                  AND COALESCE(lt.upnl_usdt_num, lt.upnl_usdt::numeric) IS NOT NULL
            ) AS open_priced_count,
            COUNT(*) FILTER (
                WHERE lt.status = 'open'
                  AND (
                    lt.current_price IS NULL
                    OR COALESCE(lt.upnl_usdt_num, lt.upnl_usdt::numeric) IS NULL
                  )
            ) AS open_unpriced_count
        FROM live_trades lt
        GROUP BY lt.strategy_id
    ),
    projected AS (
        SELECT
            s.id AS strategy_id,
            s.display_name AS strategy_name,
            COALESCE(s.initial_equity, 0)::numeric AS allocated_capital,
            COALESCE(t.open_reserved_entry_capital, 0) AS open_reserved_entry_capital,
            COALESCE(t.open_mark_notional, 0) AS open_mark_notional,
            COALESCE(t.realized_pnl, 0) AS realized_pnl,
            COALESCE(e.open_pnl, t.live_trade_unrealized_pnl, 0) AS unrealized_pnl,
            COALESCE(t.pnl_7d, 0) AS pnl_7d,
            COALESCE(t.closed_verified_count, 0) AS closed_verified_count,
            COALESCE(t.closed_unknown_count, 0) AS closed_unknown_count,
            COALESCE(t.closed_total_count, 0) AS closed_total_count,
            COALESCE(t.open_count, 0) AS open_count,
            COALESCE(t.open_priced_count, 0) AS open_priced_count,
            COALESCE(t.open_unpriced_count, 0) AS open_unpriced_count,
            CASE
                WHEN e.strategy_id IS NOT NULL THEN 'capital_summary_db_function:equity_snapshot_open_pnl'
                ELSE 'capital_summary_db_function:live_trades_open_pnl_fallback'
            END AS accounting_source
        FROM strategies s
        LEFT JOIN trade_pnl t ON t.strategy_id = s.id
        LEFT JOIN latest_equity e ON e.strategy_id = s.id
    )
    SELECT
        p.strategy_id,
        p.strategy_name,
        p.allocated_capital,
        p.open_reserved_entry_capital AS capital_deployed,
        p.open_reserved_entry_capital,
        p.open_mark_notional,
        p.realized_pnl,
        p.unrealized_pnl,
        p.realized_pnl + p.unrealized_pnl AS net_pnl,
        p.pnl_7d,
        p.allocated_capital + p.realized_pnl AS realized_capital,
        p.allocated_capital + p.realized_pnl AS current_capital,
        p.allocated_capital + p.realized_pnl + p.unrealized_pnl AS marked_equity,
        p.allocated_capital + p.realized_pnl - p.open_reserved_entry_capital AS capital_available,
        p.closed_unknown_count AS unknown_pnl_rows,
        p.closed_verified_count,
        p.closed_unknown_count,
        p.closed_total_count,
        p.open_count,
        p.open_priced_count,
        p.open_unpriced_count,
        p.accounting_source,
        upper(COALESCE(p_report_currency, 'USDT')) AS report_currency,
        upper(COALESCE(p_report_currency, 'USDT')) AS capital_currency
    FROM projected p
    ORDER BY p.strategy_name;
$$;

INSERT INTO schema_migrations(filename, checksum) VALUES ('55_strategy_capital_pnl_summary.sql', '7a4e0bfb965a52bd0f95ead24832ff63') ON CONFLICT DO NOTHING;
