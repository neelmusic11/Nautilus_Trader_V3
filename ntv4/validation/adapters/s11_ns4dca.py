"""Source-locked adapter for the reviewed S11 ns4dca observation overlay.

The values in this module are provenance and orchestration contracts only.  It
does not copy or invoke strategy calculations; the source-locked actor remains
the sole indicator, signal, gate, and decision executor during simulation.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
import hashlib
import re

import yaml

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
from ..providers.binance_spot_public import (
    BINANCE_ADAPTER_ID,
    BINANCE_CAPABILITY_ID,
    BINANCE_FIVE_MINUTE_CAPABILITY_ID,
    BINANCE_ONE_HOUR_CAPABILITY_ID,
    BINANCE_SELECTOR_SCHEMA,
)
from . import (
    OBSERVATION_BINDING_SCHEMA_VERSION,
    ObservationBinding,
    ObservationStageBinding,
)


_ADAPTER_ID = "s11_ns4dca/v1"
_BASE_ASSET_RE = re.compile(r"[A-Z0-9]+\Z")
_DECIMAL_RE = re.compile(
    r"[+-]?(?:(?:0|[1-9][0-9]*)(?:\.[0-9]*)?|\.[0-9]+)"
    r"(?:[eE][+-]?[0-9]+)?\Z"
)
_DECIMAL_MAX_DIGITS = 1024
_DECIMAL_MAX_EXPONENT = 1000
_YAML_MAX_BYTES = 262_144
_YAML_MAX_DEPTH = 64
_YAML_MAX_NODES = 4096
_YAML_MAX_SCALAR_CHARACTERS = 16_384
_COMPONENT_ROLES = frozenset(
    {
        "catalog_utils",
        "core_config",
        "indicators",
        "order_sizing",
        "order_sizing_tests",
        "signals",
        "strategy_actor",
        "strategy_config",
        "validation_observer",
        "validation_observer_tests",
    }
)
_CONTRACT_DIGEST_KEYS = frozenset(
    {
        "data_requirements_sha256",
        "entry_gate_descriptor_sha256",
        "indicator_descriptor_sha256",
        "observation_contract_sha256",
        "signal_descriptor_sha256",
        "simulation_requirements_sha256",
    }
)
_SIGNAL_IDS = (
    "dip_signal",
    "break_signal",
    "clucha_signal",
    "nfix39",
    "nfix29",
    "local_uptrend",
    "vwap",
    "nfi_44",
    "nfi_37",
    "nfi_7",
)
_GATE_IDS = (
    "global_warmup",
    "position_available",
    "capacity",
    "operator_pause",
    "warmup",
    "g1",
    "g9",
    "s13",
    "s14",
    "liquidity",
    "recovery",
    "execution_path",
    "instrument_resolution",
    "sizing",
    "precision",
    "minimum_quantity",
    "minimum_notional",
)
_CADENCE_SPECS = (
    (
        "1h",
        "3600000000000",
        BINANCE_ONE_HOUR_CAPABILITY_ID,
        480,
        0,
    ),
    (
        "5m",
        "300000000000",
        BINANCE_FIVE_MINUTE_CAPABILITY_ID,
        220,
        1,
    ),
)
_ACTOR_CHARACTERIZATION = (
    b"if self._bars_processed < WARMUP_BARS:",
    b"if not self._has_open_position(sym):",
    b"if self._get_open_count() < self._cfg.max_open_trades:",
    b"if self._cfg.g1_enabled and not self._btc_g1_bull:",
    b"if self._cfg.g9_enabled:",
    b"vol_buf = self._volume_buffers.get(sym)",
    b"close_buf = self._close_buffers.get(sym)",
    b"compute_entry_signals(ind5m, ind1h, PARAMS)",
    b'if tag == "clucha_signal" and not self._btc_ema200_bull:',
    b'if tag == "nfix29" and not self._btc_ema200_slope_pos:',
    b'ind5m["close"][-LIQUIDITY_LOOKBACK_BARS:]',
    b'ind5m["volume"][-LIQUIDITY_LOOKBACK_BARS:]',
    b"if not self._recovery_complete:",
    b"from strategies.shared.order_sizing import QuantitySizingAudit, quantize_qty_to_step",
    b'"global_warmup",',
    b'"position_available",',
    b'"capacity",',
    b"sizing_audit = QuantitySizingAudit()",
    b"qty = quantize_qty_to_step(",
    b"self._emit_quantity_sizing_observation(",
    b'"precision",',
    b'"minimum_quantity",',
    b'"minimum_notional",',
)
_OBSERVATION_STAGE_IDS = (
    "global_warmup",
    "position_available",
    "capacity",
    "operator_pause",
    "warmup",
    "g1",
    "g9",
    "indicators_5m",
    "indicators_1h",
    "entry_signals",
    "signal_priority",
    "s13",
    "s14",
    "liquidity",
    "recovery",
    "execution_path",
    "instrument_resolution",
    "sizing",
    "precision",
    "minimum_quantity",
    "minimum_notional",
    "entry_decision",
)
_PAYLOAD_SCHEMA_VERSIONS = (
    "s11-entry-decision/v1",
    "s11-feature-output/v1",
    "s11-gate-outcome/v1",
    "s11-signal-output/v1",
)
_REAL_ENGINE_PARITY_STATUSES = frozenset(
    {"failed", "missing", "pending", "reviewed_complete"}
)
_TARGET_FIELDS = frozenset(
    {
        "adapter_files",
        "adapter_id",
        "allowed_overlay_diff",
        "behavior_base",
        "common_requirements",
        "component_files",
        "config_binding",
        "contract_digests",
        "observation_overlay",
        "ordered_universe",
        "payload_schema_versions",
        "real_engine_parity",
        "remote",
        "simulation_requirements",
        "source_binding_id",
    }
)


def _document_digest(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def ordered_universe_sha256(instrument_keys: Sequence[str]) -> str:
    """Hash one ordered, unique config-derived instrument universe."""

    if type(instrument_keys) not in (list, tuple) or not instrument_keys:
        raise ValueError("ordered universe must be a nonempty list or tuple")
    values = tuple(instrument_keys)
    if any(type(value) is not str or not value for value in values):
        raise ValueError("ordered universe entries must be nonempty strings")
    if len(values) != len(set(values)):
        raise ValueError("ordered universe entries must be unique")
    return _document_digest(list(values))


def _exact_mapping(value: object, field_name: str) -> dict[str, object]:
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise TypeError(f"{field_name} must be an exact string-keyed object")
    return value


def _canonical_decimal(value: object, field_name: str) -> str:
    if type(value) is bool or type(value) not in (int, str):
        raise ValueError(f"{field_name} must be a finite decimal value")
    source = str(value)
    if _DECIMAL_RE.fullmatch(source) is None:
        raise ValueError(f"{field_name} must be a finite decimal value")
    coefficient, marker, exponent_text = source.lower().partition("e")
    coefficient_digits = sum(character.isdigit() for character in coefficient)
    if coefficient_digits > _DECIMAL_MAX_DIGITS:
        raise ValueError(f"{field_name} decimal digit limit exceeded")
    if marker:
        unsigned_exponent = exponent_text.lstrip("+-")
        if len(unsigned_exponent) > 6:
            raise ValueError(f"{field_name} decimal exponent limit exceeded")
        exponent = int(exponent_text)
        if abs(exponent) > _DECIMAL_MAX_EXPONENT:
            raise ValueError(f"{field_name} decimal exponent limit exceeded")
    try:
        parsed = Decimal(source)
    except InvalidOperation as exc:
        raise ValueError(f"{field_name} must be a finite decimal value") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field_name} must be a finite decimal value")
    normalized = format(parsed, "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    if normalized in {"", "-0"}:
        return "0"
    return normalized


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _binance_spot_instrument_id(instrument_key: str) -> str:
    base, separator, quote = instrument_key.partition("/")
    if separator != "/" or not base or not quote:
        raise ValueError("invalid Binance Spot instrument selector key")
    return f"{base}{quote}.BINANCE"


class _ExactScalarSafeLoader(yaml.SafeLoader):
    """Safe YAML loader which rejects duplicate keys and preserves decimals."""


def _construct_unique_mapping(
    loader: _ExactScalarSafeLoader,
    node: yaml.nodes.MappingNode,
    deep: bool = False,
) -> dict[object, object]:
    mapping: dict[object, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if type(key) is not str:
            raise ValueError("YAML mapping keys must be strings")
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise ValueError("YAML mapping key must be hashable") from exc
        if duplicate:
            raise ValueError(f"duplicate YAML key: {key!r}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


def _construct_exact_decimal_scalar(
    loader: _ExactScalarSafeLoader,
    node: yaml.nodes.ScalarNode,
) -> str:
    return loader.construct_scalar(node)


_ExactScalarSafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def _preflight_strategy_yaml(body: bytes) -> str:
    if len(body) > _YAML_MAX_BYTES:
        raise ValueError("YAML byte limit exceeded")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("strategy config is unreadable") from exc

    collection_starts = (
        yaml.tokens.BlockMappingStartToken,
        yaml.tokens.BlockSequenceStartToken,
        yaml.tokens.FlowMappingStartToken,
        yaml.tokens.FlowSequenceStartToken,
    )
    collection_ends = (
        yaml.tokens.BlockEndToken,
        yaml.tokens.FlowMappingEndToken,
        yaml.tokens.FlowSequenceEndToken,
    )
    depth = 0
    node_count = 0
    expecting_mapping_key = False
    try:
        for token in yaml.scan(text, Loader=yaml.SafeLoader):
            if isinstance(token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken)):
                raise ValueError("YAML aliases are forbidden")
            if isinstance(token, yaml.tokens.TagToken):
                raise ValueError("explicit YAML tags are forbidden")
            if isinstance(token, collection_starts):
                node_count += 1
                depth += 1
                if depth > _YAML_MAX_DEPTH:
                    raise ValueError("YAML depth limit exceeded")
            elif isinstance(token, collection_ends):
                depth -= 1
            elif isinstance(token, yaml.tokens.KeyToken):
                expecting_mapping_key = True
            elif isinstance(token, yaml.tokens.ScalarToken):
                node_count += 1
                if len(token.value) > _YAML_MAX_SCALAR_CHARACTERS:
                    raise ValueError("YAML scalar limit exceeded")
                if expecting_mapping_key and token.value == "<<":
                    raise ValueError("YAML merge keys are forbidden")
                expecting_mapping_key = False
            if node_count > _YAML_MAX_NODES:
                raise ValueError("YAML node limit exceeded")
    except RecursionError as exc:
        raise ValueError("YAML depth limit exceeded") from exc
    except yaml.YAMLError as exc:
        raise ValueError("strategy config is unreadable") from exc
    return text


def _load_strategy_yaml(body: bytes) -> dict[str, object]:
    text = _preflight_strategy_yaml(body)
    try:
        parsed = yaml.load(text, Loader=_ExactScalarSafeLoader)
    except RecursionError as exc:
        raise ValueError("YAML depth limit exceeded") from exc
    except yaml.YAMLError as exc:
        raise ValueError("strategy config is unreadable") from exc
    return _exact_mapping(parsed, "strategy config")


_ExactScalarSafeLoader.add_constructor(
    "tag:yaml.org,2002:float",
    _construct_exact_decimal_scalar,
)


class S11Ns4dcaAdapter:
    """Parse and bind one exact S11 config/component source set."""

    adapter_id = _ADAPTER_ID

    @classmethod
    def from_source_files(
        cls,
        target: Mapping[str, object],
        source_files: Mapping[str, bytes],
    ) -> S11Ns4dcaAdapter:
        target_map = _exact_mapping(target, "validation target")
        if set(target_map) != _TARGET_FIELDS:
            raise ValueError("validation target fields mismatch")
        if target_map["adapter_id"] != _ADAPTER_ID:
            raise ValueError("validation target adapter ID mismatch")
        source_binding_id = target_map["source_binding_id"]
        if type(source_binding_id) is not str or not source_binding_id:
            raise ValueError("source_binding_id must be a nonempty string")

        components = _exact_mapping(
            target_map["component_files"],
            "component_files",
        )
        if set(components) != _COMPONENT_ROLES:
            raise ValueError("component file roles mismatch")
        source_map = _exact_mapping(source_files, "source_files")
        declared_paths: list[str] = []
        component_sha256: dict[str, str] = {}
        for role in sorted(_COMPONENT_ROLES):
            record = _exact_mapping(components[role], f"component_files.{role}")
            if set(record) != {"path", "sha256"}:
                raise ValueError("component file record fields mismatch")
            path = record["path"]
            expected_sha256 = record["sha256"]
            if type(path) is not str or not path:
                raise ValueError("component file path must be nonempty")
            if type(expected_sha256) is not str:
                raise ValueError("component file SHA-256 must be a string")
            body = source_map.get(path)
            if type(body) is not bytes:
                raise ValueError(f"source file missing for component: {role}")
            actual_sha256 = _sha256_bytes(body)
            if actual_sha256 != expected_sha256:
                raise ValueError(f"source SHA-256 mismatch for component: {role}")
            declared_paths.append(path)
            component_sha256[role] = actual_sha256
        if len(declared_paths) != len(set(declared_paths)):
            raise ValueError("component file paths must be unique")
        if set(source_map) != set(declared_paths):
            raise ValueError("source file inventory mismatch")

        actor_path = components["strategy_actor"]["path"]
        actor_source = source_map[actor_path]
        if any(fragment not in actor_source for fragment in _ACTOR_CHARACTERIZATION):
            raise ValueError("strategy actor characterization mismatch")

        config_path = components["strategy_config"]["path"]
        config_root = _load_strategy_yaml(source_map[config_path])
        strategy = _exact_mapping(
            config_root.get("strategy"), "strategy config.strategy"
        )
        required_config_fields = {
            "fee",
            "g1_enabled",
            "g9_enabled",
            "initial_equity",
            "max_open_trades",
            "timeframe",
            "universe",
            "venue",
        }
        if not required_config_fields.issubset(strategy):
            raise ValueError("strategy config is missing required fields")
        if strategy["venue"] != "binance" or strategy["timeframe"] != "5m":
            raise ValueError("strategy venue/timeframe binding mismatch")
        for field_name in ("g1_enabled", "g9_enabled"):
            if type(strategy[field_name]) is not bool:
                raise ValueError(f"{field_name} must be a boolean")
        if (
            type(strategy["max_open_trades"]) is not int
            or type(strategy["max_open_trades"]) is bool
            or strategy["max_open_trades"] < 1
        ):
            raise ValueError("max_open_trades must be a positive integer")
        raw_universe = strategy["universe"]
        if type(raw_universe) is not list or not raw_universe:
            raise ValueError("strategy universe must be a nonempty array")
        bases = tuple(raw_universe)
        if any(
            type(base) is not str or _BASE_ASSET_RE.fullmatch(base) is None
            for base in bases
        ):
            raise ValueError("strategy universe contains an invalid base asset")
        if len(bases) != len(set(bases)):
            raise ValueError("strategy universe contains duplicate base assets")
        if "BTC" not in bases:
            raise ValueError("strategy reference base is absent from the universe")

        config_values: dict[str, object] = {
            "fee": _canonical_decimal(strategy["fee"], "fee"),
            "g1_enabled": strategy["g1_enabled"],
            "g9_enabled": strategy["g9_enabled"],
            "initial_equity": _canonical_decimal(
                strategy["initial_equity"],
                "initial_equity",
            ),
            "max_open_trades": strategy["max_open_trades"],
        }
        instrument_keys = tuple(f"{base}/USDT" for base in bases)
        return cls(
            target=target_map,
            source_binding_id=source_binding_id,
            component_sha256=component_sha256,
            bases=bases,
            instrument_keys=instrument_keys,
            config_values=config_values,
        )

    def __init__(
        self,
        *,
        target: Mapping[str, object],
        source_binding_id: str,
        component_sha256: Mapping[str, str],
        bases: tuple[str, ...],
        instrument_keys: tuple[str, ...],
        config_values: Mapping[str, object],
    ) -> None:
        self._target = dict(target)
        self._source_binding_id = source_binding_id
        self._component_sha256 = dict(component_sha256)
        self._bases = bases
        self._instrument_keys = instrument_keys
        self._config_values = dict(config_values)
        self._requirements = self._build_requirements()
        self._descriptors = self._build_descriptors()
        self._observation = self._build_observation()
        self._simulation = self._build_simulation()
        validate_pipeline_descriptors(self._requirements, *self._descriptors)
        validate_simulation_requirements(self._simulation, self._requirements)
        self._validate_source_bindings(target)

    def _build_requirements(self) -> DataRequirements:
        selectors = tuple(
            InstrumentSelector.create(
                instrument_key=instrument_key,
                roles=(
                    (InstrumentRole.TRADABLE, InstrumentRole.REFERENCE)
                    if base == "BTC"
                    else (InstrumentRole.TRADABLE,)
                ),
                selector_schema_version=BINANCE_SELECTOR_SCHEMA,
                selector_payload={"base_asset": base, "quote_asset": "USDT"},
            )
            for base, instrument_key in zip(
                self._bases,
                self._instrument_keys,
                strict=True,
            )
        )
        streams = tuple(
            StreamRequirement(
                stream_id=f"{base.lower()}_usdt_{cadence}",
                instrument_key=instrument_key,
                data_kind=StreamKind.BAR,
                duration_ns=duration_ns,
                price_type="last",
                aggregation_type="external",
                required_provider_capability_id=capability_id,
            )
            for cadence, duration_ns, capability_id, _minimum, _priority in _CADENCE_SPECS
            for base, instrument_key in zip(
                self._bases,
                self._instrument_keys,
                strict=True,
            )
        )
        warmup = tuple(
            DataStreamWarmup(
                stream_id=f"{base.lower()}_usdt_{cadence}",
                minimum_observations=minimum,
                max_staleness_ns=str(int(duration_ns) * 2),
            )
            for cadence, duration_ns, _capability_id, minimum, _priority in _CADENCE_SPECS
            for base in self._bases
        )
        return DataRequirements(
            schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
            strategy_adapter_id=self.adapter_id,
            source_binding_id=self._source_binding_id,
            provider_adapter_id=BINANCE_ADAPTER_ID,
            provider_capability_id=BINANCE_CAPABILITY_ID,
            venue="BINANCE",
            market_type=MarketType.SPOT,
            instrument_selectors=selectors,
            streams=streams,
            warmup=warmup,
            cutoff_alignment_ns="300000000000",
            required_metadata_field_ids=(
                "currency",
                "instrument_status",
                "lot_size",
                "price_precision",
                "size_precision",
            ),
            strategy_extension=StrategyExtensionPayload.create(
                schema_version="s11-ns4dca-instrument-overrides/v1",
                payload={
                    **self._config_values,
                    "ordered_universe_sha256": ordered_universe_sha256(
                        self._instrument_keys
                    ),
                },
            ),
        )

    def _build_descriptors(
        self,
    ) -> tuple[
        IndicatorPipelineDescriptor,
        SignalPipelineDescriptor,
        EntryGatePipelineDescriptor,
    ]:
        configuration_digest = self._provenance_digest(
            "pipeline-configuration",
            ("core_config", "strategy_config"),
        )
        indicator = IndicatorPipelineDescriptor(
            schema_version=INDICATOR_PIPELINE_SCHEMA_VERSION,
            pipeline_id="s11.ns4dca_indicators/v1",
            input_stream_ids=tuple(
                stream.stream_id for stream in self._requirements.streams
            ),
            warmup=tuple(
                StreamWarmup(
                    stream_id=item.stream_id,
                    minimum_observations=item.minimum_observations,
                )
                for item in self._requirements.warmup
            ),
            configuration_digest=configuration_digest,
            ordered_feature_ids=("s11.indicators_5m", "s11.indicators_1h"),
            output_schema=SchemaReference(
                schema_id="s11_features",
                schema_version="s11-feature-output/v1",
            ),
            implementation_identity=ImplementationIdentity(
                component_id="s11_ns4dca_indicators",
                version="source-locked/v1",
                source_sha256=self._provenance_digest(
                    "indicator-implementation",
                    ("strategy_actor", "indicators"),
                ),
            ),
        )
        signal = SignalPipelineDescriptor(
            schema_version=SIGNAL_PIPELINE_SCHEMA_VERSION,
            pipeline_id="s11.ns4dca_signals/v1",
            required_feature_ids=indicator.ordered_feature_ids,
            ordered_signal_ids=_SIGNAL_IDS,
            selection_semantics=SignalSelectionSemantics(
                priority_mode=SignalPriorityMode.FIRST_MATCH,
                priority_order=tuple(reversed(_SIGNAL_IDS)),
                fallback_signal_id="dip_signal",
            ),
            configuration_digest=configuration_digest,
            output_schema=SchemaReference(
                schema_id="s11_signals",
                schema_version="s11-signal-output/v1",
            ),
            implementation_identity=ImplementationIdentity(
                component_id="s11_ns4dca_signals",
                version="source-locked/v1",
                source_sha256=self._provenance_digest(
                    "signal-implementation",
                    ("strategy_actor", "signals"),
                ),
            ),
        )
        dependencies = (
            GateDependency(
                "global_warmup",
                DependencyKind.ACTOR_STATE,
                "global_warmup_ready",
            ),
            GateDependency(
                "position_available",
                DependencyKind.GATE,
                "global_warmup",
            ),
            GateDependency(
                "position_available",
                DependencyKind.ACTOR_STATE,
                "position_available",
            ),
            GateDependency(
                "capacity",
                DependencyKind.GATE,
                "position_available",
            ),
            GateDependency(
                "capacity",
                DependencyKind.ACTOR_STATE,
                "capacity_available",
            ),
            GateDependency(
                "operator_pause",
                DependencyKind.GATE,
                "capacity",
            ),
            GateDependency(
                "operator_pause",
                DependencyKind.ACTOR_STATE,
                "operator_paused",
            ),
            GateDependency("warmup", DependencyKind.GATE, "operator_pause"),
            GateDependency(
                "warmup",
                DependencyKind.ACTOR_STATE,
                "symbol_warmup_ready",
            ),
            GateDependency("g1", DependencyKind.GATE, "warmup"),
            GateDependency("g1", DependencyKind.ACTOR_STATE, "g1_enabled"),
            GateDependency("g1", DependencyKind.ACTOR_STATE, "btc_g1_bull"),
            GateDependency("g9", DependencyKind.GATE, "g1"),
            GateDependency("g9", DependencyKind.ACTOR_STATE, "g9_enabled"),
            GateDependency(
                "g9",
                DependencyKind.ACTOR_STATE,
                "symbol_close_history",
            ),
            GateDependency(
                "g9",
                DependencyKind.ACTOR_STATE,
                "symbol_volume_history",
            ),
            GateDependency("s13", DependencyKind.GATE, "g9"),
            GateDependency(
                "s13",
                DependencyKind.ACTOR_STATE,
                "btc_ema200_bull",
            ),
            GateDependency(
                "s13",
                DependencyKind.SIGNAL,
                "clucha_signal",
            ),
            GateDependency("s14", DependencyKind.GATE, "s13"),
            GateDependency(
                "s14",
                DependencyKind.ACTOR_STATE,
                "btc_ema200_slope_pos",
            ),
            GateDependency(
                "s14",
                DependencyKind.SIGNAL,
                "nfix29",
            ),
            GateDependency("liquidity", DependencyKind.GATE, "s14"),
            GateDependency(
                "liquidity",
                DependencyKind.FEATURE,
                "s11.indicators_5m",
            ),
            GateDependency("recovery", DependencyKind.GATE, "liquidity"),
            GateDependency(
                "recovery",
                DependencyKind.ACTOR_STATE,
                "recovery_complete",
            ),
            GateDependency(
                "execution_path",
                DependencyKind.GATE,
                "recovery",
            ),
            GateDependency(
                "instrument_resolution",
                DependencyKind.GATE,
                "execution_path",
            ),
            GateDependency(
                "sizing",
                DependencyKind.GATE,
                "instrument_resolution",
            ),
            GateDependency("precision", DependencyKind.GATE, "sizing"),
            GateDependency(
                "minimum_quantity",
                DependencyKind.GATE,
                "precision",
            ),
            GateDependency(
                "minimum_notional",
                DependencyKind.GATE,
                "minimum_quantity",
            ),
        )
        entry_gate = EntryGatePipelineDescriptor(
            schema_version=ENTRY_GATE_PIPELINE_SCHEMA_VERSION,
            pipeline_id="s11.ns4dca_entry_gates/v1",
            ordered_gate_ids=_GATE_IDS,
            actor_state_ids=(
                "btc_ema200_bull",
                "btc_ema200_slope_pos",
                "btc_g1_bull",
                "capacity_available",
                "g1_enabled",
                "g9_enabled",
                "global_warmup_ready",
                "operator_paused",
                "position_available",
                "recovery_complete",
                "symbol_close_history",
                "symbol_volume_history",
                "symbol_warmup_ready",
            ),
            dependencies=dependencies,
            outcome_schema=GateOutcomeSchema(
                schema_version=GATE_OUTCOME_SCHEMA_VERSION,
                outcomes=(
                    GateOutcome.PASS,
                    GateOutcome.BLOCK,
                    GateOutcome.NOT_APPLICABLE,
                ),
            ),
            final_decision_schema=SchemaReference(
                schema_id="s11_entry_decision",
                schema_version="s11-entry-decision/v1",
            ),
            actor_implementation_identity=ImplementationIdentity(
                component_id="s11_ns4dca_actor",
                version="source-locked/v1",
                source_sha256=self._provenance_digest(
                    "entry-gate-implementation",
                    (
                        "strategy_actor",
                        "core_config",
                        "indicators",
                        "order_sizing",
                        "signals",
                        "strategy_config",
                    ),
                ),
            ),
        )
        return indicator, signal, entry_gate

    def _provenance_digest(
        self,
        binding_kind: str,
        component_roles: tuple[str, ...],
    ) -> str:
        return _document_digest(
            {
                "schema_version": "s11-descriptor-provenance/v1",
                "binding_kind": binding_kind,
                "components": [
                    {
                        "role": role,
                        "sha256": self._component_sha256[role],
                    }
                    for role in component_roles
                ],
            }
        )

    def _build_observation(self) -> ObservationBinding:
        def stage_kind(stage_id: str) -> str:
            if stage_id.startswith("indicators_"):
                return "indicator"
            if stage_id in {"entry_signals", "signal_priority"}:
                return "signal"
            if stage_id in {"operator_pause", "warmup"}:
                return "readiness"
            if stage_id == "sizing":
                return "sizing"
            if stage_id == "entry_decision":
                return "decision"
            return "gate"

        def payload_schema(stage_id: str) -> str:
            kind = stage_kind(stage_id)
            if kind == "indicator":
                return "s11-feature-output/v1"
            if kind == "signal":
                return "s11-signal-output/v1"
            if kind == "decision":
                return "s11-entry-decision/v1"
            return "s11-gate-outcome/v1"

        return ObservationBinding(
            schema_version=OBSERVATION_BINDING_SCHEMA_VERSION,
            strategy_adapter_id=self.adapter_id,
            configuration_digest=self._provenance_digest(
                "observation-configuration",
                ("core_config", "strategy_config"),
            ),
            observer_source_sha256=self._provenance_digest(
                "observation-implementation",
                ("strategy_actor", "order_sizing", "validation_observer"),
            ),
            stages=tuple(
                ObservationStageBinding(
                    component_kind=stage_kind(stage_id),
                    component_id=stage_id,
                    component_version="source-locked/v1",
                    output_payload_schema_version=payload_schema(stage_id),
                )
                for stage_id in _OBSERVATION_STAGE_IDS
            ),
        )

    def _build_simulation(self) -> SimulationRequirements:
        ordered_streams = self._ordered_stream_contracts()
        return SimulationRequirements(
            schema_version=SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
            strategy_adapter_id=self.adapter_id,
            data_requirements_id=self._requirements.requirements_id,
            random_seed=0,
            account=AccountSettings(
                venue="BINANCE",
                oms_type="NETTING",
                account_type="CASH",
                base_currency="USDT",
                starting_balance=str(self._config_values["initial_equity"]),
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
                random_seed=0,
                use_market_order_acks=False,
                price_protection=False,
            ),
            fee_model=FeeModelSettings(
                model_id="maker_taker",
                maker_fee=str(self._config_values["fee"]),
                taker_fee=str(self._config_values["fee"]),
            ),
            latency=LatencySettings(
                base_ns="0",
                insert_ns="0",
                update_ns="0",
                cancel_ns="0",
            ),
            input_order=tuple(
                InputOrderRule(
                    stream_id=item["stream_id"],
                    priority=item["flattened_priority"],
                )
                for item in ordered_streams
            ),
        )

    def _ordered_stream_contracts(self) -> tuple[dict[str, object], ...]:
        cadence_by_duration = {
            duration_ns: (cadence, priority)
            for cadence, duration_ns, _capability, _minimum, priority in _CADENCE_SPECS
        }
        ordered = sorted(
            self._requirements.streams,
            key=lambda stream: (
                cadence_by_duration[stream.duration_ns][1],
                _binance_spot_instrument_id(stream.instrument_key),
                stream.stream_id,
            ),
        )
        return tuple(
            {
                "stream_id": stream.stream_id,
                "interval": cadence_by_duration[stream.duration_ns][0],
                "interval_priority": cadence_by_duration[stream.duration_ns][1],
                "instrument_id": _binance_spot_instrument_id(stream.instrument_key),
                "instrument_selector_key": stream.instrument_key,
                "flattened_priority": flattened_priority,
            }
            for flattened_priority, stream in enumerate(ordered)
        )

    def _validate_source_bindings(self, target: Mapping[str, object]) -> None:
        ordered = _exact_mapping(target["ordered_universe"], "ordered_universe")
        expected_ordered = {
            "derived_count": len(self._instrument_keys),
            "instrument_keys": list(self._instrument_keys),
            "reference_instrument_keys": ["BTC/USDT"],
            "sha256": ordered_universe_sha256(self._instrument_keys),
        }
        if ordered != expected_ordered:
            raise ValueError("ordered universe binding mismatch")
        if target["config_binding"] != self._config_values:
            raise ValueError("strategy config binding mismatch")
        expected_common = {
            "cutoff_alignment_ns": self._requirements.cutoff_alignment_ns,
            "market_type": self._requirements.market_type.value,
            "provider_adapter_id": self._requirements.provider_adapter_id,
            "provider_capability_id": self._requirements.provider_capability_id,
            "schema_version": self._requirements.schema_version,
            "stream_count": len(self._requirements.streams),
            "venue": self._requirements.venue,
        }
        if target["common_requirements"] != expected_common:
            raise ValueError("common data requirements binding mismatch")

    def data_requirements(self) -> DataRequirements:
        return self._build_requirements()

    def pipeline_descriptors(
        self,
    ) -> tuple[
        IndicatorPipelineDescriptor,
        SignalPipelineDescriptor,
        EntryGatePipelineDescriptor,
    ]:
        return self._build_descriptors()

    def observation_contract(self) -> ObservationBinding:
        return self._build_observation()

    def simulation_requirements(self) -> SimulationRequirements:
        return self._build_simulation()

    def input_total_order_contract(self) -> dict[str, object]:
        """Project the source-authoritative order plus a contract-compatible rank."""

        return {
            "schema_version": "nt-v4-input-total-order/v1",
            "key_fields": [
                "ts_init",
                "interval_priority",
                "instrument_id",
                "source_sequence",
            ],
            "interval_priorities": {"1h": 0, "5m": 1},
            "source_sequence_semantics": "normalized_row_sequence",
            "stream_order": list(self._ordered_stream_contracts()),
        }

    def payload_schema_versions(self) -> tuple[str, ...]:
        return _PAYLOAD_SCHEMA_VERSIONS

    def simulation_lock_binding(self) -> dict[str, object]:
        """Return compact settings plus a digest of config-derived input order."""

        simulation = self._simulation.to_dict()
        input_order = simulation.pop("input_order")
        total_order = self.input_total_order_contract()
        simulation["input_order"] = {
            "derived_stream_count": len(input_order),
            "interval_priorities": total_order["interval_priorities"],
            "key_fields": total_order["key_fields"],
            "policy": ("ts-init-interval-priority-instrument-id-source-sequence/v1"),
            "sha256": _document_digest(total_order),
            "source_sequence_semantics": total_order["source_sequence_semantics"],
        }
        return simulation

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

    def validate_target_contract(self, target: Mapping[str, object]) -> None:
        target_map = _exact_mapping(target, "validation target")
        if set(target_map) != _TARGET_FIELDS:
            raise ValueError("validation target fields mismatch")
        self._validate_source_bindings(target_map)
        digests = _exact_mapping(target_map["contract_digests"], "contract_digests")
        if set(digests) != _CONTRACT_DIGEST_KEYS or digests != self.contract_digests():
            raise ValueError("contract digest mismatch")
        if target_map["payload_schema_versions"] != list(
            self.payload_schema_versions()
        ):
            raise ValueError("payload schema version binding mismatch")
        if target_map["simulation_requirements"] != self.simulation_lock_binding():
            raise ValueError("simulation requirements binding mismatch")
        parity = _exact_mapping(
            target_map["real_engine_parity"],
            "real_engine_parity",
        )
        if (
            set(parity) != {"owner_task", "required", "status"}
            or parity["owner_task"] != "V4-2B.1-Task-9"
            or parity["required"] is not True
            or parity["status"] not in _REAL_ENGINE_PARITY_STATUSES
        ):
            raise ValueError("real engine parity ownership mismatch")


__all__ = ["S11Ns4dcaAdapter", "ordered_universe_sha256"]
