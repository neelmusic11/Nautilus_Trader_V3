# NT-V3 — project-level instructions for AI assistants

These rules apply to ALL development work in this repository, including any cross-repo work that touches `/home/neelesh/Nautilus_Strategies` (NS) for the per-strategy migrations. They sit on top of the user's global `~/.claude/CLAUDE.md` and are NOT replaced by it.

---

## 1. The 2 × 2 review discipline (MANDATORY before every `git push`)

> **Rule:** For each sub-phase item or step (Phase A acceptance criterion, Phase B sub-task, B.0.2 per-strategy migration, B.2/B.3 composition migration, B+ CLI verb, follow-up PR — anything with a deliverable diff), apply **2 rounds of code review AND 2 rounds of adversarial audit** before pushing to any branch on GitHub. Fix everything those four passes surface. Only then push, open PR, merge.

### Definitions

- **Code review** is collaborative reading. "Does this approach match the canonical plan, the design memo, the existing fleet conventions? Is the public API the right shape? Is the diff size proportional to the change?"
- **Adversarial audit** is hostile reading. "What's broken? What edge case is silent? What test masks the bug it pretends to catch? What real-world input shape would deadlock production?"

The two lenses are NOT the same. A code review can pass while an adversarial audit catches a CRITICAL deadlock (this is exactly what happened with B.0.2.S6 — passing reviews, passing 27/27 tests, 90-second production deadlock on first restart).

### The sequence

```text
implementation
   │
   ▼
┌─ Round 1 ──────────────────────────────────────────────────────┐
│   1.a  code review (self or delegated)                         │
│   1.b  adversarial audit (delegate to subagent — independent   │
│        eyes; "find what's broken, not what's right")           │
│   1.c  apply every fix from 1.a and 1.b                        │
└────────────────────────────────────────────────────────────────┘
   │
   ▼
┌─ Round 2 ──────────────────────────────────────────────────────┐
│   2.a  code review (re-check after fixes)                      │
│   2.b  adversarial audit (re-check; focus on "did the fix       │
│        introduce a new bug?" — fix commits regress more often   │
│        than feature commits)                                    │
│   2.c  apply every fix from 2.a and 2.b                        │
└────────────────────────────────────────────────────────────────┘
   │
   ▼
git push  →  gh pr create  →  merge
```

### Operational guidance

- **Use parallel subagents for the adversarial pass when possible.** A single agent with hostile framing is the minimum bar; multiple agents (different lenses: runtime behaviour, edge cases, security, ergonomics) is the gold standard for high-risk changes.
- **The same author must NOT do their own adversarial pass without delegation.** Confirmation bias is real and reliably misses the bug. If the agent is unavailable, write the audit as a checklist of "what would fail this code" first, then walk through the code to test each.
- **Tests passing ≠ audit clean.** Tests verify the code does what the tests say. Audits verify the tests test the right thing.
- **Round 2's adversarial audit is non-negotiable.** "Fix" commits introduce new bugs more often than feature commits — see B.1.T3 (audit-1 found the bool/int collision, the fix for it then needed audit-2 to confirm the new singleton sentinel didn't introduce subclass / pickling / module-reload issues).
- **An audit finding rated CRITICAL or HIGH blocks merge.** MEDIUM/LOW may be deferred to a follow-up PR with an explicit rationale in the PR body.
- **If audit-2 finds any new CRITICAL or HIGH finding, return to Round 1 — subject to the 3-cycle hard cap below.** Two clean consecutive rounds are the requirement, not "two rounds total."
- **3-cycle hard cap overrides "two clean rounds required."** If three full cycles (R1 → fix → R2 → fix → R3 → fix) close without producing two clean consecutive rounds, the right answer is structural rework, not another round. At the 3-cycle mark, the human checkpoint must surface a fourth option to the operator: defer the remaining CRITICAL/HIGH findings to a follow-up PR with explicit rationale, OR revert the feature for redesign. Looping past cycle 3 produces motion without progress and is forbidden.

### Human checkpoint between audits — avoid the agentic fix-loop

> **Rule:** When an audit returns findings (any severity), surface the findings to the user with a proposed fix per finding BEFORE applying any of them. Wait for the user to confirm or redirect on each item, then apply only what was authorised. The next audit round runs only against the user-approved fix set.

Why:

- Audits are excellent at finding "something is wrong here" but the *correct* fix often depends on intent the agent doesn't have (design trade-offs, scope of the current PR, what's acceptable risk for this surface). Without a human checkpoint, the agent picks one interpretation, applies it, the next audit flags a different concern *about the new interpretation*, the agent re-fixes — and so on. This is the agentic fix-loop, and it burns hours producing motion without progress.
- The reference B.1.T3 cycle (2026-06-03) is the live demonstration: audit-1 found 19 issues, the agent applied 12 fixes, audit-2 flagged 8 *new* issues partially caused by the audit-1 fixes (NODEFAULT fallback fragility was introduced/exacerbated by the singleton-sentinel work; substring "REQUIRED" heuristic was added in the fix and is itself a false-positive risk). Without the human checkpoint this could iterate indefinitely.

How to apply:

- After each audit, output a compact table: finding ID | severity | proposed fix (one-sentence) | scope (this PR / follow-up / defer).
- For each CRITICAL/HIGH, explicitly ask the user one of: **apply as proposed**, **apply but differently** (and how), **defer** (with rationale), **revert the whole feature** (if findings are structural).
- For MEDIUM/LOW, default-recommend "defer to follow-up PR" unless the user says otherwise; bundle them with a rationale.
- Only after the user confirms the fix set, apply the fixes. Do NOT start fixing CRITICAL items before MEDIUM/LOW are also decided — the fix order can interact.
- After fixes are applied, run the next audit round. If the new round surfaces *new* CRITICAL/HIGH, surface them to the user too. Three full cycles (R1 → fix → R2 → fix → R3 → fix) is the limit — past that, the right answer is usually "the design has a structural issue; rework before continuing", and the human must be the one to make that call.

The human checkpoint is the only reliable circuit-breaker for the agentic fix-loop. Skipping it produces motion, not progress.

### What to include in the PR body

Every PR must include:

```text
## Audit rounds

- R1 code review:        <one-line summary + commit SHA of fixes>
- R1 adversarial audit:  <agent ID or self; one-line summary; findings count by severity>
- R2 code review:        <one-line summary + commit SHA of fixes>
- R2 adversarial audit:  <agent ID or self; one-line summary; findings count by severity>

Findings closed in this PR: N CRITICAL / N HIGH / N MEDIUM / N LOW.
Findings deferred:          N (with justification).
```

If audit-2 returns zero new CRITICAL/HIGH findings AND audit-1's CRITICAL/HIGH findings are all closed, the PR is merge-ready.

### Reference incident — why this rule exists

**2026-06-02 — B.0.2.S6 (NS PR #18).** Shipped with 8 AST wiring tests + 27 b0_boot_phase unit tests, all PASS. Production validation: AT-V11 restart deadlocked in Phase 2 within 90 seconds. Two critical bugs in the shared module (`DEFAULT_SIDECAR_FRESH_MAX_AGE_S = 300s` vs actual 3600s refresh interval; `getattr(strategy, "cfg", ...)` reading the wrong attribute name on every fleet strategy). Post-mortem adversarial audit caught **19 findings** — 2 CRITICAL, 6 HIGH, 5 MEDIUM, 4 LOW + 2 additional CRITICAL/HIGH the agent surfaced after re-reading.

Reverted same day (NS PR #20, commit `9db9be8`). The whole 4-hour cycle would have been a 30-minute "merge after the audit clears" cycle under this rule.

Full forensic record in the session log + memory files. The repeat must not happen.

**2026-06-04 reclassification note.** The B.0.2.S6 work + its parent B.0 endeavour were reclassified as **Phase D** (safety-first strategy boot) on 2026-06-04. Phase order is now A → B → B+ → D. The 2×2 audit rule above is phase-agnostic and applies to all work. The reference incident retains its B.0.2.S6 name for git-history continuity; the work belongs to Phase D from 2026-06-04 onward. See canonical plan `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §7 (renumbered from §6.5) + memory [[project-phase-d-safety-first-boot]].

---

## 2. Where the canonical artifacts live

| Artifact | Path |
|---|---|
| **STATUS SoT (single source of truth, re-audited 2026-06-19)** | memory **`project_pending_items_priority_2026_06_15.md`** — verified current state + the priority to-do list. The `docs/dev_plan/00_INDEX.md` dashboard is RETIRED (banner). |
| **Per-phase spec files (still valid for phase detail)** | `docs/dev_plan/0X_PHASE_*.md` — one file per phase (M0/Re-Arm, Pre-B gates, A, B, B+, C, D, E, F, G, Track 3, 15 Command Lifecycle); read for the spec of a given phase |
| Canonical development plan (self-contained assembled master) | `docs/NT_V3_CANONICAL_DEVELOPMENT_PLAN_2026_06_11.md` — active layer (discipline + LD-RD-1 blackout + LD-RD-2 + Milestone 0/Re-Arm + Immediate 10 + expanded scope + Phase G §E4) over the two source plans carried verbatim as PART 3/PART 4; the split files carry its content verbatim per phase |
| Original redesign plan (A→B→B+→D) — SUPERSEDED, frozen reference | `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` (Phase D spec at §7; now PART 4 of the canonical doc) |
| 2026-06-10 execution plan — SUPERSEDED, frozen reference | `docs/sys_docs/_plan_audit/NT_V3_COMPLEXITY_REDESIGN_EXECUTION_PLAN_2026_06_10.md` (now PART 3 of the canonical doc) |
| Phase B plain-English orientation README | `docs/PHASE_B_README.md` |
| Phase D / B.0 safety-first boot design memo (see top banner re: §11/§12 superseded) | `docs/B0_SAFETY_FIRST_BOOT_DESIGN.md` |
| Phase A sign-off digest (signed, v0.A) | `docs/digests/digest_2026_06_01_phase_A_done.md` |
| Phase B live handover (READ FIRST every session) | `~/.claude/projects/-home-neelesh/memory/project_phase_b_handover_2026_06_03.md` |
| Phase D canonical memory (standing rule: do not start until Phase B+ signed off) | `~/.claude/projects/-home-neelesh/memory/project_phase_d_safety_first_boot.md` |
| Phase A baseline reference — SUPERSEDED for next-pickup; useful for Phase A history | `~/.claude/projects/-home-neelesh/memory/project_phase_b_c_handover_2026_06_01.md` |
| Per-PR-cycle session memory + live index | `~/.claude/projects/-home-neelesh/memory/MEMORY.md` (top entry is always current state) |

---

## 3. Standing rules that apply across all phases

- **Behavioural tests, not AST-only.** Per `~/.claude/projects/-home-neelesh/memory/feedback_test_gates_must_be_behavioral.md`. AST tests confirm structure; only behavioural tests catch runtime deadlocks (B.0.2.S6 had 8 passing AST tests and deadlocked production anyway).
- **`pytest.skip` in an acceptance gate is a silent failure** unless paired with a fixture-backed equivalent. Per `feedback_skip_in_acceptance_gates_is_silent_failure.md`.
- **Cross-repo Python imports need bind-mounts** (sdk/* lives in `/app/sdk` inside the strategy container, not on the host PYTHONPATH). Per `feedback_python_package_naming_and_mounts.md`.
- **Monkeypatched decorators must be re-applied.** Per `feedback_monkeypatch_preserves_decorators.md`.
- **Fleet restart sequential, never parallel** — use `bash scripts/fleet-restart.sh --recreate --gap 30 --rate-aware`, never `docker compose restart`. Per `feedback_fleet_startup_throttle.md`.
- **Long-term robust fix, never quick-patch.** Per `feedback_long_term_fixes.md`. A "band-aid" today is a CRITICAL audit finding tomorrow.
- **Operator-facing messages are plain English, not developer jargon.** Per `feedback_operator_facing_message_style.md`. No `[b0:phase0]`-style bracketed prefixes on stdout/stderr/log lines/Telegram alerts. Full sentences operators can act on at 3 AM.
- **Don't update the git config.** Don't force-push to main. Don't skip pre-commit hooks (`--no-verify` etc.). Per the user's global guidance.

---

## 4. Per-strategy migration ceremony (B.0.2.* and B.2/B.3)

When the 2 × 2 rule applies to a per-strategy migration, the migration ceremony itself wraps around it:

1. Branch `<phase>-<strategy>` in `Nautilus_Strategies` (e.g. `b0-2-s6-at-v11-safety-first-boot`).
2. Apply the canonical N-edit pattern from the strategy template / spec.
3. Write per-strategy wiring tests (behavioural — drive the actual on_start sequence, not AST-only).
4. **Round 1 code review + adversarial audit. Fix everything CRITICAL/HIGH.**
5. **Round 2 code review + adversarial audit. Fix any new finding. Repeat round if any new CRITICAL/HIGH surfaces.**
6. `git push`, `gh pr create`, merge.
7. Restart the affected container. Capture phase-transition / behavioural evidence within the documented time window.
8. Confirm the live behaviour matches the design's stated invariants. If not, revert immediately and document the gap.
9. Only then proceed to the next strategy in LD-21 order.

Steps 7–8 are NOT part of the 2 × 2 review — they're the production-validation step that comes after merge. The 2 × 2 review is what catches the bugs BEFORE merge so the validation step doesn't keep finding production-grade deadlocks.

---

## 5. Anti-drift development & audit discipline (MANDATORY for all ntv3 + Nautilus_Strategies work)

> **Why this exists.** The 2026-06-10 full-system audit found the complexity redesign had drifted hard from its intent: Phase B.1 was marked *done* while its acceptance gates were RED, B.2/B.3/B+ were being sequenced on top of unproven gates, new tooling (CLI, Settings, helpers) was added while the old complexity (mixin chain, 5.8k-line bridge actor, 2.4k-line `run.py`) was never deleted, and "MERGED/DONE" banners overstated progress. Net complexity went UP. Root cause: on a live fleet, the cheapest-to-ship work (incident patches, new abstraction) is never the work the redesign needs (deleting the old core), so effort flows downhill away from the goal. These rules remove that gradient. They are enforced from the FIRST item of any redesign/audit work, not retroactively. Post-mortem + the 10-item queue + locked decisions live in memory `project_redesign_execution_plan_2026_06_10.md` (the cross-session tracker) and canonical plan §20.

### 5.1 The ten anti-drift rules

1. **Definition of Done = a named runtime-evidence artifact, never a merge / green CI / doc claim.** Every item's DoD must cite a concrete artifact path (soak log, query plan, parity diff, health-agreement capture, test+runtime output). If runtime proof is required and only code/tests exist, status is **NOT done** — it is "code-complete, runtime-unproven."
2. **Single source of truth for status.** Item status lives ONLY in canonical plan §20 (`docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:1816-1898`) + the tracker memory. Do not scatter "DONE" across commit messages, banners, or session notes. Update §20 + tracker with evidence, or it didn't happen.
3. **Gates are CI-blocking, not advisory.** Red `ntv3 strategy validate`, red migration-drift/init-count tests, or red CLI tests physically block deploy/migration. B.2 cannot start while any B.1 gate is red. A gate that doesn't block the next step is not a gate.
4. **Delete-in-the-same-PR (net deletion for migrations).** A migration PR that adds a composed-service path MUST remove the mixin/old path it replaces in the same diff. No "v2 alongside v1, delete later" — later never comes. If the old path can't be deleted in the same change, the migration is not ready.
5. **No abstraction before deletion is proven.** No SDK helper / manager / adapter / generic service ships until the repeated concrete code it replaces is identified AND removed in the same or immediately-following PR with net deletion. (BP-003 is blocked on B-006 for exactly this reason.)
6. **Golden baseline locked before any migration; per-strategy preserve-vs-fix decision.** Record current behavior (parity over historical data → entries/exits/PnL) as a frozen artifact before migrating. Where current live behavior has itself drifted from the backtested spec (e.g. S2/S3 MAJOR-DRIFT, empty `core/`), surface backtest-spec vs live and get an explicit operator preserve-vs-fix decision PER STRATEGY (LD-RD-2). No blanket port, no blanket fix.
7. **One item fully closed before the next — the 8-step loop** (per execution plan §7): (1) pre-fix audit → (2) Nautilus-core cross-check → (3) adversarial pre-fix audit → (4) implementation → (5) tests → (6) post-fix audit → (7) adversarial post-fix audit → (8) doc/§20/tracker update. This wraps the §1 2×2 review + §1 human-checkpoint, not replaces them.
8. **Kill criterion per item.** Each item states "if this cannot be proven by <runtime/test check>, stop and escalate." An item may never decay into "sort of done."
9. **Forensic capture before any destructive or irreversible runtime change.** Before a fleet/strategy shutdown, image wipe, PG reset, or demo-account reset, capture the state needed to reproduce open bugs offline (logs, cache/positions, malformed payloads, DB rows, `docker inspect`) into `docs/sys_docs/_forensics/<date>/`. Once down, live-only bugs (recon divergence, `-1003`, userDataStream cap) are unreproducible.
10. **Cross-repo coupling is a coordinated atomic change.** A change in Nautilus_Strategies that touches a shared contract (mixin signature, bridge API) MUST update the NT-V3 gate/snapshot in lockstep. The RC-003 snapshot drift (NS `15ccbb2` silently broke the NT-V3 validator) is a symptom to fix structurally (vendor or pin+atomic), not to re-snapshot each time it breaks.

### 5.2 Freeze rule

When a development freeze is declared, the redesign/audit queue is the ONLY permitted work. An incident on a frozen strategy that is slated for migration is **logged, not patched** — patching the thing you are about to delete is the exact behavior that caused the drift. Safety-critical incidents that cannot wait require an explicit operator decision to break the freeze, recorded as a locked decision.

### 5.3 Order of operations is fixed

Make the gates real and runtime-verifiable (Milestone 1) → stabilize runtime safety & truth (Milestone 2) → remove DB pressure (Milestone 3) → prove B.1 with artifacts (Milestone 4) → first real deletion / S6 migration (Milestone 5) → fleet migration + clean redeploy (Milestone 6). A later milestone may not start until the prior milestone's gates are green WITH artifacts. If a run is all green-checkmark tooling + incident patches and no deletion, that is the drift re-asserting itself — rule 1 (done = deletion/runtime artifact) is the circuit-breaker.

## 6. Current operating state — LIVING SECTION (update when state changes)

> **▶ CURRENT STATE — 2026-06-19 (verified vs origin/main + live docker + DB ledger).** SINGLE STATUS SoT is now the memory `project_pending_items_priority_2026_06_15.md` (re-audited 2026-06-19). The `docs/dev_plan/00_INDEX.md` dashboard is RETIRED (banner added) — stale at 2026-06-12. The per-phase spec files (`03_*`…`15_*`) remain valid.
> - **Platform M0–M4 + DB Plan13/14 + Infra Re-Arm: DONE + live.** **M5 (B-006 S6) + most of M6 composed-service migrations MERGED** to main (S6 #42, S1V1C #43, S11 #44, S5 #45, S1V12 #46, S4 #47). **Phase 15 force_exit lifecycle + SEC-007 MERGED + DEPLOYED 2026-06-19** (NT-V3 #81 / NS #48).
> - **LD-RD-1 — PARTIAL (blackout effectively LIFTED for the live set).** 5 strategies trading live & healthy: **S6 (at-v11-ho), S11 (ns4dca-ctl), S4 (s4-ralli-v1), S5 (s5-elliot-v5ho-30m), S8 (s8-elliotv5ho-5m)**. HELD/down: S2, S3, S7 (MAJOR-DRIFT re-backtest cluster), S1V12/VisionDonchian family (shelved). FREEZE no longer blanket — live strategies are in active trading; incidents on the live set are actionable. Runtime-soak proofs (RC-004/005, F-002, F-003 e2e, E-002, Phase 15 3g) are now RUNNABLE live.
> - **DB ledger applied:** through 43 (Re-Arm) + 47/48/49 (Phase 15 deploy). ⚠ **44/45/46 (SCH-010/008/009) merged but NOT applied live** — owe their pre-APPLY + NOT VALID/VALIDATE runbooks at a writers-quiesced maintenance window. Verify SEC-007(47) v1-epoch seal.
> - **Remaining (see retained master for the priority to-do list):** finish M6 (S8 migrate; S2/S3/S7 + S1V1 after LD-RD-2 re-backtest decisions) → Phase B v0.B; B+ BP-002/003/004/005; post-B+ Phase G (G-LD-1 subaccount) / Track 3 / Phase D / SEC-002-004 RLS + SEC-003/SCH-007 / Phase H.

**Prior locked-decision record (2026-06-11), superseded by the current-state block above where they conflict:**

- **LD-RD-1 — FULL BLACKOUT (was in force 2026-06-11 → 2026-06-15; now PARTIAL/lifted for the live set, see above).** M0 complete: read-only forensic capture written to `docs/sys_docs/_forensics/2026-06-11/` (MANIFEST.md), then all 9 strategy containers sequentially stopped (`Exited 0`, log `shutdown_log.txt`). Platform services (PG, manager, data-updater, instrument-provider, redis, cdc, backups, health-monitor, telegram-relay) stay UP. **FREEZE DECLARED** — redesign queue is the ONLY permitted work; incidents on stopped strategies are logged, not patched. Binance demo account to be reset at Re-Arm (operator: open positions not reconciled). Captured live-only evidence (S4 HUSDT 578 open row, `-1003` two-IP storm, `-1109`/"Invalid account" userDataStream cap on S2/S3/S7/S8) — these are NOT reproducible now the fleet is down; RC-004/E-003/§E3 must build from the capture. Runtime-soak proofs (RC-005 health agreement, B-006 one-day soak, real `-1003`) move to the **re-arm** milestone (rebuild images from pinned bases → reset PG to post-RC-002 trustworthy schema → reset demo account → sequential evidence-captured restarts respecting the ≤~8 userDataStream cap → per-strategy golden-parity + soak before re-arming each).
- **LD-RD-2 — PER-STRATEGY BASELINE POLICY** (see rule 6). Decide preserve-vs-fix per strategy at migration time with operator sign-off.
- **Canonical doc:** `docs/NT_V3_CANONICAL_DEVELOPMENT_PLAN_2026_06_11.md` (self-contained assembled master). **Per-phase working split: `docs/dev_plan/` — START at `docs/dev_plan/00_INDEX.md`** (status dashboard = single source of truth) then the lowest-numbered open milestone file. Each phase file carries its master content verbatim under an authored execution header; develop/check one phase at a time. Begin at **Milestone 0** (`01_MILESTONE_0_AND_REARM.md`: forensic capture → operator-confirmed shutdown → freeze). Master and split must be updated together on any item/state change.
- **Active queue:** the immediate 10 (RC-001 → RC-002 → F-004b → RC-003 → RC-006 → RC-004 → RC-005 → F-002 → F-001 → F-003), tracked in memory `project_redesign_execution_plan_2026_06_10.md` + canonical doc §A2. B.1 is **NOT accepted**; B.2/B.3/B+ blocked until RC + B.1 gates are green with artifacts.
  - **Progress (2026-06-11): M1 CLOSED · M2 CODE-COMPLETE · M3 CODE-COMPLETE · M4 (offline half) CODE-COMPLETE — all committed; runtime soaks accumulate to ONE Re-Arm (M6).** M1 (RC-001/RC-002/F-004b/RC-003/RC-006) on branch `rc-001-instrument-provider-healthcheck`. M2 (RC-004/RC-005/F-002/F-001/F-003) on NS `redesign-m2-rc004-rc005-f002` (#40 OPEN) + NT-V3 `redesign-m2-f001-portfolio-stats` (#65 OPEN, carries M1+M2). M3 (F-005 indexes `0ea3296`, F-006 retention `2fd465a`) on NT-V3 `redesign-m3-f005-query-indexes` (stacks on #65, NOT pushed). M4 (B-002 Settings / B-003 gate-truth / B-004 parity-artifact / B-005 docs; B-001 gate held) on NT-V3 `redesign-m4-prove-b1` `ce1d08c` (stacks on M3, NOT pushed). ~84 new tests across the milestones, all green; 22 delegated adversarial audits total (M4's gate-truth needed 3 rounds under the cap). Operator chose continue-offline at each fork; blackout stays in force. **Next: M5 (B-006 S6 first deletion) is largely gated on Re-Arm** (needs the golden-baseline live parity run + an LD-RD-2 S6 preserve-vs-fix decision). See the tracker memory's LIVE STATUS block for the full per-item record.
- **Live-status cadence (operator-set 2026-06-11):** after EVERY completed step, update live status in both `docs/dev_plan/00_INDEX.md` (the dashboard — item ☐→◐→✅ + artifact path) AND the tracker memory's LIVE STATUS block before advancing. Never move on with stale status; a stale dashboard/operating-state section is a drift signal.
- **PLAN-DRIFT DETOUR (2026-06-11) — Plan 13 DB init-replay fix, Phase 1 DONE.** The Re-Arm *rehearsal* (non-destructive throwaway `initdb` replay) proved fresh `initdb` over `postgres/init/` **ABORTS** (`00_cluster_config.sql` tail-INSERT into `schema_migrations` before `00a` creates it; alpine/musl byte-collation + `ON_ERROR_STOP=1`) → a destructive Re-Arm wipe would have **bricked the platform DB**, and the disaster-recovery path was broken independent of Re-Arm. Mandatory unplanned detour: `docs/dev_plan/13_DB_INITDB_REPLAY_FIX_AND_REBUILD.md` (2×2 = 2 delegated audits, ~18 findings dispositioned). **Phase 1 landed + green:** collation-robust idempotent ledger bootstrap in the byte-first file (works under musl AND glibc) + corrected comments + rollback annotation + 2 new gates (`tests/test_initdb_replay.py` behavioral, `tests/test_initdb_bootstrap_invariants.py` static) + normalized init file perms 600→644 (a 2nd blocker the rehearsal caught); throwaway `initdb` now clean (41-row ledger == 41 files), **55 gates pass**. **Phases 2–4 (build-new-from-corrected-init + `pg_dump --data-only` market data + swap, keep OLD as rollback) are OPERATOR-GATED** (live downtime; hard-prereqs: pin the image, `pgbackrest stanza-create`+full backup post-swap, per-carried-table column diff, `nui_audit_log` empty). Verified pre-wipe dump: `backups/pre_rearm_20260611_141600Z.dump`. Memory: [[project-db-initdb-replay-fix-2026-06-11]].
- **PLAN 14 — DB SCHEMA RATIONALIZATION (2026-06-11): S0/S1/S2 DONE on live + 2nd Re-Arm blocker cleared.** Committed on branch `redesign-db-cleanup-plan13-14` (Plan 13 `1eb7d6b`, Plan 14 S2 `a852890`, stacked on M4 `ce1d08c`; NOT pushed). **S0:** truthful `schema_migrations` ledger reconciliation (37→38 rows, live; stale renames in place + 1 applied-but-unrecorded added, 40/41/42 correctly excluded). **S1:** owner-tagged inventory `docs/dev_plan/14a_DB_TABLE_INVENTORY.md` (87 tables = 30 nautilus-engine + 57 ours; ~50 empty). **S2:** alembic `002_drop_dead_tables` dropped 8 confirmed-dead tables on live (87→79); manager healthy. **2nd Re-Arm blocker FIXED:** the manager image was un-rebuildable (4 bare `from dsn import` in `nui/manager/` broke under Dockerfile `PYTHONPATH=/app`) → now tolerant (`try: from nui.manager.dsn … except: from dsn …`); image rebuilds + boots healthy → **Re-Arm §A3 image-rebuild axis unblocked** (`_forensics/2026-06-11/FINDING_manager_image_not_rebuildable.md`, RESOLVED). **Plan 14 remaining (dedicated sessions): S3** unify ~15 event/log tables → one partitioned `events`; **S4** consolidate command/capital; **S5** namespace nautilus → `nautilus.*` (kills name collisions). Memory: [[project-db-initdb-replay-fix-2026-06-11]].
- **✅ INFRA RE-ARM (scope A) EXECUTED 2026-06-12** — see [[project-infra-rearm-2026-06-12]]. DB **wiped + rebuilt clean** via guarded `scripts/rearm-infra.sh`; the whole staged batch (M1–M4 + Plan 13 + Plan 14 S2/S3-cutover/S4/S6) is now **live on the platform side** and verified: 39 our-tables / **0 engine tables** (S6) / `events` (S3) / clean 40-row ledger (was 38-drift) / alembic 002 / market data intact (candles 3.78M) / pgbackrest full backup `20260612-112529F` / **all 10 platform services healthy** / **strategies DOWN**. Rollback net preserved (`data/postgres.pre-rearm-*` + 315M pg_dump + old pgbackrest repo). 4 fresh-initdb findings encoded in the script (restore-role / alembic-head / archive-flip / pgbackrest-superuser; FOLLOW-UP: fix init `02a_pgbackrest_role.sql`). **LD-RD-1 blackout/freeze CONTINUES — NO trading re-arm** (that's scope B). Running code = NT-V3 `redesign-db-cleanup-plan13-14` (PR #66) + NS `plan14-s3-events-cutover` (PR #41); now runtime-exercised platform-side, NOT yet merged to main.
- **Resume point (scope B — trading re-arm):** prerequisites = **M5 golden-parity instrumentation** (B-006 trace; not built) + **per-strategy LD-RD-2 decisions** (S6 sizing / S2,S3 re-backtest-vs-preserve / S1-VD-V12 leverage; S7/S8/NS4DCA Track-2 audits incomplete) + **F-002 `risk_state_persistence_enabled` flip scope** + **Binance demo reset/fund/key-rotate** + per-strategy 1-day soak respecting the `-1109` ~8-stream cap. Only the reg_v11=false baseline + no-position-reconciliation are pre-decided. See [[project-infra-rearm-2026-06-12]] + tracker `▶ LIVE STATUS`.

> When the freeze is lifted, blackout ends, or the queue advances, update THIS section and the tracker memory in the same change. Do not let this section go stale — a stale operating-state section is itself a drift signal.

---

*This file is the project-level discipline contract. If a session deviates from these rules, the user should call it out and the agent should immediately rewind to the relevant 2 × 2 checkpoint.*
