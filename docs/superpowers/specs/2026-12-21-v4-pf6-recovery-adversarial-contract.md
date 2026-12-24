# NT V4 PF6.3 — Adversarial recovery replay contract

This specification is static/non-live evidence for `V4-PF6.3`. It defines a
disposable in-memory replay contract for ambiguous recovery events. It does not
create a database record, acquire a lease, dispatch an exchange command, cancel
an order, read credentials, start a process, or change trading readiness.

<!-- NT_V4_PF63_RECOVERY_ADVERSARIAL_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-pf6-recovery-adversarial-contract/v1",
  "task": "V4-PF6.3",
  "runtime_effect": false,
  "venue_mutation": false,
  "execution_authority": "nautilus_trader",
  "simulator": "in_memory_disposable",
  "required_identity_fields": [
    "account_uid",
    "account_mode",
    "strategy_id",
    "config_identity",
    "source_identity",
    "accounting_epoch",
    "owner_id"
  ],
  "event_types": [
    "COMMAND_INTENT",
    "INTENT_PERSISTED",
    "DISPATCH_ATTEMPT",
    "VENUE_ACK",
    "DISCONNECT",
    "TIMEOUT",
    "DB_FAILURE",
    "DB_RECOVERED",
    "PROCESS_RESTART",
    "OWNER_OBSERVED",
    "RECONCILIATION",
    "FILL",
    "CANCEL_REQUEST",
    "CANCEL_ACK",
    "PROTECTION_OBSERVED",
    "OPERATOR_RESUME"
  ],
  "adversarial_cuts": [
    "before_persistence",
    "after_dispatch_before_ack",
    "after_ack_before_persistence",
    "disconnect",
    "timeout",
    "duplicate_delivery",
    "conflicting_duplicate_delivery",
    "out_of_order_delivery",
    "cancel_fill_race",
    "partial_fill",
    "database_failure",
    "unknown_owner"
  ],
  "invariants": {
    "duplicate_or_conflicting_delivery": "never create a second or opposite order",
    "protective_orders": "retain until flat or verifiably replaced",
    "unknown_owner": "never auto-cancel",
    "readiness": "never auto-resume",
    "uncertain_command": "remain stopped until explicit reconciliation",
    "database_failure": "fail closed"
  },
  "forbidden_effects": [
    "database_write",
    "database_read",
    "redis_lease_acquisition",
    "thread_start",
    "docker_control",
    "venue_order",
    "venue_cancel",
    "credential_read",
    "automatic_retry_after_uncertainty",
    "automatic_readiness_resume"
  ],
  "outcomes": [
    "CONVERGED_STOPPED",
    "STOPPED_UNCERTAIN",
    "STOPPED_RECONCILE_REQUIRED",
    "STOPPED_UNPROTECTED",
    "STOPPED_DATABASE_UNAVAILABLE",
    "STOPPED_UNKNOWN_OWNER",
    "DENIED"
  ]
}
```
<!-- NT_V4_PF63_RECOVERY_ADVERSARIAL_CONTRACT_V1_END -->

The evaluator is deliberately pure and fail-closed. A future effect-bearing
recovery implementation must preserve these invariants while remaining behind
the separately authorized runtime, database, reconciliation, release and
cutover gates.

### Recovery approval freshness (§20.34)

A replay approval applies only after the latest resolved reconciliation
of its operation. A new non-approval observation invalidates the old
approval; suppressed identical replays are not new observations. Explicit
operator approval after fresh evidence remains required for READY.
Unknown protection cannot be treated as retained or unnecessary. Demand
a fresh complete retained observation after uncertainty, and never use
NOT_REQUIRED to discharge a required partial-fill protection obligation.
Use boolean uncertainty, requirement and approval flags, not integers or
text. An omitted optional uncertain_commands flag means no additional
uncertainty declared. Reject malformed observation states. This is a pure
offline replay decision, not authorization to operate, restart or trade.

## §20.65 — recovery replay context

Each v1 list represents a whole operation history, not a suffix.
After exact duplicate suppression, require sequences 1 through N in
order. No trusted prefix checkpoint is part of v1. A missing prefix
or internal gap leaves uncertainty, with no implicit protection claim.
Inspect only supplied indices; never enumerate a missing interval.

Use printable, trimmed identities and HEDGING or NETTING. An event
may inherit the enclosing account UID, mode, strategy, config, source,
accounting epoch and owner. An explicit field must match exactly.
OWNER_OBSERVED with KNOWN state must supply the owner explicitly.
Database failure/recovery events can be global, but a supplied
operation_id must be valid and bind to the same operation even
when observed before the first command.
A conflicting observation must not support convergence, retention or
restart readiness. The replay remains a pure observation; even a valid
operator approval does not dispatch, cancel, resume or authorize a
real-world operation.

### §20.79 — command history ordering

INTENT_PERSISTED needs a prior valid COMMAND_INTENT in this operation.
An assertion of persistence cannot supply the missing command. Dispatch
evidence requires prior valid persistence. A second distinct attempt in
the same replay is not an identical redelivery: retain the observed
count and keep the result uncertain and stopped. Reconciliation and
operator approval cannot repair either contradiction. Do not attest
retention from such a history. Suppressing a duplicate in this simulator
does not prove that an external attempt was prevented. An observation
of a native fill alone does not assert a local dispatch.

Intent → persistence → dispatch is monotonic. Repeated matching intent
before persistence or repeated persistence before dispatch does not
itself imply another dispatch. Returning to an earlier phase is invalid.
Two distinct dispatch observations cannot establish suppression, even
after a timeout, restart or acknowledgement. V1 lacks retry authority;
duplicate_dispatch_suppressed remains false. Identical event delivery
is counted separately in duplicate_events_suppressed.

### §20.79.2 — acknowledgement identity

Across distinct deliveries of VENUE_ACK for one operation, compare
all plain finite JSON evidence except the top-level event_id and
sequence. Object key order is immaterial. Array order, nested delivery
fields, types and exact string values matter. Different content
(conflicting_acknowledgement) or malformed evidence (acknowledgement_invalid)
precludes convergence and any retention claim even after explicit resume.
This checks consistency, not venue acceptance or execution.

### §20.79.3 — redelivery evidence

All v1 events require plain finite JSON content. Check each explicit
operation identifier before suppressing duplicates. Compare event ID and
sequence directly and the remaining typed content independently of object
key order, with no Unicode folding. Malformed evidence never permits
convergence, retention or restart. A repeated ACK with distinct delivery
identity still follows §20.79.2.

### §20.79.4 — cancel and fill observations

For the same operation, a fill and either a cancellation request or
a cancellation acknowledgement establish a race in either order.
A delayed partial or full fill after an acknowledgement cannot be ignored
because the local request was not observed. Keep the fill, any partial-fill
protection requirement and independently confirmed protection. Do not infer
convergence or readiness from a cancellation state and operator approval.
V1 has no evidence of the recalculated remaining goal; stay stopped.

### §20.79.5 — terminal evidence in reconciliation

An observed FILLED state or a direct fill plus an explicit CANCEL_REQUEST
or CANCEL_ACK establishes cancel_fill_race for this replay. A reconciled
CANCELED and a fill for the same operation instead establish missing
remaining-goal evidence (cancel_fill_goal_unverified). Both reasons may
apply. An immediate-or-cancel remainder alone does not establish a
separate cancellation request or acknowledgement. Keep the facts in
either order across later cuts and approvals. Stop for reconciliation;
do not claim convergence. Matching terminal states alone are not a race.
A partial fill still requires protection. Independent protection evidence
does not authorize a resume. Do not infer quantities or venue effects.
