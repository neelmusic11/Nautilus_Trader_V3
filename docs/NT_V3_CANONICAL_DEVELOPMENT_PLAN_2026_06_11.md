# NT-V3 Canonical Development Plan (Self-Contained) — 2026-06-11

> **STATUS: CANONICAL. This is the single source of truth for NT-V3 + Nautilus_Strategies redesign, audit, and development work.** It supersedes and absorbs, in full, both of these documents (kept on disk as frozen forensic record, each carrying a SUPERSEDED banner pointing here):
> - `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` (the original A→B→B+→D plan + LD ledger + Phases C/D/E/F + appendices) — carried verbatim below as **PART 4**.
> - `docs/sys_docs/_plan_audit/NT_V3_COMPLEXITY_REDESIGN_EXECUTION_PLAN_2026_06_10.md` (the 2026-06-10 audit's per-item 8-step execution contract) — carried verbatim below as **PART 3**.
>
> **PRECEDENCE RULE (single source of truth):** on any conflict, the **active layer (PARTS 0–2 + Expanded Scope, this front-matter) WINS** over the carried text in PARTS 3–4. The carried parts are retained for full detail and history; where they describe live-fleet restarts, soaks, or "operator-approval" steps, those are overridden by **Milestone 0 (blackout + forensic capture)** and the **Re-Arm Milestone** defined in §A2 below, per the current operating state (LD-RD-1).
>
> **Discipline binding:** all work here is governed by `NT-V3/CLAUDE.md` §1 (2×2 review + human checkpoint), §5 (ten anti-drift rules), and §6 (living operating state). This document and `CLAUDE.md` §6 must be updated in the same change whenever item status or operating state changes. Cross-session tracker: memory `project_redesign_execution_plan_2026_06_10.md`.

---

## PART 0 — How to use this document

**Reading order for a new session:**
1. `NT-V3/CLAUDE.md` §1 + §5 + §6 (the discipline + current operating state).
2. This front-matter, PARTS 0–2 + Expanded Scope (what to do now and the rules that bound it).
3. PART 3 (the per-item 8-step execution detail for the active queue).
4. PART 4 (full phase A→G specifications, the LD-1…LD-44 + LD-B+ ledger, KPIs, risk register, appendices) — consult by `§X.Y` reference as needed.

**Document map:**
- PART 0 — How to use (this section)
- PART 1 — Anti-drift discipline + Locked Decisions (incl. the 2026-06-11 corrections)
- PART 2 — Active Execution Contract: Milestone 0 (blackout + capture), the Immediate 10, Re-Arm Milestone, and the 4 corrections applied as overrides
- Expanded Scope — items the 2026-06-10 audit did not fold in (Track 1/2/3, userDataStream `-1109` cap, Phase G reconciliation)
- PART 3 — CARRIED VERBATIM: 2026-06-10 execution plan (per-item 8-step loops)
- PART 4 — CARRIED VERBATIM: original 2026-05-20 canonical plan (full phase specs, LD ledger, appendices)

---

## PART 1 — Anti-drift discipline + Locked Decisions

### 1.1 Why this document exists (the drift post-mortem)

The 2026-06-10 full-system audit found the complexity redesign had drifted hard from intent: Phase B.1 was marked *done* while its acceptance gates were RED; B.2/B.3/B+ were being sequenced on unproven gates; new tooling (CLI, Settings, helpers) was added while the old complexity (5-mixin chain, 5,826-line bridge actor, 2,370-line `run.py`) was never deleted; "MERGED/DONE" banners overstated progress. **Net complexity went UP.** Root cause: on a live fleet the cheapest-to-ship work (incident patches, new abstraction) is never the work the redesign needs (deleting the old core), so effort flows downhill, away from the goal. PARTS 1–2 remove that gradient.

### 1.2 The ten anti-drift rules (canonical in `CLAUDE.md` §5; enforced from item 1, never retroactively)

1. **Done = a named runtime-evidence artifact, never a merge / green CI / doc claim.** Runtime-required item with only code/tests = "code-complete, runtime-unproven," NOT done.
2. **Single status source of truth** = this document's active layer + the tracker memory. No scattered DONE banners.
3. **Gates are CI-blocking, not advisory.** Red `ntv3 validate` / migration-drift / CLI tests physically block deploy/migration. B.2 cannot start while any B.1 gate is red.
4. **Delete-in-the-same-PR.** A migration PR adds the composed-service path AND removes the mixin/old path in one diff. No "v2 alongside v1, delete later."
5. **No abstraction before deletion is proven.** No helper/manager/adapter/service until the repeated concrete code it replaces is removed (net deletion).
6. **Golden baseline locked before migration + per-strategy preserve-vs-fix decision** (LD-RD-2).
7. **One item fully closed before the next — the 8-step loop** (pre-audit → NT-core cross-check → adversarial pre-audit → impl → tests → post-audit → adversarial post-audit → doc/status update), wrapping the §1 2×2 review + human checkpoint.
8. **Kill criterion per item** — unprovable by the stated check → stop and escalate.
9. **Forensic capture before any destructive/irreversible runtime change** (shutdown, image wipe, PG/demo reset) into `docs/sys_docs/_forensics/<date>/`.
10. **Cross-repo changes are atomic** — an NS shared-contract change updates the NT-V3 gate/snapshot in lockstep.

Plus the **freeze rule** (during a declared freeze the redesign queue is the ONLY work; incidents on frozen migration-slated strategies are logged not patched) and the **fixed milestone order** (gates real → runtime safety → DB pressure → prove B.1 with artifacts → first deletion/S6 → fleet migration + clean redeploy; a milestone cannot start until the prior is green WITH artifacts).

### 1.3 Locked Decisions — redesign-correction layer (2026-06-11)

These sit ON TOP of the original LD-1…LD-44 + LD-B+1…4 ledger (preserved in PART 4 §3). On conflict, the LD-RD decisions win.

- **LD-RD-1 — FULL BLACKOUT (operator, 2026-06-11).** Take the entire demo fleet out of active trading; keep only platform services (PG, manager, data-updater, instrument-provider). Pure offline redesign development under a hard feature/incident freeze. **Forensic capture (rule 9) MUST precede any shutdown** — once down, S4 reconciliation divergence, the `-1003` storm, and the `-1109` userDataStream cap are NOT reproducible offline. Runtime-soak proofs move to the Re-Arm Milestone (§A2). Supersedes any "live sequential restart/soak" instruction in PARTS 3–4 for the duration of the blackout.
- **LD-RD-2 — PER-STRATEGY BASELINE POLICY (operator, 2026-06-11).** For each migration: build the golden baseline (parity over historical data) + a drift report (backtest spec vs current live behavior), and the operator decides preserve-vs-fix PER STRATEGY before migration. S2/S3 (MAJOR-DRIFT, empty `core/`) are known forks likely to migrate to corrected spec. **This overrides the blanket "preserve signal behavior / parity required" default in PART 4 §5.2–5.3 and PART 3 B-004/B-006/B-007** — parity is still computed, but the target (preserve vs corrected) is an explicit per-strategy operator decision, not an assumption.

### 1.4 The four corrections applied (2026-06-11) — alignment fixes to the 2026-06-10 execution plan

The carried execution plan (PART 3) is correct for the items it covers but predated the blackout decision and omitted scope. These four corrections are authoritative:

1. **Blackout + capture (LD-RD-1):** insert **Milestone 0** (§A1) ahead of all item work; re-point every soak/restart/operator-approval gate in PARTS 3–4 to the **Re-Arm Milestone** (§A2).
2. **Per-strategy fork (LD-RD-2):** B-004/B-006/B-007 acquire an explicit preserve-vs-fix checkpoint; no blanket "preserve behavior."
3. **Delete-in-same-window cutover:** B-006's "v2 side-by-side, cutover later" is bounded — the cutover PR that promotes v2 MUST delete the v1 mixin path within the same migration window; `--legacy-on` is an emergency rollback flag, not a permanent parallel path (rule 4).
4. **Phase G reconciliation + expanded scope:** Phase G is reclassified from "phantom/stale" to **"defined-but-unsigned" — see Expanded Scope §E4**; and Track 1/2/3 + the `-1109` cap are folded into the queue (§E1–E3).

---

## PART 2 — Active Execution Contract

### §A1 — Milestone 0: Blackout + Forensic Capture (DO FIRST, under LD-RD-1)

**Gate to leave Milestone 0:** capture artifacts written under `docs/sys_docs/_forensics/2026-06-11/`, then strategy containers stopped (sequential), platform services left up, freeze declared.

| Step | Action | Reversible? | Artifact |
|---|---|---|---|
| 0.1 | Capture S4 RalliV1: full logs, cache/positions dump, the malformed-JSON payload, `live_trades` rows, `docker inspect`, missing-health-file state (RC-004 repro source). | read-only | `_forensics/2026-06-11/s4_*` |
| 0.2 | Capture `-1003` evidence from S3/S5/S8 + sidecar (E-003 source). | read-only | `_forensics/2026-06-11/rate1003_*` |
| 0.3 | Capture `-1109` userDataStream cap state: which strategies hold the ~8 stream slots, "Invalid account" errors, uptimes (§E3 source). | read-only | `_forensics/2026-06-11/uds_cap_*` |
| 0.4 | Capture whole-fleet per-container health-file + `docker inspect` health snapshot (RC-005 "before" baseline). | read-only | `_forensics/2026-06-11/health_*` |
| 0.5 | **Operator-confirmed** sequential strategy shutdown (platform services stay up); declare freeze. | **needs explicit go** | shutdown log |

### §A2 — The Immediate 10 (offline-provable order under blackout)

Tracked in memory `project_redesign_execution_plan_2026_06_10.md`. Full 8-step detail in PART 3 §7 per ID.

| # | ID | P | Item | Offline now? | Runtime proof |
|---|---|---|---|---|---|
| 1 | RC-001 | P0 | instrument-provider healthcheck (install curl / keep mTLS) | yes | rebuild sidecar offline |
| 2 | RC-002/F-004a | P0 | migration-36 ledger row + EXPECTED_COUNT (resolve missing 37) | yes | test-green |
| 3 | F-004b | P0 | reports.py `opened_at`→`entry_ts` + regression | yes | test-green |
| 4 | RC-003/TV-001 | P0 | sync NT-V3 mixin signature snapshot for NS `_sl_reg_warn_warmup` | yes | CLI tests green |
| 5 | RC-006 | P0 | commit data-updater host-dir provisioning | yes | offline boot smoke |
| 6 | RC-004/ST-001 | P0 | S4 recon repro test (from §A1 capture; **no entry/exit edits**) | build offline | **soak → Re-Arm** |
| 7 | RC-005/CR-002 | P0 | structured health schema (one strategy first) | build + unit offline | **agreement → Re-Arm** |
| 8 | F-002/ST-003 | P0 | NULL `pnl_usdt` audit + `risk_state_persistence_enabled` flip | code+test offline | restart-persist → Re-Arm |
| 9 | F-001 | P0 | portfolio_stats upsert/index/retention | code+test offline | bounded-growth → Re-Arm |
| 10 | F-003/BP-002 | P0 | atomic command claim + op_id idempotency | code+test offline | duplicate-consumer test |

### §A3 — Re-Arm Milestone (where all runtime-soak proofs land; exits the blackout)

Sequence (per rule 9 + LD-3 soak): rebuild images from pinned bases → reset PG to the post-RC-002 trustworthy schema (**MUST be a destructive volume wipe + fresh `initdb` replay of the current 38 init files — NOT `scripts/init-db.sh` re-apply over the existing volume**: the live ledger initialized 2026-05-26 still carries pre-`b0c414d` stale rows `36_live_trades_unique_open`/`37_aud009_…` and no row for `36_nui_commands_status_check`; `ON CONFLICT DO NOTHING` keys on filename and cannot reconcile renamed files, so a re-apply would re-run renamed migrations under new names and leave the old rows orphaned — a duplicated/untrustworthy ledger the disk-only drift gate can never catch. — RC-002 adversarial finding 2026-06-11) → reset demo account → **sequential, evidence-captured restarts** (respecting the `-1109` ~8-stream cap — see §E3) → per-strategy golden-parity + 1-day soak before each strategy is re-armed for trading. Update `CLAUDE.md` §6 + this document + tracker when blackout ends.

### §A4 — Milestone gate order (rule "fixed milestone order")

M0 Blackout+Capture → **M1 Make gates real** (RC-001, RC-002, F-004b, RC-003, RC-006) → **M2 Runtime safety & truth** (RC-004 build, RC-005, F-002, F-001, F-003) → **M3 DB pressure** (F-005, F-006) → **M4 Prove B.1 with artifacts** (B-001…B-005, B-003/E-004, B-004) → **M5 First deletion** (B-006 S6, delete-in-same-window) → **M6 Fleet migration + clean redeploy + Re-Arm** (B-007, BP-001, then BP-002 after F-003, BP-003/4 after B-006). No milestone starts until the prior is green WITH artifacts.

---

## Expanded Scope (items the 2026-06-10 audit did not fold in)

These are real, evidenced workstreams that must be tracked in the canonical plan so they are not lost. They do not displace the Immediate 10; they are sequenced per the gate order.

### §E1 — Track 2: per-strategy correctness findings (audits 2026-06-08)

Source: memory `project_audit_{s6_at_v11,s1_vd,s1_vd_v12,s2_zvwap,s3_machete,s5_elliot}_2026_06_08.md`. Recurring, code-level bugs across the fleet that F-002 only partially covers — fold each into per-strategy migration pre-work (M2/M4/M5):
- **Dead/defeated kill-switches — 3 distinct mechanisms:** never-called mixin; `realized_pnl_tally` never set; `strategy_id` namespace split (query NT-id vs rows `nui_strategy_id`). Extends F-002/ST-003.
- **Crash-restart exit-orphan / peak-reset stop-out** across multiple strategies (restart resets HWM/halt; orphans strategy-side exits). Extends F-002 restart-persistence + RC-004.
- **No reject cooldown** (S3) — retry loop that FEEDS the chronic `-1003` storm. Ties to E-003 + §E3.
- **Stale local 1000x symbol maps** (3+ divergent copies) and **USDC-margin parse drops** (invisible positions). Ties to CR-003 + E-005.
- **Signal MAJOR-DRIFT** (S2/S3: `core/` empty, ZVWAP z-score re-implemented wrong, entry compares price to VWAP line not z-score) → **re-backtest required, not port-and-fix**; drives LD-RD-2 forks. S5 is the MINOR-DRIFT well-structured exemplar (the v2 template).

### §E2 — Track 3: universal ghost-position prevention (2026-06-07)

Source: memory `project_ghost_prevention_universal_2026_06_07.md` + P7-J memo. Fleet audit found **27 ghosts across 7 classes (G1–G7), 18 unclaimed EXTERNAL active**; SIREN `-129` SHORT ghost on S4 caused a 14h `-2019` margin storm. Root cause is the **P7-J `external_order_claims` dynamic-universe** issue: RalliV1's universe narrows (~50 of ~767 instruments); an instrument in-universe at submission but out before fill → `get_external_order_claim()` returns None → fill routed to `strategy_id='EXTERNAL'`. 5-component solution C1–C5 on existing NT-core `LiveExecConfig` primitives. **Sequence: after B+ (do not start before M5/M6)**; relevant to RC-004 (S4 is the trigger surface).

### §E3 — userDataStream `-1109` concurrent-connection cap (2026-06-07, structural)

Source: memory `followup_queue_2026_06_08.md` + `handover_2026_06_07_phase_b_first_next_session.md`. Per-account Binance futures cap ≈ **8 concurrent userDataStreams** (excess `userDataStream.start` fails with `-1109` "Invalid account"). This currently blocks exec-layer recovery on batch-restarted strategies and **gates the Re-Arm Milestone (§A2/§A3)** — re-arm must respect the cap (≤8 futures streams, or a dedicated-IP/subaccount fix). **Distinct from `-1003`** (IP rate-limit). Decide dedicated-IP-vs-subaccount as part of §E4/Phase G design.

### §E4 — Phase G reconciliation: "phantom" → "defined-but-unsigned"

The 2026-06-10 audit marked Phase G phantom because no *signed* Phase G doc existed in the repo. That is half-right: the operator **formally promoted "Binance WebSocket-exclusive reconciliation" to Phase G** (handover 2026-06-07, sequenced after B+) to address the **`-1003`** class (fleet REST polling > 6000/min → IP rate-limit storms) by using the user-data WebSocket exclusively. **Correct status: Phase G is DEFINED (scope exists) but UNSIGNED (no canonical plan section).** Action: **author a signed Phase G section** (pairs with E-003 IP-partitioning; couples with the §E3 `-1109` cap + a connect-retry/backoff hardening; includes the dedicated-IP-vs-subaccount decision) before scheduling any Phase G implementation. Do NOT start Phase G before B + B+ complete. This supersedes PART 3 G-001 and PART 4 §20.6.

### §E5 — Phase I: operator control & safety-order integrity (2026-06-23)

Opened from a live S8 incident (GRASS exit "error" + SAHARA "skip invalid"). The reported symptoms were largely UX confusion over a force_exit that actually succeeded, but the investigation surfaced **two live-safety defects + three UX/observability defects** prior audits never closed: I-1 protective stops & exit orders are **silently dropped by the order-submit throttle** (naked positions — verified SAHARA 06-22), I-2 the **kill-switch/Halt+Flat flatten fails fleet-wide** ("no handler registered", verb-casing routing; fix in-repo, NOT live-re-proven), I-3 force_exit shows a false-failure, I-4 the failed-entries panel buries denied safety orders, I-5 a 15-min CSRF expiry bare-403s every operator write. **Spec: `docs/dev_plan/16_PHASE_I_OPERATOR_CONTROL_SAFETY_ORDER_INTEGRITY.md`.** Named "I" because Phase H (`12_*`) is the portfolio_stats cold-archive. Couples with Phase G (shares the order-submit / `-1003` rate surface) and with Part B / Phase E.5 (the namespace commingling that drives the SAHARA recon flip-flop, I-6 reference). I-1/I-2 are expedited (live safety); I-1 in progress.

---

> The two PARTS below are the source documents, carried **verbatim and unmodified** for full detail and forensic continuity. Per the PRECEDENCE RULE, where they conflict with the active layer above (especially on live-fleet restarts/soaks, the per-strategy "preserve behavior" default, and Phase G status), **the active layer wins.**


---

# PART 3 — CARRIED VERBATIM: 2026-06-10 Execution Plan (per-item 8-step loops)

> Source: `docs/sys_docs/_plan_audit/NT_V3_COMPLEXITY_REDESIGN_EXECUTION_PLAN_2026_06_10.md`. Unmodified. Active-layer overrides (Milestone 0, Re-Arm, LD-RD-1/2, Phase G §E4) take precedence.

# NT-V3 Complexity Redesign Execution Plan - 2026-06-10

> **For agentic workers:** REQUIRED: use an execution workflow with checkpointed tasks. Do not implement multiple items in one pass. For every item, complete: audit -> Nautilus core cross-check -> adversarial pre-fix audit -> fix -> tests -> post-fix audit -> adversarial post-fix audit -> documentation update.

**Goal:** Complete the NT-V3 complexity redesign safely while reducing complexity, preserving traceability, and improving live-trading correctness.  
**Architecture:** Execute the corrected roadmap from the 2026-06-10 audit in dependency order. Prefer direct Nautilus Trader behavior and explicit NT-V3 code paths over new generic wrappers. Block migrations and B+ polish until runtime correctness, health, command, and database gates are green.  
**Tech Stack:** Python, Nautilus Trader strategies, Docker Compose, PostgreSQL migrations, FastAPI manager/UI, NT-V3 `ntv3` CLI, pytest.

---

## 1. Executive Summary

This is an implementation plan, not a new broad audit. It uses these sources as the starting point and revalidates the current code locations before any task can be executed:

- `docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`
- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:1816-1898`
- `docs/PHASE_B_README.md`
- `postgres/audits/PG_AUDIT_01_2026-06-07.md`
- Current source under `/home/neelesh/NT-V3` and `/home/neelesh/Nautilus_Strategies`

### Items That Must Be Fixed Before Further Development

| ID | Priority | Why It Blocks | Revalidated Evidence |
|---|---|---|---|
| RC-001 | P0 | Sidecar monitoring is false-negative; strategy readiness cannot be trusted. | `docker-compose.yml:587-618` still uses `curl` in healthcheck. |
| RC-002 / F-004 | P0 | Migration trust and reports API are broken. | `postgres/init/36_nui_commands_status_check.sql:1-38` has no ledger insert; `tests/test_init_file_count.py:27` still expects 37; `nui/manager/routers/reports.py:229` still uses `opened_at`. |
| RC-003 | P0 | B.1 CLI acceptance and all B migrations are blocked. | `ntv3/strategy/validate.py:13`, `:147-148`; `tests/test_ntv3_cli_validate.py:35`; `strategies/shared/sl_gate_mixin.py:536` defines `_sl_reg_warn_warmup`. |
| RC-004 / ST-001 | P0 | S4 Ralli has unsafe reconciliation and misleading health. | `RalliV1_NT.py:75-80`, `:482-487`, `:883`; runtime audit logs showed cache/venue mismatch and missing `/tmp/ralliv1_5m_health`. |
| RC-005 / CR-002 | P0 | Health is not a truthful runtime path. | S2/S3/S4/S7/S8 use per-strategy `_HEALTH_FILE`; Docker assertions failed in runtime audit. |
| F-001 | P0 | `portfolio_stats` threatens DB CPU/disk and UI responsiveness. | `nui_bridge_actor.py:5538-5576`; `diagnostics.py:431-449`; `risk.py:240-301`; PG audit `:65-110`. |
| F-002 / ST-003 | P0 | Kill-switch correctness is compromised. | PG audit `:17-18`; S11 config `ns4dca_ctl_nt_config.yaml:288`; futures config `:59`. |
| F-003 / BP-002 | P0 | Mutating CLI would be unsafe over non-atomic commands. | `nui/sdk/client.py:1290-1309` SELECT then UPDATE; PG audit `:383-395`. |
| RC-006 | P0 | Data-updater host log provisioning must be shipped before treating runtime infra as stable. | `scripts/setup-host-dirs.sh:58`, `tests/test_setup_host_dirs.py:17`, `docs/sys_docs/ARCHITECTURE.md:648`. |

### Items That Can Be Simplified Safely

| ID | Priority | Safe Simplification | Guardrail |
|---|---|---|---|
| DOC-001 / G-001 | P3 | Keep roadmap explicit and remove phantom Phase G ambiguity. | Documentation-only; no runtime path. |
| B-001 | P1 | Reclassify B.1 as incomplete and prevent unsafe migration sequencing. | Documentation/planning gate; no runtime path. |
| B-003 | P1 | Add validation for no-op/unwired config fields. | Validator must report, not silently mutate strategy behavior. |
| BP-001 | P1 | Add read-only lifecycle CLI before mutating verbs. | Must read existing status paths; no new command execution layer. |
| DOC-002 / DOC-003 | P1/P3 | Correct stale docs and Phase F source status. | Documentation must cite current code and audit evidence. |

### Items Requiring Nautilus Core Cross-Check Before Implementation

| ID | Responsibility | Nautilus Cross-Check Required |
|---|---|---|
| RC-004 / ST-001 | Execution reconciliation and cache/venue state | Check Nautilus `Strategy.cache`, positions, `ExecutionEngine`, native reconciliation events, and event handlers before adding custom reconciliation logic. |
| RC-005 / CR-002 | Strategy liveness/health | Check Nautilus lifecycle hooks (`on_start`, `on_stop`, `on_bar`, event callbacks) and cache/event state before adding health layers. |
| B-006 / B-007 | Composed-service strategy migration | Prefer direct `Strategy`, `order_factory`, `submit_order`, `cache.positions_open`, `subscribe_bars`, timers, and native event callbacks. |
| BP-003 / BP-004 | SDK helpers and deprecation gates | Helpers are allowed only if they remove repeated custom mixin code and preserve direct Nautilus semantics. |
| E-005 / ST-002 | Fill-to-`live_trades` path | Check Nautilus `OrderFilled`, position IDs, cache position state, and strategy IDs before custom writer changes. |
| F-003 / BP-002 | Command handling for lifecycle actions | Nautilus does not own NT-V3 operator command persistence; custom code remains required, but must not duplicate native execution state. |

### Items Blocked By Dependencies

| Blocked Item | Blocked By |
|---|---|
| B-006 S6 migration | RC-001, RC-002/F-004, RC-003, RC-005, B-004 |
| B-007 remaining migrations | B-006, E-001/E-004/E-005, F-002, S4 remediation |
| BP-002 mutating lifecycle CLI | F-003 command atomicity/idempotency |
| BP-003 SDK helpers | B-006 first composed-service strategy proof |
| BP-004 deprecation warnings | B-006 + BP-003 |
| BP-005 `ntv3 dev` | B.1 green + first migration stable |
| F-005/F-006 | F-004 migration gate fixed; F-001 informs retention/index design |
| F-007/F-008 | F-004 plus operator/security decisions |

### Items That Must Not Be Touched Until Tests Exist

| Item | Required Test First |
|---|---|
| RC-004 / ST-001 S4 reconciliation | Reproduction test for cached-flat + venue-open mismatch or malformed persisted payload. |
| F-001 `portfolio_stats` semantics | Writer test and query-plan regression before changing insert/upsert behavior. |
| F-002 risk/PnL | Close logging test for non-null `pnl_usdt`; restart persistence test. |
| F-003 commands | Duplicate consumer concurrency test and idempotency retry test. |
| B-006/B-007 migrations | 30-day parity harness artifact and one-day soak checklist. |
| E-005 Elliot writer gap | Fill event -> `record_open` -> `live_trades` regression test. |
| BP-003 helpers | Before/after code-size and behavior tests showing removed duplication. |

### Items Requiring Documentation Updates

All items require a TODO/redesign document update after completion. Specific docs:

- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:1816-1898`
- `docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`
- `docs/sys_docs/ARCHITECTURE.md:113-117`, `:648`
- `docs/PHASE_B_README.md`
- `postgres/audits/PG_AUDIT_01_2026-06-07.md` if it becomes canonical/committed
- Strategy architecture docs under `/home/neelesh/Nautilus_Strategies/strategies/**`

### Items That Could Make NT-V3 More Black-Box-Like If Handled Incorrectly

| Item | Failure Mode |
|---|---|
| RC-005 | Adding another health manager instead of replacing health-file-only ambiguity with explicit state. |
| F-003 | Adding a command service wrapper without fixing atomic claim semantics. |
| BP-003 | Adding SDK helpers before real repeated code is proven. |
| B-006/B-007 | Migrating to composed services that hide Nautilus event handling behind generic managers. |
| E-005 | Adding a second writer path instead of making fill-to-record ownership explicit. |
| CR-003 | Rebranding multiple writers as "single writer" without removing or constraining duplicates. |

---

## 2. Redesign Intent Guardrails

Every task must pass these guardrails before implementation:

1. Prefer direct Nautilus Trader constructs when they already represent the responsibility: `Strategy`, `StrategyConfig`, `subscribe_bars`, `cache`, `order_factory`, `submit_order`, event callbacks, and position/order events.
2. Do not add a manager, adapter, helper, or service unless it removes more concrete code and failure surface than it adds.
3. Do not hide state transitions. Health, order state, position state, PnL, and command status must remain traceable from code to DB/log/UI/runtime output.
4. Do not migrate a strategy while its current health, reconciliation, PnL, config, or command path has a P0 issue.
5. Do not let B+ polish paper over Phase B migration gaps or Phase F correctness failures.
6. Do not use documentation or commit messages as proof of completion. Completion requires code, runtime wiring, tests, and post-fix audit evidence.
7. Do not change trading behavior accidentally. Strategy migration tasks require parity or explicit operator-approved behavioral disclosure.
8. Do not run fleet restarts in parallel. Runtime validation requiring restarts must be sequential and logged.

---

## 3. Master Execution Order

| Order | ID | Priority | Phase | Area | Task | Why This Comes Now | Dependencies | Blast Radius | Expected Complexity Impact | Validation Gate |
|---:|---|---|---|---|---|---|---|---|---|---|
| 1 | DOC-001 | P0 | Docs | Roadmap | Confirm Section 20 corrected roadmap is active | Establishes execution contract | None | Docs | Reduces planning ambiguity | Section 20 present at `:1816-1898` |
| 2 | G-001 | P3 | G | Roadmap | Keep Phase G marked missing/stale | Prevent phantom work | DOC-001 | Docs | Reduces roadmap ambiguity | No G tasks scheduled without signed source |
| 3 | RC-001 | P0 | Pre-B | Docker/health | Fix instrument-provider healthcheck | Monitoring truth before rollout | None | Sidecar/monitoring | Reduces false status | Docker health matches `/health` |
| 4 | RC-002 / F-004a | P0 | F | DB migrations | Fix migration 36 ledger/init-count drift | DB changes need trusted gates | None | Postgres CI/init | Reduces schema ambiguity | Drift/init tests pass |
| 5 | F-004b | P0 | F | UI/API | Fix reports `opened_at` schema drift | API correctness and easy contained fix | RC-002 | Reports API | Reduces UI false failure | `/reports/positions` test passes |
| 6 | RC-003 / TV-001 | P0 | B.1 | CLI | Fix mixin signature snapshot drift | All migrations require validate | None | CLI/all strategies | Preserves explicit gate | CLI tests + all aliases validate |
| 7 | RC-006 | P0 | Pre-B | Docker/deploy | Ship host-dir provisioning fix | Runtime infra stability | None | data-updater | Reduces crash-loop fragility | setup-host-dirs test + runtime log dir |
| 8 | RC-004 / ST-001 | P0 | Pre-B | S4/execution | Root-cause S4 reconciliation/health | Live state safety before migration | RC-005 design can proceed in parallel after audit only | S4, shared recon if touched | Reduces hidden state divergence | S4 soak has no recon/health mismatch |
| 9 | RC-005 / CR-002 | P0 | Pre-B | Health | Replace health-file-only model with structured health | Soak validation depends on truthful health | RC-004 evidence | Fleet health/monitoring | Reduces parallel health paths | Docker/UI/log health agree |
| 10 | F-002 / ST-003 | P0 | F | Risk/PnL | Fix `pnl_usdt` and risk-state persistence | Safety before migrations/restarts | RC-002 | Whole fleet, NS4DCA | Reduces safety ambiguity | Close PnL + restart persistence tests |
| 11 | F-001 | P0 | F | DB/UI | Fix `portfolio_stats` upsert/index/retention | DB CPU/disk can poison runtime validation | RC-002 | Whole UI/DB/bridge | Reduces unbounded data path | Query plan + row growth bounded |
| 12 | F-003 / BP-002 | P0 | F/B+ | Commands | Atomic/idempotent command claims | Required before mutating CLI | RC-002 | Whole fleet commands | Reduces duplicate command path risk | Duplicate consumer executes once |
| 13 | F-005 | P1 | F | DB indexes | Add missing concurrent indexes | Removes known scan hotspots | F-004 | DB/UI/marketdata | Reduces hidden performance drag | Query plans use indexes |
| 14 | F-006 | P1 | F | DB retention | Add retention jobs | Bounds table growth | F-001/F-004 | DB/UI | Reduces unbounded state | Retention tests pass |
| 15 | B-001 | P1 | B.1 | Governance | Keep B.1 incomplete until proof | Prevent unsafe B.2 start | RC-003 | Roadmap | Reduces false completion | Docs reflect gate status |
| 16 | B-002 | P1 | B.1 | Config | Make Settings load-bearing for new paths only | Avoid broad rewrite | B-001 | CLI/new paths | Reduces duplicate config gradually | One tested path uses Settings |
| 17 | B-003 / E-004 | P1 | B/E | Config/gates | Detect no-op/unwired config fields and gate truth | Prevent silent no-trade | RC-003 | All strategies | Reduces misleading config | Validator/gate table clean |
| 18 | B-004 / TV-003 | P1 | B.1 | Parity | Produce demo parity artifact | Required before migration | RC-003 | Migration process | Reduces behavioral uncertainty | Artifact stored |
| 19 | E-001 | P1 | E | Marketdata/signals | Decide S1/S6 history/filter policy | Migration baseline must be known | B-003 | S1/S6 | Clarifies signal path | Candidate/filter tests pass |
| 20 | E-002 | P1 | E | Pause state | Runtime-validate pause persistence | E.2 code exists but runtime proof absent | F-002 helps risk state | All strategies | Reduces hidden pause state | Pause survives restart |
| 21 | E-003 | P1 | E | Rate limits | Separate health false-negative from real `-1003` | Avoid wrong root cause | RC-001 | S3/S5/S8 | Clarifies runtime cause | Real venue evidence collected |
| 22 | E-005 / ST-002 | P1 | E | Fill writer | Trace S5/S8 fill-to-live_trades | PnL/UI correctness before migration | F-002/F-003 | S5/S8/Elliot | Reduces writer ambiguity | Fill creates expected row |
| 23 | B-005 / DOC-002 | P1 | B/docs | Docs | Correct strategy/operator/architecture docs | Docs must match B.1 truth | B-001..B-004 | Developers/operators | Reduces stale docs | Docs cite current code |
| 24 | B-006 | P1 | B.2 | S6 migration | Migrate S6 first to composed services | First proof of Phase B simplification | RC/F/B/E gates | S6 | Should reduce mixin complexity | Validate + parity + one-day soak |
| 25 | B-007 | P1 | B.2/B.3 | Strategy migrations | Re-sequence and migrate remaining strategies | Depends on S6 proof | B-006, E/F blockers | Fleet | Reduces mixin chain progressively | Per-strategy parity/soak |
| 26 | BP-001 | P1 | B+ | CLI | Implement read-only lifecycle CLI | Safe B+ first step | RC-003, health model | CLI/monitoring | Clarifies status access | Output matches Docker/manager/runtime |
| 27 | BP-002 | P1 | B+ | CLI commands | Implement mutating lifecycle verbs | Only after command safety | F-003 | Whole fleet | Adds functionality; must stay explicit | Idempotency + runtime smoke |
| 28 | BP-003 / CR-001 | P2 | B+ | SDK helpers | Derive helpers from proven duplicated code | Avoid premature abstraction | B-006 | Future strategies | Complexity reduction only if net deletion | Helper removes more code than adds |
| 29 | BP-004 | P2 | B+ | Lint/deprecation | Add warnings and `NT004` | Only after v2 path exists | BP-003 | CI/all strategies | Prevents regression | Lint gate passes |
| 30 | BP-005 | P3 | B+ | Dev workflow | Add `ntv3 dev` | Not runtime-critical | BP-001, B-006 | Developer workflow | Adds functionality; must not affect live | Local smoke |
| 31 | F-007 | P2 | F | Security | Stage RLS/privilege/NOTIFY/API hardening | After correctness-critical DB work | F-004 | DB/API/strategies | Reduces exposure | Security tests |
| 32 | F-008 | P2 | F | Schema | Long-term schema constraints/types/pooling | Highest migration risk; later | F-005/F-006 | Whole system | Reduces data ambiguity | Migration/app tests |
| 33 | CR-003 | P1 | Cross | Writer ownership | Re-audit and constrain `live_trades` writers | After PnL/commands are stable | F-002/F-003/E-005 | DB/PnL/UI | Reduces duplicate write paths | Single-writer tests updated |
| 34 | DOC-003 | P3 | Docs | Phase F source | Mark PG audit canonical/committed or draft | Governance after F planning | F tasks | Docs | Reduces source ambiguity | Docs status explicit |

---

## 4. Dependency and Co-dependency Map

| Item | Direct Dependencies | Co-dependencies | Downstream Unblocked |
|---|---|---|---|
| DOC-001 | Existing Section 20 | G-001, DOC-002 | All execution governance |
| RC-001 | Docker image/compose | E-003, RC-005 | Runtime health trust, E.3 root-cause clarity |
| RC-002 / F-004a | Postgres migration files, tests | F-001/F-003/F-005/F-006/F-008 | All DB migration work |
| F-004b | Reports router, live_trades schema | UI/API tests | Reports correctness, docs |
| RC-003 | NS shared mixins, NT-V3 validator/tests | B-001/B-003/B-004/B-006 | Phase B migration ceremony |
| RC-004 | S4 strategy, NT cache, bridge actor, venue state | RC-005, ST-001 | S4 migration safety |
| RC-005 | Strategy health files, Docker health, manager/health-monitor | RC-004, BP-001 | Soak validation, status CLI |
| F-002 | Strategy configs, close log call sites, risk_state | E-002, ST-003 | Safe restarts, kill-switch correctness |
| F-001 | Bridge portfolio stats writer, manager risk/diagnostics, DB indexes | F-005/F-006 | UI/DB performance |
| F-003 | `nui_commands`, SDK client, manager command writers | BP-002, CR-003 | Mutating lifecycle CLI |
| B-003 | Validator, strategy YAMLs, gate registry | E-004 | Migration baseline clarity |
| E-005 | S5/S8 strategy IDs, fill handlers, bridge writer | F-002, CR-003 | Elliot migration readiness |
| B-006 | RC/F/B/E gates | BP-003/BP-004 | First composed-service proof |

---

## 5. Phase-by-Phase Execution Plan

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

### Phase B+

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| BP-001 | Read-only lifecycle CLI | Not started | Must use existing status sources; no command execution. |
| BP-002 | Mutating lifecycle CLI | Blocked | Requires F-003 command atomicity and idempotency. |
| BP-003 | SDK helpers | Blocked | Derive only from repeated code discovered during B-006. |
| BP-004 | Deprecation warnings/NT004 | Blocked | Only after v2 composed-service path exists. |
| BP-005 | `ntv3 dev` | Deferred | After CLI and first migration stable. |

### Phase E

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| E-001 | S1/S6 history/filter decision | Open | Decide policy before S1/S6 migration baselines. |
| E-002 | Pause persistence runtime proof | Code exists, runtime proof missing | Validate restart behavior after risk persistence work. |
| E-003 | Binance `-1003` vs sidecar health | Open | Fix sidecar false health first. |
| E-004 | Per-strategy gate truth table | Open | Build code+config truth before migrations. |
| E-005 | S5/S8 Elliot writer gap | Open | Trace fill path before Elliot migrations. |

### Phase F

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| F-001 | `portfolio_stats` upsert/index/retention | Open | P0 after migration drift is fixed. |
| F-002 | `pnl_usdt` and risk persistence | Open | P0 before restarts/migrations. |
| F-003 | Atomic/idempotent commands | Open | P0 before mutating lifecycle CLI. |
| F-004 | Reports endpoint + migration drift | Open | First F implementation item. |
| F-005 | Missing indexes | Open | After migration gate. |
| F-006 | Retention sweep | Open | After F-001/F-005 design is known. |
| F-007 | Security hardening | Open | After correctness-critical DB work. |
| F-008 | Schema hardening | Open | Split into small migrations; high-risk. |

### Phase G

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| G-001 | Mark Phase G missing/stale | Documentation done in Section 20 | Do not schedule any G implementation without a new signed source plan. |

---

## 6. System-Area Execution Plan

| System Area | Relevant Items | Execution Notes |
|---|---|---|
| Runtime/orchestration | RC-001, RC-006, RC-005, BP-001 | Fix false health and host provisioning before migrations. |
| Strategy loading/registration | RC-003, B-001, B-004, B-006/B-007 | CLI validation and parity are mandatory gates. |
| Nautilus strategies | RC-004, B-006/B-007, ST-001/ST-002/ST-003 | Prefer native Strategy/cache/order/event hooks. |
| Market data/indicators | E-001, E-003, F-005 | Decide history/filter policy and index marketdata queries. |
| Signal generation | E-004, B-003, B-006/B-007 | Gate truth table before strategy migration. |
| Risk/position sizing | F-002, ST-003, B-006/B-007 | Do not alter sizing without parity. |
| Orders/execution | RC-004, E-005, B-006/B-007 | Native NT events first; custom bridge only where UI/DB needs it. |
| Exchange synchronization | RC-004, E-003, RC-005 | Do not mask venue/internal divergence with health-only fixes. |
| Position tracking | E-005, CR-003, F-002 | Clarify writer ownership before migration. |
| PnL | F-002, F-001, E-005 | Non-null close PnL and bounded stats are mandatory. |
| Health/monitoring | RC-001, RC-005, BP-001 | Health must separate process, NT node, bridge, data, execution. |
| Logging/errors | RC-004, E-003, F-007 | Errors must promote to status where needed. |
| UI/API bridge | F-001, F-004, F-005, F-006 | Fix broken endpoint and DB pressure before relying on UI status. |
| Config/environment | B-002, B-003, E-004, F-002 | No-op/unwired config must be visible. |
| Docker/deployment | RC-001, RC-006, B-006/B-007 | Sequential restart and rollback only. |
| Tests | TV-001, TV-002, TV-003 | Red tests are gates, not advisory. |
| Documentation | DOC-001, DOC-002, DOC-003, G-001 | Docs update after each item, not at the end. |

---

## 7. Detailed Instruction for Each Item

Every item below must use this exact loop:

1. Pre-fix audit table.
2. Nautilus core cross-check table.
3. Adversarial pre-fix audit table.
4. Implementation instruction.
5. Testing plan.
6. Post-fix audit checklist.
7. Adversarial post-fix audit checklist.
8. TODO/redesign document update.

### Shared Post-Fix Audit Checklist Template

| Check | Status | Evidence |
|---|---|---|
| Code changed correctly | Pending | Fill with file/line refs. |
| Runtime path uses new code | Pending | Fill with runtime command/log/API evidence. |
| Old path removed or disabled | Pending | Fill with grep/test evidence. |
| No duplicate implementation remains | Pending | Fill with dependency search evidence. |
| Complexity reduced | Pending | Explain net deletion/simplification. |
| Correctness improved | Pending | Link original issue to test/runtime result. |
| Robustness improved | Pending | Show failure mode removed/reduced. |
| Tests passed | Pending | Paste command + result. |
| Logs confirm expected behavior | Pending | Paste log excerpt or state not applicable. |
| Documentation updated | Pending | Link Section 20/status update. |

### Shared Adversarial Post-Fix Checklist Template

| Adversarial Question | Result | Evidence | Follow-Up Required |
|---|---|---|---|
| Did this make the system simpler or more complex? | Pending |  |  |
| Did this make the runtime path clearer or more hidden? | Pending |  |  |
| Did this introduce another dependency? | Pending |  |  |
| Did this create another manager/wrapper/adapter? | Pending |  |  |
| Did this make debugging easier or harder? | Pending |  |  |
| Can this fail silently? | Pending |  |  |
| Can this create disagreement between strategy, execution, health, PnL, UI, or exchange state? | Pending |  |  |
| Are there remaining edge cases? | Pending |  |  |
| Are there untested paths? | Pending |  |  |

### RC-001 - Instrument-Provider Healthcheck

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-001 |
| Audit Finding Source | `NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`, Section 11 |
| Current Code Location | `docker-compose.yml:587-618`; `ops/instrument_provider/Dockerfile` |
| Current Runtime Path | Docker healthcheck calls sidecar `/health`; health-monitor reads container health. |
| Current Behavior | Compose healthcheck uses `curl`; runtime audit found container lacks `curl` while `/health` returns 200. |
| Expected Behavior | Healthcheck uses an installed binary or image includes `curl`; Docker health matches endpoint truth. |
| Complexity Problem | False health creates parallel truth: endpoint healthy, container unhealthy. |
| Correctness Problem | Monitoring misclassifies a working dependency. |
| Robustness Problem | Rollouts and E.3 rate-limit diagnosis can chase a false sidecar failure. |
| Evidence | Revalidated `docker-compose.yml:614-618`. |

#### 2. Nautilus Core Engine Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. Docker health for NT-V3 sidecar is outside Nautilus core. |
| Which Nautilus class/function/component is relevant? | None directly. Strategies consume instrument data after startup. |
| Is current NT-V3 code duplicating Nautilus behavior? | No; this is deployment health. |
| Can the wrapper be removed? | No wrapper; fix the direct healthcheck. |
| Can the code path be made more direct? | Yes, use a health command available in the container or install `curl`. |
| Is custom functionality truly required? | Yes, deployment healthcheck. |
| Final decision | Keep custom Docker health, make it truthful and minimal. |

#### 3. Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Installing `curl` increases image surface | Dockerfile change | Medium | Low | Prefer existing binary if available; otherwise document why `curl` is required for mTLS cert probe. |
| Simplifying to plaintext health breaks mTLS intent | Compose comments `:615-618` | Medium | High | Keep TLS cert validation. |
| Health passes but sidecar instrument endpoint fails | `/health` only validates process | Medium | Medium | Add optional runtime smoke for `/instruments` separately; do not overload healthcheck. |

#### 4. Implementation Instruction - RC-001

**Goal:** Make instrument-provider Docker health truthful without changing strategy behavior.

**Files to Inspect**
- `docker-compose.yml:587-618`
- `ops/instrument_provider/Dockerfile`
- `ops/instrument_provider` application health route

**Files to Modify**
- Either `ops/instrument_provider/Dockerfile` or `docker-compose.yml:614-618`

**Required Code Changes**
- Confirm what HTTP/TLS tools are present in the built image.
- If a suitable tool exists, replace `curl` with that tool while preserving CA/client cert validation.
- If not, install `curl` in the Dockerfile.
- Do not change `/health` response shape.

**Code to Remove**
- Remove only the broken `curl` dependency if replacing it.

**Code to Keep**
- Keep mTLS healthcheck cert usage.
- Keep `restart: unless-stopped`, network, and sidecar environment.

**Nautilus Core Alignment**
- Not Nautilus-owned. This augments deployment reliability around a sidecar used by Nautilus strategies.

**Complexity Impact**
- Reduces complexity by eliminating contradictory health sources.

**Correctness Impact**
- Docker health reflects actual endpoint availability.

**Robustness Impact**
- Prevents false outage classification during strategy rollout.

**Dependencies and Co-dependencies**
- Docker image build, sidecar cert mounts, health-monitor, E-003.

**Blast Radius**
- instrument-provider container, health-monitor, deployment docs. No strategy logic change.

**Rollback Plan**
- Revert Dockerfile/compose change and rebuild sidecar.

#### 5. Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Static | `docker compose config instrument-provider` | Validate compose syntax | Success | Compose edit invalid |
| Runtime smoke | `docker compose build instrument-provider && docker compose up -d instrument-provider` | Rebuild sidecar | Container starts | Image/health command broken |
| Health | `docker ps --filter name=nt-v3-instrument-provider` | Verify Docker health | `healthy` after interval | Health still false |
| Endpoint | `docker logs --tail 80 nt-v3-instrument-provider` | Verify `/health` access | 200 health logs | Endpoint unavailable |

### RC-002 / F-004a - Migration 36 Ledger and Init Count

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-002 / F-004a |
| Audit Finding Source | PG audit SCH-004; roadmap audit Section 11 |
| Current Code Location | `postgres/init/36_nui_commands_status_check.sql:1-38`; `tests/test_init_file_count.py:27` |
| Current Runtime Path | Postgres init/migration drift CI gates before DB changes. |
| Current Behavior | Migration 36 ends at `COMMIT;` without schema ledger row; expected count remains 37. |
| Expected Behavior | Migration file records itself and init-count test matches actual files. |
| Complexity Problem | Schema truth is split between file execution and ledger state. |
| Correctness Problem | Drift tests fail and cannot prove DB state. |
| Robustness Problem | Future migrations can be applied on an untrustworthy baseline. |
| Evidence | Revalidated exact lines with `nl`/`rg`. |

#### 2. Nautilus Core Engine Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. This is NT-V3 PostgreSQL schema governance. |
| Which Nautilus class/function/component is relevant? | None. |
| Is current NT-V3 code duplicating Nautilus behavior? | No. |
| Can the wrapper be removed? | No wrapper. |
| Can the code path be made more direct? | Yes, one migration ledger pattern across all migrations. |
| Is custom functionality truly required? | Yes, NT-V3 DB schema state. |
| Final decision | Keep migration ledger, repair drift directly. |

#### 3. Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Ledger row checksum expression differs from existing pattern | Existing migrations vary | Medium | Medium | Match established `schema_migrations` insert pattern exactly. |
| Live DB has stale renamed rows | PG audit `:273-286` | High | Medium | Separate on-disk fix from live ledger reconciliation; document operator step. |
| Updating count hides unintended extra init files | `EXPECTED_COUNT` gate | Low | Medium | Inspect file list before bump. |

#### 4. Implementation Instruction - RC-002 / F-004a

**Goal:** Restore migration trust before any Phase F database implementation.

**Files to Inspect**
- `postgres/init/36_nui_commands_status_check.sql:1-38`
- `postgres/init/*.sql`
- `tests/test_init_file_count.py:1-50`
- `tests/test_schema_migrations_drift.py`

**Files to Modify**
- `postgres/init/36_nui_commands_status_check.sql`
- `tests/test_init_file_count.py`
- Possibly docs/runbook for live ledger reconciliation

**Required Code Changes**
- Append the same `INSERT INTO schema_migrations(filename, checksum) ... ON CONFLICT DO NOTHING` pattern used by other migrations.
- Bump `EXPECTED_COUNT` only after confirming current init SQL count.
- Add or update test expectations for migration 36 ledger row.
- Document live DB remediation separately from code change.

**Code to Remove**
- None unless stale comments incorrectly describe A2.T3 count.

**Code to Keep**
- Keep the existing idempotent CHECK constraint body.

**Nautilus Core Alignment**
- Not Nautilus-owned. This is NT-V3 persistence governance.

**Complexity Impact**
- Reduces schema-state ambiguity.

**Correctness Impact**
- Makes migration gates trustworthy.

**Robustness Impact**
- Prevents future DB changes from stacking on a broken baseline.

**Dependencies and Co-dependencies**
- F-001/F-003/F-005/F-006/F-008 all depend on this.

**Blast Radius**
- Postgres init, CI, deployment runbooks. No strategy behavior change.

**Rollback Plan**
- Revert migration/test changes; do not alter live ledger until tested.

#### 5. Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Unit/CI | `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_schema_migrations_drift.py tests/test_init_file_count.py` | Validate migration gates | Pass | DB schema governance still broken |
| Static | `rg -n "36_nui_commands_status_check.sql|schema_migrations" postgres/init/36_nui_commands_status_check.sql` | Confirm ledger insert | Row present | Migration still untracked |

### F-004b - Reports Endpoint Schema Drift

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | F-004b |
| Audit Finding Source | PG audit SCH-003 |
| Current Code Location | `nui/manager/routers/reports.py:229` |
| Current Runtime Path | Manager `/reports/positions` API queries `live_trades`. |
| Current Behavior | Query orders by `opened_at`, a non-existent `live_trades` column per PG audit. |
| Expected Behavior | Query orders by existing `entry_ts`. |
| Complexity Problem | API assumes stale schema vocabulary. |
| Correctness Problem | Endpoint returns 500. |
| Robustness Problem | UI/report consumers lose position visibility. |
| Evidence | Revalidated `reports.py:229`. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. This is UI/reporting over NT-V3 DB. |
| Relevant Nautilus component | None directly; data originates from strategy/order events. |
| Is NT-V3 duplicating Nautilus behavior? | Reporting duplicates visibility, not execution. It remains custom. |
| Can wrapper be removed? | No; manager API is custom UI bridge. |
| Can code path be made more direct? | Yes, use current `live_trades.entry_ts`. |
| Is custom functionality required? | Yes for UI/reporting. |
| Final decision | Minimal schema-name fix plus regression test. |

#### Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Other reports still use stale columns | One confirmed line | Medium | Medium | Search reports/router code for `opened_at`. |
| Sorting changes behavior | `entry_ts` is intended entry timestamp | Low | Low | Confirm API expected newest positions first. |

#### Implementation Instruction - F-004b

Modify `nui/manager/routers/reports.py:229` to use `entry_ts`. Add or update a reports endpoint test that builds a row with `entry_ts` and asserts the endpoint/query does not reference `opened_at`. Keep route shape unchanged. Roll back by reverting the one-line query change.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Static regression | New test in manager reports tests | Ensure no `opened_at` in positions query | Pass | Stale schema remains |
| API smoke | `/reports/positions` against test DB | Endpoint works | 200 | Query still broken |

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

### RC-004 / ST-001 - S4 Ralli Reconciliation and Health

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-004 / ST-001 |
| Audit Finding Source | Runtime audit S4 logs and roadmap audit |
| Current Code Location | `RalliV1_NT.py:75-80`, `:178-179`, `:444-473`, `:482-487`, `:883`; bridge actor reconciliation paths |
| Current Runtime Path | Nautilus TradingNode -> S4 strategy callbacks -> bridge/reconcile -> health file/Docker. |
| Current Behavior | Runtime audit saw malformed JSON, failed execution reconciliation, cached flat vs venue qty 578, inferred fill/open, missing health file. |
| Expected Behavior | S4 cached state, venue state, DB state, and health agree or fail loudly. |
| Complexity Problem | Strategy health, NT cache, bridge recon, and Docker health are separate truth sources. |
| Correctness Problem | Position state divergence can affect entries/exits and PnL. |
| Robustness Problem | Strategy can be active but reported unhealthy or unreconciled. |
| Evidence | Revalidated code locations; runtime evidence from audit memory. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | Nautilus provides cache positions, execution events, order/position state, and strategy lifecycle hooks; it does not own NT-V3 DB/UI reconciliation. |
| Relevant Nautilus component | `Strategy.cache`, order/position events, `ExecutionEngine`, `OrderFilled`, `PositionOpened/Closed`, `on_start`, `on_event`. |
| Is current NT-V3 code duplicating Nautilus behavior? | Potentially. Custom reconciliation and inferred fill/open may duplicate or override native execution state. |
| Can wrapper be removed? | Not before root cause; first trace where custom recon diverges from Nautilus cache. |
| Can code path be made more direct? | Yes, prefer reading Nautilus cache/event state directly and only write DB/UI projection after state is known. |
| Is custom functionality required? | Yes for DB/UI projection and operator reconciliation commands. |
| Final decision | Audit and test before any code change; do not add a new recon wrapper. |

#### Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Fix masks venue/internal divergence | Existing inferred fill/open | Medium | Critical | Require explicit mismatch state in health/logs. |
| Changing reconciliation changes live trading behavior | S4 has live venue position evidence | Medium | Critical | Stop or isolate S4 before applying behavior change; manual operator checkpoint. |
| New health model hides the original error | Health file missing | Medium | High | Health must include reconciliation status and error detail. |

#### Implementation Instruction - RC-004

Do not begin by editing entry/exit logic. First create a reproduction around the malformed JSON or cached-flat/venue-open mismatch. Inspect the persisted execution-state source, bridge recon-adopt code, S4 `on_order_filled`, and Nautilus cache state. Add a health field for reconciliation error if missing. Only after reproduction, make the smallest fix that prevents invalid adoption/inference or surfaces a blocking health state.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| New regression | S4 reconciliation malformed-payload test | Reproduce JSON decode path | Fails before fix, passes after | Root cause not captured |
| New regression | S4 cached-flat/venue-open mismatch test | Prevent unsafe silent adoption | Explicit health/error state | Divergence still hidden |
| Runtime soak | Sequential S4 restart/soak after operator approval | Validate live path | No recon errors; health present | S4 still unsafe |

### RC-005 / CR-002 - Structured Health Model

#### Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-005 / CR-002 |
| Audit Finding Source | Runtime audit and roadmap audit |
| Current Code Location | Per-strategy `_HEALTH_FILE`, e.g. S2 `:81`, S3 `:59`, S4 `:75-80`, S8 `:72`; Docker health checks; health-monitor |
| Current Runtime Path | Strategy writes temp file on bar/heartbeat; Docker checks file; manager/health-monitor also infer state. |
| Current Behavior | Multiple health paths disagree. |
| Expected Behavior | Health reports separate process, NT node, bridge, data freshness, and execution/reconciliation status. |
| Complexity Problem | Parallel health truths create black-box diagnosis. |
| Correctness Problem | Soak validation cannot prove strategy safety. |
| Robustness Problem | Strategies can silently fail or falsely fail health. |
| Evidence | Revalidated health file code; runtime audit unhealthy containers. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | Nautilus exposes lifecycle/events/cache but not Docker/manager health aggregation. |
| Relevant Nautilus component | `on_start`, `on_stop`, `on_bar`, cache/event callbacks. |
| Is current NT-V3 code duplicating Nautilus behavior? | Health file partially duplicates lifecycle/bar activity but loses detail. |
| Can wrapper be removed? | Health-file-only path should be replaced or downgraded to one signal. |
| Can code path be made more direct? | Yes, health states should map directly to lifecycle, last data, bridge, and execution status. |
| Is custom functionality required? | Yes for Docker/UI health, but minimal and explicit. |
| Final decision | Add structured health as an explicit data contract, not another opaque manager. |

#### Implementation Instruction - RC-005

Design the health state schema first. Required fields: process alive, NT node started, last bar timestamp by subscribed timeframe, bridge connected, command poll status, DB writer status, reconciliation status, last critical error. Modify one strategy health path first, then generalize only if duplicated. Update Docker health to read a clear state. Do not remove old health files until the new path is validated.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Unit | Health-state serialization test | Schema stable | Pass | UI/Docker cannot rely on fields |
| Strategy smoke | One strategy writes all fields | Prove source wiring | Fields present | Hidden path remains |
| Runtime | Docker + manager + logs compare | Truth agreement | Same status | Health still split |

### RC-006 - Data-Updater Host Directory Provisioning

Pre-fix audit: current evidence is working-tree-only at `scripts/setup-host-dirs.sh:58`, `tests/test_setup_host_dirs.py:17`, and `docs/sys_docs/ARCHITECTURE.md:648`. This is deployment custom code, not Nautilus core. Inspect current dirty changes before editing; do not overwrite user changes. The fix should create/own `./logs/binance-data-updater` with the manager UID/GID and preserve existing setup semantics. Test with `tests/test_setup_host_dirs.py` and a data-updater container/log smoke. Rollback by reverting setup script/test/doc.

### F-001 - `portfolio_stats` Upsert, Index, and Retention

Pre-fix audit: `nui_bridge_actor.py:5538-5576` still plain-inserts portfolio stats; `diagnostics.py:431-449` and `risk.py:240-301` still use latest-value `DISTINCT ON` query shapes; PG audit `:65-110` confirms live CPU/disk impact.

Nautilus cross-check: Nautilus does not own UI portfolio stats. Custom DB projection remains required, but it should be an explicit latest-value projection, not unbounded history hidden behind the bridge actor.

Implementation instruction: add a migration with concurrent indexes suitable for the three query shapes; convert `_insert_portfolio_stat` and `_insert_portfolio_stats_batch` to upsert against the selected unique key; add retention only if historical stats remain. Do not change strategy trading behavior. Add writer tests and query-plan tests. Runtime validation must prove bounded row growth and lower query latency. Rollback: disable upsert change, drop new indexes if needed, restore insert path from backup.

### F-002 / ST-003 - PnL and Risk-State Persistence

Pre-fix audit: PG audit `:17-18` reports `pnl_usdt` NULL and false risk persistence; S11 config evidence includes `ns4dca_ctl_nt_config.yaml:288` and `ns4dca_ctl_nt_futures_config.yaml:59`; strategy code has persistence branches such as `Newstrategy4dcaCTL_NT_Futures.py:691`, `:1126`, `:1419`, `:1442`.

Nautilus cross-check: Nautilus can expose account/position state, but NT-V3 kill-switch persistence and `live_trades.pnl_usdt` are custom safety projections. Keep custom code, but make it direct and testable.

Implementation instruction: audit all `log_trade_close()` and close writer call sites for missing `pnl_abs`; set risk persistence true in configs sequentially with operator approval; add restart persistence test and close PnL test. Do not alter strategy sizing or exits. Rollback one strategy config at a time and restore risk_state row if needed.

### F-003 / BP-002 - Atomic and Idempotent Commands

Pre-fix audit: `nui/sdk/client.py:1290-1309` selects pending commands then updates rows without `status='pending'` guard or row lock; manager command queries/updates exist in `nui/manager/commands.py:55-66`, `:332`, `:431`, `:463`; bridge command updates exist in `nui_bridge_actor.py:4756`, `:5103`, `:5120`.

Nautilus cross-check: Nautilus does not own NT-V3 operator command persistence. Custom command bus remains required, but lifecycle commands must map explicitly to Nautilus strategy actions and not duplicate execution state.

Implementation instruction: write a failing duplicate-consumer test first. Replace select-then-update with transactional claim semantics. In PostgreSQL, prefer `SELECT ... FOR UPDATE SKIP LOCKED` or atomic `UPDATE ... WHERE status='pending' RETURNING`. If SQLite compatibility is required in tests, implement equivalent guarded update behavior without hiding DB differences. Add `op_id` uniqueness only with an idempotency test and migration. Block BP-002 until this passes.

### F-005 - Missing Concurrent Indexes

Pre-fix audit: PG audit lines `:292-361`, `:365-379`, `:985-999` identify missing indexes for `nui_commands`, `equity_snapshots`, `candles`, `funding_rates`, and `live_trades`. Revalidate each query shape before implementation with `rg` and, if safe, `EXPLAIN`.

Nautilus cross-check: DB indexes are NT-V3 persistence concerns, not Nautilus core.

Implementation instruction: after F-004, add migrations using `CREATE INDEX CONCURRENTLY` where live DB requires it. Do not bundle all high-risk schema constraints with index-only changes. Tests must verify SQL files, migration ledger rows, and query plan usage where available.

### F-006 - Retention Sweep

Pre-fix audit: PG audit says `nui_commands`, `equity_snapshots`, `strategy_events`, notification/audit/component logs lack retention. Revalidate current scripts (`scripts/hot-tier-trim.sh`, `postgres/init/32_retention_policy.sql`) before modifying.

Nautilus cross-check: Not Nautilus-owned.

Implementation instruction: add explicit retention jobs/windows per table, with conservative defaults and operator-configured periods. Never delete open trades or active command rows. Tests must seed old/new rows and prove only eligible rows are pruned.

### F-007 - DB Security Hardening

Pre-fix audit: PG audit `:52-57` covers RLS, NOTIFY payload sensitivity, privileges, raw exception leakage, audit hash chain. Revalidate each file before implementation.

Nautilus cross-check: Security around NT-V3 DB/API is custom; Nautilus does not solve cross-strategy DB exposure.

Implementation instruction: split into separate PRs: API exception sanitization, NOTIFY payload reduction, privilege scope, RLS, audit hash-chain fix. Operator decision required for RLS rollout. Tests must prove no cross-strategy leakage and no live write breakage.

### F-008 - Long-Term Schema Hardening

Pre-fix audit: PG audit `:45-49` covers financial `NUMERIC`, FK constraints, CHECK constraints, uniqueness, pooling. These are high-risk migrations.

Implementation instruction: do not start until F-004/F-005/F-006 are green. Split by table/constraint family. Each migration needs rollback, test data, and live write compatibility validation.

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

### BP-001 - Read-Only Lifecycle CLI

Nautilus cross-check: Read-only CLI should not call strategy methods directly. It should read existing manager/Docker/runtime status. Avoid a new lifecycle manager.

Implementation instruction: add `status` and `logs` first after RC-003 and health model. Tests compare CLI output to known manager/Docker fixtures.

### BP-002 - Mutating Lifecycle CLI

Blocked by F-003. After command bus is atomic, implement one mutating verb at a time. Each verb must write an idempotent command row with `op_id`, show status, and validate execution exactly once. `force-exit` requires extra Nautilus/order-state validation and operator checkpoint.

### BP-003 / CR-001 - SDK Helpers

Blocked by B-006. Helpers must be extracted from repeated code found during S6 migration. The acceptance rule is net deletion plus clearer call path. Reject helpers that simply wrap one function call or hide Nautilus semantics.

### BP-004 - Deprecation Warnings and `NT004`

Blocked by v2 path. Add warnings to old mixin imports and CI lint preventing new imports only after a replacement exists. Existing live code must still run until migrations complete.

### BP-005 - `ntv3 dev`

Deferred. Build only after CLI status/logs and one migrated strategy are stable. It must use a synthetic feed or Nautilus-supported local backtest/development path, not live services.

### E-001 - S1/S6 History and Filter Policy

Nautilus cross-check: Nautilus data catalog/backtest can help validate history requirements, but the policy is strategy-specific. Revalidate current candles depth and S1/S6 config/code. Pick one: backfill, relax, or hybrid. Any relax is a behavioral change and requires disclosure plus parity/backtest comparison.

### E-002 - Pause Persistence Runtime Validation

Pre-fix audit: E.2 code exists in `nui/sdk/client.py:490`, `:716` per audit. Validate restart behavior with a demo strategy after F-002 risk persistence is understood. Do not conflate pause state with risk halt state.

### E-003 - Binance `-1003` vs Health

After RC-001, collect fresh logs for S3/S5/S8 and sidecar. If `-1003` remains, decide operator-side network/key/proxy/limit plan. Do not solve with another retry wrapper until the actual egress/rate source is proven.

### E-005 / ST-002 - Elliot Fill-to-`live_trades` Writer Gap

Nautilus cross-check: Start from native `OrderFilled` and strategy ID/event fields. Trace from S5/S8 fill callback to bridge/writer `record_open` and `live_trades`. Do not add a second writer. Add fill-to-row regression and strategy-id uniqueness proof.

### CR-003 - `live_trades` Writer Ownership

Pre-fix audit evidence: `pg_trade_writer.py`, `pg_healer.py`, manager `trades.py`, and manager `admin.py` all mutate `live_trades`; tests allow exceptions. After F-002/F-003/E-005, re-audit writers and mark canonical writer plus constrained admin/healer exceptions. Update tests to prevent new uncontrolled writers.

### DOC-003 - Phase F Audit Canonical Status

Document whether `postgres/audits/PG_AUDIT_01_2026-06-07.md` is committed canonical evidence or working-tree draft. Do this before Phase F signoff.

---

## 8. Testing and Runtime Validation Matrix

| ID | Existing Tests to Run | New Tests to Add | Runtime Validation |
|---|---|---|---|
| RC-001 | Compose config validation | Optional sidecar health command test | Docker health + `/health` 200 |
| RC-002/F-004 | `test_schema_migrations_drift.py`, `test_init_file_count.py` | Migration 36 ledger assertion if absent | Fresh init/live ledger check |
| F-004b | Reports tests if present | `/reports/positions` regression | API returns 200 |
| RC-003 | `test_ntv3_cli_validate.py`, `test_ntv3_cli_deploy.py` | All-alias validate smoke | Direct CLI validate all aliases |
| RC-004 | S4 tests | Reconciliation mismatch/malformed payload tests | S4 soak no mismatch |
| RC-005 | Health tests if present | Structured health serialization + strategy smoke | Docker/UI/log health agree |
| F-001 | Migration tests | Writer upsert + query plan tests | Row growth bounded, latency down |
| F-002 | Risk/PnL tests | Close PnL non-null + restart persistence | Halt/HWM survives restart |
| F-003 | Command tests | Duplicate consumer/idempotency tests | Duplicate consumers execute once |
| F-005 | Migration tests | Query plan/index existence tests | Query plans use indexes |
| F-006 | Retention tests | Old/new row pruning tests | Retention job prunes eligible rows |
| B-003/E-004 | CLI validate tests | Config key -> code gate truth tests | Fleet validation reports no hidden gates |
| B-004 | Parity harness tests | Artifact verification test | Demo parity artifact produced |
| B-006/B-007 | CLI + parity + strategy unit tests | Per-strategy migration regression | One-day v1/v2 soak |
| BP-001 | CLI tests | Status/logs output fixture tests | CLI matches manager/Docker |
| BP-002 | Command tests | Per-verb idempotency tests | Mutating command executes once |
| BP-003/BP-004 | Lint/unit tests | Helper behavior and import lint tests | Existing live code still runs |

---

## 9. Post-Fix Audit Checklist

Use the shared checklist in Section 7 after each item. Minimum evidence required before moving on:

- File/line diff evidence.
- Search evidence showing old broken path removed or disabled.
- Test command and result.
- Runtime validation command/log/API evidence, or explicit "not applicable" with reason.
- Documentation status update.
- Dependency list updated if the fix changes downstream order.

---

## 10. Post-Fix Adversarial Audit Checklist

Use the shared adversarial checklist in Section 7 after each item. The item is not complete if the answer to any of these is unresolved:

- The fix introduced a new wrapper/manager/adapter without deleting more complexity.
- Runtime path became harder to trace.
- Health, PnL, UI, execution, or exchange state can now disagree silently.
- A test passes while the live path is not wired.
- Documentation says complete without runtime proof.
- The fix conflicts with Phase B, B+, E, F, or G status.

---

## 11. TODO Document Update Instructions

After each item completes:

1. Update `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:1816-1898`.
2. Add a completion row or status note with:
   - TODO ID
   - Previous status
   - Change made
   - Complexity result
   - Nautilus core alignment
   - Tests passed
   - Runtime validation
   - New status
   - Remaining follow-up
3. Update the relevant audit/memory file:
   - `docs/sys_docs/_audit/NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_MEMORY_2026_06_10.md`
   - `docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md` if the finding status changes materially
4. Update subsystem docs only when code/runtime evidence exists.
5. Do not mark done if validation is code-only and the item requires runtime proof.

Completion table template:

| TODO ID | Previous Status | Change Made | Complexity Result | Nautilus Core Alignment | Tests Passed | Runtime Validation | New Status | Remaining Follow-Up |
|---|---|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |  |  |

---

## 12. Rollback and Safety Plan

| Change Type | Rollback Plan | Safety Notes |
|---|---|---|
| Docker health/deploy | Revert compose/Dockerfile, rebuild affected service only | No fleet restart unless required. |
| Postgres migration | Ship rollback SQL where schema changes are non-trivial; backup before live apply | Use `CREATE INDEX CONCURRENTLY` for live indexes. |
| Command bus | Feature flag old claim path only for emergency; preserve command rows | Do not enable mutating CLI until proven. |
| Strategy config | Sequential per-strategy revert; preserve previous YAML | No parallel restarts. |
| Strategy code migration | Keep v1 running; deploy v2 side-by-side; use `--legacy-on` rollback | One-day soak before cutover. |
| UI/API | Revert route/query change; keep API shape stable | Add regression before live change. |
| Docs | Revert doc section only | Docs must not claim runtime success early. |

---

## 13. Final Development Roadmap

### Milestone 1 - Restore Truthful Gates

- Complete DOC-001/G-001 verification.
- Complete RC-001, RC-002/F-004a, F-004b, RC-003, RC-006.
- Gate: Docker sidecar health truthful, migration tests green, reports endpoint fixed, CLI validation green.

### Milestone 2 - Stabilize Runtime Safety

- Complete RC-004/ST-001 and RC-005/CR-002.
- Complete F-002, F-001, F-003.
- Gate: S4 safe or carved out, structured health works, PnL/risk persistence correct, commands atomic.

### Milestone 3 - Remove Database Pressure and Ambiguity

- Complete F-005, F-006.
- Stage F-007/F-008 only after operator/security decisions.
- Gate: target query plans use indexes, retention jobs tested, no live DB pressure blocking migrations.

### Milestone 4 - Prove Phase B.1

- Complete B-001 through B-005, B-003/E-004, B-004/TV-003.
- Gate: Settings path proof, no-op config validation, parity artifact, docs accurate.

### Milestone 5 - First Strategy Migration

- Complete E-001/E-002/E-003/E-005 as needed for baselines.
- Complete B-006 for S6 only.
- Gate: S6 v2 validates, matches parity, and soaks one day beside v1.

### Milestone 6 - Fleet Migration and B+ Start

- Complete B-007 per strategy with explicit blockers.
- Complete BP-001.
- Complete BP-002 only after F-003 proof.
- Complete BP-003/BP-004 only after composed-service duplication is proven.
- Defer BP-005 until this milestone is stable.

Final rule: do not proceed to the next item or milestone unless the current item has completed all eight gates: pre-fix audit, Nautilus core cross-check, adversarial pre-fix audit, implementation, tests, post-fix audit, adversarial post-fix audit, and documentation update.



---

# PART 4 — CARRIED VERBATIM: Original 2026-05-20 Canonical Plan (full phase A→G specs, LD ledger, KPIs, appendices)

> Source: `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`. Unmodified. Its §20 corrected roadmap and phase specs remain valid reference; the active layer above overrides on conflict.

# NT-V3 Complexity Redesign Plan — A → B → B+ → D (Phase C Deferred)

**Date:** 2026-05-20 (original) · **2026-06-04 revision:** reclassified the B.0 safety-first-boot endeavour as **Phase D** (see banner below).
**Author:** Integration of 11-round Q&A + verified audit + lifecycle complexity analysis + endpoint analysis + plan audit
**Status:** AUTHORITATIVE. This is the canonical execution plan. Supersedes `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md` (which committed to full A→B→C; deferred per `lifecycle_complexity_2026_05_20/08_phase_b_endpoint_analysis.md`).
**Engineering capacity assumption:** 1 FTE shared with live ops (~30–50% calendar stretch on all dev-day estimates)
**Plan envelope:** A → B → B+ → D (~110 dev-days for A/B/B+ + Phase D estimated separately in §7).
**Phase C status:** DEFERRED indefinitely — see §8 for trigger conditions to revisit.
**Phase D status:** Safety-first strategy boot. Originally inserted as B.0 (design memo + B.0.1 shared module shipped 2026-06-02; B.0.2.S6 deadlocked production 2026-06-02; reverted via NS PR #20). Per operator decision 2026-06-04, the research + rewrite + per-strategy migrations are reclassified into a separate **Phase D** that follows Phase B+. The phase ordering is now A → B → B+ → D. See §7 for Phase D scope + ordering rationale.
**Pre-execution improvements:** Apply IMP-1, IMP-2, IMP-3 from `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §1` BEFORE Week 1 kickoff (~6 dev-days; lifts plan-wide execution readiness from 73 → ~80).

---

## 2026-06-04 plan reorganisation (READ FIRST)

Two structural changes to the original A → B → B+ plan, ratified by the operator on 2026-06-04:

1. **B.0 safety-first-boot reclassified as Phase D.** Originally inserted between Phase A sign-off and Phase B as B.0 (research memo PR #37; shared module B.0.1 PR #16; per-strategy migration B.0.2.S6 PR #18 → revert PR #20). Phase D is now the FINAL phase: A → B → B+ → D. Rationale: B.2/B.3 composition collapse + B+ ergonomics are the higher-leverage items and should not be gated behind the B.0 rewrite. B.0.1's shared module remains on main as best-effort (the 5 named post-mortem fixes accumulate as a Phase D backlog). No per-strategy B.0.2 migrations until Phase D.

2. **B.2 composition collapse no longer transitively gated on per-strategy safety-first-boot migrations.** The original LD-21 ordering was an authorial preference, not a correctness requirement. Composition mechanics are independent of safety-first-boot. B.2/B.3 ship against the current per-strategy boot path; the safety-first-boot retrofits apply later in Phase D.

Sub-task naming preserves historical IDs (B.0, B.0.1, B.0.2.S*, etc.) for git-history continuity; the WORK belongs to Phase D from 2026-06-04 onward.

---

## 2026-06-06 plan update (READ FIRST) — Phase E added as parallel workstream

One structural addition to the A → B → B+ → D plan, ratified by the operator on 2026-06-06:

**Phase E — Chronic Zero-Trades Resolution.** New parallel workstream resolving a 4-layer root-cause stack discovered during P7-K session 4 (2026-06-06): 6 of 10 fleet strategies (S6 ATV11, S1V1C, S1V1_2, S2 ZVWAP, S7 VisionDonchand, S8 Elliot 5m) have never produced a live trade since first deployment. Investigation revealed not a single bug but the 4-layer stack of PG `candles` history depth (~6 months vs strategy filters requiring 12 months), in-memory `_paused` flag from kill_switch_daemon with no persistence, fleet-wide Binance `-1003` rate-limit on shared IP, and per-strategy gates (S8 G1 BTC-bull, S6 calibration thresholds, etc.).

Phase E is sequenced as a **parallel workstream** — independent of A/B/B+/D and of Tracks 1 (P7-*) + 2 (per-strategy adversarial audits). No gating dependencies in either direction. See §7.6 below for the sub-phase breakdown + memory `project_phase_e_chronic_zero_trades.md` for the canonical Phase E doc.

Updated phase view: A (signed off) → B (in flight) → B+ (gated on B) → D (gated on B+); Phase E + Track 1 + Track 2 all parallel.

---

## 2026-06-08 GitHub audit reconciliation (READ FIRST)

Audit scope: this file is `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`. On the current branch ancestry it was added by commit `8dcbae92e2f9273dcd1253f62818c4dbcdbe8f7e` (`feat: Phase A.1+A.2 redesign closure + ops hardening (25 commits, 223 files) (#5)`, 2026-05-30 22:07:22 +0400). The user-provided discovery command with `--follow` and multiple pathspecs fails because Git requires exactly one pathspec for `--follow`; this audit used the same intent by resolving the exact file path first and then following that path.

Full post-creation diff artifacts were generated for all 37 local commits in `8dcbae92..HEAD` under `/tmp/complexity_full_diffs/<commit>.diff` and `/tmp/complexity_full_diffs/<commit>.stat` (27,999 total diff lines). After a 2026-06-09 `git fetch --prune origin`, GitHub `origin/main` contains 36 of those commits through `072d846`; `77408b0` is single-parent local branch evidence only and is not on any refreshed remote-tracking branch. The companion audit log is `docs/COMPLEXITY_AUDIT_LOG.md`.

Re-audit notes from 2026-06-09:

- `git rev-list --count --merges 8dcbae92..HEAD` returns `0`; every audited NT-V3 commit is single-parent. PR numbers in commit subjects are GitHub PR references, not merge commits.
- Three hashes mentioned in original plan prose are external to this NT-V3 repository and cannot be verified from this repo alone: `298b8cf`, `4197a30`, and `9bea785`.
- Automated `file:line` validation found the new audit evidence resolves, while some original forward-looking plan citations are now stale by implementation or sample-only by design (for example old `nui/manager/manager.py:2852` and sample `strategies/S12/...` paths). Those stale original citations are not used as DONE evidence in this audit table.

Status rules used below:

- `[DONE]` means committed code or committed documentation evidence exists. Uncommitted working-tree edits do not count as done.
- `[PARTIAL]` means some committed evidence exists but the exact plan item is incomplete, superseded, operator-gated, or partly only in the working tree.
- `[REMAINING]` means no committed implementation evidence was found in the audited range/current committed code.
- `[EXTERNAL]` means the change shipped in parallel to the complexity redesign and is documented by another design/audit/runbook file. These changes are listed in §19.

| Item | Audit status |
|---|---|
| W1.T1 `forbid_unknown_fields=True` | `[DONE — commit: 8dcbae92]` Evidence: `tests/test_forbid_unknown_fields_coverage.py:95` validates fleet coverage; `tests/test_forbid_unknown_fields_coverage.py:109` requires the live gate. |
| W1.T2 setup-host-dirs autodiscovery + chown | `[PARTIAL — commits: 7610f8f, local-only 77408b0]` Strategy-overlay autodiscovery is committed in `7610f8f` via `scripts/setup-host-dirs.sh:76` and `scripts/setup-host-dirs.sh:82`. The data-updater crash-loop mitigation has committed best-effort logging in local-only `77408b0` via `ops/binance-data-updater/scripts/binance_data_refresh_loop.sh:36` and `ops/binance-data-updater/scripts/binance_data_refresh_loop.sh:49`, but the host-dir provisioning fix is still working-tree-only at `scripts/setup-host-dirs.sh:58` and `tests/test_setup_host_dirs.py:17`; under the audit rules it remains partial until committed and pushed/merged. |
| W1.T3 telegram-relay metadata reroute | `[DONE — commit: 8dcbae92]` Evidence: metadata/schema reroute gates are represented by `tests/test_telegram_strategy_config_nonsparse.py` and migration evidence in `postgres/init/39_aud009_backfill_strategy_config_metadata.sql`; Phase A digest records the item as part of Phase A closeout. |
| A1.T4 strategy_id agreement gate | `[DONE — commit: 8dcbae92]` Evidence: `tests/test_w_strategy_id_agreement.py:55` and `tests/test_w_strategy_id_agreement.py:62` enforce agreement. |
| A1.T5 GATE_REGISTRY uniformity gate | `[DONE — commit: 8dcbae92]` Evidence: `tests/test_w_gate_registry_uniformity.py:71`, `tests/test_w_gate_registry_uniformity.py:80`, and `tests/test_w_gate_registry_uniformity.py:94` enforce the registry/YAML relationship. |
| A1.T6 mixin MRO + signature snapshot gate | `[DONE — commit: 8dcbae92]` Evidence: `tests/test_mixin_mro_canonical.py:83`, `tests/test_mixin_mro_canonical.py:125`, `tests/test_shared_mixin_signatures.py:74`, and `tests/test_shared_mixin_signatures.py:107`. |
| A1.T7 `forbid_unknown_fields` CI gate | `[DONE — commit: 8dcbae92]` Evidence: `tests/test_forbid_unknown_fields_coverage.py:95` and `tests/test_forbid_unknown_fields_coverage.py:109`. |
| A1.T8 KPI instrumentation | `[DONE — commit: 8dcbae92 + b41102b]` Evidence: KPI scripts live under `scripts/kpi/`; KPI-D baseline digest shipped in `b41102b` and is documented at `docs/digests/digest_2026_05_30.md`. |
| A2.T1 orphan tree deletion | `[DONE — commit: 8dcbae92]` Evidence: `tests/test_no_orphan_imports.py:57` and `tests/test_no_orphan_imports.py:84` enforce no orphan imports. |
| A2.T2 canonical DSN resolver | `[DONE — commit: 8dcbae92]` Evidence: `nui/sdk/dsn.py:56`, `nui/sdk/dsn.py:67`, `nui/sdk/dsn.py:95`, `tests/test_dsn_resolver.py:80`, and `tests/test_dsn_resolver_drift.py:39`. |
| A2.T3 Alembic + ledger | `[PARTIAL — commit: 8dcbae92]` Evidence: `nui/manager/db.py:237` implements the boot assertion and `tests/test_schema_migrations_drift.py:67` gates drift. Gap: later PostgreSQL audit finds migration 36 missing a ledger row at `postgres/audits/PG_AUDIT_01_2026-06-07.md:271`, so the original ledger goal is not fully closed. |
| A3.T1 manager carve into routers | `[DONE — commits: 5ab35fe, 39c1fc4, 27849d2, e4aaa42]` Evidence: router includes in `nui/manager/manager.py:655`, `nui/manager/manager.py:665`, `nui/manager/manager.py:675`, `nui/manager/manager.py:685`, `nui/manager/manager.py:700`, `nui/manager/manager.py:711`, and `nui/manager/manager.py:723`; router tests at `tests/test_a3_t1_7_chunks_2_5_router_carves.py:108` and `tests/test_a3_t1_7_chunks_2_5_router_carves.py:171`. |
| A3.T2 single-writer enforcement | `[PARTIAL — commits: 4d768be, e8dc535, 5ce51ff]` Evidence: operator allowlist is locked by `tests/test_a3_t2_3_operator_marker_lock.py:53` and `tests/test_a3_t2_3_operator_marker_lock.py:102`; durable commands now target `nui_commands` via `nui/manager/commands.py:231` and `nui/manager/commands.py:304`, with regression coverage at `tests/test_enqueue_durable_command_nui_commands.py:98`. Gap: broader Phase B/Phase F audits still identify `nui_commands` concurrency/index/retention work, so this is not a full final-state single-writer closure. |
| A3.T3 silent ImportError lint sweep | `[PARTIAL — commit: 8dcbae92, prior evidence: 76d700f/253eb42/340d1f7]` Evidence: committed gate at `tests/test_no_silent_import_error.py:1`, `tests/test_no_silent_import_error.py:56`, and `tests/test_no_silent_import_error.py:74`. Gap: the gate explicitly does not enforce the plan's `<=5` target at `tests/test_no_silent_import_error.py:13`, so the lint gate is done but the reduction target remains unverified. |
| A3.T4 dead `force_exit` handler removal + architecture rewrite | `[DONE — prior commit: 327c1f3, current evidence committed by 8dcbae92]` Evidence: command-flow architecture was rewritten before this file's creation and is preserved by the Phase A digest at `docs/digests/digest_2026_06_01_phase_A_done.md:84`. |
| A4.T1 V2 dashboard deletion | `[DONE — commit: 8dcbae92]` Evidence: V2-removal gate is present at `tests/test_a4_t1_v2_dashboard_removed.py:74`; no `/v2` route is present in the current committed router surface. |
| A4.T2 instrument-provider sidecar | `[DONE — commits: fdafc36, 8a03a17, 90446d8]` Evidence: compose service at `docker-compose.yml:569`; sidecar server/client at `ops/instrument_provider/server.py:145` and `ops/instrument_provider/client.py:55`; acceptance/audit remediation tests at `tests/test_a4_t2_instrument_provider_sidecar.py:166`, `tests/test_a6_sidecar_mtls.py:159`, and `tests/test_a6_audit_remediation.py:41`; design doc at `docs/A6_SIDECAR_INTEGRATION_2026_05_31.md:14`. |
| A4.T3 `op_id UNIQUE` on `nui_commands` | `[REMAINING]` Evidence of non-completion: `postgres/init/27_manager_tables.sql:60` defines `nui_commands` without `op_id`; `postgres/init/36_nui_commands_status_check.sql:1` adds only a status CHECK; `docs/OPS_RUNBOOK_v2.md:355` still says "When A4.T3 ships". |
| A4.T4 overlay-glob helper extraction | `[DONE — commit: 7610f8f]` Evidence: `scripts/setup-host-dirs.sh:76` sources `collect_overlay_names`; `tests/test_a4_t4_overlay_helper.py:73` covers the helper contract. |
| A4.T5 strategy-keyed lifecycle endpoints | `[PARTIAL — commit: 4d768be]` Evidence: operator endpoint closure is documented at `docs/A3_T2_3_OPERATOR_ENDPOINTS_CLOSURE_2026_05_30.md:9` and tested at `tests/test_a3_t2_3_operator_marker_lock.py:1`. Gap: full CLI lifecycle replacement remains B+.1. |
| A4.T6 in-container supervisor wrapper | `[PARTIAL — commit: 8dcbae92, external NS evidence referenced]` Evidence: health-monitor alerting coverage exists at `tests/test_a4_t6_health_monitor_internal_restart_alert.py:1` and `ops/health-monitor/health_monitor.py:603`; Phase A digest marks smoke as operator-gated at `docs/digests/digest_2026_06_01_phase_A_done.md:46`. |
| A4.T7 `OPS_RUNBOOK_v2.md` | `[DONE — commit: 8dcbae92]` Evidence: `docs/OPS_RUNBOOK_v2.md:1`, `docs/OPS_RUNBOOK_v2.md:285`, and tests in `tests/test_a4_t7_ops_runbook_v2.py:37`. |
| Phase A acceptance | `[PARTIAL — commit: c825413]` Evidence: Phase A digest draft exists at `docs/digests/digest_2026_06_01_phase_A_done.md:1` and scorecard at `docs/digests/digest_2026_06_01_phase_A_done.md:32`; gap: operator sign-off is still shown as pending at `docs/digests/digest_2026_06_01_phase_A_done.md:45`. |
| B1.T1 Settings singleton | `[DONE — commit: 3f87eb8]` Evidence: `nui/sdk/settings.py:96`, `nui/sdk/settings.py:307`, `tests/test_sdk_settings.py:1`, and `docs/PHASE_B_README.md:56`. |
| B1.T2 `ntv3` CLI MVP | `[DONE — commits: 46ed7b4, 2960392, e702344]` Evidence: scaffold in `ntv3/strategy/new.py:53`; validate in `ntv3/strategy/validate.py:85`; deploy in `ntv3/strategy/deploy.py:110`; tests at `tests/test_ntv3_cli.py:81`, `tests/test_ntv3_cli_validate.py:17`, and `tests/test_ntv3_cli_deploy.py:84`. |
| B1.T3 YAML generation from dataclass | `[DONE — commits: e8227c1, 39c11c0]` Evidence: `nui/sdk/yaml_from_dataclass.py:28`, `nui/sdk/config_superset.py:311`, `ntv3/strategy/gen_template.py:48`, `tests/test_yaml_from_dataclass.py:888`, `tests/test_ntv3_cli_gen_template.py:129`, and design at `docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md:1`. |
| B1.T4 parity scaffold | `[DONE — commit: ef6b5b7]` Evidence: `tests/migration/_parity_harness.py:1`, `tests/migration/_parity_harness.py:155`, `tests/migration/test_demo_strategy_parity.py:51`, and `tests/migration/README.md:1`. |
| B1.T5 author/operator guides v2 | `[DONE — commit: 977fc61]` Evidence: `docs/STRATEGY_AUTHORING_GUIDE.md:1`, `docs/STRATEGY_AUTHORING_GUIDE.md:95`, `docs/OPERATOR_GUIDE.md:1`, and `docs/OPERATOR_GUIDE.md:41`. |
| Phase B.2 migrate first 5 strategies | `[REMAINING]` No committed post-creation strategy migration PRs were found in the audited range. |
| Phase B.3 migrate remaining 5 strategies | `[REMAINING]` No committed post-creation strategy migration PRs were found in the audited range. |
| Phase B acceptance | `[PARTIAL]` B.1 is committed; B.2/B.3 and final sign-off remain open. |
| B+.1 CLI lifecycle | `[REMAINING]` No committed `ntv3 strategy restart/pause/resume/logs/force-exit/status` lifecycle implementation was found. |
| B+.2 SDK helpers | `[REMAINING]` No committed `nautilus_sdk/helpers/*` implementation was found. |
| B+.3 v1 API deprecation warnings | `[REMAINING]` No committed `NT004` rule or v1 deprecation-warning tests were found. |
| B+.4 `ntv3 dev` simulated market | `[REMAINING]` No committed `ntv3/cli/dev.py` or `ntv3/dev/*` implementation was found. |
| Phase D safety-first boot | `[PARTIAL — commits: 7c1fb0b, 1a28586]` Evidence: design memo at `docs/B0_SAFETY_FIRST_BOOT_DESIGN.md:1`, static tests at `tests/test_b0_safety_first_boot.py:1`, and reclassification in `1a28586`; implementation/migration remains deferred per §7. |
| Phase E chronic zero-trades | `[PARTIAL — commit: 3f81fda]` Evidence: E.2 pause persistence is committed in `nui/sdk/client.py:490`, `nui/sdk/client.py:716`, and `tests/test_sdk_pause_persistence.py:113`. E.1/E.3/E.4/E.5 remain open. |
| Phase F PostgreSQL hardening | `[REMAINING]` Evidence: audit exists at `postgres/audits/PG_AUDIT_01_2026-06-07.md:1`, but F.1-F.8 implementation commits were not found in the audited range. |

---

## 1. Executive Summary

**Problem (one paragraph).** Today, adding a strategy costs a median of **13 follow-up commits** before reaching a 7-day fix-free window, with the most recent batch (S2/S3/S7/S8 on `298b8cf` 2026-05-17) still not stable 4 days later (`lifecycle_complexity_2026_05_20/00_journey_today.md §1.1`). Across the trading stack, **roughly 1 in 3 commits is a remediation, not a feature** — `02_failure_modes_history.md` line 9 measures 62/204 NS + 84/268 NT-V3 fix-commits in the last 30 days (30–31%). The 2026-05-20 verified audit catalogued **54 findings (40 VERIFIED, 11 PARTIALLY-VERIFIED, 1 DOWNGRADED, 1 REFUTED)** with **5 P0 / 15 P1 / 8 P2 items in the TODO** (`AUDIT_NT-V3_2026_05_20_VERIFIED.md §1`, `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md §9`). The lifecycle complexity package classified **22 ACCIDENTAL · 8 ESSENTIAL · 7 ACCIDENTAL-BUT-SUNK** items across 4 layers (`01_complexity_inventory.md §5.A`). **17 failure-mode families** are catalogued and **10 are firing in production right now** (`02_failure_modes_history.md` summary table A).

**Solution shape (one paragraph).** Phase **A — Stabilise foundations** (~37 dev-days / ~10–12 calendar weeks at shared FTE) closes the 5 firing-now P0 incidents, lands 4 CI gates retroactively, deletes ~18,200 LoC of dead code, carves the manager monolith, and installs an Alembic-backed migration ledger. Phase **B — Reshape the seams** (~60 dev-days / ~15–17 calendar weeks at shared FTE) introduces a Pydantic v2 `Settings` singleton, a `ntv3` CLI for `new/validate/deploy`, dataclass-as-truth with auto-generated YAML overlays, and migrates all 10 strategies off the 5-mixin chain onto composed services. Phase **B+ — Ergonomic polish** (~12–14 dev-days / ~3–4 calendar weeks at shared FTE) extends the `ntv3` CLI to a full lifecycle surface, adds thin SDK helpers that drop strategy-class boilerplate ~40%, marks v1 APIs `@deprecated`, and adds a `ntv3 dev` simulated-market hot-reload workflow — all built on top of Phase B's composed services WITHOUT introducing a new SDK, bridge, or manager. Phase **D — Safety-first strategy boot** (~21 dev-days nominal / ~5–7 calendar weeks at shared FTE) is the final phase post-B+: rewrites the shared `b0_boot_phase` module per the 5 named post-mortem fixes and applies the 4-edit safety pattern to each of the 10 strategies, closing the cold-start unattended-position window (per §7). **Phase C — Greenfield above strategy class** is DEFERRED indefinitely per `08_phase_b_endpoint_analysis.md §5` (the user's stated constraint "most stable and robust without complete redesign" rules it out for now; trigger conditions to revisit are in §8).

**The 4 KPI targets that define success post-B+.** Phase B+ is the KPI destination; Phase D is a post-KPI safety-hardening phase that ships an explicit Phase-D-specific measurement (D-4: per-restart unattended-position window ≤ 5 s on ≥ 7 of 10 strategies — see §7.3) without altering KPI-A/B/C/D targets.

| KPI | Today | Phase A target | Phase B target | **Phase B+ target** | (Phase C target if revisited) |
|---|---:|---:|---:|---:|---:|
| **KPI-A** Median follow-up commits per new-strategy add | **13** (`00_journey_today.md §6`) | ≤5 | ≤3 (IMP-5 aligned) | **≤2** | ≤1 |
| **KPI-B** Failure families (FM-##) firing/wk | **10 of 17** (`02_failure_modes_history.md §A`) | ≤6 | ≤4 | **≤2** | ≤1 |
| **KPI-C** Remediation hours vs feature work | **~33%** (`02_failure_modes_history.md` line 9) | ≤25% | ≤15% | **≤10%** | ≤5% |
| **KPI-D** Median time-to-first-stable-trade | **4–7 days** (`00_journey_today.md §6`); 0/3 recent adds reach 7-day window | ~3 days | ~1 day | **~1 day** (B+ helpers shorten dev iteration, not first-trade time) | <1 hour |

The four KPIs are tracked weekly per **Locked Decision #38**. The original A→B→C plan promised KPI-D <1 hour post-C; that target is deferred. KPI-D at ~1 day post-B+ is operationally acceptable per the endpoint analysis (`08_phase_b_endpoint_analysis.md §2.3`).

---

## 2. Headline transformation (today → A → B → B+; C deferred)

Every cell below is sourced from `06_comparison_matrix.md §1`, `08_phase_b_endpoint_analysis.md §6`, and `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §5.3` (audit-suggested augmented rows applied). The final column "What C would add IF revisited" is informational only.

| Dimension | Today | Post-Phase-A | Post-Phase-B | Post-Phase-B+ | What C would add IF revisited |
|---|---|---|---|---|---|
| Files to author per new strategy | 8 mandatory / up to 15 incl. conditionals (`00_journey_today.md §1`, `01_complexity_inventory.md L3-07`) | **7** (telegram-relay reparse drops 1; see LD-7) | **4** (`config.py` + `NT.py` + `STRATEGY.md` + `__init__.py`; see LD-23) | **4** (B+ adds no new files; helpers are opt-in) | 2 (`strategy.yaml` + `signal.py`) |
| Sources-must-agree | 15 (`AUDIT_NT-V3_2026_05_20_VERIFIED.md §3.1`) | **~9** (LD-7, LD-19, LD-20, LD-5, LD-6) | **3** (slug · dataclass · `deploy.toml`; LD-23, LD-24) | **3** (unchanged) | 1 (spec filename) |
| Median follow-up commits per add | **13** (`00_journey_today.md §6`) | **2–3** | **1–2** | **1–2** (B+ tightens via CLI ergonomics) | 0–1 |
| Time-to-first-stable-trade | 4–7 days (`00_journey_today.md §1`) | ~3 days | ~1 day | **~1 day** (B+ helpers reduce dev-iteration, not first-trade time) | <1 hour (LD-25, LD-40 acceptance) |
| Dev-days (one FTE, **walltime**) | — | **~37** dev-days (~10–12 wk @ shared FTE) | **~60** dev-days (~15–17 wk @ shared FTE) | **~12–14** dev-days (~3–4 wk @ shared FTE) | ~80 dev-days (~17–22 wk @ shared FTE) |
| Strategy class LoC (median) | ~3,500 (S6 = 4,250) (`06_comparison_matrix.md §1`) | unchanged | composed-service collapse; ~1,500–2,000 | **~700–900** (LD-B+2 SDK helpers refactor 1–2 strategies as PoC) | 200–500 (`signal.py` <100 LoC per LD-14) |
| LoC delta (deletion, cumulative) | — | **~18,200 LoC** deletable (`06_comparison_matrix.md §1`) | ~25,000 LoC | ~25,000 LoC (B+ adds ~1,500 LoC helpers; refactor offsets) | ~45,000 LoC (v1 ~135K → v2 ~90K) |
| Failure families firing | **10 of 17** | ~3 (FM-17 meta + FM-18 ops + FM-06 partial) | ~0–2 (FM-17 + FM-18 only; LD-11, LD-23) | **~0–2** (B+ does not change failure-mode coverage; ergonomic only) | ~0 |
| `forbid_unknown_fields=True` coverage | **0%** (AUD-035) | **100%** retroactive (LD-18 gate (a); LD-36) | "extra='forbid'" in Pydantic v2 schema (LD-9) | unchanged | dataclass-as-truth + Pydantic v2 (LD-9) |
| PG DSN resolvers | **≥22** (AUD-025) | **1** (LD-31 documented exceptions only) | 1 (Settings singleton; LD-24) | 1 (unchanged) | 1 (`ntv3.runtime.Settings`) |
| Mixin stack | 5-mixin chain, drifted across S1/S6/S11 (AUD-006) | retroactively asserted via `tests/test_mixin_mro_canonical.py` (LD-18 gate (d)) | **collapsed to composition** (LD-11); deprecated re-exports remain | **deprecated re-exports get `@deprecated` warnings** (LD-B+3) | no mixins (`signal.py` extends `StrategyBase` only) |
| Manager monolith | 5,327 LoC / 118 routes / 144 functions (AUD-002) | 6 APIRouter modules at `nui/manager/routers/{auth,strategies,trades,admin,sse,system}.py` (LD-5) | 6-router carve preserved | 6-router carve preserved (no manager rewrite in B+) | v2 manager replaces v1 (LD-25, LD-26) |
| Single-writer enforcement | doc-fiction; 4 writers × 57 mutation sites (AUD-019) | bridge-primary + lint-enforced allowlist (LD-6) | bridge sole writer; SDK/manager/healer queue via `nui_commands` (LD-11) | unchanged | v2 bridge single canonical writer |
| V2 dashboard rollback | 6,290 LoC + 4.3 MB image (AUD-003) | **deleted in A.4** (LD-20) | gone | gone | gone |
| Telegram-relay `_load_strategy_yaml` | reachable dead code firing today (AUD-009) | **dropped entirely**; PG `metadata` substrate (LD-7) | gone | gone | gone |
| Shared instrument-provider sidecar | none; -1003 storms firing (AUD-046) | shipped in A.4 (LD-8) | mandatory in B.1.4 | mandatory | built-in from day 1 of v2 |
| Migration tool | bash + `ON_ERROR_STOP=0`; 33 init scripts; no ledger (AUD-021/023) | **Alembic + `schema_migrations` ledger + boot-time freshness gate** (LD-17) | Alembic at-head assertion at boot (LD-11) | unchanged | `v2.alembic_version` |
| CI gates blocking merge | 0 | **4** (LD-18) | 4 + parity gate per migrated strategy (LD-34) | **4 + parity + `NT004` v1-import lint** (LD-B+3) | + SDK contract gates |
| Operator surface | dashboard + ad-hoc shell scripts | unchanged | dashboard + `ntv3` CLI for `new/validate/deploy` (LD-12) | **CLI for full strategy lifecycle** (`new/validate/deploy/restart/pause/resume/logs/force-exit/status`); dashboard for observation (LD-B+1) | CLI is primary for all lifecycle verbs (LD-25, LD-40) |
| Strategy spec format | YAML + dataclass + overlay + env-var | YAML + dataclass + overlay + env-var; loud-fail on drift | dataclass-as-truth; YAML auto-generated overlay (LD-10) | unchanged | `strategy.yaml` single-file (LD-13, LD-14) |
| Rollback unit | per-PR git revert | per-PR git revert + per-phase soft-revert branch (LD-31) | + per-strategy `--legacy-on` flag (LD-31) | **+ per-strategy `--legacy-on` retained** (no need to retire) | + per-strategy `--legacy-on` flag |
| Doc update cadence | best-effort post-hoc | same-PR; CI fails if known-stale section untouched (LD-37) | same-PR (LD-37) | same-PR (LD-37) | same-PR (LD-37) |
| Operator/Authoring docs | scattered runbooks | `STRATEGY_AUTHORING_GUIDE.md v1` + `OPERATOR_GUIDE.md v1` (LD-44) | v2 of both | **v2.1 of both** (B+ revisions for full CLI + helpers + deprecations) | v3 of both |
| Container boot time (cold) | ~45s | ~45s | ~30s | ~30s | ~20s |
| Image size (`nautilus-runner`) | ~1.2 GB | ~1.15 GB (–V2 dash) | ~1.0 GB | ~1.0 GB | ~800 MB (no v1) |
| Test suite runtime (full) | ~3 min (mostly mocked) | ~5 min (testcontainers) | ~12 min (+parity) | ~13 min (+CLI lifecycle tests) | ~15 min (+SDK contracts) |
| Deploy time per new strategy | ~10 min manual | ~10 min manual | ~3 min CLI | **~2 min CLI** (full lifecycle in one tool) | ~1 min CLI |
| MTTR per FM-## family | 1–12h manual | <1h (loud-fail) | <30 min (CI catch) | <30 min (unchanged) | <10 min (boot guard) |
| Cognitive-load points | ~13 | ~10 | ~6 | **~5** | ~4 |
| On-call pages per week | UNKNOWN (no SLO) | TBD (KPI-B alerting) | TBD | TBD | TBD |

---

## 3. Locked decisions, organized by phase

This section preserves every locked decision (LD-1 through LD-44) from the original plan, plus the 4 new B+ decisions (LD-B+1 through LD-B+4). Every later section refers back here by `LD-#`.

### 3.1 Cross-cutting (apply throughout A · B · B+)

- **LD-1 (Engineering capacity):** 1 FTE shared with live ops (expect ~30–50% calendar stretch on all dev-day estimates).
- **LD-2 (Plan envelope):** A → B → B+ → D chain (~110 dev-days for A/B/B+ + Phase D estimated separately in §7). **Phase C deferred per `08_phase_b_endpoint_analysis.md §5`.** **Phase D is the safety-first-boot endeavour (formerly B.0), reclassified per the 2026-06-04 plan reorganisation; see banner above the table of contents and §7.**
- **LD-3 (Live disruption tolerance):** Backtest equivalence + 1-day soak per migration. Soak passes per IMP-10 criteria (§3.10).
- **LD-4 (Operator UX north star):** CLI for creation, dashboard for ongoing observation. Phase B+ extends CLI to full lifecycle (LD-B+1); dashboard remains for observation.

**Rationale.** LD-1 forces every "dev-day" estimate in this plan to be multiplied by ~1.4–1.6× when converted to calendar weeks. LD-2's revised envelope ends at B+; Phase C content remains in §8 as forensic record only. LD-3 sets the parity bar for every migration in B. LD-4 governs every "should this go in the CLI or the dashboard?" question; B+ shifts the CLI from create-only to full-lifecycle-capable while keeping the dashboard primary for observation.

### 3.2 Phase A — Stabilise foundations (LD-5 … LD-8, LD-17 … LD-20)

- **LD-5 (Manager carve depth):** 6 APIRouter modules in same process (`nui/manager/routers/{auth,strategies,trades,admin,sse,system}.py`). ~5 dev-days.
- **LD-6 (Single-writer enforcement):** Bridge-primary + lint-enforced exception allowlist. Documented exceptions tagged `# OK: writer:<reason>`; CI lint fails if undocumented writers added. ~7 dev-days.
- **LD-7 (Telegram-relay metadata gap):** Drop `_load_strategy_yaml` entirely; read from PG `metadata` table same as manager. ~1 dev-day + tests.
- **LD-8 (Sidecar timing):** Ship shared-instrument-provider sidecar in Phase A.4 polish (eliminates the `-1003` storm before Phase B). ~3 dev-days.
- **LD-17 (Migration tool):** Alembic + `schema_migrations` ledger + boot-time freshness gate. Migration files in Python.
- **LD-18 (CI gates — all mandatory):** (a) `forbid_unknown_fields` coverage, (b) strategy_id 5-source agreement, (c) GATE_REGISTRY uniformity, (d) Mixin MRO + signature snapshot. All four block merge.
- **LD-19 (Orphan deletion order):** Same PR, docs updated first (commit 1), then code deleted (commit 2). Git blame shows intent before deletion.
- **LD-20 (V2 dashboard sunset):** Delete in Phase A.4 polish (~1 dev-day; -6,290 LoC + 4.3 MB image).

**Rationale.** LD-5–LD-8 are the four "anti-scatter" investments in Phase A. LD-17 closes FM-12. LD-18's four gates are the regression net for FM-01, FM-03, FM-04, FM-08+FM-11. LD-19 enforces "doc-before-code" so git history reads correctly. LD-20 removes the largest single dead-code mass after the orphan tree.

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

### 3.4 Phase B+ — Ergonomic polish (LD-B+1 … LD-B+4)

Derived from `08_phase_b_endpoint_analysis.md §6`. Each item is built on top of Phase B's composed services + CLI MVP + Settings singleton; **no new SDK, bridge, or manager** is introduced. Each is opt-in and per-PR-revertable.

- **LD-B+1 (Extend `ntv3` CLI to full lifecycle):** Add `restart`, `pause`, `resume`, `logs`, `force-exit`, `status` verbs to the `ntv3 strategy` family. CLI becomes the unified operator surface (matches LD-4 north star). ~4–5 dev-days.
- **LD-B+2 (SDK helpers to reduce strategy class boilerplate):** Add `nautilus_sdk.helpers.{lifecycle,gates,risk}` thin wrappers around Phase B's composed services. Strategy class shrinks from ~1,500–2,000 LoC to ~700–900 LoC. **Not** a new SDK — just convenience modules; helpers are opt-in (1–2 strategies refactored as PoC). ~5 dev-days.
- **LD-B+3 (Mark v1 APIs `@deprecated` without removal):** Forward-compat warnings on v1 imports; CI lint `NT004` flags new code adding v1 imports. **No hard removal** — that would be Phase C scope. ~1 dev-day.
- **LD-B+4 (`ntv3 dev <strategy>` simulated market + hot-reload):** Local-dev experience as defined in LD-35, built against Phase B's composed services without a new SDK. Adds a synthetic feed and hot-reload on `signal.py` edits. ~2–3 dev-days.

**Phase B+ rationale.** Per `08_phase_b_endpoint_analysis.md §6`, B+ captures ~70–80% of Phase C's developer-ergonomics benefit at ~15% of C's cost (12–14 dev-days vs C's 80) and ~0% of C's risk (no new SDK, bridge, manager, or LegacyStrategyAdapter — the four highest-risk surfaces of C). The trade-offs vs C: strategy class stays at ~700–900 LoC instead of ~200–500 (still a 2× reduction from B's 1,500–2,000); the v1 SDK/manager/bridge remain in production; the +290 hr/yr long-term maintenance windfall of C is NOT captured. The user's stated constraint "most stable and robust without complete redesign" makes B+ the right endpoint.

### 3.5 Phase C — DEFERRED (LD-13 … LD-16, LD-25 partial, LD-26 … LD-28)

These LDs are NOT scheduled but remain valid IF C is revisited per §8 trigger conditions. Listed here for forensic record:

- **LD-13** Strategy spec format YAML over TOML — deferred (B+ keeps Pydantic v2 dataclass + auto-YAML overlay; no `strategy.yaml`).
- **LD-14** 2 files per strategy (`strategy.yaml` + `signal.py`) — deferred (B+ keeps 4 files: `config.py` + `NT.py` + `STRATEGY.md` + `__init__.py`).
- **LD-15** Adapter sunset Month 6 — deferred (no `LegacyStrategyAdapter` exists in B+; v1 = v2 at B+-done).
- **LD-16** Pure Python async-first SDK — deferred (no new SDK; B+ helpers are thin wrappers around Phase B composed services).
- **LD-25** Full CLI subcommand surface — **partially shipped in B+**: `ntv3 strategy {new/validate/deploy/restart/pause/resume/logs/force-exit/status}` (LD-B+1), `ntv3 dev <strategy>` (LD-B+4). The `ntv3 {system,db}` families are deferred unless C is revisited.
- **LD-26** One-router-at-a-time manager port — deferred (manager remains as 6-router carved monolith from Phase A; no v2 manager).
- **LD-27** Shared PG schema during C — deferred (no v2 schema; live_trades/order_events/metadata unchanged).
- **LD-28** v1 deprecation policy — **partially shipped in B+** via LD-B+3 (`@deprecated` warnings); the hard-removal at adapter sunset is deferred.

### 3.6 Governance & safety (LD-29 … LD-32, cross-cutting)

- **LD-29 (Cancel/pivot rules — strict gates per phase):**
  - **Phase A**: If at week 6, `forbid_unknown_fields` is NOT shipped OR migration tool is NOT applied, STOP and triage.
  - **Phase B**: If at week 6 of B, NO strategy has migrated successfully with backtest equivalence + 1-day soak, STOP and reconsider.
  - **Phase B+**: If at week 2 of B+, the CLI lifecycle extension (B+.1) is not working end-to-end on a demo strategy, STOP and triage. (See §6.5.)
- **LD-30 (Phase sign-off):** Explicit user sign-off at A→B, B→B+, and B+→done boundaries. Engineer writes "Phase X Done" summary; user reviews + signs off in writing.
- **LD-31 (Rollback strategy):** Per-PR short branches (each revertable) + per-phase soft-revert branch + per-strategy `--legacy-on` flag during Phase B and Phase B+. `--legacy-on` flag is **retained indefinitely** in B+ (no need to retire it; useful as ongoing safety).
- **LD-32 (Progress communications):** Weekly written digest (1-page) every Friday + comprehensive milestone report at each phase boundary.

### 3.7 Testing & CI (LD-33 … LD-36, cross-cutting)

- **LD-33 (CI DB strategy):** Real PG via `testcontainers-python` for all integration tests. No mocks for DB-touching code.
- **LD-34 (Phase B parity test mechanics):** Pytest-driven backtest harness against last 30d catalog (`tests/migration/test_<strategy>_parity.py`). Runs both v1 and v2 strategy; gate to merge.
- **LD-35 (Local-dev story):** `ntv3 dev <strategy>` runs strategy locally against simulated market data with hot-reload. Shipped in B+ via LD-B+4 (was scheduled for C; pulled forward by B+).
- **LD-36 (CI gate retroactivity):** Retroactive from day 1. **Per IMP-1, the LD-36 sweep is sequenced into Weeks 2-3** (Phase A.1 window) so Week 1's capacity is reserved for LD-43's three P0s. Then gates flip to mandatory.

### 3.8 Docs · KPIs · secrets · acceptance (LD-37 … LD-40, cross-cutting)

- **LD-37 (Doc update cadence):** Update `ARCHITECTURE.md` and related platform docs in the same PR that ships the underlying code change. CI fails if known-stale section isn't touched alongside relevant code.
- **LD-38 (Weekly KPIs — all 4 tracked):**
  - Median follow-up commits per new strategy add (today: 13; target post-B+: ≤2)
  - Number of FM-## failure families firing in production each week (today: 10; target post-B+: ≤2)
  - Hours of engineer time spent on remediation vs feature work (today: ~33%; target post-B+: ≤10%)
  - Median time-to-first-stable-trade for new strategies (today: 4–7d; target post-B+: ~1 day)
- **LD-39 (Secret management):** Docker secrets at `/run/secrets/<name>` for production; `.env.local` (gitignored) for dev. CLI tries Docker secrets first, falls back to env vars. Documented precedence in single `secrets.md`.
- **LD-40 (Phase-done acceptance — Set R1+, adjusted for A+B+B+):**
  - **Phase A done** = all 4 CI gates green retroactively + Alembic applied + orphan tree deleted + median follow-up commits drops below 5 on next new strategy add.
  - **Phase B done** = all 10 strategies on composed services + ntv3 CLI working for create/validate/deploy + Settings singleton load-bearing + median follow-up commits ≤ 3 (IMP-5 reconciled).
  - **Phase B+ done** = full CLI lifecycle (9 verbs) + SDK helpers cut strategy LoC ≥40% on PoC strategies + v1 APIs `@deprecated` + `ntv3 dev` hot-reload + KPI-A ≤ 2.
  - **Phase C done** = NOT SCHEDULED. Moved to §8 (deferred).

### 3.9 Operational (LD-41 … LD-44, cross-cutting)

- **LD-41 (Branching strategy):** Per-PR short-lived branches, trunk-based. Per-phase tags (`v0.A`, `v0.B`, `v0.B+`) mark milestones. **No `v0.C` tag in this plan.**
- **LD-42 (Migration environment):** Separate demo Binance account + clone of live PG (refreshed daily). Zero live PnL risk during Phase B/B+ migration parity soaks.
- **LD-43 (P0 fire urgency):** Week 1 sprint on the 3 currently-firing items:
  - AUD-035 `forbid_unknown_fields=True` on every Config subclass (1 dev-day)
  - AUD-037 `setup-host-dirs.sh` overlay-glob autodiscovery + chown 6 root:root dirs (0.5 dev-day)
  - AUD-009 telegram-relay drop `_load_strategy_yaml`, read from PG (1 dev-day)
  Total ~3 dev-days. Then Phase A.1 proper begins.
- **LD-44 (Operator onboarding):** Three living markdown docs maintained throughout: `STRATEGY_AUTHORING_GUIDE.md` (how to add a strategy in v0.A/v0.B/v0.B+) + `OPERATOR_GUIDE.md` (how to operate the system at each milestone). Updated each phase. **No v3 cuts** — those would be Phase C scope.

### 3.10 Pre-execution improvements (IMP-1, IMP-2, IMP-3) — Week 0

These three pre-execution items from `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §1` MUST close before Week 1 kickoff. They lift plan-wide execution readiness from 73 → ~80.

| IMP | Description | Effort | Where landed |
|---|---|---|---|
| **IMP-1** | Resolve Week 1 capacity gap. Time-lock LD-43 P0s to Week 1; move LD-36 retroactive sweep to Weeks 2-3 (A.1 window). | 1 hr audit + 30 min edit | §4.2 (A1.T7 absorbs sweep); §4.1 footnoted |
| **IMP-2** | Cross-cutting concerns §10.6 (security, observability, on-call runbook, capacity planning). Author the section as a Week-0 prerequisite; ~4 dev-days of implementation distribute across A.4 + B.1 + B+.1 (~2.5 embedded + ~1.5 added: A4.T7 runbook + Week-0 capacity baseline). | 2 dev-days author + 4 dev-days impl | **§10.6 (authored 2026-05-21); §4.5.7 A4.T7 OPS_RUNBOOK_v2.md; §10.6.5 Week-0 host capacity baseline; A4.T2 / B1.T2 / B+.1 cross-cutting notes; §11.4 RX-5/RX-6.** |
| **IMP-3** | Budget 4 KPI instrumentation scripts as A1.T8. `scripts/kpi/kpi_{a,b,c,d}_*` + `tests/fm_patterns.yaml`. Without these, A-4 acceptance is unverifiable. | 3.5 dev-days | §4.2.5 (A1.T8) |

In-flight improvements applied inline (per the audit's IMP-4..IMP-10 with §1.IMP-2 deferred to Week-1 prerequisite):

| IMP | Description | Where applied |
|---|---|---|
| **IMP-4** | Add RX-6 risk (in-container supervisor masking); A4.T6 supervisor wrapper. | §4.5.6 (A4.T6); §11 RX-6 |
| **IMP-5** | Reconcile B-5 acceptance to ≤3 (KPI-A target post-B). | §5.5 B-5; §9 KPI table |
| **IMP-7** | Add Phase B.1 mini-acceptance gate. | §5.1 closing checkpoint upgraded |
| **IMP-10** | Define 1-day soak acceptance for LD-3. | §5.6 (B operational notes), §10 footnote |

Improvements deferred or made obsolete by C deferral:

| IMP | Description | Status in this plan |
|---|---|---|
| **IMP-6** | Reword C-1 acceptance to "healthy container in <1h" | OBSOLETE — Phase C deferred |
| **IMP-8** | Add A.10–A.13 sample artifacts | APPLIED — B+ adds A.10–A.13 (per §16 below) |
| **IMP-9** | S4/Phase 3.1.17 dependency explicit | KEPT — see §5.3 S4 note (S4 stays on v1 with sign-off if 3.1.17 not shipped) |

---

## 4. Phase A — Stabilise foundations (~7.5 dev weeks @ 100% FTE; ~10–12 calendar weeks @ shared FTE per LD-1)

**Phase A invariant.** Every PR is independently shippable and reversible (`06_comparison_matrix.md §3 Cost/benefit Option A`). The live fleet keeps trading throughout. The four CI gates in LD-18 flip from "off" → "warn" → "block-merge" as their backfill-sweeps complete.

**Phase A entry tag:** `v0.A.0` (cut on day 0).
**Phase A exit tag:** `v0.A` (cut at LD-40 Phase A done acceptance).

### 4.1 Week 1 — Stop the bleeding (the 3 currently-firing P0s per LD-43)

These 3 items are time-locked to Week 1. They are the predicate for everything below: Phase A.1 cannot begin until LD-43's three items are merged.

**Per IMP-1, Week 1 contains LD-43 only.**

> Footnote (IMP-1, `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §9`): *"Week 1 capacity = 3 dev-days; LD-43 = 2.5 dev-days; LD-36 sweep parallelizable across Weeks 2-3 alongside A1.T4/T5/T6."*

LD-43's three P0s remain time-locked to Week 1. The LD-36 retroactive sweep moves into Phase A.1 (Weeks 2-3): MRO + gate-uniformity retrofit via A1.T6 (§4.2.3) and the cross-fleet `forbid_unknown_fields` sweep via A1.T7 (§4.2.4).

#### 4.1.1 W1.T1 — AUD-035 `forbid_unknown_fields=True` (1 dev-day)

- **Files touched:** Every `class FooConfig(NautilusConfig, ...)` site across `Nautilus_Strategies/strategies/S{1,2,3,4,5,6,7,8,11}/.../core/config.py` (8 strategy subclasses; 2 internal Config subclasses in `strategies/shared/`). Plus `tests/test_yaml_typo_loud_fail.py` (new file).
- **Sweep step (LD-36 — deferred to W2-3 per IMP-1):** Run `python -m strategies.shared.validate_yamls --strict` across every live YAML on the dev host **before** flipping the flag in any one Config subclass. Fix uncovered typos in the same PR.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:365-370` (AUD-035 CRITICAL VERIFIED — "single highest-leverage fix in the audit"); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:29-32`.
- **Acceptance assertion:** A misspelled YAML key (`g1_enable: true` for `g1_enabled`) under `strategy:` raises at strategy boot with a message naming the offending key. `tests/test_yaml_typo_loud_fail.py` parametrizes this across all 10 live strategies. Live boot of all 10 containers post-flag must succeed with no typo-induced regression.
- **Rollback note (LD-31):** If a previously-silently-dropped typo creates a real behaviour change on flag flip, revert that single Config class's flag, ticket the underlying typo, redeploy. Per-PR rollback granularity.
- **Doc update (LD-37):** `STRATEGY_ARCHITECTURE.md` "Config Validation" section in same PR; `GATE_REGISTRY.md:14-15` "silent-drop acknowledgement" replaced with "loud-fail enforced".

#### 4.1.2 W1.T2 — AUD-037 setup-host-dirs autodiscovery + chown (0.5 dev-day)

- **Files touched:** `scripts/setup-host-dirs.sh` (rewrite lines 68-71 to glob `strategies.d/*.yml`, mirroring `start.sh:60-63`); `tests/test_log_dirs_match_strategies.py` (new).
- **One-shot backfill:** `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*` to remediate the 6 currently-`root:root` dirs (FM-05 firing now; `00_journey_today.md §1.1` step d).
- **2026-06-08 follow-up (FM-14 live recurrence):** `nt-v3-binance-data-updater` hit 1,283 Docker restarts because `/app/logs` was bind-mounted from `logs/binance-data-updater`, owned by UID 65534, while the container runs as UID 1000 with `read_only: true`. `_log()` uses `tee`; `tee` failed with `Permission denied`, and `set -euo pipefail` turned the logging failure into process exit code 1. W1.T2 scope therefore includes explicit platform-service log dirs that are not discoverable from `strategies.d/*.yml`: add `_create_owned ./logs/binance-data-updater "$MGR_UID" "$MGR_GID" 755` to `scripts/setup-host-dirs.sh`, add `tests/test_setup_host_dirs.py`, and document the ownership contract in `docs/sys_docs/ARCHITECTURE.md` marketdata bootstrap section.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:377-381` (AUD-037 CRITICAL VERIFIED MANIFESTS NOW; `logs/s2-zvwap-strategy/` empty after 4 days); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:34-37`.
- **Acceptance assertion:** `stat -c '%U:%G' logs/*` shows `$MGR_UID:$MGR_GID` for every overlay alias and for explicit UID-1000 platform log dirs such as `logs/binance-data-updater`. `tests/test_log_dirs_match_strategies.py` fails if the YAML set diverges from the on-disk dir set. `tests/test_setup_host_dirs.py` fails if the updater log dir drops out of host-dir provisioning. After 60s of strategy uptime, every overlay alias has a non-empty `strategy.log`; after updater restart, `docker inspect nt-v3-binance-data-updater` must show `Restarting=false` and `Health.Status=healthy`.
- **Rollback note (LD-31):** If the new glob discovers a stray `_TEMPLATE.yml.example` and mis-creates a directory, the one-line revert restores the hardcoded 4-tuple; the chown backfill is idempotent.
- **Doc update (LD-37):** `DEPLOYMENT.md` "Host setup" section in same PR.

#### 4.1.3 W1.T3 — AUD-009 telegram-relay metadata reroute (1 dev-day, LD-7)

- **Files touched:** `ops/telegram-relay/queries.py:547-575` (delete `_load_strategy_yaml` + `_flatten_strategy_yaml_config`, ~120 LoC removed); `ops/telegram-relay/commands.py:240` (route `/strategy_config <sid>` through manager's `/api/v1/strategies/{sid}/metadata`); `tests/test_telegram_strategy_config_nonsparse.py` (new). Backfill 7 metadata keys (`account`, `dry_run`, `initial_equity`, `max_long_trades`, `max_short_trades`, `timeframe`, `venue`) for the 9 strategies that today have a 1-row sparse `metadata` per AUD-050.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:223-227` (AUD-009 PARTIALLY-VERIFIED HIGH MANIFESTS NOW; CONFIG_DIR not mounted); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:39-42`. Per LD-7, the explicit user decision is "drop `_load_strategy_yaml` entirely" — the rewrite path, not the simpler mount path.
- **Acceptance assertion:** `/strategy_config s2_zvwap_strategy` (and 8 other strategies) returns 7-key metadata (not 1). `tests/test_telegram_strategy_config_nonsparse.py` parametrized over all 10 strategies asserts `len(reply) >= 7`. AUD-050 PG asymmetry resolved (live `psql` query returns 7 rows per strategy).
- **Rollback note (LD-31):** Per-PR git revert restores the YAML reparse path; the seed migration for the 9 strategies is idempotent and survives.
- **Doc update (LD-37):** `sys_docs/NUI_INTEGRATION_MAP.md` "Telegram relay metadata" section in same PR.

**Week 1 checkpoint @ end of week 1:** 3 firing-now incidents (FM-01 silent drift, FM-05 log loss, FM-09 telegram sparse) resolved live. AUD-051 health divergence indirectly addressed via the strategy_id collapse coming in A.1. **At the close of Week 1, AUD-035 / AUD-037 / AUD-009 are SHIPPED but the rest of LD-18's CI gates are still off.** (Per IMP-1, the LD-36 retroactive sweep across all 10 strategies is sequenced into Weeks 2-3, not Week 1.)

### 4.2 Phase A.1 (weeks 2-3) — Day-1 sweep + foundational gates (LD-18, LD-36)

Total ~8.5 dev-days, ~2 calendar weeks at shared FTE. Phase A.1 introduces the four CI gates from LD-18, enforces them retroactively per LD-36, and budgets the KPI instrumentation per IMP-3.

#### 4.2.1 A1.T4 — AUD-040 strategy_id 5-source agreement gate (LD-18 (b); 1 dev-day)

- **Files touched:** `tests/test_w_strategy_id_agreement.py` (new — iterates `strategies.d/*.yml`, extracts `services.*.environment.NAUTILUS_UI_STRATEGY_ID` + `services.*.labels.nautilus.strategy_id`, loads the strategy YAML's `nui.strategy_id`, imports the dataclass to read its `nui_strategy_id` default, and asserts all 4 match). Optionally drop YAML `nui.strategy_id` key + dataclass `nui_strategy_id` default + init SQL seed and rely on overlay env + PG runtime UPSERT (2 sources, per `06_comparison_matrix.md §1`).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:391-393` (AUD-040 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:49-52`.
- **Acceptance assertion:** Test runs in CI; first run is green (audit verified live-PG agreement for all 10 strategies as of 2026-05-20). Any future strategy add or rename that drifts the 5 sources fails this test.
- **Doc update (LD-37):** `STRATEGY_DEPLOYMENT.md` "Strategy ID propagation" section.

#### 4.2.2 A1.T5 — AUD-036 GATE_REGISTRY uniformity gate (LD-18 (c); 1 dev-day)

- **Files touched:** `tests/test_w_gate_registry_uniformity.py` (new); `strategies/S4/.../strategy_config.yaml` (add 2 gates: `g7_volume_sort_enabled`, `gvwap_macro_enabled`); `strategies/S5/.../strategy_config.yaml` (add 4 gates: `g7_volume_sort_enabled`, `gvwap_macro_enabled`, `gvwap_dev_enabled`, `gvwap_width_enabled`). Per the verified audit, all added gates default `false` to preserve current behaviour.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:371-375` (AUD-036 PARTIALLY-VERIFIED CRITICAL; S4 also missing `gvwap_macro_enabled`); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:98-101`.
- **Acceptance assertion:** For each `strategies/<Sxx>/.../strategy_config.yaml`, every key in `GATE_REGISTRY.md` is present. `grep -c '_enabled' strategy_config.yaml` returns the same count for every live strategy.
- **Doc update (LD-37):** `GATE_REGISTRY.md` updated to reflect the canonical 16 keys (correction from the audit's prior 17 over-claim, which double-counted `upnl_stream_enabled`).

#### 4.2.3 A1.T6 — AUD-006 + AUD-047 mixin MRO + signature snapshot gate (LD-18 (d); 2 dev-days)

- **Files touched:** `tests/test_mixin_mro_canonical.py` (new — parametrized over all live strategy classes; asserts `(OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)` MRO order); `tests/test_shared_mixin_signatures.py` (new); `tests/snapshots/mixin_signatures.json` (new — snapshot of every public method signature in `strategies/shared/{sl_gate_mixin,position_metadata_mixin,order_lifecycle_mixin,daily_pnl_kill_mixin}.py`); pre-commit hook in `.pre-commit-config.yaml` to fail if snapshot drifts without explicit bump.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:181-185` (AUD-006 PARTIALLY-VERIFIED MED); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:421-423` (AUD-047 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:108-111`.
- **Acceptance assertion:** Test passes on `main`. A deliberate `_sl_on_btc_bar` rename to `_sl_on_btc_bar_v2` without bumping the snapshot fails CI. (This is the gate that would have caught FM-11's 18h S3 outage at write-time per `02_failure_modes_history.md` line 287.)
- **Sweep step (LD-36, per IMP-1):** Retrofit S1V1/S1V1C/S6/S11 to add `SLGateMixin` + `DailyPnLKillMixin` to their MRO if not already present (the canonical 5-mixin chain is `OrderLifecycleMixin + PositionMetadataMixin + SLGateMixin + DailyPnLKillMixin + Strategy`; current outliers gained `OrderLifecycleMixin` but per `AUDIT_NT-V3_2026_05_20_VERIFIED.md:185` "current gap is now `SLGateMixin` + `DailyPnLKillMixin`"). This sweep runs across Weeks 2-3 in parallel with A1.T4/T5/T6.
- **Doc update (LD-37):** `strategies/shared/MIXIN_ORDER.md:94-99` updated to canonical 4 (was 3) and "Current MRO" column refreshed.

#### 4.2.4 A1.T7 — `forbid_unknown_fields` enforcement gate (LD-18 (a); covered by W1.T1; 0.5 dev-day for the CI gate itself)

W1.T1 ships the coverage; this Phase A.1 task adds the CI gate that asserts every Config subclass has the flag set. Per IMP-1, the cross-fleet sweep that ensures every strategy YAML's keys are known to the dataclass also lands here (it could not fit in Week 1).

- **Files touched:** `tests/test_forbid_unknown_fields_coverage.py` (new).
- **Acceptance assertion:** `find Nautilus_Strategies/strategies -name "config.py" -exec grep -L "forbid_unknown_fields" {} +` returns 0 hits. Test parametrized over each Config subclass asserts `getattr(cls, "__msgspec_config__", {}).get("forbid_unknown_fields") is True` (or the equivalent post-Pydantic-v2 marker once LD-9 lands in Phase B). Combined sweep: all 10 strategies have `test_yaml_typo_loud_fail[s<N>]` green.

#### 4.2.5 A1.T8 — KPI instrumentation (per IMP-3; 3.5 dev-days)

Per `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.5 + §9 IMP-3`, the 4 KPI scripts named in LD-38 are budgeted as a Phase A.1 line item. Without them, LD-40 A-4 acceptance ("Median follow-up commits drops below 5") cannot be mechanically measured.

- **Files touched:**
  - `scripts/kpi/kpi_a_followup_commits.sh` (~50 LoC; 0.5 dev-day) — `git log --since=$ADD_COMMIT --grep="fix:" strategies/S<N>/` median over 14 days.
  - `scripts/kpi/kpi_b_fm_firing.py` (~200 LoC; 1.5 dev-days) — presence-test against this week's live logs + commits per `02_failure_modes_history.md` Summary Table A; reads `tests/fm_patterns.yaml`.
  - `scripts/kpi/kpi_c_remediation_ratio.sh` (~80 LoC; 0.5 dev-day) — `fix:` vs `feat:` commit ratio + weekly engineer log column.
  - `scripts/kpi/kpi_d_first_stable_trade.sql` (~100 LoC; 1.0 dev-day) — joins `git log` add commit timestamps against PG `live_trades` rows surviving a 7-day fix-free window.
  - `tests/fm_patterns.yaml` (NEW) — per-FM-family regex (FM-01 through FM-18). Authoring effort included in `kpi_b` budget above.
- **Acceptance assertion:** All 4 scripts run successfully against current week's data; KPI-A returns 13 (today's baseline); KPI-B returns 10 of 17; KPI-C returns ~33%; KPI-D returns "4–7 days" against the last 30 days of adds.

**Phase A.1 checkpoint @ end of week 3:**
- 4 of 4 CI gates per LD-18 are **shipped and green retroactively** on `main`.
- All 10 live strategies have been swept-into-compliance per LD-36 (no outstanding MRO drift; no missing gate fields in S4 or S5; no `forbid_unknown_fields` gap; no strategy_id 5-source drift).
- KPI instrumentation live; weekly digest now data-driven.
- Live-fleet behavior unchanged: no PnL deviation > 1σ from prior 30-day window.

### 4.3 Phase A.2 (weeks 4-5) — Orphan deletion + DSN consolidation + Alembic (LD-17, LD-19)

Total ~7 dev-days, ~2 calendar weeks at shared FTE.

#### 4.3.1 A2.T1 — AUD-001 + AUD-NEW-A orphan tree deletion (1 dev-day, LD-19)

**Per LD-19, this lands as TWO commits in the SAME PR. The doc-update commit must precede the code-deletion commit so git blame reads `intent → execution`.**

- **PR commit 1 (docs first):** Update `docs/sys_docs/ARCHITECTURE.md:141-145` (remove `strategy_actor/` from the tree diagram), `docs/STRATEGY_DEPLOYMENT.md:58` and `:92-93` (remove "must agree with orphan" copy), `docs/SDK_INTEGRATION.md:658` (point at canonical strategies-repo path).
- **PR commit 2 (code deletion):** `rm -rf /home/neelesh/NT-V3/strategy_actor/` (11,330 LoC, 25 .py files). `nui/manager/manager.py:91-100` collapses from the 2-tier `try/except` to a single canonical `from strategies.shared.symbol_normalization import normalize_logical_symbol` with one guarded ImportError handler falling to `_fallback_normalize_logical_symbol` + a `log.warning(...)` line. Move `tests/test_nui_bridge_race_guard.py` to `Nautilus_Strategies/strategies/shared/tests/`. Add `tests/test_no_orphan_imports.py` (asserts `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:114-146` (AUD-001 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:187-207` (AUD-NEW-A VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:44-47`; `01_complexity_inventory.md L4-09`.
- **Acceptance assertion:** `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0 hits. `du -sh /home/neelesh/NT-V3/strategy_actor` returns "No such file or directory". Manager UI symbol normalization still renders correctly (Playwright smoke).
- **Rollback note:** Single PR revert restores the orphan tree AND the 4 doc cites. The git history records "doc updated first, then code deleted" — intent is provable.

#### 4.3.2 A2.T2 — AUD-025 canonical DSN resolver (2 dev-days)

- **Files touched:** `nui/sdk/dsn.py` (new — `resolve_dsn(kind: Literal["strategy","trading_ops","marketdata"]) -> str` raises `RuntimeError` on empty/missing); ~21 caller migrations across `nui/manager/{db,upnl_stream,pg_endpoints,pg_trades}.py`, `nui/sdk/{pg_healer,pg_trade_writer}.py`, `ops/telegram-relay/{queries,commands_writer,pg_live_trades}.py`, `ops/health-monitor/health_monitor.py`, `strategies/shared/{universe_discovery,circuit_breaker}.py`, S1/S6/S7/S11 local `_read_pg_dsn()` instances. Per LD-31, exceptions are documented inline with `# OK: writer:<reason>` comments (e.g. a test fixture that mocks PG); CI lint asserts no new bare resolver is added without that comment.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:315-319` (AUD-025 VERIFIED HIGH — ≥22 resolvers, audit underclaimed by ~9); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:63-66`; `01_complexity_inventory.md L2-01`.
- **Acceptance assertion:** `grep -rn "POSTGRES_DSN_FILE\|TRADING_OPS_DSN_FILE\|pg_strategy_dsn" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` shows uses confined to `dsn.py` + tests. `resolve_dsn` raises on empty (verified by unit test). The S3 18h crash class (`feedback_pg_dsn_resolution.md`) cannot recur.
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md` "DSN resolution" section + `DEPLOYMENT.md` "Secrets" section, same PR.

#### 4.3.3 A2.T3 — AUD-021 + AUD-023 Alembic + ledger (LD-17; 3 dev-days)

- **Files touched:** `postgres/init/00a_schema_migrations.sql` (new — creates `schema_migrations(filename TEXT PK, applied_ts TIMESTAMPTZ, checksum TEXT)`); every existing init file gets an appended `INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql', md5(file_contents)) ON CONFLICT DO NOTHING`; `scripts/init-db.sh` flipped to `-v ON_ERROR_STOP=1` and `||{}` swallow blocks removed; `alembic/` (new directory; baseline `001_baseline.py` matches current schema state); `tests/test_pg_indexes_present.py` (new — boot-time freshness gate per LD-17); `nui/manager/db.py` (boot-time `assert_alembic_at_head()` check that refuses to serve if Alembic head ≠ DB head).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:291-307` (AUD-021 + AUD-023 PARTIALLY-VERIFIED HIGH; ledger absent; init=33 not 36); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:162-165`; `01_complexity_inventory.md L2-04, L2-05`. Note the audit's AUD-020 was REFUTED; we do NOT have an "apply migration 36" task in A.2 because the index is already present in production per `AUDIT_NT-V3_2026_05_20_VERIFIED.md:279-289`.
- **Acceptance assertion:** Fresh PG bootstrap from a clean volume produces a `schema_migrations` row per init file with matching checksum. A deliberately broken migration (`INSERT INTO nonexistent_table ...`) causes `docker compose up postgres` to exit non-zero. `alembic current` matches the expected head. `ARCHITECTURE.md:694` "28 init scripts" updated to dynamic count (live: 33).
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md` "PG schema management" section + `BUILD_PROCESS.md` migration section.

**Phase A.2 checkpoint @ end of week 5:** Orphan tree gone (-11,330 LoC); one canonical DSN resolver in `nui/sdk/dsn.py`; Alembic ledger live; deliberately-broken migrations fail loudly. Sources-must-agree count drops 15 → ~12.

### 4.4 Phase A.3 (weeks 6-8) — Manager carve + single-writer + dead code (LD-5, LD-6)

Total ~13 dev-days, ~3 calendar weeks at shared FTE. Tightest stretch of Phase A.

#### 4.4.1 A3.T1 — AUD-002 manager carve into 6 APIRouter modules (LD-5; 5 dev-days)

- **Files touched:** `nui/manager/routers/__init__.py` (new); `nui/manager/routers/auth.py` (new, ≤30 endpoints), `routers/strategies.py`, `routers/trades.py`, `routers/admin.py`, `routers/sse.py`, `routers/system.py` (each new, all ≤30 endpoints). `nui/manager/manager.py` shrinks from 5,327 LoC to ≤800 LoC of lifespan + SSE wiring + `app.include_router()` calls. Module-scope globals (`_sse_queues`, `_sse_metrics`, `_pg_conn`, `_redis_revoke`) re-exported from `manager.py` until all routes are moved (per `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:75` risk mitigation).
- **Sequence:** One PR per router, sequenced (auth → admin → sse → system → strategies → trades). Trades last because it touches the bridge contract that A.3 T2 also refactors.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:148-160` (AUD-002 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:73-76`; `01_complexity_inventory.md L1-01`.
- **Acceptance assertion:** `wc -l nui/manager/manager.py` ≤ 800. `grep -c "APIRouter" nui/manager/routers/*.py` = 6. Endpoint count per file ≤ 30. Public + admin endpoint smoke tests still pass (`tests/test_manager_smoke.py`). Playwright auto-screenshot verification of v3 dashboard per `~/.claude/skills/ui-designer/assets/playwright-verification.md`.
- **Rollback note:** Per-router revert. If carving `routers/strategies.py` breaks the SSE event handler that lives in `manager.py`, revert that one router; the previous 5 stay shipped.

#### 4.4.2 A3.T2 — AUD-019 + AUD-024 single-writer enforcement (LD-6; 5 dev-days)

- **Files touched:** All `INSERT INTO live_trades`/`UPDATE live_trades`/`DELETE FROM live_trades`/`INSERT INTO order_events`/`INSERT INTO metadata` writes outside `strategies/shared/nui_bridge_actor.py` get migrated to a `nui_commands` queue entry, with the bridge dequeuing and writing. The 3 `manager.py` UPDATE/DELETE sites on `live_trades` (`:1649, :5271, :5308`), the SDK `PgTradeWriter` (`nui/sdk/pg_trade_writer.py`), the `pg_healer.py` (consolidated into the bridge cycle), and the 12 metadata writers all become `nui_commands` producers. `tests/test_single_writer_live_trades.py` adds a CI grep gate: `grep -rn "INSERT INTO live_trades\|UPDATE live_trades\|DELETE FROM live_trades" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` must return hits only inside `strategies/shared/nui_bridge_actor.py` OR be tagged with `# OK: writer:<reason>` (per LD-6).
- **Mandatory 24h soak after deploy.** Run on the demo Binance environment (LD-42) first; if fill-latency p95 holds within 1σ of baseline, promote to live.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:273-277` (AUD-019 PARTIALLY-VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:309-313` (AUD-024 PARTIALLY-VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:68-71`; `01_complexity_inventory.md L1-06, L2-02`. LD-29 cancel rule: if soak shows latency regression >1σ, defer A3.T2 to Phase B; the carve in A3.T1 and the signature tests in A1.T6 stay shipped.
- **Acceptance assertion:** Grep test returns no untagged writers outside the bridge. Live PG dual-write soak shows zero divergence over 24h. Fill-latency p95 unchanged. `tests/test_w_single_writer_audit.py` re-runs nightly.
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md:550` "manager never writes" line corrected to "bridge is sole writer; all other producers go via `nui_commands`."

#### 4.4.3 A3.T3 — AUD-048 silent ImportError lint sweep (1 dev-day)

- **Files touched:** Custom ruff rule (`tools/ruff_rules/nt001_no_silent_import_error.py`); sweep across 76 sites (orphan delete in A.2 already removed 17+ in `manager.py`). Surviving necessary `except ImportError` handlers tagged `# OK: import-tolerance:<reason>` per LD-6's "documented exceptions" pattern.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:425-427` (AUD-048 VERIFIED MED); `01_complexity_inventory.md L1-05, L4-06`.
- **Acceptance assertion:** `grep -c "except ImportError" $(find . -name "*.py" -not -path "*/nautilus_core/*" -not -path "*/__pycache__/*" -not -path "*/tests/*")` ≤ 5 documented sites with `# OK:` annotations.

#### 4.4.4 A3.T4 — AUD-007 dead `pg_notify('force_exit')` handler removal + ARCHITECTURE.md §3.2 rewrite (1 dev-day)

- **Files touched:** Delete the `LISTEN force_exit` branch from `strategies/shared/nui_bridge_actor.py:1112-1143` (~60 LoC of dead code); rewrite `docs/sys_docs/ARCHITECTURE.md:220-245` §3.2 to reflect the actual SDK PG-polling flow (the documented `pg_notify("manager_command", …)` → `_on_manager_command` path does not exist in code — D-6 in `AUDIT_NT-V3_2026_05_20_VERIFIED.md:90`). Per LD-37, doc update lands in the same PR.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:211-215` (AUD-007 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:83-86`; `01_complexity_inventory.md L1-04`. Also updates user-memory `reference_nui_command_flow_architecture.md`.
- **Acceptance assertion:** `grep -rn "pg_notify('force_exit')" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` returns 0. `grep -rn "_on_manager_command" /home/neelesh/NT-V3 --include="*.py"` returns 0 (was always 0; now the doc agrees).

**Phase A.3 checkpoint @ end of week 8:**
- `nui/manager/manager.py` ≤ 800 LoC; 6 routers in place.
- Bridge is sole writer of `live_trades`/`order_events`/`metadata` (LD-6 lint enforced; 24h soak validated).
- Dead `pg_notify('force_exit')` handler removed; ARCHITECTURE.md §3.2 corrected.
- Silent ImportError sites down from 76 → ≤5 (documented).

### 4.5 Phase A.4 (weeks 9-10) — Polish: sidecar + V2 dashboard + dead handlers + supervisor wrapper (LD-8, LD-20, IMP-4)

Total ~7 dev-days, ~2 calendar weeks at shared FTE (parallelisable items).

#### 4.5.1 A4.T1 — AUD-003 V2 dashboard deletion (LD-20; 1 dev-day)

- **Files touched:** `nui/manager/ui_assets.py` (delete `_get_dashboard_html_v2` — ~6,290 LoC); `nui/manager/manager.py:2852-2857` (delete `/v2` route); `nui/manager/static/vendor/` (delete entire directory; 4.3 MB of vendored Babel/React); `CHANGELOG.md` records the rollback SHA "V2 dashboard rollback (deprecated)".
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:162-167` (AUD-003 VERIFIED HIGH); `01_complexity_inventory.md L1-02`.
- **Acceptance assertion:** `ui_assets.py` ≤ 430 LoC; `manager.py` has no `/v2` route or V2 import; `du -sh nui/manager/static/vendor/` returns "No such file or directory"; manager Docker image rebuilds smaller by ~4.3 MB.

#### 4.5.2 A4.T2 — AUD-046 shared instrument-provider sidecar (LD-8; 3 dev-days)

- **Files touched:** `docker-compose.yml` adds `nt-v3-instrument-provider` service; `ops/instrument-provider/{Dockerfile,server.py,client.py}` (new); strategy runner `strategies/run.py` swaps `InstrumentProviderConfig(load_all=True)` for `load_ids=[<universe>]` against the sidecar's published cache; loose-coupled fallback to direct Binance when sidecar down, with a `log.warning(...)` and `prometheus_counter.inc()`.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:417-419` (AUD-046 VERIFIED HIGH MANIFESTS NOW — s4-ralli-v1, s1-vd-v12-bidir zombies); `01_complexity_inventory.md L4-04`. Per LD-8, this lands in A.4 (not A.1) to eliminate the -1003 storm before Phase B begins.
- **Acceptance assertion:** Across all 10 strategies in any 24h window, total Binance `/exchangeInfo` requests ≤ 24 (was 10+ per restart). `nt-v3-s4-ralli-v1` exits zombie state. `docker logs nt-v3-s4-ralli-v1 --since 1h | grep -c -1003` < 5.
- **Cross-cutting note (IMP-2):** Sidecar adds new in-cluster network surface; per §11 RX-1 (security), the sidecar requires TLS + mutual cert auth (per-container cert provisioned by manager); add ~0.5 dev-day to T2.

#### 4.5.3 A4.T3 — AUD-049 `op_id UNIQUE` on `nui_commands` (1 dev-day)

- **Files touched:** Alembic migration `002_nui_commands_op_id_unique.py` (adds `op_id TEXT` column + partial unique index `WHERE status IN ('pending','processing')`); both writers (`manager.py:2275, 2656` and `ops/telegram-relay/commands_writer.py:109`) compute `op_id = sha256(strategy_id + command + sorted_payload_json + floor(ts/window))` with a 5-second window.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:429-431` (AUD-049 VERIFIED MED); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:93-96`; `01_complexity_inventory.md L2-09`.
- **Acceptance assertion:** Test scenario "operator double-clicks force_exit within 5s" results in 1 row in `nui_commands`, 1 SDK callback firing.

#### 4.5.4 A4.T4 — AUD-038 overlay-glob helper extraction (0.5 dev-day)

- **Files touched:** `scripts/lib/_overlay_args.sh::collect_overlay_args()` (new helper); `start.sh:60-63`, `stop.sh:13`, `restore.sh:54`, `emergency-restart.sh:39`, `preflight.sh:99-101` all replaced with `source scripts/lib/_overlay_args.sh; collect_overlay_args [--include-examples|--exclude-examples]`.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:383-385` (AUD-038 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:103-106`.

#### 4.5.5 A4.T5 — AUD-008 strategy-keyed lifecycle endpoints (0.5 dev-day for the API; manager carve A3.T1 already did the route extraction)

Defer the bulk of the lifecycle-endpoint work to Phase B's CLI build (LD-12) where the `ntv3 strategy {restart,pause,resume,logs}` verbs flow into a new strategy-keyed API — those verbs ship in Phase B+ via LD-B+1. In A.4, only the V3 JSX client gets a thin shim that maps strategy aliases → docker container names internally, keeping the docker-passthrough endpoints behind a feature flag for one release.

- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:218-221` (AUD-008 PARTIALLY-VERIFIED CRITICAL — endpoint count revised 9→5); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:88-91`.

#### 4.5.6 A4.T6 — RX-6 in-container supervisor wrapper (IMP-4; 1 dev-day)

Per `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.4 + §9 IMP-4`, today's strategy containers restart `Strategy.on_start` internally; `docker inspect RestartCount=0` lies (per `00_journey_today.md §1 NB`). Visibility gap on current fleet.

- **Files touched:** `strategies/run.py` wraps `Strategy.on_start` to: (a) increment `strategy_internal_restarts_total{strategy=<alias>}` Prometheus counter on every internal restart; (b) exit container after 3 failures in 60s window so `docker inspect RestartCount` reflects truth. `ops/health-monitor/health_monitor.py` queries the counter and alerts if > 0 in any 1h window.
- **Citation:** `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.4` (RX-6 risk); `00_journey_today.md §1 NB` (firing behavior).
- **Acceptance assertion:** Deliberate `Strategy.on_start` crash on a demo strategy: container exits within 60s of 3rd retry; Prometheus counter is non-zero; health monitor alert fires.

#### 4.5.7 A4.T7 — `OPS_RUNBOOK_v2.md` authoring (IMP-2 concern (d) per §10.6.4; 1 dev-day)

Per §10.6.4, on-call rotation needs a runbook v2 mapping the new failure modes introduced by A.4's sidecar (A4.T2), `nui_commands` idempotency (A4.T3), and supervisor wrapper (A4.T6) — plus forward-looking entries for Phase B's `ntv3` CLI auth — to concrete triage steps.

- **Files touched:** `docs/OPS_RUNBOOK_v2.md` (new — one page per new component per §10.6.4; ~30 pages total); cross-links added to `docs/STRATEGY_AUTHORING_GUIDE.md` and `docs/OPERATOR_GUIDE.md` v1 (Phase A versions per LD-44).
- **Citation:** `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.9` "On-call" + §10.6.4 above.
- **Acceptance assertion:** `docs/OPS_RUNBOOK_v2.md` exists and contains the 5 minimum sections from §10.6.4. Each new alert in §10.6.3 has a matching runbook entry. Operator can answer "what do I do when KPI-A > 5 pages me at 3am?" in ≤30 seconds by `grep`ping the runbook.
- **Doc update (LD-37):** Updates to `STRATEGY_AUTHORING_GUIDE.md` + `OPERATOR_GUIDE.md` v1 in same PR per LD-37.
- **Sequence:** Drafted alongside A4.T2 + A4.T6 implementation; sign-off requirement is "alerts and triage steps agree" — runbook lands in the same PR cluster as the components it documents.

**Phase A.4 checkpoint @ end of week 10:** V2 dashboard + vendored JS gone; shared instrument sidecar eliminating cold-start -1003 storms with TLS + mutual cert auth (per §10.6.2); `nui_commands` idempotent; overlay-glob helper consolidated; dashboard reads strategy-keyed lifecycle (Telegram still backward-compatible); in-container supervisor masking is no longer silent; new Prometheus metrics live (per §10.6.3); `OPS_RUNBOOK_v2.md` shipped (per §10.6.4).

### 4.6 Phase A cancel/pivot gate (week 6 check) — LD-29

**Verifiable assertion (cited verbatim from LD-29):**

> If at week 6, `forbid_unknown_fields` is NOT shipped OR migration tool is NOT applied, STOP and triage.

Concretely:
1. By end of week 6, `tests/test_forbid_unknown_fields_coverage.py` must be green on `main` AND each of the 10 strategy Config subclasses must have `forbid_unknown_fields=True` set AND `tests/test_yaml_typo_loud_fail.py` parametrized across all 10 strategies must be green (per W1.T1 / A1.T7).
2. By end of week 6, `alembic current` against live PG must equal the expected head AND `tests/test_pg_indexes_present.py` must be green AND `init-db.sh` runs with `ON_ERROR_STOP=1` (per A2.T3).

If either assertion fails at week 6, the engineer writes a 1-page triage memo to the user. The user decides: (a) extend Phase A by 2 weeks; (b) keep going on weeks 7–8 polish in parallel with triage; (c) pause Phase A entirely.

### 4.7 Phase A acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase A is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| A-1 | All 4 CI gates from LD-18 green retroactively | `tests/test_yaml_typo_loud_fail.py`, `tests/test_w_strategy_id_agreement.py`, `tests/test_w_gate_registry_uniformity.py`, `tests/test_mixin_mro_canonical.py` + `tests/test_shared_mixin_signatures.py` |
| A-2 | Alembic ledger applied; `001_baseline.py` matches current schema | `alembic current` == expected head; `psql -c "SELECT count(*) FROM schema_migrations"` matches init-file count (33 currently) |
| A-3 | Orphan tree (`strategy_actor/`) deleted; 4 docs updated | `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` = 0; ARCHITECTURE.md/STRATEGY_DEPLOYMENT.md/SDK_INTEGRATION.md updated |
| A-4 | Median follow-up commits drops below 5 on next new-strategy add (measured 2 weeks post-A) | `scripts/kpi/kpi_a_followup_commits.sh` (from A1.T8) returns ≤5 |
| A-5 | V2 dashboard + vendor JS deleted | `ui_assets.py` ≤ 430 LoC; no `/v2` route |
| A-6 | Sidecar live; `/exchangeInfo` total requests ≤ 24/24h | Prometheus query against sidecar metrics |
| A-7 | Manager carved to 6 routers; `manager.py` ≤ 800 LoC | `wc -l` |
| A-8 | Bridge is sole writer; CI grep test green | `tests/test_single_writer_live_trades.py` green for ≥7 days |
| A-9 | Dead `pg_notify('force_exit')` handler gone; ARCHITECTURE.md §3.2 rewritten | grep + doc-stale-section CI gate |
| A-10 | KPI snapshot at A-done captured in weekly digest | `lifecycle_complexity_2026_05_20/digest_<DATE>_phase_A_done.md` |
| A-11 | In-container supervisor wrapper live; counter non-zero on deliberate crash | A4.T6 acceptance test green |

The engineer writes "Phase A Done" summary; user signs off in writing (per LD-30). On sign-off, cut tag `v0.A` per LD-41. Phase B begins at the next sprint boundary.

---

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

## 6. Phase B+ — Ergonomic polish (~12–14 dev-days; ~3–4 calendar weeks at shared FTE)

**B+ invariant.** Built on top of Phase B's composed services + CLI MVP + Settings singleton. Does NOT introduce a new SDK, new bridge, or new manager. Does NOT migrate strategies onto a new contract. Adds CLI ergonomics + thin SDK helpers + deprecation warnings + local-dev tooling. Every item is opt-in and per-PR-revertable.

**Phase B+ entry tag:** `v0.B` (Phase B complete, signed off).
**Phase B+ exit tag:** `v0.B+`.

### 6.1 Phase B+.1 — Extend ntv3 CLI to full lifecycle (LD-B+1; 4-5 dev-days)

Per `08_phase_b_endpoint_analysis.md §6` B+.1: extends `ntv3 strategy` from B's `{new,validate,deploy}` to the full operator lifecycle. CLI becomes the unified operator surface (matches LD-4 north star) without rewriting the manager.

- **Files touched:**
  - `ntv3/cli/strategy.py` — extend Phase B's `{new,validate,deploy}` with `{restart,pause,resume,logs,force-exit,status}` (~6 new verbs).
  - `tests/test_ntv3_cli_lifecycle.py` (new) — covers each verb against a demo container.
- **Per-verb behavior:**
  - `ntv3 strategy restart <alias>` → POST to `/api/v1/strategies/<alias>/restart` (existing manager endpoint from A4.T5 shim).
  - `ntv3 strategy pause <alias>` → writes a `pause` row to `nui_commands`; bridge dispatches to strategy SDK.
  - `ntv3 strategy resume <alias>` → mirror of pause.
  - `ntv3 strategy logs <alias> [--follow]` → tails `logs/<alias>/strategy.log` (or via manager SSE endpoint).
  - `ntv3 strategy force-exit <alias> <symbol>` → writes `force_exit` row to `nui_commands` (existing path post-A4.T3).
  - `ntv3 strategy status <alias>` → reads manager `/api/v1/strategies/<alias>/status` (dashboard's main "health" payload).
- **Acceptance assertion:** `ntv3 strategy restart s99-demo` restarts the container via the existing manager API; `ntv3 strategy logs s99-demo --follow` tails the strategy log; `ntv3 strategy force-exit s99-demo BTCUSDT` issues the force-exit through the bridge. All 9 verbs (3 from B + 6 from B+) are tested in `tests/test_ntv3_cli_lifecycle.py`.
- **Rollback note (LD-31):** Each CLI verb is a thin wrapper around an existing manager API endpoint or `nui_commands` producer. Reverting any verb's PR doesn't touch the manager or bridge.
- **Doc update (LD-37):** `OPERATOR_GUIDE.md v2.1` updates to reference CLI verbs alongside dashboard. CLI becomes primary for lifecycle ops; dashboard remains primary for ongoing observation.
- **Cross-cutting (IMP-2):** `ntv3 strategy deploy --env live` and `ntv3 strategy force-exit` require `production_operator` role per CLI auth model; other verbs (`logs`, `status`) require no role.

### 6.2 Phase B+.2 — SDK helpers to reduce strategy boilerplate (LD-B+2; 5 dev-days)

Per `08_phase_b_endpoint_analysis.md §6` B+.2: thin convenience modules wrapping Phase B's composed services. Strategy class shrinks from ~1,500-2,000 LoC to ~700-900 LoC on refactored strategies. **Not a new SDK — opt-in helpers only.**

- **Files touched:**
  - `nautilus_sdk/helpers/lifecycle.py` (new) — wraps `LifecycleService` from Phase B; exposes `on_start`, `on_stop`, `on_dispose` decorators.
  - `nautilus_sdk/helpers/gates.py` (new) — wraps gate composition (G1/G7/G9/REG-V11/G-VWAP family); exposes `gate_chain(*gates)` for declarative composition.
  - `nautilus_sdk/helpers/risk.py` (new) — wraps risk envelope (DailyPnLKill, SL gate, position sizing); exposes `risk_envelope(**kwargs)` factory.
  - Refactor of 1-2 strategy classes (e.g. S6 AT-V11, S2 ZvwapStrategy) to use the helpers as a proof-of-concept (per LD-21 ordering — lowest-failure first).
- **Acceptance assertion:** Refactored strategy class drops from ~1,500-2,000 LoC to ~700-900 LoC. Behavior parity per LD-22 (backtest equivalence ≤1bp). Other strategies not touched; helpers are opt-in.
- **Rollback note (LD-31):** Per-strategy revert (the helpers are opt-in, not required). The helper modules themselves stay; the refactor PR is what reverts.
- **Doc update (LD-37):** `STRATEGY_AUTHORING_GUIDE.md v2.1` updates to show the helper pattern with a before/after example (see §16 A.11).

### 6.3 Phase B+.3 — Mark v1 APIs @deprecated (LD-B+3; 1 dev-day)

Per `08_phase_b_endpoint_analysis.md §6` B+.3: forward-compat warnings on v1 imports; CI lint `NT004` flags new code adding v1 imports. **No hard removal** — that would require Phase C.

- **Files touched:**
  - Every v1 mixin re-export in `strategies/shared/{order_lifecycle_mixin,position_metadata_mixin,sl_gate_mixin,daily_pnl_kill_mixin}.py` gets a `warnings.warn(..., DeprecationWarning, stacklevel=2)` on import.
  - v1 helper functions in `strategies/shared/` that are now superseded by `nautilus_sdk.helpers.*` get the same treatment.
  - `tools/ruff_rules/nt004_no_v1_imports.py` (new) — flags any new code importing from `strategies.shared.{sl_gate_mixin,daily_pnl_kill_mixin,order_lifecycle_mixin,position_metadata_mixin}`.
  - `pyproject.toml` adds `filterwarnings = ["once::DeprecationWarning:strategies.shared"]` to the pytest config so production logs aren't flooded (per RB+3 mitigation).
- **Acceptance assertion:** Importing any v1 deprecated symbol logs a `DeprecationWarning` once per process. CI lint `NT004` flags new code adding v1 imports. `tests/test_v1_deprecation_warnings.py` parametrized over all v1 mixin imports asserts `pytest.warns(DeprecationWarning)`.
- **Rollback note (LD-31):** Single PR revert removes the warnings; nothing semantic changes.
- **Doc update (LD-37):** `STRATEGY_AUTHORING_GUIDE.md v2.1` notes the deprecation. Operators should prefer `nautilus_sdk.helpers.*` for new code; v1 imports remain functional indefinitely (no hard sunset in this plan).

### 6.4 Phase B+.4 — ntv3 dev simulated market + hot-reload (LD-B+4; 2-3 dev-days)

Per `08_phase_b_endpoint_analysis.md §6` B+.4: implements LD-35 (local-dev story) against Phase B's composed services. Single biggest developer-velocity win pulled forward from C.

- **Files touched:**
  - `ntv3/cli/dev.py` (new) — runs strategy locally against simulated market data; hot-reload on `signal.py` (or strategy module) edits.
  - `ntv3/dev/stub_feed.py` (new) — synthetic bar generator emitting OHLCV at configurable cadence (default 1s/bar for fast iteration).
  - `ntv3/dev/__init__.py`.
- **Acceptance assertion:** `ntv3 dev s99-demo` runs on a developer laptop in <60s cold start and produces bar-by-bar gate decisions + entry/exit signals to the console; editing `signal.py` (or equivalent strategy module) triggers reload + replay against the same simulated stream.
- **Rollback note (LD-31):** CLI verb revert; no production impact (dev-only).
- **Doc update (LD-37):** `STRATEGY_AUTHORING_GUIDE.md v2.1` shows the dev workflow with a worked example (see §16 A.13).
- **Cross-cutting (IMP-2):** `ntv3 dev` requires no role (purely local).

### 6.5 Phase B+ cancel/pivot gate (week 2 of B+) — LD-29 derived

**Verifiable assertion (per LD-29 pattern):**

> If at week 2 of B+, the CLI lifecycle extension (B+.1) is not working end-to-end on a demo strategy, STOP and triage. B+ is the smallest phase; if it slips by 2 weeks, abandon.

Concretely: by end of B+ week 2, `ntv3 strategy {restart,pause,resume,logs,force-exit,status}` must be working against a demo container. If not, the engineer writes a 1-page triage memo. User decides: (a) extend B+ by 1 week; (b) drop B+.2/B+.3/B+.4 and ship only B+.1; (c) STOP B+ and accept Phase B as final state.

### 6.6 Phase B+ acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase B+ is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| B+-1 | Full CLI surface for strategy lifecycle (`new/validate/deploy/restart/pause/resume/logs/force-exit/status`) | `ntv3 strategy --help` shows all 9 verbs; each tested in `tests/test_ntv3_cli_lifecycle.py` |
| B+-2 | SDK helpers reduce strategy LoC by ≥40% (target ~700-900 LoC) on PoC strategies | `wc -l strategies/S6/.../AdaptiveTrendV11_NT.py` ≤ ~900 (down from ~1,500); refactored strategy passes LD-22 parity ≤1bp |
| B+-3 | v1 APIs `@deprecated`; CI lint NT004 active | `python -c "from strategies.shared.sl_gate_mixin import SLGateMixin"` emits `DeprecationWarning`; CI lint `NT004` flags new v1 imports |
| B+-4 | `ntv3 dev <strategy>` runs locally with hot-reload in <60s cold start | Manual verification on developer laptop; documented in `STRATEGY_AUTHORING_GUIDE.md v2.1` |
| B+-5 | KPI snapshot at B+ done captured in weekly digest | Median follow-up commits ≤ 2 (per LD-38 post-B+ target); failure families firing ≤ 2 |
| B+-6 | `STRATEGY_AUTHORING_GUIDE.md v2.1` + `OPERATOR_GUIDE.md v2.1` shipped | Files updated alongside features in same PRs |

The engineer writes "Phase B+ Done" summary; user signs off per LD-30. On sign-off, cut tag `v0.B+` per LD-41. Phase D begins at the next sprint boundary. Phase C remains deferred per §8.

---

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

### 7.6 Phase E — Chronic Zero-Trades Resolution (NEW 2026-06-06, parallel workstream)

> Phase E is a separate parallel workstream, not a sub-phase of Phase D. The §7.6 numbering reflects insertion position in this doc, not parent-child relationship. The canonical Phase E doc is at memory `project_phase_e_chronic_zero_trades.md` — read that first for the detailed sub-phase breakdown, sequencing rationale, and per-strategy investigation references.

**Source incident.** P7-K session 4 (2026-06-06) discovered that 6 of 10 fleet strategies have never produced a live trade. Background-agent investigation surfaced a 4-layer root-cause stack:

- **H1 PG candles depth ≪ filter thresholds.** PG `candles` table has only ~6 months of history (oldest 2025-12-01). S1V1C / S1V1_2 `min_history_months: 12` filter drops 548/548 candidates. S6 ATV11 calibration produces `longs=0 shorts=0` due to insufficient per-symbol prior bars. Affects S6, S1V1C, S1V1_2.
- **H2 In-memory `_paused` flag with no persistence.** `nui/sdk/client.py:75` declares `_paused: bool = field(default=False, init=False)`. kill_switch_daemon fired 70 PAUSE_ENTRIES between 2026-06-03 and 2026-06-04 with zero RESUME_ENTRIES. Strategies that haven't restarted since (S6, S1V1C, S1V1_2, S2, S7, S8) remain paused; ones that have restarted (S4, NS4DCA) reset to unpaused on init. Affects all 6 silent strategies.
- **H3 Binance `-1003` rate limit on shared egress IP 92.96.40.138.** S3 wedged at `_connect`; S5/S8 reconciliation broken. Chronic per prior memory notes. Affects S3, S5, S8.
- **H4 Per-strategy gates.** S8 G1 BTC-bull (currently BEAR, gap=-10.09% vs SMA200) blocks long entries; S6 calibration `passes_liquidity_filter` thresholds; S5 startup_bars=400 warmup; S7 phantom-position noise. Plus a separate finding: `ElliotV5HO_NT-000` has 17 NT-core FILLED orders but ZERO `live_trades` rows — silent bridge/writer gap.

**Sub-phases (5, all parallel-shippable):**

| Sub-phase | Scope | Estimated effort | Dependencies |
|---|---|---|---|
| **E.1** PG candles backfill OR strategy filter relax | One-shot 12-month backfill via Binance REST + verify updater continues forward (E.1.a); OR yaml relax `min_history_months: 12 → 6` for S1V1C/S1V1_2 (E.1.b); OR hybrid (E.1.c) | 1-2 days | Independent |
| **E.2** PAUSE/RESUME persistence | PG-backed or Redis-backed `is_paused` state. Read on `__init__`, write on PAUSE/RESUME. Default-deny vs default-allow operator decision | ~1 day | Independent |
| **E.3** -1003 IP-cluster partitioning | Per-strategy API key rotation OR proxy-pool OR Binance limit-lift request OR strategy API-rate-reduction | 1-2 weeks (operator-side venue/network) | Independent |
| **E.4** Per-strategy gate validation | Audit S6 calibration thresholds, S8 G1 BTC-bull, S5 warmup, S7 phantom-position noise against backtest expectations | 1 week | Partially gated on E.1 |
| **E.5** ElliotV5HO_NT-000 commingled + live_trades writer gap | (a) Per-instance NT-core strategy_id override for S5/S8 (currently auto-mints same `ElliotV5HO_NT-000` from class name). (b) Trace why S8's 17 NT-core fills don't reach `record_open` | ~2 days | Independent |

**Recommended kickoff:** E.2 first (cheapest unblocker) → E.1.b in parallel (relax filters as quick win + behavioural-change disclosure) → E.5.b investigation (writer-gap bug) → E.4 + E.3 + E.1.a longer-term.

**Standing rules** (per [[feedback-feature-fix-methodology]] + `NT-V3/CLAUDE.md §1`):

- Apply the 5-step pre-code analysis loop per sub-phase AND per finding within each sub-phase
- 2×2 audit discipline + human checkpoint + 3-cycle cap on every Phase E PR
- Behavioural tests, not AST-only
- Operator-facing log style: plain English

**Updated workstream view (2026-06-07):**

| Track | Scope | Status | Parallel with? |
|---|---|---|---|
| A | Phase A engineering | SIGNED-OFF (v0.A) | — |
| B | Phase B remainder (B.1.T2.b/c, T3.b/c, T5) | IN FLIGHT | D, E, F, Track 1, Track 2 |
| B+ | Phase B+ items | GATED on B close | (gated) |
| D | Safety-first-boot per-strategy migrations | GATED on B+ signoff | (gated) |
| Track 1 (P7-*) | P7-K S1V1C/S1V1_2/S7 remaining; P7-I follow-ups | ~75% done | B, E, F |
| Track 2 | Per-strategy adversarial audits (9 strategies remaining) | NOT STARTED | B, E, F |
| E | Chronic zero-trades stack (E.1-E.5) | E.2 merged | All above |
| **F (NEW 2026-06-07)** | PostgreSQL hardening (F.1-F.8) — 13 CRIT / 32 HIGH from PG_AUDIT_01 | This section | All above |

---

### 7.7 Phase F — PostgreSQL Hardening (NEW 2026-06-07, parallel workstream)

> Phase F is a separate parallel workstream, not a sub-phase of any other Phase. The §7.7 numbering reflects insertion position in this document. The canonical audit is at `postgres/audits/PG_AUDIT_01_2026-06-07.md` (86KB, 95 confirmed findings, 64 subagents) — read that first for full finding bodies with file:line and exact fix SQL.

**Source incident.** 2026-06-07 production investigation: PostgreSQL CPU was at constant 90%+ saturation. Root-cause tracing revealed the `portfolio_stats` DISTINCT ON query as the immediate trigger, but a full adversarial audit of all NT-V3 PostgreSQL patterns surfaced 13 CRITICAL and 32 HIGH additional findings spanning performance, trading correctness, concurrency, schema design, retention, and security.

**Disk exhaustion ETA: ~39 days from 2026-06-07 at current write rate.** F.1 and F.2 are time-critical.

**Sub-phases (8, all parallel-shippable unless noted):**

| Sub-phase | Scope | Priority | Estimated effort | Dependencies |
|---|---|---|---|---|
| **F.1** | `portfolio_stats` upsert + retention + covering indexes | CRITICAL — disk bomb | 1 day | Independent |
| **F.2** | Safety-critical data: `pnl_usdt` NULL fix + `risk_state_persistence_enabled: true` for all 10 fleet YAMLs | CRITICAL — kill-switch defeated | <1 day | Independent |
| **F.3** | Concurrency/TOCTOU: `pg_healer` single-transaction fix, `nui_bridge_actor` atomic recon-adopt lease claim, `client.py` non-atomic SELECT→UPDATE | CRITICAL — latent position corruption | 1-2 days | Independent |
| **F.4** | Schema drift: `reports.py:229` `opened_at` → `entry_ts`, migration 36 ledger INSERT, `test_init_file_count.py` EXPECTED_COUNT fix | CRITICAL — broken endpoint + broken CI | <1 day | Independent |
| **F.5** | Index remediation fleet: `nui_commands` partial index on status, `equity_snapshots` composite index, `candles` (instrument_id, timeframe, ts DESC), `funding_rates` (symbol, ts DESC), `live_trades` (strategy_id, entry_ts DESC) | HIGH — constant CPU/IO | 1 day | Independent; apply CONCURRENTLY |
| **F.6** | Retention policy sweep: `strategy_events` cron job, `nui_commands` DELETE done rows, `equity_snapshots` retention, `notification_events`/`nui_audit_log`/`nui_strategy_events`/`component_state_log` | HIGH — unbounded table growth | 1-2 days | Independent |
| **F.7** | Security hardening: Row-Level Security on `live_trades`, restrict `pg_notify ACCOUNT_STATE` payload, reduce `strategy_user` privilege scope, scrub raw exception leakage from API responses, fix audit log hash chain to cover `id` column | HIGH — cross-strategy data exposure | 2-3 days | Operator decision required on RLS rollout strategy |
| **F.8** | Long-term schema hardening: `DOUBLE PRECISION → NUMERIC` for financial columns, FK constraints on `strategy_id` across 15+ tables, CHECK constraints on `live_trades.status`, unique constraint on `funding_adjustments(position_id, ts_event)`, connection pool replacing per-call TCP opens | MEDIUM — structural correctness | 3-5 days | Schema changes require migration files |

**Recommended kickoff sequence:**

1. **F.2 immediately** — no schema change, no migration. Two actions: add `risk_state_persistence_enabled: true` to each of the 10 fleet strategy YAML configs; add `pnl_abs=pnl` to every `log_trade_close()` call site that omits it (NS4DCA lines 1147-1154 + 1459-1466; audit remaining strategies fleet-wide). Both changes have zero blast radius and directly restore kill-switch correctness.
2. **F.1 next** — disk exhaustion in ~39 days. Three-part fix: add covering CONCURRENTLY indexes, convert `_insert_portfolio_stats_batch()` from plain INSERT to upsert (requires a new unique index migration `40_portfolio_stats_covering_indexes.sql`), and revisit the 2026-04-30 "NEVER" retention override.
3. **F.4** — broken endpoint fix is a 1-line change to `reports.py:229` + a 3-line append to migration 36. No risk.
4. **F.5** — index suite, all CONCURRENTLY, zero downtime. Eliminates the constant seq scan CPU load across 6 tables.
5. **F.3** — latent TOCTOU bugs; safe to fix now before `pg_healer` is activated.
6. **F.6** — retention cron jobs; the tables are growing but not yet critical (unlike F.1).
7. **F.7** — security hardening; important but requires operator decision on RLS scope.
8. **F.8** — long-term structural work; ship as a background PR series.

**Standing rules** (same as all phases, per CLAUDE.md §1):

- 2×2 audit discipline + human checkpoint + 3-cycle cap on every Phase F PR
- Behavioural tests, not AST-only
- For F.1/F.5 (index migrations): apply via `CREATE INDEX CONCURRENTLY` — never block the live `live_trades` or `portfolio_stats` write path
- For F.2 (YAML config changes): restart each strategy container sequentially per `feedback_fleet_startup_throttle.md` — fleet restart sequential, never parallel
- For F.8 (schema changes): every `ALTER TABLE` ships as a numbered migration in `postgres/init/` with a matching rollback in `postgres/rollback/`; apply the same `schema_migrations` ledger INSERT pattern that migration 36 was missing

**Full finding bodies** (file:line + SQL + verification evidence for all 95 confirmed findings): `postgres/audits/PG_AUDIT_01_2026-06-07.md`

---

## 8. Phase C — DEFERRED (not scheduled)

Per `08_phase_b_endpoint_analysis.md §5 + §7`, Phase C is deferred indefinitely. It is NOT a committed deliverable. The plan ends at B+ unless one or more trigger conditions fire that justify revisiting.

### 8.1 What Phase C would deliver IF revisited

- **Single-file declarative spec** (`strategy.yaml` + `signal.py`) — 4 files → 2 (LD-14).
- **Strategy class shrinks** from B+'s ~700-900 LoC → 200-500 LoC (LD-14 + LD-16).
- **New SDK** (~3,000 LoC) absorbing lifecycle, gates, risk, execution (LD-16; pure Python, async-first).
- **New bridge** (~2,000 LoC) replacing current `strategies/shared/nui_bridge_actor.py` (LD-27 — shared PG schema).
- **New manager** (~1,500 LoC) replacing current `nui/manager/` (LD-26 — one-router-at-a-time port).
- **LegacyStrategyAdapter** (~600-1,000 LoC) for transition; hard sunset at C's Month 6 (LD-15).
- **Maintenance recovery:** +290 hr/yr post-C (vs B+'s +175 hr/yr from A; cumulative +470 hr/yr). Source: `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §4.3`.
- **Time-to-first-stable-trade:** B+'s ~1 day → <1 hour (LD-25, LD-40 C-1 acceptance).

### 8.2 Trigger conditions to revisit C

Per `08_phase_b_endpoint_analysis.md §7`:

| Trigger | Threshold |
|---|---|
| Strategy addition velocity rises | ≥10 new strategies/year for 2 consecutive years (the +290 hr/yr maintenance win starts paying back within a year) |
| Operator team grows | ≥2 dedicated operators (CLI-primary surface starts to matter for parallel work) |
| v1 stack accumulates new tech debt | The composed-service helpers (B+.2) start needing breaking changes; the deferred SDK rewrite becomes cheaper than continuing to patch |
| Strategy class LoC reduction becomes strategically valuable | E.g. the team wants to host an external contribution model where <100-LoC strategies are a published API |
| Mixin shim retirement window opens | At B+-done, the deprecated re-exports stay 1 release for compat (LD-B+3); if you want to retire them entirely AND simplify helpers, C is the natural next step |

If none of these triggers fire within 2-3 years of B+-done, C is probably never needed.

### 8.3 Deferred LDs (preserved for forensic record)

The original A→B→C plan committed to these LDs that are now deferred:

- **LD-13** Strategy spec format YAML over TOML — deferred (not in B+; dataclass+overlay retained).
- **LD-14** 2 files per strategy — deferred (B+ keeps 4: `config.py` + `NT.py` + `STRATEGY.md` + `__init__.py`).
- **LD-15** Adapter sunset Month 6 — deferred (no adapter in B+; v1 = v2 at B+-done).
- **LD-16** Pure Python async-first SDK — deferred (no new SDK in B+; helpers wrap composed services).
- **LD-25** Full CLI subcommand surface — **partial in B+**: strategy verbs (B+.1) shipped; system/db verbs deferred; dev verb shipped via B+.4.
- **LD-26** One-router-at-a-time manager port — deferred (manager remains 6-router carved monolith from Phase A).
- **LD-27** Shared PG schema during C — deferred (no v2 schema; live_trades/order_events/metadata unchanged).
- **LD-28** v1 deprecation policy — **partial in B+**: `@deprecated` warnings ship via B+.3; hard-removal at adapter sunset is deferred.

### 8.4 Pointer to original A→B→C plan for full Phase C scope

The full Phase C plan (16 weeks; ~80 dev-days; SDK+bridge+manager rewrite; 10 native migrations; adapter sunset Month 6) is preserved in `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md §6` as forensic record. **Do not execute it from this plan**; if C is revisited, the engineer re-reads that section, applies any updated audit findings, and proposes a fresh execution plan for user sign-off.

---

## 9. KPI dashboard (weekly)

Per LD-38, four KPIs are tracked weekly. The weekly Friday digest (LD-32) reports each. KPI scripts shipped in A1.T8 per IMP-3.

### 9.1 KPI definitions, measurement, and trajectory

| KPI | Definition | Measurement command | Today | Phase A target | Phase B target | **Phase B+ target** | (Phase C target if revisited) |
|---|---|---|---:|---:|---:|---:|---:|
| **KPI-A** (Median follow-up commits per new-strategy add) | For each strategy added in the last 30 days, count `git log --since=$ADD_COMMIT --grep="fix:" strategies/S<N>/` over the first 14 days; take median across adds. | `scripts/kpi/kpi_a_followup_commits.sh` (A1.T8) | **13** | ≤5 (per LD-40 A-4) | ≤3 (per IMP-5 reconciliation) | **≤2** | ≤1 |
| **KPI-B** (FM-## families firing this week) | For each of 17 FM-## families, presence-test against this week's live logs + commits per `02_failure_modes_history.md` Summary Table A. | `scripts/kpi/kpi_b_fm_firing.py` (A1.T8) | **10/17** | ≤6 | ≤4 | **≤2** | ≤1 |
| **KPI-C** (Remediation hours vs feature work) | Weekly engineer log column "remediation vs feature"; cross-check against `fix:` vs `feat:` commit ratio. | `scripts/kpi/kpi_c_remediation_ratio.sh` (A1.T8) | **~33%** | ≤25% | ≤15% | **≤10%** | ≤5% |
| **KPI-D** (Median time-to-first-stable-trade) | For each strategy added in the last 90 days, time from `git push` (add commit) to first PG `live_trades` row that survives a 7-day fix-free window. | `scripts/kpi/kpi_d_first_stable_trade.sql` (A1.T8) | **4–7 days; 0/3 reach 7-day window** | ~3 days | ~1 day | **~1 day** (B+ helpers reduce dev iteration, not first-trade time) | <1 hour |

### 9.2 Weekly digest format (LD-32)

Each Friday, the engineer publishes a 1-page digest at `/home/neelesh/NT-V3/docs/digests/digest_YYYY_MM_DD.md`. Template:

```markdown
# Weekly Digest — YYYY-MM-DD

## KPIs this week
- KPI-A (follow-up commits per add): X (was Y last week; target Z post-phase)
- KPI-B (FM-## firing): N of 17 (firing: FM-AA, FM-BB, …; target ≤2 post-B+)
- KPI-C (remediation ratio): NN%
- KPI-D (time-to-first-stable-trade): TT hours/days

## Phase X progress
- Tasks shipped this week: [bulleted, with PR links + commit SHAs]
- Tasks slipping: [bulleted with revised dates]
- Decisions sent to user for review: [bulleted]

## Risks surfaced this week
- [Risk + mitigation + escalation status]

## Cancel/pivot status
- Phase X.Y gate (LD-29): [Met / At-risk / Failed]

## Next week's planned shipping
- [Bulleted]
```

### 9.3 Milestone reports (LD-32)

At each phase boundary (A→B, B→B+, B+→done), the engineer publishes a comprehensive milestone report:

- `digests/milestone_phase_A_done.md`
- `digests/milestone_phase_B_done.md`
- `digests/milestone_phase_Bplus_done.md`

Each milestone report covers: phase scope shipped, acceptance criteria status (LD-40), KPI trajectory, lessons learned, decisions for the next phase, risks carried forward. The user signs off in writing per LD-30 before the next phase begins.

---

## 10. Acceptance criteria summary (Set R1+ adjusted for A+B+B+)

Single tabular view of all phase-done assertions.

| Phase | Acceptance criterion | Verification method |
|---|---|---|
| **A done** | All 4 CI gates green retroactively | `pytest tests/test_yaml_typo_loud_fail.py tests/test_w_strategy_id_agreement.py tests/test_w_gate_registry_uniformity.py tests/test_mixin_mro_canonical.py tests/test_shared_mixin_signatures.py tests/test_forbid_unknown_fields_coverage.py` all green for ≥7 consecutive CI runs |
| **A done** | Alembic applied | `alembic current` == expected head; `psql -c "SELECT count(*) FROM schema_migrations" == 33` (live count) |
| **A done** | Orphan tree deleted | `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` = 0 |
| **A done** | KPI-A drops ≤5 on next add | `scripts/kpi/kpi_a_followup_commits.sh` measurement |
| **A done** | A4.T6 supervisor wrapper live (IMP-4) | Prometheus counter non-zero on deliberate internal crash |
| **B done** | All 10 strategies on composed services (or S4 carved per IMP-9) + backtest parity ≤1bp | `tests/migration/test_<all-10>_parity.py` green per LD-22 |
| **B done** | `ntv3` CLI working for create/validate/deploy | `ntv3 strategy new S99 && ntv3 strategy validate S99 && ntv3 strategy deploy S99 --env demo` exits 0 |
| **B done** | Settings singleton load-bearing | `grep -rn "os.environ.get(\"POSTGRES" --include="*.py"` outside `nui/sdk/settings.py` = 0; ruff `NT003` enforced |
| **B done** | KPI-A ≤ 3 (per IMP-5 reconciliation) | `scripts/kpi/kpi_a_followup_commits.sh` ≤ 3 |
| **B+ done** | Full CLI lifecycle (9 verbs) | `ntv3 strategy --help` shows all; `tests/test_ntv3_cli_lifecycle.py` green |
| **B+ done** | SDK helpers cut strategy LoC ≥40% | `wc -l` of refactored strategy ≤ 900 (from ~1,500) |
| **B+ done** | v1 APIs `@deprecated`; NT004 lint active | `python -c "from strategies.shared.sl_gate_mixin import SLGateMixin"` emits `DeprecationWarning` |
| **B+ done** | `ntv3 dev` hot-reload <60s cold start | Manual verification |
| **B+ done** | KPI-A ≤ 2 | `scripts/kpi/kpi_a_followup_commits.sh` ≤ 2 |

### 10.6 Cross-cutting concerns (IMP-2)

Per `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.9 + §9 IMP-2`, the plan ships five new attack/coupling surfaces that without explicit handling become silent operational risks:

- **`ntv3` CLI** — new operator surface with lifecycle verbs (`deploy`, `restart`, `force-exit`) touching production.
- **Shared instrument-provider sidecar** — new in-cluster service consumed by every strategy container.
- **6 new components** (4 CI gates + sidecar + `ntv3` CLI) — each needs Prometheus metrics for KPI observability and alerting.
- **On-call triage** — operators need a runbook mapping new failure modes to triage steps.
- **Host capacity** — sidecar + cloned PG consume RAM/disk; new resource burden must be baselined before A.4 ships.

This section specifies acceptance criteria for each concern, where the implementation lands in the existing task graph, and the residual dev-day budget on top of each host phase. Total IMP-2 implementation budget: **~4 dev-days, of which ~2.5 are embedded in existing tasks and ~1.5 are ADDED as new line items** (A4.T7 + pre-execution host baseline). The audit's original ~5-dev-day envelope shrinks because Phase C deferral removed the "v2 manager during cohabitation" concern that previously needed its own auth + observability hardening.

#### 10.6.1 CLI auth (concern (a) — §6.9 "Security")

- **Acceptance:** `ntv3` CLI reads `~/.ntv3/credentials` (Argon2-hashed operator password). Each verb declares a required role: `ntv3 strategy deploy --env live`, `ntv3 strategy force-exit`, and any `--env live` invocation require `production_operator`; `ntv3 strategy new`, `validate`, `logs`, `status` require no role. CLI test asserts `ntv3 strategy deploy --env live <sid>` with an empty credentials file exits with `EAUTH` and issues zero manager requests.
- **Implementation lands in:** §5.1.2 B1.T2 (already noted at line 469) for the auth-model + `~/.ntv3/credentials` reader + role check on B's `deploy`. §6.1 B+.1 (already noted at line 613) extends gating to `force-exit` + `--env live`.
- **Residual budget:** ~0.5 dev-day inside B1.T2 (auth tests) + ~0.5 dev-day inside B+.1 (lifecycle-verb gating). Embedded.

#### 10.6.2 Sidecar TLS (concern (b) — §6.9 "Security")

- **Acceptance:** Strategy↔sidecar transport uses TLS with mutual cert auth. Manager issues per-container certs at container start; sidecar verifies caller identity against a pinned CA bundle. Test: invoking the sidecar with `--cacert <wrong_ca>` returns TLS handshake failure; correct cert resolves successfully. No plaintext path admissible.
- **Implementation lands in:** §4.5.2 A4.T2 (already noted at line 385; +~0.5 dev-day).
- **Residual budget:** 0 — already embedded in A4.T2.

#### 10.6.3 Prometheus metrics per new component (concern (c) — §6.9 "Observability")

- **Acceptance:** Each new component emits a minimum metric set:

  | Component | Metric | Type | Purpose |
  |---|---|---|---|
  | 4 CI gates (LD-18) | `ci_gate_failures_total{gate=...}` | counter | Track gate triggers over time |
  | Shared instrument sidecar (A4.T2) | `sidecar_instrument_requests_total{client=...}`, `sidecar_load_latency_seconds`, `sidecar_active_clients` | counter / histogram / gauge | Load patterns + SPOF stress detection |
  | `ntv3` CLI (B1.T2 + B+.1) | `ntv3_invocations_total{verb=...}`, `ntv3_failures_total{verb=..., reason=...}` | counter / counter | CLI usage + failure attribution |
  | Supervisor wrapper (A4.T6) | `strategy_internal_restarts_total{strategy=...}` | counter | Already in IMP-4 — listed for completeness |
  | KPI runtime | KPI-A/B/C/D weekly values surfaced via `digests/digest_*.md` (Phase A baseline); optional direct Prometheus exposition via `scripts/kpi/kpi_*_exporter.py` deferred to post-A.4 | digest fields | Operator-facing KPI dashboard |

  Alerting thresholds (consumed by `OPS_RUNBOOK_v2.md` per §10.6.4):
  - KPI-A > 5 follow-up commits → on-call page.
  - KPI-B > 5 firing families → on-call page.
  - KPI-C > 25% remediation ratio → weekly-digest alert (not on-call).
  - KPI-D > 7d time-to-first-stable-trade → weekly-digest alert.
  - `strategy_internal_restarts_total` non-zero in any 1h window → on-call page (per RX-6).
  - `sidecar_active_clients == 0` for > 60s → on-call page (sidecar SPOF).
- **Implementation lands in:** Sidecar metrics inside §4.5.2 A4.T2 acceptance; CLI metrics inside §5.1.2 B1.T2 acceptance; CI-gate metrics ride on existing A1.T4..T7; alerting rules ship with `OPS_RUNBOOK_v2.md` (§10.6.4 / A4.T7).
- **Residual budget:** ~0.5 dev-day inside A4.T2 (sidecar metrics + Grafana panel scaffold) + ~0.5 dev-day inside B1.T2 (CLI metrics). Embedded.

#### 10.6.4 `OPS_RUNBOOK_v2.md` for on-call (concern (d) — §6.9 "On-call")

- **Acceptance:** New file `docs/OPS_RUNBOOK_v2.md` exists and covers, for each new component, the failure modes it can produce + the operator's first three triage actions. Minimum sections: (1) CLI auth lockout recovery (local Argon2 password reset path); (2) sidecar SPOF fallback (per-container `load_all=True` emergency switch); (3) CI gate flake triage (which gate, who owns it, ack window); (4) KPI alert routing (which alert means what + on-call escalation tree); (5) supervisor-counter alerts (which counter means the container must be cycled). One-page-per-component density; cross-linked from `STRATEGY_AUTHORING_GUIDE.md v2` (§13.1) and `OPERATOR_GUIDE.md v2` (§13.2).
- **Implementation lands in:** **New A4.T7 line item** (§4.5.7) shipped during Phase A.4 polish at the same time as the sidecar (A4.T2) and supervisor wrapper (A4.T6) reach production.
- **Residual budget:** ~1.0 dev-day in A.4 (ADDED to plan; not embedded).

#### 10.6.5 Host capacity baseline (concern (e) — §6.9 "Capacity planning")

- **Acceptance:** Pre-execution measurement script `scripts/ops/host_capacity_baseline.sh` runs `docker stats --no-stream` over 7 days, computes per-service RAM + CPU + disk baselines, and writes `docs/digests/host_capacity_baseline_2026_05_21.md` (or current date). New cost expectations documented inline:
  - Shared instrument sidecar (A4.T2): ~100 MB RAM + ~0.1 CPU + ~0 GB disk.
  - Cloned PG for migration soaks (LD-42): ~5 GB disk + ~200 MB RAM (refreshed daily).
  - Phase C deferred → **no v2 manager cohabitation cost** (audit's previously-budgeted ~200 MB RAM line item drops).

  Pre-flight gate: confirm host has ≥1 GB RAM + ≥10 GB disk headroom before sidecar + cloned PG ship. If the gate fails, the user decides whether to upgrade host or descope LD-42 cloned-PG.
- **Implementation lands in:** **New Week-0 (pre-execution) deliverable**, runs alongside IMP-1 + IMP-3. Lives at `scripts/ops/host_capacity_baseline.sh`; digest committed under `docs/digests/`.
- **Residual budget:** ~0.5 dev-day in Week 0 (ADDED to pre-execution envelope; pre-exec total revises from ~6 to ~6.5 dev-days).

#### 10.6.6 Budget summary

| Concern | Where it lands | Residual dev-days |
|---|---|---:|
| (a) CLI auth | §5.1.2 B1.T2 + §6.1 B+.1 | ~1.0 (embedded) |
| (b) Sidecar TLS | §4.5.2 A4.T2 | ~0.5 (embedded) |
| (c) Prometheus metrics | §4.5.2 A4.T2 + §5.1.2 B1.T2 + §6.1 B+.1 | ~1.0 (embedded) |
| (d) `OPS_RUNBOOK_v2.md` | §4.5.7 A4.T7 (NEW) | ~1.0 (added) |
| (e) Host capacity baseline | Week 0 (NEW pre-exec) | ~0.5 (added) |
| **Total IMP-2 impl** | | **~4.0 dev-days; ~1.5 ADDED, ~2.5 embedded** |

§10.6 is the canonical acceptance reference. §11.4 RX-5 + RX-6 are the corresponding risk entries; both reference §10.6 for the mitigation surface.

---

## 11. Risk register

Top risks per phase + cross-cutting. Each with mitigation. Cross-references the `06_comparison_matrix.md §4` risk register, `01_complexity_inventory.md §5.C` "essential items mistaken for accidental", and `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.4 + §6.9`.

### 11.1 Phase A risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| RA-1 | **AUD-019 single-writer 24h soak shows latency regression >1σ** (A3.T2) | HIGH | Stage on demo Binance + cloned PG (LD-42) first; monitor fill-latency p95; if regression, defer A3.T2 to Phase B per LD-29; A3.T1 (manager carve) + A1.T6 (signature snapshot) keep their value regardless. |
| RA-2 | **`forbid_unknown_fields=True` flag flip exposes latent YAML typo causing real behaviour change** (W1.T1) | MED | Per LD-36 sweep-day-first principle (deferred to W2-3 per IMP-1): run `python -m strategies.shared.validate_yamls --strict` across all 10 live YAMLs **before** flipping the flag; fix uncovered typos in same PR. Per LD-31, per-Config rollback if needed. |
| RA-3 | **Alembic baseline migration first-run reapply tries to re-apply files in wrong order** (A2.T3) | MED | Baseline migration verifies current schema matches expected hash before marking ledger; soak on staging before prod. |
| RA-4 | **Phase A.4 sidecar SPOF takes down all 10 strategies if sidecar dies** (A4.T2) | MED | Strategies cache instruments in memory (1h grace); sidecar `restart: always` + 30s health-check; emergency flag `--instrument-sidecar-fallback=load_all`. |
| RA-5 | **Live-ops fire during Phase A pulls engineer attention off plan** (cross-cutting, per LD-1 shared FTE) | HIGH | Per LD-43, the 3 firing-now P0s are time-locked to Week 1; LD-1's ~30–50% calendar stretch is already budgeted; weekly digest per LD-32 flags slippage early. Per IMP-4 A4.T6, in-container supervised restarts no longer hide from monitoring. |

### 11.2 Phase B risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| RB-1 | **48h soak misses a subtle behaviour change in a migrated strategy** | HIGH | Per LD-22's strict equality (per-bar gate decisions match 100% + every entry/exit timestamp+symbol+side matches + PnL within 1bp on last 30d), drift is detected at bar granularity. LD-34 makes the parity test a merge gate. Per IMP-10, 1-day soak passes only if PnL within 0.5bp + no ERROR/CRITICAL + KPIs hold. Per LD-42, the soak runs against cloned PG + demo Binance — zero live PnL risk. |
| RB-2 | **Bridge-as-sole-writer adds latency to fill persistence hot path** | MED | Per `06_comparison_matrix.md §4 R1`: hot-path PgTradeWriter writes <5ms; user-visible order ack is upstream of PG persistence. Soak-validate in B.2.1 (S6, the lowest-failure target). |
| RB-3 | **5-mixin composition collapse breaks an obscure cross-strategy dependency** (LD-11) | MED | Per `04_redesign_option_B_aggressive.md §6.3`, keep the deprecated re-exports indefinitely (per LD-B+3 in B+). Per LD-31, `--legacy-on` flag preserved as instant rollback. |
| RB-4 | **S4 RalliV1 (LD-21 order #10) cannot migrate because Phase 3.1.17 signing-unification is not shipped** | MED (was HIGH) | Per IMP-9 decision: Phase 3.1.17 is OUT OF SCOPE for this plan; if not shipped by Week 14 of B, S4 stays on v1 with explicit user sign-off as permanent v1-stack tenant. B-done acceptance accommodates this. |
| RB-5 | **Two managers + two bridges co-exist during migration (operational overhead)** | LOW (was MED) | Per this plan's revised scope, no v2 manager or v2 bridge is built in B+ — only one manager + one bridge exist throughout. RB-5 ceases to apply. |
| RB-6 | **Live-PnL loss attributable to migration discovered post-cutover** | HIGH | Per LD-31, every migrated strategy retains `--legacy-on` rollback; per LD-22, the parity gate makes this very unlikely (1bp threshold); per `07_roadmap_per_option.md §2` — `ntv3 fleet rollback <alias>` is <60s. |

### 11.3 Phase B+ risks (new)

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| **RB+1** | **CLI lifecycle verbs accidentally bypass auth model** | MED | Per IMP-2 cross-cutting concern, `ntv3` CLI reads `~/.ntv3/credentials` (Argon2 + per-action role); `ntv3 strategy deploy --env live` and `ntv3 strategy force-exit` require `production_operator` role. CI test asserts auth requirement on each verb. |
| **RB+2** | **SDK helpers introduce subtle behavior change in refactored strategy** | LOW | LD-22 parity gate still active; refactor PRs include `tests/migration/test_<strategy>_parity.py` rerun before merge. Helpers are opt-in; non-refactored strategies unaffected. |
| **RB+3** | **`@deprecated` warnings flood logs in production** | LOW | Per LD-B+3, use `filterwarnings = ["once::DeprecationWarning:strategies.shared"]` to log once per process; don't spam. Production deploys verify log volume in 24h soak. |
| **RB+4** | **`ntv3 dev` stub feed diverges from real Binance feed shape** | LOW | Stub feed schema asserted against captured live feed; updated when Binance changes shape (rare). `ntv3 dev` is for iteration, not for parity testing — parity uses real catalog (LD-22). |

### 11.4 Cross-cutting risks (IMP-2, IMP-4)

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| RX-1 | **Shared-FTE distraction trap** (LD-1) — engineer pulled between plan work and live ops | HIGH | Per LD-1's ~30–50% calendar stretch already budgeted; per LD-32 weekly digest flags slippage early; per LD-43 P0 fires resolved first to reduce ongoing fire load. |
| RX-2 | **Audit-driven false-positive churn** (FM-17) — implementing audit findings without source verification | MED | Per `feedback_verify_audit_findings_at_source.md` + `feedback_audit_verify_through_mixin_chain.md` user-memory rules; every PR cites source `file:line` per `feedback_nt_v3_operating_standards.md`; multi-round audits per `feedback_multi_round_audits.md`. |
| RX-3 | **Mock/prod divergence in CI** (testcontainers vs live PG) | LOW | Per LD-33, real PG via `testcontainers-python` for all integration tests; no mocks for DB-touching code. |
| RX-4 | **Repo-sync drift between NT-V3 + Nautilus_Strategies** (`feedback_keep_repos_synced.md`) | MED | Per `feedback_strategies_separate_repo.md` — edit in source + rsync + commit in both repos; CI test asserts cross-repo agreement (already part of LD-18 (b) strategy_id 5-source). |
| RX-5 | **CLI/sidecar security posture undefined** (IMP-2) | MED | §11 IMP-2 specifies: CLI auth model (Argon2 + per-action role); sidecar TLS + mutual cert auth; on-call runbook v2 updated before each new component reaches production; host capacity baseline established pre-Phase-A. |
| **RX-6** | **In-container supervisor masks crash loops from Docker** (IMP-4 / `00_journey_today.md §1 NB`) | HIGH | A4.T6 wraps `Strategy.on_start` to exit container after 3 failures in 60s + increment `strategy_internal_restarts_total{strategy=...}` Prometheus counter. Health-monitor alerts on counter non-zero in any 1h window. |

### 11.5 Things NOT to do (per `01_complexity_inventory.md §5.C` "ESSENTIAL items most often mistaken for accidental")

The plan deliberately does NOT touch the following three items. The audit may push toward removing them; they are load-bearing.

1. **The bridge actor permanence** — Phase 7 was correctly cancelled per `WS3_OPTION_E_PLAN.md §0.2`; the bridge's 6 stated rationales (independent failure domains, different cadences, forensic redundancy, strategy-friendly schema, log-truth filter ownership, ~zero op cost) are real. The plan keeps the bridge throughout A, B, B+ — no v2 bridge.
2. **The one-container-per-strategy topology** — independent OOM domains are non-negotiable for live trading. The Binance instrument-load problem (FM-06) is a separate issue, solved by the shared instrument-provider sidecar in A.4 (LD-8) without touching container topology.
3. **The 5-input universe union** — each input serves a distinct product requirement (explicit list, PG-discovery, symbol_map, reconciliation, market_cap/RC1 filter). Collapsing any one drops a real feature.

---

## 12. Sign-off + rollback protocol

### 12.1 Phase boundary sign-off (LD-30)

At each phase boundary (A→B, B→B+, B+→done), the engineer:

1. Verifies every acceptance criterion in §10 above against live measurements.
2. Writes the milestone report (`digests/milestone_phase_X_done.md`) per LD-32.
3. Sends the report to the user with a one-paragraph "Phase X Done" summary.
4. Waits for written sign-off from the user.

The user reviews the milestone report, asks any clarifying questions, and signs off **in writing** (e.g. by replying to the engineer's message with "Approved — proceed to Phase Y"). The engineer cuts the phase tag (`v0.A`, `v0.B`, `v0.B+`) per LD-41 only after receiving the written sign-off. **No `v0.C` tag in this plan.**

### 12.2 Per-PR rollback expectation (LD-31)

Every PR in the plan is:

- **Short-lived** (per LD-41 trunk-based branching) — ideally merged within 1–3 days of opening.
- **Independently shippable** — does not depend on a sibling PR that hasn't merged.
- **Independently reversible** — `git revert <SHA>` restores the prior state with no schema migration that cannot be undone.

Specific rollback patterns:

- **CI gate PRs** (e.g. `tests/test_yaml_typo_loud_fail.py`): revert removes the gate; coverage stays.
- **Single-PR doc-then-code PRs** (LD-19): revert removes both commits; the orphan tree comes back (this is acceptable — the orphan tree is dead code so resurrection is harmless).
- **Single-writer migration PR**: per LD-6, the lint allowlist allows targeted exception. Per LD-31, if a soak fails, revert the writer's queue indirection and restore the direct write.
- **B+ CLI verb PR**: revert one verb's PR; manager API stays; other verbs continue to work.
- **B+ helper refactor PR**: revert per-strategy; helper modules stay (opt-in).

### 12.3 Per-phase soft-revert branch (LD-31)

At the start of each phase, a soft-revert branch is opened:

- `revert/phase_a` (cut at `v0.A.0`, the start of Phase A)
- `revert/phase_b` (cut at `v0.A`, the start of Phase B)
- `revert/phase_bplus` (cut at `v0.B`, the start of Phase B+)

If a phase mid-stream needs a mass rollback, the soft-revert branch is the rollback target. The branch lives until the next phase tag is cut.

### 12.4 Per-strategy `--legacy-on` rollback (LD-31)

During Phase B (B.2 + B.3) and Phase B+, each strategy carries a `--legacy-on` flag (settable via env var `NT_V3_LEGACY_ON_<alias>=1`). When set, the strategy boots the v1 code path instead of the v2 code path. **The flag is retained indefinitely in this plan** (no adapter sunset; no hard removal). It remains useful as an ongoing safety net.

---

## 13. Operator onboarding deliverables (LD-44)

Two living markdown docs are maintained throughout the plan, with three versioned cuts per LD-44.

### 13.1 `STRATEGY_AUTHORING_GUIDE.md`

Path: `/home/neelesh/NT-V3/docs/STRATEGY_AUTHORING_GUIDE.md` (new file).

| Version | Shipped with | Covers |
|---|---|---|
| **v1** | end of Phase A | Today's 4-step (`cp → edit → overlay → start`) ritual, but every silent-failure step now loud-fails. Explains the 4 CI gates (LD-18). Explains the canonical 4-mixin chain. Explains `forbid_unknown_fields=True`. |
| **v2** | end of Phase B | `ntv3 strategy new/validate/deploy` (LD-12) replaces 3 of the 4 manual steps. Dataclass-as-truth + auto-generated YAML (LD-10). Composed services replace the mixin chain (LD-11). Backtest parity gate (LD-22). 1-day soak acceptance per IMP-10. |
| **v2.1** | end of Phase B+ | Adds `nautilus_sdk.helpers.*` pattern (LD-B+2 — before/after refactor example). `@deprecated` warnings for v1 imports (LD-B+3). `ntv3 dev <strategy>` local workflow (LD-B+4). |

No v3 cut (Phase C deferred).

### 13.2 `OPERATOR_GUIDE.md`

Path: `/home/neelesh/NT-V3/docs/OPERATOR_GUIDE.md` (new file).

| Version | Shipped with | Covers |
|---|---|---|
| **v1** | end of Phase A | Today's dashboard-driven ops, with the V2 rollback gone, the orphan tree gone, the Alembic ledger in place. Lifecycle commands still in dashboard. |
| **v2** | end of Phase B | `ntv3` CLI for create/validate/deploy alongside dashboard for ongoing observation. `--legacy-on` rollback flag (LD-31). |
| **v2.1** | end of Phase B+ | CLI as primary for full lifecycle (LD-B+1): `ntv3 strategy {restart,pause,resume,logs,force-exit,status}` alongside `new/validate/deploy`. Dashboard for observation. |

No v3 cut (Phase C deferred).

Both guides are updated in the same PR as the feature shipping (LD-37 cadence) so the docs are never stale.

---

## 14. Branching, environments, secrets

### 14.1 Branching strategy (LD-41)

- **Trunk-based** with short-lived feature branches (`feat/<descr>`, `fix/<descr>`, `migrate/<alias>`).
- **Per-phase tags:** `v0.A.0` (Phase A start), `v0.A` (Phase A done), `v0.B` (Phase B done), `v0.B+` (Phase B+ done). **No `v0.C` tag.**
- **Per-phase soft-revert branches:** `revert/phase_a`, `revert/phase_b`, `revert/phase_bplus` per LD-31.
- **Pre-merge CI** runs all 4 LD-18 gates + LD-22 parity gate (where applicable) + lint rules (`NT001` ImportError, `NT003` DSN, `NT004` v1 import — NT004 active from B+).

### 14.2 Migration environment (LD-42)

- **Demo Binance account** — separate API key/secret, futures testnet routed per memory `reference_binance_demo_mode.md` (`BinanceEnvironment.DEMO`).
- **Cloned live PG** — daily snapshot via pgBackRest (per `project_nt_v3_storage_tiering.md`); deployed to a `nt-v3-postgres-clone` container on the dev host; mounted into migration-environment strategies via `PG_DSN_FILE=/run/secrets/clone_pg_dsn`.
- **Zero live PnL risk:** all parity soaks (LD-22) run on demo + clone. Only after parity passes does the strategy cut over to live.
- **Refresh cadence:** clone refreshed daily at 02:00 UTC (cron in `nt-v3-backup-scheduler`).

### 14.3 Secrets (LD-39)

Documented precedence (single source of truth in `/home/neelesh/NT-V3/docs/secrets.md`):

1. **Docker secrets** at `/run/secrets/<name>` for production. Read via `os.open(...).read().strip()`.
2. **`.env.local`** in development (gitignored; mounted into dev containers via `--env-file`).
3. **Env vars** as final fallback (with explicit `log.warning("Secret resolved from env var, prefer /run/secrets/...")`).

The CLI's `Settings.load()` (LD-24) tries Docker secrets first, falls back to env vars; the runtime never tries `.env.local` outside of explicit dev mode (`NTV3_DEV=1`).

`secrets.md` enumerates every secret name, its purpose, who owns it, and which environment it lives in. It is updated in the same PR as any new secret addition (LD-37 cadence).

---

## 15. Per-PR template (the building block)

Every PR in the plan uses the following template. This is the unit of progress that the engineer ships and the user reviews. For B+ items, the PR references LD-B+1..B+4 instead of LD-1..LD-44.

```markdown
# <feat|fix|refactor|docs>: <one-line summary>

## Context
- Plan reference: `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md §X.Y.Z`
- Locked decisions touched: LD-N, LD-M, … (or LD-B+1..LD-B+4 for B+ items)
- Source citations: AUD-### (file:line), FM-## (`02_failure_modes_history.md §X`), L#-## (`01_complexity_inventory.md §Y`)

## What this PR does
- [Concrete bullets — 1–3]

## Acceptance assertion
- [Verifiable, scripted check + the command that runs it]

## Rollback note
- [Single sentence: how to revert; whether any data migration is involved]

## Doc updates (LD-37)
- [Files updated in this PR + which sections]

## Test plan
- [Unit + integration + parity + Playwright (if UI) — checked off]

## CI gates touched (LD-18)
- [(a) forbid_unknown_fields, (b) strategy_id, (c) gate registry, (d) MRO+signature — N/A if none]

## Citations verified at source (per `feedback_verify_audit_findings_at_source.md`)
- [Each AUD-### / FM-## / L#-## cite confirmed against the actual file:line]
```

---

## 16. Appendix A — Sample artifacts

### A.1 Sample `ntv3 strategy new s12/my_strategy` session (Phase B onward)

```
$ ntv3 strategy new s12/my_strategy --template demo --venue binance_futures
Scaffolding strategies/S12/S12_MyStrategy_Binance/ ...
  ✓ Created core/__init__.py
  ✓ Created core/config.py        (MyStrategyConfig, msgspec.Struct + forbid_unknown_fields=True)
  ✓ Created MyStrategy_NT.py       (Strategy class, 4-mixin chain composed as services)
  ✓ Created strategy_config.yaml   (auto-generated from config.py; operator-editable)
  ✓ Created STRATEGY.md            (operator-friendly description)
  ✓ Created strategies.d/s12-my-strategy.yml  (compose overlay)
  ✓ Touched logs/s12-my-strategy/  (created with $MGR_UID:$MGR_GID)
  ✓ Seeded strategies row in PG    (id=s12-my-strategy)
Run `ntv3 strategy validate s12/my_strategy` next.
```

### A.2 Sample post-Phase-A `strategy_config.yaml` with `forbid_unknown_fields=True` in dataclass

```python
# strategies/S12/S12_MyStrategy_Binance/core/config.py
from __future__ import annotations
import msgspec
from nautilus_trader.config import NautilusConfig

class MyStrategyConfig(NautilusConfig, kw_only=True, frozen=True, forbid_unknown_fields=True):
    """MyStrategy parameters. Any unknown YAML key raises ValidationError at boot."""
    strategy_path: str = "S12.S12_MyStrategy_Binance.MyStrategy_NT:MyStrategy"
    config_path:   str = "S12.S12_MyStrategy_Binance.core.config:MyStrategyConfig"
    nui_strategy_id: str = "s12-my-strategy"  # 1 of 2 sources post-A (LD-18 (b) collapses 5→2)
    nui_display_name: str = "My Strategy"
    venue: str = "BINANCE_FUTURES"
    universe: list[str] = msgspec.field(default_factory=list)  # PG-discovered if empty
    g1_enabled: bool = True
    g7_volume_sort_enabled: bool = True
    gvwap_macro_enabled: bool = True
    reg_v11_enabled: bool = True
    initial_equity: float = 450.0
    max_long_trades: int = 5
    max_short_trades: int = 5
    dry_run: bool = False
    timeframe: str = "30m"
```

If an operator typos `g1_enable: true` (missing the trailing `d`), the boot-time validator raises (per AUD-035 fix + W1.T1 + A1.T7):
```
msgspec.ValidationError: Unknown field 'g1_enable' in strategy config 'MyStrategyConfig'.
Did you mean 'g1_enabled'? Offending YAML key in strategies/S12/.../strategy_config.yaml:8.
```

### A.3 Sample Phase B `strategies/S12/.../core/config.py` (Pydantic v2 dataclass-as-truth)

```python
# Post-Phase-B: dataclass IS truth; YAML is regenerated via `ntv3 strategy regen-yaml`.
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict
from ntv3.runtime import Settings  # LD-24 read-only singleton

class MyStrategyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)  # LD-9, equivalent of forbid_unknown_fields

    strategy_path: str = "S12.S12_MyStrategy_Binance.MyStrategy_NT:MyStrategy"
    config_path:   str = "S12.S12_MyStrategy_Binance.core.config:MyStrategyConfig"
    nui_strategy_id: str = Field(min_length=4, max_length=40)
    nui_display_name: str
    venue: Literal["BINANCE_FUTURES", "BINANCE_SPOT"] = "BINANCE_FUTURES"
    universe: list[str] = Field(default_factory=list)
    gates: list[str] = Field(default_factory=lambda: [
        "g1_atr_floor", "g7_volume_sort", "gvwap_macro", "reg_v11",
    ])
    initial_equity: float = Field(gt=0, default=450.0)
    max_long_trades: int = Field(ge=0, le=20, default=5)
    max_short_trades: int = Field(ge=0, le=20, default=5)
    dry_run: bool = False
    timeframe: Literal["1m","5m","15m","30m","1h","4h","1d"] = "30m"

    @property
    def pg_dsn(self) -> str:  # convenience; never assign — LD-24
        return Settings.pg_dsn("strategy")
```

### A.4 Sample Phase B `deploy.toml` (LD-23 minimal shape)

```toml
# strategies/S12/S12_MyStrategy_Binance/deploy.toml
# Minimal deployment overlay — ~10 lines (LD-23).
alias = "s12-my-strategy"
env   = "live"        # one of: dev | demo | live
strategy_id = "s12-my-strategy"
resources.cpu = "1.0"
resources.memory = "1.5g"

[labels]
"nautilus.strategy_id" = "s12-my-strategy"
"nautilus.monitor" = "true"
```

### A.7 Sample CI failure that catches a YAML typo before merge

```
$ pytest tests/test_yaml_typo_loud_fail.py::test_strategy_yaml_no_unknown_keys[s12-my-strategy]
tests/test_yaml_typo_loud_fail.py::test_strategy_yaml_no_unknown_keys[s12-my-strategy] FAILED

============================================ FAILURES ============================================
______________________ test_strategy_yaml_no_unknown_keys[s12-my-strategy] ______________________

strategy_alias = 's12-my-strategy'

    @pytest.mark.parametrize("strategy_alias", LIVE_STRATEGY_ALIASES)
    def test_strategy_yaml_no_unknown_keys(strategy_alias):
        yaml_path = STRATEGIES_DIR / strategy_alias / "strategy_config.yaml"
        cfg_class = import_strategy_config_class(strategy_alias)
        with open(yaml_path) as f:
            payload = yaml.safe_load(f).get("strategy", {})
>       cfg_class(**payload)
E       msgspec.ValidationError: Object contains unknown field `g1_enable`
E       Field is not defined in MyStrategyConfig and forbid_unknown_fields=True is set.
E       Did you mean 'g1_enabled'?

strategy_config.yaml:8: g1_enable: true
                        ^^^^^^^^^^ Unknown field. Expected one of: g1_enabled, g7_volume_sort_enabled, gvwap_macro_enabled, reg_v11_enabled, ...

============================================ 1 failed in 0.42s =================================
```

### A.8 Sample weekly digest format (LD-32)

See §9.2 above. A concrete worked example:

```markdown
# Weekly Digest — 2026-06-12 (Phase A week 4)

## KPIs this week
- KPI-A (follow-up commits per add): N/A (no new strategy added this week; carry-over from S2/S3/S7/S8 batch)
- KPI-B (FM-## firing): 4 of 17 (FM-13 manager continuing carve PRs, FM-15 single-writer mid-soak, FM-17 meta, FM-18 cold-start ops) — was 10 at plan start
- KPI-C (remediation ratio): 22% (target post-A: ≤25%; target post-B+: ≤10%) — improving from 33%
- KPI-D (time-to-first-stable-trade): N/A this week

## Phase A progress
- Tasks shipped this week:
  - PR #142 `feat(audit): AUD-002 carve nui/manager/manager.py into 6 APIRouter modules` (LD-5; A3.T1) — manager.py now 781 LoC
  - PR #143 `feat(audit): AUD-019 single-writer enforcement via nui_commands queue` (LD-6; A3.T2) — soak started 2026-06-10 18:00 UTC
- Tasks slipping: none
- Decisions sent to user for review: A3.T2 soak result expected 2026-06-13 18:00 UTC

## Risks surfaced this week
- RA-1 single-writer soak latency at p95: holding 38ms ± 4ms vs baseline 36ms ± 5ms; within 1σ tolerance per LD-29 gate.

## Cancel/pivot status
- Phase A week 6 gate (LD-29) status: ON TRACK — forbid_unknown_fields shipped W1; Alembic shipped A.2; manager carve in flight.

## Next week's planned shipping
- Continue A3.T2 (single-writer 24h soak completion + cut to live).
- Begin A4.T1 (V2 dashboard deletion, LD-20).
- Begin A4.T2 (shared instrument-provider sidecar, LD-8).
```

### A.9 Sample "Phase X Done" sign-off document

```markdown
# Phase A Done — Milestone Report

**Date:** 2026-08-15 (week 10 of plan; ~10 weeks elapsed; shared FTE stretch on the nominal 7.5 dev-weeks per LD-1)
**Cut tag:** `v0.A` (cut after user sign-off)

## Acceptance criteria status (LD-40, §10)
- ✓ A-1: All 4 CI gates green retroactively (`tests/test_yaml_typo_loud_fail.py` + 4 others; green for 14 consecutive CI runs).
- ✓ A-2: Alembic applied (`alembic current = head:001_baseline; schema_migrations count = 33`).
- ✓ A-3: Orphan tree deleted; 4 docs updated.
- ✓ A-4: Median follow-up commits dropped to 4 on the S13 new strategy added 2026-08-01.
- ✓ A-5: V2 dashboard deleted (ui_assets.py = 423 LoC; vendor/ removed).
- ✓ A-6: Sidecar live; /exchangeInfo total requests 18/24h average over last 7 days.
- ✓ A-7: manager.py = 781 LoC.
- ✓ A-8: Bridge sole writer; CI grep test green for 21 days; fill-latency p95 within 1σ.
- ✓ A-9: Dead pg_notify('force_exit') handler removed; ARCHITECTURE.md §3.2 rewritten in PR #160.
- ✓ A-10: KPI snapshot captured in digest_2026_08_15.md.
- ✓ A-11: A4.T6 supervisor wrapper live; Prometheus counter active.

## KPI trajectory
| KPI | Plan start | Phase A done | Phase A target | Status |
|---|---:|---:|---:|---|
| KPI-A | 13 | 4 (S13 new add) | ≤5 | ✓ Met |
| KPI-B | 10/17 | 3/17 | ≤6 | ✓ Met |
| KPI-C | 33% | 18% | ≤25% | ✓ Met |
| KPI-D | 4–7 days | 2.5 days (S13) | ~3 days | ✓ Met |

## Decisions for Phase B
- Confirm LD-9 Pydantic v2 over msgspec.
- Confirm LD-11 full composition collapse in B (vs staged).
- Confirm LD-21 migration order. S4 RalliV1 still blocked on Phase 3.1.17; per IMP-9 it will stay on v1 with sign-off if not unblocked.

## Sign-off request
User: please review and sign off in writing. On sign-off I will cut tag `v0.A`.

— Engineer
```

### A.10 — Sample `ntv3 strategy lifecycle` session (B+.1)

```
$ ntv3 strategy status s6-at-v11-ho
strategy=s6-at-v11-ho
  state=running pid=12345 uptime=4d 12h
  last_signal_ts=2026-09-14T08:00:00Z
  open_positions=2 (BTCUSDT long 0.5; ETHUSDT short 1.2)
  pnl_24h=+18.42 USDT
  health=GREEN

$ ntv3 strategy pause s6-at-v11-ho
✓ Pause command queued (nui_commands op_id=sha256:...)
✓ Strategy acknowledged at 2026-09-14T08:03:12Z; new entries suspended; existing positions managed normally.

$ ntv3 strategy logs s6-at-v11-ho --follow --tail 5
2026-09-14T08:00:01Z INFO  S6.AdaptiveTrend gate g1_atr_floor=PASS, g7=PASS, gvwap_macro=PASS
2026-09-14T08:00:01Z INFO  S6.AdaptiveTrend BTCUSDT entry=long size=0.5 reason=ema_cross
2026-09-14T08:00:15Z INFO  S6.AdaptiveTrend fill executed BTCUSDT@28350.50
2026-09-14T08:03:12Z INFO  S6.AdaptiveTrend pause command received; entry gate inactive
2026-09-14T08:03:12Z INFO  S6.AdaptiveTrend pause ACK sent to bridge

$ ntv3 strategy force-exit s6-at-v11-ho BTCUSDT
✓ Force-exit command queued for BTCUSDT (nui_commands op_id=sha256:...)
✓ Strategy acknowledged at 2026-09-14T08:05:01Z; position closed (PnL=+8.10 USDT).

$ ntv3 strategy resume s6-at-v11-ho
✓ Resume command queued.
✓ Strategy acknowledged at 2026-09-14T08:06:30Z; entry gate re-armed.

$ ntv3 strategy restart s6-at-v11-ho
WARNING: This will restart the strategy container. Open positions will be reconciled on resume.
Proceed? [y/N]: y
✓ Restart issued to container nt-v3-s6-at-v11-ho.
✓ Container exited at 2026-09-14T08:07:00Z; restarted at 08:07:15Z.
✓ Strategy resumed; positions reconciled via cache→PG projection.
```

### A.11 — Sample refactored strategy class using `nautilus_sdk.helpers.*` (B+.2)

**Before (Phase B; ~1,500 LoC):**

```python
# strategies/S6/S6_AdaptiveTrend_Binance/AdaptiveTrendV11_NT.py (Phase B form)
class AdaptiveTrendV11(Strategy):
    def __init__(self, config: AT11Config):
        super().__init__(config)
        # Phase B composed services — all wired by hand
        self.sl_gate = SLGateService(...)
        self.daily_pnl_kill = DailyPnLKillService(...)
        self.order_lifecycle = OrderLifecycleService(...)
        self.position_metadata = PositionMetadataService(...)
        # ... many more lines wiring services, gates, indicators, risk envelope ...
    
    def on_start(self) -> None:
        # Phase B: each service has its own on_start hook to invoke
        self.sl_gate.on_start(self)
        self.daily_pnl_kill.on_start(self)
        self.order_lifecycle.on_start(self)
        self.position_metadata.on_start(self)
        # ... universe discovery, indicator preload, gate configuration ...
    
    def on_bar(self, bar):
        # 200+ lines of gate evaluation, signal generation, risk checks, order routing
        ...
```

**After (Phase B+ with helpers; ~700-900 LoC):**

```python
# strategies/S6/S6_AdaptiveTrend_Binance/AdaptiveTrendV11_NT.py (Phase B+ form)
from nautilus_sdk.helpers.lifecycle import lifecycle
from nautilus_sdk.helpers.gates import gate_chain
from nautilus_sdk.helpers.risk import risk_envelope

class AdaptiveTrendV11(Strategy):
    def __init__(self, config: AT11Config):
        super().__init__(config)
        # B+.2 helpers wire composed services declaratively
        self.gates = gate_chain(
            "g1_atr_floor", "g7_volume_sort", "gvwap_macro", "reg_v11",
        )
        self.risk = risk_envelope(
            sl_gate=True, daily_pnl_kill=True, max_long=config.max_long_trades,
        )
        # lifecycle helper handles on_start/on_stop/on_dispose for all services
    
    @lifecycle.on_start
    def on_start(self) -> None:
        # Strategy-specific startup only; helpers handle service plumbing
        self._preload_indicators()
    
    def on_bar(self, bar):
        # ~80 lines of strategy logic only; helpers absorb gate evaluation + risk checks
        if not self.gates.all_pass(bar):
            return
        if not self.risk.allow_entry(bar):
            return
        # ... strategy-specific entry/exit decision ...
```

**LoC delta:** ~1,500 → ~750 (50% reduction). Parity per LD-22: gate decisions match 100%; PnL drift 0.0bp on last 30d. Helpers are opt-in; other strategies untouched.

### A.12 — Sample `DeprecationWarning` output (B+.3)

```
$ python -c "from strategies.shared.sl_gate_mixin import SLGateMixin"
<frozen importlib._bootstrap>:241: DeprecationWarning: 
  SLGateMixin is deprecated in favor of nautilus_sdk.helpers.gates.gate_chain('sl_gate', ...).
  See STRATEGY_AUTHORING_GUIDE.md v2.1 §4 for migration.
  v1 import remains functional indefinitely; use nautilus_sdk.helpers.* for new code.

$ # CI lint catches new code that adds v1 imports:
$ ruff check strategies/S99_NewStrategy/
strategies/S99_NewStrategy/core/strategy.py:12:1: NT004 [*] do not import from deprecated v1 mixin module 'strategies.shared.sl_gate_mixin' — use nautilus_sdk.helpers.gates instead
Found 1 error.
```

### A.13 — Sample `ntv3 dev` session with hot-reload (B+.4)

```
$ ntv3 dev s6-at-v11-ho
Loading strategy s6-at-v11-ho ...
  ✓ Imported AdaptiveTrendV11 class
  ✓ Initialized stub feed (BTCUSDT, ETHUSDT, SOLUSDT; 1s bar cadence)
  ✓ Indicators warming up (1000 bars)
  ✓ Gate composition: g1_atr_floor, g7_volume_sort, gvwap_macro, reg_v11
Ready in 4.2s. Streaming bars...

[t=0.000s] BTCUSDT  bar close=28350.50  gates: g1=PASS g7=PASS gvwap=FAIL reg_v11=PASS  → no entry
[t=1.000s] BTCUSDT  bar close=28367.20  gates: g1=PASS g7=PASS gvwap=PASS reg_v11=PASS  → entry SIGNAL: long size=0.5
[t=1.012s] BTCUSDT  simulated fill at 28367.50
[t=2.000s] BTCUSDT  bar close=28371.10  in position; tracking SL=28210.00

# Edit signal logic in another terminal:
# $ vim strategies/S6/.../AdaptiveTrendV11_NT.py  (change EMA period from 21 → 13)

[reload] Detected change in AdaptiveTrendV11_NT.py; reloading strategy class ...
  ✓ Class re-imported; state replayed from t=0
[t=0.000s] BTCUSDT  bar close=28350.50  gates: g1=PASS g7=PASS gvwap=FAIL reg_v11=PASS  → no entry
[t=1.000s] BTCUSDT  bar close=28367.20  gates: g1=PASS g7=PASS gvwap=PASS reg_v11=FAIL  → no entry  # different result with EMA=13
...
```

---

## 17. Appendix B — Cross-references to source documents

### B.1 Audit findings (AUD-###) referenced in this plan

Resolves to `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md` and `..._TODO_VERIFIED.md`.

- **AUD-001** (CRITICAL) — Orphan `NT-V3/strategy_actor/` tree — addressed in A.2.T1.
- **AUD-002** (CRITICAL) — `manager.py` 5,327 LoC monolith — addressed in A.3.T1 (LD-5).
- **AUD-003** (HIGH) — V2 dashboard 6,290 LoC dead — addressed in A.4.T1 (LD-20).
- **AUD-006** (MED) — MRO inconsistent — addressed in A.1.T6 (LD-18 (d)) + retroactive sweep (LD-36, IMP-1).
- **AUD-007** (CRITICAL) — Two parallel command sockets — addressed in A.3.T4.
- **AUD-008** (CRITICAL) — Docker-passthrough endpoints — partially addressed in A.4.T5; fully replaced by B+.1 CLI verbs (LD-B+1).
- **AUD-009** (HIGH) — telegram-relay metadata gap — addressed in W1.T3 (LD-7, LD-43).
- **AUD-019** (CRITICAL) — `live_trades` multi-writer — addressed in A.3.T2 (LD-6).
- **AUD-021** + **AUD-023** (HIGH) — `init-db.sh` swallows failures + no ledger — addressed in A.2.T3 (LD-17).
- **AUD-025** (HIGH) — ≥22 PG DSN resolvers — addressed in A.2.T2 (escalated to LD-24).
- **AUD-035** (CRITICAL) — `forbid_unknown_fields` missing — addressed in W1.T1 + A.1.T7 (LD-18 (a), LD-43).
- **AUD-036** (CRITICAL) — GATE_REGISTRY non-uniformity — addressed in A.1.T5 (LD-18 (c)).
- **AUD-037** (CRITICAL, FIRING NOW) — setup-host-dirs.sh hardcoded — addressed in W1.T2 (LD-43).
- **AUD-038** (HIGH) — 5 copy-pasted overlay loaders — addressed in A.4.T4.
- **AUD-039** (HIGH) — YAML/dataclass dual decl — addressed in B.1.T3 (LD-10).
- **AUD-040** (HIGH) — strategy_id 5-place agreement — addressed in A.1.T4 (LD-18 (b)).
- **AUD-046** (HIGH, FIRING NOW) — Binance -1003 storms — addressed in A.4.T2 (LD-8).
- **AUD-047** (HIGH) — No mixin signature snapshot — addressed in A.1.T6 (LD-18 (d)).
- **AUD-048** (MED) — 76 silent ImportError sites — addressed in A.3.T3.
- **AUD-049** (MED) — `nui_commands` idempotency — addressed in A.4.T3.
- **AUD-050** (MED, FIRING NOW) — metadata seed asymmetry — addressed in W1.T3.
- **AUD-051** (LOW, FIRING NOW) — `strategies` PG row health drift — partial in W1.T3; full in Phase B.
- **AUD-NEW-A** (HIGH) — Four platform docs cite orphan as canonical — addressed in A.2.T1 commit 1 (LD-19).

### B.2 Failure-mode families (FM-##) referenced in this plan

Resolves to `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/02_failure_modes_history.md`.

- **FM-01** Silent YAML drift — covered by AUD-035 + LD-43 + LD-18 (a).
- **FM-02** PG DSN resolver fragmentation — covered by AUD-025 + LD-24.
- **FM-03** Strategy_id 5-place agreement — covered by AUD-040 + LD-18 (b).
- **FM-04** GATE_REGISTRY non-uniformity — covered by AUD-036 + LD-18 (c).
- **FM-05** setup-host-dirs.sh hardcoded — covered by AUD-037 + LD-43.
- **FM-06** Cold-start -1003 storms — covered by AUD-046 + LD-8.
- **FM-07** Bridge/SDK substrate drift — covered by AUD-001 + AUD-NEW-A + LD-19.
- **FM-08** Mixin MRO drift — covered by AUD-006 + LD-18 (d) + LD-11.
- **FM-09** Telegram-relay metadata gap — covered by AUD-009 + LD-7 + LD-43.
- **FM-10** NUI command-socket fragmentation — covered by AUD-007.
- **FM-11** Mixin signature breakage — covered by AUD-047 + LD-18 (d).
- **FM-12** Migration drift — covered by AUD-021 + AUD-023 + LD-17.
- **FM-13** Manager monolith blast radius — covered by AUD-002 + LD-5 (no v2 manager in this plan; addressed structurally by carve, not rewrite).
- **FM-14** Read-only container + log-dir mismatch — covered by LD-43 W1.T2, including both strategy overlay log dirs and explicit platform service log dirs such as `logs/binance-data-updater` (2026-06-08 recurrence: data-updater restart loop from UID 65534 bind-mount ownership).
- **FM-15** live_trades multi-writer fan-in — covered by AUD-019 + LD-6 + LD-11.
- **FM-16** Silent `except ImportError` mask — covered by AUD-048 + LD-6 documented-exception pattern.
- **FM-17** Audit-driven false-positive churn — meta; covered by `feedback_multi_round_audits.md` + per-PR template.
- **FM-18** Cold-start ops residual — covered by LD-8 sidecar + A4.T6 supervisor wrapper (IMP-4).

**FM coverage: 17/17 addressed.** Note: in the original A→B→C plan, FM-13 was scheduled for full rewrite in C (LD-26); in this plan, FM-13 is addressed structurally by the 6-router carve only. The remaining ~5,300 LoC organized monolith is acceptable per `08_phase_b_endpoint_analysis.md §2.3` (well-organized, not a rewrite necessity).

### B.3 Complexity inventory items (L#-##) referenced in this plan

Resolves to `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/01_complexity_inventory.md`. (Same coverage as original plan; see `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md §15.B.3` for full enumeration.)

### B.4 Decision-document cross-references

The full evidence base for this plan lives at:

- `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md` (54 findings)
- `/home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md` (28 items, 5 P0)
- `/home/neelesh/NT-V3/docs/COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md` (10 IMP recommendations; IMP-1/2/3 are pre-execution blockers, IMP-4..10 in-flight refinements)
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/00_journey_today.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/01_complexity_inventory.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/02_failure_modes_history.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/03_redesign_option_A_incremental.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/04_redesign_option_B_aggressive.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/05_redesign_option_C_greenfield.md` (Phase C scope; deferred per this plan)
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/06_comparison_matrix.md`
- `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/07_roadmap_per_option.md`
- **`/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/08_phase_b_endpoint_analysis.md` — the endpoint analysis that drove the C-deferral decision; §6 defines B+; §8 defines C revisit triggers.**

### B.5 Feedback memory cross-references

The behavioural rules governing this plan execution live at `/home/neelesh/.claude/projects/-home-neelesh/memory/`:

- `feedback_nt_v3_operating_standards.md` (14 non-negotiable rules)
- `feedback_long_term_fixes.md` (always choose the architecturally correct fix)
- `feedback_design_before_code.md`
- `feedback_multi_round_audits.md`
- `feedback_verify_audit_findings_at_source.md`
- `feedback_audit_plus_playwright.md`
- `feedback_backtest_before_indicator_swap.md` (LD-22 rationale)
- `feedback_strategies_separate_repo.md`
- `feedback_keep_repos_synced.md`
- `feedback_pg_dsn_resolution.md` (FM-02 incident report)
- `feedback_sl_on_btc_bar_signature.md` (FM-11 incident report)
- `feedback_pg_drain_check_before_ddl.md` (FM-12 incident report)
- `feedback_verify_before_destroy.md`
- `feedback_verify_before_implement.md`
- `feedback_container_verification_before_push.md`
- `reference_nui_command_flow_architecture.md` (updated in A.3.T4)
- `reference_nt_v3_paths.md`

---

## 18. Appendix C — Phase C as future option

Phase C — Greenfield above strategy class — is **deferred indefinitely** per `08_phase_b_endpoint_analysis.md §5`. The user's stated constraint "most stable and robust without complete redesign" rules it out as a committed deliverable; this plan ends at B+.

**If C is revisited** (per §8.2 trigger conditions), the engineer:

1. Re-reads `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md §6` (the original Phase C plan; 16 weeks; ~80 dev-days; SDK + bridge + manager rewrite; 10 native migrations; LegacyStrategyAdapter sunset Month 6).
2. Re-runs the verified audit against the then-current codebase (the 2026-05-20 findings may have evolved).
3. Re-runs the endpoint analysis (`08_phase_b_endpoint_analysis.md` framework) against current operating metrics (especially KPI-D).
4. Proposes a fresh execution plan for user sign-off.

The full Phase C delivery (single-file `strategy.yaml` + `signal.py`; pure-Python async-first SDK; v2 bridge + v2 manager; CLI as fully primary surface; <1h time-to-first-stable-trade) remains technically feasible from any future state of the codebase. The cost (~80 dev-days; ~17–22 calendar weeks at shared FTE) and the risk (RC-1 "big rewrite trap" per `05_redesign_option_C_greenfield.md §9`) are both real and have not changed; what changes is whether the strategic priorities justify them.

---

## 19. Undocumented Changes (Discovered in Audit)

These are commits in `8dcbae92..HEAD` that happened in parallel to the complexity redesign. Some are now documented by their own design/audit/runbook files; they were not all explicit line items in the original A/B/B+ plan.

1. `[EXTERNAL — commit: f689de7]` `/debug/msgbus` was fixed to acquire a pooled DB connection before querying message-bus state. Document section: NONE in this plan. Evidence: diff artifact `/tmp/complexity_full_diffs/f689de7d9b978b1b0a2f0db6e34adb476d1a21a0.diff`.
2. `[EXTERNAL — commit: b41102b]` KPI-D first-stable-trade baseline snapshot was added as a weekly digest artifact. Documented in `docs/digests/digest_2026_05_30.md`. Evidence: diff artifact `/tmp/complexity_full_diffs/b41102b7261319c55676266f6ff4ece872a251c5.diff`.
3. `[EXTERNAL — commit: 2de7fc7]` Fleet-slot runner messages were rewritten into operator-readable language. Documented in Phase A digest as NT-V3 PR #40 at `docs/digests/digest_2026_06_01_phase_A_done.md:131`. Evidence: `runner/wait_fleet_slot.py:58` and `runner/wait_fleet_slot.py:243`.
4. `[EXTERNAL — commits: dc65495, 5a6bedd]` Redis memory alert thresholds were raised and the S4/S5 memory root cause was documented. Documented in `docs/REDIS_MEMORY_AUDIT_2026_05_31.md:1`, `docs/REDIS_MEMORY_AUDIT_2026_05_31.md:34`, and `docs/REDIS_MEMORY_AUDIT_2026_05_31.md:105`; runtime evidence in `ops/health-monitor/health_monitor.py:131` and compose env at `docker-compose.yml:667`.
5. `[EXTERNAL — commit: f5bca7a]` Migration-suite CI was unblocked by instrument-provider whitelist/doc README link updates. Document section: A4.T2 supporting hardening, not a standalone task. Evidence: diff artifact `/tmp/complexity_full_diffs/f5bca7a3f8b76375d78203eaee2ea41df7fe183f.diff`.
6. `[EXTERNAL — commit: 19e8383]` Telegram relay `FORCE_EXIT` canonical payload handling and operator-readable error strings were fixed. Document section: NONE in this plan; operationally related to command-bus safety. Evidence: `tests/test_kill_switch_daemon_force_exit_payload.py:1` and formatter/schema evidence in `ops/telegram-relay/event_schema.py:160`.
7. `[EXTERNAL — commits: fc760e7, 25fef92, 1bdd534]` Kill-switch daemon PG-native consecutive-loss logic, per-branch isolation, AST evasion hardening, and PnL-unit false-fire fix landed outside the complexity plan. Evidence: `ops/telegram-relay/kill_switch_daemon.py:160`, `ops/telegram-relay/pg_live_trades.py:197`, and `tests/test_kill_switch_pnl_units.py:257`.
8. `[EXTERNAL — commit: 4637300]` Telegram relay `TRADE_EXIT` formatter was widened to accept NT-native and legacy payload shapes. Evidence: `ops/telegram-relay/formatter.py:371`, `ops/telegram-relay/formatter.py:411`, and `tests/test_trade_exit_schema_fix.py:289`.
9. `[EXTERNAL — commit: 57b6d89]` `pg_trade_writer` symbol normalization was moved to the SDK boundary. Evidence: `nui/sdk/pg_trade_writer.py:69`, `nui/sdk/pg_trade_writer.py:221`, and `tests/test_pg_trade_writer.py:284`.
10. `[EXTERNAL — commit: 072d846]` Demo coverage was tightened by adding `DemoStrategyConfig` to the forbid gate and repointing the deploy rollback test. Evidence: `tests/test_forbid_unknown_fields_coverage.py:95` and diff artifact `/tmp/complexity_full_diffs/072d84613b57e518d0685e39de030810d305773d.diff`.
11. `[EXTERNAL — local-only commit: 77408b0]` Data-updater logging was made best-effort so a host log bind-mount permission failure no longer kills the process. This is now reconciled into W1.T2/FM-14, but it was not in the original 2026-05-20 plan and is not on refreshed `origin/main` as of 2026-06-09. Evidence: `ops/binance-data-updater/scripts/binance_data_refresh_loop.sh:36`, `ops/binance-data-updater/scripts/binance_data_refresh_loop.sh:49`, and working-tree follow-up at `scripts/setup-host-dirs.sh:58`.
12. `[EXTERNAL — commit: 3f81fda]` NautilusUIClient pause-state persistence landed as Phase E.2, a new parallel workstream after the original plan. Evidence: `nui/sdk/client.py:490`, `nui/sdk/client.py:716`, and `tests/test_sdk_pause_persistence.py:113`.
13. `[EXTERNAL — uncommitted documentation]` Phase F PostgreSQL hardening was added to this file from `postgres/audits/PG_AUDIT_01_2026-06-07.md`; the audit is present in the working tree but not committed in the audited range. Evidence: `postgres/audits/PG_AUDIT_01_2026-06-07.md:1` and this file §7.7.

## 20. Active Development Roadmap (Corrected 2026-06-10)

This section replaces the older consolidated remaining-work list. The correction is evidence-based and is supported by the roadmap audit at `docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`.

Current ruling:

- Phase B remains the correct simplification direction, but B.1 is **not accepted** while CLI validation/deploy tests are red and direct strategy validation fails on shared-mixin signature drift.
- Phase B.2/B.3 migrations are blocked until the P0 runtime and validation gates below are green.
- Phase B+ remains gated behind at least one proven composed-service strategy migration. Mutating lifecycle CLI verbs are blocked until command claiming is atomic/idempotent.
- Phase E remains active, but its remaining work must be converted into per-strategy, evidence-backed runtime fixes.
- Phase F is promoted ahead of B migrations where it protects live correctness, database health, and migration trust.
- No active NT-V3 Phase G plan was found. The only Phase G evidence found is stale/foreign lifecycle history, not a current NT-V3 roadmap phase. Do not schedule Phase G work unless a new signed plan defines it.
- Phase C remains deferred per §8 unless its trigger conditions fire and a fresh audit approves reopening.

### 20.1 P0 Runtime and Validation Blockers

| ID | Phase | Corrected TODO | Evidence | Definition of Done |
|---|---|---|---|---|
| RC-001 | Pre-B | Fix instrument-provider false-negative healthcheck. | `docker-compose.yml:587-618`; runtime healthcheck fails with `curl: not found` while `/health` returns 200. | Docker health and `/health` endpoint agree for one full health interval. |
| RC-002 / F-004 | F.4 | Repair migration 36 ledger drift and init-count test drift. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:269-288`; failing `test_schema_migrations_drift.py` and `test_init_file_count.py`. | Migration drift and init-count tests pass; live/fresh ledger policy is documented. |
| RC-003 | B.1 | Fix `ntv3 strategy validate` signature snapshot drift. | `tests/test_ntv3_cli_validate.py` / `tests/test_ntv3_cli_deploy.py` red; direct `ntv3 strategy validate s2-zvwap-strategy` fails after NS commit `15ccbb2`. | CLI validate/deploy tests pass and all fleet aliases validate. |
| RC-004 | Pre-B | Root-cause S4 RalliV1 reconciliation and missing health file before any S4 migration. | S4 logs show execution reconciliation failure, malformed JSON, `cached_qty=0`, `venue_qty=578`; `RalliV1_NT.py:75-80`. | S4 health, DB position, NT state, and venue state agree during soak. |
| RC-005 | Pre-B | Define and implement structured strategy health states instead of health-file-only assertions. | S2/S3/S4/S7/S8 Docker health failures; S4 TradingNode running while `/tmp/ralliv1_5m_health` is missing. | Health distinguishes process, NT node, bridge, last-bar, and execution-state failure. |
| RC-006 | Pre-B | Ship data-updater host-dir provisioning fix. | `scripts/setup-host-dirs.sh:58`, `tests/test_setup_host_dirs.py:17`, `docs/sys_docs/ARCHITECTURE.md:648`. | Data-updater starts with writable log directory and test coverage is committed. |

### 20.2 Phase B Completion Tasks

| ID | Priority | Corrected TODO | Dependencies | Definition of Done |
|---|---|---|---|---|
| B-001 | P1 | Reclassify B.1 as incomplete until CLI, parity, Settings, generated-config, and guide evidence is green. | RC-003 | This document no longer states B.1 is done without evidence. |
| B-002 | P1 | Make `nui/sdk/settings.py` load-bearing for new Phase B code paths first; do not broad-rewrite legacy strategy config reads yet. | B-001 | One explicit new path reads Settings with tests and no duplicate env default. |
| B-003 | P1 | Extend validation to detect no-op/unwired config fields before migrations. | RC-003, E-004 | Fleet validation reports no misleading active config keys. |
| B-004 | P1 | Produce a demo parity-harness run artifact before B.2 starts. | Historical data and CLI gate | Old/new demo strategy parity evidence is recorded. |
| B-005 | P1 | Correct strategy-author/operator docs after B.1 gates are true. | B-001 through B-004 | Docs match actual runtime and do not overstate completion. |
| B-006 | P1 | Migrate S6 first to composed services only after RC/B.1 gates pass. | RC-001 through RC-005, B-001 through B-004 | S6 v2 validates, passes 30-day parity, soaks one day beside v1, and has `--legacy-on` rollback. |
| B-007 | P1 | Re-sequence remaining B.2/B.3 migrations based on current health, Phase E, and Phase F blockers. | B-006, E/F blockers | No strategy migrates with unresolved P0 runtime or safety issue. |

### 20.3 Phase B+ Completion Tasks

| ID | Priority | Corrected TODO | Dependencies | Definition of Done |
|---|---|---|---|---|
| BP-001 | P1 | Split lifecycle CLI into read-only commands first (`status`, `logs`) and mutating commands later. | RC-003 | Read-only CLI output matches manager/Docker/runtime status. |
| BP-002 | P1 | Block `pause`, `resume`, `restart`, and `force-exit` until `nui_commands` claiming is atomic and idempotent. | F-003 | Duplicate consumer/retry tests prove each mutating command executes once. |
| BP-003 | P2 | Derive SDK helpers only after the first composed-service migration exposes repeated code worth extracting. | B-006 | Helpers remove more strategy code than they add and are covered by tests. |
| BP-004 | P2 | Add v1 deprecation warnings and `NT004` only after a v2 path exists. | B-006, BP-003 | New code cannot import old mixin APIs; existing live code still runs with warnings. |
| BP-005 | P3 | Defer `ntv3 dev` until CLI baseline and first migration are stable. | B-006, BP-001 | Local dev workflow has a separate smoke test and does not block runtime work. |

### 20.4 Phase E Completion Tasks

| ID | Priority | Corrected TODO | Evidence | Definition of Done |
|---|---|---|---|---|
| E-001 | P1 | Decide and implement the S1/S6 history fix: 12-month backfill, filter relax, or hybrid with behavioural disclosure. | `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:857`, `:866`; S1 YAML `min_history_months: 12`. | Candidate filtering/calibration has an expected, tested outcome. |
| E-002 | P1 | Validate E.2 pause persistence across restart, not only by unit test. | Commit `3f81fda`; `nui/sdk/client.py:490`, `nui/sdk/client.py:716`. | Pause state survives restart in a demo/runtime validation. |
| E-003 | P1 | Separate instrument-provider health repair from the Binance `-1003` operator/network plan. | `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:859`, `:868`; RC-001 evidence. | Real `-1003` evidence remains after healthcheck false-negative is removed, or the item is closed. |
| E-004 | P1 | Build a per-strategy gate truth table mapping code gate, config key, active/no-op status, and expected backtest state. | Strategy YAML no-op/unwired gates in S1/S5/S6/S7/S8/S11. | No strategy can be silent due to an undocumented gate. |
| E-005 | P1 | Trace S5/S8 Elliot fill-to-`live_trades` writer gap and strategy-id collision risk. | Phase E finding at `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:860`, `:870`. | NT fill produces the expected `live_trades` row and PnL/UI visibility. |

### 20.5 Phase F Completion Tasks

| ID | Priority | Corrected TODO | Evidence | Definition of Done |
|---|---|---|---|---|
| F-001 | P0 | Fix `portfolio_stats` upsert/index/retention. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:65-110`. | Row growth is bounded and dashboard/risk queries use indexes instead of full scans. |
| F-002 | P0 | Fix NULL `pnl_usdt` close rows and enable risk-state persistence across all fleet configs. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:17-18`; `ns4dca_ctl_nt_config.yaml:288`. | Closed trades carry kill-switch PnL data and halt/HWM state survives restart. |
| F-003 | P0 | Make command claiming atomic and idempotent before B+ mutating CLI. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:383-395`; old `op_id UNIQUE` TODO. | Duplicate consumers/retries cannot double-execute a command. |
| F-004 | P0 | Fix reports endpoint schema drift and migration CI drift. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:21`, `:265`, `:269-288`. | `/reports/positions` returns 200 and migration tests pass. |
| F-005 | P1 | Add missing concurrent indexes for `nui_commands`, `equity_snapshots`, `candles`, `funding_rates`, and `live_trades`. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:292-361`, `:365-379`, `:985-999`. | Target query plans use the intended indexes. |
| F-006 | P1 | Add retention for commands, events, equity snapshots, notifications, audit, strategy events, and component state logs. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:39-42`, `:292-313`. | Aged rows are pruned by tested jobs. |
| F-007 | P2 | Stage DB security hardening: RLS, privileges, sensitive NOTIFY payloads, API exception leakage, audit hash chain. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:52-57`. | Cross-strategy data exposure is removed without breaking live writes. |
| F-008 | P2 | Split long-term schema hardening into small migrations: financial NUMERIC, FKs, CHECKs, unique constraints, pooling. | `postgres/audits/PG_AUDIT_01_2026-06-07.md:45-49`. | Each migration has tests and rollback. |

### 20.6 Phase G Status

| ID | Priority | Corrected TODO | Evidence | Definition of Done |
|---|---|---|---|---|
| G-001 | P3 | Mark Phase G as missing/stale, not active NT-V3 work. Do not schedule Phase G tasks without a new signed plan. | Active phases A/B/B+/D and cancelled C are documented at `docs/PHASE_B_README.md:9-18`; no active Phase G source was found. | Roadmap has no phantom Phase G tasks. |

### 20.7 Cross-Cutting Complexity Rules

1. Do not add SDK helpers, managers, adapters, or generic abstractions unless they remove more concrete code than they add.
2. Do not migrate a strategy while its health, reconciliation, PnL, config, or command path has a P0 blocker.
3. Do not treat a documented fix as complete unless it is present in code, wired into the runtime path, and validated by tests or runtime evidence.
4. Do not use B+ polish work to paper over B migration or Phase F correctness failures.
5. Keep Phase D deferred until B+ signoff unless a new signed decision changes the order.

---

*End of plan.*

*This plan is one file. It is not the implementation; it is the contract for the implementation. Every PR shipped against it cites the section (`§X.Y.Z`) it executes and the locked decision (`LD-N` or `LD-B+N`) it consumes. Every milestone report verifies the acceptance criteria (LD-40) against live measurements. Every cancel/pivot gate (LD-29) has a verifiable assertion. The destination is Phase B+ done at `v0.B+`; Phase C is deferred and may be revisited per §8 trigger conditions.*
