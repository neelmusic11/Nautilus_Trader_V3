# SESSION_STATE — v2 Hardening Engagement (living doc)

**Updated:** 2026-07-03 (rev 2: Phase 0 closed, Phase 1 planned) · **Engagement:** NT-V3 System Hardening, Auto-Healing & Live-Readiness Audit (v2)
**Revived from `docs/_archive/SESSION_STATE.md`** as one of the four living docs mandated by the engagement.

## Where we are

- **Phase 0 (Discovery & Audit, read-only): COMPLETE.** Full report: [`PHASE0_AUDIT_V2_2026_07_03.md`](PHASE0_AUDIT_V2_2026_07_03.md) — system map (§5), docker services (§1), NT Core redundancy cross-check (§6), restart-resilience baseline (§7), and the 4-quadrant edge-case matrix (§2 recon/restart, §3 safety+futures, §4 orders+data, §8 risk+ops), all with `file:line` citations.
- **Phase 0 CLOSED** — PR #109 merged to main (`e150d4b`) on operator instruction 2026-07-03.
- **Phase 1 (Security & Secrets): PLANNED.** Detailed plan committed: [`PLAN_P1_SECURITY_SECRETS.md`](PLAN_P1_SECURITY_SECRETS.md) (7 items P1-01…P1-07 with pinpointed fix sites) + append-only [`FIX_LOG_P1.md`](FIX_LOG_P1.md). Implementation NOT started — first items gated on the operator register below.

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

## Next (operator decisions needed — Phase 1 register)

1. **Q1** — authorize live Binance `apiRestrictions` checks (+ any venue-side key fixes they reveal) → unblocks P1-01, the highest-leverage no-code capital-safety control.
2. **D1** — JTI revocation under Redis outage: fail-closed-with-grace (recommended) vs alerting-fail-open → P1-03.
3. **D2** — keep P1-06 (safety-event reject) in Phase 1 or defer to Phase 9.
4. **Q3** — allow a read-only psql grants/timeout capture → P1-05.
5. **Q24** — approve the §6.3 removal list → P1-07 / Phase 2 stub.
6. G0 rollout timing (Q23) remains a separate concurrent track (`feat/g0-canary-s4`) — not Phase 1.

## Open UNKNOWNs

Consolidated in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md).
