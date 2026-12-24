"""Static checks for PF1.3 RBAC and actuator controls."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "docs/superpowers/specs/2026-12-08-v4-pf1-operational-control-contract.md"
CONTRACT_MARKER = "PF1_OPERATIONAL_CONTROL_CONTRACT_V1"

EXPECTED_CASE_IDS = {
    "rbac.distinct_principals_and_scopes",
    "rbac.server_side_enforcement",
    "rbac.httponly_csrf_reauth",
    "rbac.two_person_controls",
    "rbac.immutable_container_target",
    "rbac.arbitrary_name_stop_denied",
    "rbac.proxy_verbs_minimized",
    "rbac.no_js_visible_token",
}

EXPECTED_CASES = {
    "rbac.distinct_principals_and_scopes": {
        "required_evidence": ["principal_identity", "scope_match", "server_decision"],
        "outcome": "DENY_SCOPE_MISMATCH",
    },
    "rbac.server_side_enforcement": {
        "required_evidence": ["server_policy_evaluation", "authorization_receipt"],
        "outcome": "DENY_CLIENT_ONLY_AUTHORIZATION",
    },
    "rbac.httponly_csrf_reauth": {
        "required_evidence": ["session_flags", "csrf_check", "reauthentication_time"],
        "outcome": "DENY_SESSION_OR_CSRF_OR_REAUTH_FAILURE",
    },
    "rbac.two_person_controls": {
        "required_evidence": ["distinct_approvers", "independent_approval_records"],
        "outcome": "DENY_INCOMPLETE_TWO_PERSON_APPROVAL",
    },
    "rbac.immutable_container_target": {
        "required_evidence": [
            "container_id",
            "image_digest",
            "labels",
            "scope_binding",
        ],
        "outcome": "DENY_TARGET_MISMATCH",
    },
    "rbac.arbitrary_name_stop_denied": {
        "required_evidence": ["immutable_target_lookup", "scope_binding"],
        "outcome": "DENY_ARBITRARY_NAME_TARGET",
    },
    "rbac.proxy_verbs_minimized": {
        "required_evidence": ["proxy_verb_policy", "request_verb"],
        "outcome": "DENY_UNAPPROVED_PROXY_VERB",
    },
    "rbac.no_js_visible_token": {
        "required_evidence": [
            "response_headers",
            "cookie_flags",
            "browser_storage_inventory",
        ],
        "outcome": "DENY_TOKEN_EXPOSURE",
    },
}

EXPECTED_GUARDS = {
    "rbac.distinct_principals_and_scopes": {
        "must_not": ["dispatch_new_entry", "auto_resume", "client_only_authorization"],
        "requirements": ["SEC-01", "API-01"],
    },
    "rbac.server_side_enforcement": {
        "must_not": ["dispatch_new_entry", "auto_resume", "client_only_authorization"],
        "requirements": ["SEC-01", "API-01"],
    },
    "rbac.httponly_csrf_reauth": {
        "must_not": ["dispatch_new_entry", "auto_resume", "bypass_session_controls"],
        "requirements": ["SEC-01", "API-01"],
    },
    "rbac.two_person_controls": {
        "must_not": ["dispatch_new_entry", "auto_resume", "single_person_approval"],
        "requirements": ["SEC-01", "API-01"],
    },
    "rbac.immutable_container_target": {
        "must_not": ["dispatch_new_entry", "auto_resume", "mutable_target_fallback"],
        "requirements": ["SEC-01", "INF-01"],
    },
    "rbac.arbitrary_name_stop_denied": {
        "must_not": ["dispatch_new_entry", "auto_resume", "arbitrary_name_stop"],
        "requirements": ["SEC-01", "INF-01"],
    },
    "rbac.proxy_verbs_minimized": {
        "must_not": ["dispatch_new_entry", "auto_resume", "mutating_proxy_verb"],
        "requirements": ["SEC-01", "INF-01"],
    },
    "rbac.no_js_visible_token": {
        "must_not": ["dispatch_new_entry", "auto_resume", "js_visible_token"],
        "requirements": ["SEC-01", "API-01"],
    },
}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        assert key not in result, f"duplicate PF1.3 JSON key: {key}"
        result[key] = value
    return result


def _contract() -> dict[str, Any]:
    assert SPEC.is_file(), f"missing PF1.3 contract: {SPEC.relative_to(REPO)}"
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {CONTRACT_MARKER} JSON block"
    return json.loads(matches[0], object_pairs_hook=_no_duplicate_keys)


def test_rbac_controls_are_server_enforced_and_least_privilege() -> None:
    rbac = _contract()["rbac"]

    assert rbac["controls"] == {
        "distinct_principals": True,
        "distinct_scopes": True,
        "server_side_enforcement": True,
        "session_httponly": True,
        "csrf_protection": True,
        "reauthentication_for_sensitive_actions": True,
        "two_person_controls": True,
        "immutable_container_target": True,
        "arbitrary_name_stop": "DENY",
        "proxy_verbs": ["GET", "HEAD"],
        "js_visible_token": False,
        "tls_required": True,
        "session_rotation": "on_auth_and_privilege_change",
        "scope_binding_fields": [
            "principal",
            "account_uid",
            "strategy_id",
            "project_id",
            "container_id",
            "image_digest",
            "labels",
        ],
    }
    assert rbac["two_person_actions"] == [
        "authority_transfer",
        "restore",
        "remove_or_undeploy",
        "force_exit_or_flatten",
        "credential_rotation",
    ]
    assert rbac["role_scope_action_matrix"] == [
        {
            "principal": "viewer",
            "scope": "declared_read_scope",
            "actions": ["GET", "HEAD"],
        },
        {
            "principal": "operator",
            "scope": "assigned_strategy_scope",
            "actions": ["pause", "resume", "reduce"],
        },
        {
            "principal": "recovery_operator",
            "scope": "assigned_recovery_scope",
            "actions": ["reconcile", "restore_prepare"],
        },
        {
            "principal": "authority_operator",
            "scope": "assigned_authority_scope",
            "actions": ["authority_transfer"],
        },
        {
            "principal": "restore_operator",
            "scope": "assigned_restore_scope",
            "actions": ["restore"],
        },
        {
            "principal": "incident_operator",
            "scope": "assigned_strategy_scope",
            "actions": ["remove_or_undeploy", "force_exit_or_flatten"],
        },
        {
            "principal": "credential_admin",
            "scope": "assigned_account_scope",
            "actions": ["credential_rotation"],
        },
        {
            "principal": "approver",
            "scope": "separate_approval_scope",
            "actions": ["approve_two_person_action"],
        },
    ]
    assert rbac["deny_matrix"] == [
        {"condition": "arbitrary_container_name", "outcome": "DENY"},
        {"condition": "client_only_claim", "outcome": "DENY"},
        {"condition": "missing_httponly_csrf_reauth", "outcome": "DENY"},
    ]

    cases = rbac["cases"]
    assert len(cases) == len(EXPECTED_CASE_IDS)
    assert {case["id"] for case in cases} == EXPECTED_CASE_IDS
    for case in cases:
        assert set(case) == {
            "id",
            "trigger",
            "required_evidence",
            "outcome",
            "input",
            "expected",
            "must_not",
            "requirements",
            "mutates_venue",
            "auto_remediation",
        }
        expected = EXPECTED_CASES[case["id"]]
        assert case["required_evidence"] == expected["required_evidence"]
        assert case["outcome"] == expected["outcome"]
        assert case["input"] == {"trigger": case["trigger"]}
        assert case["expected"] == {
            "entry_admission": "DENY",
            "outcome": expected["outcome"],
        }
        guard = EXPECTED_GUARDS[case["id"]]
        assert case["must_not"] == guard["must_not"]
        assert case["requirements"] == guard["requirements"]
        assert set(case["requirements"]) <= set(
            _contract()["authority"]["requirements"]
        )
        assert case["mutates_venue"] is False
        assert case["auto_remediation"] is False
