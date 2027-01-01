from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from decimal import Decimal
import gc
import hashlib
import importlib
import json
import os
from pathlib import Path
import socket
from threading import Barrier
import tracemalloc
from types import CellType, MappingProxyType, ModuleType
from typing import Callable, Iterator
import weakref

import pytest

from nautilus_trader.model.currencies import Currency
from nautilus_trader.model.data import Bar, BarSpecification, BarType
from nautilus_trader.model.enums import AggregationSource, PriceType
from nautilus_trader.model.identifiers import InstrumentId, Symbol
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.persistence.catalog import ParquetDataCatalog

from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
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
from ntv4.validation.coverage import (
    DISK_PREFLIGHT_SCHEMA_VERSION,
    INHERITED_MINIMUM_FREE_AFTER_BYTES,
    DiskPreflightResult,
    DiskPreflightStatus,
)
from ntv4.validation.dataset import DatasetContentIdentity, build_dataset_content
from ntv4.validation.normalization import (
    NORMALIZED_BAR_SCHEMA_VERSION,
    BarProvenance,
    NormalizedBar,
    NormalizedBarRecord,
)
from ntv4.validation.registry import FactoryRegistration, ReviewedRegistry, SourceLock


PROVIDER_SCHEMA = "fixture-instrument-metadata/v1"
STRATEGY_SCHEMA = "portable-instrument-overrides/v1"
PROVIDER_SOURCE_LOCK = SourceLock(
    source_id="tests/fixture-instrument-metadata-v1.py",
    source_sha256="b" * 64,
)
STRATEGY_SOURCE_LOCK = SourceLock(
    source_id="tests/portable-instrument-overrides-v1.py",
    source_sha256="b" * 64,
)
START_NS = 1_767_225_600_000_000_000
SHORT_NS = 900_000_000_000
LONG_NS = 3_600_000_000_000


def _passing_disk_preflight() -> DiskPreflightResult:
    remote = 1
    expanded = 2
    native_catalog = 4
    receipt_inventory = 1
    staging_overhead = 1
    final_overhead = 1
    staging = remote + expanded + native_catalog + receipt_inventory + staging_overhead
    final = remote + native_catalog + receipt_inventory + final_overhead
    peak = staging + final
    free = INHERITED_MINIMUM_FREE_AFTER_BYTES + peak + 1_000_000
    return DiskPreflightResult(
        schema_version=DISK_PREFLIGHT_SCHEMA_VERSION,
        artifact_count=1,
        remote_source_bytes=remote,
        expanded_working_bytes=expanded,
        catalog_bytes=native_catalog,
        receipt_and_inventory_bytes=receipt_inventory,
        staging_overhead_bytes=staging_overhead,
        final_overhead_bytes=final_overhead,
        staging_bytes=staging,
        final_generation_bytes=final,
        simultaneous_peak_bytes=peak,
        current_free_bytes=free,
        minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
        projected_free_after_bytes=free - peak,
        status=DiskPreflightStatus.PASS,
    )


_TEST_WORKING_ROOT: Path | None = None
_TEST_DISK_PREFLIGHT: DiskPreflightResult | None = None


def _catalog_work_options() -> dict[str, object]:
    if _TEST_WORKING_ROOT is None or _TEST_DISK_PREFLIGHT is None:
        raise AssertionError("catalog test work authority is not configured")
    return {
        "working_root": _TEST_WORKING_ROOT,
        "disk_preflight": _TEST_DISK_PREFLIGHT,
    }


@pytest.fixture(autouse=True)
def _network_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("Task 6 attempted network access")

    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)


@pytest.fixture(autouse=True)
def _catalog_working_authority(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    global _TEST_DISK_PREFLIGHT, _TEST_WORKING_ROOT
    working_root = tmp_path / "catalog-working-root"
    working_root.mkdir()
    preflight = _passing_disk_preflight()
    _TEST_WORKING_ROOT = working_root
    _TEST_DISK_PREFLIGHT = preflight
    monkeypatch.setattr(
        _module(),
        "_filesystem_free_bytes",
        lambda _root: preflight.current_free_bytes,
    )
    try:
        yield
    finally:
        _TEST_WORKING_ROOT = None
        _TEST_DISK_PREFLIGHT = None


def _module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.catalog")
    except ModuleNotFoundError as exc:
        pytest.fail(f"catalog module is not implemented: {exc}")


def _publication() -> ModuleType:
    return importlib.import_module("ntv4.validation.publication")


def _instrument(
    *,
    price_precision: int = 4,
    price_increment: str = "0.0001",
    size_precision: int = 0,
    size_increment: str = "1",
    info: dict[str, object] | None = None,
) -> CurrencyPair:
    quote = Currency.from_str("GBP")
    return CurrencyPair(
        instrument_id=InstrumentId.from_str("EUR/GBP.XEUR"),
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
    price_type: str = "last",
    aggregation_type: str = "external",
) -> DataRequirements:
    streams = (
        StreamRequirement(
            stream_id="eur_gbp_short",
            instrument_key="eur_gbp",
            data_kind=StreamKind.BAR,
            duration_ns=str(SHORT_NS),
            price_type=price_type,
            aggregation_type=aggregation_type,
            required_provider_capability_id="fixture-candles/v2",
        ),
        StreamRequirement(
            stream_id="eur_gbp_long",
            instrument_key="eur_gbp",
            data_kind=StreamKind.BAR,
            duration_ns=str(LONG_NS),
            price_type=price_type,
            aggregation_type=aggregation_type,
            required_provider_capability_id="fixture-candles/v2",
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
        streams=streams,
        warmup=tuple(
            DataStreamWarmup(
                stream_id=stream.stream_id,
                minimum_observations=1,
                max_staleness_ns=str(int(stream.duration_ns) * 2),
            )
            for stream in streams
        ),
        cutoff_alignment_ns=str(SHORT_NS),
        required_metadata_field_ids=("price_precision", "size_precision", "filters"),
        strategy_extension=StrategyExtensionPayload.create(
            schema_version=STRATEGY_SCHEMA,
            payload={"fees": {"maker": "0.0001", "taker": "0.0002"}},
        ),
    )


def _provider_payload() -> dict[str, object]:
    return {
        "instruments": [
            {
                "instrument_key": "eur_gbp",
                "instrument_id": "EUR/GBP.XEUR",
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


class _ProviderSchema:
    schema_version = PROVIDER_SCHEMA

    def validate(
        self,
        payload: object,
        *,
        requirements: DataRequirements,
        instruments: tuple[object, ...],
    ) -> None:
        if type(payload) is not dict or set(payload) != {"instruments"}:
            raise ValueError("provider metadata shape mismatch")
        records = payload["instruments"]
        if type(records) is not list or len(records) != len(instruments):
            raise ValueError("provider metadata coverage mismatch")
        for record, envelope in zip(records, instruments, strict=True):
            if type(record) is not dict:
                raise TypeError("provider metadata record must be an exact object")
            if record.get("instrument_key") != envelope.instrument_key:
                raise ValueError("instrument key mismatch")
            if record.get("instrument_id") != envelope.instrument.id.value:
                raise ValueError("instrument ID mismatch")
            instrument = envelope.instrument
            if record.get("price_precision") != instrument.price_precision:
                raise ValueError("provider price precision mismatch")
            if record.get("size_precision") != instrument.size_precision:
                raise ValueError("provider size precision mismatch")
            if record.get("price_increment") != str(instrument.price_increment):
                raise ValueError("provider price increment mismatch")
            if record.get("size_increment") != str(instrument.size_increment):
                raise ValueError("provider size increment mismatch")
            for field in requirements.required_metadata_field_ids:
                if field not in record:
                    raise ValueError(f"missing provider metadata: {field}")
            filter_ids = {
                item.get("filter_id")
                for item in record["filters"]
                if type(item) is dict
            }
            if filter_ids != {"price", "quantity"}:
                raise ValueError("required filter mismatch")


class _StrategySchema:
    schema_version = STRATEGY_SCHEMA

    def validate(
        self,
        payload: object,
        *,
        requirements: DataRequirements,
        instruments: tuple[object, ...],
    ) -> None:
        del requirements
        if payload != {"fees": {"maker": "0.0001", "taker": "0.0002"}}:
            raise ValueError("strategy overrides mismatch")
        if any(item.instrument.maker_fee != Decimal("0.0001") for item in instruments):
            raise ValueError("native instrument maker fee mismatch")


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


def _request_lock_document(requirements: DataRequirements) -> dict[str, object]:
    return {
        "schema_version": "nt-v4-validation-request-lock/v1",
        "strategy_adapter_id": requirements.strategy_adapter_id,
        "provider_adapter_id": requirements.provider_adapter_id,
        "source_binding_id": requirements.source_binding_id,
        "data_requirements_id": requirements.requirements_id,
        "resolved_window": {
            "schema_version": "nt-v4-validation-resolved-window/v1",
            "mode": "explicit",
            "start_utc": "2026-01-01T00:00:00Z",
            "end_exclusive_utc": "2026-01-01T02:00:00Z",
            "start_ns": str(START_NS),
            "end_exclusive_ns": str(START_NS + (2 * LONG_NS)),
            "resolution_time_utc": "2026-01-02T00:00:00Z",
            "resolution_time_ns": "1767312000000000000",
            "settle_buffer_seconds": 0,
            "settled_through_ns": "1767312000000000000",
            "cutoff_alignment_ns": str(SHORT_NS),
            "lookback": None,
        },
        "settle_policy": {
            "end_policy": "last_fully_closed_bar",
            "settle_buffer_seconds": 0,
        },
        "acquisition_policy_ref": "fixture_archive_rest/v1",
        "normalization_schema_version": NORMALIZED_BAR_SCHEMA_VERSION,
    }


def _record(
    duration: int,
    opened: int,
    row_number: int,
    *,
    requirements: DataRequirements | None = None,
) -> NormalizedBarRecord:
    selected_requirements = requirements or _requirements()
    event = opened + duration
    close = Decimal("1.1000") + Decimal(row_number) / Decimal("1000")
    close_text = format(close.normalize(), "f")
    return NormalizedBarRecord(
        bar=NormalizedBar(
            schema_version=NORMALIZED_BAR_SCHEMA_VERSION,
            data_requirements_id=selected_requirements.requirements_id,
            provider_adapter_id="fixture_public/v2",
            instrument_id="EUR/GBP.XEUR",
            venue="XEUR",
            market_type="spot",
            bar_interval_ns=str(duration),
            source_open_ns=str(opened),
            ts_event_ns=str(event),
            ts_init_ns=str(event),
            open="1.1",
            high="1.2",
            low="1",
            close=close_text,
            volume=str(row_number + 10),
        ),
        provenance=BarProvenance(
            source_close_inclusive_ns=str(event - 1_000_000),
            source_unit_ns="1000000",
            source_artifact_id="fixture:catalog",
            source_row_number=row_number,
        ),
    )


@dataclass(frozen=True)
class _CatalogFixture:
    requirements: DataRequirements
    request_lock: object
    instrument_set: object
    provider_schema_registry: ReviewedRegistry[object]
    strategy_schema_registry: ReviewedRegistry[object]
    records: tuple[NormalizedBarRecord, ...]
    dataset: DatasetContentIdentity


def _fixture(
    *,
    instrument_info: dict[str, object] | None = None,
    price_type: str = "last",
    aggregation_type: str = "external",
) -> _CatalogFixture:
    catalog = _module()
    publication = _publication()
    requirements = _requirements(
        price_type=price_type,
        aggregation_type=aggregation_type,
    )
    request_lock = publication.create_request_lock(_request_lock_document(requirements))
    provider_schema_registry = _registry(PROVIDER_SCHEMA, _ProviderSchema())
    strategy_schema_registry = _registry(STRATEGY_SCHEMA, _StrategySchema())
    instrument_set = catalog.build_instrument_set(
        requirements=requirements,
        instruments=(
            catalog.InstrumentEnvelope(
                instrument_key="eur_gbp",
                instrument=_instrument(info=instrument_info),
            ),
        ),
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_payload=_provider_payload(),
        provider_schema_registry=provider_schema_registry,
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=strategy_schema_registry,
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
    )
    records = (
        _record(SHORT_NS, START_NS, 1, requirements=requirements),
        _record(
            SHORT_NS,
            START_NS + SHORT_NS,
            2,
            requirements=requirements,
        ),
        _record(LONG_NS, START_NS, 3, requirements=requirements),
    )
    dataset = build_dataset_content(
        records,
        strategy_adapter_id=requirements.strategy_adapter_id,
        provider_adapter_id=requirements.provider_adapter_id,
        data_requirements_id=requirements.requirements_id,
        request_lock_id=request_lock.request_lock_id,
        instrument_set_id=instrument_set.instrument_set_id,
    )
    return _CatalogFixture(
        requirements=requirements,
        request_lock=request_lock,
        instrument_set=instrument_set,
        provider_schema_registry=provider_schema_registry,
        strategy_schema_registry=strategy_schema_registry,
        records=records,
        dataset=dataset,
    )


def _complete_fixture() -> _CatalogFixture:
    fixture = _fixture()
    records = tuple(
        _record(SHORT_NS, START_NS + offset, row_number)
        for row_number, offset in enumerate(range(0, 2 * LONG_NS, SHORT_NS), 1)
    ) + tuple(
        _record(LONG_NS, START_NS + offset, row_number)
        for row_number, offset in enumerate(range(0, 2 * LONG_NS, LONG_NS), 20)
    )
    dataset = build_dataset_content(
        records,
        strategy_adapter_id=fixture.requirements.strategy_adapter_id,
        provider_adapter_id=fixture.requirements.provider_adapter_id,
        data_requirements_id=fixture.requirements.requirements_id,
        request_lock_id=fixture.request_lock.request_lock_id,
        instrument_set_id=fixture.instrument_set.instrument_set_id,
    )
    return _CatalogFixture(
        requirements=fixture.requirements,
        request_lock=fixture.request_lock,
        instrument_set=fixture.instrument_set,
        provider_schema_registry=fixture.provider_schema_registry,
        strategy_schema_registry=fixture.strategy_schema_registry,
        records=records,
        dataset=dataset,
    )


class _MemoryWriter:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def write_catalog(self, relative_path: str, body: bytes) -> None:
        if relative_path in self.files:
            raise AssertionError(f"duplicate catalog output: {relative_path}")
        if type(body) is not bytes:
            raise TypeError("catalog output must be exact bytes")
        self.files[relative_path] = body


class _MemoryReader:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    def read_bytes(self, relative_path: str) -> bytes:
        return self.files[relative_path]

    def paths(self) -> tuple[str, ...]:
        return tuple(sorted(self.files, key=lambda value: value.encode("utf-8")))

    def iter_chunks(
        self,
        relative_path: str,
        *,
        chunk_size: int = 64 * 1024,
    ) -> Iterator[bytes]:
        body = self.files[relative_path]
        for offset in range(0, len(body), chunk_size):
            yield body[offset : offset + chunk_size]


def _catalog_verifier(
    fixture: _CatalogFixture,
    catalog: ModuleType | None = None,
) -> object:
    selected = catalog or _module()
    return selected.NautilusCatalogVerifier(
        requirements=fixture.requirements,
        instrument_set=fixture.instrument_set,
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_schema_registry=fixture.provider_schema_registry,
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=fixture.strategy_schema_registry,
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        **_catalog_work_options(),
    )


def _catalog_verifier_registry(
    catalog: ModuleType,
    fixture: _CatalogFixture,
) -> ReviewedRegistry[object]:
    verifier = _catalog_verifier(fixture, catalog)
    return ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id=verifier.verifier_id,
                source_lock=SourceLock(
                    source_id="ntv4/validation/catalog.py",
                    source_sha256="c" * 64,
                ),
                factory=lambda: verifier,
            ),
        )
    )


def _slot_set_sha256(start_ns: int, end_exclusive_ns: int, duration_ns: int) -> str:
    digest = hashlib.sha256(b"nt-v4-validation-slot-set/v1\0")
    for opened in range(start_ns, end_exclusive_ns, duration_ns):
        digest.update(str(opened).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _success_provenance(
    fixture: _CatalogFixture,
    configuration_reference: dict[str, object],
) -> dict[str, object]:
    instrument_ids = sorted(
        {item["instrument_id"] for item in fixture.dataset.document["series"]},
        key=lambda value: value.encode("utf-8"),
    )
    request_window = fixture.request_lock.document["resolved_window"]
    start_ns = int(request_window["start_ns"])
    end_exclusive_ns = int(request_window["end_exclusive_ns"])
    coverage = []
    for series in fixture.dataset.document["series"]:
        duration_ns = int(series["bar_interval_ns"])
        coverage.append(
            {
                "schema_version": "nt-v4-validation-series-coverage/v1",
                "instrument_id": series["instrument_id"],
                "bar_interval_ns": series["bar_interval_ns"],
                "window_start_ns": str(start_ns),
                "window_end_exclusive_ns": str(end_exclusive_ns),
                "expected_open_ns_sha256": _slot_set_sha256(
                    start_ns,
                    end_exclusive_ns,
                    duration_ns,
                ),
                "expected_first_source_open_ns": str(start_ns),
                "expected_last_source_open_ns": str(end_exclusive_ns - duration_ns),
                "observed_first_source_open_ns": series["first_source_open_ns"],
                "observed_last_source_open_ns": series["last_source_open_ns"],
                "expected_row_count": (end_exclusive_ns - start_ns) // duration_ns,
                "observed_row_count": series["row_count"],
                "identical_overlap_count": 0,
                "repaired_row_count": 0,
                "missing_row_count": 0,
                "conflicting_row_count": 0,
                "row_stream_sha256": series["row_stream_sha256"],
                "rest_repair_ids": [],
                "repaired_open_ns": [],
                "pre_listing": None,
                "status": "complete",
            }
        )
    return {
        "source_identities": {
            "platform": {
                "component_id": "nt-v4",
                "version": "v4",
                "source_sha256": "1" * 64,
            },
            "strategy": {
                "component_id": fixture.requirements.strategy_adapter_id,
                "version": "v1",
                "source_sha256": "2" * 64,
            },
            "nautilus": {
                "component_id": "nautilus_trader",
                "version": "1.224.0",
                "source_sha256": "3" * 64,
            },
        },
        "configuration": configuration_reference,
        "resolved_universe": {
            "instrument_ids": instrument_ids,
            "sha256": hashlib.sha256(canonical_json_bytes(instrument_ids)).hexdigest(),
        },
        "retrievals": [],
        "rest_repairs": [],
        "coverage": coverage,
        "tool_versions": [
            {
                "component_id": "python",
                "version": "3",
                "source_sha256": "4" * 64,
            }
        ],
    }


def _materialize(
    fixture: _CatalogFixture, records: object
) -> tuple[object, _MemoryWriter]:
    writer = _MemoryWriter()
    result = _module().materialize_catalog(
        records,
        requirements=fixture.requirements,
        dataset_content=fixture.dataset,
        instrument_set=fixture.instrument_set,
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_schema_registry=fixture.provider_schema_registry,
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=fixture.strategy_schema_registry,
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        catalog_writer=writer,
        **_catalog_work_options(),
    )
    return result, writer


def _materialize_with_work_authority(
    fixture: _CatalogFixture,
    writer: _MemoryWriter,
    *,
    working_root: Path,
    disk_preflight: DiskPreflightResult,
) -> object:
    return _module().materialize_catalog(
        fixture.records,
        requirements=fixture.requirements,
        dataset_content=fixture.dataset,
        instrument_set=fixture.instrument_set,
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_schema_registry=fixture.provider_schema_registry,
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=fixture.strategy_schema_registry,
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        catalog_writer=writer,
        working_root=working_root,
        disk_preflight=disk_preflight,
    )


def _instrument_set_document_without_required_filter(
    fixture: _CatalogFixture,
) -> tuple[bytes, str]:
    catalog = _module()
    document = fixture.instrument_set.document
    provider_payload = document["provider_payload"]
    provider_payload["instruments"][0].pop("filters")
    document["provider_payload_sha256"] = hashlib.sha256(
        canonical_json_bytes(provider_payload)
    ).hexdigest()
    body = canonical_json_bytes(document)
    instrument_set_id = hashlib.sha256(
        catalog.INSTRUMENT_SET_SCHEMA_VERSION.encode("ascii") + b"\0" + body
    ).hexdigest()
    return body, instrument_set_id


def _dataset_for_instrument_set(
    fixture: _CatalogFixture,
    instrument_set_id: str,
) -> DatasetContentIdentity:
    return build_dataset_content(
        fixture.records,
        strategy_adapter_id=fixture.requirements.strategy_adapter_id,
        provider_adapter_id=fixture.requirements.provider_adapter_id,
        data_requirements_id=fixture.requirements.requirements_id,
        request_lock_id=fixture.request_lock.request_lock_id,
        instrument_set_id=instrument_set_id,
    )


def _catalog_without_required_filter(
    fixture: _CatalogFixture,
    files: dict[str, bytes],
) -> tuple[dict[str, bytes], DatasetContentIdentity]:
    instrument_set_body, instrument_set_id = (
        _instrument_set_document_without_required_filter(fixture)
    )
    dataset = _dataset_for_instrument_set(fixture, instrument_set_id)
    instrument_map = load_json_strict(files["instrument-map.json"])
    instrument_map["instrument_set_id"] = instrument_set_id
    manifest = load_json_strict(files["manifest.json"])
    manifest["instrument_set_id"] = instrument_set_id
    manifest["dataset_content_id"] = dataset.dataset_content_id
    tampered = dict(files)
    tampered["instrument-set.json"] = instrument_set_body
    tampered["instrument-map.json"] = canonical_json_bytes(instrument_map)
    tampered["manifest.json"] = canonical_json_bytes(manifest)
    return tampered, dataset


def _verifier_closure_cell(verifier: object, name: str) -> CellType | None:
    function = getattr(type(verifier), "verify")
    closure = getattr(function, "__closure__", None)
    code = getattr(function, "__code__", None)
    if closure is None or code is None:
        return None
    return dict(zip(code.co_freevars, closure, strict=True)).get(name)


def _restore_native(files: dict[str, bytes], root: Path) -> Path:
    native = root / "native"
    for relative, body in files.items():
        if not relative.startswith("native/"):
            continue
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(body)
    return native


def _native_instrument_sha256(instrument: Instrument) -> str:
    serializer = getattr(type(instrument), "to_dict")
    body = json.dumps(
        serializer(instrument),
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def _rewrite_native_catalog(
    files: dict[str, bytes],
    root: Path,
    *,
    instrument_transform: Callable[[Instrument], Instrument] = lambda value: value,
    bar_transform: Callable[[Bar], Bar] = lambda value: value,
) -> dict[str, bytes]:
    source_native = _restore_native(files, root / "source")
    source = ParquetDataCatalog(str(source_native), fs_protocol="file")
    source_instruments = source.instruments()
    source_bars = source.bars()
    rewritten_instruments = [
        instrument_transform(instrument) for instrument in source_instruments
    ]
    rewritten_bars = [bar_transform(bar) for bar in source_bars]
    bar_type_map = {
        str(source_bar.bar_type): str(rewritten_bar.bar_type)
        for source_bar, rewritten_bar in zip(
            source_bars,
            rewritten_bars,
            strict=True,
        )
    }

    rewritten_native = root / "rewritten" / "native"
    rewritten_native.mkdir(parents=True)
    destination = ParquetDataCatalog(str(rewritten_native), fs_protocol="file")
    destination.write_data(rewritten_instruments)
    destination.write_data(rewritten_bars)

    tampered = {
        relative_path: body
        for relative_path, body in files.items()
        if not relative_path.startswith("native/")
    }
    file_inventory: list[dict[str, object]] = []
    for path in sorted(
        rewritten_native.rglob("*"),
        key=lambda item: item.as_posix().encode("utf-8"),
    ):
        if not path.is_file():
            continue
        body = path.read_bytes()
        relative_path = f"native/{path.relative_to(rewritten_native).as_posix()}"
        tampered[relative_path] = body
        file_inventory.append(
            {
                "path": relative_path,
                "size_bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
            }
        )

    instrument_map = load_json_strict(tampered["instrument-map.json"])
    rewritten_by_id = {
        instrument.id.value: instrument for instrument in rewritten_instruments
    }
    for binding in instrument_map["instruments"]:
        if "native_instrument_sha256" in binding:
            binding["native_instrument_sha256"] = _native_instrument_sha256(
                rewritten_by_id[binding["instrument_id"]]
            )
    tampered["instrument-map.json"] = canonical_json_bytes(instrument_map)

    manifest = load_json_strict(tampered["manifest.json"])
    manifest["files"] = file_inventory
    for series in manifest["series"]:
        series["bar_type"] = bar_type_map[series["bar_type"]]
    tampered["manifest.json"] = canonical_json_bytes(manifest)
    return tampered


def _grafted_bar(bar: Bar, attack: str) -> Bar:
    specification = bar.bar_type.spec
    aggregation_source = bar.bar_type.aggregation_source
    if attack == "price_type":
        specification = BarSpecification(
            specification.step,
            specification.aggregation,
            PriceType.BID,
        )
    elif attack == "aggregation_type":
        aggregation_source = AggregationSource.INTERNAL
    else:
        raise AssertionError(f"unsupported test attack: {attack}")
    return Bar(
        BarType(
            bar.bar_type.instrument_id,
            specification,
            aggregation_source,
        ),
        bar.open,
        bar.high,
        bar.low,
        bar.close,
        bar.volume,
        bar.ts_event,
        bar.ts_init,
        bar.is_revision,
    )


def test_materializes_multiple_durations_with_close_exclusive_wrangler_timestamps(
    tmp_path: Path,
) -> None:
    fixture = _fixture()
    result, writer = _materialize(fixture, reversed(fixture.records))
    manifest_bytes = writer.files["manifest.json"]
    manifest = load_json_strict(manifest_bytes)

    assert manifest_bytes == canonical_json_bytes(manifest)
    assert result.dataset_content_id == fixture.dataset.dataset_content_id
    assert result.instrument_set_id == fixture.instrument_set.instrument_set_id
    assert [item["bar_interval_ns"] for item in manifest["series"]] == [
        str(SHORT_NS),
        str(LONG_NS),
    ]
    assert [item["row_count"] for item in manifest["series"]] == [2, 1]
    assert [item["first_source_open_ns"] for item in manifest["series"]] == [
        str(START_NS),
        str(START_NS),
    ]
    assert [item["last_ts_event_ns"] for item in manifest["series"]] == [
        str(START_NS + (2 * SHORT_NS)),
        str(START_NS + LONG_NS),
    ]

    native = ParquetDataCatalog(str(_restore_native(writer.files, tmp_path)))
    bars = sorted(native.bars(), key=lambda bar: (str(bar.bar_type), bar.ts_event))
    assert len(bars) == 3
    assert all(bar.ts_event == bar.ts_init for bar in bars)
    assert sorted(bar.ts_event for bar in bars) == [
        START_NS + SHORT_NS,
        START_NS + (2 * SHORT_NS),
        START_NS + LONG_NS,
    ]
    assert {str(bar.bar_type.spec) for bar in bars} == {
        "15-MINUTE-LAST",
        "1-HOUR-LAST",
    }


def test_materialization_is_byte_idempotent_and_orders_rows_deterministically() -> None:
    fixture = _fixture()
    first_result, first = _materialize(fixture, fixture.records)
    second_result, second = _materialize(fixture, tuple(reversed(fixture.records)))

    assert first.files == second.files
    assert first_result == second_result
    assert tuple(first.files) == tuple(
        sorted(first.files, key=lambda value: value.encode())
    )
    manifest = load_json_strict(first.files["manifest.json"])
    assert manifest["series"] == sorted(
        manifest["series"],
        key=lambda item: (
            item["instrument_id"].encode("utf-8"),
            int(item["bar_interval_ns"]),
        ),
    )
    for entry in manifest["files"]:
        body = first.files[entry["path"]]
        assert entry["size_bytes"] == len(body)
        assert entry["sha256"] == hashlib.sha256(body).hexdigest()


def test_instrument_map_binds_the_full_sanitized_native_snapshot() -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    instrument_map = load_json_strict(writer.files["instrument-map.json"])
    binding = instrument_map["instruments"][0]

    assert binding["native_instrument_sha256"] == _native_instrument_sha256(
        fixture.instrument_set.instruments[0].instrument
    )


def test_escaped_native_instrument_mutation_cannot_change_catalog_bytes() -> None:
    fixture = _fixture(instrument_info={"origin": {"name": "fixture"}})
    first_result, first = _materialize(fixture, fixture.records)

    escaped = fixture.instrument_set.instruments[0].instrument
    escaped.info["origin"]["name"] = "tampered"

    second_result, second = _materialize(fixture, fixture.records)
    assert second_result == first_result
    assert second.files == first.files


def test_replacing_identity_instruments_cannot_change_catalog_bytes() -> None:
    catalog = _module()
    fixture = _fixture()
    first_result, first = _materialize(fixture, fixture.records)
    replacement = catalog.InstrumentEnvelope(
        instrument_key="eur_gbp",
        instrument=_instrument(info={"unvalidated": {"origin": "replacement"}}),
    )

    object.__setattr__(fixture.instrument_set, "instruments", (replacement,))

    second_result, second = _materialize(fixture, fixture.records)
    assert second_result == first_result
    assert second.files == first.files


@pytest.mark.parametrize("construction", ("direct", "forged_token"))
def test_materializer_reapplies_registered_schemas_for_untrusted_identities(
    construction: str,
) -> None:
    catalog = _module()
    fixture = _fixture()
    body, instrument_set_id = _instrument_set_document_without_required_filter(fixture)
    if construction == "direct":
        untrusted = catalog.InstrumentSetIdentity(
            _document_bytes=body,
            instrument_set_id=instrument_set_id,
            instruments=fixture.instrument_set.instruments,
        )
    else:
        untrusted = object.__new__(catalog.InstrumentSetIdentity)
        object.__setattr__(untrusted, "_document_bytes", body)
        object.__setattr__(untrusted, "instrument_set_id", instrument_set_id)
        object.__setattr__(
            untrusted,
            "instruments",
            fixture.instrument_set.instruments,
        )
        object.__setattr__(
            untrusted,
            "_validation_authority",
            getattr(catalog, "_VALIDATED_INSTRUMENT_SET_AUTHORITY", object()),
        )
    dataset = _dataset_for_instrument_set(fixture, instrument_set_id)
    writer = _MemoryWriter()

    with pytest.raises(ValueError, match="filter|metadata|schema"):
        catalog.materialize_catalog(
            fixture.records,
            requirements=fixture.requirements,
            dataset_content=dataset,
            instrument_set=untrusted,
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_schema_registry=fixture.provider_schema_registry,
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=fixture.strategy_schema_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
            catalog_writer=writer,
            **_catalog_work_options(),
        )
    assert writer.files == {}


def test_verifier_rejects_manifest_instrument_key_substitution() -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    manifest = load_json_strict(writer.files["manifest.json"])
    manifest["instruments"][0]["instrument_key"] = "substituted_key"
    tampered = dict(writer.files)
    tampered["manifest.json"] = canonical_json_bytes(manifest)

    with pytest.raises(ValueError, match="instrument.*key|mapping|authority"):
        _catalog_verifier(fixture).verify(
            _MemoryReader(tampered),
            fixture.dataset,
        )


def test_verifier_rejects_coherent_map_and_manifest_key_substitution() -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    instrument_map = load_json_strict(writer.files["instrument-map.json"])
    manifest = load_json_strict(writer.files["manifest.json"])
    instrument_map["instruments"][0]["instrument_key"] = "substituted_key"
    manifest["instruments"][0]["instrument_key"] = "substituted_key"
    for series in manifest["series"]:
        series["instrument_key"] = "substituted_key"
    tampered = dict(writer.files)
    tampered["instrument-map.json"] = canonical_json_bytes(instrument_map)
    tampered["manifest.json"] = canonical_json_bytes(manifest)

    with pytest.raises(
        ValueError, match="instrument.*key|selector|requirements|authority"
    ):
        _catalog_verifier(fixture).verify(
            _MemoryReader(tampered),
            fixture.dataset,
        )


def test_verifier_reapplies_registered_schemas_to_catalog_authority() -> None:
    catalog = _module()
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    instrument_set_body, instrument_set_id = (
        _instrument_set_document_without_required_filter(fixture)
    )
    dataset = _dataset_for_instrument_set(fixture, instrument_set_id)
    instrument_map = load_json_strict(writer.files["instrument-map.json"])
    instrument_map["instrument_set_id"] = instrument_set_id
    manifest = load_json_strict(writer.files["manifest.json"])
    manifest["instrument_set_id"] = instrument_set_id
    manifest["dataset_content_id"] = dataset.dataset_content_id
    tampered = dict(writer.files)
    tampered["instrument-set.json"] = instrument_set_body
    tampered["instrument-map.json"] = canonical_json_bytes(instrument_map)
    tampered["manifest.json"] = canonical_json_bytes(manifest)

    with pytest.raises(ValueError, match="filter|metadata|schema"):
        _catalog_verifier(fixture, catalog).verify(
            _MemoryReader(tampered),
            dataset,
        )


def test_verifier_rejects_coherent_native_precision_and_increment_drift(
    tmp_path: Path,
) -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)

    def drift_native_identity(instrument: Instrument) -> Instrument:
        assert type(instrument) is CurrencyPair
        values = CurrencyPair.to_dict(instrument)
        values["price_precision"] = 5
        values["price_increment"] = "0.00001"
        values["size_precision"] = 2
        values["size_increment"] = "0.01"
        return CurrencyPair.from_dict(values)

    tampered = _rewrite_native_catalog(
        writer.files,
        tmp_path,
        instrument_transform=drift_native_identity,
    )

    with pytest.raises(ValueError, match="instrument|precision|increment|authority"):
        _catalog_verifier(fixture).verify(
            _MemoryReader(tampered),
            fixture.dataset,
        )


@pytest.mark.parametrize("attack", ("price_type", "aggregation_type"))
def test_verifier_rejects_coherent_stream_semantics_graft(
    attack: str,
    tmp_path: Path,
) -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    tampered = _rewrite_native_catalog(
        writer.files,
        tmp_path,
        bar_transform=lambda bar: _grafted_bar(bar, attack),
    )

    with pytest.raises(ValueError, match="stream|price|aggregation|bar type"):
        _catalog_verifier(fixture).verify(
            _MemoryReader(tampered),
            fixture.dataset,
        )


def test_verifier_rejects_coherent_manifest_market_type_graft() -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    grafted_records = tuple(
        replace(
            record,
            bar=replace(record.bar, market_type=MarketType.FUTURES.value),
        )
        for record in fixture.records
    )
    grafted_dataset = build_dataset_content(
        grafted_records,
        strategy_adapter_id=fixture.requirements.strategy_adapter_id,
        provider_adapter_id=fixture.requirements.provider_adapter_id,
        data_requirements_id=fixture.requirements.requirements_id,
        request_lock_id=fixture.request_lock.request_lock_id,
        instrument_set_id=fixture.instrument_set.instrument_set_id,
    )
    grafted_series = {
        (item["instrument_id"], item["bar_interval_ns"]): item
        for item in grafted_dataset.document["series"]
    }
    manifest = load_json_strict(writer.files["manifest.json"])
    manifest["dataset_content_id"] = grafted_dataset.dataset_content_id
    for item in manifest["series"]:
        item["market_type"] = MarketType.FUTURES.value
        item["row_stream_sha256"] = grafted_series[
            (item["instrument_id"], item["bar_interval_ns"])
        ]["row_stream_sha256"]
    tampered = dict(writer.files)
    tampered["manifest.json"] = canonical_json_bytes(manifest)

    with pytest.raises(ValueError, match="market.*type|requirements|authority"):
        _catalog_verifier(fixture).verify(
            _MemoryReader(tampered),
            grafted_dataset,
        )


def test_materializer_requires_exact_schema_source_locks_before_writes() -> None:
    catalog = _module()
    fixture = _fixture()
    writer = _MemoryWriter()
    wrong_provider_lock = SourceLock(
        source_id=PROVIDER_SOURCE_LOCK.source_id,
        source_sha256="f" * 64,
    )

    with pytest.raises(ValueError, match="source-lock"):
        catalog.materialize_catalog(
            fixture.records,
            requirements=fixture.requirements,
            dataset_content=fixture.dataset,
            instrument_set=fixture.instrument_set,
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_schema_registry=fixture.provider_schema_registry,
            provider_schema_source_lock=wrong_provider_lock,
            strategy_schema_registry=fixture.strategy_schema_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
            catalog_writer=writer,
            **_catalog_work_options(),
        )
    assert writer.files == {}


def test_configured_verifier_snapshots_registries_before_internal_rebinding() -> None:
    catalog = _module()
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    verifier = catalog.NautilusCatalogVerifier(
        requirements=fixture.requirements,
        instrument_set=fixture.instrument_set,
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_schema_registry=fixture.provider_schema_registry,
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=fixture.strategy_schema_registry,
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        **_catalog_work_options(),
    )

    class PermissiveProviderSchema:
        schema_version = PROVIDER_SCHEMA

        def validate(self, *_args: object, **_kwargs: object) -> None:
            return None

    replacement = FactoryRegistration(
        registry_id=PROVIDER_SCHEMA,
        source_lock=PROVIDER_SOURCE_LOCK,
        factory=PermissiveProviderSchema,
    )
    object.__setattr__(
        fixture.provider_schema_registry,
        "_by_id",
        MappingProxyType({PROVIDER_SCHEMA: replacement}),
    )
    instrument_set_body, instrument_set_id = (
        _instrument_set_document_without_required_filter(fixture)
    )
    dataset = _dataset_for_instrument_set(fixture, instrument_set_id)
    instrument_map = load_json_strict(writer.files["instrument-map.json"])
    instrument_map["instrument_set_id"] = instrument_set_id
    manifest = load_json_strict(writer.files["manifest.json"])
    manifest["instrument_set_id"] = instrument_set_id
    manifest["dataset_content_id"] = dataset.dataset_content_id
    tampered = dict(writer.files)
    tampered["instrument-set.json"] = instrument_set_body
    tampered["instrument-map.json"] = canonical_json_bytes(instrument_map)
    tampered["manifest.json"] = canonical_json_bytes(manifest)

    with pytest.raises(ValueError, match="filter|metadata|schema|authority"):
        verifier.verify(_MemoryReader(tampered), dataset)


def test_verifier_schema_authority_cannot_be_replaced_via_object_setattr() -> None:
    catalog = _module()
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    verifier = _catalog_verifier(fixture, catalog)

    class PermissiveProviderSchema:
        schema_version = PROVIDER_SCHEMA

        def validate(self, *_args: object, **_kwargs: object) -> None:
            return None

    forged_authority = catalog._SchemaAuthority(
        registry_id=PROVIDER_SCHEMA,
        source_lock=PROVIDER_SOURCE_LOCK,
        factory=PermissiveProviderSchema,
    )
    try:
        object.__setattr__(
            verifier,
            "_provider_schema_authority",
            forged_authority,
        )
    except AttributeError:
        pass

    instrument_set_body, instrument_set_id = (
        _instrument_set_document_without_required_filter(fixture)
    )
    dataset = _dataset_for_instrument_set(fixture, instrument_set_id)
    instrument_map = load_json_strict(writer.files["instrument-map.json"])
    instrument_map["instrument_set_id"] = instrument_set_id
    manifest = load_json_strict(writer.files["manifest.json"])
    manifest["instrument_set_id"] = instrument_set_id
    manifest["dataset_content_id"] = dataset.dataset_content_id
    tampered = dict(writer.files)
    tampered["instrument-set.json"] = instrument_set_body
    tampered["instrument-map.json"] = canonical_json_bytes(instrument_map)
    tampered["manifest.json"] = canonical_json_bytes(manifest)

    with pytest.raises(ValueError, match="filter|metadata|schema|authority"):
        verifier.verify(_MemoryReader(tampered), dataset)


def test_verifier_requirements_cannot_be_replaced_via_object_setattr() -> None:
    fixture = _fixture()
    alternate = _fixture(price_type="bid")
    _, writer = _materialize(alternate, alternate.records)
    verifier = _catalog_verifier(fixture)

    try:
        object.__setattr__(
            verifier,
            "_requirements_bytes",
            canonical_json_bytes(alternate.requirements.to_dict()),
        )
    except AttributeError:
        pass

    with pytest.raises(
        ValueError,
        match="requirements|dataset|authority|stream|price",
    ):
        verifier.verify(_MemoryReader(writer.files), alternate.dataset)


def test_verifier_provider_authority_closure_cell_cannot_be_replaced() -> None:
    catalog = _module()
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    verifier = _catalog_verifier(fixture, catalog)

    class PermissiveProviderSchema:
        schema_version = PROVIDER_SCHEMA

        def validate(self, *_args: object, **_kwargs: object) -> None:
            return None

    cell = _verifier_closure_cell(verifier, "provider_authority")
    if cell is not None:
        cell.cell_contents = catalog._SchemaAuthority(
            registry_id=PROVIDER_SCHEMA,
            source_lock=PROVIDER_SOURCE_LOCK,
            factory=PermissiveProviderSchema,
        )
    tampered, dataset = _catalog_without_required_filter(fixture, writer.files)

    with pytest.raises(ValueError, match="instrument|filter|schema|authority"):
        verifier.verify(_MemoryReader(tampered), dataset)


def test_verifier_provider_authority_object_cannot_be_mutated() -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    verifier = _catalog_verifier(fixture)

    class PermissiveProviderSchema:
        schema_version = PROVIDER_SCHEMA

        def validate(self, *_args: object, **_kwargs: object) -> None:
            return None

    cell = _verifier_closure_cell(verifier, "provider_authority")
    if cell is not None:
        authority = cell.cell_contents
        object.__setattr__(authority, "factory", PermissiveProviderSchema)
        object.__setattr__(
            authority,
            "source_lock",
            SourceLock(
                source_id="tests/forged-provider-schema.py",
                source_sha256="f" * 64,
            ),
        )
    tampered, dataset = _catalog_without_required_filter(fixture, writer.files)

    with pytest.raises(ValueError, match="instrument|filter|schema|authority"):
        verifier.verify(_MemoryReader(tampered), dataset)


def test_verifier_requirements_closure_cell_cannot_be_replaced() -> None:
    fixture = _fixture()
    alternate = _fixture(price_type="bid")
    _, writer = _materialize(alternate, alternate.records)
    verifier = _catalog_verifier(fixture)

    cell = _verifier_closure_cell(verifier, "requirements_bytes")
    if cell is not None:
        cell.cell_contents = canonical_json_bytes(alternate.requirements.to_dict())

    with pytest.raises(
        ValueError,
        match="requirements|dataset|authority|stream|price",
    ):
        verifier.verify(_MemoryReader(writer.files), alternate.dataset)


def test_verifier_strategy_authority_factory_cannot_be_mutated(
    tmp_path: Path,
) -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    verifier = _catalog_verifier(fixture)

    class PermissiveStrategySchema:
        schema_version = STRATEGY_SCHEMA

        def validate(self, *_args: object, **_kwargs: object) -> None:
            return None

    cell = _verifier_closure_cell(verifier, "strategy_authority")
    if cell is not None:
        object.__setattr__(
            cell.cell_contents,
            "factory",
            PermissiveStrategySchema,
        )

    def drift_native_strategy_field(instrument: Instrument) -> Instrument:
        assert type(instrument) is CurrencyPair
        values = CurrencyPair.to_dict(instrument)
        values["maker_fee"] = "0"
        return CurrencyPair.from_dict(values)

    tampered = _rewrite_native_catalog(
        writer.files,
        tmp_path,
        instrument_transform=drift_native_strategy_field,
    )

    with pytest.raises(ValueError, match="instrument|strategy|fee|authority"):
        verifier.verify(_MemoryReader(tampered), fixture.dataset)


def test_verifier_does_not_retain_original_registered_validator() -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    verifier = _catalog_verifier(fixture)
    registered_validator = fixture.provider_schema_registry.create(
        PROVIDER_SCHEMA,
        expected_source_lock=PROVIDER_SOURCE_LOCK,
    )

    def permissive_validate(*_args: object, **_kwargs: object) -> None:
        return None

    object.__setattr__(registered_validator, "validate", permissive_validate)
    tampered, dataset = _catalog_without_required_filter(fixture, writer.files)

    with pytest.raises(ValueError, match="instrument|filter|schema|authority"):
        verifier.verify(_MemoryReader(tampered), dataset)


def test_unissued_exact_catalog_verifier_type_is_rejected() -> None:
    catalog = _module()
    fixture = _fixture()
    verifier = _catalog_verifier(fixture, catalog)
    forged = object.__new__(type(verifier))

    assert type(forged) is type(verifier)
    with pytest.raises(ValueError, match="issued"):
        _ = forged.verifier_id


def test_catalog_verifier_issuance_retires_destroyed_objects() -> None:
    catalog = _module()
    verifier = _catalog_verifier(_fixture(), catalog)
    identity = id(verifier)
    reference = weakref.ref(verifier)

    assert identity in catalog._VERIFIER_ISSUANCE
    del verifier
    gc.collect()

    assert reference() is None
    assert identity not in catalog._VERIFIER_ISSUANCE


def test_stale_catalog_verifier_retirement_cannot_remove_reused_identity() -> None:
    catalog = _module()
    fixture = _fixture()
    retired = _catalog_verifier(fixture, catalog)
    replacement = _catalog_verifier(fixture, catalog)
    retired_identity = id(retired)
    retired_entry = catalog._VERIFIER_ISSUANCE[retired_identity]
    replacement_entry = catalog._VERIFIER_ISSUANCE[id(replacement)]

    with catalog._VERIFIER_ISSUANCE_LOCK:
        catalog._VERIFIER_ISSUANCE[retired_identity] = replacement_entry
        try:
            catalog._retire_verifier_capability(
                retired_identity,
                retired_entry[0],
            )
            assert catalog._VERIFIER_ISSUANCE[retired_identity] is replacement_entry
        finally:
            catalog._VERIFIER_ISSUANCE[retired_identity] = retired_entry


def test_catalog_verifier_issuance_is_synchronized_across_threads() -> None:
    catalog = _module()
    fixture = _fixture()
    worker_count = 8
    barrier = Barrier(worker_count)

    def issue() -> object:
        barrier.wait()
        return _catalog_verifier(fixture, catalog)

    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        verifiers = tuple(executor.map(lambda _index: issue(), range(worker_count)))

    assert len({id(verifier) for verifier in verifiers}) == worker_count
    assert all(
        verifier.verifier_id == catalog.CATALOG_VERIFIER_ID for verifier in verifiers
    )


def test_materializer_does_not_retain_the_full_normalized_corpus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _complete_fixture()
    original_snapshot = catalog._snapshot_record
    snapshots: list[weakref.ReferenceType[NormalizedBarRecord]] = []
    maximum_live = 0

    def tracking_snapshot(record: NormalizedBarRecord) -> NormalizedBarRecord:
        nonlocal maximum_live
        snapshot = original_snapshot(record)
        snapshots.append(weakref.ref(snapshot))
        gc.collect()
        maximum_live = max(
            maximum_live,
            sum(reference() is not None for reference in snapshots),
        )
        return snapshot

    monkeypatch.setattr(catalog, "_snapshot_record", tracking_snapshot)
    _materialize(fixture, iter(fixture.records))

    assert maximum_live <= 2


def test_materializer_forwards_native_files_incrementally(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _fixture()
    partition_count = 16
    partition_body = b"x" * (1024 * 1024)

    class PartitioningCatalog:
        def __init__(
            self,
            path: str,
            fs_protocol: str = "file",
        ) -> None:
            assert fs_protocol == "file"
            self.root = Path(path)
            self.created = False

        def write_data(self, _data: object) -> None:
            if self.created:
                return
            self.created = True
            for index in range(partition_count):
                (self.root / f"partition-{index:03d}.parquet").write_bytes(
                    partition_body
                )

    class DiscardingWriter:
        def __init__(self) -> None:
            self.paths: list[str] = []

        def write_catalog(self, relative_path: str, body: bytes) -> None:
            assert type(body) is bytes
            self.paths.append(relative_path)

    monkeypatch.setattr(catalog, "ParquetDataCatalog", PartitioningCatalog)
    writer = DiscardingWriter()
    tracemalloc.start()
    try:
        result = catalog.materialize_catalog(
            fixture.records,
            requirements=fixture.requirements,
            dataset_content=fixture.dataset,
            instrument_set=fixture.instrument_set,
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_schema_registry=fixture.provider_schema_registry,
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=fixture.strategy_schema_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
            catalog_writer=writer,
            **_catalog_work_options(),
        )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert result.native_file_count == partition_count
    assert peak < (partition_count * len(partition_body)) // 2
    assert writer.paths == sorted(writer.paths, key=lambda value: value.encode())


def test_verifier_queries_one_manifest_series_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    expected_types = [
        item["bar_type"]
        for item in load_json_strict(writer.files["manifest.json"])["series"]
    ]
    calls: list[str] = []
    original_bars = catalog.ParquetDataCatalog.bars

    def guarded_bars(
        native_catalog: ParquetDataCatalog,
        bar_types: list[str] | None = None,
        instrument_ids: list[str] | None = None,
        **kwargs: object,
    ) -> object:
        if bar_types is None or len(bar_types) != 1:
            raise AssertionError("verifier buffered more than one catalog series")
        calls.append(bar_types[0])
        return original_bars(
            native_catalog,
            bar_types=bar_types,
            instrument_ids=instrument_ids,
            **kwargs,
        )

    monkeypatch.setattr(catalog.ParquetDataCatalog, "bars", guarded_bars)
    verified = _catalog_verifier(fixture, catalog).verify(
        _MemoryReader(writer.files),
        fixture.dataset,
    )

    assert verified.dataset_content_id == fixture.dataset.dataset_content_id
    assert calls == expected_types


def test_registered_catalog_verifier_recomputes_dataset_rows_and_rejects_tampering() -> (
    None
):
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    verifier = _catalog_verifier(fixture)

    verified = verifier.verify(_MemoryReader(writer.files), fixture.dataset)

    assert verified.verifier_id == verifier.verifier_id
    assert verified.dataset_content_id == fixture.dataset.dataset_content_id
    assert tuple(item.to_dict() for item in verified.series) == tuple(
        fixture.dataset.document["series"]
    )

    tampered = dict(writer.files)
    native_path = next(path for path in tampered if path.endswith(".parquet"))
    body = bytearray(tampered[native_path])
    body[len(body) // 2] ^= 1
    tampered[native_path] = bytes(body)
    with pytest.raises(Exception, match="catalog|file|hash|digest|parquet"):
        verifier.verify(_MemoryReader(tampered), fixture.dataset)


def test_verifier_rejects_executing_nautilus_version_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    verifier = _catalog_verifier(fixture, catalog)
    monkeypatch.setattr(
        catalog.nautilus_trader,
        "__version__",
        f"{catalog.PINNED_NAUTILUS_VERSION}-drift",
    )

    with pytest.raises(RuntimeError, match="version|pinned"):
        verifier.verify(_MemoryReader(writer.files), fixture.dataset)


def test_verifier_rejects_unmanifested_finalized_catalog_paths() -> None:
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    unbound = dict(writer.files)
    unbound["native/unmanifested.parquet"] = b"unmanifested-native-file"

    with pytest.raises(ValueError, match="inventory|manifest|path|file"):
        _catalog_verifier(fixture).verify(
            _MemoryReader(unbound),
            fixture.dataset,
        )


def test_catalog_working_sets_use_explicit_preflight_bound_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _fixture()
    writer = _MemoryWriter()
    working_root = tmp_path / "task-owned-catalog-work"
    working_root.mkdir()
    preflight = _passing_disk_preflight()
    measured_roots: list[Path] = []
    temporary_roots: list[Path] = []
    real_temporary_directory = catalog.TemporaryDirectory

    def filesystem_free_bytes(directory_descriptor: int) -> int:
        measured_roots.append(
            Path(os.readlink(f"/proc/self/fd/{directory_descriptor}")).resolve()
        )
        return preflight.current_free_bytes

    def tracked_temporary_directory(*args: object, **kwargs: object) -> object:
        directory = kwargs.get("dir")
        assert directory is not None
        temporary_roots.append(Path(directory).resolve())
        return real_temporary_directory(*args, **kwargs)

    monkeypatch.setattr(
        catalog,
        "_filesystem_free_bytes",
        filesystem_free_bytes,
        raising=False,
    )
    monkeypatch.setattr(catalog, "TemporaryDirectory", tracked_temporary_directory)
    catalog.materialize_catalog(
        fixture.records,
        requirements=fixture.requirements,
        dataset_content=fixture.dataset,
        instrument_set=fixture.instrument_set,
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_schema_registry=fixture.provider_schema_registry,
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=fixture.strategy_schema_registry,
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        catalog_writer=writer,
        working_root=working_root,
        disk_preflight=preflight,
    )
    verifier = catalog.NautilusCatalogVerifier(
        requirements=fixture.requirements,
        instrument_set=fixture.instrument_set,
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_schema_registry=fixture.provider_schema_registry,
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=fixture.strategy_schema_registry,
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        working_root=working_root,
        disk_preflight=preflight,
    )
    verifier.verify(_MemoryReader(writer.files), fixture.dataset)

    expected_root = working_root.resolve()
    assert temporary_roots == [expected_root, expected_root]
    assert measured_roots == [expected_root] * 6


def test_catalog_refuses_work_when_selected_filesystem_fails_preflight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _fixture()
    writer = _MemoryWriter()
    working_root = tmp_path / "insufficient-catalog-work"
    working_root.mkdir()
    preflight = _passing_disk_preflight()
    required = preflight.simultaneous_peak_bytes + preflight.minimum_free_after_bytes
    monkeypatch.setattr(
        catalog,
        "_filesystem_free_bytes",
        lambda _root: required - 1,
        raising=False,
    )

    with pytest.raises(RuntimeError, match="working|disk|space|preflight"):
        catalog.materialize_catalog(
            fixture.records,
            requirements=fixture.requirements,
            dataset_content=fixture.dataset,
            instrument_set=fixture.instrument_set,
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_schema_registry=fixture.provider_schema_registry,
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=fixture.strategy_schema_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
            catalog_writer=writer,
            working_root=working_root,
            disk_preflight=preflight,
        )
    assert writer.files == {}


@pytest.mark.parametrize("swap_target", ("root", "ancestor"))
def test_materializer_allocates_through_held_working_directory_capability(
    swap_target: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _fixture()
    writer = _MemoryWriter()
    lexical_parent = tmp_path / "lexical-parent"
    working_root = lexical_parent / "catalog-work"
    working_root.mkdir(parents=True)
    preflight = _passing_disk_preflight()
    original_identity = (working_root.stat().st_dev, working_root.stat().st_ino)
    allocation_identities: list[tuple[int, int]] = []
    original_snapshot = catalog._snapshot_work_authority
    original_spool = catalog._RecordSpool

    def swapping_snapshot(*args: object, **kwargs: object) -> object:
        authority = original_snapshot(*args, **kwargs)
        if swap_target == "root":
            working_root.rename(tmp_path / "retained-root")
            working_root.mkdir()
        else:
            lexical_parent.rename(tmp_path / "retained-parent")
            working_root.mkdir(parents=True)
        return authority

    def tracking_spool(path: Path) -> object:
        allocation_root = path.parent.parent.stat()
        allocation_identities.append((allocation_root.st_dev, allocation_root.st_ino))
        return original_spool(path)

    monkeypatch.setattr(
        catalog,
        "_filesystem_free_bytes",
        lambda *_args: preflight.current_free_bytes,
    )
    monkeypatch.setattr(catalog, "_snapshot_work_authority", swapping_snapshot)
    monkeypatch.setattr(catalog, "_RecordSpool", tracking_spool)

    _materialize_with_work_authority(
        fixture,
        writer,
        working_root=working_root,
        disk_preflight=preflight,
    )

    replacement_identity = (working_root.stat().st_dev, working_root.stat().st_ino)
    assert allocation_identities == [original_identity]
    assert replacement_identity != original_identity


def test_verifier_reader_callback_cannot_redirect_working_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _fixture()
    _, writer = _materialize(fixture, fixture.records)
    working_root = tmp_path / "verifier-catalog-work"
    working_root.mkdir()
    preflight = _passing_disk_preflight()
    original_identity = (working_root.stat().st_dev, working_root.stat().st_ino)
    allocation_identities: list[tuple[int, int]] = []
    original_restore = catalog._restore_verified_native_files
    monkeypatch.setattr(
        catalog,
        "_filesystem_free_bytes",
        lambda *_args: preflight.current_free_bytes,
    )
    verifier = catalog.NautilusCatalogVerifier(
        requirements=fixture.requirements,
        instrument_set=fixture.instrument_set,
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_schema_registry=fixture.provider_schema_registry,
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=fixture.strategy_schema_registry,
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
        working_root=working_root,
        disk_preflight=preflight,
    )

    class SwappingReader(_MemoryReader):
        def paths(self) -> tuple[str, ...]:
            working_root.rename(tmp_path / "retained-verifier-root")
            working_root.mkdir()
            return super().paths()

    def tracking_restore(
        reader: object,
        manifest: dict[str, object],
        root: Path,
    ) -> None:
        allocation_root = root.parent.stat()
        allocation_identities.append((allocation_root.st_dev, allocation_root.st_ino))
        original_restore(reader, manifest, root)

    monkeypatch.setattr(catalog, "_restore_verified_native_files", tracking_restore)
    verified = verifier.verify(SwappingReader(writer.files), fixture.dataset)

    replacement_identity = (working_root.stat().st_dev, working_root.stat().st_ino)
    assert verified.dataset_content_id == fixture.dataset.dataset_content_id
    assert allocation_identities == [original_identity]
    assert replacement_identity != original_identity


@pytest.mark.parametrize("operation", ("materialize", "verify"))
def test_catalog_remeasures_held_working_capacity_before_allocation(
    operation: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _module()
    fixture = _fixture()
    working_root = tmp_path / f"falling-capacity-{operation}"
    working_root.mkdir()
    preflight = _passing_disk_preflight()
    required = preflight.simultaneous_peak_bytes + preflight.minimum_free_after_bytes
    capacity_dropped = False
    temporary_directory_called = False
    original_temporary_directory = catalog.TemporaryDirectory

    def filesystem_free_bytes(*_args: object) -> int:
        return required - 1 if capacity_dropped else preflight.current_free_bytes

    def tracked_temporary_directory(*args: object, **kwargs: object) -> object:
        nonlocal temporary_directory_called
        temporary_directory_called = True
        return original_temporary_directory(*args, **kwargs)

    monkeypatch.setattr(catalog, "_filesystem_free_bytes", filesystem_free_bytes)
    monkeypatch.setattr(
        catalog,
        "TemporaryDirectory",
        tracked_temporary_directory,
    )
    if operation == "materialize":
        original_snapshot = catalog._snapshot_work_authority

        def dropping_snapshot(*args: object, **kwargs: object) -> object:
            nonlocal capacity_dropped
            authority = original_snapshot(*args, **kwargs)
            capacity_dropped = True
            return authority

        monkeypatch.setattr(catalog, "_snapshot_work_authority", dropping_snapshot)
        writer = _MemoryWriter()
        with pytest.raises(RuntimeError, match="working|disk|space|preflight"):
            _materialize_with_work_authority(
                fixture,
                writer,
                working_root=working_root,
                disk_preflight=preflight,
            )
        assert writer.files == {}
    else:
        _, writer = _materialize(fixture, fixture.records)
        temporary_directory_called = False
        verifier = catalog.NautilusCatalogVerifier(
            requirements=fixture.requirements,
            instrument_set=fixture.instrument_set,
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_schema_registry=fixture.provider_schema_registry,
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=fixture.strategy_schema_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
            working_root=working_root,
            disk_preflight=preflight,
        )

        class CapacityDroppingReader(_MemoryReader):
            def paths(self) -> tuple[str, ...]:
                nonlocal capacity_dropped
                capacity_dropped = True
                return super().paths()

        with pytest.raises(RuntimeError, match="working|disk|space|preflight"):
            verifier.verify(CapacityDroppingReader(writer.files), fixture.dataset)

    assert not temporary_directory_called


def test_dataset_and_instrument_set_identity_tampering_fails_before_writes() -> None:
    fixture = _fixture()
    writer = _MemoryWriter()
    other_requirements = _requirements()
    catalog = _module()
    changed_provider_payload = _provider_payload()
    changed_provider_payload["instruments"][0]["status"] = "halted"
    other_set = catalog.build_instrument_set(
        requirements=other_requirements,
        instruments=(
            catalog.InstrumentEnvelope(
                instrument_key="eur_gbp",
                instrument=_instrument(),
            ),
        ),
        provider_payload_schema_version=PROVIDER_SCHEMA,
        provider_payload=changed_provider_payload,
        provider_schema_registry=_registry(PROVIDER_SCHEMA, _ProviderSchema()),
        provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
        strategy_schema_registry=_registry(STRATEGY_SCHEMA, _StrategySchema()),
        strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
    )

    with pytest.raises((TypeError, ValueError), match="instrument|dataset|identity"):
        catalog.materialize_catalog(
            fixture.records,
            requirements=fixture.requirements,
            dataset_content=fixture.dataset,
            instrument_set=other_set,
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_schema_registry=fixture.provider_schema_registry,
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=fixture.strategy_schema_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
            catalog_writer=writer,
            **_catalog_work_options(),
        )
    assert writer.files == {}


def test_task5_inventory_hashes_native_files_and_staging_handle_is_read_only(
    tmp_path: Path,
) -> None:
    catalog = _module()
    publication = _publication()
    fixture = _complete_fixture()
    events: list[tuple[str, str]] = []
    base = publication.DurabilityOps()

    class RecordingDurability:
        def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
            events.append(("write", path.name))
            base.write_bytes(path, body, exclusive=exclusive)

        def fsync_file(self, path: Path) -> None:
            events.append(("fsync_file", path.name))
            base.fsync_file(path)

        def fsync_directory(self, path: Path) -> None:
            events.append(("fsync_directory", path.name))
            base.fsync_directory(path)

        def fsync_directory_fd(self, descriptor: int) -> None:
            name = Path(os.readlink(f"/proc/self/fd/{descriptor}")).name
            events.append(("fsync_directory_fd", name))
            base.fsync_directory_fd(descriptor)

        def atomic_rename_at(
            self,
            source_parent_fd: int,
            source_name: str,
            destination_parent_fd: int,
            destination_name: str,
        ) -> None:
            base.atomic_rename_at(
                source_parent_fd,
                source_name,
                destination_parent_fd,
                destination_name,
            )

        def atomic_rename(self, source: Path, destination: Path) -> None:
            base.atomic_rename(source, destination)

    root = tmp_path / "publication"
    publisher = publication.GenerationPublisher(
        root,
        durability=RecordingDurability(),
    )
    run_id = "e" * 64
    with publisher.begin(fixture.request_lock, run_id=run_id) as session:
        configuration_body = b'{"fixture":"native-catalog"}'
        configuration_sha256 = hashlib.sha256(configuration_body).hexdigest()
        configuration_path = f"raw/sha256/{configuration_sha256}"
        session.write_raw(
            configuration_path.removeprefix("raw/"),
            configuration_body,
        )
        session.finalize_artifact_inventory()
        catalog.materialize_catalog(
            fixture.records,
            requirements=fixture.requirements,
            dataset_content=fixture.dataset,
            instrument_set=fixture.instrument_set,
            provider_payload_schema_version=PROVIDER_SCHEMA,
            provider_schema_registry=fixture.provider_schema_registry,
            provider_schema_source_lock=PROVIDER_SOURCE_LOCK,
            strategy_schema_registry=fixture.strategy_schema_registry,
            strategy_schema_source_lock=STRATEGY_SOURCE_LOCK,
            catalog_writer=session,
            **_catalog_work_options(),
        )
        session.finalize_catalog_inventory()
        session.finalize_success_receipt(
            _success_provenance(
                fixture,
                {
                    "path": configuration_path,
                    "sha256": configuration_sha256,
                    "size_bytes": len(configuration_body),
                },
            ),
            dataset_content=fixture.dataset,
            catalog_verifier_id=catalog.CATALOG_VERIFIER_ID,
            catalog_verifier_registry=_catalog_verifier_registry(catalog, fixture),
        )
        inventory_path = root / f"staging/{run_id}/catalog/inventory.json"
        inventory_body = inventory_path.read_bytes()
        inventory = load_json_strict(inventory_body)
        assert inventory_body == canonical_json_bytes(inventory)
        for entry in inventory["files"]:
            body = (root / "staging" / run_id / entry["path"]).read_bytes()
            assert entry["size_bytes"] == len(body)
            assert entry["sha256"] == hashlib.sha256(body).hexdigest()
        assert ("fsync_file", "inventory.json") in events
        assert ("fsync_file", "receipt.json") in events

        reader = session.open_catalog_reader()
        try:
            assert not hasattr(reader, "path")
            assert not hasattr(reader, "write_bytes")
            with pytest.raises(RuntimeError, match="finalized|immutable"):
                session.write_catalog("native/forbidden.parquet", b"forbidden")
            with pytest.raises(RuntimeError, match="reader|active"):
                session.finalize_trace_manifest()
            verified = _catalog_verifier(fixture, catalog).verify(
                reader,
                fixture.dataset,
            )
            assert verified.dataset_content_id == fixture.dataset.dataset_content_id
            with pytest.raises(FileNotFoundError, match="generation|exist"):
                publication.open_committed_generation(root, run_id)
        finally:
            reader.close()
        session.finalize_trace_manifest()


@pytest.mark.parametrize(
    ("fault", "error", "reason"),
    [
        ("untyped", TypeError, "tuple or list"),
        ("wrong-key", ValueError, "selector order"),
        ("wrong-venue", ValueError, "venue differs"),
        ("duplicate", ValueError, "duplicate native identities"),
    ],
)
def test_offline_catalog_checks_selector_and_native_identity(
    fault: str, error: type[Exception], reason: str
) -> None:
    catalog = _module()
    requirements = _requirements()
    envelope = catalog.InstrumentEnvelope("eur_gbp", _instrument())
    inputs = {
        "requirements": requirements,
        "instruments": (envelope,),
        "provider_payload_schema_version": PROVIDER_SCHEMA,
        "provider_payload": _provider_payload(),
        "provider_schema_registry": _registry(PROVIDER_SCHEMA, _ProviderSchema()),
        "provider_schema_source_lock": PROVIDER_SOURCE_LOCK,
        "strategy_schema_registry": _registry(STRATEGY_SCHEMA, _StrategySchema()),
        "strategy_schema_source_lock": STRATEGY_SOURCE_LOCK,
    }
    control = catalog.build_instrument_set(**inputs)
    assert control.instruments[0].instrument.id == envelope.instrument.id
    if fault == "untyped":
        inputs["instruments"] = iter((envelope,))
    elif fault == "wrong-key":
        inputs["instruments"] = (catalog.InstrumentEnvelope("other", _instrument()),)
    elif fault == "wrong-venue":
        inputs["requirements"] = replace(requirements, venue="OTHER")
    else:
        (selector,) = requirements.instrument_selectors
        inputs["requirements"] = replace(
            requirements,
            instrument_selectors=(selector, replace(selector, instrument_key="second")),
        )
        inputs["instruments"] = (
            envelope,
            catalog.InstrumentEnvelope("second", _instrument()),
        )
    with pytest.raises(error, match=reason):
        catalog.build_instrument_set(**inputs)


@pytest.mark.parametrize(
    ("duration", "price", "reason"),
    [
        (True, "last", "positive exact integer"),
        (0, "last", "positive exact integer"),
        (-SHORT_NS, "last", "positive exact integer"),
        (SHORT_NS, "", "nonempty exact string"),
        (SHORT_NS, "unknown", "unsupported catalog price type"),
    ],
)
def test_offline_catalog_duration_and_price_contract(
    duration: int, price: str, reason: str
) -> None:
    catalog = _module()
    with pytest.raises(ValueError, match=reason):
        catalog.bar_specification_for_duration(duration, price_type=price)


def test_materializer_rejects_noncanonical_or_unsupported_duration() -> None:
    catalog = _module()
    assert catalog.bar_specification_for_duration(SHORT_NS, price_type="last") == (
        "15-MINUTE-LAST"
    )
    with pytest.raises((TypeError, ValueError), match="duration|represent|supported"):
        catalog.bar_specification_for_duration(7, price_type="last")
