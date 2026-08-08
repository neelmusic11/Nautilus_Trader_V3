# NUI Capital Overleverage Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop NUI from reporting false overleverage by sourcing deployed capital from strategy-scoped `live_trades` instead of unscoped NT-core portfolio exposure.

**Architecture:** Keep NT-core portfolio snapshots available for PnL projection, but make capital allocation math use the durable per-strategy trade journal. This preserves the dashboard contract that allocated capital is strategy config and deployed capital is current open trade notional.

**Tech Stack:** Python, FastAPI reports router, PostgreSQL SQL builder, pytest, Docker Compose manager deployment.

---

## Chunk 1: Capital Summary Contract

### Task 1: Regression Test

**Files:**
- Modify: `tests/test_capital_summary_core_projection.py`

- [x] **Step 1: Write the failing test**

Update the existing capital-summary assertions so they require:

```python
assert "COALESCE(t.capital_deployed, 0)" in block
assert "COALESCE(c.net_exposure, t.capital_deployed, 0)" not in block
```

Keep assertions that NT-core remains available for realized and unrealized PnL.

- [x] **Step 2: Run test to verify it fails**

Run:

```bash
pytest tests/test_capital_summary_core_projection.py -q
```

Expected: FAIL because the current SQL still uses `c.net_exposure` for `capital_deployed`.

### Task 2: Minimal Router Fix

**Files:**
- Modify: `nui/manager/routers/reports.py`

- [x] **Step 3: Patch `_capital_summary_sql`**

When `use_core=True`, leave PnL expressions sourced from `latest_core`, but keep:

```python
deployed_expr = "COALESCE(t.capital_deployed, 0)"
```

Do not use `c.net_exposure` for `capital_deployed`.

- [x] **Step 4: Run focused tests**

Run:

```bash
pytest tests/test_capital_summary_core_projection.py -q
```

Expected: PASS.

### Task 3: Live Verification

**Files:**
- No source changes expected.

- [x] **Step 5: Compare live API-capital math to live-trades truth**

Query Postgres for the capital-summary deployed total and the open `live_trades` deployed total. Expected: totals match within live price drift, and overleveraged amount is zero when open notional is below allocated capital.

- [x] **Step 6: Deploy manager**

Run:

```bash
docker compose build manager
docker compose up -d manager
```

Expected: manager container recreates successfully.

- [x] **Step 7: Verify live API after deploy**

Call `/api/v1/reports/capital-summary` through the running manager or query the running container code path. Expected: `summary.capital_deployed` is based on `live_trades`, not `nt_core_portfolio_snapshots.net_exposure`.

### Task 4: GitHub Sync

**Files:**
- Stage only:
  - `docs/superpowers/plans/2026-08-08-nui-capital-overleverage.md`
  - `tests/test_capital_summary_core_projection.py`
  - `nui/manager/routers/reports.py`

- [ ] **Step 8: Commit scoped fix**

Run:

```bash
git add docs/superpowers/plans/2026-08-08-nui-capital-overleverage.md tests/test_capital_summary_core_projection.py nui/manager/routers/reports.py
git commit -m "fix: source nui deployed capital from live trades"
```

- [ ] **Step 9: Push to GitHub**

Run:

```bash
git push -u origin HEAD
```

Expected: commit is synced to GitHub without staging unrelated worktree changes.
