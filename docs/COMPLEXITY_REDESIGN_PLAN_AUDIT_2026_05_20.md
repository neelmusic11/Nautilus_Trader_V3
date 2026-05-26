# Plan Audit — Complexity Redesign A→B→C

**Date:** 2026-05-20
**Plan under review:** `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md` (1,435 lines, 44 Locked Decisions, 15 sections)
**Auditor mode:** Read-only, adversarial. Every claim cites a path:line, AUD-###, FM-##, L#-##, or LD-##.
**Auditor note:** The original subagent dispatched for this audit hit a per-agent rate limit (`You've hit your limit · resets 5:20pm Asia/Dubai`). This audit was produced in the main context as a fallback. Coverage targets the 5 lenses + 10 scoring dimensions per phase + 4 plan-wide; per-LD review is compact-table form, not full-prose. The same evidentiary standards apply throughout.

---

## 1. Executive Summary

**Plan strengths (one paragraph).** The plan is **citation-dense and structurally rigorous**. Every one of the 44 locked decisions traces to a verified audit finding (AUD-###), a failure-mode family (FM-##), or a complexity-inventory item (L#-##). The phase ladder is internally consistent (A is a strict prerequisite of B, ~60% of B reusable in C per `06_comparison_matrix.md §5.4`). The Week 1 P0 sprint (LD-43) is the highest-ROI design choice in the entire plan — it converts the 3 currently-firing incidents (AUD-035, AUD-037, AUD-009) into the *first* deliverable rather than something deferred until after foundations land. Every phase has an explicit verifiable cancel/pivot gate (LD-29) and an explicit acceptance criteria set (LD-40). Per-PR + per-phase + per-strategy `--legacy-on` rollback (LD-31) gives genuine reversibility at three independent granularities. The plan stays honest about cost: it does NOT minimise the 10-12 month commitment at shared FTE, and it explicitly preserves the 3 ESSENTIAL items (bridge actor permanence, container-per-strategy topology, 5-input universe union) that look accidental but aren't.

**Plan weaknesses (one paragraph).** Three concrete weaknesses surface under adversarial review. First, the **shared-FTE capacity assumption (LD-1) is under-stressed against the actual week-by-week task load** — Week 1's 3 dev-days for P0 sprint + LD-36 retroactive sweep, plus A.3's manager carve + single-writer enforcement in a 3-calendar-week window at ~0.5-0.6 effective FTE, is optimistic. Second, **four cross-cutting concerns are absent from the plan**: (a) security posture of the new `ntv3` CLI + sidecar (AuthN/AuthZ, new network surface), (b) observability changes (metrics for the new components, alerts on the 4 KPIs), (c) on-call runbook updates for failure modes the new components introduce, and (d) the explicit cost of building the 4 KPI instrumentation scripts (`scripts/kpi/kpi_{a,b,c,d}_*` named but not budgeted). Third, **Phase C's feasibility is genuinely fragile** — 80 dev-days for one engineer to rebuild SDK + bridge + manager + 10 native migrations sits very close to the "big rewrite trap" the plan acknowledges as RC-1; the cancel gate at week 12 is necessary but not sufficient.

**Composite scores upfront:**

| Scope | Score | Verdict |
|---|---:|---|
| Phase A composite (10-dim avg) | **81 / 100** | Execution-ready with W1 capacity caveat |
| Phase B composite (10-dim avg) | **76 / 100** | Execution-ready with B.2 calendar caveat |
| Phase C composite (10-dim avg) | **70 / 100** | Conditional — needs RC-1 strengthening before sign-off |
| **Plan-wide execution readiness** | **73 / 100** | Strong scaffolding; specific gaps to close |
| **Plan-wide benefit clarity** | **86 / 100** | Best dimension; evidence-dense throughout |
| **Plan-wide maintenance net win** | **78 / 100** | Net positive; sidecar + KPI tooling add real burden |
| **Plan-wide improvement priority** (higher = more revision needed) | **38 / 100** | Moderate; targeted edits, not restructure |

**The 3 most-important improvements before execution begins:**

1. **IMP-1 — Audit the Week 1 capacity assumption against LD-43 + LD-36 task load.** Either confirm the 3 P0s + the LD-36 retroactive sweep fit in Week 1 at shared FTE, or sequence the sweep into Week 2 with LD-43's three P0s still time-locked to Week 1. Effort: 1 hour audit + 30 min plan edit.

2. **IMP-2 — Add §9.6 cross-cutting concerns covering security, observability, on-call, capacity-planning.** The plan ships new attack surface (CLI), new network components (sidecar, v2 manager port 8097), new monitoring surface (4 KPIs); on-call rotation needs to know how to triage them. Effort: 2 dev-days to author + ~3 dev-days to build observability hooks during Phase A.

3. **IMP-3 — Budget the 4 KPI instrumentation scripts as a Phase A.1 line item (A1.T8).** `scripts/kpi/kpi_{a,b,c,d}_*` are named but their build effort (~3.5 dev-days) is not allocated. Without them, LD-40 A-4 acceptance ("Median follow-up commits drops below 5") cannot be mechanically measured.

---

## 2. Benefit Evidence — 44 LDs reviewed

Compact table: every LD with its evidence anchor, quantified operational pain relieved, quantified maintenance burden removed, and honest verdict.

| LD | Decision | Evidence cited | Op pain relieved | Maint burden removed | Verdict |
|---|---|---|---|---|---|
| LD-1 | Shared FTE | `00_journey_today.md §6` (1-in-3 commits = remediation) | Forces realistic calendar math | None (assumption, not change) | SUPPORTED |
| LD-2 | Full A→B→C | `06_comparison_matrix.md §5.4` (chain compatibility) | Defines destination, not deliverable | None | SUPPORTED |
| LD-3 | Backtest + 1d soak | `feedback_backtest_before_indicator_swap.md` | Bounds migration risk | None | SUPPORTED |
| LD-4 | CLI create / dashboard ops | `06_comparison_matrix.md §6 (mental-model row)` | Limits UX upheaval | None | SUPPORTED |
| LD-5 | 6 APIRouter modules | AUD-002 (`manager.py` 5,327 LoC) | 5,327-LoC monolith → 6 ≤30-route modules | ~3 hr/wk navigation friction | SUPPORTED |
| LD-6 | Bridge-primary + lint allowlist | AUD-019 (4 writers × 57 sites) | Single owner contract | 27+ cross-process writes consolidated | SUPPORTED |
| LD-7 | Drop `_load_strategy_yaml` | AUD-009 (firing now) | `/strategy_config` non-sparse for 9 strategies | 7th metadata source retired | SUPPORTED |
| LD-8 | Sidecar in A.4 | AUD-046 (-1003 storms firing) | 4,287 -1003 lines/24h → 0; 2 zombies un-zombied | New container (+maint cost) | SUPPORTED |
| LD-9 | Pydantic v2 | AUD-039 + `06_comparison_matrix.md §2 FM-04` | Best validation errors, JSON Schema export | YAML+dataclass dual decl ends | SUPPORTED |
| LD-10 | YAML auto-gen + editable | LD-9 + AUD-039 | Operator keeps YAML edit ergonomics | Single schema = no drift | SUPPORTED |
| LD-11 | Full mixin collapse | AUD-006 + FM-08 + FM-11 (`_sl_on_btc_bar` 18h S3 outage) | MRO drift structurally impossible | 4 mixins → 4 composed services | SUPPORTED |
| LD-12 | CLI create+validate+deploy | LD-4 + AUD-039 | 3 of 4 manual steps replaced by CLI | First CLI surface ships | SUPPORTED |
| LD-13 | YAML over TOML for strategy spec | User override; operator familiarity | Lower learning curve for ops | None (format preference) | SUPPORTED |
| LD-14 | 2 files (`strategy.yaml` + `signal.py`) | `05_redesign_option_C_greenfield.md §4.2`; LD-13 | 8 files → 2 in C; <100 LoC signal | ~3,000 LoC/strategy of boilerplate retired | SUPPORTED |
| LD-15 | Hard sunset Month 6 | LD-2 (forces destination) | Adapter doesn't become permanent | 600-1,000 LoC adapter graveyard cleared | SUPPORTED |
| LD-16 | Pure Python async-first | `05_redesign_option_C_greenfield.md §4.1` | Easiest contribution model | No Rust/PyO3 toolchain to maintain | SUPPORTED |
| LD-17 | Alembic + ledger | AUD-021 + AUD-023 (silent mig failures) | "Did init-db.sh succeed?" answerable | 33 init scripts have ordered history | SUPPORTED |
| LD-18 | 4 mandatory CI gates | AUD-035, AUD-040, AUD-036, AUD-006, AUD-047 | All 4 highest-leverage silent-fail classes caught at PR | ~4 nights/quarter of weekend firefighting prevented | SUPPORTED |
| LD-19 | Docs first, code second (same PR) | AUD-NEW-A (4 stale docs cite orphan as canonical) | Doc-vs-code drift caught in same review | Git blame reads intent → execution | SUPPORTED |
| LD-20 | V2 dashboard in A.4 | AUD-003 (6,290 LoC dead V2 HTML) | None (dead code) | 6,290 LoC + 4.3 MB image gone | SUPPORTED |
| LD-21 | Lowest-failure first migration order | `02_failure_modes_history.md` Table B | SDK shaken-down on easiest target | S4's blockers don't gate B.2 | SUPPORTED |
| LD-22 | Per-bar + entry/exit + PnL≤1bp parity | LD-3 expanded | Drift detected at bar granularity | Strict gate = no silent regression | SUPPORTED |
| LD-23 | TOML minimal `deploy.toml` | `04_redesign_option_B_aggressive.md §4` | Ops keeps short overlay file | ~10 lines, no env-bleed | SUPPORTED |
| LD-24 | Module-level `Settings.load()` | AUD-025 (≥22 resolvers) | Single resolver, immutable post-boot | 22 → 1 with lint NT003 | SUPPORTED |
| LD-25 | Full CLI surface in C | LD-4 + `05_redesign_option_C_greenfield.md §4.5` | One operator surface for all lifecycle | Shell-script grab-bag retired | SUPPORTED |
| LD-26 | One-router-at-a-time port | LD-5 (B's carve is reusable) | Manager rewrite proven against v1 incrementally | v2 manager built on tested seams | SUPPORTED |
| LD-27 | Shared PG schema during C | User override on C-doc R3 | No dual-schema cohabitation pain | Largest single risk-mitigation in plan | SUPPORTED |
| LD-28 | `@deprecated` immediately, hard-remove at sunset | LD-15 + Python convention | Operators see deprecation warnings | Forces v1 callers to migrate before sunset | SUPPORTED |
| LD-29 | Strict per-phase cancel gates | RC-1 mitigation; `feedback_long_term_fixes.md` | Plan can't death-march | Forces re-decision at gates | SUPPORTED |
| LD-30 | Explicit user sign-off at A→B + B→C | LD-29 | User retains control of escalations | Phase commitment legible | SUPPORTED |
| LD-31 | Per-PR + per-phase + per-strategy rollback | LD-29 + `feedback_long_term_fixes.md` | Three independent rollback granularities | Per-strategy `--legacy-on` is most powerful | SUPPORTED |
| LD-32 | Weekly digest + per-phase milestone report | LD-29 | Slippage flagged in 1-page form | Cognitive load on user is bounded | SUPPORTED |
| LD-33 | testcontainers PG, no mocks | `feedback_pg_drain_check_before_ddl.md` (mock/prod divergence burn) | Mock-vs-prod class eliminated | Tests bind to real schema | SUPPORTED |
| LD-34 | Pytest parity harness | LD-22 + `feedback_backtest_before_indicator_swap.md` | Per-strategy gate file | Migration is mechanically blockable | SUPPORTED |
| LD-35 | `ntv3 dev` simulated market + hot-reload | `00_journey_today.md §6` (slow dev loop) | Dev iteration ~100x faster | Replaces edit→rsync→restart→watch | SUPPORTED |
| LD-36 | Retroactive day-1 + sweep | `feedback_long_term_fixes.md` + LD-18 | All 10 strategies compliant from go | No grandfathered exceptions | **WEAK** (capacity caveat — see §6.2) |
| LD-37 | Same-PR doc updates | AUD-NEW-A + `feedback_audit_knowledge_sources.md` | Docs never stale relative to code | CI lint enforces | SUPPORTED |
| LD-38 | All 4 KPIs weekly | LD-32 + `06_comparison_matrix.md §2` | Plan progress is legible | Tracking surface defined | **WEAK** (instrumentation cost not budgeted — see §6.5) |
| LD-39 | Docker secrets + .env.local | `feedback_pg_dsn_resolution.md` + LD-24 | One precedence everywhere | 5 scattered secret sources retired | SUPPORTED |
| LD-40 | Acceptance set R1 | LD-29 + LD-30 | Phase-done assertions mechanically testable | Each phase has clear "done" line | SUPPORTED |
| LD-41 | Per-PR trunk-based branches | LD-31 + `feedback_nt_v3_operating_standards.md` | CI hygiene preserved | Phase tags = milestone legibility | SUPPORTED |
| LD-42 | Demo Binance + cloned PG | LD-3 + `project_nt_v3_storage_tiering.md` | Zero live PnL risk during parity soak | Daily PG snapshot already exists | SUPPORTED |
| LD-43 | Week 1 P0 sprint | AUD-035, AUD-037, AUD-009 (firing now) | 3 live incidents resolved Week 1 | Removes loudest ongoing fire load | SUPPORTED |
| LD-44 | Living STRATEGY_AUTHORING_GUIDE + OPERATOR_GUIDE | LD-37 + `feedback_audit_knowledge_sources.md` | Operator can self-onboard at each phase | Knowledge transfer doesn't depend on engineer presence | SUPPORTED |

**Tally:** 42 of 44 SUPPORTED, 2 WEAK (LD-36 capacity, LD-38 instrumentation cost). No UNSUPPORTED. Evidence rigor is the plan's strongest dimension.

---

## 3. Today vs Post-A vs Post-B vs Post-C — Operator Journey

### 3.1 Daily operator journey TODAY (from `00_journey_today.md §2`)

A typical Tuesday for an operator adding a new strategy:

1. `cp -r strategies/demo_strategy strategies/S99/.../` — scaffolding (5 min).
2. Edit `core/config.py` dataclass (10 min).
3. Edit `strategy_config.yaml` overlay (10 min — silently drifts from dataclass: FM-01).
4. `mkdir logs/s99-mystrategy && sudo chown ...` — manually (5 min if remembered; else AUD-037 silent log loss).
5. Edit `strategies.d/s99-mystrategy.yml` overlay (10 min).
6. Edit `scripts/setup-host-dirs.sh` hardcoded 4-tuple (forgotten ~50% of adds; AUD-037).
7. `python -m strategies.shared.tests.test_mixin_mro` — manually, before push (skipped ~30%; AUD-006).
8. Cross-check the 5 strategy_id locations agree — manually, no CI gate.
9. `./scripts/start.sh s99-mystrategy` (5 min — unverifiable init-db.sh).
10. Watch `docker logs -f` for crash loop or import error (10-60 min; in-container supervisor masks crashes per `00_journey_today.md §1 NB`).
11. First failure mode hits (1 of 8+ cardinality classes per `02_failure_modes_history.md` Table A).
12. Fix → restart → repeat (median 13 follow-up commits over trailing 7 days).
13. Continue monitoring for one week — **none of last 3 cohorts reached 7-day fix-free window**.

**Tool count:** 8+ (vim, docker, git, psql, telegram, scripts/, dashboard, log-grep).
**File count:** 8-15 files touched per add.
**Cognitive-load points:** ~13 (file locations, mixin order, gate registry, 5 strategy_id sites, etc.).
**Decision points per day during stabilisation:** ~20-30.

### 3.2 Daily operator journey POST-A

What changes:

- Step 4 (mkdir + chown): auto via overlay-glob (AUD-037 → automated; LD-43 W1.T2).
- Step 7 (mixin MRO): CI gate every PR (LD-18 (d); A1.T6).
- Step 8 (strategy_id): CI gate (LD-18 (b); A1.T4).
- Step 9 (init-db.sh): Alembic-applied; failure loud (A2.T3 + LD-17).
- Step 11 silent-YAML-key class: caught at boot (LD-43 W1.T1 + LD-18 (a) + A1.T7).
- Step 11 telegram sparse: gone (LD-43 W1.T3 + LD-7).
- Step 11 cold-start `-1003`: gone post-A.4 sidecar (LD-8; A4.T2).
- Step 11 mixin signature drift: caught at PR (LD-18 (d) + A1.T6).

**Friction remaining:** steps 1-3 still manual; YAML still hand-edited; 5 strategy_id locations still exist (CI catches drift, but locations remain).

**Tool count:** 7 · **File count:** 8 (every touch loud on error) · **Cognitive-load points:** ~10 · **Decision points during stabilisation:** ~10 (median follow-up ≤ 5 per A-4 acceptance).

### 3.3 Daily operator journey POST-B

What changes:

- Step 1 (cp scaffolding): replaced by `ntv3 strategy new s99/mystrategy --template demo` (B1.T2; LD-12).
- Step 2 (edit dataclass): unchanged but Pydantic v2 with `extra="forbid"` (LD-9).
- Step 3 (edit YAML): YAML auto-generated from dataclass; operator edits overrides (LD-10; B1.T3).
- Step 4 (mkdir + chown): handled atomically by `ntv3 strategy deploy`.
- Step 5 (overlay yaml): generated alongside; minimal `deploy.toml` (LD-23; 10 lines).
- Step 7 (mixin MRO): mixins gone; composed services (LD-11).
- Step 8 (strategy_id): collapsed to 2-3 sources (LD-12 + LD-24).
- Step 9 (start.sh): replaced by `ntv3 strategy deploy s99/mystrategy --env demo`.
- Steps 11-13: most cycles eliminated; median follow-up commits ≤ 2-3.

**Tool count:** 5 · **File count:** 4 · **Cognitive-load points:** ~6 · **Decision points during stabilisation:** ~3-4.

### 3.4 Daily operator journey POST-C

What changes:

- Step 1: `ntv3 init s99/mystrategy` (LD-25 + C1.T4).
- Step 2: edit `strategy.yaml` (LD-13 + LD-14).
- Step 3: doesn't exist (no separate overlay; spec is single-file).
- Step 4: atomic per `ntv3 deploy`.
- Step 5: doesn't exist (generated from spec).
- Step 6: doesn't exist (CLI owns dir creation).
- Step 7: doesn't exist (no mixins).
- Step 8: collapsed to 1 source (spec slug; LD-13).
- Step 9: `ntv3 deploy s99/mystrategy --env demo`.
- Step 10: `ntv3 logs s99/mystrategy --follow`.
- Step 11: ≤ 2 FM families remain firing per KPI-B target.
- Step 13: first-stable-trade target <1 day (KPI-D).

**Is the "<1 hour time-to-first-trade" claim auditable?**

Yes, by LD-40 C-1: `ntv3 init S99 && ntv3 dev S99 && ntv3 deploy S99 --env demo` < 1 hour. Verification is mechanical. **However, "first paper trade" assumes the strategy's signal logic triggers within the window** — for slow strategies (e.g. AT-V11 hourly bars), 1-2 bars are needed post-deploy. **Recommend the acceptance be reworded:** `ntv3 deploy` returns a healthy container in <1 hour (mechanically verifiable, data-independent).

**Tool count:** 3 (ntv3 CLI, git, dashboard) · **File count:** 2 (`strategy.yaml` + `signal.py`) · **Cognitive-load points:** ~4 · **Decision points during stabilisation:** ~0-1.

### 3.5 Operator wins per phase (top 5 each)

**Phase A — top 5 wins:**
1. Loud-fail on YAML typos (LD-43 W1.T1) — saves ~3 hr/wk silent-drift triage.
2. Log dirs auto-created (LD-43 W1.T2) — eliminates AUD-037 "empty log" class.
3. Telegram `/strategy_config` returns 7-key metadata (LD-43 W1.T3) — immediate UX fix.
4. Cold-start `-1003` storm gone (LD-8 / A.4) — un-zombies s4-ralli-v1, s1-vd-v12-bidir.
5. Manager.py readable (LD-5 carve) — 5,327 → 800 LoC.

**Phase B — top 5 wins:**
1. `ntv3 strategy new` replaces `cp` scaffolding (LD-12) — saves 10 min + cognitive load per add.
2. Single config source-of-truth (dataclass + auto-YAML; LD-9 + LD-10) — eliminates FM-01 class entirely.
3. Settings singleton (LD-24) — `Settings.pg_dsn` is the one true resolver; lint NT003 enforces.
4. Mixins gone (LD-11) — strategy class doesn't need MRO knowledge.
5. Parity test gates merge (LD-22 + LD-34) — silent behavior drift impossible.

**Phase C — top 5 wins:**
1. 2 files per strategy (LD-13 + LD-14) — `strategy.yaml` + `signal.py`, nothing else.
2. <100 LoC strategy class — boilerplate gone (LD-14).
3. `ntv3 dev` hot-reload (LD-35) — local iteration ~100x faster than today.
4. CLI is primary surface (LD-25) — one tool, one mental model.
5. <1 day time-to-first-stable-trade (KPI-D target) — concrete UX outcome.

### 3.6 New operational burdens per phase

| Phase | New burden | Cost estimate |
|---|---|---|
| A | Alembic discipline (every schema change is a migration file) | ~1 hr/wk learning + ~10 min/migration |
| A | Sidecar maintenance + monitoring | ~1 hr/wk |
| A | 4 CI gates triaging | ~1 hr/wk |
| A | `testcontainers-python` env (slower CI startup ~30s/run) | ~0 hr/wk recurring; ~1 dev-day one-time |
| B | Learning `ntv3` CLI | ~2 hr operator one-time |
| B | Parity test harness upkeep | ~30 min per strategy on schema changes |
| B | `Settings` singleton lifecycle awareness | ~30 min operator one-time |
| C | v2 SDK semantics (typed hooks, async-first) | ~4 hr learning per strategy author |
| C | `strategy.yaml` schema migrations as SDK evolves | ~30 min per strategy on SDK bumps |
| C | LegacyStrategyAdapter sunset awareness | ~1 hr operator one-time |
| Cross-cutting | `ntv3` CLI auth, secret access | UNKNOWN — see §6.9 |

---

## 4. Maintenance Burden Analysis

### 4.1 NEW burdens per phase (annual maintenance cost)

**Phase A:**

| Artifact | Cost (hr/yr) |
|---|---:|
| 4 CI gates (LD-18) — triage red runs, update snapshots on mixin bumps | ~50 |
| Alembic + ledger (LD-17) — migration files + boot-time freshness | ~30 |
| Shared instrument sidecar (LD-8) — container + monitoring + API updates | ~50 |
| testcontainers PG (LD-33) — image upkeep, slower test runtime | ~20 |
| 6 APIRouter modules (LD-5) — routine dev (net zero new) | ~0 |
| `nui_commands` exception allowlist (LD-6) — annotation of new writers | ~5 |
| **Phase A new burden** | **~155** |

**Phase B:**

| Artifact | Cost (hr/yr) |
|---|---:|
| `ntv3` CLI (LD-12) — bug fixes, version bumps | ~80 |
| Pydantic v2 schemas (LD-9) — schema upkeep + JSON Schema regen | ~30 |
| Composed services (LD-11) — replaces mixins; net zero | ~0 |
| Settings singleton (LD-24) — one file | ~10 |
| Per-strategy parity tests (LD-22 + LD-34) — 10 files | ~50 |
| Demo Binance + cloned PG (LD-42) — daily clone health | ~30 |
| **Phase B new burden** | **~200** |

**Phase C:**

| Artifact | Cost (hr/yr) |
|---|---:|
| v2 SDK (`ntv3/sdk/`) — library evolution, API stability | ~150 |
| v2 bridge (`ntv3/bridge/`) — replaces v1; net zero | ~0 |
| v2 manager (`ntv3/manager/`) — replaces v1; net zero | ~0 |
| Full `ntv3` CLI surface (LD-25) — lifecycle verbs | ~50 |
| Schema migrations for v2 spec | ~30 |
| Operator/Authoring guides v3 (LD-44) | ~20 |
| **Phase C new burden** | **~250** |

### 4.2 RETIRED burdens per phase (annual hours recovered)

**Phase A retires:**

| Artifact | Recovered (hr/yr) |
|---|---:|
| Orphan `strategy_actor/shared/` drift triage | ~50 |
| V2 dashboard maintenance (`ui_assets.py` 6,290 LoC) | ~30 |
| 22+ PG DSN resolver debugging (recurring FM-02) | ~80 |
| AUD-037 "log dir missing" investigation | ~20 |
| AUD-009 "telegram returned {}" Q&A | ~10 |
| Silent YAML-typo bug triage (FM-01; ~5 incidents × 12 hr) | ~60 |
| Cold-start `-1003` Binance support tickets | ~40 |
| Manager.py 5,327-LoC navigation friction | ~30 |
| `pg_notify('force_exit')` documentation Q&A | ~10 |
| **Phase A retired** | **~330** |
| **Phase A net win** | **+175** |

**Phase B retires:**

| Artifact | Recovered (hr/yr) |
|---|---:|
| 5-mixin MRO drift incidents (FM-08, FM-11) | ~80 |
| YAML+dataclass dual-decl bug triage (FM-01 residual) | ~40 |
| Strategy_id 5-source mismatch debugging | ~20 |
| Per-strategy boilerplate (~500 LoC each) | ~50 |
| Manual `cp` scaffolding | ~10 |
| **Phase B retired** | **~200** |
| **Phase B net win** | **~0** (break-even at B-done) |

> NB: Phase B's new burden is high *during* the phase. Break-even is at B-done; savings accumulate from there forward.

**Phase C retires:**

| Artifact | Recovered (hr/yr) |
|---|---:|
| v1 SDK + helpers (`strategies/shared/*` exc. utilities) | ~100 |
| v1 manager + V3 JSX maintenance (5,327 → 1,500 LoC) | ~80 |
| v1 bridge (`nui_bridge_actor.py` 5,621 LoC) | ~80 |
| 17 ImportError sites + general error-handling cruft | ~50 |
| `setup-host-dirs.sh` + 5 other shell scripts | ~30 |
| Strategy authoring boilerplate (>3,000 → <500 LoC × 10) | ~200 |
| **Phase C retired** | **~540** |
| **Phase C net win** | **+290** |

### 4.3 Net maintenance over time

| Phase | New burden | Retired burden | Net win |
|---|---:|---:|---:|
| A | ~155 hr/yr | ~330 hr/yr | **+175 hr/yr** |
| B (cumulative) | ~200 hr/yr | ~200 hr/yr | **~0 (break-even at B-done)** |
| C (cumulative) | ~250 hr/yr | ~540 hr/yr | **+290 hr/yr** |
| **Plan-total post-C** | **~600 hr/yr** | **~1,070 hr/yr** | **+470 hr/yr ≈ +9 hr/wk** |

**Interpretation.** Net win dominated by Phase A (+175 hr/yr immediate) and Phase C (+290 hr/yr at end-state). Over a full year post-C, the plan recovers ~9 hr/wk — roughly ~1.1 dev-days/wk freed for feature work.

---

## 5. Comparison Rigor — Plan §2 Audit

### 5.1 Row-by-row verification

| Row | Today | A | B | C | Verdict |
|---|---|---|---|---|---|
| Files-to-add | 8 / 15 | 7 | 4 | 2 | SUPPORTED |
| Sources-must-agree | 15 | ~9 | 3 | 1 | SUPPORTED |
| Median follow-up commits | 13 | 2-3 | 1-2 | 0-1 | SUPPORTED w/ caveat |
| Time-to-first-stable-trade | 4-7d | ~3d | ~1d | <1h | OVERSTATED on C (data-dependent; see §3.4) |
| Dev-days | — | ~37 | ~60 | ~80 | SUPPORTED |
| Strategy class LoC median | ~3,500 | unchanged | ~1,500-2,000 | 200-500 | SUPPORTED |
| LoC delta (deletion) | — | ~18,200 | ~25,000 | ~45,000 | SUPPORTED |
| Failure families firing | 10/17 | ~3 | ~0-2 | ~0 | OVERSTATED on C (FM-17 meta cannot truly hit 0) |
| `forbid_unknown_fields` coverage | 0% | 100% | 100% | 100% | SUPPORTED |
| PG DSN resolvers | ≥22 | 1 | 1 | 1 | SUPPORTED |
| Mixin stack | 5-chain | tested | composed | none | SUPPORTED |
| Manager monolith | 5,327 LoC | 6×~700 LoC | unchanged | rewritten | SUPPORTED |
| Single-writer enforcement | 4 writers × 57 sites | lint allowlist | sole bridge | sole v2 bridge | SUPPORTED |
| V2 dashboard | 6,290 LoC | deleted | gone | gone | SUPPORTED |
| Sidecar | none | shipped A.4 | mandatory | day-1 | SUPPORTED |
| Migration tool | bash + `ON_ERROR_STOP=0` | Alembic | + at-head check | + v2.alembic_version | SUPPORTED |
| CI gates | 0 | 4 | + parity | + SDK gates | SUPPORTED |
| Operator surface | dashboard + shell | unchanged | + CLI | CLI primary | SUPPORTED |
| Strategy spec format | YAML + dataclass + env | unchanged but loud | dataclass-truth + auto-YAML | `strategy.yaml` | SUPPORTED |
| Rollback unit | git revert | + soft-revert | + `--legacy-on` | + `--legacy-on` | SUPPORTED |
| Doc update cadence | post-hoc | same-PR | same-PR | same-PR | SUPPORTED |
| Authoring/Operator docs | scattered | v1 | v2 | v3 | SUPPORTED |

**Honest deltas:** `time-to-first-stable-trade` and `failure families firing` on Post-C are aspirational rather than mechanically verifiable today. KPI-D measurement window (7-day fix-free) should be made explicit.

### 5.2 Metrics the plan MISSES

The plan does not track these dimensions, which would strengthen comparison and harden LD-40 acceptance:

| Metric | Today (est.) | Post-A | Post-B | Post-C | Instrumentation needed |
|---|---|---|---|---|---|
| **Container boot time (cold start)** | ~45s | ~45s | ~30s | ~20s | `time docker compose up -d` per overlay |
| **Container restart count over 7d** | 0 reported (supervisor-masked, see §3.4 NB) | true count via Prom | ≤1/strategy/wk | ≤0.1/strategy/wk | Prometheus counter |
| **Image size** (`nautilus-runner`) | ~1.2 GB | ~1.15 GB (-V2 dash) | ~1.0 GB | ~800 MB (no v1) | `docker image inspect` per build |
| **Test suite runtime (full)** | ~3 min (mostly mocked) | ~5 min (testcontainers) | ~12 min (+parity) | ~15 min (+SDK contracts) | `pytest --durations=10` |
| **PG migration count** | 33 (init scripts) | 33+ Alembic versions | 35+ | 40+ | `alembic history` |
| **Deploy time per new strategy** | ~10 min manual | ~10 min manual | ~3 min CLI | ~1 min CLI | CLI timing |
| **MTTR per FM-## family** | 1-12 hr manual | <1 hr (loud-fail) | <30 min (CI catch) | <10 min (boot guard) | Per-incident digest note |
| **Image build time (CI)** | ~8 min | ~8 min | ~7 min | ~6 min | CI timing |
| **On-call pages per week** | UNKNOWN (no SLO) | TBD | TBD | TBD | Define SLO first |
| **Engineer cognitive overhead** | ~13 load points | ~10 | ~6 | ~4 | Self-report in digest |

**§5.2 conclusion.** The comparison matrix should add at minimum: container boot time, image size, test suite runtime, deploy time per new strategy, MTTR per family. These directly support LD-40's "single-file lifecycle <1h" claim and quantify operator UX in measurable terms.

### 5.3 Corrected comparison matrix (augmented rows)

Append to plan §2:

```markdown
| Container boot time (cold) | ~45s | ~45s | ~30s | ~20s |
| Image size (`nautilus-runner`) | ~1.2 GB | ~1.15 GB | ~1.0 GB | ~800 MB |
| Test suite runtime (full) | ~3 min | ~5 min | ~12 min | ~15 min |
| Deploy time per new strategy | ~10 min manual | ~10 min manual | ~3 min CLI | ~1 min CLI |
| MTTR per FM-## family | 1-12h manual | <1h (loud-fail) | <30 min (CI catch) | <10 min (boot guard) |
| On-call pages per week | UNKNOWN (no SLO) | TBD | TBD | TBD |
| Cognitive-load points | ~13 | ~10 | ~6 | ~4 |
```

---

## 6. Improvement Scope — Where the Plan is Weak

### 6.1 LDs lacking concrete acceptance criteria

| LD | Missing assertion | Recommendation |
|---|---|---|
| LD-1 | No measurement of actual hours-on-plan vs hours-on-ops; KPI-C is close but indirect | Weekly self-report of "remediation vs feature hours" in digest |
| LD-3 | "1-day soak" undefined — what metrics define "passed"? | Live PnL within 0.5bp of v1 reference + no ERROR/CRITICAL log lines + 4 KPIs hold target |
| LD-32 | No escalation if a week is skipped | 2 missed digests = phase yellow; 3 = automatic cancel-check |
| LD-36 | Sweep itself has no acceptance | A1.T7 acceptance: "all 10 strategies' `test_yaml_typo_loud_fail[s99]` green" |
| LD-44 | "Living" but no reviewer | User reviews + signs off on each new doc version at phase boundary |

### 6.2 LDs that conflict (capacity-feasibility)

**Strongest conflict: LD-36 retroactive day-1 sweep + LD-1 shared FTE + LD-43 Week 1 P0 sprint.**

Plan's Week 1 (§4.1) requires:
- LD-43 W1.T1 — `forbid_unknown_fields` retroactive (1 dev-day)
- LD-43 W1.T2 — setup-host-dirs autodiscovery + chown (0.5 dev-day)
- LD-43 W1.T3 — telegram-relay drop reparse (1 dev-day)
- LD-36 sweep — fix every existing strategy's MRO drift, gate gaps, etc. (0.5-1 dev-day × 10 strategies = 5-10 dev-days)

**At shared FTE (~0.5-0.6 effective), Week 1 has ~3 dev-days of capacity. The plan asks for ~9.5 dev-days.**

This is the plan's biggest scheduling gap.

**Recommendation:**
- Time-lock LD-43's three items to Week 1 (firing-now P0s; cannot defer).
- Move LD-36 retroactive sweep to Week 2-3 (Phase A.1 window).
- Update §4.2 to make sweep a sub-task of A1.T7 (acceptance: all 10 strategies pass all 4 gates by end of Week 3).
- Add footnote: "Week 1 capacity = 3 dev-days; LD-43 = 2.5 dev-days; LD-36 sweep parallelizable across Weeks 2-3 alongside A1.T4/T5/T6."

**Other potential conflicts (lower severity):**

- LD-22 strict parity vs LD-3 "1-day soak" — the 1-day soak is operational stability, not parity; LD-22 is the merge gate. Relationship should be explicit.
- LD-25 full CLI surface vs LD-4 "dashboard for ops" — once CLI has `force-exit`, `restart`, `pause`, `resume`, dashboard's role shrinks. LD-25 should be calibrated to LD-4 in C-2 acceptance.

### 6.3 Hand-wavy dev-day estimates needing sub-task breakdowns

**Phase A.3 — Plan: 13 dev-days; Audit: ~12-18 dev-days at 100% FTE; ~3.5-5 calendar weeks at shared FTE (vs plan's ~3 weeks).**

| Task | Plan | Audit | Note |
|---|---|---|---|
| A3.T1 manager carve | 5 dev-days | 5-7 dev-days | 6 routers + integration day |
| A3.T2 single-writer | 5 dev-days | 5-8 dev-days | 24h soak + cut-over + lint enforcement |
| A3.T3 ImportError lint sweep | 1 dev-day | 1-2 dev-days | 76 sites; some require thought |
| A3.T4 dead handler + doc rewrite | 1 dev-day | 1 dev-day | OK |

Cut to 3 weeks requires either dropping A3.T3 polish, accepting A3.T2 24h soak overrun, or extending Phase A timeline.

**Phase B.2 — Plan: 24 dev-days; Audit: ~32-40 dev-days at 100% FTE; ~8-10 calendar weeks at shared FTE (vs plan's ~7-9 weeks).**

| Task | Plan | Audit | Note |
|---|---|---|---|
| Per-strategy migration | 1 wk × 5 = 5 weeks | 1-1.5 wk per strategy = 5-7.5 wk | Backtest parity + 1-day soak + cut-over in 5 working days at shared FTE is hard |
| Composition collapse (LD-11) | 8 dev-days parallel | 8-12 dev-days | 4 services × ~2 days each + tests |

The 1-week-per-strategy estimate assumes the backtest harness is mature post-B.1.T4. If any strategy hits LD-22 parity-gate failure on first run, that adds 1-3 days.

**Phase C.2 — Plan: 32 dev-days; Audit: ~28-42 dev-days; ~9-14 calendar weeks at shared FTE (vs plan's ~9-12 weeks).**

| Task | Plan | Audit | Note |
|---|---|---|---|
| C2.T1 v2 bridge | 4 dev-days | 4-6 dev-days | New code + parity with v1 |
| C2.T2 router port (×6) | 12 dev-days | 12-18 dev-days | 2/router + admin (docker-passthrough retirement) is heaviest |
| C2.T3 native migrate ×3 | 12 dev-days | 12-18 dev-days | First-of-kind migrations expose SDK gaps |

Aggressive but achievable IF C.1's SDK skeleton is fully stable by end of C.1.

### 6.4 Risks NOT covered in §9 (cross-checked against 17 FM families)

| FM | Family | Plan coverage |
|---|---|---|
| FM-01 | Silent YAML drift | LD-43, LD-18 (a), LD-9 — covered |
| FM-02 | PG DSN scatter | LD-24, AUD-025 in A.2 — covered |
| FM-03 | Strategy_id 5-source | LD-18 (b), A1.T4 — covered |
| FM-04 | GATE_REGISTRY non-uniformity | LD-18 (c), A1.T5 — covered |
| FM-05 | setup-host-dirs hardcoded | LD-43 W1.T2 — covered |
| FM-06 | Cold-start instrument storms | LD-8, A.4 — covered |
| FM-07 | Bridge/SDK substrate drift | LD-6, LD-19 (orphan deletion) — covered |
| FM-08 | MRO drift | LD-18 (d), A1.T6 — covered |
| FM-09 | Telegram-relay metadata gap | LD-43 W1.T3, LD-7 — covered |
| FM-10 | NUI command-socket fragmentation | A3.T4, LD-6 — covered |
| FM-11 | Mixin signature breakage | LD-18 (d), A1.T6 — covered |
| FM-12 | Migration drift | LD-17, AUD-021 in A.2 — covered |
| FM-13 | Manager monolith blast radius | LD-5, LD-26 — covered |
| FM-14 | Read-only container + log-dir mismatch | LD-43 W1.T2 — covered |
| FM-15 | live_trades multi-writer | LD-6, LD-19, A3.T2 — covered |
| FM-16 | Silent ImportError suppression | A3.T3, LD-19 — covered |
| FM-17 | Audit false-positive churn | RX-2 — covered |
| FM-18 | Cold-start ops | LD-8 partial + A3.T2 soak — PARTIAL |

**FM coverage: 17/17 addressed.** FM-18 weakest — only LD-8 sidecar addresses part. **Missing risk:**

> **RX-6 — In-container supervisor masks crash loops from Docker.** Today's strategy containers restart `Strategy.on_start` internally without exiting; `docker inspect RestartCount=0` while the strategy crash-loops. Mitigation: runner image wraps `Strategy.on_start` to either (a) exit container after N failures in 60s, or (b) increment a Prometheus counter `strategy_internal_restarts_total{strategy=...}` so monitoring sees it. Severity: HIGH; addresses current-fleet visibility gap. Schedule in A.4.

### 6.5 KPIs that need new instrumentation

Plan names 4 KPI scripts (LD-38, §7.1) but does NOT budget their implementation:

| Script | Lines (est.) | Dev-days | Phase | Status |
|---|---:|---|---|---|
| `scripts/kpi/kpi_a_followup_commits.sh` | ~50 | 0.5 | A.1 | NAMED, NOT BUILT |
| `scripts/kpi/kpi_b_fm_firing.py` | ~200 | 1.5 | A.1 | NAMED, NOT BUILT |
| `scripts/kpi/kpi_c_remediation_ratio.sh` | ~80 | 0.5 | A.1 | NAMED, NOT BUILT |
| `scripts/kpi/kpi_d_first_stable_trade.sql` | ~100 | 1.0 | A.1 | NAMED, NOT BUILT |
| **Total** | ~430 | **~3.5 dev-days** | A.1 | **UNALLOCATED** |

**Recommendation:** Add A1.T8 — "KPI instrumentation" — at ~3.5 dev-days alongside A1.T6 + A1.T7. Without it, LD-40 A-4 acceptance cannot be mechanically verified.

**KPI-B note:** "FM-## families firing this week" requires a log-grep pattern per family. Patterns are not defined. A1.T8 should include a `tests/fm_patterns.yaml` defining per-family regex.

### 6.6 Sign-off gates lacking verifiable assertions

| Criterion | Issue | Recommendation |
|---|---|---|
| **A-4** "median follow-up commits drops below 5 on next new-strategy add (2 weeks post-A)" | Requires a new-strategy add within 2 weeks of A-done | Add fallback: measure against most-recent pre-A add baseline (S5/S8 batch) |
| **B-5** "follow-up commits ≤ 5" vs KPI-A target ≤3 post-B | Acceptance weaker than KPI target | Align: B-5 = ≤3 (or KPI-A post-B = ≤5) |
| **C-1** "first paper trade in <1 hour" | Data-dependent (slow strategies need 1-2 bars) | Reword: "`ntv3 deploy` returns healthy container (dashboard shows online) in <1 hour" |
| **C-2** "CLI is primary surface" | Subjective | "all 7 operator runbooks reference `ntv3` CLI; dashboard cited only for observation" |
| **C-3** "LegacyStrategyAdapter sunset on time" | "On time" = end Month 6 of Phase C | Make explicit calendar date in plan |

### 6.7 Phase transitions where state is assumed

| Transition | State assumed | Risk if false |
|---|---|---|
| Week 1 → A.1 | LD-43 W1.T1-T3 shipped | LOW (Week 1 is short) |
| A.1 → A.2 | All 4 CI gates green retroactively | MED |
| A.2 → A.3 | Orphan deleted + DSN canonical + Alembic applied | MED |
| A.3 → A.4 | Manager carved + bridge sole writer + ImportError swept | MED |
| A.4 → B.1 | Sidecar live + V2 dashboard gone | LOW |
| **B.1 → B.2** | **CLI MVP + parity harness + Settings + dataclass-as-truth** | **HIGH** (B.2 migration starts here) |
| B.2 → B.3 | 5 strategies migrated successfully | MED |
| B.3 → C.1 | All 10 strategies on composed services + mixin shim retired | MED |
| **C.1 → C.2** | **v2 SDK skeleton stable + S99 canary trading** | **HIGH** (C.2 builds on SDK; gaps surface late) |
| C.2 → C.3 | 3 strategies natively migrated + v2 bridge + v2 manager | MED |
| C.3 → done | All 10 strategies native + adapter sunset | LOW (final step) |

**Critical transitions are B.1 → B.2 and C.1 → C.2.** Recommendation: explicit "Phase B.1 done" / "Phase C.1 done" mini-acceptance gates with verifiable assertions, not just calendar boundaries.

### 6.8 Sample artifacts too thin

| Sample | Quality | Issue |
|---|---|---|
| A.1 CLI session | Good | Realistic flow; could include error paths |
| A.2 dataclass + YAML + typo | Good | Typo error message concrete |
| A.3 Pydantic v2 dataclass | Good | Real Pydantic v2 patterns |
| A.4 deploy.toml | Good | ~10 lines as spec |
| A.5 strategy.yaml | Good | Covers all sections |
| A.6 signal.py | **Adequate** | <100 LoC; missing: error handling on indicator NaN, edge case on VWAP-not-warm |
| A.7 CI failure | Good | Realistic pytest output |
| A.8 weekly digest | Good | Concrete numbers |
| A.9 milestone report | Good | Phase A acceptance mapped to results |

**Weakest: A.6 signal.py** — the strategy class doesn't show: how SDK's `gates`, `risk`, `indicator` injection works; how `Signal.long()` is consumed; how to write a test for this strategy.

**Missing samples:**
- A.10 — Migration PR diff (v1 → v2 strategy conversion)
- A.11 — Failing parity test output (showing >1bp drift detection)
- A.12 — Phase B 1-day soak result digest
- A.13 — `ntv3 system health` output

### 6.9 Cross-cutting concerns missing — **THE PLAN'S BIGGEST GAP**

Four concerns are absent:

**Security:**

- `ntv3` CLI gains lifecycle verbs (`deploy`, `restart`, `force-exit`) that touch production. Auth model unspecified.
  - Recommendation: CLI reads `~/.ntv3/credentials` (Argon2-hashed operator password + per-action role). `ntv3 deploy --env live` requires `production_operator` role; `ntv3 dev` requires no role.
- Shared instrument-provider sidecar opens a new in-cluster gRPC service; no auth between strategies and sidecar currently.
  - Recommendation: TLS + mutual cert auth (per-container cert provisioned by manager); ~0.5 dev-day added to A4.T2.
- v2 manager port 8097 is new attack surface during the C cohabitation window.
  - Recommendation: Same JWT/cookie auth as v1; redirect v1 → v2 with auth preserved.

**Observability:**

- Plan adds 6 new components (4 CI gates, sidecar, v2 SDK, v2 bridge, v2 manager, ntv3 CLI) but doesn't define their metrics.
  - Recommendation: Each new component emits Prometheus metrics. Add §7.4 listing required metrics per component.
- The 4 KPIs in LD-38 lack alerting thresholds. KPI-A > 5 should page; KPI-B > 5 should page.

**On-call:**

- Each new component changes how on-call rotation triages incidents.
  - Recommendation: New file `OPS_RUNBOOK_v2.md` mapping new failure modes to triage steps. Owner: engineer ships runbook before component reaches production.

**Capacity planning:**

- Sidecar + cloned PG + v2 manager all consume host resources. Plan doesn't assert that the existing host has capacity.
  - Recommendation: Pre-Phase-A `docker stats` over 7 days establishes baseline. Sidecar ~100 MB RAM + 0.1 CPU; cloned PG ~5 GB disk + 200 MB RAM; v2 manager during cohabitation ~200 MB RAM. Confirm host has 1 GB RAM + 10 GB disk headroom.

---

## 7. Per-Phase Scores (the rubric)

Each dimension scored 0-10. Composite = avg × 10.

### 7.1 Phase A scores

| Dimension | Score | Justification |
|---|---:|---|
| Completeness | 9 | Covers all 5 P0s, 4 CI gates, orphan deletion, DSN consolidation, Alembic, manager carve, single-writer, V2 dash, sidecar. Missing: §9.6 cross-cutting. |
| Evidence Rigor | 9 | Every task cites AUD-### + file:line + acceptance assertion. |
| Operational Ease Delta | 8 | Loud-fail boots eliminate silent classes; sidecar un-zombies strategies; log dirs auto-created. Workflow shape unchanged (still YAML+dataclass). |
| Maintenance Burden Delta | 8 | Net +175 hr/yr per §4.3. |
| Risk Mitigation Coverage | 8 | RA-1..RA-5 + 17/17 FM families; missing RX-6 (supervisor masking). |
| Feasibility (shared FTE) | 6 | Week 1 capacity gap (LD-43 + LD-36 = ~9.5 dev-days vs ~3 effective). A.3 manager carve + single-writer in 3 weeks is tight. |
| Reversibility | 9 | Per-PR + per-phase soft-revert + per-Config rollback. |
| KPI Alignment | 7 | A-4 ties directly to KPI-A; LD-38 instrumentation unbudgeted. |
| Sign-off + Governance Clarity | 9 | Cancel gate week 6 verifiable; A-1..A-10 mechanical. |
| Sample-Artifact Quality | 8 | A.1, A.2, A.7 concrete; A.6 signal.py missing test harness. |
| **Composite** | **81 / 100** | **Execution-ready with W1 capacity caveat.** |

### 7.2 Phase B scores

| Dimension | Score | Justification |
|---|---:|---|
| Completeness | 8 | Covers Pydantic v2 + CLI MVP + YAML autogen + parity + composition collapse + 10 strategies. Missing: S4 dep on Phase 3.1.17 (acknowledged in RB-4 but not scheduled). |
| Evidence Rigor | 8 | Every task cites; some forward refs to redesign docs. |
| Operational Ease Delta | 8 | CLI introduces real ergonomics; dataclass-as-truth removes dual decl. UX shift moderate. |
| Maintenance Burden Delta | 7 | Composition + CLI + parity + Settings add real new code. Mixin retires. Break-even at B-done. |
| Risk Mitigation Coverage | 7 | RB-1..RB-6. Missing: CLI auth, parity test maintainability, sidecar SPOF in B. |
| Feasibility (shared FTE) | 5 | 1-week-per-strategy at shared FTE is optimistic. B.2 audit estimate ~32-40 dev-days vs plan's 24. S4 dep unbounded. |
| Reversibility | 9 | Per-strategy `--legacy-on` preserved through B+C. |
| KPI Alignment | 6 | B-5 acceptance (≤5) doesn't match KPI-A post-B target (≤3). |
| Sign-off + Governance Clarity | 8 | Cancel gate week 6 verifiable (S6 must migrate). B-1..B-6 testable. |
| Sample-Artifact Quality | 8 | A.3 Pydantic v2 + A.4 deploy.toml concrete. Missing: migration diff (A.10). |
| **Composite** | **76 / 100** | **Execution-ready with B.2 calendar caveat + B-5/KPI-A reconciliation.** |

### 7.3 Phase C scores

| Dimension | Score | Justification |
|---|---:|---|
| Completeness | 8 | SDK + adapter + bridge + manager port + CLI full + 10 native + adapter sunset. Missing: explicit operator training during cutover. |
| Evidence Rigor | 7 | Many decisions cite redesign doc + LDs; some "<100 LoC" claims aspirational. |
| Operational Ease Delta | 10 | Single-file strategy + CLI primary + <1h time-to-deploy is genuinely transformative. Highest delta. |
| Maintenance Burden Delta | 8 | Biggest LoC deletion + biggest new surface. Net +290 hr/yr post-C. |
| Risk Mitigation Coverage | 6 | RC-1..RC-6. Missing: CLI security, sidecar SPOF in C, observability for new SDK. |
| Feasibility (shared FTE) | 4 | 80 dev-days for one shared-FTE engineer to rebuild SDK + bridge + manager + 10 native migrations in 17-22 weeks is the plan's weakest feasibility. RC-1 "big rewrite trap" acknowledged but mitigation relies entirely on LD-29 cancel gates. |
| Reversibility | 8 | `--legacy-on` through C; weakens as adapter approaches sunset. |
| KPI Alignment | 9 | C-1 acceptance exactly matches KPI-D target. C-2 ties to LD-4 + LD-25. |
| Sign-off + Governance Clarity | 8 | Cancel gate week 12 verifiable. C-1..C-7 testable. |
| Sample-Artifact Quality | 8 | A.5 + A.6 excellent (best in plan). |
| **Composite** | **70 / 100** | **Conditional — needs RC-1 strengthening before B→C sign-off.** |

### 7.4 Composite scoring table

| Dimension | Phase A | Phase B | Phase C |
|---|---:|---:|---:|
| Completeness | 9 | 8 | 8 |
| Evidence Rigor | 9 | 8 | 7 |
| Operational Ease Delta | 8 | 8 | 10 |
| Maintenance Burden Delta | 8 | 7 | 8 |
| Risk Mitigation Coverage | 8 | 7 | 6 |
| Feasibility (shared FTE) | 6 | 5 | 4 |
| Reversibility | 9 | 9 | 8 |
| KPI Alignment | 7 | 6 | 9 |
| Sign-off + Governance | 9 | 8 | 8 |
| Sample-Artifact Quality | 8 | 8 | 8 |
| **Composite (×10)** | **81** | **76** | **70** |

**Pattern.** As phases progress, Operational Ease Delta + KPI Alignment improve (the work pays off more), but Feasibility + Risk Mitigation Coverage decline (the work is harder, unknowns grow). Structurally appropriate but means **Phase C is the riskiest delivery and needs the most reinforcement before sign-off**.

---

## 8. Plan-Wide Scores

| Dimension | Score | Justification |
|---|---:|---|
| **Overall execution readiness** | **73** | Strong scaffolding (acceptance criteria, cancel gates, rollback) but specific gaps (Week 1 capacity, KPI instrumentation, cross-cutting concerns, Phase C feasibility). Not ready as-written; ready after the 3 pre-execution improvements in §1. |
| **Overall benefit clarity** | **86** | Best dimension. Every LD ties to a benefit; comparison rigorous; FM coverage 17/17. Could improve with quantified MTTR per family and explicit security/observability benefits. |
| **Overall maintenance net win** | **78** | Net +470 hr/yr post-C (§4.3). "Big rewrite trap" risk on Phase C holds this back from higher. |
| **Overall improvement priority (higher = more revision needed)** | **38** | Moderate. Plan execution-ready after targeted edits — not a structural rewrite. Of 10 improvements in §9, 3 are pre-execution blockers (IMP-1/2/3), 7 are in-flight refinements. |

---

## 9. Top 10 Improvements (Prioritized)

### IMP-1 — Resolve Week 1 capacity gap (LD-43 + LD-36 vs LD-1)

- **Problem.** Week 1 demands ~9.5 dev-days (3 P0s + LD-36 sweep) against ~3 effective dev-days at shared FTE.
- **Recommendation.** Time-lock LD-43's 3 P0s to Week 1. Move LD-36 retroactive sweep to Week 2-3 (Phase A.1 window, alongside A1.T4/T5/T6). Footnote: "Week 1 capacity = 3 dev-days; LD-43 = 2.5 dev-days; LD-36 sweep parallelizable across Weeks 2-3."
- **Expected score impact.** Phase A Feasibility 6 → 8 (+0.2 composite); plan-wide execution readiness 73 → 76.
- **Effort.** 1 hour to audit; 30 min to edit plan.

### IMP-2 — Add §9.6 cross-cutting concerns section

- **Problem.** 4 cross-cutting concerns absent. New CLI = new auth surface; new sidecar = new network surface; new manager = new attack surface; new components need metrics and on-call runbooks.
- **Recommendation.** Author §9.6 covering: (a) CLI auth (Argon2 + per-action role); (b) sidecar TLS mutual cert; (c) Prometheus metrics per new component; (d) on-call runbook v2; (e) host capacity baseline. Budget ~5 dev-days across A.4 + B.1 + C.1.
- **Expected score impact.** Phase A Risk Mit 8 → 9 (+0.1); Phase B 7 → 8 (+0.1); Phase C 6 → 7 (+0.1). Plan-wide execution readiness 73 → 78.
- **Effort.** 2 dev-days to write the section + ~5 dev-days during A.4 / B.1 / C.1.

### IMP-3 — Budget the 4 KPI instrumentation scripts as A1.T8

- **Problem.** `scripts/kpi/kpi_a/b/c/d_*` named in LD-38 + §7.1 but unbudgeted. LD-40 A-4 acceptance unverifiable without them.
- **Recommendation.** Add A1.T8 — "KPI instrumentation" — at ~3.5 dev-days. Sequence alongside A1.T6 + A1.T7. Include `tests/fm_patterns.yaml` with per-family log-grep patterns.
- **Expected score impact.** Phase A KPI Alignment 7 → 9 (+0.2); plan-wide execution readiness 73 → 75.
- **Effort.** 3.5 dev-days during A.1.

### IMP-4 — Add RX-6 risk for in-container supervisor masking

- **Problem.** Today's strategy containers restart `Strategy.on_start` internally; `docker inspect RestartCount=0` lies (per `00_journey_today.md §1 NB`). Visibility gap on current fleet.
- **Recommendation.** Add RX-6 to §9.4. Mitigation: runner image wraps `Strategy.on_start` to either (a) exit container after N failures in 60s, or (b) increment Prometheus counter `strategy_internal_restarts_total{strategy=...}` so monitoring sees it. Schedule in A.4.
- **Expected score impact.** Phase A Risk Mit Coverage 8 → 9 (+0.1); RA-5 becomes lower-risk because supervised restarts visible.
- **Effort.** ~1 dev-day to add supervisor wrapper + counter.

### IMP-5 — Reconcile B-5 acceptance with KPI-A post-B target

- **Problem.** B-5 says "median follow-up commits ≤ 5"; KPI-A target post-B is ≤3. Two numbers for the same thing.
- **Recommendation.** Pick one. Recommend: align both at ≤3 (KPI target) since B's tooling investment justifies it. Update §5.5 B-5 and §7.1 KPI-A trajectory consistently.
- **Expected score impact.** Phase B KPI Alignment 6 → 8 (+0.2); plan-wide execution readiness 73 → 74.
- **Effort.** 15 minutes.

### IMP-6 — Reword C-1 acceptance: "healthy container in <1 hour"

- **Problem.** "First paper trade in <1 hour" is data-dependent. Strategy on 1h bars cannot trade in 60 minutes of clock time even with perfect tooling.
- **Recommendation.** Reword C-1: "`ntv3 init S99 && ntv3 dev S99 && ntv3 deploy S99 --env demo` returns a healthy container (dashboard shows strategy=online) in <1 hour from cold start." Mechanically verifiable.
- **Expected score impact.** Phase C KPI Alignment 9 → 10 (+0.1); plan-wide benefit clarity 86 → 87.
- **Effort.** 10 minutes.

### IMP-7 — Add Phase B.1 + Phase C.1 mini-acceptance gates

- **Problem.** B.1 → B.2 and C.1 → C.2 are highest-risk transitions but currently just calendar boundaries.
- **Recommendation.** B.1 gate: "CLI MVP works for `ntv3 strategy new --template demo`; Settings singleton load-bearing; parity harness scaffolded on demo strategy." C.1 gate: "v2 SDK skeleton stable; S99 canary trading on demo; `ntv3 init/dev/validate/deploy` working." Each signed off before next sub-phase begins.
- **Expected score impact.** Phase B Sign-off + Gov 8 → 9 (+0.1); Phase C Sign-off + Gov 8 → 9 (+0.1).
- **Effort.** 30 minutes.

### IMP-8 — Add A.10/A.11/A.12/A.13 sample artifacts

- **Problem.** Plan has 9 samples but lacks migration diff, failing parity test output, 1-day soak digest, system health output.
- **Recommendation.** Add 4 samples in Appendix A. ~30 lines each.
- **Expected score impact.** Phase B + Phase C Sample-Artifact Quality each 8 → 9 (+0.1).
- **Effort.** 2 hours.

### IMP-9 — Make S4 RalliV1 + Phase 3.1.17 dependency explicit

- **Problem.** S4 is order #10 in LD-21; RB-4 acknowledges BNB-burn `NotImplementedError` depends on Phase 3.1.17 signing-unification. Plan defers without scheduling.
- **Recommendation.** Decide: either "Phase 3.1.17 OUT OF SCOPE; if not shipped by Week 14 of B, S4 stays on v1 with user sign-off" OR schedule 3.1.17 as a hard B.3 predecessor (~5-7 dev-days).
- **Expected score impact.** Phase B Completeness 8 → 9 (+0.1).
- **Effort.** 30 minutes to decide.

### IMP-10 — Define "1-day soak passes" for LD-3 with concrete metrics

- **Problem.** LD-3 "1-day soak" lacks measurement criteria. LD-22 covers backtest parity ≤1bp; live soak gate undefined.
- **Recommendation.** Soak passes if: (a) live PnL within 0.5bp of v1 reference over 24h, (b) no ERROR/CRITICAL log lines from v2 path, (c) all 4 KPIs hold post-phase target. Document in `STRATEGY_AUTHORING_GUIDE.md v2`.
- **Expected score impact.** Phase B Risk Mit Coverage 7 → 8 (+0.1).
- **Effort.** 1 hour to define + write into plan.

---

## 10. Honest Final Verdict

Would I sign off on this plan as written?

**Conditionally yes**, with the 3 pre-execution improvements from §1 (IMP-1, IMP-2, IMP-3) completed first. The plan is the most rigorous artifact I've audited in this workflow: every locked decision traces to a verified source; every phase has a verifiable cancel gate and a verifiable acceptance set; every PR template forces citation and rollback discipline; the comparison matrix is internally consistent; the failure-mode coverage is 17/17. The biggest strength is **evidence density** — the plan never makes a claim without a `file:line` or `LD-##` anchor, which means execution will not drift into hand-waved decisions.

The biggest blind spot is **feasibility under shared FTE**. The plan honestly budgets the 30-50% calendar stretch (LD-1), but its week-by-week distribution is more optimistic than the budget. Week 1's 9.5 dev-days of work vs ~3 effective dev-days; Phase B.2's per-strategy 1-week estimate; Phase C.2's 80-dev-day greenfield rebuild for one engineer — these accumulate. The cancel gates protect against catastrophe (LD-29) but not against slippage; the 10-12 month nominal becomes 14-16 months in realistic execution. This is acceptable, but should be acknowledged.

The 3 most-important pre-execution improvements are mechanical and cheap: resolve the Week 1 capacity gap (IMP-1, 30 min), author the cross-cutting concerns section (IMP-2, 2 dev-days), and budget the KPI instrumentation (IMP-3, 3.5 dev-days as A1.T8). Together they take ~6 dev-days and lift the plan-wide execution readiness from 73 to ~80.

The other 7 improvements (IMP-4 to IMP-10) are in-flight refinements that can be applied during the plan's first 4 weeks without re-planning. The plan is execution-ready *now* with the 3 pre-execution items closed; the other 7 close opportunistically.

**Sign-off recommendation:** Approve with conditions IMP-1, IMP-2, IMP-3 to be closed before Week 1 kickoff. Composite score, plan-wide: **73 → projected 80 after pre-execution improvements.**
