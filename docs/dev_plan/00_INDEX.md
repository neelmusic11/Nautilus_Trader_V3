# NT-V3 Development Plan — Phase-Split Index & Status Dashboard (2026-06-11)

> **This directory is the per-phase working split of the canonical plan** `../NT_V3_CANONICAL_DEVELOPMENT_PLAN_2026_06_11.md` (3,014-line assembled master, itself carrying the two superseded source plans as PART 3/PART 4). The split lets each phase be developed and checked individually without losing context. **Nothing here paraphrases the master — each phase file carries the relevant master content verbatim by line range, under an authored execution header.**
>
> **SINGLE STATUS SOURCE OF TRUTH = the dashboard in this file (§Dashboard).** Phase files do not duplicate status. Governed by `NT-V3/CLAUDE.md` §1 (2×2 review + human checkpoint), §5 (ten anti-drift rules), §6 (living operating state). Cross-session tracker memory: `project_redesign_execution_plan_2026_06_10.md`.

## How to use
1. Read `CLAUDE.md` §1/§5/§6 + this index.
2. Start at the lowest-numbered milestone that is not green-with-artifacts (currently **Milestone 0**, file `01_MILESTONE_0_AND_REARM.md`).
3. Open that phase's file, execute each item under the 8-step loop, record the runtime-evidence artifact, then update THIS dashboard.
4. A milestone cannot start until the prior is green WITH artifacts (rule: fixed milestone order).

## Phase files
| File | Phase | Milestone | Role |
|---|---|---|---|
| `01_MILESTONE_0_AND_REARM.md` | M0 + Re-Arm | M0 / M6 | Blackout + forensic capture (DO FIRST); Re-Arm runtime-soak landing |
| `02_PRE_B_P0_RUNTIME_GATES.md` | Pre-B P0 | M1–M2 | RC-001, RC-004, RC-005, RC-006 (runtime-truth gates) |
| `03_PHASE_A.md` | A | done | Stabilise foundations — SIGNED OFF (reference + residuals) |
| `04_PHASE_B.md` | B | M4–M5 | Reshape the seams: B.1 gates, B.2/B.3 migrations, LD-RD-2 forks, Track 2 foldins |
| `05_PHASE_BPLUS.md` | B+ | M6 | Ergonomic polish: lifecycle CLI, SDK helpers, deprecation, dev |
| `06_PHASE_C_DEFERRED.md` | C | deferred | Deferred; trigger conditions only |
| `07_PHASE_D.md` | D | post-B+ | Safety-first strategy boot (formerly B.0) |
| `08_PHASE_E.md` | E | parallel | Chronic zero-trades resolution + `-1109` cap relation |
| `09_PHASE_F.md` | F | M1–M3 | PostgreSQL hardening (promoted ahead of B migrations) |
| `10_PHASE_G.md` | G | post-B+ | WS-exclusive reconciliation — DEFINED-but-UNSIGNED (author signed plan first) |
| `11_TRACK3_GHOST_PREVENTION.md` | Track 3 | post-B+ | Universal ghost-position prevention (27 ghosts / G1–G7) |

## §Dashboard — item status (UPDATE HERE ONLY; evidence-backed per rule 1)

Legend: ☐ not started · ◐ code-complete/runtime-unproven · ✅ done-with-artifact · ⛔ blocked.

| ID | Phase | Milestone | Status | Runtime-evidence artifact (path) | Notes |
|---|---|---|---|---|---|
| M0 capture | M0 | M0 | ✅ | `docs/sys_docs/_forensics/2026-06-11/` (MANIFEST.md + s4/ rate1003/ uds_cap/ health/ + shutdown_log.txt) | DONE 2026-06-11. Steps 0.1–0.4 read-only capture written; Step 0.5 operator-confirmed sequential shutdown executed (all 9 strategies Exited 0; platform PG/manager/data-updater/instrument-provider/redis/cdc/backups UP). **FREEZE DECLARED.** Binance acct to be reset at Re-Arm (open positions not reconciled). |
| RC-001 | Pre-B | M1 | ✅ | `docs/sys_docs/_evidence/RC-001_healthcheck_proof_2026-06-11.txt` (sidecar healthy, FailingStreak 0) + `tests/test_rc001_instrument_provider_healthcheck.py` (10 pass) | DONE 2026-06-11. Replaced curl healthcheck (curl absent from python:3.12-slim → permanently unhealthy, streak 30210) with `ops/instrument_provider/healthcheck.py` mTLS probe (requests, healthcheck cert, fail-closed; no OS pkg added). Also fixed stale plaintext Dockerfile probe. 2×2: R1 adversarial found C1(localhost vs prod SAN, CRIT)/H1/H2 — all closed; R2 merge-ready. Operator decisions: python/requests probe (not curl), keep liveness parity. Offline-proven (rebuild + force-recreate; platform service, no fleet dep). |
| RC-002/F-004a | F | M1 | ✅ | `tests/test_schema_migrations_drift.py` + `tests/test_init_file_count.py` = 39 pass; `sync --check` exit 0 | DONE 2026-06-11. Added canonical ledger tail to `36_nui_commands_status_check.sql` (only drifted file, via sync script, md5 `01261746…`); bumped `EXPECTED_COUNT` 37→38 (file 36 = net-new PR #18; 37 intentionally renumbered→38/39 per b0c414d, verified). 2×2: diff clean; adversarial found MEDIUM — **Re-Arm PG reset MUST be a destructive volume wipe, NOT init-db.sh re-apply** (live ledger carries stale pre-rename 36/37 rows ON CONFLICT can't reconcile); §A3 hardened in all 3 plan docs. Live-DB ledger drift is a Re-Arm concern (freeze: not touched). |
| F-004b | F | M1 | ✅ | `docs/sys_docs/_evidence/F-004b_positions_report_2026-06-11.txt` (live-schema EXPLAIN) + `tests/test_f004b_positions_report_entry_ts.py` (4 pass) | DONE 2026-06-11. `reports.py` positions query `ORDER BY opened_at`→`entry_ts DESC NULLS LAST, id DESC` (live_trades has no opened_at → was 500). Extracted `_build_positions_sql()` for testability; carve gates still 6/6. 2×2: adversarial CLEAN, sibling-endpoint sweep found no other phantom-column bugs, entry_ts matches pg_healer convention. |
| RC-003 | B.1 | M1 | ✅ | `tests/snapshots/mixin_signatures.json` (+1 line) + 23 CLI tests pass (`test_ntv3_cli_validate.py`/`test_ntv3_cli_deploy.py`) | DONE 2026-06-11 (commit cd2b656). Cross-repo atomic (rule 10): NS `main` FF'd to `15ccbb2` + **PUSHED to origin/main** (the `_sl_reg_warn_warmup` contract is now canonical everywhere); NT-V3 snapshot regenerated via sanctioned `UPDATE_MIXIN_SIGNATURE_SNAPSHOT=1` (+1 line only, no masked drift). Gate NOT relaxed. Operator (LD-RD-2): reg_v11_enabled=false on S2/S3/S7/S8+demo is the Re-Arm baseline. **Follow-ups (HIGH-1/MED-1): structural pin/vendor of the NS contract + make the gate CI-blocking — gate still reads unpinned NS working tree.** |
| RC-006 | Pre-B | M1 | ✅ | `scripts/setup-host-dirs.sh` + `tests/test_setup_host_dirs.py` + `tests/test_log_dirs_match_strategies.py` (107 session gates pass); host `./logs` all 1000:1000 | DONE 2026-06-11 (commit 29e3ab9). Expanded from the 1-line data-updater fix to the full FM-14 **class** fix (operator-approved): provisioned `./data/redis` + `./logs/backups` (backup-scheduler su-exec writer) + data-updater; aligned the 3 divergent overlay mounts to their stems (operator-local — `strategies.d/*.yml` are git-ignored BYOS config); greened the RED `test_log_dirs_match_strategies.py` + added a **compose-derived completeness guard** (drift-proof, teeth-proven) replacing the curated-allowlist anti-pattern; fixed an order-dependent rc001 test-pollution flake; linked the 3 now-tracked plan docs in README. 2×2: R1 found redis/overlay/RED-gate; R2 found backup-scheduler + allowlist anti-pattern; R3 clean. |
| RC-004 | Pre-B | M2 | ⛔ |  | repro from M0 capture; soak→Re-Arm |
| RC-005 | Pre-B | M2 | ☐ |  | structured health; agreement→Re-Arm |
| F-002 | F | M2 | ☐ |  | pnl_usdt + risk persistence |
| F-001 | F | M2 | ☐ |  | portfolio_stats upsert/index/retention |
| F-003 | F | M2 | ☐ |  | atomic command claim |
| F-005 | F | M3 | ⛔ |  | indexes (after F-004) |
| F-006 | F | M3 | ⛔ |  | retention |
| B-001..B-005 | B.1 | M4 | ⛔ |  | gate status / settings / no-op / parity / docs |
| B-003/E-004 | B/E | M4 | ⛔ |  | gate truth table |
| B-004 | B.1 | M4 | ⛔ |  | golden parity artifact |
| B-006 | B.2 | M5 | ⛔ |  | S6 migration, delete-in-same-window |
| B-007 | B.2/B.3 | M6 | ⛔ |  | remaining migrations, per-strategy LD-RD-2 |
| BP-001 | B+ | M6 | ⛔ |  | read-only lifecycle CLI |
| BP-002 | B+ | M6 | ⛔ |  | mutating CLI (after F-003) |
| BP-003/004/005 | B+ | M6 | ⛔ |  | helpers / deprecation / dev |
| E-001 | E | parallel | ⛔ |  | S1/S6 history policy |
| E-002 | E | parallel | ◐ |  | pause persistence runtime proof |
| E-003 | E | parallel | ⛔ |  | -1003 vs health (after RC-001) |
| E-005 | E | parallel | ⛔ |  | Elliot writer gap |
| F-007/F-008 | F | post-corr | ⛔ |  | security / schema hardening |
| Phase G | G | post-B+ | ⛔ |  | author signed WS-recon plan first (§E4) |
| Track 3 | T3 | post-B+ | ⛔ |  | ghost prevention C1–C5 |
| Phase D | D | post-B+ | ⛔ |  | safety-first boot |

---

## Active layer carried verbatim from the canonical master (discipline + locked decisions + milestones + expanded scope)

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

---

> The two PARTS below are the source documents, carried **verbatim and unmodified** for full detail and forensic continuity. Per the PRECEDENCE RULE, where they conflict with the active layer above (especially on live-fleet restarts/soaks, the per-strategy "preserve behavior" default, and Phase G status), **the active layer wins.**


---
