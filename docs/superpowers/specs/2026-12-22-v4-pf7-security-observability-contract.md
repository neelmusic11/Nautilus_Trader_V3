# NT V4 PF7.2/PF7.3 Security and Observability Contract

**Status:** implemented-verified bounded static/non-live contract at
`647e727656907a6da83448271a6c339c08b9fbd2`; exact-head push/PR runs
`50972493174`/`50972497819` are terminal-success across all five required jobs.

## Purpose and authority

PF7.2 and PF7.3 define the evidence contract required before a future API,
manager, supervisor, health monitor, or alert delivery integration can be
trusted. This batch validates already-observed evidence only. It does not
authenticate a request, register a route, persist a receipt, contact a
service, read credentials, control a process, dispatch a command, change
trading readiness, calculate accounting, or perform auto-remediation.

NautilusTrader remains the sole execution, order, position, portfolio, and
native-risk authority. PF7.1 remains the versioned projection and receipt
envelope authority. PF7.2/PF7.3 add no parallel authority and no database
schema.

## Normative machine-readable contract

<!-- V4_PF7_OPERATIONAL_CONTROLS_CONTRACT_V1_BEGIN -->
```json
{
  "contract": "V4-PF7.2/PF7.3",
  "schema_version": "1.0.0",
  "status": "offline_fixture_only",
  "authority": {
    "requirements": ["SEC-01", "API-01", "OBS-01", "INF-01"],
    "runtime_effect": false,
    "venue_mutation": false,
    "auto_remediation": false,
    "route_registration": false,
    "database_access": false,
    "credential_access": false,
    "process_control": false,
    "accounting_calculation": false,
    "fixture": "tests/v4/fixtures/pf7_operational_controls_cases.json",
    "implementation": "nui/sdk/operational_controls_contract.py"
  },
  "security": {
    "server_side_enforcement": true,
    "distinct_principals": true,
    "distinct_scopes": true,
    "session_httponly": true,
    "tls_required": true,
    "csrf_protection": true,
    "reauthentication_for_sensitive_actions": true,
    "two_person_controls": true,
    "authorization_profile": "pf7.2-bound-target/2",
    "principal_matrix": "PF1.3 rbac.role_scope_action_matrix",
    "independent_expected_target": true,
    "subject_id_required": true,
    "approval_binding": ["subject_id", "operation_id", "action", "target_key", "target"],
    "two_person_actions": [
      "authority_transfer",
      "restore",
      "remove_or_undeploy",
      "force_exit_or_flatten",
      "credential_rotation"
    ],
    "immutable_container_target": true,
    "target_binding_fields": [
      "project_id",
      "container_id",
      "image_digest",
      "labels"
    ],
    "arbitrary_name_target": "DENY",
    "proxy_verbs": ["GET", "HEAD"],
    "js_visible_token": false,
    "durable_recovery_operation": true,
    "manager_restart_behavior": "resume_or_unknown",
    "case_ids": [
      "allow_scoped_pause",
      "deny_scope_mismatch",
      "deny_client_only_policy",
      "deny_session_proof",
      "allow_two_person_restore",
      "deny_incomplete_two_person",
      "deny_self_approval",
      "deny_arbitrary_container_name",
      "deny_unapproved_proxy_verb",
      "deny_js_token",
      "deny_non_durable_recovery"
    ]
  },
  "observability": {
    "probes": ["liveness", "readiness", "trading_readiness"],
    "complete_service_inventory": true,
    "complete_strategy_inventory": true,
    "freshness_dimensions": [
      "command",
      "recovery",
      "accounting",
      "market_data"
    ],
    "operational_dimensions": ["backup", "disk", "rate", "authority"],
    "operational_evidence_typed": true,
    "freshness_limits_exclusive_seconds": {"command": 30, "recovery": 30, "accounting": 30, "market_data": 60},
    "backup_max_age_seconds": 86400,
    "disk_headroom_min_percent": 30,
    "used_budget_fraction_exclusive_max": 1,
    "authority_lease_max_age_exclusive_ms": 30000,
    "independently_expected_strategy_generations": true,
    "unknown_is_not_fresh": true,
    "delivery_required": true,
    "acknowledgement_required": true,
    "escalation_required_for_critical": true,
    "delivery_failure_blocks_activation": true,
    "unsafe_auto_remediation": false,
    "case_ids": [
      "ready_complete_snapshot",
      "deny_incomplete_inventory",
      "deny_probe_state_incomplete",
      "deny_stale_freshness",
      "deny_unknown_operational_state",
      "deny_unsafe_auto_remediation_policy",
      "critical_alert_verified",
      "delivery_failure_blocks_activation",
      "missing_acknowledgement",
      "critical_escalation_failure",
      "unsafe_alert_handler_denied"
    ]
  },
  "fixture_case_families": [
    "security_cases",
    "health_cases",
    "alert_cases"
  ]
}
```
<!-- V4_PF7_OPERATIONAL_CONTROLS_CONTRACT_V1_END -->

## PF7.2 security semantics

The bound-target profile rejects legacy requests lacking separately
supplied server target evidence. The PF1.3 role/scope/action matrix
is normative. The principal field denotes the server-established role;
subject_id identifies its actor, not a display name. The caller supplies
a trusted expected_target scoped to that actor, independently of the
request. A true match flag cannot replace it. This profile is for ordinary
JSON objects with duplicate keys already rejected, two exact synthetic
labels (account_uid, strategy_id), a 64-character lowercase hexadecimal
container ID and a sha256: digest with 64 lowercase hexadecimal digits.
Use canonical, externally resolved, lowercase ASCII IDs. Each approval
binds the requesting subject, operation ID, action, project/container
key and complete target. Unclassified actions are denied. An ALLOW
tests only RBAC consistency; it cannot approve lifecycle policy, verify
identity or freshness, confer a grant, or enable any command.

The pure evaluator accepts a proposed action plus already-observed policy,
scope, target, session, approval, and durable-operation evidence. It returns an
explicit `ALLOW` or typed `DENY` record. A denial is never converted into a
client-side success, and a client-only claim is never treated as authorization.

Sensitive actions require recent reauthentication, TLS, an HttpOnly session,
valid CSRF evidence, and session rotation on authentication or privilege
change. Container actions bind to project, immutable container ID, image
digest, and labels. A human-readable container name without that binding is
denied. Two-person actions require distinct approver and approval identities,
with each approval bound to the requested action and immutable target and with
self-approval denied. Recovery operations must remain durable across manager
restart or remain explicitly unknown; a lost process-local operation is denied.

The static contract does not implement any of those server-side mechanisms. It
only prevents later integration from claiming evidence that is absent.

## PF7.3 health and alert semantics

Liveness, service readiness, and trading readiness are separate probe results.
The snapshot is incomplete if any declared service or strategy is absent from
the observed inventory. Command, recovery, accounting, and market-data
freshness are separate dimensions; stale, unknown, or error evidence denies
entry readiness. Backup, disk, rate-budget, and authority-lease state must be
known before readiness can be allowed, and known backup age, disk headroom,
rate budget and authority lease values must be typed and bounded.

For positive synthetic readiness require a manager and exactly one
`runner:<strategy>` per strategy in a nonempty inventory. Supply
`expected_generations` independently of the observed snapshot. Require
matching positive integer generations for every strategy, current lease
state, renewal no later than capture and less than 30 seconds old, and
expiry strictly after capture. Command/recovery/accounting age must be
under 30 seconds; market data under 60. The PF1.3 synthetic backup bound
is inclusive at 86400 seconds, disk headroom at least 30%, and the rate
fraction is explicitly used capacity below 1. No clock reading, lease
operation, identity attestation or grant occurs. These fixture checks
do not replace release monitoring, RPO evidence or live admission.

Alert receipts preserve unique delivery-attempt receipt identities,
acknowledgement deadline/status, and escalation outcomes. Required delivery
failure, missing acknowledgement, absent/failed critical escalation, or an
unsafe auto-remediation policy denies activation. The evaluator never
delivers, acknowledges, escalates, restarts, flattens, resumes, or repairs
anything.

## Evidence and rollback

The fixture and focused test are the acceptance evidence for this static batch.
The governance lane must run the focused test together with the existing
source-lock and documentation checks. Rollback removes only the additive
module, fixture, test, specification, plan, governance selection, README link,
fleet-lock hashes, and coordinator records. No runtime state exists to restore.

PF8, route activation, authentication/RBAC integration, health/alert delivery
integration, database/DDL, credentials, venues, Docker, release, deployment,
strategy qualification, production mutation, and cutover remain separately
gated.

## §20.64 — alert evidence chronology

Use the exact v1 record shapes. Do not discard extra alert IDs or
conflicting remediation fields when projecting a receipt. Alert,
channel, delivery and recipient identifiers are nonempty, printable
and already trimmed. Both capture and acknowledgement deadline must
be at or after alert creation. Timestamps are nonnegative integers
through 2^53−1. Capture after a deadline does not establish when an
acknowledgement occurred. No acknowledgement timestamp is inferred.

For critical alerts, require at least one escalation and a delivered
result for every recorded escalation. A simultaneous not_required
cannot replace proof. No actual delivery, acknowledgement or escalation
occurs; a positive synthetic receipt is not permission to operate.

### §20.53.1 — Target placeholders

Reject an all-zero container identifier or all-zero image SHA-256 in
either inventory or request. Identical placeholders across every approval
do not constitute an immutable target. Other leading zeros remain valid;
a well-formed identifier alone is not sufficient for authorization.

### §20.54.2 — Inventory and probe consistency

Only nonempty printable service and strategy identifiers with no exterior
whitespace can support readiness. Matching inventories do not correct
malformed identifiers. The v1 probe set is exactly liveness, readiness
and trading_readiness; an extra probe invalidates the readiness proof
regardless of its state.

### §20.54.3 — One health observation

Read the capture timestamp, freshness and operations evidence, nested
leases and independent expected generations once per field. Use the same
values for validation, admission and the emitted receipt. In particular,
a lease expiring at the reported capture is not current. Never overwrite
a repeated mapping field with a later, more favorable value. Cyclic
mapping evidence is invalid.

This is a consistency check on supplied evidence. It neither samples
a real clock nor makes separate producers atomic. The producer must
still establish one authoritative capture and an independent generation
source. No synthetic decision can renew a lease or enable trading.

The capture includes inventory sequences. A shared mapping or sequence
has one observation per evaluation, even if reused by several strategies.
Copy each distinct container once. Reject active cycles, including those
through sequences. V1 permits at most five nested containers, counting
the request, operations, authority, leases and one strategy record.
Apply that limit to every path, including reused subtrees. Scalar fields
do not add a level. This bounds traversal by distinct containers and
their fields, not by repeated expansion of shared branches.

### §20.64.1 — Policy and alert evidence snapshots

Use the same bounded first observation rule as §20.54.3 for policy,
the independently supplied target and alert evidence. Read each
mapping or sequence once per evaluation. Detach nested records as
delivered. Repeated keys, cycles and paths beyond the five-container
v1 bound are invalid, even when the final field would permit an action.
Do not promote a mapping view to a plain immutable target or label set.
The session, actor, operation, approvals and target in a decision must
reflect the observations checked. A pending acknowledgement cannot
be upgraded by a later read of another field. Reject duplicates at JSON
decoding too; a mapping cannot recover discarded pairs.

The caller still supplies independent trusted target evidence and a
consistent upstream observation. This is not authentication, delivery,
acknowledgement, escalation or permission to activate anything.

Apply the plain target and label check to every bound approval too.
When projecting a target or label mapping view, preserve the identity
fields and mark the non-plain binding with invalid_evidence set to
non_plain_target (retain an existing extra field of that name).
The extra field prevents a JSON round trip from turning this rejected
shape into an exact v1 target. Never use a receipt as independent target
evidence, even when its shape is valid.

Detach the target and approval collection as a single graph. Preserve
shared targets and shared subtrees in memory, including on denial.
The receipt must not retain mutable references to the supplied evidence.
JSON serialization does not preserve object sharing.

### §20.64.2 — Closed request and policy records

The v1 policy and health requests, including the policy session and
operation objects, accept only the fields of the corresponding fixture
inputs. Reject extra fields as malformed, even when they match existing
values. Do not silently project away a contrary decision, session expiry,
operation target or auto-remediation claim. Independent expected_target
and expected_generations belong only in the separate evaluator arguments.

A missing actor still denies scope. Extra probe names still produce the
typed incomplete-probe denial. Neither the receipt nor a client-supplied
field replaces independent evidence. No policy or health check activates
a service or authorizes an operation.
