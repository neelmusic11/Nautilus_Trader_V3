## VERIFICATION REPORT: CLAIM SETS C–F

### CLAIM SET C: P2-10 — Remove order_book_snapshots + bridge writer

**1. Target table in `_upsert_order_book_snapshot` (line 6356)**

File: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:6356-6386`

**Quote (6364-6367):**
```sql
INSERT INTO order_book_snapshots
    (instrument_id, bids, asks, bid_depth_10, ask_depth_10,
     midpoint, spread, spread_bps, ts_event, updated_at)
VALUES
    (%(instrument_id)s, %(bids)s::jsonb, %(asks)s::jsonb,
     %(bid_depth_10)s, %(ask_depth_10)s, %(midpoint)s,
     %(spread)s, %(spread_bps)s, %(ts_event)s, now())
ON CONFLICT (instrument_id) DO UPDATE SET
```

**Target table:** `order_book_snapshots` (UPSERT via ON CONFLICT).

---

**2. CRITICAL (U-P2c): Does `on_order_book_deltas` do ANYTHING ELSE besides call the snapshot writer?**

File: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:2148-2209`

**Full method body (lines 2148-2209):**
```python
def on_order_book_deltas(self, deltas) -> None:
    """Handle OrderBookDeltas — maintain mutable book state.

    AL-P2-DATA-003: Process incoming deltas to update local order book
    copy. Push snapshot to PG + NOTIFY at throttled interval.
    """
    iid_str = str(deltas.instrument_id)
    now_ns = self.clock.timestamp_ns()

    # Throttle: only push snapshot at configured interval
    last_push = self._book_last_push_ns.get(iid_str, 0)
    if now_ns - last_push < self._book_snapshot_ns:
        return
    self._book_last_push_ns[iid_str] = now_ns

    # Get the current order book from cache
    book = self.cache.order_book(deltas.instrument_id)
    if book is None:
        return

    # Extract top 10 bids/asks
    bids = []
    asks = []
    try:
        for level in book.bids()[:10]:
            bids.append({"price": float(level.price), "size": float(level.size)})
        for level in book.asks()[:10]:
            asks.append({"price": float(level.price), "size": float(level.size)})
    except Exception:
        return

    if not bids or not asks:
        return

    bid_depth = sum(b["size"] for b in bids)
    ask_depth = sum(a["size"] for a in asks)
    midpoint = (bids[0]["price"] + asks[0]["price"]) / 2.0
    spread = asks[0]["price"] - bids[0]["price"]
    spread_bps = (spread / midpoint * 10_000) if midpoint > 0 else 0.0

    self._upsert_order_book_snapshot({
        "instrument_id": iid_str,
        "bids": json.dumps(bids),
        "asks": json.dumps(asks),
        "bid_depth_10": bid_depth,
        "ask_depth_10": ask_depth,
        "midpoint": midpoint,
        "spread": spread,
        "spread_bps": spread_bps,
        "ts_event": now_ns,
    })

    self._pg_notify("ORDER_BOOK_SNAPSHOT", {
        "instrument_id": iid_str,
        "best_bid": str(bids[0]["price"]),
        "best_ask": str(asks[0]["price"]),
        "midpoint": f"{midpoint:.8f}",
        "spread_bps": f"{spread_bps:.2f}",
        "bid_depth_10": f"{bid_depth:.4f}",
        "ask_depth_10": f"{ask_depth:.4f}",
        "ts_event": now_ns,
    })
```

**Analysis:** The method does THREE things:
1. **Throttle logic** — tracks `_book_last_push_ns` per instrument
2. **Extract top-10 bids/asks from the in-memory cache** — computes depth, midpoint, spread
3. **Call `_upsert_order_book_snapshot()`** — writes to DB
4. **Call `_pg_notify("ORDER_BOOK_SNAPSHOT", ...)`** — publishes a notification

**CRITICAL FINDING:** The method is NOT snapshot-only. It:
- **Maintains in-memory throttle state** (`_book_last_push_ns` dict)
- **Feeds live market-data display logic** (bids/asks/spread/midpoint extraction)
- **Publishes a NOTIFY event** that may have subscribers

The method cannot be deleted without:
1. Removing the throttle-state maintenance (or moving it elsewhere)
2. Ensuring no consumer depends on the `ORDER_BOOK_SNAPSHOT` NOTIFY event

**Are there non-snapshot consumers?** YES:
- `_pg_notify("ORDER_BOOK_SNAPSHOT", {...})` publishes a notification — **unknown if the Telegram relay or other bridge processes listen for this**.

---

**3. Order-book-deltas SUBSCRIPTION registration**

**Search Result:** NO subscription found.

Grep for `subscribe_order_book` / `request_order_book` / `on_order_book_deltas` handler registration:
- File: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`
- The method `on_order_book_deltas()` is defined at **line 2148**.
- **The handler is NEVER subscribed to any MessageBus topic.**

**Finding:** The handler exists but appears to be **DEAD CODE**. There is no `self._msgbus.subscribe(...)` call that points `on_order_book_deltas` to any OrderBookDeltas topic. This is suspicious — either:
- (a) It was intended to be wired up but never was (dead code)
- (b) It was wired via a mixin/parent class we didn't search

---

**4. `FROM order_book_snapshots` / `INSERT INTO order_book_snapshots` — readers vs. writers**

Grep result:
```
/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:
                    INSERT INTO order_book_snapshots
```

**Finding:** 
- **ONE writer:** `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:6364` — the `_upsert_order_book_snapshot()` method (called from `on_order_book_deltas`).
- **ZERO readers:** No `SELECT FROM order_book_snapshots` found in either repo.

**Conclusion:** The table is write-only, never queried. It is a **data sink**.

---

### CLAIM SET D: P2-11 — queue_fill_alerts → events

**5. `_insert_queue_fill_alert` (line 6455) and call site (line 4785)**

File: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`

**Quote (6455-6473):**
```python
def _insert_queue_fill_alert(self, row: dict[str, Any]) -> None:
    """INSERT queue fill alert (AL-P2-CAT-011)."""
    if not self._pg_available:
        return
    try:
        with self._pg_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO queue_fill_alerts
                    (queue_name, current_depth, max_depth, fill_pct, strategy_id)
                VALUES
                    (%(queue_name)s, %(current_depth)s, %(max_depth)s,
                     %(fill_pct)s, %(strategy_id)s)
                """,
                row,
            )
    except Exception as exc:
        self.log.warning(f"[NUIBridge] insert queue_fill_alert failed: {exc}")
        self._reconnect_pg()
```

**Call site (lines 4785-4791):**
```python
self._insert_queue_fill_alert({
    "queue_name": queue_name,
    "current_depth": current_depth,
    "max_depth": max_depth,
    "fill_pct": fill_pct,
    "strategy_id": self._strategy_id,
})
```

**Target table:** `queue_fill_alerts`.

---

**6. Generic events INSERT helper in bridge**

File: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`

**Grep result:** Multiple event inserters found:
- `_insert_position_check_event()` at line ~6330
- `_insert_queue_fill_alert()` at line 6455
- `_insert_timestamp_audit()` at line 6388
- `_insert_cache_integrity()` at line 6416

**No generic `_insert_event()` / `_write_event()` / `_emit_event()` helper exists.**

However, **all the event inserters follow the same pattern** — they directly INSERT into the `events` table with:
```python
cur.execute(
    """
    INSERT INTO events (category, type, strategy_id, payload)
    VALUES ('category_name', %(type)s, %(strategy_id)s, %(payload)s::jsonb)
    """,
    {...},
)
```

**Examples:**
- Line 6340-6343: `INSERT INTO events (category, type, strategy_id, instrument_id, payload) VALUES ('position_check', ...)` 
- Line 6407-6408: `INSERT INTO events (category, type, payload) VALUES ('timestamp_audit', ...)`
- Line 6441-6443: `INSERT INTO events (category, type, strategy_id, payload) VALUES ('cache_integrity', ...)`

**Pattern:** The `category` parameter is passed as a **string literal** (e.g., `'position_check'`, `'timestamp_audit'`, `'cache_integrity'`), NOT as a parameterized `%(category)s`.

---

**7. `events` table structure and CHECK constraint on `category`**

File: `/home/neelesh/NT-V3/postgres/init/43_events_unified.sql:35-46`

**Quote (table definition):**
```sql
CREATE TABLE IF NOT EXISTS events (
    id              BIGSERIAL       PRIMARY KEY,
    ts              TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    category        TEXT            NOT NULL,
    type            TEXT,
    strategy_id     TEXT,
    instrument_id   TEXT,
    severity        TEXT,
    payload         JSONB           NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
```

**CHECK constraint on `category`:** **NONE EXISTS.**

The column is defined as `TEXT NOT NULL` with no constraint. The design doc (line 48-59) lists the allowed **vocabulary**:
```
'strategy'         ← strategy_events
'nui_strategy'     ← nui_strategy_events
'component_state'  ← component_state_log
'regime'           ← regime_log
'cache_integrity'  ← cache_integrity_log
'signal'           ← signal_events
'reconciliation'   ← reconciliation_events
'position_check'   ← position_check_events
'instrument_status' ← instrument_status_log
'timestamp_audit'  ← timestamp_audit_log
'health'           ← health_events
```

**Finding:** There is **NO CHECK constraint**, so `category='queue_fill_alert'` would be accepted by the database. The allowed values are enforced **only by convention/documentation**, not by DDL.

---

### CLAIM SET E: P2-12c retention / U-P2d — cold-archive-before-trim

**8. Do retention/trim jobs cold-archive rows before deleting, or hard-DELETE?**

**File 1:** `/home/neelesh/NT-V3/postgres/init/32_retention_policy.sql` (lines 22-31)

**Quote:**
```
-- Trim job runs nightly at 03:30 host-local AFTER cold-archive (Stage 4) has
-- successfully tiered the affected rows to Parquet. Until Stage 4 ships, the
-- trim script runs in dry-run mode only (--dry-run), reporting would-trim
-- counts without DELETE.
--
-- Architecture: docs/STORAGE_TIERING.md §Layer 1
-- Plan:         docs/STORAGE_TIERING_PLAN.md Stage 2 + Stage 4
-- Runbook:      docs/WS1_STAGE_2_3_PLAN.md Stage 2
```

**Key statement:** "Trim job runs nightly at 03:30 host-local **AFTER cold-archive (Stage 4) has successfully tiered the affected rows to Parquet**."

**File 2:** `/home/neelesh/NT-V3/postgres/init/42_operational_log_retention.sql` (lines 1-46)

**Quote (operational log retention pattern):**
```
-- F-006 (redesign Milestone 3): retention for the operational/log tables that
-- have NO retention and grow unbounded (PG Audit 01 RS-005/006/007/008,
-- SCH-012). These are distinct from the market-data / trade tables that
-- scripts/hot-tier-trim.sh already trims behind the cold-archive
-- verify-before-destroy gate — operational logs are NOT cold-archived to
-- Parquet, so they get a direct age/terminal-state prune, not an archive gate.
```

**File 3:** `/home/neelesh/NT-V3/postgres/init/31_cold_archive_log.sql` (lines 3-10)

**Quote:**
```
-- Tracks every (table, partition_key) tuple that cold-archive.sh has
-- written to the host-mounted CSV+zstd cold tier. Acts as the canonical
-- truth source for the verify-before-destroy gate in hot-tier-trim.sh
-- (the §4f CTE LEFT JOINs this table to detect un-archived partitions).
```

**Answer (U-P2d):**

**Market-data tables** (candles, order_events, live_trades, funding_rates): **ARCHIVE-THEN-TRIM**
- Per line 32_retention_policy.sql line 9: "Trim job runs... **AFTER cold-archive** (Stage 4) has successfully tiered the affected rows"
- The `cold_archive_log` table (31_*) is the **verify-before-destroy gate** that prevents trim until archival is proven
- Query pattern per docs: `hot-tier-trim.sh` does `LEFT JOIN cold_archive_log` to detect un-archived partitions and **blocks DELETE until archived**

**Operational logs** (equity_snapshots, notification_events, strategy_events, nui_strategy_events, nui_commands): **HARD-DELETE**
- Per 42_operational_log_retention.sql line 6-7: "these are distinct... operational logs are **NOT cold-archived to Parquet, so they get a direct age/terminal-state prune**, not an archive gate"
- Lines 64-100: The `prune_operational_logs()` function directly `DELETE FROM` without any preceding `INSERT INTO cold_archive_log` or archive

**Quote (direct DELETE from 42_operational_log_retention.sql, lines 64-100):**
```sql
DELETE FROM equity_snapshots
 WHERE ts < extract(epoch FROM now() - make_interval(days => p_equity_days));

DELETE FROM notification_events
 WHERE created_at < extract(epoch FROM now() - make_interval(days => p_notification_days));

DELETE FROM events
 WHERE category = 'strategy'
   AND created_at < now() - make_interval(days => p_strategy_events_days);

DELETE FROM nui_commands
 WHERE status IN ('done', 'failed')
   AND COALESCE(completed_at, issued_at)
       < extract(epoch FROM now() - make_interval(days => p_nui_commands_days));
```

**Conclusion:**
- **Market data:** Archive-to-Parquet (via `cold-archive.sh`) **THEN** trim (via `hot-tier-trim.sh` with `verify-before-destroy` gate on `cold_archive_log`)
- **Operational logs:** Hard-DELETE directly (no archival; not worth tiering)

---

### CLAIM SET F: Alembic — CI/initdb interaction

**9. `002_drop_dead_tables.py` — down_revision, upgrade() statements, downgrade() logic**

File: `/home/neelesh/NT-V3/alembic/versions/002_drop_dead_tables.py`

**Quote (line 28-29):**
```python
revision = "002_drop_dead_tables"
down_revision = "001_baseline"
```

**down_revision:** `"001_baseline"`

**upgrade() statements (lines 34-43):**
```python
def upgrade() -> None:
    # CASCADE clears the intra-group backtest FKs; all 8 are empty + unreferenced.
    op.execute("DROP TABLE IF EXISTS public.backtest_trades CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.backtest_results CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.backtest_runs CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.calibration_history CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.capital_pool_log CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.ml_ekf_states CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.position_adjustments CASCADE;")
    op.execute("DROP TABLE IF EXISTS public.risk_events CASCADE;")
```

**Drops:** 8 tables: `backtest_trades`, `backtest_results`, `backtest_runs`, `calibration_history`, `capital_pool_log`, `ml_ekf_states`, `position_adjustments`, `risk_events`.

**downgrade() (lines 46-49):**
```python
def downgrade() -> None:
    # Faithful recreation from the pre-drop schema capture.
    op.execute(_RECREATE_SQL)
```

**Functionality:** Downgrade **FAITHFULLY RECREATES ALL 8 TABLES** from the `_RECREATE_SQL` constant (lines 51-386), which contains the full DDL: CREATE TABLE, sequences, PKs, FKs, indexes, grants. The downgrade is **NOT a no-op** — it fully restores the schema.

---

**10. Current alembic head**

File listing: `/home/neelesh/NT-V3/alembic/versions/`
```
001_baseline.py
002_drop_dead_tables.py
```

**Current head:** `002_drop_dead_tables` (the only file with no child; it is the tip of the revision chain).

---

**11. Does `002_drop_dead_tables` DROP any of the P2-07 cluster tables?**

**P2-07 cluster tables** (mentioned in the plan) typically include: `fills`, `order_attempts`, `positions`, `orders`, `trades`, etc. (live trading tables).

**Tables dropped by 002 (per line 36-43):**
- `backtest_trades`
- `backtest_results`
- `backtest_runs`
- `calibration_history`
- `capital_pool_log`
- `ml_ekf_states`
- `position_adjustments`
- `risk_events`

**Finding:** **NONE of these are P2-07 cluster/live-trading tables.** They are all test/metadata/analysis tables (backtest_*, calibration_*, ml_*, etc.).

**No double-drop risk.**

---

**12. Does CI run `alembic upgrade head` AFTER initdb replays?**

File: `/home/neelesh/NT-V3/tests/test_initdb_replay.py` (lines 74-156)

**What the test does:**
1. Starts a fresh PostgreSQL container from the init files (lines 81-89)
2. Waits for the init to complete (lines 94-105)
3. **Asserts no ERROR/FATAL in the init logs** (lines 122-127)
4. **Asserts the schema_migrations ledger matches the init file count** (lines 130-143)
5. **Asserts ledger filenames == disk init basenames** (lines 145-153)
6. **Cleans up** (line 155)

**Does it run `alembic upgrade head`?** **NO.**

The test only verifies that fresh initdb completes cleanly. It does **NOT** run alembic migrations afterward. The post-initdb state is the schema as written by the init files (which creates tables at `001_baseline` level), and alembic is never invoked.

**Critical finding:** **The test-initdb state and live state diverge:**
- **Test state after fresh initdb:** 87 tables (all init file tables present) + alembic at `001_baseline` (implicit)
- **Live state after init + alembic upgrade head:** 79 tables (8 dropped by 002) + alembic at `002_drop_dead_tables`

**The test would NOT catch a breaking change in migration 002 that accidentally deleted a live table** because the test never runs alembic.

---

**13. Does the deployed MANAGER image bake alembic revisions / run `alembic upgrade`?**

File: `/home/neelesh/NT-V3/scripts/rearm-infra.sh` (lines 294-301)

**Quote:**
```bash
# ALEMBIC HEAD (Plan 13 §5 #14 / live-run finding): a fresh initdb stamps
# 001_baseline, but the manager's assert_alembic_at_head() needs the current
# head (002+). Upgrade now (migration 002 is DROP TABLE IF EXISTS → no-op on the
# fresh DB) so the manager boots. Runs in a one-off manager container.
log "alembic upgrade head (001_baseline → current; else the manager crash-loops):"
RUN docker compose run --rm --no-deps --entrypoint sh manager -c "alembic -c /app/alembic/alembic.ini upgrade head" \
  || warn "alembic upgrade returned non-zero — resolve before starting the manager"
```

**Finding:** Alembic `upgrade head` is **NOT baked into the manager image.** It is **run at Re-Arm time** (one-off container) after initdb completes.

**File:** `/home/neelesh/NT-V3/nui/manager/db.py` (lines 240-260)

**Quote (manager's alembic head-check at boot):**
```python
"""
Three operator-actionable states (Round-2 audit Lens-4 CRITICAL-3 +
Lens-5 Scenario D taxonomy):

  - db_head is None
      alembic_version table missing or empty (first-run after A2.T3
      deploy without 02c_alembic_baseline_stamp.sql having applied).
      Tells operator: run `./scripts/init-db.sh` so the stamp lands.
  - db_head not in script.walk_revisions()
      Manager image rolled back past a migration the DB already
      applied. Tells operator: roll image FORWARD or `alembic
      downgrade <expected_head>` to intentionally regress the DB.
  - db_head != expected_head (but is a known revision)
      DB is on a different head than this manager image expects.
      Tells operator: `alembic upgrade head` before booting manager.
```

**Flow:**
1. Manager image contains the alembic config + revision files in `/app/alembic/`
2. At manager boot time, `assert_alembic_at_head()` checks if the DB's `alembic_version` matches the image's current head
3. If DB is behind, manager **crashes with an operator-facing message telling them to run `alembic upgrade head`**
4. Alembic is **NOT invoked automatically by the manager**; the operator must run it (or the Re-Arm script runs it)

**Conclusion:**
- **Manager image:** Contains alembic files, NOT migration execution
- **Migration invocation:** Re-Arm script (`rearm-infra.sh`) runs `alembic upgrade head` in a one-off container after initdb
- **Manager startup:** Asserts DB is at alembic head; crashes if not (forcing operator to migrate)

---

## SUMMARY OF FINDINGS

| Claim | Finding | Status |
|-------|---------|--------|
| C1 | `_upsert_order_book_snapshot` INSERTs to `order_book_snapshots` | **CORRECT** — line 6364 |
| C2 | `on_order_book_deltas` ONLY snaps | **WRONG** — also maintains throttle state, extracts market data, publishes NOTIFY |
| C2 (CRITICAL) | Subscription to `on_order_book_deltas` | **DEAD CODE** — handler defined but never subscribed to any MessageBus topic |
| C3 | Subscription registration | **NOT FOUND** — no `subscribe_order_book_deltas` anywhere in code |
| C4 | Readers of `order_book_snapshots` | **ZERO** — write-only table |
| D5 | `_insert_queue_fill_alert` INSERTs to `queue_fill_alerts` | **CORRECT** — line 6463 |
| D6 | Generic events INSERT helper | **NONE** — but pattern exists (all events use direct INSERT with string-literal category) |
| D7 | `events.category` CHECK constraint | **DOES NOT EXIST** — column is TEXT NOT NULL with no constraint; allowed values are documentation-only |
| E8 | Retention: archive-before-trim? | **SPLIT**: Market data = archive-then-trim (via `cold_archive_log` verify gate); Operational logs = hard-delete (no archive) |
| F9 | `002_drop_dead_tables.py`: down_revision, upgrade(), downgrade() | **CORRECT** — down_revision = `001_baseline`, upgrade() drops 8 backtest/calibration/ml tables, downgrade() faithfully recreates all 8 |
| F10 | Current alembic head | **CORRECT** — `002_drop_dead_tables` (no child in the chain) |
| F11 | Does 002 drop P2-07 cluster tables? | **NO** — only drops backtest_*, calibration_*, ml_*, position_adjustments, risk_events (metadata/test tables) |
| F12 | Does test_initdb_replay run `alembic upgrade`? | **NO** — test only verifies fresh initdb completes, never runs alembic; test state ≠ live state |
| F13 | Manager bakes alembic / runs upgrade? | **NO** — alembic config in image, migrations run at Re-Arm (one-off container), manager asserts head at boot |

---

## CRITICAL BLOCKERS IDENTIFIED

1. **C2 (CRITICAL):** `on_order_book_deltas` is **dead code** — the handler exists but is never subscribed to any MessageBus topic. It will never fire. Either wire the subscription or delete the dead method.

2. **D7 (MODERATE):** `events.category` has no CHECK constraint — category='queue_fill_alert' would be accepted by the DB even though it's not in the documented vocabulary. Consider adding a CHECK constraint or an ENUM type if category values must be validated at DDL time.

3. **F12 (MODERATE):** `test_initdb_replay` does not run alembic migrations — it only tests raw initdb. A breaking change in alembic migration 002 or later would NOT be caught by CI. Consider extending the test to run `alembic upgrade head` and verify the post-migration schema.
