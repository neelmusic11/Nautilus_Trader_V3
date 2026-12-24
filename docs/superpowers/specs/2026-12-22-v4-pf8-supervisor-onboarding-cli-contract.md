# NT V4 PF8.1 Supervisor, Onboarding and CLI Contract

**Status:** implemented-candidate for the PF8.1 correction. The prior static
receipt covers the original contract only. No runtime effects are authorized.

## Purpose and authority

PF8.1 defines the evidence boundary for a future generic supervisor,
onboarding manifest, and converged CLI/API surface. The contract is evaluated
against already-observed synthetic evidence. It does not start or stop a
process, contact a manager, read credentials, access a database, dispatch a
command, submit a venue order, or enable a deployment.

NautilusTrader remains the sole execution, order, position, portfolio, and
native-risk authority. This contract only validates admission evidence and
truthful control outcomes around that authority.

<!-- NT_V4_PF81_SUPERVISOR_ONBOARDING_CLI_CONTRACT_V1_BEGIN -->
```json
{
  "contract": "V4-PF8.1",
  "schema_version": "nt-v4-pf8-supervisor-onboarding-cli-contract/v1",
  "status": "implementation_candidate_non_live",
  "authority": {
    "requirements": ["STR-01", "STR-02", "DATA-01", "API-01", "SEC-01", "FND-010", "FND-011", "FND-015", "FND-018", "FND-021", "V4-3.3", "V4-5.3", "V4-6.3"],
    "authorizes": ["static contract evaluation", "offline synthetic fixtures", "disabled deployment evidence"],
    "does_not_authorize": ["credentials", "database access", "DDL", "process control", "Docker startup", "venue access", "deployment", "release", "production mutation", "live cutover"],
    "runtime_effect": false,
    "venue_mutation": false,
    "database_access": false,
    "credential_access": false,
    "process_control": false
  },
  "sources": {
    "implementation": "nui/sdk/supervisor_onboarding_contract.py",
    "fixture": "tests/v4/fixtures/pf8_supervisor_onboarding_cases.json",
    "cli_scaffold": ["ntv3/cli.py", "ntv3/strategy/new.py", "ntv3/strategy/deploy.py", "ntv3/strategy/validate.py"],
    "manager_client": "ntv3/strategy/_manager_client.py"
  },
  "manager": {
    "url_source": "signed_install_config",
    "signed_config_required_for_implicit_resolution": true,
    "file_self_attestation_allowed": false,
    "trusted_installer_available": false,
    "explicit_override_requires_operator_input": true,
    "environment_override_is_not_a_default": true,
    "hard_coded_default_url": false,
    "localhost_port_fallback": false,
    "invalid_or_missing_source": "FAIL_CLOSED"
  },
  "onboarding": {
    "required_manifest_fields": ["strategy_id", "strategy_version", "config_id", "config_sha256", "source_commit", "executable_path", "config_path", "dependencies", "data", "native", "risk", "deployment"],
    "required_evidence": ["manifest_sha256", "executable_present", "config_present", "dependencies_satisfied", "data_ready", "warmup_complete", "native_adapter_registered", "oms_account_mode_match", "risk_declared", "source_bound", "config_bound", "synthetic_only"],
    "validation_is_fail_closed": true,
    "deployment_mode": "DISABLED_SYNTHETIC_ONLY",
    "entry_admission_after_validation": "DENY",
    "commands": {
      "register": "DISABLED_STATIC_NON_LIVE",
      "validate": "ALLOW_ONLY_FOR_EVIDENCE",
      "deploy": "DISABLED_STATIC_NON_LIVE"
    }
  },
  "lifecycle": {
    "entry_admission": "DENY",
    "activation_requires_explicit_stop_clearance": true,
    "persistence_evidence_required": true,
    "durable_stop_proof": ["restart_fence_verified", "process_absent"],
    "empty_state_proof": ["native_state_known", "reconciliation_complete", "open_orders", "open_positions", "protection_orders", "uncertain_commands"],
    "states": ["OFFLINE", "RUNNING", "PAUSED", "STOPPED", "REDUCING", "KILLED"],
    "desired_states": ["RUNNING", "PAUSED", "STOPPED", "REDUCING", "KILLED"],
    "pause": {"blocks_entries": true, "continues_exits_and_protection": true, "flattens": false},
    "stop": {"durable": true, "fences_restart_policy": true, "flattens": false, "deletes_history": false},
    "resume": {"requires_complete_reconciliation": true, "requires_current_gates": true, "uncertain_state_denies": true},
    "restart": {"reconciles_before_entries": true},
    "force_exit": {"typed_outcome_required": true, "verified_requires_flat_state": true, "uncertain_keeps_reducing": true},
    "remove": {"explicit_decision_required": true, "implicit_flatten": false, "implicit_history_delete": false, "tombstone_only_when_orderless_positionless_protection_free": true}
  },
  "cli": {
    "command_id_required": true,
    "truthful_outcomes": ["QUEUED", "DISPATCHED", "VERIFIED", "UNCERTAIN", "FAILED", "DISABLED"],
    "exact_target_required": true,
    "server_side_rbac_required": true,
    "arbitrary_name_target": "DENY",
    "mutating_controls_in_static_batch": "DISABLED",
    "no_client_side_success": true
  },
  "fixture_case_families": ["onboarding_cases", "onboarding_command_cases", "lifecycle_cases", "cli_cases"]
}
```
<!-- NT_V4_PF81_SUPERVISOR_ONBOARDING_CLI_CONTRACT_V1_END -->

## Evidence rules

The observation producer binds all declarations with `manifest_sha256`, the
lowercase SHA-256 of the ASCII bytes of Python JSON with sorted keys, compact
separators, ASCII escapes and no non-finite numbers. This checks consistency
only. It cannot authenticate the producer. Synthetic evidence requires relative
paths, the pinned NautilusTrader dependency, explicit instrument, bar type
and warm-up count, matching NETTING or HEDGING modes, the synthetic native
adapter and native risk authority. Digests use `sha256:` plus 64 lowercase hex
characters. CLI targets require a full 64-hex container ID, project, image
digest and labels including the strategy ID.

Every accepted command needs an ID. Activation requires explicit clearance
of risk and operator stops and zero uncertain commands. Queuing never admits
entries. A policy name proves neither a restart fence nor process absence.
Only reconciled, known native state with four explicit zero counts can prove
flatness or support the hypothetical tombstone case. Removal remains undecided.
Unverified exits retain managed protection. A kill survives a verified exit.

The synthetic HTTPS evaluator accepts an installer's prior verification
result. The CLI has no trusted installer yet. Selecting an install file
therefore fails closed without reading it or falling back to the environment.
An explicit operator URL takes precedence. The legacy URL override remains
available when no install file is selected.

## Static boundary and rollback

The evaluator copies input evidence into explicit records and never performs
I/O or mutation. A future runtime integration must retain the same fail-closed
ordering and must not treat a disabled synthetic result as a deployment or
trading-readiness proof. Rollback removes only this contract, its fixture and
tests, the source-lock/CI/documentation records, and the static evaluator;
there is no runtime state to restore.
