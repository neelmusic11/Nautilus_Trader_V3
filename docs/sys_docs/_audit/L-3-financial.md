# L-3 · Data Integrity & Financial Correctness — Adversarial Audit

**Reviewer:** L-3 (Financial Correctness lens)
**Repo:** /home/neelesh/NT-V3 · branch `main`
**Scope:** `nui/manager/{db.py,pg_endpoints.py,manager.py,pg_trades.py,pnl_decomposition.py,regime_timeline.py}`, `nui/manager/static/v3/{data,components}/*.{js,jsx}`, `postgres/init/{13,19,27}*.sql`, plus the SDK side of `equity_snapshots` writes (`nui/sdk/client.py`).
**Date:** 2026-05-09
**Verdict:** the operator should NOT trade-size off the V3 dashboard's headline numbers without sanity-checking the venue. Several headline metrics are hard-coded to 0, the equity-curve x-axis is mislabelled by ~30×, the realized-PnL endpoint disagrees with itself between two code paths (gross vs net of fees), the slippage decomposition has the wrong sign in one component, and the regime classifier's SMA200 / ATR-rank can be quietly off-by-150-days / off-by-1/N respectively.

---

## 1 · Executive summary

Top financial risks, ranked by operational impact:

1. **Two parallel realized-PnL paths disagree (gross vs net of fees).** `_compute_realized_pnl_from_fills()` in `nui/manager/db.py:399-441` does FIFO matching but **never reads `exchange_fee` / `fee_usdt`**, so the answer is GROSS. The fall-back path in `nui/manager/pg_endpoints.py:451-475` and `:489-518` subtracts `COALESCE(fee_usdt, 0)`. Whether the operator sees gross or net depends on whether the `fills` table has populated rows for that strategy. For a strategy with 1000 fills × $5 fee, that is a $5,000 phantom out-performance against a strategy whose fills table is empty.
2. **Headline AggKpi tile shows 0 forever.** `NTStore.summary.aggPnlToday` and `aggPnl7d` are written to **0** in `_applyPortfolio` (`nt_data.js:1521-1526`) and **never updated**. The `AggKpi` tiles at `v3_app.jsx:536-537` render `agg.aggPnlToday`/`agg.aggPnl7d` as the big USD value. The sub-line ("realised … unreal …") is computed locally from `s.pnlRealisedToday`/`s.pnlUnrealised`, so the operator sees a `+$0.00 PnL today` headline above a `+$427 realised · -$112 unreal` sub-line. If the operator believes the headline, every trade-sizing decision based on "PnL today" is anchored on a constant zero.
3. **Equity-curve x-axis is mislabelled by ~30×.** `/api/v1/strategies/{sid}/equity?limit=120` returns 120 raw equity_snapshots rows that are written **every ~3 minutes** (~6 hours of data, see `sdk/client.py:639-644` + `manager.py:345-384` polling). `v3_app.jsx:1029-1034` then assumes those 120 points are 120 daily samples and labels the start-date as `today − 119 days`. A 6-hour curve is rendered across a 4-month axis. Period-return % computes correctly (it is end/first ratio), but the drawdown overlay, time-on-trade reasoning, and the "1M / 3M / YTD / All" range buttons are all interpreting the data wrongly.
4. **Sharpe / Calmar / MDD-true are never populated.** `nt_data.js:1939-1949` fetches `/api/v1/strategies/{sid}/stats` and tries to read `p.sharpe / p.max_drawdown / p.calmar`. `manager.py:1611-1614` shows `/stats` returns only `{"exit_reasons": …}` — sharpe/calmar/mdd live in `/profit` (`manager.py:1565-1586`), which is fetched by a different `perStratJobs` entry that does NOT copy them. Net result: every Sharpe / Calmar cell in the UI ("Strategy KPI strip", "Peer comparison · all strategies" `v3_ext.jsx:296`) reads **0.00** for ever, regardless of true performance. The "MDD" cell instead reads `eq.drawdown_pct` (current drawdown, not max) — a silent semantic mislabel.
5. **Regime SMA200 is silently SMA-N for N < 200; ATR rank skews toward 1.** `manager.py:3116`: `sma200 = sum(closes[:200]) / float(min(len(closes), 200))` — divides by available count, so on a young instrument or after a marketdata gap the "SMA-200" used to classify state A vs C is actually an SMA-50 or SMA-100. `manager.py:3214-3215`: `pos = sum(1 for v in sorted_window if v <= current_atr); atr_rank = pos / len(sorted_window)` — the comparison includes `current_atr` itself (it is in `atr_series` and `sorted_window`), so the rank can never be 0; for the median input the rank is 0.5 + 1/N, which can flip vs `vol_threshold = 0.6` at the boundary. Both feed `state ∈ {A,B,C,D}` and the `long_mult / short_mult` displayed to the operator and (via regime_log) consumed by strategies.
6. **Slippage decomposition returns slippage with the wrong sign.** `pnl_decomposition.py:101-102` defines `entry_slippage = SUM((fill - signal) * qty)` and `exit_slippage = SUM((signal - fill) * qty)` with `slippage_cost = entry_slip + exit_slip`. For a buy entry filled above signal, this is positive; for a sell exit filled below signal, this is positive. The dataclass docstring (`pnl_decomposition.py:21`) explicitly says `slippage_cost: float # negative = paid slippage`. The code therefore violates its own contract and `total_pnl = gross_pnl - total_fees + slippage_cost` *adds* the slippage cost to PnL when the trader was disadvantaged (numerical example below).

The dashboard is fine for **directional state** (red vs green colour, position open/closed, kill-switch state) — but the **dollar figures next to those colours** are not all reconciled with venue truth, and several headline aggregates are statically zero.

---

## 2 · Critical findings

Numerical errors that could affect a sizing or risk decision.

### CF-1 · `_compute_realized_pnl_from_fills` ignores fees → gross/net split between two PnL paths

**Files:** `nui/manager/db.py:399-441`, `nui/manager/pg_endpoints.py:428-479` (and `:482-519` for "today")
**The wrong calculation:**
```
# db.py:411-441 — note: NO read of exchange_fee or fee_usdt
for row in fill_rows:
    price = float(row["fill_price"] or 0.0)
    qty_remaining = float(row["fill_qty"] or 0.0)
    ...
    realized_pnl += (price - entry_price) * matched_qty   # long
    realized_pnl += (entry_price - price) * matched_qty   # short
return realized_pnl
```
But the SQL fall-back in `pg_endpoints.py:451-475` does `... ) - COALESCE(fee_usdt, 0)`, and `pg_endpoints.py:447-449` ONLY hits the fall-back when the fills-FIFO returns ≈ 0 (`abs(fills_pnl) > 1e-12`).

**What should be there:** the FIFO loop must subtract per-fill `exchange_fee`. Add `fee = float(row.get("exchange_fee") or 0.0); realized_pnl -= fee` inside the per-fill loop. Or compute fee independently in a second SUM and subtract once.

**Worked example.** Strategy A has 100 fills × $5 fee = $500 of fees, gross realized PnL of +$3,000. `fills_pnl = $3,000 (≠ 0 → return early)`. Operator reads /api/v1/strategies/A/30d_pnl → **$3,000**. Strategy B has the same trade pattern but the `fills` table is empty for B (e.g. running off log-truth migration without persisted fills): `fills_pnl ≈ 0 → fall-back path → SUM(... - fee_usdt) = $2,500`. Operator reads /api/v1/strategies/B → **$2,500**. The two strategies actually performed identically; the dashboard reports $500 of phantom alpha for A. **Operational impact:** PM allocates more capital to A on the assumption A out-performed B by $500/30d — the allocation decision is built on noise.

### CF-2 · Headline `aggPnlToday` and `aggPnl7d` are statically zero

**Files:** `nui/manager/static/v3/data/nt_data.js:1521-1526`, `v3_app.jsx:536-537`
**The wrong calculation:**
```javascript
// nt_data.js:1521
window.NTStore.summary = {
  aggEquity:    aggEq,
  aggPnlToday:  0,   // <-- never updated anywhere else in the file
  aggPnl7d:     0,
  aggOpenPos:   positions.length,
};

// v3_app.jsx:536
<div className="kpi"><div className="k-l">PnL today</div>
  <div className="k-v tnum" style={{color:agg.aggPnlToday>=0?...}}>
    {$fmt.signedUsd(agg.aggPnlToday)}      // always $0.00
  </div>
  <div className="k-s">realised {$fmt.signedUsd(real)} · unreal {$fmt.signedUsd(unreal)}</div>
</div>
```
The sub-line `realised / unreal` is computed locally in `AggKpi` (`v3_app.jsx:449-450`) from `s.pnlRealisedToday + s.pnlUnrealised`, which DO get populated by `perStratJobs` (`nt_data.js:1929-1934`). So the small text is correct; the big number is not.

**What should be there:** `aggPnlToday = strategies.reduce((a,s)=>a + (s.pnlToday||0), 0)` and similarly for `aggPnl7d`. Or have AggKpi compute it the same way it computes `unreal`/`real`.

**Worked example.** Four strategies each with `+$200 / +$50 / -$30 / +$10` PnL today. The big tile reads `+$0.00`, coloured green (≥0). The small line reads `realised +$230 · unreal +$0`. Operator scans the 6 KPI tiles and sees PnL today = $0 → "no movement, no need to act". Reality is +$230 of realised which may have triggered exit reasons that warrant inspection. **Operational impact:** missed signals because the headline anchors operator attention on a hardcoded zero.

### CF-3 · Equity-curve cadence label is wrong by ~30×

**Files:** `nui/manager/manager.py:1662-1670` (server side), `nui/manager/static/v3/data/nt_data.js:1979-2000` (client fetch), `v3_app.jsx:1016-1034` (cadence inference)
**The wrong calculation:**
- Strategies call `report_equity()` from `nui/sdk/client.py:639-644` which is invoked from `poll()` on the strategy heartbeat cycle (default 3 min — see `sdk/client.py:609-612`).
- Manager's `/api/v1/strategies/{sid}/equity?limit=120` (`manager.py:1662-1670`) returns the last 120 rows ASC. With 3-min cadence, that is 6 hours of data.
- Client at `v3_app.jsx:1028-1034` does:
```javascript
const cadence = range==="1D" ? "hourly" : "daily";
const startDate = useMemo(()=>{
  const d = new Date();
  if (cadence==="hourly") d.setHours(d.getHours() - sliced.length + 1);
  else d.setDate(d.getDate() - sliced.length + 1);
  return d;
}, [sliced.length, cadence]);
```
For `range="1M"`, `sliced.length = 120`, `cadence = "daily"`, → `startDate = today − 119 days`. The chart x-axis spans 4 months while the data spans 6 hours.

**What should be there:** either (a) the server bucket-aggregates samples to one row per day before returning (with cadence query param `?cadence=daily|hourly|raw`), or (b) the client reads the actual `ts` column off each row (the manager already returns it — `manager.py:1666` selects `ts`) and bins client-side.

**Worked example.** Operator opens AT-V11 detail view 6 h after restart, selects "3M" range → `sliced.length = 120`, `cadence = "daily"`, `startDate = ~3 months ago`. Equity curve looks like a smooth $1k flat line from "2026-02-09" to "2026-05-09" — but the strategy was restarted today, the data is the LAST 6 HOURS, and the apparent "3-month no-drawdown record" is a 360-minute artefact. **Operational impact:** drawdown overlay gives false confidence on apparent stability; "since last drawdown >5%" reasoning is anchored on a 30× wrong x-axis.

### CF-4 · Sharpe / Calmar wired to `/stats` endpoint that does not return them; "MDD" displays current drawdown

**Files:** `nui/manager/static/v3/data/nt_data.js:1939-1949`, `nui/manager/manager.py:1611-1614` vs `:1565-1586`, `v3_app.jsx:1006`, `v3_ext.jsx:296`
**The wrong calculation:**
```javascript
// nt_data.js:1939-1949 — fetches /stats
apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/stats")
  .then(... function (p) {
    s.sharpe = _num(p.sharpe) || 0;
    s.mdd    = _num(p.max_drawdown) || _num(p.mdd) || s.mdd || 0;
    s.calmar = _num(p.calmar) || 0;
  })
```
But `manager.py:1611-1614`:
```python
@app.get("/api/v1/strategies/{sid}/stats")
def get_stats(sid: str, _=Depends(_check_strategy_exists)):
    """Exit reason breakdown. W2-004: PG-backed."""
    return {"exit_reasons": pg_trades.exit_reason_stats(sid)}
```
There is no `sharpe / max_drawdown / calmar` field. The real values are in `/profit` (`manager.py:1578` returns `"sharpe"`, `:1576` returns `"max_drawdown_abs"`), but the `/profit` consumer (`nt_data.js:1924-1937`) only reads `profit_today / profit_7d / profit_mtd / trade_count` — not Sharpe.

Meanwhile `s.mdd` is initially set in `_transformStrategies` (`nt_data.js:636`) to `_num(eq.drawdown_pct) || 0`, where `eq` is the latest `equity_snapshots` row. `equity_snapshots.drawdown_pct` is the **current** drawdown the strategy reports each `poll()`, NOT a max-over-history. So `s.mdd` is mislabelled.

**What should be there:** either (a) `/stats` should also return sharpe/calmar/max_drawdown_abs, or (b) the `/profit` consumer should copy them out:
```javascript
s.sharpe = _num(p.sharpe) || 0;
s.mdd    = _num(p.max_drawdown_abs) || 0;
s.calmar = (s.sharpe && s.mdd) ? s.sharpe / Math.abs(s.mdd) : 0;
```
And the v3_app.jsx label should be "Drawdown (current)" if it intends to read `equity_snapshots.drawdown_pct`.

**Worked example.** AT-V11 has a true historical max drawdown of -22%. Today it is at -3% from peak. The "Strategy KPI" tile (`v3_app.jsx:1006`) renders `Sharpe / MDD: 0.00 / -3.0%, calmar 0.00`. Operator concludes "MDD is only -3%, well under the -25% kill threshold, plenty of headroom" — and missing the 22% historical drawdown that's the kill-threshold-relevant number. **Operational impact:** misinformed risk-budget allocation decisions; the Peer-Comparison table at `v3_ext.jsx:296` shows every strategy with sharpe=0, calmar=0 → operator cannot rank strategies on risk-adjusted return.

### CF-5 · "SMA200" is `sum(closes[:200]) / min(len, 200)` — silently SMA-N for any N ≥ 50

**File:** `nui/manager/manager.py:3108-3117`
**The wrong calculation:**
```python
cur.execute(
    "SELECT close FROM candles WHERE symbol=%s AND venue=%s AND timeframe='1d' ORDER BY ts DESC LIMIT 200",
    (symbol, venue),
)
closes = [float(r[0]) for r in cur.fetchall() if r and r[0] is not None]
if len(closes) >= 50:
    sma200 = sum(closes[:200]) / float(min(len(closes), 200))
    break
```
With `len(closes) = 50`, this returns the SMA of 50 daily closes, but it is reported on the API as `btcSma200` (`manager.py:3224`) and consumed by `_transformRegime` (`nt_data.js:739`) to populate `NTStore.regime.btcSma200`. The cold-boot fallback at `manager.py:3162-3170` uses the same value to classify state A vs D.

**What should be there:** require `len(closes) >= 200` (or relabel it `btc_sma_n` plus an `sma_n_count` field).

**Worked example.** Marketdata had a 5-day refill gap so only 165 closes are available. SMA-165 = $48,200 (recent prices); a true SMA-200 would have been $46,800 (older prices). BTC trades at $47,500. SMA-165 = $48,200 → BTC < SMA → state D (bear). True SMA-200 = $46,800 → BTC > SMA → state A (bull). The regime card flips state, the `long_mult` cached in `regime_log` falls to 0 from 1.0, position-sizing scales down on the next strategy restart cycle. **Operational impact:** state mis-classification leads to wrong regime multiplier propagation to AT-V11 / S1 strategies that consume regime_log.

### CF-6 · ATR rank's `<=` comparison includes itself → rank biased high; `vol_threshold` hardcoded

**File:** `nui/manager/manager.py:3175-3215`
**The wrong calculation:**
```python
atr_rank = 0.0
vol_threshold = 0.6   # <-- hardcoded; UI displays it from `NTStore.regime.volThreshold`
...
sorted_window = sorted(atr_series)        # contains current_atr
pos = sum(1 for v in sorted_window if v <= current_atr)
atr_rank = pos / float(len(sorted_window))
```
For an `atr_series` of length 100 where `current_atr` is the median, `pos = 50` or `51` (depending on duplicates), `atr_rank = 0.5 to 0.51`. For the minimum value, `pos = 1` (itself) → `atr_rank = 0.01`, never 0. For the maximum, `atr_rank = 1.0`. Net effect: rank is inflated by ~ `1/N`.

The bigger issue is `vol_threshold = 0.6` is not stored, not configurable, and not necessarily what the strategy classifier uses — `regime_log.long_mult / short_mult` are written by the **strategy** at decision time, while the UI's `volThreshold = 0.6` is a Python literal in the manager. Two sources of truth.

**What should be there:**
- Use `pos = sum(1 for v in sorted_window if v < current_atr)` (strict less-than) to get a 0..(N-1)/N rank.
- Read `vol_threshold` from `metadata` or `nui_config` so it tracks the strategy classifier.

**Worked example.** Today's ATR sits at the 60th percentile of the trailing 100-day window. With `<=`: pos=60, rank=0.60, equals threshold → boundary case (state B vs A). With `<`: pos=59, rank=0.59, below threshold → state A. The state output is differentiable on a single-tick basis, and propagates into `long_mult` for AT-V11. **Operational impact:** boundary flapping between bull-stable / bull-vol on every poll cycle.

### CF-7 · pnl_decomposition slippage sign violates dataclass contract

**File:** `nui/manager/pnl_decomposition.py:99-122`, dataclass docstring `:14-26`
**The wrong calculation:**
```python
SUM((e.fill_price  - e.signal_price)  * e.fill_qty)    AS entry_slippage,
SUM((ex.signal_price - ex.fill_price) * ex.fill_qty)   AS exit_slippage,
SUM((ex.fill_price - e.fill_price)    * e.fill_qty)    AS gross_pnl,
...
slippage_cost = entry_slip + exit_slip
total_pnl     = gross_pnl - total_fees + slippage_cost
```
For a long-only entry filled ABOVE signal (slippage cost): `entry_slippage = (101-100)*qty > 0`. For a long-only exit filled BELOW signal (slippage cost): `exit_slippage = (105-104)*qty > 0`. So `slippage_cost > 0` when the trader was disadvantaged. But the dataclass docstring says:
```
slippage_cost:        float        # negative = paid slippage
```
And `total_pnl = gross_pnl - total_fees + slippage_cost` adds a positive slippage to PnL — inflating it.

Worse, the formula is **only correct for long entries (buy → sell)**. The query at lines 79-97 hard-codes `f.side = 'buy'` for entries and `f.side = 'sell'` for exits. For a SHORT trade (sell-then-buy), this CTE would not even pick up the trade as paired — the gross_pnl, slippage, and fee aggregates omit shorts entirely. Combined with the `ex.rn = e.rn` join, a strategy that runs alternating long+short on the same symbol gets its gross_pnl mixed.

**What should be there:**
- Determine paired entries/exits by either `direction` or by `position_id` joining the order_attempts table, not by `side='buy'/'sell'`.
- Define slippage cost as **entry_slip = (signal - fill) * qty for long buy; (fill - signal) * qty for short sell**; flipped for exits. Always negative when trader paid slippage. Then `total_pnl = gross + slippage_cost - fees`.

**Worked example (long).** Buy entry signal $100, fill $101 (paid +$1 slippage). Qty 10. Sell exit signal $105, fill $104 (paid +$1 slippage). gross = (104-101)*10 = $30. fees = 0. entry_slip = $10. exit_slip = $10. slippage_cost = $20. total_pnl = 30 - 0 + 20 = **$50**. But the operator's true execution drag is $20 (paid), so true PnL is $30 (signal-to-signal would be $50 hypothetical, but actual fills delivered $30). The endpoint reports $50, attributing $20 of phantom alpha. **Operational impact:** strategy review panel concludes the strategy generated $50 of PnL when it really generated $30; rebalancing decisions are skewed.

**Worked example (short, COMPLETELY MISSED).** Sell entry $100 fill $99, qty 10. Buy exit $95 fill $96. None of these get paired by the CTE because the CTE only fires for `side = 'buy'` entries. Short trades' gross_pnl, slippage, and fees never reach the response. **Operational impact:** S1.2 bidir strategy's short-trade decomposition is empty; operator cannot tell whether short-side losses are alpha or execution.

### CF-8 · `_transformPositions` passes `notional_usd` from server but server falls back to entry-price when LTP is null/stale → silent cost-basis aggregate

**Files:** `nui/manager/pg_trades.py:419-431`, `nui/manager/static/v3/data/nt_data.js:720`, `v3_app.jsx:466-477`
**The wrong calculation:**
```python
# pg_trades.py:423
ref_price = row.get("current_price") or row.get("entry_price") or 0.0
qty = row.get("amount") or 0.0
try:
    notional = abs(float(qty) * float(ref_price))
except ...
row["notional_usd"] = notional
```
If `current_price` is null, `notional_usd` falls to `entry_price * qty` — i.e. cost basis, NOT mark. The UI:
```javascript
// v3_app.jsx:468 — recomputes locally for AggKpi
const notional = Math.abs((Number(p.qty) || 0) * (Number(p.ltp) || Number(p.entry) || 0));
```
Same fallback. There is also no staleness flag on `notional_usd` — `staleSecs` exists per row (`nt_data.js:702`) but is NOT propagated to the aggregate. Yet the dot-mark only flags individual cells, not the sum.

**What should be there:** mark `notional_usd_stale = true` on rows where `current_price IS NULL` or `last_price_ts < NOW() - 5min`, and have AggKpi annotate the aggregate with "(N stale)" if any contributor is stale.

**Worked example.** Strategy holds AUDIO 100 @ entry $0.5, but the bridge has not received a quote in 30 min (`current_price IS NULL`). `ref_price = 0.5`. notional_usd = $50. AUDIO has actually dropped to $0.20 — true notional = $20. Operator looks at "In positions: $50 of $1000 allocated → 5%" and sizes the next trade thinking the slot is small. Reality: the position is $20 mark-to-market, the operator is over-confident on free margin. **Operational impact:** sizing errors on stale-quote symbols.

### CF-9 · `slice_pct` denominator never updates with realized PnL → drift between displayed slice% and actual portfolio share

**Files:** `nui/manager/pg_trades.py:430-431`, `nui/manager/static/v3/data/nt_data.js:721`
**The wrong calculation:**
```python
slice_eq = initial_equity_by_sid.get(sid) or 0.0
row["slice_pct"] = (notional / slice_eq * 100.0) if slice_eq > 0 else None
```
`initial_equity_by_sid` is the YAML-configured `initial_equity` field (constant). Six months of profitable trading has not increased the denominator. So `slice_pct` reports `notional / initial_equity`, not `notional / current_equity`.

Conversely, since `notional = qty × current_price`, the numerator floats with mark price. So a position opened at $100 of $1000 slice (10%) becomes $80 of $1000 slice (8%) when the asset drops 20% — even though the operator's true drawdown is the same.

**What should be there:** decide a single semantic and document it. Either (a) snapshot slice_pct at trade open and never change it (clear "this leg uses 10% of slice"), or (b) compute it live against `current_equity` (current strategy equity floats; consistent with "Capital blocked").

**Worked example.** Strategy with `initial_equity=$1000` is now at $1500 after 6 months. Opens new 10%-of-current position → notional = $150. UI shows slice_pct = $150/$1000 = 15%. Operator sees "15% of slice" and worries about over-concentration. Reality: 10% of current. Conversely, if the strategy is at $500 (drawdown), the 15% notional shows as 30% of slice, misrepresenting concentration as much higher.

### CF-10 · Fills feed mis-attributes V1 vs V1.2 strategies via lossy heuristic

**Files:** `nui/manager/static/v3/data/nt_data.js:1720-1741`
**The wrong calculation:**
```javascript
var hints = [
  {frag: "newstrategy4dca",  contains: "ns4dca"},
  {frag: "adaptivetrend",    contains: "at_v11"},
  {frag: "visiondonchianv1bidir", contains: "v12_bidir"},
  {frag: "visiondonchianv12bidir", contains: "v12_bidir"},
  {frag: "visiondonchianv1",  contains: "s1_vd"},
];
for (var i = 0; i < hints.length; i++) {
  if (classKey.indexOf(hints[i].frag) !== -1) {
    var match = (window.NTStore.strategies || []).find(function (s) {
      return s.id.indexOf(hints[i].contains) !== -1;
    });
    ...
```
The class id for V1.2 is `VisionDonchianV1_2_NT...` → lowercase `visiondonchianv1_2_nt...`. Neither `visiondonchianv1bidir` nor `visiondonchianv12bidir` matches (the underscore breaks both fragments). The fragment `visiondonchianv1` then matches → finds the FIRST strategy whose id contains `s1_vd` — which is the literal `s1_vd_binance_nt` (V1) because it precedes `s1_vd_v12_bidir_binance_nt` alphabetically. **Every V1.2 fill is attributed to V1 in the unified Fills feed.**

**What should be there:** add `{frag: "visiondonchianv1_2", contains: "v12_bidir"}` BEFORE the `visiondonchianv1` fragment. Better: drop heuristic resolution entirely and have `manager.py` serve the YAML strategy id alongside the class id in the fills payload.

**Operational impact:** when investigating a stop-loss hit on V1.2, the operator looks at "fills for V1" filter and sees 5 V1.2 fills mis-tagged. They open a wrong-strategy ticket. Slippage attribution per strategy is wrong; an alpha-vs-execution decomposition by strategy is wrong.

---

## 3 · Important findings

Rounding / aggregation issues that show up at the margin.

### IF-1 · Float vs NUMERIC mismatch — precision loss on PG → Python boundary

**Files:** `postgres/init/19_precision_and_position_fields.sql:10-14`, `nui/manager/pg_trades.py:299-311,394-426`, `nui/sdk/client.py:965`
The schema explicitly defines NUMERIC(20,8) for `entry_price_num / exit_price_num / qty_num / pnl_usdt_num / fee_usdt_num` precisely because the prior DOUBLE columns lost precision (the migration's stated rationale). But `pg_trades._pg_row_to_sqlite_shape` casts everything back to `float()` on read (lines 299-311). For routine sums and 2-dp display this is fine; for million-row aggregates over many days the float64 errors accumulate. Worked example: 100,000 fills × $5.123456 fee, aggregated. Float64 sum drifts ~ $0.001 from NUMERIC sum. Tolerable today; not future-proof.

`equity_snapshots` is DOUBLE PRECISION (`27_manager_tables.sql:43`), so even the SDK side `report_equity()` at `nui/sdk/client.py:965` (`equity = float(equity) + self._pre_session_realized_pnl`) is mixing float-source PnL with a fresh PG SUM (also float). The sum invariant `equity = initial + realized + unrealized` only holds to ~$0.001.

Recommendation: when the platform admits 6-decimal-place fees on illiquid altcoins (ETHFI futures, etc.), switch the manager API to return NUMERIC as decimal-string; do the operator-display rounding in JS only.

### IF-2 · `pre_session_realized_pnl` snapshot can race with in-session closes

**File:** `nui/sdk/client.py:489-508`
The query `SELECT COALESCE(SUM(pnl_usdt), 0) ... WHERE strategy_id = ? AND status IN ('closed','reconciled_closed')` is taken at register() time and never refreshed. If a close happens BETWEEN register() and the first heartbeat (race window ~milliseconds), and the strategy's NT cache also picks up that close (so `cache.realized_pnl` includes it), then `report_equity()` adds the same close twice: once via `pre_session_realized_pnl` and once via `cache.positions().realized_pnl`.

**Worked example.** Strategy registers at T=0. T=0.05 a stale order in OPEN_PEND state silently fills and closes (rare but possible during reconcile). pre_session was taken at T=0 before the close, so does NOT include it. Cache picks it up at T=0.06 → `cache.realized_pnl` includes it. So actually no double count in this direction. Reverse: close at T = -0.001 (just before register). pre_session has it (lt now). NT cache also has it (loads from PG at startup). Double-count: yes. Operator sees equity = initial + 2× this trade's PnL. Difficult to detect without venue cross-check.

Recommendation: scope `pre_session_realized_pnl` to a `WHERE exit_ts < <register_ts>` predicate, and continue to read NT cache for in-session.

### IF-3 · Daily PnL bucketing depends on PG server timezone

**File:** `nui/manager/pg_trades.py:728-751`
```sql
SELECT date_trunc('day', exit_ts)::date AS day, ...
```
`date_trunc('day', tstz)` truncates in the SESSION timezone. The cluster does NOT pin `timezone` in `00_cluster_config.sql`. If the operator ever runs `ALTER ROLE … SET TimeZone = 'America/Los_Angeles'`, the day boundaries shift for that role's queries and the dashboard's "PnL today" tile (which uses string-compares of UTC-suffixed ISO timestamps, `manager.py:1558-1563`) disagrees with the daily-PnL bar chart.

Recommendation: pin `SET TIMEZONE TO 'UTC'` for `nt_trading_ops` role in `00_cluster_config.sql`, OR explicitly cast `date_trunc('day', exit_ts AT TIME ZONE 'UTC')` everywhere.

### IF-4 · Realized-PnL for "today" ignores fee where pnl_usdt is null AND status != 'closed' but equally treats partial state

**File:** `nui/manager/pg_endpoints.py:489-518`
The CASE: if `pnl_usdt IS NOT NULL` then trust it; otherwise derive `(exit-entry)*qty * sign - fee_usdt`. But if a strategy writes `pnl_usdt` as the gross figure and `fee_usdt` separately, the `pnl_usdt IS NOT NULL` branch returns gross (no fee subtraction). Whether `pnl_usdt` was already-net depends on the writer. Search shows `pg_trade_writer.py:341+` writes `pnl_usdt` from caller-supplied value — caller may or may not have already subtracted fees.

Audit recommendation: write a single regression test that closes 10 trades and asserts `_fetch_realized_pnl_today()` matches `SUM(pnl_usdt) - SUM(fee_usdt)` to the cent. If the strategies use a mix (some net-write, some gross-write), the fall-back double-subtracts fees for the net-writers.

### IF-5 · `peak_equity` is set by the SDK only via `GREATEST(COALESCE(equity_peak, equity), equity)` — survives restart, but reset path is ad-hoc

**File:** `nui/sdk/client.py:988-993`
The runbook RB-05 (`nt_data.js:179-191`) says "If false trigger (case D drift): correct peak_seeded_at" — implying operators do manual UPDATEs to `equity_peak`. That code path is unguarded by audit logging in the schema I reviewed. A wrong manual UPDATE silently changes the displayed drawdown for that strategy:
```sql
-- v3_app.jsx:1078-1079 reads:
dd = (s.equity - s.peakEquity) / s.peakEquity * 100
```
If an operator UPDATEs `equity_peak` to `equity` (resetting), drawdown goes to 0 immediately, kill-switch logic re-arms. No audit row.

### IF-6 · `_transformAccount` sums `balance_total / balance_free` per strategy in poll-shape path

**File:** `nui/manager/static/v3/data/nt_data.js:817-836`
```javascript
Object.keys(strategies).forEach(function (sid) {
    var s = strategies[sid] || {};
    var st = _num(s.balance_total) || 0, sf = _num(s.balance_free) || 0;
    total += st; free += sf;
```
This sums each strategy's balance_total — but four strategies sharing one Binance account would each report THE SAME wallet snapshot, multiplying by 4. The "Account" tab top tile would read 4× the real wallet.
The `AggKpi` `walletTotal` aggregation in `v3_app.jsx:481-491` correctly **dedupes by `account_source` key**, so the V3 "Venue margin" KPI is unaffected. But the older "Account" page (legacy account-state shape, `data/nt_data.js:806`) still uses the un-deduped sum. Operator opening "Account → Balances" sees 4× the wallet. The ratio between Account-tab total and AggKpi `walletTotal` is the surface symptom.

Recommendation: dedupe by `(account_type, account_source)` in `_transformAccount` poll branch as well.

### IF-7 · `total_pnl` in `perf_by_symbol` / `perf_by_entry_tag` sums percentages, not USD

**File:** `nui/manager/pg_trades.py:565-583, 586-622, 605-668`
```python
pcts = [g.get("pnl_pct") for g in group]
out.append({
    "symbol":    sym,
    "count":     len(group),
    "total_pnl": _safe_sum(pcts),    # <-- summing pct values
    "avg_pnl":   _safe_avg(pcts),
    "wins":      sum(1 for g in group if _is_winner(g)),
})
```
`pnl_pct` is `(exit-entry)/entry * 100` per trade. Summing: 5 trades × 10% each → `total_pnl = 50`, formatted by the UI with `$fmt.usd` → renders as "$50". Operator reads $50 and thinks dollars; reality is 50% over 5 trades, which depending on stake-size could be $50 or $5000.

Recommendation: rename to `total_pnl_pct` server-side AND change the UI to format with `$fmt.pct`. Better: surface BOTH `total_pnl_usd` (sum of `pnl_abs`) and `total_pnl_pct` with separate columns.

---

## 4 · Minor findings

Cosmetic but quantitative.

### MF-1 · `pctSmart(0)` returns "0.0%" while `pctSmart(0.0001)` returns "<0.01%" — boundary OK but inconsistent dp width

`nui/manager/static/v3/data/helpers.js:61-68`. Cosmetic only.

### MF-2 · `usdSmart(0)` returns "$0" (no decimals) but `usdSmart(0.5)` returns "$0.5000" (4 dp)

`helpers.js:45-55`. Inconsistent visual width across 0 vs sub-cent. Operators eyeballing a column of values may mis-read.

### MF-3 · `closeQty = +(p.qty * v/100).toPrecision(6)` for partial-close confirmations rounds to 6 sig figs

`v3_app.jsx:1326-1334`. For a position of 0.00012345 BTC, 50% close → `0.0000617250` (6 sig figs). For 1234567.89 PEPE, 50% close → `617284` (6 sig figs, drops .89). Cosmetic on the confirmation modal, but the modal shows the exact qty the operator is about to send — could mismatch what gets executed when the qty is taken from `p.qty` instead of the rounded value.

### MF-4 · `_iso_string` falls back to `str(value)` if `isoformat()` raises

`manager.py:3234-3241`. For unexpected non-datetime values, returns `str(...)`. UI's `Date.parse` would NaN. Defensive but silent — should log.

### MF-5 · `qty` formatting: `dp = Math.max(maxDp, -exp + 3)` clamps to 12

`helpers.js:81-92`. For `qty = 1e-15`, dp = 12, displayed as "0.000000000000" (12 zeroes), trailing precision lost. Edge-case altcoins with extremely small position sizes — unlikely on Binance spot/futures.

### MF-6 · `aggUnreal` is computed but never written into `summary` (dead code)

`nt_data.js:1520`. `var aggUnreal = strategies.reduce(...)` — variable computed and discarded. The local `unreal` in AggKpi (v3_app.jsx:449) re-computes it. Functional dup; no bug.

### MF-7 · `regime.history` length capped at 12 cycles

`manager.py:3146-3149`. Operator sees only the last 12 regime transitions. If poll cycle is 1h, that is 12h of history — short for "did the regime transition during overnight session?". Cosmetic until 24h+ history is requested.

### MF-8 · `funding_drag` always 0; UI label "N/A — pending Phase 9"

`pnl_decomposition.py:131`, `manager.py:2142`. **Documented**. Means PnL decomposition under-reports drag for futures strategies (AT-V11 in particular pays/receives funding). Operator should not back out alpha as `total_pnl − fees − slippage_cost` for futures until Phase 9 lands.

---

## 5 · Cleared concerns

Things I worried about but verified clean.

### CC-1 · Per-strategy equity summed in Allocated equity DOES NOT double-count venue

`v3_app.jsx:459` reads `s.equity || s.initEquity` per strategy. Each strategy's `_current_equity()` (`AdaptiveTrendV11_NT.py:2486-2520`) is computed as `cfg.initial_equity + realized + unrealized` — i.e. each strategy's allocated slice plus its own performance. Summing across strategies gives total allocated capital with each strategy contributing its own slice once. The Account tab's venue total is computed from a separate `walletTotal` (deduped by `account_source` key, `v3_app.jsx:481-491`). No double-count between "Allocated equity" tile and "Venue margin" tile. INT-019 + CAPITAL-MODEL 2026-04-25/26 fixed this correctly.

### CC-2 · `pnlPct` for shorts in `_transformPositions` is correctly signed

`nt_data.js:690-692`. The formula `pnl / (entry * qty) * 100` works for either direction because the backend `unrealized_pnl` (PG `live_trades.upnl_usdt`) is already signed correctly (positive when LONG and price up, positive when SHORT and price down). Verified: SDK / strategy writes upnl_usdt with the right sign by inspection of `pg_trade_writer.py:341-377` (caller-supplied value).

### CC-3 · FIFO matching in `_compute_realized_pnl_from_fills` handles both long and short symmetrically

`db.py:411-441`. Sign branches are correct (long: `(price - entry_price)`; short: `(entry_price - price)`). Partial-fill tracking via `entry["qty"] -= matched_qty` works. Pyramiding fills correctly chained. The ONLY bug is fee omission (CF-1).

### CC-4 · Time-conversion thresholds (1e15 ns boundary, 1e12 ms boundary) are robust

`nt_data.js:942-947, 1743-1746, 1788-1791`. ns ≥ 1e15 catches anything since 1971; ms < 1e12 catches anything before 2001 and treats it as seconds. Year-2038 not relevant (timestamps in ms). Consistent with `_iso()` always emitting Z so `Date.parse` interprets UTC unambiguously. Good.

### CC-5 · `pctSmart(Infinity)` and `usdSmart(NaN)` return "—"

`helpers.js:46, 62`. Both `Number.isFinite(n)` guards. Division by zero in JS returns `Infinity` not error → caught. Verified clean for the slice_pct path when `initial_equity = 0`.

### CC-6 · `_INSERT_RE` / `_PLACEHOLDER_RE` translation in `db.py:64-69` does not corrupt LIKE patterns

`sql.replace('%', '%%')` then `?` → `%s`. PG psycopg2 then converts `%%` back to literal `%`. LIKE patterns survive. SQL injection resistance unchanged because params are passed via `params=` tuple. (Out of L-3 scope, mentioned for completeness.)

### CC-7 · `equity_peak` UPDATE uses `GREATEST(COALESCE(...))` post-PG-COMPAT fix

`sdk/client.py:988-993`. The PG migration (`PG-COMPAT 2026-04-26` comment) correctly switched from sqlite `MAX(a, b)` (row-wise) to `GREATEST` (PG element-wise). NUMERIC casts in place. No silent UPDATE failure as the prior bug. Drawdown peak survives restart (assuming peak is non-NULL in PG). Good.

### CC-8 · Direction backfill from `pos_dir` in `13_nui_consolidation.sql:29-33` correctly handles both signs

`pos_dir = 1 → 'long'`, `pos_dir = -1 → 'short'`. Matches the SQL fall-back in `_DERIVED_PNL_SQL:177-178` (`pos_dir < 0 → 'short'`). Backfill is idempotent. No silent flip of direction for old rows.

### CC-9 · Spot-account NS4 has no liquidation price, no funding — UI does not surface a phantom liq price

`nt_data.js:719`: `liq: _firstNum(t.liq_price, t.liquidation_price)` — if backend doesn't provide it, evaluates to `null`. UI renders `—`. Spot doesn't pay funding; NS4 doesn't subscribe to `funding_adjustments`; PnL formula for NS4 does not include funding. Correct.

---

## 6 · Recommended remediation priority

Ranked by `impact × ease-of-fix`:

| Rank | Finding | Ease | Impact | Notes |
|------|---------|------|--------|-------|
| 1 | CF-2 aggPnlToday/aggPnl7d hardcoded 0 | Trivial | High | One-line fix in `_applyPortfolio`. Prevents trade decisions on a constant zero. |
| 2 | CF-4 Sharpe/Calmar wired to wrong endpoint | Trivial | High | Re-route in `nt_data.js:1929-1949` — read sharpe/calmar from `/profit`. |
| 3 | CF-1 FIFO PnL ignores fees | Easy | High | Add `realized_pnl -= float(row.get("exchange_fee") or 0.0)` in db.py. |
| 4 | CF-3 Equity-curve x-axis off by 30× | Medium | High | Server-side cadence aggregation OR client-side time-bucket. |
| 5 | CF-7 pnl_decomp slippage sign + short-handling | Medium | High | Rewrite the CTE to pair entries by direction/position_id; flip signs. |
| 6 | CF-10 V1 vs V1.2 fragment | Trivial | Medium | Add 1 hint above existing fragments OR ship YAML strategy id in fills payload. |
| 7 | CF-6 ATR rank `<=` bias + hardcoded threshold | Trivial | Medium | Strict-less-than; read threshold from metadata. |
| 8 | CF-5 SMA200 with N < 200 silently | Easy | Medium | Tighten gate from 50 → 200. |
| 9 | CF-9 slice_pct denominator semantics | Medium | Medium | Document and pick one path (snapshot vs live). |
| 10 | CF-8 notional fallback to entry_price masks staleness | Easy | Medium | Annotate stale rows in aggregate. |
| 11 | IF-1..IF-7 | Various | Lower | Roll into next platform sprint. |

---

## Appendix · Files referenced (absolute paths)

- /home/neelesh/NT-V3/nui/manager/db.py
- /home/neelesh/NT-V3/nui/manager/pg_endpoints.py
- /home/neelesh/NT-V3/nui/manager/manager.py
- /home/neelesh/NT-V3/nui/manager/pg_trades.py
- /home/neelesh/NT-V3/nui/manager/pnl_decomposition.py
- /home/neelesh/NT-V3/nui/manager/regime_timeline.py
- /home/neelesh/NT-V3/nui/manager/upnl_stream.py
- /home/neelesh/NT-V3/nui/sdk/client.py
- /home/neelesh/NT-V3/nui/sdk/pg_trade_writer.py
- /home/neelesh/NT-V3/nui/manager/static/v3/data/nt_data.js
- /home/neelesh/NT-V3/nui/manager/static/v3/data/helpers.js
- /home/neelesh/NT-V3/nui/manager/static/v3/components/v3_app.jsx
- /home/neelesh/NT-V3/nui/manager/static/v3/components/v3_ext.jsx
- /home/neelesh/NT-V3/postgres/init/13_nui_consolidation.sql
- /home/neelesh/NT-V3/postgres/init/19_precision_and_position_fields.sql
- /home/neelesh/NT-V3/postgres/init/27_manager_tables.sql
- /home/neelesh/NT-V3/postgres/init/00_cluster_config.sql
- /home/neelesh/NT-V3/nui/db/init_db.sql

End of L-3 audit.
