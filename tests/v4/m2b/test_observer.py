from __future__ import annotations

from dataclasses import replace

import pytest

from ntv4.validation.adapters import (
    OBSERVATION_BINDING_SCHEMA_VERSION,
    ObservationBinding,
    ObservationStageBinding,
)
from ntv4.validation.contracts import (
    OBSERVATION_SCHEMA_VERSION,
    EvaluationId,
    ObservationEnvelope,
)
from ntv4.validation.observer import BoundObservationCollector


SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64


def _binding() -> ObservationBinding:
    return ObservationBinding(
        schema_version=OBSERVATION_BINDING_SCHEMA_VERSION,
        strategy_adapter_id="fixture_strategy/v1",
        configuration_digest=SHA_B,
        observer_source_sha256=SHA_A,
        stages=(
            ObservationStageBinding(
                component_kind="indicator",
                component_id="features",
                component_version="v1",
                output_payload_schema_version="fixture-features/v1",
            ),
            ObservationStageBinding(
                component_kind="signal",
                component_id="signal",
                component_version="v1",
                output_payload_schema_version="fixture-signal/v1",
            ),
            ObservationStageBinding(
                component_kind="decision",
                component_id="decision",
                component_version="v1",
                output_payload_schema_version="fixture-decision/v1",
            ),
        ),
    )


def _record(
    ordinal: int,
    *,
    evaluation_ordinal: int = 0,
    trace_sequence: int | None = None,
) -> ObservationEnvelope:
    stage = _binding().stages[ordinal]
    final = ordinal == 2
    return ObservationEnvelope.create(
        schema_version=OBSERVATION_SCHEMA_VERSION,
        evaluation_id=EvaluationId(
            ("1700000000000000000", "fixture_stream", str(evaluation_ordinal)),
            "fixture-actor",
            evaluation_ordinal,
        ),
        stage_ordinal=ordinal,
        component_kind=stage.component_kind,
        component_id=stage.component_id,
        component_version=stage.component_version,
        implementation_digest=SHA_A,
        configuration_digest=SHA_B,
        input_digest=SHA_C,
        output_payload_schema_version=stage.output_payload_schema_version,
        output_payload={"ordinal": ordinal},
        state_before_projection_digest=SHA_A,
        state_after_projection_digest=SHA_B,
        stage_outcome="PASS",
        final_decision="NO_ACTION" if final else None,
        final_reason="fixture_complete" if final else None,
        causation_id=f"input:{evaluation_ordinal}",
        trace_sequence=(
            evaluation_ordinal * 3 + ordinal
            if trace_sequence is None
            else trace_sequence
        ),
    )


class _StructuralEnvelope:
    def __init__(self, value: ObservationEnvelope) -> None:
        self._value = value

    def to_dict(self) -> dict[str, object]:
        return self._value.to_dict()


def test_collector_accepts_structural_actor_envelopes_and_complete_stage_order() -> (
    None
):
    collector = BoundObservationCollector(_binding())

    for ordinal in range(3):
        assert collector.observe(_StructuralEnvelope(_record(ordinal))) is None

    records = collector.finalize()
    assert tuple(record.component_id for record in records) == (
        "features",
        "signal",
        "decision",
    )
    assert records[-1].final_decision == "NO_ACTION"


@pytest.mark.parametrize(
    ("records", "message"),
    [
        (
            (_record(0), _record(0, trace_sequence=1)),
            "duplicate or out-of-order stage",
        ),
        (
            (_record(0), _record(2, trace_sequence=1)),
            "duplicate or out-of-order stage",
        ),
        ((_record(0), _record(1)), "missing actor stages"),
    ],
)
def test_collector_rejects_duplicate_missing_and_out_of_order_stages(
    records: tuple[ObservationEnvelope, ...], message: str
) -> None:
    collector = BoundObservationCollector(_binding())

    if len(records) == 2 and records[-1].stage_ordinal == 1:
        for record in records:
            collector.observe(record)
        with pytest.raises(ValueError, match=message):
            collector.finalize()
        return

    collector.observe(records[0])
    with pytest.raises(ValueError, match=message):
        collector.observe(records[1])


def test_collector_rejects_binding_drift_and_trace_sequence_tampering() -> None:
    collector = BoundObservationCollector(_binding())
    collector.observe(_record(0))

    with pytest.raises(ValueError, match="observation binding mismatch"):
        collector.observe(replace(_record(1), component_id="other_signal"))

    collector = BoundObservationCollector(_binding())
    collector.observe(_record(0))
    with pytest.raises(ValueError, match="trace_sequence"):
        collector.observe(_record(1, trace_sequence=9))


def test_collector_requires_null_nonfinal_decisions_and_a_final_decision() -> None:
    collector = BoundObservationCollector(_binding())
    with pytest.raises(ValueError, match="non-final actor stage decision must be null"):
        collector.observe(
            replace(
                _record(0),
                final_decision="ENTRY",
                final_reason="too_early",
            )
        )

    collector = BoundObservationCollector(_binding())
    collector.observe(_record(0))
    collector.observe(_record(1))
    with pytest.raises(ValueError, match="final actor stage decision is required"):
        collector.observe(replace(_record(2), final_decision=None, final_reason=None))


def test_collector_accepts_multiple_complete_evaluations_without_cross_linking() -> (
    None
):
    collector = BoundObservationCollector(_binding())
    for evaluation_ordinal in range(2):
        for stage_ordinal in range(3):
            collector.observe(
                _record(stage_ordinal, evaluation_ordinal=evaluation_ordinal)
            )

    records = collector.finalize()
    assert len(records) == 6
    assert records[3].evaluation_id.evaluation_ordinal == 1
    assert records[3].trace_sequence == 3
