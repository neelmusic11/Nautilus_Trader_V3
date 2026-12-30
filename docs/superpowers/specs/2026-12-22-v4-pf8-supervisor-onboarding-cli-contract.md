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

### Lifecycle preservation (§20.67)

Use printable canonical command IDs and unpadded ASCII action and state
names. The supervisor accepts Start only from OFFLINE, Resume from PAUSED
and Restart from STOPPED. This outer supervisor policy is narrower than
the manager's generic restart evaluator. A queue receipt is never proof
of admission, process dispatch or native protection.

For ordinary lifecycle intent, preserve a kill or active risk stop, then
an observed REDUCING state, then an active operator stop. A persisted
operator Stop can finish fencing a running or paused process, but cannot
override KILLED or REDUCING. Continued management of exits and protection
is mandatory, not proof of actual coverage. Do not infer clearance from a
denial. Force-exit observations remain separate. No Remove decision.

### Synthetic onboarding (§20.71)

Use the exact v1 manifest and evidence fields above. The nested v1
objects also have closed field sets: data (instrument, bar_type,
warmup_bars), native (adapter, oms_type, account_mode), risk (declared,
authority) and deployment (livenode_id, deployment_id, digest). Unknown
fields, including activation and bypass claims, invalidate the object
even with an updated binding. Use printable, unpadded declaration,
dependency and command text; actions are unpadded ASCII, case-insensitive.
Only validate can allow evidence, never execution. This check cannot prove
identity, dependency installation, risk coverage or operational readiness.

Like the source commit, the config SHA-256 and deployment digest must
not be all-zero placeholders, even with an updated manifest binding.
Keep leading zeros on nonzero values. Config uses 64 lowercase hex
digits without a prefix; deployment retains the `sha256:` prefix.
This check applies only to the synthetic onboarding manifest.

### PF8.1 §20.90 — optional data-bound command comparison

`evaluate_onboarding_command` still evaluates the declared structural
evidence only. Use `evaluate_data_bound_onboarding_command` to require
actual PF2.2 replay of one synthetic, fixed-window minute input. Supply
the same action, command ID, manifest and structural evidence, plus
separate PF2.2 v1 request and observation dictionaries and independent
`expected_request_sha256` and `expected_evidence_sha256` values. Pins
are lowercase SHA-256 on compact ASCII sorted-key JSON of the PF2.2
records. A caller-calculated hash of untrusted data is not an independent
pin. This comparison does not establish provenance or wall-clock freshness.

For this profile use exactly one stream with ID `1-MINUTE-LAST-EXTERNAL`,
duration 60000000000 ns, positive warm-up equal to the manifest bar count,
instrument set ID equal to the manifest instrument, and one subscription
named instrument:stream. Use provider adapter ID `synthetic`, the PF8.1
manifest hash prefixed with `pf8:` for data requirements and the strategy
source commit as source binding. Only for this fixture, PF2 dependency IDs
are the exact ordered PF8 dependency declarations. Installation evidence
is still required separately. Other request identities are fixed by its pin.

Keep structural denials. Reject missing dependencies, malformed inputs,
mismatched pins or declarations, and every non-ready PF2.2 result.
On success include the manifest, request and observation hashes and
checkpoint generation. Different observations can share one readiness
decision fingerprint. Never return PF2 activation authority. Only validate
can report ALLOW; register and deploy remain DISABLED, with entry denied
and no venue or runtime effect.

### §20.90.2 — One onboarding observation

Consume the outer manifest and evidence pairs once. Use the same
detached values for validation, digest comparison and PF2.2 binding.
An initial failed flag cannot be repaired by a later read. Reject
duplicate keys, cycles, reused containers and records outside the v1
shape. Nested manifest objects must be plain dictionaries; dependencies
use a plain list or tuple of declaration strings. Reject duplicate keys
during decoding too; lost pairs cannot be detected afterward.
Iterator invalidation during capture is an invalid observation. Return
MANIFEST_OR_EVIDENCE_INVALID without retrying the producer.

This only checks supplied synthetic observations. It cannot establish
upstream atomicity, authentic pins, installation or any runtime authority.

### Resume ownership (§20.103)

Like the PF3.3 native check, a Resume intent requires explicit
`supervisor_owned=True`. Missing, false or non-Boolean evidence cannot
queue a transition to RUNNING. Check the previous denials first, including
failed persistence. A valid queued Resume does not start or restart a
process, verify reconciliation or grant permission to trade.

### PF8.1 §20.116 — compare the supplied source pair

Use `evaluate_source_bound_onboarding_command` when the executable and
config are available as synthetic bytes. Pass the §20.90 arguments plus:

- `identity`: the PF2.1 NativeSourceIdentity, not a mapping. In this
  profile source_sha256 covers the single executable, not a directory.
- `expected_identity_sha256`: an independently supplied lowercase
  SHA-256 of all eleven named fields as compact, sorted-key ASCII JSON
  (including the tree and both import paths). A digest computed from the
  same untrusted submission is not independent.
- `materials`: a plain dictionary containing exactly the two distinct
  relative path strings from the manifest, each mapped to nonempty
  immutable bytes. Compare literally without decoding or normalization.

Keep earlier structural and readiness denials. Revalidate the identity
and compare strategy ID and version, config ID, both paths, config hash
and source commit to that same manifest observation. Match both raw
hashes to the pinned identity. Missing or inconsistent source evidence
returns DENY / SOURCE_BINDING_MISMATCH, never a weaker success.
Only a match adds identity_sha256, source_sha256 and config_sha256 to
the prior receipt. Never return the material. Registration and deployment
stay disabled. Only synthetic validation can allow, never entry.

The two earlier evaluators do not check bytes. This comparison cannot
establish Git membership, authentic origin, dependency installation,
config semantics, actual file presence, registration or runtime identity.
It neither imports submitted code nor reads any file named by the caller.

#### §20.116.1 — indexed observation invalidation

If an outer mapping loses an indexed item during capture, reject the
observation with MANIFEST_OR_EVIDENCE_INVALID just as for dictionary
iterator invalidation. This applies to all onboarding evaluators, even
before checking source evidence. Do not retry a changed observation.
