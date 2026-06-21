# FINDING — `force_exit` silently swallowed by the NUI bridge (A3.T4 / F-003 drift)

**Date:** 2026-06-16
**Reporter:** operator-directed deep command-bus review
**Severity:** CRITICAL (operator force-exit can report success while submitting no order)
**Status:** FIX LANDED in working tree (this date) — see "Fix" below; pending 2×2 + Re-Arm end-to-end soak
**Components:** `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`, `NT-V3/nui/sdk/client.py`
**Related plan items:** A3.T4 (AUD-007), F-003 / BP-002

---

## Symptom

Operator clicks Force-exit (or `tradeid="all"`) on a live strategy (observed on **ns4dca**,
spot DCA, container `nt-v3-ns4dca-ctl` Up + healthy). The position does not close. The
command frequently shows as completed/`done` in the audit log with no corresponding venue
order. Reduce commands separately fail (see "Adjacent findings"). The behaviour is
**intermittent**, which is why it survived prior review.

## Root cause — two consumers race for one row; the loser-capable one wins as a no-op

`force_exit` rows in PG `nui_commands` are claimed by whichever of two consumers fires first:

| Consumer | Cadence | Can submit an exit order? |
|---|---|---|
| SDK `check_commands` → `_dispatch_command` → `close_position` (`client.py`) | 5s | **yes** (has `order_factory`) |
| Bridge `_poll_pending_nui_commands` → `_handle_pg_command` (`nui_bridge_actor.py`) | 30s, **unconditional** | **no** (bridge has no `order_factory`) |

The atomic CAS (`UPDATE … WHERE status='pending' … RETURNING`, landed under F-003) makes the
claim mutually exclusive — exactly one consumer wins each row. But when the **bridge** wins:

- `_handle_pg_command(channel="force_exit")` only logged a warning and emitted a
  `FORCE_EXIT_ACK` NOTIFY — **it submitted no order** (`nui_bridge_actor.py:1137-1143`).
- `_poll_pending_nui_commands` then marked the row **`success=True,
  result="executed_via_fallback_poll"`** (`nui_bridge_actor.py:4731`).

So the row is "executed exactly once" — as a **do-nothing**. The position stays open; the UI
and audit log report success. The bridge's own comment (`:4265`) already admits "Bridge actor
cannot submit orders (no order_factory access)."

The fallback poll timer is registered **unconditionally** every 30s in `on_start`
(`nui_bridge_actor.py:685-689`) — *not* gated on LISTEN being down, despite the comment — so it
races the SDK for the whole lifetime of the process. The SDK (5s) wins most of the time, which
is exactly why force-exit "works sometimes."

## Why prior review did not catch it (the drift)

Two plan items cover this code and were never reconciled:

1. **A3.T4 (AUD-007)** — planned to **delete** the bridge `force_exit` handler
   (`nui_bridge_actor.py:1112-1143`) as "dead code" and rewrite ARCHITECTURE.md §3.2
   (`03_PHASE_A.md:185-194`). The producer-side grep gate (`pg_notify('force_exit')` → 0)
   passes, but **the consumer path it was meant to delete was never removed**, and it is not
   dead: the later N-22 fallback poll keeps it reachable.

2. **F-003 (atomic commands)** — the R1 audit (recorded verbatim in `00_INDEX.md:56`) examined
   exactly this routing and **blessed it**:

   > "F003-3 SDK-vs-bridge routing **verified safe** — SDK is the capable primary, bridge is
   > N-22 fallback, **CAS = exactly-once**"

   This verified the **wrong invariant**. CAS guarantees a row is *claimed* once; it does not
   guarantee the claimer can *execute* it. The audit checked "not executed twice"; it never
   checked "executed by a consumer that owns an `order_factory`." The silent no-op satisfied
   "exactly once" and passed.

This is the CLAUDE.md §1 reference-incident pattern (passing review, real bug survives) and the
§5 drift pattern (two decisions collide; the bug lives in the unowned gap).

## Interim stop-gap (2026-06-16, SUPERSEDED same day)

First pass made the bridge *refuse* force_exit and the SDK its sole owner. Investigation of the
command-flow history (`reference_nui_command_flow_architecture.md`, `HANDOVER_2026_05_28_A3T4.md`,
`run.py` topology) showed this was backwards: the SDK executor is a **foreign daemon thread**
(`threading.Thread(daemon=True)`, started only if `register()` succeeds) — the *least* robust
component — while the bridge is the in-process, NT-event-loop, lifecycle-coupled Actor. Making
the fragile thread the sole owner cannot meet "force_exit must never be unavailable." Superseded
by the canonical fix below.

## CANONICAL FIX (landed 2026-06-16) — bridge EXECUTES force_exit in-process, synchronously

NT MessageBus is in-process-only; the manager is a separate container → PG is the mandatory
cross-process IPC (unchanged, correct). The in-process leg moves to the **bridge** (the
always-alive, loop-safe Actor), which executes force_exit by resolving the strategy from the NT
cache and calling its handler synchronously on the node loop:

1. **SDK** (`client.py` `check_commands`): claim now `command NOT IN ('recon_adopt','force_exit')`
   → force_exit is **bridge-exclusive**; the SDK daemon thread is out of the order-submitting
   path. No SDK-vs-bridge race.
2. **Bridge** `_poll_pending_nui_commands`: claims `IN ('kill_switch','force_exit')` (atomic CAS).
3. **Bridge** `_handle_pg_command('force_exit')`: `strat = self._resolve_strategy_obj()`
   (new helper; `cache.strategy_ids()`/`_last_seen_nt_strategy_id` → `cache.strategy()`, the same
   pattern recon-adopt already uses) → `strat._handle_force_exit_command(payload)` **synchronously
   on the loop**. No exception ⇒ caller marks the row `done`; any exception (no strategy, no
   handler, submit failure) ⇒ caller marks it `FAILED` (loud). Replaces the silent-success ACK.
4. **Bridge** `LISTEN nui_cmd_pending` added (fast <100ms wake) + the 30s safety poll; `LISTEN
   force_exit` stays removed (no producer). Without the fast wake force_exit would be ≤30s latent.
5. **Bridge** dead msgbus `_on_nui_command` force_exit branch now **REJECTS** (no FORCE_EXIT_ACK).
6. **C1 backstop** (`manager/commands.py` reaper): rows stuck `pending` > 180s (no consumer ever
   claimed — strategy/poller down) are failed with `no_consumer_claimed_timeout` → loud, never
   silent rot. (Reaper otherwise only touches `processing`.) 180s ≫ fast wake + 30s poll, so a
   normal in-flight row is never false-failed; CAS on `status='pending'` serializes reaper-fail
   vs bridge-claim.
7. **C1 null-client guard** (ns4dca `_handle_force_exit_command`): if `_nui_client` is null/None
   (register failed) the handler raises a clear "restart the strategy" error rather than guess
   spot direction or no-op. (Without the guard `_NullNUIClient` lacks `close_*` → AttributeError →
   still a loud FAILED, but the guard gives an actionable message.)

**Why direct-sync, not msgbus:** a direct in-process call returns success/exception → the bridge
marks the row correctly and immediately (single completion owner). MsgBus publish is
fire-and-forget (needs a response topic; silently matches zero handlers on a topic/sid mismatch;
swallows handler exceptions) — re-introducing the lost-completion failure class this bug came from.

**Single ingress (PG) → single claimer (bridge) → single executor (strategy, on the loop).**
force_exit availability now depends only on the node being alive. Resolves FM-10 (3 paths → 1).

Tests: NS `strategies/shared/tests/test_force_exit_bridge_execution.py` (8) +
`tests/test_s11_force_exit_null_client_guard.py` (2); NT-V3
`tests/test_force_exit_command_routing.py` (4). Full suites green except 2 pre-existing,
change-unrelated failures (NS `test_nui_pg_wiring` missing-tradeid log assertion; NT-V3
`test_manager_operator_commands` `manager.resubmit_order`/`reduce_position` module-attr from the
manager→routers refactor).

## §1 2×2 audit record
- Interim fix: 2 delegated adversarial audits (runtime + regression lenses) → surfaced C1
  (stale-pending availability gap), H1 (orphan msgbus ACK path), H2/H3 (docs). All folded into
  this canonical fix.
- Canonical fix: 2 delegated adversarial audits dispatched; both hit the session token limit
  (returned empty). Per §1 fallback ("if the agent is unavailable, write the audit as a checklist
  and walk the code"), a self-run checklist verified: loop-safety (bridge already issues order ops
  from the same timer in prod), `_resolve_strategy_obj` (cache excludes Actors; prod recon-adopt
  pattern), no double-execution (SDK excludes; callback dormant-harmless), reaper race (CAS
  serializes; 180s threshold), nui_cmd_pending dual-wake (harmless no-op claims), payload shape
  (`tradeid` present), C1 null-client (loud, not silent). Re-run the delegated audits when tokens
  reset, before merge to main.

## Corrected acceptance (for F-003 end-to-end / Re-Arm)

The F-003 acceptance test must assert the invariant the original review missed:

> After a duplicate-consumer race on a `force_exit` row, **a venue order was actually
> submitted** by the capable consumer — not merely that one row reached `done`.

## Adjacent findings (ON RECORD, NOT fixed in this change — scope discipline)

- **Reduce disabled by build mode (RC-004 territory).** `reduce_position` only gets a handler
  when `NTV3_NT_CORE_BUILD_MODE ∈ {local, release-wheel}` (`client.py:113,1524`); on a `vendor`
  build it is rejected "no handler registered" and `reduce_position()` hard-raises
  (`client.py:1618`). Reduce also uses the **non-durable** `_queue_command` path
  (`trades.py:617`), not the durable bus. Verify the running ns4dca image's build mode.
- **`reduce_position` is not in `_VALID_DURABLE_ACTIONS`** (`commands.py:138`) — reduce is not
  durable across a PG blip.
- **kill_switch flatten is incomplete.** `_handle_pg_command(kill_switch)` cancels open
  *orders* via msgbus but does **not** close *positions* (`nui_bridge_actor.py:1119-1135`),
  despite the comment "then closing." Separate analysis required.
- **F-003 `op_id` idempotency half** remains deferred to BP-002 (`09_PHASE_F.md:209`) — full
  exactly-once across reaper churn is not yet implemented.
