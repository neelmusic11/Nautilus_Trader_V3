# Phase D — Safety-First Strategy Boot (formerly B.0)

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** DEFERRED until Phase B+ sign-off (standing rule; phase order A → B → B+ → D). Do not start before B+ is signed off unless a new signed decision changes the order.
- **Milestone:** post-M6.
- **Depends on:** Phase B+ complete; the shared `strategies/shared/b0_boot_phase.py` module rewrite (the B.0.2.S6 reference-incident fixes — realistic sidecar threshold, tuple-fallback cfg accessor, loud-fail on strategy_id=None, behavioural tests) must precede any per-strategy D.0.2.* migration.
- **Locked decisions:** LD-2 (D reclassification), the §7 spec + acceptance below.
- **Definition of Done (phase):** §7.3 acceptance below with artifacts; behavioural tests driving real on_start phase transitions (NOT AST-only — the B.0.2.S6 lesson); per-strategy migration via the §4 ceremony with production-validation evidence.
- **Kill criterion:** any per-strategy boot migration that deadlocks or no-ops Phase-1 PG load in production is reverted same-day (the B.0.2.S6 protocol).
- **Reference incident:** B.0.2.S6 (NS PR #18) 90-second production deadlock — see `CLAUDE.md` §1 + memory.

---

## Carried verbatim from canonical master — Phase D spec (§7: rationale, scope, acceptance, envelope, forensic record)

## 7. Phase D — Safety-first strategy boot (formerly B.0)

**Origin:** B.0 was inserted into the A→B→B+ plan on 2026-06-01 as a research deliverable (PR #37 design memo) addressing the cold-start unattended-position window between strategy boot and full reconciliation. Per operator decision **2026-06-04**, the entire endeavour — research memo, shared-module rewrite, and 10 per-strategy migrations — is reclassified as **Phase D** and sequenced AFTER Phase B+ completes.

**Phase D entry tag:** `v0.B+` (Phase B+ complete, signed off). **Exit tag:** `v0.D`. **Envelope:** estimated separately; see §7.4.

### 7.1 Why a separate phase (rationale for the 2026-06-04 reorganisation)

1. **B.2 composition collapse + B+ ergonomics have higher leverage.** The B.2/B.3 mixin-collapse (LD-11) eliminates the structural complexity that drove ~30% of the failure-mode catalog. B+ closes the operator-experience gaps. Both deliver against the 4 KPI targets (§1). The safety-first-boot retrofits, while real safety wins, address a narrower failure surface (unattended-position window during cold start) and per the 2026-06-03 forensic record require structural rework before they can re-ship safely (5 named post-mortem fixes).
2. **B.0.2.S6 production deadlock proved the shared module needs rewrite, not migration.** PR #18 (2026-06-02) deadlocked AT-V11 in Phase 2 within 90 seconds of restart. NS PR #20 reverted same day; NS PR #19 (B.0.2.S1V1) closed without merging. Five named structural fixes (§7.2) are required before any per-strategy retrofit can re-ship.
3. **LD-21's per-strategy-migration-first ordering was authorial, not mechanical.** Composition mechanics (B.2/B.3) are independent of safety-first-boot. LD-21's lowest-failure-first sequence (S6 → S1V1 → S2 → S7 → S8 → S3 → S5 → S11 → S1V1C → S4) governs Phase B migration order unchanged; **Phase D applies a one-row deviation (S6 demoted from row 1 to row 3) to clear the 2026-06-02 NS PR #18 deadlock-regression residue on a cleaner target first — see §7.2 table + deviation note. Rows 4–10 follow LD-21 verbatim.**
4. **The B.0.1 shared module on main is best-effort, not load-bearing.** `strategies/shared/b0_boot_phase.py` shipped via NS PR #16 (2026-06-02) and remains on main with the 5 known post-mortem defects (§7.2). No live strategy currently invokes it (B.0.2.S6 was the only attempted integration; reverted). The module is dead-but-imported until Phase D rewrites it.

### 7.2 Phase D scope (preserved from B.0 forensic record)

**D.0 — Shared module rewrite (was B.0).** Apply the 5 named fixes per the 2026-06-02 post-mortem:

1. **Sidecar freshness threshold.** Current `DEFAULT_SIDECAR_FRESH_MAX_AGE_S = 300s` is incompatible with the sidecar's 3600s refresh interval. Either raise to `>= 2 × REFRESH_INTERVAL_S` (4500s) or — preferred — derive the threshold from the sidecar's `health()` payload (`refresh_interval_s` is exposed there) so the two constants cannot drift.
2. **cfg accessor fix.** `b0_enter_phase1` and the markers read `getattr(strategy, "cfg", None)` but every fleet strategy uses `self._cfg`. Tuple-fallback `_cfg → cfg → config` works.
3. **Loud-fail on `strategy_id is None`.** Current behaviour silently no-ops the PG load. Per `feedback_long_term_fixes.md` + the post-mortem, this should raise loudly.
4. **Failing-gate diagnostics inside `b0_promote_to_phase3`.** Current code returns False silently for each of the 4 AND-gate conditions. Operators cannot diagnose a stuck Phase 2 without code-instrumentation.
5. **Behavioural test (not AST-only) that drives a strategy through phase transitions** with realistic sidecar timing (`lambda: random.uniform(0, REFRESH_INTERVAL_S)`). The current AST tests confirmed structural intent and missed the runtime deadlock.

Plus: implement runner-side `external_order_claims` population from B.0 design §3 (not implemented in the shipped module; either implement or amend the memo). NT-V3 #44 (closed via NS PR #22 on 2026-06-03) already partially addresses the claims-construction path.

**D.0.2.* — Per-strategy safety-first-boot migrations.** After D.0 ships, apply the 4-edit pattern to each strategy in LD-21 order. The same per-strategy ceremony from CLAUDE.md §4 applies (branch → 4-edit → tests → 2×2 audit → push → merge → validate). LD-21 order within Phase D:

| Order | Strategy | Slot |
|---|---|---|
| 1 | S1V1 (s1-vd) | s1-vd |
| 2 | S2 Zvwap | s2-zvwap-strategy |
| 3 | S6 AT-V11 (re-attempt) | s6-at-v11-ho |
| 4 | S7 VisionDonchand | s7-visiondonchand |
| 5 | S8 ElliotV5HO 5m | s8-elliotv5ho-5m |
| 6 | S3 Machete v8b | s3-machete-v8b |
| 7 | S5 ElliotV5HO 30m | s5-elliot-v5ho-30m |
| 8 | S11 NS4DCA SPOT | ns4dca-ctl |
| 9 | S1V1C | s1-vd-v12-bidir |
| 10 | S4 RalliV1 | s4-ralli-v1 |

**Phase D deviation from LD-21.** The original LD-21 (lowest-failure first) put S6 AT-V11 in row 1. Phase D moves S6 to row 3: the 2026-06-02 NS PR #18 → NS PR #20 deadlock incident left S6 as the only fleet strategy with deadlock-residue regression risk; running it third means the rewrite's behaviour has been confirmed on two cleaner targets first. S1V1 and S2 (next-lowest failure-count after S6) take rows 1 + 2.

### 7.3 Phase D acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase D is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| D-1 | D.0 shared module rewrite shipped — all 5 named fixes per §7.2 applied; full 2×2 audit discipline cleared | Module diff on main + audit-round PR body disclosure |
| D-2 | Behavioural test driving phase transitions with realistic sidecar timing passes | Existing `tests/test_b0_boot_phase.py` retained (file/test names preserved for git-history continuity per CLAUDE.md §1); a NEW companion file `tests/test_b0_boot_phase_behavioural.py` is added for the behavioural layer the rewrite enables |
| D-3 | All 10 strategies migrated to safety-first-boot 4-edit pattern (or explicit carve-out with operator sign-off; see Phase-D-specific carve-out note below) | Per-strategy AST wiring tests + per-strategy 1-restart soak passing |
| D-4 | Live-fleet per-restart unattended-position window measured ≤ 5 seconds on ≥ 7 of the 10 strategies (sampling at every post-migration restart in the validation window) | Container-log sampling automated via `scripts/kpi/kpi_phase_d_window.sh` (new) reading the `b0_phase_promoted` marker timestamps; covers every restart in a 7-day window per migration |
| D-5 | Runner-side `external_order_claims` population from B.0 design §3 is either (a) fully implemented building on NS PR #22's `_to_venue_base` boundary-normalize work (`9bea785`, 2026-06-03) or (b) the design memo is amended to scope the claim to NS PR #22's already-shipped surface | `git diff strategies/run.py` + memo update — NS PR #22 closed NT-V3 #44's bare-symbol path; D-5 picks up the remaining venue-form path |

**D-3 Phase-D-specific carve-out note.** A D-3 carve-out is distinct from the Phase B-era IMP-9 carve-out (which governs S4's blocked migration on the Phase 3.1.17 signing-unification dependency, not safety-first-boot). The D-3 carve-out applies only when a strategy's runtime architecture makes the 4-edit pattern unsafe to apply (e.g. legacy NS4DCA spot-path execution that doesn't pass through the canonical `on_start` sequence). User sign-off is required per LD-30.

**D-3 vs D-4 reconcile.** D-3 covers migration adoption (the 4-edit pattern is applied); D-4 covers the per-restart unattended-window measurement. A strategy can satisfy D-3 (migrated, no carve-out) and fall short of D-4 (window > 5 s on its restarts). The Phase-D-done bar is "all 10 migrated AND ≥ 7 of 10 windowed at or below 5 s"; the remaining ≤ 3 are documented as known-tail and tracked separately for follow-up tuning. D-3 is binary per strategy; D-4 is a sampling threshold across the fleet.

Engineer writes "Phase D Done" summary; user signs off per LD-30. On sign-off, cut tag `v0.D` per LD-41.

### 7.4 Phase D envelope estimate

Estimate ~6 + (10 × 1.5) = ~21 dev-days nominal (~5–7 calendar weeks at shared FTE per LD-1):
- D.0 shared module rewrite + behavioural test: ~6 dev-days (the 5 named fixes are well-characterized; rewrite is bounded).
- Per-strategy migration: ~1.5 dev-days each (4-edit pattern is mechanical; the ceremony per CLAUDE.md §4 applies + 2×2 audit per migration per CLAUDE.md §1).

Cancel/pivot gate at week 3 of D: if D.0 has not shipped + cleared adversarial audit by week 3, write a 1-page triage memo. User decides: extend D by 2 weeks; ship D.0 only and defer all D.0.2 migrations; or stop Phase D and accept B+ as final state.

### 7.5 Phase D forensic record

The original B.0 design memo (`docs/B0_SAFETY_FIRST_BOOT_DESIGN.md`) remains authoritative for the 4-phase state machine, NT-core lifecycle hook map, and the per-strategy 4-edit pattern. The 2026-06-02 NS PR #18 → NS PR #20 deadlock incident is the reference case for the 2×2 audit discipline in `NT-V3/CLAUDE.md §1`. The 5 named fixes above are drawn from the post-mortem 19-finding adversarial audit captured in the 2026-06-02 session memory.

---

