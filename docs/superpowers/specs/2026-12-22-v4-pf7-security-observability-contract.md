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
