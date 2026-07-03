# NT-V3 Session Handover — 2026-05-30 (A3.T5-δ + A.4 entry + polish sweep)

**Pickup mode**: continuation of the 2026-05-29 β.1 + cascade-resolution session. This session resolved the PR #13/#14/#15 cascade conflict, closed NS PR #3, made the PR #5 init-file vs Alembic decision (Option A), shipped A3.T5-δ + A4.T1 + A4.T4 + pytest baseline + 7 audit-finding polish items, leaving **27 open PRs (23 NT-V3 + 4 NS), all MERGEABLE**.

---

## 1. TL;DR — exactly where to pick up

A3.T5 workstream is COMPLETE pending merge. Phase A.4 has 2 of 7 tasks shipped. Phase A cancel-gate's pytest-baseline blocker (NT-V3 side) is closed. The β.1 + δ + polish sweep closed 22 of 33 PR_STACK_REVIEW findings (8 P0 + 7 P1 + 5 P2 + 2 P3 + 4 polish; 11 still deferred — mostly P2/P3 of the original 33).

**Next session must decide**: priority order across the remaining A.4 tasks, the A.3 follow-ons, and the deferred P2 polish items. Most are independent and shippable; a few have hard blockers (A4.T3 schema needs PR #5 merge; A4.T5 needs A3.T1 stack merge).

### The one-command pickup

```bash
# Read all the context the next session needs, in dependency order
{
  echo "=== A. CANONICAL PLAN ==="
  cat /home/neelesh/.claude/projects/-home-neelesh/memory/reference_redesign_canonical_plan.md
  echo ""
  echo "=== B. THIS HANDOVER ==="
  cat /home/neelesh/NT-V3/docs/HANDOVER_2026_05_30_POLISH_BATCH.md
  echo ""
  echo "=== C. EXECUTION TRACKER (current state section, top ~120 lines) ==="
  head -120 /home/neelesh/.claude/projects/-home-neelesh/memory/project_redesign_execution_2026_05_21.md
  echo ""
  echo "=== D. PRIOR HANDOVER (β.1 + cascade context) ==="
  cat /home/neelesh/NT-V3/docs/HANDOVER_2026_05_29_A3T5_BETA1.md
  echo ""
  echo "=== E. AUDIT CORPUS (lives on β.1 branch) ==="
  git -C /home/neelesh/NT-V3 show origin/feat/a3-t5-beta1-claim-atomicity:docs/PR_STACK_REVIEW_2026_05_28.md 2>/dev/null || echo "(audit doc lives only on β.1 branch — fetch first)"
  echo ""
  echo "=== F. OPEN PR STATE (live from GitHub) ==="
  gh -R neelmusic11/Nautilus_Trader_V3 pr list --state open --limit 30 --json number,headRefName,baseRefName,mergeable --template '{{range .}}#{{.number}} {{.headRefName}} -> {{.baseRefName}} | {{.mergeable}}
{{end}}'
  echo ""
  gh -R neelmusic11/Nautilus_Strategies pr list --state open --limit 30 --json number,headRefName,baseRefName,mergeable --template '{{range .}}#{{.number}} {{.headRefName}} -> {{.baseRefName}} | {{.mergeable}}
{{end}}'
} 2>&1 | less -R
```

For brevity in the session itself: read just §1 + §3 + §8 of this doc and the canonical plan's §2 status table — that's enough to pick up.

---

## 2. What shipped this session

### Cascade resolution (PR #13 → #14 → #15)

| PR | Before | After | Notes |
|---|---|---|---|
| #13 | `78408b4` CONFLICTING | `569551f` MERGEABLE | 3 commits replayed + new commit dropping dead finding-#8 test 3 |
| #14 | `595d8af` CONFLICTING | `22261fb` MERGEABLE | 1 commit replayed; `commands.py::enqueue_durable_command` 404 canonicalized to preserve finding #16 across A3.T2.0's helper extraction |
| #15 | `86ff766` MERGEABLE-but-stale-base | `340d1f7` MERGEABLE on fresh base | 2 commits replayed clean |

Verified by 17 cross-PR regression tests on rebased PR #15.

### GitHub action — NS PR #3 closed

P0 finding #3 — NS PR #3 (A3.T4 dead-PG-LISTEN removal NS side) closed unmerged. Closure comment cites the γ-restores-LISTEN rationale: `nui_cmd_pending` is a live channel post-γ, merging the NS A3.T4 deletion would silently break push delivery. NT-V3 side of the original atomic pair (PR #16, docs-only) remains valid and independently mergeable.

### Schema-path decision (PR #5 vs A3.T5 init files)

**Option A locked in**: β/γ/β.1/δ stack merges first, claiming init 36 + 37; PR #5 then rebases its init 36 → 38_live_trades_unique_open + init 37 → 39_aud009; A2.T3 freeze rule then activates (future schema = Alembic-only).

### New PRs opened (6)

| PR | URL | Base | LoC | Scope |
|---|---|---|---|---|
| NT-V3 #23 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/23 | β.1 #20 | +341 | A3.T5-δ — drop legacy `commands` table; init 37 + rollback + 9 regression tests; 4 dev-PG smoke tests passed |
| NT-V3 #24 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/24 | main | −6,130 net | A4.T1 — V2 dashboard delete; closes AUD-003; `_get_dashboard_html_v2()` ~6300-line inline HTML gone |
| NT-V3 #25 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/25 | main | +310/−18 | A4.T4 — overlay-glob helper extraction; closes AUD-038; `scripts/lib/_overlay_args.sh` + 4 caller scripts refactored |
| NT-V3 #26 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/26 | main | +237/−5 | Pytest baseline cleanup; closes Phase A cancel-gate NT-V3 blocker; 35 errors + 9 failures eliminated |
| NT-V3 #27 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/27 | main | +141/−13 | P2 #23 — `/debug/msgbus` AttributeError fix (pool→connection→cursor) |
| NT-V3 #28 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/28 | main | +144/−4 | Polish batch — P3 #30 (case-sensitivity design doc) + P3 #33 (signing.py recvWindow docstring) |

### Incremental commits to existing PRs (4)

| PR | Commit | Finding |
|---|---|---|
| NT-V3 #18 (β) | `e084d27` | P2 #29 — drop obsolete "SQLite fallback" line from `submit_command` docstring |
| NT-V3 #8 | `0874298` | P2 #21 — restore `getattr(_auth_mod, "_ACCESS_TOKEN_TTL", 900)` graceful fallback on `/admin/session` |
| NT-V3 #11 | `082e713` | P3 #31 + #32 — correct misleading `_check_strategy_exists_local` docstring + document `EQUITY_RANGE_MAP` duplication |
| (cascade) | `569551f` on #13 | dead finding-#8 test 3 dropped |

### Audit findings closed this session — total 8

| # | Sev | Title | PR |
|---|---|---|---|
| #3 | P0 | Close NS PR #3 (superseded by γ) | n/a (GitHub action) |
| #21 | P2 | `/admin/session` getattr fallback | PR #8 incremental |
| #23 | P2 | `/debug/msgbus` cursor bug | PR #27 |
| #29 | P2 | β `submit_command` SQLite-fallback docstring | PR #18 incremental |
| #30 | P3 | strategy_id case-sensitivity design doc | PR #28 |
| #31 | P3 | stale `_check_strategy_exists_local` docstring | PR #11 incremental |
| #32 | P3 | `EQUITY_RANGE_MAP` duplication note | PR #11 incremental |
| #33 | P3 | signing.py recvWindow docstring drift | PR #28 |

---

## 3. PR state — total 27 open (23 NT-V3 + 4 NS), all MERGEABLE

### A3.T5 stack (β + γ + β.1 + δ)

| # | Repo | Branch | Base | Notes |
|---|---|---|---|---|
| [#18](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/18) | NT-V3 | `feat/a3-t5-beta-nui-commands-canonical` | `main` | β + P2 #29 docstring fix |
| [#19](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/19) | NT-V3 | `feat/a3-t5-gamma-listen-notify` | β | γ |
| [#20](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/20) | NT-V3 | `feat/a3-t5-beta1-claim-atomicity` | γ | β.1 |
| **[#23](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/23)** | NT-V3 | `feat/a3-t5-delta-drop-commands-table` | β.1 | **δ (closes A3.T5)** |
| [#4](https://github.com/neelmusic11/Nautilus_Strategies/pull/4) | NS | `feat/a3-t5-beta-bridge-lease-state-machine` | `feature/slbt-port` | β NS |
| [#5](https://github.com/neelmusic11/Nautilus_Strategies/pull/5) | NS | `feat/a3-t5-gamma-bridge-sdk-listen` | β NS | γ NS |
| [#6](https://github.com/neelmusic11/Nautilus_Strategies/pull/6) | NS | `feat/a3-t5-beta1-bridge-cleanup` | γ NS | β.1 NS |

### A3.T1 carve stack (after cascade resolution)

| # | Branch | Base | Notes |
|---|---|---|---|
| #6 | `feat/a3-t1-auth-router` | main | |
| #7 | `feat/a3-t1-admin-router` | main | |
| #8 | `feat/a3-t1-admin-router-2` | #7 | P2 #21 fix added 2026-05-30 |
| #9 | `feat/a3-t1-sse-router` | #8 | |
| #10 | `feat/a3-t1-system-router` | #9 | |
| #11 | `feat/a3-t1-strategies-router` | #10 | P3 #31 + #32 docstrings added 2026-05-30 |
| #12 | `feat/a3-t1-strategies-router-2` | #11 | (finding #8 backport + cascade rebase done) |
| #13 | `feat/a3-t1-trades-router` | #12 | (cascade rebased; test 3 dropped) |
| #14 | `feat/a3-t2-single-writer-scaffold` | #13 | (cascade rebased; commands.py 404 canonicalized) |
| #15 | `feat/a3-t3-import-error-sweep` | #14 | (cascade rebased; A3.T3 AST refactor) |

### Standalone

| # | Branch | Base | Notes |
|---|---|---|---|
| #5 | `fix/hardcoded-ops-pipeline` | main | Omnibus — A.1 + A.2 closure; needs rebase post A3.T5 merge per Option A |
| #16 | `chore/a3-t4-remove-dead-pg-listen` | main | A3.T4 NT-V3 doc rewrite |
| #21 | `fix/a3-t5-beta1-pr5-bootstrap-order` | PR #5 | Stacked on PR #5 |
| #22 | `fix/a3-t5-beta1-image-structure` | main | Manager image package layout — HARD PREREQ for A3.T1 stack to deploy |
| **#24** | `feat/a4-t1-v2-dashboard-delete` | main | **A4.T1 V2 dashboard delete** |
| **#25** | `feat/a4-t4-overlay-glob-helper` | main | **A4.T4 overlay-glob helper** |
| **#26** | `chore/pytest-baseline-cleanup` | main | **pytest baseline + pyproject.toml** |
| **#27** | `fix/p2-23-debug-msgbus-cursor` | main | **P2 #23 fix** |
| **#28** | `fix/p2-p3-polish-batch` | main | **P3 #30 + #33 polish** |
| #2 (NS) | `feature/week1-audit-fixes` | main | Week-1 audit fixes |

---

## 4. Test PG state

- `commands` table — still present at pre-α 9-column shape on main; will be dropped when PR #23 (δ) merges
- `nui_commands` — 12-column shape with `chk_nui_commands_status_valid` CHECK constraint (β + β.1 finding #9 pre-flight scan)
- Init 36 applied on β branches; not on main
- α's `38_commands_lease_unification.sql` NOT applied (PR #17 closed)
- δ smoke tests (forward / rollback / guard refusal / idempotency) passed; dev PG left in pre-δ state for review

---

## 5. Pytest baseline (post-PR #26 merge state will be)

| Metric | Before | After |
|---|---|---|
| Root-level collection errors | 10 | 0 |
| Errors (scoped to `tests/`) | 25 | 0 |
| Failures | 13 | 4 (real issues elsewhere) |
| Passed | 291 | 298 |

The 4 remaining failures: `test_h_schema_rollbacks` (closes when PR #21 merges — 35_audit_log rollback), `test_i_installer_and_docs` + 2× `test_l_release_pipeline` (docs/release surface, separate items).

---

## 6. Memory artifacts updated this session

- `~/.claude/projects/-home-neelesh/memory/project_redesign_execution_2026_05_21.md` — all 2026-05-29 and 2026-05-30 ships logged in the current-state section
- `~/.claude/projects/-home-neelesh/memory/reference_redesign_canonical_plan.md` — A.3 add-on row shows A3.T5 COMPLETE; A.4 row shows A4.T1 + A4.T4 SHIPPED; op-follow-ons updated; §4.A finding closure table reflects 22 of 33 findings closed; §4 P2/P3 rows updated
- `~/.claude/projects/-home-neelesh/memory/MEMORY.md` — top entry rolled forward to 2026-05-30 with all ship URLs + finding mappings

---

## 7. CRITICAL — known issue requiring decision before next ship

**PR #22 is a HARD PREREQUISITE for the A3.T1 stack to deploy**. The image-package-layout fix in PR #22 (`COPY nui /app/nui` + `python -m nui.manager.manager`) is required for the carved router modules under `nui/manager/routers/` to be importable in the container. Without PR #22 merging FIRST, PRs #6 → #15 would deploy a broken manager image.

Suggested merge order:
1. PR #22 (image layout) → main
2. PR #5 (omnibus) → main, after rebasing init 36/37 → 38/39 per Option A
3. A3.T5 stack: #18 → #19 → #20 → #23 → main (β → γ → β.1 → δ)
4. NS A3.T5 stack: #4 → #5 → #6 → `feature/slbt-port`
5. A3.T1 stack: #6 → #7 → #8 → #9 → #10 → #11 → #12 → #13 → #14 → #15 → main
6. Standalone: #16 (A3.T4 docs), #24 (A4.T1), #25 (A4.T4), #26 (pytest), #27 (P2 #23), #28 (polish)

If a different order is needed, document the rationale in the next session's handover.

---

## 8. Remaining work — comprehensive inventory

Sourced from canonical plan `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`, the live tracker, and prior handovers. Organized by phase + severity. Items already shipped this session are marked ✅.

### 8.A — Cancel-gate status

| Gate | Window | Status |
|---|---|---|
| **Phase A cancel-gate** (LD-29) | week 6 | ✅ both preconditions met (2026-05-26) |
| Phase A acceptance (LD-30, LD-40) | end-of-A | ⬜ pending A.3 remainder + A.4 land + KPI dashboard green |
| Phase B cancel-gate (LD-29) | week 6 of B | ⬜ future |
| Phase B+ cancel-gate (LD-29 derived) | week 2 of B+ | ⬜ future |

### 8.B — A.3 carve remainder (HIGHEST-PRIORITY OPEN ITEMS)

| Task | Status | Scope | Est | Source |
|---|---|---|---|---|
| **A3.T5-δ** | ✅ shipped (PR #23) | drop legacy `commands` table | 0.25 d-d | done |
| **A3.T1.7+** | ⬜ open | Carve remaining 24 endpoints out of `manager.py` outside §4.4.1: `dashboard/overview`, UI HTML serving (`/`), audit, 5 risk-status panels, account-state, adapter-config, component-state/health, quotes, regime, instrument-status, stats, 7 `/reports/*` endpoints | ~2–3 d-d | canonical §4.4.1 |
| **A3.T2.3** | ⬜ open | Operator endpoints (admin orphans + trades `reconcile_closed`) → producer pattern. Stacks on PR #14 (`enqueue_durable_command` helper). Likely survives the A3.T2.1 read-after-write audit | ~1 d-d | canonical §4.4.2 |
| **A3.T3 follow-up** | ⬜ open | Reduce silent-ImportError sites 57 → ≤5 via central `safe_import` helper. Scaffold landed (PR #15 ruff rule + CI gate + AST refactor). Refactor stacks on PR #15 or main | ~1–2 d-d | canonical §4.4.3 |

### 8.C — A.4 polish (5 of 7 still pending; ~6 d-d total)

| Task | Audit | Status | Scope | Est |
|---|---|---|---|---|
| **A4.T1** | AUD-003 | ✅ shipped (PR #24) | V2 dashboard delete | 1 d-d done |
| **A4.T2** | AUD-046 | ⬜ open | Shared instrument-provider sidecar with TLS + mutual cert auth | 3 d-d |
| **A4.T3** | AUD-049 | ⬜ open, BLOCKED | `op_id UNIQUE` on `nui_commands` (LD-9 idempotency token). **Schema-touching → blocked on PR #5 merge for Alembic decision per Option A** | 1 d-d |
| **A4.T4** | AUD-038 | ✅ shipped (PR #25) | Overlay-glob helper extraction | 0.5 d-d done |
| **A4.T5** | AUD-008 | ⬜ open | Strategy-keyed lifecycle endpoints — route extraction done by A3.T1; this is the API surface. **Depends on A3.T1 stack to merge first** | 0.5 d-d (handover) / L (program_status — they may include lifecycle abstraction sidecar) |
| **A4.T6** | IMP-4 / RX-6 | ⬜ open | In-container supervisor wrapper. NS `strategies/run.py` wraps `Strategy.on_start` for Prometheus counter + container exit after 3 failures in 60s. NT-V3 `ops/health-monitor/health_monitor.py` queries counter, alerts. Acceptance: deliberate `Strategy.on_start` crash on demo strategy → container exits within 60s of 3rd retry; counter > 0; alert fires. **Cross-repo; needs live demo crash to verify** | 1 d-d |
| **A4.T7** | IMP-2(d) | ⬜ open | `docs/OPS_RUNBOOK_v2.md` authoring — ~30 pages, one section per A.4 component (sidecar, supervisor, op_id), per §9.6.4 of canonical plan. Lands in same PR cluster as the components it documents | 1 d-d (heavy writing) |

### 8.D — Operational follow-ons (not on canonical plan)

| Item | Type | Status | Notes |
|---|---|---|---|
| `35_audit_log_immutability` rollback gap | infra | ✅ CLOSED 2026-05-29 | finding #13 on PR #21 (β.1) |
| `schema_migrations` ledger mechanism audit | infra | ✅ CLOSED 2026-05-29 | resolved during PR_STACK_REVIEW |
| **PR #13 + #14 cascade conflict** | infra | ✅ CLOSED 2026-05-29 | Option A rebase |
| **Pytest baseline (NT-V3 side)** | tech debt | ✅ CLOSED 2026-05-30 | PR #26; 35 errors + 9 failures eliminated |
| **NS `tests/test_software_sl.py`** | tech debt | ⬜ pending | Collection error `import run.strategy_runtime` not a package. Out of scope for NT-V3 PRs; needs separate NS PR before full Phase A cancel-gate sign-off |
| Redis `maxmemory` (2 GiB) vs docker `mem_limit` (1.25 GiB), policy=`noeviction` | config | ⬜ pending | Currently ~510 MiB so no near-term risk. Separate config-fix PR recommended (Redis maxmemory ≤ container limit) |
| Stale legacy log-dirs (`logs/at-v11`, `logs/s1-vd-v12`, `logs/ns4dca`) | janitorial | ⬜ pending | Allowlisted in `tests/test_log_dirs_match_strategies.py:LEGACY_DIRS` |
| S1V12 BinanceClientError -1003 rate-limit storm at boot | infra | ⬜ partially mitigated | Fleet-startup throttle helps; remaining triage pending |

### 8.E — P2 audit findings still open (7 of original 10)

From `PR_STACK_REVIEW_2026_05_28.md`. Closed this session/prior: #21, #23, #29. Remaining:

| # | Title | Notes |
|---|---|---|
| 19 | SDK `_listen_loop` only starts inside `start_command_poller` | Strategies bypassing `register()` lose push delivery silently. Worth log warning OR lazy-start in `check_commands()` |
| 20 | NS bridge LISTEN initial-setup has no immediate drain | Reconnect path drains; initial-setup doesn't. Strategy restarts wait up to 30 s |
| 22 | SSE handler preserves pre-existing JTI-revocation bypass | `verify_token` bypasses Redis revocation check. Pre-existing; carve opportunity missed |
| 24 | NS legacy V2 repo path in `tests/test_pg_connect_timeouts.py:27` + 16 other `/home/neelesh/` references across NS research notes + a few `.py` strategy files | Test silently skips on non-Neelesh runners |
| 25 | AUD-009 backfill (init 37) strategy-id list is hard-coded for 9 strategies | Any 10th strategy added pre-NS `feature/slbt-port` merge needs its own seed code |
| 26 | A3.T2.0 CI gate `_WRITE_PATTERN` doesn't catch quoted `INSERT INTO "live_trades"` or f-string parameterised table names | Edge-case; current code doesn't trigger it |
| 28 | `kill_switch_atomic`'s `executemany("SELECT pg_notify(...)", ...)` is unusual pattern with no inline comment | Works but trips future maintainers |

### 8.F — P3 audit findings still open (0 of original 4!)

All four P3 cosmetic items shipped this session: #30 (PR #28), #31 (PR #11 incremental), #32 (PR #11 incremental), #33 (PR #28).

### 8.G — Deferred to end of Phase B+

| Task | Why deferred | Re-audit gate |
|---|---|---|
| **A3.T2.1** | `sdk/pg_trade_writer.py` → producer. Read-after-write contract on `live_trades` across NS log_truth/daily_kill/position_recovery/run.py + NT-V3 sdk/client.py + S4/S6/S11 internal queries. LD-29 p95 fill-latency risk | Re-audit Q1 against post-B/B+ topology |
| **A3.T2.2** | `sdk/pg_healer.py` → bridge cycle consolidation. Same read-after-write contract violation | Re-audit Q1 against post-B/B+ topology |

Detailed plan: `~/.claude/projects/-home-neelesh/memory/project_a3_t2_1_plan_2026_05_28.md`.

### 8.H — Phase B (entirely pending; ~12 dev-weeks @ 100% FTE / ~15–17 calendar weeks shared FTE)

| Sub-phase | Tasks | Est | LD |
|---|---|---|---|
| **B.1** weeks 1–4 | B1.T1 Pydantic v2 Settings singleton (3 d-d) · B1.T2 `ntv3` CLI MVP (5 d-d) · B1.T3 `strategy_config.yaml` auto-gen (2 d-d) · B1.T4 Parity-test scaffold (3 d-d) · B1.T5 docs v2 (1 d-d) | ~14 d-d | LD-9, 10, 12, 22, 24, 34, 44 |
| **B.2** weeks 5–10 | Migrate **5 strategies** + composition collapse | per-strategy | LD-11, 21, 22 |
| **B.3** weeks 11–12 | Migrate **remaining 5** + keep shim alive | per-strategy | LD-21, 22, 31 |

### 8.I — Phase B+ (entirely pending; ~12–14 d-d / ~3–4 calendar weeks shared FTE)

| Task | LD | Est |
|---|---|---|
| **B+.1** Extend `ntv3` CLI to full lifecycle | LD-B+1 | 4–5 d-d |
| **B+.2** SDK helpers to reduce strategy boilerplate | LD-B+2 | 5 d-d |
| **B+.3** Mark v1 APIs `@deprecated` | LD-B+3 | 1 d-d |
| **B+.4** `ntv3 dev` simulated market + hot-reload | LD-B+4 | 2–3 d-d |

### 8.J — Phase C — DEFERRED INDEFINITELY

Per `08_phase_b_endpoint_analysis.md` audit, Phase C work (LD-13..16, LD-25 partial, LD-26..28) is deferred. No active execution.

### 8.K — KPI tracking

| KPI | State | Operationalized via |
|---|---|---|
| **KPI-A** (process) | tracked | weekly digests in `NT-V3/docs/digests/` |
| **KPI-B** (defect) | tracked | weekly digests |
| **KPI-C** (velocity) | tracked | weekly digests |
| **KPI-D** (perf — fill latency p95) | **baseline deferred to 2026-06-19** | data collection pending |

### 8.L — Capacity rollup (remaining-only)

| Bucket | Remaining d-d | Calendar @ shared FTE |
|---|---|---|
| A.3 remainder (T1.7+, T2.3, T3 follow-up) | ~4–6 | ~1–2 weeks |
| A.4 remaining (T2, T3, T5, T6, T7) | ~6.5 | ~2 weeks (some blocked) |
| Phase A acceptance + sign-off | included | end-of-A on closure |
| Phase B (B.1 + B.2 + B.3) | ~80–90 | ~15–17 weeks |
| Phase B+ (B+.1 → B+.4) | ~12–14 | ~3–4 weeks |
| A3.T2.1/.2 re-audit + (possible) re-execution post-B+ | ~9 (deferred bucket) | ~2–3 weeks |
| **Total to roadmap-complete (assuming Phase C stays deferred)** | **~110–125 d-d** | **~22–28 weeks shared FTE** |

---

## 9. Operating rules unchanged from prior sessions

- **Plan-first posture** — memo confirmed before any code
- **Atomic NS+NT-V3 PR pairs** when both sides change
- **Verify-before-destroy** on any destructive action — negative-path verification on every regression test
- **Never amend published commits; new commit on failure**
- **All memory files use absolute dates**
- **Update tracker → canonical → MEMORY in that order after material state change** (standing rule per `reference_redesign_canonical_plan.md` §6)

---

## 10. Session statistics

- **Branches touched**: 8 (5 new — δ + A4.T1 + A4.T4 + pytest + P2 #23 + polish; 4 incremental on existing PR branches)
- **PRs created this session**: 6 (#23, #24, #25, #26, #27, #28)
- **PRs updated this session (incremental commits)**: 4 (#8 β.1-add, #11 β.1-add, #18 β-add, #13/#14/#15 cascade rebase)
- **GitHub actions**: 1 (NS PR #3 closed)
- **Total commits authored**: ~14
- **Files changed**: ~20 (across both repos + memory)
- **Lines added/removed**: −6,130 net (the V2 dashboard delete dominates); +1,400 LoC of new code + tests
- **Regression tests added**: 39 (9 δ + 9 A4.T1 + 9 A4.T4 + 7 pytest baseline + 4 P2 #23 + 4 polish-batch — total across 6 new PRs)
- **Findings closed**: 8 audit findings (1 P0 + 3 P2 + 4 P3) + ~5 inferred (cascade #17 + operational follow-ons)
- **Smoke tests executed**: 4 dev-PG (forward δ / rollback δ / guard refusal / idempotency); manager.app import smoke for A4.T1; helper smoke for A4.T4
- **Standing-rule memory updates**: 3 cycles (tracker + canonical + MEMORY)

---

## 11. The exact next-session pickup prompt

Copy this into the next session start:

> **Resume NT-V3 A.4 + A.3 carve remainder + P2 sweep.** Read
> `/home/neelesh/NT-V3/docs/HANDOVER_2026_05_30_POLISH_BATCH.md` first.
>
> State: 27 open PRs (23 NT-V3 + 4 NS), all MERGEABLE. A3.T5 complete
> pending merge (β + γ + β.1 + δ all shipped). Phase A.4 has 2 of 7
> tasks shipped (A4.T1 + A4.T4). Phase A cancel-gate pytest-baseline
> blocker (NT-V3 side) closed. 22 of 33 PR_STACK_REVIEW findings closed.
>
> **Suggested next pickup**, in priority order:
>
> 1. **A4.T6 supervisor wrapper** — cross-repo NS + NT-V3, ~1 d-d.
>    NS `strategies/run.py` wraps `Strategy.on_start` for Prometheus
>    counter; NT-V3 `ops/health-monitor` queries it + alerts. Acceptance
>    is a deliberate `on_start` crash on a demo strategy. **First A.4
>    task that doesn't need any other PR to merge first.**
> 2. **A3.T2.3 operator endpoints** — ~1 d-d, stacks on PR #14
>    (`enqueue_durable_command` helper). Producer-pattern migration for
>    admin orphans + trades `reconcile_closed`. Likely survives the
>    A3.T2.1 read-after-write audit (operator-triggered, no tight RAW
>    loop).
> 3. **A3.T3 safe_import refactor** — ~1–2 d-d, stacks on PR #15.
>    Reduces 57 silent-ImportError sites to ≤5 via central helper.
> 4. **A4.T7 OPS_RUNBOOK_v2** — ~1 d-d, but ~30 pages of docs writing;
>    schedule as its own session.
> 5. **A4.T2 instrument-provider sidecar** — 3 d-d, largest A.4 item.
> 6. **A3.T1.7+** — 2–3 d-d, mechanical carve of remaining 24 endpoints.
>
> **Blocked items** (pick after their gates resolve):
> - **A4.T3 op_id UNIQUE** — waits on PR #5 merge for Alembic decision
> - **A4.T5 strategy-keyed lifecycle** — waits on A3.T1 stack to merge
>
> **NOT pickup material this session**:
> - **Merging the existing 27 open PRs** — that's a reviewer action
>   subject to the merge order in §7 (PR #22 image-layout first, then
>   PR #5, then A3.T5 stack, then A3.T1 stack, then standalone)
> - **Phase B / B+** — multi-session program work (~110 d-d)
> - **A3.T2.1/.2** — deferred to post-B+ per LD-29
>
> **P2 still deferred** (7 items): #19 SDK LISTEN bypass, #20 NS
> LISTEN initial drain, #22 SSE JTI bypass, #24 NS V2 paths, #25
> AUD-009 hard-coded list, #26 A3.T2.0 regex edge-case, #28
> kill_switch executemany comment. Each is small but warrants
> targeted investigation; not "30-min ship" territory.
>
> **NS-side pending**: `tests/test_software_sl.py` collection error
> blocks full Phase A cancel-gate sign-off. Separate NS PR needed.
>
> Standing rule: tracker → canonical → MEMORY.md cascade after any
> material state change. Plan-first posture; confirm scope before
> coding.

---

## 12. Quick reference — file paths

| What | Path |
|---|---|
| This handover | `/home/neelesh/NT-V3/docs/HANDOVER_2026_05_30_POLISH_BATCH.md` |
| Prior handover (β.1 + cascade) | `/home/neelesh/NT-V3/docs/HANDOVER_2026_05_29_A3T5_BETA1.md` |
| Audit corpus (lives on β.1 branch) | `git show origin/feat/a3-t5-beta1-claim-atomicity:docs/PR_STACK_REVIEW_2026_05_28.md` |
| Canonical plan index | `~/.claude/projects/-home-neelesh/memory/reference_redesign_canonical_plan.md` |
| Live execution tracker | `~/.claude/projects/-home-neelesh/memory/project_redesign_execution_2026_05_21.md` |
| Canonical full plan doc | lives on `fix/hardcoded-ops-pipeline` (PR #5): `git show origin/fix/hardcoded-ops-pipeline:docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` |
| MEMORY.md top entry | `~/.claude/projects/-home-neelesh/memory/MEMORY.md` |
| A3.T2.1 deferral memo | `~/.claude/projects/-home-neelesh/memory/project_a3_t2_1_plan_2026_05_28.md` |
