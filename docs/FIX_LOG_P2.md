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

## [T-P2-02b] seal init 51 (order_events.tags) — verify-and-freeze + count-bump  (commit: pending)

- WHAT: verified `postgres/init/51_order_events_tags.sql` already exists on main / reproduces live DDL / is correctly sealed; AND fixed a PRE-EXISTING red gate — `EXPECTED_COUNT` 48→49 (file 51 was added without bumping it in that commit, leaving `test_init_file_count` AND `test_initdb_replay` red on main).
- WHERE: `postgres/init/51_order_events_tags.sql` — `ALTER TABLE order_events ADD COLUMN IF NOT EXISTS tags TEXT[]`; live column verified `data_type=ARRAY / udt=_text / nullable` (matches). Ledger tail checksum `c3d8a64ff2a8b4501ab45de078de6a01` == live schema_migrations row == md5(body) (drift test green).
- REASON: Phase 0 finding #«51 ledger-only-no-file» is STALE — the file was created (I-4 H1 lineage); a fresh initdb now reproduces the tags column, closing the "rebuild would drop it" gap. Converted to verify-and-freeze.
- NT CORE: n/a (platform schema; column carries raw NT `order.tags`).
- TEST: existing `tests/test_schema_migrations_drift.py::[51_order_events_tags.sql]` passes (guards the seal). No new test needed.
- RESTART: n/a.
- DRAIN/EVIDENCE: n/a (no change).
- UNKNOWNs raised: none.

## [T-P2-02c] normalize 50_strategy_instrument_claims ledger anomaly  (commit: pending)

- WHAT: fixed the split (3-line) tail INSERT in `50_strategy_instrument_claims.sql` to the canonical single-line form with the true md5, and re-stamped the live schema_migrations row from the `manual-2026-06-20` sentinel to that md5.
- WHERE: `postgres/init/50_strategy_instrument_claims.sql` tail: 3-line `INSERT…/VALUES…/ON CONFLICT…` (unparseable by `_TAIL_RE`) → single-line `INSERT INTO schema_migrations(...) VALUES ('50_…', 'f8afe3a33bd8e973ea2643067bde4089') ON CONFLICT DO NOTHING;` via `scripts/sync_schema_migrations_checksums.sh`. Live DML: `UPDATE schema_migrations SET checksum='f8afe3a3…' WHERE filename='50_…' AND checksum='manual-2026-06-20'` (guarded on old value).
- REASON: the split tail made `test_schema_migrations_drift.py` a latent RED gate (tail=None → "missing trailing INSERT"); the `manual-*` sentinel would also fail md5-match. Chose the plan's preferred "eliminate" path (re-stamp) over a `manual-*` sentinel policy, so T-P2-01's version gate needs no exception. NOTE: the plan's hinted md5 `4a753d59…` was STALE; the canonical script's true value is `f8afe3a33bd8e973ea2643067bde4089` (used the tool, not the hint).
- NT CORE: n/a (platform bookkeeping table).
- TEST: `tests/test_schema_migrations_drift.py` now 49/49 green (was 48 pass / 1 fail on file 50); the failing-first gate is the regression guard.
- RESTART: n/a (bookkeeping row; no schema change, no writer affected).
- DRAIN/EVIDENCE: 1-row `UPDATE 1`, before/after captured → `docs/sys_docs/_forensics/2026-07-04/t-p2-02c-ledger-restamp/restamp_evidence.txt` (BEFORE=manual-2026-06-20 single row; AFTER=f8afe3a3…).
- UNKNOWNs raised: none. (Sentinel-policy option b intentionally NOT taken.)

## [T-P2-13] CI must run alembic after initdb  (commit: pending)

- WHAT: extended `tests/test_initdb_replay.py` to run `alembic upgrade head` against the throwaway fresh-initdb DB and assert alembic reaches head; refactored the container boot into a shared module fixture so the ~90s boot happens once for both the replay gate and the new alembic gate.
- WHERE: `tests/test_initdb_replay.py` — new `fresh_initdb_container` module fixture (boots + verifies init_ok, yields container name); existing replay assertions preserved in `test_fresh_initdb_replays_clean`; NEW `test_alembic_upgrades_to_head_on_fresh_initdb` runs a one-off `nt-v3-manager` container sharing the PG netns (`--network container:<name>`, `TRADING_OPS_DSN` → 127.0.0.1:5432) executing `alembic -c /app/alembic/alembic.ini upgrade head` (mirrors `rearm-infra.sh:294-301`), then asserts `alembic_version.version_num == head` (head computed from `alembic/versions/` so a future 003 auto-tracks).
- REASON: `test_initdb_replay` proved init files replay but NEVER ran alembic — CI's fresh-build state (all init tables, implicit baseline) diverges from live (002 applied, 8 tables dropped); a defective migration incompatible with the init schema would pass CI. Must land before any 003 ships. Loud-skips if the manager image is absent (the replay gate still runs — no coverage regression).
- NT CORE: custom-justified (platform migration tooling).
- TEST: `test_initdb_replay.py` 2/2 (real container boot + real alembic run against it, both PASS; ~6s). Also re-greened `test_init_file_count` (see T-P2-02b count bump).
- RESTART: n/a (test-only; throwaway container force-removed in fixture teardown).
- DRAIN/EVIDENCE: n/a (ephemeral container, never touches live).
- AUDIT: R1 delegated → 0 CRIT / 0 HIGH / 1 LOW-latent (F1: DSN-file precedence) applied (blank `TRADING_OPS_DSN_FILE`/`POSTGRES_DSN_FILE` in the one-off run; the throwaway-container `version_num` read is the definitive cross-DB guard) + 1 INFO (two 50_ files, pre-existing, no action). Refactor fidelity confirmed: all 7 original replay assertions preserved. Merge-ready per §1.
- UNKNOWNs raised: none.

## [T-P2-06] recon-after-crash acceptance — "Binance is truth" for live_trades  (commit: pending)

- WHAT: added NS `tests/test_p2_recon_after_crash.py` — behavioural proof that bridge recon converges PG `live_trades` to live-engine truth after a (simulated) restart, + a strict-xfail pin of the Phase-4 empty/-1003-venue boundary. TEST-ONLY (no bridge seam, per operator directive).
- WHERE: NEW NS `tests/test_p2_recon_after_crash.py`. Drives the REAL `NUIBridgeActor._project_cache_to_pg` (nui_bridge_actor.py:3023) with a fake `self` (fake NT Cache + fake PG cursor). The host lacks `nautilus_trader`, so the module is imported behind a minimal NT stub (real base for Actor/ActorConfig, MagicMock rest) installed ONLY if real NT is absent (a strategy container's real NT is preferred).
- REASON: mission domain (b) + phase acceptance had NO crash-recon test (Phase 0 §7). `test_pg_converges_to_venue_after_restart`: admitted cache holds AAA, PG holds AAA+BBB → recon CLOSES BBB (`cache_says_closed`) and KEEPS AAA; re-runs on a FRESH actor (`_has_observed_populated_cache` reset) so the WS-2.1 admitted-cache cold-start guard (:3399-3525) is RELEASED via the seeded admitted position — not bypassed (the plan's explicit requirement). `test_empty_venue_does_not_close_pg_rows` (`xfail(strict=True)`): a -1003-induced empty venue response is swallowed by the adapter (execution.py:548-550, Phase 4) and looks flat → the row is wrongly closed today; strict-xfail flips to XPASS→suite-fail when Phase 4 lands, forcing marker removal. strict, never skip (feedback_skip_in_acceptance_gates_is_silent_failure). Confirmed NS pytest honors `xfail(strict=True)` (no prior precedent — probe: genuine→xfailed, unexpected-pass→XPASS(strict) FAIL).
- NT CORE: NT-native recon gates trader start (`nautilus_core/.../system/kernel.py:1025-1037`, `live/execution_engine.py`); the bridge PG↔venue lane (`_project_cache_to_pg`) is the custom projection — both cited.
- TEST: NS `test_p2_recon_after_crash.py` — 1 passed + 1 xfailed.
- RESTART: restart-convergence is the test's central scenario (fresh-actor re-run).
- DRAIN/EVIDENCE: n/a (in-process fakes; never touches live PG or venue).
- AUDIT: R1 delegated (executed the real method + poisoned the time-escape inputs to PROVE the convergence path runs, not cold-start) → CLEAN, 0 CRIT/HIGH/MED. Confirmed: guard released via rule-(b) admitted AAA; BBB classed `cache_says_closed`; AAA never closed; strict-xfail genuinely fails today; real `normalize_logical_symbol` used (no MagicMock leak); no sys.modules pollution of siblings. 1 INFO (fake fetchone→None; harmless, no INSERT scenario). Merge-ready per §1.
- UNKNOWNs raised: none for this ticket. OBSERVED (out of scope): `NS tests/test_log_truth_helpers.py` has 3 PRE-EXISTING failures on origin/main (rule_b/perp-suffix logic) — separate ticket.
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

## [T-P2-03] live_trades float→NUMERIC(20,8) money columns — dual-write + NUMERIC-primary halt aggregation  (commit: pending)

- WHAT: finished the never-completed init-19 dual-write for the 8 `live_trades` money columns (Q-P2b MONEY-ONLY): migration adds the 3 missing NUMERIC(20,8) companions + backfills all 8; the SDK writer + the NS bridge dual-write the companions; the reader prefers the companion (float-coerced); BOTH kill/halt SUMs aggregate the companion (exact NUMERIC halt sum). Derived ratios (pnl_pct/fee_pct/hold_hours/entry_carry_mult) stay float — out of Q-P2b scope (display, never summed into a halt).
- WHERE:
  - NEW `alembic/versions/003_live_trades_numeric.py` (down_revision=002): `SET LOCAL lock_timeout='3s'` → `ADD COLUMN IF NOT EXISTS {stake_amount,current_price,upnl_usdt}_num numeric(20,8)` → idempotent backfill `SET {col}_num = {col}::numeric(20,8) WHERE {col}_num IS NULL AND {col} IS NOT NULL` over all 8. Downgrade drops only the 3 added.
  - `nui/sdk/pg_trade_writer.py` — open INSERT (+entry_price_num/qty_num/stake_amount_num), `_CLOSE_SET`/`_close_vals` (+exit_price_num/pnl_usdt_num), both `update_open_upnl` UPDATEs (+current_price_num/upnl_usdt_num). Same float values bound; PG assignment-casts float→numeric(20,8). Param arity preserved.
  - `nui/manager/pg_trades.py` — reader reads entry_price/qty NUMERIC-primary with float fallback, `_as_float()`-COERCED at selection (R1 fix).
  - `ops/telegram-relay/pg_live_trades.py:311` — kill-switch DECISION SUM → `COALESCE(SUM(COALESCE(pnl_usdt_num, pnl_usdt::numeric)), 0.0)`.
  - NS `strategies/shared/nui_bridge_actor.py` — bridge dual-write: close-fields UPDATE (+pnl_usdt_num/fee_usdt_num/exit_price_num COALESCE-form), mark-price hot UPDATE (+current_price_num/upnl_usdt_num), PositionChanged UPDATE (+upnl_usdt_num). entry_price_num/qty_num already dual-written by a prior session at the recon/heal sites.
  - NS `strategies/shared/daily_kill.py:108` — the SECOND daily-kill DECISION SUM (S6/SL-11, per-30m-bar) → NUMERIC-companion COALESCE (R1 fix — missed in recon).
  - NEW `tests/test_p2_03_live_trades_numeric.py` (8 tests).
- REASON: PG_AUDIT_01 — 8 money columns stored + summed as `double precision`, categorically banned, and pnl_usdt feeds halt decisions. init-19 added 5 companions under a dual-write-then-switch plan that never completed (SDK stayed float-only; live re-verified 2026-07-04: of 196 rows, entry_price_num/qty_num NULL in 109, exit/pnl ~74-75, fee 8). Lands NUMERIC storage + exact NUMERIC aggregation on BOTH halt paths. **AUDIT CHANGE #1 (Decimal-at-NT-boundary) DEFERRED as an SDK-API epic** — source-verified `client.py:925` floats amount/stake/entry_price BEFORE the writer, so the precise venue Decimal survives only in each strategy's NT fill handler (cross-repo). `float::numeric(20,8)` = exact aggregation of the stored (already-float) values + NUMERIC storage, NOT Decimal-end-to-end; R2 sim confirmed decision-equivalence.
- NT CORE: NT-native — aligns the PG projection with NT `Money/Quantity/Price` (Decimal-backed, `model/objects.pyx`); the defect was our float cast on write. Kill-switch = custom platform logic.
- TEST: `test_p2_03_live_trades_numeric.py` 8/8 + 32 regression (test_pg_trade_writer / test_kill_switch_pnl_units / test_single_writer_live_trades) = **40/40** via the manager+relay venv. Guards: param-arity (`test_writer_emits_matching_param_arity`), R1 Decimal-mix regression (`test_reader_no_decimal_float_mix_on_partial_dual_write`, both directions). daily_kill NUMERIC SUM validated read-only vs live (25.70 over closed rows).
- RESTART: migration one-off; writers/reader are per-container code. **DEPLOY ORDERING (non-negotiable, R2):** migration 003 FIRST → confirm `alembic_version=003_live_trades_numeric` → rebuild/restart the 003-aware manager (boot-gate `assert_alembic_at_head` forces manager+DB atomic) → roll SDK+bridge to EVERY strategy container (SDK writer is a per-container copy). NEVER deploy a NEW-column writer before 003. Rollback code+schema-atomic + symmetric.
- DRAIN/EVIDENCE: LIVE APPLY pending (operator-gated). Migration dry-run validated 2026-07-04 (BEGIN…ROLLBACK, drain-checked, lock_timeout): 3 ADDs + 8 backfills close every gap (109/74/109/75/8/196/187/187 → 0), clean scale-8, non-destructive. Live apply owes: drain-check + before/after `\d live_trades` into evidence.
- AUDIT: R1 (2 delegated, distinct lenses) → correctness NOT-CLEAN (2 HIGH: (1) Decimal×float TypeError in the reader shaper on partial-dual-write rows — raised out of fetch_*_trades, blanked the dashboard; (2) SECOND halt path daily_kill.py:108 bare-float) + MED (alembic multi-head vs shelved t-p2-05 003; migration lock_timeout) + LOW/dormant. deploy-lens GO-conditional (PROVED: realized-PnL/close path is migration-INDEPENDENT — key safety property; halt decision unchanged for every row state). ALL applied: (1) `_as_float` coercion, (2) daily_kill COALESCE, (3) lock_timeout. R2 (delegated, fresh) → GO: all 3 CONFIRMED-CLOSED (31-row raise-proof harness; 200k-trial decision-equivalence sim worst 2.8e-13 / 0 flips; migration proven all-or-nothing), NO third bare-float halt SUM exists, all money writers verified.
- UNKNOWNs / DOCUMENTED-DORMANT (operator-approved 2026-07-05; follow-up epic): 4 live_trades writers write a money float but NOT its `_num` companion — all INERT (no reader value-reads those `_num`; both halt SUMs COALESCE to the float these paths write): bridge `nui_bridge_actor.py:4765` (mark-price fallback, computed CASE), SDK `pg_trade_writer.py:718/764` (`ensure_open_row_completeness`), NS `entry_drift_warn.py:159` (WARNING-only text, not executed SQL), and (R2-found) `nui/manager/routers/trades.py:397` (operator-manual DP-29 reconcile-close). Reader NUMERIC-primary realized for 2 of 8 columns (entry_price/qty; other 6 display-only, floated). **Alembic multi-head:** this 003 + shelved `003_timestamp_convention` (t-p2-05) both off 002 — latent (t-p2-05 do-not-merge); on resume rebase t-p2-05's migration to 004.
