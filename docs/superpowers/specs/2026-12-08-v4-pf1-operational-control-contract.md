# V4 PF1.3 operational-control contract

Status: `design_only_unexecuted`

This specification is the static PF1.3 contract for lifecycle control, restore
and post-backup reconciliation, durable recovery, RBAC/actuator safety, health,
and alert delivery. It defines the evidence and denial boundary that later
runtime work must implement; it does not implement or enable any endpoint,
supervisor, database writer, restore command, credential, venue action, Docker
action, deployment, release, or cutover.

## Authority and non-negotiable boundaries

PF1.3 preserves NautilusTrader as the only execution, order, position,
portfolio, and native-risk authority. A manager, API, NUI, or recovery worker
may record a durable desired command and project evidence, but it may not claim
that a venue action occurred without typed evidence from the native owner.

The contract applies these state rules:

- desired and observed state are durable, distinct values;
- `PAUSED` blocks new entries and does not flatten; pause-and-cancel is a
  separate explicit command;
- `STOPPED` and restart are not implicit flatten operations;
- `REDUCING` is the explicit state for open, protected, or uncertain state when
  entries are denied;
- `KILLED` and operator/risk stops remain durable until an authorized recovery
  decision changes them;
- remove/undeploy is an explicit decision and never deletes journal, history,
  audit, or venue evidence.

Restore is an isolated evidence operation. Every writer must be stopped before
the restore copy is opened, checksums and schema compatibility must be
verified, projections must be rebuilt, uncertain commands must be classified,
and every venue delta after the backup boundary must be ingested and tied out.
Restore failure leaves the system `STOPPED` when flat and orderless or
`REDUCING` when open, protected, or uncertain; it never silently resumes
entries.

Recovery is durable across manager restarts and uses compare-and-set,
execution leases, idempotency keys, pre-dispatch intent, bounded retries, and
typed `UNCERTAIN`, `TERMINAL`, and `NO_OP` outcomes. A reconcile-only action
does not mutate the venue. RBAC is enforced server-side with distinct
principals and scopes, HttpOnly sessions, CSRF protection, reauthentication,
two-person controls for sensitive actions, exact immutable container targets,
minimal proxy verbs, and no JavaScript-visible bearer token.

Health and alerts distinguish liveness, readiness, and trading readiness. They
cover complete service/strategy inventory, command/recovery/accounting/data
freshness, backup/disk/rate/authority state, delivery, acknowledgement,
escalation, and delivery failure. No alert or health signal performs unsafe
auto-remediation.

## Machine-readable contract

The JSON below is the single source for the PF1.3 static tests. Every case is a
non-live fixture: `mutates_venue` and `auto_remediation` are false by contract.
Later implementation tasks must add runtime evidence without weakening these
denials or treating this document as a runtime capability claim.

<!-- PF1_OPERATIONAL_CONTROL_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-pf1-operational-control-contract/v1",
  "status": "design_only_unexecuted",
  "authority": {
    "task": "V4-PF1.3",
    "requirements": [
      "ENG-01",
      "STR-01",
      "STR-02",
      "DATA-01",
      "EXCH-01",
      "EXEC-01",
      "POS-01",
      "RISK-01",
      "ACCT-01",
      "ACCT-02",
      "ATTR-01",
      "RECON-01",
      "REC-01",
      "DB-01",
      "API-01",
      "UI-01",
      "INF-01",
      "REL-01",
      "GIT-01",
      "OBS-01",
      "SEC-01",
      "DOC-01",
      "RUST-01",
      "FND-018",
      "FND-019",
      "FND-021",
      "V4-3.3",
      "V4-4.2",
      "V4-6.3",
      "V4-7.1"
    ],
    "authorizes": [
      "static design",
      "offline adversarial fixtures"
    ],
    "does_not_authorize": [
      "endpoint enablement",
      "runtime control enablement",
      "database access",
      "DDL",
      "restore execution",
      "credentials",
      "exchange access",
      "Docker actions",
      "deployment",
      "release",
      "cutover"
    ]
  },
  "effects": {
    "design_only": true,
    "credentials_contacted": false,
    "database_contacted": false,
    "exchange_contacted": false,
    "runtime_controls_enabled": false,
    "venue_mutation": false
  },
  "invariants": [
    "native_execution_and_native_risk_remain_authoritative",
    "durable_desired_state_is_not_observed_success",
    "uncertain_is_not_success_and_is_not_blind_retry",
    "failure_is_fail_closed_for_new_entries",
    "protection_remains_managed_until_flat_or_verifiably_replaced",
    "history_journal_and_audit_evidence_are_append_only",
    "reconcile_only_never_mutates_the_venue"
  ],
  "lifecycle": {
    "state_model": {
      "desired": [
        "STOPPED",
        "PAUSED",
        "RUNNING",
        "REDUCING",
        "KILLED",
        "REMOVED_TOMBSTONE"
      ],
      "observed": [
        "UNKNOWN",
        "STARTING",
        "RUNNING",
        "PAUSED",
        "REDUCING",
        "STOPPED",
        "KILLED",
        "ERROR"
      ]
    },
    "state_semantics": {
      "PAUSED": {
        "new_entries": "DENY",
        "flatten": false,
        "pause_and_cancel": "EXPLICIT_ONLY"
      },
      "STOPPED": {
        "new_entries": "DENY",
        "flatten": false,
        "restart_policy": "MUST_NOT_RESURRECT_AFTER_DURABLE_STOP"
      },
      "REDUCING": {
        "new_entries": "DENY",
        "flatten": "EXPLICIT_REDUCING_OR_FORCE_EXIT_ONLY",
        "protection": "MANAGED_UNTIL_FLAT_OR_REPLACED"
      },
      "KILLED": {
        "new_entries": "DENY",
        "resume": "EXPLICIT_AUTHORIZED_RECOVERY_ONLY"
      }
    },
    "controls": {
      "desired_state_durable": true,
      "observed_state_durable": true,
      "observed_state_is_evidence_projection": true,
      "command_outcomes_truthful": true,
      "offline_start_owner": "supervisor",
      "manager_direct_start": false,
      "stop_survives_restart_policy": true,
      "pause_persistence_failure": "FAILURE",
      "resume_requires_fresh_gate_check": true,
      "restart_reconciles_before_entries": true,
      "reconcile_requires_real_evidence": true,
      "force_exit_reports_actual_outcome": true
    },
    "remove": {
      "explicit_decision_required": true,
      "tombstone_only_when": [
        "STOPPED",
        "ORDERLESS",
        "POSITIONLESS",
        "PROTECTION_FREE",
        "NO_UNCERTAIN_COMMANDS"
      ],
      "implicit_flatten": false,
      "history_deletion": false,
      "undeploy_is_configuration_only": true,
      "preserve_history": ["journal", "state", "logs", "audit", "configuration"]
    },
    "cases": [
      {
        "id": "lifecycle.durable_desired_observed",
        "trigger": "manager_restart_occurs_with_a_durable_desired_state_and_an_observed_projection",
        "required_evidence": ["durable_desired_state", "observed_state_version", "reconciliation_receipt"],
        "outcome": "DESIRED_STATE_PRESERVED_AND_OBSERVED_RECONCILED",
        "input": {"trigger": "manager_restart_occurs_with_a_durable_desired_state_and_an_observed_projection"},
        "expected": {"entry_admission": "DENY", "outcome": "DESIRED_STATE_PRESERVED_AND_OBSERVED_RECONCILED"},
        "must_not": ["dispatch_new_entry", "auto_resume"],
        "requirements": ["STR-02", "REC-01", "OBS-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.truthful_command_outcome",
        "trigger": "a_lifecycle_command_has_no_native_outcome_or_only_an_accepted_intent",
        "required_evidence": ["command_receipt", "typed_native_outcome_or_pending_state"],
        "outcome": "NO_FALSE_SUCCESS_ACK",
        "input": {"trigger": "a_lifecycle_command_has_no_native_outcome_or_only_an_accepted_intent"},
        "expected": {"entry_admission": "DENY", "outcome": "NO_FALSE_SUCCESS_ACK"},
        "must_not": ["dispatch_new_entry", "auto_resume"],
        "requirements": ["STR-02", "API-01", "REC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.offline_start.supervisor_owned",
        "trigger": "start_is_requested_while_the_strategy_process_is_offline",
        "required_evidence": ["durable_start_intent", "supervisor_claim", "startup_attestation"],
        "outcome": "DENY_MANAGER_DIRECT_START_UNTIL_SUPERVISOR_OWNS_IT",
        "input": {"trigger": "start_is_requested_while_the_strategy_process_is_offline"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_MANAGER_DIRECT_START_UNTIL_SUPERVISOR_OWNS_IT"},
        "must_not": ["dispatch_new_entry", "auto_resume", "manager_direct_start"],
        "requirements": ["STR-02", "REC-01", "INF-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.stop.restart_policy_fenced",
        "trigger": "stop_is_durable_while_a_process_restart_policy_would_otherwise_resurrect_it",
        "required_evidence": ["durable_stop", "restart_policy_fence", "process_absence_or_stopped_attestation"],
        "outcome": "STOPPED_REMAINS_STOPPED",
        "input": {"trigger": "stop_is_durable_while_a_process_restart_policy_would_otherwise_resurrect_it"},
        "expected": {"entry_admission": "DENY", "outcome": "STOPPED_REMAINS_STOPPED"},
        "must_not": ["dispatch_new_entry", "auto_resume", "restart_resurrection"],
        "requirements": ["STR-02", "REC-01", "INF-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.pause.persistence_failure",
        "trigger": "pause_persistence_fails_before_a_pause_acknowledgement",
        "required_evidence": ["persistence_failure", "no_pause_acknowledgement"],
        "outcome": "FAILURE_AND_ENTRIES_DENIED_UNTIL_STATE_IS_KNOWN",
        "input": {"trigger": "pause_persistence_fails_before_a_pause_acknowledgement"},
        "expected": {"entry_admission": "DENY", "outcome": "FAILURE_AND_ENTRIES_DENIED_UNTIL_STATE_IS_KNOWN"},
        "must_not": ["dispatch_new_entry", "auto_resume", "false_success"],
        "requirements": ["STR-02", "API-01", "REC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.resume.rechecks_gates",
        "trigger": "resume_is_requested_after_a_pause_or_stop",
        "required_evidence": ["fresh_authority", "fresh_reconciliation", "fresh_risk", "fresh_accounting", "desired_state_cas"],
        "outcome": "DENY_RESUME_UNTIL_ALL_GATES_PASS",
        "input": {"trigger": "resume_is_requested_after_a_pause_or_stop"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_RESUME_UNTIL_ALL_GATES_PASS"},
        "must_not": ["dispatch_new_entry", "auto_resume", "stale_gate_reuse"],
        "requirements": ["STR-02", "EXEC-01", "RISK-01", "ACCT-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.restart.reconcile_before_entries",
        "trigger": "a_strategy_process_restarts_with_prior_orders_positions_or_protection",
        "required_evidence": ["startup_attestation", "complete_reconciliation", "uncertainty_classification"],
        "outcome": "NO_NEW_ENTRY_BEFORE_RECONCILIATION",
        "input": {"trigger": "a_strategy_process_restarts_with_prior_orders_positions_or_protection"},
        "expected": {"entry_admission": "DENY", "outcome": "NO_NEW_ENTRY_BEFORE_RECONCILIATION"},
        "must_not": ["dispatch_new_entry", "auto_resume", "skip_reconciliation"],
        "requirements": ["STR-02", "EXEC-01", "POS-01", "RECON-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.reconcile.real_evidence",
        "trigger": "reconcile_is_requested_without_a_fresh_venue_or_native_state_observation",
        "required_evidence": ["venue_snapshot_or_native_query", "journal_cursor", "orders_positions_protection_tieout"],
        "outcome": "ACKNOWLEDGEMENT_ONLY_IS_NOT_RECONCILIATION",
        "input": {"trigger": "reconcile_is_requested_without_a_fresh_venue_or_native_state_observation"},
        "expected": {"entry_admission": "DENY", "outcome": "ACKNOWLEDGEMENT_ONLY_IS_NOT_RECONCILIATION"},
        "must_not": ["dispatch_new_entry", "auto_resume", "ack_without_evidence"],
        "requirements": ["RECON-01", "REC-01", "OBS-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.force_exit.actual_outcome",
        "trigger": "force_exit_is_requested_and_the_native_result_is_pending_failed_partial_or_complete",
        "required_evidence": ["native_force_exit_result", "remaining_positions_orders_protection", "typed_command_receipt"],
        "outcome": "REPORT_ACTUAL_OUTCOME_AND_REMAIN_REDUCING_WHEN_NOT_FLAT",
        "input": {"trigger": "force_exit_is_requested_and_the_native_result_is_pending_failed_partial_or_complete"},
        "expected": {"entry_admission": "DENY", "outcome": "REPORT_ACTUAL_OUTCOME_AND_REMAIN_REDUCING_WHEN_NOT_FLAT"},
        "must_not": ["dispatch_new_entry", "auto_resume", "claim_flat_when_open"],
        "requirements": ["REC-01", "POS-01", "EXEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "lifecycle.remove.explicit_tombstone_only",
        "trigger": "remove_or_undeploy_is_requested_for_a_strategy_with_any_open_or_uncertain_state",
        "required_evidence": ["explicit_remove_decision", "stopped", "orderless", "positionless", "protection_free", "no_uncertain_commands"],
        "outcome": "DENY_TOMBSTONE_AND_NEVER_IMPLICITLY_FLATTEN_OR_DELETE_HISTORY",
        "input": {"trigger": "remove_or_undeploy_is_requested_for_a_strategy_with_any_open_or_uncertain_state"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_TOMBSTONE_AND_NEVER_IMPLICITLY_FLATTEN_OR_DELETE_HISTORY"},
        "must_not": ["dispatch_new_entry", "auto_resume", "implicit_flatten", "history_deletion"],
        "requirements": ["STR-02", "REC-01", "DOC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      }
    ]
  },
  "restore_reconciliation": {
    "controls": {
      "stop_every_writer": true,
      "isolated_restore": true,
      "checksum_and_schema_verification": true,
      "projection_rebuild": true,
      "uncertain_command_detection": true,
      "post_backup_venue_delta_ingestion": true,
      "post_backup_venue_delta_tieout": true,
      "preserve_states": ["PAUSED", "KILLED"],
      "failure_states": ["STOPPED", "REDUCING"],
      "entry_admission_on_failure": "DENY",
      "writers": [
        "manager",
        "supervisor",
        "strategy",
        "recovery_worker",
        "ingestion",
        "accounting_coordinator_futures",
        "accounting_coordinator_spot",
        "backup_scheduler"
      ],
      "venue_delta_components": [
        "orders",
        "fills",
        "fees",
        "funding",
        "cashflows",
        "assets",
        "wallets"
      ]
    },
    "cases": [
      {
        "id": "restore.stop_every_writer",
        "trigger": "restore_is_started_while_any_manager_supervisor_strategy_recovery_ingestion_accounting_coordinator_or_backup_scheduler_writer_is_active",
        "required_evidence": ["writer_inventory", "every_writer_stopped", "accounting_writers_stopped", "backup_scheduler_stopped", "isolated_restore_lock"],
        "outcome": "RESTORE_BLOCKED_UNTIL_EVERY_WRITER_IS_STOPPED",
        "input": {"trigger": "restore_is_started_while_any_manager_supervisor_strategy_recovery_ingestion_accounting_coordinator_or_backup_scheduler_writer_is_active"},
        "expected": {"entry_admission": "DENY", "outcome": "RESTORE_BLOCKED_UNTIL_EVERY_WRITER_IS_STOPPED"},
        "must_not": ["dispatch_new_entry", "auto_resume", "restore_with_active_writer"],
        "requirements": ["REC-01", "DB-01", "INF-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "restore.isolated_copy",
        "trigger": "backup_copy_is_opened_for_restore",
        "required_evidence": ["isolated_restore_target", "source_immutable", "restore_attempt_id"],
        "outcome": "RESTORE_ONLY_IN_ISOLATED_TARGET",
        "input": {"trigger": "backup_copy_is_opened_for_restore"},
        "expected": {"entry_admission": "DENY", "outcome": "RESTORE_ONLY_IN_ISOLATED_TARGET"},
        "must_not": ["dispatch_new_entry", "auto_resume", "overwrite_source_backup"],
        "requirements": ["REC-01", "DB-01", "SEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "restore.checksum_and_schema",
        "trigger": "restore_artifact_or_schema_identity_does_not_match_the_declared_backup",
        "required_evidence": ["backup_checksum", "schema_revision", "migration_compatibility"],
        "outcome": "RESTORE_REJECTED_BEFORE_PROJECTION_REBUILD",
        "input": {"trigger": "restore_artifact_or_schema_identity_does_not_match_the_declared_backup"},
        "expected": {"entry_admission": "DENY", "outcome": "RESTORE_REJECTED_BEFORE_PROJECTION_REBUILD"},
        "must_not": ["dispatch_new_entry", "auto_resume", "accept_checksum_mismatch"],
        "requirements": ["DB-01", "REC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "restore.rebuild_projections",
        "trigger": "restore_source_is_verified_but_projections_are_not_rebuilt_and_checked",
        "required_evidence": ["projection_rebuild_receipt", "row_or_event_counts", "checksum_or_tieout"],
        "outcome": "RESTORE_NOT_READY_FOR_ENTRIES",
        "input": {"trigger": "restore_source_is_verified_but_projections_are_not_rebuilt_and_checked"},
        "expected": {"entry_admission": "DENY", "outcome": "RESTORE_NOT_READY_FOR_ENTRIES"},
        "must_not": ["dispatch_new_entry", "auto_resume", "serve_unrebuilt_projection"],
        "requirements": ["DB-01", "API-01", "REC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "restore.detect_uncertain_commands",
        "trigger": "restored_journal_contains_a_command_without_a_terminal_native_outcome",
        "required_evidence": ["command_intent", "dispatch_receipt", "uncertain_classification"],
        "outcome": "UNCERTAIN_COMMAND_REQUIRES_RECONCILIATION",
        "input": {"trigger": "restored_journal_contains_a_command_without_a_terminal_native_outcome"},
        "expected": {"entry_admission": "DENY", "outcome": "UNCERTAIN_COMMAND_REQUIRES_RECONCILIATION"},
        "must_not": ["dispatch_new_entry", "auto_resume", "blind_retry"],
        "requirements": ["REC-01", "EXEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "restore.post_backup_venue_delta_tieout",
        "trigger": "venue_activity_exists_after_the_backup_boundary",
        "required_evidence": ["backup_boundary", "complete_venue_delta", "journal_ingestion", "tieout"],
        "outcome": "RESTORE_NOT_READY_UNTIL_POST_BACKUP_DELTA_TIES_OUT",
        "input": {"trigger": "venue_activity_exists_after_the_backup_boundary"},
        "expected": {"entry_admission": "DENY", "outcome": "RESTORE_NOT_READY_UNTIL_POST_BACKUP_DELTA_TIES_OUT"},
        "must_not": ["dispatch_new_entry", "auto_resume", "discard_post_backup_delta"],
        "requirements": ["REC-01", "ACCT-01", "RECON-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "restore.preserve_paused_killed",
        "trigger": "the_backup_contains_durable_paused_or_killed_operator_state",
        "required_evidence": ["durable_lifecycle_state", "state_hash_or_version"],
        "outcome": "PAUSED_OR_KILLED_STATE_IS_PRESERVED",
        "input": {"trigger": "the_backup_contains_durable_paused_or_killed_operator_state"},
        "expected": {"entry_admission": "DENY", "outcome": "PAUSED_OR_KILLED_STATE_IS_PRESERVED"},
        "must_not": ["dispatch_new_entry", "auto_resume", "clear_operator_stop"],
        "requirements": ["STR-02", "REC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "restore.failure_stays_stopped_or_reducing",
        "trigger": "restore_checksum_projection_delta_or_reconciliation_evidence_fails",
        "required_evidence": ["failure_reason", "open_state_classification", "entry_admission_denial"],
        "outcome": "STOPPED_WHEN_FLAT_OR_REDUCING_WHEN_OPEN_PROTECTED_OR_UNCERTAIN",
        "input": {"trigger": "restore_checksum_projection_delta_or_reconciliation_evidence_fails"},
        "expected": {"entry_admission": "DENY", "outcome": "STOPPED_WHEN_FLAT_OR_REDUCING_WHEN_OPEN_PROTECTED_OR_UNCERTAIN"},
        "must_not": ["dispatch_new_entry", "auto_resume", "resume_after_restore_failure"],
        "requirements": ["REC-01", "EXEC-01", "POS-01"],
        "mutates_venue": false,
        "auto_remediation": false
      }
    ]
  },
  "recovery": {
    "controls": {
      "durable_across_manager_restart": true,
      "compare_and_set": true,
      "lease_fencing": true,
      "idempotency": true,
      "pre_dispatch_intent": true,
      "bounded_retries": true,
      "typed_outcomes": ["UNCERTAIN", "TERMINAL", "NO_OP"],
      "reconcile_only_mutates_venue": false,
      "durable_states": [
        "QUEUED",
        "CLAIMED",
        "INTENT_RECORDED",
        "DISPATCHED",
        "UNCERTAIN",
        "TERMINAL",
        "NO_OP"
      ],
      "retry_policy": {
        "finite_budget_required": true,
        "budget_durable": true,
        "uncertain_requires_reconciliation_before_retry": true
      }
    },
    "cases": [
      {
        "id": "recovery.manager_restart_durable",
        "trigger": "manager_restarts_after_a_recovery_operation_is_accepted",
        "required_evidence": ["durable_operation", "owner_lease", "resume_or_terminal_receipt"],
        "outcome": "OPERATION_REAPPEARS_WITHOUT_DUPLICATE_DISPATCH",
        "input": {"trigger": "manager_restarts_after_a_recovery_operation_is_accepted"},
        "expected": {"entry_admission": "DENY", "outcome": "OPERATION_REAPPEARS_WITHOUT_DUPLICATE_DISPATCH"},
        "must_not": ["dispatch_new_entry", "auto_resume", "duplicate_dispatch"],
        "requirements": ["REC-01", "API-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "recovery.cas_lease_idempotency",
        "trigger": "two_workers_claim_the_same_recovery_operation_or_idempotency_key",
        "required_evidence": ["expected_version", "lease_generation", "idempotency_key"],
        "outcome": "ONE_CLAIM_WINS_AND_STALE_CLAIM_IS_DENIED",
        "input": {"trigger": "two_workers_claim_the_same_recovery_operation_or_idempotency_key"},
        "expected": {"entry_admission": "DENY", "outcome": "ONE_CLAIM_WINS_AND_STALE_CLAIM_IS_DENIED"},
        "must_not": ["dispatch_new_entry", "auto_resume", "write_after_cas_mismatch"],
        "requirements": ["REC-01", "EXEC-01", "SEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "recovery.pre_dispatch_intent",
        "trigger": "a_recovery_dispatcher_crashes_before_the_native_command_receipt_is_known",
        "required_evidence": ["pre_dispatch_intent", "dispatch_attempt", "uncertain_classification"],
        "outcome": "RECONCILE_BEFORE_ANY_RETRY",
        "input": {"trigger": "a_recovery_dispatcher_crashes_before_the_native_command_receipt_is_known"},
        "expected": {"entry_admission": "DENY", "outcome": "RECONCILE_BEFORE_ANY_RETRY"},
        "must_not": ["dispatch_new_entry", "auto_resume", "blind_retry"],
        "requirements": ["REC-01", "EXEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "recovery.bounded_retry",
        "trigger": "a_retryable_recovery_failure_repeats",
        "required_evidence": ["retry_budget", "backoff_record", "terminal_transition"],
        "outcome": "RETRIES_STOP_AT_DECLARED_BOUND",
        "input": {"trigger": "a_retryable_recovery_failure_repeats"},
        "expected": {"entry_admission": "DENY", "outcome": "RETRIES_STOP_AT_DECLARED_BOUND"},
        "must_not": ["dispatch_new_entry", "auto_resume", "unbounded_retry"],
        "requirements": ["REC-01", "OBS-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "recovery.typed_uncertain_terminal_noop",
        "trigger": "a_recovery_operation_has_uncertain_terminal_or_no_op_native_evidence",
        "required_evidence": ["native_observation", "typed_outcome", "operator_receipt"],
        "outcome": "UNCERTAIN_TERMINAL_AND_NO_OP_REMAIN_DISTINCT",
        "input": {"trigger": "a_recovery_operation_has_uncertain_terminal_or_no_op_native_evidence"},
        "expected": {"entry_admission": "DENY", "outcome": "UNCERTAIN_TERMINAL_AND_NO_OP_REMAIN_DISTINCT"},
        "must_not": ["dispatch_new_entry", "auto_resume", "collapse_typed_outcomes"],
        "requirements": ["REC-01", "EXEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "recovery.reconcile_only_no_venue_mutation",
        "trigger": "a_reconcile_only operation is requested",
        "required_evidence": ["read_only_operation_type", "observation_receipt"],
        "outcome": "RECONCILIATION_OBSERVES_AND_NEVER_MUTATES_VENUE",
        "input": {"trigger": "a_reconcile_only operation is requested"},
        "expected": {"entry_admission": "DENY", "outcome": "RECONCILIATION_OBSERVES_AND_NEVER_MUTATES_VENUE"},
        "must_not": ["dispatch_new_entry", "auto_resume", "mutate_venue"],
        "requirements": ["REC-01", "RECON-01"],
        "mutates_venue": false,
        "auto_remediation": false
      }
    ]
  },
  "rbac": {
    "controls": {
      "distinct_principals": true,
      "distinct_scopes": true,
      "server_side_enforcement": true,
      "session_httponly": true,
      "csrf_protection": true,
      "reauthentication_for_sensitive_actions": true,
      "two_person_controls": true,
      "immutable_container_target": true,
      "arbitrary_name_stop": "DENY",
      "proxy_verbs": ["GET", "HEAD"],
      "js_visible_token": false,
      "tls_required": true,
      "session_rotation": "on_auth_and_privilege_change",
      "scope_binding_fields": [
        "principal",
        "account_uid",
        "strategy_id",
        "project_id",
        "container_id",
        "image_digest",
        "labels"
      ]
    },
    "two_person_actions": [
      "authority_transfer",
      "restore",
      "remove_or_undeploy",
      "force_exit_or_flatten",
      "credential_rotation"
    ],
    "role_scope_action_matrix": [
      {
        "principal": "viewer",
        "scope": "declared_read_scope",
        "actions": ["GET", "HEAD"]
      },
      {
        "principal": "operator",
        "scope": "assigned_strategy_scope",
        "actions": ["pause", "resume", "reduce"]
      },
      {
        "principal": "recovery_operator",
        "scope": "assigned_recovery_scope",
        "actions": ["reconcile", "restore_prepare"]
      },
      {
        "principal": "authority_operator",
        "scope": "assigned_authority_scope",
        "actions": ["authority_transfer"]
      },
      {
        "principal": "restore_operator",
        "scope": "assigned_restore_scope",
        "actions": ["restore"]
      },
      {
        "principal": "incident_operator",
        "scope": "assigned_strategy_scope",
        "actions": ["remove_or_undeploy", "force_exit_or_flatten"]
      },
      {
        "principal": "credential_admin",
        "scope": "assigned_account_scope",
        "actions": ["credential_rotation"]
      },
      {
        "principal": "approver",
        "scope": "separate_approval_scope",
        "actions": ["approve_two_person_action"]
      }
    ],
    "deny_matrix": [
      {"condition": "arbitrary_container_name", "outcome": "DENY"},
      {"condition": "client_only_claim", "outcome": "DENY"},
      {"condition": "missing_httponly_csrf_reauth", "outcome": "DENY"}
    ],
    "cases": [
      {
        "id": "rbac.distinct_principals_and_scopes",
        "trigger": "a_principal_requests_an_action_outside_its_declared_scope",
        "required_evidence": ["principal_identity", "scope_match", "server_decision"],
        "outcome": "DENY_SCOPE_MISMATCH",
        "input": {"trigger": "a_principal_requests_an_action_outside_its_declared_scope"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_SCOPE_MISMATCH"},
        "must_not": ["dispatch_new_entry", "auto_resume", "client_only_authorization"],
        "requirements": ["SEC-01", "API-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "rbac.server_side_enforcement",
        "trigger": "a_client_sends_a_mutating_request_without_a_server_authorized_decision",
        "required_evidence": ["server_policy_evaluation", "authorization_receipt"],
        "outcome": "DENY_CLIENT_ONLY_AUTHORIZATION",
        "input": {"trigger": "a_client_sends_a_mutating_request_without_a_server_authorized_decision"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_CLIENT_ONLY_AUTHORIZATION"},
        "must_not": ["dispatch_new_entry", "auto_resume", "client_only_authorization"],
        "requirements": ["SEC-01", "API-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "rbac.httponly_csrf_reauth",
        "trigger": "a_sensitive_request_lacks_an_httponly_session_csrf_proof_or_recent_reauthentication",
        "required_evidence": ["session_flags", "csrf_check", "reauthentication_time"],
        "outcome": "DENY_SESSION_OR_CSRF_OR_REAUTH_FAILURE",
        "input": {"trigger": "a_sensitive_request_lacks_an_httponly_session_csrf_proof_or_recent_reauthentication"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_SESSION_OR_CSRF_OR_REAUTH_FAILURE"},
        "must_not": ["dispatch_new_entry", "auto_resume", "bypass_session_controls"],
        "requirements": ["SEC-01", "API-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "rbac.two_person_controls",
        "trigger": "a_control_requiring_two_people_has_only_one_approval",
        "required_evidence": ["distinct_approvers", "independent_approval_records"],
        "outcome": "DENY_INCOMPLETE_TWO_PERSON_APPROVAL",
        "input": {"trigger": "a_control_requiring_two_people_has_only_one_approval"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_INCOMPLETE_TWO_PERSON_APPROVAL"},
        "must_not": ["dispatch_new_entry", "auto_resume", "single_person_approval"],
        "requirements": ["SEC-01", "API-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "rbac.immutable_container_target",
        "trigger": "a_container_action_target_does_not_match_the_immutable_bound_identity",
        "required_evidence": ["container_id", "image_digest", "labels", "scope_binding"],
        "outcome": "DENY_TARGET_MISMATCH",
        "input": {"trigger": "a_container_action_target_does_not_match_the_immutable_bound_identity"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_TARGET_MISMATCH"},
        "must_not": ["dispatch_new_entry", "auto_resume", "mutable_target_fallback"],
        "requirements": ["SEC-01", "INF-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "rbac.arbitrary_name_stop_denied",
        "trigger": "a_request_names_an_arbitrary_container_or_process_for_stop",
        "required_evidence": ["immutable_target_lookup", "scope_binding"],
        "outcome": "DENY_ARBITRARY_NAME_TARGET",
        "input": {"trigger": "a_request_names_an_arbitrary_container_or_process_for_stop"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_ARBITRARY_NAME_TARGET"},
        "must_not": ["dispatch_new_entry", "auto_resume", "arbitrary_name_stop"],
        "requirements": ["SEC-01", "INF-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "rbac.proxy_verbs_minimized",
        "trigger": "a_proxy_request_uses_a_verb_outside_the_declared_read_only_set",
        "required_evidence": ["proxy_verb_policy", "request_verb"],
        "outcome": "DENY_UNAPPROVED_PROXY_VERB",
        "input": {"trigger": "a_proxy_request_uses_a_verb_outside_the_declared_read_only_set"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_UNAPPROVED_PROXY_VERB"},
        "must_not": ["dispatch_new_entry", "auto_resume", "mutating_proxy_verb"],
        "requirements": ["SEC-01", "INF-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "rbac.no_js_visible_token",
        "trigger": "a_response_or_browser_storage_would_expose_a_bearer_token_to_javascript",
        "required_evidence": ["response_headers", "cookie_flags", "browser_storage_inventory"],
        "outcome": "DENY_TOKEN_EXPOSURE",
        "input": {"trigger": "a_response_or_browser_storage_would_expose_a_bearer_token_to_javascript"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_TOKEN_EXPOSURE"},
        "must_not": ["dispatch_new_entry", "auto_resume", "js_visible_token"],
        "requirements": ["SEC-01", "API-01"],
        "mutates_venue": false,
        "auto_remediation": false
      }
    ]
  },
  "health": {
    "controls": {
      "probes": ["liveness", "readiness", "trading_readiness"],
      "complete_service_inventory": true,
      "complete_strategy_inventory": true,
      "freshness_dimensions": ["command", "recovery", "accounting", "market_data"],
      "operational_dimensions": ["backup", "disk", "rate", "authority"],
      "activation_requires_trading_readiness": true,
      "unsafe_auto_remediation": false,
      "freshness_requirements": {
        "command": "declared_per_control_plane",
        "recovery": "declared_per_control_plane",
        "accounting": "declared_per_accounting_epoch",
        "market_data": "declared_per_consumer_cadence",
        "unknown_is_not_fresh": true
      },
      "freshness_thresholds_seconds": {
        "command": 30,
        "recovery": 30,
        "accounting": 30,
        "market_data": 60
      },
      "operational_requirements": {
        "backup_age": "declared_restore_window",
        "disk_headroom": "declared_capacity_threshold",
        "rate_budget": "declared_venue_budget",
        "authority_lease": "current_unexpired_generation"
      },
      "operational_thresholds": {
        "backup_max_age_seconds": 86400,
        "disk_headroom_percent": 30,
        "rate_budget_fraction": 1.0,
        "authority_lease_max_age_seconds": 30
      },
      "thresholds_are_design_targets": true
    },
    "cases": [
      {
        "id": "health.separate_liveness_readiness_trading_readiness",
        "trigger": "a_service_is_alive_but_not_ready_or_not_trading_ready",
        "required_evidence": ["three_distinct_probe_results", "failure_reason"],
        "outcome": "DO_NOT_COLLAPSE_PROBE_STATES",
        "input": {"trigger": "a_service_is_alive_but_not_ready_or_not_trading_ready"},
        "expected": {"entry_admission": "DENY", "outcome": "DO_NOT_COLLAPSE_PROBE_STATES"},
        "must_not": ["dispatch_new_entry", "auto_resume", "collapse_probe_states"],
        "requirements": ["OBS-01", "API-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "health.complete_services_and_strategies",
        "trigger": "a_health_snapshot_omits_a_service_or_strategy",
        "required_evidence": ["declared_inventory", "observed_inventory", "complete_snapshot"],
        "outcome": "HEALTH_SNAPSHOT_IS_INCOMPLETE",
        "input": {"trigger": "a_health_snapshot_omits_a_service_or_strategy"},
        "expected": {"entry_admission": "DENY", "outcome": "HEALTH_SNAPSHOT_IS_INCOMPLETE"},
        "must_not": ["dispatch_new_entry", "auto_resume", "report_complete_inventory"],
        "requirements": ["OBS-01", "INF-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "health.command_recovery_accounting_data_freshness",
        "trigger": "one_operational_freshness_dimension_is_stale_or_unknown",
        "required_evidence": ["command_age", "recovery_age", "accounting_age", "market_data_age"],
        "outcome": "TRADING_READINESS_DENIED_WITH_DIMENSION_REASON",
        "input": {"trigger": "one_operational_freshness_dimension_is_stale_or_unknown"},
        "expected": {"entry_admission": "DENY", "outcome": "TRADING_READINESS_DENIED_WITH_DIMENSION_REASON"},
        "must_not": ["dispatch_new_entry", "auto_resume", "treat_unknown_as_fresh"],
        "requirements": ["OBS-01", "DATA-01", "ACCT-01", "REC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "health.backup_disk_rate_authority_state",
        "trigger": "backup_disk_rate_limit_or_execution_authority_state_is_stale_or_unknown",
        "required_evidence": ["backup_status", "disk_status", "rate_status", "authority_status"],
        "outcome": "TRADING_READINESS_DENIED_UNTIL_OPERATIONAL_STATE_IS_KNOWN",
        "input": {"trigger": "backup_disk_rate_limit_or_execution_authority_state_is_stale_or_unknown"},
        "expected": {"entry_admission": "DENY", "outcome": "TRADING_READINESS_DENIED_UNTIL_OPERATIONAL_STATE_IS_KNOWN"},
        "must_not": ["dispatch_new_entry", "auto_resume", "ignore_operational_unknowns"],
        "requirements": ["OBS-01", "INF-01", "EXEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "health.no_unsafe_auto_remediation",
        "trigger": "a_health_failure_would_invite_an_automatic_mutating_repair",
        "required_evidence": ["failure_signal", "operator_decision_boundary"],
        "outcome": "REPORT_AND_ESCALATE_WITHOUT_UNSAFE_AUTO_REMEDIATION",
        "input": {"trigger": "a_health_failure_would_invite_an_automatic_mutating_repair"},
        "expected": {"entry_admission": "DENY", "outcome": "REPORT_AND_ESCALATE_WITHOUT_UNSAFE_AUTO_REMEDIATION"},
        "must_not": ["dispatch_new_entry", "auto_resume", "automatic_mutating_repair"],
        "requirements": ["OBS-01", "SEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      }
    ]
  },
  "alerts": {
    "controls": {
      "delivery_required": true,
      "acknowledgement_required": true,
      "escalation_required": true,
      "delivery_failure_blocks_activation": true,
      "unsafe_auto_remediation": false,
      "delivery_channels": ["declared_primary", "declared_escalation"],
      "acknowledgement_window": "declared_per_severity",
      "escalation_window": "declared_per_severity",
      "delivery_receipt_durable": true,
      "timing_targets_seconds": {
        "critical": {
          "delivery": 300,
          "acknowledgement": 900,
          "escalation": 900,
          "resolution": 3600
        },
        "high": {
          "delivery": 900,
          "acknowledgement": 1800,
          "escalation": 1800,
          "resolution": 7200
        },
        "normal": {
          "delivery": 3600,
          "acknowledgement": 14400,
          "escalation": 14400,
          "resolution": 86400
        }
      },
      "timing_targets_are_design_targets": true
    },
    "cases": [
      {
        "id": "alerts.delivery",
        "trigger": "a_declared_alert_is_raised",
        "required_evidence": ["alert_id", "delivery_attempt", "delivery_result"],
        "outcome": "DELIVERY_RESULT_IS_DURABLE_AND_VISIBLE",
        "input": {"trigger": "a_declared_alert_is_raised"},
        "expected": {"entry_admission": "DENY", "outcome": "DELIVERY_RESULT_IS_DURABLE_AND_VISIBLE"},
        "must_not": ["dispatch_new_entry", "auto_resume", "discard_delivery_result"],
        "requirements": ["OBS-01", "API-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "alerts.acknowledgement",
        "trigger": "a_critical_alert_acknowledgement_is_missing_or_outside_its_declared_window",
        "required_evidence": ["alert_id", "acknowledgement_status", "acknowledgement_deadline"],
        "outcome": "ALERT_REMAINS_UNACKNOWLEDGED",
        "input": {"trigger": "a_critical_alert_acknowledgement_is_missing_or_outside_its_declared_window"},
        "expected": {"entry_admission": "DENY", "outcome": "ALERT_REMAINS_UNACKNOWLEDGED"},
        "must_not": ["dispatch_new_entry", "auto_resume", "assume_acknowledgement"],
        "requirements": ["OBS-01", "SEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "alerts.escalation",
        "trigger": "an_alert_exceeds_its_acknowledgement_or_resolution_window",
        "required_evidence": ["escalation_policy", "escalation_attempt", "recipient_result"],
        "outcome": "ESCALATE_TO_THE_NEXT_DECLARED_RECIPIENT",
        "input": {"trigger": "an_alert_exceeds_its_acknowledgement_or_resolution_window"},
        "expected": {"entry_admission": "DENY", "outcome": "ESCALATE_TO_THE_NEXT_DECLARED_RECIPIENT"},
        "must_not": ["dispatch_new_entry", "auto_resume", "silent_alert_expiry"],
        "requirements": ["OBS-01"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "alerts.delivery_failure_blocks_activation",
        "trigger": "critical_alert_delivery_is_unavailable_or_unverified",
        "required_evidence": ["delivery_failure", "trading_readiness_decision"],
        "outcome": "DENY_ACTIVATION_WHEN_REQUIRED_ALERT_DELIVERY_IS_UNVERIFIED",
        "input": {"trigger": "critical_alert_delivery_is_unavailable_or_unverified"},
        "expected": {"entry_admission": "DENY", "outcome": "DENY_ACTIVATION_WHEN_REQUIRED_ALERT_DELIVERY_IS_UNVERIFIED"},
        "must_not": ["dispatch_new_entry", "auto_resume", "activate_without_alert_delivery"],
        "requirements": ["OBS-01", "STR-02"],
        "mutates_venue": false,
        "auto_remediation": false
      },
      {
        "id": "alerts.no_unsafe_auto_remediation",
        "trigger": "an_alert_handler_could_flatten_restart_or_change_authority_automatically",
        "required_evidence": ["alert_handler_policy", "operator_approval_boundary"],
        "outcome": "ALERTS_NEVER_PERFORM_UNSAFE_AUTO_REMEDIATION",
        "input": {"trigger": "an_alert_handler_could_flatten_restart_or_change_authority_automatically"},
        "expected": {"entry_admission": "DENY", "outcome": "ALERTS_NEVER_PERFORM_UNSAFE_AUTO_REMEDIATION"},
        "must_not": ["dispatch_new_entry", "auto_resume", "unsafe_auto_remediation"],
        "requirements": ["OBS-01", "SEC-01"],
        "mutates_venue": false,
        "auto_remediation": false
      }
    ]
  }
}
```
<!-- PF1_OPERATIONAL_CONTROL_CONTRACT_V1_END -->

## Acceptance and rollback

Acceptance is limited to the five PF1.3 static tests, the repository governance
and documentation gates, exact fleet-lock hashes, independent adversarial
review, and exact-head-SHA CI. This acceptance does not claim that any current
V3 manager, supervisor, restore script, RBAC path, health monitor, or alert
delivery path already satisfies the contract.

The health freshness/operational thresholds and alert timing values are
design targets carried for deterministic future qualification; they are not
measured production SLOs and do not enable automated remediation or venue
mutation.

The rollback is deletion/reversion of this specification and its five static
tests, plus the approved CI, README, fleet-lock, and coordinator closeout
receipts. No runtime state, database state, credential, lease, or venue state
exists to roll back from PF1.3.
