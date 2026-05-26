# Lifecycle Complexity Package — 2026-05-20

## The user's question

> **"Why is creating and deploying a strategy so painful? Why does adding a new strategy always require many fix-up commits before it stabilises? Show me where the complexity lives and what the options are to fix it — don't pick a winner, just show me the options."**

This package answers that question across 7 documents.

---

## Headline findings (5 bullets)

1. **Roughly 1 in 3 commits across the trading stack is a remediation, not a feature.** Of the 204 commits to `Nautilus_Strategies` in the last 30 days, 62 (30.4%) are `fix(...)`; of the 268 commits to `NT-V3`, 84 (31.3%) are `fix(...)`. (`02_failure_modes_history.md` opening line.)
2. **Median follow-up commits per strategy add is 13.** Across the three most recent strategy adds — S2/S3/S7/S8 batch (`298b8cf`), S4 RalliV1 (`3d43ecc`), S5 ElliotV5HO_30m (`b11e0cf`) — the median count of post-add fix-up commits before reaching a fix-free 7-day window is 13. **None of the three has yet achieved that 7-day window.** (`00_journey_today.md §6`.)
3. **22 ACCIDENTAL items, 7 ACCIDENTAL-BUT-SUNK items, 8 ESSENTIAL items.** Of 40 distinct complexity sources catalogued across NUI, DB, strategy wiring, and system architecture layers, 22 are unambiguously accidental and reversible. (`01_complexity_inventory.md §5.A`.)
4. **17 distinct failure families, 10 firing live as of 2026-05-21.** FM-01 (silent YAML drift), FM-03 (strategy_id 5-place agreement), FM-05 (hardcoded log-dir 4-tuple — 6 of 10 strategy log dirs `root:root` right now), FM-06 (Binance -1003 storms — 4,287 ERROR lines in 24h), FM-09 (telegram-relay unmounted configs — 9/10 strategies sparse), FM-10 (NUI command-socket fragmentation), FM-13 (manager monolith), FM-16 (76 silent ImportError sites), FM-17 (audit-driven false-positive churn), FM-18 (DBV3 cold-start churn). (`02_failure_modes_history.md` Summary Table A.)
5. **The 8-file mandatory touch-set is really 15 sources that must agree.** README claims "3 files to add"; reality is 9 mandatory + 6 conditional = 15 sources spread across both repos that must stay in sync — with 0 CI tests asserting the invariant. (`AUDIT_NT-V3_2026_05_20_VERIFIED.md §3.1` + `01_complexity_inventory.md L3-07`.)

---

## Document map (which doc answers which question)

| # | Document | The question it answers |
|---|---|---|
| 00 | [`00_journey_today.md`](00_journey_today.md) | What does it actually look like to add a strategy today, end-to-end, with evidence from the last three real adds? |
| 01 | [`01_complexity_inventory.md`](01_complexity_inventory.md) | Where does the complexity come from? What is essential, what is accidental, what is sunk cost? |
| 02 | [`02_failure_modes_history.md`](02_failure_modes_history.md) | Why do the same kinds of things fail repeatedly? How often, with what blast radius, preventable how? |
| 03 | [`03_redesign_option_A_incremental.md`](03_redesign_option_A_incremental.md) | What does the conservative fix look like — fix the 22 accidentals without reshaping the architecture? |
| 04 | [`04_redesign_option_B_aggressive.md`](04_redesign_option_B_aggressive.md) | What does an aggressive fix look like — reshape the seams so the drift sources cease to exist, but keep the runtime? |
| 05 | [`05_redesign_option_C_greenfield.md`](05_redesign_option_C_greenfield.md) | What does a greenfield v2 look like — single declarative file per strategy, legacy adapter for the existing fleet, 3-4 month investment? |
| 06 | [`06_comparison_matrix.md`](06_comparison_matrix.md) | Side-by-side. Same metric, same row, three columns. Headline scorecard, by-FM coverage, risk-register comparison, chain analysis, decision framework. |
| 07 | [`07_roadmap_per_option.md`](07_roadmap_per_option.md) | If you pick A, B, or C — what does the 90-day operational roadmap look like, week-by-week, with checkpoints and cancel/pivot rules? |

---

## Three options, one paragraph each

### Option A — Incremental within current architecture

**~37 dev-days / 7.5 calendar weeks / ~18,200 LoC deletion / LOW risk.** Fix the 22 accidentals without reshaping the architecture. The 8-file BYOS plug-in mandate stays; the 5-mixin stack stays; the container-per-strategy topology stays. What changes is silent-to-loud: `forbid_unknown_fields=True` on every Config (kills FM-01); single canonical `resolve_dsn()` raises on empty (kills FM-02); orphan tree deleted (11,330 LoC, FM-07); setup-host-dirs autodiscovery (kills FM-05 firing now); telegram-relay metadata path simplified (kills FM-09 firing now); strategy_id collapsed 5 sources → 2 with a CI test; Alembic ledger + boot-time freshness gate (kills FM-12); manager.py 5,327 LoC → 6 APIRouter modules + ~800 LoC residual; mixin signature snapshot test (kills FM-11). Every PR independently shippable and reversible. Median follow-up commits **13 → 2-3**; stabilisation tail **30+ days → ~3 days**. Risk concentrated in one item: the single-writer-per-table migration (Phase A.3, 5 dev-days, 24h soak required). (`03_redesign_option_A_incremental.md`.)

### Option B — Aggressive but compatible

**~60 dev-days / 3 months / ~25,000 LoC deletion / MEDIUM risk.** Reshape the seams so drift sources cease to exist. Same NT-core, same PG, same Redis, same bridge. But: `Settings` singleton DI-injected (no other DSN resolver exists, lint-enforced); one slug from `strategies.d/<alias>.yml` filename derives 4 others (no `strategy_id` agreement to verify because there's only one source); dataclass-as-truth with auto-generated YAML; 5-mixin MRO retires for 2-layer `StrategyBase` with composed sub-services (kills FM-08 + FM-11 by construction); shared instrument-provider sidecar built-in (kills FM-06); `manager.py` 5,327 LoC → `app.py` ~150 LoC + 6 sub-app packages; `ntv3` CLI replaces ~10 ad-hoc shell scripts; bridge becomes sole writer of `live_trades`. 5 strategies stay on old shape while 5 migrate per Phase B.2; 48-hour side-by-side soak per strategy + backtest equivalence gate. Median follow-up commits **13 → 1-2**; files-to-add **8 → 4**; sources-must-agree **15 → 3**. Operators learn `ntv3 <verb> <noun>`; YAML overlay becomes generated. (`04_redesign_option_B_aggressive.md`.)

### Option C — Greenfield within compatibility envelope

**~80 dev-days / 3-4 months (12-16 weeks) / ~45,000 LoC net deletion / HIGH risk.** Treat v3.0 as a working v1 prototype; write v2 from scratch with the lessons learned. Same NT-core engine underneath; new SDK on top. A strategy is **2 files**: `strategy.toml` (50 lines, declarative, Pydantic v2 `extra="forbid"`) + `signal.py` (~200 LoC). The S2 sample drops from 739 LoC to 195 LoC. `ntv3 init S99 → ntv3 dev S99 → ntv3 deploy S99` is the entire lifecycle, with `<1 hour` to first paper trade. 22 ACCIDENTAL items eliminated by construction (not by patch). `LegacyStrategyAdapter` (≤1,000 LoC, sunset at Month 4 Week 16) keeps all 10 v1 strategies trading during migration; per-strategy backtest equivalence gate ≤1% PnL delta over 90 days. Two managers (8095 + 8097), two bridges, two PG schema namespaces co-exist during Months 2-4. Audit P0/P1 TODO list partially becomes moot — ~12 of 28 items absorbed by v2 rather than fixed in v1. R1 "big rewrite trap" is the highest-listed risk. **Month 4 retirement of v1 lands ~4 weeks past the 90-day window.** (`05_redesign_option_C_greenfield.md`.)

---

## Reading order recommendation

For a user deciding among A / B / C / A→B / A→C:

1. **README** (this document, 5 minutes) — pin the question, the headline findings, the option summaries.
2. **`00_journey_today.md`** (15 minutes) — read the three concrete adds (S2/S3/S7/S8 batch, S4, S5) so the abstract numbers have weight. The "13 follow-up commits in 4 days" claim becomes visceral once you've read the commit timeline.
3. **`01_complexity_inventory.md` §5.A + §5.B** (10 minutes) — the by-layer ACCIDENTAL/ESSENTIAL/SUNK tally + the Top 10 highest-leverage removable complexity table. Skim §6 recap.
4. **`02_failure_modes_history.md` Summary Tables A + B** (10 minutes) — the 17-family register with frequency × severity; the per-strategy failure-history matrix.
5. **`06_comparison_matrix.md`** (20 minutes) — the side-by-side. Headline scorecard + by-FM coverage matrix + decision framework §6. **This is the decision document.**
6. *(Then, for depth in the option(s) of interest)*
7. **`03_redesign_option_A_incremental.md`** if Option A or A→B or A→C interests you (45 minutes for a thorough read).
8. **`04_redesign_option_B_aggressive.md`** if Option B or A→B interests you (60 minutes).
9. **`05_redesign_option_C_greenfield.md`** if Option C or A→C interests you (60 minutes).
10. **`07_roadmap_per_option.md`** (20 minutes per option chosen) — the week-by-week execution plan with cancel/pivot rules.

**Time budget for full read:** ~4 hours. **Time budget to decide:** ~1.5 hours (README + 00 + 01 §5 + 02 Summary + 06 §6).

---

## Cross-references

- **The audit this package descends from:** [`/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md`](../AUDIT_NT-V3_2026_05_20_VERIFIED.md) — 54 AUD-### findings, Phase 3 verified. Every redesign doc cross-references AUD-IDs to specific findings.
- **The audit's TODO list:** [`/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md`](../AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md) — P0/P1/P2 prioritisation + acceptance criteria for each finding. Option A maps to landing most P0/P1 items against v1; Option B reshapes around them; Option C absorbs ~12 of 28 items via the rewrite.
- **NT-V3 ARCHITECTURE.md** (the doc-vs-code mismatches called out in `01_complexity_inventory.md L1-08` and `02_failure_modes_history.md FM-10 / D-6`): [`/home/neelesh/NT-V3/docs/sys_docs/ARCHITECTURE.md`](../sys_docs/ARCHITECTURE.md).
- **WS-3 Option E Plan (canonical rationale for keeping the bridge):** [`/home/neelesh/NT-V3/docs/_archive/WS3_OPTION_E_PLAN.md`](../_archive/WS3_OPTION_E_PLAN.md) §0.2 — six reasons the bridge stays permanent (Phase 7 cancelled 2026-05-03).
- **Operating standards + feedback memory** (the discipline that produced this analysis): `~/.claude/projects/-home-neelesh/memory/feedback_*.md` — 19 files including `feedback_pg_dsn_resolution.md`, `feedback_sl_on_btc_bar_signature.md`, `feedback_cfg_dry_run_pitfall.md`, `feedback_pg_drain_check_before_ddl.md`, `feedback_verify_audit_findings_at_source.md`, `feedback_multi_round_audits.md`.
- **The strategy fleet audit + demo template (2026-05-18):** `/home/neelesh/Nautilus_Strategies/strategies/STRATEGY_AUDIT_2026_05_18.md` — 7 strategies adversarially audited, 15 issues found (3 critical), `strategies/demo_strategy/` established as canonical template (referenced in Option A §5 as the new starting point for `cp`-based scaffolding).

---

## A note on what this package is NOT

- **Not a recommendation.** The user said *"just show me the options."* The comparison matrix (`06_comparison_matrix.md §6`) deliberately frames conditions for each choice; it does not endorse one.
- **Not a commitment.** Every dev-day estimate is for one engineer at sustainable pace, derived from the redesign docs' phase totals. Real budgets always slip; the cancel/pivot rules in `07_roadmap_per_option.md §4` exist so slippage is *managed*, not *discovered*.
- **Not exhaustive on options.** Options A, B, C span the realistic envelope (incremental → reshaped → greenfield). A fourth option ("retire NT-V3 entirely and adopt a different platform") is not analysed here because the audit explicitly preserves NT-core as `L4-03 ESSENTIAL` per `01_complexity_inventory.md`.
- **Not a strategy-logic critique.** The package addresses the *platform* (NUI, DB, wiring, system architecture). Per-strategy signal logic, indicator selection, gate calibration, and backtest methodology are out of scope. The user's feedback memory (`feedback_backtest_before_indicator_swap.md`) governs how strategy-logic changes are validated; this package preserves that discipline.

---

*Written read-only on inputs `00_journey_today.md`, `01_complexity_inventory.md`, `02_failure_modes_history.md`, `03_redesign_option_A_incremental.md`, `04_redesign_option_B_aggressive.md`, `05_redesign_option_C_greenfield.md`, `AUDIT_NT-V3_2026_05_20_VERIFIED.md`. Three new files added: `06_comparison_matrix.md`, `07_roadmap_per_option.md`, `README.md`.*
