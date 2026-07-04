# SESSION_STATE — v2 Hardening Engagement (living doc)

**Updated:** 2026-07-04 (rev 5: plans MERGED, gates decided, IMPLEMENTATION started) · **Engagement:** NT-V3 System Hardening, Auto-Healing & Live-Readiness Audit (v2)
**Revived from `docs/_archive/SESSION_STATE.md`** as one of the four living docs mandated by the engagement.

## Rev 5 — implementation kickoff (2026-07-04)

- **Plan PRs #110/#111/#112 MERGED to main.** Authoritative execution list: [`PLAN_FINAL_P1_P2_TICKETS.md`](PLAN_FINAL_P1_P2_TICKETS.md) (20 tickets, 6-wave order).
- **Gate decisions (operator-confirmed):** D1 = fail-closed-with-grace; D2 = T-P1-06 in **Phase 1 now**; Q3 = approve read-only grants capture; role-separation of superuser `nt_trading_ops` = **approved in principle, own LIVE window (Wave 5)**. Commit granularity = **one commit per phase/wave** (not per ticket). LIVE-window gates (Q1/Q24/Q-P2i/Q-P2a/Q-P2b/D-P2c/Q-P2d/Q-P2e-h/Q-P2g/U-P2f) deferred to maintenance-window scheduling.
- **Wave 0 — T-P2-02a: DONE (test-only).** Writer `ON CONFLICT DO NOTHING` + live unique index were ALREADY on main (concurrent session); this ticket added the missing regression guards: NS source gate + NT-V3 behavioural (real-table + real-index replay, BEGIN…ROLLBACK) + `EXPECTED_INDEXES` entry. 2×2 audit (R1 2C/2H/1M/1L all closed; R2 in progress). New UNKNOWN Q28 (stale EXPECTED_INDEXES) logged. FIX_LOG_P2 entry recorded. Branch `hardening/t-p2-02a-funding-idempotent` (NS + NT-V3).
- **Next:** Wave 1 (ungated CODE): T-P1-04, T-P1-02, T-P2-02b, T-P2-02c, T-P2-13, T-P2-06 → then Wave 2 CODE (T-P1-03/06, T-P1-05 audit) now that D1/D2/Q3 are set.

## Where we are (Phase 0 — historical)

- **Phase 0 (Discovery & Audit, read-only): COMPLETE.** Full report: [`PHASE0_AUDIT_V2_2026_07_03.md`](PHASE0_AUDIT_V2_2026_07_03.md) — system map (§5), docker services (§1), NT Core redundancy cross-check (§6), restart-resilience baseline (§7), and the 4-quadrant edge-case matrix (§2 recon/restart, §3 safety+futures, §4 orders+data, §8 risk+ops), all with `file:line` citations.
- **AWAITING OPERATOR REVIEW.** Per execution protocol, Phase 1 (Security & secrets) does not start until the operator reviews this audit.

## Repo state at audit close

- Audit branch: `audit/phase0-discovery-v2` (docs only, branched from main @ `584643f`).
- Main working tree was on `deploy/g0-orphan-close` during the audit (G0 margin safety committed `baa4f6e`, **flag OFF, not on main**); orphan-close venue-flat fix merged to main via PR #108 during the session.
- Concurrent-session note: G0 went from uncommitted → committed mid-audit; §3 F6/§8 R7 verdicts reflect the committed branch head.

## Top-10 capital-safety findings (full ranked list of 24 in report §0)

1. Recon reports success on swallowed venue errors; genuine failure leaves a silent zombie node (§2·8, UNHANDLED).
2. No gap-through-stop boot check; B0 safety-first-boot Phase 1 is dead code (§3·S1/S4).
3. Hard floors trigger on LAST price; Binance liquidates on MARK (§3·F8, one-line fix per call site).
4. CROSS-margin sibling-liquidation risk still live — G0 implemented but flag OFF, not deployed (§3·F6, §8·R7).
5. No notional cap active today — fat-finger gate skipped in demo mode (§8·R6).
6. PG outage silently severs operator control while trading continues (§8·P9).
7. Float-on-finance pervasive in NS sizing/PnL layer (§4·O7).
8. External watchdog written but never scheduled; no dead-man's switch (§8·R2).
9. Risk-state persistence (F-002) OFF → halted strategy reboots un-halted (§7·6).
10. DR restore never re-proven post-Re-Arm; tested restore path no longer exists (§7·11).

## Next (operator decisions needed)

1. Review Phase 0 report; approve/adjust phase ordering.
2. Decide G0 rollout timing (report says it belongs at the top of Phase 4/5/6 work; design + impl exist, deploy is recompile + flag + migration per `dev_plan/10d`).
3. Approve removal list (§6.3: 10 dead tables/commands cluster).
4. Then Phase 1 begins under the per-phase methodology (plan → failing test → NT Core validation → fix + FIX_LOG → commit).

## Open UNKNOWNs

Consolidated in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md).
