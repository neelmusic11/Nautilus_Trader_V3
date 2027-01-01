from __future__ import annotations

import ast
import copy
import hashlib
import json
import os
import re
import subprocess
from functools import cache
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
CURRENT_PLATFORM_EVIDENCE = (
    REPO
    / "docs/sys_docs/_evidence/2026-12-08-v4-pf0.2/"
    / "github-governance-current.json"
)
CURRENT_STRATEGY_EVIDENCE = (
    REPO
    / "docs/sys_docs/_evidence/2026-12-08-v4-pf0.2/"
    / "strategy-github-governance-current.json"
)
FLEET_LOCK = REPO / "config/v4/fleet.lock.yaml"

LEGACY_BASELINE_COMMIT = "6459d02e87c91940a77d3e11556e36595e1b28d8"
LEGACY_BASELINE_TREE = "2ce59d12ecb54960e3cfef664e4eaab9933386b0"
RUNTIME_STRATEGY_COMMIT = "bb498649f9ecee152c397d2d7f8a731496609905"
RUNTIME_STRATEGY_TREE = "d852a6f088b948f7a81fe723c66f95c962cf7f85"
CI_REQUIREMENTS_COMMIT = "69db9b679cea0276ddbf13fb6698cf4cd9ca93fa"
CI_REQUIREMENTS_TREE = "0ebbf73b986cea75a1b0ce65f458b1af63641dc8"
CI_REQUIREMENTS_ROLE = "ci_only_test_dependency"
CI_REQUIREMENTS_PATH = ".github/requirements-ci.txt"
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


def test_current_read_only_exports_semantically_match_approved_governance() -> None:
    platform = _json(CURRENT_PLATFORM_EVIDENCE)
    strategy = _json(CURRENT_STRATEGY_EVIDENCE)
    platform_after = _json(FINAL_AFTER_EVIDENCE)
    strategy_after = _json(STRATEGY_AFTER_EVIDENCE)
    policy = _json(GOVERNANCE)

    assert platform["schema_version"] == (
        "nt-v4-pf0.2-github-governance-current/v1"
    )
    assert strategy["schema_version"] == (
        "nt-v4-pf0.2-strategy-github-governance-current/v1"
    )
    for export in (platform, strategy):
        assert export["api_version"] == "2026-03-10"
        assert export["capture"]["method"] == "read_only_gh_api_get"
        assert export["capture"]["settings_mutation"] is False
        assert "repository" in export["capture"]["endpoints"]
        assert "rulesets/{id}" in export["capture"]["endpoints"]

    platform_api = platform["api_responses"]
    strategy_api = strategy["api_responses"]

    def repository_receipt(repository: dict) -> dict:
        return {
            "database_id": repository["id"],
            "default_branch": repository["default_branch"],
            "full_name": repository["full_name"],
            "visibility": repository["visibility"],
        }

    assert repository_receipt(platform_api["repository"]) == platform_after[
        "repository"
    ]
    assert repository_receipt(strategy_api["repository"]) == strategy_after[
        "repository"
    ]

    def assert_actions_receipt(api: dict, approved: dict) -> None:
        permissions = api["actions_permissions"]
        assert permissions["enabled"] is True
        assert permissions["allowed_actions"] == approved["allowed_actions"]
        assert permissions["sha_pinning_required"] is approved[
            "sha_pinning_required"
        ]
        assert api["selected_actions"] == {
            "github_owned_allowed": approved["github_owned_allowed"],
            "patterns_allowed": approved["patterns_allowed"],
            "verified_allowed": approved["verified_allowed"],
        }
        assert api["workflow_permissions"] == {
            "can_approve_pull_request_reviews": approved[
                "workflows_can_approve_pull_requests"
            ],
            "default_workflow_permissions": approved[
                "default_workflow_permissions"
            ],
        }

    assert_actions_receipt(platform_api, policy["actions"])
    assert_actions_receipt(strategy_api, strategy_after["actions"])
    assert platform_api["immutable_releases"]["enabled"] is True
    assert strategy_api["immutable_releases"]["enabled"] is True

    def assert_reviewer_receipt(api: dict, approved: dict) -> None:
        permission = api["reviewer_permission"]
        assert permission["permission"] == "write"
        assert permission["role_name"] == "write"
        assert {
            "database_id": permission["user"]["id"],
            "login": permission["user"]["login"],
        } == approved

    assert_reviewer_receipt(
        platform_api,
        {
            "database_id": platform_after["identities"]["required_reviewer"][
                "database_id"
            ],
            "login": platform_after["identities"]["required_reviewer"]["login"],
        },
    )
    assert_reviewer_receipt(
        strategy_api,
        {
            "database_id": REVIEWER_ID,
            "login": REVIEWER_LOGIN,
        },
    )

    platform_details = {
        detail["id"]: detail for detail in platform_api["rulesets_details"]
    }
    assert set(platform_details) == {
        record["database_id"] for record in platform_after["rulesets"]
    }
    for record in platform_after["rulesets"]:
        checked = _json(REPO / record["path"])
        detail = platform_details[record["database_id"]]
        assert {
            "bypass_actors": detail["bypass_actors"],
            "conditions": detail["conditions"],
            "enforcement": detail["enforcement"],
            "name": detail["name"],
            "target": detail["target"],
        } == {
            key: checked[key]
            for key in (
                "bypass_actors",
                "conditions",
                "enforcement",
                "name",
                "target",
            )
        }
        assert [rule["type"] for rule in detail["rules"]] == [
            rule["type"] for rule in checked["rules"]
        ]

    strategy_rulesets = [
        (
            detail["id"],
            detail["name"],
            detail["target"],
            detail["enforcement"],
            [rule["type"] for rule in detail["rules"]],
        )
        for detail in strategy_api["rulesets_details"]
    ]
    assert strategy_rulesets == [
        (
            strategy_after["ruleset_ids"]["branch"],
            "Protect strategy branches",
            "branch",
            "active",
            [
                "deletion",
                "non_fast_forward",
                "pull_request",
                "required_status_checks",
            ],
        ),
        (
            strategy_after["ruleset_ids"]["tag_creation"],
            "Restrict release tag creation",
            "tag",
            "active",
            ["creation"],
        ),
        (
            strategy_after["ruleset_ids"]["tag_immutability"],
            "Protect immutable release refs and verified target commits",
            "tag",
            "active",
            ["update", "deletion", "non_fast_forward", "required_signatures"],
        ),
    ]

    release_environment = platform_api["release_environment"]
    approved_environment = platform_after["release_environment"]
    assert release_environment["can_admins_bypass"] is False
    assert release_environment["deployment_branch_policy"] == approved_environment[
        "deployment_branch_policy"
    ]
    reviewers = next(
        rule
        for rule in release_environment["protection_rules"]
        if rule["type"] == "required_reviewers"
    )
    assert reviewers["prevent_self_review"] is True
    assert [
        {
            "database_id": item["reviewer"]["id"],
            "login": item["reviewer"]["login"],
            "type": item["type"],
        }
        for item in reviewers["reviewers"]
    ] == [
        {
            "database_id": approved_environment["reviewer"]["database_id"],
            "login": approved_environment["reviewer"]["login"],
            "type": "User",
        }
    ]
    assert [
        {"name": item["name"], "type": item["type"]}
        for item in platform_api["release_branch_policies"]["branch_policies"]
    ] == approved_environment["deployment_branch_policies"] == [
        {"name": "v3.*", "type": "tag"}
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


def _require_job_policy(path: Path, workflow: dict) -> None:
    # Step-level action pins do not constrain a job-level permission override
    # or a reusable workflow. Keep both publication exceptions V3-only.
    assert path in (CI, RELEASE)
    assert workflow["permissions"] == {"contents": "read"}
    readers = (
        {"baseline-route", "lint", "test", "accounting-contract", "m2b-fixture-contract"}
        if path == CI else {"prepare", "build-nt-core-wheels", "build-nt-core-windows-wheel"}
    )
    writers = {} if path == CI else {
        "publish-nt-core-wheels": {"contents": "write"},
        "build": {
            "attestations": "write", "contents": "read", "id-token": "write", "packages": "write",
        },
    }
    assert set(workflow["jobs"]) == readers | writers.keys()
    for name, job in workflow["jobs"].items():
        assert "uses" not in job
        if name in readers:
            assert "permissions" not in job and "environment" not in job
        else:
            assert job.get("permissions") == writers[name]
            assert job.get("environment") == "release"


def test_workflow_permission_boundaries_reject_job_drift() -> None:
    for path in (CI, RELEASE):
        original = _workflow(path)
        for name in original["jobs"]:
            for change in (
                {"permissions": {"contents": "write", "actions": "write"}},
                {"uses": "./.github/workflows/other.yml"},
                {"environment": "other"},
            ):
                altered = copy.deepcopy(original)
                altered["jobs"][name].update(change)
                with pytest.raises(AssertionError):
                    _require_job_policy(path, altered)
        for change in (
            {"permissions": "write-all"},
            {"jobs": {**original["jobs"], "extra": {"steps": []}}},
            {"jobs": dict(list(original["jobs"].items())[1:])},
        ):
            with pytest.raises(AssertionError):
                _require_job_policy(path, {**original, **change})


def test_workflow_dependency_lock_exactly_matches_all_external_action_uses() -> None:
    lock = _json(DEPENDENCIES)
    fleet_lock = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    ci_dependency = fleet_lock["sources"]["ci_dependencies"][
        "strategy_test_requirements"
    ]
    assert lock["schema_version"] == "nt-v4-workflow-dependencies/v2"
    assert lock["sha_pinning_required"] is True
    assert lock["dependencies"] == [
        {"commit": commit, "repository": repository}
        for repository, commit in sorted(ACTION_PINS.items())
    ]
    assert lock["source_dependencies"] == [
        {
            "commit": ci_dependency["commit"],
            "path": ci_dependency["path"],
            "repository": "neelmusic11/Nautilus_Strategies",
            "role": ci_dependency["role"],
            "runtime_eligible": False,
            "tree": ci_dependency["tree"],
        }
    ]

    seen: dict[str, set[str]] = {}
    assert {p for p in CI.parent.iterdir() if p.suffix.lower() in (".yml", ".yaml")} == {CI, RELEASE}
    for path in (CI, RELEASE):
        workflow = _workflow(path)
        _require_job_policy(path, workflow)
        for step in _steps(workflow):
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


@pytest.mark.parametrize("event", ["push", "pull_request"])
@pytest.mark.parametrize(
    "branch, same_repo, expected",
    [
        ("codex/nt-v4-foundation", True, "true"),
        ("codex/nt-v4-foundation", False, "false"),
        ("codex/nt-v4-m2b1-validation", True, "false"),
        ("codex/subaccount-baseline-v2", True, "false"),
    ],
)
def test_foundation_route_is_exclusive(event, branch, same_repo, expected):
    steps = _workflow(CI)["jobs"]["baseline-route"]["steps"]
    route, = [s for s in steps if s.get("id") == "m2a-route"]
    assert route["env"] == {
        "EVENT_NAME": "${{ github.event_name }}",
        "EVENT_REF": "${{ github.ref }}",
        "EVENT_REPOSITORY": "${{ github.repository }}",
        "PR_HEAD_REF": "${{ github.event.pull_request.head.ref }}",
        "PR_HEAD_REPOSITORY": "${{ github.event.pull_request.head.repo.full_name }}",
    }
    origin = "neelmusic11/Nautilus_Trader_V3"
    source = origin if same_repo else "other/Nautilus_Trader_V3"
    result = subprocess.run(
        ["bash", "-c", route["run"]],
        cwd=REPO,
        env={
            "EVENT_NAME": event,
            "EVENT_REPOSITORY": origin if event == "pull_request" else source,
            "EVENT_REF": f"refs/heads/{branch}" if event == "push" else "refs/pull/1/merge",
            "PR_HEAD_REF": branch if event == "pull_request" else "",
            "PR_HEAD_REPOSITORY": source if event == "pull_request" else "",
            "GITHUB_OUTPUT": "/dev/stdout",
        },
        check=True, capture_output=True, text=True,
    )
    assert result.stdout == f"m2a_route={expected}\n"


def _assert_runtime_policy(job, strategy):
    # Neither the lock nor a coordinated workflow edit can authorize a new pin.
    assert strategy["commit"] == RUNTIME_STRATEGY_COMMIT
    assert strategy["tree"] == RUNTIME_STRATEGY_TREE
    assert strategy["remote"] == "https://github.com/neelmusic11/Nautilus_Strategies"
    assert set(job["env"]) == {
        "NTV3_BASELINE_STATIC_ROUTE", "NTV4_M2A_ROUTE",
        "LEGACY_BASELINE_STRATEGIES_COMMIT", "LEGACY_BASELINE_STRATEGIES_REPO",
        "NTV4_FLEET_STRATEGY_COMMIT", "NTV4_FLEET_STRATEGY_REPO",
    }
    assert job["env"]["NTV4_FLEET_STRATEGY_COMMIT"] == RUNTIME_STRATEGY_COMMIT
    checkouts = [
        s for s in job["steps"]
        if s.get("name") == "Checkout fleet-locked strategy-main V4 provenance"
    ]
    assert len(checkouts) == 1
    assert checkouts[0]["uses"] == f"actions/checkout@{ACTION_PINS['actions/checkout']}"
    assert checkouts[0]["with"]["ref"] == RUNTIME_STRATEGY_COMMIT


@pytest.mark.parametrize("drift", ["tree", "checkout", "missing", "env", "coordinated"])
def test_runtime_policy_rejects_drift(drift):
    job = _workflow(CI)["jobs"]["test"]
    strategy = yaml.safe_load(FLEET_LOCK.read_text())["sources"]["strategy"]
    _assert_runtime_policy(job, strategy)
    checkout = next(
        s for s in job["steps"]
        if s.get("name") == "Checkout fleet-locked strategy-main V4 provenance"
    )
    if drift == "missing":
        job["steps"].remove(checkout)
    elif drift == "env":
        job["env"]["STRATEGIES_COMMIT"] = CI_REQUIREMENTS_COMMIT
    elif drift == "tree":
        strategy["tree"] = CI_REQUIREMENTS_TREE
    else:
        checkout["with"]["ref"] = CI_REQUIREMENTS_COMMIT
        if drift == "coordinated":
            job["env"]["NTV4_FLEET_STRATEGY_COMMIT"] = CI_REQUIREMENTS_COMMIT
            strategy.update(commit=CI_REQUIREMENTS_COMMIT, tree=CI_REQUIREMENTS_TREE)
    with pytest.raises(AssertionError):
        _assert_runtime_policy(job, strategy)


@pytest.mark.parametrize(
    "job,checkout,root,commit,tree",
    [
        ("test", "Checkout fleet-locked strategy-main V4 provenance",
         "$NTV4_FLEET_STRATEGY_REPO", "$NTV4_FLEET_STRATEGY_COMMIT", RUNTIME_STRATEGY_TREE),
        *[
            (job, "Checkout pinned legacy baseline authority companion source",
             "$LEGACY_BASELINE_STRATEGIES_REPO", "$LEGACY_BASELINE_STRATEGIES_COMMIT",
             LEGACY_BASELINE_TREE)
            for job in ("test", "accounting-contract")
        ],
        ("accounting-contract", "Checkout pinned legacy baseline authority companion source (static route)",
         "${GITHUB_WORKSPACE}/_companion/Nautilus_Strategies", LEGACY_BASELINE_COMMIT,
         LEGACY_BASELINE_TREE),
    ],
)
def test_checkout_is_verified_before_use(job, checkout, root, commit, tree):
    steps = _workflow(CI)["jobs"][job]["steps"]
    index, = [i for i, step in enumerate(steps) if step.get("name") == checkout]
    check = steps[index + 1]
    assert check["if"] == steps[index]["if"]
    assert check["shell"] == "bash"
    assert set(check) == {"name", "if", "shell", "run"}
    assert check["run"].splitlines() == [
        "set -euo pipefail",
        f'root="{root}"',
        '[[ -d "$root/.git" ]]',
        f'[[ "$(git -C "$root" rev-parse HEAD)" == "{commit}" ]]',
        f"""[[ "$(git -C "$root" rev-parse 'HEAD^{{tree}}')" == "{tree}" ]]""",
        'git -C "$root" diff --quiet',
        'git -C "$root" diff --cached --quiet',
    ]


def _adjacent_suites(raw: bytes) -> dict[str, set[str]]:
    """Separate path inventory only. Neither discovery nor evidence of passes."""
    buckets = {role: set() for role in (
        "core_python", "core_examples", "core_rust_paths", "browser", "retired",
    )}
    for path in raw.decode("utf-8").split("\0"):
        name = path.rsplit("/", 1)[-1]
        if path.startswith("nautilus_core/"):
            if name.startswith("test_") and name.endswith(".py"):
                buckets["core_python"].add(path)
            elif name.endswith("_test.py"):
                buckets["core_examples"].add(path)
            elif re.search(r"/(?:tests?/.*|tests?)\.rs$", path):
                buckets["core_rust_paths"].add(path)
        if re.search(r"\.(?:spec|test)\.[cm]?[jt]sx?$", name):
            buckets["browser"].add(path)
        if path.startswith("retired/tests/") and name.startswith("test_") and name.endswith(".py"):
            buckets["retired"].add(path)
    return buckets


def test_adjacent_suite_inventories_cannot_cancel_each_other():
    reference = subprocess.check_output([
        "git", "--no-replace-objects", "ls-tree", "-rz", "--name-only",
        "2143e84af95ff8c256537916fb46be4eb7f786c7",
    ], cwd=REPO)
    current = subprocess.check_output([
        "git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
    ], cwd=REPO)
    expected = _adjacent_suites(reference)
    assert {role: len(paths) for role, paths in expected.items()} == {
        "core_python": 379, "core_examples": 2, "core_rust_paths": 85,
        "browser": 6, "retired": 10,
    }
    assert _adjacent_suites(current) == expected
    for names in expected.values():
        for path in names:
            source = REPO / path
            assert source.is_file() and source.resolve() == source, path
        name = min(names)
        altered = current.replace((name + "\0").encode(), ("removed/" + name + "\0").encode())
        assert _adjacent_suites(altered) != expected


def _platform_test_files(root, *git_args):
    paths = subprocess.check_output(
        ["git", *git_args, "--", "tests"], cwd=root
    ).decode("utf-8").split("\0")
    return {p for p in paths if Path(p).match("test_*.py")}


def _require_platform_files(root, expected):
    current = _platform_test_files(
        root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"
    )
    assert current == expected
    for path in sorted(expected):
        source = root / path
        assert source.is_file() and source.resolve() == source, path


# Reviewed ordinary selectors. Require a deliberate re-baseline when a
# command changes: parsing filenames alone would also accept a comment,
# an early exit, a different condition or a new deselection.
SELECTOR_BASE = "8698424e0d7cd2ea4cc5d61426147863255b8ce3"


def _reviewed_text(path):
    return subprocess.check_output(
        ["git", "show", f"{SELECTOR_BASE}:{path}"], cwd=REPO
    ).decode("utf-8")


def _selection_steps(text):
    workflow = yaml.load(text, Loader=yaml.BaseLoader)
    jobs = workflow["jobs"]
    steps = {field: workflow.get(field) for field in ("env", "defaults")}
    # Earlier steps can narrow later pytest commands without editing a
    # selector or job env. Include both preparation steps and new writers.
    steps["environment_writers"] = {
        job: [s for s in jobs[job]["steps"] if "GITHUB_ENV" in s.get("run", "")]
        for job in ("test", "accounting-contract", "m2b-fixture-contract")
    }
    for group, job, name in (
        ("static", "test", "Run static-only migration tests"),
        ("governance", "test", "Run V4 governance and fleet source-lock contracts"),
        ("reuse", "accounting-contract", "Assert accounting source and schema reuse boundaries"),
        ("phase1", "accounting-contract", "Run the accounting release lane"),
        ("isolated", "accounting-contract", "Run isolated accounting fixture regressions"),
        ("phase2", "accounting-contract", "Run the Phase 2 accounting release lane"),
        ("native", "m2b-fixture-contract", "Run the complete fixture contract without network"),
    ):
        steps[job] = {
            key: jobs[job].get(key)
            for key in ("needs", "if", "env", "defaults", "continue-on-error", "strategy")
        }
        matches = [step for step in jobs[job]["steps"] if step.get("name") == name]
        assert len(matches) == 1, name
        steps[group] = matches[0]
    return steps


def _file_register(text):
    section = text.split("\n### GAP-01 file register\n")
    assert len(section) == 2
    table, sep, _ = section[1].partition("\n### GAP-01 failure register\n")
    assert sep
    rows = [line.split(" | ") for line in table.splitlines() if re.match(r"^\| \d", line)]
    assert [row[0] for row in rows] == [f"| {i:03}" for i in range(1, 169)]
    return rows


def _direct_groups(steps, accounting, expected):
    def paths(script):
        return set(re.findall(r"tests/(?:[\w-]+/)*test_[\w-]+\.py", script))

    def array(name):
        body = accounting.split(f"\n{name}=(\n")[1].split("\n)")[0]
        return paths(body)

    def directory(prefix):
        return {p for p in expected if p.startswith(prefix + "/")}

    # The exact shell blocks above are checked before expanding the two
    # directory targets and all -f guarded additions against tracked paths.
    return {
        "migration": paths(steps["static"]["run"]),
        "governance": paths(steps["governance"]["run"]),
        "manager": directory("tests/accounting") | array("MANAGER_SDK_SCHEMA_TESTS"),
        "safety": array("SAFETY_TESTS"),
        "native": directory("tests/v4/m2b") | paths(steps["native"]["run"]),
    }


DEFINITION_BASE = "94c16d837171e8aadcf8e68d5ad70a264c04855b"
SEED_SUPPLEMENT = "tests/test_manager_metadata_seed.py"
PUBLICATION_SUPPLEMENT = "tests/v4/m2b/test_publication_durability.py"
REVIEWED_ADDITIONS = {
    # Python 3.12: sorted, qualified names, kinds and decorator ASTs.
    "tests/test_a1_no_v2_paths.py": (6, "ff3518bba8e38423437e3d034456fc2cf78b98cd7e045be2748285f5b767ff57"),
    "tests/test_assert_alembic_head_messages.py": (1, "cc3de6d1755f1fad790310355c4bf630bf5c53e6f30b5cf18ca7a2615d99c0d6"),
    "tests/test_forbid_unknown_fields_coverage.py": (1, "6bf7363520a6d4a5d266d9328a2c670e2f18b1d10c51231e6bcf559be7242ec0"),
    "tests/test_identity_repair_manager_api.py": (1, "e4bd68f11d3267f13af3f3d698f67c6da866864463077b6138c7dc6ba91e3e81"),
    SEED_SUPPLEMENT: (3, "e4f53789f6aaf87a9588a96c83b76da35e2cbe7db9127ca75401b7fc83d0a9ef"),
    "tests/v4/m2b/test_acquisition.py": (6, "c24eb8d2585a3fbe2aff646fba3fe4d7c0fd4a43c6f3b85b5849627a64069819"),
    "tests/v4/m2b/test_binance_archive.py": (2, "a57098e95521f4fe61054204acb95ea6b2fd8739b6911e480aa3905e46271159"),
    "tests/v4/m2b/test_catalog.py": (2, "377afdda2720b48bd1112ea471c34162ac5446f0e3cc0c635e459f470ba4ba91"),
    PUBLICATION_SUPPLEMENT: (3, "5f483707b139366d95429277b8ef04c9decb8705fd32e30610235eea52a4adf9"),
    "tests/v4/platform/test_onboarding.py": (1, "8c708dc5a4fa67fe635e2d9f981b878d4e7e26cf4ac495ff1abaceaabb360ff9"),
    "tests/v4/test_ci_selection.py": (27, "c0239d048e5dae7a1b293d4762e735a2c91e94e26a353ec5ec2ba94b90c23c1e"),
    "tests/v4/test_github_governance.py": (3, "83a7b90b6be38477421f4eaff82d5a585a8ef6fc94b300f5ae06bdfcb2cf6e73"),
    "tests/v4/test_pf3_execution_events.py": (1, "ddc2b9863c188dbc9c2d2161079b1cf11a01f791a30e5e240cbd8d6a62e06368"),
    "tests/v4/test_plan_traceability.py": (18, "7ff881425f7e5f46fc705e76ed29e4897872133bae61c1e8b04d5b36b3279847"),
    "tests/v4/test_release_manifest.py": (1, "bd7b11dde5547dfcaa53873b064fdf8a19f9be218c20cae5057c7e6443eb45c1"),
    "tests/v4/test_source_lock.py": (1, "c21442be5f64e1634759ba3e98f77e3677e2d92b95bd2308316c6412a17f9e95"),
}


def _definition_names(source, path):
    # Source inventory only: never import environment-specific suites here.
    tree = ast.parse(source, filename=path)
    containers = [tree] + [
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name.startswith("Test")
    ]
    classes = [c.name for c in containers[1:]]
    assert len(classes) == len(set(classes)), path
    seen = set(containers)
    names = {}
    for owner in containers:
        scope = path if owner is tree else f"{path}::{owner.name}"
        for node in owner.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                key = f"{scope}::{node.name}"
                assert key not in names, key
                seen.add(node)
                names[key] = (
                    type(node).__name__,
                    tuple(ast.dump(d) for d in getattr(owner, "decorator_list", [])),
                    tuple(ast.dump(d) for d in node.decorator_list),
                )
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            assert node in seen, path
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            assert node in seen, path
    return names


def _collection_controls(source, path):
    """Static skip and collection metadata, not a substitute for node receipts."""
    tree = ast.parse(source, filename=path)
    controls = []
    skip_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in {"pytest", "_pytest.outcomes"}:
            for alias in node.names:
                if alias.name in {"skip", "importorskip"}:
                    skip_names.add(alias.asname or alias.name)
                    controls.append(("skip import", ast.dump(node)))
        if (
            isinstance(node, (ast.Assign, ast.AnnAssign))
            and isinstance(node.value, ast.Attribute)
            and node.value.attr in {"skip", "importorskip"}
        ):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            skip_names.update(t.id for t in targets if isinstance(t, ast.Name))
            controls.append(("skip alias", ast.dump(node)))
    scopes = {tree: ()}
    for node in ast.walk(tree):
        scope = scopes[node]
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scope += (node.name,)
        scopes.update((child, scope) for child in ast.iter_child_nodes(node))
        if isinstance(node, (ast.Import, ast.ImportFrom)) and (
            not scope or (len(scope) == 1 and scope[0].startswith("Test"))
        ):
            # Imports bind aliases, not ast.Name(Store). Pin the source too;
            # import * can replace a test without naming it in this file.
            for alias in node.names:
                name = alias.asname or alias.name.partition(".")[0]
                if name.startswith(("test_", "Test")) or name in {"*", "pytestmark", "__test__"}:
                    controls.append((scope, ast.dump(node)))
                    break
        if (
            isinstance(node, (ast.Name, ast.Attribute))
            and isinstance(node.ctx, (ast.Store, ast.Del))
            and (not scope or (len(scope) == 1 and scope[0].startswith("Test")))
        ):
            name = node.id if isinstance(node, ast.Name) else node.attr
            if name.startswith(("test_", "Test")):
                controls.append((scope, ast.dump(node)))
        if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            controls.append((node.name, tuple(map(ast.dump, node.bases + node.keywords))))
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and any(
            isinstance(target.ctx, ast.Store)
            and (target.id if isinstance(target, ast.Name) else target.attr)
            in {"__test__", "pytestmark"}
            for target in ast.walk(node) if isinstance(target, (ast.Name, ast.Attribute))
        ):
            controls.append((scope, ast.dump(node)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in {"skip", "importorskip"}:
                controls.append((scope, ast.dump(node)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in skip_names:
            controls.append((scope, ast.dump(node)))
    return controls


@cache
def _definition_source(path):
    return subprocess.check_output(["git", "show", f"{DEFINITION_BASE}:{path}"], cwd=REPO)


def _definition_digest(names):
    return len(names), hashlib.sha256(json.dumps(names, sort_keys=True).encode()).hexdigest()


def _require_slot_source(source):
    # The exception removes two skips. Allow only the exact reviewed
    # replacement, including fixtures; static skip discovery is incomplete.
    assert hashlib.sha256(source).hexdigest() == (
        "f1a1944d332fa7ac453974b28ae833976bdd29ce3b05040bd490ffbb1a2a9136"
    )


def _require_head_probe_source(source):
    # File 018 removes legacy package, path and import skips. Bind
    # the exact replacement, including its synthetic engine boundary.
    assert hashlib.sha256(source).hexdigest() == (
        "b843689c7dfd30713865d91d44af831aa082facf05e187a47fb17a6f395ab1a5"
    )


def _require_definitions(paths):
    added = {}
    for path in sorted(paths):
        # Neither supplement has prior source at DEFINITION_BASE.
        before = b"" if path in {SEED_SUPPLEMENT, PUBLICATION_SUPPLEMENT} else _definition_source(path)
        now = (REPO / path).read_bytes()
        if path == "tests/test_a1_no_v2_paths.py":
            _require_slot_source(now)
        if path == "tests/test_assert_alembic_head_messages.py":
            _require_head_probe_source(now)
        if now == before:
            continue
        expected = _definition_names(before, path)
        actual = _definition_names(now, path)
        controls = _collection_controls(before, path)
        if path == "tests/test_a1_no_v2_paths.py":
            # GAP-01.4: synthetic slots replace both operator-directory skips.
            # No static skip or other collection override is permitted here.
            controls = []
        if path == "tests/test_assert_alembic_head_messages.py":
            # Only the three pinned historical skipif decorators go away.
            # Require the same names and sync kind with no decorators.
            controls = []
            expected = {key: (kind, owner, ()) for key, (kind, owner, _) in expected.items()}
        assert controls == _collection_controls(now, path), path
        for key, shape in expected.items():
            assert actual.get(key) == shape, key
        if extra := actual.keys() - expected.keys():
            added[path] = _definition_digest({key: actual[key] for key in extra})
    assert added == REVIEWED_ADDITIONS


def _paired_steps(steps):
    # Only these exact substitutions are permitted relative to SELECTOR_BASE.
    for role in ("reuse", "phase1", "isolated", "phase2"):
        env = steps[role].setdefault("env", {})
        assert "NT_V4_LANE_STEP" not in env
        env["NT_V4_LANE_STEP"] = role
    for group, old, new in (
        ("native", r'''    "$M2B_VENV/bin/python" -m pytest -q -p no:cacheprovider''',
         r'''    "$M2B_VENV/bin/python" -B scripts/v4/m2b_fixture_receipts.py run
    "$M2B_VENV/bin/python" -m pytest -q -p no:cacheprovider'''),
        ("governance", r'''PYTHONDONTWRITEBYTECODE=1 python -m pytest -q''', r'''pf2_job="$GITHUB_EVENT_NAME $GITHUB_RUN_ID $GITHUB_RUN_ATTEMPT ${{ github.event.pull_request.head.sha || github.sha }} $GITHUB_SHA $(git --no-replace-objects show -s --format='%H %T %P' HEAD)"
NTV4_PF2_JOB="$pf2_job" PYTHONDONTWRITEBYTECODE=1 python -B scripts/v4/pf2_native_receipts.py lightweight -q'''),
        ("native", r'''sudo env -i''', r'''pf2_job="$GITHUB_EVENT_NAME $GITHUB_RUN_ID $GITHUB_RUN_ATTEMPT ${{ github.event.pull_request.head.sha || github.sha }} $GITHUB_SHA $(git --no-replace-objects show -s --format='%H %T %P' HEAD)"
sudo env -i \
  NTV4_PF2_JOB="$pf2_job"'''),
        ("native", r'''      "import sys; sys.modules[\"strategies\"] = None; import nautilus_trader; import pytest; raise SystemExit(pytest.main())"''',
         r'''      "import sys; sys.modules[\"strategies\"] = None; import nautilus_trader; import runpy; sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name=\"__main__\")" \
      scripts/v4/pf2_native_receipts.py native'''),
    ):
        assert steps[group]["run"].count(old) == 1
        steps[group]["run"] = steps[group]["run"].replace(old, new)
    return steps


def test_pf2_both_jobs_bind_the_exact_observer():
    steps = _selection_steps(CI.read_text())
    reviewed = _paired_steps(_selection_steps(_reviewed_text(".github/workflows/ci.yml")))
    for group, role in (("governance", "lightweight"), ("native", "native")):
        assert steps[group] == reviewed[group]
        run = steps[group]["run"]
        assert run.count("scripts/v4/pf2_native_receipts.py " + role) == 1
        assert run.count('NTV4_PF2_JOB="$pf2_job"') == 1


def _require_ordinary_selectors(workflow, accounting, plan, inventory):
    # GAP-01.7: membership is not qualification. No implicit retirement or
    # unassigned addition, even when a workflow condition tests for existence.
    baseline = _platform_test_files(
        REPO, "ls-tree", "-r", "--name-only", "-z",
        "2d0725c63cd4ec8061fd1da66ba37a95bbb4261e",
    )
    assert len(baseline) == 312
    expected = baseline | {"tests/v4/test_ci_selection.py", SEED_SUPPLEMENT, PUBLICATION_SUPPLEMENT}
    _require_platform_files(REPO, expected)
    _require_definitions(expected)

    rows = _file_register(plan)
    assert rows == _file_register(_reviewed_text("docs/NT_V4_V3_MODERNISATION_PLAN.md"))
    registered = {row[1].strip("`"): row[0][2:] for row in rows}
    assert len(registered) == 168
    steps = _selection_steps(workflow)
    assert steps == _paired_steps(_selection_steps(_reviewed_text(".github/workflows/ci.yml")))
    assert accounting == _reviewed_text("scripts/test-accounting-release.sh")
    groups = _direct_groups(steps, accounting, expected)
    assert {group: len(files) for group, files in groups.items()} == {
        "migration": 13, "governance": 44, "manager": 37, "safety": 12, "native": 43,
    }
    assert PUBLICATION_SUPPLEMENT in groups["native"]
    direct = set.union(*groups.values())
    assert direct & registered.keys() == {"tests/test_subaccount_baseline_v2_governance.py"}
    assert direct | registered.keys() == expected - {SEED_SUPPLEMENT}
    assert groups["governance"] & groups["native"] == {
        "tests/v4/test_source_lock.py", "tests/v4/test_pf2_native_host.py",
    }

    selections = json.loads(inventory)
    listed = [path for group in selections.values() for path in group]
    assert len(set(listed)) == len(listed) == 92
    assert set(listed) - (registered.keys() - direct) == {SEED_SUPPLEMENT}
    selected = direct | set(listed)
    required = {row[1].strip("`") for row in rows if row[2].endswith(" · Required PR")}
    assert len(required) == 99
    assert sorted(registered[p] for p in required - selected) == [
        "089", "108",
        "116", "119", "149", "153", "162", "163", "166",
    ]
    # Early checks do not retire release or conditional obligations.
    assert {registered[p] for p in listed if p not in required | {SEED_SUPPLEMENT}} == {"002", "005"}


def test_definition_drift_in_existing_suite(monkeypatch):
    changes = [
        (b"def test_login_wrong_password", b"test_ping = None\n    def test_login_wrong_password"),
        (b"def test_login_wrong_password", b"del test_ping\n    def test_login_wrong_password"),
        (b"class TestAuthenticatedEndpoints:", b"TestPublicEndpoints = None\nclass TestAuthenticatedEndpoints:"),
        (b"class TestAuthenticatedEndpoints:", b"del TestPublicEndpoints\nclass TestAuthenticatedEndpoints:"),
        (b"class TestPublicEndpoints:", b"pytestmark = pytest.mark.skip\nclass TestPublicEndpoints:"),
        (b"class TestPublicEndpoints:", b"__test__ = False\nclass TestPublicEndpoints:"),
        (b"class TestPublicEndpoints:", b"class TestPublicEndpoints:\n    __test__ = False"),
        (b"class TestPublicEndpoints:", b"class TestPublicEndpoints:\n    pytestmark = pytest.mark.skip"),
        (b"class TestPublicEndpoints:", b"class TestPublicEndpoints(Disabled):"),
        (b"class TestPublicEndpoints:", b"pytest.skip('x', allow_module_level=True)\nclass TestPublicEndpoints:"),
        (b"class TestPublicEndpoints:", b"class TestPublicEndpoints: pass\nclass TestPublicEndpoints:"),
        (b"def test_ping(", b"@pytest.mark.skip\n    def test_ping("),
        (b"def test_ping(", b"@pytest.mark.parametrize('x', [])\n    def test_ping("),
        (b"class TestPublicEndpoints:", b"@pytest.mark.skip\nclass TestPublicEndpoints:"),
        (b"def test_ping(", b"def disabled_ping("),
        (b"def test_ping(", b"def test_renamed("),
        (b"class TestPublicEndpoints:", b"class TestMoved:"),
        (b"def test_ping(", b"def test_extra(self): pass\n    def test_ping("),
        (b"def test_ping(", b"def test_ping(self): pass\n    def test_ping("),
        (b"class TestPublicEndpoints:", b"if True:\n    def test_new(): pass\nclass TestPublicEndpoints:"),
        (b"def test_ping(", b"class TestNested: pass\n    def test_ping("),
    ]
    source = REPO / "tests/test_manager_boot.py"
    prior = Path.read_bytes
    content = prior(source)
    for original, replacement in changes:
        assert content.count(original) == 1
        changed = content.replace(original, replacement)
        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_bytes", lambda p: changed if p == source else prior(p))
            with pytest.raises(AssertionError, match="test_manager_boot"):
                _require_ordinary_selectors(**_selector_inputs())


def test_baseline_classifier_import_with_stub():
    # The reserved PR/main classifier runs before pytest is installed.
    import sys

    subprocess.run([
        sys.executable, "-I", "-S", "-B", "-c",
        "import runpy, sys, types; sys.modules['pytest'] = types.ModuleType('pytest'); "
        "runpy.run_path(sys.argv[1])",
        str(REPO / "tests/test_subaccount_baseline_v2_governance.py"),
    ], check=True, cwd=REPO)


def test_definition_scope_and_reviewed_additions():
    probe = (REPO / "tests/test_assert_alembic_head_messages.py").read_bytes()
    _require_head_probe_source(probe)
    with pytest.raises(AssertionError):
        _require_head_probe_source(probe + b"\ngetattr(pytest, 'skip')('x', allow_module_level=True)\n")
    plain = "def test_x(): pass"
    for helper in ("skip", "importorskip"):
        statement = f"unavailable = pytest.{helper}\nunavailable('x')"
        assert _collection_controls(statement, "x")
        assert _collection_controls(statement, "x") != _collection_controls(
            f"unavailable = pytest.{helper}\ndef test_x(): unavailable('x')", "x"
        )
    path = "tests/test_a1_no_v2_paths.py"
    original = (REPO / path).read_bytes()
    _require_slot_source(original)
    with pytest.raises(AssertionError):
        _require_slot_source(original + b"\ngetattr(pytest, 'skip')('x', allow_module_level=True)\n")
    for helper in ("skip", "importorskip"):
        for name in (helper, "unavailable"):
            prefix = f"from pytest import {helper} as {name}\n"
            call = f"{name}('fixture', allow_module_level=True)" if helper == "skip" else f"{name}('fixture')"
            assert _collection_controls(prefix + call, "x")
            assert _collection_controls(prefix + plain, "x") != _collection_controls(
                prefix + f"def test_x(): {call}", "x"
            )
            assert _collection_controls(prefix + call, "x") != _collection_controls(
                prefix + f"def test_x(): {call}", "x"
            )
    assert _collection_controls("from pytest import skip as f\nf('x')", "x") != _collection_controls(
        "from pytest import importorskip as f\nf('x')", "x"
    )
    for statement in (
        "test_x = None", "del test_x", "import pkg as test_x", "import test_x.part",
        "from pkg import test_x", "from pkg import helper as test_x", "from pkg import *",
        "from pkg import mark as pytestmark", "import config as __test__",
    ):
        assert _collection_controls(plain, "x") != _collection_controls(plain + "\n" + statement, "x")
    for statement in ("import pkg as TestX", "from pkg import TestX"):
        original = "class TestX: pass"
        assert _collection_controls(original, "x") != _collection_controls(original + "\n" + statement, "x")
    for statement in ("import pkg as test_x", "from pkg import helper as test_x"):
        original = "class TestX:\n    def test_x(self): pass"
        assert _collection_controls(original, "x") != _collection_controls(original + "\n    " + statement, "x")
    assert not _collection_controls("import test_data as helper\nfrom pkg import test_x as helper", "x")
    assert not _collection_controls("def test_x():\n    from pkg import test_x", "x")
    assert _collection_controls("from a import test_x", "x") != _collection_controls("from b import test_x", "x")
    owner = "@mark\nclass TestX:\n    def test_a(self): pass"
    method = "class TestX:\n    @mark\n    def test_a(self): pass"
    assert _definition_names(owner, "x") != _definition_names(method, "x")
    skip = "pytest.skip('known')"
    before = f"def test_a(): {skip}\ndef test_b(): pass"
    after = f"def test_a(): pass\ndef test_b(): {skip}"
    assert _collection_controls(before, "x") != _collection_controls(after, "x")
    assert _definition_names("def test_x(): pass", "x") != _definition_names(
        "async def test_x(): pass", "x"
    )
    path = "tests/v4/test_github_governance.py"
    altered = "@pytest.mark.skip\ndef test_definition_drift_in_existing_suite(): pass"
    plain = altered.split("\n")[1]
    assert _definition_digest(_definition_names(altered, path)) != _definition_digest(
        _definition_names(plain, path)
    )


def _selector_inputs():
    return {
        "workflow": CI.read_text(encoding="utf-8"),
        "accounting": (REPO / "scripts/test-accounting-release.sh").read_text(encoding="utf-8"),
        "plan": (REPO / "docs/NT_V4_V3_MODERNISATION_PLAN.md").read_text(encoding="utf-8"),
        "inventory": (REPO / "tests/v4/fixtures/ci_required_cases.json").read_text(encoding="utf-8"),
    }


@pytest.mark.parametrize("job", ["test", "accounting-contract"])
@pytest.mark.parametrize("change", ["filter", "extra_writer"])
def test_inherited_ordinary_options_require_review(job, change):
    workflow = CI.read_text(encoding="utf-8")
    candidate = yaml.load(workflow, Loader=yaml.BaseLoader)
    assert _selection_steps(yaml.safe_dump(candidate)) == _selection_steps(workflow)
    steps = candidate["jobs"][job]["steps"]
    prepare, = [s for s in steps if s.get("name") == "Prepare ordinary-route secure pytest root"]
    if change == "filter":
        original = "PYTEST_ADDOPTS=--basetemp="
        assert original in prepare["run"]
        prepare["run"] = prepare["run"].replace(original, "PYTEST_ADDOPTS=-k focus --basetemp=")
    else:
        steps.insert(steps.index(prepare) + 1, {"run": 'echo PYTEST_ADDOPTS=-kfocus >> "$GITHUB_ENV"'})
    assert _selection_steps(yaml.safe_dump(candidate)) != _selection_steps(workflow)


# This guards inherited options in the reviewed workflow, not arbitrary code
# execution on the runner. Never execute an unreviewed workflow body here.
ORDINARY_GATE = "Verify inherited ordinary pytest options"
ORDINARY_GATE_SCRIPT = r"""set -euo pipefail
export LC_ALL=C
[[ -z "${PYTEST_PLUGINS:-}" ]]
secure_root="${HOME}/.cache/ntv4-governance-pytest/${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}/${GITHUB_JOB}"
[[ "$secure_root" =~ ^/[-a-zA-Z0-9_./]+$ ]]
[[ "$(realpath -e -- "$secure_root" 2>/dev/null)" == "$secure_root" ]]
[[ "${PYTEST_ADDOPTS:-}" =~ ^--basetemp=("$secure_root"/pytest\.[a-zA-Z0-9]{8})" -p no:cacheprovider"$ ]]
for dir in "$secure_root" "${BASH_REMATCH[1]}"; do
  [[ -d "$dir" && ! -L "$dir" ]]
  [[ "$(stat -c '%u:%a' -- "$dir" 2>/dev/null)" == "$(id -u):700" ]]
done
"""


@pytest.mark.parametrize("job", ["test", "accounting-contract"])
def test_ordinary_pytest_gate_precedes_every_consumer(job):
    steps = _workflow(CI)["jobs"][job]["steps"]
    names = [s.get("name") for s in steps]
    prepare = "Prepare ordinary-route secure pytest root"
    assert names.count(prepare) == names.count(ORDINARY_GATE) == 1
    gate = names.index(ORDINARY_GATE)
    assert gate == names.index(prepare) + 1
    assert steps[gate] == {
        "name": ORDINARY_GATE,
        "if": steps[gate - 1]["if"],
        "shell": "bash",
        "run": ORDINARY_GATE_SCRIPT,
    }
    consumers = {
        "test": (
            "Run static-only migration tests",
            "Run V4 governance and fleet source-lock contracts",
            "Require foundation case inventory",
        ),
        "accounting-contract": (
            "Require isolated case inventory",
            "Assert accounting source and schema reuse boundaries",
            "Run the accounting release lane",
            "Run isolated accounting fixture regressions",
            "Run the Phase 2 accounting release lane",
            "Require migration case inventory",
        ),
    }
    for name in consumers[job]:
        assert gate < names.index(name), name


@pytest.mark.parametrize("job", ["test", "accounting-contract"])
def test_ordinary_pytest_gate_accepts_only_prepared_options(tmp_path, job):
    steps = _workflow(CI)["jobs"][job]["steps"]
    scripts = [s["run"] for s in steps if s.get("name") == ORDINARY_GATE]
    assert scripts == [ORDINARY_GATE_SCRIPT]
    root = tmp_path / ".cache" / "ntv4-governance-pytest" / "123-1" / job
    root.mkdir(mode=0o700, parents=True)
    child = root / "pytest.Ab12cd34"
    child.mkdir(mode=0o700)
    valid = f"--basetemp={child} -p no:cacheprovider"

    def check(options, *, plugins=None, accepted=False):
        env = {
            "PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "GITHUB_JOB": job,
            "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1",
        }
        if options is not None:
            env["PYTEST_ADDOPTS"] = options
        if plugins is not None:
            env["PYTEST_PLUGINS"] = plugins
        result = subprocess.run(
            ["bash", "-c", scripts[0]], cwd=tmp_path, env=env, capture_output=True,
        )
        assert result.stdout == result.stderr == b""
        assert (result.returncode == 0) is accepted, (options, plugins)

    check(valid, accepted=True)
    check(valid, plugins="", accepted=True)
    check(valid, plugins="synthetic_plugin")
    for options in (
        None, "", "--collect-only", f"{valid} --collect-only", f"-k focus {valid}",
        f"{valid} -m smoke", f"{valid} --deselect=tests", f"{valid}\n--ignore=tests",
        f"{valid} -p synthetic_plugin", f"{valid} {valid}", f"--basetemp={child}",
    ):
        check(options)

    link = root / "pytest.12345678"
    link.symlink_to(child, target_is_directory=True)
    outside = tmp_path / child.name
    outside.mkdir(mode=0o700)
    for path in (outside, link, root / "pytest.MISSING1", root / ".." / job / child.name):
        check(valid.replace(str(child), str(path)))
    child.chmod(0o755)
    check(valid)
    child.chmod(0o700)
    root.chmod(0o755)
    check(valid)


def test_platform_test_file_inventory_requires_disposition():
    _require_ordinary_selectors(**_selector_inputs())


@pytest.mark.parametrize(("source", "old", "new"), [
    ("workflow", "pytest -v ", "pytest -v -k narrow "),
    ("workflow", "hard_do_not_create_registry or designated_reuse_seams_remain_canonical",
     "designated_reuse_seams_remain_canonical"),
    ("workflow", 'TMPDIR="$secure_tmp" ./scripts/test-accounting-release.sh phase2',
     'TMPDIR="$secure_tmp" PYTEST_ADDOPTS=-kone ./scripts/test-accounting-release.sh phase2'),
    ("accounting", 'python3 -m pytest -q tests/accounting/test_release_lane.py -k',
     'python3 -m pytest -q tests/accounting/test_release_lane.py --collect-only -k'),
    ("workflow", "  m2b-fixture-contract:\n", "  m2b-fixture-contract:\n    if: false\n"),
    ("workflow", "\npermissions:\n", "\nenv:\n  PYTEST_ADDOPTS: -k narrow\npermissions:\n"),
    ("workflow", 'governance_contracts+=("$risk_stop_test")', ":"),
    ("workflow", "pytest_targets=(tests/v4/m2b ", "pytest_targets=("),
    ("accounting", "  tests/accounting\n", "  tests/accounting/test_release_lane.py\n"),
    ("accounting", "  tests/test_terminal_latch_boot_guard.py\n", ""),
    ("plan", "test_initdb_replay.py` | A2 · Required integration",
     "test_initdb_replay.py` | A2 · Conditional"),
    ("inventory", "tests/v4/test_compose_safety.py", "tests/v4/test_source_lock.py"),
])
def test_ordinary_selector_rejects_drift_with_intact_files(source, old, new):
    inputs = _selector_inputs()
    assert old in inputs[source]
    inputs[source] = inputs[source].replace(old, new)
    with pytest.raises(AssertionError):
        _require_ordinary_selectors(**inputs)


@pytest.mark.parametrize("drift", ["missing", "rename", "new"])
def test_file_inventory_rejects_undispositioned_changes(tmp_path, drift):
    expected = {"tests/test_required.py", "tests/test_other.py"}
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "tests").mkdir()
    actual = expected.copy()
    if drift != "new":
        actual.remove("tests/test_required.py")
    if drift != "missing":
        actual.add("tests/test_other_name.py")
    for path in actual:
        (tmp_path / path).touch()
    with pytest.raises(AssertionError):
        _require_platform_files(tmp_path, expected)


REPORT_HEAD = "${{ github.event.pull_request.head.sha || github.sha }}"
REPORT_CONTEXT = '''report_context="$(python3 -I -S -B - <<'PY'
import json
from os import environ as env
print(json.dumps({
    "event": env["GITHUB_EVENT_NAME"], "route": "ordinary", "job": env["GITHUB_JOB"],
    "head": env["REPORT_HEAD"], "event_sha": env["GITHUB_SHA"],
    "run_id": env["GITHUB_RUN_ID"], "attempt": env["GITHUB_RUN_ATTEMPT"],
    "runner_os": env["RUNNER_OS"], "arch": env["RUNNER_ARCH"],
    "image_os": env["ImageOS"], "image_version": env["ImageVersion"],
}))
PY
)"'''


def _report_setup(*groups):
    block = "-".join(groups)
    paths = " ".join(f'"$reports/{group}"' for group in groups)
    return [
        *REPORT_CONTEXT.splitlines(),
        f'reports="$RUNNER_TEMP/nt-v4-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT-$GITHUB_JOB-{block}"',
        f'mkdir -m 0700 -- "$reports" {paths}',
    ]


def _report_vars(group):
    return f'NT_V4_REPORT_ROOT="$reports/{group}" NT_V4_REPORT_CONTEXT="$report_context" \\'


def _report_verification(group, python="python3"):
    command = f"  {python} -B scripts/v4/check-ci-selection.py --verify-reports {group}"
    if group in {"commands", "isolated", "strategy"}:
        return [
            "env -i PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \\",
            "  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \\",
            "  " + _report_vars(group),
            command,
        ]
    return [_report_vars(group), command]


def _require_isolated_producer(steps):
    index = {step.get("name"): i for i, step in enumerate(steps)}
    name = "Require isolated case inventory"
    assert sum(step.get("name") == name for step in steps) == 1
    assert index["Install M2B accounting runtime closure"] < index[name]
    assert index[name] < index["Build and verify local manager migration image"]
    step = steps[index[name]]
    assert set(step) == {"name", "id", "if", "shell", "env", "run"}
    assert step["id"] == "cases_isolated"
    assert step["env"] == {"REPORT_HEAD": REPORT_HEAD}
    assert step["if"] == steps[index["Require migration case inventory"]]["if"]
    assert step["shell"] == "bash"
    assert step["run"].splitlines() == [
        "set -euo pipefail",
        "[[ ! -e /run/secrets && ! -L /run/secrets ]]",
        "python_bin=\"$(command -v python3)\"",
        "[[ \"$python_bin\" == /* && -x \"$python_bin\" ]]",
        "env -i PATH=/usr/bin:/bin \"$python_bin\" -I -B -c 'import psycopg2, nautilus_trader; assert nautilus_trader.__version__ == \"1.224.0\"'",
        *_report_setup("isolated"),
        "env -i PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \\",
        "  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 NT_V3_NS_STRATEGIES_DIR=/dev/null \\",
        "  " + _report_vars("isolated"),
        "  \"$python_bin\" -B scripts/v4/check-ci-selection.py isolated",
        *_report_verification("isolated", '"$python_bin"'),
    ]


def test_ordinary_ci_requires_isolated_case_inventory_before_services():
    _require_isolated_producer(_workflow(CI)["jobs"]["accounting-contract"]["steps"])
    isolated = _json(REPO / "tests/v4/fixtures/ci_required_cases.json")["isolated"]
    assert isolated["tests/test_manager_metadata_seed.py"] == [
        "test_lifespan_seeds_before_yield",
        "test_seed_wrapper_delegates_to_imported_helper",
        "test_seed_inserts_missing_system_defaults_then_commits",
    ]
    assert isolated["tests/test_assert_alembic_head_messages.py"] == [
        "test_case_a_db_head_none_says_run_stamp",
        "test_case_b_db_head_unknown_says_rolled_back",
        "test_case_c_db_head_mismatch_says_upgrade",
        "test_matching_head_accepts_current_revision",
    ]
    assert len(isolated) == 36
    assert sum(map(len, isolated.values())) == 429


@pytest.mark.parametrize(("old", "new"), [
    ('env["ImageVersion"]', 'env["GITHUB_REF"]'),
    ('env["REPORT_HEAD"]', 'env["GITHUB_SHA"]'),
    ("mkdir -m 0700", "mkdir -p"),
    ("env -i PATH=", "env PATH="),
    ('NT_V4_REPORT_ROOT="$reports/isolated"', 'NT_V4_REPORT_ROOT="$RUNNER_TEMP"'),
    ('NT_V4_REPORT_CONTEXT="$report_context"', ""),
    ("--verify-reports isolated", "--verify-reports strategy"),
    ("--verify-reports isolated", "--verify-reports isolated || true"),
])
def test_case_producer_rejects_report_drift(old, new):
    steps = _workflow(CI)["jobs"]["accounting-contract"]["steps"]
    _require_isolated_producer(steps)
    step = next(s for s in steps if s.get("id") == "cases_isolated")
    assert old in step["run"]
    step["run"] = step["run"].replace(old, new, 1)
    with pytest.raises(AssertionError):
        _require_isolated_producer(steps)


def test_ordinary_ci_requires_foundation_and_migration_cases():
    jobs = _workflow(CI)["jobs"]
    ordinary = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route != 'true' }}"
    )
    governance = next(
        s for s in jobs["test"]["steps"]
        if s.get("name") == "Run V4 governance and fleet source-lock contracts"
    )
    assert "\n  tests/v4/test_ci_selection.py\n" in governance["run"]
    inventory = REPO / "tests/v4/fixtures/ci_required_cases.json"
    assert len(_json(inventory)["foundation"]) == 41
    assert sum(map(len, _json(inventory)["foundation"].values())) == 333
    assert len(_json(inventory)["migration"]) == 11
    assert sum(map(len, _json(inventory)["migration"].values())) == 76
    assert {path: len(names) for path, names in _json(inventory)["strategy"].items()} == {
        "tests/test_forbid_unknown_fields_coverage.py": 14,
    }
    assert hashlib.sha256(inventory.read_bytes()).hexdigest() == (
        "7d1339c926e5c32efc1e201a5713a59c6395f36f49a98c5cdee55ba03e82bda1"
    )
    for job, group in (("test", "foundation"), ("accounting-contract", "migration")):
        steps = jobs[job]["steps"]
        checks = [s for s in steps if s.get("name") == f"Require {group} case inventory"]
        assert len(checks) == 1
        check = checks[0]
        assert set(check) == {"name", "id", "if", "shell", "env", "run"}
        assert check["id"] == f"cases_{group}"
        assert "continue-on-error" not in jobs[job]
        assert check["if"] == ordinary
        assert check["shell"] == "bash"
        assert check["env"] == {
            "REPORT_HEAD": REPORT_HEAD,
            "PYTEST_ADDOPTS": "",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if group == "foundation":
            assert check["run"].splitlines() == [
                "set -euo pipefail",
                *_report_setup("foundation", "commands"),
                _report_vars("foundation"),
                "  DOCKER_HOST=unix:///dev/null python3 -B scripts/v4/check-ci-selection.py foundation",
                "[[ ! -e /run/secrets && ! -L /run/secrets ]]",
                "[[ ! -e _legacy_baseline && ! -L _legacy_baseline ]]",
                "[[ ! -e _v4_provenance && ! -L _v4_provenance ]]",
                "env -i PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \\",
                "  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 NT_V3_NS_STRATEGIES_DIR=/dev/null \\",
                "  " + _report_vars("commands"),
                "  DOCKER_HOST=unix:///dev/null \"$(command -v python3)\" -B scripts/v4/check-ci-selection.py commands",
                *_report_verification("foundation"),
                *_report_verification("commands", '"$(command -v python3)"'),
            ]
            assert {p: len(ids) for p, ids in _json(inventory)["commands"].items()} == {
                "tests/test_data_updater_startup_catchup.py": 16,
                "tests/test_fleet_restart_target_selection.py": 14,
                "tests/test_no_orphan_imports.py": 3,
            }
            continue

        checkout = steps[steps.index(check) - 1]
        assert checkout == {
            "name": "Checkout pinned strategy for synthetic migration cases",
            "if": ordinary,
            "uses": f"actions/checkout@{ACTION_PINS['actions/checkout']}",
            "with": {
                "repository": "neelmusic11/Nautilus_Strategies",
                "ref": RUNTIME_STRATEGY_COMMIT,
                "path": "_ci_migration/strategy",
                "persist-credentials": "false",
            },
        }
        assert check["run"].splitlines() == [
            "set -euo pipefail",
            'root="$GITHUB_WORKSPACE/_ci_migration/strategy"',
            '[[ -d "$root/.git" && -d "$root/strategies" ]]',
            f'[[ "$(git -C "$root" rev-parse HEAD)" == "{RUNTIME_STRATEGY_COMMIT}" ]]',
            f"""[[ "$(git -C "$root" rev-parse 'HEAD^{{tree}}')" == "{RUNTIME_STRATEGY_TREE}" ]]""",
            'git -C "$root" diff --quiet',
            'git -C "$root" diff --cached --quiet',
            'untracked="$(git -C "$root" ls-files --others)"',
            '[[ -z "$untracked" ]]',
            'git ls-files --error-unmatch tests/migration/data/{BTC,ETH}USDT-PERP_5m.csv >/dev/null',
            'git diff --quiet HEAD -- tests/migration/data/{BTC,ETH}USDT-PERP_5m.csv',
            '[[ ! -e /run/secrets && ! -L /run/secrets ]]',
            *_report_setup("strategy", "migration"),
            'env -i PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \\',
            '  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 NT_V3_NS_STRATEGIES_DIR="$root/strategies" \\',
            "  " + _report_vars("strategy"),
            '  "$(command -v python3)" -B scripts/v4/check-ci-selection.py strategy',
            _report_vars("migration"),
            'PYTHONPATH="$root" NT_V3_NS_STRATEGIES_DIR="$root/strategies" \\',
            '  python3 -B scripts/v4/check-ci-selection.py migration',
            *_report_verification("strategy", '"$(command -v python3)"'),
            *_report_verification("migration"),
        ]


def _require_ordinary_events(workflow):
    for event in ("push", "pull_request"):
        assert set(workflow["on"][event]) == {"branches"}
    assert set(workflow["on"]["pull_request"]["branches"]) == REQUIRED_BRANCHES
    assert set(workflow["on"]["push"]["branches"]) == REQUIRED_BRANCHES | {
        "codex/nt-v4-*", "codex/binance-accounting-phase*",
    }


@pytest.mark.parametrize("event", ["push", "pull_request"])
@pytest.mark.parametrize("key", ["paths", "paths-ignore"])
def test_ordinary_events_reject_path_filters(event, key):
    workflow = _workflow(CI)
    workflow["on"][event][key] = ["tests/**"]
    with pytest.raises(AssertionError):
        _require_ordinary_events(workflow)


def test_ci_protected_routes_separate_legacy_baseline_and_v4_fleet_provenance() -> None:
    workflow = _workflow(CI)
    fleet_lock = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    fleet_strategy = fleet_lock["sources"]["strategy"]
    ci_dependency = fleet_lock["sources"]["ci_dependencies"][
        "strategy_test_requirements"
    ]
    validation_target = fleet_lock["validation_targets"]["s11_ns4dca"]
    comparison_binding = fleet_lock["validation_comparisons"]["s11_ns4dca"]
    _require_ordinary_events(workflow)
    job_contexts = {job["name"] for job in workflow["jobs"].values()}
    assert REQUIRED_CONTEXTS <= job_contexts
    assert job_contexts - REQUIRED_CONTEXTS == {"m2b-fixture-contract"}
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
        assert companion[0]["if"] == (
            "${{ needs.baseline-route.result == 'success' && "
            "needs.lint.result == 'success' && "
            "needs.baseline-route.outputs.static_route == 'false' && "
            "needs.baseline-route.outputs.m2a_route != 'true' }}"
        )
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
    _assert_runtime_policy(migration, fleet_strategy)
    assert ci_dependency == {
        "commit": CI_REQUIREMENTS_COMMIT,
        "path": CI_REQUIREMENTS_PATH,
        "remote": "https://github.com/neelmusic11/Nautilus_Strategies",
        "role": CI_REQUIREMENTS_ROLE,
        "runtime_eligible": False,
        "tree": CI_REQUIREMENTS_TREE,
    }
    assert ci_dependency["commit"] != fleet_strategy["commit"]
    assert ci_dependency["tree"] != fleet_strategy["tree"]
    assert all(
        not ci_dependency["path"].startswith(f"{path.rstrip('/')}/")
        for path in fleet_strategy["runtime_paths"]
    )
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

    validation_checkout = next(
        step
        for step in migration["steps"]
        if step.get("name") == "Checkout fleet-locked validation strategy overlay"
    )
    assert validation_checkout["with"] == {
        "fetch-depth": "0",
        "path": "_v4_provenance/validation-strategies",
        "persist-credentials": "false",
        "ref": validation_target["observation_overlay"]["commit"],
        "repository": "neelmusic11/Nautilus_Strategies",
    }
    comparison_checkout = next(
        step
        for step in migration["steps"]
        if step.get("name") == "Checkout fleet-locked comparison strategy overlay"
    )
    assert comparison_checkout["with"] == {
        "fetch-depth": "0",
        "path": "_v4_provenance/comparison-strategies",
        "persist-credentials": "false",
        "ref": comparison_binding["observation_overlay"]["commit"],
        "repository": "neelmusic11/Nautilus_Strategies",
    }
    assert {
        validation_target["observation_overlay"]["commit"],
        comparison_binding["observation_overlay"]["commit"],
    }.isdisjoint({fleet_strategy["commit"], ci_dependency["commit"]})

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
    assert 'mv "${GITHUB_WORKSPACE}/_v4_provenance/validation-strategies"' in (
        relocate["run"]
    )
    assert 'mv "${GITHUB_WORKSPACE}/_v4_provenance/comparison-strategies"' in (
        relocate["run"]
    )
    assert "NTV4_PRISTINE_ROOT=" in relocate["run"]
    assert "NTV4_VALIDATION_STRATEGY_ROOT=" in relocate["run"]
    assert "NTV4_COMPARISON_STRATEGY_ROOT=" in relocate["run"]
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
    assert contracts["if"] == relocate["if"] == fleet_checkout["if"]
    assert "continue-on-error" not in migration
    assert "continue-on-error" not in contracts
    assert '[[ "$(git rev-parse --is-shallow-repository)" == false ]]' in contracts["run"]
    assert (
        "governance_contracts=(\n"
        "  tests/test_subaccount_baseline_v2_governance.py\n"
        "  tests/v4/test_github_governance.py\n"
    ) in contracts["run"]
    assert "tests/v4/test_source_lock.py" in contracts["run"]
    assert 'plan_traceability_test="tests/v4/test_plan_traceability.py"' in contracts[
        "run"
    ]
    assert '[[ -f "$plan_traceability_test" ]]' in contracts["run"]
    assert 'governance_contracts+=("$plan_traceability_test")' in contracts["run"]
    assert '"${governance_contracts[@]}"' in contracts["run"]
    assert "scripts/verify-v4-source-lock.py --check" in contracts["run"]
    assert '--strategy-root "$NTV4_FLEET_STRATEGY_REPO"' in contracts["run"]
    assert (
        '--validation-strategy-root "$NTV4_VALIDATION_STRATEGY_ROOT"'
        in contracts["run"]
    )
    assert (
        '--comparison-strategy-root "$NTV4_COMPARISON_STRATEGY_ROOT"'
        in contracts["run"]
    )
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
        "ref": ci_dependency["commit"],
        "repository": "neelmusic11/Nautilus_Strategies",
        "sparse-checkout": ci_dependency["path"],
        "sparse-checkout-cone-mode": "false",
    }
    dependency_identity = next(
        step
        for step in accounting["steps"]
        if step.get("name") == "Verify hash-locked strategy CI dependency identity"
    )
    assert dependency_identity["if"] == dependency_checkout["if"]
    assert dependency_identity["shell"] == "bash"
    assert f'== "{ci_dependency["commit"]}"' in dependency_identity["run"]
    assert f'== "{ci_dependency["tree"]}"' in dependency_identity["run"]
    assert "rev-parse HEAD" in dependency_identity["run"]
    assert "rev-parse 'HEAD^{tree}'" in dependency_identity["run"]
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
        dependency_identity
    ) < accounting["steps"].index(dependency_install)

    occurrences = [
        step.get("name", "")
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if LEGACY_BASELINE_COMMIT in str(step)
    ]
    assert occurrences
    assert all("legacy baseline" in name.lower() for name in occurrences)


def test_m2b_fixture_lane_includes_future_synthetic_native_contract() -> None:
    workflow = _workflow(CI)
    fixture_job = workflow["jobs"]["m2b-fixture-contract"]
    contract = next(
        step
        for step in fixture_job["steps"]
        if step.get("name") == "Run the complete fixture contract without network"
    )
    run = contract["run"]

    assert (
        "native_test=tests/v4/platform/test_synthetic_native_execution.py" in run
    )
    assert '[[ -f "$native_test" ]]' in run
    assert 'lint_targets+=("$native_test")' in run
    assert 'pytest_targets+=("$native_test")' in run
    assert 'ruff check --no-cache "${lint_targets[@]}"' in run
    assert '"${pytest_targets[@]}"' in run
    _assert_isolated_core(run)


@pytest.mark.parametrize(
    ("target", "replacement"),
    [
        ("tests/v4/platform/test_core_platform_e2e.py", "# tests/v4/platform/test_core_platform_e2e.py"),
        (
            "tests/v4/platform/test_core_platform_adversarial.py",
            "# tests/v4/platform/test_core_platform_adversarial.py",
        ),
        ("tests/v4/test_pf2_native_host.py", "# tests/v4/test_pf2_native_host.py"),
        ('import nautilus_trader; ', ''),
        (
            'lint_targets+=("${core_tests[@]}" tests/v4/platform/fixtures/synthetic_accounting.py)',
            '# lint_targets+=("${core_tests[@]}" tests/v4/platform/fixtures/synthetic_accounting.py)',
        ),
        (
            'lint_targets+=(tests/v4/platform/fixtures/synthetic_hedging.py)',
            '# lint_targets+=(tests/v4/platform/fixtures/synthetic_hedging.py)',
        ),
        ('"${core_tests[@]}"', '"${core_tests[@]}" || true'),
        ("NT_V3_NS_STRATEGIES_DIR=/dev/null", "exit 0\nNT_V3_NS_STRATEGIES_DIR=/dev/null"),
        ("core_tests=(", "exit 0\ncore_tests=("),
        ('"$M2B_VENV/bin/python" -m ruff', '# "$M2B_VENV/bin/python" -m ruff'),
        ("native_test=", "export PYTEST_ADDOPTS=-kminute_cut\nnative_test="),
    ],
)
def test_core_lane_rejects_disabled_coverage(target: str, replacement: str) -> None:
    steps = _workflow(CI)["jobs"]["m2b-fixture-contract"]["steps"]
    run = next(
        step["run"]
        for step in steps
        if step.get("name") == "Run the complete fixture contract without network"
    )
    prefix, match, suffix = run.rpartition(target)
    assert match
    with pytest.raises(AssertionError):
        _assert_isolated_core(prefix + replacement + suffix)


def _assert_isolated_core(run: str) -> None:
    # This is an executable shell block. Checking fragments alone misses
    # early exits, skipped lint and options that silently narrow collection.
    # Require review of the whole invocation, including the fresh interpreter.
    expected = r"""set -euo pipefail
fixture_home="$RUNNER_TEMP/m2b-fixture-home"
fixture_tmp="$RUNNER_TEMP/m2b-fixture-pytest"
install -d -m 0700 "$fixture_home" "$fixture_tmp"
pf2_job="$GITHUB_EVENT_NAME $GITHUB_RUN_ID $GITHUB_RUN_ATTEMPT ${{ github.event.pull_request.head.sha || github.sha }} $GITHUB_SHA $(git --no-replace-objects show -s --format='%H %T %P' HEAD)"
sudo env -i \
  NTV4_PF2_JOB="$pf2_job" \
  HOME="$fixture_home" \
  PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  GITHUB_WORKSPACE="$GITHUB_WORKSPACE" \
  M2B_VENV="$RUNNER_TEMP/m2b-ci-venv" \
  RUNNER_TEMP="$RUNNER_TEMP" \
  PYTHONPATH="$GITHUB_WORKSPACE" \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  unshare --net -- bash --noprofile --norc -c '
    set -euo pipefail
    cd "$GITHUB_WORKSPACE"
    git config --global --add safe.directory "$GITHUB_WORKSPACE/_m2b_strategy/golden"
    git config --global --add safe.directory "$GITHUB_WORKSPACE/_m2b_strategy/deployed"
    git config --global --add safe.directory /home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-observer
    git config --global --add safe.directory /home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-deployed-observer
    native_test=tests/v4/platform/test_synthetic_native_execution.py
    lint_targets=(
      ntv4/validation scripts/v4-m2b-*.py tests/v4/m2b
      tests/v4/test_source_lock.py
    )
    core_tests=(
      tests/v4/platform/test_core_platform_e2e.py
      tests/v4/platform/test_core_platform_adversarial.py
      tests/v4/test_pf2_native_host.py
    )
    lint_targets+=("${core_tests[@]}" tests/v4/platform/fixtures/synthetic_accounting.py)
    lint_targets+=(tests/v4/platform/fixtures/synthetic_hedging.py)
    pytest_targets=(tests/v4/m2b tests/v4/test_source_lock.py)
    if [[ -f "$native_test" ]]; then
      lint_targets+=("$native_test")
      pytest_targets+=("$native_test")
    fi
    "$M2B_VENV/bin/python" -m ruff check --no-cache "${lint_targets[@]}"
    "$M2B_VENV/bin/python" -B scripts/v4/m2b_fixture_receipts.py run
    "$M2B_VENV/bin/python" -m pytest -q -p no:cacheprovider \
      --basetemp "$RUNNER_TEMP/m2b-fixture-pytest" \
      "${pytest_targets[@]}"
    # Do not inherit strategy modules loaded by the M2B fixture tests.
    NT_V3_NS_STRATEGIES_DIR=/dev/null "$M2B_VENV/bin/python" -B -c \
      "import sys; sys.modules[\"strategies\"] = None; import nautilus_trader; import runpy; sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name=\"__main__\")" \
      scripts/v4/pf2_native_receipts.py native \
      -q -p no:cacheprovider --basetemp "$RUNNER_TEMP/pf11-fixture-pytest" \
      "${core_tests[@]}"
  '
"""
    assert run == expected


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
    assert isolated["env"] == {"NT_V4_LANE_STEP": "isolated"}
    assert phase1["env"] == {
        "NT_V4_LANE_STEP": "phase1",
        "STRATEGIES_COMMIT": "${{ env.LEGACY_BASELINE_STRATEGIES_COMMIT }}",
        "STRATEGIES_REPO": "${{ env.LEGACY_BASELINE_STRATEGIES_REPO }}",
    }
    for nodeid in ISOLATED_ACCOUNTING_FIXTURES:
        assert f"--deselect={nodeid}" in phase1["run"]
        assert nodeid in isolated["run"]
    assert "STRATEGIES_COMMIT" not in isolated.get("env", {})
    assert "STRATEGIES_REPO" not in isolated.get("env", {})
    assert "./scripts/test-accounting-release.sh phase1" in phase1["run"]


def test_accounting_lanes_bind_an_inspected_local_manager_migration_image() -> None:
    workflow = _workflow(CI)
    accounting = workflow["jobs"]["accounting-contract"]
    steps = accounting["steps"]
    build = next(
        step
        for step in steps
        if step.get("name") == "Build and verify local manager migration image"
    )
    phase1 = next(
        step for step in steps if step.get("name") == "Run the accounting release lane"
    )
    phase2 = next(
        step
        for step in steps
        if step.get("name") == "Run the Phase 2 accounting release lane"
    )

    assert build["if"] == phase1["if"] == phase2["if"]
    assert steps.index(build) < steps.index(phase1) < steps.index(phase2)
    build_run = build["run"]
    assert "set -euo pipefail" in build_run
    assert 'manager_image="nt-v3-manager:latest"' in build_run
    assert '--build-arg NTV3_BUILD_COMMIT="$GITHUB_SHA"' in build_run
    assert "--build-arg NTV3_BUILD_SOURCE=ci-accounting-contract" in build_run
    assert '--tag "$manager_image"' in build_run
    assert "--file nui/manager/Dockerfile" in build_run
    assert "manager_image_id=" in build_run
    assert "org.opencontainers.image.revision" in build_run
    assert "org.opencontainers.image.source" in build_run
    assert '[[ "$manager_revision" == "$GITHUB_SHA" ]]' in build_run
    assert '[[ "$manager_source" == "ci-accounting-contract" ]]' in build_run
    assert "NTV3_CI_MANAGER_IMAGE_ID" in build_run
    for lane in (phase1, phase2):
        lane_run = lane["run"]
        assert lane_run.count("docker image inspect") >= 4
        assert lane_run.count('[[ "$manager_image_id" == "$NTV3_CI_MANAGER_IMAGE_ID" ]]') == 2
        assert lane_run.count('[[ "$manager_revision" == "$GITHUB_SHA" ]]') == 2


def test_release_workflow_is_least_privilege_gated_and_requires_provenance() -> None:
    workflow = _workflow(RELEASE)
    assert workflow["on"]["push"]["tags"] == ["v3.*"]
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"] == {
        "cancel-in-progress": "false",
        "group": "release-publication",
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
    release = next(
        step
        for step in jobs["publish-nt-core-wheels"]["steps"]
        if step.get("uses", "").startswith("softprops/action-gh-release@")
    )
    assert release["with"]["overwrite_files"] == "false"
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
