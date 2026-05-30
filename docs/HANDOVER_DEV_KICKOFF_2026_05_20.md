# Development Kickoff Handover — NT-V3 Complexity Redesign A → B → B+

**Date written:** 2026-05-20
**Purpose:** Self-contained prompt for the next Claude session to start the development process. Reader does NOT need prior conversation context — every reference is to an on-disk file.
**Audience:** Future-Claude-as-engineer (you), executing the redesign plan.

---

## 1. What this project is

NT-V3 is a NautilusTrader-based crypto futures trading platform with 10 live strategies running across 11 containers on a shared host. The codebase comprises two repos:

- **`/home/neelesh/NT-V3/`** — custom platform layer (manager, bridge, SDK, NUI, runner). Excludes vendored `nautilus_core/`.
- **`/home/neelesh/Nautilus_Strategies/strategies/`** — live-repo strategy code (10 active strategies + 1 demo template).

The platform is a "BYOS plug-in" architecture: NT-V3 ships zero strategies; operators register strategies via `strategies.d/<alias>.yml` overlay files that bind-mount strategy code into a shared `nt-v3-nautilus-runner` image.

## 2. Project state on 2026-05-20

Over the preceding session, this work was completed:

1. **Verified audit** (`AUDIT_NT-V3_2026_05_20_VERIFIED.md`) — 54 findings, 40 VERIFIED · 11 PARTIALLY-VERIFIED · 1 DOWNGRADED · 1 REFUTED.
2. **Lifecycle complexity package** (`lifecycle_complexity_2026_05_20/`) — 9 docs covering the real journey (median 13 follow-up commits per strategy add), 17 failure-mode families (10 firing in production), 22 ACCIDENTAL complexity items, and 3 redesign options.
3. **Endpoint analysis** (`lifecycle_complexity_2026_05_20/08_phase_b_endpoint_analysis.md`) — concluded that A + B is sufficient for "stable and robust" and Phase C is deferred indefinitely with explicit revisit triggers.
4. **Canonical execution plan** (`COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`, 1,459 lines, 17 sections) — A → B → B+, ~110 dev-days, ~28-33 calendar weeks at shared FTE.
5. **Canonical TODO** (`AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md`, 328 lines) — 40 active items (3 P0-pre + 5 P0 + 24 P1 + 8 P2).
6. **Plan audit** (`COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md`) — scored A=81, B=76, B+ implicit, plan-wide execution readiness 73 → projected 80 after 3 pre-execution improvements (IMP-1, IMP-2, IMP-3).

**Phase C is DEFERRED.** Do not pursue it. Triggers to revisit C are in `08_phase_b_endpoint_analysis.md §7`.

## 3. Canonical files (the only ones you should act on)

```
/home/neelesh/NT-V3/docs/
├── COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md     ← AUTHORITATIVE plan (1,459 lines, 17 §)
├── AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md             ← AUTHORITATIVE TODO (328 lines, 40 items)
├── AUDIT_NT-V3_2026_05_20_VERIFIED.md                   ← Source-of-truth audit (54 findings)
├── COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md         ← Plan audit (10 IMP improvements)
└── lifecycle_complexity_2026_05_20/                     ← Background research
    ├── 00_journey_today.md
    ├── 01_complexity_inventory.md
    ├── 02_failure_modes_history.md
    └── 08_phase_b_endpoint_analysis.md                  ← Why C is deferred + B+ definition
```

Superseded forensic records (do NOT act on):
- `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md` (original A→B→C plan)
- `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md` (original A→B→C TODO)
- `lifecycle_complexity_2026_05_20/{03,04,05,06,07}_*.md` (per-option redesign details)

## 4. Plan envelope — what you're executing

| Phase | Scope | Dev-days | Calendar @ shared FTE | Status |
|---|---|---:|---|---|
| **Pre-execution** | IMP-1 (capacity audit), IMP-2 (cross-cutting authoring), IMP-3 (KPI scripts) | ~6 | ~1 week | **MUST close before Week 1** |
| **A — Stabilise foundations** | 5 P0s, 4 CI gates retroactive, delete 18,200 LoC, manager carve, Alembic ledger, sidecar | ~37 | ~10-12 weeks | Cut tag `v0.A` at A-done |
| **B — Reshape the seams** | Pydantic v2 Settings singleton, ntv3 CLI MVP, dataclass-as-truth + auto-YAML, mixin → composition, migrate all 10 strategies with parity gate | ~60 | ~15-17 weeks | Cut tag `v0.B` at B-done |
| **B+ — Ergonomic polish** | Full CLI lifecycle verbs, SDK helpers (-40% LoC), @deprecated warnings, ntv3 dev hot-reload | ~12-14 | ~3-4 weeks | Cut tag `v0.B+` at B+-done |
| **C — Greenfield rewrite** | n/a | — | — | **DEFERRED — do not execute** |

Each phase has a strict cancel/pivot gate at the midpoint (LD-29) and explicit acceptance criteria (LD-40). User sign-off in writing required at A→B and B→B+ boundaries (LD-30).

## 5. First action — pre-execution improvements (close BEFORE Week 1)

Read these in order before touching code:

1. Read [`COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`](COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md) sections 1-3 (executive summary + headline transformation + 44+4 locked decisions).
2. Read [`AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md`](AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md) — the 3 pre-execution items at the top.
3. Read [`COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md`](COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md) §9 — full text of IMP-1, IMP-2, IMP-3.

**Then close the 3 pre-execution items:**

| Item | What to do | Effort |
|---|---|---|
| **IMP-1** Resolve Week 1 capacity gap | Verify the LD-36 retroactive sweep is sequenced into Weeks 2-3 (NOT Week 1). Confirm the plan reflects this. Audit: read §4.1 + §4.2 of the canonical plan; the sweep should appear in A1.T6 + A1.T7, not in §4.1 Week 1. If anything is misaligned, propose a 1-paragraph correction and ask the user. | 1 hour audit |
| **IMP-2** Add §9.6 cross-cutting concerns | Author a new section §9.6 in the canonical plan covering: (a) `ntv3` CLI auth (Argon2 + per-action role, `~/.ntv3/credentials`); (b) shared instrument sidecar TLS + mutual cert; (c) Prometheus metrics per new component; (d) `OPS_RUNBOOK_v2.md` for on-call triage; (e) host capacity baseline (sidecar +100 MB RAM, cloned PG +5 GB disk, v2 manager +200 MB RAM during cohabitation). Then schedule the implementation across A.4, B.1, and B+.1. | 2 dev-days authoring + ~5 dev-days implementation (distributed) |
| **IMP-3** Build A1.T8 KPI instrumentation | Author 4 scripts named in LD-38: `scripts/kpi/kpi_a_followup_commits.sh` (median follow-up commits per add), `kpi_b_fm_firing.py` (FM-## firing patterns), `kpi_c_remediation_ratio.sh` (eng remediation hours), `kpi_d_first_stable_trade.sql` (time-to-first-stable). Also create `tests/fm_patterns.yaml` with one regex per FM family (FM-01 through FM-18). | ~3.5 dev-days |

**Acceptance for "pre-execution done":** all 3 items shipped + user sign-off in writing before Week 1 begins.

## 6. Week 1 P0 sprint (per LD-43; ~3 dev-days)

After pre-execution closes, the first 3 PRs are the firing-now P0s. These are time-locked to Week 1 because the incidents are firing in production right now:

| PR | What to ship | Source citation | Effort |
|---|---|---|---|
| **W1.T1** | `forbid_unknown_fields=True` on every `StrategyConfig` (8 strategies + 2 shared). Run `python -m strategies.shared.validate_yamls --strict` across all live YAMLs BEFORE flipping the flag in any single Config; fix uncovered typos in the same PR. | AUD-035 + LD-43 + canonical plan §4.1.1 | 1 dev-day |
| **W1.T2** | `setup-host-dirs.sh` overlay-glob autodiscovery + one-shot `sudo chown` of the 6 currently-`root:root` log dirs (s2/s3/s4/s5/s7/s8). | AUD-037 + LD-43 + canonical plan §4.1.2 | 0.5 dev-day |
| **W1.T3** | Drop `_load_strategy_yaml` from `ops/telegram-relay/queries.py` (~120 LoC). Route `/strategy_config <sid>` through manager's `/api/v1/strategies/{sid}/metadata`. Backfill 7 metadata keys for the 9 strategies with sparse rows. | AUD-009 + LD-7 + LD-43 + canonical plan §4.1.3 | 1 dev-day |

Each PR uses the per-PR template in canonical plan §14 (cite source AUD/FM/LD, acceptance assertion, rollback note, doc update per LD-37, test plan, CI gates touched, source verification per `feedback_verify_audit_findings_at_source.md`).

## 7. Execution rules (non-negotiable)

These rules apply to every PR through Phase A, B, and B+. They derive from the locked decisions:

### 7.1 Citation requirement (LD-18 + `feedback_verify_audit_findings_at_source.md`)

Every claim in every PR description, commit message, and code comment cites a source: AUD-### + file:line, FM-## + section, LD-## + plan section, or L#-## from `01_complexity_inventory.md`. Unsourced claims are rejected at review.

### 7.2 Same-PR doc updates (LD-37)

If your code change makes any section of `docs/sys_docs/ARCHITECTURE.md`, `STRATEGY_ARCHITECTURE.md`, `GATE_REGISTRY.md`, `MIXIN_ORDER.md`, `STRATEGY_AUTHORING_GUIDE.md`, or `OPERATOR_GUIDE.md` stale, you update those sections in the SAME PR. CI lint (added in Phase A) fails if a known-stale section isn't touched alongside relevant code.

### 7.3 Per-PR rollback (LD-31)

Every PR is short-lived (≤3 days from open to merge) and independently reversible. `git revert <SHA>` must restore the prior state with no irreversible schema migration. If a schema change is involved, the Alembic migration must have a `downgrade()` path.

### 7.4 CI gates blocking merge (LD-18)

Once Phase A.1 lands the 4 mandatory CI gates, every PR must pass:
- `tests/test_forbid_unknown_fields_coverage.py` (gate a)
- `tests/test_w_strategy_id_agreement.py` (gate b)
- `tests/test_w_gate_registry_uniformity.py` (gate c)
- `tests/test_mixin_mro_canonical.py` + `tests/test_shared_mixin_signatures.py` (gate d)

From Phase B onward, per-strategy parity gates (`tests/migration/test_<strategy>_parity.py`) also block merge for strategy-touching PRs.

### 7.5 Real PG for integration tests (LD-33)

No mocks for DB-touching tests. Use `testcontainers-python` to spin up a real Postgres for every integration test session. Slower (~30s session startup) but eliminates the mock/prod divergence class that has caused production incidents.

### 7.6 Per-strategy `--legacy-on` flag preserved through B+ (LD-31)

During Phase B's migrations (B.2 + B.3), each migrated strategy retains a `NT_V3_LEGACY_ON_<alias>=1` env var that re-enables the v1 code path. Preserved through B+ as ongoing safety. Becomes a no-op only if/when Phase C ships (which is deferred).

### 7.7 Migration environment isolation (LD-42)

All parity soaks and migration testing run against:
- Separate demo Binance account (testnet, `BinanceEnvironment.DEMO`)
- Cloned live PG (daily snapshot via pgBackRest into `nt-v3-postgres-clone` container)

Zero live PnL risk during migration. Only after backtest parity + 1-day soak passes do you cut a strategy over to live.

## 8. Cancel/pivot rules (LD-29)

Each phase has a verifiable mid-point gate. If the gate fails, STOP and triage.

| Phase | Gate week | Assertion | Action if failed |
|---|---|---|---|
| Phase A | Week 6 | `forbid_unknown_fields` shipped AND Alembic applied | Engineer writes 1-page triage memo; user decides: extend A by 2 wk / parallel polish / pause |
| Phase B | Week 6 of B | ≥1 strategy migrated successfully with backtest parity + 1-day soak | Engineer writes triage memo; user decides: extend B.2 / drop mixin collapse / STOP and accept A as final |
| Phase B+ | Week 2 of B+ | CLI lifecycle extension (B+.1) working end-to-end on a demo strategy | Triage memo; if it slips 2 wk, abandon B+ |

## 9. Progress reporting (LD-32)

**Weekly digest** every Friday at `/home/neelesh/NT-V3/docs/digests/digest_YYYY_MM_DD.md`. Template in canonical plan §7.2. Covers:
- 4 KPIs this week (KPI-A median follow-up commits, KPI-B FM families firing, KPI-C remediation ratio, KPI-D time-to-first-stable-trade)
- Tasks shipped, tasks slipping, decisions sent to user
- Risks surfaced this week
- Cancel/pivot status
- Next week's planned shipping

**Milestone reports** at each phase boundary at `/home/neelesh/NT-V3/docs/digests/milestone_phase_X_done.md`. User signs off in writing per LD-30 before next phase begins.

## 10. KPI targets (LD-38)

Track all 4 weekly. Targets at each phase boundary:

| KPI | Today | Phase A target | Phase B target | Phase B+ target |
|---|---:|---:|---:|---:|
| **KPI-A** Median follow-up commits per new-strategy add | 13 | ≤5 | **≤3** (reconciled per IMP-5) | **≤2** |
| **KPI-B** FM-## families firing/wk (of 17) | 10 | ≤6 | ≤4 | **≤2** |
| **KPI-C** Remediation hours ratio | ~33% | ≤25% | ≤15% | **≤10%** |
| **KPI-D** Median time-to-first-stable-trade | 4-7 days | ~3 days | ~1 day | **~1 day** (B+ doesn't materially change first-trade time; helpers reduce dev iteration not first-trade) |

KPI instrumentation scripts are IMP-3 (must close pre-execution). Without them, the LD-40 acceptance criteria are not mechanically verifiable.

## 11. Branching strategy (LD-41)

- **Trunk-based** with short-lived feature branches (`feat/<descr>`, `fix/<descr>`, `migrate/<alias>`).
- **Per-phase tags:** `v0.A.0` (cut on day 0 of Phase A), `v0.A` (Phase A done), `v0.B` (Phase B done), `v0.B+` (Phase B+ done). No `v0.C` (deferred).
- **Per-phase soft-revert branches:** `revert/phase_a`, `revert/phase_b`, `revert/phase_bplus` opened at start of each phase as mass-rollback safety nets.

## 12. The 3 ESSENTIAL items you must NOT touch

Per canonical plan §10.5 (preserved from original):

1. **Bridge actor permanence** — `WS3_OPTION_E_PLAN.md §0.2` lists 6 architectural rationales (independent failure domains, different cadences, forensic redundancy, strategy-friendly schema, log-truth filter ownership, ~zero op cost). The bridge stays. Phase A rewrites internal flow; the bridge as a concept stays.
2. **Container-per-strategy topology** — independent OOM domains are non-negotiable for live trading. The Binance instrument-load problem (FM-06) is solved by the shared sidecar (LD-8), NOT by collapsing containers.
3. **5-input universe union** — each input serves a distinct product requirement (explicit list, PG-discovery, symbol_map, reconciliation, market_cap/RC1 filter). Collapsing any one drops a real feature.

If you find yourself questioning these, stop and consult the user.

## 13. Onboarding docs you'll ship (LD-44)

Two new files maintained throughout the plan. Each gets versions at phase boundaries:

- `/home/neelesh/NT-V3/docs/STRATEGY_AUTHORING_GUIDE.md` — v1 (A-done) covers today's 4-step ritual with loud-fail behaviors; v2 (B-done) covers `ntv3 strategy new/validate/deploy` + dataclass-as-truth + composed services; v2.1 (B+-done) covers SDK helpers + `ntv3 dev` hot-reload.
- `/home/neelesh/NT-V3/docs/OPERATOR_GUIDE.md` — v1 (A-done) covers dashboard ops with V2 dashboard gone + Alembic ledger live; v2 (B-done) covers `ntv3` CLI MVP alongside dashboard + `--legacy-on` rollback; v2.1 (B+-done) covers full CLI lifecycle.

Ship the relevant version in the same PR as the feature it documents (LD-37 cadence).

## 14. Reference: the 44 + 4 locked decisions

The full decision register is in `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md §3`. Quick index:

- **LD-1 to LD-4** — cross-cutting (capacity, envelope, disruption tolerance, UX north star)
- **LD-5 to LD-8** — Phase A high-level (manager carve, single-writer, telegram fix, sidecar timing)
- **LD-9 to LD-12** — Phase B high-level (Pydantic v2, YAML retention, mixin retirement, CLI scope)
- **LD-13 to LD-16** — Phase C high-level (DEFERRED — do not act on)
- **LD-17 to LD-20** — Phase A details (Alembic, CI gates, orphan deletion, V2 dash sunset)
- **LD-21 to LD-24** — Phase B details (migration order, parity strictness, deploy.toml, Settings singleton)
- **LD-25 to LD-28** — Phase C details (DEFERRED)
- **LD-29 to LD-32** — Governance (cancel rules, sign-off, rollback, progress comms)
- **LD-33 to LD-36** — Testing & CI (testcontainers, parity harness, ntv3 dev, retroactive gates)
- **LD-37 to LD-40** — Docs/KPIs/secrets/acceptance
- **LD-41 to LD-44** — Operational (branching, migration env, P0 sprint, onboarding docs)
- **LD-B+1 to LD-B+4** — Phase B+ (full CLI lifecycle, SDK helpers, @deprecated, ntv3 dev hot-reload)

## 15. Operator notes — how to interact with the user

- User has approved the A→B→B+ scope explicitly. Phase C deferral is explicit.
- User wants concrete deliverables, not exploration. Be biased toward action once pre-execution closes.
- User reads weekly digests. Keep them 1 page; include only what's actionable.
- User signs off in writing at A→B and B→B+ boundaries. Don't proceed without the written sign-off.
- User has memory access to past audits + decisions. Reference them by file path; don't reproduce.
- User has explicitly preferred verbose evidence ("absolute detail" was a recurring instruction). Cite generously.
- User has accumulated ~22 feedback memory files at `/home/neelesh/.claude/projects/-home-neelesh/memory/feedback_*.md`. Read them before any pattern-change. Especially:
  - `feedback_verify_audit_findings_at_source.md` (cite + verify at source)
  - `feedback_long_term_fixes.md` (no quick patches; do it right)
  - `feedback_backtest_before_indicator_swap.md` (95% threshold workflow)
  - `feedback_pg_dsn_resolution.md` (the DSN incident class)
  - `feedback_sl_on_btc_bar_signature.md` (the mixin signature drift class)
  - `feedback_pg_drain_check_before_ddl.md` (drain check before DDL)
  - `feedback_container_verification_before_push.md` (verify after rebuild)
  - `feedback_audit_knowledge_sources.md` (cite NT-core source)

## 16. First message to send to the user when you start

```
I've read the canonical plan and TODO. Pre-execution begins.

Today I will close [IMP-1 | IMP-2 | IMP-3] — pick one and explain why
you're starting there. The other two will follow this week.

Once all 3 pre-execution items are signed off, Week 1 P0 sprint begins
with AUD-035 forbid_unknown_fields.

I'll publish the first weekly digest on Friday.
```

Don't ask permission to start. Ask for the user's preferred sequencing of IMP-1/2/3 if uncertain (IMP-1 is fastest and unblocks the others; IMP-3 unblocks KPI measurement; IMP-2 is the deepest).

---

## 17. Self-test before starting

Before writing your first PR, verify you can answer these:

1. What's the difference between the canonical plan (`..._A_B_BPLUS_...`) and the superseded plan (`COMPLEXITY_REDESIGN_PLAN_2026_05_20.md`)?
2. Why is Phase C deferred? What 5 triggers would re-open it?
3. What's the per-PR template? Where is it defined?
4. What's the cancel/pivot rule for Phase A?
5. What's the canonical resolver for PG DSN after Phase A? Where is it imported from?
6. What's the difference between LD-22 (parity test) and LD-3 (1-day soak)?
7. Which 4 CI gates are mandatory from Phase A.1 onward? What files define them?
8. What are the 3 ESSENTIAL items that must NOT be removed?
9. What's the migration order for the 10 live strategies in Phase B?
10. What's the LegacyStrategyAdapter? Is it being built? Why or why not?

If you cannot answer any of these from the canonical plan + TODO + endpoint analysis, re-read the relevant section before starting.

---

## 18. Quick reference card

```
CANONICAL PLAN:    NT-V3/docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md  (1,459 lines)
CANONICAL TODO:    NT-V3/docs/AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md          (328 lines, 40 items)
VERIFIED AUDIT:    NT-V3/docs/AUDIT_NT-V3_2026_05_20_VERIFIED.md                (54 findings)
DEFERRAL ANALYSIS: NT-V3/docs/lifecycle_complexity_2026_05_20/08_phase_b_endpoint_analysis.md
PLAN AUDIT:        NT-V3/docs/COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md       (10 IMPs)

FIRST ACTION:      Close pre-execution IMP-1, IMP-2, IMP-3 (~6 dev-days)
SECOND ACTION:     Week 1 P0 sprint per LD-43 (AUD-035 + AUD-037 + AUD-009; ~3 dev-days)
THIRD ACTION:      Phase A.1 (4 CI gates retroactive + LD-36 sweep; ~5 dev-days)

REPORTING:         Friday weekly digest at NT-V3/docs/digests/digest_YYYY_MM_DD.md
SIGN-OFF:          User writes "Approved — proceed to Phase Y" at each phase boundary
ROLLBACK:          Per-PR revert + per-phase soft-revert + per-strategy --legacy-on env var

CANCEL GATES:      Phase A week 6 / Phase B week 6 / Phase B+ week 2
PHASE C:           DEFERRED — do not pursue. Triggers in 08_phase_b_endpoint_analysis.md §7

PHASE TAGS:        v0.A.0 (start) → v0.A → v0.B → v0.B+
```

**End of handover. Begin by reading the canonical plan + TODO.**
