# 18-PR Stack Review — 2026-05-28

**Scope**: every open PR across NT-V3 (14) + Nautilus_Strategies (4) at the moment of this audit. Pause-for-review session.

**Reviewers**: CodeRabbit (auto, partial — most large PRs skipped), Claude main session, 4 parallel deep-review subagents.

**Verdict at a glance**: the stack is large (~37k LoC across 18 PRs, 280+ files) and contains genuinely good engineering AND **8 P0 issues that block clean merge in some order**. Most are fixable with surgical commits; one (the SDK ↔ bridge race) is architecturally important and worth a dedicated remediation pass before any of A3.T5-β/γ merges to `main`.

---

## 1. Issue ledger (severity-sorted)

| # | Sev | Title | PR(s) | Repo | Cluster |
|---|---|---|---|---|---|
| 1 | **P0** | SDK `check_commands` claim is SELECT-then-UPDATE without a `status='pending'` guard — races bridge's atomic claim for `force_exit`/`kill_switch` | #18+#19+NS#4+#5 | NT-V3+NS | A3.T5-β/γ |
| 2 | **P0** | Bridge `force_exit` handler is a no-op for the actual close but its 30 s poller + γ NOTIFY still claim `force_exit` rows out from under the SDK | NS#4+#5 | NS | A3.T5-β/γ |
| 3 | **P0** | NS PR #3 (A3.T4 dead-LISTEN removal) deletes the same four methods that NS PR #5 (A3.T5-γ) edits — branches mutually conflict | NS#3 ↔ NS#5 | NS | A3.T4 vs A3.T5-γ |
| 4 | **P0** | Bridge uses pgcrypto `gen_random_uuid()` SQL-side for lease mint — fails silently on any prod cluster where pgcrypto isn't enabled | NS#4 | NS | A3.T5-β |
| 5 | **P0** | Init 36 forward migration writes no `schema_migrations` ledger row; rollback DELETEs one — silent migration tracking gap | #18 | NT-V3 | A3.T5-β |
| 6 | **P0** | Fresh-DB bootstrap aborts under `ON_ERROR_STOP=1`: `00_cluster_config.sql` INSERTs into `schema_migrations` before `00a_*.sql` creates it | #5 | NT-V3 | A.2 omnibus |
| 7 | **P0** | Dockerfile does not `COPY` the new `nui/manager/routers/` package — production image will be missing every carved router | #6–#13 | NT-V3 | A3.T1 carve |
| 8 | **P0** | PR #12 alone breaks `/forceexit` until PR #13 lands — manager.py still calls bare `submit_command()` that PR #12 carved out | #12 | NT-V3 | A3.T1 carve |
| 9 | P1 | Init 36 has no pre-flight CHECK violation scan — single legacy-vocab row aborts the entire ALTER TABLE | #18 | NT-V3 | A3.T5-β |
| 10 | P1 | Reaper reset path NOTIFIes strategy ids even when the UPDATE skipped the row (status changed between SELECT and UPDATE) | #19 | NT-V3 | A3.T5-γ |
| 11 | P1 | β `list_commands` translates `done` → `'DONE'` but UI consumer checks `'COMPLETED'` for the green chip | #18 | NT-V3 | A3.T5-β |
| 12 | P1 | γ adds new `nui_cmd_pending` LISTEN channel but does NOT update ARCHITECTURE.md (which #16 just rewrote) | #19 | NT-V3 | A3.T5-γ |
| 13 | P1 | `35_audit_log_immutability` rollback STILL missing — `test_h_schema_rollbacks` ships RED on PR #5 | #5 | NT-V3 | A.2 omnibus |
| 14 | P1 | Init 37 docstring references `seed_strategy_config_metadata` which doesn't exist on NS `main` | #5 | NT-V3 | A.2 omnibus |
| 15 | P1 | CodeRabbit Finding #5 unaddressed despite "✅ Addressed" badge — `STRATEGY.md:10` still hardcodes `/home/neelesh/...` | NS#2 | NS | omnibus |
| 16 | P1 | Error-message drift on 404: `routers/strategies*.py` returns "Strategy not found"; manager.py still returns `"Strategy '<sid>' not found"` | #11 | NT-V3 | A3.T1 carve |
| 17 | P1 | PR #14 helper `enqueue_durable_command` writes the legacy `commands` table that β just retired — DOA against post-β main | #14 | NT-V3 | A3.T2.0 |
| 18 | P1 | A3.T3 ruff regex doesn't catch multi-line `except (...)` clauses spanning newlines, nor `except ModuleNotFoundError:` alone | #15 | NT-V3 | A3.T3 |
| 19 | P2 | SDK `_listen_loop` only starts inside `start_command_poller` — strategies bypassing `register()` silently lose push delivery | #19 | NT-V3 | A3.T5-γ |
| 20 | P2 | NS bridge LISTEN initial-setup has no immediate drain (only reconnect path does); strategy restarts wait up to 30 s | NS#5 | NS | A3.T5-γ |
| 21 | P2 | `/admin/session` lost `getattr` graceful-fallback on `_ACCESS_TOKEN_TTL`/`_REFRESH_TOKEN_TTL` constants | #8 | NT-V3 | A3.T1 carve |
| 22 | P2 | SSE handler preserves pre-existing JTI-revocation bypass (`verify_token` skips Redis check) | #9 | NT-V3 | A3.T1 carve |
| 23 | P2 | `/debug/msgbus` calls `_pg_conn.cursor()` — method doesn't exist on the pool manager (pre-existing bug, carved verbatim) | #10 | NT-V3 | A3.T1 carve |
| 24 | P2 | NS `tests/test_pg_connect_timeouts.py:27` hardcodes legacy V2 repo path; multiple `.py` strategy files leak `/home/neelesh/` in headers | NS#2 | NS | omnibus |
| 25 | P2 | AUD-009 backfill (init 37) strategy-id list is hard-coded; covers only the 9 strategies present at write time | #5 | NT-V3 | A.2 omnibus |
| 26 | P2 | A3.T2.0 CI gate's `_WRITE_PATTERN` doesn't catch quoted `INSERT INTO "live_trades"` or f-string parameterised table names | #14 | NT-V3 | A3.T2.0 |
| 27 | P2 | Init 37 docstring describes per-row autocommit but file uses single multi-VALUES INSERT — misleads readers extending the pattern | #5 | NT-V3 | A.2 omnibus |
| 28 | P2 | `kill_switch_atomic`'s `executemany("SELECT pg_notify(...)")` works but is an unusual pattern with no inline comment | #19 | NT-V3 | A3.T5-γ |
| 29 | P2 | β's `submit_command` docstring still mentions "SQLite fallback" — code path is gone | #18 | NT-V3 | A3.T5-β |
| 30 | P3 | strategy_id format match relies on string equality; no whitespace/case normalisation | #19+NS#5 | both | A3.T5-γ |
| 31 | P3 | Stale docstrings on `_check_strategy_exists` location in carved routers | #11, #12 | NT-V3 | A3.T1 carve |
| 32 | P3 | `EQUITY_RANGE_MAP` duplicated in `routers/strategies.py` instead of imported | #11 | NT-V3 | A3.T1 carve |
| 33 | P3 | `signing.py` docstring still mentions `5000 ms` recvWindow after default bumped to 10000 | NS#2 | NS | omnibus |

**Totals**: 8 P0 · 10 P1 · 11 P2 · 4 P3 = **33 findings**.

---

## 2. CodeRabbit findings status (NS PR #2 — the only PR with actionable CR output)

| CR Finding | File:Line | Severity | Status |
|---|---|---|---|
| 1 — Don't log raw MessageBusConfig | `strategies/run.py:730` | Major | ✅ Fixed in `fb307d9` (redacts `database` key in dict comprehension) |
| 2 — Machine-specific path on STRATEGY.md line 8 | `strategies/S6/.../STRATEGY.md:8` | Minor | ✅ Fixed in `fb307d9` (line 8 now `strategies/S6/...`) |
| 3 — PEM private key committed | `tests/test_signing.py:45` | Major | ✅ Fixed in `fb307d9` (helper derives Ed25519 from `bytes(range(32))` seed) |
| 4 — Test pins recvWindow=5000 despite default move | `tests/test_signing.py:126` | Major | ✅ Fixed in `fb307d9` (test + prod default both at 10000) |
| 5 — Second machine-specific path on STRATEGY.md line 10 | `strategies/S6/.../STRATEGY.md:10` | Minor | ❌ **Still broken** despite "✅ Addressed" badge — `fb307d9` only fixed line 8 (see finding #15 above) |

All other 17 PRs had no actionable CodeRabbit findings (free-tier file-count limit hit on PR #5; auto-review disabled for non-default base branches on NS #3/#4/#5; PRs #8-#15+#19 also skipped).

---

## 3. Detailed findings with proposed fix + adversarial audit per fix

### Severity rubric (used throughout)
- **P0 blocker** — production breakage, data corruption, security regression, or known-consumer break at deploy
- **P1 major** — subtle correctness bug, test gap that masks a regression, doc drift that misleads operators
- **P2 minor** — real cost (test brittleness, latency outlier, operability) but not blocking
- **P3 nit** — cosmetic / maintainability

The **Adversarial audit** subsection for each finding asks: *"what does this proposed fix break, miss, or enable next?"* If the fix is brittle, that's flagged inside its own audit.

---

### Finding #1 (P0) — SDK ↔ bridge race on `force_exit`/`kill_switch` claim

**Where**: `nui/sdk/client.py:1130-1156` (NT-V3 PR #18+#19); `strategies/shared/nui_bridge_actor.py:4763-4787` (NS PR #4)

**Evidence** (SDK, post-γ):
```sql
SELECT id, command, payload FROM nui_commands
WHERE strategy_id = ? AND status = 'pending'
  AND command NOT IN ('recon_adopt')        -- <-- only excludes recon_adopt
ORDER BY issued_at
```
then per row, in a non-atomic follow-up:
```sql
UPDATE nui_commands
SET status='processing', acked_at=?, lease_expires_ts=?, lease_id=?
WHERE id=?                                  -- <-- no status='pending' guard
```

Bridge (post-β):
```sql
UPDATE nui_commands
   SET status='processing', lease_id=substring(replace(gen_random_uuid()::text,'-','') FROM 1 FOR 16),
       lease_expires_ts=EXTRACT(EPOCH FROM NOW())+120, acked_at=EXTRACT(EPOCH FROM NOW())
 WHERE strategy_id=%s AND command IN ('kill_switch','force_exit') AND status='pending'
RETURNING id, command, payload, lease_id
```

Bridge is atomic; SDK is not. γ's NOTIFY makes both pollers wake on the same event microseconds apart → race is now near-deterministic on every kill_switch / operator force_exit. Bridge wins claim → SDK's later UPDATE clobbers the lease + dispatches `_default_force_exit` itself. For kill_switch, the SDK doesn't have a kill handler so its `_dispatch_command` returns False and `complete_command(success=False)` writes `status='failed'` even though the bridge already cancelled orders.

**Proposed fix** (smallest surgical change):
1. Tighten SDK UPDATE: `... WHERE id=? AND status='pending'`; key off `cur.rowcount == 1` and skip if 0.
2. *Also* exclude bridge-owned verbs from the SDK SELECT: `AND command NOT IN ('recon_adopt','kill_switch','force_exit')` — matching the comment block at line 1132 that *claims* this is already done.

**Adversarial audit of fix**:
- (1) alone is sufficient to prevent the lease-clobber but does NOT prevent the bridge from claiming a row the SDK was about to handle for non-bridge-owned commands. For `kill_switch`/`force_exit` specifically, fix (1) leaves the SDK dispatcher running on a row it didn't actually claim (rowcount==0), so the lease guard short-circuits and the SDK quietly skips dispatch — that's the correct end state.
- (2) is belt-and-braces but creates a new failure mode: if the bridge crashes mid-claim (status='processing', no completion), the SDK can never recover those rows; they require the bridge's reaper to reset them. Verified: bridge IS the reaper for its own claims via `_run_command_reaper`, so OK.
- **What the fix DOESN'T address**: finding #2 (bridge `force_exit` handler is a no-op for the actual close). After fix (2), the bridge claims `force_exit` and… does nothing (just emits ACK), so the position stays open. Finding #2 must be fixed in the same commit OR `force_exit` must be SDK-only.
- **Subtle interaction with γ payload filter**: NS bridge filters NOTIFY payload `== self._strategy_id`. SDK does NOT filter — it polls `WHERE strategy_id=?` and just drains everything. If a producer ever changes `strategy_id` framing (e.g. adds prefix), bridge silently drops; SDK silently still works. Not introduced by this fix, but worth noting.

**Recommended action**: ship as a small standalone NS+NT-V3 PR pair atop γ, with new tests asserting (a) SDK claim of `force_exit` returns rowcount=0 when bridge already claimed, (b) SDK does NOT claim `kill_switch`/`force_exit` at SELECT time.

---

### Finding #2 (P0) — Bridge `force_exit` handler doesn't close positions

**Where**: `strategies/shared/nui_bridge_actor.py:1171-1182, 4763-4787` (NS PR #4)

**Evidence**:
```python
elif channel == "force_exit":
    symbol = data.get("symbol", "")
    self.log.warning(f"FORCE EXIT via nui_commands: …")
    self._pg_notify("FORCE_EXIT_ACK", { "strategy_id": …, "symbol": symbol })
    # no order close, no msgbus publish
```

And the comment block at line 4357-4362 explicitly says the bridge "cannot" submit orders — the SDK's `_default_force_exit` is the real implementation. But the bridge's claim filter DOES include `force_exit`.

**Proposed fix** (option A — cheapest): remove `'force_exit'` from the bridge's claim filter. Bridge claims only `kill_switch`; SDK claims `force_exit` exclusively.

**Adversarial audit of fix A**:
- Race with finding #1: this fix + fix #1 (option 2) together yield correct partition: bridge owns `kill_switch`; SDK owns `force_exit`. No competing claims.
- What happens to the FORCE_EXIT_ACK that the bridge currently emits? UI consumers may listen for it. Check `_pg_notify('FORCE_EXIT_ACK', ...)` consumers — if any UI tooling subscribes to this notify, the ACK stops firing. Need to either (a) move the ACK to the SDK side or (b) confirm no consumer relies on it.
- What if the SDK is offline (mid-restart) and an operator clicks force_exit? Currently: bridge takes it and does nothing (silent loss). After fix: row stays PENDING; SDK picks it up on restart; bridge reaper requeues if it goes PROCESSING-stuck. Net improvement.
- What about kill_switch — does the bridge actually close orders? Verify in `_handle_pg_command(channel='kill_switch')` — should call `cache.cancel_all` or similar. If kill_switch is also ACK-only, this is a duplicate of finding #2 and needs a separate fix.

**Proposed fix** (option B — riskier): make the bridge `force_exit` handler actually close positions via the order_factory. The comment block says the bridge "cannot" do this — need to verify whether that's a fundamental constraint (bridge lacks `cache` or `order_factory` access) or a comment that's stale. If stale, this is the architecturally cleaner fix.

**Adversarial audit of fix B**:
- If the bridge truly lacks order-submission capability, this fix is impossible.
- Even if possible, having two code paths to close a position (bridge AND SDK) is a recipe for double-close races during fleet restart.
- The narrowness of fix A is safer.

**Recommended action**: fix A. Add a regression test in NS that asserts `'force_exit' NOT IN` the bridge's claim SQL filter string.

---

### Finding #3 (P0) — NS PR #3 ↔ NS PR #5 mutually conflict

**Where**: NS PR #3 deletes `_setup_pg_listen`/`_reconnect_pg_listen`/`_poll_pg_listen`/`_close_pg_listen`; NS PR #5 EDITS those same methods.

**Evidence**: `git log feature/slbt-port..chore/a3-t4-remove-dead-pg-listen` shows the methods are wholesale deleted. `git log feature/slbt-port..feat/a3-t5-gamma-bridge-sdk-listen` shows the methods are edited to LISTEN on `nui_cmd_pending`. Both branches are siblings off `feature/slbt-port`, not stacked.

**Proposed fix** (preferred): **close NS PR #3 unmerged**. The rationale for A3.T4 ("dead PG LISTEN subsystem") is invalidated by γ — γ re-introduces a live LISTEN channel on `nui_cmd_pending`. The deletion is no longer dead-code cleanup; it's deleting code γ depends on. Document this on NT-V3 PR #16 (the doc rewrite) — the §3.2 + §8.1 rewrite needs an update for the post-γ topology anyway (finding #12).

**Adversarial audit of fix**:
- This invalidates the work in NS PR #3 — the +23/-124 LoC isn't lost, but the closure framing changes from "dead code removal" to "superseded by γ".
- The NT-V3 doc rewrite in #16 was scoped to describe post-A3.T4 topology. It now needs another revision to describe post-γ topology. That's not a lot of work (γ adds one more LISTEN channel, not a fundamentally different architecture) but it's a doc churn.
- What about NS PR #3's actual deletions besides `_pg_listen_*` methods — were there any other dead-code removals that ARE still valid? Verify via the full diff. If yes, cherry-pick those into γ; if no, close cleanly.
- Risk: if NS PR #3 is merged before γ for any reason (e.g. operator reviews #3 first and approves), γ becomes textually unmergeable. Hard-block the merge until the decision is documented.

**Recommended action**: close NS PR #3 with comment "Superseded by A3.T5-γ which restores LISTEN on a live channel. See PR_STACK_REVIEW_2026_05_28.md finding #3."

---

### Finding #4 (P0) — `gen_random_uuid()` in bridge claim is cluster-state-dependent

**Where**: `strategies/shared/nui_bridge_actor.py:4770` (NS PR #4)

**Evidence**:
```sql
lease_id = substring(replace(gen_random_uuid()::text, '-', '') FROM 1 FOR 16)
```

`gen_random_uuid()` requires the pgcrypto extension. Init 35 has `CREATE EXTENSION IF NOT EXISTS pgcrypto;` (verified), so any cluster bootstrapped via init scripts is fine. But init scripts only run on a fresh data dir — existing prod clusters that pre-date init 35 will have pgcrypto missing.

**Proposed fix**: mint `lease_id` Python-side via `uuid.uuid4().hex[:16]`, pass as a bound parameter (mirrors the SDK pattern at `client.py:1145`).

**Adversarial audit of fix**:
- Identical entropy + format to the SDK path → no compatibility concerns at the consumer side.
- Removes the pgcrypto dependency on the lease path entirely. Init 35's other consumers of pgcrypto (audit hash chain trigger using `digest()`) are unaffected.
- One subtle catch: SQL-side UUID generation locks the value to PG's NOW() inside the same statement. Python-side mints BEFORE the statement runs. If two pollers on different machines mint the same `uuid.uuid4().hex[:16]` (collision odds: 1 in 2^64 — astronomically low but non-zero), and both happen to claim adjacent rows with the same id… actually no, the UPDATE is keyed on `id`, not `lease_id`. No collision concern.
- What if pgcrypto is NOT installed AND init 35 runs successfully? `CREATE EXTENSION IF NOT EXISTS pgcrypto` requires the extension files to be present on the cluster — on minimal PG installs (some bare Docker images), they're not. `CREATE EXTENSION` would fail. Fix is robust: by moving UUID generation out of SQL, the bridge path no longer depends on this at all.

**Recommended action**: ship as a one-line NS commit on β branch (atop #4). Add a regression test: import `nui_bridge_actor`, mock the cursor, assert the lease UPDATE statement does NOT contain `gen_random_uuid` substring.

---

### Finding #5 (P0) — Init 36 has no ledger INSERT but rollback DELETEs one

**Where**: `postgres/init/36_nui_commands_status_check.sql` (forward) + `postgres/rollback/36_nui_commands_status_check.rollback.sql` (NT-V3 PR #18)

**Evidence**: forward migration contains only `BEGIN; DO $$ ... ADD CONSTRAINT ...; END $$; COMMIT;` — no `INSERT INTO schema_migrations`. Rollback ends with `DELETE FROM schema_migrations WHERE filename = '36_nui_commands_status_check.sql'`.

**Proposed fix**: add the tail INSERT to init 36 — pattern matching what PR #5's `sync_schema_migrations_checksums.sh` autogenerates:
```sql
INSERT INTO schema_migrations(filename, checksum)
VALUES ('36_nui_commands_status_check.sql', '<md5>')
ON CONFLICT DO NOTHING;
```

**Adversarial audit of fix**:
- The `schema_migrations` table doesn't exist on the β branch line (it lives only on PR #5 / `fix/hardcoded-ops-pipeline`). Adding the INSERT to init 36 unconditionally causes the forward migration to fail when applied against a database whose schema_migrations table hasn't been created yet — turning a soft inconsistency into a hard failure.
- Two options:
  - (a) **Don't add the INSERT** (then the rollback's DELETE is a no-op when schema_migrations doesn't exist — it's already wrapped in `IF EXISTS schema_migrations`). The cost is that on a post-PR-#5 main where schema_migrations DOES exist, init 36 leaves no audit trail. That's a small cost; the constraint either exists or doesn't and operators can `\d nui_commands` to check.
  - (b) **Conditionalize the INSERT** with `DO $$ IF EXISTS (SELECT 1 FROM pg_class WHERE relname='schema_migrations') THEN INSERT INTO schema_migrations(...) ON CONFLICT DO NOTHING; END IF; END $$;`. Cleaner but heavier SQL.
- This whole class of problem disappears if β is converted to an Alembic migration (option 2 of the original scope question). The fix here is only relevant if β stays as an init file.

**Recommended action**: option (a). The rollback's `IF EXISTS` guard already handles the absence; the inconsistency is purely cosmetic. Drop the rollback's DELETE block entirely to be symmetric.

---

### Finding #6 (P0) — Fresh-DB bootstrap aborts under ON_ERROR_STOP=1

**Where**: `postgres/init/00_cluster_config.sql:67` (NT-V3 PR #5)

**Evidence**: lexicographic sort `00_cluster_config.sql` < `00a_schema_migrations.sql` < `01_*`. The `sync_schema_migrations_checksums.sh` script unconditionally writes the tail INSERT into every init file. PR #5's `scripts/init-db.sh` upgrades the entrypoint to `ON_ERROR_STOP=1`. Therefore on a fresh PG volume, the first file runs, hits `INSERT INTO schema_migrations(...)` → 42P01 → entrypoint aborts.

**Proposed fix** (preferred): rename `00a_schema_migrations.sql` to `00_schema_migrations.sql` and bump `00_cluster_config.sql` to `01_cluster_config.sql` (renumbering everything after by +1, OR using `00z_cluster_config.sql` which preserves all other numbering).

**Adversarial audit of fix**:
- Renumbering cascades: every init file from `01_*` onward needs a new tail INSERT (the filename embedded in the autogenerated `INSERT INTO schema_migrations VALUES ('<filename>', ...)` changes). The `sync_schema_migrations_checksums.sh` should handle this if re-run after the rename. Verify by running it dry.
- Renumbering also changes the existing ledger entries on already-deployed clusters: their `schema_migrations` table has rows keyed by the OLD filenames. After redeploy with renamed files, `ON CONFLICT DO NOTHING` keeps the old rows but new rows appear under new names — ledger now has duplicates. Cosmetic, but a vigilant operator will notice.
- Alternative: **exclude `00_cluster_config.sql` from the sync script's tail-INSERT generation**. The sync script is the source of the problem; making it skip files that run before `00a_schema_migrations.sql` solves the bootstrap without renaming. Cleaner.
- Cleanest alternative: move ALL settings from `00_cluster_config.sql` into `00a_schema_migrations.sql` (or vice-versa). But `00_cluster_config.sql` may do `ALTER SYSTEM` which requires superuser, while `00a` only creates a table — they may genuinely need to be separate files.
- **What the fix DOESN'T address**: even with the rename, if anyone hand-writes a future init file numbered lower than `00_schema_migrations.sql` (e.g. `00_aaa_something.sql`), the same bootstrap break recurs. Solution: add a unit test that simulates fresh-DB apply order and asserts `00_schema_migrations.sql` runs first.

**Recommended action**: add the exclusion to `sync_schema_migrations_checksums.sh` (one-line `if filename startswith 00_ and != 00a_*`: skip), regenerate, verify in a fresh container. Add `test_init_files_apply_against_empty_db` to lock in.

---

### Finding #7 (P0) — Dockerfile doesn't COPY `routers/`

**Where**: `nui/manager/Dockerfile:44-54` (all PRs #6+)

**Evidence**: explicit `COPY manager/X .` lines for `manager.py`, `auth.py`, `ui_assets.py`, etc. NO `COPY manager/routers /app/routers` line.

**Proposed fix** (preferred): replace per-file COPYs with a single `COPY manager/ /app/` blanket-copy (with `.dockerignore` excluding things like `__pycache__`).

**Adversarial audit of fix**:
- Blanket copy may pull in test files, IDE clutter, `.pyc`, or accidentally include secrets if `secrets/` happens to live under `manager/`. Verify `.dockerignore` is well-curated.
- Alternative narrower fix: add `COPY manager/routers /app/routers` line. Less invasive but doesn't future-proof against new subpackages.
- Even after fix, the `__main__` block at the bottom of `manager.py` runs `uvicorn.run("manager:app", ...)` which loads `manager` as a top-level module. The `from .routers.X import router` then fails (no parent package) and falls back to `from routers.X import router`. The fallback works if `/app/routers/` exists, BUT the routers themselves do `from nui.manager.manager import _require_authed` — which fails in flat-layout because there's no `nui/manager/manager.py` under `/app/`. The Dockerfile fix alone is necessary but not sufficient.
- Full fix requires either (a) restructuring the image with the package hierarchy preserved (`/app/nui/manager/...`), or (b) changing the bottom-of-manager.py uvicorn invocation to `nui.manager.manager:app` with PYTHONPATH adjusted.

**Recommended action**: do this as a separate "image structure" PR before any of #6-#13 merge. Adopt full package layout under `/app/nui/manager/`; uvicorn invokes `nui.manager.manager:app`. Add a smoke test: build the image, run it, curl `/api/v1/token` and verify auth router is reachable.

---

### Finding #8 (P0) — PR #12 alone breaks `/forceexit`

**Where**: `nui/manager/manager.py:1045, 1103` in PR #12 head

**Evidence**: PR #12 carved `submit_command` into `routers/strategies_2.py`. `force_exit` handler remained in manager.py and calls bare `submit_command(...)`. PR #13 added `from nui.manager.routers.strategies_2 import submit_command` to make this work.

**Proposed fix**: ensure #12 and #13 merge atomically. EITHER (a) hold #12 unmerged until #13 is also ready + landed in one push, OR (b) backport the cross-router import from #13 into #12 so #12 is independently mergeable.

**Adversarial audit of fix**:
- (a) is simpler but couples merge timing. If reviewer wants to land #12 first to debug something, they can't.
- (b) creates a transient state where manager.py imports from a router — slightly less clean than the final state, but identical to what #13 ships anyway.
- Either way, the cross-router import in #13 should be replaced (per its docstring) with a call to the shared `enqueue_durable_command` helper from PR #14 — which makes the whole #12→#13 stacking obsolete. So this finding self-resolves once #14 lands and `/forceexit` is migrated to use the helper directly.
- **What the fix DOESN'T address**: the helper in #14 still writes to the legacy `commands` table (finding #17). So even after the cleaner refactor, the `force_exit` path is still touching the pre-β bus.

**Recommended action**: option (b) — add a one-line backport-import to #12. Document on both #12 and #13 that this is transient pending #14's helper landing.

---

### Finding #9 (P1) — Init 36 has no pre-flight CHECK scan

**Where**: `postgres/init/36_nui_commands_status_check.sql` (NT-V3 PR #18)

**Proposed fix**: prepend a `DO $$ BEGIN IF EXISTS (SELECT 1 FROM nui_commands WHERE status NOT IN ('pending','processing','done','failed')) THEN RAISE EXCEPTION 'nui_commands.status has out-of-vocab rows: % — clean before applying init 36', (SELECT array_agg(DISTINCT status) FROM nui_commands WHERE status NOT IN ('pending','processing','done','failed')); END IF; END $$;`

**Adversarial audit of fix**:
- This converts a "silent migration that fails ALTER TABLE later" into "loud migration that fails up-front with a clear error." Pure win.
- Risk: if the table is huge, the pre-flight scan adds latency to the migration. `nui_commands` is operator-driven (low volume) — no concern.
- What if a legacy row has NULL status? CHECK allows NULL by default; this fix's IN-clause does NOT match NULL. The fix would silently allow NULL through. Either tighten to `status NOT IN (...) OR status IS NULL`, or accept that NULL is legal (which the CHECK constraint does).

**Recommended action**: ship as part of any init 36 rework (combined with finding #5). Test by inserting a row with status='expired' then running init 36 — expect clear error.

---

### Finding #10 (P1) — Reaper reset NOTIFY ordering

**Where**: `nui/manager/commands.py:148-190` (NT-V3 PR #19)

**Proposed fix**: rewrite the reset block as `UPDATE nui_commands SET status='pending', ... WHERE status='processing' AND lease_expires_ts < ? RETURNING strategy_id` and only NOTIFY the strategies whose rows actually flipped.

**Adversarial audit of fix**:
- Cleaner; eliminates spurious NOTIFY noise.
- One concern: collecting `strategy_id` into the cursor via RETURNING and then doing `executemany(NOTIFY)` is a two-statement pattern. If the connection dies between UPDATE and NOTIFY, rows are PENDING but no wake fires; bridge picks them up on next safety poll (worst case 30 s). Acceptable degradation.
- Alternative: do the entire reset + NOTIFY in one statement using `WITH reset AS (UPDATE ... RETURNING strategy_id) SELECT pg_notify('nui_cmd_pending', strategy_id) FROM reset;`. Single round-trip; same transaction; atomic.

**Recommended action**: alternative (CTE-based single statement). One-line correctness improvement.

---

### Finding #11 (P1) — `list_commands` state-vs-status mismatch with UI

**Where**: `nui/manager/manager.py:2724-2727` (PR #18); UI consumer at `nui/manager/ui_assets.py:3863`

**Proposed fix**: change the translator's `state` mapping from `status.upper()` to an explicit dict: `{"done": "COMPLETED", "failed": "FAILED", "pending": "PENDING", "processing": "PROCESSING"}`.

**Adversarial audit of fix**:
- Aligns server output with UI expectations. Pure win for the green chip.
- Risk: any other UI consumer that pattern-matches `state == 'DONE'` (current behavior) silently breaks. Grep `ui_assets.py`, `dashboards/`, any TS/JS files for `'DONE'`.
- Alternative: change the UI to accept BOTH `'DONE'` and `'COMPLETED'`. More invasive (touches more files) but reduces future drift.

**Recommended action**: server-side translator (option 1) — single source of truth on the server reduces UI fragility. Add a smoke test asserting the green chip renders.

---

### Finding #12 (P1) — ARCHITECTURE.md doesn't reflect γ's new LISTEN channel

**Proposed fix**: append a brief §3.2.1 to ARCHITECTURE.md describing the `nui_cmd_pending` channel + the producer/consumer pair. Likely <100 LoC of markdown.

**Adversarial audit of fix**:
- Pure documentation; can't break anything.
- Risk: NT-V3 PR #16 was the rewrite. Adding §3.2.1 here means either rebasing #16 (force-push churn) OR a follow-up doc PR. The follow-up is simpler.

**Recommended action**: follow-up doc commit on the γ branch, or a separate doc-only PR stacked on γ.

---

### Finding #13 (P1) — `35_audit_log_immutability` rollback STILL missing

**Where**: `postgres/rollback/` (NT-V3 PR #5)

**Evidence**: `git ls-tree fix/hardcoded-ops-pipeline -- postgres/rollback/` shows no `35_audit_log_immutability.rollback.sql`. `test_h_schema_rollbacks::test_every_init_has_a_rollback` will fail on this gap.

**Proposed fix**: author the rollback. Reverses the forward migration's: REVOKE writes from `nautilus`, DROP TRIGGER `aaa_compute_audit_hash`, DROP FUNCTION `compute_audit_hash`, ALTER TABLE DROP COLUMN `audit_hash`, DROP VIEW `v_audit_log`, DROP CONSTRAINT `chk_amendment_has_orig`, restore ownership to `nt_trading_ops`, restore GRANTS.

**Adversarial audit of fix**:
- "Rolling back audit-log immutability" is an action that should require operator approval — it removes a security control. If the rollback script can be run by mistake, that's a regression. Add a refuse-by-default guard:
  ```sql
  DO $$
  BEGIN
    IF current_setting('audit_rollback_explicit', true) IS DISTINCT FROM 'I_KNOW_WHAT_I_AM_DOING' THEN
      RAISE EXCEPTION 'Refusing to rollback audit immutability without explicit operator consent.';
    END IF;
  END $$;
  ```
- This converts the rollback from "automatable" to "operator-confirmed". The CI gate test just checks the file exists; it doesn't run it. So the guard doesn't break the gate.
- What if the rollback genuinely needs to run during a forensic incident? The operator sets the GUC and proceeds. Test on a sandbox cluster.

**Recommended action**: author the rollback with the explicit-consent guard. Update `test_h_schema_rollbacks` to verify the guard exists too.

---

### Finding #14 (P1) — Init 37 docstring references non-existent NS function

**Proposed fix**: edit the docstring on `postgres/init/37_aud009_backfill_strategy_config_metadata.sql:9-13` to read "the runner-side seed in `strategies/shared/nui_pg_wiring.py::seed_strategy_config_metadata` (introduced in NS PR feature/slbt-port → main, currently in flight) will be called from init_nui_and_pg AND from the 4 custom-init strategies once that merge lands."

**Adversarial audit of fix**:
- Pure docstring change; can't break anything.
- Alternative: hold PR #5 until the NS function actually exists on main. Larger coordination cost; not warranted for a docstring.

**Recommended action**: docstring edit. One-line commit.

---

### Finding #15 (P1) — CR Finding #5 not actually fixed despite badge

**Proposed fix**: in `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/STRATEGY.md`, replace line 10's `/home/neelesh/Nautilus_Strategies/strategies` with the container mount mapping (`/app/strategies` ← host repo via bind-mount; see docker-compose).

**Adversarial audit of fix**:
- Trivial. Risk: maybe the line is intentionally pointing at the host path for an "operator on neelesh's machine" debugging context. If so, document that. Otherwise, fix.

**Recommended action**: one-line fix; piggyback on any next NS commit.

---

### Finding #16 (P1) — Error-message drift on 404

**Proposed fix**: in `routers/strategies.py`, `routers/strategies_2.py`, `routers/trades.py`, change `_check_strategy_exists_local` to raise `HTTPException(404, f"Strategy '{sid}' not found")` — matching the original.

**Adversarial audit of fix**:
- Trivial alignment. Risk: any test that asserts the new (carved-out) message would need updating. Grep tests.
- Alternative: change manager.py's `_check_strategy_exists` to also strip the sid. Either is fine; aligning on the more-informative form is better for operators.

**Recommended action**: align on `f"Strategy '{sid}' not found"` (more informative). One file each.

---

### Finding #17 (P1) — PR #14's `enqueue_durable_command` writes the retired `commands` table

**Proposed fix**: rebase PR #14 onto post-β main. The helper is rewritten to write only `nui_commands`, drop the "PG commands table + SQLite mirror" docstring, and remove `_mirror_command_to_sqlite`. The helper becomes a thin wrapper around the post-β `nui_commands` INSERT path.

**Adversarial audit of fix**:
- PR #14 is stacked on `feat/a3-t1-trades-router` (pre-β). Rebasing onto post-β changes the stack base. Cascade rebases through every PR stacked above (none currently, but if anything stacks on #14 later, that's a future-proof concern).
- The rewrite removes a non-trivial chunk of the helper (the SQLite mirror code path). Verify nothing else in the codebase imports `_mirror_command_to_sqlite` directly.
- What if some operator tooling expects the legacy `commands` table to exist (even empty)? After β + δ retire it, this concern is moot. If δ ships before #14 lands, the helper would write to a non-existent table → 42P01. If #14 lands before δ, the helper writes successfully but the rows are never read → silent data accumulation in `commands`. Sequencing matters.

**Recommended action**: rebase PR #14 onto post-β (after #18/#19 merge). Drop the SQLite mirror code path. Migrate `force_exit`'s helper call to use the post-β version.

---

### Finding #18 (P1) — A3.T3 regex gaps

**Proposed fix**: extend `_EXCEPT_PATTERN` to use `re.DOTALL` for multi-line parenthesized tuples; add a second pattern for `except ModuleNotFoundError`. Or simpler: switch from regex to AST-based detection (parse the file with `ast.parse`, walk the tree for `Try.handlers`, check if the handler type is `ImportError` or `ModuleNotFoundError`).

**Adversarial audit of fix**:
- Regex extension: easy but fragile. Multi-line parenthesized tuples with line continuation are awkward to match.
- AST-based: robust, but adds a parse step per file. For ~200 NT-V3 .py files, that's <1 s. Negligible.
- AST approach also catches `except (Exception,):` patterns that would silently include ImportError. If the goal is to reduce ALL silent ImportError swallows, this is the right approach.

**Recommended action**: convert `nt001_no_silent_import_error.py` to AST-based. Adds maybe 30 LoC, removes 3 regex risks.

---

### Findings #19–#33 (P2/P3) — abbreviated

For brevity, the P2/P3 findings each have a "trivial fix + no adversarial concern" remediation. The full per-finding rationale is in the cluster subagent outputs (preserved verbatim in the appendix). Each is independently mergeable as a one-or-two-line follow-up commit on the relevant branch.

---

## 4. Cross-cutting observations

1. **Stack ordering is the dominant risk.** PR #5 (omnibus) + #18/#19/NS#4/#5 (A3.T5) + #6-#13 (carve) all branch off `main` and interact non-trivially when merged in arbitrary order. Findings #3 (NS#3 vs NS#5), #5/#6 (init-36 collision + bootstrap order), #8 (PR #12 vs #13), #17 (PR #14 vs β) all share this root cause. **The remediation is a merge-order plan, not per-PR fixes.**

2. **Single-writer story is unfinished.** A3.T2.0 scaffold (PR #14) extracts the helper but the helper writes the legacy `commands` table that A3.T5-β just retired. The two workstreams converged independently. Either PR #14 rebases onto post-β (finding #17) or PR #14 is closed and the helper extraction is re-done atop the post-β code.

3. **CodeRabbit free tier is insufficient for this stack.** 11 of 18 PRs got auto-skipped (file count or branch base). The "✅ Addressed" badge on NS #2 finding #5 was false-positive (finding #15). For a stack of this size, an LLM-judge-based review (this audit) is the only practical path.

4. **The carved routers were not deploy-tested.** Finding #7 (Dockerfile gap) means the image cannot run any of the carved code. Finding #8 (PR #12 break) means a partial-stack merge breaks `/forceexit`. Both should have been caught by `docker compose up` + a smoke-test before any of #6-#13 opened. Recommend adding a CI step that builds the image + runs a 5-endpoint smoke test on every PR in the carve stack.

5. **The lease semantics fix (β) addressed the completion-write race but not the claim race.** Finding #1 shows the SDK still claims with SELECT-then-UPDATE. The handover doc described β as fixing "BUG-B + BUG-D" — BUG-B-as-claim-atomicity is only fixed on the bridge side. Worth a follow-up PR titled "A3.T5-β.1: tighten SDK claim atomicity to match bridge."

---

## 5. Recommended merge order

Based on the findings above, here's the minimum-rework order to land everything safely:

1. **Fix findings #1, #2, #4, #5, #9, #10 in NEW PRs stacked atop existing β/γ** (one consolidated NT-V3 + NS pair).
2. **Close NS PR #3** (finding #3) — superseded.
3. **Merge NS PR #4 + NT-V3 PR #18** (β) after the #1/#2 fixes land on the same branches.
4. **Merge NS PR #5 + NT-V3 PR #19** (γ).
5. **Decide PR #5 vs A3.T5 init-36 collision** (the original scope question — option 1 or option 2). Resolve before any of PR #5 / #18 / #19 merges to `main`.
6. **Fix finding #7 (Dockerfile)** in a separate "image structure" PR before any of #6-#13 merge.
7. **Backport finding #8 into PR #12** so #12 is independently mergeable, OR commit to atomic #12+#13 merge.
8. **Merge #6 → #13 in sequence** after finding #7 is resolved.
9. **Rebase PR #14 onto post-β** (finding #17), merge.
10. **Merge PR #15.**
11. **Land remaining P1/P2 fixes** (findings #11, #12, #13, #14, #15, #16, #18, #19, #21, #22, #23, #25, #27) as small follow-up commits on the relevant branches.
12. **Then** δ.

This sequence assumes the scope question is resolved in favour of option 1 (init-file path); option 2 (Alembic) would re-shuffle steps 1-5.

---

## Appendix: subagent full outputs

The four parallel deep-review subagent outputs are preserved as JSONL transcripts at:
- Cluster 1 (router carve): `/tmp/claude-1000/-home-neelesh/3aa82e1f-92c0-4c91-abf1-ee549c6eb86f/tasks/a189a6de148d4d6d6.output`
- Cluster 3 (command bus): `/tmp/claude-1000/-home-neelesh/3aa82e1f-92c0-4c91-abf1-ee549c6eb86f/tasks/a3dd1d4a16322604a.output`
- Cluster 4 (omnibus + NS#2): `/tmp/claude-1000/-home-neelesh/3aa82e1f-92c0-4c91-abf1-ee549c6eb86f/tasks/aea2355f0ee2d050f.output`

Cluster 2 (scaffolds) was reviewed inline in the main session; see findings #17, #18, #26.
