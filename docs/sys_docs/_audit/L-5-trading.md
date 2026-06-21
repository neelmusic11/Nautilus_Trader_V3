# L-5 · Trading-Specific Risk Audit (NUI + NT-V3)

**Reviewer:** trading-specific risks lens (1 of 8 in adversarial audit)
**Repo:** `/home/neelesh/NT-V3/` @ `main`
**Date:** 2026-05-09
**Scope:** action endpoints in `nui/manager/manager.py`, command bus in `commands.py`, audit-trail surfaces, kill-switch / force-exit paths, reconcile + orphan controls, dialog/dispatch in `static/v3/components/v3_app.jsx`, `nt_data.js` NTBus methods, `postgres/init/{11,13,17,22,27,29}*.sql`.

Adversarial mindset: *what could cause an unintended trade, a missed kill, an unaudited action, or a regulatory issue?*

---

## 1. Executive summary

**Go/no-go for unattended overnight operation: NO.** The system has acceptable defence-in-depth at the dialog level (typed confirms on high-severity actions, audit-log triggers, capability gates, two-step orphan workflow), but five trading-specific design flaws make an unattended overnight run materially unsafe today. Three of the five are *kill-switch correctness* defects that — under realistic failure modes (one strategy down, one operator double-click, one PG hiccup) — leave at least one strategy still trading after the operator believes everything is HALTED. The remaining two are *audit-completeness* and *force-exit-fallback* defects: the operator does not have a server-side guarantee on either how/when force-exits actually escalate to market, or that every operator action is durably attributed before the strategy acts on it.

**Top 5 trading-specific risks (severity × likelihood):**

| # | Finding | Severity | Likelihood |
|---|---|---|---|
| C1 | "Kill switch" is a fan-out of N independent `POST /risk/set-state` calls from the **client**; partial failures leave some strategies un-halted with no visible error and no audit. | CRITICAL | HIGH |
| C2 | `set-state HALTED` only reaches strategies that have `cap_reset_halt=true`. A strategy with a missing/false capability returns 409 silently per-strategy, the kill-switch promise wrap still resolves green. | CRITICAL | HIGH |
| C3 | Force-exit limit-order "30s timeout, escalates to market" is **UI-only label**; backend has no server-side timeout/escalation. If the strategy's limit-fallback handler is broken, the position never closes. | CRITICAL | MEDIUM |
| C4 | `nui_audit_log` is **not append-only at the schema level** for `web_ui` writes — `REVOKE UPDATE/DELETE` in `27_manager_tables.sql` only revokes from `strategy_user`, not from the manager DB role. Any auth bypass / SQL-injection bug in the manager could rewrite history. | HIGH | LOW |
| H5 | Reduce-position dialog has no upper-bound qty validation in the UI; a typo of `reduce_qty` larger than position size is rejected only on the strategy side (out of UI scope) — no preview of "will go short", no UI cap. | HIGH | MEDIUM |

The kill-switch defects are the most pressing. The audit-mutability defect is small-likelihood today (single operator, no SQL-injection vector found in this audit's scope) but is a regulatory blocker for any future multi-operator or external-auditor scenario.

---

## 2. Critical findings

### C1 — Kill switch is a client-fan-out with **silent per-strategy partial failure**

**Files:** `static/v3/data/nt_data.js:1105-1116` (`NTBus.killSwitch`), `manager.py:1951-1962` (`/risk/set-state`), `nt_data.js:1146-1158` (`killSwitchFlat`).

**Failure mode (step-by-step):**

1. Operator clicks "Kill switch" on Health page (`v3_app.jsx:1927`).
2. Confirm dialog requires typing `CONFIRM` (severity=high) — gate passes.
3. `_dispatchAction` matches `title.includes("kill switch")` → calls `NTBus.killSwitch()` (`v3_app.jsx:2411-2412`).
4. `killSwitch()` reads `NTStore.strategies` (client-side cache) and iterates with `Promise.all(sids.map(sid => apiFetch("/api/v1/risk/set-state", {body: {strategy_id: sid, state: "HALTED"}}).catch(e => console.warn(...))))`. Each call is **independent** and **swallows errors via `.catch`** (`nt_data.js:1109-1115`).
5. On the backend, `set_risk_state_cmd` (`manager.py:1951-1962`):
   - Validates `sid` exists (400/404 if not) — **but in `killSwitch()` we don't check that the four cached `strategies` are alive**.
   - Calls `_strategy_capability_enabled(sid, "cap_reset_halt")` — fail-closed. If any strategy is missing this metadata key, returns **HTTP 409 "Unsupported"**.
   - On pass, queues a `set_risk_state` command via `_queue_command` — *not* a synchronous halt. The strategy must poll the `nui_commands` table and process it.
6. `Promise.all` wrapper completes, fires green toast `"Kill switch armed N strategies → HALTED"` regardless of how many actually failed.

**Why this is critical:**

- **No server-side broadcast.** There is no atomic "kill all" endpoint. If the operator's tab loses connectivity between strategy 2 and strategy 3, strategies 3+4 stay live.
- **Partial 409s are invisible.** A console.warn in dev tools is the only signal. The audit log shows zero rows for the failed strategies — `_queue_command` is never called, so `_write_audit_log` is never called either (`commands.py:75-88`).
- **`NTStore.strategies` may be stale.** A new strategy registered minute ago that hasn't yet been picked up by the SPA's polling loop is **never told** to halt. The UI then claims "kill switch armed".
- **Strategies still in `offline` status are skipped silently** if the backend returns 404 — but if they were heart-beating yesterday, they could heart-beat again in 30s and resume normal operation since their last persisted risk state is `ACTIVE`.
- **Command bus latency.** The strategy actor polls `nui_commands` with `command='set_risk_state'`. There is no published SLA for this poll loop in the manager (poll_interval_s default `1800` in `27_manager_tables.sql:33` — though that's heartbeat, not command poll). Worst-case the strategy doesn't see HALTED for tens of seconds while it can still process a queued entry.

**Worst-case e2e latency operator-click → last strategy halted:**

| Step | Delay | Notes |
|---|---|---|
| UI confirm dialog → setKillArmed | <50ms | local |
| `Promise.all` of N HTTP requests | 100-500ms | sequential per `apiFetch`; each writes to PG `commands` |
| Strategy command poll (`nui_commands`) | unknown — design assumes <1s but no enforcement | `commands.py` reaper runs every 300s — that's the *failure* loop, not the dispatch loop |
| Strategy's `handle_set_risk_state` fires | depends on strategy actor | Each strategy has its own poll cadence; AT-V11 polls 1s, ns4dca-ctl varies |
| New entry placed in this window | **possible** | The strategy's `place_order` does not check `risk_trading_state` *before each entry* in a guaranteed way that's verified here |

**Inverted state risk** (PG write succeeds but SSE broadcast fails): Not directly applicable because `risk/set-state` does *not* use SSE. The signal is via PG `commands` table polled by strategy actors. So the "UI shows armed but strategies haven't seen it" window is the gap between command insert and the slowest strategy poll.

**Recommendation:** add a server-side `POST /api/v1/risk/kill-all` that:
1. In one transaction, INSERTs a `set_risk_state(HALTED)` command for **every** strategy (even ones with status='offline').
2. Writes one `web_ui` audit row referencing all enqueued IDs.
3. Pushes a `pg_notify('nautilus_events', {kill_switch:true})` so live actors react in <100ms via LISTEN, not via poll.
4. Bypasses the `cap_reset_halt` gate for HALT direction (HALT is always allowed; only un-HALT requires capability).
5. Returns the list of `strategy_id, command_id, success` so the UI shows red rows for any failure.

---

### C2 — `cap_reset_halt` gate blocks HALTING, not just un-halting

**Files:** `manager.py:1958-1962`.

```python
# manager.py:1957-1962
if target not in {"ACTIVE", "REDUCING", "HALTED"}:
    raise HTTPException(422, "state must be one of ACTIVE | REDUCING | HALTED")
if not _strategy_capability_enabled(sid, "cap_reset_halt"):
    raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")
return _queue_command(sid, "set_risk_state", {"state": target})
```

**Failure mode:** `cap_reset_halt` is checked **before knowing the direction**. If `target == "HALTED"`, the operator's INTENT is to *halt*, not reset. But the gate name is `reset_halt`. The fail-closed semantic of `_strategy_capability_enabled` (`commands.py:197-215`) returns False for missing key. A strategy that has registered itself but hasn't published `cap_reset_halt=true` will reject HALTING with 409.

**Why this is critical:** in the kill-switch fan-out path (C1), each strategy's halt request goes through this same endpoint. Any strategy missing the capability cannot be halted by the kill switch. The 409 is silently swallowed by `nt_data.js:1114`'s `.catch`.

**Recommendation:** split the gate:
- HALT direction: always allowed (it's a circuit breaker — declining to halt because of a missing capability is the wrong default).
- ACTIVE / REDUCING (un-halt or de-escalate): requires `cap_reset_halt=true`.

---

### C3 — Force-exit "30s limit timeout escalates to market" is **UI label only**

**Files:** `v3_app.jsx:1364-1365` (UI hint), `v3_app.jsx:1385` (effects), `manager.py:1238-1357` (`/forceexit`), `manager.py:2280-2415` (`submit_command`), `commands.py:75-88` (`_queue_command`).

**Trace:**

1. Per-leg force-exit dialog (`v3_app.jsx:1344-1390`) shows operator: *"Post-only limit. If not filled in 30s, strategy escalates to market."*
2. Operator confirms; `_dispatchAction` calls `NTBus.forceExit(sid, tradeId, "limit")` (`v3_app.jsx:2389`).
3. `nt_data.js:1094-1103` POSTs `{tradeid, ordertype: "limit"}` to `/forceexit`.
4. `manager.py:1238` `force_exit`: builds `cmd_payload = {"symbol", "tradeid", "ordertype": "limit"}` (no timeout, no escalation policy fields) and calls `submit_command` with `{"action":"CLOSE_POSITION","payload":cmd_payload}`.
5. `submit_command` (`manager.py:2256-2415`) inserts a row into PG `commands` table and mirrors to NUI SQLite `nui_commands` for runtime dispatch. **No `escalation_after_s` field is added anywhere.**
6. `commands.py:75-88` `_queue_command` accepts the payload as-is.
7. Strategy actor reads the command and is expected to honor the limit→market fallback.

**What I could not verify in scope** (strategy code is out of scope per audit plan §1): whether each strategy's `force_exit` handler actually implements the 30s timeout. Even if some do, the manager has no enforcement, no monitoring, no "this command's limit has been pending for 60s, log a warning" check.

**Why this is critical:** the operator dialog *promises* an automatic escalation. If the strategy's handler is missing or broken (or the strategy is paused/halted/disconnected for an unrelated reason between accepting the command and executing it), the position stays open with a stale post-only limit on the book that may never fill. Operator believes the leg is closing; market keeps moving against them. This is exactly the failure mode that "kill switch + flat" is supposed to prevent.

**Mitigation options:**
- **Server-side enforcement (preferred):** the manager polls `commands` with `state='PROCESSING'` and `action='CLOSE_POSITION'` and `payload.ordertype='limit'`. After 60s, it writes a follow-up command `force_exit_market_fallback` so the strategy is reminded. But this is a kludge — better is to:
- **Honest dialog:** change the UI hint to "Strategy-side fallback to market — verify your strategy implements this" or remove the limit option entirely from a "force-exit" flow (force-exit should always be market; limit is for normal exits).
- **Per-strategy capability:** add `cap_force_exit_limit_with_escalation`. If false, refuse the limit ordertype at the manager.

---

### C4 — `nui_audit_log` is **not schema-immutable for the manager role**

**Files:** `postgres/init/27_manager_tables.sql:148`, `manager.py:1257-1273` `_audit_reject`, `commands.py:91-104` `_write_audit_log`.

```sql
-- 27_manager_tables.sql:140-148
GRANT SELECT, INSERT, UPDATE ON
    strategies, equity_snapshots, metadata,
    nui_commands, pair_locks, notification_events,
    nui_strategy_events, nui_logs, nui_audit_log
TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

-- Audit log: append-only — no UPDATE, no DELETE (same integrity guarantee as audit_log bridge table)
REVOKE UPDATE, DELETE ON nui_audit_log FROM strategy_user;
```

**The REVOKE is only on `strategy_user`.** The manager's database role (e.g. `nautilus_user`, `nui_user`, or whatever DSN is loaded by `_init_pg_conn`) still has full UPDATE/DELETE. Same for `commands.py:158-163` and `commands.py:177-182` where the reaper rewrites `nui_audit_log` rows:

```python
db.execute(
    f"UPDATE nui_audit_log SET result='pending', detail='reaper_reset' "
    f"WHERE command_id IN ({qmarks}) AND (result IS NULL OR result!='done')",
    reset_ids,
)
```

This is an **intentional** UPDATE path (used by the reaper to mark "actually expired, was processing"), which proves the manager DB role retains UPDATE — therefore audit immutability is enforced **only by application code discipline**, not by the schema.

**Why this is critical for regulatory posture:**

- MiFID II / equivalent require audit **immutability** at the storage layer, not the application layer.
- For an external auditor / surveillance team, a schema where `UPDATE nui_audit_log` is grantable is not a tamper-evident log.
- Today's risk is low (single operator, no known SQL-injection in scope) but the door is open: any future bug, any compromise of the manager DB password, any operator with PG shell access can rewrite history.

**Recommendation:**
- **Split roles:** manager INSERT-only role for `nui_audit_log`; a separate "reaper" role with UPDATE only on `result` and `detail` columns AND only via a stored procedure that itself logs the change. Or:
- **Append-only via separate table:** the reaper writes `nui_audit_log_amendments(orig_row_id, new_result, new_detail, amended_at)` and the *application* presents the joined view. Original `nui_audit_log` rows are never UPDATED.
- **Enforce at PG level:** `REVOKE UPDATE, DELETE ON nui_audit_log FROM nautilus_user, nui_writer` (whichever role the manager uses); then audit fails any code path that tries to UPDATE.

---

## 3. Important findings

### H1 — Kill-switch flat: forceExit before HALT, but **no rollback if HALT fails**

**Files:** `nt_data.js:1146-1158`.

```javascript
killSwitchFlat: function () {
  var running = strategies.filter(s => s.status === "running" || s.status === "paused");
  var flats = running.map(s =>
    NTBus.forceExit(s.id, "all", "market").catch(e => console.warn("[flat] " + s.id, e))
  );
  return Promise.all(flats).then(() =>
    NTBus.killSwitch()  // ← this can also partially fail (see C1)
  );
},
```

**Failure mode:** Imagine strategy A's force-exit succeeds (positions market-closed), but `NTBus.killSwitch()` then fails to set strategy A's state to HALTED. Strategy A's next signal will reopen positions. The operator believes both "flat" and "halted" landed — only saw one toast.

**Mitigation:** server-side `POST /api/v1/risk/kill-all-flat` that does both atomically and returns per-strategy success.

### H2 — Operator id is hardcoded `actor='web_ui'`, audit cannot distinguish multiple operators

**Files:** `commands.py:91-104`, `manager.py:3510-3521`.

The `actor` column in `nui_audit_log` and the `actor` field in `_write_audit_log` always receive the literal string `"web_ui"` (or empty). No attempt is made to populate from JWT claims.

```python
# commands.py:101
(ts, source, actor or "web_ui", strategy_id, action, payload_json, result, detail or None, command_id)
```

```python
# manager.py:3515-3517
_write_audit_log(
    db, time.time(), "web_ui", "web_ui",
    strategy_id, action, None, result, detail or (target or ""), None,
)
```

The JWT payload has `sub`, the login captures `client_ip`. Neither propagates into the audit row. Today: single operator, low blast radius. As soon as a second operator key is added, attribution becomes ambiguous.

**Mitigation:** `auth.py` `verify_token` should return the JWT payload; manager handlers thread `payload["sub"]` through `_write_audit_log` as `actor`. Also persist `client_ip` in the `detail` column.

### H3 — `modify_stop` accepts any positive number; no UI-side sanity check

**Files:** `manager.py:3528-3546`.

```python
new_sl = body.get("new_sl")
if new_sl is None:
    raise HTTPException(400, "new_sl is required")
try:
    new_sl = float(new_sl)
except (TypeError, ValueError):
    raise HTTPException(422, "new_sl must be numeric")
if new_sl <= 0:
    raise HTTPException(422, "new_sl must be > 0")
return _queue_command(sid, "modify_stop", {"trade_id": trade_id, "new_sl": new_sl})
```

There is **no check** that:
- For a long position, `new_sl < current_price` (otherwise instant trigger).
- For a short position, `new_sl > current_price`.
- The trade row is `open` (the `reduce` endpoint at `manager.py:3549-3648` does this; `modify_stop` doesn't).
- `nt_position_id` is set (the `force_exit` endpoint at `manager.py:1309-1323` enforces this; `modify_stop` doesn't — so an UNMANAGED row's stop can be "modified" with no effect or surprise side-effects).

The dialog UI for modify_stop was *removed* per `v3_app.jsx:1299-1306` (deferred feature) — but the **endpoint is still wired**. Anyone with auth + CSRF can POST and trigger an instant fill via stop above LTP for a long.

**Severity rationale:** today the UI button is gone, so the only path is direct API call. But the endpoint is the public API — any future re-introduction (or any operator using `curl`) hits the same hole.

**Mitigation:**
- Refuse modify_stop on rows with `status != 'open'` and `nt_position_id IS NULL` (mirror the `reduce` and `force_exit` checks).
- Require LTP-based sanity check at the manager (fetch `current_price` from the trade row, refuse if `direction='long' AND new_sl >= current_price * 0.999` or `direction='short' AND new_sl <= current_price * 1.001`).
- If the strategy doesn't yet implement modify_stop (per the deferred-feature note), gate by `cap_modify_stop`; today this returns False so the endpoint is dead. Verify the gate exists.

### H4 — Reduce-position UI cap is **percentage only**; backend accepts qty with no upper bound check

**Files:** `manager.py:3625-3647`, `v3_app.jsx:1307-1342`.

```python
elif qty is not None:
    try:
        qty_f = float(qty)
    except (TypeError, ValueError):
        raise HTTPException(422, "reduce_qty must be numeric")
    if qty_f <= 0:
        raise HTTPException(422, "reduce_qty must be > 0")
    payload["reduce_qty"] = qty_f
```

The backend accepts `reduce_qty=99999` for a position of size `0.5`. The strategy's reduce handler is supposed to clamp / refuse, but the manager itself does not. If the strategy mishandles oversized reduce as "flip" (reduce-only flag missed), the position could go from long to short.

**The UI today only sends `reduce_pct`** (`v3_app.jsx:2488` reads `vals.reducePct`), so UI clicks are safe. But:
- The endpoint accepts `reduce_qty` in the body schema.
- A direct API call (or a future UI extension) can send a too-large qty.

**Mitigation:** at the manager, fetch `trade_row.qty` and refuse `reduce_qty > trade_row.qty`. Prefer percentage over absolute quantity.

### H5 — Halt-on-drawdown semantic is documented in code, not in operator UI

**Files:** `manager.py:1936-1948` (`reset_halt_cmd`), `v3_app.jsx:2008-2027` (drawdown render).

The reset_halt docstring says "circuit breaker fires when drawdown from peak exceeds max_drawdown_halt (default -25%); auto-resets when drawdown recovers above half the halt threshold (-12.5%)". This is **inception-to-now drawdown**, not daily — which means once a strategy has had a -30% drawdown three months ago, restarting the container brings it back **into a halted state** if the equity peak was persisted (`strategies.equity_peak` in `27_manager_tables.sql:28`).

**No operator-visible documentation** says "halted state persists across container restarts". The UI's `haltThresh = -0.25` in `v3_app.jsx:1116` shows the threshold but not the *window*. If the operator restarts a container and finds the strategy halted, they may use `reset_halt` to clear it without realising the container is *still* in deep historical drawdown (they're not resetting the cause, only the flag).

**Severity rationale:** med — the strategy's own logic should refuse re-entry into a strategy that's still violating its risk envelope, but the *operator's mental model* is wrong, and `reset_halt` is `severity:"med"` per the dialog code (i.e. no typed-confirm). For a high-blast-radius decision, this is borderline.

**Mitigation:**
- UI: when showing the halt state, also show "current drawdown vs halt threshold" and "since {peak_seeded_at}".
- Bump `reset_halt` to `severity:"high"` with typed confirm `RESET HALT`.

### H6 — `recon_adopt` and `recon_accept` are confusable; both are silently destructive

**Files:** `manager.py:3713-3752`, `v3_app.jsx:2457-2472`.

```python
def recon_adopt(...):
    """Adopt an unmanaged exchange position into this strategy.
    Inserts the position into PG live_trades so the strategy begins
    managing its exit. Body requires symbol, direction, qty, entry_price."""
    ...

def recon_accept(...):
    """Accept the exchange-reported size for a drift conflict.
    Overwrites PG live_trades qty with the exchange's value."""
```

The semantic difference is real and the docstrings are clear. **The UI dialog is not.** Both endpoints currently use:
- `recon_adopt` dialog: `severity: "med"` per `v3_ext.jsx:716-720` (when state is `unmanaged` vs `conflict`).
- No typed-confirm on either by default — only when state == "conflict" is severity `high` (`v3_ext.jsx:716`).

A wrong choice creates a phantom position (adopt a real exchange position into PG when it should have been ignored as operator-owned spot) or silently overwrites PG with wrong qty.

**Mitigation:**
- Both `recon_adopt` and `recon_accept` should be `severity: "high"` with typed confirm.
- Both should be **rejected** unless `confirm_venue_verified=true` is in the body — same pattern as `reconcile_trade_closed` (`manager.py:1380-1384`).
- Audit row should capture `before` (current PG state) and `after` (operator's intended state). Today `_queue_command` records only the new payload.

### H7 — Orphan-purge requires `confirm:true` but **does not require typed confirmation in the UI**

**Files:** `v3_app.jsx:2475-2480`, `nt_data.js:1357-1363`, `manager.py:4873-4907`.

```python
if not confirm:
    raise HTTPException(400, "confirm: true required to purge")
```

```javascript
// nt_data.js:1357-1363
purgeOrphans: function (ids) {
  return apiFetch("/api/v1/admin/orphans/purge", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ids: ids, confirm: true}),  // ← always true
  })...
```

The UI **always** sends `confirm:true`. The `confirm` flag is a tautology — operator's confirm-dialog click sets it. There is no typed-confirm at the UI for orphan purge. `purge` is irreversible (DELETE).

**The audit row is good** — `_audit_v3("orphan_purge", f"ids={ids}", "success", f"deleted={deleted}")` — but it captures only IDs, not row contents. Once deleted, the only forensic record is `id=42 deleted` with no symbol / qty / entry_price preserved.

**Mitigation:**
- Add `confirmWord:"PURGE"` to the v3_app dialog for orphan purge (today `v3_app.jsx:2478` does not show typed-confirm).
- Before DELETE, INSERT the row into a `nui_orphans_purged_archive` table (or write the full row JSON into `nui_audit_log.detail`).

### H8 — `forceexit` endpoint has 24h "stale" reaper; force-exit-stuck-pending is invisible for 24h

**Files:** `manager.py:392-424` (`_reap_stale_pg_commands`), `v3_app.jsx` no stale-command surface.

```python
"""Expire PG commands stuck in PENDING state for >24h every hour."""
```

If a strategy is dead/disconnected and the operator force-exits, the command sits in `commands.state='PENDING'` until either (a) the strategy comes back, (b) 24h elapses and the reaper expires it, or (c) the operator notices and acts. **The UI does not surface "your force-exit hasn't been picked up in 5 min"** — it returns `command_id` and a `state:"PENDING"` envelope (`manager.py:2397-2402`) and the toast says "Exit command queued".

For force-exit specifically — a command that the operator runs because they want positions closed *now* — a 5-minute pending is alarming, a 30-minute pending is a crisis, a 24-hour pending is a compliance event. The dispatch SLA fields exist (`commands.oldest_pending_age_s` in `/admin/command_metrics`) but no UI alert is wired.

**Severity rationale:** med-high. Operator's mental model is "I clicked force-exit, the position is closing". Reality is "I queued a request that may never be processed".

**Mitigation:**
- The Failed Entries / Commands UI should show every PENDING `force_exit` / `set_risk_state` command older than 60s with a red banner.
- `_reap_stale_pg_commands` 24h is appropriate for `start`/`stop`/`reload_config`. For trade-affecting actions (force_exit, modify_stop, reduce_position, set_risk_state), the threshold should be 5-15 min and produce a **notification**.

### H9 — `risk/rate-utilization` is **advisory only**; manager does not pre-reject orders that would breach

**Files:** `manager.py:2750-2798`.

The endpoint reads `submit_rate_*` and `modify_rate_*` stats from `portfolio_stats` published by the bridge actor every `stats_calc_interval_min` (default 15m). The manager **never rejects** an order based on these. Multiple strategies hitting the rate cap simultaneously will all queue at the strategy/RiskEngine layer, with no manager-level coordination.

**Race scenario** (audit plan §3): strategy A and strategy B both ready to send orders. Both check `current_orders_per_min` via the *strategy's local view*. Both pass. Both send. Cap exceeded.

This is by design — the audit comment at `manager.py:2755-2760` says "AL-P2-ACCT-003: Reads the latest submit/modify rate stats... Published every stats_calc_interval_min (default 15m)". 15m is a forever-stale view; it cannot enforce.

**Mitigation:** out of NUI scope, but worth noting. The cross-strategy rate-limit enforcement must live in NT core / the bridge, not NUI. Document this in `OPERATIONS.md`.

### H10 — Heartbeat-clear is destructive and `severity:"med"` only

**Files:** `manager.py:4027-4050`, `v3_app.jsx:1925`.

```python
db.execute(
    "UPDATE strategies SET last_heartbeat=NULL, status='offline' WHERE id=?",
    (r["id"],)
)
```

Setting `status='offline'` flips the manager's view of the strategy. Subsequent kill-switch, force-exit, `cap_*` checks all behave as if the strategy is gone. If the heartbeat *had only just* resumed when the operator clicked "Clear stale heartbeats", the strategy is now flagged offline but still trading on the venue. The next force-exit / kill will skip it (`NTStore.strategies` filtered by status).

The dialog has `confirmLabel:"Clear stale"` and `severity:"med"` — no typed confirm.

**Mitigation:** `severity:"high"` + typed confirm. Or, safer: change the implementation to set `status='offline'` only if the heartbeat is **still** stale at the moment of UPDATE (re-check inside the UPDATE WHERE clause).

---

## 4. Minor findings

### M1 — Force-exit sub-paths write 4 different audit records for the same operator click

**Files:** `manager.py:1238-1357`, `manager.py:2256-2415`, `commands.py:75-88`.

Trace one operator force-exit click:
1. `force_exit` runs `_audit_reject` if rejected (reject path only).
2. On accept, calls `submit_command` → inserts PG `commands` row + writes audit row via `_mirror_to_runtime_bus`.
3. `_mirror_to_runtime_bus` calls `_write_audit_log` with `action=action_name` ("CLOSE_POSITION" or "CLOSE_ALL").
4. Strategy actor processes and (presumably) writes `cmd_executed:force_exit` audit row.

Net audit rows for one click: 2 (manager-side) + 1 (strategy-side terminal). Without correlation IDs threaded through, an investigator must join `command_id`. The schema supports this — `nui_audit_log.command_id` (`27_manager_tables.sql:133`) — but only the runtime mirror passes it; the durable PG `commands.id` is captured separately. A single end-to-end UUID would be cleaner.

### M2 — `clear_stale_heartbeats` audit log writes target=`,join(cleared)` which is **not parseable** for >2 strategies in compliance review

**Files:** `manager.py:4049`, similar at `manager.py:4338`, `manager.py:4866`, `manager.py:4903`.

```python
_audit_v3("clear_stale_heartbeats", target=",".join(cleared) or "none")
```

Comma-joined IDs work for human-readable inspection but a structured audit (JSON) is preferred. `_audit_v3` ignores its `target` argument's structure — same field stores `"a,b,c"`, `"42"`, `"binance-strategy"`. Parsing for compliance reports is brittle.

### M3 — `recon_adopt` writes audit via `_queue_command` only; no `before` snapshot

**Files:** `manager.py:3713-3733`.

The audit row records the new payload (`{symbol, direction, qty, entry_price}`). It does not record the venue's original size at the moment of adoption, the PG state's prior `unmanaged` flag, or who reported the discrepancy first. For a post-incident review of "did we adopt the right thing", this is missing.

### M4 — `pg_backup_skipped` audit row only on lock contention; not on every other failure

**Files:** `manager.py:4248`, contrast `manager.py:4280-4296`.

The advisory-lock-busy path writes an audit row. The `subprocess.Popen` failure path raises HTTPException and may not write an audit row depending on whether the exception escapes before `_audit_v3("pg_backup", ...)`. Operator clicks "backup", gets an error toast, but no audit trail of the attempt.

**Mitigation:** wrap the entire endpoint in a try/finally that always writes an audit row with success/failure + reason.

### M5 — UI severity inconsistency: "Restart manager" is `severity:"high"` (typed confirm), but `clear_stale_heartbeats` and `set-state` operations are `severity:"med"`

**Files:** `v3_app.jsx:1925-1926`, `v3_app.jsx:786-793` (per-strategy actions).

Restart manager (8s downtime, no trading impact) requires typed `RESTART`. Pause entries (active trade-affecting decision) does not. The risk-weighting is inverted from a trading-risk perspective.

### M6 — `last_price_ts` freshness is computed in `pg_trades.py` but **not surfaced in the per-leg dialogs**

**Files:** `pg_trades.py:316-317`, `manager.py:1034-1050`, `v3_app.jsx:1307-1342` (Reduce dialog), `v3_app.jsx:1344-1390` (Force-exit leg dialog).

The Reduce-size dialog computes `closeQty = +(p.qty * v/100).toPrecision(6)` and shows "realises {pnl} @ mark". `mark` here is `p.ltp`, which is `current_price` from `live_trades.current_price` — possibly stale. The UI does not display `last_price_ts` to the operator. If the price feed has been broken for an hour, the operator sees yesterday's mark and may be surprised by the actual fill price.

**Mitigation:** in both per-leg dialogs, display `last_price_ts` age. If >5 min, highlight in `var(--warn)`.

### M7 — No max-slippage cap for market force-exit

**Files:** `manager.py:1238-1357`, `nt_data.js:1094-1103`.

`forceExit(sid, "all", "market")` ships through with `ordertype=market`. No `max_slippage_bp` field is sent, accepted, or enforced at the manager. In a fast market, force-exit at market could cause >50bp slippage on illiquid alts. The operator dialog warns "Takes liquidity. Fills at best available price — slippage possible on thin books." (`v3_app.jsx:1365`) but does not let the operator set a cap.

**Mitigation:** out of UI scope mostly (NT core enforcement) but the manager could pass `max_slippage_bp` to the strategy as a soft target.

### M8 — Funding adjustments are surfaced via `/risk/funding` but **not joined into per-strategy `pnl_today` / `pnl_30d`**

**Files:** `manager.py:1514-1586` (`get_profit`), `manager.py:2672-2726` (`get_funding_summary`).

`get_profit` computes `profit_today` from `live_trades.pnl_abs` only. Funding is a separate stream in `funding_adjustments` table, surfaced via `/risk/funding`. The two are never joined. Operators see PnL excluding funding; the funding tile shows funding excluding PnL. Reconciling to venue requires manual sum.

**Severity rationale:** financial-correctness lens (L-3) likely covers this in detail; from trading-risk perspective the issue is operator confusion and post-trade attribution.

**Mitigation:** add `pnl_with_funding_today` field to `get_profit`. Funding *is* part of equity.

### M9 — Notification feed is read-only; no Telegram-confirmation that operator-issued commands actually fired

**Files:** `notifications.py`, `postgres/init/29_nui_audit_log_notify.sql`.

Per `29_nui_audit_log_notify.sql:24` — only `cmd_executed:%` audit rows fire telegram. Manager-side `_write_audit_log("force_exit", result="pending")` does NOT. So the operator's telegram silence between issuing the command and the strategy executing it is not visible to anyone monitoring Telegram. This is by design (avoid 3x spam per command — the comment explains the choice) but for high-stakes commands (force_exit, kill_switch) it would be worth a single `cmd_received:force_exit` notification.

### M10 — `/api/v1/risk/set-state` accepts arbitrary state names per regex; no protection against future expansion

**Files:** `manager.py:1957-1959`.

```python
if target not in {"ACTIVE", "REDUCING", "HALTED"}:
    raise HTTPException(422, "state must be one of ACTIVE | REDUCING | HALTED")
```

Hardcoded set is fine. Just noting that `set_risk_state` is queued without re-validation on the strategy side (out of scope), so a coding mistake here propagates downstream as a payload value, not a typed enum.

---

## 5. Cleared concerns

The following items I attacked and could **not** find a defect in (this is a positive finding — the system holds):

- **Force-exit reject path writes audit row before raising HTTPException** (`manager.py:1257-1273`). Both UNMANAGED-trade and MISSING-SYMBOL rejects write to `nui_audit_log` via `_audit_reject`. Audit-on-reject is correct.
- **Force-exit unmanaged guard** (`manager.py:1309-1323`). Correctly refuses per-position close when `nt_position_id` is missing AND `allow_unmanaged=False`. The `allow_unmanaged` opt-in is appropriately gated by an explicit body flag.
- **Reduce-position symbol-mismatch guard** (`manager.py:3615-3622`). If body symbol disagrees with `live_trades.symbol`, refuses with 409. This protects against UI bugs threading the wrong row.
- **Reduce-position unmanaged guard** (`manager.py:3591-3598`). Same as force-exit — fail closed on missing `nt_position_id`.
- **Reduce-position empty-row-symbol guard** (`manager.py:3603-3614`). Refuses to fall back to body symbol when row symbol is empty. Good fail-closed.
- **`reconcile_trade_closed`** (`manager.py:1360-1490`). Requires `confirm_venue_verified=true` (`manager.py:1380-1384`) and a strict `resolution` enum. Writes audit row with full evidence including `note`, `venue_order_id`, `venue_trade_id`. This is the right model for *all* destructive recon endpoints.
- **CSRF gating** is consistent on every state-changing endpoint reviewed (every `_csrf=Depends(require_csrf_token)`).
- **Capability gates** for `stop`, `pause`, `resume`, `add_lock` correctly return 409 (not 200, not 5xx) and avoid writing the command if unsupported.
- **`commands.py:_run_command_reaper`** correctly bumps `retry_count`, marks FAILED after `MAX_RETRIES=3`, and writes a paired audit row (`max_retries_exceeded`). The reaper updates *both* the command and the audit log — keeps them aligned.
- **Force-exit `tradeid='all'` path** correctly enforces `cap_cooperative_stop` indirectly via the underlying CLOSE_ALL→force_exit mapping in `submit_command`. (Note: there is no direct cap gate on `force_exit` itself — by design, force-exit must always work.)
- **Trade row `delete` endpoint is hard-403'd** (`manager.py:1220-1235`) with a clear instruction to use force_exit instead. Good.
- **`/api/v1/risk-status`** correctly aggregates from `metadata.risk_trading_state` and `equity_snapshots.drawdown_pct`. Reads (not writes) — no risk.

---

## 6. Risk register summary

| ID | Lens | What could break | Likelihood | Impact | Mitigation status |
|---|---|---|---|---|---|
| C1 | trading | Kill-switch partial fan-out failure leaves strategies live | HIGH | CRITICAL | Open — recommend server-side `/risk/kill-all` |
| C2 | trading | `cap_reset_halt` gate refuses HALTING for capability-missing strategies | HIGH | CRITICAL | Open — split capability per direction |
| C3 | trading | Force-exit limit→market 30s escalation is UI-only label | MEDIUM | CRITICAL | Open — server-side enforcement OR honest dialog |
| C4 | trading/security | `nui_audit_log` UPDATE/DELETE not REVOKE'd from manager role | LOW | HIGH | Open — split roles or amendments table |
| H1 | trading | killSwitchFlat: forceExit succeeds but HALT fails, no rollback | MEDIUM | HIGH | Open — atomic endpoint |
| H2 | trading | `actor='web_ui'` hardcoded; no operator id in audit | LOW today, HIGH future | MEDIUM | Open — propagate JWT sub |
| H3 | trading | `modify_stop` no LTP-sanity check, accepts unmanaged rows | LOW (UI button removed) | HIGH | Open — backend validation |
| H4 | trading | `reduce_qty` with no upper-bound check | LOW (UI sends pct only) | MEDIUM | Open — clamp at manager |
| H5 | trading | `reset_halt` is `severity:"med"`; halt-state persists across restarts | MEDIUM | MEDIUM | Open — UI severity + visibility |
| H6 | trading | `recon_adopt` / `recon_accept` semantics not enforced by typed-confirm | MEDIUM | HIGH | Open — typed confirm + before-state in audit |
| H7 | trading | Orphan purge has no typed-confirm in UI; row contents lost on DELETE | LOW | MEDIUM | Open — typed confirm + archive table |
| H8 | trading | Stale force-exit pending-command reaper is 24h, no UI alert | MEDIUM | HIGH | Open — surface stuck commands |
| H9 | trading | `risk/rate-utilization` is advisory; no manager-level pre-rejection | HIGH | LOW | Out of NUI scope; document |
| H10 | trading | `clear_stale_heartbeats` race: just-resumed hb gets nullified | LOW | MEDIUM | Open — re-check inside UPDATE |
| M1-M10 | trading | various paper-cuts (audit format, severity, missing data) | varies | LOW | Open |

---

## 7. Suggested follow-up INT items (ranked)

1. **INT-NUI-TRADE-001 (C1+C2+H1):** add atomic server-side `POST /api/v1/risk/kill-all-flat` that enqueues halt-state and force-exit commands for every strategy in one transaction, bypasses `cap_reset_halt` for HALT direction, and writes a single audit row with per-strategy results. Replace `NTBus.killSwitch()` and `NTBus.killSwitchFlat()` client fan-outs with this single call.
2. **INT-NUI-TRADE-002 (C3):** either (a) implement server-side limit→market escalation enforcement for force-exit, or (b) remove the limit option from per-leg force-exit dialogs entirely and update the operator-facing copy.
3. **INT-NUI-TRADE-003 (C4):** split DB roles so the manager has INSERT-only on `nui_audit_log`. Move the reaper's row-amendment writes to a paired `nui_audit_log_amendments` table.
4. **INT-NUI-TRADE-004 (H2):** propagate JWT `sub` claim into `_write_audit_log` and `_audit_v3` — replace hardcoded `"web_ui"` with the actual operator identifier; persist `client_ip` in `detail`.
5. **INT-NUI-TRADE-005 (H3):** harden `/strategies/{sid}/trades/{trade_id}/modify_stop` — re-add unmanaged-row, status, and LTP-sanity checks mirroring the `reduce` endpoint; gate by `cap_modify_stop`.
6. **INT-NUI-TRADE-006 (H6):** require `confirm_venue_verified=true` on `recon_adopt` and `recon_accept`; capture `before` state in audit detail; bump UI severity to `"high"`.
7. **INT-NUI-TRADE-007 (H7+M3):** archive orphan rows before DELETE; require typed `PURGE` in UI.
8. **INT-NUI-TRADE-008 (H8):** add a "Stuck commands" widget that surfaces force_exit / set_risk_state / kill commands with `state='PENDING'` and age >60s; tighten reaper threshold for trade-affecting actions to 5 min.
9. **INT-NUI-TRADE-009 (M6+M8):** in per-leg dialogs, display `last_price_ts` age and warn if >5 min; integrate funding into `pnl_today` / `pnl_30d` aggregates.
10. **INT-NUI-TRADE-010 (H5+H10+M5):** UI severity audit — promote every trade-affecting endpoint to `"high"` (clear-stale-heartbeats, reset_halt, pause, resume, recon_adopt, recon_accept).

---

## 8. Architecture observations

- **Client-side fan-out for "kill all" is the wrong primitive.** The pattern of `Promise.all(sids.map(...))` from JavaScript is fine for refresh / polling but inappropriate for safety-critical commands. A single server-side endpoint that takes the whole intent (HALT EVERY STRATEGY) and atomises it is the correct primitive. C1+C2+H1 are all symptoms of this same architectural choice.
- **Audit immutability is application-layer only.** The schema grants `UPDATE` to the same role that writes audits. C4 is the immediate problem; the deeper issue is that audit-trail tamper-resistance was treated as a code-discipline concern, not an isolation concern. The bridge `audit_log` table (`11_trading_ops_schema.sql:118-129`) at least REVOKEs UPDATE from `trading_ops_writer` — `nui_audit_log` should follow the same pattern.
- **Strategy-side honesty.** Several "promises" in the operator UI (30s limit-fallback, capability gates, halt thresholds) are honoured by *strategy code* that's out of audit scope. The manager makes no attempt to verify that the strategy actually implemented the contract. A `cap_*` registry is a start; a `cap_*_verified` registry (with periodic ping-test from manager to strategy) would be next.
- **Operator id propagation.** Every audit row, every command, every trade-affecting decision should be attributable to a specific identity (operator UUID, JWT subject, even just `client_ip+session_id`). Today the system records "web_ui did it" — useful only when there is exactly one operator. As the system matures (multi-operator, on-call rotations, regulatory review), this gap widens.
- **Force-exit is currently the only emergency primitive that always works.** Kill-switch is gated. Set-risk-state is gated. Pause/resume is gated. Force-exit with `tradeid='all'` is the unconditional escape hatch — and it's also the most stateful (the strategy must process and act). For a true emergency, the operator's safest bet today is `kill switch` → `flat now`, but the gating defects in C1+C2 mean even this is not 100% reliable. The system needs a bypass-everything "venue-side cancel-all" — either via the bridge's `BinanceHttpClient.cancel_all_orders` directly, or via an out-of-band Binance UI/API key. This should be documented in OPERATIONS.md as the last-resort manual fallback.

---

**End of L-5 trading lens.**
