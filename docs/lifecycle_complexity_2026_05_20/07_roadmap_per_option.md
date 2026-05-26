# 07 — 90-Day Roadmap per Option

**Date:** 2026-05-20
**Scope:** Operational roadmap (week-by-week) for Options A, B, C across a 90-day window.
**Convention:** Day 0 = the start of execution; 90 days = 12.85 calendar weeks. **Calendar fit:** Option A finishes inside 90 days (~7.5 wk); Option B finishes inside 90 days (12 wk); **Option C reaches its Month-3 milestone at ~12 wk but its Month-4 retirement of v1 lives at ~16 wk, i.e. ~4 weeks past the 90-day window — explicitly called out in §3.5.**
**Read-only sources:** `03_redesign_option_A_incremental.md`, `04_redesign_option_B_aggressive.md`, `05_redesign_option_C_greenfield.md`.

---

## 1. Option A — 90-day roadmap (fits in 90 days; finishes at ~7.5 weeks; ~37 dev-days)

### Week 1–2 (Phase A.1: Loud-fail nets + firing-now relief)

Source: `03_redesign_option_A_incremental.md §6` Phase A.1 — total 3.5 dev-days. Fits comfortably in 2 weeks.

**Tasks:**

- **A1.T1 (1d, AUD-035):** Add `forbid_unknown_fields=True` to every `StrategyConfig` subclass (10 strategies enumerated in §4.3.1) + ship `python -m strategies.shared.validate_yamls --strict` dry-run sweep + add `tests/test_yaml_typo_loud_fail.py`. **Deliverable:** boot loudly errors on YAML typos; CI catches future drift. **Acceptance:** misspelling any YAML key under `strategy:` raises with a named field; CI green; dry-run sweep across all 10 live YAMLs returns no uncovered typos pre-merge.
- **A1.T2 (0.5d, AUD-037):** Rewrite `scripts/setup-host-dirs.sh` as overlay-glob autodiscovery mirroring `start.sh:60-63` + `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*` backfill on live host + `tests/test_log_dirs_match_strategies.py`. **Deliverable:** silent log loss stops. **Acceptance:** `stat -c '%U:%G' logs/*` shows `1000:1000` for every overlay alias; `wc -l logs/s2*/strategy.log` > 0 after 60s of strategy uptime.
- **A1.T3 (1d, AUD-009):** Delete `_load_strategy_yaml` + `_flatten_strategy_yaml_config` from `ops/telegram-relay/queries.py:547-575`; route `/strategy_config <sid>` through `nui/manager`'s `/api/v1/strategies/{sid}/metadata`; backfill 7 metadata keys for the 9 strategies missing them. **Acceptance:** `/strategy_config s2_zvwap_strategy` returns 7 keys (not 1); `tests/test_telegram_strategy_config_nonsparse.py` green.
- **A1.T4 (1d, AUD-040):** Add `tests/test_w_strategy_id_agreement.py`; drop YAML `nui.strategy_id` key + dataclass `nui_strategy_id` default + init SQL seed; rely on overlay env + PG runtime UPSERT (2 sources). **Acceptance:** live PG `strategies.id` matches overlay env for all 10 strategies; deleting the YAML key + dataclass default does not break boot.

**Checkpoint @ end of week 2:** 3 firing-now incidents (FM-01 silent drift, FM-05 log loss, FM-09 telegram sparse) **resolved against live**. AUD-051 firing health divergence indirectly addressed (strategy_id collapse closes the drift seam). CI gate count grows from baseline → +4.

**Live-fleet impact at week 2:** All 10 strategies still trading; 6 previously-`root:root` log dirs now owned correctly; telegram `/strategy_config` returns 7-key metadata for all 10; new strategy YAMLs would loud-fail on typos.

---

### Week 3–4 (Phase A.2: Canonical resolvers + orphan deletion)

Source: `03_redesign_option_A_incremental.md §6` Phase A.2 — total 7 dev-days.

**Tasks:**

- **A2.T1 (1d, AUD-001 + AUD-NEW-A):** Delete `/home/neelesh/NT-V3/strategy_actor/` (11,330 LoC, 25 .py files); collapse `manager.py:91-100` to single canonical import with WARNING log; update ARCHITECTURE.md:141-145, STRATEGY_DEPLOYMENT.md:58/92-93, SDK_INTEGRATION.md:658; add `tests/test_no_orphan_imports.py`. **Acceptance:** `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` = 0 hits; manager UI still renders symbol-normalized names.
- **A2.T2 (2d, AUD-025):** Ship `nui/sdk/dsn.py::resolve_dsn(kind)` with raise-on-empty + unit tests; migrate the 22 callers enumerated in §4.2.1; add `tests/test_dsn_canonical.py`. **Acceptance:** `grep -rn "POSTGRES_DSN_FILE\|TRADING_OPS_DSN_FILE\|pg_strategy_dsn"` confined to `dsn.py` + tests; `resolve_dsn` raises `RuntimeError` on empty.
- **A2.T3 (3d, AUD-021/023):** Install Alembic + `schema_migrations` ledger; flip `init-db.sh` to `ON_ERROR_STOP=1`; baseline migration; add boot-time gate `tests/test_pg_indexes_present.py`; update ARCHITECTURE.md:694 "28 init scripts" → dynamic count (33). **Acceptance:** fresh PG bootstrap produces a `schema_migrations` row per init file; deliberately-broken migration causes `docker-compose up postgres` to exit non-zero; `alembic current` matches expected head.
- **A2.T4 (1d, AUD-036):** Add `tests/test_w_gate_registry_uniformity.py`; backfill 4 gates to S5 (`g7_volume_sort_enabled`, `gvwap_macro_enabled`, `gvwap_dev_enabled`, `gvwap_width_enabled`) + 2 gates to S4 (`g7_volume_sort_enabled`, `gvwap_macro_enabled`). **Acceptance:** `grep -c '_enabled' strategy_config.yaml` returns same count for every live strategy.

**Checkpoint @ end of week 4:** ~11,330 LoC of orphan code deleted; one canonical DSN resolver; Alembic ledger live; gate uniformity enforced. Sources-must-agree count drops from 15 to ~12.

**Live-fleet impact at week 4:** No behaviour change; deleted orphan tree had zero production importers. S4/S5 YAMLs now declare full gate set (all toggled `false` to preserve current behaviour). All future PG migrations are ledger-tracked.

---

### Week 5–6 (Phase A.3: Manager carve + single-writer + signature tests)

Source: `03_redesign_option_A_incremental.md §6` Phase A.3 — total 13 dev-days. Tightest 2-week sprint of Option A.

**Tasks:**

- **A3.T1 (5d, AUD-002):** Carve `nui/manager/manager.py` (5,327 LoC) into 6 APIRouter modules (`routes_auth.py`, `routes_strategies.py`, `routes_trades.py`, `routes_admin.py`, `routes_sse.py`, `routes_system.py`) + residual `manager.py` ≤800 LoC. One PR per router, sequenced. **Acceptance:** `wc -l nui/manager/manager.py` ≤ 800; each routes file ≤ 30 endpoints; `grep -c "APIRouter" nui/manager/routes_*.py` = 6.
- **A3.T2 (5d, AUD-019 + 021):** Bridge becomes sole writer of `live_trades`/`order_events`/`metadata`; 27 sites migrated to `nui_commands` queue (enumerated in §4.2.3); delete `pg_healer.py` (consolidated into bridge cycle); add `tests/test_single_writer_live_trades.py` CI grep gate. **Mandatory 24h soak** after deploy. **Acceptance:** grep returns hits only inside `strategies/shared/nui_bridge_actor.py`; fill-latency p95 must not regress vs baseline.
- **A3.T3 (2d, AUD-006/047):** Add `tests/test_mixin_mro_canonical.py` parametrized over all live strategies + `tests/test_shared_mixin_signatures.py` with snapshot at `tests/snapshots/mixin_signatures.json` + pre-commit hook. **Acceptance:** renaming `_sl_observe_close` without bumping snapshot fails CI.
- **A3.T4 (1d, AUD-048):** Ship lint rule banning bare `except ImportError`; sweep 76 sites (orphan delete already cleared 17+ in manager.py from A2.T1). **Acceptance:** `grep -c "except ImportError" $(find . -name "*.py" -not -path "*/nautilus_core/*" -not -path "*/__pycache__/*" -not -path "*/tests/*")` ≤ 5.

**Checkpoint @ end of week 6:** Manager monolith carved; bridge is sole writer (24h soak validated); mixin signatures snapshot-tested; silent ImportError lint enforced. FM-13 / FM-15 retired; FM-08 / FM-11 preventable at CI.

**Live-fleet impact at week 6:** Manager image rebuilds. Bridge handles all `live_trades` writes (PgTradeWriter retires; `pg_healer` retired). Per-strategy hot-path fill latency monitored — must hold within 1σ of baseline.

---

### Week 7–8 (Phase A.4: Polish — optional but high-value)

Source: `03_redesign_option_A_incremental.md §6` Phase A.4 — total 14 dev-days. Compresses to 2 weeks by parallelising independent items.

**Tasks (parallel-safe):**

- **A4.T1 (1d, AUD-003):** Delete V2 dashboard + `static/vendor/` (6,290 LoC + 4.3 MB); capture rollback SHA in CHANGELOG.
- **A4.T2 (3d, AUD-046):** Build shared instrument-provider sidecar (`nt-v3-instrument-provider`); strategies start with `load_ids=[<universe>]` against sidecar cache; loose-coupled fallback to direct Binance when sidecar down. **Acceptance:** Across all 10 strategies in any 24h window, total Binance `/exchangeInfo` requests ≤ 24 (was 10+ per restart).
- **A4.T3 (1d, AUD-007):** Drop dead `pg_notify('force_exit')` LISTEN handler (~60 LoC); rewrite ARCHITECTURE.md §3.2.
- **A4.T4 (4d, AUD-008):** Retire 5 docker-passthrough endpoints; ship `/strategies/{sid}/lifecycle/{restart,pause,resume,logs}`; migrate 34 v3 JSX call-sites; update Telegram bot to use strategy aliases.
- **A4.T5 (1d, AUD-049):** Add `op_id TEXT UNIQUE` to `nui_commands` with partial unique index; sha256-based idempotency key on both writers.
- **A4.T6 (2d, AUD-039):** Ship `strategies/shared/dump_defaults.py` tool + `tests/test_yaml_dataclass_equivalence.py`; per-strategy YAML regeneration.
- **A4.T7 (1d, AUD-038):** Extract `scripts/lib/_overlay_args.sh::collect_overlay_args`; replace 5 raw glob loops.
- **A4.T8 (1d, AUD-028):** Rewrite manager SQL to native `%s` placeholders; delete `_translate_sql` shim.

**Checkpoint @ end of week 8:** ~18,200 LoC pure deletion achieved; 5 firing-now incidents resolved; all 13 CI gates listed in `§11` acceptance criteria green.

**Live-fleet impact at week 8:** V2 dashboard route gone; instrument sidecar serving all 10 strategies (cold-restart -1003 storm class eliminated); manager UI uses strategy-keyed lifecycle verbs; `nui_commands` operator-double-click queues one row.

---

### Cancel/pivot rules for Option A

- **If at week 2 Phase A.1 hasn't shipped all 4 items:** the team is under-resourced; pause Option A entirely and re-budget.
- **If at week 4 Phase A.2 has caused a live strategy regression:** revert the offending change (each is reversible per §2 invariant + §9 risk register); restart that item with stricter dry-run / soak.
- **If at week 6 the 24h single-writer soak (A3.T2) shows fill-latency p95 regression > 1σ:** roll back AUD-019; defer to Option B/C; **expected sunk cost: ~5 dev-days (A3.T2 + soak time)**; A3.T1 (manager carve) + A3.T3 (signature tests) keep their value regardless.
- **If at week 8 the team has spent 4+ weeks on Phase A.3 and only T1 (manager carve) and T3 (signature tests) shipped:** declare Option A done at "minus single-writer migration"; treat A3.T2 as a separate Option B/C prerequisite. Sunk cost: 0 (A3.T1/T3 are reused by B and C).
- **If at any point during Option A a new strategy add is required:** Option A's CI gates are independently shippable — land Phase A.1's `forbid_unknown_fields=True` + `test_w_strategy_id_agreement` first; the add then enjoys 50% of Option A's benefits at 3.5 dev-days of cost.

---

## 2. Option B — 90-day roadmap (fits in 90 days; 12 weeks; ~60 dev-days)

Source: `04_redesign_option_B_aggressive.md §6.1`–§6.3` Months 1, 2, 3 (Phases B.1, B.2, B.3).

### Week 1–4 (Phase B.1: Scaffolding — old shape unchanged)

All 10 strategies keep running unchanged. New tooling built alongside, gated behind `NT_V3_SCHEMA_VERSION=v2` feature flag.

**Tasks (week-by-week from §6.1):**

- **B.1.1 (week 1):** `Settings` singleton + lint rule (B-DB-1) + delete orphan tree + 4 doc updates (B-DB-4 / AUD-001) + Alembic skeleton — squash 33 init scripts into `0001_initial_baseline.py` (B-DB-2). **Verification:** Fresh PG bootstrap from Alembic == fresh PG from init/*.sql; 10 strategies start unchanged.
- **B.1.2 (week 2):** Manager.py 6-app carve (B-NUI-1) + delete dead command-socket branch + ARCHITECTURE.md §3.2 rewrite (B-NUI-2) + strategy-keyed lifecycle endpoint (B-NUI-3; keep `/admin/docker/*` back-compat). **Verification:** All v3-JSX dashboard surfaces still work; Playwright smoke green.
- **B.1.3 (week 3):** Migrate 22 DSN-resolver call sites to `Settings.pg_dsn` (mechanical refactor; covered by lint NT003) + migrate 76 `except ImportError` sites (lint NT001 on). **Verification:** `ntv3 fleet check` reports zero lint violations across the platform.
- **B.1.4 (week 4):** `nautilus_sdk` package skeleton + `StrategyBase` (B-WIRE-5) + instrument-provider sidecar (B-ARCH-1; opt-in) + `ntv3` CLI skeleton with 4 commands (`new`, `validate`, `deploy`, `fleet check`). **Verification:** Sidecar serves gRPC; canary strategy S11 opts in via `cfg.use_instrument_sidecar=true`; -1003 line count drops for that strategy.

**Checkpoint @ end of week 4:** New tooling exists and is verified end-to-end on one canary (`s9-canary-demo`, not part of the 10 live). Live strategies unchanged. 11,330 LoC of orphan deleted, 76 ImportError sites cleaned, 22 DSN resolvers collapsed, manager.py carved.

**Live-fleet impact at week 4:** All 10 strategies still on old shape and trading. New `ntv3` CLI usable for the canary. PG schema unchanged for v1 strategies; Alembic ledger applies retroactively to existing schema.

**Acceptance criteria for Phase B.1:** new tool chain green for canary; all 10 live strategies' PnL deviates ≤ 1 std-dev from the prior 30-day window (no regression).

---

### Week 5–8 (Phase B.2: Migrate 5 strategies — old + new co-exist)

5 strategies on old shape; 5 migrate. Both shapes run simultaneously.

**Migration order (from §6.2):**

- **Week 5 (B.2.1) — S11 ns4dca-ctl:** Already offline (lowest blast radius). Validates Option B end-to-end on a quiet SPOT target.
- **Week 6 (B.2.2) — S2 s2-zvwap-strategy:** Newest add (`298b8cf` 2026-05-17). Recent mental model + dynamic universe in place.
- **Week 7 (B.2.3) — S7 + S8:** Co-located SLBT batch; identical mixin chain; can share validation.
- **Week 8 (B.2.4) — S3 s3-machete-v8b:** Last of the SLBT batch; finishes the post-`298b8cf` cohort.

**Per-strategy migration steps (from §6.2):**
1. Branch `migrate/<alias>` in `Nautilus_Strategies`.
2. `ntv3 strategy migrate <alias>` produces a diff (old YAML/dataclass → new dataclass-as-truth + auto-generated YAML).
3. Manual review of diff (typically <40 lines per strategy).
4. `ntv3 strategy validate s2/zvwap` (6 checks: gate uniformity, MRO snapshot, mixin signature snapshot, strategy_id derivation, forbid_unknown_fields, DSN-loader uniqueness).
5. Deploy in parallel as `<alias>-v2` container; both run; trades route via `nui_strategy_id`.
6. **48-hour soak** comparing per-bar decisions, signal hits, gate evaluations between old + new via `nui_audit_log`.
7. Cut over once equivalence proven (matching decisions on >99% of bars); reconcile open positions via existing `_project_cache_to_pg`.

**Checkpoint @ end of week 8:** 5 of 10 strategies migrated to `nautilus_sdk.StrategyBase`; all reporting via new `Settings` singleton; all using instrument sidecar. Old shape still authoritative for the remaining 5.

**Live-fleet impact at week 8:** 5 strategies on v2 shape, 5 on v1 shape; both writing to PG with distinct `nui_strategy_id`s; bridge accepts both via thin shim (`bridge_compat.py`).

**Acceptance criteria for Phase B.2:** for each migrated strategy, 48-hour soak shows >99% decision equivalence; PnL per-strategy in 30-day post-migration window deviates ≤ 1σ from 30-day pre-migration window.

---

### Week 9–12 (Phase B.3: Migrate remaining 5 + retire old shim)

Source: `04_redesign_option_B_aggressive.md §6.3`.

**Migration order:**

- **Week 9 (B.3.1) — S1V1C s1-vd:** Oldest production strategy; bears every cutover scar.
- **Week 10 (B.3.2) — S1V12 s1-vd-v12-bidir:** Zombie now; lowest risk to disrupt.
- **Week 11 (B.3.3) — S6 at-v11-ho + S4 s4-ralli-v1:** 4-step BNB-burn unwiring in S4 alongside.
- **Week 12 (B.3.4) — S5 s5-elliot-v5ho-30m + retirement:** Retire `OrderLifecycleMixin/PositionMetadataMixin/SLGateMixin/DailyPnLKillMixin` packages from `strategies/shared/` (kept as deprecated re-exports for one release); delete `setup-host-dirs.sh`; flip `NT_V3_SCHEMA_VERSION=v2` to default; retire `manager.py` legacy code paths.

**Checkpoint @ end of week 12:** 10 of 10 strategies migrated. Old shim retired. Failure families FM-01/02/03/04/05/08/11/12/16 structurally extinct; FM-06/10/13/15 retired by new shape.

**Live-fleet impact at week 12:** All 10 strategies on v2 shape; one bridge (sole writer); one manager (6-app FastAPI carve); one DSN resolver; one CLI; one instrument-provider sidecar. ~25,000 LoC removable cumulatively.

**Acceptance criteria for Phase B.3 (12 explicit criteria from §11):** `ntv3 strategy new` produces a strategy that runs with zero platform edits; `ntv3 fleet status --schema-version` shows 10/10 on v2; zero `fix:` commits to platform repos in 30 days post-completion; median PR-to-stable ≤ 2 days; FM-01/02/03/04/05/08/11/12/16 do not fire; `manager.py` top-level LoC ≤ 200; PG DSN resolvers = 1; `except ImportError` outside `tests/` = 0; orphan tree deleted; Alembic at head on every boot; `ntv3 strategy validate` passes on every strategy on `main`; instrument-sidecar metric: total Binance `/exchangeInfo` requests = 24 ± 1 in any 24h window.

---

### Cancel/pivot rules for Option B

- **If at week 4 Phase B.1 hasn't delivered the canary working end-to-end:** revert tooling work; treat Option A as the destination. **Sunk cost:** ~7 dev-days of `nautilus_sdk` skeleton + sidecar build; **reusable in A:** the `Settings` singleton (collapses with AUD-025 work), the sidecar (= AUD-046 Phase A.4 work). Net wasted: ~3 dev-days.
- **If at week 6 the S11 canary 48h soak shows >1% decision divergence:** halt migration; either fix the SDK shim or revert to Option A. **Sunk cost:** ~14 dev-days (4 weeks B.1 + 2 weeks B.2.1). Reusable in A: same items as above. Net wasted: ~10 dev-days.
- **If at week 8 only 3 of the 5 planned B.2 migrations completed:** rescope to "migrate the SLBT cohort + S11 only"; retire other 5 on v1 shape permanently; treat the result as "60% Option B + 40% Option A."
- **If at week 10 a migrated strategy has incurred live PnL loss attributable to the migration:** roll back that strategy via `ntv3 fleet rollback <alias>` (<60s per §9.4); investigate; if root cause is intrinsic to the shape change, escalate to Option C (which redesigns the SDK from scratch and removes back-compat shim risk). **Expected sunk cost at week 10:** ~24 dev-days (Phase B.1 + B.2 mostly done); Option C absorbs ~60% of B.1.
- **If at week 12 the retirement step (B.3.4) reveals a hidden cross-strategy dependency on the old mixin chain:** keep the deprecated re-exports for an additional release; do not block Phase B.3 closure on it.

---

## 3. Option C — 90-day roadmap (covers Months 1-3 only; Month 4 retirement at ~16 wk is past the 90-day window)

Source: `05_redesign_option_C_greenfield.md §6` Months 1, 2, 3, 4.

### 3.1 Critical 90-day calibration

**90 days = 12.85 weeks.** Option C is a "3-4 month investment for one engineer" (`§1`, §8.1). The 90-day window covers Months 1-3 (weeks 1-12) — **the brand-new strategy proof loop + new bridge + new manager + legacy adapter + first 3 native strategies migrated**. Month 4 (weeks 13-16) — migrating the remaining 7 + retiring v1 — falls outside the 90-day window. This roadmap explicitly stops at week 12 and flags the gap.

> **Honest framing:** Option C does NOT finish in 90 days. The user must accept that Month 4 (v1 retirement) lands at ~16 weeks, ~4 weeks past the 90-day window.

### Week 1–4 (Phase C Month 1: v2 skeleton + brand-new strategy proves the loop)

Source: `05_redesign_option_C_greenfield.md §6` Month 1.

**Tasks:**

- **Week 1–2 (scaffolding):** Build `ntv3.runtime.Settings` (Pydantic v2 settings, Binance + PG + Redis + paths). Build `ntv3 init` + `ntv3 validate`. Build minimal `StrategyBase` with `on_bar` + `on_signal` hooks. Write `strategy.toml` Pydantic model with full gate enum. CI: lint, type check, schema validation. **Acceptance:** `ntv3 init S99` produces 4 files matching §3.1; `ntv3 validate s99-canary` passes.
- **Week 3 (dev loop):** Build `ntv3 dev` with hot-reload + synthetic bars (Faker-style + PG market-data tier replay). Sample strategy "S99-canary" — pure SDK, doesn't touch live PG/Binance. **Acceptance:** `ntv3 init S99 && ntv3 dev S99` runs end-to-end on a developer laptop in <60s.
- **Week 4 (deploy generator):** Build `ntv3 deploy --env demo` — overlay generation, log dir creation, PG seed. New `v2.*` schema namespace in PG (Alembic-managed, separate from v1 tables). **Acceptance:** S99 deployed to demo, healthy, no v1 code path touched.

**Checkpoint @ end of week 4:** A brand-new strategy goes from `ntv3 init` to first paper trade in **<1 hour** on demo. Zero v1 strategies touched. (Verifies §11.1.)

**Live-fleet impact at week 4:** All 10 v1 strategies still trading on v1 stack unchanged. v2 schema namespace + new tables exist in PG but only one canary (S99) uses them.

---

### Week 5–8 (Phase C Month 2: bridge + manager + legacy adapter)

Source: `05_redesign_option_C_greenfield.md §6` Month 2.

**Tasks:**

- **Week 5–6 (new bridge):** Build `ntv3.bridge` with `v2_cmd` PG NOTIFY channel; new `v2.trades` table; bridge as sole writer; idempotent ON CONFLICT; single-writer-per-table CI grep test. **Acceptance:** S99 trades flow through v2.bridge to v2.trades; v1 strategies still on v1 bridge + v1 live_trades.
- **Week 7 (new manager):** Build `ntv3.manager` FastAPI app on a new port (8097, distinct from v1's 8095). `/api/v2/*` namespace; v1's `/api/v1/*` keeps running on the old manager. Both managers read live state from PG (different schema namespaces). **Acceptance:** ops can see S99 in either UI; v1 strategies only in v1 UI.
- **Week 8 (LegacyStrategyAdapter):** One adapter class (`~600 LoC`, hard cap ~1,000) that wraps a v1 strategy's 5-mixin stack into v2 boot. Translates v1 mixin hooks → v2 `StrategyBase` hooks; bridges v1 `nui_pg_wiring.py` writes → v2 `v2.commands`; reads v1 `strategy_config.yaml` one-time at boot. **Smoke test:** AT-V11 (S6, most stable, simplest mixin profile) under the adapter. **Acceptance:** AT-V11 trades on v2 bridge + v2 manager without code changes; PG dual-writes during a 1-week observation window.

**Checkpoint @ end of week 8:** v2 stack live alongside v1; **1 v1 strategy (AT-V11) trading via adapter**. v1 stack still authoritative for the remaining 9.

**Live-fleet impact at week 8:** AT-V11 running on v2 runtime via adapter; 9 strategies on v1 unchanged; two managers + two bridges + two PG schema namespaces co-exist.

---

### Week 9–12 (Phase C Month 3: migrate the first 3 strategies natively)

Source: `05_redesign_option_C_greenfield.md §6` Month 3.

**Tasks:**

- **Week 9–10 — AT-V11 → native v2:** Author `strategies/S6/strategy.toml` + `strategies/S6/signal.py` from scratch. **Backtest equivalence gate** — same period, assert PnL/trade-count delta <1% across 90 days of historical bars. Cut over: `ntv3 deploy S6 --env demo` → observe 3 days → cut to live. Adapter retired for S6. **Acceptance:** S6 row in `v2.strategies` has `v2_native=true`; equivalence row in `v2.migration_equivalence` has `pnl_delta_pct < 1.0` and `trade_count_delta_pct < 2.0`.
- **Week 11 — S2-ZvwapStrategy → native v2:** Same pattern. S2 chosen because its dataclass (36 fields with 11 silently defaulting) is the audit's poster child for AUD-039/FM-01. **Acceptance:** S2 sample `strategy.toml` (`§12.1`) and `signal.py` (`§12.2`, 195 LoC) match production.
- **Week 12 — S11-NS4DCA → native v2 (SPOT path):** Exercises `execution.reduce_only_on_close` correctly first time — the SPOT-vs-Futures dispatch class that caused 3 force_exit-path fixes in v1 (N-23, N-24, audit Lens C).

**Checkpoint @ end of week 12 (= end of 90-day window):** **3 strategies on native v2; 7 still on `LegacyStrategyAdapter`**. Backtest-equivalence checks pass for all 3. v1 retirement scheduled for week 16.

**Live-fleet impact at end of 90 days:** 3 strategies fully on v2 (no adapter); 1 strategy on v2 via adapter (the AT-V11 Month-2 smoke from week 8, now migrated to native in week 9-10 — net 3 native); 7 strategies still on v1 stack. **All 10 trading throughout.**

---

### 3.5 Beyond the 90-day window — Month 4 (weeks 13-16)

**Explicitly called out: this work happens AFTER the 90-day window.** The user must budget for it separately.

- **Week 13–14:** Migrate S1V1C, S1V12, S3, S7, S8 (the SLBT cohort).
- **Week 15:** Migrate S4-RalliV1, S5-ElliotV5HO_30m (the late-port cohort).
- **Week 16 (v1 retirement):** Stop v1 manager (port 8095 redirects to 8097); stop v1 bridge; drop `LegacyStrategyAdapter`; delete v1 mixin stack + `nui_bridge_actor.py` + `manager.py` + `ui_assets.py` + orphan `strategy_actor/` tree; migrate `live_trades` → `v2.trades` (one-shot, ledger-tracked).

**Final acceptance (Month 4 / week 16):** All 9 of `§11` acceptance criteria pass (11.1 time-to-first-trade ≤ 1 hour for new strategy; 11.2 zero fix-the-framework commits in trailing 30 days; 11.3 zero silent-fallback ImportError sites; 11.4 all 10 strategies migrated + 7-day stable; 11.5 single-writer contract; 11.6 unknown-key fails loudly; 11.7 gate registry uniformity by construction; 11.8 legacy adapter deleted; 11.9 v1 LoC retired).

---

### Cancel/pivot rules for Option C

- **If at week 4 Month 1 milestone "S99-canary running on demo end-to-end" not green:** cancel C; **revert to Option B** (the `ntv3` CLI skeleton + `Settings` + sidecar are reusable verbatim in B.1.1-B.1.4). **Expected sunk cost: ~20 dev-days.** Reusable: ~12 of 20 in Option B.
- **If at week 8 the LegacyStrategyAdapter exceeds 1,000 LoC:** R5 mitigation triggers (`§9 R5`) — declare the offending strategy "must migrate natively first"; adapter freeze. If 3+ strategies trigger this, the adapter approach is broken — **pause and pivot to Option B** (which doesn't need an adapter because B preserves the existing mixin stack). **Sunk cost: ~32 dev-days.** Reusable in B: ~18-20 dev-days (Settings, sidecar, CLI, manager carve, orphan delete, Alembic ledger).
- **If at week 10 AT-V11 backtest equivalence fails (>1% PnL delta over 90d):** R2 / R8 mitigations trigger (`§9 R2`, R8). Either (a) calibrate the gate to 2% with explicit rationale (per R8); (b) extend the migration to identify the source of drift; (c) treat AT-V11 as a permanent-adapter strategy and migrate others first. **If 3+ strategies fail the gate, declare Option C infeasible and revert to Option B** (which uses the existing strategies' code unchanged on the same runtime). **Sunk cost: ~40 dev-days.** Reusable in B: ~22-24 dev-days.
- **If at week 12 only 1-2 native migrations completed (vs the planned 3):** Month 3 milestone slipped by ~1 month. Two options: (a) extend timeline 4 weeks (total now ~5 months for full Option C); (b) declare the 3-month outcome "v2 stack live + 1-3 strategies native + 9-7 on adapter" — operate hybrid indefinitely, retire v1 piecemeal. The hybrid mode is operational but doubles the maintenance surface; not recommended past 2 months.
- **If at any point during Months 2-3 a firing-now v1 incident (e.g., new -1003 storm, new gate registry drift) requires patching v1:** the conflict is exactly R1's failure mode ("team caught between v1 P0 fixes and v2 milestones"). The mitigation is: **no new v1 features during Months 1-3**; if a P0 patch is required against v1, freeze v2 work for the duration of that patch. If 2+ such P0 patches arrive in any month, declare Option C unviable and pivot to Option A+B.

---

## 4. Cross-option cancel/pivot ladder summary

| Decision point | Triggers | Pivot target | Sunk-cost ratio (lost/total) |
|---|---|---|---|
| Week 2 (any option) | Phase 1 milestones not green | Pause & re-budget | <5% |
| Week 4 Option C | S99 canary not running end-to-end | Revert to Option B (60% reusable) | ~40% wasted of ~20 dev-days |
| Week 4 Option B | Canary strategy in B.1.4 not green | Revert to Option A (80% reusable) | ~15% wasted of ~25 dev-days |
| Week 6 Option A | Single-writer 24h soak fails latency budget | Defer A3.T2 to Option B/C | 0% wasted (A3.T1/T3 reused) |
| Week 8 Option C | LegacyStrategyAdapter exceeds 1,000 LoC | Pivot to Option B | ~40% wasted of ~32 dev-days |
| Week 10 Option C | 3+ strategies fail backtest equivalence | Revert to Option B | ~45% wasted of ~40 dev-days |
| Week 10 Option B | Migrated strategy incurs live PnL loss | Roll back via `ntv3 fleet rollback`, continue B | <10% (per-strategy revert) |
| Week 12 Option C | Only 1-2 of planned 3 native migrations done | Extend timeline 4 weeks OR operate hybrid | 0% if extended; ~25% if hybrid declared |

---

*End of 90-day roadmap document. Companion: `06_comparison_matrix.md` (side-by-side comparison) and `README.md` (top-level index).*
