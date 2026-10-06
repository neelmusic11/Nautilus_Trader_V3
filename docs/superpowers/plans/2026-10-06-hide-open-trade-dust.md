# Hide Sub-Dollar Open Trades Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give operators a default-on, reversible NUI-only control that hides open positions with a known marked USD value below $1.

**Architecture:** `PositionsReport` already derives rows from the live `NTStore.positions` collection and exposes marked notional as `p.notional`. Add local component state for the filter, then apply one additional predicate in the existing memoized rows pipeline before its current sort. The UI does not mutate the store or backend.

**Tech Stack:** React JSX, Babel CLI bundle build, pytest source-contract tests.

---

## Chunk 1: Positions-report filter

### Task 1: Test the filter contract

**Files:**
- Modify: `tests/test_front_page_table_sorting.py`

- [ ] **Step 1: Write the failing test**

Add a test that isolates `PositionsReport` and asserts it has default-on `hideDust` state, a `Hide < $1` control, and the predicate that hides only a known positive `p.notional` below one dollar.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_front_page_table_sorting.py -q`

Expected: FAIL because the filter does not exist.

### Task 2: Add the local display filter

**Files:**
- Modify: `nui/manager/static/v3/components/v3_ext.jsx`
- Modify: `nui/manager/static/v3/dist/v3_ext.js`

- [ ] **Step 1: Implement the smallest change**

Add `hideDust` state initialized to `true`, a labelled checkbox in the filter bar, and a memoized predicate. Treat only finite, positive `p.notional` values less than `1` as dust; keep missing/zero values visible.

- [ ] **Step 2: Build the production asset**

Run: `npm run build`

Working directory: `nui/manager/static/v3`

Expected: Babel reports both compiled component files, including `v3_ext.js`.

- [ ] **Step 3: Run focused validation**

Run: `pytest tests/test_front_page_table_sorting.py tests/test_frontend_build.py -q`

Expected: PASS.

- [ ] **Step 4: Verify the control in the running NUI**

Open `http://localhost:8095`, authenticate using the operator's existing session, then navigate to the Positions Report. Save the initial state to `tmp/screenshots/NuiOpenTradeDustFilter/default_on/001_visit_positions_report.png`. Before clicking the `Hide < $1` control, save `002_before_click_hide_under_1.png`; after disabling it, save `003_after_click_hide_under_1.png`. If a live sub-dollar row is present, confirm it appears only with the control disabled. Do not seed, mock, or modify live trading data merely to create a dust row; the focused regression test proves the boundary and the browser check proves the operator control.
