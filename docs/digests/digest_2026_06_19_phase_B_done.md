# Phase B done — digest 2026-06-19

**Status:** DRAFT — agent-prepared per operator direction. Operator review +
sign-off line at §6 is required before tagging `v0.B`.

**Window covered:** 2026-06-02 (Phase A signed, `v0.A` cut) →
2026-06-19 (S3 + S8 composed-service migrations deployed live; fleet
100% composed-service).
**Repos:** NT-V3 (`neelmusic11/Nautilus_Trader_V3`) + Nautilus_Strategies
(`neelmusic11/Nautilus_Strategies`).
**Canonical plan:** [`docs/dev_plan/04_PHASE_B.md`](../dev_plan/04_PHASE_B.md) §5 Phase B.
**Status SoT:** memory `project_pending_items_priority_2026_06_15.md` (re-audited 2026-06-19).

> **Sequencing note.** Phase B ran concurrently with the Re-Arm infra rebuild
> (Plan 13/14, executed 2026-06-12), the M0–M4 pre-gate milestones, and the
> Phase 15 universal command lifecycle (force_exit; merged + deployed
> 2026-06-19). Those workstreams are tracked in their own dev_plan files and
> the retained master; this digest scopes the **strategy-migration spine** of
> Phase B (B-006 S6 first deletion → B-007 fleet migration to composed
> services) and its live validation. Per CLAUDE.md rule 1, Done = the live
> runtime-evidence artifact, not the merge.

---

## 1. TL;DR

Phase B — *migrate the strategy fleet off the 5-mixin chain onto composed
services, deleting the v1 path in the same PR (rule 4)* — is
**code-complete and live-validated**. The active fleet is **6 strategies,
100% composed-service**: S6 (at-v11-ho), S11 (ns4dca-ctl), S4 (s4-ralli-v1),
S5 (s5-elliot-v5ho-30m), S3 (machete-v8b), S8 (elliotv5ho-5m). Eight
strategies in total were migrated to composed services (S6, S1V1C, S11, S5,
S1V12, S4 merged earlier; S3, S8 this session); S1V1C/S1V12 are migrated but
shelved/disabled. S2 was RETIRED (signal not faithful to FreqTrade + marginal,
per LD-RD-2); S7 + the VisionDonchian family are shelved.

S3 + S8 deployed to the live bind-mount 2026-06-19 ~18:07–18:10 UTC (surgical
overwrite of the two strategy `.py` files, in-image import smoke PASS,
sequential bring-up). Both validated green: `[cmd-lifecycle] installed`
(Phase 15 wiring intact on the composed-service path), `on_start` complete
(S3 539 syms; S8 540 syms), RUNNING with no deadlock (the B.0.2.S6 ~90s
window passed clean), Docker-healthy, **0 rate-limit (-1003) hits**. Fleet =
16 healthy containers. Phase B may be signed and `v0.B` cut once this digest
is reviewed.

---

## 2. Acceptance criteria scorecard (Phase B §5.5)

| #   | Criterion                                                                 | Status                                  | Proof on `main` / live |
| --- | ------------------------------------------------------------------------- | --------------------------------------- | --- |
| B-1 | All active strategies on composed services + backtest parity ≤1bp PnL     | ✅ DONE (scope-adjusted)                 | 8 strategies migrated with LD-22 parity tests (S6 #42, S1V1C #43, S11 #44, S5 #45, S1V12 #46, S4 #47, S3+S8 parity `fe64ec8`/`d0365b7`). S3 parity 340==340 gate decisions, PnL −1257.77≡−1257.77 (0.0bp); S8 672==672 gates, PnL 491.57≡491.57 (0.0bp). Original "all 10" reduced by operator retire/shelve calls: S2 retired, S7+VisionDonchian shelved, S1V1 disabled (LD-RD-2). |
| B-2 | `ntv3` CLI working for `new/validate/deploy`                              | ✅ DONE                                  | B-002 #79; BP-001 read-only CLI #73. CLI validate is a CI-blocking fleet gate (Phase 15 admission gate enumerates the 6 runnable from live config). |
| B-3 | Settings singleton load-bearing; lint bans bare resolvers                 | ✅ DONE                                  | B-002 Settings (#79); `NT003` resolver lint in place. |
| B-4 | 5-mixin chain retired; composition services in place; re-exports retained | ◐ COMPOSITION DONE — mixin **deletion deferred to B+ (BP-004)** | All active strategies import `nautilus_sdk.services.*`; v1 mixin modules remain in tree as the rollback path (`--legacy-on`, LD-31). The deprecation lint (NT004) + physical deletion of the now-unused mixin modules is the BP-004 net-deletion payoff. Honest read: composition is the canonical path live; the v1 modules are dead-but-present pending BP-004. |
| B-5 | KPI-A median follow-up commits ≤ 3                                         | 🟡 calendar/observation-gated            | Measured on next new-strategy add via `scripts/kpi/kpi_a_followup_commits.sh`; no new strategy added since fleet froze for migration. |
| B-6 | `STRATEGY_AUTHORING_GUIDE.md v2` + `OPERATOR_GUIDE.md v2` shipped          | ◐ PARTIAL                               | Per-strategy ARCHITECTURE.md docs authored across the fleet; the consolidated v2 authoring/operator guides land with BP-003 (helper pattern) / BP-005 in B+. |

**Summary:** 3 ✅ · 2 ◐ (mixin deletion + consolidated guides intentionally
carried into B+ where the net-deletion payoff lives) · 1 🟡 (KPI calendar-gated)
· 0 ❌. The migration spine is complete and live; the carried items are
B+ scope by design (rule 5 — abstraction/deletion sequenced after the
composed path is proven live).

---

## 3. What was migrated (the deletion spine)

| Strategy | Live alias | Migration | Parity (LD-22) | State |
| --- | --- | --- | --- | --- |
| S6 AdaptiveTrend V11 HO | at-v11-ho | B-006 (#42, first deletion / M5) | golden parity | **LIVE** |
| S1 VisionDonchian V1C | — | B-007 #43 | parity | migrated, **disabled** |
| S11 ns4dca CTL | ns4dca-ctl | B-007 #44 | parity 2.42 native | **LIVE** |
| S5 ElliotV5HO 30m | s5-elliot-v5ho-30m | B-007 #45 | parity (exemplar template) | **LIVE** |
| S1 VisionDonchian V1.2 | — | B-007 #46 | parity | migrated, **shelved** |
| S4 RalliV1 | s4-ralli-v1 | B-007 #47 | parity | **LIVE** |
| S3 MacheteV8b | machete-v8b | B-007 7th deletion (this session) | 340==340 gates, PnL 0.0bp | **LIVE** (conditional keep, LD-RD-2 — W9 leash) |
| S8 ElliotV5HO 5m | elliotv5ho-5m | B-007 8th deletion (this session) | 672==672 gates, PnL 0.0bp | **LIVE** |

Retired / shelved (operator, LD-RD-2): **S2** retired (ZVWAP signal not
FreqTrade-faithful + marginal); **S7** + **S1V12/VisionDonchian** family
shelved. Each migration deleted its v1 mixin path in the same PR (rule 4) and
froze the prior class as `_<name>_v1_frozen.py` for parity.

---

## 4. Git + deploy evidence

- **NS** `main` = `0f57e7c` (Merge B-007 S8) — 5 commits ahead of the pre-Phase-B
  origin/main at finalization; carries S3 (`11871e1`) + LD-RD-2 fix+record
  (`b10cbd2`) + S8 (`86202cb`) + their merges.
- **NT-V3** `main` = `ff8debb` (Merge B-007 S3+S8 parity) — 3 commits ahead;
  carries S3 parity (`fe64ec8`) + S8 parity + MRO list (`d0365b7`).
- **Live deploy** 2026-06-19 ~18:07–18:10 UTC: forensic capture (0 open
  positions) → surgical overwrite of S3/S8 `.py` in the bind-mount
  (`STRATEGIES_DIR=/home/neelesh/Nautilus_Strategies/strategies`, reversible
  via `git restore`) → in-image import smoke PASS → S3 brought up (was
  stopped) → S8 recreated rate-aware.
- **Validation green:** both `[cmd-lifecycle] installed`, `on_start` complete,
  RUNNING no-deadlock (B.0.2.S6 window passed), Docker-healthy, 0 `-1003`.
  Fleet = 16 healthy containers, 6 composed-service strategies.
- **Daily-kill HIGH-1 (recorded, not a regression):** S3 and S8 v1 both
  ignored `config.daily_kill_threshold` (hardcoded mixin 0.08); the migrations
  fixed it (config-respecting) per operator "fix+record" — pinned by an
  intentional-divergence parity assertion in each parity test.

---

## 5. Carried into Phase B+ / post-B+ (by design, not slippage)

- **BP-004 mixin deletion** — the net-deletion payoff of B-4 (delete the
  now-unused v1 mixin modules after the NT004 deprecation lint fences them).
- **BP-002 mutating CLI** — re-scoped onto the Phase 15 `enqueue_command`
  ingress + `lifecycle_state`/`idempotency_key` (the op_id design is dead).
- **BP-003 SDK helpers** — derived only from repeated code the 8 migrations
  extracted (rule 5 = net deletion).
- **Phase 15 step 3g** — live e2e force_exit, owed once a position opens.
- **DB migrations 44/45/46** — authored+merged, apply at a writers-quiesced
  window (44 funding path is dormant in this NT core — forward-correctness only).

---

## 6. Operator sign-off

Phase B (strategy-migration spine) is code-complete and live-validated per
§1–§4 above. The two ◐ items (mixin module deletion, consolidated v2 guides)
are Phase B+ scope by design.

- [ ] **Operator sign-off:** _________________________  date: __________
- [ ] On sign-off, cut tag `v0.B` on NT-V3 `main` (mirrors `v0.A`).

*Agent-prepared 2026-06-19. Awaiting operator review per CLAUDE.md §1
human-checkpoint + LD-30.*
