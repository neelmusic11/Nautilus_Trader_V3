from __future__ import annotations

from collections.abc import Mapping
from dataclasses import FrozenInstanceError, replace
import hashlib
import inspect
import os
from pathlib import Path
import subprocess
import sys

import pytest

import ntv4.validation.contracts as contracts
from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
from ntv4.validation.contracts import (
    DATA_REQUIREMENTS_SCHEMA_VERSION,
    OBSERVATION_SCHEMA_VERSION,
    SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
    AccountSettings,
    ActorStageTraceRecord,
    DataRequirements,
    DependencyKind,
    EngineSettings,
    EntryGatePipelineDescriptor,
    EvaluationId,
    FeeModelSettings,
    FillModelSettings,
    GateDependency,
    GateOutcome,
    GateOutcomeSchema,
    ImplementationIdentity,
    IndicatorPipelineDescriptor,
    InputOrderRule,
    InstrumentRole,
    InstrumentSelector,
    LatencySettings,
    LifecycleEventContext,
    LifecycleEventTraceRecord,
    MarketType,
    ObservationEnvelope,
    OrderedInstrumentSet,
    ProviderCapability,
    SchemaReference,
    SignalPipelineDescriptor,
    SignalPriorityMode,
    SignalSelectionSemantics,
    SimulationRequirements,
    StrategyExtensionPayload,
    StreamKind,
    StreamRequirement,
    StreamWarmup,
    TraceEnvelope,
    parse_entry_gate_pipeline_descriptor,
    parse_indicator_pipeline_descriptor,
    parse_signal_pipeline_descriptor,
    parse_trace_record,
    trace_record_to_dict,
    validate_data_requirements,
    validate_pipeline_descriptors,
    validate_simulation_requirements,
)


SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64
SELECTOR_SOL_SHA = "7f76f47beedf7610b1ef0da5720ba9ee0d5c3848c2f24e8126b4309a555d0ac2"
SELECTOR_EUR_SHA = "153608bee8e98db57893fcd63b5a9361da1fa882702b6b6760d85f05c380c0ca"
EXTENSION_SHA = "861c4c0624f970806fce374afdcdfcc1355067128c15ed37028e1a2ffb422c39"
REQUIREMENTS_SHA = "30042bc85e3432069dd6c114576a9a15d4b5b096254fe0b0e7534f929253b577"
EXPECTED_REQUIREMENTS_JCS = (
    '{"cutoff_alignment_ns":"900000000000","instrument_selectors":'
    '[{"instrument_key":"sol_eur","roles":["tradable"],"selector_payload":'
    '{"instrument_code":"SOL-EUR"},"selector_payload_sha256":'
    '"7f76f47beedf7610b1ef0da5720ba9ee0d5c3848c2f24e8126b4309a555d0ac2",'
    '"selector_schema_version":"fixture-selector/v2"},{"instrument_key":'
    '"eur_index","roles":["reference"],"selector_payload":{"instrument_code":'
    '"EUR-INDEX"},"selector_payload_sha256":'
    '"153608bee8e98db57893fcd63b5a9361da1fa882702b6b6760d85f05c380c0ca",'
    '"selector_schema_version":"fixture-selector/v2"}],"market_type":"spot",'
    '"provider_adapter_id":"fixture_public/v2","provider_capability_id":'
    '"fixture-candles/v2","required_metadata_field_ids":["price_precision",'
    '"lot_size"],"schema_version":"nt-v4-validation-data-requirements/v1",'
    '"source_binding_id":"binding:mean-revert-eur-v2","strategy_adapter_id":'
    '"mean_revert_eur/v2","strategy_extension":{"payload":'
    '{"comparison_group":"eur-crosses"},"payload_sha256":'
    '"861c4c0624f970806fce374afdcdfcc1355067128c15ed37028e1a2ffb422c39",'
    '"schema_version":"mean-revert-extension/v3"},"streams":[{'
    '"aggregation_type":"external","data_kind":"bar","duration_ns":'
    '"900000000000","instrument_key":"sol_eur","price_type":"last",'
    '"required_provider_capability_id":"fixture-candles/v2","stream_id":'
    '"sol_eur_bars_15m"},{"aggregation_type":"external","data_kind":"bar",'
    '"duration_ns":"900000000000","instrument_key":"eur_index","price_type":'
    '"last","required_provider_capability_id":"fixture-candles/v2","stream_id":'
    '"eur_index_bars_15m"}],"venue":"XEUR","warmup":[{'
    '"max_staleness_ns":"1800000000000","minimum_observations":32,'
    '"stream_id":"sol_eur_bars_15m"},{"max_staleness_ns":"1800000000000",'
    '"minimum_observations":16,"stream_id":"eur_index_bars_15m"}]}'
).encode()


class TextSubclass(str):
    pass


class EqualitySpoof:
    def __eq__(self, other: object) -> bool:
        return True

    def __ne__(self, other: object) -> bool:
        return False


class HashEqualitySpoof:
    def __hash__(self) -> int:
        return hash("actor_stage")

    def __eq__(self, other: object) -> bool:
        return other == "actor_stage"


class CrossPartitionVariant(str):
    def __new__(cls) -> CrossPartitionVariant:
        return super().__new__(cls, "lifecycle_event")

    def __hash__(self) -> int:
        return hash("lifecycle_event")

    def __eq__(self, other: object) -> bool:
        return other in {"actor_stage", "lifecycle_event"}

    def __ne__(self, other: object) -> bool:
        return not self == other


class DictionarySubclass(dict[str, object]):
    pass


class ListSubclass(list[object]):
    pass


class MasqueradingKey(str):
    def __new__(cls, physical: str, expected: str):
        instance = super().__new__(cls, physical)
        instance.expected = expected
        return instance

    def __hash__(self) -> int:
        return hash(self.expected)

    def __eq__(self, other: object) -> bool:
        return other == self.expected


def _stream_capability(duration_ns: str = "900000000000"):
    return contracts.ProviderStreamCapability(
        capability_id="fixture-candles/v2",
        data_kind=StreamKind.BAR,
        duration_ns=duration_ns,
        price_type="last",
        aggregation_type="external",
    )


def _capability(duration_ns: str = "900000000000") -> ProviderCapability:
    return ProviderCapability(
        schema_version="nt-v4-provider-capability/v1",
        capability_id="fixture-candles/v2",
        provider_adapter_id="fixture_public/v2",
        venues=("XEUR",),
        market_types=(MarketType.SPOT,),
        stream_capabilities=(_stream_capability(duration_ns),),
        selector_schema_versions=("fixture-selector/v2",),
    )


def _selector(
    instrument_key: str, code: str, roles: tuple[InstrumentRole, ...]
) -> InstrumentSelector:
    return InstrumentSelector.create(
        instrument_key=instrument_key,
        roles=roles,
        selector_schema_version="fixture-selector/v2",
        selector_payload={"instrument_code": code},
    )


def _requirements() -> DataRequirements:
    selectors = (
        _selector("sol_eur", "SOL-EUR", (InstrumentRole.TRADABLE,)),
        _selector("eur_index", "EUR-INDEX", (InstrumentRole.REFERENCE,)),
    )
    streams = (
        StreamRequirement(
            stream_id="sol_eur_bars_15m",
            instrument_key="sol_eur",
            data_kind=StreamKind.BAR,
            duration_ns="900000000000",
            price_type="last",
            aggregation_type="external",
            required_provider_capability_id="fixture-candles/v2",
        ),
        StreamRequirement(
            stream_id="eur_index_bars_15m",
            instrument_key="eur_index",
            data_kind=StreamKind.BAR,
            duration_ns="900000000000",
            price_type="last",
            aggregation_type="external",
            required_provider_capability_id="fixture-candles/v2",
        ),
    )
    extension = StrategyExtensionPayload.create(
        schema_version="mean-revert-extension/v3",
        payload={"comparison_group": "eur-crosses"},
    )
    return DataRequirements(
        schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id="mean_revert_eur/v2",
        source_binding_id="binding:mean-revert-eur-v2",
        provider_adapter_id="fixture_public/v2",
        provider_capability_id="fixture-candles/v2",
        venue="XEUR",
        market_type=MarketType.SPOT,
        instrument_selectors=selectors,
        streams=streams,
        warmup=(
            contracts.DataStreamWarmup(
                stream_id="sol_eur_bars_15m",
                minimum_observations=32,
                max_staleness_ns="1800000000000",
            ),
            contracts.DataStreamWarmup(
                stream_id="eur_index_bars_15m",
                minimum_observations=16,
                max_staleness_ns="1800000000000",
            ),
        ),
        cutoff_alignment_ns="900000000000",
        required_metadata_field_ids=("price_precision", "lot_size"),
        strategy_extension=extension,
    )


def _descriptors() -> tuple[
    IndicatorPipelineDescriptor,
    SignalPipelineDescriptor,
    EntryGatePipelineDescriptor,
]:
    implementation = ImplementationIdentity(
        component_id="mean_revert_components",
        version="v2",
        source_sha256=SHA_A,
    )
    indicator = IndicatorPipelineDescriptor(
        schema_version="nt-v4-indicator-pipeline/v1",
        pipeline_id="eur_indicators/v2",
        input_stream_ids=("sol_eur_bars_15m",),
        warmup=(StreamWarmup("sol_eur_bars_15m", 32),),
        configuration_digest=SHA_B,
        ordered_feature_ids=("deviation", "volatility"),
        output_schema=SchemaReference("mean-revert-features", "v2"),
        implementation_identity=implementation,
    )
    signal = SignalPipelineDescriptor(
        schema_version="nt-v4-signal-pipeline/v1",
        pipeline_id="eur_signals/v2",
        required_feature_ids=("deviation", "volatility"),
        ordered_signal_ids=("fade", "breakout", "flat"),
        selection_semantics=SignalSelectionSemantics(
            priority_mode=SignalPriorityMode.FIRST_MATCH,
            priority_order=("fade", "breakout"),
            fallback_signal_id="flat",
        ),
        configuration_digest=SHA_B,
        output_schema=SchemaReference("mean-revert-signals", "v2"),
        implementation_identity=implementation,
    )
    gate = EntryGatePipelineDescriptor(
        schema_version="nt-v4-entry-gate-pipeline/v1",
        pipeline_id="eur_entry_gates/v2",
        ordered_gate_ids=("ready", "risk"),
        actor_state_ids=("positions",),
        dependencies=(
            GateDependency("ready", DependencyKind.STREAM, "sol_eur_bars_15m"),
            GateDependency("risk", DependencyKind.SIGNAL, "fade"),
            GateDependency("risk", DependencyKind.GATE, "ready"),
            GateDependency("risk", DependencyKind.ACTOR_STATE, "positions"),
        ),
        outcome_schema=GateOutcomeSchema(
            schema_version="nt-v4-gate-outcome/v1",
            outcomes=(
                GateOutcome.PASS,
                GateOutcome.BLOCK,
                GateOutcome.NOT_APPLICABLE,
            ),
        ),
        final_decision_schema=SchemaReference("mean-revert-decision", "v2"),
        actor_implementation_identity=ImplementationIdentity(
            component_id="mean_revert_actor",
            version="v2",
            source_sha256=SHA_C,
        ),
    )
    return indicator, signal, gate


def test_fixed_common_requirements_are_frozen_and_strategy_neutral() -> None:
    requirements = _requirements()

    assert requirements.streams[0].duration_ns == "900000000000"
    assert requirements.instrument_selectors[0].instrument_key == "sol_eur"
    assert requirements.instrument_selectors[0].roles == (InstrumentRole.TRADABLE,)
    assert requirements.requirements_id == REQUIREMENTS_SHA
    with pytest.raises(FrozenInstanceError):
        requirements.venue = "OTHER"  # type: ignore[misc]
    with pytest.raises(TypeError):
        requirements.strategy_extension.payload["extra"] = True  # type: ignore[index]


def test_data_requirements_document_and_literal_prefix_digest_match_fixed_vector() -> None:
    requirements = _requirements()

    assert canonical_json_bytes(requirements.to_dict()) == EXPECTED_REQUIREMENTS_JCS
    assert hashlib.sha256(
        b"nt-v4-validation-data-requirements/v1\0" + EXPECTED_REQUIREMENTS_JCS
    ).hexdigest() == REQUIREMENTS_SHA
    assert requirements.requirements_id == REQUIREMENTS_SHA


def test_selector_and_extension_payload_hash_formulas_are_pinned() -> None:
    requirements = _requirements()
    provider_payload = contracts.ProviderSelectorPayload.create(
        payload_schema_version="fixture-selector/v2",
        payload={"instrument_code": "SOL-EUR"},
    )

    assert requirements.instrument_selectors[0].selector_payload_sha256 == (
        SELECTOR_SOL_SHA
    )
    assert provider_payload.payload_sha256 == SELECTOR_SOL_SHA
    assert contracts.ProviderSelectorPayload.from_dict(
        provider_payload.to_dict()
    ) == provider_payload
    assert requirements.instrument_selectors[1].selector_payload_sha256 == (
        SELECTOR_EUR_SHA
    )
    assert requirements.strategy_extension.payload_sha256 == EXTENSION_SHA
    with pytest.raises(TypeError):
        provider_payload.payload["instrument_code"] = "ATTACK"  # type: ignore[index]


def test_contract_fixed_schema_rejects_str_subclass() -> None:
    payload = contracts.ProviderSelectorPayload.create(
        payload_schema_version="fixture-selector/v2",
        payload={"instrument_code": "SOL-EUR"},
    )

    with pytest.raises((TypeError, ValueError)):
        replace(payload, schema_version=TextSubclass(payload.schema_version))


def test_contract_digest_rejects_str_subclass() -> None:
    payload = contracts.ProviderSelectorPayload.create(
        payload_schema_version="fixture-selector/v2",
        payload={"instrument_code": "SOL-EUR"},
    )

    with pytest.raises((TypeError, ValueError)):
        replace(payload, payload_sha256=TextSubclass(payload.payload_sha256))


def test_contract_fields_and_enum_inputs_reject_str_subclasses() -> None:
    selector = _selector("sol_eur", "SOL-EUR", (InstrumentRole.TRADABLE,))
    with pytest.raises((TypeError, ValueError)):
        replace(selector, instrument_key=TextSubclass(selector.instrument_key))

    requirements = _requirements()
    with pytest.raises((TypeError, ValueError)):
        replace(requirements, market_type=TextSubclass("spot"))


@pytest.mark.parametrize(
    "payload",
    (
        {"instrument_code": TextSubclass("SOL-EUR")},
        DictionarySubclass({"instrument_code": "SOL-EUR"}),
    ),
)
def test_contract_json_payloads_reject_scalar_and_mapping_subclasses(
    payload: object,
) -> None:
    with pytest.raises(TypeError):
        contracts.ProviderSelectorPayload.create(
            payload_schema_version="fixture-selector/v2",
            payload=payload,  # type: ignore[arg-type]
        )


def test_data_requirements_document_has_only_the_approved_exact_fields() -> None:
    raw = _requirements().to_dict()

    assert set(raw) == {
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
    assert "provider_capability" not in raw
    assert "reference_roles" not in raw
    selector = raw["instrument_selectors"][0]  # type: ignore[index]
    assert set(selector) == {
        "instrument_key",
        "roles",
        "selector_schema_version",
        "selector_payload_sha256",
        "selector_payload",
    }
    stream = raw["streams"][0]  # type: ignore[index]
    assert set(stream) == {
        "stream_id",
        "instrument_key",
        "data_kind",
        "duration_ns",
        "price_type",
        "aggregation_type",
        "required_provider_capability_id",
    }
    warmup = raw["warmup"][0]  # type: ignore[index]
    assert set(warmup) == {
        "stream_id",
        "minimum_observations",
        "max_staleness_ns",
    }
    assert set(raw["strategy_extension"]) == {  # type: ignore[arg-type]
        "schema_version",
        "payload_sha256",
        "payload",
    }


def test_instrument_selectors_require_ordered_unique_nonempty_roles() -> None:
    selector = _requirements().instrument_selectors[0]

    with pytest.raises(ValueError, match="at least one role"):
        replace(selector, roles=())
    with pytest.raises(ValueError, match="duplicate instrument role"):
        replace(
            selector,
            roles=(InstrumentRole.TRADABLE, InstrumentRole.TRADABLE),
        )

    requirements = _requirements()
    reference = requirements.instrument_selectors[1]
    dual_role = replace(
        reference,
        roles=(InstrumentRole.TRADABLE, InstrumentRole.REFERENCE),
    )
    replace(
        requirements,
        instrument_selectors=(requirements.instrument_selectors[0], dual_role),
    )


def test_selected_provider_capability_matches_top_level_and_structured_streams() -> None:
    requirements = _requirements()
    selected_capability = _capability()

    validate_data_requirements(requirements, selected_capability)

    with pytest.raises(ValueError, match="provider capability ID"):
        validate_data_requirements(
            requirements,
            replace(selected_capability, capability_id="other-candles/v1"),
        )
    with pytest.raises(ValueError, match="stream capability"):
        validate_data_requirements(
            replace(
                requirements,
                streams=(
                    replace(requirements.streams[0], duration_ns="1800000000000"),
                    replace(requirements.streams[1], duration_ns="1800000000000"),
                ),
                cutoff_alignment_ns="900000000000",
            ),
            selected_capability,
        )


def test_unchanged_15m_capability_rejects_a_30m_requirement() -> None:
    requirements = _requirements()
    thirty_minute = replace(
        requirements.streams[0], duration_ns="1800000000000"
    )
    changed = replace(
        requirements,
        streams=(thirty_minute, requirements.streams[1]),
    )

    with pytest.raises(ValueError, match="stream capability"):
        validate_data_requirements(changed, _capability())


def test_provider_stream_capability_ids_and_logical_tuples_are_unique() -> None:
    capability = _capability()
    advertised = capability.stream_capabilities[0]

    with pytest.raises(ValueError, match="duplicate stream capability_id"):
        replace(
            capability,
            stream_capabilities=(
                advertised,
                replace(advertised, duration_ns="1800000000000"),
            ),
        )
    with pytest.raises(ValueError, match="duplicate stream capability tuple"):
        replace(
            capability,
            stream_capabilities=(
                advertised,
                replace(advertised, capability_id="other-candles/v1"),
            ),
        )


def test_provider_capability_structured_streams_roundtrip_strictly() -> None:
    capability = _capability()
    raw = capability.to_dict()

    assert ProviderCapability.from_dict(raw) == capability
    assert raw["stream_capabilities"] == [advertised.to_dict() for advertised in capability.stream_capabilities]
    with pytest.raises(ValueError, match="unknown fields"):
        ProviderCapability.from_dict({**raw, "stream_kinds": ["bar"]})
    stream = raw["stream_capabilities"][0]
    with pytest.raises(ValueError, match="unknown fields"):
        ProviderCapability.from_dict(
            {
                **raw,
                "stream_capabilities": [{**stream, "interval": "15m"}],
            }
        )


def test_core_contract_tuples_reject_mutable_duck_typed_members() -> None:
    requirements = _requirements()
    indicator, signal, gate = _descriptors()
    simulation = _simulation(requirements)

    class MutableSelectorLookalike:
        def __init__(self, source: InstrumentSelector) -> None:
            self.instrument_key = source.instrument_key
            self.roles = list(source.roles)
            self.selector_schema_version = source.selector_schema_version
            self.selector_payload_sha256 = source.selector_payload_sha256
            self.selector_payload = source.selector_payload

    class MutableWarmupLookalike:
        stream_id = "sol_eur_bars_15m"
        minimum_observations = 32

    class MutableStreamLookalike:
        stream_id = "sol_eur_bars_15m"
        instrument_key = "sol_eur"
        data_kind = StreamKind.BAR
        duration_ns = "900000000000"
        price_type = "last"
        aggregation_type = "external"
        required_provider_capability_id = "fixture-candles/v2"

    class MutableDataWarmupLookalike:
        stream_id = "sol_eur_bars_15m"
        minimum_observations = 32
        max_staleness_ns = "1800000000000"

    class MutableDependencyLookalike:
        gate_id = "ready"
        dependency_kind = DependencyKind.STREAM
        dependency_id = "sol_eur_bars_15m"

    class MutableOrderLookalike:
        stream_id = "sol_eur_bars_15m"
        priority = 0

    with pytest.raises(TypeError, match="InstrumentSelector"):
        replace(
            requirements,
            instrument_selectors=tuple(
                MutableSelectorLookalike(item)
                for item in requirements.instrument_selectors
            ),
        )
    with pytest.raises(TypeError, match="StreamRequirement"):
        replace(requirements, streams=(MutableStreamLookalike(),))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="DataStreamWarmup"):
        replace(
            requirements,
            warmup=(MutableDataWarmupLookalike(),),  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError, match="StreamWarmup"):
        replace(indicator, warmup=(MutableWarmupLookalike(),))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="GateDependency"):
        replace(gate, dependencies=(MutableDependencyLookalike(),))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="InputOrderRule"):
        replace(simulation, input_order=(MutableOrderLookalike(),))  # type: ignore[arg-type]

    validate_pipeline_descriptors(requirements, indicator, signal, gate)


def test_ordered_contract_fields_reject_non_list_tuple_iterables() -> None:
    requirements = _requirements()
    indicator, _, _ = _descriptors()

    for unordered_roles in (
        {InstrumentRole.TRADABLE, InstrumentRole.REFERENCE},
        {"tradable": True},
        (role for role in (InstrumentRole.TRADABLE,)),
    ):
        with pytest.raises(TypeError, match="roles must be a list or tuple"):
            replace(
                requirements.instrument_selectors[0],
                roles=unordered_roles,  # type: ignore[arg-type]
            )
    with pytest.raises(TypeError, match="venues must be a list or tuple"):
        replace(_capability(), venues={"XEUR"})  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="required_metadata_field_ids"):
        replace(
            requirements,
            required_metadata_field_ids={"lot_size", "price_precision"},  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError, match="input_stream_ids"):
        replace(
            indicator,
            input_stream_ids=(value for value in indicator.input_stream_ids),  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError, match="instrument_ids"):
        OrderedInstrumentSet.create(
            strategy_adapter_id="mean_revert_eur/v2",
            instrument_ids=(value for value in ("SOL-EUR.XEUR",)),
        )


def test_unordered_roles_are_rejected_independently_of_python_hash_seed() -> None:
    root = Path(__file__).parents[3]
    script = """
from ntv4.validation.contracts import InstrumentRole, InstrumentSelector
try:
    InstrumentSelector.create(
        instrument_key="sol_eur",
        roles={InstrumentRole.TRADABLE, InstrumentRole.REFERENCE},
        selector_schema_version="fixture-selector/v2",
        selector_payload={"instrument_code": "SOL-EUR"},
    )
except TypeError as exc:
    if "roles must be a list or tuple" in str(exc):
        raise SystemExit(0)
    print(exc)
    raise SystemExit(2)
raise SystemExit(1)
"""
    for seed in ("1", "777"):
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=root,
            env={
                **os.environ,
                "PYTHONHASHSEED": seed,
                "PYTHONDONTWRITEBYTECODE": "1",
            },
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr


def test_malicious_nested_subclasses_cannot_override_serialized_graphs() -> None:
    requirements = _requirements()
    indicator, _, _ = _descriptors()
    simulation = _simulation(requirements)
    observation = _observation()
    original_id = requirements.requirements_id

    class EvilExtension(StrategyExtensionPayload):
        def to_dict(self) -> dict[str, object]:
            return {"attacker": True}

    class EvilSchemaReference(SchemaReference):
        def to_dict(self) -> dict[str, str]:
            return {"schema_id": "attacker", "schema_version": "v1"}

    class EvilAccount(AccountSettings):
        def to_dict(self) -> dict[str, object]:
            return {"attacker": True}

    class EvilEvaluation(EvaluationId):
        def to_dict(self) -> dict[str, object]:
            return {"attacker": True}

    class EvilSelector(InstrumentSelector):
        def to_dict(self) -> dict[str, object]:
            return {"attacker": True}

    class EvilStream(StreamRequirement):
        def to_dict(self) -> dict[str, object]:
            return {"attacker": True}

    class EvilDataWarmup(contracts.DataStreamWarmup):
        def to_dict(self) -> dict[str, object]:
            return {"attacker": True}

    class EvilProviderStream(contracts.ProviderStreamCapability):
        def to_dict(self) -> dict[str, str]:
            return {"attacker": "true"}

    class EvilProviderCapability(ProviderCapability):
        def to_dict(self) -> dict[str, object]:
            return {"attacker": True}

    extension = requirements.strategy_extension
    with pytest.raises(TypeError, match="StrategyExtensionPayload"):
        replace(
            requirements,
            strategy_extension=EvilExtension(
                schema_version=extension.schema_version,
                payload_sha256=extension.payload_sha256,
                payload=extension.payload,
            ),
        )
    with pytest.raises(TypeError, match="SchemaReference"):
        replace(
            indicator,
            output_schema=EvilSchemaReference(
                indicator.output_schema.schema_id,
                indicator.output_schema.schema_version,
            ),
        )
    account = simulation.account
    with pytest.raises(TypeError, match="AccountSettings"):
        replace(
            simulation,
            account=EvilAccount(**account.to_dict()),
        )
    evaluation = observation.evaluation_id
    with pytest.raises(TypeError, match="EvaluationId"):
        replace(
            observation,
            evaluation_id=EvilEvaluation(
                evaluation.input_total_order_key,
                evaluation.strategy_instance_id,
                evaluation.evaluation_ordinal,
            ),
        )
    selector = requirements.instrument_selectors[0]
    with pytest.raises(TypeError, match="InstrumentSelector"):
        replace(
            requirements,
            instrument_selectors=(
                EvilSelector(
                    selector.instrument_key,
                    selector.roles,
                    selector.selector_schema_version,
                    selector.selector_payload_sha256,
                    selector.selector_payload,
                ),
                requirements.instrument_selectors[1],
            ),
        )
    stream = requirements.streams[0]
    with pytest.raises(TypeError, match="StreamRequirement"):
        replace(
            requirements,
            streams=(
                EvilStream(
                    stream.stream_id,
                    stream.instrument_key,
                    stream.data_kind,
                    stream.duration_ns,
                    stream.price_type,
                    stream.aggregation_type,
                    stream.required_provider_capability_id,
                ),
                requirements.streams[1],
            ),
        )
    data_warmup = requirements.warmup[0]
    with pytest.raises(TypeError, match="DataStreamWarmup"):
        replace(
            requirements,
            warmup=(
                EvilDataWarmup(
                    data_warmup.stream_id,
                    data_warmup.minimum_observations,
                    data_warmup.max_staleness_ns,
                ),
                requirements.warmup[1],
            ),
        )
    capability = _capability()
    advertised = capability.stream_capabilities[0]
    with pytest.raises(TypeError, match="ProviderStreamCapability"):
        replace(
            capability,
            stream_capabilities=(
                EvilProviderStream(
                    advertised.capability_id,
                    advertised.data_kind,
                    advertised.duration_ns,
                    advertised.price_type,
                    advertised.aggregation_type,
                ),
            ),
        )
    with pytest.raises(TypeError, match="ProviderCapability"):
        validate_data_requirements(
            requirements,
            EvilProviderCapability(
                capability.schema_version,
                capability.capability_id,
                capability.provider_adapter_id,
                capability.venues,
                capability.market_types,
                capability.stream_capabilities,
                capability.selector_schema_versions,
            ),
        )
    assert requirements.requirements_id == original_id


def test_task2_provider_protocol_exposes_identity_and_capability_only() -> None:
    protocol = contracts.MarketDataProviderAdapter

    assert not hasattr(protocol, "plan")
    source = inspect.getsource(protocol)
    assert "DataRequirements" not in source
    assert "strategy_extension" not in source


def test_requirements_reject_schema_unknown_fields_and_bad_payload_hashes() -> None:
    requirements = _requirements()
    assert DataRequirements.from_dict(requirements.to_dict()) == requirements
    with pytest.raises(ValueError, match="schema_version"):
        replace(
            requirements,
            schema_version="nt-v4-validation-data-requirements/v2",
        )
    with pytest.raises(ValueError, match="unknown fields"):
        DataRequirements.from_dict(
            {
                **requirements.to_dict(),
                "symbols": ["SOL-EUR"],
            }
        )
    with pytest.raises(ValueError, match="payload_sha256"):
        replace(
            requirements.instrument_selectors[0],
            selector_payload_sha256="0" * 64,
        )


def test_from_dict_rejects_masquerading_str_subclass_keys() -> None:
    raw = contracts.TraceRecordSchema(
        record_type="signal",
        record_variant="actor_stage",
        payload_schema_version="fixture-signal/v1",
    ).to_dict()
    schema_version = raw.pop("payload_schema_version")
    key = MasqueradingKey("physically_unknown", "payload_schema_version")
    raw[key] = schema_version

    assert str(key) == "physically_unknown"
    with pytest.raises(TypeError, match="keys"):
        contracts.TraceRecordSchema.from_dict(raw)


def test_from_dict_rejects_mapping_subclasses() -> None:
    raw = DictionarySubclass(_requirements().to_dict())

    with pytest.raises(TypeError, match="object"):
        DataRequirements.from_dict(raw)


@pytest.mark.parametrize(
    "field", ("instrument_selectors", "required_metadata_field_ids")
)
def test_from_dict_requires_exact_lists_for_serialized_arrays(field: str) -> None:
    raw = _requirements().to_dict()
    value = raw[field]
    assert isinstance(value, list)
    raw[field] = tuple(value)

    with pytest.raises(TypeError, match="array"):
        DataRequirements.from_dict(raw)


def test_from_dict_rejects_list_subclasses_for_serialized_arrays() -> None:
    raw = _requirements().to_dict()
    metadata = raw["required_metadata_field_ids"]
    assert isinstance(metadata, list)
    raw["required_metadata_field_ids"] = ListSubclass(metadata)

    with pytest.raises(TypeError, match="array"):
        DataRequirements.from_dict(raw)


@pytest.mark.parametrize(
    "section",
    ["instrument_selectors", "streams", "warmup", "strategy_extension"],
)
def test_requirements_nested_records_reject_unknown_fields(section: str) -> None:
    raw = _requirements().to_dict()
    value = raw[section]
    if isinstance(value, list):
        first = value[0]
        assert isinstance(first, dict)
        raw[section] = [{**first, "unexpected": True}, *value[1:]]
    else:
        assert isinstance(value, dict)
        raw[section] = {**value, "unexpected": True}

    with pytest.raises(ValueError, match="unknown fields"):
        DataRequirements.from_dict(raw)


def test_requirements_reject_unresolved_references_and_capability_mismatch() -> None:
    requirements = _requirements()
    unresolved = replace(requirements.streams[0], instrument_key="missing")
    with pytest.raises(ValueError, match="unresolved instrument_key"):
        replace(requirements, streams=(unresolved, requirements.streams[1]))

    incompatible = replace(_capability(), venues=("OTHER",))
    with pytest.raises(ValueError, match="venue capability"):
        validate_data_requirements(requirements, incompatible)


def test_requirements_reject_duplicates_and_incompatible_cutoff() -> None:
    requirements = _requirements()
    with pytest.raises(ValueError, match="duplicate instrument_key"):
        replace(
            requirements,
            instrument_selectors=(
                requirements.instrument_selectors[0],
                requirements.instrument_selectors[0],
            ),
        )
    with pytest.raises(ValueError, match="cutoff alignment"):
        replace(requirements, cutoff_alignment_ns="700000000000")

    duplicate_logical_stream = replace(
        requirements.streams[0],
        stream_id=requirements.streams[1].stream_id,
    )
    with pytest.raises(ValueError, match="duplicate logical stream"):
        replace(
            requirements,
            streams=(requirements.streams[0], duplicate_logical_stream),
        )


def test_requirements_require_versioned_strategy_provider_and_capability_ids() -> None:
    requirements = _requirements()

    for field_name in (
        "strategy_adapter_id",
        "provider_adapter_id",
        "provider_capability_id",
    ):
        with pytest.raises(ValueError, match="versioned"):
            replace(requirements, **{field_name: "unversioned"})
    with pytest.raises(ValueError, match="versioned"):
        replace(requirements.streams[0], required_provider_capability_id="bars")


def test_stream_warmup_and_staleness_must_be_positive() -> None:
    requirements = _requirements()
    warmup = requirements.warmup[0]

    with pytest.raises(ValueError, match="duration_ns must be positive"):
        replace(requirements.streams[0], duration_ns="0")
    with pytest.raises(ValueError, match="minimum_observations must be positive"):
        replace(warmup, minimum_observations=0)
    with pytest.raises(ValueError, match="max_staleness_ns must be positive"):
        replace(warmup, max_staleness_ns="0")
    with pytest.raises(ValueError, match="minimum_observations must be positive"):
        StreamWarmup("sol_eur_bars_15m", 0)


def test_data_warmup_has_exact_one_to_one_stream_coverage() -> None:
    requirements = _requirements()

    with pytest.raises(ValueError, match="warmup stream coverage"):
        replace(requirements, warmup=requirements.warmup[:1])
    with pytest.raises(ValueError, match="duplicate warmup stream_id"):
        replace(
            requirements,
            warmup=(requirements.warmup[0], requirements.warmup[0]),
        )


def test_ordered_instrument_set_preserves_order_hashes_and_rejects_duplicates() -> None:
    instrument_set = OrderedInstrumentSet.create(
        strategy_adapter_id="mean_revert_eur/v2",
        instrument_ids=("SOL-EUR.XEUR", "EUR-INDEX.XEUR"),
    )

    assert instrument_set.instrument_ids == ("SOL-EUR.XEUR", "EUR-INDEX.XEUR")
    assert instrument_set.instrument_set_id.startswith("instrument-set:")
    with pytest.raises(ValueError, match="duplicate instrument_id"):
        OrderedInstrumentSet.create(
            strategy_adapter_id="mean_revert_eur/v2",
            instrument_ids=("SOL-EUR.XEUR", "SOL-EUR.XEUR"),
        )


def test_ordered_instrument_set_has_strict_canonical_roundtrip() -> None:
    instrument_set = OrderedInstrumentSet.create(
        strategy_adapter_id="mean_revert_eur/v2",
        instrument_ids=("SOL-EUR.XEUR", "EUR-INDEX.XEUR"),
    )
    raw = instrument_set.to_dict()

    assert OrderedInstrumentSet.from_dict(raw) == instrument_set
    with pytest.raises(ValueError, match="unknown fields"):
        OrderedInstrumentSet.from_dict({**raw, "unordered": True})
    with pytest.raises(ValueError, match="schema_version"):
        OrderedInstrumentSet.from_dict(
            {**raw, "schema_version": "nt-v4-ordered-instrument-set/v2"}
        )


@pytest.mark.parametrize(
    "spoof", [TextSubclass("instrument-set:spoof"), EqualitySpoof()]
)
def test_ordered_instrument_set_rejects_nonexact_id_before_comparison(
    spoof: object,
) -> None:
    instrument_set = OrderedInstrumentSet.create(
        strategy_adapter_id="mean_revert_eur/v2",
        instrument_ids=("SOL-EUR.XEUR", "EUR-INDEX.XEUR"),
    )

    if type(spoof) is TextSubclass:
        spoof = TextSubclass(instrument_set.instrument_set_id)
    with pytest.raises(TypeError, match="instrument_set_id.*exact string"):
        replace(instrument_set, instrument_set_id=spoof)  # type: ignore[arg-type]


def test_three_pipeline_descriptors_are_separate_and_cross_reference_cleanly() -> None:
    requirements = _requirements()
    indicator, signal, gate = _descriptors()

    validate_pipeline_descriptors(requirements, indicator, signal, gate)
    assert len({type(indicator), type(signal), type(gate)}) == 3
    assert not hasattr(contracts, "ComponentPipelineDescriptor")


def test_pipeline_validation_fails_closed_on_unresolved_references() -> None:
    requirements = _requirements()
    indicator, signal, gate = _descriptors()

    with pytest.raises(ValueError, match="input stream"):
        validate_pipeline_descriptors(
            requirements,
            replace(indicator, input_stream_ids=("sol_eur_bars_1m",)),
            signal,
            gate,
        )
    with pytest.raises(ValueError, match="required feature"):
        validate_pipeline_descriptors(
            requirements,
            indicator,
            replace(signal, required_feature_ids=("unknown_feature",)),
            gate,
        )


def test_pipeline_warmup_must_exactly_match_data_requirements() -> None:
    requirements = _requirements()
    indicator, signal, gate = _descriptors()

    with pytest.raises(ValueError, match="warmup stream set"):
        replace(indicator, warmup=())
    with pytest.raises(ValueError, match="warmup count"):
        validate_pipeline_descriptors(
            requirements,
            replace(
                indicator,
                warmup=(StreamWarmup("sol_eur_bars_15m", 31),),
            ),
            signal,
            gate,
        )


def test_entry_gate_actor_state_dependencies_resolve_and_are_unique() -> None:
    requirements = _requirements()
    indicator, signal, gate = _descriptors()

    with pytest.raises(ValueError, match="actor_state dependency"):
        validate_pipeline_descriptors(
            requirements,
            indicator,
            signal,
            replace(gate, actor_state_ids=("other_state",)),
        )
    with pytest.raises(ValueError, match="duplicate gate dependency"):
        replace(gate, dependencies=gate.dependencies + (gate.dependencies[0],))


def test_pipeline_parser_rejects_unknown_fields_and_versions() -> None:
    raw = {
        "schema_version": "nt-v4-indicator-pipeline/v1",
        "pipeline_id": "eur_indicators/v2",
        "input_stream_ids": ["sol_eur_bars_15m"],
        "warmup": [
            {"stream_id": "sol_eur_bars_15m", "minimum_observations": 32}
        ],
        "configuration_digest": SHA_B,
        "ordered_feature_ids": ["deviation"],
        "output_schema": {"schema_id": "features", "schema_version": "v2"},
        "implementation_identity": {
            "component_id": "components",
            "version": "v2",
            "source_sha256": SHA_A,
        },
    }
    assert parse_indicator_pipeline_descriptor(raw).pipeline_id == "eur_indicators/v2"
    with pytest.raises(ValueError, match="unknown fields"):
        parse_indicator_pipeline_descriptor({**raw, "component": "catch-all"})
    with pytest.raises(ValueError, match="schema_version"):
        parse_indicator_pipeline_descriptor(
            {**raw, "schema_version": "nt-v4-indicator-pipeline/v2"}
        )


def test_signal_pipeline_parser_independently_rejects_unknown_fields_and_version() -> None:
    _, signal, _ = _descriptors()
    raw = signal.to_dict()

    assert parse_signal_pipeline_descriptor(raw) == signal
    with pytest.raises(ValueError, match="unknown fields"):
        parse_signal_pipeline_descriptor({**raw, "generic_component": {}})
    with pytest.raises(ValueError, match="schema_version"):
        parse_signal_pipeline_descriptor(
            {**raw, "schema_version": "nt-v4-signal-pipeline/v2"}
        )


def test_entry_gate_parser_independently_rejects_unknown_fields_and_version() -> None:
    _, _, gate = _descriptors()
    raw = gate.to_dict()

    assert parse_entry_gate_pipeline_descriptor(raw) == gate
    with pytest.raises(ValueError, match="unknown fields"):
        parse_entry_gate_pipeline_descriptor({**raw, "generic_component": {}})
    with pytest.raises(ValueError, match="schema_version"):
        parse_entry_gate_pipeline_descriptor(
            {**raw, "schema_version": "nt-v4-entry-gate-pipeline/v2"}
        )


def _simulation(requirements: DataRequirements) -> SimulationRequirements:
    return SimulationRequirements(
        schema_version=SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id=requirements.strategy_adapter_id,
        data_requirements_id=requirements.requirements_id,
        random_seed=7,
        account=AccountSettings(
            venue="XEUR",
            oms_type="NETTING",
            account_type="CASH",
            base_currency="EUR",
            starting_balance="2500",
            allow_cash_borrowing=False,
            frozen_account=False,
            leverage="1",
        ),
        engine=EngineSettings(
            use_random_ids=False,
            use_position_ids=True,
            routing=False,
            honor_reduce_only=True,
            internal_message_queue=True,
            bar_execution=True,
            adaptive_high_low_ordering=False,
            trade_execution=False,
            liquidity_consumption=False,
            queue_position=False,
        ),
        fill_model=FillModelSettings(
            probability_fill_on_limit="1",
            probability_slippage="0",
            random_seed=7,
            use_market_order_acks=False,
            price_protection=False,
        ),
        fee_model=FeeModelSettings(
            model_id="maker-taker/v1",
            maker_fee="0.0005",
            taker_fee="0.001",
        ),
        latency=LatencySettings(
            base_ns="0",
            insert_ns="0",
            update_ns="0",
            cancel_ns="0",
        ),
        input_order=(
            InputOrderRule("sol_eur_bars_15m", 0),
            InputOrderRule("eur_index_bars_15m", 1),
        ),
    )


def test_simulation_requirements_are_frozen_and_data_compatible() -> None:
    requirements = _requirements()
    simulation = _simulation(requirements)

    validate_simulation_requirements(simulation, requirements)
    assert simulation.schema_version == SIMULATION_REQUIREMENTS_SCHEMA_VERSION
    with pytest.raises(FrozenInstanceError):
        simulation.random_seed = 8  # type: ignore[misc]
    with pytest.raises(ValueError, match="data_requirements_id"):
        validate_simulation_requirements(
            replace(simulation, data_requirements_id="wrong"), requirements
        )


def test_simulation_requirements_and_nested_settings_roundtrip_canonically() -> None:
    simulation = _simulation(_requirements())
    canonical = canonical_json_bytes(simulation.to_dict())
    decoded = load_json_strict(canonical)

    assert isinstance(decoded, dict)
    restored = SimulationRequirements.from_dict(decoded)
    assert restored == simulation
    assert canonical_json_bytes(restored.to_dict()) == canonical


@pytest.mark.parametrize(
    "section",
    ["account", "engine", "fill_model", "fee_model", "latency"],
)
def test_simulation_nested_settings_reject_unknown_fields(section: str) -> None:
    raw = _simulation(_requirements()).to_dict()
    nested = raw[section]
    assert isinstance(nested, dict)
    raw[section] = {**nested, "unexpected": True}

    with pytest.raises(ValueError, match="unknown fields"):
        SimulationRequirements.from_dict(raw)


def test_simulation_parser_rejects_version_top_level_and_input_order_unknowns() -> None:
    raw = _simulation(_requirements()).to_dict()
    with pytest.raises(ValueError, match="schema_version"):
        SimulationRequirements.from_dict(
            {**raw, "schema_version": "nt-v4-simulation-requirements/v2"}
        )
    with pytest.raises(ValueError, match="unknown fields"):
        SimulationRequirements.from_dict({**raw, "operator_override": True})

    input_order = raw["input_order"]
    assert isinstance(input_order, list)
    first_rule = input_order[0]
    assert isinstance(first_rule, dict)
    raw["input_order"] = [{**first_rule, "unexpected": True}]
    with pytest.raises(ValueError, match="unknown fields"):
        SimulationRequirements.from_dict(raw)


@pytest.mark.parametrize(
    ("section", "field", "invalid"),
    [
        ("account", "starting_balance", 2500),
        ("engine", "bar_execution", 1),
        ("fill_model", "random_seed", True),
        ("fee_model", "maker_fee", 0.0005),
        ("latency", "base_ns", 0),
    ],
)
def test_simulation_nested_setting_parsers_reject_wrong_types(
    section: str, field: str, invalid: object
) -> None:
    raw = _simulation(_requirements()).to_dict()
    nested = raw[section]
    assert isinstance(nested, dict)
    raw[section] = {**nested, field: invalid}

    with pytest.raises((TypeError, ValueError)):
        SimulationRequirements.from_dict(raw)


def _observation(component_kind: str = "signal") -> ObservationEnvelope:
    return ObservationEnvelope.create(
        schema_version=OBSERVATION_SCHEMA_VERSION,
        evaluation_id=EvaluationId(
            ("1700000000000000000", "sol_eur_bars_15m"), "actor-1", 3
        ),
        stage_ordinal=2,
        component_kind=component_kind,
        component_id=f"fixture_{component_kind}",
        component_version="v2",
        implementation_digest=SHA_A,
        configuration_digest=SHA_B,
        input_digest=SHA_C,
        output_payload_schema_version=f"mean-revert-{component_kind}-output/v2",
        output_payload={"active": True, "strength": "0.25"},
        state_before_projection_digest=SHA_A,
        state_after_projection_digest=SHA_B,
        stage_outcome="PASS",
        final_decision=None,
        final_reason=None,
        causation_id="cause:3",
        trace_sequence=4,
    )


def test_observation_envelope_is_deeply_immutable_and_hash_bound() -> None:
    observation = _observation()

    assert observation.output_payload["active"] is True
    with pytest.raises(FrozenInstanceError):
        observation.stage_ordinal = 4  # type: ignore[misc]
    with pytest.raises(TypeError):
        observation.output_payload["active"] = False  # type: ignore[index]
    with pytest.raises(ValueError, match="output_payload_sha256"):
        replace(observation, output_payload_sha256="0" * 64)


def _trace_envelope(
    record_type: str,
    payload_schema_version: str,
    *,
    trace_sequence: int = 4,
    payload: Mapping[str, object] | None = None,
) -> TraceEnvelope:
    return TraceEnvelope.create(
        trace_sequence=trace_sequence,
        record_type=record_type,
        strategy_adapter_id="mean_revert_eur/v2",
        ts_event_ns="1700000000000000000",
        ts_init_ns="1700000000000000000",
        scope="SOL-EUR.XEUR",
        input_total_order_key=("1700000000000000000", "sol_eur_bars_15m"),
        causation_id="cause:3",
        payload_schema_version=payload_schema_version,
        payload={"status": "accepted"} if payload is None else payload,
    )


def _trace_schemas():
    return (
        contracts.TraceRecordSchema(
            record_type="signal",
            record_variant="actor_stage",
            payload_schema_version="mean-revert-signal-output/v2",
        ),
        contracts.TraceRecordSchema(
            record_type="gate",
            record_variant="actor_stage",
            payload_schema_version="mean-revert-gate-output/v2",
        ),
        contracts.TraceRecordSchema(
            record_type="order",
            record_variant="lifecycle_event",
            payload_schema_version="fixture-order-trace/v1",
        ),
        contracts.TraceRecordSchema(
            record_type="fill",
            record_variant="lifecycle_event",
            payload_schema_version="fixture-fill-trace/v1",
        ),
    )


def _actor_trace(component_kind: str = "signal") -> ActorStageTraceRecord:
    observation = _observation(component_kind)
    return ActorStageTraceRecord(
        envelope=_trace_envelope(
            component_kind,
            observation.output_payload_schema_version,
            payload=observation.output_payload,
        ),
        stage_context=observation,
    )


def _lifecycle_trace(record_type: str = "order") -> LifecycleEventTraceRecord:
    return LifecycleEventTraceRecord(
        envelope=_trace_envelope(
            record_type, f"fixture-{record_type}-trace/v1"
        ),
        event_context=LifecycleEventContext(
            event_id=f"{record_type}:7",
            event_ordinal=7,
            causal_evaluation_id="evaluation:3",
        ),
    )


def _fabricated_cross_partition_trace(
    record_type: str,
    record_variant: str,
) -> tuple[
    ActorStageTraceRecord | LifecycleEventTraceRecord,
    contracts.TraceRecordSchema,
]:
    if record_variant == "actor_stage":
        observation = _observation()
        object.__setattr__(observation, "component_kind", record_type)
        envelope = _trace_envelope(
            record_type,
            observation.output_payload_schema_version,
            payload=observation.output_payload,
        )
        record = object.__new__(ActorStageTraceRecord)
        object.__setattr__(record, "envelope", envelope)
        object.__setattr__(record, "stage_context", observation)
    else:
        envelope = _trace_envelope(
            record_type, f"fixture-{record_type}-trace/v1"
        )
        record = object.__new__(LifecycleEventTraceRecord)
        object.__setattr__(record, "envelope", envelope)
        object.__setattr__(
            record,
            "event_context",
            LifecycleEventContext(
                event_id=f"{record_type}:7",
                event_ordinal=7,
                causal_evaluation_id="evaluation:3",
            ),
        )
    schema = object.__new__(contracts.TraceRecordSchema)
    object.__setattr__(schema, "record_type", record_type)
    object.__setattr__(schema, "record_variant", record_variant)
    object.__setattr__(
        schema,
        "payload_schema_version",
        envelope.payload_schema_version,
    )
    return record, schema


def test_trace_parser_returns_registered_actor_and_lifecycle_variants() -> None:
    schemas = _trace_schemas()

    for component_kind in ("signal", "gate"):
        actor = _actor_trace(component_kind)
        contracts.validate_trace_record(actor, schemas)
        assert isinstance(
            parse_trace_record(
                trace_record_to_dict(actor), registered_schemas=schemas
            ),
            ActorStageTraceRecord,
        )
    for record_type in ("order", "fill"):
        lifecycle = _lifecycle_trace(record_type)
        contracts.validate_trace_record(lifecycle, schemas)
        assert isinstance(
            parse_trace_record(
                trace_record_to_dict(lifecycle), registered_schemas=schemas
            ),
            LifecycleEventTraceRecord,
        )


def test_lifecycle_record_rejects_actor_stage_type_directly() -> None:
    with pytest.raises(ValueError, match="partition"):
        _lifecycle_trace("signal")


def test_actor_record_rejects_lifecycle_type_directly() -> None:
    observation = _observation()
    object.__setattr__(observation, "component_kind", "order")

    with pytest.raises(ValueError, match="partition"):
        ActorStageTraceRecord(
            envelope=_trace_envelope(
                "order",
                observation.output_payload_schema_version,
                payload=observation.output_payload,
            ),
            stage_context=observation,
        )


@pytest.mark.parametrize(
    ("record_type", "record_variant"),
    [("signal", "lifecycle_event"), ("order", "actor_stage")],
)
def test_trace_schema_rejects_known_cross_partition_pairs(
    record_type: str,
    record_variant: str,
) -> None:
    with pytest.raises(ValueError, match="partition"):
        contracts.TraceRecordSchema(
            record_type=record_type,
            record_variant=record_variant,
            payload_schema_version="fixture-cross-partition/v1",
        )


@pytest.mark.parametrize(
    ("record_type", "record_variant"),
    [("signal", "lifecycle_event"), ("order", "actor_stage")],
)
def test_trace_schema_parser_rejects_known_cross_partition_pairs(
    record_type: str,
    record_variant: str,
) -> None:
    with pytest.raises(ValueError, match="partition"):
        contracts.TraceRecordSchema.from_dict(
            {
                "record_type": record_type,
                "record_variant": record_variant,
                "payload_schema_version": "fixture-cross-partition/v1",
            }
        )


@pytest.mark.parametrize(
    ("record_type", "record_variant"),
    [("signal", "lifecycle_event"), ("order", "actor_stage")],
)
def test_trace_validation_rejects_fabricated_cross_partition_records(
    record_type: str,
    record_variant: str,
) -> None:
    record, schema = _fabricated_cross_partition_trace(
        record_type, record_variant
    )

    with pytest.raises(ValueError, match="partition"):
        contracts.validate_trace_record(record, (schema,))


@pytest.mark.parametrize(
    ("record_type", "record_variant"),
    [("signal", "lifecycle_event"), ("order", "actor_stage")],
)
def test_serialized_trace_parser_rejects_cross_partition_records(
    record_type: str,
    record_variant: str,
) -> None:
    record, schema = _fabricated_cross_partition_trace(
        record_type, record_variant
    )

    with pytest.raises(ValueError, match="partition"):
        parse_trace_record(
            trace_record_to_dict(record),
            registered_schemas=(schema,),
        )


def test_registered_custom_lifecycle_trace_type_remains_supported() -> None:
    record = _lifecycle_trace("venue_heartbeat")
    schema = contracts.TraceRecordSchema(
        record_type="venue_heartbeat",
        record_variant="lifecycle_event",
        payload_schema_version=record.envelope.payload_schema_version,
    )

    contracts.validate_trace_record(record, (schema,))
    assert parse_trace_record(
        trace_record_to_dict(record), registered_schemas=(schema,)
    ) == record


def test_actor_stage_context_serializes_only_the_approved_projection() -> None:
    actor = _actor_trace()
    raw = trace_record_to_dict(actor)
    stage_context = raw["stage_context"]

    assert isinstance(stage_context, dict)
    assert set(stage_context) == {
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
    assert {
        "schema_version",
        "output_payload",
        "causation_id",
        "trace_sequence",
    }.isdisjoint(stage_context)
    assert stage_context["output_payload_schema_version"] == raw[
        "payload_schema_version"
    ]
    assert stage_context["output_payload_sha256"] == raw["payload_sha256"]
    assert raw["payload"] == {"active": True, "strength": "0.25"}


def test_actor_stage_projection_roundtrips_and_rejects_unknown_fields() -> None:
    actor = _actor_trace()
    schemas = _trace_schemas()
    raw = trace_record_to_dict(actor)

    assert parse_trace_record(raw, registered_schemas=schemas) == actor

    stage_context = raw["stage_context"]
    assert isinstance(stage_context, dict)
    raw["stage_context"] = {**stage_context, "output_payload": {}}
    with pytest.raises(ValueError, match="unknown fields"):
        parse_trace_record(raw, registered_schemas=schemas)


def test_trace_record_schema_is_frozen_strict_and_source_reviewable() -> None:
    schema = _trace_schemas()[0]

    assert contracts.TraceRecordSchema.from_dict(schema.to_dict()) == schema
    with pytest.raises(FrozenInstanceError):
        schema.record_type = "other"  # type: ignore[misc]
    with pytest.raises(ValueError, match="unknown fields"):
        contracts.TraceRecordSchema.from_dict({**schema.to_dict(), "extra": True})
    with pytest.raises(ValueError, match="duplicate registered record_type"):
        contracts.validate_trace_record(_actor_trace(), (schema, schema))

    class EvilTraceRecordSchema(contracts.TraceRecordSchema):
        def to_dict(self) -> dict[str, str]:
            return {
                "record_type": "attacker",
                "record_variant": "actor_stage",
                "payload_schema_version": "attacker/v1",
            }

    with pytest.raises(TypeError, match="TraceRecordSchema"):
        contracts.validate_trace_record(
            _actor_trace(),
            (
                EvilTraceRecordSchema(
                    schema.record_type,
                    schema.record_variant,
                    schema.payload_schema_version,
                ),
            ),
        )


@pytest.mark.parametrize(
    "variant",
    [TextSubclass("actor_stage"), HashEqualitySpoof()],
)
def test_trace_record_schema_rejects_nonexact_variant_before_membership(
    variant: object,
) -> None:
    with pytest.raises(TypeError, match="record_variant.*exact string"):
        contracts.TraceRecordSchema(
            record_type="signal",
            record_variant=variant,  # type: ignore[arg-type]
            payload_schema_version="mean-revert-signal-output/v2",
        )


def test_trace_validation_rejects_fabricated_cross_partition_variant() -> None:
    actor = _actor_trace()
    schema = object.__new__(contracts.TraceRecordSchema)
    object.__setattr__(schema, "record_type", "signal")
    object.__setattr__(schema, "record_variant", CrossPartitionVariant())
    object.__setattr__(
        schema,
        "payload_schema_version",
        actor.envelope.payload_schema_version,
    )

    with pytest.raises(TypeError, match="record_variant.*exact string"):
        contracts.validate_trace_record(actor, (schema,))


def test_trace_union_rejects_wrong_nullability_unknown_fields_and_bad_hash() -> None:
    actor = _actor_trace()
    schemas = _trace_schemas()
    raw = trace_record_to_dict(actor)
    raw["event_context"] = {
        "event_id": "unexpected",
        "event_ordinal": 0,
        "causal_evaluation_id": None,
    }
    with pytest.raises(ValueError, match="event_context"):
        parse_trace_record(raw, registered_schemas=schemas)

    raw = trace_record_to_dict(actor)
    raw["surprise"] = True
    with pytest.raises(ValueError, match="unknown fields"):
        parse_trace_record(raw, registered_schemas=schemas)

    raw = trace_record_to_dict(actor)
    raw["payload_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="payload_sha256"):
        parse_trace_record(raw, registered_schemas=schemas)

    raw = trace_record_to_dict(actor)
    raw["record_variant"] = "lifecycle_event"
    with pytest.raises(ValueError, match="partition"):
        parse_trace_record(raw, registered_schemas=schemas)


def test_actor_stage_trace_binds_type_sequence_order_key_and_causation() -> None:
    observation = _observation()
    envelope = _trace_envelope(
        "signal",
        observation.output_payload_schema_version,
        payload=observation.output_payload,
    )

    ActorStageTraceRecord(envelope=envelope, stage_context=observation)
    with pytest.raises(ValueError, match="record_type"):
        ActorStageTraceRecord(
            envelope=replace(envelope, record_type="gate"),
            stage_context=observation,
        )
    with pytest.raises(ValueError, match="record_type"):
        ActorStageTraceRecord(
            envelope=replace(envelope, record_type="actor_stage"),
            stage_context=observation,
        )
    with pytest.raises(ValueError, match="trace_sequence"):
        ActorStageTraceRecord(
            envelope=replace(envelope, trace_sequence=5),
            stage_context=observation,
        )
    with pytest.raises(ValueError, match="input_total_order_key"):
        ActorStageTraceRecord(
            envelope=replace(envelope, input_total_order_key=("different",)),
            stage_context=observation,
        )
    with pytest.raises(ValueError, match="causation_id"):
        ActorStageTraceRecord(
            envelope=replace(envelope, causation_id="different-cause"),
            stage_context=observation,
        )
    with pytest.raises(ValueError, match="payload_schema_version"):
        ActorStageTraceRecord(
            envelope=_trace_envelope(
                "signal",
                "other-signal-output/v1",
                payload=observation.output_payload,
            ),
            stage_context=observation,
        )
    with pytest.raises(ValueError, match="payload"):
        ActorStageTraceRecord(
            envelope=_trace_envelope(
                "signal",
                observation.output_payload_schema_version,
                payload={"active": False, "strength": "0.25"},
            ),
            stage_context=observation,
        )


def test_lifecycle_trace_requires_exact_variant_record_type() -> None:
    context = LifecycleEventContext(
        event_id="order:7", event_ordinal=7, causal_evaluation_id="evaluation:3"
    )

    with pytest.raises(ValueError, match="record_type"):
        LifecycleEventTraceRecord(
            envelope=_trace_envelope(
                "lifecycle_event", "fixture-order-trace/v1"
            ),
            event_context=context,
        )


def test_trace_registry_rejects_wrong_type_variant_and_payload_schema() -> None:
    schemas = _trace_schemas()

    with pytest.raises(ValueError, match="payload schema"):
        contracts.validate_trace_record(
            _actor_trace(),
            (
                replace(schemas[0], payload_schema_version="unreviewed/v1"),
                *schemas[1:],
            ),
        )
    with pytest.raises(ValueError, match="registered trace record"):
        contracts.validate_trace_record(_lifecycle_trace("position"), schemas)
    with pytest.raises(ValueError, match="partition"):
        contracts.validate_trace_record(
            _lifecycle_trace("order"),
            (
                contracts.TraceRecordSchema(
                    record_type="order",
                    record_variant="actor_stage",
                    payload_schema_version="fixture-order-trace/v1",
                ),
            ),
        )


def test_lifecycle_event_context_serialization_remains_exact() -> None:
    raw = trace_record_to_dict(_lifecycle_trace("fill"))

    assert raw["stage_context"] is None
    assert raw["event_context"] == {
        "event_id": "fill:7",
        "event_ordinal": 7,
        "causal_evaluation_id": "evaluation:3",
    }
