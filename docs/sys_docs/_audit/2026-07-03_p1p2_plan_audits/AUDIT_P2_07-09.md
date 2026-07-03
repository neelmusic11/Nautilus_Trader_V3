# ADVERSARIAL PLAN AUDIT — P2-07 / P2-08 / P2-09

**Scope:** drop-dead-table items only. Read-only. All claims re-verified at source (fresh greps both repos + live PG row counts/dependency queries against `nt-v3-postgres`/`nt_trading`, 2026-07-03).

---

## P2-07 — Drop dead 01/11 cluster (fills, order_attempts, position_snapshots, strategy_state, ab_test_results, audit_log)

### CRITICAL — the plan's blast-radius analysis for `order_attempts` is WRONG, and it takes down a LIVE endpoint

The plan (line 144) states: *"`order_attempts`, `position_snapshots`, `strategy_state`: zero writers/readers."* The zero-writer/reader claim for the **table's own name** is correct (my grep confirms no `INSERT/UPDATE/FROM order_attempts` in live code). **But `order_attempts` is the sole `FROM` source of the `execution_quality` VIEW**, and that view has a live reader path the plan never mentions:

- `postgres/init/01_schema.sql:100` — `CREATE OR REPLACE VIEW execution_quality AS SELECT … FROM order_attempts WHERE state='FILLED'`. **The view reads `order_attempts`, not `fills`** (the plan's P2-07 §blast-radius question assumed the view references fills/order_attempts — it is `order_attempts`).
- Live dependency confirmed: `pg_depend` shows `execution_quality → order_attempts` (1 row); view exists live.
- Live reader: `GET /strategies/{sid}/execution_quality` → `nui/manager/routers/strategies.py:766-802`, query `FROM execution_quality` at `:792`.
- Frontend consumer: `nui/manager/static/v3/components/v3_ext.jsx:249` reads `NTStore.execQuality`, renders slippage/latency KPIs (`:252`, `:256-262`).

**Consequence of `DROP TABLE order_attempts … CASCADE`:** CASCADE silently drops `execution_quality`. The endpoint then hits `FROM execution_quality` → `relation "execution_quality" does not exist` → caught at `strategies.py:801` → **HTTP 500** on every call (there's even a regression test `tests/test_int012_error_boundary.py` guarding exactly this 500-path — it would start firing for real). The `fills` DROP compounds it: `fills` also references `order_attempts(id)` via FK (`01_schema.sql:92`), so `fills` must drop first or CASCADE handles it — but the view is the real casualty.

**Required change:** P2-07 must add an explicit step **before** the DROP: either (a) **repoint/neutralize `execution_quality`** — the view's underlying data (`signal_price, order_ts, estimated_fee, fill_ts, state`) lives only in `order_attempts`, which is empty and unwritten, so the view is permanently empty regardless; recommend redefining the view over `order_events` (which carries `last_px/last_qty/commission/avg_px` — see below) OR dropping the view + the `/execution_quality` endpoint + the `NTStore.execQuality` UI consumer as a coordinated operator decision (this is a NEW operator question, sibling to Q-P2d); or (b) at minimum, the plan's evidence step must capture `\d+ execution_quality` and the endpoint must be explicitly handled. **As written, the plan drops a live operator-facing endpoint with no mention.**

### `fills` readers — plan is CORRECT, and the dashboard already survives an empty `fills`

- `_fetch_realized_pnl_30d` (`pg_endpoints.py:426`, `FROM fills` `:438`) → `/dashboard/overview` (`routers/dashboard.py:64`). ✅ confirmed. **Mitigating fact the plan under-weights:** this function already has a `live_trades` fallback (`:445` region: `if abs(fills_pnl) > 1e-12: return … else fall through to closed live_trades math`). So `/dashboard/overview` **already runs correctly against empty fills today** — the neutralization is low-risk; dropping the fills primary just removes dead-first-branch.
- `_fetch_realized_pnl_today` (`pg_endpoints.py:480`) is **live_trades-only, no fills** — plan didn't claim otherwise, but worth noting only ONE of the two dashboard PnL helpers touches fills.
- `compute_pnl_decomposition` (`pnl_decomposition.py`, 4× `FROM fills f` at `:81,90,99,108`) → `/strategies/{sid}/pnl_decomposition` (`routers/strategies.py`). ✅ confirmed. **order_events can back the repoint option** (plan lists it, doesn't verify): live `\d order_events` has `last_qty, last_px, commission, avg_px, cum_qty` (all NUMERIC) — the per-fill economics pnl_decomposition needs are present. So repoint-to-order_events is viable; Q-P2d (keep/delete) is the right gate.

### `audit_log` repoint (`trades.py:445`) — shape-compatible BUT the plan's cited writer is the WRONG connection type

- Current INSERT: `trades.py:443-454` — raw **psycopg2 cursor** (`cur.execute`, `%s` placeholders), columns `(ts, actor, action, resource, details)`, `ts=NOW()`, `details=json.dumps(evidence)`.
- Plan says repoint via "the existing hash-chained writer (`nui/manager/commands.py:361` pattern)". That writer is `_write_audit_log` (`commands.py:351-364`) — it uses `db.execute` with **`?` placeholders** (the SQLite-style manager `PGConnection`), columns `(ts, source, actor, strategy_id, action, payload, result, detail, command_id)`. **Two incompatibilities the plan glosses:**
  1. **Connection mismatch.** `trades.py` holds a raw psycopg2 `cur`/`pg_conn` in that block (`%s`); `_write_audit_log` expects the manager `db` object (`?`). You cannot call `_write_audit_log(db, …)` from inside the psycopg2 transaction at `trades.py:457` without either grabbing `_mgr.get_db()` (separate connection → breaks the atomic commit with the `live_trades` UPDATE) or inlining a psycopg2 `%s` INSERT into `nui_audit_log`.
  2. **Column shape.** `nui_audit_log` has **no `resource` column** (live `\d` confirmed: id, ts, source, actor, strategy_id, action, payload, result, detail, command_id, orig_id, row_hash, prev_hash, hash_version). The current `resource="live_trades:{trade_id}"` and `details=<json>` must map to `strategy_id`/`detail`/`payload`. Exact mapping needed: `source='web_ui'`, `actor='reconcile_trade_closed'`(currently `actor`)→ but current `actor='web_ui'`, `action='reconcile_trade_closed'` — so map `action←action`, `strategy_id←sid`, `payload←json.dumps(evidence)`, `detail←f"live_trades:{trade_id}"` (the old `resource`), `result='success'`.
- **Hash-chain safety: GOOD.** The chain is a **DB trigger** (`aaa_compute_audit_hash BEFORE INSERT`, migration `35`/`47`), not Python. `row_hash`/`prev_hash`/`hash_version` are stamped by the trigger; `_write_audit_log` writes none of them. So a plain psycopg2 `INSERT INTO nui_audit_log (ts, source, actor, strategy_id, action, payload, result, detail)` from `trades.py` will be hash-chained correctly. **But note:** `ts` in `nui_audit_log` is `double precision` (epoch float, default `EXTRACT(epoch FROM now())`) — the current `trades.py` uses `NOW()` (timestamptz). The repoint must write epoch-float `ts` (or rely on the column default), not `NOW()`. The plan doesn't call this out.

**Verdict impact:** the repoint is *achievable* and trigger-safe, but the plan's one-line "use the commands.py:361 pattern" hides a connection-type switch + a 5→8 column remap + a ts-type change. Under-specified.

### Boot-gate — CORRECT, minor line-number drift

`run.py` required-tables tuple is `2223-2234` (not `2223-2229`). The **6 dead tables are `2224-2229`** (`commands, order_attempts, fills, position_snapshots, strategy_state, audit_log`); `events` at `2233` stays. Plan's "trim `2223-2229`, keep events" is correct in intent; the tuple literally spans to `:2234`. Cite `run.py:2224-2229` for the trim.

### NT-core validation — one wrong symbol

- `position_snapshots`: ✅ NT owns it — `cache.pyx:140` (`self._position_snapshots` dict), snapshot accessors at `:2343-2357`. Removal aligns.
- **`Cache.update_strategy` — NOT FOUND.** Zero hits for `def update_strategy` / `cpdef … update_strategy` in `cache.pyx`. The plan cites "cache.pyx — position_snapshots, update_strategy" as proof NT owns strategy state. The method is likely `add_strategy`/`update_actor`; **the cited symbol `update_strategy` does not exist** in the installed core (`/home/neelesh/.local/lib/python3.12/site-packages/nautilus_trader/cache/cache.pyx`). The NT-ownership argument survives (strategy state is NT-native), but the plan cites a non-existent method — fix the citation.

### DROP mechanics — sound

alembic `002_drop_dead_tables.py` exists, uses `DROP TABLE IF EXISTS … CASCADE`, `down_revision="001_baseline"`. A `003` modeled on it chains cleanly. Init files stay frozen (matches the established baseline rule). All 6 tables = 0 rows (live confirmed). `order_attempts, position_snapshots, strategy_state, ab_test_results` — zero writers/readers confirmed (only `ab_test_results` writer is archived `NS strategies/archived/S7/.../ab_test.py`, not deployed).

**Ordering:** the plan's strict order (repoint audit_log → neutralize fills readers → trim gate → drop) is right, but **must insert `execution_quality`/`order_attempts` neutralization into the "neutralize" step** — currently absent.

### VERDICT P2-07: **REWORK**
The `execution_quality`-view / `/execution_quality`-endpoint blast radius from the `order_attempts` CASCADE is unhandled and takes down a live operator endpoint — that alone is a REWORK (not just APPROVE-WITH-CHANGES) because it changes the item's operator-decision surface (a new Q-P2d-sibling). Plus the audit_log-repoint connection/column/ts under-specification and the wrong `update_strategy` citation.

**Required changes:** (1) add explicit `execution_quality` view + `/execution_quality` endpoint + `NTStore.execQuality` UI disposition as a new operator question before the `order_attempts` drop; (2) specify the audit_log repoint as a psycopg2 `%s` INSERT into `nui_audit_log` with the 5→8 column remap (`resource→detail`, `+strategy_id=sid, source, result`) and epoch-float `ts`, keeping it in the existing atomic transaction; (3) fix the `Cache.update_strategy` citation; (4) cite the gate trim as `run.py:2224-2229`.

---

## P2-08 — Remove legacy `commands` table + repoint `GET /strategies/{sid}/commands`

### Response shape + frontend contract — plan is SAFER than it claims: NO UI consumer exists

- `list_commands` (`strategies_2.py:502-539`) returns `{"strategy_id", "commands":[{id, action, payload, state, created_ts, processed_ts, result_msg}]}` — `FROM commands` (`:519`), 0 rows live → always returns `{commands: []}` today.
- **Frontend does NOT consume this endpoint.** Grep of `nui/manager/static/v3/` for `/commands` fetch/`.commands` history: the only `commands` reference is `nt_data.js:1777` `NTStore.stuckCommands = d.commands.stuck_commands` — that's the **`/commands/stuck` health payload** (`commands.py:87-100`), a different endpoint. `CommandsTab` (`v3_ext.jsx:352`) renders control *buttons*, not history — it never reads `list_commands`. No test hits `{sid}/commands` GET either.

**So the repoint breaks no UI contract** (nothing reads it). The plan frames this as "UI command history reads the wrong table" — **imprecise: the UI reads NEITHER table via this endpoint.** The repoint is a latent-correctness improvement (makes the endpoint return real history if a UI ever wires it), zero live blast radius.

### Field mapping (needed for the repoint) — enumerated from live `\d nui_commands`

`commands(id, action, payload, state, created_ts, processed_ts, result_msg)` → `nui_commands`:
| endpoint field | nui_commands source |
|---|---|
| `id` | `id` |
| `action` | `command` |
| `payload` | `payload` |
| `state` | `lifecycle_state` (richer) **or** `status` — plan says "state vs lifecycle_state"; recommend `lifecycle_state` (17-value CHECK) with `status` fallback |
| `created_ts` | `issued_at` |
| `processed_ts` | `completed_at` |
| `result_msg` | `error_detail` |

**Timestamp caveat:** `issued_at/completed_at` are `double precision` (epoch float) today; `list_commands:534-536` does `hasattr(d[ts_key],'isoformat')` — a float has no `isoformat`, so it passes through as a raw float, not ISO string. After P2-05 flips `issued_at→timestamptz` the `.isoformat()` branch activates. **Coupling: P2-05's `issued_at` type change interacts with this endpoint's ts-serialization.** The plan's parenthetical "note `issued_at` becomes timestamptz after P2-05" acknowledges it but doesn't state that the repoint should land the `COALESCE`/isoformat handling to be robust to *both* types (write it float-safe now, or sequence P2-05 first). **Recommend: repoint after P2-05, or make the ts-serialization type-agnostic.**

### Reaper `background.py` — plan CORRECT, line drift

`_reap_stale_pg_commands` (`background.py:132-157`; the `UPDATE commands` body is `:144-150`) targets the legacy `commands` table (`SET state='EXPIRED' … WHERE state='PENDING'`). `nui_commands` has its own stuck-detection (`commands.py:49-87` + the `_sweep_no_consumer` backstop `commands.py:376`). Safe to delete the whole function `:132-157` (plan cites `:144-150` — that's just the UPDATE; delete the enclosing function + its thread-start registration in `_start_background_threads`, `background.py:160+`). Verify the thread launcher is also removed or it'll call a deleted symbol.

### Boot-gate — trim `run.py:2224` (`"commands"`) — correct.

### VERDICT P2-08: **APPROVE-WITH-CHANGES**
Changes: (1) correct the framing — the endpoint has **no** live UI consumer, so the repoint is zero-blast-radius (downgrade the risk); (2) delete the **entire** `_reap_stale_pg_commands` function `background.py:132-157` **and its thread registration** in `_start_background_threads`, not just the UPDATE `:144-150`; (3) make ts-serialization robust to float-or-timestamptz, or explicitly sequence P2-08 **after** P2-05; (4) use `lifecycle_state` (not `status`) for the `state` field.

---

## P2-09 — Remove `command_log` (36 rows)

### Row count — CORRECT (36 live, confirmed).

### Writers — plan MISSES the two call sites

- Writer function `_write_command_log`: definition at `commands_writer.py:301-327` (plan cites `:299-327` — the comment banner starts `:299`, def `:301`; fine).
- **But `_write_command_log` is CALLED at `commands_writer.py:172` (main issue path, `state="sent"`) and `:193` (failure path, `state="failed"`).** The plan says "delete `_write_command_log` + call sites (`commands_writer.py:299-327`)" — the `:299-327` range is **only the definition**; the two invocations at `:172` and `:193` are outside it and must also be removed or the module breaks with `NameError`. Enumerate `:172` and `:193` explicitly.

### Readers — CORRECT: zero readers in both repos (grep confirms only the writer + docstrings reference `command_log`; no `FROM command_log` anywhere).

### Compliance / immutable-audit obligation (NTI-062)

The `commands_writer.py:299` banner labels it "NTI-062 — durable command lifecycle". **The immutable-audit requirement is satisfied by `nui_audit_log`** (hash-chained, `_write_audit` is called alongside at `:165-171` on the SAME issue path), and lifecycle is superseded by `nui_commands.lifecycle_state` (17-value CHECK, live). `command_log` is a redundant third shadow. **No standalone compliance obligation lands on `command_log`** that isn't already carried by `nui_audit_log` + `nui_commands`. The plan's evidence-capture (36 rows → `docs/…/p2-09-command_log-rows.md` before DROP) is the right disposition — those 36 rows' lifecycle facts are ALSO in `nui_commands`/`nui_audit_log`, so the capture is belt-and-suspenders, not the sole record. **The immutable-audit requirement lands in `nui_audit_log`, not the flat-file capture** — good; but the plan should assert that the 36 command_log rows have corresponding `nui_audit_log`/`nui_commands` coverage (verify-before-destroy beyond row count, per `feedback_verify_before_destroy`) rather than relying on the markdown dump as the archive of record.

### Boot-gate — not in gate (correct); drain-check the relay (correct — writer is in telegram-relay, stop/pause it before drop).

### VERDICT P2-09: **APPROVE-WITH-CHANGES**
Changes: (1) enumerate and remove the **two call sites `commands_writer.py:172` and `:193`**, not just the definition `:301-327`; (2) verify-before-destroy = confirm the 36 rows' facts exist in `nui_audit_log`/`nui_commands` (not row-count-only, not markdown-dump-only) before DROP.

---

## Cross-cutting risks

1. **alembic head bump (003) vs deployed manager head-assert — UNKNOWN / possibly non-existent.** The prior-auditor "known fact" was *"manager asserts alembic head at boot."* I grepped `nui/manager/manager.py` for `alembic`/`version_num`/`head`/`check_migration` — **zero hits.** Either the assert lives elsewhere (not manager.py) or it doesn't exist. **Deploy-order implication:** if there IS a head-assert in the deployed manager image and alembic upgrades to `003` before that image knows `003` is a valid head, the manager crash-loops. The plan (P2-07 files list) never states the deploy order (upgrade DB → then deploy manager-image-that-knows-003, or vice-versa). **The plan must pin: which image asserts the head, and does `003` deploy as image-first or DB-first?** Given I can't find the assert, this is an **UNKNOWN the plan inherits from P2-01** (P2-01 §2 adds a manager head-assert in `manager.py:265-295` — so *after P2-01* the assert exists and the deploy-order coupling becomes real for 003). **P2-07/08/09 alembic 003 must land in a known order relative to P2-01's new manager assert.**

2. **Boot-gate trim vs bind-mounted `run.py` on RUNNING containers.** `run.py:2224-2229` runs inside each strategy container at boot. The gate is bind-mounted, so editing it does **not** change a running container — the trimmed gate only takes effect at the **next restart** of each strategy. Coordination: the DROP (alembic 003) removes the tables live *immediately*; any strategy that restarts *before* the trimmed `run.py` is deployed will hit the OLD gate → `to_regclass('order_attempts')` NULL → `BLOCK_START` (SystemExit 2) → **the strategy cannot boot.** **Ordering is mandatory: deploy the trimmed `run.py` to every strategy container (or ensure no restart happens) BEFORE the alembic drop, OR drop and trim atomically with a fleet-restart.** The plan says "trim boot gate in same PR" but doesn't address the bind-mount/running-container timing — a strategy restart in the drop→redeploy gap is a fleet-down risk. **This is the highest-severity cross-cutting operational risk and the plan doesn't sequence it.**

3. **Dashboard panels going empty/404:** `/execution_quality` → 500 (P2-07, see CRITICAL); `/dashboard/overview` → survives (fills fallback); `/pnl_decomposition` → operator-gated (Q-P2d); `/strategies/{sid}/commands` → no UI consumer, safe. Net: only `/execution_quality` is an unhandled live breakage.

4. **Coupling with P2-05 issued_at type change:** P2-08's repoint reads `nui_commands.issued_at`; P2-05 changes its type float→timestamptz. Sequence P2-05 first OR write the endpoint ts-handling type-agnostic (see P2-08 changes).

## UNKNOWNs

- **U-A1:** Does a deployed manager image assert the alembic head *today*? Not found in `manager.py`. If it exists elsewhere, 003 deploy-order matters immediately; if not, it matters only after P2-01 lands its assert. Plan must resolve before 003.
- **U-A2:** `Cache.update_strategy` — cited by P2-07 as NT-ownership proof; does not exist in installed `cache.pyx`. What is the real accessor (`add_strategy`? `update_actor`?) — cosmetic to the drop, but the plan's NT-validation citation is false as written.
- **U-A3 (inherited):** whether any strategy container will restart in the alembic-drop → run.py-redeploy window (cross-cutting risk 2). Determines whether drop-and-trim must be a coordinated fleet-restart maintenance op.

## Summary table

| Item | Verdict | Blocking findings |
|---|---|---|
| **P2-07** | **REWORK** | `order_attempts` CASCADE drops `execution_quality` view → live `/execution_quality` endpoint 500s + UI KPI breaks (unhandled, new operator Q needed). audit_log repoint under-specified (connection type, 5→8 col remap, epoch-float ts). `Cache.update_strategy` citation false. |
| **P2-08** | **APPROVE-WITH-CHANGES** | No live UI consumer (downgrade risk framing). Delete full `_reap_stale_pg_commands` `:132-157` + thread reg, not just `:144-150`. Sequence after P2-05 or make ts-handling type-agnostic. Use `lifecycle_state` for `state`. |
| **P2-09** | **APPROVE-WITH-CHANGES** | Remove the two call sites `commands_writer.py:172` & `:193`, not just def `:301-327`. Verify 36 rows covered by `nui_audit_log`/`nui_commands` before DROP (not row-count/markdown-only). |
| **Cross-cutting** | — | Bind-mounted `run.py` gate trim vs running-container restart in the drop-gap = fleet-down risk (must sequence trim-deploy before drop OR atomic fleet-restart). alembic 003 head-assert deploy-order unspecified/unknown. |

**Line-number corrections flagged:** boot-gate is `run.py:2223-2234` (6 dead tables at `:2224-2229`), not `:2223-2229`; `background.py` reaper function is `:132-157` (UPDATE at `:144-150`); `command_log` writer is called at `:172`/`:193` beyond its `:301-327` definition; `execution_quality` view is `FROM order_attempts` (not fills), `01_schema.sql:100`.
