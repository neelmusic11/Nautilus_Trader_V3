# Phase 15 — Universal Auditable Command Lifecycle (force_exit = reference impl)

> **Status:** APPROVED 2026-06-16 — IMPLEMENTING (big-bang M-CL1..9, then live test). Decisions
> locked in §8. Operator authorized freeze-break / system shutdown to go faster. Update this doc
> after EACH step (operator-set process).
> **Live progress:** M-CL1 ◐ · M-CL2 ☐ · M-CL3 ☐ · M-CL4 ☐ · M-CL5 ☐ · M-CL6 ☐ · M-CL7 ☐ · M-CL8 ☐ · M-CL9 ☐
>
> **M-CL1 status (2026-06-16):**
> - ✅ **1a schema** — `postgres/init/48_nui_commands_lifecycle.sql` (lifecycle_state + correlation_id/idempotency_key/failure-evidence cols; CHECK; active-idempotency UNIQUE index; lifecycle/correlation indexes; idempotent, replay-safe). EXPECTED_COUNT 44→45. Gates green: `test_init_file_count` + `test_schema_migrations_drift` (46 pass).
> - ✅ **1b canonical ingress** — `nui/manager/commands.py`: `enqueue_command()` (normalize verb via `_CANONICAL_ALIASES`, assign correlation_id + idempotency_key, persist lifecycle_state='queued' + status='pending' mirror, dedupe via `_lookup_active_command` + active-idempotency index, audit, NOTIFY). `_queue_command` + `enqueue_durable_command` now DELEGATE to it (single code path; return shapes preserved). `CANONICAL_COMMANDS`/`ORDER_COMMANDS` exported. Tests updated + green (`test_enqueue_durable_command_nui_commands` 11, `test_force_exit_command_routing` 4).
> - ☐ **1c producer bypasses** — route R8 inline kill-switch (`strategies_2.py:204` executemany) + telegram-relay `commands_writer.py`/`kill_switch_daemon` through the canonical path (normalize + idempotency); retire `_runtime_command_from_action`/`_mirror_command_to_sqlite` dead helpers + the dead legacy `commands` table. NEXT.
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
false success may ever be reported.** force_exit is the reference implementation.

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
                                        └── (no consumer 180s) ─▶ FAILED(stage=no_consumer)  [reaper backstop]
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
CommandProjectionActor  [ON THE NT LOOP]  subscribes events.order.* / events.position.*
   • join event.client_order_id (or tag cmd:<id>) → command_id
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
3. Strategy `on_start` subscribes `commands.exec.{sid}`; handler calls
   `close_position(...)`/`close_all_positions(...)` building orders with
   `tags=[f"cmd:{command_id}"]` (+ pos_dir from PG live_trades, spot-correct). Fire-and-forget.
4. CommandProjectionActor consumes `events.order.*`: `OrderSubmitted`→submitted_to_exchange,
   `OrderRejected`→FAILED(stage=venue, reason, raw), `OrderFilled`→partially_filled/COMPLETED.
   DB/UI/Telegram updated from REAL events. On failure: full evidence (stage, code, raw,
   strategy/symbol/order/position, next action).
5. Idempotency: a second force_exit for a position with a live in-flight `cmd:`-tagged close is a
   no-op. Reaper backstop: no consumer in 180s → FAILED(stage=no_consumer).
6. Behavioural end-to-end tests: row→submitted→fill→COMPLETED; row→OrderRejected→FAILED+evidence;
   double-click→one effective close; restart mid-flight→projection recovers from NT events.

## 7. Phased plan (each phase: 8-step loop + §1 2×2 + human checkpoint; DoD = runtime artifact)

| Phase | Scope | DoD artifact |
|---|---|---|
| **M-CL0** | This audit + design + plan + operator checkpoint | this doc signed off |
| **M-CL1** | Schema migration + canonical vocabulary + single `enqueue_command` ingress; funnel manager+telegram through it; kill R8 inline / non-durable split / dead `commands` table | migration applied on throwaway initdb; producer dedupe + normalization tests green; one-writer gate |
| **M-CL2** | `CommandProjectionActor` (subscribe events.order.*/position.*, correlate by tag, drive lifecycle from real events) + audit-per-transition | synthetic-event tests: every NT event → correct state; false-success test (submit→reject ⇒ FAILED not COMPLETED) |
| **M-CL3** | **force_exit reference** (bridge→msgbus→strategy submit w/ cmd tag; projection-tracked; idempotency; reaper backstop). Remove `cache.strategy` + the broken resolver | behavioural e2e on a live/sandbox position: row→fill→COMPLETED; reject→FAILED+evidence |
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
