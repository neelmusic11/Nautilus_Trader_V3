"""Frozen, strategy-neutral contracts for the V4 validation kernel."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
import hashlib
import re
from types import MappingProxyType
from typing import Protocol, TypeAlias, TypeVar

from .canonical import (
    JSONValue,
    canonical_id,
    canonical_json_bytes,
    canonical_json_hash,
    require_canonical_decimal,
    require_sha256,
    require_u64_string,
    validate_json_count,
)


DATA_REQUIREMENTS_SCHEMA_VERSION = "nt-v4-validation-data-requirements/v1"
PROVIDER_CAPABILITY_SCHEMA_VERSION = "nt-v4-provider-capability/v1"
PROVIDER_SELECTOR_SCHEMA_VERSION = "nt-v4-provider-selector-payload/v1"
STRATEGY_EXTENSION_SCHEMA_VERSION = "nt-v4-strategy-extension-payload/v1"
ORDERED_INSTRUMENT_SET_SCHEMA_VERSION = "nt-v4-ordered-instrument-set/v1"
INDICATOR_PIPELINE_SCHEMA_VERSION = "nt-v4-indicator-pipeline/v1"
SIGNAL_PIPELINE_SCHEMA_VERSION = "nt-v4-signal-pipeline/v1"
ENTRY_GATE_PIPELINE_SCHEMA_VERSION = "nt-v4-entry-gate-pipeline/v1"
GATE_OUTCOME_SCHEMA_VERSION = "nt-v4-gate-outcome/v1"
SIMULATION_REQUIREMENTS_SCHEMA_VERSION = "nt-v4-simulation-requirements/v1"
OBSERVATION_SCHEMA_VERSION = "nt-v4-validation-observation/v1"
TRACE_SCHEMA_VERSION = "nt-v4-validation-trace/v1"
_TRACE_RECORD_PAYLOAD_HASH_DOMAIN = "trace-record-payload/v1"

_VERSIONED_ID_RE = re.compile(r"^[a-z][a-z0-9_-]*/v[1-9][0-9]*$")


def _require_exact_fields(
    value: Mapping[str, object], expected: set[str], schema_name: str
) -> None:
    if type(value) is not dict:
        raise TypeError(f"{schema_name} must be an exact object")
    if any(type(key) is not str for key in value):
        raise TypeError(f"{schema_name} object keys must be exact strings")
    actual = set(value)
    unknown = sorted(actual - expected)
    missing = sorted(expected - actual)
    if unknown:
        raise ValueError(f"{schema_name} has unknown fields: {unknown}")
    if missing:
        raise ValueError(f"{schema_name} is missing fields: {missing}")


def _require_string(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty string")
    return value


def _require_fixed_schema_version(
    value: object, expected: str, schema_name: str
) -> str:
    if type(value) is not str or value != expected:
        raise ValueError(f"invalid {schema_name} schema_version")
    return value


def _tuple_of_strings(value: Sequence[str], field_name: str) -> tuple[str, ...]:
    if type(value) not in (list, tuple):
        raise TypeError(f"{field_name} must be a list or tuple")
    result = tuple(_require_string(item, field_name) for item in value)
    return result


def _require_unique(values: Sequence[str], field_name: str) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            raise ValueError(f"duplicate {field_name}: {value}")
        seen.add(value)


def _require_exact_instances(
    values: Sequence[object], expected_type: type[object], field_name: str
) -> None:
    if type(values) not in (list, tuple):
        raise TypeError(f"{field_name} must be a list or tuple")
    for value in values:
        if type(value) is not expected_type:
            raise TypeError(
                f"{field_name} entries must be exact {expected_type.__name__} instances"
            )


def _require_versioned_id(value: object, field_name: str) -> str:
    text = _require_string(value, field_name)
    if not _VERSIONED_ID_RE.fullmatch(text):
        raise ValueError(f"{field_name} must be a versioned name/vN ID")
    return text


def _enum_value(enum_type: type[EnumT], value: EnumT | str, field_name: str) -> EnumT:
    try:
        if type(value) is enum_type:
            return value
        if type(value) is str:
            return enum_type(value)
        raise TypeError
    except (TypeError, ValueError) as exc:
        raise ValueError(f"unsupported {field_name}: {value!r}") from exc


def _freeze_json(value: object) -> JSONValue:
    if value is None or type(value) in (bool, int, str):
        return value
    if type(value) in (dict, MappingProxyType):
        items = tuple(value.items())
        frozen = {
            _require_string(key, "JSON object key"): _freeze_json(item)
            for key, item in items
        }
        return MappingProxyType(frozen)
    if type(value) in (list, tuple):
        return tuple(_freeze_json(item) for item in value)
    raise TypeError(f"unsupported JSON value type: {type(value).__name__}")


def _thaw_json(value: JSONValue) -> object:
    if type(value) in (dict, MappingProxyType):
        return {key: _thaw_json(item) for key, item in value.items()}
    if type(value) in (list, tuple):
        return [_thaw_json(item) for item in value]
    return value


EnumT = TypeVar("EnumT", bound=Enum)


class MarketType(str, Enum):
    SPOT = "spot"
    MARGIN = "margin"
    FUTURES = "futures"
    OPTIONS = "options"
    INDEX = "index"


class StreamKind(str, Enum):
    BAR = "bar"
    TRADE = "trade"
    QUOTE = "quote"
    FUNDING = "funding"
    STATUS = "status"


class InstrumentRole(str, Enum):
    TRADABLE = "tradable"
    REFERENCE = "reference"


class DependencyKind(str, Enum):
    STREAM = "stream"
    FEATURE = "feature"
    SIGNAL = "signal"
    GATE = "gate"
    ACTOR_STATE = "actor_state"


class GateOutcome(str, Enum):
    PASS = "PASS"
    BLOCK = "BLOCK"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class SignalPriorityMode(str, Enum):
    FIRST_MATCH = "first_match"
    HIGHEST_PRIORITY = "highest_priority"


@dataclass(frozen=True)
class ProviderSelectorPayload:
    schema_version: str
    payload_schema_version: str
    payload_sha256: str
    payload: Mapping[str, JSONValue]

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            PROVIDER_SELECTOR_SCHEMA_VERSION,
            "provider selector",
        )
        _require_versioned_id(
            self.payload_schema_version, "payload_schema_version"
        )
        frozen = _freeze_json(self.payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("provider selector payload must be an object")
        object.__setattr__(self, "payload", frozen)
        require_sha256(self.payload_sha256, field_name="payload_sha256")
        expected = _payload_hash(
            "provider-selector-payload/v1", self.payload_schema_version, frozen
        )
        if self.payload_sha256 != expected:
            raise ValueError("provider selector payload_sha256 mismatch")

    @classmethod
    def create(
        cls, *, payload_schema_version: str, payload: Mapping[str, object]
    ) -> ProviderSelectorPayload:
        frozen = _freeze_json(payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("provider selector payload must be an object")
        return cls(
            schema_version=PROVIDER_SELECTOR_SCHEMA_VERSION,
            payload_schema_version=payload_schema_version,
            payload_sha256=_payload_hash(
                "provider-selector-payload/v1", payload_schema_version, frozen
            ),
            payload=frozen,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "payload_schema_version": self.payload_schema_version,
            "payload_sha256": self.payload_sha256,
            "payload": _thaw_json(self.payload),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ProviderSelectorPayload:
        fields = {
            "schema_version",
            "payload_schema_version",
            "payload_sha256",
            "payload",
        }
        _require_exact_fields(raw, fields, "provider selector payload")
        payload = _require_mapping(raw["payload"], "provider selector payload.payload")
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            payload_schema_version=_require_string(
                raw["payload_schema_version"], "payload_schema_version"
            ),
            payload_sha256=_require_string(raw["payload_sha256"], "payload_sha256"),
            payload=payload,
        )


@dataclass(frozen=True)
class StrategyExtensionPayload:
    schema_version: str
    payload_sha256: str
    payload: Mapping[str, JSONValue]

    def __post_init__(self) -> None:
        _require_versioned_id(self.schema_version, "strategy extension schema_version")
        frozen = _freeze_json(self.payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("strategy extension payload must be an object")
        object.__setattr__(self, "payload", frozen)
        require_sha256(self.payload_sha256, field_name="payload_sha256")
        expected = _payload_hash(
            "strategy-extension-payload/v1", self.schema_version, frozen
        )
        if self.payload_sha256 != expected:
            raise ValueError("strategy extension payload_sha256 mismatch")

    @classmethod
    def create(
        cls, *, schema_version: str, payload: Mapping[str, object]
    ) -> StrategyExtensionPayload:
        frozen = _freeze_json(payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("strategy extension payload must be an object")
        return cls(
            schema_version=schema_version,
            payload_sha256=_payload_hash(
                "strategy-extension-payload/v1", schema_version, frozen
            ),
            payload=frozen,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "payload_sha256": self.payload_sha256,
            "payload": _thaw_json(self.payload),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StrategyExtensionPayload:
        fields = {
            "schema_version",
            "payload_sha256",
            "payload",
        }
        _require_exact_fields(raw, fields, "strategy extension payload")
        payload = _require_mapping(raw["payload"], "strategy extension payload.payload")
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            payload_sha256=_require_string(raw["payload_sha256"], "payload_sha256"),
            payload=payload,
        )


def _payload_hash(domain: str, schema_version: str, payload: object) -> str:
    return canonical_json_hash(
        domain,
        {"payload_schema_version": schema_version, "payload": payload},
    )


@dataclass(frozen=True)
class ProviderStreamCapability:
    capability_id: str
    data_kind: StreamKind
    duration_ns: str
    price_type: str
    aggregation_type: str

    def __post_init__(self) -> None:
        _require_versioned_id(self.capability_id, "stream capability_id")
        object.__setattr__(
            self,
            "data_kind",
            _enum_value(StreamKind, self.data_kind, "data kind"),
        )
        require_u64_string(self.duration_ns)
        if int(self.duration_ns) <= 0:
            raise ValueError("stream capability duration_ns must be positive")
        _require_string(self.price_type, "price_type")
        _require_string(self.aggregation_type, "aggregation_type")

    @property
    def logical_key(self) -> tuple[str, str, str, str]:
        return (
            self.data_kind.value,
            self.duration_ns,
            self.price_type,
            self.aggregation_type,
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "capability_id": self.capability_id,
            "data_kind": self.data_kind.value,
            "duration_ns": self.duration_ns,
            "price_type": self.price_type,
            "aggregation_type": self.aggregation_type,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ProviderStreamCapability:
        _require_exact_fields(
            raw,
            {
                "capability_id",
                "data_kind",
                "duration_ns",
                "price_type",
                "aggregation_type",
            },
            "provider stream capability",
        )
        return cls(
            capability_id=_require_string(raw["capability_id"], "capability_id"),
            data_kind=_enum_value(
                StreamKind,
                _require_string(raw["data_kind"], "data_kind"),
                "data kind",
            ),
            duration_ns=_require_string(raw["duration_ns"], "duration_ns"),
            price_type=_require_string(raw["price_type"], "price_type"),
            aggregation_type=_require_string(
                raw["aggregation_type"], "aggregation_type"
            ),
        )


@dataclass(frozen=True)
class ProviderCapability:
    schema_version: str
    capability_id: str
    provider_adapter_id: str
    venues: tuple[str, ...]
    market_types: tuple[MarketType, ...]
    stream_capabilities: tuple[ProviderStreamCapability, ...]
    selector_schema_versions: tuple[str, ...]

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            PROVIDER_CAPABILITY_SCHEMA_VERSION,
            "provider capability",
        )
        _require_versioned_id(self.capability_id, "provider capability_id")
        _require_versioned_id(self.provider_adapter_id, "provider_adapter_id")
        venues = _tuple_of_strings(self.venues, "venues")
        if type(self.market_types) not in (list, tuple):
            raise TypeError("market_types must be a list or tuple")
        markets = tuple(
            _enum_value(MarketType, item, "market type") for item in self.market_types
        )
        _require_exact_instances(
            self.stream_capabilities,
            ProviderStreamCapability,
            "stream_capabilities",
        )
        streams = tuple(self.stream_capabilities)
        selector_schemas = _tuple_of_strings(
            self.selector_schema_versions, "selector_schema_versions"
        )
        for selector_schema in selector_schemas:
            _require_versioned_id(selector_schema, "selector_schema_version")
        for values, name in (
            (venues, "venue"),
            (tuple(item.value for item in markets), "market type"),
            (selector_schemas, "selector schema version"),
        ):
            if not values:
                raise ValueError(f"provider capability requires at least one {name}")
            _require_unique(values, name)
        if not streams:
            raise ValueError("provider capability requires stream capabilities")
        _require_unique(
            tuple(item.capability_id for item in streams),
            "stream capability_id",
        )
        logical_keys = tuple(item.logical_key for item in streams)
        if len(set(logical_keys)) != len(logical_keys):
            raise ValueError("duplicate stream capability tuple")
        object.__setattr__(self, "venues", venues)
        object.__setattr__(self, "market_types", markets)
        object.__setattr__(self, "stream_capabilities", streams)
        object.__setattr__(self, "selector_schema_versions", selector_schemas)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "capability_id": self.capability_id,
            "provider_adapter_id": self.provider_adapter_id,
            "venues": list(self.venues),
            "market_types": [item.value for item in self.market_types],
            "stream_capabilities": [
                item.to_dict() for item in self.stream_capabilities
            ],
            "selector_schema_versions": list(self.selector_schema_versions),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ProviderCapability:
        fields = {
            "schema_version",
            "capability_id",
            "provider_adapter_id",
            "venues",
            "market_types",
            "stream_capabilities",
            "selector_schema_versions",
        }
        _require_exact_fields(raw, fields, "provider capability")
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            capability_id=_require_string(raw["capability_id"], "capability_id"),
            provider_adapter_id=_require_string(
                raw["provider_adapter_id"], "provider_adapter_id"
            ),
            venues=_mapping_string_sequence(raw["venues"], "venues"),
            market_types=tuple(
                _enum_value(MarketType, item, "market type")
                for item in _mapping_string_sequence(
                    raw["market_types"], "market_types"
                )
            ),
            stream_capabilities=tuple(
                ProviderStreamCapability.from_dict(item)
                for item in _mapping_sequence_of_mappings(
                    raw["stream_capabilities"], "stream_capabilities"
                )
            ),
            selector_schema_versions=_mapping_string_sequence(
                raw["selector_schema_versions"], "selector_schema_versions"
            ),
        )


@dataclass(frozen=True)
class InstrumentSelector:
    instrument_key: str
    roles: tuple[InstrumentRole, ...]
    selector_schema_version: str
    selector_payload_sha256: str
    selector_payload: Mapping[str, JSONValue]

    def __post_init__(self) -> None:
        _require_string(self.instrument_key, "instrument_key")
        if type(self.roles) not in (list, tuple):
            raise TypeError("roles must be a list or tuple")
        roles = tuple(
            _enum_value(InstrumentRole, role, "instrument role")
            for role in self.roles
        )
        if not roles:
            raise ValueError("instrument selector requires at least one role")
        _require_unique(tuple(role.value for role in roles), "instrument role")
        object.__setattr__(self, "roles", roles)
        _require_versioned_id(
            self.selector_schema_version, "selector_schema_version"
        )
        frozen = _freeze_json(self.selector_payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("selector_payload must be an object")
        object.__setattr__(self, "selector_payload", frozen)
        require_sha256(
            self.selector_payload_sha256,
            field_name="selector_payload_sha256",
        )
        expected = _payload_hash(
            "provider-selector-payload/v1",
            self.selector_schema_version,
            frozen,
        )
        if self.selector_payload_sha256 != expected:
            raise ValueError("selector payload_sha256 mismatch")

    @classmethod
    def create(
        cls,
        *,
        instrument_key: str,
        roles: Sequence[InstrumentRole],
        selector_schema_version: str,
        selector_payload: Mapping[str, object],
    ) -> InstrumentSelector:
        frozen = _freeze_json(selector_payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("selector_payload must be an object")
        return cls(
            instrument_key=instrument_key,
            roles=roles,
            selector_schema_version=selector_schema_version,
            selector_payload_sha256=_payload_hash(
                "provider-selector-payload/v1",
                selector_schema_version,
                frozen,
            ),
            selector_payload=frozen,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "instrument_key": self.instrument_key,
            "roles": [role.value for role in self.roles],
            "selector_schema_version": self.selector_schema_version,
            "selector_payload_sha256": self.selector_payload_sha256,
            "selector_payload": _thaw_json(self.selector_payload),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> InstrumentSelector:
        _require_exact_fields(
            raw,
            {
                "instrument_key",
                "roles",
                "selector_schema_version",
                "selector_payload_sha256",
                "selector_payload",
            },
            "instrument selector",
        )
        payload = _require_mapping(raw["selector_payload"], "selector_payload")
        return cls(
            instrument_key=_require_string(raw["instrument_key"], "instrument_key"),
            roles=tuple(
                _enum_value(InstrumentRole, role, "instrument role")
                for role in _mapping_string_sequence(raw["roles"], "roles")
            ),
            selector_schema_version=_require_string(
                raw["selector_schema_version"], "selector_schema_version"
            ),
            selector_payload_sha256=_require_string(
                raw["selector_payload_sha256"], "selector_payload_sha256"
            ),
            selector_payload=payload,
        )


@dataclass(frozen=True)
class StreamRequirement:
    stream_id: str
    instrument_key: str
    data_kind: StreamKind
    duration_ns: str
    price_type: str
    aggregation_type: str
    required_provider_capability_id: str

    def __post_init__(self) -> None:
        _require_string(self.stream_id, "stream_id")
        _require_string(self.instrument_key, "instrument_key")
        object.__setattr__(
            self,
            "data_kind",
            _enum_value(StreamKind, self.data_kind, "data kind"),
        )
        require_u64_string(self.duration_ns)
        if int(self.duration_ns) <= 0:
            raise ValueError("stream duration_ns must be positive")
        _require_string(self.price_type, "price_type")
        _require_string(self.aggregation_type, "aggregation_type")
        _require_versioned_id(
            self.required_provider_capability_id,
            "required_provider_capability_id",
        )

    @property
    def logical_key(self) -> tuple[str, str, str, str, str]:
        return (
            self.instrument_key,
            self.data_kind.value,
            self.duration_ns,
            self.price_type,
            self.aggregation_type,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "instrument_key": self.instrument_key,
            "data_kind": self.data_kind.value,
            "duration_ns": self.duration_ns,
            "price_type": self.price_type,
            "aggregation_type": self.aggregation_type,
            "required_provider_capability_id": (
                self.required_provider_capability_id
            ),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StreamRequirement:
        fields = {
            "stream_id",
            "instrument_key",
            "data_kind",
            "duration_ns",
            "price_type",
            "aggregation_type",
            "required_provider_capability_id",
        }
        _require_exact_fields(raw, fields, "stream requirement")
        return cls(
            stream_id=_require_string(raw["stream_id"], "stream_id"),
            instrument_key=_require_string(
                raw["instrument_key"], "instrument_key"
            ),
            data_kind=_enum_value(
                StreamKind,
                _require_string(raw["data_kind"], "data_kind"),
                "data kind",
            ),
            duration_ns=_require_string(raw["duration_ns"], "duration_ns"),
            price_type=_require_string(raw["price_type"], "price_type"),
            aggregation_type=_require_string(
                raw["aggregation_type"], "aggregation_type"
            ),
            required_provider_capability_id=_require_string(
                raw["required_provider_capability_id"],
                "required_provider_capability_id",
            ),
        )


@dataclass(frozen=True)
class DataStreamWarmup:
    stream_id: str
    minimum_observations: int
    max_staleness_ns: str

    def __post_init__(self) -> None:
        _require_string(self.stream_id, "stream_id")
        validate_json_count(self.minimum_observations)
        if self.minimum_observations <= 0:
            raise ValueError("minimum_observations must be positive")
        require_u64_string(self.max_staleness_ns)
        if int(self.max_staleness_ns) <= 0:
            raise ValueError("max_staleness_ns must be positive")

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "minimum_observations": self.minimum_observations,
            "max_staleness_ns": self.max_staleness_ns,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> DataStreamWarmup:
        _require_exact_fields(
            raw,
            {"stream_id", "minimum_observations", "max_staleness_ns"},
            "data stream warmup",
        )
        return cls(
            stream_id=_require_string(raw["stream_id"], "stream_id"),
            minimum_observations=_mapping_int(
                raw["minimum_observations"], "minimum_observations"
            ),
            max_staleness_ns=_require_string(
                raw["max_staleness_ns"], "max_staleness_ns"
            ),
        )


@dataclass(frozen=True)
class DataRequirements:
    schema_version: str
    strategy_adapter_id: str
    source_binding_id: str
    provider_adapter_id: str
    provider_capability_id: str
    venue: str
    market_type: MarketType
    instrument_selectors: tuple[InstrumentSelector, ...]
    streams: tuple[StreamRequirement, ...]
    warmup: tuple[DataStreamWarmup, ...]
    cutoff_alignment_ns: str
    required_metadata_field_ids: tuple[str, ...]
    strategy_extension: StrategyExtensionPayload

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            DATA_REQUIREMENTS_SCHEMA_VERSION,
            "DataRequirements",
        )
        _require_versioned_id(self.strategy_adapter_id, "strategy_adapter_id")
        _require_string(self.source_binding_id, "source_binding_id")
        _require_versioned_id(self.provider_adapter_id, "provider_adapter_id")
        _require_versioned_id(
            self.provider_capability_id, "provider_capability_id"
        )
        _require_string(self.venue, "venue")
        object.__setattr__(
            self,
            "market_type",
            _enum_value(MarketType, self.market_type, "market type"),
        )
        _require_exact_instances(
            self.instrument_selectors, InstrumentSelector, "instrument_selectors"
        )
        _require_exact_instances(self.streams, StreamRequirement, "streams")
        _require_exact_instances(
            self.warmup, DataStreamWarmup, "warmup"
        )
        selectors = tuple(self.instrument_selectors)
        streams = tuple(self.streams)
        warmup = tuple(self.warmup)
        metadata = _tuple_of_strings(
            self.required_metadata_field_ids, "required_metadata_field_ids"
        )
        if not selectors:
            raise ValueError(
                "DataRequirements requires at least one instrument selector"
            )
        if not streams:
            raise ValueError("DataRequirements requires at least one stream")
        if not metadata:
            raise ValueError("DataRequirements requires metadata field IDs")
        _require_unique(
            tuple(item.instrument_key for item in selectors), "instrument_key"
        )
        _require_unique(tuple(item.stream_id for item in streams), "stream_id")
        logical_streams = tuple(item.logical_key for item in streams)
        if len(set(logical_streams)) != len(logical_streams):
            raise ValueError("duplicate logical stream")
        _require_unique(
            tuple(item.stream_id for item in warmup), "warmup stream_id"
        )
        _require_unique(metadata, "required_metadata_field_id")
        if {item.stream_id for item in warmup} != {
            item.stream_id for item in streams
        }:
            raise ValueError("warmup stream coverage must exactly match streams")
        object.__setattr__(self, "instrument_selectors", selectors)
        object.__setattr__(self, "streams", streams)
        object.__setattr__(self, "warmup", warmup)
        object.__setattr__(self, "required_metadata_field_ids", metadata)
        require_u64_string(self.cutoff_alignment_ns)
        if int(self.cutoff_alignment_ns) <= 0:
            raise ValueError("cutoff_alignment_ns must be positive")
        if type(self.strategy_extension) is not StrategyExtensionPayload:
            raise TypeError("strategy_extension must be StrategyExtensionPayload")
        self._validate_references()

    def _validate_references(self) -> None:
        instrument_keys = {
            item.instrument_key for item in self.instrument_selectors
        }
        alignment = int(self.cutoff_alignment_ns)
        for stream in self.streams:
            if int(stream.duration_ns) % alignment:
                raise ValueError(
                    "stream duration is incompatible with cutoff alignment"
                )
            if stream.instrument_key not in instrument_keys:
                raise ValueError(
                    f"unresolved instrument_key: {stream.instrument_key}"
                )

    @property
    def requirements_id(self) -> str:
        prefix = DATA_REQUIREMENTS_SCHEMA_VERSION.encode("ascii") + b"\0"
        return hashlib.sha256(
            prefix + canonical_json_bytes(self.to_dict())
        ).hexdigest()

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "strategy_adapter_id": self.strategy_adapter_id,
            "source_binding_id": self.source_binding_id,
            "provider_adapter_id": self.provider_adapter_id,
            "provider_capability_id": self.provider_capability_id,
            "venue": self.venue,
            "market_type": self.market_type.value,
            "instrument_selectors": [
                item.to_dict() for item in self.instrument_selectors
            ],
            "streams": [item.to_dict() for item in self.streams],
            "warmup": [item.to_dict() for item in self.warmup],
            "cutoff_alignment_ns": self.cutoff_alignment_ns,
            "required_metadata_field_ids": list(self.required_metadata_field_ids),
            "strategy_extension": self.strategy_extension.to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> DataRequirements:
        fields = {
            "schema_version",
            "strategy_adapter_id",
            "source_binding_id",
            "provider_adapter_id",
            "provider_capability_id",
            "venue",
            "market_type",
            "instrument_selectors",
            "streams",
            "warmup",
            "cutoff_alignment_ns",
            "required_metadata_field_ids",
            "strategy_extension",
        }
        _require_exact_fields(raw, fields, "DataRequirements")
        extension = _require_mapping(raw["strategy_extension"], "strategy_extension")
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            strategy_adapter_id=_require_string(
                raw["strategy_adapter_id"], "strategy_adapter_id"
            ),
            provider_adapter_id=_require_string(
                raw["provider_adapter_id"], "provider_adapter_id"
            ),
            source_binding_id=_require_string(
                raw["source_binding_id"], "source_binding_id"
            ),
            provider_capability_id=_require_string(
                raw["provider_capability_id"], "provider_capability_id"
            ),
            venue=_require_string(raw["venue"], "venue"),
            market_type=_enum_value(
                MarketType,
                _require_string(raw["market_type"], "market_type"),
                "market type",
            ),
            instrument_selectors=tuple(
                InstrumentSelector.from_dict(item)
                for item in _mapping_sequence_of_mappings(
                    raw["instrument_selectors"], "instrument_selectors"
                )
            ),
            streams=tuple(
                StreamRequirement.from_dict(item)
                for item in _mapping_sequence_of_mappings(raw["streams"], "streams")
            ),
            warmup=tuple(
                DataStreamWarmup.from_dict(item)
                for item in _mapping_sequence_of_mappings(
                    raw["warmup"], "warmup"
                )
            ),
            cutoff_alignment_ns=_require_string(
                raw["cutoff_alignment_ns"], "cutoff_alignment_ns"
            ),
            required_metadata_field_ids=_mapping_string_sequence(
                raw["required_metadata_field_ids"], "required_metadata_field_ids"
            ),
            strategy_extension=StrategyExtensionPayload.from_dict(extension),
        )


def validate_data_requirements(
    requirements: DataRequirements, selected_capability: ProviderCapability
) -> None:
    """Bind a strategy-authored requirement to the selected provider capability."""

    if type(requirements) is not DataRequirements:
        raise TypeError("requirements must be an exact DataRequirements instance")
    if type(selected_capability) is not ProviderCapability:
        raise TypeError(
            "selected_capability must be an exact ProviderCapability instance"
        )
    if selected_capability.provider_adapter_id != requirements.provider_adapter_id:
        raise ValueError("selected provider capability adapter mismatch")
    if selected_capability.capability_id != requirements.provider_capability_id:
        raise ValueError("selected provider capability ID mismatch")
    if requirements.venue not in selected_capability.venues:
        raise ValueError("venue capability mismatch")
    if requirements.market_type not in selected_capability.market_types:
        raise ValueError("market type capability mismatch")
    for selector in requirements.instrument_selectors:
        if (
            selector.selector_schema_version
            not in selected_capability.selector_schema_versions
        ):
            raise ValueError("provider selector schema capability mismatch")
    advertised_by_id = {
        item.capability_id: item
        for item in selected_capability.stream_capabilities
    }
    for stream in requirements.streams:
        advertised = advertised_by_id.get(
            stream.required_provider_capability_id
        )
        if advertised is None or advertised.logical_key != (
            stream.data_kind.value,
            stream.duration_ns,
            stream.price_type,
            stream.aggregation_type,
        ):
            raise ValueError(f"stream capability mismatch: {stream.stream_id}")


@dataclass(frozen=True)
class OrderedInstrumentSet:
    schema_version: str
    strategy_adapter_id: str
    instrument_ids: tuple[str, ...]
    instrument_set_id: str

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            ORDERED_INSTRUMENT_SET_SCHEMA_VERSION,
            "ordered instrument set",
        )
        _require_versioned_id(self.strategy_adapter_id, "strategy_adapter_id")
        instruments = _tuple_of_strings(self.instrument_ids, "instrument_id")
        if not instruments:
            raise ValueError("ordered instrument set cannot be empty")
        _require_unique(instruments, "instrument_id")
        object.__setattr__(self, "instrument_ids", instruments)
        if type(self.instrument_set_id) is not str:
            raise TypeError("instrument_set_id must be an exact string")
        expected = canonical_id(
            "instrument-set",
            {
                "schema_version": self.schema_version,
                "strategy_adapter_id": self.strategy_adapter_id,
                "instrument_ids": instruments,
            },
        )
        if self.instrument_set_id != expected:
            raise ValueError("instrument_set_id mismatch")

    @classmethod
    def create(
        cls, *, strategy_adapter_id: str, instrument_ids: Sequence[str]
    ) -> OrderedInstrumentSet:
        instruments = _tuple_of_strings(instrument_ids, "instrument_ids")
        body = {
            "schema_version": ORDERED_INSTRUMENT_SET_SCHEMA_VERSION,
            "strategy_adapter_id": strategy_adapter_id,
            "instrument_ids": instruments,
        }
        return cls(
            schema_version=ORDERED_INSTRUMENT_SET_SCHEMA_VERSION,
            strategy_adapter_id=strategy_adapter_id,
            instrument_ids=instruments,
            instrument_set_id=canonical_id("instrument-set", body),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "strategy_adapter_id": self.strategy_adapter_id,
            "instrument_ids": list(self.instrument_ids),
            "instrument_set_id": self.instrument_set_id,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> OrderedInstrumentSet:
        _require_exact_fields(
            raw,
            {
                "schema_version",
                "strategy_adapter_id",
                "instrument_ids",
                "instrument_set_id",
            },
            "OrderedInstrumentSet",
        )
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            strategy_adapter_id=_require_string(
                raw["strategy_adapter_id"], "strategy_adapter_id"
            ),
            instrument_ids=_mapping_string_sequence(
                raw["instrument_ids"], "instrument_ids"
            ),
            instrument_set_id=_require_string(
                raw["instrument_set_id"], "instrument_set_id"
            ),
        )


@dataclass(frozen=True)
class SchemaReference:
    schema_id: str
    schema_version: str

    def __post_init__(self) -> None:
        _require_string(self.schema_id, "schema_id")
        _require_string(self.schema_version, "schema_version")

    def to_dict(self) -> dict[str, str]:
        return {"schema_id": self.schema_id, "schema_version": self.schema_version}

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> SchemaReference:
        _require_exact_fields(raw, {"schema_id", "schema_version"}, "schema reference")
        return cls(
            schema_id=_require_string(raw["schema_id"], "schema_id"),
            schema_version=_require_string(raw["schema_version"], "schema_version"),
        )


@dataclass(frozen=True)
class ImplementationIdentity:
    component_id: str
    version: str
    source_sha256: str

    def __post_init__(self) -> None:
        _require_string(self.component_id, "component_id")
        _require_string(self.version, "version")
        require_sha256(self.source_sha256, field_name="source_sha256")

    def to_dict(self) -> dict[str, str]:
        return {
            "component_id": self.component_id,
            "version": self.version,
            "source_sha256": self.source_sha256,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ImplementationIdentity:
        _require_exact_fields(
            raw,
            {"component_id", "version", "source_sha256"},
            "implementation identity",
        )
        return cls(
            component_id=_require_string(raw["component_id"], "component_id"),
            version=_require_string(raw["version"], "version"),
            source_sha256=_require_string(raw["source_sha256"], "source_sha256"),
        )


@dataclass(frozen=True)
class StreamWarmup:
    stream_id: str
    minimum_observations: int

    def __post_init__(self) -> None:
        _require_string(self.stream_id, "stream_id")
        validate_json_count(self.minimum_observations)
        if self.minimum_observations <= 0:
            raise ValueError("minimum_observations must be positive")

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "minimum_observations": self.minimum_observations,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StreamWarmup:
        _require_exact_fields(
            raw, {"stream_id", "minimum_observations"}, "stream warmup"
        )
        count = raw["minimum_observations"]
        if type(count) is not int:
            raise TypeError("minimum_observations must be an integer")
        return cls(
            stream_id=_require_string(raw["stream_id"], "stream_id"),
            minimum_observations=count,
        )


@dataclass(frozen=True)
class IndicatorPipelineDescriptor:
    schema_version: str
    pipeline_id: str
    input_stream_ids: tuple[str, ...]
    warmup: tuple[StreamWarmup, ...]
    configuration_digest: str
    ordered_feature_ids: tuple[str, ...]
    output_schema: SchemaReference
    implementation_identity: ImplementationIdentity

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            INDICATOR_PIPELINE_SCHEMA_VERSION,
            "IndicatorPipelineDescriptor",
        )
        _require_string(self.pipeline_id, "pipeline_id")
        inputs = _tuple_of_strings(self.input_stream_ids, "input_stream_ids")
        features = _tuple_of_strings(self.ordered_feature_ids, "feature_id")
        _require_exact_instances(self.warmup, StreamWarmup, "warmup")
        warmup = tuple(self.warmup)
        if not inputs or not features:
            raise ValueError("indicator descriptor requires inputs and features")
        _require_unique(inputs, "input_stream_id")
        _require_unique(features, "feature_id")
        _require_unique(tuple(item.stream_id for item in warmup), "warmup stream_id")
        if {item.stream_id for item in warmup} != set(inputs):
            raise ValueError("indicator warmup stream set must equal input stream set")
        require_sha256(self.configuration_digest, field_name="configuration_digest")
        if type(self.output_schema) is not SchemaReference:
            raise TypeError("output_schema must be SchemaReference")
        if type(self.implementation_identity) is not ImplementationIdentity:
            raise TypeError("implementation_identity must be ImplementationIdentity")
        object.__setattr__(self, "input_stream_ids", inputs)
        object.__setattr__(self, "warmup", warmup)
        object.__setattr__(self, "ordered_feature_ids", features)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "pipeline_id": self.pipeline_id,
            "input_stream_ids": list(self.input_stream_ids),
            "warmup": [item.to_dict() for item in self.warmup],
            "configuration_digest": self.configuration_digest,
            "ordered_feature_ids": list(self.ordered_feature_ids),
            "output_schema": self.output_schema.to_dict(),
            "implementation_identity": self.implementation_identity.to_dict(),
        }


@dataclass(frozen=True)
class SignalSelectionSemantics:
    priority_mode: SignalPriorityMode
    priority_order: tuple[str, ...]
    fallback_signal_id: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "priority_mode",
            _enum_value(SignalPriorityMode, self.priority_mode, "signal priority mode"),
        )
        priority = _tuple_of_strings(self.priority_order, "priority signal_id")
        if not priority:
            raise ValueError("signal priority order cannot be empty")
        _require_unique(priority, "priority signal_id")
        object.__setattr__(self, "priority_order", priority)
        _require_string(self.fallback_signal_id, "fallback_signal_id")

    def to_dict(self) -> dict[str, object]:
        return {
            "priority_mode": self.priority_mode.value,
            "priority_order": list(self.priority_order),
            "fallback_signal_id": self.fallback_signal_id,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> SignalSelectionSemantics:
        _require_exact_fields(
            raw,
            {"priority_mode", "priority_order", "fallback_signal_id"},
            "signal selection semantics",
        )
        return cls(
            priority_mode=_enum_value(
                SignalPriorityMode,
                _require_string(raw["priority_mode"], "priority_mode"),
                "signal priority mode",
            ),
            priority_order=_mapping_string_sequence(
                raw["priority_order"], "priority_order"
            ),
            fallback_signal_id=_require_string(
                raw["fallback_signal_id"], "fallback_signal_id"
            ),
        )


@dataclass(frozen=True)
class SignalPipelineDescriptor:
    schema_version: str
    pipeline_id: str
    required_feature_ids: tuple[str, ...]
    ordered_signal_ids: tuple[str, ...]
    selection_semantics: SignalSelectionSemantics
    configuration_digest: str
    output_schema: SchemaReference
    implementation_identity: ImplementationIdentity

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            SIGNAL_PIPELINE_SCHEMA_VERSION,
            "SignalPipelineDescriptor",
        )
        _require_string(self.pipeline_id, "pipeline_id")
        features = _tuple_of_strings(self.required_feature_ids, "required_feature_id")
        signals = _tuple_of_strings(self.ordered_signal_ids, "signal_id")
        if not features or not signals:
            raise ValueError("signal descriptor requires features and signals")
        _require_unique(features, "required_feature_id")
        _require_unique(signals, "signal_id")
        if type(self.selection_semantics) is not SignalSelectionSemantics:
            raise TypeError("selection_semantics must be SignalSelectionSemantics")
        for signal_id in self.selection_semantics.priority_order:
            if signal_id not in signals:
                raise ValueError(f"priority references unknown signal: {signal_id}")
        if self.selection_semantics.fallback_signal_id not in signals:
            raise ValueError("fallback references unknown signal")
        require_sha256(self.configuration_digest, field_name="configuration_digest")
        if type(self.output_schema) is not SchemaReference:
            raise TypeError("output_schema must be SchemaReference")
        if type(self.implementation_identity) is not ImplementationIdentity:
            raise TypeError("implementation_identity must be ImplementationIdentity")
        object.__setattr__(self, "required_feature_ids", features)
        object.__setattr__(self, "ordered_signal_ids", signals)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "pipeline_id": self.pipeline_id,
            "required_feature_ids": list(self.required_feature_ids),
            "ordered_signal_ids": list(self.ordered_signal_ids),
            "selection_semantics": self.selection_semantics.to_dict(),
            "configuration_digest": self.configuration_digest,
            "output_schema": self.output_schema.to_dict(),
            "implementation_identity": self.implementation_identity.to_dict(),
        }


@dataclass(frozen=True)
class GateDependency:
    gate_id: str
    dependency_kind: DependencyKind
    dependency_id: str

    def __post_init__(self) -> None:
        _require_string(self.gate_id, "gate_id")
        object.__setattr__(
            self,
            "dependency_kind",
            _enum_value(DependencyKind, self.dependency_kind, "dependency kind"),
        )
        _require_string(self.dependency_id, "dependency_id")

    def to_dict(self) -> dict[str, str]:
        return {
            "gate_id": self.gate_id,
            "dependency_kind": self.dependency_kind.value,
            "dependency_id": self.dependency_id,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> GateDependency:
        _require_exact_fields(
            raw, {"gate_id", "dependency_kind", "dependency_id"}, "gate dependency"
        )
        return cls(
            gate_id=_require_string(raw["gate_id"], "gate_id"),
            dependency_kind=_enum_value(
                DependencyKind,
                _require_string(raw["dependency_kind"], "dependency_kind"),
                "dependency kind",
            ),
            dependency_id=_require_string(raw["dependency_id"], "dependency_id"),
        )


@dataclass(frozen=True)
class GateOutcomeSchema:
    schema_version: str
    outcomes: tuple[GateOutcome, ...]

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            GATE_OUTCOME_SCHEMA_VERSION,
            "gate outcome",
        )
        if type(self.outcomes) not in (list, tuple):
            raise TypeError("outcomes must be a list or tuple")
        outcomes = tuple(
            _enum_value(GateOutcome, item, "gate outcome") for item in self.outcomes
        )
        expected = (
            GateOutcome.PASS,
            GateOutcome.BLOCK,
            GateOutcome.NOT_APPLICABLE,
        )
        if outcomes != expected:
            raise ValueError("gate outcome schema must be PASS/BLOCK/NOT_APPLICABLE")
        object.__setattr__(self, "outcomes", outcomes)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "outcomes": [item.value for item in self.outcomes],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> GateOutcomeSchema:
        _require_exact_fields(
            raw, {"schema_version", "outcomes"}, "gate outcome schema"
        )
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            outcomes=tuple(
                _enum_value(GateOutcome, item, "gate outcome")
                for item in _mapping_string_sequence(raw["outcomes"], "outcomes")
            ),
        )


@dataclass(frozen=True)
class EntryGatePipelineDescriptor:
    schema_version: str
    pipeline_id: str
    ordered_gate_ids: tuple[str, ...]
    actor_state_ids: tuple[str, ...]
    dependencies: tuple[GateDependency, ...]
    outcome_schema: GateOutcomeSchema
    final_decision_schema: SchemaReference
    actor_implementation_identity: ImplementationIdentity

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            ENTRY_GATE_PIPELINE_SCHEMA_VERSION,
            "EntryGatePipelineDescriptor",
        )
        _require_string(self.pipeline_id, "pipeline_id")
        gates = _tuple_of_strings(self.ordered_gate_ids, "gate_id")
        actor_state_ids = _tuple_of_strings(self.actor_state_ids, "actor_state_id")
        _require_exact_instances(self.dependencies, GateDependency, "dependencies")
        dependencies = tuple(self.dependencies)
        if not gates:
            raise ValueError("entry gate descriptor requires gates")
        _require_unique(gates, "gate_id")
        _require_unique(actor_state_ids, "actor_state_id")
        dependency_keys = tuple(
            f"{item.gate_id}\0{item.dependency_kind.value}\0{item.dependency_id}"
            for item in dependencies
        )
        if len(set(dependency_keys)) != len(dependency_keys):
            raise ValueError("duplicate gate dependency triple")
        positions = {gate_id: index for index, gate_id in enumerate(gates)}
        for dependency in dependencies:
            if dependency.gate_id not in positions:
                raise ValueError(f"dependency names unknown gate: {dependency.gate_id}")
            if dependency.dependency_kind is DependencyKind.GATE:
                target = positions.get(dependency.dependency_id)
                if target is None:
                    raise ValueError(
                        f"gate dependency references unknown gate: {dependency.dependency_id}"
                    )
                if target >= positions[dependency.gate_id]:
                    raise ValueError("gate dependency must reference an earlier gate")
        if type(self.outcome_schema) is not GateOutcomeSchema:
            raise TypeError("outcome_schema must be GateOutcomeSchema")
        if type(self.final_decision_schema) is not SchemaReference:
            raise TypeError("final_decision_schema must be SchemaReference")
        if type(self.actor_implementation_identity) is not ImplementationIdentity:
            raise TypeError(
                "actor_implementation_identity must be ImplementationIdentity"
            )
        object.__setattr__(self, "ordered_gate_ids", gates)
        object.__setattr__(self, "actor_state_ids", actor_state_ids)
        object.__setattr__(self, "dependencies", dependencies)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "pipeline_id": self.pipeline_id,
            "ordered_gate_ids": list(self.ordered_gate_ids),
            "actor_state_ids": list(self.actor_state_ids),
            "dependencies": [item.to_dict() for item in self.dependencies],
            "outcome_schema": self.outcome_schema.to_dict(),
            "final_decision_schema": self.final_decision_schema.to_dict(),
            "actor_implementation_identity": (
                self.actor_implementation_identity.to_dict()
            ),
        }


def parse_indicator_pipeline_descriptor(
    raw: Mapping[str, object],
) -> IndicatorPipelineDescriptor:
    fields = {
        "schema_version",
        "pipeline_id",
        "input_stream_ids",
        "warmup",
        "configuration_digest",
        "ordered_feature_ids",
        "output_schema",
        "implementation_identity",
    }
    _require_exact_fields(raw, fields, "IndicatorPipelineDescriptor")
    return IndicatorPipelineDescriptor(
        schema_version=_require_string(raw["schema_version"], "schema_version"),
        pipeline_id=_require_string(raw["pipeline_id"], "pipeline_id"),
        input_stream_ids=_mapping_string_sequence(
            raw["input_stream_ids"], "input_stream_ids"
        ),
        warmup=tuple(
            StreamWarmup.from_dict(item)
            for item in _mapping_sequence_of_mappings(raw["warmup"], "warmup")
        ),
        configuration_digest=_require_string(
            raw["configuration_digest"], "configuration_digest"
        ),
        ordered_feature_ids=_mapping_string_sequence(
            raw["ordered_feature_ids"], "ordered_feature_ids"
        ),
        output_schema=SchemaReference.from_dict(
            _require_mapping(raw["output_schema"], "output_schema")
        ),
        implementation_identity=ImplementationIdentity.from_dict(
            _require_mapping(raw["implementation_identity"], "implementation_identity")
        ),
    )


def parse_signal_pipeline_descriptor(
    raw: Mapping[str, object],
) -> SignalPipelineDescriptor:
    fields = {
        "schema_version",
        "pipeline_id",
        "required_feature_ids",
        "ordered_signal_ids",
        "selection_semantics",
        "configuration_digest",
        "output_schema",
        "implementation_identity",
    }
    _require_exact_fields(raw, fields, "SignalPipelineDescriptor")
    return SignalPipelineDescriptor(
        schema_version=_require_string(raw["schema_version"], "schema_version"),
        pipeline_id=_require_string(raw["pipeline_id"], "pipeline_id"),
        required_feature_ids=_mapping_string_sequence(
            raw["required_feature_ids"], "required_feature_ids"
        ),
        ordered_signal_ids=_mapping_string_sequence(
            raw["ordered_signal_ids"], "ordered_signal_ids"
        ),
        selection_semantics=SignalSelectionSemantics.from_dict(
            _require_mapping(raw["selection_semantics"], "selection_semantics")
        ),
        configuration_digest=_require_string(
            raw["configuration_digest"], "configuration_digest"
        ),
        output_schema=SchemaReference.from_dict(
            _require_mapping(raw["output_schema"], "output_schema")
        ),
        implementation_identity=ImplementationIdentity.from_dict(
            _require_mapping(raw["implementation_identity"], "implementation_identity")
        ),
    )


def parse_entry_gate_pipeline_descriptor(
    raw: Mapping[str, object],
) -> EntryGatePipelineDescriptor:
    fields = {
        "schema_version",
        "pipeline_id",
        "ordered_gate_ids",
        "actor_state_ids",
        "dependencies",
        "outcome_schema",
        "final_decision_schema",
        "actor_implementation_identity",
    }
    _require_exact_fields(raw, fields, "EntryGatePipelineDescriptor")
    return EntryGatePipelineDescriptor(
        schema_version=_require_string(raw["schema_version"], "schema_version"),
        pipeline_id=_require_string(raw["pipeline_id"], "pipeline_id"),
        ordered_gate_ids=_mapping_string_sequence(
            raw["ordered_gate_ids"], "ordered_gate_ids"
        ),
        actor_state_ids=_mapping_string_sequence(
            raw["actor_state_ids"], "actor_state_ids"
        ),
        dependencies=tuple(
            GateDependency.from_dict(item)
            for item in _mapping_sequence_of_mappings(
                raw["dependencies"], "dependencies"
            )
        ),
        outcome_schema=GateOutcomeSchema.from_dict(
            _require_mapping(raw["outcome_schema"], "outcome_schema")
        ),
        final_decision_schema=SchemaReference.from_dict(
            _require_mapping(raw["final_decision_schema"], "final_decision_schema")
        ),
        actor_implementation_identity=ImplementationIdentity.from_dict(
            _require_mapping(
                raw["actor_implementation_identity"],
                "actor_implementation_identity",
            )
        ),
    )


def validate_pipeline_descriptors(
    data_requirements: DataRequirements,
    indicator: IndicatorPipelineDescriptor,
    signal: SignalPipelineDescriptor,
    entry_gate: EntryGatePipelineDescriptor,
) -> None:
    """Validate descriptor references without providing an execution path."""

    for value, expected_type, field_name in (
        (data_requirements, DataRequirements, "data_requirements"),
        (indicator, IndicatorPipelineDescriptor, "indicator"),
        (signal, SignalPipelineDescriptor, "signal"),
        (entry_gate, EntryGatePipelineDescriptor, "entry_gate"),
    ):
        if type(value) is not expected_type:
            raise TypeError(
                f"{field_name} must be an exact {expected_type.__name__} instance"
            )

    stream_ids = {item.stream_id for item in data_requirements.streams}
    data_warmup = {item.stream_id: item for item in data_requirements.warmup}
    for stream_id in indicator.input_stream_ids:
        if stream_id not in stream_ids:
            raise ValueError(f"unresolved indicator input stream: {stream_id}")
    warmup_by_stream = {item.stream_id: item for item in indicator.warmup}
    if set(warmup_by_stream) != set(indicator.input_stream_ids):
        raise ValueError("indicator warmup stream set must equal input stream set")
    for stream_id, warmup in warmup_by_stream.items():
        if warmup.minimum_observations != data_warmup[stream_id].minimum_observations:
            raise ValueError(
                f"indicator warmup count does not match DataRequirements: {stream_id}"
            )
    feature_ids = set(indicator.ordered_feature_ids)
    for feature_id in signal.required_feature_ids:
        if feature_id not in feature_ids:
            raise ValueError(f"unresolved required feature: {feature_id}")
    signal_ids = set(signal.ordered_signal_ids)
    gate_ids = set(entry_gate.ordered_gate_ids)
    actor_state_ids = set(entry_gate.actor_state_ids)
    for dependency in entry_gate.dependencies:
        allowed: set[str] | None
        if dependency.dependency_kind is DependencyKind.STREAM:
            allowed = stream_ids
        elif dependency.dependency_kind is DependencyKind.FEATURE:
            allowed = feature_ids
        elif dependency.dependency_kind is DependencyKind.SIGNAL:
            allowed = signal_ids
        elif dependency.dependency_kind is DependencyKind.GATE:
            allowed = gate_ids
        elif dependency.dependency_kind is DependencyKind.ACTOR_STATE:
            allowed = actor_state_ids
        else:
            allowed = None
        if allowed is not None and dependency.dependency_id not in allowed:
            raise ValueError(
                f"unresolved {dependency.dependency_kind.value} dependency: "
                f"{dependency.dependency_id}"
            )


@dataclass(frozen=True)
class AccountSettings:
    venue: str
    oms_type: str
    account_type: str
    base_currency: str
    starting_balance: str
    allow_cash_borrowing: bool
    frozen_account: bool
    leverage: str

    def __post_init__(self) -> None:
        for value, name in (
            (self.venue, "venue"),
            (self.oms_type, "oms_type"),
            (self.account_type, "account_type"),
            (self.base_currency, "base_currency"),
        ):
            _require_string(value, name)
        require_canonical_decimal(self.starting_balance)
        require_canonical_decimal(self.leverage)
        if Decimal(self.starting_balance) < 0:
            raise ValueError("starting_balance cannot be negative")
        if Decimal(self.leverage) <= 0:
            raise ValueError("leverage must be positive")
        _require_bool(self.allow_cash_borrowing, "allow_cash_borrowing")
        _require_bool(self.frozen_account, "frozen_account")

    def to_dict(self) -> dict[str, object]:
        return {
            "venue": self.venue,
            "oms_type": self.oms_type,
            "account_type": self.account_type,
            "base_currency": self.base_currency,
            "starting_balance": self.starting_balance,
            "allow_cash_borrowing": self.allow_cash_borrowing,
            "frozen_account": self.frozen_account,
            "leverage": self.leverage,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> AccountSettings:
        fields = {
            "venue",
            "oms_type",
            "account_type",
            "base_currency",
            "starting_balance",
            "allow_cash_borrowing",
            "frozen_account",
            "leverage",
        }
        _require_exact_fields(raw, fields, "account settings")
        return cls(
            venue=_require_string(raw["venue"], "venue"),
            oms_type=_require_string(raw["oms_type"], "oms_type"),
            account_type=_require_string(raw["account_type"], "account_type"),
            base_currency=_require_string(raw["base_currency"], "base_currency"),
            starting_balance=_require_string(
                raw["starting_balance"], "starting_balance"
            ),
            allow_cash_borrowing=_require_bool(
                raw["allow_cash_borrowing"], "allow_cash_borrowing"
            ),
            frozen_account=_require_bool(raw["frozen_account"], "frozen_account"),
            leverage=_require_string(raw["leverage"], "leverage"),
        )


@dataclass(frozen=True)
class EngineSettings:
    use_random_ids: bool
    use_position_ids: bool
    routing: bool
    honor_reduce_only: bool
    internal_message_queue: bool
    bar_execution: bool
    adaptive_high_low_ordering: bool
    trade_execution: bool
    liquidity_consumption: bool
    queue_position: bool

    def __post_init__(self) -> None:
        for field_name, value in vars(self).items():
            _require_bool(value, field_name)

    def to_dict(self) -> dict[str, bool]:
        return {
            "use_random_ids": self.use_random_ids,
            "use_position_ids": self.use_position_ids,
            "routing": self.routing,
            "honor_reduce_only": self.honor_reduce_only,
            "internal_message_queue": self.internal_message_queue,
            "bar_execution": self.bar_execution,
            "adaptive_high_low_ordering": self.adaptive_high_low_ordering,
            "trade_execution": self.trade_execution,
            "liquidity_consumption": self.liquidity_consumption,
            "queue_position": self.queue_position,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EngineSettings:
        fields = {
            "use_random_ids",
            "use_position_ids",
            "routing",
            "honor_reduce_only",
            "internal_message_queue",
            "bar_execution",
            "adaptive_high_low_ordering",
            "trade_execution",
            "liquidity_consumption",
            "queue_position",
        }
        _require_exact_fields(raw, fields, "engine settings")
        values = {name: _require_bool(raw[name], name) for name in fields}
        return cls(**values)


@dataclass(frozen=True)
class FillModelSettings:
    probability_fill_on_limit: str
    probability_slippage: str
    random_seed: int
    use_market_order_acks: bool
    price_protection: bool

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.probability_fill_on_limit, "probability_fill_on_limit"),
            (self.probability_slippage, "probability_slippage"),
        ):
            require_canonical_decimal(value)
            if not Decimal("0") <= Decimal(value) <= Decimal("1"):
                raise ValueError(f"{field_name} must be between zero and one")
        validate_json_count(self.random_seed)
        _require_bool(self.use_market_order_acks, "use_market_order_acks")
        _require_bool(self.price_protection, "price_protection")

    def to_dict(self) -> dict[str, object]:
        return {
            "probability_fill_on_limit": self.probability_fill_on_limit,
            "probability_slippage": self.probability_slippage,
            "random_seed": self.random_seed,
            "use_market_order_acks": self.use_market_order_acks,
            "price_protection": self.price_protection,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> FillModelSettings:
        fields = {
            "probability_fill_on_limit",
            "probability_slippage",
            "random_seed",
            "use_market_order_acks",
            "price_protection",
        }
        _require_exact_fields(raw, fields, "fill model settings")
        return cls(
            probability_fill_on_limit=_require_string(
                raw["probability_fill_on_limit"], "probability_fill_on_limit"
            ),
            probability_slippage=_require_string(
                raw["probability_slippage"], "probability_slippage"
            ),
            random_seed=_mapping_int(raw["random_seed"], "random_seed"),
            use_market_order_acks=_require_bool(
                raw["use_market_order_acks"], "use_market_order_acks"
            ),
            price_protection=_require_bool(
                raw["price_protection"], "price_protection"
            ),
        )


@dataclass(frozen=True)
class FeeModelSettings:
    model_id: str
    maker_fee: str
    taker_fee: str

    def __post_init__(self) -> None:
        _require_string(self.model_id, "model_id")
        for value, field_name in (
            (self.maker_fee, "maker_fee"),
            (self.taker_fee, "taker_fee"),
        ):
            require_canonical_decimal(value)
            if Decimal(value) < 0:
                raise ValueError(f"{field_name} cannot be negative")

    def to_dict(self) -> dict[str, str]:
        return {
            "model_id": self.model_id,
            "maker_fee": self.maker_fee,
            "taker_fee": self.taker_fee,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> FeeModelSettings:
        _require_exact_fields(
            raw, {"model_id", "maker_fee", "taker_fee"}, "fee model settings"
        )
        return cls(
            model_id=_require_string(raw["model_id"], "model_id"),
            maker_fee=_require_string(raw["maker_fee"], "maker_fee"),
            taker_fee=_require_string(raw["taker_fee"], "taker_fee"),
        )


@dataclass(frozen=True)
class LatencySettings:
    base_ns: str
    insert_ns: str
    update_ns: str
    cancel_ns: str

    def __post_init__(self) -> None:
        for field_name, value in vars(self).items():
            require_u64_string(value)

    def to_dict(self) -> dict[str, str]:
        return {
            "base_ns": self.base_ns,
            "insert_ns": self.insert_ns,
            "update_ns": self.update_ns,
            "cancel_ns": self.cancel_ns,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> LatencySettings:
        _require_exact_fields(
            raw, {"base_ns", "insert_ns", "update_ns", "cancel_ns"}, "latency settings"
        )
        return cls(
            base_ns=_require_string(raw["base_ns"], "base_ns"),
            insert_ns=_require_string(raw["insert_ns"], "insert_ns"),
            update_ns=_require_string(raw["update_ns"], "update_ns"),
            cancel_ns=_require_string(raw["cancel_ns"], "cancel_ns"),
        )


@dataclass(frozen=True)
class InputOrderRule:
    stream_id: str
    priority: int

    def __post_init__(self) -> None:
        _require_string(self.stream_id, "stream_id")
        validate_json_count(self.priority)

    def to_dict(self) -> dict[str, object]:
        return {"stream_id": self.stream_id, "priority": self.priority}

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> InputOrderRule:
        _require_exact_fields(raw, {"stream_id", "priority"}, "input order rule")
        return cls(
            stream_id=_require_string(raw["stream_id"], "stream_id"),
            priority=_mapping_int(raw["priority"], "priority"),
        )


@dataclass(frozen=True)
class SimulationRequirements:
    schema_version: str
    strategy_adapter_id: str
    data_requirements_id: str
    random_seed: int
    account: AccountSettings
    engine: EngineSettings
    fill_model: FillModelSettings
    fee_model: FeeModelSettings
    latency: LatencySettings
    input_order: tuple[InputOrderRule, ...]

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
            "SimulationRequirements",
        )
        _require_versioned_id(self.strategy_adapter_id, "strategy_adapter_id")
        _require_string(self.data_requirements_id, "data_requirements_id")
        validate_json_count(self.random_seed)
        expected_types = (
            (self.account, AccountSettings, "account"),
            (self.engine, EngineSettings, "engine"),
            (self.fill_model, FillModelSettings, "fill_model"),
            (self.fee_model, FeeModelSettings, "fee_model"),
            (self.latency, LatencySettings, "latency"),
        )
        for value, expected_type, field_name in expected_types:
            if type(value) is not expected_type:
                raise TypeError(f"{field_name} must be {expected_type.__name__}")
        _require_exact_instances(self.input_order, InputOrderRule, "input_order")
        order = tuple(self.input_order)
        if not order:
            raise ValueError("input_order cannot be empty")
        _require_unique(
            tuple(item.stream_id for item in order), "input_order stream_id"
        )
        _require_unique(
            tuple(str(item.priority) for item in order), "input_order priority"
        )
        object.__setattr__(self, "input_order", order)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "strategy_adapter_id": self.strategy_adapter_id,
            "data_requirements_id": self.data_requirements_id,
            "random_seed": self.random_seed,
            "account": self.account.to_dict(),
            "engine": self.engine.to_dict(),
            "fill_model": self.fill_model.to_dict(),
            "fee_model": self.fee_model.to_dict(),
            "latency": self.latency.to_dict(),
            "input_order": [item.to_dict() for item in self.input_order],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> SimulationRequirements:
        fields = {
            "schema_version",
            "strategy_adapter_id",
            "data_requirements_id",
            "random_seed",
            "account",
            "engine",
            "fill_model",
            "fee_model",
            "latency",
            "input_order",
        }
        _require_exact_fields(raw, fields, "SimulationRequirements")
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            strategy_adapter_id=_require_string(
                raw["strategy_adapter_id"], "strategy_adapter_id"
            ),
            data_requirements_id=_require_string(
                raw["data_requirements_id"], "data_requirements_id"
            ),
            random_seed=_mapping_int(raw["random_seed"], "random_seed"),
            account=AccountSettings.from_dict(
                _require_mapping(raw["account"], "account")
            ),
            engine=EngineSettings.from_dict(
                _require_mapping(raw["engine"], "engine")
            ),
            fill_model=FillModelSettings.from_dict(
                _require_mapping(raw["fill_model"], "fill_model")
            ),
            fee_model=FeeModelSettings.from_dict(
                _require_mapping(raw["fee_model"], "fee_model")
            ),
            latency=LatencySettings.from_dict(
                _require_mapping(raw["latency"], "latency")
            ),
            input_order=tuple(
                InputOrderRule.from_dict(item)
                for item in _mapping_sequence_of_mappings(
                    raw["input_order"], "input_order"
                )
            ),
        )


def validate_simulation_requirements(
    simulation: SimulationRequirements, data_requirements: DataRequirements
) -> None:
    if type(simulation) is not SimulationRequirements:
        raise TypeError("simulation must be an exact SimulationRequirements instance")
    if type(data_requirements) is not DataRequirements:
        raise TypeError("data_requirements must be an exact DataRequirements instance")
    if simulation.strategy_adapter_id != data_requirements.strategy_adapter_id:
        raise ValueError("simulation strategy_adapter_id mismatch")
    if simulation.data_requirements_id != data_requirements.requirements_id:
        raise ValueError("simulation data_requirements_id mismatch")
    if simulation.account.venue != data_requirements.venue:
        raise ValueError("simulation venue mismatch")
    expected_streams = {item.stream_id for item in data_requirements.streams}
    ordered_streams = {item.stream_id for item in simulation.input_order}
    unresolved = ordered_streams - expected_streams
    if unresolved:
        raise ValueError(f"simulation input order has unresolved streams: {unresolved}")
    missing = expected_streams - ordered_streams
    if missing:
        raise ValueError(f"simulation input order omits streams: {missing}")


@dataclass(frozen=True)
class EvaluationId:
    input_total_order_key: tuple[str, ...]
    strategy_instance_id: str
    evaluation_ordinal: int

    def __post_init__(self) -> None:
        key = _tuple_of_strings(self.input_total_order_key, "input_total_order_key")
        if not key:
            raise ValueError("input_total_order_key cannot be empty")
        object.__setattr__(self, "input_total_order_key", key)
        _require_string(self.strategy_instance_id, "strategy_instance_id")
        validate_json_count(self.evaluation_ordinal)

    def to_dict(self) -> dict[str, object]:
        return {
            "input_total_order_key": list(self.input_total_order_key),
            "strategy_instance_id": self.strategy_instance_id,
            "evaluation_ordinal": self.evaluation_ordinal,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EvaluationId:
        _require_exact_fields(
            raw,
            {
                "input_total_order_key",
                "strategy_instance_id",
                "evaluation_ordinal",
            },
            "evaluation ID",
        )
        ordinal = raw["evaluation_ordinal"]
        if type(ordinal) is not int:
            raise TypeError("evaluation_ordinal must be an integer")
        return cls(
            input_total_order_key=_mapping_string_sequence(
                raw["input_total_order_key"], "input_total_order_key"
            ),
            strategy_instance_id=_require_string(
                raw["strategy_instance_id"], "strategy_instance_id"
            ),
            evaluation_ordinal=ordinal,
        )


@dataclass(frozen=True)
class ObservationEnvelope:
    schema_version: str
    evaluation_id: EvaluationId
    stage_ordinal: int
    component_kind: str
    component_id: str
    component_version: str
    implementation_digest: str
    configuration_digest: str
    input_digest: str
    output_payload_schema_version: str
    output_payload_sha256: str
    output_payload: Mapping[str, JSONValue]
    state_before_projection_digest: str
    state_after_projection_digest: str
    stage_outcome: str
    final_decision: str | None
    final_reason: str | None
    causation_id: str
    trace_sequence: int

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            OBSERVATION_SCHEMA_VERSION,
            "ObservationEnvelope",
        )
        if type(self.evaluation_id) is not EvaluationId:
            raise TypeError("evaluation_id must be EvaluationId")
        validate_json_count(self.stage_ordinal)
        validate_json_count(self.trace_sequence)
        for value, field_name in (
            (self.component_kind, "component_kind"),
            (self.component_id, "component_id"),
            (self.component_version, "component_version"),
            (self.stage_outcome, "stage_outcome"),
            (self.causation_id, "causation_id"),
        ):
            _require_string(value, field_name)
        _require_versioned_id(
            self.output_payload_schema_version,
            "output_payload_schema_version",
        )
        allowed_kinds = {
            "readiness",
            "indicator",
            "signal",
            "gate",
            "decision",
            "sizing",
        }
        if self.component_kind not in allowed_kinds:
            raise ValueError(f"unsupported component_kind: {self.component_kind}")
        for field_name, value in (
            ("implementation_digest", self.implementation_digest),
            ("configuration_digest", self.configuration_digest),
            ("input_digest", self.input_digest),
            ("output_payload_sha256", self.output_payload_sha256),
            ("state_before_projection_digest", self.state_before_projection_digest),
            ("state_after_projection_digest", self.state_after_projection_digest),
        ):
            require_sha256(value, field_name=field_name)
        frozen = _freeze_json(self.output_payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("output_payload must be an object")
        object.__setattr__(self, "output_payload", frozen)
        expected = _payload_hash(
            _TRACE_RECORD_PAYLOAD_HASH_DOMAIN,
            self.output_payload_schema_version,
            frozen,
        )
        if expected != self.output_payload_sha256:
            raise ValueError("observation output_payload_sha256 mismatch")
        if (self.final_decision is None) != (self.final_reason is None):
            raise ValueError(
                "final_decision and final_reason must both be null or strings"
            )
        if self.final_decision is not None:
            _require_string(self.final_decision, "final_decision")
            _require_string(self.final_reason, "final_reason")

    @classmethod
    def create(
        cls,
        *,
        schema_version: str,
        evaluation_id: EvaluationId,
        stage_ordinal: int,
        component_kind: str,
        component_id: str,
        component_version: str,
        implementation_digest: str,
        configuration_digest: str,
        input_digest: str,
        output_payload_schema_version: str,
        output_payload: Mapping[str, object],
        state_before_projection_digest: str,
        state_after_projection_digest: str,
        stage_outcome: str,
        final_decision: str | None,
        final_reason: str | None,
        causation_id: str,
        trace_sequence: int,
    ) -> ObservationEnvelope:
        frozen = _freeze_json(output_payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("output_payload must be an object")
        return cls(
            schema_version=schema_version,
            evaluation_id=evaluation_id,
            stage_ordinal=stage_ordinal,
            component_kind=component_kind,
            component_id=component_id,
            component_version=component_version,
            implementation_digest=implementation_digest,
            configuration_digest=configuration_digest,
            input_digest=input_digest,
            output_payload_schema_version=output_payload_schema_version,
            output_payload_sha256=_payload_hash(
                _TRACE_RECORD_PAYLOAD_HASH_DOMAIN,
                output_payload_schema_version,
                frozen,
            ),
            output_payload=frozen,
            state_before_projection_digest=state_before_projection_digest,
            state_after_projection_digest=state_after_projection_digest,
            stage_outcome=stage_outcome,
            final_decision=final_decision,
            final_reason=final_reason,
            causation_id=causation_id,
            trace_sequence=trace_sequence,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "evaluation_id": self.evaluation_id.to_dict(),
            "stage_ordinal": self.stage_ordinal,
            "component_kind": self.component_kind,
            "component_id": self.component_id,
            "component_version": self.component_version,
            "implementation_digest": self.implementation_digest,
            "configuration_digest": self.configuration_digest,
            "input_digest": self.input_digest,
            "output_payload_schema_version": self.output_payload_schema_version,
            "output_payload_sha256": self.output_payload_sha256,
            "output_payload": _thaw_json(self.output_payload),
            "state_before_projection_digest": self.state_before_projection_digest,
            "state_after_projection_digest": self.state_after_projection_digest,
            "stage_outcome": self.stage_outcome,
            "final_decision": self.final_decision,
            "final_reason": self.final_reason,
            "causation_id": self.causation_id,
            "trace_sequence": self.trace_sequence,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ObservationEnvelope:
        fields = {
            "schema_version",
            "evaluation_id",
            "stage_ordinal",
            "component_kind",
            "component_id",
            "component_version",
            "implementation_digest",
            "configuration_digest",
            "input_digest",
            "output_payload_schema_version",
            "output_payload_sha256",
            "output_payload",
            "state_before_projection_digest",
            "state_after_projection_digest",
            "stage_outcome",
            "final_decision",
            "final_reason",
            "causation_id",
            "trace_sequence",
        }
        _require_exact_fields(raw, fields, "ObservationEnvelope")
        payload = _require_mapping(raw["output_payload"], "output_payload")
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            evaluation_id=EvaluationId.from_dict(
                _require_mapping(raw["evaluation_id"], "evaluation_id")
            ),
            stage_ordinal=_mapping_int(raw["stage_ordinal"], "stage_ordinal"),
            component_kind=_require_string(raw["component_kind"], "component_kind"),
            component_id=_require_string(raw["component_id"], "component_id"),
            component_version=_require_string(
                raw["component_version"], "component_version"
            ),
            implementation_digest=_require_string(
                raw["implementation_digest"], "implementation_digest"
            ),
            configuration_digest=_require_string(
                raw["configuration_digest"], "configuration_digest"
            ),
            input_digest=_require_string(raw["input_digest"], "input_digest"),
            output_payload_schema_version=_require_string(
                raw["output_payload_schema_version"],
                "output_payload_schema_version",
            ),
            output_payload_sha256=_require_string(
                raw["output_payload_sha256"], "output_payload_sha256"
            ),
            output_payload=payload,
            state_before_projection_digest=_require_string(
                raw["state_before_projection_digest"],
                "state_before_projection_digest",
            ),
            state_after_projection_digest=_require_string(
                raw["state_after_projection_digest"],
                "state_after_projection_digest",
            ),
            stage_outcome=_require_string(raw["stage_outcome"], "stage_outcome"),
            final_decision=_optional_string(raw["final_decision"], "final_decision"),
            final_reason=_optional_string(raw["final_reason"], "final_reason"),
            causation_id=_require_string(raw["causation_id"], "causation_id"),
            trace_sequence=_mapping_int(raw["trace_sequence"], "trace_sequence"),
        )


@dataclass(frozen=True)
class TraceEnvelope:
    schema_version: str
    trace_sequence: int
    record_type: str
    strategy_adapter_id: str
    ts_event_ns: str
    ts_init_ns: str
    scope: str
    input_total_order_key: tuple[str, ...] | None
    causation_id: str | None
    payload_schema_version: str
    payload_sha256: str
    payload: Mapping[str, JSONValue]

    def __post_init__(self) -> None:
        _require_fixed_schema_version(
            self.schema_version,
            TRACE_SCHEMA_VERSION,
            "trace",
        )
        validate_json_count(self.trace_sequence)
        for value, name in (
            (self.record_type, "record_type"),
            (self.scope, "scope"),
        ):
            _require_string(value, name)
        _require_versioned_id(self.strategy_adapter_id, "strategy_adapter_id")
        _require_versioned_id(
            self.payload_schema_version, "payload_schema_version"
        )
        require_u64_string(self.ts_event_ns)
        require_u64_string(self.ts_init_ns)
        if self.input_total_order_key is not None:
            key = _tuple_of_strings(self.input_total_order_key, "input_total_order_key")
            if not key:
                raise ValueError("input_total_order_key cannot be empty")
            object.__setattr__(self, "input_total_order_key", key)
        if self.causation_id is not None:
            _require_string(self.causation_id, "causation_id")
        require_sha256(self.payload_sha256, field_name="payload_sha256")
        frozen = _freeze_json(self.payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("trace payload must be an object")
        object.__setattr__(self, "payload", frozen)
        expected = _payload_hash(
            _TRACE_RECORD_PAYLOAD_HASH_DOMAIN,
            self.payload_schema_version,
            frozen,
        )
        if expected != self.payload_sha256:
            raise ValueError("trace payload_sha256 mismatch")

    @classmethod
    def create(
        cls,
        *,
        trace_sequence: int,
        record_type: str,
        strategy_adapter_id: str,
        ts_event_ns: str,
        ts_init_ns: str,
        scope: str,
        input_total_order_key: Sequence[str] | None,
        causation_id: str | None,
        payload_schema_version: str,
        payload: Mapping[str, object],
    ) -> TraceEnvelope:
        frozen = _freeze_json(payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("trace payload must be an object")
        order_key: tuple[str, ...] | None
        if input_total_order_key is None:
            order_key = None
        else:
            order_key = _tuple_of_strings(
                input_total_order_key, "input_total_order_key"
            )
        return cls(
            schema_version=TRACE_SCHEMA_VERSION,
            trace_sequence=trace_sequence,
            record_type=record_type,
            strategy_adapter_id=strategy_adapter_id,
            ts_event_ns=ts_event_ns,
            ts_init_ns=ts_init_ns,
            scope=scope,
            input_total_order_key=order_key,
            causation_id=causation_id,
            payload_schema_version=payload_schema_version,
            payload_sha256=_payload_hash(
                _TRACE_RECORD_PAYLOAD_HASH_DOMAIN,
                payload_schema_version,
                frozen,
            ),
            payload=frozen,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "trace_sequence": self.trace_sequence,
            "record_type": self.record_type,
            "strategy_adapter_id": self.strategy_adapter_id,
            "ts_event_ns": self.ts_event_ns,
            "ts_init_ns": self.ts_init_ns,
            "scope": self.scope,
            "input_total_order_key": (
                None
                if self.input_total_order_key is None
                else list(self.input_total_order_key)
            ),
            "causation_id": self.causation_id,
            "payload_schema_version": self.payload_schema_version,
            "payload_sha256": self.payload_sha256,
            "payload": _thaw_json(self.payload),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> TraceEnvelope:
        fields = {
            "schema_version",
            "trace_sequence",
            "record_type",
            "strategy_adapter_id",
            "ts_event_ns",
            "ts_init_ns",
            "scope",
            "input_total_order_key",
            "causation_id",
            "payload_schema_version",
            "payload_sha256",
            "payload",
        }
        _require_exact_fields(raw, fields, "trace envelope")
        order_key_raw = raw["input_total_order_key"]
        order_key = (
            None
            if order_key_raw is None
            else _mapping_string_sequence(order_key_raw, "input_total_order_key")
        )
        return cls(
            schema_version=_require_string(raw["schema_version"], "schema_version"),
            trace_sequence=_mapping_int(raw["trace_sequence"], "trace_sequence"),
            record_type=_require_string(raw["record_type"], "record_type"),
            strategy_adapter_id=_require_string(
                raw["strategy_adapter_id"], "strategy_adapter_id"
            ),
            ts_event_ns=_require_string(raw["ts_event_ns"], "ts_event_ns"),
            ts_init_ns=_require_string(raw["ts_init_ns"], "ts_init_ns"),
            scope=_require_string(raw["scope"], "scope"),
            input_total_order_key=order_key,
            causation_id=_optional_string(raw["causation_id"], "causation_id"),
            payload_schema_version=_require_string(
                raw["payload_schema_version"], "payload_schema_version"
            ),
            payload_sha256=_require_string(raw["payload_sha256"], "payload_sha256"),
            payload=_require_mapping(raw["payload"], "payload"),
        )


def actor_stage_context_to_dict(
    observation: ObservationEnvelope,
) -> dict[str, object]:
    """Project an observation into the exact actor-stage trace context."""

    if type(observation) is not ObservationEnvelope:
        raise TypeError("observation must be an exact ObservationEnvelope")
    return {
        "evaluation_id": observation.evaluation_id.to_dict(),
        "stage_ordinal": observation.stage_ordinal,
        "component_kind": observation.component_kind,
        "component_id": observation.component_id,
        "component_version": observation.component_version,
        "implementation_digest": observation.implementation_digest,
        "configuration_digest": observation.configuration_digest,
        "input_digest": observation.input_digest,
        "output_payload_schema_version": (
            observation.output_payload_schema_version
        ),
        "output_payload_sha256": observation.output_payload_sha256,
        "state_before_projection_digest": (
            observation.state_before_projection_digest
        ),
        "state_after_projection_digest": (
            observation.state_after_projection_digest
        ),
        "stage_outcome": observation.stage_outcome,
        "final_decision": observation.final_decision,
        "final_reason": observation.final_reason,
    }


def actor_stage_context_from_dict(
    raw: Mapping[str, object], *, envelope: TraceEnvelope
) -> ObservationEnvelope:
    """Reconstruct a bound observation from an exact actor-stage projection."""

    if type(envelope) is not TraceEnvelope:
        raise TypeError("envelope must be an exact TraceEnvelope")
    fields = {
        "evaluation_id",
        "stage_ordinal",
        "component_kind",
        "component_id",
        "component_version",
        "implementation_digest",
        "configuration_digest",
        "input_digest",
        "output_payload_schema_version",
        "output_payload_sha256",
        "state_before_projection_digest",
        "state_after_projection_digest",
        "stage_outcome",
        "final_decision",
        "final_reason",
    }
    _require_exact_fields(raw, fields, "actor stage_context")
    if envelope.input_total_order_key is None:
        raise ValueError("actor stage input_total_order_key must be non-null")
    if envelope.causation_id is None:
        raise ValueError("actor stage causation_id must be non-null")
    evaluation_id = EvaluationId.from_dict(
        _require_mapping(raw["evaluation_id"], "evaluation_id")
    )
    return ObservationEnvelope(
        schema_version=OBSERVATION_SCHEMA_VERSION,
        evaluation_id=evaluation_id,
        stage_ordinal=_mapping_int(raw["stage_ordinal"], "stage_ordinal"),
        component_kind=_require_string(raw["component_kind"], "component_kind"),
        component_id=_require_string(raw["component_id"], "component_id"),
        component_version=_require_string(
            raw["component_version"], "component_version"
        ),
        implementation_digest=_require_string(
            raw["implementation_digest"], "implementation_digest"
        ),
        configuration_digest=_require_string(
            raw["configuration_digest"], "configuration_digest"
        ),
        input_digest=_require_string(raw["input_digest"], "input_digest"),
        output_payload_schema_version=_require_string(
            raw["output_payload_schema_version"],
            "output_payload_schema_version",
        ),
        output_payload_sha256=_require_string(
            raw["output_payload_sha256"], "output_payload_sha256"
        ),
        output_payload=envelope.payload,
        state_before_projection_digest=_require_string(
            raw["state_before_projection_digest"],
            "state_before_projection_digest",
        ),
        state_after_projection_digest=_require_string(
            raw["state_after_projection_digest"],
            "state_after_projection_digest",
        ),
        stage_outcome=_require_string(raw["stage_outcome"], "stage_outcome"),
        final_decision=_optional_string(raw["final_decision"], "final_decision"),
        final_reason=_optional_string(raw["final_reason"], "final_reason"),
        causation_id=envelope.causation_id,
        trace_sequence=envelope.trace_sequence,
    )


_ACTOR_STAGE_RECORD_TYPES = frozenset(
    {"readiness", "indicator", "signal", "gate", "decision", "sizing"}
)
_LIFECYCLE_EVENT_RECORD_TYPES = frozenset(
    {
        "configuration",
        "subscription",
        "order",
        "fill",
        "position",
        "accounting",
        "recovery",
    }
)


def _validate_trace_record_partition(
    record_type: object,
    record_variant: object,
) -> None:
    record_type = _require_string(record_type, "record_type")
    record_variant = _require_string(record_variant, "record_variant")
    if (
        record_type in _ACTOR_STAGE_RECORD_TYPES
        and record_variant == "lifecycle_event"
    ):
        raise ValueError(
            f"trace record partition mismatch: {record_type} requires actor_stage"
        )
    if (
        record_type in _LIFECYCLE_EVENT_RECORD_TYPES
        and record_variant == "actor_stage"
    ):
        raise ValueError(
            f"trace record partition mismatch: {record_type} requires lifecycle_event"
        )


def _validate_trace_record_schema_fields(
    record_type: object,
    record_variant: object,
    payload_schema_version: object,
) -> None:
    _require_string(record_type, "record_type")
    if record_type in {"actor_stage", "lifecycle_event"}:
        raise ValueError("record_type must be distinct from record_variant")
    if type(record_variant) is not str:
        raise TypeError("record_variant must be an exact string")
    if record_variant not in {"actor_stage", "lifecycle_event"}:
        raise ValueError(f"unsupported record_variant: {record_variant}")
    _validate_trace_record_partition(record_type, record_variant)
    _require_versioned_id(payload_schema_version, "payload_schema_version")


@dataclass(frozen=True)
class TraceRecordSchema:
    record_type: str
    record_variant: str
    payload_schema_version: str

    def __post_init__(self) -> None:
        _validate_trace_record_schema_fields(
            self.record_type,
            self.record_variant,
            self.payload_schema_version,
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "record_type": self.record_type,
            "record_variant": self.record_variant,
            "payload_schema_version": self.payload_schema_version,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> TraceRecordSchema:
        _require_exact_fields(
            raw,
            {"record_type", "record_variant", "payload_schema_version"},
            "trace record schema",
        )
        return cls(
            record_type=_require_string(raw["record_type"], "record_type"),
            record_variant=_require_string(
                raw["record_variant"], "record_variant"
            ),
            payload_schema_version=_require_string(
                raw["payload_schema_version"], "payload_schema_version"
            ),
        )


@dataclass(frozen=True)
class LifecycleEventContext:
    event_id: str
    event_ordinal: int
    causal_evaluation_id: str | None

    def __post_init__(self) -> None:
        _require_string(self.event_id, "event_id")
        validate_json_count(self.event_ordinal)
        if self.causal_evaluation_id is not None:
            _require_string(self.causal_evaluation_id, "causal_evaluation_id")

    def to_dict(self) -> dict[str, object]:
        return {
            "event_id": self.event_id,
            "event_ordinal": self.event_ordinal,
            "causal_evaluation_id": self.causal_evaluation_id,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> LifecycleEventContext:
        _require_exact_fields(
            raw,
            {"event_id", "event_ordinal", "causal_evaluation_id"},
            "lifecycle event context",
        )
        return cls(
            event_id=_require_string(raw["event_id"], "event_id"),
            event_ordinal=_mapping_int(raw["event_ordinal"], "event_ordinal"),
            causal_evaluation_id=_optional_string(
                raw["causal_evaluation_id"], "causal_evaluation_id"
            ),
        )


@dataclass(frozen=True)
class ActorStageTraceRecord:
    envelope: TraceEnvelope
    stage_context: ObservationEnvelope

    def __post_init__(self) -> None:
        if type(self.envelope) is not TraceEnvelope:
            raise TypeError("envelope must be TraceEnvelope")
        if type(self.stage_context) is not ObservationEnvelope:
            raise TypeError("stage_context must be ObservationEnvelope")
        _validate_trace_record_partition(
            self.envelope.record_type, self.record_variant
        )
        if self.envelope.record_type != self.stage_context.component_kind:
            raise ValueError(
                "actor stage record_type must equal stage component_kind"
            )
        if self.envelope.trace_sequence != self.stage_context.trace_sequence:
            raise ValueError("actor stage trace_sequence mismatch")
        if (
            self.envelope.input_total_order_key
            != self.stage_context.evaluation_id.input_total_order_key
        ):
            raise ValueError("actor stage input_total_order_key mismatch")
        if self.envelope.causation_id != self.stage_context.causation_id:
            raise ValueError("actor stage causation_id mismatch")
        if (
            self.envelope.payload_schema_version
            != self.stage_context.output_payload_schema_version
        ):
            raise ValueError("actor stage payload_schema_version mismatch")
        if self.envelope.payload_sha256 != self.stage_context.output_payload_sha256:
            raise ValueError("actor stage payload_sha256 mismatch")
        if self.envelope.payload != self.stage_context.output_payload:
            raise ValueError("actor stage payload mismatch")

    @property
    def record_variant(self) -> str:
        return "actor_stage"


@dataclass(frozen=True)
class LifecycleEventTraceRecord:
    envelope: TraceEnvelope
    event_context: LifecycleEventContext

    def __post_init__(self) -> None:
        if type(self.envelope) is not TraceEnvelope:
            raise TypeError("envelope must be TraceEnvelope")
        if type(self.event_context) is not LifecycleEventContext:
            raise TypeError("event_context must be LifecycleEventContext")
        _validate_trace_record_partition(
            self.envelope.record_type, self.record_variant
        )
        if self.envelope.record_type in {"actor_stage", "lifecycle_event"}:
            raise ValueError("lifecycle event record_type must name an event type")

    @property
    def record_variant(self) -> str:
        return "lifecycle_event"


TraceRecord: TypeAlias = ActorStageTraceRecord | LifecycleEventTraceRecord


def trace_record_to_dict(record: TraceRecord) -> dict[str, object]:
    if type(record) not in (ActorStageTraceRecord, LifecycleEventTraceRecord):
        raise TypeError("record must be an exact trace record variant")
    raw = record.envelope.to_dict()
    raw["record_variant"] = record.record_variant
    if type(record) is ActorStageTraceRecord:
        raw["stage_context"] = actor_stage_context_to_dict(record.stage_context)
        raw["event_context"] = None
    else:
        raw["stage_context"] = None
        raw["event_context"] = record.event_context.to_dict()
    return raw


def validate_trace_record(
    record: TraceRecord,
    registered_schemas: Sequence[TraceRecordSchema],
) -> None:
    if type(record) not in (ActorStageTraceRecord, LifecycleEventTraceRecord):
        raise TypeError("record must be an exact trace record variant")
    _validate_trace_record_partition(
        record.envelope.record_type, record.record_variant
    )
    _require_exact_instances(
        registered_schemas, TraceRecordSchema, "registered_schemas"
    )
    schemas = tuple(registered_schemas)
    for schema in schemas:
        _validate_trace_record_schema_fields(
            schema.record_type,
            schema.record_variant,
            schema.payload_schema_version,
        )
    _require_unique(
        tuple(item.record_type for item in schemas),
        "registered record_type",
    )
    schema_by_type = {item.record_type: item for item in schemas}
    schema = schema_by_type.get(record.envelope.record_type)
    if schema is None:
        raise ValueError(
            f"unregistered trace record: {record.envelope.record_type}"
        )
    if schema.record_variant != record.record_variant:
        raise ValueError("registered trace record_variant mismatch")
    if schema.payload_schema_version != record.envelope.payload_schema_version:
        raise ValueError("registered trace payload schema mismatch")


def parse_trace_record(
    raw: Mapping[str, object],
    *,
    registered_schemas: Sequence[TraceRecordSchema],
) -> TraceRecord:
    envelope_fields = {
        "schema_version",
        "trace_sequence",
        "record_type",
        "strategy_adapter_id",
        "ts_event_ns",
        "ts_init_ns",
        "scope",
        "input_total_order_key",
        "causation_id",
        "payload_schema_version",
        "payload_sha256",
        "payload",
    }
    expected = envelope_fields | {"record_variant", "stage_context", "event_context"}
    _require_exact_fields(raw, expected, "trace record")
    envelope = TraceEnvelope.from_dict({key: raw[key] for key in envelope_fields})
    variant = _require_string(raw["record_variant"], "record_variant")
    _validate_trace_record_partition(envelope.record_type, variant)
    if variant == "actor_stage":
        if raw["event_context"] is not None:
            raise ValueError("actor_stage event_context must be null")
        if raw["stage_context"] is None:
            raise ValueError("actor_stage stage_context must be non-null")
        record: TraceRecord = ActorStageTraceRecord(
            envelope=envelope,
            stage_context=actor_stage_context_from_dict(
                _require_mapping(raw["stage_context"], "stage_context"),
                envelope=envelope,
            ),
        )
    elif variant == "lifecycle_event":
        if raw["stage_context"] is not None:
            raise ValueError("lifecycle_event stage_context must be null")
        if raw["event_context"] is None:
            raise ValueError("lifecycle_event event_context must be non-null")
        record = LifecycleEventTraceRecord(
            envelope=envelope,
            event_context=LifecycleEventContext.from_dict(
                _require_mapping(raw["event_context"], "event_context")
            ),
        )
    else:
        raise ValueError(f"unknown trace record_variant: {variant}")
    validate_trace_record(record, registered_schemas)
    return record


class StrategyValidationAdapter(Protocol):
    """Interface exposed by a reviewed, source-locked strategy adapter."""

    @property
    def adapter_id(self) -> str: ...

    def data_requirements(self) -> DataRequirements: ...

    def simulation_requirements(self) -> SimulationRequirements: ...

    def pipeline_descriptors(
        self,
    ) -> tuple[
        IndicatorPipelineDescriptor,
        SignalPipelineDescriptor,
        EntryGatePipelineDescriptor,
    ]: ...


class MarketDataProviderAdapter(Protocol):
    """Interface for a reviewed provider; concrete providers arrive later."""

    @property
    def adapter_id(self) -> str: ...

    @property
    def capability(self) -> ProviderCapability: ...


AdapterFactory: TypeAlias = Callable[[], StrategyValidationAdapter]


def _mapping_string_sequence(value: object, field_name: str) -> tuple[str, ...]:
    if type(value) is not list:
        raise TypeError(f"{field_name} must be an array")
    return tuple(_require_string(item, field_name) for item in value)


def _mapping_sequence_of_mappings(
    value: object, field_name: str
) -> tuple[Mapping[str, object], ...]:
    if type(value) is not list:
        raise TypeError(f"{field_name} must be an array")
    return tuple(_require_mapping(item, field_name) for item in value)


def _require_mapping(value: object, field_name: str) -> Mapping[str, object]:
    if type(value) is not dict:
        raise TypeError(f"{field_name} must be an exact object")
    if any(type(key) is not str for key in value):
        raise TypeError(f"{field_name} object keys must be exact strings")
    return value


def _mapping_int(value: object, field_name: str) -> int:
    if type(value) is not int:
        raise TypeError(f"{field_name} must be an integer")
    return value


def _optional_string(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    return _require_string(value, field_name)


def _require_bool(value: object, field_name: str) -> bool:
    if type(value) is not bool:
        raise TypeError(f"{field_name} must be a boolean")
    return value
