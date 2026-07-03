# FINAL PLAN — Phases 1 & 2, Audited & Ticketed (v2 Hardening Engagement)

**Date:** 2026-07-03 · **Status:** FINAL — supersedes the per-item text of `PLAN_P1_SECURITY_SECRETS.md` (PR #110) and `PLAN_P2_DB_INTEGRITY.md` (PR #111) wherever a ticket amendment below conflicts; those documents remain the detailed specs, this document is the authoritative execution list.
**Audit provenance:** four adversarial Opus 4.8 audits (P1 all items; P2-01..06; P2-07..09; P2-10..12 + alembic mechanics verification), every finding source-verified, plus orchestrator re-verification of live-DB claims. Raw audit reports: `docs/sys_docs/_audit/2026-07-03_p1p2_plan_audits/`.
**Live-state note:** the migration ledger drifted a THIRD time during auditing — now **49 rows**; `44_funding_adjustments_unique` and `50_nui_commands_command_lowercase_check` are **already applied live** by concurrent sessions (`uniq_funding_adj_position_ts_type` index + `chk_nui_commands_command_lowercase` confirmed live by orchestrator re-query). Every remaining live figure must be re-queried immediately before acting.

## Verdict summary

| Ticket | Item | Audit verdict | Post-audit status |
|---|---|---|---|
| T-P1-01 | Binance key-scope gate + rotation | **REWORK** | Reworked below |
| T-P1-02 | Threat model + compose invariants | APPROVE-WITH-CHANGES | Amended |
| T-P1-03 | JTI revocation fail-open fix | APPROVE-WITH-CHANGES | Amended |
| T-P1-04 | Phantom NS dsn mirror | **APPROVE** | As planned |
| T-P1-05 | Least-privilege audit | APPROVE-WITH-CHANGES | Amended + elevated |
| T-P1-06 | Safety-event reject | **APPROVE** | Minor amendments |
| T-P1-07 | Phase-2 stub | APPROVE (reframed) | Satisfied by PR #111 — CLOSED |
| T-P2-01 | Schema-version gate | **REWORK** | Reworked below |
| T-P2-02 | Ledger reconcile | **REWORK** (premise stale) | Re-scoped below — contains one URGENT item |
| T-P2-03 | live_trades float→NUMERIC | APPROVE-WITH-CHANGES | Amended |
| T-P2-04 | Operational float sweep | **REWORK** (risk_state limb) | Reworked below |
| T-P2-05 | Timestamp integrity | APPROVE-WITH-CHANGES | Amended |
| T-P2-06 | Crash-recon acceptance | APPROVE-WITH-CHANGES | Amended |
| T-P2-07 | Drop dead 01/11 cluster | **REWORK** | Reworked below — new operator Q |
| T-P2-08 | Legacy commands repoint+drop | APPROVE-WITH-CHANGES | Amended (risk downgraded) |
| T-P2-09 | Drop command_log | APPROVE-WITH-CHANGES | Amended |
| T-P2-10 | Drop order_book_snapshots | APPROVE (simplified) | on_order_book_deltas is DEAD CODE |
| T-P2-11 | queue_fill_alerts → events | APPROVE-WITH-CHANGES | Amended |
| T-P2-12 | Data-domain register | APPROVE-WITH-CHANGES | U-P2d closed |
| **T-P2-13** | **NEW: CI runs alembic after initdb** | new finding | Added below |

**NT-core compatibility, engagement-wide:** every ticket was checked against `nautilus_core/`. Confirmed-native alignments: T-P2-03/04 target NT's Decimal-backed `Price/Quantity/Money` (`model/objects.pyx`) — with the correction that the cast must move **upstream** to the fill-handler boundary; T-P2-07/10 removals align with NT-native ownership (`cache/cache.pyx:140,2343-2357` position snapshots; `Cache.order_book`) — **the plan's `Cache.update_strategy` citation was false (method does not exist)** and is corrected here; T-P1-01's `BinanceHttpClient`-reuse claim was **false** (async + Rust `HttpClient` + pyo3 signatures, unusable from the stdlib-only SDK — `adapters/binance/http/client.py:67-106,169-173,194`) and is replaced by the SDK's own `_signed_get`/`_make_signer`. Everything else is correctly custom-justified (NT core has no PG schema, session, command-bus, or relay concepts).

---

## EXECUTION ORDER (dependency-sequenced)

**Wave 0 — URGENT, no operator gate needed:**
1. **T-P2-02a** funding-writer `ON CONFLICT DO NOTHING` — the unique index is NOW LIVE while the writer is a plain INSERT; only F9 dormancy prevents `unique_violation` today.

**Wave 1 — low-risk CODE (parallel):** T-P1-04 · T-P1-02 · T-P2-02b/c (seal 51, normalize ledger anomalies) · T-P2-13 · T-P2-06.
**Wave 2 — gated CODE:** T-P2-01 (after T-P2-02, per-strategy flag rollout) · T-P1-03 (D1) · T-P1-06 (D2) · T-P1-05 evidence capture (Q3).
**Wave 3 — LIVE window(s) (Q-P2a):** T-P2-05 (D-P2c) → T-P2-03 → T-P2-04.
**Wave 4 — removals (Q24 + new Q-P2i):** T-P2-08 (after T-P2-05) · T-P2-09 · T-P2-10 · T-P2-11 · T-P2-07 last (largest surface), all under the **trim-before-drop rule** below.
**Wave 5 — LIVE-gated:** T-P1-01 (Q1) · T-P1-05 remediation (role separation, own window).

**Trim-before-drop rule (fleet-down guard, from audit):** the boot gate lives in bind-mounted `run.py` — a strategy restarting between a live table DROP and the gate-trim deploy hits the OLD gate → `SystemExit(2)`. Every removal ticket MUST deploy the trimmed `run.py` fleet-wide (or hold a no-restart window) BEFORE `alembic upgrade`, or run drop+trim as one atomic fleet-restart maintenance op. Additionally: the manager asserts the alembic head at boot (`nui/manager/db.py:240-260`) — the manager image must know revision 003 before the DB is upgraded past 002 (upgrade via one-off container per `scripts/rearm-infra.sh:294-301` pattern, then restart manager).

---

## Phase 1 tickets

### T-P1-01 — Key-scope gate + zero-downtime rotation — REWORKED — M/L — LIVE — gate: Q1
Original intent stands; four audit-mandated changes:
1. **Signing:** reuse the SDK's own stdlib signer — `_make_signer` (`nui/sdk/venue_binance.py:201-222`) + `_signed_get` (`:224-242`). The `BinanceHttpClient` claim is deleted (unusable standalone; async/Rust/pyo3).
2. **Split failure modes:** scope-violation (`enableWithdrawals=true`, `ipRestrict=false`) = fail-closed `SystemExit(2)`; endpoint 404 / `-2015`/`-1022` permission / unreachable / missing live secret files = **loud log + operator-gated bypass flag**, never a silent boot block. (A venue-provisioning dependency must not be able to lock the fleet out.)
3. **Re-pinpoint config wiring:** `run.py:185-202` is `_ALLOWED_EXEC_ENGINE_KEYS` (wrong structure). Wire `require_key_scope_check` through the strategy-YAML config path used by the other boot gates (locate the gate-config reads in `run_dbv3_startup_gates`, `run.py:2088+`, at implementation).
4. **Honesty clause:** fleet is 100% `--demo` (verified via docker inspect) — this gate protects **zero currently-deployed containers**; it arms on the first `--live` flip. Add a one-container live smoke test to the acceptance. UNKNOWN (highest value, Q1): whether a *futures-scoped* key can authenticate to spot `sapi/v1/account/apiRestrictions` at all — if not, the gate design changes (fapi alternative or operator attestation).
Rotation runbook unchanged. Evidence artifact unchanged.

### T-P1-02 — Threat model + compose-invariant tests — AMENDED — M — CODE
- **Drop the instrument-provider restart fix — already present** (`docker-compose.yml:595`, inside block :589). Phase 0 headline #9 is stale; convert to verify-and-freeze. Lesson recorded: re-verify any Phase-0 headline at source before building a fix on it.
- Invariant tests must fail-first against a **mutated fixture copy**, never trivially pass against the live file. Confirmed-real invariants to freeze: `EXEC=0` (`:340`), `backup-net internal:true` (`:46`), backup-net membership (`:373,442`), no `binance_*` secret on manager/relay/health-monitor (relay secrets `:663-666` verified clean — closes U3).
- Re-verify `factories.py:130-146` quota lines at implementation (inherited citation).

### T-P1-03 — JTI revocation fail-open — AMENDED — S/M — CODE — gate: D1
Fix as planned (fail-closed with grace at `manager.py:184-197` + the `_redis_revoke is None` permanent bypass at `:181,290-295`), plus:
- **Pin the grace window in wall-clock seconds** (not "N poll cycles" — cadence unpinned).
- **Add a `workers==1` guard**: the streak is process-local and correct only because `manager.py:764` runs `workers=1`; assert it so a future workers bump fails loudly.
- Corrected threat framing: revoke *writes* also fail silently during an outage (`auth.py:232-237`), so the real exploit window is revoked-while-up → Redis-down → accepted. Tests reflect this.
- Verified safe: SSE authenticates independently (`sse.py:52-58`) — a 503 does not break the stream; Telegram lane is PG-based, unaffected.

### T-P1-04 — Phantom NS dsn mirror — APPROVED AS-IS — S — CODE
Audit verified end-to-end (no `dsn.py` anywhere in NS; imports via bind-mounted `sdk.dsn` — `universe_discovery.py:42`, `_binance_error_classifier.py:189`). One addition: run the one-line runtime confirmation (`docker exec <strategy> python -c "import sdk.dsn, inspect; …"`) before the comment rewrite to close U1 with a live artifact.

### T-P1-05 — Least-privilege — AMENDED + ELEVATED — M (audit) + separate LIVE remediation — gates: Q3 (capture), new window (remediation)
- **Headline finding (from audit, was missing):** live `\du` shows **7 roles**, and **`nt_trading_ops` — the role every platform service connects as — is a SUPERUSER** (Superuser, Create role, Create DB, Replication, Bypass RLS). Grant tweaks are meaningless against a superuser; the remediation is **role separation** (grant LOGIN to the existing `marketdata_reader/writer`, `trading_ops_writer` no-login roles or create scoped roles, repoint service DSNs).
- `expected_grants.yaml` must enumerate all 7 roles.
- Remediation is a **separate, drain-checked, coordinated-restart live item** (DSN secrets change per service) — sequenced to avoid colliding with the G0-canary session's DB activity.

### T-P1-06 — Safety-event reject — APPROVED — S/M — CODE — gate: D2 (scope: in P1 or Phase 9)
Call site now pinned: `relay.py:189-191` inside `on_event` (`:178`). Two mandatory amendments: the operator-alert-on-quarantine is **non-optional** and must render from `event_type` + missing-keys alone (never depend on the absent fields — otherwise a genuine kill/halt alert is silently swallowed); before enabling reject-mode, sample real kill/halt/force_exit payloads for false-positive quarantine risk.

### T-P1-07 — CLOSED
PLAN_P2 exists (PR #111); reframed to "adopt", which this document completes.

---

## Phase 2 tickets

### T-P2-02 — Ledger reconcile — REWORKED (premise stale; one URGENT sub-item) — S/M
Live truth (orchestrator re-verified): ledger **49 rows**; 44 + 50-lowercase **already applied** (index + CHECK live). Re-scoped:
- **T-P2-02a (URGENT, Wave 0):** `_insert_funding_adjustment` → `INSERT ... ON CONFLICT (position_id, ts_event, adjustment_type) DO NOTHING`. Corrected pinpoint: **def `nui_bridge_actor.py:5802`, INSERT `:5827`, call site `:1456`** (plan's `:5810` was off). The unique index `uniq_funding_adj_position_ts_type` is LIVE; the writer is a plain INSERT; only F9 dormancy (adapter never emits `PositionAdjusted`) prevents `unique_violation` today. Land before anything reactivates the path.
- **T-P2-02b:** seal `postgres/init/51_order_events_tags.sql` reproducing live DDL (`tags text[]`) with recorded checksum `c3d8a64ff2a8b4501ab45de078de6a01`.
- **T-P2-02c:** normalize the `50_strategy_instrument_claims.sql` ledger anomaly — live checksum is the sentinel **`manual-2026-06-20`** (not md5) and the file's tail INSERT is split across lines (breaks `test_schema_migrations_drift.py`'s `_TAIL_RE` — a latent red test). Either re-stamp the live row with the true md5 (`4a753d59…`, small live UPDATE) + fix the file tail, or define an explicit `manual-*` sentinel policy that T-P2-01's gate honors.
- **T-P2-02d:** update the stale `CLAUDE.md §6` note (constraints now applied; only the writer edit remained) — and record U-P2f (confirm the concurrent session's applies followed the NOT VALID/VALIDATE runbook).
- Dropped from scope: the 44/45/46/50 apply steps (done), `CREATE INDEX CONCURRENTLY` mechanics (moot). Q-P2a shrinks accordingly.

### T-P2-01 — Schema-version-on-restart gate — REWORKED — M — after T-P2-02
Design corrections (all from audit):
1. **Derive `EXPECTED_LEDGER.txt` from the EXISTING checksum implementation** — `scripts/sync_schema_migrations_checksums.sh` + `00a_schema_migrations.sql:38` (md5 of body *excluding* the trailing ledger-INSERT line, newline-normalized). Do not reimplement (`gen_expected_ledger.sh` renamed to a thin wrapper around the existing body-extraction).
2. **Sentinel policy:** explicit handling for non-md5 checksums (`manual-*`) — presence-check instead of checksum-match for whitelisted rows (or eliminate via T-P2-02c first, preferred).
3. Handle the **duplicate `50_` prefix** (two files) and split-line tails in manifest generation and count assertions.
4. **Fresh-cluster ordering:** `rearm-infra.sh:294-301` runs `alembic upgrade head` in a one-off container after initdb; the strategy-side alembic-head assert must tolerate the window (or verify strategy boots always follow the rearm one-off). The manager-side head-assert already exists at `nui/manager/db.py:240-260` (three operator-actionable states) — T-P2-01's manager mirror is therefore only the readiness-probe surfacing, not a new check.
5. **Rollout:** enable the gate per-strategy behind a config flag (one canary strategy first) — with today's ledger anomalies, a fleet-wide enable would `SystemExit(2)` every container.

### T-P2-03 — live_trades float→NUMERIC — AMENDED — L — LIVE (Q-P2a, Q-P2b)
As planned, plus four audit changes:
1. **Move the Decimal boundary upstream.** `log_trade_open` takes `float` params by signature (`pg_trade_writer.py:164-176`) and upstream computes `qty = float(size_usdt)/float(entry_price)` (`trade_logging.py:90`) — `Decimal(str(x))` inside the writer launders error. Carry NT `Price/Quantity/Money` (`.as_decimal()`) from the fill-handler/`record_open` call sites to the writer.
2. **The bridge is a SECOND live_trades writer** — `nui_bridge_actor.py` INSERTs at **:3146 and :3480** (+ UPDATEs :2357,:2389,:3062,:3099,:3539,:3757,:3771). Convert in lockstep or document COALESCE-fallback as permanent for bridge-origin rows.
3. **Read-switch gate:** `SELECT count(*) WHERE <num> IS NULL AND <float> IS NOT NULL` must be 0 before switching any aggregation to NUMERIC-primary (kill-switch consistency during the backfill window).
4. Verified safe: FastAPI's default encoder handles Decimal — no JSON crash on the standard response path (audit manual `json.dumps` in SSE/relay paths during implementation).

### T-P2-04 — Operational float sweep — REWORKED (risk_state limb) — M/L — LIVE (Q-P2a)
- **`risk_state.py:32` is a DOCSTRING, not DDL** — the real owner is frozen `postgres/init/14_event_system.sql:23-25`. The fix is an **alembic migration** (`ALTER TABLE risk_state ALTER COLUMN peak_equity TYPE NUMERIC(20,8)`), NOT an init edit or docstring edit; and fix the actual float bind at **`risk_state.py:230`** (`float(peak)` → `Decimal(str(peak))`, upstream-cast where possible). The planned `test_risk_state_ddl_is_numeric` (source-parse) is replaced by a **live-column-type** assertion.
- Universal rule made explicit: **every type change on an existing table goes through alembic; frozen init files are never edited** (sole exception: sealing 51, which reproduces already-live DDL).
- `strategies.equity_peak` note: `client.py:1160`'s comment claims NUMERIC but the live column is double precision — the ALTER fixes the type-confusion; same alembic route.
- Carry-forward verification: `nui_bridge_actor.py:6012/6091/6120` writer lines re-verify before ALTER (not line-fresh in audit).

### T-P2-05 — Timestamp integrity — AMENDED — M/L — LIVE (Q-P2a, D-P2c) — must precede T-P2-08
Add the audit's missed **reader** sites to the change set (writers alone are insufficient):
- **`nui/manager/static/v3/data/nt_data.js:684`** — `s.last_heartbeat * 1000` → `NaN` on ISO string → "last signal" silently shows *now*. Sweep all of `static/` for `* 1000` / epoch-arithmetic patterns before any ALTER.
- **`nui/manager/commands.py:66/80/92`** — stuck-command detection binds float `time.time()` against `lease_expires_ts`/`issued_at` (`timestamptz < double precision` → PG error, silently swallowed by the broad except at :88). Convert predicates to `NOW()`/intervals atomically with the ALTER.
- **`nui_audit_log.ts` hash-preimage question (blocking for that one column):** verify whether `ts` participates in the `47_audit_hash_includes_id.sql` trigger preimage before converting — if yes, converting may invalidate existing-row hash verification; resolve (exclude ts from preimage / canonical form) first.
- Retention SQL updates (`42_*`, and sweep `32_*`) land in the same transaction as each ALTER, as planned.

### T-P2-06 — Crash-recon acceptance — AMENDED — M — CODE
Entry points verified real (`:868-901`, `:3558-3620`). Two changes: the convergence test must satisfy the **WS-2.1 admitted-cache cold-start guard** (`:3564-3620`) — seed an admitted cache state, don't bypass the guard, or it will (correctly) refuse to close and the test asserts the wrong thing; and `xfail(strict=True)` has **no precedent in the NS suite** — confirm pytest config honors strict-xfail as this establishes the convention.

### T-P2-07 — Drop dead 01/11 cluster — REWORKED — L — LIVE — gates: Q24 + **NEW Q-P2i** + Q-P2d
Blocking audit finding: **`DROP TABLE order_attempts CASCADE` silently drops the `execution_quality` VIEW** (`01_schema.sql:100` — reads `order_attempts`, pg_depend confirmed), which 500s the live `GET /strategies/{sid}/execution_quality` endpoint (`routers/strategies.py:766-802`, query :792) and breaks the slippage/latency KPI panel (`v3_ext.jsx:249,252,256-262`). **NEW operator decision Q-P2i:** (a) redefine the view over `order_events` (carries `last_px/last_qty/commission/avg_px/cum_qty` NUMERIC — viable), or (b) drop view + endpoint + UI panel together. Plus:
- **audit_log repoint spec corrected:** inline psycopg2 `%s` INSERT into `nui_audit_log` within the existing atomic transaction (`trades.py:443-457`) — do NOT call `_write_audit_log` (manager-db `?` placeholders, different connection). Column remap: `action←action, strategy_id←sid, payload←json.dumps(evidence), detail←f"live_trades:{trade_id}" (old resource), source='web_ui', result='success'`; `ts` is epoch-float — use the column default, not `NOW()`. Hash chain is a **DB trigger** (`aaa_compute_audit_hash`, migrations 35/47) → repoint is chain-safe.
- Mitigating fact: `/dashboard/overview` already falls back to live_trades when fills is empty (`pg_endpoints.py:445` region) — neutralization is low-risk.
- Boot-gate cite corrected: tuple spans `run.py:2223-2234`; the 6 dead names at `:2224-2229`.
- NT citation corrected: `cache.pyx:140,2343-2357` (position snapshots); **`Cache.update_strategy` does not exist** — strategy-state NT-ownership argument stands on the cache actor/strategy state APIs, restate at implementation.
- Sequencing: **trim-before-drop rule** (top of doc) + alembic-003/manager-image order.

### T-P2-08 — Legacy commands repoint + drop — AMENDED — M — LIVE — gate: Q24 — after T-P2-05
Risk **downgraded**: the endpoint has **no live UI consumer** (frontend only reads `/commands/stuck`; `CommandsTab` renders buttons — grep-verified). Changes: delete the **entire** `_reap_stale_pg_commands` function (`background.py:132-157`) **and its thread registration** in `_start_background_threads` (not just the UPDATE at :144-150); field map uses `lifecycle_state` for `state`, `issued_at→created_ts`, `completed_at→processed_ts`, `error_detail→result_msg`, `command→action`; make ts-serialization type-agnostic or land after T-P2-05 (chosen: after).

### T-P2-09 — Drop command_log — AMENDED — S/M — LIVE — gate: Q24
Remove the **two call sites `commands_writer.py:172` (sent) and `:193` (failed)** in addition to the def (`:301-327`) — the plan's range missed them (NameError otherwise). Verify-before-destroy upgraded: confirm the 36 rows' lifecycle facts have corresponding `nui_audit_log` (`_write_audit` runs alongside at `:165-171`) / `nui_commands` coverage — the markdown capture is belt-and-suspenders, not the archive of record.

### T-P2-10 — Drop order_book_snapshots — APPROVED, SIMPLIFIED — S — LIVE — gate: Q24
U-P2c **closed**: `on_order_book_deltas` (`nui_bridge_actor.py:2148-2209`) is **dead code — the handler is never subscribed to any topic** (no `subscribe_order_book*` anywhere; would-be NOTIFY emitter included). Delete the whole method + `_upsert_order_book_snapshot` (`:6356-6386`) + `_book_last_push_ns` state + the table (alembic). One check at implementation: confirm `ORDER_BOOK_SNAPSHOT` is absent from the manager's NOTIFY→SSE map (`upnl_stream.py:45-77`) or remove the mapping with it.

### T-P2-11 — queue_fill_alerts → events — AMENDED — S — LIVE — gate: Q24
No generic events helper exists — follow the established per-category INSERT pattern (`INSERT INTO events (category, type, strategy_id, payload) VALUES ('queue_fill_alert', …)`, cf. `:6340-6343`/`:6441-6443`). Note: `events.category` has **no CHECK constraint** (vocabulary is convention-only) — adding the new category is DDL-free; optionally add the missing CHECK as a follow-up hardening item.

### T-P2-12 — Data-domain register — AMENDED — S — CODE
U-P2d **closed**: retention is **split by design** — market-data tables are archive-then-trim behind the `cold_archive_log` verify-before-destroy gate (`32_retention_policy.sql:22-31`, `31_cold_archive_log.sql:3-10`); operational logs are **hard-DELETE with no archive, by documented design** (`42_operational_log_retention.sql:1-46,64-100`). Q-P2g becomes a confirm-the-design question, not an open investigation. Rest as planned (funding = Phase 5; manual-PnL table = Q-P2h).

### T-P2-13 — NEW: CI must run alembic after initdb — S — CODE
Audit finding: `tests/test_initdb_replay.py:74-156` never runs alembic — CI's fresh-build state (all init tables, implicit 001) diverges from live (002 applied, 8 tables dropped). A defective migration 003 would pass CI. Extend the test (or add a sibling) to run `alembic -c alembic.ini upgrade head` against the throwaway initdb and assert the post-migration schema (mirrors `rearm-infra.sh:294-301`). Must land **before** any 003 ships (Wave 1).

---

## Consolidated operator-decision register (all gates, post-audit)

| Gate | Decision | Tickets |
|---|---|---|
| Q1 | Authorize live `apiRestrictions` calls; NEW sub-question: can a futures-scoped key read spot sapi at all? | T-P1-01 |
| D1 | JTI: fail-closed-with-grace (rec.) vs alerting-fail-open | T-P1-03 |
| D2 | T-P1-06 in Phase 1 vs Phase 9 | T-P1-06 |
| Q3 | Read-only grants capture (access already proven) | T-P1-05 |
| **NEW** | Approve role-separation remediation for superuser `nt_trading_ops` (separate live window) | T-P1-05 |
| Q24 | Approve removal list | T-P2-07..11 |
| **Q-P2i (NEW)** | `execution_quality` disposition: redefine over order_events vs drop view+endpoint+panel | T-P2-07 |
| Q-P2a | Maintenance window(s) — scope SHRUNK (44/50 applies done); now: T-P2-03/04/05 ALTERs+backfills, removals fleet-restart window | T-P2-03/04/05/07-11 |
| Q-P2b | NUMERIC scope: money-only vs derived ratios | T-P2-03 |
| D-P2c | timestamptz (rec.) vs ns-epoch for float-epoch cols | T-P2-05 |
| Q-P2d | Keep vs delete `/pnl_decomposition` | T-P2-07 |
| Q-P2e/f/h | Data-domain scope calls (subscription table; OHLCV floats; manual-PnL shape) | T-P2-12 |
| Q-P2g | CONFIRM the by-design split retention (was: investigate) | T-P2-12 |
| U-P2f | Confirm concurrent session's 44/45/46/50 live applies followed the runbook | T-P2-02d |

## Standing cross-cutting rules (from the audits)

1. **Re-query live state immediately before any live action** — the ledger drifted 3× during planning/audit alone.
2. **Trim-before-drop** (bind-mounted `run.py` gate vs live DDL) — fleet-down guard.
3. **Alembic for all existing-table changes; frozen init files never edited** (except sealing 51).
4. **Decimal at the NT boundary, not in the writer** — `Decimal(str(float))` is laundering.
5. **Fail-closed for violated invariants; loud-log + operator bypass for unreachable dependencies** — never let an availability dependency convert into a self-inflicted fleet lockout (T-P1-01, T-P2-01 rollout).
6. **Phase-0/plan citations are snapshots** — one headline (#9) was already fixed, one method citation (`Cache.update_strategy`) never existed; re-verify at source before coding.
