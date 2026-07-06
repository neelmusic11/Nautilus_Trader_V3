# T-P2-03 live-apply forensic capture — BEFORE
_captured: 2026-07-06T03:56:10Z_

## drain-check — active (non-idle) sessions on nt_trading
   pid   |    usename     |        state        | wait_event_type |          query           
---------+----------------+---------------------+-----------------+--------------------------
 2087307 | nt_trading_ops | idle in transaction | Client          | SELECT * FROM strategies
(1 row)

## live_trades money-column types + companions (before)
current_price|double precision
entry_price|double precision
entry_price_num|numeric
exit_price|double precision
exit_price_num|numeric
fee_usdt|double precision
fee_usdt_num|numeric
pnl_usdt|double precision
pnl_usdt_num|numeric
qty|double precision
qty_num|numeric
stake_amount|double precision
upnl_usdt|double precision
## row count + _num gaps (before)
rows=225 entry_gap=128 pnl_gap=98 stake_col_exists=false(new)
