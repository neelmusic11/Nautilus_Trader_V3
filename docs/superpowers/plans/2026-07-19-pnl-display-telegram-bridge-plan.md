# PnL Display Telegram Bridge Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make live PnL reporting truthful across NUI and Telegram by sharing verified realized-PnL semantics, surfacing unknown PnL explicitly, and subscribing bridge mark prices for every PG-open position.

**Architecture:** PostgreSQL `live_trades` remains the display source for realized PnL and open uPnL. Telegram receives a new absolute-USDT PnL statement helper while existing kill-switch decision helpers remain unchanged. NUI renderers preserve unknown/null PnL rather than converting it to zero, and the strategy bridge always augments cache-derived mark subscriptions with PG-open instruments.

**Tech Stack:** Python, FastAPI manager, Telegram relay, React/Babel static NUI frontend, PostgreSQL, NautilusTrader bridge actor, pytest, Docker Compose.

---

## Chunk 1: Telegram PnL Statement

**Files:**
- Modify: `ops/telegram-relay/pg_live_trades.py`
- Modify: `ops/telegram-relay/queries.py`
- Modify: `ops/telegram-relay/bot_handler.py`
- Modify: `ops/telegram-relay/daily_summary.py`
- Modify: `ops/telegram-relay/formatter.py`
- Test: `tests/test_kill_switch_pnl_units.py`
- Test: `tests/test_trade_exit_schema_fix.py`

- [ ] Add failing tests for a new strategy-wise PnL statement helper returning realized USDT, open uPnL USDT, net known USDT, open priced/unpriced counts, and closed unknown counts.
- [ ] Add failing tests proving `/pnl`-style output uses USDT values and does not render unknown PnL as zero.
- [ ] Implement the helper in `pg_live_trades.py` with the existing `_EXCLUDE_NON_PNL_RECON_SQL` discipline for unknown cleanup closes.
- [ ] Expose it through `queries.py`.
- [ ] Update `/pnl`, `/status`, `/details`, `/expert`, and daily summary to use the statement helper for display.
- [ ] Update `TRADE_EXIT` formatter so verified realized USDT is primary when available and unknown remains explicit.

## Chunk 2: Bridge Mark Subscription Completeness

**Files:**
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`
- Test: `/home/neelesh/Nautilus_Strategies/strategies/shared/tests/test_nui_bridge_pg_mark_subscriptions.py`

- [ ] Add a failing test for mixed cache-open and PG-open rows where PG rows not in cache must still be subscribed for mark prices.
- [ ] Refactor `_seed_mark_price_subscriptions()` so it always scans PG-open rows after cache-derived subscriptions and subscribes any missing instruments.
- [ ] Preserve the current PG fallback for cold starts and add a concise log line for supplemental PG subscriptions.

## Chunk 3: NUI Unknown PnL Display

**Files:**
- Modify: `nui/manager/static/v3/components/v3_app.jsx`
- Modify: `nui/manager/static/v3/components/v3_ext.jsx`
- Modify: generated `nui/manager/static/v3/dist/*.js` if the repo's static deployment uses checked-in dist files.
- Test: `tests/test_trade_utils_live_truth.py` or a focused static source regression test.

- [ ] Add failing regression coverage that open rows with `current_price === null` or `pnl === null` render as unknown, not zero.
- [ ] Update table cells and action previews to handle unknown mark/uPnL values explicitly.
- [ ] Rebuild or update checked-in static bundles according to existing repo practice.

## Chunk 4: Documentation, Verification, Deployment

**Files:**
- Modify: `docs/USER_GUIDE.md`
- Modify: `docs/STRATEGY_DEPLOYMENT.md`
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/STRATEGY_ARCHITECTURE.md`

- [ ] Document the verified/unknown PnL contract and Telegram `/pnl` semantics.
- [ ] Run focused pytest suites for Telegram relay, NUI render guards, and bridge subscriptions.
- [ ] Build/rebuild changed containers or static assets.
- [ ] Restart live services in a controlled order: bridge strategy containers that need the mark-subscription fix, manager, telegram relay.
- [ ] Verify live PostgreSQL numbers, NUI with Playwright screenshot, Telegram command/message path, and fresh logs.
- [ ] Commit and push both repositories if all verification passes.
