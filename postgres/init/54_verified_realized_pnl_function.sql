-- Canonical verified realized-PnL expression for live_trades.
--
-- This is intentionally a pure function: it writes no state and performs no
-- implicit FX conversion. Rows whose native PnL currency does not match the
-- requested report_currency return NULL so callers can count them as unknown.

CREATE OR REPLACE FUNCTION verified_realized_pnl(
    report_currency text,
    pnl_currency text,
    pnl_usdt_num numeric,
    pnl_usdt double precision,
    entry_price_num numeric,
    entry_price double precision,
    exit_price_num numeric,
    exit_price double precision,
    qty_num numeric,
    qty double precision,
    fee_usdt_num numeric,
    fee_usdt double precision,
    direction text,
    pos_dir integer
)
RETURNS numeric
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT CASE
      WHEN COALESCE(upper(pnl_currency), 'USDT') = upper(COALESCE(report_currency, 'USDT'))
       AND pnl_usdt_num IS NOT NULL
      THEN pnl_usdt_num
      WHEN COALESCE(upper(pnl_currency), 'USDT') = upper(COALESCE(report_currency, 'USDT'))
       AND pnl_usdt IS NOT NULL
      THEN pnl_usdt::numeric
      WHEN COALESCE(upper(pnl_currency), 'USDT') = upper(COALESCE(report_currency, 'USDT'))
       AND COALESCE(exit_price_num, exit_price::numeric) IS NOT NULL
       AND COALESCE(entry_price_num, entry_price::numeric) IS NOT NULL
       AND COALESCE(qty_num, qty::numeric) IS NOT NULL
       AND COALESCE(entry_price_num, entry_price::numeric) > 0
       AND COALESCE(exit_price_num, exit_price::numeric) > 0
       AND COALESCE(qty_num, qty::numeric) > 0
      THEN (
        (COALESCE(exit_price_num, exit_price::numeric) - COALESCE(entry_price_num, entry_price::numeric))
        * COALESCE(qty_num, qty::numeric)
        * CASE
            WHEN lower(COALESCE(direction, CASE WHEN pos_dir < 0 THEN 'short' ELSE 'long' END)) = 'short'
            THEN -1
            ELSE 1
          END
      ) - COALESCE(fee_usdt_num, fee_usdt::numeric, 0)
      ELSE NULL
    END;
$$;

INSERT INTO schema_migrations(filename, checksum) VALUES ('54_verified_realized_pnl_function.sql', '07eb51e372e846a44a71397338682dae') ON CONFLICT DO NOTHING;
