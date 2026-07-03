# FIX_LOG_P2 — Phase 2: Database Integrity & Schema (append-only)

One entry per change, appended at implementation time, never edited retroactively. A fix/DDL that lands without an entry here is a process violation → `git checkout -- .` (and, for live DDL, the documented rollback) and redo through the loop (plan → failing test → NT Core validation → fix → this entry → commit).

**LIVE-apply entries must additionally record:** the drain-check output (`pg_stat_activity`), the before/after `\d` evidence file path, and the ledger row inserted.

**Entry template:**

```
## [P2-NN.x] <title>                                    (commit <sha>)
- WHAT: <one-sentence change>
- WHERE: <file:line BEFORE> → <file:line AFTER>   (or DDL: <init/alembic file> applied to live at <ts UTC>)
- REASON: <defect resolved + why this approach>
- NT CORE: <mapped nautilus_core method/config file:line, or "custom-justified: <gap>">
- TEST: <test id that was failing and now passes> (<N>/<N> passing)
- RESTART: <how restart behavior was verified>
- DRAIN/EVIDENCE: <pg_stat_activity result + evidence path, or "n/a (CODE)">
- UNKNOWNs raised: <ids or "none">
```

---

## [T-P2-02a] funding-writer idempotency — regression guards (writer already on main)  (commit: pending)

- WHAT: added the missing behavioural + source-level regression guards for the funding-adjustment writer's `ON CONFLICT DO NOTHING`; added `uniq_funding_adj_position_ts_type` to the boot-time index-present gate.
- WHERE (code, no change needed): NS `strategies/shared/nui_bridge_actor.py:_insert_funding_adjustment` ALREADY carries `ON CONFLICT DO NOTHING` on `origin/main` (landed by a concurrent session; verified via `git show origin/main`). The live UNIQUE index `uniq_funding_adj_position_ts_type (position_id, ts_event, adjustment_type)` is APPLIED (verified `pg_indexes`). So T-P2-02a's coupled writer+index pair is DONE — only the guard tests were missing.
  - NEW NS `tests/test_p2_02a_funding_writer_on_conflict.py` — source gate: writer body contains `INSERT INTO funding_adjustments` + `ON CONFLICT DO NOTHING`, and NOT `DO UPDATE SET` (amounts immutable → first-write wins).
  - NEW NT-V3 `tests/test_p2_02a_funding_adjustments_idempotent.py` — 2 always-on structural (migration 44 defines the natural-key unique index + self-registers in ledger) + 1 behavioural against real postgres. The behavioural test runs a replay against the **REAL `funding_adjustments` table and the REAL live `uniq_funding_adj_position_ts_type` index** (not a self-made temp copy — audit A1) under a sentinel position_id inside `BEGIN…ROLLBACK`: 3 inserts over 2 natural keys → type-1 replay collapses to 1 row keeping the first value (1.50 not 999.00), distinct type coexists (position holds 2 rows), funding-PnL sum = 1.75 not 1000.75. Assertions are scale-independent booleans (audit A3/A4). ROLLBACK → zero live writes (verified 0 residue).
  - NT-V3 `tests/test_pg_indexes_present.py` — added `uniq_funding_adj_position_ts_type` to `EXPECTED_INDEXES` per the file's maintenance policy (index-adding migrations must update the set in the same change).
- REASON: the ON CONFLICT clause is load-bearing but had no test — a regression to a plain INSERT would (post-index) raise unique_violation on every bridge replay → writer error churn, or (pre-index) silently double-count funding PnL. Negative controls confirmed both guards are load-bearing: (a) the same insert without ON CONFLICT raises `duplicate key value violates unique constraint`; (b) the behavioural assertions all flip (TYPE1_ROWS=2, KEEPS_FIRST=false, SUM_OK=false) when the dedupe index is absent; (c) a SQL-only revert leaving the docstring intact fails the source gate (docstring-mask closed).
- NT CORE: PositionAdjusted event → `nautilus_trader.model.events.position.PositionChanged/PositionAdjusted`; writer is custom NS bridge persistence (custom-justified: NT emits the event, PG persistence + idempotency is platform-side).
- TEST: NS test_p2_02a_funding_writer_on_conflict 1/1; NT-V3 test_p2_02a_funding_adjustments_idempotent 3/3 (behavioural ran against live PG, not skipped); test_pg_indexes_present unchanged pass/skip-clean.
- RESTART: n/a — test-only diff; no boot-gate or run.py change.
- DRAIN/EVIDENCE: n/a (CODE — no live DDL; behavioural test inserts under a sentinel id inside BEGIN…ROLLBACK against the real table, verified 0 residue post-run).
- AUDIT: R1 (delegated) → 2 CRIT / 2 HIGH / 1 MED / 1 LOW; all closed (A1 real-table+index rewrite, A2 docstring-mask slice, A3/A4 scale-independent boolean aggregates, A5 docstring corrected, A6 dead constant removed). R2 (delegated, fresh auditor) → CLEAN (0 CRIT/HIGH/MED; 1 INFO R2-01 exact-token match applied). Merge-ready per CLAUDE.md §1.
- UNKNOWNs raised: **U-P2-IDX-1** — `test_pg_indexes_present.EXPECTED_INDEXES` has 5 PRE-EXISTING stale entries (`strategy_events_pkey`, `signal_events_pkey`, `reconciliation_events_pkey` — tables consolidated into `public.events` by Plan-14 S3; `candles_pkey`, `funding_rates_pkey` — index names absent from live). The gate is both skip-clean-in-CI (no DSN) AND stale-vs-live; would go red if a DSN were supplied. Out of T-P2-02a scope; candidate for a dedicated P2 ticket. NOTE: migration 44 header's KEY ASSUMPTION (distinct commission events at an identical ns; corrected re-emit) remains an operator-validate item, unchanged by this ticket.
