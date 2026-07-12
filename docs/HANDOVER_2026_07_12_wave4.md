# HANDOVER — NT-V3 v2-Hardening, Wave 4 in flight (2026-07-12, supersedes HANDOVER_2026_07_12.md)

You are continuing the NT-V3 v2-hardening P1/P2 engagement. **Wave 0–3 are DONE + deployed live.** **Wave 4 (table removals) is IN FLIGHT: T-P2-11 and T-P2-10 are CODE-COMPLETE, audited (2×2, 0C/0H), and PR'd but NOT merged/deployed.** Your job: run the **T-P2-GUARD** gate, get the operator gates, merge + deploy the open Wave-4 PRs, then finish T-P2-09 → T-P2-08 → T-P2-07, then T-P2-12, then Wave 5, then the deferred items. DO NOT DRIFT — authoritative ticket list is `docs/PLAN_FINAL_P1_P2_TICKETS.md`.

## READ FIRST (canonical, in order)
1. `docs/PLAN_FINAL_P1_P2_TICKETS.md` — authoritative ticketed execution list + gate register.
2. `docs/FIX_LOG_P2.md` (append-only) — last entries = T-P2-11 + T-P2-10 (each carries its full R1/R2 audit block + the grants-baseline reconcile note).
3. Memory: `project_tp205_nui_writers_regression_2026_07_12.md` (the #88 fix T-P2-GUARD protects) + `project_t_p2_05_timestamp_convention_2026_07_12.md` + `MEMORY.md` top entries.
4. NT-V3 `CLAUDE.md` §1 (2×2 review + human checkpoint), §5 (anti-drift). NS `CLAUDE.md` (same discipline for the coupled NS PRs).

## VERIFIED STATE (RE-QUERY before trusting — it drifts)
- NT-V3 main = `f61fafb` (+ this handover commit). NS main = **`7b4be10`** (PR #88 T-P2-05 NS-writer regression fix merged 2026-07-12 — the fix T-P2-GUARD protects).
- alembic head (DB + on-disk main) = **`005_timestamp_convention`**; single-head chain 001→005. (Wave-4 migrations 006/007 live ONLY on the open PR branches, not main.)
- Live PG: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading`.
- Fleet: 16/16 healthy (6 runners + manager + relay + 8 infra). Demo (trades disposable).
- Host python `/home/neelesh/myenv/bin/python` = pytest+psycopg2. NS bridge tests need the `nt-v3-nautilus-runner-test:latest` image (`docker run --rm -v $PWD:/work -w /work -e PYTHONPATH=/work --entrypoint python nt-v3-nautilus-runner-test:latest -m pytest <file> -q`). The NT-V3 initdb+alembic gate needs a manager image that bakes the new migration — `docker build -f nui/manager/Dockerfile -t nt-v3-manager:<tag> .` then `NT_V3_MANAGER_IMAGE=<tag> pytest tests/test_initdb_replay.py`.

## STATUS LEDGER (cross-checked 2026-07-12)
**DONE + deployed live:** Wave 0 T-P2-02a (#113). Wave 1 T-P1-02/04, T-P2-02b/02c/13, T-P2-06 (#114 + NS `8c050e5`). Wave 2 T-P1-03/06, T-P1-05 audit-limb (#115). Wave 3 T-P2-03 (#117, 07-06), T-P2-04 (#119/#83, 07-11), T-P2-05 (#120, 07-12). NS #88 (T-P2-05 NS-writer regression fix, `0348f8a`/`7b4be10`, 07-12).
**NOTE — the prior handover's "UNVERIFIED Wave 1/2" flags were WRONG:** all Wave 1/2 tickets are merged + deployed. The ONLY unstarted non-removal ticket is **T-P2-01** (schema-version-on-restart gate — ungated CODE, deliberately skipped in Wave 2; partly redundant with the existing manager head-assert at `nui/manager/db.py:240-260`).

**CODE-COMPLETE + PR'd, NOT merged (Wave 4):**
- **T-P2-11** (drop `queue_fill_alerts`, writer repointed to `events`): NT-V3 **PR #121**, NS **PR #86**. alembic 006. 2×2 audited 0C/0H.
- **T-P2-10** (drop `order_book_snapshots` + dead `on_order_book_deltas`): NT-V3 **PR #122**, NS **PR #87**. alembic 007. 2×2 audited 0C/0H. **STACKS on T-P2-11** (007 `down_revision`=006). **Merge order: #121→#122 (NT-V3), #86→#87 (NS).**

**NOT started (remaining Wave 4):** T-P2-09 (drop `command_log`), T-P2-08 (legacy commands repoint+drop), T-P2-07 (drop `order_attempts` cluster — LAST, largest, blocked on Q-P2i).

---

## ⛔ T-P2-GUARD — verify Wave-4 merges do not revert the T-P2-05 NS-writer fix (BLOCKS every Wave-4 merge/deploy)

**Why:** NS PR #88 (`0348f8a`) fixed a fleet-wide regression — the T-P2-05 timestamptz migration had missed the NS-side writers, so `recon_adopt` + `nui_commands` claim/complete polls in `NUIBridgeActor` aborted every cycle. Fix = bind `now()`/`to_timestamp()` (not `EXTRACT(EPOCH …)`/`time.time()`) into the timestamptz columns `nui_commands.{lease_expires_ts,acked_at,completed_at}` and `metadata.updated_at`. The t-p2-10/t-p2-11 NS branches were **cut from `58282c6` (BEFORE #88)** and refactor `nui_bridge_actor.py` heavily (~−109 lines). A naive/mis-resolved merge can silently drop the fix. Memory: `project_tp205_nui_writers_regression_2026_07_12.md`.

**Pre-merge evidence already captured (2026-07-12):** `git merge-tree --write-tree hardening/t-p2-10 origin/main` = exit 0, NO conflict; `git diff origin/main...hardening/t-p2-10 -- .../nui_bridge_actor.py` touches only the queue_fill + order_book regions, NOT the #88 writer binds → a standard 3-way merge preserves #88. **Still run the gate below** (defense-in-depth; also catches a bad squash/rebase or a future re-cut branch).

**Run BEFORE merging each Wave-4 NS PR, and AGAIN on `main` immediately AFTER each merges:**
1. `cd /home/neelesh/Nautilus_Strategies && docker run --rm -v "$PWD":/work -w /work -e PYTHONPATH=/work --entrypoint python nt-v3-nautilus-runner-test:latest -m pytest tests/test_tp205_timestamptz_writers.py -v` — **must PASS** (catches SET-form reversions like `lease_expires_ts = EXTRACT(EPOCH FROM NOW()) + 120` and bare-`%s` SET binds).
2. MANUAL check the lint can't catch — positional `INSERT … VALUES` forms:
   `grep -n "EXTRACT(EPOCH FROM now())" strategies/shared/nui_bridge_actor.py strategies/shared/circuit_breaker.py strategies/shared/command_projection.py strategies/run.py`
   The ONLY allowed hit is `command_projection.py`'s `INSERT INTO nui_audit_log (ts, …) VALUES (COALESCE(%s, EXTRACT(EPOCH FROM now())) …)` — that column is an intentional double-precision carve-out. ANY other hit = the refactor reverted the fix; re-apply `now()`/`to_timestamp()` at that site.
3. `grep -nE "VALUES *\([^)]*%s[^)]*\)"` on the same 4 files — confirm every bind into `metadata.updated_at` / `nui_commands` timestamptz cols is wrapped in `to_timestamp()` or uses `now()`.
4. If clean, resolve the merge KEEPING the `now()`/`to_timestamp()` forms. Post-deploy live-verify: after restart, `docker logs --since 60s <strategy-container> | grep -c 'lease_expires_ts.*numeric'` must be **0** on all containers.

**Do NOT let t-p2-10 or t-p2-11 merge to main until steps 1–3 are green. Re-run 1–3 on main after each merge; run 4 after the Wave-4 live apply.**

---

## REMAINING WORK — in this order

### 0. Get operator gates (before the gated work): **Q-P2a** (maintenance window for the Wave-4 removal fleet-restart), **Q-P2i** (execution_quality disposition — blocks T-P2-07), **Q-P2d** (keep/delete `/pnl_decomposition` — T-P2-07). Q24 (removal-list approval) already GRANTED 2026-07-12.

### 1. Merge + deploy the open Wave-4 PRs (T-P2-11 then T-P2-10), gated by Q-P2a + T-P2-GUARD.
Deploy topology (proven 003/004/005, reuse exactly): merge NS PR then NT-V3 PR → roll host checkouts to main → rollback-tag running images `:pre-<ticket>-rollback` → rebuild `manager`+`telegram-relay` from main → window: stop 6 runners+relay+manager → drain-check `pg_stat_activity` (0 non-idle/0 idle-in-tx) → forensic BEFORE → `alembic upgrade head` via one-off (`docker compose run --rm --no-deps --entrypoint sh manager -c "alembic -c /app/alembic/alembic.ini upgrade head"`) → confirm head → recreate 006/007-aware manager (boot-gate asserts head) + relay → `bash scripts/fleet-restart.sh --gap 30 --rate-aware <runner names>`. **AT THE DROP WINDOW also do the GRANTS-BASELINE RECONCILE** (both tickets' FIX_LOG entries): remove the dropped table's 3 role-blocks from `docs/sys_docs/_evidence/2026-07/expected_grants.yaml` AND re-run `scripts/dump-pg-grants.sh` to refresh `captured_grants.yaml`, so `test_p1_least_privilege.py::test_captured_matches_expected_grants` stays green.

### 2. T-P2-09 (drop `command_log`) — Q24 ✓, needs Q-P2a. **Plan MISSED the call sites** — remove `ops/telegram-relay/commands_writer.py:172`(sent)/`:193`(failed) in addition to the def `:301-327`, else NameError. Verify-before-destroy: confirm the ~36 rows' lifecycle facts are covered in `nui_audit_log`/`nui_commands`. (Note: `command_log.created_ts/sent_ts` are T-P2-05 carve-outs precisely because this table is dropped here.)

### 3. T-P2-08 (legacy commands repoint+drop) — Q24 ✓, unblocked by T-P2-05. Delete the WHOLE `_reap_stale_pg_commands` (`nui/manager/background.py:132-157`) **and its thread registration** in `_start_background_threads`; field map `lifecycle_state`/`issued_at→created_ts`/`completed_at→processed_ts`/`error_detail→result_msg`/`command→action`. Endpoint has no live UI consumer.

### 4. T-P2-07 LAST (drop `order_attempts` cluster) — **BLOCKED on Q-P2i**: `DROP TABLE order_attempts CASCADE` silently drops the `execution_quality` VIEW (`01_schema.sql:100`) → 500s `GET /strategies/{sid}/execution_quality` + breaks the slippage/latency KPI panel (`v3_ext.jsx:249-262`). Q-P2i = redefine view over `order_events` (viable) vs drop view+endpoint+panel. audit_log repoint: inline psycopg2 `%s` INSERT into `nui_audit_log` in the existing atomic txn (`trades.py:443-457`), NOT `_write_audit_log`; `ts` uses column default (epoch-float), NOT `NOW()`. Boot-gate dead-name tuple `run.py:2223-2234`. Also gate Q-P2d.

### 5. T-P2-12 — Data-domain register (CODE, mostly docs) — gate **Q-P2g** (confirm by-design split retention). U-P2d closed.

### 6. Wave 5 — LIVE-gated security (own windows): **T-P1-01** (Binance key-scope gate + rotation — gate Q1; use the SDK's own stdlib signer `venue_binance.py:_make_signer`/`_signed_get`; fleet 100% `--demo` so it arms on first `--live`). **T-P1-05 REMEDIATION** (role separation — `nt_trading_ops` is SUPERUSER; repoint service DSNs to scoped roles — separate drain-checked window; role-separation approval gate).

### 7. T-P2-01 — schema-version-on-restart gate (ungated CODE; the one skipped Wave-2 ticket). Per-strategy canary flag; partly redundant with `nui/manager/db.py:240-260`. Do or explicitly defer with the operator.

### 8. Carry-forward FOLLOW-UPS (filed, out of scope of the above):
- **Dead `_check_queue_fill`** wire-or-delete (the `hasattr(self,"kernel")` guard is always False on a nautilus Actor → the AL-P2-CAT-011 queue-monitor never fires; discovered in T-P2-11 R2).
- **`test_h_schema_rollbacks` pre-existing RED** — init `48_nui_commands_lifecycle`/`49_nui_commands_target_positions`/`50_strategy_instrument_claims` shipped without paired `postgres/rollback/*.sql` (silently red on main since Phase 15); 48/49 rollbacks are DROP COLUMN on the live nui_commands lifecycle table — own verification warranted.
- **M2** (T-P2-05) — CI behavioral test for `prune_operational_logs` v2. **L-1** — stale SQLite `nui/db/init_db.sql`.

## OPEN OPERATOR GATES
Q-P2a (Wave-4 window) · Q-P2i (execution_quality — T-P2-07) · Q-P2d (`/pnl_decomposition` — T-P2-07) · Q-P2g (T-P2-12) · Q1 (T-P1-01) · role-separation approval (T-P1-05). **Q24 = GRANTED.**

## METHOD (non-negotiable, per CLAUDE.md §1/§5)
Strict per-ticket loop: RE-QUERY live state → failing behavioral test FIRST (not substring-grep) → NT-core cross-check → fix → FIX_LOG_P2 entry → full test run → **DELEGATED 2×2 adversarial audit (≥2 rounds, distinct lenses; 3-cycle cap)** → **SURFACE findings to operator with a proposed fix each BEFORE applying (human checkpoint)** → commit (one per ticket, explicit file staging — NEVER `git add -A`; unrelated Obsidian_Knowledgebase deletions live in the tree) → PR with the Audit-rounds block → operator-gated LIVE apply. Alembic for ALL existing-table changes; frozen init files NEVER edited. Migrations: `SET LOCAL lock_timeout='3s'` + dry-run BEGIN…ROLLBACK vs live before applying; downgrade recreates from a live `pg_dump --schema-only` capture; verify-before-destroy (0-rows + 0-readers + not-in-boot-gate + pg_depend + grants-baseline). **Never trust the checkout branch** — verify `git branch --show-current` before every commit (a concurrent session moves the shared tree; the Wave-4 branches STACK, so t-p2-10 sits on t-p2-11).

**Start by: re-querying live state, reading the 5 canonical docs, then — when the operator grants Q-P2a — running T-P2-GUARD and merging/deploying #121/#86 then #122/#87. Then T-P2-09.**
