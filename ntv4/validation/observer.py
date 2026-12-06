"""Strategy-neutral validation of actor-owned observation envelopes."""

from __future__ import annotations

from collections.abc import Mapping

from .adapters import ObservationBinding
from .contracts import EvaluationId, ObservationEnvelope


def _coerce_observation(value: object) -> ObservationEnvelope:
    if type(value) is ObservationEnvelope:
        return value
    to_dict = getattr(value, "to_dict", None)
    if not callable(to_dict):
        raise TypeError("actor observation must provide to_dict()")
    raw = to_dict()
    if type(raw) is not dict:
        raise TypeError("actor observation to_dict() must return an exact object")
    return ObservationEnvelope.from_dict(raw)


class BoundObservationCollector:
    """Validate ordered actor envelopes against one reviewed adapter binding.

    The collector only checks and transports values already calculated by the
    actor.  It never invokes or recreates an indicator, signal, gate, sizing,
    or decision operation.
    """

    __slots__ = (
        "_binding",
        "_closed",
        "_current_evaluation",
        "_current_causation_id",
        "_current_input_digest",
        "_next_evaluation_ordinal",
        "_next_stage_ordinal",
        "_next_trace_sequence",
        "_records",
    )

    def __init__(self, binding: ObservationBinding) -> None:
        if type(binding) is not ObservationBinding:
            raise TypeError("binding must be an exact ObservationBinding")
        self._binding = binding
        self._records: list[ObservationEnvelope] = []
        self._current_evaluation: EvaluationId | None = None
        self._current_causation_id: str | None = None
        self._current_input_digest: str | None = None
        self._next_stage_ordinal = 0
        self._next_evaluation_ordinal = 0
        self._next_trace_sequence = 0
        self._closed = False

    @property
    def binding(self) -> ObservationBinding:
        return self._binding

    @property
    def records(self) -> tuple[ObservationEnvelope, ...]:
        return tuple(self._records)

    def _start_or_validate_evaluation(self, record: ObservationEnvelope) -> None:
        evaluation = record.evaluation_id
        if self._current_evaluation is None:
            if self._next_stage_ordinal != 0:
                raise ValueError("missing actor stages before next evaluation")
            if evaluation.evaluation_ordinal != self._next_evaluation_ordinal:
                raise ValueError("actor evaluation ordinal mismatch")
            self._current_evaluation = evaluation
            self._current_causation_id = record.causation_id
            self._current_input_digest = record.input_digest
            return
        if evaluation != self._current_evaluation:
            raise ValueError("actor evaluation changed before its final stage")
        if record.causation_id != self._current_causation_id:
            raise ValueError("actor evaluation causation mismatch")
        if record.input_digest != self._current_input_digest:
            raise ValueError("actor evaluation input digest mismatch")

    def _validate_bound_stage(self, record: ObservationEnvelope) -> None:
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

    def observe(self, envelope: object) -> None:
        """Accept one structural strategy envelope and return no actor value."""

        if self._closed:
            raise RuntimeError("observation collector is finalized")
        record = _coerce_observation(envelope)
        if record.trace_sequence != self._next_trace_sequence:
            raise ValueError("observation trace_sequence is not contiguous")
        self._start_or_validate_evaluation(record)
        self._validate_bound_stage(record)

        final_stage = self._next_stage_ordinal == len(self._binding.stages) - 1
        if final_stage:
            if record.final_decision is None:
                raise ValueError("final actor stage decision is required")
        elif record.final_decision is not None:
            raise ValueError("non-final actor stage decision must be null")

        self._records.append(record)
        self._next_trace_sequence += 1
        self._next_stage_ordinal += 1
        if final_stage:
            self._next_stage_ordinal = 0
            self._next_evaluation_ordinal += 1
            self._current_evaluation = None
            self._current_causation_id = None
            self._current_input_digest = None
        return None

    def finalize(self) -> tuple[ObservationEnvelope, ...]:
        if self._next_stage_ordinal != 0 or self._current_evaluation is not None:
            raise ValueError("missing actor stages at observation finalization")
        self._closed = True
        return tuple(self._records)


def observation_to_mapping(value: object) -> Mapping[str, object]:
    """Return an immutable-envelope projection for trace transport."""

    return _coerce_observation(value).to_dict()


__all__ = ["BoundObservationCollector", "observation_to_mapping"]
