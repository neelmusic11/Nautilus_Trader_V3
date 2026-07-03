# ADVERSARIAL PLAN AUDIT — PLAN_P2_DB_INTEGRITY, items P2-01 … P2-06

**Auditor stance:** read-only, source-verified against `/home/neelesh/NT-V3`, `/home/neelesh/Nautilus_Strategies`, and the LIVE `nt_trading` DB (2026-07-03). **The ledger drifted a THIRD time since planning** — this alone rewrites P2-01/P2-02.

## Summary table

| Item | Verdict | Top risk |
|---|---|---|
| P2-01 | **REWORK** | `EXPECTED_LEDGER.txt` checksum-match design breaks on 3 live anomalies (`51` orphan, `50_strategy_instrument_claims`=`manual-2026-06-20`, split-line tail) → gate blocks every boot fleet-wide. Wrong script name (`gen_expected_ledger.sh` vs existing `sync_schema_migrations_checksums.sh`). |
| P2-02 | **REWORK** | Premise stale: 44 + 50-lowercase are **ALREADY APPLIED LIVE** (ledger now 49 rows, both constraints/index present). Only real remaining work = seal 51 + reconcile the two ledger anomalies. |
| P2-03 | **APPROVE-WITH-CHANGES** | Floats arrive AT the writer boundary (`log_trade_open(entry_price: float, qty: float)`; `qty=float(size_usdt)/float(entry_price)` upstream). `Decimal(str(x))` launders float error — must move cast upstream. Bridge is a SECOND live_trades writer (ins at 3146/3480). |
| P2-04 | **REWORK** | `risk_state.py:32` is a **docstring, not executable DDL** — real owner is FROZEN `14_event_system.sql:23-25`; "change atomically with ALTER" is a no-op and `test_risk_state_ddl_is_numeric` would parse a docstring. Fix must be alembic. |
| P2-05 | **APPROVE-WITH-CHANGES** | Missed reader breaks: `nt_data.js:684` `s.last_heartbeat*1000`→NaN; `commands.py:80` `lease_expires_ts < ?`(float bind); retention `extract(epoch…)` compares. Plan covers retention but not the JS/lease readers. |
| P2-06 | **APPROVE-WITH-CHANGES** | Recon line refs correct; no existing `xfail(strict=True)` convention in NS suite — establish it. Test seam must not weaken the WS-2.1 cold-start guard (3564-3620). |

---

## P2-01 — Schema-version-on-restart gate

**1. CORRECTNESS — attack angles (BROKEN):**
- **Checksum algorithm is documented and already implemented — plan names the wrong script.** `00a_schema_migrations.sql:38` + `scripts/sync_schema_migrations_checksums.sh` define the algorithm: `md5` of file body **excluding the trailing `INSERT INTO schema_migrations(...) ON CONFLICT DO NOTHING;` line and trailing blanks**, `printf '%s\n'`-normalized. The plan invents a new `scripts/gen_expected_ledger.sh` "using the same checksum algorithm." There is no such file; it must be derived from the existing script or it will diverge. **Required change:** generate `EXPECTED_LEDGER.txt` from `sync_schema_migrations_checksums.sh`'s exact body-extraction (reuse, don't reimplement).
- **Three live ledger rows will NOT match `md5(body)` → gate blocks boot fleet-wide:**
  1. **`51_order_events_tags.sql`** — in ledger (`c3d8a64ff2a8b4501ab45de078de6a01`), **no file on disk**. Check (b) "every ledger row maps to a disk file" fires until P2-02 seals it. Sequencing hard-dependency (see Ordering).
  2. **`50_strategy_instrument_claims.sql`** — live checksum is **`manual-2026-06-20`, NOT an md5** (verified live). The tail INSERT in the file is **split across 3 lines** (`51_...` region shows single-line; this one is `INSERT…\nVALUES(…'manual-2026-06-20')\nON CONFLICT…`). `md5(body)` = `4a753d593059de12490bbe930e166d60` ≠ `manual-2026-06-20`. Check (a) checksum-match **fails permanently**. The plan's EXPECTED_LEDGER "one filename<TAB>checksum per file" has no way to represent this.
  3. **Duplicate `50_` prefix:** `50_nui_commands_command_lowercase_check.sql` AND `50_strategy_instrument_claims.sql` both exist. On the alpine/musl entrypoint the glob is byte-ordered; `test_expected_ledger_matches_init_dir` (P2-02) and any "N init files == N ledger rows" assertion must handle two `50`s.
- **Pre-existing latent failure the plan didn't surface:** the *current* `tests/test_schema_migrations_drift.py` (`_TAIL_RE` requires single-line `[a-f0-9]{32}`) will **not match** `50_strategy_instrument_claims.sql`'s split-line, non-md5 tail → `assert tail is not None` fails. Either this test is already red/xfailed or the file is a known CI exception. **P2-01/P2-02 must resolve this exception explicitly**, not inherit it.
- **Fresh-initdb ordering:** on a fresh build, init files run first and stamp the ledger; `alembic_version` is stamped by `02c_alembic_baseline_stamp.sql` to `002_drop_dead_tables` — but `rearm-infra.sh` runs `alembic upgrade head` in a one-off container AFTER initdb. If the strategy-side gate asserts `alembic_version == repo-head` and boots before the manager's one-off alembic runs, it self-blocks. **Confirm the boot ordering** (rearm-infra alembic one-off completes before any strategy container starts) or the alembic-head assert must tolerate `baseline == head` on a fresh cluster where 003+ haven't been authored yet.

**2. BLAST RADIUS:** gate mis-tune = `SystemExit(2)` on every strategy boot (fail-closed path confirmed at `run.py:2246`, `2389` invocation). With 3 guaranteed-mismatching ledger rows TODAY, shipping this gate as specified **halts the entire 6-strategy fleet on next restart.** The manager mirror (`manager.py` `lifespan` ~265) is the correct softer failure (readiness probe, not crash) — good.

**3. NT-CORE:** correctly custom-justified (engine never writes PG).

**4. ORDERING:** plan says "P2-02 must land first." **Insufficient** — P2-02 as written only seals 51 and applies 44/50 (already applied). It does NOT resolve the `50_strategy_instrument_claims` `manual-*` checksum or the split-line tail. **P2-01 is blocked on a NEW P2-02 sub-item: normalize `50_strategy_instrument_claims.sql`'s tail to a real md5 and re-stamp the live row** (a live UPDATE of `schema_migrations`), or explicitly whitelist `manual-*` sentinels in the gate.

**Line-number check:** `run.py:2088` (gate def), `2223-2237` (ops-table list), `2389` (invocation) — **all correct**. `manager.py:265-295` lifespan — correct region, no alembic check exists there today.

**VERDICT: REWORK.** Correct sketch: (a) derive EXPECTED_LEDGER from the existing sync script's body algorithm; (b) define an explicit sentinel policy for non-md5 checksums (`manual-*`) — either normalize them first or the gate treats "presence" not "checksum" for whitelisted rows; (c) tolerate `51` only after P2-02 seals it (hard gate); (d) handle duplicate `50_` prefix and split-line tails; (e) confirm rearm alembic one-off precedes strategy boots before asserting alembic-head.

---

## P2-02 — Reconcile ledger drift

**1. CORRECTNESS — premise is STALE (drifted a third time):**
- LIVE now: **`schema_migrations` = 49 rows** (plan says 47). `44_funding_adjustments_unique.sql` checksum `8e9c5a1c…` **present live**; `uniq_funding_adj_position_ts_type` index **exists** (verified `pg_indexes`). `50_nui_commands_command_lowercase_check.sql` **present live**; `chk_nui_commands_command_lowercase` constraint **exists** (verified `pg_constraint`). So P2-02's core action ("apply 44 + 50-lowercase at a maintenance window") is **already done by another concurrent session.** This is Exhibit B for P2-01's necessity and a live demonstration that the plan's "post-correction live truth" was itself out of date within hours.
- **Still valid work:** (1) **seal 51** — `order_events.tags` is `text[]` live (confirmed `data_type=ARRAY`), init file absent, ledger row present → author `51_order_events_tags.sql` with the already-recorded checksum `c3d8a64f…`. This remains correct and necessary. (2) The **44 coupled writer edit** (`nui_bridge_actor.py` `_insert_funding_adjustment` at **5802/5827**, not 5810 — see below) to `ON CONFLICT DO NOTHING` is **now URGENT, not deferred**: the unique index is LIVE, so the current plain `INSERT INTO funding_adjustments` (5827) will `raise unique_violation` on any replay TODAY. The plan treats this as "low risk today — writer dormant (F9)"; that dormancy is the only thing preventing a live error. **Elevate: the writer edit is overdue relative to the now-live constraint.**

**Line-number check:** plan cites `_insert_funding_adjustment` at `nui_bridge_actor.py:5810`. **Actual: def at 5802, `INSERT INTO funding_adjustments` at 5827** (call site `1456`). Flag as off-by-~8/17.

**2. BLAST RADIUS:** `CREATE UNIQUE INDEX CONCURRENTLY` (plan step 2) is moot — index already built (non-concurrently, live). Remaining risk is only the writer-vs-live-constraint mismatch above.

**3. NT-CORE:** funding rides NT `PositionAdjusted` (`nui_bridge_actor.py:1456`) — verified. But note P2-12's own finding: the Binance adapter **never emits `PositionAdjusted`**, so the writer is dormant at root — which is *why* the constraint hasn't fired yet. Consistent.

**4. ORDERING:** P2-02 must ALSO fix the `50_strategy_instrument_claims` `manual-2026-06-20` anomaly (see P2-01) — currently unscoped here.

**VERDICT: REWORK** (scope, not soundness). Re-scope to: seal 51; normalize the `50_strategy_instrument_claims` ledger row + split-line tail; land the 44 `ON CONFLICT DO NOTHING` writer edit **now** (constraint is live); update `CLAUDE.md §6` (only 44's *writer* remains, not the constraint). Drop the "apply 44/50 at a window" steps — already applied. Re-verify Q-P2a scope (much smaller than planned).

---

## P2-03 — Finish live_trades float→NUMERIC

**1. CORRECTNESS:** column state verified live — primaries `entry_price/exit_price/qty/pnl_usdt/fee_usdt` = `double precision`; companions `*_num` = `numeric`; `realized_return` already numeric; `pnl_usdt_num/fee_usdt_num` written by nothing. 133-row backfill plan sound. `COALESCE(<num>, <float>::numeric)` reader-switch correct and mixed-row-safe during backfill window.

**3. NT-CORE (the decisive lens):** **floats arrive AT the writer boundary — `Decimal(str(x))` launders, not fixes.** `pg_trade_writer.log_trade_open` signature (`nui/sdk/pg_trade_writer.py:164-176`) is `entry_price: float, qty: float, …, stake_amount: Optional[float], fee_pct: Optional[float]`. Docstring: "Live callers should pass `float(event.last_qty)`." Upstream wrapper `trade_logging.py:90` computes `qty = float(size_usdt) / float(entry_price)` — a **float divide before the writer sees it.** `Decimal(str(qty))` then serializes an already-lossy float. **Required change (plan understates this):** for the values NT owns natively as `Price/Quantity/Money` (Decimal-backed, `nautilus_trader/model/objects.pyx`), the boundary must accept the NT object or its `.as_decimal()` / str form — cast to `Decimal` **at the fill handler / `record_open` call site**, not inside the writer. Where the value is genuinely derived by float math (dry-run `size_usdt/entry_price`), `Decimal(str())` is acceptable *only* because it's non-live sizing. Plan's fix #4 (readers surface Decimal) is right but incomplete without moving the write-side cast upstream.

- **U-P2b is real and larger than noted: the bridge is a SECOND live_trades writer.** `nui_bridge_actor.py` has `INSERT INTO live_trades` at **3146 and 3480** plus UPDATEs (2357, 2389, 3062, 3099, 3539, 3757, 3771). P2-03's dual-write completion and `_CLOSE_SET` edits (`pg_trade_writer.py:92-97,280-295`) cover ONLY the SDK path. Bridge-inserted rows will have NULL `_num` → the COALESCE reader is load-bearing and must never be dropped before ALL writers populate `_num`. **Required:** enumerate & convert bridge inserts 3146/3480 (and relevant UPDATEs) in lockstep, or explicitly document that COALESCE-fallback is permanent for bridge-origin rows.

**2. BLAST RADIUS:** kill-switch aggregates realized PnL via `q.get_realized_pnl_today_usdt()` (`kill_switch_daemon.py:321`), NULL-`pnl_usdt`-aware (319, 346). During backfill, mixed float/NUMERIC `pnl_usdt_num` rows: since the daemon reads `pnl_usdt` (float primary) until the read-switch, the SUM stays consistent *within* the float column — the inconsistency window the prompt warns about only opens if the read-switch lands before the backfill completes. **Required ordering:** backfill (step 2) MUST fully complete before the read-switch (step 3) in the same maintenance window; assert `count(*) WHERE _num IS NULL AND <float> IS NOT NULL = 0` as a gate between them.

**FastAPI/Decimal (prompt concern — verified LOW):** no custom `ORJSONResponse`/`orjson`/`json_encoders` in `manager.py` or routers. FastAPI's default `jsonable_encoder` handles `Decimal` (→ number) and `datetime` (→ isoformat) natively, so the "JSONResponse crashes on Decimal" risk does **not** apply to the standard response path. Still audit any manual `json.dumps(...)` in SSE/relay paths (not checked exhaustively).

**Line-number check:** `pg_trade_writer.py:92-97` (`_CLOSE_SET`), `280-295` (open INSERT), `164` (signature) — correct. `pg_trades.py:227-232` reader COALESCE region — correct (fallback logic at 227-233 confirmed).

**VERDICT: APPROVE-WITH-CHANGES:** (a) move Decimal cast upstream to fill-handler/`record_open` boundary for NT-native values; (b) include bridge live_trades inserts 3146/3480 in the writer set; (c) gate read-switch behind a "zero NULL `_num`" assertion; (d) note FastAPI Decimal is already safe.

---

## P2-04 — Float-on-finance sweep (operational tables)

**1. CORRECTNESS — a load-bearing claim is FALSE:**
- **`NS shared/risk_state.py:32` is NOT DDL-in-code.** Lines 29-35 are a **reStructuredText literal block inside the module docstring** (`::` at line 29). Verified: the only executable SQL in the module is `_SELECT_PEAK_SQL/_UPSERT_PEAK_SQL` (binds `float(peak)` at line 230) — there is **no `CREATE TABLE` execution**. The docstring itself says the table is "created by 14_event_system.sql." The REAL DDL owner is **`postgres/init/14_event_system.sql:23-25`** (`peak_equity DOUBLE PRECISION`), which is FROZEN under the baseline rule. Live type confirmed `double precision`.
  - Consequences: (1) the plan's "change `risk_state.py:32` atomically with the live ALTER (anti-drift rule 10)" is a **no-op** — editing a docstring changes no behavior; (2) the proposed test `test_risk_state_ddl_is_numeric` ("parse the CREATE in risk_state.py") would **parse a docstring** — a meaningless green test (exactly the "test gates must be behavioral" anti-pattern in your own feedback notes). **Required:** the risk_state fix must be an **alembic migration** `ALTER TABLE risk_state ALTER COLUMN peak_equity TYPE NUMERIC(20,8)` (init 14 stays frozen), plus fix the `float(peak)` bind at `risk_state.py:230` to `Decimal(str(peak))`. The test must assert the LIVE column type, not parse source.
- **`strategies.equity_peak` / `initial_equity`:** live type = `double precision` (verified), so plan's classification is correct — but the `client.py:1160` code comment claims "`equity_peak` is NUMERIC" (stale/wrong vs live). The write does `GREATEST(COALESCE(equity_peak, CAST(? AS NUMERIC)), CAST(? AS NUMERIC))` → numeric result implicitly cast back to a double-precision column. P2-04's ALTER to NUMERIC is coherent and removes the implicit re-cast. Note `equity_peak`/`initial_equity` are DDL'd in an init file too (frozen) → alembic, same as risk_state.

**2. BLAST RADIUS:** `equity_snapshots`/`strategies`/`risk_state`/`portfolio_stats` are low-frequency — in-place ALTER after drain-check is fine. `quote_snapshots` companion-cutover gated on U-P2e (write-rate) — reasonable.

**3. NT-CORE:** upstream Decimal correct in principle; same upstream-cast caveat as P2-03 applies to `client.py:1140` writers (they build args from floats).

**Line-number check:** `client.py:1140` (equity_snapshots INSERT), `1159/1160` (strategies UPDATE CAST) — correct. `risk_state.py:32` — **cited as executable DDL; it is a docstring** (FLAG). `nui_bridge_actor.py:6012/6091/6120` (quote/portfolio writers) — not re-verified this pass (carry as UNKNOWN).

**VERDICT: REWORK** for the risk_state limb specifically: replace the docstring-edit + docstring-parse-test with an alembic ALTER + live-type test, and fix the `float(peak)` bind at line 230. Rest of item is APPROVE-WITH-CHANGES (route all frozen-init-file columns through alembic, not init edits).

---

## P2-05 — Timestamp integrity (kill float-epoch)

**1. CORRECTNESS — reader-site enumeration is INCOMPLETE (the crash surface the prompt asked for):**
- **`nui/manager/static/v3/data/nt_data.js:684`:** `_parseTs(s.last_heartbeat ? s.last_heartbeat * 1000 : null)`. After `last_heartbeat`→timestamptz, the JSON value is an ISO **string**; `"2026-07-03T…" * 1000 = NaN` → falls to `Date.now()`. The "last signal" display silently reads *now* forever. **Not in the plan's writer-only list.** Required: update this JS consumer (parse ISO directly).
- **`nui/manager/commands.py:80`:** `WHERE lease_expires_ts < ?` bound with `(now,)` where `now = time.time()` (a float). After `lease_expires_ts`→timestamptz, `timestamptz < double precision` → **PG operator error → stuck-command detection query throws** (caught by the broad `except` at 88, so it degrades silently to "no stuck commands"). Also `commands.py:66` `MIN(issued_at)` and line ~92 `now - float(r[3])` arithmetic on `issued_at`. **These are READER sites doing float math on columns the plan converts** — must switch to `NOW()`/interval predicates atomically.
- Retention `42_operational_log_retention.sql:64-69` `WHERE ts < extract(epoch FROM …)` and `created_at < extract(epoch …)` — `timestamptz < double precision` error post-ALTER. **The plan DOES call this out (fix #3)** — good; must be same-transaction as the ALTER. `32_retention_policy.sql` similarly (not re-read this pass).
- **Audit hash chain:** `nui_audit_log.ts` is in the float-epoch set. `47_audit_hash_includes_id.sql` computes the chain hash including row fields. **Must verify whether `ts` participates in the hash preimage** — if it does, changing its type/representation (float epoch string vs isoformat) breaks recompute/verify of existing rows. Plan lists `nui_audit_log.ts` for conversion but does **not** address hash-chain preimage stability. **Carry as required-verification before converting `nui_audit_log.ts`** (may need to convert but hash over `ts_ns` or a canonical form, or exclude ts from preimage).

**2. BLAST RADIUS:** SSE/UI consumers of the ~18 columns must be swept for `* 1000` / `_parseTs(x*1000)` patterns (found one; likely more for `equity_snapshots.ts`, `nui_logs.ts`). `test_f006_operational_retention.py:167` writing `ts` via `extract(epoch…)` — plan correctly flags.

**3. NT-CORE:** correctly custom-justified; BIGINT-ns model columns preserved.

**4. ORDERING (cross-item coupling — real):** P2-05 changes `nui_commands.issued_at` to timestamptz while **P2-08** repoints the command-history endpoint (`strategies_2.py:519`) onto `nui_commands` reading `issued_at`. If P2-08 lands the repoint mapping `issued_at` as a float and P2-05 later flips the type (or vice-versa), the endpoint's column handling must match the then-current type. **Required:** sequence P2-05's `nui_commands.issued_at` ALTER and P2-08's repoint with an explicit type contract (both assume timestamptz), or land P2-05 first.

**VERDICT: APPROVE-WITH-CHANGES:** add the missed reader sites (`nt_data.js:684`, `commands.py:66/80/92`) to the change set; resolve the `nui_audit_log.ts` hash-chain question before converting it; pin the P2-05↔P2-08 `issued_at` type contract.

---

## P2-06 — Recon-after-crash acceptance

**1. CORRECTNESS:** cited entry points **verified**: recon cycle scheduling `nui_bridge_actor.py:868-901` (timer + `_run_reconciliation_cycle`, `_run_reconciliation_history_replay`); orphan/`cache_says_closed` pass at **3558-3620** (confirmed — `cross_strategy_orphan` vs `cache_says_closed` branch with the WS-2.1 admitted-cache cold-start guard 3564-3620). Adapter error-swallow at `adapters/binance/execution.py:548-550` confirmed (`msgspec.DecodeError` swallow). Correctly scoped to Phase 4 for the adapter fix.

**Two cautions:**
- **No `xfail(strict=True)` precedent in the NS suite** (`grep` of `tests/` returns none). The plan mandates strict-xfail for `test_empty_venue_does_not_close_pg_rows`. Viable but you're **establishing the convention** — ensure the test-runner config doesn't treat unexpected-pass as green noise; strict is exactly right per `feedback_skip_in_acceptance_gates_is_silent_failure`.
- **The WS-2.1 cold-start guard (3564-3620) is a confounder for the "PG converges" test.** The orphan-close pass *deliberately skips* when the cache has zero admitted rows (cold-start). A crash-recon test that seeds a divergent open row and expects convergence must ensure the stub venue presents an admitted cache state, or the guard will (correctly) refuse to close and the test asserts the wrong thing. **Required:** the test seam must drive the guard's admitted-row precondition, not bypass it.

**2/3/4:** no schema change; NT-native recon (`kernel.py:1025-1037`, cited but not re-read) + custom bridge lane — cite both, correct. No blocking prereqs.

**VERDICT: APPROVE-WITH-CHANGES:** (a) test must satisfy the WS-2.1 admitted-cache precondition to exercise real convergence; (b) confirm strict-xfail is honored by NS pytest config as a first use.

---

## Cross-cutting risks

1. **The ledger drifts faster than the plan is written (now 3× — 45/46, then 44/50 applied by concurrent sessions).** Every P2-01/02 live figure is a moving target. **Any P2 live apply must re-query `schema_migrations` immediately before acting**, and P2-01's whole value proposition (detect this) means it must ship *before* trusting any ledger snapshot — a chicken/egg the plan half-acknowledges but its own numbers already violate.
2. **Frozen-init-file rule vs "DDL-in-code" confusion.** P2-04 mis-identified a docstring as DDL; the correct universal pattern for *every* type change on an existing table (risk_state, strategies, equity_snapshots, the float-epoch columns) is **alembic migration**, never editing frozen init files (except sealing 51, which reproduces already-live DDL). Make this explicit across P2-03/04/05 so no one edits a frozen `1x_*.sql`.
3. **Float boundary is upstream of the writers (P2-03/04).** `pg_trade_writer` and `client.py`/`risk_state.py` all take `float` params and bind `float(...)`. `Decimal(str(float_x))` is cosmetic. The real fix is to carry NT `Price/Quantity/Money` (Decimal) to the write call site. This applies identically to P2-04's `client.py:1140` and `risk_state.py:230`.
4. **Two writers for live_trades (SDK + bridge).** Any "switch reads to NUMERIC" is only safe with permanent COALESCE fallback unless BOTH writer paths (SDK 280-295 + bridge 3146/3480) populate `_num`.
5. **Type changes ripple into UI/JS consumers that do arithmetic on epoch/`* 1000`.** Found one (`nt_data.js:684`); a full SSE+static sweep is required before P2-05's ALTERs, or the dashboard silently reads stale/`now` values.

## UNKNOWNs (carry / verify before implementing)

- **U-A (P2-05):** does `nui_audit_log.ts` participate in the `47_audit_hash_includes_id.sql` hash preimage? If yes, converting its type may invalidate existing-row hash verification. **Not resolved this pass** — read the hash-compute SQL/function before converting.
- **U-P2b (P2-03):** bridge (`nui_bridge_actor.py:3146,3480`) is a confirmed second live_trades writer; the deployed bind-mounted copy's exact insert column set for `_num` must be traced.
- **P2-04 writers `nui_bridge_actor.py:6012/6091/6120`** (quote/portfolio) not re-verified this pass — confirm line numbers and float-bind before ALTER.
- **`32_retention_policy.sql`** float-epoch comparisons not re-read (only `42_*` verified) — sweep before P2-05.
- **Rearm/alembic boot ordering (P2-01):** whether `rearm-infra.sh`'s alembic one-off completes before any strategy container boots — determines if the alembic-head assert self-blocks a fresh cluster. Not verified against the compose/ops scripts this pass.

**Wrong line numbers flagged:** P2-02 `_insert_funding_adjustment` cited `:5810`; actual def `:5802`, INSERT `:5827`. P2-04 `risk_state.py:32` cited as executable DDL; it is a **docstring literal block** (real DDL: `14_event_system.sql:23-25`, frozen).
