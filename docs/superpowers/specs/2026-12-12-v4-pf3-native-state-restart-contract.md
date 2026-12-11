# V4-PF3.3 Native State and Restart Contract

Status: implementation candidate, static/non-live only.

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
  "status": "implementation_candidate_non_live",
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
      "pending or uncertain native command evidence"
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
      "entry_ready": true,
      "venue_mutation": false
    },
    "requirements": [
      "observed state is known",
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
- Operator stops remain `STOPPED` and fence restart; risk stops remain
  `REDUCING` while protection is managed until flat or verifiably replaced.
- The machine-readable cases are in
  `tests/v4/fixtures/native_state_restart_cases.json`; focused evidence is in
  `tests/v4/platform/test_restart_state.py`.

No database, credential, venue, Docker, deployment, release or cutover claim
follows from this contract.
