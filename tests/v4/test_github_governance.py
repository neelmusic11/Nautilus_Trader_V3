from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml


REPO = Path(__file__).resolve().parents[2]
CI = REPO / ".github/workflows/ci.yml"
RELEASE = REPO / ".github/workflows/release.yml"
CODEOWNERS = REPO / ".github/CODEOWNERS"
DEPENDENCIES = REPO / ".github/workflow-dependencies.json"
GOVERNANCE = REPO / ".github/governance/platform-policy.json"
BRANCH_RULESET = REPO / ".github/governance/branch-ruleset.json"
BRANCH_BOOTSTRAP_RULESET = REPO / ".github/governance/branch-ruleset-bootstrap.json"
TAG_IMMUTABILITY_RULESET = REPO / ".github/governance/tag-immutability-ruleset.json"
TAG_CREATION_RULESET = REPO / ".github/governance/tag-creation-ruleset.json"
GOVERNANCE_BOOTSTRAP = REPO / ".github/governance/governance-bootstrap.json"
BOOTSTRAP_AFTER_EVIDENCE = (
    REPO
    / "docs/sys_docs/_evidence/2026-12-03-v4-2a7/"
    / "github-governance-bootstrap-after.json"
)
FINAL_AFTER_EVIDENCE = (
    REPO / ".github/governance/evidence/github-governance-after.json"
)
STRATEGY_AFTER_EVIDENCE = (
    REPO
    / "docs/sys_docs/_evidence/2026-12-03-v4-2a7/"
    / "strategy-github-governance-after.json"
)
FINAL_DATED_AFTER_EVIDENCE = (
    REPO
    / "docs/sys_docs/_evidence/2026-12-03-v4-2a7/"
    / "github-governance-final-after.json"
)
FLEET_LOCK = REPO / "config/v4/fleet.lock.yaml"

LEGACY_BASELINE_COMMIT = "6459d02e87c91940a77d3e11556e36595e1b28d8"
REVIEWER_LOGIN = "msaineelesh"
REVIEWER_ID = 360517431
DEPLOYER_LOGIN = "neelmusic11"
DEPLOYER_ID = 212898828
MAINTENANCE_V3_SOURCE_COMMIT = "b73eb8a54ec4bf3be64b240f77292366b5d72886"
DRILL_REF_NAMESPACE = "refs/tags/governance-drill/*"
DRILL_RULESET_NAME = "Temporary governance drill tag controls"
UPSTREAM_COMMIT = "076fe374f769ab65654aa5d472f8970ae47607eb"
UPSTREAM_TAG = "v1.224.0"
ACTION_PINS = {
    "actions/attest-build-provenance": "ef244123eb79f2f7a7e75d99086184180e6d0018",
    "actions/checkout": "11d5960a326750d5838078e36cf38b85af677262",
    "actions/download-artifact": "d3f86a106a0bac45b974a628896c90dbdf5c8093",
    "actions/setup-python": "a26af69be951a213d495a4c3e4e4022e16d87065",
    "actions/upload-artifact": "ea165f8d65b6e75b540449e92b4886f43607fa02",
    "docker/build-push-action": "10e90e3645eae34f1e60eeb005ba3a3d33f178e8",
    "docker/login-action": "c94ce9fb468520275223c153574b00df6fe4bcc9",
    "docker/metadata-action": "c299e40c65443455700f0fdfc63efafe5b349051",
    "docker/setup-buildx-action": "8d2750c68a42422c14e847fe6c8ac0403b4cbd6f",
    "docker/setup-qemu-action": "c7c53464625b32c7a7e944ae62b3e17d2b600130",
    "softprops/action-gh-release": "3bb12739c298aeb8a4eeaf626c5b8d85266b0e65",
}
REQUIRED_BRANCHES = {
    "main",
    "maintenance/v3",
    "release/v3.*",
    "release/v4.*",
}
REQUIRED_CONTEXTS = {
    "Classify baseline v2 CI route",
    "Lint scripts + compose",
    "Migration test suite",
    "Accounting release contract",
}
PERMANENT_TAG_REFS = {"refs/tags/v3.*", "refs/tags/v4.*"}
REQUIRED_CODEOWNER_PATHS = {
    "/.github/",
    "/MIGRATION/",
    "/alembic/",
    "/config/",
    "/deploy/",
    "/docker-compose*.yml",
    "/installer/",
    "/nautilus_core/",
    "/ntv3/",
    "/nui/db/",
    "/nui/manager/",
    "/nui/manager/routers/",
    "/nui/manager/static/",
    "/nui/sdk/",
    "/ops/",
    "/postgres/",
    "/runner/",
    "/scripts/",
    "/strategies.d/",
    "/tests/",
    "/tests/accounting/",
    "/tests/ui/",
    "/tests/v4/",
}
ISOLATED_ACCOUNTING_FIXTURES = (
    "tests/accounting/test_release_lane.py::test_phase3_rejects_unverifiable_strategy_status_before_running",
    "tests/accounting/test_release_lane.py::test_phase3_evidence_names_task31_through_task35_collected_scope",
    "tests/accounting/test_release_lane.py::test_strategy_checkout_must_be_clean_immediately_before_tests",
    "tests/accounting/test_release_lane.py::test_strategy_status_error_before_tests_is_unverified",
    "tests/accounting/test_release_lane.py::test_strategy_head_change_before_tests_fails_binding",
    "tests/accounting/test_release_lane.py::test_strategy_head_change_after_tests_fails_binding",
    "tests/accounting/test_release_lane.py::test_strategy_failure_still_records_stable_tested_sha",
)


def _workflow(path: Path) -> dict:
    loaded = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert isinstance(loaded, dict)
    return loaded


def _json(path: Path) -> dict:
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _steps(workflow: dict) -> list[dict]:
    return [
        step
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if isinstance(step, dict)
    ]


def _run_classifier_for_pull_request(base_ref: str) -> str:
    workflow = _workflow(CI)
    classifier = next(
        step
        for step in workflow["jobs"]["baseline-route"]["steps"]
        if step.get("id") == "classify"
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    environment = os.environ.copy()
    environment.update(
        {
            "EVENT_NAME": "pull_request",
            "EVENT_REF": "refs/pull/1/merge",
            "EVENT_REPOSITORY": "neelmusic11/Nautilus_Trader_V3",
            "EVENT_BEFORE": "",
            "EVENT_AFTER": "",
            "PR_BASE_REF": base_ref,
            "PR_BASE_SHA": head,
            "PR_BASE_REPOSITORY": "neelmusic11/Nautilus_Trader_V3",
            "PR_HEAD_REF": "codex/nt-v4-github-governance",
            "PR_HEAD_SHA": head,
            "PR_HEAD_REPOSITORY": "neelmusic11/Nautilus_Trader_V3",
            "M2A_ROUTE": "false",
            "GITHUB_OUTPUT": "/dev/stdout",
        }
    )
    result = subprocess.run(
        ["bash", "-c", classifier["run"]],
        cwd=REPO,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _run_manual_release_resolver(
    tmp_path: Path,
    *,
    dispatch_tag: str,
    github_ref: str,
) -> subprocess.CompletedProcess[str]:
    workflow = _workflow(RELEASE)
    resolver = next(
        step
        for step in workflow["jobs"]["prepare"]["steps"]
        if step.get("id") == "meta"
    )
    script = resolver["run"].replace(
        "${{ github.event_name }}",
        "workflow_dispatch",
    )
    environment = os.environ.copy()
    environment.update(
        {
            "DISPATCH_TAG": dispatch_tag,
            "GITHUB_OUTPUT": str(tmp_path / "github-output"),
            "GITHUB_REF": github_ref,
        }
    )
    return subprocess.run(
        ["bash", "-c", script],
        cwd=REPO,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )


def test_checked_platform_policy_binds_verified_distinct_github_identities() -> None:
    policy = _json(GOVERNANCE)

    assert policy["schema_version"] == "nt-v4-github-governance/v1"
    assert policy["repository"] == "neelmusic11/Nautilus_Trader_V3"
    assert policy["visibility"] == "public"
    assert policy["default_branch"] == "main"
    assert policy["merge_methods"] == {
        "allow_merge_commit": True,
        "allow_rebase_merge": False,
        "allow_squash_merge": False,
        "delete_branch_on_merge": True,
    }
    assert policy["actions"] == {
        "allowed_actions": "selected",
        "default_workflow_permissions": "read",
        "github_owned_allowed": False,
        "patterns_allowed": sorted(
            f"{name}@{commit}" for name, commit in ACTION_PINS.items()
        ),
        "sha_pinning_required": True,
        "verified_allowed": False,
        "workflows_can_approve_pull_requests": False,
    }
    assert policy["security_and_analysis"] == {
        "secret_scanning": "enabled",
        "secret_scanning_push_protection": "enabled",
    }
    assert policy["immutable_releases"] is True
    assert policy["codeowners"] == {
        "required_reviewer_login": REVIEWER_LOGIN,
    }
    drill = policy["governance_drill"]
    assert drill["ref_namespace"] == DRILL_REF_NAMESPACE
    assert drill["release_tag_namespaces_excluded"] == [
        "refs/tags/v3.*",
        "refs/tags/v4.*",
    ]
    assert drill["modifies_permanent_rulesets"] is False
    assert drill["temporary_ruleset_template"] == {
        "bypass_actors": [
            {
                "actor_id": None,
                "actor_type": "User",
                "bypass_mode": "always",
            }
        ],
        "conditions": {
            "ref_name": {"exclude": [], "include": [DRILL_REF_NAMESPACE]}
        },
        "enforcement": "active",
        "name": DRILL_RULESET_NAME,
        "rules": [
            {"type": "creation"},
            {
                "parameters": {"update_allows_fetch_and_merge": False},
                "type": "update",
            },
            {"type": "deletion"},
            {"type": "required_signatures"},
        ],
        "target": "tag",
    }
    assert policy["release_environment"] == {
        "can_admins_bypass": False,
        "deployment_branch_policies": [{"name": "v3.*", "type": "tag"}],
        "deployment_branch_policy": {
            "custom_branch_policies": True,
            "protected_branches": False,
        },
        "prevent_self_review": True,
        "reviewer_login": REVIEWER_LOGIN,
    }
    assert policy["tag_creation_authority"] == {
        "actor_id": DEPLOYER_ID,
        "actor_type": "User",
        "login": DEPLOYER_LOGIN,
        "state": "configured",
    }
    assert policy["independent_reviewer"] == {
        "actor_id": REVIEWER_ID,
        "actor_type": "User",
        "login": REVIEWER_LOGIN,
        "minimum_repository_permission": "write",
        "state": "configured",
    }
    assert policy["tag_signature_semantics"] == {
        "annotated_tag_object_signature": "not_verified",
        "governance_drill_proves": [
            "controlled_creation",
            "unsigned_target_commit_denial",
        ],
        "release_blocker": "annotated_tag_signature_not_verified",
        "required_signatures_rule_scope": "target_commit",
        "v3_prepare_ancestry_proof": "maintenance/v3",
    }
    assert policy["unresolved_fields"] == []
    assert policy["tag_creation_authority"]["actor_id"] != policy[
        "independent_reviewer"
    ]["actor_id"]


def test_rulesets_protect_development_release_and_tag_refs_without_broad_bypass() -> None:
    branch = _json(BRANCH_RULESET)
    assert branch["target"] == "branch"
    assert branch["enforcement"] == "active"
    assert branch["bypass_actors"] == []
    assert set(branch["conditions"]["ref_name"]["include"]) == {
        f"refs/heads/{name}" for name in REQUIRED_BRANCHES
    }
    rules = {rule["type"]: rule.get("parameters") for rule in branch["rules"]}
    assert {"deletion", "non_fast_forward", "pull_request", "required_status_checks"} <= set(rules)
    assert rules["pull_request"] == {
        "allowed_merge_methods": ["merge"],
        "dismiss_stale_reviews_on_push": True,
        "require_code_owner_review": True,
        "require_last_push_approval": True,
        "required_approving_review_count": 1,
        "required_review_thread_resolution": True,
    }
    checks = rules["required_status_checks"]
    assert checks["do_not_enforce_on_create"] is False
    assert checks["strict_required_status_checks_policy"] is True
    assert {item["context"] for item in checks["required_status_checks"]} == REQUIRED_CONTEXTS
    assert {item["integration_id"] for item in checks["required_status_checks"]} == {15368}

    bootstrap_branch = _json(BRANCH_BOOTSTRAP_RULESET)
    assert bootstrap_branch["target"] == "branch"
    assert bootstrap_branch["enforcement"] == "active"
    assert bootstrap_branch["bypass_actors"] == []
    bootstrap_checks = next(
        rule["parameters"]
        for rule in bootstrap_branch["rules"]
        if rule["type"] == "required_status_checks"
    )
    assert bootstrap_checks == {
        **checks,
        "do_not_enforce_on_create": True,
    }

    immutable_tags = _json(TAG_IMMUTABILITY_RULESET)
    assert immutable_tags["target"] == "tag"
    assert immutable_tags["enforcement"] == "active"
    assert immutable_tags["bypass_actors"] == []
    assert "target commit" in immutable_tags["name"].lower()
    assert "signed release tags" not in immutable_tags["name"].lower()
    assert set(immutable_tags["conditions"]["ref_name"]["include"]) == (
        PERMANENT_TAG_REFS
    )
    assert immutable_tags["rules"] == [
        {"type": "deletion"},
        {
            "parameters": {"update_allows_fetch_and_merge": False},
            "type": "update",
        },
        {"type": "required_signatures"},
    ]

    creation = _json(TAG_CREATION_RULESET)
    assert creation["target"] == "tag"
    assert creation["enforcement"] == "active"
    assert creation["name"] == "Release tag creation authority"
    assert creation["rules"] == [{"type": "creation"}]
    assert creation["bypass_actors"] == [
        {
            "actor_id": DEPLOYER_ID,
            "actor_type": "User",
            "bypass_mode": "always",
        }
    ]
    assert set(creation["conditions"]["ref_name"]["include"]) == PERMANENT_TAG_REFS
    assert DRILL_REF_NAMESPACE not in {
        pattern
        for ruleset in (creation, immutable_tags)
        for pattern in ruleset["conditions"]["ref_name"]["include"]
    }


def test_bootstrap_plan_records_completed_governance_transition() -> None:
    bootstrap = _json(GOVERNANCE_BOOTSTRAP)

    assert bootstrap["schema_version"] == "nt-v4-github-governance-bootstrap/v1"
    assert bootstrap["state"] == "governance_applied_drill_verified_release_ineligible"
    expected_actions = [
        "resolve_exact_user_ids",
        "record_preexisting_maintenance_v3_source",
        "apply_bootstrap_branch_ruleset",
        "verify_maintenance_v3_source_commit_after_protection",
        "backport_source_and_governance",
        "verify_required_checks_on_final_backport",
        "update_bootstrap_ruleset_in_place_to_final",
        "materialize_release_environment",
        "create_release_tag_deployment_policy",
        "activate_exact_user_tag_creation_ruleset",
        "run_non_release_governance_drill",
    ]
    assert bootstrap["completed_steps"] == expected_actions
    assert bootstrap["designated_deployer"] == {
        "actor_id": DEPLOYER_ID,
        "actor_type": "User",
        "login": DEPLOYER_LOGIN,
        "state": "configured",
    }
    assert bootstrap["independent_reviewer"] == {
        "actor_id": REVIEWER_ID,
        "actor_type": "User",
        "login": REVIEWER_LOGIN,
        "state": "configured",
    }
    assert bootstrap["branch_creation"] == {
        "bootstrap_ruleset_path": (
            ".github/governance/branch-ruleset-bootstrap.json"
        ),
        "finalization": {
            "action": "update_bootstrap_ruleset_in_place",
            "after": "source_and_governance_backport",
            "recorded_ruleset_id_source": "recorded_bootstrap_branch_ruleset_id",
        },
        "final_ruleset_path": ".github/governance/branch-ruleset.json",
        "maintenance_v3_source": {
            "expected_commit": MAINTENANCE_V3_SOURCE_COMMIT,
            "read_back": {
                "endpoint": (
                    "/repos/neelmusic11/Nautilus_Trader_V3/"
                    "git/ref/heads/maintenance/v3"
                ),
                "json_pointer": "/object/sha",
                "method": "GET",
                "must_equal": MAINTENANCE_V3_SOURCE_COMMIT,
            },
            "ref": "refs/heads/maintenance/v3",
        },
        "protected_refs": sorted(REQUIRED_BRANCHES),
        "pre_protection_creation": {
            "actor": {
                "database_id": DEPLOYER_ID,
                "login": DEPLOYER_LOGIN,
            },
            "created_at": "2026-12-02T17:02:22Z",
            "disposition": "protect_before_any_backport",
            "observed_commit": MAINTENANCE_V3_SOURCE_COMMIT,
            "ref": "refs/heads/maintenance/v3",
            "risk": "unprotected_ref_created_before_bootstrap",
            "rulesets_observed": [],
        },
        "state": "existing_protected_exact_source_verified",
    }
    evidence_bytes = BOOTSTRAP_AFTER_EVIDENCE.read_bytes()
    assert bootstrap["bootstrap_application"] == {
        "evidence": {
            "path": (
                "docs/sys_docs/_evidence/2026-12-03-v4-2a7/"
                "github-governance-bootstrap-after.json"
            ),
            "sha256": hashlib.sha256(evidence_bytes).hexdigest(),
        },
        "payload": {
            "path": ".github/governance/branch-ruleset-bootstrap.json",
            "sha256": "cec528b1b453699ab047cf4724cf72070142024f16f55f90fee322b07de6028b",
        },
        "recorded_bootstrap_branch_ruleset_id": 28648676,
        "state": "applied_and_verified",
    }
    evidence = json.loads(evidence_bytes)
    assert evidence["schema_version"] == (
        "nt-v4-github-governance-bootstrap-evidence/v1"
    )
    assert evidence["phase"] == "bootstrap_after"
    assert evidence["repository"]["full_name"] == (
        "neelmusic11/Nautilus_Trader_V3"
    )
    assert evidence["repository"]["id"] == 1220550993
    assert evidence["repository"]["visibility"] == "public"
    ruleset = evidence["repository"]["bootstrap_ruleset"]
    assert ruleset["id"] == 28648676
    assert ruleset["name"] == "Bootstrap protected development and release branches"
    assert ruleset["target"] == "branch"
    assert ruleset["enforcement"] == "active"
    assert ruleset["bypass_actors"] == []
    assert ruleset["current_user_can_bypass"] == "never"
    assert set(ruleset["conditions"]["ref_name"]["include"]) == {
        f"refs/heads/{branch}" for branch in REQUIRED_BRANCHES
    }
    assert ruleset["conditions"]["ref_name"]["exclude"] == []
    assert ruleset["rules"] == [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {
            "parameters": {
                "allowed_merge_methods": ["merge"],
                "dismiss_stale_reviews_on_push": True,
                "require_code_owner_review": True,
                "require_extra_approval_for_unattributed_changes": True,
                "require_last_push_approval": True,
                "required_approving_review_count": 1,
                "required_review_thread_resolution": True,
                "required_reviewers": [],
            },
            "type": "pull_request",
        },
        {
            "parameters": {
                "do_not_enforce_on_create": True,
                "required_status_checks": [
                    {"context": context, "integration_id": 15368}
                    for context in [
                        "Classify baseline v2 CI route",
                        "Lint scripts + compose",
                        "Migration test suite",
                        "Accounting release contract",
                    ]
                ],
                "strict_required_status_checks_policy": True,
            },
            "type": "required_status_checks",
        },
    ]
    assert evidence["repository"]["protected_refs"] == {
        "main": {
            "protected": True,
            "sha": "31176d2b5eba2296f90227227a68d0dce847a92f",
        },
        "maintenance/v3": {
            "protected": True,
            "sha": MAINTENANCE_V3_SOURCE_COMMIT,
        },
    }
    assert bootstrap["final_checked_applicable_commit_sequence"] == [
        {
            "commit": MAINTENANCE_V3_SOURCE_COMMIT,
            "kind": "maintenance_v3_source",
            "order": 1,
            "state": "pinned",
        },
        {
            "commit": "d68654aa328a0f9445b8b2926b1f37630a091e4a",
            "feature_commit": "bf7460a6d1f9adc00cde29478a1a86d526e3bdb7",
            "kind": "source_and_governance_backport",
            "order": 2,
            "pull_request": 154,
            "state": "merged",
        },
        {
            "check_contexts": sorted(REQUIRED_CONTEXTS),
            "commit": "d68654aa328a0f9445b8b2926b1f37630a091e4a",
            "commit_source": "/final_checked_applicable_commit_sequence/1/commit",
            "conclusion": "success",
            "integration_id": 15368,
            "kind": "required_checks_on_final_backport",
            "order": 3,
            "run_id": 47110195929,
            "state": "verified",
        },
    ]
    drill = bootstrap["governance_drill"]
    assert drill["state"] == "completed_and_cleaned"
    assert drill["temporary_ruleset_id"] == 28660045
    assert drill["ref"] == "refs/tags/governance-drill/20261203T132439Z"
    assert drill["reviewer_denial"] == {
        "actor_database_id": REVIEWER_ID,
        "actor_identity_evidence": "operator_authenticated_request",
        "actor_login": REVIEWER_LOGIN,
        "attempted_target_commit": "bf7460a6d1f9adc00cde29478a1a86d526e3bdb7",
        "http_status": 422,
        "message": "Reference update failed",
        "request_id": "9A80:FFBFF:CC8E36:13461AE:6B117A33",
        "response_does_not_embed_actor_identity": True,
        "timestamp": "2026-12-03T14:18:28Z",
    }
    assert drill["designated_owner_creation"]["http_status"] == 201
    assert drill["designated_owner_creation"]["target_commit"] == (
        "d68654aa328a0f9445b8b2926b1f37630a091e4a"
    )
    assert drill["cleanup"] == {
        "no_workflow_runs_observed_after": "2026-12-03T14:18:00Z",
        "ref_absence_http_status": 404,
        "ref_delete_http_status": 204,
        "ruleset_absence_http_status": 404,
        "ruleset_delete_http_status": 204,
        "verified_at": "2026-12-03T14:22:27Z",
    }
    final_application = bootstrap["final_application"]
    assert final_application["branch_ruleset"] == {
        "database_id": 28648676,
        "path": ".github/governance/branch-ruleset.json",
        "sha256": hashlib.sha256(BRANCH_RULESET.read_bytes()).hexdigest(),
        "state": "applied_and_verified",
    }
    assert final_application["tag_creation_ruleset"]["database_id"] == 28659982
    assert final_application["tag_immutability_ruleset"]["database_id"] == 28659991
    assert final_application["release_environment"] == {
        "can_admins_bypass": False,
        "database_id": 29436650470,
        "deployment_policy_id": 69355297,
        "name": "release",
        "state": "applied_and_verified",
    }
    assert final_application["strict_after_evidence"] == {
        "path": ".github/governance/evidence/github-governance-after.json",
        "sha256": hashlib.sha256(FINAL_AFTER_EVIDENCE.read_bytes()).hexdigest(),
    }
    assert final_application["dated_after_evidence"] == {
        "path": (
            "docs/sys_docs/_evidence/2026-12-03-v4-2a7/"
            "github-governance-final-after.json"
        ),
        "sha256": hashlib.sha256(FINAL_DATED_AFTER_EVIDENCE.read_bytes()).hexdigest(),
    }
    assert [step["order"] for step in bootstrap["required_steps"]] == list(
        range(1, 12)
    )
    assert [step["state"] for step in bootstrap["required_steps"]] == [
        "completed"
    ] * 11
    assert [step["action"] for step in bootstrap["required_steps"]] == expected_actions


def test_final_governance_evidence_and_tag_creation_payload_are_materialized() -> None:
    evidence = _json(FINAL_AFTER_EVIDENCE)
    creation = _json(TAG_CREATION_RULESET)

    assert evidence["schema_version"] == "nt-v4-github-governance-evidence/v1"
    assert evidence["repository"] == {
        "database_id": 1220550993,
        "default_branch": "main",
        "full_name": "neelmusic11/Nautilus_Trader_V3",
        "visibility": "public",
    }
    assert evidence["release_environment"]["can_admins_bypass"] is False
    assert creation["enforcement"] == "active"
    assert creation["name"] == "Release tag creation authority"
    assert creation["bypass_actors"] == [
        {
            "actor_id": DEPLOYER_ID,
            "actor_type": "User",
            "bypass_mode": "always",
        }
    ]

    dated = _json(FINAL_DATED_AFTER_EVIDENCE)
    assert dated["schema_version"] == (
        "nt-v4-github-governance-final-after-evidence/v1"
    )
    assert dated["platform_protected_merge"] == {
        "approval": {
            "commit_sha": "bf7460a6d1f9adc00cde29478a1a86d526e3bdb7",
            "reviewer_login": REVIEWER_LOGIN,
            "state": "APPROVED",
            "submitted_at": "2026-12-03T12:53:00Z",
        },
        "base_sha": MAINTENANCE_V3_SOURCE_COMMIT,
        "feature_sha": "bf7460a6d1f9adc00cde29478a1a86d526e3bdb7",
        "merge_sha": "d68654aa328a0f9445b8b2926b1f37630a091e4a",
        "pull_request": 154,
    }
    assert dated["governance_drill"]["reviewer_denial"]["http_status"] == 422
    assert dated["governance_drill"]["owner_creation"]["http_status"] == 201
    assert dated["governance_drill"]["cleanup"] == {
        "ref_absent_http_status": 404,
        "ref_delete_http_status": 204,
        "ruleset_absent_http_status": 404,
        "ruleset_delete_http_status": 204,
        "temporary_resources_absent": True,
    }
    assert (
        dated["live_controls"]["release_environment"]["can_admins_bypass"]
        is False
    )
    assert dated["release_eligible"] is False
    assert dated["release_blockers"] == [
        "annotated_tag_signature_not_verified",
        "oci_images_not_built",
        "oci_sbom_attestation_roots_not_configured",
        "release_manifest_signer_not_configured",
    ]


def test_strategy_external_handoff_records_live_controls_and_evidence_limits() -> None:
    evidence = _json(STRATEGY_AFTER_EVIDENCE)

    assert evidence["schema_version"] == (
        "nt-v4-strategy-github-governance-after-evidence/v1"
    )
    assert evidence["repository"] == {
        "database_id": 1207710335,
        "default_branch": "main",
        "full_name": "neelmusic11/Nautilus_Strategies",
        "visibility": "public",
    }
    assert evidence["protected_merge"]["candidate_sha"] == (
        "9e7f8ecedf8c0ff3ff19082021095aa1457c59d2"
    )
    assert evidence["protected_merge"]["merge_sha"] == (
        "f3a6429f727a638028903244aacf3c619032609c"
    )
    assert evidence["protected_merge"]["tree_sha"] == (
        "0ebbf73b986cea75a1b0ce65f458b1af63641dc8"
    )
    assert evidence["ruleset_ids"] == {
        "branch": 28623568,
        "tag_creation": 28623569,
        "tag_immutability": 28623570,
    }
    assert evidence["release_eligible"] is False
    assert evidence["evidence_limits"] == [
        "historical_post_protection_get_response_not_retained",
        "immutable_releases_live_extra_control_not_declared_by_checked_policy",
        "strategy_governance_drill_not_executed",
    ]


def test_governance_drill_is_temporary_exact_user_and_self_cleaning() -> None:
    policy = _json(GOVERNANCE)
    drill = policy["governance_drill"]

    assert drill["claims"] == [
        "unauthorized_unverified_target_commit_creation_denied",
        "resolved_designated_user_created_ref_to_verified_target_commit",
        "recorded_temporary_ruleset_and_ref_removed",
    ]
    assert drill["release_eligible"] is False
    assert drill["release_workflow_triggered"] is False
    assert drill["modifies_permanent_rulesets"] is False
    assert drill["ref_namespace"] == DRILL_REF_NAMESPACE
    assert drill["release_tag_namespaces_excluded"] == [
        "refs/tags/v3.*",
        "refs/tags/v4.*",
    ]
    assert drill["temporary_ruleset_materialization"] == {
        "forbid_unresolved_actor_id_in_output": True,
        "operation": "replace",
        "output": "materialized_temporary_ruleset_request",
        "source": "tag_creation_authority.actor_id",
        "source_requirements": {
            "minimum": 1,
            "resolved_flag_source": "tag_creation_authority.state",
            "resolved_value": "configured",
            "type": "integer",
        },
        "target_json_pointer": "/bypass_actors/0/actor_id",
        "template": "temporary_ruleset_template",
    }
    assert [step["action"] for step in drill["ordered_steps"]] == [
        "resolve_designated_user",
        "resolve_non_bypass_write_actor",
        "record_exact_drill_ref",
        "materialize_temporary_ruleset_request",
        "create_temporary_ruleset",
        "attempt_unauthorized_unverified_target_commit_creation",
        "create_authorized_ref_to_verified_target_commit",
        "delete_recorded_ref_with_designated_user_bypass",
        "delete_recorded_ruleset_only",
        "verify_cleanup",
    ]
    assert [step["order"] for step in drill["ordered_steps"]] == list(range(1, 11))
    denial = drill["ordered_steps"][5]
    assert denial == {
        "action": "attempt_unauthorized_unverified_target_commit_creation",
        "actor_id_source": "independent_reviewer.actor_id",
        "expected": "denied",
        "must_not_be_in_temporary_ruleset_bypass_actors": True,
        "order": 6,
        "required_repository_permission": "write",
    }
    cleanup = drill["ordered_steps"][7:]
    assert cleanup == [
        {
            "action": "delete_recorded_ref_with_designated_user_bypass",
            "actor_id_source": "tag_creation_authority.actor_id",
            "must_match_sole_temporary_bypass_actor": True,
            "order": 8,
            "ref_source": "recorded_exact_drill_ref",
        },
        {
            "action": "delete_recorded_ruleset_only",
            "order": 9,
            "ruleset_id_source": "recorded_temporary_ruleset_id",
        },
        {
            "action": "verify_cleanup",
            "expected_ref_absent": True,
            "expected_ruleset_absent": True,
            "order": 10,
        },
    ]

    materialized = copy.deepcopy(drill["temporary_ruleset_template"])
    materialized["bypass_actors"][0]["actor_id"] = DEPLOYER_ID
    assert materialized["name"] == DRILL_RULESET_NAME
    assert materialized["bypass_actors"] == [
        {"actor_id": DEPLOYER_ID, "actor_type": "User", "bypass_mode": "always"}
    ]
    assert materialized["conditions"]["ref_name"]["include"] == [
        DRILL_REF_NAMESPACE
    ]


def test_bootstrap_materialization_contracts_match_endpoint_specific_api_bodies() -> None:
    bootstrap = _json(GOVERNANCE_BOOTSTRAP)
    contracts = bootstrap["materialization_contracts"]

    environment = contracts["release_environment_put"]
    assert environment == {
        "endpoint": (
            "/repos/neelmusic11/Nautilus_Trader_V3/environments/release"
        ),
        "materialization": {
            "forbid_unresolved_id_in_output": True,
            "source": "independent_reviewer.actor_id",
            "source_requirements": {
                "minimum": 1,
                "state_source": "independent_reviewer.state",
                "state_value": "configured",
                "type": "integer",
            },
            "target_json_pointer": "/reviewers/0/id",
        },
        "method": "PUT",
        "request_template": {
            "can_admins_bypass": False,
            "deployment_branch_policy": {
                "custom_branch_policies": True,
                "protected_branches": False,
            },
            "prevent_self_review": True,
            "reviewers": [{"id": None, "type": "User"}],
            "wait_timer": 0,
        },
    }

    deployment_policy = contracts["release_tag_deployment_policy_post"]
    assert deployment_policy == {
        "endpoint": (
            "/repos/neelmusic11/Nautilus_Trader_V3/environments/"
            "release/deployment-branch-policies"
        ),
        "method": "POST",
        "request": {"name": "v3.*", "type": "tag"},
    }

    activation = contracts["tag_creation_ruleset_activation_put"]
    assert activation["method"] == "PUT"
    assert activation["endpoint_template"] == (
        "/repos/neelmusic11/Nautilus_Trader_V3/rulesets/{ruleset_id}"
    )
    assert activation["ruleset_id_source"] == "recorded_tag_creation_ruleset_id"
    assert activation["forbid_unresolved_ruleset_id"] is True
    request = copy.deepcopy(activation["request_template"])
    assert request["enforcement"] == "active"
    assert set(request["conditions"]["ref_name"]["include"]) == PERMANENT_TAG_REFS
    assert request["rules"] == [{"type": "creation"}]
    assert request["bypass_actors"] == [
        {"actor_id": None, "actor_type": "User", "bypass_mode": "always"}
    ]
    assert activation["actor_materialization"] == {
        "forbid_unresolved_id_in_output": True,
        "source": "designated_deployer.actor_id",
        "source_requirements": {
            "minimum": 1,
            "state_source": "designated_deployer.state",
            "state_value": "configured",
            "type": "integer",
        },
        "target_json_pointer": "/bypass_actors/0/actor_id",
    }

    request["bypass_actors"][0]["actor_id"] = DEPLOYER_ID
    assert request["bypass_actors"] == [
        {"actor_id": DEPLOYER_ID, "actor_type": "User", "bypass_mode": "always"}
    ]


def test_checked_payloads_match_supported_github_rest_shapes() -> None:
    ruleset_keys = {
        "bypass_actors",
        "conditions",
        "enforcement",
        "name",
        "rules",
        "target",
    }
    for path in (
        BRANCH_RULESET,
        BRANCH_BOOTSTRAP_RULESET,
        TAG_IMMUTABILITY_RULESET,
        TAG_CREATION_RULESET,
    ):
        payload = _json(path)
        assert set(payload) == ruleset_keys
        assert payload["target"] in {"branch", "tag"}
        assert payload["enforcement"] in {"active", "disabled"}
        for actor in payload["bypass_actors"]:
            assert set(actor) == {"actor_id", "actor_type", "bypass_mode"}
            assert actor["actor_type"] in {
                "DeployKey",
                "Integration",
                "RepositoryRole",
                "Team",
                "User",
            }
            if actor["actor_type"] != "DeployKey":
                assert isinstance(actor["actor_id"], int) and actor["actor_id"] > 0
        for rule in payload["rules"]:
            if rule["type"] == "update":
                assert rule["parameters"] == {
                    "update_allows_fetch_and_merge": False
                }

    environment = _json(GOVERNANCE)["release_environment"]
    assert environment["can_admins_bypass"] is False
    assert environment["deployment_branch_policy"] == {
        "custom_branch_policies": True,
        "protected_branches": False,
    }
    assert environment["deployment_branch_policies"] == [
        {"name": "v3.*", "type": "tag"}
    ]


def test_codeowners_covers_all_platform_trust_and_runtime_boundaries() -> None:
    text = CODEOWNERS.read_text(encoding="utf-8")
    owner_lines = [
        line.split()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert owner_lines
    assert all(parts[1:] == [f"@{REVIEWER_LOGIN}"] for parts in owner_lines)
    assert "@neelmusic11" not in text
    assert {parts[0] for parts in owner_lines} == REQUIRED_CODEOWNER_PATHS
    for pattern in REQUIRED_CODEOWNER_PATHS:
        assert re.search(
            rf"^{re.escape(pattern)}\s+@{REVIEWER_LOGIN}$",
            text,
            re.MULTILINE,
        )


def test_workflow_dependency_lock_exactly_matches_all_external_action_uses() -> None:
    lock = _json(DEPENDENCIES)
    assert lock["schema_version"] == "nt-v4-workflow-dependencies/v1"
    assert lock["sha_pinning_required"] is True
    assert lock["dependencies"] == [
        {"commit": commit, "repository": repository}
        for repository, commit in sorted(ACTION_PINS.items())
    ]

    seen: dict[str, set[str]] = {}
    for path in (CI, RELEASE):
        for step in _steps(_workflow(path)):
            uses = step.get("uses")
            if not uses or uses.startswith("./"):
                continue
            repository, separator, commit = uses.partition("@")
            assert separator == "@"
            assert re.fullmatch(r"[0-9a-f]{40}", commit)
            assert ACTION_PINS[repository] == commit
            seen.setdefault(repository, set()).add(commit)
            if repository == "actions/checkout":
                assert step.get("with", {}).get("persist-credentials") == "false"
    assert seen == {repository: {commit} for repository, commit in ACTION_PINS.items()}


def test_ci_protected_routes_separate_legacy_baseline_and_v4_fleet_provenance() -> None:
    workflow = _workflow(CI)
    fleet_lock = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    fleet_strategy = fleet_lock["sources"]["strategy"]
    assert set(workflow["on"]["pull_request"]["branches"]) == REQUIRED_BRANCHES
    assert REQUIRED_BRANCHES <= set(workflow["on"]["push"]["branches"])
    assert {job["name"] for job in workflow["jobs"].values()} == REQUIRED_CONTEXTS
    for base_ref in ("maintenance/v3", "release/v3.1", "release/v4.0"):
        assert _run_classifier_for_pull_request(base_ref) == "static_route=false"

    serialized = CI.read_text(encoding="utf-8")
    assert "NAUTILUS_STRATEGIES_READ_TOKEN" not in serialized
    assert "secrets." not in serialized

    for job_name in ("test", "accounting-contract"):
        job = workflow["jobs"][job_name]
        assert job["env"]["LEGACY_BASELINE_STRATEGIES_COMMIT"] == (
            LEGACY_BASELINE_COMMIT
        )
        assert job["env"]["LEGACY_BASELINE_STRATEGIES_REPO"] == (
            "${{ github.workspace }}/_legacy_baseline/Nautilus_Strategies"
        )
        assert "STRATEGIES_COMMIT" not in job["env"]
        assert "STRATEGIES_REPO" not in job["env"]
        companion = [
            step
            for step in job["steps"]
            if step.get("name")
            == "Checkout pinned legacy baseline authority companion source"
        ]
        assert len(companion) == 1
        assert companion[0]["uses"] == f"actions/checkout@{ACTION_PINS['actions/checkout']}"
        assert companion[0]["with"] == {
            "path": "_legacy_baseline/Nautilus_Strategies",
            "persist-credentials": "false",
            "ref": LEGACY_BASELINE_COMMIT,
            "repository": "neelmusic11/Nautilus_Strategies",
        }

        prepare = [
            step
            for step in job["steps"]
            if step.get("name") == "Prepare ordinary-route secure pytest root"
        ]
        assert len(prepare) == 1
        script = prepare[0]["run"]
        assert "install -d -m 0700" in script
        assert "stat -c '%u:%a'" in script
        assert "PYTEST_ADDOPTS=" in script
        assert "-p no:cacheprovider" in script
        assert "--basetemp" in script
        assert "TMPDIR=" in script
        assert 'mktemp -d -p "$RUNNER_TEMP" \'v4t.XXXXXXXX\'' in script
        assert '[[ "$tmp_root" = "$RUNNER_TEMP"/*' in script
        assert "${#tmp_root} <= 60" in script
        assert 'stat -c \'%u:%a\' "$tmp_root"' in script
        assert '${secure_root}/tmp' not in script

    migration = workflow["jobs"]["test"]
    assert migration["env"]["NTV4_FLEET_STRATEGY_COMMIT"] == fleet_strategy["commit"]
    assert migration["env"]["NTV4_FLEET_STRATEGY_REPO"] == (
        "${{ github.workspace }}/_v4_provenance/Nautilus_Strategies"
    )
    platform_checkout = next(
        step
        for step in migration["steps"]
        if step.get("uses") == f"actions/checkout@{ACTION_PINS['actions/checkout']}"
        and "name" not in step
    )
    assert platform_checkout["with"] == {
        "fetch-depth": "0",
        "persist-credentials": "false",
    }
    fleet_checkout = next(
        step
        for step in migration["steps"]
        if step.get("name") == "Checkout fleet-locked strategy-main V4 provenance"
    )
    assert fleet_checkout["with"] == {
        "path": "_v4_provenance/Nautilus_Strategies",
        "persist-credentials": "false",
        "ref": fleet_strategy["commit"],
        "repository": "neelmusic11/Nautilus_Strategies",
    }
    assert fleet_strategy["commit"] != LEGACY_BASELINE_COMMIT

    pristine_checkout = next(
        step
        for step in migration["steps"]
        if step.get("name") == "Checkout pinned pristine Nautilus V4 provenance"
    )
    assert pristine_checkout["with"] == {
        "fetch-depth": "0",
        "fetch-tags": "true",
        "path": "_v4_provenance/nautilus_trader",
        "persist-credentials": "false",
        "ref": UPSTREAM_COMMIT,
        "repository": "nautechsystems/nautilus_trader",
    }
    relocate = next(
        step
        for step in migration["steps"]
        if step.get("name")
        == "Relocate authority checkouts outside the platform source tree"
    )
    assert "install -d -m 0700" in relocate["run"]
    assert 'mv "$LEGACY_BASELINE_STRATEGIES_REPO"' in relocate["run"]
    assert 'mv "$NTV4_FLEET_STRATEGY_REPO"' in relocate["run"]
    assert "NTV4_PRISTINE_ROOT=" in relocate["run"]
    assert "STRATEGIES_REPO=" in relocate["run"]
    assert '>> "$GITHUB_ENV"' in relocate["run"]
    assert "info/exclude" not in relocate["run"]
    assert relocate["if"] == (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route != 'true' }}"
    )
    contracts = next(
        step
        for step in migration["steps"]
        if step.get("name") == "Run V4 governance and fleet source-lock contracts"
    )
    assert "tests/v4/test_github_governance.py" in contracts["run"]
    assert "tests/v4/test_source_lock.py" in contracts["run"]
    assert "scripts/verify-v4-source-lock.py --check" in contracts["run"]
    assert '--strategy-root "$NTV4_FLEET_STRATEGY_REPO"' in contracts["run"]
    assert '--pristine-root "$NTV4_PRISTINE_ROOT"' in contracts["run"]
    assert "env" not in contracts

    accounting = workflow["jobs"]["accounting-contract"]
    dependency_checkout = next(
        step
        for step in accounting["steps"]
        if step.get("name") == "Checkout hash-locked strategy CI dependencies"
    )
    assert dependency_checkout["uses"] == (
        f"actions/checkout@{ACTION_PINS['actions/checkout']}"
    )
    assert dependency_checkout["with"] == {
        "path": "_ci_dependencies/Nautilus_Strategies",
        "persist-credentials": "false",
        "ref": fleet_strategy["commit"],
        "repository": "neelmusic11/Nautilus_Strategies",
        "sparse-checkout": ".github/requirements-ci.txt",
        "sparse-checkout-cone-mode": "false",
    }
    dependency_install = next(
        step
        for step in accounting["steps"]
        if step.get("name") == "Install Python test dependencies"
    )
    assert (
        "python -m pip install --require-hashes -r "
        "_ci_dependencies/Nautilus_Strategies/.github/requirements-ci.txt"
        in dependency_install["run"]
    )
    assert "python -m pip check" in dependency_install["run"]
    assert accounting["steps"].index(dependency_checkout) < accounting["steps"].index(
        dependency_install
    )

    occurrences = [
        step.get("name", "")
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if LEGACY_BASELINE_COMMIT in str(step)
    ]
    assert occurrences
    assert all("legacy baseline" in name.lower() for name in occurrences)


def test_accounting_lane_isolates_synthetic_strategy_fixture_environment() -> None:
    workflow = _workflow(CI)
    accounting = workflow["jobs"]["accounting-contract"]
    phase1 = next(
        step
        for step in accounting["steps"]
        if step.get("name") == "Run the accounting release lane"
    )
    isolated = next(
        step
        for step in accounting["steps"]
        if step.get("name") == "Run isolated accounting fixture regressions"
    )

    assert phase1["if"] == isolated["if"]
    assert phase1["env"] == {
        "STRATEGIES_COMMIT": "${{ env.LEGACY_BASELINE_STRATEGIES_COMMIT }}",
        "STRATEGIES_REPO": "${{ env.LEGACY_BASELINE_STRATEGIES_REPO }}",
    }
    for nodeid in ISOLATED_ACCOUNTING_FIXTURES:
        assert f"--deselect={nodeid}" in phase1["run"]
        assert nodeid in isolated["run"]
    assert "STRATEGIES_COMMIT" not in isolated.get("env", {})
    assert "STRATEGIES_REPO" not in isolated.get("env", {})
    assert "./scripts/test-accounting-release.sh phase1" in phase1["run"]


def test_accounting_lane_binds_an_exact_local_manager_migration_image() -> None:
    lane = (REPO / "scripts/test-accounting-release.sh").read_text(
        encoding="utf-8"
    )
    fixture_path = REPO / "tests/ui/manager_db_fixture_server.py"
    fixture = fixture_path.read_text(encoding="utf-8")

    image_assignment = (
        'MANAGER_IMAGE="nt-v3-accounting-manager-test:$SHORT_COMMIT"'
    )
    assert lane.count(image_assignment) == 2
    assert lane.count("selected-ui-manager-build") == 2
    assert lane.count('NT_V3_MANAGER_IMAGE="$MANAGER_IMAGE"') == 2
    assert lane.count("--file nui/manager/Dockerfile") >= 3
    assert lane.count("MANAGER_PROVENANCE_CHECK_PENDING=true") == 2
    assert '"$MANAGER_IMAGE_REVISION" != "$NT_COMMIT"' in lane
    assert '[[ "$status" -eq 0 && "$tee_status" -ne 0 ]]' in lane
    fixture_digest = hashlib.sha256(fixture_path.read_bytes()).hexdigest()
    assert (
        f'"tests/ui/manager_db_fixture_server.py={fixture_digest}"' in lane
    )
    assert (
        'MANAGER_IMAGE = os.environ.get('
        '"NT_V3_MANAGER_IMAGE", "nt-v3-manager:latest"'
        ')' in fixture
    )
    migration = fixture.split("def _upgrade_to_alembic_head", 1)[1].split(
        "def _adapt_identity_command_for_head_schema", 1
    )[0]
    assert '"--entrypoint", "sh", MANAGER_IMAGE,' in migration
    assert '"--entrypoint", "sh", "nt-v3-manager:latest",' not in migration


def test_release_workflow_is_least_privilege_gated_and_requires_provenance() -> None:
    workflow = _workflow(RELEASE)
    assert workflow["on"]["push"]["tags"] == ["v3.*"]
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"] == {
        "cancel-in-progress": "false",
        "group": (
            "release-${{ github.event_name == 'workflow_dispatch' "
            "&& inputs.tag || github.ref_name }}"
        ),
    }

    jobs = workflow["jobs"]
    resolver = next(
        step for step in jobs["prepare"]["steps"] if step.get("id") == "meta"
    )
    assert "^v3\\." in resolver["run"]
    assert "^v(3|4)\\." not in resolver["run"]
    assert "v4" in resolver["run"]
    ancestry = next(
        step
        for step in jobs["prepare"]["steps"]
        if step.get("name") == "Verify peeled tag commit is on protected maintenance/v3"
    )
    assert 'refs/tags/${VERSION}^{commit}' in ancestry["run"]
    assert "git merge-base --is-ancestor" in ancestry["run"]
    uploads = [
        step
        for job in jobs.values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert uploads
    assert all(step["with"].get("retention-days") == "1" for step in uploads)
    assert jobs["publish-nt-core-wheels"]["environment"] == "release"
    assert jobs["publish-nt-core-wheels"]["permissions"] == {"contents": "write"}
    assert jobs["build"]["environment"] == "release"
    assert jobs["build"]["permissions"] == {
        "attestations": "write",
        "contents": "read",
        "id-token": "write",
        "packages": "write",
    }

    attest = next(step for step in jobs["build"]["steps"] if step.get("id") == "attest")
    assert attest["uses"] == f"actions/attest-build-provenance@{ACTION_PINS['actions/attest-build-provenance']}"
    assert "continue-on-error" not in attest
    assert all(step.get("name") != "Surface skipped attestation" for step in jobs["build"]["steps"])


def test_manual_release_dispatch_requires_the_run_ref_to_match_the_requested_tag(
    tmp_path: Path,
) -> None:
    result = _run_manual_release_resolver(
        tmp_path,
        dispatch_tag="v3.1.0",
        github_ref="refs/tags/v3.1.0",
    )

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("dispatch_tag", "github_ref"),
    [
        ("v3.1.0", "refs/heads/main"),
        ("v3.1.0", "refs/tags/v3.1.1"),
        ("v4.0.0", "refs/tags/v4.0.0"),
    ],
)
def test_manual_release_dispatch_rejects_nonmatching_or_non_v3_run_refs(
    tmp_path: Path,
    dispatch_tag: str,
    github_ref: str,
) -> None:
    result = _run_manual_release_resolver(
        tmp_path,
        dispatch_tag=dispatch_tag,
        github_ref=github_ref,
    )

    assert result.returncode != 0
