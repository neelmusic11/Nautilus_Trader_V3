#!/usr/bin/env python3
"""Reviewed, credential-free entry point for the V4 M2B validation stages.

The checked manifest selects only reviewed symbolic IDs.  This command never
accepts strategy parameters, symbols, engine settings, or executable paths.
External acquisition remains a separately authorized operation; every other
stage runs with process-level socket creation and name resolution disabled.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import importlib.util
import os
from pathlib import Path
import socket
import sys
from types import MappingProxyType
from typing import TextIO, TypeVar

import yaml


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ntv4.validation.canonical import (  # noqa: E402
    canonical_json_bytes,
    load_json_strict,
    require_canonical_utc_timestamp,
    require_sha256,
)
from ntv4.validation.acquisition import (  # noqa: E402
    AcquisitionStoragePolicy,
    StagingArtifactStore,
    coordinate_acquisition,
)
from ntv4.validation.adapters import (  # noqa: E402
    build_attested_adapter_registry,
)
from ntv4.validation.config import (  # noqa: E402
    OperatorManifest,
    load_operator_manifest,
)
from ntv4.validation.contracts import DataRequirements  # noqa: E402
from ntv4.validation.coverage import (  # noqa: E402
    BarObservation,
    CoverageResourceBudget,
    DiskPreflightPolicy,
    FirstPublicBarEvidence,
    RemoteArtifactEstimateTarget,
    assess_exact_coverage,
    run_disk_preflight,
)
from ntv4.validation.outcomes import OutcomeCode  # noqa: E402
from ntv4.validation.providers.binance_spot_public import (  # noqa: E402
    BINANCE_ADAPTER_ID,
    BINANCE_SPOT_INFO,
    BINANCE_SPOT_KLINES,
    DEFAULT_ARCHIVE_RESOURCE_LIMITS,
    MAX_CHECKSUM_RESPONSE_BYTES,
    MAX_EXCHANGE_INFO_RESPONSE_BYTES,
    MAX_REST_RESPONSE_BYTES,
    BinanceSpotPublicAdapter,
    RawHttpResponse,
    checksum_url,
    validate_archive_url,
)
from ntv4.validation.registry import (  # noqa: E402
    FactoryRegistration,
    ReviewedRegistry,
    SourceLock,
)
from ntv4.validation.window import (  # noqa: E402
    ResolvedWindow,
    WindowMode,
    resolve_window,
)


DEFAULT_MANIFEST = REPO_ROOT / "config/v4/validation/s11.yaml"
DEFAULT_FLEET_LOCK = REPO_ROOT / "config/v4/fleet.lock.yaml"
UPSTREAM_LOCK = REPO_ROOT / "config/v4/validation/upstream/binance-public.lock.json"
PROVIDER_SOURCE = REPO_ROOT / "ntv4/validation/providers/binance_spot_public.py"
INHERITED_MINIMUM_FREE_AFTER_BYTES = 25_000_000_000
GATE_NAME = "m2b-p1y-qualification"

STRATEGY_ADAPTER_ID = "s11_ns4dca/v1"
PROVIDER_ADAPTER_ID = "binance_spot_public/v1"
MANIFEST_POLICY_ID = "binance_archive_daily_rest/v1"
PROVIDER_POLICY_ID = "binance-archive-rest/v1"

COMMAND_NETWORK_POLICY = {
    "preflight": "disabled",
    "acquire": "allowlisted_public_only",
    "verify": "disabled",
    "catalog": "disabled",
    "simulate": "disabled",
    "qualify": "disabled",
}
PUBLIC_EGRESS_POLICY = {
    "hosts": ("api.binance.com", "data.binance.vision"),
    "https_only": True,
    "redirects": False,
    "credentials": False,
}

_STAGE_REQUEST_FIELDS = {
    "schema_version",
    "command",
    "manifest_binding_sha256",
    "generation_root",
    "prerequisite_sha256",
    "payload",
}
_PREFLIGHT_POLICY = {
    "source_expansion_numerator": 4,
    "source_expansion_denominator": 1,
    "catalog_expansion_numerator": 2,
    "catalog_expansion_denominator": 1,
    "receipt_and_inventory_bytes": 64 * 1024 * 1024,
    "staging_overhead_bytes": 64 * 1024 * 1024,
    "final_overhead_bytes": 64 * 1024 * 1024,
}
_STAGE_FAILURE_CODE = {
    "acquire": OutcomeCode.ACQUISITION_UNAVAILABLE,
    "verify": OutcomeCode.DATA_VALIDATION_FAILURE,
    "catalog": OutcomeCode.CATALOG_INVENTORY_MISMATCH,
    "simulate": OutcomeCode.SIMULATION_COMPARISON_MISMATCH,
    "qualify": OutcomeCode.SIMULATION_COMPARISON_MISMATCH,
}


class SourceBindingMismatch(ValueError):
    """Reviewed source bytes disagree with the selected fleet binding."""


class _StrictYamlLoader(yaml.SafeLoader):
    pass


_StrictYamlLoader.yaml_implicit_resolvers = {
    key: [
        resolver
        for resolver in resolvers
        if resolver[0] != "tag:yaml.org,2002:timestamp"
    ]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def _construct_unique_mapping(
    loader: _StrictYamlLoader,
    node: yaml.MappingNode,
    deep: bool = False,
) -> dict[object, object]:
    loader.flatten_mapping(node)
    result: dict[object, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in result
        except TypeError as exc:
            raise ValueError("YAML mapping keys must be scalar values") from exc
        if duplicate:
            raise ValueError(f"duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_StrictYamlLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


@dataclass(frozen=True)
class BoundManifest:
    manifest: OperatorManifest
    source_locks: Mapping[str, Mapping[str, str]]
    binding_sha256: str


@dataclass(frozen=True)
class StageContext:
    command: str
    bound: BoundManifest
    generation_root: Path
    fleet_lock_path: Path
    input_sha256: str

    def __post_init__(self) -> None:
        if self.command not in COMMAND_NETWORK_POLICY:
            raise ValueError("unknown stage command")
        if type(self.bound) is not BoundManifest:
            raise TypeError("stage bound manifest must be exact")
        if not isinstance(self.generation_root, Path):
            raise TypeError("stage generation root must be pathlib.Path")
        if not isinstance(self.fleet_lock_path, Path):
            raise TypeError("stage fleet lock path must be pathlib.Path")
        require_sha256(self.input_sha256, field_name="stage input SHA-256")


StageService = Callable[[StageContext, dict[str, object]], dict[str, object]]


@dataclass(frozen=True)
class StageServices:
    acquire: StageService
    verify: StageService
    catalog: StageService
    simulate: StageService
    qualify: StageService

    def __post_init__(self) -> None:
        for name in ("acquire", "verify", "catalog", "simulate", "qualify"):
            if not callable(getattr(self, name)):
                raise TypeError(f"{name} stage service must be callable")


class StageExecutionFailure(RuntimeError):
    """A named stage failed with one shared, stable outcome code."""

    def __init__(self, outcome: OutcomeCode, message: str) -> None:
        if type(outcome) is not OutcomeCode or outcome is OutcomeCode.SUCCESS:
            raise ValueError("stage failure requires an exact nonzero outcome")
        if type(message) is not str or not message:
            raise ValueError("stage failure message must be a nonempty exact string")
        self.outcome = outcome
        super().__init__(message)


def _sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _load_yaml_mapping(path: Path, label: str) -> dict[str, object]:
    if not isinstance(path, Path):
        raise TypeError(f"{label} path must be pathlib.Path")
    body = path.read_bytes()
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} is not valid UTF-8") from exc
    if text.startswith("\ufeff"):
        raise ValueError(f"{label} BOM is forbidden")
    try:
        loaded = yaml.load(text, Loader=_StrictYamlLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid {label}: {exc}") from exc
    if type(loaded) is not dict or any(type(key) is not str for key in loaded):
        raise TypeError(f"{label} must be an exact string-keyed object")
    return loaded


def _registration(
    registry_id: str,
    source_id: str,
    source_sha256: str,
) -> FactoryRegistration[object]:
    return FactoryRegistration(
        registry_id=registry_id,
        source_lock=SourceLock(source_id, source_sha256),
        factory=object,
    )


def _manifest_document(manifest: OperatorManifest) -> dict[str, object]:
    return {
        "schema_version": manifest.schema_version,
        "strategy": {
            "adapter_id": manifest.strategy.adapter_id,
            "binding_ref": manifest.strategy.binding_ref,
            "config_ref": manifest.strategy.config_ref,
        },
        "data": {
            "provider_adapter_id": manifest.data.provider_adapter_id,
            "acquisition_policy_ref": manifest.data.acquisition_policy_ref,
        },
        "window": {
            "start": manifest.window.start,
            "end_exclusive": manifest.window.end_exclusive,
            "lookback": manifest.window.lookback,
            "timezone": manifest.window.timezone,
            "end_policy": manifest.window.end_policy,
            "settle_buffer_seconds": manifest.window.settle_buffer_seconds,
        },
        "storage": {
            "generation_root": manifest.storage.generation_root,
            "minimum_free_after_bytes": manifest.storage.minimum_free_after_bytes,
        },
    }


def _validated_target(fleet: Mapping[str, object]) -> dict[str, object]:
    targets = fleet.get("validation_targets")
    if type(targets) is not dict:
        raise ValueError("fleet lock has no exact validation_targets object")
    target = targets.get("s11_ns4dca")
    if type(target) is not dict:
        raise ValueError("fleet lock has no reviewed S11 validation target")
    if target.get("adapter_id") != STRATEGY_ADAPTER_ID:
        raise SourceBindingMismatch("fleet S11 adapter source-lock mismatch")
    source_id = target.get("source_binding_id")
    if type(source_id) is not str or not source_id:
        raise ValueError("fleet S11 source binding is missing")
    adapter_files = target.get("adapter_files")
    if type(adapter_files) is not list or not adapter_files:
        raise ValueError("fleet S11 adapter source locks are missing")
    for item in adapter_files:
        if type(item) is not dict or set(item) != {"path", "sha256"}:
            raise ValueError("fleet adapter source lock is malformed")
        relative = item["path"]
        expected = item["sha256"]
        if type(relative) is not str or type(expected) is not str:
            raise TypeError("fleet adapter source lock fields must be strings")
        path = REPO_ROOT / relative
        if _sha256(path.read_bytes()) != expected:
            raise SourceBindingMismatch(
                f"fleet adapter source-lock mismatch: {relative}"
            )
    return target


def _overlay_expected_sha256(fleet: Mapping[str, object], relative_path: str) -> str:
    sources = fleet.get("sources")
    if type(sources) is not dict:
        raise ValueError("fleet lock sources object is missing")
    platform = sources.get("platform")
    if type(platform) is not dict:
        raise ValueError("fleet lock platform source is missing")
    overlay = platform.get("development_overlay")
    if type(overlay) is not dict:
        raise ValueError("fleet lock development overlay is missing")
    files = overlay.get("files")
    if type(files) is not list:
        raise ValueError("fleet lock development overlay files are missing")
    matches = [
        item
        for item in files
        if type(item) is dict and item.get("path") == relative_path
    ]
    if len(matches) != 1 or set(matches[0]) != {"path", "sha256"}:
        raise SourceBindingMismatch(
            f"fleet source-lock mismatch: {relative_path} is not uniquely bound"
        )
    expected = matches[0]["sha256"]
    if type(expected) is not str:
        raise SourceBindingMismatch(
            f"fleet source-lock mismatch: {relative_path} digest is malformed"
        )
    return expected


def _verify_overlay_source(fleet: Mapping[str, object], relative_path: str) -> str:
    expected = _overlay_expected_sha256(fleet, relative_path)
    observed = _sha256((REPO_ROOT / relative_path).read_bytes())
    if observed != expected:
        raise SourceBindingMismatch(f"fleet source-lock mismatch: {relative_path}")
    return observed


def load_bound_manifest(
    manifest_path: Path,
    *,
    fleet_lock_path: Path = DEFAULT_FLEET_LOCK,
) -> BoundManifest:
    """Load the strict manifest and bind every selection to reviewed bytes."""

    if not isinstance(manifest_path, Path) or not isinstance(fleet_lock_path, Path):
        raise TypeError("manifest and fleet-lock paths must be pathlib.Path values")
    fleet = _load_yaml_mapping(fleet_lock_path, "fleet lock")
    target = _validated_target(fleet)
    upstream_body = UPSTREAM_LOCK.read_bytes()
    upstream_sha256 = _verify_overlay_source(
        fleet,
        "config/v4/validation/upstream/binance-public.lock.json",
    )
    upstream = load_json_strict(upstream_body)
    if type(upstream) is not dict:
        raise ValueError("upstream convention lock must be an object")
    provider_sha256 = _verify_overlay_source(
        fleet,
        "ntv4/validation/providers/binance_spot_public.py",
    )
    target_sha256 = _sha256(canonical_json_bytes(target))
    policy_sha256 = _sha256(
        canonical_json_bytes(
            {
                "schema_version": "nt-v4-reviewed-acquisition-policy/v1",
                "manifest_policy_id": MANIFEST_POLICY_ID,
                "provider_policy_id": PROVIDER_POLICY_ID,
                "provider_source_sha256": provider_sha256,
                "upstream_convention_lock_sha256": upstream_sha256,
            }
        )
    )
    source_id = target["source_binding_id"]
    assert type(source_id) is str
    strategy_lock = SourceLock(source_id, target_sha256)
    provider_lock = SourceLock(
        "binance-spot-public-provider/v1",
        provider_sha256,
    )
    policy_lock = SourceLock(
        "binance-archive-daily-rest-policy/v1",
        policy_sha256,
    )
    strategy_registry = ReviewedRegistry(
        (_registration(STRATEGY_ADAPTER_ID, source_id, target_sha256),)
    )
    provider_registry = ReviewedRegistry(
        (
            _registration(
                PROVIDER_ADAPTER_ID,
                provider_lock.source_id,
                provider_lock.source_sha256,
            ),
        )
    )
    policy_registry = ReviewedRegistry(
        (
            _registration(
                MANIFEST_POLICY_ID,
                policy_lock.source_id,
                policy_lock.source_sha256,
            ),
        )
    )
    manifest = load_operator_manifest(
        manifest_path.read_bytes(),
        document_format="yaml",
        strategy_registry=strategy_registry,
        provider_registry=provider_registry,
        acquisition_policy_registry=policy_registry,
    )
    expected_binding = {
        "adapter_id": STRATEGY_ADAPTER_ID,
        "binding_ref": "validation_targets.s11_ns4dca",
        "config_ref": "approved_default",
    }
    actual_binding = {
        "adapter_id": manifest.strategy.adapter_id,
        "binding_ref": manifest.strategy.binding_ref,
        "config_ref": manifest.strategy.config_ref,
    }
    if actual_binding != expected_binding:
        raise ValueError("manifest S11 binding does not match the reviewed target")
    if manifest.data.provider_adapter_id != PROVIDER_ADAPTER_ID:
        raise ValueError("manifest provider does not match the reviewed target")
    if manifest.data.acquisition_policy_ref != MANIFEST_POLICY_ID:
        raise ValueError(
            "manifest acquisition policy does not match the reviewed target"
        )
    window = manifest.window
    default_mode = (
        window.start is None
        and window.end_exclusive is None
        and window.lookback == "P1Y"
    )
    explicit_mode = (
        window.start is not None
        and window.end_exclusive is not None
        and window.lookback is None
    )
    if not (default_mode or explicit_mode):
        raise ValueError("exactly one mutually exclusive window mode is required")
    if manifest.storage.minimum_free_after_bytes < INHERITED_MINIMUM_FREE_AFTER_BYTES:
        raise ValueError("inherited floor is 25,000,000,000 bytes")
    configured_root = manifest.storage.generation_root
    if configured_root is not None and not Path(configured_root).is_absolute():
        raise ValueError("configured generation_root must be absolute")

    locks = {
        "strategy": {
            "source_id": strategy_lock.source_id,
            "source_sha256": strategy_lock.source_sha256,
        },
        "provider": {
            "source_id": provider_lock.source_id,
            "source_sha256": provider_lock.source_sha256,
        },
        "acquisition_policy": {
            "source_id": policy_lock.source_id,
            "source_sha256": policy_lock.source_sha256,
        },
    }
    binding_sha256 = _sha256(
        canonical_json_bytes(
            {
                "schema_version": "nt-v4-m2b-cli-binding/v1",
                "manifest": _manifest_document(manifest),
                "source_locks": locks,
            }
        )
    )
    return BoundManifest(
        manifest=manifest,
        source_locks=MappingProxyType(
            {key: MappingProxyType(value) for key, value in locks.items()}
        ),
        binding_sha256=binding_sha256,
    )


def resolve_generation_root(
    manifest: OperatorManifest,
    command_root: Path | None,
) -> Path:
    """Resolve exactly one generation-root authority."""

    if type(manifest) is not OperatorManifest:
        raise TypeError("manifest must be an exact OperatorManifest")
    configured = manifest.storage.generation_root
    if command_root is not None and not isinstance(command_root, Path):
        raise TypeError("command generation root must be pathlib.Path or null")
    if configured is not None and command_root is not None:
        raise ValueError(
            "one generation root authority is required; duplicate supplied"
        )
    selected = Path(configured) if configured is not None else command_root
    if selected is None:
        raise ValueError("one generation root is required")
    if not selected.is_absolute():
        raise ValueError("generation root must be absolute")
    return selected.resolve(strict=False)


class NetworkAccessDisabled(RuntimeError):
    """A post-acquisition stage attempted external network access."""


T = TypeVar("T")


def run_network_disabled(action: Callable[[], T]) -> T:
    """Run one local action with socket creation and name lookup denied."""

    if not callable(action):
        raise TypeError("network-disabled action must be callable")

    def blocked(*_args: object, **_kwargs: object) -> object:
        raise NetworkAccessDisabled("external network access is disabled")

    original_socket = socket.socket
    original_create_connection = socket.create_connection
    original_getaddrinfo = socket.getaddrinfo
    socket.socket = blocked  # type: ignore[assignment]
    socket.create_connection = blocked  # type: ignore[assignment]
    socket.getaddrinfo = blocked  # type: ignore[assignment]
    try:
        return action()
    finally:
        socket.socket = original_socket  # type: ignore[assignment]
        socket.create_connection = original_create_connection  # type: ignore[assignment]
        socket.getaddrinfo = original_getaddrinfo  # type: ignore[assignment]


def _nearest_existing(path: Path) -> Path:
    current = path
    while not current.exists():
        parent = current.parent
        if parent == current:
            raise ValueError("generation root has no existing filesystem ancestor")
        current = parent
    if not current.is_dir():
        current = current.parent
    return current


def _exact_object(
    value: object,
    fields: set[str],
    label: str,
) -> dict[str, object]:
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise TypeError(f"{label} must be an exact string-keyed object")
    actual = set(value)
    if actual != fields:
        raise ValueError(
            f"{label} field shape mismatch; "
            f"unknown={sorted(actual - fields)}, missing={sorted(fields - actual)}"
        )
    return value


def _sha_field(value: object, label: str) -> str:
    if type(value) is not str:
        raise TypeError(f"{label} must be an exact string")
    return require_sha256(value, field_name=label)


def _validate_preflight_payload(value: object) -> dict[str, object]:
    payload = _exact_object(value, {"targets"}, "preflight payload")
    raw_targets = payload["targets"]
    if type(raw_targets) is not list or not raw_targets:
        raise ValueError("preflight targets must be a nonempty exact list")
    targets: list[dict[str, object]] = []
    for index, value in enumerate(raw_targets):
        target = _exact_object(
            value,
            {"artifact_id", "canonical_url", "content_length_bytes"},
            f"preflight targets[{index}]",
        )
        artifact_id = target["artifact_id"]
        canonical_url = target["canonical_url"]
        content_length = target["content_length_bytes"]
        if type(artifact_id) is not str or not artifact_id:
            raise ValueError("preflight artifact_id must be a nonempty exact string")
        if type(canonical_url) is not str or not canonical_url.startswith("https://"):
            raise ValueError("preflight canonical_url must be an exact HTTPS URL")
        if type(content_length) is not int or content_length <= 0:
            raise ValueError("preflight content_length_bytes must be positive")
        targets.append(dict(target))
    return {"targets": targets}


def _validate_acquire_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {
            "preflight_result_sha256",
            "resolution_time_utc",
            "strategy_source_root",
        },
        "acquire payload",
    )
    _sha_field(payload["preflight_result_sha256"], "preflight result SHA-256")
    timestamp = payload["resolution_time_utc"]
    if type(timestamp) is not str:
        raise TypeError("resolution_time_utc must be an exact string")
    require_canonical_utc_timestamp(timestamp)
    source_root = payload["strategy_source_root"]
    if type(source_root) is not str or not Path(source_root).is_absolute():
        raise ValueError("strategy_source_root must be an absolute exact string")
    return dict(payload)


def _validate_verify_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {
            "acquisition_result_sha256",
            "data_requirements",
            "resolved_window",
            "series",
        },
        "verify payload",
    )
    _sha_field(payload["acquisition_result_sha256"], "acquisition result SHA-256")
    if type(payload["data_requirements"]) is not dict:
        raise TypeError("verify data_requirements must be an exact object")
    if type(payload["resolved_window"]) is not dict:
        raise TypeError("verify resolved_window must be an exact object")
    if type(payload["series"]) is not list:
        raise TypeError("verify series must be an exact list")
    return dict(payload)


def _validate_catalog_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {"verification_result_sha256", "materialization_input_sha256"},
        "catalog payload",
    )
    _sha_field(payload["verification_result_sha256"], "verification result SHA-256")
    _sha_field(
        payload["materialization_input_sha256"],
        "materialization input SHA-256",
    )
    return dict(payload)


def _validate_simulate_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {"catalog_result_sha256", "generation_id", "simulation_input_sha256"},
        "simulate payload",
    )
    _sha_field(payload["catalog_result_sha256"], "catalog result SHA-256")
    _sha_field(payload["generation_id"], "generation ID")
    _sha_field(payload["simulation_input_sha256"], "simulation input SHA-256")
    return dict(payload)


def _validate_qualify_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {"simulation_result_sha256", "run_input"},
        "qualify payload",
    )
    _sha_field(payload["simulation_result_sha256"], "simulation result SHA-256")
    if type(payload["run_input"]) is not dict:
        raise TypeError("qualification run_input must be an exact object")
    return dict(payload)


_PAYLOAD_VALIDATORS: Mapping[str, Callable[[object], dict[str, object]]] = (
    MappingProxyType(
        {
            "preflight": _validate_preflight_payload,
            "acquire": _validate_acquire_payload,
            "verify": _validate_verify_payload,
            "catalog": _validate_catalog_payload,
            "simulate": _validate_simulate_payload,
            "qualify": _validate_qualify_payload,
        }
    )
)


def _load_stage_request(
    input_path: Path,
    *,
    command: str,
    bound: BoundManifest,
    generation_root: Path,
) -> tuple[dict[str, object], str]:
    if not isinstance(input_path, Path):
        raise TypeError("stage input path must be pathlib.Path")
    body = input_path.read_bytes()
    loaded = load_json_strict(body)
    if type(loaded) is not dict:
        raise ValueError("stage input must be a canonical JSON object")
    if canonical_json_bytes(loaded) != body:
        raise ValueError("stage input must be canonical JSON without framing")
    request = _exact_object(loaded, _STAGE_REQUEST_FIELDS, "stage request")
    if request["schema_version"] != f"nt-v4-m2b-{command}-request/v1":
        raise ValueError("stage request schema_version mismatch")
    if request["command"] != command:
        raise ValueError("stage request command mismatch")
    if request["manifest_binding_sha256"] != bound.binding_sha256:
        raise SourceBindingMismatch("stage request manifest binding mismatch")
    if request["generation_root"] != str(generation_root):
        raise ValueError("stage request generation root mismatch")
    prerequisite = _sha_field(
        request["prerequisite_sha256"],
        "stage prerequisite SHA-256",
    )
    payload = _PAYLOAD_VALIDATORS[command](request["payload"])
    prerequisite_fields = {
        "acquire": "preflight_result_sha256",
        "verify": "acquisition_result_sha256",
        "catalog": "verification_result_sha256",
        "simulate": "catalog_result_sha256",
        "qualify": "simulation_result_sha256",
    }
    expected_prerequisite = (
        bound.binding_sha256
        if command == "preflight"
        else payload[prerequisite_fields[command]]
    )
    if prerequisite != expected_prerequisite:
        raise SourceBindingMismatch(f"{command} prerequisite binding mismatch")
    snapshot = load_json_strict(canonical_json_bytes(payload))
    if type(snapshot) is not dict:
        raise AssertionError("validated stage payload changed shape")
    return snapshot, _sha256(body)


def _validate_service_result(command: str, value: object) -> dict[str, object]:
    result = _exact_object(
        value,
        {"schema_version", "command", "evidence"},
        f"{command} service result",
    )
    if result["schema_version"] != f"nt-v4-m2b-{command}-result/v1":
        raise ValueError(f"{command} service result schema mismatch")
    if result["command"] != command:
        raise ValueError(f"{command} service result command mismatch")
    if type(result["evidence"]) is not dict or not result["evidence"]:
        raise ValueError(f"{command} service result requires evidence")
    snapshot = load_json_strict(canonical_json_bytes(result))
    if type(snapshot) is not dict:
        raise AssertionError("validated service result changed shape")
    return snapshot


def _execute_preflight(
    context: StageContext,
    payload: dict[str, object],
    _services: StageServices,
) -> dict[str, object]:
    target_rows = payload["targets"]
    if type(target_rows) is not list:
        raise AssertionError("validated preflight targets changed type")
    targets = tuple(
        RemoteArtifactEstimateTarget(
            artifact_id=row["artifact_id"],
            canonical_url=row["canonical_url"],
        )
        for row in target_rows
    )
    lengths = {row["canonical_url"]: row["content_length_bytes"] for row in target_rows}
    if len(lengths) != len(target_rows):
        raise ValueError("preflight target URLs must be unique")
    filesystem = _nearest_existing(context.generation_root)
    policy = DiskPreflightPolicy(
        **_PREFLIGHT_POLICY,
        minimum_free_after_bytes=(
            context.bound.manifest.storage.minimum_free_after_bytes
        ),
    )
    result = run_disk_preflight(
        targets,
        head_content_length=lambda url: lengths[url],
        current_free_bytes=lambda: (
            os.statvfs(filesystem).f_bavail * os.statvfs(filesystem).f_frsize
        ),
        policy=policy,
    )
    return {
        "schema_version": "nt-v4-m2b-preflight/v1",
        "command": "preflight",
        "network_policy": "disabled",
        "manifest_binding_sha256": context.bound.binding_sha256,
        "generation_root": str(context.generation_root),
        "input_sha256": context.input_sha256,
        "current_free_bytes": result.current_free_bytes,
        "minimum_free_after_bytes": result.minimum_free_after_bytes,
        "projected_free_after_bytes": result.projected_free_after_bytes,
        "acquisition_preflight_complete": True,
        "disk_preflight": result.to_dict(),
        "outcome_code": int(OutcomeCode.SUCCESS),
        "external_p1y_qualified": False,
        "release_eligible": False,
    }


def _stage_receipt(
    command: str,
    context: StageContext,
    result: dict[str, object],
) -> dict[str, object]:
    return {
        "schema_version": "nt-v4-m2b-stage-receipt/v1",
        "command": command,
        "network_policy": COMMAND_NETWORK_POLICY[command],
        "manifest_binding_sha256": context.bound.binding_sha256,
        "generation_root": str(context.generation_root),
        "input_sha256": context.input_sha256,
        "result": result,
        "outcome_code": int(OutcomeCode.SUCCESS),
        "external_p1y_qualified": False,
        "release_eligible": False,
    }


def _call_stage_service(
    command: str,
    service: StageService,
    context: StageContext,
    payload: dict[str, object],
) -> dict[str, object]:
    try:
        value = service(context, payload)
        return _validate_service_result(command, value)
    except StageExecutionFailure:
        raise
    except SourceBindingMismatch:
        raise
    except (FileNotFoundError, KeyError, TypeError, ValueError) as exc:
        raise StageExecutionFailure(_STAGE_FAILURE_CODE[command], str(exc)) from exc


def _execute_acquire(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    result = _call_stage_service(
        "acquire",
        services.acquire,
        context,
        payload,
    )
    return _stage_receipt("acquire", context, result)


def _execute_verify(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    result = _call_stage_service("verify", services.verify, context, payload)
    return _stage_receipt("verify", context, result)


def _execute_catalog(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    result = _call_stage_service("catalog", services.catalog, context, payload)
    return _stage_receipt("catalog", context, result)


def _execute_simulate(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    result = _call_stage_service(
        "simulate",
        services.simulate,
        context,
        payload,
    )
    return _stage_receipt("simulate", context, result)


def _execute_qualify(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    result = _call_stage_service("qualify", services.qualify, context, payload)
    return _stage_receipt("qualify", context, result)


def _reviewed_strategy_adapter(
    context: StageContext,
    strategy_source_root: Path,
) -> object:
    if not strategy_source_root.is_absolute():
        raise ValueError("strategy source root must be absolute")
    if strategy_source_root.is_symlink():
        raise ValueError("strategy source root must not be a symbolic link")
    root = strategy_source_root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("strategy source root must be an existing directory")
    target = _validated_target(
        _load_yaml_mapping(context.fleet_lock_path, "fleet lock")
    )
    components = target.get("component_files")
    if type(components) is not dict or not components:
        raise ValueError("reviewed strategy component bindings are missing")
    source_files: dict[str, bytes] = {}
    for role, value in components.items():
        record = _exact_object(
            value,
            {"path", "sha256"},
            f"strategy component {role}",
        )
        relative = record["path"]
        expected = record["sha256"]
        if (
            type(relative) is not str
            or not relative
            or Path(relative).is_absolute()
            or ".." in Path(relative).parts
        ):
            raise ValueError("strategy component path is unsafe")
        _sha_field(expected, f"strategy component {role} SHA-256")
        path = root / relative
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"strategy component is unavailable: {relative}")
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise ValueError("strategy component escapes the reviewed source root")
        body = resolved.read_bytes()
        if _sha256(body) != expected:
            raise SourceBindingMismatch(
                f"strategy component source-lock mismatch: {relative}"
            )
        source_files[relative] = body
    registry = build_attested_adapter_registry(
        target=target,
        source_files=source_files,
    )
    lock = registry.resolve(STRATEGY_ADAPTER_ID).source_lock
    adapter = registry.create(
        STRATEGY_ADAPTER_ID,
        expected_source_lock=lock,
    )
    validate_target = getattr(adapter, "validate_target_contract", None)
    if not callable(validate_target):
        raise TypeError("reviewed strategy adapter lacks target validation")
    validate_target(target)
    return adapter


def _public_http_request(
    planned_url: str,
    query_parameters: Mapping[str, str] | None = None,
) -> RawHttpResponse:
    """Perform one credential-free, no-redirect GET to the exact public allowlist."""

    from urllib import error as urllib_error
    from urllib import parse as urllib_parse
    from urllib import request as urllib_request

    if type(planned_url) is not str:
        raise TypeError("planned public URL must be an exact string")
    if planned_url in {BINANCE_SPOT_INFO, BINANCE_SPOT_KLINES}:
        limit = (
            MAX_EXCHANGE_INFO_RESPONSE_BYTES
            if planned_url == BINANCE_SPOT_INFO
            else MAX_REST_RESPONSE_BYTES
        )
    elif planned_url.endswith(".CHECKSUM"):
        if checksum_url(
            validate_archive_url(planned_url.removesuffix(".CHECKSUM"))
        ) != (planned_url):
            raise ValueError("checksum URL is outside the reviewed allowlist")
        limit = MAX_CHECKSUM_RESPONSE_BYTES
    else:
        validate_archive_url(planned_url)
        limit = DEFAULT_ARCHIVE_RESOURCE_LIMITS.maximum_compressed_bytes
    if query_parameters is None:
        ordered_query: tuple[tuple[str, str], ...] = ()
    else:
        if type(query_parameters) is not dict or any(
            type(key) is not str or type(value) is not str
            for key, value in query_parameters.items()
        ):
            raise TypeError("public query parameters must be exact strings")
        ordered_query = tuple(sorted(query_parameters.items()))
    if ordered_query and planned_url != BINANCE_SPOT_KLINES:
        raise ValueError(
            "query parameters are allowed only for the reviewed kline path"
        )
    query = urllib_parse.urlencode(ordered_query)
    request_url = f"{planned_url}?{query}" if query else planned_url

    class _NoRedirect(urllib_request.HTTPRedirectHandler):
        def redirect_request(
            self,
            _request: object,
            _file_pointer: object,
            _code: object,
            _message: object,
            _headers: object,
            _new_url: object,
        ) -> None:
            return None

    opener = urllib_request.build_opener(
        urllib_request.ProxyHandler({}),
        _NoRedirect(),
    )
    request = urllib_request.Request(
        request_url,
        method="GET",
        headers={"User-Agent": "nt-v4-m2b-validation/1"},
    )
    try:
        response = opener.open(request, timeout=30)
    except urllib_error.HTTPError as exc:
        response = exc
    with response:
        final_url = response.geturl()
        if final_url != request_url:
            raise ValueError("public response redirected or changed the exact URL")
        status = response.getcode()
        if type(status) is not int:
            raise TypeError("public response status must be an exact integer")
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("public response exceeds the reviewed resource limit")
        headers = {key: value for key, value in response.headers.items()}
    return RawHttpResponse(
        final_url=planned_url,
        status=status,
        headers=headers,
        body=body,
    )


def _default_acquire_service(
    context: StageContext,
    payload: dict[str, object],
) -> dict[str, object]:
    import time

    source_root = Path(payload["strategy_source_root"])
    adapter = _reviewed_strategy_adapter(context, source_root)
    data_requirements = getattr(adapter, "data_requirements", None)
    if not callable(data_requirements):
        raise TypeError("reviewed strategy adapter lacks data requirements")
    requirements = data_requirements()
    if type(requirements) is not DataRequirements:
        raise TypeError("reviewed strategy requirements must be exact")
    resolution_text = payload["resolution_time_utc"]
    if type(resolution_text) is not str:
        raise TypeError("resolution_time_utc must be an exact string")
    resolution = datetime.fromisoformat(resolution_text.replace("Z", "+00:00"))
    if resolution.tzinfo is None or resolution.utcoffset() != timezone.utc.utcoffset(
        None
    ):
        raise ValueError("resolution_time_utc must use UTC")
    window = resolve_window(
        context.bound.manifest.window,
        requirements,
        utc_now=lambda: resolution,
    )
    exchange_info = _public_http_request(BINANCE_SPOT_INFO)
    provider = BinanceSpotPublicAdapter(
        exchange_info_response=exchange_info,
        archive_request=lambda url: _public_http_request(url),
        rest_request=lambda url, query: _public_http_request(url, query),
        sleep=time.sleep,
    )
    provider_lock_raw = context.bound.source_locks["provider"]
    provider_lock = SourceLock(
        source_id=provider_lock_raw["source_id"],
        source_sha256=provider_lock_raw["source_sha256"],
    )
    provider_registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id=BINANCE_ADAPTER_ID,
                source_lock=provider_lock,
                factory=lambda: provider,
            ),
        )
    )
    context.generation_root.mkdir(parents=True, exist_ok=True)
    policy = AcquisitionStoragePolicy(
        generation_root=context.generation_root,
        acquisition_policy_ref=PROVIDER_POLICY_ID,
        minimum_free_after_bytes=(
            context.bound.manifest.storage.minimum_free_after_bytes
        ),
    )
    with StagingArtifactStore(context.generation_root) as store:
        result = coordinate_acquisition(
            requirements,
            window,
            policy,
            BINANCE_ADAPTER_ID,
            provider_registry,
            artifact_store=store,
        )
    if result.outcome is not OutcomeCode.SUCCESS:
        raise StageExecutionFailure(
            result.outcome,
            "required acquisition child failed",
        )
    child_outcomes = [
        {
            "name": child.name,
            "outcome_code": int(child.outcome),
            "succeeded": child.succeeded,
        }
        for child in result.child_outcomes
        if hasattr(child, "name")
    ]
    return {
        "schema_version": "nt-v4-m2b-acquire-result/v1",
        "command": "acquire",
        "evidence": {
            "data_requirements_id": requirements.requirements_id,
            "resolved_window": window.to_dict(),
            "candidate_count": result.candidates.count,
            "candidate_stream_sha256": result.candidates.sha256,
            "artifact_types": [type(item).__name__ for item in result.artifacts],
            "children": child_outcomes,
        },
    }


_RESOLVED_WINDOW_FIELDS = {
    "schema_version",
    "mode",
    "start_utc",
    "end_exclusive_utc",
    "start_ns",
    "end_exclusive_ns",
    "resolution_time_utc",
    "resolution_time_ns",
    "settle_buffer_seconds",
    "settled_through_ns",
    "cutoff_alignment_ns",
    "lookback",
}


def _resolved_window_from_document(value: object) -> ResolvedWindow:
    raw = _exact_object(value, _RESOLVED_WINDOW_FIELDS, "resolved window")
    mode = raw["mode"]
    if type(mode) is not str:
        raise TypeError("resolved window mode must be an exact string")
    return ResolvedWindow(
        schema_version=raw["schema_version"],
        mode=WindowMode(mode),
        start_utc=raw["start_utc"],
        end_exclusive_utc=raw["end_exclusive_utc"],
        start_ns=raw["start_ns"],
        end_exclusive_ns=raw["end_exclusive_ns"],
        resolution_time_utc=raw["resolution_time_utc"],
        resolution_time_ns=raw["resolution_time_ns"],
        settle_buffer_seconds=raw["settle_buffer_seconds"],
        settled_through_ns=raw["settled_through_ns"],
        cutoff_alignment_ns=raw["cutoff_alignment_ns"],
        lookback=raw["lookback"],
    )


def _default_verify_service(
    context: StageContext,
    payload: dict[str, object],
) -> dict[str, object]:
    requirements_raw = payload["data_requirements"]
    if type(requirements_raw) is not dict:
        raise TypeError("data_requirements must be an exact object")
    requirements = DataRequirements.from_dict(requirements_raw)
    target = _validated_target(
        _load_yaml_mapping(context.fleet_lock_path, "fleet lock")
    )
    contract_digests = _exact_object(
        target.get("contract_digests"),
        {
            "data_requirements_sha256",
            "indicator_descriptor_sha256",
            "signal_descriptor_sha256",
            "entry_gate_descriptor_sha256",
            "observation_contract_sha256",
            "simulation_requirements_sha256",
        },
        "validation target contract digests",
    )
    expected_requirements_sha256 = _sha_field(
        contract_digests["data_requirements_sha256"],
        "data requirements contract SHA-256",
    )
    if _sha256(canonical_json_bytes(requirements.to_dict())) != (
        expected_requirements_sha256
    ):
        raise SourceBindingMismatch("data requirements contract mismatch")
    window = _resolved_window_from_document(payload["resolved_window"])
    series = payload["series"]
    if type(series) is not list:
        raise TypeError("coverage series must be an exact list")
    required_streams = tuple(item.stream_id for item in requirements.streams)
    observed_streams: list[str] = []
    evidence: list[dict[str, object]] = []
    requirements_by_id = {item.stream_id: item for item in requirements.streams}
    for index, value in enumerate(series):
        raw = _exact_object(
            value,
            {
                "stream_id",
                "instrument_id",
                "duration_ns",
                "observations",
                "resource_budget",
                "first_public_bar_evidence",
            },
            f"coverage series[{index}]",
        )
        stream_id = raw["stream_id"]
        instrument_id = raw["instrument_id"]
        duration_ns = raw["duration_ns"]
        if type(stream_id) is not str or stream_id not in requirements_by_id:
            raise ValueError("coverage series references an unknown stream")
        if type(instrument_id) is not str or not instrument_id:
            raise ValueError("coverage instrument_id must be a nonempty string")
        if duration_ns != requirements_by_id[stream_id].duration_ns:
            raise ValueError("coverage duration differs from data requirements")
        raw_observations = raw["observations"]
        if type(raw_observations) is not list:
            raise TypeError("coverage observations must be an exact list")
        observations = tuple(
            BarObservation(
                **_exact_object(
                    observation,
                    {
                        "source_open_ns",
                        "logical_payload_sha256",
                        "source_artifact_id",
                        "repaired",
                    },
                    f"coverage series[{index}] observation",
                )
            )
            for observation in raw_observations
        )
        budget_raw = _exact_object(
            raw["resource_budget"],
            {
                "maximum_expected_slots",
                "maximum_source_observations",
                "maximum_materialized_slots",
            },
            f"coverage series[{index}] resource budget",
        )
        budget = CoverageResourceBudget(**budget_raw)
        first_public_raw = raw["first_public_bar_evidence"]
        first_public = (
            None
            if first_public_raw is None
            else FirstPublicBarEvidence(
                **_exact_object(
                    first_public_raw,
                    {
                        "first_public_open_ns",
                        "evidence_id",
                        "response_sha256",
                    },
                    f"coverage series[{index}] first-public evidence",
                )
            )
        )
        result = assess_exact_coverage(
            stream_id=stream_id,
            instrument_id=instrument_id,
            window=window,
            duration_ns=duration_ns,
            observations=observations,
            resource_budget=budget,
            first_public_bar_evidence=first_public,
        ).require_qualified()
        observed_streams.append(stream_id)
        evidence.append(result.to_dict())
    if tuple(observed_streams) != required_streams:
        raise ValueError(
            "coverage series must exactly match required stream order and coverage"
        )
    coverage_sha256 = _sha256(canonical_json_bytes(evidence))
    return {
        "schema_version": "nt-v4-m2b-verify-result/v1",
        "command": "verify",
        "evidence": {
            "data_requirements_id": requirements.requirements_id,
            "coverage": evidence,
            "coverage_sha256": coverage_sha256,
        },
    }


def _default_catalog_service(
    _context: StageContext,
    _payload: dict[str, object],
) -> dict[str, object]:
    raise StageExecutionFailure(
        OutcomeCode.CATALOG_INVENTORY_MISMATCH,
        "catalog requires the reviewed Task 13 materialization input bundle",
    )


def _default_simulate_service(
    _context: StageContext,
    _payload: dict[str, object],
) -> dict[str, object]:
    raise StageExecutionFailure(
        OutcomeCode.SIMULATION_COMPARISON_MISMATCH,
        "simulation requires the reviewed Task 13 catalog execution bundle",
    )


def _default_qualify_service(
    context: StageContext,
    payload: dict[str, object],
) -> dict[str, object]:
    script = REPO_ROOT / "scripts/v4-m2b-p1y-qualification.py"
    module_name = "_ntv4_m2b_p1y_qualification_runtime"
    spec = importlib.util.spec_from_file_location(module_name, script)
    if spec is None or spec.loader is None:
        raise RuntimeError("qualification candidate builder is unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        candidate = module.build_candidate(payload["run_input"])
    finally:
        sys.modules.pop(module_name, None)
    if type(candidate) is not dict:
        raise TypeError("qualification candidate must be an exact object")
    if (
        candidate.get("status") != "candidate_unreviewed"
        or candidate.get("gate_name") != GATE_NAME
        or candidate.get("generation_root") != str(context.generation_root)
    ):
        raise ValueError("qualification candidate binding mismatch")
    return {
        "schema_version": "nt-v4-m2b-qualify-result/v1",
        "command": "qualify",
        "evidence": candidate,
    }


DEFAULT_STAGE_SERVICES = StageServices(
    acquire=_default_acquire_service,
    verify=_default_verify_service,
    catalog=_default_catalog_service,
    simulate=_default_simulate_service,
    qualify=_default_qualify_service,
)


StageExecutor = Callable[
    [StageContext, dict[str, object], StageServices],
    dict[str, object],
]
STAGE_EXECUTORS: Mapping[str, StageExecutor] = MappingProxyType(
    {
        "preflight": _execute_preflight,
        "acquire": _execute_acquire,
        "verify": _execute_verify,
        "catalog": _execute_catalog,
        "simulate": _execute_simulate,
        "qualify": _execute_qualify,
    }
)


def _emit(document: Mapping[str, object], stream: TextIO) -> None:
    stream.write(canonical_json_bytes(document).decode("utf-8"))
    stream.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--fleet-lock", type=Path, default=DEFAULT_FLEET_LOCK)
    parser.add_argument("--generation-root", type=Path)
    subparsers = parser.add_subparsers(dest="command", required=True)
    preflight = subparsers.add_parser("preflight")
    preflight.add_argument("--input", type=Path)
    acquire = subparsers.add_parser("acquire")
    acquire.add_argument("--input", type=Path)
    acquire.add_argument("--authorize-public-egress", action="store_true")
    for command in ("verify", "catalog", "simulate", "qualify"):
        stage = subparsers.add_parser(command)
        stage.add_argument("--input", type=Path, required=True)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    stage_services: StageServices | None = None,
) -> int:
    output = sys.stdout if stdout is None else stdout
    error = sys.stderr if stderr is None else stderr
    try:
        args = build_parser().parse_args(argv)
        bound = load_bound_manifest(args.manifest, fleet_lock_path=args.fleet_lock)
        generation_root = resolve_generation_root(bound.manifest, args.generation_root)
        if args.command == "acquire":
            if not args.authorize_public_egress:
                error.write(
                    "acquire requires separate manual acquisition authority; "
                    "no public request was made\n"
                )
                return int(OutcomeCode.ACQUISITION_UNAVAILABLE)
        input_path = getattr(args, "input", None)
        if input_path is None:
            raise ValueError(f"{args.command} requires a canonical --input request")
        payload, input_sha256 = _load_stage_request(
            input_path,
            command=args.command,
            bound=bound,
            generation_root=generation_root,
        )
        services = DEFAULT_STAGE_SERVICES if stage_services is None else stage_services
        if type(services) is not StageServices:
            raise TypeError("stage_services must be an exact StageServices")
        context = StageContext(
            command=args.command,
            bound=bound,
            generation_root=generation_root,
            fleet_lock_path=args.fleet_lock,
            input_sha256=input_sha256,
        )
        executor = STAGE_EXECUTORS[args.command]

        def action() -> dict[str, object]:
            return executor(context, payload, services)

        receipt = (
            action()
            if COMMAND_NETWORK_POLICY[args.command] == "allowlisted_public_only"
            else run_network_disabled(action)
        )
        _emit(receipt, output)
        return int(OutcomeCode.SUCCESS)
    except StageExecutionFailure as exc:
        error.write(f"{exc}\n")
        return int(exc.outcome)
    except SourceBindingMismatch as exc:
        error.write(f"source binding mismatch: {exc}\n")
        return int(OutcomeCode.SOURCE_BINDING_MISMATCH)
    except (FileNotFoundError, KeyError, TypeError, ValueError) as exc:
        error.write(f"invalid configuration: {exc}\n")
        return int(OutcomeCode.INVALID_CONFIGURATION)
    except NetworkAccessDisabled as exc:
        error.write(f"network disabled: {exc}\n")
        return int(OutcomeCode.ACQUISITION_UNAVAILABLE)
    except Exception as exc:  # pragma: no cover - final fail-closed boundary
        error.write(f"internal error: {type(exc).__name__}: {exc}\n")
        return int(OutcomeCode.INTERNAL_ERROR)


if __name__ == "__main__":
    raise SystemExit(main())
