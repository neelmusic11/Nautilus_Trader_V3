"""Pure, offline data-readiness evaluation for the PF2.2 platform seam."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
import hashlib
from itertools import pairwise
import json
import re


READINESS_SCHEMA_VERSION = "nt-v4-data-readiness/v1"
FINALITY_POLICY = "last_fully_closed_bar"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ReadinessStatus(str, Enum):
    READY = "READY"
    BLOCKED = "BLOCKED"


class ReadinessReason(str, Enum):
    IDENTITY_MISMATCH = "identity_mismatch"
    DEPENDENCY_MANIFEST_MISMATCH = "dependency_manifest_mismatch"
    SUBSCRIPTION_MISMATCH = "subscription_mismatch"
    SUBSCRIPTION_INACTIVE = "subscription_inactive"
    STREAM_MANIFEST_MISMATCH = "stream_manifest_mismatch"
    ACQUISITION_INTERRUPTED = "acquisition_interrupted"
    RESTART_UNPROVEN = "restart_unproven"
    INTEGRITY_MISMATCH = "integrity_mismatch"
    STORAGE_UNAVAILABLE = "storage_unavailable"
    STORAGE_INSUFFICIENT = "storage_insufficient"
    WARMUP_INSUFFICIENT = "warmup_insufficient"
    FINALITY_UNPROVEN = "finality_unproven"
    CURSOR_REGRESSION = "cursor_regression"
    CURSOR_INCOMPLETE = "cursor_incomplete"
    CURSOR_GENERATION_MISMATCH = "cursor_generation_mismatch"
    COVERAGE_ORDER_INVALID = "coverage_order_invalid"
    COVERAGE_INCOMPLETE = "coverage_incomplete"
    BACKFILL_INCOMPLETE = "backfill_incomplete"
    DATA_UNAVAILABLE = "data_unavailable"
    DATA_STALE = "data_stale"
    RETENTION_INSUFFICIENT = "retention_insufficient"


def _require_exact_fields(
    raw: Mapping[str, object], expected: set[str], name: str
) -> dict[str, object]:
    if type(raw) is not dict:
        raise TypeError(f"{name} must be an exact object")
    if any(type(key) is not str for key in raw):
        raise TypeError(f"{name} keys must be exact strings")
    unknown = sorted(set(raw) - expected)
    missing = sorted(expected - set(raw))
    if unknown:
        raise ValueError(f"{name} has unknown fields: {unknown}")
    if missing:
        raise ValueError(f"{name} is missing fields: {missing}")
    return raw


def _text(value: object, name: str) -> str:
    if type(value) is not str or not value or value != value.strip():
        raise ValueError(f"{name} must be a nonempty trimmed string")
    return value


def _nonnegative_int(value: object, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def _positive_int(value: object, name: str) -> int:
    value = _nonnegative_int(value, name)
    if value == 0:
        raise ValueError(f"{name} must be positive")
    return value


def _boolean(value: object, name: str) -> bool:
    if type(value) is not bool:
        raise TypeError(f"{name} must be a boolean")
    return value


def _sha256(value: object, name: str) -> str:
    value = _text(value, name)
    if _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{name} must be a lowercase SHA-256 hex digest")
    return value


def _require_material_digest(value: object, name: str) -> None:
    if _sha256(value, name) == "0" * 64:
        raise ValueError(f"{name} cannot be an all-zero placeholder")


def _string_tuple(
    value: object, name: str, *, require_nonempty: bool = True
) -> tuple[str, ...]:
    if type(value) not in (list, tuple):
        raise TypeError(f"{name} must be a list or tuple")
    result = tuple(_text(item, f"{name} item") for item in value)
    if len(set(result)) != len(result):
        raise ValueError(f"{name} must not contain duplicates")
    if require_nonempty and not result:
        raise ValueError(f"{name} must not be empty")
    return result


def _int_tuple(value: object, name: str, *, unique: bool) -> tuple[int, ...]:
    if type(value) not in (list, tuple):
        raise TypeError(f"{name} must be a list or tuple")
    result = tuple(_nonnegative_int(item, f"{name} item") for item in value)
    if unique and len(set(result)) != len(result):
        raise ValueError(f"{name} must not contain duplicates")
    return result


def _mapping_tuple(value: object, name: str) -> tuple[dict[str, object], ...]:
    if type(value) not in (list, tuple):
        raise TypeError(f"{name} must be a list or tuple")
    result: list[dict[str, object]] = []
    for item in value:
        if type(item) is not dict:
            raise TypeError(f"{name} items must be exact objects")
        result.append(item)
    return tuple(result)


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class StreamReadinessRequirement:
    stream_id: str
    duration_ns: int
    warmup_observations: int
    max_staleness_ns: int

    def __post_init__(self) -> None:
        _text(self.stream_id, "stream_id")
        _positive_int(self.duration_ns, "duration_ns")
        _positive_int(self.warmup_observations, "warmup_observations")
        _positive_int(self.max_staleness_ns, "max_staleness_ns")

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "duration_ns": self.duration_ns,
            "warmup_observations": self.warmup_observations,
            "max_staleness_ns": self.max_staleness_ns,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StreamReadinessRequirement:
        raw = _require_exact_fields(
            raw,
            {"stream_id", "duration_ns", "warmup_observations", "max_staleness_ns"},
            "stream readiness requirement",
        )
        return cls(
            stream_id=_text(raw["stream_id"], "stream_id"),
            duration_ns=_positive_int(raw["duration_ns"], "duration_ns"),
            warmup_observations=_positive_int(
                raw["warmup_observations"], "warmup_observations"
            ),
            max_staleness_ns=_positive_int(raw["max_staleness_ns"], "max_staleness_ns"),
        )


@dataclass(frozen=True)
class DataReadinessRequest:
    schema_version: str
    fixture_id: str
    data_requirements_id: str
    source_binding_id: str
    provider_adapter_id: str
    provider_capability_id: str
    instrument_set_id: str
    catalog_id: str
    dependency_ids: tuple[str, ...]
    subscription_ids: tuple[str, ...]
    window_start_ns: int
    window_end_exclusive_ns: int
    streams: tuple[StreamReadinessRequirement, ...]
    finality_policy: str
    retention_start_ns: int
    retention_end_ns: int
    minimum_free_bytes: int
    expected_catalog_sha256: str
    expected_metadata_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != READINESS_SCHEMA_VERSION:
            raise ValueError("invalid data-readiness schema_version")
        for value, name in (
            (self.fixture_id, "fixture_id"),
            (self.data_requirements_id, "data_requirements_id"),
            (self.source_binding_id, "source_binding_id"),
            (self.provider_adapter_id, "provider_adapter_id"),
            (self.provider_capability_id, "provider_capability_id"),
            (self.instrument_set_id, "instrument_set_id"),
            (self.catalog_id, "catalog_id"),
        ):
            _text(value, name)
        if type(self.dependency_ids) is not tuple:
            raise TypeError("dependency_ids must be an exact tuple")
        if type(self.subscription_ids) is not tuple:
            raise TypeError("subscription_ids must be an exact tuple")
        if type(self.streams) is not tuple:
            raise TypeError("streams must be an exact tuple")
        _string_tuple(self.dependency_ids, "dependency_ids")
        _string_tuple(self.subscription_ids, "subscription_ids")
        if not self.streams or any(
            type(item) is not StreamReadinessRequirement for item in self.streams
        ):
            raise TypeError("streams must contain exact readiness requirements")
        stream_ids = tuple(item.stream_id for item in self.streams)
        if len(set(stream_ids)) != len(stream_ids):
            raise ValueError("streams must not contain duplicate stream IDs")
        start = _nonnegative_int(self.window_start_ns, "window_start_ns")
        end = _positive_int(self.window_end_exclusive_ns, "window_end_exclusive_ns")
        if end <= start:
            raise ValueError("window_end_exclusive_ns must be after window_start_ns")
        for stream in self.streams:
            if start % stream.duration_ns or end % stream.duration_ns:
                raise ValueError("window must align to every stream duration")
        if self.finality_policy != FINALITY_POLICY:
            raise ValueError("unsupported finality_policy")
        retention_start = _nonnegative_int(
            self.retention_start_ns, "retention_start_ns"
        )
        retention_end = _positive_int(self.retention_end_ns, "retention_end_ns")
        if retention_start > start or retention_end < end:
            raise ValueError("retention bounds must cover the requested window")
        _nonnegative_int(self.minimum_free_bytes, "minimum_free_bytes")
        _require_material_digest(self.expected_catalog_sha256, "expected_catalog_sha256")
        _require_material_digest(self.expected_metadata_sha256, "expected_metadata_sha256")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "fixture_id": self.fixture_id,
            "data_requirements_id": self.data_requirements_id,
            "source_binding_id": self.source_binding_id,
            "provider_adapter_id": self.provider_adapter_id,
            "provider_capability_id": self.provider_capability_id,
            "instrument_set_id": self.instrument_set_id,
            "catalog_id": self.catalog_id,
            "dependency_ids": list(self.dependency_ids),
            "subscription_ids": list(self.subscription_ids),
            "window_start_ns": self.window_start_ns,
            "window_end_exclusive_ns": self.window_end_exclusive_ns,
            "streams": [item.to_dict() for item in self.streams],
            "finality_policy": self.finality_policy,
            "retention_start_ns": self.retention_start_ns,
            "retention_end_ns": self.retention_end_ns,
            "minimum_free_bytes": self.minimum_free_bytes,
            "expected_catalog_sha256": self.expected_catalog_sha256,
            "expected_metadata_sha256": self.expected_metadata_sha256,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> DataReadinessRequest:
        raw = _require_exact_fields(
            raw,
            {
                "schema_version",
                "fixture_id",
                "data_requirements_id",
                "source_binding_id",
                "provider_adapter_id",
                "provider_capability_id",
                "instrument_set_id",
                "catalog_id",
                "dependency_ids",
                "subscription_ids",
                "window_start_ns",
                "window_end_exclusive_ns",
                "streams",
                "finality_policy",
                "retention_start_ns",
                "retention_end_ns",
                "minimum_free_bytes",
                "expected_catalog_sha256",
                "expected_metadata_sha256",
            },
            "data-readiness request",
        )
        streams = tuple(
            StreamReadinessRequirement.from_dict(item)
            for item in _mapping_tuple(raw["streams"], "streams")
        )
        return cls(
            schema_version=_text(raw["schema_version"], "schema_version"),
            fixture_id=_text(raw["fixture_id"], "fixture_id"),
            data_requirements_id=_text(
                raw["data_requirements_id"], "data_requirements_id"
            ),
            source_binding_id=_text(raw["source_binding_id"], "source_binding_id"),
            provider_adapter_id=_text(
                raw["provider_adapter_id"], "provider_adapter_id"
            ),
            provider_capability_id=_text(
                raw["provider_capability_id"], "provider_capability_id"
            ),
            instrument_set_id=_text(raw["instrument_set_id"], "instrument_set_id"),
            catalog_id=_text(raw["catalog_id"], "catalog_id"),
            dependency_ids=_string_tuple(raw["dependency_ids"], "dependency_ids"),
            subscription_ids=_string_tuple(raw["subscription_ids"], "subscription_ids"),
            window_start_ns=_nonnegative_int(raw["window_start_ns"], "window_start_ns"),
            window_end_exclusive_ns=_positive_int(
                raw["window_end_exclusive_ns"], "window_end_exclusive_ns"
            ),
            streams=streams,
            finality_policy=_text(raw["finality_policy"], "finality_policy"),
            retention_start_ns=_nonnegative_int(
                raw["retention_start_ns"], "retention_start_ns"
            ),
            retention_end_ns=_positive_int(raw["retention_end_ns"], "retention_end_ns"),
            minimum_free_bytes=_nonnegative_int(
                raw["minimum_free_bytes"], "minimum_free_bytes"
            ),
            expected_catalog_sha256=_sha256(
                raw["expected_catalog_sha256"], "expected_catalog_sha256"
            ),
            expected_metadata_sha256=_sha256(
                raw["expected_metadata_sha256"], "expected_metadata_sha256"
            ),
        )


@dataclass(frozen=True)
class SubscriptionEvidence:
    subscription_id: str
    stream_id: str
    active: bool

    def __post_init__(self) -> None:
        _text(self.subscription_id, "subscription_id")
        _text(self.stream_id, "stream_id")
        _boolean(self.active, "active")

    def to_dict(self) -> dict[str, object]:
        return {
            "subscription_id": self.subscription_id,
            "stream_id": self.stream_id,
            "active": self.active,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> SubscriptionEvidence:
        raw = _require_exact_fields(
            raw,
            {"subscription_id", "stream_id", "active"},
            "subscription evidence",
        )
        return cls(
            subscription_id=_text(raw["subscription_id"], "subscription_id"),
            stream_id=_text(raw["stream_id"], "stream_id"),
            active=_boolean(raw["active"], "active"),
        )


@dataclass(frozen=True)
class StreamReadinessEvidence:
    stream_id: str
    observed_open_ns: tuple[int, ...]
    warmup_observations: int
    settled_through_ns: int
    cursor_previous_next_open_ns: int | None
    cursor_next_open_ns: int
    cursor_generation: int
    available: bool
    age_ns: int
    retained_from_ns: int
    retained_through_ns: int
    backfill_requested_open_ns: tuple[int, ...]
    backfill_completed_open_ns: tuple[int, ...]
    resumed_from_open_ns: int | None

    def __post_init__(self) -> None:
        _text(self.stream_id, "stream_id")
        _int_tuple(self.observed_open_ns, "observed_open_ns", unique=False)
        _positive_int(self.warmup_observations, "warmup_observations")
        _nonnegative_int(self.settled_through_ns, "settled_through_ns")
        for value, name in (
            (self.cursor_previous_next_open_ns, "cursor_previous_next_open_ns"),
            (self.resumed_from_open_ns, "resumed_from_open_ns"),
        ):
            if value is not None:
                _nonnegative_int(value, name)
        _nonnegative_int(self.cursor_next_open_ns, "cursor_next_open_ns")
        _positive_int(self.cursor_generation, "cursor_generation")
        _boolean(self.available, "available")
        _nonnegative_int(self.age_ns, "age_ns")
        _nonnegative_int(self.retained_from_ns, "retained_from_ns")
        _nonnegative_int(self.retained_through_ns, "retained_through_ns")
        _int_tuple(
            self.backfill_requested_open_ns,
            "backfill_requested_open_ns",
            unique=True,
        )
        _int_tuple(
            self.backfill_completed_open_ns,
            "backfill_completed_open_ns",
            unique=True,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "observed_open_ns": list(self.observed_open_ns),
            "warmup_observations": self.warmup_observations,
            "settled_through_ns": self.settled_through_ns,
            "cursor_previous_next_open_ns": self.cursor_previous_next_open_ns,
            "cursor_next_open_ns": self.cursor_next_open_ns,
            "cursor_generation": self.cursor_generation,
            "available": self.available,
            "age_ns": self.age_ns,
            "retained_from_ns": self.retained_from_ns,
            "retained_through_ns": self.retained_through_ns,
            "backfill_requested_open_ns": list(self.backfill_requested_open_ns),
            "backfill_completed_open_ns": list(self.backfill_completed_open_ns),
            "resumed_from_open_ns": self.resumed_from_open_ns,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StreamReadinessEvidence:
        raw = _require_exact_fields(
            raw,
            {
                "stream_id",
                "observed_open_ns",
                "warmup_observations",
                "settled_through_ns",
                "cursor_previous_next_open_ns",
                "cursor_next_open_ns",
                "cursor_generation",
                "available",
                "age_ns",
                "retained_from_ns",
                "retained_through_ns",
                "backfill_requested_open_ns",
                "backfill_completed_open_ns",
                "resumed_from_open_ns",
            },
            "stream readiness evidence",
        )
        previous = raw["cursor_previous_next_open_ns"]
        resumed = raw["resumed_from_open_ns"]
        if previous is not None:
            previous = _nonnegative_int(previous, "cursor_previous_next_open_ns")
        if resumed is not None:
            resumed = _nonnegative_int(resumed, "resumed_from_open_ns")
        return cls(
            stream_id=_text(raw["stream_id"], "stream_id"),
            observed_open_ns=_int_tuple(
                raw["observed_open_ns"], "observed_open_ns", unique=False
            ),
            warmup_observations=_positive_int(
                raw["warmup_observations"], "warmup_observations"
            ),
            settled_through_ns=_nonnegative_int(
                raw["settled_through_ns"], "settled_through_ns"
            ),
            cursor_previous_next_open_ns=previous,
            cursor_next_open_ns=_nonnegative_int(
                raw["cursor_next_open_ns"], "cursor_next_open_ns"
            ),
            cursor_generation=_positive_int(
                raw["cursor_generation"], "cursor_generation"
            ),
            available=_boolean(raw["available"], "available"),
            age_ns=_nonnegative_int(raw["age_ns"], "age_ns"),
            retained_from_ns=_nonnegative_int(
                raw["retained_from_ns"], "retained_from_ns"
            ),
            retained_through_ns=_nonnegative_int(
                raw["retained_through_ns"], "retained_through_ns"
            ),
            backfill_requested_open_ns=_int_tuple(
                raw["backfill_requested_open_ns"],
                "backfill_requested_open_ns",
                unique=True,
            ),
            backfill_completed_open_ns=_int_tuple(
                raw["backfill_completed_open_ns"],
                "backfill_completed_open_ns",
                unique=True,
            ),
            resumed_from_open_ns=resumed,
        )


@dataclass(frozen=True)
class DataReadinessEvidence:
    schema_version: str
    fixture_id: str
    data_requirements_id: str
    source_binding_id: str
    provider_adapter_id: str
    provider_capability_id: str
    instrument_set_id: str
    catalog_id: str
    dependency_ids: tuple[str, ...]
    subscriptions: tuple[SubscriptionEvidence, ...]
    streams: tuple[StreamReadinessEvidence, ...]
    catalog_sha256: str
    metadata_sha256: str
    acquisition_state: str
    checkpoint_generation: int
    storage_available: bool
    storage_free_bytes: int

    def __post_init__(self) -> None:
        if self.schema_version != READINESS_SCHEMA_VERSION:
            raise ValueError("invalid data-readiness schema_version")
        for value, name in (
            (self.fixture_id, "fixture_id"),
            (self.data_requirements_id, "data_requirements_id"),
            (self.source_binding_id, "source_binding_id"),
            (self.provider_adapter_id, "provider_adapter_id"),
            (self.provider_capability_id, "provider_capability_id"),
            (self.instrument_set_id, "instrument_set_id"),
            (self.catalog_id, "catalog_id"),
        ):
            _text(value, name)
        if type(self.dependency_ids) is not tuple:
            raise TypeError("dependency_ids must be an exact tuple")
        _string_tuple(self.dependency_ids, "dependency_ids")
        if type(self.subscriptions) is not tuple or any(
            type(item) is not SubscriptionEvidence for item in self.subscriptions
        ):
            raise TypeError("subscriptions must contain exact evidence values")
        if type(self.streams) is not tuple or any(
            type(item) is not StreamReadinessEvidence for item in self.streams
        ):
            raise TypeError("streams must contain exact evidence values")
        for values, name in (
            (
                tuple(item.subscription_id for item in self.subscriptions),
                "subscription evidence IDs",
            ),
            (tuple(item.stream_id for item in self.streams), "stream evidence IDs"),
        ):
            if len(set(values)) != len(values):
                raise ValueError(f"{name} must not contain duplicates")
        _require_material_digest(self.catalog_sha256, "catalog_sha256")
        _require_material_digest(self.metadata_sha256, "metadata_sha256")
        if self.acquisition_state not in {"complete", "resumed", "interrupted"}:
            raise ValueError("unsupported acquisition_state")
        _positive_int(self.checkpoint_generation, "checkpoint_generation")
        _boolean(self.storage_available, "storage_available")
        _nonnegative_int(self.storage_free_bytes, "storage_free_bytes")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "fixture_id": self.fixture_id,
            "data_requirements_id": self.data_requirements_id,
            "source_binding_id": self.source_binding_id,
            "provider_adapter_id": self.provider_adapter_id,
            "provider_capability_id": self.provider_capability_id,
            "instrument_set_id": self.instrument_set_id,
            "catalog_id": self.catalog_id,
            "dependency_ids": list(self.dependency_ids),
            "subscriptions": [item.to_dict() for item in self.subscriptions],
            "streams": [item.to_dict() for item in self.streams],
            "catalog_sha256": self.catalog_sha256,
            "metadata_sha256": self.metadata_sha256,
            "acquisition_state": self.acquisition_state,
            "checkpoint_generation": self.checkpoint_generation,
            "storage_available": self.storage_available,
            "storage_free_bytes": self.storage_free_bytes,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> DataReadinessEvidence:
        raw = _require_exact_fields(
            raw,
            {
                "schema_version",
                "fixture_id",
                "data_requirements_id",
                "source_binding_id",
                "provider_adapter_id",
                "provider_capability_id",
                "instrument_set_id",
                "catalog_id",
                "dependency_ids",
                "subscriptions",
                "streams",
                "catalog_sha256",
                "metadata_sha256",
                "acquisition_state",
                "checkpoint_generation",
                "storage_available",
                "storage_free_bytes",
            },
            "data-readiness evidence",
        )
        subscriptions = tuple(
            SubscriptionEvidence.from_dict(item)
            for item in _mapping_tuple(raw["subscriptions"], "subscriptions")
        )
        streams = tuple(
            StreamReadinessEvidence.from_dict(item)
            for item in _mapping_tuple(raw["streams"], "streams")
        )
        return cls(
            schema_version=_text(raw["schema_version"], "schema_version"),
            fixture_id=_text(raw["fixture_id"], "fixture_id"),
            data_requirements_id=_text(
                raw["data_requirements_id"], "data_requirements_id"
            ),
            source_binding_id=_text(raw["source_binding_id"], "source_binding_id"),
            provider_adapter_id=_text(
                raw["provider_adapter_id"], "provider_adapter_id"
            ),
            provider_capability_id=_text(
                raw["provider_capability_id"], "provider_capability_id"
            ),
            instrument_set_id=_text(raw["instrument_set_id"], "instrument_set_id"),
            catalog_id=_text(raw["catalog_id"], "catalog_id"),
            dependency_ids=_string_tuple(raw["dependency_ids"], "dependency_ids"),
            subscriptions=subscriptions,
            streams=streams,
            catalog_sha256=_sha256(raw["catalog_sha256"], "catalog_sha256"),
            metadata_sha256=_sha256(raw["metadata_sha256"], "metadata_sha256"),
            acquisition_state=_text(raw["acquisition_state"], "acquisition_state"),
            checkpoint_generation=_positive_int(
                raw["checkpoint_generation"], "checkpoint_generation"
            ),
            storage_available=_boolean(raw["storage_available"], "storage_available"),
            storage_free_bytes=_nonnegative_int(
                raw["storage_free_bytes"], "storage_free_bytes"
            ),
        )


@dataclass(frozen=True)
class DataReadinessReceipt:
    schema_version: str
    fixture_id: str
    status: ReadinessStatus
    activation_allowed: bool
    reasons: tuple[str, ...]
    decision_fingerprint: str
    evidence_sha256: str
    checkpoint_generation: int

    def __post_init__(self) -> None:
        if self.schema_version != READINESS_SCHEMA_VERSION:
            raise ValueError("invalid data-readiness schema_version")
        _text(self.fixture_id, "fixture_id")
        if type(self.status) is not ReadinessStatus:
            raise TypeError("status must be an exact ReadinessStatus")
        _boolean(self.activation_allowed, "activation_allowed")
        if type(self.reasons) is not tuple or any(
            type(reason) is not str for reason in self.reasons
        ):
            raise TypeError("reasons must be an exact tuple of strings")
        if len(set(self.reasons)) != len(self.reasons):
            raise ValueError("reasons must not contain duplicates")
        _sha256(self.decision_fingerprint, "decision_fingerprint")
        _sha256(self.evidence_sha256, "evidence_sha256")
        _positive_int(self.checkpoint_generation, "checkpoint_generation")
        if self.status is ReadinessStatus.READY and self.reasons:
            raise ValueError("READY cannot carry blocking reasons")
        if self.status is ReadinessStatus.BLOCKED and self.activation_allowed:
            raise ValueError("BLOCKED cannot allow activation")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "fixture_id": self.fixture_id,
            "status": self.status.value,
            "activation_allowed": self.activation_allowed,
            "reasons": list(self.reasons),
            "decision_fingerprint": self.decision_fingerprint,
            "evidence_sha256": self.evidence_sha256,
            "checkpoint_generation": self.checkpoint_generation,
        }


def _add_reason(reasons: list[str], reason: ReadinessReason) -> None:
    if reason.value not in reasons:
        reasons.append(reason.value)


def _check_stream(
    request: DataReadinessRequest,
    evidence: DataReadinessEvidence,
    requirement: StreamReadinessRequirement,
    observed: StreamReadinessEvidence,
    reasons: list[str],
) -> None:
    if observed.warmup_observations < requirement.warmup_observations:
        _add_reason(reasons, ReadinessReason.WARMUP_INSUFFICIENT)
    if observed.settled_through_ns < request.window_end_exclusive_ns:
        _add_reason(reasons, ReadinessReason.FINALITY_UNPROVEN)
    if observed.cursor_previous_next_open_ns is not None and (
        observed.cursor_next_open_ns < observed.cursor_previous_next_open_ns
    ):
        _add_reason(reasons, ReadinessReason.CURSOR_REGRESSION)
    if observed.cursor_next_open_ns != request.window_end_exclusive_ns:
        _add_reason(reasons, ReadinessReason.CURSOR_INCOMPLETE)
    if observed.cursor_generation != evidence.checkpoint_generation:
        _add_reason(reasons, ReadinessReason.CURSOR_GENERATION_MISMATCH)
    if not observed.available:
        _add_reason(reasons, ReadinessReason.DATA_UNAVAILABLE)
    elif observed.age_ns > requirement.max_staleness_ns:
        _add_reason(reasons, ReadinessReason.DATA_STALE)
    if (
        observed.retained_from_ns > request.retention_start_ns
        or observed.retained_through_ns < request.retention_end_ns
    ):
        _add_reason(reasons, ReadinessReason.RETENTION_INSUFFICIENT)

    # Only the supplied history contributes to memory usage.
    start, end = request.window_start_ns, request.window_end_exclusive_ns
    expected_count = (end - start) // requirement.duration_ns
    actual_opens = observed.observed_open_ns
    valid_opens = {
        opening for opening in actual_opens
        if start <= opening < end and opening % requirement.duration_ns == 0
    }
    if any(left >= right for left, right in pairwise(actual_opens)):
        _add_reason(reasons, ReadinessReason.COVERAGE_ORDER_INVALID)
    if len(actual_opens) != expected_count or len(valid_opens) != expected_count:
        _add_reason(reasons, ReadinessReason.COVERAGE_INCOMPLETE)
    elif observed.warmup_observations > len(valid_opens):
        _add_reason(reasons, ReadinessReason.WARMUP_INSUFFICIENT)
    requested_backfill = set(observed.backfill_requested_open_ns)
    completed_backfill = set(observed.backfill_completed_open_ns)
    if requested_backfill != completed_backfill or not completed_backfill <= valid_opens:
        _add_reason(reasons, ReadinessReason.BACKFILL_INCOMPLETE)

    if request.finality_policy != FINALITY_POLICY:
        _add_reason(reasons, ReadinessReason.FINALITY_UNPROVEN)
    previous = observed.cursor_previous_next_open_ns
    resumed = observed.resumed_from_open_ns
    if evidence.acquisition_state == "resumed":
        if resumed not in valid_opens or previous != resumed:
            _add_reason(reasons, ReadinessReason.RESTART_UNPROVEN)
    elif resumed is not None:
        _add_reason(reasons, ReadinessReason.RESTART_UNPROVEN)
    elif previous is not None and previous < end and previous not in valid_opens:
        _add_reason(reasons, ReadinessReason.RESTART_UNPROVEN)


def evaluate_data_readiness(
    request: DataReadinessRequest,
    evidence: DataReadinessEvidence,
    *,
    subscription_bindings: dict[str, str] | None = None,
) -> DataReadinessReceipt:
    """Evaluate offline evidence; multiple streams need independent ID bindings."""

    if type(request) is not DataReadinessRequest:
        raise TypeError("request must be an exact DataReadinessRequest")
    if type(evidence) is not DataReadinessEvidence:
        raise TypeError("evidence must be an exact DataReadinessEvidence")
    request = DataReadinessRequest.from_dict(request.to_dict())
    evidence = DataReadinessEvidence.from_dict(evidence.to_dict())
    reasons: list[str] = []

    identity_fields = (
        "schema_version",
        "fixture_id",
        "data_requirements_id",
        "source_binding_id",
        "provider_adapter_id",
        "provider_capability_id",
        "instrument_set_id",
        "catalog_id",
    )
    if any(
        getattr(request, field) != getattr(evidence, field) for field in identity_fields
    ):
        _add_reason(reasons, ReadinessReason.IDENTITY_MISMATCH)
    if set(request.dependency_ids) != set(evidence.dependency_ids):
        _add_reason(reasons, ReadinessReason.DEPENDENCY_MANIFEST_MISMATCH)
    expected_stream_ids = {item.stream_id for item in request.streams}
    expected_subscriptions = set(request.subscription_ids)
    observed_bindings = {
        item.subscription_id: item.stream_id for item in evidence.subscriptions
    }
    bindings = None
    if type(subscription_bindings) is dict and all(
        type(key) is str and type(value) is str
        for key, value in subscription_bindings.items()
    ):
        bindings = subscription_bindings.copy()
    if (
        observed_bindings.keys() != expected_subscriptions
        or set(observed_bindings.values()) != expected_stream_ids
        or (
            (len(expected_stream_ids) > 1 or subscription_bindings is not None)
            and bindings != observed_bindings
        )
    ):
        _add_reason(reasons, ReadinessReason.SUBSCRIPTION_MISMATCH)
    evidence_streams = {item.stream_id: item for item in evidence.streams}
    if set(evidence_streams) != expected_stream_ids:
        _add_reason(reasons, ReadinessReason.STREAM_MANIFEST_MISMATCH)
    for subscription in evidence.subscriptions:
        if subscription.subscription_id in expected_subscriptions and not subscription.active:
            _add_reason(reasons, ReadinessReason.SUBSCRIPTION_INACTIVE)
    if evidence.acquisition_state == "interrupted":
        _add_reason(reasons, ReadinessReason.ACQUISITION_INTERRUPTED)
    if evidence.acquisition_state == "resumed" and evidence.checkpoint_generation <= 1:
        _add_reason(reasons, ReadinessReason.RESTART_UNPROVEN)
    if (
        evidence.catalog_sha256 != request.expected_catalog_sha256
        or evidence.metadata_sha256 != request.expected_metadata_sha256
    ):
        _add_reason(reasons, ReadinessReason.INTEGRITY_MISMATCH)
    if not evidence.storage_available:
        _add_reason(reasons, ReadinessReason.STORAGE_UNAVAILABLE)
    elif evidence.storage_free_bytes < request.minimum_free_bytes:
        _add_reason(reasons, ReadinessReason.STORAGE_INSUFFICIENT)

    for requirement in request.streams:
        observed = evidence_streams.get(requirement.stream_id)
        if observed is not None:
            _check_stream(request, evidence, requirement, observed, reasons)

    status = ReadinessStatus.READY if not reasons else ReadinessStatus.BLOCKED
    activation_allowed = status is ReadinessStatus.READY
    decision_payload = {
        "request": request.to_dict(),
        "status": status.value,
        "activation_allowed": activation_allowed,
        "reasons": reasons,
    }
    if len(expected_stream_ids) > 1:
        decision_payload["subscription_bindings"] = bindings
    return DataReadinessReceipt(
        schema_version=READINESS_SCHEMA_VERSION,
        fixture_id=request.fixture_id,
        status=status,
        activation_allowed=activation_allowed,
        reasons=tuple(reasons),
        decision_fingerprint=_canonical_sha256(decision_payload),
        evidence_sha256=_canonical_sha256(evidence.to_dict()),
        checkpoint_generation=evidence.checkpoint_generation,
    )


__all__ = [
    "DataReadinessEvidence",
    "DataReadinessReceipt",
    "DataReadinessRequest",
    "FINALITY_POLICY",
    "READINESS_SCHEMA_VERSION",
    "ReadinessReason",
    "ReadinessStatus",
    "StreamReadinessEvidence",
    "StreamReadinessRequirement",
    "SubscriptionEvidence",
    "evaluate_data_readiness",
]
