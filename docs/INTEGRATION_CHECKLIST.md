# INTEGRATION_CHECKLIST — v2 Hardening Engagement (living doc)

**Updated:** 2026-07-03 · Rollup of the Phase 0 edge-case matrix. Detail + `file:line` evidence in [`PHASE0_AUDIT_V2_2026_07_03.md`](PHASE0_AUDIT_V2_2026_07_03.md) (§ refs below). This is the item-level tracker the fix phases will burn down; per the engagement rules each item goes through plan → failing test → NT Core validation → fix + FIX_LOG → commit.

Verdict counts: **HANDLED 24 · PARTIAL 29 · UNHANDLED 3** (56 items).

## UNHANDLED (immediate fix-phase candidates)

| Item | § | Target phase |
|---|---|---|
| Recon failure must block startup — venue-error swallow + zombie node | §2·8 | Phase 4 |
| Funding-rate accounting in PnL (dormant path, zero writers) | §3·F9 | Phase 5 |
| (see also headline #2) Gap-through-stop boot check — PARTIAL but capital-critical | §3·S1 | Phase 4 |

## PARTIAL by quadrant (fix phase in parens)

**Reconciliation & restart (§2):** lookback pagination + flatten-runbook (5) · in-flight crash recovery depends on claims coverage (9). *(Phase 4)*

**Safety net (§3):** gap-through-stop S1 · crash-window = floor-only S2 (operator decision Q25) · trailing/TP state not persisted S3 (F-002 flip) · no boot stop-verification S4. *(Phase 4)*

**Futures mechanics (§3):** liquidation/ADL attribution F1/F2 · reduce-only semantics documentation F3 · stale-stop cleanup on reattach F4 · **CROSS margin F6 (G0 flag ON = Phase 4/6 gate)** · leverage pin + liq-price monitor F7 · **MARK-price floor triggers F8 (one-liner)** · funding F9. *(Phases 4–6)*

**Order correctness (§4):** Decimal step-rounding O1 · price-band pre-check O2 · max-open-orders guard O3 · slippage cap O6 · **float-on-finance migration O7**. *(Phase 5)*

**Data & connectivity (§4):** `pu` sequence-gap check D2/D3 · listenKeyExpired recreation D4 · used-weight/418 handling D6 · halt-symbol submit gate D8 · proactive clock-offset probe D10. *(Phase 3)*

**Risk & multi-strategy (§8):** schedule watchdog + heartbeat alert R2 · account-level margin hard gate R4 · pre-entry venue-margin check R5 (resurrect `margin_ratio_ok`) · **notional cap in demo R6** · **G0 rollout R7** · shared-SPOF safe-mode R8. *(Phase 6; R7 gate earlier)*

**Deployment & ops (§8):** pinned digests + canary P1 · env/label cross-assert P2 · relay event-schema enforcement P3 · order_events.tags (merge I-4 H1) P4 · **PG-outage fail-closed entry pause P9** · SIGTERM confirm P10 · cache purge keys P12 · image-drift check P13. *(Phases 7, 3, 6)*

**Restart baseline (§7):** safety-first boot Phase 1-3 wiring (item 1) · F-002 risk-state persistence (6) · relay NOTIFY backlog (8) · post-Re-Arm DR drill (11, operator Q27) · missing restart tests: WS/listenKey, relay downtime, SSE reconnect, updater crash-resume, Redis-loss, kill-9 chaos.

## HANDLED (no action; keep under regression)

§2: dedup/COID determinism/claims/mid-session recon/startup delay/dup-fill race/partial fills · §3: GTD moot, liquidation+ADL adapter path, position mode · §4: rejection paths, COID idempotency, WS reconnect, heartbeat, exchangeInfo re-pull, closed bars · §8: kill switch e2e, daily-loss halt, same-symbol collision, secrets hygiene, auth/SQL, single-node, PG pooling, disk/logrotate.

## Redundancy removal list (Phase 2 bulk, operator approval Q24)

Ranked in §6.3: dead 01/11 table cluster (6 tables) → legacy `commands` + endpoint repoint → `command_log` → `order_book_snapshots` + writer → dead-UI commands (wire M-CL4 or drop) → Telegram stale hard-codes (/status_s6/s7, /kill target list) → `queue_fill_alerts`→events → `funding_adjustments` (operator-gated).
