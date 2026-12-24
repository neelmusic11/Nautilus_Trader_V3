"""Canonical tagged trace assembly and fail-closed artifact validation."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

from .adapters import ObservationBinding
from .canonical import canonical_json_bytes, load_json_strict
from .contracts import (
    ActorStageTraceRecord,
    EvaluationId,
    LifecycleEventContext,
    LifecycleEventTraceRecord,
    ObservationEnvelope,
    TraceEnvelope,
    TraceRecordSchema,
    parse_trace_record,
    trace_record_to_dict,
    validate_trace_record,
)
from .observer import BoundObservationCollector


TRACE_ARTIFACT_SCHEMA_VERSION = "nt-v4-validation-trace-artifact/v1"
STREAMING_TRACE_MANIFEST_SCHEMA_VERSION = "nt-v4-validation-trace-stream-manifest/v1"
STREAMING_TRACE_MAX_MANIFEST_BYTES = 128 * 1024 * 1024
STREAMING_TRACE_MAX_SEGMENT_COUNT = 262_144
STREAMING_TRACE_MAX_SEGMENT_RECORDS = 65_536
STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES = 72 * 1024 * 1024
STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES = 64 * 1024 * 1024

_STREAM_MEMBER_FORMAT = "canonical-json-lines/v1"
_STREAM_MANIFEST_NAME = "manifest.json"
_STREAM_COMPRESSION_LEVEL = 9
_STREAM_IO_CHUNK_BYTES = 1024 * 1024
_STREAM_SEGMENT_NAME_RE = re.compile(r"(?P<ordinal>[0-9]{8})-[0-9a-f]{64}\.jsonl\.gz\Z")
_TRACE_PREFIX = b'{"records":['
_TRACE_SUFFIX = (
    b'],"schema_version":' + canonical_json_bytes(TRACE_ARTIFACT_SCHEMA_VERSION) + b"}"
)
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")

_LIFECYCLE_PAYLOAD_SCHEMAS = (
    ("configuration", "nt-v4-configuration-event/v1"),
    ("subscription", "nt-v4-subscription-event/v1"),
    ("order", "nt-v4-order-event/v1"),
    ("fill", "nt-v4-fill-event/v1"),
    ("position", "nt-v4-position-event/v1"),
    ("accounting", "nt-v4-accounting-event/v1"),
    ("recovery", "nt-v4-recovery-event/v1"),
)


def evaluation_reference(evaluation_id: EvaluationId) -> str:
    if type(evaluation_id) is not EvaluationId:
        raise TypeError("evaluation_id must be an exact EvaluationId")
    digest = hashlib.sha256(
        canonical_json_bytes(
            {
                "schema_version": "nt-v4-evaluation-reference/v1",
                "evaluation_id": evaluation_id.to_dict(),
            }
        )
    ).hexdigest()
    return f"evaluation:{digest}"


def trace_schemas_for_binding(
    binding: ObservationBinding,
) -> tuple[TraceRecordSchema, ...]:
    if type(binding) is not ObservationBinding:
        raise TypeError("binding must be an exact ObservationBinding")
    actor_payload_schemas: dict[str, str] = {}
    for stage in binding.stages:
        previous = actor_payload_schemas.setdefault(
            stage.component_kind, stage.output_payload_schema_version
        )
        if previous != stage.output_payload_schema_version:
            raise ValueError(
                "one actor record_type cannot have multiple payload schemas"
            )
    actor = tuple(
        TraceRecordSchema(
            record_type=record_type,
            record_variant="actor_stage",
            payload_schema_version=payload_schema,
        )
        for record_type, payload_schema in actor_payload_schemas.items()
    )
    lifecycle = tuple(
        TraceRecordSchema(
            record_type=record_type,
            record_variant="lifecycle_event",
            payload_schema_version=payload_schema,
        )
        for record_type, payload_schema in _LIFECYCLE_PAYLOAD_SCHEMAS
    )
    return actor + lifecycle


def _require_schema_inventory(
    binding: ObservationBinding,
    schemas: Sequence[TraceRecordSchema],
) -> tuple[TraceRecordSchema, ...]:
    if type(schemas) not in (list, tuple):
        raise TypeError("schemas must be an exact sequence")
    frozen = tuple(schemas)
    if any(type(item) is not TraceRecordSchema for item in frozen):
        raise TypeError("schemas must contain exact TraceRecordSchema values")
    if frozen != trace_schemas_for_binding(binding):
        raise ValueError("trace schema inventory does not match adapter binding")
    return frozen


@dataclass(frozen=True, slots=True)
class TraceArtifact:
    canonical_bytes: bytes
    sha256: str
    record_count: int

    def __post_init__(self) -> None:
        if type(self.canonical_bytes) is not bytes:
            raise TypeError("canonical_bytes must be exact bytes")
        if self.sha256 != hashlib.sha256(self.canonical_bytes).hexdigest():
            raise ValueError("trace artifact SHA-256 mismatch")
        if type(self.record_count) is not int or self.record_count < 0:
            raise ValueError("record_count must be a nonnegative integer")


def _require_count(value: object, field_name: str, *, positive: bool = False) -> int:
    if type(value) is not int or value < (1 if positive else 0):
        qualifier = "positive" if positive else "nonnegative"
        raise ValueError(f"{field_name} must be a {qualifier} integer")
    return value


def _require_sha256(value: object, field_name: str) -> str:
    if type(value) is not str or _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{field_name} must be a lowercase SHA-256")
    return value


def _binding_sha256(binding: ObservationBinding) -> str:
    return hashlib.sha256(canonical_json_bytes(binding.to_dict())).hexdigest()


def _stream_limits_payload(
    *,
    segment_count_limit: int,
    segment_record_limit: int,
    segment_uncompressed_limit: int,
) -> dict[str, int]:
    return {
        "segment_count_limit": segment_count_limit,
        "segment_record_limit": segment_record_limit,
        "segment_uncompressed_limit": segment_uncompressed_limit,
        "supported_manifest_bytes": STREAMING_TRACE_MAX_MANIFEST_BYTES,
        "supported_maximum_segment_count": STREAMING_TRACE_MAX_SEGMENT_COUNT,
        "supported_maximum_segment_records": STREAMING_TRACE_MAX_SEGMENT_RECORDS,
        "supported_segment_compressed_bytes": (
            STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES
        ),
        "supported_segment_uncompressed_bytes": (
            STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES
        ),
        "supported_reconstructed_trace_bytes": (
            STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES
        ),
    }


def _stream_limits_dict(
    *,
    segment_count_limit: int,
    segment_record_limit: int,
    segment_uncompressed_limit: int,
) -> dict[str, object]:
    payload = _stream_limits_payload(
        segment_count_limit=segment_count_limit,
        segment_record_limit=segment_record_limit,
        segment_uncompressed_limit=segment_uncompressed_limit,
    )
    return {
        **payload,
        "sha256": hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
    }


def _deterministic_gzip(document: bytes) -> bytes:
    target = io.BytesIO()
    with gzip.GzipFile(
        filename="",
        mode="wb",
        compresslevel=_STREAM_COMPRESSION_LEVEL,
        fileobj=target,
        mtime=0,
    ) as stream:
        stream.write(document)
    return target.getvalue()


@dataclass(frozen=True, slots=True)
class TraceSegmentManifest:
    ordinal: int
    file_name: str
    record_count: int
    trace_sequence_start: int
    trace_sequence_end_exclusive: int
    uncompressed_size: int
    uncompressed_sha256: str
    compressed_size: int
    compressed_sha256: str

    def __post_init__(self) -> None:
        _require_count(self.ordinal, "segment ordinal")
        _require_count(self.record_count, "segment record_count", positive=True)
        _require_count(self.trace_sequence_start, "segment trace_sequence_start")
        _require_count(
            self.trace_sequence_end_exclusive,
            "segment trace_sequence_end_exclusive",
        )
        if (
            self.trace_sequence_end_exclusive - self.trace_sequence_start
            != self.record_count
        ):
            raise ValueError("segment trace sequence range does not match record_count")
        _require_count(
            self.uncompressed_size, "segment uncompressed_size", positive=True
        )
        _require_count(self.compressed_size, "segment compressed_size", positive=True)
        if self.uncompressed_size > STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES:
            raise ValueError("segment exceeds supported uncompressed size ceiling")
        if self.compressed_size > STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES:
            raise ValueError("segment exceeds supported compressed size ceiling")
        _require_sha256(self.uncompressed_sha256, "segment uncompressed_sha256")
        _require_sha256(self.compressed_sha256, "segment compressed_sha256")
        expected_name = f"{self.ordinal:08d}-{self.compressed_sha256}.jsonl.gz"
        if self.file_name != expected_name:
            raise ValueError("segment file_name is not ordered and content-addressed")

    def to_dict(self) -> dict[str, object]:
        return {
            "ordinal": self.ordinal,
            "file_name": self.file_name,
            "record_count": self.record_count,
            "trace_sequence_start": self.trace_sequence_start,
            "trace_sequence_end_exclusive": self.trace_sequence_end_exclusive,
            "uncompressed_size": self.uncompressed_size,
            "uncompressed_sha256": self.uncompressed_sha256,
            "compressed_size": self.compressed_size,
            "compressed_sha256": self.compressed_sha256,
        }


@dataclass(frozen=True, slots=True)
class StreamingTraceManifest:
    observation_binding_sha256: str
    trace_schemas: tuple[TraceRecordSchema, ...]
    segment_count_limit: int
    segment_record_limit: int
    segment_uncompressed_limit: int
    record_count: int
    evaluation_count: int
    canonical_trace_size: int
    canonical_trace_sha256: str
    segments: tuple[TraceSegmentManifest, ...]

    def __post_init__(self) -> None:
        _require_sha256(
            self.observation_binding_sha256,
            "manifest observation_binding_sha256",
        )
        if type(self.trace_schemas) is not tuple or any(
            type(item) is not TraceRecordSchema for item in self.trace_schemas
        ):
            raise TypeError("manifest trace_schemas must be exact schema values")
        _require_count(
            self.segment_count_limit,
            "manifest segment_count_limit",
            positive=True,
        )
        _require_count(
            self.segment_record_limit,
            "manifest segment_record_limit",
            positive=True,
        )
        _require_count(
            self.segment_uncompressed_limit,
            "manifest segment_uncompressed_limit",
            positive=True,
        )
        if self.segment_count_limit > STREAMING_TRACE_MAX_SEGMENT_COUNT:
            raise ValueError("manifest segment_count_limit exceeds supported ceiling")
        if self.segment_record_limit > STREAMING_TRACE_MAX_SEGMENT_RECORDS:
            raise ValueError("manifest segment_record_limit exceeds supported ceiling")
        if (
            self.segment_uncompressed_limit
            > STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES
        ):
            raise ValueError(
                "manifest segment_uncompressed_limit exceeds supported ceiling"
            )
        _require_count(self.record_count, "manifest record_count")
        _require_count(self.evaluation_count, "manifest evaluation_count")
        _require_count(self.canonical_trace_size, "manifest canonical_trace_size")
        _require_sha256(
            self.canonical_trace_sha256,
            "manifest canonical_trace_sha256",
        )
        if type(self.segments) is not tuple or any(
            type(item) is not TraceSegmentManifest for item in self.segments
        ):
            raise TypeError("manifest segments must be exact segment values")
        if len(self.segments) > self.segment_count_limit:
            raise ValueError("manifest exceeds segment count limit")
        next_sequence = 0
        total_records = 0
        for ordinal, segment in enumerate(self.segments):
            if segment.ordinal != ordinal:
                raise ValueError("manifest segment ordinal is not contiguous")
            if segment.trace_sequence_start != next_sequence:
                raise ValueError("manifest segment sequence ranges are not contiguous")
            if segment.record_count > self.segment_record_limit:
                raise ValueError("segment record_count exceeds manifest limit")
            if segment.uncompressed_size > self.segment_uncompressed_limit:
                raise ValueError("segment uncompressed size exceeds manifest limit")
            if (
                segment.uncompressed_size
                > STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES
            ):
                raise ValueError("segment exceeds supported uncompressed size ceiling")
            if segment.compressed_size > STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES:
                raise ValueError("segment exceeds supported compressed size ceiling")
            next_sequence = segment.trace_sequence_end_exclusive
            total_records += segment.record_count
        if total_records != self.record_count or next_sequence != self.record_count:
            raise ValueError("manifest segments do not cover the complete record count")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": STREAMING_TRACE_MANIFEST_SCHEMA_VERSION,
            "trace_artifact_schema_version": TRACE_ARTIFACT_SCHEMA_VERSION,
            "observation_binding_sha256": self.observation_binding_sha256,
            "trace_schemas": [item.to_dict() for item in self.trace_schemas],
            "limits": _stream_limits_dict(
                segment_count_limit=self.segment_count_limit,
                segment_record_limit=self.segment_record_limit,
                segment_uncompressed_limit=self.segment_uncompressed_limit,
            ),
            "compression": {
                "algorithm": "gzip",
                "compresslevel": _STREAM_COMPRESSION_LEVEL,
                "mtime": 0,
                "original_filename": "",
                "member_format": _STREAM_MEMBER_FORMAT,
            },
            "record_count": self.record_count,
            "evaluation_count": self.evaluation_count,
            "trace_sequence_range": {
                "start": 0,
                "end_exclusive": self.record_count,
            },
            "segments": [item.to_dict() for item in self.segments],
            "canonical_trace_size": self.canonical_trace_size,
            "canonical_trace_sha256": self.canonical_trace_sha256,
        }


@dataclass(frozen=True, slots=True)
class StreamingTraceArtifact:
    manifest: StreamingTraceManifest
    manifest_bytes: bytes
    manifest_sha256: str
    output_directory: Path | None

    def __post_init__(self) -> None:
        if type(self.manifest) is not StreamingTraceManifest:
            raise TypeError("manifest must be an exact StreamingTraceManifest")
        if type(self.manifest_bytes) is not bytes:
            raise TypeError("manifest_bytes must be exact bytes")
        if canonical_json_bytes(self.manifest.to_dict()) != self.manifest_bytes:
            raise ValueError("manifest bytes do not match manifest")
        if hashlib.sha256(self.manifest_bytes).hexdigest() != self.manifest_sha256:
            raise ValueError("streaming trace manifest SHA-256 mismatch")


@dataclass(frozen=True, slots=True)
class TraceSegmentFloorMeasurement:
    ordinal: int
    compressed_size: int
    compressed_sha256: str
    current_free_bytes: int
    projected_free_after_bytes: int

    def to_dict(self) -> dict[str, object]:
        return {
            "ordinal": self.ordinal,
            "compressed_size": str(self.compressed_size),
            "compressed_sha256": self.compressed_sha256,
            "current_free_bytes": str(self.current_free_bytes),
            "projected_free_after_bytes": str(self.projected_free_after_bytes),
        }


def _task_root_free_bytes(root: Path, identity: tuple[int, int]) -> int:
    flags = os.O_RDONLY | os.O_DIRECTORY
    flags |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(root, flags)
    try:
        current = os.fstat(descriptor)
        if (current.st_dev, current.st_ino) != identity:
            raise RuntimeError("trace task-root identity changed")
        filesystem = os.fstatvfs(descriptor)
        return filesystem.f_bavail * filesystem.f_frsize
    finally:
        os.close(descriptor)


class TraceSegmentFloorGate:
    """Task-root and ledger-bound floor checks for exact trace members."""

    __slots__ = (
        "_data_identity_sha256",
        "_measurements",
        "_minimum_free_bytes",
        "_preflight_result_sha256",
        "_sealed",
        "_source_identity_sha256",
        "_task_root",
        "_task_root_identity",
    )

    def __init__(
        self,
        *,
        task_root: Path,
        minimum_free_bytes: int,
        preflight_result_sha256: str,
        source_identity_sha256: str,
        data_identity_sha256: str,
    ) -> None:
        if not isinstance(task_root, Path):
            raise TypeError("trace task_root must be pathlib.Path")
        if task_root.is_symlink() or not task_root.is_dir():
            raise ValueError("trace task_root must be a regular directory")
        canonical_root = task_root.resolve(strict=True)
        task_stat = canonical_root.stat(follow_symlinks=False)
        self._task_root = canonical_root
        self._task_root_identity = (task_stat.st_dev, task_stat.st_ino)
        self._minimum_free_bytes = _require_count(
            minimum_free_bytes,
            "trace minimum_free_bytes",
        )
        self._preflight_result_sha256 = _require_sha256(
            preflight_result_sha256,
            "trace preflight result SHA-256",
        )
        self._source_identity_sha256 = _require_sha256(
            source_identity_sha256,
            "trace source identity SHA-256",
        )
        self._data_identity_sha256 = _require_sha256(
            data_identity_sha256,
            "trace data identity SHA-256",
        )
        self._measurements: list[TraceSegmentFloorMeasurement] = []
        self._sealed = False

    def require_output_directory(self, output_directory: Path) -> None:
        if not isinstance(output_directory, Path):
            raise TypeError("trace output_directory must be pathlib.Path")
        try:
            relative = output_directory.relative_to(self._task_root)
        except ValueError as exc:
            raise ValueError("trace output_directory escapes the task root") from exc
        if any(part in ("", ".", "..") for part in relative.parts):
            raise ValueError("trace output_directory escapes the task root")
        parent = output_directory.parent
        if parent.is_symlink() or not parent.is_dir():
            raise ValueError("trace output_directory parent is unsafe")
        current = self._task_root
        for part in relative.parts[:-1]:
            current = current / part
            if current.is_symlink() or not current.is_dir():
                raise ValueError("trace output_directory parent is unsafe")
        canonical_parent = parent.resolve(strict=True)
        try:
            canonical_parent.relative_to(self._task_root)
        except ValueError as exc:
            raise ValueError("trace output_directory escapes the task root") from exc
        parent_stat = canonical_parent.stat(follow_symlinks=False)
        if parent_stat.st_dev != self._task_root_identity[0]:
            raise ValueError("trace output_directory is on another device")

    def check_segment(
        self,
        *,
        ordinal: int,
        compressed_size: int,
        compressed_sha256: str,
    ) -> None:
        if self._sealed:
            raise RuntimeError("trace segment floor gate is already sealed")
        expected_ordinal = len(self._measurements)
        if _require_count(ordinal, "trace segment ordinal") != expected_ordinal:
            raise ValueError("trace segment floor gate ordinal is not contiguous")
        size = _require_count(
            compressed_size,
            "trace segment compressed size",
            positive=True,
        )
        digest = _require_sha256(
            compressed_sha256,
            "trace segment compressed SHA-256",
        )
        current = _task_root_free_bytes(
            self._task_root,
            self._task_root_identity,
        )
        _require_count(current, "trace task-root free bytes")
        projected = current - size
        if projected < self._minimum_free_bytes:
            raise RuntimeError("trace segment would cross the free-space floor")
        self._measurements.append(
            TraceSegmentFloorMeasurement(
                ordinal=ordinal,
                compressed_size=size,
                compressed_sha256=digest,
                current_free_bytes=current,
                projected_free_after_bytes=projected,
            )
        )

    def seal(self, manifest: StreamingTraceManifest) -> None:
        if self._sealed:
            raise RuntimeError("trace segment floor gate is already sealed")
        if type(manifest) is not StreamingTraceManifest:
            raise TypeError("trace floor manifest must be exact")
        if len(self._measurements) != len(manifest.segments):
            raise RuntimeError("trace floor measurements do not cover the manifest")
        for measurement, segment in zip(
            self._measurements,
            manifest.segments,
            strict=True,
        ):
            if (
                measurement.ordinal != segment.ordinal
                or measurement.compressed_size != segment.compressed_size
                or measurement.compressed_sha256 != segment.compressed_sha256
            ):
                raise RuntimeError("trace floor measurement differs from the manifest")
        self._sealed = True

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": "nt-v4-trace-segment-floor-gate/v1",
            "task_root_device": str(self._task_root_identity[0]),
            "task_root_inode": str(self._task_root_identity[1]),
            "preflight_result_sha256": self._preflight_result_sha256,
            "source_identity_sha256": self._source_identity_sha256,
            "data_identity_sha256": self._data_identity_sha256,
            "minimum_free_bytes": str(self._minimum_free_bytes),
            "measurements": [item.to_dict() for item in self._measurements],
            "sealed": self._sealed,
        }


class _StreamingTraceValidator:
    """Bounded ordered validation with a task-owned causal-reference index."""

    def __init__(self, binding: ObservationBinding, database_path: Path) -> None:
        self._binding = binding
        self._database = sqlite3.connect(database_path)
        self._database.execute(
            "CREATE TABLE known_evaluations (reference TEXT PRIMARY KEY)"
        )
        self._current_evaluation: EvaluationId | None = None
        self._current_causation_id: str | None = None
        self._current_input_digest: str | None = None
        self._next_stage_ordinal = 0
        self._next_evaluation_ordinal = 0
        self._next_actor_sequence = 0
        self._next_event_ordinal = 0

    @property
    def evaluation_count(self) -> int:
        return self._next_evaluation_ordinal

    def observe_actor(self, value: object) -> ObservationEnvelope:
        if type(value) is ObservationEnvelope:
            record = value
        else:
            to_dict = getattr(value, "to_dict", None)
            if not callable(to_dict):
                raise TypeError("actor observation must provide to_dict()")
            raw = to_dict()
            if type(raw) is not dict:
                raise TypeError(
                    "actor observation to_dict() must return an exact object"
                )
            record = ObservationEnvelope.from_dict(raw)
        if record.trace_sequence != self._next_actor_sequence:
            raise ValueError("observation trace_sequence is not contiguous")
        evaluation = record.evaluation_id
        if self._current_evaluation is None:
            if self._next_stage_ordinal != 0:
                raise ValueError("missing actor stages before next evaluation")
            if evaluation.evaluation_ordinal != self._next_evaluation_ordinal:
                raise ValueError("actor evaluation ordinal mismatch")
            self._current_evaluation = evaluation
            self._current_causation_id = record.causation_id
            self._current_input_digest = record.input_digest
        else:
            if evaluation != self._current_evaluation:
                raise ValueError("actor evaluation changed before its final stage")
            if record.causation_id != self._current_causation_id:
                raise ValueError("actor evaluation causation mismatch")
            if record.input_digest != self._current_input_digest:
                raise ValueError("actor evaluation input digest mismatch")
        if self._next_stage_ordinal >= len(self._binding.stages):
            raise ValueError("duplicate or out-of-order stage")
        if record.stage_ordinal != self._next_stage_ordinal:
            raise ValueError("duplicate or out-of-order stage")
        stage = self._binding.stages[self._next_stage_ordinal]
        if (
            record.component_kind != stage.component_kind
            or record.component_id != stage.component_id
            or record.component_version != stage.component_version
            or record.output_payload_schema_version
            != stage.output_payload_schema_version
            or record.configuration_digest != self._binding.configuration_digest
            or record.implementation_digest != self._binding.observer_source_sha256
        ):
            raise ValueError("observation binding mismatch")
        final_stage = self._next_stage_ordinal == len(self._binding.stages) - 1
        if final_stage and record.final_decision is None:
            raise ValueError("final actor stage decision is required")
        if not final_stage and record.final_decision is not None:
            raise ValueError("non-final actor stage decision must be null")
        reference = evaluation_reference(record.evaluation_id)
        self._database.execute(
            "INSERT OR IGNORE INTO known_evaluations(reference) VALUES (?)",
            (reference,),
        )
        self._next_actor_sequence += 1
        self._next_stage_ordinal += 1
        if final_stage:
            self._next_stage_ordinal = 0
            self._next_evaluation_ordinal += 1
            self._current_evaluation = None
            self._current_causation_id = None
            self._current_input_digest = None
        return record

    def observe_lifecycle(self, context: LifecycleEventContext) -> None:
        if context.event_ordinal != self._next_event_ordinal:
            raise ValueError("lifecycle event_ordinal is not contiguous")
        if context.causal_evaluation_id is not None:
            found = self._database.execute(
                "SELECT 1 FROM known_evaluations WHERE reference = ?",
                (context.causal_evaluation_id,),
            ).fetchone()
            if found is None:
                raise ValueError("unknown causal_evaluation_id")
        self._next_event_ordinal += 1

    def observe_trace_record(
        self,
        record: ActorStageTraceRecord | LifecycleEventTraceRecord,
    ) -> None:
        if type(record) is ActorStageTraceRecord:
            self.observe_actor(
                replace(
                    record.stage_context,
                    trace_sequence=self._next_actor_sequence,
                )
            )
        else:
            self.observe_lifecycle(record.event_context)

    def finalize(self) -> None:
        if self._next_stage_ordinal != 0 or self._current_evaluation is not None:
            raise ValueError("missing actor stages at observation finalization")

    def close(self) -> None:
        self._database.close()


class StreamingTraceWriter:
    """Validate and emit a canonical trace as bounded deterministic members."""

    def __init__(
        self,
        binding: ObservationBinding,
        schemas: Sequence[TraceRecordSchema],
        *,
        output_directory: Path | None,
        digest_only: bool = False,
        segment_count_limit: int = STREAMING_TRACE_MAX_SEGMENT_COUNT,
        segment_record_limit: int = 1024,
        segment_uncompressed_limit: int = 8 * 1024 * 1024,
        free_space_callback: Callable[[], int] | None = None,
        minimum_free_bytes: int | None = None,
        segment_floor_gate: TraceSegmentFloorGate | None = None,
    ) -> None:
        if type(binding) is not ObservationBinding:
            raise TypeError("binding must be an exact ObservationBinding")
        self._binding = binding
        self._schemas = _require_schema_inventory(binding, schemas)
        _require_count(segment_count_limit, "segment_count_limit", positive=True)
        _require_count(segment_record_limit, "segment_record_limit", positive=True)
        _require_count(
            segment_uncompressed_limit,
            "segment_uncompressed_limit",
            positive=True,
        )
        if segment_count_limit > STREAMING_TRACE_MAX_SEGMENT_COUNT:
            raise ValueError("segment_count_limit exceeds supported ceiling")
        if segment_record_limit > STREAMING_TRACE_MAX_SEGMENT_RECORDS:
            raise ValueError("segment_record_limit exceeds supported ceiling")
        if segment_uncompressed_limit > STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES:
            raise ValueError("segment_uncompressed_limit exceeds supported ceiling")
        if type(digest_only) is not bool:
            raise TypeError("digest_only must be an exact boolean")
        if digest_only != (output_directory is None):
            raise ValueError(
                "digest_only must be true exactly when output_directory is null"
            )
        if (free_space_callback is None) != (minimum_free_bytes is None):
            raise ValueError(
                "free_space_callback and minimum_free_bytes must be supplied together"
            )
        if free_space_callback is not None and not callable(free_space_callback):
            raise TypeError("free_space_callback must be callable")
        if minimum_free_bytes is not None:
            _require_count(minimum_free_bytes, "minimum_free_bytes")
        if segment_floor_gate is not None:
            if type(segment_floor_gate) is not TraceSegmentFloorGate:
                raise TypeError("segment_floor_gate must be exact")
            if free_space_callback is not None or minimum_free_bytes is not None:
                raise ValueError(
                    "segment_floor_gate cannot be combined with the legacy floor check"
                )
            if digest_only:
                raise ValueError(
                    "digest-only traces cannot consume a storage floor gate"
                )
            assert isinstance(output_directory, Path)
            segment_floor_gate.require_output_directory(output_directory)
        self._output_directory = output_directory
        self._digest_only = digest_only
        self._segment_count_limit = segment_count_limit
        self._segment_record_limit = segment_record_limit
        self._segment_uncompressed_limit = segment_uncompressed_limit
        self._free_space_callback = free_space_callback
        self._minimum_free_bytes = minimum_free_bytes
        self._segment_floor_gate = segment_floor_gate
        self._closed = False
        self._segments: list[TraceSegmentManifest] = []
        self._segment_buffer = bytearray()
        self._segment_record_count = 0
        self._record_count = 0
        self._canonical_size = len(_TRACE_PREFIX)
        self._canonical_hasher = hashlib.sha256()
        self._canonical_hasher.update(_TRACE_PREFIX)
        self._state_directory: Path
        self._staging_directory: Path | None = None
        if digest_only:
            self._state_directory = Path(tempfile.mkdtemp(prefix="ntv4-trace-digest-"))
        else:
            if not isinstance(output_directory, Path):
                raise TypeError("output_directory must be a pathlib.Path")
            parent = output_directory.parent
            if not parent.is_dir():
                raise ValueError("output_directory parent must already exist")
            if output_directory.exists():
                raise FileExistsError(output_directory)
            self._staging_directory = Path(
                tempfile.mkdtemp(
                    prefix=f".{output_directory.name}.staging-",
                    dir=parent,
                )
            )
            self._state_directory = self._staging_directory
        self._validator = _StreamingTraceValidator(
            binding,
            self._state_directory / "validation.sqlite3",
        )

    @property
    def next_trace_sequence(self) -> int:
        return self._record_count

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("streaming trace writer is finalized")

    def _cleanup(self) -> None:
        try:
            self._validator.close()
        finally:
            if self._state_directory.exists():
                shutil.rmtree(self._state_directory)

    def _abort(self) -> None:
        if not self._closed:
            self._closed = True
            self._cleanup()

    def _append_record(
        self,
        record: ActorStageTraceRecord | LifecycleEventTraceRecord,
    ) -> None:
        validate_trace_record(record, self._schemas)
        document = canonical_json_bytes(trace_record_to_dict(record))
        line = document + b"\n"
        if len(line) > self._segment_uncompressed_limit:
            raise ValueError("one trace record exceeds segment_uncompressed_limit")
        if self._segment_buffer and (
            self._segment_record_count >= self._segment_record_limit
            or len(self._segment_buffer) + len(line) > self._segment_uncompressed_limit
        ):
            self._flush_segment()
        if (
            not self._segment_buffer
            and len(self._segments) >= self._segment_count_limit
        ):
            raise RuntimeError("streaming trace segment count limit exceeded")
        self._segment_buffer.extend(line)
        self._segment_record_count += 1
        if self._record_count:
            self._canonical_hasher.update(b",")
            self._canonical_size += 1
        self._canonical_hasher.update(document)
        self._canonical_size += len(document)
        self._record_count += 1
        if (
            self._segment_record_count >= self._segment_record_limit
            or len(self._segment_buffer) >= self._segment_uncompressed_limit
        ):
            self._flush_segment()

    def _flush_segment(self) -> None:
        if not self._segment_buffer:
            return
        if len(self._segments) >= self._segment_count_limit:
            raise RuntimeError("streaming trace segment count limit exceeded")
        uncompressed = bytes(self._segment_buffer)
        compressed = _deterministic_gzip(uncompressed)
        if len(compressed) > STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES:
            raise RuntimeError(
                "trace segment exceeds supported compressed size ceiling"
            )
        ordinal = len(self._segments)
        compressed_sha256 = hashlib.sha256(compressed).hexdigest()
        if self._segment_floor_gate is not None:
            self._segment_floor_gate.check_segment(
                ordinal=ordinal,
                compressed_size=len(compressed),
                compressed_sha256=compressed_sha256,
            )
        elif self._free_space_callback is not None:
            free_bytes = self._free_space_callback()
            _require_count(free_bytes, "free-space callback result")
            assert self._minimum_free_bytes is not None
            if free_bytes - len(compressed) < self._minimum_free_bytes:
                raise RuntimeError("trace segment would cross the free-space floor")
        file_name = f"{ordinal:08d}-{compressed_sha256}.jsonl.gz"
        start = self._record_count - self._segment_record_count
        segment = TraceSegmentManifest(
            ordinal=ordinal,
            file_name=file_name,
            record_count=self._segment_record_count,
            trace_sequence_start=start,
            trace_sequence_end_exclusive=self._record_count,
            uncompressed_size=len(uncompressed),
            uncompressed_sha256=hashlib.sha256(uncompressed).hexdigest(),
            compressed_size=len(compressed),
            compressed_sha256=compressed_sha256,
        )
        if not self._digest_only:
            assert self._staging_directory is not None
            segment_path = self._staging_directory / file_name
            with segment_path.open("xb") as stream:
                stream.write(compressed)
        self._segments.append(segment)
        self._segment_buffer.clear()
        self._segment_record_count = 0

    def append_actor_stage(
        self,
        observation: object,
        *,
        ts_event_ns: str,
        ts_init_ns: str,
        scope: str,
    ) -> ActorStageTraceRecord:
        self._ensure_open()
        try:
            source = self._validator.observe_actor(observation)
            rebound = replace(source, trace_sequence=self.next_trace_sequence)
            record = ActorStageTraceRecord(
                envelope=TraceEnvelope.create(
                    trace_sequence=self.next_trace_sequence,
                    record_type=rebound.component_kind,
                    strategy_adapter_id=self._binding.strategy_adapter_id,
                    ts_event_ns=ts_event_ns,
                    ts_init_ns=ts_init_ns,
                    scope=scope,
                    input_total_order_key=(rebound.evaluation_id.input_total_order_key),
                    causation_id=rebound.causation_id,
                    payload_schema_version=(rebound.output_payload_schema_version),
                    payload=rebound.output_payload,
                ),
                stage_context=rebound,
            )
            self._append_record(record)
            return record
        except Exception:
            self._abort()
            raise

    def append_lifecycle_event(
        self,
        *,
        record_type: str,
        ts_event_ns: str,
        ts_init_ns: str,
        scope: str,
        input_total_order_key: Sequence[str] | None,
        causation_id: str | None,
        payload_schema_version: str,
        payload: Mapping[str, object],
        event_id: str,
        event_ordinal: int,
        causal_evaluation_id: str | None,
    ) -> LifecycleEventTraceRecord:
        self._ensure_open()
        try:
            context = LifecycleEventContext(
                event_id=event_id,
                event_ordinal=event_ordinal,
                causal_evaluation_id=causal_evaluation_id,
            )
            self._validator.observe_lifecycle(context)
            record = LifecycleEventTraceRecord(
                envelope=TraceEnvelope.create(
                    trace_sequence=self.next_trace_sequence,
                    record_type=record_type,
                    strategy_adapter_id=self._binding.strategy_adapter_id,
                    ts_event_ns=ts_event_ns,
                    ts_init_ns=ts_init_ns,
                    scope=scope,
                    input_total_order_key=input_total_order_key,
                    causation_id=causation_id,
                    payload_schema_version=payload_schema_version,
                    payload=payload,
                ),
                event_context=context,
            )
            self._append_record(record)
            return record
        except Exception:
            self._abort()
            raise

    def finalize(self) -> StreamingTraceArtifact:
        self._ensure_open()
        try:
            self._validator.finalize()
            self._flush_segment()
            self._canonical_hasher.update(_TRACE_SUFFIX)
            self._canonical_size += len(_TRACE_SUFFIX)
            manifest = StreamingTraceManifest(
                observation_binding_sha256=_binding_sha256(self._binding),
                trace_schemas=self._schemas,
                segment_count_limit=self._segment_count_limit,
                segment_record_limit=self._segment_record_limit,
                segment_uncompressed_limit=self._segment_uncompressed_limit,
                record_count=self._record_count,
                evaluation_count=self._validator.evaluation_count,
                canonical_trace_size=self._canonical_size,
                canonical_trace_sha256=self._canonical_hasher.hexdigest(),
                segments=tuple(self._segments),
            )
            if self._segment_floor_gate is not None:
                self._segment_floor_gate.seal(manifest)
            manifest_bytes = canonical_json_bytes(manifest.to_dict())
            if len(manifest_bytes) > STREAMING_TRACE_MAX_MANIFEST_BYTES:
                raise RuntimeError("streaming trace manifest byte ceiling exceeded")
            artifact = StreamingTraceArtifact(
                manifest=manifest,
                manifest_bytes=manifest_bytes,
                manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
                output_directory=self._output_directory,
            )
            self._validator.close()
            database_path = self._state_directory / "validation.sqlite3"
            database_path.unlink()
            if self._digest_only:
                self._state_directory.rmdir()
            else:
                assert self._staging_directory is not None
                assert self._output_directory is not None
                with (self._staging_directory / _STREAM_MANIFEST_NAME).open(
                    "xb"
                ) as stream:
                    stream.write(manifest_bytes)
                os.replace(self._staging_directory, self._output_directory)
                self._staging_directory = None
            self._closed = True
            return artifact
        except Exception:
            self._abort()
            raise


def _parse_segment_manifest(raw: object) -> TraceSegmentManifest:
    fields = {
        "ordinal",
        "file_name",
        "record_count",
        "trace_sequence_start",
        "trace_sequence_end_exclusive",
        "uncompressed_size",
        "uncompressed_sha256",
        "compressed_size",
        "compressed_sha256",
    }
    if type(raw) is not dict or set(raw) != fields:
        raise ValueError("trace segment manifest fields mismatch")
    return TraceSegmentManifest(
        ordinal=_require_count(raw["ordinal"], "segment ordinal"),
        file_name=raw["file_name"],
        record_count=_require_count(
            raw["record_count"], "segment record_count", positive=True
        ),
        trace_sequence_start=_require_count(
            raw["trace_sequence_start"], "segment trace_sequence_start"
        ),
        trace_sequence_end_exclusive=_require_count(
            raw["trace_sequence_end_exclusive"],
            "segment trace_sequence_end_exclusive",
        ),
        uncompressed_size=_require_count(
            raw["uncompressed_size"],
            "segment uncompressed_size",
            positive=True,
        ),
        uncompressed_sha256=_require_sha256(
            raw["uncompressed_sha256"], "segment uncompressed_sha256"
        ),
        compressed_size=_require_count(
            raw["compressed_size"], "segment compressed_size", positive=True
        ),
        compressed_sha256=_require_sha256(
            raw["compressed_sha256"], "segment compressed_sha256"
        ),
    )


def _parse_stream_limits(raw: object) -> tuple[int, int, int]:
    payload_fields = {
        "segment_count_limit",
        "segment_record_limit",
        "segment_uncompressed_limit",
        "supported_manifest_bytes",
        "supported_maximum_segment_count",
        "supported_maximum_segment_records",
        "supported_segment_compressed_bytes",
        "supported_segment_uncompressed_bytes",
        "supported_reconstructed_trace_bytes",
    }
    if type(raw) is not dict or set(raw) != payload_fields | {"sha256"}:
        raise ValueError("streaming trace limits fields mismatch")
    payload = {field: raw[field] for field in payload_fields}
    expected_sha256 = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
    if raw["sha256"] != expected_sha256:
        raise ValueError("streaming trace limits binding mismatch")
    supported = {
        "supported_manifest_bytes": STREAMING_TRACE_MAX_MANIFEST_BYTES,
        "supported_maximum_segment_count": STREAMING_TRACE_MAX_SEGMENT_COUNT,
        "supported_maximum_segment_records": STREAMING_TRACE_MAX_SEGMENT_RECORDS,
        "supported_segment_compressed_bytes": (
            STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES
        ),
        "supported_segment_uncompressed_bytes": (
            STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES
        ),
        "supported_reconstructed_trace_bytes": (
            STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES
        ),
    }
    if any(raw[field] != value for field, value in supported.items()):
        raise ValueError("streaming trace supported limits mismatch")
    return (
        _require_count(
            raw["segment_count_limit"],
            "manifest segment_count_limit",
            positive=True,
        ),
        _require_count(
            raw["segment_record_limit"],
            "manifest segment_record_limit",
            positive=True,
        ),
        _require_count(
            raw["segment_uncompressed_limit"],
            "manifest segment_uncompressed_limit",
            positive=True,
        ),
    )


def _parse_streaming_manifest(document: bytes) -> StreamingTraceManifest:
    if type(document) is not bytes:
        raise TypeError("streaming trace manifest must be exact bytes")
    raw = load_json_strict(document)
    fields = {
        "schema_version",
        "trace_artifact_schema_version",
        "observation_binding_sha256",
        "trace_schemas",
        "limits",
        "compression",
        "record_count",
        "evaluation_count",
        "trace_sequence_range",
        "segments",
        "canonical_trace_size",
        "canonical_trace_sha256",
    }
    if type(raw) is not dict or set(raw) != fields:
        raise ValueError("streaming trace manifest fields mismatch")
    if canonical_json_bytes(raw) != document:
        raise ValueError("streaming trace manifest is not canonical")
    if raw["schema_version"] != STREAMING_TRACE_MANIFEST_SCHEMA_VERSION:
        raise ValueError("streaming trace manifest schema_version mismatch")
    if raw["trace_artifact_schema_version"] != TRACE_ARTIFACT_SCHEMA_VERSION:
        raise ValueError("streaming trace artifact schema_version mismatch")
    expected_compression = {
        "algorithm": "gzip",
        "compresslevel": _STREAM_COMPRESSION_LEVEL,
        "mtime": 0,
        "original_filename": "",
        "member_format": _STREAM_MEMBER_FORMAT,
    }
    if raw["compression"] != expected_compression:
        raise ValueError("streaming trace compression identity mismatch")
    schemas_raw = raw["trace_schemas"]
    if type(schemas_raw) is not list or any(
        type(item) is not dict for item in schemas_raw
    ):
        raise TypeError("streaming trace schemas must be an array of objects")
    schemas = tuple(TraceRecordSchema.from_dict(item) for item in schemas_raw)
    (
        segment_count_limit,
        segment_record_limit,
        segment_uncompressed_limit,
    ) = _parse_stream_limits(raw["limits"])
    segments_raw = raw["segments"]
    if type(segments_raw) is not list:
        raise TypeError("streaming trace segments must be an array")
    if len(segments_raw) > segment_count_limit:
        raise ValueError("streaming trace manifest exceeds segment count limit")
    sequence_range = raw["trace_sequence_range"]
    if type(sequence_range) is not dict or set(sequence_range) != {
        "start",
        "end_exclusive",
    }:
        raise ValueError("streaming trace sequence range fields mismatch")
    record_count = _require_count(raw["record_count"], "manifest record_count")
    if sequence_range != {"start": 0, "end_exclusive": record_count}:
        raise ValueError("streaming trace sequence range mismatch")
    return StreamingTraceManifest(
        observation_binding_sha256=_require_sha256(
            raw["observation_binding_sha256"],
            "manifest observation_binding_sha256",
        ),
        trace_schemas=schemas,
        segment_count_limit=segment_count_limit,
        segment_record_limit=segment_record_limit,
        segment_uncompressed_limit=segment_uncompressed_limit,
        record_count=record_count,
        evaluation_count=_require_count(
            raw["evaluation_count"], "manifest evaluation_count"
        ),
        canonical_trace_size=_require_count(
            raw["canonical_trace_size"], "manifest canonical_trace_size"
        ),
        canonical_trace_sha256=_require_sha256(
            raw["canonical_trace_sha256"],
            "manifest canonical_trace_sha256",
        ),
        segments=tuple(_parse_segment_manifest(item) for item in segments_raw),
    )


def _read_bounded_document(
    path: Path,
    *,
    maximum_bytes: int,
    description: str,
) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{description} is missing or not a regular file")
    if path.stat().st_size > maximum_bytes:
        raise ValueError(f"{description} byte ceiling exceeded")
    with path.open("rb") as stream:
        document = stream.read(maximum_bytes + 1)
    if len(document) > maximum_bytes:
        raise ValueError(f"{description} byte ceiling exceeded")
    return document


def _hash_bounded_file(
    path: Path,
    *,
    expected_bytes: int,
    maximum_bytes: int,
    description: str,
) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{description} is missing or not a regular file")
    file_size = path.stat().st_size
    if file_size > maximum_bytes:
        raise ValueError(f"{description} exceeds supported size ceiling")
    if file_size != expected_bytes:
        raise ValueError(f"{description} size mismatch")
    total = 0
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(_STREAM_IO_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > maximum_bytes:
                raise ValueError(f"{description} exceeds supported size ceiling")
            digest.update(chunk)
    if total != expected_bytes:
        raise ValueError(f"{description} size mismatch")
    return digest.hexdigest()


def _files_equal(left: Path, right: Path) -> bool:
    if left.stat().st_size != right.stat().st_size:
        return False
    with left.open("rb") as left_stream, right.open("rb") as right_stream:
        while True:
            left_chunk = left_stream.read(_STREAM_IO_CHUNK_BYTES)
            right_chunk = right_stream.read(_STREAM_IO_CHUNK_BYTES)
            if left_chunk != right_chunk:
                return False
            if not left_chunk:
                return True


def _verify_streaming_trace_artifact(
    output_directory: Path,
    *,
    binding: ObservationBinding,
    schemas: Sequence[TraceRecordSchema],
    materialize: bool,
) -> tuple[StreamingTraceManifest, bytes, bytes | None]:
    """Verify one bounded member at a time, optionally retaining canonical bytes."""

    if not isinstance(output_directory, Path):
        raise TypeError("output_directory must be a pathlib.Path")
    if type(binding) is not ObservationBinding:
        raise TypeError("binding must be an exact ObservationBinding")
    frozen_schemas = _require_schema_inventory(binding, schemas)
    manifest_path = output_directory / _STREAM_MANIFEST_NAME
    if not manifest_path.is_file():
        raise ValueError("streaming trace manifest is missing")
    manifest_bytes = _read_bounded_document(
        manifest_path,
        maximum_bytes=STREAMING_TRACE_MAX_MANIFEST_BYTES,
        description="streaming trace manifest",
    )
    manifest = _parse_streaming_manifest(manifest_bytes)
    if manifest.observation_binding_sha256 != _binding_sha256(binding):
        raise ValueError("streaming trace observation binding mismatch")
    if manifest.trace_schemas != frozen_schemas:
        raise ValueError("streaming trace schema inventory mismatch")
    expected_entry_count = len(manifest.segments) + 1
    entry_count = 0
    for entry in output_directory.iterdir():
        entry_count += 1
        segment_name = _STREAM_SEGMENT_NAME_RE.fullmatch(entry.name)
        known_name = entry.name == _STREAM_MANIFEST_NAME
        if segment_name is not None:
            ordinal = int(segment_name.group("ordinal"))
            known_name = ordinal < len(manifest.segments) and (
                entry.name == manifest.segments[ordinal].file_name
            )
        if (
            entry_count > expected_entry_count
            or not known_name
            or entry.is_symlink()
            or not entry.is_file()
        ):
            raise ValueError("streaming trace segment inventory mismatch")
    if entry_count != expected_entry_count:
        raise ValueError("streaming trace segment inventory mismatch")
    if (
        materialize
        and manifest.canonical_trace_size > STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES
    ):
        raise ValueError("streaming trace reconstruction byte ceiling exceeded")

    state_directory = Path(tempfile.mkdtemp(prefix="ntv4-trace-verify-"))
    validator = _StreamingTraceValidator(
        binding,
        state_directory / "validation.sqlite3",
    )
    canonical = bytearray(_TRACE_PREFIX) if materialize else None
    canonical_hasher = hashlib.sha256()
    canonical_hasher.update(_TRACE_PREFIX)
    canonical_size = len(_TRACE_PREFIX)
    record_count = 0
    try:
        for segment in manifest.segments:
            segment_path = output_directory / segment.file_name
            compressed_sha256 = _hash_bounded_file(
                segment_path,
                expected_bytes=segment.compressed_size,
                maximum_bytes=STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES,
                description="streaming trace segment compressed",
            )
            if compressed_sha256 != segment.compressed_sha256:
                raise ValueError("streaming trace segment compressed SHA-256 mismatch")
            canonical_member_path = state_directory / "canonical-member.jsonl.gz"
            if canonical_member_path.exists():
                canonical_member_path.unlink()
            member_count = 0
            uncompressed_size = 0
            uncompressed_hasher = hashlib.sha256()
            try:
                with (
                    segment_path.open("rb") as compressed_stream,
                    gzip.GzipFile(
                        fileobj=compressed_stream,
                        mode="rb",
                    ) as uncompressed_stream,
                    canonical_member_path.open("xb") as canonical_stream,
                    gzip.GzipFile(
                        filename="",
                        mode="wb",
                        compresslevel=_STREAM_COMPRESSION_LEVEL,
                        fileobj=canonical_stream,
                        mtime=0,
                    ) as canonical_gzip,
                ):
                    while True:
                        remaining = segment.uncompressed_size - uncompressed_size
                        line = uncompressed_stream.readline(
                            min(manifest.segment_uncompressed_limit, remaining) + 1
                        )
                        if not line:
                            break
                        uncompressed_size += len(line)
                        if uncompressed_size > segment.uncompressed_size:
                            raise ValueError(
                                "streaming trace segment uncompressed size mismatch"
                            )
                        uncompressed_hasher.update(line)
                        canonical_gzip.write(line)
                        if not line.endswith(b"\n") or line == b"\n":
                            raise ValueError(
                                "streaming trace segment record framing is malformed"
                            )
                        record_bytes = line[:-1]
                        try:
                            raw_record = load_json_strict(record_bytes)
                        except (TypeError, ValueError) as exc:
                            raise ValueError(
                                "streaming trace segment record is malformed"
                            ) from exc
                        if type(raw_record) is not dict:
                            raise TypeError(
                                "streaming trace segment record must be an object"
                            )
                        if canonical_json_bytes(raw_record) != record_bytes:
                            raise ValueError(
                                "streaming trace segment record is not canonical"
                            )
                        record = parse_trace_record(
                            raw_record,
                            registered_schemas=frozen_schemas,
                        )
                        if record.envelope.trace_sequence != record_count:
                            raise ValueError(
                                "streaming trace_sequence is not contiguous"
                            )
                        validator.observe_trace_record(record)
                        additional_canonical_bytes = len(record_bytes) + (
                            1 if record_count else 0
                        )
                        if (
                            canonical is not None
                            and canonical_size
                            + additional_canonical_bytes
                            + len(_TRACE_SUFFIX)
                            > STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES
                        ):
                            raise ValueError(
                                "streaming trace reconstruction byte ceiling exceeded"
                            )
                        if record_count:
                            canonical_hasher.update(b",")
                            canonical_size += 1
                            if canonical is not None:
                                canonical.extend(b",")
                        canonical_hasher.update(record_bytes)
                        canonical_size += len(record_bytes)
                        if canonical is not None:
                            canonical.extend(record_bytes)
                        record_count += 1
                        member_count += 1
                        if member_count > segment.record_count:
                            raise ValueError(
                                "streaming trace segment record_count mismatch"
                            )
            except (EOFError, OSError) as exc:
                raise ValueError("streaming trace segment is truncated") from exc
            if uncompressed_size != segment.uncompressed_size:
                raise ValueError("streaming trace segment uncompressed size mismatch")
            if uncompressed_hasher.hexdigest() != segment.uncompressed_sha256:
                raise ValueError(
                    "streaming trace segment uncompressed SHA-256 mismatch"
                )
            if (
                canonical_member_path.stat().st_size
                > STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES
                or not _files_equal(segment_path, canonical_member_path)
            ):
                raise ValueError("streaming trace segment compression is not canonical")
            canonical_member_path.unlink()
            if member_count != segment.record_count:
                raise ValueError("streaming trace segment record_count mismatch")
        validator.finalize()
        if validator.evaluation_count != manifest.evaluation_count:
            raise ValueError("streaming trace evaluation_count mismatch")
    finally:
        validator.close()
        shutil.rmtree(state_directory)
    canonical_hasher.update(_TRACE_SUFFIX)
    canonical_size += len(_TRACE_SUFFIX)
    if canonical is not None:
        canonical.extend(_TRACE_SUFFIX)
    if record_count != manifest.record_count:
        raise ValueError("streaming trace record_count mismatch")
    if canonical_size != manifest.canonical_trace_size:
        raise ValueError("streaming trace canonical size mismatch")
    digest = canonical_hasher.hexdigest()
    if digest != manifest.canonical_trace_sha256:
        raise ValueError("streaming trace canonical SHA-256 mismatch")
    return manifest, manifest_bytes, None if canonical is None else bytes(canonical)


def validate_streaming_trace_artifact(
    output_directory: Path,
    *,
    binding: ObservationBinding,
    schemas: Sequence[TraceRecordSchema],
) -> StreamingTraceArtifact:
    """Validate a complete streaming artifact without retaining its full trace."""

    manifest, manifest_bytes, canonical = _verify_streaming_trace_artifact(
        output_directory,
        binding=binding,
        schemas=schemas,
        materialize=False,
    )
    assert canonical is None
    return StreamingTraceArtifact(
        manifest=manifest,
        manifest_bytes=manifest_bytes,
        manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
        output_directory=output_directory,
    )


def reconstruct_streaming_trace_artifact(
    output_directory: Path,
    *,
    binding: ObservationBinding,
    schemas: Sequence[TraceRecordSchema],
) -> TraceArtifact:
    """Verify and reconstruct a small fixture trace into canonical bytes."""

    manifest, _manifest_bytes, document = _verify_streaming_trace_artifact(
        output_directory,
        binding=binding,
        schemas=schemas,
        materialize=True,
    )
    assert document is not None
    return TraceArtifact(
        canonical_bytes=document,
        sha256=manifest.canonical_trace_sha256,
        record_count=manifest.record_count,
    )


def require_streaming_trace_repeat(
    primary: StreamingTraceArtifact,
    repeat: StreamingTraceArtifact,
    *,
    primary_summary_sha256: str,
    repeat_summary_sha256: str,
) -> None:
    """Require a digest-only run to match the primary trace and manifest exactly."""

    if type(primary) is not StreamingTraceArtifact:
        raise TypeError("primary must be an exact StreamingTraceArtifact")
    if type(repeat) is not StreamingTraceArtifact:
        raise TypeError("repeat must be an exact StreamingTraceArtifact")
    if repeat.output_directory is not None:
        raise ValueError("repeat trace must be digest-only")
    _require_sha256(primary_summary_sha256, "primary_summary_sha256")
    _require_sha256(repeat_summary_sha256, "repeat_summary_sha256")
    if repeat_summary_sha256 != primary_summary_sha256:
        raise ValueError("digest-only repeat summary SHA-256 mismatch")
    if (
        repeat.manifest_sha256 != primary.manifest_sha256
        or repeat.manifest_bytes != primary.manifest_bytes
        or repeat.manifest.canonical_trace_sha256
        != primary.manifest.canonical_trace_sha256
    ):
        raise ValueError("digest-only repeat does not match primary trace")


class TraceBuilder:
    """Append actor-owned records and native lifecycle records canonically."""

    __slots__ = (
        "_binding",
        "_closed",
        "_event_ordinal",
        "_known_evaluations",
        "_observation_collector",
        "_records",
        "_schemas",
    )

    def __init__(
        self,
        binding: ObservationBinding,
        schemas: Sequence[TraceRecordSchema],
    ) -> None:
        if type(binding) is not ObservationBinding:
            raise TypeError("binding must be an exact ObservationBinding")
        self._binding = binding
        self._schemas = _require_schema_inventory(binding, schemas)
        self._observation_collector = BoundObservationCollector(binding)
        self._records: list[ActorStageTraceRecord | LifecycleEventTraceRecord] = []
        self._known_evaluations: set[str] = set()
        self._event_ordinal = 0
        self._closed = False

    @property
    def next_trace_sequence(self) -> int:
        return len(self._records)

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("trace builder is finalized")

    def append_actor_stage(
        self,
        observation: object,
        *,
        ts_event_ns: str,
        ts_init_ns: str,
        scope: str,
    ) -> ActorStageTraceRecord:
        self._ensure_open()
        self._observation_collector.observe(observation)
        source = self._observation_collector.records[-1]
        rebound = replace(source, trace_sequence=self.next_trace_sequence)
        record = ActorStageTraceRecord(
            envelope=TraceEnvelope.create(
                trace_sequence=self.next_trace_sequence,
                record_type=rebound.component_kind,
                strategy_adapter_id=self._binding.strategy_adapter_id,
                ts_event_ns=ts_event_ns,
                ts_init_ns=ts_init_ns,
                scope=scope,
                input_total_order_key=rebound.evaluation_id.input_total_order_key,
                causation_id=rebound.causation_id,
                payload_schema_version=rebound.output_payload_schema_version,
                payload=rebound.output_payload,
            ),
            stage_context=rebound,
        )
        validate_trace_record(record, self._schemas)
        self._records.append(record)
        self._known_evaluations.add(evaluation_reference(rebound.evaluation_id))
        return record

    def append_lifecycle_event(
        self,
        *,
        record_type: str,
        ts_event_ns: str,
        ts_init_ns: str,
        scope: str,
        input_total_order_key: Sequence[str] | None,
        causation_id: str | None,
        payload_schema_version: str,
        payload: Mapping[str, object],
        event_id: str,
        event_ordinal: int,
        causal_evaluation_id: str | None,
    ) -> LifecycleEventTraceRecord:
        self._ensure_open()
        if event_ordinal != self._event_ordinal:
            raise ValueError("lifecycle event_ordinal is not contiguous")
        if (
            causal_evaluation_id is not None
            and causal_evaluation_id not in self._known_evaluations
        ):
            raise ValueError("unknown causal_evaluation_id")
        record = LifecycleEventTraceRecord(
            envelope=TraceEnvelope.create(
                trace_sequence=self.next_trace_sequence,
                record_type=record_type,
                strategy_adapter_id=self._binding.strategy_adapter_id,
                ts_event_ns=ts_event_ns,
                ts_init_ns=ts_init_ns,
                scope=scope,
                input_total_order_key=input_total_order_key,
                causation_id=causation_id,
                payload_schema_version=payload_schema_version,
                payload=payload,
            ),
            event_context=LifecycleEventContext(
                event_id=event_id,
                event_ordinal=event_ordinal,
                causal_evaluation_id=causal_evaluation_id,
            ),
        )
        validate_trace_record(record, self._schemas)
        self._records.append(record)
        self._event_ordinal += 1
        return record

    def finalize(self) -> TraceArtifact:
        self._ensure_open()
        self._observation_collector.finalize()
        body = canonical_json_bytes(
            {
                "schema_version": TRACE_ARTIFACT_SCHEMA_VERSION,
                "records": [trace_record_to_dict(item) for item in self._records],
            }
        )
        self._closed = True
        return TraceArtifact(
            canonical_bytes=body,
            sha256=hashlib.sha256(body).hexdigest(),
            record_count=len(self._records),
        )


def parse_trace_artifact(
    document: bytes,
    *,
    binding: ObservationBinding,
    schemas: Sequence[TraceRecordSchema],
) -> TraceArtifact:
    if type(document) is not bytes:
        raise TypeError("trace artifact must be exact bytes")
    frozen_schemas = _require_schema_inventory(binding, schemas)
    raw = load_json_strict(document)
    if type(raw) is not dict or set(raw) != {"schema_version", "records"}:
        raise ValueError("trace artifact fields mismatch")
    if raw["schema_version"] != TRACE_ARTIFACT_SCHEMA_VERSION:
        raise ValueError("trace artifact schema_version mismatch")
    records_raw = raw["records"]
    if type(records_raw) is not list:
        raise TypeError("trace artifact records must be an array")
    if canonical_json_bytes(raw) != document:
        raise ValueError("trace artifact is not canonical")

    collector = BoundObservationCollector(binding)
    known_evaluations: set[str] = set()
    next_event_ordinal = 0
    actor_source_sequence = 0
    for sequence, item in enumerate(records_raw):
        if type(item) is not dict:
            raise TypeError("trace record must be an exact object")
        record = parse_trace_record(item, registered_schemas=frozen_schemas)
        if record.envelope.trace_sequence != sequence:
            raise ValueError("trace_sequence is not contiguous")
        if type(record) is ActorStageTraceRecord:
            source_observation = replace(
                record.stage_context,
                trace_sequence=actor_source_sequence,
            )
            collector.observe(source_observation)
            known_evaluations.add(
                evaluation_reference(source_observation.evaluation_id)
            )
            actor_source_sequence += 1
        else:
            context = record.event_context
            if context.event_ordinal != next_event_ordinal:
                raise ValueError("lifecycle event_ordinal is not contiguous")
            if (
                context.causal_evaluation_id is not None
                and context.causal_evaluation_id not in known_evaluations
            ):
                raise ValueError("unknown causal_evaluation_id")
            next_event_ordinal += 1
    collector.finalize()
    return TraceArtifact(
        canonical_bytes=document,
        sha256=hashlib.sha256(document).hexdigest(),
        record_count=len(records_raw),
    )


__all__ = [
    "STREAMING_TRACE_MAX_MANIFEST_BYTES",
    "STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES",
    "STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES",
    "STREAMING_TRACE_MAX_SEGMENT_COUNT",
    "STREAMING_TRACE_MAX_SEGMENT_RECORDS",
    "STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES",
    "STREAMING_TRACE_MANIFEST_SCHEMA_VERSION",
    "TRACE_ARTIFACT_SCHEMA_VERSION",
    "StreamingTraceArtifact",
    "StreamingTraceManifest",
    "StreamingTraceWriter",
    "TraceArtifact",
    "TraceBuilder",
    "TraceSegmentManifest",
    "evaluation_reference",
    "parse_trace_artifact",
    "reconstruct_streaming_trace_artifact",
    "require_streaming_trace_repeat",
    "trace_schemas_for_binding",
    "validate_streaming_trace_artifact",
]
