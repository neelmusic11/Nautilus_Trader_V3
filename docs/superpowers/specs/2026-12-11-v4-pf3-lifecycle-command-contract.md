# V4-PF3.2 Lifecycle Command Contract

Status: implementation candidate, static/non-live only.

This contract defines the platform lifecycle seam needed before PF3.3 can bind
native order, position and protection state across restart. It separates a
durable command's state from a strategy runner's desired and observed state.
The manager/API may request and report intent; the supervisor owns process
start/stop. NautilusTrader remains the only execution, order, position,
portfolio and native-risk authority.

The contract is deliberately executable without a database, process supervisor,
credential, venue or network. The existing `nui_commands` schema does not yet
accept the PF3.2 `dispatched`, `uncertain` and `verified` vocabulary. This
candidate therefore exposes a pure state model only; persistence and runtime
activation require a later, separately authorized schema/runtime task.

<!-- NT_V4_PF32_LIFECYCLE_COMMAND_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-lifecycle-command-contract/v1",
  "task": "V4-PF3.2",
  "status": "implementation_candidate_non_live",
  "authority": {
    "command_state": "durable command receipt and CAS version",
    "desired_state": "durable operator intent",
    "observed_state": "attested runner/supervisor observation",
    "execution_authority": "NautilusTrader native execution and risk"
  },
  "state_model": {
    "queued": ["claimed", "failed"],
    "claimed": ["dispatched", "failed"],
    "dispatched": ["uncertain", "verified", "failed"],
    "uncertain": ["verified", "failed"],
    "verified": [],
    "failed": []
  },
  "observed_states": [
    "offline",
    "running",
    "paused",
    "stopped",
    "reducing",
    "killed"
  ],
  "desired_state": {
    "start": "RUNNING",
    "stop": "STOPPED",
    "pause": "PAUSED",
    "resume": "RUNNING",
    "restart": "RUNNING",
    "failed_gate": "STOPPED_OR_REDUCING"
  },
  "control_semantics": {
    "start_offline": "supervisor_owned",
    "stop": "durable_stop_fences_restart_policy_without_flattening",
    "pause": "persistence_failure_is_failed_and_not_acknowledged",
    "resume": "fresh_gates_and_complete_reconciliation_required",
    "restart": "reconcile_before_entry_readiness",
    "reconcile": "typed_evidence_only_and_never_venue_mutating"
  },
  "cas": {
    "claim": "expected_version_compare_and_set",
    "claimant": "one claimant owns every post-claim transition",
    "stale_claim": "denied",
    "terminal_replay": "denied",
    "uncertain": "not_success_and_not_blind_retry"
  },
  "verification": {
    "verified_requires": [
      "reconciliation evidence",
      "complete=true",
      "uncertain_commands=0",
      "fresh generation"
    ]
  },
  "safety_boundary": {
    "database_ddl": false,
    "database_writes": false,
    "process_control": false,
    "venue_mutation": false,
    "credential_access": false,
    "deployment": false
  },
  "rollback": "disable candidate ingress/supervisor effects and retain read-only status/history"
}
```
<!-- NT_V4_PF32_LIFECYCLE_COMMAND_CONTRACT_V1_END -->

## Required evidence

- A command is never reported as successful merely because it was queued,
  claimed or dispatched.
- A stale expected version cannot claim or overwrite a command.
- The claimant that wins CAS owns every later transition; another claimant is
  denied even when it presents the current version.
- `uncertain` remains stopped or `REDUCING` until fresh evidence verifies the
  outcome; it is not an invitation to blindly retry.
- `verified` requires complete reconciliation evidence, zero uncertain
  commands and a fresh evidence generation.
- Start from `offline` is a supervisor-owned intent and is not a direct manager
  or runner self-start.
- Durable stop fences automatic restart, does not flatten, and does not delete
  history.
- Pause persistence failure is a failed command and does not produce a false
  acknowledgement.
- Resume and restart require current gates and complete reconciliation before
  entry readiness.
- Reconciliation returns typed order, position, protection and uncertainty
  evidence and never mutates the venue.

The machine-readable cases are in
`tests/v4/fixtures/lifecycle_command_cases.json`; the pure implementation seam
is in `nui/manager/commands.py`. No runtime/deployment claim follows from this
contract.

## §20.59 — evidence boundaries

The accepted state graph is unchanged. The v1 minimum requirements
above are necessary, not sufficient. The pure evaluator consumes exact
lower-case action and observation labels. No omitted evidence defaults
to success. Start from stopped/offline and Restart from running/stopped
require supervised dispatch. Resume requires paused. Intent requires
explicit persistence; Stop also requires an explicit restart fence.
Pause does not cancel or flatten. No action here clears KILLED or
REDUCING. Restart/Resume require current gates, complete reconciliation,
integer zero uncertainty and an exact generation match. A queued intent
is **never** entry-ready, including the corrected restart fixture.

Reconcile reports evidence only: distinct nonblank identifiers per
order, position and protection inventory, explicit completeness, integer
zero uncertainty and the independently expected current generation.
An omitted inventory is unknown, not empty. A verified observation can
include open exposure and never enables entries. Command verification
accepts that closed evidence shape with the exact command ID added by
the evidence producer. Require verified outcome, no entry readiness or
venue mutation, the same generation check and the current claimant and
nonnegative CAS version. The pure transition row carries only command ID,
lifecycle state, version and claimant (absent/null while queued; required
for post-claim transitions). Never copy external
authority flags into a command acknowledgement. No blind retries.

The adapter must independently establish the observation, action outcome,
command binding, current generation, ownership, persistence, risk and
fencing proofs. This pure value checker cannot authenticate them or
replace native restart or financial admission. No production adapter,
schema, process or remove/undeploy change.

### Resume ownership (§20.103)

Like the PF3.3 native check, a Resume intent requires explicit
`supervisor_owned=True`. Missing, false or non-Boolean evidence cannot
queue a transition to RUNNING. Check the previous denials first, including
failed persistence. A valid queued Resume does not start or restart a
process, verify reconciliation or grant permission to trade.
