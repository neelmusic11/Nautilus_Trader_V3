# A-8 Spec Re-interpretation Memo (2026-05-30)

**Status:** open decision — proposed re-interpretation for Phase A sign-off, awaiting user confirmation.

**Author:** session 2026-05-30 ~15:30 GMT+4 (post-audit).

**Refs:**
- Original spec: [`COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`](sys_docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md) §4.7 acceptance criterion A-8 (on `fix/hardcoded-ops-pipeline` PR #5 branch).
- Audit corpus: [`project_state_audit_2026_05_30.md`](../../../.claude/projects/-home-neelesh/memory/project_state_audit_2026_05_30.md) §3.A row A-8.
- Deferral memo: [`project_a3_t2_1_plan_2026_05_28.md`](../../../.claude/projects/-home-neelesh/memory/project_a3_t2_1_plan_2026_05_28.md).
- Test in question: [`tests/test_single_writer_live_trades.py`](../tests/test_single_writer_live_trades.py) on `feat/a3-t2-single-writer-scaffold` PR #14.

---

## 1. The original A-8 acceptance criterion

Verbatim from canonical plan §4.7:

> **A-8** | Bridge is sole writer; CI grep test green for ≥7 days | `tests/test_single_writer_live_trades.py` green for ≥7 days

The intent (per §4.4.2): all `INSERT|UPDATE|DELETE live_trades` writes outside `strategies/shared/nui_bridge_actor.py` should be migrated to a `nui_commands` queue entry. The grep CI gate enforces this — zero untagged writers outside the bridge.

## 2. Why A-8 became structurally unachievable in Phase A

The 2026-05-28 Q1 audit (in deferral memo) found a structural read-after-write contract on `live_trades` across NS log_truth, daily_kill, position_recovery, run.py + NT-V3 sdk/client.py + S4/S6/S11 internal queries. Producer pattern with any observable lag would break safety invariants (log-truth filtering, daily kill correctness, restart recovery). LD-29 cancel rule would fire on first soak.

User decision 2026-05-28: **A3.T2.1 (`pg_trade_writer`→producer) + A3.T2.2 (`pg_healer`→bridge) DEFERRED to end of A→B→B+ roadmap (post-Phase B+).** Re-audit Q1 against post-B/B+ topology before resuming.

Consequence for A-8: the A3.T2.0 scaffold (PR #14) introduces a 4-marker allowlist in [`test_single_writer_live_trades.py`](../tests/test_single_writer_live_trades.py):

| Marker | Source | Status |
|---|---|---|
| `sdk-strategy-bridge` | `nui/sdk/pg_trade_writer.py` | 🔴 deferred to post-B+ → stays in allowlist through end of roadmap |
| `sdk-healer` | `nui/sdk/pg_healer.py` | 🔴 deferred to post-B+ → stays in allowlist through end of roadmap |
| `operator-orphan-cleanup` | `nui/manager/manager.py` admin orphan handlers | ⬜ A3.T2.3 open (2.5-3 d-d) → could close in Phase A |
| `operator-venue-verified-close` | `nui/manager/manager.py` trades/reconcile_closed | ⬜ A3.T2.3 open (2.5-3 d-d) → could close in Phase A |

Even after A3.T2.3 closes the 2 operator markers, the 2 SDK markers (sdk-strategy-bridge, sdk-healer) **persist through Phase B+** by design.

A-8 as literally written ("Bridge is sole writer") cannot be satisfied until A3.T2.1/.2 ship post-B+. Phase A sign-off is therefore **gated on a Phase-B+ task** that is itself gated on a re-audit that cannot happen until post-B+. This is a circular blocker.

## 3. The choice

The deferral was a sound engineering decision — A3.T2.1/.2 would break safety invariants if forced through Phase A. The criterion A-8 was written before the deferral and didn't account for the structural barrier. So A-8 needs interpretation, not the deferral being reversed.

Three plausible paths:

### Option A (recommended): Re-interpret A-8 as "CI gate locked + allowlist stable for ≥7 days"

**Revised spec:**

> **A-8** | CI grep gate `test_single_writer_live_trades.py` green for ≥7 days; allowlist locked at its A3.T2.3 post-closure size (2 SDK markers + bridge-canonical + test-fixture); zero NEW untagged writers introduced over the 7-day window.

**Acceptance measurement:**
1. `python3 -m pytest tests/test_single_writer_live_trades.py -v` returns PASS on every CI run for ≥7 consecutive days.
2. Allowlist size at start of window equals allowlist size at end of window (size = 2 deferred SDK markers + N test-fixture markers + bridge-canonical inside NS).
3. No commits in the 7-day window modify the allowlist (`git log --oneline -7d tests/test_single_writer_live_trades.py` shows no allowlist edits beyond the A3.T2.3 closure).

**Rationale:**
- The Phase A goal was "no NEW silent writers slip in"; the CI gate enforces this.
- The 2 deferred SDK markers represent a known, documented, intentional carve-out — not "writer drift".
- Allowlist-stability over 7 days is the empirical signal that the gate is doing its job.

**Cross-references for the canonical plan addendum:**
- Cite the deferral memo (`project_a3_t2_1_plan_2026_05_28.md`) as the structural-barrier reason.
- Cite `test_single_writer_live_trades.py:Migration roadmap` for the allowlist vocabulary.
- Cite the A3.T2.3 closure PR (TBD) as the marker-shrink reference.

### Option B: Escalate A-8 as a Phase-A-blocker; can't close until post-B+

Keep the original literal spec. Phase A sign-off literally cannot happen until A3.T2.1/.2 re-audit + (possibly) re-execution post-B+ closes. This means Phase A effectively cannot sign off until end of the entire A→B→B+ roadmap.

**Cost:** Phase A sign-off becomes a multi-year event. KPI-A/B/C measurement (which gates on Phase A done) defers indefinitely. The "Phase A done" milestone becomes meaningless.

**Not recommended.**

### Option C: Drop A-8 from the Phase A acceptance set entirely

Treat A-8 as a Phase B+ criterion instead. Phase A sign-off proceeds on A-1..A-7 + A-9..A-11.

**Cost:** Loses the empirical signal that the grep gate is doing its job DURING Phase A. The single-writer CI infrastructure (PR #14 scaffold) was a key A.3 deliverable; treating it as B+-only de-emphasizes it.

**Not recommended.**

## 4. Recommended decision

**Option A** — re-interpret A-8 as "CI gate locked + allowlist stable for ≥7 days at post-A3.T2.3 size". Once A3.T2.3 ships and closes the 2 operator markers, the allowlist is at its **Phase-A-stable size of 2** (sdk-strategy-bridge + sdk-healer), the test stays green, and after 7 days of no allowlist edits A-8 closes.

## 5. Implementation steps for Option A

1. **Canonical plan addendum** — when PR #5 is rebased (per Option A from the 2026-05-29 schema decision), append a footnote to §4.7's A-8 row referencing this memo. Suggested footnote text:

   > **A-8 NOTE (re-interpreted 2026-05-30 per A3.T2.1/.2 deferral to post-B+):** Acceptance is "CI gate green for 7 consecutive days + allowlist locked at post-A3.T2.3 stable size (2 SDK markers + test fixtures + NS-side bridge-canonical) + zero NEW untagged writers in the window". The 2 SDK markers (sdk-strategy-bridge, sdk-healer) reflect the documented A3.T2.1/.2 deferral and are intentional, not drift. See `docs/A8_SPEC_REINTERPRETATION_2026_05_30.md`.

2. **A3.T2.3 closure PR** — when A3.T2.3 ships (operator-endpoint migration), include in PR description: "Closes A-8 marker `operator-orphan-cleanup` + `operator-venue-verified-close`. Allowlist now at Phase-A-stable size 2 (sdk-strategy-bridge + sdk-healer). Per `docs/A8_SPEC_REINTERPRETATION_2026_05_30.md`, A-8 closure-clock starts on merge."

3. **A-8 closure event** — 7 calendar days after the A3.T2.3 merge, verify `git log --since 7days tests/test_single_writer_live_trades.py` shows no allowlist edits + the test was green on every CI run. Then close A-8 in the Phase A sign-off digest.

4. **Tracker + canonical-plan index update** — when this memo lands on `main` via PR #5 merge or a separate docs PR, update `~/.claude/projects/-home-neelesh/memory/project_state_audit_2026_05_30.md` §3.A row A-8 from "STRUCTURALLY BLOCKED" to "RE-INTERPRETED (Option A)" with link to this memo.

## 6. Open questions

- Should the 7-day window start clock at A3.T2.3 merge, or at PR #14 (A3.T2.0 scaffold) merge? **Recommendation:** A3.T2.3 merge, because that's when the allowlist reaches its Phase-A-stable size. Earlier the test still has the 2 operator markers that get removed.
- Does the canonical-plan §4.4.2 LD-6 spec also need updating? **Recommendation:** add a 1-line "(deferred markers permitted — see A8_SPEC_REINTERPRETATION)" footnote to the LD-6 paragraph.
- Should this memo be checked into NT-V3 docs directly on a new branch, or should it sit in memory only? **Recommendation:** check into NT-V3 docs so future readers can find it via `grep` in the repo. The audit memo lives in memory because it's a session-internal status snapshot; this memo is an authoritative spec re-interpretation that future readers should find without memory access.

---

**This memo is open for user review. On approval, the implementation steps in §5 ship together with the next available PR cluster.**
