# Phase 15 — Universal Auditable Command Lifecycle (force_exit = reference impl)

> **Status:** APPROVED 2026-06-16 — IMPLEMENTING (big-bang M-CL1..9, then live test). Decisions
> locked in §8. Operator authorized freeze-break / system shutdown to go faster. Update this doc
> after EACH step (operator-set process).
> **Live progress:** M-CL1 ✅ · M-CL2 ✅ · M-CL3 ◐ (3a schema + 3b SDK tags + 3c bridge claim/publish&revert + 3d-core shared command_lifecycle.py [24 gates] + 3d-SDK-helpers [17 gates] + **3d-wiring ✅** [all 7 runnable strategies + template + stale tests rewritten; daemon force_exit path removed incl. SDK `_default_force_exit`] + **3e ✅** [projection position-flat completion: `project_position_event` + bridge `_on_position_event` hook; PROVEN-flat polarity (audit F1/F2 — closed_orphan/missing-row never false-complete)] + **3f ✅** [no-consumer reaper backstop: `_sweep_no_consumer` in manager `commands.py` — lease-free `processing` aged past 300s → `manual_action_required(no_consumer)` w/ still-open-target evidence; own-txn (tolerates missing init49); 4 real-PG + 2 structural gates] + **3i ✅** [fleet admission gate `test_command_lifecycle_fleet_gate.py`: enumerates the 7 runnable strategies from live launch config (overlays→`--config`→strategy_path), asserts each installs the lifecycle, none on daemon path, template + SDK-default-removed; AST-based] + **3h ✅** [full §1 2×2 capstone, 2 lenses × 2 rounds: Round-1 found A1 CRIT close-all false-complete + cluster A2/A3/A5/A6 + F1/A4/F2/F4/F5 → all FIXED; Round-2 clean of new CRIT/HIGH, both lenses cleared 3g live-readiness; MED/LOW residuals deferred §10] done; **3g RAN LIVE 2026-06-20 — lifecycle MACHINERY proven (command_id=2: queued→claimed→tagged-submit→PositionClosed→completed) BUT found 4 BLOCKING faults (§11): 3G-A dashboard force-exit 422 fleet-wide / 3G-B silent "already flat" no-op on an unresolvable tradeid / 3G-C live_trades left `open` after a successful close / 3G-D orphaned hard_floor stop on a SINGLE close (DF-1/DF-2 RE-OPENED — 3h fixed close-ALL only). 3g STAYS OPEN until 3G-A…D are fixed + 2×2-cleared + re-proven live — force_exit must be "faultless before passing the stage to close" (operator 2026-06-20).**) · M-CL4 ☐ · M-CL5 ☐ · M-CL6 ☐ · M-CL7 ☐ · M-CL8 ☐ · M-CL9 ☐
>
> **⚠ M-CL3 NOT DEPLOYABLE until 3h passes + 3g proves it live (updated 2026-06-18):** 3d (shared strategy subscriber on all 7 runnable + template), 3e (position-flat projection completion, PROVEN-flat polarity), 3f (no-consumer reaper backstop), and **3i (CI fleet-admission gate — every runnable strategy installs the lifecycle, no force_exit on the daemon path, template + SDK-default removed)** are all **DONE** — so a force_exit reaches a strategy, completes from real position-flat events, a stuck row is escalated, and a future un-wired strategy fails CI. **3h DONE** (full §1 2×2 capstone — 2 lenses × 2 rounds; Round-1 found + fixed A1 CRITICAL close-all false-complete + the A2/A3/A5/A6 cluster + F1/A4/F2/F4/F5; Round-2 clean of new CRITICAL/HIGH, both lenses cleared 3g; MED/LOW residuals deferred §10). **The only remaining step is 3g** — the behavioural e2e on a LIVE position (operator authorized the bring-down/build/restart 2026-06-18): forensic capture → bring down → rebuild applying init 48+49 → sequential restart → drive a real Force-Exit and confirm row→fill→PositionClosed→completed (and reject→failed+evidence, double-click→one close, stuck→reaper manual_action). The runtime may be mixed because strategy/SDK code can be bind-mounted while the manager image and DB schema lag; init 48+49 reach live only via Re-Arm / `psql -f`; treat "not pushed" as insufficient safety evidence. 3c-local hardening: force_exit is claimed lease-free ATOMICALLY (audit M1/M2 — no two-commit window, no double-execute via reaper re-queue).
>
> **M-CL1 status (2026-06-16):**
> - ✅ **1a schema** — `postgres/init/48_nui_commands_lifecycle.sql` (lifecycle_state + correlation_id/idempotency_key/failure-evidence cols; CHECK; active-idempotency UNIQUE index; lifecycle/correlation indexes; idempotent, replay-safe). EXPECTED_COUNT 44→45. Gates green: `test_init_file_count` + `test_schema_migrations_drift` (46 pass).
> - ✅ **1b canonical ingress** — `nui/manager/commands.py`: `enqueue_command()` (normalize verb via `_CANONICAL_ALIASES`, assign correlation_id + idempotency_key, persist lifecycle_state='queued' + status='pending' mirror, dedupe via `_lookup_active_command` + active-idempotency index, audit, NOTIFY). `_queue_command` + `enqueue_durable_command` now DELEGATE to it (single code path; return shapes preserved). `CANONICAL_COMMANDS`/`ORDER_COMMANDS` exported. Tests updated + green (`test_enqueue_durable_command_nui_commands` 11, `test_force_exit_command_routing` 4).
> - ✅ **1b-audit corrections** (delegated adversarial audit, 2026-06-16) — **H3** active-idempotency re-keyed off the `status` mirror (`'done'/'failed'`) not lifecycle_state (consumers advance status today; key releases correctly now, not just via the 5s bucket); **L2** dedupe `except` narrowed to unique-violation only (schema/other errors now surface loudly, incl. C1); **L1** dead `_runtime_command_from_action`/`_mirror_command_to_sqlite` deleted; **M3** `kill_switch` added to `CANONICAL_COMMANDS`; **H1** behavioral PG gate added (`tests/test_enqueue_command_behavioral.py`, 3 tests, real throwaway-PG from init/, proves insert shape + normalization + dedupe + key-release). **58 gates green.**
> - ⚠ **C1 DEPLOY PREREQ (audit, must honor):** init 48 columns reach a DB only on fresh `initdb` (Re-Arm) or idempotent manual apply (`psql -f postgres/init/48_nui_commands_lifecycle.sql`). The live DB (rebuilt 2026-06-12) also lacks 45/47/48 — all are apply-gated to the next Re-Arm. **Do NOT deploy the new manager image (this commands.py) to live until 48 is applied**, else every command 500s on the missing column. Big-bang plan Re-Arms, which applies it. (No alembic migration added — consistent with 45/46/47's apply-gated pattern.)
> - ✅ **1c producer bypasses (M1/M2)** — R8 `kill_switch_atomic` (`strategies_2.py`) now loops `enqueue_command` (per-strategy normalize + idempotency + correlation + lifecycle + audit; graceful-partial halt w/ failed-list instead of all-or-nothing). Telegram `commands_writer.write_command` now normalizes the verb + stamps `lifecycle_state`/`correlation_id`/`idempotency_key` via a **vendored** `ops/telegram-relay/command_norm.py` (relay has its own build context, no nui/ mount); drift-gated by `tests/test_command_norm_vendor_sync.py` (3 green). Telegram uppercase `FORCE_EXIT` now matches consumers. **M-CL1 COMPLETE — 62 gates green** (3 unrelated pre-existing `manager.resubmit_order` module-attr failures remain, manager→routers refactor, not this work).
>
> **M-CL2 status (2026-06-17) — ✅ COMPLETE (2×2 clean, 64 gates green: 50 NS + 14 NT-V3):**
> - **2×2 audit trail:** R1 (2 delegated agents — runtime/concurrency + design/cross-repo): 2 CRITICAL + 5 HIGH + meds → all fixed. R2 (fix-regression pass): 0 CRITICAL, 1 HIGH (F2 supersede e2e-reachability/test-masking) + 3 MED + 2 LOW → fixed; cleared F8/evidence-refactor/audit-arity/vocab-gate as sound. R3 (R2-delta pass): 0 CRITICAL, 1 HIGH (a self-inflicted `_parse_error_code` sign regression from F-R2-5 — real Binance reasons are raw JSON `{"code":-4164}`) → fixed root-cause (JSON-aware tier-1) + tests. Final confirmation pass on the regex delta: CLEAN. **Zero open CRITICAL/HIGH.** §1 three-cycle checkpoint surfaced to operator; operator chose final-confirm-then-close.
> - **F-R2-1 disposition:** F2 (full-fill supersedes soft terminal) logic is correct and NT's FSM sets `is_closed`/`leaves=0` on the trailing fill of a CANCELED→FILLED race; the bridge's completion derivation is now the pure unit-tested `leaves_from_order_state()`; **full live CANCELED→FILLED e2e proof is an explicit M-CL3 DoD** (sandbox position).
> - ✅ **Projection built as a bridge-embedded helper, NOT a standalone Actor.** `strategies/shared/command_projection.py` (NS) — `CommandProjection` class, zero `nautilus_trader` import (takes plain values + a lazy `conn_getter`), called from the bridge's existing on-loop `_on_order_event` after `_insert_order_event`. **This is a deliberate deviation from §5's "CommandProjectionActor"**: the bridge already runs on the NT loop and already consumes `events.order.*` — a second Actor double-subscribing would double-process. §3/§5 below updated to match.
> - ✅ **Order events only for M-CL2.** Correlates via the order's `cmd:<command_id>` tag (`extract_command_id`), maps each NT event → `lifecycle_state` (`lifecycle_for_order_event`), drives the row + the `status` mirror + failure evidence + per-transition `nui_audit_log` row. **`events.position.*` projection (position-flat `PositionClosed` confirmation) is DEFERRED to M-CL3** where force_exit's true success = the position reaching flat. Tolerates NULL-correlation (un-tagged autonomous/external orders) → no-op.
> - ✅ **No false success, proven:** `completed` only on a full fill (`leaves_qty<=0` / `order.is_closed`); partial → `partially_filled`; `OrderRejected`/`OrderDenied` → `exchange_rejected`/`nt_denied` with venue reason. Never downgrades; terminals sticky.
> - ✅ **2×2 done — 2 delegated adversarial audits** (runtime/concurrency + design/cross-repo), ~17 findings; operator per-item checkpoint. CRITICAL/HIGH fixes applied: **F1** no-resurrection guard (`_current` reads `status`; status-terminal ⇒ no advance, so a late event can't revive a legacy-completed/reaper-failed command); **F2** a proven full fill supersedes a prior `cancelled`/`timed_out` (IOC cancel-of-remainder race) — reconciled with F1 (soft-terminal exception); **F6** `order.is_closed` authority for completion; **F7** audit `result` = success/failure/**partial** (partial≠success); **F8** no `client_order_ids` append on a terminal command (recon-reemit growth); **F3** vocabulary drift gate (`tests/test_command_projection_vocab_sync.py` — projection states ⊆ init-48 CHECK ⊇ manager terminal set); **F5** idempotency-key-release-after-projection-terminal PG test.
> - **Gates green:** NS `tests/test_command_projection.py` (45 pure-logic + control-flow), NT-V3 `tests/test_command_projection_pg.py` (10 real-PG behavioral on the init-48 schema) + `tests/test_command_projection_vocab_sync.py` (4 drift). MEDIUM/LOW bundle + final 2×2 re-audit round still pending before M-CL2 ✅.
> - 🔒 **M-CL3 PRECEDENCE RULE (locked here, audit C1/H4):** once M-CL3 tags force_exit orders with `cmd:<id>`, the projection becomes the **SOLE completer** for tagged commands — the legacy `mark_command_done` (bridge) and the manager command reaper must NOT write a terminal `status` for a `cmd:`-tagged command (they defer to the projection). Until then the F1 guard prevents divergence (projection won't touch a status-terminal row).
> **Origin:** operator directive 2026-06-16 (expanded from the force_exit silent-no-op fix,
> forensics `docs/sys_docs/_forensics/2026-06-16/FINDING_force_exit_bridge_silent_noop_drift.md`).
> **Discipline:** CLAUDE.md §1 (2×2) + §5 (anti-drift; DoD = runtime evidence; delete-in-same-PR;
> phased milestones, each gated WITH artifacts). Single SoT = this file + tracker memory.

## 0. Goal

Every operator/system command — force_exit, close_position, cancel_order, reduce, pause/resume,
emergency stop, manual order, config update, future actions — flows through **one universal,
auditable lifecycle**, routed through NT/Nautilus core machinery wherever applicable. Each
command is a structured object, persisted immediately, assigned `command_id` + `correlation_id`
+ `idempotency_key`, logged with full state transitions, shown in the UI with real execution
status, and reported via Telegram at critical stages. **No command may bypass the lifecycle; no
false success may ever be reported.** force_exit is the reference implementation, but the
subscriber/executor/projection/reaper contract is **fleet-wide**: every current runnable strategy
and every future strategy must be lifecycle-capable before it can be armed.

## 1. Audit synthesis (4 read-only audits, 2026-06-16 — full reports in session log)

**P1 Producers.** Two independent writer engines with no shared contract: manager
`nui/manager/commands.py` (`enqueue_durable_command` PG-durable; `_queue_command` SQLite
non-durable) and telegram `ops/telegram-relay/commands_writer.py` (`write_command`, direct PG).
Findings: (a) **case chaos** — `force_exit`/`FORCE_EXIT`/`CLOSE_ALL`, `pause`/`PAUSE_ENTRIES`,
`resume`/`RESUME_ENTRIES`, `stop` (×2); the durable bus stores UPPERCASE in PG but lowercase in
its SQLite mirror — the SAME command appears under two strings in two tables. (b) **no
idempotency key anywhere** — only serial `id`. (c) **NOTIFY asymmetry** — P1/telegram/reaper
fire `nui_cmd_pending`; the durable P2/P3 path fires NONE (durable = slower than non-durable).
(d) **R8 `strategies_2.py:204` kill-switch** = a direct inline `executemany` INSERT that
bypasses even `_queue_command` (no per-row NOTIFY/audit) — the *least* durable path for the most
dangerous action. (e) auth fails **open** if the Redis revocation check is down.

**P2 Consumers + bypasses.** SDK (`nui/sdk/client.py`) runs on a **daemon thread** and submits
orders **off the NT event loop** for `reduce_position`/`resubmit_order` (+ any custom callback) —
the same thread hazard that drove force_exit to bridge-exclusive. Bridge
(`strategies/shared/nui_bridge_actor.py`) runs on the **NT loop** (order-safe) and is now the
force_exit/kill_switch/recon_adopt owner. **Bypass inventory:** every strategy submits entries
and strategy-managed exits directly on the loop (Class B — autonomous, must stay, but needs
lifecycle logging); the one shared autonomous order submitter is `strategies/shared/
hard_floor_stop.py`; `kill_switch` in the bridge **cancels orders but never closes positions**.
**CONFIRMED BUG carried in:** the current force_exit fix uses `self.cache.strategy(id)` which
**does not exist** on NT `Cache` (`hasattr==False`) — the bridge cannot resolve the Strategy
object this way (it has no `trader` ref either). Resolution mechanism must change.

**P3 State + observability.** `nui_commands` has **4 states** (pending/processing/done/failed),
**no correlation/idempotency column**. **`done` means "order submitted", NOT "filled"** →
false-success is structural (an async venue reject after `done` is invisible). The **bridge
writes NO audit rows** (observability-dark). The frontend is **fire-and-forget** — it discards
the `{command_id,state}` response and always toasts "queued"; force-exit/pause/close show nothing
after. The status endpoint `GET /strategies/{sid}/commands` reads the **dead legacy `commands`
table**. Telegram fires **terminal-only** (one `OPERATOR_COMMAND` off the SDK `cmd_executed:`
audit row) and **nothing for bridge-executed commands**. **11 of 14 target states have no
representation.**

**P4 NT-core machinery (the key enabler).** NT already provides: `OrderStatus` (14 states) with
an **FSM-enforced transition table** (`model/orders/base.pyx:95-158`) that even models
`(CANCELED, FILLED)` venue races; the full **order-event hierarchy** (`OrderInitialized`,
`OrderDenied`=risk-reject, `OrderSubmitted`, `OrderAccepted`, `OrderRejected` w/ venue `reason`,
`OrderFilled` partial/full, `OrderCanceled`, `OrderExpired`, `OrderModify/CancelRejected`),
published to `events.order.{strategy_id}`; a **single-loop** Risk→Exec→Client pipeline that
distinguishes NT-deny vs venue-reject vs venue-accept; **built-in startup + continuous
reconciliation** vs the venue; and **correlation IDs** — `ClientOrderId` (on every event, FSM
validates it) and free-text **`tags`** on `OrderInitialized` (ideal `command_id` carrier).

## 2. Design principles

1. **NT-core owns the order FSM. We do NOT reinvent it.** The command layer is (a) a thin
   pre-NT front-end (`requested → validated → queued`) and (b) an **event-sourced projection**
   that consumes `events.order.*`/`events.position.*` and projects real state to DB/UI/Telegram.
2. **Completion is gated on real NT events, never on submit-return.** `done/filled` is written
   only on `OrderFilled` (leaves_qty==0); `partially_filled` on partial fills; `rejected/failed`
   on `OrderDenied`/`OrderRejected` (with venue reason). This makes false-success impossible.
3. **Correlate command → order(s) → fills via `tags=[f"cmd:{command_id}"]`** + a deterministic
   `ClientOrderId`. Every downstream event carries the `client_order_id`; the projection joins
   back to `command_id`.
4. **One canonical vocabulary, one durable ingress.** Normalize to a single lowercase verb set;
   both manager + telegram producers funnel through ONE `enqueue_command()` that persists
   durably (PG), assigns `command_id`/`correlation_id`/`idempotency_key`, validates against an
   allow-list, writes the initial audit row, and NOTIFYs. Kill the R8 inline bypass, the
   non-durable `_queue_command` split, and the dead legacy `commands` table.
5. **Order-submitting execution runs on the NT loop.** Never the SDK daemon thread. Because the
   projection tracks the real outcome via events, execution can be **fire-and-forget submit** —
   the executor just submits with the cmd tag; the projection owns all state transitions. This
   dissolves the "msgbus is fire-and-forget" objection: we WANT event-sourced completion.
6. **Strategy resolution is explicit, not `cache.strategy()`.** The executor reaches the
   Strategy via msgbus (bridge publishes `commands.exec.{sid}`; strategy subscribes in
   `on_start`) — no Cache getter, no registry hack, no `trader` ref.
7. **Idempotency + per-position guard.** `idempotency_key` UNIQUE partial index (pending/
   processing) dedupes retries/double-clicks; a force_exit/close whose target already has an
   in-flight order tagged for a live command is a no-op.
8. **Every transition is audited; every critical stage is observable** (SSE `command_status` +
   Telegram at rejected/failed/filled/manual-action). Bridge + projection write audit rows at
   parity with the SDK path.
9. **Lifecycle capability is a strategy admission requirement.** A runnable strategy is not
   deployable unless it installs the shared command subscriber, exposes a supported command
   handler set, can tag all operator-triggered orders with `cmd:<command_id>`, and passes the
   fleet compliance gate. Future templates must include this wiring by default.

## 3. Canonical command lifecycle (state machine)

Command-layer states (pre-NT) + NT-driven states (projected from events):

```
requested ─▶ validated ─▶ queued ─▶ claimed ─▶ submitted_to_nt
   │             │           │          │             │
   └─rejected────┴─rejected──┘          │       OrderInitialized
   (validation/auth)                    │             ▼
                                        │        nt_denied  ◀── OrderDenied (risk)   ─▶ FAILED(stage=nt_risk)
                                        │             │
                                        │        submitted_to_exchange ◀── OrderSubmitted
                                        │             ├── exchange_rejected ◀── OrderRejected(reason) ─▶ FAILED(stage=venue)
                                        │             ├── exchange_accepted ◀── OrderAccepted
                                        │             ├── partially_filled ◀── OrderFilled(leaves>0)
                                        │             ├── filled/COMPLETED  ◀── OrderFilled(leaves==0)
                                        │             ├── cancelled ◀── OrderCanceled
                                        │             └── timed_out ◀── OrderExpired / inflight-timeout
                                        └── (no consumer 180s) ─▶ FAILED or MANUAL_ACTION_REQUIRED(stage=no_consumer)
                                            [reaper backstop; exposure-changing commands require manual-action evidence]
manual_action_required ◀── reconciliation P0 (conflict/phantom) ; any non-terminal stuck vs venue truth
```

Non-order commands (pause/resume/stop/set_risk_state/reload_config/calibration/locks): `requested
→ validated → queued → claimed → applied(COMPLETED)` / `failed` — they complete on strategy ack
(no venue events).

Terminal states: `COMPLETED`, `FAILED` (always with `failure_stage` + `error_code`/`reason` +
`raw_response` where safe + affected strategy/symbol/order/position + recommended next action),
`CANCELLED`, `MANUAL_ACTION_REQUIRED`.

## 4. Schema (M-CL1 migration)

Extend `nui_commands` (additive; keep `status` as a coarse mirror for back-compat during
rollout, add `lifecycle_state` as the fine-grained truth):
`command_id` (= existing `id`), `correlation_id TEXT`, `idempotency_key TEXT`,
`lifecycle_state TEXT` (new CHECK = full set above), `failure_stage TEXT`, `error_code TEXT`,
`error_detail TEXT` (exists), `venue_raw JSONB` (sanitized), `target_symbol TEXT`,
`target_order_id TEXT`, `target_position_id TEXT`, `client_order_ids TEXT[]` (the orders this
command spawned), `next_action TEXT`. Indexes: UNIQUE partial on `idempotency_key WHERE
lifecycle_state NOT IN (terminal)`; `(lifecycle_state, issued_at)`. Audit-log: extend to carry
every transition (bridge + projection at SDK parity); reuse the hash-chain + `audit_amendment`
pattern already in `35_audit_log_immutability.sql`.

## 5. Architecture / data flow

```
Producer (manager router | telegram | CLI | kill-switch daemon)
   └─▶ enqueue_command()  [SINGLE ingress]
         • normalize verb (canonical lowercase)
         • validate (allow-list + auth, fail-CLOSED)
         • assign command_id, correlation_id, idempotency_key (dedupe)
         • INSERT nui_commands (lifecycle_state='queued') + audit('requested'→'queued')
         • pg_notify('nui_cmd_pending', sid)
   ▼
Claimer/Executor  [ON THE NT LOOP]
   • order commands: bridge Actor claims (atomic CAS) → publishes commands.exec.{sid} →
     Strategy handler submits via NT with tags=[f"cmd:{command_id}"] + deterministic ClientOrderId
   • non-order commands: SDK/strategy applies flag (pause/resume/etc.) → ack
   ▼
NT-core  (Risk → Exec → venue)  emits events.order.{sid}: Initialized/Denied/Submitted/
   Accepted/Rejected/Filled/Canceled/Expired  (each carries client_order_id + reason)
   ▼
CommandProjection  [ON THE NT LOOP — bridge-embedded helper, see M-CL2 status note;
   NOT a separate Actor: the bridge already consumes events.order.* on the loop]
   subscribes events.order.*  (events.position.* projection deferred to M-CL3)
   • join event.client_order_id's order → cmd:<id> tag → command_id
   • drive lifecycle_state from the real event (idempotent upsert keyed on client_order_id+event)
   • write audit row per transition; enqueue (off-loop) DB write + SSE + Telegram
   ▼
DB (nui_commands truth) → SSE 'command_status' → UI real status + evidence ; Telegram critical stages
   ▼
Reconciliation: NT built-in (startup+continuous) + a sweep that flips stuck non-terminal rows to
   FAILED/MANUAL_ACTION_REQUIRED vs NT/venue truth (reuse reconciliation_log severity matrix)
```

## 6. force_exit reference implementation (M-CL3)

1. Producer: web-UI `CLOSE_ALL`/`CLOSE_POSITION` + telegram `FORCE_EXIT` → normalized to
   `force_exit` via `enqueue_command` (one row, idempotency_key, correlation_id).
2. Bridge claims (on-loop) → publishes `commands.exec.{sid}` with command_id + payload.
3. Strategy `on_start` installs the shared command lifecycle subscriber for
   `commands.exec.{sid}`; handler calls `close_position(...)`/`close_all_positions(...)`
   building orders with `tags=[f"cmd:{command_id}"]` (+ pos_dir from PG live_trades,
   spot-correct). Fire-and-forget.
4. Bridge-embedded `CommandProjection` consumes `events.order.*`: `OrderSubmitted`→submitted_to_exchange,
   `OrderRejected`→FAILED(stage=venue, reason, raw), `OrderFilled`→partially_filled/COMPLETED.
   DB/UI/Telegram updated from REAL events. On failure: full evidence (stage, code, raw,
   strategy/symbol/order/position, next action).
5. Idempotency: a second force_exit for a position with a live in-flight `cmd:`-tagged close is a
   no-op. Reaper backstop: no consumer / not-flat timeout → `manual_action_required`
   with `stage=no_consumer` or `stage=not_flat_timeout` and still-open target evidence.
6. Behavioural end-to-end tests: row→submitted→fill→COMPLETED; row→OrderRejected→FAILED+evidence;
   double-click→one effective close; restart mid-flight→projection recovers from NT events.

### 6a. M-CL3 concrete design — LOCKED 2026-06-17 (operator decisions: position-flat completion + claim/publish/projection-completes)

**Pre-fix audit finding (blocker):** NT `Cache` exposes **no Strategy-object getter** (`cache.strategy()` does not exist; only `strategy_ids()`). The interim "bridge calls `strat._handle_force_exit_command()` via Cache" is structurally impossible → **the bridge MUST reach the strategy over the msgbus**, not Cache. Reusable + sound today: the atomic lease-claim (`_poll_pending_nui_commands`), `_mark_command_done`, and the `nui_cmd_pending` LISTEN fast-path. Broken + to REVERT: `_resolve_strategy_obj` + the `_handle_pg_command` force_exit branch (NS bridge). Already done elsewhere: SDK excludes force_exit from its claim; strategy has the null-client guard. Missing everywhere: `tags=[cmd:<id>]` on close orders.

**Design (restart-safe, DB-driven, projection-completed):**
1. **Schema (init 49):** `nui_commands.target_position_ids TEXT[]` — the position(s) a force_exit targets. EXPECTED_COUNT 45→46.
2. **Bridge — claim & publish (on the NT loop), no completion:** split force_exit out of the in-process execute path. On claiming a `force_exit` row: set `lifecycle_state='claimed'`, **publish `commands.exec.{sid}`** `{command_id, command:'force_exit', payload}`, and do **NOT** `_mark_command_done` (projection owns completion — the M-CL2 precedence rule). REVERT `_resolve_strategy_obj` + the broken force_exit branch. Case-safe claim (`lower(command)`; M-CL1 ingress already lowercases).
3. **Strategy — subscribe & execute via shared fleet helper:** each runnable strategy calls the shared command lifecycle installer from `on_start`; the installer subscribes `commands.exec.{self.id}` exactly once and dispatches by canonical command. For `force_exit`, it routes to `_handle_force_exit_command(payload, command_id)` (or the shared default if the strategy has no custom handler). The handler (a) resolves target positions (one tradeid, or all open), (b) writes `target_position_ids` to the command row, (c) submits closes via the SDK with `command_id` so each order carries `tags=[f"cmd:{command_id}"]`. Fire-and-forget; keeps the null-client fail-loud guard. Per-strategy ad hoc subscriptions are forbidden except as thin wrappers around the shared helper.
4. **SDK — tag threading:** `close_position`/`close_all_positions`/`_submit_close_via_pg` take `command_id` → set `tags=[f"cmd:{command_id}"]` on built orders.
5. **Projection — completion (M-CL2 + new position path):** ORDER events drive intermediate states + FAILURE (a tagged close `OrderRejected`/`OrderDenied` → `failed`/evidence, next_action "position still open"). POSITION events (`events.position.*` `PositionClosed`) are the **completion authority**: on a target position closing, the projection checks `live_trades` for any still-open target of that command → when none remain, `completed`. Restart-safe (state is in `nui_commands`/`live_trades`, not memory).
6. **Idempotency:** M-CL1 idempotency_key dedupes double-clicks; additionally a force_exit whose target already has a live in-flight `cmd:`-tagged close is a no-op.
7. **Reaper backstop:** a force_exit `claimed` but not all-flat within N s (no consumer / strategy down / fills never arrive) → `manual_action_required` naming the still-open positions (extends M-CL1's stale-pending sweep).
8. **Tests (behavioural):** single close_position → fill → PositionClosed → completed; close_all (N positions) → completed only when all flat; tagged-order OrderRejected → failed + evidence + "position still open"; double-click → one effective close; reaper backstop → manual_action_required.
9. **Fleet gate:** every runnable strategy module selected by `strategies/run.py`, active strategy config, or live compose/service definition must install the shared command lifecycle helper. Archived/frozen copies are excluded only if a test records the exclusion reason and proves they are not loadable as live services. The strategy template must include the helper so future strategies inherit the contract.

**Implementation sub-steps:** 3a init 49 schema · 3b SDK tag threading · 3c bridge claim/publish split + revert broken code · 3d shared strategy subscribe+execute+target_position_ids · 3e projection position path + completion · 3f reaper backstop · 3g behavioural tests · 3h 2×2 · 3i fleet-wide current/future strategy compliance gate.

### 6a-disc. M-CL3 3d/3i discovery (2026-06-18) — authoritative runnable set + topic-id finding

**Runnable strategy set (authoritative — from `strategies/run.py` one-config-per-process + the `strategies.d/*.yml` glob in `scripts/fleet-restart.sh:205`, NOT filename grep):** **7** — S6 `AdaptiveTrendV11_NTStrategy`, S11 `Newstrategy4dcaCTL_NTStrategy`, S2 `ZvwapStrategy_NT`, S3 `MacheteV8b_NT`, S4 `RalliV1_NTStrategy`, S5 `ElliotV5HO_30m_NTStrategy`, S8 `ElliotV5HO_NT`. **Excluded (evidence = suffix off the glob):** S1 `s1-vd.yml.disabled`, S1V12 `s1-vd-v12-bidir.yml.shelved`, S7 `s7-visiondonchand.yml.shelved` (VisionDonchian family, operator-shelved), `_TEMPLATE_DO_NOT_RUN.yml.example`, and the `strategy_league/*` duplicates (run.py's per-dir `sys.path` insert makes the co-located copy win).

**🔑 CRITICAL TOPIC-ID FINDING:** the bridge publishes `commands.exec.{self._strategy_id}` where `self._strategy_id = config.strategy_id = cfg["nui"]["strategy_id"]` (run.py:1787) — the **NUI strategy id**, NOT the NT `StrategyId`. So the installer MUST subscribe to `commands.exec.{nui_client.strategy_id}` (the SDK client carries the same NUI id). Subscribing with NT `self.id` would silently drop every command. (This is the "strategy id mismatch" the §6b validation must guard.)

**Two wiring patterns to unify (single seam = the installer):** shared-helper group **S2/S3/S4/S5/S8** route force_exit via `nui_pg_wiring._build_force_exit_callback` (no custom handler) — natural install point inside `init_nui_and_pg`/`register_force_exit_callback`; inline group **S6/S11** own `_init_nui()` + a custom `_handle_force_exit_command` (S11 has the null-client raise guard, **S6 does NOT**) — install point inside their `_init_nui()`. In all 7, `self.id` + `self._nui_client` are ready within `on_start`.

**Stale tests to rewrite (3g):** `strategies/shared/tests/test_force_exit_bridge_execution.py` (asserts the reverted bridge-EXECUTES design — now FAILING), `tests/test_s11_force_exit_null_client_guard.py` (stale docstring premise; assertions still pass), orphan `.pyc` `test_force_exit_bridge_refusal` (delete). Keep `tests/test_force_exit_callback_guard.py`.

### 6b. Systemwide strategy lifecycle contract — REQUIRED before M-CL3 deploy

This is the canonical contract for **all current and future runnable strategies**, not only
S11/ns4dca. Implement it once in shared code, then wire strategies into it. Do not copy/paste
per-strategy command buses.

**Files the implementation agent must plan to touch:**
- Create or extend: `Nautilus_Strategies/strategies/shared/command_lifecycle.py` — shared
  installer/dispatcher for `commands.exec.{sid}`; idempotent subscription; payload validation;
  command_id extraction; fail-loud audit on malformed command messages.
- Modify: `Nautilus_Strategies/strategies/shared/nui_pg_wiring.py` — if reused for default
  force_exit execution, add `command_id` threading and `target_position_ids` persistence; remove
  any old direct-SDK polling assumptions for force_exit.
- Modify: active strategy files under `Nautilus_Strategies/strategies/S*/**/*_NT.py`,
  `Nautilus_Strategies/strategies/demo_strategy/*_NT.py`, and any strategy loaded by
  `strategies/run.py` or live compose/service config — call the shared installer in `on_start`
  after the strategy id and `_nui_client` are initialized.
- Modify: `Nautilus_Strategies/strategies/_template/MyStrategy_NT.py` — include the shared
  installer so future strategies cannot start without lifecycle wiring.
- Create/modify tests: `Nautilus_Strategies/tests/test_command_lifecycle_fleet_gate.py` and
  shared tests under `Nautilus_Strategies/strategies/shared/tests/` — prove every runnable
  strategy has lifecycle wiring and that archived/frozen exclusions are explicit.

**Shared helper requirements:**
- [ ] Subscribe exactly once per strategy instance to `commands.exec.{strategy_id}`; repeated
      `on_start`/restart must not double-register callbacks or double-submit closes.
- [ ] Reject malformed messages without order submission: missing `command_id`, non-integer
      `command_id`, command string not canonical lowercase, invalid JSON payload, or strategy id
      mismatch. Persist failure evidence; do not silently return.
- [ ] Dispatch only canonical commands. Unknown commands become `failed(stage=unsupported_command)`
      or `manual_action_required` with evidence; they must not be ignored.
- [ ] For `force_exit`, compute the target position set before submit. If already flat, complete
      as `completed` with evidence `already_flat=true` and no order submission.
- [ ] Persist `target_position_ids` before submitting any close order. If the DB write fails,
      fail the command and do not submit an untrackable close.
- [ ] Submit every operator-triggered close with `command_id`; verify the SDK/order builder emits
      `tags=[f"cmd:{command_id}"]`. No tagged command may be completed by submit-return.
- [ ] Preserve strategy-specific close mechanics only behind a shared interface. A custom strategy
      handler may choose quantities/symbol mapping, but it must return the same evidence shape and
      must pass `command_id` into all order submissions.
- [ ] Emit lifecycle/audit evidence for handler exceptions, null `_nui_client`, no open position,
      partial target resolution, and unsupported instrument/account mode.

**Fleet admission gate:**
- [ ] Enumerate runnable strategies from live service definitions and `strategies/run.py`; do not
      rely on filename grep alone.
- [ ] For each runnable strategy, assert either:
      `install_command_lifecycle(self, ...)` is called from `on_start`, or the strategy subclasses
      a shared base/mixin that installs it.
- [ ] Fail CI if a new runnable strategy lacks the installer or if the template omits it.
- [ ] Fail CI if any current strategy still registers `force_exit` through the SDK daemon command
      callback path as the primary execution path.
- [ ] Fail CI if any operator-triggered close path can call `close_position`/`close_all_positions`
      without accepting and forwarding `command_id`.

### 6c. Edge-case matrix — MUST be tested before 3h

| Edge case | Required outcome | Why |
|---|---|---|
| No strategy subscriber / strategy down | Reaper moves `processing` + `lease_expires_ts IS NULL` to `manual_action_required` with `stage=no_consumer` | Prevents permanent processing rows after bridge claim |
| Subscriber receives malformed payload | No order submission; command failed/manual-action with evidence | Prevents uncorrelated closes |
| Strategy restarts after claim before submit | Either one execution after resubscribe or reaper manual-action; never double-submit | Covers NT/container restart windows |
| Strategy restarts after submit before fills | Projection recovers from DB + NT events; no legacy done write | Completion must be event-sourced |
| DB schema 48/49 missing | **Procedural Re-Arm/`psql -f` deploy gate** (init 48/49 are apply-gated, not a hard code preflight) + **graceful runtime degradation**: the projection logs `SCHEMA FAULT` loudly, the 3f reaper runs in its own txn and tolerates the missing column (F5 metric `no_consumer_sweep_failed`), `enqueue_command` 500s on the missing column. No crash, no silent partial-success. (Audit 3h F4: the prior "startup blocks deploy" wording overstated — there is no hard code preflight.) | Avoids partial live mixed-runtime failures |
| Already-flat target | Complete with evidence, no order submission | Makes idempotent retries safe |
| Partial close target / specific trade id missing | Failed/manual-action naming missing target; no broad all-position close unless explicitly requested | Avoids over-flattening |
| Multiple open positions | `completed` only after every `target_position_id` is flat | Prevents false success on first close |
| One of N close orders rejected | Command failed/manual-action with still-open target list | Operator sees residual exposure |
| Partial fill then cancel/expire | Non-terminal or manual-action unless position is flat; a later full fill may supersede soft terminal per M-CL2 rule | Handles IOC/venue races |
| Duplicate force_exit/double-click | Active idempotency returns existing command or no-ops per target with in-flight tagged close | Prevents duplicate closes |
| Mixed uppercase/legacy command text | Normalized at ingress; consumers accept only canonical lowercase after M-CL1 | Ends case chaos |
| Reduce/close command issued off SDK daemon | Must be migrated to on-loop shared path in M-CL4 before claimed universal support | Avoids thread-unsafe order submission |
| Kill switch cancels orders but positions remain | Not considered force_exit success; M-CL5 must define cancel-only vs flatten semantics | Avoids confusing cancel with flatten |
| Archived/frozen strategy discovered | Exclude only with explicit non-runnable proof, otherwise wire it | Prevents hidden live bypasses |
| New future strategy added | Template + fleet gate fails until lifecycle installer present | Keeps solution permanent |

### 6d. Implementation guardrails for Claude Code

- Do not reintroduce `cache.strategy()`, `_resolve_strategy_obj`, or bridge-direct calls into
  strategy private methods.
- Do not mark `force_exit` done from bridge claim, strategy handler return, SDK submit return, or
  manager reaper when orders are tagged with `cmd:<id>`.
- Do not solve S11 only. M-CL3 is blocked until the shared helper and fleet gate cover every
  runnable strategy and the strategy template.
- Do not add a second independent command bus. The only execution topic is
  `commands.exec.{strategy_id}` and the only completion authority for tagged order commands is
  projection/reconciliation.
- Do not leave stale tests asserting the superseded bridge-direct-sync design. Rewrite them to
  assert claim/publish, strategy subscription, tagged submit, position-flat completion, and reaper
  backstop.
- Stop and report if live service discovery cannot prove the full runnable strategy set. Guessing
  from filenames is not an acceptable fleet gate.

## 7. Phased plan (each phase: 8-step loop + §1 2×2 + human checkpoint; DoD = runtime artifact)

| Phase | Scope | DoD artifact |
|---|---|---|
| **M-CL0** | This audit + design + plan + operator checkpoint | this doc signed off |
| **M-CL1** | Schema migration + canonical vocabulary + single `enqueue_command` ingress; funnel manager+telegram through it; kill R8 inline / non-durable split / dead `commands` table | migration applied on throwaway initdb; producer dedupe + normalization tests green; one-writer gate |
| **M-CL2** | Bridge-embedded `CommandProjection` for order events (correlate by tag, drive lifecycle from real events) + audit-per-transition | synthetic-event tests: every NT order event → correct state; false-success test (submit→reject ⇒ FAILED not COMPLETED) |
| **M-CL3** | **force_exit systemwide reference + fleet contract** (bridge→msgbus→shared strategy subscriber→tagged submit; projection-tracked; idempotency; reaper backstop; all current/future runnable strategies gated). Remove `cache.strategy` + the broken resolver | behavioural e2e on a live/sandbox position: row→fill→COMPLETED; reject→FAILED+evidence; fleet gate proves every runnable strategy installs lifecycle wiring |
| **M-CL4** | Refactor remaining ORDER commands (reduce_position, resubmit_order, cancel_order, modify_stop) onto the same on-loop path; move off SDK daemon thread | per-command e2e tests; off-loop submit eliminated |
| **M-CL5** | Non-order commands (pause/resume/stop/set_risk_state/reload_config/calibration/locks) unified vocabulary + lifecycle | ack-based completion tests |
| **M-CL6** | UI: repoint status endpoint to `nui_commands`; frontend shows real lifecycle + failure evidence | UI shows queued→…→completed/failed with evidence (Playwright capture) |
| **M-CL7** | Telegram lifecycle feedback at critical stages (rejected/failed/completed/manual-action) for ALL paths incl. bridge | telegram fires correct stage messages in soak |
| **M-CL8** | Bypass logging (hard_floor_stop + autonomous exits emit lifecycle/audit) + reconciliation sweep (stuck/mismatch → FAILED/MANUAL_ACTION_REQUIRED) | no order mutation without an audit trail; recon test |
| **M-CL9** | Adversarial + final audit: prove no command bypasses the lifecycle, no false success; tests for success/rejection/timeout/duplicates/restart recovery | delegated 2×2 clean; coverage matrix |

## 8. Open decisions for the operator (checkpoint)

1. **Order-command execution trigger** (M-CL3): **bridge-claims → msgbus → strategy-submits**
   (recommended — on-loop, no `cache.strategy`, projection decouples completion) vs strategy
   self-poll vs SDK-marshal-to-loop.
2. **Telegram verbosity**: fire at rejected / failed / completed / manual-action only
   (recommended) — not every transition (avoid spam).
3. **Sequencing**: land schema+projection+force_exit (M-CL1–3) as the proven reference FIRST,
   then fan out M-CL4–9 (recommended incremental) — vs one big bang.
4. **Roadmap placement / freeze**: this touches the schema + every command path → likely a
   dedicated milestone, Re-Arm-coupled for the live-soak DoDs. Confirm it supersedes the
   narrow force_exit fix (the narrow fix's bridge-executes code is reverted/folded into M-CL3).
5. **Back-compat window**: keep `status` (4-state) mirror alongside `lifecycle_state` during
   rollout, or migrate consumers in lockstep?

## 9. M-CL3 3d-wiring — completion record (2026-06-18)

**Done (NS branch `phase-15-command-lifecycle`):**
- **(a) shared seam** — `strategies/shared/nui_pg_wiring.py`: new `_build_force_exit_handler(strategy, *, on_cancel_floor, on_pre_close) -> Callable[[dict,int],int]` (cancel hard-floor for symbol → optional pre-close hook → `nui_client.submit_force_exit(payload, command_id)` returning the order count, tagged `cmd:<id>`). `register_force_exit_callback` now calls `install_command_lifecycle(strategy, nui_client=..., force_exit_handler=...)` instead of `set_command_callback("force_exit", …)`; `init_nui_and_pg` no longer registers any daemon force_exit callback. Deleted the obsolete `_build_force_exit_callback`. One edit wires **S2/S3/S4/S5/S8** (all call `register_force_exit_callback` from `on_start`).
- **(b) inline group** — **S6** (`AdaptiveTrendV11_NT.py`) + **S11** (`Newstrategy4dcaCTL_NT.py`): `_handle_force_exit_command` adapted to `(payload, command_id=None) -> int` threading `command_id` into `close_*`; `_init_nui` installs the lifecycle (LAST in the try — audit H2) instead of `set_command_callback`. Added the null-client guard to **S6** (S11 already had it).
- **(c) template** — `strategies/_template/MyStrategy_NT.py` `on_start` registers + `install_command_lifecycle` (default handler) so future strategies inherit the contract; decision-rule comment points hard-floor strategies at `register_force_exit_callback`.
- **(d) stale tests** — rewrote `test_nui_pg_wiring.py` (daemon-callback tests → install + handler-delegation tests) and `test_force_exit_callback_guard.py` (targets `_build_force_exit_handler`); replaced `test_force_exit_bridge_execution.py` (reverted-design) with `test_force_exit_bridge_claim_publish.py`; updated `test_s11_force_exit_null_client_guard.py`; deleted orphan `test_force_exit_bridge_refusal*.pyc`.
- **cross-repo (NT-V3 SDK, audit H3)** — removed the dead `force_exit` entry from `set_actor_ref`'s daemon defaults and deleted the now-orphaned `_default_force_exit` + `_resolve_open_positions` (the daemon excludes force_exit at its claim query, so they were unreachable and would submit UNTAGGED closes the projection can't complete). `cap_force_exit_all` metadata kept.

**Gates:** 85 NS lifecycle/force_exit/wiring tests green; 36 targeted NT-V3 SDK/command tests green; no new regressions (NS broad suite strictly improved vs baseline; remaining NT-V3 failures are pre-existing no-docker-PG / cross-repo-path collection errors, confirmed identical without the change).

**Adversarial 2×2 (round 1, two independent lenses — runtime/concurrency + design/cross-repo):** topic-correlation + completion-ownership proven sound for all 7. Applied fixes: **C1** (CRIT — S6/S11 over-flatten: handler defaulted `tradeid→"all"` while the projection resolved a single `trade_row_id` target → now uses the same `payload.get("tradeid", payload.get("trade_row_id", "all"))` fallback), **H2** (install moved to end of the `_init_nui` try so a metadata-seed failure can't leave a live subscription bound to a nulled client), **M2** (guard test now spies `cancel_hard_floor_stop` ≠ called on malformed payload — the 2026-06-03 S4 invariant), **M4** (S5 `_run_pg6_bootstrap` docstring de-staled), **H3** (above). The full formal §1 2×2 over all of M-CL3 is **step 3h**.

**M-CL3 3e — position-flat completion (2026-06-18):** added `CommandProjection.project_position_event(nt_position_id, event_type, ts)` (NS `command_projection.py`) wired into the bridge `_on_position_event` `PositionClosed` branch. A force_exit completes only when every one of its `target_position_ids` is flat; the just-closed pid is flat by virtue of the event (avoids the position-event-vs-live_trades-writer ordering race), and the OTHER targets must be **PROVEN flat** — a live_trades row with `status IN ('closed','reconciled_closed')`. Adversarial audit (1 lens) found **F1 CRIT + F2 HIGH**: the initial `status='open'`-only check had the wrong polarity — a `closed_orphan` target (NT lost track, venue may still be live) or a missing live_trades row was silently treated as flat → false completion with residual exposure. Fixed to proof-of-flat polarity (`_all_other_targets_proven_flat`); a not-proven-flat target defers to the 3f reaper (→ manual_action_required). Reuses the M-CL2 no-resurrection guard + `should_advance` (soft-terminal supersede). Gates: 62 NS pure-logic + 17 NT-V3 real-PG (incl. closed_orphan/missing-row/reconciled_closed cases). F5 (UPDATE+AUDIT not in one txn) is pre-existing in the order path too → see §10 DF-4.

**M-CL3 3f — no-consumer reaper backstop (2026-06-18):** extended the manager command reaper (`nui/manager/commands.py`) with `_sweep_no_consumer(db, now)`. force_exit is claimed LEASE-FREE by the bridge (`lease_expires_ts IS NULL`), so the existing lease-based sweeps (`lease_expires_ts < now`) never touch it — without this a force_exit the projection never completes (no subscriber / strategy down / fills never arrived) rots `processing` forever. The sweep moves lease-free `processing` rows aged past `PROCESSING_NO_CONSUMER_SECS=300` to `manual_action_required` (status mirror `failed`) with `failure_stage='no_consumer'` + still-open target evidence (same PROVEN-flat polarity as the projection — a `closed_orphan`/missing-row target is reported still-open, never hidden). Safety details: runs in its **own transaction** (a DB without init 49 raises here and is logged, but does NOT abort the lease/stale sweeps — a failed statement poisons the whole PG tx); the UPDATE is guarded `WHERE status='processing' AND lease_expires_ts IS NULL` so a row the projection just completed between SELECT and UPDATE is never clobbered; new `manual_action_total` reaper metric. Extracted to a module function so it is behaviorally testable. Gates: 4 real-PG behavioral (`test_command_projection_pg::test_3f_*` — stuck→manual, recent-not-swept, leased-not-swept, evidence-polarity) + 2 structural (`test_force_exit_command_routing`). **This closes the deploy-gate dependency the 3e audit elevated** (F1/F2 fix raises the stuck-rate; 3f is the backstop). Remaining before deploy: 3g (e2e proof) + 3h (full 2×2) + 3i (fleet gate).

## 10. Deferred follow-ups (tracked — surfaced by the 3d-wiring + 3e + 3h audits)

> **3h update (2026-06-18) — the close-all safety cluster is now FIXED, not deferred.** The capstone
> 2×2 (3h) found the order-path-vs-position-path completion gap (A1 CRITICAL: close-all false-completes
> on the first fill) plus the cluster A2/A3/A5/A6. By operator decision (2026-06-18) **all were fixed**:
> **A1** order path no longer completes a multi-target force_exit (`command_projection._current` +
> demotion); **A3** in-flight idempotency guard (`client.has_earlier_inflight_force_exit` +
> lifecycle dedup); **A2** `reduce_only=True` on S6/S11 closes; **A5/DF-2** submit-then-cancel (floor
> survives a submit failure); **A6/DF-1** close-all cancels every tracked floor (wiring handler + S6/S11).
> **DF-3** (partial close-all submit) is covered by the 3f reaper → manual_action_required (a target
> never proven flat). Robustness fixes: **A4** finalize no-clobber guard; **F1** fleet gate AST-based;
> **F2** structural tag-emission gate; **F4** §6c reworded (above); **F5** reaper schema-fault metric.
> The items below are what REMAINS open after 3h:

- **A7 (LOW) — resolve/submit target-set skew (tolerated by design).** `resolve_force_exit_targets`
  enumerates open positions at T1 and persists `target_position_ids`; `submit_force_exit`→`close_all_positions`
  re-enumerates at T2. A position opened in (T1,T2) gets a tagged close but isn't a target (harmless);
  one closed in (T1,T2) stays a target but isn't re-closed → the position path completes it (already flat)
  or the 3f reaper escalates. Benign + downstream-handled; a "resolve once, submit exactly that set"
  refactor is disproportionate risk for the benefit. Left as-is with this rationale.
- **A8 / DF-4 (LOW, pre-existing) — projection UPDATE+AUDIT not atomic.** Recommended to KEEP deferred
  despite "fix everything": the proper fix (a data-modifying CTE or autocommit-toggle wrapping the
  per-command UPDATE+AUDIT) is a refactor of the well-tested M-CL2 `_apply`/`_audit` shared by the
  order path; the risk of regressing the proven projection outweighs closing a LOW whose only impact is
  a missing audit *copy* (the row is still correctly terminal; the AUDIT-insert failure is logged) on a
  rare transient. Schedule as a dedicated, separately-audited change.
- **F3 (MED, CI infra not code) — proven-flat polarity proof is docker-gated.** The closed_orphan/
  missing-row negative cases run only in the real-PG suite (skips on a docker-less runner). Fix is a CI
  Postgres service-container (infra), not application code — track in the CI config, not here.

### 3h Round-2 residuals (re-audit of the fixes — all MEDIUM/LOW, all fail-SAFE, deferred)

The 2×2 Round-2 (two independent lenses) found **no new CRITICAL/HIGH** and verified every Round-1
fix correct; both cleared 3g live-readiness. The residuals below all degrade toward
`manual_action_required`/`failed` (never a false success or silent open exposure):

- **A3-resid (MED) — optimistic dedup-completes.** A deduplicated duplicate force_exit finalizes
  `completed`; if the EARLIER sibling later fails, the duplicate shows false-green. NOT fix-introduced —
  it mirrors the pre-existing enqueue 5s-idempotency semantics; the failing sibling shows RED and the
  stuck original → 3f reaper. Optional follow-up: link the dedup'd command to the sibling's outcome.
- **A1-resid (LOW, intended) — multi-target SPOT close-all.** If spot emits no `PositionClosed`, a
  multi-target spot close-all sticks at `partially_filled` → 3f reaper → `manual_action_required`
  (single-target keeps order-path completion for exactly this reason). Documented, money-safe.
- **O1 (LOW) — multi-target completion ordering.** The last `PositionClosed` reads earlier targets'
  `status='closed'` written by the PgTradeWriter on a different connection; NT's in-order synchronous
  delivery orders this correctly, but if it ever slips, the command → reaper `manual_action_required`
  instead of `completed` (safe false-negative).
- **O2 (LOW) — multi-target one-of-N reduce_only reject.** If one target flattens autonomously and its
  in-flight reduce_only close is venue-rejected, the FAILURE terminal fails the WHOLE command even
  though that position's intent succeeded (same disposition as §6c "one of N rejected").
- **A5-resid (LOW) — inline single-trade floor.** S6/S11 cancel floors on close-ALL but not on a
  single-trade close (the wiring group does both); safe because floors are reduce_only. Optional unify.
- **A4 (LOW) — finalize rowcount=0 unlogged.** A no-clobber skip is silent; optionally log for observability.

### Original 3d-wiring/3e deferral list (now mostly resolved above — kept for provenance)

These were **pre-existing** hard-floor close-path live-safety gaps (anti-drift §5.2 "log, don't patch"
out-of-scope items); **DF-1/DF-2 are now FIXED in 3h** (see the update box). Retained for history:

- **DF-1 (CRIT-rated) — orphan hard-floor stops on close.** For a close-ALL (`tradeid="all"`, no
  `symbol`) `_build_force_exit_handler` skips the per-symbol hard-floor cancel, and the **S6/S11**
  custom handlers never cancel hard-floor stops at all (even single-symbol) — they call `close_*`
  directly. After positions go flat the still-armed catastrophic hard-floor stop can fire a phantom
  order. Fix: iterate `strategy._hard_floor_stops` and cancel each on close-all; add hard-floor
  cancel to the S6/S11 handlers (or route them through the shared handler).
- **DF-2 (HIGH) — cancel-before-submit ordering.** The handler cancels the hard-floor stop BEFORE
  submitting the close. If the close submit fails (rejected / cache miss), the position is left with
  neither a close nor its protective floor. Fix: submit-then-cancel, or re-arm/verify the floor on
  submit failure; make `cancel_hard_floor_stop` atomic (don't pop tracking until the venue cancel is
  accepted).
- **DF-3 (MED) — partial-submit completion.** When a close-all submits k of N (`close_all_positions`
  swallows per-symbol errors), the handler returns k>0 → the projection waits for ALL
  `target_position_ids` to flatten and the un-submitted targets never do → row hangs `processing`
  (relies on the 3f reaper). Fix: in the lifecycle compare `submitted` vs `len(targets)` and finalize
  partial with evidence rather than handing a never-completable target set to the projection.
- **DF-4 (LOW, pre-existing) — projection UPDATE+AUDIT not atomic.** Both `project_order_event`
  and `project_position_event` write the `nui_commands` UPDATE and the `nui_audit_log` INSERT as two
  separate statements on the autocommit connection; if the AUDIT INSERT fails the row is already
  terminal but has no immutable audit record (the outer except swallows it). Pre-existing in the
  order path (M-CL2), repeated in 3e. Fix: wrap the per-command UPDATE+AUDIT in one transaction (or
  AUDIT-first). Address with the M-CL2/M-CL3 hardening, not a 3e-only change.
- (Reminder, not new) Behavioral tests of the **S6/S11** `_handle_force_exit_command` require the
  strategy-container env (NT-core + `/app/sdk` on path) — same constraint as the existing
  `tests/migration/*_parity.py`; the C1 fix is covered by inspection + the shared-handler
  `trade_row_id` test, with full coverage to land in the 3g behavioural e2e.

---

## 11. 3g LIVE E2E — RESULT + BLOCKING FINDINGS (2026-06-20)

**Step 3g ran live** on S8 (`s8_elliotv5ho_5m_binance_nt`, 10 open demo positions). Method: injected `CLOSE_POSITION` via the real ingress (`enqueue_durable_command`) — identical post-validation path to `/forceexit` — and traced the lifecycle from `nui_commands` + strategy/manager logs + venue events.

### ✅ Lifecycle MACHINERY proven
With a correct payload (command_id=2, `tradeid` = `live_trades.id` PK), the full path executed: `queued → bridge claimed lease-free → published commands.exec.{sid} → strategy submitted a tagged MARKET SELL [cmd:2] → OrderFilled → PositionClosed (FLAT, realized_pnl −0.22 USDT) → command completed`. Bus, claim, tagged-submit, position-flat projection, and completion all work end-to-end. The dedup/idempotency ingress also worked (distinct payloads → distinct commands).

### ⛔ 3g is NOT closeable — 4 blocking faults found (operator: "faultless before passing the stage to close")
The lifecycle is sound but the **force_exit feature as a whole is faulty**. All must be fixed (auto, system-level, no manual intervention) before 3g/Phase-15 close:

| # | Fault | Sev | Live evidence | Root cause | System-level fix |
|---|---|---|---|---|---|
| **3G-A** | **Dashboard force-exit broken fleet-wide** | CRIT | 2× `POST /forceexit → 422`; audit payload `{"tradeid":"S8-ELLIOT-MEUSDT-PERP-1-LONG","ordertype":"market"}`; same on ns4dca earlier | The dashboard posts the **`nt_position_id` string as `tradeid`** with no `symbol`. `/forceexit` does `int(tradeid)` + requires `symbol` → 422 before the bus. | (a) Frontend: send a resolvable ref (`live_trades.id` PK, or keep position_id but send `symbol`). (b) Endpoint defence-in-depth: when `tradeid` is a non-int string, pass it through as an `nt_position_id` to the resolver (which already has a `WHERE nt_position_id=` branch) instead of demanding `symbol`. Fix BOTH. |
| **3G-B** | **Silent no-op on unresolved tradeid** | HIGH | command_id=1 (`tradeid`=venue id 45506556, not the PK) → completed **"already flat, nothing to close"** while LA was open | `resolve_force_exit_targets` → `_lookup_pg_open_trade` returns `None` for an unknown ref, and the caller maps `[]` → `already_flat` success. A wrong/typo'd ref silently "succeeds" on a destructive op. | Differentiate **"ref matched a genuinely-closed/flat position"** (→ already_flat OK) from **"ref matched NO row at all"** (→ raise `MalformedCommand`/loud `manual_action_required`, never a success). Also disambiguate the `tradeid` contract (PK vs venue trade_id vs position_id) end-to-end. |
| **3G-C** | **`live_trades` left `open` after a successful close** | HIGH | command_id=2: LA flat on venue + command `completed`, but `live_trades` id=2 still `status='open'` 8s+ later (only `closing_order_id`+`pnl_usdt` written, no `status`/`exit_price`/`exit_ts`) | `_on_position_event` `PositionClosed` branch calls `_update_live_trade_close_fields` (detail only) + projects + NOTIFYs, but does **not** flip `status`→closed; that is left to a lagging/maybe-missing recon loop. Dashboard reads `status` → shows a phantom-open closed position. | Make the `PositionClosed` handler the **authoritative, event-driven** close writeback: deterministically set `status='closed'` (or `reconciled_closed`) + `exit_price` + `exit_ts` + `qty→0` in the same path, not via recon. Keep it idempotent + restart-safe. |
| **3G-D** | **Orphaned protective stop after single force_exit** | HIGH | LA `hard_floor` stop `O-…-084500-NT-000-2` (reduce_only, working) **not cancelled** after the close; venue_order_id `1000000111773779` left live | The close path (`close_position`→`_submit_close_via_pg`) submits a market reduce but **never cancels the position's working orders**. §10 marked DF-1/DF-2 "fixed in 3h" but **only for `tradeid="all"` (close-ALL)** — the **single `CLOSE_POSITION`** path was NOT covered. `reduce_only=True` prevents opening a short while flat, but the stale stop pollutes the book + mis-fires on LA **re-entry** + double-stops via stale `hard_floor` bookkeeping. | **Re-open DF-1/DF-2 for the single-position path:** the force_exit handler / `close_position` must enumerate + cancel the target position's working orders (hard_floor stop + any TP/SL) **before/with** the market close, for BOTH single and close-ALL, across ALL strategies (it's the shared `hard_floor`/SDK path). Cancel-then-submit ordering must survive a submit failure (don't cancel protection then fail to close). |

### Status
- **§10 DF-1/DF-2 are RE-OPENED** — the 3h fix was close-ALL-only; live 3g proves single `CLOSE_POSITION` still orphans the floor (3G-D).
- **3g stays OPEN.** Phase 15 M-CL3 cannot be marked done until 3G-A…3G-D are fixed, 2×2-cleared (§1), and re-proven live. Approach (operator 2026-06-20): fix the confirmed bugs first, then a systemwide dashboard-command audit (all commands × all strategies).
- **3g machinery evidence is real** (command_id=2 full trace) — retain as the partial-pass artifact; the OUTCOME correctness (A–D) is what blocks.
