"""Portable strategy-adapter fixture with no production-strategy defaults."""

from __future__ import annotations

import hashlib

from ..canonical import canonical_json_bytes
from ..contracts import (
    DATA_REQUIREMENTS_SCHEMA_VERSION,
    ENTRY_GATE_PIPELINE_SCHEMA_VERSION,
    GATE_OUTCOME_SCHEMA_VERSION,
    INDICATOR_PIPELINE_SCHEMA_VERSION,
    SIGNAL_PIPELINE_SCHEMA_VERSION,
    SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
    AccountSettings,
    DataRequirements,
    DataStreamWarmup,
    DependencyKind,
    EngineSettings,
    EntryGatePipelineDescriptor,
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
    MarketType,
    SchemaReference,
    SignalPipelineDescriptor,
    SignalPriorityMode,
    SignalSelectionSemantics,
    SimulationRequirements,
    StrategyExtensionPayload,
    StreamKind,
    StreamRequirement,
    StreamWarmup,
    validate_pipeline_descriptors,
    validate_simulation_requirements,
)
from . import (
    OBSERVATION_BINDING_SCHEMA_VERSION,
    ObservationBinding,
    ObservationStageBinding,
)


_ADAPTER_ID = "synthetic_portable/v1"
_SOURCE_BINDING_ID = "synthetic-portability-fixture/v1"
_STREAM_ID = "alpha_eur_15m"


def _document_digest(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


class SyntheticValidationAdapter:
    """Complete fixture adapter demonstrating strategy/provider portability."""

    adapter_id = _ADAPTER_ID

    def __init__(self) -> None:
        with open(__file__, "rb") as source_stream:
            source_sha256 = hashlib.sha256(source_stream.read()).hexdigest()
        self._source_sha256 = source_sha256
        self._requirements = self._build_requirements()
        self._descriptors = self._build_descriptors(source_sha256)
        self._observation = self._build_observation(source_sha256)
        self._simulation = self._build_simulation()
        validate_pipeline_descriptors(
            self._requirements,
            *self._descriptors,
        )
        validate_simulation_requirements(
            self._simulation,
            self._requirements,
        )

    def _build_requirements(self) -> DataRequirements:
        return DataRequirements(
            schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
            strategy_adapter_id=self.adapter_id,
            source_binding_id=_SOURCE_BINDING_ID,
            provider_adapter_id="fixture_public/v2",
            provider_capability_id="fixture-candles/v2",
            venue="XEUR",
            market_type=MarketType.SPOT,
            instrument_selectors=(
                InstrumentSelector.create(
                    instrument_key="ALPHA/EUR",
                    roles=(InstrumentRole.TRADABLE,),
                    selector_schema_version="fixture-selector/v2",
                    selector_payload={"instrument_code": "ALPHA-EUR"},
                ),
            ),
            streams=(
                StreamRequirement(
                    stream_id=_STREAM_ID,
                    instrument_key="ALPHA/EUR",
                    data_kind=StreamKind.BAR,
                    duration_ns="900000000000",
                    price_type="last",
                    aggregation_type="external",
                    required_provider_capability_id="fixture-candles/v2",
                ),
            ),
            warmup=(
                DataStreamWarmup(
                    stream_id=_STREAM_ID,
                    minimum_observations=12,
                    max_staleness_ns="1800000000000",
                ),
            ),
            cutoff_alignment_ns="900000000000",
            required_metadata_field_ids=(
                "currency",
                "price_precision",
                "size_precision",
            ),
            strategy_extension=StrategyExtensionPayload.create(
                schema_version="synthetic-portable-extension/v1",
                payload={
                    "risk_budget": "1000",
                    "session_policy": "continuous",
                },
            ),
        )

    def _build_descriptors(
        self,
        source_sha256: str,
    ) -> tuple[
        IndicatorPipelineDescriptor,
        SignalPipelineDescriptor,
        EntryGatePipelineDescriptor,
    ]:
        indicator = IndicatorPipelineDescriptor(
            schema_version=INDICATOR_PIPELINE_SCHEMA_VERSION,
            pipeline_id="synthetic.range_volume/v3",
            input_stream_ids=(_STREAM_ID,),
            warmup=(
                StreamWarmup(
                    stream_id=_STREAM_ID,
                    minimum_observations=12,
                ),
            ),
            configuration_digest=_document_digest(
                {"range_window": 8, "volume_window": 12}
            ),
            ordered_feature_ids=("range_expansion", "volume_impulse"),
            output_schema=SchemaReference(
                schema_id="synthetic_features",
                schema_version="synthetic-feature-output/v3",
            ),
            implementation_identity=ImplementationIdentity(
                component_id="synthetic_range_volume",
                version="v3",
                source_sha256=source_sha256,
            ),
        )
        signal = SignalPipelineDescriptor(
            schema_version=SIGNAL_PIPELINE_SCHEMA_VERSION,
            pipeline_id="synthetic.portable_signals/v2",
            required_feature_ids=("range_expansion", "volume_impulse"),
            ordered_signal_ids=(
                "breakout_long",
                "fade_long",
                "stand_aside",
            ),
            selection_semantics=SignalSelectionSemantics(
                priority_mode=SignalPriorityMode.FIRST_MATCH,
                priority_order=(
                    "breakout_long",
                    "fade_long",
                    "stand_aside",
                ),
                fallback_signal_id="stand_aside",
            ),
            configuration_digest=_document_digest(
                {"breakout_threshold": "1.5", "fade_threshold": "0.5"}
            ),
            output_schema=SchemaReference(
                schema_id="synthetic_signals",
                schema_version="synthetic-signal-output/v2",
            ),
            implementation_identity=ImplementationIdentity(
                component_id="synthetic_portable_signals",
                version="v2",
                source_sha256=source_sha256,
            ),
        )
        entry_gate = EntryGatePipelineDescriptor(
            schema_version=ENTRY_GATE_PIPELINE_SCHEMA_VERSION,
            pipeline_id="synthetic.portable_entry_gates/v4",
            ordered_gate_ids=("session_open", "risk_budget"),
            actor_state_ids=("available_budget",),
            dependencies=(
                GateDependency(
                    gate_id="session_open",
                    dependency_kind=DependencyKind.STREAM,
                    dependency_id=_STREAM_ID,
                ),
                GateDependency(
                    gate_id="risk_budget",
                    dependency_kind=DependencyKind.GATE,
                    dependency_id="session_open",
                ),
                GateDependency(
                    gate_id="risk_budget",
                    dependency_kind=DependencyKind.ACTOR_STATE,
                    dependency_id="available_budget",
                ),
            ),
            outcome_schema=GateOutcomeSchema(
                schema_version=GATE_OUTCOME_SCHEMA_VERSION,
                outcomes=(
                    GateOutcome.PASS,
                    GateOutcome.BLOCK,
                    GateOutcome.NOT_APPLICABLE,
                ),
            ),
            final_decision_schema=SchemaReference(
                schema_id="synthetic_entry_decision",
                schema_version="synthetic-entry-decision/v4",
            ),
            actor_implementation_identity=ImplementationIdentity(
                component_id="synthetic_portable_actor",
                version="v4",
                source_sha256=source_sha256,
            ),
        )
        return indicator, signal, entry_gate

    def _build_observation(self, source_sha256: str) -> ObservationBinding:
        return ObservationBinding(
            schema_version=OBSERVATION_BINDING_SCHEMA_VERSION,
            strategy_adapter_id=self.adapter_id,
            configuration_digest=_document_digest({"observer_mode": "non_returning"}),
            observer_source_sha256=source_sha256,
            stages=(
                ObservationStageBinding(
                    component_kind="indicator",
                    component_id="synthetic_indicators",
                    component_version="v3",
                    output_payload_schema_version=("synthetic-feature-output/v3"),
                ),
                ObservationStageBinding(
                    component_kind="signal",
                    component_id="synthetic_signals",
                    component_version="v2",
                    output_payload_schema_version=("synthetic-signal-output/v2"),
                ),
                ObservationStageBinding(
                    component_kind="gate",
                    component_id="session_open",
                    component_version="v4",
                    output_payload_schema_version=("synthetic-gate-outcome/v1"),
                ),
                ObservationStageBinding(
                    component_kind="gate",
                    component_id="risk_budget",
                    component_version="v4",
                    output_payload_schema_version=("synthetic-gate-outcome/v1"),
                ),
                ObservationStageBinding(
                    component_kind="decision",
                    component_id="entry_decision",
                    component_version="v4",
                    output_payload_schema_version=("synthetic-entry-decision/v4"),
                ),
            ),
        )

    def _build_simulation(self) -> SimulationRequirements:
        return SimulationRequirements(
            schema_version=SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
            strategy_adapter_id=self.adapter_id,
            data_requirements_id=self._requirements.requirements_id,
            random_seed=17,
            account=AccountSettings(
                venue="XEUR",
                oms_type="NETTING",
                account_type="CASH",
                base_currency="EUR",
                starting_balance="10000",
                allow_cash_borrowing=False,
                frozen_account=False,
                leverage="1",
            ),
            engine=EngineSettings(
                use_random_ids=False,
                use_position_ids=False,
                routing=True,
                honor_reduce_only=True,
                internal_message_queue=True,
                bar_execution=True,
                adaptive_high_low_ordering=True,
                trade_execution=False,
                liquidity_consumption=True,
                queue_position=False,
            ),
            fill_model=FillModelSettings(
                probability_fill_on_limit="1",
                probability_slippage="0",
                random_seed=17,
                use_market_order_acks=False,
                price_protection=True,
            ),
            fee_model=FeeModelSettings(
                model_id="maker_taker",
                maker_fee="0",
                taker_fee="0",
            ),
            latency=LatencySettings(
                base_ns="1000",
                insert_ns="2000",
                update_ns="2000",
                cancel_ns="2000",
            ),
            input_order=(InputOrderRule(stream_id=_STREAM_ID, priority=0),),
        )

    def data_requirements(self) -> DataRequirements:
        return self._build_requirements()

    def pipeline_descriptors(
        self,
    ) -> tuple[
        IndicatorPipelineDescriptor,
        SignalPipelineDescriptor,
        EntryGatePipelineDescriptor,
    ]:
        return self._build_descriptors(self._source_sha256)

    def observation_contract(self) -> ObservationBinding:
        return self._build_observation(self._source_sha256)

    def simulation_requirements(self) -> SimulationRequirements:
        return self._build_simulation()

    def contract_digests(self) -> dict[str, str]:
        indicator, signal, entry_gate = self._descriptors
        documents = {
            "data_requirements_sha256": self._requirements.to_dict(),
            "indicator_descriptor_sha256": indicator.to_dict(),
            "signal_descriptor_sha256": signal.to_dict(),
            "entry_gate_descriptor_sha256": entry_gate.to_dict(),
            "observation_contract_sha256": self._observation.to_dict(),
            "simulation_requirements_sha256": self._simulation.to_dict(),
        }
        return {
            name: _document_digest(document) for name, document in documents.items()
        }


__all__ = ["SyntheticValidationAdapter"]
