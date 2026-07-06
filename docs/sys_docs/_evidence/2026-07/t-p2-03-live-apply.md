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

---

# T-P2-03 live-apply forensic capture — BEFORE (fresh, at-apply window)
_captured: 2026-07-06T~12:55Z (deploy window; merged main bebb307/562c3ec, images rebuilt)_

## drain-check — non-idle sessions on nt_trading (after stopping 6 runners + relay)
(0 rows — clean; the 03:56 idle-in-transaction session cleared when writers stopped)

## live_trades money-column types + companions (before, fresh)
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
(missing companions to be ADDED by 003: stake_amount_num, current_price_num, upnl_usdt_num)

## row count + _num gaps (before, fresh)
rows=239 entry_gap=135 pnl_gap=102 fee_gap=8
stake_amount_num=false current_price_num=false upnl_usdt_num=false
alembic_version=002_drop_dead_tables

---

# T-P2-03 live-apply forensic capture — AFTER
_applied: 2026-07-06 ~12:56Z migration · fleet fully up ~13:07Z · verified ~13:20Z_

## migration
- `alembic upgrade head` via one-off from rebuilt `nt-v3-manager:latest` (baked head `003_live_trades_numeric`).
- 002_drop_dead_tables → 003_live_trades_numeric. lock_timeout='3s'; drain-check was 0 non-idle sessions.

## schema companions (all 8 present)
current_price_num, entry_price_num, exit_price_num, fee_usdt_num, pnl_usdt_num, qty_num, stake_amount_num, upnl_usdt_num

## post-apply state
alembic=003_live_trades_numeric  rows=240  entry_gap=0  pnl_gap=0  **invariant_violations=0**
(invariant = no row where a float money col is written but its _num companion is NULL — 0 across pnl/exit/fee/entry/qty)
kill-switch/daily_kill halt SUM (today) = COALESCE(SUM(COALESCE(pnl_usdt_num, pnl_usdt::numeric))) = 2.95796985 (exact NUMERIC)

## deploy topology
- merged main: NT-V3 `562c3ec` (g0-canary + #117 T-P2-03 + doc) · NS `bebb307` (phase-15 recon+telegram + #75 bridge dual-write).
- images rebuilt from merged main: nt-v3-manager:latest (06850e78ed38), nt-v3-telegram-relay:latest (8d6b002bdae1); rollback tags `:pre-t-p2-03-rollback`.
- runners bind-mount merged /app/sdk + /app/strategies; restarted sequential rate-aware (scripts/fleet-restart.sh --gap 30 --rate-aware).

## live write-path verification
- OPEN (writer): new row 241 LA (entry 13:15, post-deploy) — entry_price_num/qty_num/stake_amount_num all populated by the runner.
- MARK-PRICE (writer): row 241 current_price_num/upnl_usdt_num fresh at 13:18 (same _num=%s dual-write mechanism as close path).
- CLOSE (writer): rows 240 WLD / 233 ZRO / 229 MOVR — float pnl (e.g. 0.048999999999999266) → pnl_usdt_num 0.04900000 exact; exit_price→exit_price_num exact. The 9 post-deploy 13:04 closes were recon/orphan closes (float AND _num NULL — no venue fill — correct, not a dual-write gap).
- READER: manager NUMERIC-primary reader + dashboard render (GET .../trades?status=closed, profit, equity, daily/weekly/monthly, execution_quality) all 200 OK, no Decimal/500/errors.
- HEALTH: 6 runners + manager + relay healthy; 0 numeric/column/psycopg errors fleet-wide. (s3 slow-boot false-FAILED in fleet-restart summary but restarts=0, healthy.)

## confirmatory (non-blocking)
An organic real strategy exit (non-NULL PnL) after 13:07 will close the loop on the live close-writer path end-to-end; the mark-price path already exercises the identical _num=%s dual-write, and the fleet-wide invariant is 0-violation.

## rollback (code+schema-atomic, symmetric)
`alembic downgrade 002_drop_dead_tables` (drops the 3 new companions) ONLY together with reverting to the pre-t-p2-03 images (`docker tag nt-v3-manager:pre-t-p2-03-rollback nt-v3-manager:latest` + relay) and pre-merge checkouts — else the 003-aware manager boot-gate crash-loops.
