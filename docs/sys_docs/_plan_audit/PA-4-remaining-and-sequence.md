# Plan Audit 4 — Remaining DPs + Build Sequence Coherence
**Auditor:** adversarial code review  
**Date:** 2026-05-09  
**Plan:** `docs/sys_docs/NUI_WAVE5_IMPL_PLAN.md`  
**Codebase root:** `/home/neelesh/NT-V3/`

---

## DP-23 — Scripts default to wrong NUI port 8096 vs 8095

**Verdict:** CONFIRMED — with line-number precision note

**Root cause check:**  
`scripts/pg-backup.sh:51` reads exactly:
```
NUI_PORT="${NUI_PORT:-8096}"
```
Confirmed at line 51. `docker-compose.yml:245` confirms the manager binds on 8095: `"${NT_V3_MANAGER_HOST_BIND:-127.0.0.1}:${NT_V3_MANAGER_PORT:-8095}:8095"`. `Dockerfile:63` confirms `EXPOSE 8095` and `ENV NAUTILUS_UI_PORT=8095`. Bug is real.

`scripts/rotate_nui_password.sh:30` reads:
```
PORT="${NT_V3_MANAGER_PORT:-8096}"
```
Confirmed at line 30. Bug is real.

**Fix check:** Both one-line changes (`8096` → `8095`) are correct and complete. No other port references in either script need updating.

**Issues:** None. Both root-cause lines and proposed fixes are exact.

---

## DP-24 — OPERATIONS.md §7 references non-existent secret filename

**Verdict:** CONFIRMED

**Root cause check:**  
`docs/sys_docs/OPERATIONS.md:390` reads:
```
openssl rand -base64 48 > secrets/jwt_secret.secret
```
Confirmed at line 390. The manager reads `secrets/nautilus_ui_secret.secret` (confirmed by `docker-compose.yml:54` and the `nautilus_ui_secret` Docker secret name). `docs/SESSION_AND_PASSWORD.md` exists at `docs/SESSION_AND_PASSWORD.md` — the cross-link target is a real file.

**Fix check:**  
The plan fixes line 390 (the wrong filename) and adds a cross-link after line 406. Both are correct. The `SESSION_AND_PASSWORD.md` target exists — the cross-link will resolve.

**Issues:**  
The build sequence places DP-24 at step **3.21** (Pass 3 — "Frontend only"). This is a docs-only change to `OPERATIONS.md`. It is not a frontend change (no JS/JSX). It should be in Pass 1 (docs/ops changes) alongside DP-39 and DP-40, or at minimum acknowledged as a docs change placed in the frontend pass for convenience. No runtime impact, but the Pass 3 commit message label "Frontend" is misleading.

---

## DP-25 — pnl_decomposition covers LONGs only; slippage sign inverted

**Verdict:** CONFIRMED root cause — FIX-BUG in proposed fix (critical double-counting defect)

**Root cause check:**  
The three cited bugs all exist exactly as described:

1. **LONG-only CTE** (pnl_decomposition.py:79-81, 95-97): `ranked_entries` filters `f.side = 'buy'` (line 80); `ranked_exits` filters `f.side = 'sell'` (line 96). SHORT entries (sell) and SHORT exits (buy) are entirely excluded. Root cause confirmed.

2. **Slippage sign** (pnl_decomposition.py:122): `total_pnl = gross_pnl - total_fees + slippage_cost` at line 122 — adds `slippage_cost`. Entry slippage is computed as `(fill_price - signal_price) * qty` (positive = adverse for a long buy) and exit slippage as `(signal_price - fill_price) * qty` (positive = adverse for a long sell). Both are positive costs. Adding them inflates P&L instead of reducing it. Root cause confirmed.

3. **gross_pnl sign** (pnl_decomposition.py:103): `SUM((ex.fill_price - e.fill_price) * e.fill_qty)` is correct for LONGs, wrong for SHORTs. Root cause confirmed.

**Fix check — CRITICAL BUG in proposed fix:**

The plan's UNION ALL approach constructs four CTEs:
- `long_entries`: `side='sell'` ... wait, re-reading the plan:

```sql
long_entries: WHERE ... AND f.side = 'buy'
long_exits:   WHERE ... AND f.side = 'sell'
short_entries: WHERE ... AND f.side = 'sell'   -- same query as long_exits
short_exits:   WHERE ... AND f.side = 'buy'    -- same query as long_entries
```

`short_entries` and `long_exits` are **identical queries** — both filter `f.side = 'sell'`. `short_exits` and `long_entries` are **identical queries** — both filter `f.side = 'buy'`. For a bidir strategy, this means every LONG trade is also counted as a SHORT trade (reversed), and every SHORT trade is also counted as a LONG trade (reversed). The UNION ALL produces **double the correct trade count** and double the fees, with partially offsetting gross_pnl terms.

The plan's own "Known limitation" note acknowledges: "without a `direction` column in `fills`, this CTE overlaps with LONG CTE if a symbol was traded both ways in the same period." But the overlap is not limited to same-symbol bidir strategies in the same period — it is STRUCTURAL: without a `direction` column, there is NO way to distinguish a SHORT entry (`side='sell'`) from a LONG exit (`side='sell'`). The fix does not solve the problem it claims to solve for any bidir strategy; it makes it worse by guaranteeing double-counting.

For LONG-only strategies the fix is safe (long_entries/long_exits work correctly; short_entries/short_exits produce zero pairs since there are no offsetting buy/sell rows at the same rn). The fix is only correct for single-direction strategies. The `alpha_pnl` formula at line 133 is not updated by the plan — the plan states "Lines 124–135 (`return PnLComponents(...)`) are unchanged" — this is correct since `alpha_pnl=total_pnl + abs(total_fees) - slippage_cost` works correctly once `slippage_cost` is forced negative.

**Issues:**  
1. **CRITICAL**: The proposed SHORT CTE is structurally identical to the existing LONG CTE (same SQL, reversed sides) and cannot correctly pair SHORT entries to SHORT exits without a `direction` column in `fills`. The plan should either (a) add `direction TEXT NOT NULL` to `fills` as a prerequisite (schema migration) before this fix, or (b) keep the fix LONG-only and document it as such, fixing only the slippage sign for now.  
2. The "Known limitation" comment is too weak — it should be a hard guard (`RAISE EXCEPTION` or a Python warning) for bidir strategies, not a code comment.  
3. Line numbers in plan are slightly off: the plan cites `pnl_decomposition.py:79-81,95-97` — actual `side='buy'` filter is at line 80, `side='sell'` at line 96. The plan cites `:122` for the slippage formula — actual line is 122. Confirmed.

---

## DP-26 — SMA200 accepts N < 200; ATR rank uses <= causing upward bias

**Verdict:** CONFIRMED

**Root cause check:**  
`manager.py:3115`: `if len(closes) >= 50:` — confirmed at line 3115.  
`manager.py:3116`: `sma200 = sum(closes[:200]) / float(min(len(closes), 200))` — confirmed at line 3116. When `len(closes) < 200`, the divisor shrinks below 200, computing a wrong shorter-window SMA and labelling it SMA200.  
`manager.py:3214`: `pos = sum(1 for v in sorted_window if v <= current_atr)` — confirmed at line 3214. `<=` counts the current value as strictly above all values equal to it, inflating rank when duplicates exist.

All three root-cause lines confirmed exactly.

**Fix check:**  
```python
# manager.py:3115-3116 AFTER
if len(closes) >= 200:
    sma200 = sum(closes[:200]) / 200.0
```
Correct. If < 200 candles available, `sma200` remains 0.0 (its default) and the dashboard correctly shows no SMA200 value.

```python
# manager.py:3214 AFTER
pos = sum(1 for v in sorted_window if v < current_atr)
```
Correct. Strict less-than counts only values strictly below the current ATR. Since `atr_rank = pos / float(len(sorted_window))`, equal values no longer inflate the percentile.

**Issues:** None. Both fixes are exact and correct. No missing cases.

---

## DP-27 — Propagate JWT sub claim into _write_audit_log / _audit_v3

**Verdict:** CONFIRMED — with line-number precision note

**Root cause check:**  

1. `_audit_v3` at `manager.py:3510–3521`: hardcodes `actor="web_ui"` in the `_write_audit_log` call at line 3516: `db, time.time(), "web_ui", "web_ui"` — the 4th argument is `actor`. Confirmed.

2. `force_exit` `_audit_reject` closure: the plan cites `manager.py:1262`. Actual code reads:
   - Line 1261: `time.time(),`
   - Line 1262: `"web_ui",`  ← this is the `source` arg, not the `actor`
   - Line 1263: `"",`  ← this is the `actor` arg (the empty string the plan wants to fix)
   
   The plan says "manager.py:1262" for the `""` actor arg, but line 1262 is the `"web_ui"` source arg; `""` is at line 1263. **Line reference is off by one.** The bug itself (empty actor) is real and confirmed at line 1263.

3. `submit_command` `_runtime_insert`: plan cites `manager.py:2336`. Actual code reads:
   - Line 2336: `"web_ui",`  ← this is the `source` arg
   - Line 2337: `"",`  ← this is the `actor` arg (empty string)
   
   The plan says "manager.py:2336" for the `""` actor arg, but line 2336 is `"web_ui"` source; `""` is at line 2337. **Line reference is off by one here too.** The bug itself is real and confirmed at line 2337.

**Fix check:**  
(A) Adding `actor: str = "web_ui"` param to `_audit_v3` and forwarding it: correct design.  
(B) Threading `actor=_.get("sub", "web_ui")` through 12 `_audit_v3` call sites: correct. `require_auth` returns decoded JWT dict; `_` is always available at those call sites.  
(C) Fixing direct `_write_audit_log` calls at `force_exit` `_audit_reject` and `submit_command`: correct. The closure at `_audit_reject` captures `_` from `force_exit`'s outer scope — this is valid because `force_exit` receives `_=Depends(require_auth)`.

**Issues:**  
1. Line references in the plan for the direct `_write_audit_log` fixes are each off by one: plan says `1262` for the empty actor (actual: line 1263); plan says `2336` for the empty actor (actual: line 2337). The developer must adjust by one line when applying the fix. Not a fatal error but will cause confusion.  
2. The plan's "BEFORE" snippet for the `force_exit` fix shows `_write_audit_log(db, time.time(), "web_ui", "", sid, ...)` which is correct structurally — the build-time developer can locate it. The off-by-one only matters if using line numbers directly.

---

## DP-39 — OPERATIONS.md §4 Path B/C reference non-existent pg_restore workflow

**Verdict:** CONFIRMED

**Root cause check:**  
`docs/sys_docs/OPERATIONS.md:222-261` confirmed to contain Path B and Path C using manual `pg_restore` commands:
- Line 232: `docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading --clean --if-exists < "$LATEST"`
- Line 255: same `pg_restore` command for Path C
- Line 258–261: Path C step 3 says "Configure recovery_target_time + restart PG (full procedure: see PostgreSQL docs, 'Continuous Archiving and Point-in-Time Recovery')" — placeholder with no commands.

`scripts/pgbackrest-restore.sh` exists at `scripts/pgbackrest-restore.sh`. Neither path references it. Root cause confirmed.

**Fix check:**  
The proposed Path B and Path C replacements use `scripts/pgbackrest-restore.sh`. The script exists. The runbook text is actionable and complete (stop → restore → start → smoke-test). The confirmation phrase `overwrite-live-cluster` is documented. The `TARGET_TIME` variable and `pg_wal_replay_resume()` promotion step are included.

**Issues:**  
1. The plan's dependency note says "pgBackRest repo must exist (`data/pgbackrest-repo/`) — created by WS-1 Stage 3. If pgbackrest repo is absent, Path B falls back to the pg_dump restore." But the proposed replacement text for Path B **completely removes** the `pg_restore` fallback commands. An operator on a system without a pgBackRest repo (WS-1 Stage 3 not yet applied) following the new runbook will have no fallback path. The plan should either (a) retain the pg_restore block as a conditional fallback, or (b) add a pre-flight check at the start of Path B: `if [[ ! -d data/pgbackrest-repo ]]; then echo "pgbackrest repo absent — use legacy pg_restore path (see OPERATIONS.md git history)"; exit 1; fi`.  
2. The plan has DP-39 in **Pass 1** (step 1.5) but also in the `docs/sys_docs/OPERATIONS.md:222-261` range. Pass 1 is correctly identified as the place for this ops-doc change. No misclassification for DP-39.

---

## DP-40 — No MIGRATING_FROM_V2.md; no single-page V2→V3 cutover guide

**Verdict:** CONFIRMED (file absent) — fix is correct

**Root cause check:**  
`docs/MIGRATING_FROM_V2.md` does not exist (verified). The three referenced scripts all exist:
- `scripts/cutover-from-v2.sh` — present
- `scripts/migrate-v2-data.sh` — present
- `scripts/decommission-v2.sh` — present

The plan's claim that no single-page guide exists is confirmed.

**Fix check:**  
The plan calls for creating a 6-section guide with specific content. All referenced scripts exist. The structure (overview → pre-flight → cutover gate → decommission → rollback → verification checklist) is logical and complete.

**Issues:**  
1. The plan says "Strategy/trade tables are NOT migrated" — this should be verified against `scripts/migrate-v2-data.sh` to ensure the doc is accurate. Not audited here (out of scope), but a developer should confirm before writing the doc.  
2. The verification checklist at section 6 shows `docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT COUNT(*) FROM candles;"` — this is a row-count check which, per the project's `feedback_verify_before_destroy.md` standard, is NOT a migration proof. The checklist should be noted as a quick-check, not a migration verification. Minor documentation quality issue, not a blocker.

---

## Build Sequence Issues

### Issue 1: DP-03 at step 3.12 modifies manager.py — placed in "Frontend only" Pass 3

Step 3.12 lists `DP-03 | manager.py | Two-queue SSE`. `manager.py` is a backend Python file. Pass 3 is labelled "Frontend only (nt_data.js + v3_app.jsx, one commit, rebuild dist)". DP-03's manager.py changes are backend changes — they should be in Pass 2 alongside other manager.py edits, or Pass 3 must be renamed to "Backend + Frontend" for the second block (steps 3.12+).

The plan acknowledges this partially by noting "Two-queue SSE (large change, own sub-pass)" but does not rename Pass 3 or create a sub-pass. This means the Pass 3 commit will include both pure-frontend JS/JSX changes AND a large backend manager.py rewrite. If the manager.py SSE rewrite fails in Pass 3, it requires reverting the entire Pass 3 commit which also rolls back all frontend changes. Dependency isolation is broken.

### Issue 2: DP-25, DP-26, DP-27, DP-28, DP-29, DP-30, DP-34, DP-35, DP-36, DP-37, DP-40, DP-41 modify manager.py or backend Python — placed in Pass 3

Steps 3.22–3.30, 3.40–3.48 all modify `manager.py`, `commands.py`, or `pnl_decomposition.py` — Python backend files. Pass 3 is labelled "Frontend only". The Pass 3 commit message reads:

```
"[3.x.y] DP-02/03/04/05/07/08/10/12/14/15/16/17/20/21/24/25/26/27/28/29/30/31/32/33/34/35/36/37: NUI Wave 5 hardening — frontend"
```

This commit message includes DPs that modify backend files (`manager.py`, `pnl_decomposition.py`, `commands.py`). Labelling the commit "frontend" when it contains backend changes is inaccurate and complicates `git bisect` / blame for production bugs.

Specifically backend-only DPs mislabelled as "frontend" in Pass 3:
- DP-25 (step 3.22): `pnl_decomposition.py`
- DP-26 (steps 3.23, 3.24): `manager.py`
- DP-27 (steps 3.25, 3.26, 3.27): `manager.py`
- DP-28 (step 3.28): `manager.py`
- DP-29 (steps 3.29, 3.30): `manager.py`
- DP-30 (steps 3.31, 3.32): `commands.py`
- DP-34 (step 3.40): `manager.py`
- DP-35 (step 3.41): `manager.py`
- DP-36 (steps 3.42–3.45): `manager.py`
- DP-37 (steps 3.46–3.48): `manager.py`

### Issue 3: Pass 2 commit message does not list all DPs in Pass 2

Pass 2 commit message:
```
"[3.x.y] DP-04/06/08/09/10/13/14/18/19/22/23/44/45: backend hardening + port fix + JWT revocation + Pydantic models + path regex"
```

Pass 2 steps include DP-45A, DP-45B, DP-45C, DP-45D. The commit message aggregates these as "45" which is ambiguous. More critically, DP-45D is cited in the Pass 2 section header but does **not** appear in the step table (no step 2.24 for DP-45D). DP-45D is described as confirming envelope format on new endpoints — it may be implicit, but if it requires an explicit code change it has no assigned step.

### Issue 4: DP-03 dependency on DP-36/37 rewrite at steps 3.44/3.48

The plan states at DP-03's dependency note: "This DP is applied after DP-36's `sse_generator` rewrite (step 3.44). The final merged function incorporates both the registry tracking (DP-36) and the `id:`/`retry:`/replay logic (DP-37). Apply as a single integrated edit in Pass 3."

However, step 3.12 places DP-03 **before** steps 3.44 and 3.48 (DP-36 and DP-37 rewrites). The table ordering implies DP-03 is applied at step 3.12 and DP-36/DP-37 at steps 3.42–3.48. This is a **dependency inversion**: DP-03's design depends on DP-36/37's `sse_generator` rewrite being in place first, but DP-03 is sequenced before them in the table. The plan's note says "apply as a single integrated edit" but the table does not reflect a merged step — it shows DP-03 at 3.12 and DP-36 at 3.42–3.45. The developer must know to skip 3.12 and merge it with 3.44–3.48, which contradicts the sequential table format.

### Issue 5: DP-24 placed in Pass 3 ("Frontend only") despite being a docs change

Step 3.21 modifies `docs/sys_docs/OPERATIONS.md` — a documentation file, not a frontend file. DP-24 has no JS/JSX dependency and no dependency on any frontend change. It should be in Pass 1 alongside DP-39 (step 1.5 also modifies `OPERATIONS.md`). Both DP-24 and DP-39 touch `OPERATIONS.md` in different sections — placing them in the same Pass 1 commit reduces the chance of a merge conflict and ensures ops documentation is updated atomically.

### Issue 6: DP-45D has no assigned build step

The Pass 2 header mentions DP-45D ("Confirm `{"ok", "data", "error"}` envelope on DP-28/29 new endpoints") but there is no step 2.24 or equivalent for it. If DP-45D requires code changes (e.g., wrapping responses in envelope format), those changes have no build step and will be silently skipped.

### Issue 7: Potential conflict between steps 3.25–3.27 (DP-27) and steps 3.28–3.30 (DP-28, DP-29)

Steps 3.25–3.27 modify `_audit_v3` signature and all 12 call sites in `manager.py`. Steps 3.28–3.30 modify `modify_stop`, `recon_adopt`, `recon_accept` in `manager.py`. The `recon_adopt` and `recon_accept` endpoints added by DP-29 include `_audit_v3` calls — if DP-27 adds the `actor` param to `_audit_v3` at step 3.25, the DP-29 replacement code at steps 3.29–3.30 must already use the new `actor=_.get("sub","web_ui")` call signature. The plan shows DP-29's replacement code (plan lines 2304–2430) using `_audit_v3` but does not explicitly show the `actor=` kwarg in those calls. A developer applying steps in sequence may inadvertently add DP-29 `_audit_v3` calls without the `actor` param, undoing DP-27 for those sites.

### Summary table

| Issue | Severity | Steps affected |
|-------|----------|---------------|
| DP-03 backend change in "Frontend only" Pass 3 | Medium — misleading label; commit atomicity risk | 3.12 |
| DPs 25-30, 34-37 backend changes in Pass 3 "frontend" commit | Medium — inaccurate commit label | 3.22–3.48 |
| Pass 2 commit message omits DP-45D; no build step for it | Low-Medium — silent omission | 2.21–2.23 |
| DP-03 ordered before its dependencies (DP-36, DP-37) | High — table implies wrong apply order | 3.12 vs 3.44–3.48 |
| DP-24 docs change placed in Pass 3 instead of Pass 1 | Low — both touch OPERATIONS.md | 3.21 vs 1.5 |
| DP-29 may miss `actor=` kwarg after DP-27 rewrites `_audit_v3` | Medium — incomplete fix unless both applied together | 3.25–3.30 |
