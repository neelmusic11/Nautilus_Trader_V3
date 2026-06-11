# Plan 14 · S3 — Event/log unification design (the biggest simplification)

> DESIGN (non-destructive investigation, 2026-06-11). Execution is a dedicated
> session under the 8-step / 2×2 discipline. Goal: collapse ~11 narrow append-only
> event/log tables into ONE partitioned `events` table. Status SoT: `00_INDEX.md`.

## 1. The merge set (evidence)

Surveyed columns + rows + write-sites for the 13 candidate tables. Split by nature:

**CLEAN MERGE — pure append-only logs (11) → fold into `events`:**

| table | rows | write-sites | shape (→ payload) |
|---|---|---|---|
| `strategy_events` | 492 | 1 | strategy_id, event_type, payload, ts |
| `nui_strategy_events` | 272 | 3 | strategy_id, event, detail, ts |
| `component_state_log` | 468 | 1 | trader_id, component_id/type, state, ts_event/ts_init |
| `regime_log` | 18 | 1 | strategy_id, state, long_mult, short_mult, trigger_reason, ts |
| `cache_integrity_log` | 645 | 1 | strategy_id, check_type, result, details, ts_checked |
| `signal_events` | 0 | 1 | strategy_id, signal_type/name/value, instrument_id, metadata, ts_event |
| `reconciliation_events` | 0 | 1 | strategy_id, instrument_id, event_type, side, qty, reason, before/after_state |
| `position_check_events` | 0 | 1 | strategy_id, instrument_id, cached/venue_qty, discrepancy, action_taken |
| `instrument_status_log` | 0 | 1 | instrument_id, action, reason, trading_event, is_trading/quoting |
| `timestamp_audit_log` | 0 | 1 | source, event_type, original/parsed_ts, description |
| `health_events` | 0 | 0 | strategy_id, event_type, detail, resolved_ts (no writer yet) |

Total to fold: ~1,895 rows of real data (5 non-empty) + 6 empty; ~12 write-sites.

**KEEP SEPARATE — not pure logs (design nuance):**
- `notification_events` (2606, 3 writers) — an **outbox/queue** (has `status`, `sent_at`,
  `retry_count`); the telegram-relay polls it by delivery state. Merging would
  entangle queue semantics with a log. **Keep as its own outbox table.**
- `command_log` (140, 1 writer) — **command execution state** (`state`, `result`,
  `error_msg`, `sent_ts`, `commands_row_id`), queried for command status. **Keep.**
- `nui_audit_log` (1164) — immutable, hash-chained, REVOKE ALL. **Never merge.**
- `nui_logs` (10720) — high-volume raw app log. Evaluate retention; out of scope here.

## 2. Target schema

```sql
CREATE TABLE events (
    id           BIGSERIAL,
    ts           TIMESTAMPTZ NOT NULL,          -- the event time
    category     TEXT NOT NULL,                 -- source: 'strategy'|'component_state'|'regime'|
                                                --   'cache_integrity'|'signal'|'reconciliation'|
                                                --   'position_check'|'instrument_status'|'timestamp_audit'|'health'
    type         TEXT,                          -- per-source event_type/event/check_type/action/...
    strategy_id  TEXT,                          -- nullable
    instrument_id TEXT,                         -- nullable
    severity     TEXT,                          -- info|warn|error (derived; nullable)
    payload      JSONB,                         -- all remaining structured columns
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id, ts)
) PARTITION BY RANGE (ts);
-- monthly partitions + a default; indexes: (category, type, ts DESC), (strategy_id, ts DESC),
-- GIN on payload only if a real query needs it. F-006 retention extended to events.
```

Every former per-table query is preserved: `WHERE category='regime' AND strategy_id=…`
replaces `FROM regime_log WHERE strategy_id=…`; the table-specific columns live in
`payload->>'long_mult'` etc. A thin `log_event(category, type, strategy_id=…,
instrument_id=…, payload={…})` SDK helper replaces the ~12 bespoke INSERTs.

## 3. Migration approach (each step under 2×2; capture-before-destructive)

1. **Create** `events` (partitioned) + indexes + a `001`-style alembic migration
   (`003_events_table`) + F-006 retention entry. Non-destructive (additive).
2. **Dual-write**: add the `log_event()` helper; point each of the ~12 write-sites at
   it (still writing the old table too, behind a flag) — behavioural parity tests.
3. **Backfill** the 5 non-empty tables → `events` (idempotent, category-tagged).
4. **Cut reads**: migrate read-sites/endpoints to `events` (the larger surface —
   inventory read-sites first); prove row-for-row parity per former query.
5. **Stop old writes + drop** the 11 tables (alembic `004_drop_merged_logs`, downgrade
   recreates) — delete-in-same-PR with rollback.

## 4. Acceptance
- Every former query returns identical rows from `events` (parity tests).
- `events` partitioned + retained; write path goes through one helper.
- 11 tables gone; net `public` table count drops accordingly; zero behavioural regression.

## 5. Effort + risk
LOW-MEDIUM: write-sites are concentrated (~12, mostly 1/table); backfill is small
(~1.9k rows). The real work is the **read-site inventory + cut-over** (step 4) — do
that audit first. The stateful tables (notification_events, command_log) are
deliberately excluded, which removes the trickiest cases.

## 5a. SCOPING FINDING (2026-06-11) — S3 is FLEET-WIDE, fold into Re-Arm

The 11 tables' writers are NOT manager-contained — they span **strategy code**
(`Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`,
`strategies/_binance_error_classifier.py`, `nui/sdk/client.py` shared SDK), the
**manager** (`regime_timeline.py`, `routers/diagnostics.py`, `background.py`, …),
and the **telegram-relay** (`ops/telegram-relay/pg_subscriber.py`). So the clean
write-path rewrite (→ `log_event()`) touches **two repos + 3 services** and needs
strategy/manager/relay image rebuilds — which, with the fleet in blackout, can only
be validated at restart.

**Conclusion: execute S3's write-path change AS PART OF the Re-Arm fleet rebuild**
(when all images rebuild + the fleet restarts anyway), not as a standalone live
migration now. The additive DB half (create `events` + backfill + read-side via
compat views) could land earlier, but the value comes from the coordinated cutover.
Same applies to **S5 (namespace nautilus)** — it's a `PostgresCacheDatabase` config
change the engine applies on restart, so it also rides Re-Arm.

DB-only alternative if a standalone reduction is wanted before Re-Arm: replace each
old table with a compat VIEW over `events` + an INSTEAD OF INSERT trigger (zero code
change) — but 11 view+trigger reconstructions are their own complexity and error
surface; not recommended over the clean cutover-at-Re-Arm.

## 6. Return to track
S3 is a dedicated-session unit; it does not block M5/Re-Arm and is not blocked by them
(disjoint surface). On completion, resume pointer stays `00_INDEX.md` → M5. Next
concrete step when S3 is picked up: **inventory the read-sites** for the 11 tables
(grep `FROM <table>` / endpoint handlers) before writing `003_events_table`.

---

## 7. VERIFIED INVENTORY + REVISED PLAN (2026-06-11) — supersedes §2–§5 specifics

Full two-repo write/read/DDL inventory done (delegated Explore sweep) + verified vs
the live `nt_trading` DB. The merge is feasible but has two complications the §1–§5
sketch missed, and one row-count fact that simplifies the schema.

### 7a. Verified facts
- **Single database.** All 11 tables live in `nt_trading.public` (NOT separate
  `nautilus`/`trading_ops` databases — those were init-file *grouping* labels). One
  `events` table with one NOTIFY trigger is therefore feasible. ✅
- **Row counts (live):** strategy_events 492 · cache_integrity_log 645 ·
  component_state_log 468 · nui_strategy_events 272 · regime_log 12 · the other 6 = 0.
  **Total ≈ 1,889 rows, growing slowly.** The high-volume logs (`nui_logs` 10.7k,
  `notification_events` 2.6k) are deliberately EXCLUDED from the merge.

### 7b. DESIGN REFINEMENT — drop RANGE partitioning (simpler, per "simple robust fast")
§2 proposed `PARTITION BY RANGE (ts)` + monthly partitions. With ~1,900 slow-growing
rows that is over-engineering. **Revised: a PLAIN indexed `events` table** + the
existing F-006 prune extended to it. Same query surface, far less moving machinery.
Partitioning can be added later iff `events` ever absorbs a high-volume source.

### 7c. COMPLICATION 1 — `strategy_events` is written by 4 PG TRIGGERS, not app code
`postgres/init/15_event_triggers.sql` has 4 trigger functions that INSERT into
`strategy_events` on `live_trades`/`risk_state` mutations (TRADE_ENTRY/EXIT,
CIRCUIT_BREAKER/_RECOVERED). Plus one app writer (`NS/_binance_error_classifier.py`).
→ Cutover repoints the **trigger bodies** to INSERT into `events` (category
`'strategy'`), not a `log_event()` call. The app writer goes through `log_event()`.

### 7d. COMPLICATION 2 — the `nautilus_events` NOTIFY contract must be preserved
The telegram-relay (`ops/telegram-relay/pg_subscriber.py`) LISTENs on channel
`nautilus_events`. Three source tables NOTIFY it today: `strategy_events`
(`trg_strategy_event_notify` → `notify_strategy_event()`), `signal_events`
(`trg_signal_event`), `reconciliation_events` (`trg_reconciliation_event`). The
relay envelope `{strategy_id, venue, dry_run, event, ts, data}` is **stored whole in
`strategy_events.payload`**; the trigger just forwards `NEW.payload::text` (truncating
>7900 B). → The unified `events` table carries **one** NOTIFY trigger that forwards
`NEW.payload::text` for the categories that today notify (`strategy`, `signal`,
`reconciliation`), so the relay contract is byte-identical and the 3 old triggers retire.

### 7e. Consolidated writer set (16 → `log_event()` / repointed triggers)
| writer | table | mechanism |
|---|---|---|
| `15_event_triggers.sql` ×4 (trade entry/exit, breaker, breaker-recovered) | strategy_events | **PG trigger** → repoint body to `events` |
| `NS/_binance_error_classifier.py:205` `_publish_pg()` | strategy_events | app → `log_event()` |
| `nui/sdk/client.py:477,610` register/unregister | nui_strategy_events | app → `log_event()` |
| `nui/manager/background.py:59` heartbeat crash | nui_strategy_events | app → `log_event()` |
| `nui/sdk/pg_trade_writer.py:875` `log_regime()` | regime_log | app → `log_event()` |
| `NS/nui_bridge_actor.py` ×7 (`_insert_component_state`/`_insert_instrument_status`/`_insert_signal_event`/`_insert_reconciliation_event`/`_insert_position_check_event`/`_insert_timestamp_audit`/`_insert_cache_integrity`) | 7 tables | app → `log_event()` |

### 7f. Consolidated reader set (6 endpoints → query `events`)
`nui/manager/routers/diagnostics.py` × (component-states :142, component-health :173,
instrument-status :415, regime widget :315/:324) + `nui/manager/regime_timeline.py:23`.
Each `FROM <table> WHERE …` becomes `FROM events WHERE category='…' AND …`; former
table columns read from `payload->>'…'`. Plus `42_operational_log_retention.sql`
prune (3 tables) → prune `events` by `category`. (Several tables have ZERO readers —
signal/reconciliation/position_check/timestamp_audit/cache_integrity — pure
write+NOTIFY; trivial to retire.)

### 7g. Revised staged build order (additive now → cutover at Re-Arm)
1. **[STAGE NOW] `events` table** — new init file `43_events_unified.sql` (plain table
   + indexes + the forwarding NOTIFY trigger preserving `nautilus_events`) + rollback +
   ledger sync + count bump. Offline-proven by `test_initdb_replay`. **Additive** — the
   11 old tables still exist; Re-Arm builds both until cutover.
2. **[STAGE NOW] `log_event()` SDK helper** + behavioural test (shadow-table, F-006
   pattern). The single write path all app writers will call.
3. **[Re-Arm-coupled] writer cutover** — repoint the 16 writers (4 triggers in SQL +
   12 app sites in 2 repos) → `events`; behavioural parity per site.
4. **[Re-Arm-coupled] backfill** the 5 non-empty tables → `events` (idempotent,
   category-tagged).
5. **[Re-Arm-coupled] reader cutover** — 6 endpoints + prune → `events`; row-parity.
6. **[Re-Arm-coupled] drop** the 11 old tables + their 3 NOTIFY triggers
   (delete-in-same-PR; rollback recreates). Net `public` table count −10 (events is +1).

Steps 1–2 are safe to land on the staging branch now (additive, offline-verified).
Steps 3–6 rebuild strategy/manager/relay images and can only be validated when the
fleet restarts → they land in the Re-Arm cutover, exactly as §5a concluded.

### 7h. ADVERSARIAL AUDIT (2026-06-11) — staged foundation + pre-cutover GATES
Independent audit of the additive files (`43_events_unified.sql`,
`nui/sdk/event_log.py`, tests). Verdict: **safe to commit additive; no CRITICAL.**
Folded into the staged commit: **A1** — the >7900 B NOTIFY truncation fallback now
keys `'event'` (not `'type'`) + adds `'category'`, preserving the relay's
`envelope.get("event")` read byte-for-byte; **C3/C4** — helper docstrings now state
the `ts` contract (prefer aware `datetime`) and the `commit=False` aborted-txn
caveat, + a `datetime`-ts test. The following are **HARD GATES for the Re-Arm
cutover** (steps 3–6) — wire into the cutover acceptance check, do NOT let cutover
land without them:

- **[GATE A2 · HIGH]** The signal/reconciliation cutover writer MUST build the FULL
  legacy envelope into `payload` — `{type:'SIGNAL_EVENT', strategy_id, signal_type,
  signal_name, signal_value, instrument_id, ts}` and `{type:'RECONCILIATION_EVENT',
  …}` (the shapes `notify_signal_event()`/`notify_reconciliation_event()` build in
  SQL today, `21_sprint7_schema.sql`). Passing the raw column dict as `payload` would
  NOTIFY a body with no top-level `type` → the relay silently DROPS it
  (`pg_subscriber.py`). Parity test required per category.
- **[GATE B2 · MED]** The `component-health` reader (`diagnostics.py` DISTINCT ON
  `component_id`) and `instrument-status` reader query columns that live in
  `payload` after merge. Before/with reader cutover, add an expression index
  (e.g. `((payload->>'component_id'))`) or promote `component_id` to a column — else
  that endpoint full-scans. The 3 shipped indexes cover the other readers.
- **[GATE E1 · MED]** `events` is UNBOUNDED today (empty, so harmless). The instant
  the writer cutover lands, extend `42_operational_log_retention.sql`
  `prune_operational_logs()` with an `events` branch (key on `created_at`, the
  `idx_events_created_at` index supports it; per-`category` windows map cleanly).
  Cutover gate must fail if `events` is a writer target while the prune lacks an
  `events` DELETE.

---

## 8. CUTOVER CONTRACT — per-category field mapping (authoritative, 2026-06-11)

The exact map every repointed writer/reader/index/NOTIFY follows. `events` columns:
`category` (required), `type`, `strategy_id`, `instrument_id`, `severity`, `payload`
(JSONB; everything else), `ts` (event time). Source columns NOT mapped to a top-level
`events` column go into `payload`. Verified vs live `information_schema.columns`.

| source (rows) | category | type ← | strategy_id ← | instrument_id ← | payload {…} | NOTIFY |
|---|---|---|---|---|---|---|
| `strategy_events` (492) | `strategy` | `event_type` | `strategy_id` | – | the EXISTING `payload` (already the full relay envelope) — kept verbatim | **yes** (forward payload) |
| `nui_strategy_events` (272) | `nui_strategy` | `event` | `strategy_id` | – | `{detail}` | no |
| `component_state_log` (468) | `component_state` | `state` | – | – | `{trader_id, component_id, component_type, ts_event, ts_init}` | no |
| `regime_log` (12) | `regime` | `state` | `strategy_id` | – | `{long_mult, short_mult, trigger_reason}` | no |
| `cache_integrity_log` (645) | `cache_integrity` | `check_type` | `strategy_id` | – | `{result, details, ts_checked}` | no |
| `signal_events` (0) | `signal` | `signal_type` | `strategy_id` | `instrument_id` | FULL envelope `{type:'SIGNAL_EVENT', strategy_id, signal_type, signal_name, signal_value, instrument_id, ts}` (A2) | **yes** |
| `reconciliation_events` (0) | `reconciliation` | `event_type` | `strategy_id` | `instrument_id` | FULL envelope `{type:'RECONCILIATION_EVENT', strategy_id, instrument_id, event_type, side, quantity, reason, ts}` + `before_state`/`after_state` (A2) | **yes** |
| `position_check_events` (0) | `position_check` | `action_taken` | `strategy_id` | `instrument_id` | `{cached_qty, venue_qty, discrepancy}` | no |
| `instrument_status_log` (0) | `instrument_status` | `action` | – | `instrument_id` | `{reason, trading_event, is_trading, is_quoting}` | no |
| `timestamp_audit_log` (0) | `timestamp_audit` | `event_type` | – | – | `{source, original_ts, parsed_ts, description}` | no |
| `health_events` (0, no writer) | `health` | `event_type` | `strategy_id` | – | `{detail, resolved_ts}` | n/a (no writer to repoint) |

Reader rewrites (the 6 endpoints) follow the inverse:
- `/component-states`, `/component-health` (DISTINCT ON `component_id`): `FROM events
  WHERE category='component_state'`, read `component_id`/`state` from `payload->>…` /
  `type`. **Needs gate B2 index** `(category, (payload->>'component_id'), ts DESC)`.
- `/instrument-status`: `WHERE category='instrument_status'`, fields from `payload`.
- regime widget + `regime_timeline`: `WHERE category='regime' AND strategy_id=…`,
  `long_mult`/`short_mult`/`trigger_reason` from `payload`, `state` from `type`.

`ts`: app writers pass an aware `datetime` (or omit → DEFAULT now()); the relay
envelope inside `payload` keeps its own epoch `ts` for the 3 NOTIFY categories.
NO BACKFILL: Re-Arm wipes → the 11 sources start empty → `events` starts empty →
writers fill it fresh. (The 14b §3 backfill step was for an in-place live migration,
which is NOT the path; event/log telemetry resets at Re-Arm like the demo account.)
