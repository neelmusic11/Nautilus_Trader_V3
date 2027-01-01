"""Strict operator-manifest parsing for non-live validation runs."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

import yaml

from .canonical import (
    load_json_strict,
    require_canonical_utc_timestamp,
    validate_json_count,
)
from .registry import ReviewedRegistry, validate_registry_id


OPERATOR_MANIFEST_SCHEMA_VERSION = "nt-v4-validation/v1"

_BINDING_REFERENCE_RE = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$")
_CONFIG_REFERENCE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_LOOKBACK_RE = re.compile(r"^P[1-9][0-9]*[YMD]$")


class DuplicateYamlKeyError(ValueError):
    """A YAML mapping contains the same scalar key more than once."""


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
    loader: _StrictYamlLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[object, object]:
    loader.flatten_mapping(node)
    seen: set[object] = set()
    result: dict[object, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in seen
        except TypeError as exc:
            raise ValueError("YAML mapping keys must be scalar values") from exc
        if duplicate:
            raise DuplicateYamlKeyError(f"duplicate YAML key: {key}")
        seen.add(key)
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_StrictYamlLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def _require_exact_fields(
    raw: Mapping[str, object], expected: set[str], schema_name: str
) -> None:
    if type(raw) is not dict:
        raise TypeError(f"{schema_name} must be an exact object")
    if any(type(key) is not str for key in raw):
        raise TypeError(f"{schema_name} keys must be exact strings")
    unknown = sorted(set(raw) - expected)
    missing = sorted(expected - set(raw))
    if unknown:
        raise ValueError(f"{schema_name} has unknown fields: {unknown}")
    if missing:
        raise ValueError(f"{schema_name} is missing fields: {missing}")


def _require_mapping(value: object, field_name: str) -> Mapping[str, object]:
    if type(value) is not dict:
        raise TypeError(f"{field_name} must be an exact object")
    if any(type(key) is not str for key in value):
        raise TypeError(f"{field_name} keys must be exact strings")
    return value


def _require_string(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty string")
    return value


def _require_binding_reference(value: str, field_name: str) -> str:
    _require_string(value, field_name)
    if not _BINDING_REFERENCE_RE.fullmatch(value):
        raise ValueError(
            f"{field_name} must be an explicit symbolic reference, not a path or code"
        )
    return value


def _require_config_reference(value: str) -> str:
    _require_string(value, "config_ref")
    if not _CONFIG_REFERENCE_RE.fullmatch(value):
        raise ValueError(
            "config_ref must be a single symbolic token, not a path or code"
        )
    return value


def _optional_timestamp(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    timestamp = _require_string(value, field_name)
    return require_canonical_utc_timestamp(timestamp)


@dataclass(frozen=True)
class StrategyManifest:
    adapter_id: str
    binding_ref: str
    config_ref: str

    def __post_init__(self) -> None:
        validate_registry_id(self.adapter_id)
        _require_binding_reference(self.binding_ref, "binding_ref")
        _require_config_reference(self.config_ref)


@dataclass(frozen=True)
class DataManifest:
    provider_adapter_id: str
    acquisition_policy_ref: str

    def __post_init__(self) -> None:
        validate_registry_id(self.provider_adapter_id)
        validate_registry_id(self.acquisition_policy_ref)


@dataclass(frozen=True)
class WindowManifest:
    start: str | None
    end_exclusive: str | None
    lookback: str | None
    timezone: str
    end_policy: str
    settle_buffer_seconds: int

    def __post_init__(self) -> None:
        if self.start is not None:
            require_canonical_utc_timestamp(self.start)
        if self.end_exclusive is not None:
            require_canonical_utc_timestamp(self.end_exclusive)
        if self.lookback is not None:
            _require_string(self.lookback, "lookback")
            if not _LOOKBACK_RE.fullmatch(self.lookback):
                raise ValueError("lookback must be a positive ISO calendar duration")
        _require_string(self.timezone, "timezone")
        if self.timezone != "UTC":
            raise ValueError("window timezone must be UTC")
        _require_string(self.end_policy, "end_policy")
        if self.end_policy != "last_fully_closed_bar":
            raise ValueError("unsupported window end_policy")
        validate_json_count(self.settle_buffer_seconds)


@dataclass(frozen=True)
class StorageManifest:
    generation_root: str | None
    minimum_free_after_bytes: int

    def __post_init__(self) -> None:
        if self.generation_root is not None:
            _require_string(self.generation_root, "generation_root")
            if "\x00" in self.generation_root:
                raise ValueError("generation_root contains a NUL byte")
        validate_json_count(self.minimum_free_after_bytes)


@dataclass(frozen=True)
class OperatorManifest:
    schema_version: str
    strategy: StrategyManifest
    data: DataManifest
    window: WindowManifest
    storage: StorageManifest

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not str
            or self.schema_version != OPERATOR_MANIFEST_SCHEMA_VERSION
        ):
            raise ValueError("invalid operator manifest schema_version")
        for value, expected_type, field_name in (
            (self.strategy, StrategyManifest, "strategy"),
            (self.data, DataManifest, "data"),
            (self.window, WindowManifest, "window"),
            (self.storage, StorageManifest, "storage"),
        ):
            if type(value) is not expected_type:
                raise TypeError(f"{field_name} must be {expected_type.__name__}")


def parse_operator_manifest(
    raw: Mapping[str, object],
    *,
    strategy_registry: ReviewedRegistry[object],
    provider_registry: ReviewedRegistry[object],
    acquisition_policy_registry: ReviewedRegistry[object],
) -> OperatorManifest:
    """Parse the one fixed manifest shape and resolve every selected ID."""

    for registry, field_name in (
        (strategy_registry, "strategy_registry"),
        (provider_registry, "provider_registry"),
        (acquisition_policy_registry, "acquisition_policy_registry"),
    ):
        if type(registry) is not ReviewedRegistry:
            raise TypeError(f"{field_name} must be an exact ReviewedRegistry")

    raw = _require_mapping(raw, "operator manifest")
    _require_exact_fields(
        raw,
        {"schema_version", "strategy", "data", "window", "storage"},
        "operator manifest",
    )
    strategy_raw = _require_mapping(raw["strategy"], "strategy")
    data_raw = _require_mapping(raw["data"], "data")
    window_raw = _require_mapping(raw["window"], "window")
    storage_raw = _require_mapping(raw["storage"], "storage")
    _require_exact_fields(
        strategy_raw,
        {"adapter_id", "binding_ref", "config_ref"},
        "strategy manifest",
    )
    _require_exact_fields(
        data_raw,
        {"provider_adapter_id", "acquisition_policy_ref"},
        "data manifest",
    )
    _require_exact_fields(
        window_raw,
        {
            "start",
            "end_exclusive",
            "lookback",
            "timezone",
            "end_policy",
            "settle_buffer_seconds",
        },
        "window manifest",
    )
    _require_exact_fields(
        storage_raw,
        {"generation_root", "minimum_free_after_bytes"},
        "storage manifest",
    )

    strategy = StrategyManifest(
        adapter_id=_require_string(strategy_raw["adapter_id"], "adapter_id"),
        binding_ref=_require_string(strategy_raw["binding_ref"], "binding_ref"),
        config_ref=_require_string(strategy_raw["config_ref"], "config_ref"),
    )
    data = DataManifest(
        provider_adapter_id=_require_string(
            data_raw["provider_adapter_id"], "provider_adapter_id"
        ),
        acquisition_policy_ref=_require_string(
            data_raw["acquisition_policy_ref"], "acquisition_policy_ref"
        ),
    )
    settle_buffer = window_raw["settle_buffer_seconds"]
    if type(settle_buffer) is not int:
        raise TypeError("settle_buffer_seconds must be an integer")
    lookback_raw = window_raw["lookback"]
    lookback = (
        None if lookback_raw is None else _require_string(lookback_raw, "lookback")
    )
    window = WindowManifest(
        start=_optional_timestamp(window_raw["start"], "start"),
        end_exclusive=_optional_timestamp(window_raw["end_exclusive"], "end_exclusive"),
        lookback=lookback,
        timezone=_require_string(window_raw["timezone"], "timezone"),
        end_policy=_require_string(window_raw["end_policy"], "end_policy"),
        settle_buffer_seconds=settle_buffer,
    )
    minimum_free = storage_raw["minimum_free_after_bytes"]
    if type(minimum_free) is not int:
        raise TypeError("minimum_free_after_bytes must be an integer")
    generation_root_raw = storage_raw["generation_root"]
    generation_root = (
        None
        if generation_root_raw is None
        else _require_string(generation_root_raw, "generation_root")
    )
    storage = StorageManifest(
        generation_root=generation_root,
        minimum_free_after_bytes=minimum_free,
    )
    manifest = OperatorManifest(
        schema_version=_require_string(raw["schema_version"], "schema_version"),
        strategy=strategy,
        data=data,
        window=window,
        storage=storage,
    )

    strategy_registry.resolve(manifest.strategy.adapter_id)
    provider_registry.resolve(manifest.data.provider_adapter_id)
    acquisition_policy_registry.resolve(manifest.data.acquisition_policy_ref)
    return manifest


def load_operator_manifest(
    document: str | bytes,
    *,
    document_format: str,
    strategy_registry: ReviewedRegistry[object],
    provider_registry: ReviewedRegistry[object],
    acquisition_policy_registry: ReviewedRegistry[object],
) -> OperatorManifest:
    """Load JSON or YAML with duplicate detection, then parse the manifest."""

    if type(document_format) is not str:
        raise TypeError("document_format must be an exact string")
    if document_format == "json":
        loaded = load_json_strict(document)
    elif document_format == "yaml":
        if type(document) is bytes:
            try:
                text = document.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("YAML is not valid UTF-8") from exc
        elif type(document) is str:
            text = document
        else:
            raise TypeError("YAML document must be str or bytes")
        if text.startswith("\ufeff"):
            raise ValueError("YAML BOM is forbidden")
        try:
            loaded = yaml.load(text, Loader=_StrictYamlLoader)
        except yaml.YAMLError as exc:
            raise ValueError(f"invalid YAML: {exc}") from exc
    else:
        raise ValueError(f"unsupported manifest document format: {document_format!r}")
    mapping = _require_mapping(loaded, "operator manifest")
    return parse_operator_manifest(
        mapping,
        strategy_registry=strategy_registry,
        provider_registry=provider_registry,
        acquisition_policy_registry=acquisition_policy_registry,
    )
