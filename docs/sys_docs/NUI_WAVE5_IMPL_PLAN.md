# NUI Wave 5 — Implementation Plan
**Date:** 2026-05-09
**Status (2026-05-10):** ✅ **ALL 44 DPs SHIPPED** (DP-11 deferred — self-heals on V1 decommission).

- Pass 1 (DP-01/38/39/40/41/42/43): commit `f9f5987`
- Pass 2 (DP-03/04/06/08/10/13/14/18/22/23/44/45): commit `290f098` (+ NameError fix `3986e17`)
- Pass 3 (DP-02/05/07/12/15/16/17/19/20/21/24-37): commit `694d054` (source) + `549e4bf` (Babel build) + `bda3750` (Playwright-caught wiring fix for DP-10/DP-30)
- Adversarial audit found 3 issues (plugged before commit `694d054`); Playwright runtime verification found 2 wiring regressions (fixed in `bda3750`)

**Note:** INT-AUDIT-002 was split into 3 DPs (DP-02 dialog, DP-13 cap_reset_halt, DP-14 atomic endpoint). INT-AUDIT-003/004/006 were missing from initial numbering; inserted as DP-17/18/19.
**Method:** Path A — lock all 42 designs first, then batch-build in one session.
**Source audit:** `docs/sys_docs/NUI_ADVERSARIAL_AUDIT_2026-05-09.md`
**Adversarial audit docs:** `docs/sys_docs/_audit/L-{1..8}-*.md`

---

## How to read this document

Each section covers one approved decision point. Every section is self-contained — a developer can implement it without reading any other document.

Fields per section:
- **Risk** — what breaks in production if this stays unfixed
- **Root cause** — the exact code line that is wrong and why
- **Approved design** — the chosen option with full rationale
- **Files and exact line changes** — copy-paste ready
- **Rollback** — how to undo if the change causes a regression
- **Test signal** — exactly how to verify it works
- **Dependencies** — items that must land first

---

## DP-01 · INT-AUDIT-001 — Audit log immutability

**Priority:** P0 — regulatory blocker (multi-operator NO-GO)

**Risk:**
The `nui_audit_log` table records every operator action (force-exits, halts, risk state changes). It is supposed to be tamper-proof. In practice, the manager's database role `nt_trading_ops` retains full UPDATE and DELETE rights. The reaper in `commands.py:157-181` actively UPDATEs audit rows during stale-command recovery. Any future bug, DB shell access, or credential compromise can silently rewrite the audit trail. MiFID II and equivalent regulations require storage-layer immutability, not just application-level discipline.

**Root cause:**
`postgres/init/27_manager_tables.sql:148`:
```sql
REVOKE UPDATE, DELETE ON nui_audit_log FROM strategy_user;
```
Only `strategy_user` is restricted. The manager's operational role `nt_trading_ops` was never revoked — it retains full mutation rights inherited from table ownership. The reaper at `commands.py:157-181` exploits this with two separate UPDATEs:
- Line 160: `SET result='pending'` (reset stale commands) — already has `AND (result IS NULL OR result!='done')` guard
- Line 179: `SET result='failed'` (max-retry exhaustion) — **missing** the guard

**Actual schema (confirmed):**
```sql
-- postgres/init/27_manager_tables.sql:123-134
CREATE TABLE IF NOT EXISTS nui_audit_log (
    id          BIGSERIAL PRIMARY KEY,
    ts          DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW()),
    source      TEXT NOT NULL,         -- NOT NULL, no default
    actor       TEXT,
    strategy_id TEXT,
    action      TEXT NOT NULL,
    payload     TEXT,                  -- TEXT, not JSONB
    result      TEXT NOT NULL DEFAULT 'pending',
    detail      TEXT,
    command_id  BIGINT
);
```
Column is `ts DOUBLE PRECISION` (Unix epoch float). Column `source` is `NOT NULL` with no default. Column `payload` is `TEXT`.

**Approved design:** Option C′ — reuse `nui_audit_log` (no new table). Three changes:
1. Schema: strip mutation rights from `nt_trading_ops`, transfer ownership to `postgres`.
2. Hash chain: `pgcrypto` SHA-256 BEFORE INSERT trigger chains every row to its predecessor.
3. Amendments: both reaper UPDATEs become amendment INSERTs. The `v_audit_log` view presents originals with their latest amendment overlaid.

**Files touched:**
- `postgres/init/35_audit_log_immutability.sql` — NEW file (migration)
- `nui/manager/commands.py:157-181` — both reaper UPDATEs → amendment INSERTs

---

### 35_audit_log_immutability.sql (full content)

Create as `postgres/init/35_audit_log_immutability.sql`. Runs after `27_manager_tables.sql` on fresh init. For existing deployments, run manually as `postgres` superuser.

```sql
BEGIN;

-- Step 1: pgcrypto (idempotent)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Step 2: Transfer ownership so nt_trading_ops cannot GRANT itself rights back
ALTER TABLE nui_audit_log OWNER TO postgres;

-- Step 3: Strip all rights from the manager's operational role
REVOKE ALL ON nui_audit_log FROM nt_trading_ops;

-- Step 4: Grant only INSERT + SELECT to the manager
GRANT INSERT, SELECT ON nui_audit_log TO nt_trading_ops;

-- Step 5: Explicit SELECT grant for backup_user
GRANT SELECT ON nui_audit_log TO backup_user;

-- Step 6: Amendment columns (idempotent)
ALTER TABLE nui_audit_log
  ADD COLUMN IF NOT EXISTS orig_id   BIGINT,
  ADD COLUMN IF NOT EXISTS row_hash  TEXT,
  ADD COLUMN IF NOT EXISTS prev_hash TEXT;

-- Step 7: Amendment integrity constraint
ALTER TABLE nui_audit_log
  ADD CONSTRAINT chk_amendment_has_orig
  CHECK (action != 'audit_amendment' OR orig_id IS NOT NULL);

-- Step 8: Index for amendment lookups
CREATE INDEX IF NOT EXISTS idx_audit_amendments
  ON nui_audit_log (orig_id)
  WHERE action = 'audit_amendment';

-- Step 9: Hash-chain trigger
--   'aaa_' prefix sorts before other BEFORE INSERT triggers alphabetically.
--   ts is DOUBLE PRECISION (Unix epoch float) — cast ::text for hashing.
--   payload is TEXT — included directly, no ::jsonb cast.
--   source is NOT NULL — included in hash for full-row coverage.
CREATE OR REPLACE FUNCTION compute_audit_hash() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE
  _prev TEXT;
BEGIN
  SELECT row_hash INTO _prev
    FROM nui_audit_log
   ORDER BY id DESC
   LIMIT 1;

  NEW.prev_hash := COALESCE(_prev, 'GENESIS');

  NEW.row_hash := encode(
    digest(
      COALESCE(NEW.prev_hash,         '') ||
      COALESCE(NEW.action,            '') ||
      COALESCE(NEW.strategy_id::text, '') ||
      COALESCE(NEW.payload,           '') ||
      COALESCE(NEW.result,            '') ||
      COALESCE(NEW.actor,             '') ||
      COALESCE(NEW.source,            '') ||
      COALESCE(NEW.ts::text,          ''),
      'sha256'
    ),
    'hex'
  );
  RETURN NEW;
END;
$$;

CREATE TRIGGER aaa_compute_audit_hash
  BEFORE INSERT ON nui_audit_log
  FOR EACH ROW EXECUTE FUNCTION compute_audit_hash();

-- Step 10: View — originals with latest amendment overlaid.
--   payload is TEXT: must cast ::jsonb to use ->> operator.
CREATE OR REPLACE VIEW v_audit_log AS
SELECT
  a.id,
  a.action,
  a.strategy_id,
  a.payload,
  COALESCE(amend.payload::jsonb->>'new_result', a.result) AS result,
  a.actor,
  a.source,
  a.ts,
  a.row_hash,
  a.prev_hash,
  amend.id   AS amendment_id,
  amend.ts   AS amended_at,
  amend.actor AS amended_by
FROM nui_audit_log a
LEFT JOIN LATERAL (
  SELECT id, payload, ts, actor
    FROM nui_audit_log
   WHERE action = 'audit_amendment' AND orig_id = a.id
   ORDER BY id DESC
   LIMIT 1
) amend ON true
WHERE a.action != 'audit_amendment';

COMMIT;
```

**Pre-migration checklist (run before applying):**
```sql
-- 1. No active manager transactions
SELECT pid, usename, state, query_start
  FROM pg_stat_activity
 WHERE usename = 'nt_trading_ops' AND state != 'idle';

-- 2. backup_user exists
SELECT rolname FROM pg_roles WHERE rolname = 'backup_user';

-- 3. No conflicting trigger
SELECT tgname FROM pg_trigger
 WHERE tgrelid = 'nui_audit_log'::regclass;
```

---

### commands.py — both reaper UPDATEs → amendment INSERTs

**Location:** `nui/manager/commands.py:157-181`

After the migration removes UPDATE rights from `nt_trading_ops`, both existing UPDATEs will raise `ERROR: permission denied for table nui_audit_log`.

**Path A — reset to pending (replaces lines 160-163):**
```python
# BEFORE:
db.execute(
    f"UPDATE nui_audit_log SET result='pending', detail='reaper_reset' "
    f"WHERE command_id IN ({qmarks}) AND (result IS NULL OR result!='done')",
    reset_ids,
)

# AFTER — amendment INSERT per matched row:
if reset_ids:
    qmarks_r = ",".join("?" * len(reset_ids))
    db.execute(
        f"INSERT INTO nui_audit_log"
        f" (action, strategy_id, payload, result, actor, source, ts, orig_id, command_id)"
        f" SELECT 'audit_amendment', strategy_id,"
        f" '{{\"new_result\":\"pending\",\"reason\":\"reaper_reset\"}}',"
        f" 'pending', 'system_reaper', 'system', EXTRACT(EPOCH FROM NOW()), id, command_id"
        f" FROM nui_audit_log"
        f" WHERE command_id IN ({qmarks_r})"
        f" AND (result IS NULL OR result != 'done')",
        reset_ids,
    )
```

**Path B — mark failed on max-retry (replaces lines 176-181, adds missing guard):**
```python
# BEFORE (missing AND result!='done' guard):
if failed_ids:
    qmarks = ",".join("?" * len(failed_ids))
    db.execute(
        f"UPDATE nui_audit_log SET result='failed', detail='max_retries_exceeded' "
        f"WHERE command_id IN ({qmarks})",
        failed_ids,
    )

# AFTER — amendment INSERT per matched row, guard added:
if failed_ids:
    qmarks_f = ",".join("?" * len(failed_ids))
    db.execute(
        f"INSERT INTO nui_audit_log"
        f" (action, strategy_id, payload, result, actor, source, ts, orig_id, command_id)"
        f" SELECT 'audit_amendment', strategy_id,"
        f" '{{\"new_result\":\"failed\",\"reason\":\"max_retries_exceeded\"}}',"
        f" 'failed', 'system_reaper', 'system', EXTRACT(EPOCH FROM NOW()), id, command_id"
        f" FROM nui_audit_log"
        f" WHERE command_id IN ({qmarks_f})"
        f" AND (result IS NULL OR result != 'done')",
        failed_ids,
    )
```

Both amendment INSERTs:
- Use INSERT…SELECT to inherit `strategy_id` and `id` from the original row (no extra lookup)
- Use `id` as `orig_id` — foreign key to the row being amended
- Supply `source = 'system'` — the `source` column is NOT NULL with no default
- Use `EXTRACT(EPOCH FROM NOW())` — `ts` is DOUBLE PRECISION, not TIMESTAMPTZ; `NOW()` would fail
- Use plain JSON string — `payload` is TEXT, no `::jsonb` cast on INSERT
- Apply `AND (result IS NULL OR result != 'done')` guard on both paths

Note: DP-19 (adding the guard to the `failed` path UPDATE) is superseded by Path B above. Both land together in Pass 1.

Update any code that reads `nui_audit_log.result` directly to use `v_audit_log` where amended values matter.

**Rollback:**
```sql
BEGIN;
REVOKE ALL ON nui_audit_log FROM nt_trading_ops;
GRANT ALL ON nui_audit_log TO nt_trading_ops;
ALTER TABLE nui_audit_log OWNER TO nt_trading_ops;
DROP TRIGGER IF EXISTS aaa_compute_audit_hash ON nui_audit_log;
DROP FUNCTION IF EXISTS compute_audit_hash();
DROP VIEW IF EXISTS v_audit_log;
DROP INDEX IF EXISTS idx_audit_amendments;
ALTER TABLE nui_audit_log DROP CONSTRAINT IF EXISTS chk_amendment_has_orig;
ALTER TABLE nui_audit_log DROP COLUMN IF EXISTS orig_id;
ALTER TABLE nui_audit_log DROP COLUMN IF EXISTS row_hash;
ALTER TABLE nui_audit_log DROP COLUMN IF EXISTS prev_hash;
COMMIT;
```

**Test signal:**
```sql
-- Must FAIL (permission denied for nt_trading_ops):
UPDATE nui_audit_log SET result='tampered' WHERE id=1;

-- Must SUCCEED (INSERT still works):
INSERT INTO nui_audit_log (action, strategy_id, payload, result, actor, source)
VALUES ('test', 'test', '{}', 'ok', 'test_user', 'system');

-- Chain integrity (all rows must return chain_ok=true):
WITH ordered AS (
  SELECT id, row_hash, prev_hash,
    LAG(row_hash) OVER (ORDER BY id) AS expected_prev
  FROM nui_audit_log ORDER BY id
)
SELECT id,
  CASE WHEN id = (SELECT MIN(id) FROM nui_audit_log)
       THEN prev_hash = 'GENESIS'
       ELSE prev_hash = expected_prev
  END AS chain_ok
FROM ordered;

-- Amendment visible in view:
SELECT id, result, amendment_id, amended_at FROM v_audit_log
WHERE command_id IS NOT NULL ORDER BY id DESC LIMIT 5;
```

**Dependencies:** Migration must run before manager restart. Both `commands.py` amendment INSERTs deploy after migration (`orig_id` column required). DP-19 is superseded by Path B above — both land in the same Pass 1 commit.
---

## DP-02 · INT-AUDIT-002 — Kill-switch Halt/Flat picker dialog

**Priority:** P0 — safety-critical

**Risk:**
Current kill-switch sends a halt+flat command to all strategies simultaneously via a client-side `Promise.all` fan-out in `nt_data.js:1105-1116`. There is no confirmation about *what kind* of kill is being executed. Operator under stress may want to halt new orders without closing existing positions (e.g. to let a winning trade run to TP) but the current UI provides no such option. Additionally, the `killArmed` state in `v3_app.jsx:2672-2674` only sets to `true` and never resets to `false` — the red "ARMED" badge persists forever after one trigger even if the operator dismisses the dialog.

**Root cause:**
- `v3_app.jsx:2672-2674`: `useEffect` only sets `killArmed = true`, has no cleanup/reset path
- `nt_data.js:1105-1116`: `NTBus.killSwitch()` always sends HALT + flat with no choice
- No server-side atomic kill endpoint (this is INT-AUDIT-006, a separate decision point)

**Approved design:**
Replace single "Kill switch" confirm button with a two-step flow:
1. Click kill-switch icon → picker modal appears (no action yet)
2. Picker shows two options with clear descriptions
3. Operator selects option + clicks Confirm → action dispatched
4. Cancel or Confirm → `killArmed` resets to `false`

**Files touched:**
- `nui/manager/static/v3/components/v3_app.jsx` — dialog render, `killArmed` useEffect
- `nui/manager/static/v3/data/nt_data.js` — `NTBus.killSwitch`, `NTBus.killSwitchFlat`

**Exact changes:**

**`v3_app.jsx` — dialog picker UI** (replace existing kill-switch confirm modal):
```jsx
{/* Kill-switch picker modal */}
{killArmed && (
  <div className="modal-backdrop">
    <div className="modal kill-picker">
      <div className="modal-title">Kill Switch — Select Action</div>
      <label className="kill-option">
        <input type="radio" name="ks" value="halt"
               checked={killMode === "halt"}
               onChange={() => setKillMode("halt")} />
        <span>
          <strong>Halt only</strong>
          <small>Stop all new orders. Open positions remain untouched.</small>
        </span>
      </label>
      <label className="kill-option">
        <input type="radio" name="ks" value="flat"
               checked={killMode === "flat"}
               onChange={() => setKillMode("flat")} />
        <span>
          <strong>Halt + Flat</strong>
          <small>Halt AND close all open positions to market immediately.</small>
        </span>
      </label>
      <div className="modal-actions">
        <button className="btn-secondary"
                onClick={() => { setKillArmed(false); setKillMode("halt"); }}>
          Cancel
        </button>
        <button className="btn-danger"
                onClick={() => {
                  if (killMode === "flat") NTBus.killSwitchFlat();
                  else NTBus.killSwitch();
                  setKillArmed(false);
                  setKillMode("halt");
                }}>
          Confirm ▶
        </button>
      </div>
    </div>
  </div>
)}
```

Add `const [killMode, setKillMode] = useState("halt");` to component state.

**`v3_app.jsx` — fix `killArmed` never-reset bug** (`v3_app.jsx:2672-2674`):
```jsx
// BEFORE:
useEffect(() => { if (someCondition) setKillArmed(true); }, [...]);

// AFTER: Add reset on dialog close — handled by Cancel and Confirm buttons above.
// Remove any useEffect that sets killArmed=true without a corresponding false path.
```

**`nt_data.js`** — keep both `NTBus.killSwitch()` (halt only) and `NTBus.killSwitchFlat()` (halt + flat) exactly as-is. The dialog selection drives which is called. No changes to these functions needed for this decision point.

**Rollback:** Revert `v3_app.jsx` to previous commit. The backend is unchanged so rollback is frontend-only.

**Test signal:**
1. Click kill-switch icon → picker modal appears, no action dispatched yet
2. Select "Halt only" → Confirm → only HALT command sent to all strategies, positions untouched
3. Select "Halt + Flat" → Confirm → HALT + flat market orders sent
4. Click Cancel → `killArmed` resets to false, red badge disappears
5. Trigger kill-switch → Confirm → trigger again → picker shows again (badge properly armed/unarmed)

**Dependencies:** None.

---

## DP-03 · INT-AUDIT-005 — Two-queue SSE architecture

**Priority:** P0 — safety-critical (kill-switch acks silently dropped)

**Risk:**
Every SSE subscriber has a single `asyncio.Queue(maxsize=200)`. `_broadcast_sse` calls `put_nowait` — if the queue is full, the event is silently dropped and a counter is incremented. During a fetchAllData firehose burst (45+ HTTP responses landing within 2-3 seconds, each triggering SSE events), the queue fills. The first event to be dropped could be `kill_switch_ack` — the operator clicks Kill, sees no confirmation, and has no idea if the command landed.

**Root cause:**
`manager.py:235-288` — single queue, `put_nowait` on full = silent drop, no priority routing.

**Approved design:**
Two queues per subscriber:
- **Critical queue:** 50 slots. Events: `kill_switch_ack`, `force_exit_ack`, `halt_ack`, `risk_state`, `recon_alert`. Never silently dropped — on full, log ERROR and block briefly (these are infrequent; full critical queue = genuine bug).
- **Bulk queue:** 500 slots. All other events. On full: drop-**oldest** (not drop-newest) so the consumer always gets the most recent state.

`sse_generator` drains critical first (1ms timeout), then bulk.

**Files touched:**
- `nui/manager/manager.py` — `_sse_queues` type, `_broadcast_sse`, `sse_generator`

**Exact changes:**

```python
# Module level — change type:
# BEFORE:
_sse_queues: list[asyncio.Queue] = []

# AFTER:
_sse_queues: list[tuple[asyncio.Queue, asyncio.Queue]] = []
# Each entry is (critical_q, bulk_q)

CRITICAL_SSE_EVENTS = frozenset({
    "kill_switch_ack", "force_exit_ack", "halt_ack",
    "risk_state", "recon_alert",
})
```

`_broadcast_sse` inner `_put` coroutine (runs on event loop):
```python
def _put(msg):
    for (crit_q, bulk_q) in list(_sse_queues):
        if msg.get("type") in CRITICAL_SSE_EVENTS:
            try:
                crit_q.put_nowait(msg)
                _sse_metrics["broadcasts_total"] += 1
            except asyncio.QueueFull:
                log.error(f"[SSE] CRITICAL queue full — event {msg.get('type')} may be lost")
                _sse_metrics["queue_drops_total"] += 1
        else:
            try:
                bulk_q.put_nowait(msg)
                _sse_metrics["broadcasts_total"] += 1
            except asyncio.QueueFull:
                # Drop-oldest: remove front, append new
                try:
                    bulk_q.get_nowait()
                    _sse_metrics["queue_drops_total"] += 1
                except asyncio.QueueEmpty:
                    pass
                try:
                    bulk_q.put_nowait(msg)
                except asyncio.QueueFull:
                    pass
```

`sse_generator` — create two queues per subscriber, drain critical first:
```python
async def sse_generator(request, strategy_filter=None):
    crit_q = asyncio.Queue(maxsize=50)
    bulk_q = asyncio.Queue(maxsize=500)
    with _sse_lock:
        _sse_queues.append((crit_q, bulk_q))
    try:
        while True:
            if await request.is_disconnected():
                break
            msg = None
            # Drain critical first (1ms window)
            try:
                msg = crit_q.get_nowait()
            except asyncio.QueueEmpty:
                pass
            if msg is None:
                try:
                    msg = await asyncio.wait_for(bulk_q.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    # Try critical once more before keepalive
                    try:
                        msg = crit_q.get_nowait()
                    except asyncio.QueueEmpty:
                        yield ": keepalive\n\n"
                        continue
            if msg is None:
                yield ": keepalive\n\n"
                continue
            # Strategy filter (existing logic unchanged)
            if strategy_filter:
                payload = msg.get("payload", {})
                sid = payload.get("strategy_id") or payload.get("id")
                if sid and sid != strategy_filter:
                    continue
            event_type = str(msg.get("type") or "message")
            data_obj = msg.get("payload", msg)
            yield f"event: {event_type}\ndata: {json.dumps(data_obj)}\n\n"
    finally:
        with _sse_lock:
            _sse_queues[:] = [(c, b) for (c, b) in _sse_queues
                               if c is not crit_q]
```

Update `_sse_metrics` subscriber_dropped_total logic and the admin SSE metrics endpoint to sum across both queues.

**Rollback:** Revert manager.py to previous commit. SSE is stateless — no data migration needed.

**Test signal:**
1. Open browser → fire 600 rapid non-critical SSE events → verify `kill_switch_ack` still received in browser EventSource
2. Check `GET /api/v1/admin/sse_metrics` — `queue_drops_total` increases for bulk, stays 0 for critical under normal load
3. Verify keepalive still fires (`:keepalive` in event stream) when no events for 20s

**Dependencies:** Must land after DP-06 (INT-AUDIT-013 healthz) if both touch `manager.py` in the same session, to avoid merge conflicts on the SSE section.

---

## DP-04 · INT-AUDIT-014 — Force-exit market-only

**Priority:** P0 — financial correctness / false promise

**Risk:**
The force-exit dialog displays the hint: *"Post-only limit. If not filled in 30s, strategy escalates to market."* This is a lie. The manager sends `{ordertype: "limit"}` to the strategy with no timeout, no escalation trigger, and no server-side reaper. The limit order sits open indefinitely. Under volatile conditions (wide spread, thin book), a forced-exit limit order may never fill while the operator believes the position is being closed.

Price-chase (limit → chase → market with slippage buffer) is deferred to the next development run as a separate feature.

**Root cause:**
`v3_app.jsx:1364-1365` — dialog hint text is aspirational copy never backed by implementation.
`manager.py:1238-1357` — `force_exit` passes `ordertype` through to strategy with no validation or timeout logic.

**Approved design:** Option B — market-only force-exit. Remove the limit radio button. Update dialog hint. Backend rejects `ordertype='limit'` with HTTP 422 as a hard guard.

**Files touched:**
- `nui/manager/static/v3/components/v3_app.jsx:1364-1365` — dialog hint text + radio
- `nui/manager/manager.py:1238-1260` — validation guard

**Exact changes:**

`v3_app.jsx` force-exit dialog — remove limit radio, update hint:
```jsx
{/* BEFORE: order type radio with limit option */}
{/* AFTER: remove radio entirely, show only: */}
<div className="exit-hint">
  Market order — executes immediately at best available price.
  For graceful partial close, use <em>Reduce → 100%</em>.
</div>
```

`manager.py` `force_exit` endpoint, add early validation (after body parsing, before strategy lookup):
```python
order_type = (body.get("ordertype") or "market").lower()
if order_type == "limit":
    raise HTTPException(
        status_code=422,
        detail="limit ordertype not supported for force-exit; use market"
    )
```

**Rollback:** Revert `v3_app.jsx` and remove the 422 guard from `manager.py`.

**Test signal:**
1. Force-exit dialog shows only "Market order" description — no radio buttons
2. `POST /api/v1/strategies/{sid}/forceexit` with `{"ordertype":"limit"}` → HTTP 422
3. `POST /api/v1/strategies/{sid}/forceexit` with `{"ordertype":"market"}` → passes through, order submitted

**Dependencies:** None.

---

## DP-05 · INT-AUDIT-012 — Freshness indicator hides dead pipeline on clock skew

**Priority:** P1 — operational visibility

**Risk:**
Each open position shows a colored dot indicating how stale its last price tick is. The staleness age is computed as `Math.max(0, Date.now() - lastPriceTs)`. If the backend's clock is ahead of the browser (clock drift, timezone bug, NTP lag), `Date.now() - lastPriceTs` is negative, and `Math.max(0, negative) = 0` → the position shows as perfectly fresh (green dot, age = 0 seconds) even when the price feed pipeline is dead. Under this failure mode, the health card shows "All fresh" while no market data is flowing.

**Root cause:**
`nt_data.js:702`:
```javascript
var staleSecs = lastPriceMs != null ? Math.max(0, (Date.now() - lastPriceMs) / 1000) : null;
```

**Approved design:** Option B — ±5 second tolerance for normal NTP/network clock jitter. Timestamps up to 5 seconds in the future → treat as fresh (age clamped to 0). Timestamps more than 5 seconds in the future → treat as suspect → `staleSecs = null` → grey stale dot.

**Files touched:**
- `nui/manager/static/v3/data/nt_data.js:702`

**Exact change (2 lines replacing 1):**

```javascript
// BEFORE (line 702):
var staleSecs = lastPriceMs != null ? Math.max(0, (Date.now() - lastPriceMs) / 1000) : null;

// AFTER:
var ageSecs   = lastPriceMs != null ? (Date.now() - lastPriceMs) / 1000 : null;
var staleSecs = (ageSecs == null || ageSecs < -5) ? null : Math.max(0, ageSecs);
// ageSecs < -5 means timestamp is >5s in the future → suspect → null (grey dot)
```

**Rollback:** Revert to original one-liner. No state impact.

**Test signal:**
1. In browser console: `window.NTStore.positions[0].staleSecs` shows realistic positive value in normal operation
2. Manually set `last_price_ts` to 3s in the future → `staleSecs = 0` (within tolerance, green dot)
3. Manually set `last_price_ts` to 10s in the future → `staleSecs = null` (grey dot, counted as stale)
4. Health card stale count increases for positions with future timestamps > 5s

**Dependencies:** None. Two-line change in isolation.

---

## DP-06 · INT-AUDIT-013 — Real Docker HEALTHCHECK via broadcaster timestamp

**Priority:** P1 — operational visibility / incident detection

**Risk:**
Docker reports the manager container as "healthy" at all times because the HEALTHCHECK hits `/api/v1/ping` which always returns `{"status":"pong"}` — no database check, no data-pipeline check. When PostgreSQL goes down, every API call fails and the dashboard goes dark, but `docker ps` shows green. The 2026-05-09 incident (obs #7955: "PostgreSQL subscribers in error state") would have had no automated visibility.

**Root cause:**
`nui/manager/Dockerfile:72-73` — HEALTHCHECK hits `/api/v1/ping` (unconditional 200).
`manager.py:717-719` — `/api/v1/ping` has no subsystem probes.

**Approved design:** Option C'' — expose the broadcaster's success timestamp as the health signal. `_db_change_broadcaster` already polls PG every 2 seconds to serve trade/log/equity SSE events. When it succeeds, PG is reachable and the data path is live. A module-level float `_last_pg_poll_ok_ts` is updated on each successful poll iteration. The new `/api/v1/healthz` (no auth) reads this float — zero I/O. Returns HTTP 200 if age < 30s, HTTP 503 if stale. Dockerfile updated to hit `/healthz`.

**Critical implementation constraints:**
1. `global _last_pg_poll_ok_ts` MUST be added to the existing `global` line in `_db_change_broadcaster`. Without this, Python creates a local variable, the module float never updates, healthz always returns 503.
2. Timestamp MUST be updated as the **last line inside** `with get_db() as conn:` — ensures it's only updated when ALL PG operations in that iteration succeeded (not just when the connection was opened).
3. `--start-period=30s` in Dockerfile — broadcaster needs one full 2s cycle to succeed before Docker starts scoring.

**Files touched:**
- `nui/manager/manager.py` — module global, `_db_change_broadcaster`, new `/api/v1/healthz` endpoint
- `nui/manager/Dockerfile:72-73`

**Exact changes:**

`manager.py` — module level globals section (near line 200, after `_pg_conn = None`):
```python
_last_pg_poll_ok_ts: float = 0.0  # updated by _db_change_broadcaster on each successful full poll
```

`manager.py` — `_db_change_broadcaster` function, line ~347:
```python
# BEFORE:
global _last_trade_id, _last_log_id, _last_equity_id

# AFTER (add _last_pg_poll_ok_ts):
global _last_trade_id, _last_log_id, _last_equity_id, _last_pg_poll_ok_ts
```

`manager.py` — `_db_change_broadcaster`, inside `with get_db() as conn:` block, as absolute last line before the `except`:
```python
        # All PG operations in this tick succeeded — advance health timestamp
        _last_pg_poll_ok_ts = time.time()
```

Full broadcaster structure for clarity:
```python
def _db_change_broadcaster():
    global _last_trade_id, _last_log_id, _last_equity_id, _last_pg_poll_ok_ts
    _initialized = False
    while True:
        try:
            with get_db() as conn:
                if not _initialized:
                    _last_trade_id  = pg_trades.max_trade_id()
                    row = conn.execute("SELECT MAX(id) FROM nui_logs").fetchone()
                    _last_log_id    = int(row[0] or 0) if row else 0
                    row = conn.execute("SELECT MAX(id) FROM equity_snapshots").fetchone()
                    _last_equity_id = int(row[0] or 0) if row else 0
                    _initialized = True
                # ... all existing polling code unchanged ...
                _last_pg_poll_ok_ts = time.time()  # ← NEW: last line in with block
        except Exception as e:
            log.error(f"DB broadcaster error: {e}")
            _initialized = False
        time.sleep(2)
```

`manager.py` — new endpoint (add after `/api/v1/health` endpoint, around line 740):
```python
@app.get("/api/v1/healthz")
def healthz():
    """No-auth liveness + readiness probe. Used by Docker HEALTHCHECK.
    Returns 200 only when _db_change_broadcaster successfully polled PG
    within the last 30 seconds. Returns 503 when PG is unreachable or
    the broadcaster has stalled.
    """
    age = time.time() - _last_pg_poll_ok_ts
    if age >= 30:
        raise HTTPException(
            status_code=503,
            detail={"ok": False, "pg_poll_age_s": round(age, 1)},
        )
    return {"ok": True, "pg_poll_age_s": round(age, 1)}
```

`nui/manager/Dockerfile:72-73`:
```dockerfile
# BEFORE:
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
  CMD curl -f http://localhost:8095/api/v1/ping || exit 1

# AFTER:
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -sf http://localhost:8095/api/v1/healthz || exit 1
```

**Rollback:** Revert the two Dockerfile lines to `/api/v1/ping`. Remove the module float, global declaration addition, timestamp update line, and endpoint. No state impact — float is in-process only.

**Test signal:**
```bash
# Normal operation:
curl -sf http://localhost:8095/api/v1/healthz
# → {"ok":true,"pg_poll_age_s":1.4}

# Simulate PG outage (stop PG container):
docker stop nt-v3-postgres-1
# Wait 35 seconds:
curl -sf http://localhost:8095/api/v1/healthz
# → HTTP 503 {"ok":false,"pg_poll_age_s":35.2}

# Docker health status (after 3 retries × 30s = 90s):
docker inspect <manager-container> | python3 -c "import sys,json; d=json.load(sys.stdin); print(d[0]['State']['Health']['Status'])"
# → "unhealthy"
```

**Dependencies:** None. Must be implemented before DP-03 if both are in the same session (both touch `manager.py`).

---

## DP-07 · INT-AUDIT-007 — aggPnlToday / aggPnl7d headline KPIs always $0

**Priority:** P0 — financial correctness

**Risk:**
The two largest KPI cards on the dashboard — "PnL today" and "PnL 7d" — always show $0. This means the operator cannot trust the dashboard to answer "how am I doing today?" The real values are fetched and stored per-strategy (correctly) but never aggregated into the summary object that the KPI cards read from.

**Root cause:**
`nt_data.js:1521-1524` — `_applyPortfolio()` builds `NTStore.summary` with `aggPnlToday: 0, aggPnl7d: 0` hardcoded. The per-strategy `/profit` fetches run later and populate `s.pnlToday`, `s.pnl7d` on each strategy object — but the summary is never recomputed afterward.

**Approved design:** In the final `.then()` callback after `Promise.allSettled(perStratJobs)` resolves, sum `s.pnlToday` and `s.pnl7d` from the now-hydrated strategy array into `NTStore.summary`.

**Files touched:**
- `nui/manager/static/v3/data/nt_data.js` — final `.then()` block (around line 2109)

**Exact change** — add at the very top of the `.then(function () { ... })` block after `return Promise.allSettled(perStratJobs);`:
```javascript
// Recompute summary PnL — per-strategy /profit fetches have now settled
var _sum = window.NTStore.summary || {};
_sum.aggPnlToday = (window.NTStore.strategies || [])
  .reduce(function (a, x) { return a + (x.pnlToday || 0); }, 0);
_sum.aggPnl7d = (window.NTStore.strategies || [])
  .reduce(function (a, x) { return a + (x.pnl7d || 0); }, 0);
window.NTStore.summary = _sum;
```

**Rollback:** Remove the 6 lines. KPI cards revert to $0 display. No state or API impact.

**Test signal:**
1. Open dashboard → "PnL today" KPI card shows non-zero value matching the sum of `/profit` `profit_today` values across all strategies
2. "PnL 7d" KPI card shows non-zero value
3. Values update correctly on next 30s fetchAllData cycle
4. Values survive a page refresh (re-fetched from backend on each load)

**Dependencies:** DP-08 must land first or simultaneously. DP-08 ensures `s.pnlToday` is actually populated by the `/profit` `.then()` handler — without DP-08, `s.pnlToday` remains 0 (read from wrong endpoint), and this aggregation would still sum zeros.

---

## DP-08 · INT-AUDIT-008 — Sharpe / Calmar always 0, fetched from wrong endpoint

**Priority:** P0 — financial correctness

**Risk:**
Strategy table and Performance tab show Sharpe = 0 and Calmar = 0 for every strategy. These are the primary risk-adjusted return metrics. Operators cannot evaluate strategy quality from the dashboard and may make capital allocation decisions with wrong data.

**Root cause:**
`nt_data.js:1939-1950` — frontend fetches `/api/v1/strategies/{sid}/stats` expecting `sharpe`, `max_drawdown`, `calmar`. But `/stats` actually returns `{"exit_reasons": [...]}` — none of those fields exist in its response. All three resolve to `undefined` → `_num(undefined)` → 0.

The correct endpoint is `/profit` which already computes and returns `sharpe` (annualized from monthly returns × √12). `calmar` and `max_drawdown` are not yet in the `/profit` response but all required data (`max_dd`, `_monthly_rets`) is already computed as local variables in that function.

Additionally: `exit_reasons` from `/stats` are consumed **nowhere** in the UI (confirmed by `grep`). The `/stats` perStratJob is dead weight: 1 wasted HTTP call per strategy per 30s cycle.

**Approved design:**
- **Backend:** Add `calmar` and `max_drawdown` alias to `/profit` endpoint response, computed from existing local variables.
- **Frontend:** Read `s.sharpe`, `s.mdd`, `s.calmar` inside the existing `/profit` `.then()` handler. Remove the `/stats` perStratJob entirely.

**Files touched:**
- `nui/manager/manager.py:1565-1590` — `/profit` endpoint return dict
- `nui/manager/static/v3/data/nt_data.js:1929-1935` — `/profit` `.then()` handler (add 3 reads)
- `nui/manager/static/v3/data/nt_data.js:1939-1950` — `/stats` perStratJob (delete entire block)

**Exact changes:**

`manager.py` `/profit` endpoint — add before `return` statement (after `sharpe` is computed, all local variables available):
```python
# Calmar ratio = annualised return / |max drawdown|
# _monthly_rets and max_dd are already computed above
_ann_ret = statistics.mean(_monthly_rets) * 12 if _monthly_rets else 0.0
calmar   = round(_ann_ret / abs(max_dd), 3) if max_dd < 0 else 0.0
```

Add to `return` dict:
```python
return {
    # ... all existing fields ...
    "sharpe":       round(sharpe, 3),   # already present
    "max_drawdown": round(max_dd, 2),   # ADD: alias — frontend reads p.max_drawdown
    "calmar":       calmar,             # ADD: new field
}
```

`nt_data.js` — in the `/profit` `.then()` handler (line ~1929), add after existing reads:
```javascript
.then(function (p) {
  var s = (window.NTStore.strategies || []).find(function (x) { return x.id === sid; });
  if (!s) return;
  s.pnlToday         = _num(p.profit_today) || _num(p.pnl_today) || 0;
  s.pnlTodayPct      = _num(p.profit_today_pct) || 0;
  s.pnlRealisedToday = _num(p.profit_today_realized) || 0;
  s.pnl7d            = _num(p.profit_7d) || _num(p.pnl_7d) || 0;
  s.pnl7dPct         = _num(p.profit_7d_pct) || 0;
  s.pnlMtd           = _num(p.profit_mtd) || _num(p.pnl_mtd) || 0;
  s.trades           = _num(p.trade_count) || _num(p.total_trades) || 0;
  // ADD: read sharpe/mdd/calmar from /profit (correct endpoint)
  s.sharpe           = _num(p.sharpe) || 0;
  s.mdd              = _num(p.max_drawdown) || 0;
  s.calmar           = _num(p.calmar) || 0;
})
```

`nt_data.js` — **DELETE** the entire `/stats` perStratJob block:
```javascript
// DELETE THIS ENTIRE BLOCK (lines ~1939-1950):
perStratJobs.push(
  apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/stats")
    .then(function (r) { return r.json(); })
    .then(function (p) {
      var s = (window.NTStore.strategies || []).find(function (x) { return x.id === sid; });
      if (!s) return;
      s.sharpe = _num(p.sharpe) || 0;
      s.mdd    = _num(p.max_drawdown) || _num(p.mdd) || s.mdd || 0;
      s.calmar = _num(p.calmar) || 0;
    })
    .catch(function () {})
);
```

**Rollback:** Revert `manager.py` (remove calmar/max_drawdown from return dict). Revert `nt_data.js` (remove 3 reads from `/profit` `.then()`, restore `/stats` perStratJob). No state impact.

**Test signal:**
1. Strategy table "Sharpe" column shows non-zero values matching `GET /api/v1/strategies/{sid}/profit` → `sharpe` field
2. "Calmar" column shows non-zero values for strategies with a max drawdown
3. Network tab in browser: no `/stats` requests appear during fetchAllData cycle
4. `GET /api/v1/strategies/{sid}/profit` response now includes `max_drawdown` and `calmar` fields
5. 4 fewer HTTP calls per 30s cycle (1 eliminated per strategy × 4 strategies)

**Dependencies:** None for backend change. DP-07 depends on this (DP-07 sums `s.pnlToday` which is populated in this same `/profit` `.then()` handler).

---

## DP-09 · INT-AUDIT-009 — FIFO realized PnL ignores exchange fees

**Priority:** P0 — financial correctness

**Risk:**
Every strategy's "Realized PnL" card and the aggregated PnL headline understate losses because trading fees are never subtracted. A strategy that executes 100 round-trips at 0.05% taker fee per side can accumulate several hundred dollars of fee drag that is invisible in the dashboard. Operators using the realized PnL figure to evaluate strategy performance or capital allocation are working with inflated numbers.

**Root cause — two independent gaps:**

1. `pg_endpoints.py:450-478` — `_fetch_realized_pnl_30d` fallback CASE: when `pnl_usdt IS NULL` (always — no bridge actor write path exists yet), falls through to `(exit_price - entry_price) * qty * sign - COALESCE(fee_usdt, 0)`. But `fee_usdt` is also NULL for all strategy closes, so `COALESCE(fee_usdt, 0) = 0` — fees are never subtracted.

2. The fills-based primary path (`SELECT id, symbol, side, fill_price, fill_qty, fill_ts FROM fills ...`) always returns zero rows because `fills` is a dead table — zero `INSERT INTO fills` statements exist anywhere in the codebase. `_compute_realized_pnl_from_fills` always returns 0.0; the fallback runs on every call.

**Confirmed dead code:** `RECONCILIATION_PLAN.md:241` ("fills table is empty across every strategy — true") and `RECONCILIATION_ARCHITECTURE.md:526` ("fills, position_snapshots, position_check_events, reconciliation_events — all empty, all dead"). A fills-based fix has zero effect in production.

**Approved design:** Write NT core's fee-netted `Position.realized_pnl` to `live_trades.pnl_usdt` and commission sum to `live_trades.fee_usdt` in the bridge actor's `PositionClosed` handler. No fills dependency.

**NT core guarantee (verified source):**

- `model/position.pyx:897-918`: `_handle_buy_order_fill` and `_handle_sell_order_fill` both start with `realized_pnl = -fill.commission.as_f64_c()` then add `_calculate_pnl(avg_px_open, last_px, last_qty)`. Commission is deducted before price-spread PnL is added — `Position.realized_pnl` is always fee-netted.
- `model/events/position.pyx:916`: `PositionClosed.create_c()` sets `realized_pnl=position.realized_pnl` verbatim — the event carries the fee-netted value.

**Why this fixes the dashboard without touching pg_endpoints.py:** `_fetch_realized_pnl_30d` at `pg_endpoints.py:454` already has `WHEN pnl_usdt IS NOT NULL THEN pnl_usdt` as the first CASE branch. Once the bridge actor writes `pnl_usdt`, that branch activates and the correct NT core value is served. No changes needed to `pg_endpoints.py` or `db.py`.

**Files touched:**

- `strategies/shared/nui_bridge_actor.py` (Nautilus_Strategies repo) — `_update_live_trade_close_fields`: add `pnl_usdt` + `fee_usdt` to UPDATE SET

**Exact changes:**

`nui_bridge_actor.py` — `_update_live_trade_close_fields` (~line 5082, after the `commissions_json` block, before the `try:`):

```python
# BEFORE (no pnl_usdt or fee_usdt extraction):
        try:
            with self._pg_conn.cursor() as cur:

# AFTER — extract fee_usdt from commissions JSONB; read realized_pnl from event:
        fee_usdt_val = None
        if commissions_json:
            comm_dict = json.loads(commissions_json)
            fee_usdt_val = (
                comm_dict.get("USDT")
                or comm_dict.get("USDT.P")
                or next(iter(comm_dict.values()), None)
            )

        pnl_usdt_val = (
            float(event.realized_pnl.as_double())
            if event.realized_pnl is not None
            else None
        )

        try:
            with self._pg_conn.cursor() as cur:
```

In the UPDATE SET clause (add two lines after `closing_order_id`):

```sql
-- BEFORE:
SET peak_qty         = %(peak_qty)s,
    duration_ns      = %(duration_ns)s,
    avg_px_close     = %(avg_px_close)s,
    realized_return  = %(realized_return)s,
    commissions      = %(commissions)s::jsonb,
    pnl_currency     = %(pnl_currency)s,
    closing_order_id = %(closing_order_id)s
WHERE nt_position_id = %(nt_position_id)s

-- AFTER — add pnl_usdt and fee_usdt:
SET peak_qty         = %(peak_qty)s,
    duration_ns      = %(duration_ns)s,
    avg_px_close     = %(avg_px_close)s,
    realized_return  = %(realized_return)s,
    commissions      = %(commissions)s::jsonb,
    pnl_currency     = %(pnl_currency)s,
    closing_order_id = %(closing_order_id)s,
    pnl_usdt         = %(pnl_usdt)s,
    fee_usdt         = %(fee_usdt)s
WHERE nt_position_id = %(nt_position_id)s
```

In the params dict (add two keys at the end):

```python
# BEFORE:
    {
        "nt_position_id": str(event.position_id),
        ...
        "pnl_currency": str(event.currency) if event.currency else "USDT",
        "closing_order_id": closing_oid,
    },

# AFTER:
    {
        "nt_position_id": str(event.position_id),
        ...
        "pnl_currency": str(event.currency) if event.currency else "USDT",
        "closing_order_id": closing_oid,
        "pnl_usdt": pnl_usdt_val,
        "fee_usdt": fee_usdt_val,
    },
```

**Rollback:** Remove the `pnl_usdt_val`/`fee_usdt_val` extraction block, the two SET columns, and their param keys. Both columns revert to NULL; dashboard falls back to gross calculation.

**Test signal:**
```bash
# 1. After bridge actor container rebuild, trigger a close or wait for next position close.

# 2. Verify pnl_usdt and fee_usdt are written:
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT id, pnl_usdt, fee_usdt, commissions FROM live_trades WHERE status='closed' ORDER BY id DESC LIMIT 5;"
# pnl_usdt must be non-NULL (NT core fee-netted value)
# fee_usdt must match (commissions->>'USDT')::FLOAT

# 3. Dashboard PnL is now fee-deducted (lower than pre-fix):
curl -sf http://localhost:8095/api/v1/strategies/<sid>/profit | python3 -c \
  "import sys,json; p=json.load(sys.stdin); print('realized_30d:', p.get('realized_30d'))"

# 4. fee_usdt matches commissions JSONB:
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT id, fee_usdt, (commissions->>'USDT')::FLOAT AS comm_usdt
   FROM live_trades WHERE status='closed' AND commissions IS NOT NULL
   ORDER BY id DESC LIMIT 5;"
# fee_usdt must equal comm_usdt for each row
```

**Dependencies:** Bridge actor deploy (Nautilus_Strategies commit + strategy container rebuild) must land before manager changes that read `pnl_usdt`. DP-25 depends on this landing first.

---

## DP-10 · INT-AUDIT-010 — Equity curve x-axis off by ~30×; needs range-based bucketing

**Priority:** P0 — financial correctness / operator trust

**Risk:**
The equity chart shows the last 500 raw snapshots (one per 30 minutes) on an x-axis that labels them as daily or weekly data. When the operator selects "1W", the chart renders 3.5 hours of data with axis labels spanning a week — a 48× compression. When SSE fires `equity_update`, `fetchAllData` overwrites range-specific aggregated data (7 daily points for "1W") with 500 raw 30-minute snapshots, causing the chart to silently revert to the wrong view. The sparkline in the portfolio table reads the same `NTStore.equity` key, creating a data collision with the detail chart.

**Root cause — five independent gaps:**

1. `manager.py /equity` endpoint: returns raw `ORDER BY ts DESC LIMIT 500` regardless of range parameter. No aggregation.
2. `nt_data.js:1979-1998`: `fetchAllData` equity fetch writes to `NTStore.equity[sid]` — same key as the detail chart. SSE→fetchAllData overwrites aggregated data with raw snapshots.
3. `v3_app.jsx:726,782`: sparkline reads `NTStore.equity[s.id]` — collides with the detail chart's aggregated data.
4. `v3_app.jsx:1012-1072` StrategyOverview: `useEffect` has a skip-first-render guard that leaves chart empty on mount (when `fetchAllData` no longer writes to `equity[sid]`).
5. `EquityChart`: cadence inferred from timestamp gaps — unreliable when strategy has a pause gap or only one data point.

**Approved design (final — after two adversarial audits):**

**Backend — `/equity` endpoint dual-path:**

Add `range` query param. Hard-code `trunc`/`cutoff` from a lookup dict (no injection risk). Two code paths:

```python
EQUITY_RANGE_MAP = {
    "1D": ("hour",  "NOW() - INTERVAL '1 day'"),
    "1W": ("day",   "NOW() - INTERVAL '7 days'"),
    "1M": ("day",   "NOW() - INTERVAL '30 days'"),
    "3M": ("week",  "NOW() - INTERVAL '90 days'"),
    "1Y": ("month", "NOW() - INTERVAL '365 days'"),
}
```

Aggregated path (range in EQUITY_RANGE_MAP):
```sql
SELECT
  DATE_TRUNC('{trunc}', TO_TIMESTAMP(ts) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC' AS bucket,
  EXTRACT(EPOCH FROM
    DATE_TRUNC('{trunc}', TO_TIMESTAMP(ts) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
  ) AS ts,
  AVG(equity) AS equity
FROM equity_snapshots
WHERE strategy_id = %s
  AND TO_TIMESTAMP(ts) AT TIME ZONE 'UTC' > {cutoff}
GROUP BY 1
ORDER BY 1 ASC
```

"All" path (range == "All" — separate branch, no `-infinity` literal):
```sql
SELECT
  DATE_TRUNC('day', TO_TIMESTAMP(ts) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC' AS bucket,
  EXTRACT(EPOCH FROM
    DATE_TRUNC('day', TO_TIMESTAMP(ts) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
  ) AS ts,
  AVG(equity) AS equity
FROM equity_snapshots
WHERE strategy_id = %s
GROUP BY 1
ORDER BY 1 ASC
```

Raw path (no range param — used by `fetchAllData` for sparklines):
```sql
SELECT ts, equity
FROM equity_snapshots
WHERE strategy_id = %s
ORDER BY ts DESC LIMIT 500
```

Response shape for all paths: `{"snapshots": [{"ts": <unix_seconds>, "equity": <float>}, ...]}`

**Frontend — `nt_data.js` changes:**

1. `fetchAllData` equity fetch writes to **`NTStore.equityRaw[sid]`** only (not `equity[sid]`):
```javascript
// BEFORE: NTStore.equity[sid] = pts;
// AFTER:
if (!window.NTStore.equityRaw) window.NTStore.equityRaw = {};
window.NTStore.equityRaw[sid] = pts;  // last 30 points for sparkline (no timestamps needed)
```

2. New `NTData.fetchEquity(sid, range)` function with sequence counter to discard stale responses:
```javascript
NTData._equitySeq = NTData._equitySeq || {};
NTData.fetchEquity = function (sid, range) {
  if (!window.NTStore.equityTs) window.NTStore.equityTs = {};
  NTData._equitySeq[sid] = (NTData._equitySeq[sid] || 0) + 1;
  var seq = NTData._equitySeq[sid];
  var url = "/api/v1/strategies/" + encodeURIComponent(sid) + "/equity?range=" + encodeURIComponent(range);
  return apiFetch(url).then(function (r) { return r.json(); })
    .then(function (d) {
      if (NTData._equitySeq[sid] !== seq) return;  // stale — discard
      var snaps = (d && d.snapshots) || [];
      if (!window.NTStore.equity) window.NTStore.equity = {};
      window.NTStore.equity[sid]   = snaps.map(function (p) { return _num(p.equity) || 0; });
      window.NTStore.equityTs[sid] = snaps.map(function (p) { return _num(p.ts) || 0; });
    })
    .catch(function (e) { console.warn("[NTData] fetchEquity:", e.message); });
};
```

**Frontend — `v3_app.jsx` changes:**

1. Sparkline (lines 726, 782) — fallback to raw:
```jsx
// BEFORE:
const curve = NTStore.equity[s.id] || [];
// AFTER:
const curve = (NTStore.equityRaw && NTStore.equityRaw[s.id])
           || NTStore.equity[s.id] || [];
```

2. `StrategyOverview` — remove skip-first-render guard, add `timestamps` + Refresh button:
```jsx
// In StrategyOverview component:
const [range, setRange] = useState("1W");

// useEffect — fires on mount AND on range/strategy change (NO skip guard):
useEffect(() => {
  NTData.fetchEquity(s.id, range).then(() => window._ntForceUpdate && window._ntForceUpdate());
}, [range, s.id]);

// Derive slices aligned together:
const rawEquity = (NTStore.equity && NTStore.equity[s.id]) || [];
const rawTs     = (NTStore.equityTs && NTStore.equityTs[s.id]) || [];
const sliced    = rawEquity.slice(-200);
const tsSlice   = rawTs.slice(-200);

// Pass to chart:
<EquityChart data={sliced} timestamps={tsSlice} range={range} />

// Refresh button (especially useful for 1D hourly view):
{range === "1D" && (
  <button className="btn-xs" onClick={() => NTData.fetchEquity(s.id, range)}>↻</button>
)}
```

3. `EquityChart` — use `range` prop for direct cadence, real timestamps for x-axis:
```jsx
// Props: data, timestamps, range
function EquityChart({ data, timestamps, range }) {
  const isHourly = range === "1D";

  function dateAt(i) {
    if (timestamps && timestamps[i]) {
      var d = new Date(timestamps[i] * 1000);
      return isHourly
        ? d.toLocaleTimeString([], {hour:"2-digit", minute:"2-digit"})
        : d.toLocaleDateString([], {month:"short", day:"numeric"});
    }
    // Fallback: offset from today
    var d2 = new Date();
    d2.setDate(d2.getDate() - (data.length - 1 - i));
    return d2.toLocaleDateString([], {month:"short", day:"numeric"});
  }

  // ... rest of chart rendering using dateAt(i) for x-axis labels
}
```

**Rollback:** Revert `manager.py` `/equity` endpoint to raw-only path. Revert `nt_data.js` equity fetch to write `NTStore.equity[sid]`. Revert sparkline read and `v3_app.jsx` StrategyOverview useEffect. No database changes — rollback is code-only.

**Test signal:**
```bash
# 1. Backend — aggregated 1W endpoint:
curl -sf "http://localhost:8095/api/v1/strategies/<sid>/equity?range=1W" | \
  python3 -c "import sys,json; d=json.load(sys.stdin); snaps=d['snapshots']; \
  print(f'{len(snaps)} points, ts span: {snaps[0][\"ts\"]:.0f}..{snaps[-1][\"ts\"]:.0f}')"
# Expect: 7 points (one per day), ts diff ~604800 seconds

# 2. Backend — raw path (no range param):
curl -sf "http://localhost:8095/api/v1/strategies/<sid>/equity" | \
  python3 -c "import sys,json; d=json.load(sys.stdin); print(len(d['snapshots']), 'raw points')"
# Expect: up to 500 points

# 3. Frontend — sparkline uses equityRaw, chart uses equity (no collision):
# In browser console:
window.NTStore.equityRaw  // should exist, array of ~30 raw values (no timestamps)
window.NTStore.equity     // should exist, aggregated values for selected range
window.NTStore.equityTs   // should exist, corresponding timestamps

# 4. Rapid range-click test:
# Click 1W → immediately click 1D → chart should show 1D data (not 1W)
# Sequence counter discards the slower 1W response.

# 5. SSE-triggered fetchAllData should NOT overwrite equity[sid]:
# After switching to 1M range, wait for any SSE event to fire fetchAllData.
# Chart should remain showing 1M aggregated data (not revert to raw 500 points).
```

**Dependencies:** None for backend. Frontend changes are self-contained. Should land in the same build pass as DP-07 (both touch `nt_data.js` final `.then()` block) to avoid conflicts.

---

## DP-11 · INT-AUDIT-011 — V1.2 fills resolver ordering

**Deferred — self-heals on V1 decommission.**

The ordering bug (V1.2 fills attributed to V1 via the `visiondonchianv1` catch-all) only manifests while both V1 (`s1-vd`) and V1.2 (`s1-vd-v12-bidir`) are simultaneously in `NTStore.strategies`. Once V1 is decommissioned, the `find(s => s.id.indexOf("s1_vd") !== -1)` call returns V1.2 (whose YAML id `s1_vd_v12_bidir_binance_nt` also contains `s1_vd`) — correctly attributing V1.2 fills. No code change needed; revisit only if V1 decommission is delayed beyond the Wave 5 build window.

---

## DP-12 · INT-AUDIT-019 — Capital utilization panels always show $0

**Priority:** P0 — financial correctness (operator cannot see capital exposure)

**Risk:**
The strategy table shows "Max Notional" and "Current Orders/min" columns for each strategy. Both always display zero. The backend `/risk/max-notionals` and `/risk/rate-utilization` endpoints return the correct data — the frontend reads from non-existent keys in the response object, so the data is silently discarded on every `fetchAllData` cycle.

**Root cause:**
`nt_data.js:1573` — backend `/risk/max-notionals` returns `{"strategies": [...], "count": N}` but frontend reads `d.limits` → `undefined` → rows array empty.
`nt_data.js:1586` — backend `/risk/rate-utilization` returns `{"strategies": [...], "count": N}` but frontend reads `d.utilization` → `undefined` → rows array empty.

Both lines already have an `Array.isArray(d)` fallback but the response is an object (not an array), so the fallback also fails silently.

**Approved design:** Option A — frontend key read fix. Add `d.strategies` as the primary fallback before the `Array.isArray` branch. Two-character change per line, no backend changes.

**Files touched:**
- `nui/manager/static/v3/data/nt_data.js:1573`
- `nui/manager/static/v3/data/nt_data.js:1586`

**Exact changes:**

```javascript
// nt_data.js:1573 — BEFORE:
var rows = (d && d.limits) || (Array.isArray(d) ? d : []);

// AFTER:
var rows = (d && (d.limits || d.strategies)) || (Array.isArray(d) ? d : []);
```

```javascript
// nt_data.js:1586 — BEFORE:
var rows = (d && d.utilization) || (Array.isArray(d) ? d : []);

// AFTER:
var rows = (d && (d.utilization || d.strategies)) || (Array.isArray(d) ? d : []);
```

The `d.limits || d.strategies` pattern preserves backward compatibility: if the backend is ever updated to return `{"limits": [...]}`, the first key takes priority.

**Rollback:** Revert to original two lines. Capital utilization columns revert to $0. No state or API impact.

**Test signal:**
1. Open strategy table → "Max Notional" column shows non-zero values for each strategy
2. "Current Orders/min" column shows non-zero utilization when orders are actively placed
3. In browser console: `window.NTData._riskLimits` — should be populated with per-strategy objects containing `max_notional`, `max_positions`, `halt_thresh`
4. `window.NTData._riskRateUtil` — should be populated with `{orders_min: N}` per strategy

**Dependencies:** None. Two-line frontend change.

---

## DP-13 · INT-AUDIT-002 (derived) — `cap_reset_halt` gates block HALT on unconfigured strategies

**Priority:** P0 — safety-critical (operator cannot halt a misbehaving strategy)

**Risk:**
`/api/v1/risk/set-state` lets the operator set a strategy's risk engine to ACTIVE, REDUCING, or HALTED. The `cap_reset_halt` capability check fires before inspecting which direction is requested. A strategy missing this flag in its DB metadata cannot receive a HALT command — the safety operation that should always succeed is blocked by a missing configuration entry.

**Root cause:**
`manager.py:1960-1961` — capability check precedes target inspection:
```python
if not _strategy_capability_enabled(sid, "cap_reset_halt"):
    raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")
# target ("ACTIVE" / "REDUCING" / "HALTED") is never read before this fires
```

The separate `/reset_halt` endpoint (line 1946) retains its capability gate correctly — circuit-breaker override is a deliberate action that should require explicit opt-in. Only `set_risk_state` is wrong.

**Approved design:** One-line guard addition — gate only non-HALTED transitions.

**Files touched:**
- `nui/manager/manager.py:1960`

**Exact change:**
```python
# BEFORE (manager.py:1960):
if not _strategy_capability_enabled(sid, "cap_reset_halt"):
    raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")

# AFTER:
if target != "HALTED" and not _strategy_capability_enabled(sid, "cap_reset_halt"):
    raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")
```

`target` is already validated and uppercased at line 1955 before this check — no ordering issue.

**Rollback:** Remove the `target != "HALTED" and` prefix. Reverts to blocking all directions for unconfigured strategies.

**Test signal:**
1. Find a strategy with `cap_reset_halt` NOT set in `metadata` table
2. `POST /api/v1/risk/set-state {"strategy_id": "<sid>", "state": "HALTED"}` → must return 200 (not 409)
3. `POST /api/v1/risk/set-state {"strategy_id": "<sid>", "state": "ACTIVE"}` → must return 409 (capability still gated)
4. `POST /api/v1/strategies/<sid>/reset_halt` → must still return 409 (that gate unchanged)

**Dependencies:** None. Backend-only, one-character change.

---

## DP-14 · INT-AUDIT-002 (derived) — Kill-switch server-side atomic endpoint

**Priority:** P0 — safety-critical

**Risk:**
`NTBus.killSwitch()` fires N parallel HTTP requests to `/api/v1/risk/set-state`, one per strategy from the client-side `NTStore.strategies` array. Per-strategy failures are silently swallowed. If the browser loses connectivity mid-fan-out, some strategies halt and others don't. The stale `NTStore.strategies` list may miss newly registered strategies. Three rounds of adversarial audit identified two additional bugs in intermediate designs (wrong `_audit_v3` parameter name, wrong `_broadcast_sse` signature, wrong source table for strategy IDs). All three resolved in the final bulk-INSERT design.

**Approved design:** New `POST /api/v1/kill-switch` endpoint — 1 DB connection, 1 `executemany` INSERT, 1 commit. Server reads from `strategies` table (same table `_queue_command` validates against). All-or-nothing: if PG fails mid-insert, transaction rolls back, HTTP 500 returned, operator knows nothing was halted. Scales to 10-15 strategies at O(1) latency. Audit logged as a single fleet-level row.

**Files touched:**
- `nui/manager/manager.py` — new endpoint after line 1962
- `nui/manager/static/v3/data/nt_data.js` — replace `NTBus.killSwitch()` body

**Exact changes:**

`manager.py` — new endpoint (add after `/api/v1/risk/set-state`):
```python
@app.post("/api/v1/kill-switch")
def kill_switch_atomic(_=Depends(require_auth), _csrf=Depends(require_csrf_token)):
    """Fleet-wide atomic halt — 1 connection, 1 commit, O(1) at any fleet size."""
    now = time.time()
    with get_db() as db:  # auto-commits on clean exit — no explicit db.commit() needed
        sids = [r["id"] for r in db.execute("SELECT id FROM strategies").fetchall() if r["id"]]
        if not sids:
            return {"halted": [], "count": 0, "warning": "no_strategies_registered"}
        db.executemany(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status) "
            "VALUES (?,?,?,?,?)",
            [(sid, "set_risk_state", json.dumps({"state": "HALTED"}), now, "pending")
             for sid in sids]
        )
        _write_audit_log(
            db, now, "web_ui", "web_ui", None, "kill_switch",
            json.dumps({"strategies": sids, "count": len(sids)}), "success"
        )
    _broadcast_sse("kill_switch_ack", {"halted": sids, "count": len(sids)})
    return {"halted": sids, "count": len(sids)}
```

**Actor note:** `actor="web_ui"` is intentionally hardcoded. DP-27 will propagate the JWT `sub` claim to all write paths including this endpoint. No change to this file for actor attribution in Pass 1.

**Audit function:** Uses `_write_audit_log()` directly (not `_audit_v3()`) because the endpoint already holds an open `get_db()` connection — sharing the connection ensures the command INSERTs and audit row are in the same transaction.

`nt_data.js` — replace `NTBus.killSwitch()` body:
```javascript
killSwitch: function () {
  return apiFetch("/api/v1/kill-switch", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({}),
  }).then(function (r) { return r.json(); })
    .then(function (d) {
      var n = d.count || (d.halted || []).length;
      if (n === 0) {
        _toast("Kill switch", "No strategies registered", "warn");
      } else {
        _toast("Kill switch armed", n + " strategies → HALTED", "neg");
      }
      fetchAllData();
    })
    .catch(function (e) {
      _toast("Kill switch FAILED", e.message || "network error", "neg");
    });
},
```

**Rollback:** Remove the new endpoint from `manager.py`. Revert `NTBus.killSwitch()` to the original `Promise.all` fan-out. Frontend-only rollback is enough to restore prior behavior.

**Test signal:**
```bash
# 1. Single HTTP request fires (not N):
# Open browser Network tab → click Kill Switch → verify exactly 1 POST to /api/v1/kill-switch

# 2. All strategies halted atomically:
curl -sf -X POST http://localhost:8095/api/v1/kill-switch \
  -H "Content-Type: application/json" \
  -H "X-CSRF-Token: <token>" -b "<session_cookie>" | python3 -c \
  "import sys,json; d=json.load(sys.stdin); print('halted:', d['count'], 'strategies:', d['halted'])"

# 3. PG outage → HTTP 500, operator sees "Kill switch FAILED" toast

# 4. Database:
psql -U nt_trading_ops -d nt_trading -c \
  "SELECT strategy_id, command, status FROM nui_commands ORDER BY id DESC LIMIT 10;"
# → one set_risk_state/HALTED row per strategy, all status='pending'

# 5. Audit log: single fleet-level row:
psql -U nt_trading_ops -d nt_trading -c \
  "SELECT action, strategy_id, result FROM nui_audit_log ORDER BY id DESC LIMIT 3;"
# → action='kill_switch', strategy_id=NULL, result='success'
```

**Dependencies:**
- DP-03 (two-queue SSE) must land before or with DP-14 for `kill_switch_ack` SSE delivery to be guaranteed. The HTTP response is the primary confirmation; SSE is secondary.
- DP-02 (kill-switch picker dialog) calls `NTBus.killSwitch()` — compatible as-is, no changes needed to DP-02.

**Known limitation:** `executemany` executes N individual INSERTs within 1 connection (not a true single-query batch). At 15 strategies: ~20ms. For 100+, replace with `psycopg2.extras.execute_values`. Not needed for planned fleet size.

---

## DP-15 · INT-AUDIT-016 — `setInterval` handle leak on re-login

**Priority:** P1 — polling doubles on every login, network firehose accumulates

**Risk:**
Every call to `bootApp()` (which fires on every login) calls `setInterval(fetchAllData, POLL_MS)` and discards the return value. On second login the old timer is still running — two `fetchAllData` cycles fire per interval. On third login: three. After N logins the UI issues N parallel `/account-state`, `/fills`, `/profit`, `/equity`, `/risk-limits`, `/rate-utilization` requests per tick. This degrades manager response times for all connected clients and fills the browser network log with redundant traffic.

**Root cause:**
`nt_data.js:2592-2598`: `bootApp()` contains:
```javascript
setInterval(fetchAllData, POLL_MS);
```
The return value (a timer ID) is discarded. No `clearInterval` call exists anywhere.

**Approved design:** Save handle to `NTData._fetchTimer`; `clearInterval` before re-arming.

**Files and exact line changes:**

`nt_data.js` — module-level initializer area (add `_fetchTimer` to `NTData` defaults):
```javascript
NTData._fetchTimer = null;
```

`nt_data.js:2592-2598` — inside `bootApp()`, replace the bare `setInterval` call:
```javascript
// BEFORE:
setInterval(fetchAllData, POLL_MS);

// AFTER:
if (NTData._fetchTimer) clearInterval(NTData._fetchTimer);
NTData._fetchTimer = setInterval(fetchAllData, POLL_MS);
```

No other files touched.

**Rollback:** Revert the two-line change to `bootApp()`. Remove `_fetchTimer` from `NTData` defaults.

**Test signal:**
1. Log in → log out → log in again.
2. Open browser Network tab → observe `/account-state` requests — must fire exactly once per `POLL_MS` (not twice).
3. `console.log(NTData._fetchTimer)` in the browser console → must return a non-null integer timer ID.

**Dependencies:** None. Pure frontend change.

---

## DP-16 · INT-AUDIT-015 — LogsTable `useMemo` ref-stable freeze

**Priority:** P1 — live logs panel stops updating after first SSE push, requires page refresh to see new entries

**Risk:**
The Logs panel in the UI becomes a dead display after the first SSE log event is received. All subsequent log entries are silently discarded from the user's view. Operators miss live strategy log output (order rejections, position events, errors) without any visual indication that the panel is frozen.

**Root cause:**
`nt_data.js:2549-2551`: the SSE `log` handler mutates `NTData._logBuffer` in-place:
```javascript
NTData._logBuffer = NTData._logBuffer || [];
NTData._logBuffer.unshift(_normalizeLogRow(d));
if (NTData._logBuffer.length > 200) NTData._logBuffer.length = 200;
```
The object reference `NTData._logBuffer` never changes after the first assignment. `v3_app.jsx:1829-1830` reads:
```javascript
const liveRows = NTData._logBuffer || [];
const rows = useMemo(() => liveRows.filter(...), [lv, strat, q, liveRows]);
```
React's `useMemo` uses `Object.is` reference equality on the dependency array. Since `liveRows` is always the same array object (same reference), `useMemo` never invalidates → `rows` is permanently frozen at the first render's filter result.

**Approved design:** Option A — replace the array reference on every push (3-line change in `nt_data.js` only; `v3_app.jsx` unchanged).

**Adversarial audit:** Clean — all attack vectors verified:
- `_normalizeLogRow` falsy return: `if (row)` guard handles null/undefined ✓
- `[row].concat(buf)` copies elements, not the reference — old array GC-eligible immediately ✓
- Off-by-one cap: `buf.slice(0,199)` + prepended `row` = exactly 200 items ✓
- `_logBuffer` starts undefined: `buf = []` → result `[row]` — correct ✓
- JavaScript single-threaded: no race condition possible on SSE handler ✓
- `_seedLogBuffer` already replaces reference — compatible with this fix ✓
- After fix: `liveRows` gets new reference on each push → `useMemo` invalidates → logs appear ✓
- `ReportsTable` unaffected (`NTStore.fills` already replaced on fetch) ✓
- No other `_logBuffer` write sites exist ✓
- Memory: old arrays immediately GC-eligible — no leak ✓

**Files and exact line changes:**

`nt_data.js:2549-2551` — replace the 3-line in-place mutation block:
```javascript
// BEFORE:
NTData._logBuffer = NTData._logBuffer || [];
NTData._logBuffer.unshift(_normalizeLogRow(d));
if (NTData._logBuffer.length > 200) NTData._logBuffer.length = 200;

// AFTER — replaces array reference on every push:
var row = _normalizeLogRow(d);
if (row) {
  var buf = NTData._logBuffer || [];
  NTData._logBuffer = [row].concat(buf.length >= 200 ? buf.slice(0, 199) : buf);
}
```

No other files touched. `v3_app.jsx` unchanged.

**Rollback:** Revert the 4-line block back to the original 3-line in-place mutation. The freeze bug returns but no other regressions.

**Test signal:**
1. Open Logs tab in the UI.
2. Wait for any live SSE log event (strategy heartbeat, order event, or trigger one manually).
3. Verify new log rows appear in the table within 2 seconds of the SSE event without requiring a page refresh.
4. Verify row count stays ≤ 200 after sustained log traffic.

**Dependencies:** None. Pure frontend change; no backend involvement.

---

## DP-17 · INT-AUDIT-003 — `killArmed` never reset after success

**Priority:** P1 — kill-switch banner stuck armed; operator confusion after backend disarm

**Risk:**
After the kill-switch fires, `killArmed` is permanently `true` in the React state even if the backend's `killSwitch` flag is cleared (e.g., via a separate operator action or Disarm command from another session). The topbar warning banner stays lit and the next click on the Kill button immediately re-arms instead of showing the confirmation dialog. Operationally, an operator who sees a stale armed banner cannot tell if the fleet is actually halted or not without checking a different panel.

**Root cause:**
`v3_app.jsx:2672-2674`:
```javascript
useEffect(()=>{
  if (window.NTStore && NTStore.manager && NTStore.manager.killSwitch) setKillArmed(true);
},[_tick]);
```
The `if` only sets `true`. There is no `else` branch to reset to `false` when `NTStore.manager.killSwitch` is falsy. The React state can only go `false→true`, never `true→false` via this sync path.

**Approved design:** Make the backend sync two-way — mirror `NTStore.manager.killSwitch` exactly on every tick.

**Files and exact line changes:**

`v3_app.jsx:2672-2674` — replace the one-way sync:
```javascript
// BEFORE:
useEffect(()=>{
  if (window.NTStore && NTStore.manager && NTStore.manager.killSwitch) setKillArmed(true);
},[_tick]);

// AFTER — two-way mirror:
useEffect(()=>{
  if (window.NTStore && NTStore.manager) setKillArmed(!!NTStore.manager.killSwitch);
},[_tick]);
```

No other files touched.

**Rollback:** Revert the three-line useEffect change. Stale-armed regression returns.

**Test signal:**
1. Arm the kill-switch → verify banner appears.
2. From a separate session or direct API call, clear the backend `killSwitch` flag.
3. Within one polling tick (≤30s), the banner must disappear without a page refresh.

**Dependencies:** None.

---

## DP-18 · INT-AUDIT-004 — `_PGConnManager.connection()` double-reference across pool recreate

**Priority:** P1 — inflight requests can corrupt pool state during watchdog-triggered recreate

**Risk:**
The pool watchdog recreates the pool on sustained saturation (`recreate()` at `pg_endpoints.py:145-191`). If `recreate()` fires between the `getconn()` call and the `putconn()` call inside `connection()`, both reference `self._pool` — but `self._pool` now points to the new pool. The `getconn()` pulled from the old pool; the `putconn()` returns to the new pool. The old pool never gets its connection back (leak), and the new pool receives a foreign connection it did not issue (potential double-use). Under sustained saturation this silently corrupts both pool objects.

**Root cause:**
`pg_endpoints.py:64-89`:
```python
def connection(self):
    conn = self._probe_or_reconnect(self._pool.getconn())   # old pool
    try:
        ...
        yield conn
    finally:
        ...
        self._pool.putconn(conn)   # may be new pool if recreate() fired
```
`self._pool` is dereferenced twice with no guarantee both reads see the same object.

**Approved design:** Capture `pool = self._pool` once at entry; use the captured reference for both `getconn` and `putconn`.

**Files and exact line changes:**

`pg_endpoints.py:64-89` — add one capture line, update both pool references:
```python
# BEFORE:
def connection(self):
    conn = self._probe_or_reconnect(self._pool.getconn())
    try:
        ...
        yield conn
    finally:
        if hasattr(conn, "rollback"):
            try:
                conn.rollback()
            except Exception:
                pass
        self._pool.putconn(conn)

# AFTER — capture once:
def connection(self):
    pool = self._pool          # capture before any recreate() can fire
    conn = self._probe_or_reconnect(pool.getconn())
    try:
        ...
        yield conn
    finally:
        if hasattr(conn, "rollback"):
            try:
                conn.rollback()
            except Exception:
                pass
        pool.putconn(conn)     # same pool object, guaranteed consistent
```

The `...` represents the existing timeout `SET` block — leave unchanged.

**Rollback:** Remove the `pool =` capture line; restore `self._pool.getconn()` and `self._pool.putconn(conn)`.

**Test signal:** No direct functional test — this is a race-condition fix. Verify: read `pg_endpoints.py` after the change and confirm `self._pool` appears only once in `connection()` (the assignment line). All existing `/api/v1/*` endpoint calls must continue to return normally.

**Dependencies:** None.

---

## DP-19 · INT-AUDIT-006 — Reaper clobbers `done` audit entries on max-retry path

> **Superseded by DP-01 Path B.** DP-01 Path B converts the `failed_ids` UPDATE to an amendment INSERT AND adds the missing guard in a single change. Both land in Pass 1 (steps 1.3–1.4). This section is kept for reference only — do NOT apply the guard-only patch below if DP-01 Path B has already landed.

**Priority:** P1 — completed commands get audit log overwritten as `failed`

**Risk:**
The command reaper runs every 300 seconds. On the `reset_ids` path (commands being retried), the audit log UPDATE correctly has `AND (result IS NULL OR result!='done')` to avoid overwriting completed entries. On the `failed_ids` path (max retries exceeded), this guard is **absent** — the UPDATE unconditionally overwrites `result` with `'failed'`. If a strategy completed a command (wrote `result='done'` to the audit log) but its status column update was delayed, the reaper's max-retry sweep fires and marks the audit entry `failed`. The command appears permanently failed in the audit trail even though it executed successfully.

**Root cause:**
`commands.py:176-182`:
```python
if failed_ids:
    qmarks = ",".join("?" * len(failed_ids))
    db.execute(
        f"UPDATE nui_audit_log SET result='failed', detail='max_retries_exceeded' "
        f"WHERE command_id IN ({qmarks})",   # ← no result guard
        failed_ids,
    )
```
Compare to the `reset_ids` branch at line 160-162 which correctly has `AND (result IS NULL OR result!='done')`.

**Approved design:** Add the same guard to the `failed_ids` audit log UPDATE.

**Files and exact line changes:**

`commands.py:178-180` — add `AND` guard:
```python
# BEFORE:
db.execute(
    f"UPDATE nui_audit_log SET result='failed', detail='max_retries_exceeded' "
    f"WHERE command_id IN ({qmarks})",
    failed_ids,
)

# AFTER:
db.execute(
    f"UPDATE nui_audit_log SET result='failed', detail='max_retries_exceeded' "
    f"WHERE command_id IN ({qmarks}) AND (result IS NULL OR result!='done')",
    failed_ids,
)
```

One line change. No other files touched.

**Rollback:** Remove the `AND (result IS NULL OR result!='done')` clause. Prior behavior returns.

**Test signal:**
```bash
# Insert a command row with status='processing', retry_count=3, lease_expires_ts=0
# Insert audit_log row with command_id=<id>, result='done'
# Trigger reaper (or wait 300s)
# Verify: audit_log row still has result='done', NOT 'failed'
psql -U nt_trading_ops -d nt_trading -c \
  "SELECT result FROM nui_audit_log WHERE command_id=<id>;"
# Expected: 'done' — not overwritten
```

**Dependencies:** None. Single-line backend change.

---

## DP-20 · INT-AUDIT-017 — Unbounded `NTData._*` arrays crash browser tab on long uptime

**Priority:** P1 — memory grows unbounded; tab lags and eventually crashes after 24 h+ of signal traffic

**Risk:**
Seven SSE event handlers call `.unshift(d)` with no length cap. In a live fleet, `signal_event`, `heartbeat_stale`, and `heartbeat_recovered` fire on every strategy cycle. After 24 h: tens of thousands of items. React re-renders and `useMemo` filters iterate every element on each tick, causing progressive UI lag. The tab eventually runs out of heap and crashes. `NTStore.alerts` (pushed to by 5 separate pool/subscriber handlers) is also uncapped. By contrast, `NTData._reconAlerts` and `NTData._fundingRates` already have caps at 100 — the fix applies the same pattern consistently.

**Root cause:**
`nt_data.js:2399-2538` — 11 arrays, all using `.unshift(d)` with no follow-up length truncation.

**Approved design:** Add `if (arr.length > N) arr.length = N;` after every uncapped `.unshift()`. Caps: **20** for operational arrays, **100** for `NTStore.alerts`. These match the user-approved values.

**Files and exact line changes** (`nt_data.js` only):

After each `.unshift(d)` line, add one cap line. Full list:

```javascript
// Line 2399 — _componentAlerts
NTData._componentAlerts.unshift(d);
if (NTData._componentAlerts.length > 20) NTData._componentAlerts.length = 20;

// Line 2410 — _instrumentAlerts (instrument_status handler)
NTData._instrumentAlerts.unshift(d);
if (NTData._instrumentAlerts.length > 20) NTData._instrumentAlerts.length = 20;

// Line 2413 — _instrumentAlerts (instrument_alert handler)
NTData._instrumentAlerts.unshift(d);
if (NTData._instrumentAlerts.length > 20) NTData._instrumentAlerts.length = 20;

// Line 2430 — _reconOrderEvents
(NTData._reconOrderEvents = NTData._reconOrderEvents || []).unshift(d);
if (NTData._reconOrderEvents.length > 20) NTData._reconOrderEvents.length = 20;

// Line 2447 — _queueAlerts
NTData._queueAlerts.unshift(d);
if (NTData._queueAlerts.length > 20) NTData._queueAlerts.length = 20;

// Line 2450 — _posCheckDisc
NTData._posCheckDisc.unshift(d);
if (NTData._posCheckDisc.length > 20) NTData._posCheckDisc.length = 20;

// Lines 2458-2466 — NTStore.alerts (subscriber_stale handler) — after alerts.unshift({...})
alerts.unshift({ t: Date.now(), level: "warn", title: "PG subscriber stale", ... });
if (alerts.length > 100) alerts.length = 100;

// Lines 2472-2479 — NTStore.alerts (subscriber_recovered handler)
alerts.unshift({ t: Date.now(), level: "info", title: "PG subscriber recovered", ... });
if (alerts.length > 100) alerts.length = 100;

// Lines 2487-2496 — NTStore.alerts (pool_alert handler)
alerts.unshift({ t: Date.now(), level: "error", title: "PG pool saturated", ... });
if (alerts.length > 100) alerts.length = 100;

// Lines 2501-2508 — NTStore.alerts (pool_recovered handler)
alerts.unshift({ t: Date.now(), level: "info", title: "PG pool recovered", ... });
if (alerts.length > 100) alerts.length = 100;

// Lines 2513-2520 — NTStore.alerts (pool_recreated handler)
alerts.unshift({ t: Date.now(), level: "warn", title: "PG pool recreated", ... });
if (alerts.length > 100) alerts.length = 100;

// Line 2525 — _heartbeatStale
NTData._heartbeatStale.unshift(d);
if (NTData._heartbeatStale.length > 20) NTData._heartbeatStale.length = 20;

// Line 2528 — _heartbeatRecovered
NTData._heartbeatRecovered.unshift(d);
if (NTData._heartbeatRecovered.length > 20) NTData._heartbeatRecovered.length = 20;

// Line 2531 — _cacheIntegrityFails
NTData._cacheIntegrityFails.unshift(d);
if (NTData._cacheIntegrityFails.length > 20) NTData._cacheIntegrityFails.length = 20;

// Line 2534 — _signalEvents
NTData._signalEvents.unshift(d);
if (NTData._signalEvents.length > 20) NTData._signalEvents.length = 20;

// Line 2538 — _externalOrders
NTData._externalOrders.unshift(d);
if (NTData._externalOrders.length > 20) NTData._externalOrders.length = 20;
```

No other files touched. `NTData._reconAlerts` (capped at 100, line 2422) and `NTData._fundingRates` (capped at 100, line 2389) are already correct — leave them unchanged.

**Rollback:** Remove the `if (arr.length > N) arr.length = N;` lines. Memory growth regression returns.

**Test signal:** Open browser DevTools → Memory tab → take heap snapshot after 10 minutes of live SSE traffic. The arrays listed above must not exceed their caps. Alternatively: `console.log(NTData._signalEvents.length)` in browser console after sustained operation — must be ≤ 20.

**Dependencies:** None. Pure frontend, Pass 3.

---

## DP-21 · INT-AUDIT-018 — No `visibilitychange` handler: stale dashboard on tab resume

**Priority:** P1 — operator returns to frozen UI with no staleness indication after backgrounding tab

**Risk:**
When the tab is hidden, browsers throttle `setInterval` to once per minute or more, and may silently drop the SSE connection (`_sseSource.readyState` transitions to `CLOSED = 2`). When the operator returns, `fetchAllData` has not run for up to 60 s+ and `_sseSource` is no longer delivering events. The dashboard shows stale positions, P&L, and risk state with no visual indication that the data is stale. During a volatile market move, an operator who tabs away for 30 s could return to a completely wrong picture.

**Root cause:**
`nt_data.js:2592-2598`: `bootApp()` never registers a `visibilitychange` listener. The `_sseSource.onerror` handler at line 2252 sets `NTData.sseConnected = false` but does not attempt reconnection — reconnection only happens on the next `bootApp()` call (login).

**Approved design:** Register a `visibilitychange` handler inside `bootApp()`. On resume: if SSE is not OPEN, reconnect; always call `fetchAllData()` immediately.

**Files and exact line changes:**

`nt_data.js:2592-2598` — add handler inside `bootApp()` after the existing lines:
```javascript
// BEFORE:
function bootApp() {
  fetchAllData().then(function () {
    connectSSE();
    _seedLogBuffer();
    setInterval(fetchAllData, 30000);
  });
}

// AFTER:
function bootApp() {
  fetchAllData().then(function () {
    connectSSE();
    _seedLogBuffer();
    if (NTData._fetchTimer) clearInterval(NTData._fetchTimer);
    NTData._fetchTimer = setInterval(fetchAllData, 30000);
  });
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState !== "visible") return;
    if (!_sseSource || _sseSource.readyState !== 1) connectSSE();
    fetchAllData();
  });
}
```

Note: the `clearInterval` / `_fetchTimer` lines above fold in the DP-15 fix — both changes land in the same `bootApp()` function. In the build pass, implement DP-15 and DP-21 together in one edit to avoid double-touching the same function.

**Rollback:** Remove the `document.addEventListener("visibilitychange", ...)` block. Stale-on-resume regression returns.

**Test signal:**
1. Load the UI → wait for live data.
2. Switch to another tab for 60 s.
3. Return → verify `fetchAllData` fires within 1 s (Network tab shows new XHR requests).
4. If SSE was dropped, verify it reconnects (SSE connection appears in Network tab).

**Dependencies:** DP-15 (`_fetchTimer` / `clearInterval`) — fold both into the same `bootApp()` edit.

---

## DP-22 · INT-AUDIT-020 — `/admin/pg/migrate` silently eats DDL errors; wrong SQL engine

**Priority:** P1 — migration endpoint always reports success; PL/pgSQL files are silently corrupted

**Risk:**
The `/admin/pg/migrate` endpoint is the operator's tool for re-applying schema migrations after upgrades. It silently fails every time a file contains PL/pgSQL functions (which have semicolons inside dollar-quoted `$$` blocks). `PGConnection.executescript()` at `db.py:169-178` splits on every `;` regardless of quoting context, mangling function bodies into unparseable fragments. Each fragment raises a PG syntax error that `executescript()` catches, logs as a warning, and discards — execution continues to the next fragment. The endpoint then reports `"applied": ["pg:15_event_triggers.sql"]` even though no trigger function was created. The operator has no indication the migration failed.

**Root cause (two compounding bugs):**
1. `db.py:169-178`: `executescript()` swallows every statement-level exception with `except Exception: log.warning(...)` — errors are never propagated.
2. `db.py:61,171`: `_EXECUTESCRIPT_RE = re.compile(r';\s*')` splits on every semicolon including those inside `$$`-quoted PL/pgSQL bodies, producing invalid SQL fragments. Files `15_event_triggers.sql`, `14_event_system.sql`, `10_marketdata_schema.sql`, `02_permissions.sql`, and others all contain dollar-quoted function bodies.

**Approved design (corrected after adversarial audit):** Drop client-side splitting entirely. Pass the full file content to `cur.execute()` via `_pg_conn.connection()`. PostgreSQL's server-side simple query protocol handles semicolons, dollar-quoting, and multi-statement batches natively. Errors propagate — one file, one transaction, all-or-nothing.

**Adversarial audit:** Clean after correction. Original proposed fix (with `stmts_re.split()`) was CRITICAL FAIL due to dollar-quoted PL/pgSQL. Final design verified:
- Dollar-quoted PL/pgSQL bodies: PostgreSQL parser handles natively ✓
- Multi-statement SQL in single `cur.execute()` (no params): psycopg2 simple query protocol supports it ✓
- All-or-nothing per file: `connection()` `finally` rolls back on any exception ✓
- Errors recorded, not swallowed: exception propagates to outer `try/except`, appended to `errs` ✓
- `_pg_conn is None` guard prevents AttributeError at startup ✓
- DP-18 pool-capture fix makes `_pg_conn.connection()` race-safe ✓

**Files and exact line changes:**

`manager.py:4306-4322` — replace function body:
```python
# BEFORE:
applied = []
errs = []
pg_init_dir = Path("/app/db/pg_init")
if pg_init_dir.exists():
    for f in sorted(pg_init_dir.glob("*.sql")):
        try:
            with get_db() as db:
                db.executescript(f.read_text())
                db.commit()
            applied.append(f"pg:{f.name}")
        except Exception as e:
            errs.append({"file": f"pg:{f.name}", "error": str(e)[:200]})
else:
    errs.append({"file": "pg_init_dir", "error": f"{pg_init_dir} not found"})

# AFTER:
applied = []
errs = []
if _pg_conn is None:
    return {"applied": [], "errors": [{"file": "pg_conn", "error": "PG pool not initialised"}]}
pg_init_dir = Path("/app/db/pg_init")
if pg_init_dir.exists():
    for f in sorted(pg_init_dir.glob("*.sql")):
        try:
            with _pg_conn.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(f.read_text())  # full file — PG parses dollar-quoting natively
                conn.commit()
            applied.append(f"pg:{f.name}")
        except Exception as e:
            errs.append({"file": f"pg:{f.name}", "error": str(e)[:200]})
else:
    errs.append({"file": "pg_init_dir", "error": f"{pg_init_dir} not found"})
```

The `_audit_v3(...)` call at line 4320 is unchanged.

**Rollback:** Revert the function body. Silent-swallow + split regression returns.

**Test signal:**
```bash
# 1. Call endpoint — verify trigger files appear in applied[], not errors[]:
curl -sf -X POST http://localhost:8095/api/v1/admin/pg/migrate \
  -H "X-CSRF-Token: <tok>" -b "<session>" | python3 -c \
  "import sys,json; d=json.load(sys.stdin); print('applied:', d['applied']); print('errors:', d['errors'])"

# 2. Verify trigger functions exist after migration:
psql -U nt_trading_ops -d nt_trading -c \
  "SELECT proname FROM pg_proc WHERE proname LIKE 'notify_%' ORDER BY proname;"
```

**Dependencies:** DP-18 (pool capture) must land first.

---

## DP-23 · INT-AUDIT-021 — Scripts default to wrong NUI port (8096 vs 8095)

**Priority:** P1 — ops scripts silently target wrong port when run without explicit port override

**Risk:**
`scripts/pg-backup.sh` and `scripts/rotate_nui_password.sh` both default to port `8096`. The manager container binds on `8095` (`docker-compose.yml:245`, `Dockerfile:63`). Running either script without the port env var set causes the API calls to fail or (if another service happens to listen on 8096) hit the wrong target. Password rotations and backup triggers are silent no-ops.

**Root cause:**
One-digit typo in both script defaults:
- `scripts/pg-backup.sh:51`: `NUI_PORT="${NUI_PORT:-8096}"`
- `scripts/rotate_nui_password.sh:30`: `PORT="${NT_V3_MANAGER_PORT:-8096}"`

**Approved design:** Change both defaults to `8095`.

**Files and exact line changes:**

`scripts/pg-backup.sh:51`:
```bash
# BEFORE:
NUI_PORT="${NUI_PORT:-8096}"
# AFTER:
NUI_PORT="${NUI_PORT:-8095}"
```

`scripts/rotate_nui_password.sh:30`:
```bash
# BEFORE:
PORT="${NT_V3_MANAGER_PORT:-8096}"
# AFTER:
PORT="${NT_V3_MANAGER_PORT:-8095}"
```

**Rollback:** Revert both lines. Wrong-port regression returns.

**Test signal:** `grep -n "8095\|8096" scripts/pg-backup.sh scripts/rotate_nui_password.sh` — must show only 8095.

**Dependencies:** None.

---

## DP-24 · INT-AUDIT-022 — `OPERATIONS.md §7` references non-existent secret filename

**Priority:** P1 — JWT rotation runbook silently creates a file the manager never reads

**Risk:**
An operator following `OPERATIONS.md §7` runs `openssl rand -base64 48 > secrets/jwt_secret.secret`. The manager reads its JWT secret from `secrets/nautilus_ui_secret.secret` (Docker secret name `nautilus_ui_secret`, mounted at `/run/secrets/nautilus_ui_secret`, configured at `docker-compose.yml:54`). The newly generated `jwt_secret.secret` file is never read. The operator restarts the manager, old sessions are NOT invalidated, and the operator believes the rotation succeeded when it had no effect.

**Root cause:**
`docs/sys_docs/OPERATIONS.md:390` — wrong filename in the rotation command:
```bash
openssl rand -base64 48 > secrets/jwt_secret.secret  # file the manager never reads
```

**Approved design:** Correct the filename; add cross-link to `SESSION_AND_PASSWORD.md`.

**Files and exact line changes:**

`docs/sys_docs/OPERATIONS.md:390`:
```bash
# BEFORE:
openssl rand -base64 48 > secrets/jwt_secret.secret

# AFTER:
openssl rand -base64 48 > secrets/nautilus_ui_secret.secret
```

`docs/sys_docs/OPERATIONS.md` — append after line 406 (end of §7):
```markdown
See also: [`docs/SESSION_AND_PASSWORD.md`](../SESSION_AND_PASSWORD.md) — password rotation, session TTL tuning, and forcing all users to re-login.
```

**Rollback:** Revert the two doc lines. Wrong-filename regression returns.

**Test signal:** `grep "nautilus_ui_secret\|jwt_secret" docs/sys_docs/OPERATIONS.md` — must show only `nautilus_ui_secret`.

**Dependencies:** None. Docs only.

---

## DP-25 · INT-AUDIT-023 — `pnl_decomposition` covers LONGs only; slippage sign inverted

**Priority:** P1 — SHORT strategy P&L attribution is always zero; slippage adds to P&L instead of subtracting

**Risk:**
For any strategy that trades both directions (S1 VisionDonchian bidir, S11 bear shorts), the decomposition shows only LONG trade data. SHORT trades are entirely excluded. The `slippage_cost` component has inverted sign — positive slippage (paid) is added to P&L in the formula `gross_pnl - total_fees + slippage_cost`, inflating reported P&L instead of reducing it. The alpha_pnl and total_pnl figures shown on the dashboard are wrong for all SHORT-capable strategies.

**Root cause (three bugs):**
1. `pnl_decomposition.py:79-81,95-97`: CTE uses `side='buy'` for entries and `side='sell'` for exits — a `side='sell'` fill is ambiguous (LONG exit or SHORT entry). The original UNION ALL approach without a `direction` column in `fills` guarantees double-counting for every bidir strategy, not an edge case.
2. `pnl_decomposition.py:122`: `total_pnl = gross_pnl - total_fees + slippage_cost` — adds `slippage_cost` (positive cost) instead of subtracting it.
3. `pnl_decomposition.py:103`: `gross_pnl = (exit_price - entry_price) * qty` — sign only correct for LONGs.

**Approved design:** Pivot to `live_trades`-primary query. No FIFO reimplementation, no direction reconstruction, no schema migration.

`live_trades` already stores everything needed:

- `direction TEXT` ('long'/'short') — backfilled from `pos_dir`, indexed at `idx_lt_direction`
- `pos_dir INT` (+1 long / -1 short) — drives sign correction
- `pnl_usdt DOUBLE PRECISION` — written by bridge actor `_update_live_trade_close_fields` from `event.realized_pnl` (NT core, fee-netted) after DP-09 lands; NULL for historical rows
- `fee_usdt DOUBLE PRECISION` — written by bridge actor from `pos.commissions()` JSONB after DP-09 lands; NULL for historical rows
- `entry_ts`, `exit_ts TIMESTAMPTZ` — trade window bounds

`fills` is a dead table (zero write path — `RECONCILIATION_PLAN.md:241`). Slippage via `order_attempts.signal_price` is unreachable without a fills JOIN and is set to 0.

**Architecture:**
- `realized_pnl` = `COALESCE(lt.pnl_usdt, gross_fallback)` — NT core fee-netted value when available (after DP-09); direction-corrected gross for historical rows
- `total_fees` = `COALESCE(lt.fee_usdt, 0)` — bridge actor commission value when available; 0 for historical rows
- `gross_pnl` = `realized_pnl + total_fees` — algebraic inverse of realized_pnl
- `slippage_cost` = 0 (fills empty; `order_attempts.signal_price` unreachable without fills join)
- `alpha_pnl` = `gross_pnl + abs(total_fees)` — simplifies correctly given slippage_cost = 0

**Files and exact line changes:**

`pnl_decomposition.py:60-135` — replace the entire query block, calculation, and return:

```python
with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
    cur.execute(
        """
        SELECT
            lt.id                                                       AS trade_id,
            lt.direction,
            lt.pos_dir,
            COALESCE(
                lt.pnl_usdt,
                CASE
                  WHEN lt.exit_price IS NOT NULL
                   AND lt.entry_price > 0
                   AND lt.qty > 0
                  THEN (lt.exit_price - lt.entry_price) * lt.qty * lt.pos_dir
                  ELSE NULL
                END
            )                                                           AS realized_pnl,
            COALESCE(lt.fee_usdt, 0.0)                                  AS total_fees,
            COALESCE(
                lt.pnl_usdt,
                CASE
                  WHEN lt.exit_price IS NOT NULL
                   AND lt.entry_price > 0
                   AND lt.qty > 0
                  THEN (lt.exit_price - lt.entry_price) * lt.qty * lt.pos_dir
                  ELSE NULL
                END
            ) + COALESCE(lt.fee_usdt, 0.0)                              AS gross_pnl
        FROM live_trades lt
        WHERE lt.strategy_id = %(sid)s
          AND lt.status      = 'closed'
          AND lt.entry_ts    IS NOT NULL
          AND lt.exit_ts     BETWEEN %(start)s AND %(end)s
        """,
        {"sid": strategy_id, "start": start, "end": end},
    )
    rows = cur.fetchall()

if not rows:
    return _empty

n_trades      = len(rows)
realized_pnl  = sum(float(r["realized_pnl"] or 0.0) for r in rows)
total_fees    = sum(float(r["total_fees"]    or 0.0) for r in rows)
gross_pnl     = sum(float(r["gross_pnl"]    or 0.0) for r in rows)
slippage_cost = 0.0   # fills table empty; order_attempts.signal_price unreachable without fills join
total_pnl     = realized_pnl
alpha_pnl     = gross_pnl + abs(total_fees) - slippage_cost

return PnLComponents(
    gross_pnl=round(gross_pnl, 6),
    total_fees=round(total_fees, 6),
    slippage_cost=round(slippage_cost, 6),
    total_pnl=round(total_pnl, 6),
    alpha_pnl=round(alpha_pnl, 6),
    n_trades=n_trades,
)
```

The `_empty` sentinel and `PnLComponents` dataclass are unchanged.

**Note on slippage:** The fills-based slippage calc is removed. `slippage_cost = 0` for all rows. The direction bug and sign-inversion bug in the original query are fixed by eliminating the fills join — once DP-09 lands, `pnl_usdt` is the authoritative NT core value and the decomposition is directionally correct without fills.

**Rollback:** Revert `pnl_decomposition.py` to previous commit. LONG-only + wrong slippage sign regression returns.

**Test signal:**
```bash
# 1. LONG-only strategy: n_trades matches closed live_trades count; total_pnl = SUM(pnl_usdt)
curl -s "http://localhost:8095/api/v1/strategies/s11_ns4dca_binance_nt/pnl_decomposition" \
  -b "<session>" | python3 -c \
  "import sys,json; d=json.load(sys.stdin); print(d)"

# 2. Bidir strategy: n_trades now covers BOTH long and short rows (not just longs)
curl -s "http://localhost:8095/api/v1/strategies/s1_vd_v12_bidir_binance_nt/pnl_decomposition" \
  -b "<session>" | python3 -c \
  "import sys,json; d=json.load(sys.stdin); print('n_trades:', d['n_trades'])"
# Must match total closed row count, not just long rows.

# 3. Cross-check total_pnl against SUM(pnl_usdt) in live_trades:
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT ROUND(SUM(pnl_usdt)::numeric, 4) FROM live_trades
   WHERE strategy_id='s1_vd_v12_bidir_binance_nt' AND status='closed'
     AND exit_ts BETWEEN NOW()-INTERVAL '30 days' AND NOW();"
# Must match total_pnl returned by the API (after DP-09 has populated pnl_usdt).
```

**Dependencies:** DP-09 must land first (bridge actor writes `pnl_usdt` + `fee_usdt`). For historical rows without `pnl_usdt`, the COALESCE fallback uses gross price-spread PnL without fee deduction — acceptable for pre-DP-09 history.
---

## DP-26 · INT-AUDIT-024 — SMA200 accepts N < 200; ATR rank uses `<=` causing upward bias

**Priority:** P1 — regime state misclassified on fresh deploy; volatile-regime over-triggered during stable ATR periods

**Risk:**
On fresh deployments with < 200 daily candles in the database, `manager.py:3115` accepts `len(closes) >= 50` and computes SMA50 rather than SMA200, labelling it SMA200. The bull/bear classification is wrong until 200 candles accumulate. The ATR rank bias (`<=` instead of `<`) causes systematic over-counting when the current ATR value repeats in the rolling window — a stable-ATR environment reads as a higher-volatility percentile than it is, potentially misclassifying State A as State B or State C as State D.

**Root cause:**
- `manager.py:3115`: `if len(closes) >= 50:` — threshold too low
- `manager.py:3116`: `/ float(min(len(closes), 200))` — divisor shrinks below 200 when N < 200
- `manager.py:3214`: `v <= current_atr` — counts duplicates of `current_atr`, inflating rank

**Approved design:** Require exactly 200 candles for SMA200; use strict `<` in ATR rank.

**Files and exact line changes:**

`manager.py:3115-3116`:
```python
# BEFORE:
if len(closes) >= 50:
    sma200 = sum(closes[:200]) / float(min(len(closes), 200))

# AFTER:
if len(closes) >= 200:
    sma200 = sum(closes[:200]) / 200.0
```

`manager.py:3214`:
```python
# BEFORE:
pos = sum(1 for v in sorted_window if v <= current_atr)

# AFTER:
pos = sum(1 for v in sorted_window if v < current_atr)
```

No other files touched.

**Rollback:** Revert both lines. Wrong-threshold + upward-bias regression returns.

**Test signal:**
```bash
# Verify SMA200 returns 0 / blank when < 200 candles available (fresh deploy):
curl -s http://localhost:8095/api/v1/regime -b "<session>" | python3 -c \
  "import sys,json; d=json.load(sys.stdin); print('sma200:', d.get('btcSma200'), 'atr_rank:', d.get('atrRank'))"
# On a system with full candle history: btcSma200 > 0, atrRank in [0, 1)
# On a fresh system with < 200 candles: btcSma200 == 0 (correctly withheld)
```

**Dependencies:** None.

---

## DP-27 · INT-AUDIT-025 — Propagate JWT `sub` claim into `_write_audit_log` / `_audit_v3`

**Risk:** In a multi-operator environment every audit row reads `actor="web_ui"` regardless of who performed the action. Operators cannot be distinguished in post-incident review; audit trail is forensically useless for attribution.

**Root cause:**

- `_audit_v3` (manager.py:3516) hardcodes `"web_ui"` as the `actor` arg to `_write_audit_log`.
- Two direct `_write_audit_log` calls pass `""` for actor:
  - `force_exit` → `_audit_reject` closure (manager.py:1262)
  - `submit_command` `_runtime_insert` (manager.py:2336)
- `require_auth` already returns the decoded JWT payload dict (auth.py:192-195). Every state-changing endpoint receives this as `_=Depends(require_auth)`, so `_.get("sub")` is already available at every call site.

**Approved design:**

**(A) Add `actor` param to `_audit_v3`**

```python
# manager.py:3510-3521 — AFTER
def _audit_v3(action: str, target: str = None, result: str = "success",
              detail: str = "", strategy_id: str = None,
              actor: str = "web_ui") -> None:
    """Write a system-action audit row from the web UI layer."""
    try:
        with get_db() as db:
            _write_audit_log(
                db, time.time(), "web_ui", actor,
                strategy_id, action, None, result, detail or (target or ""), None,
            )
            db.commit()
    except Exception as exc:
        log.debug(f"[audit_v3] write failed: {exc}")
```

**(B) Thread actor into all 12 endpoint-body `_audit_v3` calls (startup call at line 509 is system-only — leave at default)**

Pattern — add `actor=_.get("sub", "web_ui")` to each call:
```python
# restart_container (line 4006)
_audit_v3("restart_container", target=name, actor=_.get("sub", "web_ui"))

# stop_container_by_name (line 4019)
_audit_v3("stop_container", target=name, actor=_.get("sub", "web_ui"))

# clear_stale_heartbeats (line 4049)
_audit_v3("clear_stale_heartbeats", target=",".join(cleared) or "none", actor=_.get("sub", "web_ui"))

# restart_manager (line 4060)
_audit_v3("restart_manager", result="pending", actor=_.get("sub", "web_ui"))

# pg_vacuum (line 4145)
_audit_v3("pg_vacuum", target=",".join(ran),
          result="success" if not errs else "partial", actor=_.get("sub", "web_ui"))

# pg_backup — skipped branch (line 4248)
_audit_v3("pg_backup_skipped", target=fname, detail="another backup in progress", actor=_.get("sub", "web_ui"))

# pg_backup — success (line 4295)
_audit_v3("pg_backup", target=fname, detail=f"{size} bytes", actor=_.get("sub", "web_ui"))

# pg_migrate (line 4320)
_audit_v3("pg_migrate", target=",".join(applied),
          result="success" if not errs else "partial", actor=_.get("sub", "web_ui"))

# reset_kill_switch_flag (line 4338)
_audit_v3("reset_kill_switch", target=",".join(enqueued), actor=_.get("sub", "web_ui"))

# set_nui_metadata (line 4554)
_audit_v3("set_nui_metadata", target=key, detail=value[:100], actor=_.get("sub", "web_ui"))

# mark_orphans_closed (line 4866)
_audit_v3("orphan_mark_closed", f"ids={ids}", "success", f"updated={updated}", actor=_.get("sub", "web_ui"))

# purge_orphans (line 4903)
_audit_v3("orphan_purge", f"ids={ids}", "success", f"deleted={deleted}", actor=_.get("sub", "web_ui"))
```

**(C) Fix two direct `_write_audit_log` calls that currently pass `""` for actor**

`force_exit` → `_audit_reject` closure (manager.py:1262):
```python
# BEFORE
_write_audit_log(db, time.time(), "web_ui", "", sid, "force_exit", ...)
# AFTER
_write_audit_log(db, time.time(), "web_ui", _.get("sub", "web_ui"), sid, "force_exit", ...)
# _ is captured from force_exit's outer scope — closure already captures it
```

`submit_command` → `_runtime_insert` (manager.py:2336):
```python
# BEFORE
_write_audit_log(db, issued_at, "web_ui", "", strategy_id, action_name, ...)
# AFTER
_write_audit_log(db, issued_at, "web_ui", _.get("sub", "web_ui"), strategy_id, action_name, ...)
# _ is the JWT payload from submit_command's Depends(require_auth) parameter
```

**Files changed:**

- `nui/manager/manager.py` — `_audit_v3` signature (line 3510), 12 call-site additions, 2 direct `_write_audit_log` actor args
- No schema migration needed: `nui_audit_log.actor` column already exists and accepts any string

**Verification:**
```bash
# Trigger any admin action (e.g., clear heartbeats), then:
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
  -c "SELECT actor, action FROM nui_audit_log ORDER BY ts DESC LIMIT 5;"
# actor column must show "admin" (or whatever sub the JWT encodes) — not "web_ui" or ""
```

**Rollback:** Revert the single `manager.py` change. No schema change means instant rollback.

**Dependencies:** None.

---

## DP-28 · INT-AUDIT-026 — `modify_stop` missing unmanaged-row, status, LTP-sanity guards; no `cap_modify_stop` gate

**Risk:** Operators can fire `modify_stop` against:

- Closed or closing positions (command goes nowhere; strategy ignores unknown NT position IDs)
- Unmanaged rows with no `nt_position_id` (command has no routing key; silently lost)
- Positions where `new_sl` is above (LONG) or below (SHORT) the current price, meaning the stop would immediately trigger on next tick
- Strategies that don't implement `modify_stop` at the SDK level (command queued but never handled)

All four cases cause silent failure: the operator believes the stop was moved, but nothing happened.

**Root cause:** `modify_stop` (manager.py:3528-3546) only validates `new_sl` numeric range. It never fetches the `live_trades` row, never checks status or `nt_position_id`, never applies LTP sanity, and has no `cap_modify_stop` capability gate. Compare to `reduce_position` (line 3549+) which performs all four checks.

**Approved design:**

```python
# manager.py:3528-3546 — AFTER
@app.post("/api/v1/strategies/{sid}/trades/{trade_id}/modify_stop")
def modify_stop(sid: str, trade_id: str, body: dict,
                _=Depends(require_auth), _csrf=Depends(require_csrf_token)):
    """Modify the stop-loss level on an open position."""
    # (1) Capability gate — fail closed if not explicitly enabled
    if not _strategy_capability_enabled(sid, "cap_modify_stop"):
        raise HTTPException(409, "Unsupported: cap_modify_stop not enabled for this strategy")

    # (2) Validate new_sl before any DB I/O
    new_sl = body.get("new_sl")
    if new_sl is None:
        raise HTTPException(400, "new_sl is required")
    try:
        new_sl = float(new_sl)
    except (TypeError, ValueError):
        raise HTTPException(422, "new_sl must be numeric")
    if new_sl <= 0:
        raise HTTPException(422, "new_sl must be > 0")

    # (3) Fetch trade row — resolve int or NT position-ID string
    trade_row = None
    trade_row_id = None
    try:
        trade_row_id = int(trade_id)
        trade_row = pg_trades.fetch_trade(sid, trade_row_id)
    except (TypeError, ValueError):
        trade_row = pg_trades.fetch_trade_by_nt_position_id(sid, str(trade_id))
        if trade_row and trade_row.get("id") is not None:
            try:
                trade_row_id = int(trade_row["id"])
            except (TypeError, ValueError):
                trade_row_id = None
    if trade_row is None:
        raise HTTPException(409, f"modify_stop rejected: trade row {trade_id!r} not found for {sid}")

    # (4) Status guard
    status_val = str(trade_row.get("status") or "").strip().lower()
    if status_val != "open":
        raise HTTPException(
            409,
            f"modify_stop rejected: trade row {trade_id!r} is not open (status={status_val or 'unknown'})",
        )

    # (5) Unmanaged-row guard
    if not str(trade_row.get("nt_position_id") or "").strip():
        raise HTTPException(
            409,
            "modify_stop rejected: trade row is unmanaged (nt_position_id missing). "
            "Reconcile/match the live position first.",
        )

    # (6) LTP sanity — soft guard (skip if current_price unavailable)
    current_price = trade_row.get("current_price")
    if current_price is not None:
        try:
            current_price = float(current_price)
        except (TypeError, ValueError):
            current_price = None
    if current_price is not None and current_price > 0:
        direction = str(trade_row.get("direction") or "long").strip().lower()
        if direction == "long" and new_sl >= current_price:
            raise HTTPException(
                422,
                f"modify_stop rejected: new_sl={new_sl} >= current_price={current_price} "
                f"(LONG stop must be below market price)",
            )
        elif direction == "short" and new_sl <= current_price:
            raise HTTPException(
                422,
                f"modify_stop rejected: new_sl={new_sl} <= current_price={current_price} "
                f"(SHORT stop must be above market price)",
            )

    return _queue_command(sid, "modify_stop", {"trade_id": trade_id, "new_sl": new_sl})
```

**Files changed:**

- `nui/manager/manager.py:3528-3546` — replace 18-line stub with 68-line hardened version above

**No schema change needed.** `cap_modify_stop` is a metadata key — set it per-strategy via the existing `/api/v1/admin/metadata/{key}` endpoint:
```bash
curl -X POST http://localhost:8095/api/v1/admin/metadata/cap_modify_stop \
  -H "Content-Type: application/json" -b "<session>" \
  -d '{"strategy_id": "<sid>", "value": "true"}'
```

The capability table in SQLite metadata already supports arbitrary per-strategy keys.

**Verification:**
```bash
# Without capability enabled — must get 409
curl -s -X POST http://localhost:8095/api/v1/strategies/<sid>/trades/1/modify_stop \
  -b "<session>" -H "X-CSRF-Token: <tok>" -d '{"new_sl":100}' | python3 -c "import sys,json; print(json.load(sys.stdin))"
# → {"detail": "Unsupported: cap_modify_stop not enabled for this strategy"}

# With capability enabled, closed trade — must get 409
# With capability enabled, unmanaged trade (no nt_position_id) — must get 409
# With capability enabled, LONG + new_sl > current_price — must get 422
```

**Rollback:** Revert to the 18-line stub at manager.py:3528-3546.

**Dependencies:** `pg_trades.fetch_trade_by_nt_position_id` — already exists (used by `reduce_position`).

---

## DP-29 · INT-AUDIT-027 — `recon_adopt` / `recon_accept` missing typed-confirm and `before` snapshot

**Risk:** Both endpoints mutate `live_trades` irreversibly — `recon_adopt` inserts a new managed row (strategy immediately starts managing exit); `recon_accept` overwrites the qty on an existing row (corrupts size tracking if wrong). Neither requires the `confirm_venue_verified=true` flag that `reconcile_trade_closed` (line 1380) mandates for the same class of operator repair action. A single accidental browser click (double-submit, stale form) can corrupt the position ledger with no audit trail of the pre-change state.

**Root cause:**

- `recon_adopt` (manager.py:3713-3733) has no confirm gate and no before-snapshot audit entry.
- `recon_accept` (manager.py:3736-3752) has no confirm gate and no before-snapshot audit entry.
- The pattern already exists in `reconcile_trade_closed` (line 1380) — `confirm_venue_verified=true` — but was not applied here.

**Approved design:**

**(A) Add typed confirm to `recon_adopt` + capture before snapshot**

```python
# manager.py:3713-3733 — AFTER
@app.post("/api/v1/strategies/{sid}/recon/adopt")
def recon_adopt(sid: str, body: dict,
                _=Depends(require_auth), _csrf=Depends(require_csrf_token)):
    """Adopt an unmanaged exchange position into this strategy."""
    if not bool(body.get("confirm_venue_verified", False)):
        raise HTTPException(
            409,
            "confirm_venue_verified=true required after Binance history/account verification",
        )
    required = ("symbol", "direction", "qty", "entry_price")
    for k in required:
        if body.get(k) in (None, ""):
            raise HTTPException(400, f"{k} is required")
    if str(body["direction"]).lower() not in {"long", "short"}:
        raise HTTPException(422, "direction must be long|short")
    try:
        body["qty"] = float(body["qty"])
        body["entry_price"] = float(body["entry_price"])
    except (TypeError, ValueError):
        raise HTTPException(422, "qty and entry_price must be numeric")
    symbol = str(body["symbol"]).strip().upper()
    before_row = None
    if _pg_conn is not None:
        try:
            with _pg_conn.connection() as pg_conn:
                with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute(
                        "SELECT id, symbol, direction, qty, entry_price, status, nt_position_id "
                        "FROM live_trades WHERE strategy_id=%s AND symbol=%s AND status='open' LIMIT 1",
                        (sid, symbol),
                    )
                    row = cur.fetchone()
                    if row:
                        before_row = dict(row)
        except Exception:
            pass
    with get_db() as db:
        _write_audit_log(
            db, time.time(), "web_ui", _.get("sub", "web_ui"), sid,
            "recon_adopt_before",
            json.dumps(before_row) if before_row else None,
            "success", symbol,
        )
    return _queue_command(sid, "recon_adopt", dict(body))
```

**(B) Add typed confirm to `recon_accept` + capture before snapshot**

```python
# manager.py:3736-3752 — AFTER
@app.post("/api/v1/strategies/{sid}/recon/accept")
def recon_accept(sid: str, body: dict,
                 _=Depends(require_auth), _csrf=Depends(require_csrf_token)):
    """Accept the exchange-reported size for a drift conflict."""
    if not bool(body.get("confirm_venue_verified", False)):
        raise HTTPException(
            409,
            "confirm_venue_verified=true required after Binance history/account verification",
        )
    required = ("symbol", "direction", "qty")
    for k in required:
        if body.get(k) in (None, ""):
            raise HTTPException(400, f"{k} is required")
    try:
        body["qty"] = float(body["qty"])
    except (TypeError, ValueError):
        raise HTTPException(422, "qty must be numeric")
    symbol = str(body["symbol"]).strip().upper()
    before_row = None
    if _pg_conn is not None:
        try:
            with _pg_conn.connection() as pg_conn:
                with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute(
                        "SELECT id, symbol, direction, qty, entry_price, status, nt_position_id "
                        "FROM live_trades WHERE strategy_id=%s AND symbol=%s AND status='open' LIMIT 1",
                        (sid, symbol),
                    )
                    row = cur.fetchone()
                    if row:
                        before_row = dict(row)
        except Exception:
            pass
    with get_db() as db:
        _write_audit_log(
            db, time.time(), "web_ui", _.get("sub", "web_ui"), sid,
            "recon_accept_before",
            json.dumps(before_row) if before_row else None,
            "success", symbol,
        )
    return _queue_command(sid, "recon_accept", dict(body))
```

**Files changed:**

- `nui/manager/manager.py:3713-3733` — `recon_adopt`: add confirm gate + before snapshot (replaces 21-line stub)
- `nui/manager/manager.py:3736-3752` — `recon_accept`: add confirm gate + before snapshot (replaces 17-line stub)

**Verification:**
```bash
# Without confirm — must 409
curl -s -X POST http://localhost:8095/api/v1/strategies/<sid>/recon/adopt \
  -b "<session>" -H "X-CSRF-Token: <tok>" \
  -d '{"symbol":"BTCUSDT","direction":"long","qty":0.01,"entry_price":60000}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin))"
# → {"detail": "confirm_venue_verified=true required ..."}

# With confirm — must succeed and write recon_adopt_before audit row
curl -s -X POST http://localhost:8095/api/v1/strategies/<sid>/recon/adopt \
  -b "<session>" -H "X-CSRF-Token: <tok>" \
  -d '{"symbol":"BTCUSDT","direction":"long","qty":0.01,"entry_price":60000,"confirm_venue_verified":true}'
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
  -c "SELECT action, detail FROM nui_audit_log WHERE action='recon_adopt_before' ORDER BY ts DESC LIMIT 1;"
```

**Rollback:** Revert the two function bodies in `manager.py`. No schema change.

**Dependencies:** None for actor capture — `_write_audit_log()` accepts `actor` directly; `_.get("sub", "web_ui")` reads the JWT payload already returned by `require_auth`. DP-27 will later unify actor propagation in `_audit_v3`; no gap remains here.

**Connection design note:** The before-snapshot query uses `_pg_conn.connection()` (psycopg2 pool, `RealDictCursor`) because `live_trades` is a raw PG table accessed directly. The audit write uses `get_db()` (the shim layer). These are intentionally separate: the snapshot is **best-effort** (wrapped in `try/except pass`) and must not share a transaction with the audit write — a snapshot failure must not prevent the audit entry from landing. An implementer should NOT merge these into a single `get_db()` block.

---

## DP-30 · INT-AUDIT-028 — Surface stuck commands widget; tighten reaper interval

**Risk:** When a strategy crashes mid-execution, any in-flight command stays PROCESSING until the reaper sweeps (currently every 300s = 5 min, after the 120s lease). Worst-case stuck time: 120 + 300 = 420s ≈ 7 min. During this window the operator sees a command pending but has no signal that it will never be picked up. There is also no UI element that specifically highlights stuck commands — the operator must manually inspect the Audit tab and calculate ages.

**Root cause:**

- `commands.py:115`: `INTERVAL = 300` — reaper runs every 5 min, so a lease-expired command sits unnoticed for up to 5 additional minutes after its lease fires.
- `commands.py:40-72`: `_query_command_status_breakdown()` returns only `oldest_processing_age_s` (a scalar) — no list of which commands are stuck or their IDs/actions.
- `nt_data.js` never fetches `/api/v1/admin/command_metrics` — stuck state is invisible to the frontend.

**Approved design:**

**(A) `commands.py:115` — halve the reaper interval**

```python
# BEFORE
INTERVAL    = 300
# AFTER
INTERVAL    = 120   # run every 2 min; worst-case stuck time = 120s lease + 120s reaper = 4 min
```

**(B) `commands.py:40-72` — add `stuck_commands` list to `_query_command_status_breakdown()`**

```python
# commands.py:40-72 — AFTER
STUCK_THRESHOLD_S = 300   # command stuck for > 5 min = operator-visible

def _query_command_status_breakdown() -> dict:
    counts = {"pending": 0, "processing": 0, "done": 0, "failed": 0}
    oldest_pending_age_s    = None
    oldest_processing_age_s = None
    stuck_commands          = []
    try:
        with get_db() as db:
            rows = db.execute(
                "SELECT status, COUNT(*) FROM nui_commands GROUP BY status"
            ).fetchall()
            for status, n in rows:
                counts[str(status)] = int(n)
            now = time.time()
            row = db.execute(
                "SELECT MIN(issued_at) FROM nui_commands WHERE status='pending'"
            ).fetchone()
            if row and row[0] is not None:
                oldest_pending_age_s = max(0.0, now - float(row[0]))
            row = db.execute(
                "SELECT MIN(acked_at) FROM nui_commands WHERE status='processing'"
            ).fetchone()
            if row and row[0] is not None:
                oldest_processing_age_s = max(0.0, now - float(row[0]))
            stuck_rows = db.execute(
                "SELECT id, strategy_id, command, issued_at, acked_at, retry_count "
                "FROM nui_commands WHERE status='processing' AND acked_at < ?",
                (now - STUCK_THRESHOLD_S,),
            ).fetchall()
            for r in stuck_rows:
                stuck_commands.append({
                    "id": r[0], "strategy_id": r[1], "command": r[2],
                    "issued_at": r[3], "acked_at": r[4], "retry_count": r[5],
                    "age_s": round(now - float(r[4] or r[3]), 1),
                })
    except Exception as e:
        log.warning(f"[METRICS] command breakdown query failed: {e}")
    return {
        "counts": counts,
        "oldest_pending_age_s":    oldest_pending_age_s,
        "oldest_processing_age_s": oldest_processing_age_s,
        "stuck_commands":          stuck_commands,
    }
```

**(C) `nt_data.js` `fetchAllData()` — add command_metrics fetch**

Add as a new job in the `jobs` array:
```javascript
apiFetch("/api/v1/admin/command_metrics").then(function (r) { return r.json(); })
  .then(function (d) {
    NTData._commandMetrics = d || {};
    var stuck = (d && d.commands && d.commands.stuck_commands) || [];
    window.NTStore.stuckCommands = stuck;
  })
  .catch(function (e) { console.warn("[NTData] command_metrics:", e.message); }),
```

Initialise `NTStore.stuckCommands = []` in the `NTStore` default object near the top of `nt_data.js`.

**(D) `v3_app.jsx` — stuck commands warning banner**

In the Admin panel (or wherever command metrics are rendered), add:
```jsx
// Render only when stuckCommands is non-empty
{(NTStore.stuckCommands || []).length > 0 && (
  <div className="alert alert-warning" style={{marginBottom: 8}}>
    <strong>{NTStore.stuckCommands.length} command(s) stuck &gt;5 min in PROCESSING</strong>
    <ul style={{margin: "4px 0 0 16px", fontSize: 12}}>
      {NTStore.stuckCommands.map(function(c) {
        return <li key={c.id}>#{c.id} {c.strategy_id} — {c.command} ({c.age_s}s)</li>;
      })}
    </ul>
    <small>Reaper will auto-reset within 2 min. If persisting, check strategy container health.</small>
  </div>
)}
```

**Files changed:**

- `nui/manager/commands.py:115` — `INTERVAL` 300 → 120
- `nui/manager/commands.py:40-72` — extend `_query_command_status_breakdown()` with `stuck_commands` list
- `nui/manager/static/v3/data/nt_data.js` — add `command_metrics` fetch job; init `NTStore.stuckCommands`
- `nui/manager/static/v3/components/v3_app.jsx` — stuck commands warning block in Admin panel

**Verification:**
```bash
# Manually insert a fake stuck command
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
  -c "INSERT INTO nui_commands (strategy_id,command,payload,issued_at,status,acked_at,retry_count) VALUES ('s1','CLOSE_ALL','{}',extract(epoch from now())-400,'processing',extract(epoch from now())-400,1);"
# Poll the metrics endpoint
curl -s http://localhost:8095/api/v1/admin/command_metrics -b "<session>" | python3 -m json.tool | grep -A5 stuck
# → "stuck_commands": [{"id": ..., "command": "CLOSE_ALL", "age_s": 400.0}]
# Verify UI badge appears within 30s (next fetchAllData cycle)
```

**Rollback:** Revert `INTERVAL` to 300 in `commands.py`. Revert `_query_command_status_breakdown`. Remove the `fetchAllData` job and the JSX block.

**Dependencies:** None (standalone changes).

---

## DP-31 · INT-AUDIT-029 — `_ntForceUpdate` missing debounce causes render burst on SSE event clusters

**Risk:** During active trading, multiple SSE events arrive within the same 16ms browser frame (`upnl_tick`, `quote_tick`, `trade_tick`, `log_entry`, `audit_entry`, etc.). Each calls `window._ntForceUpdate()` directly, which calls `_setTick(t => t + 1)` — one React state update per SSE event. React 18 batches updates within the same microtask, but SSE handlers fire as separate macrotasks, so each gets its own full reconciliation pass. A burst of 8 events = 8 re-renders, each re-executing all `useMemo` comparisons across the full App tree. On low-end hardware or during high-frequency SSE floods this causes UI jank and dropped frames.

**Root cause:** `v3_app.jsx:2666` registers `_ntForceUpdate` as an unbounded direct setter with no rate limiting. The 15 call sites in `nt_data.js` (lines 1453, 2238, 2250, 2254, 2303, 2321, 2330, 2349, 2359, 2370, 2382, 2390, 2394, 2399+) are correct — they should call `_ntForceUpdate` on every event. The debounce belongs at the registration site, not the call sites.

**Approved design:**

Replace the bare `_setTick` assignment with a 50ms trailing-edge debounce captured in closure:

```javascript
// v3_app.jsx:2665-2669 — AFTER
useEffect(()=>{
  var _dbt = null;
  window._ntForceUpdate = function() {
    if (_dbt) clearTimeout(_dbt);
    _dbt = setTimeout(function() { _dbt = null; _setTick(function(t){ return t + 1; }); }, 50);
  };
  window.__nuiReactRendered = true;
  return function() {
    if (_dbt) clearTimeout(_dbt);
    if (window._ntForceUpdate) window._ntForceUpdate = null;
  };
}, []);
```

**Why trailing-edge at 50ms:**

- Trailing-edge: the render fires after the last event in a burst, so the UI always reflects the most recent state.
- 50ms: below a single 60fps frame budget (16ms) is too aggressive (no collapse); above 100ms is perceptible lag. 50ms collapses a burst of 10 events arriving over ~20ms into a single render 50ms after the last one — invisible to operators but saves 9 render passes.
- The cleanup properly cancels any pending timer on unmount, preventing the `_setTick` call on an unmounted component.

**Files changed:**

- `nui/manager/static/v3/components/v3_app.jsx:2665-2669` — replace 4-line `useEffect` with 10-line debounced version above

**Verification:**

```javascript
// In browser console during active SSE stream:
var callCount = 0;
var origFU = window._ntForceUpdate;
window._ntForceUpdate = function() { callCount++; origFU(); };
// After 5s: callCount should be << (SSE event count) — confirms debounce collapsing
```

**Rollback:** Revert the single `useEffect` block in `v3_app.jsx`.

**Dependencies:** None. No backend change.

---

## DP-32 · INT-AUDIT-030 — SSE handlers call `fetchAllData()` instead of per-event slice refresh

**Risk:** Nine SSE handlers call `fetchAllData()` directly (nt_data.js:2335-2341, 2373-2374). `fetchAllData()` fires ~12 parallel API requests (portfolio, regime, health, audit, notifications, account-state, risk, risk-limits, rate-utilization, component-health, upnl-metrics, command-metrics). During active trading, a `trade_entry` followed by an `order_event` triggers 24 backend requests within milliseconds. This floods the manager with redundant I/O and makes the 30s polling interval meaningless — the effective poll rate is tied to trade frequency, not the timer.

**Root cause:** SSE handlers at lines 2335-2341 and 2373-2374 each call the full `fetchAllData()` instead of fetching only the data slice relevant to that event type.

**Approved design:**

**(A) Add two targeted slice-fetch helpers** (insert after the `fetchAllData` function closing brace, before `connectSSE`):

```javascript
// nt_data.js — after fetchAllData(), before connectSSE()
function _fetchPortfolioSlice() {
  return apiFetch("/api/v1/portfolio").then(function(r){ return r.json(); })
    .then(_applyPortfolio)
    .catch(function(e){ console.warn("[NTData] portfolio slice:", e.message); });
}
function _fetchRiskSlice() {
  return Promise.all([
    apiFetch("/api/v1/risk-status").then(function(r){ return r.json(); }).catch(function(){ return {strategies:[]}; }),
    apiFetch("/api/v1/risk/rejections?limit=50").then(function(r){ return r.json(); }).catch(function(){ return {rejections:[]}; }),
  ]).then(function(arr){ window.NTStore.riskEngine = _transformRiskEngine(arr[0], arr[1]); })
    .catch(function(e){ console.warn("[NTData] risk slice:", e.message); });
}
```

**(B) Replace the 9 `fetchAllData()` calls in SSE handlers** (nt_data.js:2335-2341, 2373-2374):

```javascript
// BEFORE (lines 2335-2341)
_sseSource.addEventListener("order_event",        function () { fetchAllData(); });
_sseSource.addEventListener("position_changed",   function () { fetchAllData(); });
_sseSource.addEventListener("position_adjusted",  function () { fetchAllData(); });
_sseSource.addEventListener("trade_update",       function () { fetchAllData(); });
_sseSource.addEventListener("trade_entry",        function () { fetchAllData(); });
_sseSource.addEventListener("trade_exit",         function () { fetchAllData(); });
_sseSource.addEventListener("equity_update",      function () { fetchAllData(); });
...
_sseSource.addEventListener("kill_switch_ack",    function () { fetchAllData(); });
_sseSource.addEventListener("force_exit_ack",     function () { fetchAllData(); });

// AFTER
_sseSource.addEventListener("order_event",        function () { _fetchPortfolioSlice().then(function(){ if(window._ntForceUpdate) window._ntForceUpdate(); }); });
_sseSource.addEventListener("position_changed",   function () { _fetchPortfolioSlice().then(function(){ if(window._ntForceUpdate) window._ntForceUpdate(); }); });
_sseSource.addEventListener("position_adjusted",  function () { _fetchPortfolioSlice().then(function(){ if(window._ntForceUpdate) window._ntForceUpdate(); }); });
_sseSource.addEventListener("trade_update",       function () { _fetchPortfolioSlice().then(function(){ if(window._ntForceUpdate) window._ntForceUpdate(); }); });
_sseSource.addEventListener("trade_entry",        function () { _fetchPortfolioSlice().then(function(){ if(window._ntForceUpdate) window._ntForceUpdate(); }); });
_sseSource.addEventListener("trade_exit",         function () { _fetchPortfolioSlice().then(function(){ if(window._ntForceUpdate) window._ntForceUpdate(); }); });
_sseSource.addEventListener("equity_update",      function () { if(window._ntForceUpdate) window._ntForceUpdate(); });
_sseSource.addEventListener("kill_switch_ack",    function () { _fetchRiskSlice().then(function(){ if(window._ntForceUpdate) window._ntForceUpdate(); }); });
_sseSource.addEventListener("force_exit_ack",     function () { _fetchPortfolioSlice().then(function(){ if(window._ntForceUpdate) window._ntForceUpdate(); }); });
```

`equity_update` no longer needs a fetch — the portfolio response already includes equity data and the 30s timer handles full sync. The handler is intentionally kept (not removed) as a re-render trigger so the UI reflects equity changes immediately without waiting for the next 30s poll. Add `// equity tick: re-render only, no fetch` comment when implementing.

**Files changed:**

- `nui/manager/static/v3/data/nt_data.js` — add `_fetchPortfolioSlice` + `_fetchRiskSlice` helpers; replace 9 `fetchAllData()` calls in SSE handlers

**Verification:**

Open browser DevTools → Network tab → filter XHR. Fire a test trade or use the force-exit endpoint against a paper position. Confirm only `/api/v1/portfolio` is called (not audit, regime, notifications, etc.) in response to the SSE event.

**Rollback:** Revert the 9 SSE handler lines back to `fetchAllData()`. Remove the two helper functions.

**Dependencies:** DP-31 (debounced `_ntForceUpdate`) so the render after the slice fetch is also debounced.

---

## DP-33 · INT-AUDIT-031 — `NTBus`/`NTStore`/`NTData`/`_ntForceUpdate` exposed as enumerable window globals

**Risk:** Four globals (`window.NTStore`, `window.NTData`, `window.NTBus`, `window._ntForceUpdate`) are writable and enumerable on `window`. Any injected script (browser extension, XSS payload, third-party analytics) can read the full trading state, replace action handlers, or trigger `_ntForceUpdate` at will. The kill-switch and force-exit action handlers on `NTBus` are directly callable: `window.NTBus.killSwitch(["s1"])`.

**Root cause:**

- `nt_data.js:1023,1081` — `window.NTData = {...}` and `window.NTBus = {...}` are assigned directly inside the IIFE, making them `window`-level globals. `window.NTStore` is assigned at line 46 (outside the IIFE — top-level).
- `v3_app.jsx:2666` — `window._ntForceUpdate = () => _setTick(...)` is a separate writable global registered by React.
- All four are independently addressable, writable, and discoverable via `Object.keys(window)`.

**Approved design (Phase 1 — batch build):**

Consolidate all four under a single `window.__NUI` namespace. Keep backward-compat shims for one release cycle; document Phase 2 removal.

**(A) `nt_data.js` — replace three `window.X =` assignments with namespace**

At the point where `NTData` and `NTBus` are assigned (inside the IIFE, after both objects are constructed):

```javascript
// BEFORE (lines 1023, 1081, and line 46 outside IIFE)
window.NTStore = { ... };    // line 46
window.NTData  = { ... };    // line 1023
window.NTBus   = { ... };    // line 1081

// AFTER — inside the IIFE, after NTStore/NTData/NTBus are fully constructed
Object.defineProperty(window, '__NUI', {
  value: { store: NTStore, data: NTData, bus: NTBus, _forceUpdate: null },
  writable: false,      // prevent replacement of the namespace itself
  enumerable: false,    // hide from Object.keys(window)
  configurable: false,
});
// Backward-compat shims — @deprecated, remove in Phase 2
window.NTStore = window.__NUI.store;   /* @deprecated — use window.__NUI.store */
window.NTData  = window.__NUI.data;    /* @deprecated — use window.__NUI.data  */
window.NTBus   = window.__NUI.bus;     /* @deprecated — use window.__NUI.bus   */
```

**(B) `v3_app.jsx:2665-2669` — change `_ntForceUpdate` registration to `__NUI._forceUpdate`**

(This edit is already covered by DP-31's debounce implementation — fold into DP-31's `useEffect` block.)

```javascript
// Inside the DP-31 useEffect:
window.__NUI._forceUpdate = window._ntForceUpdate = function() { ... debounce ... };
// cleanup:
window.__NUI._forceUpdate = null;
window._ntForceUpdate = null;
```

**(C) `nt_data.js` — all internal `window._ntForceUpdate` calls** — unchanged (shim keeps `window._ntForceUpdate` live).

**Phase 2 (documented follow-up, not in this batch):**

1. Remove the three `window.NTStore`/`NTData`/`NTBus` shims from `nt_data.js`
2. Replace all 28 `window.NTStore &&` defensive checks in `v3_app.jsx` with `window.__NUI?.store &&`
3. Replace all `window.NTBus.X()` calls in `v3_app.jsx` with `window.__NUI.bus.X()`
4. Remove `window._ntForceUpdate` shim; use only `window.__NUI._forceUpdate`

**Files changed (Phase 1):**

- `nui/manager/static/v3/data/nt_data.js` — add `Object.defineProperty(window, '__NUI', ...)` block after all three objects are constructed; keep shims
- `nui/manager/static/v3/components/v3_app.jsx:2665-2669` — fold `window.__NUI._forceUpdate` assignment into DP-31's `useEffect` (one extra line)

**Verification:**

```javascript
// In browser console after page load:
Object.keys(window).filter(k => k.startsWith('NT'));
// → ["NTStore", "NTData", "NTBus"]  (shims, deprecated)
window.__NUI;
// → {store: {...}, data: {...}, bus: {...}, _forceUpdate: fn}
Object.getOwnPropertyDescriptor(window, '__NUI').enumerable;
// → false  (not discoverable via Object.keys)
```

**Rollback:** Remove the `Object.defineProperty` block; restore original bare `window.X` assignments.

**Dependencies:** DP-31 (`_ntForceUpdate` debounce `useEffect` is the merge point for the `__NUI._forceUpdate` assignment).

---

## DP-34 · INT-AUDIT-032 — Paginated GETs missing `offset` parameter (audit, fills, order-events, equity, logs)

**Risk:** Operators and tooling cannot page through large result sets. The audit tab is capped at 500 rows; fills and order-events at 200 rows. Any query that hits the cap silently drops older data — the operator sees a truncated view and has no way to retrieve the rest. `/api/v1/strategies/{sid}/trades` already has `offset` (line 1194); the other five paginated endpoints are inconsistent.

**Root cause:** Six `GET` endpoints accept `limit` but not `offset`. Their SQL ends with `LIMIT ?` with no `OFFSET ?` clause.

**Approved design:** Add `offset: int = Query(0, ge=0)` to each endpoint signature; append `OFFSET ?` / `OFFSET %s` to each query. Pattern is identical across all six.

**Exact changes (manager.py):**

`/api/v1/audit` (line 2530):

```python
# signature: add   offset: int = Query(0, ge=0),
# SQL: "ORDER BY ts DESC LIMIT ? OFFSET ?"
# params: append limit, offset
```

`/api/v1/logs` (line 1844):

```python
# signature: add   offset: int = Query(0, ge=0),
# SQL: "ORDER BY id DESC LIMIT ? OFFSET ?"
# params: append limit, offset
```

`/api/v1/strategies/{sid}/logs` (line 1872):

```python
# signature: add   offset: int = Query(0, ge=0),
# SQL: "ORDER BY ts DESC LIMIT ? OFFSET ?"
# params: append limit, offset
```

`/api/v1/strategies/{sid}/equity` (line 1662):

```python
# signature: add   offset: int = Query(0, ge=0),
# SQL: "ORDER BY ts DESC LIMIT ? OFFSET ?"
# params: (sid, limit, offset)
```

`/api/v1/reports/order-events` (line 3363) — PG:

```python
# signature: add   offset: int = Query(0, ge=0),
# SQL: "ORDER BY ts_event DESC LIMIT %s OFFSET %s"
# params: append limit, offset
```

`/api/v1/reports/fills` (line 3409) — PG:

```python
# signature: add   offset: int = Query(0, ge=0),
# SQL: "ORDER BY fill_ts DESC LIMIT %s OFFSET %s"
# params: append limit, offset
```

**Files changed:**

- `nui/manager/manager.py` — 6 endpoint signatures + 6 SQL strings (12 line-level changes, all mechanical)

**Verification:**

```bash
# Audit — page 2 (rows 51-100)
curl -s "http://localhost:8095/api/v1/audit?limit=50&offset=50" -b "<session>" | python3 -c "import sys,json; d=json.load(sys.stdin); print(len(d), 'rows')"

# Order-events — page 2
curl -s "http://localhost:8095/api/v1/reports/order-events?limit=50&offset=50" -b "<session>" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['count'])"
```

**Rollback:** Remove the `offset` param from each signature; remove `OFFSET ?` from each SQL string.

**Dependencies:** None.

---

## DP-35 · INT-AUDIT-033 — `/strategies/{sid}/locks` POST accumulates duplicate active locks

**Risk:** `pair_locks` has no UNIQUE constraint on `(strategy_id, pair, side)`. Every call to `POST /strategies/{sid}/locks` inserts a new row regardless of whether an active lock already exists for the same pair+side. Operators who click "Add Lock" twice (double-click, form re-submit) or who extend an existing lock by posting again end up with two active rows for the same pair. The strategy reads ALL `is_active=1` rows — duplicate locks cause double-application of lock logic and confuse the lock count display.

**Root cause:** `add_lock` (manager.py:1996-2004) does a plain `INSERT` with no deactivation of prior active locks for the same `(strategy_id, pair, side)` tuple. The table schema (`postgres/init/27_manager_tables.sql:77-87`) has no UNIQUE constraint that would cause a conflict. (`nui/db/init_db.sql` is the legacy SQLite schema and is no longer active — the manager uses PostgreSQL via `db.py`.)

**Approved design:** Deactivate any existing active lock for the same `(strategy_id, pair, side)` before inserting, giving idempotent upsert semantics without a schema migration.

```python
# manager.py:1996-2004 — AFTER
with get_db() as db:
    # Deactivate prior active lock for same (sid, pair, side) — idempotent upsert
    db.execute(
        "UPDATE pair_locks SET is_active=0 "
        "WHERE strategy_id=? AND pair=? AND side=? AND is_active=1",
        (sid, pair, body.get("side", "both")),
    )
    db.execute(
        "INSERT INTO pair_locks (strategy_id, pair, locked_until, reason, side, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (sid, pair, until, body.get("reason", "manual"), body.get("side", "both"), time.time()),
    )
    db.commit()
```

No schema change required. The old row is preserved with `is_active=0` (audit trail intact); only the new row has `is_active=1`.

**Files changed:**

- `nui/manager/manager.py:1996-2004` — add `UPDATE pair_locks SET is_active=0 WHERE ...` before the `INSERT`

**Verification:**

```bash
# Add lock twice for same pair
curl -s -X POST http://localhost:8095/api/v1/strategies/<sid>/locks \
  -b "<session>" -H "X-CSRF-Token: <tok>" \
  -d '{"pair":"BTC","until":"2026-12-31T00:00:00","reason":"test","side":"both"}'
curl -s -X POST http://localhost:8095/api/v1/strategies/<sid>/locks \
  -b "<session>" -H "X-CSRF-Token: <tok>" \
  -d '{"pair":"BTC","until":"2027-01-15T00:00:00","reason":"extended","side":"both"}'
# Verify only one active lock row (manager uses PostgreSQL — no SQLite file)
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT id, is_active, locked_until FROM pair_locks WHERE strategy_id='<sid>' AND pair='BTC' ORDER BY id;"
# → two rows: first has is_active=0, second has is_active=1
```

**Rollback:** Remove the `UPDATE pair_locks SET is_active=0 ...` line. No schema change to revert.

**Dependencies:** None.

---

## DP-36 · INT-AUDIT-034 — `app.state._sse_registry` never populated; `/admin/sse_clients` always returns empty

**Risk:** The `/api/v1/admin/sse_clients` endpoint (manager.py:4635) reads `app.state._sse_registry` which is never set. Every call falls back to `{"clients": [], "topics": []}`. Operators have no visibility into which browser tabs are connected, how many events have been sent per client, or which event types are active. This makes SSE health debugging impossible without inspecting process memory.

**Root cause:** `sse_generator` (manager.py:258) appends/removes queues to/from `_sse_queues` but never writes to `app.state._sse_registry`. The registry dict is never initialized in `lifespan`.

**Approved design:**

**(A) Add module-level `_sse_registry` dict** (alongside `_sse_queues` at line 219):

```python
_sse_registry: dict = {"clients": [], "topics": {}}
```

**(B) `lifespan` — bind to `app.state`** (inside the `async with` block):

```python
app.state._sse_registry = _sse_registry
```

**(C) `sse_generator` — populate on connect, update on emit, clean up on disconnect**:

> **Build note:** This code block uses a single queue and is a standalone reference only. DP-03 (Pass 2 step 2.10) changes `_sse_queues` to `list[tuple[crit_q, bulk_q]]`. When implementing in Pass 3, use the **merged three-way form** in the DP-37 section — do NOT apply this single-queue block after DP-03 has landed.

```python
# manager.py:258-288 — AFTER
async def sse_generator(request: Request, strategy_filter: Optional[str] = None) -> AsyncGenerator[str, None]:
    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    client_id = str(id(queue))
    client_entry = {
        "id":           client_id,
        "ip":           (request.client.host if request.client else ""),
        "ua":           request.headers.get("user-agent", "")[:120],
        "connected_at": time.time(),
        "sent":         0,
    }
    with _sse_lock:
        _sse_queues.append(queue)
        _sse_registry["clients"].append(client_entry)
    try:
        while True:
            if await request.is_disconnected():
                break
            try:
                msg = await asyncio.wait_for(queue.get(), timeout=20.0)
                if strategy_filter:
                    payload = msg.get("payload", {})
                    sid = payload.get("strategy_id") or payload.get("id")
                    if sid and sid != strategy_filter:
                        continue
                event_type = str(msg.get("type") or "message")
                data_obj = msg.get("payload", msg)
                yield f"event: {event_type}\ndata: {json.dumps(data_obj)}\n\n"
                client_entry["sent"] += 1
                topic = _sse_registry["topics"].setdefault(
                    event_type, {"topic": event_type, "evt_per_s": 0.0, "last_evt": 0.0, "clients": 0}
                )
                topic["last_evt"] = time.time()
                topic["clients"] = len(_sse_registry["clients"])
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"
    finally:
        with _sse_lock:
            if queue in _sse_queues:
                _sse_queues.remove(queue)
            _sse_registry["clients"] = [c for c in _sse_registry["clients"] if c["id"] != client_id]
```

**(D) `admin_sse_clients` endpoint (line 4643)** — update topics iteration from list to dict values:

```python
# BEFORE
for t in reg.get("topics", []):
# AFTER
topics_src = reg.get("topics", {})
for t in (topics_src.values() if isinstance(topics_src, dict) else topics_src):
```

**Files changed:**

- `nui/manager/manager.py:219` — add `_sse_registry: dict = {"clients": [], "topics": {}}`
- `nui/manager/manager.py` lifespan — add `app.state._sse_registry = _sse_registry`
- `nui/manager/manager.py:258-288` — rewrite `sse_generator` with registry population
- `nui/manager/manager.py:4652` — fix topics iteration in `admin_sse_clients`

**Verification:**

```bash
# Open the NUI in a browser tab (connects SSE), then:
curl -s http://localhost:8095/api/v1/admin/sse_clients -b "<session>" | python3 -m json.tool
# → {"clients": [{"id": "...", "ip": "127.0.0.1", "connected_at": ..., "sent": N}], "topics": {...}}
```

**Rollback:** Revert the four `manager.py` sections; remove `_sse_registry`.

**Dependencies:** DP-03 (two-queue rewrite) must land first (Pass 2 step 2.11). The merged `sse_generator` in DP-37 is the authoritative implementation combining DP-03 + DP-36 + DP-37 — see DP-37 section.

**Deployment constraint:** The registry is stored in a module-level dict and bound to `app.state`. This works correctly only in **single-process** mode (`uvicorn --workers 1`, which is the current deployment). In multi-process mode each worker maintains its own registry; `/admin/sse_clients` will return only the clients connected to the worker that handles the request. Do not add `--workers N` (N > 1) without migrating the registry to Redis.

---

## DP-37 · INT-AUDIT-035 — SSE stream lacks `id:` / `retry:` directives; no reconnect replay

**Finding:** `sse_generator` (manager.py:282) yields only `event:` and `data:` fields. It never emits:

1. An `id:` field — so `EventSource.lastEventId` is always `""` and the browser sends no `Last-Event-ID` header on reconnect.
2. A `retry:` directive — browser uses its default reconnect interval (~3 s) instead of a server-tuned value.

Without `id:`, missed events during a brief network drop are permanently lost; the operator must do a manual full-page reload to resync.

**Root cause:** The EventSource spec (§9.2) requires `id:` for the browser to track stream position. Without it, reconnect replays nothing. `retry:` is optional but critical for production: the default 3 s is too aggressive under PG load, and the correct value should be at least 5 s.

**Approved design:**

*1. Import change (`manager.py:31`):*

```python
from collections import defaultdict, deque
```

*2. Module-level additions (after `_sse_metrics` block, ~line 232):*

```python
_sse_event_counter: int = 0          # global monotonic; only incremented in event-loop context
_sse_replay_buffer: deque = deque(maxlen=200)  # (evt_id, msg_dict) pairs; last 200 events
_SSE_RETRY_MS: int = 5_000           # browser reconnect hint in milliseconds
```

*3. `sse_generator` — FINAL MERGED FORM: DP-03 (two-queue) + DP-36 (registry) + DP-37 (id/retry/replay)*

**This is the authoritative implementation. The individual DP-03 and DP-36 `sse_generator` blocks are reference only — use this merged form when applying Pass 3 steps 3.44–3.48.**

```python
async def sse_generator(request: Request, strategy_filter: Optional[str] = None) -> AsyncGenerator[str, None]:
    global _sse_event_counter

    # DP-37: replay — parse Last-Event-ID sent by browser on reconnect
    last_id_hdr = request.headers.get("last-event-id", "").strip()
    last_seen_id = int(last_id_hdr) if last_id_hdr.isdigit() else -1

    # DP-03: two queues per subscriber; critical drained before bulk
    crit_q = asyncio.Queue(maxsize=50)
    bulk_q = asyncio.Queue(maxsize=500)

    # DP-36: registry entry for /admin/sse_clients
    client_id = str(id(crit_q))
    client_entry = {
        "id":           client_id,
        "ip":           (request.client.host if request.client else ""),
        "ua":           request.headers.get("user-agent", "")[:120],
        "connected_at": time.time(),
        "sent":         0,
    }

    with _sse_lock:
        _sse_queues.append((crit_q, bulk_q))           # DP-03: tuple, not single Queue
        _sse_registry["clients"].append(client_entry)  # DP-36

    _last_keepalive = time.time()

    try:
        # DP-37: reconnect hint
        yield f"retry: {_SSE_RETRY_MS}\n\n"

        # DP-37: replay missed events
        for evt_id, msg in list(_sse_replay_buffer):
            if evt_id <= last_seen_id:
                continue
            if strategy_filter:
                payload = msg.get("payload", {})
                sid = payload.get("strategy_id") or payload.get("id")
                if sid and sid != strategy_filter:
                    continue
            event_type = str(msg.get("type") or "message")
            yield f"id: {evt_id}\nevent: {event_type}\ndata: {json.dumps(msg.get('payload', msg))}\n\n"

        while True:
            if await request.is_disconnected():
                break

            # DP-03: drain critical queue first (non-blocking), then wait on bulk
            msg = None
            try:
                msg = crit_q.get_nowait()
            except asyncio.QueueEmpty:
                pass
            if msg is None:
                try:
                    msg = await asyncio.wait_for(bulk_q.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    # Re-check critical before deciding to keepalive
                    try:
                        msg = crit_q.get_nowait()
                    except asyncio.QueueEmpty:
                        if time.time() - _last_keepalive >= 20.0:
                            yield ": keepalive\n\n"
                            _last_keepalive = time.time()
                        continue

            if msg is None:
                continue

            # Strategy filter
            if strategy_filter:
                payload = msg.get("payload", {})
                sid = payload.get("strategy_id") or payload.get("id")
                if sid and sid != strategy_filter:
                    continue

            event_type = str(msg.get("type") or "message")
            data_obj = msg.get("payload", msg)

            # DP-37: monotonic id + replay buffer (event-loop context — race-free)
            _sse_event_counter += 1
            _sse_replay_buffer.append((_sse_event_counter, msg))

            # DP-36: registry update
            client_entry["sent"] += 1
            topic = _sse_registry["topics"].setdefault(
                event_type, {"topic": event_type, "evt_per_s": 0.0, "last_evt": 0.0, "clients": 0}
            )
            topic["last_evt"] = time.time()
            topic["clients"] = len(_sse_registry["clients"])

            _last_keepalive = time.time()
            yield f"id: {_sse_event_counter}\nevent: {event_type}\ndata: {json.dumps(data_obj)}\n\n"

    finally:
        with _sse_lock:
            # DP-03: remove by crit_q identity (tuple list)
            _sse_queues[:] = [(c, b) for (c, b) in _sse_queues if c is not crit_q]
            # DP-36: remove registry entry
            _sse_registry["clients"] = [c for c in _sse_registry["clients"] if c["id"] != client_id]
```

**Key differences from individual DP code blocks:**
- Queue: `(crit_q, bulk_q)` tuple appended — not single `Queue` (DP-03 structure)
- Drain: `crit_q.get_nowait()` first, then `bulk_q.get(timeout=0.5)` — not `queue.get(timeout=20.0)`
- Keepalive: time-gated at 20s — fires every 20s of inactivity even though drain loop polls every 0.5s
- Finally: removes by `crit_q` identity from tuple list — not `queue in _sse_queues` remove

**Thread safety:** `_sse_event_counter` and `_sse_replay_buffer` are only mutated inside `sse_generator`, which is an async coroutine running in the asyncio event loop. Asyncio is single-threaded; the `_sse_event_counter += 1` and `_sse_replay_buffer.append(...)` lines are non-suspending synchronous operations — no `await` between them — so concurrent generator instances cannot interleave at that point. Race-free without an extra lock.

**Replay window:** 200 events × ~200 bytes avg ≈ 40 KB in-memory. Covers a ~60-second gap at typical broadcast cadence. Events older than the buffer window are not replayed; the client falls back to the normal initial-load cycle.

**Build note:** This DP is applied after DP-36's `sse_generator` rewrite (step 3.44). The final merged function incorporates both the registry tracking (DP-36) and the `id:`/`retry:`/replay logic (DP-37). Apply as a single integrated edit in Pass 3.

**Verification:**

```bash
# In browser DevTools → Network → EventStream tab: confirm each event line shows "id: N"
# Simulate drop: kill tab, reopen — SSE reconnect header should show Last-Event-ID: N
# Check replay: in manager.py add a logging line in the replay loop and watch logs
```

**Rollback:** Remove the three module-level vars, revert `from collections import defaultdict, deque` to `defaultdict` only, remove `retry:` yield, replay loop, and `id:` prefix from generator.

**Dependencies:** DP-36 `sse_generator` rewrite (step 3.44) must be applied first.

---

## DP-38 · INT-AUDIT-036 — Hourly backup retention: code says `KEEP=6`, all docs say `KEEP=24`

**Finding:** `scripts/pg-backup.sh:29` sets `KEEP=6` for the `hourly` tier. Every documentation site states 24:

- `pg-backup.sh:10` (header comment): `hourly  → keep 24`
- `docs/sys_docs/OPERATIONS.md:426`: `| hourly | 0 * * * * | newest 24 | ./backups/hourly/ |`
- `docs/sys_docs/OPERATIONS.md:473`: `backups/ — under ~10 GB (24×~450 MB hourly + 7 daily + 4 weekly)`
- `docs/DEPLOYMENT.md:384`: `| 0 * * * * | hourly | 24 |`
- `docs/DEPLOYMENT.md:934`: `bash scripts/pg-backup.sh hourly # → ./backups/hourly/, rotates 24`

**Impact:** Only 6 hourly dumps are kept instead of 24. A problem discovered 7 or more hours after it occurred cannot be restored to a pre-incident state using hourly backups. With KEEP=6, the effective hourly restore window is 6 hours, not the 24 hours (1 full day) that the documented RPO target requires.

**Decision: fix the code to `KEEP=24`.** All documentation already states 24; the intent is clear. 24 × ~450 MB ≈ 10.8 GB for hourly backups — within the documented `~10 GB` budget in OPERATIONS.md:473.

**Approved design:**

*`scripts/pg-backup.sh:29` — single line change:*

```bash
# Before
hourly)  KEEP=6  ;;

# After
hourly)  KEEP=24 ;;
```

No documentation changes needed — all three doc sites already state the correct value of 24.

**Verification:**

```bash
# After deploy, trigger a manual hourly backup and confirm rotation cap
bash scripts/pg-backup.sh hourly
ls -1 backups/hourly/ | wc -l   # should not exceed 24 after steady state
# In OPERATIONS.md and DEPLOYMENT.md, grep confirms "24" — no doc changes required
grep "KEEP" scripts/pg-backup.sh
# → hourly)  KEEP=24 ;;
```

**Rollback:** Revert `pg-backup.sh:29` `KEEP=24` → `KEEP=6` (restores the broken behaviour intentionally — no other change needed).

**Dependencies:** None. Standalone script fix; no manager restart required.

---

## DP-39 · INT-AUDIT-037 — `OPERATIONS.md §4` Path B/C reference non-existent `pg_restore` workflow; ignore `pgbackrest-restore.sh`

**Finding:** `OPERATIONS.md §4` (lines 222-261) describes Path B and Path C using manual `pg_restore` commands against `.dump` files. The platform ships `scripts/pgbackrest-restore.sh` — a hardened DESTRUCTIVE-CONFIRM wrapper around pgBackRest — but it is never referenced in the runbook. Path C ends with a placeholder: "Configure recovery_target_time + restart PG (full procedure: see PostgreSQL docs, 'Continuous Archiving and Point-in-Time Recovery')." This gives operators zero actionable guidance for PITR.

Specific problems:

- Path B calls `docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading --clean --if-exists < "$LATEST"` — uses the pg_dump tier, bypasses pgBackRest.
- Path C step 3 tells operators to "see PostgreSQL docs" with no command, no script reference, no target-time example.
- Neither path mentions the live-cluster overwrite confirmation prompt (`overwrite-live-cluster`) required by `pgbackrest-restore.sh --force`.

**Approved design — rewrite Path B and Path C in `docs/sys_docs/OPERATIONS.md`:**

The two blocks (lines 222-261) are replaced with the content below.

Replace the Path B block with:

```bash
# 1. Stop Postgres (script refuses to touch a running cluster)
docker compose stop postgres

# 2. Restore latest pgBackRest backup onto the live data dir
#    Script requires explicit confirmation phrase "overwrite-live-cluster"
bash scripts/pgbackrest-restore.sh \
    --target data/postgres/pgdata --force

# 3. Start Postgres (pgbackrest writes recovery.signal; PG replays to latest diff)
docker compose up -d postgres
sleep 15   # allow PG to finish WAL replay

# 4. Smoke test + restart manager
bash scripts/smoke-test.sh
docker compose restart manager
```

You lose at most 1 hour of data (RPO = latest diff backup age, typically ≤ 1 h).

Replace the Path C block with:

```bash
# 1. Stop Postgres
docker compose stop postgres

# 2. Set the target timestamp (UTC, ISO-8601 with offset)
TARGET_TIME="2026-05-01 12:00:00+00"

# 3. Restore to that point in time
bash scripts/pgbackrest-restore.sh \
    --target data/postgres/pgdata --force \
    --type=time \
    "--target-time=$TARGET_TIME"

# 4. Start Postgres — PG replays WAL up to TARGET_TIME, then pauses
docker compose up -d postgres
sleep 20

# 5. Promote out of recovery (PG 14+: pg_wal_replay_resume or target_action=promote)
docker exec -i nt-v3-postgres-1 psql -U nt_trading_ops -d nt_trading \
    -c "SELECT pg_wal_replay_resume();"

# 6. Smoke test + restart manager
bash scripts/smoke-test.sh
docker compose restart manager
```

RPO = granularity of archived WAL segments (archive_timeout=300 → ≤ 5 min).

**Build step:** Edit `docs/sys_docs/OPERATIONS.md:222-261` to replace both Path B and Path C blocks with the above text. No code changes.

**Verification:**

```bash
# Confirm both paths now reference pgbackrest-restore.sh
grep -n "pgbackrest-restore.sh" docs/sys_docs/OPERATIONS.md
# → lines in both Path B and Path C blocks

# Dry-run Path C against scratch (non-destructive — no --force on live cluster)
bash scripts/pgbackrest-restore.sh \
    --type=time --target-time="$(date -u +%Y-%m-%d\ %H:%M:%S+00)"
# → should restore to scratch dir and exit cleanly
```

**Rollback:** Revert the OPERATIONS.md Path B and Path C blocks to the previous `pg_restore`-based text. `pgbackrest-restore.sh` itself is unchanged.

**Dependencies:** pgBackRest repo must exist (`data/pgbackrest-repo/`) — created by WS-1 Stage 3. If pgbackrest repo is absent, Path B falls back to the pg_dump restore from `backups/hourly/` (document this caveat in the ops note added alongside the rewrite).

---

## DP-40 · INT-AUDIT-038 — No `MIGRATING_FROM_V2.md`; operator has no single-page guide for V2→V3 cutover sequence

**Finding:** Three operator scripts cover the V2→V3 migration lifecycle (`cutover-from-v2.sh`, `migrate-v2-data.sh`, `decommission-v2.sh`) and a detailed `MIGRATION/MASTER_CHECKLIST.md` exists, but there is no single `docs/MIGRATING_FROM_V2.md` guide that an operator can open and follow from first to last step. Without it, a new deployer must piece together the sequence from script comments and the 200+ item master checklist.

**Approved design — create `docs/MIGRATING_FROM_V2.md` with the following structure:**

The document is a new file at `docs/MIGRATING_FROM_V2.md`. It must cover exactly these sections (content is specified below; the actual implementation writes the file):

Section 1 — Overview: one-paragraph summary of the V2→V3 migration path; pointer to `MIGRATION/MASTER_CHECKLIST.md` for full audit items; states that V2 volumes are never auto-deleted.

Section 2 — Pre-flight (Phase 1): run `bash scripts/migrate-v2-data.sh` (idempotent data import — candles, funding rates, market caps; strategy/trade tables are NOT migrated); verify V3 is running stably for ≥ 72 h.

Section 3 — Cutover gate (Phase 2): `bash scripts/cutover-from-v2.sh` — walks 5-point checklist (V3 container health, strategy overlays, candle freshness, data import currency, soak hours). Must exit 0 before proceeding.

Section 4 — Decommission (Phase 3): `bash scripts/decommission-v2.sh [--remove]` — takes final V2 PG dump to `backups/v2-final/`, stops V2 containers, optionally removes containers+images, writes audit log entry. V2 data volumes are left intact for operator review.

Section 5 — Rollback: if V3 is unhealthy post-cutover, re-start V2 containers (`docker compose -f docker-compose.v2.yml up -d`); V2 data was never modified; V3 can be left running in parallel during assessment.

Section 6 — Verification checklist (inline):

```bash
# After migrate-v2-data.sh
docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
    -c "SELECT COUNT(*) FROM candles;"

# After cutover gate passes
bash scripts/cutover-from-v2.sh   # must exit 0

# After decommission
ls backups/v2-final/              # final dump present
docker ps | grep nautilus         # V2 containers gone (if --remove used)
```

**Build step:** Create new file `docs/MIGRATING_FROM_V2.md` with the six sections above. No code changes; no manager restart required.

**Rollback:** Delete the file (`git rm docs/MIGRATING_FROM_V2.md`). No runtime impact.

**Dependencies:** Scripts `cutover-from-v2.sh`, `migrate-v2-data.sh`, `decommission-v2.sh` must all exist (confirmed present in `scripts/`).

---

## DP-41 · INT-AUDIT-039 — Missing `postgres/rollback/00_cluster_config.rollback.sql`

**Finding:** Every `postgres/init/NN_*.sql` file has a corresponding `postgres/rollback/NN_*.rollback.sql` — except `00_cluster_config.sql`. That file sets four `ALTER SYSTEM` GUCs (`idle_in_transaction_session_timeout`, `log_lock_waits`, `deadlock_timeout`, `log_min_duration_statement`) and per-role timeout parameters for `nt_trading_ops`, `strategy_user`, and `backup_user`. Without a rollback file, an operator who needs to undo these cluster-level changes has no authoritative reference and may miss a setting.

**Approved design — create `postgres/rollback/00_cluster_config.rollback.sql`:**

```sql
-- 00_cluster_config.rollback.sql — undo 00_cluster_config.sql cluster GUC settings.
--
-- Resets ALTER SYSTEM parameters to PostgreSQL built-in defaults.
-- A PG reload is required; a restart is NOT required (all are reload-safe GUCs).
--
-- Per-role RESET removes session-level overrides set in 00_cluster_config.sql.
-- backup_user role is left in place (other grants may depend on it); its
-- settings are reset to defaults.

-- ─── Cluster-wide GUCs ────────────────────────────────────────────────────
ALTER SYSTEM RESET idle_in_transaction_session_timeout;
ALTER SYSTEM RESET log_lock_waits;
ALTER SYSTEM RESET deadlock_timeout;
ALTER SYSTEM RESET log_min_duration_statement;
SELECT pg_reload_conf();

-- ─── Per-role overrides ───────────────────────────────────────────────────
ALTER ROLE nt_trading_ops RESET statement_timeout;
ALTER ROLE nt_trading_ops RESET lock_timeout;

DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'strategy_user') THEN
    EXECUTE 'ALTER ROLE strategy_user RESET statement_timeout';
    EXECUTE 'ALTER ROLE strategy_user RESET idle_in_transaction_session_timeout';
    EXECUTE 'ALTER ROLE strategy_user RESET lock_timeout';
  END IF;
END
$$;

DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'backup_user') THEN
    EXECUTE 'ALTER ROLE backup_user RESET statement_timeout';
    EXECUTE 'ALTER ROLE backup_user RESET lock_timeout';
    -- Role is intentionally NOT dropped — other grants may depend on it.
    -- To fully remove: REVOKE pg_read_all_data FROM backup_user; DROP ROLE backup_user;
  END IF;
END
$$;

-- Verification:
-- SELECT name, setting, source FROM pg_settings
--   WHERE name IN ('idle_in_transaction_session_timeout','log_lock_waits',
--                  'deadlock_timeout','log_min_duration_statement');
-- SELECT rolname, rolconfig FROM pg_roles
--   WHERE rolname IN ('nt_trading_ops','strategy_user','backup_user');
```

**Build step:** Create new file `postgres/rollback/00_cluster_config.rollback.sql` with the SQL above. No manager restart required; no runtime impact until the operator explicitly runs this script.

**Verification:**

```bash
# Dry-run: syntax check only (no side effects)
docker exec -i nt-v3-postgres-1 psql -U postgres -d postgres \
    --no-psqlrc -v ON_ERROR_STOP=1 \
    -c "\set ECHO all" \
    < postgres/rollback/00_cluster_config.rollback.sql
```

**Rollback of rollback:** Re-apply `postgres/init/00_cluster_config.sql` (or `scripts/apply_pg_cluster_config.sh`) to restore the GUC settings.

**Dependencies:** `postgres/init/00_cluster_config.sql` must have been applied (the GUCs must exist to reset). Safe to run even if not all roles exist (DO blocks guard with IF EXISTS).

---

## DP-42 · INT-AUDIT-040 — No integrity check on dump file after `pg-backup.sh` writes it

**Finding:** `pg-backup.sh` moves the dump to the tier directory (line 104-105) and immediately rotates. If `pg_dump` inside the manager container truncated the file (e.g., OOM kill, disk-full, partial write), a corrupt `.dump` file silently enters the rotation ring and the previous good backup gets deleted.

**Approved design — add `pg_restore --list` smoke test via `docker exec` (no host client dependency):**

Insertion point: after `_log "ok: ${SIZE} bytes → $TIER_DIR/$TS_NAME"` (current line 105), before the rotation block (current line 107).

```bash
# 3b. Smoke-test dump TOC — catches truncated/corrupt dumps before rotation
PG_CTR=$(docker ps --filter "name=nt-v3-postgres" --format "{{.Names}}" 2>/dev/null | head -1)
if [[ -n "$PG_CTR" ]]; then
    if ! docker exec -i "$PG_CTR" pg_restore --list - \
            < "$TIER_DIR/$TS_NAME" > /dev/null 2>&1; then
        _log "ERROR: pg_restore --list failed — dump is corrupt or truncated; aborting rotation"
        rm -f "$TIER_DIR/$TS_NAME"
        exit 1
    fi
    _log "smoke: dump TOC verified via $PG_CTR"
else
    _log "WARN: postgres container not running — dump TOC check skipped"
fi
```

**Rationale for choices:**

- Docker exec into the existing postgres container avoids any host `postgresql-client` install requirement.
- Hard-fail + delete on corruption: a bad dump must not displace a good one from the rotation ring.
- Warn-and-continue when the container is absent: the dump may be valid; we can't check. The backup is kept so an operator can manually verify later.
- `pg_restore --list -` reads from stdin (pipe from host file) — no need to copy the file into the container.

**Build step:** Edit `scripts/pg-backup.sh:105-106` — insert the 10-line block above between the move-log line and the rotation comment.

**Verification:**

```bash
# Inject a corrupt dump and confirm the script rejects it
cp scripts/pg-backup.sh /tmp/pg-backup.sh.bak
echo "truncated" > /tmp/bad.dump
# Manually invoke the smoke-test block against /tmp/bad.dump — should exit 1
docker exec -i nt-v3-postgres-1 pg_restore --list - < /tmp/bad.dump
# → should fail (exit non-zero) since "truncated" is not a valid pg_dump TOC
```

**Rollback:** Remove the 10-line smoke-test block from `pg-backup.sh`.

**Dependencies:** Postgres container must be named with prefix `nt-v3-postgres` (confirmed: `nt-v3-postgres-1`).

---

## DP-43 · INT-AUDIT-041 — `backup-freshness-check.sh` has no notification path; stale backups go undetected

**Finding:** `backup-freshness-check.sh` runs on a cron schedule and checks whether the most recent backup is within the freshness threshold, but it only writes to stdout/stderr. If no `MAILTO` is configured in cron and no monitoring watches the exit code, a stale or missing backup produces zero operator alert.

**Approved design — Telegram relay notification (consistent with `cold-archive.sh` and `hot-tier-trim.sh`):**

On stale/missing backup, POST to the existing `nt-v3-telegram-relay` service at `http://nt-v3-telegram-relay:8101/alert`. The relay already holds Telegram credentials — the script needs no API key of its own. Only fire on failure — successful checks stay silent.

The script already has a stub at lines 89-94 for this purpose — replace it:

```bash
# Add near top of script (after FRESHNESS_* defaults, before ts()):
TELEGRAM_RELAY="${TELEGRAM_RELAY:-http://nt-v3-telegram-relay:8101/alert}"

telegram_alert() {
    local msg="$1"
    if command -v jq >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then
        curl -fsS --max-time 5 -X POST "$TELEGRAM_RELAY" \
            -H 'Content-Type: application/json' \
            -d "$(jq -nc --arg m "[backup-freshness] $msg" '{message:$m}')" \
            >/dev/null 2>&1 || echo "$(ts) WARN: Telegram alert failed (relay down?)" >&2
    fi
}

# Replace the stub block at lines 89-94:
    if [[ "${BACKUP_FRESHNESS_TELEGRAM:-0}" == "1" ]]; then
        telegram_alert "${ALERT}stanza=${STANZA}"
    fi
```

The `|| echo ... >&2` pattern (not `|| true`) matches `hot-tier-trim.sh:182` — relay failures log a warning but never mask the primary exit code.

**Correction note:** Original plan proposed direct Telegram API call with `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID`. This is wrong — the codebase routes bash-script alerts through `nt-v3-telegram-relay` (see `cold-archive.sh:183`, `hot-tier-trim.sh:179`). The relay owns the credentials. Direct API calls also have the wrong env var name (`TELEGRAM_BOT_TOKEN` vs `TELEGRAM_TOKEN` used by `notifications.py:45`).

**Build step:** Edit `scripts/backup-freshness-check.sh` — add `TELEGRAM_RELAY` default and `telegram_alert()` after line 18 (after FRESHNESS_* defaults), then replace the stub block at lines 89-94 with the actual relay call.

**Verification:**

```bash
# Must run inside nt-v3-backup-scheduler container or on nautilus-net (relay is not exposed to host):
BACKUP_FRESHNESS_TELEGRAM=1 FRESHNESS_FULL_DAYS=0 FRESHNESS_DIFF_DAYS=0 \
  bash scripts/backup-freshness-check.sh
# → Telegram alert via relay; script exits 1
```

**Rollback:** Remove `TELEGRAM_RELAY` default, `telegram_alert()` function, replace relay call with stub comment. Script reverts to stdout-only.

**Dependencies:** `nt-v3-telegram-relay` reachable on `nautilus-net` (script runs in `nt-v3-backup-scheduler` container per script header). `jq` and `curl` must be in the container image (both already present — `cold-archive.sh` and `hot-tier-trim.sh` use both). Opt-in gate `BACKUP_FRESHNESS_TELEGRAM=1` retained from the original design.

---

## DP-44 · INT-AUDIT-042 — JWT logout does not invalidate issued tokens; tokens remain valid until expiry

**Priority:** P1 — security gap (session hijack window = token TTL)

**Risk:**
`POST /api/v1/token/logout` clears the browser cookie but does not invalidate the token server-side. A captured access token (from a shared browser session, log leak, or clipboard) continues to authenticate requests until `exp`. The refresh token (30-day TTL, path-scoped HttpOnly cookie) is also not revoked — an attacker with it can mint fresh access tokens indefinitely post-logout. The current JWT payload `{"sub": "admin", "exp": ..., "type": "access"}` has no `jti` claim, so there is no per-token identifier to revoke.

**Binance API key threat model (confirmed by cross-check 2026-05-09):**
The NUI manager has **zero access** to Binance API credentials. Keys live only in Docker secrets mounted into strategy containers (`/run/secrets/binance_api_key`). A compromised JWT gives an attacker access to trade/position view + command issuance (halt, reconcile, etc.) — NOT Binance API keys. JWT revocation is therefore a session security measure only. Binance key rotation is a separate path: update `./secrets/binance_{demo,live}_api_key.secret`, then `docker compose restart <strategy>`. The two auth boundaries are fully independent.

**Root cause:**
`NTBus.logout()` at `nt_data.js:1265` clears cookies client-side only — no server call. There is no `/api/v1/token/logout` endpoint in the codebase. Access and refresh tokens have no `jti` claim, so server-side revocation is impossible without one.

**Adversarial audit findings — 8 bugs in original plan design:**

| # | Bug | Impact |
|---|-----|--------|
| B1 | `redis` package missing from `requirements.txt` | Container crash at startup (ModuleNotFoundError) |
| B2 | Plan uses `python-jose` JWT API (`jwt.encode`, `jwt.decode`, `SECRET_KEY`, `ALGORITHM`) — auth.py uses a custom HMAC-SHA256 implementation; these symbols do not exist | TypeError at runtime |
| B3 | Plan changes `verify_token(token, token_type)` to `verify_token(token, redis_client)` — breaks callers at `auth.py:193` and `manager.py:673` which pass `"access"` / `"refresh"` strings as second arg | AttributeError: 'str' has no attribute 'exists' |
| B4 | Manager service in `docker-compose.yml` missing `REDIS_HOST`/`REDIS_PORT` env vars and `depends_on: redis` | Manager starts before Redis; first revocation check fails |
| B5 | `_redis_client` lazy singleton not thread-safe — concurrent requests race through `if _redis_client is None` | Silent duplicate connections |
| B6 | Refresh token (30-day TTL) not revoked on logout — attacker with captured refresh cookie can re-mint access tokens indefinitely | Session resurrection after logout |
| B7 | `delete_cookie()` calls omit `path=` parameter — cookies were set with `path="/"` (session/CSRF) and `path="/api/v1/token"` (refresh); deleting without matching path leaves cookies alive | Logout appears to succeed but cookies remain |
| B8 | Logout endpoint missing `_csrf=Depends(require_csrf_token)` — every other state-changing endpoint has it | CSRF-forced-logout attack; inconsistent with project standard |

**Approved design — corrected across all 8 bugs:**

---

### Step 1 — `requirements.txt`: add redis-py

**File:** `nui/manager/requirements.txt`

```
fastapi==0.115.0
uvicorn[standard]==0.30.0
psutil==5.9.8
python-jose[cryptography]==3.3.0
passlib[bcrypt]==1.7.4
psycopg2-binary>=2.9.9
redis>=4.6.0
```

**Why `>=4.6.0`:** `setex` + `decode_responses=True` + connection-timeout param available since 4.x. Pin floor only — allows patch upgrades without rebuild. Other NT-V3 services (`ops/health-monitor/health_monitor.py:27`, `services/cdc-translator/translator.py:23`) already use redis-py with no pinned version; this is consistent.

---

### Step 2 — `auth.py`: add `jti` to existing `create_token` (custom HMAC path only)

**File:** `nui/manager/auth.py:127-140`

The actual implementation uses a handrolled HMAC-SHA256 JWT — NOT python-jose. `verify_token` signature must NOT change. Only add `"jti": secrets.token_hex(16)` to the payload dict (the `secrets` module is already imported at line 13).

```python
# BEFORE (auth.py:127-140):
def create_token(payload: dict, token_type: str = "access") -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    if token_type == "access":
        ttl = _ACCESS_TOKEN_TTL
    else:
        ttl = _REFRESH_TOKEN_TTL
    exp = time.time() + ttl
    body = _b64url(json.dumps({**payload, "exp": exp, "type": token_type}, separators=(",", ":")).encode())
    sig = _b64url(hmac.new(UI_SECRET.encode(), f"{header}.{body}".encode(), "sha256").digest())
    return f"{header}.{body}.{sig}"

# AFTER — add jti only; everything else unchanged:
def create_token(payload: dict, token_type: str = "access") -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    if token_type == "access":
        ttl = _ACCESS_TOKEN_TTL
    else:
        ttl = _REFRESH_TOKEN_TTL
    exp = time.time() + ttl
    body = _b64url(json.dumps(
        {**payload, "jti": secrets.token_hex(16), "exp": exp, "type": token_type},
        separators=(",", ":"),
    ).encode())
    sig = _b64url(hmac.new(UI_SECRET.encode(), f"{header}.{body}".encode(), "sha256").digest())
    return f"{header}.{body}.{sig}"
```

**`verify_token` — no changes.** It already decodes the payload dict; `jti` will be present in the returned dict for callers to use. The revocation check belongs in the auth wrapper (Step 3), not here.

---

### Step 3 — `manager.py`: Redis singleton + revocation wrapper + logout endpoint

**File:** `nui/manager/manager.py`

#### 3a. Module-level imports and globals (add near `_pg_conn = None`)

```python
try:
    import redis as _redis_lib
    _REDIS_AVAILABLE = True
except ImportError:
    _redis_lib = None
    _REDIS_AVAILABLE = False

_redis_revoke: "object | None" = None   # redis.Redis, assigned in lifespan
_REVOKE_PREFIX = "nui:revoked:"
```

The try/except import guard allows the manager to start and serve all non-auth routes even if redis-py is somehow missing from the image — auth endpoints will simply fail-open on revocation checks (logged as warnings). This will not happen in production (requirements.txt ensures the package exists) but makes the startup path defensive.

#### 3b. Lifespan startup (add after `_pg_conn = _init_pg_conn()`)

```python
# Redis revocation client — DB 1 (DB 0 is NT-core MsgBus)
if _REDIS_AVAILABLE:
    try:
        _redis_revoke = _redis_lib.Redis(
            host=os.environ.get("REDIS_HOST", "nt-v3-redis"),
            port=int(os.environ.get("REDIS_PORT", 6379)),
            db=int(os.environ.get("REDIS_REVOKE_DB", 1)),
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        _redis_revoke.ping()   # fail fast at startup, not on first request
        log.info("[auth] Redis revocation store connected (DB 1)")
    except Exception as exc:
        log.warning(f"[auth] Redis revocation store unavailable — fail-open: {exc}")
        _redis_revoke = None
```

**Redis DB isolation:** DB 1 is dedicated to the revocation set. DB 0 is the NT-core strategy MsgBus. This prevents cross-contamination and allows independent flush (`redis-cli -n 1 FLUSHDB`) during maintenance without affecting live strategy message delivery.

#### 3c. Revocation-aware auth dependency (replaces `require_auth` where used)

```python
def _require_authed(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """require_auth + JTI revocation check. Fail-open if Redis is unavailable."""
    payload = require_auth(credentials=credentials, session_token=session_token)
    jti = payload.get("jti")
    if jti and _redis_revoke is not None:
        try:
            if _redis_revoke.exists(f"{_REVOKE_PREFIX}{jti}"):
                raise HTTPException(status_code=401, detail="Token revoked")
        except HTTPException:
            raise
        except Exception as exc:
            log.warning(f"[auth] Redis revocation check failed (fail-open): {exc}")
    return payload
```

**Rollout — all 85 `Depends(require_auth)` sites in `manager.py`:**
`require_auth` itself is unchanged — `_require_authed` wraps it so no plain-function callers break.

Apply as a bulk sed after adding `_require_authed` to the file:
```bash
# Dry-run: count replacements
grep -c 'Depends(require_auth)' nui/manager/manager.py
# → 85

# Apply (macOS sed needs '' after -i; Linux sed does not):
sed -i 's/Depends(require_auth)/Depends(_require_authed)/g' nui/manager/manager.py

# Verify no stray require_auth Depends remain:
grep 'Depends(require_auth)' nui/manager/manager.py | grep -v '_require_authed'
# → (empty)
```
**Exception:** `_check_strategy_exists(sid, _auth=Depends(require_auth))` at line 204 — change to `_require_authed` as well; the `_auth` result is unused (auth-gate only).

**Fail-open policy:** If Redis is down, `_redis_revoke` is `None` (set in lifespan) and the check is skipped entirely. A Redis outage must not lock operators out of the dashboard — especially during incident response. The logout write failure is also non-fatal (logged).

#### 3d. Logout endpoint (new, add after `/api/v1/token/refresh`)

```python
@app.post("/api/v1/token/logout")
def logout(
    request: Request,
    response: Response,
    _: dict = Depends(_require_authed),
    _csrf: None = Depends(require_csrf_token),
    refresh_cookie: Optional[str] = Cookie(default=None, alias=_REFRESH_COOKIE),
):
    """Invalidate the current session: revoke both JTIs in Redis, clear all cookies."""
    tokens_to_revoke: list[tuple[str, float]] = []

    # Access token JTI + exp from the already-verified payload
    access_jti = _.get("jti")
    access_exp = _.get("exp", 0)
    if access_jti:
        tokens_to_revoke.append((access_jti, float(access_exp)))

    # Refresh token JTI — decode without requiring CSRF (path-scoped cookie)
    if refresh_cookie:
        try:
            refresh_payload = verify_token(refresh_cookie, "refresh")
            refresh_jti = refresh_payload.get("jti")
            refresh_exp = refresh_payload.get("exp", 0)
            if refresh_jti:
                tokens_to_revoke.append((refresh_jti, float(refresh_exp)))
        except HTTPException:
            pass   # expired/invalid refresh token — nothing to revoke

    # Write revocation entries (TTL = remaining token lifetime)
    if _redis_revoke is not None:
        for jti, exp in tokens_to_revoke:
            try:
                ttl = max(1, int(exp - time.time()))
                _redis_revoke.setex(f"{_REVOKE_PREFIX}{jti}", ttl, "1")
            except Exception as exc:
                log.warning(f"[auth] Redis revoke write failed for jti={jti[:8]}…: {exc}")

    # Delete cookies with the exact paths they were set with
    response.delete_cookie(_SESSION_COOKIE,  path="/")
    response.delete_cookie(_CSRF_COOKIE,     path="/")
    response.delete_cookie(_REFRESH_COOKIE,  path=_REFRESH_COOKIE_PATH)

    _write_audit_log_standalone("logout", actor=_.get("sub", "web_ui"))
    return {"ok": True}
```

Helper for fire-and-forget audit from endpoints that don't hold an open `get_db()`:
```python
def _write_audit_log_standalone(action: str, actor: str = "web_ui",
                                strategy_id: str = None, detail: str = "") -> None:
    try:
        with get_db() as db:
            _write_audit_log(db, time.time(), "web_ui", actor, strategy_id,
                             action, None, "success", detail)
    except Exception as exc:
        log.debug(f"[audit] standalone write failed: {exc}")
```

---

### Step 4 — `docker-compose.yml`: wire Redis into manager service

**File:** `docker-compose.yml` — manager service block

```yaml
# Add to manager service:
depends_on:
  postgres:
    condition: service_healthy
  redis:                          # ADD
    condition: service_healthy    # ADD

environment:
  # ... existing vars ...
  REDIS_HOST:      nt-v3-redis   # ADD
  REDIS_PORT:      "6379"        # ADD
  REDIS_REVOKE_DB: "1"           # ADD — DB 1 isolated from MsgBus DB 0
```

---

### Step 5 — `nt_data.js`: update `NTBus.logout()` to call server endpoint

**File:** `nui/manager/static/v3/data/nt_data.js:1265-1271`

```javascript
// BEFORE — client-side cookie clear only, no server call:
logout: function () {
  _accessToken = null;
  _refreshToken = null;
  document.cookie = "nautilus_session=; Max-Age=0; Path=/";
  document.cookie = "nautilus_csrf=; Max-Age=0; Path=/";
  showLoginOverlay("Logged out");
},

// AFTER — POST to server first, server deletes cookies authoritatively:
logout: function () {
  var csrfVal = _getCsrfToken();   // reads nautilus_csrf cookie
  apiFetch("/api/v1/token/logout", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfVal },
    body: JSON.stringify({}),
  })
  .catch(function () {})   // best-effort — clear client state regardless
  .finally(function () {
    _accessToken  = null;
    _refreshToken = null;
    // Cookies are deleted server-side; clear client copies as fallback
    document.cookie = "nautilus_session=; Max-Age=0; Path=/";
    document.cookie = "nautilus_csrf=; Max-Age=0; Path=/";
    showLoginOverlay("Logged out");
  });
},
```

**Note:** `_getCsrfToken()` must read the `nautilus_csrf` cookie value. Confirm the helper exists in `nt_data.js` before implementation; add it if missing:
```javascript
function _getCsrfToken() {
  var m = document.cookie.match(/(?:^|;\s*)nautilus_csrf=([^;]*)/);
  return m ? decodeURIComponent(m[1]) : "";
}
```

---

### Files touched

| File | Change |
|------|--------|
| `nui/manager/requirements.txt` | Add `redis>=4.6.0` |
| `nui/manager/auth.py:127-140` | Add `"jti": secrets.token_hex(16)` to `create_token` payload |
| `nui/manager/manager.py` | Add Redis import guard, `_redis_revoke` global, lifespan init, `_require_authed` wrapper, `logout` endpoint, `_write_audit_log_standalone` helper |
| `nui/manager/manager.py` — all `Depends(require_auth)` | Replace with `Depends(_require_authed)` |
| `docker-compose.yml` | Add `depends_on: redis`, `REDIS_HOST`, `REDIS_PORT`, `REDIS_REVOKE_DB` to manager service |
| `nui/manager/static/v3/data/nt_data.js:1265-1271` | Update `NTBus.logout()` to POST to server |

**Image rebuild required:** Yes — `requirements.txt` changed. Run `docker compose build nt-v3-manager && docker compose up -d nt-v3-manager`.

---

### Rollback

```bash
# 1. Flush revocation DB (all tokens become valid again)
redis-cli -n 1 FLUSHDB

# 2. Revert auth.py — remove jti from create_token
# 3. Revert manager.py — remove _redis_revoke, _require_authed, logout endpoint
# 4. Revert nt_data.js — restore original NTBus.logout()
# 5. Revert docker-compose.yml — remove REDIS_HOST/PORT/DB + depends_on redis
# 6. Rebuild: docker compose build nt-v3-manager && docker compose up -d nt-v3-manager
```

Tokens revert to expiry-only invalidation. No schema changes; no PG migration needed.

---

### Verification

```bash
# 1. Login and capture token
TOKEN=$(curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"password":"'$(cat /home/neelesh/NT-V3/secrets/nautilus_ui_password.secret)'"}' \
  http://localhost:8096/api/v1/token/login | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

# 2. Verify auth works
curl -sf -H "Authorization: Bearer $TOKEN" http://localhost:8096/api/v1/version

# 3. Decode JTI from token (base64 middle segment)
echo $TOKEN | cut -d. -f2 | python3 -c "import sys,base64,json; print(json.loads(base64.urlsafe_b64decode(sys.stdin.read().strip()+'==')))"
# → {"sub": "admin", "jti": "<32-hex-chars>", "exp": ..., "type": "access"}

# 4. Logout (requires CSRF token)
CSRF=$(curl -sc /tmp/c.txt -X POST -H 'Content-Type: application/json' \
  -d '{"password":"'$(cat /home/neelesh/NT-V3/secrets/nautilus_ui_password.secret)'"}' \
  http://localhost:8096/api/v1/token/login > /dev/null && \
  grep nautilus_csrf /tmp/c.txt | awk '{print $7}')
curl -sf -b /tmp/c.txt -X POST -H "X-CSRF-Token: $CSRF" http://localhost:8096/api/v1/token/logout

# 5. Confirm same token now 401
curl -s -o /dev/null -w "%{http_code}" -H "Authorization: Bearer $TOKEN" \
  http://localhost:8096/api/v1/version
# → 401

# 6. Confirm Redis entry
redis-cli -n 1 KEYS "nui:revoked:*"
# → one entry per revoked JTI

# 7. Redis down — manager still serves requests (fail-open)
docker stop nt-v3-redis
curl -sf -H "Authorization: Bearer $(new_token)" http://localhost:8096/api/v1/version
# → 200 (not locked out)
docker start nt-v3-redis
```

**Dependencies:** Redis must be running before manager restart (enforced by `depends_on: redis: condition: service_healthy`). No PG schema changes. No SQLite migration.

---

## DP-45 · INT-AUDIT-043+ — Minor findings batch: Pydantic models, status codes, path param regex

**Finding:** Four low-severity audit items bundled into a single build step:

**A — Typed Pydantic request bodies (write-path endpoints only):** Several write-path POST endpoints accept bare `dict` or untyped `body: dict = Body(...)`. Missing type validation allows malformed payloads to reach business logic.

Scope (5 endpoints): `kill_switch`, `modify_stop`, `add_lock`, `add_notification`, `recon_adopt`.

Pattern — replace:
```python
async def modify_stop(sid: str, body: dict = Body(...), _=Depends(require_auth)):
```
with:
```python
class ModifyStopRequest(BaseModel):
    new_sl: float
    trade_id: int

async def modify_stop(sid: str, body: ModifyStopRequest, _=Depends(require_auth)):
```

Models live inline above their endpoint (no separate file needed for 5 models).

**B — Status code standardisation (resource-creating POSTs only):** `add_lock` and `add_notification` return `200` on successful creation. Correct code is `201 Created`.

```python
@app.post("/api/v1/strategies/{sid}/locks", status_code=201)
@app.post("/api/v1/notifications", status_code=201)
```

Existing `200` endpoints (`kill_switch`, `modify_stop`) remain `200` — they mutate state but don't create a new addressable resource.

**C — Path param regex tighten (`{sid}` and `{name}`):** FastAPI's `Path(pattern=...)` restricts the character set before any business logic runs.

```python
from fastapi import Path as FPath

# On all routes using {sid}:
sid: str = FPath(..., pattern=r"^[A-Za-z0-9_-]{1,64}$")

# On routes using {name} (e.g. /notifications/{name}):
name: str = FPath(..., pattern=r"^[A-Za-z0-9_.\-]{1,128}$")
```

The existing `_get_strategy_or_404` check remains — the regex is a fast pre-gate, not a replacement.

**D — Envelope discipline (forward-only policy):** Existing endpoints keep their current response shape. New endpoints added in this wave (DP-28 `modify_stop`, DP-29 recon endpoints) must return `{"ok": bool, "data": ..., "error": str|null}`. No retrofitting of legacy endpoints in this DP.

**Build steps:**

| Step | Item | File | Action |
|---|---|---|---|
| Pass 2 | DP-45A | `manager.py` — 5 write endpoints | Add inline Pydantic request models; update function signatures |
| Pass 2 | DP-45B | `manager.py:add_lock, add_notification` | `status_code=201` decorator arg |
| Pass 2 | DP-45C | `manager.py` — all `{sid}` and `{name}` path params | Add `FPath(..., pattern=...)` |
| Pass 2 | DP-45D | `manager.py` — DP-28/29 new endpoints | Confirm `{"ok", "data", "error"}` envelope (no legacy changes) |

**Verification:**

```bash
# A: send malformed body to modify_stop — expect 422 Unprocessable Entity
curl -s -b /tmp/c.txt -X POST \
    http://localhost:8096/api/v1/strategies/S11/modify_stop \
    -H 'Content-Type: application/json' \
    -d '{"new_sl": "not-a-number"}'
# → HTTP 422

# B: HEAD add_lock — confirm 201 on success
# C: request sid with illegal chars — expect 422 before hitting business logic
curl -s -b /tmp/c.txt \
    "http://localhost:8096/api/v1/strategies/../../etc/passwd/status"
# → HTTP 422 (path regex rejects before routing)
```

**Rollback:** Remove inline Pydantic models (revert to `dict`), remove `status_code=201` args, remove `FPath` patterns.

**Dependencies:** None. Purely additive FastAPI annotations; no schema migrations.

---

## Build Sequence

All 45 approved items group into 3 build passes. Design lock complete.

### Pass 1 — Database migration (isolated commit, run with manager stopped)

| Step | Item | File | Action |
|---|---|---|---|
| 1.1 | DP-01 | `postgres/init/35_audit_log_immutability.sql` | Create new file |
| 1.2 | DP-01 | Run migration as `postgres` superuser | `psql -U postgres < 35_audit_log_immutability.sql` |
| 1.3 | DP-01 | `nui/manager/commands.py:160-163` | Reaper Path A: reset UPDATE → amendment INSERT (DP-01 Path A) |
| 1.4 | DP-01 | `nui/manager/commands.py:176-182` | Reaper Path B: failed UPDATE → amendment INSERT + guard (DP-01 Path B — supersedes DP-19) |
| 1.5 | DP-38 | `scripts/pg-backup.sh:29` | `KEEP=6` → `KEEP=24` for hourly tier |
| 1.6 | DP-39 | `docs/sys_docs/OPERATIONS.md:222-261` | Replace Path B + Path C blocks with pgbackrest-restore.sh runbook |
| 1.7 | DP-40 | `docs/MIGRATING_FROM_V2.md` | Create new file — 6-section operator guide for V2→V3 migration |
| 1.8 | DP-41 | `postgres/rollback/00_cluster_config.rollback.sql` | Create new file — ALTER SYSTEM RESET + per-role RESET |
| 1.9 | DP-42 | `scripts/pg-backup.sh:105-106` | Insert 10-line `pg_restore --list` smoke-test block after move-log line |
| 1.10 | DP-43 | `scripts/backup-freshness-check.sh` | Add `telegram_alert()` relay helper + call in failure branch |

Commit: `"[3.x.y] DP-01/38/39/40/41/42/43: audit log + retention + pgbackrest runbook + V2 guide + cluster rollback + backup smoke-test + Telegram alert"`

### Pass 2 — Backend only (manager.py + pg_endpoints.py + db.py + Dockerfile, one commit)

| Step | Item | File | Action |
|---|---|---|---|
| 2.1 | DP-06 | `manager.py` ~line 200 | Add `_last_pg_poll_ok_ts` module float |
| 2.2 | DP-06 | `manager.py` `_db_change_broadcaster` | Add to `global` line + timestamp update |
| 2.3 | DP-06 | `manager.py` ~line 740 | Add `/api/v1/healthz` endpoint |
| 2.4 | DP-06 | `nui/manager/Dockerfile:72-73` | Update HEALTHCHECK |
| 2.5 | DP-08 | `manager.py` `/profit` endpoint | Add calmar + max_drawdown to response |
| 2.6 | DP-04 | `manager.py` `force_exit` | Add HTTP 422 guard for `ordertype=limit` |
| 2.7 | DP-10 | `manager.py` `/equity` endpoint | Add `range` param + dual-path DISTINCT ON / raw SQL |
| 2.8 | DP-09 | `strategies/shared/nui_bridge_actor.py:_update_live_trade_close_fields` (**Nautilus_Strategies repo — separate commit + container rebuild**) | Add `pnl_usdt` + `fee_usdt` to PositionClosed UPDATE: extract from `event.realized_pnl` and `commissions_json`; no changes to `pg_endpoints.py` or `db.py` |
| 2.9 | DP-09 | *(merged into 2.8)* | *(removed — both columns written in single UPDATE)* |
| 2.10 | DP-13 | `manager.py:1960` | Add `target != "HALTED" and` guard to `set_risk_state` capability check |
| 2.11 | DP-03 | `manager.py:219,235-256,258-288` | Two-queue SSE rewrite (`_sse_queues` type + `_broadcast_sse` + `sse_generator`) — **must precede DP-14** |
| 2.12 | DP-14 | `manager.py` after line 1962 | Add `POST /api/v1/kill-switch` atomic endpoint |
| 2.13 | DP-18 | `pg_endpoints.py:64-89` | Capture `pool = self._pool` once at top of `connection()`; use for both `getconn` and `putconn` |
| 2.14 | DP-22 | `manager.py:4306-4322` | Replace `get_db()+executescript()` with `_pg_conn.connection()+cur.execute(full_file)` |
| 2.15 | DP-23 | `scripts/pg-backup.sh:51` | `NUI_PORT` default `8096` → `8095` |
| 2.16 | DP-23 | `scripts/rotate_nui_password.sh:30` | `PORT` default `8096` → `8095` |
| 2.17 | DP-44 | `requirements.txt` | Add `redis>=4.6.0` |
| 2.18 | DP-44 | `docker-compose.yml` — manager service | Add `REDIS_HOST: nt-v3-redis`, `REDIS_PORT: "6379"`, `REDIS_REVOKE_DB: "1"`, `depends_on: redis: condition: service_healthy` |
| 2.19 | DP-44 | `auth.py:create_token` | Add `"jti": secrets.token_hex(16)` to token payload; `verify_token` — **no changes** |
| 2.20 | DP-44 | `manager.py` module globals + lifespan | Add `_redis_client`, `_get_redis()`, `_REVOKE_PREFIX`, `_REDIS_REVOKE_DB=1`; bind `_redis_client` in lifespan |
| 2.21 | DP-44 | `manager.py` | Add `_require_authed(request, _=Depends(require_auth))` wrapper with JTI revocation check (fail-open) |
| 2.22 | DP-44 | `manager.py` logout endpoint | Add `POST /api/v1/token/logout`; revoke access + refresh JTIs in Redis; clear all three cookies with correct paths |
| 2.23 | DP-44 | `manager.py` — 85 sites | Replace all `Depends(require_auth)` → `Depends(_require_authed)` (see sed command in DP-44 §Step 6) |
| 2.24 | DP-45A | `manager.py` — 5 write endpoints | Add inline Pydantic request models for `kill_switch`, `modify_stop`, `add_lock`, `add_notification`, `recon_adopt` |
| 2.25 | DP-45B | `manager.py:add_lock, add_notification` | Add `status_code=201` to `@app.post` decorators |
| 2.26 | DP-45C | `manager.py` — all `{sid}` and `{name}` path params | Wrap with `FPath(..., pattern=r"^[A-Za-z0-9_-]{1,64}$")` |
| 2.27 | DP-45D | `manager.py` — DP-28/29 new endpoints | Verify `{"ok", "data", "error"}` envelope shape (read-only verification, no code change) |

Commit: `"[3.x.y] DP-03/04/06/08/09/10/13/14/18/22/23/44/45: backend hardening + two-queue SSE + port fix + JWT revocation + Pydantic models + path regex"` *(DP-19 superseded by DP-01 step 1.3 Path B — not in this commit)*
Rebuild + restart manager container. Verify `/api/v1/healthz` returns 200. Verify `/equity?range=1W` returns 7 bucketed points.

### Pass 3 — Frontend + backend continuation (nt_data.js + v3_app.jsx + manager.py backend steps, one commit, rebuild dist)

**Note:** Steps 3.12 (DP-03, now in Pass 2) and 3.22–3.48 are backend (`manager.py`, `commands.py`, `pnl_decomposition.py`). The pass label is historical — apply all steps in sequence within one session.

| Step | Item | File | Action |
|---|---|---|---|
| 3.1 | DP-05 | `nt_data.js:702` | Replace `Math.max` with ±5s tolerance |
| 3.2 | DP-08 | `nt_data.js` `/profit` `.then()` | Add sharpe/mdd/calmar reads |
| 3.3 | DP-08 | `nt_data.js` `/stats` perStratJob | Delete entire block |
| 3.4 | DP-07 | `nt_data.js` final `.then()` | Add aggPnlToday/aggPnl7d recompute |
| 3.5 | DP-10 | `nt_data.js` equity fetch in fetchAllData | Write to `equityRaw[sid]` only (not `equity[sid]`) |
| 3.6 | DP-10 | `nt_data.js` | Add `NTData.fetchEquity(sid,range)` with `_equitySeq` counter |
| 3.7 | DP-10 | `v3_app.jsx:726,782` | Sparkline reads `equityRaw` with fallback to `equity` |
| 3.8 | DP-10 | `v3_app.jsx` StrategyOverview | `useEffect([range,s.id])` no skip guard; Refresh button for 1D |
| 3.9 | DP-10 | `v3_app.jsx` EquityChart | Add `range`+`timestamps` props; `isHourly`; `dateAt(i)` |
| 3.10 | DP-12 | `nt_data.js:1573` | Add `d.strategies` fallback for risk limits key |
| 3.11 | DP-12 | `nt_data.js:1586` | Add `d.strategies` fallback for rate utilization key |
| 3.12 | DP-03 | *(moved to Pass 2 step 2.10 — must precede DP-14)* | — |
| 3.13 | DP-14 | `nt_data.js` | Replace `NTBus.killSwitch()` fan-out with single atomic endpoint call |
| 3.14 | DP-02 | `v3_app.jsx` | Kill-switch picker dialog |
| 3.15 | DP-04 | `v3_app.jsx` | Force-exit dialog — remove limit radio |
| 3.16 | DP-15 | `nt_data.js` | Add `NTData._fetchTimer = null`; replace bare `setInterval` with `clearInterval` + save handle |
| 3.17 | DP-16 | `nt_data.js:2549-2551` | Replace in-place `unshift` mutation with array-replace pattern |
| 3.18 | DP-17 | `v3_app.jsx:2673` | Two-way `killArmed` sync: `setKillArmed(!!NTStore.manager.killSwitch)` |
| 3.19 | DP-20 | `nt_data.js:2399-2538` | Add `.length = N` cap after every uncapped `.unshift()` (20 for arrays, 100 for `NTStore.alerts`) |
| 3.20 | DP-21 | `nt_data.js:2592-2598` | Add `visibilitychange` handler in `bootApp()`; fold DP-15 `_fetchTimer` into same edit |

| 3.21 | DP-24 | `docs/sys_docs/OPERATIONS.md:390,406` | Fix secret filename + add `SESSION_AND_PASSWORD.md` cross-link |
| 3.22 | DP-25 | `nui/manager/pnl_decomposition.py:60-135` | UNION ALL LONG+SHORT CTEs; fix slippage sign |
| 3.23 | DP-26 | `manager.py:3115-3116` | SMA200: require N≥200; divisor fixed to 200.0 |
| 3.24 | DP-26 | `manager.py:3214` | ATR rank: `<=` → `<` |
| 3.25 | DP-27 | `manager.py:3510` | Add `actor` param to `_audit_v3`; forward to `_write_audit_log` |
| 3.26 | DP-27 | `manager.py` — 12 `_audit_v3` call sites | Add `actor=_.get("sub","web_ui")` |
| 3.27 | DP-27 | `manager.py:1262,2336` | Fix direct `_write_audit_log` actor arg `""` → `_.get("sub","web_ui")` |
| 3.28 | DP-28 | `manager.py:3528-3546` | Replace 18-line `modify_stop` stub with hardened 68-line version (cap gate + row fetch + status + unmanaged + LTP sanity) |
| 3.29 | DP-29 | `manager.py:3713-3733` | `recon_adopt`: add `confirm_venue_verified` gate + before-snapshot audit entry |
| 3.30 | DP-29 | `manager.py:3736-3752` | `recon_accept`: add `confirm_venue_verified` gate + before-snapshot audit entry |
| 3.31 | DP-30 | `commands.py:115` | `INTERVAL` 300 → 120 (reaper every 2 min) |
| 3.32 | DP-30 | `commands.py:40-72` | Extend `_query_command_status_breakdown()` with `stuck_commands` list |
| 3.33 | DP-30 | `nt_data.js` `fetchAllData()` | Add `command_metrics` fetch; write `NTStore.stuckCommands` |
| 3.34 | DP-30 | `v3_app.jsx` Admin panel | Add stuck commands warning block |
| 3.35 | DP-31 | `v3_app.jsx:2665-2669` | Replace bare `_ntForceUpdate` setter with 50ms trailing-edge debounce |
| 3.36 | DP-32 | `nt_data.js` after `fetchAllData()` | Add `_fetchPortfolioSlice()` + `_fetchRiskSlice()` helpers |
| 3.37 | DP-32 | `nt_data.js:2335-2341,2373-2374` | Replace 9 `fetchAllData()` SSE calls with targeted slice fetches |
| 3.38 | DP-33 | `nt_data.js` end of IIFE | Add `Object.defineProperty(window,'__NUI',...)` namespace + shims |
| 3.39 | DP-33 | `v3_app.jsx:2665-2669` | Fold `window.__NUI._forceUpdate` assignment into DP-31 `useEffect` |
| 3.40 | DP-34 | `manager.py` — 6 endpoints | Add `offset: int = Query(0, ge=0)` + `OFFSET ?` / `OFFSET %s` to audit, logs, sid/logs, equity, order-events, fills |
| 3.41 | DP-35 | `manager.py:1996-2004` | Add `UPDATE pair_locks SET is_active=0 WHERE ...` before INSERT (upsert semantics) |
| 3.42 | DP-36 | `manager.py:219` | Add module-level `_sse_registry: dict = {"clients": {}, "topics": {}}` |
| 3.43 | DP-36 | `manager.py` lifespan | Add `app.state._sse_registry = _sse_registry` binding |
| 3.44 | DP-36 | `manager.py:258-288` | Rewrite `sse_generator` to populate `_sse_registry` on connect/emit/disconnect |
| 3.45 | DP-36 | `manager.py:4643` | Fix `admin_sse_clients` to iterate `dict.values()` for clients, `dict.values()` for topics |
| 3.46 | DP-37 | `manager.py:31` | Extend `from collections import defaultdict` → `defaultdict, deque` |
| 3.47 | DP-37 | `manager.py:232+` | Add `_sse_event_counter`, `_sse_replay_buffer`, `_SSE_RETRY_MS` module-level vars |
| 3.48 | DP-37 | `manager.py:258-288` | Merge into DP-36 rewrite: add `retry:` yield, replay loop, `id:` prefix on each emit |

Commit: `"[3.x.y] DP-02/03/04/05/07/08/10/12/14/15/16/17/20/21/24/25/26/27/28/29/30/31/32/33/34/35/36/37: NUI Wave 5 hardening — frontend"`
Run `npm run build` (or equivalent) to rebuild dist. Restart manager to serve new static files.

---

## Open decision points — NONE — 44 active DPs approved (DP-11 deferred: self-heals on V1 decommission, no code change) — Proceed to batch build

---

## Adversarial Audit Round 2 — 2026-05-09 (3-agent parallel sweep)

**Scope:** Full plan re-audit after DP-01, DP-14, DP-25, DP-29, DP-44 corrections. Three agents ran in parallel: (A) DB/SQL/auth layer, (B) manager backend endpoints, (C) frontend + build sequence.

---

### Confirmed real findings — corrected in this session

| # | DP | Severity | Finding | Fix applied |
|---|----|----|----|----|
| R1 | Build seq | CRITICAL | DP-03 (two-queue SSE, `manager.py`) placed in Pass 3 step 3.12 — after DP-14 (Pass 2 step 2.11) which declares "DP-03 must land before or with DP-14". Both touch `manager.py` backend. | Moved DP-03 to Pass 2 step 2.10 immediately before DP-14. Pass 3 row 3.12 marked as moved. |
| R2 | DP-44 | MEDIUM | `_require_authed` rollout said "all endpoints" with no enumeration. 85 `Depends(require_auth)` sites in `manager.py`. | Added explicit `sed -i` command + dry-run verification in Step 3c. |
| R3 | Build seq | LOW | "All 45 DPs approved" — DP-11 is explicitly deferred with "no code change needed". | Changed to "44 active DPs approved (DP-11 deferred)". |
| R4 | Pass 3 label | LOW | Pass 3 header said "Frontend only" but steps 3.22–3.48 are backend (`manager.py`, `commands.py`, `pnl_decomposition.py`). | Relabeled as "Frontend + backend continuation" with explanatory note. |

---

### False positives — documented and dismissed

| Agent | DP | Claimed | Actual |
|-------|----|----|--------|
| A | DP-22 | `_pg_conn` undefined at endpoint | `_pg_conn = None` at `manager.py:200` is a module-level global, assigned in lifespan. Not undefined. |
| A | DP-29 | `_write_audit_log` missing 10th arg `command_id` | Function signature: `command_id: int = None` (default). Call with 9 positional args is valid. |
| A | DP-01 | Amendment INSERTs reference `_REVOKE_PREFIX` (NameError) | `_REVOKE_PREFIX` is only in DP-44. DP-01 amendment INSERTs use plain JSON string literals — no variable reference. |
| C | DP-02 | `NTBus.killSwitchFlat()` does not exist | EXISTS at `nt_data.js:1146`. Plan correctly says "keep both functions exactly as-is." |
| C | DP-37 | `deque` import missing from plan code | Step 3.46 in build sequence already adds it: "Extend `from collections import defaultdict` → `defaultdict, deque`". |
| A/C | DP-44 | Entire DP-44 "not implemented" (9 checks failed) | These are PLAN items not yet coded. The question is whether the DESIGN is correct. Design is correct (confirmed by C-5 analysis). |

---

### Confirmed correct — verified against codebase

| DP | Check | Evidence |
|----|-------|---------|
| DP-25 | `live_trades.entry_ts` / `exit_ts` / `fills.fill_ts` all TIMESTAMPTZ | `11_trading_ops_schema.sql` — types compatible for BETWEEN join |
| DP-25 | `order_attempts` table + `order_attempt_id` FK on `fills` | Confirmed in schema |
| DP-25 | `live_trades.symbol` column exists | `11_trading_ops_schema.sql:15` |
| DP-14 | `_broadcast_sse(event_type, payload)` signature | `manager.py:235` |
| DP-14 | `get_db()` auto-commits on clean exit | `db.py:213` |
| DP-44 | `verify_token` imported in `manager.py` | `manager.py:115` |
| DP-44 | JWT payload has `sub` claim (`"admin"`) | `manager.py:610` |
| DP-44 | `auth.py` uses custom HMAC-SHA256, NOT python-jose | `auth.py:127-158` — no `import jwt` |
| DP-37 | `deque` thread-safety note correct | DP-37 doc: asyncio single-thread, no lock needed |
| DP-03 ordering | Build sequence now correct | DP-03 at step 2.10, DP-14 at step 2.11 |

---

### Remaining open observations (not blocking, no plan change needed)

| # | DP | Note |
|---|----|----|
| O1 | DP-32 | `equity_update` SSE handler becomes a no-op after the slice-refresh refactor. Plan says "no longer needs a fetch" but keeps the handler. This is intentional (keepalive for event flow). No change needed — add a one-line comment when implementing. |
| O2 | DP-44 | `_redis_revoke` is initialized in lifespan (single-threaded asyncio startup), then only READ from request threads. `redis.Redis` is thread-safe for concurrent reads. Thread-safety concern raised by agents is not applicable. |
| O3 | DP-11 | Deferred: self-heals when V1 (`s1-vd`) is decommissioned. Fill attribution bug (V1.2 fills matched by `visiondonchianv1` catch-all) disappears when both strategies are no longer simultaneously in `NTStore.strategies`. No action in Wave 5. |

**Audit verdict:** Plan is implementation-ready after R1–R4 corrections. No remaining CRITICAL or HIGH bugs in design.

---

## Cypress Tier 1-3 Integration Findings — 2026-05-09

**Source:** `/home/neelesh/nt-v3-cypress/` (gitignored, read-only harness, 11 specs, 36 tests)
**Run:** `cd /home/neelesh/nt-v3-cypress && ./run.sh`
**Last result:** 35 pass / 1 fail / 53 s. Read-only guard fired 0 times.

---

### Bug 1 — SSE first-connect emits zero events in 10 s window (MEDIUM)

**Spec:** `09_sse_events.cy.js` — opens `/api/v1/events` and observes at least one event type.

**Evidence:**
```
AssertionError: SSE messages in 10s (types seen: none): expected 0 to be at least 1
```
Second test (fresh EventSource, 5 s window, 5 s later) consistently passes — connection works once warmed.

**Reproduction:**
```bash
PWD=$(cat /home/neelesh/NT-V3/secrets/nautilus_ui_password.secret)
TOKEN=$(curl -s -X POST -H 'Content-Type: application/json' \
  -d "{\"password\":\"$PWD\"}" http://localhost:8096/api/v1/token/login \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])')
timeout 12 curl -sN -H "Authorization: Bearer $TOKEN" \
  http://localhost:8096/api/v1/events | head -50
```

**Likely root cause:** `manager.py` SSE handler (near line 1959) opens its async generator without emitting a keepalive. First connect waits for the upstream PG `LISTEN nautilus_events` pipeline to warm; second connect finds it already warm.

**Fix plan:**
1. Emit `data: {"type":"keepalive"}

` (or `: ping

`) immediately on connect, before the async queue wait — in `upnl_stream.py:43` connect path.
2. Verify manager opens its single PG `LISTEN nautilus_events` at startup (not lazily on first event).

**Verification:** Re-run `./run.sh` — `09_sse_events.cy.js` "opens…and observes" test should turn green; `types seen:` should list at least one of `upnl_tick / heartbeat_recovered / strategy_update`.

---

### Bug 2 — `/api/v1/reports/positions` returns 500 (HIGH)

**Spec:** `07_positions_vs_reports.cy.js` — passed only because test was lenient on backend-down.

**Evidence:**
```
/reports/positions → 500
Backend /reports/positions unavailable — skipping comparison
```

**Reproduction:**
```bash
curl -s -o /tmp/rp.json -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  http://localhost:8096/api/v1/reports/positions
# expect: 500
```

**Likely root cause:** Handler at `manager.py:3303` (`_pg_reports_positions`) — likely PG-pool exhaustion (same class as S1741-flagged endpoints: quotes, component-health, db-stats, risk/rejections, order-events). Confirm via:
```bash
docker logs nt-v3-manager --since 5m 2>&1 | grep reports/positions
```

**Fix plan:** If `OperationalError: too many connections` — ensure handler uses bounded-wait `with get_db()` pool acquisition, not unbounded `pool.connection()` direct call.

**Verification:** Tighten spec 07 after fix:
```javascript
expect(r.status, '/reports/positions reachable').to.eq(200)
```

---

### Observation 1 — Portfolio first-paint takes 200+ seconds on cold load (MEDIUM UX)

First Cypress run: portfolio loads in ~211 s. Subsequent runs: 0.6–1.5 s. Hypothesis: `NTStore.bootstrap()` in `v3_app.jsx:2651` blocks on 36 REST + 38 SSE wires sharing the manager's request budget; cold SSE warmup (Bug 1) is on the critical path.

**Investigation path:** Add `performance.mark()` around `NTStore.bootstrap()` and identify which fetch is the bottleneck.

---

### Test-script note (not a backend issue)

Initial Tier 2 spec asserted `body.strategies[i].equity` against `body.total_equity` — wrong field path. Live response shape is:
```json
{ "total_equity": 7594.03, "equity": { "s1_vd_binance_nt": { "equity": 1000.0, ... }, ... } }
```
After fixing to `body.equity[sid].equity`, drift = 0% and spec 06 turned green. No backend bug.

---

### Suggested Tier 4 expansions

| Spec | What it tests |
|------|---------------|
| PG-pool symptom set | Hit 5 S1741-flagged endpoints under light concurrency; surface pool exhaustion as deterministic 500s |
| `nui_metadata` non-empty | `expect(r.body).to.not.be.empty` against `/api/v1/admin/nui_metadata` |
| Equity-snapshot freshness | `now - max(equity_curve.ts) < 5 min` per strategy |
| CSRF round-trip | Explicit test confirming `nautilus_csrf` cookie present and no write attempted |
| SSE warmup timing | After Bug 1 fixed: `time_to_first_event < 2 s` on fresh connect |

---

## Build Log — Pass 1 COMPLETE · 2026-05-10 · Commit f9f5987

**Status:** 7 DPs implemented, adversarial audit 43/43 PASS, manager healthy post-restart.

| Step | DP | File | Change | Evidence |
|------|----|------|--------|---------|
| 1.1 | DP-01 | `postgres/init/35_audit_log_immutability.sql` | **NEW** — pgcrypto ext, `ALTER TABLE nui_audit_log OWNER TO postgres`, `REVOKE ALL … FROM nt_trading_ops`, `GRANT INSERT, SELECT … TO nt_trading_ops`, columns `orig_id BIGINT`, `row_hash TEXT`, `prev_hash TEXT`, trigger `aaa_compute_audit_hash`, view `v_audit_log` | File created; migration applied live — 5/5 DB checks pass |
| 1.2 | DP-01 | Live DB | Migration executed as postgres superuser with manager stopped | `tableowner=postgres`, `nt_trading_ops` has only INSERT+SELECT, all 3 columns present, trigger+view exist |
| 1.3 | DP-01 | `nui/manager/commands.py:157-163` | Reaper Path A: `UPDATE nui_audit_log SET result='pending' WHERE command_id IN ({qmarks}) AND ...` → `INSERT INTO nui_audit_log … SELECT 'audit_amendment' … FROM nui_audit_log WHERE command_id IN ({qmarks_r}) AND (result IS NULL OR result != 'done')` | Variable renamed `qmarks_r`; `source='system'`; `EXTRACT(EPOCH FROM NOW())`; payload plain TEXT |
| 1.4 | DP-01/DP-19 | `nui/manager/commands.py:176-182` | Reaper Path B: `UPDATE nui_audit_log SET result='failed' WHERE command_id IN ({qmarks})` (missing guard) → `INSERT INTO nui_audit_log … SELECT 'audit_amendment' … WHERE command_id IN ({qmarks_f}) AND (result IS NULL OR result != 'done')` | DP-19 superseded — guard now present; variable renamed `qmarks_f` |
| 1.5 | DP-38 | `scripts/pg-backup.sh:29` | `hourly) KEEP=6` → `hourly) KEEP=24` | Header comment already said "keep 24" — code now matches |
| 1.6 | DP-39 | `docs/sys_docs/OPERATIONS.md:222-261` | Path B: `docker exec … pg_restore` block replaced with `pgbackrest-restore.sh --target data/postgres/pgdata --force`; Path C: placeholder replaced with `--type=time --target-time=…` + `pg_wal_replay_resume()` runbook | Both paths now reference `scripts/pgbackrest-restore.sh`; note for pgbackrest-repo fallback added |
| 1.7 | DP-40 | `docs/MIGRATING_FROM_V2.md` | **NEW** — 6-section operator guide: Overview, Phase 1 (migrate-v2-data.sh), Phase 2 (cutover-from-v2.sh), Phase 3 (decommission-v2.sh --remove), Rollback, Verification checklist | All 3 migration scripts referenced; "V2 data never auto-deleted" documented |
| 1.8 | DP-41 | `postgres/rollback/00_cluster_config.rollback.sql` | **NEW** — `ALTER SYSTEM RESET` for 4 GUCs, `pg_reload_conf()`, per-role RESET with `IF EXISTS` guards for strategy_user and backup_user | Completes rollback coverage for all 35 init files |
| 1.9 | DP-42 | `scripts/pg-backup.sh:105+` | After move-log line: 15-line smoke-test block — `docker ps` finds postgres container, `docker exec … pg_restore --list - < dump`; on failure: `rm -f` dump + `exit 1`; container absent: WARN + continue | Block inserted before `# 4. Rotate` block |
| 1.10 | DP-43 | `scripts/backup-freshness-check.sh:17+` | Added `TELEGRAM_RELAY` default + `telegram_alert()` function using `curl -fsS --max-time 5 -X POST "$TELEGRAM_RELAY"` + `jq` JSON encoding; stub comment replaced with live relay call; `|| echo … >&2` error handling | Opt-in gate `BACKUP_FRESHNESS_TELEGRAM=1` retained |

**Adversarial audit (Explore agent, 43 checks across 7 DP categories):** ALL PASS

**Manager restart:** `docker compose start manager` → healthy in 11 s after commands.py patch

**Next:** Pass 2 — backend hardening (manager.py, pg_endpoints.py, auth.py, Dockerfile)

---

## Build Log — Pass 2 COMPLETE · 2026-05-10

**Status:** 13 DPs implemented, adversarial audit run (2 confirmed bugs fixed), AST clean.

**Audit fixes applied:**
- `docker-compose.yml:272`: healthcheck endpoint corrected `/api/v1/health` → `/api/v1/healthz`, `start_period: 15s` → `30s`
- `manager.py:1860`: equity `trunc` whitelist added (`{"hour","day","week","month"}`) — injection defence

| Step | DP | File | Change | Evidence |
|------|----|------|--------|----------|
| 2.1 | DP-06 | `nui/manager/manager.py` | Added module global `_last_pg_poll_ok_ts: float = 0.0`; updated `_db_change_broadcaster` global line; updated `_last_pg_poll_ok_ts = time.time()` inside `with get_db() as conn:` block | `grep -n '_last_pg_poll_ok_ts' manager.py` → 3 hits |
| 2.2 | DP-06 | `nui/manager/manager.py` | New endpoint `GET /api/v1/healthz` — 503 if `age >= 30s`, 200 with `pg_poll_age_s` otherwise | `grep -n 'healthz' manager.py` → 2 hits |
| 2.3 | DP-06 | `nui/manager/Dockerfile:72-73` | `HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD curl -sf http://localhost:8095/api/v1/healthz` | Lines 72-73 verified |
| 2.4 | DP-06 (audit) | `docker-compose.yml:272` | healthcheck corrected `/api/v1/health` → `/api/v1/healthz`; `start_period: 15s` → `30s` | Audit confirmed: old check always-passed even with PG down |
| 2.5 | DP-08 | `nui/manager/manager.py` | Added `_ann_ret = statistics.mean(_monthly_rets) * 12`; `calmar = round(_ann_ret / abs(max_dd), 3) if max_dd < 0 else 0.0`; `"calmar": calmar` in `/profit` return dict | `grep -n 'calmar' manager.py` → 3 hits |
| 2.6 | DP-04 | `nui/manager/manager.py` | Early guard in `force_exit`: `if (ordertype or "market").lower() == "limit": raise HTTPException(422, ...)` | `grep -n 'limit ordertype not supported' manager.py` → 1 hit |
| 2.7 | DP-10 | `nui/manager/manager.py` | `EQUITY_RANGE_MAP = {"1D":("hour",...), "1W":("day",...), ...}`; `/equity` rewritten with 3 SQL paths (aggregated PG / All / raw); `DATE_TRUNC` bucketing; `{"snapshots": [...]}` response; `trunc` whitelist guard | `grep -n 'EQUITY_RANGE_MAP' manager.py` → 3 hits |
| 2.8 | DP-13 | `nui/manager/manager.py` | `set_risk_state_cmd`: gate condition changed to `target != "HALTED" and not _strategy_capability_enabled(...)` — allows HALTED even if cap_reset_halt disabled | `grep -n 'cap_reset_halt' manager.py` → 1 hit |
| 2.9 | DP-14 | `nui/manager/manager.py` | `POST /api/v1/kill-switch`: `executemany INSERT` for O(1) fleet-wide HALT; reads strategy list fresh from DB; single transaction; SSE `kill_switch_ack` after commit | `grep -n 'kill_switch_atomic' manager.py` → 2 hits |
| 2.10 | DP-22 | `nui/manager/manager.py` | `pg_migrate`: replaced `db.executescript()` with `_pg_conn.connection() + cur.execute(full_file)` — PG server-side parser handles dollar-quoting; errors not swallowed | `grep -n 'pg_migrate' manager.py` → 2 hits |
| 2.11 | DP-03 | `nui/manager/manager.py` | `_sse_queues: list[tuple[asyncio.Queue, asyncio.Queue]]`; `CRITICAL_SSE_EVENTS = frozenset({...})`; `_broadcast_sse` routes to crit queue (maxsize=50) or bulk queue (maxsize=500, drop-oldest); `sse_generator` reads crit first | `grep -n 'CRITICAL_SSE_EVENTS' manager.py` → 2 hits |
| 2.12 | DP-18 | `nui/manager/pg_endpoints.py:63-89` | `pool = self._pool` captured before `_probe_or_reconnect`; `putconn(conn)` uses same `pool` reference — eliminates race where pool could be recreated between getconn and putconn | Lines 63-89 verified |
| 2.13 | DP-09 | `nui/bridge/nui_bridge_actor.py` | `fee_usdt_val` from commissions JSONB; `pnl_usdt_val` from `event.realized_pnl.as_double()`; both added to `UPDATE live_trades SET` | Committed as `b299b67` on `feature/week1-audit-fixes` |
| 2.14 | DP-23 | `scripts/pg-backup.sh:51` | `NUI_PORT` default `8096` → `8095` | `grep -n 'NUI_PORT' scripts/pg-backup.sh` |
| 2.15 | DP-23 | `scripts/rotate_nui_password.sh:30` | `PORT` default `8096` → `8095` | `grep -n 'PORT' scripts/rotate_nui_password.sh` |
| 2.16 | DP-44 | `nui/manager/auth.py:138-143` | `jti: secrets.token_hex(16)` added to JWT body in `create_token()` | `grep -n 'jti' nui/manager/auth.py` → 1 hit |
| 2.17 | DP-44 | `nui/manager/requirements.txt` | Added `redis>=4.6.0` | File line 7 |
| 2.18 | DP-44 | `docker-compose.yml` | Manager service: `REDIS_HOST: nt-v3-redis`, `REDIS_PORT: "6379"`, `REDIS_REVOKE_DB: "1"` env vars; `depends_on: redis: condition: service_healthy` | `grep -n 'REDIS' docker-compose.yml` |
| 2.19 | DP-44 | `nui/manager/manager.py` | Redis globals: `_REDIS_AVAILABLE`, `_redis_revoke`, `_REVOKE_PREFIX = "nui:revoked:"`; Redis DB=1 init in `lifespan` with `ping()` test; fail-open on connect error | `grep -n '_redis_revoke' manager.py` → 5 hits |
| 2.20 | DP-44 | `nui/manager/manager.py` | `_require_authed`: wraps `require_auth`, checks `jti` in Redis revocation store (fail-open), returns payload | `grep -n '_require_authed' manager.py` → 89 hits |
| 2.21 | DP-44 | `nui/manager/manager.py` | `POST /api/v1/token/logout`: revokes access + refresh JTIs in Redis with TTL; clears all three cookies with correct paths | `grep -n 'logout' manager.py` → 3 hits |
| 2.22 | DP-44 | `nui/manager/manager.py` — 87 sites | `Depends(require_auth)` → `Depends(_require_authed)` (bulk sed) | `grep -c 'Depends(_require_authed)' manager.py` → 87 |
| 2.23 | DP-45A | `nui/manager/manager.py` | `ModifyStopRequest(BaseModel)`, `AddLockRequest(BaseModel)`, `NotificationConfigRequest(RootModel[dict[str,bool]])`, `ReconAdoptRequest(BaseModel)` — 4 inline models; signatures updated; body accesses updated to attribute access | `grep -n 'class.*Request' manager.py` → 4 hits |
| 2.24 | DP-45B | `nui/manager/manager.py` | `add_lock` → `status_code=201`; `set_notification_config` → `status_code=201`; `body.root` return fixed | `grep -n 'status_code=201' manager.py` → 2 hits |
| 2.25 | DP-45C | `nui/manager/manager.py` — 51 sites | `sid: str` → `sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")]`; `name: str` → `Annotated` FPath with container-name pattern; `Annotated` imported from typing | `grep -c 'Annotated\[str, FPath' manager.py` → 51 |
| 2.26 | DP-45D | `nui/manager/manager.py` | Read-only verification: `pnl_decomposition`, `regime_timeline`, `execution_quality` return domain shapes — no envelope change needed (plan: "no legacy changes") | N/A — confirmed |
| 2.27 | Audit fix | `nui/manager/manager.py:1860` | Equity `trunc` whitelist `{"hour","day","week","month"}` — HTTP 500 on unexpected value; defensive against future EQUITY_RANGE_MAP extension | `grep -n 'Whitelist trunc' manager.py` → 1 hit |

**Adversarial audit findings resolved:**
- CRITICAL (real): docker-compose healthcheck mismatch → fixed (step 2.4)
- CRITICAL (false positive): SSE cleanup `c is not crit_q` is correct — whole tuple `(c,b)` excluded when `c matches`
- CRITICAL (by design): Redis fail-open intentional — Redis down should not lock operators out of emergency halt
- HIGH: Pre-DP-44 tokens without `jti` — operational mitigation: rotate `NAUTILUS_UI_SECRET` on deploy invalidates all pre-DP-44 sessions (`rotate_nui_password.sh` doc covers this)
- MEDIUM (real): Equity trunc whitelist → fixed (step 2.27)

**Next:** Pass 2 commit (rebuild container — requirements.txt + Dockerfile changed), then Pass 3
