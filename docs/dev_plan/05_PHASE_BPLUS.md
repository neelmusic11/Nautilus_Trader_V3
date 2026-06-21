# Phase B+ — Ergonomic Polish (lifecycle CLI · SDK helpers · deprecation · dev)

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** BLOCKED — gated behind at least one proven composed-service migration (B-006).
- **Milestone:** M6.
- **Depends on:** B-006 (`04_…`); BP-002 additionally depends on F-003 atomic commands (`09_…`).
- **Locked decisions in force:** LD-B+1…LD-B+4 (carried below); rule 5 (no abstraction before deletion — BP-003 SDK helpers only from repeated code removed during B-006); rule 1 (Done = artifact).
- **Definition of Done (phase):** §6.6 acceptance below with artifacts. BP-001 read-only `status/logs` output matches manager/Docker/runtime; BP-002 mutating verbs prove exactly-once via duplicate-consumer/idempotency tests (after F-003); BP-003 helpers net-delete strategy code; BP-004 `NT004` lint blocks new v1 imports while live code still runs; BP-005 `ntv3 dev` has isolated smoke and does not touch live.
- **Kill criterion:** if a proposed SDK helper does not produce net deletion (rule 5), reject it — do not ship abstraction-before-deletion.
- **Per-item loop:** 8-step + 2×2 review + human checkpoint.

## Items (status in 00_INDEX dashboard)
BP-001 read-only lifecycle CLI · BP-002 mutating verbs (after F-003) · BP-003/CR-001 SDK helpers · BP-004 deprecation/NT004 · BP-005 ntv3 dev.

---

## Carried verbatim from canonical master — Phase B+ LD ledger (§3.4); PART 3 Phase-B+ table + per-item detail (BP-001…BP-005); Phase B+ spec (§6, B+.1–B+.4 + acceptance)

### 3.4 Phase B+ — Ergonomic polish (LD-B+1 … LD-B+4)

Derived from `08_phase_b_endpoint_analysis.md §6`. Each item is built on top of Phase B's composed services + CLI MVP + Settings singleton; **no new SDK, bridge, or manager** is introduced. Each is opt-in and per-PR-revertable.

- **LD-B+1 (Extend `ntv3` CLI to full lifecycle):** Add `restart`, `pause`, `resume`, `logs`, `force-exit`, `status` verbs to the `ntv3 strategy` family. CLI becomes the unified operator surface (matches LD-4 north star). ~4–5 dev-days.
- **LD-B+2 (SDK helpers to reduce strategy class boilerplate):** Add `nautilus_sdk.helpers.{lifecycle,gates,risk}` thin wrappers around Phase B's composed services. Strategy class shrinks from ~1,500–2,000 LoC to ~700–900 LoC. **Not** a new SDK — just convenience modules; helpers are opt-in (1–2 strategies refactored as PoC). ~5 dev-days.
- **LD-B+3 (Mark v1 APIs `@deprecated` without removal):** Forward-compat warnings on v1 imports; CI lint `NT004` flags new code adding v1 imports. **No hard removal** — that would be Phase C scope. ~1 dev-day.
- **LD-B+4 (`ntv3 dev <strategy>` simulated market + hot-reload):** Local-dev experience as defined in LD-35, built against Phase B's composed services without a new SDK. Adds a synthetic feed and hot-reload on `signal.py` edits. ~2–3 dev-days.

**Phase B+ rationale.** Per `08_phase_b_endpoint_analysis.md §6`, B+ captures ~70–80% of Phase C's developer-ergonomics benefit at ~15% of C's cost (12–14 dev-days vs C's 80) and ~0% of C's risk (no new SDK, bridge, manager, or LegacyStrategyAdapter — the four highest-risk surfaces of C). The trade-offs vs C: strategy class stays at ~700–900 LoC instead of ~200–500 (still a 2× reduction from B's 1,500–2,000); the v1 SDK/manager/bridge remain in production; the +290 hr/yr long-term maintenance windfall of C is NOT captured. The user's stated constraint "most stable and robust without complete redesign" makes B+ the right endpoint.



<!-- ───────── carried section ───────── -->

### Phase B+

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| BP-001 | Read-only lifecycle CLI | Not started | Must use existing status sources; no command execution. |
| BP-002 | Mutating lifecycle CLI | Blocked | Requires F-003 command atomicity and idempotency. |
| BP-003 | SDK helpers | Blocked | Derive only from repeated code discovered during B-006. |
| BP-004 | Deprecation warnings/NT004 | Blocked | Only after v2 composed-service path exists. |
| BP-005 | `ntv3 dev` | Deferred | After CLI and first migration stable. |



<!-- ───────── carried section ───────── -->

### BP-001 - Read-Only Lifecycle CLI

Nautilus cross-check: Read-only CLI should not call strategy methods directly. It should read existing manager/Docker/runtime status. Avoid a new lifecycle manager.

Implementation instruction: add `status` and `logs` first after RC-003 and health model. Tests compare CLI output to known manager/Docker fixtures.

### BP-002 - Mutating Lifecycle CLI

Blocked by F-003. After command bus is atomic, implement one mutating verb at a time. Each verb must write an idempotent command row with `op_id`, show status, and validate execution exactly once. `force-exit` requires extra Nautilus/order-state validation and operator checkpoint.

### BP-003 / CR-001 - SDK Helpers

Blocked by B-006. Helpers must be extracted from repeated code found during S6 migration. The acceptance rule is net deletion plus clearer call path. Reject helpers that simply wrap one function call or hide Nautilus semantics.

### BP-004 - Deprecation Warnings and `NT004`

Blocked by v2 path. Add warnings to old mixin imports and CI lint preventing new imports only after a replacement exists. Existing live code must still run until migrations complete.

### BP-005 - `ntv3 dev`

Deferred. Build only after CLI status/logs and one migrated strategy are stable. It must use a synthetic feed or Nautilus-supported local backtest/development path, not live services.



<!-- ───────── carried section ───────── -->

## 6. Phase B+ — Ergonomic polish (~12–14 dev-days; ~3–4 calendar weeks at shared FTE)

**B+ invariant.** Built on top of Phase B's composed services + CLI MVP + Settings singleton. Does NOT introduce a new SDK, new bridge, or new manager. Does NOT migrate strategies onto a new contract. Adds CLI ergonomics + thin SDK helpers + deprecation warnings + local-dev tooling. Every item is opt-in and per-PR-revertable.

**Phase B+ entry tag:** `v0.B` (Phase B complete, signed off).
**Phase B+ exit tag:** `v0.B+`.

### 6.1 Phase B+.1 — Extend ntv3 CLI to full lifecycle (LD-B+1; 4-5 dev-days)

Per `08_phase_b_endpoint_analysis.md §6` B+.1: extends `ntv3 strategy` from B's `{new,validate,deploy}` to the full operator lifecycle. CLI becomes the unified operator surface (matches LD-4 north star) without rewriting the manager.

- **Files touched:**
  - `ntv3/cli/strategy.py` — extend Phase B's `{new,validate,deploy}` with `{restart,pause,resume,logs,force-exit,status}` (~6 new verbs).
  - `tests/test_ntv3_cli_lifecycle.py` (new) — covers each verb against a demo container.
- **Per-verb behavior:**
  - `ntv3 strategy restart <alias>` → POST to `/api/v1/strategies/<alias>/restart` (existing manager endpoint from A4.T5 shim).
  - `ntv3 strategy pause <alias>` → writes a `pause` row to `nui_commands`; bridge dispatches to strategy SDK.
  - `ntv3 strategy resume <alias>` → mirror of pause.
  - `ntv3 strategy logs <alias> [--follow]` → tails `logs/<alias>/strategy.log` (or via manager SSE endpoint).
  - `ntv3 strategy force-exit <alias> <symbol>` → writes `force_exit` row to `nui_commands` (existing path post-A4.T3).
  - `ntv3 strategy status <alias>` → reads manager `/api/v1/strategies/<alias>/status` (dashboard's main "health" payload).
- **Acceptance assertion:** `ntv3 strategy restart s99-demo` restarts the container via the existing manager API; `ntv3 strategy logs s99-demo --follow` tails the strategy log; `ntv3 strategy force-exit s99-demo BTCUSDT` issues the force-exit through the bridge. All 9 verbs (3 from B + 6 from B+) are tested in `tests/test_ntv3_cli_lifecycle.py`.
  > **BP-002 implementation note (2026-06-19 operator checkpoint).** The force-exit flag surface was changed from the positional `force-exit <alias> <symbol>` above to `force-exit <alias> --all | --tradeid <N> [--symbol]`, to stay faithful to the actual manager endpoint primitives (`tradeid="all"` → CLOSE_ALL; integer `tradeid` → CLOSE_POSITION — there is no symbol→tradeid resolver). `--tradeid all` is rejected and close-all requires typing `CLOSE-ALL` (live-money scope gate). The verbs wire through the Phase 15 `enqueue_command` ingress (the obsolete `op_id` design is dead). `logs`/`status` shipped in BP-001; `restart`/`pause`/`resume`/`force-exit` in BP-002.
- **Rollback note (LD-31):** Each CLI verb is a thin wrapper around an existing manager API endpoint or `nui_commands` producer. Reverting any verb's PR doesn't touch the manager or bridge.
- **Doc update (LD-37):** `OPERATOR_GUIDE.md v2.1` updates to reference CLI verbs alongside dashboard. CLI becomes primary for lifecycle ops; dashboard remains primary for ongoing observation.
- **Cross-cutting (IMP-2):** `ntv3 strategy deploy --env live` and `ntv3 strategy force-exit` require `production_operator` role per CLI auth model; other verbs (`logs`, `status`) require no role.

### 6.2 Phase B+.2 — SDK helpers to reduce strategy boilerplate (LD-B+2; 5 dev-days)

Per `08_phase_b_endpoint_analysis.md §6` B+.2: thin convenience modules wrapping Phase B's composed services. Strategy class shrinks from ~1,500-2,000 LoC to ~700-900 LoC on refactored strategies. **Not a new SDK — opt-in helpers only.**

> **BP-003 implementation note (2026-06-20 — evidence-driven reshape, operator-ratified).** The three specced helpers below (`lifecycle` / `gates` / `risk`) were measured against the actual repeated code in the 6 composed-service migrations (S3/S4/S5/S6/S8/S11). Result, per the §6 kill criterion (reject any helper that doesn't net-delete):
> - **`gates` (`gate_chain`) — REJECTED.** The G2/REG-V11/G-VWAP family is already centralized in `sl_gate_mixin._sl_entry_blocked`; `shared/gates.py`'s `GateStack` was dead code (0 importers). Core G1/G9/RC1 is bespoke per-strategy. Net deletion ≈ 0. **The real "gates" win was deleting the 506-line dead `gates.py`** (done).
> - **`lifecycle` — REJECTED (as specced).** The Phase-15 install is already a one-liner; the NUI bootstrap has two incompatible paths (S3/4/5/8 vs S6/11). Wrapping a one-call helper net-deletes nothing.
> - **`risk` (standalone) — folded.** The SL-gate/daily-kill shims are trivial one-line forwarders on only 4/6 strategies.
>
> The actual net-deletion payload is a **service-binding forwarder mixin** set in `strategies/shared/services/forwarders.py`: `PositionMetadataForwarder` (24-member metadata surface, all 6), `OrderEventLogForwarder` (12 uniformly-thin order-event handlers, all 6), `RiskGateForwarder` (SL-gate + daily-kill, the 4-subset). These relocate the per-strategy copy-pasted shim blocks (~370–420 LoC across the 6) into shared mixins that forward to the composed services — bindings, NOT behaviour mixins (opposite of the deprecated v1 mixins BP-004 fences off).
>
> **PoC (DONE 2026-06-20):** S5 + S11 converted, LD-22 parity green, 37 forwarder unit tests, MRO gate updated in lockstep (NS `test_mixin_mro.py` + `MIXIN_ORDER.md`), `gates.py` deleted, authoring guide → v2.1. 2×2 clean. Post-PoC refinement: `on_order_denied` moved OUT of the forwarder (S4/S6 customize it → would double-log, undetectable by the trade-only parity harness) — denied is now always strategy-local (the forwarder covers the 11 uniformly-thin events: 9 info + cancel_rejected + modify_rejected).
> **Rollout (DONE 2026-06-20):** S3/S4/S6/S8 converted onto the forwarders (NS `ef8a70d`), each LD-22 parity-proven byte-identical. Per-strategy extras kept local: S3/S8 `_sl_observe_close` + thin denied; S4 `_today_baseline_equity` + custom denied; S6 (2-service, no RiskGate) custom shadow-denied. −578 net rollout lines; **all 6 composed-service strategies now on the forwarders.** 2×2 clean (R1 two delegated lenses + R2 fresh-eyes: 0 CRITICAL/HIGH; exactly-once logging for all 16 events verified per strategy). Realized BP-003 tally: ~+280 forwarders module vs ~−1100 strategy shim lines + −506 dead gates.py.
> **Demo template (DONE 2026-06-20):** the `demo_strategy` scaffold (`DemoStrategy_NT.py`) + the parity-fixture mirror (`tests/migration/_demo_parity_strategy.py`) are migrated 4-mixin→composed-service + forwarders, so `ntv3 strategy new` emits forwarder-based code. v1-vs-v2 LD-22 gate `test_demo_forwarder_parity.py` (byte-identical) + frozen `_demo_parity_strategy_v1_frozen.py`; scaffold validated via import/MRO/scaffold-gen. **BP-004 is now unblocked** (no fleet code imports the v1 mixins except the frozen reference).
> **Kill-criterion (F1, operator-ratified waiver):** net deletion measured across the in-flight fleet conversion — now REALIZED (PoC + rollout net-delete ~−1100 strategy lines + −506 dead gates.py for the ~280-line shared module).

- **Files touched:**
  - `nautilus_sdk/helpers/lifecycle.py` (new) — wraps `LifecycleService` from Phase B; exposes `on_start`, `on_stop`, `on_dispose` decorators.
  - `nautilus_sdk/helpers/gates.py` (new) — wraps gate composition (G1/G7/G9/REG-V11/G-VWAP family); exposes `gate_chain(*gates)` for declarative composition.
  - `nautilus_sdk/helpers/risk.py` (new) — wraps risk envelope (DailyPnLKill, SL gate, position sizing); exposes `risk_envelope(**kwargs)` factory.
  - Refactor of 1-2 strategy classes (e.g. S6 AT-V11, S2 ZvwapStrategy) to use the helpers as a proof-of-concept (per LD-21 ordering — lowest-failure first).
- **Acceptance assertion:** Refactored strategy class drops from ~1,500-2,000 LoC to ~700-900 LoC. Behavior parity per LD-22 (backtest equivalence ≤1bp). Other strategies not touched; helpers are opt-in.
- **Rollback note (LD-31):** Per-strategy revert (the helpers are opt-in, not required). The helper modules themselves stay; the refactor PR is what reverts.
- **Doc update (LD-37):** `STRATEGY_AUTHORING_GUIDE.md v2.1` updates to show the helper pattern with a before/after example (see §16 A.11).

### 6.3 Phase B+.3 — Mark v1 APIs @deprecated (LD-B+3; 1 dev-day)

Per `08_phase_b_endpoint_analysis.md §6` B+.3: forward-compat warnings on v1 imports; CI lint `NT004` flags new code adding v1 imports. **No hard removal** — that would require Phase C.

- **Files touched:**
  - Every v1 mixin re-export in `strategies/shared/{order_lifecycle_mixin,position_metadata_mixin,sl_gate_mixin,daily_pnl_kill_mixin}.py` gets a `warnings.warn(..., DeprecationWarning, stacklevel=2)` on import.
  - v1 helper functions in `strategies/shared/` that are now superseded by `nautilus_sdk.helpers.*` get the same treatment.
  - `tools/ruff_rules/nt004_no_v1_imports.py` (new) — flags any new code importing from `strategies.shared.{sl_gate_mixin,daily_pnl_kill_mixin,order_lifecycle_mixin,position_metadata_mixin}`.
  - `pyproject.toml` adds `filterwarnings = ["once::DeprecationWarning:strategies.shared"]` to the pytest config so production logs aren't flooded (per RB+3 mitigation).
- **Acceptance assertion:** Importing any v1 deprecated symbol logs a `DeprecationWarning` once per process. CI lint `NT004` flags new code adding v1 imports. `tests/test_v1_deprecation_warnings.py` parametrized over all v1 mixin imports asserts `pytest.warns(DeprecationWarning)`.
- **Rollback note (LD-31):** Single PR revert removes the warnings; nothing semantic changes.
- **Doc update (LD-37):** `STRATEGY_AUTHORING_GUIDE.md v2.1` notes the deprecation. Operators should prefer `nautilus_sdk.helpers.*` for new code; v1 imports remain functional indefinitely (no hard sunset in this plan).

### 6.4 Phase B+.4 — ntv3 dev simulated market + hot-reload (LD-B+4; 2-3 dev-days)

Per `08_phase_b_endpoint_analysis.md §6` B+.4: implements LD-35 (local-dev story) against Phase B's composed services. Single biggest developer-velocity win pulled forward from C.

- **Files touched:**
  - `ntv3/cli/dev.py` (new) — runs strategy locally against simulated market data; hot-reload on `signal.py` (or strategy module) edits.
  - `ntv3/dev/stub_feed.py` (new) — synthetic bar generator emitting OHLCV at configurable cadence (default 1s/bar for fast iteration).
  - `ntv3/dev/__init__.py`.
- **Acceptance assertion:** `ntv3 dev s99-demo` runs on a developer laptop in <60s cold start and produces bar-by-bar gate decisions + entry/exit signals to the console; editing `signal.py` (or equivalent strategy module) triggers reload + replay against the same simulated stream.
- **Rollback note (LD-31):** CLI verb revert; no production impact (dev-only).
- **Doc update (LD-37):** `STRATEGY_AUTHORING_GUIDE.md v2.1` shows the dev workflow with a worked example (see §16 A.13).
- **Cross-cutting (IMP-2):** `ntv3 dev` requires no role (purely local).

### 6.5 Phase B+ cancel/pivot gate (week 2 of B+) — LD-29 derived

**Verifiable assertion (per LD-29 pattern):**

> If at week 2 of B+, the CLI lifecycle extension (B+.1) is not working end-to-end on a demo strategy, STOP and triage. B+ is the smallest phase; if it slips by 2 weeks, abandon.

Concretely: by end of B+ week 2, `ntv3 strategy {restart,pause,resume,logs,force-exit,status}` must be working against a demo container. If not, the engineer writes a 1-page triage memo. User decides: (a) extend B+ by 1 week; (b) drop B+.2/B+.3/B+.4 and ship only B+.1; (c) STOP B+ and accept Phase B as final state.

### 6.6 Phase B+ acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase B+ is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| B+-1 | Full CLI surface for strategy lifecycle (`new/validate/deploy/restart/pause/resume/logs/force-exit/status`) | `ntv3 strategy --help` shows all 9 verbs; each tested in `tests/test_ntv3_cli_lifecycle.py` |
| B+-2 | SDK helpers reduce strategy LoC by ≥40% (target ~700-900 LoC) on PoC strategies | `wc -l strategies/S6/.../AdaptiveTrendV11_NT.py` ≤ ~900 (down from ~1,500); refactored strategy passes LD-22 parity ≤1bp |
| B+-3 | v1 APIs `@deprecated`; CI lint NT004 active | `python -c "from strategies.shared.sl_gate_mixin import SLGateMixin"` emits `DeprecationWarning`; CI lint `NT004` flags new v1 imports |
| B+-4 | `ntv3 dev <strategy>` runs locally with hot-reload in <60s cold start | Manual verification on developer laptop; documented in `STRATEGY_AUTHORING_GUIDE.md v2.1` |
| B+-5 | KPI snapshot at B+ done captured in weekly digest | Median follow-up commits ≤ 2 (per LD-38 post-B+ target); failure families firing ≤ 2 |
| B+-6 | `STRATEGY_AUTHORING_GUIDE.md v2.1` + `OPERATOR_GUIDE.md v2.1` shipped | Files updated alongside features in same PRs |

The engineer writes "Phase B+ Done" summary; user signs off per LD-30. On sign-off, cut tag `v0.B+` per LD-41. Phase D begins at the next sprint boundary. Phase C remains deferred per §8.

---

