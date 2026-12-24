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
from dataclasses import dataclass, replace
from datetime import datetime
import hashlib
import importlib.util
import os
from pathlib import Path, PurePosixPath
import socket
import stat
import sys
from types import MappingProxyType
from typing import TextIO, TypeVar
from urllib.parse import urlsplit

import yaml


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ntv4.validation.canonical import (  # noqa: E402
    canonical_json_bytes,
    load_json_strict,
    require_canonical_utc_timestamp,
    require_sha256,
    require_u64_string,
    validate_json_count,
)
from ntv4.validation.acquisition import (  # noqa: E402
    AcquisitionStoragePolicy,
    ProviderPlanningRequest,
    ProviderSelectorView,
    ProviderStreamView,
    StagingArtifactStore,
    StoredArtifactReference,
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
    EvidenceBasedDiskPreflightResult,
    FirstPublicBarEvidence,
    assess_exact_coverage,
    expected_slot_bounds,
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
    ArchiveArtifact,
    ArchivePreflightProbe,
    BinanceDiskPreflightResult,
    BinanceEvidenceBasedDiskPreflightResult,
    BinancePlan,
    BinanceSpotPublicAdapter,
    ExchangeInfoArtifact,
    FirstPublicBarArtifact,
    FirstPublicBarEvidence as BinanceFirstPublicBarEvidence,
    IdenticalArchiveOverlap,
    RawHttpResponse,
    StoredHttpResponse,
    StoredRestPageEvidence,
    StoredRestRepairArtifact,
    StoredVerifiedArchive,
    checksum_url,
    validate_archive_url,
)
from ntv4.validation.publication import StoragePhaseLedger  # noqa: E402
from ntv4.validation.registry import (  # noqa: E402
    FactoryRegistration,
    ReviewedRegistry,
    SourceLock,
)
from ntv4.validation.storage import (  # noqa: E402
    StorageObservationProfile,
    StorageProfileBinding,
    checked_add_u64,
    load_storage_profile,
)
from ntv4.validation.trace import TraceSegmentFloorGate  # noqa: E402
from ntv4.validation.window import (  # noqa: E402
    NS_PER_SECOND,
    ResolvedWindow,
    WindowMode,
    ns_to_rfc3339_utc,
    rfc3339_utc_to_ns,
    resolve_window,
    shift_canonical_utc_calendar_months,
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
class ExpectedArchiveProbe:
    canonical_url: str
    status: int
    content_length: int | None
    selected: bool

    def __post_init__(self) -> None:
        if type(self.canonical_url) is not str or not self.canonical_url.startswith(
            "https://"
        ):
            raise ValueError("expected archive probe URL is invalid")
        ArchivePreflightProbe(
            status=self.status,
            content_length=self.content_length,
        )
        if type(self.selected) is not bool:
            raise TypeError("expected archive probe selection must be exact")


@dataclass(frozen=True)
class ExpectedPreflightReceipt:
    receipt_sha256: str
    input_sha256: str
    exchange_info_sha256: str
    result_sha256: str
    storage_phase_ledger_sha256: str
    storage_phase_ledger: StoragePhaseLedger
    resolution_time_utc: str
    strategy_source_root: str
    data_identity_sha256: str
    selected_source_urls: tuple[str, ...]
    archive_probes: tuple[ExpectedArchiveProbe, ...]
    resolved_window: ResolvedWindow
    provider_plan: BinancePlan
    storage_observation_profile: StorageObservationProfile
    simulation_requirements_id: str
    expected_actor_evaluations: int

    def __post_init__(self) -> None:
        require_sha256(
            self.receipt_sha256,
            field_name="preflight receipt SHA-256",
        )
        require_sha256(
            self.input_sha256,
            field_name="preflight input SHA-256",
        )
        require_sha256(
            self.exchange_info_sha256,
            field_name="preflight exchange-info SHA-256",
        )
        require_sha256(
            self.result_sha256,
            field_name="preflight result SHA-256",
        )
        require_sha256(
            self.storage_phase_ledger_sha256,
            field_name="preflight storage ledger SHA-256",
        )
        if type(self.storage_phase_ledger) is not StoragePhaseLedger:
            raise TypeError("expected preflight storage ledger must be exact")
        require_canonical_utc_timestamp(self.resolution_time_utc)
        if (
            type(self.strategy_source_root) is not str
            or not Path(self.strategy_source_root).is_absolute()
        ):
            raise ValueError("expected preflight strategy source root must be absolute")
        require_sha256(
            self.data_identity_sha256,
            field_name="preflight data identity SHA-256",
        )
        if (
            type(self.selected_source_urls) is not tuple
            or not self.selected_source_urls
            or any(
                type(url) is not str or not url.startswith("https://")
                for url in self.selected_source_urls
            )
            or len(set(self.selected_source_urls)) != len(self.selected_source_urls)
        ):
            raise ValueError("expected preflight selected source URLs are invalid")
        if (
            type(self.archive_probes) is not tuple
            or not self.archive_probes
            or any(
                type(item) is not ExpectedArchiveProbe for item in self.archive_probes
            )
            or len({item.canonical_url for item in self.archive_probes})
            != len(self.archive_probes)
        ):
            raise ValueError("expected archive probe bindings are invalid")
        if not set(self.selected_source_urls).issubset(
            {item.canonical_url for item in self.archive_probes if item.selected}
        ):
            raise ValueError("selected sources are absent from archive probe bindings")
        if type(self.resolved_window) is not ResolvedWindow:
            raise TypeError("expected resolved window must be exact")
        if type(self.provider_plan) is not BinancePlan:
            raise TypeError("expected provider plan must be exact")
        if type(self.storage_observation_profile) is not StorageObservationProfile:
            raise TypeError("expected storage observation profile must be exact")
        require_sha256(
            self.simulation_requirements_id,
            field_name="expected simulation requirements SHA-256",
        )
        if (
            type(self.expected_actor_evaluations) is not int
            or self.expected_actor_evaluations <= 0
        ):
            raise ValueError("expected actor evaluations must be a positive integer")
        validate_json_count(self.expected_actor_evaluations)


@dataclass(frozen=True)
class ExpectedStageReceipt:
    receipt_sha256: str
    command: str
    result_sha256: str
    storage_phase_ledger_sha256: str
    storage_phase_ledger: StoragePhaseLedger

    def __post_init__(self) -> None:
        require_sha256(
            self.receipt_sha256,
            field_name="prior stage receipt SHA-256",
        )
        if self.command not in {"acquire", "verify", "catalog"}:
            raise ValueError("unsupported prior stage receipt command")
        require_sha256(
            self.result_sha256,
            field_name="prior stage result SHA-256",
        )
        require_sha256(
            self.storage_phase_ledger_sha256,
            field_name="prior stage storage ledger SHA-256",
        )
        if type(self.storage_phase_ledger) is not StoragePhaseLedger:
            raise TypeError("expected prior stage storage ledger must be exact")


@dataclass(frozen=True)
class StageContext:
    command: str
    bound: BoundManifest
    generation_root: Path
    fleet_lock_path: Path
    input_sha256: str
    trace_segment_floor_gate: TraceSegmentFloorGate | None = None
    expected_preflight_receipt: ExpectedPreflightReceipt | None = None
    expected_prior_receipt: ExpectedStageReceipt | None = None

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
        if self.trace_segment_floor_gate is not None:
            if self.command != "simulate":
                raise ValueError("trace segment floor gate is simulate-only")
            if type(self.trace_segment_floor_gate) is not TraceSegmentFloorGate:
                raise TypeError("trace segment floor gate must be exact")
        if self.expected_preflight_receipt is not None:
            if self.command != "acquire":
                raise ValueError("expected preflight receipt is acquire-only")
            if type(self.expected_preflight_receipt) is not ExpectedPreflightReceipt:
                raise TypeError("expected preflight receipt must be exact")
        if self.expected_prior_receipt is not None:
            expected_commands = {
                "verify": "acquire",
                "catalog": "verify",
                "simulate": "catalog",
            }
            if self.command not in expected_commands:
                raise ValueError(
                    "expected prior receipt is verify/catalog/simulate-only"
                )
            if type(self.expected_prior_receipt) is not ExpectedStageReceipt:
                raise TypeError("expected prior receipt must be exact")
            if self.expected_prior_receipt.command != expected_commands[self.command]:
                raise ValueError("expected prior receipt command is out of sequence")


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
    _validated_sources(fleet)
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


def _git_object_id(value: object, label: str) -> str:
    if (
        type(value) is not str
        or len(value) != 40
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise ValueError(
            f"{label} must be a lowercase 40-character hexadecimal identifier"
        )
    return value


def _canonical_source_path(value: object, label: str) -> str:
    if type(value) is not str:
        raise TypeError(f"{label} must be an exact string")
    relative = PurePosixPath(value)
    if (
        not value
        or relative.is_absolute()
        or relative.as_posix() != value
        or any(part in ("", ".", "..") for part in relative.parts)
        or "\\" in value
    ):
        raise ValueError(f"{label} must be a canonical relative path")
    return value


def _canonical_remote(value: object, label: str) -> str:
    if type(value) is not str:
        raise TypeError(f"{label} must be an exact string")
    if not value.isascii() or any(
        ord(character) < 0x21 or ord(character) == 0x7F for character in value
    ):
        raise ValueError(f"{label} must be a canonical HTTPS repository remote")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(
            f"{label} must be a canonical HTTPS repository remote"
        ) from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(f"{label} must be a canonical HTTPS repository remote")
    hostname = parsed.hostname
    hostname_labels = hostname.split(".")
    allowed_hostname_characters = frozenset(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
    )
    if len(hostname) > 253 or any(
        not hostname_label
        or len(hostname_label) > 63
        or hostname_label.startswith("-")
        or hostname_label.endswith("-")
        or any(
            character not in allowed_hostname_characters for character in hostname_label
        )
        for hostname_label in hostname_labels
    ):
        raise ValueError(f"{label} must be a canonical HTTPS repository remote")
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    segments = path.removeprefix("/").split("/")
    allowed_segment_characters = frozenset(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
    )
    if (
        not path.startswith("/")
        or len(segments) != 2
        or any(
            segment in {"", ".", ".."}
            or any(character not in allowed_segment_characters for character in segment)
            for segment in segments
        )
    ):
        raise ValueError(f"{label} must be a canonical HTTPS repository remote")
    normalized = f"https://{hostname.lower()}{path}"
    if value != normalized:
        raise ValueError(f"{label} must be a canonical HTTPS repository remote")
    return normalized


def _validate_ci_only_dependency(sources: Mapping[str, object]) -> None:
    ci_dependencies = _exact_object(
        sources["ci_dependencies"],
        {"strategy_test_requirements"},
        "fleet CI dependencies",
    )
    requirements = _exact_object(
        ci_dependencies["strategy_test_requirements"],
        {"commit", "path", "remote", "role", "runtime_eligible", "tree"},
        "strategy test requirements",
    )
    commit = _git_object_id(requirements["commit"], "CI dependency commit")
    tree = _git_object_id(requirements["tree"], "CI dependency tree")
    path = _canonical_source_path(requirements["path"], "CI dependency path")
    remote = _canonical_remote(requirements["remote"], "CI dependency remote")
    if requirements["role"] != "ci_only_test_dependency":
        raise ValueError("CI dependency role must remain ci_only_test_dependency")
    if requirements["runtime_eligible"] is not False:
        raise ValueError("CI dependency runtime_eligible must remain false")

    strategy = sources["strategy"]
    if type(strategy) is not dict:
        raise TypeError("fleet strategy source must be an exact object")
    strategy_commit = _git_object_id(
        strategy.get("commit"),
        "runtime strategy commit",
    )
    strategy_tree = _git_object_id(
        strategy.get("tree"),
        "runtime strategy tree",
    )
    strategy_remote = _canonical_remote(
        strategy.get("remote"),
        "runtime strategy remote",
    )
    runtime_paths = strategy.get("runtime_paths")
    if type(runtime_paths) is not list or any(
        type(runtime_path) is not str for runtime_path in runtime_paths
    ):
        raise TypeError("runtime strategy paths must be an exact string list")
    if not runtime_paths:
        raise ValueError("runtime strategy paths must be nonempty")
    canonical_runtime_paths = tuple(
        _canonical_source_path(runtime_path, "runtime strategy path")
        for runtime_path in runtime_paths
    )
    if len(set(canonical_runtime_paths)) != len(canonical_runtime_paths):
        raise ValueError("runtime strategy paths must be unique")
    if list(canonical_runtime_paths) != sorted(canonical_runtime_paths):
        raise ValueError("runtime strategy paths must be sorted")
    if (
        remote != strategy_remote
        or commit == strategy_commit
        or tree == strategy_tree
        or any(
            path == runtime_path
            or path.startswith(f"{runtime_path}/")
            or runtime_path.startswith(f"{path}/")
            for runtime_path in canonical_runtime_paths
        )
    ):
        raise ValueError("CI dependency must not resolve to the runtime source")


def _validated_sources(fleet: Mapping[str, object]) -> dict[str, object]:
    sources = _exact_object(
        fleet.get("sources"),
        {"ci_dependencies", "platform", "strategy"},
        "sources",
    )
    _validate_ci_only_dependency(sources)
    return sources


def _sha_field(value: object, label: str) -> str:
    if type(value) is not str:
        raise TypeError(f"{label} must be an exact string")
    return require_sha256(value, field_name=label)


def _validate_preflight_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {
            "archive_probe_evidence",
            "exchange_info",
            "resolution_time_utc",
            "strategy_source_root",
        },
        "preflight payload",
    )
    source_root = payload["strategy_source_root"]
    if type(source_root) is not str or not Path(source_root).is_absolute():
        raise ValueError("strategy_source_root must be an absolute exact string")
    resolution = payload["resolution_time_utc"]
    if type(resolution) is not str:
        raise TypeError("resolution_time_utc must be an exact string")
    require_canonical_utc_timestamp(resolution)

    exchange_info = _exact_object(
        payload["exchange_info"],
        {"body", "sha256"},
        "preflight exchange_info",
    )
    if type(exchange_info["body"]) is not dict:
        raise TypeError("preflight exchange_info body must be an exact object")
    exchange_body = canonical_json_bytes(exchange_info["body"])
    exchange_sha256 = _sha_field(
        exchange_info["sha256"],
        "preflight exchange_info SHA-256",
    )
    if _sha256(exchange_body) != exchange_sha256:
        raise SourceBindingMismatch("preflight exchange_info body hash mismatch")

    raw_probes = payload["archive_probe_evidence"]
    if type(raw_probes) is not list or not raw_probes:
        raise ValueError("archive_probe_evidence must be a nonempty exact list")
    probes: list[dict[str, object]] = []
    urls: list[str] = []
    for index, value in enumerate(raw_probes):
        probe = _exact_object(
            value,
            {"canonical_url", "content_length_bytes", "status"},
            f"archive_probe_evidence[{index}]",
        )
        url = probe["canonical_url"]
        if type(url) is not str or not url.startswith("https://"):
            raise ValueError("archive probe URL must be an exact HTTPS URL")
        measured = ArchivePreflightProbe(
            status=probe["status"],
            content_length=probe["content_length_bytes"],
        )
        urls.append(url)
        probes.append(
            {
                "canonical_url": url,
                "status": measured.status,
                "content_length_bytes": measured.content_length,
            }
        )
    if len(set(urls)) != len(urls):
        raise ValueError("archive probe evidence URLs must be unique")
    snapshot = load_json_strict(
        canonical_json_bytes(
            {
                "strategy_source_root": source_root,
                "resolution_time_utc": resolution,
                "exchange_info": {
                    "body": exchange_info["body"],
                    "sha256": exchange_sha256,
                },
                "archive_probe_evidence": probes,
            }
        )
    )
    if type(snapshot) is not dict:
        raise AssertionError("validated preflight payload changed shape")
    return snapshot


def _storage_phase_ledger_from_payload(
    payload: Mapping[str, object],
    *,
    expected_phase_count: int,
) -> StoragePhaseLedger:
    digest = _sha_field(
        payload.get("storage_phase_ledger_sha256"),
        "storage phase ledger SHA-256",
    )
    raw = payload.get("storage_phase_ledger")
    if _sha256(canonical_json_bytes(raw)) != digest:
        raise SourceBindingMismatch("storage phase ledger hash mismatch")
    try:
        ledger = StoragePhaseLedger.from_dict(raw)
    except (OverflowError, RuntimeError) as exc:
        raise ValueError("storage phase ledger is invalid") from exc
    expected = (
        "after_acquisition",
        "after_catalog",
        "during_trace",
        "before_publication",
        "after_publication",
    )[:expected_phase_count]
    if tuple(item.phase for item in ledger.measurements) != expected:
        raise ValueError("storage phase ledger is at the wrong stage boundary")
    if ledger.complete:
        raise ValueError("completed storage phase ledger cannot enter a stage")
    return ledger


_PREFLIGHT_RECEIPT_FIELDS = {
    "schema_version",
    "command",
    "network_policy",
    "manifest_binding_sha256",
    "generation_root",
    "input_sha256",
    "exchange_info_sha256",
    "disk_preflight",
    "result_sha256",
    "storage_phase_ledger",
    "storage_phase_ledger_sha256",
    "acquisition_preflight_complete",
    "outcome_code",
    "external_p1y_qualified",
    "external_qualification_complete",
    "release_eligible",
}


def _load_expected_preflight_receipt(
    path: Path,
    *,
    preflight_input_path: Path,
    bound: BoundManifest,
    generation_root: Path,
    fleet_lock_path: Path,
) -> ExpectedPreflightReceipt:
    if not isinstance(path, Path):
        raise TypeError("expected preflight receipt path must be pathlib.Path")
    if not isinstance(preflight_input_path, Path):
        raise TypeError("expected preflight input path must be pathlib.Path")
    if not isinstance(fleet_lock_path, Path):
        raise TypeError("fleet lock path must be pathlib.Path")
    body = path.read_bytes()
    loaded = load_json_strict(body)
    if type(loaded) is not dict or canonical_json_bytes(loaded) != body:
        raise ValueError("expected preflight receipt must be canonical JSON")
    receipt = _exact_object(
        loaded,
        _PREFLIGHT_RECEIPT_FIELDS,
        "expected preflight receipt",
    )
    if receipt["schema_version"] != "nt-v4-m2b-preflight/v2":
        raise ValueError("expected preflight receipt schema mismatch")
    if receipt["command"] != "preflight" or receipt["network_policy"] != "disabled":
        raise ValueError(
            "expected preflight receipt command or network policy mismatch"
        )
    if receipt["manifest_binding_sha256"] != bound.binding_sha256:
        raise SourceBindingMismatch("expected preflight manifest binding mismatch")
    if receipt["generation_root"] != str(generation_root):
        raise SourceBindingMismatch("expected preflight generation root mismatch")
    input_sha256 = _sha_field(
        receipt["input_sha256"],
        "preflight input SHA-256",
    )
    exchange_info_sha256 = _sha_field(
        receipt["exchange_info_sha256"],
        "preflight exchange-info SHA-256",
    )
    if (
        receipt["acquisition_preflight_complete"] is not True
        or type(receipt["outcome_code"]) is not int
        or receipt["outcome_code"] != int(OutcomeCode.SUCCESS)
        or receipt["external_p1y_qualified"] is not False
        or receipt["external_qualification_complete"] is not False
        or receipt["release_eligible"] is not False
    ):
        raise ValueError(
            "expected preflight receipt is not a successful denied release"
        )
    disk_preflight = receipt["disk_preflight"]
    if type(disk_preflight) is not dict:
        raise TypeError("expected disk preflight must be an exact object")
    result_sha256 = _sha_field(
        receipt["result_sha256"],
        "preflight result SHA-256",
    )
    if _sha256(canonical_json_bytes(disk_preflight)) != result_sha256:
        raise SourceBindingMismatch("expected preflight result hash mismatch")
    recorded_current_free_bytes = int(
        require_u64_string(disk_preflight.get("current_free_bytes"))
    )

    preflight_payload, replayed_input_sha256 = _load_stage_request(
        preflight_input_path,
        command="preflight",
        bound=bound,
        generation_root=generation_root,
    )
    if replayed_input_sha256 != input_sha256:
        raise SourceBindingMismatch("expected preflight input hash mismatch")
    replay_context = StageContext(
        command="preflight",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet_lock_path,
        input_sha256=replayed_input_sha256,
    )
    try:
        reviewed_inputs = _reviewed_preflight_inputs(
            replay_context,
            preflight_payload,
        )
        replayed_receipt = _execute_preflight(
            replay_context,
            preflight_payload,
            DEFAULT_STAGE_SERVICES,
            recorded_current_free_bytes=recorded_current_free_bytes,
        )
    except SourceBindingMismatch:
        raise
    except (OSError, OverflowError, RuntimeError, TypeError, ValueError) as exc:
        raise SourceBindingMismatch(
            "expected preflight receipt cannot replay its reviewed input"
        ) from exc
    if replayed_receipt != receipt:
        raise SourceBindingMismatch(
            "expected preflight receipt does not replay its reviewed input"
        )
    ledger_document = receipt["storage_phase_ledger"]
    ledger_sha256 = _sha_field(
        receipt["storage_phase_ledger_sha256"],
        "preflight storage ledger SHA-256",
    )
    if _sha256(canonical_json_bytes(ledger_document)) != ledger_sha256:
        raise SourceBindingMismatch("expected preflight storage ledger hash mismatch")
    ledger = StoragePhaseLedger.from_dict(ledger_document)
    data_identity = _sha_field(
        disk_preflight.get("data_requirements_id"),
        "preflight data requirements SHA-256",
    )
    replayed = StoragePhaseLedger.from_preflight(
        disk_preflight,
        result_sha256=result_sha256,
        source_identity_sha256=result_sha256,
        data_identity_sha256=data_identity,
    )
    if ledger != replayed:
        raise SourceBindingMismatch(
            "expected preflight storage ledger does not replay its receipt"
        )
    if (
        ledger.minimum_free_after_bytes
        != bound.manifest.storage.minimum_free_after_bytes
    ):
        raise SourceBindingMismatch("expected preflight disk floor changed")
    with StagingArtifactStore(generation_root) as store:
        live_current_free_bytes = store.free_bytes()
    live_required_free_bytes = checked_add_u64(
        ledger.initial_working_bytes,
        ledger.minimum_free_after_bytes,
    )
    if live_current_free_bytes < live_required_free_bytes:
        raise SourceBindingMismatch(
            "live current free bytes do not preserve the preflight disk floor"
        )
    selected_sources = disk_preflight["selected_sources"]
    if type(selected_sources) is not list:
        raise AssertionError("replayed preflight selected sources changed shape")
    selected_source_urls = tuple(item["canonical_url"] for item in selected_sources)
    archive_trace = disk_preflight["archive_selection_trace"]
    if type(archive_trace) is not list:
        raise AssertionError("replayed preflight archive trace changed shape")
    archive_probes = tuple(
        ExpectedArchiveProbe(
            canonical_url=item["canonical_url"],
            status=item["status"],
            content_length=(
                None
                if item["content_length"] is None
                else int(require_u64_string(item["content_length"]))
            ),
            selected=item["disposition"] == "selected",
        )
        for item in archive_trace
        if item["status"] is not None
    )
    if (
        disk_preflight.get("profile_id") != reviewed_inputs.profile.profile_id
        or disk_preflight.get("profile_canonical_sha256")
        != reviewed_inputs.profile.canonical_sha256
        or disk_preflight.get("simulation_requirements_id")
        != reviewed_inputs.simulation_requirements_id
        or type(disk_preflight.get("expected_actor_evaluations")) is not int
        or disk_preflight.get("expected_actor_evaluations")
        != reviewed_inputs.expected_actor_evaluations
    ):
        raise SourceBindingMismatch(
            "expected preflight profile or simulation capability changed"
        )
    return ExpectedPreflightReceipt(
        receipt_sha256=_sha256(body),
        input_sha256=input_sha256,
        exchange_info_sha256=exchange_info_sha256,
        result_sha256=result_sha256,
        storage_phase_ledger_sha256=ledger_sha256,
        storage_phase_ledger=ledger,
        resolution_time_utc=preflight_payload["resolution_time_utc"],
        strategy_source_root=preflight_payload["strategy_source_root"],
        data_identity_sha256=data_identity,
        selected_source_urls=selected_source_urls,
        archive_probes=archive_probes,
        resolved_window=reviewed_inputs.window,
        provider_plan=reviewed_inputs.provider_plan,
        storage_observation_profile=reviewed_inputs.profile,
        simulation_requirements_id=reviewed_inputs.simulation_requirements_id,
        expected_actor_evaluations=reviewed_inputs.expected_actor_evaluations,
    )


def _validate_acquire_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {
            "preflight_result_sha256",
            "resolution_time_utc",
            "storage_phase_ledger",
            "storage_phase_ledger_sha256",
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
    _storage_phase_ledger_from_payload(payload, expected_phase_count=0)
    return dict(payload)


def _validate_verify_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {
            "acquisition_result_sha256",
            "data_requirements",
            "resolved_window",
            "series",
            "storage_phase_ledger",
            "storage_phase_ledger_sha256",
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
    _storage_phase_ledger_from_payload(payload, expected_phase_count=1)
    return dict(payload)


def _validate_catalog_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {
            "verification_result_sha256",
            "materialization_input_sha256",
            "storage_phase_ledger",
            "storage_phase_ledger_sha256",
        },
        "catalog payload",
    )
    _sha_field(payload["verification_result_sha256"], "verification result SHA-256")
    _sha_field(
        payload["materialization_input_sha256"],
        "materialization input SHA-256",
    )
    _storage_phase_ledger_from_payload(payload, expected_phase_count=1)
    return dict(payload)


def _validate_simulate_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {
            "catalog_result_sha256",
            "generation_id",
            "simulation_input_sha256",
            "storage_phase_ledger",
            "storage_phase_ledger_sha256",
        },
        "simulate payload",
    )
    _sha_field(payload["catalog_result_sha256"], "catalog result SHA-256")
    _sha_field(payload["generation_id"], "generation ID")
    _sha_field(payload["simulation_input_sha256"], "simulation input SHA-256")
    _storage_phase_ledger_from_payload(payload, expected_phase_count=2)
    return dict(payload)


def _validate_qualify_payload(value: object) -> dict[str, object]:
    payload = _exact_object(
        value,
        {"simulation_result_sha256", "run_input"},
        "qualify payload",
    )
    _sha_field(payload["simulation_result_sha256"], "simulation result SHA-256")
    run_input = payload["run_input"]
    if type(run_input) is not dict:
        raise TypeError("qualification run_input must be an exact object")
    if (
        run_input.get("schema_version") == "nt-v4-m2b-pilot-only-receipt/v1"
        or run_input.get("status") == "pilot_only"
        or run_input.get("data_classification") == "external_public_six_month_pilot"
    ):
        raise ValueError("pilot-only evidence cannot enter qualification")
    if run_input.get("schema_version") != "nt-v4-m2b-p1y-run-input/v1":
        raise ValueError("qualification run_input must use the P1Y schema")
    window = run_input.get("resolved_window")
    if type(window) is dict:
        start_text = window.get("start_utc")
        end_text = window.get("end_exclusive_utc")
        if type(start_text) is str and type(end_text) is str:
            require_canonical_utc_timestamp(start_text)
            require_canonical_utc_timestamp(end_text)
            if start_text == shift_canonical_utc_calendar_months(end_text, -6):
                raise ValueError("six-calendar-month pilot window cannot qualify")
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
    expected_preflight_receipt: ExpectedPreflightReceipt | None = None,
    expected_prior_receipt: ExpectedStageReceipt | None = None,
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
    if command == "acquire":
        if expected_preflight_receipt is None:
            raise SourceBindingMismatch(
                "acquire requires an expected preflight receipt"
            )
        ledger = _storage_phase_ledger_from_payload(
            payload,
            expected_phase_count=0,
        )
        if (
            prerequisite != expected_preflight_receipt.result_sha256
            or ledger != expected_preflight_receipt.storage_phase_ledger
            or payload["storage_phase_ledger_sha256"]
            != expected_preflight_receipt.storage_phase_ledger_sha256
            or payload["resolution_time_utc"]
            != expected_preflight_receipt.resolution_time_utc
            or payload["strategy_source_root"]
            != expected_preflight_receipt.strategy_source_root
        ):
            raise SourceBindingMismatch(
                "acquire storage ledger does not bind the expected preflight receipt"
            )
    elif expected_preflight_receipt is not None:
        raise ValueError("expected preflight receipt is acquire-only")
    if command in _PRIOR_STAGE_COMMAND:
        if expected_prior_receipt is None:
            raise SourceBindingMismatch(
                f"{command} requires the exact prior receipt capability"
            )
        ledger = _storage_phase_ledger_from_payload(
            payload,
            expected_phase_count={"verify": 1, "catalog": 1, "simulate": 2}[command],
        )
        if (
            expected_prior_receipt.command != _PRIOR_STAGE_COMMAND[command]
            or prerequisite != expected_prior_receipt.result_sha256
            or payload[prerequisite_fields[command]]
            != expected_prior_receipt.result_sha256
            or ledger != expected_prior_receipt.storage_phase_ledger
            or payload["storage_phase_ledger_sha256"]
            != expected_prior_receipt.storage_phase_ledger_sha256
        ):
            raise SourceBindingMismatch(
                f"{command} request does not bind the exact prior receipt"
            )
    elif expected_prior_receipt is not None:
        raise ValueError("expected prior receipt is verify/catalog/simulate-only")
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


_PRIOR_STAGE_COMMAND = {
    "verify": "acquire",
    "catalog": "verify",
    "simulate": "catalog",
}


def _load_expected_stage_receipt(
    receipt_path: Path,
    *,
    command: str,
    bound: BoundManifest,
    generation_root: Path,
) -> ExpectedStageReceipt:
    if not isinstance(receipt_path, Path):
        raise TypeError("prior receipt path must be pathlib.Path")
    prior_command = _PRIOR_STAGE_COMMAND.get(command)
    if prior_command is None:
        raise ValueError("prior receipt is verify/catalog/simulate-only")
    body = receipt_path.read_bytes()
    loaded = load_json_strict(body)
    if type(loaded) is not dict or canonical_json_bytes(loaded) != body:
        raise SourceBindingMismatch(
            "prior receipt must be one exact canonical JSON object"
        )
    fields = {
        "schema_version",
        "command",
        "network_policy",
        "manifest_binding_sha256",
        "generation_root",
        "input_sha256",
        "result",
        "result_sha256",
        "outcome_code",
        "external_p1y_qualified",
        "external_qualification_complete",
        "release_eligible",
        "storage_phase_ledger",
        "storage_phase_ledger_sha256",
        (
            "preflight_receipt_sha256"
            if prior_command == "acquire"
            else "prior_receipt_sha256"
        ),
    }
    try:
        receipt = _exact_object(loaded, fields, "prior stage receipt")
        if receipt["schema_version"] != "nt-v4-m2b-stage-receipt/v1":
            raise ValueError("prior receipt schema mismatch")
        if receipt["command"] != prior_command:
            raise ValueError("prior receipt command is out of sequence")
        if receipt["network_policy"] != COMMAND_NETWORK_POLICY[prior_command]:
            raise ValueError("prior receipt network policy mismatch")
        if receipt["manifest_binding_sha256"] != bound.binding_sha256:
            raise ValueError("prior receipt manifest binding mismatch")
        if receipt["generation_root"] != str(generation_root):
            raise ValueError("prior receipt generation root mismatch")
        _sha_field(receipt["input_sha256"], "prior receipt input SHA-256")
        result = _validate_service_result(prior_command, receipt["result"])
        result_sha256 = _sha_field(
            receipt["result_sha256"],
            "prior receipt result SHA-256",
        )
        if result_sha256 != _sha256(canonical_json_bytes(result)):
            raise ValueError("prior receipt result digest mismatch")
        if type(receipt["outcome_code"]) is not int or receipt["outcome_code"] != int(
            OutcomeCode.SUCCESS
        ):
            raise ValueError("prior receipt outcome is not successful")
        for field_name in (
            "external_p1y_qualified",
            "external_qualification_complete",
            "release_eligible",
        ):
            if receipt[field_name] is not False:
                raise ValueError(f"prior receipt {field_name} must remain false")
        _sha_field(
            receipt[
                "preflight_receipt_sha256"
                if prior_command == "acquire"
                else "prior_receipt_sha256"
            ],
            "prior receipt chain SHA-256",
        )
        ledger = _storage_phase_ledger_from_payload(
            receipt,
            expected_phase_count={"acquire": 1, "verify": 1, "catalog": 2}[
                prior_command
            ],
        )
        ledger_sha256 = _sha_field(
            receipt["storage_phase_ledger_sha256"],
            "prior receipt storage ledger SHA-256",
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise SourceBindingMismatch(f"invalid prior receipt: {exc}") from exc
    return ExpectedStageReceipt(
        receipt_sha256=_sha256(body),
        command=prior_command,
        result_sha256=result_sha256,
        storage_phase_ledger_sha256=ledger_sha256,
        storage_phase_ledger=ledger,
    )


def _load_bound_storage_profile(context: StageContext) -> StorageObservationProfile:
    fleet = _load_yaml_mapping(context.fleet_lock_path, "fleet lock")
    sources = _validated_sources(fleet)
    platform = sources["platform"]
    if type(platform) is not dict:
        raise TypeError("fleet platform source must be an exact object")
    overlay = platform.get("development_overlay")
    if type(overlay) is not dict:
        raise TypeError("fleet development overlay must be an exact object")
    storage_raw = _exact_object(
        overlay.get("storage_profile"),
        {"canonical_sha256", "evidence", "path", "profile_id", "sha256"},
        "fleet storage profile",
    )
    path = storage_raw["path"]
    sha256 = storage_raw["sha256"]
    profile_id = storage_raw["profile_id"]
    canonical_sha256 = storage_raw["canonical_sha256"]
    if any(
        type(value) is not str for value in (path, sha256, profile_id, canonical_sha256)
    ):
        raise TypeError("fleet storage profile binding fields must be exact strings")
    if _overlay_expected_sha256(fleet, path) != sha256:
        raise SourceBindingMismatch("fleet storage profile overlay binding mismatch")
    binding = StorageProfileBinding(
        path=path,
        sha256=sha256,
        profile_id=profile_id,
        canonical_sha256=canonical_sha256,
    )
    return load_storage_profile(
        REPO_ROOT / path,
        root=REPO_ROOT,
        binding=binding,
    )


def _provider_planning_request(
    requirements: DataRequirements,
    window: ResolvedWindow,
) -> ProviderPlanningRequest:
    return ProviderPlanningRequest(
        data_requirements_id=requirements.requirements_id,
        source_binding_id=requirements.source_binding_id,
        provider_adapter_id=requirements.provider_adapter_id,
        provider_capability_id=requirements.provider_capability_id,
        venue=requirements.venue,
        market_type=requirements.market_type.value,
        instrument_selectors=tuple(
            ProviderSelectorView(
                instrument_key=item.instrument_key,
                roles=tuple(role.value for role in item.roles),
                selector_schema_version=item.selector_schema_version,
                selector_payload_sha256=item.selector_payload_sha256,
                selector_payload=item.selector_payload,
            )
            for item in requirements.instrument_selectors
        ),
        streams=tuple(
            ProviderStreamView(
                stream_id=item.stream_id,
                instrument_key=item.instrument_key,
                data_kind=item.data_kind.value,
                duration_ns=item.duration_ns,
                price_type=item.price_type,
                aggregation_type=item.aggregation_type,
                required_provider_capability_id=item.required_provider_capability_id,
            )
            for item in requirements.streams
        ),
        required_metadata_field_ids=requirements.required_metadata_field_ids,
        window=window,
        acquisition_policy_ref=PROVIDER_POLICY_ID,
    )


def _expected_actor_evaluations(
    adapter: object,
    requirements: DataRequirements,
    window: ResolvedWindow,
) -> int:
    total_order = getattr(adapter, "input_total_order_contract", None)
    if not callable(total_order):
        raise TypeError("reviewed strategy adapter lacks input total order")
    order = total_order()
    if type(order) is not dict or type(order.get("stream_order")) is not list:
        raise TypeError("reviewed input total order is malformed")
    priorities: dict[str, int] = {}
    for index, value in enumerate(order["stream_order"]):
        if type(value) is not dict:
            raise TypeError(f"input stream_order[{index}] must be an exact object")
        stream_id = value.get("stream_id")
        priority = value.get("interval_priority")
        if type(stream_id) is not str or type(priority) is not int:
            raise TypeError("input stream order identity and priority must be exact")
        if stream_id in priorities:
            raise ValueError("input stream order contains a duplicate stream")
        priorities[stream_id] = priority
    required_ids = tuple(item.stream_id for item in requirements.streams)
    if set(priorities) != set(required_ids):
        raise ValueError("input total order does not bind every required stream")
    actor_priority = max(priorities.values())
    evaluations = 0
    for stream in requirements.streams:
        if priorities[stream.stream_id] != actor_priority:
            continue
        count = expected_slot_bounds(
            start_ns=window.start_ns,
            end_exclusive_ns=window.end_exclusive_ns,
            duration_ns=stream.duration_ns,
        ).count
        evaluations = checked_add_u64(evaluations, count)
    if evaluations <= 0:
        raise ValueError("reviewed actor evaluation count must be positive")
    return evaluations


@dataclass(frozen=True)
class _ReviewedPreflightInputs:
    requirements: DataRequirements
    simulation_requirements_id: str
    window: ResolvedWindow
    profile: StorageObservationProfile
    expected_actor_evaluations: int
    exchange_body: bytes
    provider_plan: BinancePlan


def _resolve_window_at_exact_timestamp(
    context: StageContext,
    requirements: DataRequirements,
    resolution_time_utc: str,
) -> ResolvedWindow:
    require_canonical_utc_timestamp(resolution_time_utc)
    resolution_ns = rfc3339_utc_to_ns(resolution_time_utc)
    microsecond_resolution = ns_to_rfc3339_utc(resolution_ns - (resolution_ns % 1_000))
    resolution = datetime.fromisoformat(microsecond_resolution.replace("Z", "+00:00"))
    resolved = resolve_window(
        context.bound.manifest.window,
        requirements,
        utc_now=lambda: resolution,
    )
    buffer_ns = resolved.settle_buffer_seconds * NS_PER_SECOND
    if buffer_ns > resolution_ns:
        raise ValueError("settle buffer predates the supported epoch")
    settled_through_ns = resolution_ns - buffer_ns
    replacements: dict[str, object] = {
        "resolution_time_utc": resolution_time_utc,
        "resolution_time_ns": str(resolution_ns),
        "settled_through_ns": str(settled_through_ns),
    }
    if resolved.mode is WindowMode.LOOKBACK:
        alignment = int(resolved.cutoff_alignment_ns)
        end_exclusive_ns = (settled_through_ns // alignment) * alignment
        end_exclusive_utc = ns_to_rfc3339_utc(end_exclusive_ns)
        start_utc = shift_canonical_utc_calendar_months(
            end_exclusive_utc,
            -12,
        )
        replacements.update(
            {
                "start_utc": start_utc,
                "start_ns": str(rfc3339_utc_to_ns(start_utc)),
                "end_exclusive_utc": end_exclusive_utc,
                "end_exclusive_ns": str(end_exclusive_ns),
            }
        )
    return replace(resolved, **replacements)


def _reviewed_preflight_inputs(
    context: StageContext,
    payload: Mapping[str, object],
) -> _ReviewedPreflightInputs:
    adapter = _reviewed_strategy_adapter(
        context,
        Path(payload["strategy_source_root"]),
    )
    data_requirements = getattr(adapter, "data_requirements", None)
    contract_digests = getattr(adapter, "contract_digests", None)
    if not callable(data_requirements) or not callable(contract_digests):
        raise TypeError("reviewed strategy adapter lacks required contracts")
    requirements = data_requirements()
    if type(requirements) is not DataRequirements:
        raise TypeError("reviewed strategy requirements must be exact")
    digests = contract_digests()
    if type(digests) is not dict:
        raise TypeError("reviewed strategy contract digests must be an exact object")
    simulation_requirements_id = _sha_field(
        digests.get("simulation_requirements_sha256"),
        "simulation requirements SHA-256",
    )
    resolution_text = payload["resolution_time_utc"]
    if type(resolution_text) is not str:
        raise AssertionError("validated resolution time changed type")
    window = _resolve_window_at_exact_timestamp(
        context,
        requirements,
        resolution_text,
    )
    profile = _load_bound_storage_profile(context)
    expected_evaluations = _expected_actor_evaluations(
        adapter,
        requirements,
        window,
    )
    exchange_info = payload["exchange_info"]
    if type(exchange_info) is not dict:
        raise AssertionError("validated exchange evidence changed type")
    exchange_body = canonical_json_bytes(exchange_info["body"])
    planning_provider = BinanceSpotPublicAdapter(
        exchange_info_response=RawHttpResponse(
            final_url=BINANCE_SPOT_INFO,
            status=200,
            headers={"Content-Type": "application/json"},
            body=exchange_body,
        ),
        archive_request=lambda _url: (_ for _ in ()).throw(
            NetworkAccessDisabled("preflight archive GET is disabled")
        ),
        rest_request=lambda _url, _query: (_ for _ in ()).throw(
            NetworkAccessDisabled("preflight REST GET is disabled")
        ),
        sleep=lambda _seconds: None,
    )
    provider_plan = planning_provider.plan(
        _provider_planning_request(requirements, window)
    )
    return _ReviewedPreflightInputs(
        requirements=requirements,
        simulation_requirements_id=simulation_requirements_id,
        window=window,
        profile=profile,
        expected_actor_evaluations=expected_evaluations,
        exchange_body=exchange_body,
        provider_plan=provider_plan,
    )


def _execute_preflight(
    context: StageContext,
    payload: dict[str, object],
    _services: StageServices,
    *,
    recorded_current_free_bytes: int | None = None,
) -> dict[str, object]:
    if recorded_current_free_bytes is not None:
        if (
            type(recorded_current_free_bytes) is not int
            or recorded_current_free_bytes < 0
            or recorded_current_free_bytes > (1 << 64) - 1
        ):
            raise ValueError("recorded preflight current free bytes must be u64")
    reviewed = _reviewed_preflight_inputs(context, payload)
    exchange_info = payload["exchange_info"]
    raw_probes = payload["archive_probe_evidence"]
    if type(exchange_info) is not dict or type(raw_probes) is not list:
        raise AssertionError("validated preflight evidence changed type")
    probes = {
        row["canonical_url"]: ArchivePreflightProbe(
            status=row["status"],
            content_length=row["content_length_bytes"],
        )
        for row in raw_probes
    }
    used_probes: list[str] = []

    def probe(url: str) -> ArchivePreflightProbe:
        try:
            measured = probes[url]
        except KeyError as exc:
            raise ValueError(f"missing injected archive probe evidence: {url}") from exc
        used_probes.append(url)
        return measured

    def current_free(root: Path) -> int:
        if recorded_current_free_bytes is not None:
            return recorded_current_free_bytes
        filesystem = os.statvfs(root)
        return filesystem.f_bavail * filesystem.f_frsize

    provider = BinanceSpotPublicAdapter(
        exchange_info_response=RawHttpResponse(
            final_url=BINANCE_SPOT_INFO,
            status=200,
            headers={"Content-Type": "application/json"},
            body=reviewed.exchange_body,
        ),
        archive_request=lambda _url: (_ for _ in ()).throw(
            NetworkAccessDisabled("preflight archive GET is disabled")
        ),
        rest_request=lambda _url, _query: (_ for _ in ()).throw(
            NetworkAccessDisabled("preflight REST GET is disabled")
        ),
        sleep=lambda _seconds: None,
        archive_preflight_probe=probe,
        current_free_bytes=current_free,
    )
    policy = AcquisitionStoragePolicy(
        generation_root=context.generation_root,
        acquisition_policy_ref=PROVIDER_POLICY_ID,
        minimum_free_after_bytes=(
            context.bound.manifest.storage.minimum_free_after_bytes
        ),
    )
    with StagingArtifactStore(context.generation_root) as store:
        result = provider.preflight_v2(
            reviewed.provider_plan,
            policy,
            artifact_store=store,
            profile=reviewed.profile,
            expected_actor_evaluations=reviewed.expected_actor_evaluations,
            simulation_requirements_id=reviewed.simulation_requirements_id,
        )
    if type(result) is EvidenceBasedDiskPreflightResult:
        raise AssertionError("provider preflight lost its selection trace")
    if len(used_probes) != len(set(used_probes)):
        raise ValueError("archive probe evidence was consumed more than once")
    if set(used_probes) != set(probes):
        raise ValueError("archive probe evidence contains unused alternatives")
    disk_preflight = result.to_dict()
    result_sha256 = _sha256(canonical_json_bytes(disk_preflight))
    storage_ledger = StoragePhaseLedger.from_preflight(
        disk_preflight,
        result_sha256=result_sha256,
        source_identity_sha256=result_sha256,
        data_identity_sha256=result.data_requirements_id,
    ).to_dict()
    return {
        "schema_version": "nt-v4-m2b-preflight/v2",
        "command": "preflight",
        "network_policy": "disabled",
        "manifest_binding_sha256": context.bound.binding_sha256,
        "generation_root": str(context.generation_root),
        "input_sha256": context.input_sha256,
        "exchange_info_sha256": exchange_info["sha256"],
        "disk_preflight": disk_preflight,
        "result_sha256": result_sha256,
        "storage_phase_ledger": storage_ledger,
        "storage_phase_ledger_sha256": _sha256(canonical_json_bytes(storage_ledger)),
        "acquisition_preflight_complete": True,
        "outcome_code": int(OutcomeCode.SUCCESS),
        "external_p1y_qualified": False,
        "external_qualification_complete": False,
        "release_eligible": False,
    }


def _stage_receipt(
    command: str,
    context: StageContext,
    result: dict[str, object],
    *,
    storage_phase_ledger: StoragePhaseLedger | None = None,
) -> dict[str, object]:
    receipt = {
        "schema_version": "nt-v4-m2b-stage-receipt/v1",
        "command": command,
        "network_policy": COMMAND_NETWORK_POLICY[command],
        "manifest_binding_sha256": context.bound.binding_sha256,
        "generation_root": str(context.generation_root),
        "input_sha256": context.input_sha256,
        "result": result,
        "result_sha256": _sha256(canonical_json_bytes(result)),
        "outcome_code": int(OutcomeCode.SUCCESS),
        "external_p1y_qualified": False,
        "external_qualification_complete": False,
        "release_eligible": False,
    }
    if storage_phase_ledger is not None:
        document = storage_phase_ledger.to_dict()
        receipt["storage_phase_ledger"] = document
        receipt["storage_phase_ledger_sha256"] = _sha256(canonical_json_bytes(document))
    if context.expected_preflight_receipt is not None:
        receipt["preflight_receipt_sha256"] = (
            context.expected_preflight_receipt.receipt_sha256
        )
    if context.expected_prior_receipt is not None:
        receipt["prior_receipt_sha256"] = context.expected_prior_receipt.receipt_sha256
    return receipt


_STORAGE_INVENTORY_COMPONENTS = {
    "after_acquisition": frozenset({"source"}),
    "after_catalog": frozenset(
        {"source", "spool", "sqlite", "catalog", "receipt", "inventory"}
    ),
    "during_trace": frozenset(
        {
            "source",
            "spool",
            "sqlite",
            "catalog",
            "receipt",
            "inventory",
            "trace",
        }
    ),
}


def _inventory_relative_path(value: object) -> str:
    if type(value) is not str or not value:
        raise TypeError("storage inventory relative_path must be a nonempty string")
    relative = PurePosixPath(value)
    if (
        relative.is_absolute()
        or relative.as_posix() != value
        or any(part in ("", ".", "..") for part in relative.parts)
    ):
        raise ValueError("storage inventory path escapes or is not canonical")
    return value


class _PinnedGenerationRoot:
    """Hold one generation-root inode across an injected stage service call."""

    def __init__(self, root: Path, *, create: bool = False) -> None:
        if not isinstance(root, Path) or not root.is_absolute():
            raise ValueError("storage generation root must be an absolute path")
        if create:
            root.mkdir(parents=True, exist_ok=True)
        flags = os.O_RDONLY | os.O_DIRECTORY
        flags |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(root, flags)
        metadata = os.fstat(descriptor)
        if not stat.S_ISDIR(metadata.st_mode):
            os.close(descriptor)
            raise ValueError("storage generation root must be a directory")
        self._root = root
        self._descriptor = descriptor
        self._identity = (metadata.st_dev, metadata.st_ino)

    def __enter__(self) -> _PinnedGenerationRoot:
        self._require_open()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _require_open(self) -> int:
        if self._descriptor < 0:
            raise RuntimeError("storage generation root capability is closed")
        return self._descriptor

    def close(self) -> None:
        if self._descriptor >= 0:
            os.close(self._descriptor)
            self._descriptor = -1

    def _require_path_identity(self) -> None:
        try:
            current = os.stat(self._root, follow_symlinks=False)
        except FileNotFoundError as exc:
            raise ValueError("storage generation root identity changed") from exc
        if (
            not stat.S_ISDIR(current.st_mode)
            or (current.st_dev, current.st_ino) != self._identity
        ):
            raise ValueError("storage generation root identity changed")

    @staticmethod
    def _read_file_at(
        directory_fd: int,
        name: str,
        expected: os.stat_result,
    ) -> tuple[int, str]:
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(name, flags, dir_fd=directory_fd)
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (
                expected.st_dev,
                expected.st_ino,
            ):
                raise ValueError("storage inventory file identity changed")
            size = 0
            digest = hashlib.sha256()
            while True:
                chunk = os.read(descriptor, 1024 * 1024)
                if not chunk:
                    break
                size = checked_add_u64(size, len(chunk))
                digest.update(chunk)
            completed = os.fstat(descriptor)
            if (
                size != opened.st_size
                or completed.st_size != opened.st_size
                or completed.st_mtime_ns != opened.st_mtime_ns
            ):
                raise ValueError("storage inventory file changed during measurement")
            return size, digest.hexdigest()
        finally:
            os.close(descriptor)

    def _scan_directory(
        self,
        directory_fd: int,
        prefix: tuple[str, ...],
        files: dict[str, tuple[int, str]],
    ) -> None:
        with os.scandir(directory_fd) as iterator:
            entries = list(iterator)
        try:
            entries.sort(key=lambda entry: entry.name.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise ValueError("storage inventory path is not valid UTF-8") from exc
        directory_flags = os.O_RDONLY | os.O_DIRECTORY
        directory_flags |= getattr(os, "O_CLOEXEC", 0)
        directory_flags |= getattr(os, "O_NOFOLLOW", 0)
        for entry in entries:
            name = entry.name
            if not name or name in (".", "..") or "/" in name:
                raise ValueError("storage inventory path is not canonical")
            metadata = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
            if stat.S_ISLNK(metadata.st_mode):
                raise ValueError("storage inventory cannot contain symbolic links")
            relative_parts = prefix + (name,)
            relative_path = "/".join(relative_parts)
            if stat.S_ISDIR(metadata.st_mode):
                child = os.open(name, directory_flags, dir_fd=directory_fd)
                try:
                    opened = os.fstat(child)
                    if (opened.st_dev, opened.st_ino) != (
                        metadata.st_dev,
                        metadata.st_ino,
                    ):
                        raise ValueError("storage inventory directory identity changed")
                    self._scan_directory(child, relative_parts, files)
                finally:
                    os.close(child)
            elif stat.S_ISREG(metadata.st_mode):
                files[relative_path] = self._read_file_at(
                    directory_fd,
                    name,
                    metadata,
                )
            else:
                raise ValueError("storage inventory contains a non-regular entry")

    def scan_files(self) -> dict[str, tuple[int, str]]:
        self._require_path_identity()
        files: dict[str, tuple[int, str]] = {}
        self._scan_directory(self._require_open(), (), files)
        self._require_path_identity()
        return files

    def current_free_bytes(self) -> int:
        self._require_path_identity()
        filesystem = os.fstatvfs(self._require_open())
        self._require_path_identity()
        return filesystem.f_bavail * filesystem.f_frsize


def _scan_generation_files(generation_root: Path) -> dict[str, tuple[int, str]]:
    with _PinnedGenerationRoot(generation_root) as capability:
        return capability.scan_files()


def _storage_inventory_document(
    generation_root: Path,
    components: Mapping[str, str],
) -> dict[str, object]:
    measured = _scan_generation_files(generation_root)
    if set(measured) != set(components):
        raise ValueError("storage component labels do not cover the exact inventory")
    return {
        "schema_version": "nt-v4-storage-component-inventory/v1",
        "files": [
            {
                "component": components[relative_path],
                "relative_path": relative_path,
                "size_bytes": measured[relative_path][0],
                "sha256": measured[relative_path][1],
            }
            for relative_path in sorted(measured, key=lambda item: item.encode("utf-8"))
        ],
    }


def _validate_storage_inventory(
    *,
    context: StageContext,
    evidence: Mapping[str, object],
    phase: str,
    ledger: StoragePhaseLedger,
    generation_root_capability: _PinnedGenerationRoot,
) -> tuple[dict[str, int], dict[str, dict[str, object]], int]:
    inventory = _exact_object(
        evidence.get("storage_inventory"),
        {"schema_version", "files"},
        f"{phase} storage inventory",
    )
    if inventory["schema_version"] != "nt-v4-storage-component-inventory/v1":
        raise ValueError("storage inventory schema mismatch")
    raw_files = inventory["files"]
    if type(raw_files) is not list or not raw_files:
        raise ValueError("storage inventory files must be a nonempty exact list")
    allowed_components = _STORAGE_INVENTORY_COMPONENTS[phase]
    declared: dict[str, dict[str, object]] = {}
    ordered_paths: list[str] = []
    totals = {component: 0 for component in allowed_components}
    for index, raw in enumerate(raw_files):
        item = _exact_object(
            raw,
            {"component", "relative_path", "size_bytes", "sha256"},
            f"storage inventory file[{index}]",
        )
        component = item["component"]
        if type(component) is not str or component not in allowed_components:
            raise ValueError("storage inventory component is not allowed at this phase")
        relative_path = _inventory_relative_path(item["relative_path"])
        if relative_path in declared:
            raise ValueError("storage inventory paths must be unique")
        size = item["size_bytes"]
        if type(size) is not int or size < 0:
            raise ValueError("storage inventory size must be nonnegative exact integer")
        digest = _sha_field(item["sha256"], "storage inventory file SHA-256")
        declared[relative_path] = {
            "component": component,
            "relative_path": relative_path,
            "size_bytes": size,
            "sha256": digest,
        }
        ordered_paths.append(relative_path)
        totals[component] = checked_add_u64(totals[component], size)
    if ordered_paths != sorted(ordered_paths, key=lambda item: item.encode("utf-8")):
        raise ValueError("storage inventory paths are not canonically ordered")
    if set(item["component"] for item in declared.values()) != allowed_components:
        raise ValueError("storage inventory omits a required phase component")
    measured = generation_root_capability.scan_files()
    if set(measured) != set(declared):
        raise ValueError("storage inventory does not exactly cover generation files")
    for relative_path, (size, digest) in measured.items():
        item = declared[relative_path]
        if item["size_bytes"] != size or item["sha256"] != digest:
            raise ValueError("storage inventory file size or hash mismatch")
    projected = dict(ledger.projected_components)
    if phase != "after_acquisition" and totals["source"] != projected["source"]:
        raise ValueError("storage inventory source bytes changed after acquisition")
    if phase == "during_trace":
        retained = sum(
            totals[name]
            for name in ("spool", "sqlite", "catalog", "receipt", "inventory")
        )
        if retained != projected["retained_market"]:
            raise ValueError("trace inventory changed catalog-retained bytes")
    current_free = generation_root_capability.current_free_bytes()
    return totals, declared, current_free


def _validate_trace_floor_evidence(
    *,
    context: StageContext,
    evidence: Mapping[str, object],
    gate: TraceSegmentFloorGate,
    declared: Mapping[str, Mapping[str, object]],
) -> None:
    receipt = gate.to_dict()
    if evidence.get("trace_segment_floor_gate") != receipt:
        raise ValueError("trace segment floor evidence differs from the CLI gate")
    if receipt["sealed"] is not True:
        raise ValueError("trace segment floor gate was not sealed by the writer")
    relative_directory = _inventory_relative_path(
        evidence.get("streaming_trace_directory")
    )
    trace_directory = context.generation_root / PurePosixPath(relative_directory)
    manifest_path = trace_directory / "manifest.json"
    body = manifest_path.read_bytes()
    raw = load_json_strict(body)
    if canonical_json_bytes(raw) != body or type(raw) is not dict:
        raise ValueError("streaming trace manifest must be canonical")
    if raw.get("schema_version") != "nt-v4-validation-trace-stream-manifest/v1":
        raise ValueError("streaming trace manifest schema mismatch")
    segments = raw.get("segments")
    measurements = receipt["measurements"]
    if type(segments) is not list or type(measurements) is not list:
        raise TypeError("trace segment evidence must be exact lists")
    if len(segments) != len(measurements):
        raise ValueError("trace floor evidence does not cover the strict manifest")
    for ordinal, (segment, measurement) in enumerate(
        zip(segments, measurements, strict=True)
    ):
        if type(segment) is not dict or type(measurement) is not dict:
            raise TypeError("trace segment evidence entries must be exact objects")
        expected = {
            "ordinal": ordinal,
            "compressed_size": str(segment.get("compressed_size")),
            "compressed_sha256": segment.get("compressed_sha256"),
        }
        if any(measurement.get(field) != value for field, value in expected.items()):
            raise ValueError("trace floor evidence differs from the strict manifest")
        file_name = segment.get("file_name")
        if type(file_name) is not str:
            raise TypeError("trace segment file_name must be an exact string")
        relative_path = f"{relative_directory}/{file_name}"
        item = declared.get(relative_path)
        if (
            item is None
            or item.get("component") != "trace"
            or item.get("size_bytes") != segment.get("compressed_size")
            or item.get("sha256") != segment.get("compressed_sha256")
        ):
            raise ValueError("trace manifest segment differs from exact inventory")


def _advance_storage_phase(
    *,
    context: StageContext,
    generation_root_capability: _PinnedGenerationRoot,
    payload: Mapping[str, object],
    result: Mapping[str, object],
    phase: str,
    expected_phase_count: int,
    trace_segment_floor_gate: TraceSegmentFloorGate | None = None,
) -> StoragePhaseLedger:
    ledger = _storage_phase_ledger_from_payload(
        payload,
        expected_phase_count=expected_phase_count,
    )
    evidence = result.get("evidence")
    if type(evidence) is not dict:
        raise TypeError("stage evidence must be an exact object")
    measurement = _exact_object(
        evidence.get("storage_measurement"),
        {
            "actual_component_bytes",
            "current_free_bytes",
            "data_identity_sha256",
            "phase",
            "source_identity_sha256",
        },
        f"{phase} storage measurement",
    )
    if measurement["phase"] != phase:
        raise ValueError("storage measurement phase mismatch")
    reported_actual = measurement["actual_component_bytes"]
    if type(reported_actual) is not dict:
        raise TypeError("actual component bytes must be an exact object")
    reported_free = measurement["current_free_bytes"]
    if type(reported_free) is not int:
        raise TypeError("current free bytes must be an exact integer")
    source_identity = measurement["source_identity_sha256"]
    data_identity = measurement["data_identity_sha256"]
    if type(source_identity) is not str or type(data_identity) is not str:
        raise TypeError("storage measurement identities must be exact strings")
    totals, declared, current_free = _validate_storage_inventory(
        context=context,
        evidence=evidence,
        phase=phase,
        ledger=ledger,
        generation_root_capability=generation_root_capability,
    )
    if phase == "after_acquisition":
        actual = {"source": totals["source"]}
    elif phase == "after_catalog":
        actual = {
            "retained_market": sum(
                totals[name]
                for name in ("spool", "sqlite", "catalog", "receipt", "inventory")
            )
        }
    else:
        actual = {"trace": totals["trace"]}
        if trace_segment_floor_gate is None:
            raise ValueError("simulate did not receive the CLI trace floor gate")
        _validate_trace_floor_evidence(
            context=context,
            evidence=evidence,
            gate=trace_segment_floor_gate,
            declared=declared,
        )
    measurement["actual_component_bytes"] = actual
    measurement["current_free_bytes"] = current_free
    return ledger.advance(
        phase=phase,
        actual_component_bytes=actual,
        source_identity_sha256=source_identity,
        data_identity_sha256=data_identity,
        current_free_bytes=current_free,
    )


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
    except (OSError, KeyError, OverflowError, TypeError, ValueError) as exc:
        raise StageExecutionFailure(_STAGE_FAILURE_CODE[command], str(exc)) from exc


def _execute_acquire(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    expected_preflight = context.expected_preflight_receipt
    if expected_preflight is None:
        raise SourceBindingMismatch("acquire requires an expected preflight receipt")
    input_ledger = _storage_phase_ledger_from_payload(
        payload,
        expected_phase_count=0,
    )
    if input_ledger != expected_preflight.storage_phase_ledger:
        raise SourceBindingMismatch(
            "acquire storage ledger changed after expected preflight binding"
        )
    try:
        with _PinnedGenerationRoot(
            context.generation_root,
            create=True,
        ) as generation_root_capability:
            required_free_bytes = checked_add_u64(
                input_ledger.initial_working_bytes,
                input_ledger.minimum_free_after_bytes,
            )
            if generation_root_capability.current_free_bytes() < required_free_bytes:
                raise SourceBindingMismatch(
                    "live current free bytes do not preserve the preflight disk floor"
                )
            result = _call_stage_service(
                "acquire",
                services.acquire,
                context,
                payload,
            )
            ledger = _advance_storage_phase(
                context=context,
                generation_root_capability=generation_root_capability,
                payload=payload,
                result=result,
                phase="after_acquisition",
                expected_phase_count=0,
            )
    except (StageExecutionFailure, SourceBindingMismatch):
        raise
    except (
        OSError,
        KeyError,
        OverflowError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        raise StageExecutionFailure(_STAGE_FAILURE_CODE["acquire"], str(exc)) from exc
    return _stage_receipt(
        "acquire",
        context,
        result,
        storage_phase_ledger=ledger,
    )


def _execute_verify(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    result = _call_stage_service("verify", services.verify, context, payload)
    ledger = _storage_phase_ledger_from_payload(payload, expected_phase_count=1)
    return _stage_receipt(
        "verify",
        context,
        result,
        storage_phase_ledger=ledger,
    )


def _execute_catalog(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    try:
        with _PinnedGenerationRoot(
            context.generation_root,
            create=True,
        ) as generation_root_capability:
            result = _call_stage_service("catalog", services.catalog, context, payload)
            ledger = _advance_storage_phase(
                context=context,
                generation_root_capability=generation_root_capability,
                payload=payload,
                result=result,
                phase="after_catalog",
                expected_phase_count=1,
            )
    except (StageExecutionFailure, SourceBindingMismatch):
        raise
    except (
        OSError,
        KeyError,
        OverflowError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        raise StageExecutionFailure(_STAGE_FAILURE_CODE["catalog"], str(exc)) from exc
    return _stage_receipt(
        "catalog",
        context,
        result,
        storage_phase_ledger=ledger,
    )


def _execute_simulate(
    context: StageContext,
    payload: dict[str, object],
    services: StageServices,
) -> dict[str, object]:
    try:
        with _PinnedGenerationRoot(
            context.generation_root,
            create=True,
        ) as generation_root_capability:
            input_ledger = _storage_phase_ledger_from_payload(
                payload,
                expected_phase_count=2,
            )
            trace_segment_floor_gate = TraceSegmentFloorGate(
                task_root=context.generation_root,
                minimum_free_bytes=input_ledger.minimum_free_after_bytes,
                preflight_result_sha256=input_ledger.preflight_result_sha256,
                source_identity_sha256=input_ledger.source_identity_sha256,
                data_identity_sha256=input_ledger.data_identity_sha256,
            )
            gated_context = replace(
                context,
                trace_segment_floor_gate=trace_segment_floor_gate,
            )
            result = _call_stage_service(
                "simulate",
                services.simulate,
                gated_context,
                payload,
            )
            ledger = _advance_storage_phase(
                context=context,
                generation_root_capability=generation_root_capability,
                payload=payload,
                result=result,
                phase="during_trace",
                expected_phase_count=2,
                trace_segment_floor_gate=trace_segment_floor_gate,
            )
    except (StageExecutionFailure, SourceBindingMismatch):
        raise
    except (
        OSError,
        KeyError,
        OverflowError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        raise StageExecutionFailure(_STAGE_FAILURE_CODE["simulate"], str(exc)) from exc
    return _stage_receipt(
        "simulate",
        context,
        result,
        storage_phase_ledger=ledger,
    )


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


def _snapshot_acquisition_artifacts(
    store: StagingArtifactStore,
    artifacts: object,
) -> tuple[list[str], list[dict[str, object]], dict[str, dict[str, object]]]:
    """Project the exact reviewed provider graph while its store is live."""

    if type(store) is not StagingArtifactStore:
        raise TypeError("artifact projector requires an exact staging store")
    if type(artifacts) is not tuple:
        raise TypeError("acquisition artifacts must be an exact tuple")
    references: dict[str, dict[str, object]] = {}
    active: set[int] = set()

    def reference_document(reference: object) -> dict[str, object]:
        if type(reference) is not StoredArtifactReference:
            raise TypeError("provider artifact reference must be exact")
        if not store.owns_reference(reference):
            raise ValueError(
                "provider artifact reference is not owned by the live store"
            )
        document = {
            "capability": reference.capability,
            "relative_path": reference.relative_path,
            "sha256": reference.sha256,
            "size_bytes": reference.size_bytes,
        }
        previous = references.setdefault(reference.relative_path, document)
        if previous != document:
            raise ValueError(
                "provider artifact reference path has conflicting identity"
            )
        return document

    def visit(value: object) -> dict[str, object]:
        identity = id(value)
        if identity in active:
            raise ValueError("provider artifact provenance graph contains a cycle")
        active.add(identity)
        try:
            if type(value) is StoredArtifactReference:
                return {
                    "artifact_type": "StoredArtifactReference",
                    **reference_document(value),
                }
            if type(value) is StoredHttpResponse:
                return {
                    "artifact_type": "StoredHttpResponse",
                    "request_url": value.request_url,
                    "query_parameters": [list(item) for item in value.query_parameters],
                    "request_sequence": value.request_sequence,
                    "final_url": value.final_url,
                    "status": value.status,
                    "content_type": value.content_type,
                    "date": value.date,
                    "etag": value.etag,
                    "body_reference": reference_document(value.body_reference),
                    "body_sha256": value.body_sha256,
                    "retrieved_at_utc": value.retrieved_at_utc,
                }
            if type(value) is ExchangeInfoArtifact:
                return {
                    "artifact_type": "ExchangeInfoArtifact",
                    "request_url": value.request_url,
                    "response": visit(value.response),
                    "upstream_binding_sha256": value.upstream_binding_sha256,
                }
            if type(value) is StoredVerifiedArchive:
                return {
                    "artifact_type": "StoredVerifiedArchive",
                    "zip_reference": reference_document(value.zip_reference),
                    "checksum_reference": reference_document(value.checksum_reference),
                    "member_reference": reference_document(value.member_reference),
                    "zip_sha256": value.zip_sha256,
                    "member_sha256": value.member_sha256,
                    "row_count": value.row_count,
                }
            if type(value) is ArchiveArtifact:
                return {
                    "artifact_type": "ArchiveArtifact",
                    "cadence": value.cadence.value,
                    "period": value.period,
                    "zip_url": value.zip_url,
                    "responses": [visit(item) for item in value.responses],
                    "verified": (
                        None if value.verified is None else visit(value.verified)
                    ),
                    "status": value.status.value,
                }
            if type(value) is StoredRestPageEvidence:
                return {
                    "artifact_type": "StoredRestPageEvidence",
                    "request_sequence": value.request_sequence,
                    "row_count": value.row_count,
                    "first_open_ms": value.first_open_ms,
                    "last_open_ms": value.last_open_ms,
                    "response": visit(value.response),
                }
            if type(value) is StoredRestRepairArtifact:
                return {
                    "artifact_type": "StoredRestRepairArtifact",
                    "provider_symbol": value.provider_symbol,
                    "provider_interval": value.provider_interval,
                    "start_time_ms": value.start_time_ms,
                    "end_time_ms": value.end_time_ms,
                    "status": value.status.value,
                    "outcome": int(value.outcome),
                    "errors": list(value.errors),
                    "responses": [visit(item) for item in value.responses],
                    "pages": [visit(item) for item in value.pages],
                }
            if type(value) is BinanceFirstPublicBarEvidence:
                return {
                    "artifact_type": "FirstPublicBarEvidence",
                    "first_public_open_ns": value.first_public_open_ns,
                    "response_sha256": value.response_sha256,
                }
            if type(value) is FirstPublicBarArtifact:
                return {
                    "artifact_type": "FirstPublicBarArtifact",
                    "provider_symbol": value.provider_symbol,
                    "provider_interval": value.provider_interval,
                    "evidence": (
                        None if value.evidence is None else visit(value.evidence)
                    ),
                    "responses": [visit(item) for item in value.responses],
                    "outcome": int(value.outcome),
                    "errors": list(value.errors),
                }
            if type(value) is IdenticalArchiveOverlap:
                return {
                    "artifact_type": "IdenticalArchiveOverlap",
                    "instrument_id": value.instrument_id,
                    "bar_interval_ns": value.bar_interval_ns,
                    "source_open_ns": value.source_open_ns,
                    "source_artifact_ids": list(value.source_artifact_ids),
                }
            if type(value) is BinanceDiskPreflightResult:
                return {
                    "artifact_type": "BinanceDiskPreflightResult",
                    **value.to_dict(),
                    "component_bytes": {
                        name: str(amount)
                        for name, amount in sorted(value.component_bytes.items())
                    },
                }
            if type(value) is BinanceEvidenceBasedDiskPreflightResult:
                return {
                    "artifact_type": "BinanceEvidenceBasedDiskPreflightResult",
                    **value.to_dict(),
                }
            raise TypeError(
                f"unsupported provider artifact type: {type(value).__name__}"
            )
        finally:
            active.remove(identity)

    artifact_types = [type(item).__name__ for item in artifacts]
    provenance = [visit(item) for item in artifacts]
    canonical = load_json_strict(canonical_json_bytes(provenance))
    if type(canonical) is not list or canonical != provenance:
        raise ValueError("provider artifact provenance is not canonical JSON")
    return artifact_types, provenance, references


def _default_acquire_service(
    context: StageContext,
    payload: dict[str, object],
) -> dict[str, object]:
    import time

    expected_preflight = context.expected_preflight_receipt
    if expected_preflight is None:
        raise SourceBindingMismatch(
            "default acquisition requires the replayed preflight capability"
        )
    ledger = _storage_phase_ledger_from_payload(payload, expected_phase_count=0)
    if (
        ledger.source_identity_sha256 != expected_preflight.result_sha256
        or ledger.data_identity_sha256 != expected_preflight.data_identity_sha256
    ):
        raise SourceBindingMismatch(
            "acquisition source or data identity changed after preflight"
        )
    source_root = Path(payload["strategy_source_root"])
    adapter = _reviewed_strategy_adapter(context, source_root)
    data_requirements = getattr(adapter, "data_requirements", None)
    if not callable(data_requirements):
        raise TypeError("reviewed strategy adapter lacks data requirements")
    requirements = data_requirements()
    if type(requirements) is not DataRequirements:
        raise TypeError("reviewed strategy requirements must be exact")
    if requirements.requirements_id != expected_preflight.data_identity_sha256:
        raise SourceBindingMismatch(
            "acquisition data identity changed after preflight replay"
        )
    resolution_text = payload["resolution_time_utc"]
    if type(resolution_text) is not str:
        raise TypeError("resolution_time_utc must be an exact string")
    window = _resolve_window_at_exact_timestamp(
        context,
        requirements,
        resolution_text,
    )
    if window != expected_preflight.resolved_window:
        raise SourceBindingMismatch(
            "acquisition resolved window changed after preflight replay"
        )
    exchange_info = _public_http_request(BINANCE_SPOT_INFO)
    if type(exchange_info) is not RawHttpResponse:
        raise TypeError("exchange metadata transport returned an invalid response")
    exchange_document = load_json_strict(exchange_info.body)
    if type(exchange_document) is not dict:
        raise ValueError("exchange metadata must be an exact object")
    logical_exchange_body = canonical_json_bytes(exchange_document)
    logical_exchange_sha256 = _sha256(logical_exchange_body)
    if logical_exchange_sha256 != expected_preflight.exchange_info_sha256:
        raise SourceBindingMismatch(
            "acquisition exchange metadata changed after preflight"
        )
    archive_probes = {
        item.canonical_url: item for item in expected_preflight.archive_probes
    }

    def expected_archive_probe(url: str) -> ExpectedArchiveProbe:
        try:
            return archive_probes[url]
        except KeyError as exc:
            raise SourceBindingMismatch(
                "acquisition source is outside the replayed preflight trace"
            ) from exc

    def approved_preflight_probe(url: str) -> ArchivePreflightProbe:
        expected_probe = expected_archive_probe(url)
        return ArchivePreflightProbe(
            status=expected_probe.status,
            content_length=expected_probe.content_length,
        )

    def approved_archive_request(url: str) -> RawHttpResponse:
        expected_probe = expected_archive_probe(url)
        response = _public_http_request(url)
        if type(response) is not RawHttpResponse:
            raise TypeError("archive transport returned an invalid response")
        if response.status != expected_probe.status or (
            expected_probe.content_length is not None
            and len(response.body) != expected_probe.content_length
        ):
            raise SourceBindingMismatch(
                "acquisition source evidence changed after preflight"
            )
        return response

    def require_reviewed_logical_plan(plan: object) -> BinancePlan:
        if type(plan) is not BinancePlan:
            raise TypeError("acquisition provider plan must be exact")
        logical_plan = replace(
            plan,
            exchange_info_body=logical_exchange_body,
            exchange_info_sha256=logical_exchange_sha256,
        )
        if logical_plan != expected_preflight.provider_plan:
            raise SourceBindingMismatch(
                "acquisition provider plan changed after preflight replay"
            )
        return plan

    def expected_actor_evaluations(plan: BinancePlan) -> int:
        require_reviewed_logical_plan(plan)
        return expected_preflight.expected_actor_evaluations

    provider = BinanceSpotPublicAdapter(
        exchange_info_response=exchange_info,
        archive_request=approved_archive_request,
        rest_request=lambda url, query: _public_http_request(url, query),
        sleep=time.sleep,
        archive_preflight_probe=approved_preflight_probe,
        storage_observation_profile=(expected_preflight.storage_observation_profile),
        expected_actor_evaluations=expected_actor_evaluations,
        simulation_requirements_id=(expected_preflight.simulation_requirements_id),
    )
    reviewed_plan = provider.plan(_provider_planning_request(requirements, window))
    require_reviewed_logical_plan(reviewed_plan)
    planned_source_urls = {
        url
        for item in reviewed_plan.items
        for request in item.archive_requests
        for url in (request.zip_url, request.checksum_url)
    }
    if not set(archive_probes).issubset(planned_source_urls):
        raise SourceBindingMismatch(
            "preflight trace contains a source outside the acquisition plan"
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
    store = StagingArtifactStore(context.generation_root)
    try:
        result = coordinate_acquisition(
            requirements,
            window,
            policy,
            BINANCE_ADAPTER_ID,
            provider_registry,
            artifact_store=store,
        )
        outcome = result.outcome
        candidate_count = result.candidates.count
        candidate_stream_sha256 = result.candidates.sha256
        artifact_types, artifact_provenance, references = (
            _snapshot_acquisition_artifacts(store, result.artifacts)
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
    finally:
        store.revoke()
    if outcome is not OutcomeCode.SUCCESS:
        raise StageExecutionFailure(
            outcome,
            "required acquisition child failed",
        )
    actual_source_bytes = 0
    for reference in references.values():
        actual_source_bytes = checked_add_u64(
            actual_source_bytes,
            reference["size_bytes"],
        )
    storage_inventory = _storage_inventory_document(
        context.generation_root,
        {relative_path: "source" for relative_path in references},
    )
    inventory_identities = {
        item["relative_path"]: {
            "capability": references[item["relative_path"]]["capability"],
            "relative_path": item["relative_path"],
            "sha256": item["sha256"],
            "size_bytes": item["size_bytes"],
        }
        for item in storage_inventory["files"]
    }
    if inventory_identities != references:
        raise ValueError("acquisition references differ from exact file identities")
    filesystem = os.statvfs(context.generation_root)
    return {
        "schema_version": "nt-v4-m2b-acquire-result/v1",
        "command": "acquire",
        "evidence": {
            "data_requirements_id": requirements.requirements_id,
            "resolved_window": window.to_dict(),
            "candidate_count": candidate_count,
            "candidate_stream_sha256": candidate_stream_sha256,
            "artifact_types": artifact_types,
            "artifact_provenance": artifact_provenance,
            "artifact_provenance_sha256": _sha256(
                canonical_json_bytes(artifact_provenance)
            ),
            "children": child_outcomes,
            "storage_inventory": storage_inventory,
            "storage_measurement": {
                "phase": "after_acquisition",
                "actual_component_bytes": {"source": actual_source_bytes},
                "current_free_bytes": filesystem.f_bavail * filesystem.f_frsize,
                "source_identity_sha256": ledger.source_identity_sha256,
                "data_identity_sha256": ledger.data_identity_sha256,
            },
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
    acquire.add_argument("--preflight-input", type=Path)
    acquire.add_argument("--preflight-receipt", type=Path)
    acquire.add_argument("--authorize-public-egress", action="store_true")
    for command in ("verify", "catalog", "simulate", "qualify"):
        stage = subparsers.add_parser(command)
        stage.add_argument("--input", type=Path, required=True)
        if command in {"verify", "catalog", "simulate"}:
            stage.add_argument("--prior-receipt", type=Path)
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
        expected_preflight_receipt: ExpectedPreflightReceipt | None = None
        expected_prior_receipt: ExpectedStageReceipt | None = None
        if args.command == "acquire":
            preflight_receipt_path = args.preflight_receipt
            preflight_input_path = args.preflight_input
            if preflight_receipt_path is not None and preflight_input_path is not None:
                expected_preflight_receipt = _load_expected_preflight_receipt(
                    preflight_receipt_path,
                    preflight_input_path=preflight_input_path,
                    bound=bound,
                    generation_root=generation_root,
                    fleet_lock_path=args.fleet_lock,
                )
        elif args.command in _PRIOR_STAGE_COMMAND and args.prior_receipt is not None:
            expected_prior_receipt = _load_expected_stage_receipt(
                args.prior_receipt,
                command=args.command,
                bound=bound,
                generation_root=generation_root,
            )
        payload, input_sha256 = _load_stage_request(
            input_path,
            command=args.command,
            bound=bound,
            generation_root=generation_root,
            expected_preflight_receipt=expected_preflight_receipt,
            expected_prior_receipt=expected_prior_receipt,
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
            expected_preflight_receipt=expected_preflight_receipt,
            expected_prior_receipt=expected_prior_receipt,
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
