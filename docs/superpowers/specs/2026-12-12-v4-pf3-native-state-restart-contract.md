# V4-PF3.3 Native State and Restart Contract

Status: implemented-verified, static/non-live only.

This contract binds restart and resume decisions to evidence from NautilusTrader's
native order, position and protection state. It does not create a position book,
calculate quantities or PnL, persist a command, start a process, reconcile a
venue, or mutate an order. The manager and supervisor may consume the pure
decision later; NautilusTrader remains the only execution, order, position,
portfolio and native-risk authority.

<!-- NT_V4_PF33_NATIVE_STATE_RESTART_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-native-state-restart-contract/v1",
  "task": "V4-PF3.3",
  "status": "implemented_verified_non_live",
  "authority": {
    "orders": "nautilus_trader",
    "positions": "nautilus_trader",
    "protection": "nautilus_trader",
    "lifecycle_decision": "durable desired state plus supervisor",
    "manager_role": "pure decision and projection only"
  },
  "native_order_phases": [
    "intent_recorded",
    "submitted",
    "acknowledged",
    "partially_filled",
    "filled",
    "cancel_pending",
    "cancelled",
    "protection_pending",
    "protected"
  ],
  "evidence": {
    "required": [
      "native authority markers",
      "native order phase",
      "native order/position/protection identifiers and statuses",
      "fresh reconciliation generation",
      "complete reconciliation flag",
      "pending or uncertain native command evidence",
      "four explicit lists: orders, open positions, protection and pending_commands",
      "integer uncertain_commands equal to the pending inventory length"
    ],
    "preserved_fields": ["native_id", "status", "phase", "position_native_id"],
    "active_protection_statuses": ["ACTIVE", "ACCEPTED", "OPEN", "PROTECTED", "WORKING"],
    "excluded_fields": ["derived position book", "authoritative quantity", "PnL"],
    "fresh_generation": "non-empty reconciliation generation is required"
  },
  "restart_resume": {
    "actions": ["restart", "resume"],
    "supervisor_owned": true,
    "pre_entry_reconciliation": true,
    "success": {
      "outcome": "queued",
      "desired_state": "RUNNING",
      "entry_ready": false,
      "venue_mutation": false
    },
    "requirements": [
      "resume requires paused; restart requires running or stopped",
      "observed KILLED and REDUCING remain latched regardless of flags",
      "supervisor ownership and both stop flags supplied as explicit booleans",
      "desired state is RUNNING",
      "native authority is NautilusTrader",
      "native order phase is recognized",
      "reconciliation is complete",
      "reconciliation generation is fresh",
      "uncertain native commands are absent",
      "every open position has explicitly correlated attested protection"
    ]
  },
  "fail_closed": {
    "incomplete_reconciliation": "STOPPED_OR_REDUCING with entry_ready=false",
    "uncertain_command": "STOPPED_OR_REDUCING with entry_ready=false",
    "wrong_authority": "STOPPED_OR_REDUCING with entry_ready=false",
    "unprotected_open_position": "REDUCING with entry_ready=false",
    "operator_stop": "STOPPED, restart fenced, entry_ready=false",
    "risk_stop": "REDUCING, protection managed until flat or replaced, entry_ready=false",
    "manager_direct_dispatch": "denied; supervisor_required"
  },
  "safety_boundary": {
    "database_reads": false,
    "database_writes": false,
    "process_control": false,
    "venue_reads": false,
    "venue_mutation": false,
    "credential_access": false,
    "parallel_position_book": false,
    "deployment": false
  },
  "rollback": "disable the candidate decision consumer and retain native/event evidence; no runtime state exists in this batch"
}
```
<!-- NT_V4_PF33_NATIVE_STATE_RESTART_CONTRACT_V1_END -->

## Required evidence

- Every listed native order phase is restart-safe only when native identifiers,
  statuses, protection evidence and a fresh complete reconciliation are retained.
- The static normalizer in `nui/manager/order_reconciler.py` does not expose
  quantities or calculate a parallel position book.
- Restart and resume are supervisor-owned decisions. The pure evaluator in
  `nui/manager/commands.py` never starts a runner or changes a restart policy.
- Incomplete reconciliation, uncertain commands, wrong authority, missing
  generation and missing protection fail closed before entry readiness.
- A protection row only attests a position when its native
  `position_native_id` explicitly matches that open position and its status is
  active/attested; unrelated or cancelled/unknown stops do not permit entry
  readiness.
- Lifecycle and order-phase vocabulary consists of ASCII tokens; do not
  trim whitespace, strip control bytes or normalize Unicode into tokens.
  For restart and resume, persisted stops precede missing snapshot or
  control evidence. Simultaneous stops retain the operator fence and the
  obligation to manage protection.
- Both the producer and consumer require lists of typed native rows, with
  unique IDs per list. Orders carry their phase. Positions describe open
  exposure only, not closed history. Active protection links must cover
  exactly the observed open IDs. A missing list does not mean empty.
- A pending list is not terminal history. All rows are uncertain until
  resolved. A missing or contradictory count blocks restart and resume,
  as do missing stop flags or missing supervisor authority. This gate
  checks evidence structure, not its authenticity, age or provenance.
- Operator stops remain `STOPPED` and fence restart; risk stops remain
  `REDUCING` while protection is managed until flat or verifiably replaced.
- The machine-readable cases are in
  `tests/v4/fixtures/native_state_restart_cases.json`; focused evidence is in
  `tests/v4/platform/test_restart_state.py`.

No database, credential, venue, Docker, deployment, release or cutover claim
follows from this contract.

## §20.32.1 — native preservation is not entry authority

A successful preservation check means only that the request can be
queued with the supplied native identities intact. No queued result
grants entry readiness. Restart from running/stopped is distinct from
Resume from paused. Resume must not dispatch a process restart; offline
Start belongs to the supervisor. A KILLED or REDUCING observation blocks
both actions even if flags disagree, evidence is absent, or RUNNING was
requested. Keep protection managed and retain an explicit operator stop
fence alongside the observed latch. This pure decision does not attest
that a stop was persisted, a restart occurred or exposure is safe.

## §20.32.2 — unresolved protection during preservation

A protection row with status `PENDING` has no settled outcome. Block both
Restart and Resume even when another active stop covers the same leg,
the pending link refers to a different leg, or the position list is empty.
A zero pending-command count does not settle a pending native stop.
Keep earlier stop, ownership, reconciliation and uncertainty denials.
At the protection check return `protection_not_attested`, `REDUCING`,
no dispatch, no entry readiness and no venue mutation.

This is a row-status check, not a ban on the `protection_pending` order
phase. Retain terminal history without counting it as active coverage.
An explicitly flat, empty cut remains valid. A settled replacement still
requires active coverage of exactly the observed open legs. Queuing a
preservation intent does not attest operational protection.
