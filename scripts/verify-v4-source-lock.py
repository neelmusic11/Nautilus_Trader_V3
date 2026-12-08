#!/usr/bin/env python3
"""Verify the deterministic NT V4 development fleet source lock."""

from __future__ import annotations

import argparse
import ast
import base64
import errno
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

try:
    import yaml
except ImportError:  # pragma: no cover - handled as unavailable evidence in main
    yaml = None


EXIT_LABELS = {
    2: "schema/canonicalization",
    3: "source/remote/dirt",
    4: "core patch",
    5: "config/migration",
    6: "image/SBOM/attestation",
    7: "unavailable I/O/evidence",
}
SHA40 = re.compile(r"[0-9a-f]{40}\Z")
SHA64 = re.compile(r"[0-9a-f]{64}\Z")
IMMUTABLE_SHA256 = re.compile(r"sha256:[0-9a-f]{64}\Z")
AUTHORITY_PLAN_SHA256 = (
    "af71207ae647c598447723f9329092dd16350ba19d934cd4949dd92c08098c35"
)
SELECTED_VARIANT = "V1C"
SELECTED_STRATEGY_ID = "S1"
SELECTED_EXECUTABLE_PATH = (
    "strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py"
)
SELECTED_EXECUTABLE_CLASS = "VisionDonchianV1C_NTStrategy"
SELECTED_CONFIG_CLASS = "VisionDonchianV1C_NTConfig"
SELECTED_CONFIG_PATH = "strategies/S1/S1_VisionDonchian_Binance/s1_vd_nt_config.yaml"
SELECTED_DECLARED_STRATEGY = "VisionDonchianV1C_NT:VisionDonchianV1C_NTStrategy"
SELECTED_DECLARED_CONFIG = "VisionDonchianV1C_NT:VisionDonchianV1C_NTConfig"
EXPECTED_CONFIGURATION_PATHS = {
    "deploy/v4/compose.dev.yml",
    "deploy/v4/env/validation.env",
}
POSTGRES_INIT_ROOT = "postgres/init"
CHECKED_LOCK_PATH = "config/v4/fleet.lock.yaml"
CHECKED_PLAN_PATH = "docs/NT_V4_V3_MODERNISATION_PLAN.md"
RUNNING_VERIFIER_PATH = "scripts/verify-v4-source-lock.py"
try:
    _RUNNING_VERIFIER_BODY = Path(__file__).read_bytes()
except OSError:  # pragma: no cover - startup evidence failure is handled in main
    _RUNNING_VERIFIER_BODY = b""
GOVERNANCE_EVIDENCE_SCHEMA = "nt-v4-github-governance-evidence/v1"
GOVERNANCE_POLICY_SCHEMA = "nt-v4-github-governance/v1"
GOVERNANCE_POLICY_PATH = ".github/governance/platform-policy.json"
GOVERNANCE_RULESET_PATHS = {
    ".github/governance/branch-ruleset.json",
    ".github/governance/tag-creation-ruleset.json",
    ".github/governance/tag-immutability-ruleset.json",
}
GOVERNANCE_CODEOWNERS_PATH = ".github/CODEOWNERS"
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
REQUIRED_BRANCH_REFS = {
    "refs/heads/main",
    "refs/heads/maintenance/v3",
    "refs/heads/release/v3.*",
    "refs/heads/release/v4.*",
}
REQUIRED_STATUS_CHECKS = {
    ("Accounting release contract", 15368),
    ("Classify baseline v2 CI route", 15368),
    ("Lint scripts + compose", 15368),
    ("Migration test suite", 15368),
}
REQUIRED_PULL_REQUEST_PARAMETERS = {
    "allowed_merge_methods": ["merge"],
    "dismiss_stale_reviews_on_push": True,
    "require_code_owner_review": True,
    "require_last_push_approval": True,
    "required_approving_review_count": 1,
    "required_review_thread_resolution": True,
}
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
APPROVED_GOVERNANCE_DRILL = {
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
            "must_differ_from_actor_id_source": "tag_creation_authority.actor_id",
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
            "action": "attempt_unauthorized_unverified_target_commit_creation",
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
    "release_tag_namespaces_excluded": ["refs/tags/v3.*", "refs/tags/v4.*"],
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
}
UPSTREAM_TAG = "v1.224.0"
UPSTREAM_REMOTE = "https://github.com/nautechsystems/nautilus_trader"
UPSTREAM_COMMIT = "076fe374f769ab65654aa5d472f8970ae47607eb"
UPSTREAM_TREE = "1f7e1a83399beb74206eaede1d1baaf1d7874e98"
PRODUCTION_DELTA_SHA256 = (
    "636d709426c5ac4ea13ff05e58ab046f22f297c290f5add0b5760469516890e1"
)
PRODUCTION_PATCH_COUNTS = {
    "fork-only": 6,
    "modified": 34,
    "upstream-only/pruned": 93,
}
PATCH_REGISTER_TABLE_HEADER = (
    "| Path | Status | Pristine mode | Pristine SHA-256 | Fork mode | "
    "Fork SHA-256 | Owner | Purpose | Tests | Disposition |"
)
PATCH_REGISTER_TABLE_SEPARATOR = "|---|---|---:|---|---:|---|---|---|---|---|"
REAL_ENGINE_PARITY_STATUSES = {
    "failed",
    "missing",
    "pending",
    "reviewed_complete",
}
STORAGE_PROFILE_SCHEMA_VERSION = "nt-v4-storage-observation-profile/v1"
STORAGE_PROFILE_ID = re.compile(r"[a-z0-9][a-z0-9._-]*\Z")
STORAGE_TRACKED_COPY_ORIGINAL_KINDS = {"git_common_dir"}
MAX_JSON_INTEGER = (1 << 53) - 1


@dataclass
class CheckFailure(Exception):
    exit_code: int
    reason: str


@dataclass(frozen=True)
class PatchRegisterSummary:
    delta_sha256: str
    counts: dict[str, int]
    total: int


@dataclass(frozen=True)
class CheckedArtifactSummary:
    canonical_sha256: str
    patch_delta_sha256: str
    patch_counts: dict[str, int]
    patch_total: int
    validation_target_count: int


@dataclass(frozen=True)
class VerifiedFile:
    relative_path: str
    body: bytes
    sha256: str


def _fail(exit_code: int, reason: str) -> None:
    raise CheckFailure(exit_code, reason)


def _expect_mapping(value: Any, keys: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        _fail(2, "schema_shape")
    return value


def _expect_list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        _fail(2, "schema_shape")
    return value


def _expect_string(value: Any, *, nonempty: bool = True) -> str:
    if not isinstance(value, str) or (nonempty and not value):
        _fail(2, "schema_type")
    return value


def _expect_positive_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        _fail(2, "schema_type")
    return value


def _expect_nonnegative_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        _fail(2, "schema_type")
    return value


def _expect_bool(value: Any) -> bool:
    if type(value) is not bool:
        _fail(2, "schema_type")
    return value


def _expect_sha40(value: Any) -> str:
    value = _expect_string(value)
    if SHA40.fullmatch(value) is None:
        _fail(2, "schema_sha")
    return value


def _expect_sha64(value: Any) -> str:
    value = _expect_string(value)
    if SHA64.fullmatch(value) is None:
        _fail(2, "schema_sha")
    return value


def _expect_sorted_unique_strings(value: Any) -> list[str]:
    values = _expect_list(value)
    if not all(isinstance(item, str) and item for item in values):
        _fail(2, "schema_type")
    if values != sorted(set(values)):
        _fail(2, "schema_canonical_list")
    return values


def _validate_json_value(value: Any) -> None:
    if value is None or type(value) in {bool, int, float, str}:
        if isinstance(value, float) and not (float("-inf") < value < float("inf")):
            _fail(2, "schema_type")
        return
    if type(value) is list:
        for item in value:
            _validate_json_value(item)
        return
    if type(value) is dict:
        keys = list(value)
        if not all(type(key) is str and key for key in keys) or keys != sorted(
            set(keys)
        ):
            _fail(2, "schema_canonical_list")
        for item in value.values():
            _validate_json_value(item)
        return
    _fail(2, "schema_type")


def normalize_remote(value: str) -> str:
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        _fail(2, "schema_remote")
    if (
        parsed.scheme != "https"
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
    ):
        _fail(2, "schema_remote")
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if not path.startswith("/") or path.count("/") != 2:
        _fail(2, "schema_remote")
    normalized = f"https://{parsed.hostname.lower()}{path}"
    if value != normalized:
        _fail(2, "noncanonical_remote")
    return normalized


def _require_unicode_scalar_string(value: str) -> str:
    for character in value:
        if 0xD800 <= ord(character) <= 0xDFFF:
            _fail(2, "noncanonical_unicode")
    if unicodedata.normalize("NFC", value) != value:
        _fail(2, "noncanonical_unicode")
    return value


def _utf16_sort_key(value: str) -> bytes:
    return value.encode("utf-16-be")


def _validate_json_subset(value: Any) -> Any:
    if value is None or type(value) is bool:
        return value
    if type(value) is str:
        return _require_unicode_scalar_string(value)
    if type(value) is int:
        if abs(value) > MAX_JSON_INTEGER:
            _fail(2, "noncanonical_number")
        return value
    if type(value) is float:
        _fail(2, "noncanonical_number")
    if type(value) in (dict, MappingProxyType):
        items = tuple(value.items())
        for key, _ in items:
            if type(key) is not str:
                _fail(2, "non_string_key")
            _require_unicode_scalar_string(key)
        return {
            key: _validate_json_subset(item)
            for key, item in sorted(
                items,
                key=lambda pair: _utf16_sort_key(pair[0]),
            )
        }
    if type(value) in (list, tuple):
        return [_validate_json_subset(item) for item in value]
    _fail(2, "schema_type")


def rfc8785_canonical_json(value: Any) -> bytes:
    normalized = _validate_json_subset(value)
    return json.dumps(
        normalized,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def canonical_yaml_bytes(value: Any) -> bytes:
    if yaml is None:
        _fail(7, "yaml_parser_unavailable")
    return yaml.safe_dump(
        value,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=True,
        width=4096,
    ).encode("utf-8")


if yaml is not None:

    class _UniqueKeyLoader(yaml.SafeLoader):
        pass

    def _construct_unique_mapping(loader, node, deep=False):
        if not isinstance(node, yaml.nodes.MappingNode):
            raise yaml.constructor.ConstructorError(
                None, None, "mapping required", node.start_mark
            )
        mapping = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=deep)
            try:
                duplicate = key in mapping
            except TypeError as exc:
                raise yaml.constructor.ConstructorError(
                    None,
                    None,
                    "unhashable key",
                    key_node.start_mark,
                ) from exc
            if duplicate:
                raise yaml.constructor.ConstructorError(
                    None,
                    None,
                    "duplicate key",
                    key_node.start_mark,
                )
            mapping[key] = loader.construct_object(value_node, deep=deep)
        return mapping

    _UniqueKeyLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
        _construct_unique_mapping,
    )


def _parse_checked_yaml(raw: bytes) -> tuple[dict[str, Any], str]:
    if yaml is None:
        _fail(7, "yaml_parser_unavailable")
    if len(raw) > 1024 * 1024 or raw.startswith(b"\xef\xbb\xbf"):
        _fail(2, "schema_encoding")
    try:
        text = raw.decode("utf-8")
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.events.AliasEvent) or getattr(
                event, "anchor", None
            ):
                _fail(2, "yaml_alias_or_anchor")
        value = yaml.load(text, Loader=_UniqueKeyLoader)
    except CheckFailure:
        raise
    except (UnicodeDecodeError, yaml.YAMLError):
        _fail(2, "yaml_parse")
    if not isinstance(value, dict):
        _fail(2, "schema_root")
    _validate_json_subset(value)
    if raw != canonical_yaml_bytes(value):
        _fail(2, "noncanonical_yaml")
    digest = hashlib.sha256(rfc8785_canonical_json(value)).hexdigest()
    return value, digest


def load_checked_yaml(path: Path) -> tuple[dict[str, Any], str]:
    try:
        raw = path.read_bytes()
    except OSError:
        _fail(7, "lock_unavailable")
    return _parse_checked_yaml(raw)


def _validate_file_records(value: Any) -> list[dict[str, str]]:
    records = _expect_list(value)
    paths: list[str] = []
    for raw_record in records:
        record = _expect_mapping(raw_record, {"path", "sha256"})
        path = _expect_string(record["path"])
        _validate_relative_path(path)
        _expect_sha64(record["sha256"])
        paths.append(path)
    if paths != sorted(set(paths)):
        _fail(2, "schema_canonical_list")
    return records


def _validate_storage_evidence_records(value: Any) -> list[dict[str, Any]]:
    records = _expect_list(value)
    if not records:
        _fail(2, "schema_storage_evidence")
    paths: list[str] = []
    for raw_record in records:
        record = _expect_mapping(raw_record, {"path", "provenance", "sha256"})
        path = _expect_string(record["path"])
        _validate_relative_path(path)
        _expect_sha64(record["sha256"])
        provenance = record["provenance"]
        if not isinstance(provenance, dict):
            _fail(2, "schema_storage_evidence")
        kind = _expect_string(provenance.get("kind"))
        if kind in {"working_tree", "git_common_dir"}:
            _expect_mapping(provenance, {"kind"})
            if kind == "git_common_dir" and not path.startswith(".git/"):
                _fail(2, "schema_storage_evidence")
        elif kind == "git_blob":
            provenance = _expect_mapping(
                provenance,
                {"blob", "commit", "kind"},
            )
            _expect_sha40(provenance["blob"])
            _expect_sha40(provenance["commit"])
        elif kind == "tracked_copy":
            provenance = _expect_mapping(
                provenance,
                {"kind", "original_kind", "tracked_path"},
            )
            original_kind = _expect_string(provenance["original_kind"])
            if original_kind not in STORAGE_TRACKED_COPY_ORIGINAL_KINDS:
                _fail(2, "schema_storage_evidence")
            if original_kind == "git_common_dir" and not path.startswith(".git/"):
                _fail(2, "schema_storage_evidence")
            tracked_path = _expect_string(provenance["tracked_path"])
            _validate_relative_path(tracked_path)
            if tracked_path.startswith(".git/"):
                _fail(2, "schema_storage_evidence")
        else:
            _fail(2, "schema_storage_evidence")
        paths.append(path)
    if paths != sorted(set(paths)):
        _fail(2, "schema_canonical_list")
    return records


def _validate_storage_profile_binding(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    binding = _expect_mapping(
        value,
        {"canonical_sha256", "evidence", "path", "profile_id", "sha256"},
    )
    path = _expect_string(binding["path"])
    _validate_relative_path(path)
    _expect_sha64(binding["sha256"])
    _expect_sha64(binding["canonical_sha256"])
    profile_id = _expect_string(binding["profile_id"])
    if STORAGE_PROFILE_ID.fullmatch(profile_id) is None:
        _fail(2, "schema_storage_profile")
    _validate_storage_evidence_records(binding["evidence"])
    return binding


def _validate_relative_path(value: str) -> None:
    path = PurePosixPath(value)
    if (
        not value
        or path.is_absolute()
        or value != path.as_posix()
        or any(part in {"", ".", ".."} for part in path.parts)
        or "\\" in value
    ):
        _fail(2, "schema_path")


def _validate_comparison_binding(
    value: Any,
    *,
    strategy_adapter_id: str,
    deterministic_engine_contract_sha256: str,
) -> dict[str, Any] | None:
    if value is None:
        return None
    binding = _expect_mapping(
        value,
        {
            "allowed_overlay_diff",
            "behavior_base",
            "binding_role",
            "component_files",
            "config_binding",
            "config_binding_sha256",
            "contract_schema",
            "contract_schema_sha256",
            "deterministic_engine_contract_sha256",
            "observation_overlay",
            "remote",
            "source_binding_id",
            "strategy_adapter_id",
        },
    )
    if _expect_string(binding["binding_role"]) != "comparison_only":
        _fail(2, "schema_comparison_binding")
    if _expect_string(binding["strategy_adapter_id"]) != strategy_adapter_id:
        _fail(2, "schema_comparison_binding")
    _expect_string(binding["source_binding_id"])
    normalize_remote(_expect_string(binding["remote"]))

    for revision_name in ("behavior_base", "observation_overlay"):
        revision = _expect_mapping(binding[revision_name], {"commit", "tree"})
        _expect_sha40(revision["commit"])
        _expect_sha40(revision["tree"])

    diff_records = _expect_list(binding["allowed_overlay_diff"])
    diff_paths: list[str] = []
    for raw_record in diff_records:
        record = _expect_mapping(
            raw_record,
            {"base_sha256", "overlay_sha256", "path", "status"},
        )
        path = _expect_string(record["path"])
        _validate_relative_path(path)
        diff_paths.append(path)
        status = _expect_string(record["status"])
        if status == "added":
            if record["base_sha256"] is not None:
                _fail(2, "schema_overlay_diff")
        elif status == "modified":
            _expect_sha64(record["base_sha256"])
        else:
            _fail(2, "schema_overlay_diff")
        _expect_sha64(record["overlay_sha256"])
    if not diff_records or diff_paths != sorted(set(diff_paths)):
        _fail(2, "schema_canonical_list")

    components = binding["component_files"]
    if type(components) is not dict or not components:
        _fail(2, "schema_shape")
    component_paths: list[str] = []
    for role, raw_record in components.items():
        _expect_string(role)
        record = _expect_mapping(raw_record, {"path", "sha256"})
        path = _expect_string(record["path"])
        _validate_relative_path(path)
        _expect_sha64(record["sha256"])
        component_paths.append(path)
    if len(component_paths) != len(set(component_paths)):
        _fail(2, "schema_canonical_list")

    config_binding = binding["config_binding"]
    if type(config_binding) is not dict or not config_binding:
        _fail(2, "schema_shape")
    _validate_json_value(config_binding)
    config_digest = hashlib.sha256(rfc8785_canonical_json(config_binding)).hexdigest()
    if _expect_sha64(binding["config_binding_sha256"]) != config_digest:
        _fail(2, "schema_comparison_binding")

    contract_schema = _expect_mapping(
        binding["contract_schema"],
        {"descriptor_schema_versions", "trace_schemas"},
    )
    descriptors = contract_schema["descriptor_schema_versions"]
    if type(descriptors) is not dict or not descriptors:
        _fail(2, "schema_shape")
    descriptor_names = list(descriptors)
    if descriptor_names != sorted(set(descriptor_names)):
        _fail(2, "schema_canonical_list")
    for name, version in descriptors.items():
        _expect_string(name)
        _expect_string(version)
    trace_schemas = _expect_list(contract_schema["trace_schemas"])
    if not trace_schemas:
        _fail(2, "schema_shape")
    trace_identities: list[tuple[str, str, str]] = []
    for raw_schema in trace_schemas:
        schema = _expect_mapping(
            raw_schema,
            {"payload_schema_version", "record_type", "record_variant"},
        )
        identity = (
            _expect_string(schema["record_type"]),
            _expect_string(schema["record_variant"]),
            _expect_string(schema["payload_schema_version"]),
        )
        trace_identities.append(identity)
    if len(trace_identities) != len(set(trace_identities)):
        _fail(2, "schema_canonical_list")
    contract_digest = hashlib.sha256(
        rfc8785_canonical_json(contract_schema)
    ).hexdigest()
    if _expect_sha64(binding["contract_schema_sha256"]) != contract_digest:
        _fail(2, "schema_comparison_binding")
    if (
        _expect_sha64(binding["deterministic_engine_contract_sha256"])
        != deterministic_engine_contract_sha256
    ):
        _fail(2, "schema_comparison_binding")
    return binding


def _validate_validation_target(target: Any) -> dict[str, Any]:
    target_map = _expect_mapping(
        target,
        {
            "adapter_files",
            "adapter_id",
            "allowed_overlay_diff",
            "behavior_base",
            "common_requirements",
            "component_files",
            "config_binding",
            "contract_digests",
            "observation_overlay",
            "ordered_universe",
            "payload_schema_versions",
            "real_engine_parity",
            "remote",
            "simulation_requirements",
            "source_binding_id",
        },
    )
    _validate_file_records(target_map["adapter_files"])
    _expect_string(target_map["adapter_id"])
    _expect_string(target_map["source_binding_id"])
    normalize_remote(_expect_string(target_map["remote"]))

    for revision_name in ("behavior_base", "observation_overlay"):
        revision = _expect_mapping(target_map[revision_name], {"commit", "tree"})
        _expect_sha40(revision["commit"])
        _expect_sha40(revision["tree"])

    diff_records = _expect_list(target_map["allowed_overlay_diff"])
    diff_paths: list[str] = []
    for raw_record in diff_records:
        record = _expect_mapping(
            raw_record,
            {"base_sha256", "overlay_sha256", "path", "status"},
        )
        path = _expect_string(record["path"])
        _validate_relative_path(path)
        diff_paths.append(path)
        status = _expect_string(record["status"])
        if status == "added":
            if record["base_sha256"] is not None:
                _fail(2, "schema_overlay_diff")
        elif status == "modified":
            _expect_sha64(record["base_sha256"])
        else:
            _fail(2, "schema_overlay_diff")
        _expect_sha64(record["overlay_sha256"])
    if not diff_records or diff_paths != sorted(set(diff_paths)):
        _fail(2, "schema_canonical_list")

    components = target_map["component_files"]
    if not isinstance(components, dict) or not components:
        _fail(2, "schema_shape")
    component_paths: list[str] = []
    for role, raw_record in components.items():
        _expect_string(role)
        record = _expect_mapping(raw_record, {"path", "sha256"})
        path = _expect_string(record["path"])
        _validate_relative_path(path)
        _expect_sha64(record["sha256"])
        component_paths.append(path)
    if len(component_paths) != len(set(component_paths)):
        _fail(2, "schema_canonical_list")

    config_binding = target_map["config_binding"]
    if type(config_binding) is not dict or not config_binding:
        _fail(2, "schema_shape")
    _validate_json_value(config_binding)

    contract_digests = _expect_mapping(
        target_map["contract_digests"],
        {
            "data_requirements_sha256",
            "entry_gate_descriptor_sha256",
            "indicator_descriptor_sha256",
            "observation_contract_sha256",
            "signal_descriptor_sha256",
            "simulation_requirements_sha256",
        },
    )
    for digest in contract_digests.values():
        _expect_sha64(digest)

    common = _expect_mapping(
        target_map["common_requirements"],
        {
            "cutoff_alignment_ns",
            "market_type",
            "provider_adapter_id",
            "provider_capability_id",
            "schema_version",
            "stream_count",
            "venue",
        },
    )
    for name in (
        "cutoff_alignment_ns",
        "market_type",
        "provider_adapter_id",
        "provider_capability_id",
        "schema_version",
        "venue",
    ):
        _expect_string(common[name])
    _expect_positive_int(common["stream_count"])

    universe = _expect_mapping(
        target_map["ordered_universe"],
        {
            "derived_count",
            "instrument_keys",
            "reference_instrument_keys",
            "sha256",
        },
    )
    _expect_positive_int(universe["derived_count"])
    instrument_keys = _expect_list(universe["instrument_keys"])
    if (
        not instrument_keys
        or not all(type(value) is str and value for value in instrument_keys)
        or len(instrument_keys) != len(set(instrument_keys))
    ):
        _fail(2, "schema_canonical_list")
    references = _expect_sorted_unique_strings(universe["reference_instrument_keys"])
    if not references or not set(references).issubset(instrument_keys):
        _fail(2, "schema_universe")
    _expect_sha64(universe["sha256"])

    _expect_sorted_unique_strings(target_map["payload_schema_versions"])
    parity = _expect_mapping(
        target_map["real_engine_parity"],
        {"owner_task", "required", "status"},
    )
    _expect_string(parity["owner_task"])
    _expect_bool(parity["required"])
    if _expect_string(parity["status"]) not in REAL_ENGINE_PARITY_STATUSES:
        _fail(2, "schema_real_engine_parity_status")

    simulation = _expect_mapping(
        target_map["simulation_requirements"],
        {
            "account",
            "data_requirements_id",
            "engine",
            "fee_model",
            "fill_model",
            "input_order",
            "latency",
            "random_seed",
            "schema_version",
            "strategy_adapter_id",
        },
    )
    for name in ("data_requirements_id", "schema_version", "strategy_adapter_id"):
        _expect_string(simulation[name])
    _expect_sha64(simulation["data_requirements_id"])
    _expect_nonnegative_int(simulation["random_seed"])

    account = _expect_mapping(
        simulation["account"],
        {
            "account_type",
            "allow_cash_borrowing",
            "base_currency",
            "frozen_account",
            "leverage",
            "oms_type",
            "starting_balance",
            "venue",
        },
    )
    for name in (
        "account_type",
        "base_currency",
        "leverage",
        "oms_type",
        "starting_balance",
        "venue",
    ):
        _expect_string(account[name])
    _expect_bool(account["allow_cash_borrowing"])
    _expect_bool(account["frozen_account"])

    engine = _expect_mapping(
        simulation["engine"],
        {
            "adaptive_high_low_ordering",
            "bar_execution",
            "honor_reduce_only",
            "internal_message_queue",
            "liquidity_consumption",
            "queue_position",
            "routing",
            "trade_execution",
            "use_position_ids",
            "use_random_ids",
        },
    )
    for value in engine.values():
        _expect_bool(value)

    fee_model = _expect_mapping(
        simulation["fee_model"],
        {"maker_fee", "model_id", "taker_fee"},
    )
    for value in fee_model.values():
        _expect_string(value)
    fill_model = _expect_mapping(
        simulation["fill_model"],
        {
            "price_protection",
            "probability_fill_on_limit",
            "probability_slippage",
            "random_seed",
            "use_market_order_acks",
        },
    )
    _expect_bool(fill_model["price_protection"])
    _expect_string(fill_model["probability_fill_on_limit"])
    _expect_string(fill_model["probability_slippage"])
    _expect_nonnegative_int(fill_model["random_seed"])
    _expect_bool(fill_model["use_market_order_acks"])
    latency = _expect_mapping(
        simulation["latency"],
        {"base_ns", "cancel_ns", "insert_ns", "update_ns"},
    )
    for value in latency.values():
        _expect_string(value)
    input_order = _expect_mapping(
        simulation["input_order"],
        {
            "derived_stream_count",
            "interval_priorities",
            "key_fields",
            "policy",
            "sha256",
            "source_sequence_semantics",
        },
    )
    _expect_positive_int(input_order["derived_stream_count"])
    interval_priorities = input_order["interval_priorities"]
    if type(interval_priorities) is not dict or not interval_priorities:
        _fail(2, "schema_shape")
    interval_names = list(interval_priorities)
    priority_values = list(interval_priorities.values())
    if (
        not all(type(name) is str and name for name in interval_names)
        or interval_names != sorted(set(interval_names))
        or not all(type(priority) is int for priority in priority_values)
        or sorted(priority_values) != list(range(len(priority_values)))
    ):
        _fail(2, "schema_input_order")
    if input_order["key_fields"] != [
        "ts_init",
        "interval_priority",
        "instrument_id",
        "source_sequence",
    ]:
        _fail(2, "schema_input_order")
    if (
        _expect_string(input_order["policy"])
        != "ts-init-interval-priority-instrument-id-source-sequence/v1"
    ):
        _fail(2, "schema_input_order")
    if (
        _expect_string(input_order["source_sequence_semantics"])
        != "normalized_row_sequence"
    ):
        _fail(2, "schema_input_order")
    _expect_sha64(input_order["sha256"])
    return target_map


def _validate_validation_targets(value: Any) -> dict[str, dict[str, Any]]:
    targets = value
    if not isinstance(targets, dict) or not targets:
        _fail(2, "schema_shape")
    names = list(targets)
    if not all(type(name) is str and name for name in names) or names != sorted(
        set(names)
    ):
        _fail(2, "schema_canonical_list")
    return {name: _validate_validation_target(targets[name]) for name in names}


def _validate_validation_comparisons(
    value: Any,
    targets: Mapping[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    comparisons = value
    if type(comparisons) is not dict:
        _fail(2, "schema_shape")
    names = list(comparisons)
    if names != sorted(set(names)) or not set(names).issubset(targets):
        _fail(2, "schema_canonical_list")
    validated: dict[str, dict[str, Any]] = {}
    for name in names:
        target = targets[name]
        binding = _validate_comparison_binding(
            comparisons[name],
            strategy_adapter_id=target["adapter_id"],
            deterministic_engine_contract_sha256=target["contract_digests"][
                "simulation_requirements_sha256"
            ],
        )
        if binding is None:
            _fail(2, "schema_comparison_binding")
        validated[name] = binding
    return validated


def validate_schema(lock: dict[str, Any]) -> None:
    root = _expect_mapping(
        lock,
        {
            "eligibility",
            "images",
            "materials",
            "metadata",
            "nautilus_core",
            "schema_version",
            "selected_strategy",
            "sources",
            "trust",
            "validation_comparisons",
            "validation_targets",
        },
    )
    if root["schema_version"] != "nt-v4-fleet-lock/v1":
        _fail(2, "schema_version")

    metadata = _expect_mapping(
        root["metadata"],
        {
            "authority_plan_sha256",
            "candidate_plan_sha256",
            "methodology",
            "task",
        },
    )
    if metadata["methodology"] != "rfc8785-canonical-json+deterministic-yaml-v1":
        _fail(2, "schema_methodology")
    if metadata["task"] != "V4-2A.3+V4-2A.4+V4-2A.7":
        _fail(2, "schema_task")
    if (
        _expect_sha64(metadata["authority_plan_sha256"])
        != AUTHORITY_PLAN_SHA256
    ):
        _fail(2, "plan_authority")
    _expect_sha64(metadata["candidate_plan_sha256"])

    eligibility = _expect_mapping(
        root["eligibility"],
        {"blocking_reasons", "declared"},
    )
    _expect_string(eligibility["declared"])
    _expect_sorted_unique_strings(eligibility["blocking_reasons"])

    sources = _expect_mapping(
        root["sources"],
        {"ci_dependencies", "platform", "strategy"},
    )
    ci_dependencies = _expect_mapping(
        sources["ci_dependencies"],
        {"strategy_test_requirements"},
    )
    ci_requirements = _expect_mapping(
        ci_dependencies["strategy_test_requirements"],
        {
            "commit",
            "path",
            "remote",
            "role",
            "runtime_eligible",
            "tree",
        },
    )
    platform_source = _expect_mapping(
        sources["platform"],
        {"commit", "development_overlay", "remote", "runtime_paths", "tree"},
    )
    strategy_source = _expect_mapping(
        sources["strategy"],
        {"commit", "remote", "runtime_paths", "tree"},
    )
    for source_map in (platform_source, strategy_source):
        _expect_sha40(source_map["commit"])
        _expect_sha40(source_map["tree"])
        normalize_remote(_expect_string(source_map["remote"]))
        for path in _expect_sorted_unique_strings(source_map["runtime_paths"]):
            _validate_relative_path(path)
    ci_requirements_commit = _expect_sha40(ci_requirements["commit"])
    ci_requirements_tree = _expect_sha40(ci_requirements["tree"])
    ci_requirements_remote = normalize_remote(
        _expect_string(ci_requirements["remote"])
    )
    ci_requirements_path = _expect_string(ci_requirements["path"])
    _validate_relative_path(ci_requirements_path)
    if (
        _expect_string(ci_requirements["role"]) != "ci_only_test_dependency"
        or _expect_bool(ci_requirements["runtime_eligible"]) is not False
        or ci_requirements_remote
        != normalize_remote(_expect_string(strategy_source["remote"]))
        or ci_requirements_commit == strategy_source["commit"]
        or ci_requirements_tree == strategy_source["tree"]
        or any(
            ci_requirements_path == runtime_path
            or ci_requirements_path.startswith(f"{runtime_path.rstrip('/')}/")
            for runtime_path in strategy_source["runtime_paths"]
        )
    ):
        _fail(2, "ci_dependency_runtime_boundary")
    overlay = _expect_mapping(
        platform_source["development_overlay"],
        {"files", "self_lock_path", "storage_profile"},
    )
    overlay_files = _validate_file_records(overlay["files"])
    storage_profile = _validate_storage_profile_binding(overlay["storage_profile"])
    self_lock_path = overlay["self_lock_path"]
    if self_lock_path is not None:
        _validate_relative_path(_expect_string(self_lock_path))
        if self_lock_path != "config/v4/fleet.lock.yaml":
            _fail(2, "schema_self_lock_path")
    if any(record["path"] == self_lock_path for record in overlay_files):
        _fail(2, "schema_self_lock_path")
    if eligibility["declared"] == "development_only" and storage_profile is None:
        _fail(2, "schema_storage_profile")
    if storage_profile is not None:
        overlay_by_path = {record["path"]: record for record in overlay_files}
        if overlay_by_path.get(storage_profile["path"]) != {
            "path": storage_profile["path"],
            "sha256": storage_profile["sha256"],
        }:
            _fail(2, "schema_storage_profile_binding")
        for evidence in storage_profile["evidence"]:
            kind = evidence["provenance"]["kind"]
            if kind == "working_tree":
                bound_path = evidence["path"]
            elif kind == "tracked_copy":
                bound_path = evidence["provenance"]["tracked_path"]
            else:
                continue
            if overlay_by_path.get(bound_path) != {
                "path": bound_path,
                "sha256": evidence["sha256"],
            }:
                _fail(2, "schema_storage_evidence_binding")

    selected = _expect_mapping(
        root["selected_strategy"],
        {"config", "executable", "strategy_id", "variant"},
    )
    _expect_string(selected["strategy_id"])
    _expect_string(selected["variant"])
    executable = _expect_mapping(selected["executable"], {"class", "path", "sha256"})
    config = _expect_mapping(
        selected["config"],
        {"class", "declared_config_path", "declared_strategy_path", "path", "sha256"},
    )
    for record in (executable, config):
        _validate_relative_path(_expect_string(record["path"]))
        _expect_string(record["class"])
        _expect_sha64(record["sha256"])
    _expect_string(config["declared_config_path"])
    _expect_string(config["declared_strategy_path"])

    core = _expect_mapping(
        root["nautilus_core"], {"audit_script", "patch_register", "upstream"}
    )
    _validate_file_records([core["audit_script"]])
    patch_register = _expect_mapping(
        core["patch_register"],
        {"delta_sha256", "path", "sha256"},
    )
    _validate_relative_path(_expect_string(patch_register["path"]))
    _expect_sha64(patch_register["delta_sha256"])
    _expect_sha64(patch_register["sha256"])
    upstream = _expect_mapping(core["upstream"], {"commit", "remote", "tag", "tree"})
    _expect_sha40(upstream["commit"])
    _expect_sha40(upstream["tree"])
    normalize_remote(_expect_string(upstream["remote"]))
    _expect_string(upstream["tag"])

    materials = _expect_mapping(
        root["materials"],
        {"configurations", "lockfiles", "migrations", "postgres_init"},
    )
    _validate_file_records(materials["configurations"])
    _validate_file_records(materials["lockfiles"])
    migrations = _expect_mapping(
        materials["migrations"],
        {"compatibility", "files", "head", "root"},
    )
    compatibility = _expect_mapping(
        migrations["compatibility"],
        {
            "baseline_revision",
            "compose_project",
            "postgres_init_file_count",
            "scope",
            "target_revision",
            "validated_path",
        },
    )
    for key in {
        "baseline_revision",
        "compose_project",
        "scope",
        "target_revision",
        "validated_path",
    }:
        _expect_string(compatibility[key])
    _expect_positive_int(compatibility["postgres_init_file_count"])
    _expect_string(migrations["head"])
    _validate_relative_path(_expect_string(migrations["root"]))
    _validate_file_records(migrations["files"])
    postgres_init = _expect_mapping(materials["postgres_init"], {"files", "root"})
    postgres_init_root = _expect_string(postgres_init["root"])
    _validate_relative_path(postgres_init_root)
    if postgres_init_root != POSTGRES_INIT_ROOT:
        _fail(2, "schema_material_root")
    postgres_init_files = _validate_file_records(postgres_init["files"])
    if not postgres_init_files or any(
        not record["path"].startswith(f"{postgres_init_root}/")
        for record in postgres_init_files
    ):
        _fail(2, "schema_material_inventory")

    images = _expect_list(root["images"])
    image_names: list[str] = []
    for raw_image in images:
        image = _expect_mapping(
            raw_image,
            {"attestation", "digest", "name", "repository", "sbom"},
        )
        image_names.append(_expect_string(image["name"]))
        _expect_string(image["repository"])
        _expect_string(image["digest"])
        sbom = _expect_mapping(image["sbom"], {"sha256", "state"})
        _expect_string(sbom["sha256"])
        _expect_string(sbom["state"])
        attestation = _expect_mapping(
            image["attestation"],
            {"predicate_type", "signer_identity", "state"},
        )
        for value in attestation.values():
            _expect_string(value)
    if image_names != sorted(set(image_names)) or not image_names:
        _fail(2, "schema_canonical_list")

    trust = _expect_mapping(
        root["trust"],
        {
            "lock_authorities",
            "manifest_signer",
            "oci_attestation_roots",
            "protected_refs",
        },
    )
    authorities = _expect_mapping(
        trust["lock_authorities"],
        {"designated_deployer", "required_reviewer", "state"},
    )
    signer = _expect_mapping(trust["manifest_signer"], {"identity", "state"})
    roots = _expect_mapping(trust["oci_attestation_roots"], {"state", "trusted_identities"})
    refs = _expect_mapping(
        trust["protected_refs"],
        {"after_evidence", "repository_id", "state"},
    )
    for identity_name in ("designated_deployer", "required_reviewer"):
        identity = _expect_mapping(
            authorities[identity_name],
            {"database_id", "login"},
        )
        database_id = identity["database_id"]
        if database_id is not None:
            _expect_positive_int(database_id)
        _expect_string(identity["login"])
    _expect_string(authorities["state"])
    for value in signer.values():
        _expect_string(value)
    _expect_string(roots["state"])
    _expect_sorted_unique_strings(roots["trusted_identities"])
    after_evidence = _expect_mapping(
        refs["after_evidence"],
        {"path", "sha256"},
    )
    for value in after_evidence.values():
        _expect_string(value)
    repository_id = refs["repository_id"]
    if not isinstance(repository_id, str):
        _expect_positive_int(repository_id)
    _expect_string(refs["state"])

    validation_targets = _validate_validation_targets(root["validation_targets"])
    _validate_validation_comparisons(
        root["validation_comparisons"],
        validation_targets,
    )


def _run(command: list[str], *, cwd: Path | None = None, timeout: int = 60) -> bytes:
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        _fail(7, "command_unavailable")
    if result.returncode != 0:
        _fail(7, "command_evidence_unavailable")
    return result.stdout


def _git_text(root: Path, *arguments: str) -> str:
    return _run(["git", "-C", str(root), *arguments]).decode("utf-8", "strict").strip()


def _git_source_result(
    root: Path, *arguments: str
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=False,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        _fail(7, "command_unavailable")


def _pristine_git_text(root: Path, *arguments: str) -> str:
    result = _git_source_result(root, *arguments)
    if result.returncode != 0:
        _fail(4, "pristine_identity_mismatch")
    try:
        return result.stdout.decode("utf-8", "strict").strip()
    except UnicodeDecodeError:
        _fail(7, "pristine_evidence_unreadable")


def _actual_remote(value: str) -> str:
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        _fail(3, "remote_mismatch")
    if parsed.scheme != "https" or parsed.hostname is None or port is not None:
        _fail(3, "remote_mismatch")
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        _fail(3, "remote_mismatch")
    return f"https://{parsed.hostname.lower()}{path}"


def _git_changed_paths(root: Path) -> set[str]:
    raw = _run(
        [
            "git",
            "-C",
            str(root),
            "status",
            "--no-renames",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
        ],
    )
    records = raw.split(b"\0")
    changed: set[str] = set()
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if not record:
            continue
        if len(record) < 4 or record[2:3] != b" ":
            _fail(7, "git_status_unreadable")
        try:
            path = record[3:].decode("utf-8")
        except UnicodeDecodeError:
            _fail(7, "git_status_unreadable")
        changed.add(path)
        if record[:1] in {b"R", b"C"} or record[1:2] in {b"R", b"C"}:
            if index >= len(records) or not records[index]:
                _fail(7, "git_status_unreadable")
            try:
                changed.add(records[index].decode("utf-8"))
            except UnicodeDecodeError:
                _fail(7, "git_status_unreadable")
            index += 1
    return changed


def _git_committed_paths(root: Path, locked_commit: str) -> set[str]:
    result = _git_source_result(
        root,
        "diff",
        "--no-renames",
        "--name-only",
        "-z",
        locked_commit,
        "HEAD",
        "--",
    )
    if result.returncode != 0:
        _fail(7, "git_diff_unavailable")
    try:
        return {path.decode("utf-8") for path in result.stdout.split(b"\0") if path}
    except UnicodeDecodeError:
        _fail(7, "git_diff_unreadable")


def _git_ignored_runtime_paths(
    root: Path,
    runtime_paths: Iterable[str],
) -> set[str]:
    result = _git_source_result(
        root,
        "ls-files",
        "--others",
        "--ignored",
        "--exclude-standard",
        "-z",
        "--",
        *runtime_paths,
    )
    if result.returncode != 0:
        _fail(7, "git_ignored_evidence_unavailable")
    try:
        return {
            path.decode("utf-8")
            for path in result.stdout.split(b"\0")
            if path and not path.startswith(b".git/")
        }
    except UnicodeDecodeError:
        _fail(7, "git_ignored_evidence_unreadable")


def _is_within(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def runtime_dirt_paths(
    changed_paths: Iterable[str],
    *,
    runtime_paths: Iterable[str],
    evidence_paths: Iterable[str],
) -> list[str]:
    runtime = tuple(runtime_paths)
    evidence = set(evidence_paths)
    return sorted(
        path
        for path in changed_paths
        if any(_is_within(path, prefix) for prefix in runtime) and path not in evidence
    )


def _verify_git_source(
    root: Path,
    source: dict[str, Any],
    *,
    allow_declared_overlay: bool = False,
) -> None:
    if not root.is_dir():
        _fail(7, "source_root_unavailable")
    try:
        actual_remote = _actual_remote(_git_text(root, "remote", "get-url", "origin"))
        actual_commit = _git_text(root, "rev-parse", "HEAD")
        actual_tree = _git_text(root, "rev-parse", "HEAD^{tree}")
    except UnicodeDecodeError:
        _fail(7, "git_evidence_unreadable")
    if actual_remote != source["remote"]:
        _fail(3, "remote_mismatch")

    locked_tree_result = _git_source_result(
        root,
        "rev-parse",
        f"{source['commit']}^{{tree}}",
    )
    if locked_tree_result.returncode != 0:
        _fail(3, "commit_mismatch")
    try:
        locked_tree = locked_tree_result.stdout.decode("utf-8", "strict").strip()
    except UnicodeDecodeError:
        _fail(7, "git_evidence_unreadable")
    if locked_tree != source["tree"]:
        _fail(3, "tree_mismatch")

    changed_paths = _git_changed_paths(root)
    ignored_runtime_paths = _git_ignored_runtime_paths(
        root,
        source["runtime_paths"],
    )
    if allow_declared_overlay:
        ancestry = _git_source_result(
            root,
            "merge-base",
            "--is-ancestor",
            source["commit"],
            "HEAD",
        )
        if ancestry.returncode != 0:
            _fail(3, "commit_mismatch")
        changed_paths.update(_git_committed_paths(root, source["commit"]))
        overlay = source["development_overlay"]
        overlay_records = overlay["files"]
        allowed_paths = {record["path"] for record in overlay_records}
        self_lock_path = overlay["self_lock_path"]
        if self_lock_path is None:
            _fail(3, "development_self_lock_missing")
        # The fleet lock is the sole unhashed overlay exception because binding
        # its own digest inside itself has no finite representation.
        allowed_paths.add(self_lock_path)
        dirty = sorted(changed_paths - allowed_paths)
    elif actual_commit != source["commit"]:
        _fail(3, "commit_mismatch")
    elif actual_tree != source["tree"]:
        _fail(3, "tree_mismatch")
    else:
        dirty = sorted(changed_paths)

    dirty = sorted(set(dirty) | ignored_runtime_paths)
    if dirty:
        _fail(3, "runtime_dirt")
    if allow_declared_overlay:
        for record in source["development_overlay"]["files"]:
            _verify_file_hash(root, record, exit_code=3)


def _git_tree_for_revision(root: Path, revision: str) -> str:
    result = _git_source_result(root, "rev-parse", f"{revision}^{{tree}}")
    if result.returncode != 0:
        _fail(3, "validation_revision_mismatch")
    try:
        return result.stdout.decode("utf-8", "strict").strip()
    except UnicodeDecodeError:
        _fail(7, "git_evidence_unreadable")


def _git_overlay_diff(root: Path, base: str, overlay: str) -> dict[str, str]:
    result = _git_source_result(
        root,
        "diff",
        "--no-renames",
        "--name-status",
        "-z",
        base,
        overlay,
        "--",
    )
    if result.returncode != 0:
        _fail(3, "validation_overlay_diff_mismatch")
    fields = result.stdout.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    if len(fields) % 2:
        _fail(7, "git_diff_unreadable")
    status_names = {b"A": "added", b"M": "modified"}
    records: dict[str, str] = {}
    for index in range(0, len(fields), 2):
        raw_status, raw_path = fields[index : index + 2]
        if raw_status not in status_names:
            _fail(3, "validation_overlay_diff_mismatch")
        try:
            path = raw_path.decode("utf-8", "strict")
        except UnicodeDecodeError:
            _fail(7, "git_diff_unreadable")
        if path in records:
            _fail(7, "git_diff_unreadable")
        records[path] = status_names[raw_status]
    return records


def _git_blob(root: Path, revision: str, path: str) -> bytes | None:
    result = _git_source_result(root, "show", f"{revision}:{path}")
    if result.returncode != 0:
        return None
    return result.stdout


def _snapshot_platform_python_sources(platform_root: Path) -> dict[str, bytes]:
    paths = sorted(
        path
        for path in _discover_regular_files(platform_root, "ntv4")
        if path.endswith(".py")
    )
    if "ntv4/__init__.py" not in paths:
        _fail(3, "validation_adapter_package_missing")
    return {
        path: _read_confined_file(platform_root, path, exit_code=3).body
        for path in paths
    }


def _verify_running_verifier(
    platform_root: Path,
    platform: Mapping[str, Any],
    *,
    require_overlay_binding: bool,
) -> None:
    overlay_records = {
        record["path"]: record for record in platform["development_overlay"]["files"]
    }
    record = overlay_records.get(RUNNING_VERIFIER_PATH)
    if record is None:
        if require_overlay_binding:
            _fail(3, "verifier_source_missing")
        verified = _read_confined_file(
            platform_root,
            RUNNING_VERIFIER_PATH,
            exit_code=3,
        )
    else:
        verified = _verify_file_hash(platform_root, record, exit_code=3)
    if not _RUNNING_VERIFIER_BODY or verified.body != _RUNNING_VERIFIER_BODY:
        _fail(3, "verifier_source_mismatch")


_ATTESTED_ADAPTER_RUNNER = """\
import base64
import json
import sys

platform_root, payload_path = sys.argv[1:]
sys.path.insert(0, platform_root)
with open(payload_path, encoding="utf-8") as payload_stream:
    payload = json.load(payload_stream)
target = payload["target"]
source_files = {
    path: base64.b64decode(body, validate=True)
    for path, body in payload["source_files"].items()
}
from ntv4.validation.adapters import build_attested_adapter_registry

registry = build_attested_adapter_registry(
    target=target,
    source_files=source_files,
)
registration = registry.resolve(target["adapter_id"])
adapter = registry.create(
    target["adapter_id"],
    expected_source_lock=registration.source_lock,
)
adapter.validate_target_contract(target)
"""


def _execute_attested_adapter_contract(
    platform_python_sources: Mapping[str, bytes],
    target: Mapping[str, Any],
    source_files: Mapping[str, bytes],
) -> None:
    payload = {
        "source_files": {
            path: base64.b64encode(body).decode("ascii")
            for path, body in sorted(source_files.items())
        },
        "target": target,
    }
    try:
        serialized_payload = json.dumps(
            payload,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError):
        _fail(3, "validation_target_mismatch")
    try:
        with tempfile.TemporaryDirectory(prefix="ntv4-attested-adapter-") as temporary:
            temporary_root = Path(temporary)
            for relative, body in sorted(platform_python_sources.items()):
                destination = temporary_root.joinpath(*PurePosixPath(relative).parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(body)
            payload_path = temporary_root / "adapter-contract.json"
            payload_path.write_bytes(serialized_payload)
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    _ATTESTED_ADAPTER_RUNNER,
                    str(temporary_root),
                    str(payload_path),
                ],
                cwd=temporary_root,
                check=False,
                capture_output=True,
                timeout=30,
            )
    except (OSError, subprocess.TimeoutExpired):
        _fail(7, "validation_adapter_execution_unavailable")
    if result.returncode != 0:
        _fail(3, "validation_target_mismatch")


def _verify_validation_target(
    platform_root: Path,
    validation_strategy_root: Path,
    target: dict[str, Any],
    platform_python_sources: Mapping[str, bytes],
) -> None:
    if not validation_strategy_root.is_dir():
        _fail(7, "validation_source_root_unavailable")
    try:
        actual_remote = _actual_remote(
            _git_text(validation_strategy_root, "remote", "get-url", "origin")
        )
        actual_commit = _git_text(validation_strategy_root, "rev-parse", "HEAD")
        actual_tree = _git_text(
            validation_strategy_root,
            "rev-parse",
            "HEAD^{tree}",
        )
    except UnicodeDecodeError:
        _fail(7, "git_evidence_unreadable")
    if actual_remote != target["remote"]:
        _fail(3, "validation_remote_mismatch")

    base = target["behavior_base"]
    overlay = target["observation_overlay"]
    if _git_tree_for_revision(validation_strategy_root, base["commit"]) != base["tree"]:
        _fail(3, "validation_base_tree_mismatch")
    if (
        _git_tree_for_revision(validation_strategy_root, overlay["commit"])
        != overlay["tree"]
    ):
        _fail(3, "validation_overlay_tree_mismatch")
    if actual_commit != overlay["commit"] or actual_tree != overlay["tree"]:
        _fail(3, "validation_overlay_head_mismatch")
    ancestry = _git_source_result(
        validation_strategy_root,
        "merge-base",
        "--is-ancestor",
        base["commit"],
        overlay["commit"],
    )
    if ancestry.returncode != 0:
        _fail(3, "validation_overlay_ancestry_mismatch")

    changed_paths = _git_changed_paths(validation_strategy_root)
    ignored_paths = _git_ignored_runtime_paths(validation_strategy_root, ["."])
    if changed_paths or ignored_paths:
        _fail(3, "validation_source_dirt")

    actual_diff = _git_overlay_diff(
        validation_strategy_root,
        base["commit"],
        overlay["commit"],
    )
    declared_diff = {
        record["path"]: record["status"] for record in target["allowed_overlay_diff"]
    }
    if actual_diff != declared_diff:
        _fail(3, "validation_overlay_diff_mismatch")
    for record in target["allowed_overlay_diff"]:
        path = record["path"]
        overlay_blob = _git_blob(validation_strategy_root, overlay["commit"], path)
        if (
            overlay_blob is None
            or hashlib.sha256(overlay_blob).hexdigest() != record["overlay_sha256"]
        ):
            _fail(3, "validation_overlay_blob_mismatch")
        base_blob = _git_blob(validation_strategy_root, base["commit"], path)
        if record["status"] == "added":
            if base_blob is not None:
                _fail(3, "validation_base_blob_mismatch")
        elif (
            base_blob is None
            or hashlib.sha256(base_blob).hexdigest() != record["base_sha256"]
        ):
            _fail(3, "validation_base_blob_mismatch")

    for record in target["adapter_files"]:
        body = platform_python_sources.get(record["path"])
        if body is None or hashlib.sha256(body).hexdigest() != record["sha256"]:
            _fail(3, "file_hash_mismatch")
    source_files: dict[str, bytes] = {}
    for record in target["component_files"].values():
        component = _verify_file_hash(
            validation_strategy_root,
            record,
            exit_code=3,
        )
        source_files[record["path"]] = component.body

    _execute_attested_adapter_contract(
        platform_python_sources,
        target,
        source_files,
    )


def _verify_comparison_binding(
    comparison_strategy_root: Path,
    binding: Mapping[str, Any],
) -> None:
    if not comparison_strategy_root.is_dir():
        _fail(7, "comparison_source_root_unavailable")
    try:
        actual_remote = _actual_remote(
            _git_text(
                comparison_strategy_root,
                "remote",
                "get-url",
                "origin",
            )
        )
        actual_commit = _git_text(
            comparison_strategy_root,
            "rev-parse",
            "HEAD",
        )
        actual_tree = _git_text(
            comparison_strategy_root,
            "rev-parse",
            "HEAD^{tree}",
        )
    except UnicodeDecodeError:
        _fail(7, "git_evidence_unreadable")
    if actual_remote != binding["remote"]:
        _fail(3, "comparison_remote_mismatch")

    base = binding["behavior_base"]
    overlay = binding["observation_overlay"]
    if _git_tree_for_revision(comparison_strategy_root, base["commit"]) != base["tree"]:
        _fail(3, "comparison_base_tree_mismatch")
    if (
        _git_tree_for_revision(comparison_strategy_root, overlay["commit"])
        != overlay["tree"]
    ):
        _fail(3, "comparison_overlay_tree_mismatch")
    if actual_commit != overlay["commit"] or actual_tree != overlay["tree"]:
        _fail(3, "comparison_overlay_head_mismatch")
    ancestry = _git_source_result(
        comparison_strategy_root,
        "merge-base",
        "--is-ancestor",
        base["commit"],
        overlay["commit"],
    )
    if ancestry.returncode != 0:
        _fail(3, "comparison_overlay_ancestry_mismatch")

    changed_paths = _git_changed_paths(comparison_strategy_root)
    ignored_paths = _git_ignored_runtime_paths(comparison_strategy_root, ["."])
    if changed_paths or ignored_paths:
        _fail(3, "comparison_source_dirt")

    actual_diff = _git_overlay_diff(
        comparison_strategy_root,
        base["commit"],
        overlay["commit"],
    )
    declared_diff = {
        record["path"]: record["status"] for record in binding["allowed_overlay_diff"]
    }
    if actual_diff != declared_diff:
        _fail(3, "comparison_overlay_diff_mismatch")
    for record in binding["allowed_overlay_diff"]:
        path = record["path"]
        overlay_blob = _git_blob(
            comparison_strategy_root,
            overlay["commit"],
            path,
        )
        if (
            overlay_blob is None
            or hashlib.sha256(overlay_blob).hexdigest() != record["overlay_sha256"]
        ):
            _fail(3, "comparison_overlay_blob_mismatch")
        base_blob = _git_blob(
            comparison_strategy_root,
            base["commit"],
            path,
        )
        if record["status"] == "added":
            if base_blob is not None:
                _fail(3, "comparison_base_blob_mismatch")
        elif (
            base_blob is None
            or hashlib.sha256(base_blob).hexdigest() != record["base_sha256"]
        ):
            _fail(3, "comparison_base_blob_mismatch")

    for record in binding["component_files"].values():
        _verify_file_hash(
            comparison_strategy_root,
            record,
            exit_code=3,
        )


def _read_confined_file(
    root: Path,
    relative: str,
    *,
    exit_code: int,
) -> VerifiedFile:
    """Read one regular file once through no-follow directory descriptors."""

    parts = PurePosixPath(relative).parts
    if (
        not parts
        or PurePosixPath(relative).is_absolute()
        or any(part in {"", ".", ".."} for part in parts)
    ):
        _fail(exit_code, "declared_path_escape")
    no_follow = getattr(os, "O_NOFOLLOW", None)
    directory_flag = getattr(os, "O_DIRECTORY", None)
    if no_follow is None or directory_flag is None:
        _fail(7, "no_follow_unavailable")
    common_flags = os.O_RDONLY | os.O_CLOEXEC | no_follow
    opened: list[int] = []
    try:
        current_fd = os.open(root, common_flags | directory_flag)
        opened.append(current_fd)
        for part in parts[:-1]:
            current_fd = os.open(
                part,
                common_flags | directory_flag,
                dir_fd=current_fd,
            )
            opened.append(current_fd)
        file_fd = os.open(parts[-1], common_flags, dir_fd=current_fd)
        opened.append(file_fd)
        before = os.fstat(file_fd)
        if not stat.S_ISREG(before.st_mode):
            _fail(exit_code, "declared_path_escape")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(file_fd, 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        after = os.fstat(file_fd)
    except FileNotFoundError:
        _fail(exit_code, "declared_file_missing")
    except OSError as exc:
        if exc.errno in {errno.ELOOP, errno.ENOTDIR}:
            _fail(exit_code, "declared_path_escape")
        _fail(7, "file_unreadable")
    finally:
        for descriptor in reversed(opened):
            try:
                os.close(descriptor)
            except OSError:
                pass
    identity_before = (
        before.st_dev,
        before.st_ino,
        before.st_size,
        before.st_mtime_ns,
        before.st_ctime_ns,
    )
    identity_after = (
        after.st_dev,
        after.st_ino,
        after.st_size,
        after.st_mtime_ns,
        after.st_ctime_ns,
    )
    if identity_before != identity_after:
        _fail(exit_code, "file_changed_during_read")
    body = b"".join(chunks)
    return VerifiedFile(
        relative_path=relative,
        body=body,
        sha256=hashlib.sha256(body).hexdigest(),
    )


def _verify_file_hash(
    root: Path,
    record: dict[str, str],
    *,
    exit_code: int,
) -> VerifiedFile:
    verified = _read_confined_file(root, record["path"], exit_code=exit_code)
    if verified.sha256 != record["sha256"]:
        _fail(exit_code, "file_hash_mismatch")
    return verified


def _verify_git_blob_storage_evidence(
    root: Path,
    record: dict[str, Any],
) -> None:
    provenance = record["provenance"]
    result = _git_source_result(
        root,
        "rev-parse",
        f"{provenance['commit']}:{record['path']}",
    )
    if result.returncode != 0:
        _fail(3, "storage_evidence_git_blob_missing")
    try:
        blob = result.stdout.decode("ascii", "strict").strip()
    except UnicodeDecodeError:
        _fail(7, "git_evidence_unreadable")
    if blob != provenance["blob"]:
        _fail(3, "storage_evidence_git_blob_mismatch")
    body = _git_blob(root, provenance["commit"], record["path"])
    if body is None or hashlib.sha256(body).hexdigest() != record["sha256"]:
        _fail(3, "storage_evidence_git_blob_mismatch")


def _verify_git_common_dir_storage_evidence(
    root: Path,
    record: dict[str, Any],
) -> None:
    result = _git_source_result(root, "rev-parse", "--git-common-dir")
    if result.returncode != 0:
        _fail(3, "storage_evidence_common_dir_missing")
    try:
        raw_common_dir = result.stdout.decode("utf-8", "strict").strip()
    except UnicodeDecodeError:
        _fail(7, "git_evidence_unreadable")
    common_dir = Path(raw_common_dir)
    if not common_dir.is_absolute():
        common_dir = root / common_dir
    try:
        common_dir = common_dir.resolve(strict=True)
    except OSError:
        _fail(3, "storage_evidence_common_dir_missing")
    relative = record["path"][len(".git/") :]
    _verify_file_hash(
        common_dir,
        {"path": relative, "sha256": record["sha256"]},
        exit_code=3,
    )


def _verify_storage_profile(
    platform_root: Path,
    binding: dict[str, Any] | None,
) -> None:
    if binding is None:
        return
    verified = _verify_file_hash(
        platform_root,
        {"path": binding["path"], "sha256": binding["sha256"]},
        exit_code=3,
    )
    profile, _document_digest = _parse_checked_yaml(verified.body)
    profile = _expect_mapping(
        profile,
        {
            "canonical_sha256",
            "creation",
            "evidence",
            "fixed_evidence",
            "planning_margin",
            "profile_id",
            "retained_market_data",
            "schema_version",
            "trace",
        },
    )
    if profile["schema_version"] != STORAGE_PROFILE_SCHEMA_VERSION:
        _fail(2, "schema_storage_profile")
    profile_id = _expect_string(profile["profile_id"])
    if profile_id != binding["profile_id"]:
        _fail(2, "schema_storage_profile_id")
    declared_digest = _expect_sha64(profile["canonical_sha256"])
    unsigned = dict(profile)
    del unsigned["canonical_sha256"]
    actual_digest = hashlib.sha256(rfc8785_canonical_json(unsigned)).hexdigest()
    if (
        declared_digest != actual_digest
        or declared_digest != binding["canonical_sha256"]
    ):
        _fail(2, "schema_storage_profile_digest")
    profile_evidence = _validate_storage_evidence_records(profile["evidence"])
    if profile_evidence != binding["evidence"]:
        _fail(2, "schema_storage_evidence_binding")

    for record in profile_evidence:
        kind = record["provenance"]["kind"]
        if kind == "working_tree":
            _verify_file_hash(
                platform_root,
                {"path": record["path"], "sha256": record["sha256"]},
                exit_code=3,
            )
        elif kind == "git_blob":
            _verify_git_blob_storage_evidence(platform_root, record)
        elif kind == "git_common_dir":
            _verify_git_common_dir_storage_evidence(platform_root, record)
        elif kind == "tracked_copy":
            _verify_file_hash(
                platform_root,
                {
                    "path": record["provenance"]["tracked_path"],
                    "sha256": record["sha256"],
                },
                exit_code=3,
            )
        else:  # pragma: no cover - schema validation above is authoritative
            raise AssertionError("unvalidated storage evidence provenance")


def _decode_register_code_cell(value: str) -> str | None:
    if value == "—":
        return None
    if len(value) < 2 or not value.startswith("`") or not value.endswith("`"):
        _fail(4, "checked_register_row_format")
    escaped = value[1:-1]
    decoded: list[str] = []
    index = 0
    while index < len(escaped):
        character = escaped[index]
        if character != "\\":
            decoded.append(character)
            index += 1
            continue
        index += 1
        if index >= len(escaped) or escaped[index] not in {"\\", "|"}:
            _fail(4, "checked_register_row_format")
        decoded.append(escaped[index])
        index += 1
    return "".join(decoded)


def _parse_checked_register_rows(
    lines: list[str], table_index: int
) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    paths: list[str] = []
    for line in lines[table_index + 2 :]:
        if not line:
            _fail(4, "checked_register_row_format")
        if not line.startswith("| ") or not line.endswith(" |"):
            _fail(4, "checked_register_row_format")
        cells = line[2:-2].split(" | ")
        if len(cells) != 10:
            _fail(4, "checked_register_row_format")
        path = _decode_register_code_cell(cells[0])
        status_value = cells[1]
        pristine_mode = _decode_register_code_cell(cells[2])
        pristine_sha256 = _decode_register_code_cell(cells[3])
        fork_mode = _decode_register_code_cell(cells[4])
        fork_sha256 = _decode_register_code_cell(cells[5])
        if path is None:
            _fail(4, "checked_register_row_format")
        parsed_path = PurePosixPath(path)
        if (
            parsed_path.is_absolute()
            or path != parsed_path.as_posix()
            or any(part in {"", ".", ".."} for part in parsed_path.parts)
            or "\\" in path
        ):
            _fail(4, "checked_register_row_format")
        if status_value not in PRODUCTION_PATCH_COUNTS:
            _fail(4, "checked_register_row_format")
        pristine_present = pristine_mode is not None and pristine_sha256 is not None
        fork_present = fork_mode is not None and fork_sha256 is not None
        if (pristine_mode is None) != (pristine_sha256 is None) or (
            (fork_mode is None) != (fork_sha256 is None)
        ):
            _fail(4, "checked_register_row_format")
        if (
            status_value == "modified"
            and not (pristine_present and fork_present)
            or status_value == "fork-only"
            and not (not pristine_present and fork_present)
            or status_value == "upstream-only/pruned"
            and not (pristine_present and not fork_present)
        ):
            _fail(4, "checked_register_row_identity")
        for mode in (pristine_mode, fork_mode):
            if mode is not None and mode not in {"100644", "100755", "120000"}:
                _fail(4, "checked_register_row_identity")
        for digest in (pristine_sha256, fork_sha256):
            if digest is not None and SHA64.fullmatch(digest) is None:
                _fail(4, "checked_register_row_identity")
        if any(not value.strip() or value == "—" for value in cells[6:9]):
            _fail(4, "checked_register_metadata")
        expected_disposition = (
            "remove" if status_value == "upstream-only/pruned" else "forward-port"
        )
        if cells[9] != expected_disposition:
            _fail(4, "checked_register_metadata")
        paths.append(path)
        payload.append(
            {
                "fork_mode": fork_mode,
                "fork_sha256": fork_sha256,
                "path": path,
                "pristine_mode": pristine_mode,
                "pristine_sha256": pristine_sha256,
                "status": status_value,
            },
        )
    if paths != sorted(set(paths)):
        _fail(4, "checked_register_row_order")
    return payload


def verify_checked_patch_register(
    repository_root: Path,
    core: dict[str, Any],
) -> PatchRegisterSummary:
    expected_upstream = {
        "commit": UPSTREAM_COMMIT,
        "remote": UPSTREAM_REMOTE,
        "tag": UPSTREAM_TAG,
        "tree": UPSTREAM_TREE,
    }
    if core["upstream"] != expected_upstream:
        _fail(4, "checked_register_authority_mismatch")
    patch_record = core["patch_register"]
    if patch_record["delta_sha256"] != PRODUCTION_DELTA_SHA256:
        _fail(4, "checked_register_delta_mismatch")
    register = _verify_file_hash(repository_root, patch_record, exit_code=4)
    try:
        text = register.body.decode("utf-8")
    except UnicodeDecodeError:
        _fail(4, "checked_register_encoding")
    lines = text.splitlines()
    if (
        not lines
        or lines[0] != "# Nautilus Core Patch Register"
        or not text.endswith("\n")
    ):
        _fail(4, "checked_register_header_mismatch")
    if lines.count(PATCH_REGISTER_TABLE_HEADER) != 1:
        _fail(4, "checked_register_table_mismatch")
    table_index = lines.index(PATCH_REGISTER_TABLE_HEADER)
    if (
        table_index + 1 >= len(lines)
        or lines[table_index + 1] != PATCH_REGISTER_TABLE_SEPARATOR
    ):
        _fail(4, "checked_register_table_mismatch")
    header_lines = lines[:table_index]
    required_header_lines = [
        f"- Upstream tag: `{UPSTREAM_TAG}`",
        f"- Upstream remote: `{UPSTREAM_REMOTE}`",
        f"- Upstream commit: `{UPSTREAM_COMMIT}`",
        f"- Upstream tree: `{UPSTREAM_TREE}`",
        f"- Delta SHA-256: `{PRODUCTION_DELTA_SHA256}`",
        f"- Modified paths: `{PRODUCTION_PATCH_COUNTS['modified']}`",
        f"- Fork-only paths: `{PRODUCTION_PATCH_COUNTS['fork-only']}`",
        "- Upstream-only/pruned paths: "
        f"`{PRODUCTION_PATCH_COUNTS['upstream-only/pruned']}`",
        f"- Total file-level delta paths: `{sum(PRODUCTION_PATCH_COUNTS.values())}`",
    ]
    header_prefixes = tuple(line.partition("`")[0] for line in required_header_lines)
    semantic_header_lines = [
        line for line in header_lines if line.startswith(header_prefixes)
    ]
    if semantic_header_lines != required_header_lines:
        _fail(4, "checked_register_header_mismatch")

    payload = _parse_checked_register_rows(lines, table_index)
    counts = {
        status_value: sum(row["status"] == status_value for row in payload)
        for status_value in PRODUCTION_PATCH_COUNTS
    }
    if counts != PRODUCTION_PATCH_COUNTS or len(payload) != sum(counts.values()):
        _fail(4, "checked_register_count_mismatch")
    digest = hashlib.sha256(rfc8785_canonical_json(payload)).hexdigest()
    if digest != patch_record["delta_sha256"]:
        _fail(4, "checked_register_delta_mismatch")
    return PatchRegisterSummary(delta_sha256=digest, counts=counts, total=len(payload))


def _verify_selected_strategy(strategy_root: Path, selected: dict[str, Any]) -> None:
    if (
        selected["strategy_id"] != SELECTED_STRATEGY_ID
        or selected["variant"] != SELECTED_VARIANT
    ):
        _fail(3, "selected_variant_mismatch")
    executable = selected["executable"]
    config = selected["config"]
    if (
        executable["path"] != SELECTED_EXECUTABLE_PATH
        or executable["class"] != SELECTED_EXECUTABLE_CLASS
        or config["path"] != SELECTED_CONFIG_PATH
        or config["class"] != SELECTED_CONFIG_CLASS
        or config["declared_strategy_path"] != SELECTED_DECLARED_STRATEGY
        or config["declared_config_path"] != SELECTED_DECLARED_CONFIG
    ):
        _fail(3, "selected_binding_mismatch")
    executable_source = _verify_file_hash(strategy_root, executable, exit_code=3)
    config_source = _verify_file_hash(strategy_root, config, exit_code=3)
    try:
        tree = ast.parse(executable_source.body.decode("utf-8"))
        class_names = {
            node.name for node in tree.body if isinstance(node, ast.ClassDef)
        }
    except (UnicodeDecodeError, SyntaxError):
        _fail(3, "selected_executable_unreadable")
    if {SELECTED_EXECUTABLE_CLASS, SELECTED_CONFIG_CLASS} - class_names:
        _fail(3, "selected_class_missing")
    try:
        config_data = yaml.safe_load(config_source.body.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError):
        _fail(3, "selected_config_unreadable")
    if not isinstance(config_data, dict):
        _fail(3, "selected_config_unreadable")
    if (
        config_data.get("strategy_path") != SELECTED_DECLARED_STRATEGY
        or config_data.get("config_path") != SELECTED_DECLARED_CONFIG
    ):
        _fail(3, "selected_config_binding_mismatch")


def _verify_upstream_identity(pristine_root: Path, upstream: dict[str, Any]) -> None:
    if not pristine_root.is_dir():
        _fail(7, "pristine_root_unavailable")
    try:
        remote = _actual_remote(
            _pristine_git_text(pristine_root, "remote", "get-url", "origin"),
        )
        commit = _pristine_git_text(pristine_root, "rev-parse", "HEAD")
        tree = _pristine_git_text(pristine_root, "rev-parse", "HEAD^{tree}")
        tag_commit = _pristine_git_text(
            pristine_root,
            "rev-parse",
            f"refs/tags/{upstream['tag']}^{{commit}}",
        )
        status = _pristine_git_text(
            pristine_root,
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        )
    except CheckFailure as failure:
        if failure.exit_code == 3:
            _fail(4, "pristine_identity_mismatch")
        raise
    except UnicodeDecodeError:
        _fail(7, "pristine_evidence_unreadable")
    if (
        remote != upstream["remote"]
        or commit != upstream["commit"]
        or tree != upstream["tree"]
        or tag_commit != upstream["commit"]
        or status
    ):
        _fail(4, "pristine_identity_mismatch")


def _verify_core(
    platform_root: Path,
    pristine_root: Path,
    core: dict[str, Any],
) -> None:
    _verify_upstream_identity(pristine_root, core["upstream"])
    audit_script = _verify_file_hash(platform_root, core["audit_script"], exit_code=4)
    register = _verify_file_hash(platform_root, core["patch_register"], exit_code=4)
    try:
        with tempfile.TemporaryDirectory(prefix="ntv4-patch-audit-") as temporary:
            temporary_root = Path(temporary)
            audit_path = temporary_root / "audit.py"
            register_path = temporary_root / "PATCH_REGISTER.md"
            audit_path.write_bytes(audit_script.body)
            register_path.write_bytes(register.body)
            result = subprocess.run(
                [
                    sys.executable,
                    str(audit_path),
                    "--check",
                    "--pristine-root",
                    str(pristine_root),
                    "--fork-root",
                    str(platform_root / "nautilus_core"),
                    "--register",
                    str(register_path),
                    "--upstream-remote",
                    core["upstream"]["remote"],
                    "--upstream-tag",
                    core["upstream"]["tag"],
                    "--upstream-commit",
                    core["upstream"]["commit"],
                    "--upstream-tree",
                    core["upstream"]["tree"],
                ],
                cwd=platform_root,
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )
    except (OSError, subprocess.TimeoutExpired):
        _fail(7, "patch_audit_unavailable")
    if result.returncode == 7:
        _fail(7, "patch_audit_unavailable")
    if result.returncode != 0:
        _fail(4, "patch_audit_mismatch")
    expected_digest = core["patch_register"]["delta_sha256"]
    if f"delta_sha256={expected_digest}" not in result.stdout:
        _fail(4, "patch_delta_mismatch")


def _discover_lockfiles(root: Path) -> set[str]:
    names = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock"}
    result: set[str] = set()
    try:
        for candidate in root.rglob("*"):
            if ".git" in candidate.parts or not candidate.is_file():
                continue
            if candidate.name.endswith(".lock") or candidate.name in names:
                relative = candidate.relative_to(root).as_posix()
                if relative != "config/v4/fleet.lock.yaml":
                    result.add(relative)
    except OSError:
        _fail(7, "lockfile_inventory_unavailable")
    return result


def _discover_migration_files(root: Path, migration_root: str) -> set[str]:
    files = _discover_regular_files(root, migration_root)
    alembic_ini = f"{migration_root}/alembic.ini"
    if alembic_ini not in files:
        _fail(5, "migration_inventory_mismatch")
    return {
        relative
        for relative in files
        if relative == alembic_ini
        or (relative.endswith(".py") and "/__pycache__/" not in relative)
    }


def _discover_regular_files(root: Path, relative_root: str) -> set[str]:
    try:
        repository_root = root.resolve(strict=True)
        base = root.joinpath(*PurePosixPath(relative_root).parts)
        base_metadata = base.lstat()
        base_resolved = base.resolve(strict=True)
    except OSError:
        _fail(7, "material_inventory_unavailable")
    if (
        stat.S_ISLNK(base_metadata.st_mode)
        or not stat.S_ISDIR(base_metadata.st_mode)
        or not base_resolved.is_relative_to(repository_root)
    ):
        _fail(5, "material_root_invalid")

    def traversal_error(_error: OSError) -> None:
        _fail(7, "material_inventory_unavailable")

    result: set[str] = set()
    try:
        for directory, dirnames, filenames in os.walk(
            base,
            topdown=True,
            onerror=traversal_error,
            followlinks=False,
        ):
            directory_path = Path(directory)
            dirnames.sort()
            filenames.sort()
            for name in dirnames:
                metadata = (directory_path / name).lstat()
                if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
                    _fail(5, "material_non_regular_path")
            for name in filenames:
                candidate = directory_path / name
                metadata = candidate.lstat()
                if not stat.S_ISREG(metadata.st_mode):
                    _fail(5, "material_non_regular_path")
                result.add(candidate.relative_to(root).as_posix())
    except CheckFailure:
        raise
    except OSError:
        _fail(7, "material_inventory_unavailable")
    return result


def _migration_head(
    paths: Iterable[str],
    sources: Mapping[str, bytes],
    *,
    required_revision: str | None = None,
) -> str:
    revisions: dict[str, str | tuple[str, ...] | None] = {}
    for relative in paths:
        if "/versions/" not in relative or not relative.endswith(".py"):
            continue
        try:
            tree = ast.parse(sources[relative].decode("utf-8"))
        except (KeyError, UnicodeDecodeError, SyntaxError):
            _fail(5, "migration_parse")
        values: dict[str, Any] = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Name) and target.id in {
                    "revision",
                    "down_revision",
                }:
                    try:
                        values[target.id] = ast.literal_eval(node.value)
                    except (ValueError, TypeError, SyntaxError):
                        _fail(5, "migration_parse")
        revision = values.get("revision")
        down_revision = values.get("down_revision")
        if not isinstance(revision, str) or not revision or revision in revisions:
            _fail(5, "migration_graph")
        if down_revision is not None and not isinstance(down_revision, (str, tuple)):
            _fail(5, "migration_graph")
        revisions[revision] = down_revision
    parents: set[str] = set()
    for down_revision in revisions.values():
        if isinstance(down_revision, str):
            parents.add(down_revision)
        elif isinstance(down_revision, tuple):
            if not all(isinstance(item, str) for item in down_revision):
                _fail(5, "migration_graph")
            parents.update(down_revision)
    if not parents.issubset(revisions):
        _fail(5, "migration_graph")
    if required_revision is not None and required_revision not in revisions:
        _fail(5, "migration_graph")
    heads = set(revisions) - parents
    if len(heads) != 1:
        _fail(5, "migration_graph")
    return next(iter(heads))


def _verify_materials(platform_root: Path, materials: dict[str, Any]) -> None:
    configuration_paths = {item["path"] for item in materials["configurations"]}
    if configuration_paths != EXPECTED_CONFIGURATION_PATHS:
        _fail(5, "configuration_inventory_mismatch")
    for record in materials["configurations"]:
        _verify_file_hash(platform_root, record, exit_code=5)

    expected_lockfiles = {item["path"] for item in materials["lockfiles"]}
    if expected_lockfiles != _discover_lockfiles(platform_root):
        _fail(5, "lockfile_inventory_mismatch")
    for record in materials["lockfiles"]:
        _verify_file_hash(platform_root, record, exit_code=5)

    migrations = materials["migrations"]
    compatibility = migrations["compatibility"]
    if (
        compatibility["baseline_revision"] != "001_baseline"
        or compatibility["compose_project"] != "ntv4-m2a-validation"
        or compatibility["scope"] != "disposable_validation_only"
        or compatibility["target_revision"] != migrations["head"]
        or compatibility["validated_path"] != "existing_v3_fresh_init"
        or compatibility["postgres_init_file_count"]
        != len(materials["postgres_init"]["files"])
    ):
        _fail(5, "migration_compatibility_mismatch")
    expected_migrations = {item["path"] for item in migrations["files"]}
    actual_migrations = _discover_migration_files(platform_root, migrations["root"])
    if expected_migrations != actual_migrations:
        _fail(5, "migration_inventory_mismatch")
    migration_sources = {
        record["path"]: _verify_file_hash(
            platform_root,
            record,
            exit_code=5,
        ).body
        for record in migrations["files"]
    }
    if (
        _migration_head(
            actual_migrations,
            migration_sources,
            required_revision=compatibility["baseline_revision"],
        )
        != migrations["head"]
    ):
        _fail(5, "migration_head_mismatch")

    postgres_init = materials["postgres_init"]
    if postgres_init["root"] != POSTGRES_INIT_ROOT:
        _fail(5, "postgres_init_root_mismatch")
    expected_postgres_init = {item["path"] for item in postgres_init["files"]}
    actual_postgres_init = _discover_regular_files(
        platform_root,
        postgres_init["root"],
    )
    if expected_postgres_init != actual_postgres_init:
        _fail(5, "postgres_init_inventory_mismatch")
    for record in postgres_init["files"]:
        _verify_file_hash(platform_root, record, exit_code=5)


def _is_configured_identity_text(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    upper_value = value.upper()
    return (
        value not in {"not_configured", "unavailable"}
        and "PLACEHOLDER" not in upper_value
        and "REQUIRED_INDEPENDENT_REVIEWER_LOGIN" not in upper_value
        and "REQUIRED_DESIGNATED_DEPLOYER_LOGIN" not in upper_value
        and value == value.strip()
        and 3 <= len(value) <= 512
        and all(
            character.isprintable() and not character.isspace() for character in value
        )
    )


def _is_configured_github_identity(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"database_id", "login"}
        and isinstance(value["database_id"], int)
        and not isinstance(value["database_id"], bool)
        and value["database_id"] > 0
        and _is_configured_identity_text(value["login"])
    )


def _governance_json_file(
    platform_root: Path,
    record: dict[str, Any],
    *,
    canonical: bool,
) -> dict[str, Any]:
    if set(record) != {"path", "sha256"}:
        _fail(6, "github_governance_evidence_invalid")
    path_value = record["path"]
    digest_value = record["sha256"]
    if not isinstance(path_value, str) or not isinstance(digest_value, str):
        _fail(6, "github_governance_evidence_invalid")
    parsed_path = PurePosixPath(path_value)
    if (
        parsed_path.is_absolute()
        or path_value != parsed_path.as_posix()
        or any(part in {"", ".", ".."} for part in parsed_path.parts)
        or "\\" in path_value
        or SHA64.fullmatch(digest_value) is None
    ):
        _fail(6, "github_governance_evidence_invalid")
    try:
        root = platform_root.resolve(strict=True)
        path = platform_root.joinpath(*parsed_path.parts)
        resolved = path.resolve(strict=True)
        raw = path.read_bytes()
    except OSError:
        _fail(6, "github_governance_evidence_invalid")
    if (
        path.is_symlink()
        or not resolved.is_relative_to(root)
        or not resolved.is_file()
        or len(raw) > 1024 * 1024
        or raw.startswith(b"\xef\xbb\xbf")
        or hashlib.sha256(raw).hexdigest() != digest_value
    ):
        _fail(6, "github_governance_evidence_invalid")

    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value: dict[str, Any] = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("duplicate JSON key")
            value[key] = item
        return value

    try:
        decoded = raw.decode("utf-8")
        value = json.loads(decoded, object_pairs_hook=unique_object)
        if not isinstance(value, dict):
            raise ValueError("mapping required")
        _validate_json_subset(value)
        if canonical and raw != rfc8785_canonical_json(value):
            raise ValueError("noncanonical JSON")
    except (CheckFailure, UnicodeDecodeError, ValueError, json.JSONDecodeError):
        _fail(6, "github_governance_evidence_invalid")
    return value


def _platform_repository_name(platform_remote: str) -> str:
    try:
        parsed = urlsplit(platform_remote)
    except ValueError:
        _fail(6, "github_governance_evidence_invalid")
    repository = parsed.path.strip("/")
    if repository.endswith(".git"):
        repository = repository[:-4]
    if repository.count("/") != 1:
        _fail(6, "github_governance_evidence_invalid")
    return repository


def _validate_ruleset_payload(
    path: str,
    payload: dict[str, Any],
    deployer: dict[str, Any],
) -> None:
    if set(payload) != {
        "bypass_actors",
        "conditions",
        "enforcement",
        "name",
        "rules",
        "target",
    }:
        _fail(6, "github_governance_evidence_invalid")
    conditions = payload.get("conditions")
    if not isinstance(conditions, dict) or set(conditions) != {"ref_name"}:
        _fail(6, "github_governance_evidence_invalid")
    ref_name = conditions["ref_name"]
    if (
        not isinstance(ref_name, dict)
        or set(ref_name) != {"exclude", "include"}
        or ref_name["exclude"] != []
        or not isinstance(ref_name["include"], list)
        or not all(isinstance(value, str) for value in ref_name["include"])
    ):
        _fail(6, "github_governance_evidence_invalid")
    rules = payload.get("rules")
    if not isinstance(rules, list) or not all(isinstance(rule, dict) for rule in rules):
        _fail(6, "github_governance_evidence_invalid")

    if path.endswith("branch-ruleset.json"):
        if (
            payload["target"] != "branch"
            or payload["enforcement"] != "active"
            or payload["bypass_actors"] != []
            or set(ref_name["include"]) != REQUIRED_BRANCH_REFS
        ):
            _fail(6, "github_governance_evidence_invalid")
        rules_by_type = {
            rule.get("type"): rule.get("parameters") for rule in rules
        }
        if set(rules_by_type) != {
            "deletion",
            "non_fast_forward",
            "pull_request",
            "required_status_checks",
        } or len(rules) != len(rules_by_type):
            _fail(6, "github_governance_evidence_invalid")
        pull_request = rules_by_type["pull_request"]
        if pull_request != REQUIRED_PULL_REQUEST_PARAMETERS:
            _fail(6, "github_governance_evidence_invalid")
        required_checks = rules_by_type["required_status_checks"]
        if (
            not isinstance(required_checks, dict)
            or set(required_checks)
            != {
                "do_not_enforce_on_create",
                "required_status_checks",
                "strict_required_status_checks_policy",
            }
            or required_checks["do_not_enforce_on_create"] is not False
            or required_checks["strict_required_status_checks_policy"] is not True
            or not isinstance(required_checks.get("required_status_checks"), list)
            or len(required_checks["required_status_checks"])
            != len(REQUIRED_STATUS_CHECKS)
            or any(
                not isinstance(check, dict)
                or set(check) != {"context", "integration_id"}
                or not isinstance(check["context"], str)
                for check in required_checks["required_status_checks"]
            )
            or {
                (check["context"], check["integration_id"])
                for check in required_checks["required_status_checks"]
            }
            != REQUIRED_STATUS_CHECKS
        ):
            _fail(6, "github_governance_evidence_invalid")
        return

    expected_tags = {"refs/tags/v3.*", "refs/tags/v4.*"}
    if payload["target"] != "tag" or set(ref_name["include"]) != expected_tags:
        _fail(6, "github_governance_evidence_invalid")
    if path.endswith("tag-creation-ruleset.json"):
        if (
            payload["enforcement"] != "active"
            or payload["rules"] != [{"type": "creation"}]
            or payload["bypass_actors"]
            != [
                {
                    "actor_id": deployer["database_id"],
                    "actor_type": "User",
                    "bypass_mode": "always",
                }
            ]
        ):
            _fail(6, "github_governance_evidence_invalid")
        return
    if path.endswith("tag-immutability-ruleset.json"):
        if (
            payload["enforcement"] != "active"
            or payload["bypass_actors"] != []
            or payload["rules"]
            != [
                {"type": "deletion"},
                {
                    "parameters": {"update_allows_fetch_and_merge": False},
                    "type": "update",
                },
                {"type": "required_signatures"},
            ]
        ):
            _fail(6, "github_governance_evidence_invalid")
        return
    _fail(6, "github_governance_evidence_invalid")


def _verify_github_governance_evidence(
    lock: dict[str, Any],
    platform_root: Path,
) -> None:
    trust = lock["trust"]
    authorities = trust["lock_authorities"]
    deployer = authorities["designated_deployer"]
    reviewer = authorities["required_reviewer"]
    protected_refs = trust["protected_refs"]
    after_evidence = protected_refs["after_evidence"]
    evidence = _governance_json_file(
        platform_root,
        after_evidence,
        canonical=True,
    )
    if set(evidence) != {
        "codeowners",
        "identities",
        "release_environment",
        "repository",
        "rulesets",
        "schema_version",
        "settings",
    } or evidence["schema_version"] != GOVERNANCE_EVIDENCE_SCHEMA:
        _fail(6, "github_governance_evidence_invalid")

    repository_name = _platform_repository_name(lock["sources"]["platform"]["remote"])
    repository = evidence["repository"]
    if (
        not isinstance(repository, dict)
        or set(repository)
        != {"database_id", "default_branch", "full_name", "visibility"}
        or repository["database_id"] != protected_refs["repository_id"]
        or not isinstance(repository["database_id"], int)
        or isinstance(repository["database_id"], bool)
        or repository["database_id"] < 1
        or repository["full_name"] != repository_name
        or repository["default_branch"] != "main"
        or repository["visibility"] != "public"
    ):
        _fail(6, "github_governance_evidence_invalid")
    identities = evidence.get("identities")
    if (
        not isinstance(identities, dict)
        or set(identities) != {"designated_deployer", "required_reviewer"}
        or identities["designated_deployer"] != deployer
        or not isinstance(identities["required_reviewer"], dict)
        or set(identities["required_reviewer"])
        != {"database_id", "effective_repository_permission", "login"}
        or identities["required_reviewer"]["database_id"]
        != reviewer["database_id"]
        or identities["required_reviewer"]["login"] != reviewer["login"]
        or identities["required_reviewer"]["effective_repository_permission"]
        not in {"write", "admin"}
    ):
        _fail(6, "github_governance_evidence_invalid")

    settings = evidence["settings"]
    if not isinstance(settings, dict) or set(settings) != {
        "actions",
        "immutable_releases",
        "merge_methods",
        "policy_path",
        "policy_sha256",
        "security_and_analysis",
    }:
        _fail(6, "github_governance_evidence_invalid")
    if settings["policy_path"] != GOVERNANCE_POLICY_PATH:
        _fail(6, "github_governance_evidence_invalid")
    policy = _governance_json_file(
        platform_root,
        {"path": settings["policy_path"], "sha256": settings["policy_sha256"]},
        canonical=False,
    )
    expected_policy_keys = {
        "actions",
        "codeowners",
        "default_branch",
        "governance_drill",
        "immutable_releases",
        "independent_reviewer",
        "merge_methods",
        "release_environment",
        "repository",
        "schema_version",
        "security_and_analysis",
        "tag_creation_authority",
        "tag_signature_semantics",
        "unresolved_fields",
        "visibility",
    }
    if (
        set(policy) != expected_policy_keys
        or policy["schema_version"] != GOVERNANCE_POLICY_SCHEMA
        or policy["repository"] != repository_name
        or policy["default_branch"] != repository["default_branch"]
        or policy["visibility"] != repository["visibility"]
        or policy["immutable_releases"] is not True
        or policy["actions"] != APPROVED_ACTION_SETTINGS
        or policy["merge_methods"] != APPROVED_MERGE_SETTINGS
        or policy["security_and_analysis"] != APPROVED_SECURITY_SETTINGS
        or policy["unresolved_fields"] != []
        or policy["codeowners"]
        != {"required_reviewer_login": reviewer["login"]}
        or policy["tag_creation_authority"]
        != {
            "actor_id": deployer["database_id"],
            "actor_type": "User",
            "login": deployer["login"],
            "state": "configured",
        }
        or policy["independent_reviewer"]
        != {
            "actor_id": reviewer["database_id"],
            "actor_type": "User",
            "login": reviewer["login"],
            "minimum_repository_permission": "write",
            "state": "configured",
        }
        or policy["tag_signature_semantics"]
        != {
            "annotated_tag_object_signature": "not_verified",
            "governance_drill_proves": [
                "controlled_creation",
                "unsigned_target_commit_denial",
            ],
            "release_blocker": "annotated_tag_signature_not_verified",
            "required_signatures_rule_scope": "target_commit",
            "v3_prepare_ancestry_proof": "maintenance/v3",
        }
        or policy["governance_drill"] != APPROVED_GOVERNANCE_DRILL
        or settings["actions"] != APPROVED_ACTION_SETTINGS
        or settings["actions"] != policy["actions"]
        or settings["immutable_releases"] != policy["immutable_releases"]
        or settings["merge_methods"] != APPROVED_MERGE_SETTINGS
        or settings["merge_methods"] != policy["merge_methods"]
        or settings["security_and_analysis"] != APPROVED_SECURITY_SETTINGS
        or settings["security_and_analysis"] != policy["security_and_analysis"]
    ):
        _fail(6, "github_governance_evidence_invalid")

    codeowners = evidence["codeowners"]
    if (
        not isinstance(codeowners, dict)
        or set(codeowners) != {"path", "required_reviewer_login", "sha256"}
        or codeowners["path"] != GOVERNANCE_CODEOWNERS_PATH
        or codeowners["required_reviewer_login"] != reviewer["login"]
    ):
        _fail(6, "github_governance_evidence_invalid")
    try:
        codeowners_file = _read_confined_file(
            platform_root,
            codeowners["path"],
            exit_code=6,
        )
        codeowners_bytes = codeowners_file.body
        codeowners_text = codeowners_bytes.decode("utf-8")
    except (CheckFailure, OSError, UnicodeDecodeError):
        _fail(6, "github_governance_evidence_invalid")
    owner_rules = [
        line.split()
        for line in codeowners_text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    owner_paths = [parts[0] for parts in owner_rules if parts]
    if (
        SHA64.fullmatch(codeowners["sha256"]) is None
        or hashlib.sha256(codeowners_bytes).hexdigest() != codeowners["sha256"]
        or not owner_rules
        or len(owner_paths) != len(REQUIRED_CODEOWNER_PATHS)
        or set(owner_paths) != REQUIRED_CODEOWNER_PATHS
        or any(parts[1:] != [f"@{reviewer['login']}"] for parts in owner_rules)
    ):
        _fail(6, "github_governance_evidence_invalid")

    expected_environment = {
        "can_admins_bypass": False,
        "deployment_branch_policies": [{"name": "v3.*", "type": "tag"}],
        "deployment_branch_policy": {
            "custom_branch_policies": True,
            "protected_branches": False,
        },
        "name": "release",
        "prevent_self_review": True,
        "reviewer": reviewer,
    }
    policy_environment = {
        **policy["release_environment"],
        "name": "release",
        "reviewer": reviewer,
    }
    policy_environment.pop("reviewer_login", None)
    if (
        evidence["release_environment"] != expected_environment
        or policy_environment != expected_environment
        or policy["release_environment"].get("reviewer_login") != reviewer["login"]
    ):
        _fail(6, "github_governance_evidence_invalid")

    ruleset_records = evidence["rulesets"]
    if not isinstance(ruleset_records, list) or len(ruleset_records) != 3:
        _fail(6, "github_governance_evidence_invalid")
    paths: set[str] = set()
    database_ids: set[int] = set()
    for record in ruleset_records:
        if not isinstance(record, dict) or set(record) != {
            "database_id",
            "path",
            "sha256",
        }:
            _fail(6, "github_governance_evidence_invalid")
        database_id = record["database_id"]
        if (
            not isinstance(database_id, int)
            or isinstance(database_id, bool)
            or database_id < 1
        ):
            _fail(6, "github_governance_evidence_invalid")
        paths.add(record["path"])
        database_ids.add(database_id)
        payload = _governance_json_file(
            platform_root,
            {"path": record["path"], "sha256": record["sha256"]},
            canonical=False,
        )
        _validate_ruleset_payload(record["path"], payload, deployer)
    if paths != GOVERNANCE_RULESET_PATHS or len(database_ids) != 3:
        _fail(6, "github_governance_evidence_invalid")


def _verify_image_and_trust(
    lock: dict[str, Any],
    platform_root: Path,
) -> tuple[bool, str]:
    eligibility = lock["eligibility"]
    unconfigured_governance_blockers = [
        "annotated_tag_signature_not_verified",
        "lock_authorities_not_configured",
        "oci_images_not_built",
        "oci_sbom_attestation_roots_not_configured",
        "protected_refs_not_verified",
        "release_manifest_signer_not_configured",
    ]
    configured_governance_blockers = [
        "annotated_tag_signature_not_verified",
        "oci_images_not_built",
        "oci_sbom_attestation_roots_not_configured",
        "release_manifest_signer_not_configured",
    ]
    trust = lock["trust"]
    if eligibility["declared"] == "development_only":
        if tuple(eligibility["blocking_reasons"]) not in {
            tuple(unconfigured_governance_blockers),
            tuple(configured_governance_blockers),
        }:
            _fail(6, "release_blockers_mismatch")
        for image in lock["images"]:
            if (
                image["digest"] != "not_built"
                or image["sbom"] != {"sha256": "not_built", "state": "not_built"}
                or image["attestation"]
                != {
                    "predicate_type": "not_configured",
                    "signer_identity": "not_configured",
                    "state": "not_built",
                }
            ):
                _fail(6, "image_evidence_invalid")
        if trust["manifest_signer"] != {
            "identity": "not_configured",
            "state": "not_configured",
        }:
            _fail(6, "manifest_signer_unverified")
        if trust["oci_attestation_roots"] != {
            "state": "not_configured",
            "trusted_identities": [],
        }:
            _fail(6, "attestation_roots_unverified")
        authorities = trust["lock_authorities"]
        protected_refs = trust["protected_refs"]
        if eligibility["blocking_reasons"] == unconfigured_governance_blockers:
            if authorities != {
                "designated_deployer": {
                    "database_id": None,
                    "login": "not_configured",
                },
                "required_reviewer": {
                    "database_id": None,
                    "login": "not_configured",
                },
                "state": "not_configured",
            }:
                _fail(6, "lock_authority_unverified")
            if protected_refs != {
                "after_evidence": {
                    "path": "unavailable",
                    "sha256": "unavailable",
                },
                "repository_id": "unavailable",
                "state": "unverified",
            }:
                _fail(6, "protected_refs_unverified")
        else:
            deployer = authorities["designated_deployer"]
            reviewer = authorities["required_reviewer"]
            if (
                authorities["state"] != "configured"
                or not _is_configured_github_identity(deployer)
                or not _is_configured_github_identity(reviewer)
                or deployer["database_id"] == reviewer["database_id"]
                or deployer["login"] == reviewer["login"]
            ):
                _fail(6, "lock_authority_unverified")
            if (
                protected_refs["state"] != "verified"
                or not isinstance(protected_refs["repository_id"], int)
                or isinstance(protected_refs["repository_id"], bool)
                or protected_refs["repository_id"] < 1
                or not isinstance(protected_refs["after_evidence"], dict)
            ):
                _fail(6, "protected_refs_unverified")
            _verify_github_governance_evidence(lock, platform_root)
        return False, "not_built"

    if eligibility["declared"] != "release_eligible":
        _fail(6, "release_eligibility_invalid")
    if eligibility["blocking_reasons"]:
        _fail(6, "release_blockers_mismatch")
    if any(
        parity["required"] and parity["status"] != "reviewed_complete"
        for parity in (
            target["real_engine_parity"]
            for target in lock["validation_targets"].values()
        )
    ):
        _fail(6, "required_real_engine_parity_incomplete")
    overlay = lock["sources"]["platform"]["development_overlay"]
    if overlay["files"] or overlay["self_lock_path"] is not None:
        _fail(6, "release_source_overlay_declared")

    authorities = trust["lock_authorities"]
    deployer = authorities["designated_deployer"]
    reviewer = authorities["required_reviewer"]
    if (
        authorities["state"] != "configured"
        or not _is_configured_github_identity(deployer)
        or not _is_configured_github_identity(reviewer)
        or deployer["database_id"] == reviewer["database_id"]
        or deployer["login"] == reviewer["login"]
    ):
        _fail(6, "lock_authority_unverified")

    manifest_signer = trust["manifest_signer"]
    signer_identity = manifest_signer["identity"]
    if (
        manifest_signer["state"] != "configured"
        or not _is_configured_identity_text(signer_identity)
    ):
        _fail(6, "manifest_signer_unverified")

    roots = trust["oci_attestation_roots"]
    trusted_identities = roots["trusted_identities"]
    if (
        roots["state"] != "configured"
        or not trusted_identities
        or signer_identity not in trusted_identities
        or any(
            not _is_configured_identity_text(identity)
            for identity in trusted_identities
        )
    ):
        _fail(6, "attestation_roots_unverified")

    protected_refs = trust["protected_refs"]
    if (
        protected_refs["state"] != "verified"
        or not isinstance(protected_refs["repository_id"], int)
        or isinstance(protected_refs["repository_id"], bool)
        or protected_refs["repository_id"] < 1
        or not isinstance(protected_refs["after_evidence"], dict)
    ):
        _fail(6, "protected_refs_unverified")
    _verify_github_governance_evidence(lock, platform_root)

    for image in lock["images"]:
        attestation = image["attestation"]
        if (
            IMMUTABLE_SHA256.fullmatch(image["digest"]) is None
            or SHA64.fullmatch(image["sbom"]["sha256"]) is None
            or image["sbom"]["state"] != "verified"
            or attestation["predicate_type"] != "https://slsa.dev/provenance/v1"
            or attestation["signer_identity"] != signer_identity
            or attestation["state"] != "verified"
        ):
            _fail(6, "image_evidence_invalid")
    _fail(6, "annotated_tag_signature_unverified")


def verify_checked_repository_artifacts(
    lock_path: Path,
    repository_root: Path,
) -> CheckedArtifactSummary:
    try:
        root_resolved = repository_root.resolve(strict=True)
        checked_lock = repository_root.joinpath(*PurePosixPath(CHECKED_LOCK_PATH).parts)
        checked_lock_resolved = checked_lock.resolve(strict=True)
        provided_lock_resolved = lock_path.resolve(strict=True)
    except OSError:
        _fail(7, "checked_lock_unavailable")
    if (
        checked_lock.is_symlink()
        or checked_lock_resolved != provided_lock_resolved
        or not checked_lock_resolved.is_relative_to(root_resolved)
    ):
        _fail(2, "checked_lock_path_mismatch")

    lock, canonical_digest = load_checked_yaml(checked_lock)
    validate_schema(lock)
    overlay = lock["sources"]["platform"]["development_overlay"]
    if (
        lock["eligibility"]["declared"] == "development_only"
        and overlay["self_lock_path"] != CHECKED_LOCK_PATH
    ):
        _fail(2, "checked_lock_self_exception_mismatch")

    overlay_records = {record["path"]: record for record in overlay["files"]}
    core = lock["nautilus_core"]
    required_overlay_bindings = [
        {
            "path": CHECKED_PLAN_PATH,
            "sha256": lock["metadata"]["candidate_plan_sha256"],
        },
        core["audit_script"],
        core["patch_register"],
        *lock["materials"]["configurations"],
        *(
            record
            for target in lock["validation_targets"].values()
            for record in target["adapter_files"]
        ),
    ]
    for record in required_overlay_bindings:
        if overlay_records.get(record["path"]) != {
            "path": record["path"],
            "sha256": record["sha256"],
        }:
            _fail(2, "checked_artifact_binding_mismatch")

    for record in overlay["files"]:
        _verify_file_hash(repository_root, record, exit_code=3)
    _verify_storage_profile(repository_root, overlay["storage_profile"])
    _verify_running_verifier(
        repository_root,
        lock["sources"]["platform"],
        require_overlay_binding=(lock["eligibility"]["declared"] == "development_only"),
    )
    _verify_file_hash(
        repository_root,
        {
            "path": CHECKED_PLAN_PATH,
            "sha256": lock["metadata"]["candidate_plan_sha256"],
        },
        exit_code=5,
    )
    _verify_file_hash(repository_root, core["audit_script"], exit_code=4)
    patch_summary = verify_checked_patch_register(repository_root, core)
    _verify_materials(repository_root, lock["materials"])
    _verify_image_and_trust(lock, repository_root)
    return CheckedArtifactSummary(
        canonical_sha256=canonical_digest,
        patch_delta_sha256=patch_summary.delta_sha256,
        patch_counts=patch_summary.counts,
        patch_total=patch_summary.total,
        validation_target_count=len(lock["validation_targets"]),
    )


def verify(
    lock_path: Path,
    platform_root: Path,
    strategy_root: Path,
    validation_strategy_root: Path,
    comparison_strategy_root: Path,
    pristine_root: Path,
) -> tuple[str, bool, str]:
    lock, canonical_digest = load_checked_yaml(lock_path)
    validate_schema(lock)

    platform = lock["sources"]["platform"]
    strategy = lock["sources"]["strategy"]
    _verify_git_source(
        platform_root,
        platform,
        allow_declared_overlay=lock["eligibility"]["declared"] == "development_only",
    )
    _verify_running_verifier(
        platform_root,
        platform,
        require_overlay_binding=(lock["eligibility"]["declared"] == "development_only"),
    )
    _verify_storage_profile(
        platform_root,
        platform["development_overlay"]["storage_profile"],
    )
    platform_python_sources = _snapshot_platform_python_sources(platform_root)
    _verify_git_source(strategy_root, strategy)
    _verify_selected_strategy(strategy_root, lock["selected_strategy"])
    for target in lock["validation_targets"].values():
        _verify_validation_target(
            platform_root,
            validation_strategy_root,
            target,
            platform_python_sources,
        )
    for comparison_binding in lock["validation_comparisons"].values():
        _verify_comparison_binding(
            comparison_strategy_root,
            comparison_binding,
        )
    _verify_core(platform_root, pristine_root, lock["nautilus_core"])
    _verify_materials(platform_root, lock["materials"])
    release_eligible, image_state = _verify_image_and_trust(lock, platform_root)
    return canonical_digest, release_eligible, image_state


def _parser() -> argparse.ArgumentParser:
    repository_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument(
        "--lock",
        type=Path,
        default=repository_root / "config" / "v4" / "fleet.lock.yaml",
    )
    parser.add_argument("--platform-root", type=Path, default=repository_root)
    parser.add_argument(
        "--strategy-root",
        type=Path,
        default=Path(
            "/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/"
            "source-strategies-main-dabda68",
        ),
    )
    parser.add_argument(
        "--pristine-root",
        type=Path,
        default=Path(
            "/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/"
            "upstream-nautilus-v1.224.0",
        ),
    )
    parser.add_argument(
        "--validation-strategy-root",
        type=Path,
        default=Path(
            "/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-observer",
        ),
    )
    parser.add_argument(
        "--comparison-strategy-root",
        type=Path,
        default=Path(
            "/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-deployed-observer",
        ),
    )
    parser.add_argument("--require-release", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        canonical_digest, release_eligible, image_state = verify(
            arguments.lock,
            arguments.platform_root,
            arguments.strategy_root,
            arguments.validation_strategy_root,
            arguments.comparison_strategy_root,
            arguments.pristine_root,
        )
    except CheckFailure as failure:
        label = EXIT_LABELS[failure.exit_code]
        print(f"FAIL[{failure.exit_code}] {label} reason={failure.reason}")
        return failure.exit_code
    except Exception:
        print("FAIL[7] unavailable I/O/evidence reason=internal_verification_error")
        return 7

    if arguments.require_release and not release_eligible:
        print(
            "FAIL[6] image/SBOM/attestation reason=release_evidence_incomplete "
            "release_eligible=false",
        )
        return 6
    print(
        "DEVELOPMENT_CHECK_OK "
        f"release_eligible={'true' if release_eligible else 'false'} "
        f"images={image_state} canonical_sha256={canonical_digest}",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
