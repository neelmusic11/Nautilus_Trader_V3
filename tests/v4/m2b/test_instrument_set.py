from __future__ import annotations

from decimal import Decimal
import hashlib
import importlib
import inspect
import socket
from types import ModuleType

import pytest

from nautilus_trader.model.currencies import Currency
from nautilus_trader.model.identifiers import InstrumentId, Symbol
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Money, Price, Quantity

from ntv4.validation.canonical import canonical_json_bytes, require_canonical_decimal
from ntv4.validation.contracts import (
    DATA_REQUIREMENTS_SCHEMA_VERSION,
    DataRequirements,
    DataStreamWarmup,
    InstrumentRole,
    InstrumentSelector,
    MarketType,
    StrategyExtensionPayload,
    StreamKind,
    StreamRequirement,
)
from ntv4.validation.registry import FactoryRegistration, ReviewedRegistry, SourceLock


PROVIDER_SCHEMA = "fixture-instrument-metadata/v1"
STRATEGY_SCHEMA = "portable-instrument-overrides/v1"
PROVIDER_SOURCE_LOCK = SourceLock(
    source_id="tests/fixture-instrument-metadata-v1.py",
    source_sha256="a" * 64,
)
STRATEGY_SOURCE_LOCK = SourceLock(
    source_id="tests/portable-instrument-overrides-v1.py",
    source_sha256="a" * 64,
)


@pytest.fixture(autouse=True)
def _network_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("Task 6 attempted network access")

    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)


def _module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.catalog")
    except ModuleNotFoundError as exc:
        pytest.fail(f"catalog module is not implemented: {exc}")


def _instrument(
    *,
    instrument_id: str = "EUR/GBP.XEUR",
    price_precision: int = 4,
    price_increment: str = "0.0001",
    size_precision: int = 0,
    size_increment: str = "1",
    info: dict[str, object] | None = None,
) -> CurrencyPair:
    quote = Currency.from_str("GBP")
    return CurrencyPair(
        instrument_id=InstrumentId.from_str(instrument_id),
        raw_symbol=Symbol("EUR-GBP"),
        base_currency=Currency.from_str("EUR"),
        quote_currency=quote,
        price_precision=price_precision,
        size_precision=size_precision,
        price_increment=Price.from_str(price_increment),
        size_increment=Quantity.from_str(size_increment),
        ts_event=0,
        ts_init=0,
        max_quantity=Quantity.from_str("1000000"),
        min_quantity=Quantity.from_str("1"),
        max_notional=Money(1_000_000, quote),
        min_notional=Money(10, quote),
        maker_fee=Decimal("0.0001"),
        taker_fee=Decimal("0.0002"),
        info=info,
    )


def _requirements(
    *,
    strategy_payload: dict[str, object] | None = None,
) -> DataRequirements:
    extension = StrategyExtensionPayload.create(
        schema_version=STRATEGY_SCHEMA,
        payload=(
            strategy_payload
            if strategy_payload is not None
            else {"fees": {"maker": "0.0001", "taker": "0.0002"}}
        ),
    )
    return DataRequirements(
        schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id="portable_strategy/v1",
        source_binding_id="portable-source:v1",
        provider_adapter_id="fixture_public/v2",
        provider_capability_id="fixture-candles/v2",
        venue="XEUR",
        market_type=MarketType.SPOT,
        instrument_selectors=(
            InstrumentSelector.create(
                instrument_key="eur_gbp",
                roles=(InstrumentRole.TRADABLE,),
                selector_schema_version="fixture-selector/v2",
                selector_payload={"instrument_code": "EUR-GBP"},
            ),
        ),
        streams=(
            StreamRequirement(
                stream_id="eur_gbp_bars",
                instrument_key="eur_gbp",
                data_kind=StreamKind.BAR,
                duration_ns="900000000000",
                price_type="last",
                aggregation_type="external",
                required_provider_capability_id="fixture-candles/v2",
            ),
        ),
        warmup=(
            DataStreamWarmup(
                stream_id="eur_gbp_bars",
                minimum_observations=2,
                max_staleness_ns="1800000000000",
            ),
        ),
        cutoff_alignment_ns="900000000000",
        required_metadata_field_ids=("price_precision", "size_precision", "filters"),
        strategy_extension=extension,
    )


def _provider_payload(
    *,
    instrument_id: str = "EUR/GBP.XEUR",
) -> dict[str, object]:
    return {
        "instruments": [
            {
                "instrument_key": "eur_gbp",
                "instrument_id": instrument_id,
                "provider_symbol": "EUR-GBP",
                "base_currency": "EUR",
                "quote_currency": "GBP",
                "status": "active",
                "price_precision": 4,
                "size_precision": 0,
                "price_increment": "0.0001",
                "size_increment": "1",
                "quantity": {"minimum": "1", "maximum": "1000000"},
                "notional": {"minimum": "10", "maximum": "1000000"},
                "filters": [
                    {"filter_id": "price", "increment": "0.0001"},
                    {"filter_id": "quantity", "increment": "1"},
                ],
            },
        ],
    }


class _ProviderMetadataSchema:
    schema_version = PROVIDER_SCHEMA

    def validate(
        self,
        payload: object,
        *,
        requirements: DataRequirements,
        instruments: tuple[object, ...],
    ) -> None:
        if type(payload) is not dict or set(payload) != {"instruments"}:
            raise ValueError("provider metadata has an invalid shape")
        records = payload["instruments"]
        if type(records) is not list or len(records) != len(instruments):
            raise ValueError("provider metadata instrument coverage mismatch")
        for record, envelope in zip(records, instruments, strict=True):
            if type(record) is not dict:
                raise TypeError("provider metadata record must be an exact object")
            for field in requirements.required_metadata_field_ids:
                if field not in record:
                    raise ValueError(f"missing precision or metadata field: {field}")
            filters = record["filters"]
            if type(filters) is not list:
                raise TypeError("filters must be an exact list")
            filter_ids = {
                item.get("filter_id") for item in filters if type(item) is dict
            }
            if not {"price", "quantity"} <= filter_ids:
                raise ValueError("missing required filter")
            if record.get("instrument_key") != envelope.instrument_key:
                raise ValueError("provider metadata instrument key mismatch")
            if record.get("instrument_id") != envelope.instrument.id.value:
                raise ValueError("provider metadata instrument identity mismatch")
            instrument = envelope.instrument
            if record["price_precision"] != instrument.price_precision:
                raise ValueError("provider price precision mismatch")
            if record["size_precision"] != instrument.size_precision:
                raise ValueError("provider size precision mismatch")
            if record["price_increment"] != str(instrument.price_increment):
                raise ValueError("provider price increment mismatch")
            if record["size_increment"] != str(instrument.size_increment):
                raise ValueError("provider size increment mismatch")


class _StrategyOverrideSchema:
    schema_version = STRATEGY_SCHEMA

    def validate(
        self,
        payload: object,
        *,
        requirements: DataRequirements,
        instruments: tuple[object, ...],
    ) -> None:
        del requirements
        if type(payload) is not dict or set(payload) != {"fees"}:
            raise ValueError("strategy overrides have an invalid shape")
        fees = payload["fees"]
        if type(fees) is not dict or set(fees) != {"maker", "taker"}:
            raise ValueError("strategy fee overrides are missing")
        maker = require_canonical_decimal(fees["maker"])
        taker = require_canonical_decimal(fees["taker"])
        for envelope in instruments:
            if Decimal(maker) != envelope.instrument.maker_fee:
                raise ValueError("strategy maker fee override mismatch")
            if Decimal(taker) != envelope.instrument.taker_fee:
                raise ValueError("strategy taker fee override mismatch")


def _registry(
    registry_id: str,
    validator: object,
    *,
    source_lock: SourceLock | None = None,
) -> ReviewedRegistry[object]:
    selected_lock = (
        source_lock
        or {
            PROVIDER_SCHEMA: PROVIDER_SOURCE_LOCK,
            STRATEGY_SCHEMA: STRATEGY_SOURCE_LOCK,
        }[registry_id]
    )
    return ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id=registry_id,
                source_lock=selected_lock,
                factory=lambda: validator,
            ),
        )
    )


def _build(
    provider_payload: dict[str, object],
    *,
    requirements: DataRequirements | None = None,
    instrument: CurrencyPair | None = None,
) -> object:
    catalog = _module()
    selected = requirements or _requirements()
    return catalog.build_instrument_set(
        requirements=selected,
        instruments=(
            catalog.InstrumentEnvelope(
                instrument_key="eur_gbp",
                instrument=instrument or _instrument(),
            ),
        ),
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_payload=provider_payload,
        provider_schema_registry=_registry(
            PROVIDER_SCHEMA,
            _ProviderMetadataSchema(),
        ),
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=_registry(
            STRATEGY_SCHEMA,
            _StrategyOverrideSchema(),
        ),
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
    )


def test_generic_instrument_envelope_binds_provider_and_strategy_payloads() -> None:
    catalog = _module()
    requirements = _requirements()
    provider_payload = _provider_payload()
    instrument_set = _build(provider_payload, requirements=requirements)

    document = instrument_set.document
    assert set(document) == {
        "schema_version",
        "data_requirements_id",
        "provider_adapter_id",
        "provider_payload_schema_version",
        "provider_payload_sha256",
        "provider_payload",
        "strategy_adapter_id",
        "strategy_payload_schema_version",
        "strategy_payload_sha256",
        "strategy_payload",
    }
    assert document["schema_version"] == catalog.INSTRUMENT_SET_SCHEMA_VERSION
    assert document["data_requirements_id"] == requirements.requirements_id
    assert document["provider_adapter_id"] == requirements.provider_adapter_id
    assert document["strategy_adapter_id"] == requirements.strategy_adapter_id
    assert document["provider_payload"] == provider_payload
    assert document["strategy_payload"] == {
        "fees": {"maker": "0.0001", "taker": "0.0002"}
    }
    assert document["strategy_payload_sha256"] == (
        requirements.strategy_extension.payload_sha256
    )
    expected_id = hashlib.sha256(
        catalog.INSTRUMENT_SET_SCHEMA_VERSION.encode("ascii")
        + b"\0"
        + canonical_json_bytes(document)
    ).hexdigest()
    assert instrument_set.instrument_set_id == expected_id
    assert instrument_set.canonical_bytes == canonical_json_bytes(document)
    assert tuple(item.instrument_key for item in instrument_set.instruments) == (
        "eur_gbp",
    )
    assert instrument_set.instruments[0].instrument.id.value == "EUR/GBP.XEUR"


def test_instrument_set_snapshots_mutable_payloads_and_native_instruments() -> None:
    provider_payload = _provider_payload()
    instrument = _instrument(info={"origin": "fixture"})
    catalog = _module()
    envelope = catalog.InstrumentEnvelope(
        instrument_key="eur_gbp",
        instrument=instrument,
    )
    result = catalog.build_instrument_set(
        requirements=_requirements(),
        instruments=(envelope,),
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_payload=provider_payload,
        provider_schema_registry=_registry(PROVIDER_SCHEMA, _ProviderMetadataSchema()),
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=_registry(STRATEGY_SCHEMA, _StrategyOverrideSchema()),
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
    )
    before = result.canonical_bytes

    provider_payload["instruments"][0]["provider_symbol"] = "MUTATED"  # type: ignore[index]
    instrument.info["mutated"] = True

    assert result.canonical_bytes == before
    assert (
        result.document["provider_payload"]["instruments"][0][  # type: ignore[index]
            "provider_symbol"
        ]
        == "EUR-GBP"
    )
    assert result.instruments[0].instrument is not instrument
    assert result.instruments[0].instrument.info == {"origin": "fixture"}

    escaped = result.instruments[0].instrument
    escaped.info["origin"] = "tampered"
    assert result.instruments[0].instrument.info == {"origin": "fixture"}


def test_direct_instrument_set_identity_construction_is_structural_only() -> None:
    catalog = _module()
    validated = _build(_provider_payload())

    reconstructed = catalog.InstrumentSetIdentity(
        _document_bytes=validated.canonical_bytes,
        instrument_set_id=validated.instrument_set_id,
        instruments=validated.instruments,
    )

    assert reconstructed.canonical_bytes == validated.canonical_bytes
    assert reconstructed.instrument_set_id == validated.instrument_set_id
    assert reconstructed.instruments == validated.instruments


def test_native_instrument_venue_must_match_data_requirements() -> None:
    catalog = _module()
    wrong_id = "EUR/GBP.XALT"

    with pytest.raises(ValueError, match="venue|requirements"):
        catalog.build_instrument_set(
            requirements=_requirements(),
            instruments=(
                catalog.InstrumentEnvelope(
                    instrument_key="eur_gbp",
                    instrument=_instrument(instrument_id=wrong_id),
                ),
            ),
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_payload=_provider_payload(instrument_id=wrong_id),
            provider_schema_registry=_registry(
                PROVIDER_SCHEMA,
                _ProviderMetadataSchema(),
            ),
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=_registry(
                STRATEGY_SCHEMA,
                _StrategyOverrideSchema(),
            ),
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        )


@pytest.mark.parametrize(
    ("mutate", "message"),
    (
        (
            lambda payload: payload["instruments"][0].pop("price_precision"),
            "precision|metadata",
        ),
        (
            lambda payload: payload["instruments"][0].__setitem__(
                "filters",
                [{"filter_id": "price", "increment": "0.0001"}],
            ),
            "filter",
        ),
    ),
)
def test_missing_provider_precision_or_required_filter_fails_closed(
    mutate: object,
    message: str,
) -> None:
    payload = _provider_payload()
    mutate(payload)  # type: ignore[operator]

    with pytest.raises(ValueError, match=message):
        _build(payload)


@pytest.mark.parametrize(
    "instrument",
    (
        _instrument(price_precision=5, price_increment="0.00001"),
        _instrument(size_precision=2, size_increment="0.01"),
        _instrument(price_increment="0.0002"),
        _instrument(size_increment="2"),
    ),
)
def test_provider_schema_binds_native_precision_and_increment_fields(
    instrument: CurrencyPair,
) -> None:
    with pytest.raises(ValueError, match="precision|increment|native|provider"):
        _build(_provider_payload(), instrument=instrument)


def test_instrument_set_schema_creation_requires_exact_source_locks() -> None:
    catalog = _module()
    wrong_provider_lock = SourceLock(
        source_id=PROVIDER_SOURCE_LOCK.source_id,
        source_sha256="f" * 64,
    )

    with pytest.raises(ValueError, match="source-lock"):
        catalog.build_instrument_set(
            requirements=_requirements(),
            instruments=(
                catalog.InstrumentEnvelope(
                    instrument_key="eur_gbp",
                    instrument=_instrument(),
                ),
            ),
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_payload=_provider_payload(),
            provider_schema_registry=_registry(
                PROVIDER_SCHEMA,
                _ProviderMetadataSchema(),
            ),
            provider_schema_source_lock=wrong_provider_lock,
            strategy_schema_registry=_registry(
                STRATEGY_SCHEMA,
                _StrategyOverrideSchema(),
            ),
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        )


def test_strategy_overrides_are_schema_validated_and_hash_bound() -> None:
    requirements = _requirements(
        strategy_payload={"fees": {"maker": "0.0001"}},
    )

    with pytest.raises(ValueError, match="fee|override"):
        _build(_provider_payload(), requirements=requirements)

    catalog = _module()
    with pytest.raises((KeyError, ValueError), match="schema|registry|unknown"):
        catalog.build_instrument_set(
            requirements=_requirements(),
            instruments=(
                catalog.InstrumentEnvelope(
                    instrument_key="eur_gbp",
                    instrument=_instrument(),
                ),
            ),
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_payload=_provider_payload(),
            provider_schema_registry=_registry(
                PROVIDER_SCHEMA,
                _ProviderMetadataSchema(),
            ),
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=ReviewedRegistry(()),
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        )


def test_instrument_envelopes_must_exactly_cover_selector_order() -> None:
    catalog = _module()
    requirements = _requirements()
    provider_registry = _registry(PROVIDER_SCHEMA, _ProviderMetadataSchema())
    strategy_registry = _registry(STRATEGY_SCHEMA, _StrategyOverrideSchema())

    with pytest.raises(ValueError, match="coverage|selector|instrument"):
        catalog.build_instrument_set(
            requirements=requirements,
            instruments=(),
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_payload=_provider_payload(),
            provider_schema_registry=provider_registry,
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=strategy_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        )

    with pytest.raises(ValueError, match="coverage|selector|instrument"):
        catalog.build_instrument_set(
            requirements=requirements,
            instruments=(
                catalog.InstrumentEnvelope(
                    instrument_key="other_key",
                    instrument=_instrument(),
                ),
            ),
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_payload=_provider_payload(),
            provider_schema_registry=provider_registry,
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=strategy_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        )


def test_generic_catalog_module_has_no_provider_or_strategy_literals() -> None:
    source = inspect.getsource(_module()).lower()
    for forbidden in (
        "strategies.",
        "s11",
        "bitcoin",
        "btc",
        "binance",
        "usdt",
        '"5m"',
        '"1h"',
    ):
        assert forbidden not in source
