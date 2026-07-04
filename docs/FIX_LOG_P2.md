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

> NOTE: the T-P2-02a entry lives on branch `hardening/t-p2-02a-funding-idempotent` (PR #113); it merges ahead of / alongside this Wave 1 branch.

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
