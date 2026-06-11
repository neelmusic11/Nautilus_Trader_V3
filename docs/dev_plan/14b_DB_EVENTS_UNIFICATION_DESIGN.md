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
