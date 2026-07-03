# Session development log — 2026-06-21

**Recon DecodeError fix · Phase 15 3g re-prove · M-CL5 kill-switch flatten · live-checkout reconcile**

This document is a step-by-step record of the development process so it is not lost.
It is the authoritative narrative; the per-topic memory files
(`handover_phase15_3g_forceexit_fixes_2026_06_20.md`,
`project_dashboard_command_audit_2026_06_21.md`) carry the durable summaries.

Repos: **NT-V3** (`/home/neelesh/NT-V3`) · **NS** = Nautilus_Strategies (`/home/neelesh/Nautilus_Strategies`).
Discipline followed throughout: NT-V3 `CLAUDE.md` §1 (2×2 review) / §4 (deploy ceremony) /
§5 (anti-drift). All code work done in **temp worktrees off `origin/main`**; live checkouts not
disturbed until the explicit reconcile step.

---

## 0. Starting state

- 4 force_exit faults (3G-A/B/C/D) already FIXED + MERGED before this session (NS #52/#53, NTV3 #86/#87).
- The only open 3g item: a **batched live re-prove**, blocked because no strategy could restart —
  NT-core reconciliation died with `DecodeError(JSON is malformed: invalid character (byte 0))` on the
  Binance **testnet** `query_user_trades` / `query_all_orders` calls.
- Branch heads at start: NT-V3 main `258c17b`, NS main `7449d90`.

---

## 1. Recon DecodeError fix — the universal blocker  ✅ MERGED + DEPLOYED + LIVE-PROVEN

### 1.1 Confirm + root-cause (read-only)
- Confirmed S3 + S8 still hit the DecodeError on their most recent restarts (degraded; `on_start` never
  ran; health failing). The blocker persists.
- Root cause: `nautilus_core/nautilus_trader/adapters/binance/execution.py` `generate_fill_reports`
  (and `generate_order_status_reports`) guard the per-symbol query only with `except BinanceError`.
  A `msgspec.DecodeError` (empty/null testnet body → "byte 0") is **not** a `BinanceError`, so it
  escapes the per-symbol loop, propagates through the `asyncio.gather` in
  `live/execution_client.py` `generate_mass_status`, and aborts execution-state reconciliation for the
  **entire node**. Position reports succeed; only the fill/order report queries die.
- Deploy mechanism: `nautilus_core/` is vendored in-repo; the runner image builds it in `local` mode
  (`pip install /build/nautilus_core`), so a Python-only fix still needs a runner-image rebuild.

### 1.2 Fix (robust set, operator-approved: F1 + F3 + F2 + F6)
- **F1** — per-symbol `except msgspec.DecodeError → warn + continue` on **both** generators
  (`query_user_trades` in fill reports, `query_all_orders` in order reports), preserving good symbols'
  data.
- **F3** (root cause) — `generate_mass_status` startup gather now uses `return_exceptions=True` +
  coalesces a failed generator to an empty report set with an ERROR log; `CancelledError` re-raised.
  Brings startup recon in line with the continuous-recon loop (which already did this). Subsumes the
  transport/truncation concern (F5).
- 5 behavioral tests in
  `nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py`
  (proven to FAIL without the patch, PASS with it). 278 regression tests green; ruff clean.

### 1.3 2×2 review
- **R1 adversarial (delegated):** found CRITICAL **F1 scope-gap** (the order generator shares the same
  startup gather → would reproduce the abort) → fixed. Plus HIGH F2/F3, MED F4 (deferred), F5 (subsumed),
  LOW F6 (added test). Human checkpoint → operator chose the robust set.
- **R2 adversarial (delegated):** traced `execution_engine.py` and **proved** coalesced-empty reports do
  NOT cause spurious order-cancel / position-flatten (startup order/fill consumption is additive; startup
  position consumption is self-healed by a fresh per-instrument venue re-query that fails closed).
  Zero new CRIT/HIGH → merge-ready. 3 LOW (R2-1 test assertion strengthened; R2-2/R2-3 deferred).

### 1.4 Merge + deploy
- **NT-V3 PR #89** merged → main `258c17b → 8bf52f3`.
- Deploy ceremony: forensic capture to `docs/sys_docs/_forensics/2026-06-21/` →
  `git checkout origin/main -- <the 2 source files>` into the live checkout →
  `docker build` runner image (local mode, recompiled `nautilus_core`) → verified the fix is baked in →
  sequential `scripts/fleet-restart.sh --recreate --rate-aware` per container.
- New runner image: `74e8028eb53b`.

### 1.5 Live proof
- **S8 restart:** every symbol's testnet `userTrades`/`allOrders` returned byte-0 (pre-fix the FIRST one
  aborted everything). Now F1 logged per-symbol WARNINGs ("Skipping fill/order reports for <sym> …
  continuing reconciliation"); **"Startup reconciliation completed"**; `on_start` ran (537 symbols
  subscribed); TradingNode RUNNING; **9 positions preserved**. (F1 caught everything at the symbol level
  so the F3 gather-backstop wasn't even exercised — defense in depth.)
- **S3** recovered identically. Then S4/S5/S6(at-v11)/S11(ns4dca) rolled onto the new image, all healthy.
- Result: **all 6 strategies on `74e8028eb53b`, healthy; fleet restart-safe against the testnet byte-0.**

---

## 2. Phase 15 3g re-prove — 🔶 PARTIAL (degraded-testnet limited)

Operator chose "re-prove C+D now, plan reconcile for A+B."

- Injected `CLOSE_POSITION` on S8 BCH (live_trades.id=3) via the real ingress
  (`enqueue_durable_command`).
- **Proven live:**
  - force_exit lifecycle end-to-end: enqueue → bridge claim → publish `commands.exec` →
    tagged `MARKET SELL reduce_only [cmd:3]` → "projection owns completion".
  - **3G-D position-id-scoping safety:** with 10 adopted protective orders in cache, 3G-D **refused** to
    cancel each one ("no cache position_id — cannot prove it belongs to the target") — the R1-added
    sibling-strip protection working live.
  - **No false-completion:** the close was DENIED, so the command did NOT complete; the 3f reaper swept
    it to `failed`/`manual_action_required` after 300s (M-CL2 "false-success impossible" holds).
- **Blocked:** the reduce-only close was DENIED — *"Reduce only order would increase position
  PositionId('S8-ELLIOT-BCHUSDT-PERP-1-LONG')"*. Cause: the degraded byte-0 recon adopted positions under
  the **venue** namespace (`BCHUSDT-PERP.BINANCE-LONG`) while force_exit targets the **strategy**
  namespace (from `live_trades.nt_position_id`) → mismatch → strategy-namespace position reads flat →
  reduce_only denied. **This is a degraded-recon artifact, NOT a 3G regression** (the namespace linchpin
  holds in healthy operation; the original 3g machinery proof closed FLAT cleanly).
- BCH left **open + safe + still protected** (3G-D didn't strip its stop). 3G-C status-writeback could
  not be exercised (no PositionClosed). Clean 3G-C / full-3G-D re-prove needs a fresh strategy-opened
  position or healthy testnet recon → folds into the reconcile.
- Minor finding: the 3f reaper mislabels a denied-close as `no_consumer` though the strategy DID consume
  it — accurate outcome, slightly wrong diagnosis.

---

## 3. M-CL5 — kill-switch now flattens (dashboard-audit F-KILL-1, CRITICAL)  ✅ MERGED

### 3.1 Pre-fix analysis
- Frontend already correct: `killSwitch(mode)` POSTs `{mode:"halt"|"halt_flat"}` (`nt_data.js`); banner
  "Flat now" + picker both route there. **Bug is backend-only:** `kill_switch_atomic` took no body →
  dropped `mode` → only ever HALTED, never closed positions.
- CLOSE_ALL ingress exists + is deployed: `enqueue_durable_command(sid,"CLOSE_ALL",…)` → force_exit
  lifecycle.
- **Decisive RiskEngine fact** (`risk/engine.pyx` `_execution_gateway`): **HALTED denies ALL submits**
  incl. the reduce-only close; **REDUCING** blocks exposure-increasing entries but **allows** reduce-only.
  So halt_flat must use REDUCING, not HALTED-then-close.

### 3.2 Design (operator chose Option C, after a NT-core-compat / NUI-wiring / existing-component audit)
- `halt` → set_risk_state HALTED per strategy (unchanged).
- `halt_flat` → set_risk_state **REDUCING** + **CLOSE_ALL** per strategy (force_exit lifecycle). Ends
  REDUCING; operator issues a plain Halt once flat (`next_step` hint). Fail-safe: unknown mode never
  flattens.

### 3.3 2×2 review (a genuine 3-round adversarial arc)
- **R1 (delegated):** HIGH **cross-consumer race** — `set_risk_state` (SDK daemon thread) and `CLOSE_ALL`
  (lifecycle bridge thread) have no ordering, so an already-HALTED strategy could submit the close before
  REDUCING lands → denied → silent flatten failure. Operator chose the **robust fix**: a new SDK
  `ensure_reducible_for_force_exit()` called by `command_lifecycle._execute_force_exit` on the submitting
  thread right before the close (ordered → race eliminated; also fixes force_exit-on-HALTED).
- **R2 (delegated):** HIGH **R2-F1** — the ensure-state ran for EVERY force_exit, so a regular operator
  CLOSE_POSITION on an autonomously-halted strategy would un-HALT the whole strategy. Operator chose to
  **gate it on a kill-switch payload flag**. MED **R2-F2** (dual cross-thread `set_trading_state` writer)
  **deferred** with rationale (idempotent; pre-existing cross-thread msgbus). Plus LOW F11 (test name
  overclaim, fixed) and the pre-existing F9 audit arg-swap (deferred).
- **R3 (delegated):** MERGE-READY, zero new CRIT/HIGH. MED **R3-F1** — the generic `submit_command`
  ingress could forge the flag via raw payload. Operator chose to **harden now**: made `ensure_reducible`
  an explicit **kwarg** on `enqueue_durable_command` that **strips** any caller-supplied payload flag, so
  only the kill-switch call site can set it. LOW attack-5 → `is True` gate.
- 3-cycle review cap respected; every CRIT/HIGH went through the §1 human checkpoint.

### 3.4 Layers changed + merge
- NT-V3: `nui/manager/commands.py` (kwarg + strip), `routers/strategies_2.py` (endpoint reads mode),
  `nui/sdk/client.py` (`ensure_reducible_for_force_exit`), `static/v3/data/nt_data.js` (toast),
  docs (OPERATOR_GUIDE §5.1 + dev_plan/15). 15 gates.
- NS: `strategies/shared/command_lifecycle.py` (gated ensure-state call). 51 force_exit/lifecycle gates.
- Cross-repo atomic: **NS PR #54** (`acd1db9`) + **NT-V3 PR #90** (`94f9a90`), merged together.
- **Not yet deployed** — rides the reconcile-to-main redeploy (the manager image is baked).

### 3.5 Deferred M-CL5 follow-ups
- R2-F2: serialize trading-state writes onto one loop.
- Legacy NS bridge `kill_switch` branch (cancels orders, never closes): verify-dead + remove (NOT
  triggered by the new endpoint).
- R1-F9: pre-existing audit `source`/`actor` arg swap in the kill-switch audit row.

---

## 4. Live-checkout reconcile — IN PROGRESS

The 3G-A/B re-prove + the M-CL5 deploy both need the merged code on the live fleet, but the live
checkouts are **stale + carry large uncommitted divergent work** (discovered during analysis — this is
NOT a simple "behind main" catch-up):

- **NT-V3 live checkout** = branch `b007-s8-elliot-5m-parity`, **27 behind main, 0 ahead**, with
  uncommitted work that diverges from main: `nui/manager/routers/admin.py` +147, `notifications.py` +54,
  `reports.py` +62, `background.py` +23, build-provenance tooling (`runner/Dockerfile`/`scripts/start.sh`/
  `docker-compose.yml`), docs, test files, + the recon fix already on main.
- **NS live checkout** = branch `phase-15-command-lifecycle`, **24 behind main, 0 ahead**, with
  substantial uncommitted strategy work: `S8/ElliotV5HO_5m_NT.py` +297/-52, `S4/RalliV1_NT.py` +193/-19,
  `S3/MacheteV8b_NT.py` +185/-23, `run.py` +121/-1, `nui_bridge_actor.py` +24/-53, S1 +33, configs, many
  untracked `*_ARCHITECTURE.md` + new test dirs.

**A blind `git checkout main` would destroy this work and regress the running strategies.** Operator
chose: **triage / preserve first, then catch up.**

### 4.1 Step done — preserve (one commit + push per repo)
- NT-V3 `b007-s8-elliot-5m-parity`: snapshot commit **`4f630b4`** → pushed to origin (new remote branch).
- NS `phase-15-command-lifecycle`: snapshot commit **`9a1540b`** → pushed to origin
  (`ef912dd..9a1540b`).
- These commits change **no runtime behaviour** — they only record the working tree the bind-mounts
  already serve. The uncommitted-work data-loss risk is now eliminated.

### 4.2 Step done — catch-up merge (merge origin/main into the preserved branches)
- **NT-V3 `b007-s8-elliot-5m-parity` — ✅ CAUGHT UP.** `git merge origin/main` had a **single** conflict
  (`dev_plan/15`: the progress banner + §11, where both the live §11 edit and main's M-CL5 update
  touched it) → resolved to main's authoritative version (M-CL5 ✅, 3g RESOLUTION). Everything else
  auto-merged (admin.py/notifications/reports live work preserved; recon + M-CL5 from main). Merged
  manager + SDK files `py_compile` clean. Merge commit **`203a98e`** → pushed. **b007 = 0 behind main,
  3 ahead** (snapshot + doc + merge). The live NT-V3 checkout now contains main + all live work.
- **NS `phase-15-command-lifecycle` — ⛔ CATCH-UP BLOCKED (operator-informed resolution needed).**
  `git merge origin/main` produced **5 conflicts**, including **large content conflicts in live strategy
  code** that cannot be safely auto-resolved:
  - `S8/ElliotV5HO_5m_NT.py` — 6 hunks incl. **108- and 81-line** live blocks overlapping main's changes.
  - `S3/MacheteV8b_NT.py` — 5 hunks incl. **105- and 81-line** live blocks overlapping main's changes.
  - `S4/strategy_config.yaml` — 1 small hunk.
  - `S2`/`S7` `*_ARCHITECTURE.md` — file-location conflicts (main **retired** S2/S7 → `retired/…`).
  - The 100+ line strategy-logic hunks need *operator knowledge of what the uncommitted S8/S3 work was
    for* (a wrong resolution breaks live trading), so the merge was **aborted** — NS restored to the
    clean snapshot `9a1540b` (24 behind main, 1 ahead, pushed). **No data lost; nothing broken.**

### 4.2b NS strategy reconcile = a TWO-WAY MERGE (cross-checked 2026-06-21) — port-spec

The "uncommitted live strategy work" is NOT just a superseded migration subset. Cross-check verdict:
- **Mixin architecture (S8/S3/S4): main is latest** — BP-003 forwarder-mixins + BP-004 + audit fixes
  (2026-06-20). The live `.py` is the *pre-BP-003 explicit-shims* form (those shims are superseded —
  DROP them; main provides the surfaces via `strategies/shared/services/forwarders.py`).
- **BUT the live work carries REAL forward fixes main never received** (proven: the kept live test
  `test_pg_preload_contract.py` FAILS against main). These must be **ported onto main's BP-003 `.py`**
  as proper PRs (operator decision 2026-06-21), then the live checkout catches up cleanly.

**S8 port-spec (forward fixes to apply onto `origin/main` S8 `ElliotV5HO_5m_NT.py`):**
1. **Hedging position id** — `_open_position` must `build_hedging_position_id(prefix, …, PositionSide.LONG)`
   and `submit_order(order, position_id=pid)` (import `build_hedging_position_id`). Main currently does
   `submit_order(order)` (no pid) → opens under the **venue** namespace; the strategy namespace
   (`S8-ELLIOT-…`) is what `live_trades.nt_position_id` carries and what force_exit targets — **this is
   almost certainly the same namespace mismatch that blocked the 3g force_exit re-prove.** HIGH priority.
2. **PG-primary preload restructure** — adopt `preload_indicators_from_pg` ("PG marketdata DSN required
   for live preload" / "preload complete from PG") as the live/paper path; demote SQLite to
   point-in-time only (`_load_first_bar_ts_from_sqlite`, gated on `preload_end_ts_ns and db_path`).
   Main still uses the old `if self.cfg.db_path: self._preload_from_db()` path.
3. **Config** — `db_path: ""` + `pg_marketdata_dsn: ""` (already auto-kept from live in the merge).
- **Validation oracle:** `strategies/S8/…/tests/test_pg_preload_contract.py` (kept; currently 3 fail vs
  main) must PASS once the fixes are ported. `test_gates.py` (S4) already passes vs main.

**S3/S4 port-spec:** still need their own forward-fix inventory (same method: live-vs-main behavioral
diff, classify superseded-shim vs forward-fix). S3 has no `build_hedging_position_id` (not hedge-mode).

**Resolution recipe (per strategy):** worktree off `origin/main` → start from main's `.py` (BP-003) →
re-apply the forward fixes above → kept tests green → §1 2×2 → PR to main. THEN the NS `phase-15`
catch-up merge resolves `.py` cleanly to the new main (no behavioural loss), keeping the new
architecture docs + tests, S2/S7 docs → `retired/`. Worktree for the port: `/tmp/ns-port` (off
`origin/main acd1db9`).

### 4.2c S8 port DONE + NS catch-up COMPLETE (2026-06-21)
- **S8 port merged: NS PR #55** (`c64eef3`). Ported the two live forward fixes onto main's
  BP-003 S8 (hedging-pid in `_open_position` + PG-primary preload incl. `_marketdata_dsn`).
  Full §1 2×2: **R1 found CRITICAL C1** — the port brought the `_marketdata_dsn()` calls but
  not the method def → `on_start` crash (the source-inspection contract tests passed against
  the broken code) → fixed by porting the method; R2 verified C1 complete + the whole port
  clean vs NT-core → merge-ready. Dispositions: H1 fail-loud preload KEPT (faithful-to-live),
  M1 `_entry_sequence` no-restart-recovery DEFERRED (faithful-to-live; follow-up = S6
  `recover_max_position_id_seq` pattern), N2-3 add a behavioral on_start test (follow-up).
- **S3/S4 needed NO port** — cross-checked: main already carries their forward fixes (S4
  hedging-pid + PG-preload present on both; S3 not hedge-mode; S4 `_open_position` identical
  live==main; no S3 config divergence). The live-only S3/S4 lines were ENTIRELY the superseded
  explicit-mixin shims (`_sl_*`/`_daily_pnl_kill_*`/metadata shims) that BP-003 forwarder
  mixins replace → take-main, no forward fix lost.
- **NS catch-up merged: `phase-15` `29e2f06`, 0 behind main, 2 ahead** (snapshot + merge). All
  strategy `.py` → main; new architecture docs (S3/S4/S8) + tests kept; S2/S7 docs → `retired/`;
  S8 config `db_path:""` (PG-primary). py_compile clean. Pushed.
- **Both live checkouts now caught up to main:** NT-V3 `b007` `7574925` (0 behind) + NS
  `phase-15` `29e2f06` (0 behind). RECONCILE COMPLETE.

### 4.2d UNIVERSAL force_exit namespace fix — spec (NT-core compat audit, 2026-06-21)

NT-core audit (agent) verdict: the reconciled fleet is **NT-core-compatible + safe to redeploy**
(no API drift, clean boot, HEDGING+claims config correct, nautilus_core consistent). BUT the
redeploy does **not** fully fix 3g force_exit: NT-core re-adopts positions under the **venue**
PositionId across a restart (in-memory cache, no persistence; `external_order_claims` re-tags
`strategy_id` not `position_id`), while `live_trades.nt_position_id` keeps the original
strategy-namespace id → force_exit (which trusts the stored id) is denied ("reduce only would
increase position"). **Right after any restart EVERY open position is in this broken state.**
The S8 hedging-pid port fixes only NEW in-session opens. This is a **systemwide** gap (every
futures strategy, current + future), to be fixed **universally** (operator directive 2026-06-21).

**Universal fix = make force_exit CACHE-AUTHORITATIVE** (the NT cache is the live truth for
position ids; `live_trades.nt_position_id` is only the *open-time* id and can go stale on
re-adoption). Implement a shared SDK helper and use it everywhere a force_exit/reduce keys off
a stored position id:
- **`nui/sdk/client.py` `_resolve_live_cache_position_id(instrument_id, closing_side, stored_id)`**
  — for FUTURES (`-PERP`), return the open cache position id for `strategy_id=actor.id` +
  `instrument_id` whose `side` matches the close (`SELL`→LONG, `BUY`→SHORT); else fall back to
  `stored_id`. SPOT always keeps `stored_id` (NT cache mis-models spot side — entry SELLs read
  SHORT; see the existing `is_spot` guard).
- Apply at **`_submit_close_via_pg:2286`** (the single shared close-submit both `close_position`
  and `close_all_positions` route through) so the close submits under the LIVE id.
- Apply in **`resolve_force_exit_targets`** (SDK) + **`hard_floor_stop.resolve_force_exit_target_position_ids`**
  (NS) so `nui_commands.target_position_ids`, the 3G-D protective-order cancel
  (`cache.position_id(coid)` match), and the projection-completion (position-flat event carries
  the cache id) all align on the live cache id.
- Cross-repo atomic (NT-V3 SDK + NS hard_floor). Full §1 2×2. Behavioural test: a close whose
  `live_trades.nt_position_id` differs from the cache id submits under the cache id (futures) and
  keeps the stored id (spot).
- **Re-prove note:** after this fix + redeploy, force_exit works on BOTH new and re-adopted
  positions. Until then, a re-prove only passes on a fresh post-restart open.

### 4.2e UNIVERSAL force_exit namespace fix — IMPLEMENTED + 2×2-CLEAN + PR'd (2026-06-21)

The §4.2d spec is now built. **Cross-repo atomic PRs OPEN (not yet merged): NT-V3 #91
(`fix/universal-forceexit-cache-id`) + NS #56 (`fix/universal-forceexit-cache-id-ns`).** Work done in
temp worktrees off `origin/main` (`/tmp/ntv3-fe`, `/tmp/ns-fe`).

**Implementation (NT-V3 SDK-only logic; NS = test-only):**
- `nui/sdk/client.py` `_resolve_live_cache_position_id(instrument_id, closing_side, stored_id)` — FUTURES
  (`-PERP`) only: returns the OPEN cache position id for `strategy_id=actor.id` whose instrument + side
  match the close (`SELL`→LONG, `BUY`→SHORT). SPOT keeps `stored_id`. Falls back to `stored_id` on
  no-actor / NT-import-fail / not-reconciled / 0-or-ambiguous match; an in-session open where the stored
  id is STILL in the cache short-circuits to it (exact-match no-op). Adapter
  `_resolve_target_cache_position_id(instrument_id, pos_dir, stored_id)` translates `pos_dir` (1=LONG/-1=
  SHORT) → closing side.
- Wired at the TWO SDK touchpoints both close paths route through: **`_submit_close_via_pg`** (resolve
  right before `actor.submit_order(order, position_id=…)`) + **`resolve_force_exit_targets`** single +
  `'all'` (the `'all'` SELECT now carries `pos_dir`; resolves the instrument via
  `_resolve_cached_instrument_id(symbol)` per row). Targets are now the cache ids so they match the
  PositionClosed event id in `command_projection.project_position_event` AND the 3G-D protective cancel's
  `cache.position_id(coid)`. **3G-B disambiguation preserved** (matched-closed→[], no-row→ValueError,
  open-no-pid→RuntimeError, DB-error→propagate).
- **Touchpoint 4 (NS `hard_floor.resolve_force_exit_target_position_ids`) = confirmed UNNECESSARY:** it is
  a pure delegate to `nui_client.resolve_force_exit_targets`, and the wiring force_exit handler submits via
  `submit_force_exit`→`close_position`→`_submit_close_via_pg` — so both SDK fixes propagate to NS with no
  logic change. The NS PR adds only a **contract test** locking the delegation (CLAUDE.md §5 rule 10).
- Tests: 13 new behavioural gates `tests/test_sdk_force_exit_cache_authoritative.py` (futures→cache id,
  spot→stored id, in-session no-op, no/ambiguous-match fallback, side mapping, opposite-side ignored,
  no-actor, single+all+spot resolve, submit-under-cache-id) + 2 adapted lifecycle-helper tests + the NS
  contract test. All force_exit/lifecycle suites green.

**§1 2×2 — both rounds MERGE-READY, 0 CRIT / 0 HIGH.** R1 + R2 delegated adversarial (independent
agents). R2 distrusted R1 and traced the submit↔target↔projection↔3G-D chain through the REAL
`nui_bridge_actor.py:1424` (PositionClosed carries the venue id) + `command_projection.py:403/510` (exact
`= ANY(target_position_ids)` match) code → proved **X==Y** (close submits under, targets hold, projection
completes against the SAME venue PositionId). LOW residuals: F2 pre-existing multi-instrument
(BTCUSDT/BTCUSDC, spot/perp) ambiguity in `_resolve_cached_instrument_id` — non-divergent (submit + target
call it identically); R2-2/R2-3 fail-preserving (close-all-instrument-absent and pre-re-tag windows fall
back to the stored id → denied/skipped close → manual_action, never a false-completion). The human
checkpoint dispositioned all LOWs defer/accept; operator approved commit+push+PRs + walk-through redeploy.

### 4.3 Remaining
- **NS catch-up:** resolve the S8/S3/S4 strategy conflicts with operator input on the intent of the
  uncommitted strategy work (was it deliberate live tuning? does it supersede / get superseded by main's
  changes?), move the S2/S7 architecture docs to `retired/`, then merge + push.
- **Redeploy:** once both checkouts are on main+work, rebuild the manager image (3G-A + M-CL5) + the
  runner image, sequential fleet redeploy, then the clean re-prove of 3G-A/B/C/D + the kill-switch
  flatten against true-main.

---

## 5. Branch / commit ledger (this session)

| Repo | Item | Result |
|---|---|---|
| NT-V3 | recon fix | PR #89 → main `8bf52f3`; runner image `74e8028eb53b` deployed fleet-wide |
| NT-V3 | M-CL5 (manager/SDK/frontend/docs) | PR #90 → main `94f9a90` |
| NS | M-CL5 (force_exit ensure-state) | PR #54 → main `acd1db9` |
| NT-V3 | live-checkout snapshot | `b007-s8-elliot-5m-parity` `4f630b4` (pushed) |
| NS | live-checkout snapshot | `phase-15-command-lifecycle` `9a1540b` (pushed) |

## 6. Open / deferred items
- **Reconcile catch-up + redeploy** (§4.2) — then clean re-prove of 3G-A/B/C/D + kill-switch flatten.
- 3G-C / full-3G-D live re-prove (needs healthy recon or a fresh strategy-opened position).
- Recon follow-ups: F4 decode-layer guard (~72 sites), R2-2 `query_open_orders` open_only gap, R2-3 log
  attribution.
- M-CL5 follow-ups: R2-F2, legacy bridge kill_switch branch removal, R1-F9.
- Dashboard-audit remaining: modify_stop/cancel_order dead-UI (HIGH), reduce_position off-loop (M-CL4, MED).
