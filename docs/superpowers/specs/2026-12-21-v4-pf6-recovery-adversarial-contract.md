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
