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
| Canonical redesign plan (A→B→B+→D) | `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` (Phase D spec at §7; renumbered 2026-06-04) |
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

*This file is the project-level discipline contract. If a session deviates from these rules, the user should call it out and the agent should immediately rewind to the relevant 2 × 2 checkpoint.*
