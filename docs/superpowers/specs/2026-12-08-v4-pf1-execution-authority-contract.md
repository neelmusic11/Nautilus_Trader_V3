# V4 PF1.2 execution-authority and fencing contract

Status: **design-only, unexecuted**. This document is the static PF1.2
contract for account-scoped execution authority, restart fencing, and the
V3-to-V4 handoff. It does not create a lease, contact a database or venue,
use credentials, start a process, or authorize a cutover.

PF1.2 makes authority explicit before any runtime implementation is approved.
An authority identity is an exact tuple, not a display name. Every field in
the tuple must match the durable owner record and the process attestation
before entries can be admitted. The fencing generation is monotonic and is
checked with compare-and-set (CAS); a stale observer cannot renew, revoke, or
replace the current owner.

The contract preserves the NautilusTrader boundary. A future implementation
may use the lease to decide whether a native `TradingNode` is allowed to
operate, but the lease is not an order engine, position engine, risk engine,
portfolio authority, or accounting authority. A manager or API may request a
state transition and report a durable receipt; only the supervised native
runtime may dispatch venue orders after the gate has been proved.

## Scope and authority

The contract covers `EXEC-01`, `SEC-01`, `STR-02`, `FND-002`, `FND-008`,
`FND-018`, `FND-021`, `V4-1.3`, `V4-3.2`, and `V4-7.3`. It is deliberately
limited to static design and offline adversarial fixtures. It does not
authorize credentials, database access, DDL, deployment, exchange access,
live cutover, or runtime lease creation. The fixture values are synthetic
descriptions and contain no account identifiers, secret material, or venue
access.

<!-- PF1_EXECUTION_AUTHORITY_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-pf1-execution-authority-contract/v1",
  "status": "design_only_unexecuted",
  "authority": {
    "task": "V4-PF1.2",
    "requirements": [
      "EXEC-01",
      "SEC-01",
      "STR-02",
      "FND-002",
      "FND-008",
      "FND-018",
      "FND-021",
      "V4-1.3",
      "V4-3.2",
      "V4-7.3"
    ],
    "authorizes": ["static design", "offline adversarial fixtures"],
    "does_not_authorize": [
      "credentials",
      "database access",
      "DDL",
      "deployment",
      "exchange access",
      "live cutover",
      "runtime lease creation"
    ]
  },
  "effects": {
    "design_only": true,
    "credentials_contacted": false,
    "database_contacted": false,
    "exchange_contacted": false,
    "lease_created": false,
    "runtime_contacted": false
  },
  "identity": {
    "required_fields": [
      "account_uid",
      "account_mode",
      "credential_version",
      "strategy_id",
      "strategy_version",
      "config_id",
      "config_sha256",
      "source_commit",
      "source_tree",
      "livenode_id",
      "deployment_id",
      "deployment_digest",
      "accounting_epoch",
      "desired_state_owner",
      "fencing_generation"
    ],
    "match_policy": "exact_all_fields",
    "sha256_fields": [
      "config_sha256",
      "deployment_digest"
    ],
    "git_object_id_fields": ["source_commit", "source_tree"],
    "source_binding": {
      "format": "40_lower_hex_git_object_id",
      "source_of_truth": "config/v4/fleet.lock.yaml",
      "not_sha256": true
    },
    "secret_material_allowed": false,
    "attestation": {
      "source_and_deployment_are_immutable_inputs": true,
      "accounting_epoch_is_explicit": true,
      "desired_state_owner_is_durable": true,
      "generation_is_checked_against_current_owner": true,
      "accepted_pf1_schema_identity_is_required": true
    }
  },
  "scope": {
    "modes": ["HEDGING", "NETTING"],
    "launch_bindings": [
      {
        "account_mode": "HEDGING",
        "strategies": ["S1_V1C", "S3", "S4", "S5", "S6", "S8"],
        "venue": "BINANCE_USDT_M"
      },
      {
        "account_mode": "NETTING",
        "strategies": ["S11"],
        "venue": "BINANCE_SPOT"
      }
    ],
    "one_exclusive_owner_per_account_scope": true,
    "scope_key": ["account_uid", "account_mode"],
    "v3_v4_shared_execution_authority": false
  },
  "lease": {
    "operations": ["acquire", "renew", "revoke", "expire", "supersede"],
    "generation": {
      "initial": 1,
      "monotonic": true,
      "increments_on": ["acquire", "credential_rotation", "supersede"],
      "renew_preserves_generation": true
    },
    "cas": {
      "expected_version_required": true,
      "mismatch_outcome": "DENY_STALE",
      "mutating_operations": ["acquire", "renew", "revoke", "expire", "supersede"],
      "expected_version_required_operations": [
        "acquire",
        "renew",
        "revoke",
        "expire",
        "supersede"
      ],
      "write_after_mismatch": false
    },
    "durability": {
      "persist_fence_before_dispatch": true,
      "uncertain_dispatch_requires_reconciliation": true,
      "persist_desired_and_observed_owner": true,
      "renewal_requires_current_generation": true
    },
    "expiry": {
      "expiry_required": true,
      "clock": "durable_monotonic_deadline",
      "renewal_at_or_after_expiry": "DENY_EXPIRED",
      "generation_never_reused_after_restore": true,
      "expiry_is_not_evidence_of_venue_flatness": true
    },
    "outcomes": {
      "stale_or_duplicate": "DENY_STALE",
      "expired_or_revoked": "DENY_FENCED",
      "database_unavailable": "FAIL_CLOSED",
      "uncertain_command": "RECONCILE_BEFORE_RETRY"
    }
  },
  "fencing": {
    "stale_or_duplicate": {
      "deny_reasons": [
        "active_owner_exists",
        "generation_not_current",
        "identity_mismatch",
        "lease_expired_or_revoked"
      ],
      "venue_dispatch_allowed": false
    },
    "database_unavailable": {
      "new_entry_allowed": false,
      "new_recovery_mutation_allowed": false,
      "renewal_allowed": false,
      "existing_protection": "continue_managed_until_flat_or_replaced",
      "open_state": "REDUCING",
      "flat_state": "STOPPED",
      "persistence_bypass_allowed": false
    },
    "v3_restart_policy": {
      "required_steps": [
        "persist_v3_quiesced",
        "disable_v3_restart_policy",
        "stop_v3_process",
        "revoke_or_rotate_v3_credential",
        "verify_v3_identity_denied"
      ],
      "resurrection_is_denied": true
    },
    "v3_entry_interlock": {
      "required_before_stop_window": [
        "persist_v3_quiesced",
        "block_v3_entry_dispatch",
        "disable_v3_restart_policy"
      ],
      "already_running_stale_process_may_dispatch": false
    },
    "credential_rotation": {
      "old_version_denied": true,
      "new_version_requires_exact_identity_match": true,
      "secret_material_in_contract": false
    },
    "v3_v4_mutual_exclusion": true,
    "restart": {
      "reconcile_before_entries": true,
      "unproven_runtime_state": "REDUCING",
      "never_flatten_implicitly": true
    }
  },
  "cutover": {
    "sequence": [
      "persist_v3_quiesced_and_stop_entries",
      "reconcile_complete_open_state_and_classify_deltas",
      "stop_v3_and_disable_restart_policy",
      "revoke_or_rotate_v3_credential_and_verify_denial",
      "bind_v4_credential_version_and_start_attesting_or_reducing",
      "prove_fresh_native_reconciliation_risk_accounting_and_cas",
      "explicitly_authorize_running"
    ],
    "running_preconditions": [
      "exact_identity_match",
      "current_unexpired_generation",
      "complete_fresh_reconciliation",
      "no_uncertain_commands_or_orders",
      "open_orders_positions_and_protection_known",
      "accounting_epoch_and_settlement_current",
      "native_risk_ready",
      "desired_state_allows_running"
    ],
    "failure_behavior": {
      "entries": "DENY",
      "flat_and_orderless": "STOPPED",
      "open_or_protected_or_uncertain": "REDUCING",
      "auto_flatten": false,
      "auto_resume": false,
      "history_deletion": false
    },
    "fallback": {
      "delta_preserving": true,
      "required_steps": [
        "stop_v4_entries",
        "preserve_v4_positions_orders_protection_and_facts",
        "capture_post_cutover_venue_and_journal_delta",
        "revoke_v4_authority",
        "verify_qualified_v3_fallback_identity_and_credential",
        "ingest_and_reconcile_every_post_cutover_delta",
        "resume_v3_only_after_fresh_reconciliation_and_approval"
      ],
      "old_database_restore_as_rollback": false,
      "no_qualified_v3_fallback_state": "REDUCING"
    }
  },
  "state_policy": {
    "desired_states": ["STOPPED", "PAUSED", "RUNNING", "REDUCING", "KILLED"],
    "entry_admission": {
      "RUNNING": "ALLOW_ONLY_AFTER_ALL_PRECONDITIONS",
      "STOPPED": "DENY",
      "PAUSED": "DENY",
      "REDUCING": "DENY",
      "KILLED": "DENY"
    },
    "protection": "remain_managed_until_flat_or_verifiably_replaced",
    "open_state_transfer": "allowed_only_after_complete_handoff_proof",
    "unknown_state": "deny_entries_recovery_mutation_flatten_and_fallback",
    "pause": "blocks_entries_without_flattening",
    "pause_and_cancel": "explicit_operator_command",
    "stop_and_restart": "does_not_flatten",
    "flatten": "separate_reducing_action",
    "operator_and_risk_stops_persist": true,
    "restart_preserves_paused_and_killed_latches": true
  },
  "proof_requirements": {
    "schema_identity": "accepted_pf1_schema_identity_and_head_attested",
    "reconciliation": "fresh_complete_native_and_venue_tie_out",
    "risk": "native_risk_ready_and_account_bound",
    "accounting": "current_accounting_epoch_and_signed_evidence_ready",
    "commands": "no_uncertain_commands_or_orders",
    "fallback": "qualified_identity_and_delta_preserving_reconciliation",
    "positive_running_admission": "deferred_to_pf4_native_account_bound_gate"
  }
}
```
<!-- PF1_EXECUTION_AUTHORITY_CONTRACT_V1_END -->

## Normative behavior

### Identity and lease

The account UID and mode are the ownership scope. Credential version,
strategy/config/source, LiveNode, deployment, accounting epoch, desired-state
owner, and fencing generation complete the identity. Configuration and
deployment digests are exact SHA-256 values; `source_commit` and `source_tree`
are exact 40-character lower-case Git object IDs resolved from the fleet lock,
not SHA-256 encodings. Names alone are not sufficient. No contract, fixture,
log, or receipt may contain secret material.

Acquisition, renewal, revocation, expiry, and supersession require an expected
version. A CAS mismatch returns `DENY_STALE` without writing. Acquisition,
credential rotation, and supersession advance the generation; renewal and
expiry do not. Expiry is a durable CAS transition, not an implicit local
timeout.
The durable fence is written before a future native dispatch. If a process
crashes before that write, it must not dispatch. If it crashes after the write
but before a receipt is known, the next action is reconciliation, not a blind
retry.

Every lease has a durable monotonic expiry deadline. Renewal at or after the
deadline is denied, and an expired generation is never reused after restore.
Expiry is an authority fact only; it is not evidence that the venue is flat.
The PF1.2 fixture is intentionally failure-oriented: positive `RUNNING`
admission and native account-bound sizing remain a PF4 gate, while PF1.2
proves that every listed unsafe or ambiguous condition denies entry.

### Failure and restart policy

An active owner, stale generation, identity mismatch, expired lease, or
unavailable persistence fails closed for new entries. Database loss does not
permit an in-memory lease or persistence bypass. Existing protection remains
managed until it is flat or verifiably replaced; open state is `REDUCING`, and
flat state is `STOPPED`.

V3 must be durably quiesced, have its restart policy disabled, be stopped, and
have its credential revoked or rotated before V4 can claim the same account
scope. The quiesce record and an entry-dispatch interlock are persisted before
the stop/restart-policy window, so an already-running stale V3 process cannot
admit a new entry while it is being stopped. A restarted V3 process with the
old identity is denied. Credential rotation invalidates the old version and
requires an exact new identity match.

### Cutover and fallback

Cutover is a sequence, not a simultaneous process start. V4 remains
attesting-or-reducing until fresh reconciliation, native risk readiness,
current accounting, command certainty, and the current CAS generation are
proved. A failed proof denies entries; it leaves a flat/orderless scope
`STOPPED` and an open, protected, or uncertain scope `REDUCING`. It never
auto-flattens, auto-resumes, or deletes history.

Unknown or incomplete evidence also denies recovery mutation, flattening, and
fallback. A known open state may be transferred only after complete handoff
proof and continued native protection; PF1.2 does not turn that proof into
runtime authority.

Fallback preserves V4 positions, orders, protection, journal facts, and every
post-cutover venue delta. It revokes V4 authority, verifies a separately
qualified V3 identity and credential, ingests and ties out all deltas, and
requires fresh reconciliation plus explicit approval before V3 resumes. An
unqualified V3 fallback remains `REDUCING`; restoring an old database is not a
rollback substitute.

## Fixture and acceptance

`tests/v4/fixtures/execution_authority_cases.json` is an offline fixture
matrix. Each case has a synthetic input, an expected admission/outcome, a
`must_not` list, and requirement IDs. The matrix covers duplicate owners,
stale generations, CAS races, crash windows, persistence loss, V3
resurrection, every identity mismatch class, reconciliation gaps, uncertain
commands, open state and protection, rotation, interrupted cutover and
rollback, and the absence of a qualified fallback. It is not a simulator and
must not be promoted as runtime evidence.

Acceptance is limited to the static contract test, repository documentation
gates, exact-path review, and exact-SHA CI. Rollback removes only this
contract, its fixture/test, and the separately approved coordinator
documentation or lock references. No runtime state exists to roll back.
