"""Stable logical dataset identity over canonical normalized bars."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
import hashlib

from .canonical import (
    canonical_json_bytes,
    load_json_strict,
    require_sha256,
    require_u64_string,
    validate_json_count,
)
from .normalization import (
    NORMALIZED_BAR_SCHEMA_VERSION,
    BarProvenance,
    NormalizedBar,
    NormalizedBarRecord,
)
from .registry import validate_registry_id


DATASET_CONTENT_SCHEMA_VERSION = "nt-v4-validation-dataset-content/v1"


def _text(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty exact string")
    return value


def _literal_document_id(schema_version: str, document: object) -> str:
    return hashlib.sha256(
        schema_version.encode("ascii") + b"\0" + canonical_json_bytes(document)
    ).hexdigest()


def _snapshot_bar(bar: NormalizedBar) -> NormalizedBar:
    if type(bar) is not NormalizedBar:
        raise TypeError("bar must be an exact NormalizedBar")
    return NormalizedBar(
        schema_version=bar.schema_version,
        data_requirements_id=bar.data_requirements_id,
        provider_adapter_id=bar.provider_adapter_id,
        instrument_id=bar.instrument_id,
        venue=bar.venue,
        market_type=bar.market_type,
        bar_interval_ns=bar.bar_interval_ns,
        source_open_ns=bar.source_open_ns,
        ts_event_ns=bar.ts_event_ns,
        ts_init_ns=bar.ts_init_ns,
        open=bar.open,
        high=bar.high,
        low=bar.low,
        close=bar.close,
        volume=bar.volume,
    )


def _snapshot_record(record: NormalizedBarRecord) -> NormalizedBarRecord:
    if type(record) is not NormalizedBarRecord:
        raise TypeError("record must be an exact NormalizedBarRecord")
    provenance = record.provenance
    if type(provenance) is not BarProvenance:
        raise TypeError("provenance must be an exact BarProvenance")
    return NormalizedBarRecord(
        bar=_snapshot_bar(record.bar),
        provenance=BarProvenance(
            source_close_inclusive_ns=provenance.source_close_inclusive_ns,
            source_unit_ns=provenance.source_unit_ns,
            source_artifact_id=provenance.source_artifact_id,
            source_row_number=provenance.source_row_number,
        ),
    )


def normalized_bar_bytes(bar: NormalizedBar) -> bytes:
    return canonical_json_bytes(_snapshot_bar(bar).to_dict())


def hash_normalized_series(
    bars: Iterable[NormalizedBar],
) -> str:
    if isinstance(bars, (str, bytes, bytearray)) or not isinstance(bars, Iterable):
        raise TypeError("bars must be an iterable of normalized bars")
    seen: set[tuple[str, int, int]] = set()
    digest = hashlib.sha256(b"nt-v4-validation-row-stream/v1\0")
    series_key: tuple[str, int] | None = None
    previous_open: int | None = None
    count = 0
    for bar in bars:
        bar = _snapshot_bar(bar)
        key = bar.row_key
        if key in seen:
            raise ValueError("duplicate normalized row key")
        seen.add(key)
        current_series = (bar.instrument_id, int(bar.bar_interval_ns))
        if series_key is None:
            series_key = current_series
        elif current_series != series_key:
            raise ValueError("row stream contains multiple logical series")
        current_open = int(bar.source_open_ns)
        if previous_open is not None and current_open <= previous_open:
            raise ValueError("row stream is not in numeric source-open order")
        previous_open = current_open
        row_bytes = normalized_bar_bytes(bar)
        digest.update(len(row_bytes).to_bytes(8, "big"))
        digest.update(row_bytes)
        count += 1
    if count == 0:
        raise ValueError("row stream cannot be empty")
    return digest.hexdigest()


@dataclass(frozen=True)
class IdenticalLogicalOverlap:
    instrument_id: str
    bar_interval_ns: str
    source_open_ns: str
    source_artifact_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _text(self.instrument_id, "instrument_id")
        if type(self.source_artifact_ids) is not tuple:
            raise TypeError("source_artifact_ids must be an exact tuple")
        if len(self.source_artifact_ids) < 2:
            raise ValueError("identical overlap requires at least two artifacts")


@dataclass(frozen=True)
class DeduplicatedRecords:
    records: tuple[NormalizedBarRecord, ...]
    identical_overlaps: tuple[IdenticalLogicalOverlap, ...]


def deduplicate_normalized_records(
    records: tuple[NormalizedBarRecord, ...] | list[NormalizedBarRecord],
) -> DeduplicatedRecords:
    """Collapse identical cross-source market facts and reject conflicts."""

    if type(records) not in (tuple, list):
        raise TypeError("records must be an exact tuple or list")
    by_key: dict[tuple[str, int, int], NormalizedBarRecord] = {}
    artifacts: dict[tuple[str, int, int], list[str]] = {}
    order: list[tuple[str, int, int]] = []
    for record in records:
        record = _snapshot_record(record)
        key = record.bar.row_key
        previous = by_key.get(key)
        if previous is None:
            by_key[key] = record
            artifacts[key] = [record.provenance.source_artifact_id]
            order.append(key)
            continue
        if previous.bar.to_dict() != record.bar.to_dict():
            raise ValueError(f"conflicting duplicate normalized row: {key}")
        artifact_id = record.provenance.source_artifact_id
        if artifact_id in artifacts[key]:
            raise ValueError(f"duplicate row key within one source artifact: {key}")
        artifacts[key].append(artifact_id)

    overlaps = tuple(
        IdenticalLogicalOverlap(
            instrument_id=key[0],
            bar_interval_ns=str(key[1]),
            source_open_ns=str(key[2]),
            source_artifact_ids=tuple(artifacts[key]),
        )
        for key in order
        if len(artifacts[key]) > 1
    )
    return DeduplicatedRecords(
        records=tuple(by_key[key] for key in order),
        identical_overlaps=overlaps,
    )


@dataclass(frozen=True)
class DatasetContentIdentity:
    _document_bytes: bytes
    dataset_content_id: str

    def __post_init__(self) -> None:
        if type(self._document_bytes) is not bytes:
            raise TypeError("dataset document bytes must be exact bytes")
        require_sha256(
            self.dataset_content_id,
            field_name="dataset_content_id",
        )
        parsed = load_json_strict(self._document_bytes)
        if canonical_json_bytes(parsed) != self._document_bytes:
            raise ValueError("dataset content bytes must be canonical JSON")
        _validate_dataset_document(parsed)
        expected = _literal_document_id(DATASET_CONTENT_SCHEMA_VERSION, parsed)
        if self.dataset_content_id != expected:
            raise ValueError("dataset_content_id mismatch")

    @property
    def document(self) -> dict[str, object]:
        parsed = load_json_strict(self._document_bytes)
        if type(parsed) is not dict:
            raise AssertionError("validated dataset content is not an object")
        return parsed

    @property
    def canonical_bytes(self) -> bytes:
        return self._document_bytes


def _exact_fields(
    value: object,
    expected: set[str],
    field_name: str,
) -> dict[str, object]:
    if type(value) is not dict:
        raise TypeError(f"{field_name} must be an exact object")
    actual = set(value)
    if actual != expected:
        raise ValueError(
            f"{field_name} field shape mismatch; "
            f"unknown={sorted(actual - expected)}, missing={sorted(expected - actual)}"
        )
    return value


def _validate_dataset_document(value: object) -> None:
    document = _exact_fields(
        value,
        {
            "schema_version",
            "strategy_adapter_id",
            "provider_adapter_id",
            "data_requirements_id",
            "request_lock_id",
            "normalized_row_schema_version",
            "instrument_set_id",
            "series",
        },
        "dataset content",
    )
    if document["schema_version"] != DATASET_CONTENT_SCHEMA_VERSION:
        raise ValueError("invalid dataset content schema_version")
    if document["normalized_row_schema_version"] != NORMALIZED_BAR_SCHEMA_VERSION:
        raise ValueError("invalid normalized row schema_version")
    validate_registry_id(_text(document["strategy_adapter_id"], "strategy_adapter_id"))
    validate_registry_id(_text(document["provider_adapter_id"], "provider_adapter_id"))
    for field_name in (
        "data_requirements_id",
        "request_lock_id",
        "instrument_set_id",
    ):
        require_sha256(document[field_name], field_name=field_name)
    series = document["series"]
    if type(series) is not list or not series:
        raise ValueError("dataset content series must be a nonempty exact list")
    previous_key: tuple[bytes, int] | None = None
    for index, item in enumerate(series):
        entry = _exact_fields(
            item,
            {
                "instrument_id",
                "bar_interval_ns",
                "row_count",
                "first_source_open_ns",
                "last_source_open_ns",
                "row_stream_sha256",
            },
            f"dataset series[{index}]",
        )
        instrument_id = _text(entry["instrument_id"], "instrument_id")
        interval_text = entry["bar_interval_ns"]
        require_u64_string(interval_text)
        interval = int(interval_text)
        if interval <= 0:
            raise ValueError("series bar_interval_ns must be positive")
        row_count = entry["row_count"]
        validate_json_count(row_count)
        if row_count <= 0:
            raise ValueError("series row_count must be positive")
        first_text = entry["first_source_open_ns"]
        last_text = entry["last_source_open_ns"]
        require_u64_string(first_text)
        require_u64_string(last_text)
        first = int(first_text)
        last = int(last_text)
        if first > last:
            raise ValueError("series source-open bounds are reversed")
        if first % interval or last % interval:
            raise ValueError("series source-open bounds are not interval aligned")
        if (row_count == 1) != (first == last):
            raise ValueError("series row count and source-open bounds disagree")
        if row_count > 1:
            if (last - first) % interval:
                raise ValueError("series source-open bounds are not interval aligned")
            possible_slots = ((last - first) // interval) + 1
            if row_count > possible_slots:
                raise ValueError("series row count exceeds its source-open bounds")
        require_sha256(entry["row_stream_sha256"], field_name="row_stream_sha256")
        key = (instrument_id.encode("utf-8"), interval)
        if previous_key is not None and key <= previous_key:
            raise ValueError("dataset series are not in canonical numeric order")
        previous_key = key


def build_dataset_content(
    records: Iterable[NormalizedBarRecord],
    *,
    strategy_adapter_id: str,
    provider_adapter_id: str,
    data_requirements_id: str,
    request_lock_id: str,
    instrument_set_id: str,
) -> DatasetContentIdentity:
    """Build the exact stable dataset-content document from unique logical rows."""

    if isinstance(records, (str, bytes, bytearray)) or not isinstance(
        records, Iterable
    ):
        raise TypeError("records must be an iterable of normalized rows")
    validate_registry_id(strategy_adapter_id)
    validate_registry_id(provider_adapter_id)
    for value, field_name in (
        (data_requirements_id, "data_requirements_id"),
        (request_lock_id, "request_lock_id"),
        (instrument_set_id, "instrument_set_id"),
    ):
        require_sha256(value, field_name=field_name)

    def ordered_records() -> Iterator[NormalizedBarRecord]:
        if type(records) in (tuple, list):
            snapshots = [_snapshot_record(record) for record in records]
            snapshots.sort(
                key=lambda record: (
                    record.bar.instrument_id.encode("utf-8"),
                    int(record.bar.bar_interval_ns),
                    int(record.bar.source_open_ns),
                )
            )
            yield from snapshots
            return
        for candidate in records:
            yield _snapshot_record(candidate)

    state: dict[str, object] | None = None
    previous_series: tuple[bytes, int] | None = None
    series_documents: list[dict[str, object]] = []

    def finish_series() -> None:
        nonlocal state
        if state is None:
            return
        digest = state["digest"]
        if not isinstance(digest, type(hashlib.sha256())):
            raise AssertionError("dataset series digest state is invalid")
        count = state["row_count"]
        if type(count) is not int:
            raise AssertionError("dataset series count state is invalid")
        series_documents.append(
            {
                "instrument_id": state["instrument_id"],
                "bar_interval_ns": str(state["duration"]),
                "row_count": count,
                "first_source_open_ns": str(state["first_open"]),
                "last_source_open_ns": str(state["last_open"]),
                "row_stream_sha256": digest.hexdigest(),
            }
        )
        state = None

    total = 0
    for record in ordered_records():
        bar = record.bar
        if bar.data_requirements_id != data_requirements_id:
            raise ValueError("normalized row data-requirements identity mismatch")
        if bar.provider_adapter_id != provider_adapter_id:
            raise ValueError("normalized row provider identity mismatch")
        series_key = (bar.instrument_id.encode("utf-8"), int(bar.bar_interval_ns))
        opened = int(bar.source_open_ns)
        if state is None or series_key != state["series_key"]:
            finish_series()
            if previous_series is not None and series_key <= previous_series:
                raise ValueError("records are not in canonical series order")
            previous_series = series_key
            state = {
                "series_key": series_key,
                "instrument_id": bar.instrument_id,
                "duration": int(bar.bar_interval_ns),
                "row_count": 0,
                "first_open": opened,
                "last_open": opened,
                "digest": hashlib.sha256(b"nt-v4-validation-row-stream/v1\0"),
            }
        elif opened <= int(state["last_open"]):
            raise ValueError(
                f"duplicate or out-of-order normalized row key: {bar.row_key}"
            )
        row_bytes = normalized_bar_bytes(bar)
        digest = state["digest"]
        if not isinstance(digest, type(hashlib.sha256())):
            raise AssertionError("dataset series digest state is invalid")
        digest.update(len(row_bytes).to_bytes(8, "big"))
        digest.update(row_bytes)
        state["row_count"] = int(state["row_count"]) + 1
        state["last_open"] = opened
        total += 1
    finish_series()
    if total == 0:
        raise ValueError("dataset content requires at least one normalized row")

    document: dict[str, object] = {
        "schema_version": DATASET_CONTENT_SCHEMA_VERSION,
        "strategy_adapter_id": strategy_adapter_id,
        "provider_adapter_id": provider_adapter_id,
        "data_requirements_id": data_requirements_id,
        "request_lock_id": request_lock_id,
        "normalized_row_schema_version": NORMALIZED_BAR_SCHEMA_VERSION,
        "instrument_set_id": instrument_set_id,
        "series": series_documents,
    }
    document_bytes = canonical_json_bytes(document)
    return DatasetContentIdentity(
        _document_bytes=document_bytes,
        dataset_content_id=_literal_document_id(
            DATASET_CONTENT_SCHEMA_VERSION,
            document,
        ),
    )


__all__ = [
    "DATASET_CONTENT_SCHEMA_VERSION",
    "DatasetContentIdentity",
    "DeduplicatedRecords",
    "IdenticalLogicalOverlap",
    "build_dataset_content",
    "deduplicate_normalized_records",
    "hash_normalized_series",
    "normalized_bar_bytes",
]
