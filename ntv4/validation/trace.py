"""Canonical tagged trace assembly and fail-closed artifact validation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
import hashlib

from .adapters import ObservationBinding
from .canonical import canonical_json_bytes, load_json_strict
from .contracts import (
    ActorStageTraceRecord,
    EvaluationId,
    LifecycleEventContext,
    LifecycleEventTraceRecord,
    TraceEnvelope,
    TraceRecordSchema,
    parse_trace_record,
    trace_record_to_dict,
    validate_trace_record,
)
from .observer import BoundObservationCollector


TRACE_ARTIFACT_SCHEMA_VERSION = "nt-v4-validation-trace-artifact/v1"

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
    "TRACE_ARTIFACT_SCHEMA_VERSION",
    "TraceArtifact",
    "TraceBuilder",
    "evaluation_reference",
    "parse_trace_artifact",
    "trace_schemas_for_binding",
]
