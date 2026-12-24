from __future__ import annotations

import hashlib

import pytest

from ntv4.validation.adapters import (
    OBSERVATION_BINDING_SCHEMA_VERSION,
    ObservationBinding,
    ObservationStageBinding,
)
from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
from ntv4.validation.contracts import (
    OBSERVATION_SCHEMA_VERSION,
    EvaluationId,
    ObservationEnvelope,
)
from ntv4.validation.trace import (
    TraceBuilder,
    evaluation_reference,
    parse_trace_artifact,
    trace_schemas_for_binding,
)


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


def _observation(ordinal: int, *, evaluation_ordinal: int = 0) -> ObservationEnvelope:
    binding = _binding()
    stage = binding.stages[ordinal]
    final = ordinal == len(binding.stages) - 1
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
        final_reason="fixture" if final else None,
        causation_id=f"input:{evaluation_ordinal}",
        trace_sequence=evaluation_ordinal * 2 + ordinal,
    )


def _append_fixture_trace(builder) -> None:
    for ordinal in range(2):
        builder.append_actor_stage(
            _observation(ordinal),
            ts_event_ns="1700000000000000000",
            ts_init_ns="1700000000000000000",
            scope="ALPHA-EUR.XEUR",
        )
    evaluation_id = evaluation_reference(_observation(0).evaluation_id)
    builder.append_lifecycle_event(
        record_type="order",
        ts_event_ns="1700000000000000000",
        ts_init_ns="1700000000000000000",
        scope="ALPHA-EUR.XEUR",
        input_total_order_key=("1700000000000000000", "fixture_stream", "0"),
        causation_id="input:0",
        payload_schema_version="nt-v4-order-event/v1",
        payload={"status": "accepted"},
        event_id="order:0",
        event_ordinal=0,
        causal_evaluation_id=evaluation_id,
    )


def _artifact():
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    builder = TraceBuilder(binding, schemas)
    _append_fixture_trace(builder)
    return binding, schemas, builder.finalize()


def test_trace_has_tagged_actor_and_lifecycle_variants_with_required_nulls() -> None:
    binding, schemas, artifact = _artifact()
    raw = load_json_strict(artifact.canonical_bytes)
    assert isinstance(raw, dict)
    records = raw["records"]
    assert isinstance(records, list)

    assert records[0]["record_variant"] == "actor_stage"
    assert records[0]["stage_context"] is not None
    assert records[0]["event_context"] is None
    assert records[-1]["record_variant"] == "lifecycle_event"
    assert records[-1]["stage_context"] is None
    assert records[-1]["event_context"]["causal_evaluation_id"] is not None
    assert artifact.sha256 == hashlib.sha256(artifact.canonical_bytes).hexdigest()
    assert (
        parse_trace_artifact(artifact.canonical_bytes, binding=binding, schemas=schemas)
        == artifact
    )


def test_trace_rebases_actor_sequences_around_lifecycle_records_deterministically() -> (
    None
):
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    builder = TraceBuilder(binding, schemas)
    builder.append_actor_stage(
        _observation(0),
        ts_event_ns="1",
        ts_init_ns="1",
        scope="ALPHA-EUR.XEUR",
    )
    builder.append_actor_stage(
        _observation(1),
        ts_event_ns="1",
        ts_init_ns="1",
        scope="ALPHA-EUR.XEUR",
    )
    builder.append_lifecycle_event(
        record_type="accounting",
        ts_event_ns="1",
        ts_init_ns="1",
        scope="XEUR",
        input_total_order_key=None,
        causation_id=None,
        payload_schema_version="nt-v4-accounting-event/v1",
        payload={"balance": "10000"},
        event_id="accounting:0",
        event_ordinal=0,
        causal_evaluation_id=None,
    )
    for ordinal in range(2):
        builder.append_actor_stage(
            _observation(ordinal, evaluation_ordinal=1),
            ts_event_ns="2",
            ts_init_ns="2",
            scope="ALPHA-EUR.XEUR",
        )

    artifact = builder.finalize()
    raw = load_json_strict(artifact.canonical_bytes)
    assert isinstance(raw, dict)
    assert [item["trace_sequence"] for item in raw["records"]] == list(range(5))
    assert (
        parse_trace_artifact(artifact.canonical_bytes, binding=binding, schemas=schemas)
        == artifact
    )


def test_trace_rejects_unknown_causal_evaluation_and_missing_actor_stage() -> None:
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    builder = TraceBuilder(binding, schemas)
    with pytest.raises(ValueError, match="unknown causal_evaluation_id"):
        builder.append_lifecycle_event(
            record_type="fill",
            ts_event_ns="1",
            ts_init_ns="1",
            scope="ALPHA-EUR.XEUR",
            input_total_order_key=None,
            causation_id=None,
            payload_schema_version="nt-v4-fill-event/v1",
            payload={"quantity": "1"},
            event_id="fill:0",
            event_ordinal=0,
            causal_evaluation_id="evaluation:unknown",
        )

    builder.append_actor_stage(
        _observation(0),
        ts_event_ns="1",
        ts_init_ns="1",
        scope="ALPHA-EUR.XEUR",
    )
    with pytest.raises(ValueError, match="missing actor stages"):
        builder.finalize()


def test_trace_parser_rejects_payload_tampering_and_absent_required_nulls() -> None:
    binding, schemas, artifact = _artifact()
    raw = load_json_strict(artifact.canonical_bytes)
    assert isinstance(raw, dict)
    raw["records"][0]["payload"]["ordinal"] = 99
    with pytest.raises(ValueError, match="payload_sha256"):
        parse_trace_artifact(
            canonical_json_bytes(raw), binding=binding, schemas=schemas
        )

    raw = load_json_strict(artifact.canonical_bytes)
    assert isinstance(raw, dict)
    del raw["records"][0]["event_context"]
    with pytest.raises(ValueError, match="fields"):
        parse_trace_artifact(
            canonical_json_bytes(raw), binding=binding, schemas=schemas
        )


def test_trace_parser_rejects_sequence_and_stage_context_tampering() -> None:
    binding, schemas, artifact = _artifact()
    raw = load_json_strict(artifact.canonical_bytes)
    assert isinstance(raw, dict)
    raw["records"][1]["trace_sequence"] = 0
    raw["records"][1]["stage_context"]["stage_ordinal"] = 0
    with pytest.raises(ValueError, match="trace_sequence"):
        parse_trace_artifact(
            canonical_json_bytes(raw), binding=binding, schemas=schemas
        )

    raw = load_json_strict(artifact.canonical_bytes)
    assert isinstance(raw, dict)
    context = raw["records"][1]["stage_context"]
    context["component_id"] = "wrong"
    with pytest.raises(ValueError, match="observation binding mismatch"):
        parse_trace_artifact(
            canonical_json_bytes(raw), binding=binding, schemas=schemas
        )
