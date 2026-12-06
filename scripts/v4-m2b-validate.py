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
import hashlib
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
)
from ntv4.validation.config import (  # noqa: E402
    OperatorManifest,
    load_operator_manifest,
)
from ntv4.validation.outcomes import OutcomeCode  # noqa: E402
from ntv4.validation.registry import (  # noqa: E402
    FactoryRegistration,
    ReviewedRegistry,
    SourceLock,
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


def _preflight_receipt(
    bound: BoundManifest, generation_root: Path
) -> dict[str, object]:
    filesystem = _nearest_existing(generation_root)
    stats = os.statvfs(filesystem)
    free_bytes = stats.f_bavail * stats.f_frsize
    return {
        "schema_version": "nt-v4-m2b-preflight/v1",
        "command": "preflight",
        "network_policy": "disabled",
        "manifest_binding_sha256": bound.binding_sha256,
        "generation_root": str(generation_root),
        "current_free_bytes": free_bytes,
        "minimum_free_after_bytes": (bound.manifest.storage.minimum_free_after_bytes),
        "projected_free_after_bytes": None,
        "acquisition_preflight_complete": False,
        "external_p1y_qualified": False,
        "release_eligible": False,
    }


def _local_stage_receipt(
    command: str,
    bound: BoundManifest,
    generation_root: Path,
    input_path: Path,
) -> dict[str, object]:
    body = input_path.read_bytes()
    loaded = load_json_strict(body)
    if type(loaded) is not dict:
        raise ValueError("stage input must be a canonical JSON object")
    if canonical_json_bytes(loaded) != body:
        raise ValueError("stage input must be canonical JSON without framing")
    return {
        "schema_version": "nt-v4-m2b-local-stage/v1",
        "command": command,
        "network_policy": "disabled",
        "manifest_binding_sha256": bound.binding_sha256,
        "generation_root": str(generation_root),
        "input_sha256": _sha256(body),
        "outcome_code": int(OutcomeCode.SUCCESS),
        "external_p1y_qualified": False,
        "release_eligible": False,
    }


def _emit(document: Mapping[str, object], stream: TextIO) -> None:
    stream.write(canonical_json_bytes(document).decode("utf-8"))
    stream.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--fleet-lock", type=Path, default=DEFAULT_FLEET_LOCK)
    parser.add_argument("--generation-root", type=Path)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("preflight")
    acquire = subparsers.add_parser("acquire")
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
) -> int:
    output = sys.stdout if stdout is None else stdout
    error = sys.stderr if stderr is None else stderr
    try:
        args = build_parser().parse_args(argv)
        bound = load_bound_manifest(args.manifest, fleet_lock_path=args.fleet_lock)
        generation_root = resolve_generation_root(bound.manifest, args.generation_root)
        if args.command == "preflight":
            receipt = run_network_disabled(
                lambda: _preflight_receipt(bound, generation_root)
            )
            _emit(receipt, output)
            return int(OutcomeCode.SUCCESS)
        if args.command == "acquire":
            if not args.authorize_public_egress:
                error.write(
                    "acquire requires separate manual acquisition authority; "
                    "no public request was made\n"
                )
                return int(OutcomeCode.ACQUISITION_UNAVAILABLE)
            error.write(
                "public acquisition execution is reserved for the separately "
                "authorized Task 13 session\n"
            )
            return int(OutcomeCode.ACQUISITION_UNAVAILABLE)
        receipt = run_network_disabled(
            lambda: _local_stage_receipt(
                args.command,
                bound,
                generation_root,
                args.input,
            )
        )
        _emit(receipt, output)
        return int(OutcomeCode.SUCCESS)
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
