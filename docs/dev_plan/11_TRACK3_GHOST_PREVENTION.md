# Track 3 — Universal Ghost-Position Prevention (parallel workstream)

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** open parallel workstream (Expanded Scope §E2). Do NOT start before B + B+ (per handover sequencing); relevant to RC-004 (S4 is the trigger surface).
- **Milestone:** post-B+.
- **Trigger / evidence:** SIREN `-129` SHORT ghost on S4 RalliV1 → 14h `-2019` "Margin insufficient" storm (manual cleanup 07:21 UTC 2026-06-07). Fleet audit found **27 ghosts across 7 classes (G1–G7), 18 unclaimed EXTERNAL active**.
- **Root cause (P7-J `external_order_claims` dynamic-universe):** RalliV1's universe narrows (~50 of ~767 instruments); an instrument in-universe at order submission but out before fill → `get_external_order_claim(instrument_id)` returns None → fill routed to `strategy_id='EXTERNAL'`.
- **Solution:** 5-component C1–C5 on existing NT-core `LiveExecConfig` primitives (WS-A claim manager ~50 LoC + WS-B PG-writer subscribe ~20 LoC parallel; WS-C SQL migration + WS-D config flip sequence). Adversarial A1–A10 + edge cases E1–E8 in the memo.
- **Open operator decisions:** D-1/D-2/D-3 (auto-exit out-of-universe positions backwards-compat — see P7-J memo).
- **Definition of Done:** NT fill on a dynamic-universe instrument always claims to the owning strategy (never EXTERNAL); no recurrence of unclaimed-external ghosts; C1–C5 shipped with tests.
- **Kill criterion:** do not auto-exit external positions until the backwards-compat policy (D-2) is operator-decided.
- **Per-item loop:** 8-step + 2×2 review + human checkpoint.

## Canonical sources (full detail — do not duplicate, reference)
- Memory `project_ghost_prevention_universal_2026_06_07.md` (SIREN reconstruction, G1–G7 inventory, C1–C5, adversarial A1–A10, edge cases E1–E8, rollout).
- Memory `project_p7_j_external_order_claims_dynamic_universe.md` (the dynamic-universe claim mechanics + operator-proposed approach).
- Canonical master Expanded Scope §E2.
