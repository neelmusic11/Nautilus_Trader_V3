# Phase 15 Universal Command Lifecycle Lead Audit

**Date:** 2026-06-19  
**Auditor stance:** software lead / adversarial code-review pass  
**Scope:** `force_exit/reduce -> Phase 15 Universal Command Lifecycle`, canonical SoT `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md`, NT-V3 manager/SDK/runtime code, Nautilus_Strategies shared command lifecycle/projection/bridge code, active strategy wiring, and live runtime/DB evidence available on this host.

## Verdict

**NOT APPROVED for live-money release as a completed universal command lifecycle.**

The force-exit reference implementation is substantially improved and mostly coherent with NT-core mechanics: commands are persisted through canonical ingress, bridge claims `force_exit`, strategies execute on the NT loop via `commands.exec.{sid}`, close orders are tagged `cmd:<command_id>`, and projection completion is driven from real order/position events rather than submit-return optimism.

However, the completed-development claim is not supported by empirical evidence. The canonical document itself still marks **3g live e2e** as remaining and **M-CL4..M-CL9** as unchecked. The live DB has the schema, but it has **zero `nui_commands` rows, zero `live_trades` rows, and no recent lifecycle logs**, so there is no production trace proving row -> tagged close -> fill -> `PositionClosed` -> `completed`.

Trading-live-with-real-money bar: **fail closed until the blockers below are fixed/proven.**

## Evidence Collected

### Runtime and DB

- Running services included manager and active strategy containers (`nt-v3-manager`, `nt-v3-ns4dca-ctl`, `nt-v3-s4-ralli-v1`, `nt-v3-s5-elliot-v5ho-30m`, `nt-v3-s8-elliotv5ho-5m`, `nt-v3-at-v11-ho`).
- The live DB has schema migrations applied:
  - `48_nui_commands_lifecycle.sql` applied at `2026-06-19 08:01:11.994538+00`.
  - `49_nui_commands_target_positions.sql` applied at `2026-06-19 08:01:12.063334+00`.
- The live `nui_commands` table has the expected Phase 15 columns: `lifecycle_state`, `correlation_id`, `idempotency_key`, `target_position_ids`, `failure_stage`, `error_code`, `venue_raw`, `next_action`, `client_order_ids`.
- Runtime proof gap:
  - `select ... from nui_commands order by id desc limit 20;` returned **0 rows**.
  - `select strategy_id,status,count(*) from live_trades group by ...;` returned **0 rows**.
  - Recent manager and `ns4dca` logs had no matches for `cmd-lifecycle`, `commands.exec`, `force_exit`, `CommandProjection`, `no_consumer`, or `manual_action`.

### Tests Run

Nautilus_Strategies:

```bash
python3 -m pytest -q -p no:cacheprovider \
  tests/test_command_lifecycle.py \
  tests/test_command_lifecycle_fleet_gate.py \
  tests/test_command_projection.py \
  tests/test_force_exit_callback_guard.py \
  tests/test_s11_force_exit_null_client_guard.py \
  strategies/shared/tests/test_force_exit_bridge_claim_publish.py
```

Result: **132 passed in 0.57s**

NT-V3:

```bash
python3 -m pytest -q -p no:cacheprovider \
  tests/test_command_projection_pg.py \
  tests/test_command_projection_vocab_sync.py \
  tests/test_force_exit_command_routing.py \
  tests/test_sdk_command_lifecycle_helpers.py \
  tests/test_enqueue_command_behavioral.py \
  tests/test_enqueue_durable_command_nui_commands.py \
  tests/test_command_norm_vendor_sync.py \
  tests/test_f003_atomic_command_claim.py \
  tests/test_kill_switch_daemon_force_exit_payload.py
```

Result: **113 passed in 10.92s**

These gates are useful, but they do not replace the missing live 3g proof.

## Step Audit

### M-CL1: Schema, Canonical Ingress, Producer Bypasses

**Status: accepted for the audited surface.**

Evidence:

- Schema adds lifecycle/correlation/idempotency/evidence columns and a lifecycle CHECK constraint in `postgres/init/48_nui_commands_lifecycle.sql:27-90`.
- `target_position_ids` exists in `postgres/init/49_nui_commands_target_positions.sql:15`.
- Canonical ingress normalizes aliases and writes `status='pending'`, `lifecycle_state='queued'`, `correlation_id`, `idempotency_key`, audit row, and `pg_notify('nui_cmd_pending', sid)` in `nui/manager/commands.py:117-145` and `nui/manager/commands.py:193-260`.
- `enqueue_durable_command` routes `CLOSE_POSITION` through canonical ingress from `nui/manager/routers/trades.py:285-296`.

NT-core loyalty:

- This step is manager/DB ingress and does not submit orders. It is loyal to NT-core because it stops at persisted intent and does not bypass NT order execution.

Adversarial result:

- The active idempotency index keys off the legacy `status` mirror (`done`/`failed` release), which is compatible with mixed consumers during rollout.
- Missing-column failures are not silently deduped; non-unique errors propagate.

Residual:

- Universal coverage is not complete until all command producers are proven to call this ingress under M-CL9.

### M-CL2: Order Event Projection

**Status: accepted for tagged order commands.**

Evidence:

- `extract_command_id()` only correlates exact `cmd:<digits>` tags in `strategies/shared/command_projection.py:110-128`.
- `lifecycle_for_order_event()` refuses false success: `FILLED` becomes `completed` only when `leaves_qty <= 0`; unknown leaves becomes `partially_filled`; reject/deny never complete in `strategies/shared/command_projection.py:152-185`.
- The bridge projects order events after persisting order-event data in `strategies/shared/nui_bridge_actor.py:1279-1314`.
- Multi-target `force_exit` demotes an order-path `completed` to `partially_filled` so the first filled close cannot complete a close-all command while other targets remain open in `strategies/shared/command_projection.py:271-287`.

NT-core loyalty:

- NT `Strategy` subscribes to `events.order.{self.id}` and `events.position.{self.id}` in `nautilus_core/nautilus_trader/trading/strategy.pyx:321-323`.
- NT close helpers accept `tags` for close orders in `nautilus_core/nautilus_trader/trading/strategy.pyx:1351-1410` and `nautilus_core/nautilus_trader/trading/strategy.pyx:1420-1490`.
- NT publishes order initialized events on `events.order.{strategy_id}` in `nautilus_core/nautilus_trader/trading/strategy.pyx:856-858` and `nautilus_core/nautilus_trader/trading/strategy.pyx:948-950`.

Adversarial result:

- The design is materially better than submit-return completion. It uses NT event truth and sticky terminal/no-resurrection rules.
- The remaining risk is live/runtime proof, not the static design of M-CL2.

### M-CL3 3a: `target_position_ids` Schema

**Status: accepted.**

Evidence:

- Migration file exists and is applied live: `postgres/init/49_nui_commands_target_positions.sql:15`.
- Runtime DB confirms `target_position_ids` exists as an ARRAY column.

Adversarial result:

- Schema is live on this host. The prior apply-gated risk is closed for this runtime.

### M-CL3 3b: SDK `command_id` -> `cmd:<id>` Tags

**Status: accepted for `force_exit` close helpers.**

Evidence:

- `close_position(... command_id=None)` documents and passes `command_id` into `_submit_close_via_pg` in `nui/sdk/client.py:1586-1635`.
- `close_all_positions(... command_id=None)` passes the same command id into every target close in `nui/sdk/client.py:1651-1701`.
- `_submit_close_via_pg` writes `order_kwargs["tags"] = [f"cmd:{command_id}"]` before market/limit order creation in `nui/sdk/client.py:2128-2174`.

NT-core loyalty:

- This uses NT-supported order tags and `actor.submit_order(order, position_id=PositionId(...))`, so the command correlation rides the native NT order/event path.

Adversarial result:

- Correct for force-exit. It is not universal: `reduce_position()` still calls `close_position()` without a command id and the default reduce fallback submits untagged orders.

### M-CL3 3c: Bridge Claim/Publish, No Bridge Completion

**Status: accepted for `force_exit`.**

Evidence:

- Bridge atomically claims `force_exit`, sets `status='processing'`, and sets `lease_expires_ts=NULL` in the same `UPDATE ... RETURNING` in `strategies/shared/nui_bridge_actor.py:4816-4836`.
- Bridge publishes `commands.exec.{sid}` for `force_exit` and explicitly does not mark done in `strategies/shared/nui_bridge_actor.py:4854-4864` and `strategies/shared/nui_bridge_actor.py:4887-4932`.

NT-core loyalty:

- Bridge does not try to resolve a strategy through the broken `cache.strategy()` path. It claims DB work and publishes onto the in-process NT msgbus, leaving actual order submission to the strategy actor.

Adversarial result:

- This closes the original multi-consumer silent no-op and false-success pattern for `force_exit`.
- The bridge still uses a legacy path for `kill_switch`, explicitly deferred to M-CL5 in `strategies/shared/nui_bridge_actor.py:4803-4805`.

### M-CL3 3d: Strategy `commands.exec.{sid}` Subscription and Execute

**Status: accepted for the 7 active launch-overlay strategies; incomplete for systemwide/future admission.**

Evidence:

- Shared lifecycle validation/execution lives in `strategies/shared/command_lifecycle.py:66-213`.
- It subscribes `commands.exec.{nui_client.strategy_id}` idempotently in `strategies/shared/command_lifecycle.py:273-319`.
- Active fleet gate resolves runnable strategies from live overlays and asserts each installs the lifecycle in `tests/test_command_lifecycle_fleet_gate.py:88-114` and `tests/test_command_lifecycle_fleet_gate.py:146-158`.
- Gate also asserts no active runnable strategy registers daemon `force_exit` in `tests/test_command_lifecycle_fleet_gate.py:163-172`.

NT-core loyalty:

- Correct for active strategies because execution happens in the strategy process on the NT msgbus path, not in the SDK daemon thread.

Adversarial result:

- The active fleet is covered.
- Systemwide/future coverage is not complete. Dormant or manually runnable strategy files still contain the old daemon callback path:
  - `strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1_2_NT.py:2533`
  - `strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py:2652`
  - `strategies/S7/S7_VisionDonchianChand_Binance/VisionDonchianChand_NT.py:2573`
  - `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT_Futures.py:1897`
  - `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/_adaptive_trend_v11_v1_frozen.py:4048`

### M-CL3 3e: Position-Flat Completion

**Status: accepted by static/test evidence; live proof still missing.**

Evidence:

- Bridge calls `project_position_event()` on `PositionClosed` in `strategies/shared/nui_bridge_actor.py:1414-1428`.
- Projection completes only on `PositionClosed` and only when all other target positions are proven flat in `strategies/shared/command_projection.py:376-455`.
- Proof-of-flat requires `live_trades.status IN ('closed','reconciled_closed')`; missing rows, open rows, and `closed_orphan` do not count as flat in `strategies/shared/command_projection.py:499-521`.

NT-core loyalty:

- This is loyal to NT-core because semantic success for force-exit is tied to NT position events rather than a submit call or stale DB assumption.

Adversarial result:

- The polarity is money-safe: absence of an open row is not treated as flat.
- The missing live 3g proof is still a blocker because no real row/fill/position close trace exists in the runtime.

### M-CL3 3f: No-Consumer Reaper Backstop

**Status: accepted.**

Evidence:

- `_sweep_no_consumer()` moves aged lease-free `processing` commands to `manual_action_required`, with `failure_stage='no_consumer'`, `error_detail='no_consumer_processing_timeout'`, and still-open evidence in `nui/manager/commands.py:366-463`.
- The normal reaper invokes it in a separate transaction and tracks sweep failure metrics in `nui/manager/commands.py:611-648`.

NT-core loyalty:

- Correctly does not invent execution state. It escalates uncertainty to operator action instead of submitting orders or claiming flatness.

Adversarial result:

- This is fail-safe. A stuck claimed command becomes visible instead of silently rotting or being double-executed through a lease requeue.

### M-CL3 3g: Live E2E on a Real Position

**Status: failed / not evidenced.**

Evidence:

- Canonical doc states **remaining: 3g (live e2e on a real position)** in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:6`.
- Canonical doc also states M-CL3 is not deployable until 3g proves live behavior in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:8`.
- Live DB has no `nui_commands` rows and no `live_trades` rows.
- Recent runtime logs show no force-exit lifecycle flow.

NT-core loyalty:

- Without a real NT position/order/fill/position-close trace, loyalty to NT-core is theoretical. Unit/PG tests are not sufficient for real-money release.

Required proof:

- On a live or properly sandboxed real NT position, capture:
  - command row `queued -> claimed -> submitted_to_exchange/exchange_accepted -> partially_filled/completed`;
  - tagged close order with `cmd:<id>`;
  - NT `OrderFilled`/reject path evidence;
  - NT `PositionClosed` event for close-all semantic completion;
  - DB final row `status='done'`, `lifecycle_state='completed'`, `completed_at`, `client_order_ids`, `target_position_ids`;
  - rejection path -> failed with venue evidence;
  - duplicate/double-click -> no double close;
  - no-consumer path -> `manual_action_required`.

### M-CL3 3h: 2x2 Capstone

**Status: accepted as a static/test gate; not a replacement for 3g.**

Evidence:

- Canonical doc marks 3h done in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:6`.
- Targeted tests passed: 132 NS + 113 NT-V3.

Adversarial result:

- The prior 2x2 findings appear to have driven real fixes, especially close-all false-completion and no-consumer backstop.
- It cannot prove live exchange/adapter/order/position event timing.

### M-CL3 3i: Fleet Admission Gate

**Status: accepted for active overlays; incomplete for all current/future strategies.**

Evidence:

- Gate resolves active launch overlays from `NT-V3/strategies.d/*.yml` and maps them to strategy files in `tests/test_command_lifecycle_fleet_gate.py:88-114`.
- It asserts every active runnable strategy installs lifecycle and none register daemon `force_exit` in `tests/test_command_lifecycle_fleet_gate.py:146-172`.
- Template carries the installer requirement in `tests/test_command_lifecycle_fleet_gate.py:177-183`.

Adversarial result:

- Good active-fleet protection.
- Not enough for the user's stated requirement of “all current and future strategies and systemwide application” because non-overlay strategy files can still be manually activated or copied forward with stale daemon callbacks.

### M-CL4: Remaining Order Commands

**Status: not implemented.**

Evidence:

- Canonical doc marks M-CL4 unchecked in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:6` and defines it as moving `reduce_position`, `resubmit_order`, `cancel_order`, `modify_stop` onto the same on-loop path in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:346`.
- SDK still wires daemon defaults for `reduce_position`/`resubmit_order` in `nui/sdk/client.py:1511-1568`.
- `reduce_position()` calls `close_position()` without `command_id` in `nui/sdk/client.py:1637-1649`.
- The NT-cache fallback path submits an untagged order via `actor.submit_order(order)` in `nui/sdk/client.py:2182-2281`.

NT-core loyalty:

- This is disloyal to the Phase 15 architecture for order commands because it preserves off-loop daemon execution and untagged order submission for reduce.

Trading risk:

- A reduce/resubmit failure can still become opaque or falsely successful relative to the universal lifecycle target.

### M-CL5/M-CL6: Kill Switch, Non-Order Lifecycle, UI Semantics

**Status: not implemented / mismatch exists.**

Evidence:

- Canonical doc marks M-CL5 and M-CL6 unchecked in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:6`.
- Backend global kill switch enqueues only `set_risk_state` `HALTED` per strategy in `nui/manager/routers/strategies_2.py:192-236`.
- UI copy promises flatten/cancel/halt in one path:
  - System health kill switch says “flatten every open position” and “Every open order -> cancel” in `nui/manager/static/v3/components/v3_app.jsx:1931`.
  - Global picker offers `halt_flat` with “All positions -> MARKET-CLOSE” in `nui/manager/static/v3/components/v3_app.jsx:2719-2740`.
  - Dispatch calls `NTBus.killSwitch(mode)` in `nui/manager/static/v3/components/v3_app.jsx:2430-2435`, but the audited backend route does not implement flatten semantics.

NT-core loyalty:

- A UI confirmation that claims market-close must enqueue force-exit/close commands and prove completion from NT order/position events. The current audited backend only halts risk state.

Trading risk:

- Operator may believe the fleet is flat when it is only halted.

### M-CL7/M-CL8/M-CL9: Telegram, Bypass Logging, Final Universal Audit

**Status: not implemented / not evidenced.**

Evidence:

- Canonical doc marks M-CL7, M-CL8, and M-CL9 unchecked in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:6`.
- The plan defines the remaining deliverables in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:349-351`.

NT-core loyalty:

- Not enough evidence to claim every order mutation and every command path is auditable systemwide.

## Findings

### F1 Critical: Phase 15 Cannot Be Called Complete Without 3g Live E2E Evidence

The canonical plan still marks live 3g as remaining, and runtime inspection found no command rows, no trade rows, and no lifecycle logs. Passing unit/PG tests are necessary but insufficient for a real-money trading release.

Required action:

- Execute and archive the 3g live e2e evidence packet listed above before claiming M-CL3 deployable.

### F2 Critical: Universal Lifecycle Scope Is Not Implemented Beyond Force-Exit Reference

M-CL4..M-CL9 remain unchecked. `reduce_position` and resubmit defaults are still SDK-daemon paths, and reduce can still submit untagged orders. The universal objective in `docs/dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md:31-41` is therefore not met.

Required action:

- Complete M-CL4 before any claim that all order commands are lifecycle-owned.
- Block or clearly label reduce/resubmit/cancel/modify as legacy until migrated.

### F3 Critical: Kill Switch UI Can Overstate Flattening Semantics

The UI presents kill switch / halt+flat as market-closing positions, while the audited backend global kill switch route only enqueues `set_risk_state=HALTED`.

Required action:

- Either make `halt_flat` enqueue and track force-exit/close commands through Phase 15 lifecycle, or change UI copy and mode availability so it only promises halt.
- Do not present kill switch as flat unless NT event-backed lifecycle rows prove flat.

### F4 High: Fleet Gate Covers Active Overlays, Not All Current Strategy Files

Active overlay strategies pass the lifecycle admission gate. Several present strategy files still register daemon `force_exit`. If any are reactivated, manually launched, or copied forward, they bypass the Phase 15 contract.

Required action:

- Extend admission rules to all non-archived strategy modules, or mark stale/frozen/shelved modules with explicit non-runnable manifests and tests.
- At minimum, fail CI on any non-archived `set_command_callback("force_exit", ...)` occurrence.

### F5 Medium: Source Comments Still Describe the Known-Broken `cache.strategy()` Design

`nui/sdk/client.py:1303-1314` says force_exit is executed synchronously on the loop via `cache.strategy(...)`, which contradicts the final bridge-publish strategy-msgbus design. `strategies/shared/nui_bridge_actor.py:4903-4905` also carries stale deploy-gate wording.

Required action:

- Update comments/docs that future implementers will read before touching this path.
- Treat architecture-comment drift as a release hygiene item because this bug originally came from an architectural misunderstanding.

## Release Criteria Before Live Money

1. Complete 3g with archived DB rows, logs, order ids, position ids, and screenshots/queries proving success, reject, duplicate, and no-consumer paths.
2. Complete M-CL4 or explicitly disable/legacy-label remaining order commands so they cannot be mistaken for lifecycle-owned actions.
3. Fix kill switch UI/backend semantics so halt-only and halt+flat cannot diverge.
4. Extend fleet admission beyond active overlays or formally quarantine stale strategy files.
5. Update stale comments and architecture docs that still describe the broken bridge-executes/cache-strategy design.
6. Run final M-CL9 audit after M-CL4..M-CL8 are implemented.

## Overall Assessment

The force-exit reference implementation is directionally correct and substantially safer than the pre-Phase-15 architecture. Its core design is loyal to NT: persist intent, execute on the strategy/NT loop, tag orders, project from real order and position events, and escalate uncertainty instead of reporting false success.

The system is **not yet at live-money quality as a universal command lifecycle** because the remaining scope is real, and the only missing proof is the proof that matters most: a live command actually closing a real NT position and completing from NT events.

## Re-Audit Addendum 2026-06-19

**Request:** re-audit the findings and verify which issues are still left.

**Result:** the original release verdict remains unchanged. The schema/runtime readiness improved relative to the older deploy-gate concern because init `48` and `49` are applied in the live DB, but the core blockers remain open.

### Fresh Verification

Runtime:

- Active containers are up and healthy, including `nt-v3-manager`, `nt-v3-ns4dca-ctl`, `nt-v3-s4-ralli-v1`, `nt-v3-s5-elliot-v5ho-30m`, `nt-v3-s8-elliotv5ho-5m`, and `nt-v3-at-v11-ho`.
- Live DB still has init `48_nui_commands_lifecycle.sql` and `49_nui_commands_target_positions.sql` applied.
- Live DB still has the expected command lifecycle columns.
- Live DB still has **0 `nui_commands` rows** and **0 `live_trades` rows**.
- Recent manager and `ns4dca` logs still have no lifecycle trace for `force_exit`, `commands.exec`, `CommandProjection`, `cmd-lifecycle`, `no_consumer`, or `manual_action`.

Tests:

```bash
# Nautilus_Strategies
python3 -m pytest -q -p no:cacheprovider \
  tests/test_command_lifecycle.py \
  tests/test_command_lifecycle_fleet_gate.py \
  tests/test_command_projection.py \
  tests/test_force_exit_callback_guard.py \
  tests/test_s11_force_exit_null_client_guard.py \
  strategies/shared/tests/test_force_exit_bridge_claim_publish.py
```

Result: **132 passed in 1.67s**

```bash
# NT-V3
python3 -m pytest -q -p no:cacheprovider \
  tests/test_command_projection_pg.py \
  tests/test_command_projection_vocab_sync.py \
  tests/test_force_exit_command_routing.py \
  tests/test_sdk_command_lifecycle_helpers.py \
  tests/test_enqueue_command_behavioral.py \
  tests/test_enqueue_durable_command_nui_commands.py \
  tests/test_command_norm_vendor_sync.py \
  tests/test_f003_atomic_command_claim.py \
  tests/test_kill_switch_daemon_force_exit_payload.py
```

Result: **113 passed in 42.88s**

### Issue Status After Re-Audit

| Finding | Current status | Evidence-backed disposition |
|---|---|---|
| F1 — Missing 3g live e2e proof | **Still open / critical** | Canonical plan still says `remaining: 3g`; live DB has no command/trade rows and no lifecycle logs. Tests prove units/PG behavior, not real NT position lifecycle. |
| F2 — Universal lifecycle scope incomplete | **Still open / critical** | Canonical plan still marks M-CL4..M-CL9 unchecked. `reduce_position`/`resubmit_order` remain SDK-daemon defaults; reduce can still submit untagged orders. |
| F3 — Kill switch UI/backend flatten mismatch | **Still open / critical** | Backend global kill switch still enqueues only `set_risk_state=HALTED`; UI still advertises flatten/cancel/halt and `halt_flat` market-close semantics. |
| F4 — Fleet gate active-overlay only | **Still open / high** | Active fleet gate is green, but non-overlay/current strategy files still contain daemon `set_command_callback("force_exit", ...)` calls. |
| F5 — Stale architecture comments | **Still open / medium** | `nui/sdk/client.py:1303-1314` still describes synchronous execution via `cache.strategy(...)`; bridge docstring still has stale 3c deploy-gate wording. |

### Confirmed Closed/Downgraded Item

- **Live schema application concern:** closed for this runtime. The live DB confirms both init `48` and `49` are applied and required columns exist. This does **not** close 3g because schema presence is not runtime execution proof.

### Re-Audit Verdict

The implementation remains **acceptable as a force-exit reference implementation under test**, but **not acceptable as a completed universal command lifecycle for live-money trading**. The remaining blockers are not speculative: they are present in the canonical plan, current code, and runtime evidence.
