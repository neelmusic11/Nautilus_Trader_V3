# NT-V3 Complexity Redesign Plan — A → B → C

> **⚠️ SUPERSEDED 2026-05-20.** This plan committed to the full A → B → C chain. Subsequent endpoint analysis (`lifecycle_complexity_2026_05_20/08_phase_b_endpoint_analysis.md`) concluded that **A + B is sufficient for "most stable and robust without complete redesign"** and that **Phase C is deferred** as an optional future investment with explicit revisit triggers. The canonical execution plan is now [`COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`](COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md) covering A → B → B+ (~110 dev-days; ~28-33 calendar weeks at shared FTE). This file remains as forensic record of the original full-chain plan; do NOT act on it directly. Phase C scope (LDs 13, 14, 15, 16, 26, 27, 28, plus LD-25 lifecycle-verb piece) is deferred per §7 of `08_phase_b_endpoint_analysis.md`.

**Date:** 2026-05-20
**Author:** Plan integration of 11-round Q&A + verified audit + lifecycle complexity analysis
**Engineering capacity assumption:** 1 FTE shared with live ops (~30–50% calendar stretch on all dev-day estimates)
**Plan envelope:** Full A → B → C chain (~177 dev-days = ~40–50 calendar weeks at shared FTE) — **SUPERSEDED; see banner above**.
**Status:** Forensic record. Superseded by `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` as of 2026-05-20.

---

## 1. Executive Summary

**Problem (one paragraph).** Today, adding a strategy costs a median of **13 follow-up commits** before reaching a 7-day fix-free window, with the most recent batch (S2/S3/S7/S8 on `298b8cf` 2026-05-17) still not stable 4 days later (`lifecycle_complexity_2026_05_20/00_journey_today.md §1.1`). Across the trading stack, **roughly 1 in 3 commits is a remediation, not a feature** — `02_failure_modes_history.md` line 9 measures 62/204 NS + 84/268 NT-V3 fix-commits in the last 30 days (30–31%). The 2026-05-20 verified audit catalogued **54 findings (40 VERIFIED, 11 PARTIALLY-VERIFIED, 1 DOWNGRADED, 1 REFUTED)** with **5 P0 / 15 P1 / 8 P2 items in the TODO** (`AUDIT_NT-V3_2026_05_20_VERIFIED.md §1`, `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md §9`). The lifecycle complexity package classified **22 ACCIDENTAL · 8 ESSENTIAL · 7 ACCIDENTAL-BUT-SUNK** items across 4 layers (`01_complexity_inventory.md §5.A`). **17 failure-mode families** are catalogued and **10 are firing in production right now** (`02_failure_modes_history.md` summary table A).

**Solution shape (one paragraph).** Phase **A — Stabilise foundations** (~37 dev-days / ~10–12 calendar weeks at shared FTE) closes the 5 firing-now P0 incidents, lands 4 CI gates retroactively, deletes ~18,200 LoC of dead code, carves the manager monolith, and installs an Alembic-backed migration ledger. Phase **B — Reshape the seams** (~60 dev-days / ~15–17 calendar weeks at shared FTE) introduces a Pydantic v2 `Settings` singleton, a `ntv3` CLI for `new/validate/deploy`, dataclass-as-truth with auto-generated YAML overlays, and migrates all 10 strategies off the 5-mixin chain onto composed services. Phase **C — Greenfield above strategy class** (~80 dev-days / ~17–22 calendar weeks at shared FTE) ships a clean-room v2 SDK with a 2-file declarative spec (`strategy.yaml` + `signal.py`), a `LegacyStrategyAdapter` that runs v1 strategies during cutover, and ends with a hard sunset of the adapter at Month 6 of Phase C (~16 weeks into Phase C). The three phases form a strict ladder (`06_comparison_matrix.md §5.4`): nothing in A is wasted under B or C; ~60% of B is reused by C.

**The 3 KPI targets that define success:**

| KPI | Today | Target post-Phase-C |
|---|---:|---:|
| Median follow-up commits per new-strategy add | **13** (`00_journey_today.md §6`) | **≤2** (KPI-A) |
| Failure families (FM-##) firing in production any given week | **10 of 17** (`02_failure_modes_history.md §A`) | **≤2** (KPI-B) |
| Median time-to-first-stable-trade for a new strategy | **4–7 days** (`00_journey_today.md §6`); none of 3 recent adds reached 7-day fix-free window | **<1 day** post-C (KPI-D) |
| (Auxiliary) Engineer hours on remediation vs feature work | **~33%** of commits (`02_failure_modes_history.md` line 9) | **≤10%** (KPI-C) |

The four KPIs are tracked weekly per **Locked Decision #38**.

---

## 2. Headline transformation (today → A → B → C)

Every cell below is sourced from `06_comparison_matrix.md §1` and annotated with the locked decisions that sharpen the numbers.

| Dimension | Today | Post-Phase-A | Post-Phase-B | Post-Phase-C |
|---|---|---|---|---|
| Files to author per new strategy | 8 mandatory / up to 15 incl. conditionals (`00_journey_today.md §1`, `01_complexity_inventory.md L3-07`) | **7** (telegram-relay reparse drops 1; see LD-7) | **4** (`config.py` + `NT.py` + `STRATEGY.md` + `__init__.py`; see LD-23) | **2** (`strategy.yaml` + `signal.py`; see LD-13, LD-14) |
| Sources-must-agree | 15 (`AUDIT_..._VERIFIED.md §3.1`) | **~9** (LD-7, LD-19, LD-20, LD-5, LD-6) | **3** (slug · dataclass · `deploy.toml`; LD-23, LD-24) | **1** (the `strategy.yaml` filename; LD-13, LD-14) |
| Median follow-up commits per add | **13** (`00_journey_today.md §6`) | **2–3** | **1–2** | **0–1** |
| Time-to-first-stable-trade | 4–7 days (`00_journey_today.md §1`) | ~3 days | ~1 day | **<1 hour** (LD-25, LD-40 acceptance) |
| Dev-days (one FTE, **walltime**) | — | **~37** dev-days (~10–12 wk @ shared FTE) | **~60** dev-days (~15–17 wk @ shared FTE) | **~80** dev-days (~17–22 wk @ shared FTE) |
| Strategy class LoC (median) | ~3,500 (S6 = 4,250) (`06_comparison_matrix.md §1`) | unchanged | composed-service collapse; ~1,500–2,000 | **200–500** (`signal.py` <100 LoC per LD-14) |
| LoC delta (deletion) | — | **~18,200 LoC** deletable (`06_comparison_matrix.md §1`) | ~25,000 LoC cumulative | ~45,000 LoC net (v1 ~135K → v2 ~90K) |
| Failure families firing | **10 of 17** | ~3 (FM-17 meta + FM-18 ops + FM-06 partial; per `06_comparison_matrix.md §2`) | ~0–2 (FM-17 + FM-18 only; LD-11, LD-23) | **~0** (LD-25 acceptance) |
| `forbid_unknown_fields=True` coverage | **0%** (AUD-035) | **100%** retroactive (LD-18 gate (a); LD-36) | "extra='forbid'" in Pydantic v2 schema (LD-9) | dataclass-as-truth + Pydantic v2 validation (LD-9) |
| PG DSN resolvers | **≥22** (AUD-025) | **1** (LD-31 documented exceptions only) | 1 (Settings singleton; LD-24) | 1 (`ntv3.runtime.Settings`) |
| Mixin stack | 5-mixin chain, drifted across S1/S6/S11 (AUD-006) | retroactively asserted via `tests/test_mixin_mro_canonical.py` (LD-18 gate (d)) | **collapsed to composition** (LD-11) | **no mixins** (`signal.py` extends `StrategyBase` only) |
| Manager monolith | 5,327 LoC / 118 routes / 144 functions (AUD-002) | 6 APIRouter modules at `nui/manager/routers/{auth,strategies,trades,admin,sse,system}.py` (LD-5) | 6-router carve preserved; one-router-at-a-time rewrite begins (LD-26) | v2 manager replaces v1 (LD-25, LD-26) |
| Single-writer enforcement | doc-fiction; 4 writers × 57 mutation sites (AUD-019) | bridge-primary + lint-enforced exception allowlist (LD-6) | bridge sole writer; SDK/manager/healer queue via `nui_commands` (LD-11) | v2 bridge single canonical writer (LD-25) |
| V2 dashboard rollback | 6,290 LoC + 4.3 MB image (AUD-003) | **deleted in A.4** (LD-20) | gone | gone |
| Telegram-relay `_load_strategy_yaml` | reachable dead code firing today (AUD-009) | **dropped entirely**; PG `metadata` substrate (LD-7) | gone | gone |
| Shared instrument-provider sidecar | none; -1003 storms firing (AUD-046) | shipped in A.4 (LD-8) | mandatory in B.1.4 | built-in from day 1 of v2 |
| Migration tool | bash + `ON_ERROR_STOP=0`; 33 init scripts; no ledger (AUD-021/023) | **Alembic + `schema_migrations` ledger + boot-time freshness gate** (LD-17) | Alembic at-head assertion at boot (LD-11) | `v2.alembic_version` (LD-27 — shared tables) |
| CI gates blocking merge | 0 | **4** (LD-18) | 4 + parity gate per migrated strategy (LD-34) | 4 + parity gates + v2 SDK contract gates |
| Operator surface | dashboard + ad-hoc shell scripts | unchanged | dashboard + `ntv3` CLI for `new/validate/deploy` (LD-12) | **CLI is primary** for all lifecycle verbs (LD-25, LD-40) |
| Strategy spec format | YAML + dataclass + overlay + env-var | YAML + dataclass + overlay + env-var; loud-fail on drift | dataclass-as-truth; YAML auto-generated overlay (LD-10) | **`strategy.yaml`** (LD-13 — chose YAML over recommended TOML) + `signal.py` (LD-14) |
| Rollback unit | per-PR git revert | per-PR git revert + per-phase soft-revert branch (LD-31) | + per-strategy `--legacy-on` flag (LD-31) | + per-strategy `--legacy-on` flag (LD-31) |
| Doc update cadence | best-effort post-hoc | same-PR; CI fails if known-stale section untouched (LD-37) | same-PR (LD-37) | same-PR (LD-37) |
| Operator/Authoring docs | scattered runbooks | `STRATEGY_AUTHORING_GUIDE.md v1` + `OPERATOR_GUIDE.md v1` (LD-44) | v2 of both (LD-44) | v3 of both (LD-44) |

---

## 3. The 44 locked decisions, organized by phase

This section repeats each decision verbatim and tags it to the phase that consumes it. Every later section in this plan refers back here by `LD-#`.

### 3.1 Cross-cutting (apply throughout A · B · C)

- **LD-1 (Engineering capacity):** 1 FTE shared with live ops (expect ~30–50% calendar stretch on all dev-day estimates).
- **LD-2 (Plan envelope):** Full A → B → C chain (~177 dev-days total).
- **LD-3 (Live disruption tolerance):** Backtest equivalence + 1-day soak per migration.
- **LD-4 (Operator UX north star):** CLI for creation, dashboard for ongoing observation.

**Rationale.** LD-1 forces every "dev-day" estimate in this plan to be multiplied by ~1.4–1.6× when converted to calendar weeks. LD-2 means we do not stop after A or B; the destination is C. LD-3 sets the parity bar for every migration in B and C. LD-4 governs every "should this go in the CLI or the dashboard?" question.

### 3.2 Phase A — Stabilise foundations (LD-5 … LD-8, LD-17 … LD-20)

- **LD-5 (Manager carve depth):** 6 APIRouter modules in same process (`nui/manager/routers/{auth,strategies,trades,admin,sse,system}.py`). ~5 dev-days.
- **LD-6 (Single-writer enforcement):** Bridge-primary + lint-enforced exception allowlist. Documented exceptions tagged `# OK: writer:<reason>`; CI lint fails if undocumented writers added. ~7 dev-days.
- **LD-7 (Telegram-relay metadata gap):** Drop `_load_strategy_yaml` entirely; read from PG `metadata` table same as manager. ~1 dev-day + tests.
- **LD-8 (Sidecar timing):** Ship shared-instrument-provider sidecar in Phase A.4 polish (eliminates the `-1003` storm before Phase B). ~3 dev-days.

- **LD-17 (Migration tool):** Alembic + `schema_migrations` ledger + boot-time freshness gate. Migration files in Python.
- **LD-18 (CI gates — all mandatory):** (a) `forbid_unknown_fields` coverage, (b) strategy_id 5-source agreement, (c) GATE_REGISTRY uniformity, (d) Mixin MRO + signature snapshot. All four block merge.
- **LD-19 (Orphan deletion order):** Same PR, docs updated first (commit 1), then code deleted (commit 2). Git blame shows intent before deletion.
- **LD-20 (V2 dashboard sunset):** Delete in Phase A.4 polish (~1 dev-day; -6,290 LoC + 4.3 MB image).

**Rationale.** LD-5–LD-8 are the four "anti-scatter" investments in Phase A. LD-17 closes FM-12. LD-18's four gates are the regression net for FM-01, FM-03, FM-04, FM-08+FM-11. LD-19 enforces "doc-before-code" so git history reads correctly. LD-20 removes the largest single dead-code mass after the orphan tree.

### 3.3 Phase B — Reshape the seams (LD-9 … LD-12, LD-21 … LD-24)

- **LD-9 (Config schema library):** Pydantic v2 (best validation errors, JSON Schema export for auto-generation).
- **LD-10 (YAML retention model):** Auto-generated baseline + operator-editable overlay. `ntv3 strategy regen-yaml` generates from dataclass; CI lint flags edits not in schema.
- **LD-11 (Mixin retirement):** Full collapse to composition in Phase B (Strategy inherits `StrategyBase` only; SLGate/DailyPnLKill/OrderLifecycle/PositionMetadata become composed services). ~8 dev-days.
- **LD-12 (CLI scope in B):** Create + validate + deploy only (`ntv3 strategy new/validate/deploy`). Lifecycle ops stay in dashboard. ~5 dev-days CLI + tests.

- **LD-21 (Strategy migration order):** Lowest-failure first → highest last. Sequence: S6 (AT-V11) → S1V1 → S2 → S7 → S8 → S3 → S5 → S11 → S1V1C → S4 (RalliV1, currently crash-looping).
- **LD-22 (Parity test strictness):** Per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp on last 30d.
- **LD-23 (`deploy.toml` shape):** TOML, minimal (alias + env + resource limits + monitor labels). ~10 lines per strategy.
- **LD-24 (Settings injection pattern):** Module-level `Settings.load()` at process boot; read-only after. `from ntv3.runtime import Settings; Settings.pg_dsn`.

**Rationale.** LD-9–LD-12 are the four "structural" investments in Phase B. LD-21's order — lowest-failure first → highest last — exposes B's machinery to the easiest target first (S6 / AT-V11, which `02_failure_modes_history.md` Table B identifies as the lowest-incident strategy at 8) and saves S4 (RalliV1, currently crash-looping per `00_journey_today.md §1.2`) for last when the SDK is most stable. LD-22 makes "drift" mathematically detectable. LD-23 keeps the runtime overlay small. LD-24 makes `Settings` immutable post-boot, killing FM-02 by construction.

### 3.4 Phase C — Greenfield above strategy class (LD-13 … LD-16, LD-25 … LD-28)

- **LD-13 (Strategy spec format):** YAML (chosen over recommended TOML for operator familiarity; file is `strategy.yaml`).
- **LD-14 (File granularity):** 2 files per strategy: `strategy.yaml` + `signal.py`. Strategy class <100 LoC in `signal.py`.
- **LD-15 (Adapter sunset):** Hard sunset at Month 6 of Phase C (~16 weeks into Phase C); `LegacyStrategyAdapter` deleted on schedule.
- **LD-16 (SDK runtime boundary):** Pure Python, async-first (asyncio for I/O; NT-core's Rust hot path remains untouched).

- **LD-25 (CLI subcommand surface — FULL):** All 4 families enabled:
  - `ntv3 strategy {new,validate,deploy,rollback,status,logs,force-exit,restart}`
  - `ntv3 system {health,migrate,backup,restore}`
  - `ntv3 dev {<strategy>,replay <pg-dump>,simulate}`
  - `ntv3 db {migrate,status,rollback}`
- **LD-26 (Manager rewrite approach):** Port routes one-router-at-a-time with parity tests. Build on Phase B's 6-router carve; rewrite each router to v2 quality (no ImportError fallbacks, no docker-passthrough).
- **LD-27 (PG schema during C):** Shared tables; v2 follows v1's schema. Both write to `live_trades`, `order_events`, `metadata` etc. No new tables required.
- **LD-28 (v1 deprecation policy):** Mark every v1 API `@deprecated` immediately (`DeprecationWarning` at first call). Hard-removed at adapter sunset (Month 6 of Phase C).

**Rationale.** LD-13 is the user's explicit override on the C-redesign doc which had recommended TOML; we honour the override. LD-14 + LD-16 together make the SDK ergonomic enough that the "13 follow-up commits per add" metric drops. LD-15 puts a deletion fuse on the adapter, preventing the "two-systems forever" antipattern. LD-25 makes the CLI the primary operator surface (in line with LD-4). LD-26 makes the v2 manager incrementally proven against v1. LD-27 is the most important schema decision: by sharing PG tables we eliminate the dual-schema co-existence risk that the original C-redesign listed as R3.

### 3.5 Governance & safety (LD-29 … LD-32, cross-cutting)

- **LD-29 (Cancel/pivot rules — strict gates per phase):**
  - **Phase A**: If at week 6, `forbid_unknown_fields` is NOT shipped OR migration tool is NOT applied, STOP and triage.
  - **Phase B**: If at week 6 of B, NO strategy has migrated successfully with backtest equivalence + 1-day soak, STOP and reconsider.
  - **Phase C**: If at week 12 of C, v2 SDK + adapter are NOT running ≥1 strategy in parallel with v1, STOP and revert to Phase B as final state.
- **LD-30 (Phase sign-off):** Explicit user sign-off at A→B and B→C boundaries. Engineer writes "Phase X Done" summary; user reviews + signs off in writing.
- **LD-31 (Rollback strategy):** Per-PR short branches (each revertable) + per-phase soft-revert branch + per-strategy `--legacy-on` flag during Phase B and Phase C.
- **LD-32 (Progress communications):** Weekly written digest (1-page) every Friday + comprehensive milestone report at each phase boundary.

### 3.6 Testing & CI (LD-33 … LD-36, cross-cutting)

- **LD-33 (CI DB strategy):** Real PG via `testcontainers-python` for all integration tests. No mocks for DB-touching code.
- **LD-34 (Phase B parity test mechanics):** Pytest-driven backtest harness against last 30d catalog (`tests/migration/test_<strategy>_parity.py`). Runs both v1 and v2 strategy; gate to merge.
- **LD-35 (Local-dev story):** `ntv3 dev <strategy>` runs strategy locally against simulated market data with hot-reload (~2 dev-days for the stub feed).
- **LD-36 (CI gate retroactivity):** Retroactive from day 1. Phase A.1 includes a "sweep day" where all existing strategies are made compliant (`forbid_unknown_fields=True`, MRO drift, gate-registry gaps). Then gates flip to mandatory.

### 3.7 Docs · KPIs · secrets · acceptance (LD-37 … LD-40, cross-cutting)

- **LD-37 (Doc update cadence):** Update `ARCHITECTURE.md` and related platform docs in the same PR that ships the underlying code change. CI fails if known-stale section isn't touched alongside relevant code.
- **LD-38 (Weekly KPIs — all 4 tracked):**
  - Median follow-up commits per new strategy add (today: 13; target: ≤2)
  - Number of FM-## failure families firing in production each week (today: 10; target: ≤2)
  - Hours of engineer time spent on remediation vs feature work (today: ~33%; target: ≤10%)
  - Median time-to-first-stable-trade for new strategies (today: 4-7d; target: <1d post-C)
- **LD-39 (Secret management):** Docker secrets at `/run/secrets/<name>` for production; `.env.local` (gitignored) for dev. CLI tries Docker secrets first, falls back to env vars. Documented precedence in single `secrets.md`.
- **LD-40 (Phase-done acceptance — Set R1):**
  - **Phase A done** = all 4 CI gates green retroactively + Alembic applied + orphan tree deleted + median follow-up commits drops below 5 on next new strategy add.
  - **Phase B done** = all 10 strategies on new SDK with backtest parity + ntv3 CLI working for create/validate/deploy + Settings singleton load-bearing.
  - **Phase C done** = single-file strategy lifecycle + CLI is primary surface + LegacyStrategyAdapter sunset on time + v2 manager replaces v1.

### 3.8 Operational (LD-41 … LD-44, cross-cutting)

- **LD-41 (Branching strategy):** Per-PR short-lived branches, trunk-based. Per-phase tags (`v0.A`, `v0.B`, `v0.C`) mark milestones.
- **LD-42 (Migration environment):** Separate demo Binance account + clone of live PG (refreshed daily). Zero live PnL risk during Phase B/C migration parity soaks.
- **LD-43 (P0 fire urgency):** Week 1 sprint on the 3 currently-firing items:
  - AUD-035 `forbid_unknown_fields=True` on every Config subclass (1 dev-day)
  - AUD-037 `setup-host-dirs.sh` overlay-glob autodiscovery + chown 6 root:root dirs (0.5 dev-day)
  - AUD-009 telegram-relay drop `_load_strategy_yaml`, read from PG (1 dev-day)
  Total ~3 dev-days. Then Phase A.1 proper begins.
- **LD-44 (Operator onboarding):** Two living markdown docs maintained throughout: `STRATEGY_AUTHORING_GUIDE.md` (how to add a strategy in v0.A/v0.B/v0.C) + `OPERATOR_GUIDE.md` (how to operate the system at each milestone). Updated each phase.

---

## 4. Phase A — Stabilise foundations (~7.5 dev weeks @ 100% FTE; ~10–12 calendar weeks @ shared FTE per LD-1)

**Phase A invariant.** Every PR is independently shippable and reversible (`06_comparison_matrix.md §3 Cost/benefit Option A`). The live fleet keeps trading throughout. The four CI gates in LD-18 flip from "off" → "warn" → "block-merge" as their backfill-sweeps complete.

**Phase A entry tag:** `v0.A.0` (cut on day 0).
**Phase A exit tag:** `v0.A` (cut at LD-40 Phase A done acceptance).

### 4.1 Week 1 — Stop the bleeding (the 3 currently-firing P0s per LD-43)

These 3 items are time-locked to Week 1. They are the predicate for everything below: Phase A.1 cannot begin until LD-43's three items are merged.

#### 4.1.1 W1.T1 — AUD-035 `forbid_unknown_fields=True` (1 dev-day)

- **Files touched:** Every `class FooConfig(NautilusConfig, ...)` site across `Nautilus_Strategies/strategies/S{1,2,3,4,5,6,7,8,11}/.../core/config.py` (8 strategy subclasses; 2 internal Config subclasses in `strategies/shared/`). Plus `tests/test_yaml_typo_loud_fail.py` (new file).
- **Sweep step (LD-36):** Run `python -m strategies.shared.validate_yamls --strict` across every live YAML on the dev host **before** flipping the flag in any one Config subclass. Fix uncovered typos in the same PR.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:365-370` (AUD-035 CRITICAL VERIFIED — "single highest-leverage fix in the audit"); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:29-32`.
- **Acceptance assertion:** A misspelled YAML key (`g1_enable: true` for `g1_enabled`) under `strategy:` raises at strategy boot with a message naming the offending key. `tests/test_yaml_typo_loud_fail.py` parametrizes this across all 10 live strategies. Live boot of all 10 containers post-flag must succeed with no typo-induced regression.
- **Rollback note (LD-31):** If a previously-silently-dropped typo creates a real behaviour change on flag flip, revert that single Config class's flag, ticket the underlying typo, redeploy. Per-PR rollback granularity.
- **Doc update (LD-37):** `STRATEGY_ARCHITECTURE.md` "Config Validation" section in same PR; `GATE_REGISTRY.md:14-15` "silent-drop acknowledgement" replaced with "loud-fail enforced".

#### 4.1.2 W1.T2 — AUD-037 setup-host-dirs autodiscovery + chown (0.5 dev-day)

- **Files touched:** `scripts/setup-host-dirs.sh` (rewrite lines 68-71 to glob `strategies.d/*.yml`, mirroring `start.sh:60-63`); `tests/test_log_dirs_match_strategies.py` (new).
- **One-shot backfill:** `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*` to remediate the 6 currently-`root:root` dirs (FM-05 firing now; `00_journey_today.md §1.1` step d).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:377-381` (AUD-037 CRITICAL VERIFIED MANIFESTS NOW; `logs/s2-zvwap-strategy/` empty after 4 days); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:34-37`.
- **Acceptance assertion:** `stat -c '%U:%G' logs/*` shows `$MGR_UID:$MGR_GID` for every overlay alias. `tests/test_log_dirs_match_strategies.py` fails if the YAML set diverges from the on-disk dir set. After 60s of strategy uptime, every overlay alias has a non-empty `strategy.log`.
- **Rollback note (LD-31):** If the new glob discovers a stray `_TEMPLATE.yml.example` and mis-creates a directory, the one-line revert restores the hardcoded 4-tuple; the chown backfill is idempotent.
- **Doc update (LD-37):** `DEPLOYMENT.md` "Host setup" section in same PR.

#### 4.1.3 W1.T3 — AUD-009 telegram-relay metadata reroute (1 dev-day, LD-7)

- **Files touched:** `ops/telegram-relay/queries.py:547-575` (delete `_load_strategy_yaml` + `_flatten_strategy_yaml_config`, ~120 LoC removed); `ops/telegram-relay/commands.py:240` (route `/strategy_config <sid>` through manager's `/api/v1/strategies/{sid}/metadata`); `tests/test_telegram_strategy_config_nonsparse.py` (new). Backfill 7 metadata keys (`account`, `dry_run`, `initial_equity`, `max_long_trades`, `max_short_trades`, `timeframe`, `venue`) for the 9 strategies that today have a 1-row sparse `metadata` per AUD-050.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:223-227` (AUD-009 PARTIALLY-VERIFIED HIGH MANIFESTS NOW; CONFIG_DIR not mounted); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:39-42`. Per LD-7, the explicit user decision is "drop `_load_strategy_yaml` entirely" — the rewrite path, not the simpler mount path.
- **Acceptance assertion:** `/strategy_config s2_zvwap_strategy` (and 8 other strategies) returns 7-key metadata (not 1). `tests/test_telegram_strategy_config_nonsparse.py` parametrized over all 10 strategies asserts `len(reply) >= 7`. AUD-050 PG asymmetry resolved (live `psql` query returns 7 rows per strategy).
- **Rollback note (LD-31):** Per-PR git revert restores the YAML reparse path; the seed migration for the 9 strategies is idempotent and survives.
- **Doc update (LD-37):** `sys_docs/NUI_INTEGRATION_MAP.md` "Telegram relay metadata" section in same PR.

**Week 1 checkpoint @ end of week 1:** 3 firing-now incidents (FM-01 silent drift, FM-05 log loss, FM-09 telegram sparse) resolved live. AUD-051 health divergence indirectly addressed via the strategy_id collapse coming in A.1. **At the close of Week 1, AUD-035 / AUD-037 / AUD-009 are SHIPPED but the rest of LD-18's CI gates are still off.**

### 4.2 Phase A.1 (weeks 2-3) — Day-1 sweep + foundational gates (LD-18, LD-36)

Total ~5 dev-days, ~2 calendar weeks at shared FTE. Phase A.1 introduces the four CI gates from LD-18 and enforces them retroactively per LD-36.

#### 4.2.1 A1.T4 — AUD-040 strategy_id 5-source agreement gate (LD-18 (b); 1 dev-day)

- **Files touched:** `tests/test_w_strategy_id_agreement.py` (new — iterates `strategies.d/*.yml`, extracts `services.*.environment.NAUTILUS_UI_STRATEGY_ID` + `services.*.labels.nautilus.strategy_id`, loads the strategy YAML's `nui.strategy_id`, imports the dataclass to read its `nui_strategy_id` default, and asserts all 4 match). Optionally drop YAML `nui.strategy_id` key + dataclass `nui_strategy_id` default + init SQL seed and rely on overlay env + PG runtime UPSERT (2 sources, per `06_comparison_matrix.md §1`).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:391-393` (AUD-040 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:49-52`.
- **Acceptance assertion:** Test runs in CI; first run is green (audit verified live-PG agreement for all 10 strategies as of 2026-05-20). Any future strategy add or rename that drifts the 5 sources fails this test.
- **Doc update (LD-37):** `STRATEGY_DEPLOYMENT.md` "Strategy ID propagation" section.

#### 4.2.2 A1.T5 — AUD-036 GATE_REGISTRY uniformity gate (LD-18 (c); 1 dev-day)

- **Files touched:** `tests/test_w_gate_registry_uniformity.py` (new); `strategies/S4/.../strategy_config.yaml` (add 2 gates: `g7_volume_sort_enabled`, `gvwap_macro_enabled`); `strategies/S5/.../strategy_config.yaml` (add 4 gates: `g7_volume_sort_enabled`, `gvwap_macro_enabled`, `gvwap_dev_enabled`, `gvwap_width_enabled`). Per the verified audit, all added gates default `false` to preserve current behaviour.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:371-375` (AUD-036 PARTIALLY-VERIFIED CRITICAL; S4 also missing `gvwap_macro_enabled`); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:98-101`.
- **Acceptance assertion:** For each `strategies/<Sxx>/.../strategy_config.yaml`, every key in `GATE_REGISTRY.md` is present. `grep -c '_enabled' strategy_config.yaml` returns the same count for every live strategy.
- **Doc update (LD-37):** `GATE_REGISTRY.md` updated to reflect the canonical 16 keys (correction from the audit's prior 17 over-claim, which double-counted `upnl_stream_enabled`).

#### 4.2.3 A1.T6 — AUD-006 + AUD-047 mixin MRO + signature snapshot gate (LD-18 (d); 2 dev-days)

- **Files touched:** `tests/test_mixin_mro_canonical.py` (new — parametrized over all live strategy classes; asserts `(OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)` MRO order); `tests/test_shared_mixin_signatures.py` (new); `tests/snapshots/mixin_signatures.json` (new — snapshot of every public method signature in `strategies/shared/{sl_gate_mixin,position_metadata_mixin,order_lifecycle_mixin,daily_pnl_kill_mixin}.py`); pre-commit hook in `.pre-commit-config.yaml` to fail if snapshot drifts without explicit bump.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:181-185` (AUD-006 PARTIALLY-VERIFIED MED); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:421-423` (AUD-047 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:108-111`.
- **Acceptance assertion:** Test passes on `main`. A deliberate `_sl_on_btc_bar` rename to `_sl_on_btc_bar_v2` without bumping the snapshot fails CI. (This is the gate that would have caught FM-11's 18h S3 outage at write-time per `02_failure_modes_history.md` line 287.)
- **Sweep step (LD-36):** Retrofit S1V1/S1V1C/S6/S11 to add `SLGateMixin` + `DailyPnLKillMixin` to their MRO if not already present (the canonical 5-mixin chain is `OrderLifecycleMixin + PositionMetadataMixin + SLGateMixin + DailyPnLKillMixin + Strategy`; current outliers gained `OrderLifecycleMixin` but per `AUDIT_NT-V3_2026_05_20_VERIFIED.md:185` "current gap is now `SLGateMixin` + `DailyPnLKillMixin`").
- **Doc update (LD-37):** `strategies/shared/MIXIN_ORDER.md:94-99` updated to canonical 4 (was 3) and "Current MRO" column refreshed.

#### 4.2.4 A1.T7 — `forbid_unknown_fields` enforcement gate (LD-18 (a); covered by W1.T1)

W1.T1 ships the coverage; this Phase A.1 task adds the CI gate that asserts every Config subclass has the flag set. Net 0.5 dev-day for the gate (the coverage sweep is already in W1.T1).

- **Files touched:** `tests/test_forbid_unknown_fields_coverage.py` (new).
- **Acceptance assertion:** `find Nautilus_Strategies/strategies -name "config.py" -exec grep -L "forbid_unknown_fields" {} +` returns 0 hits. Test parametrized over each Config subclass asserts `getattr(cls, "__msgspec_config__", {}).get("forbid_unknown_fields") is True` (or the equivalent post-Pydantic-v2 marker once LD-9 lands in Phase B).

**Phase A.1 checkpoint @ end of week 3:**
- 4 of 4 CI gates per LD-18 are **shipped and green retroactively** on `main`.
- All 10 live strategies have been swept-into-compliance per LD-36 (no outstanding MRO drift; no missing gate fields in S4 or S5; no `forbid_unknown_fields` gap; no strategy_id 5-source drift).
- Live-fleet behavior unchanged: no PnL deviation > 1σ from prior 30-day window.

### 4.3 Phase A.2 (weeks 4-5) — Orphan deletion + DSN consolidation + Alembic (LD-17, LD-19)

Total ~7 dev-days, ~2 calendar weeks at shared FTE.

#### 4.3.1 A2.T1 — AUD-001 + AUD-NEW-A orphan tree deletion (1 dev-day, LD-19)

**Per LD-19, this lands as TWO commits in the SAME PR. The doc-update commit must precede the code-deletion commit so git blame reads `intent → execution`.**

- **PR commit 1 (docs first):** Update `docs/sys_docs/ARCHITECTURE.md:141-145` (remove `strategy_actor/` from the tree diagram), `docs/STRATEGY_DEPLOYMENT.md:58` and `:92-93` (remove "must agree with orphan" copy), `docs/SDK_INTEGRATION.md:658` (point at canonical strategies-repo path).
- **PR commit 2 (code deletion):** `rm -rf /home/neelesh/NT-V3/strategy_actor/` (11,330 LoC, 25 .py files). `nui/manager/manager.py:91-100` collapses from the 2-tier `try/except` to a single canonical `from strategies.shared.symbol_normalization import normalize_logical_symbol` with one guarded ImportError handler falling to `_fallback_normalize_logical_symbol` + a `log.warning(...)` line. Move `tests/test_nui_bridge_race_guard.py` to `Nautilus_Strategies/strategies/shared/tests/`. Add `tests/test_no_orphan_imports.py` (asserts `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:114-146` (AUD-001 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:187-207` (AUD-NEW-A VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:44-47`; `01_complexity_inventory.md L4-09`.
- **Acceptance assertion:** `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0 hits. `du -sh /home/neelesh/NT-V3/strategy_actor` returns "No such file or directory". Manager UI symbol normalization still renders correctly (Playwright smoke).
- **Rollback note:** Single PR revert restores the orphan tree AND the 4 doc cites. The git history records "doc updated first, then code deleted" — intent is provable.

#### 4.3.2 A2.T2 — AUD-025 canonical DSN resolver (2 dev-days)

- **Files touched:** `nui/sdk/dsn.py` (new — `resolve_dsn(kind: Literal["strategy","trading_ops","marketdata"]) -> str` raises `RuntimeError` on empty/missing); ~21 caller migrations across `nui/manager/{db,upnl_stream,pg_endpoints,pg_trades}.py`, `nui/sdk/{pg_healer,pg_trade_writer}.py`, `ops/telegram-relay/{queries,commands_writer,pg_live_trades}.py`, `ops/health-monitor/health_monitor.py`, `strategies/shared/{universe_discovery,circuit_breaker}.py`, S1/S6/S7/S11 local `_read_pg_dsn()` instances. Per LD-31, exceptions are documented inline with `# OK: writer:<reason>` comments (e.g. a test fixture that mocks PG); CI lint asserts no new bare resolver is added without that comment.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:315-319` (AUD-025 VERIFIED HIGH — ≥22 resolvers, audit underclaimed by ~9); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:63-66`; `01_complexity_inventory.md L2-01`.
- **Acceptance assertion:** `grep -rn "POSTGRES_DSN_FILE\|TRADING_OPS_DSN_FILE\|pg_strategy_dsn" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` shows uses confined to `dsn.py` + tests. `resolve_dsn` raises on empty (verified by unit test). The S3 18h crash class (`feedback_pg_dsn_resolution.md`) cannot recur.
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md` "DSN resolution" section + `DEPLOYMENT.md` "Secrets" section, same PR.

#### 4.3.3 A2.T3 — AUD-021 + AUD-023 Alembic + ledger (LD-17; 3 dev-days)

- **Files touched:** `postgres/init/00a_schema_migrations.sql` (new — creates `schema_migrations(filename TEXT PK, applied_ts TIMESTAMPTZ, checksum TEXT)`); every existing init file gets an appended `INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql', md5(file_contents)) ON CONFLICT DO NOTHING`; `scripts/init-db.sh` flipped to `-v ON_ERROR_STOP=1` and `||{}` swallow blocks removed; `alembic/` (new directory; baseline `001_baseline.py` matches current schema state); `tests/test_pg_indexes_present.py` (new — boot-time freshness gate per LD-17); `nui/manager/db.py` (boot-time `assert_alembic_at_head()` check that refuses to serve if Alembic head ≠ DB head).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:291-307` (AUD-021 + AUD-023 PARTIALLY-VERIFIED HIGH; ledger absent; init=33 not 36); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:162-165`; `01_complexity_inventory.md L2-04, L2-05`. Note the audit's AUD-020 was REFUTED; we do NOT have an "apply migration 36" task in A.2 because the index is already present in production per `AUDIT_NT-V3_2026_05_20_VERIFIED.md:279-289`.
- **Acceptance assertion:** Fresh PG bootstrap from a clean volume produces a `schema_migrations` row per init file with matching checksum. A deliberately broken migration (`INSERT INTO nonexistent_table ...`) causes `docker compose up postgres` to exit non-zero. `alembic current` matches the expected head. `ARCHITECTURE.md:694` "28 init scripts" updated to dynamic count (live: 33).
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md` "PG schema management" section + `BUILD_PROCESS.md` migration section.

**Phase A.2 checkpoint @ end of week 5:** Orphan tree gone (-11,330 LoC); one canonical DSN resolver in `nui/sdk/dsn.py`; Alembic ledger live; deliberately-broken migrations fail loudly. Sources-must-agree count drops 15 → ~12.

### 4.4 Phase A.3 (weeks 6-8) — Manager carve + single-writer + dead code (LD-5, LD-6)

Total ~13 dev-days, ~3 calendar weeks at shared FTE. Tightest stretch of Phase A.

#### 4.4.1 A3.T1 — AUD-002 manager carve into 6 APIRouter modules (LD-5; 5 dev-days)

- **Files touched:** `nui/manager/routers/__init__.py` (new); `nui/manager/routers/auth.py` (new, ≤30 endpoints), `routers/strategies.py`, `routers/trades.py`, `routers/admin.py`, `routers/sse.py`, `routers/system.py` (each new, all ≤30 endpoints). `nui/manager/manager.py` shrinks from 5,327 LoC to ≤800 LoC of lifespan + SSE wiring + `app.include_router()` calls. Module-scope globals (`_sse_queues`, `_sse_metrics`, `_pg_conn`, `_redis_revoke`) re-exported from `manager.py` until all routes are moved (per `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:75` risk mitigation).
- **Sequence:** One PR per router, sequenced (auth → admin → sse → system → strategies → trades). Trades last because it touches the bridge contract that A.3 T2 also refactors.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:148-160` (AUD-002 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:73-76`; `01_complexity_inventory.md L1-01`.
- **Acceptance assertion:** `wc -l nui/manager/manager.py` ≤ 800. `grep -c "APIRouter" nui/manager/routers/*.py` = 6. Endpoint count per file ≤ 30. Public + admin endpoint smoke tests still pass (`tests/test_manager_smoke.py`). Playwright auto-screenshot verification of v3 dashboard per `~/.claude/skills/ui-designer/assets/playwright-verification.md`.
- **Rollback note:** Per-router revert. If carving `routers/strategies.py` breaks the SSE event handler that lives in `manager.py`, revert that one router; the previous 5 stay shipped.

#### 4.4.2 A3.T2 — AUD-019 + AUD-024 single-writer enforcement (LD-6; 5 dev-days)

- **Files touched:** All `INSERT INTO live_trades`/`UPDATE live_trades`/`DELETE FROM live_trades`/`INSERT INTO order_events`/`INSERT INTO metadata` writes outside `strategies/shared/nui_bridge_actor.py` get migrated to a `nui_commands` queue entry, with the bridge dequeuing and writing. The 3 `manager.py` UPDATE/DELETE sites on `live_trades` (`:1649, :5271, :5308`), the SDK `PgTradeWriter` (`nui/sdk/pg_trade_writer.py`), the `pg_healer.py` (consolidated into the bridge cycle), and the 12 metadata writers all become `nui_commands` producers. `tests/test_single_writer_live_trades.py` adds a CI grep gate: `grep -rn "INSERT INTO live_trades\|UPDATE live_trades\|DELETE FROM live_trades" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` must return hits only inside `strategies/shared/nui_bridge_actor.py` OR be tagged with `# OK: writer:<reason>` (per LD-6).
- **Mandatory 24h soak after deploy.** Run on the demo Binance environment (LD-42) first; if fill-latency p95 holds within 1σ of baseline, promote to live.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:273-277` (AUD-019 PARTIALLY-VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:309-313` (AUD-024 PARTIALLY-VERIFIED HIGH — bridge ON CONFLICT now bounded to transaction rollback because AUD-020 unique index IS present); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:68-71`; `01_complexity_inventory.md L1-06, L2-02`. LD-29 cancel rule: if soak shows latency regression >1σ, defer A3.T2 to Phase B/C; the carve in A3.T1 and the signature tests in A1.T6 stay shipped.
- **Acceptance assertion:** Grep test returns no untagged writers outside the bridge. Live PG dual-write soak shows zero divergence over 24h. Fill-latency p95 unchanged. `tests/test_w_single_writer_audit.py` re-runs nightly.
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md:550` "manager never writes" line corrected to "bridge is sole writer; all other producers go via `nui_commands`."

#### 4.4.3 A3.T3 — AUD-048 silent ImportError lint sweep (1 dev-day)

- **Files touched:** Custom ruff rule (`tools/ruff_rules/nt001_no_silent_import_error.py`); sweep across 76 sites (orphan delete in A.2 already removed 17+ in `manager.py`). Surviving necessary `except ImportError` handlers tagged `# OK: import-tolerance:<reason>` per LD-6's "documented exceptions" pattern.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:425-427` (AUD-048 VERIFIED MED); `01_complexity_inventory.md L1-05, L4-06`.
- **Acceptance assertion:** `grep -c "except ImportError" $(find . -name "*.py" -not -path "*/nautilus_core/*" -not -path "*/__pycache__/*" -not -path "*/tests/*")` ≤ 5 documented sites with `# OK:` annotations.

#### 4.4.4 A3.T4 — AUD-007 dead `pg_notify('force_exit')` handler removal + ARCHITECTURE.md §3.2 rewrite (1 dev-day)

- **Files touched:** Delete the `LISTEN force_exit` branch from `strategies/shared/nui_bridge_actor.py:1112-1143` (~60 LoC of dead code); rewrite `docs/sys_docs/ARCHITECTURE.md:220-245` §3.2 to reflect the actual SDK PG-polling flow (the documented `pg_notify("manager_command", …)` → `_on_manager_command` path does not exist in code — D-6 in `AUDIT_NT-V3_2026_05_20_VERIFIED.md:90`). Per LD-37, doc update lands in the same PR.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:211-215` (AUD-007 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:83-86`; `01_complexity_inventory.md L1-04`. Also updates user-memory `reference_nui_command_flow_architecture.md`.
- **Acceptance assertion:** `grep -rn "pg_notify('force_exit')" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` returns 0. `grep -rn "_on_manager_command" /home/neelesh/NT-V3 --include="*.py"` returns 0 (was always 0; now the doc agrees).

**Phase A.3 checkpoint @ end of week 8:**
- `nui/manager/manager.py` ≤ 800 LoC; 6 routers in place.
- Bridge is sole writer of `live_trades`/`order_events`/`metadata` (LD-6 lint enforced; 24h soak validated).
- Dead `pg_notify('force_exit')` handler removed; ARCHITECTURE.md §3.2 corrected.
- Silent ImportError sites down from 76 → ≤5 (documented).

### 4.5 Phase A.4 (weeks 9-10) — Polish: sidecar + V2 dashboard + dead handlers (LD-8, LD-20)

Total ~6 dev-days, ~2 calendar weeks at shared FTE (parallelisable items).

#### 4.5.1 A4.T1 — AUD-003 V2 dashboard deletion (LD-20; 1 dev-day)

- **Files touched:** `nui/manager/ui_assets.py` (delete `_get_dashboard_html_v2` — ~6,290 LoC); `nui/manager/manager.py:2852-2857` (delete `/v2` route); `nui/manager/static/vendor/` (delete entire directory; 4.3 MB of vendored Babel/React); `CHANGELOG.md` records the rollback SHA "V2 dashboard rollback (deprecated)".
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:162-167` (AUD-003 VERIFIED HIGH); `01_complexity_inventory.md L1-02`.
- **Acceptance assertion:** `ui_assets.py` ≤ 430 LoC; `manager.py` has no `/v2` route or V2 import; `du -sh nui/manager/static/vendor/` returns "No such file or directory"; manager Docker image rebuilds smaller by ~4.3 MB.

#### 4.5.2 A4.T2 — AUD-046 shared instrument-provider sidecar (LD-8; 3 dev-days)

- **Files touched:** `docker-compose.yml` adds `nt-v3-instrument-provider` service; `ops/instrument-provider/{Dockerfile,server.py,client.py}` (new); strategy runner `strategies/run.py` swaps `InstrumentProviderConfig(load_all=True)` for `load_ids=[<universe>]` against the sidecar's published cache; loose-coupled fallback to direct Binance when sidecar down, with a `log.warning(...)` and `prometheus_counter.inc()`.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:417-419` (AUD-046 VERIFIED HIGH MANIFESTS NOW — s4-ralli-v1, s1-vd-v12-bidir zombies); `01_complexity_inventory.md L4-04` (instrument fan-out is a SEPARATE problem from the container-topology choice). Per LD-8, this lands in A.4 (not A.1) to eliminate the -1003 storm before Phase B begins.
- **Acceptance assertion:** Across all 10 strategies in any 24h window, total Binance `/exchangeInfo` requests ≤ 24 (was 10+ per restart). `nt-v3-s4-ralli-v1` exits zombie state. `docker logs nt-v3-s4-ralli-v1 --since 1h | grep -c -1003` < 5.

#### 4.5.3 A4.T3 — AUD-049 `op_id UNIQUE` on `nui_commands` (1 dev-day)

- **Files touched:** Alembic migration `002_nui_commands_op_id_unique.py` (adds `op_id TEXT` column + partial unique index `WHERE status IN ('pending','processing')`); both writers (`manager.py:2275, 2656` and `ops/telegram-relay/commands_writer.py:109`) compute `op_id = sha256(strategy_id + command + sorted_payload_json + floor(ts/window))` with a 5-second window.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:429-431` (AUD-049 VERIFIED MED); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:93-96`; `01_complexity_inventory.md L2-09`.
- **Acceptance assertion:** Test scenario "operator double-clicks force_exit within 5s" results in 1 row in `nui_commands`, 1 SDK callback firing.

#### 4.5.4 A4.T4 — AUD-038 overlay-glob helper extraction (0.5 dev-day)

- **Files touched:** `scripts/lib/_overlay_args.sh::collect_overlay_args()` (new helper); `start.sh:60-63`, `stop.sh:13`, `restore.sh:54`, `emergency-restart.sh:39`, `preflight.sh:99-101` all replaced with `source scripts/lib/_overlay_args.sh; collect_overlay_args [--include-examples|--exclude-examples]`.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:383-385` (AUD-038 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:103-106`.

#### 4.5.5 A4.T5 — AUD-008 strategy-keyed lifecycle endpoints (0.5 dev-day for the API; manager carve A3.T1 already did the route extraction)

Defer the bulk of the lifecycle-endpoint work to Phase B's CLI build (LD-12) where the `ntv3 strategy {restart,pause,resume,logs}` verbs flow into a new strategy-keyed API. In A.4, only the V3 JSX client gets a thin shim that maps strategy aliases → docker container names internally, keeping the docker-passthrough endpoints behind a feature flag for one release.

- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:218-221` (AUD-008 PARTIALLY-VERIFIED CRITICAL — endpoint count revised 9→5); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:88-91`.

**Phase A.4 checkpoint @ end of week 10:** V2 dashboard + vendored JS gone; shared instrument sidecar eliminating cold-start -1003 storms; `nui_commands` idempotent; overlay-glob helper consolidated; dashboard reads strategy-keyed lifecycle (Telegram still backward-compatible).

### 4.6 Phase A cancel/pivot gate (week 6 check) — LD-29

**Verifiable assertion (cited verbatim from LD-29):**

> If at week 6, `forbid_unknown_fields` is NOT shipped OR migration tool is NOT applied, STOP and triage.

Concretely:
1. By end of week 6, `tests/test_forbid_unknown_fields_coverage.py` must be green on `main` AND each of the 10 strategy Config subclasses must have `forbid_unknown_fields=True` set AND `tests/test_yaml_typo_loud_fail.py` parametrized across all 10 strategies must be green (per W1.T1 / A1.T7).
2. By end of week 6, `alembic current` against live PG must equal the expected head AND `tests/test_pg_indexes_present.py` must be green AND `init-db.sh` runs with `ON_ERROR_STOP=1` (per A2.T3).

If either assertion fails at week 6, the engineer writes a 1-page triage memo to the user. The user decides: (a) extend Phase A by 2 weeks; (b) keep going on weeks 7–8 polish in parallel with triage; (c) pause Phase A entirely.

### 4.7 Phase A acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase A is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| A-1 | All 4 CI gates from LD-18 green retroactively | `tests/test_yaml_typo_loud_fail.py`, `tests/test_w_strategy_id_agreement.py`, `tests/test_w_gate_registry_uniformity.py`, `tests/test_mixin_mro_canonical.py` + `tests/test_shared_mixin_signatures.py` |
| A-2 | Alembic ledger applied; `001_baseline.py` matches current schema | `alembic current` == expected head; `psql -c "SELECT count(*) FROM schema_migrations"` matches init-file count (33 currently) |
| A-3 | Orphan tree (`strategy_actor/`) deleted; 4 docs updated | `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` = 0; ARCHITECTURE.md/STRATEGY_DEPLOYMENT.md/SDK_INTEGRATION.md updated |
| A-4 | Median follow-up commits drops below 5 on next new-strategy add (measured 2 weeks post-A) | `git log --since=$ADD_COMMIT --grep="fix:" strategies/S$NEW/` count ≤ 5 |
| A-5 | V2 dashboard + vendor JS deleted | `ui_assets.py` ≤ 430 LoC; no `/v2` route |
| A-6 | Sidecar live; `/exchangeInfo` total requests ≤ 24/24h | Prometheus query against sidecar metrics |
| A-7 | Manager carved to 6 routers; `manager.py` ≤ 800 LoC | `wc -l` |
| A-8 | Bridge is sole writer; CI grep test green | `tests/test_single_writer_live_trades.py` green for ≥7 days |
| A-9 | Dead `pg_notify('force_exit')` handler gone; ARCHITECTURE.md §3.2 rewritten | grep + doc-stale-section CI gate |
| A-10 | KPI snapshot at A-done captured in weekly digest | `lifecycle_complexity_2026_05_20/digest_<DATE>_phase_A_done.md` |

The engineer writes "Phase A Done" summary; user signs off in writing (per LD-30). On sign-off, cut tag `v0.A` per LD-41. Phase B begins at the next sprint boundary.

---

## 5. Phase B — Reshape the seams (~12 dev weeks; ~15–17 calendar weeks @ shared FTE per LD-1)

**Phase B invariant.** All 10 strategies keep running unchanged throughout B.1; one-by-one migration with backtest equivalence + 1-day soak per LD-3 (escalated to LD-22's strict per-bar matching for parity proof). Per LD-29, B is cancellable at week 6.

**Phase B entry tag:** `v0.A` (Phase A complete, signed off).
**Phase B exit tag:** `v0.B`.

### 5.1 Phase B.1 (weeks 1-4 of B) — CLI scaffolding + new config schema (LD-9, LD-12, LD-23, LD-24)

Total ~16 dev-days, ~4 calendar weeks at 100% FTE; ~5–6 calendar weeks at shared FTE.

#### 5.1.1 B1.T1 — Pydantic v2 Settings singleton (LD-9, LD-24; 3 dev-days)

- **Files touched:** `nui/sdk/settings.py` (new — Pydantic v2 `BaseSettings` model with `binance.*`, `pg.*`, `redis.*`, `paths.*` namespaces); module-level `Settings.load()` invoked at boot; read-only attribute access thereafter (per LD-24's explicit "from ntv3.runtime import Settings; Settings.pg_dsn"). `nui/sdk/dsn.py::resolve_dsn` (from A.2) thin-wraps `Settings.pg_dsn(kind)`.
- **Citation:** `04_redesign_option_B_aggressive.md §4.2 B-DB-1`; `06_comparison_matrix.md §2 FM-02 "IMP — Settings singleton DI-injected; lint rule NT003 bans bare DSN reads"`.
- **Acceptance assertion:** All previously-canonical resolver call sites import from `Settings`. `Settings._frozen is True` post-`load`; mutation attempts raise `AttributeError`. CI lint rule `NT003` flags any `os.environ.get("POSTGRES_DSN")` outside `nui/sdk/settings.py` + tests.

#### 5.1.2 B1.T2 — `ntv3` CLI MVP (LD-12; 5 dev-days)

- **Files touched:** `ntv3/__init__.py` (new — Typer-based CLI); `ntv3/strategy/new.py` (scaffolds 4 files for a new strategy: `core/config.py`, `<Strategy>_NT.py`, `strategy_config.yaml`, `STRATEGY.md`); `ntv3/strategy/validate.py` (runs the 6 LD-18-aligned checks: gate uniformity, MRO snapshot, mixin signature snapshot, strategy_id derivation, `forbid_unknown_fields`, DSN-loader uniqueness); `ntv3/strategy/deploy.py` (overlay generation, log dir creation, PG seed). Per LD-12, lifecycle ops (`restart`, `pause`, etc.) stay in dashboard during Phase B and only join the CLI in Phase C per LD-25.
- **Acceptance assertion:** `ntv3 strategy new S99 --template demo` produces 4 files matching `strategies/demo_strategy/` template. `ntv3 strategy validate S99` runs the 6 checks. `ntv3 strategy deploy S99 --env demo` overlay-creates and seeds a `s99-demo` container.

#### 5.1.3 B1.T3 — `strategy_config.yaml` auto-generation from dataclass (LD-10; 2 dev-days)

- **Files touched:** `strategies/shared/dump_defaults.py` (existing per AUD-039 fix design extended); `ntv3 strategy regen-yaml <alias>` invokes it; CI lint `tests/test_yaml_matches_dataclass.py` asserts every key in the operator-editable overlay overlays a known dataclass field.
- **Citation:** `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:118-121`; `06_comparison_matrix.md §2 FM-04`.

#### 5.1.4 B1.T4 — Parity test scaffold (LD-22, LD-34; 3 dev-days)

- **Files touched:** `tests/migration/_parity_harness.py` (new — Pytest fixture that runs both v1 and v2 strategy code against the last 30d catalog, records per-bar gate decisions + entry/exit timestamps + PnL, asserts the LD-22 strict equality rules: per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp on last 30d); `tests/migration/test_<strategy>_parity.py` template.
- **Citation:** LD-22, LD-34; `04_redesign_option_B_aggressive.md §6.2` "48-hour soak comparing per-bar decisions".

#### 5.1.5 B1.T5 — `STRATEGY_AUTHORING_GUIDE.md v2` + `OPERATOR_GUIDE.md v2` (LD-44; 1 dev-day)

- Author v2 of both docs. v2 of the authoring guide explains the dataclass-as-truth pattern, `forbid_unknown_fields=True`, the `ntv3 strategy regen-yaml` flow, the canonical 4-mixin (about to be 0-mixin) chain. v2 of the operator guide explains `ntv3 strategy new/validate/deploy` and the dashboard's continued role for lifecycle ops.

**Phase B.1 checkpoint @ end of week 4:** New tooling exists; `Settings` singleton is the only canonical resolver; `ntv3` CLI MVP working; parity harness scaffolded; dataclass-as-truth + auto-YAML generator working on the `demo_strategy` template. Live fleet unchanged.

### 5.2 Phase B.2 (weeks 5-10 of B) — Migrate 5 strategies + composition collapse (LD-11, LD-21, LD-22)

Total ~24 dev-days, ~6 calendar weeks at 100% FTE; ~7–9 calendar weeks at shared FTE.

**Migration order (LD-21, "lowest-failure first → highest last"):**

| Order | Strategy | Slot | Today's failure-count rank (`02_failure_modes_history.md` Table B) | Effort estimate |
|---|---|---|---|---|
| 1 | S6 AT-V11 | s6-at-v11-ho | 8 (lowest) | 1 week (best case for the SDK shakedown) |
| 2 | S1V1 (s1-vd) | s1-vd | 10 | 1 week |
| 3 | S2 ZvwapStrategy | s2-zvwap-strategy | 7 | 1 week (validates dataclass-as-truth poster-child path per AUD-039 / FM-01) |
| 4 | S7 VisionDonchanD | s7-visiondonchand | 7 | 1 week (co-located SLBT batch with S8) |
| 5 | S8 ElliotV5HO 5m | s8-elliotv5ho-5m | 8 | 1 week |

**Per-strategy migration steps (LD-22, LD-31, LD-42):**

1. Branch `migrate/<alias>` in `Nautilus_Strategies` (per LD-41).
2. Run `ntv3 strategy migrate <alias>` to generate a diff (old YAML/dataclass → new dataclass-as-truth + auto-generated YAML + composed-service collapse).
3. Manual review of diff (typically <40 lines).
4. Run `ntv3 strategy validate <alias>` (6 checks from B.1.T2).
5. **Backtest equivalence run** against last 30d catalog (LD-22): per-bar gate decisions 100% match + every entry/exit timestamp+symbol+side matches + PnL within 1bp. Per LD-34, the gate file is `tests/migration/test_<strategy>_parity.py`; merge is blocked until the gate passes.
6. Deploy in parallel as `<alias>-v2` container on **demo Binance + cloned PG** (LD-42; refreshed daily, zero live PnL risk).
7. **1-day soak** comparing the v2 container against the v1 reference (per LD-3); cut over once equivalence proven; reconcile open positions via the bridge's existing `_project_cache_to_pg`.
8. Per-strategy `--legacy-on` flag (LD-31) is preserved through B.2 and B.3 for instant rollback; the legacy code path stays in tree, gated behind `if Settings.legacy_on(<alias>)`.

**Parallel work: full mixin collapse to composition (LD-11; 8 dev-days, runs during weeks 5-9 of B):**

- `nautilus_sdk/strategy_base.py` (new — `StrategyBase` is a 2-layer class: NT-core `Strategy` + lifespan/wiring).
- `nautilus_sdk/services/sl_gate.py`, `daily_pnl_kill.py`, `order_lifecycle.py`, `position_metadata.py` (new — each is a composed service that the migrated strategy class instantiates and dispatches via typed hooks).
- The 4 mixins (`SLGateMixin`, `DailyPnLKillMixin`, `OrderLifecycleMixin`, `PositionMetadataMixin`) stay in `strategies/shared/` as deprecated re-exports for one release after B.3 completes (per `04_redesign_option_B_aggressive.md §6.3` retirement step). Each gains `warnings.warn(..., DeprecationWarning)` on import (per LD-28's pattern, applied to the mixin chain in B's interim phase).

**Phase B.2 checkpoint @ end of week 10:** 5 of 10 strategies migrated to v2 (S6, S1V1, S2, S7, S8). Composition services live alongside the deprecated mixin chain. Settings singleton load-bearing for migrated cohort. Backtest parity per-strategy = green; 1-day soak per LD-3 passed for each.

### 5.3 Phase B.3 (weeks 11-12 of B) — Migrate remaining 5 + retire shim (LD-21, LD-22, LD-31)

Total ~10 dev-days, ~2 calendar weeks at 100% FTE; ~3 calendar weeks at shared FTE.

**Migration order (LD-21, continuing the lowest-failure-first ladder):**

| Order | Strategy | Slot | Today's failure-count rank | Notes |
|---|---|---|---|---|
| 6 | S3 Machete v8b | s3-machete-v8b | 9 | Last of the SLBT cohort batch |
| 7 | S5 ElliotV5HO 30m | s5-elliot-v5ho-30m | 9 | Late-port lineage; FM-01 / FM-06 / BNB-burn `STRATEGY_MODE` patch already shipped |
| 8 | S11 NS4DCA SPOT | ns4dca-ctl | 9 | SPOT path; exercises `execution.reduce_only_on_close` correctly first time |
| 9 | S1V1C s1-vd | s1-vd-v12-bidir | 7 (but currently zombie per FM-06) | After AUD-046 sidecar in A.4 it's de-zombied |
| 10 | S4 RalliV1 | s4-ralli-v1 | 11 (highest; currently crash-looping per `00_journey_today.md §1.2`) | Last; expects the hardest cutover; may need Phase 3.1.17 signing-unification dependency (per memory `project_nt_v3_signing_unification.md`) to be in place |

**S4 RalliV1 special handling:** per `00_journey_today.md §1.2`, S4 is in a hard crash loop today (BNB-burn `NotImplementedError` pending NT-core `BinanceHttpClient` wiring per Phase 3.1.17 epic). The migration target is therefore "fix the BNB-burn HTTP-client wiring AND port to v2 SDK in the same window". This may require ~1 additional week if the signing-unification epic is not already shipped by the time we reach Order 10. The cancel-rule per LD-29 applies: if S4 is still blocked at week 14 of B, escalate to user and treat S4 as a permanent v1-stack tenant.

**Retire the mixin shim:** once all 10 strategies are on `StrategyBase` + composed services, delete the deprecated `OrderLifecycleMixin/PositionMetadataMixin/SLGateMixin/DailyPnLKillMixin` re-exports from `strategies/shared/`. Per `01_complexity_inventory.md L3-11` and `04_redesign_option_B_aggressive.md §6.3` step B.3.4, this is the last act of Phase B.

**Phase B.3 checkpoint @ end of week 14 (LD-1 stretch on the 12 nominal dev-weeks):** 10 of 10 strategies migrated. Mixin shim retired. `setup-host-dirs.sh` deleted (replaced by `ntv3 strategy deploy`'s atomic dir/PG/secret creation). `NT_V3_SCHEMA_VERSION=v2` is default. Manager monolith legacy paths retired.

### 5.4 Phase B cancel/pivot gate (week 6 of B) — LD-29

**Verifiable assertion (cited verbatim from LD-29):**

> If at week 6 of B, NO strategy has migrated successfully with backtest equivalence + 1-day soak, STOP and reconsider.

Concretely: by end of B week 6, at least S6 (AT-V11) must have completed:
- `tests/migration/test_s6_at_v11_parity.py` green per LD-22 (per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp).
- 1-day soak per LD-3 on the demo Binance + cloned PG environment per LD-42.
- Live cut-over on `nt-v3-at-v11-ho-v2` container (which becomes `nt-v3-at-v11-ho` after the v1 container is stopped).

If S6 has not migrated by week 6 of B, the engineer writes a 1-page triage memo. The user decides: (a) extend B.2 by 2 weeks; (b) drop the composition collapse (LD-11) from B and ship only the CLI + Settings; (c) STOP Phase B and accept Phase A as the final state. Per `07_roadmap_per_option.md §2 cancel/pivot rules`, ~80% of B.1 work is reusable as Phase A polish if option (c) is taken.

### 5.5 Phase B acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase B is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| B-1 | All 10 strategies on new SDK + backtest parity ≤1bp PnL drift | `tests/migration/test_<all-10>_parity.py` green; LD-22 strict equality |
| B-2 | `ntv3` CLI working for `new/validate/deploy` (LD-12) | `ntv3 strategy new S99 && ntv3 strategy validate S99 && ntv3 strategy deploy S99 --env demo` succeeds end-to-end |
| B-3 | Settings singleton load-bearing; lint bans bare resolvers | `grep -rn "os.environ.get(\"POSTGRES" --include="*.py"` outside `nui/sdk/settings.py` = 0; ruff `NT003` rule active |
| B-4 | 5-mixin chain retired; composition services in place | `grep -rn "OrderLifecycleMixin\|SLGateMixin\|DailyPnLKillMixin\|PositionMetadataMixin" --include="*.py"` shows only deprecated re-exports + test fixtures; `nautilus_sdk.services.*` is the canonical import path |
| B-5 | KPI snapshot at B-done captured in weekly digest | Median follow-up commits per add ≤ 5 (target ≤2 still aspirational pre-C); failure families firing ≤ 4 (FM-13 / FM-15 retired by new shape; FM-06 absorbed by sidecar) |
| B-6 | `STRATEGY_AUTHORING_GUIDE.md v2` + `OPERATOR_GUIDE.md v2` shipped (LD-44) | Files updated in same PRs as feature shipping |

The engineer writes "Phase B Done" summary; user signs off in writing per LD-30. On sign-off, cut tag `v0.B` per LD-41. Phase C begins at the next sprint boundary.

### 5.6 Phase B environment notes (LD-42, LD-31)

- All migration runs through Phase B.2 and B.3 execute against the **separate demo Binance account + cloned live PG** (LD-42). The clone is refreshed daily from production via the existing pgBackRest pipeline (per WS-1 Storage Tiering; memory `project_nt_v3_storage_tiering.md`). Zero live PnL risk during parity soaks.
- Per LD-31, each strategy retains a `--legacy-on` flag through B.2 and B.3 for instant rollback. The legacy code path stays in tree until the mixin shim is retired in B.3.4. The flag becomes a no-op (with `DeprecationWarning`) for the remainder of Phase C.
- Per LD-41 and `06_comparison_matrix.md §3.3 R3 mitigation`, every B-phase PR is short-lived and revertable. A per-phase soft-revert branch `revert/b.3` is opened at the start of B.3 as the safety net if mass rollback is needed.

---

## 6. Phase C — Greenfield above strategy class (~16 dev weeks; ~17–22 calendar weeks @ shared FTE per LD-1)

**Phase C invariant.** v2 SDK + `LegacyStrategyAdapter` runs all 10 v1 strategies during the cutover window. Adapter sunset is hard-locked at Month 6 of Phase C (~16 weeks in) per LD-15. The CLI becomes the primary operator surface per LD-4 + LD-25.

**Phase C entry tag:** `v0.B` (Phase B complete, signed off).
**Phase C exit tag:** `v0.C`.

### 6.1 Phase C.1 (weeks 1-4 of C) — v2 skeleton + canary (LD-13, LD-14, LD-16, LD-25 partial, LD-27, LD-35)

Total ~16 dev-days, ~4 calendar weeks at 100% FTE; ~5–6 calendar weeks at shared FTE.

#### 6.1.1 C1.T1 — New SDK skeleton (LD-14, LD-16; 4 dev-days)

- **Files touched:** `ntv3/sdk/strategy_base.py` (new — `StrategyBase` is a pure-Python, async-first class per LD-16; 4 typed hooks: `on_bar`, `on_signal`, `on_fill`, `on_command`; NT-core's Rust hot path remains untouched). `ntv3/sdk/services/{sl_gate,daily_pnl_kill,order_lifecycle,position_metadata,gates,risk}.py` (composed services carry over from Phase B but get rewritten to remove ImportError fallbacks per LD-26 and to emit `DeprecationWarning` on first invocation of any v1 hook per LD-28).
- **Citation:** `05_redesign_option_C_greenfield.md §4.2`; `06_comparison_matrix.md §1 row "Strategy class LoC"`.
- **Acceptance assertion:** A canary strategy `S99` written to the new SDK has its `signal.py` class < 100 LoC (per LD-14). `inspect.signature(S99.on_bar)` is fully typed.

#### 6.1.2 C1.T2 — Single-file strategy spec format (LD-13, LD-14; 2 dev-days)

- **Files touched:** `ntv3/sdk/spec.py` (new — Pydantic v2 model for `strategy.yaml`; per LD-13 we use YAML over the option-C-doc's recommended TOML for operator familiarity); validation rules implemented as Pydantic v2 `extra="forbid"` per LD-9.
- **`strategy.yaml` shape (per LD-13):**
  ```yaml
  # strategies/S99/my_strategy/strategy.yaml
  alias: s99-my-strategy
  slug: my_strategy
  venue: BINANCE_FUTURES
  signal_module: signal.py:MyStrategy
  universe:
    - dynamic: pg_discovery_v1
    - blacklist: [LUNAUSDT, LUNCUSDT, USTCUSDT]
  gates:
    - g1_atr_floor
    - g7_volume_sort
    - reg_v11
    - g9_btc_filter
  risk:
    max_long: 5
    max_short: 5
    initial_equity: 450
  execution:
    timeframe: 30m
    reduce_only_on_close: true
  ```
- **Acceptance assertion:** `ntv3 strategy validate S99` parses + validates `strategy.yaml` with strict typing. Any unknown key raises a Pydantic ValidationError with line:column.

#### 6.1.3 C1.T3 — `LegacyStrategyAdapter` (4 dev-days)

- **Files touched:** `ntv3/sdk/legacy_adapter.py` (new — one adapter class, hard cap ~1,000 LoC per `05_redesign_option_C_greenfield.md §9 R5`; wraps a v1 strategy's 5-mixin stack — now composed-service stack post-Phase-B — into v2 boot. Translates v1 mixin/service hooks → v2 `StrategyBase` hooks; bridges v1 `nui_pg_wiring.py` writes → v2 commands; reads v1 `strategy_config.yaml` one-time at boot then translates to v2 spec).
- **Citation:** LD-15, `05_redesign_option_C_greenfield.md §4`.
- **Acceptance assertion:** A v1 strategy (e.g. S6 AT-V11 from Phase B's composition-collapsed shape) boots under the adapter with zero strategy-code changes; PG dual-writes during a 1-week observation window are byte-identical.

#### 6.1.4 C1.T4 — `ntv3 init`, `ntv3 dev`, `ntv3 validate` (LD-25 partial, LD-35; 3 dev-days)

- **Files touched:** `ntv3/cli/init.py` (new — scaffolds the 2 files per LD-14: `strategy.yaml` + `signal.py`); `ntv3/cli/dev.py` (new — per LD-35, runs strategy locally against simulated market data with hot-reload, ~2 of the 3 dev-days here; uses synthetic bars + PG market-data tier replay); `ntv3/cli/validate.py` (new — same 6 checks as Phase B's, plus v2 SDK spec validation).
- **Acceptance assertion:** `ntv3 init S99 && ntv3 dev S99` runs end-to-end on a developer laptop in <60s. Hot-reload works on `signal.py` edits.

#### 6.1.5 C1.T5 — S99 canary deployment (1 dev-day)

- **Files touched:** A brand-new strategy `S99-canary` (pure SDK; doesn't touch live PG/Binance until late C.1); deployed via `ntv3 deploy S99 --env demo`.
- **Citation:** `05_redesign_option_C_greenfield.md §11.1` acceptance command.
- **Acceptance assertion:** `ntv3 init S99 && ntv3 dev S99 && ntv3 deploy S99 --env demo` runs end-to-end in <1 hour from cold start. S99 trades on demo Binance via v2 stack with no v1 code touched.

#### 6.1.6 C1.T6 — `STRATEGY_AUTHORING_GUIDE.md v3` + `OPERATOR_GUIDE.md v3` (LD-44; 2 dev-days)

- v3 of authoring guide explains the 2-file strategy spec (`strategy.yaml` + `signal.py`), the v2 SDK's 4 typed hooks, the CLI lifecycle. v3 of operator guide makes the CLI the primary surface (per LD-4) with the dashboard for observation.

**Phase C.1 checkpoint @ end of week 4 of C:** v2 SDK skeleton + adapter live; S99 canary trading on demo via v2 stack; `ntv3 init/dev/validate/deploy` working; 2-file spec format validated.

### 6.2 Phase C.2 (weeks 5-12 of C) — New bridge + manager port + first native migrations (LD-25, LD-26, LD-27, LD-28)

Total ~32 dev-days, ~8 calendar weeks at 100% FTE; ~9–12 calendar weeks at shared FTE.

#### 6.2.1 C2.T1 — v2 bridge (LD-27; 4 dev-days)

- **Files touched:** `ntv3/bridge/actor.py` (new — replaces `strategies/shared/nui_bridge_actor.py`; per LD-27 it shares the same PG tables as v1: writes to `live_trades`, `order_events`, `metadata`, NOT a separate `v2.*` schema as the C-redesign doc originally proposed); single PG LISTEN/NOTIFY command socket; single writer for all canonical tables (LD-6 lint enforced on v2 too).
- **Citation:** LD-27 ("Shared tables; v2 follows v1's schema. Both write to live_trades, order_events, metadata etc. No new tables required."); `05_redesign_option_C_greenfield.md §4.4` (with the LD-27 override on schema namespacing — we do NOT create a `v2.*` namespace).
- **Acceptance assertion:** S99 + the adapter-wrapped S6 trade through `ntv3/bridge` to the existing `live_trades` table; LD-6 single-writer lint catches any other producer. Backtest parity per LD-22 still passes.

#### 6.2.2 C2.T2 — One-router-at-a-time manager port (LD-26; 12 dev-days across 6 routers)

- **Files touched:** Each of the 6 routers from Phase A's carve (`nui/manager/routers/{auth,strategies,trades,admin,sse,system}.py`) gets a v2 sibling at `ntv3/manager/routers/{auth,strategies,trades,admin,sse,system}.py`. Per LD-26, each is "rewritten to v2 quality (no ImportError fallbacks, no docker-passthrough)". Order: `auth` → `system` → `sse` → `trades` → `strategies` → `admin` (admin last because it carries the docker-passthrough retirement).
- **Per-router parity test:** `tests/manager_parity/test_<router>_parity.py` runs the same request payload against v1 manager (port 8095) and v2 manager (port 8097) and asserts response equivalence. Per LD-34's parity philosophy applied to API responses.
- **Citation:** LD-26; `05_redesign_option_C_greenfield.md §4.3`.
- **Acceptance assertion:** All 6 routers ported; v2 manager (port 8097) serves all routes that v1 manager (port 8095) serves; per-router parity tests green; LD-37 doc updates same-PR.

#### 6.2.3 C2.T3 — First 3 native strategies migrated (LD-22; 12 dev-days across 3 strategies)

**Migration order in C.2 (lowest-failure first per LD-21's continuation):**

| Order | Strategy | Slot | Today's failure-count rank |
|---|---|---|---|
| 1 | S6 AT-V11 (already adapter-wrapped in C.1) | s6-at-v11-ho | 8 |
| 2 | S2 ZvwapStrategy | s2-zvwap-strategy | 7 |
| 3 | S11 NS4DCA SPOT | ns4dca-ctl | 9 |

**Per-strategy native migration steps (LD-22, LD-31, LD-42):**

1. Branch `migrate-c/<alias>` (per LD-41).
2. Author `strategies/<slot>/<alias>/strategy.yaml` + `strategies/<slot>/<alias>/signal.py` from scratch. The `signal.py` class is <100 LoC per LD-14.
3. **Backtest equivalence gate** per LD-22: per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp on last 30d. Gate file: `tests/migration_c/test_<strategy>_native_parity.py`.
4. Cut over: `ntv3 deploy <strategy> --env demo` → observe 1 day per LD-3 → cut to live.
5. Adapter unwrapped for that strategy. Strategy row in `strategies` table flags `v2_native = true`.
6. Per LD-31, the `--legacy-on` flag remains available as instant rollback through C.

#### 6.2.4 C2.T4 — `@deprecated` warnings on all v1 APIs (LD-28; 1 dev-day)

- **Files touched:** Every v1 SDK API (`strategies/shared/*.py` mixins, helpers, gate frozensets, etc.) gets a `warnings.warn(..., DeprecationWarning)` on first call per LD-28. Hard removal is locked in at adapter sunset (C.3 / Month 6 of Phase C).
- **Citation:** LD-28 verbatim ("Mark every v1 API @deprecated immediately... Hard-removed at adapter sunset").
- **Acceptance assertion:** Importing any v1 API raises `DeprecationWarning`. CI lint `NT004` flags new code adding v1 imports.

#### 6.2.5 C2.T5 — `ntv3 dev` + `ntv3 system` + `ntv3 db` CLI families (LD-25 remainder; 3 dev-days)

- **Files touched:** Per LD-25's "FULL" enumeration:
  - `ntv3/cli/strategy.py` (already has `new/validate/deploy` from C.1; add `rollback/status/logs/force-exit/restart`).
  - `ntv3/cli/system.py` (new — `health/migrate/backup/restore`).
  - `ntv3/cli/dev.py` (already has `<strategy>` from C.1; add `replay <pg-dump>` and `simulate`).
  - `ntv3/cli/db.py` (new — `migrate/status/rollback`).
- **Per LD-25, CLI is the primary surface for all lifecycle ops by end of Phase C.** Dashboard still shows everything (LD-4) but the CLI is now load-bearing.

**Phase C.2 checkpoint @ end of week 12 of C:** v2 bridge + v2 manager (port 8097) live alongside v1; 3 strategies natively on v2 SDK (S6, S2, S11); LD-29 cancel gate clears (verifiable: ≥1 strategy parallel with v1 = 3 ≥ 1). All v1 APIs emit `DeprecationWarning`. Full CLI surface (LD-25) shipped.

### 6.3 Phase C.3 (weeks 13-16 of C) — Migrate remaining + adapter sunset (LD-15, LD-28)

Total ~16 dev-days, ~4 calendar weeks at 100% FTE; ~5–6 calendar weeks at shared FTE.

**Migration order in C.3 (lowest-failure ladder continuation):**

| Order | Strategy | Slot | Today's failure-count rank |
|---|---|---|---|
| 4 | S1V1 s1-vd | s1-vd | 10 |
| 5 | S7 VisionDonchanD | s7-visiondonchand | 7 |
| 6 | S8 ElliotV5HO 5m | s8-elliotv5ho-5m | 8 |
| 7 | S3 Machete v8b | s3-machete-v8b | 9 |
| 8 | S5 ElliotV5HO 30m | s5-elliot-v5ho-30m | 9 |
| 9 | S1V1C s1-vd-v12-bidir | s1-vd-v12-bidir | 7 |
| 10 | S4 RalliV1 (last — currently crash-looping; per FM-06 needs Phase 3.1.17 signing-unification already in place) | s4-ralli-v1 | 11 |

Per-strategy steps identical to C.2.T3 (steps 1–6 above).

**Adapter sunset (LD-15) at end of C.3 / Month 6:**
- Delete `ntv3/sdk/legacy_adapter.py` (~600–1,000 LoC).
- Delete v1 mixin chain re-exports from `strategies/shared/` (already retired by end of Phase B; this is the final removal of the deprecation shim).
- Delete v1 manager (`nui/manager/manager.py` and its 6 routers — they were migrated router-by-router to `ntv3/manager/routers/*` in C.2).
- Delete v1 bridge (`strategies/shared/nui_bridge_actor.py` — replaced by `ntv3/bridge/actor.py` in C.2.T1).
- Delete `nui/manager/ui_assets.py` (the V3 dashboard JSX moves to `ntv3/manager/static/`).
- Port v1's `nui_commands` + `metadata` + `live_trades` schema overlays into `alembic/versions/` as the canonical migration history; no schema changes per LD-27 — same tables, same predicates.
- v1 manager port 8095 redirects to v2 port 8097 with a 308 Permanent Redirect; ops can sunset the 8095 port entirely after one release.

### 6.4 Phase C cancel/pivot gate (week 12 of C) — LD-29

**Verifiable assertion (cited verbatim from LD-29):**

> If at week 12 of C, v2 SDK + adapter are NOT running ≥1 strategy in parallel with v1, STOP and revert to Phase B as final state.

Concretely: by end of C week 12, at least 1 strategy must be running natively on v2 SDK in parallel with v1's other 9 strategies. The planned 3 native migrations in C.2 (S6, S2, S11) are the target. If only 0 are migrated by week 12, STOP and revert to Phase B as final state per LD-29.

Per `07_roadmap_per_option.md §3 cancel/pivot Option C`:
- If at week 4 of C, the S99 canary is not running end-to-end on demo, revert to Phase B (12 of 20 dev-days reusable).
- If at week 8 of C, `LegacyStrategyAdapter` exceeds 1,000 LoC (LD-15 hard cap), R5 mitigation triggers — declare offending strategy must migrate natively first; if 3+ strategies trigger this, pivot to Phase B (which doesn't need an adapter).
- If at week 10 of C, S6 backtest equivalence fails >1bp PnL delta (LD-22), R2 mitigation — either calibrate the gate with explicit rationale per `05_redesign_option_C_greenfield.md §9 R2`, treat S6 as permanent-adapter, or migrate other strategies first. If 3+ strategies fail the gate, pivot to Phase B.

### 6.5 Phase C acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase C is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| C-1 | Single-file strategy lifecycle working: any new strategy goes from `ntv3 init` to first paper trade in <1 hour | LD-40 verbatim acceptance + `05_redesign_option_C_greenfield.md §11.1` |
| C-2 | CLI is primary operator surface for all lifecycle verbs (LD-4, LD-25) | Operator runbooks reference `ntv3` CLI; dashboard cited only for observation |
| C-3 | `LegacyStrategyAdapter` sunset on time (Month 6 / week 16 of C); zero v1 code remains except deletion-tagged graveyard | `grep -rn "LegacyStrategyAdapter" /home/neelesh --include="*.py"` = 0 |
| C-4 | v2 manager replaces v1; v1 manager port 8095 redirects to 8097 | `curl -I http://manager:8095/api/v1/strategies` returns 308 |
| C-5 | All KPI targets met per LD-38 | Median follow-up commits ≤2; FM-## firing ≤2; remediation time ≤10%; time-to-first-stable-trade <1 day |
| C-6 | All 10 strategies on native v2 SDK; backtest parity per LD-22 | `SELECT COUNT(*) FROM strategies WHERE v2_native = true` returns 10 |
| C-7 | `STRATEGY_AUTHORING_GUIDE.md v3` + `OPERATOR_GUIDE.md v3` shipped (LD-44) | Files updated in same PRs as feature shipping |

The engineer writes "Phase C Done" summary; user signs off in writing per LD-30. On sign-off, cut tag `v0.C` per LD-41. Project complete.

---

## 7. KPI dashboard (weekly)

Per LD-38, four KPIs are tracked weekly. The weekly Friday digest (LD-32) reports each.

### 7.1 KPI definitions, measurement, and trajectory

| KPI | Definition | Measurement command | Today | Phase A target | Phase B target | Phase C target |
|---|---|---|---:|---:|---:|---:|
| **KPI-A** (Median follow-up commits per new-strategy add) | For each strategy added in the last 30 days, count `git log --since=$ADD_COMMIT --grep="fix:" strategies/S<N>/` over the first 14 days; take median across adds. | `scripts/kpi/kpi_a_followup_commits.sh` (new) | **13** | ≤5 (per LD-40 A-4) | ≤3 | **≤2** (per LD-38) |
| **KPI-B** (FM-## families firing this week) | For each of 17 FM-## families, presence-test against this week's live logs + commits per `02_failure_modes_history.md` Summary Table A. | `scripts/kpi/kpi_b_fm_firing.py` (new) | **10/17** | ≤6 | ≤4 | **≤2** (per LD-38) |
| **KPI-C** (Remediation hours vs feature work) | Weekly engineer log column "remediation vs feature"; cross-check against `fix:` vs `feat:` commit ratio. | `scripts/kpi/kpi_c_remediation_ratio.sh` (new) | **~33%** | ≤25% | ≤15% | **≤10%** (per LD-38) |
| **KPI-D** (Median time-to-first-stable-trade) | For each strategy added in the last 90 days, time from `git push` (add commit) to first PG `live_trades` row that survives a 7-day fix-free window. | `scripts/kpi/kpi_d_first_stable_trade.sql` (new) | **4–7 days; 0/3 reach 7-day window** | ~3 days | ~1 day | **<1 day** (per LD-38, LD-40 C-1) |

### 7.2 Weekly digest format (LD-32)

Each Friday, the engineer publishes a 1-page digest at `/home/neelesh/NT-V3/docs/digests/digest_YYYY_MM_DD.md`. Template:

```markdown
# Weekly Digest — YYYY-MM-DD

## KPIs this week
- KPI-A (follow-up commits per add): X (was Y last week; target Z post-phase)
- KPI-B (FM-## firing): N of 17 (firing: FM-AA, FM-BB, …; target ≤2 post-C)
- KPI-C (remediation ratio): NN%
- KPI-D (time-to-first-stable-trade): TT hours/days

## Phase X progress
- Tasks shipped this week: [bulleted, with PR links + commit SHAs]
- Tasks slipping: [bulleted with revised dates]
- Decisions sent to user for review: [bulleted]

## Risks surfaced this week
- [Risk + mitigation + escalation status]

## Cancel/pivot status
- Phase X.Y gate (LD-29): [Met / At-risk / Failed]

## Next week's planned shipping
- [Bulleted]
```

### 7.3 Milestone reports (LD-32)

At each phase boundary (A→B, B→C, C→done), the engineer publishes a comprehensive milestone report:

- `digests/milestone_phase_A_done.md`
- `digests/milestone_phase_B_done.md`
- `digests/milestone_phase_C_done.md`

Each milestone report covers: phase scope shipped, acceptance criteria status (LD-40), KPI trajectory, lessons learned, decisions for the next phase, risks carried forward. The user signs off in writing per LD-30 before the next phase begins.

---

## 8. Acceptance criteria summary (Set R1 — LD-40)

Single tabular view of all phase-done assertions.

| Phase | Acceptance criterion (LD-40 verbatim) | Verification method |
|---|---|---|
| **A done** | All 4 CI gates green retroactively | `pytest tests/test_yaml_typo_loud_fail.py tests/test_w_strategy_id_agreement.py tests/test_w_gate_registry_uniformity.py tests/test_mixin_mro_canonical.py tests/test_shared_mixin_signatures.py tests/test_forbid_unknown_fields_coverage.py` all green for ≥7 consecutive CI runs |
| **A done** | Alembic applied | `alembic current` == expected head; `psql -c "SELECT count(*) FROM schema_migrations" == 33` (live count) |
| **A done** | Orphan tree deleted | `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` = 0 |
| **A done** | Median follow-up commits drops below 5 on next new strategy add (measured 2 weeks post-A) | KPI-A measurement script run 2 weeks after the next post-A add commit |
| **B done** | All 10 strategies on new SDK with backtest parity | `tests/migration/test_<all-10>_parity.py` green per LD-22 |
| **B done** | `ntv3` CLI working for create/validate/deploy | `ntv3 strategy new S99 && ntv3 strategy validate S99 && ntv3 strategy deploy S99 --env demo` exits 0 |
| **B done** | Settings singleton load-bearing | `grep -rn "os.environ.get(\"POSTGRES" --include="*.py"` outside `nui/sdk/settings.py` = 0; ruff `NT003` enforced |
| **C done** | Single-file strategy lifecycle | `ntv3 init S99 && ntv3 dev S99 && ntv3 deploy S99 --env demo` < 1 hour cold start; 2 files in `strategies/S99/my_strategy/` |
| **C done** | CLI is primary surface | All operator runbooks reference `ntv3` CLI |
| **C done** | LegacyStrategyAdapter sunset on time | `grep -rn "LegacyStrategyAdapter" /home/neelesh --include="*.py"` = 0 by week 16 of C |
| **C done** | v2 manager replaces v1 | `curl -I http://manager:8095/api/v1/strategies` returns 308 Permanent Redirect to `http://manager:8097/api/v2/strategies` |

---

## 9. Risk register

Top risks per phase + cross-cutting. Each with mitigation. Cross-references the `06_comparison_matrix.md §4` risk register and `01_complexity_inventory.md §5.C` "essential items mistaken for accidental".

### 9.1 Phase A risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| RA-1 | **AUD-019 single-writer 24h soak shows latency regression >1σ** (A3.T2) | HIGH | Stage on demo Binance + cloned PG (LD-42) first; monitor fill-latency p95; if regression, defer A3.T2 to Phase B/C per LD-29; A3.T1 (manager carve) + A1.T6 (signature snapshot) keep their value regardless. Per `07_roadmap_per_option.md §1`: "0% wasted if A3.T1/T3 reused." |
| RA-2 | **`forbid_unknown_fields=True` flag flip exposes latent YAML typo that causes real behaviour change** (W1.T1) | MED | Per LD-36 sweep-day-first principle: run `python -m strategies.shared.validate_yamls --strict` across all 10 live YAMLs **before** flipping the flag; fix uncovered typos in same PR. Per LD-31, per-Config rollback if needed. |
| RA-3 | **Alembic baseline migration first-run reapply tries to re-apply files in wrong order** (A2.T3) | MED | Baseline migration verifies current schema matches expected hash before marking ledger; soak on staging before prod. Per `07_roadmap_per_option.md §1 cancel/pivot Phase A week 4`: revert offending change is reversible. |
| RA-4 | **Phase A.4 sidecar SPOF takes down all 10 strategies if sidecar dies** (A4.T2) | MED | Strategies cache instruments in memory (1h grace); sidecar `restart: always` + 30s health-check; emergency flag `--instrument-sidecar-fallback=load_all`. Per `06_comparison_matrix.md §4 R3 Option B mitigation` (same pattern reused). |
| RA-5 | **Live-ops fire during Phase A pulls engineer attention off plan** (cross-cutting, per LD-1 shared FTE) | HIGH | Per LD-43, the 3 firing-now P0s are time-locked to Week 1, eliminating the loudest fires immediately; LD-1's ~30–50% calendar stretch is already budgeted; weekly digest per LD-32 flags slippage early. |

### 9.2 Phase B risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| RB-1 | **48h soak misses a subtle behaviour change in a migrated strategy** | HIGH | Per LD-22's strict equality (per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp on last 30d), drift is detected at bar granularity, not just PnL. LD-34 makes the parity test a merge gate. Per LD-42, the soak runs against cloned PG + demo Binance — zero live PnL risk. |
| RB-2 | **Bridge-as-sole-writer adds latency to fill persistence hot path** | MED | Per `06_comparison_matrix.md §4 R1 Option B`: hot-path PgTradeWriter writes <5ms; user-visible order ack is upstream of PG persistence. Soak-validate in B.2.1 (S6, the lowest-failure target per LD-21). |
| RB-3 | **5-mixin composition collapse breaks an obscure cross-strategy dependency** (LD-11) | MED | Per `04_redesign_option_B_aggressive.md §6.3` retirement step, keep the deprecated re-exports for one release beyond Phase B; do not block B.3 closure on it. Per LD-31, `--legacy-on` flag preserved as instant rollback. |
| RB-4 | **S4 RalliV1 (LD-21 order #10) cannot migrate because Phase 3.1.17 signing-unification is not shipped yet** | HIGH | Per LD-29's "If at week 6 of B, NO strategy has migrated successfully" gate — S4 is the LAST in LD-21's order. S4 not being ready does not block B-done; it can stay on v1 stack indefinitely if needed, with the user's explicit sign-off. |
| RB-5 | **Two managers + two bridges co-exist during migration (operational overhead)** | MED | Per `06_comparison_matrix.md §1` (B's "Yes (one-by-one migration)" disruption row), this is expected. Bridge shim `bridge_compat.py` handles dual-shape acceptance. Co-existence ends at B.3.4 retirement. |
| RB-6 | **Live-PnL loss attributable to migration discovered post-cutover** | HIGH | Per LD-31, every migrated strategy retains `--legacy-on` rollback; per LD-22, the parity gate makes this very unlikely (1bp threshold); per `07_roadmap_per_option.md §2 cancel/pivot Option B week 10` — `ntv3 fleet rollback <alias>` is <60s. |

### 9.3 Phase C risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| RC-1 | **"Big rewrite trap"** (highest-listed risk per `05_redesign_option_C_greenfield.md §9 R1`) — v2 takes 6 months instead of 3 | HIGH | Per LD-29 strict cancel/pivot gates at week 4, 8, 10, 12 of C; per LD-30 user sign-off at each phase boundary; per LD-43 "no new v1 features during Phase C work"; per `05_redesign_option_C_greenfield.md §9 R1` — "one-engineer constraint" is acknowledged. |
| RC-2 | **Behaviour drift on migrated strategy (>1bp PnL delta)** | HIGH | Per LD-22 strict equality + LD-34 merge gate + per LD-42 demo Binance + cloned PG soak. Per `07_roadmap_per_option.md §3 cancel/pivot Option C week 10` — if 3+ strategies fail the gate, revert to Phase B. |
| RC-3 | **LegacyStrategyAdapter exceeds 1,000 LoC cap** | MED | Per LD-15 hard sunset (Month 6) + per `07_roadmap_per_option.md §3 cancel/pivot Option C week 8` — if adapter exceeds 1,000 LoC, declare offending strategy "must migrate natively first"; if 3+ strategies trigger, pivot to Phase B. |
| RC-4 | **PG schema cohabitation issues during dual-write window** | LOW | Per LD-27 (user override on the C-redesign doc's original "v2.* schema" plan) — shared tables, no new namespace; v1 and v2 write the same `live_trades` rows; single-writer enforcement (LD-6) catches violations. This is the LARGEST risk-mitigation override in the plan. |
| RC-5 | **Bridge cutover regression on v2 bridge replacing v1 bridge** | MED | Per LD-22 parity testing applied at v2 bridge level too (one-by-one router port per LD-26); per LD-31 per-strategy `--legacy-on` flag still active during C; v1 bridge retired only at end of C.3 after all 10 strategies on v2 SDK. |
| RC-6 | **Operator confusion during the CLI cutover (LD-4, LD-25)** | LOW | Per LD-44 `OPERATOR_GUIDE.md v3` shipped before CLI becomes primary; per LD-32 weekly digest tracks operator adoption; dashboard remains available throughout (LD-4 explicitly says "dashboard for ongoing observation"). |

### 9.4 Cross-cutting risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| RX-1 | **Shared-FTE distraction trap** (LD-1) — engineer pulled between plan work and live ops | HIGH | Per LD-1's ~30–50% calendar stretch already budgeted; per LD-32 weekly digest flags slippage early; per LD-43 P0 fires resolved first to reduce ongoing fire load. |
| RX-2 | **Audit-driven false-positive churn** (FM-17 per `02_failure_modes_history.md §FM-17`) — implementing audit findings without source verification | MED | Per `feedback_verify_audit_findings_at_source.md` + `feedback_audit_verify_through_mixin_chain.md` user-memory rules; every PR cites source `file:line` per `feedback_nt_v3_operating_standards.md`; multi-round audits per `feedback_multi_round_audits.md`. |
| RX-3 | **Mock/prod divergence in CI** (testcontainers vs live PG) | LOW | Per LD-33, real PG via `testcontainers-python` for all integration tests; no mocks for DB-touching code. |
| RX-4 | **Repo-sync drift between NT-V3 + Nautilus_Strategies** (`feedback_keep_repos_synced.md`) | MED | Per `feedback_strategies_separate_repo.md` — edit in source + rsync + commit in both repos; per LD-19 docs-first commits; CI test asserts cross-repo agreement (already part of LD-18 (b) strategy_id 5-source). |
| RX-5 | **"Audit P0/P1 partially absorbed by rewrite" trap** (`06_comparison_matrix.md §3 Option C cost`) — P0s land first against v1 (Phase A), THEN Phase B + C structurally retire them | LOW | This is intentional per `06_comparison_matrix.md §6 "Pick A → C"` — landing P0s against v1 first makes the "moot-ness" deliberate, not abandoned. |

### 9.5 Things NOT to do (per `01_complexity_inventory.md §5.C` "ESSENTIAL items most often mistaken for accidental")

The plan deliberately does NOT touch the following three items. The audit may push toward removing them; they are load-bearing.

1. **The bridge actor permanence** — Phase 7 was correctly cancelled per `WS3_OPTION_E_PLAN.md §0.2`; the bridge's 6 stated rationales (independent failure domains, different cadences, forensic redundancy, strategy-friendly schema, log-truth filter ownership, ~zero op cost) are real. The plan keeps the bridge throughout A, B, C — the v2 bridge in C is a CLEAN REWRITE, not a removal.
2. **The one-container-per-strategy topology** — independent OOM domains are non-negotiable for live trading. The Binance instrument-load problem (FM-06) is a separate issue, solved by the shared instrument-provider sidecar in A.4 (LD-8) without touching container topology.
3. **The 5-input universe union** — each input serves a distinct product requirement (explicit list, PG-discovery, symbol_map, reconciliation, market_cap/RC1 filter). Collapsing any one drops a real feature.

---

## 10. Sign-off + rollback protocol

### 10.1 Phase boundary sign-off (LD-30)

At each phase boundary (A→B, B→C, C→done), the engineer:

1. Verifies every acceptance criterion in §8 above against live measurements.
2. Writes the milestone report (`digests/milestone_phase_X_done.md`) per LD-32.
3. Sends the report to the user with a one-paragraph "Phase X Done" summary.
4. Waits for written sign-off from the user.

The user reviews the milestone report, asks any clarifying questions, and signs off **in writing** (e.g. by replying to the engineer's message with "Approved — proceed to Phase Y"). The engineer cuts the phase tag (`v0.A`, `v0.B`, `v0.C`) per LD-41 only after receiving the written sign-off.

### 10.2 Per-PR rollback expectation (LD-31)

Every PR in the plan is:

- **Short-lived** (per LD-41 trunk-based branching) — ideally merged within 1–3 days of opening.
- **Independently shippable** — does not depend on a sibling PR that hasn't merged.
- **Independently reversible** — `git revert <SHA>` restores the prior state with no schema migration that cannot be undone.

Specific rollback patterns:

- **CI gate PRs** (e.g. `tests/test_yaml_typo_loud_fail.py`): revert removes the gate; coverage stays.
- **Single-PR doc-then-code PRs** (LD-19): revert removes both commits; the orphan tree comes back (this is acceptable — the orphan tree is dead code so resurrection is harmless).
- **Single-writer migration PR**: per LD-6, the lint allowlist allows targeted exception. Per LD-31, if a soak fails, revert the writer's queue indirection and restore the direct write.

### 10.3 Per-phase soft-revert branch (LD-31)

At the start of each phase, a soft-revert branch is opened:

- `revert/phase_a` (cut at v0.A.0, the start of Phase A)
- `revert/phase_b` (cut at v0.A, the start of Phase B)
- `revert/phase_c` (cut at v0.B, the start of Phase C)

If a phase mid-stream needs a mass rollback, the soft-revert branch is the rollback target. The branch lives until the next phase tag is cut.

### 10.4 Per-strategy `--legacy-on` rollback (LD-31)

During Phase B (B.2 + B.3) and Phase C (C.2 + C.3), each strategy carries a `--legacy-on` flag (settable via env var `NT_V3_LEGACY_ON_<alias>=1`). When set, the strategy boots the v1 code path instead of the v2 code path. The flag remains operational until adapter sunset at end of C.3 (LD-15). After sunset, the flag becomes a no-op with a `DeprecationWarning` and is removed entirely in the post-C cleanup release.

---

## 11. Operator onboarding deliverables (LD-44)

Two living markdown docs are maintained throughout the plan, with three versioned cuts per LD-44.

### 11.1 `STRATEGY_AUTHORING_GUIDE.md`

Path: `/home/neelesh/NT-V3/docs/STRATEGY_AUTHORING_GUIDE.md` (new file).

| Version | Shipped with | Covers |
|---|---|---|
| **v1** | end of Phase A | Today's 4-step (`cp → edit → overlay → start`) ritual, but every silent-failure step now loud-fails. Explains the 4 CI gates (LD-18). Explains the canonical 4-mixin chain. Explains `forbid_unknown_fields=True`. |
| **v2** | end of Phase B | `ntv3 strategy new/validate/deploy` (LD-12) replaces 3 of the 4 manual steps. Dataclass-as-truth + auto-generated YAML (LD-10). Composed services replace the mixin chain (LD-11). Backtest parity gate (LD-22). |
| **v3** | end of Phase C | 2-file declarative spec: `strategy.yaml` + `signal.py` (LD-13, LD-14). v2 SDK 4 typed hooks (LD-16). CLI primary surface (LD-25). `ntv3 dev` local workflow (LD-35). |

### 11.2 `OPERATOR_GUIDE.md`

Path: `/home/neelesh/NT-V3/docs/OPERATOR_GUIDE.md` (new file).

| Version | Shipped with | Covers |
|---|---|---|
| **v1** | end of Phase A | Today's dashboard-driven ops, with the V2 rollback gone, the orphan tree gone, the Alembic ledger in place. Lifecycle commands still in dashboard. |
| **v2** | end of Phase B | `ntv3` CLI for create/validate/deploy alongside dashboard for ongoing observation. `--legacy-on` rollback flag (LD-31). |
| **v3** | end of Phase C | CLI as primary surface (LD-4 + LD-25); dashboard for observation. `ntv3 strategy {restart,pause,resume,logs,rollback,status,force-exit}` lifecycle verbs. `ntv3 system {health,migrate,backup,restore}`. `ntv3 db {migrate,status,rollback}`. |

Both guides are updated in the same PR as the feature shipping (LD-37 cadence) so the docs are never stale.

---

## 12. Branching, environments, secrets

### 12.1 Branching strategy (LD-41)

- **Trunk-based** with short-lived feature branches (`feat/<descr>`, `fix/<descr>`, `migrate/<alias>`, `migrate-c/<alias>`).
- **Per-phase tags:** `v0.A.0` (Phase A start), `v0.A` (Phase A done), `v0.A.0` → `v0.B` (Phase B), `v0.B` → `v0.C` (Phase C).
- **Per-phase soft-revert branches:** `revert/phase_a`, `revert/phase_b`, `revert/phase_c` per LD-31.
- **Pre-merge CI** runs all 4 LD-18 gates + LD-22 parity gate (where applicable) + lint rules (`NT001` ImportError, `NT003` DSN, `NT004` v1 import).

### 12.2 Migration environment (LD-42)

- **Demo Binance account** — separate API key/secret, futures testnet routed per memory `reference_binance_demo_mode.md` (`BinanceEnvironment.DEMO`).
- **Cloned live PG** — daily snapshot via pgBackRest (per `project_nt_v3_storage_tiering.md`); deployed to a `nt-v3-postgres-clone` container on the dev host; mounted into migration-environment strategies via `PG_DSN_FILE=/run/secrets/clone_pg_dsn`.
- **Zero live PnL risk:** all parity soaks (LD-22) run on demo + clone. Only after parity passes does the strategy cut over to live.
- **Refresh cadence:** clone refreshed daily at 02:00 UTC (cron in `nt-v3-backup-scheduler`).

### 12.3 Secrets (LD-39)

Documented precedence (single source of truth in `/home/neelesh/NT-V3/docs/secrets.md`):

1. **Docker secrets** at `/run/secrets/<name>` for production. Read via `os.open(...).read().strip()`.
2. **`.env.local`** in development (gitignored; mounted into dev containers via `--env-file`).
3. **Env vars** as final fallback (with explicit `log.warning("Secret resolved from env var, prefer /run/secrets/...")`).

The CLI's `Settings.load()` (LD-24) tries Docker secrets first, falls back to env vars; the runtime never tries `.env.local` outside of explicit dev mode (`NTV3_DEV=1`).

`secrets.md` enumerates every secret name, its purpose, who owns it, and which environment it lives in. It is updated in the same PR as any new secret addition (LD-37 cadence).

---

## 13. Per-PR template (the building block)

Every PR in the plan uses the following template. This is the unit of progress that the engineer ships and the user reviews.

```markdown
# <feat|fix|refactor|docs>: <one-line summary>

## Context
- Plan reference: `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md §X.Y.Z`
- Locked decisions touched: LD-N, LD-M, …
- Source citations: AUD-### (file:line), FM-## (`02_failure_modes_history.md §X`), L#-## (`01_complexity_inventory.md §Y`)

## What this PR does
- [Concrete bullets — 1–3]

## Acceptance assertion
- [Verifiable, scripted check + the command that runs it]

## Rollback note
- [Single sentence: how to revert; whether any data migration is involved]

## Doc updates (LD-37)
- [Files updated in this PR + which sections]

## Test plan
- [Unit + integration + parity + Playwright (if UI) — checked off]

## CI gates touched (LD-18)
- [(a) forbid_unknown_fields, (b) strategy_id, (c) gate registry, (d) MRO+signature — N/A if none]

## Citations verified at source (per `feedback_verify_audit_findings_at_source.md`)
- [Each AUD-### / FM-## / L#-## cite confirmed against the actual file:line]
```

---

## 14. Appendix A — Sample artifacts

### A.1 Sample `ntv3 strategy new s12/my_strategy` session (Phase B onward)

```
$ ntv3 strategy new s12/my_strategy --template demo --venue binance_futures
Scaffolding strategies/S12/S12_MyStrategy_Binance/ ...
  ✓ Created core/__init__.py
  ✓ Created core/config.py        (MyStrategyConfig, msgspec.Struct + forbid_unknown_fields=True)
  ✓ Created MyStrategy_NT.py       (Strategy class, 4-mixin chain composed as services)
  ✓ Created strategy_config.yaml   (auto-generated from config.py; operator-editable)
  ✓ Created STRATEGY.md            (operator-friendly description)
  ✓ Created strategies.d/s12-my-strategy.yml  (compose overlay)
  ✓ Touched logs/s12-my-strategy/  (created with $MGR_UID:$MGR_GID)
  ✓ Seeded strategies row in PG    (id=s12-my-strategy)
Run `ntv3 strategy validate s12/my_strategy` next.
```

### A.2 Sample post-Phase-A `strategy_config.yaml` with `forbid_unknown_fields=True` in dataclass

```python
# strategies/S12/S12_MyStrategy_Binance/core/config.py
from __future__ import annotations
import msgspec
from nautilus_trader.config import NautilusConfig

class MyStrategyConfig(NautilusConfig, kw_only=True, frozen=True, forbid_unknown_fields=True):
    """MyStrategy parameters. Any unknown YAML key raises ValidationError at boot."""
    strategy_path: str = "S12.S12_MyStrategy_Binance.MyStrategy_NT:MyStrategy"
    config_path:   str = "S12.S12_MyStrategy_Binance.core.config:MyStrategyConfig"
    nui_strategy_id: str = "s12-my-strategy"  # 1 of 2 sources post-A (LD-18 (b) collapses 5→2)
    nui_display_name: str = "My Strategy"
    venue: str = "BINANCE_FUTURES"
    universe: list[str] = msgspec.field(default_factory=list)  # PG-discovered if empty
    g1_enabled: bool = True
    g7_volume_sort_enabled: bool = True
    gvwap_macro_enabled: bool = True
    reg_v11_enabled: bool = True
    initial_equity: float = 450.0
    max_long_trades: int = 5
    max_short_trades: int = 5
    dry_run: bool = False
    timeframe: str = "30m"
```

```yaml
# strategies/S12/S12_MyStrategy_Binance/strategy_config.yaml
strategy_path: "S12.S12_MyStrategy_Binance.MyStrategy_NT:MyStrategy"
config_path:   "S12.S12_MyStrategy_Binance.core.config:MyStrategyConfig"
strategy:
  nui_strategy_id:   "s12-my-strategy"
  nui_display_name:  "My Strategy"
  venue:             "BINANCE_FUTURES"
  universe:          []  # leave empty for PG-discovery
  g1_enabled:        true
  g7_volume_sort_enabled: true
  gvwap_macro_enabled:    true
  reg_v11_enabled:        true
  initial_equity:   450.0
  max_long_trades:  5
  max_short_trades: 5
  dry_run:          false
  timeframe:        "30m"
```

If an operator typos `g1_enable: true` (missing the trailing `d`), the boot-time validator raises (per AUD-035 fix + W1.T1 + A1.T7):
```
msgspec.ValidationError: Unknown field 'g1_enable' in strategy config 'MyStrategyConfig'.
Did you mean 'g1_enabled'? Offending YAML key in strategies/S12/.../strategy_config.yaml:8.
```

### A.3 Sample Phase B `strategies/S12/.../core/config.py` (Pydantic v2 dataclass-as-truth)

```python
# Post-Phase-B: dataclass IS truth; YAML is regenerated via `ntv3 strategy regen-yaml`.
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict
from ntv3.runtime import Settings  # LD-24 read-only singleton

class MyStrategyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)  # LD-9, equivalent of forbid_unknown_fields

    strategy_path: str = "S12.S12_MyStrategy_Binance.MyStrategy_NT:MyStrategy"
    config_path:   str = "S12.S12_MyStrategy_Binance.core.config:MyStrategyConfig"
    nui_strategy_id: str = Field(min_length=4, max_length=40)
    nui_display_name: str
    venue: Literal["BINANCE_FUTURES", "BINANCE_SPOT"] = "BINANCE_FUTURES"
    universe: list[str] = Field(default_factory=list)
    gates: list[str] = Field(default_factory=lambda: [
        "g1_atr_floor", "g7_volume_sort", "gvwap_macro", "reg_v11",
    ])
    initial_equity: float = Field(gt=0, default=450.0)
    max_long_trades: int = Field(ge=0, le=20, default=5)
    max_short_trades: int = Field(ge=0, le=20, default=5)
    dry_run: bool = False
    timeframe: Literal["1m","5m","15m","30m","1h","4h","1d"] = "30m"

    @property
    def pg_dsn(self) -> str:  # convenience; never assign — LD-24
        return Settings.pg_dsn("strategy")
```

### A.4 Sample Phase B `deploy.toml` (LD-23 minimal shape)

```toml
# strategies/S12/S12_MyStrategy_Binance/deploy.toml
# Minimal deployment overlay — ~10 lines (LD-23).
alias = "s12-my-strategy"
env   = "live"        # one of: dev | demo | live
strategy_id = "s12-my-strategy"
resources.cpu = "1.0"
resources.memory = "1.5g"

[labels]
"nautilus.strategy_id" = "s12-my-strategy"
"nautilus.monitor" = "true"
```

### A.5 Sample Phase C `strategies/S12/my_strategy/strategy.yaml` (LD-13, LD-14 single-file declarative)

```yaml
# strategies/S12/my_strategy/strategy.yaml
# Single-file declarative spec. 2 files per strategy (this + signal.py). LD-13, LD-14.
alias: s12-my-strategy
slug:  my_strategy
venue: BINANCE_FUTURES
signal_module: signal.py:MyStrategy

universe:
  - dynamic: pg_discovery_v1
  - blacklist: [LUNAUSDT, LUNCUSDT, USTCUSDT]
  - max_pairs: 60

gates:
  - g1_atr_floor
  - g7_volume_sort
  - gvwap_macro
  - reg_v11

risk:
  max_long_trades: 5
  max_short_trades: 5
  initial_equity_usdt: 450.0
  daily_pnl_kill_threshold_pct: -8.0  # per Citadel principle

execution:
  timeframe: 30m
  position_sizing: equal_weight_pct
  reduce_only_on_close: true

deploy:
  env: live
  resources:
    cpu: 1.0
    memory: 1.5g

monitor:
  labels:
    "nautilus.strategy_id": s12-my-strategy
    "nautilus.monitor": "true"
```

### A.6 Sample Phase C `strategies/S12/my_strategy/signal.py` (LD-14 <100 LoC)

```python
"""S12 MyStrategy — signal module (Phase C).

Single-file <100 LoC strategy class per LD-14. The SDK owns lifecycle, gates,
risk, execution; `signal.py` owns only the entry/exit decision."""

from __future__ import annotations
from dataclasses import dataclass
from ntv3.sdk import StrategyBase, Bar, Signal
from ntv3.sdk.indicators import ATR, EMA, VWAP


@dataclass
class MyState:
    last_signal_ts: int = 0
    in_position: bool = False


class MyStrategy(StrategyBase[MyState]):
    """ATR-floored EMA-cross with VWAP confirmation. Entry/exit only —
    SDK handles gate stack, sizing, exec routing, lifecycle."""

    def configure(self) -> MyState:
        # Indicators registered with the SDK — single source of truth, no preload race.
        self.atr  = self.indicator(ATR, period=14)
        self.ema_fast = self.indicator(EMA, period=8)
        self.ema_slow = self.indicator(EMA, period=21)
        self.vwap = self.indicator(VWAP, lookback=30)
        return MyState()

    async def on_bar(self, bar: Bar, state: MyState) -> Signal | None:
        # Bail if any registered gate failed — SDK auto-injects.
        if not self.gates.all_pass(bar):
            return None

        # ATR-floor sanity.
        if self.atr.value < self.atr.median() * 0.5:
            return None

        cross_up = self.ema_fast.value > self.ema_slow.value and bar.close > self.vwap.value
        cross_dn = self.ema_fast.value < self.ema_slow.value and bar.close < self.vwap.value

        if cross_up and not state.in_position:
            state.in_position = True
            state.last_signal_ts = bar.ts_event
            return Signal.long(size_usdt=self.risk.position_size())

        if cross_dn and state.in_position:
            state.in_position = False
            return Signal.close()

        return None
```

### A.7 Sample CI failure that catches a YAML typo before merge

```
$ pytest tests/test_yaml_typo_loud_fail.py::test_strategy_yaml_no_unknown_keys[s12-my-strategy]
tests/test_yaml_typo_loud_fail.py::test_strategy_yaml_no_unknown_keys[s12-my-strategy] FAILED

============================================ FAILURES ============================================
______________________ test_strategy_yaml_no_unknown_keys[s12-my-strategy] ______________________

strategy_alias = 's12-my-strategy'

    @pytest.mark.parametrize("strategy_alias", LIVE_STRATEGY_ALIASES)
    def test_strategy_yaml_no_unknown_keys(strategy_alias):
        yaml_path = STRATEGIES_DIR / strategy_alias / "strategy_config.yaml"
        cfg_class = import_strategy_config_class(strategy_alias)
        with open(yaml_path) as f:
            payload = yaml.safe_load(f).get("strategy", {})
>       cfg_class(**payload)
E       msgspec.ValidationError: Object contains unknown field `g1_enable`
E       Field is not defined in MyStrategyConfig and forbid_unknown_fields=True is set.
E       Did you mean 'g1_enabled'?

strategy_config.yaml:8: g1_enable: true
                        ^^^^^^^^^^ Unknown field. Expected one of: g1_enabled, g7_volume_sort_enabled, gvwap_macro_enabled, reg_v11_enabled, ...

============================================ 1 failed in 0.42s =================================
```

### A.8 Sample weekly digest format (LD-32)

See §7.2 above. A concrete worked example:

```markdown
# Weekly Digest — 2026-06-12 (Phase A week 4)

## KPIs this week
- KPI-A (follow-up commits per add): N/A (no new strategy added this week; carry-over from S2/S3/S7/S8 batch)
- KPI-B (FM-## firing): 4 of 17 (FM-13 manager continuing carve PRs, FM-15 single-writer mid-soak, FM-17 meta, FM-18 cold-start ops) — was 10 at plan start
- KPI-C (remediation ratio): 22% (target post-A: ≤25%; target post-C: ≤10%) — improving from 33%
- KPI-D (time-to-first-stable-trade): N/A this week

## Phase A progress
- Tasks shipped this week:
  - PR #142 `feat(audit): AUD-002 carve nui/manager/manager.py into 6 APIRouter modules` (LD-5; A3.T1; tag v0.A.3) — manager.py now 781 LoC
  - PR #143 `feat(audit): AUD-019 single-writer enforcement via nui_commands queue` (LD-6; A3.T2) — soak started 2026-06-10 18:00 UTC
- Tasks slipping: none
- Decisions sent to user for review: A3.T2 soak result expected 2026-06-13 18:00 UTC; user sign-off requested for cut to live

## Risks surfaced this week
- RA-1 single-writer soak latency at p95: holding 38ms ± 4ms vs baseline 36ms ± 5ms; within 1σ tolerance per LD-29 gate.

## Cancel/pivot status
- Phase A week 6 gate (LD-29) status: ON TRACK — forbid_unknown_fields shipped W1; Alembic shipped A.2; manager carve in flight (will be done by week 7 — within tolerance).

## Next week's planned shipping
- Continue A3.T2 (single-writer 24h soak completion + cut to live).
- Begin A4.T1 (V2 dashboard deletion, LD-20).
- Begin A4.T2 (shared instrument-provider sidecar, LD-8).
```

### A.9 Sample "Phase X Done" sign-off document

```markdown
# Phase A Done — Milestone Report

**Date:** 2026-08-15 (week 10 of plan; ~10 weeks elapsed; shared FTE stretch on the nominal 7.5 dev-weeks per LD-1)
**Cut tag:** `v0.A` (cut after user sign-off)

## Acceptance criteria status (LD-40, §8)
- ✓ A-1: All 4 CI gates green retroactively (`tests/test_yaml_typo_loud_fail.py` + 4 others; green for 14 consecutive CI runs).
- ✓ A-2: Alembic applied (`alembic current = head:001_baseline; schema_migrations count = 33`).
- ✓ A-3: Orphan tree deleted; 4 docs updated (`grep -rn "from strategy_actor" = 0`).
- ✓ A-4: Median follow-up commits dropped to 4 on the S13 new strategy added 2026-08-01 (measured 2 weeks post).
- ✓ A-5: V2 dashboard deleted (ui_assets.py = 423 LoC; vendor/ removed).
- ✓ A-6: Sidecar live; /exchangeInfo total requests 18/24h average over last 7 days.
- ✓ A-7: manager.py = 781 LoC.
- ✓ A-8: Bridge sole writer; CI grep test green for 21 days; fill-latency p95 within 1σ.
- ✓ A-9: Dead pg_notify('force_exit') handler removed; ARCHITECTURE.md §3.2 rewritten in PR #160.
- ✓ A-10: KPI snapshot captured in digest_2026_08_15.md.

## KPI trajectory
| KPI | Plan start | Phase A done | Phase A target | Status |
|---|---:|---:|---:|---|
| KPI-A | 13 | 4 (S13 new add) | ≤5 | ✓ Met |
| KPI-B | 10/17 | 3/17 (FM-17, FM-18, FM-06 partial) | ≤6 | ✓ Met |
| KPI-C | 33% | 18% | ≤25% | ✓ Met |
| KPI-D | 4–7 days | 2.5 days (S13) | ~3 days | ✓ Met |

## Lessons learned
- The 3-firing-now LD-43 sprint in week 1 was the single best ROI decision; subsequent week-to-week digest pace was much calmer.
- The manager carve (A3.T1) over-ran by 1.5 weeks because per-router PRs surfaced more shared module-scope global state than expected; mitigation: per-router PR opened a sibling shared module first.
- Sidecar (A4.T2) shipped 0.5 dev-day under estimate because the loose-coupled fallback was simpler than designed.

## Decisions for Phase B
- Confirm LD-9 Pydantic v2 over msgspec (no change recommended).
- Confirm LD-11 full composition collapse in B (vs staged across B + C) — recommendation: hold to B; ~10 dev-days, parallelisable.
- Confirm LD-21 migration order. RalliV1 (S4) is still blocked on Phase 3.1.17 signing-unification at the time of A-done; expect to ship signing-unification in B.1 weeks 1–2 so S4 is unblocked by B.3.

## Risks carried forward
- RB-4 S4 RalliV1 migration blocked on Phase 3.1.17 signing-unification (HIGH).

## Sign-off request
User: please review and sign off in writing. On sign-off I will cut tag `v0.A` and open the per-phase soft-revert branch `revert/phase_a` for the safety net.

— Engineer
```

### A.10 Sample per-PR rollback note

```markdown
## Rollback note

This PR introduces the `forbid_unknown_fields=True` flag on `MyStrategyConfig`. If a downstream
strategy YAML triggers a `ValidationError` on boot in production:

1. Revert this PR: `git revert <SHA>` then redeploy the manager container.
2. The 1 LoC change reverts cleanly; no data migration. Live PG state is unaffected.
3. Re-investigate the offending YAML key; ticket follow-up to fix the YAML, then re-merge this PR.

There is a `# OK: writer:test-fixture` annotation on `tests/conftest.py:fixture_strategy_config_with_bad_key`
because the test deliberately exercises the loud-fail path — that annotation is permanent and
should stay on revert.
```

---

## 15. Appendix B — Cross-references to source documents

### B.1 Audit findings (AUD-###) referenced in this plan

Resolves to `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md` and `..._TODO_VERIFIED.md`.

- **AUD-001** (CRITICAL) — Orphan `NT-V3/strategy_actor/` tree (`§4.1`) — addressed in A.2.T1.
- **AUD-002** (CRITICAL) — `manager.py` 5,327 LoC monolith — addressed in A.3.T1 (LD-5).
- **AUD-003** (HIGH) — V2 dashboard 6,290 LoC dead — addressed in A.4.T1 (LD-20).
- **AUD-004** (HIGH) — Two `nui_bridge_actor.py` copies — subsumed by AUD-001.
- **AUD-005** (HIGH) — 111 methods on one Actor class — composition collapse in Phase B (LD-11).
- **AUD-006** (MED) — MRO inconsistent — addressed in A.1.T6 (LD-18 (d)) + retroactive sweep (LD-36).
- **AUD-007** (CRITICAL) — Two parallel command sockets — addressed in A.3.T4.
- **AUD-008** (CRITICAL) — Docker-passthrough endpoints — partially addressed in A.4.T5; finished in C.2.
- **AUD-009** (HIGH) — telegram-relay 7+ metadata sources — addressed in W1.T3 (LD-7, LD-43).
- **AUD-010** (MED, DOWNGRADED from HIGH) — Manager port doc drift — addressed in A.4 doc cleanup.
- **AUD-011** (HIGH) — Auth rate-limiter ephemeral — Phase A.4 / Phase B polish.
- **AUD-019** (CRITICAL) — `live_trades` multi-writer fan-in — addressed in A.3.T2 (LD-6).
- **AUD-020** (REFUTED) — index IS present in live PG. No action needed.
- **AUD-021** (HIGH, DOWNGRADED) — `init-db.sh` swallows failures — addressed in A.2.T3 (LD-17).
- **AUD-022** (HIGH) — 50-col `live_trades` schema drift — Phase B B-DB-3 (LD-11 + LD-24).
- **AUD-023** (HIGH) — No applied-versions ledger — addressed in A.2.T3 (LD-17).
- **AUD-024** (HIGH) — Bridge INSERT without ON CONFLICT — addressed in A.3.T2.
- **AUD-025** (HIGH) — ≥22 PG DSN resolvers — addressed in A.2.T2 (escalated to LD-24 Settings singleton in Phase B).
- **AUD-026** (HIGH, LATENT) — `nt_position_id` NULL loophole — Phase A.4 or Phase B polish.
- **AUD-027** (HIGH) — 39 raw `conn.commit()` calls — Phase A.4 / Phase B.
- **AUD-028** (MED) — SQLite-era `?` placeholder shim — Phase A.4.
- **AUD-029** (MED) — `metadata` KV bag 12 writers — Phase B (composition collapse) + LD-7 fix at NUI layer.
- **AUD-035** (CRITICAL) — `forbid_unknown_fields` missing — addressed in W1.T1 + A.1.T7 (LD-18 (a), LD-43).
- **AUD-036** (CRITICAL) — GATE_REGISTRY non-uniformity — addressed in A.1.T5 (LD-18 (c)).
- **AUD-037** (CRITICAL, FIRING NOW) — setup-host-dirs.sh hardcoded — addressed in W1.T2 (LD-43).
- **AUD-038** (HIGH) — 5 copy-pasted overlay loaders — addressed in A.4.T4.
- **AUD-039** (HIGH) — YAML/dataclass dual declaration — addressed in B.1.T3 (LD-10).
- **AUD-040** (HIGH) — strategy_id 5-place agreement — addressed in A.1.T4 (LD-18 (b)).
- **AUD-041** (HIGH) — `HEALTH_MONITOR_CONTAINERS` hardcoded — Phase A.4 / Phase B.
- **AUD-042** (HIGH) — `_ALLOWED_*` frozensets drift — Phase B B-WIRE.
- **AUD-046** (HIGH, FIRING NOW) — Binance -1003 storms — addressed in A.4.T2 (LD-8).
- **AUD-047** (HIGH) — No mixin signature snapshot — addressed in A.1.T6 (LD-18 (d)).
- **AUD-048** (MED) — 76 silent ImportError sites — addressed in A.3.T3.
- **AUD-049** (MED) — `nui_commands` 2 writers no idempotency — addressed in A.4.T3.
- **AUD-050** (MED, FIRING NOW) — metadata seed asymmetry — addressed in W1.T3.
- **AUD-051** (LOW, FIRING NOW) — `strategies` PG row health drift — partial in W1.T3; full in Phase B.
- **AUD-NEW-A** (HIGH) — Four platform docs cite orphan as canonical — addressed in A.2.T1 commit 1 (LD-19).

### B.2 Failure-mode families (FM-##) referenced in this plan

Resolves to `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/02_failure_modes_history.md`.

- **FM-01** — Silent YAML drift / `forbid_unknown_fields` missing — covered by AUD-035 + LD-43 + LD-18 (a) — preventable at write-time post-A.
- **FM-02** — PG DSN resolver fragmentation — covered by AUD-025 + LD-24 — IMP post-B.
- **FM-03** — strategy_id 5-place agreement — covered by AUD-040 + LD-18 (b) — preventable at write-time post-A.
- **FM-04** — GATE_REGISTRY non-uniformity — covered by AUD-036 + LD-18 (c) — preventable at write-time post-A; IMP post-B.
- **FM-05** — setup-host-dirs.sh hardcoded list — covered by AUD-037 + LD-43 — preventable at write-time post-W1; IMP post-B (ntv3 deploy).
- **FM-06** — Cold-start -1003 storms — covered by AUD-046 + LD-8 — MITIG post-A (sidecar); IMP post-B (mandatory sidecar in B.1.4).
- **FM-07** — Bridge/SDK substrate + repo drift — covered by AUD-001 + AUD-NEW-A + LD-19 — preventable post-A.
- **FM-08** — Mixin MRO drift — covered by AUD-006 + LD-18 (d) + LD-11 — preventable post-A; IMP post-B (no mixins).
- **FM-09** — telegram-relay CONFIG_DIR unmounted — covered by AUD-009 + LD-7 + LD-43 — preventable post-W1.
- **FM-10** — NUI command-socket fragmentation — covered by AUD-007 — preventable post-A; IMP post-B (single nui_commands).
- **FM-11** — Mixin signature breakage (`_sl_on_btc_bar`) — covered by AUD-047 + LD-18 (d) — preventable post-A; IMP post-B (typed SDK hooks).
- **FM-12** — Migration drift / DDL drain — covered by AUD-021 + AUD-023 + LD-17 — preventable post-A.
- **FM-13** — Manager monolith blast radius — covered by AUD-002 + LD-5 + LD-26 — design-change post-A; IMP post-C.
- **FM-15** — `live_trades` multi-writer fan-in — covered by AUD-019 + LD-6 + LD-11 — design-change post-A; IMP post-B.
- **FM-16** — Silent `except ImportError` mask — covered by AUD-048 + LD-6's documented-exception pattern — preventable post-A; IMP post-B (lint rule).
- **FM-17** — Audit-driven false-positive churn — meta; covered by `feedback_multi_round_audits.md` + per-PR template (§13). UNCHANGED architecturally; managed operationally.
- **FM-18** — Cold-start DBV3 BLOCK_START churn — UNCHANGED; operational, not architectural.

### B.3 Complexity inventory items (L#-##) referenced in this plan

Resolves to `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/01_complexity_inventory.md`.

- **L1-01** — `manager.py` 5,327 LoC monolith — covered in A.3.T1 (LD-5).
- **L1-02** — `ui_assets.py` 6,727 LoC V2 dashboard — covered in A.4.T1 (LD-20).
- **L1-03** — 5 docker-passthrough endpoints — covered in A.4.T5 / C.2.T2.
- **L1-04** — Two parallel command sockets — covered in A.3.T4.
- **L1-05** — 17 ImportError sites in manager.py — covered in A.3.T3.
- **L1-06** — Manager-as-PG-writer — covered in A.3.T2 (LD-6).
- **L1-07** — telegram-relay YAML re-parse — covered in W1.T3 (LD-7).
- **L1-08** — ARCHITECTURE.md §3.2 stale — covered in A.3.T4.
- **L1-09** — 7 sibling helper extractions — ACCIDENTAL-BUT-SUNK; subsumed by A.3.T1.
- **L2-01** — 22+ PG DSN resolvers — covered in A.2.T2 (escalated to LD-24).
- **L2-02** — 4-writer fan-in on live_trades — covered in A.3.T2.
- **L2-03** — 12-writer fan-in on metadata — covered in Phase B composition collapse.
- **L2-04** — 33 init SQL via `ON_ERROR_STOP=0` — covered in A.2.T3.
- **L2-05** — No applied-versions ledger — covered in A.2.T3.
- **L2-06** — 39 `conn.commit()` calls — Phase A.4 / Phase B.
- **L2-07** — Two `nui_bridge_actor.py` copies — covered in A.2.T1.
- **L2-09** — `nui_commands` + dead pg_notify LISTEN — covered in A.3.T4 + A.4.T3.
- **L3-01** — strategy_id 5 sources — covered in A.1.T4.
- **L3-02** — YAML + dataclass dual declaration — covered in Phase B (LD-10).
- **L3-03** — 4-tier silent fallback chains — covered in A.2.T1 + A.3.T3.
- **L3-04** — `forbid_unknown_fields` missing — covered in W1.T1.
- **L3-09** — setup-host-dirs hardcoded — covered in W1.T2.
- **L3-10** — 16-gate registry uniformity — covered in A.1.T5.
- **L3-11** — 5-mixin canonical MRO — covered in A.1.T6 + Phase B retirement.
- **L4-06** — 76 silent ImportError — covered in A.3.T3.
- **L4-08** — Health-monitor static list — Phase A.4 / Phase B.
- **L4-09** — Orphan tree — covered in A.2.T1.

### B.4 Decision-document cross-references

The full evidence base for this plan lives at:

- `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md` (54 findings)
- `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md` (28 items, 5 P0)
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/00_journey_today.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/01_complexity_inventory.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/02_failure_modes_history.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/03_redesign_option_A_incremental.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/04_redesign_option_B_aggressive.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/05_redesign_option_C_greenfield.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/06_comparison_matrix.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/07_roadmap_per_option.md`

### B.5 Feedback memory cross-references

The behavioural rules governing this plan execution live at:

- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_nt_v3_operating_standards.md` (14 non-negotiable rules)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_long_term_fixes.md` (always choose the architecturally correct fix)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_design_before_code.md` (root-cause schema gaps; do not iterate on brittle heuristics)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_multi_round_audits.md` (≥2 rounds of multi-agent audits before non-trivial implementation)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_verify_audit_findings_at_source.md` (verify audit cites at source before implementing)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_audit_plus_playwright.md` (static audit + Playwright both required for UI work)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_backtest_before_indicator_swap.md` (LD-22 parity testing rationale)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_strategies_separate_repo.md` (LD-41 cross-repo branching)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_keep_repos_synced.md` (cross-repo PR sync)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_pg_dsn_resolution.md` (FM-02 incident report)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_sl_on_btc_bar_signature.md` (FM-11 incident report)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_pg_drain_check_before_ddl.md` (FM-12 incident report)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_cfg_dry_run_pitfall.md` (FM-01 incident report)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_verify_before_destroy.md` (LD-30 sign-off rigour)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_verify_before_implement.md` (NT-core support verification before code)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_container_verification_before_push.md` (rebuild + verify before git push)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/reference_nui_command_flow_architecture.md` (canonical command flow; updated in A.3.T4)
- `/home/neelesh/.claude/projects/-home-neelesh/memory/reference_nt_v3_paths.md` (canonical paths used throughout plan)

---

*End of plan.*

*This plan is one file. It is not the implementation; it is the contract for the implementation. Every PR shipped against it cites the section (`§X.Y.Z`) it executes and the locked decision (`LD-N`) it consumes. Every milestone report verifies the acceptance criteria (LD-40) against live measurements. Every cancel/pivot gate (LD-29) has a verifiable assertion. The destination is Phase C done; the path is honest about the 10–12 month commitment.*
