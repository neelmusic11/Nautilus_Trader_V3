from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml


REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "verify-v4-source-lock.py"
REAL_LOCK = REPO / "config" / "v4" / "fleet.lock.yaml"
PLAN_SHA256 = "af71207ae647c598447723f9329092dd16350ba19d934cd4949dd92c08098c35"
DELTA_SHA256 = "a" * 64
REAL_DELTA_SHA256 = "636d709426c5ac4ea13ff05e58ab046f22f297c290f5add0b5760469516890e1"
RELEASE_SIGNER = (
    "https://github.com/example/platform-fixture/"
    ".github/workflows/release.yml@refs/heads/main"
)
GOVERNANCE_EVIDENCE_PATH = (
    ".github/governance/evidence/github-governance-after.json"
)
APPROVED_ACTION_PATTERNS = [
    "actions/attest-build-provenance@ef244123eb79f2f7a7e75d99086184180e6d0018",
    "actions/checkout@11d5960a326750d5838078e36cf38b85af677262",
    "actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093",
    "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065",
    "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02",
    "docker/build-push-action@10e90e3645eae34f1e60eeb005ba3a3d33f178e8",
    "docker/login-action@c94ce9fb468520275223c153574b00df6fe4bcc9",
    "docker/metadata-action@c299e40c65443455700f0fdfc63efafe5b349051",
    "docker/setup-buildx-action@8d2750c68a42422c14e847fe6c8ac0403b4cbd6f",
    "docker/setup-qemu-action@c7c53464625b32c7a7e944ae62b3e17d2b600130",
    "softprops/action-gh-release@3bb12739c298aeb8a4eeaf626c5b8d85266b0e65",
]
APPROVED_ACTION_SETTINGS = {
    "allowed_actions": "selected",
    "default_workflow_permissions": "read",
    "github_owned_allowed": False,
    "patterns_allowed": APPROVED_ACTION_PATTERNS,
    "sha_pinning_required": True,
    "verified_allowed": False,
    "workflows_can_approve_pull_requests": False,
}
APPROVED_MERGE_SETTINGS = {
    "allow_merge_commit": True,
    "allow_rebase_merge": False,
    "allow_squash_merge": False,
    "delete_branch_on_merge": True,
}
APPROVED_SECURITY_SETTINGS = {
    "secret_scanning": "enabled",
    "secret_scanning_push_protection": "enabled",
}
REQUIRED_CHECKS = [
    {"context": "Accounting release contract", "integration_id": 15368},
    {"context": "Classify baseline v2 CI route", "integration_id": 15368},
    {"context": "Lint scripts + compose", "integration_id": 15368},
    {"context": "Migration test suite", "integration_id": 15368},
]
REQUIRED_CODEOWNER_PATHS = [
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
]


def _write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()


def _commit_repo(root: Path, remote: str, *, tag: str | None = None) -> tuple[str, str]:
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "NT V4 Tests")
    _git(root, "config", "user.email", "nt-v4-tests@example.invalid")
    _git(root, "remote", "add", "origin", remote)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "fixture source")
    if tag is not None:
        _git(root, "tag", tag)
    return _git(root, "rev-parse", "HEAD"), _git(root, "rev-parse", "HEAD^{tree}")


def _canonical_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(
            data,
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=True,
            width=4096,
        ),
        encoding="utf-8",
    )


def _canonical_json_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        json.dumps(
            data,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    )


@dataclass
class FleetFixture:
    platform: Path
    strategy: Path
    pristine: Path
    lock: Path
    data: dict


@pytest.fixture()
def fleet_fixture(tmp_path: Path) -> FleetFixture:
    platform = tmp_path / "platform"
    strategy = tmp_path / "strategy"
    pristine = tmp_path / "pristine"
    platform.mkdir()
    strategy.mkdir()
    pristine.mkdir()

    _write(platform, ".gitignore", "**/__pycache__/\n*.ignored\n")
    _write(platform, "deploy/v4/compose.dev.yml", "services: {}\n")
    _write(platform, "deploy/v4/env/validation.env", "NT_V4_MODE=validation\n")
    _write(platform, "runner/fixture.lock", "fixture==1.0 --hash=sha256:" + "b" * 64 + "\n")
    _write(platform, "runner/runtime.py", "VALUE = 1\n")
    _write(platform, "nautilus_core/runtime.py", "VALUE = 1\n")
    _write(platform, "alembic/alembic.ini", "[alembic]\nscript_location = alembic\n")
    _write(platform, "alembic/env.py", "# fixture\n")
    _write(
        platform,
        "alembic/versions/001_baseline.py",
        'revision = "001_baseline"\ndown_revision = None\n',
    )
    _write(
        platform,
        "alembic/versions/018_epoch_owned_accounting_progress.py",
        'revision = "018_epoch_owned_progress"\ndown_revision = "001_baseline"\n',
    )
    _write(platform, "postgres/init/00_fixture.sql", "CREATE TABLE fixture (id int);\n")
    _write(platform, "postgres/init/01_grants.sql", "GRANT SELECT ON fixture TO public;\n")
    platform_remote = "https://github.com/example/platform-fixture"
    platform_commit, platform_tree = _commit_repo(platform, platform_remote)

    executable_path = _write(
        strategy,
        "strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py",
        "class VisionDonchianV1C_NTConfig: pass\n"
        "class VisionDonchianV1C_NTStrategy: pass\n",
    )
    config_path = strategy / "strategies/S1/S1_VisionDonchian_Binance/s1_vd_nt_config.yaml"
    _canonical_write(
        config_path,
        {
            "config_path": "VisionDonchianV1C_NT:VisionDonchianV1C_NTConfig",
            "strategy_path": "VisionDonchianV1C_NT:VisionDonchianV1C_NTStrategy",
        },
    )
    _write(strategy, "strategies/run.py", "# fixture\n")
    _write(strategy, "strategies/shared/__init__.py", "# fixture\n")
    strategy_remote = "https://github.com/example/strategy-fixture"
    strategy_commit, strategy_tree = _commit_repo(strategy, strategy_remote)

    _write(pristine, "README.md", "fixture upstream\n")
    pristine_remote = "https://github.com/example/nautilus-fixture"
    upstream_tag = "v1.224.0-fixture"
    pristine_commit, pristine_tree = _commit_repo(
        pristine,
        pristine_remote,
        tag=upstream_tag,
    )

    audit_script = _write(
        platform,
        "scripts/audit-nautilus-patches.py",
        f'print("PATCH_AUDIT_OK modified=0 fork_only=0 upstream_only_pruned=0 total=0 delta_sha256={DELTA_SHA256}")\n',
    )
    register = _write(platform, "nautilus_core/PATCH_REGISTER.md", "fixture register\n")

    migration_paths = [
        "alembic/alembic.ini",
        "alembic/env.py",
        "alembic/versions/001_baseline.py",
        "alembic/versions/018_epoch_owned_accounting_progress.py",
    ]
    postgres_init_paths = [
        "postgres/init/00_fixture.sql",
        "postgres/init/01_grants.sql",
    ]
    data = {
        "eligibility": {
            "blocking_reasons": [
                "annotated_tag_signature_not_verified",
                "lock_authorities_not_configured",
                "oci_images_not_built",
                "oci_sbom_attestation_roots_not_configured",
                "protected_refs_not_verified",
                "release_manifest_signer_not_configured",
            ],
            "declared": "development_only",
        },
        "images": [
            {
                "attestation": {
                    "predicate_type": "not_configured",
                    "signer_identity": "not_configured",
                    "state": "not_built",
                },
                "digest": "not_built",
                "name": "nt-v4-runner",
                "repository": "ghcr.io/example/nt-v4-runner",
                "sbom": {"sha256": "not_built", "state": "not_built"},
            }
        ],
        "materials": {
            "configurations": [
                {"path": path, "sha256": _sha256(platform / path)}
                for path in ["deploy/v4/compose.dev.yml", "deploy/v4/env/validation.env"]
            ],
            "lockfiles": [
                {"path": "runner/fixture.lock", "sha256": _sha256(platform / "runner/fixture.lock")}
            ],
            "migrations": {
                "compatibility": {
                    "baseline_revision": "001_baseline",
                    "compose_project": "ntv4-m2a-validation",
                    "postgres_init_file_count": len(postgres_init_paths),
                    "scope": "disposable_validation_only",
                    "target_revision": "018_epoch_owned_progress",
                    "validated_path": "existing_v3_fresh_init",
                },
                "files": [
                    {"path": path, "sha256": _sha256(platform / path)} for path in migration_paths
                ],
                "head": "018_epoch_owned_progress",
                "root": "alembic",
            },
            "postgres_init": {
                "files": [
                    {"path": path, "sha256": _sha256(platform / path)}
                    for path in postgres_init_paths
                ],
                "root": "postgres/init",
            },
        },
        "metadata": {
            "methodology": "rfc8785-canonical-json+deterministic-yaml-v1",
            "plan_sha256": PLAN_SHA256,
            "task": "V4-2A.3+V4-2A.4+V4-2A.7",
        },
        "nautilus_core": {
            "audit_script": {
                "path": "scripts/audit-nautilus-patches.py",
                "sha256": _sha256(audit_script),
            },
            "patch_register": {
                "delta_sha256": DELTA_SHA256,
                "path": "nautilus_core/PATCH_REGISTER.md",
                "sha256": _sha256(register),
            },
            "upstream": {
                "commit": pristine_commit,
                "remote": pristine_remote,
                "tag": upstream_tag,
                "tree": pristine_tree,
            },
        },
        "schema_version": "nt-v4-fleet-lock/v1",
        "selected_strategy": {
            "config": {
                "class": "VisionDonchianV1C_NTConfig",
                "declared_config_path": "VisionDonchianV1C_NT:VisionDonchianV1C_NTConfig",
                "declared_strategy_path": "VisionDonchianV1C_NT:VisionDonchianV1C_NTStrategy",
                "path": "strategies/S1/S1_VisionDonchian_Binance/s1_vd_nt_config.yaml",
                "sha256": _sha256(config_path),
            },
            "executable": {
                "class": "VisionDonchianV1C_NTStrategy",
                "path": "strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py",
                "sha256": _sha256(executable_path),
            },
            "strategy_id": "S1",
            "variant": "V1C",
        },
        "sources": {
            "platform": {
                "commit": platform_commit,
                "development_overlay": {
                    "files": [
                        {
                            "path": "nautilus_core/PATCH_REGISTER.md",
                            "sha256": _sha256(register),
                        },
                        {
                            "path": "scripts/audit-nautilus-patches.py",
                            "sha256": _sha256(audit_script),
                        },
                    ],
                    "self_lock_path": "config/v4/fleet.lock.yaml",
                },
                "remote": platform_remote,
                "runtime_paths": [
                    "alembic",
                    "nautilus_core",
                    "nui",
                    "ops",
                    "postgres/init",
                    "runner",
                ],
                "tree": platform_tree,
            },
            "strategy": {
                "commit": strategy_commit,
                "remote": strategy_remote,
                "runtime_paths": [
                    "strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py",
                    "strategies/S1/S1_VisionDonchian_Binance/s1_vd_nt_config.yaml",
                    "strategies/run.py",
                    "strategies/shared",
                ],
                "tree": strategy_tree,
            },
        },
        "trust": {
            "lock_authorities": {
                "designated_deployer": {
                    "database_id": None,
                    "login": "not_configured",
                },
                "required_reviewer": {
                    "database_id": None,
                    "login": "not_configured",
                },
                "state": "not_configured",
            },
            "manifest_signer": {"identity": "not_configured", "state": "not_configured"},
            "oci_attestation_roots": {"state": "not_configured", "trusted_identities": []},
            "protected_refs": {
                "after_evidence": {
                    "path": "unavailable",
                    "sha256": "unavailable",
                },
                "repository_id": "unavailable",
                "state": "unverified",
            },
        },
    }
    lock = platform / "config/v4/fleet.lock.yaml"
    _canonical_write(lock, data)
    return FleetFixture(platform, strategy, pristine, lock, data)


def _run_check(
    fixture: FleetFixture,
    lock: Path | None = None,
    *,
    strategy_root: Path | None = None,
    require_release: bool = False,
) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        str(SCRIPT),
        "--check",
        "--lock",
        str(lock or fixture.lock),
        "--platform-root",
        str(fixture.platform),
        "--strategy-root",
        str(strategy_root or fixture.strategy),
        "--pristine-root",
        str(fixture.pristine),
    ]
    if require_release:
        command.append("--require-release")
    return subprocess.run(command, cwd=REPO, check=False, capture_output=True, text=True)


def _write_mutated_lock(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "fleet.lock.yaml"
    _canonical_write(path, data)
    return path


def _repin_platform_source(data: dict, platform: Path) -> None:
    data["sources"]["platform"]["commit"] = _git(platform, "rev-parse", "HEAD")
    data["sources"]["platform"]["tree"] = _git(platform, "rev-parse", "HEAD^{tree}")


def _make_release_eligible(data: dict) -> None:
    data["eligibility"] = {"blocking_reasons": [], "declared": "release_eligible"}
    data["images"][0] = {
        "attestation": {
            "predicate_type": "https://slsa.dev/provenance/v1",
            "signer_identity": RELEASE_SIGNER,
            "state": "verified",
        },
        "digest": f"sha256:{'1' * 64}",
        "name": "nt-v4-runner",
        "repository": "ghcr.io/example/nt-v4-runner",
        "sbom": {"sha256": "2" * 64, "state": "verified"},
    }
    data["trust"]["manifest_signer"] = {
        "identity": RELEASE_SIGNER,
        "state": "configured",
    }
    data["trust"]["oci_attestation_roots"] = {
        "state": "configured",
        "trusted_identities": [RELEASE_SIGNER],
    }


def _record_verified_github_governance(
    fixture: FleetFixture,
    data: dict,
) -> dict:
    deployer = {"database_id": 101, "login": "platform-deployer"}
    reviewer = {"database_id": 202, "login": "independent-reviewer"}
    repository_id = 303
    codeowners_path = ".github/CODEOWNERS"
    policy_path = ".github/governance/platform-policy.json"
    branch_path = ".github/governance/branch-ruleset.json"
    creation_path = ".github/governance/tag-creation-ruleset.json"
    immutable_path = ".github/governance/tag-immutability-ruleset.json"

    _write(
        fixture.platform,
        codeowners_path,
        "".join(
            f"{path} @{reviewer['login']}\n" for path in REQUIRED_CODEOWNER_PATHS
        ),
    )
    policy = {
        "actions": copy.deepcopy(APPROVED_ACTION_SETTINGS),
        "codeowners": {"required_reviewer_login": reviewer["login"]},
        "default_branch": "main",
        "governance_drill": {
            "claims": [
                "unauthorized_unverified_target_commit_creation_denied",
                "resolved_designated_user_created_ref_to_verified_target_commit",
                "recorded_temporary_ruleset_and_ref_removed",
            ],
            "modifies_permanent_rulesets": False,
            "ordered_steps": [
                {
                    "action": "resolve_designated_user",
                    "actor_id_source": "tag_creation_authority.actor_id",
                    "order": 1,
                },
                {
                    "action": "resolve_non_bypass_write_actor",
                    "actor_id_source": "independent_reviewer.actor_id",
                    "minimum_repository_permission": "write",
                    "must_differ_from_actor_id_source": (
                        "tag_creation_authority.actor_id"
                    ),
                    "order": 2,
                },
                {
                    "action": "record_exact_drill_ref",
                    "namespace": "refs/tags/governance-drill/*",
                    "order": 3,
                },
                {
                    "action": "materialize_temporary_ruleset_request",
                    "materialization_source": "temporary_ruleset_materialization",
                    "order": 4,
                },
                {
                    "action": "create_temporary_ruleset",
                    "order": 5,
                    "record_returned_ruleset_id": True,
                    "request_source": "materialized_temporary_ruleset_request",
                },
                {
                    "action": (
                        "attempt_unauthorized_unverified_target_commit_creation"
                    ),
                    "actor_id_source": "independent_reviewer.actor_id",
                    "expected": "denied",
                    "must_not_be_in_temporary_ruleset_bypass_actors": True,
                    "order": 6,
                    "required_repository_permission": "write",
                },
                {
                    "action": "create_authorized_ref_to_verified_target_commit",
                    "actor_id_source": "tag_creation_authority.actor_id",
                    "expected": "created",
                    "order": 7,
                },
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
            ],
            "ref_namespace": "refs/tags/governance-drill/*",
            "release_eligible": False,
            "release_tag_namespaces_excluded": [
                "refs/tags/v3.*",
                "refs/tags/v4.*",
            ],
            "release_workflow_triggered": False,
            "temporary_ruleset_materialization": {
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
            },
            "temporary_ruleset_template": {
                "bypass_actors": [
                    {
                        "actor_id": None,
                        "actor_type": "User",
                        "bypass_mode": "always",
                    }
                ],
                "conditions": {
                    "ref_name": {
                        "exclude": [],
                        "include": ["refs/tags/governance-drill/*"],
                    }
                },
                "enforcement": "active",
                "name": "Temporary governance drill tag controls",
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
            },
        },
        "independent_reviewer": {
            "actor_id": reviewer["database_id"],
            "actor_type": "User",
            "login": reviewer["login"],
            "minimum_repository_permission": "write",
            "state": "configured",
        },
        "immutable_releases": True,
        "merge_methods": copy.deepcopy(APPROVED_MERGE_SETTINGS),
        "release_environment": {
            "can_admins_bypass": False,
            "deployment_branch_policies": [{"name": "v3.*", "type": "tag"}],
            "deployment_branch_policy": {
                "custom_branch_policies": True,
                "protected_branches": False,
            },
            "prevent_self_review": True,
            "reviewer_login": reviewer["login"],
        },
        "repository": "example/platform-fixture",
        "schema_version": "nt-v4-github-governance/v1",
        "security_and_analysis": copy.deepcopy(APPROVED_SECURITY_SETTINGS),
        "tag_creation_authority": {
            "actor_id": deployer["database_id"],
            "actor_type": "User",
            "login": deployer["login"],
            "state": "configured",
        },
        "tag_signature_semantics": {
            "annotated_tag_object_signature": "not_verified",
            "governance_drill_proves": [
                "controlled_creation",
                "unsigned_target_commit_denial",
            ],
            "release_blocker": "annotated_tag_signature_not_verified",
            "required_signatures_rule_scope": "target_commit",
            "v3_prepare_ancestry_proof": "maintenance/v3",
        },
        "unresolved_fields": [],
        "visibility": "public",
    }
    _canonical_json_write(fixture.platform / policy_path, policy)

    branch = {
        "bypass_actors": [],
        "conditions": {
            "ref_name": {
                "exclude": [],
                "include": [
                    "refs/heads/main",
                    "refs/heads/maintenance/v3",
                    "refs/heads/release/v3.*",
                    "refs/heads/release/v4.*",
                ],
            }
        },
        "enforcement": "active",
        "name": "Protected development branches",
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "parameters": {
                    "allowed_merge_methods": ["merge"],
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": True,
                    "require_last_push_approval": True,
                    "required_approving_review_count": 1,
                    "required_review_thread_resolution": True,
                },
                "type": "pull_request",
            },
            {
                "parameters": {
                    "do_not_enforce_on_create": False,
                    "required_status_checks": copy.deepcopy(REQUIRED_CHECKS),
                    "strict_required_status_checks_policy": True,
                },
                "type": "required_status_checks",
            },
        ],
        "target": "branch",
    }
    creation = {
        "bypass_actors": [
            {
                "actor_id": deployer["database_id"],
                "actor_type": "User",
                "bypass_mode": "always",
            }
        ],
        "conditions": {
            "ref_name": {
                "exclude": [],
                "include": [
                    "refs/tags/v3.*",
                    "refs/tags/v4.*",
                ],
            }
        },
        "enforcement": "active",
        "name": "Release tag creation authority",
        "rules": [{"type": "creation"}],
        "target": "tag",
    }
    immutable = {
        "bypass_actors": [],
        "conditions": copy.deepcopy(creation["conditions"]),
        "enforcement": "active",
        "name": "Immutable release refs with verified target commits",
        "rules": [
            {"type": "deletion"},
            {
                "parameters": {"update_allows_fetch_and_merge": False},
                "type": "update",
            },
            {"type": "required_signatures"},
        ],
        "target": "tag",
    }
    for path, payload in (
        (branch_path, branch),
        (creation_path, creation),
        (immutable_path, immutable),
    ):
        _canonical_json_write(fixture.platform / path, payload)

    rulesets = [
        {
            "database_id": database_id,
            "path": path,
            "sha256": _sha256(fixture.platform / path),
        }
        for database_id, path in (
            (401, branch_path),
            (402, creation_path),
            (403, immutable_path),
        )
    ]
    evidence = {
        "codeowners": {
            "path": codeowners_path,
            "required_reviewer_login": reviewer["login"],
            "sha256": _sha256(fixture.platform / codeowners_path),
        },
        "identities": {
            "designated_deployer": copy.deepcopy(deployer),
            "required_reviewer": {
                **copy.deepcopy(reviewer),
                "effective_repository_permission": "write",
            },
        },
        "release_environment": {
            "can_admins_bypass": False,
            "deployment_branch_policies": [{"name": "v3.*", "type": "tag"}],
            "deployment_branch_policy": {
                "custom_branch_policies": True,
                "protected_branches": False,
            },
            "name": "release",
            "prevent_self_review": True,
            "reviewer": copy.deepcopy(reviewer),
        },
        "repository": {
            "database_id": repository_id,
            "default_branch": "main",
            "full_name": "example/platform-fixture",
            "visibility": "public",
        },
        "rulesets": rulesets,
        "schema_version": "nt-v4-github-governance-evidence/v1",
        "settings": {
            "actions": policy["actions"],
            "immutable_releases": True,
            "merge_methods": policy["merge_methods"],
            "policy_path": policy_path,
            "policy_sha256": _sha256(fixture.platform / policy_path),
            "security_and_analysis": policy["security_and_analysis"],
        },
    }
    _canonical_json_write(fixture.platform / GOVERNANCE_EVIDENCE_PATH, evidence)

    overlay = data["sources"]["platform"]["development_overlay"]["files"]
    for path in (
        codeowners_path,
        policy_path,
        branch_path,
        creation_path,
        immutable_path,
        GOVERNANCE_EVIDENCE_PATH,
    ):
        overlay.append({"path": path, "sha256": _sha256(fixture.platform / path)})
    overlay.sort(key=lambda record: record["path"])

    data["eligibility"] = {
        "blocking_reasons": [
            "annotated_tag_signature_not_verified",
            "oci_images_not_built",
            "oci_sbom_attestation_roots_not_configured",
            "release_manifest_signer_not_configured",
        ],
        "declared": "development_only",
    }
    data["trust"]["lock_authorities"] = {
        "designated_deployer": deployer,
        "required_reviewer": reviewer,
        "state": "configured",
    }
    data["trust"]["protected_refs"] = {
        "after_evidence": {
            "path": GOVERNANCE_EVIDENCE_PATH,
            "sha256": _sha256(fixture.platform / GOVERNANCE_EVIDENCE_PATH),
        },
        "repository_id": repository_id,
        "state": "verified",
    }
    return evidence


def _seal_platform_source_for_release(fixture: FleetFixture, data: dict) -> None:
    fixture.lock.unlink()
    _git(fixture.platform, "add", "-A")
    _git(fixture.platform, "commit", "-q", "-m", "fixture sealed release source")
    _repin_platform_source(data, fixture.platform)
    data["sources"]["platform"]["development_overlay"] = {
        "files": [],
        "self_lock_path": None,
    }


def _set_nested(data: dict, path: tuple[str | int, ...], value: object) -> None:
    target = data
    for component in path[:-1]:
        target = target[component]
    target[path[-1]] = value


def _repin_governance_evidence(fixture: FleetFixture, data: dict) -> None:
    digest = _sha256(fixture.platform / GOVERNANCE_EVIDENCE_PATH)
    data["trust"]["protected_refs"]["after_evidence"]["sha256"] = digest
    overlay = data["sources"]["platform"]["development_overlay"]["files"]
    record = next(
        item for item in overlay if item["path"] == GOVERNANCE_EVIDENCE_PATH
    )
    record["sha256"] = digest


def _repin_governance_artifact(
    fixture: FleetFixture,
    data: dict,
    evidence: dict,
    path: str,
) -> None:
    digest = _sha256(fixture.platform / path)
    overlay = data["sources"]["platform"]["development_overlay"]["files"]
    next(item for item in overlay if item["path"] == path)["sha256"] = digest
    if path == evidence["settings"]["policy_path"]:
        evidence["settings"]["policy_sha256"] = digest
    elif path == evidence["codeowners"]["path"]:
        evidence["codeowners"]["sha256"] = digest
    else:
        next(item for item in evidence["rulesets"] if item["path"] == path)[
            "sha256"
        ] = digest
    _canonical_json_write(
        fixture.platform / GOVERNANCE_EVIDENCE_PATH,
        evidence,
    )
    _repin_governance_evidence(fixture, data)


def _load_verifier_module():
    spec = importlib.util.spec_from_file_location("verify_v4_source_lock", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_checked_repository_artifact_contract_is_ci_portable() -> None:
    verifier = _load_verifier_module()

    summary = verifier.verify_checked_repository_artifacts(REAL_LOCK, REPO)

    assert re.fullmatch(r"[0-9a-f]{64}", summary.canonical_sha256)
    assert summary.patch_delta_sha256 == REAL_DELTA_SHA256
    assert summary.patch_counts == {
        "fork-only": 6,
        "modified": 34,
        "upstream-only/pruned": 93,
    }
    assert summary.patch_total == 133


def test_real_lock_binds_verified_github_governance_after_evidence() -> None:
    lock = yaml.safe_load(REAL_LOCK.read_text(encoding="utf-8"))

    assert lock["eligibility"]["blocking_reasons"] == [
        "annotated_tag_signature_not_verified",
        "oci_images_not_built",
        "oci_sbom_attestation_roots_not_configured",
        "release_manifest_signer_not_configured",
    ]
    assert lock["trust"]["lock_authorities"] == {
        "designated_deployer": {
            "database_id": 212898828,
            "login": "neelmusic11",
        },
        "required_reviewer": {
            "database_id": 360517431,
            "login": "msaineelesh",
        },
        "state": "configured",
    }
    assert lock["trust"]["protected_refs"] == {
        "after_evidence": {
            "path": GOVERNANCE_EVIDENCE_PATH,
            "sha256": _sha256(REPO / GOVERNANCE_EVIDENCE_PATH),
        },
        "repository_id": 1220550993,
        "state": "verified",
    }
    assert (REPO / GOVERNANCE_EVIDENCE_PATH).exists()


def test_hermetic_development_check_passes_and_reports_release_ineligible(
    fleet_fixture: FleetFixture,
) -> None:
    result = _run_check(fleet_fixture)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DEVELOPMENT_CHECK_OK" in result.stdout
    assert "release_eligible=false" in result.stdout
    assert "images=not_built" in result.stdout


def test_committed_declared_platform_evidence_overlay_passes(
    fleet_fixture: FleetFixture,
) -> None:
    _git(fleet_fixture.platform, "add", "-A")
    _git(fleet_fixture.platform, "commit", "-q", "-m", "fixture evidence overlay")

    result = _run_check(fleet_fixture)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "DEVELOPMENT_CHECK_OK" in result.stdout


def test_release_check_fails_closed(fleet_fixture: FleetFixture) -> None:
    result = _run_check(fleet_fixture, require_release=True)
    assert result.returncode == 6
    assert "FAIL[6] image/SBOM/attestation" in result.stdout


def test_verified_github_governance_remains_development_only(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    _record_verified_github_governance(fleet_fixture, data)

    development = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))
    release = _run_check(
        fleet_fixture,
        _write_mutated_lock(tmp_path, data),
        require_release=True,
    )

    assert development.returncode == 0, development.stdout + development.stderr
    assert "release_eligible=false" in development.stdout
    assert release.returncode == 6
    assert "FAIL[6] image/SBOM/attestation" in release.stdout


def test_github_governance_rejects_reviewer_placeholder(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    _record_verified_github_governance(fleet_fixture, data)
    data["trust"]["lock_authorities"]["required_reviewer"] = {
        "database_id": 202,
        "login": "REQUIRED_INDEPENDENT_REVIEWER_LOGIN",
    }

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=lock_authority_unverified" in result.stdout


def test_github_governance_rejects_arbitrary_after_evidence_digest(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    _record_verified_github_governance(fleet_fixture, data)
    data["trust"]["protected_refs"]["after_evidence"]["sha256"] = "f" * 64

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


@pytest.mark.parametrize(
    "mutation",
    [
        ("repository", "full_name", "example/attacker-controlled"),
        ("identities", "required_reviewer", "database_id", 999),
        ("rulesets", 0, "sha256", "e" * 64),
    ],
)
def test_github_governance_rejects_semantic_after_evidence_tampering(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    mutation: tuple[str | int, ...],
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    *path, value = mutation
    _set_nested(evidence, tuple(path), value)
    _canonical_json_write(
        fleet_fixture.platform / GOVERNANCE_EVIDENCE_PATH,
        evidence,
    )
    _repin_governance_evidence(fleet_fixture, data)

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


@pytest.mark.parametrize(
    ("section", "path", "value"),
    [
        ("actions", ("allowed_actions",), "all"),
        ("actions", ("default_workflow_permissions",), "write"),
        ("actions", ("github_owned_allowed",), True),
        ("actions", ("patterns_allowed",), ["actions/*"]),
        ("actions", ("sha_pinning_required",), False),
        ("actions", ("verified_allowed",), True),
        ("actions", ("workflows_can_approve_pull_requests",), True),
        ("merge_methods", ("allow_rebase_merge",), True),
        ("merge_methods", ("allow_squash_merge",), True),
        ("merge_methods", ("delete_branch_on_merge",), False),
        ("security_and_analysis", ("secret_scanning",), "disabled"),
        (
            "security_and_analysis",
            ("secret_scanning_push_protection",),
            "disabled",
        ),
    ],
)
def test_github_governance_rejects_policy_and_evidence_weakened_together(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    section: str,
    path: tuple[str | int, ...],
    value: object,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    policy_path = evidence["settings"]["policy_path"]
    policy = json.loads((fleet_fixture.platform / policy_path).read_text())
    _set_nested(policy[section], path, value)
    evidence["settings"][section] = copy.deepcopy(policy[section])
    _canonical_json_write(fleet_fixture.platform / policy_path, policy)
    _repin_governance_artifact(
        fleet_fixture,
        data,
        evidence,
        policy_path,
    )

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


def test_github_governance_rejects_admin_release_bypass_even_when_resealed(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    policy_path = evidence["settings"]["policy_path"]
    policy = json.loads((fleet_fixture.platform / policy_path).read_text())
    policy["release_environment"]["can_admins_bypass"] = True
    evidence["release_environment"]["can_admins_bypass"] = True
    _canonical_json_write(fleet_fixture.platform / policy_path, policy)
    _repin_governance_artifact(
        fleet_fixture,
        data,
        evidence,
        policy_path,
    )

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("ordered_steps", 5, "expected"), "allowed"),
        (
            (
                "temporary_ruleset_template",
                "conditions",
                "ref_name",
                "include",
            ),
            ["refs/tags/v3.*"],
        ),
        (("ordered_steps", 9, "expected_ref_absent"), False),
    ],
)
def test_github_governance_rejects_weakened_temporary_drill_contract(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    path: tuple[str | int, ...],
    value: object,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    policy_path = evidence["settings"]["policy_path"]
    policy = json.loads((fleet_fixture.platform / policy_path).read_text())
    _set_nested(policy["governance_drill"], path, value)
    _canonical_json_write(fleet_fixture.platform / policy_path, policy)
    _repin_governance_artifact(
        fleet_fixture,
        data,
        evidence,
        policy_path,
    )

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("rules", 2, "parameters", "allowed_merge_methods"), ["merge", "squash"]),
        (("rules", 2, "parameters", "dismiss_stale_reviews_on_push"), False),
        (("rules", 2, "parameters", "require_code_owner_review"), False),
        (("rules", 2, "parameters", "require_last_push_approval"), False),
        (("rules", 2, "parameters", "required_approving_review_count"), 0),
        (("rules", 2, "parameters", "required_review_thread_resolution"), False),
        (("rules", 3, "parameters", "do_not_enforce_on_create"), True),
        (("rules", 3, "parameters", "required_status_checks"), REQUIRED_CHECKS[:-1]),
        (
            (
                "rules",
                3,
                "parameters",
                "required_status_checks",
                0,
                "integration_id",
            ),
            999,
        ),
        (("rules", 3, "parameters", "strict_required_status_checks_policy"), False),
    ],
)
def test_github_governance_rejects_branch_ruleset_weakening(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    path: tuple[str | int, ...],
    value: object,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    branch_path = ".github/governance/branch-ruleset.json"
    branch = json.loads((fleet_fixture.platform / branch_path).read_text())
    _set_nested(branch, path, value)
    _canonical_json_write(fleet_fixture.platform / branch_path, branch)
    _repin_governance_artifact(
        fleet_fixture,
        data,
        evidence,
        branch_path,
    )

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


@pytest.mark.parametrize(
    "ruleset_path",
    [
        ".github/governance/tag-creation-ruleset.json",
        ".github/governance/tag-immutability-ruleset.json",
    ],
)
def test_github_governance_rejects_non_release_permanent_tag_scope(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    ruleset_path: str,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    ruleset = json.loads((fleet_fixture.platform / ruleset_path).read_text())
    ruleset["conditions"]["ref_name"]["include"] = [
        "refs/tags/governance-drill/*",
        "refs/tags/v3.*",
    ]
    _canonical_json_write(fleet_fixture.platform / ruleset_path, ruleset)
    _repin_governance_artifact(
        fleet_fixture,
        data,
        evidence,
        ruleset_path,
    )

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


def test_github_governance_rejects_missing_required_codeowners_path(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    codeowners_path = evidence["codeowners"]["path"]
    lines = (fleet_fixture.platform / codeowners_path).read_text().splitlines()
    (fleet_fixture.platform / codeowners_path).write_text(
        "\n".join(lines[:-1]) + "\n",
        encoding="utf-8",
    )
    _repin_governance_artifact(
        fleet_fixture,
        data,
        evidence,
        codeowners_path,
    )

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


def test_github_governance_rejects_reviewer_without_effective_write_permission(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    evidence["identities"]["required_reviewer"][
        "effective_repository_permission"
    ] = "read"
    _canonical_json_write(
        fleet_fixture.platform / GOVERNANCE_EVIDENCE_PATH,
        evidence,
    )
    _repin_governance_evidence(fleet_fixture, data)

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


@pytest.mark.parametrize("identity_name", ["designated_deployer", "required_reviewer"])
def test_configured_github_governance_rejects_unresolved_actor_ids(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    identity_name: str,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    _record_verified_github_governance(fleet_fixture, data)
    data["trust"]["lock_authorities"][identity_name]["database_id"] = None

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=lock_authority_unverified" in result.stdout


def test_github_governance_rejects_noncanonical_after_evidence_bytes(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    evidence = _record_verified_github_governance(fleet_fixture, data)
    (fleet_fixture.platform / GOVERNANCE_EVIDENCE_PATH).write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    _repin_governance_evidence(fleet_fixture, data)

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6
    assert "reason=github_governance_evidence_invalid" in result.stdout


def test_annotated_tag_trust_blocker_prevents_release_eligibility(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    _record_verified_github_governance(fleet_fixture, data)
    _seal_platform_source_for_release(fleet_fixture, data)
    _make_release_eligible(data)

    result = _run_check(
        fleet_fixture,
        _write_mutated_lock(tmp_path, data),
        require_release=True,
    )

    assert result.returncode == 6, result.stdout + result.stderr
    assert "reason=annotated_tag_signature_unverified" in result.stdout
    assert "release_eligible=true" not in result.stdout


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("images", 0, "digest"), "latest"),
        (("images", 0, "sbom", "sha256"), "2" * 63),
        (("images", 0, "sbom", "state"), "pending"),
        (("images", 0, "attestation", "predicate_type"), "not_configured"),
        (
            ("images", 0, "attestation", "signer_identity"),
            "untrusted-signer@example.invalid",
        ),
        (("images", 0, "attestation", "state"), "pending"),
    ],
)
def test_release_image_evidence_tampering_has_stable_exit_6(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    path: tuple[str | int, ...],
    value: object,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    _record_verified_github_governance(fleet_fixture, data)
    _seal_platform_source_for_release(fleet_fixture, data)
    _make_release_eligible(data)
    _set_nested(data, path, value)

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6, result.stdout + result.stderr
    assert "FAIL[6] image/SBOM/attestation" in result.stdout


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("eligibility", "blocking_reasons"), ["protected_refs_not_verified"]),
        (
            (
                "trust",
                "lock_authorities",
                "designated_deployer",
                "database_id",
            ),
            202,
        ),
        (
            ("trust", "lock_authorities", "required_reviewer", "login"),
            "not_configured",
        ),
        (("trust", "lock_authorities", "state"), "pending"),
        (("trust", "manifest_signer", "identity"), "not_configured"),
        (("trust", "manifest_signer", "state"), "pending"),
        (("trust", "oci_attestation_roots", "state"), "pending"),
        (("trust", "oci_attestation_roots", "trusted_identities"), []),
        (
            ("trust", "protected_refs", "after_evidence", "sha256"),
            "unavailable",
        ),
        (("trust", "protected_refs", "repository_id"), 999),
        (("trust", "protected_refs", "state"), "unverified"),
    ],
)
def test_release_trust_evidence_tampering_has_stable_exit_6(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    path: tuple[str | int, ...],
    value: object,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    _record_verified_github_governance(fleet_fixture, data)
    _seal_platform_source_for_release(fleet_fixture, data)
    _make_release_eligible(data)
    _set_nested(data, path, value)

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 6, result.stdout + result.stderr
    assert "FAIL[6] image/SBOM/attestation" in result.stdout


@pytest.mark.parametrize(
    "suffix",
    ["\nschema_version: duplicate\n", "\nalias_probe: &probe [value]\nalias_copy: *probe\n"],
)
def test_schema_rejects_duplicates_and_aliases(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    suffix: str,
) -> None:
    path = tmp_path / "malformed.yaml"
    path.write_text(fleet_fixture.lock.read_text(encoding="utf-8") + suffix, encoding="utf-8")
    result = _run_check(fleet_fixture, path)
    assert result.returncode == 2
    assert "FAIL[2] schema/canonicalization" in result.stdout


def test_schema_rejects_noncanonical_yaml_order(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    path = tmp_path / "noncanonical.yaml"
    path.write_text(
        yaml.safe_dump(dict(reversed(list(fleet_fixture.data.items()))), sort_keys=False),
        encoding="utf-8",
    )
    result = _run_check(fleet_fixture, path)
    assert result.returncode == 2


def test_schema_rejects_invalid_remote_port(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    data["sources"]["platform"]["remote"] = (
        "https://github.com:notaport/example/platform-fixture"
    )

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 2
    assert "FAIL[2] schema/canonicalization" in result.stdout


@pytest.mark.parametrize(
    "mutator",
    [
        lambda lock: lock["sources"]["platform"].__setitem__(
            "remote", "https://github.com/example/not-platform"
        ),
        lambda lock: lock["sources"]["platform"].__setitem__("commit", "0" * 40),
        lambda lock: lock["sources"]["strategy"].__setitem__("tree", "1" * 40),
        lambda lock: lock["selected_strategy"].__setitem__("variant", "V1.2"),
        lambda lock: lock["selected_strategy"]["executable"].__setitem__("sha256", "2" * 64),
    ],
)
def test_source_tampering_has_stable_exit_3(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    mutator,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    mutator(data)
    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))
    assert result.returncode == 3, result.stdout + result.stderr
    assert "FAIL[3] source/remote/dirt" in result.stdout


def test_runtime_dirt_has_stable_exit_3(fleet_fixture: FleetFixture) -> None:
    _write(fleet_fixture.platform, "runner/runtime.py", "VALUE = 2\n")
    result = _run_check(fleet_fixture)
    assert result.returncode == 3
    assert "reason=runtime_dirt" in result.stdout


@pytest.mark.parametrize("committed", [False, True])
def test_runtime_rename_outside_runtime_has_stable_exit_3(
    fleet_fixture: FleetFixture,
    committed: bool,
) -> None:
    destination = fleet_fixture.platform / "docs/runtime.py"
    destination.parent.mkdir(parents=True)
    (fleet_fixture.platform / "runner/runtime.py").rename(destination)
    _git(fleet_fixture.platform, "add", "-A")
    if committed:
        _git(fleet_fixture.platform, "commit", "-q", "-m", "fixture runtime rename")

    result = _run_check(fleet_fixture)

    assert result.returncode == 3
    assert "reason=runtime_dirt" in result.stdout


def test_actual_remote_with_port_has_stable_exit_3(
    fleet_fixture: FleetFixture,
) -> None:
    _git(
        fleet_fixture.platform,
        "remote",
        "set-url",
        "origin",
        "https://github.com:8443/example/platform-fixture",
    )

    result = _run_check(fleet_fixture)

    assert result.returncode == 3
    assert "reason=remote_mismatch" in result.stdout


def test_committed_runtime_overlay_has_stable_exit_3(
    fleet_fixture: FleetFixture,
) -> None:
    _write(fleet_fixture.platform, "runner/runtime.py", "VALUE = 2\n")
    _git(fleet_fixture.platform, "add", "-A")
    _git(fleet_fixture.platform, "commit", "-q", "-m", "fixture runtime tamper")

    result = _run_check(fleet_fixture)

    assert result.returncode == 3
    assert "reason=runtime_dirt" in result.stdout


def test_declared_platform_overlay_content_tamper_has_stable_exit_3(
    fleet_fixture: FleetFixture,
) -> None:
    _write(
        fleet_fixture.platform,
        "scripts/audit-nautilus-patches.py",
        "print('tampered declared overlay')\n",
    )

    result = _run_check(fleet_fixture)

    assert result.returncode == 3
    assert "FAIL[3] source/remote/dirt" in result.stdout


@pytest.mark.parametrize("committed", [False, True])
def test_undeclared_platform_overlay_outside_runtime_has_stable_exit_3(
    fleet_fixture: FleetFixture,
    committed: bool,
) -> None:
    _write(fleet_fixture.platform, "services/unreviewed.py", "VALUE = 1\n")
    if committed:
        _git(fleet_fixture.platform, "add", "services/unreviewed.py")
        _git(fleet_fixture.platform, "commit", "-q", "-m", "fixture undeclared overlay")

    result = _run_check(fleet_fixture)

    assert result.returncode == 3
    assert "reason=runtime_dirt" in result.stdout


def test_ignored_runtime_artifact_has_stable_exit_3(
    fleet_fixture: FleetFixture,
) -> None:
    _write(
        fleet_fixture.platform,
        "nui/manager/__pycache__/runtime.cpython-312.pyc",
        "ignored bytecode fixture\n",
    )

    result = _run_check(fleet_fixture)

    assert result.returncode == 3
    assert "reason=runtime_dirt" in result.stdout


def test_ignored_nonruntime_artifact_does_not_expand_overlay(
    fleet_fixture: FleetFixture,
) -> None:
    _write(
        fleet_fixture.platform,
        "deploy/v4/env/local.ignored",
        "ignored non-runtime fixture\n",
    )

    result = _run_check(fleet_fixture)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("committed", [False, True])
def test_postgres_init_tamper_has_stable_exit_3(
    fleet_fixture: FleetFixture,
    committed: bool,
) -> None:
    _write(
        fleet_fixture.platform,
        "postgres/init/00_fixture.sql",
        "CREATE TABLE tampered (id int);\n",
    )
    if committed:
        _git(fleet_fixture.platform, "add", "-A")
        _git(fleet_fixture.platform, "commit", "-q", "-m", "fixture init tamper")

    result = _run_check(fleet_fixture)

    assert result.returncode == 3
    assert "reason=runtime_dirt" in result.stdout


def test_runtime_dirt_filter_excludes_registered_evidence() -> None:
    verifier = _load_verifier_module()
    assert verifier.runtime_dirt_paths(
        {"nui/app.py", "nautilus_core/PATCH_REGISTER.md", "docs/notes.md"},
        runtime_paths=["nui", "nautilus_core"],
        evidence_paths=["nautilus_core/PATCH_REGISTER.md"],
    ) == ["nui/app.py"]


def test_postgres_init_traversal_error_has_stable_exit_7(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verifier = _load_verifier_module()
    (tmp_path / "postgres/init").mkdir(parents=True)

    def failing_walk(*_args, onerror=None, **_kwargs):
        if onerror is not None:
            onerror(PermissionError("fixture traversal denied"))
        return iter(())

    monkeypatch.setattr(verifier.os, "walk", failing_walk)

    with pytest.raises(verifier.CheckFailure) as failure:
        verifier._discover_regular_files(tmp_path, "postgres/init")

    assert failure.value.exit_code == 7
    assert failure.value.reason == "material_inventory_unavailable"


def test_core_patch_tampering_has_stable_exit_4(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    data["nautilus_core"]["patch_register"]["sha256"] = "3" * 64
    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))
    assert result.returncode == 4
    assert "FAIL[4] core patch" in result.stdout


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("tag", "v9.9.9-missing"),
        ("commit", "0" * 40),
        ("tree", "1" * 40),
    ],
)
def test_pristine_identity_tampering_has_stable_exit_4(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    field: str,
    value: str,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    data["nautilus_core"]["upstream"][field] = value

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 4, result.stdout + result.stderr
    assert "reason=pristine_identity_mismatch" in result.stdout


@pytest.mark.parametrize(
    "section",
    ["configurations", "lockfiles", "migrations", "postgres_init"],
)
def test_material_tampering_has_stable_exit_5(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    section: str,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    if section in {"migrations", "postgres_init"}:
        data["materials"][section]["files"][0]["sha256"] = "4" * 64
    else:
        data["materials"][section][0]["sha256"] = "4" * 64
    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))
    assert result.returncode == 5
    assert "FAIL[5] config/migration" in result.stdout


@pytest.mark.parametrize("operation", ["changed", "added", "deleted", "symlink"])
def test_postgres_init_inventory_drift_has_stable_exit_5(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
    operation: str,
) -> None:
    init_root = fleet_fixture.platform / "postgres/init"
    if operation == "changed":
        _write(
            fleet_fixture.platform,
            "postgres/init/00_fixture.sql",
            "CREATE TABLE changed (id int);\n",
        )
    elif operation == "added":
        _write(fleet_fixture.platform, "postgres/init/99_added.sql", "SELECT 99;\n")
    elif operation == "deleted":
        (init_root / "01_grants.sql").unlink()
    else:
        (init_root / "99_link.sql").symlink_to("00_fixture.sql")
    _git(fleet_fixture.platform, "add", "-A")
    _git(fleet_fixture.platform, "commit", "-q", "-m", f"fixture init {operation}")

    data = copy.deepcopy(fleet_fixture.data)
    _repin_platform_source(data, fleet_fixture.platform)
    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 5, result.stdout + result.stderr
    assert "FAIL[5] config/migration" in result.stdout


def test_migration_head_tampering_has_stable_exit_5(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    data["materials"]["migrations"]["head"] = "not_the_head"
    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))
    assert result.returncode == 5


def test_migration_compatibility_tampering_has_stable_exit_5(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    data["materials"]["migrations"]["compatibility"]["postgres_init_file_count"] += 1

    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))

    assert result.returncode == 5
    assert "reason=migration_compatibility_mismatch" in result.stdout


def test_image_tampering_has_stable_exit_6(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    data = copy.deepcopy(fleet_fixture.data)
    data["images"][0]["digest"] = "latest"
    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))
    assert result.returncode == 6
    assert "FAIL[6] image/SBOM/attestation" in result.stdout


def test_missing_evidence_has_stable_exit_7(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    result = _run_check(fleet_fixture, strategy_root=tmp_path / "missing")
    assert result.returncode == 7
    assert "FAIL[7] unavailable I/O/evidence" in result.stdout


def test_diagnostics_do_not_echo_untrusted_values(
    tmp_path: Path,
    fleet_fixture: FleetFixture,
) -> None:
    marker = "DO_NOT_PRINT_THIS_SECRET_VALUE"
    data = copy.deepcopy(fleet_fixture.data)
    data["unexpected_secret"] = marker
    result = _run_check(fleet_fixture, _write_mutated_lock(tmp_path, data))
    assert result.returncode == 2
    assert marker not in result.stdout
    assert marker not in result.stderr
