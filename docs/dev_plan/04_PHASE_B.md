# Phase B — Reshape the Seams (B.1 gates · B.2/B.3 migrations)

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** B.1 NOT ACCEPTED (CLI/parity/settings/docs gates red); B.2/B.3 BLOCKED until M1–M4 gates green-with-artifacts.
- **Milestone:** B.1 completion = M4 (prove B.1); B-006 S6 first migration = M5; B-007 remaining = M6.
- **Depends on:** RC-001..006 (`02_…`), Phase F safety/DB (`09_…`), Phase E baselines (`08_…`), M0 blackout.
- **Blocks:** Phase B+ (`05_…`), Phase D (`07_…`).
- **Locked decisions in force:**
  - LD-RD-2 (PER-STRATEGY preserve-vs-fix) — **overrides the blanket "preserve signal behavior / parity required" default in §5.2–5.3 below.** Parity is still computed; the *target* (preserve vs corrected-to-spec) is an explicit operator decision per strategy. S2/S3 (MAJOR-DRIFT, empty `core/`) are known fix-to-spec forks → re-backtest, not port-and-fix.
  - Rule 4 (delete-in-the-same-PR) — **B-006 "v2 side-by-side" is bounded:** the cutover PR that promotes v2 MUST delete the v1 mixin path in the same migration window; `--legacy-on` is emergency rollback only, not a permanent parallel path.
  - LD-9…LD-12, LD-21…LD-24 (carried below).
- **Golden baseline (rule 6):** before any migration, record current behavior (parity over historical data → entries/exits/PnL) as a frozen artifact; migration reproduces the golden (or the operator-approved corrected target).
- **Track 2 per-strategy correctness foldins (Expanded Scope §E1):** each migration's pre-work must address the strategy's known bugs from the 2026-06-08 audits (memory `project_audit_*_2026_06_08.md`): dead/defeated kill-switches (3 mechanisms), crash-restart exit-orphan/peak-reset stop-out, no-reject-cooldown (S3 feeds `-1003`), stale 1000x maps, USDC-parse drops, signal MAJOR-DRIFT (S2/S3). These extend F-002/RC-004/E-005 per strategy.
- **Definition of Done (phase):** §5.5 acceptance criteria below, with runtime-evidence artifacts; per migrated strategy: validate green + golden-parity (or approved corrected target) + 1-day soak at Re-Arm + v1 path deleted.
- **Kill criterion:** if a strategy's current behavior cannot be captured as a trustworthy golden baseline (drift unresolved), STOP — do not migrate; resolve the LD-RD-2 fork first.
- **Per-item loop:** 8-step + 2×2 review + human checkpoint, per strategy (the §4 migration ceremony in CLAUDE.md).

## Items (status in 00_INDEX dashboard)
RC-003 (CLI snapshot, M1 gate) · B-001 gate status · B-002 Settings · B-003/E-004 no-op/gate-truth · B-004 parity artifact · B-005 docs · B-006 S6 first migration · B-007 remaining.

---

## Carried verbatim from canonical master — Phase B LD ledger (§3.3); PART 3 Phase-B status table + per-item detail (RC-003, B-001…B-007); Phase B spec (§5, B.1/B.2/B.3 + acceptance + env notes)

### 3.3 Phase B — Reshape the seams (LD-9 … LD-12, LD-21 … LD-24)

- **LD-9 (Config schema library):** Pydantic v2 (best validation errors, JSON Schema export for auto-generation).
- **LD-10 (YAML retention model):** Auto-generated baseline + operator-editable overlay. `ntv3 strategy regen-yaml` generates from dataclass; CI lint flags edits not in schema.
- **LD-11 (Mixin retirement):** Full collapse to composition in Phase B (Strategy inherits `StrategyBase` only; SLGate/DailyPnLKill/OrderLifecycle/PositionMetadata become composed services). ~8 dev-days.
- **LD-12 (CLI scope in B):** Create + validate + deploy only (`ntv3 strategy new/validate/deploy`). Lifecycle ops stay in dashboard during Phase B; lifecycle CLI verbs land in Phase B+ via LD-B+1. ~5 dev-days CLI + tests.
- **LD-21 (Strategy migration order):** Lowest-failure first → highest last. Sequence: S6 (AT-V11) → S1V1 → S2 → S7 → S8 → S3 → S5 → S11 → S1V1C → S4 (RalliV1, currently crash-looping). **Phase D applies a one-row deviation (S6 demoted from row 1 to row 3) — see §7.2 table + deviation note. Phase B and rows 4–10 of Phase D follow LD-21 verbatim.**
- **LD-22 (Parity test strictness):** Per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp on last 30d.
- **LD-23 (`deploy.toml` shape):** TOML, minimal (alias + env + resource limits + monitor labels). ~10 lines per strategy.
- **LD-24 (Settings injection pattern):** Module-level `Settings.load()` at process boot; read-only after. `from ntv3.runtime import Settings; Settings.pg_dsn`.

**Rationale.** LD-9–LD-12 are the four "structural" investments in Phase B. LD-21's order — lowest-failure first → highest last — exposes B's machinery to the easiest target first (S6 / AT-V11, which `02_failure_modes_history.md` Table B identifies as the lowest-incident strategy at 8) and saves S4 (RalliV1, currently crash-looping per `00_journey_today.md §1.2`) for last when the SDK is most stable. LD-22 makes "drift" mathematically detectable. LD-23 keeps the runtime overlay small. LD-24 makes `Settings` immutable post-boot, killing FM-02 by construction.



<!-- ───────── carried section ───────── -->

### Phase B

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| B-001 | Reclassify B.1 as incomplete | Plan updated, still needs post-fix status tracking | Keep as active gate until CLI/parity/settings/docs pass. |
| B-002 | Settings load-bearing for new paths only | Settings exists; runtime not fully load-bearing | Implement incrementally; no broad config rewrite. |
| B-003 | No-op/unwired config validation | Not implemented | Report-only first; do not mutate strategy configs. |
| B-004 | Demo parity artifact | Evidence incomplete | Produce artifact before B.2. |
| B-005 | Docs correction | Partially stale | Update after B.1 gates are true. |
| B-006 | S6 composed-service migration | Blocked | First strategy only after P0/P1 gates. |
| B-007 | Remaining migrations | Blocked | Re-sequence based on health/E/F evidence after S6. |



<!-- ───────── carried section ───────── -->

### RC-003 / TV-001 - CLI Signature Snapshot Drift

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-003 / TV-001 |
| Audit Finding Source | Roadmap audit, direct CLI failure |
| Current Code Location | `ntv3/strategy/validate.py:13`, `:147-148`; `tests/test_ntv3_cli_validate.py:35`; `strategies/shared/sl_gate_mixin.py:536` |
| Current Runtime Path | `ntv3 strategy validate <alias>` checks shared mixin signature snapshot before B migration. |
| Current Behavior | New `_sl_reg_warn_warmup` method exists in NS shared mixin but NT-V3 snapshot is stale. |
| Expected Behavior | Validator intentionally accepts or rejects the shared mixin API. |
| Complexity Problem | Snapshot drift blocks CLI and exposes cross-repo coupling. |
| Correctness Problem | B.1 acceptance cannot be proven. |
| Robustness Problem | Migrations can bypass or fail a stale gate. |
| Evidence | Revalidated via `rg`; prior command failed direct S2 validation. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. This gate validates NT-V3 custom mixins, which Phase B intends to remove. |
| Relevant Nautilus component | Native `Strategy` inheritance eventually replaces mixin complexity. |
| Is current NT-V3 code duplicating Nautilus behavior? | The mixin chain augments strategy lifecycle and order handling beyond Nautilus, but some behavior may duplicate native hooks. |
| Can wrapper be removed? | Not in this item; Phase B migration removes it later. |
| Can code path be made more direct? | Yes: keep validator explicit and snapshot intentional; do not add auto-updating black-box behavior. |
| Is custom functionality required? | Temporarily yes until B migrations remove mixins. |
| Final decision | Fix the explicit gate, do not bypass it. |

#### Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Blind snapshot update approves unwanted API growth | New method in mixin | Medium | Medium | Review `_sl_reg_warn_warmup` body and call sites before accepting. |
| Removing method breaks warmup logging | Call sites at `sl_gate_mixin.py:497`, `:502`, `:507` | Medium | Low | If removal chosen, replace call sites intentionally. |
| Validator becomes less strict | `validate.py:147-148` | Low | High | Keep failure-on-drift semantics. |

#### Implementation Instruction - RC-003

Inspect `_sl_reg_warn_warmup` in `/home/neelesh/Nautilus_Strategies/strategies/shared/sl_gate_mixin.py:497-536`. Decide if it is intended. If intended, update NT-V3 snapshot fixtures/tests so `check_mixin_signatures` passes. If not intended, remove/replace the method in the strategy repo in a dedicated change. Do not relax validation. Run CLI tests and direct validation for every live alias.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| CLI tests | `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py` | B.1 CLI gate | Pass | CLI still blocked |
| Direct validation | `PYTHONDONTWRITEBYTECODE=1 python3 -B -m ntv3 strategy validate s2-zvwap-strategy` plus all aliases | Runtime-like validate | All pass | Alias-specific validation gap |



<!-- ───────── carried section ───────── -->

### B-001 - B.1 Gate Status

Pre-fix audit: Section 20 now says B.1 is not accepted at `COMPLEXITY_REDESIGN...:1822-1824`; this must remain until RC-003/B-004/B-005 are green.

Implementation instruction: no code change. Update the TODO status only after tests and artifacts exist. This prevents accidental B.2 start.

### B-002 - Settings Load-Bearing for New Paths

Pre-fix audit: `nui/sdk/settings.py:96-118`, `:307-318` exists; runtime config injection still lives in `strategies/run.py:858-909`. Nautilus uses `StrategyConfig` for strategy parameters; global deployment settings remain NT-V3 custom.

Implementation instruction: choose one new Phase B code path, preferably CLI/deploy config, and make it read the Settings singleton. Do not rewrite live strategy YAML parsing. Add tests proving one value has one source in that path.

### B-003 / E-004 - No-Op Config and Gate Truth

Pre-fix audit: no-op/unwired evidence includes S1 config comments/fields, S3 `strategy_config.yaml:79`, `:86`, S11 configs, S6 no-op daily kill doc, and strategy dataclass comments. Revalidate exact current YAML paths before implementing because path names differ between NT-V3 and Nautilus_Strategies.

Nautilus cross-check: Strategy configs use Nautilus `StrategyConfig`, but gate semantics are custom. Keep validation explicit.

Implementation instruction: add validator reporting that maps config key -> dataclass field -> code read -> gate active/no-op. First version should fail only on unknown misleading active fields; use warnings for documented no-ops until operator accepts stricter gating.

### B-004 / TV-003 - Parity Harness Artifact

Pre-fix audit: Phase B README requires parity at `PHASE_B_README.md:62`, `:134`; evidence of an end-to-end current artifact is incomplete.

Nautilus cross-check: Nautilus backtesting/catalog tools may be usable for parity; use core catalog/backtest support directly where possible rather than inventing a second simulator.

Implementation instruction: run one demo old/new strategy parity flow and save artifact under an audit/digest path. The artifact must include data range, strategy alias, gate decisions, entries/exits, PnL delta, and command used.

### B-005 / DOC-002 - Documentation Correction

Pre-fix audit: `docs/sys_docs/ARCHITECTURE.md:113-117` is stale about manager monolith size; Section 20 is corrected but architecture docs still need alignment.

Implementation instruction: update docs after B.1 gates are true. Cite exact code line evidence. Do not document aspirational services as implemented.

### B-006 - S6 First Composed-Service Migration

Pre-fix audit: S6 still imports shared mixins and contains large signal classes (`AdaptiveTrendV11_NT.py:229-234`, `:441-1642`, `:1799-1803` in prior audit). No `nautilus_sdk/services` composed-service tree was found; current source has `nui/sdk/*` helpers but not Phase B composed services.

Nautilus cross-check: Use native `Strategy`, `StrategyConfig`, `subscribe_bars`, `cache`, `order_factory`, and event callbacks directly. Services may wrap only NT-V3 concerns such as NUI reporting, risk persistence, and config validation.

Implementation instruction: create S6 v2 behind a separate alias/container. Extract one responsibility at a time from mixins into explicit composed collaborators only where they remove MRO ambiguity. Preserve signal behavior. Run validate, 30-day parity, and one-day soak before cutover.

### B-007 - Remaining Strategy Migration Sequence

Implementation instruction: after B-006, produce a migration order memo. Current default blockers: S4 waits on RC-004/ST-001; S5/S8 wait on E-005/ST-002; S11 waits on F-002/ST-003; S1 waits on E-001; S2/S3/S7/S8 wait on health and CLI validation. Each migration repeats B-006 gates.



<!-- ───────── carried section ───────── -->

## 5. Phase B — Reshape the seams (~12 dev weeks; ~15–17 calendar weeks @ shared FTE per LD-1)

**Phase B invariant.** All 10 strategies keep running unchanged throughout B.1; one-by-one migration with backtest equivalence + 1-day soak per LD-3 (escalated to LD-22's strict per-bar matching for parity proof). Per LD-29, B is cancellable at week 6.

**Phase B entry tag:** `v0.A` (Phase A complete, signed off).
**Phase B exit tag:** `v0.B`.

### 5.1 Phase B.1 (weeks 1-4 of B) — CLI scaffolding + new config schema (LD-9, LD-12, LD-23, LD-24)

Total ~16 dev-days, ~4 calendar weeks at 100% FTE; ~5–6 calendar weeks at shared FTE.

#### 5.1.1 B1.T1 — Pydantic v2 Settings singleton (LD-9, LD-24; 3 dev-days)

- **Files touched:** `nui/sdk/settings.py` (new — Pydantic v2 `BaseSettings` model with `binance.*`, `pg.*`, `redis.*`, `paths.*` namespaces); module-level `Settings.load()` invoked at boot; read-only attribute access thereafter (per LD-24's explicit "from ntv3.runtime import Settings; Settings.pg_dsn"). `nui/sdk/dsn.py::resolve_dsn` (from A.2) thin-wraps `Settings.pg_dsn(kind)`.
- **Citation:** `04_redesign_option_B_aggressive.md §4.2 B-DB-1`; `06_comparison_matrix.md §2 FM-02`.
- **Acceptance assertion:** All previously-canonical resolver call sites import from `Settings`. `Settings._frozen is True` post-`load`; mutation attempts raise `AttributeError`. CI lint rule `NT003` flags any `os.environ.get("POSTGRES_DSN")` outside `nui/sdk/settings.py` + tests.

#### 5.1.2 B1.T2 — `ntv3` CLI MVP (LD-12; 5 dev-days)

- **Files touched:** `ntv3/__init__.py` (new — Typer-based CLI); `ntv3/strategy/new.py` (scaffolds 4 files for a new strategy: `core/config.py`, `<Strategy>_NT.py`, `strategy_config.yaml`, `STRATEGY.md`); `ntv3/strategy/validate.py` (runs the 6 LD-18-aligned checks: gate uniformity, MRO snapshot, mixin signature snapshot, strategy_id derivation, `forbid_unknown_fields`, DSN-loader uniqueness); `ntv3/strategy/deploy.py` (overlay generation, log dir creation, PG seed). Per LD-12, lifecycle ops (`restart`, `pause`, etc.) stay in dashboard during Phase B and join the CLI in Phase B+ via LD-B+1.
- **Acceptance assertion:** `ntv3 strategy new S99 --template demo` produces 4 files matching `strategies/demo_strategy/` template. `ntv3 strategy validate S99` runs the 6 checks. `ntv3 strategy deploy S99 --env demo` overlay-creates and seeds a `s99-demo` container.
- **Cross-cutting note (IMP-2):** CLI auth model — `ntv3` reads `~/.ntv3/credentials` (Argon2 + per-action role); `ntv3 strategy deploy --env live` requires `production_operator` role; `ntv3 strategy new` requires no role.

#### 5.1.3 B1.T3 — `strategy_config.yaml` auto-generation from dataclass (LD-10; 2 dev-days)

- **Files touched:** `strategies/shared/dump_defaults.py` (existing per AUD-039 fix design extended); `ntv3 strategy regen-yaml <alias>` invokes it; CI lint `tests/test_yaml_matches_dataclass.py` asserts every key in the operator-editable overlay overlays a known dataclass field.
- **Citation:** `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:118-121`; `06_comparison_matrix.md §2 FM-04`.

#### 5.1.4 B1.T4 — Parity test scaffold (LD-22, LD-34; 3 dev-days)

- **Files touched:** `tests/migration/_parity_harness.py` (new — Pytest fixture that runs both v1 and v2 strategy code against the last 30d catalog, records per-bar gate decisions + entry/exit timestamps + PnL, asserts the LD-22 strict equality rules: per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp on last 30d); `tests/migration/test_<strategy>_parity.py` template.
- **Citation:** LD-22, LD-34; `04_redesign_option_B_aggressive.md §6.2` "48-hour soak comparing per-bar decisions".

#### 5.1.5 B1.T5 — `STRATEGY_AUTHORING_GUIDE.md v2` + `OPERATOR_GUIDE.md v2` (LD-44; 1 dev-day)

- Author v2 of both docs. v2 of the authoring guide explains the dataclass-as-truth pattern, `forbid_unknown_fields=True`, the `ntv3 strategy regen-yaml` flow, the canonical 4-mixin (about to be 0-mixin) chain. v2 of the operator guide explains `ntv3 strategy new/validate/deploy` and the dashboard's continued role for lifecycle ops (lifecycle CLI verbs ship in B+ via LD-B+1).

**Phase B.1 mini-acceptance gate (per IMP-7).** Before B.2 begins:
- CLI MVP works for `ntv3 strategy new --template demo` (B1.T2 done).
- Settings singleton load-bearing; all callers migrated; lint NT003 green (B1.T1 done).
- Parity harness scaffolded on `demo_strategy` template; first parity run end-to-end green (B1.T4 done).
- Dataclass-as-truth + auto-YAML generator working on the `demo_strategy` template (B1.T3 done).

If any of the four is not done, B.2 does not begin; the engineer writes a 1-page triage memo per LD-29.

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
7. **1-day soak** comparing the v2 container against the v1 reference (per LD-3 and IMP-10 acceptance — see §5.6); cut over once equivalence proven; reconcile open positions via the bridge's existing `_project_cache_to_pg`.
8. Per-strategy `--legacy-on` flag (LD-31) is preserved through B.2 and B.3 for instant rollback; the legacy code path stays in tree, gated behind `if Settings.legacy_on(<alias>)`.

**Parallel work: full mixin collapse to composition (LD-11; 8 dev-days, runs during weeks 5-9 of B):**

- `nautilus_sdk/strategy_base.py` (new — `StrategyBase` is a 2-layer class: NT-core `Strategy` + lifespan/wiring).
- `nautilus_sdk/services/sl_gate.py`, `daily_pnl_kill.py`, `order_lifecycle.py`, `position_metadata.py` (new — each is a composed service that the migrated strategy class instantiates and dispatches via typed hooks).
- The 4 mixins (`SLGateMixin`, `DailyPnLKillMixin`, `OrderLifecycleMixin`, `PositionMetadataMixin`) stay in `strategies/shared/` as **deprecated re-exports for the remainder of the plan** (per LD-B+3 in B+; gain `warnings.warn(..., DeprecationWarning)` on import). No hard removal in this plan.

**Phase B.2 checkpoint @ end of week 10:** 5 of 10 strategies migrated to v2 (S6, S1V1, S2, S7, S8). Composition services live alongside the deprecated mixin chain. Settings singleton load-bearing for migrated cohort. Backtest parity per-strategy = green; 1-day soak per LD-3 + IMP-10 passed for each.

### 5.3 Phase B.3 (weeks 11-12 of B) — Migrate remaining 5 + keep shim alive (LD-21, LD-22, LD-31)

Total ~10 dev-days, ~2 calendar weeks at 100% FTE; ~3 calendar weeks at shared FTE.

**Migration order (LD-21, continuing the lowest-failure-first ladder):**

| Order | Strategy | Slot | Today's failure-count rank | Notes |
|---|---|---|---|---|
| 6 | S3 Machete v8b | s3-machete-v8b | 9 | Last of the SLBT cohort batch |
| 7 | S5 ElliotV5HO 30m | s5-elliot-v5ho-30m | 9 | Late-port lineage; FM-01 / FM-06 / BNB-burn `STRATEGY_MODE` patch already shipped |
| 8 | S11 NS4DCA SPOT | ns4dca-ctl | 9 | SPOT path; exercises `execution.reduce_only_on_close` correctly first time |
| 9 | S1V1C s1-vd | s1-vd-v12-bidir | 7 (but currently zombie per FM-06) | After AUD-046 sidecar in A.4 it's de-zombied |
| 10 | S4 RalliV1 | s4-ralli-v1 | 11 (highest; currently crash-looping per `00_journey_today.md §1.2`) | Last; expects the hardest cutover; may need Phase 3.1.17 signing-unification dependency (per memory `project_nt_v3_signing_unification.md`) to be in place |

**S4 RalliV1 special handling (per IMP-9):** per `00_journey_today.md §1.2`, S4 is in a hard crash loop today (BNB-burn `NotImplementedError` pending NT-core `BinanceHttpClient` wiring per Phase 3.1.17 epic). **Decision per IMP-9: Phase 3.1.17 is OUT OF SCOPE for this plan; if not shipped by Week 14 of B, S4 stays on v1 stack with explicit user sign-off as a permanent v1-stack tenant.** The migration target therefore becomes optional rather than blocking. The cancel-rule per LD-29 still applies: if S4 is still blocked at week 14 of B, escalate to user.

**Mixin shim retention (revised from original plan):** Per the user's "no complete redesign" constraint and B+'s LD-B+3, once all 10 strategies are on `StrategyBase` + composed services, the deprecated `OrderLifecycleMixin/PositionMetadataMixin/SLGateMixin/DailyPnLKillMixin` re-exports STAY in `strategies/shared/` indefinitely with `@deprecated` warnings. The original A→B→C plan retired them at B.3.4; this plan keeps them for ongoing backward compatibility (the cost is ~5 hr/yr maintenance per the audit §4.1 estimate, which is negligible).

**Phase B.3 checkpoint @ end of week 14 (LD-1 stretch on the 12 nominal dev-weeks):** 10 of 10 strategies migrated (or S4 explicitly carved out per IMP-9). Mixin shim retained for forward compatibility. `setup-host-dirs.sh` deleted (replaced by `ntv3 strategy deploy`'s atomic dir/PG/secret creation). Manager monolith legacy paths retired.

### 5.4 Phase B cancel/pivot gate (week 6 of B) — LD-29

**Verifiable assertion (cited verbatim from LD-29):**

> If at week 6 of B, NO strategy has migrated successfully with backtest equivalence + 1-day soak, STOP and reconsider.

Concretely: by end of B week 6, at least S6 (AT-V11) must have completed:
- `tests/migration/test_s6_at_v11_parity.py` green per LD-22 (per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp).
- 1-day soak per LD-3 on the demo Binance + cloned PG environment per LD-42, passing IMP-10 acceptance criteria (§5.6).
- Live cut-over on `nt-v3-at-v11-ho-v2` container (which becomes `nt-v3-at-v11-ho` after the v1 container is stopped).

If S6 has not migrated by week 6 of B, the engineer writes a 1-page triage memo. The user decides: (a) extend B.2 by 2 weeks; (b) drop the composition collapse (LD-11) from B and ship only the CLI + Settings; (c) STOP Phase B and accept Phase A as the final state. Per `07_roadmap_per_option.md §2`, ~80% of B.1 work is reusable as Phase A polish if option (c) is taken.

### 5.5 Phase B acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase B is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| B-1 | All 10 strategies (or 9 with S4 carve per IMP-9) on new SDK + backtest parity ≤1bp PnL drift | `tests/migration/test_<all-10>_parity.py` green; LD-22 strict equality |
| B-2 | `ntv3` CLI working for `new/validate/deploy` (LD-12) | `ntv3 strategy new S99 && ntv3 strategy validate S99 && ntv3 strategy deploy S99 --env demo` succeeds end-to-end |
| B-3 | Settings singleton load-bearing; lint bans bare resolvers | `grep -rn "os.environ.get(\"POSTGRES" --include="*.py"` outside `nui/sdk/settings.py` = 0; ruff `NT003` rule active |
| B-4 | 5-mixin chain retired; composition services in place; deprecated re-exports retained | `grep -rn "OrderLifecycleMixin\|SLGateMixin\|DailyPnLKillMixin\|PositionMetadataMixin" --include="*.py"` shows only deprecated re-exports + test fixtures; `nautilus_sdk.services.*` is the canonical import path |
| B-5 | **KPI-A median follow-up commits ≤ 3** (per IMP-5 reconciliation; previously ≤5) | `scripts/kpi/kpi_a_followup_commits.sh` returns ≤ 3 on next new-strategy add |
| B-6 | `STRATEGY_AUTHORING_GUIDE.md v2` + `OPERATOR_GUIDE.md v2` shipped (LD-44) | Files updated in same PRs as feature shipping |

The engineer writes "Phase B Done" summary; user signs off in writing per LD-30. On sign-off, cut tag `v0.B` per LD-41. Phase B+ begins at the next sprint boundary.

### 5.6 Phase B environment notes (LD-42, LD-31, IMP-10)

- All migration runs through Phase B.2 and B.3 execute against the **separate demo Binance account + cloned live PG** (LD-42). The clone is refreshed daily from production via the existing pgBackRest pipeline (per WS-1 Storage Tiering; memory `project_nt_v3_storage_tiering.md`). Zero live PnL risk during parity soaks.
- Per LD-31, each strategy retains a `--legacy-on` flag through B.2, B.3, and indefinitely through B+ for instant rollback. The legacy code path stays in tree as `@deprecated`-tagged re-exports.
- Per LD-41 and `06_comparison_matrix.md §3.3 R3 mitigation`, every B-phase PR is short-lived and revertable. A per-phase soft-revert branch `revert/phase_b` is opened at the start of B.3 as the safety net if mass rollback is needed.

**1-day soak acceptance (IMP-10 — defines LD-3):** A 1-day soak PASSES when ALL of:
- (a) Live PnL within 0.5bp of v1 reference over 24h (measured against the v1 strategy running on demo against cloned PG).
- (b) No `ERROR` or `CRITICAL` log lines from the v2 path in the 24h window.
- (c) All 4 KPIs hold their post-phase target during the soak window.

If any of (a)/(b)/(c) fails, the soak does NOT pass; engineer ticket-investigates and resoaks. Documented in `STRATEGY_AUTHORING_GUIDE.md v2`.

---

