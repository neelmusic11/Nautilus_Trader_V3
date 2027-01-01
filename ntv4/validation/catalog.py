"""Provider-neutral construction and verification of a native data catalog."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import partial
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import stat
from tempfile import TemporaryDirectory
from threading import RLock
from typing import Protocol, cast
from weakref import ReferenceType, ref

import pandas as pd

import nautilus_trader
from nautilus_trader.model.data import Bar, BarSpecification, BarType
from nautilus_trader.model.enums import AggregationSource, BarAggregation, PriceType
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.persistence.catalog import ParquetDataCatalog
from nautilus_trader.persistence.wranglers import BarDataWrangler

from .canonical import (
    canonical_json_bytes,
    load_json_strict,
    normalize_decimal_string,
    require_sha256,
    require_u64_string,
    validate_json_count,
)
from .contracts import (
    DataRequirements,
    StrategyExtensionPayload,
    StreamKind,
    StreamRequirement,
)
from .coverage import DiskPreflightResult, DiskPreflightStatus
from .dataset import (
    DatasetContentIdentity,
    build_dataset_content,
    hash_normalized_series,
)
from .normalization import (
    NORMALIZED_BAR_SCHEMA_VERSION,
    BarProvenance,
    NormalizedBar,
    NormalizedBarRecord,
)
from .publication import CatalogVerification, VerifiedCatalogSeries
from .registry import (
    FactoryRegistration,
    ReviewedRegistry,
    SourceLock,
    validate_registry_id,
)


INSTRUMENT_SET_SCHEMA_VERSION = "nt-v4-validation-instrument-set/v1"
INSTRUMENT_MAP_SCHEMA_VERSION = "nt-v4-validation-instrument-map/v1"
CATALOG_MANIFEST_SCHEMA_VERSION = "nt-v4-validation-native-catalog/v1"
CATALOG_VERIFIER_ID = "native_catalog_verifier/v1"
PINNED_NAUTILUS_VERSION = "1.224.0"

_INSTRUMENT_SET_FIELDS = {
    "schema_version",
    "data_requirements_id",
    "provider_adapter_id",
    "provider_payload_schema_version",
    "provider_payload_sha256",
    "provider_payload",
    "strategy_adapter_id",
    "strategy_payload_schema_version",
    "strategy_payload_sha256",
    "strategy_payload",
}
_SERIES_FIELDS = {
    "instrument_key",
    "instrument_id",
    "venue",
    "market_type",
    "bar_interval_ns",
    "bar_type",
    "row_count",
    "first_source_open_ns",
    "last_source_open_ns",
    "first_ts_event_ns",
    "last_ts_event_ns",
    "row_stream_sha256",
}
_INSTRUMENT_MAP_FIELDS = {
    "schema_version",
    "instrument_set_id",
    "instruments",
}
_INSTRUMENT_BINDING_FIELDS = {
    "instrument_key",
    "instrument_id",
    "instrument_type",
    "venue",
    "native_instrument_sha256",
}


class CatalogWriter(Protocol):
    def write_catalog(self, relative_path: str, body: bytes) -> None: ...


class CatalogReader(Protocol):
    def paths(self) -> tuple[str, ...]: ...

    def read_bytes(self, relative_path: str) -> bytes: ...

    def iter_chunks(
        self,
        relative_path: str,
        *,
        chunk_size: int = 64 * 1024,
    ) -> Iterable[bytes]: ...


class _PayloadValidator(Protocol):
    schema_version: str

    def validate(
        self,
        payload: object,
        *,
        requirements: DataRequirements,
        instruments: tuple[InstrumentEnvelope, ...],
    ) -> None: ...


def _exact_object(
    value: object,
    fields: set[str],
    field_name: str,
) -> dict[str, object]:
    if type(value) is not dict:
        raise TypeError(f"{field_name} must be an exact object")
    actual = set(value)
    if actual != fields:
        raise ValueError(
            f"{field_name} field shape mismatch; "
            f"unknown={sorted(actual - fields)}, missing={sorted(fields - actual)}"
        )
    return value


def _text(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty exact string")
    return value


def _json_snapshot(value: object, field_name: str) -> object:
    try:
        body = canonical_json_bytes(value)
        return load_json_strict(body)
    except (TypeError, ValueError) as exc:
        raise type(exc)(f"{field_name}: {exc}") from exc


def _literal_id(schema_version: str, document: object) -> str:
    return hashlib.sha256(
        schema_version.encode("ascii") + b"\0" + canonical_json_bytes(document)
    ).hexdigest()


def _payload_sha256(payload: object) -> str:
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _snapshot_requirements(requirements: DataRequirements) -> DataRequirements:
    if type(requirements) is not DataRequirements:
        raise TypeError("requirements must be an exact DataRequirements")
    return DataRequirements.from_dict(requirements.to_dict())


_WorkAuthority = tuple[str, str, str, str, str, str, int]


def _require_pinned_nautilus() -> None:
    if nautilus_trader.__version__ != PINNED_NAUTILUS_VERSION:
        raise RuntimeError("native catalog library version is not pinned")


def _filesystem_free_bytes(directory_descriptor: int) -> int:
    measured = os.fstatvfs(directory_descriptor)
    return measured.f_bavail * measured.f_frsize


def _snapshot_disk_preflight(
    disk_preflight: DiskPreflightResult,
) -> DiskPreflightResult:
    if not isinstance(disk_preflight, DiskPreflightResult):
        raise TypeError("disk_preflight must be a Task 4 DiskPreflightResult")
    snapshot = DiskPreflightResult(
        schema_version=disk_preflight.schema_version,
        artifact_count=disk_preflight.artifact_count,
        remote_source_bytes=disk_preflight.remote_source_bytes,
        expanded_working_bytes=disk_preflight.expanded_working_bytes,
        catalog_bytes=disk_preflight.catalog_bytes,
        receipt_and_inventory_bytes=disk_preflight.receipt_and_inventory_bytes,
        staging_overhead_bytes=disk_preflight.staging_overhead_bytes,
        final_overhead_bytes=disk_preflight.final_overhead_bytes,
        staging_bytes=disk_preflight.staging_bytes,
        final_generation_bytes=disk_preflight.final_generation_bytes,
        simultaneous_peak_bytes=disk_preflight.simultaneous_peak_bytes,
        current_free_bytes=disk_preflight.current_free_bytes,
        minimum_free_after_bytes=disk_preflight.minimum_free_after_bytes,
        projected_free_after_bytes=disk_preflight.projected_free_after_bytes,
        status=disk_preflight.status,
    )
    if snapshot.status is not DiskPreflightStatus.PASS:
        raise RuntimeError("catalog work requires a passing Task 4 disk preflight")
    return snapshot


def _snapshot_work_authority(
    working_root: Path,
    disk_preflight: DiskPreflightResult,
) -> _WorkAuthority:
    if not isinstance(working_root, Path):
        raise TypeError("working_root must be a pathlib Path")
    if not working_root.is_absolute():
        raise ValueError("working_root must be an absolute task-owned path")
    if working_root.is_symlink():
        raise ValueError("working_root must not be a symbolic link")
    try:
        root = working_root.resolve(strict=True)
        metadata = root.stat(follow_symlinks=False)
    except OSError as exc:
        raise ValueError(
            "working_root must be an existing task-owned directory"
        ) from exc
    if not stat.S_ISDIR(metadata.st_mode):
        raise ValueError("working_root must be an existing task-owned directory")
    try:
        directory_descriptor = os.open(
            root,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
    except OSError as exc:
        raise ValueError(
            "working_root must be an existing task-owned directory"
        ) from exc
    try:
        held_metadata = os.fstat(directory_descriptor)
        if (
            not stat.S_ISDIR(held_metadata.st_mode)
            or held_metadata.st_dev != metadata.st_dev
            or held_metadata.st_ino != metadata.st_ino
        ):
            raise RuntimeError("catalog working-root authority changed")
        preflight = _snapshot_disk_preflight(disk_preflight)
        authority: _WorkAuthority = (
            str(root),
            str(held_metadata.st_dev),
            str(held_metadata.st_ino),
            str(preflight.simultaneous_peak_bytes),
            str(preflight.minimum_free_after_bytes),
            hashlib.sha256(canonical_json_bytes(preflight.to_dict())).hexdigest(),
            directory_descriptor,
        )
        _require_working_capacity(authority)
        return authority
    except BaseException:
        os.close(directory_descriptor)
        raise


def _require_working_capacity(authority: _WorkAuthority) -> None:
    if type(authority) is not tuple or len(authority) != 7:
        raise ValueError("catalog working-root authority is invalid")
    (
        root_text,
        device,
        inode,
        peak,
        floor,
        preflight_sha256,
        directory_descriptor,
    ) = authority
    _text(root_text, "working_root")
    require_sha256(preflight_sha256, field_name="disk preflight sha256")
    if type(directory_descriptor) is not int or directory_descriptor < 0:
        raise ValueError("catalog working-root descriptor is invalid")
    try:
        metadata = os.fstat(directory_descriptor)
    except OSError as exc:
        raise RuntimeError("catalog working root is unavailable") from exc
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or str(metadata.st_dev) != device
        or str(metadata.st_ino) != inode
    ):
        raise RuntimeError("catalog working-root authority changed")
    try:
        required = int(peak) + int(floor)
    except ValueError as exc:
        raise ValueError("catalog disk-preflight authority is invalid") from exc
    free = _filesystem_free_bytes(directory_descriptor)
    if type(free) is not int or free < 0:
        raise TypeError("catalog working filesystem free bytes must be nonnegative")
    if free < required:
        raise RuntimeError(
            "catalog working filesystem cannot preserve the disk-preflight floor"
        )


def _work_capability_path(authority: _WorkAuthority) -> Path:
    _require_working_capacity(authority)
    return Path("/proc/self/fd") / str(authority[6])


def _close_work_authority(authority: _WorkAuthority) -> None:
    if type(authority) is not tuple or len(authority) != 7:
        return
    directory_descriptor = authority[6]
    if type(directory_descriptor) is not int or directory_descriptor < 0:
        return
    try:
        os.close(directory_descriptor)
    except OSError:
        pass


def _snapshot_record(record: NormalizedBarRecord) -> NormalizedBarRecord:
    if type(record) is not NormalizedBarRecord:
        raise TypeError("catalog records must be exact NormalizedBarRecord values")
    bar = record.bar
    provenance = record.provenance
    return NormalizedBarRecord(
        bar=NormalizedBar(**bar.to_dict()),
        provenance=BarProvenance(
            source_close_inclusive_ns=provenance.source_close_inclusive_ns,
            source_unit_ns=provenance.source_unit_ns,
            source_artifact_id=provenance.source_artifact_id,
            source_row_number=provenance.source_row_number,
        ),
    )


def _encode_native_instrument(instrument: Instrument) -> bytes:
    instrument_type = type(instrument)
    serializer = getattr(instrument_type, "to_dict", None)
    if not callable(serializer):
        raise TypeError("native instrument type must implement to_dict")
    values = serializer(instrument)
    if type(values) is not dict:
        raise TypeError("native instrument to_dict must return an exact object")
    try:
        return json.dumps(
            values,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise type(exc)(f"native instrument snapshot is not JSON-safe: {exc}") from exc


def _restore_native_instrument(
    instrument_type: type[Instrument],
    body: bytes,
) -> Instrument:
    values = json.loads(body)
    if type(values) is not dict:
        raise AssertionError("native instrument snapshot changed shape")
    constructor = getattr(instrument_type, "from_dict", None)
    if not callable(constructor):
        raise TypeError("native instrument type must implement from_dict")
    instrument = constructor(values)
    if type(instrument) is not instrument_type or not isinstance(
        instrument,
        Instrument,
    ):
        raise TypeError("native instrument snapshot changed exact type")
    if _encode_native_instrument(instrument) != body:
        raise ValueError("native instrument snapshot is not round-trip stable")
    return instrument


def _sanitize_native_instrument(instrument: Instrument) -> Instrument:
    """Remove mutable, provider-unbound native metadata before authority use."""

    instrument_type = type(instrument)
    values = json.loads(_encode_native_instrument(instrument))
    if type(values) is not dict:
        raise AssertionError("native instrument snapshot changed shape")
    if "info" in values:
        values["info"] = None
    try:
        body = json.dumps(
            values,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise type(exc)(f"native instrument snapshot is not JSON-safe: {exc}") from exc
    return _restore_native_instrument(instrument_type, body)


@dataclass(frozen=True, init=False)
class InstrumentEnvelope:
    instrument_key: str
    _instrument_type: type[Instrument] = field(repr=False)
    _instrument_bytes: bytes = field(repr=False)

    def __init__(self, instrument_key: str, instrument: Instrument) -> None:
        _text(instrument_key, "instrument_key")
        if not isinstance(instrument, Instrument):
            raise TypeError("instrument must be a native Instrument")
        body = _encode_native_instrument(instrument)
        restored = _restore_native_instrument(type(instrument), body)
        _text(restored.id.value, "instrument.id")
        object.__setattr__(self, "instrument_key", instrument_key)
        object.__setattr__(self, "_instrument_type", type(instrument))
        object.__setattr__(self, "_instrument_bytes", body)

    @property
    def instrument(self) -> Instrument:
        return _restore_native_instrument(
            self._instrument_type,
            self._instrument_bytes,
        )


@dataclass(frozen=True, init=False)
class InstrumentSetIdentity:
    _document_bytes: bytes
    instrument_set_id: str
    instruments: tuple[InstrumentEnvelope, ...]

    def __init__(
        self,
        *,
        _document_bytes: bytes,
        instrument_set_id: str,
        instruments: tuple[InstrumentEnvelope, ...],
    ) -> None:
        if type(_document_bytes) is not bytes:
            raise TypeError("instrument-set document must be exact bytes")
        require_sha256(instrument_set_id, field_name="instrument_set_id")
        snapshots = _snapshot_instrument_envelopes(instruments)
        parsed = load_json_strict(_document_bytes)
        if canonical_json_bytes(parsed) != _document_bytes:
            raise ValueError("instrument-set document is not canonical JSON")
        _validate_instrument_set_document(parsed)
        if instrument_set_id != _literal_id(INSTRUMENT_SET_SCHEMA_VERSION, parsed):
            raise ValueError("instrument_set_id mismatch")
        object.__setattr__(self, "_document_bytes", _document_bytes)
        object.__setattr__(self, "instrument_set_id", instrument_set_id)
        object.__setattr__(self, "instruments", snapshots)

    @property
    def document(self) -> dict[str, object]:
        parsed = load_json_strict(self._document_bytes)
        if type(parsed) is not dict:
            raise AssertionError("validated instrument set changed type")
        return parsed

    @property
    def canonical_bytes(self) -> bytes:
        return self._document_bytes


def _raise_instrument_envelope_type() -> InstrumentEnvelope:
    raise TypeError("instrument-set entries must be exact InstrumentEnvelope values")


def _snapshot_instrument_envelopes(
    instruments: tuple[InstrumentEnvelope, ...],
    *,
    sanitize_native_info: bool = False,
) -> tuple[InstrumentEnvelope, ...]:
    if type(instruments) is not tuple or not instruments:
        raise ValueError("instrument set requires an exact nonempty tuple")
    snapshots: list[InstrumentEnvelope] = []
    for item in instruments:
        if type(item) is not InstrumentEnvelope:
            _raise_instrument_envelope_type()
        instrument = item.instrument
        if sanitize_native_info:
            instrument = _sanitize_native_instrument(instrument)
        snapshots.append(InstrumentEnvelope(item.instrument_key, instrument))
    return tuple(snapshots)


def _require_instrument_venues(
    instruments: tuple[InstrumentEnvelope, ...],
    requirements: DataRequirements,
) -> None:
    for envelope in instruments:
        venue = _text(envelope.instrument.id.venue.value, "instrument.id.venue")
        if venue != requirements.venue:
            raise ValueError("native instrument venue differs from requirements")


def _validate_instrument_set_document(value: object) -> dict[str, object]:
    document = _exact_object(value, _INSTRUMENT_SET_FIELDS, "instrument set")
    if document["schema_version"] != INSTRUMENT_SET_SCHEMA_VERSION:
        raise ValueError("invalid instrument-set schema_version")
    require_sha256(
        document["data_requirements_id"],
        field_name="data_requirements_id",
    )
    validate_registry_id(_text(document["provider_adapter_id"], "provider_adapter_id"))
    validate_registry_id(_text(document["strategy_adapter_id"], "strategy_adapter_id"))
    validate_registry_id(
        _text(
            document["provider_payload_schema_version"],
            "provider_payload_schema_version",
        )
    )
    validate_registry_id(
        _text(
            document["strategy_payload_schema_version"],
            "strategy_payload_schema_version",
        )
    )
    provider_payload = document["provider_payload"]
    strategy_payload = document["strategy_payload"]
    if type(provider_payload) is not dict or type(strategy_payload) is not dict:
        raise TypeError("instrument-set payloads must be exact objects")
    provider_hash = _text(
        document["provider_payload_sha256"],
        "provider_payload_sha256",
    )
    require_sha256(provider_hash, field_name="provider_payload_sha256")
    if provider_hash != _payload_sha256(provider_payload):
        raise ValueError("provider payload hash mismatch")
    strategy_hash = _text(
        document["strategy_payload_sha256"],
        "strategy_payload_sha256",
    )
    require_sha256(strategy_hash, field_name="strategy_payload_sha256")
    StrategyExtensionPayload(
        schema_version=document["strategy_payload_schema_version"],
        payload_sha256=strategy_hash,
        payload=strategy_payload,
    )
    return document


def _validator_from_registry(
    registry: ReviewedRegistry[object],
    schema_version: str,
    field_name: str,
    expected_source_lock: SourceLock,
) -> _PayloadValidator:
    if type(registry) is not ReviewedRegistry:
        raise TypeError(f"{field_name} must be an exact ReviewedRegistry")
    validate_registry_id(schema_version)
    validator = registry.create(
        schema_version,
        expected_source_lock=expected_source_lock,
    )
    if getattr(validator, "schema_version", None) != schema_version:
        raise ValueError(f"{field_name} schema identity mismatch")
    if not callable(getattr(validator, "validate", None)):
        raise TypeError(f"{field_name} entry must implement validate")
    return cast(_PayloadValidator, validator)


@dataclass(frozen=True)
class _SchemaAuthority:
    registry_id: str
    source_lock: SourceLock
    factory: Callable[[], object] = field(repr=False)

    def __post_init__(self) -> None:
        validate_registry_id(self.registry_id)
        if type(self.source_lock) is not SourceLock:
            raise TypeError("schema source lock must be an exact SourceLock")
        object.__setattr__(
            self,
            "source_lock",
            SourceLock(
                source_id=self.source_lock.source_id,
                source_sha256=self.source_lock.source_sha256,
            ),
        )
        if not callable(self.factory):
            raise TypeError("schema authority factory must be callable")

    def reconstruct_registry(self) -> ReviewedRegistry[object]:
        return ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id=self.registry_id,
                    source_lock=SourceLock(
                        source_id=self.source_lock.source_id,
                        source_sha256=self.source_lock.source_sha256,
                    ),
                    factory=self.factory,
                ),
            )
        )


def _snapshot_schema_authority(
    registry: ReviewedRegistry[object],
    registry_id: str,
    expected_source_lock: SourceLock,
    field_name: str,
) -> _SchemaAuthority:
    if type(registry) is not ReviewedRegistry:
        raise TypeError(f"{field_name} must be an exact ReviewedRegistry")
    if type(expected_source_lock) is not SourceLock:
        raise TypeError(f"{field_name} source lock must be an exact SourceLock")
    selected_lock = SourceLock(
        source_id=expected_source_lock.source_id,
        source_sha256=expected_source_lock.source_sha256,
    )
    registration = registry.resolve(
        registry_id,
        expected_source_lock=selected_lock,
    )
    authority = _SchemaAuthority(
        registry_id=registration.registry_id,
        source_lock=selected_lock,
        factory=registration.factory,
    )
    _validator_from_registry(
        authority.reconstruct_registry(),
        registry_id,
        field_name,
        authority.source_lock,
    )
    return authority


def _instrument_authority_fingerprint(
    instruments: tuple[InstrumentEnvelope, ...],
) -> tuple[tuple[str, type[Instrument], bytes], ...]:
    return tuple(
        (item.instrument_key, item._instrument_type, item._instrument_bytes)
        for item in instruments
    )


def _validate_registered_payload_authority(
    *,
    requirements: DataRequirements,
    instruments: tuple[InstrumentEnvelope, ...],
    provider_payload_schema_version: str,
    provider_payload: object,
    strategy_payload_schema_version: str,
    strategy_payload: object,
    provider_schema_registry: ReviewedRegistry[object],
    provider_schema_source_lock: SourceLock,
    strategy_schema_registry: ReviewedRegistry[object],
    strategy_schema_source_lock: SourceLock,
) -> tuple[dict[str, object], dict[str, object]]:
    provider = _json_snapshot(provider_payload, "provider payload")
    if type(provider) is not dict:
        raise TypeError("provider payload must be an exact object")
    strategy = _json_snapshot(strategy_payload, "strategy payload")
    if type(strategy) is not dict:
        raise TypeError("strategy payload must be an exact object")
    if (
        strategy_payload_schema_version
        != requirements.strategy_extension.schema_version
    ):
        raise ValueError("instrument-set strategy payload schema mismatch")
    expected_strategy = _json_snapshot(
        requirements.strategy_extension.to_dict()["payload"],
        "requirements strategy payload",
    )
    if strategy != expected_strategy:
        raise ValueError("instrument-set strategy payload differs from requirements")

    provider_validator = _validator_from_registry(
        provider_schema_registry,
        provider_payload_schema_version,
        "provider schema registry",
        provider_schema_source_lock,
    )
    strategy_validator = _validator_from_registry(
        strategy_schema_registry,
        strategy_payload_schema_version,
        "strategy schema registry",
        strategy_schema_source_lock,
    )
    provider_before = canonical_json_bytes(provider)
    strategy_before = canonical_json_bytes(strategy)
    instruments_before = _instrument_authority_fingerprint(instruments)
    provider_validator.validate(
        provider,
        requirements=requirements,
        instruments=instruments,
    )
    strategy_validator.validate(
        strategy,
        requirements=requirements,
        instruments=instruments,
    )
    if canonical_json_bytes(provider) != provider_before:
        raise ValueError("provider schema validator mutated its payload")
    if canonical_json_bytes(strategy) != strategy_before:
        raise ValueError("strategy schema validator mutated its payload")
    if _instrument_authority_fingerprint(instruments) != instruments_before:
        raise ValueError("registered schema validator mutated native instruments")
    return provider, strategy


def _revalidate_instrument_set_authority(
    instrument_set: InstrumentSetIdentity,
    *,
    requirements: DataRequirements,
    expected_provider_payload_schema_version: str,
    provider_schema_registry: ReviewedRegistry[object],
    provider_schema_source_lock: SourceLock,
    strategy_schema_registry: ReviewedRegistry[object],
    strategy_schema_source_lock: SourceLock,
) -> InstrumentSetIdentity:
    """Reconstruct and revalidate an untrusted identity for this exact run."""

    selected = _snapshot_requirements(requirements)
    if type(instrument_set) is not InstrumentSetIdentity:
        raise TypeError("instrument_set must be an exact InstrumentSetIdentity")
    snapshots = _snapshot_instrument_envelopes(
        instrument_set.instruments,
        sanitize_native_info=True,
    )
    reconstructed = InstrumentSetIdentity(
        _document_bytes=instrument_set.canonical_bytes,
        instrument_set_id=instrument_set.instrument_set_id,
        instruments=snapshots,
    )
    document = reconstructed.document
    if document["data_requirements_id"] != selected.requirements_id:
        raise ValueError("instrument-set data-requirements identity mismatch")
    if document["provider_adapter_id"] != selected.provider_adapter_id:
        raise ValueError("instrument-set provider identity mismatch")
    if document["strategy_adapter_id"] != selected.strategy_adapter_id:
        raise ValueError("instrument-set strategy identity mismatch")
    if (
        document["provider_payload_schema_version"]
        != expected_provider_payload_schema_version
    ):
        raise ValueError("instrument-set provider payload schema mismatch")
    selector_keys = tuple(item.instrument_key for item in selected.instrument_selectors)
    instrument_keys = tuple(item.instrument_key for item in snapshots)
    if instrument_keys != selector_keys:
        raise ValueError("instrument coverage must exactly match selector order")
    _require_instrument_venues(snapshots, selected)
    instrument_ids = tuple(item.instrument.id.value for item in snapshots)
    if len(instrument_ids) != len(set(instrument_ids)):
        raise ValueError("instrument coverage contains duplicate native identities")
    _validate_registered_payload_authority(
        requirements=selected,
        instruments=snapshots,
        provider_payload_schema_version=_text(
            document["provider_payload_schema_version"],
            "provider_payload_schema_version",
        ),
        provider_payload=document["provider_payload"],
        strategy_payload_schema_version=_text(
            document["strategy_payload_schema_version"],
            "strategy_payload_schema_version",
        ),
        strategy_payload=document["strategy_payload"],
        provider_schema_registry=provider_schema_registry,
        provider_schema_source_lock=provider_schema_source_lock,
        strategy_schema_registry=strategy_schema_registry,
        strategy_schema_source_lock=strategy_schema_source_lock,
    )
    return reconstructed


def build_instrument_set(
    *,
    requirements: DataRequirements,
    instruments: tuple[InstrumentEnvelope, ...] | list[InstrumentEnvelope],
    provider_payload_schema_version: str,
    provider_payload: Mapping[str, object],
    provider_schema_registry: ReviewedRegistry[object],
    provider_schema_source_lock: SourceLock,
    strategy_schema_registry: ReviewedRegistry[object],
    strategy_schema_source_lock: SourceLock,
) -> InstrumentSetIdentity:
    """Validate and bind adapter-resolved instruments and metadata."""

    selected = _snapshot_requirements(requirements)
    provider_authority = _snapshot_schema_authority(
        provider_schema_registry,
        provider_payload_schema_version,
        provider_schema_source_lock,
        "provider schema registry",
    )
    strategy_schema_version = selected.strategy_extension.schema_version
    strategy_authority = _snapshot_schema_authority(
        strategy_schema_registry,
        strategy_schema_version,
        strategy_schema_source_lock,
        "strategy schema registry",
    )
    if type(instruments) not in (tuple, list):
        raise TypeError("instruments must be an exact tuple or list")
    snapshots = tuple(
        InstrumentEnvelope(item.instrument_key, item.instrument)
        if type(item) is InstrumentEnvelope
        else _raise_instrument_envelope_type()
        for item in instruments
    )
    _require_instrument_venues(snapshots, selected)
    selector_keys = tuple(item.instrument_key for item in selected.instrument_selectors)
    instrument_keys = tuple(item.instrument_key for item in snapshots)
    if instrument_keys != selector_keys:
        raise ValueError("instrument coverage must exactly match selector order")
    instrument_ids = tuple(item.instrument.id.value for item in snapshots)
    if len(instrument_ids) != len(set(instrument_ids)):
        raise ValueError("instrument coverage contains duplicate native identities")

    provider, strategy = _validate_registered_payload_authority(
        requirements=selected,
        instruments=snapshots,
        provider_payload_schema_version=provider_payload_schema_version,
        provider_payload=provider_payload,
        strategy_payload_schema_version=strategy_schema_version,
        strategy_payload=selected.strategy_extension.to_dict()["payload"],
        provider_schema_registry=provider_authority.reconstruct_registry(),
        provider_schema_source_lock=provider_authority.source_lock,
        strategy_schema_registry=strategy_authority.reconstruct_registry(),
        strategy_schema_source_lock=strategy_authority.source_lock,
    )

    document: dict[str, object] = {
        "schema_version": INSTRUMENT_SET_SCHEMA_VERSION,
        "data_requirements_id": selected.requirements_id,
        "provider_adapter_id": selected.provider_adapter_id,
        "provider_payload_schema_version": provider_payload_schema_version,
        "provider_payload_sha256": _payload_sha256(provider),
        "provider_payload": provider,
        "strategy_adapter_id": selected.strategy_adapter_id,
        "strategy_payload_schema_version": strategy_schema_version,
        "strategy_payload_sha256": selected.strategy_extension.payload_sha256,
        "strategy_payload": strategy,
    }
    body = canonical_json_bytes(document)
    return InstrumentSetIdentity(
        _document_bytes=body,
        instrument_set_id=_literal_id(INSTRUMENT_SET_SCHEMA_VERSION, document),
        instruments=snapshots,
    )


_TIME_UNITS: tuple[tuple[int, BarAggregation], ...] = (
    (7 * 24 * 60 * 60 * 1_000_000_000, BarAggregation.WEEK),
    (24 * 60 * 60 * 1_000_000_000, BarAggregation.DAY),
    (60 * 60 * 1_000_000_000, BarAggregation.HOUR),
    (60 * 1_000_000_000, BarAggregation.MINUTE),
    (1_000_000_000, BarAggregation.SECOND),
    (1_000_000, BarAggregation.MILLISECOND),
)


def _bar_specification(duration_ns: int, price_type: str) -> BarSpecification:
    if type(duration_ns) is not int or duration_ns <= 0:
        raise ValueError("duration must be a positive exact integer")
    if type(price_type) is not str or not price_type:
        raise ValueError("price_type must be a nonempty exact string")
    try:
        price = PriceType[price_type.upper()]
    except KeyError as exc:
        raise ValueError(f"unsupported catalog price type: {price_type}") from exc
    for unit_ns, aggregation in _TIME_UNITS:
        step, remainder = divmod(duration_ns, unit_ns)
        if remainder or step <= 0:
            continue
        try:
            return BarSpecification(step, aggregation, price)
        except (OverflowError, ValueError):
            continue
    raise ValueError("duration cannot be represented by a supported bar specification")


def bar_specification_for_duration(duration_ns: int, *, price_type: str) -> str:
    """Return the pinned native specification for an exact nanosecond duration."""

    return str(_bar_specification(duration_ns, price_type))


def _duration_for_bar_specification(specification: BarSpecification) -> int:
    for unit_ns, aggregation in _TIME_UNITS:
        if specification.aggregation == aggregation:
            return specification.step * unit_ns
    raise ValueError("catalog bar type uses an unsupported duration aggregation")


def _bar_type_for_stream(
    instrument: Instrument,
    duration_ns: int,
    price_type: str,
    aggregation_type: str,
) -> BarType:
    if type(aggregation_type) is not str or not aggregation_type:
        raise ValueError("aggregation_type must be a nonempty exact string")
    try:
        source = AggregationSource[aggregation_type.upper()]
    except KeyError as exc:
        raise ValueError(
            f"unsupported catalog aggregation type: {aggregation_type}"
        ) from exc
    return BarType(
        instrument.id,
        _bar_specification(duration_ns, price_type),
        source,
    )


def _wrangle_series(
    records: tuple[NormalizedBarRecord, ...],
    *,
    bar_type: BarType,
    instrument: Instrument,
) -> list[Bar]:
    frame = pd.DataFrame(
        {
            "open": [float(record.bar.open) for record in records],
            "high": [float(record.bar.high) for record in records],
            "low": [float(record.bar.low) for record in records],
            "close": [float(record.bar.close) for record in records],
            "volume": [float(record.bar.volume) for record in records],
        },
        index=pd.to_datetime(
            [int(record.bar.ts_event_ns) for record in records],
            unit="ns",
            utc=True,
        ),
    )
    frame.index.name = "timestamp"
    bars = BarDataWrangler(bar_type, instrument).process(frame, ts_init_delta=0)
    if len(bars) != len(records):
        raise ValueError("native bar wrangler changed the catalog row count")
    for native, record in zip(bars, records, strict=True):
        if native.bar_type != bar_type:
            raise ValueError("native bar wrangler changed the bar type")
        if native.ts_event != int(record.bar.ts_event_ns):
            raise ValueError("native bar wrangler changed close-exclusive ts_event")
        if native.ts_init != int(record.bar.ts_init_ns):
            raise ValueError("native bar wrangler changed ts_init")
        for field_name in ("open", "high", "low", "close", "volume"):
            actual = normalize_decimal_string(str(getattr(native, field_name)))
            if actual != getattr(record.bar, field_name):
                raise ValueError(f"native bar wrangler changed {field_name}")
    return bars


@dataclass(frozen=True)
class CatalogMaterialization:
    dataset_content_id: str
    instrument_set_id: str
    manifest_sha256: str
    native_file_count: int

    def __post_init__(self) -> None:
        require_sha256(self.dataset_content_id, field_name="dataset_content_id")
        require_sha256(self.instrument_set_id, field_name="instrument_set_id")
        require_sha256(self.manifest_sha256, field_name="manifest_sha256")
        validate_json_count(self.native_file_count)
        if self.native_file_count <= 0:
            raise ValueError("native catalog requires at least one file")


_NORMALIZED_BAR_FIELDS = {
    "schema_version",
    "data_requirements_id",
    "provider_adapter_id",
    "instrument_id",
    "venue",
    "market_type",
    "bar_interval_ns",
    "source_open_ns",
    "ts_event_ns",
    "ts_init_ns",
    "open",
    "high",
    "low",
    "close",
    "volume",
}
_BAR_PROVENANCE_FIELDS = {
    "source_close_inclusive_ns",
    "source_unit_ns",
    "source_artifact_id",
    "source_row_number",
}


def _record_bytes(record: NormalizedBarRecord) -> bytes:
    return canonical_json_bytes(
        {
            "bar": record.bar.to_dict(),
            "provenance": record.provenance.to_dict(),
        }
    )


def _record_from_bytes(body: bytes) -> NormalizedBarRecord:
    document = _exact_object(
        load_json_strict(body),
        {"bar", "provenance"},
        "spooled normalized record",
    )
    bar = _exact_object(document["bar"], _NORMALIZED_BAR_FIELDS, "spooled bar")
    provenance = _exact_object(
        document["provenance"],
        _BAR_PROVENANCE_FIELDS,
        "spooled provenance",
    )
    source_row_number = provenance["source_row_number"]
    if type(source_row_number) is not int:
        raise TypeError("spooled source row number must be an exact integer")
    return NormalizedBarRecord(
        bar=NormalizedBar(
            schema_version=_text(bar["schema_version"], "schema_version"),
            data_requirements_id=_text(
                bar["data_requirements_id"],
                "data_requirements_id",
            ),
            provider_adapter_id=_text(
                bar["provider_adapter_id"],
                "provider_adapter_id",
            ),
            instrument_id=_text(bar["instrument_id"], "instrument_id"),
            venue=_text(bar["venue"], "venue"),
            market_type=_text(bar["market_type"], "market_type"),
            bar_interval_ns=_text(bar["bar_interval_ns"], "bar_interval_ns"),
            source_open_ns=_text(bar["source_open_ns"], "source_open_ns"),
            ts_event_ns=_text(bar["ts_event_ns"], "ts_event_ns"),
            ts_init_ns=_text(bar["ts_init_ns"], "ts_init_ns"),
            open=_text(bar["open"], "open"),
            high=_text(bar["high"], "high"),
            low=_text(bar["low"], "low"),
            close=_text(bar["close"], "close"),
            volume=_text(bar["volume"], "volume"),
        ),
        provenance=BarProvenance(
            source_close_inclusive_ns=_text(
                provenance["source_close_inclusive_ns"],
                "source_close_inclusive_ns",
            ),
            source_unit_ns=_text(
                provenance["source_unit_ns"],
                "source_unit_ns",
            ),
            source_artifact_id=_text(
                provenance["source_artifact_id"],
                "source_artifact_id",
            ),
            source_row_number=source_row_number,
        ),
    )


class _RecordSpool:
    def __init__(self, path: Path) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute("PRAGMA journal_mode=OFF")
        self._connection.execute("PRAGMA synchronous=OFF")
        self._connection.execute("PRAGMA temp_store=FILE")
        self._connection.execute("PRAGMA cache_size=-2048")
        self._connection.execute(
            """
            CREATE TABLE records (
                instrument_id BLOB NOT NULL,
                duration_key BLOB NOT NULL,
                source_open_key BLOB NOT NULL,
                body BLOB NOT NULL,
                PRIMARY KEY (instrument_id, duration_key, source_open_key)
            ) WITHOUT ROWID
            """
        )
        self.row_count = 0

    @staticmethod
    def _u64_key(value: str) -> bytes:
        require_u64_string(value)
        return int(value).to_bytes(8, "big")

    def add(self, record: NormalizedBarRecord) -> None:
        try:
            self._connection.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?)",
                (
                    record.bar.instrument_id.encode("utf-8"),
                    self._u64_key(record.bar.bar_interval_ns),
                    self._u64_key(record.bar.source_open_ns),
                    _record_bytes(record),
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(
                f"duplicate normalized row key: {record.bar.row_key}"
            ) from exc
        self.row_count += 1

    def finalize(self) -> None:
        self._connection.commit()

    def records(
        self,
        series: tuple[str, int] | None = None,
    ) -> Iterator[NormalizedBarRecord]:
        if series is None:
            cursor = self._connection.execute(
                """
                SELECT body FROM records
                ORDER BY instrument_id, duration_key, source_open_key
                """
            )
        else:
            instrument_id, duration = series
            cursor = self._connection.execute(
                """
                SELECT body FROM records
                WHERE instrument_id = ? AND duration_key = ?
                ORDER BY source_open_key
                """,
                (
                    instrument_id.encode("utf-8"),
                    duration.to_bytes(8, "big"),
                ),
            )
        try:
            for (body,) in cursor:
                if type(body) is not bytes:
                    raise AssertionError("spooled normalized record changed type")
                yield _record_from_bytes(body)
        finally:
            cursor.close()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> _RecordSpool:
        return self

    def __exit__(self, _type: object, _value: object, _traceback: object) -> None:
        self.close()


@dataclass(frozen=True)
class _NativeFile:
    source_path: Path = field(repr=False)
    relative_path: str
    size_bytes: int
    sha256: str

    def manifest_entry(self) -> dict[str, object]:
        return {
            "path": self.relative_path,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
        }


def _native_file_inventory(root: Path) -> tuple[_NativeFile, ...]:
    files: list[_NativeFile] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix().encode()):
        if path.is_symlink():
            raise ValueError("native catalog cannot contain symbolic links")
        if not path.is_file():
            continue
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as source:
            while chunk := source.read(64 * 1024):
                digest.update(chunk)
                size += len(chunk)
        relative = f"native/{path.relative_to(root).as_posix()}"
        files.append(
            _NativeFile(
                source_path=path,
                relative_path=relative,
                size_bytes=size,
                sha256=digest.hexdigest(),
            )
        )
    if not files:
        raise ValueError("native catalog materialization produced no files")
    return tuple(files)


def _write_native_file(
    native_file: _NativeFile,
    catalog_writer: CatalogWriter,
) -> None:
    if native_file.source_path.is_symlink():
        raise ValueError("native catalog cannot contain symbolic links")
    body = native_file.source_path.read_bytes()
    if (
        len(body) != native_file.size_bytes
        or hashlib.sha256(body).hexdigest() != native_file.sha256
    ):
        raise ValueError("native catalog file changed after inventory")
    catalog_writer.write_catalog(native_file.relative_path, body)


def _instrument_map_document(
    instrument_set: InstrumentSetIdentity,
    instruments_by_key: Mapping[str, Instrument],
) -> dict[str, object]:
    bindings: list[dict[str, str]] = []
    for envelope in instrument_set.instruments:
        instrument = instruments_by_key[envelope.instrument_key]
        bindings.append(
            {
                "instrument_key": envelope.instrument_key,
                "instrument_id": instrument.id.value,
                "instrument_type": type(instrument).__name__,
                "venue": instrument.id.venue.value,
                "native_instrument_sha256": hashlib.sha256(
                    _encode_native_instrument(instrument)
                ).hexdigest(),
            }
        )
    bindings.sort(key=lambda item: item["instrument_id"].encode("utf-8"))
    return {
        "schema_version": INSTRUMENT_MAP_SCHEMA_VERSION,
        "instrument_set_id": instrument_set.instrument_set_id,
        "instruments": bindings,
    }


def materialize_catalog(
    records: Iterable[NormalizedBarRecord],
    *,
    requirements: DataRequirements,
    dataset_content: DatasetContentIdentity,
    instrument_set: InstrumentSetIdentity,
    provider_payload_schema_version: str,
    provider_schema_registry: ReviewedRegistry[object],
    provider_schema_source_lock: SourceLock,
    strategy_schema_registry: ReviewedRegistry[object],
    strategy_schema_source_lock: SourceLock,
    catalog_writer: CatalogWriter,
    working_root: Path,
    disk_preflight: DiskPreflightResult,
) -> CatalogMaterialization:
    """Materialize deterministic native files and stream them to Task 5 storage."""

    _require_pinned_nautilus()
    work_authority = _snapshot_work_authority(working_root, disk_preflight)
    try:
        return _materialize_catalog_with_authority(
            records,
            requirements=requirements,
            dataset_content=dataset_content,
            instrument_set=instrument_set,
            provider_payload_schema_version=provider_payload_schema_version,
            provider_schema_registry=provider_schema_registry,
            provider_schema_source_lock=provider_schema_source_lock,
            strategy_schema_registry=strategy_schema_registry,
            strategy_schema_source_lock=strategy_schema_source_lock,
            catalog_writer=catalog_writer,
            work_authority=work_authority,
        )
    finally:
        _close_work_authority(work_authority)


def _materialize_catalog_with_authority(
    records: Iterable[NormalizedBarRecord],
    *,
    requirements: DataRequirements,
    dataset_content: DatasetContentIdentity,
    instrument_set: InstrumentSetIdentity,
    provider_payload_schema_version: str,
    provider_schema_registry: ReviewedRegistry[object],
    provider_schema_source_lock: SourceLock,
    strategy_schema_registry: ReviewedRegistry[object],
    strategy_schema_source_lock: SourceLock,
    catalog_writer: CatalogWriter,
    work_authority: _WorkAuthority,
) -> CatalogMaterialization:
    selected = _snapshot_requirements(requirements)
    provider_authority = _snapshot_schema_authority(
        provider_schema_registry,
        provider_payload_schema_version,
        provider_schema_source_lock,
        "provider schema registry",
    )
    strategy_authority = _snapshot_schema_authority(
        strategy_schema_registry,
        selected.strategy_extension.schema_version,
        strategy_schema_source_lock,
        "strategy schema registry",
    )
    if type(dataset_content) is not DatasetContentIdentity:
        raise TypeError("dataset_content must be an exact DatasetContentIdentity")
    dataset = DatasetContentIdentity(
        _document_bytes=dataset_content.canonical_bytes,
        dataset_content_id=dataset_content.dataset_content_id,
    )
    instrument_set = _revalidate_instrument_set_authority(
        instrument_set,
        requirements=selected,
        expected_provider_payload_schema_version=provider_payload_schema_version,
        provider_schema_registry=provider_authority.reconstruct_registry(),
        provider_schema_source_lock=provider_authority.source_lock,
        strategy_schema_registry=strategy_authority.reconstruct_registry(),
        strategy_schema_source_lock=strategy_authority.source_lock,
    )
    if not callable(getattr(catalog_writer, "write_catalog", None)):
        raise TypeError("catalog_writer must implement write_catalog")
    if isinstance(records, (str, bytes, bytearray)) or not isinstance(
        records,
        Iterable,
    ):
        raise TypeError("records must be an iterable of normalized rows")

    instrument_document = instrument_set.document
    if instrument_document["data_requirements_id"] != selected.requirements_id:
        raise ValueError("instrument-set data-requirements identity mismatch")
    if instrument_document["provider_adapter_id"] != selected.provider_adapter_id:
        raise ValueError("instrument-set provider identity mismatch")
    if instrument_document["strategy_adapter_id"] != selected.strategy_adapter_id:
        raise ValueError("instrument-set strategy identity mismatch")
    dataset_document = dataset.document
    if dataset_document["instrument_set_id"] != instrument_set.instrument_set_id:
        raise ValueError("dataset and instrument-set identity mismatch")
    if dataset_document["data_requirements_id"] != selected.requirements_id:
        raise ValueError("dataset data-requirements identity mismatch")
    if dataset_document["provider_adapter_id"] != selected.provider_adapter_id:
        raise ValueError("dataset provider identity mismatch")
    if dataset_document["strategy_adapter_id"] != selected.strategy_adapter_id:
        raise ValueError("dataset strategy identity mismatch")

    instruments_by_key = {
        item.instrument_key: item.instrument for item in instrument_set.instruments
    }
    if len(instruments_by_key) != len(instrument_set.instruments):
        raise ValueError("instrument set contains duplicate instrument keys")
    for instrument in instruments_by_key.values():
        if instrument.id.venue.value != selected.venue:
            raise ValueError("native instrument venue differs from requirements")
    stream_by_series: dict[tuple[str, int], StreamRequirement] = {}
    required_series: list[tuple[str, int]] = []
    for stream in selected.streams:
        if stream.data_kind is not StreamKind.BAR:
            raise ValueError("native bar catalog does not support a non-bar stream")
        instrument = instruments_by_key.get(stream.instrument_key)
        if instrument is None:
            raise ValueError("stream instrument is absent from the instrument set")
        key = (instrument.id.value, int(stream.duration_ns))
        if key in stream_by_series:
            raise ValueError(
                "multiple stream requirements resolve to one catalog series"
            )
        stream_by_series[key] = stream
        required_series.append(key)
    dataset_series = tuple(
        (
            _text(item["instrument_id"], "instrument_id"),
            int(_text(item["bar_interval_ns"], "bar_interval_ns")),
        )
        for item in dataset_document["series"]
    )
    canonical_required_series = tuple(
        sorted(required_series, key=lambda item: (item[0].encode(), item[1]))
    )
    if canonical_required_series != dataset_series:
        raise ValueError("stream requirements and dataset series coverage mismatch")

    native_instruments = sorted(
        instruments_by_key.values(),
        key=lambda item: item.id.value.encode("utf-8"),
    )
    instrument_map = _instrument_map_document(
        instrument_set,
        instruments_by_key,
    )
    instrument_bindings = cast(list[dict[str, str]], instrument_map["instruments"])
    with TemporaryDirectory(
        prefix="ntv4-native-catalog-",
        dir=_work_capability_path(work_authority),
    ) as temporary:
        temporary_root = Path(temporary)
        with _RecordSpool(temporary_root / "records.sqlite3") as spool:
            for candidate in records:
                record = _snapshot_record(candidate)
                bar = record.bar
                if bar.venue != selected.venue:
                    raise ValueError("normalized row venue differs from requirements")
                if bar.market_type != selected.market_type.value:
                    raise ValueError(
                        "normalized row market type differs from requirements"
                    )
                if int(bar.source_open_ns) % int(bar.bar_interval_ns):
                    raise ValueError(
                        "normalized row is not aligned to its bar duration"
                    )
                key = (bar.instrument_id, int(bar.bar_interval_ns))
                if key not in stream_by_series:
                    raise ValueError(
                        "normalized row is outside declared stream coverage"
                    )
                spool.add(record)
            if spool.row_count == 0:
                raise ValueError("catalog requires at least one normalized row")
            spool.finalize()

            rebuilt = build_dataset_content(
                spool.records(),
                strategy_adapter_id=selected.strategy_adapter_id,
                provider_adapter_id=selected.provider_adapter_id,
                data_requirements_id=selected.requirements_id,
                request_lock_id=_text(
                    dataset_document["request_lock_id"],
                    "request_lock_id",
                ),
                instrument_set_id=instrument_set.instrument_set_id,
            )
            if rebuilt.canonical_bytes != dataset.canonical_bytes:
                raise ValueError("normalized rows do not match dataset identity")

            _require_working_capacity(work_authority)
            native_root = temporary_root / "native"
            native_root.mkdir()
            native_catalog = ParquetDataCatalog(
                str(native_root),
                fs_protocol="file",
            )
            native_catalog.write_data(native_instruments)
            manifest_series: list[dict[str, object]] = []
            for key in canonical_required_series:
                series_records = tuple(spool.records(key))
                if not series_records:
                    raise ValueError("declared catalog series has no normalized rows")
                stream = stream_by_series[key]
                instrument = instruments_by_key[stream.instrument_key]
                bar_type = _bar_type_for_stream(
                    instrument,
                    key[1],
                    stream.price_type,
                    stream.aggregation_type,
                )
                bars = _wrangle_series(
                    series_records,
                    bar_type=bar_type,
                    instrument=instrument,
                )
                native_catalog.write_data(bars)
                first = series_records[0].bar
                last = series_records[-1].bar
                manifest_series.append(
                    {
                        "instrument_key": stream.instrument_key,
                        "instrument_id": key[0],
                        "venue": first.venue,
                        "market_type": selected.market_type.value,
                        "bar_interval_ns": str(key[1]),
                        "bar_type": str(bar_type),
                        "row_count": len(series_records),
                        "first_source_open_ns": first.source_open_ns,
                        "last_source_open_ns": last.source_open_ns,
                        "first_ts_event_ns": first.ts_event_ns,
                        "last_ts_event_ns": last.ts_event_ns,
                        "row_stream_sha256": hash_normalized_series(
                            record.bar for record in series_records
                        ),
                    }
                )
                del bars, series_records

            native_files = _native_file_inventory(native_root)
            manifest: dict[str, object] = {
                "schema_version": CATALOG_MANIFEST_SCHEMA_VERSION,
                "nautilus_version": PINNED_NAUTILUS_VERSION,
                "data_requirements_id": selected.requirements_id,
                "dataset_content_id": dataset.dataset_content_id,
                "instrument_set_id": instrument_set.instrument_set_id,
                "instruments": [
                    {
                        "instrument_key": item["instrument_key"],
                        "instrument_id": item["instrument_id"],
                        "instrument_type": item["instrument_type"],
                    }
                    for item in instrument_bindings
                ],
                "series": manifest_series,
                "files": [item.manifest_entry() for item in native_files],
            }
            manifest_body = canonical_json_bytes(manifest)
            metadata = {
                "instrument-map.json": canonical_json_bytes(instrument_map),
                "instrument-set.json": instrument_set.canonical_bytes,
                "manifest.json": manifest_body,
            }
            for relative_path in sorted(
                metadata,
                key=lambda value: value.encode("utf-8"),
            ):
                catalog_writer.write_catalog(relative_path, metadata[relative_path])
            for native_file in native_files:
                _write_native_file(native_file, catalog_writer)
            return CatalogMaterialization(
                dataset_content_id=dataset.dataset_content_id,
                instrument_set_id=instrument_set.instrument_set_id,
                manifest_sha256=hashlib.sha256(manifest_body).hexdigest(),
                native_file_count=len(native_files),
            )


def _validate_instrument_map(
    value: object,
    expected_instrument_set_id: str,
) -> dict[str, object]:
    document = _exact_object(value, _INSTRUMENT_MAP_FIELDS, "instrument map")
    if document["schema_version"] != INSTRUMENT_MAP_SCHEMA_VERSION:
        raise ValueError("instrument map schema mismatch")
    if document["instrument_set_id"] != expected_instrument_set_id:
        raise ValueError("instrument map identity mismatch")
    instruments = document["instruments"]
    if type(instruments) is not list or not instruments:
        raise ValueError("instrument map requires instrument coverage")
    previous_id: bytes | None = None
    instrument_keys: set[str] = set()
    for index, item in enumerate(instruments):
        binding = _exact_object(
            item,
            _INSTRUMENT_BINDING_FIELDS,
            f"instrument map entry[{index}]",
        )
        instrument_key = _text(binding["instrument_key"], "instrument_key")
        instrument_id = _text(binding["instrument_id"], "instrument_id")
        _text(binding["instrument_type"], "instrument_type")
        _text(binding["venue"], "venue")
        require_sha256(
            binding["native_instrument_sha256"],
            field_name="native_instrument_sha256",
        )
        encoded = instrument_id.encode("utf-8")
        if previous_id is not None and encoded <= previous_id:
            raise ValueError("instrument map is not in canonical order")
        if instrument_key in instrument_keys:
            raise ValueError("instrument map contains a duplicate instrument key")
        previous_id = encoded
        instrument_keys.add(instrument_key)
    return document


def _bind_instrument_map_to_requirements(
    instrument_map: dict[str, object],
    requirements: DataRequirements,
) -> None:
    bindings = cast(list[dict[str, object]], instrument_map["instruments"])
    expected_keys = {
        selector.instrument_key for selector in requirements.instrument_selectors
    }
    actual_keys = {_text(item["instrument_key"], "instrument_key") for item in bindings}
    if actual_keys != expected_keys or len(bindings) != len(expected_keys):
        raise ValueError("instrument map does not exactly cover requirement selectors")
    for item in bindings:
        if _text(item["venue"], "venue") != requirements.venue:
            raise ValueError("instrument map venue differs from requirements")


def _bind_manifest_to_instrument_map(
    manifest: dict[str, object],
    instrument_map: dict[str, object],
) -> None:
    bindings = cast(list[dict[str, object]], instrument_map["instruments"])
    expected_instruments = [
        {
            "instrument_key": item["instrument_key"],
            "instrument_id": item["instrument_id"],
            "instrument_type": item["instrument_type"],
        }
        for item in bindings
    ]
    if manifest["instruments"] != expected_instruments:
        raise ValueError("catalog manifest instrument-key mapping mismatch")
    by_id = {_text(item["instrument_id"], "instrument_id"): item for item in bindings}
    for item in cast(list[dict[str, object]], manifest["series"]):
        instrument_id = _text(item["instrument_id"], "instrument_id")
        binding = by_id.get(instrument_id)
        if binding is None:
            raise ValueError("catalog series instrument is absent from instrument map")
        if (
            item["instrument_key"] != binding["instrument_key"]
            or item["venue"] != binding["venue"]
        ):
            raise ValueError("catalog series instrument-key mapping mismatch")


def _bind_manifest_to_stream_requirements(
    manifest: dict[str, object],
    requirements: DataRequirements,
) -> None:
    expected: dict[tuple[str, str], StreamRequirement] = {}
    for stream in requirements.streams:
        if stream.data_kind is not StreamKind.BAR:
            raise ValueError("native bar catalog does not support a non-bar stream")
        key = (stream.instrument_key, stream.duration_ns)
        if key in expected:
            raise ValueError(
                "multiple stream requirements resolve to one catalog series"
            )
        expected[key] = stream

    actual: set[tuple[str, str]] = set()
    for item in cast(list[dict[str, object]], manifest["series"]):
        key = (
            _text(item["instrument_key"], "instrument_key"),
            _text(item["bar_interval_ns"], "bar_interval_ns"),
        )
        stream = expected.get(key)
        if stream is None or key in actual:
            raise ValueError("catalog manifest stream coverage mismatch")
        actual.add(key)
        if _text(item["market_type"], "market_type") != requirements.market_type.value:
            raise ValueError("catalog manifest market type differs from requirements")
        try:
            parsed = BarType.from_str(_text(item["bar_type"], "bar_type"))
            aggregation_source = AggregationSource[stream.aggregation_type.upper()]
        except (KeyError, ValueError) as exc:
            raise ValueError("catalog stream semantics are unsupported") from exc
        if (
            parsed.spec
            != _bar_specification(
                int(stream.duration_ns),
                stream.price_type,
            )
            or parsed.aggregation_source != aggregation_source
        ):
            raise ValueError(
                "catalog bar type differs from required price or aggregation semantics"
            )
    if actual != set(expected):
        raise ValueError("catalog manifest stream coverage mismatch")


def _validate_manifest(
    value: object,
    dataset: DatasetContentIdentity,
) -> dict[str, object]:
    manifest = _exact_object(
        value,
        {
            "schema_version",
            "nautilus_version",
            "data_requirements_id",
            "dataset_content_id",
            "instrument_set_id",
            "instruments",
            "series",
            "files",
        },
        "catalog manifest",
    )
    if manifest["schema_version"] != CATALOG_MANIFEST_SCHEMA_VERSION:
        raise ValueError("catalog manifest schema mismatch")
    if manifest["nautilus_version"] != PINNED_NAUTILUS_VERSION:
        raise ValueError("catalog manifest library version mismatch")
    document = dataset.document
    for manifest_field, dataset_field in (
        ("dataset_content_id", None),
        ("data_requirements_id", "data_requirements_id"),
        ("instrument_set_id", "instrument_set_id"),
    ):
        expected = (
            dataset.dataset_content_id
            if dataset_field is None
            else document[dataset_field]
        )
        if manifest[manifest_field] != expected:
            raise ValueError(f"catalog manifest {manifest_field} mismatch")
    instruments = manifest["instruments"]
    if type(instruments) is not list or not instruments:
        raise ValueError("catalog manifest requires instrument coverage")
    previous_instrument: bytes | None = None
    for index, item in enumerate(instruments):
        entry = _exact_object(
            item,
            {"instrument_key", "instrument_id", "instrument_type"},
            f"catalog instrument[{index}]",
        )
        _text(entry["instrument_key"], "instrument_key")
        instrument_id = _text(entry["instrument_id"], "instrument_id")
        _text(entry["instrument_type"], "instrument_type")
        encoded = instrument_id.encode("utf-8")
        if previous_instrument is not None and encoded <= previous_instrument:
            raise ValueError("catalog instruments are not in canonical order")
        previous_instrument = encoded
    series = manifest["series"]
    if type(series) is not list or not series:
        raise ValueError("catalog manifest requires series coverage")
    expected_series = document["series"]
    if type(expected_series) is not list:
        raise AssertionError("validated dataset series changed type")
    if len(series) != len(expected_series):
        raise ValueError("catalog manifest series coverage mismatch")
    for index, (item, expected) in enumerate(zip(series, expected_series, strict=True)):
        entry = _exact_object(item, _SERIES_FIELDS, f"catalog series[{index}]")
        for field_name in (
            "instrument_key",
            "instrument_id",
            "venue",
            "market_type",
            "bar_interval_ns",
            "bar_type",
            "first_source_open_ns",
            "last_source_open_ns",
            "first_ts_event_ns",
            "last_ts_event_ns",
            "row_stream_sha256",
        ):
            _text(entry[field_name], field_name)
        validate_json_count(entry["row_count"])
        for field_name in (
            "bar_interval_ns",
            "first_source_open_ns",
            "last_source_open_ns",
            "first_ts_event_ns",
            "last_ts_event_ns",
        ):
            require_u64_string(entry[field_name])
        if {
            field_name: entry[field_name]
            for field_name in (
                "instrument_id",
                "bar_interval_ns",
                "row_count",
                "first_source_open_ns",
                "last_source_open_ns",
                "row_stream_sha256",
            )
        } != expected:
            raise ValueError("catalog manifest series differs from dataset identity")
        instrument_id = _text(entry["instrument_id"], "instrument_id")
        bar_interval_ns = _text(entry["bar_interval_ns"], "bar_interval_ns")
        bar_type_text = _text(entry["bar_type"], "bar_type")
        first_source_open_ns = _text(
            entry["first_source_open_ns"],
            "first_source_open_ns",
        )
        last_source_open_ns = _text(
            entry["last_source_open_ns"],
            "last_source_open_ns",
        )
        first_ts_event_ns = _text(entry["first_ts_event_ns"], "first_ts_event_ns")
        last_ts_event_ns = _text(entry["last_ts_event_ns"], "last_ts_event_ns")
        duration = int(bar_interval_ns)
        try:
            parsed_bar_type = BarType.from_str(bar_type_text)
        except ValueError as exc:
            raise ValueError("catalog manifest bar type is invalid") from exc
        if (
            parsed_bar_type.instrument_id.value != instrument_id
            or _duration_for_bar_specification(parsed_bar_type.spec) != duration
        ):
            raise ValueError("catalog manifest bar type coverage mismatch")
        if int(first_ts_event_ns) != int(first_source_open_ns) + duration:
            raise ValueError("catalog first timestamp is not close-exclusive")
        if int(last_ts_event_ns) != int(last_source_open_ns) + duration:
            raise ValueError("catalog last timestamp is not close-exclusive")
    files = manifest["files"]
    if type(files) is not list or not files:
        raise ValueError("catalog manifest requires native files")
    previous_path: bytes | None = None
    for index, item in enumerate(files):
        entry = _exact_object(
            item,
            {"path", "size_bytes", "sha256"},
            f"catalog file[{index}]",
        )
        path = _safe_native_path(entry["path"])
        encoded = path.encode("utf-8")
        if previous_path is not None and encoded <= previous_path:
            raise ValueError("catalog files are not in canonical order")
        previous_path = encoded
        validate_json_count(entry["size_bytes"])
        require_sha256(entry["sha256"], field_name="catalog file sha256")
    return manifest


def _safe_native_path(value: object) -> str:
    path = _text(value, "catalog file path")
    parsed = PurePosixPath(path)
    if (
        parsed.is_absolute()
        or path != parsed.as_posix()
        or len(parsed.parts) < 2
        or parsed.parts[0] != "native"
        or any(part in ("", ".", "..") for part in parsed.parts)
    ):
        raise ValueError("catalog file path is outside the native catalog")
    return path


def _restore_verified_native_files(
    reader: CatalogReader,
    manifest: dict[str, object],
    root: Path,
) -> None:
    files = cast(list[dict[str, object]], manifest["files"])
    for item in files:
        path = _safe_native_path(item["path"])
        destination = root.joinpath(*PurePosixPath(path).parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        with destination.open("xb") as output:
            for chunk in reader.iter_chunks(path):
                if type(chunk) is not bytes:
                    raise TypeError("catalog reader chunks must be exact bytes")
                output.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        if size != item["size_bytes"] or digest.hexdigest() != item["sha256"]:
            raise ValueError("catalog file hash or size mismatch")


def _require_native_bar_file_coverage(manifest: dict[str, object]) -> None:
    actual: set[str] = set()
    for item in cast(list[dict[str, object]], manifest["files"]):
        parts = PurePosixPath(_safe_native_path(item["path"])).parts
        if len(parts) >= 4 and parts[:3] == ("native", "data", "bar"):
            actual.add(parts[3])
    expected = {
        _text(item["bar_type"], "bar_type").replace("/", "")
        for item in cast(list[dict[str, object]], manifest["series"])
    }
    if actual != expected:
        raise ValueError("native catalog bar-type file coverage mismatch")


def _bind_reader_inventory_to_manifest(
    reader: CatalogReader,
    manifest: dict[str, object],
) -> None:
    paths = reader.paths()
    if type(paths) is not tuple:
        raise TypeError("catalog reader paths must be an exact tuple")
    normalized: list[str] = []
    for value in paths:
        path = _text(value, "catalog inventory path")
        parsed = PurePosixPath(path)
        if (
            parsed.is_absolute()
            or parsed.as_posix() != path
            or any(part in ("", ".", "..") for part in parsed.parts)
        ):
            raise ValueError("catalog inventory contains an unsafe path")
        normalized.append(path)
    canonical = tuple(sorted(set(normalized), key=lambda value: value.encode("utf-8")))
    if paths != canonical:
        raise ValueError("catalog inventory paths are not unique canonical paths")
    expected = tuple(
        sorted(
            {
                "instrument-map.json",
                "instrument-set.json",
                "manifest.json",
                *(
                    _safe_native_path(item["path"])
                    for item in cast(list[dict[str, object]], manifest["files"])
                ),
            },
            key=lambda value: value.encode("utf-8"),
        )
    )
    if paths != expected:
        raise ValueError("finalized catalog inventory paths differ from the manifest")


def _verifier_authority_fingerprint(
    requirements_bytes: bytes,
    provider_payload_schema_version: str,
    instrument_set_body: bytes,
    instrument_set_id: str,
    instruments: tuple[tuple[str, str, str, str, bytes], ...],
    provider_source_lock: tuple[str, str],
    strategy_source_lock: tuple[str, str],
    work_authority: _WorkAuthority,
) -> str:
    document = {
        "requirements_sha256": hashlib.sha256(requirements_bytes).hexdigest(),
        "provider_payload_schema_version": provider_payload_schema_version,
        "instrument_set_id": instrument_set_id,
        "instrument_set_sha256": hashlib.sha256(instrument_set_body).hexdigest(),
        "instruments": [
            {
                "instrument_key": instrument_key,
                "instrument_id": instrument_id,
                "instrument_type": instrument_type,
                "venue": venue,
                "native_instrument_sha256": hashlib.sha256(native_body).hexdigest(),
            }
            for (
                instrument_key,
                instrument_id,
                instrument_type,
                venue,
                native_body,
            ) in instruments
        ],
        "provider_schema_source_lock": {
            "source_id": provider_source_lock[0],
            "source_sha256": provider_source_lock[1],
        },
        "strategy_schema_source_lock": {
            "source_id": strategy_source_lock[0],
            "source_sha256": strategy_source_lock[1],
        },
        "working_root_authority": {
            "path": work_authority[0],
            "device": work_authority[1],
            "inode": work_authority[2],
            "simultaneous_peak_bytes": work_authority[3],
            "minimum_free_after_bytes": work_authority[4],
            "disk_preflight_sha256": work_authority[5],
        },
    }
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


_VerifierInstrument = tuple[str, str, str, str, bytes]
_VerifierAuthority = tuple[
    bytes,
    str,
    bytes,
    str,
    tuple[_VerifierInstrument, ...],
    tuple[str, str],
    tuple[str, str],
    _WorkAuthority,
    str,
]


class _IssuedCatalogVerifier:
    """Identity-issued verifier with no instance-held authority.

    Authority lives only in the synchronized, source-locked module registry. An
    unissued object, exact-type substitute, or identity-reused object fails closed.
    Instance, closure, and retained live-validator mutation are covered; arbitrary
    monkeypatching of this source-locked module is outside the threat boundary.
    """

    __slots__ = ("__weakref__",)

    @property
    def verifier_id(self) -> str:
        _issued_verifier_authority(self)
        return CATALOG_VERIFIER_ID

    @property
    def requirements(self) -> DataRequirements:
        authority = _issued_verifier_authority(self)
        parsed = load_json_strict(authority[0])
        if type(parsed) is not dict:
            raise AssertionError("configured requirements snapshot changed shape")
        return DataRequirements.from_dict(parsed)

    @property
    def provider_payload_schema_version(self) -> str:
        return _issued_verifier_authority(self)[1]

    def verify(
        self,
        reader: CatalogReader,
        dataset_content: DatasetContentIdentity,
    ) -> CatalogVerification:
        authority = _issued_verifier_authority(self)
        _require_pinned_nautilus()
        if (
            not callable(getattr(reader, "paths", None))
            or not callable(getattr(reader, "read_bytes", None))
            or not callable(getattr(reader, "iter_chunks", None))
        ):
            raise TypeError(
                "catalog reader must provide inventory, read, and streaming capabilities"
            )
        if type(dataset_content) is not DatasetContentIdentity:
            raise TypeError("dataset_content must be an exact DatasetContentIdentity")
        dataset = DatasetContentIdentity(
            _document_bytes=dataset_content.canonical_bytes,
            dataset_content_id=dataset_content.dataset_content_id,
        )
        (
            requirements_bytes,
            provider_payload_schema_version,
            configured_set_body,
            configured_set_id,
            configured_instruments,
            provider_source_lock,
            strategy_source_lock,
            work_authority,
            authority_fingerprint,
        ) = authority
        actual_fingerprint = _verifier_authority_fingerprint(
            requirements_bytes,
            provider_payload_schema_version,
            configured_set_body,
            configured_set_id,
            configured_instruments,
            provider_source_lock,
            strategy_source_lock,
            work_authority,
        )
        if actual_fingerprint != authority_fingerprint:
            raise ValueError("configured verifier authority integrity mismatch")
        selected = self.requirements
        dataset_document = dataset.document
        for field_name, expected in (
            ("data_requirements_id", selected.requirements_id),
            ("provider_adapter_id", selected.provider_adapter_id),
            ("strategy_adapter_id", selected.strategy_adapter_id),
        ):
            if dataset_document[field_name] != expected:
                raise ValueError(
                    f"catalog dataset {field_name} differs from verifier authority"
                )
        instrument_set_body = reader.read_bytes("instrument-set.json")
        if instrument_set_body != configured_set_body:
            raise ValueError(
                "catalog instrument set differs from schema-validated verifier authority"
            )
        instrument_set_document = load_json_strict(instrument_set_body)
        if canonical_json_bytes(instrument_set_document) != instrument_set_body:
            raise ValueError("catalog instrument set is not canonical")
        _validate_instrument_set_document(instrument_set_document)
        expected_set_id = _literal_id(
            INSTRUMENT_SET_SCHEMA_VERSION,
            instrument_set_document,
        )
        if expected_set_id != configured_set_id:
            raise ValueError("configured instrument-set authority mismatch")
        if expected_set_id != dataset.document["instrument_set_id"]:
            raise ValueError("catalog instrument-set identity mismatch")
        instrument_map_body = reader.read_bytes("instrument-map.json")
        instrument_map_value = load_json_strict(instrument_map_body)
        if canonical_json_bytes(instrument_map_value) != instrument_map_body:
            raise ValueError("catalog instrument map is not canonical")
        instrument_map = _validate_instrument_map(
            instrument_map_value,
            expected_set_id,
        )
        _bind_instrument_map_to_requirements(instrument_map, selected)
        manifest_body = reader.read_bytes("manifest.json")
        manifest_value = load_json_strict(manifest_body)
        if canonical_json_bytes(manifest_value) != manifest_body:
            raise ValueError("catalog manifest is not canonical")
        manifest = _validate_manifest(manifest_value, dataset)
        _bind_manifest_to_instrument_map(manifest, instrument_map)
        _bind_manifest_to_stream_requirements(manifest, selected)
        _require_native_bar_file_coverage(manifest)
        _bind_reader_inventory_to_manifest(reader, manifest)
        selected_working_root = _work_capability_path(work_authority)

        manifest_series = cast(list[dict[str, object]], manifest["series"])
        verified: list[VerifiedCatalogSeries] = []
        data_requirements_id = _text(
            dataset_document["data_requirements_id"],
            "data_requirements_id",
        )
        provider_adapter_id = _text(
            dataset_document["provider_adapter_id"],
            "provider_adapter_id",
        )

        with TemporaryDirectory(
            prefix="ntv4-verified-catalog-",
            dir=selected_working_root,
        ) as temporary:
            restored_root = Path(temporary)
            _require_working_capacity(work_authority)
            _restore_verified_native_files(reader, manifest, restored_root)
            native_catalog = ParquetDataCatalog(
                str(restored_root / "native"),
                fs_protocol="file",
            )
            native_by_id: dict[str, Instrument] = {}
            actual_instruments: list[tuple[str, str, str, str]] = []
            for instrument in native_catalog.instruments():
                if not isinstance(instrument, Instrument):
                    raise TypeError("native catalog returned a non-instrument value")
                instrument_id = _text(instrument.id.value, "instrument_id")
                if instrument_id in native_by_id:
                    raise ValueError("native catalog contains duplicate instruments")
                sanitized = _sanitize_native_instrument(instrument)
                if _encode_native_instrument(sanitized) != _encode_native_instrument(
                    instrument
                ):
                    raise ValueError(
                        "native catalog instrument contains unbound mutable metadata"
                    )
                native_by_id[instrument_id] = sanitized
                actual_instruments.append(
                    (
                        instrument_id,
                        type(sanitized).__name__,
                        sanitized.id.venue.value,
                        hashlib.sha256(
                            _encode_native_instrument(sanitized)
                        ).hexdigest(),
                    )
                )
            actual_instruments.sort(key=lambda item: item[0].encode("utf-8"))
            mapped_instruments = cast(
                list[dict[str, object]],
                instrument_map["instruments"],
            )
            expected_instruments = [
                (
                    _text(item["instrument_id"], "instrument_id"),
                    _text(item["instrument_type"], "instrument_type"),
                    _text(item["venue"], "venue"),
                    _text(
                        item["native_instrument_sha256"],
                        "native_instrument_sha256",
                    ),
                )
                for item in mapped_instruments
            ]
            if actual_instruments != expected_instruments:
                raise ValueError("native catalog instrument coverage mismatch")
            configured_by_key = {
                instrument_key: (
                    instrument_id,
                    instrument_type,
                    venue,
                    native_body,
                )
                for (
                    instrument_key,
                    instrument_id,
                    instrument_type,
                    venue,
                    native_body,
                ) in configured_instruments
            }
            selector_keys = tuple(
                selector.instrument_key for selector in selected.instrument_selectors
            )
            if tuple(configured_by_key) != selector_keys:
                raise ValueError("configured instrument authority coverage mismatch")
            for binding in mapped_instruments:
                instrument_key = _text(binding["instrument_key"], "instrument_key")
                configured = configured_by_key.get(instrument_key)
                if configured is None:
                    raise ValueError(
                        "instrument map differs from configured instrument authority"
                    )
                instrument_id, instrument_type, venue, native_body = configured
                instrument = native_by_id.get(instrument_id)
                if instrument is None:
                    raise ValueError(
                        "native catalog differs from configured instrument authority"
                    )
                if (
                    binding["instrument_id"] != instrument_id
                    or binding["instrument_type"] != instrument_type
                    or binding["venue"] != venue
                    or binding["native_instrument_sha256"]
                    != hashlib.sha256(native_body).hexdigest()
                    or _encode_native_instrument(instrument) != native_body
                ):
                    raise ValueError(
                        "instrument map differs from configured instrument authority"
                    )
            for item in manifest_series:
                instrument_id = _text(item["instrument_id"], "instrument_id")
                venue = _text(item["venue"], "venue")
                market_type = _text(item["market_type"], "market_type")
                bar_interval_ns = _text(
                    item["bar_interval_ns"],
                    "bar_interval_ns",
                )
                bar_type_text = _text(item["bar_type"], "bar_type")
                duration = int(bar_interval_ns)
                native_bars = native_catalog.bars(bar_types=[bar_type_text])
                normalized: list[NormalizedBar] = []
                previous_event: int | None = None
                for bar in native_bars:
                    if (
                        str(bar.bar_type) != bar_type_text
                        or bar.bar_type.instrument_id.value != instrument_id
                    ):
                        raise ValueError("native catalog bar instrument mismatch")
                    if previous_event is not None and bar.ts_event <= previous_event:
                        raise ValueError(
                            "native catalog bars are not in timestamp order"
                        )
                    previous_event = bar.ts_event
                    if bar.ts_event != bar.ts_init:
                        raise ValueError("native catalog ts_init differs from ts_event")
                    opened = bar.ts_event - duration
                    normalized.append(
                        NormalizedBar(
                            schema_version=NORMALIZED_BAR_SCHEMA_VERSION,
                            data_requirements_id=data_requirements_id,
                            provider_adapter_id=provider_adapter_id,
                            instrument_id=instrument_id,
                            venue=venue,
                            market_type=market_type,
                            bar_interval_ns=bar_interval_ns,
                            source_open_ns=str(opened),
                            ts_event_ns=str(bar.ts_event),
                            ts_init_ns=str(bar.ts_init),
                            open=normalize_decimal_string(str(bar.open)),
                            high=normalize_decimal_string(str(bar.high)),
                            low=normalize_decimal_string(str(bar.low)),
                            close=normalize_decimal_string(str(bar.close)),
                            volume=normalize_decimal_string(str(bar.volume)),
                        )
                    )
                if not normalized:
                    raise ValueError("native catalog series is empty")
                result = VerifiedCatalogSeries(
                    instrument_id=instrument_id,
                    bar_interval_ns=bar_interval_ns,
                    row_count=len(normalized),
                    first_source_open_ns=normalized[0].source_open_ns,
                    last_source_open_ns=normalized[-1].source_open_ns,
                    row_stream_sha256=hash_normalized_series(normalized),
                )
                expected = {
                    field_name: item[field_name]
                    for field_name in (
                        "instrument_id",
                        "bar_interval_ns",
                        "row_count",
                        "first_source_open_ns",
                        "last_source_open_ns",
                        "row_stream_sha256",
                    )
                }
                if result.to_dict() != expected:
                    raise ValueError("native catalog row digest differs from manifest")
                verified.append(result)
                del native_bars, normalized
        return CatalogVerification(
            verifier_id=CATALOG_VERIFIER_ID,
            dataset_content_id=dataset.dataset_content_id,
            series=tuple(verified),
        )


_VERIFIER_ISSUANCE_LOCK = RLock()
_VERIFIER_ISSUANCE: dict[
    int,
    tuple[ReferenceType[_IssuedCatalogVerifier], _VerifierAuthority],
] = {}


def _retire_verifier_capability(
    identity: int,
    expired_reference: ReferenceType[_IssuedCatalogVerifier],
) -> None:
    with _VERIFIER_ISSUANCE_LOCK:
        current = _VERIFIER_ISSUANCE.get(identity)
        if current is not None and current[0] is expired_reference:
            _close_work_authority(current[1][7])
            del _VERIFIER_ISSUANCE[identity]


def _issued_verifier_authority(
    verifier: object,
) -> _VerifierAuthority:
    if type(verifier) is not _IssuedCatalogVerifier:
        raise ValueError("catalog verifier capability was not issued")
    with _VERIFIER_ISSUANCE_LOCK:
        issued = _VERIFIER_ISSUANCE.get(id(verifier))
        if issued is None or issued[0]() is not verifier:
            raise ValueError("catalog verifier capability was not issued")
        return issued[1]


def NautilusCatalogVerifier(  # noqa: N802
    *,
    requirements: DataRequirements,
    instrument_set: InstrumentSetIdentity,
    provider_payload_schema_version: str,
    provider_schema_registry: ReviewedRegistry[object],
    provider_schema_source_lock: SourceLock,
    strategy_schema_registry: ReviewedRegistry[object],
    strategy_schema_source_lock: SourceLock,
    working_root: Path,
    disk_preflight: DiskPreflightResult,
) -> _IssuedCatalogVerifier:
    """Validate immutable authority and issue an identity-bound verifier."""

    selected = _snapshot_requirements(requirements)
    work_authority = _snapshot_work_authority(working_root, disk_preflight)
    try:
        return _issue_catalog_verifier(
            selected=selected,
            instrument_set=instrument_set,
            provider_payload_schema_version=provider_payload_schema_version,
            provider_schema_registry=provider_schema_registry,
            provider_schema_source_lock=provider_schema_source_lock,
            strategy_schema_registry=strategy_schema_registry,
            strategy_schema_source_lock=strategy_schema_source_lock,
            work_authority=work_authority,
        )
    except BaseException:
        _close_work_authority(work_authority)
        raise


def _issue_catalog_verifier(
    *,
    selected: DataRequirements,
    instrument_set: InstrumentSetIdentity,
    provider_payload_schema_version: str,
    provider_schema_registry: ReviewedRegistry[object],
    provider_schema_source_lock: SourceLock,
    strategy_schema_registry: ReviewedRegistry[object],
    strategy_schema_source_lock: SourceLock,
    work_authority: _WorkAuthority,
) -> _IssuedCatalogVerifier:
    provider_authority = _snapshot_schema_authority(
        provider_schema_registry,
        provider_payload_schema_version,
        provider_schema_source_lock,
        "provider schema registry",
    )
    strategy_authority = _snapshot_schema_authority(
        strategy_schema_registry,
        selected.strategy_extension.schema_version,
        strategy_schema_source_lock,
        "strategy schema registry",
    )
    configured_set = _revalidate_instrument_set_authority(
        instrument_set,
        requirements=selected,
        expected_provider_payload_schema_version=provider_payload_schema_version,
        provider_schema_registry=provider_authority.reconstruct_registry(),
        provider_schema_source_lock=provider_authority.source_lock,
        strategy_schema_registry=strategy_authority.reconstruct_registry(),
        strategy_schema_source_lock=strategy_authority.source_lock,
    )
    configured_instruments = tuple(
        (
            envelope.instrument_key,
            envelope.instrument.id.value,
            type(envelope.instrument).__name__,
            envelope.instrument.id.venue.value,
            _encode_native_instrument(envelope.instrument),
        )
        for envelope in configured_set.instruments
    )
    provider_lock = (
        provider_authority.source_lock.source_id,
        provider_authority.source_lock.source_sha256,
    )
    strategy_lock = (
        strategy_authority.source_lock.source_id,
        strategy_authority.source_lock.source_sha256,
    )
    authority = (
        canonical_json_bytes(selected.to_dict()),
        provider_payload_schema_version,
        configured_set.canonical_bytes,
        configured_set.instrument_set_id,
        configured_instruments,
        provider_lock,
        strategy_lock,
        work_authority,
    )
    fingerprint = _verifier_authority_fingerprint(*authority)
    issued_authority: _VerifierAuthority = (*authority, fingerprint)
    verifier = object.__new__(_IssuedCatalogVerifier)
    identity = id(verifier)
    reference = ref(
        verifier,
        partial(_retire_verifier_capability, identity),
    )
    with _VERIFIER_ISSUANCE_LOCK:
        current = _VERIFIER_ISSUANCE.get(identity)
        if current is not None:
            if current[0]() is not None:
                raise RuntimeError("catalog verifier object identity collision")
            _close_work_authority(current[1][7])
            del _VERIFIER_ISSUANCE[identity]
        _VERIFIER_ISSUANCE[identity] = (reference, issued_authority)
    return verifier


__all__ = [
    "CATALOG_MANIFEST_SCHEMA_VERSION",
    "CATALOG_VERIFIER_ID",
    "INSTRUMENT_MAP_SCHEMA_VERSION",
    "INSTRUMENT_SET_SCHEMA_VERSION",
    "CatalogMaterialization",
    "InstrumentEnvelope",
    "InstrumentSetIdentity",
    "NautilusCatalogVerifier",
    "bar_specification_for_duration",
    "build_instrument_set",
    "materialize_catalog",
]
