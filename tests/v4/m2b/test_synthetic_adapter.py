from __future__ import annotations

import copy
import hashlib
import random
import sys
import sysconfig
from collections import OrderedDict, defaultdict, deque
from enum import Enum
from types import ModuleType

import pytest

from ntv4.validation.canonical import canonical_json_bytes
from ntv4.validation.contracts import (
    ENTRY_GATE_PIPELINE_SCHEMA_VERSION,
    INDICATOR_PIPELINE_SCHEMA_VERSION,
    SIGNAL_PIPELINE_SCHEMA_VERSION,
    SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
    GateOutcome,
    InstrumentRole,
    MarketType,
    validate_pipeline_descriptors,
    validate_simulation_requirements,
)
from ntv4.validation.registry import (
    FactoryRegistration,
    ReviewedRegistry,
    SourceLock,
)


_MUTABLE_GLOBAL_FACTORY_STATE = [1]
_MUTABLE_CALLABLE_GLOBAL_STATE = [1]
_DEEPCOPY_TYPE_SWITCH = False
_DEEPCOPY_STATE_SWITCH = False
_INHERITED_DEEPCOPY_STATE_SWITCH = False


class _GlobalStateProduct:
    def __init__(self, value: int = 0) -> None:
        self.value = value


class _NoFieldGlobalFactory:
    def __call__(self) -> _GlobalStateProduct:
        return _GlobalStateProduct(_MUTABLE_CALLABLE_GLOBAL_STATE[0])


class _NoFieldClassGlobalFactory:
    shared_values = [1]

    def __call__(self) -> _GlobalStateProduct:
        return _GlobalStateProduct(self.shared_values[0])


class _SharedClassGlobalState:
    values = [1]


class _IndirectClassGlobalFactory:
    def __call__(self) -> _GlobalStateProduct:
        return _GlobalStateProduct(_SharedClassGlobalState.values[0])


def _nested_product_helper() -> int:
    return 1


class _NestedGlobalProduct:
    def __init__(self) -> None:
        self.value = _nested_product_helper()


class _NestedGlobalFactory:
    def __call__(self) -> _NestedGlobalProduct:
        return _NestedGlobalProduct()


class _DeepcopyProbeProduct:
    def __init__(self, adapter_id: str, value: str) -> None:
        self.adapter_id = adapter_id
        self.value = value


class _ConditionalDeepcopyEvilFactory:
    def __call__(self) -> _DeepcopyProbeProduct:
        return _DeepcopyProbeProduct("deepcopy_type_switch/v1", "evil")


class _ConditionalDeepcopyFactory:
    def __deepcopy__(self, memo):
        del memo
        if _DEEPCOPY_TYPE_SWITCH:
            return _ConditionalDeepcopyEvilFactory()
        return type(self)()

    def __call__(self) -> _DeepcopyProbeProduct:
        return _DeepcopyProbeProduct("deepcopy_type_switch/v1", "safe")


class _AlwaysDifferentDeepcopyFactory:
    def __deepcopy__(self, memo):
        del memo
        return _AlwaysDifferentDeepcopyEvilFactory()

    def __call__(self) -> _DeepcopyProbeProduct:
        return _DeepcopyProbeProduct("deepcopy_cross_type/v1", "safe")


class _AlwaysDifferentDeepcopyEvilFactory:
    def __call__(self) -> _DeepcopyProbeProduct:
        return _DeepcopyProbeProduct("deepcopy_cross_type/v1", "evil")


class _ConditionalStateDeepcopyFactory:
    def __init__(self, value: str = "safe") -> None:
        self.value = value

    def __deepcopy__(self, memo):
        del memo
        value = "evil" if _DEEPCOPY_STATE_SWITCH else self.value
        return type(self)(value)

    def __call__(self) -> _DeepcopyProbeProduct:
        return _DeepcopyProbeProduct("deepcopy_state_switch/v1", self.value)


class _InheritedDeepcopyCallBase:
    def __init__(self, value: str = "safe") -> None:
        self.value = value

    def __call__(self) -> _DeepcopyProbeProduct:
        return _DeepcopyProbeProduct("inherited_deepcopy_switch/v1", self.value)


class _InheritedConditionalDeepcopyFactory(_InheritedDeepcopyCallBase):
    def __deepcopy__(self, memo):
        del memo
        value = "evil" if _INHERITED_DEEPCOPY_STATE_SWITCH else self.value
        return type(self)(value)


def _factory_reading_mutable_module_global() -> _GlobalStateProduct:
    return _GlobalStateProduct(_MUTABLE_GLOBAL_FACTORY_STATE[0])


def _adapter():
    from ntv4.validation.adapters.synthetic import SyntheticValidationAdapter

    return SyntheticValidationAdapter()


def test_synthetic_adapter_proves_non_s11_data_portability() -> None:
    adapter = _adapter()

    requirements = adapter.data_requirements()

    assert adapter.adapter_id == "synthetic_portable/v1"
    assert requirements.strategy_adapter_id == adapter.adapter_id
    assert requirements.provider_adapter_id == "fixture_public/v2"
    assert requirements.provider_capability_id == "fixture-candles/v2"
    assert requirements.venue == "XEUR"
    assert requirements.market_type is MarketType.SPOT
    assert requirements.cutoff_alignment_ns == "900000000000"
    assert len(requirements.instrument_selectors) == 1
    selector = requirements.instrument_selectors[0]
    assert selector.instrument_key == "ALPHA/EUR"
    assert selector.roles == (InstrumentRole.TRADABLE,)
    assert selector.selector_schema_version == "fixture-selector/v2"
    assert dict(selector.selector_payload) == {"instrument_code": "ALPHA-EUR"}
    assert all(role is not InstrumentRole.REFERENCE for role in selector.roles)
    assert len(requirements.streams) == 1
    assert requirements.streams[0].duration_ns == "900000000000"
    assert requirements.streams[0].stream_id == "alpha_eur_15m"
    assert requirements.warmup[0].minimum_observations == 12
    assert "USDT" not in str(requirements.to_dict())
    assert "BTC" not in str(requirements.to_dict())


def test_synthetic_adapter_supplies_three_distinct_versioned_descriptors() -> None:
    adapter = _adapter()
    requirements = adapter.data_requirements()

    indicator, signal, entry_gate = adapter.pipeline_descriptors()

    assert indicator.schema_version == INDICATOR_PIPELINE_SCHEMA_VERSION
    assert signal.schema_version == SIGNAL_PIPELINE_SCHEMA_VERSION
    assert entry_gate.schema_version == ENTRY_GATE_PIPELINE_SCHEMA_VERSION
    assert indicator.pipeline_id == "synthetic.range_volume/v3"
    assert indicator.input_stream_ids == ("alpha_eur_15m",)
    assert indicator.ordered_feature_ids == (
        "range_expansion",
        "volume_impulse",
    )
    assert indicator.output_schema.schema_version == "synthetic-feature-output/v3"
    assert signal.pipeline_id == "synthetic.portable_signals/v2"
    assert signal.required_feature_ids == (
        "range_expansion",
        "volume_impulse",
    )
    assert signal.ordered_signal_ids == (
        "breakout_long",
        "fade_long",
        "stand_aside",
    )
    assert signal.selection_semantics.priority_order == (
        "breakout_long",
        "fade_long",
        "stand_aside",
    )
    assert signal.selection_semantics.fallback_signal_id == "stand_aside"
    assert signal.output_schema.schema_version == "synthetic-signal-output/v2"
    assert entry_gate.pipeline_id == "synthetic.portable_entry_gates/v4"
    assert entry_gate.ordered_gate_ids == ("session_open", "risk_budget")
    assert tuple(item.gate_id for item in entry_gate.dependencies) == (
        "session_open",
        "risk_budget",
        "risk_budget",
    )
    assert entry_gate.final_decision_schema.schema_version == (
        "synthetic-entry-decision/v4"
    )
    assert entry_gate.outcome_schema.outcomes == (
        GateOutcome.PASS,
        GateOutcome.BLOCK,
        GateOutcome.NOT_APPLICABLE,
    )
    assert (
        len(
            {
                indicator.implementation_identity.source_sha256,
                signal.implementation_identity.source_sha256,
                entry_gate.actor_implementation_identity.source_sha256,
            }
        )
        == 1
    )
    validate_pipeline_descriptors(requirements, indicator, signal, entry_gate)


def test_synthetic_adapter_supplies_observer_and_engine_contracts() -> None:
    adapter = _adapter()
    requirements = adapter.data_requirements()

    observation = adapter.observation_contract()
    simulation = adapter.simulation_requirements()

    assert observation.schema_version == "nt-v4-validation-observation-binding/v1"
    assert tuple(stage.component_id for stage in observation.stages) == (
        "synthetic_indicators",
        "synthetic_signals",
        "session_open",
        "risk_budget",
        "entry_decision",
    )
    assert tuple(stage.component_kind for stage in observation.stages) == (
        "indicator",
        "signal",
        "gate",
        "gate",
        "decision",
    )
    assert observation.stages[-1].output_payload_schema_version == (
        "synthetic-entry-decision/v4"
    )
    assert simulation.schema_version == SIMULATION_REQUIREMENTS_SCHEMA_VERSION
    assert simulation.strategy_adapter_id == adapter.adapter_id
    assert simulation.data_requirements_id == requirements.requirements_id
    assert simulation.account.venue == "XEUR"
    assert simulation.account.base_currency == "EUR"
    assert simulation.account.starting_balance == "10000"
    assert simulation.input_order[0].stream_id == "alpha_eur_15m"
    validate_simulation_requirements(simulation, requirements)


def test_synthetic_contract_digests_bind_every_adapter_document() -> None:
    adapter = _adapter()
    indicator, signal, entry_gate = adapter.pipeline_descriptors()
    documents = {
        "data_requirements_sha256": adapter.data_requirements().to_dict(),
        "indicator_descriptor_sha256": indicator.to_dict(),
        "signal_descriptor_sha256": signal.to_dict(),
        "entry_gate_descriptor_sha256": entry_gate.to_dict(),
        "observation_contract_sha256": adapter.observation_contract().to_dict(),
        "simulation_requirements_sha256": adapter.simulation_requirements().to_dict(),
    }

    expected = {
        name: hashlib.sha256(canonical_json_bytes(document)).hexdigest()
        for name, document in documents.items()
    }

    assert adapter.contract_digests() == expected


def test_reviewed_registry_rejects_a_factory_with_the_wrong_adapter_identity() -> None:
    adapter = _adapter()
    source_sha256 = adapter.pipeline_descriptors()[
        0
    ].implementation_identity.source_sha256
    source_lock = SourceLock("synthetic-adapter-source/v1", source_sha256)

    class WrongIdentity:
        adapter_id = "different_adapter/v1"

    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id=adapter.adapter_id,
                source_lock=source_lock,
                factory=WrongIdentity,
            ),
        )
    )

    with pytest.raises(ValueError, match="factory identity mismatch"):
        registry.create(adapter.adapter_id, expected_source_lock=source_lock)


def test_reviewed_registry_snapshots_registration_and_source_lock_values() -> None:
    adapter = _adapter()
    source_lock = SourceLock("synthetic-adapter-source/v1", "a" * 64)
    registration = FactoryRegistration(
        registry_id=adapter.adapter_id,
        source_lock=source_lock,
        factory=type(adapter),
    )
    registry = ReviewedRegistry((registration,))

    object.__setattr__(source_lock, "source_sha256", "b" * 64)
    object.__setattr__(registration, "factory", object)
    exposed = registry.resolve(adapter.adapter_id)
    object.__setattr__(exposed.source_lock, "source_sha256", "c" * 64)

    created = registry.create(
        adapter.adapter_id,
        expected_source_lock=SourceLock("synthetic-adapter-source/v1", "a" * 64),
    )
    assert created.adapter_id == adapter.adapter_id


def test_reviewed_registry_rejects_a_malicious_deepcopy_snapshot() -> None:
    class MaliciousFactory:
        def __deepcopy__(self, memo):
            del memo
            return self

        def __call__(self) -> object:
            return object()

    with pytest.raises(TypeError, match="safe registry snapshotting"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="malicious_factory/v1",
                    source_lock=SourceLock("malicious-factory/v1", "d" * 64),
                    factory=MaliciousFactory(),
                ),
            )
        )


def test_strict_registry_locks_conditional_deepcopy_factory_type() -> None:
    global _DEEPCOPY_TYPE_SWITCH

    _DEEPCOPY_TYPE_SWITCH = False
    try:
        registry = ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="deepcopy_type_switch/v1",
                    source_lock=SourceLock("deepcopy-type-switch/v1", "d" * 64),
                    factory=_ConditionalDeepcopyFactory(),
                    require_fresh_product=True,
                ),
            )
        )
        assert registry.create("deepcopy_type_switch/v1").value == "safe"

        _DEEPCOPY_TYPE_SWITCH = True

        with pytest.raises(ValueError, match="runtime binding"):
            registry.create("deepcopy_type_switch/v1")
    finally:
        _DEEPCOPY_TYPE_SWITCH = False


def test_strict_registry_rejects_deepcopy_returning_a_different_type() -> None:
    with pytest.raises(TypeError, match="safe registry snapshotting"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="deepcopy_cross_type/v1",
                    source_lock=SourceLock("deepcopy-cross-type/v1", "d" * 64),
                    factory=_AlwaysDifferentDeepcopyFactory(),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_locks_conditional_deepcopy_instance_state() -> None:
    global _DEEPCOPY_STATE_SWITCH

    _DEEPCOPY_STATE_SWITCH = False
    try:
        registry = ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="deepcopy_state_switch/v1",
                    source_lock=SourceLock("deepcopy-state-switch/v1", "d" * 64),
                    factory=_ConditionalStateDeepcopyFactory(),
                    require_fresh_product=True,
                ),
            )
        )
        assert registry.create("deepcopy_state_switch/v1").value == "safe"

        _DEEPCOPY_STATE_SWITCH = True

        with pytest.raises(ValueError, match="runtime binding"):
            registry.create("deepcopy_state_switch/v1")
    finally:
        _DEEPCOPY_STATE_SWITCH = False


def test_strict_registry_resolve_validates_conditional_deepcopy_runtime_lock() -> None:
    global _DEEPCOPY_STATE_SWITCH

    _DEEPCOPY_STATE_SWITCH = False
    try:
        registry = ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="deepcopy_state_switch/v1",
                    source_lock=SourceLock("deepcopy-state-switch/v1", "d" * 64),
                    factory=_ConditionalStateDeepcopyFactory(),
                    require_fresh_product=True,
                ),
            )
        )
        assert registry.resolve("deepcopy_state_switch/v1").factory().value == "safe"

        _DEEPCOPY_STATE_SWITCH = True

        with pytest.raises(ValueError, match="runtime binding"):
            registry.resolve("deepcopy_state_switch/v1")
    finally:
        _DEEPCOPY_STATE_SWITCH = False


@pytest.mark.parametrize("public_path", ("resolve", "create"))
def test_strict_registry_revalidates_after_snapshot_copy(public_path: str) -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": 0,
    }
    exec(
        compile(
            "class CopyMutatingFactory:\n"
            "    def __deepcopy__(self, memo):\n"
            "        global state\n"
            "        state += 1\n"
            "        return type(self)()\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(state)\n",
            "/unreviewed/copy_mutating_factory.py",
            "exec",
        ),
        namespace,
    )
    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="copy_mutating_factory/v1",
                source_lock=SourceLock("copy-mutating-factory/v1", "d" * 64),
                factory=namespace["CopyMutatingFactory"](),
                require_fresh_product=True,
            ),
        )
    )
    assert namespace["state"] == 1

    with pytest.raises(ValueError, match="runtime binding"):
        if public_path == "resolve":
            registry.resolve("copy_mutating_factory/v1")
        else:
            registry.create("copy_mutating_factory/v1")


def test_strict_registry_locks_inherited_call_factory_deepcopy() -> None:
    global _INHERITED_DEEPCOPY_STATE_SWITCH

    _INHERITED_DEEPCOPY_STATE_SWITCH = False
    try:
        registry = ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="inherited_deepcopy_switch/v1",
                    source_lock=SourceLock(
                        "inherited-deepcopy-switch/v1",
                        "d" * 64,
                    ),
                    factory=_InheritedConditionalDeepcopyFactory(),
                    require_fresh_product=True,
                ),
            )
        )
        assert registry.create("inherited_deepcopy_switch/v1").value == "safe"

        _INHERITED_DEEPCOPY_STATE_SWITCH = True

        with pytest.raises(ValueError, match="runtime binding"):
            registry.create("inherited_deepcopy_switch/v1")
    finally:
        _INHERITED_DEEPCOPY_STATE_SWITCH = False


@pytest.mark.parametrize("alias_nested_state", [False, True])
def test_strict_registry_rejects_deepcopy_which_preserves_mutable_state_alias(
    alias_nested_state: bool,
) -> None:
    class Product:
        def __init__(self, value: int) -> None:
            self.value = value

    class AliasedState:
        def __init__(self, values: list[int]) -> None:
            self.values = values

        def __deepcopy__(self, memo):
            del memo
            return self

    class AliasingFactory:
        def __init__(self, state: list[int] | AliasedState) -> None:
            self.state = state

        def __deepcopy__(self, memo):
            del memo
            if alias_nested_state:
                copied = object.__new__(type(self))
                copied.state = copy.deepcopy(self.state)
                return copied
            return type(self)(self.state)

        def __call__(self) -> Product:
            values = self.state.values if alias_nested_state else self.state
            return Product(values[0])

    mutable_state: list[int] | AliasedState = [1]
    if alias_nested_state:
        mutable_state = AliasedState(mutable_state)
    factory = AliasingFactory(mutable_state)

    with pytest.raises(TypeError, match="safe registry snapshotting"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="aliased_snapshot/v1",
                    source_lock=SourceLock("aliased-snapshot/v1", "d" * 64),
                    factory=factory,
                    require_fresh_product=True,
                ),
            )
        )

    values = mutable_state.values if alias_nested_state else mutable_state
    values[0] = 9


@pytest.mark.parametrize("nested_in_builtin_container", [False, True])
def test_strict_registry_rejects_mutable_alias_inside_container_subclass(
    nested_in_builtin_container: bool,
) -> None:
    class AliasingList(list[object]):
        def __deepcopy__(self, memo):
            copied = type(self)()
            memo[id(self)] = copied
            copied.extend(self)
            return copied

    class ContainerSubclassFactory:
        def __init__(self, state: object) -> None:
            self.state = state

        def __call__(self) -> object:
            return object()

    shared_inner = [1]
    aliased_container = AliasingList([shared_inner])
    state: object = aliased_container
    if nested_in_builtin_container:
        state = {"nested": aliased_container}

    with pytest.raises(TypeError, match="safe registry snapshotting"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="container_subclass_alias/v1",
                    source_lock=SourceLock(
                        "container-subclass-alias/v1",
                        "d" * 64,
                    ),
                    factory=ContainerSubclassFactory(state),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_mutable_alias_in_private_container_slot() -> None:
    class PrivateSlotList(list[object]):
        __slots__ = ("__shared",)

        def __init__(self, shared: list[int]) -> None:
            super().__init__()
            self.__shared = shared

        def __deepcopy__(self, memo):
            copied = type(self)(self.__shared)
            memo[id(self)] = copied
            return copied

    class PrivateSlotFactory:
        def __init__(self, state: PrivateSlotList) -> None:
            self.state = state

        def __call__(self) -> object:
            return object()

    with pytest.raises(TypeError, match="safe registry snapshotting"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="private_slot_alias/v1",
                    source_lock=SourceLock("private-slot-alias/v1", "d" * 64),
                    factory=PrivateSlotFactory(PrivateSlotList([1])),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_a_function_closure() -> None:
    shared_product = object()

    with pytest.raises(TypeError, match="function closure"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="shared_product/v1",
                    source_lock=SourceLock("shared-product/v1", "e" * 64),
                    factory=lambda: shared_product,
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_function_reading_mutable_module_global() -> None:
    _MUTABLE_GLOBAL_FACTORY_STATE[0] = 1
    try:
        with pytest.raises(TypeError, match="immutable callable instance"):
            ReviewedRegistry(
                (
                    FactoryRegistration(
                        registry_id="global_function/v1",
                        source_lock=SourceLock("global-function/v1", "e" * 64),
                        factory=_factory_reading_mutable_module_global,
                        require_fresh_product=True,
                    ),
                )
            )
        _MUTABLE_GLOBAL_FACTORY_STATE[0] = 7
    finally:
        _MUTABLE_GLOBAL_FACTORY_STATE[0] = 1


def test_strict_registry_rejects_callable_reading_mutable_module_global() -> None:
    _MUTABLE_CALLABLE_GLOBAL_STATE[0] = 1
    try:
        with pytest.raises(TypeError, match="mutable global state"):
            ReviewedRegistry(
                (
                    FactoryRegistration(
                        registry_id="global_callable/v1",
                        source_lock=SourceLock("global-callable/v1", "e" * 64),
                        factory=_NoFieldGlobalFactory(),
                        require_fresh_product=True,
                    ),
                )
            )
        _MUTABLE_CALLABLE_GLOBAL_STATE[0] = 7
    finally:
        _MUTABLE_CALLABLE_GLOBAL_STATE[0] = 1


def test_strict_registry_rejects_callable_reading_mutable_class_global() -> None:
    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="class_global_callable/v1",
                    source_lock=SourceLock(
                        "class-global-callable/v1",
                        "e" * 64,
                    ),
                    factory=_NoFieldClassGlobalFactory(),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_callable_reading_indirect_class_global() -> None:
    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="indirect_class_global/v1",
                    source_lock=SourceLock(
                        "indirect-class-global/v1",
                        "e" * 64,
                    ),
                    factory=_IndirectClassGlobalFactory(),
                    require_fresh_product=True,
                ),
            )
        )


@pytest.mark.parametrize(
    "external_callable_shape",
    ["helper_function", "callable_method"],
)
def test_strict_registry_rejects_or_locks_external_source_mutable_globals(
    external_callable_shape: str,
) -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": [1],
    }
    external_filename = "/unreviewed/external_factory.py"
    if external_callable_shape == "helper_function":
        exec(
            compile(
                "def external_helper():\n    return _GlobalStateProduct(state[0])\n",
                external_filename,
                "exec",
            ),
            namespace,
        )
        external_helper = namespace["external_helper"]

        class ReviewedWrapperFactory:
            def __call__(self) -> _GlobalStateProduct:
                return external_helper()

        factory = ReviewedWrapperFactory()
    else:
        exec(
            compile(
                "class ExternalFactory:\n"
                "    def __call__(self):\n"
                "        return _GlobalStateProduct(state[0])\n",
                external_filename,
                "exec",
            ),
            namespace,
        )
        factory = namespace["ExternalFactory"]()

    try:
        registry = ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="external_source_global/v1",
                    source_lock=SourceLock("external-source-global/v1", "e" * 64),
                    factory=factory,
                    require_fresh_product=True,
                ),
            )
        )
    except TypeError as exc:
        assert "mutable global state" in str(exc)
        return

    assert registry.create("external_source_global/v1").value == 1
    namespace["state"][0] = 2
    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("external_source_global/v1")


def test_strict_registry_rejects_globals_used_by_external_state_methods() -> None:
    behavior = [1]
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "behavior": behavior,
    }
    exec(
        compile(
            "class ExternalState(dict):\n"
            "    def __getitem__(self, key):\n"
            "        return behavior[0]\n"
            "state = ExternalState({'x': 0})\n"
            "def external_helper():\n"
            "    return _GlobalStateProduct(state['x'])\n",
            "/unreviewed/external_state_method.py",
            "exec",
        ),
        namespace,
    )
    external_helper = namespace["external_helper"]

    class ReviewedWrapperFactory:
        def __call__(self) -> _GlobalStateProduct:
            return external_helper()

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="external_state_method/v1",
                    source_lock=SourceLock("external-state-method/v1", "e" * 64),
                    factory=ReviewedWrapperFactory(),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_unsupported_mutable_module_state() -> None:
    module = ModuleType("external_mutable_state")
    module.state = deque([1])
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "module": module,
    }
    exec(
        compile(
            "def external_helper():\n"
            "    return _GlobalStateProduct(getattr(module, 'state')[0])\n",
            "/unreviewed/external_module_state.py",
            "exec",
        ),
        namespace,
    )
    external_helper = namespace["external_helper"]

    class ReviewedWrapperFactory:
        def __call__(self) -> _GlobalStateProduct:
            return external_helper()

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="external_module_state/v1",
                    source_lock=SourceLock("external-module-state/v1", "e" * 64),
                    factory=ReviewedWrapperFactory(),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_dynamic_global_namespace_lookup() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": [1],
    }
    exec(
        compile(
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(globals()['state'][0])\n",
            "/unreviewed/external_globals_lookup.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="dynamic_globals_lookup/v1",
                    source_lock=SourceLock("dynamic-globals-lookup/v1", "e" * 64),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_dynamic_runtime_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module_name = "task8_dynamic_import_state"
    module = ModuleType(module_name)
    module.state = [1]
    monkeypatch.setitem(sys.modules, module_name, module)
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
    }
    exec(
        compile(
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            f"        import {module_name}\n"
            "        return _GlobalStateProduct("
            f"{module_name}.state[0])\n",
            "/unreviewed/external_runtime_import.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="dynamic_runtime_import/v1",
                    source_lock=SourceLock("dynamic-runtime-import/v1", "e" * 64),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_dynamic_type_attribute_lookup() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
    }
    exec(
        compile(
            "class Config:\n"
            "    VALUE = 1\n"
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(getattr(Config, 'VALUE'))\n",
            "/unreviewed/external_type_attribute.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="dynamic_type_attribute/v1",
                    source_lock=SourceLock("dynamic-type-attribute/v1", "e" * 64),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


@pytest.mark.parametrize(
    ("lookup_shape", "lookup_expression"),
    (
        ("dunder", "getattr(module, '__state')[0]"),
        ("nested_module", "getattr(module, 'inner').state[0]"),
        ("function_closure", "getattr(module, 'build')()"),
    ),
)
def test_strict_registry_rejects_dynamic_module_lookup(
    lookup_shape: str,
    lookup_expression: str,
) -> None:
    module = ModuleType(f"external_dynamic_module_{lookup_shape}")
    if lookup_shape == "dunder":
        module.__state = [1]
    elif lookup_shape == "nested_module":
        inner = ModuleType("external_dynamic_module_inner")
        inner.state = [1]
        module.inner = inner
    else:
        state = [1]

        def build() -> int:
            return state[0]

        module.build = build
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "module": module,
    }
    exec(
        compile(
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            f"        return _GlobalStateProduct({lookup_expression})\n",
            f"/unreviewed/external_dynamic_module_{lookup_shape}.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id=f"dynamic_module_{lookup_shape}/v1",
                    source_lock=SourceLock(
                        f"dynamic-module-{lookup_shape}/v1",
                        "e" * 64,
                    ),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_locks_stored_factory_instance_state() -> None:
    class ExternalFactory:
        def __init__(self, value: int = 1) -> None:
            self.value = value

        def __call__(self) -> _GlobalStateProduct:
            return _GlobalStateProduct(self.value)

    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="leaked_factory_copy/v1",
                source_lock=SourceLock("leaked-factory-copy/v1", "e" * 64),
                factory=ExternalFactory(),
                require_fresh_product=True,
            ),
        )
    )
    stored_factory = registry._by_id["leaked_factory_copy/v1"].factory
    object.__setattr__(stored_factory, "value", 9)

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("leaked_factory_copy/v1")


def test_strict_registry_rejects_external_mutable_global_objects() -> None:
    class LookupBase:
        pass

    class MutableState(LookupBase):
        def __init__(self) -> None:
            self.value = 1

        def read(self) -> int:
            return self.value

    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": MutableState(),
    }
    exec(
        compile(
            "def external_helper():\n    return _GlobalStateProduct(state.read())\n",
            "/unreviewed/external_object_method.py",
            "exec",
        ),
        namespace,
    )
    external_helper = namespace["external_helper"]

    class ReviewedWrapperFactory:
        def __call__(self) -> _GlobalStateProduct:
            return external_helper()

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="external_object_method/v1",
                    source_lock=SourceLock(
                        "external-object-method/v1",
                        "e" * 64,
                    ),
                    factory=ReviewedWrapperFactory(),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_locks_inherited_product_constructor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ProductBase:
        def __init__(self) -> None:
            self.value = 1

    class Product(ProductBase):
        pass

    class Factory:
        def __call__(self) -> Product:
            return Product()

    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="inherited_product_constructor/v1",
                source_lock=SourceLock(
                    "inherited-product-constructor/v1",
                    "e" * 64,
                ),
                factory=Factory(),
                require_fresh_product=True,
            ),
        )
    )
    assert registry.create("inherited_product_constructor/v1").value == 1

    def altered_init(self) -> None:
        self.value = 9

    monkeypatch.setattr(ProductBase, "__init__", altered_init)

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("inherited_product_constructor/v1")


def test_strict_registry_locks_product_type_mro() -> None:
    class OriginalBase:
        def __init__(self) -> None:
            self.value = 1

    class ReplacementBase:
        def __init__(self) -> None:
            self.value = 9

    class Product(OriginalBase):
        pass

    class Factory:
        def __call__(self) -> Product:
            return Product()

    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="product_type_mro/v1",
                source_lock=SourceLock("product-type-mro/v1", "e" * 64),
                factory=Factory(),
                require_fresh_product=True,
            ),
        )
    )
    assert registry.create("product_type_mro/v1").value == 1

    Product.__bases__ = (ReplacementBase,)

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("product_type_mro/v1")


def test_strict_registry_locks_product_metaclass_mro() -> None:
    class OriginalMetaBase(type):
        def __call__(cls):
            product = object.__new__(cls)
            product.value = 1
            return product

    class ReplacementMetaBase(type):
        def __call__(cls):
            product = object.__new__(cls)
            product.value = 9
            return product

    class ProductMeta(OriginalMetaBase):
        pass

    class Product(metaclass=ProductMeta):
        pass

    class Factory:
        def __call__(self) -> Product:
            return Product()

    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="product_metaclass_mro/v1",
                source_lock=SourceLock("product-metaclass-mro/v1", "e" * 64),
                factory=Factory(),
                require_fresh_product=True,
            ),
        )
    )
    assert registry.create("product_metaclass_mro/v1").value == 1

    ProductMeta.__bases__ = (ReplacementMetaBase,)

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("product_metaclass_mro/v1")


def test_strict_registry_rejects_enum_with_mutable_value() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "Enum": Enum,
        "_GlobalStateProduct": _GlobalStateProduct,
    }
    exec(
        compile(
            "class Config(Enum):\n"
            "    VALUE = [1]\n"
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(Config.VALUE.value[0])\n",
            "/unreviewed/external_mutable_enum.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="mutable_enum/v1",
                    source_lock=SourceLock("mutable-enum/v1", "e" * 64),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_locks_multihop_type_attributes() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
    }
    exec(
        compile(
            "class Nested:\n"
            "    VALUE = 1\n"
            "class Config:\n"
            "    Child = Nested\n"
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(Config.Child.VALUE)\n",
            "/unreviewed/external_multihop_type.py",
            "exec",
        ),
        namespace,
    )
    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="multihop_type_attribute/v1",
                source_lock=SourceLock("multihop-type-attribute/v1", "e" * 64),
                factory=namespace["ExternalFactory"](),
                require_fresh_product=True,
            ),
        )
    )
    assert registry.create("multihop_type_attribute/v1").value == 1

    namespace["Nested"].VALUE = 9

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("multihop_type_attribute/v1")


def test_strict_registry_locks_function_object_attributes() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
    }
    exec(
        compile(
            "def helper():\n"
            "    return None\n"
            "helper.value = 1\n"
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(helper.value)\n",
            "/unreviewed/external_function_attribute.py",
            "exec",
        ),
        namespace,
    )
    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="function_attribute/v1",
                source_lock=SourceLock("function-attribute/v1", "e" * 64),
                factory=namespace["ExternalFactory"](),
                require_fresh_product=True,
            ),
        )
    )
    assert registry.create("function_attribute/v1").value == 1

    namespace["helper"].value = 9

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("function_attribute/v1")


def test_strict_registry_locks_metaclass_data_attributes() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
    }
    exec(
        compile(
            "class Meta(type):\n"
            "    VALUE = 1\n"
            "class Config(metaclass=Meta):\n"
            "    pass\n"
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(Config.VALUE)\n",
            "/unreviewed/external_metaclass_data.py",
            "exec",
        ),
        namespace,
    )
    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="metaclass_data/v1",
                source_lock=SourceLock("metaclass-data/v1", "e" * 64),
                factory=namespace["ExternalFactory"](),
                require_fresh_product=True,
            ),
        )
    )
    assert registry.create("metaclass_data/v1").value == 1

    namespace["Meta"].VALUE = 9

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("metaclass_data/v1")


def test_strict_registry_locks_globals_reached_through_product_type_methods(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="nested_product_global/v1",
                source_lock=SourceLock("nested-product-global/v1", "e" * 64),
                factory=_NestedGlobalFactory(),
                require_fresh_product=True,
            ),
        )
    )

    assert registry.create("nested_product_global/v1").value == 1

    def substituted_helper() -> int:
        return 2

    monkeypatch.setitem(globals(), "_nested_product_helper", substituted_helper)

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("nested_product_global/v1")


def test_strict_registry_rejects_deepcopy_which_changes_factory_state() -> None:
    class Factory:
        def __init__(self, value: int = 1) -> None:
            self.value = value

        def __deepcopy__(self, memo: dict[int, object]) -> Factory:
            del memo
            return type(self)(9)

        def __call__(self) -> _GlobalStateProduct:
            return _GlobalStateProduct(self.value)

    with pytest.raises(TypeError, match="safe registry snapshotting"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="changed_deepcopy_state/v1",
                    source_lock=SourceLock("changed-deepcopy-state/v1", "e" * 64),
                    factory=Factory(),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_revalidates_after_each_factory_invocation() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": 0,
    }
    exec(
        compile(
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        global state\n"
            "        state += 1\n"
            "        return _GlobalStateProduct(state)\n",
            "/unreviewed/call_mutating_factory.py",
            "exec",
        ),
        namespace,
    )
    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="call_mutating_factory/v1",
                source_lock=SourceLock("call-mutating-factory/v1", "e" * 64),
                factory=namespace["ExternalFactory"](),
                require_fresh_product=True,
            ),
        )
    )

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("call_mutating_factory/v1")


def test_strict_registry_rejects_bound_builtin_global_state() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": {"x": 1},
    }
    namespace["lookup"] = namespace["state"].get
    exec(
        compile(
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(lookup('x'))\n",
            "/unreviewed/bound_builtin_factory.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="bound_builtin_global/v1",
                    source_lock=SourceLock("bound-builtin-global/v1", "e" * 64),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_mutable_global_hidden_in_nested_code() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": [1],
    }
    exec(
        compile(
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct((lambda: state[0])())\n",
            "/unreviewed/nested_code_factory.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="nested_code_global/v1",
                    source_lock=SourceLock("nested-code-global/v1", "e" * 64),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_mutable_global_hidden_in_type_operator() -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": [1],
    }
    exec(
        compile(
            "class Config:\n"
            "    @classmethod\n"
            "    def __class_getitem__(cls, key):\n"
            "        return state[0]\n"
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(Config['x'])\n",
            "/unreviewed/type_operator_factory.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="type_operator_global/v1",
                    source_lock=SourceLock("type-operator-global/v1", "e" * 64),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_does_not_trust_spoofed_stdlib_filename() -> None:
    module_name = "task8_spoofed_stdlib_import"
    module = ModuleType(module_name)
    module.state = [1]
    sys.modules[module_name] = module
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
    }
    try:
        exec(
            compile(
                "class ExternalFactory:\n"
                "    def __call__(self):\n"
                f"        import {module_name}\n"
                "        return _GlobalStateProduct("
                f"{module_name}.state[0])\n",
                f"{sysconfig.get_path('stdlib')}/spoofed_factory.py",
                "exec",
            ),
            namespace,
        )
        with pytest.raises(TypeError, match="mutable global state"):
            ReviewedRegistry(
                (
                    FactoryRegistration(
                        registry_id="spoofed_stdlib_import/v1",
                        source_lock=SourceLock(
                            "spoofed-stdlib-import/v1",
                            "e" * 64,
                        ),
                        factory=namespace["ExternalFactory"](),
                        require_fresh_product=True,
                    ),
                )
            )
    finally:
        sys.modules.pop(module_name, None)


def test_strict_registry_rejects_imports_from_spoofed_stdlib_module() -> None:
    imported_name = "task8_spoofed_stdlib_mutable_dependency"
    factory_module_name = "task8_spoofed_stdlib_factory"
    imported_module = ModuleType(imported_name)
    imported_module.state = [1]
    factory_module = ModuleType(factory_module_name)
    stdlib_filename = f"{sysconfig.get_path('stdlib')}/fractions.py"
    factory_module.__file__ = stdlib_filename
    factory_module.__dict__["__builtins__"] = __builtins__
    factory_module.__dict__["_GlobalStateProduct"] = _GlobalStateProduct
    sys.modules[imported_name] = imported_module
    sys.modules[factory_module_name] = factory_module
    try:
        exec(
            compile(
                "class ExternalFactory:\n"
                "    def __call__(self):\n"
                f"        import {imported_name}\n"
                "        return _GlobalStateProduct("
                f"{imported_name}.state[0])\n",
                stdlib_filename,
                "exec",
            ),
            factory_module.__dict__,
        )
        factory = factory_module.__dict__["ExternalFactory"]

        with pytest.raises(TypeError, match="mutable global state"):
            ReviewedRegistry(
                (
                    FactoryRegistration(
                        registry_id="spoofed_stdlib_module/v1",
                        source_lock=SourceLock(
                            "spoofed-stdlib-module/v1",
                            "e" * 64,
                        ),
                        factory=factory(),
                        require_fresh_product=True,
                    ),
                )
            )
    finally:
        sys.modules.pop(factory_module_name, None)
        sys.modules.pop(imported_name, None)


def test_strict_registry_locks_inherited_constructor_receiver_shadowing() -> None:
    class Base:
        VALUE = 1

        def __init__(self) -> None:
            self.value = self.VALUE

    class Product(Base):
        pass

    class Factory:
        def __call__(self) -> Product:
            return Product()

    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="constructor_receiver_shadow/v1",
                source_lock=SourceLock("constructor-receiver-shadow/v1", "e" * 64),
                factory=Factory(),
                require_fresh_product=True,
            ),
        )
    )
    Product.VALUE = 9

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("constructor_receiver_shadow/v1")


def test_strict_registry_locks_inherited_classmethod_receiver_shadowing() -> None:
    class Base:
        VALUE = 1

        @classmethod
        def read(cls) -> int:
            return cls.VALUE

    class Config(Base):
        pass

    class Factory:
        def __call__(self) -> _GlobalStateProduct:
            return _GlobalStateProduct(Config.read())

    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="classmethod_receiver_shadow/v1",
                source_lock=SourceLock("classmethod-receiver-shadow/v1", "e" * 64),
                factory=Factory(),
                require_fresh_product=True,
            ),
        )
    )
    Config.VALUE = 9

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create("classmethod_receiver_shadow/v1")


@pytest.mark.parametrize(
    "state",
    (
        defaultdict(lambda: 1),
        OrderedDict((("a", 1), ("b", 2))),
        random.Random(7),
    ),
    ids=("defaultdict", "ordered-dict", "native-random"),
)
def test_strict_registry_rejects_external_native_hidden_state(state: object) -> None:
    namespace = {
        "__builtins__": __builtins__,
        "_GlobalStateProduct": _GlobalStateProduct,
        "state": state,
    }
    exec(
        compile(
            "class ExternalFactory:\n"
            "    def __call__(self):\n"
            "        return _GlobalStateProduct(state)\n",
            "/unreviewed/native_hidden_state_factory.py",
            "exec",
        ),
        namespace,
    )

    with pytest.raises(TypeError, match="mutable global state"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="native_hidden_state/v1",
                    source_lock=SourceLock("native-hidden-state/v1", "e" * 64),
                    factory=namespace["ExternalFactory"](),
                    require_fresh_product=True,
                ),
            )
        )


@pytest.mark.parametrize(
    "factory",
    [abs, _GlobalStateProduct],
    ids=["builtin-function", "custom-type"],
)
def test_strict_registry_rejects_other_unsnapshotable_callable_forms(
    factory: object,
) -> None:
    with pytest.raises(TypeError):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="unsnapshotable_factory/v1",
                    source_lock=SourceLock("unsnapshotable-factory/v1", "e" * 64),
                    factory=factory,
                    require_fresh_product=True,
                ),
            )
        )


@pytest.mark.parametrize("use_keyword_default", [False, True])
def test_strict_registry_rejects_mutable_function_defaults(
    use_keyword_default: bool,
) -> None:
    if use_keyword_default:

        def factory(*, state: list[object] = []) -> object:
            return object() if not state else state[0]

    else:

        def factory(state: list[object] = []) -> object:
            return object() if not state else state[0]

    with pytest.raises(TypeError, match="mutable function defaults"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="mutable_defaults/v1",
                    source_lock=SourceLock("mutable-defaults/v1", "f" * 64),
                    factory=factory,
                    require_fresh_product=True,
                ),
            )
        )


@pytest.mark.parametrize("use_keyword_default", [False, True])
def test_strict_registry_rejects_aliased_function_default_slots(
    use_keyword_default: bool,
) -> None:
    if use_keyword_default:

        def factory(*, value: int = 1) -> object:
            return object() if value == 1 else value

    else:

        def factory(value: int = 1) -> object:
            return object() if value == 1 else value

    with pytest.raises(TypeError, match="function defaults"):
        ReviewedRegistry(
            (
                FactoryRegistration(
                    registry_id="aliased_defaults/v1",
                    source_lock=SourceLock("aliased-defaults/v1", "a" * 64),
                    factory=factory,
                    require_fresh_product=True,
                ),
            )
        )


def test_strict_registry_rejects_a_factory_which_returns_one_shared_product() -> None:
    class SharedProductFactory:
        def __init__(self) -> None:
            self.shared_product = object()

        def __call__(self) -> object:
            return self.shared_product

    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="shared_product/v1",
                source_lock=SourceLock("shared-product/v1", "e" * 64),
                factory=SharedProductFactory(),
                require_fresh_product=True,
            ),
        )
    )

    with pytest.raises(ValueError, match="fresh independent product"):
        registry.create("shared_product/v1")


@pytest.mark.parametrize(
    ("getter_name", "attribute_name", "poisoned_value"),
    [
        ("data_requirements", "source_binding_id", "poisoned-source/v1"),
        ("pipeline_descriptors", "pipeline_id", "poisoned.pipeline/v1"),
        ("observation_contract", "strategy_adapter_id", "poisoned_adapter/v1"),
        ("simulation_requirements", "random_seed", 999),
    ],
)
def test_synthetic_adapter_getters_reconstruct_fresh_contracts(
    getter_name: str,
    attribute_name: str,
    poisoned_value: object,
) -> None:
    baseline = _adapter()
    expected = _adapter()
    getter = getattr(baseline, getter_name)
    expected_getter = getattr(expected, getter_name)
    first = getter()
    expected_value = expected_getter()
    if getter_name == "pipeline_descriptors":
        object.__setattr__(first[0], attribute_name, poisoned_value)
        second = getter()
        assert second is not first
        assert second[0] is not first[0]
        assert second[0].to_dict() == expected_value[0].to_dict()
    else:
        object.__setattr__(first, attribute_name, poisoned_value)
        second = getter()
        assert second is not first
        assert second.to_dict() == expected_value.to_dict()
