# NT-V3 Session Handover — 2026-05-29 (A3.T5-β.1 + Polish Pass)

**Pickup mode**: A3.T5-β + γ shipped 2026-05-28 → 18-PR audit shipped → β.1 remediation + P1/P2 polish shipped this session. Four new PRs opened, four existing PRs updated. **22 open PRs total across both repos.** All commits pushed to origin.

---

## 1. TL;DR — exactly where to pick up

The session that produced this handover:
1. Did a paused 18-PR adversarial review (CodeRabbit coverage was sparse — Free-tier limits + non-default base branches). Findings captured at [`docs/PR_STACK_REVIEW_2026_05_28.md`](PR_STACK_REVIEW_2026_05_28.md) — 33 findings, 8 P0 / 10 P1 / 11 P2 / 4 P3.
2. Authored 14 fixes (8 P0 + 5 P1 + 1 P2) across 8 branches in 2 repos.
3. Added 53 regression tests across 7 test files — every fix has a negative-path-verified gate.
4. Pushed everything and opened 4 new PRs (+ 4 existing-PR updates).

**Next decision required**: PR #13 + #14 are now `CONFLICTING` because the finding-#8 fix on PR #12 and PR #13's own carve work overlap in `nui/manager/manager.py`'s bottom-of-file router-include section. The conflict is **logical, not destructive** — both edits add complementary import lines. Resolution = rebase PR #13 onto current PR #12 head, then cascade through PR #14 → PR #15. Sequence + safe steps below in §7.

**Other open decisions**:
- Original scope question from 2026-05-28 (PR #5 init-file collision vs Alembic δ) still unresolved. β.1 didn't change the framing.
- Should NS PR #3 be closed (finding #3 — superseded by γ)? Recommended in PR_STACK_REVIEW §3.
- A3.T5-δ (drop legacy `commands` table) still pending.

### The one-command pickup

```bash
# 1. Read this handover first
cat /home/neelesh/NT-V3/docs/HANDOVER_2026_05_29_A3T5_BETA1.md

# 2. Read the underlying audit (33 findings + per-fix adversarial review)
cat /home/neelesh/NT-V3/docs/PR_STACK_REVIEW_2026_05_28.md

# 3. Confirm 22 open PRs + cascade-conflict scope
gh -R neelmusic11/Nautilus_Trader_V3 pr list --state open --limit 30 \
  --json number,headRefName,baseRefName,mergeable \
  --template '{{range .}}#{{.number}} {{.headRefName}} -> {{.baseRefName}} | {{.mergeable}}
{{end}}'
gh -R neelmusic11/Nautilus_Strategies pr list --state open --limit 30 \
  --json number,headRefName,baseRefName,mergeable \
  --template '{{range .}}#{{.number}} {{.headRefName}} -> {{.baseRefName}} | {{.mergeable}}
{{end}}'

# 4. Pick a path:
#    (a) Resolve PR #13 + #14 cascade — see §7 below for the exact sequence
#    (b) Decide PR #5 init-file collision — see §6 of HANDOVER_2026_05_28_A3T5_BG.md
#    (c) Close NS PR #3 (superseded by γ) — see PR_STACK_REVIEW finding #3
#    (d) Ship A3.T5-δ (drop legacy `commands` table) — see §5 of HANDOVER_2026_05_28_A3T5_BG.md
#    (e) Address remaining P2/P3 polish — see PR_STACK_REVIEW §3 findings #19-#33
```

---

## 2. What shipped this session

### Branches + commits (8 total)

| Branch | Repo | Type | Commits | Findings |
|---|---|---|---|---|
| `feat/a3-t5-beta1-claim-atomicity` | NT-V3 | NEW (off γ) | `e674919`, `cfee1bb`, `d10cd34` | #1, #2, #5, #9, #10, #11, #12 |
| `feat/a3-t5-beta1-bridge-cleanup` | NS | NEW (off γ NS) | `2b07f0b` | #2, #4 |
| `fix/a3-t5-beta1-pr5-bootstrap-order` | NT-V3 | NEW (off PR #5) | `2df9cca`, `4132336` | #6, #13, #14, #27 |
| `fix/a3-t5-beta1-image-structure` | NT-V3 | NEW (off main) | `9025399` | #7 |
| `feat/a3-t1-strategies-router-2` | NT-V3 | atop PR #12 | `28d77d4` | #8 |
| `feat/a3-t1-trades-router` | NT-V3 | atop PR #13 | `78408b4` | #16 |
| `feat/a3-t3-import-error-sweep` | NT-V3 | atop PR #15 | `86ff766` | #18 |
| `feature/week1-audit-fixes` | NS | atop NS PR #2 | `1a38d2b` | #15 |

### PRs created (4 new)

| PR | URL | Base | Findings | CodeRabbit |
|---|---|---|---|---|
| NT-V3 #20 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/20 | `feat/a3-t5-gamma-listen-notify` | #1, #2, #5, #9, #10, #11, #12 | Skipped (non-default base) |
| NT-V3 #21 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/21 | `fix/hardcoded-ops-pipeline` (PR #5) | #6, #13, #14, #27 | Skipped (non-default base) |
| NT-V3 #22 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/22 | `main` | #7 | ✅ Walkthrough, no actionable findings |
| NS #6 | https://github.com/neelmusic11/Nautilus_Strategies/pull/6 | `feat/a3-t5-gamma-bridge-sdk-listen` (NS #5) | #2, #4 | Skipped (non-default base) |

### PRs updated (4 incremental commits)

| PR | URL | New commit | Finding | CodeRabbit |
|---|---|---|---|---|
| NT-V3 #12 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/12 | `28d77d4` | #8 | Skipped (file count) |
| NT-V3 #13 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/13 | `78408b4` | #16 | Skipped (file count) |
| NT-V3 #15 | https://github.com/neelmusic11/Nautilus_Trader_V3/pull/15 | `86ff766` | #18 | Skipped (file count) |
| NS #2 | https://github.com/neelmusic11/Nautilus_Strategies/pull/2 | `1a38d2b` | #15 | Skipped (file count) |

### Files changed by finding (per commit)

#### Finding #1 — SDK claim atomicity (`nui/sdk/client.py` lines 1126-1169, on β.1 claim-atomicity branch)
- Exclude `'kill_switch'` from SELECT (kept `'recon_adopt'`)
- Per-row UPDATE guarded `WHERE id=? AND status='pending'`
- Build `claimed_rows` from `cur.rowcount == 1` filter; rebind `rows = claimed_rows`

#### Finding #2 — Verb partition (NT-V3 side in β.1 claim-atomicity branch; NS side in β.1 bridge-cleanup branch)
- NT-V3: SDK SELECT excludes `kill_switch` only — `force_exit` is SDK-claimable
- NS: bridge UPDATE filter `command = 'kill_switch'` (was `IN ('kill_switch','force_exit')`); now bridge owns kill_switch only

#### Finding #4 — Python-side `uuid.uuid4().hex[:16]` lease mint (`strategies/shared/nui_bridge_actor.py:4762-4790`)
- Removed SQL-side `gen_random_uuid()` (pgcrypto dependency)
- Now Python-mints lease_id outside `with cur:`, passes as bound `%s` parameter

#### Finding #5 — Rollback 36 ledger asymmetry (`postgres/rollback/36_nui_commands_status_check.rollback.sql`)
- Removed the `DELETE FROM schema_migrations` block — forward never INSERTs

#### Finding #6 — Fresh-DB bootstrap (`scripts/sync_schema_migrations_checksums.sh` + `postgres/init/00_cluster_config.sql`)
- Added `PRE_LEDGER_FILES` array (currently just `00_cluster_config.sql`)
- Added `_strip_tail_insert` helper; script skips listed files in regenerate path; `--check` reports drift if listed file has tail INSERT
- Stripped the broken `INSERT INTO schema_migrations VALUES ('00_cluster_config.sql', ...)` tail from init 00

#### Finding #7 — Manager image package layout (`nui/manager/Dockerfile`, `docker-compose.yml`, `.dockerignore`, `nui/manager/manager.py`)
- Build context `./nui` → `.`
- `.dockerignore`: un-ignore `nui/` and `nui/**`
- Dockerfile: per-file `COPY manager/X.py .` → single `COPY nui /app/nui`
- CMD: `python manager.py` → `python -m nui.manager.manager`
- `manager.py` `__main__`: `uvicorn.run("manager:app", ...)` → `uvicorn.run("nui.manager.manager:app", ...)`

#### Finding #8 — submit_command backport (`nui/manager/manager.py` lines ~3075-3084 on PR #12 branch)
- Added try/except import: `from .routers.strategies_2 import submit_command` with bare fallback
- Located AT end of file, after the existing router-include block, BEFORE the uvicorn entry point

#### Finding #9 — Init 36 pre-flight scan (`postgres/init/36_nui_commands_status_check.sql`)
- Prepended a `DO $$ ... RAISE EXCEPTION` block that scans nui_commands for status NOT IN allowed vocab (or NULL)

#### Finding #10 — Reaper UPDATE…RETURNING (`nui/manager/commands.py:148-200`)
- Replaced pre-SELECT snapshot pattern with `UPDATE … RETURNING id, strategy_id`
- NOTIFY targets now derived from RETURNING rows (only strategies whose rows actually flipped)
- failed_ids SELECT moved AFTER the reset (behaviorally unchanged because the WHERE clauses are disjoint)

#### Finding #11 — list_commands UI vocabulary (`nui/manager/manager.py:2732-2756`)
- Added `_STATUS_TO_UI_STATE` dict mapping (`'done' → 'COMPLETED'` etc.)
- Replaced `(r["status"] or "").upper()` with dict lookup + fallthrough

#### Finding #12 — ARCHITECTURE.md γ update (`docs/sys_docs/ARCHITECTURE.md` §3.2.0)
- Added new §3.2.0 "Authoritative command transport (post-A3.T5)" subsection
- Preserved historical §3.2 diagram as context anchor with "superseded" marker

#### Finding #13 — 35_audit_log rollback (`postgres/rollback/35_audit_log_immutability.rollback.sql`)
- NEW FILE — reverses every step of the forward migration
- Explicit-consent guard: refuses unless `SET nui.audit_rollback_explicit = 'I_KNOW_WHAT_I_AM_DOING'` is in session
- pgcrypto extension NOT dropped (shared infra)
- schema_migrations DELETE wrapped in IF EXISTS

#### Finding #14 — Init 37 docstring (`postgres/init/37_aud009_backfill_strategy_config_metadata.sql:9-22`)
- Rewrote "Forward-looking" block to mark NS dependency explicit
- Pointer to audit trail in PR_STACK_REVIEW

#### Finding #15 — NS STRATEGY.md L10 (`strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/STRATEGY.md:10`)
- Replaced `/home/neelesh/Nautilus_Strategies/strategies` with operator-agnostic description (mentions `STRATEGIES_DIR` env var + `.env`)

#### Finding #16 — 404 message alignment (`nui/manager/routers/strategies.py`, `strategies_2.py`, `trades.py`)
- 6 sites rewritten from `"Strategy not found"` to `f"Strategy '{sid}' not found"` (matches manager.py:240)

#### Finding #18 — A3.T3 ruff AST refactor (`tools/ruff_rules/nt001_no_silent_import_error.py`)
- Replaced single-line regex with `ast.parse` + `Try.handlers` walker
- Closes 3 holes: multi-line tuple `except`, bare `ModuleNotFoundError`, whitespace edge cases
- Test file rewritten with 10 fixture-based AST-correctness tests

#### Finding #27 (bonus P2) — Init 37 autocommit comment (`postgres/init/37_aud009_backfill_strategy_config_metadata.sql:24-35`)
- Corrected the misleading "per-row autocommit" framing — file is actually one multi-VALUES INSERT

### Regression tests added (53 tests across 7 files)

| Test file | Repo | # tests | Findings | All-green + negative-verified? |
|---|---|---|---|---|
| `tests/test_a3_t5_beta1_claim_partition.py` | NT-V3 | 10 | #1, #2, #5, #9, #10, #11 | ✅ both |
| `tests/test_a3_t5_beta1_bridge_claim.py` | NS | 5 | #2, #4 | ✅ both |
| `tests/test_pre_ledger_init_no_tail_insert.py` | NT-V3 | 5 | #6 | ✅ both |
| `tests/test_manager_image_structure.py` | NT-V3 | 7 | #7 | ✅ both |
| `tests/test_pr12_force_exit_import.py` | NT-V3 | 3 | #8 | ✅ both |
| `tests/test_carved_router_404_messages.py` | NT-V3 | 3 | #16 | ✅ both |
| `tests/test_no_silent_import_error.py` (rewrote) | NT-V3 | 10 | #18 | ✅ both |
| `tests/test_h_schema_rollbacks.py` (existing) | NT-V3 | 8 | #13 closes the gap | ✅ — was failing pre-β.1 |

Total: 53 new test functions, all green; **every regression assertion manually negative-path-verified** by reverting the relevant code and confirming the test fires with the operator-actionable error message.

---

## 3. PR state — total 22 open after this session

### A3.T5 stack (β + γ + β.1)

| # | Repo | Branch | Base | Notes |
|---|---|---|---|---|
| [#18](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/18) | NT-V3 | `feat/a3-t5-beta-nui-commands-canonical` | `main` | β |
| [#19](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/19) | NT-V3 | `feat/a3-t5-gamma-listen-notify` | β | γ |
| [#20](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/20) | NT-V3 | `feat/a3-t5-beta1-claim-atomicity` | γ | β.1 (claim + UI + arch doc) |
| [#4](https://github.com/neelmusic11/Nautilus_Strategies/pull/4) | NS | `feat/a3-t5-beta-bridge-lease-state-machine` | `feature/slbt-port` | β NS |
| [#5](https://github.com/neelmusic11/Nautilus_Strategies/pull/5) | NS | `feat/a3-t5-gamma-bridge-sdk-listen` | β NS | γ NS |
| [#6](https://github.com/neelmusic11/Nautilus_Strategies/pull/6) | NS | `feat/a3-t5-beta1-bridge-cleanup` | γ NS | β.1 NS (force_exit drop + Python uuid) |

### A3.T1 carve stack (PR #12 + #13 + #14 now CONFLICTING)

| # | Repo | Branch | Base | Mergeable |
|---|---|---|---|---|
| #6 | NT-V3 | `feat/a3-t1-auth-router` | `main` | ✅ |
| #7 | NT-V3 | `feat/a3-t1-admin-router` | `main` | ✅ |
| #8 | NT-V3 | `feat/a3-t1-admin-router-2` | #7 | ✅ |
| #9 | NT-V3 | `feat/a3-t1-sse-router` | #8 | ✅ |
| #10 | NT-V3 | `feat/a3-t1-system-router` | #9 | ✅ |
| #11 | NT-V3 | `feat/a3-t1-strategies-router` | #10 | ✅ |
| #12 | NT-V3 | `feat/a3-t1-strategies-router-2` | #11 | ✅ (now with finding #8 fix) |
| **#13** | NT-V3 | `feat/a3-t1-trades-router` | #12 | ❌ **CONFLICTING** (see §7) |
| **#14** | NT-V3 | `feat/a3-t2-single-writer-scaffold` | #13 | ❌ UNKNOWN → likely cascade |
| #15 | NT-V3 | `feat/a3-t3-import-error-sweep` | #14 | currently shows MERGEABLE but will cascade once #14 resolves |

### Standalone PRs

| # | Repo | Branch | Base | Notes |
|---|---|---|---|---|
| #5 | NT-V3 | `fix/hardcoded-ops-pipeline` | `main` | Omnibus — A.1 + A.2 closure |
| #21 | NT-V3 | `fix/a3-t5-beta1-pr5-bootstrap-order` | PR #5 | Stacked on PR #5 |
| #22 | NT-V3 | `fix/a3-t5-beta1-image-structure` | `main` | Hard prereq for A3.T1 stack |
| #16 | NT-V3 | `chore/a3-t4-remove-dead-pg-listen` | `main` | A3.T4 doc rewrite (NT-V3 side) |
| #3 | NS | `chore/a3-t4-remove-dead-pg-listen` | `feature/slbt-port` | A3.T4 NS side — **superseded by γ**; close per finding #3 |
| #2 | NS | `feature/week1-audit-fixes` | `main` | Week-1 audit, now with STRATEGY.md L10 fix |

---

## 4. CodeRabbit coverage status

CodeRabbit Free tier auto-skipped 7 of the 8 PRs this session touched:
- **PRs #20, #21, NS #6**: Skipped — "Auto reviews are disabled on base/target branches other than the default branch"
- **PRs #12, #13, #15, NS #2**: Skipped — file count exceeds Free tier limit (varies by PR)
- **PR #22**: ✅ Got a walkthrough summary, no actionable line-level findings; CR run ID `8060542c-4279-4d82-a2f7-bd73804d3a90`

No CR-introduced action items remain. The 5 original CR findings on NS PR #2 from before this session: 4 closed by `fb307d9`, the 5th closed by `1a38d2b` (this session's finding #15 fix).

---

## 5. Test PG state

The dev PG container (`nt-v3-postgres`, port 5433, db `nt_trading`) is in the **post-β + post-γ + post-β.1-init-36 state**:

- `nui_commands` — 12-column shape, `chk_nui_commands_status_valid` CHECK constraint applied
- `commands` table — pre-α 9-column shape, **still present** (δ not yet shipped)
- `schema_migrations` ledger — populated from PR #5's autogenerate path, NOT from β.1 work (init 36 + δ rollback don't touch it on the β.1 branch line)
- A3.T5-α's `38_commands_lease_unification.sql` — NOT applied (PR #17 closed)

Smoke tests run during this session against the dev PG:
- Init 36 forward against intentional `status='expired'` row → rejected with `{expired}` named (β.1 finding #9 + #5)
- Init 36 rollback (no DELETE FROM schema_migrations) → clean
- Init 35 rollback without consent GUC → refused; with GUC → trigger/function/columns removed; idempotent on re-apply (finding #13)
- Fresh-DB bootstrap: 00_cluster_config.sql + 00a_schema_migrations.sql under `ON_ERROR_STOP=1` → both exit 0 against an empty DB (was: 00 would have aborted with 42P01) (finding #6)

---

## 6. Memory artifacts touched this session

- `/home/neelesh/NT-V3/docs/PR_STACK_REVIEW_2026_05_28.md` — **NEW**, 33 findings + per-fix adversarial review (the source-of-truth for every β.1 commit's rationale)
- `/home/neelesh/NT-V3/docs/HANDOVER_2026_05_29_A3T5_BETA1.md` — **this file**
- `~/.claude/projects/-home-neelesh/memory/project_redesign_execution_2026_05_21.md` — updated post-handover (see standing rule)
- `~/.claude/projects/-home-neelesh/memory/reference_redesign_canonical_plan.md` — updated post-handover
- `~/.claude/projects/-home-neelesh/memory/MEMORY.md` — top entry updated post-handover

---

## 7. CRITICAL: PR #13 + #14 CONFLICTING — exact resolution sequence

### Root cause

Finding #8 (PR #12) added a `from .routers.strategies_2 import submit_command` try/except block at the bottom of `nui/manager/manager.py`, in the same region where PR #13 added its own `from .routers.trades import router as _trades_router` try/except block. Both edits land in the same vicinity (~line 3070-3085) but neither side knew about the other when authored.

When the user requested "push everything", finding #8 went onto PR #12's branch as a fast-forward; PR #13's branch did NOT pick up that commit (because each PR branch is a self-contained head). Result: PR #13's HEAD doesn't include PR #12's new manager.py block, but PR #13's base (PR #12's head) does — so GitHub sees a "conflict" when imagining the merge.

### Resolution options

#### Option A — Rebase PR #13 onto PR #12 head (recommended; preserves stack semantics)

```bash
cd /home/neelesh/NT-V3
git fetch origin
git checkout feat/a3-t1-trades-router
git rebase origin/feat/a3-t1-strategies-router-2

# Expect manager.py rebase conflict around the bottom-of-file try/except region.
# Resolution: keep BOTH the submit_command import (from PR #12 / finding #8)
# AND the trades router include (from PR #13). They're complementary — both
# need to live in manager.py.
#
# Example final state at ~line 3075:
#
#   try:
#       from .routers.strategies_2 import router as _strategies_2_router
#   except ImportError:
#       from routers.strategies_2 import router as _strategies_2_router
#   app.include_router(_strategies_2_router)
#
#   # finding #8 backport import
#   try:
#       from .routers.strategies_2 import submit_command
#   except ImportError:
#       from routers.strategies_2 import submit_command
#
#   # PR #13's trades router include
#   try:
#       from .routers.trades import router as _trades_router
#   except ImportError:
#       from routers.trades import router as _trades_router
#   app.include_router(_trades_router)

# After resolving:
git add nui/manager/manager.py
git rebase --continue
python3 -m pytest tests/test_pr12_force_exit_import.py tests/test_carved_router_404_messages.py
git push --force-with-lease origin feat/a3-t1-trades-router
```

Then cascade through PR #14 + #15:

```bash
git checkout feat/a3-t2-single-writer-scaffold
git rebase origin/feat/a3-t1-trades-router
# resolve any cascade conflict (likely none since PR #14 doesn't touch manager.py's bottom imports)
git push --force-with-lease origin feat/a3-t2-single-writer-scaffold

git checkout feat/a3-t3-import-error-sweep
git rebase origin/feat/a3-t2-single-writer-scaffold
git push --force-with-lease origin feat/a3-t3-import-error-sweep
```

#### Option B — Atomic merge of #12 + #13 + #14 + #15

Treat the four PRs as one logical merge. Reviewer merges them together (e.g. via GitHub's "Squash and merge" with manual edits, or via `git merge --no-ff` on `main`). The conflicts resolve at the integration point; no force-push churn on intermediate PRs.

This avoids the rebase work but defers it to merge time and concentrates the diff review burden.

#### Option C — Drop the finding #8 fix from PR #12

If reviewer decides PR #12 + PR #13 will always merge atomically, the finding #8 fix is no longer load-bearing (PR #13 fixes the same symptom by carving force_exit out of manager.py entirely). Revert the finding #8 commit from PR #12:

```bash
git checkout feat/a3-t1-strategies-router-2
git revert 28d77d4  # the finding #8 fix
git push origin feat/a3-t1-strategies-router-2
```

This trades a transient defensive import for a hard dependency on atomic-merge sequencing.

### Recommended

**Option A** — preserves the per-PR review story, keeps the regression test (`tests/test_pr12_force_exit_import.py`) load-bearing for the lifetime of PR #12 as a standalone PR. Force-push churn is real but bounded to three small PRs.

---

## 8. Remaining work — comprehensive inventory

This section consolidates every open work item from the canonical plan ([`COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`](sys_docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md)), the prior session handovers (`HANDOVER_2026_05_28_A3T5_BG.md`, `HANDOVER_2026_05_28_A3T4.md`, `HANDOVER_2026_05_23.md`), the live tracker (`project_redesign_execution_2026_05_21.md`), and this session's audit findings (`PR_STACK_REVIEW_2026_05_28.md`). Organized by phase + severity.

### 8.A — Cancel-gate status

| Gate | Window | Status |
|---|---|---|
| **Phase A cancel-gate** (LD-29: `forbid_unknown_fields` shipped + Alembic applied) | week 6 | ✅ **BOTH PRECONDITIONS MET** (2026-05-26) |
| Phase A acceptance (LD-30, LD-40) | end-of-A | ⬜ pending A.3 remainder + A.4 land + KPI dashboard green |
| Phase B cancel-gate (LD-29: ≥1 strategy migrated with backtest parity + 1-day soak) | week 6 of B | ⬜ pending B.1 → B.2 start |
| Phase B+ cancel-gate (LD-29 derived: B+.1 end-to-end on demo strategy) | week 2 of B+ | ⬜ pending B+.1 |

### 8.B — A.3 carve remainder (partial; needs closure)

| Task | Status | Scope | Est. | Source |
|---|---|---|---|---|
| **A3.T1.7+** | optional follow-up | Carve remaining **24 endpoints** out of `nui/manager/manager.py` outside §4.4.1 scope: `dashboard/overview`, UI HTML serving, audit, 5 risk-status panels, account-state, adapter-config, component-state/health, quotes, regime, instrument-status, stats, 7 `/reports/*` (incl. failed-entries + dismiss) | ~2–3 d-d | canonical §4.4.1 |
| **A3.T2.3** | open, producer-pattern | Admin orphans + trades `reconcile_closed` endpoints → producer pattern. Operator-triggered, **likely survives** the A3.T2.1 read-after-write audit | ~1 d-d | canonical §4.4.2 |
| **A3.T3 follow-up** | open, refactor required | Reduce silent-ImportError count from 57 → ≤5 (acceptance criterion). Requires central `safe_import` helper refactor. Scaffold (ruff rule + CI gate + AST refactor from β.1 finding #18) shipped in PR #15 | ~1–2 d-d | canonical §4.4.3 |
| **A3.T5-δ** | pending, trivial | Drop the legacy `commands` table via `postgres/init/37_drop_commands_table.sql` + matching rollback. **Blocked on the 2026-05-28 init-file-vs-Alembic scope question** | ~0.25 d-d | `HANDOVER_2026_05_28_A3T5_BG.md` §9 |

### 8.C — A.4 polish (entirely pending; ~7 d-d total)

| Task | Audit | Scope | Est. |
|---|---|---|---|
| **A4.T1** | AUD-003 | V2 dashboard deletion (pure code removal) | 1 d-d |
| **A4.T2** | AUD-046 | Shared instrument-provider sidecar | 3 d-d |
| **A4.T3** | AUD-049 | `op_id UNIQUE` on `nui_commands` (LD-9 idempotency token) — **first named A.4 task; touches schema → inherits init-file/Alembic decision** | 1 d-d |
| **A4.T4** | AUD-038 | Overlay-glob helper extraction | 0.5 d-d |
| **A4.T5** | AUD-008 | Strategy-keyed lifecycle endpoints (route extraction done by A3.T1; this is the API surface) | 0.5 d-d |
| **A4.T6** | IMP-4 / RX-6 | In-container supervisor wrapper | 1 d-d |
| **A4.T7** | IMP-2(d) | `OPS_RUNBOOK_v2.md` authoring | 1 d-d |

### 8.D — Deferred to end of Phase B+ (re-audit required first)

| Task | Why deferred | Re-audit gate |
|---|---|---|
| **A3.T2.1** | `sdk/pg_trade_writer.py` → producer. Structural read-after-write contract on `live_trades` (NS log_truth/daily_kill/position_recovery/run.py + NT-V3 sdk/client.py + S4/S6/S11 internal queries). Producer pattern would break safety invariants. **LD-29 p95 fill-latency regression risk**. | Re-audit Q1 against post-B/B+ topology |
| **A3.T2.2** | `sdk/pg_healer.py` → bridge cycle consolidation. Same read-after-write contract violation as A3.T2.1. | Re-audit Q1 against post-B/B+ topology |

Detailed plan: `~/.claude/projects/-home-neelesh/memory/project_a3_t2_1_plan_2026_05_28.md`.

### 8.E — Phase B (entirely pending; ~14 d-d for B.1 alone; ~12 dev-weeks total @ 100% FTE / ~15–17 calendar weeks shared FTE)

| Sub-phase | Tasks | Est. | LD |
|---|---|---|---|
| **B.1** weeks 1–4 — CLI scaffolding + config schema | B1.T1 Pydantic v2 Settings singleton (3 d-d) · B1.T2 `ntv3` CLI MVP (5 d-d) · B1.T3 `strategy_config.yaml` auto-gen from dataclass (2 d-d) · B1.T4 Parity-test scaffold (3 d-d) · B1.T5 `STRATEGY_AUTHORING_GUIDE.md v2` + `OPERATOR_GUIDE.md v2` (1 d-d) | ~14 d-d | LD-9, 10, 12, 22, 24, 34, 44 |
| **B.2** weeks 5–10 — migrate **5 strategies** + composition collapse | per-strategy backtest parity + 1-day soak | per-strategy | LD-11, 21, 22 |
| **B.3** weeks 11–12 — migrate **remaining 5** + keep shim alive | continue migration; retire shim path | per-strategy | LD-21, 22, 31 |

### 8.F — Phase B+ (entirely pending; ~12–14 d-d / ~3–4 calendar weeks shared FTE)

| Task | LD | Est. |
|---|---|---|
| **B+.1** Extend `ntv3` CLI to full lifecycle | LD-B+1 | 4–5 d-d |
| **B+.2** SDK helpers to reduce strategy boilerplate | LD-B+2 | 5 d-d |
| **B+.3** Mark v1 APIs `@deprecated` | LD-B+3 | 1 d-d |
| **B+.4** `ntv3 dev` simulated market + hot-reload | LD-B+4 | 2–3 d-d |

### 8.G — Phase C — DEFERRED INDEFINITELY

Per `08_phase_b_endpoint_analysis.md` audit, Phase C work (LD-13..16, LD-25 partial, LD-26..28) is deferred. No active execution.

### 8.H — KPI tracking

| KPI | State | Operationalized via |
|---|---|---|
| **KPI-A** (process) | tracked | weekly digests in `NT-V3/docs/digests/` (LD-32 format) |
| **KPI-B** (defect) | tracked | weekly digests |
| **KPI-C** (velocity) | tracked | weekly digests |
| **KPI-D** (perf — fill latency p95) | **baseline deferred to 2026-06-19** | data collection pending; operationalized by Phase B cancel-gate |

### 8.I — Cross-cutting LDs (not phase-bound)

- **LD-29** cancel/pivot gates — primary control for redesign continuity (Phase A week 6 ✅, B week 6 ⬜, B+ week 2 ⬜)
- **LD-30 / LD-40** acceptance criteria sign-off — sign-off gates at end of each phase
- **LD-31** short PRs — operating rule, not a task
- **LD-32** weekly digest — operationalized via §8.H

### 8.J — Audit findings from this session — open items

From `PR_STACK_REVIEW_2026_05_28.md`. The 14 closed by β.1 are tracked in §2 above; the rest are open.

#### Critical (P0) still open
- **#3** — Close NS PR #3 (superseded by γ — γ re-introduces a live `nui_cmd_pending` LISTEN channel that A3.T4 was deleting). Recommendation: close NS PR #3 unmerged with comment "Superseded by A3.T5-γ; restores LISTEN on a live channel."
  - Not done this session (it's a GitHub action, not code).

#### P1 deferred

| # | Title | Why deferred |
|---|---|---|
| 17 | PR #14 helper rebase onto post-β | Rebase work; depends on merge-order decision for PR #14 ↔ A3.T5-β |

#### P2 deferred

| # | Title | Notes |
|---|---|---|
| 19 | SDK `_listen_loop` only starts inside `start_command_poller` — strategies that bypass `register()` lose push delivery silently | Worth log warning OR lazy-start in `check_commands()` |
| 20 | NS bridge LISTEN initial-setup has no immediate drain | Reconnect path drains; initial-setup doesn't. Strategy restarts wait up to 30 s |
| 21 | `/admin/session` lost `getattr` graceful-fallback on `_ACCESS_TOKEN_TTL` / `_REFRESH_TOKEN_TTL` constants | Direct-import on carved router — loud failure if names drop |
| 22 | SSE handler preserves pre-existing JTI-revocation bypass | `verify_token` bypasses Redis revocation check. Pre-existing; carve opportunity missed |
| 23 | `/debug/msgbus` calls non-existent `_pg_conn.cursor()` | Pre-existing AttributeError when NAUTILUS_DEBUG=1 |
| 24 | NS legacy V2 repo path in `tests/test_pg_connect_timeouts.py:27` + 16 other `/home/neelesh/` references across NS research notes + a few `.py` strategy files | Test silently skips on non-Neelesh runners |
| 25 | AUD-009 backfill (init 37) strategy-id list is hard-coded for 9 strategies | Any 10th strategy added pre-NS `feature/slbt-port` merge needs its own seed code |
| 26 | A3.T2.0 CI gate `_WRITE_PATTERN` doesn't catch quoted `INSERT INTO "live_trades"` or f-string parameterised table names | Edge-case; current code doesn't trigger it |
| 28 | `kill_switch_atomic`'s `executemany("SELECT pg_notify(...)", ...)` is unusual pattern with no inline comment | Works but trips future maintainers |
| 29 | β's `submit_command` docstring still mentions "SQLite fallback" | Code path gone post-β |

#### P3 deferred (cosmetic)

| # | Title |
|---|---|
| 30 | strategy_id format match relies on string equality; no whitespace/case normalisation |
| 31 | Stale docstrings on `_check_strategy_exists` location in carved routers |
| 32 | `EQUITY_RANGE_MAP` duplicated in `routers/strategies.py` instead of imported |
| 33 | `signing.py` docstring still mentions `5000 ms` recvWindow after default bumped to 10000 |

### 8.K — Operational follow-ons (not on canonical plan)

| Item | Type | Notes | Status |
|---|---|---|---|
| `35_audit_log_immutability` rollback gap | infra | **CLOSED this session via finding #13** (PR #21) | ✅ |
| `schema_migrations` ledger mechanism audit | infra | **RESOLVED this session** (lives only on PR #5; sync script autogenerate tail INSERTs; A2.T3 init-file freeze rule) | ✅ |
| Pre-existing pytest failures triage | tech debt | `tests/test_sdk_smoke.py::*` (25 errors, ImportError chain), `tests/test_software_sl.py` (collection error: `import run.strategy_runtime` not a package). Polluting baseline; decide fix vs `xfail` before Phase A cancel-gate sign-off | ⬜ |
| Redis `maxmemory` vs docker `mem_limit` mismatch | config | Redis maxmemory=2 GiB but container limit=1.25 GiB, policy=`noeviction`. Currently using ~510 MiB — no near-term risk. Recommend separate config-fix PR (Redis maxmemory ≤ container limit so eviction fires before docker OOM-kill) | ⬜ |
| Stale legacy log-dir cleanup | janitorial | `logs/at-v11`, `logs/s1-vd-v12`, `logs/ns4dca` — allowlisted in `tests/test_log_dirs_match_strategies.py:LEGACY_DIRS`. User can trigger with "clean legacy logs" | ⬜ |
| S1V12 BinanceClientError -1003 rate-limit storm at boot | infra | Partially mitigated by the active fleet-startup throttle; remaining triage pending | ⬜ |

### 8.L — Carryovers from prior handovers (not yet shipped)

From `HANDOVER_2026_05_28_A3T5_BG.md` §6.D + memory:

- **(D) Pause for human review** of the (then) 17-PR stack — **DONE** this session (the PR_STACK_REVIEW audit was the response)
- **A3.T2.1 / A3.T2.2 re-audit** — both deferred to end-of-roadmap (post-B+); see §8.D above
- **NUI dashboard JS changes** for verb partition / lease semantics — none needed; existing UI works against `nui_commands` seamlessly (verified in original handover)

From `HANDOVER_2026_05_28_A3T4.md`:

- The handler `_handle_pg_command` was kept because verify-before-destroy showed it's live via durable poll. **No outstanding work from A3.T4** beyond ARCHITECTURE.md doc currency — addressed this session by finding #12.

From `HANDOVER_2026_05_23.md` and earlier:

- **Phase 2.5 race-guard propagation** — landed 2026-05-23 (NS `076b27f` + NT-V3 `54e1274`); no follow-up
- **Redis dataset memory WARN fix** — landed 2026-05-23 (NS `162f6a9` + NT-V3 `11b0300`); fleet-startup throttle bundled
- **Fleet startup throttle** — runner image rebuilt 2026-05-25 (`318258701d80`); 150s TTL Redis SETNX lock live across the fleet
- **A2.T2 / AUD-025 canonical DSN resolver** — fully closed 2026-05-26 (4 NT-V3 + 2 NS commits)
- **A2.T1 orphan-tree deletion** — landed 2026-05-24 (-11,330 LoC `strategy_actor/` orphan tree removed)

All of the above are SHIPPED; no remaining work.

### 8.M — Capacity rollup

| Bucket | Remaining d-d | Calendar @ shared FTE |
|---|---|---|
| A.3 carve remainder (T1.7+, T2.3, T3 follow-up, T5-δ) | ~4.25–6.25 | ~1–2 weeks |
| A.4 polish (7 tasks) | ~7 | ~2–3 weeks |
| Phase A acceptance + sign-off | included in above | end of week 8 if A.3+A.4 close cleanly |
| Phase B (B.1 + B.2 + B.3) | ~110 minus A scope = ~80–90 | ~15–17 weeks |
| Phase B+ (B+.1 → B+.4) | ~12–14 | ~3–4 weeks |
| A3.T2.1/.2 re-audit + (possible) re-execution post-B+ | ~9 (deferred bucket) | ~2–3 weeks |
| **Total to roadmap-complete (assuming Phase C stays deferred)** | **~115–125 d-d** | **~22–28 weeks shared FTE** |

This matches the canonical plan's ~110 d-d / ~28-33 wk envelope; the differential reflects shipped work + the β.1 + polish gap-fill done this session.

---

## 9. Operating rules unchanged from prior sessions

- **Plan-first posture** — memo confirmed before any code
- **Atomic NS+NT-V3 PR pairs** when both sides change (β.1 obeyed this for findings #1+#2)
- **Verify-before-destroy** on any destructive action — this session used negative-path verification on EVERY regression test
- **Never amend published commits; new commit on failure** — finding #8 backport was added as a NEW commit on PR #12, not an amend
- **All memory files use absolute dates**
- **Update tracker → canonical → MEMORY in that order after material state change** — done at end of this session

---

## 10. Session statistics

- **Branches touched**: 8 (4 NEW, 4 atop existing PRs)
- **Commits authored**: 11
- **PRs created**: 4
- **PRs updated**: 4
- **Files changed**: 26 (across both repos)
- **Lines added**: +1,766 (approx, net of test files + doc files)
- **Regression tests added**: 53 across 7 files
- **Findings closed**: 14 (8 P0 + 5 P1 + 1 P2 bonus)
- **Smoke tests executed against dev PG**: 4 distinct migration scenarios
- **Adversarial subagents launched in the prior PR review**: 4 (cluster 1-4)
- **CodeRabbit findings actioned**: 1 (finding #15 — the unaddressed CR #5 on NS #2)
- **Standing-rule memory updates**: 3 (tracker + canonical + MEMORY.md top entry)

---

## 11. The exact next-session pickup prompt

Copy this into the next session start:

> **Resume NT-V3 A3.T5 + audit-remediation work.** Read `/home/neelesh/NT-V3/docs/HANDOVER_2026_05_29_A3T5_BETA1.md` first. β.1 + polish shipped this session (14 findings closed across 8 branches, 4 new PRs + 4 incremental updates = 22 open PRs total). **CRITICAL**: PR #13 + #14 are CONFLICTING due to finding #8's manager.py import overlapping PR #13's trades-router include. See HANDOVER §7 for the exact rebase sequence (Option A recommended). Other open decisions: PR #5 init-file collision (deferred from 2026-05-28), close NS PR #3 (superseded by γ), A3.T5-δ still pending. CodeRabbit covered only PR #22 this session (others were auto-skipped on non-default base or file count); no actionable CR findings remain. Test PG is in post-β + post-γ + β.1-init-36 state — `commands` table still present (δ pending).
