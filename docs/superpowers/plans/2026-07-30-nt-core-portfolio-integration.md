# NT Core Portfolio Integration Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make NT-V3 capital, PnL, restart healing, and reconciliation consume a durable projection of NautilusTrader core `Portfolio`, `Position`, and `AccountState` outputs instead of treating UI-side trade math as the primary accounting source.

**Architecture:** Keep NautilusTrader core as the in-process source for position lifecycle, PnL, exposure, margin, and account state. Persist core-derived snapshots/events into Postgres as a durable projection, then make NUI prefer that projection while retaining `live_trades` as a journal/fallback/audit view.

**Tech Stack:** NautilusTrader Python/Cython core, Nautilus_Strategies bridge actor, PostgreSQL migrations, FastAPI manager routers, React NUI V3, pytest.

**Execution status 2026-07-30:** Implemented in isolated worktrees with migration number `53_` because `52_drop_trade_notify_triggers.sql` already exists. Completed NT-V3 schema, SDK restart carryover, capital summary, account-state core reader, accounting drift report, PG-healer evidence, and open-order core-position evidence. Completed Nautilus_Strategies bridge projection hooks and reconciliation-lookback override. Full Nautilus_Strategies regression remains blocked by four pre-existing failures observed before bridge edits in `tests/test_shared_reconciliation_regressions.py`.

---

## Evidence Base

Official NautilusTrader behavior to preserve:

- Portfolio exposes aggregate PnL/exposure queries: `realized_pnl(s)`, `unrealized_pnl(s)`, `total_pnl(s)`, `net_exposure(s)`, and equity/mark-to-market valuation.
- Portfolio valuation uses mark price first when `use_mark_prices=true`, then side-appropriate quote, last trade, and bar close. Missing prices are flagged rather than silently valued.
- Position events carry `strategy_id`, `instrument_id`, `position_id`, `account_id`, `avg_px_open`, `avg_px_close`, `realized_pnl`, `unrealized_pnl`, and timestamps.
- `AccountState` events carry balance and margin snapshots; Portfolio subscribes internally and updates exposure/balance state.
- Live reconciliation at startup aligns cached state to venue truth and generates missing events; unclaimed venue activity becomes `StrategyId("EXTERNAL")`, while `external_order_claims` lets a strategy resume management of owned external state.
- NETTING ownership split across strategies is a known risk because venues report account-level net positions.

External documentation used:

- NautilusTrader live reconciliation: https://nautilustrader.io/docs/latest/concepts/live/
- NautilusTrader portfolio accounting: https://nautilustrader.io/docs/latest/concepts/portfolio/
- NautilusTrader cache behavior and purging: https://nautilustrader.io/docs/latest/concepts/cache/

Local code evidence:

- Core `Portfolio` registers message handlers and subscribes to order, position, account, quote/mark/bar events:
  `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/portfolio/portfolio.pyx:190`

```python
self._msgbus.register(endpoint="Portfolio.update_account", handler=self.update_account)
self._msgbus.register(endpoint="Portfolio.update_order", handler=self.update_order)
self._msgbus.register(endpoint="Portfolio.update_position", handler=self.update_position)
self._msgbus.subscribe(topic="events.order.*", handler=self.on_order_event, priority=10)
self._msgbus.subscribe(topic="events.position.*", handler=self.on_position_event, priority=10)
```

- Core aggregate PnL/exposure APIs already exist:
  `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/portfolio/portfolio.pyx:866`

```python
cpdef dict realized_pnls(self, Venue venue=None, AccountId account_id=None, Currency target_currency=None)
cpdef dict unrealized_pnls(self, Venue venue=None, AccountId account_id=None, Currency target_currency=None)
cpdef dict total_pnls(self, Venue venue=None, AccountId account_id=None, Currency target_currency=None)
cpdef dict net_exposures(self, Venue venue=None, AccountId account_id=None, Currency target_currency=None)
```

- Core updates net position and account state from `PositionEvent`:
  `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/portfolio/portfolio.pyx:588`

```python
all_positions_open = self._cache.positions_open(... account_id=None)
self._update_net_position(instrument_id=event.instrument_id, positions_open=all_positions_open)
...
if account.type == AccountType.MARGIN and account.calculate_account_state:
    account_state = self._accounts.generate_account_state(account, event.ts_event)
    self._update_account(account_state)
```

- Core `Position` supports adjustments, notional, and PnL:
  `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/model/position.pyx:635`

```python
def apply_adjustment(self, PositionAdjusted adjustment):
    # Commission adjustments in base currency; funding payments.
```

- Current SDK restart carryover is PG-derived because NT cache misses prior-session closed PnL:
  `/home/neelesh/NT-V3/nui/sdk/client.py:534`

```python
# NT cache loses closed positions on restart, so cache.realized_pnl alone
# returns 0 for trades that closed in earlier sessions. PG live_trades is
# the durable source.
```

- Current NUI capital summary is `live_trades` SQL-derived:
  `/home/neelesh/NT-V3/nui/manager/routers/reports.py:308`

```python
WITH trade_pnl AS (
  SELECT strategy_id,
         SUM(CASE WHEN status = 'open' THEN abs(qty * current_price) ELSE 0 END) AS capital_deployed,
         SUM(CASE WHEN status = 'open' THEN upnl_usdt ELSE 0 END) AS unrealized_pnl,
         SUM(CASE WHEN status <> 'open' THEN derived_pnl ELSE 0 END) AS realized_pnl
  FROM live_trades GROUP BY strategy_id
)
```

- Current orphan healer only compares PG open rows against NT cache position IDs:
  `/home/neelesh/NT-V3/nui/sdk/pg_healer.py:159`

```python
truth_ids = {str(p) for p in (nt_position_ids or []) if p}
...
if str(pid) not in truth_ids:
    to_close.append(int(r["id"]))
```

- Canonical bridge filters `EXTERNAL` echoes, writes funding adjustments, snapshots cache positions, and projects cache to PG:
  `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:1594`
  `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:2452`
  `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:3735`

- Runner already builds `external_order_claims` and reconciliation scopes from PG ownership:
  `/home/neelesh/Nautilus_Strategies/strategies/run.py:598`

```python
def _build_external_order_claims(cfg: dict, *, include_universe: bool = False) -> list[str]:
    # PG live_trades ownership hints + explicit strategy_instrument_claims.
```

## Adversarial Audit Findings

The original plan is directionally correct, but it had four material gaps that must be fixed before implementation:

1. **SDK restart carryover was too broad.** The proposed `SUM(CASE ...)` would derive PnL for every `reconciled_closed` row with entry/exit/qty. In this system `reconciled_closed` can include duplicate/cleanup rows from migration and reconciliation hygiene, not only true realized exits. Counting those rows inside the SDK is riskier than counting them in a display graph because SDK equity feeds restart drawdown, pause, and kill-switch behavior.

2. **SDK restart carryover was not migration-safe.** The SDK runs inside strategy containers during deployment. A direct query against `pnl_usdt_num`, `entry_price_num`, `exit_price_num`, `qty_num`, and `fee_usdt_num` can fail when a strategy restarts before all migrations are present. The fix must introspect the actual `live_trades` schema before choosing SQL.

3. **Snapshot tables alone are not a durable closed-PnL ledger.** `nt_core_portfolio_snapshots` are current aggregate observations. They are useful for dashboard truth, but they are not enough to audit or rebuild closed trade cycles after restarts. A separate append-only core closed-position ledger is required so closed PnL can eventually move away from `live_trades` without double counting.

4. **`reconciliation_lookback_mins` default conflicts with official recovery guidance.** NautilusTrader documentation says to leave `reconciliation_lookback_mins` unset for maximum venue history and persist execution events to the cache database for robust recovery. The runner currently defaults it to `120`, while some strategy configs use `0`. The plan must explicitly test and document whether this is intentionally overridden for rate limits or should be changed to `None`.

Confirmed restart solution:

- Keep NT core `Portfolio` as the live runtime authority for open positions, unrealized PnL, exposure, equity, and account state.
- Keep `live_trades` as the immediate pre-session realized-PnL carryover source until the new core closed-position ledger is populated and audited across multiple restarts.
- Replace inline SDK SQL with a shared schema-aware carryover helper that:
  - probes `information_schema.columns` for available columns.
  - prefers explicit `pnl_usdt_num`, then explicit `pnl_usdt`.
  - derives fallback PnL only for normal `status='closed'` rows with complete close evidence.
  - counts `status='reconciled_closed'` only when explicit PnL is present; it must not derive PnL from reconciliation cleanup rows in the first rollout.
  - excludes `closed_orphan`.
  - returns source/count/skipped metadata for logs and NUI diagnostics.
- After the core closed-position ledger has parity with `live_trades` for several restart cycles, switch SDK carryover primary source from `live_trades` to `nt_core_closed_position_ledger` with `live_trades` as fallback.

## Integration Model

The reconciliation/healing pipeline should become:

1. NT core reconciles venue state on startup.
2. `external_order_claims` assigns recovered venue orders/positions to the correct strategy where ownership is known.
3. NT core emits/applies order, fill, position, and account events.
4. Core `Portfolio` consumes those events and updates PnL, exposure, equity, margin, and account state.
5. `NUIBridgeActor` persists a durable portfolio/account/position projection to Postgres.
6. Existing PG healer verifies that `live_trades` journal rows match core cache position IDs and closes stale rows.
7. NUI reads core-derived projection first; `live_trades` remains the trade journal, fallback source, and drift audit input.

Important boundary:

- Do not let account-level wallet/margin snapshots be summed per strategy on a shared Binance account.
- Strategy allocation remains config-driven (`strategies.initial_equity`).
- Strategy PnL/exposure comes from core-owned positions.
- Venue account balance/margin/equity comes from `AccountState` or signed venue account summary and must be deduped by `(venue, account_id, account_type, currency)`.

## File Structure

Modify in NT-V3:

- `postgres/init/53_nt_core_portfolio_projection.sql`
  - New durable core projection tables.
- `postgres/rollback/53_nt_core_portfolio_projection.rollback.sql`
  - Rollback for the migration.
- `nui/manager/routers/reports.py`
  - Capital summary prefers core projection.
- `nui/manager/routers/diagnostics.py`
  - Account-state endpoint prefers core account snapshots.
- `nui/manager/pg_trades.py`
  - Add drift/audit helpers only; keep trade journal behavior.
- `nui/sdk/client.py`
  - Replace restart carryover SQL with shared derived-PnL helper or read from core projection when available.
- `nui/sdk/pnl_carryover.py`
  - New schema-aware, conservative pre-session realized-PnL helper.
- `tests/test_nt_core_portfolio_projection_schema.py`
- `tests/test_capital_summary_core_projection.py`
- `tests/test_account_state_core_projection.py`
- `tests/test_sdk_pre_session_pnl_source.py`
- `tests/test_sdk_pnl_carryover.py`

Modify in Nautilus_Strategies:

- `strategies/shared/nui_bridge_actor.py`
  - Publish portfolio/account/position projection rows from core.
- `strategies/run.py`
  - Ensure `snapshot_positions` / `snapshot_positions_interval_secs` and reconciliation config are enabled or explicitly documented.
- `tests/test_nui_bridge_portfolio_projection.py`
- `tests/test_run_portfolio_reconciliation_config.py`

Docs:

- `docs/PORTFOLIO_ACCOUNTING_INTEGRATION.md`
- Strategy docs where applicable after implementation.

## Chunk 1: Schema Projection

### Task 1: Add Core Portfolio Projection Tables

**Files:**
- Create: `postgres/init/53_nt_core_portfolio_projection.sql`
- Create: `postgres/rollback/53_nt_core_portfolio_projection.rollback.sql`
- Test: `tests/test_nt_core_portfolio_projection_schema.py`

- [ ] **Step 1: Write schema test**

```python
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_projection_migration_contains_core_tables():
    sql = (ROOT / "postgres/init/53_nt_core_portfolio_projection.sql").read_text()
    assert "CREATE TABLE IF NOT EXISTS nt_core_position_snapshots" in sql
    assert "CREATE TABLE IF NOT EXISTS nt_core_portfolio_snapshots" in sql
    assert "CREATE TABLE IF NOT EXISTS nt_core_account_snapshots" in sql
    assert "CREATE TABLE IF NOT EXISTS nt_core_closed_position_ledger" in sql
    assert "UNIQUE" in sql
    assert "strategy_id" in sql
    assert "account_id" in sql
    assert "instrument_id" in sql
    assert "currency" in sql
```

- [ ] **Step 2: Run test and verify it fails**

Run: `pytest tests/test_nt_core_portfolio_projection_schema.py -q`

Expected: FAIL because migration does not exist.

- [ ] **Step 3: Add migration**

```sql
CREATE TABLE IF NOT EXISTS nt_core_position_snapshots (
    id                  BIGSERIAL PRIMARY KEY,
    strategy_id          TEXT NOT NULL,
    account_id           TEXT,
    venue                TEXT NOT NULL DEFAULT 'BINANCE',
    instrument_id        TEXT NOT NULL,
    nt_position_id       TEXT NOT NULL,
    side                 TEXT NOT NULL,
    signed_qty           NUMERIC(30,12),
    quantity             NUMERIC(30,12),
    avg_px_open          NUMERIC(30,12),
    avg_px_close         NUMERIC(30,12),
    realized_pnl         NUMERIC(30,12),
    unrealized_pnl       NUMERIC(30,12),
    total_pnl            NUMERIC(30,12),
    notional_value       NUMERIC(30,12),
    pnl_currency         TEXT NOT NULL DEFAULT 'USDT',
    price_source         TEXT,
    is_open              BOOLEAN NOT NULL DEFAULT TRUE,
    is_stale             BOOLEAN NOT NULL DEFAULT FALSE,
    ts_event             BIGINT,
    ts_init              BIGINT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (strategy_id, nt_position_id, created_at)
);

CREATE INDEX IF NOT EXISTS idx_nt_core_position_latest
    ON nt_core_position_snapshots (strategy_id, nt_position_id, created_at DESC);

CREATE TABLE IF NOT EXISTS nt_core_closed_position_ledger (
    id                  BIGSERIAL PRIMARY KEY,
    strategy_id          TEXT NOT NULL,
    account_id           TEXT,
    venue                TEXT NOT NULL DEFAULT 'BINANCE',
    instrument_id        TEXT NOT NULL,
    nt_position_id       TEXT NOT NULL,
    opening_order_id     TEXT,
    closing_order_id     TEXT,
    side                 TEXT,
    peak_qty             NUMERIC(30,12),
    quantity             NUMERIC(30,12),
    avg_px_open          NUMERIC(30,12),
    avg_px_close         NUMERIC(30,12),
    realized_pnl         NUMERIC(30,12) NOT NULL,
    realized_return      NUMERIC(30,12),
    pnl_currency         TEXT NOT NULL DEFAULT 'USDT',
    commission_json      JSONB,
    adjustments_json     JSONB,
    ts_opened            BIGINT,
    ts_closed            BIGINT,
    ts_event             BIGINT NOT NULL,
    event_id             TEXT,
    source               TEXT NOT NULL DEFAULT 'nt_core_position_closed',
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (strategy_id, nt_position_id, ts_event, source)
);

CREATE INDEX IF NOT EXISTS idx_nt_core_closed_position_strategy_latest
    ON nt_core_closed_position_ledger (strategy_id, created_at DESC);

CREATE TABLE IF NOT EXISTS nt_core_portfolio_snapshots (
    id                  BIGSERIAL PRIMARY KEY,
    strategy_id          TEXT NOT NULL,
    account_id           TEXT,
    venue                TEXT NOT NULL DEFAULT 'BINANCE',
    currency             TEXT NOT NULL DEFAULT 'USDT',
    realized_pnl         NUMERIC(30,12) NOT NULL DEFAULT 0,
    unrealized_pnl       NUMERIC(30,12) NOT NULL DEFAULT 0,
    total_pnl            NUMERIC(30,12) NOT NULL DEFAULT 0,
    net_exposure         NUMERIC(30,12) NOT NULL DEFAULT 0,
    mark_value           NUMERIC(30,12),
    equity               NUMERIC(30,12),
    missing_price_count  INTEGER NOT NULL DEFAULT 0,
    stale                BOOLEAN NOT NULL DEFAULT FALSE,
    source               TEXT NOT NULL DEFAULT 'nt_core_portfolio',
    ts_calculated        BIGINT NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_nt_core_portfolio_latest
    ON nt_core_portfolio_snapshots (strategy_id, created_at DESC);

CREATE TABLE IF NOT EXISTS nt_core_account_snapshots (
    id                  BIGSERIAL PRIMARY KEY,
    strategy_id          TEXT NOT NULL,
    account_id           TEXT NOT NULL,
    venue                TEXT NOT NULL DEFAULT 'BINANCE',
    account_type         TEXT,
    currency             TEXT NOT NULL DEFAULT 'USDT',
    balance_total        NUMERIC(30,12),
    balance_free         NUMERIC(30,12),
    balance_locked       NUMERIC(30,12),
    margin_init          NUMERIC(30,12),
    margin_maint         NUMERIC(30,12),
    equity               NUMERIC(30,12),
    source               TEXT NOT NULL DEFAULT 'nt_core_account_state',
    ts_event             BIGINT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_nt_core_account_latest
    ON nt_core_account_snapshots (venue, account_id, currency, created_at DESC);

GRANT SELECT, INSERT, UPDATE ON nt_core_position_snapshots TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON nt_core_closed_position_ledger TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON nt_core_portfolio_snapshots TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON nt_core_account_snapshots TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;
```

- [ ] **Step 4: Add rollback**

```sql
DROP TABLE IF EXISTS nt_core_account_snapshots CASCADE;
DROP TABLE IF EXISTS nt_core_portfolio_snapshots CASCADE;
DROP TABLE IF EXISTS nt_core_closed_position_ledger CASCADE;
DROP TABLE IF EXISTS nt_core_position_snapshots CASCADE;
```

- [ ] **Step 5: Run schema tests**

Run: `pytest tests/test_nt_core_portfolio_projection_schema.py -q`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add postgres/init/53_nt_core_portfolio_projection.sql postgres/rollback/53_nt_core_portfolio_projection.rollback.sql tests/test_nt_core_portfolio_projection_schema.py
git commit -m "feat: add NT core portfolio projection schema"
```

## Chunk 2: Bridge Publisher

### Task 2: Persist Core Position Snapshots From `NUIBridgeActor`

**Files:**
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`
- Test: `/home/neelesh/Nautilus_Strategies/tests/test_nui_bridge_portfolio_projection.py`

- [ ] **Step 1: Write failing bridge test**

Assert that the bridge contains:

- `_snapshot_core_position_rows`
- `_insert_core_position_snapshot`
- calls to `position.unrealized_pnl(...)`, `position.total_pnl(...)`, and `position.notional_value(...)`
- no write for `strategy_id == EXTERNAL`

- [ ] **Step 2: Add row builder near `_snapshot_nt_positions`**

```python
def _snapshot_core_position_rows(self) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        positions = self.cache.positions_open()
    except Exception as exc:
        self.log.warning(f"[NUIBridge] core position snapshot failed: {exc}")
        return rows

    for pos in positions:
        if getattr(getattr(pos, "strategy_id", None), "is_external", lambda: False)():
            continue
        try:
            price = self._position_reference_price(pos)
            unrealized = pos.unrealized_pnl(price) if price is not None else None
            total = pos.total_pnl(price) if price is not None else None
            notional = pos.notional_value(price) if price is not None else None
            rows.append({
                "strategy_id": str(getattr(pos, "strategy_id", self._strategy_id)),
                "account_id": str(getattr(pos, "account_id", "") or ""),
                "venue": str(getattr(getattr(pos, "instrument_id", None), "venue", "") or "BINANCE"),
                "instrument_id": str(pos.instrument_id),
                "nt_position_id": str(pos.id),
                "side": str(pos.side),
                "signed_qty": str(pos.signed_decimal_qty()),
                "quantity": _decimal_str(pos.quantity),
                "avg_px_open": _decimal_str(pos.avg_px_open),
                "avg_px_close": _decimal_str(getattr(pos, "avg_px_close", None)),
                "realized_pnl": _money_value(getattr(pos, "realized_pnl", None)),
                "unrealized_pnl": _money_value(unrealized),
                "total_pnl": _money_value(total),
                "notional_value": _money_value(notional),
                "pnl_currency": _money_currency(total or unrealized or getattr(pos, "realized_pnl", None), "USDT"),
                "is_open": bool(pos.is_open()),
                "ts_event": int(getattr(pos, "ts_last", 0) or 0),
                "ts_init": int(getattr(pos, "ts_init", 0) or 0),
            })
        except Exception as exc:
            self.log.debug(f"[NUIBridge] core position row skipped for {pos}: {exc}")
    return rows
```

- [ ] **Step 3: Add insert helper**

```python
def _insert_core_position_snapshot(self, row: dict[str, Any]) -> None:
    if not self._pg_available:
        return
    with self._pg_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO nt_core_position_snapshots (
                strategy_id, account_id, venue, instrument_id, nt_position_id,
                side, signed_qty, quantity, avg_px_open, avg_px_close,
                realized_pnl, unrealized_pnl, total_pnl, notional_value,
                pnl_currency, is_open, ts_event, ts_init
            ) VALUES (
                %(strategy_id)s, %(account_id)s, %(venue)s, %(instrument_id)s,
                %(nt_position_id)s, %(side)s, %(signed_qty)s, %(quantity)s,
                %(avg_px_open)s, %(avg_px_close)s, %(realized_pnl)s,
                %(unrealized_pnl)s, %(total_pnl)s, %(notional_value)s,
                %(pnl_currency)s, %(is_open)s, %(ts_event)s, %(ts_init)s
            )
            """,
            row,
        )
```

- [ ] **Step 4: Add append-only closed-position ledger writer**

Handle `PositionClosed` in `_on_position_event()` and insert exactly one row per core closed lifecycle into `nt_core_closed_position_ledger`.

Requirements:

- Use the core `Position` object/event fields for `strategy_id`, `instrument_id`, `position_id`, `account_id`, prices, quantity, realized PnL, and timestamps.
- Skip `StrategyId("EXTERNAL")`.
- Use `ON CONFLICT (strategy_id, nt_position_id, ts_event, source) DO NOTHING`.
- Include commission/funding adjustment references where available so ledger PnL can be reconciled to `funding_adjustments`.

```python
def _insert_core_closed_position_ledger(self, row: dict[str, Any]) -> None:
    if not self._pg_available:
        return
    with self._pg_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO nt_core_closed_position_ledger (
                strategy_id, account_id, venue, instrument_id, nt_position_id,
                opening_order_id, closing_order_id, side, peak_qty, quantity,
                avg_px_open, avg_px_close, realized_pnl, realized_return,
                pnl_currency, commission_json, adjustments_json, ts_opened,
                ts_closed, ts_event, event_id, source
            ) VALUES (
                %(strategy_id)s, %(account_id)s, %(venue)s, %(instrument_id)s,
                %(nt_position_id)s, %(opening_order_id)s, %(closing_order_id)s,
                %(side)s, %(peak_qty)s, %(quantity)s, %(avg_px_open)s,
                %(avg_px_close)s, %(realized_pnl)s, %(realized_return)s,
                %(pnl_currency)s, %(commission_json)s, %(adjustments_json)s,
                %(ts_opened)s, %(ts_closed)s, %(ts_event)s, %(event_id)s,
                'nt_core_position_closed'
            )
            ON CONFLICT (strategy_id, nt_position_id, ts_event, source) DO NOTHING
            """,
            row,
        )
```

- [ ] **Step 5: Call from `_project_cache_to_pg` after cache index succeeds**

Keep existing `live_trades` projection unchanged. Add snapshot writes after cache truth is established, so reconciliation and portfolio accounting use the same core observation.

- [ ] **Step 6: Run bridge tests**

Run from `/home/neelesh/Nautilus_Strategies`:

`pytest tests/test_nui_bridge_portfolio_projection.py -q`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add strategies/shared/nui_bridge_actor.py tests/test_nui_bridge_portfolio_projection.py
git commit -m "feat: publish NT core position accounting"
```

### Task 3: Persist Core Portfolio Aggregate Snapshots

**Files:**
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`
- Test: `/home/neelesh/Nautilus_Strategies/tests/test_nui_bridge_portfolio_projection.py`

- [ ] **Step 1: Write failing test for portfolio query calls**

Assert the bridge calls the actor/core portfolio methods:

```python
self.portfolio.realized_pnls(...)
self.portfolio.unrealized_pnls(...)
self.portfolio.total_pnls(...)
self.portfolio.net_exposures(...)
```

- [ ] **Step 2: Add aggregate publisher**

```python
def _publish_core_portfolio_snapshot(self) -> None:
    portfolio = getattr(self, "portfolio", None)
    if portfolio is None or not self._pg_available:
        return
    ts_now = self.clock.timestamp_ns()
    try:
        realized = portfolio.realized_pnls()
        unrealized = portfolio.unrealized_pnls()
        total = portfolio.total_pnls()
        exposures = portfolio.net_exposures()
    except Exception as exc:
        self.log.warning(f"[NUIBridge] core portfolio snapshot failed: {exc}")
        return

    currencies = set(realized or {}) | set(unrealized or {}) | set(total or {}) | set(exposures or {})
    for currency in currencies:
        row = {
            "strategy_id": self._strategy_id,
            "account_id": self._primary_account_id_text(),
            "venue": str(getattr(self.config, "venue", "binance")).upper(),
            "currency": str(currency),
            "realized_pnl": _money_value((realized or {}).get(currency)),
            "unrealized_pnl": _money_value((unrealized or {}).get(currency)),
            "total_pnl": _money_value((total or {}).get(currency)),
            "net_exposure": _money_value((exposures or {}).get(currency)),
            "ts_calculated": ts_now,
        }
        self._insert_core_portfolio_snapshot(row)
```

- [ ] **Step 3: Schedule publisher**

Use the existing portfolio stats timer cadence or add a dedicated low-frequency timer. Do not publish every market tick unless throttled; portfolio rows are dashboard/accounting projection, not a tick database.

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_nui_bridge_portfolio_projection.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add strategies/shared/nui_bridge_actor.py tests/test_nui_bridge_portfolio_projection.py
git commit -m "feat: publish NT core portfolio aggregates"
```

### Task 4: Persist Rich AccountState Snapshots

**Files:**
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:1770`
- Test: `/home/neelesh/Nautilus_Strategies/tests/test_nui_bridge_portfolio_projection.py`

- [ ] **Step 1: Extend `_on_account_event`**

Current code only notifies:

```python
self._pg_notify("ACCOUNT_STATE", {
    "account_id": str(event.account_id),
    "balances": balances,
})
```

Add `nt_core_account_snapshots` inserts for balances and margins. The account snapshot must include `account_id` and `currency`; the NUI must dedupe by account, not strategy.

- [ ] **Step 2: Test that duplicate strategy account snapshots do not imply fleet summing**

Expected reader behavior:

- strategy rows may exist for observability
- account total query uses latest distinct `(venue, account_id, currency)`

- [ ] **Step 3: Commit**

```bash
git add strategies/shared/nui_bridge_actor.py tests/test_nui_bridge_portfolio_projection.py
git commit -m "feat: persist NT account state snapshots"
```

## Chunk 3: Reconciliation And Crash-Healing Integration

### Task 5: Keep NT Core Startup Reconciliation First

**Files:**
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/run.py`
- Test: `/home/neelesh/Nautilus_Strategies/tests/test_run_portfolio_reconciliation_config.py`

- [ ] **Step 1: Assert configuration sequence**

Tests should verify:

- `_build_external_order_claims(cfg, include_universe=False)` feeds `StrategyConfig.external_order_claims`.
- `_build_reconciliation_instrument_ids(cfg)` feeds live execution reconciliation scope.
- empty reconciliation scope is omitted rather than passed as `[]`.
- `snapshot_positions=True` or a clear bridge snapshot timer is enabled.
- `reconciliation_lookback_mins` behavior is explicit:
  - preferred default is `None`/unset to let NT request maximum venue history.
  - if a finite lookback such as `120` is retained for rate-limit reasons, every strategy config must document that override and the test must pin the intended value.

- [ ] **Step 2: Preserve ownership conflict fail-closed behavior**

Do not weaken:

```python
raise RuntimeError(
    "conflicting active external_order_claims ..."
)
```

This protects core portfolio attribution from two strategies claiming the same account-level net position.

- [ ] **Step 3: Commit**

```bash
git add strategies/run.py tests/test_run_portfolio_reconciliation_config.py
git commit -m "test: guard portfolio reconciliation startup config"
```

### Task 6: Upgrade PG Healer To Publish Portfolio Drift Evidence

**Files:**
- Modify: `nui/sdk/pg_healer.py`
- Modify: `nui/sdk/client.py:1028`
- Test: `tests/test_pg_healer.py` or new `tests/test_pg_healer_portfolio_drift.py`

- [ ] **Step 1: Write failing test**

Case:

- PG has open row with `nt_position_id='P1'`.
- Core snapshot table has no latest open `P1`.
- Healer returns `closed=1` and writes `reconciliation_log` with `nt_state` containing portfolio/core absence.

- [ ] **Step 2: Extend `heal()` optional input**

Add optional `core_positions: Iterable[dict] | None = None`.

```python
def heal(strategy_id: str, nt_position_ids: Iterable[str], core_positions: Iterable[dict] | None = None) -> dict:
    truth_ids = {str(p) for p in (nt_position_ids or []) if p}
    core_ids = {str(p.get("nt_position_id")) for p in (core_positions or []) if p.get("nt_position_id")}
```

- [ ] **Step 3: Do not change close semantics**

Close only when absent from NT cache `truth_ids`. Use core projection for evidence and drift labels, not as a separate closer during first rollout.

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_pg_healer_portfolio_drift.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add nui/sdk/pg_healer.py nui/sdk/client.py tests/test_pg_healer_portfolio_drift.py
git commit -m "feat: add core portfolio evidence to PG healer"
```

### Task 7: Extend Manager Open-Order Reconciliation With Core Position Evidence

**Files:**
- Modify: `nui/manager/order_reconciler.py`
- Modify: `nui/manager/background.py:199`
- Test: `tests/test_order_reconciler_classification.py`

- [ ] **Step 1: Add core positions input**

```python
def classify_open_orders(
    *,
    broker_orders,
    live_trades,
    order_events,
    broker_positions,
    core_positions=None,
    current_strategy_id=None,
) -> list[dict[str, Any]]:
```

- [ ] **Step 2: Use core position evidence to classify protected positions**

Active match should be true when either:

- current `live_trades` has an owned open row
- core projection has a latest open position for the owner/symbol/direction
- broker position exists and ownership is resolved

- [ ] **Step 3: Persist `nt_state` in reconciliation log**

Currently `nt_state` is `{}` at `/home/neelesh/NT-V3/nui/manager/order_reconciler.py:435`. Replace it with core snapshot evidence:

```python
"nt_state": {
    "source": "nt_core_position_snapshots",
    "matched": bool(core_match),
    "nt_position_id": core_row.get("nt_position_id"),
    "quantity": str(core_row.get("quantity")),
    "unrealized_pnl": str(core_row.get("unrealized_pnl")),
}
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_order_reconciler_classification.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add nui/manager/order_reconciler.py nui/manager/background.py tests/test_order_reconciler_classification.py
git commit -m "feat: reconcile open orders with core position evidence"
```

## Chunk 4: NUI Accounting Readers

### Task 8: Capital Summary Prefers Core Portfolio Projection

**Files:**
- Modify: `nui/manager/routers/reports.py:308`
- Test: `tests/test_capital_summary_core_projection.py`

- [ ] **Step 1: Write failing tests**

Cases:

- latest core projection exists: summary uses core realized/unrealized/exposure.
- no core projection exists: summary falls back to existing `live_trades` SQL.
- allocated capital remains `strategies.initial_equity`.
- account wallet/margin is not summed per strategy.

- [ ] **Step 2: Add latest-core CTE**

```sql
WITH latest_core AS (
  SELECT DISTINCT ON (strategy_id, currency)
         strategy_id, currency, realized_pnl, unrealized_pnl, total_pnl,
         net_exposure, created_at
  FROM nt_core_portfolio_snapshots
  WHERE currency = 'USDT'
  ORDER BY strategy_id, currency, created_at DESC
),
trade_pnl AS (...)
SELECT ..., COALESCE(c.realized_pnl, t.realized_pnl, 0) AS realized_pnl,
       COALESCE(c.unrealized_pnl, t.unrealized_pnl, 0) AS unrealized_pnl,
       COALESCE(c.net_exposure, t.capital_deployed, 0) AS capital_deployed,
       CASE WHEN c.strategy_id IS NOT NULL THEN 'nt_core_portfolio'
            ELSE 'live_trades_fallback'
       END AS accounting_source
FROM strategies s
LEFT JOIN latest_core c ON c.strategy_id = s.id
LEFT JOIN trade_pnl t ON t.strategy_id = s.id
```

- [ ] **Step 3: Preserve operator capital model**

Keep:

```python
"allocated_capital": allocated,
"capital_available": allocated + net - deployed,
"current_capital": allocated + net,
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_capital_summary_core_projection.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add nui/manager/routers/reports.py tests/test_capital_summary_core_projection.py
git commit -m "feat: prefer NT core portfolio accounting in capital summary"
```

### Task 9: Account-State Endpoint Prefers Core Account Snapshots

**Files:**
- Modify: `nui/manager/routers/diagnostics.py:125`
- Test: `tests/test_account_state_core_projection.py`

- [ ] **Step 1: Write failing tests**

Cases:

- account snapshot rows exist for two strategies sharing same account.
- endpoint returns one deduped account-level row.
- metadata fallback remains available.

- [ ] **Step 2: Add core account reader**

Use latest distinct `(venue, account_id, currency)` rows from `nt_core_account_snapshots`.

- [ ] **Step 3: Preserve old metadata fallback**

If table missing or empty, keep current `metadata WHERE key LIKE 'account_%'` behavior.

- [ ] **Step 4: Commit**

```bash
git add nui/manager/routers/diagnostics.py tests/test_account_state_core_projection.py
git commit -m "feat: read account state from NT core snapshots"
```

### Task 10: Fix SDK Pre-Session Realized PnL Source

**Files:**
- Create: `nui/sdk/pnl_carryover.py`
- Modify: `nui/sdk/client.py:534`
- Test: `tests/test_sdk_pre_session_pnl_source.py`
- Test: `tests/test_sdk_pnl_carryover.py`

- [ ] **Step 1: Write failing test**

Cases:

- numeric `pnl_usdt_num` is preferred over legacy `pnl_usdt`.
- legacy `pnl_usdt` is used when numeric columns are absent.
- fallback PnL is derived for normal `status='closed'` rows with complete entry/exit/qty/direction evidence.
- `status='reconciled_closed'` is counted only when explicit PnL is present.
- `reconciled_closed` duplicate/cache-cleanup rows with no explicit PnL are skipped.
- `status='closed_orphan'` is never counted.
- missing numeric companion columns do not crash strategy registration.
- repeated SDK restarts compute the same carryover and do not double count.

- [ ] **Step 2: Add schema-aware carryover helper**

Create `nui/sdk/pnl_carryover.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PnLCarryover:
    pnl: float
    source: str
    rows_counted: int
    rows_skipped: int
    schema_mode: str


def load_pre_session_realized_pnl(conn: Any, strategy_id: str) -> PnLCarryover:
    columns = _live_trades_columns(conn)
    sql = _build_carryover_sql(columns)
    row = conn.execute(sql, (strategy_id,)).fetchone()
    return PnLCarryover(
        pnl=float(_row_get(row, "pnl", 0.0) or 0.0),
        source=str(_row_get(row, "source", "none") or "none"),
        rows_counted=int(_row_get(row, "rows_counted", 0) or 0),
        rows_skipped=int(_row_get(row, "rows_skipped", 0) or 0),
        schema_mode=_schema_mode(columns),
    )
```

The helper must use `?` placeholders because `nui/sdk/db.py` translates them for psycopg2. It should use a small `_row_get()` accessor so both sqlite rows and psycopg2 `DictRow` results are supported. Do not inline this logic directly in `client.py`.

- [ ] **Step 3: Use conservative SQL rules**

Current:

```sql
SELECT COALESCE(SUM(pnl_usdt), 0) AS s
FROM live_trades
WHERE strategy_id = ? AND status IN ('closed','reconciled_closed')
AND pnl_usdt IS NOT NULL
```

New behavior:

```sql
WITH classified AS (
  SELECT
    CASE
      WHEN pnl_usdt_num IS NOT NULL THEN pnl_usdt_num
      WHEN pnl_usdt IS NOT NULL THEN pnl_usdt::numeric
      WHEN status = 'closed'
       AND exit_price_num IS NOT NULL
       AND entry_price_num IS NOT NULL
       AND qty_num IS NOT NULL
       AND COALESCE(qty_num, 0) > 0
      THEN ((exit_price_num - entry_price_num) * qty_num *
            CASE WHEN lower(COALESCE(direction, CASE WHEN pos_dir < 0 THEN 'short' ELSE 'long' END)) = 'short'
                 THEN -1 ELSE 1 END) - COALESCE(fee_usdt_num, fee_usdt::numeric, 0)
      ELSE NULL
    END AS counted_pnl,
    CASE
      WHEN pnl_usdt_num IS NOT NULL THEN 'numeric'
      WHEN pnl_usdt IS NOT NULL THEN 'legacy'
      WHEN status = 'closed'
       AND exit_price_num IS NOT NULL
       AND entry_price_num IS NOT NULL
       AND qty_num IS NOT NULL
       AND COALESCE(qty_num, 0) > 0
      THEN 'derived_closed'
      ELSE 'skipped'
    END AS row_source
  FROM live_trades
  WHERE strategy_id = ?
    AND status IN ('closed','reconciled_closed')
)
SELECT
  COALESCE(SUM(counted_pnl), 0) AS pnl,
  COUNT(*) FILTER (WHERE counted_pnl IS NOT NULL) AS rows_counted,
  COUNT(*) FILTER (WHERE counted_pnl IS NULL) AS rows_skipped,
  CASE
    WHEN COUNT(DISTINCT row_source) FILTER (WHERE row_source <> 'skipped') > 1 THEN 'mixed'
    ELSE COALESCE(MAX(row_source) FILTER (WHERE row_source <> 'skipped'), 'none')
  END AS source
FROM classified
```

Additional constraints:

- Build a legacy variant when numeric columns are absent.
- Treat `reconciled_closed` as explicit-PnL only in rollout 1; do not derive from it.
- Exclude `closed_orphan` entirely because the PG healer marks those rows when NT cache no longer has the position, not when the venue/core has produced a realized close.
- Return skipped/count metadata. Store it in SDK metadata keys:
  - `accounting_carryover_source`
  - `accounting_carryover_rows_counted`
  - `accounting_carryover_rows_skipped`
  - `accounting_carryover_schema_mode`

- [ ] **Step 4: Wire helper into `client.py`**

Replace the register-time query with:

```python
carryover = load_pre_session_realized_pnl(conn, self.strategy_id)
self._pre_session_realized_pnl = carryover.pnl
```

Log the source/count metadata with the existing `[EQUITY] Pre-session realized PnL carryover` message. If the helper fails, keep existing fail-safe behavior of setting carryover to `0.0` and logging a warning.

- [ ] **Step 5: Longer-term source switch**

Do not switch SDK carryover to `nt_core_portfolio_snapshots`; snapshots are aggregates, not an append-only closed lifecycle ledger. After `nt_core_closed_position_ledger` has been populated and compared against `live_trades` for several restarts, add a second migration:

1. Primary: `SUM(realized_pnl)` from `nt_core_closed_position_ledger`.
2. Fallback: conservative `live_trades` helper.
3. Drift log: compare both sources and alert if absolute drift exceeds `ACCOUNTING_DRIFT_WARN_USDT`.

- [ ] **Step 6: Run tests**

Run:

```bash
pytest tests/test_sdk_pre_session_pnl_source.py tests/test_sdk_pnl_carryover.py -q
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add nui/sdk/client.py nui/sdk/pnl_carryover.py tests/test_sdk_pre_session_pnl_source.py tests/test_sdk_pnl_carryover.py
git commit -m "fix: align SDK realized PnL carryover with trade journal math"
```

## Chunk 5: Drift Detection And Operator Visibility

### Task 11: Add Accounting Drift Report

**Files:**
- Modify: `nui/manager/routers/reports.py`
- Test: `tests/test_accounting_drift_report.py`

- [ ] **Step 1: Add endpoint**

`GET /api/v1/reports/accounting-drift`

Return per strategy:

- core realized/unrealized/total
- core closed-ledger realized total
- live-trades realized/unrealized/total
- absolute drift
- source freshness
- missing core projection flag
- missing closed-ledger flag

- [ ] **Step 2: Add threshold**

Default alert threshold: `ACCOUNTING_DRIFT_WARN_USDT=1.0`.

- [ ] **Step 3: Persist drift warnings**

Write drift rows to `reconciliation_log` with:

- `action_type='ACCOUNTING_DRIFT'`
- `binance_state`
- `pg_state`
- `nt_state`
- `resolved=false` when over threshold

- [ ] **Step 4: Commit**

```bash
git add nui/manager/routers/reports.py tests/test_accounting_drift_report.py
git commit -m "feat: add NT core accounting drift report"
```

## Chunk 6: Documentation And Deployment

### Task 12: Document Accounting Source Of Truth

**Files:**
- Create: `docs/PORTFOLIO_ACCOUNTING_INTEGRATION.md`

- [ ] **Step 1: Document the model**

Include:

- NT core `Portfolio` is primary runtime accounting source.
- PG projection is durable reporting source.
- `nt_core_closed_position_ledger` is the future primary closed-PnL restart source after parity burn-in.
- `live_trades` is trade journal/fallback/audit.
- SDK pre-session realized-PnL carryover remains conservative `live_trades`-based during rollout 1, with counted/skipped metadata.
- allocated capital is config and never wallet-adjusted.
- account margin/wallet is account-level and deduped.
- strategy PnL is position-level and strategy-owned.
- `reconciliation_lookback_mins` must be intentionally unset or explicitly justified per strategy.

- [ ] **Step 2: Commit**

```bash
git add docs/PORTFOLIO_ACCOUNTING_INTEGRATION.md
git commit -m "docs: define NT core portfolio accounting model"
```

### Task 13: Full Verification

- [ ] **Step 1: NT-V3 tests**

Run from `/home/neelesh/NT-V3`:

```bash
pytest tests/test_nt_core_portfolio_projection_schema.py \
       tests/test_capital_summary_core_projection.py \
       tests/test_account_state_core_projection.py \
       tests/test_sdk_pre_session_pnl_source.py \
       tests/test_sdk_pnl_carryover.py \
       tests/test_order_reconciler_classification.py \
       -q
```

- [ ] **Step 2: Nautilus_Strategies tests**

Run from `/home/neelesh/Nautilus_Strategies`:

```bash
pytest tests/test_nui_bridge_portfolio_projection.py \
       tests/test_run_portfolio_reconciliation_config.py \
       -q
```

- [ ] **Step 3: Migration dry-run**

Run against staging or local PG:

```bash
psql "$POSTGRES_DSN" -v ON_ERROR_STOP=1 -f postgres/init/53_nt_core_portfolio_projection.sql
```

- [ ] **Step 4: Deploy order**

1. Apply DB migration.
2. Deploy/restart strategies with bridge publisher.
3. Wait for `nt_core_*_snapshots` rows.
4. Deploy/restart manager.
5. Verify NUI capital summary source is `nt_core_portfolio`.
6. Enable drift alerts.

- [ ] **Step 5: Push**

Push both repositories after commits are verified:

```bash
git -C /home/neelesh/NT-V3 push origin main
git -C /home/neelesh/Nautilus_Strategies push origin main
```

## Acceptance Criteria

- Restarted strategies reclaim owned venue positions through `external_order_claims`.
- Core `Portfolio` sees recovered positions and reports non-zero PnL/exposure where applicable.
- `nt_core_position_snapshots`, `nt_core_closed_position_ledger`, `nt_core_portfolio_snapshots`, and `nt_core_account_snapshots` receive rows after startup and during live operation.
- SDK restart carryover cannot crash on partially migrated schemas.
- SDK restart carryover does not derive PnL from `reconciled_closed` cleanup rows and never counts `closed_orphan`.
- SDK restart carryover emits counted/skipped/source metadata for audit.
- NUI capital summary shows:
  - allocated capital from config
  - deployed capital from core exposure
  - realized/unrealized/net PnL from core portfolio projection
  - fallback source clearly marked when core projection is absent
- Account state is deduped by account, not summed per strategy.
- PG healer still closes `live_trades` orphans, but drift evidence includes core position/accounting state.
- Open-order reconciliation uses core position evidence in `nt_state`.
- Trade journal remains complete and downloadable from `live_trades`.
- Funding/commission adjustments are included through `funding_adjustments` and/or core position PnL projection.
- `reconciliation_lookback_mins` is either unset for maximum venue history or explicitly justified and tested when finite.

## Risk Controls

- First rollout should keep `live_trades` fallback active.
- Do not remove `_DERIVED_PNL_SQL` until the drift report shows stable parity across several restarts.
- Do not derive SDK restart carryover from `reconciled_closed` rows without explicit PnL in rollout 1.
- Do not count `closed_orphan` rows in SDK restart carryover.
- Do not let SDK registration depend on columns that may not exist during rolling migrations; probe schema first.
- Do not use `nt_core_portfolio_snapshots` as a closed-PnL restart ledger; use `nt_core_closed_position_ledger` after parity burn-in.
- Do not count a closed position twice across restarts; enforce an idempotent uniqueness key in the core closed-position ledger.
- Do not broaden `external_order_claims` from dynamic universe alone.
- Do not sum shared-account wallet/margin snapshots across strategies.
- Do not let `EXTERNAL` positions enter strategy PnL projections.
- Use mark prices for futures PnL/exposure where core configuration supports it.
