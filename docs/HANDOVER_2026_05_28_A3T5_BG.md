# NT-V3 Session Handover — 2026-05-28 (A3.T5-β + A3.T5-γ shipped)

**Pickup mode**: A3.T5 command-bus consolidation is **2/3 complete**. β + γ shipped as two atomic NS+NT-V3 PR pairs. Only **δ** (drop the legacy `commands` table) remains before A3.T5 closes out. Test PG already in the post-β state (init 36 CHECK applied; α changes were reverted in the prior session).

---

## 1. TL;DR — exactly where to pick up

A3.T5 has three stages. After this session: α closed, β shipped, γ shipped, δ pending.

| Stage | Status | Branches | PRs |
|---|---|---|---|
| α — schema unification of `commands` | **CLOSED** (race in prior session 5th audit; pivoted) | `feat/a3-t5-alpha-commands-schema-unification` | [#17 CLOSED, unmerged](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/17) |
| β — canonicalize on `nui_commands` + lease | **SHIPPED (open)** | NT-V3 `feat/a3-t5-beta-nui-commands-canonical` off `main`; NS `feat/a3-t5-beta-bridge-lease-state-machine` off `feature/slbt-port` | NT-V3 [#18](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/18) + NS [#4](https://github.com/neelmusic11/Nautilus_Strategies/pull/4) |
| γ — LISTEN/NOTIFY push delivery | **SHIPPED (open, stacked on β)** | NT-V3 `feat/a3-t5-gamma-listen-notify`; NS `feat/a3-t5-gamma-bridge-sdk-listen` | NT-V3 [#19](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/19) + NS [#5](https://github.com/neelmusic11/Nautilus_Strategies/pull/5) |
| δ — drop `commands` table | **PENDING** | (next session) | (next session) |

### The one-command pickup

```bash
# 1. Read the authoritative design memo before any code
cat /home/neelesh/.claude/projects/-home-neelesh/memory/project_a3_t5_pivot_to_nui_commands_2026_05_28.md

# 2. Re-confirm β + γ PRs are still healthy
gh -R neelmusic11/Nautilus_Trader_V3   pr list --state open
gh -R neelmusic11/Nautilus_Strategies  pr list --state open

# 3. δ is the only A3.T5 step left. Branch off γ NT-V3 + γ NS.
cd /home/neelesh/NT-V3
git checkout feat/a3-t5-gamma-listen-notify
git pull --ff-only
git checkout -b feat/a3-t5-delta-drop-commands-table

cd /home/neelesh/Nautilus_Strategies
git checkout feat/a3-t5-gamma-bridge-sdk-listen
git pull --ff-only
# NS may not need a δ branch (δ is platform-only); confirm in scope.
```

---

## 2. What shipped this session

### β — `nui_commands` becomes the single canonical bus

| File | Lines | Change |
|---|---:|---|
| `nui/manager/manager.py::submit_command` | +13/−68 | Dropped `INSERT INTO commands` PG path + `UPDATE commands SET state='FAILED'` rollback; only `_mirror_to_runtime_bus` writes to `nui_commands` now |
| `nui/manager/manager.py::list_commands` | +43/−15 | Reads from `nui_commands`; field-translation layer preserves legacy UI shape (`action`←`command`, `state`←upper(`status`), ISO timestamps from epoch, `result_msg`←`error_detail`) |
| `nui/manager/manager.py::_reap_stale_pg_commands` + thread spawn | −33 | Retired entirely; `_run_command_reaper` (commands.py, lease-based on nui_commands) is the sole remaining reaper |
| `postgres/init/36_nui_commands_status_check.sql` | +51 new | Defensive CHECK `status IN ('pending','processing','done','failed')`; idempotent (`DO`/`IF NOT EXISTS`) |
| `postgres/rollback/36_nui_commands_status_check.rollback.sql` | +20 new | Symmetric drop |
| `strategies/shared/nui_bridge_actor.py::_poll_pending_nui_commands` | +18/−8 | Bridge claim now mints per-row `lease_id` (16-char hex from `gen_random_uuid()`) + 120s `lease_expires_ts` + `acked_at`, atomically with PENDING→PROCESSING (BUG-B fix) |
| `strategies/shared/nui_bridge_actor.py::_mark_command_done` | +41/−10 | Accepts optional `lease_id` kwarg; when provided, completion UPDATE guards `WHERE id=? AND lease_id=?` (BUG-D fix). Mirrors `sdk/client.py::complete_command` |

**Commits**:
- NT-V3 `761782c` — `feat(a3-t5-beta): canonicalize on nui_commands; retire legacy commands writes`
- NS `6257588` — `feat(nui_bridge): A3.T5-β — bridge lease semantics + lease-guarded completion`

**Smoke tests** (test PG, all passed):
1. CHECK constraint rejects bogus status
2. CHECK admits valid `'pending'` insert
3. Bridge claim mints `lease_id`/`lease_expires_ts`/`acked_at` and flips status
4. Complete UPDATE with matching `lease_id` updates; with mismatched `lease_id` is 0-row no-op
5. Migration idempotency + rollback symmetry verified

### γ — LISTEN/NOTIFY push delivery on `nui_cmd_pending`

| File | Lines | Change |
|---|---:|---|
| `nui/manager/commands.py::_queue_command` | +3 | `SELECT pg_notify('nui_cmd_pending', ?)` in the same tx as INSERT |
| `nui/manager/commands.py::_run_command_reaper` reset path | +19/−2 | Capture `strategy_id` per reset row; NOTIFY each affected strategy after PROCESSING→PENDING re-queue |
| `nui/manager/manager.py::_mirror_to_runtime_bus` | +4 | NOTIFY in same tx as nui_commands INSERT |
| `nui/manager/manager.py::kill_switch_atomic` | +7 | `executemany` NOTIFY for the full halted set |
| `ops/telegram-relay/commands_writer.py::write_command` | +7 | NOTIFY in same tx |
| `nui/sdk/client.py` | +120/−4 | New `_listen_loop` daemon thread holds an autocommit psycopg2 connection on `LISTEN nui_cmd_pending`; `_cmd_wakeup` event integrated into `_command_poll_loop` so the wait is woken by notify OR safety interval; 30s reconnect cooldown + post-reconnect drain |
| `strategies/shared/nui_bridge_actor.py::_setup_pg_listen` + `_reconnect_pg_listen` + `_poll_pg_listen` | +54/−15 | Single channel `nui_cmd_pending`; payload filter (`payload == self._strategy_id`); drains the claim path on notify; immediate-drain on reconnect |
| `strategies/shared/nui_bridge_actor.py::_handle_pg_command` | (kept, log channel reference updated) | Still the dispatcher for the claim path (`_poll_pending_nui_commands` line 4800); no longer reached from LISTEN code path |

**Commits**:
- NT-V3 `0797124` — `feat(a3-t5-gamma): LISTEN/NOTIFY push delivery on nui_cmd_pending`
- NS `8f163a2` — `feat(nui_bridge): A3.T5-γ — LISTEN nui_cmd_pending for <100ms command delivery`

**Smoke tests** (test PG, all passed):
1. Cross-session NOTIFY/LISTEN delivery (one psql LISTENs, another fires `pg_notify` — listener wakes within ms)
2. INSERT + NOTIFY in same transaction: ROLLBACK discards both row and notify; COMMIT keeps both (transactional semantics confirmed)
3. `pg_notify` with bound parameter works through the `?`→`%s` shim path
4. `executemany` NOTIFY pattern (used by `kill_switch_atomic`) works

---

## 3. PR state — total 16 open PRs after this session

### A3.T5 (this workstream, all open + mergeable, sequential stack)

| # | Repo | Branch | Base | Net LoC |
|---|---|---|---|---:|
| [#18](https://github.com/neelmusic11_Nautilus_Trader_V3/pull/18) | NT-V3 | `feat/a3-t5-beta-nui-commands-canonical` | `main` | +108/−104 |
| [#19](https://github.com/neelmusic11/Nautilus_Trader_V3/pull/19) | NT-V3 | `feat/a3-t5-gamma-listen-notify` | `feat/a3-t5-beta-nui-commands-canonical` | +156/−6 |
| [#4](https://github.com/neelmusic11/Nautilus_Strategies/pull/4) | NS | `feat/a3-t5-beta-bridge-lease-state-machine` | `feature/slbt-port` | +59/−18 |
| [#5](https://github.com/neelmusic11/Nautilus_Strategies/pull/5) | NS | `feat/a3-t5-gamma-bridge-sdk-listen` | `feat/a3-t5-beta-bridge-lease-state-machine` | +54/−15 |

### Pre-existing stack (untouched this session)

- NT-V3 #5–#16 (12 PRs) — A→B→B+ redesign work
- NS #3 (A3.T4 dead-PG-LISTEN removal)

Grand total open: **17 PRs** (14 pre-existing + 4 new this session).

---

## 4. Test PG state

The dev PG container (`nt-v3-postgres`, port 5433, db `nt_trading`) currently has:

- `commands` table — back at the pre-α 9-column shape (rollback of init 38 applied in prior session)
- `nui_commands` table — unchanged 12-column shape from origin/main
- `chk_nui_commands_status_valid` CHECK constraint **applied** (from init 36 — β migration)
- α's `38_commands_lease_unification.sql` is **not** applied (PR #17 closed)
- `schema_migrations` ledger: not auto-tracked by init files (something else handles that — see §7)

If a fresh dev container is rebuilt from main, init 36 won't be applied (it lives only on the β branch). On any branch that includes β, init runs through `postgres/init/*.sql` alphabetically and 36 is applied idempotently.

---

## 5. δ scope (next session)

**Goal**: drop the legacy `commands` table entirely. Trivial; ≤0.25 d-d.

Single NT-V3 init file `postgres/init/37_drop_commands_table.sql`:

```sql
-- 37_drop_commands_table.sql — A3.T5-δ
-- Retires the legacy `commands` table (Sprint-0 design). After β + γ,
-- nothing in the codebase reads or writes it; auditing showed zero rows
-- in production and zero foreign keys referencing it.

BEGIN;

-- Pre-drop sanity: confirm zero rows.
DO $$
DECLARE row_count BIGINT;
BEGIN
    SELECT COUNT(*) INTO row_count FROM commands;
    IF row_count > 0 THEN
        RAISE EXCEPTION 'commands table has % rows — refusing to drop. Investigate before re-running.', row_count;
    END IF;
END $$;

DROP TABLE IF EXISTS commands;
-- The sequence is owned by the table and dropped with it (PG default).

COMMIT;
```

Matching rollback `postgres/rollback/37_drop_commands_table.rollback.sql` recreates the table from the schema documented in α's closed PR #17 (since reverting δ means restoring the original 9-column shape, not α's enriched shape).

**Pre-flight checks**:
- Grep for any remaining `INSERT INTO commands`, `UPDATE commands`, `FROM commands JOIN`, `commands_id_seq` — expect zero hits in `nui/`, `ops/`, `scripts/`, `strategies/`
- Confirm `_reap_stale_pg_commands` is gone (β did this; verify)
- Confirm `list_commands` no longer queries `commands` (β did this; verify)

**No NS-side δ needed** — δ is platform-only.

---

## 6. Remaining outside A3.T5 (comprehensive, sourced from canonical plan + execution tracker)

### 6.A — Open in-flight work (immediate)

| Item | Status | Notes |
|---|---|---|
| **D — Pause for human review** of the 17-PR stack | recommended | Cumulative review surface across the 17 open PRs is large; user signalled they prefer review at end of dev cycle |
| **A3.T5-δ** — drop `commands` table | next session | Trivial ≤0.25 d-d; init 37; platform-only |
| **PR #5** `fix/hardcoded-ops-pipeline` → `main` | OPEN, separate | 223 files +32,589/−11,712 (squashed 32→10 commits); includes the rollback-37 BLOCKER fix `dd8f584` + `14519a3`. Independent of A3 stack; can merge anytime |

### 6.B — A.3 carve remainder (Phase A.3 — partial)

| Task | Status | Scope | Est. |
|---|---|---|---|
| **A3.T1.7+** | optional follow-up | Carve remaining **24 endpoints** out of `nui/manager/manager.py` outside §4.4.1 scope: `dashboard/overview`, UI HTML serving, audit, 5 risk-status panels, account-state, adapter-config, component-state/health, quotes, regime, instrument-status, stats, 7 `/reports/*` (incl. failed-entries + dismiss) | ~2–3 d-d |
| **A3.T2.3** | open, producer-pattern | Admin orphans + trades `reconcile_closed` endpoints → producer pattern. Operator-triggered, **likely survives** the A3.T2.1 read-after-write audit. Stays in A.3 as available next-pickup | ~1 d-d |
| **A3.T3 follow-up** | open, refactor required | Reduce silent-ImportError count from 57 → ≤5 (acceptance criterion). Requires central `safe_import` helper refactor. Scaffold (ruff rule + CI gate) shipped in PR #15 | ~1–2 d-d |

### 6.C — A.4 polish (Phase A.4 — entirely pending, ~7 d-d total)

| Task | Audit | Scope | Est. |
|---|---|---|---|
| **A4.T1** | AUD-003 | V2 dashboard deletion | 1 d-d |
| **A4.T2** | AUD-046 | Shared instrument-provider sidecar | 3 d-d |
| **A4.T3** | AUD-049 | `op_id UNIQUE` on `nui_commands` (LD-9 idempotency token) — **first named A.4 task** | 1 d-d |
| **A4.T4** | AUD-038 | Overlay-glob helper extraction | 0.5 d-d |
| **A4.T5** | AUD-008 | Strategy-keyed lifecycle endpoints (route extraction done by A3.T1; this is the API surface) | 0.5 d-d |
| **A4.T6** | IMP-4 / RX-6 | In-container supervisor wrapper | 1 d-d |
| **A4.T7** | IMP-2(d) | `OPS_RUNBOOK_v2.md` authoring | 1 d-d |

### 6.D — Phase A cancel/pivot gate (week 6) — LD-29

- Precondition 1: `forbid_unknown_fields` shipped ✓ (W1.T1)
- Precondition 2: Alembic applied ✓ (A2.T3)
- **Both met as of 2026-05-26.** Phase A can close once A.3 + A.4 land + KPI dashboard is green.

### 6.E — Phase B — entirely pending (~12 dev-weeks @ 100% FTE / ~15–17 calendar weeks shared FTE)

| Sub-phase | Tasks | Est. |
|---|---|---|
| **B.1** weeks 1–4 — CLI scaffolding + config schema | B1.T1 Pydantic v2 Settings singleton (LD-9, LD-24; 3 d-d) · B1.T2 `ntv3` CLI MVP (LD-12; 5 d-d) · B1.T3 `strategy_config.yaml` auto-gen from dataclass (LD-10; 2 d-d) · B1.T4 Parity-test scaffold (LD-22, LD-34; 3 d-d) · B1.T5 `STRATEGY_AUTHORING_GUIDE.md v2` + `OPERATOR_GUIDE.md v2` (LD-44; 1 d-d) | ~14 d-d |
| **B.2** weeks 5–10 — migrate **5 strategies** + composition collapse | LD-11, LD-21, LD-22 | per-strategy backtest parity + 1-day soak |
| **B.3** weeks 11–12 — migrate **remaining 5** + keep shim alive | LD-21, LD-22, LD-31 | |
| **Phase B cancel-gate (week 6)** | LD-29: ≥1 strategy migrated with backtest parity + 1-day soak | hard gate |
| **A3.T2.1 re-audit** | re-evaluate `sdk/pg_trade_writer.py` → nui_commands producer against post-B topology (deferred to end-of-roadmap per session decision) | deferred |
| **A3.T2.2 re-audit** | re-evaluate `sdk/pg_healer.py` → bridge cycle consolidation against post-B topology | deferred |

### 6.F — Phase B+ — entirely pending (~12–14 d-d / ~3–4 calendar weeks shared FTE)

| Task | LD | Est. |
|---|---|---|
| **B+.1** Extend `ntv3` CLI to full lifecycle | LD-B+1 | 4–5 d-d |
| **B+.2** SDK helpers to reduce strategy boilerplate | LD-B+2 | 5 d-d |
| **B+.3** Mark v1 APIs `@deprecated` | LD-B+3 | 1 d-d |
| **B+.4** `ntv3 dev` simulated market + hot-reload | LD-B+4 | 2–3 d-d |
| **Phase B+ cancel-gate (week 2)** | LD-29 derived: B+.1 end-to-end on demo strategy | hard gate |

### 6.G — Operational follow-ons (not on canonical plan; small, opportunistic)

| Item | Type | Notes |
|---|---|---|
| **35_audit_log_immutability rollback gap fix** | infra | PR #5 commit `14519a3` already fixed it; the CI gate is existence-check only, not execution-check. Closes when PR #5 merges. ~1 d-d if a separate PR is wanted before then |
| **Pre-existing pytest failures triage** | tech debt | `tests/test_sdk_smoke.py::*` (25 errors, ImportError chain) + `tests/test_software_sl.py` (collection error: `import run.strategy_runtime` not a package). Unrelated to redesign but polluting baseline. Decide fix vs `xfail` before Phase A cancel-gate sign-off |
| **Redis `maxmemory` vs docker `mem_limit` mismatch** | config | Redis maxmemory=2 GiB but container limit=1.25 GiB, policy=`noeviction`. Currently using ~510 MiB — no near-term risk. Recommend separate config-fix PR (Redis maxmemory ≤ container limit so eviction fires before docker OOM-kill) |
| **Stale legacy log-dir cleanup** | janitorial | `logs/at-v11`, `logs/s1-vd-v12`, `logs/ns4dca` — allowlisted in `tests/test_log_dirs_match_strategies.py:LEGACY_DIRS`. Default keep; user can trigger with "clean legacy logs" |
| **S1V12 BinanceClientError -1003 rate-limit storm at boot** | infra | Partially mitigated by the active fleet-startup throttle; remaining triage pending |
| **`schema_migrations` ledger mechanism audit** | infra | Init files don't INSERT into the ledger themselves; the mechanism is external (probably `init-db.sh` or entrypoint). Verify before δ ships — see §7 |

### 6.H — KPI tracking

- **KPI-A** (process), **KPI-B** (defect), **KPI-C** (velocity) currently tracked via the weekly digest format (LD-32) in `docs/digests/`
- **KPI-D baseline deferred to 2026-06-19** (per MEMORY.md; current state pending data collection)
- Phase B cancel-gate requires ≥1 strategy migrated with backtest parity + 1-day soak — operationalizes KPI-D
- Weekly digest format per canonical plan §8.2

### 6.I — Cross-cutting LDs not phase-bound

- **LD-29** cancel/pivot gates — primary control for redesign continuity; checked at Phase A week 6, Phase B week 6, Phase B+ week 2 (all detailed above)
- **LD-30 / LD-40** acceptance criteria sign-off — sign-off gates at end of each phase
- **LD-31** short PRs — operating rule, not a task
- **LD-32** weekly digest — operationalize via §6.H

---

## 7. Known unknowns / things to flag

### `schema_migrations` ledger
The β init file 36 does NOT insert into `schema_migrations` itself — the existing pattern across init 27–35 has no INSERT either. Whatever applies the ledger entry runs outside the init SQL itself (possibly `init-db.sh` or an entrypoint wrapper that isn't in the postgres/ tree). The CLOSED α init 38 had a `DELETE FROM schema_migrations` block in its rollback, suggesting some external process inserts on apply. **Verify this assumption before δ ships** — if the ledger insert doesn't happen automatically, β + γ are silently un-recorded.

### β stacking
β PR #18 targets `main`, but `main` is **frozen** behind 12 unmerged A→B→B+ PRs (#5–#16). If `main` ever rolls forward after those merge, β + γ will need a rebase. As of this session, no conflict; the modified files (`manager.py`, `commands.py`, `client.py`, `commands_writer.py`, `nui_bridge_actor.py`) aren't touched on those pre-existing PRs in the same regions.

### `_handle_pg_command` log channel reference
γ updated the log strings from "via PG NOTIFY" to "via nui_commands" to reflect that the dispatch is no longer reached from a LISTEN path. If alerting tooling greps these log strings, that's a behavioural change to flag.

### LISTEN reconnect drain order (NS)
On `_reconnect_pg_listen`, the new immediate-drain happens AFTER the LISTEN is established but BEFORE the timer's next 100ms tick. If `_poll_pending_nui_commands` raises during that drain, the LISTEN connection still works — the exception is caught and logged, won't kill the reconnect.

### SDK client LISTEN thread vs `register()` flow
`start_command_poller` is called automatically from `register()`. The new `_start_listen_thread()` call is inside `start_command_poller`. Strategies that bypass `register()` and call `check_commands()` directly (see docstring at sdk/client.py:1245) will NOT get LISTEN push — they polled before, they poll now. No regression; just an inherent limitation of the bypass path.

---

## 8. Memory artifacts touched this session

- `project_a3_t5_pivot_to_nui_commands_2026_05_28.md` — **authoritative design** (read first)
- `project_a3_t5_beta_plan_2026_05_28.md` — **SUPERSEDED**; documented the pre-pivot commands-canonical plan; do not act on it
- `project_a3_t5_forensic_2026_05_28.md` — forensic chronology of the original NUI Wave 5 / AL-P2-CTRL-001 SQLite→PG cutover; useful background

No new memory files were created this session. MEMORY.md top entry should be updated after this handover lands.

---

## 9. The exact next-session pickup prompt

Copy this into the next session start:

> **Resume A3.T5 close-out.** Read `/home/neelesh/NT-V3/docs/HANDOVER_2026_05_28_A3T5_BG.md` first. β + γ shipped this session as PR pairs (NT-V3 #18/#19, NS #4/#5); the test PG is in the post-β state. Only **δ** remains for A3.T5 — drop the legacy `commands` table via `postgres/init/37_drop_commands_table.sql`. Confirm scope, then ship; ≤0.25 d-d, platform-only (no NS branch). Stack δ on top of γ branches.

---

## 10. Operating rules unchanged from prior sessions

- Plan-first posture (memo confirmed before any code)
- Atomic NS+NT-V3 PR pairs when both sides change
- Verify-before-destroy on any destructive action
- Use existing systems perfectly; avoid new complexity
- Never amend published commits; new commit on failure
- All memory files use absolute dates
