# NT V4 PF6.2 — Durable recovery and settlement contract

This specification is static/non-live evidence for `V4-PF6.2`. It defines the
evidence a future recovery implementation must preserve across manager restart
and duplicate delivery. It does not create a database record, acquire a lease,
dispatch an exchange command, or authorize a venue mutation.

<!-- NT_V4_PF62_RECOVERY_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-pf6-recovery-contract/v1",
  "task": "V4-PF6.2",
  "runtime_effect": false,
  "venue_mutation": false,
  "execution_authority": "nautilus_trader",
  "required_identity_fields": [
    "episode_id",
    "operation_id",
    "account_uid",
    "account_mode",
    "strategy_id",
    "config_identity",
    "source_identity",
    "accounting_epoch"
  ],
  "required_evidence": [
    "episode_operation_binding",
    "pre_dispatch_intent",
    "durable_restart_record",
    "lease_generation",
    "expected_version_cas",
    "idempotency_key",
    "bounded_retry",
    "policy_and_risk_admission",
    "typed_outcome"
  ],
  "outcomes": [
    "reconcile_only",
    "ready_for_scoped_dispatch",
    "terminal_no_op",
    "terminal_success",
    "terminal_failure",
    "uncertain",
    "denied"
  ],
  "episode_requirements": {
    "intent": "persist before any future dispatch attempt",
    "intent_binding": "intent episode_id and operation_id must equal the episode",
    "durability": "durable and restart records bind episode_id and operation_id and are recoverable after manager restart",
    "fencing": "lease owner equals expected_owner, lease operation_id binds the episode, generation and expected-version CAS must match",
    "idempotency": "key, episode_id and operation_id bind the same episode; prior_terminal and duplicate_conflict are booleans; same terminal operation is a typed no-op; conflicting duplicate is denied",
    "retry": "attempts are bounded and exhaustion denies a nonterminal dispatch",
    "policy": "identity and exact account scope must match",
    "evidence_binding": "each explicit required_identity_fields entry on lease, intent, durable, restart, idempotency, retry, policy, policy.identity, risk, postconditions or outcome must match the episode",
    "risk": "risk episode_id and operation_id must equal the episode and admission must be explicitly allowed",
    "uncertainty": "unknown command/order result remains uncertain and cannot dispatch",
    "postconditions": "postcondition episode_id and operation_id must equal the episode; exchange mutation requires explicit scope approval and satisfied typed postconditions",
    "postcondition_identifiers": [
      "flat_or_verified",
      "positionless_or_protected",
      "no_uncertain_commands",
      "fresh_reconciliation",
      "accounting_tied_out",
      "rollback_delta_preserved"
    ]
  },
  "reconcile_only": {
    "dispatch_allowed": false,
    "venue_mutation": false,
    "observe_only": true
  },
  "forbidden_effects": [
    "database_write",
    "redis_lease_acquisition",
    "thread_start",
    "docker_control",
    "venue_order",
    "venue_cancel",
    "credential_read",
    "automatic_retry_after_uncertainty"
  ]
}
```
<!-- NT_V4_PF62_RECOVERY_CONTRACT_V1_END -->

The evaluator is intentionally pure and fail-closed. Runtime recovery,
settlement persistence, postcondition verification, and any exchange mutation
remain later effect-bearing gates and require their own evidence.

## §20.62 — interpreting recovery evidence

The policy and episode must agree on a supported mode (HEDGING or
NETTING). Identities must be printable, nonempty and already trimmed.
Malformed selectors do not raise or allow dispatch. Reconcile-only
requires no mutation conditions, but any conditions declared must be
distinct supported identifiers and explicitly satisfied. If supplied
even for an empty set, satisfied must be true.

restart_safe describes the consistency of the supplied episode for
recovery after restart. Denied or uncertain episodes always report
false, even when durable and restart records agree. A known terminal
failure can be recovered as a failure, never retried on that basis.
Neither restart_safe nor dispatch_allowed authorizes an actual restart,
lease acquisition, retry, settlement or exchange operation.
