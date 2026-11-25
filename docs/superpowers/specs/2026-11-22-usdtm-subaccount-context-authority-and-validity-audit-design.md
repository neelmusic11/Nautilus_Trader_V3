# NT-V3 Context Authority and Whole-System Validity Audit Design

**Status:** user-approved design; integrated into the master plan and reciprocal audit

**Date:** 2026-11-22
**Architecture-authority reconciliation:** 2026-11-25; restored from reviewed commit
`964fa955bed25995c0f820ac4dfae73fdf0ad632` and rebound to deployed GitHub `main`
`3af26a9536547dbe7df61ae0c9224a2eb4007546` without product/runtime history. The
[PLAN-T00 handoff](../startup/usdtm-subaccount-migration/PLAN_T00_HANDOFF.md) remains
non-authorizing.

**Applies to:** every planning, development, testing, review, build, canary, cutover,
upgrade, and recovery task in the NT-V3 per-strategy Binance sub-account migration

## 1. Purpose

This design makes project memory, whole-system context, task scope, and architecture
validity mechanically fail-closed. It prevents an implementation agent from continuing
with stale documents, incomplete context, an invalid task sequence, an unproved feature,
or work outside the user-approved objective.

The controls are implementation deliverables in the master plan. They are not merely
documentation conventions. Task 0 builds and tests the authority lock, context updater,
task gate, deterministic scope resolver, storage checker, and recovery procedure. Every
later task consumes those controls before its first edit and at every material boundary.

The design adds no live-trading service, runtime orchestrator, event bus, dynamic secret
broker, or new source of trading authority.

## 2. Authority hierarchy

Authority is intentionally narrow:

1. The approved architecture and governance specifications own system invariants and
   user-approved decisions.
2. The master implementation plan is the only executable development plan.
3. The whole-system validity audit explains and verifies the complete dependency graph,
   feature coverage, state machines, interfaces, and feasibility of that plan.
4. A generated authority lock binds the exact committed blobs and reciprocal references;
   it contains hashes and identifiers, not a second copy of semantic requirements.
5. The canonical implementation context owns current execution position, accepted
   evidence, blockers, ownership, and the next safe action.
6. The append-only implementation ledger owns historical task and evidence records.
7. Project-specific Codex memory is a non-authoritative pointer to the canonical context
   and contains no copied decisions, task state, evidence, or plan text.

If any layer disagrees, work stops. Conversation history, summaries, agent memory, a
working tree, a running container, or a successful command cannot override this chain.

## 3. Required artifacts

The pre-implementation documentation audit creates the reviewed whole-system audit and
inline task contracts. Task 0 then creates and tests the enforcement tools, initial
generated lock/state model, canonical context, and receipts under the one-time `GENESIS`
mode. It validates the already reviewed audit rather than inventing architecture during
tool implementation. The complete artifact set is:

- `docs/superpowers/startup/usdtm-subaccount-migration/IMPLEMENTATION_CONTEXT.md` —
  atomic, versioned current-session and current-task authority.
- `docs/superpowers/startup/usdtm-subaccount-migration/implementation-ledger.md` —
  append-only task/evidence/history ledger.
- `docs/superpowers/startup/usdtm-subaccount-migration/WHOLE_SYSTEM_VALIDITY_AUDIT.md`
  — human-reviewable architecture, dependency, feasibility, and traceability audit,
  created with the master-plan amendment and thereafter changed only in amendment mode.
- `docs/superpowers/startup/usdtm-subaccount-migration/implementation-authority-lock.json`
  — generated binding of document blobs, task/audit IDs, invariant IDs, dependency edges,
  task-contract hashes, specifications, and frozen baselines.
- `docs/superpowers/startup/usdtm-subaccount-migration/implementation-authority-schemas.json`
  — strict versioned schemas for plan/audit blocks, lock, context, task/mode/storage/
  approval/consumption receipts, feasibility evidence, and amendment manifests.
- `docs/superpowers/startup/usdtm-subaccount-migration/whole-system-state-model.json`
  — finite canonical development-authority and product-domain state tables, inputs,
  fault classes, identity contracts, properties, and exploration limits.
- `scripts/update-implementation-context.py` — locked, CAS-validated context writer and
  committed-context recovery helper.
- `scripts/validate-implementation-authority.py` — authority-pair, cross-reference,
  dependency, coverage, feasibility, and blob validator.
- `scripts/task-context-gate.py` — state-bound task start, checkpoint, resume, and finish
  receipt issuer/validator.
- `scripts/explore-whole-system-state.py` — deterministic finite-state validator and
  fixed-point explorer; it is an offline development tool, never a runtime service.
- `scripts/resolve-development-scope.py` — exact owned-file and deterministic test-scope
  resolver.
- `scripts/check-development-storage.py` — non-destructive storage preflight, recheck,
  and read-only finalization verifier.
- `tests/test_development_governance_contract.py` — RED/GREEN/adversarial coverage for
  all controls in this design.
- `tests/test_whole_system_state_model.py` — schema, transition, property, complete-
  exploration, truncation, replay, and product-domain isolation tests.

All tooling uses the Python standard library unless a separately reviewed RED proves an
existing dependency is necessary. No tool may silently repair authority, broaden scope,
delete evidence, clean storage, or infer missing content from conversation memory.

### 3.1 Narrow bootstrap, amendment, and recovery modes

The normal authority chain cannot authorize creation or repair of itself. Exactly four
narrow modes exist; none authorizes a product edit, build, container, deployment, or
external/live action.

**One-time `GENESIS`:** before Task 0's tools and lock exist, a read-only bootstrap
packet binds the user-approved committed specifications, master plan, whole-system audit,
exact clean base/branch, exact Task 0 governance paths, non-goals, approvals, and fresh
storage measurement. It authorizes only the first coherent governance commit. That
commit contains the context updater, authority validator, task gate, scope/storage/state
tools, tests, candidate lock, initial context, and governance records. The candidate
plan/audit/spec blob OIDs are calculated from exact committed bytes; candidate generated
files are validated together before commit. `GENESIS` is CAS-on-absence, records explicit
`GENESIS` parents, rejects reinitialization/concurrent initialization, and is never used
again.

**`AUTHORITY_AMENDMENT`:** the last valid committed authority and an explicit reviewed
amendment packet authorize changes only to the plan, companion audit, governing spec when
required, state model, authority lock, canonical context, and amendment evidence. The
staged plan/audit/spec/state-model blob OIDs are computed first; a candidate lock binds
those exact staged OIDs; a candidate context revision binds the candidate lock and its
own previous committed context blob. The validator checks the entire staged candidate
set and exact allowed-path diff before one atomic Git commit. Product paths are forbidden.
If validation or commit fails, the old committed authority remains controlling and the
partial staged candidate is preserved as non-authoritative evidence.

**`CONTEXT_RECOVERY`:** the last valid committed authority may restore the last valid
committed context bytes and append exactly one CAS corrective context revision recording
the discrepancy, reconciled Git state, and next safe action. It cannot change the plan,
audit, lock, specifications, task scope, product files, or evidence meaning. Invalid
bytes are quarantined without exposing secrets. Concurrent recovery, crash before/after
replace, stale parent, repeated recovery, and recovery during an amendment are tested
and fail closed.

**`GOVERNANCE_TOOL_AMENDMENT`:** an explicit user-approved packet may change only the
context/authority/task/scope/storage/state tooling, their strict schemas, conformance
fixtures/tests, an explicit old-to-new schema/canonicalization migration manifest, the
exact affected master-plan/audit/governing-spec/state-model documents, authority lock,
and candidate context. The manifest binds old/new schema and canonicalization versions,
all old/new blobs, deterministic conversion rules, compatibility/rejection behavior,
rollback, and exact affected IDs; it cannot contain a product change disguised as a
format migration. The old committed validator first verifies the old authority, user
approval, exact allowed-path diff, migration-manifest hash, candidate hashes, and no
product paths. The candidate validator must then pass the complete old accepted
conformance corpus unchanged or produce the manifest's exact reviewed deterministic
conversion/rejection result, plus focused RED/GREEN tests for the repair. It may add
stricter checks but cannot reinterpret old accepted bytes silently. An independent
reviewer runs both validators from content-addressed immutable inputs. Candidate docs,
state model, tool blobs, tests, schemas, migration manifest, lock, and context commit
atomically with both old/new hashes retained. Failure leaves the old committed authority
controlling and candidate bytes non-authoritative. No candidate tool may validate or
authorize its own installation without the old-tool and independent-review gates.

Every mode has a distinct receipt type and allowed-path set. Normal task receipts cannot
be used in these modes, and mode receipts cannot authorize normal product work.

## 4. Stable identifier model

Identifiers are permanent after first approval:

- executable task: `PLAN-T00` through `PLAN-T18`;
- whole-system audit entry: `AUDIT-T00` through `AUDIT-T18`;
- system invariant: `INV-<DOMAIN>-<NUMBER>`;
- architecture decision: `ADR-<DOMAIN>-<NUMBER>`;
- producer/consumer contract: `IFACE-<DOMAIN>-<NUMBER>`;
- external approval gate: `GATE-<DOMAIN>-<NUMBER>`;
- feature: `FEAT-<DOMAIN>-<NUMBER>`.

Renumbering or silently reusing an identifier is forbidden. A retired requirement keeps
its identifier and records `RETIRED` plus its replacement. Every task has exactly one
reciprocal audit entry. A checker rejects missing, duplicate, orphaned, or ambiguous IDs.

## 5. Whole-system validity audit

The companion audit is the complete system view. It must contain:

### 5.1 Architecture slices

- strategy manifest, dossier, artifact, and deployment intent;
- physical account identity, pool, epoch, binding, and credential authority;
- observer evidence, reconciliation coverage, settlement, journal, and corrections;
- capital, collateral, pending exposure, treasury, Spot inventory, and drawdown;
- desired lifecycle, effective native risk state, durable goals, and recovery;
- order intent, holds, command identity, local queues, venue work, and exact exits;
- build, wheel, image, release, canary, cutover, rollback, and core upgrade;
- canonical context, agent ownership, evidence, storage, Git, and review history.

Each slice names its sole writers, readers, immutable inputs, derived outputs, failure
state, recovery authority, and forbidden alternate path.

### 5.2 Dependency DAG

The audit records the complete directed acyclic graph. A task may start only after all
of its required predecessors are merged and their accepted evidence is present. The
validator rejects:

- cycles and self-dependencies;
- dependencies on a later or unmerged task;
- a critical-path dependency on optional Task 17;
- an output consumed before it exists;
- a task that requires authority created by itself;
- a migration, runtime, or release gate scheduled after its first consumer;
- an external action whose offline proof has not completed.

Parallel tasks are permitted only when the graph and exact owned paths prove they are
independent. An implicit stacked branch is not a dependency mechanism.

### 5.3 Traceability cardinality

The following checks are mandatory:

- every feature has one accountable owning task;
- every invariant has at least one enforcing component and adversarial test;
- every task output has at least one named consumer or a documented terminal purpose;
- every consumer names the exact producer contract and accepted version;
- every mutable domain has exactly one authoritative writer;
- every external action has one explicit user gate;
- every modified path has one owning task in the active batch;
- every state transition has an actor, expected generation, precondition, postcondition,
  failure state, and replay rule;
- every artifact and evidence object has immutable provenance and verification;
- every rollback names its point of no return and forward-only recovery boundary.

### 5.4 Product-specific proof

Futures and Spot are separate proof domains:

- a Futures demo canary is mandatory before any Futures migration;
- a Spot demo canary is mandatory before S11 or any other Spot migration;
- a finality policy is scoped to exact product, endpoint set, account tier, observer
  version, coverage version, and evidence period;
- Futures evidence cannot authorize Spot behavior, and Spot evidence cannot authorize
  Futures behavior;
- a generic canary or fleet-wide extrapolation is invalid.

The separation is machine-readable. Every affected feature, task, audit entry, evidence
record, context revision, lock entry, and receipt carries `product_scope` and
`evidence_domain_id`. Product values are `FUTURES`, `SPOT`, or the explicitly validated
set `[FUTURES, SPOT]`; `GENERIC` is forbidden for product evidence. Futures and Spot
have different canary gate IDs and outcomes. Every finality-policy reference includes
its version plus product, endpoint set, account tier, observer version, coverage version,
environment, and evidence interval. Evidence paths are namespaced by evidence-domain ID.
The validator rejects a canary, feasibility record, finality policy, or accepted evidence
whose domain is broader or different from its consumer.

## 6. Per-task context contract

Every master-plan task begins with a highlighted, machine-readable context contract.
The matching audit entry links back to it. The contract contains:

```json
{
  "plan_task_id": "PLAN-T00",
  "audit_entry_id": "AUDIT-T00",
  "objective": "one bounded outcome",
  "non_goals": [],
  "required_predecessors": [],
  "accepted_producer_contracts": [],
  "governing_specs": [],
  "governing_invariants": [],
  "architecture_decisions": [],
  "external_gates": [],
  "product_scope": [],
  "evidence_domain_ids": [],
  "canary_gate_ids": [],
  "finality_policy_scopes": [],
  "owned_paths": [],
  "prohibited_paths": [],
  "prohibited_actions": [],
  "required_inputs": [],
  "authoritative_sources": [],
  "outputs": [],
  "downstream_consumers": [],
  "safe_start_state": "one explicit state",
  "safe_failure_state": "one explicit state",
  "rollback_boundary": "one explicit boundary",
  "exit_state": "one explicit state",
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [],
  "feasibility_predicates": [],
  "domain_identity_contracts": [],
  "no_loop_rule": "one explicit rule",
  "required_red": [],
  "required_green": [],
  "required_adversarial": [],
  "required_evidence": [],
  "permitted_successors": []
}
```

Lists may not contain placeholders such as “affected files,” “as needed,” or “relevant
tests.” Unknown or newly discovered work is recorded as a finding and changes the task
to `PLAN_AMENDMENT_REQUIRED`; it is never absorbed into the active task.

### 6.1 Reciprocal audit-entry contract

Every companion entry contains a canonical machine-readable block:

```json
{
  "audit_entry_id": "AUDIT-T00",
  "plan_task_id": "PLAN-T00",
  "plan_source_anchor": "exact stable heading anchor",
  "plan_contract_sha256": "sha256 of canonical PLAN-T00 context block",
  "audit_source_anchor": "exact stable heading anchor",
  "product_scope": [],
  "evidence_domain_ids": [],
  "required_predecessors": [],
  "accepted_producer_contracts": [],
  "governing_invariants": [],
  "owned_features": [],
  "outputs": [],
  "downstream_consumers": [],
  "feasibility": "PROVEN_AVAILABLE",
  "feasibility_evidence": [],
  "feasibility_predicates": [],
  "domain_identity_contracts": [],
  "safe_failure_state": "one explicit state",
  "rollback_boundary": "one explicit boundary",
  "permitted_successors": []
}
```

Both block types are strict UTF-8 JSON objects parsed with duplicate-key rejection and
without floats or unknown fields. Keys have a fixed order; lists
are sorted unless their order is explicitly semantic; paths are normalized repository-
relative POSIX paths; line endings are LF; strings are Unicode NFC. Canonicalization
emits UTF-8 JSON with sorted keys and compact separators, then hashes those exact bytes.
The audit entry's own canonical hash is stored in the lock and context, not inside the
entry. The plan block links to the audit ID and the audit block links to the plan ID plus
the exact plan-block hash and source anchor. The validator proves the bijection and exact
dependency/producer/consumer agreement.

`permitted_successors` describes DAG edges only. The canonical context selects the one
current next safe action; neither static document pretends that a DAG has one universal
next task.

## 7. Feasibility-before-implementation

Every task and feature receives one verdict:

- `PROVEN_AVAILABLE` — direct source, schema, API, or test evidence proves the required
  capability exists.
- `PROVEN_WITH_CONSTRAINTS` — the capability exists only within exact recorded limits.
- `BLOCKED_EXTERNAL_CAPABILITY` — venue, account tier, entitlement, library, permission,
  or external behavior is not proved.
- `INVALID_ARCHITECTURE` — the task is circular, contradictory, unsafe, or cannot meet
  its postcondition by construction.

Only the first two verdicts permit implementation. Constraints are executable task
preconditions, not prose warnings. An unavailable feature remains disabled or the plan
returns to architecture review. A fallback that weakens identity, accounting, lifecycle,
risk, reconciliation, or evidence is forbidden.

A verdict cannot be asserted without immutable `feasibility_evidence`. Each evidence
record binds a source type, repository/document/API identifier, exact commit or document
blob, symbol or source range, evidence hash, captured time, freshness/expiry rule,
environment, product scope, evidence-domain ID, account tier/entitlement when relevant,
reviewer, and the exact capability or limit proved. External behavior that can drift is
rechecked at the task gate and external-action gate.

`feasibility_predicates` are deterministic typed comparisons over those accepted records,
for example exact version equality, required permission-set inclusion, product match,
freshness within an approved interval, complete endpoint coverage, or a numeric limit not
less than the planned bound. The authority validator evaluates every predicate. A
`PROVEN_WITH_CONSTRAINTS` task can start only while all constraints evaluate true.
Missing, stale, differently scoped, unhashable, or contradictory evidence yields
`BLOCKED_EXTERNAL_CAPABILITY`; it never degrades into a warning or an asserted verdict.

## 8. Generated authority lock

`implementation-authority-lock.json` is normally regenerated only from validated
committed documents. Inside a validated `GENESIS`, `AUTHORITY_AMENDMENT`, or
`GOVERNANCE_TOOL_AMENDMENT` candidate set, it may bind exact staged Git blob OIDs after
the old authority has verified the allowed mode, base, and path set. It contains:

- Git blob OID and SHA-256 for the master plan, companion audit, and governing specs;
- task-to-audit bijection;
- invariant, feature, interface, decision, and external-gate IDs;
- normalized dependency edges;
- SHA-256 of each exact task context block and audit entry;
- stable feasibility evidence requirements, source-type/scope/freshness schemas, and
  canonical constraint-predicate definitions—but no current observation, freshness
  evaluation, or verdict outcome;
- product/evidence-domain IDs, separate canary gate IDs, and exact finality-policy
  scope/version requirements—but no mutable canary or policy-approval outcome;
- exact state-model Git blob/SHA-256, schema version, finite limits, and expected
  deterministic fixed-point/coverage digest;
- for every state-model domain, the governing invariant/interface IDs and canonical
  source-block hashes from which the domain is derived;
- exact Git blobs/SHA-256 values for the context updater, authority validator, task gate,
  scope resolver, storage checker, state explorer, their strict schemas, conformance
  fixtures, and enforcement tests, plus one aggregate enforcement-toolset hash;
- frozen NT-V3, Strategies, NautilusTrader, schema, image/wheel, and policy baselines;
- generator version and deterministic canonicalization version.

Canonical JSON is UTF-8, sorted by key, uses compact separators, and forbids floats,
duplicate keys, non-normalized paths, and unknown fields. Lock generation writes a new
content-addressed file, compares it with the tracked lock, and never silently overwrites
an accepted lock. Updating the tracked lock is a reviewed documentation amendment.

The lock is a checksum/index, not semantic authority. A hash match does not make an
invalid architecture valid; the whole-system and per-task checks must also pass.
Current feasibility observations/evaluations, canary outcomes, approvals, and execution
progress live only in immutable accepted evidence plus the canonical context, ledger,
and current task receipt. Ordinary evidence progress never changes the static lock.

## 9. Canonical context and session memory

The canonical context records:

- context revision, parent revision, parent committed blob, writer, and time;
- exact master-plan, audit, authority-lock, and governing-spec blobs;
- exact state-model blob/SHA/schema/limits/expected fixed-point digest and aggregate
  enforcement-toolset hash plus its component tool/schema/test blobs;
- current `PLAN-Txx`, reciprocal `AUDIT-Txx`, both canonical block hashes/source
  anchors, task-contract hash, and invariant IDs;
- accepted predecessor evidence and producer-contract versions;
- product scope, evidence-domain IDs, canary gates/outcomes, and finality-policy scopes;
- feasibility evidence identities/hashes/freshness, evaluated constraints, and verdict;
- objective, non-goals, owned/prohibited scope, and authority-receipt identity;
- exact repository branches, commits, trees, remotes, PRs, and dirty state;
- completed and required tests/evidence;
- blockers, assumptions, external approvals, feasibility constraints, and stop state;
- current storage receipts and intervention state;
- exact next safe action.

Project-specific Codex memory stores only repository identity, canonical context path,
and `NON_AUTHORITATIVE_POINTER_ONLY`. It does not point directly at arbitrary task ranges
or copy task semantics. The context owns those references so there is one resumable
authority chain.

## 10. Cold-start, compaction, and handoff protocol

Every new session, unexpected compaction, or primary-agent handoff follows this chain:

```text
pointer-only memory
  -> committed canonical context
  -> authority lock
  -> exact master-plan task contract
  -> reciprocal whole-system audit entry
  -> governing specifications and predecessor evidence
  -> reconciled Git/worktree/ownership state
  -> validated state-bound task receipt
```

No edit, test, build, commit, push, or external action occurs before the chain validates.
The validator emits one of:

- `CONTEXT_VALID`;
- `CONTEXT_MISMATCH_BLOCKED`;
- `PLAN_AMENDMENT_REQUIRED`;
- `PREDECESSOR_EVIDENCE_MISSING`;
- `OWNERSHIP_OR_SCOPE_INVALID`;
- `EXTERNAL_APPROVAL_REQUIRED`.

It never emits a permissive warning for an authority failure.

Before deliberate compaction, the primary writes a CAS-validated checkpoint at the last
material boundary. If compaction occurs unexpectedly, recovery starts from the last
valid committed context blob and reconciles actual Git state. Conversation memory may
help locate the repository but cannot supply decisions or evidence.

An independent cold-context reviewer must be able to reconstruct the next action using
only the pointer, committed context, lock, exact document sections, and referenced
evidence. Needing hidden session knowledge is a failed context test.

## 11. State-bound task receipts

`task-context-gate.py start` issues an immutable receipt bound to:

- task/audit IDs and exact contract hashes;
- exact execution-phase/sub-gate ID when a task has separately authorized phases, plus
  that phase's start predicates, accepted prior-phase exit evidence, prohibited later-
  phase actions, and terminal checkpoint; one phase receipt cannot authorize another;
- repository base, HEAD, tree, branch, remote, and PR state;
- exact authority-document blobs and lock;
- exact state-model blob/SHA/schema/limits/expected fixed-point digest and exact
  enforcement-tool/schema/test blobs plus aggregate toolset hash;
- predecessor evidence hashes and accepted interface versions;
- product scope, evidence-domain IDs, canary gate outcomes, finality-policy scope, and
  product-namespaced evidence roots;
- feasibility evidence/source hashes, freshness result, constraint predicates, and
  evaluated verdict;
- owner/assignment digest and allowed/prohibited paths/actions;
- feasibility verdict and constraints;
- exact unexpired, unrevoked, unconsumed approval-record hashes required for this
  attempt, each bound to the task-start intent rather than the not-yet-issued receipt;
- exact self-covering start-storage-preflight hash plus its operation/run/context/
  inventory identity and intervention state;
- required test/evidence/checkpoint list.

The receipt is state-bound, not merely time-bound. It becomes invalid when any bound
input changes. Validation is required:

- at task start and before the first edit;
- after agent handoff or compaction;
- before every test phase;
- before commit and before push/PR update;
- before an external gate;
- before completion and successor dispatch.

Dirty paths outside ownership, a broadened objective, an unaccepted producer version,
or a newly discovered dependency invalidates the receipt. The task gate does not refresh
it automatically. A documentation amendment or explicit reconciled checkpoint is
required, depending on whether semantics changed.

### 11.1 Fresh external approval records

Every external/live gate uses an immutable accepted approval record with: approval and
gate IDs; authorizer identity; source kind/reference and exact source hash; primary and
independent witness; task-start intent; exact authorized action; product, environment,
evidence domain, account/binding and strategy; commits, artifact/image/wheel/config/
policy digests; run and operation IDs; amount, asset, direction, and expiry when money is
involved; issuance and `valid_until`; explicit non-goals; revocation-record namespace;
and `ONE_SHOT` consumption mode. A broad approval such as “continue” cannot authorize a
canary, cutover, treasury action, core upgrade, or retry.

Immediately before the action, the gate revalidates authority, exact materials, account/
product/environment, approval expiry and absence of revocation, then atomically appends
one content-addressed consumption record keyed by approval ID and unique attempt nonce.
The action may run only for that nonce. Expiry, revocation, prior consumption, changed
material, different run/account/product/amount, or an uncertain/failed consumed attempt
requires fresh user authorization, a new approval record, and a new task receipt. The
old approval and consumption evidence remain immutable. Architecture/design approvals
are represented by reviewed committed authority documents, not reused as live-action
approval records.

## 12. Scope-drift prevention

The active task may change only its exact owned paths and may perform only listed
actions. The scope resolver compares the task receipt, Git diff, untracked files,
generated artifacts, tests, and evidence paths. It rejects:

- opportunistic refactoring or “while here” fixes;
- new files or dependencies not named in the contract;
- modification of another task's output;
- generated outputs outside content-addressed staging;
- use of a later task's unmerged code;
- an agent or subagent expanding its own authority;
- recursive delegation, overlapping ownership, or missing returned evidence;
- a test selection that omits the task's required contract or consumer tests.

If a necessary correction is outside scope, work stops safely and records the smallest
proposed plan amendment. The user-approved objective is not broadened implicitly.

### 12.1 Storage-bound authority

Every storage-bearing operation has a fresh non-destructive preflight covering each
applicable workspace, temporary, artifact/wheel, database, evidence, and engine-reported
Docker-root filesystem. The reviewed operation profile supplies a conservative peak-use
projection. The operation stops before mutation when current or projected remaining
space on any target is below 10 GB, or when a large operation has no approved peak
projection. Long operations remeasure at bounded named phases and stop at the next safe
boundary if the estimate drifts below the threshold.

Receipt issuance is a one-way chain. Before a task receipt exists, one bounded
self-covering start preflight binds the context revision/blob, task/audit contract hashes,
repository state, owner, run ID, operation ID, profile/version, target paths and
filesystem/device IDs, current bytes and percentage, projected peak and remaining bytes,
protected-object and residual-inventory hashes, Docker-root observation, and capture
time. It also carries a unique attempt nonce plus profile-bounded `issued_at` and
`valid_until`. Its peak budget includes the maximum bytes for its own secure staging,
scan, immutable receipt, consumption record, and start-task receipt; it needs no parent
storage or task receipt and cannot authorize any other operation. Immediately before
task-receipt issuance, the gate remeasures free space, filesystem identities, and
protected/residual inventory. It rejects expiry, threshold breach, material drift, or
nonce reuse, then appends one immutable consumption record. The task receipt binds the
preflight and consumption hashes.

After the task receipt exists, each later operation/phase storage receipt additionally
binds that existing task-receipt identity as a child receipt. Evidence/receipt staging
already included in a parent operation's conservative profile does not recursively
require another preflight. A child receipt cannot authorize another operation, phase,
run, context, inventory, or filesystem. Normal bounded rechecks append child evidence;
they do not rewrite the task receipt. A changed authority, user intervention, protected/
residual inventory, target filesystem identity, task scope, or task-contract state
invalidates the task receipt and requires a new start preflight followed by a newly
issued task receipt.

Every child receipt has its own unique attempt nonce, profile-bounded validity window,
and append-only one-shot consumption record. Immediately before its storage-bearing
mutation, the checker remeasures current free space, filesystem identity, and protected/
residual inventory and compares them with the receipt's approved tolerances. Expiry,
prior consumption, changed inventory/filesystem, below-10-GB current/projected space, or
material unbudgeted drift rejects the attempt. A retry uses a new nonce and fresh
preflight; it never replays the consumed receipt. If the changed evidence affects
authority, intervention, protected/residual inventory, or task scope, it also requires a
new task receipt through the start chain.

No agent, script, test, hook, release path, rollback, or task gate automatically deletes,
prunes, garbage-collects, or overwrites storage artifacts. On failure the tool emits an
exact candidate inventory and requests manual intervention. The user alone chooses and
performs removal. The primary then remeasures all target filesystems and references.
Because intervention or inventory evidence changed, the previous task receipt becomes
invalid and a new task receipt is issued through the one-way start chain only after
context, inventory, authority, and headroom reconcile.
Post-intervention finalization is read-only and cannot rerun the storage-producing phase.

### 12.2 Evidence and Git closure

Every authority, task, amendment, recovery, storage, and state-exploration receipt is
written first to a `0700` staging directory with `0600` files, redacted and secret-
scanned before reference, then accepted under an immutable content-addressed name. The
primary and independent reviewer recompute its hash. Secret detection quarantines and
blocks without echoing the value; removal is manual only.

The canonical context binds the exact task branch, commits, trees, remote, draft PR,
predecessor merge evidence, cross-repository compatibility order, and accepted evidence
hashes. One task uses one `codex/` branch and reviewable PR per repository; dependent
work starts only after predecessors merge. Force push, default-branch push, post-review
amend/rewrite, implicit stacked dependency, and unlinked cross-repository history are
invalid. A context checkpoint records its parent history and does not recursively need
to record its own commit or push.

## 13. No-loop and monotonic-recovery contract

There is no universal runtime identity tuple. Each plan/audit entry cites the approved
domain-specific identity contract and its replay/no-op rule, and tests that exact tuple.
Examples include bootstrap/recovery goal plus operation identity; deployment-scoped
client order identity; binding/epoch/episode/evidence identity for settlement; source
event plus correction-lineage identity for capital dispositions; and binding/generation
identity for lifecycle. A task may not invent goal, command, or order fields for a domain
whose approved architecture uses different keys.

Development task-receipt identity is separate from every product/runtime identity and
cannot deduplicate or authorize a trading/accounting side effect. Within each approved
domain identity, identical evidence cannot create another order, lifecycle transition,
incident, settlement episode, capital revision, or repair goal.

Retries have a finite attempt budget and bounded backoff. Exhaustion enters durable
`WAITING_FOR_OPERATOR` or the task's stricter safe failure state and becomes quiescent.
Only genuinely new evidence or an explicit reviewed recovery revision may resume work.

Reconciliation may remove uncertainty but cannot promote lifecycle state. Price, equity,
time, process restart, container health, or repeated polling cannot restore `RUNNING`.
Only the manager's explicit, generation-fenced CAS with current authority can promote.

## 14. Bounded state-machine exploration

`whole-system-state-model.json` is a strict, versioned, finite schema. Each domain names
its enumerated state variables and finite values; initial and safe states; normalized
events; guarded transitions; domain-specific identity contract; replay result; sole
writer; product/evidence domain; governing invariant and producer/consumer interface IDs;
exact canonical plan/audit/spec source-block hashes; invariant/property predicates; and
fault injections. The model is derived verification input and may not introduce a state,
transition, writer, identity, or property absent from those governing source blocks.
Numeric values are represented by boundary classes rather than unbounded numbers.
Counters such as retry attempts have explicit finite maxima derived from the plan.

`explore-whole-system-state.py validate` rejects unknown fields, nondeterministic
transition selection, unreachable required states, missing writer/identity/replay rules,
unbounded variables, conflicting transitions, absent product branches, or a property
without an executable predicate. `explore` performs deterministic breadth-first
fixed-point exploration over the finite normalized state space and enumerates:

- every durable crash boundary;
- reordered, missing, duplicated, stale, and contradictory evidence;
- concurrent authority invalidation and order submission;
- partial fill, timeout, rate limit, lost response, and ambiguous ACK;
- observer lease loss and duplicate observer;
- reset, reconnect, process restart, and context recovery;
- Futures and Spot product-specific branches;
- task interruption before and after each durable write.

Required coverage is: every reachable normalized state; every declared transition;
every event accepted and rejected in every applicable state; every fault injected before
and after every durable transition; restart from every reachable durable state; every
domain-specific replay case; both product domains; and all declared concurrent event
orderings for authority invalidation versus submission. The model declares conservative
`max_states` and `max_edges` resource guards. Hitting either guard, retaining a nonempty
unexplored frontier, omitting a required coverage cell, or producing different results
on a repeat run is `STATE_SPACE_INCOMPLETE` and blocks the release gate. Limits may be
raised only through an authority amendment; they never truncate successfully.

Properties include single writer, no unproved promotion, no duplicate side effect,
exact exit availability, entry fail-closure, monotonic terminal latches, finite retry,
replay equivalence, and a safe reachable state after every interruption. Exploration is
not a substitute for integration, compiled-wheel, venue, or canary evidence.

## 15. Change control

After product implementation begins, the master plan, whole-system audit, and authority
lock are frozen for that task receipt. If implementation evidence disproves a contract:

1. stop product edits in the task's safe failure state;
2. record `PLAN_AMENDMENT_REQUIRED` in the canonical context;
3. enter `AUTHORITY_AMENDMENT` using the last valid committed lock and an exact
   reviewed allowed-path packet;
4. stage the plan, audit, applicable spec/state model, candidate lock, and candidate
   CAS context revision as one candidate set and compute their exact Git blob OIDs;
5. validate reciprocal links, candidate hashes, dependency/traceability, feasibility,
   state exploration, cold-context recovery, exact diff scope, and unchanged product
   paths against that staged set;
6. obtain any newly required user decision and independent reviews;
7. commit the validated candidate set atomically; on any crash or failure retain the old
   committed authority and treat staged bytes as non-authoritative evidence;
8. merge the amendment before issuing a new normal task receipt.

An amendment that changes an enforcement tool, strict schema, canonicalization rule,
conformance fixture, or enforcement test cannot use ordinary `AUTHORITY_AMENDMENT`; it
uses the separately user-approved `GOVERNANCE_TOOL_AMENDMENT` dual-validator procedure.
Schema-compatible document/data amendments cannot change enforcement-tool blobs.

Existing product evidence remains attached to the superseded receipt and is never
silently reclassified as proof for the amended task.

## 16. Required master-plan integration

The master plan must:

- add the Task 0 implementation files and RED/GREEN/adversarial tests from this design;
- add reciprocal context contracts to Tasks 0–18;
- distinguish goal status `WAITING_FOR_TREASURY` from desired lifecycle states;
- remove any `PROVISIONED` lifecycle dependency not backed by a durable binding state;
- route capital/drawdown invalidation through effective REDUCING plus manager-owned
  durable transition rather than creating another lifecycle writer;
- split demo proof into mandatory Futures and Spot canaries;
- make Task 13 retain two separately completable canary gate IDs, evidence namespaces,
  outcomes, reviews, and rollback packets—one Futures and one Spot;
- make Task 14 retain separately approvable finality-policy versions/scopes and reject
  any generic or cross-product evidence;
- keep optional provisioning outside the critical dependency path;
- add a bounded state-exploration and authority-lock gate to the offline release lane;
- add exact context/lock/pair validation to every final checkpoint and rollback packet.

## 17. Acceptance criteria

This design is implemented only when:

- Tasks 0–18 have unique reciprocal plan/audit entries and complete context contracts;
- the dependency graph is acyclic and every producer exists before its consumer;
- every feature, invariant, interface, writer, external gate, and modified path is owned;
- invalid, blocked, optional, and constrained features cannot enter the critical path;
- session recovery succeeds using only committed authority artifacts;
- scope drift and stale authority fail before the first mutation;
- identical evidence cannot drive a repair loop or duplicate side effect;
- Futures and Spot have independent canary and finality proof;
- `GENESIS`, `AUTHORITY_AMENDMENT`, `GOVERNANCE_TOOL_AMENDMENT`, and
  `CONTEXT_RECOVERY` are mutually exclusive, exact-path, crash-safe, concurrency-tested,
  and incapable of product mutation;
- every feasibility verdict has current immutable scoped evidence and passing predicates;
- complete finite-state exploration reaches a fixed point without guard truncation;
- state-model and enforcement-tool/schema/test blobs are bound through lock, context,
  task receipts, and reviewed upgrade modes;
- storage and external-action authority has bounded validity, unique attempt nonces,
  immutable one-shot consumption, pre-mutation revalidation, and no replay path;
- governance schema/canonicalization upgrades atomically bind old/new documents, model,
  tools, tests, migration manifest, lock, and context without product authority;
- all authority/context tooling has RED, GREEN, concurrency, corruption, replay, and
  cold-start tests;
- the release gate rejects any mismatch without a warning-only path.

## 18. Non-goals

This design does not authorize product implementation, builds, containers, account or
credential creation, treasury actions, deployment, restart, order action, or live-system
mutation. It does not replace Git, PostgreSQL product authority, the manager lifecycle,
the observer accounting authority, or user approvals.
